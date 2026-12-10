#!/usr/bin/env python3
"""Validate completed native-speaker reviews and stage approved copies for SFT.

Default mode is read-only. --write creates a separate verified dataset folder.
The queue and all original source files are never modified.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

SUPPORTED_LANGUAGES = {"swa", "eng", "hau", "yor", "ibo", "amh", "zul"}
DECISIONS = {"approved", "rejected", "needs_revision"}
DEFAULT_QUEUE = Path("data/instruction_native_review_queue_v1")
DEFAULT_OUTPUT = Path("data/instruction_native_review_verified_v1")


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def parse_reviewed_at(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def validate_item(item: Any, line_no: int) -> tuple[list[str], dict[str, Any] | None]:
    errors: list[str] = []
    if not isinstance(item, dict):
        return [f"line_{line_no}:queue_item_not_object"], None

    source = item.get("source_record")
    template = item.get("review_template")
    if not isinstance(source, dict):
        return [f"line_{line_no}:source_record_missing"], None
    if not isinstance(template, dict):
        return [f"line_{line_no}:review_template_missing"], None

    languages = source.get("languages")
    if (
        not isinstance(languages, list) or not languages
        or any(not isinstance(x, str) or x not in SUPPORTED_LANGUAGES for x in languages)
        or len(set(languages)) != len(languages)
    ):
        errors.append(f"line_{line_no}:source_languages_invalid")
        languages = []

    decision = template.get("decision")
    if not isinstance(decision, str) or decision not in DECISIONS:
        return [f"line_{line_no}:review_pending_or_invalid_decision"], None

    reviewer = template.get("reviewer")
    if not isinstance(reviewer, str) or not reviewer.strip():
        errors.append(f"line_{line_no}:reviewer_missing")
    if template.get("reviewer_role") != "native_speaker_reviewer":
        errors.append(f"line_{line_no}:reviewer_role_not_native_speaker")
    if not parse_reviewed_at(template.get("reviewed_at")):
        errors.append(f"line_{line_no}:reviewed_at_must_be_iso8601_with_timezone")
    evidence = template.get("evidence_reference")
    if not isinstance(evidence, str) or not evidence.strip():
        errors.append(f"line_{line_no}:evidence_reference_missing")

    reviewed_languages = template.get("languages_reviewed")
    if (
        not isinstance(reviewed_languages, list)
        or not reviewed_languages
        or any(not isinstance(x, str) or x not in SUPPORTED_LANGUAGES for x in reviewed_languages)
        or len(set(reviewed_languages)) != len(reviewed_languages)
        or not set(languages).issubset(set(reviewed_languages))
    ):
        errors.append(f"line_{line_no}:reviewed_languages_do_not_cover_source")

    if errors:
        return errors, None

    if decision != "approved":
        return [], None

    if source.get("review_status") != "approved":
        return [f"line_{line_no}:source_record_not_previously_approved"], None

    native_review = {
        "reviewer": reviewer.strip(),
        "reviewer_role": "native_speaker_reviewer",
        "reviewed_at": template["reviewed_at"].strip(),
        "evidence_reference": evidence.strip(),
        "decision": "approved",
        "languages": list(reviewed_languages),
        "meaning_notes": str(template.get("meaning_notes", "")).strip(),
        "grammar_and_naturalness_notes": str(template.get("grammar_and_naturalness_notes", "")).strip(),
        "factual_or_translation_accuracy_notes": str(
            template.get("factual_or_translation_accuracy_notes", "")
        ).strip(),
    }
    approved_copy = dict(source)
    if "native_review" in approved_copy:
        return [f"line_{line_no}:source_already_contains_native_review"], None
    approved_copy["native_review"] = native_review
    approved_copy["_native_review_queue_id"] = item.get("queue_id", "")
    approved_copy["_native_review_source"] = item.get("source", {})
    return [], approved_copy


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--queue", type=Path, default=DEFAULT_QUEUE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--write", action="store_true", help="Write verified copies; default is dry-run")
    args = parser.parse_args()

    root = args.root.resolve()
    queue_dir = args.queue if args.queue.is_absolute() else root / args.queue
    output = args.output if args.output.is_absolute() else root / args.output
    queue_dir, output = queue_dir.resolve(), output.resolve()

    if not root.is_dir():
        print(f"ERROR: project root not found: {root}", file=sys.stderr)
        return 2
    if queue_dir == root or root not in queue_dir.parents or output == root or root not in output.parents:
        print("ERROR: queue and output must be separate paths inside project root", file=sys.stderr)
        return 2
    if output == queue_dir or queue_dir in output.parents or output in queue_dir.parents:
        print("ERROR: queue and output paths must not overlap", file=sys.stderr)
        return 2

    queue_file = queue_dir / "queue.jsonl"
    if not queue_file.is_file():
        print(f"BLOCKED: queue file not found: {queue_file}")
        return 1
    if args.write and output.exists():
        print(f"ERROR: refusing to overwrite existing output: {output}", file=sys.stderr)
        return 2

    counts: Counter = Counter()
    errors: list[str] = []
    approved: list[dict[str, Any]] = []
    seen: set[str] = set()

    with queue_file.open("r", encoding="utf-8") as handle:
        for line_no, raw in enumerate(handle, 1):
            if not raw.strip():
                continue
            counts["queue_records"] += 1
            try:
                item = json.loads(raw)
            except json.JSONDecodeError:
                errors.append(f"line_{line_no}:malformed_json")
                continue
            if isinstance(item, dict):
                qid = item.get("queue_id")
                if not isinstance(qid, str) or not qid or qid in seen:
                    errors.append(f"line_{line_no}:missing_or_duplicate_queue_id")
                else:
                    seen.add(qid)
                template = item.get("review_template")
                decision = template.get("decision") if isinstance(template, dict) else None
                if decision not in DECISIONS:
                    counts["pending"] += 1
                    continue
                counts[decision] += 1

            item_errors, copy = validate_item(item, line_no)
            if item_errors:
                errors.extend(item_errors)
            elif copy is not None:
                approved.append(copy)

    counts["approved_copies_ready"] = len(approved)
    print("=" * 68)
    print("TFAI NATIVE REVIEW IMPORT — PREFLIGHT")
    print("Mode:", "WRITE" if args.write else "DRY-RUN (read-only)")
    print("Queue:", queue_file)
    print("Counts:", json.dumps(dict(counts), ensure_ascii=False, sort_keys=True))
    print("Validation errors:", len(errors))
    for error in errors[:100]:
        print(" -", error)
    print("Output:", output)
    print("Original source files and review queue will not be modified.")
    print("Only records with a complete, approved native-speaker review can be staged.")

    if errors:
        print("BLOCKED: fix invalid review entries before importing.")
        return 1
    if not approved:
        print("BLOCKED: no completed approved native reviews are ready for SFT.")
        return 1
    if not args.write:
        print("DRY-RUN PASS: review attestations are valid; rerun with --write to stage copies.")
        return 0

    approved_dir = output / "approved"
    approved_dir.mkdir(parents=True, exist_ok=False)
    destination = approved_dir / "native_reviewed.jsonl"
    with destination.open("x", encoding="utf-8") as handle:
        for record in approved:
            handle.write(canonical(record) + "\n")

    manifest = {
        "dataset": "TFAI_native_review_verified_v1",
        "created_at_utc": datetime.now().astimezone().isoformat(),
        "queue_file": str(queue_file.relative_to(root)),
        "queue_records": counts["queue_records"],
        "pending_records_not_imported": counts["pending"],
        "approved_records_staged": len(approved),
        "rejected_records_not_imported": counts["rejected"],
        "needs_revision_records_not_imported": counts["needs_revision"],
        "validation_errors": 0,
        "source_files_modified": False,
        "queue_modified": False,
        "training_started": False,
        "sft_preflight_required": True,
    }
    with (output / "manifest.json").open("x", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    print("WRITE COMPLETE:", destination)
    print("Approved records staged:", len(approved))
    print("Training started: NO")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
