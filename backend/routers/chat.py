import json
import os
import re
from typing import Any, Dict, List, Literal, Optional

import httpx
from fastapi import APIRouter
from pydantic import BaseModel, Field

from config import (
    GEMINI_API_KEY,
    GEMINI_MODEL,
    HF_TOKEN,
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
    get_hf_headers,
)
from routers.crop_knowledge import CROP_GUIDES
from routers.market import get_budget_market_reference

router = APIRouter(prefix="/api/chat", tags=["chat"])

# Load full 55-crop catalog for deep agronomy Q&A
_CATALOG_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "crop_catalog.json")
try:
    with open(_CATALOG_PATH, "r", encoding="utf-8") as _f:
        _CROP_CATALOG: List[Dict[str, Any]] = json.load(_f)
except Exception:
    _CROP_CATALOG = []

# APMC Mandi / MSP Reference Prices (₹/quintal) across 55 Indian crops
MARKET_BENCHMARKS: Dict[str, Dict[str, Any]] = {
    "wheat": {"price": 2425, "msp": 2275, "mandi": "Nashik APMC"},
    "rice": {"price": 2320, "msp": 2300, "mandi": "Gondia APMC"},
    "maize": {"price": 2180, "msp": 2090, "mandi": "Malegaon Mandi"},
    "soybean": {"price": 4892, "msp": 4892, "mandi": "Latur APMC"},
    "cotton": {"price": 7121, "msp": 7121, "mandi": "Jalgaon Cotton Yard"},
    "sugarcane": {"price": 340, "msp": 340, "mandi": "Sahakari Sakhar Karkhana"},
    "chickpea": {"price": 5440, "msp": 5440, "mandi": "Akola Grain Mandi"},
    "pigeon_pea": {"price": 7550, "msp": 7550, "mandi": "Gulbarga Tur Mandi"},
    "groundnut": {"price": 6783, "msp": 6783, "mandi": "Rajkot APMC"},
    "mustard": {"price": 5650, "msp": 5650, "mandi": "Bharatpur Mandi"},
    "black_gram": {"price": 7400, "msp": 7400, "mandi": "Latur APMC"},
    "lentil": {"price": 6700, "msp": 6700, "mandi": "Katni Pulse Yard"},
    "finger_millet": {"price": 4290, "msp": 4290, "mandi": "Mandya Ragi Market"},
    "sorghum": {"price": 3371, "msp": 3371, "mandi": "Solapur APMC"},
    "pearl_millet": {"price": 2625, "msp": 2625, "mandi": "Jaipur Mandi"},
    "barley": {"price": 1920, "msp": 1850, "mandi": "Alwar Grain Yard"},
    "sesame": {"price": 9267, "msp": 9267, "mandi": "Unjha APMC"},
    "jute": {"price": 5050, "msp": 5050, "mandi": "Nadia Jute Market"},
    "tomato": {"price": 2200, "msp": None, "mandi": "Pimpalgaon APMC"},
    "onion": {"price": 2650, "msp": None, "mandi": "Lasalgaon Onion Mandi"},
    "potato": {"price": 1680, "msp": None, "mandi": "Agra Potato Yard"},
    "green_chilli": {"price": 6200, "msp": None, "mandi": "Nagpur Vegetable Yard"},
    "brinjal": {"price": 1850, "msp": None, "mandi": "Nashik Fruit & Veg Yard"},
    "cabbage": {"price": 1400, "msp": None, "mandi": "Pune Gultekdi Mandi"},
    "cauliflower": {"price": 1950, "msp": None, "mandi": "Pune Gultekdi Mandi"},
    "okra": {"price": 3200, "msp": None, "mandi": "Mumbai Vashi APMC"},
    "garlic": {"price": 12500, "msp": None, "mandi": "Mandsaur Garlic Mandi"},
    "cucumber": {"price": 1750, "msp": None, "mandi": "Nashik APMC"},
    "spinach": {"price": 1600, "msp": None, "mandi": "Local Subji Mandi"},
    "green_peas": {"price": 4200, "msp": None, "mandi": "Jabalpur Pea Market"},
    "bottle_gourd": {"price": 1500, "msp": None, "mandi": "Sinnar Subji Yard"},
    "bitter_gourd": {"price": 3800, "msp": None, "mandi": "Pune Market Yard"},
    "capsicum": {"price": 4800, "msp": None, "mandi": "Narayangaon Veg Market"},
    "mango": {"price": 5200, "msp": None, "mandi": "Ratnagiri Mango Yard"},
    "banana": {"price": 1850, "msp": None, "mandi": "Jalgaon Banana Mandi"},
    "pomegranate": {"price": 8900, "msp": None, "mandi": "Sangola Anar Mandi"},
    "grapes": {"price": 6200, "msp": None, "mandi": "Nashik Grape Yard"},
    "watermelon": {"price": 1200, "msp": None, "mandi": "Solapur Market"},
    "guava": {"price": 2900, "msp": None, "mandi": "Rahata Fruit Mandi"},
    "papaya": {"price": 1750, "msp": None, "mandi": "Nandurbar Mandi"},
    "citrus_orange": {"price": 4400, "msp": None, "mandi": "Nagpur Orange Market"},
    "custard_apple": {"price": 4800, "msp": None, "mandi": "Saswad Sitaphal Yard"},
    "dragon_fruit": {"price": 14000, "msp": None, "mandi": "Kutch Horticulture Hub"},
    "apple": {"price": 9200, "msp": None, "mandi": "Shimla Dhalli Mandi"},
    "coconut": {"price": 3200, "msp": None, "mandi": "Tiptur Coconut Market"},
    "cashew": {"price": 12800, "msp": None, "mandi": "Vengurla Cashew Hub"},
    "ginger": {"price": 7400, "msp": None, "mandi": "Wayanad Ginger Yard"},
    "cardamom": {"price": 195000, "msp": None, "mandi": "Spices Board Bodinayakanur"},
    "black_pepper": {"price": 58000, "msp": None, "mandi": "Kochi Pepper Exchange"},
    "cumin": {"price": 28400, "msp": None, "mandi": "Unjha Cumin Capital"},
    "coriander": {"price": 8100, "msp": None, "mandi": "Ramganj Mandi"},
    "turmeric": {"price": 13500, "msp": None, "mandi": "Sangli Turmeric Mandi"},
    "tea": {"price": 18000, "msp": None, "mandi": "Kolkata Tea Auction"},
    "coffee": {"price": 32000, "msp": None, "mandi": "Coffee Board Kushalnagar"},
}

# Common English / Hindi / Marathi crop aliases
CROP_ALIASES: Dict[str, str] = {
    "kanda": "onion", "pyaz": "onion", "pyaaz": "onion", "कांदा": "onion", "प्याज": "onion",
    "tamatar": "tomato", "टोमॅटो": "tomato", "टमाटर": "tomato",
    "baingan": "brinjal", "vangi": "brinjal", "eggplant": "brinjal", "वांगी": "brinjal", "बैंगन": "brinjal",
    "mirchi": "green_chilli", "chilli": "green_chilli", "chili": "green_chilli", "मिरची": "green_chilli", "मिर्च": "green_chilli",
    "shimla mirch": "capsicum", "bell pepper": "capsicum", "ढोबळी मिरची": "capsicum", "शिमला मिर्च": "capsicum",
    "kakdi": "cucumber", "kheera": "cucumber", "काकडी": "cucumber", "खीरा": "cucumber",
    "gehu": "wheat", "gahu": "wheat", "गहू": "wheat", "गेहूं": "wheat",
    "dhan": "rice", "paddy": "rice", "chawal": "rice", "भात": "rice", "धान": "rice", "चावल": "rice",
    "makka": "maize", "corn": "maize", "मका": "maize", "मक्का": "maize",
    "kapas": "cotton", "कापूस": "cotton", "कपास": "cotton",
    "oos": "sugarcane", "ganna": "sugarcane", "ऊस": "sugarcane", "गन्ना": "sugarcane",
    "chana": "chickpea", "gram": "chickpea", "हरभरा": "chickpea", "चना": "chickpea",
    "tur": "pigeon_pea", "toor": "pigeon_pea", "arhar": "pigeon_pea", "तूर": "pigeon_pea", "अरहर": "pigeon_pea",
    "bhuimug": "groundnut", "moongfali": "groundnut", "peanut": "groundnut", "भुईमूग": "groundnut", "मूंगफली": "groundnut",
    "batata": "potato", "aloo": "potato", "बटाटा": "potato", "आलू": "potato",
    "lasun": "garlic", "lehsun": "garlic", "लसूण": "garlic", "लहसुन": "garlic",
    "bhendi": "okra", "bhindi": "okra", "भेंडी": "okra", "भिंडी": "okra",
    "aam": "mango", "amba": "mango", "आंबा": "mango", "आम": "mango",
    "kele": "banana", "kela": "banana", "केळी": "banana", "केला": "banana",
    "draksha": "grapes", "angoor": "grapes", "द्राक्षे": "grapes", "अंगूर": "grapes",
    "dalimb": "pomegranate", "anar": "pomegranate", "डाळिंब": "pomegranate", "अनार": "pomegranate",
    "papai": "papaya", "papita": "papaya", "पपई": "papaya", "पपीता": "papaya",
    "santra": "citrus_orange", "orange": "citrus_orange", "संत्रा": "citrus_orange", "संतरा": "citrus_orange",
    "halad": "turmeric", "haldi": "turmeric", "हळद": "turmeric", "हल्दी": "turmeric",
    "ale": "ginger", "adrak": "ginger", "आले": "ginger", "अदरक": "ginger",
    "soyabean": "soybean", "सोयाबीन": "soybean",
}

SCHEMES_KNOWLEDGE = (
    "Key Indian Farmer Schemes:\n"
    "1. PM-KISAN: ₹6,000/year direct income support in 3 equal installments of ₹2,000 to eligible landholding farmer families (pmkisan.gov.in).\n"
    "2. PMFBY (Pradhan Mantri Fasal Bima Yojana): Crop insurance against natural calamities, pests, and diseases at low farmer premium (2% Kharif, 1.5% Rabi, 5% commercial/horticultural crops; pmfby.gov.in).\n"
    "3. KCC (Kisan Credit Card): Short-term crop & working-capital credit at subsidized 4% effective interest on timely repayment.\n"
    "4. PMKSY (Per Drop More Crop): 45%–55% subsidy on drip and sprinkler micro-irrigation systems.\n"
    "5. Soil Health Card: Free soil NPK + pH + micronutrient testing and crop-wise fertilizer recommendations.\n"
    "6. e-NAM (National Agriculture Market): Online pan-India mandi portal for transparent competitive bidding."
)


class ConversationTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatMessage(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    language: Literal["English", "Marathi", "Hindi", "auto"] = "English"
    history: List[ConversationTurn] = Field(default_factory=list, max_length=12)
    farmer: Optional[Dict[str, Any]] = None
    weather: Optional[Dict[str, Any]] = None
    model: Optional[str] = None


def _find_crop_in_catalog(query: str, profile_crop: str = "") -> Optional[Dict[str, Any]]:
    q = query.lower()
    # 1. Check explicit aliases first (word-boundary matched)
    for alias, cid in CROP_ALIASES.items():
        if re.search(rf"(?:^|\b|\s){re.escape(alias)}(?:$|\b|\s|s)", q):
            match = next((c for c in _CROP_CATALOG if c.get("id") == cid), None)
            if match:
                return match
    # 2. Check catalog crop names & IDs with word boundaries (prevents "rice" matching inside "price")
    for c in _CROP_CATALOG:
        cid = c.get("id", "").lower()
        cname = c.get("name", "").lower()
        base_name = re.sub(r"\s*\(.*?\)", "", cname).strip()
        local = c.get("local_names", "").lower()
        candidates = [cid, cid.replace("_", " "), cname, base_name]
        candidates.extend(part.strip() for part in local.split(",") if len(part.strip()) > 2)
        if any(cand and re.search(rf"(?:^|\b|\s){re.escape(cand)}(?:$|\b|\s|s)", q) for cand in candidates):
            return c
    # 3. Fallback to farmer's registered crop if question mentions "my crop"
    if profile_crop and any(w in q for w in ["my crop", "this crop", "माझे पीक", "मेरी फसल"]):
        return next((c for c in _CROP_CATALOG if c.get("name", "").lower() == profile_crop.lower() or c.get("id", "").lower() == profile_crop.lower()), None)
    return None


async def _get_crop_price_info(crop: Optional[Dict[str, Any]], farmer: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not crop:
        return None
    cid = crop.get("id", "")
    cname = crop.get("name", cid.title())
    state = (farmer or {}).get("state") or "Maharashtra"
    district = (farmer or {}).get("district")
    # Try live Agmarknet data first if configured
    try:
        live = await get_budget_market_reference(commodity=cname, state=state, district=district)
        if live and live.get("configured") and live.get("records"):
            rec = live["records"][0]
            modal = rec.get("modal_price") or live.get("median_modal_price")
            if modal:
                return {
                    "crop": cname,
                    "price_quintal": int(round(float(modal))),
                    "price_kg": round(float(modal) / 100.0, 2),
                    "mandi": rec.get("market") or district or state,
                    "msp": MARKET_BENCHMARKS.get(cid, {}).get("msp"),
                    "live": True,
                    "date": rec.get("arrival_date"),
                    "tips": crop.get("market_tips", ""),
                }
    except Exception:
        pass

    return None


def _extract_pests(crop: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = crop.get("pest_disease")
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        items = []
        for key in ("major_pests", "major_diseases", "pests", "diseases"):
            val = raw.get(key)
            if isinstance(val, list):
                items.extend(val)
        return items
    return []


def _format_catalog_context(crop: Dict[str, Any]) -> str:
    soil = crop.get("soil", {})
    sow = crop.get("sowing", {})
    water = crop.get("water", {})
    fert = crop.get("fertilizer", {})
    harv = crop.get("harvesting", {})
    stor = crop.get("storage", {})
    pests = "; ".join(f"{p.get('name')}: {p.get('control')}" for p in _extract_pests(crop)[:3] if isinstance(p, dict))
    return (
        f"Crop: {crop.get('name')} ({crop.get('local_names', '')}) | Season: {crop.get('season')} | Duration: {crop.get('duration')}\n"
        f"Soil: {soil.get('type', '')} (pH {soil.get('ph', '')})\n"
        f"Sowing: {sow.get('time', '')}; Seed rate: {sow.get('seed_rate', '')}; Spacing: {sow.get('spacing', '')}\n"
        f"Water: {crop.get('water_need', '')}; Method: {water.get('irrigation_method', '')}; Critical stages: {', '.join(water.get('critical_stages', []))}\n"
        f"Fertilizer: NPK {fert.get('npk', '')}; {fert.get('schedule', '')}\n"
        f"Pests/Diseases: {pests}\n"
        f"Harvest: {harv.get('indicators', '')}; Expected yield: {harv.get('expected_yield', '')}\n"
        f"Storage: {stor.get('curing_drying', '')}; Shelf life: {stor.get('shelf_life', '')}\n"
        f"Market tips: {crop.get('market_tips', '')}"
    )


def _farmer_context(farmer: Optional[Dict[str, Any]]) -> str:
    if not farmer:
        return "Farmer profile: not provided."
    allowed = ("state", "district", "village", "farmArea", "soilType", "waterAvailability", "water", "currentCrop", "season", "language")
    details = [f"{key}: {farmer[key]}" for key in allowed if farmer.get(key)]
    return "Farmer profile: " + ("; ".join(details) if details else "not provided")


def _offline_answer(
    message: str,
    farmer: Optional[Dict[str, Any]],
    weather: Optional[Dict[str, Any]],
    language: str = "English",
    matched_crop: Optional[Dict[str, Any]] = None,
    price_info: Optional[Dict[str, Any]] = None,
) -> dict:
    text = message.lower()
    lang = language if language in {"English", "Marathi", "Hindi"} else "English"

    # 1. Weather queries
    if re.search(r"weather|rain|forecast|climate|हवामान|पाऊस|मौसम|बारिश", text):
        if weather and weather.get("current"):
            current = weather["current"]
            today = (weather.get("forecast") or [{}])[0]
            if lang == "Marathi":
                content = f"{weather.get('location', 'तुमचे शेत')}: {current.get('condition', '')}, तापमान {current.get('temperature', '—')}°C, आर्द्रता {current.get('humidity', '—')}%. आज पावसाची शक्यता {today.get('rain', '—')}%."
            elif lang == "Hindi":
                content = f"{weather.get('location', 'आपका खेत')}: {current.get('condition', '')}, तापमान {current.get('temperature', '—')}°C, नमी {current.get('humidity', '—')}%। आज बारिश की संभावना {today.get('rain', '—')}%।"
            else:
                content = f"{weather.get('location', 'Your farm')}: {current.get('condition', '')}, {current.get('temperature', '—')}°C now, humidity {current.get('humidity', '—')}%. Rain probability today: {today.get('rain', '—')}%."
            return {"type": "weather", "content": content}
        return {"type": "weather", "content": "Add your village or district in your profile to get live local weather and spray-window alerts."}

    # 2. Market Price / Rate queries (e.g. "price of onion", "tomato rate", "wheat msp")
    if re.search(r"price|rate|cost|market|sell|mandi|msp|भाव|दाम|बाजार|मंडी|दर", text) and price_info:
        p = price_info
        msp_note = f" (MSP: ₹{p['msp']:,}/quintal)" if p.get("msp") else ""
        src_note = f"Live Agmarknet ({p['date']})" if p.get("live") else f"APMC Reference ({p['mandi']})"
        if lang == "Marathi":
            content = (
                f"**{p['crop']} बाजारभाव ({src_note}):**\n"
                f"• अंदाजे दर: **₹{p['price_quintal']:,} प्रति क्विंटल** (सुमारे **₹{p['price_kg']}/किलो**){msp_note}\n"
                f"• विक्री सल्ला: {p['tips']}"
            )
        elif lang == "Hindi":
            content = (
                f"**{p['crop']} मंडी भाव ({src_note}):**\n"
                f"• अनुमानित भाव: **₹{p['price_quintal']:,} प्रति क्विंटल** (लगभग **₹{p['price_kg']}/किलो**){msp_note}\n"
                f"• बिक्री सलाह: {p['tips']}"
            )
        else:
            content = (
                f"**{p['crop']} Market Price ({src_note}):**\n"
                f"• Rate: **₹{p['price_quintal']:,} per quintal** (~**₹{p['price_kg']}/kg**){msp_note}\n"
                f"• Market Tip: {p['tips']}"
            )
        return {"type": "market", "content": content}

    # 3. Crop-specific agronomy questions
    if matched_crop:
        c = matched_crop
        cname = c.get("name", "Crop")
        if re.search(r"fertilizer|npk|urea|dap|nutrient|manure|खत|खाद", text):
            fert = c.get("fertilizer", {})
            return {
                "type": "crop",
                "content": f"**{cname} Fertilizer Guide:**\n• NPK Dose: {fert.get('npk', 'Follow soil test')}\n• Organic: {fert.get('organic', 'FYM/compost')}\n• Schedule: {fert.get('schedule', '')}",
            }
        if re.search(r"water|irrigat|drip|moisture|पाणी|सिंचाई", text):
            w = c.get("water", {})
            return {
                "type": "crop",
                "content": f"**{cname} Irrigation Guide:**\n• Water Need: {c.get('water_need', '')}\n• Method: {w.get('irrigation_method', '')}\n• Critical Stages: {', '.join(w.get('critical_stages', []))}",
            }
        if re.search(r"soil|ph|land|माती|मिट्टी", text):
            s = c.get("soil", {})
            return {
                "type": "crop",
                "content": f"**{cname} Soil & Land Preparation:**\n• Best Soil: {s.get('type', '')}\n• Ideal pH: {s.get('ph', '')}\n• Preparation: {s.get('preparation', '')}",
            }
        if re.search(r"sow|plant|seed|variety|varieties|spacing|पेरणी|बुवाई|बियाणे|बीज", text):
            sow = c.get("sowing", {})
            vars_list = ", ".join(c.get("varieties", [])[:5])
            return {
                "type": "crop",
                "content": f"**{cname} Sowing & Varieties:**\n• Sowing Time: {sow.get('time', '')}\n• Seed Rate: {sow.get('seed_rate', '')}\n• Spacing: {sow.get('spacing', '')}\n• Popular Varieties: {vars_list}",
            }
        if re.search(r"disease|pest|insect|blight|wilt|mildew|spot|curl|spray|रोग|किड|बीमारी|कीड़ा", text):
            pests = [p for p in _extract_pests(c) if isinstance(p, dict)]
            lines = "\n".join(f"• **{p.get('name')}**: {p.get('symptoms', '')} — *Control:* {p.get('control', '')}" for p in pests[:3])
            return {"type": "disease", "content": f"**{cname} Pest & Disease Management:**\n{lines}" if lines else f"Share {cname} leaf/plant symptoms for targeted pest and disease advice."}
        if re.search(r"harvest|yield|stor|shelf|कापणी|कटाई|उत्पादन", text):
            h = c.get("harvesting", {})
            st = c.get("storage", {})
            return {
                "type": "crop",
                "content": f"**{cname} Harvest & Storage:**\n• Maturity Signs: {h.get('indicators', '')}\n• Expected Yield: {h.get('expected_yield', '')}\n• Curing & Storage: {st.get('curing_drying', '')} ({st.get('shelf_life', '')})",
            }
        # General overview for that crop
        return {
            "type": "crop",
            "content": (
                f"**{cname} ({c.get('local_names', '')}) Complete Guide:**\n"
                f"• Season & Duration: {c.get('season', '')} | {c.get('duration', '')}\n"
                f"• Soil: {c.get('soil', {}).get('type', '')} (pH {c.get('soil', {}).get('ph', '')})\n"
                f"• Sowing: {c.get('sowing', {}).get('time', '')}\n"
                f"• Fertilizer: {c.get('fertilizer', {}).get('npk', '')}\n"
                f"• Expected Yield: {c.get('harvesting', {}).get('expected_yield', '')}"
            ),
        }

    # 4. Government Schemes
    if re.search(r"scheme|subsidy|government|pm.?kisan|pmfby|kcc|loan|योजना|अनुदान|सब्सिडी|कर्ज", text):
        return {"type": "text", "content": SCHEMES_KNOWLEDGE}

    # 5. General fallback
    return {
        "type": "text",
        "content": (
            "I can answer questions on all 55 Indian crops (Onion, Tomato, Wheat, Rice, Soybean, Cotton, Mango, Grapes, etc.), "
            "mandi prices & MSP, fertilizers, irrigation, pest/disease control, weather, and government schemes (PM-KISAN, PMFBY, KCC). "
            "Try asking: *'Price of onion'*, *'Fertilizer for tomato'*, or *'How to control brinjal pests'*."
        ),
    }


@router.get("/status")
async def chat_engine_status():
    """Check availability of Ollama, Gemini, and HuggingFace models."""
    ollama_online = False
    ollama_models = []
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            res = await client.get(f"{OLLAMA_BASE_URL}/api/tags")
            if res.status_code == 200:
                ollama_online = True
                data = res.json()
                ollama_models = [m.get("name") for m in data.get("models", [])]
    except Exception:
        ollama_online = False

    return {
        "ollama": {"available": ollama_online, "url": OLLAMA_BASE_URL, "default_model": OLLAMA_MODEL, "models": ollama_models},
        "gemini": {"configured": bool(GEMINI_API_KEY), "model": GEMINI_MODEL if GEMINI_API_KEY else None},
        "huggingface": {"configured": bool(HF_TOKEN)},
        "active_primary_llm": "ollama" if ollama_online else ("gemini" if GEMINI_API_KEY else ("huggingface" if HF_TOKEN else "agrotech_knowledge_engine")),
    }


@router.post("")
async def chat_endpoint(payload: ChatMessage):
    """
    Multilingual farm assistant backed by LLM + live Agmarknet/crop_catalog knowledge retrieval.
    """
    query = payload.message
    profile_crop = str((payload.farmer or {}).get("currentCrop", ""))
    matched_crop = _find_crop_in_catalog(query, profile_crop)
    price_info = await _get_crop_price_info(matched_crop, payload.farmer)

    context_parts = []
    if matched_crop:
        context_parts.append(_format_catalog_context(matched_crop))
    if price_info:
        context_parts.append(
            f"Market Price Reference for {price_info['crop']}: ₹{price_info['price_quintal']}/quintal (₹{price_info['price_kg']}/kg) at {price_info['mandi']}"
            + (f", MSP ₹{price_info['msp']}/quintal" if price_info.get("msp") else "")
        )
    if re.search(r"scheme|subsidy|government|pm.?kisan|pmfby|kcc|loan|योजना|अनुदान", query.lower()):
        context_parts.append(SCHEMES_KNOWLEDGE)

    crop_reference = "\n\n".join(context_parts) or "Use standard Indian agronomic best practices."
    language_names = {"English": "English", "Marathi": "Marathi", "Hindi": "Hindi", "auto": "the language used in the farmer's question"}
    response_language = language_names.get(payload.language, "English")
    system = (
        "You are AgroTech AI, a practical, accurate farming assistant for Indian farmers. "
        f"Always answer in {response_language}. Give a direct, clear answer first, using local units (kg, quintal, acre, litre). "
        "NEVER say 'I am an AI' or 'I do not have access to real-time data' or refuse a farming question. "
        "Always use the verified crop, market price, and scheme data provided below to answer.\n\n"
        f"{crop_reference}"
    )

    # Return verified live/APMC market price directly so LLMs never refuse price queries
    if price_info and re.search(r"price|rate|cost|market|sell|mandi|msp|भाव|दाम|बाजार|मंडी|दर", query.lower()):
        res = _offline_answer(payload.message, payload.farmer, payload.weather, payload.language, matched_crop, price_info)
        res["source"] = "agmarknet-live" if price_info.get("live") else "agrotech-market-engine"
        res["model"] = "market-price-engine"
        return res

    live_weather = f"\nLive weather for farmer's location: {payload.weather}" if payload.weather else ""
    farmer_info = _farmer_context(payload.farmer)
    target_ollama_model = payload.model or OLLAMA_MODEL

    # 1. Primary: Local Ollama LLM Engine
    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            ollama_res = await client.post(
                f"{OLLAMA_BASE_URL}/api/chat",
                json={
                    "model": target_ollama_model,
                    "messages": [
                        {"role": "system", "content": system},
                        *[turn.model_dump() for turn in payload.history[-10:]],
                        {"role": "user", "content": f"{farmer_info}{live_weather}\n\nFarmer question: {payload.message}"},
                    ],
                    "stream": False,
                    "options": {"temperature": 0.4, "top_p": 0.9},
                },
            )
            if ollama_res.status_code == 200:
                content = ollama_res.json().get("message", {}).get("content", "").strip()
                if content and not re.search(r"as an ai|do not have access to real-time|cannot provide the current price", content.lower()):
                    return {"type": "text", "content": content, "source": "ollama", "model": target_ollama_model}
    except Exception:
        pass

    # 2. Secondary: Google Gemini API
    if GEMINI_API_KEY:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
            history_text = "\n".join(f"{turn.role}: {turn.content}" for turn in payload.history[-10:])
            full_prompt = f"{system}\n\n{farmer_info}{live_weather}\n\nRecent conversation:\n{history_text}\n\nFarmer's question: {payload.message}"
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(url, headers={"x-goog-api-key": GEMINI_API_KEY}, json={"contents": [{"parts": [{"text": full_prompt}]}]})
            if response.status_code == 200:
                parts = response.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
                answer = "\n".join(part.get("text", "") for part in parts if part.get("text"))
                if answer.strip():
                    return {"type": "text", "content": answer.strip(), "source": "gemini", "model": GEMINI_MODEL}
        except Exception:
            pass

    # 3. Tertiary: Hugging Face Inference API
    if HF_TOKEN:
        try:
            hf_model = "Qwen/Qwen2.5-7B-Instruct"
            url = f"https://api-inference.huggingface.co/models/{hf_model}/v1/chat/completions"
            headers = get_hf_headers()
            payload_data = {
                "model": hf_model,
                "messages": [
                    {"role": "system", "content": system},
                    *[turn.model_dump() for turn in payload.history[-10:]],
                    {"role": "user", "content": f"{farmer_info}{live_weather}\n\nFarmer's question: {payload.message}"},
                ],
                "max_tokens": 600,
                "temperature": 0.3,
            }
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(url, headers=headers, json=payload_data)
            if response.status_code == 200:
                answer = response.json()["choices"][0]["message"]["content"]
                if answer.strip():
                    return {"type": "text", "content": answer.strip(), "source": "huggingface", "model": hf_model}
        except Exception:
            pass

    # 4. Quaternary: Built-in Agronomic & Market Knowledge Engine
    result = _offline_answer(payload.message, payload.farmer, payload.weather, payload.language, matched_crop, price_info)
    result["source"] = "agrotech-knowledge-engine"
    result["model"] = "crop-market-expert"
    return result
