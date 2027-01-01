import base64
import copy
import hashlib
import hmac
import html as html_lib
import json
import os
import re
import secrets
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional, Dict, Any, List, Literal, Tuple
import httpx
from fastapi import APIRouter, HTTPException, Header, Query
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from database import is_database_configured
from services.farmer_db import (
    ACTIVE_ALLOCATION_STATUSES,
    VALID_ALLOCATION_STATUSES,
    build_farm_dashboard_summary,
    compute_land_summary,
    db_add_crop_recommendation,
    db_add_farm_report,
    db_add_farming_record,
    db_approve_crop_change_proposal,
    db_create_allocation,
    db_create_farmer,
    db_create_plot,
    db_delete_allocation,
    db_delete_plot,
    db_ensure_not_duplicate,
    db_find_farmer,
    db_get_dashboard_summary,
    db_list_allocations,
    db_list_crop_change_proposals,
    db_list_plots,
    db_reject_crop_change_proposal,
    db_save_confirmed_crop_plan,
    db_update_allocation,
    db_update_farmer_password,
    db_update_farmer_profile,
    db_update_plot,
    db_upsert_crop_change_proposal,
    detect_dependent_plans,
    format_farm_area_label,
    parse_acreage_decimal,
    parse_expected_harvest_date,
    parse_planting_date,
    resolve_land_breakdown,
    validate_initial_crop_allocations,
    validate_location_fields,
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

# In-memory session tokens: token -> email/identifier (never pre-seed insecure demo tokens)
TOKEN_STORE: Dict[str, str] = {}
_JSON_FARMERS_LOCK = threading.Lock()
_PROTECTED_IDENTITY_FIELDS = {"id", "farmerId", "email", "mobile", "password", "verified", "verifiedVia", "registeredAt"}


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

class InitialCropAllocationInput(BaseModel):
    cropId: Optional[str] = Field(default=None, max_length=64)
    cropName: str = Field(min_length=1, max_length=100)
    variety: Optional[str] = Field(default=None, max_length=100)
    allocatedAcres: float
    sowingDate: Optional[str] = Field(default=None, max_length=32)
    plantingDate: Optional[str] = Field(default=None, max_length=32)
    currentGrowthStage: Optional[str] = Field(default=None, max_length=80)
    expectedHarvestDate: Optional[str] = Field(default=None, max_length=32)
    cropStatus: Literal["planned", "active"] = "active"
    season: Optional[str] = Field(default=None, max_length=64)
    irrigationInfo: Optional[str] = Field(default=None, max_length=160)
    irrigationMethod: Optional[str] = Field(default=None, max_length=160)
    soilNotes: Optional[str] = Field(default=None, max_length=1000)


class FarmerRegisterRequest(BaseModel):
    name: str
    mobile: str
    email: str
    password: str
    verificationChannel: Literal["email", "mobile"] = "email"
    otp: Optional[str] = None
    country: str = "India"
    state: str = "Maharashtra"
    district: str = "Nashik"
    taluka: Optional[str] = ""
    village: str = "Sinnar"
    farmArea: str = "5 acres"
    totalFarmAcres: Optional[float] = None
    cultivableAcres: Optional[float] = None
    nonCultivableAcres: Optional[float] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    locationPermissionStatus: Optional[str] = "unknown"
    locationSource: Optional[str] = "manual"
    soilType: str = "Black Cotton Soil"
    soilTestInfo: Optional[str] = Field(default="", max_length=500)
    water: str = "Moderate"
    irrigationFacilities: Optional[str] = ""
    waterSource: Optional[str] = ""
    language: str = "English"
    farmingExperience: Optional[str] = Field(default="", max_length=80)
    farmingType: Optional[str] = Field(default="", max_length=80)
    currentCrop: Optional[str] = ""
    season: Optional[str] = "Kharif 2026"
    initialCrops: Optional[List[InitialCropAllocationInput]] = Field(default=None, max_length=30)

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
    country: Optional[str] = None
    state: Optional[str] = None
    district: Optional[str] = None
    taluka: Optional[str] = None
    village: Optional[str] = None
    farmArea: Optional[str] = None
    totalFarmAcres: Optional[float] = None
    cultivableAcres: Optional[float] = None
    nonCultivableAcres: Optional[float] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    locationPermissionStatus: Optional[str] = None
    locationSource: Optional[str] = None
    totalBudget: Optional[float] = None
    budgetPlan: Optional[Dict[str, Any]] = None
    budgetRevisions: Optional[List[Dict[str, Any]]] = None
    soilType: Optional[str] = None
    soilTestInfo: Optional[str] = Field(default=None, max_length=500)
    waterAvailability: Optional[str] = None
    water: Optional[str] = None
    irrigationFacilities: Optional[str] = None
    waterSource: Optional[str] = None
    farmingExperience: Optional[str] = Field(default=None, max_length=80)
    farmingType: Optional[str] = Field(default=None, max_length=80)
    currentCrop: Optional[str] = None
    currentCropId: Optional[str] = None
    selectedCropRequirements: Optional[Dict[str, Any]] = None
    cropRecommendationInputs: Optional[Dict[str, Any]] = None
    activeCropRecommendation: Optional[Dict[str, Any]] = None
    season: Optional[str] = None
    language: Optional[str] = None
    weatherLocation: Optional[str] = None
    seasonalPlan: Optional[Dict[str, Any]] = None
    appMode: Optional[Literal["daily_use", "my_farm"]] = None


class FarmPlotCreateRequest(BaseModel):
    plotName: str = Field(min_length=1, max_length=100)
    acres: float = Field(gt=0)
    soilType: Optional[str] = Field(default=None, max_length=80)
    waterAvailability: Optional[str] = Field(default=None, max_length=120)
    irrigationFacility: Optional[str] = Field(default=None, max_length=120)
    waterSource: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=1000)


class FarmPlotUpdateRequest(BaseModel):
    plotName: Optional[str] = Field(default=None, min_length=1, max_length=100)
    acres: Optional[float] = Field(default=None, gt=0)
    soilType: Optional[str] = Field(default=None, max_length=80)
    waterAvailability: Optional[str] = Field(default=None, max_length=120)
    irrigationFacility: Optional[str] = Field(default=None, max_length=120)
    waterSource: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=1000)


class CropAllocationCreateRequest(BaseModel):
    plotId: Optional[str] = Field(default=None, max_length=64)
    cropId: Optional[str] = Field(default=None, max_length=64)
    cropName: str = Field(min_length=1, max_length=100)
    variety: Optional[str] = Field(default=None, max_length=100)
    allocatedAcres: float = Field(gt=0)
    season: Optional[str] = Field(default=None, max_length=64)
    plantingDate: Optional[str] = Field(default=None, max_length=32)
    sowingDate: Optional[str] = Field(default=None, max_length=32)
    expectedHarvestDate: Optional[str] = Field(default=None, max_length=32)
    currentGrowthStage: Optional[str] = Field(default=None, max_length=80)
    cropStatus: Literal["planned", "active", "harvested", "archived"] = "planned"
    irrigationInfo: Optional[str] = Field(default=None, max_length=160)
    irrigationMethod: Optional[str] = Field(default=None, max_length=160)
    soilNotes: Optional[str] = Field(default=None, max_length=1000)
    confirmed: bool = True


class CropAllocationUpdateRequest(BaseModel):
    plotId: Optional[str] = Field(default=None, max_length=64)
    cropId: Optional[str] = Field(default=None, max_length=64)
    cropName: Optional[str] = Field(default=None, min_length=1, max_length=100)
    variety: Optional[str] = Field(default=None, max_length=100)
    allocatedAcres: Optional[float] = Field(default=None, gt=0)
    season: Optional[str] = Field(default=None, max_length=64)
    plantingDate: Optional[str] = Field(default=None, max_length=32)
    sowingDate: Optional[str] = Field(default=None, max_length=32)
    expectedHarvestDate: Optional[str] = Field(default=None, max_length=32)
    currentGrowthStage: Optional[str] = Field(default=None, max_length=80)
    cropStatus: Optional[Literal["planned", "active", "harvested", "archived"]] = None
    irrigationInfo: Optional[str] = Field(default=None, max_length=160)
    irrigationMethod: Optional[str] = Field(default=None, max_length=160)
    soilNotes: Optional[str] = Field(default=None, max_length=1000)
    confirmed: Optional[bool] = None
    confirm: bool = False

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
    budget: float = Field(default=0.0, ge=0)
    farmer_selected_crops: List[str] = Field(default_factory=list, max_length=30)
    ai_alternatives: List[Dict[str, Any]] = Field(default_factory=list, max_length=30)
    final_plan: List[Dict[str, Any]] = Field(default_factory=list, max_length=30)
    financial_summary: Dict[str, Any] = Field(default_factory=dict)
    confirmed: bool = False
    apply_to_allocations: bool = False
    overwrite_existing_allocations: bool = False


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

    parsed_reg_acres = parse_acreage_decimal(
        req.totalFarmAcres if req.totalFarmAcres is not None else req.farmArea,
        allow_zero=True,
    )
    resolved_total_dec, resolved_cult_dec, resolved_non_cult_dec = resolve_land_breakdown(
        total_acres=parsed_reg_acres,
        cultivable_raw=req.cultivableAcres,
        non_cultivable_raw=req.nonCultivableAcres,
        cultivable_supplied="cultivableAcres" in req.model_fields_set and req.cultivableAcres is not None,
        non_cultivable_supplied="nonCultivableAcres" in req.model_fields_set and req.nonCultivableAcres is not None,
    )
    effective_cult_cap = resolved_cult_dec if resolved_cult_dec is not None else resolved_total_dec
    raw_initial_crops = [item.model_dump() for item in (req.initialCrops or [])]
    validated_initial_crops = validate_initial_crop_allocations(
        raw_initial_crops,
        cultivable_cap=effective_cult_cap,
        default_season=(req.season or "Kharif 2026"),
    )

    farm_area_str = req.farmArea.strip() or format_farm_area_label(resolved_total_dec) or "5 acres"
    if resolved_total_dec is not None and not farm_area_str.lower().endswith(("acres", "acre")):
        farm_area_str = f"{farm_area_str} acres"

    reg_lat, reg_lon, reg_perm, reg_loc_src = validate_location_fields(
        {
            "latitude": req.latitude,
            "longitude": req.longitude,
            "locationPermissionStatus": req.locationPermissionStatus or "unknown",
            "locationSource": req.locationSource or "manual",
        }
    )

    derived_current_crop = (req.currentCrop or "").strip()
    if not derived_current_crop and validated_initial_crops:
        derived_current_crop = validated_initial_crops[0]["cropName"]

    channel = req.verificationChannel
    target = email_key if channel == "email" else mobile_key

    # Hash password BEFORE storing pending unverified profile (never persist plaintext)
    pending_profile = {
        "name": req.name.strip(),
        "mobile": mobile_key,
        "email": email_key,
        "password_hash": hash_password(req.password),
        "country": (req.country or "India").strip() or "India",
        "state": req.state.strip(),
        "district": req.district.strip(),
        "taluka": (req.taluka or "").strip(),
        "village": req.village.strip(),
        "farmArea": farm_area_str,
        "totalFarmAcres": float(resolved_total_dec) if resolved_total_dec is not None else None,
        "cultivableAcres": float(resolved_cult_dec) if resolved_cult_dec is not None else (float(resolved_total_dec) if resolved_total_dec is not None else None),
        "nonCultivableAcres": float(resolved_non_cult_dec) if resolved_non_cult_dec is not None else (0.0 if resolved_total_dec is not None else None),
        "latitude": float(reg_lat) if reg_lat is not None else None,
        "longitude": float(reg_lon) if reg_lon is not None else None,
        "locationPermissionStatus": reg_perm,
        "locationSource": reg_loc_src,
        "soilType": req.soilType,
        "soilTestInfo": (req.soilTestInfo or "").strip(),
        "waterAvailability": req.water,
        "irrigationFacilities": (req.irrigationFacilities or "").strip(),
        "waterSource": (req.waterSource or "").strip(),
        "farmingExperience": (req.farmingExperience or "").strip(),
        "farmingType": (req.farmingType or "").strip(),
        "currentCrop": derived_current_crop,
        "season": req.season or "Kharif 2026",
        "language": req.language or "English",
        "initialCrops": validated_initial_crops,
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
    new_uid = f"farmer_{uuid.uuid4().hex[:8]}"
    now_iso = datetime.now(timezone.utc).isoformat()
    initial_allocs = [
        {
            **dict(item),
            "farmerId": new_uid,
            "plotId": "",
            "plotName": "",
            "createdAt": now_iso,
            "updatedAt": now_iso,
        }
        for item in (pending.get("initialCrops") or [])
        if isinstance(item, dict) and item.get("cropName")
    ]
    farmer_data = {
        "id": new_uid,
        "name": pending["name"],
        "mobile": pending["mobile"],
        "phone": f"+91 {pending['mobile'][-10:]}",
        "email": pending["email"],
        "password": pending["password_hash"],
        "country": pending.get("country", "India"),
        "state": pending["state"],
        "district": pending["district"],
        "taluka": pending.get("taluka", ""),
        "village": pending["village"],
        "farmArea": pending["farmArea"],
        "totalFarmAcres": pending.get("totalFarmAcres"),
        "cultivableAcres": pending.get("cultivableAcres"),
        "nonCultivableAcres": pending.get("nonCultivableAcres"),
        "latitude": pending.get("latitude"),
        "longitude": pending.get("longitude"),
        "locationPermissionStatus": pending.get("locationPermissionStatus", "unknown"),
        "locationSource": pending.get("locationSource", "manual"),
        "soilType": pending["soilType"],
        "soilTestInfo": pending.get("soilTestInfo", ""),
        "waterAvailability": pending["waterAvailability"],
        "irrigationFacilities": pending.get("irrigationFacilities", ""),
        "waterSource": pending.get("waterSource", ""),
        "farmingExperience": pending.get("farmingExperience", ""),
        "farmingType": pending.get("farmingType", ""),
        "currentCrop": pending.get("currentCrop", ""),
        "season": pending["season"],
        "language": pending["language"],
        "allocations": initial_allocs,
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
    safe_profile = (
        {k: v for k, v in farmer_data.items() if k != "password"}
        if is_database_configured()
        else _enrich_json_profile(farmer_data)
    )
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

    safe_profile = (
        {k: v for k, v in farmer_data.items() if k != "password"}
        if use_db
        else _enrich_json_profile(farmer_data)
    )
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
    safe_profile = (
        {k: v for k, v in farmer_data.items() if k != "password"}
        if is_database_configured()
        else _enrich_json_profile(farmer_data)
    )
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
    safe_profile = (
        {k: v for k, v in farmer.items() if k != "password"}
        if is_database_configured()
        else _enrich_json_profile(farmer)
    )
    return {"authenticated": True, "farmer": safe_profile}

def _enrich_json_profile(farmer: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure JSON fallback farmer objects expose identical acreage, plot, and location fields as DB profiles."""
    safe = {k: v for k, v in farmer.items() if k != "password"}
    total_acres = safe.get("totalFarmAcres")
    if total_acres is not None:
        total_dec = parse_acreage_decimal(total_acres, allow_zero=True)
    elif safe.get("farmArea"):
        try:
            total_dec = parse_acreage_decimal(safe.get("farmArea"), allow_zero=True)
        except HTTPException:
            total_dec = None
    else:
        total_dec = None
    cult_dec = parse_acreage_decimal(safe.get("cultivableAcres"), allow_zero=True) if safe.get("cultivableAcres") is not None else None
    non_cult_dec = parse_acreage_decimal(safe.get("nonCultivableAcres"), allow_zero=True) if safe.get("nonCultivableAcres") is not None else None
    plots = safe.get("plots") if isinstance(safe.get("plots"), list) else []
    plot_name_map = {p.get("id"): p.get("plotName", "") for p in plots if isinstance(p, dict) and p.get("id")}
    raw_allocs = safe.get("allocations") if isinstance(safe.get("allocations"), list) else []
    allocs = []
    for a in raw_allocs:
        if not isinstance(a, dict):
            continue
        item = dict(a)
        pid = str(item.get("plotId") or "")
        item["plotId"] = pid
        item["plotName"] = plot_name_map.get(pid, "") if pid else ""
        item.setdefault("variety", "")
        sowing = item.get("plantingDate") or item.get("sowingDate") or ""
        item["plantingDate"] = sowing
        item["sowingDate"] = sowing
        item.setdefault("expectedHarvestDate", "")
        item.setdefault("currentGrowthStage", "")
        irr = item.get("irrigationInfo") or item.get("irrigationMethod") or ""
        item["irrigationInfo"] = irr
        item["irrigationMethod"] = irr
        allocs.append(item)

    summary = compute_land_summary(
        total_dec,
        allocs,
        plots,
        cultivable_acres=cult_dec,
        non_cultivable_acres=non_cult_dec,
    )
    safe["totalFarmAcres"] = summary["totalAcres"]
    safe["cultivableAcres"] = summary["cultivableAcres"]
    safe["nonCultivableAcres"] = summary["nonCultivableAcres"]
    safe["allocatedAcres"] = summary["allocatedAcres"]
    safe["occupiedAcres"] = summary["occupiedAcres"]
    safe["remainingAcres"] = summary["remainingAcres"]
    safe["plotCount"] = summary["plotCount"]
    safe["totalPlotAcres"] = summary["totalPlotAcres"]
    safe["plots"] = plots
    safe["allocations"] = summary["allocations"]
    if not safe.get("farmArea") and total_dec is not None:
        safe["farmArea"] = format_farm_area_label(total_dec)
    if not safe.get("country"):
        safe["country"] = "India"
    safe.setdefault("taluka", "")
    safe.setdefault("irrigationFacilities", "")
    safe.setdefault("waterSource", "")
    safe.setdefault("farmingExperience", "")
    safe.setdefault("farmingType", "")
    safe.setdefault("soilTestInfo", "")
    safe.setdefault("latitude", None)
    safe.setdefault("longitude", None)
    safe.setdefault("locationPermissionStatus", "unknown")
    safe.setdefault("locationSource", "manual")
    raw_prefs = safe.get("preferences") if isinstance(safe.get("preferences"), dict) else {}
    saved_mode = safe.get("appMode") or raw_prefs.get("appMode")
    safe["preferences"] = {
        "preferredLanguage": raw_prefs.get("preferredLanguage") or safe.get("language") or "English",
        "weatherLocation": raw_prefs.get("weatherLocation") or safe.get("weatherLocation") or "",
        "preferredChatModel": raw_prefs.get("preferredChatModel") or "",
        "theme": raw_prefs.get("theme") or "light",
        "appMode": saved_mode if saved_mode in ("daily_use", "my_farm") else None,
    }
    return safe


@router.get("/farmer/dashboard-summary")
def get_farmer_dashboard_summary(authorization: Optional[str] = Header(None)):
    _, user_email, farmer = get_authenticated_farmer(authorization)
    if is_database_configured():
        return db_get_dashboard_summary(user_email)
    return build_farm_dashboard_summary(_enrich_json_profile(farmer))


@router.get("/farmer/profile")
def get_farmer_profile(authorization: Optional[str] = Header(None)):
    _, _, farmer = get_authenticated_farmer(authorization)
    if is_database_configured():
        return {k: v for k, v in farmer.items() if k != "password"}
    return _enrich_json_profile(farmer)


@router.put("/farmer/profile")
def update_farmer_profile(req: FarmerProfileUpdateRequest, authorization: Optional[str] = Header(None)):
    raw_updates = req.model_dump(exclude_unset=True)
    if "water" in raw_updates and "waterAvailability" not in raw_updates:
        raw_updates["waterAvailability"] = raw_updates["water"]
    # Never allow unverified identity/credential mutations through profile update
    updates = {k: v for k, v in raw_updates.items() if k not in _PROTECTED_IDENTITY_FIELDS}

    if is_database_configured():
        _, user_email, _ = get_authenticated_farmer(authorization)
        farmer = db_update_farmer_profile(user_email, updates)
        return {k: v for k, v in farmer.items() if k != "password"}

    with _JSON_FARMERS_LOCK:
        farmers, user_email, farmer = get_authenticated_farmer(authorization)
        allocs = farmer.get("allocations") if isinstance(farmer.get("allocations"), list) else []
        plots = farmer.get("plots") if isinstance(farmer.get("plots"), list) else []
        if any(k in updates for k in ("totalFarmAcres", "farmArea", "cultivableAcres", "nonCultivableAcres")):
            cur_enriched = _enrich_json_profile(farmer)
            cur_total = Decimal(str(cur_enriched["totalFarmAcres"])) if cur_enriched.get("totalFarmAcres") is not None else None
            cur_cult = Decimal(str(cur_enriched["cultivableAcres"])) if cur_enriched.get("cultivableAcres") is not None else None
            cur_non_cult = Decimal(str(cur_enriched["nonCultivableAcres"])) if cur_enriched.get("nonCultivableAcres") is not None else None
            next_total: Optional[Decimal] = cur_total
            if "totalFarmAcres" in updates or "farmArea" in updates:
                if updates.get("totalFarmAcres") is not None:
                    next_total = parse_acreage_decimal(updates["totalFarmAcres"], allow_zero=True)
                elif updates.get("farmArea") is not None:
                    next_total = parse_acreage_decimal(updates["farmArea"], allow_zero=True)
                elif ("farmArea" in updates and updates["farmArea"] is None) or (
                    "totalFarmAcres" in updates and updates["totalFarmAcres"] is None
                ):
                    next_total = None

            resolved_total, next_cult, next_non_cult = resolve_land_breakdown(
                total_acres=next_total,
                cultivable_raw=updates.get("cultivableAcres"),
                non_cultivable_raw=updates.get("nonCultivableAcres"),
                cultivable_supplied="cultivableAcres" in updates,
                non_cultivable_supplied="nonCultivableAcres" in updates,
                current_cultivable=cur_cult,
                current_non_cultivable=cur_non_cult,
            )

            active_allocated = sum(
                (Decimal(str(a.get("allocatedAcres") or 0)) for a in allocs if a.get("cropStatus") in ACTIVE_ALLOCATION_STATUSES),
                Decimal("0.00"),
            )
            total_plot_acres = sum((Decimal(str(p.get("acres") or 0)) for p in plots), Decimal("0.00"))
            if resolved_total is not None and resolved_total < active_allocated:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Total farm acreage ({resolved_total} acres) cannot be less than your active/planned crop "
                        f"allocations ({active_allocated:.2f} acres). Adjust crop allocations first."
                    ),
                )
            eff_cult = next_cult if next_cult is not None else resolved_total
            if eff_cult is not None and eff_cult < active_allocated:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Cultivable land ({eff_cult} acres) cannot be less than your active/planned crop "
                        f"allocations ({active_allocated:.2f} acres). Adjust crop allocations first."
                    ),
                )
            if resolved_total is not None and resolved_total < total_plot_acres:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Total farm acreage ({resolved_total} acres) cannot be less than your defined farm plots "
                        f"({total_plot_acres:.2f} acres). Adjust plot acreages first."
                    ),
                )
            if resolved_total is not None:
                updates["totalFarmAcres"] = float(resolved_total)
                updates["cultivableAcres"] = float(next_cult) if next_cult is not None else float(resolved_total)
                updates["nonCultivableAcres"] = float(next_non_cult) if next_non_cult is not None else 0.0
                explicit_label = str(updates.get("farmArea") or "").strip()
                if not explicit_label:
                    updates["farmArea"] = format_farm_area_label(resolved_total)
            elif ("farmArea" in updates and updates["farmArea"] is None) or (
                "totalFarmAcres" in updates and updates["totalFarmAcres"] is None
            ):
                if active_allocated > Decimal("0.00") or total_plot_acres > Decimal("0.00"):
                    raise HTTPException(
                        status_code=422,
                        detail=(
                            f"Cannot clear farm acreage while {active_allocated:.2f} crop acres or "
                            f"{total_plot_acres:.2f} plot acres are configured."
                        ),
                    )
                updates["totalFarmAcres"] = None
                updates["farmArea"] = None
                updates["cultivableAcres"] = None
                updates["nonCultivableAcres"] = None

        if any(k in updates for k in ("latitude", "longitude", "locationPermissionStatus", "locationSource")):
            lat, lon, perm, loc_src = validate_location_fields(
                updates,
                current_lat=farmer.get("latitude"),
                current_lon=farmer.get("longitude"),
                current_perm=str(farmer.get("locationPermissionStatus") or "unknown"),
                current_source=str(farmer.get("locationSource") or "manual"),
            )
            updates["latitude"] = float(lat) if lat is not None else None
            updates["longitude"] = float(lon) if lon is not None else None
            updates["locationPermissionStatus"] = perm
            updates["locationSource"] = loc_src

        if updates.get("appMode") in ("daily_use", "my_farm"):
            existing_prefs = dict(farmer.get("preferences")) if isinstance(farmer.get("preferences"), dict) else {}
            existing_prefs["appMode"] = updates["appMode"]
            updates["preferences"] = existing_prefs
        farmer.update(updates)
        farmers[user_email] = farmer
        if farmer.get("mobile"):
            farmers[farmer["mobile"]] = farmer
        save_farmers(farmers)
        return _enrich_json_profile(farmer)


@router.get("/farmer/plots")
def list_farm_plots(authorization: Optional[str] = Header(None)):
    _, user_email, farmer = get_authenticated_farmer(authorization)
    if is_database_configured():
        return db_list_plots(user_email)
    enriched = _enrich_json_profile(farmer)
    return {
        "plots": enriched["plots"],
        "summary": compute_land_summary(
            Decimal(str(enriched["totalFarmAcres"])) if enriched["totalFarmAcres"] is not None else None,
            enriched["allocations"],
            enriched["plots"],
        ),
    }


@router.post("/farmer/plots", status_code=201)
def create_farm_plot(req: FarmPlotCreateRequest, authorization: Optional[str] = Header(None)):
    payload = req.model_dump()
    if is_database_configured():
        _, user_email, _ = get_authenticated_farmer(authorization)
        return db_create_plot(user_email, payload)

    with _JSON_FARMERS_LOCK:
        farmers, user_email, farmer = get_authenticated_farmer(authorization)
        enriched = _enrich_json_profile(farmer)
        total_dec = Decimal(str(enriched["totalFarmAcres"])) if enriched["totalFarmAcres"] is not None else None
        plot_acres = parse_acreage_decimal(payload["acres"], allow_zero=False)
        assert plot_acres is not None
        if total_dec is None or total_dec <= Decimal("0.00"):
            raise HTTPException(status_code=422, detail="Please set your total farm acreage before adding plots.")
        plots = list(enriched["plots"])
        used_plot_acres = sum((Decimal(str(p.get("acres") or 0)) for p in plots), Decimal("0.00"))
        if used_plot_acres + plot_acres > total_dec:
            raise HTTPException(
                status_code=422,
                detail=f"Plot area ({plot_acres} acres) exceeds unassigned farm land ({(total_dec - used_plot_acres):.2f} acres).",
            )
        now_iso = datetime.now(timezone.utc).isoformat()
        plot_obj = {
            "id": f"plot_{uuid.uuid4().hex[:12]}",
            "farmerId": farmer.get("id") or user_email,
            "plotName": payload["plotName"].strip(),
            "acres": float(plot_acres),
            "soilType": (payload.get("soilType") or "").strip(),
            "waterAvailability": (payload.get("waterAvailability") or "").strip(),
            "irrigationFacility": (payload.get("irrigationFacility") or "").strip(),
            "waterSource": (payload.get("waterSource") or "").strip(),
            "notes": (payload.get("notes") or "").strip(),
            "createdAt": now_iso,
            "updatedAt": now_iso,
        }
        updated_plots = [plot_obj, *plots]
        farmer["plots"] = updated_plots
        farmers[user_email] = farmer
        if farmer.get("mobile"):
            farmers[farmer["mobile"]] = farmer
        save_farmers(farmers)
        enriched_after = _enrich_json_profile(farmer)
        return {
            "plot": plot_obj,
            "plots": updated_plots,
            "summary": compute_land_summary(total_dec, enriched_after["allocations"], updated_plots),
        }


@router.put("/farmer/plots/{plot_id}")
def update_farm_plot(plot_id: str, req: FarmPlotUpdateRequest, authorization: Optional[str] = Header(None)):
    payload = req.model_dump(exclude_unset=True)
    if is_database_configured():
        _, user_email, _ = get_authenticated_farmer(authorization)
        return db_update_plot(user_email, plot_id, payload)

    with _JSON_FARMERS_LOCK:
        farmers, user_email, farmer = get_authenticated_farmer(authorization)
        enriched = _enrich_json_profile(farmer)
        plots = list(enriched["plots"])
        target = next((p for p in plots if p.get("id") == plot_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Farm plot was not found for this farmer.")
        next_acres = (
            parse_acreage_decimal(payload["acres"], allow_zero=False)
            if payload.get("acres") is not None
            else Decimal(str(target["acres"]))
        )
        assert next_acres is not None
        total_dec = Decimal(str(enriched["totalFarmAcres"])) if enriched["totalFarmAcres"] is not None else None
        if total_dec is None or total_dec <= Decimal("0.00"):
            raise HTTPException(status_code=422, detail="Please set your total farm acreage first.")
        other_sum = sum((Decimal(str(p["acres"])) for p in plots if p.get("id") != plot_id), Decimal("0.00"))
        if other_sum + next_acres > total_dec:
            raise HTTPException(
                status_code=422,
                detail=f"Updated plot area ({next_acres} acres) exceeds available farm land ({(total_dec - other_sum):.2f} acres).",
            )
        allocs = enriched["allocations"]
        linked_used = sum(
            (
                Decimal(str(a["allocatedAcres"]))
                for a in allocs
                if a.get("plotId") == plot_id and a.get("cropStatus") in ACTIVE_ALLOCATION_STATUSES
            ),
            Decimal("0.00"),
        )
        if next_acres < linked_used:
            raise HTTPException(
                status_code=422,
                detail=f"Plot area ({next_acres} acres) cannot be smaller than crops assigned to this plot ({linked_used:.2f} acres).",
            )
        if payload.get("plotName") is not None:
            target["plotName"] = payload["plotName"].strip()
        target["acres"] = float(next_acres)
        for key in ("soilType", "waterAvailability", "irrigationFacility", "waterSource", "notes"):
            if key in payload:
                target[key] = (payload.get(key) or "").strip()
        target["updatedAt"] = datetime.now(timezone.utc).isoformat()
        farmer["plots"] = plots
        farmers[user_email] = farmer
        if farmer.get("mobile"):
            farmers[farmer["mobile"]] = farmer
        save_farmers(farmers)
        enriched_after = _enrich_json_profile(farmer)
        return {
            "plot": target,
            "plots": plots,
            "summary": compute_land_summary(total_dec, enriched_after["allocations"], plots),
        }


@router.delete("/farmer/plots/{plot_id}")
def delete_farm_plot(
    plot_id: str,
    confirm: bool = Query(default=False),
    authorization: Optional[str] = Header(None),
):
    if is_database_configured():
        _, user_email, _ = get_authenticated_farmer(authorization)
        return db_delete_plot(user_email, plot_id, confirm=confirm)

    with _JSON_FARMERS_LOCK:
        farmers, user_email, farmer = get_authenticated_farmer(authorization)
        enriched = _enrich_json_profile(farmer)
        plots = list(enriched["plots"])
        target = next((p for p in plots if p.get("id") == plot_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Farm plot was not found for this farmer.")
        allocs = list(farmer.get("allocations") or [])
        linked = [a for a in allocs if a.get("plotId") == plot_id]
        if linked and not confirm:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "CONFIRMATION_REQUIRED",
                    "message": f"Plot '{target['plotName']}' has {len(linked)} linked crop allocation(s). Confirming will remove the plot while preserving your crop allocations.",
                    "affected_crops": [a.get("cropName", "") for a in linked],
                },
            )
        for a in linked:
            a["plotId"] = ""
        remaining_plots = [p for p in plots if p.get("id") != plot_id]
        farmer["plots"] = remaining_plots
        farmer["allocations"] = allocs
        farmers[user_email] = farmer
        if farmer.get("mobile"):
            farmers[farmer["mobile"]] = farmer
        save_farmers(farmers)
        total_dec = Decimal(str(enriched["totalFarmAcres"])) if enriched["totalFarmAcres"] is not None else None
        enriched_after = _enrich_json_profile(farmer)
        return {
            "deletedId": plot_id,
            "plots": remaining_plots,
            "summary": compute_land_summary(total_dec, enriched_after["allocations"], remaining_plots),
        }


@router.get("/farmer/allocations")
def list_farm_allocations(authorization: Optional[str] = Header(None)):
    _, user_email, farmer = get_authenticated_farmer(authorization)
    if is_database_configured():
        return db_list_allocations(user_email)
    enriched = _enrich_json_profile(farmer)
    return {
        "totalAcres": enriched["totalFarmAcres"],
        "cultivableAcres": enriched["cultivableAcres"],
        "nonCultivableAcres": enriched["nonCultivableAcres"],
        "allocatedAcres": enriched["allocatedAcres"],
        "occupiedAcres": enriched["occupiedAcres"],
        "remainingAcres": enriched["remainingAcres"],
        "plotCount": enriched["plotCount"],
        "totalPlotAcres": enriched["totalPlotAcres"],
        "allocations": enriched["allocations"],
    }


@router.post("/farmer/allocations", status_code=201)
def create_farm_allocation(
    req: CropAllocationCreateRequest,
    authorization: Optional[str] = Header(None),
):
    payload = req.model_dump()
    if is_database_configured():
        _, user_email, _ = get_authenticated_farmer(authorization)
        return db_create_allocation(user_email, payload)

    with _JSON_FARMERS_LOCK:
        farmers, user_email, farmer = get_authenticated_farmer(authorization)
        enriched = _enrich_json_profile(farmer)
        total_dec = (
            Decimal(str(enriched["totalFarmAcres"]))
            if enriched["totalFarmAcres"] is not None
            else None
        )
        cult_dec = (
            Decimal(str(enriched["cultivableAcres"]))
            if enriched.get("cultivableAcres") is not None
            else total_dec
        )
        non_cult_dec = (
            Decimal(str(enriched["nonCultivableAcres"]))
            if enriched.get("nonCultivableAcres") is not None
            else None
        )
        new_acres = parse_acreage_decimal(payload["allocatedAcres"], allow_zero=False)
        assert new_acres is not None
        raw_sowing = payload.get("plantingDate") if payload.get("plantingDate") not in (None, "") else payload.get("sowingDate")
        planting_dt = parse_planting_date(raw_sowing)
        harvest_dt = parse_expected_harvest_date(payload.get("expectedHarvestDate"))
        if planting_dt and harvest_dt and harvest_dt < planting_dt:
            raise HTTPException(
                status_code=422,
                detail="Expected harvesting date cannot be earlier than the sowing date.",
            )
        raw_irr = payload.get("irrigationInfo") if payload.get("irrigationInfo") not in (None, "") else payload.get("irrigationMethod")
        plot_id_clean = (payload.get("plotId") or "").strip()
        plots = enriched["plots"]
        selected_plot = next((p for p in plots if p.get("id") == plot_id_clean), None) if plot_id_clean else None
        if plot_id_clean and not selected_plot:
            raise HTTPException(status_code=404, detail="Selected farm plot was not found for this farmer.")

        allocs = list(enriched["allocations"])
        if payload["cropStatus"] in ACTIVE_ALLOCATION_STATUSES:
            if cult_dec is None or cult_dec <= Decimal("0.00"):
                raise HTTPException(
                    status_code=422,
                    detail="Please set your cultivable farm acreage in your farmer profile before allocating crops.",
                )
            active_sum = sum(
                (Decimal(str(a["allocatedAcres"])) for a in allocs if a.get("cropStatus") in ACTIVE_ALLOCATION_STATUSES),
                Decimal("0.00"),
            )
            remaining = cult_dec - active_sum
            if active_sum + new_acres > cult_dec:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Allocation of {new_acres} acres exceeds remaining land ({remaining:.2f} cultivable acres available "
                        f"out of {cult_dec:.2f} cultivable acres)."
                    ),
                )
            if selected_plot is not None:
                plot_cap = Decimal(str(selected_plot.get("acres") or 0))
                plot_used = sum(
                    (
                        Decimal(str(a["allocatedAcres"]))
                        for a in allocs
                        if a.get("plotId") == plot_id_clean and a.get("cropStatus") in ACTIVE_ALLOCATION_STATUSES
                    ),
                    Decimal("0.00"),
                )
                if plot_used + new_acres > plot_cap:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Allocation of {new_acres} acres exceeds remaining capacity on plot '{selected_plot.get('plotName')}' ({(plot_cap - plot_used):.2f} acres available).",
                    )

        now_iso = datetime.now(timezone.utc).isoformat()
        sowing_iso = planting_dt.isoformat() if planting_dt else ""
        harvest_iso = harvest_dt.isoformat() if harvest_dt else ""
        irr_clean = (raw_irr or "").strip()
        alloc_obj = {
            "id": f"alloc_{uuid.uuid4().hex[:12]}",
            "farmerId": farmer.get("id") or user_email,
            "plotId": plot_id_clean,
            "plotName": selected_plot.get("plotName", "") if selected_plot else "",
            "cropId": (payload.get("cropId") or "").strip(),
            "cropName": payload["cropName"].strip(),
            "variety": (payload.get("variety") or "").strip(),
            "allocatedAcres": float(new_acres),
            "season": (payload.get("season") or "").strip(),
            "plantingDate": sowing_iso,
            "sowingDate": sowing_iso,
            "expectedHarvestDate": harvest_iso,
            "currentGrowthStage": (payload.get("currentGrowthStage") or "").strip(),
            "cropStatus": payload["cropStatus"],
            "irrigationInfo": irr_clean,
            "irrigationMethod": irr_clean,
            "soilNotes": (payload.get("soilNotes") or "").strip(),
            "confirmed": bool(payload.get("confirmed", True)),
            "createdAt": now_iso,
            "updatedAt": now_iso,
        }
        updated_allocs = [alloc_obj, *allocs]
        farmer["allocations"] = updated_allocs
        farmers[user_email] = farmer
        if farmer.get("mobile"):
            farmers[farmer["mobile"]] = farmer
        save_farmers(farmers)
        return {
            "allocation": alloc_obj,
            "summary": compute_land_summary(
                total_dec,
                updated_allocs,
                plots,
                cultivable_acres=cult_dec,
                non_cultivable_acres=non_cult_dec,
            ),
        }


@router.put("/farmer/allocations/{allocation_id}")
def update_farm_allocation(
    allocation_id: str,
    req: CropAllocationUpdateRequest,
    authorization: Optional[str] = Header(None),
):
    payload = req.model_dump(exclude_unset=True)
    if is_database_configured():
        _, user_email, _ = get_authenticated_farmer(authorization)
        return db_update_allocation(user_email, allocation_id, payload)

    with _JSON_FARMERS_LOCK:
        farmers, user_email, farmer = get_authenticated_farmer(authorization)
        enriched = _enrich_json_profile(farmer)
        allocs = list(enriched["allocations"])
        plots = enriched["plots"]
        target = next((a for a in allocs if a.get("id") == allocation_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Crop allocation was not found for this farmer.")

        next_status = str(payload.get("cropStatus") or target["cropStatus"]).lower()
        next_acres = (
            parse_acreage_decimal(payload["allocatedAcres"], allow_zero=False)
            if payload.get("allocatedAcres") is not None
            else Decimal(str(target["allocatedAcres"]))
        )
        assert next_acres is not None
        next_crop_name = str(payload.get("cropName") or target["cropName"]).strip()
        next_plot_id = (payload.get("plotId") or "").strip() if "plotId" in payload else str(target.get("plotId") or "")
        selected_plot = next((p for p in plots if p.get("id") == next_plot_id), None) if next_plot_id else None
        if next_plot_id and not selected_plot:
            raise HTTPException(status_code=404, detail="Selected farm plot was not found for this farmer.")

        affects_other_plans = (
            next_crop_name != target["cropName"]
            or float(next_acres) != float(target["allocatedAcres"])
            or next_status != target["cropStatus"]
            or (payload.get("season") is not None and payload.get("season") != target.get("season"))
        )
        affected_plans = detect_dependent_plans(farmer)
        if affects_other_plans and affected_plans and not bool(payload.get("confirm", False)):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "CONFIRMATION_REQUIRED",
                    "message": (
                        "Updating this crop allocation may affect your existing farm plans "
                        f"({', '.join(affected_plans)}). Please confirm to apply the change."
                    ),
                    "affected_plans": affected_plans,
                },
            )

        total_dec = (
            Decimal(str(enriched["totalFarmAcres"]))
            if enriched["totalFarmAcres"] is not None
            else None
        )
        cult_dec = (
            Decimal(str(enriched["cultivableAcres"]))
            if enriched.get("cultivableAcres") is not None
            else total_dec
        )
        non_cult_dec = (
            Decimal(str(enriched["nonCultivableAcres"]))
            if enriched.get("nonCultivableAcres") is not None
            else None
        )
        if next_status in ACTIVE_ALLOCATION_STATUSES:
            if cult_dec is None or cult_dec <= Decimal("0.00"):
                raise HTTPException(status_code=422, detail="Please set your cultivable farm acreage first.")
            other_sum = sum(
                (
                    Decimal(str(a["allocatedAcres"]))
                    for a in allocs
                    if a.get("id") != allocation_id and a.get("cropStatus") in ACTIVE_ALLOCATION_STATUSES
                ),
                Decimal("0.00"),
            )
            if other_sum + next_acres > cult_dec:
                raise HTTPException(
                    status_code=422,
                    detail=f"Updated allocation ({next_acres} acres) exceeds remaining land ({(cult_dec - other_sum):.2f} cultivable acres available).",
                )
            if selected_plot is not None:
                plot_cap = Decimal(str(selected_plot.get("acres") or 0))
                other_plot_used = sum(
                    (
                        Decimal(str(a["allocatedAcres"]))
                        for a in allocs
                        if a.get("id") != allocation_id and a.get("plotId") == next_plot_id and a.get("cropStatus") in ACTIVE_ALLOCATION_STATUSES
                    ),
                    Decimal("0.00"),
                )
                if other_plot_used + next_acres > plot_cap:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Updated allocation ({next_acres} acres) exceeds remaining capacity on plot '{selected_plot.get('plotName')}' ({(plot_cap - other_plot_used):.2f} acres available).",
                    )

        next_sowing_dt = parse_planting_date(
            payload.get("plantingDate") if "plantingDate" in payload else (payload.get("sowingDate") if "sowingDate" in payload else (target.get("plantingDate") or target.get("sowingDate")))
        )
        next_harvest_dt = parse_expected_harvest_date(
            payload.get("expectedHarvestDate") if "expectedHarvestDate" in payload else target.get("expectedHarvestDate")
        )
        if next_sowing_dt and next_harvest_dt and next_harvest_dt < next_sowing_dt:
            raise HTTPException(
                status_code=422,
                detail="Expected harvesting date cannot be earlier than the sowing date.",
            )

        if "plotId" in payload:
            target["plotId"] = next_plot_id
            target["plotName"] = selected_plot.get("plotName", "") if selected_plot else ""
        if "cropId" in payload:
            target["cropId"] = (payload.get("cropId") or "").strip()
        target["cropName"] = next_crop_name
        if "variety" in payload:
            target["variety"] = (payload.get("variety") or "").strip()
        target["allocatedAcres"] = float(next_acres)
        target["cropStatus"] = next_status
        if "season" in payload:
            target["season"] = (payload.get("season") or "").strip()
        if "plantingDate" in payload or "sowingDate" in payload:
            sowing_iso = next_sowing_dt.isoformat() if next_sowing_dt else ""
            target["plantingDate"] = sowing_iso
            target["sowingDate"] = sowing_iso
        if "expectedHarvestDate" in payload:
            target["expectedHarvestDate"] = next_harvest_dt.isoformat() if next_harvest_dt else ""
        if "currentGrowthStage" in payload:
            target["currentGrowthStage"] = (payload.get("currentGrowthStage") or "").strip()
        if "irrigationInfo" in payload or "irrigationMethod" in payload:
            raw_irr = payload.get("irrigationInfo") if "irrigationInfo" in payload else payload.get("irrigationMethod")
            irr_clean = (raw_irr or "").strip()
            target["irrigationInfo"] = irr_clean
            target["irrigationMethod"] = irr_clean
        if "soilNotes" in payload:
            target["soilNotes"] = (payload.get("soilNotes") or "").strip()
        if "confirmed" in payload and payload["confirmed"] is not None:
            target["confirmed"] = bool(payload["confirmed"])
        target["updatedAt"] = datetime.now(timezone.utc).isoformat()

        farmer["allocations"] = allocs
        farmers[user_email] = farmer
        if farmer.get("mobile"):
            farmers[farmer["mobile"]] = farmer
        save_farmers(farmers)
        return {
            "allocation": target,
            "summary": compute_land_summary(
                total_dec,
                allocs,
                plots,
                cultivable_acres=cult_dec,
                non_cultivable_acres=non_cult_dec,
            ),
        }


@router.delete("/farmer/allocations/{allocation_id}")
def delete_farm_allocation(
    allocation_id: str,
    confirm: bool = Query(default=False),
    authorization: Optional[str] = Header(None),
):
    if is_database_configured():
        _, user_email, _ = get_authenticated_farmer(authorization)
        return db_delete_allocation(user_email, allocation_id, confirm=confirm)

    with _JSON_FARMERS_LOCK:
        farmers, user_email, farmer = get_authenticated_farmer(authorization)
        enriched = _enrich_json_profile(farmer)
        allocs = list(enriched["allocations"])
        target = next((a for a in allocs if a.get("id") == allocation_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Crop allocation was not found for this farmer.")

        affected_plans = detect_dependent_plans(farmer)
        if affected_plans and not confirm:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "CONFIRMATION_REQUIRED",
                    "message": (
                        "Deleting this crop allocation may affect your existing farm plans "
                        f"({', '.join(affected_plans)}). Please confirm to delete it."
                    ),
                    "affected_plans": affected_plans,
                },
            )

        remaining_allocs = [a for a in allocs if a.get("id") != allocation_id]
        total_dec = (
            Decimal(str(enriched["totalFarmAcres"]))
            if enriched["totalFarmAcres"] is not None
            else None
        )
        cult_dec = (
            Decimal(str(enriched["cultivableAcres"]))
            if enriched.get("cultivableAcres") is not None
            else total_dec
        )
        non_cult_dec = (
            Decimal(str(enriched["nonCultivableAcres"]))
            if enriched.get("nonCultivableAcres") is not None
            else None
        )
        farmer["allocations"] = remaining_allocs
        farmers[user_email] = farmer
        if farmer.get("mobile"):
            farmers[farmer["mobile"]] = farmer
        save_farmers(farmers)
        return {
            "deletedId": allocation_id,
            "summary": compute_land_summary(
                total_dec,
                remaining_allocs,
                enriched.get("plots"),
                cultivable_acres=cult_dec,
                non_cultivable_acres=non_cult_dec,
            ),
        }


@router.get("/location/reverse-geocode")
async def reverse_geocode_location(
    lat: float = Query(ge=-90.0, le=90.0),
    lon: float = Query(ge=-180.0, le=180.0),
):
    """Best-effort free OpenStreetMap Nominatim lookup for GPS coordinates chosen with explicit user consent."""
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            res = await client.get(
                "https://nominatim.openstreetmap.org/reverse",
                params={"format": "jsonv2", "lat": f"{lat:.6f}", "lon": f"{lon:.6f}", "zoom": 12, "addressdetails": 1},
                headers={"User-Agent": "AgroTechAI/1.0 (https://agrotech-xi-blond.vercel.app)", "Accept-Language": "en"},
            )
        if res.status_code != 200:
            return {"resolved": False, "source": "nominatim", "message": "Reverse geocoding unavailable; please confirm manual fields."}
        addr = (res.json() or {}).get("address") or {}
        district_raw = addr.get("state_district") or addr.get("county") or addr.get("city") or ""
        district_clean = re.sub(r"\s+district$", "", str(district_raw), flags=re.IGNORECASE).strip()
        village_raw = addr.get("village") or addr.get("town") or addr.get("suburb") or addr.get("hamlet") or ""
        taluka_raw = addr.get("subdistrict") or addr.get("county") or ""
        return {
            "resolved": True,
            "source": "nominatim",
            "state": str(addr.get("state") or "").strip(),
            "district": district_clean,
            "taluka": str(taluka_raw).strip(),
            "village": str(village_raw).strip(),
        }
    except Exception:
        return {"resolved": False, "source": "nominatim", "message": "Could not resolve address automatically; please enter manually."}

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
    authorization: Optional[str] = Header(default=None),
):
    if not req.confirmed:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONFIRMATION_REQUIRED",
                "message": "Please review and explicitly confirm your final crop plan before saving.",
            },
        )
    if not req.final_plan:
        raise HTTPException(status_code=422, detail="Final crop plan must contain at least one selected crop.")

    req_data = req.model_dump()
    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        record = {
            "id": f"recommendation_{uuid.uuid4().hex[:12]}",
            "farmerId": farmer.get("id") or farmer.get("farmerId") or user_email,
            "createdAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "confirmed": True,
            "farmDetails": req_data["farm_details"],
            "farm_details": req_data["farm_details"],
            "budget": req_data["budget"],
            "farmerSelectedCrops": req_data["farmer_selected_crops"],
            "farmer_selected_crops": req_data["farmer_selected_crops"],
            "aiAlternatives": req_data["ai_alternatives"],
            "ai_alternatives": req_data["ai_alternatives"],
            "finalPlan": req_data["final_plan"],
            "final_plan": req_data["final_plan"],
            "financialSummary": {**req_data["financial_summary"], "confirmed": True},
            "financial_summary": {**req_data["financial_summary"], "confirmed": True},
        }
        return db_save_confirmed_crop_plan(
            user_email,
            record,
            apply_to_allocations=req.apply_to_allocations,
            overwrite_existing_allocations=req.overwrite_existing_allocations,
        )

    with _JSON_FARMERS_LOCK:
        farmers, user_email, farmer = get_authenticated_farmer(authorization)
        enriched = _enrich_json_profile(farmer)
        plots = list(enriched["plots"])
        plots_by_id = {p.get("id"): p for p in plots}
        allocs = list(enriched["allocations"])

        if req.overwrite_existing_allocations and req.apply_to_allocations:
            retained_allocs = [a for a in allocs if a.get("cropStatus") != "planned"]
        else:
            retained_allocs = list(allocs)

        occupied_other = sum(
            (Decimal(str(a["allocatedAcres"])) for a in retained_allocs if a.get("cropStatus") in ACTIVE_ALLOCATION_STATUSES),
            Decimal("0.00"),
        )
        plot_used: Dict[str, Decimal] = {}
        for a in retained_allocs:
            if a.get("plotId") and a.get("cropStatus") in ACTIVE_ALLOCATION_STATUSES:
                pid = a["plotId"]
                plot_used[pid] = plot_used.get(pid, Decimal("0.00")) + Decimal(str(a["allocatedAcres"]))

        plan_total_dec = Decimal("0.00")
        validated_entries: List[Tuple[Dict[str, Any], Decimal, str, str]] = []
        for idx, entry in enumerate(req_data["final_plan"], start=1):
            crop_name = str(entry.get("crop_name") or entry.get("cropName") or "").strip()
            if not crop_name:
                raise HTTPException(status_code=422, detail=f"Plan item #{idx} is missing a crop name.")
            raw_acres = entry.get("acres") if entry.get("acres") is not None else entry.get("allocatedAcres")
            if raw_acres is None:
                raise HTTPException(status_code=422, detail=f"Plan item '{crop_name}' requires a valid acreage greater than 0.")
            acres_dec = parse_acreage_decimal(raw_acres, allow_zero=False)
            assert acres_dec is not None
            plot_id = str(entry.get("plot_id") or entry.get("plotId") or "").strip()
            plot_name = ""
            if plot_id:
                target_plot = plots_by_id.get(plot_id)
                if not target_plot:
                    raise HTTPException(status_code=404, detail=f"Plot '{plot_id}' for '{crop_name}' was not found.")
                plot_name = target_plot.get("plotName", "")
                plot_cap = Decimal(str(target_plot.get("acres") or 0))
                next_used = plot_used.get(plot_id, Decimal("0.00")) + acres_dec
                if next_used > plot_cap:
                    avail = plot_cap - plot_used.get(plot_id, Decimal("0.00"))
                    raise HTTPException(
                        status_code=422,
                        detail=f"Plan allocation for '{crop_name}' ({acres_dec} acres) exceeds remaining capacity on plot '{plot_name}' ({avail:.2f} acres available).",
                    )
                plot_used[plot_id] = next_used
                entry["plot_id"] = plot_id
                entry["plot_name"] = plot_name
            plan_total_dec += acres_dec
            validated_entries.append((entry, acres_dec, plot_id, plot_name))

        total_dec = Decimal(str(enriched["totalFarmAcres"])) if enriched.get("totalFarmAcres") is not None else None
        cult_dec = Decimal(str(enriched["cultivableAcres"])) if enriched.get("cultivableAcres") is not None else total_dec
        if cult_dec is not None:
            if cult_dec <= Decimal("0.00") or (occupied_other + plan_total_dec > cult_dec):
                rem = max(Decimal("0.00"), cult_dec - occupied_other)
                raise HTTPException(
                    status_code=422,
                    detail=f"Total planned acreage ({plan_total_dec} acres) exceeds remaining cultivable land ({rem:.2f} acres).",
                )
        elif req.apply_to_allocations:
            raise HTTPException(status_code=422, detail="Please set your total farm acreage first before applying allocations.")

        fin_summary = {**req_data["financial_summary"], "confirmed": True, "allocated_acres": float(plan_total_dec)}
        record = {
            "id": f"recommendation_{uuid.uuid4().hex[:12]}",
            "farmerId": farmer.get("id") or farmer.get("farmerId") or user_email,
            "createdAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "confirmed": True,
            "budget": req_data["budget"],
            "farmDetails": req_data["farm_details"],
            "farm_details": req_data["farm_details"],
            "farmerSelectedCrops": req_data["farmer_selected_crops"],
            "farmer_selected_crops": req_data["farmer_selected_crops"],
            "aiAlternatives": req_data["ai_alternatives"],
            "ai_alternatives": req_data["ai_alternatives"],
            "finalPlan": req_data["final_plan"],
            "final_plan": req_data["final_plan"],
            "financialSummary": fin_summary,
            "financial_summary": fin_summary,
        }
        records = farmer.get("cropRecommendations", [])
        farmer["cropRecommendations"] = [record, *records] if isinstance(records, list) else [record]

        if req.apply_to_allocations:
            now_iso = datetime.now(timezone.utc).isoformat()
            season_default = str(req_data["farm_details"].get("season") or farmer.get("season") or "").strip()
            new_rows = []
            for entry, acres_dec, plot_id, plot_name in validated_entries:
                crop_name = str(entry.get("crop_name") or entry.get("cropName") or "").strip()
                irr_val = str(entry.get("irrigation_method") or entry.get("irrigation") or "").strip()
                new_rows.append({
                    "id": f"alloc_{uuid.uuid4().hex[:12]}",
                    "farmerId": farmer.get("id") or user_email,
                    "plotId": plot_id,
                    "plotName": plot_name,
                    "cropId": str(entry.get("crop_id") or entry.get("cropId") or "").strip(),
                    "cropName": crop_name,
                    "variety": str(entry.get("variety") or "").strip(),
                    "allocatedAcres": float(acres_dec),
                    "season": str(entry.get("season") or season_default or "").strip(),
                    "plantingDate": "",
                    "sowingDate": "",
                    "currentGrowthStage": "Land Preparation",
                    "cropStatus": "planned",
                    "irrigationInfo": irr_val,
                    "irrigationMethod": irr_val,
                    "soilNotes": str(entry.get("suitability_explanation") or entry.get("considerations") or "").strip(),
                    "confirmed": True,
                    "createdAt": now_iso,
                    "updatedAt": now_iso,
                })
            farmer["allocations"] = new_rows + retained_allocs

        farmers[user_email] = farmer
        if farmer.get("mobile"):
            farmers[farmer["mobile"]] = farmer
        save_farmers(farmers)
        if req.apply_to_allocations:
            enriched_after = _enrich_json_profile(farmer)
            return {
                **record,
                "summary": compute_land_summary(total_dec, enriched_after["allocations"], enriched_after["plots"]),
            }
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


class CropChangePreviewRequest(BaseModel):
    allocation_id: str = Field(..., min_length=1, max_length=100)
    new_crop: str = Field(..., min_length=1, max_length=120)
    proposed_acres: Optional[float] = None
    proposed_sowing_date: Optional[str] = None
    proposed_expected_harvest_date: Optional[str] = None
    plot_id: Optional[str] = None
    season: Optional[str] = None
    reason: Optional[str] = Field(default=None, max_length=400)
    status: Literal["draft", "preview_ready"] = "preview_ready"
    proposal_id: Optional[str] = Field(default=None, max_length=100)
    mode: Optional[Literal["daily_use", "my_farm"]] = None


class CropChangeProposalUpdateRequest(BaseModel):
    new_crop: Optional[str] = Field(default=None, max_length=120)
    proposed_acres: Optional[float] = None
    proposed_sowing_date: Optional[str] = None
    proposed_expected_harvest_date: Optional[str] = None
    plot_id: Optional[str] = None
    season: Optional[str] = None
    reason: Optional[str] = Field(default=None, max_length=400)
    status: Literal["draft", "preview_ready"] = "preview_ready"
    mode: Optional[Literal["daily_use", "my_farm"]] = None


class CropChangeApproveRequest(BaseModel):
    confirmed: bool = False
    mode: Optional[Literal["daily_use", "my_farm"]] = None


class CropChangeRejectRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=400)
    mode: Optional[Literal["daily_use", "my_farm"]] = None


def _assert_my_farm_crop_change_access(
    farmer: Dict[str, Any],
    *,
    request_mode: Optional[str] = None,
    header_mode: Optional[str] = None,
) -> None:
    pref_mode = ""
    prefs = farmer.get("preferences")
    if isinstance(prefs, dict):
        pref_mode = str(prefs.get("appMode") or "").strip().lower()
    if not pref_mode:
        pref_mode = str(farmer.get("appMode") or "").strip().lower()
    effective_mode = (request_mode or "").strip().lower() or (header_mode or "").strip().lower() or pref_mode
    if effective_mode == "daily_use":
        raise HTTPException(
            status_code=403,
            detail="Crop change previews and approvals are farmer-specific actions and are restricted in Daily Use mode. Switch to My Farm mode to manage crop changes.",
        )


def _save_json_farmer_record(farmers: Dict[str, Any], user_email: str, farmer: Dict[str, Any]) -> None:
    farmers[user_email] = farmer
    if farmer.get("mobile"):
        farmers[farmer["mobile"]] = farmer
    save_farmers(farmers)


@router.get("/farmer/crop-changes")
def list_crop_change_proposals(
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(None),
    x_app_mode: Optional[str] = Header(None, alias="X-App-Mode"),
):
    """List crop change proposals owned by the signed-in farmer in My Farm mode."""
    _, user_email, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_crop_change_access(farmer, request_mode=mode, header_mode=x_app_mode)
    if is_database_configured():
        return {"proposals": db_list_crop_change_proposals(user_email)}
    raw = farmer.get("cropChangeProposals") or []
    proposals = sorted(
        [copy.deepcopy(p) for p in raw if isinstance(p, dict)],
        key=lambda p: str(p.get("updated_at") or p.get("created_at") or ""),
        reverse=True,
    )
    return {"proposals": proposals}


@router.post("/farmer/crop-changes/preview")
def create_or_preview_crop_change(
    req: CropChangePreviewRequest,
    authorization: Optional[str] = Header(None),
    x_app_mode: Optional[str] = Header(None, alias="X-App-Mode"),
):
    """Generate a non-destructive before/after impact preview without modifying official farm records."""
    from services.crop_change_service import build_crop_change_impact_preview

    farmers, user_email, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_crop_change_access(farmer, request_mode=req.mode, header_mode=x_app_mode)

    if is_database_configured():
        _, live_farmer = db_find_farmer(user_email, include_children=True)
        if not live_farmer:
            raise HTTPException(status_code=404, detail="Farmer account no longer exists.")
    else:
        live_farmer = _enrich_json_profile(farmer)

    preview = build_crop_change_impact_preview(
        live_farmer,
        allocation_id=req.allocation_id,
        new_crop_name=req.new_crop,
        proposed_acres=req.proposed_acres,
        proposed_sowing_date=req.proposed_sowing_date,
        proposed_expected_harvest_date=req.proposed_expected_harvest_date,
        plot_id=req.plot_id,
        season=req.season,
        reason=req.reason,
    )

    now_iso = datetime.now(timezone.utc).isoformat()
    proposal_id = (req.proposal_id or "").strip() or f"cc_{uuid.uuid4().hex[:12]}"
    created_at = now_iso
    if is_database_configured():
        existing_list = db_list_crop_change_proposals(user_email)
        existing = next((p for p in existing_list if p.get("id") == proposal_id), None)
        if existing:
            created_at = str(existing.get("created_at") or now_iso)
    else:
        existing_list = farmer.get("cropChangeProposals") if isinstance(farmer.get("cropChangeProposals"), list) else []
        existing = next((p for p in existing_list if isinstance(p, dict) and p.get("id") == proposal_id), None)
        if existing:
            if existing.get("status") == "approved":
                raise HTTPException(status_code=409, detail="Approved crop change proposals cannot be modified.")
            created_at = str(existing.get("created_at") or now_iso)

    proposal = {
        "id": proposal_id,
        "farmer_id": live_farmer.get("id") or user_email,
        "allocation_id": req.allocation_id,
        "existing_crop": preview["existing_crop"],
        "new_crop": preview["new_crop"],
        "proposed_acres": preview["proposed_acres"],
        "proposed_sowing_date": preview["proposed_sowing_date"],
        "proposed_expected_harvest_date": preview["proposed_expected_harvest_date"],
        "plot_id": preview["plot_id"],
        "season": preview["season"],
        "reason": preview["reason"],
        "status": req.status,
        "created_at": created_at,
        "updated_at": now_iso,
        "approved_at": None,
        "rejected_at": None,
        "failure_reason": None,
        "preview": preview,
        "before_snapshot": None,
        "after_snapshot": None,
    }

    if is_database_configured():
        return db_upsert_crop_change_proposal(user_email, proposal)

    proposals = copy.deepcopy(farmer.get("cropChangeProposals") if isinstance(farmer.get("cropChangeProposals"), list) else [])
    proposals = [p for p in proposals if not (isinstance(p, dict) and p.get("id") == proposal_id)]
    proposals.insert(0, proposal)
    farmer["cropChangeProposals"] = proposals[:50]
    try:
        from services.proposal_governance_service import append_audit_event, build_audit_event, safe_farmer_actor
        evt = build_audit_event(
            proposal_id=proposal_id,
            proposal_type="crop_change",
            action="proposal_created",
            status_before=None,
            status_after=str(proposal.get("status") or "preview_ready"),
            actor=safe_farmer_actor(user_email, farmer),
            version=1,
            summary=f"Session 4 crop change preview {proposal.get('existing_crop', '')} -> {proposal.get('new_crop', '')}",
        )
        farmer["proposalAuditLog"] = append_audit_event(farmer, evt)
    except Exception:
        pass
    _save_json_farmer_record(farmers, user_email, farmer)
    return proposal


@router.put("/farmer/crop-changes/{proposal_id}")
def edit_crop_change_proposal(
    proposal_id: str,
    req: CropChangeProposalUpdateRequest,
    authorization: Optional[str] = Header(None),
    x_app_mode: Optional[str] = Header(None, alias="X-App-Mode"),
):
    """Edit a pending crop change proposal and refresh its non-destructive impact preview."""
    from services.crop_change_service import build_crop_change_impact_preview

    farmers, user_email, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_crop_change_access(farmer, request_mode=req.mode, header_mode=x_app_mode)

    if is_database_configured():
        _, live_farmer = db_find_farmer(user_email, include_children=True)
        if not live_farmer:
            raise HTTPException(status_code=404, detail="Farmer account no longer exists.")
        existing_list = db_list_crop_change_proposals(user_email)
    else:
        live_farmer = _enrich_json_profile(farmer)
        existing_list = farmer.get("cropChangeProposals") if isinstance(farmer.get("cropChangeProposals"), list) else []

    existing = next((p for p in existing_list if isinstance(p, dict) and p.get("id") == proposal_id), None)
    if not existing:
        raise HTTPException(status_code=404, detail="Crop change proposal was not found for this farmer.")
    if existing.get("status") == "approved":
        raise HTTPException(status_code=409, detail="Approved crop change proposals cannot be edited.")
    if existing.get("status") == "rejected":
        raise HTTPException(status_code=409, detail="Rejected crop change proposals cannot be edited.")

    fields_set = req.model_fields_set if hasattr(req, "model_fields_set") else set()
    next_crop = req.new_crop if ("new_crop" in fields_set and req.new_crop is not None) else existing.get("new_crop", "")
    next_acres = req.proposed_acres if "proposed_acres" in fields_set else existing.get("proposed_acres")
    next_sowing = req.proposed_sowing_date if "proposed_sowing_date" in fields_set else existing.get("proposed_sowing_date")
    next_harvest = (
        req.proposed_expected_harvest_date
        if "proposed_expected_harvest_date" in fields_set
        else existing.get("proposed_expected_harvest_date")
    )
    next_plot = req.plot_id if "plot_id" in fields_set else existing.get("plot_id")
    next_season = req.season if "season" in fields_set else existing.get("season")
    next_reason = req.reason if "reason" in fields_set else existing.get("reason")

    preview = build_crop_change_impact_preview(
        live_farmer,
        allocation_id=str(existing.get("allocation_id") or ""),
        new_crop_name=str(next_crop or ""),
        proposed_acres=next_acres,
        proposed_sowing_date=next_sowing,
        proposed_expected_harvest_date=next_harvest,
        plot_id=next_plot,
        season=next_season,
        reason=next_reason,
    )

    now_iso = datetime.now(timezone.utc).isoformat()
    updated = {
        **copy.deepcopy(existing),
        "existing_crop": preview["existing_crop"],
        "new_crop": preview["new_crop"],
        "proposed_acres": preview["proposed_acres"],
        "proposed_sowing_date": preview["proposed_sowing_date"],
        "proposed_expected_harvest_date": preview["proposed_expected_harvest_date"],
        "plot_id": preview["plot_id"],
        "season": preview["season"],
        "reason": preview["reason"],
        "status": req.status,
        "updated_at": now_iso,
        "failure_reason": None,
        "preview": preview,
    }

    if is_database_configured():
        return db_upsert_crop_change_proposal(user_email, updated)

    proposals = copy.deepcopy(farmer.get("cropChangeProposals") if isinstance(farmer.get("cropChangeProposals"), list) else [])
    for idx, item in enumerate(proposals):
        if isinstance(item, dict) and item.get("id") == proposal_id:
            proposals[idx] = updated
            break
    farmer["cropChangeProposals"] = proposals
    try:
        from services.proposal_governance_service import append_audit_event, build_audit_event, safe_farmer_actor
        evt = build_audit_event(
            proposal_id=proposal_id,
            proposal_type="crop_change",
            action="proposal_rejected",
            status_before="preview_ready",
            status_after="rejected",
            actor=safe_farmer_actor(user_email, farmer),
            version=1,
            summary=str(req.reason or "Rejected Session 4 crop change proposal."),
        )
        farmer["proposalAuditLog"] = append_audit_event(farmer, evt)
    except Exception:
        pass
    _save_json_farmer_record(farmers, user_email, farmer)
    return updated


@router.post("/farmer/crop-changes/{proposal_id}/approve")
def approve_crop_change_proposal(
    proposal_id: str,
    req: CropChangeApproveRequest,
    authorization: Optional[str] = Header(None),
    x_app_mode: Optional[str] = Header(None, alias="X-App-Mode"),
):
    """Apply an approved crop change after explicit confirmation and live land revalidation."""
    from services.crop_change_service import (
        apply_approved_crop_change_to_downstream_state,
        build_crop_change_impact_preview,
    )

    farmers, user_email, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_crop_change_access(farmer, request_mode=req.mode, header_mode=x_app_mode)

    if not req.confirmed:
        raise HTTPException(
            status_code=400,
            detail="Explicit farmer confirmation (confirmed=true) is required to approve a crop change.",
        )

    if is_database_configured():
        return db_approve_crop_change_proposal(user_email, proposal_id)

    snapshot = copy.deepcopy(farmers)
    now_iso = datetime.now(timezone.utc).isoformat()
    proposals = copy.deepcopy(farmer.get("cropChangeProposals") if isinstance(farmer.get("cropChangeProposals"), list) else [])
    proposal = next((p for p in proposals if isinstance(p, dict) and p.get("id") == proposal_id), None)
    if not proposal:
        raise HTTPException(status_code=404, detail="Crop change proposal was not found for this farmer.")
    if proposal.get("status") == "approved":
        raise HTTPException(status_code=409, detail="Duplicate approval blocked: this crop change has already been approved.")
    if proposal.get("status") == "rejected":
        raise HTTPException(status_code=409, detail="This crop change proposal was rejected and cannot be approved.")

    enriched = _enrich_json_profile(farmer)
    allocation_id = str(proposal.get("allocation_id") or "").strip()
    allocs = enriched["allocations"]
    plots = enriched["plots"]
    target = next((a for a in allocs if isinstance(a, dict) and a.get("id") == allocation_id), None)
    if not target:
        proposal["status"] = "failed"
        proposal["failure_reason"] = "Target crop allocation no longer exists for this farmer."
        proposal["updated_at"] = now_iso
        farmer["cropChangeProposals"] = proposals
        try:
            from services.proposal_governance_service import append_audit_event, build_audit_event, safe_farmer_actor
            evt = build_audit_event(
                proposal_id=proposal_id,
                proposal_type="crop_change",
                action="proposal_applied",
                status_before="preview_ready",
                status_after="approved",
                actor=safe_farmer_actor(user_email, farmer),
                version=2,
                summary=f"Session 4 crop change approved & applied: {before_alloc.get('cropName', '')} -> {target.get('cropName', '')}",
            )
            farmer["proposalAuditLog"] = append_audit_event(farmer, evt)
        except Exception:
            pass
        _save_json_farmer_record(farmers, user_email, farmer)
        raise HTTPException(status_code=404, detail="Target crop allocation no longer exists for this farmer.")

    live_preview = build_crop_change_impact_preview(
        enriched,
        allocation_id=allocation_id,
        new_crop_name=str(proposal.get("new_crop") or ""),
        proposed_acres=proposal.get("proposed_acres"),
        proposed_sowing_date=proposal.get("proposed_sowing_date"),
        proposed_expected_harvest_date=proposal.get("proposed_expected_harvest_date"),
        plot_id=proposal.get("plot_id"),
        season=proposal.get("season"),
        reason=proposal.get("reason"),
    )
    if not live_preview.get("can_approve"):
        errs = live_preview.get("land_impact", {}).get("validation_errors") or ["Land validation failed at approval time."]
        msg = "; ".join(str(e) for e in errs)
        proposal["status"] = "failed"
        proposal["failure_reason"] = msg
        proposal["preview"] = live_preview
        proposal["updated_at"] = now_iso
        farmer["cropChangeProposals"] = proposals
        try:
            from services.proposal_governance_service import append_audit_event, build_audit_event, safe_farmer_actor
            evt = build_audit_event(
                proposal_id=proposal_id,
                proposal_type="crop_change",
                action="proposal_applied",
                status_before="preview_ready",
                status_after="approved",
                actor=safe_farmer_actor(user_email, farmer),
                version=2,
                summary=f"Session 4 crop change approved & applied: {before_alloc.get('cropName', '')} -> {target.get('cropName', '')}",
            )
            farmer["proposalAuditLog"] = append_audit_event(farmer, evt)
        except Exception:
            pass
        _save_json_farmer_record(farmers, user_email, farmer)
        raise HTTPException(
            status_code=422,
            detail={
                "code": "CROP_CHANGE_VALIDATION_FAILED",
                "message": msg,
                "validation_errors": errs,
                "proposal": copy.deepcopy(proposal),
            },
        )

    try:
        before_alloc = copy.deepcopy(target)
        next_plot_id = str(live_preview.get("plot_id") or "").strip()
        selected_plot = next((p for p in plots if p.get("id") == next_plot_id), None) if next_plot_id else None
        target["cropId"] = str(live_preview.get("new_crop_id") or "").strip()
        target["cropName"] = str(live_preview.get("new_crop") or target.get("cropName")).strip()
        target["allocatedAcres"] = float(live_preview["proposed_acres"])
        target["plotId"] = next_plot_id
        target["plotName"] = selected_plot.get("plotName", "") if selected_plot else ""
        target["season"] = str(live_preview.get("season") or target.get("season") or "").strip()
        sow_iso = str(live_preview.get("proposed_sowing_date") or "").strip()
        target["plantingDate"] = sow_iso
        target["sowingDate"] = sow_iso
        target["expectedHarvestDate"] = str(live_preview.get("proposed_expected_harvest_date") or "").strip()
        target["confirmed"] = True
        target["updatedAt"] = now_iso

        downstream = apply_approved_crop_change_to_downstream_state(
            enriched,
            allocation_id=allocation_id,
            proposal=proposal,
            updated_allocation=target,
            now_iso=now_iso,
        )
        farmer["allocations"] = allocs
        if downstream["seasonalPlan"] is not None:
            farmer["seasonalPlan"] = downstream["seasonalPlan"]
        if downstream["budgetPlan"] is not None:
            farmer["budgetPlan"] = downstream["budgetPlan"]
        if downstream["harvestData"] is not None:
            farmer["harvestData"] = downstream["harvestData"]

        proposal["status"] = "approved"
        proposal["approved_at"] = now_iso
        proposal["updated_at"] = now_iso
        proposal["failure_reason"] = None
        proposal["preview"] = live_preview
        proposal["before_snapshot"] = before_alloc
        proposal["after_snapshot"] = copy.deepcopy(target)
        farmer["cropChangeProposals"] = proposals
        try:
            from services.proposal_governance_service import append_audit_event, build_audit_event, safe_farmer_actor
            evt = build_audit_event(
                proposal_id=proposal_id,
                proposal_type="crop_change",
                action="proposal_applied",
                status_before="preview_ready",
                status_after="approved",
                actor=safe_farmer_actor(user_email, farmer),
                version=2,
                summary=f"Session 4 crop change approved & applied: {before_alloc.get('cropName', '')} -> {target.get('cropName', '')}",
            )
            farmer["proposalAuditLog"] = append_audit_event(farmer, evt)
        except Exception:
            pass
        _save_json_farmer_record(farmers, user_email, farmer)

        total_dec = Decimal(str(enriched["totalFarmAcres"])) if enriched.get("totalFarmAcres") is not None else None
        cult_dec = Decimal(str(enriched["cultivableAcres"])) if enriched.get("cultivableAcres") is not None else total_dec
        non_cult_dec = Decimal(str(enriched["nonCultivableAcres"])) if enriched.get("nonCultivableAcres") is not None else None
        summary = compute_land_summary(
            total_dec,
            allocs,
            plots,
            cultivable_acres=cult_dec,
            non_cultivable_acres=non_cult_dec,
        )
        return {
            "proposal": copy.deepcopy(proposal),
            "allocation": copy.deepcopy(target),
            "summary": summary,
            "downstream_updates": {
                "flagged_tasks_count": downstream["flagged_tasks_count"],
                "seasonal_plan_flagged": downstream["seasonalPlan"] is not None,
                "budget_plan_noted": downstream["budgetPlan"] is not None,
                "harvest_plan_noted": downstream["harvestData"] is not None,
            },
        }
    except HTTPException:
        raise
    except Exception as exc:
        try:
            save_farmers(snapshot)
        except Exception:
            pass
        raise HTTPException(
            status_code=500,
            detail="Crop change approval failed before completion; official allocations and farm plans were preserved unchanged.",
        ) from exc


@router.post("/farmer/crop-changes/{proposal_id}/reject")
def reject_crop_change_proposal(
    proposal_id: str,
    req: CropChangeRejectRequest,
    authorization: Optional[str] = Header(None),
    x_app_mode: Optional[str] = Header(None, alias="X-App-Mode"),
):
    """Reject a crop change proposal without altering any official farm record."""
    farmers, user_email, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_crop_change_access(farmer, request_mode=req.mode, header_mode=x_app_mode)

    if is_database_configured():
        return db_reject_crop_change_proposal(user_email, proposal_id, req.reason)

    now_iso = datetime.now(timezone.utc).isoformat()
    proposals = copy.deepcopy(farmer.get("cropChangeProposals") if isinstance(farmer.get("cropChangeProposals"), list) else [])
    target = next((p for p in proposals if isinstance(p, dict) and p.get("id") == proposal_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Crop change proposal was not found for this farmer.")
    if target.get("status") == "approved":
        raise HTTPException(status_code=409, detail="An already approved crop change proposal cannot be rejected.")
    target["status"] = "rejected"
    target["rejected_at"] = now_iso
    target["updated_at"] = now_iso
    if req.reason and req.reason.strip():
        target["rejection_reason"] = req.reason.strip()[:400]
    farmer["cropChangeProposals"] = proposals
    try:
        from services.proposal_governance_service import append_audit_event, build_audit_event, safe_farmer_actor
        evt = build_audit_event(
            proposal_id=proposal_id,
            proposal_type="crop_change",
            action="proposal_rejected",
            status_before="preview_ready",
            status_after="rejected",
            actor=safe_farmer_actor(user_email, farmer),
            version=1,
            summary=str(req.reason or "Rejected Session 4 crop change proposal."),
        )
        farmer["proposalAuditLog"] = append_audit_event(farmer, evt)
    except Exception:
        pass
    _save_json_farmer_record(farmers, user_email, farmer)
    return copy.deepcopy(target)
