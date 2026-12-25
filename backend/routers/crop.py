import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/crop", tags=["crop"])


class CropRecommendationRequest(BaseModel):
    location: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    state_country: Optional[str] = None
    district: Optional[str] = None
    total_budget: Optional[float] = Field(default=None, gt=0)
    crop_interest: Optional[str] = None
    season: Optional[str] = None
    soil_type: Optional[str] = None
    soil_ph: Optional[float] = None
    nitrogen: Optional[str] = None
    phosphorus: Optional[str] = None
    potassium: Optional[str] = None
    water_availability: Optional[str] = None
    farm_area: Optional[str] = None
    temperature: Optional[float] = None
    humidity: Optional[float] = None
    rainfall: Optional[float] = None
    wind_speed: Optional[float] = None
    weather_condition: Optional[str] = None
    forecast_rainfall: Optional[float] = None
    forecast_temperature: Optional[Dict[str, Any]] = None
    forecast_period: Optional[str] = None


# Broad starter profiles for ranking. They are compatibility cues, not local
# sowing calendars or fertilizer prescriptions. Exact variety and field advice
# must come from the district KVK/state agriculture university. References:
# ICAR Maharashtra crop context: https://icar.gov.in/en/node/17272
# ICAR cotton/pigeon-pea soil guidance: https://icar.gov.in/sites/default/files/2022-07/cwr-21-05-2021.pdf
# TNAU crop pH guidance: https://agritech.tnau.ac.in/agriculture/pdf/3.pdf
# TNAU soybean and onion guidance: https://agritech.tnau.ac.in/horticulture/horti_vegetables_soybean.html
# https://agritech.tnau.ac.in/horticulture/horti_vegetables_small%20onion.html
# Rice soil and water: https://www.agritech.tnau.ac.in/expert_system/paddy/cultivationpractices1.html
# Groundnut soil/water: https://www.agritech.tnau.ac.in/org_farm/orgfarm_prac_agri_groundnut_soilwater.html
CROP_PROFILES = [
    {
        "crop_name": "Soybean",
        "seasons": ["kharif"],
        "water_need": "moderate",
        "water_requirement": "Moderate; rainfed in many areas, with reliable moisture and good drainage important.",
        "soil_tokens": ["black", "clay loam", "loam", "alluvial"],
        "soil_requirement": "Well-drained loam to clay loam; avoid standing water.",
        "ph_range": (6.0, 7.5),
        "climate": "Warm-season crop; local sowing should follow the district monsoon calendar.",
        "drainage_sensitive": True,
    },
    {
        "crop_name": "Pigeon pea (Tur/Arhar)",
        "seasons": ["kharif"],
        "water_need": "low",
        "water_requirement": "Low to moderate after establishment; protect establishment from moisture stress and provide drainage.",
        "soil_tokens": ["loam", "alluvial", "red"],
        "soil_requirement": "Fertile, well-drained loamy soil; avoid saline, alkaline, or waterlogged fields.",
        "ph_range": (6.5, 7.5),
        "climate": "Warm-season pulse; sowing and maturity duration depend on local variety.",
        "drainage_sensitive": True,
    },
    {
        "crop_name": "Cotton",
        "seasons": ["kharif"],
        "water_need": "moderate",
        "water_requirement": "Moderate to high over a long season; water need depends on rainfall, soil depth, and irrigation.",
        "soil_tokens": ["black", "deep", "loam", "clay"],
        "soil_requirement": "Deep, fertile, well-drained soil; avoid waterlogging and shallow fields.",
        "ph_range": (5.5, 8.5),
        "climate": "Warm-season, long-duration crop; check the current district planting window and pest advisories.",
        "drainage_sensitive": True,
    },
    {
        "crop_name": "Sorghum (Jowar)",
        "seasons": ["kharif", "rabi"],
        "water_need": "low",
        "water_requirement": "Low to moderate; adapted to drier conditions, but establishment and grain formation still need moisture.",
        "soil_tokens": ["black", "red", "loam", "clay"],
        "soil_requirement": "Well-drained soils; suitable soil and variety differ between Kharif and Rabi sorghum.",
        "ph_range": (6.0, 7.5),
        "climate": "Warm-season cereal; Rabi types need a locally suitable post-monsoon calendar.",
        "drainage_sensitive": False,
    },
    {
        "crop_name": "Pearl millet (Bajra)",
        "seasons": ["kharif"],
        "water_need": "low",
        "water_requirement": "Low; drought tolerant after establishment, but avoid prolonged waterlogging.",
        "soil_tokens": ["sandy", "red", "loam"],
        "soil_requirement": "Well-drained lighter soils; local varieties and sowing windows matter.",
        "ph_range": (5.0, 6.5),
        "climate": "Warm-season cereal commonly used in dryland systems; confirm local rainfall onset.",
        "drainage_sensitive": False,
    },
    {
        "crop_name": "Chickpea (Gram/Chana)",
        "seasons": ["rabi"],
        "water_need": "low",
        "water_requirement": "Low to moderate; excess irrigation and waterlogging can harm the crop.",
        "soil_tokens": ["black", "loam", "clay loam", "alluvial"],
        "soil_requirement": "Well-drained loam to black soil; avoid waterlogging.",
        "ph_range": None,
        "climate": "Cool-season pulse; timely Rabi sowing helps avoid heat at maturity.",
        "drainage_sensitive": True,
    },
    {
        "crop_name": "Wheat",
        "seasons": ["rabi"],
        "water_need": "high",
        "water_requirement": "Moderate to high; protect critical stages from moisture stress, with irrigation need depending on rainfall and soil.",
        "soil_tokens": ["loam", "clay loam", "alluvial", "black"],
        "soil_requirement": "Fertile, well-drained loam to clay loam.",
        "ph_range": (6.0, 7.5),
        "climate": "Cool-season cereal; sowing dates and heat risk vary by location.",
        "drainage_sensitive": False,
    },
    {
        "crop_name": "Maize",
        "seasons": ["kharif", "rabi", "zaid"],
        "water_need": "moderate",
        "water_requirement": "Moderate; steady moisture is important around tasselling and silking.",
        "soil_tokens": ["loam", "clay loam", "alluvial", "red"],
        "soil_requirement": "Fertile, well-drained soil; avoid waterlogging.",
        "ph_range": (6.0, 7.5),
        "climate": "Warm-season crop; season, variety, and reliable water determine fit.",
        "drainage_sensitive": True,
    },
    {
        "crop_name": "Onion",
        "seasons": ["kharif", "rabi", "zaid"],
        "water_need": "high",
        "water_requirement": "Regular, even moisture; avoid waterlogging. Irrigation and planting system vary by season.",
        "soil_tokens": ["sandy", "loam", "alluvial"],
        "soil_requirement": "Loose, fertile, well-drained soil.",
        "ph_range": (6.0, 7.0),
        "climate": "Season-specific crop; nursery, transplanting, and harvest windows are location dependent.",
        "drainage_sensitive": True,
    },
    {
        "crop_name": "Rice",
        "seasons": ["kharif"],
        "water_need": "high",
        "water_requirement": "High; rice needs reliable moisture through critical growth stages. Use a locally suitable rainfed or irrigated system and provide drainage.",
        "soil_tokens": ["clay", "loam", "alluvial", "black", "laterite"],
        "soil_requirement": "Clay or clay loam with good water retention is preferred; manage drainage and avoid prolonged excess water.",
        "ph_range": (5.5, 6.5),
        "climate": "Warm-season crop; sowing should follow the local monsoon onset and rice system.",
        "drainage_sensitive": True,
    },
    {
        "crop_name": "Groundnut",
        "seasons": ["kharif"],
        "water_need": "moderate",
        "water_requirement": "Moderate; avoid moisture stress around flowering, peg penetration, and pod development. Supplemental irrigation needs depend on rainfall and soil.",
        "soil_tokens": ["sandy", "red", "loam", "alluvial"],
        "soil_requirement": "Loose, well-drained sandy loam to loam is preferred so pegs can enter the soil; avoid hard or waterlogged fields.",
        "ph_range": (5.3, 6.6),
        "climate": "Warm-season oilseed; sow after suitable local rains and confirm variety and sowing window with the district advisory.",
        "drainage_sensitive": True,
    },
    {
        "crop_name": "Sugarcane",
        "seasons": ["kharif", "rabi", "zaid"],
        "water_need": "high",
        "water_requirement": "High over a long crop cycle; needs dependable irrigation or a suitable high-rainfall area and good drainage.",
        "soil_tokens": ["deep", "black", "clay loam", "loam", "alluvial"],
        "soil_requirement": "Deep, fertile, well-drained soil with reliable moisture; avoid waterlogging and shallow soils.",
        "ph_range": (6.0, 7.5),
        "climate": "Long-duration crop; Maharashtra planting windows (including Adsali, preseasonal, and Suru) depend on the district and irrigation. This season match is not a planting-date recommendation.",
        "drainage_sensitive": True,
    },
]

# Source-backed 2018-19 government cultivation-cost benchmarks, in Rs/hectare.
# The figures use the Maharashtra farm-activities study's all-classes Cost C
# rows. They are historical planning references, not current local quotes.
CULTIVATION_COST_PER_HECTARE_2018_19 = {
    "Soybean": 51194.17,
    "Pigeon pea (Tur/Arhar)": 55855.60,
    "Cotton": 65424.12,
    "Sorghum (Jowar)": 42033.26,
    "Pearl millet (Bajra)": 40752.66,
    "Chickpea (Gram/Chana)": 54170.11,
    "Wheat": 44025.30,
    "Maize": 46019.18,
    "Onion": 96310.09,
    "Rice": 57476.22,
    "Groundnut": 80526.23,
    "Sugarcane": 146751.49,
    "Tomato": 202932.59,
    "Grapes": 541305.19,
    "Brinjal": 185263.78,
    "Cabbage": 157427.65,
    "Cauliflower": 149872.96,
    "Okra": 125955.39,
    "Garlic": 155586.79,
    "Papaya": 246855.84,
    "Guava": 187191.28,
    "Potato": 220157.87,
    "Green Chilli": 173317.64,
    "Watermelon": 175310.30,
    "Green Gram (Moong)": 43583.72,
    "Turmeric": 237012.39,
    "Capsicum": 231341.05,
    "Cucumber": 106939.23,
    "Peas": 94428.99,
    "Banana": 246011.88,
    "Pomegranate": 315742.95,
    "Mango": 276007.02,
    "Mandarin (Mosambi)": 134990.15,
    "Sweet Orange (Santra)": 149319.33,
    "Custard Apple (Sitaphal)": 149678.53,
}
COST_REFERENCE_YEAR = "2018-19"
COST_REFERENCE_SOURCE = "https://mahades.maharashtra.gov.in/files/report/SIES_RSS_Volume_1.pdf"
COST_REFERENCE_SOURCE_BY_CROP = {
    "Cabbage": "https://mahades.maharashtra.gov.in/files/report/Volume%20I%20Final.pdf",
    "Cauliflower": "https://mahades.maharashtra.gov.in/files/report/Volume%20I%20Final.pdf",
}
LOCAL_PRODUCTION_PATH = Path(__file__).resolve().parents[1] / "data" / "maharashtra_district_crop_production.json"
with LOCAL_PRODUCTION_PATH.open(encoding="utf-8") as production_file:
    LOCAL_PRODUCTION_DATA = json.load(production_file)

LOCAL_STATS_CROP_NAMES = {
    "Rice": "Rice",
    "Wheat": "Wheat",
    "Maize": "Maize",
    "Sorghum (Jowar)": "Jowar",
    "Pearl millet (Bajra)": "Bajra",
    "Pigeon pea (Tur/Arhar)": "Tur",
    "Chickpea (Gram/Chana)": "Gram",
    "Soybean": "Soybean",
    "Cotton": "Cotton",
    "Groundnut": "Groundnut",
    "Sugarcane": "Sugarcane",
    "Onion": None,
}
DISTRICT_ALIASES = {
    "ahmednagar": "Ahilyanagar",
    "aurangabad": "Chhatrapati Sambhajinagar",
    "osmanabad": "Dharashiv",
}
ACRE_TO_HECTARE = 0.40468564224


def _clean(value: Optional[str]) -> Optional[str]:
    value = value.strip() if isinstance(value, str) else ""
    return value or None


def _canonical_district(value: Optional[str]) -> Optional[str]:
    text = re.sub(r"\bdistrict\b", "", (value or "").casefold())
    text = " ".join(text.replace(".", " ").split())
    if not text:
        return None
    if text in DISTRICT_ALIASES:
        return DISTRICT_ALIASES[text]
    for district_name in LOCAL_PRODUCTION_DATA["districts"]:
        if text == district_name.casefold():
            return district_name
    return None


def _local_growing_context(
    district_value: Optional[str], state_country: Optional[str], location: Optional[str]
) -> Dict[str, Any]:
    context = {
        "available": False,
        "district": _clean(district_value),
        "state": "Maharashtra",
        "latest_year": LOCAL_PRODUCTION_DATA["latest_year"],
        "comparison_year": LOCAL_PRODUCTION_DATA["comparison_year"],
        "production_unit": LOCAL_PRODUCTION_DATA["unit"],
        "source_name": LOCAL_PRODUCTION_DATA["source_name"],
        "source_url": LOCAL_PRODUCTION_DATA["source_url"],
        "coverage_note": LOCAL_PRODUCTION_DATA["coverage_note"],
        "crops": [],
    }
    region = " ".join(filter(None, [state_country, location])).casefold()
    if "maharashtra" not in region:
        context["message"] = "District crop-production data is currently connected only for Maharashtra."
        return context
    district = _canonical_district(district_value)
    if not district:
        context["message"] = "Enter a district recognized in the published Maharashtra production table to show local crop evidence."
        return context
    context["district"] = district
    district_records = LOCAL_PRODUCTION_DATA["districts"].get(district)
    if district_records is None:
        context["message"] = "The published district production table does not include this district."
        return context
    context["available"] = True
    for crop_name, record in district_records.items():
        latest = record.get(LOCAL_PRODUCTION_DATA["latest_year"])
        if latest is None or latest <= 0:
            continue
        context["crops"].append({
            "crop_name": crop_name,
            "production_latest": latest,
            "production_previous": record.get(LOCAL_PRODUCTION_DATA["comparison_year"]),
        })
    context["crops"].sort(key=lambda item: item["production_latest"], reverse=True)
    context["message"] = "District-level reported crop production; it is not a live count of current-season plantings or village-level data."
    return context


def _season(value: Optional[str]) -> Optional[str]:
    text = (value or "").casefold()
    for season in ("kharif", "rabi", "zaid"):
        if season in text:
            return season
    return None


def _water_level(value: Optional[str]) -> Optional[str]:
    text = (value or "").casefold()
    if any(word in text for word in ("low", "limited", "scarce", "rain-fed", "rainfed")):
        return "low"
    if any(word in text for word in ("high", "abundant", "assured", "plentiful")):
        return "high"
    if any(word in text for word in ("moderate", "borewell", "canal", "drip", "regular", "medium")):
        return "moderate"
    return None


def _reported_npk_level(value: Optional[str]) -> Optional[str]:
    text = (value or "").strip().casefold()
    if any(word in text for word in ("very low", "low", "deficient")):
        return "low"
    if any(word in text for word in ("high", "excess")):
        return "high"
    if any(word in text for word in ("medium", "moderate", "sufficient")):
        return "medium"
    return None


def _crop_interest_profile(value: Optional[str]) -> Optional[Dict[str, Any]]:
    text = re.sub(r"[^a-z0-9]+", " ", (value or "").casefold()).strip()
    aliases = {
        "soybean": ("soybean", "soya"),
        "pigeon pea (tur/arhar)": ("pigeon pea", "tur", "arhar", "toor"),
        "sorghum (jowar)": ("sorghum", "jowar"),
        "pearl millet (bajra)": ("pearl millet", "bajra"),
        "chickpea (gram/chana)": ("chickpea", "gram", "chana"),
        "rice": ("rice", "paddy"),
        "sugarcane": ("sugarcane", "sugar cane"),
    }
    for profile in CROP_PROFILES:
        names = aliases.get(profile["crop_name"], (profile["crop_name"],))
        if any(re.sub(r"[^a-z0-9]+", " ", name.casefold()).strip() == text for name in names):
            return profile
    return None


def _soil_match(soil_type: str, tokens: List[str]) -> Optional[int]:
    text = soil_type.casefold()
    if not text:
        return None
    if any(token in text for token in tokens):
        return 100
    # Soil labels are often broad or locally named; lack of a token is not
    # proof that a crop cannot grow there, so mark this as uncertain.
    return 40


def _water_match(available: str, needed: str) -> int:
    matches = {
        "low": {"low": 100, "moderate": 55, "high": 0},
        "moderate": {"low": 90, "moderate": 100, "high": 55},
        "high": {"low": 90, "moderate": 100, "high": 100},
    }
    return matches[available][needed]


def _format_number(value: Optional[float], suffix: str = "") -> Optional[str]:
    return f"{value:g}{suffix}" if value is not None else None


def _farm_area_acres(value: Optional[str]) -> Optional[float]:
    """Convert a farmer's entered farm area to acres when its unit is known."""
    text = _clean(value)
    if not text:
        return None
    match = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*([a-zA-Z]+)?", text)
    if not match:
        return None
    amount = float(match.group(1).replace(",", ""))
    unit = (match.group(2) or "").casefold()
    if amount <= 0:
        return None
    if unit in {"acre", "acres", "ac"}:
        return amount
    if unit in {"ha", "hectare", "hectares"}:
        return amount * 2.47105
    # Registration stores unitless farm area as acres, but other callers may
    # supply an ambiguous value. Only apply a conversion for recognized units.
    return amount if not unit else None


@router.get("/budget-reference")
def crop_budget_reference(crop: str, farm_area: Optional[str] = None, state: Optional[str] = None):
    """Scale the published historical per-acre cultivation-cost reference to a farm."""
    supplied_state = re.sub(r"[^a-z]+", " ", (state or "").casefold()).strip()
    if supplied_state and supplied_state not in {"mh", "maharashtra", "maharashtra india", "maharashtra state"}:
        raise HTTPException(
            status_code=404,
            detail="Published per-area crop cost references currently cover Maharashtra only; no verified state-specific estimate is available for this location.",
        )

    normalized_crop = re.sub(r"[^a-z0-9]+", " ", crop.casefold()).strip()
    if normalized_crop in {"orange", "orange mandarin santra"}:
        raise HTTPException(
            status_code=422,
            detail="The crop catalog combines Santra and Mosambi under Orange, but the published costs differ. Enter the exact crop name Santra or Mosambi for a matching reference.",
        )
    aliases = {
        "soya": "Soybean",
        "soya bean": "Soybean",
        "rice paddy": "Rice",
        "maize corn": "Maize",
        "pigeon pea": "Pigeon pea (Tur/Arhar)",
        "pigeon pea tur arhar": "Pigeon pea (Tur/Arhar)",
        "tur": "Pigeon pea (Tur/Arhar)",
        "arhar": "Pigeon pea (Tur/Arhar)",
        "toor": "Pigeon pea (Tur/Arhar)",
        "jowar": "Sorghum (Jowar)",
        "sorghum": "Sorghum (Jowar)",
        "bajra": "Pearl millet (Bajra)",
        "pearl millet": "Pearl millet (Bajra)",
        "gram": "Chickpea (Gram/Chana)",
        "chana": "Chickpea (Gram/Chana)",
        "chickpea": "Chickpea (Gram/Chana)",
        "chickpea chana bengal gram": "Chickpea (Gram/Chana)",
        "paddy": "Rice",
        "groundnut peanut": "Groundnut",
        "sorghum jowar": "Sorghum (Jowar)",
        "pearl millet bajra": "Pearl millet (Bajra)",
        "sugar cane": "Sugarcane",
        "brinjal eggplant": "Brinjal",
        "okra bhindi ladyfinger": "Okra",
        "green gram moong": "Green Gram (Moong)",
        "green chilli": "Green Chilli",
        "capsicum bell pepper shimla mirch": "Capsicum",
        "green peas matar": "Peas",
        "peas matar": "Peas",
        "matar": "Peas",
        "custard apple sitaphal": "Custard Apple (Sitaphal)",
        "mosambi": "Mandarin (Mosambi)",
        "mandarin": "Mandarin (Mosambi)",
        "santra": "Sweet Orange (Santra)",
        "tomatoes": "Tomato",
        "grape": "Grapes",
        "grapes": "Grapes",
    }
    canonical_crop = aliases.get(normalized_crop)
    if canonical_crop is None:
        canonical_crop = next(
            (name for name in CULTIVATION_COST_PER_HECTARE_2018_19
             if re.sub(r"[^a-z0-9]+", " ", name.casefold()).strip() == normalized_crop),
            None,
        )
    if canonical_crop is None:
        raise HTTPException(status_code=404, detail=f"No published cultivation-cost reference is available for {crop}.")

    cost_per_hectare = CULTIVATION_COST_PER_HECTARE_2018_19[canonical_crop]
    cost_per_acre = round(cost_per_hectare * ACRE_TO_HECTARE)
    area_acres = _farm_area_acres(farm_area)
    total_cost = round(cost_per_acre * area_acres) if area_acres else None
    return {
        "crop_name": canonical_crop,
        "cost_per_acre": cost_per_acre,
        "farm_area": farm_area,
        "farm_area_acres": round(area_acres, 4) if area_acres else None,
        "total_reference_cost": total_cost,
        "reference_year": COST_REFERENCE_YEAR,
        "geographic_scope": "Maharashtra state-level cultivation-cost reference",
        "source_url": COST_REFERENCE_SOURCE_BY_CROP.get(canonical_crop, COST_REFERENCE_SOURCE),
        "basis": "Maharashtra 2018-19 all-classes Cost C per hectare, converted to acres and scaled by entered farm area; this historical planning benchmark is not a current local quote.",
    }


def _weather_text(req: CropRecommendationRequest, crop: Dict[str, Any]) -> str:
    if req.temperature is None and not req.forecast_temperature and req.weather_condition is None:
        return "Weather data is unavailable; climate compatibility was not assessed."

    observed = []
    if req.temperature is not None:
        observed.append(f"{req.temperature:g}°C")
    if req.humidity is not None:
        observed.append(f"{req.humidity:g}% humidity")
    if req.rainfall is not None:
        observed.append(f"{req.rainfall:g} mm current precipitation")
    if req.wind_speed is not None:
        observed.append(f"{req.wind_speed:g} km/h wind")
    if req.weather_condition:
        observed.append(req.weather_condition)

    forecast = req.forecast_temperature or {}
    forecast_text = ""
    if forecast.get("min") is not None and forecast.get("max") is not None:
        forecast_text = f" Forecast temperatures are {forecast['min']}–{forecast['max']}°C"
    if req.forecast_rainfall is not None:
        forecast_text += f" with {req.forecast_rainfall:g} mm expected"
    if req.forecast_period:
        forecast_text += f" over {req.forecast_period}"
    prefix = ", ".join(observed) if observed else "Current observations are incomplete"
    return f"{prefix}.{forecast_text}. {crop['climate']}".replace("..", ".").strip()


def _climate_summary(req: CropRecommendationRequest) -> str:
    if req.temperature is None and not req.weather_condition and not req.forecast_temperature:
        return "Weather data is unavailable for this location; recommendations have lower confidence."
    parts = []
    if req.latitude is not None and req.longitude is not None:
        parts.append(f"Geocoded coordinates: {req.latitude:.4f}, {req.longitude:.4f}.")
    if req.state_country:
        parts.append(f"Region: {req.state_country}.")
        if "maharashtra" in req.state_country.casefold():
            parts.append("ICAR describes Maharashtra agriculture as strongly rain-dependent, with soil and nutrient conditions varying by field and district; this statewide context is not a field diagnosis.")
        elif "india" in req.state_country.casefold():
            parts.append("District-specific crop calendars and long-term climate normals are not connected.")
        else:
            parts.append("The starter crop profiles are India-focused; local crop calendars and climate normals for this region are not connected.")
    current = []
    if req.temperature is not None:
        current.append(f"{req.temperature:g}°C")
    if req.humidity is not None:
        current.append(f"{req.humidity:g}% humidity")
    if req.rainfall is not None:
        current.append(f"{req.rainfall:g} mm current precipitation")
    if req.wind_speed is not None:
        current.append(f"{req.wind_speed:g} km/h wind")
    if req.weather_condition:
        current.append(req.weather_condition)
    if current:
        parts.append("Current conditions: " + ", ".join(current) + ".")
    forecast = req.forecast_temperature or {}
    outlook = []
    if forecast.get("min") is not None and forecast.get("max") is not None:
        outlook.append(f"temperature range {forecast['min']}–{forecast['max']}°C")
    if req.forecast_rainfall is not None:
        outlook.append(f"expected rainfall {req.forecast_rainfall:g} mm")
    if req.forecast_period:
        outlook.append(req.forecast_period)
    if outlook:
        parts.append("Forecast: " + ", ".join(outlook) + ".")
    return " ".join(parts) if parts else "Weather data is incomplete; recommendations have lower confidence."


@router.post("/recommend")
def recommend_crops(req: CropRecommendationRequest):
    """Return a transparent crop compatibility ranking from supplied farm and weather data."""
    season = _season(req.season)
    water = _water_level(req.water_availability)
    soil_type = _clean(req.soil_type)
    location = _clean(req.location) or "Location not provided"
    district = _canonical_district(req.district) or _clean(req.district)
    farm_area_acres = _farm_area_acres(req.farm_area)
    budget_per_acre = req.total_budget / farm_area_acres if req.total_budget and farm_area_acres else None
    local_context = _local_growing_context(district, req.state_country, location)
    local_records = {
        item["crop_name"]: item for item in local_context["crops"]
    }
    warnings: List[str] = []
    if not _clean(req.location) or req.latitude is None or req.longitude is None:
        warnings.append("Verified coordinates are unavailable; local climate matching is limited and confidence is lower.")
    if not season:
        warnings.append("Season is missing or unclear; season-specific crops cannot be ranked reliably.")
    if not soil_type:
        warnings.append("Soil type is missing; soil compatibility was not scored.")
    if req.soil_ph is None:
        warnings.append("Soil pH is missing; pH compatibility was not scored.")
    elif not 3.0 <= req.soil_ph <= 10.5:
        warnings.append("The soil pH value is outside the expected 3.0–10.5 range; check the soil-test entry.")
    if not water:
        warnings.append("Water availability is missing or unclear; irrigation fit was not scored.")
    if not _clean(req.farm_area):
        warnings.append("Farm area is missing; recommendations are not scaled to acreage or input quantities.")
    if not _clean(req.state_country):
        warnings.append("State/country could not be verified; region-specific crop calendars were not applied.")
    elif "india" not in req.state_country.casefold():
        warnings.append("The current starter crop profiles are India-focused; recommendations for other regions have lower confidence.")
    else:
        warnings.append("District crop calendars and long-term climate normals are not connected; weather fit uses only the current observation and short forecast.")
    warnings.append(local_context["message"])
    if req.total_budget is None:
        warnings.append("No total farm budget was supplied; affordability did not affect the ranking.")
    elif not farm_area_acres:
        warnings.append("Total farm budget was supplied, but farm area could not be converted to acres; affordability did not affect the ranking.")
    if req.temperature is None and not req.forecast_temperature:
        warnings.append("Current weather and forecast are unavailable; weather compatibility was not assessed.")
    elif not req.forecast_temperature or req.forecast_rainfall is None:
        warnings.append("Some short-range forecast fields are unavailable; the weather comparison is partial.")
    npk_values = [req.nitrogen, req.phosphorus, req.potassium]
    if not any(_clean(value) for value in npk_values):
        warnings.append("Soil N-P-K test readings are missing; nutrient fit was not scored.")
    elif any(_clean(value) for value in npk_values):
        warnings.append("N-P-K readings are shown only as supplied. The lab/report interpretation is not verified, so they were not used to rank crops or infer fertilizer needs.")
        reported_levels = [
            f"{name} is marked {level}"
            for name, value in zip(("N", "P", "K"), npk_values)
            if (level := _reported_npk_level(value)) is not None
        ]
        if reported_levels:
            warnings.append("Soil report categories: " + "; ".join(reported_levels) + ". Confirm crop-specific nutrient management locally.")

    # Without at least two field-specific suitability factors, a ranked crop
    # list would imply more certainty than the available evidence supports.
    valid_ph = req.soil_ph is not None and 3.0 <= req.soil_ph <= 10.5
    evidence = sum((season is not None, water is not None, soil_type is not None, valid_ph))
    if req.temperature is not None or req.forecast_temperature:
        evidence += 1

    candidates = []
    ph_not_profiled = False
    for crop in CROP_PROFILES:
        if season and season not in crop["seasons"]:
            continue

        component_scores = []
        reasons = []
        risk_notes = []
        if season and crop["crop_name"] == "Sugarcane":
            component_scores.append(60)
            reasons.append(f"{season.title()} is noted; sugarcane planting windows vary by local crop cycle")
        elif season:
            component_scores.append(100)
            reasons.append(f"{season.title()} season matches this crop's broad season profile")
        if water:
            water_score = _water_match(water, crop["water_need"])
            if water_score == 0:
                continue
            component_scores.append(water_score)
            reasons.append(f"{water.title()} water availability is a {water_score}% fit for its {crop['water_need']} water need")
            if water_score < 70:
                risk_notes.append("irrigation/rainfall mismatch")
        if soil_type:
            soil_score = _soil_match(soil_type, crop["soil_tokens"])
            component_scores.append(soil_score or 0)
            if soil_score == 100:
                reasons.append("reported soil description is broadly compatible")
            else:
                reasons.append("reported soil description does not confirm the preferred texture")
                risk_notes.append("soil texture needs confirmation")
        if req.soil_ph is not None and 3.0 <= req.soil_ph <= 10.5:
            if crop["ph_range"] is None:
                ph_not_profiled = True
                risk_notes.append("crop-specific soil pH range is not available")
            else:
                low, high = crop["ph_range"]
                distance = max(low - req.soil_ph, req.soil_ph - high, 0)
                ph_score = 100 if distance == 0 else max(0, 100 - int(distance * 100))
                if distance > 1:
                    continue
                component_scores.append(ph_score)
                if distance == 0:
                    reasons.append(f"soil pH {req.soil_ph:g} is within the crop's broad tolerance range")
                else:
                    reasons.append(f"soil pH {req.soil_ph:g} is outside the broad range and may need local review")
                    risk_notes.append("soil pH outside preferred range")

        if not component_scores:
            continue
        if crop["drainage_sensitive"]:
            risk_notes.append("field drainage should be checked")
        score = round(sum(component_scores) / len(component_scores))
        cost_per_hectare = CULTIVATION_COST_PER_HECTARE_2018_19.get(crop["crop_name"])
        cost_per_acre = round(cost_per_hectare * ACRE_TO_HECTARE) if cost_per_hectare is not None else None
        budget_score = None
        if budget_per_acre is not None and cost_per_acre:
            budget_score = min(100, round(budget_per_acre / cost_per_acre * 100))
            if budget_per_acre < cost_per_acre:
                risk_notes.append("budget is below the historical cost reference")
            budget_fit = (
                f"At or above the {COST_REFERENCE_YEAR} reference of ₹{cost_per_acre:,}/acre; "
                "today's local costs may be higher."
                if budget_per_acre >= cost_per_acre else
                f"About ₹{round(cost_per_acre - budget_per_acre):,}/acre below the {COST_REFERENCE_YEAR} reference of ₹{cost_per_acre:,}/acre; confirm current local costs."
            )
        elif req.total_budget is not None and farm_area_acres:
            budget_fit = "No published crop-cost reference is available for this option; confirm the current local cost with your KVK."
        elif req.total_budget is not None:
            budget_fit = "Total budget entered, but area units are missing; add the farm area in acres or hectares to compare affordability."
        else:
            budget_fit = "Enter your total farm budget to compare this crop with the historical cost reference."

        source_crop_name = LOCAL_STATS_CROP_NAMES.get(crop["crop_name"])
        local_crop = local_records.get(source_crop_name) if source_crop_name else None
        if local_crop:
            local_evidence = {
                "status": "recorded",
                "source_crop_name": source_crop_name,
                "production_latest": local_crop["production_latest"],
                "production_previous": local_crop["production_previous"],
                "unit": LOCAL_PRODUCTION_DATA["unit"],
                "year": LOCAL_PRODUCTION_DATA["latest_year"],
            }
            reasons.append(
                f"{local_crop['production_latest']:g} thousand tonnes were reported in {local_context['district']} during {LOCAL_PRODUCTION_DATA['latest_year']}"
            )
        elif local_context["available"] and source_crop_name:
            local_evidence = {
                "status": "not_listed",
                "source_crop_name": source_crop_name,
                "statement": "No positive production was listed for this crop in the report; that does not prove it is not grown locally.",
            }
        else:
            local_evidence = {"status": "unavailable"}

        rank_components = [(score, 0.7)]
        if budget_score is not None:
            rank_components.append((budget_score, 0.2))
        local_score = None
        if local_context["available"] and source_crop_name:
            local_score = 100 if local_crop else 50
            rank_components.append((local_score, 0.1))
        ranking_score = round(sum(value * weight for value, weight in rank_components) / sum(weight for _, weight in rank_components))

        risk = "high" if score < 55 or "irrigation/rainfall mismatch" in risk_notes else "medium" if score < 80 or risk_notes else "low"
        candidates.append({
            "crop_name": crop["crop_name"],
            "suitability_score": f"{score}/100",
            "recommendation_score": f"{ranking_score}/100",
            "estimated_cost_per_acre": cost_per_acre,
            "cost_reference_year": COST_REFERENCE_YEAR if cost_per_acre is not None else None,
            "cost_reference_source_url": COST_REFERENCE_SOURCE_BY_CROP.get(crop["crop_name"], COST_REFERENCE_SOURCE) if cost_per_acre is not None else None,
            "budget_fit": budget_fit,
            "local_growing_evidence": local_evidence,
            "_score": score,
            "_ranking_score": ranking_score,
            "_budget_score": budget_score,
            "_local_score": local_score,
            "reason": "; ".join(reasons) + ".",
            "ideal_conditions_match": crop["soil_requirement"] + " " + crop["climate"],
            "water_requirement": crop["water_requirement"],
            "weather_compatibility": _weather_text(req, crop),
            "soil_compatibility": (
                f"Reported soil: {soil_type}. {crop['soil_requirement']}"
                if soil_type else f"Not assessed. {crop['soil_requirement']}"
            ),
            "risk_level": risk,
            "_risk_notes": risk_notes,
        })

    candidates.sort(key=lambda item: (item["_ranking_score"], item["_score"]), reverse=True)
    recommendations = candidates[:4] if evidence >= 2 else []
    interest_profile = _crop_interest_profile(req.crop_interest)
    interest_candidate = next(
        (item for item in candidates if interest_profile and item["crop_name"] == interest_profile["crop_name"]),
        None,
    )
    if interest_candidate and evidence >= 2 and interest_candidate not in recommendations:
        recommendations.append(interest_candidate)
    if ph_not_profiled:
        warnings.append("A crop-specific pH profile is not available for every option; pH was not used to score those crops.")
    if evidence < 2:
        warnings.append("There is not enough field-specific information for a reliable crop ranking. Add at least two of season, soil type, soil pH, water availability, or verified weather.")
    if not recommendations and evidence >= 2:
        warnings.append("No crop met the supplied season, water, and soil constraints. Confirm the entries with your district KVK before selecting a crop.")
    elif recommendations:
        if req.forecast_period:
            warnings.append(f"The weather forecast covers only {req.forecast_period}; it does not represent rainfall or temperature for the full crop season.")
        if any("field drainage should be checked" in item["_risk_notes"] for item in recommendations):
            warnings.append("Drainage and waterlogging risk were not measured; check the field before choosing a drainage-sensitive crop.")
    if req.temperature is not None and req.temperature >= 35:
        warnings.append("Current temperature is high; check crop-stage and sowing advice from your district before field operations.")
    forecast = req.forecast_temperature or {}
    if forecast.get("max") is not None and forecast["max"] >= 35:
            warnings.append("High temperatures appear in the short forecast; monitor local advisories and avoid treating this as a full-season outlook.")

    if _clean(req.crop_interest) and interest_profile and not interest_candidate:
        warnings.append(f"{_clean(req.crop_interest)} was checked against the supplied conditions but did not meet the current season, water, soil, or pH filters; confirm the crop and local variety with your district KVK.")

    best = recommendations[0] if recommendations else None
    if best:
        crop_profile = next(item for item in CROP_PROFILES if item["crop_name"] == best["crop_name"])
        season_expectation = (
            "A locally confirmed sugarcane planting window (Adsali, preseasonal, or Suru)"
            if best["crop_name"] == "Sugarcane" else
            f"{season.title() if season else 'A locally confirmed season'}"
        )
        best_crop = {
            "crop_name": best["crop_name"],
            "reason": best["reason"],
            "recommendation_score": best["recommendation_score"],
            "expected_conditions": f"{season_expectation}; {crop_profile['water_requirement']} {crop_profile['soil_requirement']}",
        }
    else:
        best_crop = {
            "crop_name": "",
            "reason": (
                "There is not enough compatible field information to name a best crop safely."
                if evidence < 2 else
                "The supplied conditions do not match any crop in the starter profile list; confirm the field constraints with a local agronomist."
            ),
            "expected_conditions": "Provide the season, soil type or test, irrigation availability, and current local weather.",
        }

    farmer_advice = [
        "Environmental fit compares the supplied field conditions; the recommendation score also weighs budget and district production. Neither score forecasts yield or profit.",
        "Check drainage, seed variety, sowing window, and current district advisories with your local KVK or state agriculture university before buying seed.",
    ]
    if _clean(req.farm_area):
        farmer_advice.insert(1, f"Farm area supplied: {_clean(req.farm_area)}.")
    if req.total_budget is not None and budget_per_acre is not None:
        farmer_advice.append(
            f"Your total farm budget of ₹{req.total_budget:,.0f} is spread across about {farm_area_acres:.2f} acres (₹{budget_per_acre:,.0f}/acre for comparison). Budget ordering uses government total cultivation-cost references from {COST_REFERENCE_YEAR}, converted from hectare to acre. These historical estimates are not current local cash quotes; confirm today's seed, labour, irrigation, and input costs with your KVK."
        )
    if local_context["available"]:
        farmer_advice.append(
            f"The local crop list uses district production reported for {local_context['latest_year']}; it does not show what is being planted in the current season."
        )
    if not any(_clean(value) for value in npk_values):
        farmer_advice.append("Add N-P-K values with the units or low/medium/high rating shown on the soil report before making nutrient decisions.")
    elif len([value for value in npk_values if _clean(value)]) < 3:
        farmer_advice.append("Complete the missing N-P-K readings, with units or the report's rating scale, for a more complete soil review.")
    else:
        farmer_advice.append("Have the soil-test N-P-K units interpreted by a local agronomist; no fertilizer dose was inferred from the supplied readings.")

    return {
        "location_analysis": {
            "location": location,
            "district": local_context["district"] or "Not confirmed",
            "season": _clean(req.season) or "Not provided",
            "climate_summary": _climate_summary(req),
        },
        "local_crop_context": local_context,
        "crop_interest_assessment": (
            {
                "crop_name": interest_profile["crop_name"],
                "status": "included_in_ranked_options" if interest_candidate and evidence >= 2 else "insufficient_field_information" if evidence < 2 else "not_compatible_with_supplied_filters",
                "reason": interest_candidate["reason"] if interest_candidate else "There is not enough field information to assess this crop reliably." if evidence < 2 else "This crop did not pass the supplied season, water, soil, or pH filters.",
                "crop_information": {
                    "suitable_seasons": [value.title() for value in interest_profile["seasons"]],
                    "ideal_soil": interest_profile["soil_requirement"],
                    "water_requirement": interest_profile["water_requirement"],
                    "climate": interest_profile["climate"],
                    "broad_ph_range": list(interest_profile["ph_range"]) if interest_profile["ph_range"] else None,
                },
                "field_fit": (
                    {
                        "suitability_score": interest_candidate["suitability_score"],
                        "reason": interest_candidate["reason"],
                        "soil_compatibility": interest_candidate["soil_compatibility"],
                        "water_requirement": interest_candidate["water_requirement"],
                        "weather_compatibility": interest_candidate["weather_compatibility"],
                        "budget_fit": interest_candidate["budget_fit"],
                        "risk_level": interest_candidate["risk_level"],
                    }
                    if interest_candidate and evidence >= 2 else None
                ),
            }
            if _clean(req.crop_interest) and interest_profile else
            {"crop_name": _clean(req.crop_interest), "status": "not_in_starter_profiles", "reason": "This crop is not in the connected starter crop profiles, so no field-fit score was calculated."}
            if _clean(req.crop_interest) else None
        ),
        "budget_context": {
            "total_budget": req.total_budget,
            "farm_area_acres": round(farm_area_acres, 4) if farm_area_acres else None,
            "budget_per_acre": round(budget_per_acre, 2) if budget_per_acre else None,
            "reference_year": COST_REFERENCE_YEAR,
            "reference_basis": "Government-reported total cultivation costs from 2018-19, scaled from hectare to acre; historical estimates, not current quotes",
            "source_urls": [COST_REFERENCE_SOURCE],
        },
        "crop_interest": _clean(req.crop_interest) or None,
        "recommended_crops": [
            {key: value for key, value in item.items() if not key.startswith("_")}
            for item in recommendations
        ],
        "best_crop": best_crop,
        "warnings": warnings,
        "farmer_advice": farmer_advice,
    }
