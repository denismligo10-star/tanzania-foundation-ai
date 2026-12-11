import json
import threading
from typing import Literal
from pathlib import Path

import torch
from tokenizers import Tokenizer
from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from model.transformer import TanzaniaFoundationAI
from settings import read_settings, write_settings, SettingsUpdate, require_admin
from conversation_context import build_chat_prompt, encode_bounded_prompt
from accounts_projects import router as accounts_projects_router, initialize_database
from admin_training import router as admin_training_router, initialize_admin_training
from admin_training_extensions import router as admin_training_extensions_router, initialize_admin_training_extensions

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
model_config = {}
model_status = "not_loaded"
generation_lock = threading.Lock()

app = FastAPI(
    title=MODEL_NAME,
    description="TFAI multilingual AI API",
    version=MODEL_VERSION
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://denismligo10-star.github.io",
        "https://tanzania-foundation-ai-staging-ui.onrender.com",
        "https://tanzania-foundation-ai-staging-ui2.onrender.com",
        "http://localhost:5500",
        "http://127.0.0.1:5500"
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-TFAI-Admin-Token", "Authorization"]
)


app.include_router(accounts_projects_router)
app.include_router(admin_training_router)
app.include_router(admin_training_extensions_router)


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    # Recent turns from the active conversation. The trained model and its
    # generation path remain unchanged; these turns are supplied as context.
    history: list[ChatTurn] = Field(default_factory=list, max_length=40)
    # Omitted values use the current server-side AI Settings.
    max_new_tokens: int | None = Field(default=None, ge=1, le=120)
    temperature: float | None = Field(default=None, gt=0.0, le=2.0)
    top_k: int | None = Field(default=None, ge=1, le=100)


@app.on_event("startup")
def load_tfai():
    global model, tokenizer, model_status, model_config
    try:
        initialize_database()
        initialize_admin_training()
        initialize_admin_training_extensions()
        print("TFAI CLOUD DATABASE INITIALIZED")
    except Exception as error:
        # Keep the AI API available if PostgreSQL is temporarily unreachable.
        # Account/project requests will report a database error until it recovers.
        print("TFAI CLOUD DATABASE INITIALIZATION FAILED:", str(error))

    try:
        for file_path in [CONFIG_PATH, TOKENIZER_PATH, WEIGHTS_PATH]:
            if not file_path.exists():
                raise RuntimeError(f"Required model file missing: {file_path}")

        with open(CONFIG_PATH, "r", encoding="utf-8") as file:
            model_config = json.load(file)

        tokenizer = Tokenizer.from_file(str(TOKENIZER_PATH))
        if tokenizer.get_vocab_size() != model_config["vocab_size"]:
            raise RuntimeError("Tokenizer vocabulary mismatch")

        model = TanzaniaFoundationAI(model_config)
        state_dict = torch.load(WEIGHTS_PATH, map_location=DEVICE, weights_only=True)
        model.load_state_dict(state_dict, strict=True)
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


@app.get("/")
def home():
    return {
        "name": MODEL_NAME,
        "status": "API is running",
        "model_status": model_status
    }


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


@app.get("/settings")
def get_ai_settings():
    # Safe public subset: no admin credential or filesystem path is returned.
    return read_settings()


@app.put("/settings", dependencies=[Depends(require_admin)])
def update_ai_settings(settings: SettingsUpdate):
    return {"saved": True, "settings": write_settings(settings)}


@app.get("/diagnostics")
def diagnostics():
    current = read_settings()
    return {
        "api_status": "running",
        "model_status": model_status,
        "model_loaded": model is not None,
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "device": str(DEVICE),
        "tokenizer_loaded": tokenizer is not None,
        "vocabulary_size": tokenizer.get_vocab_size() if tokenizer is not None else None,
        "model_config": {
            key: model_config.get(key)
            for key in ("vocab_size", "block_size", "n_embd", "n_heads", "n_layers")
        } if model_config else None,
        "generation_settings": current,
        "experimental": True
    }


@app.post("/chat")
def chat(request: ChatRequest):
    if model is None or tokenizer is None:
        raise HTTPException(status_code=503, detail="TFAI model is not ready")

    message = request.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message cannot be empty")

    try:
        settings = read_settings()
        max_new_tokens = request.max_new_tokens if request.max_new_tokens is not None else settings["max_new_tokens"]
        temperature = request.temperature if request.temperature is not None else settings["temperature"]
        top_k = request.top_k if request.top_k is not None else settings["top_k"]

        # Build a bounded dialogue prompt so follow-up questions can refer
        # to earlier turns in this same chat. Keep the existing tokenizer,
        # checkpoint, model.generate implementation and sampling settings.
        recent_turns = request.history[-20:]
        prompt = build_chat_prompt(message, recent_turns)

        context_limit = int(model_config.get("block_size", 512))
        encoded = encode_bounded_prompt(tokenizer, prompt, context_limit)
        input_ids = torch.tensor([[2] + encoded], dtype=torch.long, device=DEVICE)

        with generation_lock:
            with torch.inference_mode():
                output_ids = model.generate(
                    input_ids,
                    max_new_tokens=max_new_tokens,
                    temperature=temperature,
                    top_k=top_k,
                    eos_token_id=3
                )

        generated_ids = output_ids[0, input_ids.shape[1]:].tolist()
        answer = tokenizer.decode(generated_ids, skip_special_tokens=True).strip()
        if not answer:
            answer = "Samahani, sijapata jibu. Tafadhali jaribu tena."

        return {
            "reply": answer,
            "answer": answer,
            "response": answer,
            "model": MODEL_NAME,
            "context_turns": len(recent_turns),
            "experimental": True
        }
    except HTTPException:
        raise
    except Exception as error:
        print("CHAT ERROR:", str(error))
        raise HTTPException(status_code=500, detail="Model generation failed")


# Serve the staging web client from the same service to avoid static-site publish-path 404s.
app.mount("/app", StaticFiles(directory=str(BASE_DIR.parent / "web"), html=True), name="web")
