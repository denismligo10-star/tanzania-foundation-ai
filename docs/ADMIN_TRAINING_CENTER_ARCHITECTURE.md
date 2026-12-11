# TFAI Admin AI Training Center

## Purpose
A private admin-only workspace for collecting, reviewing, storing, training, evaluating, and managing TFAI model versions. This is an isolated feature branch; it does not alter production behavior.

## System boundaries
- GitHub: source code, tests, migrations, configuration templates, and small manifests only.
- Render API: authentication, dataset metadata, review workflow, job orchestration, and admin dashboard API.
- PostgreSQL: admin accounts, dataset records, review decisions, training jobs, model-version metadata, and audit events.
- Persistent object storage: original audio, transcripts where appropriate, uploaded datasets, checkpoints, evaluation artifacts, and model candidates.
- Google Colab: optional GPU worker for training jobs. It checks out a pinned Git commit and fetches approved dataset artifacts from object storage; it reports job status and uploads artifacts. It is not the permanent database or sole copy of training data.

## Security and safety
- Dedicated admin authentication; do not reuse ordinary user accounts or expose TFAI_ADMIN_TOKEN in browser code.
- Password hashes only; short-lived signed access tokens; rate-limited login; server-side role checks.
- Every upload is private by default and receives a status: draft, pending_review, approved, rejected, or quarantined.
- AI review is advisory only. It cannot grant approval or create native-speaker attestations.
- Training runner accepts only approved, non-quarantined records and writes to a new candidate directory.
- Never overwrite the active model during training. Publish requires evaluation gates and an explicit admin confirmation.
- Keep audio, datasets, checkpoints, and model weights out of Git.
- Do not change backend/main.py, backend/model/transformer.py, backend/model/config.json, tokenizer, or production weights as part of the initial UI work.

## Proposed workflow
1. Admin signs in.
2. Admin creates examples, uploads text/JSONL/CSV, or uploads audio with language and transcript metadata.
3. Files and metadata are saved to persistent storage and PostgreSQL.
4. Validation checks format, language tags, duplicates, empty content, and safety flags.
5. Admin reviews and approves eligible records. Unverified records remain quarantined/pending.
6. Admin starts an SFT job using a pinned base-model version and approved dataset snapshot.
7. Colab or another GPU worker trains a separate candidate and periodically reports progress.
8. Evaluation compares the candidate against the base model using a fixed, independent evaluation set.
9. Admin can approve deployment only after gates pass; rollback metadata preserves the previous version.

## Initial API surface (to implement)
- POST /api/admin/auth/login
- POST /api/admin/auth/logout
- GET /api/admin/auth/me
- GET/POST /api/admin/datasets
- POST /api/admin/datasets/upload
- GET/PATCH /api/admin/records
- POST /api/admin/records/{id}/review
- POST /api/admin/training-jobs
- GET /api/admin/training-jobs
- GET /api/admin/training-jobs/{id}
- POST /api/admin/training-jobs/{id}/cancel
- GET /api/admin/model-versions
- POST /api/admin/model-versions/{id}/publish (explicit confirmation + evaluation gates)

## Storage and persistence
Database rows store metadata and object keys, not large binary blobs. Object storage must be persistent and private. Each training job stores a dataset snapshot ID, base model version, code commit SHA, configuration, logs, checkpoint keys, evaluation report key, and final status.

## Colab integration
Colab is a worker, not the admin UI. A notebook authenticates using a narrowly scoped, revocable worker credential stored in Colab Secrets, claims an authorized job, downloads only its approved immutable dataset snapshot, trains to a unique candidate path, and uploads outputs plus a signed/checksummed manifest. No secrets are committed to GitHub or embedded in notebook output.

## Rollout
Phase 1: isolated UI and architecture.
Phase 2: admin authentication and PostgreSQL schema.
Phase 3: persistent uploads and review workflow.
Phase 4: job orchestration and Colab worker.
Phase 5: evaluation, model registry, and manually approved deployment.
