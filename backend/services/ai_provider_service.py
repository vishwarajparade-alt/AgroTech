"""
AgroTech AI — Cloud AI Provider Orchestration & Streaming Service

Replaces removed local Ollama with real cloud AI providers:
1. Google Gemini API (`GEMINI_API_KEY`) — supports streaming, text, vision & documents
2. OpenAI API (`OPENAI_API_KEY`) — supports streaming, text & vision
3. Hugging Face Inference Router (`HF_TOKEN`) — supports OpenAI-compatible SSE streaming

Strict guarantees:
- Never exposes API keys or secrets in responses or logs.
- Never fabricates fake AI answers or pretends static fallback text was AI-generated.
- Enforces clean timeouts, rate-limit handling, and structured errors (`NO_AI_PROVIDER`,
  `RATE_LIMITED`, `TIMEOUT`, `AUTH_ERROR`, `PROVIDER_ERROR`).
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

import httpx
from fastapi import HTTPException

from config import GEMINI_API_KEY, GEMINI_MODEL, HF_MODEL, HF_TOKEN, OPENAI_API_KEY, OPENAI_MODEL, sync_backend_env

logger = logging.getLogger("agrotech.ai_provider")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    logger.addHandler(_handler)
logger.setLevel(logging.INFO)
logger.propagate = False


class AIProviderError(Exception):
    """Structured non-secret AI provider failure."""

    def __init__(
        self,
        message: str,
        code: str = "PROVIDER_ERROR",
        status_code: int = 502,
        provider: Optional[str] = None,
    ) -> None:
        self.message = message
        self.code = code
        self.status_code = status_code
        self.provider = provider
        super().__init__(message)


MODEL_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "gemini:gemini-2.5-flash",
        "provider": "gemini",
        "model": "gemini-2.5-flash",
        "label": "Gemini 2.5 Flash",
        "description": "Fast multimodal model for English, Hindi & Marathi.",
        "supports_vision": True,
        "supports_streaming": True,
    },
    {
        "id": "gemini:gemini-2.5-pro",
        "provider": "gemini",
        "model": "gemini-2.5-pro",
        "label": "Gemini 2.5 Pro",
        "description": "Deep agronomic reasoning & complex planning.",
        "supports_vision": True,
        "supports_streaming": True,
    },
    {
        "id": "gemini:gemini-2.0-flash",
        "provider": "gemini",
        "model": "gemini-2.0-flash",
        "label": "Gemini 2.0 Flash",
        "description": "Reliable general agricultural assistant.",
        "supports_vision": True,
        "supports_streaming": True,
    },
    {
        "id": "openai:gpt-4o-mini",
        "provider": "openai",
        "model": "gpt-4o-mini",
        "label": "GPT-4o Mini",
        "description": "Fast OpenAI chat & image analysis.",
        "supports_vision": True,
        "supports_streaming": True,
    },
    {
        "id": "openai:gpt-4o",
        "provider": "openai",
        "model": "gpt-4o",
        "label": "GPT-4o",
        "description": "High-accuracy OpenAI multimodal reasoning.",
        "supports_vision": True,
        "supports_streaming": True,
    },
    {
        "id": "huggingface:Qwen/Qwen2.5-7B-Instruct",
        "provider": "huggingface",
        "model": "Qwen/Qwen2.5-7B-Instruct",
        "label": "Qwen 2.5 7B Instruct",
        "description": "Multilingual open model via Hugging Face Router.",
        "supports_vision": False,
        "supports_streaming": True,
    },
    {
        "id": "huggingface:meta-llama/Llama-3.1-8B-Instruct",
        "provider": "huggingface",
        "model": "meta-llama/Llama-3.1-8B-Instruct",
        "label": "Llama 3.1 8B Instruct",
        "description": "Open model via Hugging Face Inference Router.",
        "supports_vision": False,
        "supports_streaming": True,
    },
]


def _clean_env(name: str, default: str = "") -> str:
    val = os.getenv(name, default).strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        val = val[1:-1].strip()
    return val


def _get_runtime_keys() -> Dict[str, str]:
    sync_backend_env()
    gemini_key = _clean_env("GEMINI_API_KEY", GEMINI_API_KEY)
    openai_key = _clean_env("OPENAI_API_KEY", OPENAI_API_KEY)
    hf_token = _clean_env("HF_TOKEN", HF_TOKEN)
    raw_gemini_model = _clean_env("GEMINI_MODEL", GEMINI_MODEL)
    gemini_model = "gemini-2.5-flash" if not raw_gemini_model or raw_gemini_model == "gemini-3.8-flash" else raw_gemini_model
    openai_model = _clean_env("OPENAI_MODEL", OPENAI_MODEL) or "gpt-4o-mini"
    hf_model = _clean_env("HF_MODEL", HF_MODEL) or "Qwen/Qwen2.5-7B-Instruct"
    return {
        "gemini_key": gemini_key,
        "openai_key": openai_key,
        "hf_token": hf_token,
        "gemini_model": gemini_model,
        "openai_model": openai_model,
        "hf_model": hf_model,
    }


def _provider_configured(provider: str, keys: Dict[str, str]) -> bool:
    if provider == "gemini":
        return bool(keys["gemini_key"])
    if provider == "openai":
        return bool(keys["openai_key"])
    if provider == "huggingface":
        return bool(keys["hf_token"])
    return False


def get_ai_engine_status() -> Dict[str, Any]:
    """Return real configured AI provider & model catalog (never fakes unconfigured models)."""
    keys = _get_runtime_keys()

    default_gemini_id = f"gemini:{keys['gemini_model']}"
    default_openai_id = f"openai:{keys['openai_model']}"
    default_hf_id = f"huggingface:{keys['hf_model']}"

    seen_ids = set()
    models: List[Dict[str, Any]] = []
    for entry in MODEL_CATALOG:
        item = dict(entry)
        item["available"] = _provider_configured(entry["provider"], keys)
        item["recommended"] = item["id"] in (default_gemini_id, default_openai_id, default_hf_id)
        seen_ids.add(item["id"])
        models.append(item)

    # Ensure custom configured env models appear cleanly if not already in static catalog
    custom_entries = [
        ("gemini", keys["gemini_model"], f"Gemini ({keys['gemini_model']})", True),
        ("openai", keys["openai_model"], f"OpenAI ({keys['openai_model']})", True),
        ("huggingface", keys["hf_model"], f"HF ({keys['hf_model']})", False),
    ]
    for prov, mod_name, label, vision in custom_entries:
        cid = f"{prov}:{mod_name}"
        if cid not in seen_ids:
            models.insert(
                0,
                {
                    "id": cid,
                    "provider": prov,
                    "model": mod_name,
                    "label": label,
                    "description": f"Configured {prov.title()} model from server environment.",
                    "supports_vision": vision,
                    "supports_streaming": True,
                    "available": _provider_configured(prov, keys),
                    "recommended": True,
                },
            )

    available_models = [m for m in models if m["available"]]
    active_default = (
        default_gemini_id
        if keys["gemini_key"]
        else default_openai_id
        if keys["openai_key"]
        else default_hf_id
        if keys["hf_token"]
        else None
    )
    active_provider = (
        "gemini"
        if keys["gemini_key"]
        else "openai"
        if keys["openai_key"]
        else "huggingface"
        if keys["hf_token"]
        else None
    )

    return {
        "configured": len(available_models) > 0,
        "active_primary_provider": active_provider,
        "active_default_model": active_default,
        "providers": {
            "gemini": {"configured": bool(keys["gemini_key"]), "default_model": keys["gemini_model"]},
            "openai": {"configured": bool(keys["openai_key"]), "default_model": keys["openai_model"]},
            "huggingface": {"configured": bool(keys["hf_token"]), "default_model": keys["hf_model"]},
        },
        "models": models,
        "available_models": available_models,
    }


def _resolve_provider_chain(requested_model: Optional[str], needs_vision: bool = False) -> List[Tuple[str, str]]:
    """Build ordered (provider, model_name) execution list honoring explicit user model selection."""
    keys = _get_runtime_keys()
    configured_defaults: List[Tuple[str, str]] = []
    if keys["gemini_key"]:
        for g_mod in (keys["gemini_model"], "gemini-2.5-flash", "gemini-2.0-flash"):
            if ("gemini", g_mod) not in configured_defaults:
                configured_defaults.append(("gemini", g_mod))
    if keys["openai_key"]:
        configured_defaults.append(("openai", keys["openai_model"]))
    if keys["hf_token"] and not needs_vision:
        configured_defaults.append(("huggingface", keys["hf_model"]))

    if not any([keys["gemini_key"], keys["openai_key"], keys["hf_token"]]):
        raise AIProviderError(
            "No AI chat provider is currently configured on the server. "
            "Set GEMINI_API_KEY, OPENAI_API_KEY, or HF_TOKEN in backend environment variables to enable AI Chat.",
            code="NO_AI_PROVIDER",
            status_code=503,
        )

    if requested_model:
        raw = requested_model.strip()
        req_provider: Optional[str] = None
        req_name = raw
        if ":" in raw and raw.split(":", 1)[0].lower() in {"gemini", "openai", "huggingface"}:
            req_provider, req_name = raw.split(":", 1)
            req_provider = req_provider.lower()
        else:
            lower = raw.lower()
            if lower.startswith("gemini"):
                req_provider = "gemini"
            elif lower.startswith(("gpt-", "o1", "o3", "o4")):
                req_provider = "openai"
            elif "/" in raw:
                req_provider = "huggingface"

        if req_provider:
            if not _provider_configured(req_provider, keys):
                env_hint = {
                    "gemini": "GEMINI_API_KEY",
                    "openai": "OPENAI_API_KEY",
                    "huggingface": "HF_TOKEN",
                }[req_provider]
                raise AIProviderError(
                    f"The selected model ({raw}) is unavailable because {env_hint} is not configured on the backend. "
                    "Choose an available model from the selector or configure the provider API key.",
                    code="MODEL_UNAVAILABLE",
                    status_code=503,
                    provider=req_provider,
                )
            chain: List[Tuple[str, str]] = [(req_provider, req_name)]
            for prov, mod in configured_defaults:
                if (prov, mod) != (req_provider, req_name):
                    chain.append((prov, mod))
            return chain

    if not configured_defaults:
        raise AIProviderError(
            "Image understanding requires a vision-capable AI provider (GEMINI_API_KEY or OPENAI_API_KEY).",
            code="NO_VISION_PROVIDER",
            status_code=503,
        )
    return configured_defaults


def _classify_http_status(provider: str, status_code: int, body_text: str) -> AIProviderError:
    safe_msg = ""
    try:
        parsed = json.loads(body_text)
        if isinstance(parsed, dict):
            err = parsed.get("error")
            if isinstance(err, dict):
                safe_msg = str(err.get("message") or err.get("status") or "")
            else:
                safe_msg = str(err or parsed.get("message") or "")
    except Exception:
        safe_msg = ""
    safe_msg = " ".join(safe_msg.split())[:200]

    label = provider.title()
    if status_code in (401, 403) or (
        provider == "gemini"
        and status_code == 400
        and any(tok in safe_msg.lower() for tok in ("api key", "api_key_invalid", "invalid argument"))
    ):
        return AIProviderError(
            f"{label} API key is invalid or unauthorized. Please check the server's {provider.upper()} API key configuration.",
            code="AUTH_ERROR",
            status_code=502,
            provider=provider,
        )
    if status_code == 429:
        return AIProviderError(
            f"{label} API rate limit or quota reached. Please wait a few seconds or switch to another configured model.",
            code="RATE_LIMITED",
            status_code=429,
            provider=provider,
        )
    if status_code == 404:
        return AIProviderError(
            f"{label} model endpoint returned 404 ({safe_msg or 'model not found'}).",
            code="MODEL_NOT_FOUND",
            status_code=502,
            provider=provider,
        )
    return AIProviderError(
        f"{label} API returned HTTP {status_code}" + (f": {safe_msg}" if safe_msg else "."),
        code="PROVIDER_ERROR",
        status_code=502,
        provider=provider,
    )


def _gemini_contents(
    user_prompt: str,
    history: List[Dict[str, str]],
    image_attachments: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    contents: List[Dict[str, Any]] = []
    for turn in history[-14:]:
        role = "model" if turn.get("role") == "assistant" else "user"
        text = str(turn.get("content") or "").strip()
        if text:
            contents.append({"role": role, "parts": [{"text": text}]})

    parts: List[Dict[str, Any]] = [{"text": user_prompt}]
    for img in image_attachments or []:
        b64 = img.get("base64")
        mime = img.get("mime_type") or "image/jpeg"
        if b64:
            parts.append({"inline_data": {"mime_type": mime, "data": b64}})
    contents.append({"role": "user", "parts": parts})
    return contents


def _openai_messages(
    system_prompt: str,
    user_prompt: str,
    history: List[Dict[str, str]],
    image_attachments: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    msgs: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for turn in history[-14:]:
        role = turn.get("role")
        if role not in ("user", "assistant"):
            continue
        text = str(turn.get("content") or "").strip()
        if text:
            msgs.append({"role": role, "content": text})

    if image_attachments:
        content_parts: List[Dict[str, Any]] = [{"type": "text", "text": user_prompt}]
        for img in image_attachments:
            b64 = img.get("base64")
            mime = img.get("mime_type") or "image/jpeg"
            if b64:
                content_parts.append(
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}
                )
        msgs.append({"role": "user", "content": content_parts})
    else:
        msgs.append({"role": "user", "content": user_prompt})
    return msgs


async def _stream_gemini(
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    history: List[Dict[str, str]],
    image_attachments: Optional[List[Dict[str, Any]]],
    temperature: float,
) -> AsyncIterator[str]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent"
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": _gemini_contents(user_prompt, history, image_attachments),
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": 2048,
        },
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=10.0)) as client:
            async with client.stream(
                "POST",
                url,
                params={"alt": "sse"},
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json=payload,
            ) as response:
                if response.status_code != 200:
                    body = (await response.aread()).decode("utf-8", errors="replace")
                    raise _classify_http_status("gemini", response.status_code, body)

                async for line in response.aiter_lines():
                    stripped = line.strip()
                    if not stripped.startswith("data:"):
                        continue
                    data_str = stripped[5:].strip()
                    if not data_str or data_str == "[DONE]":
                        continue
                    try:
                        chunk = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    candidates = chunk.get("candidates") or []
                    if not candidates:
                        continue
                    parts = (candidates[0].get("content") or {}).get("parts") or []
                    text_chunk = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text"))
                    if text_chunk:
                        yield text_chunk
    except AIProviderError:
        raise
    except httpx.TimeoutException as exc:
        raise AIProviderError("Gemini API timed out before completing the response.", code="TIMEOUT", status_code=504, provider="gemini") from exc
    except httpx.HTTPError as exc:
        raise AIProviderError(f"Could not connect to Gemini API ({type(exc).__name__}).", code="NETWORK_ERROR", status_code=502, provider="gemini") from exc


async def _stream_openai_compatible(
    provider: str,
    url: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    history: List[Dict[str, str]],
    image_attachments: Optional[List[Dict[str, Any]]],
    temperature: float,
) -> AsyncIterator[str]:
    payload = {
        "model": model,
        "messages": _openai_messages(system_prompt, user_prompt, history, image_attachments if provider == "openai" else None),
        "stream": True,
        "temperature": temperature,
        "max_tokens": 1600,
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=10.0)) as client:
            async with client.stream(
                "POST",
                url,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=payload,
            ) as response:
                if response.status_code != 200:
                    body = (await response.aread()).decode("utf-8", errors="replace")
                    raise _classify_http_status(provider, response.status_code, body)

                async for line in response.aiter_lines():
                    stripped = line.strip()
                    if not stripped.startswith("data:"):
                        continue
                    data_str = stripped[5:].strip()
                    if not data_str or data_str == "[DONE]":
                        continue
                    try:
                        chunk = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    content_piece = delta.get("content")
                    if content_piece:
                        yield str(content_piece)
    except AIProviderError:
        raise
    except httpx.TimeoutException as exc:
        raise AIProviderError(f"{provider.title()} API timed out.", code="TIMEOUT", status_code=504, provider=provider) from exc
    except httpx.HTTPError as exc:
        raise AIProviderError(f"Could not connect to {provider.title()} API ({type(exc).__name__}).", code="NETWORK_ERROR", status_code=502, provider=provider) from exc


async def stream_ai_completion(
    system_prompt: str,
    user_prompt: str,
    history: List[Dict[str, str]],
    requested_model: Optional[str] = None,
    image_attachments: Optional[List[Dict[str, Any]]] = None,
    temperature: float = 0.35,
) -> AsyncIterator[Dict[str, str]]:
    """
    Stream chunks `{delta, provider, model, model_id}` from the selected/best configured provider,
    falling back seamlessly to alternative configured providers if the primary fails before emitting tokens.
    """
    keys = _get_runtime_keys()
    needs_vision = bool(image_attachments)
    chain = _resolve_provider_chain(requested_model, needs_vision=needs_vision)

    last_error: Optional[AIProviderError] = None
    failed_auth_providers = set()
    for idx, (provider, model_name) in enumerate(chain):
        if provider in failed_auth_providers:
            continue
        logger.info("AI completion attempt %d/%d | provider=%s model=%s", idx + 1, len(chain), provider, model_name)
        emitted_any = False
        try:
            if provider == "gemini":
                gen = _stream_gemini(
                    keys["gemini_key"], model_name, system_prompt, user_prompt, history, image_attachments, temperature
                )
            elif provider == "openai":
                gen = _stream_openai_compatible(
                    "openai",
                    "https://api.openai.com/v1/chat/completions",
                    keys["openai_key"],
                    model_name,
                    system_prompt,
                    user_prompt,
                    history,
                    image_attachments,
                    temperature,
                )
            else:
                gen = _stream_openai_compatible(
                    "huggingface",
                    "https://router.huggingface.co/v1/chat/completions",
                    keys["hf_token"],
                    model_name,
                    system_prompt,
                    user_prompt,
                    history,
                    None,
                    temperature,
                )

            async for delta in gen:
                emitted_any = True
                yield {
                    "delta": delta,
                    "provider": provider,
                    "model": model_name,
                    "model_id": f"{provider}:{model_name}",
                }

            if emitted_any:
                return
            last_error = AIProviderError(
                f"{provider.title()} returned an empty response.",
                code="EMPTY_RESPONSE",
                status_code=502,
                provider=provider,
            )
            logger.warning("AI provider returned empty output | provider=%s model=%s", provider, model_name)
        except AIProviderError as exc:
            last_error = exc
            logger.warning(
                "AI provider attempt failed | provider=%s model=%s code=%s status=%d",
                provider,
                model_name,
                exc.code,
                exc.status_code,
            )
            if emitted_any:
                # Stream already started to client; do not splice two different providers mid-answer
                raise exc
            if exc.code == "AUTH_ERROR":
                failed_auth_providers.add(provider)
            continue

    if last_error:
        raise last_error
    raise AIProviderError("No AI provider produced a response.", code="PROVIDER_ERROR", status_code=502)


async def generate_ai_completion(
    system_prompt: str,
    user_prompt: str,
    history: List[Dict[str, str]],
    requested_model: Optional[str] = None,
    image_attachments: Optional[List[Dict[str, Any]]] = None,
    temperature: float = 0.35,
) -> Dict[str, str]:
    """Non-streaming completion built on the unified streaming provider pipeline."""
    chunks: List[str] = []
    meta = {"provider": "", "model": "", "model_id": ""}
    async for event in stream_ai_completion(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        history=history,
        requested_model=requested_model,
        image_attachments=image_attachments,
        temperature=temperature,
    ):
        chunks.append(event["delta"])
        meta["provider"] = event["provider"]
        meta["model"] = event["model"]
        meta["model_id"] = event["model_id"]

    full_text = "".join(chunks).strip()
    if not full_text:
        raise HTTPException(status_code=502, detail="AI provider returned an empty response.")
    return {
        "content": full_text,
        "source": meta["provider"],
        "model": meta["model"],
        "model_id": meta["model_id"],
    }


async def generate_vision_json(
    prompt: str,
    image_bytes: bytes,
    mime_type: str = "image/jpeg",
) -> Optional[Dict[str, Any]]:
    """
    Structured JSON vision helper for independent Disease Detection (Gemini Vision -> OpenAI Vision).
    Returns None cleanly if no vision-capable API key is configured.
    """
    import base64

    keys = _get_runtime_keys()
    b64 = base64.b64encode(image_bytes).decode("ascii")

    if keys["gemini_key"]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{keys['gemini_model']}:generateContent"
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": mime_type, "data": b64}},
                    ],
                }
            ],
            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
        }
        try:
            async with httpx.AsyncClient(timeout=35.0) as client:
                res = await client.post(url, headers={"x-goog-api-key": keys["gemini_key"]}, json=payload)
            if res.status_code == 200:
                parts = (res.json().get("candidates") or [{}])[0].get("content", {}).get("parts", [])
                raw_txt = "".join(p.get("text", "") for p in parts if p.get("text")).strip()
                parsed = json.loads(raw_txt)
                if isinstance(parsed, dict):
                    parsed["model"] = f"Gemini Vision · {keys['gemini_model']}"
                    return parsed
        except Exception as exc:
            logger.warning("Gemini vision JSON call failed: %s", type(exc).__name__)

    if keys["openai_key"]:
        payload = {
            "model": keys["openai_model"],
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
                    ],
                }
            ],
            "temperature": 0.1,
        }
        try:
            async with httpx.AsyncClient(timeout=35.0) as client:
                res = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {keys['openai_key']}"},
                    json=payload,
                )
            if res.status_code == 200:
                raw_txt = res.json()["choices"][0]["message"]["content"]
                parsed = json.loads(raw_txt)
                if isinstance(parsed, dict):
                    parsed["model"] = f"OpenAI Vision · {keys['openai_model']}"
                    return parsed
        except Exception as exc:
            logger.warning("OpenAI vision JSON call failed: %s", type(exc).__name__)

    return None
