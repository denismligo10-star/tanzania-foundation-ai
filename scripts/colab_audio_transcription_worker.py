"""Colab audio transcription worker using faster-whisper; transcripts remain pending admin review."""
from __future__ import annotations
import os
import tempfile
from pathlib import Path
import requests
from faster_whisper import WhisperModel

API = os.environ["TFAI_STAGING_API"].rstrip("/")
TOKEN = os.environ["TFAI_TRAINING_WORKER_TOKEN"]
HEADERS = {"X-TFAI-Worker-Token": TOKEN}
MODEL_SIZE = os.getenv("TFAI_WHISPER_MODEL", "small")
DEVICE = "cuda" if os.getenv("TFAI_WHISPER_DEVICE", "cuda") == "cuda" else "cpu"
COMPUTE = os.getenv("TFAI_WHISPER_COMPUTE_TYPE", "float16" if DEVICE == "cuda" else "int8")

def api(method: str, path: str, **kwargs):
    response = requests.request(method, API + path, headers=HEADERS, timeout=120, **kwargs)
    response.raise_for_status()
    return response.json() if response.content else None

def run_one_audio_job() -> bool:
    item = api("POST", "/api/admin/worker/audio/claim")
    audio = item.get("audio")
    if not audio:
        print("No queued audio.")
        return False
    audio_id = int(audio["id"])
    with tempfile.TemporaryDirectory(prefix="tfai-audio-") as folder:
        audio_path = Path(folder) / "source_audio"
        response = requests.get(item["download_url"], timeout=300)
        response.raise_for_status()
        audio_path.write_bytes(response.content)
        model = WhisperModel(MODEL_SIZE, device=DEVICE, compute_type=COMPUTE)
        segments, info = model.transcribe(str(audio_path), beam_size=5, vad_filter=True)
        transcript = " ".join(segment.text.strip() for segment in segments).strip()
        if not transcript:
            raise RuntimeError("Speech-to-text returned an empty transcript.")
        result = api("POST", f"/api/admin/worker/audio/{audio_id}/transcript",
                     json={"transcript": transcript, "reviewer_hint": f"Whisper {MODEL_SIZE}; detected={info.language}; confidence={info.language_probability:.3f}"})
        print({"audio_id": audio_id, "status": result["audio"]["status"], "training_record_id": result["training_record_id"], "detected_language": info.language})
        return True

if __name__ == "__main__":
    run_one_audio_job()
