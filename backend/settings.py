"""Runtime AI settings with token-protected administration.

Settings are stored on the configured filesystem path. On Render, use a
persistent disk and set TFAI_SETTINGS_PATH to a path on that disk if settings
must survive service restarts and deployments.
"""
import hmac
import json
import os
import tempfile
from pathlib import Path
from threading import RLock
from typing import Any

from fastapi import Header, HTTPException
from pydantic import BaseModel, Field

SETTINGS_PATH = Path(os.getenv("TFAI_SETTINGS_PATH", "/tmp/tfai_ai_settings.json"))
_LOCK = RLock()

DEFAULT_SETTINGS: dict[str, Any] = {
    "max_new_tokens": 80,
    "temperature": 0.7,
    "top_k": 40,
}

class SettingsUpdate(BaseModel):
    max_new_tokens: int = Field(default=80, ge=1, le=120)
    temperature: float = Field(default=0.7, gt=0.0, le=2.0)
    top_k: int = Field(default=40, ge=1, le=100)

def read_settings() -> dict[str, Any]:
    with _LOCK:
        try:
            data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Settings file must contain an object")
            merged = DEFAULT_SETTINGS | data
            # Validate persisted values before using them.
            return SettingsUpdate(**merged).model_dump()
        except FileNotFoundError:
            return DEFAULT_SETTINGS.copy()
        except Exception:
            # Do not silently use corrupted persisted settings.
            raise HTTPException(status_code=500, detail="AI settings storage is invalid")

def write_settings(settings: SettingsUpdate) -> dict[str, Any]:
    data = settings.model_dump()
    with _LOCK:
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(
            prefix=".tfai-settings-", suffix=".tmp", dir=str(SETTINGS_PATH.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temp_name, 0o600)
            os.replace(temp_name, SETTINGS_PATH)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
    return data

def require_admin(x_tfai_admin_token: str | None = Header(default=None)) -> None:
    expected = os.getenv("TFAI_ADMIN_TOKEN", "")
    if not expected:
        raise HTTPException(status_code=503, detail="Admin settings are not configured")
    if not x_tfai_admin_token or not hmac.compare_digest(x_tfai_admin_token, expected):
        raise HTTPException(status_code=401, detail="Invalid admin token")
