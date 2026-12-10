# Instruction SFT V1 — isolated dataset preparation

This folder contains **dataset preparation only**. It does not train a model, load or modify checkpoints, edit source datasets, or deploy anything.

## Safety defaults

- Dry-run is the default. The script writes nothing unless `--write` is supplied.
- Input files are read-only.
- Output defaults to `data/instruction_sft_v1_prepared/`, separate from all existing instruction and processed datasets.
- Only explicit approved source folders are scanned; merged review queues and pending folders are not training inputs.
- An `approved` status alone is insufficient. Each record must carry the explicit `native_review` attestation described below.
- Records are deduplicated by a canonical hash of the complete role/content conversation. No source record is deleted or rewritten.
- All exact duplicate copies are assigned to one group before splitting, preventing exact duplicates from crossing train/validation/test.
- Split assignment is deterministic for a fixed seed.

## Expected source schema

Base record:

- `id`: non-empty string
- `task`: non-empty string
- `languages`: non-empty list containing one or more of `swa, eng, hau, yor, ibo, amh, zul`
- `messages`: list of objects with `role` and non-empty `content`; must contain user and assistant messages
- `review_status`: exactly `approved`
- `quality_review`: object containing existing review fields

Additional mandatory native-review attestation:

```json
"native_review": {
  "decision": "approved",
  "reviewer": "reviewer identifier",
  "reviewer_role": "native_speaker_reviewer",
  "languages": ["swa"],
  "reviewed_at": "2026-12-10T12:00:00Z",
  "evidence_reference": "review record or evidence identifier"
}
```

The attestation is an explicit data contract, not a claim that existing records already satisfy it. A reviewer identity or the old `initial_manual_review` label alone does not prove native review. Review evidence must be checked by the project owner before a record is approved.

## Run in Colab

From the repository/Drive project root, first run a dry-run:

```bash
python experiments/instruction_sft_v1/prepare_dataset.py \
  --root /content/drive/MyDrive/Tanzania-Foundation-AI
```

Only after reviewing the report, explicitly write to the isolated output directory:

```bash
python experiments/instruction_sft_v1/prepare_dataset.py \
  --root /content/drive/MyDrive/Tanzania-Foundation-AI \
  --write
```

Optional flags: `--seed`, `--train-ratio`, `--validation-ratio`, `--test-ratio`, and `--output`.

The default source folders are:

- `data/instruction/approved/`
- `data/instruction/approved_v3/`
- `data/instruction_v1/approved/`

Pending/rejected/review-queue and merged aggregate files are deliberately excluded to avoid treating repeated copies as independent approvals.

## Current known blocker

The Colab audit found the current `approved_v3/approved_native_reviewed.jsonl` empty and all 21 V1 split files empty. The current sample schema has `quality_review.language_review` and `quality_review.reviewer`, but no explicit native-review attestation. Therefore the current dataset should produce **zero eligible records** until valid native-review evidence is added. This is intentional fail-closed behavior.

## Scope boundary

This code does not tokenize data, build model tensors, implement assistant-only loss masking, initialize SFT weights, or start training. Those belong to a separately reviewed training implementation after this preparation gate passes.
