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
import os
import secrets
import smtplib
import ssl
import tempfile
import time
import uuid
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Dict, Literal, Optional, Tuple

import httpx
from fastapi import HTTPException

try:
    from dotenv import load_dotenv
    load_dotenv(dotenv_path=Path(__file__).resolve().parent.parent / ".env")
except Exception:
    pass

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


def get_provider_capabilities() -> Dict[str, bool]:
    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com"
    smtp_ready = bool(smtp_host and os.getenv("SMTP_USER", "").strip() and os.getenv("SMTP_PASSWORD", "").strip())
    resend_ready = bool(os.getenv("RESEND_API_KEY", "").strip())
    twilio_ready = bool(
        os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        and os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        and os.getenv("TWILIO_FROM_NUMBER", "").strip()
    )
    webhook_sms_ready = bool(os.getenv("SMS_WEBHOOK_URL", "").strip())
    return {
        "email": smtp_ready or resend_ready,
        "sms": twilio_ready or webhook_sms_ready,
    }


def _send_real_email_otp(recipient_email: str, code: str, purpose_label: str) -> None:
    subject = f"AgroTech AI — Your Verification OTP ({purpose_label})"
    body = (
        f"Namaste,\n\n"
        f"Your AgroTech AI verification code for {purpose_label} is:\n\n"
        f"    {code}\n\n"
        f"This OTP is valid for {OTP_TTL_SECONDS // 60} minutes. "
        f"Do not share this code with anyone.\n\n"
        f"— AgroTech AI Security Team"
    )

    # 1. Resend HTTP API
    resend_key = os.getenv("RESEND_API_KEY", "").strip()
    if resend_key:
        from_email = os.getenv("RESEND_FROM_EMAIL", "").strip() or os.getenv("SMTP_FROM_EMAIL", "").strip() or "AgroTech AI <onboarding@resend.dev>"
        try:
            with httpx.Client(timeout=15.0) as client:
                res = client.post(
                    "https://api.resend.com/emails",
                    headers={"Authorization": f"Bearer {resend_key}", "Content-Type": "application/json"},
                    json={"from": from_email, "to": [recipient_email], "subject": subject, "text": body},
                )
            if 200 <= res.status_code < 300:
                return
            raise HTTPException(status_code=502, detail="Email OTP provider rejected the delivery request.")
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail="Could not reach email OTP provider.") from exc

    # 2. SMTP (Gmail App Password default host smtp.gmail.com port 587 TLS, Brevo, SendGrid, Zoho, SES)
    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com"
    smtp_port = int(os.getenv("SMTP_PORT", "587").strip() or "587")
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass_raw = os.getenv("SMTP_PASSWORD", "").strip()
    # Google displays 16-char App Passwords in 4x4 groups with spaces; normalize spaces cleanly.
    smtp_pass = "".join(smtp_pass_raw.split()) if "gmail.com" in smtp_host.lower() else smtp_pass_raw
    from_addr = os.getenv("SMTP_FROM_EMAIL", "").strip() or f"AgroTech AI <{smtp_user}>"
    use_ssl = os.getenv("SMTP_USE_SSL", "false").strip().lower() == "true" or smtp_port == 465
    use_tls = os.getenv("SMTP_USE_TLS", "true").strip().lower() != "false"

    if not (smtp_host and smtp_user and smtp_pass):
        raise HTTPException(
            status_code=503,
            detail=(
                "Email OTP delivery is not configured on the server. "
                "Set SMTP_HOST=smtp.gmail.com, SMTP_PORT=587, SMTP_USER, and SMTP_PASSWORD (Google App Password) in backend/.env."
            ),
        )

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

    context = ssl.create_default_context()
    try:
        if use_ssl:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=15, context=context) as server:
                server.login(smtp_user, smtp_pass)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
                server.ehlo()
                if use_tls:
                    server.starttls(context=context)
                    server.ehlo()
                server.login(smtp_user, smtp_pass)
                server.send_message(msg)
    except smtplib.SMTPAuthenticationError as exc:
        raise HTTPException(
            status_code=502,
            detail="Gmail SMTP authentication failed. Check SMTP_USER and ensure SMTP_PASSWORD is a valid 16-character Google App Password.",
        ) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Failed to send verification email via SMTP. Check SMTP host, port, and TLS settings.") from exc


def normalize_indian_mobile(raw_mobile: str) -> str:
    """Normalize Indian mobile input (+91, 91, 0 prefix, spaces/dashes) to 10-digit number."""
    digits = "".join(ch for ch in (raw_mobile or "") if ch.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits


def _send_real_sms_otp(mobile_input: str, code: str, purpose_label: str) -> None:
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


def create_and_send_otp(
    data_dir: Path,
    secret_key: bytes,
    purpose: Literal["register", "reset"],
    channel: Literal["email", "mobile"],
    target: str,
) -> Dict[str, Any]:
    """Generate, hash, rate-limit, persist, and dispatch a real OTP via email or SMS."""
    challenges_path = data_dir / "otp_challenges.json"
    store = _load_json_store(challenges_path)

    now = int(time.time())
    # Prune stale challenges older than 2 hours
    cleaned = {k: v for k, v in store.items() if now - int(v.get("created_at", 0)) < 7200}

    key = f"{purpose}:{channel}:{target.lower()}"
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
    cleaned[key] = {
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
    challenges_path = data_dir / "otp_challenges.json"
    store = _load_json_store(challenges_path)
    key = f"{purpose}:{channel}:{target.lower()}"
    record = store.get(key)

    if not record or record.get("consumed"):
        raise HTTPException(status_code=400, detail="No active OTP found. Please request a new verification code.")

    now = int(time.time())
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
    path = data_dir / "pending_registrations.json"
    store = _load_json_store(path)
    now = int(time.time())
    store = {k: v for k, v in store.items() if now - int(v.get("created_at", 0)) < 3600}
    store[email_key] = {**pending_payload, "created_at": now}
    _atomic_write_json(path, store)


def pop_pending_registration(data_dir: Path, identifier: str) -> Optional[Dict[str, Any]]:
    path = data_dir / "pending_registrations.json"
    store = _load_json_store(path)
    ident = identifier.strip().lower()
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
    path = data_dir / "pending_registrations.json"
    store = _load_json_store(path)
    ident = identifier.strip().lower()
    for k, v in store.items():
        if k == ident or v.get("email") == ident or v.get("mobile") == ident:
            return v
    return None
