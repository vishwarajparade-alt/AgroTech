"""
AgroTech AI — Session 6 Disease Detection & Crop Health Intelligence Service.

Provides:
- Strict image upload validation (JPEG/PNG/WEBP, <= 10 MB, Pillow verification, EXIF stripping).
- Private authenticated disease-image storage (outside `/static`, never publicly exposed).
- Non-PII farmer crop/plot context resolution and catalog-grounded disease guidance with provenance.
- Assessment safety rules (no fake confirmation, no healthy guarantee from absence of detection,
  no fabricated confidence values or unverified chemical dosages).
- Full SQLite/MySQL (`DiseaseDetectionRecordModel`) and JSON (`farmers.json`) crop health history parity.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from PIL import Image, ImageOps
from sqlalchemy import select

from database import is_database_configured, session_scope
from db_models import DiseaseDetectionRecordModel, UserModel
from routers import farmer as farmer_router

MAX_DISEASE_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB strict limit
ALLOWED_DISEASE_CONTENT_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
ALLOWED_DISEASE_PIL_FORMATS = {"JPEG", "PNG", "WEBP"}
_IMAGE_ID_PATTERN = re.compile(r"^dimg_[a-f0-9]{16}$")

VALID_PROBLEM_CATEGORIES = (
    "fungal_disease",
    "bacterial_disease",
    "viral_disease",
    "pest_infestation",
    "nutrient_deficiency",
    "environmental_stress",
    "physical_injury",
    "no_disease_detected_in_view",
    "uncertain",
)
VALID_FOLLOW_UP_STATUSES = ("open", "monitoring", "kvk_consulted", "resolved")

PROBLEM_CATEGORY_LABELS = {
    "fungal_disease": "Fungal Disease",
    "bacterial_disease": "Bacterial Disease",
    "viral_disease": "Viral Disease",
    "pest_infestation": "Pest Infestation",
    "nutrient_deficiency": "Nutrient Deficiency",
    "environmental_stress": "Environmental / Water Stress",
    "physical_injury": "Physical / Mechanical Injury",
    "no_disease_detected_in_view": "No Visible Disease Detected",
    "uncertain": "Uncertain / Needs Confirmation",
}

def normalize_problem_category(raw_category: Optional[str], disease_label: str = "", item_type: str = "") -> str:
    cleaned = str(raw_category or "").strip().lower().replace("-", "_").replace(" ", "_")
    alias_map = {
        "fungal": "fungal_disease",
        "fungus": "fungal_disease",
        "bacterial": "bacterial_disease",
        "bacteria": "bacterial_disease",
        "viral": "viral_disease",
        "virus": "viral_disease",
        "pest": "pest_infestation",
        "pest_damage": "pest_infestation",
        "insect": "pest_infestation",
        "nutrient": "nutrient_deficiency",
        "deficiency": "nutrient_deficiency",
        "abiotic": "environmental_stress",
        "water_stress": "environmental_stress",
        "heat_stress": "environmental_stress",
        "disease": "fungal_disease",
    }
    if cleaned in VALID_PROBLEM_CATEGORIES:
        return cleaned
    if cleaned in alias_map:
        return alias_map[cleaned]

    combined = f"{disease_label} {item_type}".lower()
    if any(k in combined for k in ("healthy", "no specific disease")):
        return "no_disease_detected_in_view"
    if item_type == "pest" or any(k in combined for k in ("borer", "bollworm", "aphid", "thrips", "mite", "whitefly", "caterpillar", "weevil", "hopper")):
        return "pest_infestation"
    if any(k in combined for k in ("mosaic", "curl", "virus", "viral")):
        return "viral_disease"
    if any(k in combined for k in ("bacterial", "canker", "ooze", "black arm")):
        return "bacterial_disease"
    if any(k in combined for k in ("deficiency", "chlorosis", "iron", "nitrogen", "zinc", "boron", "potassium")):
        return "nutrient_deficiency"
    if any(k in combined for k in ("drought", "waterlog", "heat", "frost", "sunscald", "stress")):
        return "environmental_stress"
    if any(k in combined for k in ("blight", "rust", "mildew", "rot", "spot", "smut", "wilt", "anthracnose", "fung")):
        return "fungal_disease"
    return "uncertain"

NON_DISEASE_DIFFERENTIALS = [
    "Pest feeding or sucking insect injury (check leaf undersides for mites, aphids, thrips, or larvae)",
    "Nutrient deficiency or imbalance (compare older vs younger leaf yellowing/interveinal patterns)",
    "Moisture, heat, sunscald, or chemical spray burn stress",
    "Mechanical or wind-induced physical leaf injury",
]

STANDARD_KVK_ESCALATION = [
    "Confirm the screening result with your nearest Krishi Vigyan Kendra (KVK) or State Agriculture Officer before purchasing or mixing any pesticide.",
    "Seek urgent expert inspection if symptoms affect more than 25% of plants, spread rapidly after rain, or involve stem/collar/root rot.",
    "Verify crop-specific registration, label dosage, protective gear (PPE), and Pre-Harvest Interval (PHI) on the approved product label.",
]


def _private_images_root() -> Path:
    root = farmer_router.DATA_DIR / "private_disease_images"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _owner_dir_hash(user_key: str) -> str:
    return hashlib.sha256(str(user_key or "").strip().lower().encode("utf-8")).hexdigest()[:32]


def validate_and_normalize_disease_image(
    contents: bytes,
    content_type: Optional[str] = None,
) -> Tuple[bytes, str]:
    """
    Strictly validate uploaded disease image bytes with Pillow without trusting filenames.
    Returns sanitized EXIF-stripped JPEG bytes and normalized MIME type (`image/jpeg`).
    """
    if not contents:
        raise HTTPException(status_code=400, detail="Uploaded image file is empty.")
    if len(contents) > MAX_DISEASE_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Image must be 10 MB or smaller.")

    ctype = (content_type or "").lower().split(";")[0].strip()
    if ctype and ctype != "application/octet-stream" and ctype not in ALLOWED_DISEASE_CONTENT_TYPES:
        raise HTTPException(
            status_code=400,
            detail="Unsupported image format. Please upload a JPEG, PNG, or WebP leaf photo.",
        )

    try:
        with Image.open(io.BytesIO(contents)) as img:
            fmt = (img.format or "").upper()
            if fmt not in ALLOWED_DISEASE_PIL_FORMATS:
                raise HTTPException(
                    status_code=400,
                    detail="Unsupported image format. Please upload a JPEG, PNG, or WebP leaf photo.",
                )
            img.verify()

        with Image.open(io.BytesIO(contents)) as img:
            normalized = ImageOps.exif_transpose(img).convert("RGB")
            normalized.thumbnail((1280, 1280))
            out = io.BytesIO()
            normalized.save(out, format="JPEG", quality=88, optimize=True)
            return out.getvalue(), "image/jpeg"
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail="Invalid or corrupted image file. Please upload a valid JPEG, PNG, or WebP photo.",
        ) from exc


def save_private_disease_image(user_key: str, sanitized_jpeg_bytes: bytes) -> str:
    """Save sanitized JPEG bytes privately scoped to the authenticated farmer outside `/static`."""
    image_id = f"dimg_{uuid.uuid4().hex[:16]}"
    owner_dir = _private_images_root() / _owner_dir_hash(user_key)
    owner_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(owner_dir, 0o700)
    except OSError:
        pass
    target = owner_dir / f"{image_id}.jpg"
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=owner_dir, delete=False) as tmp:
            tmp_path = tmp.name
            tmp.write(sanitized_jpeg_bytes)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, target)
    except OSError as exc:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise HTTPException(status_code=500, detail="Could not store disease inspection image securely.") from exc
    return image_id


def load_private_disease_image_bytes(user_key: str, image_id: str) -> Optional[bytes]:
    """Read private disease image bytes only if the caller's scoped directory owns `image_id`."""
    cleaned = (image_id or "").strip()
    if not _IMAGE_ID_PATTERN.fullmatch(cleaned):
        return None
    target = _private_images_root() / _owner_dir_hash(user_key) / f"{cleaned}.jpg"
    if not target.exists() or not target.is_file():
        return None
    try:
        return target.read_bytes()
    except OSError:
        return None


def resolve_authenticated_farmer_optional(
    authorization: Optional[str],
) -> Tuple[Optional[str], Optional[str], Optional[Dict[str, Any]]]:
    """
    Resolve `(user_id, email, enriched_farmer)` if `authorization` carries a valid Bearer token.
    Returns `(None, None, None)` when anonymous or token is invalid/absent so public disease screening
    still functions without touching any farmer's private data.
    """
    if not authorization or not authorization.startswith("Bearer "):
        return None, None, None
    token = authorization.split(" ", 1)[1].strip()
    email = farmer_router.resolve_auth_token(token)
    if not email:
        return None, None, None

    if is_database_configured():
        from services.farmer_db import db_find_farmer

        resolved_email, farmer = db_find_farmer(email, include_children=True)
        if not farmer or not resolved_email:
            return None, None, None
        return str(farmer.get("id") or ""), resolved_email, farmer

    with farmer_router._JSON_FARMERS_LOCK:
        farmers = farmer_router.load_farmers()
        farmer = farmers.get(email)
        if not farmer:
            return None, None, None
        enriched = farmer_router._enrich_json_profile(farmer)
        uid = str(enriched.get("id") or email)
        return uid, email, enriched


def resolve_farmer_health_target(
    farmer: Optional[Dict[str, Any]],
    *,
    allocation_id: Optional[str] = None,
    plot_id: Optional[str] = None,
    crop_hint: str = "",
) -> Dict[str, Any]:
    """
    Resolve farmer-owned crop allocation and plot metadata strictly from the authenticated farmer profile.
    Raises HTTP 404 when an explicit `allocation_id` or `plot_id` is supplied by an authenticated user
    but does not belong to that farmer. Returns non-PII agronomic context only.
    """
    target: Dict[str, Any] = {
        "allocation_id": None,
        "plot_id": None,
        "plot_name": None,
        "crop_name": (crop_hint or "").strip(),
        "variety": None,
        "growth_stage": None,
        "season": None,
        "irrigation_method": None,
    }
    if not farmer:
        return target

    allocs = farmer.get("allocations") if isinstance(farmer.get("allocations"), list) else []
    plots = farmer.get("plots") if isinstance(farmer.get("plots"), list) else []

    chosen_alloc: Optional[Dict[str, Any]] = None
    if allocation_id and allocation_id.strip():
        aid = allocation_id.strip()
        chosen_alloc = next((a for a in allocs if str(a.get("id") or "") == aid), None)
        if not chosen_alloc:
            raise HTTPException(
                status_code=404,
                detail="Selected crop allocation was not found in your farm profile.",
            )

    chosen_plot: Optional[Dict[str, Any]] = None
    if plot_id and plot_id.strip():
        pid = plot_id.strip()
        chosen_plot = next((p for p in plots if str(p.get("id") or "") == pid), None)
        if not chosen_plot:
            raise HTTPException(
                status_code=404,
                detail="Selected farm plot was not found in your farm profile.",
            )

    if chosen_alloc and not chosen_plot and chosen_alloc.get("plotId"):
        chosen_plot = next(
            (p for p in plots if str(p.get("id") or "") == str(chosen_alloc.get("plotId"))),
            None,
        )

    if chosen_alloc:
        target["allocation_id"] = chosen_alloc.get("id")
        target["crop_name"] = target["crop_name"] or str(chosen_alloc.get("cropName") or "").strip()
        target["variety"] = chosen_alloc.get("variety") or None
        target["growth_stage"] = chosen_alloc.get("currentGrowthStage") or None
        target["season"] = chosen_alloc.get("season") or farmer.get("season") or None
        target["soil_type"] = (
            (chosen_plot.get("soilType") if chosen_plot else None)
            or farmer.get("soilType")
            or None
        )
        target["water_availability"] = (
            (chosen_plot.get("waterAvailability") if chosen_plot else None)
            or farmer.get("waterAvailability")
            or None
        )
        target["irrigation_method"] = (
            chosen_alloc.get("irrigationMethod")
            or chosen_alloc.get("irrigationInfo")
            or (chosen_plot.get("irrigationFacility") if chosen_plot else None)
            or farmer.get("irrigationFacilities")
            or None
        )
        if not chosen_plot and chosen_alloc.get("plotName"):
            target["plot_name"] = chosen_alloc.get("plotName")

    if chosen_plot:
        target["plot_id"] = chosen_plot.get("id")
        target["plot_name"] = chosen_plot.get("plotName")
        if not target.get("soil_type"):
            target["soil_type"] = chosen_plot.get("soilType") or farmer.get("soilType") or None
        if not target.get("water_availability"):
            target["water_availability"] = chosen_plot.get("waterAvailability") or farmer.get("waterAvailability") or None
        if not target["irrigation_method"]:
            target["irrigation_method"] = chosen_plot.get("irrigationFacility") or chosen_plot.get("waterAvailability") or None

    if not chosen_alloc and not chosen_plot:
        target["soil_type"] = farmer.get("soilType") or None
        target["water_availability"] = farmer.get("waterAvailability") or None
        target["irrigation_method"] = farmer.get("irrigationFacilities") or None

    return target


def build_alternative_causes(
    vision_alternatives: Optional[List[Any]] = None,
    issue_category: Optional[str] = None,
) -> List[str]:
    """
    Combine model-suggested differential diagnoses with non-disease agricultural causes
    (pest damage, nutrient deficiency, environmental stress, physical injury).
    """
    items: List[str] = []
    seen = set()
    for entry in vision_alternatives or []:
        text = str(entry or "").strip()
        if text and text.lower() not in seen:
            seen.add(text.lower())
            items.append(text)
    if issue_category and issue_category != "disease":
        cat_label = issue_category.replace("_", " ").title()
        tag = f"Primary pattern may involve {cat_label} rather than a fungal/bacterial infection"
        if tag.lower() not in seen:
            seen.add(tag.lower())
            items.append(tag)
    for fallback in NON_DISEASE_DIFFERENTIALS:
        if fallback.lower() not in seen and len(items) < 6:
            seen.add(fallback.lower())
            items.append(fallback)
    return items


def build_catalog_provenance(matched_item: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Identify the exact agricultural reference backing any chemical or treatment guidance."""
    if not matched_item:
        return {
            "source_type": "ai_screening_only",
            "reference_name": "AI Screening Only (No verified catalog chemical reference matched)",
            "verification_requirement": "Do not spray any pesticide without local KVK or Agriculture Officer verification.",
        }
    source_kind = str(matched_item.get("catalog_source") or "")
    if source_kind == "plantvillage_standard" or str(matched_item.get("id", "")).count("___") == 1 and source_kind != "crop_catalog":
        if source_kind == "crop_catalog":
            return {
                "source_type": "verified_crop_catalog",
                "reference_name": "AgroTech Verified Crop Catalog (backend/data/crop_catalog.json extension entries)",
                "verification_requirement": "Verify active product registration, dose on packaging label, and Pre-Harvest Interval with your local KVK.",
            }
        return {
            "source_type": "extension_standard_table",
            "reference_name": "AgroTech PlantVillage & Indian Extension Reference Table",
            "verification_requirement": "Confirm disease identity in field and verify label registration with your local KVK before spraying.",
        }
    return {
        "source_type": "verified_crop_catalog",
        "reference_name": "AgroTech Verified Crop Catalog (backend/data/crop_catalog.json extension entries)",
        "verification_requirement": "Verify active product registration, dose on packaging label, and Pre-Harvest Interval with your local KVK.",
    }


def sanitize_healthy_assessment(
    result: Dict[str, Any],
    crop_name: str,
) -> Dict[str, Any]:
    """Ensure no plant is ever claimed guaranteed healthy solely from absence of visible foliar spots."""
    c_label = crop_name or "Crop"
    updated = dict(result)
    updated["disease"] = f"No Specific Disease Pattern Detected ({c_label})"
    updated["severity"] = "Monitor Regularly (Not a Health Guarantee)"
    updated["issue_category"] = "no_disease_detected_in_view"
    updated["explanation"] = (
        (updated.get("explanation") + " ") if updated.get("explanation") else ""
    ) + (
        "No characteristic disease lesions were identified in this photo view. "
        "This does NOT guarantee the whole plant is healthy—early infection, root/stem problems, "
        "micronutrient deficiencies, or hidden pests on leaf undersides should still be checked."
    )
    updated["possible_causes"] = [
        "No obvious infectious disease lesions seen on the visible surface",
        "Early-stage infection or hidden root/collar stress may not appear in one photo",
    ]
    updated["spread_conditions"] = [
        "Monitor after rain, high humidity (>80%), or heavy dew when latent foliar infections can emerge",
    ]
    updated["treatment"] = {
        **(updated.get("treatment") or {}),
        "chemical": (
            "No chemical fungicide or bactericide is indicated from this view. "
            "Do not spray pesticides preventively without a confirmed field need."
        ),
        "organic": "Continue balanced nutrition, proper drainage, and weekly scouting of upper and lower leaf surfaces.",
        "prevention": list(
            dict.fromkeys(
                [
                    "Inspect roots, stem base, and lower leaf undersides before concluding the crop is stress-free.",
                    *((updated.get("treatment") or {}).get("prevention") or []),
                ]
            )
        ),
        "safety_note": (
            "Absence of visible disease in one image does not guarantee overall plant health. "
            "Consult your local KVK if wilting, stunting, or discoloration persists."
        ),
    }
    return updated


def _infer_spread_conditions(disease_name: str, crop_type: str = "") -> List[str]:
    lower = disease_name.lower()
    if any(k in lower for k in ("late blight", "downy mildew", "blast", "anthracnose", "rot", "blight", "spot")):
        return [
            "Prolonged leaf wetness from rain, dew, or late-evening overhead/sprinkler irrigation",
            "High relative humidity (>80%) and dense poorly aerated crop canopy",
            "Infected crop residue left in soil or splash dispersal between neighboring plants",
        ]
    if any(k in lower for k in ("powdery mildew", "rust")):
        return [
            "Warm days with cool humid nights or dense shaded foliage",
            "Wind-borne spore spread across adjacent rows and volunteer host weeds",
        ]
    if any(k in lower for k in ("mosaic", "curl", "virus")):
        return [
            "Insect vectors such as whiteflies, aphids, or thrips moving between infected and healthy plants",
            "Infected seedlings/cuttings or uncontrolled host weeds around field bunds",
        ]
    if crop_type == "pest" or any(k in lower for k in ("borer", "bollworm", "aphid", "thrips", "mite", "whitefly")):
        return [
            "Dry warm spells or excess lush vegetative growth from high nitrogen application",
            "Absence of natural predators and uninterrupted host cropping across seasons",
        ]
    return [
        "High canopy moisture, dense planting, or stress conditions (waterlogging / drought)",
        "Movement of infected plant debris, tools, or untreated seed/planting material",
    ]


def build_structured_guidance_fields(
    matched_item: Optional[Dict[str, Any]],
    *,
    vision_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build causes, spread conditions, safe management, KVK escalation, and provenance."""
    disease_name = str((matched_item or {}).get("disease") or (vision_data or {}).get("disease") or "")
    item_type = str((matched_item or {}).get("type") or "disease")
    possible_causes = []
    if vision_data and isinstance(vision_data.get("possible_causes"), list):
        possible_causes = [str(x).strip() for x in vision_data["possible_causes"] if str(x).strip()]
    if not possible_causes:
        if item_type == "pest":
            possible_causes = [f"Suspected insect pest activity consistent with {disease_name or 'field damage'} (confirm by checking undersides and feeding marks)."]
        elif disease_name:
            possible_causes = [f"Visual signs align with {disease_name}; field confirmation is needed to rule out abiotic stress or vector injury."]
        else:
            possible_causes = ["Insufficient visual clarity to separate infectious disease from nutrient, pest, or moisture stress."]

    spread_conditions = []
    if vision_data and isinstance(vision_data.get("spread_conditions"), list):
        spread_conditions = [str(x).strip() for x in vision_data["spread_conditions"] if str(x).strip()]
    if not spread_conditions:
        spread_conditions = _infer_spread_conditions(disease_name, item_type)

    treatment = dict((matched_item or {}).get("treatment") or {})
    prevention = list(treatment.get("prevention") or [
        "Isolate or prune heavily affected plant parts and avoid working in wet foliage.",
        "Improve airflow and avoid overhead irrigation late in the day.",
        "Monitor nearby plots and keep weed hosts clean around field borders.",
    ])

    safe_management = [
        "Hand-inspect lower leaves, stems, and nearby plants to estimate how widely symptoms have spread.",
        "Check soil moisture and drainage before assuming infection alone.",
        *prevention[:2],
    ]

    return {
        "possible_causes": possible_causes[:4],
        "spread_conditions": spread_conditions[:4],
        "prevention_methods": prevention,
        "safe_management": safe_management,
        "immediate_actions": [
            "Inspect neighboring plants across the same plot and leaf undersides to assess extent of symptoms.",
            "Remove and isolate visibly withered/severely damaged plant parts cleanly without shaking spores across healthy rows.",
            "Verify soil moisture, drainage, and recent spray/fertilizer history before taking corrective action.",
        ],
        "follow_up_monitoring": [
            "Re-check the same marked plants after 48–72 hours for spread or new lesions on emerging foliage.",
            "Record field progress notes and follow up with your local KVK if symptoms expand beyond 25% of plants.",
        ],
        "when_to_consult_expert": STANDARD_KVK_ESCALATION,
        "provenance": build_catalog_provenance(matched_item),
    }


def build_non_infectious_guidance(
    *,
    crop_name: str,
    issue_category: str,
    label: str,
    explanation: str = "",
) -> Dict[str, Any]:
    """Provide safe IPM/nutrient/environmental management guidance without falsely classifying everything as infectious disease."""
    crop_lbl = crop_name or "Crop"
    if issue_category == "pest_infestation":
        treatment = {
            "chemical": "Do not apply insecticides blindly or invent tank mixtures. Confirm pest species and Economic Threshold Level (ETL) with your local KVK; use only crop-registered products following label dose and PPE.",
            "organic": "Adopt Integrated Pest Management (IPM): pheromone/sticky traps, handpicking egg masses/larvae, neem-based biopesticides where locally advised, and conserving beneficial predators.",
            "prevention": [
                "Inspect leaf undersides, shoots, buds, and bolls weekly for early insect build-up.",
                "Remove alternate weed hosts around field bunds and avoid excess nitrogenous fertilizer that invites sucking pests.",
            ],
            "safety_note": "Never mix unverified chemicals. Follow label PPE, bee-safety timing, and Pre-Harvest Interval (PHI).",
        }
        immediate = [
            f"Check {crop_lbl} leaf undersides, stems, and buds across 10–15 random plants to confirm live insects/larvae.",
            "Install yellow/blue sticky traps or species-specific pheromone traps where locally recommended.",
        ]
    elif issue_category == "nutrient_deficiency":
        treatment = {
            "chemical": "Do not guess fertilizer rates from foliage colour alone. Verify with Soil Health Card / KVK leaf-tissue check before applying targeted macro or micronutrient corrections.",
            "organic": "Improve root-zone nutrient uptake with well-decomposed compost, vermicompost, and balanced moisture; check soil pH if micronutrient lock-up is suspected.",
            "prevention": [
                "Follow Soil Health Card recommendations rather than unbalanced urea-heavy top-dressing.",
                "Check root health and drainage, since waterlogged or dry roots block nutrient uptake even in fertile soil.",
            ],
            "safety_note": "Avoid foliar micronutrient overdosing during hot midday hours to prevent leaf scorch.",
        }
        immediate = [
            f"Compare whether yellowing/discoloration on {crop_lbl} starts on older lower leaves or young upper shoots.",
            "Check soil moisture and recent fertilizer schedule; pull one stunted plant to rule out root damage.",
        ]
    else:
        treatment = {
            "chemical": "No chemical fungicide or pesticide is indicated for suspected environmental/moisture stress. Avoid unnecessary sprays on stressed plants.",
            "organic": "Focus on irrigation timing, mulching, drainage furrows, and shade/windbreak support depending on heat or waterlogging conditions.",
            "prevention": [
                "Maintain even soil moisture without prolonged water stagnation around roots.",
                "Schedule irrigation and any approved sprays during cooler morning or evening hours.",
            ],
            "safety_note": "Spraying pesticides onto heat- or drought-stressed foliage increases phytotoxic burn risk.",
        }
        immediate = [
            f"Inspect {crop_lbl} root-zone moisture depth, drainage channels, and recent hot wind/rain events.",
            "Re-inspect after correcting irrigation/drainage for 2–3 days before taking further chemical steps.",
        ]

    return {
        "issue_category": issue_category,
        "problem_category_label": PROBLEM_CATEGORY_LABELS.get(issue_category, issue_category.replace("_", " ").title()),
        "treatment": {
            **treatment,
            "provenance": {
                "source_type": "agronomic_ipm_guide",
                "reference_name": f"AgroTech Safe {PROBLEM_CATEGORY_LABELS.get(issue_category, 'Agronomic')} Advisory (KVK verification advised)",
                "verification_requirement": "Confirm field cause locally before applying fertilizers or crop protection inputs.",
            },
        },
        "immediate_actions": immediate,
        "follow_up_monitoring": [
            "Re-assess symptom spread over the next 3–5 days and log observations in Disease History.",
            "Consult local KVK if new leaves continue to show decline.",
        ],
        "explanation": explanation or treatment["organic"],
    }


def _to_history_entry(
    *,
    record_id: str,
    created_at_iso: str,
    input_mode: str,
    result: Dict[str, Any],
    allocation_id: Optional[str] = None,
    plot_id: Optional[str] = None,
    plot_name: Optional[str] = None,
    image_id: Optional[str] = None,
    follow_up_notes: str = "",
    follow_up_status: Optional[str] = None,
) -> Dict[str, Any]:
    treatment = result.get("treatment") if isinstance(result.get("treatment"), dict) else {}
    recs = {
        "chemical": treatment.get("chemical") or "",
        "organic": treatment.get("organic") or "",
        "prevention": treatment.get("prevention") or result.get("prevention_methods") or result.get("guidance") or [],
        "safe_management": result.get("safe_management") or [],
        "safety_note": treatment.get("safety_note") or result.get("safety_disclaimer") or "",
        "when_to_consult_expert": result.get("when_to_consult_expert") or STANDARD_KVK_ESCALATION,
    }
    raw_fstatus = str(follow_up_status or result.get("follow_up_status") or "open").strip().lower()
    norm_fstatus = raw_fstatus if raw_fstatus in VALID_FOLLOW_UP_STATUSES else "open"
    entry = {
        "id": record_id,
        "diagnosis_date": created_at_iso,
        "input_mode": input_mode,
        "allocation_id": allocation_id or result.get("allocation_id") or None,
        "plot_id": plot_id or result.get("plot_id") or None,
        "plot_name": plot_name or result.get("plot_name") or None,
        "crop": result.get("crop") or "",
        "variety": result.get("variety") or None,
        "growth_stage": result.get("growth_stage") or None,
        "disease": result.get("disease") or result.get("message") or "Uncertain screening",
        "status": result.get("status") or "uncertain",
        "assessment_status": result.get("assessment_status") or ("possible_identification" if result.get("found") else "uncertain"),
        "is_confirmed_diagnosis": False,
        "confidence": result.get("confidence"),
        "severity": result.get("severity") or None,
        "plant_part": result.get("plant_part") or None,
        "affected_area": result.get("affected_area") or None,
        "issue_category": result.get("issue_category") or None,
        "problem_category_label": result.get("problem_category_label") or PROBLEM_CATEGORY_LABELS.get(str(result.get("issue_category") or ""), "Uncertain"),
        "image_quality_status": result.get("image_quality_status") or None,
        "symptoms": result.get("observations") or result.get("symptoms") or [],
        "possible_causes": result.get("possible_causes") or [],
        "spread_conditions": result.get("spread_conditions") or [],
        "alternative_causes": result.get("alternatives") or result.get("alternative_causes") or result.get("suggestions") or [],
        "explanation": result.get("explanation") or result.get("message") or "",
        "recommendations": recs,
        "provenance": result.get("provenance") or build_catalog_provenance(None),
        "detectedVia": result.get("detectedVia") or "",
        "image_id": image_id or result.get("image_id") or None,
        "image_url": f"/api/disease/images/{image_id}" if image_id else None,
        "follow_up_status": norm_fstatus,
        "follow_up_notes": follow_up_notes,
        "seasonal_task_id": result.get("seasonal_task_id") or None,
        "updated_at": created_at_iso,
    }
    return entry


def persist_farmer_diagnosis(
    *,
    user_id: Optional[str],
    user_email: Optional[str],
    input_mode: str,
    result: Dict[str, Any],
    allocation_id: Optional[str] = None,
    plot_id: Optional[str] = None,
    plot_name: Optional[str] = None,
    image_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Persist a diagnosis record consistently in DB mode (`DiseaseDetectionRecordModel`)
    or JSON fallback (`farmers.json["diseaseHistory"]`).
    Anonymous scans never write to any farmer's history.
    """
    if not user_id and not user_email:
        return None

    record_id = f"dis_{uuid.uuid4().hex[:14]}"
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat(timespec="seconds")
    entry = _to_history_entry(
        record_id=record_id,
        created_at_iso=now_iso,
        input_mode=input_mode,
        result=result,
        allocation_id=allocation_id,
        plot_id=plot_id,
        plot_name=plot_name,
        image_id=image_id,
    )

    if is_database_configured():
        try:
            resolved_uid = user_id
            with session_scope() as session:
                if not resolved_uid and user_email:
                    resolved_uid = session.execute(
                        select(UserModel.id).where(UserModel.email == user_email.strip().lower())
                    ).scalar_one_or_none()
                if not resolved_uid:
                    return None
                session.add(
                    DiseaseDetectionRecordModel(
                        id=record_id,
                        user_id=resolved_uid,
                        input_mode=input_mode[:32],
                        crop=str(entry.get("crop") or "")[:80] or None,
                        disease=str(entry.get("disease") or "")[:160] or None,
                        confidence=float(entry["confidence"]) if entry.get("confidence") is not None else None,
                        status=str(entry.get("status") or "uncertain")[:32],
                        detected_via=str(entry.get("detectedVia") or "")[:120] or None,
                        result_json=entry,
                        created_at=now_dt,
                    )
                )
            return entry
        except Exception as exc:
            print("Disease record persistence skipped:", type(exc).__name__)
            return None

    if not user_email:
        return None

    with farmer_router._JSON_FARMERS_LOCK:
        farmers = farmer_router.load_farmers()
        farmer = farmers.get(user_email)
        if not farmer:
            return None
        history = farmer.get("diseaseHistory")
        if not isinstance(history, list):
            history = []
        next_history = [entry, *history][:80]
        farmer["diseaseHistory"] = next_history
        farmers[user_email] = farmer
        if farmer.get("mobile"):
            farmers[farmer["mobile"]] = farmer
        farmer_router.save_farmers(farmers)
    return entry


def _orm_disease_row_to_entry(row: DiseaseDetectionRecordModel) -> Dict[str, Any]:
    raw = dict(row.result_json) if isinstance(row.result_json, dict) else {}
    if raw.get("id") and raw.get("diagnosis_date"):
        raw.setdefault("is_confirmed_diagnosis", False)
        if raw.get("image_id") and not raw.get("image_url"):
            raw["image_url"] = f"/api/disease/images/{raw['image_id']}"
        return raw
    created_iso = row.created_at.isoformat(timespec="seconds") if row.created_at else ""
    return _to_history_entry(
        record_id=row.id,
        created_at_iso=created_iso,
        input_mode=row.input_mode,
        result={
            "crop": row.crop or raw.get("crop") or "",
            "disease": row.disease or raw.get("disease") or "",
            "confidence": row.confidence if row.confidence is not None else raw.get("confidence"),
            "status": row.status,
            "detectedVia": row.detected_via or raw.get("detectedVia") or "",
            **raw,
        },
        allocation_id=raw.get("allocation_id"),
        plot_id=raw.get("plot_id"),
        plot_name=raw.get("plot_name"),
        image_id=raw.get("image_id"),
        follow_up_notes=str(raw.get("follow_up_notes") or ""),
    )


def list_farmer_diagnosis_history(
    *,
    user_id: Optional[str],
    user_email: Optional[str],
    allocation_id: Optional[str] = None,
    plot_id: Optional[str] = None,
    crop: Optional[str] = None,
    limit: int = 30,
) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    if is_database_configured():
        with session_scope() as session:
            uid = user_id
            if not uid and user_email:
                uid = session.execute(
                    select(UserModel.id).where(UserModel.email == user_email.strip().lower())
                ).scalar_one_or_none()
            if not uid:
                return []
            rows = (
                session.execute(
                    select(DiseaseDetectionRecordModel)
                    .where(DiseaseDetectionRecordModel.user_id == uid)
                    .order_by(DiseaseDetectionRecordModel.created_at.desc())
                )
                .scalars()
                .all()
            )
            records = [_orm_disease_row_to_entry(r) for r in rows]
    elif user_email:
        with farmer_router._JSON_FARMERS_LOCK:
            farmers = farmer_router.load_farmers()
            farmer = farmers.get(user_email) or {}
            raw_hist = farmer.get("diseaseHistory")
            if isinstance(raw_hist, list):
                records = [dict(item) for item in raw_hist if isinstance(item, dict)]

    filtered: List[Dict[str, Any]] = []
    crop_q = (crop or "").strip().lower()
    for rec in records:
        if allocation_id and str(rec.get("allocation_id") or "") != allocation_id.strip():
            continue
        if plot_id and str(rec.get("plot_id") or "") != plot_id.strip():
            continue
        if crop_q and crop_q not in str(rec.get("crop") or "").lower():
            continue
        filtered.append(rec)
    return filtered[:max(1, min(limit, 80))]


def get_farmer_diagnosis_record(
    *,
    user_id: Optional[str],
    user_email: Optional[str],
    record_id: str,
) -> Dict[str, Any]:
    rid = (record_id or "").strip()
    if is_database_configured():
        with session_scope() as session:
            row = session.execute(
                select(DiseaseDetectionRecordModel).where(DiseaseDetectionRecordModel.id == rid)
            ).scalar_one_or_none()
            if not row:
                raise HTTPException(status_code=404, detail="Diagnosis record not found.")
            if row.user_id != user_id:
                raise HTTPException(status_code=403, detail="You do not have permission to access this diagnosis record.")
            return _orm_disease_row_to_entry(row)

    with farmer_router._JSON_FARMERS_LOCK:
        farmers = farmer_router.load_farmers()
        farmer = farmers.get(user_email or "") or {}
        hist = farmer.get("diseaseHistory") if isinstance(farmer.get("diseaseHistory"), list) else []
        match = next((dict(item) for item in hist if isinstance(item, dict) and item.get("id") == rid), None)
        if not match:
            raise HTTPException(status_code=404, detail="Diagnosis record not found.")
        return match


def update_farmer_diagnosis_notes(
    *,
    user_id: Optional[str],
    user_email: Optional[str],
    record_id: str,
    follow_up_notes: Optional[str] = None,
    follow_up_status: Optional[str] = None,
    seasonal_task_id: Optional[str] = None,
) -> Dict[str, Any]:
    rid = (record_id or "").strip()
    cleaned_notes = (follow_up_notes or "").strip()[:1500] if follow_up_notes is not None else None
    norm_status = None
    if follow_up_status is not None:
        st = str(follow_up_status).strip().lower()
        if st not in VALID_FOLLOW_UP_STATUSES:
            raise HTTPException(
                status_code=422,
                detail=f"follow_up_status must be one of {VALID_FOLLOW_UP_STATUSES}.",
            )
        norm_status = st
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if is_database_configured():
        with session_scope() as session:
            row = session.execute(
                select(DiseaseDetectionRecordModel).where(DiseaseDetectionRecordModel.id == rid)
            ).scalar_one_or_none()
            if not row:
                raise HTTPException(status_code=404, detail="Diagnosis record not found.")
            if row.user_id != user_id:
                raise HTTPException(status_code=403, detail="You do not have permission to modify this diagnosis record.")
            entry = _orm_disease_row_to_entry(row)
            if cleaned_notes is not None:
                entry["follow_up_notes"] = cleaned_notes
            if norm_status is not None:
                entry["follow_up_status"] = norm_status
            if seasonal_task_id is not None:
                entry["seasonal_task_id"] = seasonal_task_id
            entry["updated_at"] = now_iso
            row.result_json = entry
            return entry

    with farmer_router._JSON_FARMERS_LOCK:
        farmers = farmer_router.load_farmers()
        farmer = farmers.get(user_email or "")
        if not farmer:
            raise HTTPException(status_code=401, detail="Farmer profile not found.")
        hist = farmer.get("diseaseHistory") if isinstance(farmer.get("diseaseHistory"), list) else []
        updated_entry: Optional[Dict[str, Any]] = None
        next_hist: List[Dict[str, Any]] = []
        for item in hist:
            if isinstance(item, dict) and item.get("id") == rid:
                updated_entry = {
                    **item,
                    **({"follow_up_notes": cleaned_notes} if cleaned_notes is not None else {}),
                    **({"follow_up_status": norm_status} if norm_status is not None else {}),
                    **({"seasonal_task_id": seasonal_task_id} if seasonal_task_id is not None else {}),
                    "updated_at": now_iso,
                }
                next_hist.append(updated_entry)
            else:
                next_hist.append(item)
        if updated_entry is None:
            raise HTTPException(status_code=404, detail="Diagnosis record not found.")
        farmer["diseaseHistory"] = next_hist
        farmers[user_email] = farmer
        if farmer.get("mobile"):
            farmers[farmer["mobile"]] = farmer
        farmer_router.save_farmers(farmers)
        return updated_entry


def verify_private_image_ownership(
    *,
    user_id: Optional[str],
    user_email: Optional[str],
    image_id: str,
) -> bytes:
    """Confirm the authenticated farmer owns `image_id` in their diagnosis history before serving bytes."""
    cleaned_id = (image_id or "").strip()
    if not _IMAGE_ID_PATTERN.fullmatch(cleaned_id):
        raise HTTPException(status_code=404, detail="Image not found.")

    history = list_farmer_diagnosis_history(user_id=user_id, user_email=user_email, limit=80)
    if not any(rec.get("image_id") == cleaned_id for rec in history):
        raise HTTPException(status_code=404, detail="Image not found.")

    for key_candidate in (user_id, user_email):
        if key_candidate:
            raw = load_private_disease_image_bytes(key_candidate, cleaned_id)
            if raw is not None:
                return raw
    raise HTTPException(status_code=404, detail="Image file not found.")


def build_chat_crop_health_context(
    *,
    authorization: Optional[str],
    allocation_id: Optional[str] = None,
    plot_id: Optional[str] = None,
    disease_record_id: Optional[str] = None,
    inline_health_context: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Build a concise, non-PII crop-health context block for the main AI chat (`/api/chat` & `/api/chat/stream`),
    combining selected crop/plot details and saved diagnosis history owned by the authenticated farmer.
    Never exposes PII (email, phone, password, GPS coordinates) to external AI providers.
    """
    lines: List[str] = []
    uid, email, farmer = resolve_authenticated_farmer_optional(authorization)

    if farmer and (allocation_id or plot_id):
        target = resolve_farmer_health_target(farmer, allocation_id=allocation_id, plot_id=plot_id)
        crop_parts = [
            f"Crop: {target['crop_name']}" if target.get("crop_name") else "",
            f"Variety: {target['variety']}" if target.get("variety") else "",
            f"Plot: {target['plot_name']}" if target.get("plot_name") else "",
            f"Growth stage: {target['growth_stage']}" if target.get("growth_stage") else "",
            f"Season: {target['season']}" if target.get("season") else "",
            f"Irrigation: {target['irrigation_method']}" if target.get("irrigation_method") else "",
        ]
        summary = " | ".join(p for p in crop_parts if p)
        if summary:
            lines.append(f"Selected Crop & Plot Context: {summary}")
    elif farmer:
        allocs = farmer.get("allocations") if isinstance(farmer.get("allocations"), list) else []
        if allocs:
            active_summary = ", ".join(
                f"{a.get('cropName')} ({a.get('plotName') or 'Plot'} · {a.get('currentGrowthStage') or a.get('cropStatus')})"
                for a in allocs[:4]
                if a.get("cropName")
            )
            if active_summary:
                lines.append(f"Active Farm Crops: {active_summary}")

    linked_record: Optional[Dict[str, Any]] = None
    if (uid or email) and disease_record_id and disease_record_id.strip():
        linked_record = get_farmer_diagnosis_record(user_id=uid, user_email=email, record_id=disease_record_id.strip())
    elif uid or email:
        recent = list_farmer_diagnosis_history(
            user_id=uid,
            user_email=email,
            allocation_id=allocation_id,
            plot_id=plot_id,
            limit=3,
        )
        if recent:
            linked_record = recent[0]

    rec_source = linked_record or (inline_health_context if isinstance(inline_health_context, dict) else None)
    if rec_source:
        recs = rec_source.get("recommendations") or rec_source.get("treatment") or {}
        prov = rec_source.get("provenance") or {}
        symptoms = rec_source.get("symptoms") or rec_source.get("observations") or []
        alts = rec_source.get("alternative_causes") or rec_source.get("alternatives") or []
        lines.append(
            "Linked Crop Health Assessment (preliminary screening, not a confirmed lab diagnosis):\n"
            f"- Crop: {rec_source.get('crop') or 'Not specified'}"
            + (f" | Plot: {rec_source.get('plot_name')}" if rec_source.get("plot_name") else "")
            + f"\n- Possible condition: {rec_source.get('disease') or rec_source.get('message') or 'Uncertain'}"
            + (f" (Confidence: {rec_source['confidence']}%)\n" if rec_source.get("confidence") is not None else " (Confidence: not assigned)\n")
            + (f"- Plant part / area: {rec_source.get('plant_part') or 'unclear'} / {rec_source.get('affected_area') or 'unspecified'}\n" if rec_source.get("plant_part") or rec_source.get("affected_area") else "")
            + (f"- Visible symptoms: {'; '.join(str(s) for s in symptoms[:5])}\n" if symptoms else "")
            + (f"- Alternative causes to check: {'; '.join(str(a) for a in alts[:4])}\n" if alts else "")
            + (f"- Catalog prevention/management: {recs.get('organic') or ''}; {recs.get('chemical') or ''}\n" if recs else "")
            + (f"- Reference source: {prov.get('reference_name')}\n" if isinstance(prov, dict) and prov.get("reference_name") else "")
            + (f"- Farmer follow-up notes: {rec_source.get('follow_up_notes')}\n" if rec_source.get("follow_up_notes") else "")
        )

    return "\n".join(lines).strip()
