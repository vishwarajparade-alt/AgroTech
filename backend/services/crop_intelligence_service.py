"""AgroTech AI — Session 3 Crop Intelligence, Suitability Scoring, Rotation & Comparison Service.

Builds transparent, farmer-specific crop recommendations and side-by-side crop
comparisons directly from verified project reference datasets:
- `backend/data/crop_catalog.json` (55 Indian crops, vegetables & fruits)
- Maharashtra 2018-19 GoM Cost-C historical cultivation-cost benchmarks
- `backend/data/maharashtra_district_crop_production.json`
- Optional verified AGMARKNET live mandi rates when explicitly provided

Strict data integrity:
- Every metric is tagged with provenance: `verified_reference`,
  `verified_historical_reference`, `estimate`, `verified_live_mandi`, or `unavailable`.
- Never invents live market prices, yields, costs, revenues, or profit guarantees.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
CATALOG_PATH = DATA_DIR / "crop_catalog.json"
PRODUCTION_PATH = DATA_DIR / "maharashtra_district_crop_production.json"
ACRE_TO_HECTARE = 0.40468564224
COST_REFERENCE_YEAR = "2018-19"
COST_REFERENCE_SOURCE = "https://mahades.maharashtra.gov.in/files/report/SIES_RSS_Volume_1.pdf"
COST_REFERENCE_SOURCE_BY_CROP = {
    "Cabbage": "https://mahades.maharashtra.gov.in/files/report/Volume%20I%20Final.pdf",
    "Cauliflower": "https://mahades.maharashtra.gov.in/files/report/Volume%20I%20Final.pdf",
}

CULTIVATION_COST_PER_HECTARE_2018_19: Dict[str, float] = {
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

# Canonical aliases linking catalog names, starter names, and Maharashtra production/cost names.
CROP_CANONICAL_ALIASES: Dict[str, str] = {
    "wheat": "wheat",
    "rice": "rice",
    "rice paddy": "rice",
    "paddy": "rice",
    "maize": "maize",
    "maize corn": "maize",
    "soybean": "soybean",
    "soya": "soybean",
    "soya bean": "soybean",
    "cotton": "cotton",
    "sugarcane": "sugarcane",
    "sugar cane": "sugarcane",
    "chickpea": "chickpea",
    "chickpea gram chana": "chickpea",
    "chickpea chana bengal gram": "chickpea",
    "gram": "chickpea",
    "chana": "chickpea",
    "pigeon pea": "pigeon_pea",
    "pigeon pea tur arhar": "pigeon_pea",
    "tur": "pigeon_pea",
    "arhar": "pigeon_pea",
    "toor": "pigeon_pea",
    "groundnut": "groundnut",
    "groundnut peanut": "groundnut",
    "peanut": "groundnut",
    "mustard": "mustard",
    "mustard rapeseed": "mustard",
    "tomato": "tomato",
    "tomatoes": "tomato",
    "onion": "onion",
    "potato": "potato",
    "green chilli": "green_chilli",
    "chilli": "green_chilli",
    "brinjal": "brinjal",
    "brinjal eggplant": "brinjal",
    "eggplant": "brinjal",
    "cabbage": "cabbage",
    "cauliflower": "cauliflower",
    "okra": "okra",
    "okra bhindi ladyfinger": "okra",
    "bhindi": "okra",
    "garlic": "garlic",
    "mango": "mango",
    "banana": "banana",
    "pomegranate": "pomegranate",
    "grapes": "grapes",
    "grape": "grapes",
    "watermelon": "watermelon",
    "guava": "guava",
    "papaya": "papaya",
    "sorghum": "sorghum",
    "sorghum jowar": "sorghum",
    "jowar": "sorghum",
    "pearl millet": "pearl_millet",
    "pearl millet bajra": "pearl_millet",
    "bajra": "pearl_millet",
    "green gram": "green_gram",
    "green gram moong": "green_gram",
    "moong": "green_gram",
    "turmeric": "turmeric",
    "capsicum": "capsicum",
    "capsicum bell pepper shimla mirch": "capsicum",
    "cucumber": "cucumber",
    "peas": "peas",
    "green peas matar": "peas",
    "peas matar": "peas",
    "matar": "peas",
    "sweet orange": "orange",
    "orange mandarin santra": "orange",
    "santra": "orange",
    "mosambi": "orange",
    "mandarin": "orange",
    "custard apple": "custard_apple",
    "custard apple sitaphal": "custard_apple",
    "sitaphal": "custard_apple",
    "black gram": "black_gram",
    "black gram urad dal": "black_gram",
    "urad": "black_gram",
    "lentil": "lentil",
    "lentil masoor": "lentil",
    "masoor": "lentil",
    "finger millet": "finger_millet",
    "finger millet ragi nachni": "finger_millet",
    "ragi": "finger_millet",
    "nachni": "finger_millet",
    "sesame": "sesame",
    "sesame til": "sesame",
    "til": "sesame",
    "barley": "barley",
    "barley jau": "barley",
    "cumin": "cumin",
    "coriander": "coriander",
    "dragon fruit": "dragon_fruit",
    "bottle gourd": "bottle_gourd",
    "bitter gourd": "bitter_gourd",
    "ginger": "ginger",
    "coconut": "coconut",
    "cashew": "cashew",
    "cashew nut": "cashew",
}

CATALOG_ID_TO_COST_KEY: Dict[str, str] = {
    "soybean": "Soybean",
    "pigeon_pea": "Pigeon pea (Tur/Arhar)",
    "cotton": "Cotton",
    "sorghum": "Sorghum (Jowar)",
    "pearl_millet": "Pearl millet (Bajra)",
    "chickpea": "Chickpea (Gram/Chana)",
    "wheat": "Wheat",
    "maize": "Maize",
    "onion": "Onion",
    "rice": "Rice",
    "groundnut": "Groundnut",
    "sugarcane": "Sugarcane",
    "tomato": "Tomato",
    "grapes": "Grapes",
    "brinjal": "Brinjal",
    "cabbage": "Cabbage",
    "cauliflower": "Cauliflower",
    "okra": "Okra",
    "garlic": "Garlic",
    "papaya": "Papaya",
    "guava": "Guava",
    "potato": "Potato",
    "green_chilli": "Green Chilli",
    "watermelon": "Watermelon",
    "green_gram": "Green Gram (Moong)",
    "turmeric": "Turmeric",
    "capsicum": "Capsicum",
    "cucumber": "Cucumber",
    "peas": "Peas",
    "banana": "Banana",
    "pomegranate": "Pomegranate",
    "mango": "Mango",
    "custard_apple": "Custard Apple (Sitaphal)",
}

CATALOG_ID_TO_LOCAL_STATS_KEY: Dict[str, Optional[str]] = {
    "rice": "Rice",
    "wheat": "Wheat",
    "maize": "Maize",
    "sorghum": "Jowar",
    "pearl_millet": "Bajra",
    "pigeon_pea": "Tur",
    "chickpea": "Gram",
    "soybean": "Soybean",
    "cotton": "Cotton",
    "groundnut": "Groundnut",
    "sugarcane": "Sugarcane",
}

# Agronomic crop families used for deterministic rotation checks (never guessed).
CROP_ROTATION_FAMILY: Dict[str, str] = {
    "wheat": "cereal",
    "rice": "cereal",
    "maize": "cereal",
    "sorghum": "cereal",
    "pearl_millet": "cereal",
    "finger_millet": "cereal",
    "barley": "cereal",
    "soybean": "legume",
    "chickpea": "legume",
    "pigeon_pea": "legume",
    "groundnut": "legume",
    "green_gram": "legume",
    "black_gram": "legume",
    "lentil": "legume",
    "peas": "legume",
    "cotton": "malvaceae",
    "okra": "malvaceae",
    "mustard": "brassica",
    "cabbage": "brassica",
    "cauliflower": "brassica",
    "tomato": "solanaceae",
    "potato": "solanaceae",
    "brinjal": "solanaceae",
    "green_chilli": "solanaceae",
    "capsicum": "solanaceae",
    "onion": "allium",
    "garlic": "allium",
    "watermelon": "cucurbit",
    "cucumber": "cucurbit",
    "bottle_gourd": "cucurbit",
    "bitter_gourd": "cucurbit",
    "sugarcane": "perennial_grass",
    "turmeric": "spice_rhizome",
    "ginger": "spice_rhizome",
    "sesame": "oilseed_sesame",
    "mango": "perennial_orchard",
    "banana": "perennial_orchard",
    "pomegranate": "perennial_orchard",
    "grapes": "perennial_orchard",
    "guava": "perennial_orchard",
    "papaya": "perennial_orchard",
    "orange": "perennial_orchard",
    "custard_apple": "perennial_orchard",
    "dragon_fruit": "perennial_orchard",
    "coconut": "perennial_orchard",
    "apple": "perennial_orchard",
    "cashew": "perennial_orchard",
}

GEO_NON_MAHARASHTRA_NOTE = "Maharashtra 2018-19 govt cost reference only; confirm local state costs"


def _load_catalog() -> List[Dict[str, Any]]:
    if CATALOG_PATH.exists():
        try:
            with CATALOG_PATH.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
                if isinstance(data, list):
                    return data
        except (OSError, json.JSONDecodeError):
            pass
    return []


CATALOG_ITEMS: List[Dict[str, Any]] = _load_catalog()
CATALOG_BY_ID: Dict[str, Dict[str, Any]] = {str(c.get("id")): c for c in CATALOG_ITEMS if c.get("id")}


def normalize_crop_token(value: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").casefold()).strip()


def resolve_catalog_crop(name_or_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """Resolve a crop by catalog ID, display name, or common alias."""
    raw = (name_or_id or "").strip()
    if not raw:
        return None
    clean_id = raw.casefold().replace("-", "_").replace(" ", "_")
    if clean_id in CATALOG_BY_ID:
        return CATALOG_BY_ID[clean_id]
    norm = normalize_crop_token(raw)
    if norm in CROP_CANONICAL_ALIASES:
        mapped = CROP_CANONICAL_ALIASES[norm]
        if mapped in CATALOG_BY_ID:
            return CATALOG_BY_ID[mapped]
    for item in CATALOG_ITEMS:
        item_norm = normalize_crop_token(item.get("name"))
        if item_norm == norm or norm in item_norm:
            return item
    return None


def resolve_cost_reference(
    crop_name: str,
    catalog_crop: Optional[Dict[str, Any]] = None,
    state_country: Optional[str] = None,
) -> Dict[str, Any]:
    """Return historical Maharashtra cultivation cost reference when available."""
    cid = catalog_crop.get("id") if catalog_crop else None
    cost_key = CATALOG_ID_TO_COST_KEY.get(cid or "")
    if not cost_key:
        norm = normalize_crop_token(crop_name)
        for key in CULTIVATION_COST_PER_HECTARE_2018_19:
            if normalize_crop_token(key) == norm:
                cost_key = key
                break
        if not cost_key and cid in CROP_CANONICAL_ALIASES.values():
            cost_key = CATALOG_ID_TO_COST_KEY.get(cid or "")

    # Orange ambiguity check matching /api/crop/budget-reference
    if normalize_crop_token(crop_name) in {"orange", "orange mandarin santra"}:
        return {
            "status": "unavailable",
            "per_acre": None,
            "reference_year": None,
            "geographic_scope": None,
            "source_url": None,
            "provenance": "unavailable",
            "note": "Santra and Mosambi have separate official cost benchmarks; select Santra or Mosambi specifically for a historical cost reference.",
        }

    if not cost_key or cost_key not in CULTIVATION_COST_PER_HECTARE_2018_19:
        return {
            "status": "unavailable",
            "per_acre": None,
            "reference_year": None,
            "geographic_scope": None,
            "source_url": None,
            "provenance": "unavailable",
            "note": "No verified published cultivation-cost reference is connected for this crop.",
        }

    cost_per_acre = round(CULTIVATION_COST_PER_HECTARE_2018_19[cost_key] * ACRE_TO_HECTARE)
    scope_str = (state_country or "").casefold()
    is_other_state = bool(scope_str and "india" in scope_str and "maharashtra" not in scope_str) or (
        bool(scope_str and "maharashtra" not in scope_str and len(scope_str) > 3 and "not " not in scope_str)
    )
    geo_note = (
        f"Maharashtra {COST_REFERENCE_YEAR} GoM Cost-C historical benchmark (confirm current rates in your state)"
        if is_other_state
        else f"Maharashtra {COST_REFERENCE_YEAR} GoM Cost-C historical benchmark (confirm current local quotes)"
    )
    return {
        "status": "available",
        "per_acre": cost_per_acre,
        "reference_year": COST_REFERENCE_YEAR,
        "geographic_scope": geo_note,
        "source_url": COST_REFERENCE_SOURCE_BY_CROP.get(cost_key, COST_REFERENCE_SOURCE),
        "provenance": "verified_historical_reference",
        "note": f"₹{cost_per_acre:,}/acre ({COST_REFERENCE_YEAR} Maharashtra Cost-C historical reference, converted from ₹/hectare; not a current local cash quote).",
    }


def parse_yield_quintals_per_acre(expected_yield_text: Optional[str]) -> Optional[Tuple[float, float, str]]:
    """Parse numeric yield range in quintals/acre (converting tonnes/acre x 10) when cleanly stated."""
    text = (expected_yield_text or "").strip()
    if not text:
        return None
    # Skip compound per-tree / nut expressions where acre scaling is ambiguous
    lower = text.casefold()
    if "per tree" in lower or "per palm" in lower:
        return None
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:–|-|—|to)\s*(\d+(?:\.\d+)?)\s*(quintals?|q|tonnes?|t)\b", lower)
    if not match:
        return None
    low = float(match.group(1))
    high = float(match.group(2))
    unit = match.group(3)
    if unit.startswith("t"):
        low *= 10.0
        high *= 10.0
    if low <= 0 or high < low:
        return None
    return (low, high, text)


def parse_duration_days_range(duration_text: Optional[str]) -> Optional[Tuple[int, int]]:
    """Parse catalog duration strings (e.g. '110 - 130 days', '3-4 months') into (min_days, max_days)."""
    raw = str(duration_text or "").strip().lower()
    if not raw:
        return None
    nums = [int(float(m)) for m in re.findall(r"\d+(?:\.\d+)?", raw)]
    if not nums:
        return None
    low = nums[0]
    high = nums[1] if len(nums) >= 2 and nums[1] >= nums[0] else nums[0]
    if "year" in raw:
        low, high = low * 365, high * 365
    elif "month" in raw:
        low, high = low * 30, high * 30
    return (low, high)


def _derive_growth_stages(catalog_crop: Dict[str, Any]) -> Dict[str, Any]:
    sowing_method = str((catalog_crop.get("sowing") or {}).get("method") or "").strip()
    critical_stages = [
        str(s).strip()
        for s in ((catalog_crop.get("water") or {}).get("critical_stages") or [])
        if str(s).strip()
    ]
    harvest_ind = str((catalog_crop.get("harvesting") or {}).get("indicators") or "").strip()
    stages: List[str] = []
    if sowing_method:
        stages.append(f"Establishment ({sowing_method})")
    for st in critical_stages:
        if st not in stages:
            stages.append(st)
    if harvest_ind:
        stages.append(f"Maturity / Harvest ({harvest_ind})")
    return {
        "items": stages,
        "provenance": "verified_reference" if stages else "unavailable",
    }


def _derive_harvest_period(catalog_crop: Dict[str, Any]) -> Dict[str, Any]:
    season_text = str(catalog_crop.get("season") or "")
    market_tips = str(catalog_crop.get("market_tips") or "")
    harvest_ind = str((catalog_crop.get("harvesting") or {}).get("indicators") or "")
    duration = str(catalog_crop.get("duration") or "")

    # Check if catalog explicitly mentions harvest months
    m = re.search(r"(?:harvest(?:ed|ing)?\s*:?\s*|procurement[^.]*between\s+)([A-Z][a-z]+(?:\s*(?:to|–|-|and)\s*[A-Z][a-z]+)?)", f"{season_text}. {market_tips}")
    if m:
        return {
            "value": f"{m.group(1)} ({duration})" if duration else m.group(1),
            "indicators": harvest_ind or "Harvest at physiological maturity.",
            "provenance": "verified_reference",
        }
    if duration:
        return {
            "value": f"Calculated from sowing date + {duration}",
            "indicators": harvest_ind or "Verify maturity indicators before harvesting.",
            "provenance": "estimate",
        }
    return {
        "value": "Unavailable — confirm crop calendar with local KVK",
        "indicators": harvest_ind or "Unavailable",
        "provenance": "unavailable",
    }


def _derive_labour_and_difficulty(catalog_crop: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    harvest_method = str((catalog_crop.get("harvesting") or {}).get("method") or "").casefold()
    sowing_method = str((catalog_crop.get("sowing") or {}).get("method") or "").casefold()
    water_need = str(catalog_crop.get("water_need") or "").casefold()
    duration_str = str(catalog_crop.get("duration") or "").casefold()
    drainage = str((catalog_crop.get("soil") or {}).get("drainage") or "").casefold()
    pest_doc = catalog_crop.get("pest_disease") or {}
    issue_count = len(pest_doc.get("pests") or []) + len(pest_doc.get("diseases") or [])

    if any(w in harvest_method for w in ("continuous", "pick", "picking", "hand", "manual", "prun")):
        labour = {
            "value": "High (manual / multiple pickings or pruning operations)",
            "basis": "Derived from catalog sowing & harvesting methods; confirm district labour availability and local wages.",
            "provenance": "estimate",
        }
    elif any(w in sowing_method for w in ("transplant", "nursery", "setts", "rhizome", "budded", "graft", "sucker")):
        labour = {
            "value": "Moderate to High (nursery/transplanting or vegetative planting & intercultural care)",
            "basis": "Derived from catalog establishment & harvest operations.",
            "provenance": "estimate",
        }
    elif harvest_method or sowing_method:
        labour = {
            "value": "Low to Moderate (suitable for seed-drill / combine or single-pass harvest)",
            "basis": "Derived from catalog sowing & harvesting methods.",
            "provenance": "estimate",
        }
    else:
        labour = {
            "value": "Unavailable — field operation profile incomplete",
            "basis": "Unavailable",
            "provenance": "unavailable",
        }

    if "perennial" in duration_str or "year" in duration_str or "months" in duration_str and "12" in duration_str:
        diff = "Moderate to High (multi-month / multi-year orchard or long-cycle management)"
    elif water_need in ("high", "moderate to high") or "high sensitivity" in drainage or issue_count >= 4:
        diff = "Moderate (requires careful irrigation, drainage & pest scouting)"
    elif water_need in ("low", "very low"):
        diff = "Low to Moderate (hardy when sown on time with proper drainage)"
    else:
        diff = "Moderate (standard seasonal agronomy & timely weed/nutrient care)"

    return labour, {
        "value": diff,
        "basis": "Derived from catalog water sensitivity, drainage requirement, duration & pest watch entries.",
        "provenance": "estimate",
    }


def _derive_common_risks(catalog_crop: Dict[str, Any], farm_risks: Optional[List[str]] = None) -> Dict[str, Any]:
    pest_doc = catalog_crop.get("pest_disease") or {}
    pests = [p.get("name") for p in (pest_doc.get("pests") or []) if isinstance(p, dict) and p.get("name")]
    diseases = [d.get("name") for d in (pest_doc.get("diseases") or []) if isinstance(d, dict) and d.get("name")]
    climate_notes = str((catalog_crop.get("climate") or {}).get("notes") or "").strip()
    drainage = str((catalog_crop.get("soil") or {}).get("drainage") or "").strip()

    items: List[str] = []
    if drainage:
        items.append(f"Drainage: {drainage}")
    if climate_notes:
        items.append(f"Climate: {climate_notes}")
    if pests:
        items.append(f"Key pests: {', '.join(pests[:3])}")
    if diseases:
        items.append(f"Key diseases: {', '.join(diseases[:3])}")
    if farm_risks:
        for fr in farm_risks:
            if fr and fr not in items:
                items.append(f"Farm condition risk: {fr}")

    return {
        "items": items or ["No specific risk notes listed; verify local KVK pest advisory."],
        "pest_watch": pests,
        "disease_watch": diseases,
        "provenance": "verified_reference" if (pests or diseases or drainage or climate_notes) else "unavailable",
    }


def build_crop_intelligence_profile(
    crop_name: str,
    catalog_crop: Optional[Dict[str, Any]] = None,
    starter_profile: Optional[Dict[str, Any]] = None,
    state_country: Optional[str] = None,
    verified_market_price: Optional[Dict[str, Any]] = None,
    farm_risks: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Build complete structured Crop Intelligence profile with strict provenance labels."""
    cat = catalog_crop or resolve_catalog_crop(crop_name)
    display_name = (cat.get("name") if cat else None) or crop_name
    soil_obj = (cat.get("soil") or {}) if cat else {}
    water_obj = (cat.get("water") or {}) if cat else {}
    sowing_obj = (cat.get("sowing") or {}) if cat else {}
    harvest_obj = (cat.get("harvesting") or {}) if cat else {}

    cost_ref = resolve_cost_reference(display_name, cat, state_country=state_country)

    if verified_market_price and verified_market_price.get("modal_price"):
        market_block = {
            "status": "available",
            "modal_price": verified_market_price["modal_price"],
            "min_price": verified_market_price.get("min_price"),
            "max_price": verified_market_price.get("max_price"),
            "unit": verified_market_price.get("unit") or "quintal",
            "market": verified_market_price.get("market") or "",
            "arrival_date": verified_market_price.get("arrival_date") or "",
            "source": "AGMARKNET / data.gov.in",
            "provenance": "verified_live_mandi",
            "label": f"₹{verified_market_price['modal_price']:,.0f}/{verified_market_price.get('unit') or 'quintal'} ({verified_market_price.get('market') or 'Mandis'})",
        }
    else:
        market_block = {
            "status": "unavailable",
            "modal_price": None,
            "min_price": None,
            "max_price": None,
            "unit": "quintal",
            "source": "AGMARKNET / data.gov.in",
            "provenance": "unavailable",
            "label": "Unavailable — fetch live AGMARKNET mandi price or enter verified local rate",
        }

    if not cat:
        fallback_soil = (starter_profile or {}).get("soil_requirement") or "Unavailable"
        fallback_water = (starter_profile or {}).get("water_requirement") or "Unavailable"
        return {
            "crop_id": normalize_crop_token(display_name).replace(" ", "_"),
            "crop_name": display_name,
            "local_names": "",
            "category": "",
            "in_catalog": False,
            "suitable_season": {
                "value": ", ".join(s.title() for s in (starter_profile or {}).get("seasons", [])) or "Unavailable",
                "provenance": "verified_reference" if starter_profile else "unavailable",
            },
            "soil_requirements": {"value": fallback_soil, "ph_range": None, "drainage": "Unavailable", "provenance": "verified_reference" if starter_profile else "unavailable"},
            "water_requirements": {"level": (starter_profile or {}).get("water_need") or "unavailable", "value": fallback_water, "critical_stages": [], "provenance": "verified_reference" if starter_profile else "unavailable"},
            "irrigation_requirements": {"value": "Unavailable — confirm crop-specific irrigation schedule locally", "provenance": "unavailable"},
            "sowing_period": {"value": "Unavailable", "seed_rate": "Unavailable", "spacing": "Unavailable", "provenance": "unavailable"},
            "expected_growing_duration": {"value": "Unavailable", "days_range": None, "provenance": "unavailable"},
            "growth_stages": {"items": [], "provenance": "unavailable"},
            "weather_considerations": {"temperature": None, "notes": (starter_profile or {}).get("climate") or "Unavailable", "provenance": "verified_reference" if (starter_profile or {}).get("climate") else "unavailable"},
            "expected_yield_per_acre": {"value": "Unavailable", "numeric_quintals_range": None, "provenance": "unavailable"},
            "expected_harvest_period": {"value": "Unavailable", "indicators": "Unavailable", "provenance": "unavailable"},
            "labour_requirements": {"value": "Unavailable", "basis": "No catalog reference", "provenance": "unavailable"},
            "cultivation_difficulty": {"value": "Unavailable", "basis": "No catalog reference", "provenance": "unavailable"},
            "common_risks": {"items": farm_risks or ["No connected crop guide; consult your district KVK."], "pest_watch": [], "disease_watch": [], "provenance": "unavailable"},
            "expected_market_price": market_block,
            "estimated_investment": cost_ref,
            "market_demand": {"value": "Unavailable", "provenance": "unavailable"},
            "varieties": {"items": [], "provenance": "unavailable"},
        }

    labour_info, difficulty_info = _derive_labour_and_difficulty(cat)
    harvest_period = _derive_harvest_period(cat)
    yield_text = harvest_obj.get("expected_yield") or ""
    parsed_q = parse_yield_quintals_per_acre(yield_text)
    duration_days_range = parse_duration_days_range(cat.get("duration"))
    climate_obj = cat.get("climate") or {}
    growth_stages = _derive_growth_stages(cat)

    return {
        "crop_id": cat.get("id"),
        "crop_name": display_name,
        "local_names": cat.get("local_names") or "",
        "category": cat.get("category_name") or cat.get("category") or "",
        "icon": cat.get("icon") or "🌱",
        "in_catalog": True,
        "suitable_season": {
            "value": cat.get("season") or "Unavailable",
            "provenance": "verified_reference" if cat.get("season") else "unavailable",
        },
        "soil_requirements": {
            "value": soil_obj.get("type") or "Unavailable",
            "ph_range": soil_obj.get("ph") or None,
            "drainage": soil_obj.get("drainage") or "",
            "provenance": "verified_reference" if soil_obj.get("type") else "unavailable",
        },
        "water_requirements": {
            "level": cat.get("water_need") or "",
            "value": water_obj.get("requirement") or cat.get("water_need") or "Unavailable",
            "critical_stages": water_obj.get("critical_stages") or [],
            "provenance": "verified_reference" if (water_obj.get("requirement") or cat.get("water_need")) else "unavailable",
        },
        "irrigation_requirements": {
            "value": water_obj.get("method") or "Confirm locally with irrigation specialist",
            "provenance": "verified_reference" if water_obj.get("method") else "unavailable",
        },
        "sowing_period": {
            "value": sowing_obj.get("time") or "Unavailable",
            "seed_rate": sowing_obj.get("seed_rate") or "",
            "spacing": sowing_obj.get("spacing") or "",
            "method": sowing_obj.get("method") or "",
            "provenance": "verified_reference" if sowing_obj.get("time") else "unavailable",
        },
        "expected_growing_duration": {
            "value": cat.get("duration") or "Unavailable",
            "days_range": list(duration_days_range) if duration_days_range else None,
            "provenance": "verified_reference" if cat.get("duration") else "unavailable",
        },
        "growth_stages": growth_stages,
        "weather_considerations": {
            "temperature": climate_obj.get("temperature") or None,
            "rainfall": climate_obj.get("rainfall") or None,
            "notes": climate_obj.get("notes") or None,
            "provenance": "verified_reference" if (climate_obj.get("temperature") or climate_obj.get("notes")) else "unavailable",
        },
        "expected_yield_per_acre": {
            "value": yield_text or "Unavailable",
            "numeric_quintals_range": [round(parsed_q[0], 2), round(parsed_q[1], 2)] if parsed_q else None,
            "provenance": "verified_reference" if yield_text else "unavailable",
        },
        "expected_harvest_period": harvest_period,
        "labour_requirements": labour_info,
        "cultivation_difficulty": difficulty_info,
        "common_risks": _derive_common_risks(cat, farm_risks=farm_risks),
        "expected_market_price": market_block,
        "estimated_investment": cost_ref,
        "market_demand": {
            "value": cat.get("market_scope") or cat.get("market_tips") or "Unavailable",
            "tips": cat.get("market_tips") or "",
            "provenance": "verified_reference" if (cat.get("market_scope") or cat.get("market_tips")) else "unavailable",
        },
        "varieties": {
            "items": cat.get("varieties") or [],
            "provenance": "verified_reference" if cat.get("varieties") else "unavailable",
        },
    }


def score_irrigation_compatibility(
    irrigation_facilities: Optional[str],
    water_availability: Optional[str],
    crop_water_need: str,
    catalog_crop: Optional[Dict[str, Any]] = None,
) -> Tuple[Optional[int], Optional[str], Optional[str]]:
    """Evaluate irrigation facility compatibility against crop water & method needs."""
    fac = (irrigation_facilities or "").casefold()
    avail = (water_availability or "").casefold()
    combined = f"{fac} {avail}".strip()
    if not combined:
        return None, None, None

    cat_method = str(((catalog_crop or {}).get("water") or {}).get("method") or "").casefold()
    need = crop_water_need.casefold()

    if "rain-fed" in combined or "rainfed" in combined or "no irrigation" in combined:
        if "high" in need:
            return 15, "Rain-fed setup has very high risk for a high-water crop", "high irrigation mismatch"
        if "moderate" in need:
            return 60, "Rain-fed setup depends strictly on timely monsoon distribution", "rainfall reliability risk"
        return 95, "Well suited for rain-fed / low-water cultivation", None

    if "drip" in combined:
        if "drip" in cat_method or any(k in need for k in ("moderate", "high")):
            return 100, "Drip irrigation strongly supports moisture efficiency & fertigation for this crop", None
        return 85, "Drip available; compatible if row spacing permits drip laterals", None

    if "sprinkler" in combined:
        if "sprinkler" in cat_method or "low" in need or "moderate" in need:
            return 95, "Sprinkler irrigation fits uniform moisture coverage for this crop", None
        return 70, "Sprinkler supports supplemental watering; high-water stages still need monitoring", None

    if any(w in combined for w in ("canal", "borewell", "well", "pond", "river", "flood", "furrow")):
        if "high" in need:
            return 90, "Assured surface/borewell irrigation supports peak moisture stages", None
        return 90, "Available irrigation facility can supplement critical crop stages; avoid over-watering", None

    return None, None, None


def evaluate_crop_rotation(
    crop_name: str,
    catalog_crop: Optional[Dict[str, Any]],
    previous_crop: Optional[str] = None,
    existing_crops: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Evaluate botanical-family crop rotation against previous crop and existing active/planned crops."""
    target_cat = catalog_crop or resolve_catalog_crop(crop_name)
    target_id = target_cat.get("id") if target_cat else normalize_crop_token(crop_name).replace(" ", "_")
    target_family = CROP_ROTATION_FAMILY.get(target_id)

    prev_names = [p.strip() for p in re.split(r"[,;/]+", previous_crop or "") if p.strip()]
    prev_resolved = [(name, resolve_catalog_crop(name)) for name in prev_names]

    existing_clean = [e.strip() for e in (existing_crops or []) if isinstance(e, str) and e.strip()]

    if not target_family or (not prev_names and not existing_clean):
        return {
            "status": "neutral",
            "bonus": 0,
            "note": "Provide your previous season's crop to enable soil-disease and nutrient rotation checks.",
        }

    # Check consecutive same crop or same botanical family against previous_crop first
    for raw_prev, prev_cat in prev_resolved:
        prev_id = prev_cat.get("id") if prev_cat else normalize_crop_token(raw_prev).replace(" ", "_")
        prev_family = CROP_ROTATION_FAMILY.get(prev_id)
        if prev_id == target_id:
            return {
                "status": "caution",
                "bonus": -10,
                "note": f"Rotation caution: planting {display_label(target_cat, crop_name)} directly after {raw_prev} increases soil-borne disease, pest carry-over, and yield fatigue.",
            }
        if prev_family and prev_family == target_family and target_family != "perennial_orchard":
            return {
                "status": "caution",
                "bonus": -6,
                "note": f"Rotation caution: {raw_prev} and {display_label(target_cat, crop_name)} belong to the same botanical group ({target_family}); rotating across families reduces pest & disease build-up.",
            }
        if prev_family == "cereal" and target_family == "legume":
            return {
                "status": "beneficial",
                "bonus": 8,
                "note": f"Strong rotation fit: legume/pulse crop helps replenish nitrogen and break cereal pest cycles after {raw_prev}.",
            }
        if prev_family == "legume" and target_family in ("cereal", "malvaceae", "solanaceae", "allium"):
            return {
                "status": "beneficial",
                "bonus": 8,
                "note": f"Strong rotation fit: benefits from residual nitrogen and improved soil structure left by previous legume ({raw_prev}).",
            }

    # Check diversification against existing active/planned crops on farm
    existing_ids = {
        (resolve_catalog_crop(name).get("id") if resolve_catalog_crop(name) else normalize_crop_token(name).replace(" ", "_"))
        for name in existing_clean
    }
    if target_id in existing_ids:
        return {
            "status": "neutral",
            "bonus": 0,
            "note": f"You already cultivate {display_label(target_cat, crop_name)} on your farm; diversifying across plots helps spread market & weather risk.",
        }
    if existing_ids:
        return {
            "status": "beneficial",
            "bonus": 4,
            "note": "Diversifies your farm crop mix beyond existing allocations, spreading weather and price risk.",
        }

    return {
        "status": "neutral",
        "bonus": 0,
        "note": "Fits standard seasonal crop rotation practices.",
    }


def display_label(cat: Optional[Dict[str, Any]], fallback: str) -> str:
    return (cat.get("name") if cat else None) or fallback


def detect_missing_farm_inputs(
    *,
    location: Optional[str],
    season: Optional[str],
    soil_type: Optional[str],
    water_availability: Optional[str],
    irrigation_facilities: Optional[str],
    total_acres: Optional[float],
    remaining_acres: Optional[float],
    previous_crop: Optional[str],
) -> List[Dict[str, str]]:
    """Return structured prompt questions for missing critical farm parameters instead of guessing."""
    missing: List[Dict[str, str]] = []
    if not location or location == "Location not provided":
        missing.append({
            "field": "location",
            "label": "Farm location (district & state)",
            "question": "Which village, taluka, district, and state is your farm located in?",
            "importance": "high",
        })
    if not season:
        missing.append({
            "field": "season",
            "label": "Target sowing season",
            "question": "Which season are you planning to plant (Kharif, Rabi, or Zaid/Summer)?",
            "importance": "high",
        })
    if not soil_type:
        missing.append({
            "field": "soil_type",
            "label": "Soil type",
            "question": "What soil type does your land have (e.g., Black Cotton Soil, Loamy, Sandy Loam, Clay Loam, Red Soil)?",
            "importance": "high",
        })
    if not water_availability:
        missing.append({
            "field": "water_availability",
            "label": "Water availability",
            "question": "How reliable is water on this plot (Low/Rain-fed, Moderate/Supplemental, or High/Assured)?",
            "importance": "high",
        })
    if not irrigation_facilities:
        missing.append({
            "field": "irrigation_facilities",
            "label": "Irrigation system",
            "question": "What irrigation facility is installed (Drip, Sprinkler, Canal/Flood, Borewell, or Rain-fed only)?",
            "importance": "medium",
        })
    if total_acres is None and remaining_acres is None:
        missing.append({
            "field": "farm_area",
            "label": "Available land acreage",
            "question": "How many acres of land are available for planting?",
            "importance": "high",
        })
    if not previous_crop:
        missing.append({
            "field": "previous_crop",
            "label": "Previous crop",
            "question": "What crop was grown previously on this plot (for crop-rotation disease checks)?",
            "importance": "medium",
        })
    return missing


def compare_crops_matrix(
    crop_names: List[str],
    *,
    farm_acres: Optional[float] = None,
    state_country: Optional[str] = None,
    water_availability: Optional[str] = None,
    irrigation_facilities: Optional[str] = None,
    season: Optional[str] = None,
    soil_type: Optional[str] = None,
    market_prices_by_crop: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Compare 2 to 6 crops cleanly without fabricating missing prices, costs, or profits."""
    cleaned_names: List[str] = []
    seen_norm = set()
    for raw in crop_names:
        txt = (raw or "").strip()
        if not txt:
            continue
        norm = normalize_crop_token(txt)
        if norm in seen_norm:
            continue
        seen_norm.add(norm)
        cleaned_names.append(txt)

    rows: List[Dict[str, Any]] = []
    unavailable_notices: List[str] = []
    prices_map = market_prices_by_crop or {}

    for raw_name in cleaned_names:
        cat = resolve_catalog_crop(raw_name)
        canonical_name = (cat.get("name") if cat else None) or raw_name
        norm_key = normalize_crop_token(raw_name)
        norm_canon = normalize_crop_token(canonical_name)

        # Look up caller-supplied verified AGMARKNET price if available
        supplied_price = None
        for k, v in prices_map.items():
            if normalize_crop_token(k) in (norm_key, norm_canon) and isinstance(v, (int, float)) and v > 0:
                supplied_price = {"modal_price": float(v), "unit": "quintal", "market": "Verified mandi reference"}
                break

        intel = build_crop_intelligence_profile(
            canonical_name,
            catalog_crop=cat,
            state_country=state_country,
            verified_market_price=supplied_price,
        )

        # Compute revenue & profit ONLY when BOTH yield (quintals/acre) and verified price (Rs/quintal) exist
        cost_per_acre = intel["estimated_investment"]["per_acre"]
        total_investment = round(cost_per_acre * farm_acres) if (cost_per_acre is not None and farm_acres and farm_acres > 0) else None
        q_range = intel["expected_yield_per_acre"].get("numeric_quintals_range")
        modal_price = intel["expected_market_price"].get("modal_price")

        if q_range and modal_price:
            rev_min_acre = round(q_range[0] * modal_price)
            rev_max_acre = round(q_range[1] * modal_price)
            expected_revenue = {
                "status": "available",
                "per_acre_min": rev_min_acre,
                "per_acre_max": rev_max_acre,
                "total_min": round(rev_min_acre * farm_acres) if farm_acres and farm_acres > 0 else None,
                "total_max": round(rev_max_acre * farm_acres) if farm_acres and farm_acres > 0 else None,
                "provenance": "estimate",
                "note": "Indicative gross revenue from catalog yield range x verified mandi rate; not a guaranteed income.",
            }
            if cost_per_acre is not None:
                profit_min_acre = rev_min_acre - cost_per_acre
                profit_max_acre = rev_max_acre - cost_per_acre
                potential_profit = {
                    "status": "available",
                    "per_acre_min": profit_min_acre,
                    "per_acre_max": profit_max_acre,
                    "total_min": round(profit_min_acre * farm_acres) if farm_acres and farm_acres > 0 else None,
                    "total_max": round(profit_max_acre * farm_acres) if farm_acres and farm_acres > 0 else None,
                    "provenance": "estimate",
                    "note": "Indicative net margin using historical 2018-19 cost & verified mandi rate; not guaranteed profit.",
                }
            else:
                potential_profit = {
                    "status": "unavailable",
                    "reason": "Published cultivation cost reference is unavailable for this crop; profit is not computed.",
                    "provenance": "unavailable",
                }
        else:
            missing_parts = []
            if not q_range:
                missing_parts.append("standardized quintal/acre yield reference")
            if not modal_price:
                missing_parts.append("verified local mandi price")
            reason_str = f"Unavailable without {' and '.join(missing_parts)}. No unverified profit is calculated."
            expected_revenue = {"status": "unavailable", "reason": reason_str, "provenance": "unavailable"}
            potential_profit = {"status": "unavailable", "reason": reason_str, "provenance": "unavailable"}

        # Contextual fit summary for comparison
        fit_notes: List[str] = []
        if season:
            if season.casefold() in intel["suitable_season"]["value"].casefold():
                fit_notes.append(f"{season} season compatible")
            elif intel["in_catalog"]:
                fit_notes.append(f"Check season ({intel['suitable_season']['value']} vs {season})")
        if soil_type and intel["in_catalog"]:
            soil_text = intel["soil_requirements"]["value"].casefold()
            if any(tok in soil_text for tok in normalize_crop_token(soil_type).split() if len(tok) > 2):
                fit_notes.append("Soil broadly matches")
            else:
                fit_notes.append("Verify local soil texture")
        irr_score, irr_note, _ = score_irrigation_compatibility(
            irrigation_facilities,
            water_availability,
            intel["water_requirements"].get("level") or "",
            cat,
        )
        if irr_note:
            fit_notes.append(irr_note)

        if not intel["in_catalog"]:
            unavailable_notices.append(f"'{raw_name}' is not in the connected 55-crop reference catalog; fields are marked unavailable rather than estimated.")
        elif expected_revenue["status"] == "unavailable":
            unavailable_notices.append(f"{canonical_name}: revenue/profit is hidden until a verified mandi rate is supplied.")

        rows.append({
            "crop_id": intel["crop_id"],
            "crop_name": canonical_name,
            "in_catalog": intel["in_catalog"],
            "suitable_season": intel["suitable_season"],
            "growing_duration": intel["expected_growing_duration"],
            "expected_yield": intel["expected_yield_per_acre"],
            "water_consumption": intel["water_requirements"],
            "irrigation_requirements": intel["irrigation_requirements"],
            "labour_requirements": intel["labour_requirements"],
            "cultivation_difficulty": intel["cultivation_difficulty"],
            "investment_estimate": {
                **intel["estimated_investment"],
                "total_for_acres": total_investment,
                "farm_acres": farm_acres,
            },
            "expected_market_price": intel["expected_market_price"],
            "expected_revenue_estimate": expected_revenue,
            "potential_profit_estimate": potential_profit,
            "market_demand": intel["market_demand"],
            "agricultural_risks": intel["common_risks"],
            "farm_fit_notes": fit_notes,
            "irrigation_fit_score": irr_score,
        })

    return {
        "crops": rows,
        "farm_acres": farm_acres,
        "unavailable_notices": list(dict.fromkeys(unavailable_notices)),
        "disclaimer": (
            "Yields and 2018-19 cultivation costs are historical planning references, not guarantees. "
            "Revenue and profit figures are calculated only when verified mandi prices and compatible yield/cost data exist."
        ),
    }
