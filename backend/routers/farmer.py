import base64
import hashlib
import hmac
import html as html_lib
import json
import os
import re
import secrets
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Dict, Any, List, Literal
from fastapi import APIRouter, HTTPException, Header
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from database import is_database_configured
from services.farmer_db import (
    db_add_crop_recommendation,
    db_add_farm_report,
    db_add_farming_record,
    db_create_farmer,
    db_ensure_not_duplicate,
    db_find_farmer,
    db_update_farmer_password,
    db_update_farmer_profile,
)
from services.gmail_oauth_service import (
    build_gmail_authorize_url,
    exchange_gmail_oauth_callback,
    get_cached_bootstrap_refresh_token,
    get_gmail_oauth_public_status,
    verify_admin_secret,
)
from services.otp_service import (
    build_generic_reset_otp_response,
    create_and_send_otp,
    get_provider_capabilities,
    issue_reset_token,
    peek_pending_registration,
    pop_pending_registration,
    run_gmail_api_diagnostic_test,
    run_smtp_delivery_test,
    save_pending_registration,
    verify_and_consume_reset_token,
    verify_otp_challenge,
)

router = APIRouter(prefix="/api", tags=["farmer"])

PROJECT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PROJECT_FARMERS_FILE = PROJECT_DATA_DIR / "farmers.json"
DEFAULT_DATA_DIR = Path.home() / "Documents" / "Codex" / "AgroTech AI Data"
if os.getenv("AGROTECH_DATA_DIR"):
    DATA_DIR = Path(os.environ["AGROTECH_DATA_DIR"]).expanduser()
elif os.access(PROJECT_DATA_DIR, os.W_OK):
    DATA_DIR = PROJECT_DATA_DIR
else:
    # Codex may run a project from a read-only checkout. Keep app data in the
    # user's writable Documents/Codex area so signups still persist locally.
    DATA_DIR = DEFAULT_DATA_DIR
DATA_DIR.mkdir(parents=True, exist_ok=True)
FARMERS_FILE = DATA_DIR / "farmers.json"


def load_auth_secret() -> bytes:
    """Load a stable signing key so bearer sessions survive API reloads."""
    configured_secret = os.getenv("AGROTECH_AUTH_SECRET")
    if configured_secret:
        secret = configured_secret.encode("utf-8")
        if len(secret) < 32:
            raise RuntimeError("AGROTECH_AUTH_SECRET must contain at least 32 bytes.")
        return secret

    secret_path = DATA_DIR / ".auth_secret"
    try:
        descriptor = os.open(secret_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        with open(secret_path, "rb") as secret_file:
            secret = secret_file.read()
    else:
        secret = secrets.token_bytes(32)
        with os.fdopen(descriptor, "wb") as secret_file:
            secret_file.write(secret)
            secret_file.flush()
            os.fsync(secret_file.fileno())

    if len(secret) < 32:
        raise RuntimeError(f"Authentication secret at {secret_path} must contain at least 32 bytes.")
    return secret


AUTH_SECRET = load_auth_secret()
AUTH_TOKEN_LIFETIME_SECONDS = 30 * 24 * 60 * 60
REFRESH_TOKEN_LIFETIME_SECONDS = 30 * 24 * 60 * 60

# Default demo profile for initial startup
DEFAULT_DEMO_FARMER = {
    "id": "farmer_default_01",
    "name": "Ramesh Patil",
    "mobile": "9876543210",
    "phone": "+91 98765 43210",
    "email": "ramesh.patil@example.com",
    "password": "password123",
    "state": "Maharashtra",
    "district": "Nashik",
    "village": "Sinnar",
    "farmArea": "6.4 acres",
    "soilType": "Black Cotton Soil",
    "waterAvailability": "Moderate (borewell + canal)",
    "currentCrop": "Soybean",
    "season": "Kharif 2026",
    "language": "English",
    "farmerId": "MH-NSK-2026-8842",
    "registeredAt": "2026-06-15"
}

def load_farmers() -> Dict[str, Any]:
    if not FARMERS_FILE.exists():
        if PROJECT_FARMERS_FILE.exists() and PROJECT_FARMERS_FILE != FARMERS_FILE:
            try:
                with open(PROJECT_FARMERS_FILE, "r", encoding="utf-8") as f:
                    migrated = json.load(f)
                passwords_by_email = {}
                for farmer in migrated.values():
                    email = farmer.get("email", "").strip().lower()
                    password = farmer.get("password", "")
                    if email and password and not password.startswith("pbkdf2_sha256$"):
                        passwords_by_email.setdefault(email, hash_password(password))
                        farmer["password"] = passwords_by_email[email]
                save_farmers(migrated)
                return migrated
            except (OSError, json.JSONDecodeError) as exc:
                raise HTTPException(status_code=500, detail="Could not migrate registered farmer data.") from exc
        initial = {
            "ramesh.patil@example.com": DEFAULT_DEMO_FARMER,
            "9876543210": DEFAULT_DEMO_FARMER
        }
        save_farmers(initial)
        return initial
    try:
        with open(FARMERS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Could not read registered farmer data.") from exc

def save_farmers(data: Dict[str, Any]):
    temp_path = None
    try:
        FARMERS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=FARMERS_FILE.parent, delete=False
        ) as f:
            temp_path = f.name
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_path, FARMERS_FILE)
    except OSError as exc:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)
        raise HTTPException(status_code=500, detail="Could not save farmer registration. Please try again.") from exc


PASSWORD_ITERATIONS = 310_000

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS)
    return "pbkdf2_sha256${}${}${}".format(
        PASSWORD_ITERATIONS,
        base64.urlsafe_b64encode(salt).decode("ascii"),
        base64.urlsafe_b64encode(digest).decode("ascii"),
    )

def verify_password(password: str, stored: str) -> bool:
    if not stored.startswith("pbkdf2_sha256$"):
        # Allow existing accounts to sign in once so their stored password can be upgraded.
        return hmac.compare_digest(password, stored)
    try:
        _, iterations, salt_text, digest_text = stored.split("$", 3)
        salt = base64.urlsafe_b64decode(salt_text.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_text.encode("ascii"))
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False

def validate_email(email: str) -> str:
    email = email.strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    return email

def validate_password_rules(password: str):
    """Consistent password rule: min 5 chars, >=1 letter (A-Z/a-z), >=1 digit (0-9). Special symbols optional."""
    if not 5 <= len(password) <= 64:
        raise HTTPException(status_code=422, detail="Password must be at least 5 characters long (max 64).")
    if not re.search(r"[A-Za-z]", password):
        raise HTTPException(status_code=422, detail="Password must include at least one letter (A–Z or a–z).")
    if not re.search(r"[0-9]", password):
        raise HTTPException(status_code=422, detail="Password must include at least one numeric digit (0–9).")


def validate_registration_password(password: str):
    validate_password_rules(password)

# In-memory session tokens: token -> email/identifier
TOKEN_STORE: Dict[str, str] = {
    "demo-token": "ramesh.patil@example.com"
}


def _encode_token_part(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def issue_auth_token(email: str) -> str:
    encoded_email = _encode_token_part(email.lower().encode("utf-8"))
    expires_at = str(int(time.time()) + AUTH_TOKEN_LIFETIME_SECONDS)
    payload = f"v1.{encoded_email}.{expires_at}"
    signature = _encode_token_part(hmac.new(AUTH_SECRET, payload.encode("ascii"), hashlib.sha256).digest())
    return f"{payload}.{signature}"


def resolve_auth_token(token: str) -> Optional[str]:
    """Resolve both current process-local legacy tokens and signed sessions."""
    email = TOKEN_STORE.get(token)
    if email:
        return email

    if len(token) > 1024:
        return None
    try:
        version, encoded_email, expires_at, supplied_signature = token.split(".", 3)
        if version != "v1" or int(expires_at) <= int(time.time()):
            return None
        payload = f"{version}.{encoded_email}.{expires_at}"
        expected_signature = _encode_token_part(
            hmac.new(AUTH_SECRET, payload.encode("ascii"), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(supplied_signature, expected_signature):
            return None
        padded_email = encoded_email + "=" * (-len(encoded_email) % 4)
        email = base64.urlsafe_b64decode(padded_email.encode("ascii")).decode("utf-8").lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            return None
        return email
    except (ValueError, UnicodeDecodeError):
        return None


def issue_refresh_token(email: str) -> str:
    encoded_email = _encode_token_part(email.lower().encode("utf-8"))
    expires_at = str(int(time.time()) + REFRESH_TOKEN_LIFETIME_SECONDS)
    payload = f"rf1.{encoded_email}.{expires_at}"
    signature = _encode_token_part(hmac.new(AUTH_SECRET, payload.encode("ascii"), hashlib.sha256).digest())
    return f"{payload}.{signature}"


def resolve_refresh_token(refresh_token: str) -> Optional[str]:
    if not refresh_token or len(refresh_token) > 1024:
        return None
    try:
        version, encoded_email, expires_at, supplied_signature = refresh_token.split(".", 3)
        if version != "rf1" or int(expires_at) <= int(time.time()):
            return None
        payload = f"{version}.{encoded_email}.{expires_at}"
        expected_signature = _encode_token_part(
            hmac.new(AUTH_SECRET, payload.encode("ascii"), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(supplied_signature, expected_signature):
            return None
        padded_email = encoded_email + "=" * (-len(encoded_email) % 4)
        email = base64.urlsafe_b64decode(padded_email.encode("ascii")).decode("utf-8").lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            return None
        return email
    except (ValueError, UnicodeDecodeError):
        return None

class FarmerRegisterRequest(BaseModel):
    name: str
    mobile: str
    email: str
    password: str
    verificationChannel: Literal["email", "mobile"] = "email"
    otp: Optional[str] = None
    state: str = "Maharashtra"
    district: str = "Nashik"
    village: str = "Sinnar"
    farmArea: str = "5 acres"
    soilType: str = "Black Cotton Soil"
    water: str = "Moderate"
    language: str = "English"
    currentCrop: Optional[str] = "Soybean"
    season: Optional[str] = "Kharif 2026"

class RegisterVerifyOtpRequest(BaseModel):
    email: Optional[str] = None
    mobile: Optional[str] = None
    channel: Literal["email", "mobile"] = "email"
    otp: str = Field(min_length=4, max_length=12)

class ForgotPasswordRequestOtp(BaseModel):
    identifier: str = Field(min_length=3, max_length=254)
    channel: Literal["auto", "email", "mobile"] = "auto"

class ForgotPasswordVerifyOtp(BaseModel):
    identifier: str = Field(min_length=3, max_length=254)
    channel: Literal["email", "mobile"] = "email"
    otp: str = Field(min_length=4, max_length=12)

class ResetPasswordConfirmRequest(BaseModel):
    reset_token: str = Field(min_length=10, max_length=1024)
    new_password: str = Field(min_length=5, max_length=64)
    confirm_password: str = Field(min_length=5, max_length=64)

class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=64)
    new_password: str = Field(min_length=5, max_length=64)
    confirm_password: str = Field(min_length=5, max_length=64)

class FarmerLoginRequest(BaseModel):
    email: str
    password: str


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(min_length=10, max_length=1024)

class FarmerProfileUpdateRequest(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    mobile: Optional[str] = None
    email: Optional[str] = None
    state: Optional[str] = None
    district: Optional[str] = None
    taluka: Optional[str] = None
    village: Optional[str] = None
    farmArea: Optional[str] = None
    totalBudget: Optional[float] = None
    budgetPlan: Optional[Dict[str, Any]] = None
    budgetRevisions: Optional[List[Dict[str, Any]]] = None
    soilType: Optional[str] = None
    waterAvailability: Optional[str] = None
    water: Optional[str] = None
    currentCrop: Optional[str] = None
    currentCropId: Optional[str] = None
    selectedCropRequirements: Optional[Dict[str, Any]] = None
    cropRecommendationInputs: Optional[Dict[str, Any]] = None
    activeCropRecommendation: Optional[Dict[str, Any]] = None
    season: Optional[str] = None
    language: Optional[str] = None
    weatherLocation: Optional[str] = None
    seasonalPlan: Optional[Dict[str, Any]] = None

class FarmHistoryRecordRequest(BaseModel):
    season: str = Field(min_length=1, max_length=80)
    crop: str = Field(min_length=1, max_length=80)
    yield_text: str = Field(alias="yield", min_length=1, max_length=80)
    revenue: float = Field(ge=0)
    profit: float
    risk: Literal["Low", "Medium", "High"]
    score: int = Field(ge=0, le=100)


class CropRecommendationRecordRequest(BaseModel):
    farm_details: Dict[str, Any] = Field(default_factory=dict)
    budget: float = Field(gt=0)
    farmer_selected_crops: List[str] = Field(default_factory=list, max_length=30)
    ai_alternatives: List[Dict[str, Any]] = Field(default_factory=list, max_length=30)
    final_plan: List[Dict[str, Any]] = Field(default_factory=list, max_length=30)
    financial_summary: Dict[str, Any] = Field(default_factory=dict)


class FarmReportCreateRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=120)

def get_authenticated_farmer(authorization: Optional[str]):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Please log in to view your farm history.")

    token = authorization.split(" ", 1)[1].strip()
    user_email = resolve_auth_token(token)
    if not user_email:
        raise HTTPException(status_code=401, detail="Your session has expired. Please log in again.")

    if is_database_configured():
        resolved_email, farmer = db_find_farmer(user_email, include_children=True)
        if not farmer or not resolved_email:
            raise HTTPException(status_code=401, detail="Your farmer profile could not be found. Please log in again.")
        return {}, resolved_email, farmer

    farmers = load_farmers()
    farmer = farmers.get(user_email)
    if not farmer:
        raise HTTPException(status_code=401, detail="Your farmer profile could not be found. Please log in again.")
    return farmers, user_email, farmer

def format_rupees(amount: float) -> str:
    rounded_amount = round(amount)
    return f"₹{rounded_amount:,}"

def _normalize_mobile(raw_mobile: str) -> str:
    digits = re.sub(r"\D", "", raw_mobile or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits


def _ensure_not_duplicate(farmers: Dict[str, Any], email_key: str, mobile_key: str) -> None:
    if email_key in farmers or mobile_key in farmers:
        raise HTTPException(status_code=409, detail="This email or mobile number is already registered. Please log in.")
    for farmer in farmers.values():
        if farmer.get("email", "").strip().lower() == email_key:
            raise HTTPException(status_code=409, detail="This email is already registered. Please log in.")
        if _normalize_mobile(farmer.get("mobile", "")) == mobile_key:
            raise HTTPException(status_code=409, detail="This mobile number is already registered.")


def _find_farmer_by_identifier(farmers: Dict[str, Any], identifier: str) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    raw = (identifier or "").strip()
    lower = raw.lower()
    if lower in farmers:
        rec = farmers[lower]
        return rec.get("email", lower).strip().lower(), rec
    mobile = _normalize_mobile(raw)
    if re.fullmatch(r"[6-9]\d{9}", mobile):
        if mobile in farmers:
            rec = farmers[mobile]
            return rec.get("email", "").strip().lower(), rec
        for rec in farmers.values():
            if _normalize_mobile(rec.get("mobile", "")) == mobile:
                return rec.get("email", "").strip().lower(), rec
    for rec in farmers.values():
        if rec.get("email", "").strip().lower() == lower:
            return lower, rec
    return None, None


def _extract_admin_secret(
    x_admin_secret: Optional[str],
    authorization: Optional[str],
    query_secret: Optional[str] = None,
) -> Optional[str]:
    if x_admin_secret and x_admin_secret.strip():
        return x_admin_secret.strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip()
    if query_secret and query_secret.strip():
        return query_secret.strip()
    return None


@router.get("/auth/otp/providers")
def otp_provider_status():
    """Report which real OTP delivery channels (email/SMS) are configured on the backend."""
    return {"channels": get_provider_capabilities()}


@router.post("/auth/otp/test-email")
def test_official_smtp_delivery():
    """
    Safe diagnostic endpoint restricted strictly to agrotechai.official@gmail.com.
    Tests email providers in priority order (Gmail API -> Resend -> SMTP),
    with a 60-second cooldown and without exposing credentials or OTPs.
    """
    return run_smtp_delivery_test(DATA_DIR)


@router.get("/auth/gmail/status")
def gmail_oauth_status():
    """Non-sensitive Gmail API OAuth readiness status (no tokens or secrets exposed)."""
    return get_gmail_oauth_public_status()


@router.get("/auth/gmail/authorize")
def gmail_oauth_authorize(
    admin_secret: Optional[str] = None,
    response_mode: Literal["redirect", "json"] = "redirect",
    x_admin_secret: Optional[str] = Header(default=None, alias="X-Admin-Secret"),
    authorization: Optional[str] = Header(default=None),
):
    """
    Admin-only Gmail OAuth 2.0 initiation endpoint protected by GMAIL_OAUTH_ADMIN_SECRET.
    Requests offline access with minimum scope `https://www.googleapis.com/auth/gmail.send`.
    """
    supplied = _extract_admin_secret(x_admin_secret, authorization, admin_secret)
    verify_admin_secret(supplied)
    auth_payload = build_gmail_authorize_url(AUTH_SECRET)
    if response_mode == "json":
        return JSONResponse(content=auth_payload, headers={"Cache-Control": "no-store"})
    return RedirectResponse(
        url=auth_payload["authorization_url"],
        status_code=302,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


@router.get("/auth/gmail/callback")
def gmail_oauth_callback(
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
    format: Literal["html", "json"] = "html",
):
    """
    Google OAuth 2.0 callback handler at `/api/auth/gmail/callback`.
    Validates signed single-use HMAC state and exchanges authorization code for tokens in memory only.
    Never logs or writes tokens to disk, and never embeds raw tokens in public responses.
    """
    if error:
        safe_err = "".join(ch for ch in error if ch.isalnum() or ch in ("_", "-", " "))[:80] or "access_denied"
        raise HTTPException(status_code=400, detail=f"Google OAuth authorization was denied or failed ({safe_err}).")

    result = exchange_gmail_oauth_callback(code or "", state or "", AUTH_SECRET)
    if format == "json":
        return JSONResponse(content=result, headers={"Cache-Control": "no-store"})

    status_badge = "Refresh token received in RAM" if result["refresh_token_received"] else "Access token refreshed"
    safe_badge = html_lib.escape(status_badge, quote=True)
    safe_sender = html_lib.escape(str(result["sender_email"]), quote=True)
    safe_scope = html_lib.escape(str(result["scope"]), quote=True)
    safe_note = html_lib.escape(str(result["note"]), quote=True)
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>AgroTech AI — Gmail OAuth Complete</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif; background: #FFF9EF; color: #1B1840; margin: 0; padding: 32px 16px; }}
    .card {{ max-width: 560px; margin: 0 auto; background: #FFFFFF; border: 1px solid #E2E0F2; border-radius: 16px; padding: 28px; box-shadow: 0 12px 32px rgba(27,24,64,0.08); }}
    h1 {{ font-size: 20px; margin: 0 0 10px; }}
    p, li {{ font-size: 14px; line-height: 1.55; color: #4C496E; }}
    .badge {{ display: inline-block; background: #ECFDF5; color: #065F46; border: 1px solid #A7F3D0; padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; margin-bottom: 14px; }}
    .box {{ background: #FFF9EF; border: 1px solid #F4A81D; border-radius: 10px; padding: 14px; margin-top: 16px; }}
    input, button {{ width: 100%; box-sizing: border-box; font-size: 14px; padding: 10px 12px; border-radius: 8px; margin-top: 8px; }}
    input {{ border: 1px solid #D1D5DB; }}
    button {{ background: #1B1840; color: #FFFFFF; border: none; font-weight: 600; cursor: pointer; }}
    pre {{ background: #111827; color: #F9FAFB; padding: 12px; border-radius: 8px; overflow-x: auto; font-size: 12px; display: none; }}
  </style>
</head>
<body>
  <div class="card">
    <div class="badge">{safe_badge}</div>
    <h1>Gmail OAuth Authorization Complete</h1>
    <p>Sender: <strong>{safe_sender}</strong> &middot; Scope: <code>{safe_scope}</code></p>
    <p>{safe_note}</p>
    <div class="box">
      <strong>Admin Bootstrap: Retrieve <code>GMAIL_REFRESH_TOKEN</code></strong>
      <p>Enter your <code>GMAIL_OAUTH_ADMIN_SECRET</code> to reveal the refresh token for copying into Render Environment Variables. No tokens are stored on disk or logged.</p>
      <input id="sec" type="password" placeholder="Enter GMAIL_OAUTH_ADMIN_SECRET" autocomplete="off" />
      <button type="button" onclick="revealToken()">Reveal Refresh Token</button>
      <pre id="out"></pre>
    </div>
  </div>
  <script>
    async function revealToken() {{
      const s = document.getElementById('sec').value.trim();
      const out = document.getElementById('out');
      out.style.display = 'block';
      out.textContent = 'Verifying admin secret...';
      try {{
        const res = await fetch('/api/auth/gmail/refresh-token', {{
          method: 'POST',
          headers: {{ 'X-Admin-Secret': s }}
        }});
        const data = await res.json();
        out.textContent = res.ok
          ? 'GMAIL_REFRESH_TOKEN=' + data.refresh_token
          : (data.detail || 'Authorization failed');
      }} catch (e) {{
        out.textContent = 'Request failed';
      }}
    }}
  </script>
</body>
</html>"""
    return HTMLResponse(
        content=html,
        headers={"Cache-Control": "no-store, private", "Pragma": "no-cache"},
    )


@router.post("/auth/gmail/refresh-token")
def export_gmail_refresh_token(
    x_admin_secret: Optional[str] = Header(default=None, alias="X-Admin-Secret"),
    authorization: Optional[str] = Header(default=None),
):
    """Admin-only endpoint to read the in-memory OAuth refresh token for Render env setup."""
    supplied = _extract_admin_secret(x_admin_secret, authorization, None)
    verify_admin_secret(supplied)
    token = get_cached_bootstrap_refresh_token()
    return JSONResponse(
        content={"env_var": "GMAIL_REFRESH_TOKEN", "refresh_token": token},
        headers={"Cache-Control": "no-store, private", "Pragma": "no-cache"},
    )


@router.post("/auth/gmail/test")
def test_gmail_api_delivery():
    """
    Safe Gmail API diagnostic endpoint restricted strictly to agrotechai.official@gmail.com.
    Enforces a 60-second cooldown and never exposes OAuth tokens or secrets.
    """
    return run_gmail_api_diagnostic_test(DATA_DIR)


@router.post("/auth/register/request-otp")
def request_registration_otp(req: FarmerRegisterRequest):
    if not req.name.strip():
        raise HTTPException(status_code=422, detail="Full name is required.")
    email_key = validate_email(req.email)
    mobile_key = _normalize_mobile(req.mobile)
    validate_password_rules(req.password)
    if not re.fullmatch(r"[6-9]\d{9}", mobile_key):
        raise HTTPException(status_code=422, detail="Enter a valid 10-digit Indian mobile number.")

    if is_database_configured():
        db_ensure_not_duplicate(email_key, mobile_key)
    else:
        farmers = load_farmers()
        _ensure_not_duplicate(farmers, email_key, mobile_key)

    farm_area_str = req.farmArea.strip() or "5 acres"
    if not farm_area_str.lower().endswith(("acres", "acre")):
        farm_area_str = f"{farm_area_str} acres"

    channel = req.verificationChannel
    target = email_key if channel == "email" else mobile_key

    # Hash password BEFORE storing pending unverified profile (never persist plaintext)
    pending_profile = {
        "name": req.name.strip(),
        "mobile": mobile_key,
        "email": email_key,
        "password_hash": hash_password(req.password),
        "state": req.state.strip(),
        "district": req.district.strip(),
        "village": req.village.strip(),
        "farmArea": farm_area_str,
        "soilType": req.soilType,
        "waterAvailability": req.water,
        "currentCrop": req.currentCrop or "Soybean",
        "season": req.season or "Kharif 2026",
        "language": req.language or "English",
        "channel": channel,
    }
    save_pending_registration(DATA_DIR, email_key, pending_profile)

    delivery = create_and_send_otp(DATA_DIR, AUTH_SECRET, "register", channel, target)
    return {
        **delivery,
        "email": email_key,
        "mobile": mobile_key,
    }


@router.post("/auth/register/verify-otp")
def verify_registration_otp(req: RegisterVerifyOtpRequest):
    ident = (req.email or req.mobile or "").strip().lower()
    if not ident:
        raise HTTPException(status_code=422, detail="Email or mobile is required for OTP verification.")
    pending = peek_pending_registration(DATA_DIR, ident)
    if not pending:
        raise HTTPException(status_code=400, detail="Registration session expired or not found. Please submit the form again.")

    channel = req.channel or pending.get("channel") or "email"
    target = pending["email"] if channel == "email" else pending["mobile"]
    verify_otp_challenge(DATA_DIR, AUTH_SECRET, "register", channel, target, req.otp, consume_immediately=True)

    # Double-check duplicates right before account activation
    if is_database_configured():
        db_ensure_not_duplicate(pending["email"], pending["mobile"])
    else:
        farmers = load_farmers()
        _ensure_not_duplicate(farmers, pending["email"], pending["mobile"])
    pop_pending_registration(DATA_DIR, pending["email"])

    farmer_id_code = f"{pending['state'][:2].upper()}-{pending['district'][:3].upper()}-2026-{str(uuid.uuid4().int)[:4]}"
    farmer_data = {
        "id": f"farmer_{uuid.uuid4().hex[:8]}",
        "name": pending["name"],
        "mobile": pending["mobile"],
        "phone": f"+91 {pending['mobile'][-10:]}",
        "email": pending["email"],
        "password": pending["password_hash"],
        "state": pending["state"],
        "district": pending["district"],
        "village": pending["village"],
        "farmArea": pending["farmArea"],
        "soilType": pending["soilType"],
        "waterAvailability": pending["waterAvailability"],
        "currentCrop": pending["currentCrop"],
        "season": pending["season"],
        "language": pending["language"],
        "farmerId": farmer_id_code,
        "registeredAt": datetime.now(timezone.utc).date().isoformat(),
        "verified": True,
        "verifiedVia": channel,
    }
    if is_database_configured():
        farmer_data = db_create_farmer(farmer_data, hash_password)
    else:
        farmers[pending["email"]] = farmer_data
        farmers[pending["mobile"]] = farmer_data
        save_farmers(farmers)

    token = issue_auth_token(pending["email"])
    refresh_tok = issue_refresh_token(pending["email"])
    TOKEN_STORE[token] = pending["email"]
    safe_profile = {k: v for k, v in farmer_data.items() if k != "password"}
    return {
        "status": "success",
        "message": "Email/Mobile verified and farmer account created successfully.",
        "token": token,
        "refresh_token": refresh_tok,
        "farmer": safe_profile,
    }


@router.post("/auth/register")
def register_farmer(req: FarmerRegisterRequest):
    """Requires OTP verification before activating any new farmer account."""
    if not req.otp or not req.otp.strip():
        raise HTTPException(
            status_code=403,
            detail="Real OTP verification is required to activate a new account. Use /api/auth/register/request-otp first.",
        )
    email_key = validate_email(req.email)
    mobile_key = _normalize_mobile(req.mobile)
    # Prepare pending and verify OTP atomically
    request_registration_otp(req)
    return verify_registration_otp(
        RegisterVerifyOtpRequest(
            email=email_key,
            mobile=mobile_key,
            channel=req.verificationChannel,
            otp=req.otp,
        )
    )


@router.post("/auth/forgot-password/request-otp")
def forgot_password_request_otp(req: ForgotPasswordRequestOtp):
    raw_ident = (req.identifier or "").strip()
    caps = get_provider_capabilities()
    input_mobile = _normalize_mobile(raw_ident)
    input_is_mobile = re.fullmatch(r"[6-9]\d{9}", input_mobile) is not None

    if req.channel == "auto":
        channel: Literal["email", "mobile"] = (
            "mobile" if (input_is_mobile and caps["sms"]) else
            "email" if (not input_is_mobile or caps["email"]) else
            "mobile"
        )
    else:
        channel = req.channel

    # Surface server misconfiguration clearly when chosen provider is not configured
    if channel == "email" and not caps["email"]:
        raise HTTPException(
            status_code=503,
            detail="Email OTP delivery is not configured on the server. Set SMTP_HOST=smtp.gmail.com, SMTP_PORT=587, SMTP_USER, and SMTP_PASSWORD in backend/.env.",
        )
    if channel == "mobile" and not caps["sms"]:
        raise HTTPException(
            status_code=503,
            detail="SMS OTP delivery is not configured on the server. Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER (or SMS_WEBHOOK_URL) in backend/.env.",
        )

    if is_database_configured():
        email_key, farmer_data = db_find_farmer(raw_ident, include_children=False)
    else:
        farmers = load_farmers()
        email_key, farmer_data = _find_farmer_by_identifier(farmers, raw_ident)
    if not farmer_data or not email_key:
        # Security: do not reveal whether the email or mobile exists in our database
        fallback_target = input_mobile if (channel == "mobile" and input_is_mobile) else raw_ident.lower()
        return build_generic_reset_otp_response(channel, fallback_target)

    mobile_num = _normalize_mobile(farmer_data.get("mobile", ""))
    target = email_key if channel == "email" else mobile_num
    if not target:
        return build_generic_reset_otp_response(channel, raw_ident.lower())

    res = create_and_send_otp(DATA_DIR, AUTH_SECRET, "reset", channel, target)
    return {
        **res,
        "resolved_channel": channel,
    }


@router.post("/auth/forgot-password/verify-otp")
def forgot_password_verify_otp(req: ForgotPasswordVerifyOtp):
    if is_database_configured():
        email_key, farmer_data = db_find_farmer(req.identifier, include_children=False)
    else:
        farmers = load_farmers()
        email_key, farmer_data = _find_farmer_by_identifier(farmers, req.identifier)
    if not farmer_data or not email_key:
        # Security: identical error message without confirming account existence
        raise HTTPException(status_code=400, detail="Invalid or expired OTP.")

    mobile_num = _normalize_mobile(farmer_data.get("mobile", ""))
    target = email_key if req.channel == "email" else mobile_num
    if not target:
        raise HTTPException(status_code=400, detail="Invalid or expired OTP.")

    record = verify_otp_challenge(DATA_DIR, AUTH_SECRET, "reset", req.channel, target, req.otp, consume_immediately=False)
    reset_token = issue_reset_token(AUTH_SECRET, email_key, record["challenge_id"])
    return {
        "status": "verified",
        "message": "OTP verified successfully. You may now set a new password.",
        "reset_token": reset_token,
    }


@router.post("/auth/forgot-password/reset")
def forgot_password_reset(req: ResetPasswordConfirmRequest):
    if req.new_password != req.confirm_password:
        raise HTTPException(status_code=422, detail="New password and confirm password do not match.")
    validate_password_rules(req.new_password)

    email_key = verify_and_consume_reset_token(DATA_DIR, AUTH_SECRET, req.reset_token)
    new_hash = hash_password(req.new_password)
    if is_database_configured():
        updated_email = db_update_farmer_password(email_key, new_hash)
        if not updated_email:
            raise HTTPException(status_code=404, detail="Account no longer exists.")
    else:
        farmers = load_farmers()
        farmer_data = farmers.get(email_key)
        if not farmer_data:
            raise HTTPException(status_code=404, detail="Account no longer exists.")

        farmer_data["password"] = new_hash
        farmers[email_key] = farmer_data
        mobile_num = _normalize_mobile(farmer_data.get("mobile", ""))
        if mobile_num:
            farmers[mobile_num] = farmer_data
        save_farmers(farmers)

    return {"status": "success", "message": "Your password has been updated securely. Please log in with your new password."}


@router.post("/farmer/change-password")
def change_farmer_password(req: ChangePasswordRequest, authorization: Optional[str] = Header(None)):
    farmers, user_email, farmer = get_authenticated_farmer(authorization)
    if not verify_password(req.current_password, farmer.get("password", "")):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if req.new_password != req.confirm_password:
        raise HTTPException(status_code=422, detail="New password and confirm password do not match.")
    validate_password_rules(req.new_password)

    new_hash = hash_password(req.new_password)
    if is_database_configured():
        db_update_farmer_password(user_email, new_hash)
    else:
        farmer["password"] = new_hash
        farmers[user_email] = farmer
        mobile_num = _normalize_mobile(farmer.get("mobile", ""))
        if mobile_num:
            farmers[mobile_num] = farmer
        save_farmers(farmers)
    return {"status": "success", "message": "Password changed successfully."}


@router.post("/auth/login")
def login_farmer(req: FarmerLoginRequest):
    use_db = is_database_configured()
    if use_db:
        _, farmer_data = db_find_farmer(req.email, include_children=True)
        farmers = {}
    else:
        farmers = load_farmers()
        _, farmer_data = _find_farmer_by_identifier(farmers, req.email)
    if not farmer_data or not verify_password(req.password, farmer_data.get("password", "")):
        raise HTTPException(status_code=401, detail="Incorrect email/mobile or password.")

    login_id = farmer_data.get("email", "").strip().lower()
    # Upgrade an existing plain-text password after a successful login.
    if not farmer_data["password"].startswith("pbkdf2_sha256$"):
        new_hash = hash_password(req.password)
        farmer_data["password"] = new_hash
        if use_db:
            db_update_farmer_password(login_id, new_hash)
        else:
            farmers[login_id] = farmer_data
            if farmer_data.get("mobile"):
                farmers[farmer_data["mobile"]] = farmer_data
            save_farmers(farmers)

    token = issue_auth_token(login_id)
    refresh_tok = issue_refresh_token(login_id)
    TOKEN_STORE[token] = login_id

    safe_profile = {k: v for k, v in farmer_data.items() if k != "password"}
    return {
        "status": "success",
        "token": token,
        "refresh_token": refresh_tok,
        "farmer": safe_profile
    }


@router.post("/auth/refresh")
def refresh_farmer_session(req: RefreshTokenRequest):
    """Issue a rotated access + refresh token pair when a valid refresh token belongs to an active farmer."""
    email = resolve_refresh_token(req.refresh_token.strip())
    if not email:
        raise HTTPException(status_code=401, detail="Session expired. Please log in again.")
    if is_database_configured():
        _, farmer_data = db_find_farmer(email, include_children=True)
    else:
        farmers = load_farmers()
        farmer_data = farmers.get(email)
    if not farmer_data:
        raise HTTPException(status_code=401, detail="Your farmer profile could not be found. Please log in again.")

    new_token = issue_auth_token(email)
    new_refresh = issue_refresh_token(email)
    TOKEN_STORE[new_token] = email
    safe_profile = {k: v for k, v in farmer_data.items() if k != "password"}
    return {
        "status": "success",
        "token": new_token,
        "refresh_token": new_refresh,
        "farmer": safe_profile,
    }


@router.get("/auth/session")
def check_farmer_session(authorization: Optional[str] = Header(None)):
    """Verify current bearer token strictly without falling back to any demo user."""
    _, _, farmer = get_authenticated_farmer(authorization)
    safe_profile = {k: v for k, v in farmer.items() if k != "password"}
    return {"authenticated": True, "farmer": safe_profile}

@router.get("/farmer/profile")
def get_farmer_profile(authorization: Optional[str] = Header(None)):
    if authorization is None:
        if is_database_configured():
            _, demo = db_find_farmer("ramesh.patil@example.com", include_children=True)
            farmer = demo or dict(DEFAULT_DEMO_FARMER)
        else:
            farmers = load_farmers()
            farmer = farmers.get("ramesh.patil@example.com", DEFAULT_DEMO_FARMER)
    else:
        _, _, farmer = get_authenticated_farmer(authorization)

    return {k: v for k, v in farmer.items() if k != "password"}

@router.put("/farmer/profile")
def update_farmer_profile(req: FarmerProfileUpdateRequest, authorization: Optional[str] = Header(None)):
    updates = req.model_dump(exclude_unset=True)
    if "water" in updates and "waterAvailability" not in updates:
        updates["waterAvailability"] = updates["water"]

    if is_database_configured():
        if authorization is None:
            user_email = "ramesh.patil@example.com"
            _, demo = db_find_farmer(user_email, include_children=True)
            if not demo:
                demo = dict(DEFAULT_DEMO_FARMER)
                demo.update(updates)
                return {k: v for k, v in demo.items() if k != "password"}
        else:
            _, user_email, _ = get_authenticated_farmer(authorization)
        farmer = db_update_farmer_profile(user_email, updates)
        return {k: v for k, v in farmer.items() if k != "password"}

    if authorization is None:
        farmers = load_farmers()
        user_email = "ramesh.patil@example.com"
        farmer = farmers.get(user_email, dict(DEFAULT_DEMO_FARMER))
    else:
        farmers, user_email, farmer = get_authenticated_farmer(authorization)

    farmer.update(updates)
    farmers[user_email] = farmer
    if "mobile" in farmer:
        farmers[farmer["mobile"]] = farmer
    save_farmers(farmers)

    return {k: v for k, v in farmer.items() if k != "password"}

@router.get("/farmer/history")
def get_farm_history(authorization: Optional[str] = Header(None)):
    _, _, farmer = get_authenticated_farmer(authorization)
    records = farmer.get("history", [])
    if not isinstance(records, list):
        return []
    return sorted(records, key=lambda record: record.get("loggedAt", ""), reverse=True)

@router.post("/farmer/history", status_code=201)
def create_farm_history_record(
    req: FarmHistoryRecordRequest,
    authorization: Optional[str] = Header(None),
):
    farmers, user_email, farmer = get_authenticated_farmer(authorization)
    season = req.season.strip()
    crop = req.crop.strip()
    yield_text = req.yield_text.strip()
    if not season or not crop or not yield_text:
        raise HTTPException(status_code=422, detail="Season, crop, and yield are required.")

    record = {
        "id": f"season_{uuid.uuid4().hex[:12]}",
        "season": season,
        "crop": crop,
        "yield": yield_text,
        "revenue": format_rupees(req.revenue),
        "profit": format_rupees(req.profit),
        "risk": req.risk,
        "score": req.score,
        "loggedAt": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
    }
    if is_database_configured():
        return db_add_farming_record(user_email, record)

    records = farmer.get("history", [])
    if not isinstance(records, list):
        records = []
    farmer["history"] = [record, *records]

    # Farmer records are indexed by both email and mobile in this JSON store.
    farmers[user_email] = farmer
    mobile = farmer.get("mobile")
    if mobile:
        farmers[mobile] = farmer
    save_farmers(farmers)
    return record


@router.get("/farmer/crop-recommendations")
def get_crop_recommendations_history(authorization: Optional[str] = Header(None)):
    _, _, farmer = get_authenticated_farmer(authorization)
    records = farmer.get("cropRecommendations", [])
    return sorted(records, key=lambda record: record.get("createdAt", ""), reverse=True) if isinstance(records, list) else []


@router.get("/farmer/crop-recommendations/{recommendation_id}")
def get_crop_recommendation(
    recommendation_id: str,
    authorization: Optional[str] = Header(None),
):
    """Return one confirmed crop plan belonging only to the signed-in farmer."""
    _, _, farmer = get_authenticated_farmer(authorization)
    records = farmer.get("cropRecommendations", [])
    if not isinstance(records, list):
        records = []
    record = next((item for item in records if item.get("id") == recommendation_id), None)
    if not record:
        raise HTTPException(status_code=404, detail="The saved crop recommendation was not found for this farmer.")
    return record


@router.post("/farmer/crop-recommendations", status_code=201)
def save_crop_recommendation(
    req: CropRecommendationRecordRequest,
    authorization: Optional[str] = Header(None),
):
    farmers, user_email, farmer = get_authenticated_farmer(authorization)
    record = {
        "id": f"recommendation_{uuid.uuid4().hex[:12]}",
        "farmerId": farmer.get("id") or farmer.get("farmerId") or user_email,
        "createdAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **req.model_dump(),
    }
    if is_database_configured():
        return db_add_crop_recommendation(user_email, record)

    records = farmer.get("cropRecommendations", [])
    farmer["cropRecommendations"] = [record, *records] if isinstance(records, list) else [record]
    farmers[user_email] = farmer
    if farmer.get("mobile"):
        farmers[farmer["mobile"]] = farmer
    save_farmers(farmers)
    return record


@router.get("/farmer/reports")
def get_farm_reports(authorization: Optional[str] = Header(None)):
    """Return report snapshots created by the signed-in farmer only."""
    _, _, farmer = get_authenticated_farmer(authorization)
    reports = farmer.get("reports", [])
    if not isinstance(reports, list):
        return []
    return sorted(reports, key=lambda report: report.get("generatedAt", ""), reverse=True)


@router.post("/farmer/reports", status_code=201)
def create_farm_report(
    req: FarmReportCreateRequest,
    authorization: Optional[str] = Header(None),
):
    """Save an exportable snapshot of the farmer's own entered data."""
    farmers, user_email, farmer = get_authenticated_farmer(authorization)
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    season = str(farmer.get("season") or "Current season").strip()
    crop = str(farmer.get("currentCrop") or "Farm").strip()
    title = (req.title or f"{season} {crop} Farm Report").strip()
    history = farmer.get("history", [])
    if not isinstance(history, list):
        history = []

    snapshot_fields = (
        "name", "farmerId", "state", "district", "village", "farmArea",
        "soilType", "waterAvailability", "currentCrop", "season", "language",
    )
    profile_snapshot = {field: farmer[field] for field in snapshot_fields if farmer.get(field) not in (None, "")}
    report = {
        "id": f"report_{uuid.uuid4().hex[:12]}",
        "title": title,
        "format": "CSV",
        "generatedAt": generated_at,
        "source": "Farmer-entered AgroTech AI farm record",
        "summary": {
            "profile": profile_snapshot,
            "seasonRecords": history,
            "recordCount": len(history),
            "dataNote": "This report contains the farmer profile and season records saved at the generation time. It does not invent market, weather, soil-test, or diagnosis data.",
        },
    }
    if is_database_configured():
        return db_add_farm_report(user_email, report)

    reports = farmer.get("reports", [])
    if not isinstance(reports, list):
        reports = []
    farmer["reports"] = [report, *reports]
    farmers[user_email] = farmer
    if farmer.get("mobile"):
        farmers[farmer["mobile"]] = farmer
    save_farmers(farmers)
    return report
