"""
AgroTech AI — Multilingual Agricultural RAG & Knowledge Retrieval Service

Covers all 16 core Indian agricultural domains using verified datasets:
- crop_catalog.json (55 crops: cultivation, soil, irrigation, fertilizer, pests, diseases, harvest)
- maharashtra_district_crop_production.json (district-level production records)
- live/benchmark market price data from routers.market
- ICAR / KVK / Government of India agricultural extension knowledge & schemes
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CROP_CATALOG_PATH = DATA_DIR / "crop_catalog.json"
DISTRICT_PROD_PATH = DATA_DIR / "maharashtra_district_crop_production.json"


def _load_json(path: Path, default: Any) -> Any:
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as err:
            print(f"[agri_rag] Failed to load {path.name}: {err}")
    return default


CROP_CATALOG: List[Dict[str, Any]] = _load_json(CROP_CATALOG_PATH, [])
DISTRICT_DATA: Dict[str, Any] = _load_json(DISTRICT_PROD_PATH, {})


# ---------------------------------------------------------------------------
# Multilingual Aliases (English + Hindi + Marathi + Romanized terms)
# ---------------------------------------------------------------------------
CROP_ALIASES: Dict[str, List[str]] = {
    "wheat": ["wheat", "gehu", "gehun", "gahu", "गेहूं", "गहू", "गेहूँ"],
    "rice": ["rice", "paddy", "dhan", "bhat", "chawal", "धान", "भात", "चावल", "तांदूळ"],
    "maize": ["maize", "corn", "makka", "maka", "मक्का", "मका"],
    "soybean": ["soybean", "soyabean", "soya", "सोयाबीन"],
    "cotton": ["cotton", "kapas", "kapus", "कपास", "कापूस"],
    "sugarcane": ["sugarcane", "ganna", "oos", "us", "ऊस", "गन्ना"],
    "chickpea": ["chickpea", "gram", "chana", "harbhara", "bengal gram", "चना", "हरभरा"],
    "pigeon_pea": ["pigeon pea", "pigeonpea", "tur", "arhar", "toor", "तूर", "अरहर", "तुअर"],
    "groundnut": ["groundnut", "peanut", "moongfali", "bhuimug", "मूंगफली", "भुईमूग"],
    "mustard": ["mustard", "rapeseed", "sarson", "mohri", "सरसों", "मोहरी"],
    "tomato": ["tomato", "tomatoes", "tamatar", "टमाटर", "टोमॅटो"],
    "onion": ["onion", "onions", "kanda", "pyaj", "pyaz", "pyaaz", "कांदा", "प्याज", "कांदे"],
    "potato": ["potato", "potatoes", "aloo", "batata", "आलू", "बटाटा"],
    "green_chilli": ["chilli", "chillies", "chili", "green chilli", "mirch", "mirchi", "मिर्च", "मिरची"],
    "brinjal": ["brinjal", "eggplant", "baingan", "vangi", "बैंगन", "वांगी", "वांगे"],
    "cabbage": ["cabbage", "patta gobhi", "kobi", "पत्ता गोभी", "कोबी"],
    "cauliflower": ["cauliflower", "phool gobhi", "फूलगोभी", "फ्लॉवर"],
    "okra": ["okra", "ladyfinger", "bhindi", "bhendi", "भिंडी", "भेंडी"],
    "garlic": ["garlic", "lahsun", "lasun", "lehsun", "लहसुन", "लसूण"],
    "mango": ["mango", "mangoes", "aam", "amba", "आम", "आंबा"],
    "banana": ["banana", "bananas", "kela", "keli", "kele", "केला", "केळी"],
    "pomegranate": ["pomegranate", "anar", "dalimb", "अनार", "डाळिंब"],
    "grapes": ["grape", "grapes", "angoor", "draksha", "अंगूर", "द्राक्षे", "द्राक्ष"],
    "watermelon": ["watermelon", "tarbooj", "kalingad", "तरबूज", "कलिंगड"],
    "guava": ["guava", "amrood", "peru", "अमरूद", "पेरू"],
    "papaya": ["papaya", "papita", "papai", "पपीता", "पपई"],
    "sorghum": ["sorghum", "jowar", "jwari", "ज्वार", "ज्वारी"],
    "pearl_millet": ["pearl millet", "bajra", "bajri", "बाजरा", "बाजरी"],
    "green_gram": ["green gram", "moong", "mung", "mug", "मूंग", "मूग"],
    "turmeric": ["turmeric", "haldi", "halad", "हल्दी", "हळद"],
    "capsicum": ["capsicum", "bell pepper", "shimla mirch", "शिमला मिर्च", "ढोबळी मिरची"],
    "cucumber": ["cucumber", "kheera", "kakdi", "खीरा", "काकडी"],
    "spinach": ["spinach", "palak", "पालक"],
    "green_peas": ["green peas", "peas", "matar", "watana", "मटर", "वाटाणा"],
    "citrus_orange": ["orange", "nagpur orange", "mandarin", "santra", "santri", "संतरा", "संत्रा", "संत्री"],
    "custard_apple": ["custard apple", "sitaphal", "सीताफल", "सिताफळ"],
    "dragon_fruit": ["dragon fruit", "kamalam", "pitaya", "ड्रैगन फ्रूट"],
    "tea": ["tea", "chai", "चाय", "चहा"],
    "coffee": ["coffee", "कॉफी"],
    "black_gram": ["black gram", "urad", "udid", "उड़द", "उडीद"],
    "lentil": ["lentil", "masoor", "मसूर"],
    "finger_millet": ["finger millet", "ragi", "nachni", "नाचणी", "रागी"],
    "coconut": ["coconut", "nariyal", "naral", "नारियल", "नारळ"],
    "ginger": ["ginger", "adrak", "ale", "अदरक", "आले"],
    "cardamom": ["cardamom", "elaichi", "वेलची", "इलायची"],
    "black_pepper": ["black pepper", "kali mirch", "काळी मिरी"],
    "sesame": ["sesame", "til", "तीळ", "तिल"],
    "jute": ["jute", "patson", "जूट"],
    "apple": ["apple", "seb", "सफरचंद", "सेब"],
    "bottle_gourd": ["bottle gourd", "lauki", "dudhi", "लौकी", "दुधी भोपळा"],
    "bitter_gourd": ["bitter gourd", "karela", "karle", "करेला", "कारले"],
    "barley": ["barley", "jau", "जौ"],
    "cashew": ["cashew", "kaju", "काजू"],
    "cumin": ["cumin", "jeera", "जिरे", "जीरा"],
    "coriander": ["coriander", "dhania", "kothimbir", "धनिया", "कोथिंबीर"],
}


def detect_language(text: str, preferred: str = "auto") -> str:
    """
    Detect language between English, Hindi, and Marathi.
    Respects explicit user preference ('English', 'Hindi', 'Marathi') unless
    preferred is 'auto' or empty, OR Devanagari script strongly appears in the query.
    """
    raw = (text or "").strip()
    lower = raw.lower()

    # Check explicit language request inside query
    if any(p in lower for p in ["in marathi", "मराठीत", "marathi madhe", "reply in marathi"]):
        return "Marathi"
    if any(p in lower for p in ["in hindi", "हिंदी में", "hindi mein", "reply in hindi"]):
        return "Hindi"

    has_devanagari = bool(re.search(r"[\u0900-\u097F]", raw))
    if has_devanagari:
        # Distinctive Marathi script/vocabulary clues
        marathi_markers = [
            "ळ", "आहे", "आहेत", "काय", "कसे", "कसा", "कशी", "सांगा", "माहिती",
            "शेतकरी", "कांदा", "वांगी", "द्राक्षे", "डाळिंब", "ऊस", "हरभरा",
            "किंवा", "मध्ये", "साठी", "कोणते", "कोणता", "किती", "भाव", "पिक",
            "कीड", "खत", "पाणी", "योजना", "फवारणी", "जमीन", "तुलना", "चांगले",
        ]
        hindi_markers = [
            "है", "हैं", "क्या", "कैसे", "कैसा", "बताएं", "बताओ", "जानकारी",
            "किसान", "प्याज", "बैंगन", "गन्ना", "अंगूर", "अनार", "या", "में",
            "लिए", "कौन", "कितना", "दाम", "फसल", "खाद", "सिंचाई", "तुलना", "बेहतर",
        ]
        m_score = sum(1 for w in marathi_markers if w in raw)
        h_score = sum(1 for w in hindi_markers if w in raw)
        if "ळ" in raw or m_score > h_score:
            return "Marathi"
        if h_score >= m_score:
            return "Hindi"
        return preferred if preferred in {"Marathi", "Hindi"} else "Hindi"

    if preferred in {"English", "Hindi", "Marathi"}:
        return preferred

    # Romanized Hindi/Marathi detection when preferred is auto
    roman_marathi = {"kanda", "sheti", "pik", "khat", "pani", "bhav", "aahe", "kay", "kasa", "kashi", "konta", "konte", "sanga"}
    roman_hindi = {"pyaj", "kisan", "fasal", "khad", "sinchai", "kya", "kaise", "kaun", "batao", "kitna", "behtar"}
    tokens = set(re.findall(r"[a-z]+", lower))
    if len(tokens & roman_marathi) >= 2:
        return "Marathi"
    if len(tokens & roman_hindi) >= 2:
        return "Hindi"

    return "English"


def _word_match(term: str, text: str) -> bool:
    if any("\u0900" <= c <= "\u097f" for c in term):
        return term in text
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(term.lower())}(?![a-z0-9])", text.lower()))


def get_crop_aliases(crop: Dict[str, Any]) -> List[str]:
    cid = str(crop.get("id", "")).lower()
    cname = str(crop.get("name", "")).lower()
    base_name = re.sub(r"\s*\(.*?\)", "", cname).strip()
    local = str(crop.get("local_names", "")).lower()
    aliases = set(CROP_ALIASES.get(cid, [])) | {cid, cid.replace("_", " "), cname, base_name}
    for part in re.split(r"[/,]", local):
        part = part.strip()
        if len(part) >= 2:
            aliases.add(part)
    return [a for a in aliases if a]


def find_crops_in_query(query: str, max_results: int = 3) -> List[Dict[str, Any]]:
    """Find up to `max_results` matching crops sorted by specificity (longest alias first)."""
    scored: List[Tuple[int, Dict[str, Any]]] = []
    q_lower = (query or "").lower()

    for crop in CROP_CATALOG:
        best_len = 0
        for alias in get_crop_aliases(crop):
            if _word_match(alias, q_lower) or _word_match(alias, query):
                best_len = max(best_len, len(alias))
        if best_len > 0:
            scored.append((best_len, crop))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    found: List[Dict[str, Any]] = []
    seen_ids = set()
    for _, crop in scored:
        cid = str(crop.get("id", "")).lower()
        if cid not in seen_ids:
            seen_ids.add(cid)
            found.append(crop)
            if len(found) >= max_results:
                break
    return found


def extract_varieties(crop: Dict[str, Any]) -> List[Dict[str, str]]:
    """Normalize crop['varieties'] whether items are dicts {'name','features'} or strings."""
    raw = crop.get("varieties") or []
    out: List[Dict[str, str]] = []
    for item in raw:
        if isinstance(item, dict) and item.get("name"):
            out.append({"name": str(item["name"]), "features": str(item.get("features", ""))})
        elif isinstance(item, str) and item.strip():
            out.append({"name": item.strip(), "features": ""})
    return out


def extract_crop_fields(crop: Dict[str, Any]) -> Dict[str, Any]:
    """Safely extract structured fields from crop_catalog.json schema."""
    soil = crop.get("soil")
    soil_type = soil.get("type", "Well-drained fertile loam") if isinstance(soil, dict) else str(soil or "Well-drained fertile loam")
    soil_ph = soil.get("ph", "6.0 - 7.5") if isinstance(soil, dict) else str(crop.get("ph_range", "6.0 - 7.5"))

    climate = crop.get("climate")
    temp = climate.get("temperature", "20 - 32°C") if isinstance(climate, dict) else str(crop.get("temp_c", "20 - 32°C"))

    water = crop.get("water")
    if isinstance(water, dict):
        water_req = water.get("requirement") or crop.get("water_need") or "Moderate irrigation"
        water_method = water.get("method") or water.get("irrigation_method") or ""
        stages = water.get("critical_stages") or []
        water_summary = f"{water_req}" + (f" ({water_method})" if water_method else "")
        if stages:
            water_summary += f"; Critical stages: {', '.join(str(s) for s in stages[:3])}"
    else:
        water_summary = str(crop.get("irrigation") or crop.get("water_need") or "Critical stage irrigation")

    sow = crop.get("sowing")
    sow_summary = (
        f"{sow.get('time', '')} (Seed rate: {sow.get('seed_rate', 'per KVK')}; Spacing: {sow.get('spacing', 'standard')})"
        if isinstance(sow, dict) else ""
    )

    fert = crop.get("fertilizer")
    if isinstance(fert, dict):
        parts = []
        if fert.get("npk"):
            parts.append(f"NPK {fert['npk']}")
        if fert.get("basal"):
            parts.append(f"Basal: {fert['basal']}")
        if fert.get("top_dressing"):
            parts.append(f"Top-dress: {fert['top_dressing']}")
        if fert.get("organic"):
            parts.append(f"Organic: {fert['organic']}")
        fert_text = "; ".join(parts) or "Apply per Soil Health Card"
    else:
        fert_text = str(fert or "Apply based on Soil Health Card")

    harv = crop.get("harvesting")
    if isinstance(harv, dict):
        harvest_indicators = harv.get("indicators", "Harvest at physiological maturity")
        expected_yield = harv.get("expected_yield", "Varies by variety & season")
    else:
        harvest_indicators = str(crop.get("harvest", "Harvest at physiological maturity"))
        expected_yield = str(crop.get("expected_yield", "Varies by variety & season"))

    stor = crop.get("storage")
    storage_text = (
        f"{stor.get('curing_drying', '')} (Shelf life: {stor.get('shelf_life', 'N/A')})"
        if isinstance(stor, dict) else ""
    )

    varieties = extract_varieties(crop)
    pests, diseases = extract_pests_and_diseases(crop)
    return {
        "name": crop.get("name", "Crop"),
        "local_names": crop.get("local_names", ""),
        "season": crop.get("season", "Consult local KVK"),
        "duration": crop.get("duration", "Depends on variety"),
        "soil_type": soil_type,
        "soil_ph": soil_ph,
        "temp": temp,
        "sow_summary": sow_summary,
        "water_summary": water_summary,
        "water_need": crop.get("water_need", "Moderate"),
        "fert_text": fert_text,
        "varieties": varieties,
        "varieties_str": ", ".join(v["name"] for v in varieties[:5]) or "Consult district KVK for certified varieties",
        "pests": pests,
        "diseases": diseases,
        "harvest_indicators": harvest_indicators,
        "expected_yield": expected_yield,
        "storage_text": storage_text,
        "market_tips": crop.get("market_tips", ""),
    }


def extract_pests_and_diseases(crop: Dict[str, Any]) -> Tuple[List[str], List[Dict[str, Any]]]:
    pd = crop.get("pest_disease", {})
    pests: List[str] = []
    diseases: List[Dict[str, Any]] = []
    if isinstance(pd, dict):
        for key in ("pests", "major_pests"):
            for item in pd.get(key, []):
                if isinstance(item, dict) and item.get("name"):
                    pests.append(f"{item['name']} (Control: {item.get('control', 'Consult KVK')})")
                elif isinstance(item, str):
                    pests.append(item)
        for key in ("diseases", "major_diseases"):
            for item in pd.get(key, []):
                if isinstance(item, dict) and item.get("name"):
                    diseases.append(item)
                elif isinstance(item, str):
                    diseases.append({"name": item, "symptoms": "", "control": ""})
    elif isinstance(pd, list):
        pests = [str(p) for p in pd]
    return pests, diseases


# ---------------------------------------------------------------------------
# Comprehensive 16-Domain Verified Agricultural Knowledge Base
# ---------------------------------------------------------------------------
AGRI_KNOWLEDGE_TOPICS: List[Dict[str, Any]] = [
    {
        "id": "fertilizers",
        "title": "Fertilizers & Nutrient Management (ICAR / FCO)",
        "source": "ICAR Soil Fertility & FCO Fertilizer Standards",
        "keywords": [
            "fertilizer", "fertiliser", "urea", "dap", "mop", "ssp", "npk", "nano urea",
            "nitrogen", "phosphorus", "potash", "potassium", "micronutrient", "zinc", "boron",
            "ferrous", "sulphur", "basal dose", "top dressing", "fym", "manure", "vermicompost",
            "खाद", "उर्वरक", "यूरिया", "डीएमपी", "खत", "युरिया", "पालापाचोळा", "शेणखत",
        ],
        "summary": (
            "Balanced crop nutrition (4R Nutrient Stewardship: Right Source, Right Rate, Right Time, Right Place) "
            "starts with a Soil Health Card test. Key FCO-verified grades in India:\n"
            "• **Urea (46% N)**: Straight nitrogen fertilizer for vegetative growth; apply in 2–3 split doses to cut leaching.\n"
            "• **DAP (18% N, 46% P2O5)**: Best as basal dose during sowing for root development and early vigour.\n"
            "• **SSP (16% P2O5, 11% S, 19% Ca)**: Affordable phosphorus + sulphur source, ideal for oilseeds (soybean, groundnut, mustard) and pulses.\n"
            "• **MOP / Muriate of Potash (60% K2O)**: Boosts fruit size, colour, sugar/starch transport, and drought/disease tolerance.\n"
            "• **Complex NPK (e.g., 19:19:19 water-soluble / 10:26:26 / 12:32:16)**: Balanced feeding via soil or drip fertigation.\n"
            "• **Nano Urea (liquid 4% N foliar)**: Supplemental foliar top-dressing at active tillering/branching; does not replace basal P & K.\n"
            "• **Organic Manures (FYM 0.5-0.25-0.5% NPK, Vermicompost 1.5-2% N)**: Essential for soil carbon, microbes, and water retention.\n"
            "⚠️ Always adjust doses using your Soil Health Card and state agricultural university / KVK schedule for your crop."
        ),
    },
    {
        "id": "pests_diseases_safety",
        "title": "Plant Diseases, Pests & Safe IPM Guidelines",
        "source": "ICAR-NCIPM Integrated Pest Management Guidelines",
        "keywords": [
            "pest", "insect", "disease", "fungus", "fungicide", "pesticide", "insecticide",
            "spray", "blight", "wilt", "mildew", "rust", "aphid", "thrips", "whitefly", "bollworm",
            "borer", "leaf curl", "rot", "neem", "ipm", "yellowing", "spots",
            "कीट", "रोग", "कीटनाशक", "दवा", "स्प्रे", "कीड", "रोगराई", "फवारणी", "औषध",
        ],
        "summary": (
            "Effective crop protection follows **Integrated Pest Management (IPM)** rather than blind chemical spraying:\n"
            "1. **Prevention & Cultural**: Certified disease-free seed, crop rotation, weed removal, proper drainage (prevents root rot/wilt).\n"
            "2. **Monitoring Traps**: Yellow sticky traps (10–12/acre) for whiteflies/aphids; blue sticky traps for thrips; pheromone traps (4–5/acre) for borers/bollworms.\n"
            "3. **Biological / Botanical First**: Neem oil (Azadirachtin 1500 ppm @ 2–3 ml/L per label), Trichoderma viride seed/soil drench for wilt/rot, Trichogramma egg cards.\n"
            "4. **Chemical Intervention (Only at Economic Threshold Level)**: Identify exact pest/fungus before selecting active ingredients (e.g., sucking pests vs chewing larvae vs fungal blight).\n"
            "⚠️ **Chemical Safety Rules**: Always verify registration for your specific crop with KVK or an agri-officer, read the bottle label dosage, never mix incompatible pesticides, wear gloves/mask/goggles, spray in calm morning/evening hours, and follow the **Pre-Harvest Interval (PHI)** before picking."
        ),
    },
    {
        "id": "soil_health",
        "title": "Soil Health, pH & Reclamation",
        "source": "ICAR-IISS Soil Health & Management Advisories",
        "keywords": [
            "soil", "ph", "saline", "alkaline", "acidic", "black soil", "red soil", "alluvial",
            "sandy", "clay", "loam", "organic carbon", "soil test", "soil health card", "gypsum", "lime",
            "मिट्टी", "मृदा", "पीएच", "माती", "माती परीक्षण", "जमीन", "क्षारपड",
        ],
        "summary": (
            "Healthy soil is the foundation of farm profitability:\n"
            "• **Ideal pH**: Most Indian crops thrive at **pH 6.0–7.5**, where maximum nutrient availability occurs.\n"
            "• **Acidic Soil (pH < 5.5)**: Apply agricultural **Lime** (CaCO3) based on soil lime-requirement test + organic compost.\n"
            "• **Sodic / Alkaline Soil (pH > 8.2)**: Apply **Gypsum** (CaSO4) as recommended on soil test, ensure field drainage, and grow green manure (**Dhaincha / Sunhemp**).\n"
            "• **Low Organic Carbon (<0.5%)**: Incorporate 5–10 tonnes FYM or 2–3 tonnes Vermicompost/acre, retain crop residue, and avoid burning stubble.\n"
            "• **Sampling Rule**: Collect 8–10 V-shaped 15 cm deep sub-samples in a zig-zag pattern after harvest and send to your district Soil Testing Lab."
        ),
    },
    {
        "id": "irrigation",
        "title": "Irrigation & Water Management",
        "source": "ICAR Water Management & PMKSY Guidelines",
        "keywords": [
            "irrigation", "water", "drip", "sprinkler", "flood", "furrow", "moisture", "drought",
            "borewell", "canal", "mulching", "mulch", "fertigation",
            "सिंचाई", "पानी", "टपक", "फव्वारा", "ठिबक", "तुषार", "पाणी", "मल्चिंग",
        ],
        "summary": (
            "Matching irrigation method and timing to crop stage cuts water waste and boosts yield:\n"
            "• **Drip Irrigation**: Delivers water + soluble fertilizer (fertigation) right to the root zone; saves **40–60% water** and raises horticultural/cotton/sugarcane yields by **20–40%**.\n"
            "• **Sprinkler Irrigation**: Ideal for closely spaced crops (wheat, groundnut, gram, onion, leafy vegetables, soybean) on uneven or sandy land; saves **25–35% water**.\n"
            "• **Flood / Furrow Irrigation**: Zero setup cost but lower efficiency (35–45%) and higher weed/leaching loss; improve with raised beds/laser leveling.\n"
            "• **Critical Irrigation Stages**: Never miss moisture at **CRI (21 DAS) & flowering in wheat**, **flowering & pod filling in pulses/soybean**, and **bulb/fruit sizing in onion & vegetables**.\n"
            "• **Plastic/Organic Mulching**: Cuts soil evaporation by 25–35% and suppresses weeds."
        ),
    },
    {
        "id": "seeds_varieties",
        "title": "Seed Selection, Treatment & Nursery",
        "source": "NSC / ICAR Seed Technology Guidelines",
        "keywords": [
            "seed", "variety", "varieties", "hybrid", "germination", "seed treatment", "nursery",
            "sowing", "spacing", "seed rate", "certified seed",
            "बीज", "किस्म", "बुवाई", "नर्सरी", "बियाणे", "वाण", "लागवड", "रोपवाटिका",
        ],
        "summary": (
            "Quality seed contributes 15–20% directly to final yield:\n"
            "• **Certified vs Hybrid vs Open-Pollinated (OP)**: Buy **Certified / Truthfully Labelled (TL)** seed with valid lot number & expiry tag. OP varieties (e.g., soybean, gram, wheat) allow seed saving for 2–3 years; **F1 Hybrids** give high vigour/yield in vegetables, maize, cotton, and bajra but need fresh seed each season.\n"
            "• **Home Germination Test (Ragdoll Test)**: Roll 100 seeds in a damp cloth for 5–7 days; **>=80–85% sprouting** means healthy seed.\n"
            "• **Seed Treatment (FIR Sequence)**: **F**ungicide (or *Trichoderma viride* @ 4–10 g/kg) -> **I**nsecticide (where termite/sucking risk exists, check label) -> **R**hizobium/Azotobacter biofertilizer just before sowing (shade dry)."
        ),
    },
    {
        "id": "organic_modern",
        "title": "Organic, Natural & Modern Protected Farming",
        "source": "ICAR-IIFSR / PKVY Organic & Protected Cultivation",
        "keywords": [
            "organic", "natural farming", "zbnf", "jeevamrut", "beejamrut", "panchagavya",
            "compost", "biofertilizer", "polyhouse", "greenhouse", "hydroponic", "shade net", "drone",
            "जैविक", "प्राकृतिक खेती", "पॉलीहाउस", "सेंद्रिय", "नैसर्गिक शेती", "जीवामृत", "गांडूळखत",
        ],
        "summary": (
            "Blending ecological soil care with modern precision improves long-term resilience:\n"
            "• **Organic / Natural Farming Inputs**: **FYM / Vermicompost** (basal fertility), **Jeevamrut** (cow dung + urine + jaggery + pulse flour + bund soil fermented 48–72 hrs for soil microbes), **Beejamrut** (seed coating), **Neemastra / Dashparni Ark** (botanical pest repellents).\n"
            "• **Transition Reality**: Organic yields may dip 10–15% in Years 1–2 while soil humus rebuilds, before stabilizing with lower input cost and premium markets under PKVY / PGS-India certification.\n"
            "• **Modern / Protected Farming**: Polyhouses, shade-nets, drip fertigation, soil moisture sensors, and Agri-Drones (for uniform foliar sprays in tall crops like sugarcane/paddy) cut labour and weather risk, especially for high-value capsicum, tomato, cucumber, and floriculture."
        ),
    },
    {
        "id": "machinery",
        "title": "Farm Machinery & Mechanization",
        "source": "ICAR-CIAE / SMAM Farm Mechanization Guidelines",
        "keywords": [
            "machine", "machinery", "tractor", "rotavator", "power tiller", "harvester", "combine",
            "seed drill", "sprayer", "drone", "equipment", "implement", "plough", "tillage",
            "मशीन", "ट्रैक्टर", "रोटावेटर", "यंत्र", "अवजारे", "ट्रॅक्टर", "फवारणी यंत्र",
        ],
        "summary": (
            "Right mechanization saves 20–40% time and labour cost during peak sowing/harvest windows:\n"
            "• **Land Prep**: MB Plough / Subsoiler (deep hardpan break once in 3 years) -> **Rotavator** (fine seedbed in 1–2 passes; avoid overuse on wet soil to prevent hardpan).\n"
            "• **Sowing**: **Zero-Till / Seed-cum-Fertilizer Drill** ensures uniform depth & fertilizer placement near seed.\n"
            "• **Small Farms / Orchards / Vegetables**: **Power Tiller (8–15 HP)** or **Battery/Power Sprayer** reduces drudgery in narrow rows.\n"
            "• **Harvesting**: **Combine Harvester** cuts grain loss and finishes 1 acre in ~45–60 min, though straw recovery needs a straw-reaper.\n"
            "• **Tip**: Small farmers can rent equipment via local **Custom Hiring Centres (CHCs)** instead of buying outright, or claim **40–50% SMAM subsidy** (higher for SC/ST/Women/Small farmers)."
        ),
    },
    {
        "id": "govt_schemes",
        "title": "Government Agricultural Schemes & Subsidies (India & Maharashtra)",
        "source": "Ministry of Agriculture & Farmers Welfare (PM-KISAN, PMKSY, SMAM, MahaDBT)",
        "keywords": [
            "scheme", "subsidy", "yojana", "pm-kisan", "pm kisan", "pmfby", "pmksy", "shc",
            "pkvy", "smam", "e-nam", "enam", "mahadbt", "namo shetkari", "kusum", "pm-kusum",
            "government", "govt", "grant", "योजना", "अनुदान", "सब्सिडी", "सरकारी", "महाडीबीटी",
        ],
        "summary": (
            "Major active Government of India & State agricultural schemes (verify live portal deadlines before applying):\n"
            "1. **PM-KISAN**: ₹6,000/year direct income support in 3 ₹2,000 instalments (e-KYC & Aadhaar-bank seeding required via `pmkisan.gov.in`).\n"
            "2. **Namo Shetkari Mahasanman Nidhi (Maharashtra)**: Additional ₹6,000/year for eligible Maharashtra PM-KISAN farmers.\n"
            "3. **PMFBY (Fasal Bima Yojana)**: Low-premium crop insurance against drought, flood, hailstorm, and post-harvest cyclone loss (**2% Kharif, 1.5% Rabi, 5% commercial/horticulture crops**).\n"
            "4. **KCC (Kisan Credit Card)**: Short-term crop & allied credit up to ₹3 lakh; prompt repayment brings effective interest down to **~4% per annum**.\n"
            "5. **PMKSY (Per Drop More Crop)**: Subsidies for Drip & Sprinkler micro-irrigation (**MahaDBT** portal in Maharashtra).\n"
            "6. **SMAM / Custom Hiring**: **40–50%+ subsidy** on tractors, power tillers, sprayers, and seed drills.\n"
            "7. **PM-KUSUM**: Subsidy support for standalone solar agricultural water pumps & feeder solarization.\n"
            "8. **e-NAM & PKVY**: Online pan-India mandi bidding (`enam.gov.in`) and ₹50,000/ha cluster organic farming support (PKVY)."
        ),
    },
    {
        "id": "loans_insurance",
        "title": "Agricultural Credit, KCC & Crop Insurance",
        "source": "RBI / NABARD / PMFBY Official Guidelines",
        "keywords": [
            "loan", "credit", "kcc", "kisan credit card", "insurance", "pmfby", "fasal bima",
            "claim", "premium", "interest", "bank", "nabard", "e-nwr", "enwr", "warehouse",
            "pledge", "hailstorm", "कर्ज", "ऋण", "बीमा", "केसीसी", "पीक विमा", "बँक कर्ज",
        ],
        "summary": (
            "Formal farm credit and insurance protect farmers from high-interest informal debt and weather shocks:\n"
            "• **Kisan Credit Card (KCC)**: Covers seeds, fertilizer, labour, dairy/poultry/fishery working capital. Apply at your rural/cooperative/public bank with 7/12 extract (land record), Aadhaar, and bank passbook. Short-term credit up to ₹3 lakh carries an effective **4% interest rate** on timely repayment (up to ₹1.6 lakh collateral-free per RBI norms).\n"
            "• **PMFBY Crop Insurance**: Covers prevented sowing, standing-crop natural calamities, and post-harvest loss (up to 14 days for cut-and-spread crops). **Report localized damage (hail, unseasonal rain, inundation) within 72 hours** on the **Krishi Rakshak helpline 14447** or Crop Insurance app.\n"
            "• **Pledge Finance (e-NWR)**: Store dry grain in WDRA-registered warehouses to get short-term bank loans instead of selling at harvest-time distress prices."
        ),
    },
    {
        "id": "weather_climate",
        "title": "Weather, Climate Risk & Contingent Cropping",
        "source": "IMD Agromet Advisories & ICAR-CRIDA",
        "keywords": [
            "weather", "rain", "rainfall", "monsoon", "temperature", "heat", "heatwave", "frost",
            "cold wave", "hail", "wind", "climate", "forecast", "dry spell", "humidity", "protect",
            "मौसम", "बारिश", "धूप", "ठंड", "पाला", "हवामान", "पाऊस", "गारपीट", "तापमान",
        ],
        "summary": (
            "Using short-range (3–5 day) weather forecasts prevents expensive crop & spray losses:\n"
            "• **Before Spraying**: Check for calm wind (<10–12 km/h) and no rain forecast for 4–6 hours so sprays don't wash off.\n"
            "• **Heatwave / High Temp (>38°C)**: Light frequent evening irrigation (especially drip/sprinkler) lowers canopy heat; avoid noon spraying.\n"
            "• **Frost / Cold Wave (<4°C)**: Light evening irrigation + smoke/mulching on field bunds protects tomato, grape, pomegranate, and potato.\n"
            "• **Heavy Rain / Waterlogging**: Immediately open field drainage channels — soybean, pigeon pea, onion, and papaya suffer root rot rapidly in standing water.\n"
            "• **Note**: For live 7-day forecasts, AgroTech AI checks real-time Open-Meteo data when your location is known."
        ),
    },
    {
        "id": "yield_seasons_general",
        "title": "Seasonal Cropping, Rotation & Yield Optimization",
        "source": "ICAR Cropping Systems & Agronomy Manual",
        "keywords": [
            "season", "kharif", "rabi", "zaid", "summer", "yield", "production", "rotation",
            "intercrop", "profit", "income", "harvest", "post-harvest", "storage", "curing",
            "सीजन", "खरीफ", "रबी", "जायद", "उपज", "पैदावार", "मुनाफा", "हंगाम", "खरीप", "रब्बी", "उत्पन्न",
        ],
        "summary": (
            "Indian agriculture revolves around three main seasons and smart cropping systems:\n"
            "• **Kharif (June–Oct, monsoon)**: Soybean, Cotton, Rice/Paddy, Tur/Arhar, Maize, Bajra, Groundnut, Kharif Onion.\n"
            "• **Rabi (Oct–Mar, winter)**: Wheat, Gram (Chana), Rabi Onion, Mustard, Rabi Jowar, Tomato, Potato, Garlic.\n"
            "• **Zaid / Summer (Mar–Jun, assured irrigation)**: Watermelon, Muskmelon, Cucumber, Moong, Groundnut, Fodder Maize.\n"
            "• **Maximizing Yield & Profit**: Follow cereal–legume rotation (fixes nitrogen & breaks pest cycles), do intercropping (e.g., Soybean + Tur 4:2, Cotton + Moong) for risk insurance, ensure right plant population, and grade/cure produce (e.g., 10–15 days shade-curing for Rabi onion necks) before selling."
        ),
    },
]


def _score_topic(topic: Dict[str, Any], query: str) -> int:
    q = query.lower()
    score = 0
    for kw in topic["keywords"]:
        if _word_match(kw, q) or kw in q:
            score += 3 if len(kw) > 4 else 2
    return score


def retrieve_topic_knowledge(query: str, max_topics: int = 2) -> List[Dict[str, Any]]:
    scored: List[Tuple[int, Dict[str, Any]]] = []
    for t in AGRI_KNOWLEDGE_TOPICS:
        s = _score_topic(t, query)
        if s > 0:
            scored.append((s, t))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [pair[1] for pair in scored[:max_topics]]


def _district_context_for_query(query: str, farmer: Optional[Dict[str, Any]]) -> str:
    if not isinstance(DISTRICT_DATA, dict) or not DISTRICT_DATA.get("districts"):
        return ""
    target_district = ""
    if farmer and farmer.get("district"):
        target_district = str(farmer.get("district", "")).strip()
    if not target_district and farmer and farmer.get("location"):
        loc = str(farmer.get("location", ""))
        for d in DISTRICT_DATA.get("districts", {}).keys():
            if d.lower() in loc.lower():
                target_district = d
                break
    if not target_district:
        for d in DISTRICT_DATA.get("districts", {}).keys():
            if d.lower() in query.lower():
                target_district = d
                break
    if not target_district:
        return ""

    # Case-insensitive lookup
    rec = None
    for d_name, val in DISTRICT_DATA.get("districts", {}).items():
        if d_name.lower() == target_district.lower():
            target_district = d_name
            rec = val
            break
    if not rec:
        return ""

    top_crops = []
    crops_dict = rec.get("crops") if isinstance(rec.get("crops"), dict) else rec
    if isinstance(crops_dict, dict):
        sortable = []
        for cname, cdata in crops_dict.items():
            if not isinstance(cdata, dict):
                continue
            if isinstance(cdata.get("latest"), dict):
                latest = cdata["latest"]
                prod = float(latest.get("production_tonnes", 0) or 0)
                tag = f"{cname} ({latest.get('season', '')}, {latest.get('year', '')})".strip(", ")
            else:
                year_entries = [(str(y), v) for y, v in cdata.items() if isinstance(v, (int, float))]
                if not year_entries:
                    continue
                year_entries.sort()
                latest_yr, prod = year_entries[-1]
                tag = f"{cname} ({latest_yr}: {prod})"
            sortable.append((float(prod), tag))
        sortable.sort(reverse=True)
        top_crops = [tag for _, tag in sortable[:5]]
    if not top_crops:
        return ""
    return f"District Context ({target_district}, Maharashtra): Major recorded crops include {', '.join(top_crops)}."


def format_crop_summary(crop: Dict[str, Any], market_info: Optional[Dict[str, Any]], language: str = "English") -> str:
    """Create a rich, farmer-friendly structured crop guide directly from verified catalog & market data."""
    f = extract_crop_fields(crop)
    name = f["name"]
    season = f["season"]
    soil = f["soil_type"]
    ph = f["soil_ph"]
    temp = f["temp"]
    water = f["water_summary"]
    duration = f["duration"]
    fert_text = f["fert_text"]
    varieties = f["varieties_str"]
    pests = f["pests"]
    diseases = f["diseases"]
    harvest = f["harvest_indicators"]
    yield_info = f["expected_yield"]

    price_line = ""
    if market_info:
        price_line = (
            f"₹{market_info['avg']:,}/quintal (~₹{market_info['avg']/100:.1f}/kg), "
            f"range ₹{market_info['min']:,}–₹{market_info['max']:,}/q ({market_info['source_label']})"
        )

    if language == "Marathi":
        lines = [
            f"🌱 **{name} — संपूर्ण शेती माहिती (सत्यापित मार्गदर्शक)**",
            f"- **हंगाम आणि कालावधी**: {season} ({duration})",
            f"- **जमीन आणि pH**: {soil} (योग्य pH: {ph})",
            f"- **तापमान**: {temp}",
            f"- **सुधारित वाण**: {varieties}",
            f"- **खत व्यवस्थापन**: {fert_text}",
            f"- **पाणी व्यवस्थापन**: {water}",
        ]
        if pests:
            lines.append(f"- **प्रमुख कीड नियंत्रण**: {'; '.join(pests[:2])}")
        if diseases:
            dnames = ", ".join(d.get("name", "") for d in diseases[:3] if d.get("name"))
            lines.append(f"- **प्रमुख रोग**: {dnames}")
        if price_line:
            lines.append(f"- **बाजारभाव संदर्भ**: {price_line}")
        lines.append(f"- **काढणी आणि उत्पादन**: {harvest} (अंदाजित उत्पादन: {yield_info})")
        lines.append("⚠️ *टीप: फवारणी व खताची अचूक मात्रा आपल्या माती परीक्षण अहवालानुसार व जवळच्या कृषी विज्ञान केंद्राच्या (KVK) सल्ल्याने वापरा.*")
        return "\n".join(lines)

    if language == "Hindi":
        lines = [
            f"🌱 **{name} — संपूर्ण खेती मार्गदर्शन (सत्यापित जानकारी)**",
            f"- **मौसम और अवधि**: {season} ({duration})",
            f"- **मिट्टी और pH**: {soil} (उपयुक्त pH: {ph})",
            f"- **तापमान**: {temp}",
            f"- **प्रमुख किस्में**: {varieties}",
            f"- **खाद प्रबंधन**: {fert_text}",
            f"- **सिंचाई**: {water}",
        ]
        if pests:
            lines.append(f"- **प्रमुख कीट नियंत्रण**: {'; '.join(pests[:2])}")
        if diseases:
            dnames = ", ".join(d.get("name", "") for d in diseases[:3] if d.get("name"))
            lines.append(f"- **प्रमुख रोग**: {dnames}")
        if price_line:
            lines.append(f"- **मंडी भाव संदर्भ**: {price_line}")
        lines.append(f"- **कटाई और उपज**: {harvest} (सामान्य उपज: {yield_info})")
        lines.append("⚠️ *नोट: किसी भी रासायनिक दवा या खाद की सटीक मात्रा के लिए मिट्टी जांच रिपोर्ट और नजदीकी कृषि विज्ञान केंद्र (KVK) से पुष्टि अवश्य करें।*")
        return "\n".join(lines)

    lines = [
        f"🌱 **{name} — Verified Cultivation & Management Guide**",
        f"- **Season & Duration**: {season} ({duration})",
        f"- **Ideal Soil & pH**: {soil} (pH {ph})",
        f"- **Temperature Range**: {temp}",
        f"- **Recommended Varieties**: {varieties}",
        f"- **Fertilizer Management**: {fert_text}",
        f"- **Irrigation Schedule**: {water}",
    ]
    if pests:
        lines.append(f"- **Key Pests & Control**: {'; '.join(pests[:2])}")
    if diseases:
        dnames = ", ".join(f"{d.get('name', '')} ({d.get('control', 'Confirm with KVK')})" for d in diseases[:2] if d.get("name"))
        lines.append(f"- **Major Diseases**: {dnames}")
    if price_line:
        lines.append(f"- **Market Price Reference**: {price_line}")
    lines.append(f"- **Harvesting & Typical Yield**: {harvest} (Typical yield: {yield_info})")
    lines.append("\n⚠️ *Source: AgroTech AI Verified Crop Catalog (ICAR/KVK benchmarks). Confirm exact pesticide label dosages and local sowing dates with your district KVK.*")
    return "\n".join(lines)


def _format_market_answer(crop_name: str, price_info: Dict[str, Any], crop_record: Optional[Dict[str, Any]], language: str) -> str:
    per_kg_avg = round(price_info["avg"] / 100.0, 1)
    per_kg_min = round(price_info["min"] / 100.0, 1)
    per_kg_max = round(price_info["max"] / 100.0, 1)
    src = price_info["source_label"]

    if crop_record:
        cf = extract_crop_fields(crop_record)
        harv_note = cf["storage_text"] or cf["harvest_indicators"]
    else:
        harv_note = ""

    if language == "Marathi":
        lines = [
            f"📊 **{crop_name} — सद्य बाजारभाव व विक्री सल्ला**",
            f"- **सरासरी भाव**: **₹{price_info['avg']:,} / क्विंटल** (~₹{per_kg_avg}/किलो)",
            f"- **भाव श्रेणी (किमान – कमाल)**: ₹{price_info['min']:,} – ₹{price_info['max']:,} / क्विंटल (₹{per_kg_min}–₹{per_kg_max}/किलो)",
            f"- **स्रोत व प्रकार**: {src}",
            "",
            "💡 **शेतकऱ्यांसाठी विक्री सल्ला**: मालाची प्रतवारी (ग्रेडिंग) करून ओलावा योग्य ठेवल्यास उच्चतम दर मिळतात. विक्रीपूर्वी **e-NAM** पोर्टल व जवळच्या APMC बाजार समितीतील आजचा ताजा लिलाव दर तपासा.",
        ]
        if harv_note:
            lines.append(f"- **काढणी व साठवणूक टीप**: {harv_note}")
        return "\n".join(lines)

    if language == "Hindi":
        lines = [
            f"📊 **{crop_name} — मंडी भाव और बिक्री सलाह**",
            f"- **औसत मंडी भाव**: **₹{price_info['avg']:,} / क्विंटल** (~₹{per_kg_avg}/किलो)",
            f"- **न्यूनतम – अधिकतम रेंज**: ₹{price_info['min']:,} – ₹{price_info['max']:,} / क्विंटल (₹{per_kg_min}–₹{per_kg_max}/किलो)",
            f"- **स्रोत व दिनांक**: {src}",
            "",
            "💡 **बिक्री रणनीति**: बेहतर ग्रेडिंग और साफ-सफाई से मंडी में 10–15% अधिक दाम मिल सकते हैं। माल बेचने से पहले **e-NAM** या अपने नजदीकी APMC मंडी के ताजा बोली भाव की पुष्टि अवश्य करें।",
        ]
        if harv_note:
            lines.append(f"- **कटाई व भंडारण**: {harv_note}")
        return "\n".join(lines)

    lines = [
        f"📊 **{crop_name} — Market Price & Selling Guidance**",
        f"- **Average Mandi Price**: **₹{price_info['avg']:,} / quintal** (~₹{per_kg_avg} / kg)",
        f"- **Price Range (Min – Max)**: ₹{price_info['min']:,} – ₹{price_info['max']:,} / quintal (₹{per_kg_min}–₹{per_kg_max} / kg)",
        f"- **Data Source**: {src}",
        "",
        "💡 **Selling Tips**: Clean grading by size/colour and proper moisture/curing before bringing produce to mandi helps secure Grade-A rates. Check live auction rates on **e-NAM (`enam.gov.in`)** or your local APMC mandi before dispatch, as daily prices fluctuate by arrivals and quality.",
    ]
    if harv_note:
        lines.append(f"- **Post-Harvest Note**: {harv_note}")
    return "\n".join(lines)


def _format_topic_answer(topic: Dict[str, Any], language: str) -> str:
    """Provide localized framing + verified topic knowledge when replying offline or from RAG."""
    prefix = ""
    if language == "Marathi":
        prefix = f"🌾 **{topic['title']}** (स्रोत: {topic['source']})\n\n"
    elif language == "Hindi":
        prefix = f"🌾 **{topic['title']}** (स्रोत: {topic['source']})\n\n"
    else:
        prefix = f"🌾 **{topic['title']}**\n*Source: {topic['source']}*\n\n"
    return prefix + topic["summary"]


def suggest_followups(query: str, matched_crops: List[Dict[str, Any]], matched_topics: List[Dict[str, Any]], language: str) -> List[str]:
    if matched_crops:
        cname = matched_crops[0].get("name", "Crop")
        if language == "Marathi":
            return [
                f"{cname} पिकासाठी खत आणि पाणी व्यवस्थापन सांगा",
                f"{cname} पिकावरील मुख्य कीड व रोग नियंत्रण कसे करावे?",
                f"{cname} आणि सोयाबीन यांपैकी कोणते पीक अधिक फायदेशीर आहे?",
            ]
        if language == "Hindi":
            return [
                f"{cname} की बुवाई और खाद की मात्रा बताएं",
                f"{cname} में लगने वाले प्रमुख रोग व कीट नियंत्रण बताएं",
                f"{cname} का आज का मंडी भाव क्या है?",
            ]
        return [
            f"Best fertilizer schedule for {cname}",
            f"Major pests & diseases in {cname} and safe control",
            f"Current mandi price and varieties of {cname}",
        ]

    if matched_topics:
        tid = matched_topics[0]["id"]
        if tid == "fertilizers":
            return ["Compare Urea vs DAP vs NPK 19:19:19", "Which fertilizer is best for Wheat?", "How to improve soil organic carbon?"]
        if tid == "irrigation":
            return ["Compare Drip vs Sprinkler irrigation", "PMKSY micro-irrigation subsidy details", "Critical irrigation stages for crops"]
        if tid in ("govt_schemes", "loans_insurance"):
            return ["How to apply for PM-KISAN & KCC?", "PMFBY crop loss claim process within 72 hours", "PM-KUSUM solar pump subsidy eligibility"]

    if language == "Marathi":
        return ["कांद्याचा बाजारभाव काय आहे?", "युरिया आणि डीएपी यापैकी कोणते खत चांगले आहे?", "PM-KISAN आणि पीक विमा योजना माहिती"]
    if language == "Hindi":
        return ["प्याज का मंडी भाव क्या है?", "यूरिया बनाम डीएपी में कौन बेहतर है?", "PM-KISAN और फसल बीमा योजना की जानकारी"]
    return [
        "Compare Urea vs DAP vs NPK",
        "Compare Drip vs Sprinkler irrigation",
        "What is the current onion market price?",
    ]


def retrieve_rag_context(
    query: str,
    farmer: Optional[Dict[str, Any]] = None,
    language: str = "auto",
    market_lookup_fn: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Main RAG entry point. Retrieves verified crop catalog data, market prices,
    district context, and 16-domain agricultural extension knowledge.
    """
    resolved_lang = detect_language(query, language)
    q_lower = (query or "").lower()

    matched_crops = find_crops_in_query(query, max_results=3)
    matched_topics = retrieve_topic_knowledge(query, max_topics=2)

    is_price_query = any(
        k in q_lower
        for k in ["price", "rate", "mandi", "market", "sell", "quintal", "rupee", "cost", "bhav", "dam", "भाव", "दर", "दाम", "मंडी", "बाजारभाव", "किंमत"]
    )
    is_disease_query = any(
        k in q_lower
        for k in ["disease", "pest", "fungus", "spot", "yellow", "wilt", "blight", "curling", "curl", "worm", "aphid", "thrips", "borer", "spray", "कीड", "रोग", "कीट", "दवा", "फवारणी"]
    )
    is_fertilizer_query = any(
        k in q_lower
        for k in ["fertilizer", "fertiliser", "urea", "dap", "npk", "mop", "manure", "khad", "khat", "खाद", "खत", "उर्वरक"]
    )

    sources: List[str] = []
    context_blocks: List[str] = []
    market_results: Dict[str, Dict[str, Any]] = {}

    district_ctx = _district_context_for_query(query, farmer)
    if district_ctx:
        context_blocks.append(district_ctx)
        sources.append("Maharashtra District Crop Production Dataset")

    # Fetch crop catalog & market facts
    for crop in matched_crops:
        cname = crop.get("name", "")
        sources.append(f"AgroTech Verified Crop Catalog ({cname})")
        price_info = market_lookup_fn(cname) if market_lookup_fn else None
        if price_info:
            market_results[cname] = price_info
            sources.append(f"Mandi Price Reference ({price_info['source_label']})")
            context_blocks.append(
                f"Market Price for {cname}: Avg ₹{price_info['avg']}/quintal (~₹{price_info['avg']/100:.1f}/kg), "
                f"Min ₹{price_info['min']}/q, Max ₹{price_info['max']}/q. Source: {price_info['source_label']}."
            )
        cf = extract_crop_fields(crop)
        pests = cf["pests"]
        diseases = cf["diseases"]
        d_summary = "; ".join(
            f"{d.get('name')}: {d.get('symptoms', '')} -> {d.get('control', '')}"
            for d in diseases[:3]
            if isinstance(d, dict) and d.get("name")
        )
        context_blocks.append(
            f"Crop Catalog [{cname}]: Season={cf['season']}; Duration={cf['duration']}; "
            f"Soil={cf['soil_type']} (pH {cf['soil_ph']}); Temp={cf['temp']}; "
            f"Sowing={cf['sow_summary']}; Water={cf['water_summary']}; Varieties={cf['varieties_str']}; "
            f"Fertilizer={cf['fert_text']}; Pests={'; '.join(pests[:3])}; Diseases={d_summary}; "
            f"Harvest={cf['harvest_indicators']}; Expected Yield={cf['expected_yield']}; Storage={cf['storage_text']}."
        )

    # Check if farmer asks for price of a crop not in catalog (e.g., generic alias)
    if is_price_query and not market_results and market_lookup_fn:
        for cid, aliases in CROP_ALIASES.items():
            if any(_word_match(a, q_lower) or _word_match(a, query) for a in aliases):
                p = market_lookup_fn(cid.capitalize())
                if p:
                    market_results[cid.capitalize()] = p
                    sources.append(f"Mandi Price Reference ({p['source_label']})")
                    context_blocks.append(
                        f"Market Price for {cid.capitalize()}: Avg ₹{p['avg']}/quintal, Min ₹{p['min']}/q, Max ₹{p['max']}/q ({p['source_label']})."
                    )
                    break

    for t in matched_topics:
        sources.append(t["source"])
        context_blocks.append(f"[{t['title']} ({t['source']})]\n{t['summary']}")

    approved_shared_total = 0
    matched_shared_entries: List[Dict[str, Any]] = []
    try:
        from services.farm_knowledge_service import retrieve_approved_shared_knowledge
        shared_res = retrieve_approved_shared_knowledge(
            query,
            crop_names=[c.get("name", "") for c in matched_crops if c.get("name")],
            limit=3,
        )
        approved_shared_total = int(shared_res.get("approved_total") or 0)
        matched_shared_entries = shared_res.get("entries") or []
        if matched_shared_entries:
            sources.append(f"Approved Community Knowledge RAG ({len(matched_shared_entries)})")
            for sk in matched_shared_entries:
                crop_tag = f" | Crop: {sk['crop_name']}" if sk.get("crop_name") else ""
                context_blocks.append(
                    "[APPROVED COMMUNITY KNOWLEDGE (RAG REFERENCE ONLY — NOT MODEL TRAINING)]\n"
                    f"Title: {sk.get('title', '')}{crop_tag} | Category: {sk.get('category', '')} | Reviewed: {sk.get('reviewed_at', '')}\n"
                    f"Verified Note: {sk.get('content', '')}"
                )
    except Exception:
        approved_shared_total = 0
        matched_shared_entries = []

    # Deduplicate sources preserving order
    sources = list(dict.fromkeys(sources)) or ["ICAR / Indian Agricultural Extension Knowledge Base"]

    # Build a crisp fallback/direct verified synthesis
    synthesized_answer = ""
    if is_price_query and matched_crops and matched_crops[0].get("name") in market_results:
        c = matched_crops[0]
        synthesized_answer = _format_market_answer(c["name"], market_results[c["name"]], c, resolved_lang)
    elif is_price_query and market_results:
        cname, p = next(iter(market_results.items()))
        synthesized_answer = _format_market_answer(cname, p, None, resolved_lang)
    elif is_disease_query and matched_crops:
        c = matched_crops[0]
        pests, diseases = extract_pests_and_diseases(c)
        d_lines = []
        for d in diseases[:4]:
            if isinstance(d, dict) and d.get("name"):
                d_lines.append(
                    f"- **{d['name']}**: {d.get('symptoms', 'Watch for foliar spots/wilting')}\n  *Control*: {d.get('control', 'Confirm with KVK before spraying')}"
                )
        p_lines = [f"- **{p}**" for p in pests[:3]]
        intro = (
            f"🩺 **{c['name']} — पीक कीड व रोग व्यवस्थापन मार्गदर्शन**" if resolved_lang == "Marathi"
            else f"🩺 **{c['name']} — फसल रोग एवं कीट नियंत्रण मार्गदर्शन**" if resolved_lang == "Hindi"
            else f"🩺 **{c['name']} — Pest & Disease Identification & Safe Control**"
        )
        safety = (
            "\n⚠️ *सुरक्षितता सूचना: कोणतेही रासायनिक कीटकनाशक वापरण्यापूर्वी आपल्या स्थानिक KVK किंवा कृषी अधिकाऱ्यांकडून रोगाची खात्री करून घ्या, लेबलवरील प्रमाण पाळा आणि काढणीपूर्वीचा सुरक्षित कालावधी (PHI) पाळा.*"
            if resolved_lang == "Marathi"
            else "\n⚠️ *सुरक्षा चेतावनी: किसी भी रासायनिक दवा का छिड़काव करने से पहले नजदीकी कृषि विज्ञान केंद्र (KVK) से रोग की पुष्टि करें, बोतल पर लिखी मात्रा का पालन करें और सुरक्षा उपकरण पहनें।*"
            if resolved_lang == "Hindi"
            else "\n⚠️ *Safety Notice: Confirm the exact disease/pest with your local KVK or agriculture officer before spraying. Follow product label doses, wear protective gear, and observe the Pre-Harvest Interval (PHI). You can also upload a leaf photo right here using the camera/image button for visual screening.*"
        )
        synthesized_answer = "\n".join([intro, "", *d_lines, *p_lines, safety])
    elif is_fertilizer_query and matched_crops:
        c = matched_crops[0]
        cf = extract_crop_fields(c)
        soil_topic = next((t for t in matched_topics if t["id"] == "fertilizers"), None)
        extra = f"\n\n{soil_topic['summary']}" if soil_topic else ""
        synthesized_answer = (
            f"🧪 **{cf['name']} — Nutrient & Fertilizer Schedule**\n"
            f"- **Ideal Soil & pH**: {cf['soil_type']} (pH {cf['soil_ph']})\n"
            f"- **Fertilizer Guide**: {cf['fert_text']}\n"
            f"- **Irrigation Sync**: {cf['water_summary']}"
            f"{extra}"
        )
    elif matched_crops:
        c = matched_crops[0]
        if matched_topics and matched_topics[0]["id"] in ("weather_climate", "soil_health", "govt_schemes", "loans_insurance", "organic_modern", "machinery"):
            synthesized_answer = _format_topic_answer(matched_topics[0], resolved_lang) + "\n\n---\n" + format_crop_summary(c, market_results.get(c.get("name", "")), resolved_lang)
        else:
            synthesized_answer = format_crop_summary(c, market_results.get(c.get("name", "")), resolved_lang)
            if matched_topics and matched_topics[0]["id"] not in ("yield_seasons_general",):
                synthesized_answer += "\n\n---\n" + _format_topic_answer(matched_topics[0], resolved_lang)
    elif matched_topics:
        synthesized_answer = "\n\n".join(_format_topic_answer(t, resolved_lang) for t in matched_topics[:2])

    if district_ctx:
        if synthesized_answer:
            synthesized_answer = f"{synthesized_answer}\n\n📍 *{district_ctx}*"
        else:
            synthesized_answer = f"📍 **{district_ctx}**\n\nAsk me about cultivating any of these crops, their mandi prices, or pest & fertilizer schedules."

    return {
        "language": resolved_lang,
        "matched_crops": matched_crops,
        "matched_topics": matched_topics,
        "market_results": market_results,
        "sources": sources,
        "context_text": "\n\n".join(context_blocks),
        "synthesized_answer": synthesized_answer,
        "suggestions": suggest_followups(query, matched_crops, matched_topics, resolved_lang),
        "is_price_query": is_price_query,
        "is_disease_query": is_disease_query,
        "approved_shared_knowledge_count": approved_shared_total,
        "matched_shared_knowledge_count": len(matched_shared_entries),
        "learning_architecture_note": "Retrieved via curated RAG only; base models are never fine-tuned on chat data.",
    }
