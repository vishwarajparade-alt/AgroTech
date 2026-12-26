"""
AgroTech AI — Production OTP Generation, Rate Limiting & Real Delivery Service

Supports:
- Email OTP via SMTP (Gmail App Password, Brevo, SendGrid, Zoho, SES, etc.) or Resend HTTP API
- SMS OTP via Twilio REST API or configurable SMS Gateway Webhook

Security guarantees:
- Cryptographically random 6-digit codes via `secrets.randbelow`
- Immediate HMAC-SHA256 hashing with AUTH_SECRET before disk persistence
- No hardcoded/demo/fallback OTPs, no plaintext OTP logs or API exposure
- 10-minute OTP TTL, 60-second resend cooldown, max 5 sends/hour, max 5 wrong guesses
- Single-use signed reset tokens after forgot-password OTP verification
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import smtplib
import socket
import ssl
import tempfile
import time
import uuid
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Dict, Literal, Optional, Tuple

import httpx
from fastapi import HTTPException
from sqlalchemy import delete, select

from config import ENV_PATH, sync_backend_env
from database import is_database_configured, session_scope
from db_models import OtpRecordModel, PendingRegistrationModel
from services.gmail_oauth_service import (
    get_gmail_oauth_settings,
    is_gmail_api_configured,
    send_email_via_gmail_api,
)

sync_backend_env()

logger = logging.getLogger("agrotech.smtp")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    logger.addHandler(_handler)
logger.setLevel(logging.INFO)
logger.propagate = False

OTP_TTL_SECONDS = int(os.getenv("OTP_TTL_SECONDS", "300"))          # 5 minutes
OTP_COOLDOWN_SECONDS = int(os.getenv("OTP_COOLDOWN_SECONDS", "60")) # 60s resend cooldown
OTP_MAX_PER_HOUR = int(os.getenv("OTP_MAX_PER_HOUR", "5"))          # max 5 sends / hour
OTP_MAX_ATTEMPTS = int(os.getenv("OTP_MAX_ATTEMPTS", "5"))          # max 5 wrong tries
RESET_TOKEN_TTL_SECONDS = 900                                        # 15 minutes


def _atomic_write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
            temp_path = tmp.name
            json.dump(data, tmp, indent=2, ensure_ascii=False)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(temp_path, path)
    except OSError as exc:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)
        raise HTTPException(status_code=500, detail="Could not persist verification state.") from exc


def _load_json_store(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
            return raw if isinstance(raw, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _hash_otp(secret_key: bytes, purpose: str, target: str, salt: str, code: str) -> str:
    msg = f"{purpose}:{target.lower()}:{salt}:{code}".encode("utf-8")
    return hmac.new(secret_key, msg, hashlib.sha256).hexdigest()


def mask_contact(channel: Literal["email", "mobile"], target: str) -> str:
    if channel == "email":
        local, _, domain = target.partition("@")
        if len(local) <= 2:
            masked_local = local[0] + "*" * max(1, len(local) - 1) if local else "*"
        else:
            masked_local = local[:2] + "*" * min(5, len(local) - 2)
        return f"{masked_local}@{domain}"
    digits = target[-10:]
    return f"+91 {'*' * 6}{digits[-4:]}" if len(digits) >= 4 else "****"


def _clean_env(name: str, default: str = "", strip_quotes: bool = True) -> str:
    val = os.getenv(name, default).strip()
    if strip_quotes and len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        val = val[1:-1].strip()
    return val


def _read_smtp_config() -> Dict[str, Any]:
    sync_backend_env()
    smtp_host = _clean_env("SMTP_HOST", "smtp.gmail.com") or "smtp.gmail.com"
    port_raw = _clean_env("SMTP_PORT", "587") or "587"
    try:
        smtp_port = int(port_raw)
    except ValueError as exc:
        logger.error("Invalid SMTP_PORT configuration: port_raw=%r", port_raw)
        raise HTTPException(
            status_code=500,
            detail=f"Invalid SMTP_PORT value ({port_raw!r}) on the server. Expected 587 or 465.",
        ) from exc

    smtp_user = _clean_env("SMTP_USER", "")
    smtp_pass_raw = os.getenv("SMTP_PASSWORD", "").strip()
    if "gmail.com" in smtp_host.lower():
        if len(smtp_pass_raw) >= 2 and smtp_pass_raw[0] == smtp_pass_raw[-1] and smtp_pass_raw[0] in ('"', "'"):
            smtp_pass_raw = smtp_pass_raw[1:-1].strip()
        # Google displays 16-char App Passwords in 4x4 groups with spaces; normalize spaces cleanly.
        smtp_pass = "".join(smtp_pass_raw.split())
    else:
        smtp_pass = smtp_pass_raw

    from_addr = _clean_env("SMTP_FROM_EMAIL", "") or (f"AgroTech AI <{smtp_user}>" if smtp_user else "")
    use_ssl = _clean_env("SMTP_USE_SSL", "false").lower() == "true" or smtp_port == 465
    use_tls = _clean_env("SMTP_USE_TLS", "true").lower() != "false"
    return {
        "host": smtp_host,
        "port": smtp_port,
        "user": smtp_user,
        "password": smtp_pass,
        "from_addr": from_addr,
        "use_ssl": use_ssl,
        "use_tls": use_tls,
    }


def get_provider_capabilities() -> Dict[str, bool]:
    sync_backend_env()
    gmail_api_ready = is_gmail_api_configured()
    smtp_host = _clean_env("SMTP_HOST", "smtp.gmail.com") or "smtp.gmail.com"
    smtp_ready = bool(smtp_host and _clean_env("SMTP_USER", "") and os.getenv("SMTP_PASSWORD", "").strip())
    resend_ready = bool(_clean_env("RESEND_API_KEY", ""))
    twilio_ready = bool(
        _clean_env("TWILIO_ACCOUNT_SID", "")
        and _clean_env("TWILIO_AUTH_TOKEN", "")
        and _clean_env("TWILIO_FROM_NUMBER", "")
    )
    webhook_sms_ready = bool(_clean_env("SMS_WEBHOOK_URL", ""))
    return {
        "email": gmail_api_ready or resend_ready or smtp_ready,
        "sms": twilio_ready or webhook_sms_ready,
    }


def _sanitize_error_text(exc: BaseException, smtp_pass: str = "") -> str:
    parts = [type(exc).__name__]
    smtp_err = getattr(exc, "smtp_error", None)
    if isinstance(smtp_err, bytes):
        raw_text = smtp_err.decode("utf-8", errors="replace")
    elif smtp_err is not None:
        raw_text = str(smtp_err)
    else:
        raw_text = str(exc)

    cleaned = " ".join(raw_text.split())
    if smtp_pass:
        cleaned = cleaned.replace(smtp_pass, "[REDACTED]")
        b64_pw = base64.b64encode(smtp_pass.encode("utf-8")).decode("ascii")
        if b64_pw:
            cleaned = cleaned.replace(b64_pw, "[REDACTED]")
    if cleaned:
        parts.append(cleaned[:240])
    return ": ".join(parts)


def _connect_ipv4_first(host: str, port: int, timeout: Optional[float]) -> Tuple[socket.socket, str]:
    """Prefer IPv4 TCP sockets so hosts without IPv6 routing don't stall/fail with ENETUNREACH."""
    last_err: Optional[OSError] = None
    ipv4_entries = []
    try:
        ipv4_entries = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
    except OSError as exc:
        last_err = exc

    for af, socktype, proto, _canon, sa in ipv4_entries:
        sock = None
        try:
            sock = socket.socket(af, socktype, proto)
            if timeout is not None:
                sock.settimeout(timeout)
            sock.connect(sa)
            return sock, str(sa[0])
        except OSError as exc:
            last_err = exc
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

    # Fallback to system address resolution if IPv4 lookup yielded nothing or failed
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
        peer = sock.getpeername()
        return sock, str(peer[0]) if peer else "unknown"
    except OSError as exc:
        if last_err is not None and isinstance(exc, OSError):
            raise last_err from exc
        raise


class _IPv4SMTP(smtplib.SMTP):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.last_peer_ip = "unknown"
        super().__init__(*args, **kwargs)

    def _get_socket(self, host: str, port: int, timeout: Optional[float]) -> socket.socket:
        if timeout is not None and not timeout:
            raise ValueError("Non-blocking HTTP/SMTP timeout")
        sock, peer_ip = _connect_ipv4_first(host, port, timeout)
        self.last_peer_ip = peer_ip
        return sock


class _IPv4SMTP_SSL(smtplib.SMTP_SSL):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.last_peer_ip = "unknown"
        super().__init__(*args, **kwargs)

    def _get_socket(self, host: str, port: int, timeout: Optional[float]) -> socket.socket:
        if timeout is not None and not timeout:
            raise ValueError("Non-blocking HTTP/SMTP timeout")
        sock, peer_ip = _connect_ipv4_first(host, port, timeout)
        self.last_peer_ip = peer_ip
        try:
            return self.context.wrap_socket(sock, server_hostname=self._host)
        except Exception:
            try:
                sock.close()
            except OSError:
                pass
            raise


class _SmtpAttemptError(Exception):
    def __init__(
        self,
        stage: str,
        host: str,
        port: int,
        mode: str,
        peer_ip: str,
        original: BaseException,
    ) -> None:
        self.stage = stage
        self.host = host
        self.port = port
        self.mode = mode
        self.peer_ip = peer_ip
        self.original = original
        super().__init__(f"{stage} on {host}:{port} ({mode})")


def _attempt_smtp_delivery(
    host: str,
    port: int,
    use_ssl: bool,
    use_tls: bool,
    user: str,
    password: str,
    msg: EmailMessage,
    timeout: float = 10.0,
) -> Dict[str, Any]:
    context = ssl.create_default_context()
    mode = "SSL" if use_ssl else ("STARTTLS" if use_tls else "PLAIN")
    stage = "tcp_connect"
    peer_ip = "unknown"
    try:
        if use_ssl:
            with _IPv4SMTP_SSL(host, port, timeout=timeout, context=context) as server:
                peer_ip = server.last_peer_ip
                stage = "login"
                server.login(user, password)
                stage = "send_message"
                server.send_message(msg)
        else:
            with _IPv4SMTP(host, port, timeout=timeout) as server:
                peer_ip = server.last_peer_ip
                stage = "ehlo_initial"
                server.ehlo()
                if use_tls:
                    stage = "starttls"
                    server.starttls(context=context)
                    stage = "ehlo_tls"
                    server.ehlo()
                stage = "login"
                server.login(user, password)
                stage = "send_message"
                server.send_message(msg)
        return {"host": host, "port": port, "mode": mode, "peer_ip": peer_ip}
    except Exception as exc:
        raise _SmtpAttemptError(stage, host, port, mode, peer_ip, exc) from exc


def _send_via_smtp_with_diagnostics(
    cfg: Dict[str, Any],
    msg: EmailMessage,
    recipient_masked: str,
    purpose_label: str,
) -> Dict[str, Any]:
    host = cfg["host"]
    port = cfg["port"]
    use_ssl = cfg["use_ssl"]
    use_tls = cfg["use_tls"]
    user = cfg["user"]
    password = cfg["password"]

    attempts_plan = [(host, port, use_ssl, use_tls)]
    if host.lower() == "smtp.gmail.com":
        if port == 587 and not use_ssl:
            attempts_plan.append(("smtp.gmail.com", 465, True, False))
        elif port == 465:
            attempts_plan.append(("smtp.gmail.com", 587, False, True))

    failures = []
    for idx, (attempt_host, attempt_port, attempt_ssl, attempt_tls) in enumerate(attempts_plan):
        mode = "SSL" if attempt_ssl else ("STARTTLS" if attempt_tls else "PLAIN")
        logger.info(
            "SMTP delivery attempt %d/%d | purpose=%s recipient=%s host=%s port=%d mode=%s user=%s",
            idx + 1,
            len(attempts_plan),
            purpose_label,
            recipient_masked,
            attempt_host,
            attempt_port,
            mode,
            mask_contact("email", user),
        )
        try:
            result = _attempt_smtp_delivery(
                attempt_host, attempt_port, attempt_ssl, attempt_tls, user, password, msg
            )
            logger.info(
                "SMTP delivery succeeded | purpose=%s recipient=%s host=%s port=%d mode=%s peer_ip=%s",
                purpose_label,
                recipient_masked,
                result["host"],
                result["port"],
                result["mode"],
                result["peer_ip"],
            )
            return result
        except _SmtpAttemptError as err:
            orig = err.original
            safe_detail = _sanitize_error_text(orig, password)
            errno_val = getattr(orig, "errno", None)
            failures.append(
                {
                    "port": err.port,
                    "mode": err.mode,
                    "stage": err.stage,
                    "peer_ip": err.peer_ip,
                    "exc_type": type(orig).__name__,
                    "errno": errno_val,
                    "detail": safe_detail,
                }
            )

            # Never retry wrong credentials or refused recipient/sender
            if isinstance(orig, smtplib.SMTPAuthenticationError):
                logger.error(
                    "SMTP authentication failed | host=%s port=%d mode=%s stage=%s smtp_code=%s detail=%s",
                    err.host,
                    err.port,
                    err.mode,
                    err.stage,
                    getattr(orig, "smtp_code", 535),
                    safe_detail,
                )
                raise HTTPException(
                    status_code=502,
                    detail=(
                        "Gmail SMTP authentication failed. Verify SMTP_USER and ensure "
                        "SMTP_PASSWORD is a valid 16-character Google App Password without quotes."
                    ),
                ) from orig

            if isinstance(orig, (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused)):
                logger.error(
                    "SMTP address rejected | recipient=%s host=%s port=%d stage=%s detail=%s",
                    recipient_masked,
                    err.host,
                    err.port,
                    err.stage,
                    safe_detail,
                )
                raise HTTPException(
                    status_code=502,
                    detail=f"SMTP server rejected the sender or recipient email ({safe_detail}).",
                ) from orig

            logger.warning(
                "SMTP attempt failed | purpose=%s recipient=%s host=%s port=%d mode=%s stage=%s peer_ip=%s errno=%s detail=%s",
                purpose_label,
                recipient_masked,
                err.host,
                err.port,
                err.mode,
                err.stage,
                err.peer_ip,
                errno_val,
                safe_detail,
            )

    summary = "; ".join(
        f"port {f['port']} ({f['mode']}) at stage={f['stage']} [{f['detail']}]" for f in failures
    )
    logger.error(
        "SMTP delivery failed after %d attempt(s) | purpose=%s recipient=%s host=%s summary=%s",
        len(failures),
        purpose_label,
        recipient_masked,
        host,
        summary,
    )
    network_hint = ""
    if any(
        f["stage"] == "tcp_connect" or "Timeout" in f["exc_type"] or f["errno"] in (101, 110, 111, 113)
        for f in failures
    ):
        network_hint = (
            " Outbound SMTP connection failed or timed out — some cloud hosts block ports 587/465 "
            "or have IPv6 routing issues. Check Render logs for details or set RESEND_API_KEY (HTTPS port 443)."
        )
    raise HTTPException(
        status_code=502,
        detail=f"Failed to send verification email via SMTP ({summary}).{network_hint}",
    )


def _build_otp_email_message(
    from_addr: str,
    recipient_email: str,
    smtp_user: str,
    code: str,
    purpose_label: str,
) -> EmailMessage:
    subject = f"AgroTech AI — Your Verification OTP ({purpose_label})"
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = recipient_email
    plain_instructions = (
        "Enter this 6-digit OTP on the AgroTech AI verification screen to finish creating your farmer profile."
        if "Registration" in purpose_label
        else "Enter this 6-digit OTP on the AgroTech AI Reset Password screen to verify your identity and set a new password."
    )
    msg.set_content(
        f"Namaste from AgroTech AI,\n\n"
        f"{plain_instructions}\n\n"
        f"Your 6-digit verification OTP ({purpose_label}):\n\n"
        f"    {code}\n\n"
        f"Expires in: {OTP_TTL_SECONDS // 60} minutes (single-use only).\n\n"
        f"SECURITY WARNING: Never share this OTP with anyone. AgroTech AI will never ask for your OTP or password.\n\n"
        f"— AgroTech AI Security Team ({smtp_user})"
    )
    html_body = (
        f"<!DOCTYPE html><html><body style=\"margin:0;padding:24px 12px;background:#FFF9EF;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;\">"
        f"<div style=\"max-width:520px;margin:0 auto;background:#FFFFFF;border:1px solid #E2E0F2;border-radius:18px;overflow:hidden;box-shadow:0 12px 32px rgba(27,24,64,0.08);\">"
        f"<div style=\"background:linear-gradient(135deg,#1B1840 0%,#2E2A6B 100%);padding:22px 26px;color:#FFFFFF;\">"
        f"<table role=\"presentation\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\"><tr>"
        f"<td style=\"width:38px;height:38px;background:linear-gradient(135deg,#F4A81D,#E4572E);border-radius:10px;text-align:center;vertical-align:middle;font-size:20px;\">🌱</td>"
        f"<td style=\"padding-left:12px;\">"
        f"<div style=\"font-size:18px;font-weight:800;letter-spacing:-0.2px;color:#FFFFFF;\">AgroTech <span style=\"color:#FFC34F;\">AI</span></div>"
        f"<div style=\"font-size:11px;color:#D8D4FF;margin-top:2px;\">Smart Agricultural Intelligence Platform</div>"
        f"</td></tr></table></div>"
        f"<div style=\"padding:26px;background:#FFF9EF;color:#1B1840;\">"
        f"<p style=\"margin:0 0 8px;font-size:16px;font-weight:700;color:#1B1840;\">{purpose_label} Verification</p>"
        f"<p style=\"margin:0 0 20px;font-size:14px;line-height:1.55;color:#4C496E;\">{plain_instructions}</p>"
        f"<div style=\"background:#FFFFFF;border:2px solid #F4A81D;border-radius:14px;padding:18px 16px;text-align:center;\">"
        f"<div style=\"font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:1.5px;color:#6B6990;margin-bottom:8px;\">Your 6-Digit Verification OTP</div>"
        f"<div style=\"font-size:32px;font-weight:800;letter-spacing:10px;color:#1B1840;font-family:'Courier New',monospace;\">{code}</div>"
        f"<div style=\"margin-top:10px;display:inline-block;background:#FFF4DE;border:1px solid #F4A81D;color:#9A5B00;font-size:12px;font-weight:700;padding:4px 12px;border-radius:999px;\">"
        f"Expires in {OTP_TTL_SECONDS // 60} minutes · Single-use only</div></div>"
        f"<div style=\"margin-top:20px;background:#FCE8E7;border-left:4px solid #D64545;border-radius:8px;padding:12px 14px;font-size:12px;line-height:1.5;color:#7A1F1F;\">"
        f"<strong>Security Warning:</strong> Never share this OTP with anyone. AgroTech AI representatives will never call, text, or email asking for your verification code."
        f"</div></div>"
        f"<div style=\"padding:14px 26px;background:#FFFFFF;border-top:1px solid #E2E0F2;font-size:11px;color:#6B6990;text-align:center;\">"
        f"Sent by AgroTech AI · Official Notification ({smtp_user}). If you did not request this code, you can safely ignore this email."
        f"</div></div></body></html>"
    )
    msg.add_alternative(html_body, subtype="html")
    return msg


OFFICIAL_TEST_EMAIL = "agrotechai.official@gmail.com"


def _send_via_resend(
    resend_key: str,
    from_email: str,
    recipient_email: str,
    subject: str,
    text_body: str,
    purpose_label: str,
) -> Optional[str]:
    recipient_masked = mask_contact("email", recipient_email)
    logger.info(
        "Resend email delivery attempt | purpose=%s from=%s recipient=%s",
        purpose_label,
        from_email,
        recipient_masked,
    )
    try:
        with httpx.Client(timeout=15.0) as client:
            res = client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {resend_key}", "Content-Type": "application/json"},
                json={"from": from_email, "to": [recipient_email], "subject": subject, "text": text_body},
            )
        if 200 <= res.status_code < 300:
            email_id = None
            try:
                email_id = res.json().get("id")
            except Exception:
                pass
            logger.info(
                "Resend email delivered | purpose=%s recipient=%s status=%d id=%s",
                purpose_label,
                recipient_masked,
                res.status_code,
                email_id,
            )
            return email_id

        provider_detail = ""
        try:
            err_json = res.json()
            provider_detail = str(err_json.get("message") or err_json.get("name") or "").strip()[:200]
        except Exception:
            provider_detail = ""
        logger.error(
            "Resend email API rejected delivery | purpose=%s from=%s recipient=%s status=%d detail=%s",
            purpose_label,
            from_email,
            recipient_masked,
            res.status_code,
            provider_detail,
        )
        suffix = f": {provider_detail}" if provider_detail else "."
        raise HTTPException(
            status_code=502,
            detail=f"Email OTP provider (Resend) rejected delivery with status {res.status_code}{suffix}",
        )
    except httpx.HTTPError as exc:
        logger.error(
            "Resend email HTTP error | purpose=%s recipient=%s exc=%s",
            purpose_label,
            recipient_masked,
            type(exc).__name__,
        )
        raise HTTPException(status_code=502, detail=f"Could not reach Resend email API ({type(exc).__name__}).") from exc


def _send_real_email_otp(recipient_email: str, code: str, purpose_label: str) -> None:
    sync_backend_env()
    recipient_masked = mask_contact("email", recipient_email)

    # 1. Gmail API OAuth 2.0 (highest priority; HTTPS port 443)
    if is_gmail_api_configured():
        oauth_cfg = get_gmail_oauth_settings()
        sender_email = oauth_cfg["sender_email"]
        from_addr = f"AgroTech AI <{sender_email}>"
        msg = _build_otp_email_message(from_addr, recipient_email, sender_email, code, purpose_label)
        send_email_via_gmail_api(msg, purpose_label)
        return

    # 2. Resend HTTP API (fallback #1; HTTPS port 443)
    resend_key = _clean_env("RESEND_API_KEY", "")
    if resend_key:
        from_email = _clean_env("RESEND_FROM_EMAIL", "") or "AgroTech AI <onboarding@resend.dev>"
        subject = f"AgroTech AI — Your Verification OTP ({purpose_label})"
        body = (
            f"Namaste,\n\n"
            f"Your AgroTech AI verification code for {purpose_label} is:\n\n"
            f"    {code}\n\n"
            f"This OTP is valid for {OTP_TTL_SECONDS // 60} minutes. "
            f"Do not share this code with anyone.\n\n"
            f"— AgroTech AI Security Team"
        )
        _send_via_resend(resend_key, from_email, recipient_email, subject, body, purpose_label)
        return

    # 3. SMTP (fallback #2; Gmail App Password port 587 STARTTLS, with 465 SSL fallback)
    cfg = _read_smtp_config()
    if not (cfg["host"] and cfg["user"] and cfg["password"]):
        logger.error(
            "Email OTP delivery requested but no email provider is configured | gmail_api=%s resend=%s smtp_host=%s smtp_user=%s smtp_pass=%s",
            False,
            False,
            bool(cfg["host"]),
            bool(cfg["user"]),
            bool(cfg["password"]),
        )
        raise HTTPException(
            status_code=503,
            detail=(
                "Email OTP delivery is not configured on the server. "
                "Configure Gmail API OAuth (GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET, GMAIL_REFRESH_TOKEN), "
                "RESEND_API_KEY, or SMTP credentials."
            ),
        )

    msg = _build_otp_email_message(cfg["from_addr"], recipient_email, cfg["user"], code, purpose_label)
    _send_via_smtp_with_diagnostics(cfg, msg, recipient_masked, purpose_label)


def _send_gmail_api_diagnostic(now: int, target_email: str, masked: str) -> Dict[str, Any]:
    oauth_cfg = get_gmail_oauth_settings()
    sender_email = oauth_cfg["sender_email"]
    from_addr = f"AgroTech AI <{sender_email}>"
    msg = EmailMessage()
    msg["Subject"] = "AgroTech AI — Official Gmail API OAuth Diagnostic Test"
    msg["From"] = from_addr
    msg["To"] = target_email
    msg.set_content(
        f"AgroTech AI Gmail API OAuth Diagnostic Test succeeded at unix timestamp {now}.\n"
        f"Sender: {sender_email}\n"
        f"No OTP, access token, refresh token, or client secret is included in this diagnostic message."
    )
    msg_id = send_email_via_gmail_api(msg, "Gmail API Diagnostic Test")
    return {
        "status": "ok",
        "provider": "gmail_api",
        "from_email": from_addr,
        "target": masked,
        "message_id": msg_id,
        "message": f"Diagnostic test email delivered via Gmail API from {sender_email} to {masked}.",
    }


def run_gmail_api_diagnostic_test(data_dir: Path) -> Dict[str, Any]:
    """
    Safe diagnostic test endpoint helper for Gmail API OAuth: sends strictly to
    agrotechai.official@gmail.com with a 60s cooldown and zero secret exposure.
    """
    sync_backend_env()
    if not is_gmail_api_configured():
        raise HTTPException(
            status_code=503,
            detail=(
                "Gmail API OAuth is not configured on the server. Set GMAIL_CLIENT_ID, "
                "GMAIL_CLIENT_SECRET, and GMAIL_REFRESH_TOKEN (or complete /api/auth/gmail/authorize)."
            ),
        )

    now = int(time.time())
    diag_key = "diagnostic:email:self"
    use_db = is_database_configured()
    if use_db:
        with session_scope() as session:
            existing_row = session.get(OtpRecordModel, diag_key)
            last_sent = int(existing_row.last_sent_at_ts) if existing_row else 0
    else:
        challenges_path = data_dir / "otp_challenges.json"
        store = _load_json_store(challenges_path)
        existing = store.get(diag_key) or {}
        last_sent = int(existing.get("last_sent_at", 0))

    if now - last_sent < OTP_COOLDOWN_SECONDS:
        wait_s = OTP_COOLDOWN_SECONDS - (now - last_sent)
        raise HTTPException(
            status_code=429,
            detail=f"Email diagnostic test is rate-limited. Wait {wait_s} seconds before testing again.",
        )

    target_email = OFFICIAL_TEST_EMAIL
    masked = mask_contact("email", target_email)
    result = _send_gmail_api_diagnostic(now, target_email, masked)
    _stamp_diagnostic_send(data_dir, diag_key, now, use_db)
    return result


def _stamp_diagnostic_send(data_dir: Path, diag_key: str, now: int, use_db: bool) -> None:
    if use_db:
        with session_scope() as session:
            row = session.get(OtpRecordModel, diag_key)
            if row:
                row.last_sent_at_ts = now
                row.expires_at_ts = now + OTP_TTL_SECONDS
            else:
                session.add(
                    OtpRecordModel(
                        challenge_key=diag_key,
                        challenge_id=uuid.uuid4().hex,
                        purpose="diagnostic",
                        channel="email",
                        target=OFFICIAL_TEST_EMAIL,
                        salt="",
                        otp_hash="",
                        attempts=0,
                        verified=True,
                        consumed=True,
                        created_at_ts=now,
                        last_sent_at_ts=now,
                        expires_at_ts=now + OTP_TTL_SECONDS,
                        send_history_json=[now],
                    )
                )
        return

    challenges_path = data_dir / "otp_challenges.json"
    store = _load_json_store(challenges_path)
    store[diag_key] = {
        "purpose": "diagnostic",
        "channel": "email",
        "created_at": now,
        "last_sent_at": now,
    }
    _atomic_write_json(challenges_path, store)


def run_smtp_delivery_test(data_dir: Path) -> Dict[str, Any]:
    """
    Safe diagnostic test endpoint helper: sends a non-OTP connectivity test message
    strictly to agrotechai.official@gmail.com in provider priority order:
    Gmail API -> Resend -> SMTP, with a 60s cooldown.
    """
    sync_backend_env()
    target_email = OFFICIAL_TEST_EMAIL
    masked = mask_contact("email", target_email)

    now = int(time.time())
    diag_key = "diagnostic:email:self"
    use_db = is_database_configured()
    if use_db:
        with session_scope() as session:
            existing_row = session.get(OtpRecordModel, diag_key)
            last_sent = int(existing_row.last_sent_at_ts) if existing_row else 0
    else:
        challenges_path = data_dir / "otp_challenges.json"
        store = _load_json_store(challenges_path)
        existing = store.get(diag_key) or {}
        last_sent = int(existing.get("last_sent_at", 0))

    if now - last_sent < OTP_COOLDOWN_SECONDS:
        wait_s = OTP_COOLDOWN_SECONDS - (now - last_sent)
        raise HTTPException(
            status_code=429,
            detail=f"Email diagnostic test is rate-limited. Wait {wait_s} seconds before testing again.",
        )

    if is_gmail_api_configured():
        result = _send_gmail_api_diagnostic(now, target_email, masked)
        _stamp_diagnostic_send(data_dir, diag_key, now, use_db)
        return result

    resend_key = _clean_env("RESEND_API_KEY", "")
    if resend_key:
        from_email = _clean_env("RESEND_FROM_EMAIL", "") or "AgroTech AI <onboarding@resend.dev>"
        subject = "AgroTech AI — Official Resend Email Diagnostic Test"
        body = (
            f"AgroTech AI Resend Diagnostic Test succeeded at unix timestamp {now}.\n"
            f"Sender: {from_email}\n"
            f"No OTP or sensitive credential data is included in this diagnostic message."
        )
        email_id = _send_via_resend(resend_key, from_email, target_email, subject, body, "Resend Diagnostic Test")
        _stamp_diagnostic_send(data_dir, diag_key, now, use_db)
        return {
            "status": "ok",
            "provider": "resend",
            "from_email": from_email,
            "target": masked,
            "message_id": email_id,
            "message": f"Diagnostic test email delivered via Resend from {from_email} to {masked}.",
        }

    cfg = _read_smtp_config()
    if not (cfg["host"] and cfg["user"] and cfg["password"]):
        raise HTTPException(
            status_code=503,
            detail=(
                "Email delivery is not configured. Configure Gmail API OAuth, RESEND_API_KEY, "
                "or SMTP_HOST, SMTP_PORT, SMTP_USER, and SMTP_PASSWORD on the server."
            ),
        )

    msg = EmailMessage()
    msg["Subject"] = "AgroTech AI — Official Gmail SMTP Diagnostic Test"
    msg["From"] = cfg["from_addr"]
    msg["To"] = target_email
    msg.set_content(
        f"AgroTech AI SMTP Diagnostic Test succeeded at unix timestamp {now}.\n"
        f"Configured host: {cfg['host']} (port {cfg['port']}, STARTTLS={cfg['use_tls']}, SSL={cfg['use_ssl']}).\n"
        f"No OTP or sensitive credential data is included in this diagnostic message."
    )

    delivery = _send_via_smtp_with_diagnostics(cfg, msg, masked, "SMTP Diagnostic Test")
    _stamp_diagnostic_send(data_dir, diag_key, now, use_db)

    return {
        "status": "ok",
        "provider": "smtp",
        "from_email": cfg["from_addr"],
        "target": masked,
        "host": delivery["host"],
        "configured_port": cfg["port"],
        "port_used": delivery["port"],
        "mode_used": delivery["mode"],
        "peer_ip": delivery["peer_ip"],
        "message": f"Diagnostic test email delivered via {delivery['mode']} (port {delivery['port']}) to {masked}.",
    }


def normalize_indian_mobile(raw_mobile: str) -> str:
    """Normalize Indian mobile input (+91, 91, 0 prefix, spaces/dashes) to 10-digit number."""
    digits = "".join(ch for ch in (raw_mobile or "") if ch.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits


def _send_real_sms_otp(mobile_input: str, code: str, purpose_label: str) -> None:
    sync_backend_env()
    mobile_10 = normalize_indian_mobile(mobile_input)
    if len(mobile_10) != 10 or mobile_10[0] not in "6789":
        raise HTTPException(
            status_code=422,
            detail="Enter a valid 10-digit Indian mobile number starting with 6, 7, 8, or 9.",
        )

    country_prefix = os.getenv("SMS_COUNTRY_CODE", "+91").strip() or "+91"
    if not country_prefix.startswith("+"):
        country_prefix = f"+{country_prefix}"
    e164_phone = f"{country_prefix}{mobile_10}"
    sms_text = f"AgroTech AI OTP for {purpose_label}: {code}. Valid for {OTP_TTL_SECONDS // 60} mins. Do not share."

    # 1. Twilio REST API
    tw_sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
    tw_token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    tw_from = os.getenv("TWILIO_FROM_NUMBER", "").strip()
    if tw_sid and tw_token and tw_from:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{tw_sid}/Messages.json"
        try:
            with httpx.Client(timeout=15.0) as client:
                res = client.post(
                    url,
                    auth=(tw_sid, tw_token),
                    data={"To": e164_phone, "From": tw_from, "Body": sms_text},
                )
            if 200 <= res.status_code < 300:
                return
            err_msg = "SMS OTP provider rejected the delivery request."
            try:
                body = res.json()
                t_code = body.get("code")
                if t_code == 20003:
                    err_msg = "Twilio authentication failed. Verify TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN on the server."
                elif t_code == 21608:
                    err_msg = "Twilio trial account limitation: verify this destination mobile number in Twilio Verified Caller IDs or upgrade your Twilio account."
                elif t_code in (21211, 21614):
                    err_msg = f"Twilio could not deliver SMS to {mask_contact('mobile', mobile_10)}. Check mobile format (+91)."
                elif t_code == 21606:
                    err_msg = "Invalid TWILIO_FROM_NUMBER configured on the server."
                elif body.get("message"):
                    err_msg = f"Twilio SMS error: {body['message']}"
            except Exception:
                pass
            raise HTTPException(status_code=502, detail=err_msg)
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail="Could not reach Twilio SMS provider.") from exc

    # 2. Generic SMS Gateway Webhook (MSG91 / Fast2SMS / custom)
    webhook_url = os.getenv("SMS_WEBHOOK_URL", "").strip()
    if webhook_url:
        headers = {"Content-Type": "application/json"}
        sms_key = os.getenv("SMS_API_KEY", "").strip()
        if sms_key:
            headers["Authorization"] = f"Bearer {sms_key}"
        try:
            with httpx.Client(timeout=15.0) as client:
                res = client.post(
                    webhook_url,
                    headers=headers,
                    json={"to": e164_phone, "mobile": mobile_10, "otp": code, "message": sms_text},
                )
            if 200 <= res.status_code < 300:
                return
            raise HTTPException(status_code=502, detail="SMS gateway rejected the OTP request.")
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail="Could not reach SMS gateway webhook.") from exc

    raise HTTPException(
        status_code=503,
        detail=(
            "SMS OTP delivery is not configured on the server. "
            "Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER (or SMS_WEBHOOK_URL) in backend/.env."
        ),
    )


def _otp_row_to_dict(row: OtpRecordModel) -> Dict[str, Any]:
    return {
        "challenge_id": row.challenge_id,
        "purpose": row.purpose,
        "channel": row.channel,
        "target": row.target,
        "salt": row.salt,
        "otp_hash": row.otp_hash,
        "attempts": int(row.attempts or 0),
        "verified": bool(row.verified),
        "consumed": bool(row.consumed),
        "created_at": int(row.created_at_ts or 0),
        "last_sent_at": int(row.last_sent_at_ts or 0),
        "expires_at": int(row.expires_at_ts or 0),
        "send_history": list(row.send_history_json or []),
    }


def create_and_send_otp(
    data_dir: Path,
    secret_key: bytes,
    purpose: Literal["register", "reset"],
    channel: Literal["email", "mobile"],
    target: str,
) -> Dict[str, Any]:
    """Generate, hash, rate-limit, persist, and dispatch a real OTP via email or SMS."""
    now = int(time.time())
    key = f"{purpose}:{channel}:{target.lower()}"
    use_db = is_database_configured()

    if use_db:
        with session_scope() as session:
            session.execute(delete(OtpRecordModel).where(OtpRecordModel.created_at_ts < now - 7200))
            row = session.get(OtpRecordModel, key)
            existing = _otp_row_to_dict(row) if row else {}
    else:
        challenges_path = data_dir / "otp_challenges.json"
        store = _load_json_store(challenges_path)
        cleaned = {k: v for k, v in store.items() if now - int(v.get("created_at", 0)) < 7200}
        existing = cleaned.get(key) or {}

    last_sent = int(existing.get("last_sent_at", 0))
    if now - last_sent < OTP_COOLDOWN_SECONDS:
        wait_s = OTP_COOLDOWN_SECONDS - (now - last_sent)
        raise HTTPException(
            status_code=429,
            detail=f"Please wait {wait_s} seconds before requesting another OTP.",
        )

    history = [int(ts) for ts in existing.get("send_history", []) if now - int(ts) < 3600]
    if len(history) >= OTP_MAX_PER_HOUR:
        raise HTTPException(
            status_code=429,
            detail="Too many OTP requests for this contact. Please try again in an hour.",
        )

    code = f"{secrets.randbelow(1_000_000):06d}"
    salt = secrets.token_hex(16)
    otp_hash = _hash_otp(secret_key, purpose, target, salt, code)
    challenge_id = uuid.uuid4().hex

    purpose_label = "Account Registration" if purpose == "register" else "Password Reset"
    if channel == "email":
        _send_real_email_otp(target, code, purpose_label)
    else:
        _send_real_sms_otp(target, code, purpose_label)

    # Persist only AFTER external provider accepts delivery
    history.append(now)
    record_payload = {
        "challenge_id": challenge_id,
        "purpose": purpose,
        "channel": channel,
        "target": target.lower(),
        "salt": salt,
        "otp_hash": otp_hash,
        "attempts": 0,
        "verified": False,
        "consumed": False,
        "created_at": now,
        "last_sent_at": now,
        "expires_at": now + OTP_TTL_SECONDS,
        "send_history": history,
    }
    if use_db:
        with session_scope() as session:
            row = session.get(OtpRecordModel, key)
            if row:
                row.challenge_id = challenge_id
                row.purpose = purpose
                row.channel = channel
                row.target = target.lower()
                row.salt = salt
                row.otp_hash = otp_hash
                row.attempts = 0
                row.verified = False
                row.consumed = False
                row.created_at_ts = now
                row.last_sent_at_ts = now
                row.expires_at_ts = now + OTP_TTL_SECONDS
                row.send_history_json = history
            else:
                session.add(
                    OtpRecordModel(
                        challenge_key=key,
                        challenge_id=challenge_id,
                        purpose=purpose,
                        channel=channel,
                        target=target.lower(),
                        salt=salt,
                        otp_hash=otp_hash,
                        attempts=0,
                        verified=False,
                        consumed=False,
                        created_at_ts=now,
                        last_sent_at_ts=now,
                        expires_at_ts=now + OTP_TTL_SECONDS,
                        send_history_json=history,
                    )
                )
    else:
        cleaned[key] = record_payload
        _atomic_write_json(challenges_path, cleaned)

    masked = mask_contact(channel, target)
    return {
        "status": "otp_sent",
        "channel": channel,
        "masked_target": masked,
        "expires_in_seconds": OTP_TTL_SECONDS,
        "cooldown_seconds": OTP_COOLDOWN_SECONDS,
        "message": (
            f"If an account exists for {masked}, a 6-digit verification OTP has been sent."
            if purpose == "reset"
            else f"A 6-digit verification OTP has been sent to {masked}."
        ),
    }


def build_generic_reset_otp_response(channel: Literal["email", "mobile"], target: str) -> Dict[str, Any]:
    """Return identical non-enumerating response when forgot-password is requested for an unknown account."""
    masked = mask_contact(channel, target)
    logger.info(
        "Forgot-password OTP skipped external send (no registered farmer matched in data store) | channel=%s target=%s",
        channel,
        masked,
    )
    return {
        "status": "otp_sent",
        "channel": channel,
        "resolved_channel": channel,
        "masked_target": masked,
        "expires_in_seconds": OTP_TTL_SECONDS,
        "cooldown_seconds": OTP_COOLDOWN_SECONDS,
        "message": f"If an account exists for {masked}, a 6-digit verification OTP has been sent.",
    }


def verify_otp_challenge(
    data_dir: Path,
    secret_key: bytes,
    purpose: Literal["register", "reset"],
    channel: Literal["email", "mobile"],
    target: str,
    otp_code: str,
    consume_immediately: bool = False,
) -> Dict[str, Any]:
    """Verify submitted OTP safely using constant-time HMAC comparison & attempt tracking."""
    key = f"{purpose}:{channel}:{target.lower()}"
    use_db = is_database_configured()
    now = int(time.time())

    if use_db:
        # Check and update attempt state in an explicit transaction so attempt increments commit cleanly.
        mismatch_remaining: Optional[int] = None
        verified_record: Optional[Dict[str, Any]] = None
        with session_scope() as session:
            row = session.get(OtpRecordModel, key)
            if not row or row.consumed:
                raise HTTPException(status_code=400, detail="No active OTP found. Please request a new verification code.")
            if now > int(row.expires_at_ts or 0):
                raise HTTPException(status_code=400, detail="Your OTP has expired. Please click Resend OTP.")
            attempts = int(row.attempts or 0)
            if attempts >= OTP_MAX_ATTEMPTS:
                raise HTTPException(status_code=429, detail="Maximum incorrect OTP attempts reached. Please wait and request a new OTP.")

            submitted = re_digits_only(otp_code)
            if len(submitted) != 6:
                raise HTTPException(status_code=422, detail="Enter the 6-digit numeric OTP.")

            expected_hash = row.otp_hash or ""
            actual_hash = _hash_otp(secret_key, purpose, target, row.salt or "", submitted)
            if not hmac.compare_digest(actual_hash, expected_hash):
                attempts += 1
                row.attempts = attempts
                if attempts >= OTP_MAX_ATTEMPTS:
                    row.consumed = True
                mismatch_remaining = max(0, OTP_MAX_ATTEMPTS - attempts)
            else:
                row.verified = True
                if consume_immediately:
                    row.consumed = True
                verified_record = _otp_row_to_dict(row)

        if mismatch_remaining is not None:
            if mismatch_remaining == 0:
                raise HTTPException(status_code=429, detail="Too many incorrect OTP attempts. Please request a new OTP.")
            raise HTTPException(status_code=400, detail=f"Incorrect OTP. {mismatch_remaining} attempt(s) remaining.")
        return verified_record or {}

    challenges_path = data_dir / "otp_challenges.json"
    store = _load_json_store(challenges_path)
    record = store.get(key)

    if not record or record.get("consumed"):
        raise HTTPException(status_code=400, detail="No active OTP found. Please request a new verification code.")

    if now > int(record.get("expires_at", 0)):
        raise HTTPException(status_code=400, detail="Your OTP has expired. Please click Resend OTP.")

    attempts = int(record.get("attempts", 0))
    if attempts >= OTP_MAX_ATTEMPTS:
        raise HTTPException(status_code=429, detail="Maximum incorrect OTP attempts reached. Please wait and request a new OTP.")

    submitted = re_digits_only(otp_code)
    if len(submitted) != 6:
        raise HTTPException(status_code=422, detail="Enter the 6-digit numeric OTP.")

    expected_hash = record.get("otp_hash", "")
    actual_hash = _hash_otp(secret_key, purpose, target, record.get("salt", ""), submitted)

    if not hmac.compare_digest(actual_hash, expected_hash):
        attempts += 1
        record["attempts"] = attempts
        if attempts >= OTP_MAX_ATTEMPTS:
            record["consumed"] = True
        store[key] = record
        _atomic_write_json(challenges_path, store)
        remaining = max(0, OTP_MAX_ATTEMPTS - attempts)
        if remaining == 0:
            raise HTTPException(status_code=429, detail="Too many incorrect OTP attempts. Please request a new OTP.")
        raise HTTPException(status_code=400, detail=f"Incorrect OTP. {remaining} attempt(s) remaining.")

    record["verified"] = True
    if consume_immediately:
        record["consumed"] = True
    store[key] = record
    _atomic_write_json(challenges_path, store)
    return record


def re_digits_only(val: str) -> str:
    return "".join(ch for ch in (val or "") if ch.isdigit())


def issue_reset_token(secret_key: bytes, email: str, challenge_id: str) -> str:
    encoded_email = base64.urlsafe_b64encode(email.lower().encode("utf-8")).decode("ascii").rstrip("=")
    expires_at = str(int(time.time()) + RESET_TOKEN_TTL_SECONDS)
    payload = f"rst1.{encoded_email}.{challenge_id}.{expires_at}"
    sig = base64.urlsafe_b64encode(hmac.new(secret_key, payload.encode("ascii"), hashlib.sha256).digest()).decode("ascii").rstrip("=")
    return f"{payload}.{sig}"


def verify_and_consume_reset_token(
    data_dir: Path,
    secret_key: bytes,
    token: str,
) -> str:
    """Validate short-lived reset token and ensure its OTP challenge hasn't already been consumed."""
    try:
        ver, email_b64, challenge_id, exp_s, supplied_sig = token.split(".", 4)
        if ver != "rst1" or int(exp_s) <= int(time.time()):
            raise HTTPException(status_code=400, detail="Password reset session expired. Please verify OTP again.")
        payload = f"{ver}.{email_b64}.{challenge_id}.{exp_s}"
        expected_sig = base64.urlsafe_b64encode(
            hmac.new(secret_key, payload.encode("ascii"), hashlib.sha256).digest()
        ).decode("ascii").rstrip("=")
        if not hmac.compare_digest(supplied_sig, expected_sig):
            raise HTTPException(status_code=400, detail="Invalid password reset token.")
        padded = email_b64 + "=" * (-len(email_b64) % 4)
        email = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8").lower()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid password reset token.") from exc

    if is_database_configured():
        with session_scope() as session:
            row = session.execute(
                select(OtpRecordModel).where(
                    OtpRecordModel.challenge_id == challenge_id,
                    OtpRecordModel.purpose == "reset",
                )
            ).scalar_one_or_none()
            if not row:
                raise HTTPException(status_code=400, detail="Verification session not found. Please start password reset again.")
            if not row.verified or row.consumed:
                raise HTTPException(status_code=400, detail="This OTP reset session has already been used or invalidated.")
            row.consumed = True
        return email

    challenges_path = data_dir / "otp_challenges.json"
    store = _load_json_store(challenges_path)
    matched_key = None
    for k, rec in store.items():
        if rec.get("challenge_id") == challenge_id and rec.get("purpose") == "reset":
            matched_key = k
            if not rec.get("verified") or rec.get("consumed"):
                raise HTTPException(status_code=400, detail="This OTP reset session has already been used or invalidated.")
            break
    if not matched_key:
        raise HTTPException(status_code=400, detail="Verification session not found. Please start password reset again.")

    store[matched_key]["consumed"] = True
    _atomic_write_json(challenges_path, store)
    return email


def save_pending_registration(data_dir: Path, email_key: str, pending_payload: Dict[str, Any]) -> None:
    now = int(time.time())
    if is_database_configured():
        mobile_val = normalize_indian_mobile(str(pending_payload.get("mobile") or "")) or None
        payload = {**pending_payload, "created_at": now}
        with session_scope() as session:
            session.execute(delete(PendingRegistrationModel).where(PendingRegistrationModel.created_at_ts < now - 3600))
            row = session.get(PendingRegistrationModel, email_key.strip().lower())
            if row:
                row.mobile = mobile_val
                row.payload_json = payload
                row.created_at_ts = now
            else:
                session.add(
                    PendingRegistrationModel(
                        email=email_key.strip().lower(),
                        mobile=mobile_val,
                        payload_json=payload,
                        created_at_ts=now,
                    )
                )
        return

    path = data_dir / "pending_registrations.json"
    store = _load_json_store(path)
    store = {k: v for k, v in store.items() if now - int(v.get("created_at", 0)) < 3600}
    store[email_key] = {**pending_payload, "created_at": now}
    _atomic_write_json(path, store)


def pop_pending_registration(data_dir: Path, identifier: str) -> Optional[Dict[str, Any]]:
    ident = identifier.strip().lower()
    if is_database_configured():
        norm_mob = normalize_indian_mobile(ident)
        with session_scope() as session:
            row = session.execute(
                select(PendingRegistrationModel).where(
                    (PendingRegistrationModel.email == ident)
                    | (PendingRegistrationModel.mobile == ident)
                    | (PendingRegistrationModel.mobile == norm_mob)
                )
            ).scalar_one_or_none()
            if not row:
                return None
            payload = dict(row.payload_json or {})
            session.delete(row)
            return payload

    path = data_dir / "pending_registrations.json"
    store = _load_json_store(path)
    found_key = None
    found_val = None
    for k, v in store.items():
        if k == ident or v.get("email") == ident or v.get("mobile") == ident:
            found_key = k
            found_val = v
            break
    if found_key:
        store.pop(found_key, None)
        _atomic_write_json(path, store)
    return found_val


def peek_pending_registration(data_dir: Path, identifier: str) -> Optional[Dict[str, Any]]:
    ident = identifier.strip().lower()
    if is_database_configured():
        norm_mob = normalize_indian_mobile(ident)
        with session_scope() as session:
            row = session.execute(
                select(PendingRegistrationModel).where(
                    (PendingRegistrationModel.email == ident)
                    | (PendingRegistrationModel.mobile == ident)
                    | (PendingRegistrationModel.mobile == norm_mob)
                )
            ).scalar_one_or_none()
            return dict(row.payload_json or {}) if row else None

    path = data_dir / "pending_registrations.json"
    store = _load_json_store(path)
    for k, v in store.items():
        if k == ident or v.get("email") == ident or v.get("mobile") == ident:
            return v
    return None
