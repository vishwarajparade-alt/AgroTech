"""
AgroTech AI — Gmail API OAuth 2.0 Authorization, Token Refresh & Email Delivery

Uses minimal Gmail scope `https://www.googleapis.com/auth/gmail.send` over HTTPS (port 443).
Security guarantees:
- Persistent credentials (`GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN`,
  `GMAIL_OAUTH_ADMIN_SECRET`) are read solely from environment variables.
- OAuth access/refresh tokens are NEVER written to disk or temporary files, and NEVER logged
  or returned in public/frontend responses.
- Statically configured Render redirect URI defaults to the exact verified callback URL:
  https://agrotech-nn7s.onrender.com/api/auth/gmail/callback
- Admin authorization endpoints require `GMAIL_OAUTH_ADMIN_SECRET` via constant-time check.
- Signed HMAC-SHA256 OAuth `state` tokens expire in 10 minutes and are single-use in memory.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import secrets
import threading
import time
from collections import OrderedDict
from email.message import EmailMessage
from typing import Any, Dict, Optional
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException

from config import sync_backend_env

logger = logging.getLogger("agrotech.gmail_oauth")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    logger.addHandler(_handler)
logger.setLevel(logging.INFO)
logger.propagate = False

GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL_SEND_API_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"

DEFAULT_REDIRECT_URI = "https://agrotech-nn7s.onrender.com/api/auth/gmail/callback"
DEFAULT_SENDER_EMAIL = "agrotechai.official@gmail.com"
OAUTH_STATE_TTL_SECONDS = 600  # 10 minutes
_ACCESS_TOKEN_SKEW_SECONDS = 60

_CACHE_LOCK = threading.Lock()
_MEMORY_TOKEN_CACHE: Dict[str, Any] = {
    "access_token": "",
    "expires_at": 0.0,
    "refresh_token": "",  # Ephemeral in-RAM fallback only during live OAuth bootstrap; never persisted to disk
    "sender_email": "",
}
_CONSUMED_STATE_NONCES: OrderedDict[str, float] = OrderedDict()


def _clean_env(name: str, default: str = "") -> str:
    val = os.getenv(name, default).strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        val = val[1:-1].strip()
    return val


def _mask_email(email: str) -> str:
    local, _, domain = (email or "").partition("@")
    if not domain:
        return "***"
    masked_local = (local[:2] + "*" * min(5, max(1, len(local) - 2))) if len(local) > 2 else (local[:1] + "*")
    return f"{masked_local}@{domain}"


def get_gmail_oauth_settings() -> Dict[str, str]:
    sync_backend_env()
    return {
        "client_id": _clean_env("GMAIL_CLIENT_ID", ""),
        "client_secret": _clean_env("GMAIL_CLIENT_SECRET", ""),
        "refresh_token": _clean_env("GMAIL_REFRESH_TOKEN", ""),
        "redirect_uri": _clean_env("GMAIL_REDIRECT_URI", DEFAULT_REDIRECT_URI) or DEFAULT_REDIRECT_URI,
        "sender_email": (
            _clean_env("GMAIL_SENDER_EMAIL", "")
            or _clean_env("SMTP_USER", "")
            or DEFAULT_SENDER_EMAIL
        ),
        "admin_secret": _clean_env("GMAIL_OAUTH_ADMIN_SECRET", ""),
    }


def _active_refresh_token(settings: Dict[str, str]) -> str:
    if settings["refresh_token"]:
        return settings["refresh_token"]
    with _CACHE_LOCK:
        return str(_MEMORY_TOKEN_CACHE.get("refresh_token") or "")


def is_gmail_api_configured() -> bool:
    settings = get_gmail_oauth_settings()
    return bool(
        settings["client_id"]
        and settings["client_secret"]
        and _active_refresh_token(settings)
        and settings["sender_email"]
    )


def get_gmail_oauth_public_status() -> Dict[str, Any]:
    """Return non-sensitive Gmail OAuth readiness flags safe for status inspection."""
    settings = get_gmail_oauth_settings()
    refresh_present = bool(_active_refresh_token(settings))
    with _CACHE_LOCK:
        cached_valid = bool(_MEMORY_TOKEN_CACHE.get("access_token")) and (
            float(_MEMORY_TOKEN_CACHE.get("expires_at") or 0.0) > time.time() + _ACCESS_TOKEN_SKEW_SECONDS
        )
    return {
        "configured": bool(settings["client_id"] and settings["client_secret"] and refresh_present),
        "client_configured": bool(settings["client_id"] and settings["client_secret"]),
        "refresh_token_env_configured": bool(settings["refresh_token"]),
        "refresh_token_available": refresh_present,
        "access_token_cached": cached_valid,
        "admin_secret_configured": bool(settings["admin_secret"]),
        "sender_email": _mask_email(settings["sender_email"]),
        "redirect_uri": settings["redirect_uri"],
        "scope": GMAIL_SEND_SCOPE,
    }


def verify_admin_secret(supplied_secret: Optional[str]) -> None:
    """Validate dedicated GMAIL_OAUTH_ADMIN_SECRET using constant-time comparison."""
    settings = get_gmail_oauth_settings()
    expected = settings["admin_secret"]
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="Gmail OAuth admin flow is disabled until GMAIL_OAUTH_ADMIN_SECRET is configured on the server.",
        )
    candidate = (supplied_secret or "").strip()
    if not candidate or not hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8")):
        logger.warning("Unauthorized attempt to access Gmail OAuth admin endpoint.")
        raise HTTPException(status_code=403, detail="Invalid or missing Gmail OAuth admin secret.")


def _derive_state_key(settings: Dict[str, str], server_secret: bytes) -> bytes:
    material = f"gmail-oauth-state:{settings['admin_secret']}:{settings['client_id']}".encode("utf-8")
    return hmac.new(server_secret, material, hashlib.sha256).digest()


def _create_signed_state(settings: Dict[str, str], server_secret: bytes) -> str:
    nonce = secrets.token_hex(16)
    exp = int(time.time()) + OAUTH_STATE_TTL_SECONDS
    payload = f"goauth1.{nonce}.{exp}"
    key = _derive_state_key(settings, server_secret)
    sig = base64.urlsafe_b64encode(hmac.new(key, payload.encode("ascii"), hashlib.sha256).digest()).decode("ascii").rstrip("=")
    return f"{payload}.{sig}"


def _verify_and_consume_state(state: str, settings: Dict[str, str], server_secret: bytes) -> None:
    try:
        ver, nonce, exp_s, supplied_sig = (state or "").split(".", 3)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid OAuth state format.") from exc

    if ver != "goauth1" or not nonce:
        raise HTTPException(status_code=400, detail="Invalid OAuth state version or nonce.")

    try:
        exp_ts = int(exp_s)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Malformed OAuth state expiry.") from exc

    now = time.time()
    if exp_ts <= int(now):
        raise HTTPException(status_code=400, detail="OAuth state expired. Restart authorization via /api/auth/gmail/authorize.")

    payload = f"{ver}.{nonce}.{exp_s}"
    key = _derive_state_key(settings, server_secret)
    expected_sig = base64.urlsafe_b64encode(
        hmac.new(key, payload.encode("ascii"), hashlib.sha256).digest()
    ).decode("ascii").rstrip("=")

    if not hmac.compare_digest(supplied_sig, expected_sig):
        logger.warning("Rejected Gmail OAuth callback with invalid HMAC state signature.")
        raise HTTPException(status_code=400, detail="Invalid OAuth state signature.")

    with _CACHE_LOCK:
        # Prune expired nonces and reject single-process replay
        expired = [k for k, v in _CONSUMED_STATE_NONCES.items() if v <= now]
        for k in expired:
            _CONSUMED_STATE_NONCES.pop(k, None)
        if nonce in _CONSUMED_STATE_NONCES:
            raise HTTPException(status_code=400, detail="OAuth state has already been used. Restart authorization.")
        _CONSUMED_STATE_NONCES[nonce] = float(exp_ts)
        while len(_CONSUMED_STATE_NONCES) > 512:
            _CONSUMED_STATE_NONCES.popitem(last=False)


def build_gmail_authorize_url(server_secret: bytes) -> Dict[str, str]:
    settings = get_gmail_oauth_settings()
    if not (settings["client_id"] and settings["client_secret"]):
        raise HTTPException(
            status_code=503,
            detail="Gmail OAuth client is not configured. Set GMAIL_CLIENT_ID and GMAIL_CLIENT_SECRET on the server.",
        )

    state = _create_signed_state(settings, server_secret)
    params = {
        "client_id": settings["client_id"],
        "redirect_uri": settings["redirect_uri"],
        "response_type": "code",
        "scope": GMAIL_SEND_SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    if settings["sender_email"]:
        params["login_hint"] = settings["sender_email"]

    auth_url = f"{GOOGLE_AUTH_URL}?{urlencode(params)}"
    logger.info("Generated Gmail OAuth authorization URL | scope=%s redirect_uri=%s", GMAIL_SEND_SCOPE, settings["redirect_uri"])
    return {
        "authorization_url": auth_url,
        "redirect_uri": settings["redirect_uri"],
        "scope": GMAIL_SEND_SCOPE,
    }


def _sanitize_google_error(res: httpx.Response, settings: Dict[str, str]) -> str:
    err_name = ""
    err_desc = ""
    try:
        data = res.json()
        if isinstance(data, dict):
            err_obj = data.get("error")
            if isinstance(err_obj, dict):
                err_name = str(err_obj.get("status") or err_obj.get("code") or "")
                err_desc = str(err_obj.get("message") or "")
            else:
                err_name = str(err_obj or "")
                err_desc = str(data.get("error_description") or "")
    except Exception:
        pass

    text = f"{err_name}: {err_desc}".strip(": ").strip()
    with _CACHE_LOCK:
        cached_access = str(_MEMORY_TOKEN_CACHE.get("access_token") or "")
        cached_refresh = str(_MEMORY_TOKEN_CACHE.get("refresh_token") or "")
    for secret_val in (
        settings.get("client_secret", ""),
        settings.get("refresh_token", ""),
        settings.get("admin_secret", ""),
        cached_access,
        cached_refresh,
    ):
        if secret_val:
            text = text.replace(secret_val, "[REDACTED]")
    return text[:220] or f"HTTP {res.status_code}"


def exchange_gmail_oauth_callback(code: str, state: str, server_secret: bytes) -> Dict[str, Any]:
    """Verify OAuth state, exchange authorization code with Google, and cache tokens in RAM only."""
    settings = get_gmail_oauth_settings()
    if not (settings["client_id"] and settings["client_secret"]):
        raise HTTPException(
            status_code=503,
            detail="Gmail OAuth client is not configured on the server.",
        )

    _verify_and_consume_state(state, settings, server_secret)
    if not (code or "").strip():
        raise HTTPException(status_code=400, detail="Missing OAuth authorization code.")

    form = {
        "code": code.strip(),
        "client_id": settings["client_id"],
        "client_secret": settings["client_secret"],
        "redirect_uri": settings["redirect_uri"],
        "grant_type": "authorization_code",
    }
    try:
        with httpx.Client(timeout=15.0) as client:
            res = client.post(GOOGLE_TOKEN_URL, data=form)
    except httpx.HTTPError as exc:
        logger.error("Google OAuth token exchange HTTP failure | exc=%s", type(exc).__name__)
        raise HTTPException(status_code=502, detail=f"Could not reach Google OAuth server ({type(exc).__name__}).") from exc

    if not (200 <= res.status_code < 300):
        detail = _sanitize_google_error(res, settings)
        logger.error("Google OAuth code exchange rejected | status=%d detail=%s", res.status_code, detail)
        raise HTTPException(status_code=502, detail=f"Google OAuth token exchange failed ({detail}).")

    payload = res.json()
    access_token = str(payload.get("access_token") or "")
    refresh_token = str(payload.get("refresh_token") or "")
    expires_in = int(payload.get("expires_in") or 3600)
    granted_scope = str(payload.get("scope") or GMAIL_SEND_SCOPE)

    if not access_token:
        logger.error("Google OAuth token response lacked access_token.")
        raise HTTPException(status_code=502, detail="Google OAuth did not return an access token.")

    with _CACHE_LOCK:
        _MEMORY_TOKEN_CACHE["access_token"] = access_token
        _MEMORY_TOKEN_CACHE["expires_at"] = time.time() + max(60, expires_in)
        if refresh_token:
            _MEMORY_TOKEN_CACHE["refresh_token"] = refresh_token

    logger.info(
        "Gmail OAuth authorization succeeded | scope=%s refresh_token_received=%s expires_in=%d",
        granted_scope,
        bool(refresh_token),
        expires_in,
    )
    return {
        "status": "authorized",
        "provider": "gmail_api",
        "scope": granted_scope,
        "refresh_token_received": bool(refresh_token),
        "env_refresh_token_set": bool(settings["refresh_token"]),
        "expires_in_seconds": expires_in,
        "sender_email": _mask_email(settings["sender_email"]),
        "note": (
            "Refresh token received and held in RAM for this session. Retrieve it once via the admin secret form below "
            "or POST /api/auth/gmail/refresh-token, then save it as GMAIL_REFRESH_TOKEN in Render Environment Variables."
            if refresh_token
            else "Access token updated in memory, but Google did not issue a new refresh token. "
            "If GMAIL_REFRESH_TOKEN is not yet set in Render, revoke prior consent or re-run with prompt=consent."
        ),
    }


def get_cached_bootstrap_refresh_token() -> str:
    """Return only a newly authorized in-memory bootstrap refresh token (never echoes env secrets)."""
    with _CACHE_LOCK:
        token = str(_MEMORY_TOKEN_CACHE.get("refresh_token") or "")
    if not token:
        raise HTTPException(
            status_code=404,
            detail=(
                "No newly authorized refresh token is held in memory for this session. "
                "Complete /api/auth/gmail/authorize first to obtain one."
            ),
        )
    return token


def _refresh_gmail_access_token(force_refresh: bool = False) -> str:
    settings = get_gmail_oauth_settings()
    if not (settings["client_id"] and settings["client_secret"]):
        raise HTTPException(
            status_code=503,
            detail="Gmail API OAuth credentials (GMAIL_CLIENT_ID / GMAIL_CLIENT_SECRET) are not configured.",
        )
    refresh_token = _active_refresh_token(settings)
    if not refresh_token:
        raise HTTPException(
            status_code=503,
            detail="Gmail API refresh token (GMAIL_REFRESH_TOKEN) is not configured on the server.",
        )

    now = time.time()
    with _CACHE_LOCK:
        if (
            not force_refresh
            and _MEMORY_TOKEN_CACHE.get("access_token")
            and float(_MEMORY_TOKEN_CACHE.get("expires_at") or 0.0) > now + _ACCESS_TOKEN_SKEW_SECONDS
        ):
            return str(_MEMORY_TOKEN_CACHE["access_token"])

    form = {
        "client_id": settings["client_id"],
        "client_secret": settings["client_secret"],
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }
    try:
        with httpx.Client(timeout=15.0) as client:
            res = client.post(GOOGLE_TOKEN_URL, data=form)
    except httpx.HTTPError as exc:
        logger.error("Gmail OAuth token refresh network error | exc=%s", type(exc).__name__)
        raise HTTPException(status_code=502, detail=f"Could not reach Google OAuth token endpoint ({type(exc).__name__}).") from exc

    if not (200 <= res.status_code < 300):
        detail = _sanitize_google_error(res, settings)
        logger.error("Gmail OAuth token refresh failed | status=%d detail=%s", res.status_code, detail)
        with _CACHE_LOCK:
            _MEMORY_TOKEN_CACHE["access_token"] = ""
            _MEMORY_TOKEN_CACHE["expires_at"] = 0.0
        raise HTTPException(
            status_code=502,
            detail=f"Gmail OAuth token refresh failed ({detail}). Re-authorize via /api/auth/gmail/authorize if revoked.",
        )

    data = res.json()
    access_token = str(data.get("access_token") or "")
    expires_in = int(data.get("expires_in") or 3600)
    if not access_token:
        logger.error("Gmail OAuth refresh succeeded but response lacked access_token.")
        raise HTTPException(status_code=502, detail="Google OAuth refresh did not return an access token.")

    with _CACHE_LOCK:
        _MEMORY_TOKEN_CACHE["access_token"] = access_token
        _MEMORY_TOKEN_CACHE["expires_at"] = time.time() + max(60, expires_in)

    logger.info("Refreshed Gmail API access token | expires_in=%d", expires_in)
    return access_token


def send_email_via_gmail_api(msg: EmailMessage, purpose_label: str) -> str:
    """
    Send a prepared MIME EmailMessage through the Gmail REST API (`users.messages.send`).
    Automatically refreshes the OAuth access token and retries once on 401 Unauthorized.
    """
    settings = get_gmail_oauth_settings()
    recipient_masked = _mask_email(str(msg.get("To") or ""))
    raw_b64 = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")

    for attempt in (1, 2):
        access_token = _refresh_gmail_access_token(force_refresh=(attempt == 2))
        logger.info(
            "Gmail API delivery attempt %d/2 | purpose=%s from=%s recipient=%s",
            attempt,
            purpose_label,
            _mask_email(settings["sender_email"]),
            recipient_masked,
        )
        try:
            with httpx.Client(timeout=15.0) as client:
                res = client.post(
                    GMAIL_SEND_API_URL,
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": "application/json",
                    },
                    json={"raw": raw_b64},
                )
        except httpx.HTTPError as exc:
            logger.error(
                "Gmail API send network failure | purpose=%s recipient=%s exc=%s",
                purpose_label,
                recipient_masked,
                type(exc).__name__,
            )
            raise HTTPException(status_code=502, detail=f"Could not reach Gmail API ({type(exc).__name__}).") from exc

        if res.status_code == 401 and attempt == 1:
            logger.warning("Gmail API returned 401 Unauthorized; invalidating cached token and retrying refresh.")
            with _CACHE_LOCK:
                _MEMORY_TOKEN_CACHE["access_token"] = ""
                _MEMORY_TOKEN_CACHE["expires_at"] = 0.0
            continue

        if 200 <= res.status_code < 300:
            msg_id = ""
            try:
                msg_id = str(res.json().get("id") or "")
            except Exception:
                msg_id = ""
            logger.info(
                "Gmail API email delivered | purpose=%s recipient=%s status=%d message_id=%s",
                purpose_label,
                recipient_masked,
                res.status_code,
                msg_id or "ok",
            )
            return msg_id

        detail = _sanitize_google_error(res, settings)
        logger.error(
            "Gmail API send rejected | purpose=%s recipient=%s status=%d detail=%s",
            purpose_label,
            recipient_masked,
            res.status_code,
            detail,
        )
        raise HTTPException(status_code=502, detail=f"Gmail API rejected email delivery ({detail}).")

    raise HTTPException(status_code=502, detail="Gmail API authentication failed after token refresh.")


def clear_memory_cache_for_tests() -> None:
    """Reset in-memory caches between isolated unit tests."""
    with _CACHE_LOCK:
        _MEMORY_TOKEN_CACHE.update(
            {
                "access_token": "",
                "expires_at": 0.0,
                "refresh_token": "",
                "sender_email": "",
            }
        )
        _CONSUMED_STATE_NONCES.clear()
