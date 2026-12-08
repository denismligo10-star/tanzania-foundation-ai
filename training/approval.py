"""Lightweight approval policy shared by SFT training and evaluation.

No PyTorch dependency: this module can be tested in minimal CI environments.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any


APPROVED_STATUSES = {"approved", "human_approved", "native_reviewed_approved"}
NATIVE_REVIEW_STATUSES = {
    "native_speaker_reviewed",
    "native_reviewed",
    "verified_by_native_speaker",
}


def is_approved(record: dict[str, Any]) -> bool:
    """Require record approval and explicit native-speaker language review."""
    status = str(record.get("review_status", record.get("status", ""))).casefold()
    if status not in APPROVED_STATUSES:
        return False
    quality = record.get("quality_review")
    if not isinstance(quality, dict):
        return False
    language_review = str(quality.get("language_review", "")).casefold()
    reviewer = str(quality.get("reviewer", "")).strip()
    return language_review in NATIVE_REVIEW_STATUSES and bool(reviewer)


def unique_approved(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    approved = []
    for record in records:
        if not is_approved(record):
            continue
        rid = str(record.get("id") or hashlib.sha256(
            json.dumps(record, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest())
        if rid not in seen:
            seen.add(rid)
            approved.append(record)
    return approved
