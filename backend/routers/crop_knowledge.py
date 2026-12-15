import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query

router = APIRouter(prefix="/api/knowledge", tags=["crop knowledge"])

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "crop_catalog.json"


def _load_catalog() -> List[Dict[str, Any]]:
    if DATA_FILE.exists():
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return []


CROP_CATALOG: List[Dict[str, Any]] = _load_catalog()
CROP_BY_ID: Dict[str, Dict[str, Any]] = {c["id"]: c for c in CROP_CATALOG}

# Backward compatibility dictionary for chat.py
CROP_GUIDES: Dict[str, Dict[str, Any]] = {}
for crop in CROP_CATALOG:
    cid = crop.get("id", "").lower()
    cname = crop.get("name", "").lower()
    guide = {
        "crop": crop.get("name", ""),
        "category": crop.get("category", ""),
        "summary": crop.get("summary", ""),
        "care": f"Soil: {crop.get('soil', {}).get('type', '')}. Water: {crop.get('water', {}).get('requirement', '')}. Fertilizer: {crop.get('fertilizer', {}).get('npk', '')}. Yield: {crop.get('harvesting', {}).get('expected_yield', '')}.",
        "season": crop.get("season", ""),
        "soil": crop.get("soil", {}).get("type", ""),
        "water": crop.get("water", {}).get("requirement", ""),
        "stages": crop.get("water", {}).get("critical_stages", []),
        "full_crop": crop,
    }
    CROP_GUIDES[cid] = guide
    if cname and cname != cid:
        CROP_GUIDES[cname] = guide


CATEGORY_META = [
    {"id": "all", "label": "All Crops, Vegetables & Fruits", "icon": "🌿"},
    {"id": "field_crop", "label": "🌾 Field Crops & Grains", "icon": "🌾"},
    {"id": "vegetable", "label": "🥕 Vegetables", "icon": "🥕"},
    {"id": "fruit", "label": "🍎 Fruits", "icon": "🍎"},
]


def _matches_category(crop_cat: str, target: str) -> bool:
    if not target or target.lower() in ("all", "*"):
        return True
    target = target.lower().strip()
    if target in ("field_crop", "crop", "crops", "field_crops", "grain", "grains"):
        return crop_cat == "field_crop"
    if target in ("vegetable", "vegetables", "veg"):
        return crop_cat == "vegetable"
    if target in ("fruit", "fruits"):
        return crop_cat == "fruit"
    return crop_cat == target


@router.get("/categories")
def get_categories():
    """Return available crop categories with current counts."""
    counts = {"all": len(CROP_CATALOG), "field_crop": 0, "vegetable": 0, "fruit": 0}
    for c in CROP_CATALOG:
        cat = c.get("category", "")
        if cat in counts:
            counts[cat] += 1

    categories = []
    for meta in CATEGORY_META:
        cid = meta["id"]
        categories.append({
            "id": cid,
            "label": meta["label"],
            "icon": meta["icon"],
            "count": counts.get(cid, 0),
        })
    return {"categories": categories, "total": len(CROP_CATALOG)}


@router.get("/names")
def list_crop_names(
    category: Optional[str] = Query(default=None, description="Filter by category (all, field_crop, vegetable, fruit)"),
    q: Optional[str] = Query(default=None, description="Search term for crop names"),
):
    """
    Lightweight endpoint returning names and chips for quick UI rendering and search.
    """
    results = []
    cat_str = category if isinstance(category, str) else None
    query = q.casefold().strip() if isinstance(q, str) and q.strip() else None

    for c in CROP_CATALOG:
        crop_cat = c.get("category", "")
        if not _matches_category(crop_cat, cat_str or "all"):
            continue

        name = c.get("name", "")
        local_names = c.get("local_names", "")
        searchable_text = f"{name} {local_names} {c.get('sub_category', '')} {crop_cat}".casefold()

        if query and query not in searchable_text:
            continue

        results.append({
            "id": c.get("id"),
            "name": name,
            "local_names": local_names,
            "category": crop_cat,
            "category_name": c.get("category_name", ""),
            "sub_category": c.get("sub_category", ""),
            "icon": c.get("icon", "🌱"),
            "season": c.get("season", ""),
            "duration": c.get("duration", ""),
            "water_need": c.get("water_need", ""),
            "expected_yield": c.get("harvesting", {}).get("expected_yield", ""),
        })

    return {"count": len(results), "items": results}


@router.get("/crops")
def list_crop_guides(
    category: Optional[str] = Query(default=None, description="Filter by category (all, field_crop, vegetable, fruit)"),
    q: Optional[str] = Query(default=None, description="Search crop names or guide text"),
):
    """Browse comprehensive crop, vegetable, and fruit guides for farmers."""
    filtered = []
    cat_str = category if isinstance(category, str) else None
    query = q.casefold().strip() if isinstance(q, str) and q.strip() else None

    for crop in CROP_CATALOG:
        if not _matches_category(crop.get("category", ""), cat_str or "all"):
            continue

        if query:
            # Match anywhere in name, local name, summary, soil, fertilizer, pest, or varieties
            full_str = json.dumps(crop, ensure_ascii=False).casefold()
            if query not in full_str:
                continue

        filtered.append(crop)

    # Calculate category summary counts
    cat_counts = {"all": len(CROP_CATALOG), "field_crop": 0, "vegetable": 0, "fruit": 0}
    for c in CROP_CATALOG:
        ccat = c.get("category", "")
        if ccat in cat_counts:
            cat_counts[ccat] += 1

    return {
        "count": len(filtered),
        "total": len(CROP_CATALOG),
        "categories": [
            {"id": "all", "label": "All", "count": cat_counts["all"]},
            {"id": "field_crop", "label": "🌾 Field Crops & Grains", "count": cat_counts["field_crop"]},
            {"id": "vegetable", "label": "🥕 Vegetables", "count": cat_counts["vegetable"]},
            {"id": "fruit", "label": "🍎 Fruits", "count": cat_counts["fruit"]},
        ],
        "note": "Complete farmer agricultural advisory with soil, seed, water, fertilizer, and pest management.",
        "crops": filtered,
    }


@router.get("/crops/{crop_id}")
def get_crop_detail(crop_id: str):
    """Fetch complete agricultural advisory details for a specific crop, vegetable, or fruit by ID or name."""
    clean_id = crop_id.casefold().strip().replace("-", "_").replace(" ", "_")

    # Match by exact id
    if clean_id in CROP_BY_ID:
        return CROP_BY_ID[clean_id]

    # Match by crop name or alias
    for crop in CROP_CATALOG:
        cid = crop.get("id", "").casefold()
        cname = crop.get("name", "").casefold()
        local = crop.get("local_names", "").casefold()
        if clean_id in (cid, cname) or clean_id in cname or clean_id in local:
            return crop

    # Try matching without underscores
    clean_no_score = clean_id.replace("_", "")
    for crop in CROP_CATALOG:
        if crop.get("id", "").replace("_", "").casefold() == clean_no_score:
            return crop

    raise HTTPException(
        status_code=404,
        detail=f"Crop '{crop_id}' not found in knowledge base. Available crops can be browsed at /api/knowledge/names.",
    )
