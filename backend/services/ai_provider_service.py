"""
AgroTech AI — Multi-Provider AI Orchestration & Streaming Service

Supports:
1. Local / Dedicated Ollama (`OLLAMA_ENABLED=true`, `OLLAMA_BASE_URL=http://127.0.0.1:11434`):
   - `llama3.2:3b`: Normal farming questions (fast general assistant)
   - `llama3.1:8b`: Detailed reasoning & planning
   - `llava:7b`: Crop image understanding
   - `agrotech-farmer`: Future fine-tuned custom AgroTech Indian agriculture model slot
2. Cloud AI Providers (preserved cleanly for production & ₹0 free-tier fallback):
   - Cloudflare Workers AI (`CLOUDFLARE_ACCOUNT_ID` + `CLOUDFLARE_API_TOKEN`, default text chat `@cf/google/gemma-4-26b-a4b-it`)
   - Google Gemini API (`GEMINI_API_KEY`, crop image vision + Marathi/Hindi/English fallback)
   - OpenAI API (`OPENAI_API_KEY`)
   - Hugging Face Inference Router (`HF_TOKEN`)

Strict guarantees:
- Never auto-downloads models (`ollama pull` is never invoked).
- Never exposes Ollama internal URLs, API keys, or secrets in responses or logs.
- Never fabricates fake AI answers or pretends static fallback text was AI-generated.
- Enforces clean timeouts, offline/missing-model detection, rate-limit handling, and structured errors.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException

from config import (
    CLOUDFLARE_ACCOUNT_ID,
    CLOUDFLARE_API_TOKEN,
    CLOUDFLARE_MODEL,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    HF_MODEL,
    HF_TOKEN,
    OLLAMA_ALLOWED_MODELS,
    OLLAMA_API_KEY,
    OLLAMA_BASE_URL,
    OLLAMA_CUSTOM_MODEL,
    OLLAMA_ENABLED,
    OLLAMA_EXPLICIT_CUSTOM_MODEL,
    OLLAMA_EXPLICIT_MODEL,
    OLLAMA_EXPLICIT_REASONING_MODEL,
    OLLAMA_EXPLICIT_VISION_MODEL,
    OLLAMA_MODEL,
    OLLAMA_REASONING_MODEL,
    OLLAMA_VISION_MODEL,
    OPENAI_API_KEY,
    OPENAI_MODEL,
    sync_backend_env,
)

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
        "id": "cloudflare:@cf/google/gemma-4-26b-a4b-it",
        "provider": "cloudflare",
        "model": "@cf/google/gemma-4-26b-a4b-it",
        "label": "Gemma 4 26B (Cloudflare)",
        "description": "Free-tier multilingual agricultural chat via Cloudflare Workers AI (English, Hindi & Marathi).",
        "supports_vision": False,
        "supports_streaming": True,
    },
    {
        "id": "gemini:gemini-3.5-flash-lite",
        "provider": "gemini",
        "model": "gemini-3.5-flash-lite",
        "label": "Gemini 3.5 Flash-Lite",
        "description": "Fast free-tier multimodal model for crop image vision & Marathi/Hindi/English fallback.",
        "supports_vision": True,
        "supports_streaming": True,
    },
    {
        "id": "gemini:gemini-3.8-flash",
        "provider": "gemini",
        "model": "gemini-3.8-flash",
        "label": "Gemini 3.8 Flash",
        "description": "High-intelligence multimodal Gemini model for visual leaf analysis & complex farming Q&A.",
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


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _validate_cloudflare_account_id(account_id: str) -> bool:
    """Validate Cloudflare Account ID format without logging or exposing the identifier."""
    cleaned = (account_id or "").strip()
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{8,64}", cleaned))


def _get_runtime_keys() -> Dict[str, Any]:
    sync_backend_env()
    cf_account_id = _clean_env("CLOUDFLARE_ACCOUNT_ID", CLOUDFLARE_ACCOUNT_ID)
    cf_api_token = _clean_env("CLOUDFLARE_API_TOKEN", CLOUDFLARE_API_TOKEN)
    cf_model = _clean_env("CLOUDFLARE_MODEL", CLOUDFLARE_MODEL) or "@cf/google/gemma-4-26b-a4b-it"
    gemini_key = _clean_env("GEMINI_API_KEY", GEMINI_API_KEY)
    openai_key = _clean_env("OPENAI_API_KEY", OPENAI_API_KEY)
    hf_token = _clean_env("HF_TOKEN", HF_TOKEN)
    gemini_model = _clean_env("GEMINI_MODEL", GEMINI_MODEL) or "gemini-3.5-flash-lite"
    openai_model = _clean_env("OPENAI_MODEL", OPENAI_MODEL) or "gpt-4o-mini"
    hf_model = _clean_env("HF_MODEL", HF_MODEL) or "Qwen/Qwen2.5-7B-Instruct"

    ollama_enabled = _env_bool("OLLAMA_ENABLED", OLLAMA_ENABLED)
    ollama_base_url = (_clean_env("OLLAMA_BASE_URL", OLLAMA_BASE_URL) or "http://127.0.0.1:11434").rstrip("/")
    ollama_api_key = _clean_env("OLLAMA_API_KEY", OLLAMA_API_KEY)
    explicit_ollama_model = _clean_env("OLLAMA_MODEL", "")
    explicit_ollama_reasoning = _clean_env("OLLAMA_REASONING_MODEL", "")
    explicit_ollama_vision = _clean_env("OLLAMA_VISION_MODEL", "")
    explicit_ollama_custom = _clean_env("OLLAMA_CUSTOM_MODEL", "")

    ollama_model = explicit_ollama_model or "llama3.2:3b"
    ollama_reasoning = explicit_ollama_reasoning or "llama3.1:8b"
    ollama_vision = explicit_ollama_vision or "llava:7b"
    ollama_custom = explicit_ollama_custom or "agrotech-farmer"
    raw_allowed = _clean_env("OLLAMA_ALLOWED_MODELS", "")
    ollama_allowed = [m.strip() for m in raw_allowed.split(",") if m.strip()]

    return {
        "cloudflare_account_id": cf_account_id,
        "cloudflare_api_token": cf_api_token,
        "cloudflare_model": cf_model,
        "gemini_key": gemini_key,
        "openai_key": openai_key,
        "hf_token": hf_token,
        "gemini_model": gemini_model,
        "openai_model": openai_model,
        "hf_model": hf_model,
        "ollama_enabled": ollama_enabled,
        "ollama_base_url": ollama_base_url,
        "ollama_api_key": ollama_api_key,
        "ollama_model": ollama_model,
        "ollama_reasoning_model": ollama_reasoning,
        "ollama_vision_model": ollama_vision,
        "ollama_custom_model": ollama_custom,
        "explicit_ollama_model": explicit_ollama_model,
        "explicit_ollama_reasoning_model": explicit_ollama_reasoning,
        "explicit_ollama_vision_model": explicit_ollama_vision,
        "explicit_ollama_custom_model": explicit_ollama_custom,
        "ollama_allowed_models": ollama_allowed,
    }


_LOCAL_OLLAMA_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _validate_ollama_base_url(base_url: str) -> Tuple[bool, str, bool]:
    """
    Validate configured OLLAMA_BASE_URL safely.
    Returns `(is_valid, error_message, is_local_loopback)`.
    Rejects non-HTTP(S) schemes, embedded credentials, query/fragment components,
    and plain HTTP on non-loopback (remote/public) hosts.
    """
    cleaned = (base_url or "").strip().rstrip("/")
    if not cleaned:
        return False, "OLLAMA_BASE_URL is empty.", False
    try:
        parsed = urlparse(cleaned)
    except Exception:
        return False, "OLLAMA_BASE_URL could not be parsed.", False

    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if scheme not in ("http", "https") or not host:
        return False, "Invalid OLLAMA_BASE_URL: must start with https:// (or http:// for localhost).", False
    if parsed.username or parsed.password:
        return False, "Unsafe OLLAMA_BASE_URL: embedded credentials are not allowed; use OLLAMA_API_KEY instead.", False
    if parsed.query or parsed.fragment:
        return False, "Invalid OLLAMA_BASE_URL: query strings and fragments are not allowed.", False

    is_local = host in _LOCAL_OLLAMA_HOSTS
    if scheme == "http" and not is_local:
        return (
            False,
            "Unsafe OLLAMA_BASE_URL: remote Ollama endpoints must use HTTPS (plain HTTP is allowed only for local loopback hosts).",
            False,
        )
    return True, "", is_local


def _build_ollama_headers(api_key: str = "", content_type_json: bool = False) -> Dict[str, str]:
    """Build outbound Ollama HTTP headers without sending Authorization when OLLAMA_API_KEY is empty."""
    headers: Dict[str, str] = {}
    if content_type_json:
        headers["Content-Type"] = "application/json"
    token = (api_key or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _match_ollama_tag(target: str, installed_models: List[str], allow_family_prefix: bool = True) -> Optional[str]:
    if not target:
        return None
    low_map = {m.lower(): m for m in installed_models}
    t_low = target.strip().lower()
    if t_low in low_map:
        return low_map[t_low]
    if ":" not in t_low:
        if f"{t_low}:latest" in low_map:
            return low_map[f"{t_low}:latest"]
        if allow_family_prefix:
            for m_low, orig in low_map.items():
                if m_low == t_low or m_low.startswith(f"{t_low}:"):
                    return orig
    return None


def _probe_ollama(keys: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    rt = keys or _get_runtime_keys()
    base_state = {
        "enabled": rt["ollama_enabled"],
        "reachable": False,
        "installed_models": [],
        "default_model": rt["ollama_model"],
        "reasoning_model": rt["ollama_reasoning_model"],
        "vision_model": rt["ollama_vision_model"],
        "custom_model": rt["ollama_custom_model"],
        "auth_failed": False,
        "url_invalid": False,
        "error": None,
    }
    if not rt["ollama_enabled"]:
        return base_state

    base = rt["ollama_base_url"]
    url_ok, url_err, is_local = _validate_ollama_base_url(base)
    if not url_ok:
        logger.warning("Rejected unsafe or invalid OLLAMA_BASE_URL configuration.")
        return {**base_state, "url_invalid": True, "error": url_err}

    timeout = httpx.Timeout(2.5, connect=1.5) if is_local else httpx.Timeout(5.0, connect=3.0)
    headers = _build_ollama_headers(rt.get("ollama_api_key", ""))
    try:
        with httpx.Client(timeout=timeout) as client:
            res = client.get(f"{base}/api/tags", headers=headers)
        if res.status_code in (401, 403):
            logger.warning("Ollama health check rejected credentials: HTTP %d", res.status_code)
            return {
                **base_state,
                "auth_failed": True,
                "error": "Ollama server authentication failed. Check server OLLAMA_API_KEY configuration.",
            }
        if res.status_code != 200:
            return {
                **base_state,
                "error": f"Ollama health check returned HTTP {res.status_code}.",
            }
        data = res.json()
        raw_models = data.get("models") or []
        installed = [
            str(m.get("name") or m.get("model") or "").strip()
            for m in raw_models
            if isinstance(m, dict) and (m.get("name") or m.get("model"))
        ]
        return {**base_state, "reachable": True, "installed_models": installed}
    except Exception as exc:
        logger.warning("Ollama unreachable during health check: %s", type(exc).__name__)
        return {
            **base_state,
            "error": "Ollama service is offline or unreachable. Start Ollama or verify your Ollama host URL.",
        }


def _format_local_ollama_role_meta(model_name: str, role: str) -> Tuple[str, str, bool, bool]:
    """Return `(label, description, supports_vision, recommended)` matching actual model ID."""
    low = (model_name or "").lower()
    is_vis = "llava" in low or "vision" in low or "-vl" in low
    if role == "custom":
        return (
            f"AgroTech Farmer ({model_name})",
            "Future custom-trained AgroTech Indian agriculture model.",
            False,
            False,
        )
    if "llama3.1" in low:
        return (
            f"Llama 3.1 8B ({model_name})",
            "Primary AI chat & detailed agronomic reasoning." if role == "primary" else "Detailed agronomic reasoning, planning & comparisons.",
            is_vis,
            role == "primary",
        )
    if "llama3.2" in low:
        return (
            f"Llama 3.2 3B ({model_name})",
            "Lightweight fast farming assistant." if role != "primary" else "Fast Ollama model for normal farming questions.",
            is_vis,
            role == "primary",
        )
    if "llava" in low or role == "vision":
        return (
            f"LLaVA 7B ({model_name})" if "llava" in low else f"Ollama Vision ({model_name})",
            "Crop leaf & farm image visual understanding (Ollama).",
            True,
            False,
        )
    return (
        f"Ollama ({model_name})",
        "Configured local Ollama farming model.",
        is_vis,
        role == "primary",
    )


def check_ollama_version(keys: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Verify Ollama daemon availability via `/api/version` for explicit local health diagnostics."""
    rt = keys or _get_runtime_keys()
    if not rt["ollama_enabled"]:
        return {"enabled": False, "reachable": False, "version": None}
    base = rt["ollama_base_url"]
    url_ok, url_err, is_local = _validate_ollama_base_url(base)
    if not url_ok:
        return {"enabled": True, "reachable": False, "version": None, "error": url_err}
    timeout = httpx.Timeout(2.5, connect=1.5) if is_local else httpx.Timeout(5.0, connect=3.0)
    headers = _build_ollama_headers(rt.get("ollama_api_key", ""))
    try:
        with httpx.Client(timeout=timeout) as client:
            res = client.get(f"{base}/api/version", headers=headers)
        if res.status_code == 200:
            data = res.json() if hasattr(res, "json") else {}
            return {"enabled": True, "reachable": True, "version": data.get("version")}
        return {"enabled": True, "reachable": False, "version": None, "error": f"HTTP {res.status_code}"}
    except Exception as exc:
        return {"enabled": True, "reachable": False, "version": None, "error": type(exc).__name__}


def _ollama_mode(keys: Dict[str, Any]) -> Tuple[str, bool, str, bool]:
    """Return `(mode, url_ok, url_err, is_local)` without making any network requests."""
    if not keys["ollama_enabled"]:
        return "disabled", False, "", False
    url_ok, url_err, is_local = _validate_ollama_base_url(keys["ollama_base_url"])
    if not url_ok:
        return "invalid_config", False, url_err, False
    return ("local" if is_local else "remote_serverless"), True, "", is_local


def _remote_ollama_allowlist(keys: Dict[str, Any]) -> List[str]:
    """
    Explicit safe allowlist of Ollama models configured for a remote serverless worker.
    Policy:
    - Never injects fallback defaults when OLLAMA_MODEL / OLLAMA_REASONING_MODEL /
      OLLAMA_VISION_MODEL are absent or blank.
    - Includes only non-empty explicit role settings and OLLAMA_ALLOWED_MODELS entries.
    - Keeps the reserved custom model (`agrotech-farmer` / OLLAMA_CUSTOM_MODEL) excluded
      unless explicitly listed in OLLAMA_ALLOWED_MODELS.
    """
    custom_name = keys.get("ollama_custom_model", "agrotech-farmer").strip().lower()
    explicit_allowed = [c.strip() for c in keys.get("ollama_allowed_models", []) if c and c.strip()]
    ordered: List[str] = []

    for candidate in (
        keys.get("explicit_ollama_model", ""),
        keys.get("explicit_ollama_reasoning_model", ""),
        keys.get("explicit_ollama_vision_model", ""),
    ):
        c = (candidate or "").strip()
        if not c:
            continue
        # Reserved custom model stays excluded unless explicitly listed in OLLAMA_ALLOWED_MODELS
        if c.lower() in {custom_name, "agrotech-farmer"}:
            continue
        if c not in ordered:
            ordered.append(c)

    for c in explicit_allowed:
        if c not in ordered:
            ordered.append(c)
    return ordered


def get_ollama_health() -> Dict[str, Any]:
    """
    Return non-waking Ollama readiness metadata for GET /api/health.
    Strictly never makes outbound HTTP requests so Render health checks cannot wake a serverless GPU.
    """
    keys = _get_runtime_keys()
    mode, url_ok, url_err, _ = _ollama_mode(keys)
    is_remote = mode == "remote_serverless"
    allowlist = (
        _remote_ollama_allowlist(keys)
        if is_remote
        else [keys["ollama_model"], keys["ollama_reasoning_model"], keys["ollama_vision_model"]]
        if mode == "local"
        else []
    )
    custom_allowed = keys["ollama_custom_model"] in allowlist

    if mode == "disabled":
        status_text = "disabled"
    elif mode == "invalid_config":
        status_text = "invalid_config"
    elif is_remote and not allowlist:
        status_text = "not_configured"
    else:
        status_text = "ready_on_demand"

    configured_flag = bool(keys["ollama_enabled"] and url_ok and (not is_remote or bool(allowlist)))
    if is_remote:
        default_model_val: Optional[str] = keys["explicit_ollama_model"] or None
        reasoning_model_val: Optional[str] = keys["explicit_ollama_reasoning_model"] or None
        vision_model_val: Optional[str] = keys["explicit_ollama_vision_model"] or None
    else:
        default_model_val = keys["ollama_model"] if mode == "local" else None
        reasoning_model_val = keys["ollama_reasoning_model"] if mode == "local" else None
        vision_model_val = keys["ollama_vision_model"] if mode == "local" else None

    return {
        "enabled": keys["ollama_enabled"],
        "configured": configured_flag,
        "mode": mode,
        "status": status_text,
        "probed": False,
        "reachable": False,
        "available_models": [],
        "configured_models": allowlist,
        "roles": {
            "default_farming": {
                "model": default_model_val,
                "configured": bool(url_ok and default_model_val and default_model_val in allowlist),
                "installed": False,
            },
            "detailed_reasoning": {
                "model": reasoning_model_val,
                "configured": bool(url_ok and reasoning_model_val and reasoning_model_val in allowlist),
                "installed": False,
            },
            "crop_image_vision": {
                "model": vision_model_val,
                "configured": bool(url_ok and vision_model_val and vision_model_val in allowlist),
                "installed": False,
            },
            "custom_finetuned": {
                "model": keys["ollama_custom_model"],
                "configured": bool(url_ok and custom_allowed),
                "installed": False,
            },
        },
        **({"error": url_err} if mode == "invalid_config" and url_err else {}),
    }


def is_cloudflare_configured() -> bool:
    """Return True when Cloudflare Workers AI credentials pass non-empty syntax validation."""
    keys = _get_runtime_keys()
    return bool(keys["cloudflare_api_token"] and _validate_cloudflare_account_id(keys["cloudflare_account_id"]))


DEFAULT_GEMINI_MODELS: Tuple[str, ...] = ("gemini-3.5-flash-lite", "gemini-3.8-flash")


def _ollama_vision_candidate(keys: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """Return an available/allowlisted Ollama vision model tag without waking remote workers."""
    rt = keys if keys is not None else _get_runtime_keys()
    mode, url_ok, _, _ = _ollama_mode(rt)
    if not rt["ollama_enabled"] or not url_ok:
        return None
    if mode == "remote_serverless":
        for candidate in _remote_ollama_allowlist(rt):
            if _ollama_model_is_vision(candidate, rt):
                return candidate
        return None
    if mode == "local":
        probe = _probe_ollama(rt)
        if not probe.get("reachable"):
            return None
        installed = probe.get("installed_models") or []
        vis_tag = _match_ollama_tag(rt["ollama_vision_model"], installed, allow_family_prefix=False)
        if vis_tag:
            return vis_tag
        for inst in installed:
            if _ollama_model_is_vision(inst, rt):
                return inst
    return None


def is_vision_provider_configured() -> bool:
    """Return True when at least one backend image-capable diagnosis provider is configured."""
    keys = _get_runtime_keys()
    if keys["gemini_key"] or keys["openai_key"] or keys["hf_token"]:
        return True
    return _ollama_vision_candidate(keys) is not None


def is_gemini_configured() -> bool:
    """Return True when GEMINI_API_KEY is configured on the backend."""
    return bool(_get_runtime_keys()["gemini_key"])


def get_gemini_candidate_models(keys: Optional[Dict[str, Any]] = None) -> List[str]:
    """Return deduplicated active Gemini candidate models starting with configured GEMINI_MODEL."""
    runtime_keys = keys if keys is not None else _get_runtime_keys()
    candidates: List[str] = []
    for candidate in (runtime_keys.get("gemini_model"), *DEFAULT_GEMINI_MODELS):
        cleaned = str(candidate or "").strip()
        if cleaned and cleaned not in candidates:
            candidates.append(cleaned)
    return candidates


GEMINI_CONNECT_TIMEOUT = 10.0
GEMINI_READ_TIMEOUT = 60.0
GEMINI_WRITE_TIMEOUT = 15.0
GEMINI_POOL_TIMEOUT = 5.0
GEMINI_PRE_TOKEN_RETRY_DELAY = 0.6

CLOUD_CONNECT_TIMEOUT = 10.0
CLOUD_READ_TIMEOUT = 50.0
CLOUD_WRITE_TIMEOUT = 15.0
CLOUD_POOL_TIMEOUT = 5.0
CLOUD_CHAT_TOTAL_BUDGET = 90.0


def _extract_gemini_text_parts(parts: Any) -> Tuple[str, bool]:
    """Collect non-thinking text parts from a Gemini candidate payload."""
    if not isinstance(parts, list):
        return "", False
    chunks: List[str] = []
    saw_thoughts = False
    for part in parts:
        if not isinstance(part, dict):
            continue
        if part.get("thought"):
            saw_thoughts = True
            continue
        text = part.get("text")
        if isinstance(text, str) and text:
            chunks.append(text)
    return "".join(chunks).strip(), saw_thoughts


def _extract_gemini_stream_delta(parts: Any) -> str:
    """Collect visible text deltas from a Gemini SSE chunk without stripping inter-token whitespace."""
    if not isinstance(parts, list):
        return ""
    return "".join(
        str(part.get("text") or "")
        for part in parts
        if isinstance(part, dict) and not part.get("thought") and part.get("text")
    )


def extract_json_object(raw_text: Any) -> Optional[Dict[str, Any]]:
    """Safely extract the first JSON object from plain or Markdown-fenced model output."""
    if not isinstance(raw_text, str):
        return None
    cleaned = raw_text.strip()
    if not cleaned:
        return None

    candidates: List[str] = []
    fenced_blocks = re.findall(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, flags=re.IGNORECASE)
    for block in fenced_blocks:
        stripped = block.strip()
        if stripped:
            candidates.append(stripped)
    candidates.append(cleaned)

    decoder = json.JSONDecoder()
    for text in candidates:
        try:
            direct = json.loads(text)
            if isinstance(direct, dict):
                return direct
        except Exception:
            pass

        idx = 0
        while idx < len(text):
            brace_pos = text.find("{", idx)
            if brace_pos == -1:
                break
            try:
                obj, _ = decoder.raw_decode(text, brace_pos)
                if isinstance(obj, dict):
                    return obj
            except json.JSONDecodeError:
                pass
            idx = brace_pos + 1
    return None


def _validate_vision_json(parsed: Optional[Dict[str, Any]]) -> Tuple[bool, str]:
    """Verify required structured diagnosis fields and types from a vision JSON payload."""
    if not isinstance(parsed, dict):
        return False, "not_a_json_object"
    is_plant = parsed.get("is_plant")
    if not isinstance(is_plant, bool):
        return False, "missing_or_invalid_is_plant"
    if is_plant:
        disease = parsed.get("disease")
        if not isinstance(disease, str) or not disease.strip():
            return False, "missing_or_invalid_disease"
        if "confidence" in parsed and parsed["confidence"] is not None:
            conf = parsed["confidence"]
            if isinstance(conf, bool):
                return False, "invalid_confidence_type"
            try:
                conf_val = float(conf)
            except (TypeError, ValueError):
                return False, "invalid_confidence_value"
            if conf_val < 0 or conf_val > 100:
                return False, "confidence_out_of_range"
    for list_field in ("visual_signs", "alternative_diseases"):
        if list_field in parsed and parsed[list_field] is not None and not isinstance(parsed[list_field], list):
            return False, f"invalid_{list_field}"
    if "explanation" in parsed and parsed["explanation"] is not None and not isinstance(parsed["explanation"], str):
        return False, "invalid_explanation"
    return True, ""


def _gemini_generation_config(
    model: str,
    *,
    temperature: Optional[float] = None,
    max_output_tokens: Optional[int] = None,
    response_mime_type: Optional[str] = None,
    thinking_level: Optional[str] = None,
) -> Dict[str, Any]:
    """Build Gemini generationConfig while omitting unsupported sampling flags on Flash-Lite models."""
    cfg: Dict[str, Any] = {}
    is_flash_lite = "flash-lite" in (model or "").lower()
    if temperature is not None and not is_flash_lite:
        cfg["temperature"] = temperature
    if max_output_tokens is not None:
        cfg["maxOutputTokens"] = max_output_tokens
    if response_mime_type:
        cfg["responseMimeType"] = response_mime_type
    if thinking_level:
        cfg["thinkingConfig"] = {"thinkingLevel": thinking_level}
    return cfg


def _provider_configured(provider: str, keys: Dict[str, Any], ollama_probe: Optional[Dict[str, Any]] = None) -> bool:
    if provider == "ollama":
        mode, url_ok, _, _ = _ollama_mode(keys)
        if mode == "remote_serverless":
            return bool(url_ok and _remote_ollama_allowlist(keys))
        if mode != "local":
            return False
        probe = ollama_probe if ollama_probe is not None else _probe_ollama(keys)
        return bool(probe["enabled"] and probe["reachable"] and probe["installed_models"])
    if provider == "cloudflare":
        return bool(keys["cloudflare_api_token"] and _validate_cloudflare_account_id(keys["cloudflare_account_id"]))
    if provider == "gemini":
        return bool(keys["gemini_key"])
    if provider == "openai":
        return bool(keys["openai_key"])
    if provider == "huggingface":
        return bool(keys["hf_token"])
    return False


def get_ai_engine_status() -> Dict[str, Any]:
    """
    Return configured AI provider & model catalog without waking sleeping remote GPU workers.
    - Local Ollama (`127.0.0.1`/`localhost`) is probed locally for live availability.
    - Remote serverless Ollama (`https://...`) reports its explicit safe allowlist as configured/on-demand
      without probing or falsely marking unverified models as `available` or `reachable`.
    """
    keys = _get_runtime_keys()
    mode, url_ok, url_err, _ = _ollama_mode(keys)

    if mode == "local":
        ollama_probe = _probe_ollama(keys)
    else:
        ollama_probe = {
            "enabled": keys["ollama_enabled"],
            "reachable": False,
            "installed_models": [],
            "default_model": keys["ollama_model"],
            "reasoning_model": keys["ollama_reasoning_model"],
            "vision_model": keys["ollama_vision_model"],
            "custom_model": keys["ollama_custom_model"],
            "auth_failed": False,
            "url_invalid": mode == "invalid_config",
            "error": url_err if mode == "invalid_config" else None,
        }

    installed_ollama = ollama_probe["installed_models"]
    remote_allowlist = _remote_ollama_allowlist(keys) if mode == "remote_serverless" else []

    default_cloudflare_id = f"cloudflare:{keys['cloudflare_model']}"
    default_gemini_id = f"gemini:{keys['gemini_model']}"
    default_openai_id = f"openai:{keys['openai_model']}"
    default_hf_id = f"huggingface:{keys['hf_model']}"

    seen_ids = set()
    models: List[Dict[str, Any]] = []

    if keys["ollama_enabled"]:
        if mode == "remote_serverless":
            # Remotely advertise ONLY explicitly allowlisted models (never inject blank/unset role defaults),
            # while keeping the reserved custom model disabled until explicitly listed in OLLAMA_ALLOWED_MODELS.
            remote_role_defs = [
                (
                    keys["ollama_custom_model"],
                    f"AgroTech Farmer ({keys['ollama_custom_model']})",
                    "Future custom-trained AgroTech Indian agriculture model.",
                    False,
                    False,
                ),
            ]
            if keys["explicit_ollama_model"] and keys["explicit_ollama_model"] in remote_allowlist:
                remote_role_defs.append(
                    (
                        keys["explicit_ollama_model"],
                        f"Llama 3.2 3B ({keys['explicit_ollama_model']})"
                        if "llama3.2" in keys["explicit_ollama_model"].lower()
                        else f"Ollama ({keys['explicit_ollama_model']})",
                        "Fast Ollama model for normal farming questions.",
                        _ollama_model_is_vision(keys["explicit_ollama_model"], keys),
                        True,
                    )
                )
            if keys["explicit_ollama_reasoning_model"] and keys["explicit_ollama_reasoning_model"] in remote_allowlist:
                remote_role_defs.append(
                    (
                        keys["explicit_ollama_reasoning_model"],
                        f"Llama 3.1 8B ({keys['explicit_ollama_reasoning_model']})"
                        if "llama3.1" in keys["explicit_ollama_reasoning_model"].lower()
                        else f"Ollama ({keys['explicit_ollama_reasoning_model']})",
                        "Detailed agronomic reasoning, planning & comparisons.",
                        _ollama_model_is_vision(keys["explicit_ollama_reasoning_model"], keys),
                        False,
                    )
                )
            if keys["explicit_ollama_vision_model"] and keys["explicit_ollama_vision_model"] in remote_allowlist:
                remote_role_defs.append(
                    (
                        keys["explicit_ollama_vision_model"],
                        f"LLaVA 7B ({keys['explicit_ollama_vision_model']})"
                        if "llava" in keys["explicit_ollama_vision_model"].lower()
                        else f"Ollama Vision ({keys['explicit_ollama_vision_model']})",
                        "Crop leaf & farm image visual Q&A (Ollama).",
                        True,
                        False,
                    )
                )

            for raw_name, label, desc, vision, is_rec in remote_role_defs:
                on_demand = raw_name in remote_allowlist
                mid = f"ollama:{raw_name}"
                if mid in seen_ids:
                    continue
                seen_ids.add(mid)
                models.append(
                    {
                        "id": mid,
                        "provider": "ollama",
                        "provider_label": "Ollama",
                        "model": raw_name,
                        "label": label,
                        "description": desc,
                        "supports_vision": vision,
                        "supports_streaming": True,
                        "configured": on_demand,
                        "available": False,
                        "reachable": False,
                        "on_demand": on_demand,
                        "recommended": (is_rec and on_demand) or (raw_name == keys["ollama_custom_model"] and on_demand),
                        "status_label": "On-demand" if on_demand else "Not configured",
                    }
                )

            for extra_name in remote_allowlist:
                mid = f"ollama:{extra_name}"
                if mid not in seen_ids:
                    seen_ids.add(mid)
                    is_vis = _ollama_model_is_vision(extra_name, keys)
                    models.append(
                        {
                            "id": mid,
                            "provider": "ollama",
                            "provider_label": "Ollama",
                            "model": extra_name,
                            "label": f"Ollama ({extra_name})",
                            "description": "Allowlisted serverless Ollama model (on-demand).",
                            "supports_vision": is_vis,
                            "supports_streaming": True,
                            "configured": True,
                            "available": False,
                            "reachable": False,
                            "on_demand": True,
                            "recommended": False,
                            "status_label": "On-demand",
                        }
                    )
        else:
            p_lbl, p_desc, p_vis, p_rec = _format_local_ollama_role_meta(keys["ollama_model"], "primary")
            s_lbl, s_desc, s_vis, s_rec = _format_local_ollama_role_meta(keys["ollama_reasoning_model"], "secondary")
            v_lbl, v_desc, v_vis, v_rec = _format_local_ollama_role_meta(keys["ollama_vision_model"], "vision")
            c_lbl, c_desc, c_vis, c_rec = _format_local_ollama_role_meta(keys["ollama_custom_model"], "custom")
            local_role_defs = [
                (keys["ollama_custom_model"], c_lbl, c_desc, c_vis, c_rec),
                (keys["ollama_model"], p_lbl, p_desc, p_vis, p_rec),
                (keys["ollama_reasoning_model"], s_lbl, s_desc, s_vis, s_rec),
                (keys["ollama_vision_model"], v_lbl, v_desc, v_vis, v_rec),
            ]
            for raw_name, label, desc, vision, is_rec in local_role_defs:
                if mode == "local":
                    matched_tag = _match_ollama_tag(raw_name, installed_ollama) if ollama_probe["reachable"] else None
                    effective_name = matched_tag or raw_name
                    is_avail = bool(ollama_probe["reachable"] and matched_tag)
                    is_reachable = is_avail
                    status_label = (
                        "Ready"
                        if is_avail
                        else "Ollama offline"
                        if not ollama_probe["reachable"]
                        else ("Not trained yet" if raw_name == keys["ollama_custom_model"] else "Not installed")
                    )
                else:
                    effective_name = raw_name
                    is_avail = False
                    is_reachable = False
                    status_label = "Unsafe URL"

                mid = f"ollama:{effective_name}"
                if mid in seen_ids:
                    continue
                seen_ids.add(mid)
                models.append(
                    {
                        "id": mid,
                        "provider": "ollama",
                        "provider_label": "Ollama",
                        "model": effective_name,
                        "label": label,
                        "description": desc,
                        "supports_vision": vision,
                        "supports_streaming": True,
                        "configured": bool(url_ok and (raw_name != keys["ollama_custom_model"] or is_avail)),
                        "available": is_avail,
                        "reachable": is_reachable,
                        "on_demand": False,
                        "recommended": is_rec or (raw_name == keys["ollama_custom_model"] and is_avail),
                        "status_label": status_label,
                    }
                )

            # Include any extra installed local Ollama models automatically (local mode only)
            for inst_name in installed_ollama:
                mid = f"ollama:{inst_name}"
                if mid not in seen_ids:
                    seen_ids.add(mid)
                    is_vis = _ollama_model_is_vision(inst_name, keys)
                    models.append(
                        {
                            "id": mid,
                            "provider": "ollama",
                            "provider_label": "Ollama",
                            "model": inst_name,
                            "label": f"Ollama ({inst_name})",
                            "description": "Locally installed Ollama model.",
                            "supports_vision": is_vis,
                            "supports_streaming": True,
                            "configured": True,
                            "available": True,
                            "reachable": True,
                            "on_demand": False,
                            "recommended": False,
                            "status_label": "Ready",
                        }
                    )

    for entry in MODEL_CATALOG:
        item = dict(entry)
        avail = _provider_configured(entry["provider"], keys, ollama_probe)
        item["provider_label"] = "Hugging Face" if entry["provider"] == "huggingface" else entry["provider"].title()
        item["configured"] = avail
        item["available"] = avail
        item["reachable"] = avail
        item["on_demand"] = False
        item["recommended"] = item["id"] in (default_cloudflare_id, default_gemini_id, default_openai_id, default_hf_id)
        item["status_label"] = "Ready" if avail else "Key missing"
        seen_ids.add(item["id"])
        models.append(item)

    custom_entries = [
        ("cloudflare", keys["cloudflare_model"], f"Cloudflare ({keys['cloudflare_model']})", False),
        ("gemini", keys["gemini_model"], f"Gemini ({keys['gemini_model']})", True),
        ("openai", keys["openai_model"], f"OpenAI ({keys['openai_model']})", True),
        ("huggingface", keys["hf_model"], f"HF ({keys['hf_model']})", False),
    ]
    for prov, mod_name, label, vision in custom_entries:
        cid = f"{prov}:{mod_name}"
        if cid not in seen_ids:
            avail = _provider_configured(prov, keys, ollama_probe)
            models.append(
                {
                    "id": cid,
                    "provider": prov,
                    "provider_label": "Hugging Face" if prov == "huggingface" else prov.title(),
                    "model": mod_name,
                    "label": label,
                    "description": f"Configured {prov.title()} model from server environment.",
                    "supports_vision": vision,
                    "supports_streaming": True,
                    "configured": avail,
                    "available": avail,
                    "reachable": avail,
                    "on_demand": False,
                    "recommended": True,
                    "status_label": "Ready" if avail else "Key missing",
                }
            )

    available_models = [m for m in models if m["available"]]
    selectable_models = [m for m in models if m["available"] or m.get("on_demand")]

    active_default: Optional[str] = None
    active_provider: Optional[str] = None
    if mode == "local" and ollama_probe["reachable"] and installed_ollama:
        preferred_tag = (
            _match_ollama_tag(keys["ollama_custom_model"], installed_ollama)
            or _match_ollama_tag(keys["ollama_model"], installed_ollama)
            or _match_ollama_tag(keys["ollama_reasoning_model"], installed_ollama)
            or installed_ollama[0]
        )
        if preferred_tag:
            active_default = f"ollama:{preferred_tag}"
            active_provider = "ollama"
    elif mode == "remote_serverless" and remote_allowlist:
        preferred_remote = (
            keys["ollama_custom_model"]
            if keys["ollama_custom_model"] in remote_allowlist
            else keys["explicit_ollama_model"]
            if keys["explicit_ollama_model"] in remote_allowlist
            else remote_allowlist[0]
        )
        active_default = f"ollama:{preferred_remote}"
        active_provider = "ollama"

    cf_configured = _provider_configured("cloudflare", keys, ollama_probe)
    if not active_default:
        active_default = (
            default_cloudflare_id
            if cf_configured
            else default_gemini_id
            if keys["gemini_key"]
            else default_openai_id
            if keys["openai_key"]
            else default_hf_id
            if keys["hf_token"]
            else None
        )
        active_provider = (
            "cloudflare"
            if cf_configured
            else "gemini"
            if keys["gemini_key"]
            else "openai"
            if keys["openai_key"]
            else "huggingface"
            if keys["hf_token"]
            else None
        )

    return {
        "configured": len(selectable_models) > 0,
        "active_primary_provider": active_provider,
        "active_default_model": active_default,
        "ollama_models": installed_ollama,
        "providers": {
            "ollama": {
                "enabled": keys["ollama_enabled"],
                "configured": bool(keys["ollama_enabled"] and url_ok and (mode != "remote_serverless" or bool(remote_allowlist))),
                "mode": mode,
                "status": (
                    "ready_on_demand"
                    if (mode == "remote_serverless" and remote_allowlist)
                    else "not_configured"
                    if mode == "remote_serverless"
                    else ("ready" if ollama_probe["reachable"] else mode)
                ),
                "probed": mode == "local",
                "reachable": ollama_probe["reachable"],
                "ready_on_demand": bool(mode == "remote_serverless" and remote_allowlist),
                "default_model": (keys["explicit_ollama_model"] or None) if mode == "remote_serverless" else keys["ollama_model"],
                "reasoning_model": (keys["explicit_ollama_reasoning_model"] or None) if mode == "remote_serverless" else keys["ollama_reasoning_model"],
                "vision_model": (keys["explicit_ollama_vision_model"] or None) if mode == "remote_serverless" else keys["ollama_vision_model"],
                "custom_model": keys["ollama_custom_model"],
                "configured_models": remote_allowlist if mode == "remote_serverless" else (
                    [keys["ollama_model"], keys["ollama_reasoning_model"], keys["ollama_vision_model"]] if mode == "local" else []
                ),
                "installed_models": installed_ollama,
                "roles": (
                    {
                        "default_farming": {
                            "model": keys["explicit_ollama_model"] or None,
                            "configured": bool(keys["explicit_ollama_model"] and keys["explicit_ollama_model"] in remote_allowlist),
                            "available": False,
                            "on_demand": bool(keys["explicit_ollama_model"] and keys["explicit_ollama_model"] in remote_allowlist),
                            "status": "on_demand" if (keys["explicit_ollama_model"] and keys["explicit_ollama_model"] in remote_allowlist) else "not_configured",
                        },
                        "detailed_reasoning": {
                            "model": keys["explicit_ollama_reasoning_model"] or None,
                            "configured": bool(keys["explicit_ollama_reasoning_model"] and keys["explicit_ollama_reasoning_model"] in remote_allowlist),
                            "available": False,
                            "on_demand": bool(keys["explicit_ollama_reasoning_model"] and keys["explicit_ollama_reasoning_model"] in remote_allowlist),
                            "status": "on_demand" if (keys["explicit_ollama_reasoning_model"] and keys["explicit_ollama_reasoning_model"] in remote_allowlist) else "not_configured",
                        },
                        "crop_image_vision": {
                            "model": keys["explicit_ollama_vision_model"] or None,
                            "configured": bool(keys["explicit_ollama_vision_model"] and keys["explicit_ollama_vision_model"] in remote_allowlist),
                            "available": False,
                            "on_demand": bool(keys["explicit_ollama_vision_model"] and keys["explicit_ollama_vision_model"] in remote_allowlist),
                            "status": "on_demand" if (keys["explicit_ollama_vision_model"] and keys["explicit_ollama_vision_model"] in remote_allowlist) else "not_configured",
                        },
                        "custom_finetuned": {
                            "model": keys["ollama_custom_model"],
                            "configured": keys["ollama_custom_model"] in remote_allowlist,
                            "available": False,
                            "on_demand": keys["ollama_custom_model"] in remote_allowlist,
                            "status": "on_demand" if keys["ollama_custom_model"] in remote_allowlist else "not_configured",
                        },
                    }
                    if mode == "remote_serverless"
                    else {}
                ),
                **({"error": ollama_probe["error"]} if ollama_probe["error"] else {}),
            },
            "cloudflare": {"configured": cf_configured, "default_model": keys["cloudflare_model"]},
            "gemini": {"configured": bool(keys["gemini_key"]), "default_model": keys["gemini_model"]},
            "openai": {"configured": bool(keys["openai_key"]), "default_model": keys["openai_model"]},
            "huggingface": {"configured": bool(keys["hf_token"]), "default_model": keys["hf_model"]},
        },
        "models": models,
        "available_models": available_models,
        "selectable_models": selectable_models,
    }


def _ollama_model_is_vision(model_name: str, keys: Dict[str, Any]) -> bool:
    low = model_name.lower()
    exp_vis = (keys.get("explicit_ollama_vision_model") or "").strip()
    if exp_vis and low == exp_vis.lower():
        return True
    return "llava" in low or "vision" in low or "-vl" in low


REMOTE_OLLAMA_CONNECT_TIMEOUT = 15.0
REMOTE_OLLAMA_READ_TIMEOUT = 75.0
REMOTE_OLLAMA_WRITE_TIMEOUT = 10.0
REMOTE_OLLAMA_POOL_TIMEOUT = 5.0
REMOTE_OLLAMA_RETRY_DELAY = 1.5
REMOTE_OLLAMA_PRE_STREAM_BUDGET = 90.0
REMOTE_OLLAMA_NON_STREAM_BUDGET = 90.0
REMOTE_OLLAMA_MIN_RETRY_REMAINING = 20.0


def resolve_disease_text_model(requested_model: Optional[str] = None) -> Optional[str]:
    """
    Determine model routing for POST /api/disease/diagnose-text without probing remote workers.
    - Explicit requested_model is preserved as-is (strictly enforced downstream, no Gemini fallback).
    - In remote_serverless mode, prefers an explicit allowlisted text Ollama model (agrotech-farmer,
      OLLAMA_MODEL, or OLLAMA_REASONING_MODEL) so text diagnosis uses serverless Ollama directly
      instead of silently falling back to Gemini, while never waking a vision-only worker.
    - In disabled or local mode, preserves existing automatic provider selection (`None`).
    """
    if requested_model and requested_model.strip():
        return requested_model.strip()

    keys = _get_runtime_keys()
    mode, url_ok, _, _ = _ollama_mode(keys)
    if mode != "remote_serverless" or not url_ok:
        return None

    remote_allowlist = _remote_ollama_allowlist(keys)
    if not remote_allowlist:
        return None

    text_candidates = [
        c for c in remote_allowlist if not _ollama_model_is_vision(c, keys)
    ]
    if not text_candidates:
        return None

    for preferred in (
        keys.get("ollama_custom_model", ""),
        keys.get("explicit_ollama_model", ""),
        keys.get("explicit_ollama_reasoning_model", ""),
    ):
        if preferred and preferred in text_candidates:
            return f"ollama:{preferred}"
    return f"ollama:{text_candidates[0]}"


def _resolve_provider_chain(requested_model: Optional[str], needs_vision: bool = False) -> List[Tuple[str, str]]:
    """Build ordered (provider, model_name) execution list with strict model allowlisting."""
    keys = _get_runtime_keys()
    mode, url_ok, url_err, _ = _ollama_mode(keys)

    if mode == "local":
        ollama_probe = _probe_ollama(keys)
    else:
        ollama_probe = {
            "enabled": keys["ollama_enabled"],
            "reachable": False,
            "installed_models": [],
            "auth_failed": False,
            "url_invalid": mode == "invalid_config",
            "error": url_err if mode == "invalid_config" else None,
        }

    installed_ollama = ollama_probe["installed_models"]
    remote_allowlist = _remote_ollama_allowlist(keys) if mode == "remote_serverless" else []

    configured_defaults: List[Tuple[str, str]] = []
    if mode == "local" and ollama_probe["reachable"] and installed_ollama:
        if needs_vision:
            vis_tag = _match_ollama_tag(keys["ollama_vision_model"], installed_ollama, allow_family_prefix=False)
            if vis_tag:
                configured_defaults.append(("ollama", vis_tag))
        else:
            for candidate in (
                keys["ollama_custom_model"],
                keys["ollama_model"],
                keys["ollama_reasoning_model"],
            ):
                matched = _match_ollama_tag(candidate, installed_ollama, allow_family_prefix=False)
                if matched and ("ollama", matched) not in configured_defaults:
                    configured_defaults.append(("ollama", matched))
    elif mode == "remote_serverless" and remote_allowlist:
        if needs_vision:
            for candidate in remote_allowlist:
                if _ollama_model_is_vision(candidate, keys):
                    configured_defaults.append(("ollama", candidate))
                    break
        else:
            ordered_remote: List[str] = []
            if keys["ollama_custom_model"] in remote_allowlist:
                ordered_remote.append(keys["ollama_custom_model"])
            exp_def = keys.get("explicit_ollama_model", "")
            if exp_def and exp_def in remote_allowlist and exp_def not in ordered_remote:
                ordered_remote.append(exp_def)
            if not ordered_remote:
                ordered_remote.append(remote_allowlist[0])
            for candidate in ordered_remote:
                configured_defaults.append(("ollama", candidate))

    cf_ready = _provider_configured("cloudflare", keys, ollama_probe)
    if cf_ready and not needs_vision:
        configured_defaults.append(("cloudflare", keys["cloudflare_model"]))
    if keys["gemini_key"]:
        for g_mod in get_gemini_candidate_models(keys):
            if ("gemini", g_mod) not in configured_defaults:
                configured_defaults.append(("gemini", g_mod))
    if keys["openai_key"]:
        configured_defaults.append(("openai", keys["openai_model"]))
    if keys["hf_token"] and not needs_vision:
        configured_defaults.append(("huggingface", keys["hf_model"]))

    any_cloud = any([cf_ready, keys["gemini_key"], keys["openai_key"], keys["hf_token"]])

    # Approved cloud model allowlist (catalog + server env defaults)
    approved_cloud: Dict[str, set[str]] = {
        "cloudflare": {e["model"] for e in MODEL_CATALOG if e["provider"] == "cloudflare"} | {keys["cloudflare_model"]},
        "gemini": {e["model"] for e in MODEL_CATALOG if e["provider"] == "gemini"} | {keys["gemini_model"]},
        "openai": {e["model"] for e in MODEL_CATALOG if e["provider"] == "openai"} | {keys["openai_model"]},
        "huggingface": {e["model"] for e in MODEL_CATALOG if e["provider"] == "huggingface"} | {keys["hf_model"]},
    }
    vision_capable_cloud: Dict[str, set[str]] = {
        "cloudflare": set(),
        "gemini": {e["model"] for e in MODEL_CATALOG if e["provider"] == "gemini" and e.get("supports_vision")} | {keys["gemini_model"]},
        "openai": {e["model"] for e in MODEL_CATALOG if e["provider"] == "openai" and e.get("supports_vision")} | {keys["openai_model"]},
        "huggingface": set(),
    }

    if requested_model and requested_model.strip():
        raw = requested_model.strip()
        req_provider: Optional[str] = None
        req_name = raw
        known_ollama_names = {
            keys["ollama_model"].lower(),
            keys["ollama_reasoning_model"].lower(),
            keys["ollama_vision_model"].lower(),
            keys["ollama_custom_model"].lower(),
            *{m.lower() for m in installed_ollama},
            *{m.lower() for m in remote_allowlist},
        }
        if ":" in raw and raw.split(":", 1)[0].lower() in {"ollama", "cloudflare", "gemini", "openai", "huggingface"}:
            req_provider, req_name = raw.split(":", 1)
            req_provider = req_provider.lower()
            req_name = req_name.strip()
        else:
            lower = raw.lower()
            if (
                lower in known_ollama_names
                or _match_ollama_tag(raw, installed_ollama, allow_family_prefix=False)
                or _match_ollama_tag(raw, remote_allowlist, allow_family_prefix=False)
            ):
                req_provider = "ollama"
            elif raw in approved_cloud["cloudflare"]:
                req_provider = "cloudflare"
            elif raw in approved_cloud["gemini"]:
                req_provider = "gemini"
            elif raw in approved_cloud["openai"]:
                req_provider = "openai"
            elif raw in approved_cloud["huggingface"]:
                req_provider = "huggingface"

        if not req_provider or not req_name:
            raise AIProviderError(
                f"Requested model '{raw}' is not recognized or allowed on this server.",
                code="MODEL_UNAVAILABLE",
                status_code=503,
            )

        if req_provider == "ollama":
            if not keys["ollama_enabled"]:
                raise AIProviderError(
                    "Ollama is disabled on this server. Enable OLLAMA_ENABLED=true or select a configured cloud model.",
                    code="MODEL_UNAVAILABLE",
                    status_code=503,
                    provider="ollama",
                )
            if ollama_probe.get("url_invalid") or not url_ok:
                raise AIProviderError(
                    ollama_probe.get("error") or "Invalid OLLAMA_BASE_URL configuration.",
                    code="UNSAFE_OLLAMA_URL",
                    status_code=503,
                    provider="ollama",
                )
            if mode == "remote_serverless":
                matched_remote = _match_ollama_tag(req_name, remote_allowlist, allow_family_prefix=False)
                if not matched_remote:
                    raise AIProviderError(
                        f"Ollama model '{req_name}' is not in the active serverless model allowlist.",
                        code="MODEL_UNAVAILABLE",
                        status_code=503,
                        provider="ollama",
                    )
                if needs_vision and not _ollama_model_is_vision(matched_remote, keys):
                    raise AIProviderError(
                        f"Selected model '{matched_remote}' does not support crop images. "
                        f"Please select '{keys['ollama_vision_model']}' or a vision-capable model.",
                        code="MODEL_UNAVAILABLE",
                        status_code=503,
                        provider="ollama",
                    )
                return [("ollama", matched_remote)]

            if ollama_probe.get("auth_failed"):
                raise AIProviderError(
                    ollama_probe.get("error") or "Ollama server authentication failed. Check OLLAMA_API_KEY.",
                    code="AUTH_ERROR",
                    status_code=502,
                    provider="ollama",
                )
            if not ollama_probe["reachable"]:
                raise AIProviderError(
                    ollama_probe.get("error") or "Ollama service is offline or unreachable. Verify Ollama is running and try again.",
                    code="OLLAMA_OFFLINE",
                    status_code=503,
                    provider="ollama",
                )
            matched_tag = _match_ollama_tag(req_name, installed_ollama, allow_family_prefix=False)
            if not matched_tag:
                raise AIProviderError(
                    f"Ollama model '{req_name}' is not installed locally. "
                    f"Available Ollama models: {', '.join(installed_ollama) if installed_ollama else 'none'}.",
                    code="MODEL_UNAVAILABLE",
                    status_code=503,
                    provider="ollama",
                )
            if needs_vision and not _ollama_model_is_vision(matched_tag, keys):
                raise AIProviderError(
                    f"Selected model '{matched_tag}' does not support crop images. "
                    f"Please select '{keys['ollama_vision_model']}' or a vision-capable model.",
                    code="MODEL_UNAVAILABLE",
                    status_code=503,
                    provider="ollama",
                )
            return [("ollama", matched_tag)]

        # Cloud provider strict allowlist + no silent substitution
        if req_name not in approved_cloud.get(req_provider, set()):
            raise AIProviderError(
                f"The requested {req_provider} model '{req_name}' is not in the approved server model catalog.",
                code="MODEL_UNAVAILABLE",
                status_code=503,
                provider=req_provider,
            )
        if not _provider_configured(req_provider, keys, ollama_probe):
            env_hint = {
                "cloudflare": "CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN",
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
        if needs_vision and req_name not in vision_capable_cloud.get(req_provider, set()):
            raise AIProviderError(
                f"Selected model '{raw}' does not support image analysis. Choose Gemini Vision, OpenAI, or LLaVA 7B.",
                code="MODEL_UNAVAILABLE",
                status_code=503,
                provider=req_provider,
            )
        if req_provider == "gemini":
            chain: List[Tuple[str, str]] = [("gemini", req_name)]
            if not needs_vision:
                if cf_ready:
                    chain.append(("cloudflare", keys["cloudflare_model"]))
                if keys["openai_key"]:
                    chain.append(("openai", keys["openai_model"]))
                if keys["hf_token"]:
                    chain.append(("huggingface", keys["hf_model"]))
            elif keys["openai_key"]:
                chain.append(("openai", keys["openai_model"]))
            return chain
        return [(req_provider, req_name)]

    if not configured_defaults:
        if keys["ollama_enabled"] and not ollama_probe["reachable"] and not any_cloud:
            if ollama_probe.get("url_invalid"):
                raise AIProviderError(
                    ollama_probe.get("error") or "Invalid OLLAMA_BASE_URL configuration.",
                    code="UNSAFE_OLLAMA_URL",
                    status_code=503,
                    provider="ollama",
                )
            if ollama_probe.get("auth_failed"):
                raise AIProviderError(
                    ollama_probe.get("error") or "Ollama server authentication failed. Check OLLAMA_API_KEY.",
                    code="AUTH_ERROR",
                    status_code=502,
                    provider="ollama",
                )
            raise AIProviderError(
                ollama_probe.get("error")
                or "Ollama service is offline or unreachable and no cloud AI key is configured.",
                code="OLLAMA_OFFLINE",
                status_code=503,
                provider="ollama",
            )
        if needs_vision:
            raise AIProviderError(
                "Crop image analysis is temporarily unavailable because no vision provider is configured (set GEMINI_API_KEY, OPENAI_API_KEY, or enable Ollama `llava:7b`).",
                code="NO_VISION_PROVIDER",
                status_code=503,
            )
        raise AIProviderError(
            "No AI chat provider is currently configured or reachable. "
            "Set CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN, configure GEMINI_API_KEY, or enable local Ollama (`OLLAMA_ENABLED=true`).",
            code="NO_AI_PROVIDER",
            status_code=503,
        )
    return configured_defaults


def _redact_secrets(text: str) -> str:
    """Scrub configured provider credentials or account identifiers from upstream error snippets."""
    cleaned = text or ""
    keys = _get_runtime_keys()
    for secret_field in (
        "cloudflare_api_token",
        "cloudflare_account_id",
        "gemini_key",
        "openai_key",
        "hf_token",
        "ollama_api_key",
    ):
        val = str(keys.get(secret_field) or "").strip()
        if val and val in cleaned:
            cleaned = cleaned.replace(val, "[REDACTED]")
    return cleaned


def _classify_http_status(provider: str, status_code: int, body_text: str) -> AIProviderError:
    safe_msg = ""
    err_code: Optional[int] = None
    try:
        parsed = json.loads(body_text)
        if isinstance(parsed, dict):
            err = parsed.get("error")
            errors_list = parsed.get("errors")
            if isinstance(err, dict):
                safe_msg = str(err.get("message") or err.get("status") or "")
                raw_code = err.get("code")
                if raw_code is not None and str(raw_code).isdigit():
                    err_code = int(str(raw_code))
            elif isinstance(errors_list, list) and errors_list and isinstance(errors_list[0], dict):
                first = errors_list[0]
                safe_msg = str(first.get("message") or "")
                raw_code = first.get("code")
                if raw_code is not None and str(raw_code).isdigit():
                    err_code = int(str(raw_code))
            else:
                safe_msg = str(err or parsed.get("message") or "")
    except Exception:
        safe_msg = ""
    safe_msg = _redact_secrets(" ".join(safe_msg.split()))[:200]
    lower_msg = safe_msg.lower()

    label = provider.title()
    if status_code in (401, 403) or (
        provider == "gemini"
        and status_code == 400
        and any(tok in lower_msg for tok in ("api key", "api_key_invalid", "invalid argument"))
    ):
        msg = (
            "Cloudflare API credentials are invalid or lack Workers AI access. Check CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN."
            if provider == "cloudflare"
            else f"{label} API key is invalid or unauthorized. Please check the server's {provider.upper()} API key configuration."
        )
        return AIProviderError(
            msg,
            code="AUTH_ERROR",
            status_code=502,
            provider=provider,
        )
    if status_code == 429 or (provider == "cloudflare" and err_code in (3036, 3040)):
        if provider == "cloudflare":
            if err_code == 3040 or "capacity" in lower_msg:
                return AIProviderError(
                    "Cloudflare Workers AI is temporarily out of capacity (3040). Please retry shortly or use Gemini.",
                    code="CAPACITY_EXCEEDED",
                    status_code=503,
                    provider=provider,
                )
            if err_code == 3036 or "neuron" in lower_msg or "daily" in lower_msg:
                return AIProviderError(
                    "Cloudflare Workers AI free daily neuron quota (3036) is exhausted until 00:00 UTC.",
                    code="RATE_LIMITED",
                    status_code=429,
                    provider=provider,
                )
            return AIProviderError(
                "Cloudflare Workers AI rate limit reached. Please wait briefly or use Gemini.",
                code="RATE_LIMITED",
                status_code=429,
                provider=provider,
            )
        return AIProviderError(
            f"{label} API rate limit or quota reached. Please wait a few seconds or switch to another configured model.",
            code="RATE_LIMITED",
            status_code=429,
            provider=provider,
        )
    if status_code == 503:
        return AIProviderError(
            f"{label} model is temporarily experiencing high demand (HTTP 503). Please retry shortly or switch to another configured model.",
            code="CAPACITY_EXCEEDED",
            status_code=503,
            provider=provider,
        )
    if status_code == 410 or (provider == "cloudflare" and err_code == 5028):
        return AIProviderError(
            f"{label} model endpoint is deprecated or retired (410/5028). Update CLOUDFLARE_MODEL or use Gemini.",
            code="MODEL_DEPRECATED",
            status_code=502,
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


def _build_bounded_timeout(
    *,
    connect: float,
    read: float,
    write: float,
    pool: float,
    deadline: Optional[float],
    provider: str,
    timeout_message: str,
) -> httpx.Timeout:
    if deadline is None:
        return httpx.Timeout(connect=connect, read=read, write=write, pool=pool)
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise AIProviderError(timeout_message, code="TIMEOUT", status_code=504, provider=provider)
    return httpx.Timeout(
        connect=min(connect, remaining),
        read=min(read, remaining),
        write=min(write, remaining),
        pool=min(pool, remaining),
    )


async def _stream_gemini(
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    history: List[Dict[str, str]],
    image_attachments: Optional[List[Dict[str, Any]]],
    temperature: float,
    max_tokens: Optional[int] = None,
    total_budget_seconds: Optional[float] = None,
) -> AsyncIterator[str]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent"
    chat_thinking_level = "LOW" if "gemini-3.8" in (model or "").lower() else None
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": _gemini_contents(user_prompt, history, image_attachments),
        "generationConfig": _gemini_generation_config(
            model,
            temperature=temperature,
            max_output_tokens=max_tokens or 2048,
            thinking_level=chat_thinking_level,
        ),
    }
    deadline = (
        (time.monotonic() + total_budget_seconds)
        if (total_budget_seconds is not None and total_budget_seconds > 0)
        else None
    )
    max_attempts = 2
    for attempt in range(max_attempts):
        emitted_any = False
        timeout = _build_bounded_timeout(
            connect=GEMINI_CONNECT_TIMEOUT,
            read=GEMINI_READ_TIMEOUT,
            write=GEMINI_WRITE_TIMEOUT,
            pool=GEMINI_POOL_TIMEOUT,
            deadline=deadline,
            provider="gemini",
            timeout_message="Gemini API timed out before completing the response.",
        )
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                async with client.stream(
                    "POST",
                    url,
                    params={"alt": "sse"},
                    headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                    json=payload,
                ) as response:
                    if response.status_code != 200:
                        body = (await response.aread()).decode("utf-8", errors="replace")
                        classified = _classify_http_status("gemini", response.status_code, body)
                        # Do NOT retry 503 (overloaded) repeatedly; retry once only on gateway 502/504 glitches.
                        can_retry = (
                            not emitted_any
                            and attempt + 1 < max_attempts
                            and response.status_code in (502, 504)
                            and (deadline is None or (deadline - time.monotonic()) > (GEMINI_PRE_TOKEN_RETRY_DELAY + 5.0))
                        )
                        if can_retry:
                            logger.warning(
                                "Gemini transient HTTP %d before streaming (model=%s, attempt %d/%d); retrying once.",
                                response.status_code,
                                model,
                                attempt + 1,
                                max_attempts,
                            )
                            await asyncio.sleep(GEMINI_PRE_TOKEN_RETRY_DELAY)
                            continue
                        raise classified

                    async for line in response.aiter_lines():
                        if deadline is not None and time.monotonic() >= deadline:
                            raise AIProviderError(
                                "Gemini API timed out before completing the response.",
                                code="TIMEOUT",
                                status_code=504,
                                provider="gemini",
                            )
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
                        text_chunk = _extract_gemini_stream_delta(parts)
                        if text_chunk:
                            emitted_any = True
                            yield text_chunk
                    return
        except AIProviderError:
            raise
        except httpx.ConnectTimeout as exc:
            can_retry = (
                not emitted_any
                and attempt + 1 < max_attempts
                and (deadline is None or (deadline - time.monotonic()) > (GEMINI_PRE_TOKEN_RETRY_DELAY + 5.0))
            )
            if can_retry:
                logger.warning("Gemini connect timeout (model=%s, attempt %d/%d); retrying once.", model, attempt + 1, max_attempts)
                await asyncio.sleep(GEMINI_PRE_TOKEN_RETRY_DELAY)
                continue
            raise AIProviderError(
                "Gemini API timed out while establishing a connection. Please retry shortly.",
                code="TIMEOUT",
                status_code=504,
                provider="gemini",
            ) from exc
        except httpx.TimeoutException as exc:
            # Never retry ReadTimeout/WriteTimeout automatically to avoid duplicating in-flight generation
            msg = (
                "Gemini stream timed out mid-response before finishing."
                if emitted_any
                else "Gemini API timed out before completing the response."
            )
            raise AIProviderError(msg, code="TIMEOUT", status_code=504, provider="gemini") from exc
        except httpx.ConnectError as exc:
            can_retry = (
                not emitted_any
                and attempt + 1 < max_attempts
                and (deadline is None or (deadline - time.monotonic()) > (GEMINI_PRE_TOKEN_RETRY_DELAY + 5.0))
            )
            if can_retry:
                logger.warning("Gemini connect error (model=%s, attempt %d/%d); retrying once.", model, attempt + 1, max_attempts)
                await asyncio.sleep(GEMINI_PRE_TOKEN_RETRY_DELAY)
                continue
            raise AIProviderError(
                "Could not connect to Gemini API (connection failed).",
                code="NETWORK_ERROR",
                status_code=502,
                provider="gemini",
            ) from exc
        except httpx.HTTPError as exc:
            raise AIProviderError(f"Could not connect to Gemini API ({type(exc).__name__}).", code="NETWORK_ERROR", status_code=502, provider="gemini") from exc


async def _stream_ollama(
    base_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    history: List[Dict[str, str]],
    image_attachments: Optional[List[Dict[str, Any]]],
    temperature: float,
    api_key: str = "",
    max_tokens: Optional[int] = None,
    total_budget_seconds: Optional[float] = None,
) -> AsyncIterator[str]:
    url_ok, url_err, is_local = _validate_ollama_base_url(base_url)
    if not url_ok:
        raise AIProviderError(url_err, code="UNSAFE_OLLAMA_URL", status_code=503, provider="ollama")

    messages: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for turn in history[-14:]:
        role = turn.get("role")
        if role not in ("user", "assistant"):
            continue
        text = str(turn.get("content") or "").strip()
        if text:
            messages.append({"role": role, "content": text})

    user_msg: Dict[str, Any] = {"role": "user", "content": user_prompt}
    if image_attachments:
        imgs = [str(img["base64"]) for img in image_attachments if img.get("base64")]
        if imgs:
            user_msg["images"] = imgs
    messages.append(user_msg)

    payload = {
        "model": model,
        "messages": messages,
        "stream": True,
        "options": {
            "temperature": temperature,
            "num_predict": max_tokens or 1600,
        },
    }
    headers = _build_ollama_headers(api_key, content_type_json=True)
    max_attempts = 1 if is_local else 2
    started_at = time.monotonic()
    total_deadline = (started_at + total_budget_seconds) if (total_budget_seconds is not None and total_budget_seconds > 0) else None
    pre_stream_limit = (
        min(REMOTE_OLLAMA_PRE_STREAM_BUDGET, total_budget_seconds)
        if total_budget_seconds is not None
        else REMOTE_OLLAMA_PRE_STREAM_BUDGET
    )

    for attempt in range(max_attempts):
        emitted_any = False
        if is_local and total_deadline is None:
            timeout = httpx.Timeout(connect=5.0, read=90.0, write=10.0, pool=5.0)
        elif is_local:
            remaining = total_deadline - time.monotonic()
            if remaining <= 0:
                raise AIProviderError(
                    f"Ollama model '{model}' exceeded the maximum request deadline.",
                    code="TIMEOUT",
                    status_code=504,
                    provider="ollama",
                )
            timeout = httpx.Timeout(connect=min(5.0, remaining), read=min(90.0, remaining), write=min(10.0, remaining), pool=5.0)
        else:
            remaining = pre_stream_limit - (time.monotonic() - started_at)
            if remaining <= 0 or (attempt > 0 and remaining < 5.0):
                raise AIProviderError(
                    "Serverless Ollama worker timed out before responding. Please retry in a moment.",
                    code="TIMEOUT",
                    status_code=504,
                    provider="ollama",
                )
            timeout = httpx.Timeout(
                connect=min(REMOTE_OLLAMA_CONNECT_TIMEOUT, remaining),
                read=min(REMOTE_OLLAMA_READ_TIMEOUT, remaining),
                write=min(REMOTE_OLLAMA_WRITE_TIMEOUT, remaining),
                pool=REMOTE_OLLAMA_POOL_TIMEOUT,
            )
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                async with client.stream(
                    "POST",
                    f"{base_url.rstrip('/')}/api/chat",
                    headers=headers,
                    json=payload,
                ) as response:
                    if response.status_code == 404:
                        raise AIProviderError(
                            f"Ollama model '{model}' was not found on the server. Check installed models with `ollama list`.",
                            code="MODEL_NOT_FOUND",
                            status_code=503,
                            provider="ollama",
                        )
                    if response.status_code in (401, 403):
                        body = (await response.aread()).decode("utf-8", errors="replace")
                        raise _classify_http_status("ollama", response.status_code, body)
                    if response.status_code in (429, 502, 503):
                        body = (await response.aread()).decode("utf-8", errors="replace")
                        budget_left = pre_stream_limit - (time.monotonic() - started_at) - REMOTE_OLLAMA_RETRY_DELAY
                        if (
                            not is_local
                            and not emitted_any
                            and attempt + 1 < max_attempts
                            and budget_left >= REMOTE_OLLAMA_MIN_RETRY_REMAINING
                        ):
                            logger.warning(
                                "Remote Ollama returned HTTP %d before streaming (attempt %d/%d); retrying once.",
                                response.status_code,
                                attempt + 1,
                                max_attempts,
                            )
                            await asyncio.sleep(REMOTE_OLLAMA_RETRY_DELAY)
                            continue
                        if response.status_code == 429:
                            raise _classify_http_status("ollama", response.status_code, body)
                        raise AIProviderError(
                            "Serverless Ollama worker is currently busy or unavailable while starting up. Please try again in a few moments.",
                            code="WORKER_UNAVAILABLE",
                            status_code=503,
                            provider="ollama",
                        )
                    if response.status_code != 200:
                        body = (await response.aread()).decode("utf-8", errors="replace")
                        raise _classify_http_status("ollama", response.status_code, body)

                    async for line in response.aiter_lines():
                        if total_deadline is not None and time.monotonic() >= total_deadline:
                            raise AIProviderError(
                                f"Ollama model '{model}' exceeded the maximum total generation time. Please try a shorter query or streaming mode.",
                                code="TIMEOUT",
                                status_code=504,
                                provider="ollama",
                            )
                        stripped = line.strip()
                        if not stripped:
                            continue
                        try:
                            chunk = json.loads(stripped)
                        except json.JSONDecodeError:
                            continue
                        if chunk.get("error"):
                            raise AIProviderError(
                                f"Ollama error: {str(chunk['error'])[:180]}",
                                code="PROVIDER_ERROR",
                                status_code=502,
                                provider="ollama",
                            )
                        msg = chunk.get("message") or {}
                        content_piece = msg.get("content")
                        if content_piece:
                            emitted_any = True
                            yield str(content_piece)
                        if chunk.get("done"):
                            break
                    return
        except AIProviderError:
            raise
        except httpx.ConnectTimeout as exc:
            budget_left = pre_stream_limit - (time.monotonic() - started_at) - REMOTE_OLLAMA_RETRY_DELAY
            if (
                not is_local
                and not emitted_any
                and attempt + 1 < max_attempts
                and budget_left >= REMOTE_OLLAMA_MIN_RETRY_REMAINING
            ):
                logger.warning("Remote Ollama connect timeout (attempt %d/%d); retrying once.", attempt + 1, max_attempts)
                await asyncio.sleep(REMOTE_OLLAMA_RETRY_DELAY)
                continue
            raise AIProviderError(
                "Local Ollama service is offline or timed out connecting."
                if is_local
                else "Serverless Ollama worker timed out while waking up. Please retry in a moment.",
                code="TIMEOUT",
                status_code=504,
                provider="ollama",
            ) from exc
        except httpx.TimeoutException as exc:
            raise AIProviderError(
                f"Ollama model '{model}' timed out while generating a response."
                if is_local
                else f"Serverless Ollama model '{model}' timed out during cold start or generation. Please try again.",
                code="TIMEOUT",
                status_code=504,
                provider="ollama",
            ) from exc
        except httpx.ConnectError as exc:
            budget_left = pre_stream_limit - (time.monotonic() - started_at) - REMOTE_OLLAMA_RETRY_DELAY
            if (
                not is_local
                and not emitted_any
                and attempt + 1 < max_attempts
                and budget_left >= REMOTE_OLLAMA_MIN_RETRY_REMAINING
            ):
                logger.warning("Remote Ollama connect error (attempt %d/%d); retrying once.", attempt + 1, max_attempts)
                await asyncio.sleep(REMOTE_OLLAMA_RETRY_DELAY)
                continue
            raise AIProviderError(
                "Local Ollama service is offline or unreachable. Start Ollama and retry."
                if is_local
                else "Serverless Ollama worker is currently unavailable or still starting up. Please try again shortly.",
                code="OLLAMA_OFFLINE",
                status_code=503,
                provider="ollama",
            ) from exc
        except httpx.HTTPError as exc:
            raise AIProviderError(
                f"Could not connect to Ollama API ({type(exc).__name__}).",
                code="NETWORK_ERROR",
                status_code=502,
                provider="ollama",
            ) from exc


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
    max_tokens: Optional[int] = None,
    total_budget_seconds: Optional[float] = None,
) -> AsyncIterator[str]:
    payload: Dict[str, Any] = {
        "model": model,
        "messages": _openai_messages(system_prompt, user_prompt, history, image_attachments if provider == "openai" else None),
        "stream": True,
        "temperature": temperature,
        "max_tokens": max_tokens or 1600,
    }
    if provider == "cloudflare" and "gemma-4" in (model or "").lower():
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    deadline = (
        (time.monotonic() + total_budget_seconds)
        if (total_budget_seconds is not None and total_budget_seconds > 0)
        else None
    )
    timeout = _build_bounded_timeout(
        connect=CLOUD_CONNECT_TIMEOUT,
        read=CLOUD_READ_TIMEOUT,
        write=CLOUD_WRITE_TIMEOUT,
        pool=CLOUD_POOL_TIMEOUT,
        deadline=deadline,
        provider=provider,
        timeout_message=f"{provider.title()} API timed out.",
    )
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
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
    max_tokens: Optional[int] = None,
    total_budget_seconds: Optional[float] = None,
) -> AsyncIterator[Dict[str, str]]:
    """
    Stream chunks `{delta, provider, model, model_id}` from the selected/best configured provider,
    falling back seamlessly to alternative configured providers if the primary fails before emitting tokens.
    """
    keys = _get_runtime_keys()
    needs_vision = bool(image_attachments)
    chain = _resolve_provider_chain(requested_model, needs_vision=needs_vision)

    started_at = time.monotonic()
    effective_budget = total_budget_seconds
    if effective_budget is None and not all(p == "ollama" for p, _ in chain):
        effective_budget = CLOUD_CHAT_TOTAL_BUDGET
    hard_deadline = (started_at + effective_budget) if (effective_budget is not None and effective_budget > 0) else None
    last_error: Optional[AIProviderError] = None
    failed_auth_providers = set()
    primary_provider, primary_model = chain[0]
    primary_model_id = f"{primary_provider}:{primary_model}"
    fallback_reasons: List[str] = []
    for idx, (provider, model_name) in enumerate(chain):
        if provider in failed_auth_providers:
            continue
        remaining_budget: Optional[float] = None
        if hard_deadline is not None:
            remaining_budget = hard_deadline - time.monotonic()
            if remaining_budget <= 0:
                if last_error is not None:
                    raise last_error
                raise AIProviderError(
                    "AI request exceeded the maximum total generation time. Please try again.",
                    code="TIMEOUT",
                    status_code=504,
                    provider=provider,
                )
        logger.info("AI completion attempt %d/%d | provider=%s model=%s", idx + 1, len(chain), provider, model_name)
        emitted_any = False
        try:
            if provider == "ollama":
                gen = _stream_ollama(
                    keys["ollama_base_url"],
                    model_name,
                    system_prompt,
                    user_prompt,
                    history,
                    image_attachments,
                    temperature,
                    api_key=keys["ollama_api_key"],
                    max_tokens=max_tokens,
                    total_budget_seconds=remaining_budget,
                )
            elif provider == "cloudflare":
                cf_url = (
                    f"https://api.cloudflare.com/client/v4/accounts/"
                    f"{keys['cloudflare_account_id']}/ai/v1/chat/completions"
                )
                gen = _stream_openai_compatible(
                    "cloudflare",
                    cf_url,
                    keys["cloudflare_api_token"],
                    model_name,
                    system_prompt,
                    user_prompt,
                    history,
                    None,
                    temperature,
                    max_tokens=max_tokens,
                    total_budget_seconds=remaining_budget,
                )
            elif provider == "gemini":
                gen = _stream_gemini(
                    keys["gemini_key"],
                    model_name,
                    system_prompt,
                    user_prompt,
                    history,
                    image_attachments,
                    temperature,
                    max_tokens=max_tokens,
                    total_budget_seconds=remaining_budget,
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
                    max_tokens=max_tokens,
                    total_budget_seconds=remaining_budget,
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
                    max_tokens=max_tokens,
                    total_budget_seconds=remaining_budget,
                )

            async for delta in gen:
                if hard_deadline is not None and time.monotonic() >= hard_deadline:
                    raise AIProviderError(
                        "AI request exceeded the maximum total generation time before completing.",
                        code="TIMEOUT",
                        status_code=504,
                        provider=provider,
                    )
                emitted_any = True
                used_fallback = idx > 0
                yield {
                    "delta": delta,
                    "provider": provider,
                    "model": model_name,
                    "model_id": f"{provider}:{model_name}",
                    "used_fallback": used_fallback,
                    "primary_provider": primary_provider,
                    "primary_model": primary_model,
                    "primary_model_id": primary_model_id,
                    "fallback_reason": (fallback_reasons[0] if (used_fallback and fallback_reasons) else None),
                }

            if emitted_any:
                return
            last_error = AIProviderError(
                f"{provider.title()} returned an empty response.",
                code="EMPTY_RESPONSE",
                status_code=502,
                provider=provider,
            )
            fallback_reasons.append(f"{provider}:{model_name} returned an empty response")
            logger.warning("AI provider returned empty output | provider=%s model=%s", provider, model_name)
        except AIProviderError as exc:
            last_error = exc
            fallback_reasons.append(f"{provider}:{model_name} ({exc.code}): {exc.message}")
            logger.warning(
                "AI provider attempt failed | provider=%s model=%s code=%s status=%d",
                provider,
                model_name,
                exc.code,
                exc.status_code,
            )
            if emitted_any or (exc.code == "TIMEOUT" and provider == "ollama"):
                # Never splice providers mid-answer or bypass Ollama timeout budgets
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
    max_tokens: Optional[int] = None,
    total_timeout: Optional[float] = None,
) -> Dict[str, str]:
    """Non-streaming completion built on the unified streaming provider pipeline with a bounded total deadline for remote Ollama."""
    effective_timeout = total_timeout
    timeout_provider = "ai"
    if effective_timeout is None:
        keys = _get_runtime_keys()
        mode, url_ok, _, _ = _ollama_mode(keys)
        if mode == "remote_serverless" and url_ok:
            req_clean = (requested_model or "").strip().lower()
            known_remote = {m.lower() for m in _remote_ollama_allowlist(keys)} | {
                keys["ollama_model"].lower(),
                keys["ollama_reasoning_model"].lower(),
                keys["ollama_vision_model"].lower(),
                keys["ollama_custom_model"].lower(),
            }
            if not req_clean or req_clean.startswith("ollama:") or req_clean in known_remote:
                effective_timeout = REMOTE_OLLAMA_NON_STREAM_BUDGET
                timeout_provider = "ollama"
        if effective_timeout is None and mode != "local":
            effective_timeout = CLOUD_CHAT_TOTAL_BUDGET

    async def _collect() -> Dict[str, Any]:
        chunks: List[str] = []
        meta: Dict[str, Any] = {
            "provider": "",
            "model": "",
            "model_id": "",
            "used_fallback": False,
            "primary_provider": "",
            "primary_model": "",
            "primary_model_id": "",
            "fallback_reason": None,
        }
        async for event in stream_ai_completion(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            history=history,
            requested_model=requested_model,
            image_attachments=image_attachments,
            temperature=temperature,
            max_tokens=max_tokens,
            total_budget_seconds=effective_timeout,
        ):
            chunks.append(event["delta"])
            meta["provider"] = event["provider"]
            meta["model"] = event["model"]
            meta["model_id"] = event["model_id"]
            meta["used_fallback"] = bool(event.get("used_fallback", False))
            meta["primary_provider"] = event.get("primary_provider") or event["provider"]
            meta["primary_model"] = event.get("primary_model") or event["model"]
            meta["primary_model_id"] = event.get("primary_model_id") or event["model_id"]
            meta["fallback_reason"] = event.get("fallback_reason")

        full_text = "".join(chunks).strip()
        if not full_text:
            raise HTTPException(status_code=502, detail="AI provider returned an empty response.")
        return {
            "content": full_text,
            "source": meta["provider"],
            "model": meta["model"],
            "model_id": meta["model_id"],
            "used_fallback": meta["used_fallback"],
            "primary_provider": meta["primary_provider"],
            "primary_model": meta["primary_model"],
            "primary_model_id": meta["primary_model_id"],
            "fallback_reason": meta["fallback_reason"],
        }

    if effective_timeout is not None and effective_timeout > 0:
        try:
            return await asyncio.wait_for(_collect(), timeout=effective_timeout)
        except asyncio.TimeoutError as exc:
            raise AIProviderError(
                "AI request exceeded the maximum total generation deadline before finishing. Please try a shorter question or streaming chat.",
                code="TIMEOUT",
                status_code=504,
                provider=timeout_provider,
            ) from exc
    return await _collect()


async def generate_vision_json(
    prompt: str,
    image_bytes: bytes,
    mime_type: str = "image/jpeg",
    preferred_model: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Structured JSON vision helper for Disease Detection (Gemini Vision -> OpenAI Vision -> Ollama LLaVA when enabled).
    Returns None cleanly if no vision-capable provider is configured or all configured providers fail.
    """
    import base64

    keys = _get_runtime_keys()
    b64 = base64.b64encode(image_bytes).decode("ascii")

    async def _try_ollama_vision(target_tag: str) -> Optional[Dict[str, Any]]:
        url_ok, _, is_local = _validate_ollama_base_url(keys["ollama_base_url"])
        if not url_ok:
            return None
        headers = _build_ollama_headers(
            keys["ollama_api_key"],
            content_type_json=True,
        )
        req_payload = {
            "model": target_tag,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    "images": [b64],
                }
            ],
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.1, "num_predict": 900},
        }
        timeout = httpx.Timeout(connect=5.0, read=75.0, write=10.0, pool=5.0) if is_local else httpx.Timeout(
            connect=REMOTE_OLLAMA_CONNECT_TIMEOUT,
            read=REMOTE_OLLAMA_READ_TIMEOUT,
            write=REMOTE_OLLAMA_WRITE_TIMEOUT,
            pool=REMOTE_OLLAMA_POOL_TIMEOUT,
        )
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                res = await client.post(
                    f"{keys['ollama_base_url'].rstrip('/')}/api/chat",
                    headers=headers,
                    json=req_payload,
                )
            if res.status_code == 200:
                body = res.json()
                raw_txt = ((body.get("message") or {}).get("content") if isinstance(body, dict) else "") or ""
                parsed = extract_json_object(raw_txt)
                is_valid, reason = _validate_vision_json(parsed)
                if is_valid and parsed is not None:
                    parsed["model"] = f"Ollama Vision · {target_tag}"
                    return parsed
                logger.warning("Ollama vision invalid JSON output | model=%s reason=%s", target_tag, reason or "malformed_json")
            else:
                logger.warning("Ollama vision HTTP error | model=%s status=%d", target_tag, res.status_code)
        except Exception as exc:
            logger.warning("Ollama vision JSON call failed | model=%s error=%s", target_tag, type(exc).__name__)
        return None

    req_clean = (preferred_model or "").strip()
    if req_clean and (req_clean.lower().startswith("ollama:") or "llava" in req_clean.lower()):
        ollama_vis = _ollama_vision_candidate(keys)
        if ollama_vis:
            return await _try_ollama_vision(ollama_vis)
        return None

    if keys["gemini_key"]:
        gemini_vision_candidates = get_gemini_candidate_models(keys)

        base_contents = [
            {
                "role": "user",
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime_type, "data": b64}},
                ],
            }
        ]
        for g_model in gemini_vision_candidates:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{g_model}:generateContent"
            payload = {
                "contents": base_contents,
                "generationConfig": _gemini_generation_config(
                    g_model,
                    temperature=0.1,
                    response_mime_type="application/json",
                ),
            }
            try:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(connect=GEMINI_CONNECT_TIMEOUT, read=40.0, write=GEMINI_WRITE_TIMEOUT, pool=GEMINI_POOL_TIMEOUT)
                ) as client:
                    res = await client.post(url, headers={"x-goog-api-key": keys["gemini_key"]}, json=payload)
                if res.status_code == 200:
                    data = res.json()
                    if not isinstance(data, dict):
                        logger.warning(
                            "Gemini vision unexpected payload type | model=%s type=%s",
                            g_model,
                            type(data).__name__,
                        )
                        continue
                    candidates = data.get("candidates")
                    first_cand = (
                        candidates[0]
                        if isinstance(candidates, list) and candidates and isinstance(candidates[0], dict)
                        else {}
                    )
                    finish_reason = first_cand.get("finishReason")
                    prompt_feedback = data.get("promptFeedback")
                    block_reason = prompt_feedback.get("blockReason") if isinstance(prompt_feedback, dict) else None
                    content_obj = first_cand.get("content")
                    parts = content_obj.get("parts", []) if isinstance(content_obj, dict) else []
                    raw_txt, saw_thoughts = _extract_gemini_text_parts(parts)
                    if not raw_txt:
                        logger.warning(
                            "Gemini vision empty text response | model=%s finish_reason=%s block_reason=%s saw_thoughts=%s",
                            g_model,
                            finish_reason or "unknown",
                            block_reason or "none",
                            saw_thoughts,
                        )
                        continue
                    parsed = extract_json_object(raw_txt)
                    is_valid, reason = _validate_vision_json(parsed)
                    if is_valid and parsed is not None:
                        parsed["model"] = f"Gemini Vision · {g_model}"
                        return parsed
                    logger.warning(
                        "Gemini vision invalid JSON output | model=%s reason=%s finish_reason=%s saw_thoughts=%s",
                        g_model,
                        reason or "malformed_json",
                        finish_reason or "unknown",
                        saw_thoughts,
                    )
                    continue

                raw_body = ""
                try:
                    text_attr = getattr(res, "text", None)
                    if isinstance(text_attr, str) and text_attr.strip():
                        raw_body = text_attr
                    else:
                        raw_body = json.dumps(res.json())
                except Exception:
                    raw_body = ""
                classified = _classify_http_status("gemini", res.status_code, raw_body)
                logger.warning(
                    "Gemini vision HTTP error | model=%s status=%d code=%s reason=%s",
                    g_model,
                    res.status_code,
                    classified.code,
                    classified.message,
                )
                if res.status_code in (401, 403):
                    break
            except Exception as exc:
                logger.warning(
                    "Gemini vision request failed | model=%s error=%s",
                    g_model,
                    type(exc).__name__,
                )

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
                parsed = extract_json_object(raw_txt)
                is_valid, reason = _validate_vision_json(parsed)
                if is_valid and parsed is not None:
                    parsed["model"] = f"OpenAI Vision · {keys['openai_model']}"
                    return parsed
                logger.warning("OpenAI vision invalid JSON output | reason=%s", reason or "malformed_json")
            else:
                logger.warning("OpenAI vision HTTP error | status=%d", res.status_code)
        except Exception as exc:
            logger.warning("OpenAI vision JSON call failed: %s", type(exc).__name__)

    if keys["ollama_enabled"]:
        ollama_vis = _ollama_vision_candidate(keys)
        if ollama_vis:
            parsed_ol = await _try_ollama_vision(ollama_vis)
            if parsed_ol is not None:
                return parsed_ol

    return None
