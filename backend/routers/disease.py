import base64
import io
import json
from difflib import SequenceMatcher
import os
import re
import urllib.parse
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

import httpx
from fastapi import APIRouter, File, Form, Header, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field

from config import HF_TOKEN, get_hf_headers
from database import is_database_configured
from routers import farmer as farmer_router
from routers.farmer import get_authenticated_farmer
from services.farmer_db import db_update_farmer_profile
from services.ai_provider_service import (
    AIProviderError,
    extract_json_object,
    generate_ai_completion,
    generate_vision_json,
    get_gemini_candidate_models,
    is_gemini_configured,
    is_vision_provider_configured,
    resolve_disease_text_model,
)
from services.disease_health_service import (
    PROBLEM_CATEGORY_LABELS,
    STANDARD_KVK_ESCALATION,
    build_alternative_causes,
    build_catalog_provenance,
    build_non_infectious_guidance,
    build_structured_guidance_fields,
    get_farmer_diagnosis_record,
    list_farmer_diagnosis_history,
    normalize_problem_category,
    persist_farmer_diagnosis,
    resolve_authenticated_farmer_optional,
    resolve_farmer_health_target,
    sanitize_healthy_assessment,
    save_private_disease_image,
    update_farmer_diagnosis_notes,
    validate_and_normalize_disease_image,
    verify_private_image_ownership,
)

router = APIRouter(prefix="/api/disease", tags=["disease"])

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "crop_catalog.json"


def _clean_text(text: str) -> str:
    """Strip bracketed text and extra punctuation for search."""
    return re.sub(r"\(.*?\)", "", text).strip()


def _generate_videos(crop: str, disease: str) -> List[Dict[str, Any]]:
    """
    Generate authentic video links across YouTube, Instagram, and Facebook
    specifically tailored for the given crop and disease.
    """
    clean_d = _clean_text(disease)
    yt_query = f"{crop} {clean_d} disease identification treatment control"
    fb_query = f"{crop} {clean_d} control spray treatment"
    insta_tag = re.sub(r"[^a-zA-Z0-9]", "", clean_d.lower())
    if len(insta_tag) < 3:
        insta_tag = f"{crop.lower()}farming"

    encoded_yt = urllib.parse.quote(yt_query)
    encoded_fb = urllib.parse.quote(fb_query)

    return [
        {
            "platform": "youtube",
            "title": f"{crop} {clean_d}: Identification & Chemical/Organic Spray Guide",
            "channel": "Krishi Vigyan Kendra & Agri Experts",
            "duration": "8:20",
            "url": f"https://www.youtube.com/results?search_query={encoded_yt}",
            "badge": "YouTube Tutorial",
            "color": "#FF0000",
        },
        {
            "platform": "instagram",
            "title": f"Quick Field Symptoms & Spray Reel: #{crop.lower()} #{insta_tag}",
            "channel": "AgriTech Reels & Kisan Advisory",
            "duration": "0:55",
            "url": f"https://www.instagram.com/explore/tags/{insta_tag}/",
            "badge": "Instagram Reel",
            "color": "#E1306C",
        },
        {
            "platform": "facebook",
            "title": f"Farmer Community Discussion & Live Spray Video: {crop} {clean_d}",
            "channel": "Indian Farmers Group & Extension Live",
            "duration": "12:45",
            "url": f"https://www.facebook.com/watch/search/?q={encoded_fb}",
            "badge": "Facebook Video",
            "color": "#1877F2",
        },
    ]


def _build_disease_database() -> Dict[str, Dict[str, Any]]:
    """Build indexed dictionary of diseases from crop_catalog.json and PlantVillage classes."""
    db: Dict[str, Dict[str, Any]] = {}

    if DATA_FILE.exists():
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                crops = json.load(f)

            for crop in crops:
                cname = crop.get("name", "")
                cid = crop.get("id", "")
                pd = crop.get("pest_disease", {})

                for d in pd.get("diseases", []):
                    dname = d.get("name", "")
                    clean_d = _clean_text(dname)
                    key = f"{cid}___{clean_d}".lower().replace(" ", "_")

                    symptoms = d.get("symptoms", "")
                    if isinstance(symptoms, str):
                        symptoms_list = [s.strip() for s in symptoms.split(";") if s.strip()] or [symptoms]
                    else:
                        symptoms_list = symptoms or ["Foliar spots, discoloration, or tissue breakdown on plant leaves."]

                    control_text = d.get("control", "")
                    chem_match = re.search(r"spray\s+([^;\.]+)", control_text, re.IGNORECASE)
                    chemical = control_text
                    organic = ""
                    if "resistant" in control_text.lower():
                        organic += " Use certified disease-resistant crop varieties."

                    db[key] = {
                        "id": key,
                        "crop": cname,
                        "crop_id": cid,
                        "disease": dname,
                        "clean_disease": clean_d,
                        "type": "disease",
                        "catalog_source": "crop_catalog",
                        "symptoms": symptoms_list,
                        "treatment": {
                            "chemical": chemical,
                            "organic": organic,
                            "prevention": [
                                "Follow strict 2 to 3 year crop rotation away from host plants",
                                "Maintain optimal plant spacing for maximum sunlight and aeration",
                                "Avoid late evening overhead irrigation to keep leaf canopy dry",
                                "Collect and destroy severely infected plant debris from the field",
                            ],
                        },
                        "videos": _generate_videos(cname, clean_d),
                    }

                for p in pd.get("pests", []):
                    pname = p.get("name", "")
                    clean_p = _clean_text(pname)
                    key = f"{cid}___{clean_p}".lower().replace(" ", "_")

                    symptoms = p.get("symptoms", "")
                    if isinstance(symptoms, str):
                        symptoms_list = [s.strip() for s in symptoms.split(";") if s.strip()] or [symptoms]
                    else:
                        symptoms_list = symptoms or ["Insect feeding damage, leaf curling, or holes in vegetative parts."]

                    control_text = p.get("control", "")
                    db[key] = {
                        "id": key,
                        "crop": cname,
                        "crop_id": cid,
                        "disease": pname,
                        "clean_disease": clean_p,
                        "type": "pest",
                        "catalog_source": "crop_catalog",
                        "symptoms": symptoms_list,
                        "treatment": {
                            "chemical": control_text,
                            "organic": "",
                            "prevention": [
                                "Install pheromone traps early in the season for pest scouting",
                                "Deep summer ploughing to expose pupae to scorching sunlight and predators",
                                "Conserve beneficial natural predators like ladybird beetles and spiders",
                                "Avoid excessive nitrogen application which attracts sucking pests",
                            ],
                        },
                        "videos": _generate_videos(cname, clean_p),
                    }
        except Exception as e:
            print("Error loading crop catalog for disease DB:", e)

    # Standard PlantVillage models mapping
    pv_standards = {
        "tomato___early_blight": ("Tomato", "Early Blight (Alternaria solani)", [
            "Concentric target-board rings on older, lower leaves",
            "Yellow halo surrounding each circular necrotic leaf spot",
            "Lower leaves turn brown, wither, and drop prematurely"
        ], "Spray Copper Oxychloride 50 WP @ 2.5 g/L or Mancozeb 75 WP @ 2 g/L at 7–10 day intervals.", "Neem oil spray (5 ml/L) combined with removal and burning of lower infected leaves."),
        "tomato___late_blight": ("Tomato", "Late Blight (Phytophthora infestans)", [
            "Large water-soaked dark brown/black lesions on leaves and stems",
            "White fungal mold on leaf undersides in humid or foggy conditions",
            "Rapid collapse of foliage and dark firm rot on tomato fruits"
        ], "Spray Metalaxyl 8% + Mancozeb 64% WP (Ridomil MZ @ 2 g/L) or Cymoxanil + Mancozeb @ 2 g/L.", "Apply copper hydroxide organic sprays and immediately pull out and destroy infected vines."),
        "tomato___healthy": ("Tomato", "Healthy Plant (No Disease Detected)", [
            "Vibrant green leaves with no necrotic spots, chlorosis, or powder",
            "Sturdy upright stems and normal foliage canopy",
            "No pest feeding marks or viral curling"
        ], "No chemical treatment required.", "Continue preventive neem oil application every 14 days and balanced bio-fertilizers."),
        "potato___early_blight": ("Potato", "Early Blight (Alternaria solani)", [
            "Small dark brown spots enlarging into concentric rings on lower leaves",
            "Yellow halo around leaf lesions and premature defoliation",
            "Depressed brown corky lesions on tuber skin"
        ], "Spray Chlorothalonil 75 WP @ 2 g/L or Mancozeb 75 WP @ 2.5 g/L.", "Foliar spray of Trichoderma viride @ 5 g/L; avoid night sprinkler irrigation."),
        "potato___late_blight": ("Potato", "Late Blight (Phytophthora infestans)", [
            "Water-soaked pale to dark green lesions turning brown-black",
            "White fungal downy growth on leaf undersides under high humidity",
            "Rapid blight spread and foul odor in field"
        ], "Prophylactic spray of Mancozeb @ 2.5 g/L; curative spray of Dimethomorph 50 WP @ 1 g/L.", "Plant certified blight-resistant seed tubers and earth up ridges well."),
        "apple___apple_scab": ("Apple", "Apple Scab (Venturia inaequalis)", [
            "Dull olive-green velvety spots on leaves turning brown and scabby",
            "Corky, cracked, deformed patches on apple fruit surface"
        ], "Spray Difenoconazole 25 EC @ 0.5 ml/L or Captan 50 WP @ 2 g/L at petal fall.", "Apply 5% urea spray on fallen leaves in autumn to accelerate leaf decomposition."),
        "grape___black_rot": ("Grapes", "Black Rot (Guignardia bidwellii)", [
            "Small circular reddish-brown leaf spots with black fruiting specks",
            "Berries shrivel into hard, black, wrinkled mummies hanging on vine"
        ], "Spray Myclobutanil 10 WP @ 1 g/L or Mancozeb 75 WP @ 2 g/L.", "Prune infected canes and remove all mummified grape clusters from vineyard."),
    }

    for key, (crop, disease, symptoms, chem, org) in pv_standards.items():
        if key not in db:
            clean_d = _clean_text(disease)
            db[key] = {
                "id": key,
                "crop": crop,
                "crop_id": crop.lower(),
                "disease": disease,
                "clean_disease": clean_d,
                "type": "disease",
                "catalog_source": "plantvillage_standard",
                "symptoms": symptoms,
                "treatment": {
                    "chemical": chem,
                    "organic": org,
                    "prevention": [
                        "Follow recommended plant spacing for maximum sunlight penetration",
                        "Use drip irrigation to prevent splash dispersal of fungal spores",
                        "Apply balanced organic compost and certified disease-free seeds",
                        "Sanitize pruners and tools between rows",
                    ],
                },
                "videos": _generate_videos(crop, clean_d),
            }

    return db


DISEASE_DB = _build_disease_database()


class SymptomQuery(BaseModel):
    crop: Optional[str] = Field(default="", description="Crop name if known")
    description: str = Field(min_length=2, max_length=2000, description="Symptoms in farmer's words")
    language: Optional[str] = "English"
    model: Optional[str] = Field(default=None, description="Optional explicit AI model override")
    allocation_id: Optional[str] = Field(default=None, max_length=64)
    plot_id: Optional[str] = Field(default=None, max_length=64)
    symptom_categories: Optional[List[str]] = Field(default=None, max_length=12)
    variety: Optional[str] = Field(default=None, max_length=100)
    growth_stage: Optional[str] = Field(default=None, max_length=100)
    weather_condition: Optional[str] = Field(default=None, max_length=160)
    mode: Optional[Literal["daily_use", "my_farm"]] = None


class FollowUpNotesUpdateRequest(BaseModel):
    follow_up_notes: Optional[str] = Field(default=None, max_length=1500)
    follow_up_status: Optional[Literal["open", "monitoring", "kvk_consulted", "resolved"]] = None
    mode: Optional[Literal["daily_use", "my_farm"]] = None


class FollowUpTaskCreateRequest(BaseModel):
    due_date: Optional[str] = Field(default=None, max_length=32)
    notes: Optional[str] = Field(default=None, max_length=400)
    mode: Optional[Literal["daily_use", "my_farm"]] = None


def _resolve_disease_mode(
    farmer: Optional[Dict[str, Any]],
    *,
    request_mode: Optional[str] = None,
    header_mode: Optional[str] = None,
) -> str:
    pref_mode = ""
    if isinstance(farmer, dict):
        prefs = farmer.get("preferences")
        if isinstance(prefs, dict):
            pref_mode = str(prefs.get("appMode") or "").strip().lower()
        if not pref_mode:
            pref_mode = str(farmer.get("appMode") or "").strip().lower()
    return (request_mode or "").strip().lower() or (header_mode or "").strip().lower() or pref_mode


def _assert_my_farm_disease_access(
    farmer: Optional[Dict[str, Any]],
    *,
    request_mode: Optional[str] = None,
    header_mode: Optional[str] = None,
) -> None:
    if _resolve_disease_mode(farmer, request_mode=request_mode, header_mode=header_mode) == "daily_use":
        raise HTTPException(
            status_code=403,
            detail="Private disease history and farm-linked crop health records are restricted in Daily Use mode. Switch to My Farm mode.",
        )


def _map_symptom_to_disease(symptom_key: str, crop_hint: str = "") -> Optional[Dict[str, Any]]:
    clean_crop = (crop_hint or "").lower().strip()

    # 1. If crop is specified, search in that crop's diseases
    if clean_crop:
        for item in DISEASE_DB.values():
            if clean_crop in item["crop"].lower() or clean_crop in item["crop_id"].lower():
                dname = item["disease"].lower()
                if symptom_key == "healthy":
                    return {
                        "disease": f"Healthy {item['crop']} Plant (No Disease Detected)",
                        "crop": item["crop"],
                        "symptoms": ["Vibrant green leaves with no necrotic spots, chlorosis, or powder.", "Sturdy upright stems and healthy foliage canopy."],
                        "treatment": {
                            "chemical": "No chemical treatment required.",
                            "organic": "Maintain standard preventive neem oil spray every 14 days and bio-fertilizer schedule.",
                            "prevention": ["Ensure balanced irrigation and proper plant spacing for good airflow."],
                        },
                        "videos": _generate_videos(item["crop"], "Healthy Plant Care"),
                    }
                elif symptom_key in dname or (symptom_key == "early_blight" and "blight" in dname) or (symptom_key == "rust" and "rust" in dname) or (symptom_key == "powdery_mildew" and "mildew" in dname):
                    return item
        # If no exact symptom match for this crop, return the primary disease of this crop
        for item in DISEASE_DB.values():
            if clean_crop in item["crop"].lower():
                return item

    # 2. If no crop specified, map symptom_key to standard primary commercial disease
    primary_mappings = {
        "healthy": "tomato___healthy",
        "early_blight": "tomato___early_blight",
        "late_blight": "tomato___late_blight",
        "powdery_mildew": "grapes___powdery_mildew",
        "rust": "wheat___yellow_/_brown_rust",
        "mosaic": "soybean___yellow_mosaic_virus",
        "leaf_spot": "tomato___early_blight",
    }
    target_key = primary_mappings.get(symptom_key, "tomato___early_blight")
    if target_key in DISEASE_DB:
        return DISEASE_DB[target_key]

    for k, v in DISEASE_DB.items():
        if symptom_key in k:
            return v
    return list(DISEASE_DB.values())[0]


def _crop_matches(candidate: str, crop: str) -> bool:
    aliases = {"rice (paddy)": "rice", "paddy": "rice", "grapes": "grape"}
    candidate_key = aliases.get(candidate.lower().strip(), candidate.lower().strip())
    crop_key = aliases.get(crop.lower().strip(), crop.lower().strip())
    return not crop_key or crop_key in candidate_key or candidate_key in crop_key


def _match_disease_label(label: str, crop_hint: str = "") -> Optional[Dict[str, Any]]:
    normalized = re.sub(r"[^a-z0-9]+", " ", label.lower()).strip()
    if not normalized:
        return None
    candidates = [item for item in DISEASE_DB.values() if _crop_matches(item["crop"], crop_hint)]
    if not candidates:
        candidates = list(DISEASE_DB.values())
    best_item = None
    best_score = 0.0
    for item in candidates:
        disease_name = re.sub(r"[^a-z0-9]+", " ", _clean_text(item["disease"]).lower()).strip()
        crop_name = re.sub(r"[^a-z0-9]+", " ", item["crop"].lower()).strip()
        combined = f"{crop_name} {disease_name}"
        score = max(
            SequenceMatcher(None, normalized, combined).ratio(),
            SequenceMatcher(None, normalized, disease_name).ratio(),
        )
        label_tokens = set(normalized.split())
        candidate_tokens = set(combined.split())
        if label_tokens and label_tokens <= candidate_tokens:
            score = max(score, 0.82)
        if score > best_score:
            best_score, best_item = score, item
    return best_item if best_score >= 0.52 else None


def _disease_candidates(crop: str = "", description: str = "", limit: int = 48) -> List[Dict[str, str]]:
    query_tokens = set(re.findall(r"[a-z]{3,}", description.lower()))
    scored = []
    for item in DISEASE_DB.values():
        if crop and not _crop_matches(item["crop"], crop):
            continue
        searchable = " ".join([item["crop"], item["disease"], *item.get("symptoms", [])]).lower()
        overlap = len(query_tokens & set(re.findall(r"[a-z]{3,}", searchable)))
        scored.append((overlap, item))
    if not scored and crop:
        return _disease_candidates("", description, limit)
    scored.sort(key=lambda entry: entry[0], reverse=True)
    return [
        {"crop": item["crop"], "disease": item["disease"], "symptoms": "; ".join(item.get("symptoms", [])[:3])}
        for _, item in scored[:limit]
    ]


def _safe_photo_treatment(item: Dict[str, Any]) -> Dict[str, Any]:
    treatment = dict(item.get("treatment") or {})
    healthy = "healthy" in str(item.get("disease", "")).lower()
    if healthy:
        treatment["chemical"] = "No disease treatment is indicated for no visible lesions in this view. Do not spray pesticides preventively unless a field expert confirms a need."
        treatment["organic"] = "Continue balanced irrigation, nutrition, and regular field scouting."
    else:
        treatment["chemical"] = treatment.get("chemical") or "No crop-specific medicine is listed in this guide. Confirm the diagnosis with your KVK before treatment."
        treatment["organic"] = treatment.get("organic") or "No crop-specific biological treatment is listed. Use sanitation and monitoring while you seek local advice."
    treatment["provenance"] = build_catalog_provenance(item)
    treatment["safety_note"] = "This screening is an assessment, not a confirmed diagnosis. Confirm the issue and verify that any product is registered for this crop before application. Follow the product label, PPE, and pre-harvest interval."
    return treatment


def _sanitize_farmer_answers(farmer_answers: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Keep strictly non-PII agronomic observation fields before passing context to external AI."""
    if not isinstance(farmer_answers, dict):
        return {}
    allowed_keys = (
        "plantPart",
        "onset",
        "spread",
        "stage",
        "priorSpray",
        "plotName",
        "variety",
        "season",
        "soilType",
        "waterAvailability",
        "irrigationMethod",
        "weatherCondition",
        "symptomTags",
    )
    return {
        k: (", ".join(str(x) for x in farmer_answers[k]) if isinstance(farmer_answers[k], list) else str(farmer_answers[k])).strip()[:160]
        for k in allowed_keys
        if farmer_answers.get(k) not in (None, "", [])
    }


async def _cloud_vision_classify(
    sanitized_jpeg_bytes: bytes,
    crop: str,
    language: str = "English",
    farmer_answers: Optional[Dict[str, Any]] = None,
    preferred_model: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Classify a sanitized leaf image with configured Vision providers (Gemini/OpenAI/Ollama LLaVA), grounded in the crop disease catalog."""
    try:
        candidates = _disease_candidates(crop)
        allowed_names = list(dict.fromkeys(f"{entry['crop']} — {entry['disease']}" for entry in candidates))
        answer_language = language if language in {"English", "Marathi", "Hindi"} else "English"
        safe_answers = _sanitize_farmer_answers(farmer_answers)
        prompt = (
            "First describe visible evidence carefully, then give a cautious differential. Do not infer from filename. "
            "Use the farmer-selected crop as the crop identity when supplied; never silently substitute another crop. "
            "Identify the visible plant_part (leaf, fruit, stem, root, entire_plant, or unclear), affected_area (e.g. lower leaves, leaf margins, fruit skin, or unclear), "
            "and image_quality_status (good, blurry, too_dark, too_far, incomplete, or unclear). "
            "Also classify issue_category as one of: fungal_disease, bacterial_disease, viral_disease, pest_infestation, nutrient_deficiency, environmental_stress, physical_injury, no_disease_detected_in_view, or uncertain. "
            "Do NOT classify every crop issue as an infectious disease: distinguish fungal, bacterial, and viral diseases from pest infestations, nutrient deficiencies, heat/water stress, or physical injury. "
            "Only diagnose symptoms visible on that plant part: do not diagnose root nematodes from fruit/leaf images, and do not diagnose leaf-only viruses from fruit-only images. "
            "Return one JSON object only with keys: is_plant (boolean), crop (string), plant_part (string), affected_area (string), image_quality_status (string), "
            "issue_category (string), disease (string or 'uncertain'), confidence (number from 0 to 1, conservative; omit or keep below 0.55 if unsure), "
            "visual_signs (array of short objective observations), possible_causes (array of short strings), spread_conditions (array of short strings), "
            "alternative_diseases (array of alternative causes or differential diagnoses), explanation (string). Do not recommend pesticide brand names or dosages. "
            "Never claim a whole plant is guaranteed healthy merely because lesions are not visible. "
            "If the photo is blurry, incomplete, too dark, too far, or evidence is insufficient, set disease to 'uncertain' and confidence below 0.55. "
            f"Write explanation, visual_signs, possible_causes, and spread_conditions in {answer_language}. Farmer-selected crop: {crop or 'not specified'}. "
            f"Agronomic observations (non-PII context only; do not treat as visual evidence): {json.dumps(safe_answers, ensure_ascii=False)}. "
            f"Candidate disease records: {json.dumps(allowed_names, ensure_ascii=False)}"
        )
        return await generate_vision_json(
            prompt,
            sanitized_jpeg_bytes,
            mime_type="image/jpeg",
            preferred_model=preferred_model,
        )
    except Exception as error:
        print("Cloud vision diagnosis error:", type(error).__name__)
        return None


def _attach_history_metadata(
    result: Dict[str, Any],
    *,
    target: Dict[str, Any],
    user_id: Optional[str],
    user_email: Optional[str],
    input_mode: str,
    image_id: Optional[str] = None,
) -> Dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    enriched = {
        **result,
        "allocation_id": target.get("allocation_id"),
        "plot_id": target.get("plot_id"),
        "plot_name": target.get("plot_name"),
        "variety": result.get("variety") or target.get("variety"),
        "growth_stage": result.get("growth_stage") or target.get("growth_stage"),
        "issue_category": result.get("issue_category") or "uncertain",
        "problem_category_label": result.get("problem_category_label")
        or PROBLEM_CATEGORY_LABELS.get(str(result.get("issue_category") or "uncertain"), "Uncertain / Needs Confirmation"),
        "diagnosis_date": now_iso,
        "image_id": image_id,
        "image_url": f"/api/disease/images/{image_id}" if image_id else None,
        "is_confirmed_diagnosis": False,
        "safety_disclaimer": (
            "AI disease analysis is a screening assessment, not a confirmed laboratory diagnosis. "
            "Verify symptoms with a local KVK or Agriculture Officer before spraying."
        ),
    }
    saved = persist_farmer_diagnosis(
        user_id=user_id,
        user_email=user_email,
        input_mode=input_mode,
        result=enriched,
        allocation_id=target.get("allocation_id"),
        plot_id=target.get("plot_id"),
        plot_name=target.get("plot_name"),
        image_id=image_id,
    )
    if saved:
        enriched["record_id"] = saved["id"]
    return enriched


@router.post("/analyze")
async def analyze_leaf(
    file: UploadFile = File(...),
    crop: Optional[str] = Form(""),
    language: Optional[str] = Form("English"),
    farmer_answers: Optional[str] = Form("{}"),
    allocation_id: Optional[str] = Form(None),
    plot_id: Optional[str] = Form(None),
    model: Optional[str] = Form(None),
    weather_condition: Optional[str] = Form(None),
    mode: Optional[Literal["daily_use", "my_farm"]] = Form(None),
    authorization: Optional[str] = Header(None),
    x_app_mode: Optional[str] = Header(None, alias="X-App-Mode"),
):
    """Diagnose a crop image safely with configured Vision models (Gemini/OpenAI/Ollama LLaVA), then Hugging Face classifier."""
    contents = await file.read()
    sanitized_jpeg, _ = validate_and_normalize_disease_image(contents, file.content_type)

    try:
        answers = json.loads(farmer_answers or "{}")
    except (TypeError, json.JSONDecodeError):
        answers = {}
    if not isinstance(answers, dict):
        answers = {}

    user_id, user_email, farmer = resolve_authenticated_farmer_optional(authorization)
    effective_mode = _resolve_disease_mode(farmer, request_mode=mode, header_mode=x_app_mode)
    if effective_mode == "daily_use":
        if (allocation_id and allocation_id.strip()) or (plot_id and plot_id.strip()):
            raise HTTPException(
                status_code=403,
                detail="Crop allocations and private farm plots cannot be accessed in Daily Use mode.",
            )
        user_id = None
        user_email = None
        farmer = None

    target = resolve_farmer_health_target(
        farmer,
        allocation_id=allocation_id,
        plot_id=plot_id,
        crop_hint=crop or "",
    )
    effective_crop = target.get("crop_name") or (crop or "").strip()
    if target.get("growth_stage") and not answers.get("stage"):
        answers["stage"] = target["growth_stage"]
    if target.get("variety") and not answers.get("variety"):
        answers["variety"] = target["variety"]
    if target.get("season") and not answers.get("season"):
        answers["season"] = target["season"]
    if target.get("soil_type") and not answers.get("soilType"):
        answers["soilType"] = target["soil_type"]
    if target.get("water_availability") and not answers.get("waterAvailability"):
        answers["waterAvailability"] = target["water_availability"]
    if target.get("irrigation_method") and not answers.get("irrigationMethod"):
        answers["irrigationMethod"] = target["irrigation_method"]
    if weather_condition and not answers.get("weatherCondition"):
        answers["weatherCondition"] = weather_condition.strip()

    saved_image_id: Optional[str] = None
    if user_id or user_email:
        saved_image_id = save_private_disease_image(user_id or user_email or "", sanitized_jpeg)

    vision = await _cloud_vision_classify(
        sanitized_jpeg,
        effective_crop,
        language or "English",
        answers,
        preferred_model=model,
    )
    if vision:
        raw_conf = vision.get("confidence")
        parsed_confidence: Optional[float] = None
        if raw_conf is not None and not isinstance(raw_conf, bool):
            try:
                conf_num = float(raw_conf)
                if 0 <= conf_num <= 100:
                    parsed_confidence = conf_num * 100 if conf_num <= 1 else conf_num
            except (TypeError, ValueError):
                parsed_confidence = None

        disease_label = str(vision.get("disease", "")).strip()
        quality_status = str(vision.get("image_quality_status") or "unclear").strip().lower()
        issue_category = normalize_problem_category(vision.get("issue_category"), disease_label)
        alt_causes = build_alternative_causes(vision.get("alternative_diseases"), issue_category=issue_category)

        if not vision.get("is_plant"):
            not_plant_res = {
                "found": False,
                "status": "not_plant",
                "assessment_status": "insufficient_image",
                "message": "This image does not look like a crop leaf or plant part.",
                "explanation": vision.get("explanation", "Please upload a clear photo of the affected leaf, stem, or fruit."),
                "crop": effective_crop,
                "plant_part": vision.get("plant_part", "unclear"),
                "affected_area": vision.get("affected_area", "unclear"),
                "image_quality_status": quality_status,
                "issue_category": "uncertain",
                "alternative_causes": alt_causes,
                "when_to_consult_expert": STANDARD_KVK_ESCALATION,
                "provenance": build_catalog_provenance(None),
                "guidance": [
                    "Photograph one affected leaf or plant part in natural daylight, with symptoms in focus.",
                    "Include both healthy and affected margins and avoid strong shadows.",
                ],
                "detectedVia": vision.get("model", "AgroTech Cloud Vision"),
            }
            return _attach_history_metadata(
                not_plant_res,
                target=target,
                user_id=user_id,
                user_email=user_email,
                input_mode="image",
                image_id=saved_image_id,
            )

        unsuitable_quality = quality_status in {"blurry", "too_dark", "too_far", "incomplete", "unclear"}
        if (
            not disease_label
            or disease_label.lower() in {"uncertain", "unknown", "none"}
            or parsed_confidence is None
            or parsed_confidence < 70
            or unsuitable_quality
        ):
            guidance_fields = build_structured_guidance_fields(None, vision_data=vision)
            uncertain_res = {
                "found": False,
                "status": "uncertain",
                "assessment_status": "uncertain",
                "confidence": round(parsed_confidence, 1) if parsed_confidence is not None else None,
                "message": (
                    "The photo is blurry, incomplete, or lacks enough evidence for a reliable assessment. Please upload a clearer image."
                    if unsuitable_quality
                    else "The photo does not provide enough evidence for a confident assessment."
                ),
                "explanation": vision.get(
                    "explanation",
                    "Visible signs could overlap across multiple diseases, pest damage, nutrient deficiency, or environmental stress.",
                ),
                "observations": vision.get("visual_signs", []),
                "crop": effective_crop or vision.get("crop", ""),
                "plant_part": vision.get("plant_part", "unclear"),
                "affected_area": vision.get("affected_area", "unclear"),
                "image_quality_status": quality_status,
                "issue_category": issue_category,
                "suggestions": alt_causes,
                "alternatives": alt_causes,
                "alternative_causes": alt_causes,
                **guidance_fields,
                "guidance": [
                    "Retake a sharp photo of the affected plant part and leaf underside in daylight.",
                    "Select the exact crop and plot and note when symptoms started.",
                    "Compare disease possibilities against pest feeding, nutrient deficiency, or water stress.",
                    "Ask a local KVK or agriculture officer to confirm before spraying.",
                ],
                "detectedVia": vision.get("model", "AgroTech Cloud Vision"),
            }
            return _attach_history_metadata(
                uncertain_res,
                target=target,
                user_id=user_id,
                user_email=user_email,
                input_mode="image",
                image_id=saved_image_id,
            )

        matched = _match_disease_label(disease_label, effective_crop or str(vision.get("crop", "")))
        non_infectious_cats = {"pest_infestation", "nutrient_deficiency", "environmental_stress", "physical_injury"}
        if not matched and issue_category in non_infectious_cats:
            guidance_fields = build_structured_guidance_fields(None, vision_data=vision)
            non_inf = build_non_infectious_guidance(
                crop_name=effective_crop or str(vision.get("crop", "")),
                issue_category=issue_category,
                label=disease_label,
                explanation=vision.get("explanation", ""),
            )
            non_inf_res = {
                "found": True,
                "status": "identified",
                "assessment_status": "possible_identification",
                "disease": disease_label,
                "crop": effective_crop or vision.get("crop", "") or "Crop",
                "confidence": round(min(parsed_confidence, 95.0), 1),
                "severity": "Needs field confirmation",
                "plant_part": vision.get("plant_part", "unclear"),
                "affected_area": vision.get("affected_area", "foliage"),
                "image_quality_status": quality_status,
                "symptoms": vision.get("visual_signs", []),
                "observations": vision.get("visual_signs", []),
                "treatment": non_inf["treatment"],
                "videos": _generate_videos(effective_crop or "Crop", disease_label),
                "detectedVia": vision.get("model", "AgroTech Cloud Vision"),
                "alternatives": alt_causes,
                "alternative_causes": alt_causes,
                **guidance_fields,
                **non_inf,
            }
            return _attach_history_metadata(
                non_inf_res,
                target=target,
                user_id=user_id,
                user_email=user_email,
                input_mode="image",
                image_id=saved_image_id,
            )

        if not matched:
            guidance_fields = build_structured_guidance_fields(None, vision_data=vision)
            unmatched_res = {
                "found": False,
                "status": "uncertain",
                "assessment_status": "uncertain",
                "confidence": round(parsed_confidence, 1) if parsed_confidence is not None else None,
                "message": "The visual screening noted a possible issue, but it did not safely match a verified catalog guide entry.",
                "explanation": vision.get(
                    "explanation",
                    "Possible condition could not be mapped to a verified AgroTech disease/pest reference. Avoid spraying without local confirmation.",
                ),
                "observations": vision.get("visual_signs", []),
                "crop": effective_crop or vision.get("crop", ""),
                "plant_part": vision.get("plant_part", "unclear"),
                "affected_area": vision.get("affected_area", "unclear"),
                "image_quality_status": quality_status,
                "issue_category": issue_category,
                "alternatives": alt_causes,
                "alternative_causes": alt_causes,
                **guidance_fields,
                "guidance": [
                    "Share the crop name and clear field photos with your local KVK or Agriculture Officer.",
                    "Do not apply a chemical pesticide based solely on an unverified visual screen.",
                ],
                "detectedVia": vision.get("model", "AgroTech Cloud Vision"),
            }
            return _attach_history_metadata(
                unmatched_res,
                target=target,
                user_id=user_id,
                user_email=user_email,
                input_mode="image",
                image_id=saved_image_id,
            )

        disease_name_low = matched["disease"].lower()
        is_healthy_label = "healthy" in disease_name_low or issue_category == "no_disease_detected_in_view"
        resolved_issue_cat = normalize_problem_category(issue_category, matched["disease"], matched.get("type", ""))
        guidance_fields = build_structured_guidance_fields(matched, vision_data=vision)
        base_result = {
            "found": True,
            "status": "identified",
            "assessment_status": "no_disease_detected_in_view" if is_healthy_label else "possible_identification",
            "disease": matched["disease"],
            "crop": matched["crop"],
            "confidence": round(min(parsed_confidence, 95.0), 1),
            "severity": "Monitor Regularly" if is_healthy_label else "Needs field confirmation",
            "plant_part": vision.get("plant_part", "unclear"),
            "affected_area": vision.get("affected_area", "foliage"),
            "image_quality_status": quality_status,
            "issue_category": resolved_issue_cat,
            "problem_category_label": PROBLEM_CATEGORY_LABELS.get(resolved_issue_cat, "Crop Issue"),
            "symptoms": matched.get("symptoms", []),
            "observations": vision.get("visual_signs", []),
            "explanation": vision.get("explanation", ""),
            "treatment": _safe_photo_treatment(matched),
            "videos": matched.get("videos", []),
            "detectedVia": vision.get("model", "AgroTech Cloud Vision"),
            "alternatives": alt_causes,
            "alternative_causes": alt_causes,
            **guidance_fields,
        }
        if is_healthy_label:
            base_result = sanitize_healthy_assessment(base_result, matched["crop"])
        return _attach_history_metadata(
            base_result,
            target=target,
            user_id=user_id,
            user_email=user_email,
            input_mode="image",
            image_id=saved_image_id,
        )

    # Optional external image classifier. Map class labels carefully; never use the upload filename as a diagnosis.
    if HF_TOKEN and not (model and model.strip().lower().startswith("ollama:")):
        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                response = await client.post(
                    "https://router.huggingface.co/hf-inference/models/linkanjarad/mobilenet_v2_1.0_224-plant-disease-identification",
                    headers=get_hf_headers(),
                    content=sanitized_jpeg,
                )
            data = response.json() if response.status_code == 200 else None
            if isinstance(data, list) and data:
                best = max((item for item in data if isinstance(item, dict)), key=lambda item: float(item.get("score", 0)), default=None)
                if best and float(best.get("score", 0)) >= 0.7:
                    matched = _match_disease_label(str(best.get("label", "")), effective_crop)
                    if matched:
                        confidence = round(min(float(best["score"]) * 100, 95.0), 1)
                        is_healthy_label = "healthy" in matched["disease"].lower()
                        guidance_fields = build_structured_guidance_fields(matched)
                        alt_causes = build_alternative_causes([], issue_category="disease")
                        hf_result = {
                            "found": True,
                            "status": "identified",
                            "assessment_status": "no_disease_detected_in_view" if is_healthy_label else "possible_identification",
                            "disease": matched["disease"],
                            "crop": matched["crop"],
                            "confidence": confidence,
                            "severity": "Needs field confirmation",
                            "plant_part": "leaf",
                            "affected_area": "foliage",
                            "issue_category": "no_disease_detected_in_view" if is_healthy_label else "disease",
                            "symptoms": matched.get("symptoms", []),
                            "explanation": (
                                f"Primary visual AI reasoning was unavailable for this photo, so the backup plant-disease "
                                f"image classifier matched leaf patterns to {matched['crop']} — {matched['disease']} "
                                f"({confidence}% classifier score). Verify visible symptoms and rule out nutrient stress or pests with your local KVK before spraying."
                            ),
                            "treatment": _safe_photo_treatment(matched),
                            "videos": matched.get("videos", []),
                            "detectedVia": "Plant disease image classifier (Hugging Face fallback)",
                            "alternatives": alt_causes,
                            "alternative_causes": alt_causes,
                            **guidance_fields,
                        }
                        if is_healthy_label:
                            hf_result = sanitize_healthy_assessment(hf_result, matched["crop"])
                        return _attach_history_metadata(
                            hf_result,
                            target=target,
                            user_id=user_id,
                            user_email=user_email,
                            input_mode="image",
                            image_id=saved_image_id,
                        )
        except Exception as error:
            print("External image classifier error:", type(error).__name__)

    if is_vision_provider_configured():
        return {
            "found": False,
            "status": "vision_provider_unavailable",
            "assessment_status": "provider_unavailable",
            "message": "Crop image analysis is temporarily unavailable right now. Please try again shortly.",
            "explanation": "The configured image-analysis service could not complete a screening due to a temporary outage, timeout, or free-tier quota limit.",
            "when_to_consult_expert": STANDARD_KVK_ESCALATION,
            "guidance": [
                "Wait a moment and retry uploading the leaf photo.",
                "Or use the 'Describe Symptoms' or 'Search Disease Directly' tabs below.",
                "Do not use a color-only guess to decide what to spray.",
            ],
            "detectedVia": "Image analysis temporarily unavailable",
        }

    return {
        "found": False,
        "status": "vision_model_unavailable",
        "assessment_status": "provider_unavailable",
        "message": "No image-capable disease model is currently configured to inspect this photo.",
        "explanation": "Enable local/allowlisted Ollama `llava:7b` or set GEMINI_API_KEY, OPENAI_API_KEY, or HF_TOKEN on the backend to enable crop photo vision.",
        "when_to_consult_expert": STANDARD_KVK_ESCALATION,
        "guidance": [
            "Configure a vision-capable AI provider on the backend and retry.",
            "Or use the 'Describe Symptoms' or 'Search Disease Directly' tabs below.",
            "Do not use a color-only guess to decide what to spray.",
        ],
        "detectedVia": "No vision model configured",
    }


def _parse_symptom_payload(raw_text: str) -> Optional[Dict[str, Any]]:
    """Extract and validate structured symptom diagnosis JSON returned by an AI model."""
    parsed = extract_json_object(raw_text)
    if not isinstance(parsed, dict):
        return None
    disease = parsed.get("disease")
    if not isinstance(disease, str) or not disease.strip():
        return None
    if "confidence" not in parsed or parsed["confidence"] is None or isinstance(parsed["confidence"], bool):
        return None
    try:
        confidence = float(parsed["confidence"])
    except (TypeError, ValueError):
        return None
    if confidence < 0 or confidence > 100:
        return None
    normalized_confidence = confidence * 100 if confidence <= 1 else confidence
    matching_signs = parsed.get("matching_signs", [])
    if matching_signs is None:
        matching_signs = []
    if not isinstance(matching_signs, list):
        return None
    explanation = parsed.get("explanation", "")
    if explanation is None:
        explanation = ""
    if not isinstance(explanation, str):
        return None
    return {
        "disease": disease.strip(),
        "crop": str(parsed.get("crop") or "").strip(),
        "issue_category": str(parsed.get("issue_category") or "").strip(),
        "confidence": normalized_confidence,
        "matching_signs": matching_signs,
        "explanation": explanation,
    }


def _build_symptom_result(
    parsed: Dict[str, Any],
    res: Dict[str, Any],
    crop_hint: str,
    user_id: Optional[str],
    user_email: Optional[str],
    target: Dict[str, Any],
) -> Dict[str, Any]:
    confidence = float(parsed["confidence"])
    effective_crop = target.get("crop_name") or crop_hint or parsed.get("crop", "")
    raw_issue_cat = normalize_problem_category(parsed.get("issue_category"), parsed["disease"])
    matched = _match_disease_label(parsed["disease"], effective_crop)
    non_infectious_cats = {"pest_infestation", "nutrient_deficiency", "environmental_stress", "physical_injury"}

    if not matched and raw_issue_cat in non_infectious_cats and confidence >= 65 and parsed["disease"].lower() != "uncertain":
        guidance_fields = build_structured_guidance_fields(None)
        non_inf = build_non_infectious_guidance(
            crop_name=effective_crop,
            issue_category=raw_issue_cat,
            label=parsed["disease"],
            explanation=parsed.get("explanation", ""),
        )
        alt_causes = build_alternative_causes([], issue_category=raw_issue_cat)
        non_inf_res = {
            "found": True,
            "status": "identified",
            "assessment_status": "possible_identification",
            "disease": parsed["disease"],
            "crop": effective_crop or "Crop",
            "confidence": round(min(confidence, 95.0), 1),
            "severity": "Needs field confirmation",
            "symptoms": parsed.get("matching_signs", []),
            "observations": parsed.get("matching_signs", []),
            "treatment": non_inf["treatment"],
            "videos": _generate_videos(effective_crop or "Crop", parsed["disease"]),
            "detectedVia": f"{res['source'].title()} symptom reasoning · {res['model']}",
            "alternatives": alt_causes,
            "alternative_causes": alt_causes,
            **guidance_fields,
            **non_inf,
        }
        return _attach_history_metadata(
            non_inf_res,
            target=target,
            user_id=user_id,
            user_email=user_email,
            input_mode="symptoms",
        )

    if matched and confidence >= 65:
        healthy = "healthy" in matched["disease"].lower()
        resolved_issue_cat = normalize_problem_category(parsed.get("issue_category"), matched["disease"], matched.get("type", ""))
        guidance_fields = build_structured_guidance_fields(matched)
        alt_causes = build_alternative_causes([], issue_category="no_disease_detected_in_view" if healthy else resolved_issue_cat)
        result = {
            "found": True,
            "status": "identified",
            "assessment_status": "no_disease_detected_in_view" if healthy else "possible_identification",
            "disease": matched["disease"],
            "crop": matched["crop"],
            "confidence": round(min(confidence, 95.0), 1),
            "severity": "Monitor Regularly" if healthy else "Needs field confirmation",
            "issue_category": "no_disease_detected_in_view" if healthy else resolved_issue_cat,
            "problem_category_label": PROBLEM_CATEGORY_LABELS.get("no_disease_detected_in_view" if healthy else resolved_issue_cat, "Crop Issue"),
            "symptoms": matched.get("symptoms", []),
            "observations": parsed.get("matching_signs", []),
            "explanation": parsed.get("explanation", ""),
            "treatment": _safe_photo_treatment(matched),
            "videos": matched.get("videos", []),
            "detectedVia": f"{res['source'].title()} symptom reasoning · {res['model']}",
            "alternatives": alt_causes,
            "alternative_causes": alt_causes,
            **guidance_fields,
        }
        if healthy:
            result = sanitize_healthy_assessment(result, matched["crop"])
        return _attach_history_metadata(
            result,
            target=target,
            user_id=user_id,
            user_email=user_email,
            input_mode="symptoms",
        )

    guidance_fields = build_structured_guidance_fields(None)
    alt_causes = build_alternative_causes([], issue_category=raw_issue_cat or "uncertain")
    uncertain = {
        "found": False,
        "status": "uncertain",
        "assessment_status": "uncertain",
        "crop": effective_crop,
        "issue_category": raw_issue_cat or "uncertain",
        "problem_category_label": PROBLEM_CATEGORY_LABELS.get(raw_issue_cat or "uncertain", "Uncertain / Needs Confirmation"),
        "confidence": round(confidence, 1),
        "message": "These symptoms are not enough to identify one disease reliably.",
        "explanation": parsed.get("explanation") or "More field details or a clear photo are needed.",
        "observations": parsed.get("matching_signs", []),
        "alternatives": alt_causes,
        "alternative_causes": alt_causes,
        **guidance_fields,
        "guidance": [
            "Tell us the crop and whether symptoms are on old or new leaves.",
            "Describe the colour and shape of marks and how quickly they spread.",
            "Rule out pest damage, nutrient deficiency, or irrigation stress.",
            "Ask a local KVK/agriculture officer to confirm before spraying.",
        ],
        "detectedVia": f"{res['source'].title()} symptom reasoning · {res['model']}",
    }
    return _attach_history_metadata(
        uncertain,
        target=target,
        user_id=user_id,
        user_email=user_email,
        input_mode="symptoms",
    )


@router.post("/diagnose-text")
async def diagnose_by_symptoms(
    payload: SymptomQuery,
    authorization: Optional[str] = Header(None),
    x_app_mode: Optional[str] = Header(None, alias="X-App-Mode"),
):
    """Compare farmer-described symptoms with crop-specific disease records using configured AI or symptom catalog matching."""
    description = payload.description.strip()
    if len(description) < 8 or not re.search(r"[a-zA-Z\u0900-\u097F]{2,}", description):
        return {
            "found": False, "status": "unidentified", "message": "Please add a little more detail about what you see.",
            "guidance": ["Mention the crop, affected plant part, spot/powder/colour, and when it started.", "A clear photo can improve identification."],
        }
    user_id, user_email, farmer = resolve_authenticated_farmer_optional(authorization)
    effective_mode = _resolve_disease_mode(farmer, request_mode=payload.mode, header_mode=x_app_mode)
    if effective_mode == "daily_use":
        if (payload.allocation_id and payload.allocation_id.strip()) or (payload.plot_id and payload.plot_id.strip()):
            raise HTTPException(
                status_code=403,
                detail="Crop allocations and private farm plots cannot be accessed in Daily Use mode.",
            )
        user_id = None
        user_email = None
        farmer = None

    target = resolve_farmer_health_target(
        farmer,
        allocation_id=payload.allocation_id,
        plot_id=payload.plot_id,
        crop_hint=payload.crop or "",
    )
    if payload.variety and not target.get("variety"):
        target["variety"] = payload.variety.strip()
    if payload.growth_stage and not target.get("growth_stage"):
        target["growth_stage"] = payload.growth_stage.strip()
    effective_crop = target.get("crop_name") or (payload.crop or "")

    candidates = _disease_candidates(effective_crop, description, limit=36)
    language = payload.language if payload.language in {"English", "Marathi", "Hindi"} else "English"
    symptom_tags_str = ", ".join(payload.symptom_categories) if payload.symptom_categories else "not specified"
    prompt = (
        "Compare the farmer's description with the candidate crop disease records. Do NOT assume every symptom is an infectious disease; "
        "classify issue_category explicitly as one of: fungal_disease, bacterial_disease, viral_disease, pest_infestation, nutrient_deficiency, environmental_stress, or uncertain. "
        "Return a JSON object only: crop, issue_category, disease (copy a candidate name or descriptive pest/nutrient/stress issue name, or 'uncertain'), confidence (0 to 1, conservative), "
        "matching_signs (array), explanation (short). If evidence is weak, choose uncertain and confidence below 0.55. "
        "Do not recommend a pesticide or dose. Keep disease and crop names clean and safe. "
        f"Write matching_signs and explanation in {language}. Farmer crop: {effective_crop or 'not specified'}. "
        f"Variety: {target.get('variety') or 'not specified'}. Crop stage: {target.get('growth_stage') or 'not specified'}. "
        f"Soil/Water: {target.get('soil_type') or 'unknown'} / {target.get('irrigation_method') or target.get('water_availability') or 'unknown'}. "
        f"Weather note: {payload.weather_condition or 'not provided'}. Reported focus areas: {symptom_tags_str}. "
        f"Farmer description: {description}\nCandidate records: {json.dumps(candidates, ensure_ascii=False)}"
    )
    target_model = resolve_disease_text_model(payload.model)
    last_error: Optional[AIProviderError] = None
    saw_invalid_output = False
    first_source = ""
    first_model = ""

    try:
        res = await generate_ai_completion(
            system_prompt="You are a plant pathology assistant. Return valid JSON only with no markdown fence.",
            user_prompt=prompt,
            history=[],
            requested_model=target_model,
            temperature=0.1,
            max_tokens=400,
        )
        first_source = str(res.get("source") or "")
        first_model = str(res.get("model") or "")
        parsed = _parse_symptom_payload(res.get("content", ""))
        if parsed is not None:
            return _build_symptom_result(parsed, res, effective_crop, user_id, user_email, target)
        saw_invalid_output = True
        print("Cloud symptom diagnosis parse fallback:", first_source or "unknown", first_model or "unknown")
    except AIProviderError as error:
        last_error = error
        print("Cloud symptom diagnosis unavailable/error:", error.code)

    # In automatic cloud mode (no explicit model override and not pinned to remote Ollama),
    # retry configured Gemini models if Cloudflare/primary failed or returned invalid structured JSON.
    if target_model is None and (last_error is None or last_error.code != "NO_AI_PROVIDER") and is_gemini_configured():
        for gem_model in get_gemini_candidate_models():
            if first_source == "gemini" and first_model == gem_model:
                continue
            try:
                gem_res = await generate_ai_completion(
                    system_prompt="You are a plant pathology assistant. Return valid JSON only with no markdown fence.",
                    user_prompt=prompt,
                    history=[],
                    requested_model=f"gemini:{gem_model}",
                    temperature=0.1,
                    max_tokens=400,
                )
                parsed_gem = _parse_symptom_payload(gem_res.get("content", ""))
                if parsed_gem is not None:
                    return _build_symptom_result(parsed_gem, gem_res, effective_crop, user_id, user_email, target)
                saw_invalid_output = True
                print("Gemini symptom diagnosis returned invalid JSON:", gem_model)
            except AIProviderError as error:
                last_error = error
                print("Gemini symptom diagnosis fallback error:", gem_model, error.code)
                if error.code == "AUTH_ERROR":
                    break

    if last_error is not None and last_error.code != "NO_AI_PROVIDER":
        status_val = "model_unavailable" if last_error.code == "MODEL_UNAVAILABLE" else "provider_unavailable"
        return {
            "found": False,
            "status": status_val,
            "message": last_error.message,
            "explanation": "Use the 'Search Disease Directly' tab to browse the 190+ verified disease catalog, or try again shortly.",
            "when_to_consult_expert": STANDARD_KVK_ESCALATION,
            "guidance": [
                "Retry in a moment if a serverless AI worker is waking up.",
                "Browse verified diseases in the 'Search Disease Directly' tab.",
                "Confirm with your local KVK/agriculture officer before spraying.",
            ],
        }

    if saw_invalid_output:
        return {
            "found": False,
            "status": "provider_unavailable",
            "message": "AI symptom reasoning returned an unexpected response right now. Please try again shortly.",
            "explanation": "Use the 'Search Disease Directly' tab to browse the 190+ verified disease catalog, or try again shortly.",
            "when_to_consult_expert": STANDARD_KVK_ESCALATION,
            "guidance": [
                "Wait a moment and retry describing the symptoms.",
                "Browse verified diseases in the 'Search Disease Directly' tab.",
                "Confirm with your local KVK/agriculture officer before spraying.",
            ],
        }

    return {
        "found": False, "status": "model_unavailable", "message": "AI symptom reasoning is not configured right now.",
        "explanation": "Use the 'Search Disease Directly' tab to browse the 190+ verified disease catalog, or consult your local KVK/agriculture officer.",
        "when_to_consult_expert": STANDARD_KVK_ESCALATION,
        "guidance": ["Configure GEMINI_API_KEY, OPENAI_API_KEY, or HF_TOKEN on the backend for AI symptom comparison.", "Do not apply a pesticide based only on a symptom guess."],
    }


@router.get("/search")
async def search_disease_directly(query: str = Query(..., min_length=2)):
    """
    Search for a disease directly by name (e.g. 'Early Blight', 'Bollworm', 'Blast', 'Rust', 'Powdery Mildew').
    Returns verified catalog guidance with provenance and without fabricated AI confidence values.
    """
    q = query.lower().strip()
    words = re.findall(r"[a-z0-9]+", q)

    matches = []
    for item in DISEASE_DB.values():
        d_lower = item["disease"].lower()
        c_lower = item["crop"].lower()

        if all(w in d_lower or w in c_lower for w in words):
            matches.append(item)

    if not matches:
        return {
            "found": False,
            "status": "not_found",
            "query": query,
            "message": f"No disease found matching '{query}'.",
            "suggestions": [
                "Check for spelling variations (e.g., Blight, Rust, Smut, Wilt, Mildew, Borer).",
                "Try searching by the crop name (e.g., 'Tomato', 'Cotton', 'Wheat', 'Rice').",
                "Or describe the symptoms in the 'Describe Symptoms' tab.",
            ],
        }

    top = matches[0]
    guidance_fields = build_structured_guidance_fields(top)
    alt_causes = build_alternative_causes([], issue_category=top.get("type", "disease"))
    return {
        "found": True,
        "status": "identified",
        "assessment_status": "catalog_reference",
        "is_confirmed_diagnosis": False,
        "disease": top["disease"],
        "crop": top["crop"],
        "confidence": None,
        "confidence_note": "Direct catalog reference lookup (no AI confidence score assigned)",
        "severity": "Verify field severity with local KVK",
        "symptoms": top["symptoms"],
        "treatment": _safe_photo_treatment(top),
        "videos": top["videos"],
        "otherMatches": [f"{m['crop']} - {m['disease']}" for m in matches[1:5]],
        "alternatives": alt_causes,
        "alternative_causes": alt_causes,
        **guidance_fields,
        "detectedVia": "Direct Agricultural Catalog Lookup",
    }


@router.get("/history")
def get_disease_history(
    allocation_id: Optional[str] = Query(default=None),
    plot_id: Optional[str] = Query(default=None),
    crop: Optional[str] = Query(default=None),
    limit: int = Query(default=30, ge=1, le=80),
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(None, alias="X-App-Mode"),
):
    """Return authenticated farmer's crop health diagnosis history (isolated per account)."""
    _, user_email, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_disease_access(farmer, request_mode=mode, header_mode=x_app_mode)
    records = list_farmer_diagnosis_history(
        user_id=str(farmer.get("id") or "") or None,
        user_email=user_email,
        allocation_id=allocation_id,
        plot_id=plot_id,
        crop=crop,
        limit=limit,
    )
    return {"records": records, "count": len(records)}


@router.get("/history/{record_id}")
def get_single_disease_record(
    record_id: str,
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(None, alias="X-App-Mode"),
):
    """Return a single diagnosis record owned by the authenticated farmer."""
    _, user_email, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_disease_access(farmer, request_mode=mode, header_mode=x_app_mode)
    return get_farmer_diagnosis_record(
        user_id=str(farmer.get("id") or "") or None,
        user_email=user_email,
        record_id=record_id,
    )


@router.patch("/history/{record_id}/notes")
def update_disease_follow_up_notes(
    record_id: str,
    payload: FollowUpNotesUpdateRequest,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(None, alias="X-App-Mode"),
):
    """Save or update farmer follow-up notes & status on an owned crop health diagnosis record."""
    _, user_email, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_disease_access(farmer, request_mode=payload.mode, header_mode=x_app_mode)
    updated = update_farmer_diagnosis_notes(
        user_id=str(farmer.get("id") or "") or None,
        user_email=user_email,
        record_id=record_id,
        follow_up_notes=payload.follow_up_notes,
        follow_up_status=payload.follow_up_status,
    )
    return {"record": updated}


@router.post("/history/{record_id}/followup-task", status_code=201)
def create_seasonal_followup_task_from_disease(
    record_id: str,
    payload: FollowUpTaskCreateRequest,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(None, alias="X-App-Mode"),
):
    """Create a Session 6 seasonal scouting/monitoring task linked to a farmer's crop allocation from a disease diagnosis."""
    from services.seasonal_planner_service import parse_strict_iso_date

    farmers, user_email, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_disease_access(farmer, request_mode=payload.mode, header_mode=x_app_mode)
    if not is_database_configured():
        farmer = farmer_router._enrich_json_profile(farmer)

    uid = str(farmer.get("id") or "") or None
    record = get_farmer_diagnosis_record(user_id=uid, user_email=user_email, record_id=record_id)
    alloc_id = str(record.get("allocation_id") or "").strip()
    if not alloc_id:
        raise HTTPException(
            status_code=422,
            detail="This screening record is not linked to a crop allocation. Link an allocation first before creating a seasonal task.",
        )

    due_iso = (
        parse_strict_iso_date(payload.due_date, field_name="due_date").isoformat()
        if payload.due_date
        else (datetime.now(timezone.utc).date() + timedelta(days=2)).isoformat()
    )
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    raw_seasonal = farmer.get("seasonalPlan")
    state = dict(raw_seasonal) if isinstance(raw_seasonal, dict) else {}
    tasks = list(state.get("tasks") or []) if isinstance(state.get("tasks"), list) else []

    existing_task = next(
        (t for t in tasks if isinstance(t, dict) and t.get("disease_record_id") == record_id),
        None,
    )
    if existing_task:
        return {"task": existing_task, "record": record, "duplicate": True}

    alloc = next((a for a in (farmer.get("allocations") or []) if isinstance(a, dict) and str(a.get("id") or "") == alloc_id), {})
    new_task = {
        "id": f"task_{uuid.uuid4().hex[:10]}",
        "task_key": None,
        "disease_record_id": record_id,
        "allocation_id": alloc_id,
        "crop_name": record.get("crop") or alloc.get("cropName") or "",
        "variety": record.get("variety") or alloc.get("variety") or "",
        "plot_id": record.get("plot_id") or alloc.get("plotId"),
        "plot_name": record.get("plot_name") or alloc.get("plotName") or "",
        "allocated_acres": alloc.get("allocatedAcres"),
        "title": f"Follow-up field monitoring: {record.get('disease') or 'Crop screening'}",
        "task_type": "pest_disease_monitoring",
        "description": (
            (payload.notes or "").strip()
            or f"Re-inspect affected {record.get('crop') or 'crop'} plants (issue: {record.get('disease') or 'uncertain'}) and consult KVK if spread increases."
        ),
        "recommended_date": due_iso,
        "recommended_end_date": due_iso,
        "growth_stage": record.get("growth_stage") or alloc.get("currentGrowthStage") or "Crop Health Follow-up",
        "priority": "high",
        "status": "pending",
        "source": "disease_health_followup",
        "provenance": "farmer_entered",
        "weather_note": "",
        "weather_note_type": None,
        "completion_notes": "",
        "completed_at": None,
        "postponed_from": None,
        "skip_reason": "",
        "observations": [],
        "updated_at": now_iso,
    }
    next_seasonal = {
        **state,
        "planners": dict(state.get("planners") or {}) if isinstance(state.get("planners"), dict) else {},
        "tasks": [new_task, *tasks],
        "scheduleHistory": list(state.get("scheduleHistory") or []) if isinstance(state.get("scheduleHistory"), list) else [],
    }

    if is_database_configured():
        db_update_farmer_profile(user_email, {"seasonalPlan": next_seasonal})
    else:
        with farmer_router._JSON_FARMERS_LOCK:
            json_farmers = farmer_router.load_farmers()
            jfarmer = json_farmers.get(user_email)
            if jfarmer:
                jfarmer["seasonalPlan"] = next_seasonal
                json_farmers[user_email] = jfarmer
                if jfarmer.get("mobile"):
                    json_farmers[jfarmer["mobile"]] = jfarmer
                farmer_router.save_farmers(json_farmers)

    updated_rec = update_farmer_diagnosis_notes(
        user_id=uid,
        user_email=user_email,
        record_id=record_id,
        follow_up_status="monitoring",
        seasonal_task_id=new_task["id"],
    )
    return {"task": new_task, "record": updated_rec, "duplicate": False}


@router.get("/images/{image_id}")
def get_private_disease_image(
    image_id: str,
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(None, alias="X-App-Mode"),
):
    """Serve a farmer's own uploaded crop disease photo privately after authentication & ownership check."""
    _, user_email, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_disease_access(farmer, request_mode=mode, header_mode=x_app_mode)
    raw = verify_private_image_ownership(
        user_id=str(farmer.get("id") or "") or None,
        user_email=user_email,
        image_id=image_id,
    )
    return Response(
        content=raw,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/list")
async def list_common_diseases():
    """Returns top common diseases grouped by crop for quick suggestions."""
    grouped: Dict[str, List[str]] = {}
    for item in DISEASE_DB.values():
        crop = item["crop"]
        grouped.setdefault(crop, []).append(item["clean_disease"])

    sample_crops = [
        {"crop": c, "diseases": list(dict.fromkeys(diseases))[:4]}
        for c, diseases in list(grouped.items())[:12]
    ]
    return {"total_diseases": len(DISEASE_DB), "crops": sample_crops}
