"""Small, local UI translation service used by the farmer dashboard.

The application deliberately uses the locally installed Ollama model for text
that is not yet present in the hand-written translation catalogue.  This keeps
the language switch useful on every module without sending farm information or
screen text to a third-party translation service.
"""

import json
import re
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from config import OLLAMA_BASE_URL, OLLAMA_MODEL

router = APIRouter(prefix="/api/translation", tags=["translation"])


class TranslationRequest(BaseModel):
    language: Literal["Marathi", "Hindi"]
    texts: list[str] = Field(min_length=1, max_length=24)


_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def _clean_text(value: str) -> str:
    """Keep each UI string bounded and avoid translating blank values."""
    return value.strip()[:500]


@router.post("/ui")
async def translate_ui(payload: TranslationRequest):
    texts = [_clean_text(text) for text in payload.texts]
    if any(not text for text in texts):
        raise HTTPException(status_code=422, detail="Text values cannot be empty.")

    target = "Marathi (Devanagari script)" if payload.language == "Marathi" else "Hindi (Devanagari script)"
    prompt = (
        "You translate an agricultural web application's user interface. "
        f"Translate every English string below into {target}. "
        "Keep AgroTech AI, URLs, technical abbreviations, symbols, and ALL numbers exactly unchanged. "
        "Numbers must use ASCII English digits 0-9, never Devanagari digits. "
        "Do not add explanations, markdown, keys, or extra text. Return valid JSON only in this exact shape: "
        '{"translations":["first translated string","second translated string"]}. '
        "The translations array must have the same order and exact same number of entries as the input.\n\n"
        f"Input: {json.dumps(texts, ensure_ascii=False)}"
    )

    try:
        async with httpx.AsyncClient(timeout=70.0) as client:
            response = await client.post(
                f"{OLLAMA_BASE_URL}/api/chat",
                json={
                    "model": OLLAMA_MODEL,
                    "messages": [
                        {"role": "system", "content": "Return only valid JSON. Follow the requested output schema exactly."},
                        {"role": "user", "content": prompt},
                    ],
                    "stream": False,
                    "format": "json",
                    "options": {"temperature": 0},
                },
            )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Local translation engine is unavailable.") from exc

    if response.status_code != 200:
        raise HTTPException(status_code=503, detail="Local translation engine is unavailable.")

    try:
        content = response.json().get("message", {}).get("content", "")
        decoded = json.loads(content)
        translations = decoded.get("translations")
        if not isinstance(translations, list) or len(translations) != len(texts):
            raise ValueError("Unexpected translation response")
        translations = [str(item).strip().translate(_DEVANAGARI_DIGITS) for item in translations]
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=502, detail="Translation engine returned an invalid response.") from exc

    return {"translations": translations, "language": payload.language}
