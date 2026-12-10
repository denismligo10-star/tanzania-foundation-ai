#!/usr/bin/env python3
"""Non-destructive HTTP smoke test for a manually deployed TFAI candidate."""
from __future__ import annotations
import argparse, json, sys, urllib.error, urllib.request

def request_json(url: str, method: str = "GET", payload: dict | None = None, timeout: int = 45):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method,
        headers={"Content-Type": "application/json"} if data is not None else {})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status, json.loads(response.read().decode("utf-8"))

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True, help="Render URL without trailing slash.")
    parser.add_argument("--message", default="Habari Tanzania Foundation AI. Jibu kwa sentensi moja.")
    parser.add_argument("--timeout", type=int, default=60)
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    report = {"base_url": base, "checks": {}, "passed": False}
    try:
        status, health = request_json(base + "/health", timeout=args.timeout)
        report["checks"]["health"] = {
            "http_status": status, "model_status_ready": health.get("model_status") == "ready",
            "api_status_running": health.get("api_status") == "running", "device": health.get("device")}
        status, diagnostics = request_json(base + "/diagnostics", timeout=args.timeout)
        report["checks"]["diagnostics"] = {
            "http_status": status, "model_loaded": diagnostics.get("model_loaded") is True,
            "tokenizer_loaded": diagnostics.get("tokenizer_loaded") is True,
            "vocabulary_size": diagnostics.get("vocabulary_size")}
        status, chat = request_json(base + "/chat", "POST", {"message": args.message}, args.timeout)
        answer = str(chat.get("reply") or chat.get("answer") or chat.get("response") or "").strip()
        report["checks"]["chat"] = {
            "http_status": status, "non_empty_reply": bool(answer),
            "reply_preview": answer[:240], "context_turns_field_present": "context_turns" in chat}
        checks = report["checks"]
        report["passed"] = all([
            checks["health"]["model_status_ready"], checks["health"]["api_status_running"],
            checks["diagnostics"]["model_loaded"], checks["diagnostics"]["tokenizer_loaded"],
            checks["chat"]["non_empty_reply"]])
    except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
