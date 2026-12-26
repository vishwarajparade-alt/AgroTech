"""Cloud-backed UI translation service used by the farmer dashboard (no Ollama)."""

import json
import re
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from services.ai_provider_service import AIProviderError, generate_ai_completion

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
        out = await generate_ai_completion(
            system_prompt="Return only valid JSON matching the requested schema. No markdown.",
            user_prompt=prompt,
            history=[],
            temperature=0.0,
        )
        raw_txt = out["content"].strip()
        match = re.search(r"\{.*\}", raw_txt, re.S)
        decoded = json.loads(match.group(0) if match else raw_txt)
        translations = decoded.get("translations")
        if not isinstance(translations, list) or len(translations) != len(texts):
            raise ValueError("Unexpected translation response")
        translations = [str(item).strip().translate(_DEVANAGARI_DIGITS) for item in translations]
        return {"translations": translations}
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail="Cloud translation provider is currently unavailable.") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Translation service could not parse the translated output.") from exc
