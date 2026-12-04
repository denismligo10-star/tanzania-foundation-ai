"""Lazy-loaded Swahili text-to-speech endpoints for Tanzania Foundation AI.

The existing /chat endpoint remains independent. The MMS model is loaded only
when /voice/tts is first called so API startup and ordinary chat do not pay the
TTS model's download or memory cost.
"""
from __future__ import annotations

import io
import logging
import os
import threading

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/voice", tags=["voice"])
TTS_MODEL_ID = os.getenv("TFAI_TTS_MODEL", "facebook/mms-tts-swh")

_tts_model = None
_tts_tokenizer = None
_load_lock = threading.Lock()
_generation_lock = threading.Lock()


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


def _load_tts_model():
    """Load the Swahili MMS model once, on demand."""
    global _tts_model, _tts_tokenizer

    if _tts_model is not None and _tts_tokenizer is not None:
        return _tts_model, _tts_tokenizer

    with _load_lock:
        if _tts_model is not None and _tts_tokenizer is not None:
            return _tts_model, _tts_tokenizer

        try:
            import torch
            from transformers import AutoTokenizer, VitsModel

            tokenizer = AutoTokenizer.from_pretrained(TTS_MODEL_ID)
            model = VitsModel.from_pretrained(TTS_MODEL_ID)
            model.to(torch.device("cpu"))
            model.eval()

            _tts_tokenizer = tokenizer
            _tts_model = model
            logger.info("TFAI Swahili TTS model loaded: %s", TTS_MODEL_ID)
            return _tts_model, _tts_tokenizer
        except Exception as error:
            logger.exception("TFAI TTS model loading failed")
            raise RuntimeError("Swahili voice model could not be loaded") from error


def generate_wav(text: str) -> bytes:
    """Generate a WAV byte stream from Swahili text."""
    import numpy as np
    import torch
    from scipy.io import wavfile

    model, tokenizer = _load_tts_model()
    inputs = tokenizer(text, return_tensors="pt")

    # Keep inference serialized to limit peak memory on small CPU instances.
    with _generation_lock, torch.inference_mode():
        waveform = model(**inputs).waveform.squeeze().detach().cpu().numpy()

    waveform = np.nan_to_num(waveform, nan=0.0, posinf=0.0, neginf=0.0)
    pcm = (np.clip(waveform, -1.0, 1.0) * 32767.0).astype(np.int16)

    output = io.BytesIO()
    wavfile.write(output, int(model.config.sampling_rate), pcm)
    output.seek(0)
    return output.read()


@router.get("/health")
def voice_health():
    return {
        "status": "ready",
        "tts_language": "swh",
        "tts_model": TTS_MODEL_ID,
        "model_loaded": _tts_model is not None and _tts_tokenizer is not None,
    }


@router.post("/tts")
def text_to_speech(request: TTSRequest):
    text = request.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Text cannot be empty.")

    try:
        audio_bytes = generate_wav(text)
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except Exception as error:
        logger.exception("TFAI TTS generation failed")
        raise HTTPException(status_code=500, detail="Voice generation failed.") from error

    return StreamingResponse(
        io.BytesIO(audio_bytes),
        media_type="audio/wav",
        headers={"Content-Disposition": 'inline; filename="tfai-voice.wav"'},
    )
