#!/usr/bin/env python3
"""Build a non-production SFT V3 package only after every release gate passes.

This tool never trains a model, edits the V2 checkpoint, changes Render, or
creates review approvals. On a blocked run it writes a diagnostic report only.
"""
from __future__ import annotations
import argparse, hashlib, json, shutil, sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from training.approval import unique_approved  # noqa: E402
LANGUAGES = ("swa", "eng", "hau", "yor", "ibo", "amh", "zul")

def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def read_jsonl(path: Path) -> list[dict[str, Any]]:
    paths = sorted(path.rglob("*.jsonl")) if path.is_dir() else [path]
    rows = []
    for file_path in paths:
        with file_path.open(encoding="utf-8") as stream:
            for number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                item = json.loads(line)
                if not isinstance(item, dict):
                    raise ValueError(f"Expected JSON object at {file_path}:{number}")
                rows.append(item)
    return rows

def identity(record: dict[str, Any]) -> str:
    # Match approval.unique_approved and evaluate_sft_v3: records without an
    # explicit ID receive a deterministic content hash rather than crashing.
    value = str(record.get("id") or "").strip()
    if value:
        return value
    return hashlib.sha256(
        json.dumps(record, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()

def write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-dataset", type=Path, required=True)
    parser.add_argument("--test-dataset", type=Path, required=True)
    parser.add_argument("--base-checkpoint", type=Path, required=True)
    parser.add_argument("--candidate-checkpoint", type=Path, required=True)
    parser.add_argument("--evaluation-report", type=Path, required=True)
    parser.add_argument("--human-review-report", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=ROOT / "backend/model/config.json")
    parser.add_argument("--tokenizer", type=Path, default=ROOT / "backend/model/tokenizer.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts/sft_v3_render_candidate")
    parser.add_argument("--report", type=Path, default=ROOT / "artifacts/sft_v3_release_preflight.json")
    parser.add_argument("--min-train-records", type=int, default=32)
    parser.add_argument("--min-test-records", type=int, default=20)
    args = parser.parse_args()

    report = {
        "release_preflight": "TFAI SFT V3", "status": "BLOCKED",
        "package_created": False, "render_deployed": False,
        "production_weights_modified": False,
        "human_review_performed_by_this_script": False,
        "gates": {}, "blockers": []
    }
    required = {
        "train_dataset": args.train_dataset, "test_dataset": args.test_dataset,
        "base_checkpoint": args.base_checkpoint, "candidate_checkpoint": args.candidate_checkpoint,
        "evaluation_report": args.evaluation_report, "human_review_report": args.human_review_report,
        "config": args.config, "tokenizer": args.tokenizer
    }
    missing = [name for name, path in required.items() if not path.exists()]
    report["gates"]["required_files_exist"] = not missing
    if missing:
        report["blockers"].append("Missing inputs: " + ", ".join(missing))

    if not missing:
        train_rows, test_rows = read_jsonl(args.train_dataset), read_jsonl(args.test_dataset)
        train_approved, test_approved = unique_approved(train_rows), unique_approved(test_rows)
        train_ids = {identity(row) for row in train_approved}
        test_ids = {identity(row) for row in test_approved}
        overlap = sorted(train_ids & test_ids)
        report["data"] = {
            "train_records_total": len(train_rows),
            "train_native_review_approved_unique": len(train_approved),
            "test_records_total": len(test_rows),
            "test_native_review_approved_unique": len(test_approved),
            "train_test_id_overlap": len(overlap),
            "train_test_overlap_examples": overlap[:10],
            "train_languages": sorted({str(r.get("language") or r.get("languages") or "unknown") for r in train_approved}),
            "test_languages": sorted({str(r.get("language") or r.get("languages") or "unknown") for r in test_approved})
        }
        report["gates"]["strict_train_approval"] = len(train_approved) >= args.min_train_records
        report["gates"]["strict_test_approval"] = len(test_approved) >= args.min_test_records
        report["gates"]["independent_train_test_ids"] = not overlap
        if not report["gates"]["strict_train_approval"]:
            report["blockers"].append(f"Need {args.min_train_records} unique native-reviewed approved train records; found {len(train_approved)}.")
        if not report["gates"]["strict_test_approval"]:
            report["blockers"].append(f"Need {args.min_test_records} unique native-reviewed approved held-out test records; found {len(test_approved)}.")
        if overlap:
            report["blockers"].append("Train/test record ID overlap detected.")

        base_hash, candidate_hash = sha256(args.base_checkpoint), sha256(args.candidate_checkpoint)
        report["hashes"] = {
            "base_checkpoint_sha256": base_hash,
            "candidate_checkpoint_sha256": candidate_hash,
            "test_dataset_sha256": sha256(args.test_dataset) if args.test_dataset.is_file() else None,
            "config_sha256": sha256(args.config), "tokenizer_sha256": sha256(args.tokenizer)
        }
        evaluation = json.loads(args.evaluation_report.read_text(encoding="utf-8"))
        eval_ok = (
            evaluation.get("candidate_checkpoint_sha256") == candidate_hash
            and evaluation.get("base_checkpoint_sha256") == base_hash
            and int(evaluation.get("test_records", 0)) == len(test_approved)
            and int(evaluation.get("test_turns", 0)) > 0
        )
        report["gates"]["evaluation_matches_artifacts_and_test_count"] = eval_ok
        if not eval_ok:
            report["blockers"].append("Evaluation report is stale or does not match exact checkpoint hashes and approved test-record count.")

        review = json.loads(args.human_review_report.read_text(encoding="utf-8"))
        language_results = review.get("language_results", {})
        languages_ok = all(
            isinstance(language_results.get(lang), dict)
            and int(language_results[lang].get("reviewed", 0)) > 0
            and language_results[lang].get("pass") is True for lang in LANGUAGES
        )
        review_ok = (
            review.get("status") == "completed" and review.get("blind_review") is True
            and review.get("overall_pass") is True
            and review.get("candidate_checkpoint_sha256") == candidate_hash
            and bool(review.get("reviewers")) and all(str(x).strip() for x in review.get("reviewers", []))
            and languages_ok
        )
        report["gates"]["independent_blind_human_review_all_seven_languages"] = review_ok
        if not review_ok:
            report["blockers"].append("A completed blind human review tied to this candidate hash, with passing reviews in all seven languages, is required.")
        report["gates"]["candidate_and_base_are_distinct"] = candidate_hash != base_hash
        if candidate_hash == base_hash:
            report["blockers"].append("Candidate checkpoint hash equals the V2 base checkpoint hash.")

    if not report["blockers"]:
        staging = args.output_dir
        if staging.resolve() == (ROOT / "backend/model").resolve():
            raise ValueError("Refusing to write a candidate package into the production model directory.")
        staging.mkdir(parents=True, exist_ok=True)
        shutil.copy2(args.candidate_checkpoint, staging / "tfai_weights.pt")
        shutil.copy2(args.config, staging / "config.json")
        shutil.copy2(args.tokenizer, staging / "tokenizer.json")
        manifest = {
            "model_name": "Tanzania Foundation AI", "candidate_type": "SFT V3",
            "production": False, "base_checkpoint_sha256": sha256(args.base_checkpoint),
            "candidate_checkpoint_sha256": sha256(args.candidate_checkpoint),
            "config_sha256": sha256(args.config), "tokenizer_sha256": sha256(args.tokenizer),
            "evaluation_report_sha256": sha256(args.evaluation_report),
            "human_review_report_sha256": sha256(args.human_review_report),
            "languages": list(LANGUAGES),
            "render_action": "manual approval and deployment required; this script does not deploy"
        }
        write_report(staging / "release_manifest.json", manifest)
        report["status"], report["package_created"] = "PREPARED_NOT_DEPLOYED", True
        report["package_path"] = str(staging)
    write_report(args.report, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["package_created"] else 2

if __name__ == "__main__":
    raise SystemExit(main())
