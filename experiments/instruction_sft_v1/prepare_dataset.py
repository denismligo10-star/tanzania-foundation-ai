#!/usr/bin/env python3
"""Fail-closed, read-only-by-default preparation for TFAI Instruction SFT V1."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LANGUAGES = {"swa", "eng", "hau", "yor", "ibo", "amh", "zul"}
ROLE_SET = {"system", "user", "assistant"}
DEFAULT_SOURCES = (
    "data/instruction/approved",
    "data/instruction/approved_v3",
    "data/instruction_v1/approved",
    "data/instruction_native_review_verified_v1/approved",
)


def canonical_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def conversation_fingerprint(messages: list[dict[str, str]]) -> str:
    normalized = [
        {"role": m["role"].strip().lower(), "content": canonical_text(m["content"])}
        for m in messages
    ]
    raw = json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def load_jsonl(path: Path, report: Counter) -> list[dict[str, Any]]:
    records = []
    with path.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            report["nonempty_lines"] += 1
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                report["malformed_json"] += 1
                continue
            if not isinstance(obj, dict):
                report["non_object_json"] += 1
                continue
            obj["_source_file"] = str(path)
            obj["_source_line"] = line_no
            records.append(obj)
    return records


def validate_record(record: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(record.get("id"), str) or not record["id"].strip():
        errors.append("missing_id")
    if not isinstance(record.get("task"), str) or not record["task"].strip():
        errors.append("missing_task")

    languages = record.get("languages")
    if not isinstance(languages, list) or not languages:
        errors.append("invalid_languages")
        languages = []
    elif any(not isinstance(x, str) or x not in LANGUAGES for x in languages):
        errors.append("unsupported_language_code")
    elif len(set(languages)) != len(languages):
        errors.append("duplicate_language_label")

    messages = record.get("messages")
    if not isinstance(messages, list) or len(messages) < 2:
        errors.append("invalid_messages")
        messages = []
    roles = []
    if messages:
        for item in messages:
            if not isinstance(item, dict):
                errors.append("invalid_message_object")
                continue
            role = item.get("role")
            content = item.get("content")
            if role not in ROLE_SET:
                errors.append("invalid_message_role")
            else:
                roles.append(role)
            if not isinstance(content, str) or not content.strip():
                errors.append("empty_message_content")
        if "user" not in roles:
            errors.append("missing_user_message")
        if "assistant" not in roles:
            errors.append("missing_assistant_message")

    if record.get("review_status") != "approved":
        errors.append("not_approved")

    native = record.get("native_review")
    if not isinstance(native, dict):
        errors.append("missing_native_review_attestation")
    else:
        required_strings = (
            "reviewer", "reviewed_at", "evidence_reference"
        )
        for key in required_strings:
            if not isinstance(native.get(key), str) or not native[key].strip():
                errors.append("native_review_missing_" + key)
        if native.get("decision") != "approved":
            errors.append("native_review_not_approved")
        if native.get("reviewer_role") != "native_speaker_reviewer":
            errors.append("native_reviewer_role_not_verified")
        reviewed_languages = native.get("languages")
        if not isinstance(reviewed_languages, list) or not reviewed_languages:
            errors.append("native_review_languages_missing")
        elif (
            any(not isinstance(x, str) or x not in LANGUAGES for x in reviewed_languages)
            or not set(languages).issubset(set(reviewed_languages))
        ):
            errors.append("native_review_does_not_cover_record_languages")
        reviewed_at = native.get("reviewed_at")
        try:
            parsed_review_time = datetime.fromisoformat(
                reviewed_at.strip().replace("Z", "+00:00")
            ) if isinstance(reviewed_at, str) else None
            if parsed_review_time is None or parsed_review_time.tzinfo is None:
                errors.append("native_review_timestamp_invalid")
        except ValueError:
            errors.append("native_review_timestamp_invalid")

    # Only records emitted by the isolated review importer may enter SFT.
    if not isinstance(record.get("_native_review_queue_id"), str) or not record.get("_native_review_queue_id", "").strip():
        errors.append("missing_verified_review_import_provenance")
    if not isinstance(record.get("_native_review_source"), dict):
        errors.append("missing_verified_review_source_provenance")

    return sorted(set(errors))


def assign_splits(groups: list[dict[str, Any]], ratios: dict[str, float], seed: int) -> dict[str, str]:
    """Deterministic group-level assignment; identical conversations cannot leak."""
    names = ("train", "validation", "test")
    cumulative = (ratios["train"], ratios["train"] + ratios["validation"])
    assignments = {}
    for group in groups:
        digest = hashlib.sha256(f"{seed}:{group['fingerprint']}".encode()).hexdigest()
        point = int(digest[:16], 16) / float(16**16)
        split = names[0] if point < cumulative[0] else names[1] if point < cumulative[1] else names[2]
        assignments[group["fingerprint"]] = split
    return assignments


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Project root directory")
    parser.add_argument("--output", type=Path, default=Path("data/instruction_sft_v1_prepared"))
    parser.add_argument("--seed", type=int, default=20261210)
    parser.add_argument("--train-ratio", type=float, default=0.8)
    parser.add_argument("--validation-ratio", type=float, default=0.1)
    parser.add_argument("--test-ratio", type=float, default=0.1)
    parser.add_argument("--write", action="store_true", help="Write isolated outputs; default is dry-run")
    args = parser.parse_args()

    root = args.root.resolve()
    if not root.is_dir():
        print(f"ERROR: project root does not exist: {root}", file=sys.stderr)
        return 2

    ratios = {
        "train": args.train_ratio,
        "validation": args.validation_ratio,
        "test": args.test_ratio,
    }
    if any(value <= 0 for value in ratios.values()) or abs(sum(ratios.values()) - 1.0) > 1e-9:
        print("ERROR: split ratios must all be positive and sum to 1.0", file=sys.stderr)
        return 2

    output = args.output if args.output.is_absolute() else root / args.output
    output = output.resolve()
    if output == root or root not in output.parents:
        print("ERROR: output must be a separate directory inside project root", file=sys.stderr)
        return 2
    if args.write and output.exists() and any(output.iterdir()):
        print(f"ERROR: refusing to overwrite non-empty output directory: {output}", file=sys.stderr)
        return 2

    report: Counter = Counter()
    candidates: list[Path] = []
    for relative in DEFAULT_SOURCES:
        source = root / relative
        if source.is_dir():
            candidates.extend(sorted(source.rglob("*.jsonl")))
        else:
            report["missing_source_directories"] += 1

    # Explicitly exclude empty files and do not scan merged queues or pending/rejected directories.
    candidates = [p for p in candidates if p.is_file() and p.stat().st_size > 0]
    report["source_files"] = len(candidates)
    if not candidates:
        print("BLOCKED: no non-empty approved source JSONL files found.")
        return 1

    all_records: list[dict[str, Any]] = []
    for path in candidates:
        all_records.extend(load_jsonl(path, report))
    report["records_read"] = len(all_records)

    eligible: list[dict[str, Any]] = []
    rejected_reasons: Counter = Counter()
    for record in all_records:
        errors = validate_record(record)
        if errors:
            rejected_reasons.update(errors)
            report["records_rejected"] += 1
        else:
            eligible.append(record)
    report["records_passing_schema_and_review_gate"] = len(eligible)

    # Deduplicate by full normalized conversation, not by filename or record ID.
    unique: dict[str, dict[str, Any]] = {}
    duplicate_count = 0
    for record in eligible:
        fingerprint = conversation_fingerprint(record["messages"])
        if fingerprint in unique:
            duplicate_count += 1
            continue
        unique[fingerprint] = record
        record["_fingerprint"] = fingerprint
    report["exact_duplicate_records_removed_from_output"] = duplicate_count
    report["unique_eligible_conversations"] = len(unique)

    groups = [{"fingerprint": key} for key in sorted(unique)]
    assignments = assign_splits(groups, ratios, args.seed)
    output_records: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for fingerprint, record in unique.items():
        split = assignments[fingerprint]
        clean = {
            "id": record["id"],
            "task": record["task"],
            "languages": record["languages"],
            "messages": record["messages"],
            "review_status": record["review_status"],
            "quality_review": record.get("quality_review", {}),
            "native_review": record["native_review"],
            "conversation_sha256": fingerprint,
            "source_file": str(Path(record["_source_file"]).relative_to(root)),
            "source_line": record["_source_line"],
        }
        output_records[split].append(clean)

    split_counts = {name: len(output_records[name]) for name in ("train", "validation", "test")}
    language_counts = {
        name: dict(Counter(lang for rec in output_records[name] for lang in rec["languages"]))
        for name in ("train", "validation", "test")
    }
    task_counts = {
        name: dict(Counter(rec["task"] for rec in output_records[name]))
        for name in ("train", "validation", "test")
    }

    print("=" * 68)
    print("TFAI INSTRUCTION SFT V1 — DATASET PREPARATION PREFLIGHT")
    print("=" * 68)
    print("Mode:", "WRITE" if args.write else "DRY-RUN (no files will be written)")
    print("Source files:", report["source_files"])
    print("Records read:", report["records_read"])
    print("Malformed JSON:", report["malformed_json"])
    print("Records rejected:", report["records_rejected"])
    print("Rejection reasons:", json.dumps(dict(sorted(rejected_reasons.items())), ensure_ascii=False))
    print("Eligible before deduplication:", report["records_passing_schema_and_review_gate"])
    print("Exact duplicates excluded:", duplicate_count)
    print("Unique eligible conversations:", len(unique))
    print("Split counts:", json.dumps(split_counts))
    print("Language counts:", json.dumps(language_counts, ensure_ascii=False))
    print("Task counts:", json.dumps(task_counts, ensure_ascii=False))
    print("Output:", output)
    print("Existing source files/checkpoints are never modified by this script.")

    if not unique:
        print("BLOCKED: no records passed the schema + explicit native-review gate.")
        print("No output directory or files created.")
        return 1

    if not args.write:
        print("DRY-RUN COMPLETE. Re-run with --write only after reviewing the report.")
        return 0

    output.mkdir(parents=True, exist_ok=True)
    for split, records in output_records.items():
        destination = output / f"{split}.jsonl"
        with destination.open("x", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    manifest = {
        "dataset": "TFAI_instruction_sft_v1_prepared",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "seed": args.seed,
        "ratios": ratios,
        "source_directories": list(DEFAULT_SOURCES),
        "source_files": [str(p.relative_to(root)) for p in candidates],
        "records_read": report["records_read"],
        "records_rejected": report["records_rejected"],
        "rejection_reasons": dict(rejected_reasons),
        "duplicates_excluded": duplicate_count,
        "unique_eligible_conversations": len(unique),
        "split_counts": split_counts,
        "language_counts": language_counts,
        "task_counts": task_counts,
        "native_review_gate": "explicit_attestation_required",
        "source_files_modified": False,
        "training_started": False,
    }
    with (output / "manifest.json").open("x", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    print("WRITE COMPLETE:", output)
    print("Training was not started.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
