
import json
import threading
from pathlib import Path

import torch
from tokenizers import Tokenizer
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from model.transformer import TanzaniaFoundationAI


# =========================================================
# CONFIGURATION
# =========================================================

BASE_DIR = Path(__file__).resolve().parent
MODEL_DIR = BASE_DIR / "model"

CONFIG_PATH = MODEL_DIR / "config.json"
TOKENIZER_PATH = MODEL_DIR / "tokenizer.json"
WEIGHTS_PATH = MODEL_DIR / "tfai_weights.pt"

DEVICE = torch.device("cpu")

torch.set_num_threads(1)

MODEL_NAME = "Tanzania Foundation AI"
MODEL_VERSION = "1.0.0"

model = None
tokenizer = None
model_status = "not_loaded"

generation_lock = threading.Lock()


# =========================================================
# FASTAPI APPLICATION
# =========================================================

app = FastAPI(
    title=MODEL_NAME,
    description="TFAI multilingual AI API",
    version=MODEL_VERSION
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


# =========================================================
# REQUEST FORMAT
# =========================================================

class ChatRequest(BaseModel):
    message: str = Field(
        min_length=1,
        max_length=4000
    )

    max_new_tokens: int = Field(
        default=80,
        ge=1,
        le=120
    )

    temperature: float = Field(
        default=0.7,
        gt=0.0,
        le=2.0
    )

    top_k: int = Field(
        default=40,
        ge=1,
        le=100
    )


# =========================================================
# LOAD TFAI MODEL
# =========================================================

@app.on_event("startup")
def load_tfai():
    global model, tokenizer, model_status

    try:
        required_files = [
            CONFIG_PATH,
            TOKENIZER_PATH,
            WEIGHTS_PATH
        ]

        for file_path in required_files:
            if not file_path.exists():
                raise RuntimeError(
                    f"Required model file missing: {file_path}"
                )

        with open(
            CONFIG_PATH,
            "r",
            encoding="utf-8"
        ) as file:
            config = json.load(file)

        tokenizer = Tokenizer.from_file(
            str(TOKENIZER_PATH)
        )

        if tokenizer.get_vocab_size() != config["vocab_size"]:
            raise RuntimeError(
                "Tokenizer vocabulary mismatch"
            )

        model = TanzaniaFoundationAI(config)

        state_dict = torch.load(
            WEIGHTS_PATH,
            map_location=DEVICE,
            weights_only=True
        )

        model.load_state_dict(
            state_dict,
            strict=True
        )

        model.to(DEVICE)
        model.eval()

        model_status = "ready"

        print("TFAI MODEL LOADED SUCCESSFULLY")
        print("Device:", DEVICE)
        print("Vocabulary:", tokenizer.get_vocab_size())

    except Exception as error:
        model_status = "error"
        model = None
        tokenizer = None

        print("TFAI MODEL LOADING FAILED:", str(error))
        raise


# =========================================================
# HOME ENDPOINT
# =========================================================

@app.get("/")
def home():
    return {
        "name": MODEL_NAME,
        "status": "API is running",
        "model_status": model_status
    }


# =========================================================
# HEALTH CHECK
# =========================================================

@app.get("/health")
def health():
    return {
        "name": MODEL_NAME,
        "api_status": "running",
        "model_status": model_status,
        "status": "ready" if model is not None else "loading",
        "device": str(DEVICE),
        "experimental": True
    }


# =========================================================
# CHAT ENDPOINT
# =========================================================

@app.post("/chat")
def chat(request: ChatRequest):

    if model is None or tokenizer is None:
        raise HTTPException(
            status_code=503,
            detail="TFAI model is not ready"
        )

    message = request.message.strip()

    if not message:
        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty"
        )

    try:
        encoded = tokenizer.encode(message).ids

        # Keep the latest 350 prompt tokens.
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
                    temperature=request.temperature,
                    top_k=request.top_k,
                    eos_token_id=3
                )

        generated_ids = output_ids[
            0, input_ids.shape[1]:
        ].tolist()

        answer = tokenizer.decode(
            generated_ids,
            skip_special_tokens=True
        ).strip()

        if not answer:
            answer = (
                "Samahani, sijapata jibu. "
                "Tafadhali jaribu tena."
            )

        return {
            "reply": answer,
            "answer": answer,
            "response": answer,
            "model": MODEL_NAME,
            "experimental": True
        }

    except Exception as error:
        print("CHAT ERROR:", str(error))

        raise HTTPException(
            status_code=500,
            detail="Model generation failed"
        )
