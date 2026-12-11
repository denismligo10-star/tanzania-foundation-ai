# Admin Training Center deployment configuration

This feature is intentionally not enabled until the operator configures secrets and a persistent database on the non-production Render service.

## Required Render environment variables
- `DATABASE_URL`: PostgreSQL connection string for the TFAI database.
- `JWT_SECRET_KEY`: cryptographically random secret (at least 32 random bytes). Keep it private.
- `TFAI_ADMIN_EMAIL`: initial administrator email.
- `TFAI_ADMIN_PASSWORD`: strong initial administrator password. The app hashes it with Argon2 on first startup; it is never stored in plaintext in the database.
- `TFAI_TRAINING_WORKER_TOKEN`: long random credential for the Colab worker. Store it only in Render secrets and Colab Secrets.

Do not put any of these values in GitHub, source code, frontend JavaScript, notebooks, screenshots, or chat messages.

## First admin account
Set TFAI_ADMIN_EMAIL and TFAI_ADMIN_PASSWORD in the Render service environment, then deploy this feature branch to a preview/staging service with DATABASE_URL and JWT_SECRET_KEY configured. On startup, the API creates the admin tables and provisions the first admin if that email does not exist. Subsequent starts do not reset the password. Rotate credentials by implementing an authenticated password-management workflow; do not change the password by editing source code.

## Frontend
The static page is `web/admin-training/index.html`. It calls the API at `https://tanzania-foundation-ai.onrender.com` by default. For a staging API, set `window.TFAI_API_URL` before loading `app.js` (or change the configured deployment environment); never put worker or JWT secrets in frontend config.

## What works in this branch
- Admin-only login using a server-side account, Argon2 password hash, role-bearing JWT and 8-hour expiry.
- Admin-only records listing and creation, stored in PostgreSQL.
- Review state transitions with explicit reviewer and native-language attestation required for approval.
- Training jobs snapshot strictly approved and attested examples and remain queued in PostgreSQL.
- Worker-only claim and progress endpoints protected by a separate worker credential.

## Not yet implemented
- Private audio/file object-storage upload and transcription.
- A complete Colab worker notebook that runs the repository's SFT runner, uploads checkpoints, and submits evaluation manifests.
- Candidate model registry, evaluation gates, and deployment/rollback UI.
- Automated test run and preview deployment.

Do not merge or deploy to production based solely on this foundation. Production model weights are not changed by this feature.
