# TFAI AI Settings deployment

The AI Settings panel is available from the chat sidebar. The panel can read
current generation settings and diagnostics without an admin credential.
Saving changes requires a server-side secret.

## Required Render environment variable

Set `TFAI_ADMIN_TOKEN` in the backend Render service's Environment settings.
Use a long, random secret. Never put this value in source code, GitHub, or
frontend JavaScript. The settings panel asks for it when an administrator
saves changes; it is held only in page memory and cleared after the request.

## Persistence

The backend currently defaults to `/tmp/tfai_ai_settings.json`. This supports
runtime changes but is ephemeral and may be cleared on restart or redeploy.

To retain settings across restarts, attach a Render persistent disk to the
backend service and set:

```text
TFAI_SETTINGS_PATH=/var/data/tfai_ai_settings.json
```

The disk mount path must be `/var/data` for this example, or change the
environment variable to match the mount path you configure.

## API

- `GET /settings`: read the current generation settings.
- `PUT /settings`: update settings; requires `X-TFAI-Admin-Token`.
- `GET /diagnostics`: inspect model load state, tokenizer, device, model
  configuration, and active generation settings.

The adjustable generation controls are max new tokens (1-120), temperature
(0-2, greater than zero), and top-k (1-100). Chat requests that omit these
fields use the server's saved settings. This does not change model weights,
training data, or model quality.
