# TFAI Cloud Accounts and Projects setup

## Render deployment

1. Create a PostgreSQL database in Render.
2. Copy its **Internal Database URL** (use the External URL only when deploying outside Render).
3. Open the `tanzania-foundation-ai` Web Service → Environment and add:
   - `DATABASE_URL`: the PostgreSQL Internal Database URL
   - `JWT_SECRET_KEY`: a newly generated random secret of at least 32 bytes
4. Keep the existing `TFAI_ADMIN_TOKEN` unchanged. It is separate from user accounts.
5. Deploy the branch `feature/cloud-accounts-projects` to a preview service first, or merge it into `main` after review.
6. On startup, the API creates the `tfai_users` and `tfai_projects` tables if they do not exist.

Generate a secret locally with Python:
```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```
Do not paste the generated secret into chat or commit it to GitHub.

## API

All routes are under `/api`:

- `POST /auth/register` — JSON `{ "email": "...", "password": "at least 10 characters" }`
- `POST /auth/login` — same JSON shape
- `GET /auth/me` — current signed-in account
- `GET /projects` — list only the signed-in user's projects
- `POST /projects` — create a project
- `GET /projects/{id}` — read an owned project
- `PATCH /projects/{id}` — update an owned project
- `DELETE /projects/{id}` — delete an owned project

Send `Authorization: Bearer <access_token>` on protected routes. Tokens expire after 12 hours. Passwords are Argon2-hashed. Project ownership is checked in every project query; another user's project returns 404.

## Important notes

- The frontend stores the access token in sessionStorage, not localStorage. Signing out clears it.
- HTTPS should be enabled on the deployed frontend and API.
- Configure regular PostgreSQL backups in Render.
- Table creation is suitable for this initial release. Use Alembic migrations before making future schema changes.
- This release stores project name, description and text/code content in PostgreSQL. Binary uploads, team sharing, password reset, email verification and refresh-token rotation are not included yet.
- AI chat history remains browser-local for now; it is not yet linked to cloud accounts.
