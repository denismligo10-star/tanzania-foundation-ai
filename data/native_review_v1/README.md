# Native Speaker Review Package v1

This package prepares the four pilot instruction records for qualified human language review. It does not contain the source queue text and does not approve any record.

## Source queue

Copy the original, unmodified `queue.jsonl` from the Colab review artifact into this directory as `queue.jsonl` only after verifying its origin. Do not recreate the source records from IDs or AI-review summaries. Record its SHA-256 in `manifest.json`.

## Files

- `review_templates.jsonl`: one blank human-review template per known pilot record.
- `attestations.jsonl`: intentionally empty until real reviewers complete and sign their reviews.
- `reviewer_guidelines.md`: reviewer qualifications and review procedure.
- `manifest.json`: source and status tracking; unknown provenance values remain null until verified.

## Current gate

AI review: 4/4 pass (reported separately by the project owner).
Native attestations: 0.
Importer: BLOCKED.
SFT: BLOCKED.
Training: NOT STARTED.

An AI pass is not a human attestation. Never fill reviewer identity, timestamps, decisions, or signatures on behalf of a reviewer. Do not change the original queue, approved dataset, checkpoints, `main`, staging, or Render as part of this review package.
