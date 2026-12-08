# TFAI V2 provenance and corpus quality audit

This audit is read-only with respect to model artifacts. It does not train a
model, rewrite corpus files, modify tokenizer files, or change Render.

## Run in Colab

Clone the remediation branch (or pull its latest commit):

```bash
git clone https://github.com/denismligo10-star/tanzania-foundation-ai.git
cd tanzania-foundation-ai
git checkout feature/tfai-model-quality-remediation
pip install tokenizers torch
```

If the project is already cloned, use `git fetch` and checkout the branch.

Run from the repository root:

```bash
python training/audit_v2_and_corpus.py \
  --project-root /content/tanzania-foundation-ai \
  --data-root /content/drive/MyDrive/Tanzania-Foundation-AI/data \
  --checkpoint /content/drive/MyDrive/Tanzania-Foundation-AI/models/checkpoints_v2/latest_checkpoint.pt \
  --output /content/drive/MyDrive/Tanzania-Foundation-AI/reports/v2_provenance_quality_audit.json
```

Adjust `--project-root` to the actual clone location. The script checks:
- V2 checkpoint SHA-256 and safely readable top-level metadata;
- tokenizer hashes, vocabulary size, and basic round-trip behavior;
- source references in Python/notebook/config files;
- metadata and SHA-256 hashes of processed binary datasets;
- per-language train/validation JSONL counts, malformed/empty rows,
  exact duplicate text, review status, task counts, and content-risk signals;
- instruction JSONL records and their approval status.

Content-risk flags (scraped navigation, URLs, markup, adult-content terms) are
review queues, not automatic deletion decisions. Language identity cannot be
reliably certified with simple regular expressions. Native-speaker review and,
where possible, a language-identification model are required.

## How to prove V2 training provenance

A checkpoint alone usually cannot identify its exact training corpus. For a
reproducible claim, collect all of the following from the original Colab run:
1. notebook path and immutable notebook revision or exported notebook;
2. exact training script path and Git commit;
3. SHA-256 of the tokenizer file actually loaded by the training process;
4. SHA-256 of train.bin and val.bin actually loaded;
5. dataset metadata and preprocessing/cleaning report;
6. model config, optimizer, scheduler, seed, batch size, gradient accumulation,
   sequence length, total optimizer steps, and validation logs;
7. checkpoint SHA-256 and checkpoint metadata.

If any item is missing, label it **unverified** rather than infer it from
nearby files. A matching vocabulary size does not prove tokenizer identity.

## Data review policy

Do not silently rewrite the existing corpus. Produce a separate reviewed
candidate dataset. For every candidate record preserve:
- stable record ID and original source reference;
- language and split;
- original text hash;
- review status and reviewer identity/qualification;
- review notes for language, factuality, duplication, privacy, and safety.

Never auto-approve generated translations or machine-generated factual answers.
Do not place the same source article or near-duplicate content across train,
validation, and test. Keep a truly independent test set untouched until final
evaluation.

## Current known blockers

- The previous corpus samples contain scraped navigation, mixed-language
  passages, poor Zulu translations and potentially unsuitable adult material.
- The merged instruction corpus has 32 records, with 4 approved and 28
  awaiting native-language review. This is not enough for a useful SFT run.
- PR #12 contains an SFT pipeline, but it has not been trained or evaluated
  on a real independent multilingual test set.
- The base model has failed human quality review in the previous inference
  diagnostic. Do not deploy it as a capable conversational assistant yet.

## Release gates

1. Provenance and tokenizer/checkpoint compatibility are established.
2. Corpus issues are reviewed and corrected in a separate candidate corpus.
3. Instruction examples are independently reviewed by qualified speakers.
4. Candidate training writes to a new directory and preserves V2.
5. Evaluation uses a held-out, human-reviewed test set across target languages.
6. Native speakers review fluency, relevance, factuality, instruction following,
   and safety before any deployment decision.
