# Tanzania Foundation AI — System Audit

Date: 2026-12-07
Branch: audit/tfai-system-review-2026-12-07
Scope: Static review of the current `main` branch and previously supplied Colab/model diagnostics.

## Executive summary

The API and model-loading path are present, and the repository includes account/project persistence and conversation-history routes. However, a successful model load and HTTP 200 response do not establish that the model is useful. Previously supplied generation samples are incoherent, so the model must remain experimental and must not be promoted as production-ready.

No production code, model weights, tokenizer, dataset, database, secrets, or Render configuration were changed during this audit pass.

## Findings

### Critical — model quality is not established

- Previously supplied `/chat` responses contained incoherent text despite HTTP 200.
- The locally evaluated V2 checkpoint also produced incoherent Swahili and English samples.
- The supplied V2 best validation loss was approximately 5.109. This alone is not a sufficient quality measure for conversational behavior.
- Do not deploy or replace the live model with V2 until held-out language and conversation evaluations pass.

### High — deployed weight format and source checkpoint must be reconciled

- `backend/main.py` loads exactly `backend/model/tfai_weights.pt` using `torch.load(..., weights_only=True)`, then calls `load_state_dict(..., strict=True)`.
- The V2 training checkpoint previously inspected is a training bundle with keys such as `step`, `model`, `optimizer`, `scaler`, `best_val_loss`, and `config`.
- Therefore, the training bundle cannot simply be copied over the runtime weights file. The model state must be extracted and its architecture/config/tokenizer verified before any candidate artifact is staged.
- The runtime config declares vocabulary 16000, context 512, embedding 256, 8 heads, 6 layers, dropout 0.1.

### High — training data and instruction approval

- The previously audited personality conversation collection contains 42 records across seven languages.
- All 42 were marked pending and not human-approved.
- Several translated language records were translated from English; translation review is required before approval.
- Some non-English records had empty conversation context where English records had progressive context.
- These records must not be silently promoted or included in an approved training split.
- Existing instruction schema requires provenance, quality status, and an approved train/validation/test split.

### Medium — chat prompt compatibility

- `backend/conversation_context.py` adds role-labelled history and follow-up guidance when history exists.
- When there is no history, `build_chat_prompt` returns the raw user message.
- The training corpus format and tokenizer conventions must be checked before changing this prompt. Do not assume that adding an instruction wrapper will improve a model not trained on that wrapper.

### Medium — account and project backend

- `backend/accounts_projects.py` provides registration, login, current-user lookup, and owner-scoped project CRUD.
- Password hashing uses Argon2 through `pwdlib`; access tokens are HS256 JWTs with a 12-hour expiry.
- Project queries scope records to the authenticated owner.
- Database initialization uses SQLAlchemy `create_all`; the repository documentation itself recommends migrations before future schema changes.
- Rate limiting, email verification, password reset, and refresh-token rotation are not implemented according to the project documentation. These should be considered before public production use.

### Medium — runtime settings

- `backend/settings.py` protects updates with `TFAI_ADMIN_TOKEN` and constant-time token comparison.
- Settings are written atomically to a filesystem path that defaults to `/tmp/tfai_ai_settings.json`. On Render, persistence requires configuring `TFAI_SETTINGS_PATH` to a persistent disk path.
- Never expose or commit admin tokens, JWT secrets, or database URLs.

## Verified repository contracts

- Backend entry point: `backend/main.py`.
- Runtime model files: `backend/model/config.json`, `backend/model/tokenizer.json`, and `backend/model/tfai_weights.pt`.
- Chat endpoint: `POST /chat`; request accepts a message, up to 40 history turns, and bounded generation overrides.
- Health/diagnostics endpoints: `GET /health`, `GET /diagnostics`.
- AI settings: `GET /settings`, protected `PUT /settings`.
- Accounts/projects routes are mounted under `/api`; conversation persistence is implemented in the accounts/projects module.
- Backend dependencies are pinned in `backend/requirements.txt`.

## Next safe implementation sequence

1. Inspect the complete Colab instruction manager and schema, then test the real persistence/review/audit workflow without approving existing records.
2. Trace the exact training corpus, document boundaries, tokenizer training, special-token IDs, and preprocessing used to produce the V2 checkpoint.
3. Build a read-only artifact compatibility check that compares checkpoint config, tokenizer vocabulary/hash, state-dict keys/shapes, and runtime architecture.
4. Create a separate candidate checkpoint and a reproducible evaluation set for Swahili, English, and the other supported languages.
5. Compare baseline and candidate on held-out perplexity plus human-rated conversation tests; include empty-output, repetition, language consistency, and context-follow-up checks.
6. Only after passing tests, stage a runtime-compatible artifact and run API regression tests. Deploy only with explicit approval.

## Audit limitations

This is a static repository review plus the model/dataset evidence previously supplied in the conversation. It does not claim that live Render endpoints, PostgreSQL transactions, browser UI, concurrency, crash recovery, or the full Colab Drive contents were tested in this pass.
