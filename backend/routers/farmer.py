import json
import base64
import hashlib
import hmac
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
from pydantic import BaseModel, Field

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

def validate_registration_password(password: str):
    if not 5 <= len(password) <= 8:
        raise HTTPException(status_code=422, detail="Password must be 5 to 8 characters long.")
    if not re.search(r"[^A-Za-z0-9\s]", password):
        raise HTTPException(status_code=422, detail="Password must include at least one special symbol.")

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

class FarmerRegisterRequest(BaseModel):
    name: str
    mobile: str
    email: str
    password: str
    state: str = "Maharashtra"
    district: str = "Nashik"
    village: str = "Sinnar"
    farmArea: str = "5 acres"
    soilType: str = "Black Cotton Soil"
    water: str = "Moderate"
    language: str = "English"
    currentCrop: Optional[str] = "Soybean"
    season: Optional[str] = "Kharif 2026"

class FarmerLoginRequest(BaseModel):
    email: str
    password: str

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

    farmers = load_farmers()
    farmer = farmers.get(user_email)
    if not farmer:
        raise HTTPException(status_code=401, detail="Your farmer profile could not be found. Please log in again.")
    return farmers, user_email, farmer

def format_rupees(amount: float) -> str:
    rounded_amount = round(amount)
    return f"₹{rounded_amount:,}"

@router.post("/auth/register")
def register_farmer(req: FarmerRegisterRequest):
    farmers = load_farmers()
    email_key = validate_email(req.email)
    mobile_key = req.mobile.strip().replace(" ", "").replace("-", "")
    validate_registration_password(req.password)
    if not re.fullmatch(r"[6-9]\d{9}", mobile_key):
        raise HTTPException(status_code=422, detail="Enter a valid 10-digit mobile number.")

    if email_key in farmers or mobile_key in farmers:
        raise HTTPException(status_code=409, detail="This email or mobile number is already registered. Please log in.")
    for farmer in farmers.values():
        if farmer.get("email", "").strip().lower() == email_key:
            raise HTTPException(status_code=409, detail="This email is already registered. Please log in.")
        if farmer.get("mobile", "").replace(" ", "").replace("-", "") == mobile_key:
            raise HTTPException(status_code=409, detail="This mobile number is already registered.")

    farm_area_str = req.farmArea
    if not farm_area_str.lower().endswith(("acres", "acre")):
        farm_area_str = f"{farm_area_str} acres"

    farmer_id_code = f"{req.state[:2].upper()}-{req.district[:3].upper()}-2026-{str(uuid.uuid4().int)[:4]}"
    farmer_data = {
        "id": f"farmer_{uuid.uuid4().hex[:8]}",
        "name": req.name.strip(),
        "mobile": mobile_key,
        "phone": f"+91 {mobile_key[-10:]}",
        "email": email_key,
        "password": hash_password(req.password),
        "state": req.state.strip(),
        "district": req.district.strip(),
        "village": req.village.strip(),
        "farmArea": farm_area_str,
        "soilType": req.soilType,
        "waterAvailability": req.water,
        "currentCrop": req.currentCrop or "Soybean",
        "season": req.season or "Kharif 2026",
        "language": req.language or "English",
        "farmerId": farmer_id_code,
        "registeredAt": "Today"
    }
    farmers[email_key] = farmer_data
    farmers[mobile_key] = farmer_data
    save_farmers(farmers)

    # Issue auth token
    token = issue_auth_token(email_key)
    TOKEN_STORE[token] = email_key

    # Return profile without password
    safe_profile = {k: v for k, v in farmer_data.items() if k != "password"}
    return {
        "status": "success",
        "message": "Farmer registered successfully",
        "token": token,
        "farmer": safe_profile
    }

@router.post("/auth/login")
def login_farmer(req: FarmerLoginRequest):
    farmers = load_farmers()
    login_id = validate_email(req.email)
    farmer_data = farmers.get(login_id)
    if not farmer_data or not verify_password(req.password, farmer_data.get("password", "")):
        raise HTTPException(status_code=401, detail="Incorrect email or password.")

    # Upgrade an existing plain-text password after a successful login.
    if not farmer_data["password"].startswith("pbkdf2_sha256$"):
        farmer_data["password"] = hash_password(req.password)
        farmers[login_id] = farmer_data
        if farmer_data.get("mobile"):
            farmers[farmer_data["mobile"]] = farmer_data
        save_farmers(farmers)

    token = issue_auth_token(farmer_data["email"])
    TOKEN_STORE[token] = farmer_data["email"]

    safe_profile = {k: v for k, v in farmer_data.items() if k != "password"}
    return {
        "status": "success",
        "token": token,
        "farmer": safe_profile
    }

@router.get("/farmer/profile")
def get_farmer_profile(authorization: Optional[str] = Header(None)):
    farmers = load_farmers()
    if authorization is None:
        farmer = farmers.get("ramesh.patil@example.com", DEFAULT_DEMO_FARMER)
    else:
        _, _, farmer = get_authenticated_farmer(authorization)

    return {k: v for k, v in farmer.items() if k != "password"}

@router.put("/farmer/profile")
def update_farmer_profile(req: FarmerProfileUpdateRequest, authorization: Optional[str] = Header(None)):
    if authorization is None:
        farmers = load_farmers()
        user_email = "ramesh.patil@example.com"
        farmer = farmers.get(user_email, dict(DEFAULT_DEMO_FARMER))
    else:
        farmers, user_email, farmer = get_authenticated_farmer(authorization)

    # Apply updates
    updates = req.model_dump(exclude_unset=True)
    if "water" in updates and "waterAvailability" not in updates:
        updates["waterAvailability"] = updates["water"]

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
    reports = farmer.get("reports", [])
    if not isinstance(reports, list):
        reports = []
    farmer["reports"] = [report, *reports]
    farmers[user_email] = farmer
    if farmer.get("mobile"):
        farmers[farmer["mobile"]] = farmer
    save_farmers(farmers)
    return report
