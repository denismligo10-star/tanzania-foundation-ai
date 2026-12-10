#!/usr/bin/env python3
"""Create and audit an isolated native-speaker review queue for TFAI SFT V1.

Default mode is read-only. --write creates copies and blank review forms under
an isolated output directory. It never edits source JSONL files or creates a
native_review attestation. --audit inspects an existing queue read-only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SOURCE_DIRS = (
    "data/instruction/approved",
    "data/instruction/approved_v3",
    "data/instruction_v1/approved",
)
DEFAULT_OUTPUT = Path("data/instruction_native_review_queue_v1")
SUPPORTED_LANGUAGES = {"swa", "eng", "hau", "yor", "ibo", "amh", "zul"}
REVIEW_DECISIONS = {"approved", "rejected", "needs_revision"}


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def queue_id(relative_path: str, line_no: int, record: dict[str, Any]) -> str:
    material = f"{relative_path}:{line_no}:{record.get('id', '')}"
    return "TFAI-NR-" + hashlib.sha256(material.encode("utf-8")).hexdigest()[:16].upper()


def read_sources(root: Path) -> tuple[list[dict[str, Any]], Counter, list[str]]:
    items: list[dict[str, Any]] = []
    stats: Counter = Counter()
    source_files: list[str] = []

    for relative_dir in SOURCE_DIRS:
        directory = root / relative_dir
        if not directory.is_dir():
            stats["missing_source_directories"] += 1
            continue
        for path in sorted(directory.rglob("*.jsonl")):
            if not path.is_file() or path.stat().st_size == 0:
                continue
            rel = path.relative_to(root).as_posix()
            source_files.append(rel)
            with path.open("r", encoding="utf-8") as handle:
                for line_no, raw in enumerate(handle, 1):
                    if not raw.strip():
                        continue
                    stats["nonempty_lines"] += 1
                    try:
                        record = json.loads(raw)
                    except json.JSONDecodeError:
                        stats["malformed_json"] += 1
                        continue
                    if not isinstance(record, dict):
                        stats["non_object_json"] += 1
                        continue
                    languages = record.get("languages")
                    valid_languages = (
                        isinstance(languages, list)
                        and bool(languages)
                        and all(isinstance(x, str) and x in SUPPORTED_LANGUAGES for x in languages)
                        and len(set(languages)) == len(languages)
                    )
                    if not valid_languages:
                        stats["invalid_language_records"] += 1
                        continue
                    items.append({
                        "queue_id": queue_id(rel, line_no, record),
                        "source": {"file": rel, "line": line_no},
                        "source_record": record,
                        "review_template": {
                            "status": "pending_native_review",
                            "reviewer": "",
                            "reviewer_role": "",
                            "reviewed_at": "",
                            "languages_reviewed": list(languages),
                            "decision": "",
                            "evidence_reference": "",
                            "meaning_notes": "",
                            "grammar_and_naturalness_notes": "",
                            "factual_or_translation_accuracy_notes": "",
                            "required_decisions": sorted(REVIEW_DECISIONS),
                            "attestation_notice": (
                                "Complete only after a real review. Do not copy or invent "
                                "reviewer identity, dates, evidence, or approval."
                            ),
                        },
                    })
                    stats["records_queued"] += 1

    return items, stats, source_files


def safe_output(root: Path, requested: Path) -> Path:
    output = requested if requested.is_absolute() else root / requested
    output = output.resolve()
    if output == root or root not in output.parents:
        raise ValueError("Output must be a separate directory inside the project root.")
    return output


def audit_queue(output: Path) -> int:
    queue_file = output / "queue.jsonl"
    if not queue_file.is_file():
        print(f"BLOCKED: queue file not found: {queue_file}")
        return 1

    stats: Counter = Counter()
    errors: list[str] = []
    seen_ids: set[str] = set()

    with queue_file.open("r", encoding="utf-8") as handle:
        for line_no, raw in enumerate(handle, 1):
            if not raw.strip():
                continue
            try:
                item = json.loads(raw)
            except json.JSONDecodeError:
                stats["malformed_queue_json"] += 1
                errors.append(f"line {line_no}: malformed JSON")
                continue
            if not isinstance(item, dict):
                errors.append(f"line {line_no}: queue item is not an object")
                continue
            stats["queue_records"] += 1
            qid = item.get("queue_id")
            if not isinstance(qid, str) or not qid:
                errors.append(f"line {line_no}: missing queue_id")
            elif qid in seen_ids:
                errors.append(f"line {line_no}: duplicate queue_id {qid}")
            else:
                seen_ids.add(qid)

            source_record = item.get("source_record")
            template = item.get("review_template")
            if not isinstance(source_record, dict):
                errors.append(f"line {line_no}: source_record is not an object")
                continue
            if not isinstance(template, dict):
                errors.append(f"line {line_no}: review_template is missing")
                continue

            languages = source_record.get("languages")
            if not isinstance(languages, list) or not languages:
                errors.append(f"line {line_no}: source languages missing")
            elif template.get("languages_reviewed") != languages:
                errors.append(f"line {line_no}: review language scope differs from source")

            # Queue templates must remain blank; the generator must never manufacture attestation.
            for field in ("reviewer", "reviewer_role", "reviewed_at", "decision", "evidence_reference"):
                if template.get(field) != "":
                    errors.append(f"line {line_no}: template field {field} is not blank")
            if template.get("status") != "pending_native_review":
                errors.append(f"line {line_no}: unexpected template status")
            if "native_review" in item:
                errors.append(f"line {line_no}: top-level native_review must not be generated")
            stats["templates_pending"] += 1

    print("=" * 68)
    print("TFAI NATIVE REVIEW QUEUE — READ-ONLY AUDIT")
    print("=" * 68)
    print("Queue:", output)
    print("Counts:", json.dumps(dict(stats), ensure_ascii=False, sort_keys=True))
    print("Errors:", len(errors))
    for error in errors[:100]:
        print(" -", error)
    if errors:
        print("AUDIT: FAIL")
        return 1
    if stats["queue_records"] == 0:
        print("AUDIT: BLOCKED — queue contains no records")
        return 1
    print("AUDIT: PASS — queue structure is safe; this does NOT approve any record.")
    print("SFT eligibility remains blocked until real native-speaker review is completed.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="TFAI project root")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="Write isolated queue copies")
    mode.add_argument("--audit", action="store_true", help="Audit an existing queue read-only")
    args = parser.parse_args()

    root = args.root.resolve()
    if not root.is_dir():
        print(f"ERROR: project root does not exist: {root}", file=sys.stderr)
        return 2
    try:
        output = safe_output(root, args.output)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.audit:
        return audit_queue(output)

    if args.write and output.exists():
        if not output.is_dir() or any(output.iterdir()):
            print(f"ERROR: refusing to overwrite existing/non-empty output: {output}", file=sys.stderr)
            return 2

    items, stats, source_files = read_sources(root)
    print("=" * 68)
    print("TFAI NATIVE REVIEW QUEUE GENERATOR")
    print("Mode:", "WRITE" if args.write else "DRY-RUN (read-only)")
    print("=" * 68)
    print("Source directories:", json.dumps(list(SOURCE_DIRS)))
    print("Non-empty source files:", len(source_files))
    print("Source files:", json.dumps(source_files, ensure_ascii=False))
    print("Source scan:", json.dumps(dict(stats), ensure_ascii=False, sort_keys=True))
    print("Queue records planned:", len(items))
    print("Output:", output)
    print("Original source files will not be modified.")
    print("No native_review attestation will be created.")

    if not items:
        print("BLOCKED: no eligible JSON object with supported language labels was found.")
        return 1
    if not args.write:
        print("DRY-RUN COMPLETE. Review this report before rerunning with --write.")
        return 0

    output.mkdir(parents=True, exist_ok=False)
    queue_path = output / "queue.jsonl"
    with queue_path.open("x", encoding="utf-8") as handle:
        for item in items:
            handle.write(canonical_json(item) + "\n")

    manifest = {
        "dataset": "TFAI_native_review_queue_v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_directories": list(SOURCE_DIRS),
        "source_files": source_files,
        "source_files_modified": False,
        "source_records_modified": False,
        "records_queued": len(items),
        "scan_counts": dict(stats),
        "review_attestations_created": 0,
        "training_started": False,
        "sft_eligibility": "blocked_until_real_native_review_and_separate_sft_preflight",
    }
    with (output / "manifest.json").open("x", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    print("WRITE COMPLETE:", output)
    print("Next: rerun this script with --audit. No training was started.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
