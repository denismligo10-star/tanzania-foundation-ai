# TFAI SFT V3 release preparation

This stage prepares a candidate package and a safe Render smoke test. It does
not train, approve data, modify the V2 checkpoint, change Render settings, or
deploy anything.

## Current policy

Human Review for all seven languages remains deferred until qualified reviewers
complete it. Never change a pending record to approved just to pass a gate.
Generic initial_manual_review is not native-speaker review. SFT and evaluation
must use the shared strict policy in training/approval.py.

## 1. Prepare SFT inputs

Use the existing V3 trainer only after at least 32 unique records pass the
strict native-review approval policy. The Tesla T4 runtime is suitable for the
planned Colab training run, but hardware availability does not waive data gates.

Keep the V2 checkpoint read-only. Save the candidate to a separate directory,
for example models/sft_v3/. Record the exact base and candidate SHA-256 values.

## 2. Independent evaluation

Use a separate held-out dataset. Train/test IDs must not overlap. The evaluator
produces lexical screening metrics; those metrics do not establish factuality,
fluency, safety, or correctness. Native-language blind review remains required.

## 3. Candidate package preflight

After training and evaluation, run:

~~~bash
python training/prepare_sft_v3_release.py \
  --train-dataset /content/drive/MyDrive/Tanzania-Foundation-AI/data/instruction/approved_train_v3 \
  --test-dataset /content/drive/MyDrive/Tanzania-Foundation-AI/data/instruction/approved_test_v3 \
  --base-checkpoint /content/drive/MyDrive/Tanzania-Foundation-AI/models/checkpoints_v2/latest_checkpoint.pt \
  --candidate-checkpoint /content/drive/MyDrive/Tanzania-Foundation-AI/models/sft_v3/tfai_sft_v3_best.pt \
  --evaluation-report /content/drive/MyDrive/Tanzania-Foundation-AI/models/sft_v3/evaluation.json \
  --human-review-report /content/drive/MyDrive/Tanzania-Foundation-AI/models/sft_v3/human_blind_review.json \
  --output-dir /content/drive/MyDrive/Tanzania-Foundation-AI/models/sft_v3/render_candidate \
  --report /content/drive/MyDrive/Tanzania-Foundation-AI/reports/sft_v3_release_preflight.json
~~~

The human review JSON must be produced by actual qualified reviewers, not by
this script or generated automatically. Required shape:

~~~json
{
  "status": "completed",
  "blind_review": true,
  "overall_pass": true,
  "reviewers": ["reviewer identity"],
  "candidate_checkpoint_sha256": "SHA256 of exact candidate checkpoint",
  "language_results": {
    "swa": {"reviewed": 1, "pass": true},
    "eng": {"reviewed": 1, "pass": true},
    "hau": {"reviewed": 1, "pass": true},
    "yor": {"reviewed": 1, "pass": true},
    "ibo": {"reviewed": 1, "pass": true},
    "amh": {"reviewed": 1, "pass": true},
    "zul": {"reviewed": 1, "pass": true}
  }
}
~~~

The one-example values above describe the schema only, not completed reviews.
Replace them only with real review results. The package script verifies
strictly approved train/test records, minimum dataset sizes, non-overlapping
IDs, exact checkpoint hashes, and evaluation consistency. If any gate is
missing, it writes a BLOCKED report and does not create a package.

## 4. Render preparation

The current backend loads model files from backend/model/ with fixed names:
config.json, tokenizer.json, and tfai_weights.pt. The package script stages
these three files under a separate candidate folder and does not replace the
live backend files. The repository currently has no checked-in render.yaml;
keep the existing Render service settings unchanged until the candidate has
passed all gates and a human has approved deployment.

Before a manual deployment:
1. Preserve/download the currently deployed V2 weights and record their SHA-256.
2. Confirm the candidate package manifest and all three file hashes.
3. Deploy to a separate staging service if available; otherwise schedule a
   controlled maintenance window and retain an immediate V2 rollback copy.
4. Do not change database URLs, admin tokens, or other secrets for this model
   swap. Never commit secrets or paste them into logs.
5. Run the smoke test against the actual deployed URL:

~~~bash
python training/render_candidate_smoke.py --base-url https://YOUR-STAGING-SERVICE.onrender.com
~~~

The smoke test checks health, diagnostics, and one real chat request. It does
not prove answer quality, account isolation, database persistence, concurrency,
crash recovery, or security. Those remain separate release checks.

## 5. What is deliberately not automated

- Human Review / approval creation.
- SFT training.
- Production weight replacement.
- Render environment changes or deployment.
- Rollback execution.

A package marked PREPARED_NOT_DEPLOYED is not production-ready by itself.
