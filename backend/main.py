
import os
import json
import threading
from pathlib import Path

import torch
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from tokenizers import Tokenizer

from model.transformer import TanzaniaFoundationAI

# -----------------------------
# CONFIGURATION
# -----------------------------

BASE_DIR = Path(__file__).resolve().parent
MODEL_DIR = BASE_DIR / "model"

WEIGHTS_PATH = MODEL_DIR / "tfai_weights.pt"
CONFIG_PATH = MODEL_DIR / "config.json"
TOKENIZER_PATH = MODEL_DIR / "tokenizer.json"

DEVICE = torch.device("cpu")

torch.set_num_threads(1)

app = FastAPI(
    title="Tanzania Foundation AI",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://denismligo10-star.github.io",
        "http://localhost:5500",
        "http://127.0.0.1:5500"
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"]
)

model = None
tokenizer = None
generation_lock = threading.Lock()


# -----------------------------
# LOAD MODEL
# -----------------------------

@app.on_event("startup")
def load_model():

    global model, tokenizer

    required_files = [
        WEIGHTS_PATH,
        CONFIG_PATH,
        TOKENIZER_PATH
    ]

    for file in required_files:
        if not file.exists():
            raise RuntimeError(
                f"Required model file missing: {file}"
            )

    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        config = json.load(f)

    tokenizer = Tokenizer.from_file(str(TOKENIZER_PATH))

    if tokenizer.get_vocab_size() != config["vocab_size"]:
        raise RuntimeError("Tokenizer vocabulary mismatch")

    model = TanzaniaFoundationAI(config)

    state_dict = torch.load(
        WEIGHTS_PATH,
        map_location=DEVICE,
        weights_only=True
    )

    model.load_state_dict(state_dict, strict=True)
    model.to(DEVICE)
    model.eval()

    print("TFAI MODEL LOADED SUCCESSFULLY")
    print("Device:", DEVICE)
    print("Vocabulary:", tokenizer.get_vocab_size())


# -----------------------------
# REQUEST FORMAT
# -----------------------------

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    max_new_tokens: int = Field(default=100, ge=1, le=150)


# -----------------------------
# HEALTH CHECK
# -----------------------------

@app.get("/")
def home():
    return {
        "name": "Tanzania Foundation AI",
        "status": "API is running"
    }


@app.get("/health")
def health():
    return {
        "status": "ready" if model is not None else "loading",
        "model": "Tanzania Foundation AI",
        "device": str(DEVICE)
    }


# -----------------------------
# CHAT ENDPOINT
# -----------------------------

@app.post("/chat")
def chat(request: ChatRequest):

    if model is None or tokenizer is None:
        raise HTTPException(
            status_code=503,
            detail="TFAI model is not loaded"
        )

    message = request.message.strip()

    if not message:
        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty"
        )

    try:
        encoded = tokenizer.encode(message).ids

        # Leave room for generated tokens.
        encoded = encoded[-350:]

        input_ids = torch.tensor(
            [[2] + encoded],
            dtype=torch.long,
            device=DEVICE
        )

        with generation_lock:
            with torch.inference_mode():
                output_ids = model.generate(
                    input_ids,
                    max_new_tokens=request.max_new_tokens,
                    temperature=0.7,
                    top_k=40,
                    eos_token_id=3
                )

        generated_ids = output_ids[0, input_ids.shape[1]:].tolist()

        answer = tokenizer.decode(
            generated_ids,
            skip_special_tokens=True
        ).strip()

        if not answer:
            answer = "Samahani, sijapata jibu. Tafadhali jaribu tena."

        return {
            "reply": answer,
            "response": answer,
            "answer": answer,
            "model": "Tanzania Foundation AI"
        }

    except Exception as error:
        print("CHAT ERROR:", str(error))
        raise HTTPException(
            status_code=500,
            detail="Model generation failed"
        )
