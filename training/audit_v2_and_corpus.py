#!/usr/bin/env python3
"""Read-only TFAI V2 provenance and corpus quality audit.

This script never writes to datasets, tokenizers, checkpoints, or model weights.
It writes only an optional JSON report when --output is supplied.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

LANGUAGES = ("swa", "eng", "hau", "yor", "ibo", "amh", "zul")
TEXT_KEYS = ("text", "content", "document", "body", "article", "sentence")
SCRAPE_PATTERNS = {
    "navigation_or_ads": re.compile(
        r"\b(pay attention|click see first|your support matters|install latest app|"
        r"subscribe now|read more|advertisement|cookie policy)\b", re.I
    ),
    "markup_or_shortcodes": re.compile(
        r"(\[[A-Za-z_]+_[A-Za-z_]+|\]\s*\(|<\s*/?\s*(div|script|iframe)\b)", re.I
    ),
    "url_or_domain_heavy": re.compile(r"https?://|www\.", re.I),
    "adult_content_flag": re.compile(
        r"\b(pornography|sexual positions|sex positions|explicit sexual|"
        r"adult content|nude|erotic)\b", re.I
    ),
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def first_text(record: dict[str, Any]) -> str:
    for key in TEXT_KEYS:
        value = record.get(key)
        if isinstance(value, str):
            return value.strip()
    messages = record.get("messages")
    if isinstance(messages, list):
        return "\n".join(
            str(item.get("content", "")).strip()
            for item in messages if isinstance(item, dict)
        ).strip()
    return ""


def audit_jsonl(path: Path) -> dict[str, Any]:
    total = empty = malformed = 0
    exact_hashes: set[str] = set()
    duplicate_records = 0
    status_counts: collections.Counter[str] = collections.Counter()
    task_counts: collections.Counter[str] = collections.Counter()
    flags: collections.Counter[str] = collections.Counter()
    text_chars = 0
    samples: list[str] = []

    with path.open("r", encoding="utf-8", errors="replace") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                malformed += 1
                continue
            if not isinstance(record, dict):
                malformed += 1
                continue
            total += 1
            status = str(record.get("review_status", record.get("status", "MISSING"))).casefold()
            status_counts[status] += 1
            task_counts[str(record.get("task", "UNSPECIFIED"))] += 1
            text = first_text(record)
            if not text:
                empty += 1
                continue
            text_chars += len(text)
            normalized = re.sub(r"\\s+", " ", unicodedata.normalize("NFC", text).casefold()).strip()
            digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
            if digest in exact_hashes:
                duplicate_records += 1
            else:
                exact_hashes.add(digest)
            for name, pattern in SCRAPE_PATTERNS.items():
                if pattern.search(text):
                    flags[name] += 1
            if len(samples) < 2:
                samples.append(text[:220].replace("\n", " "))

    return {
        "path": str(path),
        "records": total,
        "malformed_json": malformed,
        "empty_text": empty,
        "characters": text_chars,
        "unique_exact_texts": len(exact_hashes),
        "duplicate_text_records_after_first": duplicate_records,
        "review_status_counts": dict(status_counts),
        "task_counts": dict(task_counts),
        "content_flags_record_counts": dict(flags),
        "sample_excerpts": samples,
        "note": "Content flags are screening heuristics, not automatic rejection or language verification.",
    }


def discover_roots(project_root: Path, data_root: Path | None) -> list[Path]:
    candidates = [
        data_root,
        project_root / "data",
        Path("/content/drive/MyDrive/Tanzania-Foundation-AI/data"),
        Path("/content/gdrive/MyDrive/Tanzania-Foundation-AI/data"),
    ]
    found: list[Path] = []
    seen: set[str] = set()
    for item in candidates:
        if item is not None and item.is_dir():
            key = str(item.resolve())
            if key not in seen:
                found.append(item)
                seen.add(key)
    return found



def global_duplicate_scan(paths: list[Path]) -> dict[str, Any]:
    """Find exact normalized duplicates across languages and train/val/test splits."""
    groups: dict[str, list[dict[str, str]]] = collections.defaultdict(list)
    for path in paths:
        try:
            parts = path.parts
            # Expected layout: corpus/language/split.jsonl
            language = parts[-2] if len(parts) >= 2 else "unknown"
            split = path.stem
            corpus = parts[-3] if len(parts) >= 3 else "unknown"
            with path.open("r", encoding="utf-8", errors="replace") as stream:
                for line in stream:
                    if not line.strip():
                        continue
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(record, dict):
                        continue
                    text = first_text(record)
                    if not text:
                        continue
                    normalized = re.sub(
                        r"\s+", " ",
                        unicodedata.normalize("NFC", text).casefold()
                    ).strip()
                    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
                    groups[f"{corpus}:{digest}"].append({
                        "language": language,
                        "split": split,
                        "path": str(path),
                    })
        except OSError:
            continue

    duplicate_groups = []
    cross_language_groups = 0
    split_leakage_groups = 0
    for key, entries in groups.items():
        if len(entries) < 2:
            continue
        languages = {entry["language"] for entry in entries}
        splits = {entry["split"] for entry in entries}
        cross_language = len(languages) > 1
        split_leakage = len(splits) > 1
        cross_language_groups += int(cross_language)
        split_leakage_groups += int(split_leakage)
        if len(duplicate_groups) < 25:
            duplicate_groups.append({
                "corpus": key.split(":", 1)[0],
                "occurrences": len(entries),
                "cross_language": cross_language,
                "cross_split": split_leakage,
                "locations": entries[:10],
            })
    return {
        "duplicate_groups": sum(1 for entries in groups.values() if len(entries) > 1),
        "cross_language_duplicate_groups": cross_language_groups,
        "cross_split_leakage_groups": split_leakage_groups,
        "sample_groups_max_25": duplicate_groups,
        "normalization": "Unicode NFC, casefold, collapse whitespace",
    }


def checkpoint_metadata(path: Path) -> dict[str, Any]:
    result: dict[str, Any] = {
        "path": str(path),
        "exists": path.is_file(),
    }
    if not path.is_file():
        return result
    result["size_bytes"] = path.stat().st_size
    result["sha256"] = sha256_file(path)
    try:
        import torch
        payload = torch.load(path, map_location="cpu", weights_only=True)
        if isinstance(payload, dict):
            result["top_level_keys"] = sorted(str(key) for key in payload.keys())
            for key in ("step", "best_val_loss", "config"):
                value = payload.get(key)
                if isinstance(value, (str, int, float, bool, dict, list, type(None))):
                    result[key] = value
            state = payload.get("model", payload.get("state_dict", payload))
            if isinstance(state, dict):
                result["state_dict_tensor_count"] = sum(
                    1 for value in state.values() if hasattr(value, "shape")
                )
                result["state_dict_key_count"] = len(state)
        else:
            result["payload_type"] = type(payload).__name__
    except Exception as exc:
        result["metadata_load_error"] = (
            f"{type(exc).__name__}: {exc}. No unsafe pickle fallback was attempted."
        )
    return result


def scan_training_references(project_root: Path) -> list[dict[str, Any]]:
    needles = (
        "train.bin", "val.bin", "processed_v2", "data/processed",
        "cleaned_final", "cleaned_v3", "latest_checkpoint",
        "checkpoints_v2", "tokenizer.json", "best_val_loss",
    )
    rows = []
    scan_dirs = [project_root / "src", project_root / "training",
                 project_root / "scripts", project_root / "backend"]
    for folder in scan_dirs:
        if not folder.is_dir():
            continue
        for path in folder.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in {".py", ".ipynb", ".json", ".yaml", ".yml", ".toml"}:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            matches = [needle for needle in needles if needle.casefold() in text.casefold()]
            if matches:
                rows.append({"file": str(path), "matches": matches})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--data-root", type=Path, default=None,
                        help="Directory containing cleaned_final/cleaned_v3 and processed datasets.")
    parser.add_argument("--checkpoint", type=Path,
                        default=Path("/content/drive/MyDrive/Tanzania-Foundation-AI/models/checkpoints_v2/latest_checkpoint.pt"))
    parser.add_argument("--output", type=Path, default=None,
                        help="Optional JSON report path. Only this report file is written.")
    args = parser.parse_args()

    project = args.project_root.resolve()
    report: dict[str, Any] = {
        "audit": "TFAI V2 provenance and data quality",
        "read_only": True,
        "project_root": str(project),
        "checkpoint": checkpoint_metadata(args.checkpoint),
        "tokenizers": [],
        "training_references": scan_training_references(project),
        "data_roots": [],
        "corpora": [],
        "metadata_files": [],
        "conclusions": [
            "File references do not prove that a file was used for a particular checkpoint.",
            "A checkpoint's training dataset can only be confirmed from a reproducible run manifest/log or equivalent provenance record.",
            "Content flags and script checks are screening aids; native-speaker review is required.",
        ],
    }

    tokenizer_candidates = [
        project / "backend/model/tokenizer.json",
        project / "models/tokenizer/tokenizer.json",
        project / "src/model/tokenizer/tokenizer.json",
    ]
    seen_tokenizers: set[str] = set()
    for path in tokenizer_candidates:
        if path.is_file():
            key = str(path.resolve())
            if key not in seen_tokenizers:
                item = {"path": str(path), "size_bytes": path.stat().st_size,
                        "sha256": sha256_file(path)}
                try:
                    from tokenizers import Tokenizer
                    tokenizer = Tokenizer.from_file(str(path))
                    item["vocab_size"] = tokenizer.get_vocab_size()
                    tests = [
                        "Habari Tanzania Foundation AI",
                        "Eleza maana ya Artificial Intelligence.",
                        "What is Artificial Intelligence?",
                        "Tanzania ni nchi iliyopo Afrika Mashariki.",
                    ]
                    item["round_trip"] = [
                        {"input": sample, "decoded": tokenizer.decode(tokenizer.encode(sample).ids),
                         "pass": tokenizer.decode(tokenizer.encode(sample).ids) == sample}
                        for sample in tests
                    ]
                except ImportError:
                    item["round_trip_note"] = "Install tokenizers to run round-trip checks."
                except Exception as exc:
                    item["tokenizer_error"] = f"{type(exc).__name__}: {exc}"
                report["tokenizers"].append(item)
                seen_tokenizers.add(key)

    for root in discover_roots(project, args.data_root):
        report["data_roots"].append(str(root))
        for name in ("dataset_info.json",):
            path = root / name
            if path.is_file():
                try:
                    report["metadata_files"].append({
                        "path": str(path),
                        "json": json.loads(path.read_text(encoding="utf-8"))
                    })
                except Exception as exc:
                    report["metadata_files"].append({"path": str(path), "error": str(exc)})

        corpus_paths: list[Path] = []
        corpus_paths_by_name: dict[str, list[Path]] = collections.defaultdict(list)
        for folder_name in ("cleaned_final", "cleaned_v3", "cleaned_v2"):
            folder = root / folder_name
            if not folder.is_dir():
                continue
            for language in LANGUAGES:
                for split in ("train", "val", "validation", "test"):
                    path = folder / language / f"{split}.jsonl"
                    if path.is_file():
                        corpus_paths.append(path)
                        corpus_paths_by_name[folder_name].append(path)
                        result = audit_jsonl(path)
                        result.update({"corpus": folder_name, "language": language, "split": split})
                        report["corpora"].append(result)

        report["global_duplicate_scans"] = [
            {"corpus": name, **global_duplicate_scan(paths)}
            for name, paths in corpus_paths_by_name.items()
        ]

        for relative in (
            "processed/dataset_info.json", "processed_v2/dataset_info.json",
            "reports/cleaning_report_v3.json",
            "instruction/merged_v2/manifest.json",
        ):
            path = root / relative
            if path.is_file():
                try:
                    report["metadata_files"].append({
                        "path": str(path),
                        "json": json.loads(path.read_text(encoding="utf-8"))
                    })
                except Exception as exc:
                    report["metadata_files"].append({"path": str(path), "error": str(exc)})

        instruction_root = root / "instruction"
        if instruction_root.is_dir():
            for path in sorted(instruction_root.rglob("*.jsonl")):
                result = audit_jsonl(path)
                result["dataset_type"] = "instruction"
                report.setdefault("instruction_files", []).append(result)

        for relative in (
            "processed/train.bin", "processed/val.bin",
            "processed_v2/train.bin", "processed_v2/val.bin",
        ):
            path = root / relative
            if path.is_file():
                report.setdefault("binary_datasets", []).append({
                    "path": str(path), "size_bytes": path.stat().st_size,
                    "sha256": sha256_file(path),
                })

    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
        print(f"\nJSON report saved to: {args.output}")


if __name__ == "__main__":
    main()
