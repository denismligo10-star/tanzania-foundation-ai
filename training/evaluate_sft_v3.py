#!/usr/bin/env python3
"""Compare TFAI base and SFT checkpoints on approved held-out instruction records."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

import torch
from tokenizers import Tokenizer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from model.transformer import TanzaniaFoundationAI  # noqa: E402
from conversation_context import build_chat_prompt  # noqa: E402


def load_records(path: Path) -> list[dict[str, Any]]:
    paths = sorted(path.rglob("*.jsonl")) if path.is_dir() else [path]
    found, seen = [], set()
    for file_path in paths:
        with file_path.open(encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                item = json.loads(line)
                status = str(item.get("review_status", item.get("status", ""))).casefold()
                quality = item.get("quality_review")
                language_review = str(quality.get("language_review", "")).casefold() if isinstance(quality, dict) else ""
                reviewer = str(quality.get("reviewer", "")).strip() if isinstance(quality, dict) else ""
                if (
                    status not in {"approved", "human_approved", "native_reviewed_approved"}
                    or language_review not in {
                        "native_speaker_reviewed",
                        "native_reviewed",
                        "verified_by_native_speaker",
                    }
                    or not reviewer
                ):
                    continue
                rid = str(item.get("id") or hashlib.sha256(
                    json.dumps(item, sort_keys=True, ensure_ascii=False).encode().utf-8
                ).hexdigest())
                if rid in seen:
                    continue
                seen.add(rid)
                found.append(item)
    return found


def make_eval_turns(records):
    rows = []
    for record in records:
        messages = record.get("messages", [])
        history = []
        current_user = None
        for msg in messages:
            role = str(msg.get("role", "")).casefold()
            content = str(msg.get("content", "")).strip()
            if not content:
                continue
            if role == "user":
                current_user = content
            elif role == "assistant" and current_user:
                rows.append({
                    "id": str(record.get("id", "")),
                    "task": str(record.get("task", "unknown")),
                    "language": str(record.get("language") or record.get("languages") or "unknown"),
                    "prompt": build_chat_prompt(current_user, history),
                    "reference": content,
                })
                history.extend([
                    type("Turn", (), {"role": "user", "content": current_user})(),
                    type("Turn", (), {"role": "assistant", "content": content})(),
                ])
                current_user = None
    return rows


def normalize(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold(), flags=re.UNICODE))


def token_f1(prediction: str, reference: str) -> float:
    p, r = normalize(prediction).split(), normalize(reference).split()
    if not p or not r:
        return 0.0
    from collections import Counter
    common = sum((Counter(p) & Counter(r)).values())
    if not common:
        return 0.0
    precision, recall = common / len(p), common / len(r)
    return 2 * precision * recall / (precision + recall)


def repetition_ratio(text: str) -> float:
    tokens = normalize(text).split()
    if len(tokens) < 2:
        return 0.0
    return 1.0 - len(set(tokens)) / len(tokens)


def load_model(checkpoint: Path, config: dict, device):
    model = TanzaniaFoundationAI(config).to(device)
    payload = torch.load(checkpoint, map_location=device, weights_only=False)
    if isinstance(payload, dict) and "model" in payload and isinstance(payload["model"], dict):
        payload = payload["model"]
    elif isinstance(payload, dict) and "state_dict" in payload:
        payload = payload["state_dict"]
    model.load_state_dict(payload, strict=True)
    model.eval()
    return model


@torch.inference_mode()
def generate(model, tokenizer, prompt, device, max_new_tokens, seed):
    torch.manual_seed(seed)
    if device.type == "cuda":
        torch.cuda.manual_seed_all(seed)
    ids = tokenizer.encode(prompt).ids
    ids = ids[-(model.config["block_size"] - 1):]
    input_ids = torch.tensor([[2] + ids], dtype=torch.long, device=device)
    output = model.generate(input_ids, max_new_tokens=max_new_tokens,
                            temperature=0.25, top_k=20, eos_token_id=3)
    return tokenizer.decode(output[0, input_ids.shape[1]:].tolist(),
                            skip_special_tokens=True).strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True, type=Path,
                        help="Separate human-reviewed TEST JSONL file/directory; do not reuse SFT train records.")
    parser.add_argument("--base-checkpoint", required=True, type=Path)
    parser.add_argument("--candidate-checkpoint", required=True, type=Path)
    parser.add_argument("--config", type=Path, default=ROOT / "backend/model/config.json")
    parser.add_argument("--tokenizer", type=Path, default=ROOT / "backend/model/tokenizer.json")
    parser.add_argument("--output", type=Path, default=ROOT / "models/sft_v3/evaluation.json")
    parser.add_argument("--max-new-tokens", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    config = json.loads(args.config.read_text(encoding="utf-8"))
    tokenizer = Tokenizer.from_file(str(args.tokenizer))
    if tokenizer.get_vocab_size() != int(config["vocab_size"]):
        raise SystemExit("Tokenizer/model vocabulary mismatch.")
    records = load_records(args.dataset)
    turns = make_eval_turns(records)
    if not turns:
        raise SystemExit("No approved test turns found. Evaluation set must contain explicitly approved records.")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    base = load_model(args.base_checkpoint, config, device)
    candidate = load_model(args.candidate_checkpoint, config, device)

    results = []
    for i, row in enumerate(turns):
        base_text = generate(base, tokenizer, row["prompt"], device, args.max_new_tokens, args.seed + i)
        sft_text = generate(candidate, tokenizer, row["prompt"], device, args.max_new_tokens, args.seed + i)
        results.append({
            **row,
            "base_prediction": base_text,
            "sft_prediction": sft_text,
            "base_token_f1": token_f1(base_text, row["reference"]),
            "sft_token_f1": token_f1(sft_text, row["reference"]),
            "base_exact_match": normalize(base_text) == normalize(row["reference"]),
            "sft_exact_match": normalize(sft_text) == normalize(row["reference"]),
            "base_empty": not bool(base_text),
            "sft_empty": not bool(sft_text),
            "base_repetition_ratio": repetition_ratio(base_text),
            "sft_repetition_ratio": repetition_ratio(sft_text),
        })

    def mean(key):
        return sum(float(row[key]) for row in results) / len(results)
    summary = {
        "test_records": len(records),
        "test_turns": len(results),
        "device": str(device),
        "base_checkpoint_sha256": hashlib.sha256(args.base_checkpoint.read_bytes()).hexdigest(),
        "candidate_checkpoint_sha256": hashlib.sha256(args.candidate_checkpoint.read_bytes()).hexdigest(),
        "base_mean_token_f1": mean("base_token_f1"),
        "sft_mean_token_f1": mean("sft_token_f1"),
        "base_exact_match_rate": mean("base_exact_match"),
        "sft_exact_match_rate": mean("sft_exact_match"),
        "base_empty_rate": mean("base_empty"),
        "sft_empty_rate": mean("sft_empty"),
        "base_repetition_ratio": mean("base_repetition_ratio"),
        "sft_repetition_ratio": mean("sft_repetition_ratio"),
        "per_task": {},
        "per_language": {},
        "results": results,
        "interpretation": "Automatic lexical metrics are screening signals only. A native-speaker/human review is required before deployment.",
    }
    for field in ("task", "language"):
        for group in sorted({row[field] for row in results}):
            subset = [row for row in results if row[field] == group]
            summary["per_task" if field == "task" else "per_language"][group] = {
                "examples": len(subset),
                "base_token_f1": sum(r["base_token_f1"] for r in subset) / len(subset),
                "sft_token_f1": sum(r["sft_token_f1"] for r in subset) / len(subset),
            }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k not in {"results", "per_task", "per_language"}}, indent=2))
    print(f"Detailed report: {args.output}")


if __name__ == "__main__":
    main()
