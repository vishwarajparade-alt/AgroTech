"""
AgroTech AI — Multilingual AI Agricultural Super Assistant Router

Integrates:
- Multilingual RAG Engine (services.agri_rag) across 55 crops & 16 farming domains
- Dynamic Agricultural Comparison & Smart Recommendation Engine (services.comparison_engine)
- Live Agmarknet Market Reference + APMC Benchmarks (routers.market)
- Personalized Crop Recommendation Module (routers.crop)
- Leaf Image Plant Disease Analysis Module (routers.disease)
- Secure LLM Cascade (Gemini / Hugging Face / Local Ollama) + Fast Verified Fallback
- SSE Streaming Endpoint (/api/chat/stream)
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Dict, List, Literal, Optional

import httpx
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from config import (
    GEMINI_API_KEY,
    GEMINI_MODEL,
    HF_TOKEN,
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
    get_hf_headers,
)
from routers.crop import CropRecommendationRequest, recommend_crops
from routers.disease import analyze_leaf
from routers.market import get_budget_market_reference
from services.agri_rag import (
    CROP_CATALOG,
    AGRI_KNOWLEDGE_TOPICS,
    detect_language,
    retrieve_rag_context,
)
from services.comparison_engine import run_comparison_engine

router = APIRouter(prefix="/api/chat", tags=["chat"])

# APMC Mandi / MSP Benchmark Prices (₹/quintal) across 55 Indian crops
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
    "green_gram": {"price": 8682, "msp": 8682, "mandi": "Jalgaon Pulse Yard"},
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

_NAME_TO_BENCHMARK_ID: Dict[str, str] = {}
for _c in CROP_CATALOG:
    _cid = str(_c.get("id", "")).lower()
    _cname = str(_c.get("name", "")).lower()
    if _cid in MARKET_BENCHMARKS:
        _NAME_TO_BENCHMARK_ID[_cid] = _cid
        _NAME_TO_BENCHMARK_ID[_cname] = _cid
        _NAME_TO_BENCHMARK_ID[re.sub(r"\s*\(.*?\)", "", _cname).strip()] = _cid


class ConversationTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=6000)


class ChatMessage(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    language: Literal["English", "Marathi", "Hindi", "auto"] = "auto"
    history: List[ConversationTurn] = Field(default_factory=list, max_length=16)
    farmer: Optional[Dict[str, Any]] = None
    weather: Optional[Dict[str, Any]] = None
    model: Optional[str] = None


def _sync_market_lookup(crop_name: str) -> Optional[Dict[str, Any]]:
    """Lookup verified APMC / MSP benchmark reference synchronously for RAG & Comparison."""
    key = crop_name.lower().strip()
    bid = _NAME_TO_BENCHMARK_ID.get(key) or _NAME_TO_BENCHMARK_ID.get(re.sub(r"\s*\(.*?\)", "", key).strip())
    if not bid and key in MARKET_BENCHMARKS:
        bid = key
    if not bid:
        for k in MARKET_BENCHMARKS:
            if k in key or key in k:
                bid = k
                break
    if not bid or bid not in MARKET_BENCHMARKS:
        return None
    b = MARKET_BENCHMARKS[bid]
    avg = int(b["price"])
    return {
        "avg": avg,
        "min": int(round(avg * 0.85)),
        "max": int(round(avg * 1.15)),
        "mandi": b["mandi"],
        "msp": b.get("msp"),
        "live": False,
        "source_label": f"{b['mandi']} Benchmark" + (f" | MSP ₹{b['msp']:,}/q" if b.get("msp") else " | Seasonal Reference (verify e-NAM)"),
    }


async def _enrich_live_market(crop_name: str, farmer: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Query live Agmarknet data if DATA_GOV_IN_API_KEY is configured, otherwise benchmark."""
    state = (farmer or {}).get("state") or "Maharashtra"
    district = (farmer or {}).get("district")
    base_name = re.sub(r"\s*\(.*?\)", "", crop_name).strip()
    try:
        live = await get_budget_market_reference(commodity=base_name, state=state, district=district)
        if live and live.get("configured") and live.get("records"):
            rec = live["records"][0]
            modal = rec.get("modal_price") or live.get("median_modal_price")
            if modal:
                avg = int(round(float(modal)))
                return {
                    "avg": avg,
                    "min": int(round(float(rec.get("min_price") or avg * 0.9))),
                    "max": int(round(float(rec.get("max_price") or avg * 1.1))),
                    "mandi": rec.get("market") or district or state,
                    "msp": (_sync_market_lookup(crop_name) or {}).get("msp"),
                    "live": True,
                    "source_label": f"Agmarknet Live · {rec.get('market') or state} ({rec.get('arrival_date') or 'Recent'})",
                }
    except Exception:
        pass
    return _sync_market_lookup(crop_name)


def _farmer_context(farmer: Optional[Dict[str, Any]]) -> str:
    if not farmer:
        return "Farmer profile: not provided."
    allowed = (
        "name", "state", "district", "location", "village", "farmArea",
        "soilType", "waterAvailability", "waterSource", "currentCrop",
        "primaryCrop", "season", "language",
    )
    details = [f"{key}: {farmer[key]}" for key in allowed if farmer.get(key)]
    return "Farmer profile: " + ("; ".join(details) if details else "not provided")


def _needs_crop_recommendation(query: str) -> bool:
    q = query.lower()
    return bool(
        re.search(
            r"which crop|recommend.{0,20}crop|best crop to grow|what (?:should i|to) (?:grow|sow|plant)|crop suggestion|कोणते पीक घेऊ|कौन सी फसल लगाएं",
            q,
        )
    )


async def _run_crop_recommender_hook(
    query: str,
    farmer: Optional[Dict[str, Any]],
    weather: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Call AgroTech AI's existing /api/crop recommendation scorer cleanly inside chat."""
    q = query.lower()
    farmer = farmer or {}
    season = "kharif" if "kharif" in q or "खरीफ" in q or "खरीप" in q else ("rabi" if "rabi" in q or "रबी" in q or "रब्बी" in q else farmer.get("season"))
    soil_type = farmer.get("soilType")
    for s in ("black", "red", "loam", "sandy", "alluvial", "clay"):
        if s in q:
            soil_type = s
            break
    water_avail = farmer.get("waterAvailability") or farmer.get("waterSource")
    if not water_avail:
        if any(w in q for w in ["rainfed", "low water", "no irrigation"]):
            water_avail = "low"
        elif any(w in q for w in ["drip", "borewell", "canal", "irrigated"]):
            water_avail = "good"

    req = CropRecommendationRequest(
        location=farmer.get("location") or farmer.get("district") or "Maharashtra",
        district=farmer.get("district"),
        season=season,
        soil_type=soil_type,
        water_availability=water_avail,
        farm_area=str(farmer.get("farmArea") or "2 acres"),
        temperature=(weather or {}).get("temp"),
        rainfall=(weather or {}).get("rainfall"),
    )
    try:
        return recommend_crops(req)
    except Exception:
        return None


def _is_refusal(text: str) -> bool:
    t = text.lower()
    patterns = (
        "as an ai",
        "do not have access to real-time",
        "don't have access to real-time",
        "cannot provide the current price",
        "i don't have current market",
        "unable to provide real-time",
    )
    return any(p in t for p in patterns)


def _weather_block(weather: Optional[Dict[str, Any]]) -> str:
    if not weather:
        return ""
    temp = weather.get("temp") or weather.get("temperature")
    desc = weather.get("condition") or weather.get("description") or ""
    hum = weather.get("humidity")
    rain = weather.get("rainProb") or weather.get("rain_chance")
    return f"Live Weather Reference: Temp={temp}°C, Condition={desc}, Humidity={hum}%, Rain Chance={rain}%."


async def _call_llms(
    system_prompt: str,
    user_prompt: str,
    history: List[ConversationTurn],
    preferred_model: Optional[str] = None,
) -> Optional[Dict[str, str]]:
    """
    Try online LLM APIs first when configured (Gemini / HuggingFace), then local Ollama.
    Never exposes API keys. Enforces timeouts & refusal filtering.
    """
    # 1. Google Gemini API (Fast online LLM when GEMINI_API_KEY is set)
    if GEMINI_API_KEY:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
            history_text = "\n".join(f"{turn.role}: {turn.content}" for turn in history[-10:])
            full_prompt = f"{system_prompt}\n\nConversation history:\n{history_text}\n\n{user_prompt}"
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(
                    url,
                    headers={"x-goog-api-key": GEMINI_API_KEY},
                    json={"contents": [{"parts": [{"text": full_prompt}]}]},
                )
            if response.status_code == 200:
                parts = response.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
                answer = "\n".join(part.get("text", "") for part in parts if part.get("text")).strip()
                if answer and not _is_refusal(answer):
                    return {"content": answer, "source": "gemini", "model": GEMINI_MODEL}
        except Exception:
            pass

    # 2. Local Ollama Engine (when reachable)
    target_ollama = preferred_model or OLLAMA_MODEL
    try:
        async with httpx.AsyncClient(timeout=35.0) as client:
            res = await client.post(
                f"{OLLAMA_BASE_URL}/api/chat",
                json={
                    "model": target_ollama,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        *[turn.model_dump() for turn in history[-10:]],
                        {"role": "user", "content": user_prompt},
                    ],
                    "stream": False,
                    "options": {"temperature": 0.3, "top_p": 0.9},
                },
            )
        if res.status_code == 200:
            content = res.json().get("message", {}).get("content", "").strip()
            if content and not _is_refusal(content):
                return {"content": content, "source": "ollama", "model": target_ollama}
    except Exception:
        pass

    # 3. Hugging Face Inference API (when HF_TOKEN is set)
    if HF_TOKEN:
        try:
            hf_model = "Qwen/Qwen2.5-7B-Instruct"
            url = f"https://api-inference.huggingface.co/models/{hf_model}/v1/chat/completions"
            payload_data = {
                "model": hf_model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    *[turn.model_dump() for turn in history[-10:]],
                    {"role": "user", "content": user_prompt},
                ],
                "max_tokens": 750,
                "temperature": 0.25,
            }
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(url, headers=get_hf_headers(), json=payload_data)
            if response.status_code == 200:
                answer = response.json()["choices"][0]["message"]["content"].strip()
                if answer and not _is_refusal(answer):
                    return {"content": answer, "source": "huggingface", "model": hf_model}
        except Exception:
            pass

    return None


def _default_helpful_fallback(query: str, language: str, weather_info: Optional[Dict[str, Any]]) -> str:
    if weather_info and any(w in query.lower() for w in ["weather", "rain", "temp", "मौसम", "हवामान", "पाऊस"]):
        temp = weather_info.get("temp") or weather_info.get("temperature") or "N/A"
        cond = weather_info.get("condition") or "Clear/Moderate"
        rain = weather_info.get("rainProb") or 0
        if language == "Marathi":
            return (
                f"🌦️ **सद्य हवामान व शेती सल्ला**\n"
                f"- **तापमान**: {temp}°C | **स्थिती**: {cond} | **पावसाची शक्यता**: {rain}%\n"
                f"- फवारणी शांत वाऱ्यात आणि पुढील ४–६ तास पाऊस नसतानाच करा."
            )
        if language == "Hindi":
            return (
                f"🌦️ **मौजूदा मौसम और खेती सलाह**\n"
                f"- **तापमान**: {temp}°C | **स्थिति**: {cond} | **बारिश की संभावना**: {rain}%\n"
                f"- छिड़काव शांत हवा में करें जब अगले 4–6 घंटे बारिश की संभावना न हो।"
            )
        return (
            f"🌦️ **Weather & Field Advisory**\n"
            f"- **Temperature**: {temp}°C | **Condition**: {cond} | **Rain Probability**: {rain}%\n"
            f"- Plan spraying only during calm morning/evening hours when no rain is expected for the next 4–6 hours."
        )

    if language == "Marathi":
        return (
            "नमस्ते! मी **AgroTech AI कृषी तज्ज्ञ** आहे. आपल्या शेतीशी संबंधित प्रश्न अधिक नेमकेपणाने समजावून सांगू शकता का "
            "(उदा. पिकाचे नाव, जमिनीचा प्रकार, हंगाम किंवा समस्या)?\n\n"
            "मी आपल्याला मदत करू शकतो:\n"
            "- ५५ पिकांची संपूर्ण लागवड, वाण, खत व पाणी व्यवस्थापन\n"
            "- कीड-रोग ओळख (फोटो अपलोड करून सुद्धा!) आणि सुरक्षित IPM उपाय\n"
            "- ताजे बाजारभाव (कांदा, टोमॅटो, सोयाबीन, कापूस इ.) आणि विक्री सल्ला\n"
            "- **तुलना इंजिन**: युरिया vs डीएपी, ठिबक vs तुषार सिंचन, सेंद्रिय vs रासायनिक शेती\n"
            "- सरकारी योजना (PM-KISAN, नमो शेतकरी, PMFBY पीक विमा, KCC, PMKSY)"
        )
    if language == "Hindi":
        return (
            "नमस्ते! मैं **AgroTech AI कृषि सहायक** हूं। सटीक सलाह देने के लिए कृपया फसल का नाम, मिट्टी का प्रकार या अपनी समस्या थोड़ा विस्तार से बताएं।\n\n"
            "मैं इन विषयों में आपकी मदद कर सकता हूं:\n"
            "- 55 प्रमुख फसलों की बुवाई, किस्में, खाद और सिंचाई मार्गदर्शन\n"
            "- फसल रोग व कीट पहचान (आप पत्तियों की फोटो भी यहीं अपलोड कर सकते हैं!) और सुरक्षित नियंत्रण\n"
            "- मंडी भाव संदर्भ व बिक्री रणनीति (प्याज, टमाटर, गेहूं, सोयाबीन, कपास आदि)\n"
            "- **तुलना इंजन**: यूरिया बनाम डीएपी, टपक बनाम फव्वारा सिंचाई, जैविक बनाम रासायनिक खेती\n"
            "- सरकारी योजनाएं (PM-KISAN, फसल बीमा PMFBY, KCC, PMKSY)"
        )
    return (
        "Namaste! I am your **AgroTech AI Agricultural Super Assistant**. Could you share a bit more detail (such as the crop name, soil type, season, or symptom) so I can give you exact, verified guidance?\n\n"
        "I can assist you with:\n"
        "- **All 55 Indian Crops**: Cultivation, sowing windows, varieties, fertilizers, and irrigation schedules\n"
        "- **Market Prices & Selling Strategy**: Onion, Tomato, Wheat, Soybean, Fruits, Spices (live Agmarknet / APMC benchmarks)\n"
        "- **Smart Comparisons**: Ask *'Compare Urea vs DAP vs NPK'*, *'Drip vs Sprinkler'*, or compare any 2–4 crops\n"
        "- **Pest & Disease Screening**: Upload a leaf photo directly here or describe symptoms\n"
        "- **Govt Schemes & Credit**: PM-KISAN, PMFBY, KCC, PMKSY, PM-KUSUM, SMAM"
    )


async def _generate_chat_response(payload: ChatMessage) -> Dict[str, Any]:
    """Core orchestrator used by both /api/chat and /api/chat/stream."""
    query = payload.message.strip()
    resolved_lang = detect_language(query, payload.language)

    # 1. Dynamic Comparison Engine (highest accuracy & structured UI table)
    # Build quick lookup bridging live/benchmark prices
    comp_res = run_comparison_engine(
        query=query,
        farmer=payload.farmer,
        language=resolved_lang,
        market_lookup_fn=_sync_market_lookup,
    )
    if comp_res:
        return {
            "type": "comparison",
            "content": comp_res["reply"],
            "comparison": comp_res["comparison"],
            "language": comp_res["language"],
            "sources": comp_res["sources"],
            "suggestions": comp_res["suggestions"],
            "source": "agrotech-comparison-engine",
            "model": "smart-comparator-v2",
        }

    # 2. Retrieve Verified RAG Knowledge across 55 crops & 16 farming topics
    rag = retrieve_rag_context(
        query=query,
        farmer=payload.farmer,
        language=resolved_lang,
        market_lookup_fn=_sync_market_lookup,
    )

    # Optional Live Agmarknet enrichment if this is a market price query
    if rag["is_price_query"] and rag["matched_crops"]:
        first_crop = rag["matched_crops"][0]
        live_price = await _enrich_live_market(first_crop.get("name", ""), payload.farmer)
        if live_price and live_price.get("live"):
            rag["market_results"][first_crop.get("name", "")] = live_price
            # Re-run synthesized answer with live price!
            from services.agri_rag import _format_market_answer
            rag["synthesized_answer"] = _format_market_answer(
                first_crop.get("name", ""), live_price, first_crop, resolved_lang
            )
            rag["sources"].insert(0, f"Agmarknet Live ({live_price['mandi']})")

    # Return verified market price answers directly so LLMs never hallucinate or refuse live prices
    if rag["is_price_query"] and rag["synthesized_answer"]:
        is_live = any(v.get("live") for v in rag["market_results"].values())
        return {
            "type": "market",
            "content": rag["synthesized_answer"],
            "language": resolved_lang,
            "sources": rag["sources"],
            "suggestions": rag["suggestions"],
            "source": "agmarknet-live" if is_live else "agrotech-market-engine",
            "model": "verified-market-rag",
        }

    # 3. Connect Personalized Crop Recommender Module when asked "which crop should I grow?"
    rec_context = ""
    if _needs_crop_recommendation(query):
        rec_data = await _run_crop_recommender_hook(query, payload.farmer, payload.weather)
        if rec_data and rec_data.get("recommended_crops"):
            top3 = rec_data["recommended_crops"][:3]
            lines = [
                f"- **{c['crop_name']}** (Score: {c.get('recommendation_score', 'N/A')}): {c.get('reason', '')} | Water: {c.get('water_requirement', '')}"
                for c in top3
            ]
            rec_context = "AgroTech Crop Recommendation Module Output:\n" + "\n".join(lines)
            rag["sources"].append("AgroTech Crop Recommendation Engine")
            season_lbl = (rec_data.get("location_analysis", {}).get("season") or "").strip()
            season_tag = f" ({season_lbl})" if season_lbl and season_lbl.lower() != "not provided" else ""
            header = (
                f"🌾 **तुमच्या शेतासाठी शिफारस केलेली पिके{season_tag}**" if resolved_lang == "Marathi"
                else f"🌾 **आपके खेत के लिए अनुशंसित फसलें{season_tag}**" if resolved_lang == "Hindi"
                else f"🌾 **Personalized Crop Recommendations for Your Field{season_tag}**"
            )
            rag["synthesized_answer"] = header + "\n\n" + "\n".join(lines) + (
                "\n\n💡 *Based on your district/soil/season cues. Confirm local seed variety & sowing window with your district KVK.*"
            )

    # 4. Prepare Grounded System Prompt for LLM Synthesis (when online/local LLM available)
    weather_txt = _weather_block(payload.weather)
    farmer_txt = _farmer_context(payload.farmer)
    context_bundle = "\n\n".join(p for p in [rag["context_text"], rec_context, weather_txt, farmer_txt] if p)

    lang_instruction = {
        "English": "English (simple, practical Indian farmer wording)",
        "Hindi": "Hindi (सरल, स्पष्ट देवनागरी हिंदी भाषा में)",
        "Marathi": "Marathi (सोप्या, स्पष्ट मराठी भाषेत)",
    }.get(resolved_lang, "English")

    system_prompt = (
        "You are AgroTech AI, an expert Indian Agricultural Assistant backed by ICAR, KVK, and government extension knowledge.\n"
        f"CRITICAL RULES:\n"
        f"1. ALWAYS respond strictly in {lang_instruction}.\n"
        "2. Ground every factual claim (prices, nutrients, seasons, schemes, diseases) in the VERIFIED CONTEXT provided below.\n"
        "3. NEVER invent live market prices, chemical brand dosages not in context, or non-existent government schemes.\n"
        "4. For chemical pesticide or fungicide advice, include safety precautions (protective gear, label dose, Pre-Harvest Interval) and advise local KVK/agri-officer confirmation.\n"
        "5. Never say 'I am an AI and cannot access real-time data'. If specific local data is missing, say clearly what to check (Soil Health Card, e-NAM, or local KVK) and ask helpful clarifying questions.\n"
        "6. Use practical Indian farm units (acre, hectare, quintal, kg, litre, ₹).\n\n"
        f"=== VERIFIED AGRICULTURAL CONTEXT ===\n{context_bundle or 'Use standard verified Indian agronomic best practices.'}"
    )
    user_prompt = f"Farmer question ({resolved_lang}): {query}"

    # Use LLM to synthesize natural conversational/contextual guidance if history exists or question is open-ended
    llm_out = await _call_llms(system_prompt, user_prompt, payload.history, preferred_model=payload.model)
    if llm_out:
        return {
            "type": "text",
            "content": llm_out["content"],
            "language": resolved_lang,
            "sources": rag["sources"],
            "suggestions": rag["suggestions"],
            "source": llm_out["source"],
            "model": llm_out["model"],
        }

    # 5. Deterministic Grounded Synthesis (fast, verified, zero failure)
    final_text = rag["synthesized_answer"] or _default_helpful_fallback(query, resolved_lang, payload.weather)
    return {
        "type": "text",
        "content": final_text,
        "language": resolved_lang,
        "sources": rag["sources"],
        "suggestions": rag["suggestions"],
        "source": "agrotech-rag-engine",
        "model": "verified-agri-knowledge",
    }


@router.get("/status")
async def chat_engine_status():
    """Check availability of Gemini, Ollama, HuggingFace, RAG & Comparison engines."""
    ollama_online = False
    ollama_models: List[str] = []
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            res = await client.get(f"{OLLAMA_BASE_URL}/api/tags")
            if res.status_code == 200:
                ollama_online = True
                ollama_models = [m.get("name") for m in res.json().get("models", []) if m.get("name")]
    except Exception:
        ollama_online = False

    active = (
        "gemini" if GEMINI_API_KEY else
        ("ollama" if ollama_online else ("huggingface" if HF_TOKEN else "agrotech_rag_engine"))
    )
    return {
        "ollama": {"available": ollama_online, "url": OLLAMA_BASE_URL, "default_model": OLLAMA_MODEL, "models": ollama_models},
        "gemini": {"configured": bool(GEMINI_API_KEY), "model": GEMINI_MODEL if GEMINI_API_KEY else None},
        "huggingface": {"configured": bool(HF_TOKEN)},
        "rag": {"crops_indexed": len(CROP_CATALOG), "topics_indexed": len(AGRI_KNOWLEDGE_TOPICS)},
        "comparison_engine": {"available": True},
        "image_diagnosis": {"available": True},
        "active_primary_llm": active,
    }


@router.post("")
async def chat_endpoint(payload: ChatMessage):
    """Main multilingual AI Agricultural Super Assistant endpoint."""
    return await _generate_chat_response(payload)


@router.post("/stream")
async def chat_stream_endpoint(payload: ChatMessage):
    """
    Server-Sent Events (SSE) progressive streaming endpoint for responsive chat UX.
    Emits `data: {"delta": ...}` chunks followed by `data: {"done": true, "payload": ...}`.
    """
    async def event_generator():
        try:
            result = await _generate_chat_response(payload)
            content = result.get("content", "")
            # Stream in natural word/sentence chunks for smooth typing UX
            tokens = re.findall(r"\S+\s*", content)
            batch_size = 5
            for idx in range(0, len(tokens), batch_size):
                chunk = "".join(tokens[idx : idx + batch_size])
                yield f"data: {json.dumps({'delta': chunk}, ensure_ascii=False)}\n\n"
                await asyncio.sleep(0.018)
            yield f"data: {json.dumps({'done': True, 'payload': result}, ensure_ascii=False)}\n\n"
        except Exception as err:
            err_msg = f"Sorry, I encountered a temporary error while processing that request ({type(err).__name__}). Please try again."
            yield f"data: {json.dumps({'done': True, 'payload': {'type': 'text', 'content': err_msg, 'source': 'fallback', 'model': 'error-guard', 'sources': [], 'suggestions': []}}, ensure_ascii=False)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/analyze-image")
async def chat_analyze_image(
    file: UploadFile = File(...),
    crop: Optional[str] = Form(""),
    language: Optional[str] = Form("English"),
    question: Optional[str] = Form(""),
):
    """
    Analyze an attached plant leaf photo using AgroTech AI's Disease Detection module
    and return a structured, farmer-friendly multilingual chat response.
    """
    resolved_lang = detect_language(question or "", language or "auto")
    try:
        diagnosis = await analyze_leaf(file=file, crop=crop or "", language=resolved_lang)
    except HTTPException as exc:
        raise exc
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"Image analysis failed: {err}")

    found = bool(diagnosis.get("found"))
    if found:
        d_name = diagnosis.get("disease", "Detected Issue")
        crop_name = diagnosis.get("crop", crop or "Crop")
        conf = diagnosis.get("confidence", "N/A")
        symptoms = diagnosis.get("symptoms", [])
        treat = diagnosis.get("treatment", {}) or {}
        if resolved_lang == "Marathi":
            content = (
                f"🔬 **पानाच्या फोटोचे विश्लेषण ({crop_name})**\n"
                f"- **संभाव्य समस्या**: {d_name} (अंदाज: {conf}%)\n"
                f"- **दिसणारी लक्षणे**: {', '.join(symptoms[:3]) or 'पानांवर ठिपके किंवा रंग बदल'}\n"
                f"- **जैविक / प्रतिबंधात्मक उपाय**: {treat.get('organic', 'रोगट पाने काढून टाका व निंबोळी अर्काचा वापर करा.')}\n"
                f"- **महत्त्वाची सुरक्षितता सूचना**: {treat.get('chemical', 'रासायनिक फवारणीपूर्वी जवळच्या KVK कृषी अधिकाऱ्याकडून खात्री करा.')}"
            )
        elif resolved_lang == "Hindi":
            content = (
                f"🔬 **पत्ती फोटो जांच परिणाम ({crop_name})**\n"
                f"- **संभावित रोग/कीट**: {d_name} (विश्वास स्तर: {conf}%)\n"
                f"- **प्रमुख लक्षण**: {', '.join(symptoms[:3]) or 'पत्तियों पर धब्बे या रंग परिवर्तन'}\n"
                f"- **जैविक व रोकथाम उपाय**: {treat.get('organic', 'प्रभावित पत्तियां हटाएं और नीम तेल/जैविक उपाय अपनाएं।')}\n"
                f"- **सुरक्षा निर्देश**: {treat.get('chemical', 'किसी भी रासायनिक स्प्रे से पहले नजदीकी KVK से पुष्टि जरूर करें।')}"
            )
        else:
            content = (
                f"🔬 **Leaf Photo Screening Result ({crop_name})**\n"
                f"- **Suspected Condition**: **{d_name}** (Model confidence: {conf}%)\n"
                f"- **Observed / Catalog Symptoms**: {'; '.join(symptoms[:3]) or 'Foliar lesions/discoloration'}\n"
                f"- **Organic / Cultural Care**: {treat.get('organic', 'Remove severely affected leaves, improve airflow, and follow IPM hygiene.')}\n"
                f"- **Prevention**: {treat.get('prevention', 'Use certified seed, avoid overhead evening watering, and monitor nearby plants.')}\n"
                f"- **Chemical Safety Note**: {treat.get('chemical', 'Confirm diagnosis with local KVK before spraying any registered product.')}"
            )
    else:
        guidance = diagnosis.get("guidance") or [
            "Upload a sharp, close-up photo of the affected leaf in good natural daylight.",
            "Mention the crop name, plant age, and whether spots are on older or new leaves.",
        ]
        content = (
            f"📷 **Photo Screening Needs Clarification**\n"
            f"- {diagnosis.get('message', 'The photo could not be matched confidently to a single disease.')}\n"
            f"- **Explanation**: {diagnosis.get('explanation', 'Clearer focus or crop details needed.')}\n\n"
            "**Next Steps:**\n" + "\n".join(f"- {g}" for g in guidance)
        )

    return {
        "type": "disease_analysis",
        "content": content,
        "diagnosis": diagnosis,
        "language": resolved_lang,
        "sources": [diagnosis.get("detectedVia", "AgroTech Vision Disease Screening Module")],
        "suggestions": [
            f"How to prevent {diagnosis.get('disease', 'this disease')} next season?",
            "Compare Organic IPM vs Chemical sprays",
        ],
        "source": "disease-vision-module",
        "model": diagnosis.get("detectedVia", "plant-disease-detector"),
    }
