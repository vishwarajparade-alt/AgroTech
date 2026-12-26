"""
AgroTech AI — Visual Reference Image Search Service

Provides verified agricultural reference images inside relevant AI answers
(crop identification, disease symptoms, irrigation methods, farming techniques, machinery).

Strict rules:
- Uses ONLY official configured image search APIs (`PEXELS_API_KEY`, `UNSPLASH_ACCESS_KEY`, `PIXABAY_API_KEY`).
- NEVER scrapes Google Images and NEVER invents fake URLs.
- Gracefully omits image suggestions (`[]`) when no provider key is configured or when the query
  does not benefit from visual reference.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any, Dict, List, Optional

import httpx

from config import PEXELS_API_KEY, PIXABAY_API_KEY, UNSPLASH_ACCESS_KEY, sync_backend_env

logger = logging.getLogger("agrotech.image_search")

_VISUAL_INTENT_RE = re.compile(
    r"what does|show me|how does|look like|identify|identification|appearance|"
    r"symptom|symptoms|blight|mildew|rust|wilt|mosaic|spot|curl|borer|aphid|thrips|"
    r"irrigation|drip|sprinkler|tractor|harvester|rotavator|planter|sprayer|mulch|greenhouse|hydroponic|"
    r"crop|plant|leaf|seed|soil preparation|trellis|grafting|pruning|"
    r"पत्ती|तस्वीर|फोटो|दिखता|लक्षण|सिंचाई|यंत्र|पाने|फोटो|लक्षणे|ठिबक|तुषार",
    re.IGNORECASE,
)


def is_image_search_configured() -> bool:
    sync_backend_env()
    return bool(
        os.getenv("PEXELS_API_KEY", PEXELS_API_KEY).strip()
        or os.getenv("UNSPLASH_ACCESS_KEY", UNSPLASH_ACCESS_KEY).strip()
        or os.getenv("PIXABAY_API_KEY", PIXABAY_API_KEY).strip()
    )


def get_image_provider_status() -> Dict[str, Any]:
    sync_backend_env()
    pexels = bool(os.getenv("PEXELS_API_KEY", PEXELS_API_KEY).strip())
    unsplash = bool(os.getenv("UNSPLASH_ACCESS_KEY", UNSPLASH_ACCESS_KEY).strip())
    pixabay = bool(os.getenv("PIXABAY_API_KEY", PIXABAY_API_KEY).strip())
    return {
        "configured": pexels or unsplash or pixabay,
        "providers": {
            "pexels": pexels,
            "unsplash": unsplash,
            "pixabay": pixabay,
        },
    }


def _extract_visual_search_query(query: str, matched_crops: Optional[List[Dict[str, Any]]] = None) -> Optional[str]:
    if not query or not _VISUAL_INTENT_RE.search(query):
        return None
    # Do not clutter live mandi price lookups with stock photos unless visual identification requested
    if re.search(r"\b(price|rate|mandi|bhav|msp|भाव|दर|किंमत)\b", query, re.IGNORECASE) and not re.search(
        r"identify|show|look like|symptom|variety", query, re.IGNORECASE
    ):
        return None

    crop_name = ""
    if matched_crops:
        crop_name = re.sub(r"\s*\(.*?\)", "", str(matched_crops[0].get("name") or "")).strip()

    q_lower = query.lower()
    if "drip" in q_lower or "ठिबक" in query:
        return "drip irrigation agriculture field"
    if "sprinkler" in q_lower or "तुषार" in query or "फव्वारा" in query:
        return "sprinkler irrigation farm field"
    if any(w in q_lower for w in ("tractor", "harvester", "rotavator", "sprayer", "machinery", "equipment")):
        return f"{crop_name} agricultural machinery farm equipment".strip()
    if any(w in q_lower for w in ("greenhouse", "polyhouse", "hydroponic")):
        return "greenhouse hydroponic farming crops"
    if any(w in q_lower for w in ("blight", "mildew", "rust", "spot", "curl", "symptom", "disease", "रोग")):
        return f"{crop_name or 'plant'} leaf disease agriculture".strip()
    if crop_name:
        return f"{crop_name} crop agriculture plant"

    # Extract concise English agricultural keywords if present
    ascii_words = re.findall(r"[a-zA-Z]{3,}", q_lower)
    stop = {"what", "when", "where", "which", "with", "that", "this", "from", "about", "how", "does", "look", "like", "show", "explain", "tell"}
    filtered = [w for w in ascii_words if w not in stop][:4]
    if filtered:
        return " ".join(filtered) + " agriculture"
    return None


async def search_relevant_images(
    query: str,
    matched_crops: Optional[List[Dict[str, Any]]] = None,
    limit: int = 3,
) -> List[Dict[str, str]]:
    """
    Fetch verified agricultural reference photos ONLY when a configured API key exists
    and the question naturally benefits from visual examples.
    """
    sync_backend_env()
    pexels_key = os.getenv("PEXELS_API_KEY", PEXELS_API_KEY).strip()
    unsplash_key = os.getenv("UNSPLASH_ACCESS_KEY", UNSPLASH_ACCESS_KEY).strip()
    pixabay_key = os.getenv("PIXABAY_API_KEY", PIXABAY_API_KEY).strip()

    if not (pexels_key or unsplash_key or pixabay_key):
        return []

    search_term = _extract_visual_search_query(query, matched_crops)
    if not search_term:
        return []

    limit = max(1, min(limit, 4))

    # 1. Pexels Official API
    if pexels_key:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                res = await client.get(
                    "https://api.pexels.com/v1/search",
                    headers={"Authorization": pexels_key},
                    params={"query": search_term, "per_page": limit, "orientation": "landscape"},
                )
            if res.status_code == 200:
                photos = res.json().get("photos") or []
                return [
                    {
                        "url": str((p.get("src") or {}).get("large") or (p.get("src") or {}).get("medium") or ""),
                        "thumbnail_url": str((p.get("src") or {}).get("medium") or ""),
                        "title": str(p.get("alt") or search_term).strip()[:100],
                        "source_name": "Pexels",
                        "source_url": str(p.get("url") or "https://www.pexels.com"),
                        "photographer": str(p.get("photographer") or "Pexels Contributor"),
                    }
                    for p in photos
                    if (p.get("src") or {}).get("medium")
                ]
        except Exception as exc:
            logger.warning("Pexels search error: %s", type(exc).__name__)

    # 2. Unsplash Official API
    if unsplash_key:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                res = await client.get(
                    "https://api.unsplash.com/search/photos",
                    headers={"Authorization": f"Client-ID {unsplash_key}", "Accept-Version": "v1"},
                    params={"query": search_term, "per_page": limit, "orientation": "landscape"},
                )
            if res.status_code == 200:
                photos = res.json().get("results") or []
                return [
                    {
                        "url": str((p.get("urls") or {}).get("regular") or (p.get("urls") or {}).get("small") or ""),
                        "thumbnail_url": str((p.get("urls") or {}).get("small") or ""),
                        "title": str(p.get("alt_description") or p.get("description") or search_term).strip()[:100],
                        "source_name": "Unsplash",
                        "source_url": str((p.get("links") or {}).get("html") or "https://unsplash.com"),
                        "photographer": str((p.get("user") or {}).get("name") or "Unsplash Photographer"),
                    }
                    for p in photos
                    if (p.get("urls") or {}).get("small")
                ]
        except Exception as exc:
            logger.warning("Unsplash search error: %s", type(exc).__name__)

    # 3. Pixabay Official API
    if pixabay_key:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                res = await client.get(
                    "https://pixabay.com/api/",
                    params={
                        "key": pixabay_key,
                        "q": search_term,
                        "image_type": "photo",
                        "per_page": max(3, limit),
                        "safesearch": "true",
                    },
                )
            if res.status_code == 200:
                hits = (res.json().get("hits") or [])[:limit]
                return [
                    {
                        "url": str(h.get("webformatURL") or ""),
                        "thumbnail_url": str(h.get("previewURL") or h.get("webformatURL") or ""),
                        "title": str(h.get("tags") or search_term).strip()[:100],
                        "source_name": "Pixabay",
                        "source_url": str(h.get("pageURL") or "https://pixabay.com"),
                        "photographer": str(h.get("user") or "Pixabay Contributor"),
                    }
                    for h in hits
                    if h.get("webformatURL")
                ]
        except Exception as exc:
            logger.warning("Pixabay search error: %s", type(exc).__name__)

    return []
