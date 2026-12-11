# TFAI SFT V3 safe integration

This branch is an isolated integration branch based on `main`. It does not change production.

## Included
- `training/approval.py`: shared approval filter.
- `training/sft_v3.py`: SFT candidate trainer; writes a separate checkpoint.
- `training/evaluate_sft_v3.py`: base-vs-candidate evaluation.
- `training/prepare_sft_v3_release.py`: release preflight; never deploys.
- `training/import_instruction_dataset.py`: non-generative importer with per-language quotas, duplicate checks, explicit native attestation and provenance requirements.
- `training/render_candidate_smoke.py`: candidate smoke test.

## 14,000-record target
The importer requires 2,000 strictly approved unique records in each of SWA, ENG, HAU, YOR, IBO, AMH and ZUL by default. It does not generate records or grant approvals. It writes the output dataset only when every language quota is met.

Each accepted instruction record must include:
- `id`, `task`, one-element `languages`, and non-empty user/assistant messages.
- `review_status` set to an approved value.
- `quality_review.language_review` and reviewer.
- `native_attestation` with approved decision, reviewer, role, timestamp, language list and evidence reference.
- `provenance` with source file, source line and source type.

Records failing any gate are listed in the report and excluded. Existing review queue records without attestations remain excluded.

## Colab usage
```bash
python training/import_instruction_dataset.py \
  --input data/instruction/reviewed_batches \
  --output data/instruction/approved_sft_v1/approved_14000.jsonl \
  --report data/reports/sft_import_report.json
```

Then run importer tests:
```bash
python -m unittest training.tests.test_instruction_importer -v
```

Only after the importer reports `READY_FOR_SFT_PREFLIGHT` should the SFT preflight/training/evaluation workflow be considered. This is not a production release approval.
