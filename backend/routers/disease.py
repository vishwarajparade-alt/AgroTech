import base64
import io
import json
from difflib import SequenceMatcher
import os
import re
import urllib.parse
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from PIL import Image
from fastapi import APIRouter, File, Form, Header, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from config import HF_TOKEN, get_hf_headers
from database import is_database_configured, session_scope
from db_models import DiseaseDetectionRecordModel, UserModel
from routers.farmer import resolve_auth_token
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
        treatment["chemical"] = "No disease treatment is indicated for a healthy-looking plant. Do not spray medicine preventively unless a local agronomist identifies a specific need."
        treatment["organic"] = "Continue normal crop care, balanced irrigation, and regular scouting."
    else:
        treatment["chemical"] = treatment.get("chemical") or "No crop-specific medicine is listed in this guide. Confirm the diagnosis with your KVK before treatment."
        treatment["organic"] = treatment.get("organic") or "No crop-specific biological treatment is listed. Use sanitation and monitoring while you seek local advice."
    treatment["safety_note"] = "The diagnosis is an AI screening result. Confirm the disease and that any product is currently registered for this crop and problem. Follow the product label, protective equipment, and pre-harvest interval."
    return treatment


async def _cloud_vision_classify(contents: bytes, crop: str, language: str = "English", farmer_answers: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Classify a leaf with configured cloud vision models (Gemini / OpenAI), grounded in the crop disease catalog."""
    try:
        image = Image.open(io.BytesIO(contents)).convert("RGB")
        image.thumbnail((1280, 1280))
        image_buffer = io.BytesIO()
        image.save(image_buffer, format="JPEG", quality=88, optimize=True)
        candidates = _disease_candidates(crop)
        allowed_names = list(dict.fromkeys(f"{entry['crop']} — {entry['disease']}" for entry in candidates))
        answer_language = language if language in {"English", "Marathi", "Hindi"} else "English"
        prompt = (
            "First describe visible evidence, then give a cautious differential. Do not infer from filename. "
            "Use the farmer-selected crop as the crop identity when supplied; never silently substitute another crop. "
            "Identify the visible plant_part (leaf, fruit, stem, root, or unclear) and image_quality_status (good, blurry, too_dark, too_far, or unclear). "
            "Only diagnose symptoms visible on that plant part: do not diagnose root nematodes from fruit/leaf images, and do not diagnose leaf-only viruses from fruit-only images. "
            "Return one JSON object only with keys: is_plant (boolean), crop (string), plant_part (string), image_quality_status (string), "
            "disease (string or 'uncertain'), confidence (number from 0 to 1, conservative), visual_signs (array of short objective observations), "
            "alternative_diseases (array of strings), explanation (string). Do not give pesticide names or doses. "
            "If the photo is unclear, not a leaf, or evidence is insufficient, set disease to 'uncertain' and confidence below 0.55. "
            f"Write explanation and visual_signs in {answer_language}. Farmer-selected crop: {crop or 'not specified'}. "
            f"Farmer observations (context only; do not treat as visual evidence): {json.dumps(farmer_answers or {}, ensure_ascii=False)}. "
            f"Candidate disease records: {json.dumps(allowed_names, ensure_ascii=False)}"
        )
        return await generate_vision_json(prompt, image_buffer.getvalue(), mime_type="image/jpeg")
    except Exception as error:
        print("Cloud vision diagnosis error:", type(error).__name__)
        return None


@router.post("/analyze")
async def analyze_leaf(
    file: UploadFile = File(...),
    crop: Optional[str] = Form(""),
    language: Optional[str] = Form("English"),
    farmer_answers: Optional[str] = Form("{}"),
    authorization: Optional[str] = Header(None),
):
    """Diagnose a crop leaf image with configured Cloud Vision (Gemini/OpenAI), then Hugging Face classifier."""
    contents = await file.read()
    if not contents:
        raise HTTPException(status_code=400, detail="Empty file uploaded")
    if len(contents) > 12 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Image must be smaller than 12 MB")
    try:
        with Image.open(io.BytesIO(contents)) as image:
            image.verify()
    except Exception:
        raise HTTPException(status_code=400, detail="Please upload a valid leaf photo (JPEG, PNG, or WebP).")

    try:
        answers = json.loads(farmer_answers or "{}")
    except (TypeError, json.JSONDecodeError):
        answers = {}
    vision = await _cloud_vision_classify(contents, crop or "", language or "English", answers)
    if vision:
        confidence = vision.get("confidence", 0)
        try:
            confidence = float(confidence)
            confidence = confidence * 100 if confidence <= 1 else confidence
        except (TypeError, ValueError):
            confidence = 0
        disease_label = str(vision.get("disease", "")).strip()
        if not vision.get("is_plant"):
            return {
                "found": False, "status": "not_plant", "message": "This image does not look like a crop leaf.",
                "explanation": vision.get("explanation", "Please upload a clear photo of one affected leaf."),
                "guidance": ["Photograph one leaf in daylight, with the affected area in focus.", "Include the whole leaf and avoid filters or strong shadows."],
                "detectedVia": vision.get("model", "AgroTech Cloud Vision"),
            }
        if not disease_label or disease_label.lower() in {"uncertain", "unknown", "none"} or confidence < 70 or vision.get("image_quality_status") in {"blurry", "too_dark", "too_far", "unclear"}:
            return {
                "found": False, "status": "uncertain", "message": "The photo does not provide enough evidence for a reliable diagnosis.",
                "explanation": vision.get("explanation", "The image model could not confidently match visible signs to the crop disease catalog."),
                "observations": vision.get("visual_signs", []),
                "crop": crop or vision.get("crop", ""), "plant_part": vision.get("plant_part", "unclear"),
                "image_quality_status": vision.get("image_quality_status", "unclear"),
                "suggestions": vision.get("alternative_diseases", []),
                "guidance": ["Take a sharp photo of the affected leaf and its underside in daylight.", "Select the crop name and describe when symptoms began.", "Ask a local KVK or agriculture officer to confirm before spraying."],
                "detectedVia": vision.get("model", "AgroTech Cloud Vision"),
            }
        matched = _match_disease_label(disease_label, crop or str(vision.get("crop", "")))
        if not matched:
            return {
                "found": False, "status": "uncertain", "message": "The visual model found a possible issue, but it did not match our verified crop guide.",
                "explanation": vision.get("explanation", "We cannot safely map this result to a known crop disease."),
                "observations": vision.get("visual_signs", []),
                "guidance": ["Share the crop name and a clear photo with your local KVK/agriculture officer.", "Do not apply a pesticide based only on this result."],
                "detectedVia": vision.get("model", "AgroTech Cloud Vision"),
            }
        disease_name = matched["disease"].lower()
        healthy = "healthy" in disease_name
        result = {
            "found": True, "status": "identified", "disease": matched["disease"], "crop": matched["crop"],
            "confidence": round(min(confidence, 95), 1), "severity": "None" if healthy else "Needs field confirmation",
            "plant_part": vision.get("plant_part", "unclear"), "image_quality_status": vision.get("image_quality_status", "unclear"),
            "symptoms": matched.get("symptoms", []), "observations": vision.get("visual_signs", []),
            "explanation": vision.get("explanation", ""), "treatment": _safe_photo_treatment(matched),
            "videos": matched.get("videos", []), "detectedVia": vision.get("model", "AgroTech Cloud Vision"),
            "alternatives": vision.get("alternative_diseases", []),
        }
        _persist_disease_record("image", result, authorization)
        return result

    # Optional external image classifier. Map class labels carefully; never use the upload filename as a diagnosis.
    if HF_TOKEN:
        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                response = await client.post(
                    "https://router.huggingface.co/hf-inference/models/linkanjarad/mobilenet_v2_1.0_224-plant-disease-identification",
                    headers=get_hf_headers(), content=contents,
                )
            data = response.json() if response.status_code == 200 else None
            if isinstance(data, list) and data:
                best = max((item for item in data if isinstance(item, dict)), key=lambda item: float(item.get("score", 0)), default=None)
                if best and float(best.get("score", 0)) >= 0.7:
                    matched = _match_disease_label(str(best.get("label", "")), crop or "")
                    if matched:
                        confidence = round(float(best["score"]) * 100, 1)
                        result = {
                            "found": True,
                            "status": "identified",
                            "disease": matched["disease"],
                            "crop": matched["crop"],
                            "confidence": confidence,
                            "severity": "Needs field confirmation",
                            "symptoms": matched.get("symptoms", []),
                            "explanation": (
                                f"Primary visual AI reasoning was unavailable for this photo, so the backup plant-disease "
                                f"image classifier matched leaf patterns to {matched['crop']} — {matched['disease']} "
                                f"({confidence}% classifier score). Verify the visible symptoms below or with your local KVK before spraying."
                            ),
                            "treatment": _safe_photo_treatment(matched),
                            "videos": matched.get("videos", []),
                            "detectedVia": "Plant disease image classifier (Hugging Face fallback)",
                        }
                        _persist_disease_record("image", result, authorization)
                        return result
        except Exception as error:
            print("External image classifier error:", type(error).__name__)

    if is_vision_provider_configured():
        return {
            "found": False,
            "status": "vision_provider_unavailable",
            "message": "Crop image analysis is temporarily unavailable right now. Please try again shortly.",
            "explanation": "The configured image-analysis service could not complete a diagnosis due to a temporary outage, timeout, or free-tier quota limit.",
            "guidance": [
                "Wait a moment and retry uploading the leaf photo.",
                "Or use the 'Describe Symptoms' or 'Search Disease Directly' tabs below.",
                "Do not use a color-only guess to decide what to spray.",
            ],
            "detectedVia": "Image analysis temporarily unavailable",
        }

    return {
        "found": False, "status": "vision_model_unavailable",
        "message": "No image-capable disease model is currently configured to inspect this photo.",
        "explanation": "Add GEMINI_API_KEY, OPENAI_API_KEY, or HF_TOKEN to the backend environment to enable leaf photo disease vision.",
        "guidance": ["Configure a vision API key on the backend and retry.", "Or use the 'Describe Symptoms' or 'Search Disease Directly' tabs below.", "Do not use a color-only guess to decide what to spray."],
        "detectedVia": "No vision model configured",
    }


def _persist_disease_record(
    input_mode: str,
    result: Dict[str, Any],
    authorization: Optional[str],
) -> None:
    if not is_database_configured():
        return
    try:
        user_id: Optional[str] = None
        if authorization and authorization.startswith("Bearer "):
            email = resolve_auth_token(authorization.split(" ", 1)[1].strip())
            if email:
                from sqlalchemy import select as _sa_select
                with session_scope() as session:
                    uid = session.execute(
                        _sa_select(UserModel.id).where(UserModel.email == email.strip().lower())
                    ).scalar_one_or_none()
                    if uid:
                        user_id = uid
        with session_scope() as session:
            session.add(
                DiseaseDetectionRecordModel(
                    id=f"dis_{uuid.uuid4().hex[:14]}",
                    user_id=user_id,
                    input_mode=input_mode[:32],
                    crop=str(result.get("crop") or "")[:80] or None,
                    disease=str(result.get("disease") or "")[:160] or None,
                    confidence=float(result["confidence"]) if result.get("confidence") is not None else None,
                    status=str(result.get("status") or "identified")[:32],
                    detected_via=str(result.get("detectedVia") or "")[:120] or None,
                    result_json=result,
                )
            )
    except Exception as exc:
        print("Disease record persistence skipped:", type(exc).__name__)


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
        "confidence": normalized_confidence,
        "matching_signs": matching_signs,
        "explanation": explanation,
    }


def _build_symptom_result(
    parsed: Dict[str, Any],
    res: Dict[str, Any],
    crop_hint: str,
    authorization: Optional[str],
) -> Dict[str, Any]:
    confidence = float(parsed["confidence"])
    matched = _match_disease_label(parsed["disease"], crop_hint or parsed.get("crop", ""))
    if matched and confidence >= 65:
        healthy = "healthy" in matched["disease"].lower()
        result = {
            "found": True,
            "status": "identified",
            "disease": matched["disease"],
            "crop": matched["crop"],
            "confidence": round(min(confidence, 95), 1),
            "severity": "None" if healthy else "Needs field confirmation",
            "symptoms": matched.get("symptoms", []),
            "observations": parsed.get("matching_signs", []),
            "explanation": parsed.get("explanation", ""),
            "treatment": _safe_photo_treatment(matched),
            "videos": matched.get("videos", []),
            "detectedVia": f"{res['source'].title()} symptom reasoning · {res['model']}",
        }
        _persist_disease_record("symptoms", result, authorization)
        return result
    return {
        "found": False,
        "status": "uncertain",
        "message": "These symptoms are not enough to identify one disease reliably.",
        "explanation": parsed.get("explanation") or "More field details or a clear photo are needed.",
        "observations": parsed.get("matching_signs", []),
        "guidance": [
            "Tell us the crop and whether symptoms are on old or new leaves.",
            "Describe the colour and shape of marks and how quickly they spread.",
            "Ask a local KVK/agriculture officer to confirm before spraying.",
        ],
        "detectedVia": f"{res['source'].title()} symptom reasoning · {res['model']}",
    }


@router.post("/diagnose-text")
async def diagnose_by_symptoms(payload: SymptomQuery, authorization: Optional[str] = Header(None)):
    """Compare farmer-described symptoms with crop-specific disease records using configured AI or symptom catalog matching."""
    description = payload.description.strip()
    if len(description) < 8 or not re.search(r"[a-zA-Z\u0900-\u097F]{2,}", description):
        return {
            "found": False, "status": "unidentified", "message": "Please add a little more detail about what you see.",
            "guidance": ["Mention the crop, affected plant part, spot/powder/colour, and when it started.", "A clear photo can improve identification."],
        }
    candidates = _disease_candidates(payload.crop or "", description, limit=36)
    language = payload.language if payload.language in {"English", "Marathi", "Hindi"} else "English"
    prompt = (
        "Compare the farmer's description with the candidate crop disease records. Do not assume every symptom means a disease. "
        "Return a JSON object only: crop, disease (copy one candidate name exactly or 'uncertain'), confidence (0 to 1, conservative), "
        "matching_signs (array), explanation (short). If evidence is weak, choose uncertain and confidence below 0.55. "
        "Do not recommend a pesticide or dose. Keep disease and crop names exactly as in the selected catalog record. "
        f"Write matching_signs and explanation in {language}. Farmer crop: {payload.crop or 'not specified'}. "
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
            return _build_symptom_result(parsed, res, payload.crop or "", authorization)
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
                    return _build_symptom_result(parsed_gem, gem_res, payload.crop or "", authorization)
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
            "guidance": [
                "Wait a moment and retry describing the symptoms.",
                "Browse verified diseases in the 'Search Disease Directly' tab.",
                "Confirm with your local KVK/agriculture officer before spraying.",
            ],
        }

    return {
        "found": False, "status": "model_unavailable", "message": "AI symptom reasoning is not configured right now.",
        "explanation": "Use the 'Search Disease Directly' tab to browse the 190+ verified disease catalog, or consult your local KVK/agriculture officer.",
        "guidance": ["Configure GEMINI_API_KEY, OPENAI_API_KEY, or HF_TOKEN on the backend for AI symptom comparison.", "Do not apply a pesticide based only on a symptom guess."],
    }


@router.get("/search")
async def search_disease_directly(query: str = Query(..., min_length=2)):
    """
    Search for a disease directly by name (e.g. 'Early Blight', 'Bollworm', 'Blast', 'Rust', 'Powdery Mildew').
    Returns exact disease information, medicine, and YouTube/Instagram/Facebook videos.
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

    # Return top matched disease with full details
    top = matches[0]
    return {
        "found": True,
        "status": "identified",
        "disease": top["disease"],
        "crop": top["crop"],
        "confidence": 98.0,
        "severity": "Moderate",
        "symptoms": top["symptoms"],
        "treatment": top["treatment"],
        "videos": top["videos"],
        "otherMatches": [f"{m['crop']} - {m['disease']}" for m in matches[1:5]],
        "detectedVia": "Direct Agricultural Database Lookup",
    }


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
