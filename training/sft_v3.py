#!/usr/bin/env python3
"""Assistant-only supervised fine-tuning for Tanzania Foundation AI V3.

Only records explicitly marked approved are used. Pending/native-review records
are excluded. The base checkpoint is never modified; outputs go to a new folder.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path
from typing import Any

import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset
from tokenizers import Tokenizer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from model.transformer import TanzaniaFoundationAI  # noqa: E402
from conversation_context import build_chat_prompt  # noqa: E402

BOS_ID = 2
EOS_ID = 3
PAD_ID = 0


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    records = []
    paths = sorted(path.rglob("*.jsonl")) if path.is_dir() else [path]
    for file_path in paths:
        with file_path.open("r", encoding="utf-8") as handle:
            for line_no, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSON at {file_path}:{line_no}: {exc}") from exc
                if not isinstance(item, dict):
                    raise ValueError(f"Expected JSON object at {file_path}:{line_no}")
                records.append(item)
    return records


def is_approved(record: dict[str, Any]) -> bool:
    """Require both record approval and explicit native-speaker language review.

    A generic/initial manual review is not enough to certify a multilingual
    training target. This deliberately excludes the current pilot records
    until their review metadata is upgraded by a qualified reviewer.
    """
    status = str(record.get("review_status", record.get("status", ""))).casefold()
    if status not in {"approved", "human_approved", "native_reviewed_approved"}:
        return False
    quality = record.get("quality_review")
    if not isinstance(quality, dict):
        return False
    language_review = str(quality.get("language_review", "")).casefold()
    reviewer = str(quality.get("reviewer", "")).strip()
    return (
        language_review in {
            "native_speaker_reviewed",
            "native_reviewed",
            "verified_by_native_speaker",
        }
        and bool(reviewer)
    )


def unique_approved(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    approved = []
    for i, record in enumerate(records):
        if not is_approved(record):
            continue
        rid = str(record.get("id") or hashlib.sha256(
            json.dumps(record, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest())
        if rid not in seen:
            seen.add(rid)
            approved.append(record)
    return approved


def messages_to_examples(records: list[dict[str, Any]], tokenizer: Tokenizer,
                         block_size: int) -> list[dict[str, Any]]:
    examples = []
    for record in records:
        messages = record.get("messages")
        if not isinstance(messages, list):
            continue
        history = []
        pending_user = None
        task = str(record.get("task", "unknown"))
        language = str(record.get("language") or record.get("languages") or "unknown")
        for message in messages:
            if not isinstance(message, dict):
                continue
            role = str(message.get("role", "")).casefold()
            content = str(message.get("content", "")).strip()
            if not content:
                continue
            if role == "user":
                pending_user = content
            elif role == "assistant" and pending_user:
                prompt = build_chat_prompt(pending_user, history)
                prompt_ids = tokenizer.encode(prompt).ids
                answer_ids = tokenizer.encode(content).ids
                if not answer_ids:
                    history.extend([
                        type("Turn", (), {"role": "user", "content": pending_user})(),
                        type("Turn", (), {"role": "assistant", "content": content})(),
                    ])
                    pending_user = None
                    continue
                # Preserve BOS, newest prompt tokens, and the complete answer.
                answer_ids = answer_ids[: max(1, block_size - 2)]
                prompt_budget = max(1, block_size - 1 - len(answer_ids) - 1)
                prompt_ids = prompt_ids[-prompt_budget:]
                input_ids = [BOS_ID] + prompt_ids + answer_ids + [EOS_ID]
                if len(input_ids) > block_size:
                    input_ids = input_ids[-block_size:]
                prefix_len = 1 + len(prompt_ids)
                targets = [-100] * len(input_ids)
                for pos in range(prefix_len, len(input_ids)):
                    targets[pos] = input_ids[pos]
                if any(value != -100 for value in targets):
                    examples.append({
                        "input_ids": input_ids,
                        "targets": targets,
                        "task": task,
                        "language": language,
                        "record_id": str(record.get("id", "")),
                    })
                history.extend([
                    type("Turn", (), {"role": "user", "content": pending_user})(),
                    type("Turn", (), {"role": "assistant", "content": content})(),
                ])
                pending_user = None
    return examples


class SFTDataset(Dataset):
    def __init__(self, rows: list[dict[str, Any]]):
        self.rows = rows

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, index: int) -> dict[str, Any]:
        return self.rows[index]


def collate(rows: list[dict[str, Any]]) -> tuple[torch.Tensor, torch.Tensor]:
    width = max(len(row["input_ids"]) for row in rows)
    inputs, targets = [], []
    for row in rows:
        pad = width - len(row["input_ids"])
        inputs.append(row["input_ids"] + [PAD_ID] * pad)
        targets.append(row["targets"] + [-100] * pad)
    return torch.tensor(inputs, dtype=torch.long), torch.tensor(targets, dtype=torch.long)


def split_records(records: list[dict[str, Any]], seed: int, eval_fraction: float):
    shuffled = list(records)
    random.Random(seed).shuffle(shuffled)
    if len(shuffled) < 2:
        raise ValueError("At least 2 approved records are required for train/evaluation split.")
    n_eval = max(1, round(len(shuffled) * eval_fraction))
    n_eval = min(n_eval, len(shuffled) - 1)
    return shuffled[n_eval:], shuffled[:n_eval]


@torch.no_grad()
def evaluate_loss(model, loader, device) -> float:
    model.eval()
    total_loss, total_tokens = 0.0, 0
    for inputs, targets in loader:
        inputs, targets = inputs.to(device), targets.to(device)
        logits, _ = model(inputs)
        loss_sum = F.cross_entropy(
            logits[:, :-1, :].reshape(-1, logits.size(-1)),
            targets[:, 1:].reshape(-1),
            ignore_index=-100,
            reduction="sum",
        )
        count = int((targets[:, 1:] != -100).sum().item())
        total_loss += float(loss_sum.item())
        total_tokens += count
    return total_loss / max(total_tokens, 1)


def load_state(path: Path, model, device):
    payload = torch.load(path, map_location=device, weights_only=False)
    if isinstance(payload, dict) and "model" in payload and isinstance(payload["model"], dict):
        state = payload["model"]
    elif isinstance(payload, dict) and "state_dict" in payload:
        state = payload["state_dict"]
    else:
        state = payload
    if not isinstance(state, dict):
        raise ValueError("Checkpoint must contain a PyTorch state dictionary.")
    model.load_state_dict(state, strict=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True, type=Path,
                        help="Approved instruction JSONL file or directory.")
    parser.add_argument("--base-checkpoint", required=True, type=Path,
                        help="V2 raw state_dict or checkpoint bundle; never overwritten.")
    parser.add_argument("--config", type=Path, default=ROOT / "backend/model/config.json")
    parser.add_argument("--tokenizer", type=Path, default=ROOT / "backend/model/tokenizer.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "models/sft_v3")
    parser.add_argument("--epochs", type=int, default=4)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--learning-rate", type=float, default=1e-5)
    parser.add_argument("--weight-decay", type=float, default=0.01)
    parser.add_argument("--eval-fraction", type=float, default=0.1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--min-approved-records", type=int, default=32)
    parser.add_argument("--allow-small-dataset", action="store_true",
                        help="Explicitly allow a tiny dataset for pipeline smoke tests; not recommended for a usable model.")
    args = parser.parse_args()

    if not args.base_checkpoint.is_file():
        raise FileNotFoundError(args.base_checkpoint)
    for required in (args.config, args.tokenizer, args.dataset):
        if not required.exists():
            raise FileNotFoundError(required)
    if args.epochs < 1 or args.batch_size < 1 or args.learning_rate <= 0:
        raise ValueError("epochs, batch size, and learning rate must be positive.")

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    config = json.loads(args.config.read_text(encoding="utf-8"))
    tokenizer = Tokenizer.from_file(str(args.tokenizer))
    if tokenizer.get_vocab_size() != int(config["vocab_size"]):
        raise ValueError("Tokenizer vocabulary does not match model config.")

    raw_records = load_jsonl(args.dataset)
    records = unique_approved(raw_records)
    pending = len(raw_records) - sum(1 for row in raw_records if is_approved(row))
    print(f"Records read: {len(raw_records)} | approved unique: {len(records)} | non-approved rows: {pending}")
    if len(records) < args.min_approved_records and not args.allow_small_dataset:
        raise SystemExit(
            f"STOP: only {len(records)} approved records. Need at least "
            f"{args.min_approved_records}; pending/native-review records are deliberately excluded. "
            "Review and approve more records before training. --allow-small-dataset is only for smoke tests."
        )

    train_records, eval_records = split_records(records, args.seed, args.eval_fraction)
    train_rows = messages_to_examples(train_records, tokenizer, int(config["block_size"]))
    eval_rows = messages_to_examples(eval_records, tokenizer, int(config["block_size"]))
    if not train_rows or not eval_rows:
        raise SystemExit("STOP: no assistant-turn examples were produced for train or evaluation.")
    train_loader = DataLoader(SFTDataset(train_rows), batch_size=args.batch_size,
                              shuffle=True, collate_fn=collate)
    eval_loader = DataLoader(SFTDataset(eval_rows), batch_size=args.batch_size,
                             shuffle=False, collate_fn=collate)

    model = TanzaniaFoundationAI(config).to(device)
    load_state(args.base_checkpoint, model, device)
    base_eval_loss = evaluate_loss(model, eval_loader, device)
    print(f"Device: {device}; train examples: {len(train_rows)}; held-out examples: {len(eval_rows)}")
    print(f"Base held-out assistant-token loss: {base_eval_loss:.6f}")

    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate,
                                  weight_decay=args.weight_decay)
    history = []
    best_loss = float("inf")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    best_path = args.output_dir / "tfai_sft_v3_best.pt"
    for epoch in range(1, args.epochs + 1):
        model.train()
        running_loss, seen_tokens = 0.0, 0
        for inputs, targets in train_loader:
            inputs, targets = inputs.to(device), targets.to(device)
            optimizer.zero_grad(set_to_none=True)
            logits, _ = model(inputs)
            loss = F.cross_entropy(
                logits[:, :-1, :].reshape(-1, logits.size(-1)),
                targets[:, 1:].reshape(-1),
                ignore_index=-100,
            )
            if not torch.isfinite(loss):
                raise RuntimeError("Non-finite training loss; stopping without publishing a checkpoint.")
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            token_count = int((targets[:, 1:] != -100).sum().item())
            running_loss += float(loss.item()) * token_count
            seen_tokens += token_count

        val_loss = evaluate_loss(model, eval_loader, device)
        train_loss = running_loss / max(seen_tokens, 1)
        row = {"epoch": epoch, "train_loss": train_loss, "heldout_loss": val_loss}
        history.append(row)
        print(json.dumps(row))
        if val_loss < best_loss:
            best_loss = val_loss
            torch.save(model.state_dict(), best_path)

    report = {
        "experiment": "TFAI instruction SFT V3",
        "base_checkpoint": str(args.base_checkpoint),
        "base_checkpoint_sha256": hashlib.sha256(args.base_checkpoint.read_bytes()).hexdigest(),
        "config": config,
        "tokenizer_vocab_size": tokenizer.get_vocab_size(),
        "approved_records": len(records),
        "train_records": len(train_records),
        "heldout_records": len(eval_records),
        "train_examples": len(train_rows),
        "heldout_examples": len(eval_rows),
        "device": str(device),
        "epochs": args.epochs,
        "learning_rate": args.learning_rate,
        "base_heldout_loss": base_eval_loss,
        "best_sft_heldout_loss": best_loss,
        "history": history,
        "best_checkpoint": str(best_path),
        "warning": "Lower held-out loss alone does not prove better answers; run evaluate_sft_v3.py on a separate human-reviewed test set.",
    }
    (args.output_dir / "training_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"Saved separate candidate: {best_path}")
    print(f"Report: {args.output_dir / 'training_report.json'}")


if __name__ == "__main__":
    main()
