"""Small, testable dialogue-context builder for the trained TFAI model.

This does not replace or fine-tune the model. It supplies recent turns to the
existing autoregressive generation path and makes common follow-up requests
explicitly refer to the immediately preceding exchange.
"""
from __future__ import annotations

from collections.abc import Iterable
import re
from typing import Any

FOLLOW_UP_PHRASES = (
    "eleza zaidi",
    "fafanua zaidi",
    "endelea",
    "endelea kueleza",
    "toa mfano",
    "mifano zaidi",
    "kwa nini",
    "vipi",
    "hiyo ina maana gani",
    "what do you mean",
    "explain more",
    "tell me more",
    "elaborate",
    "go on",
    "continue",
    "give an example",
    "more examples",
    "why",
    "how so",
)


def is_contextual_follow_up(message: str) -> bool:
    """Return True for common short requests that depend on prior context."""
    # Tokenize words so punctuation does not break phrase matching.
    normalized = " ".join(re.findall(r"\w+", message.casefold(), flags=re.UNICODE))
    return any(
        normalized == phrase or normalized.startswith(phrase + " ")
        for phrase in FOLLOW_UP_PHRASES
    )


def build_chat_prompt(
    message: str,
    history: Iterable[Any] = (),
    language: str = "sw",
) -> str:
    """Format dialogue context with a strict per-conversation response language."""
    current = message.strip()
    selected_language = "en" if language == "en" else "sw"
    if selected_language == "en":
        instruction = (
            "Respond in English only for this entire conversation. "
            "Keep explanations, questions, and follow-up answers in English. "
            "Do not switch languages just because the user includes words from another language. "
            "Keep proper names, quoted text, and code unchanged when needed."
        )
    else:
        instruction = (
            "Jibu kwa Kiswahili pekee katika mazungumzo haya yote. "
            "Maelezo, maswali, na majibu ya ufuatiliaji yawe kwa Kiswahili. "
            "Usibadilishe lugha kwa sababu tu mtumiaji ametumia maneno ya lugha nyingine. "
            "Hifadhi majina maalumu, nukuu, na msimbo kama inavyohitajika."
        )
    turns: list[str] = []
    for turn in list(history)[-20:]:
        role = getattr(turn, "role", None)
        content = str(getattr(turn, "content", "")).strip()
        if role not in ("user", "assistant") or not content:
            continue
        speaker = "User" if role == "user" else "Assistant"
        turns.append(f"{speaker}: {content}")

    if len(turns) == 1:
        return "\n".join([*turns, f"User: {current}", "Assistant:"])

    if is_contextual_follow_up(current):
        turns.append(
            "Follow-up guidance: The latest user message refers to the "
            "immediately preceding conversation. Continue that topic and "
            "use the earlier details; do not treat the request as standalone."
        )
    turns.append(f"User: {current}")
    # Put the policy immediately before generation so it remains prominent
    # even when the prompt is truncated to the model's context window.
    turns.append(f"System: Language instruction: {instruction}")
    turns.append("Assistant:")
    return "\n".join(turns)


def encode_bounded_prompt(tokenizer: Any, prompt: str, context_limit: int) -> list[int]:
    """Keep the newest prompt tokens within the model's positional limit."""
    limit = max(1, int(context_limit) - 1)  # reserve one token for BOS
    token_ids = tokenizer.encode(prompt).ids
    return token_ids[-limit:]
