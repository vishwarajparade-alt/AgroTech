"""AgroTech AI — Session 8 Market Intelligence & Mandi Price Analysis Service.

Provides:
- Verified live AGMARKNET / data.gov.in commodity price fetching & safe fallback handling.
- Strict price & quantity unit conversions (`quintal`, `kg`, `tonne`) preserving original source units
  and rejecting unknown/ambiguous units.
- Mandi Comparison Engine integrating farmer-entered expenses and Session 7 actual harvest records
  (never confusing expected production with actual harvested quantity, and never inventing costs/distances).
- Location-aware nearby mandi discovery without guessing permissions or road distances.
- Chronological historical trend calculation separating live prices from history, and strictly refusing
  to fabricate future forecasts when historical data is insufficient.
- Watchlist evaluation & DB/JSON parity persistence support.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import math
import os
import re
import threading
import time
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import HTTPException

from config import DATA_GOV_IN_API_KEY
from services.crop_intelligence_service import CATALOG_ITEMS, resolve_catalog_crop
from services.harvest_planner_service import build_harvest_dashboard_summary

MANDI_PRICE_URL = "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070"
MANDI_PRICE_SOURCE_URL = "https://data.gov.in/catalog/current-daily-price-various-commodities-various-markets-mandi"
MANDI_SOURCE_NAME = "AGMARKNET / data.gov.in"
OSRM_ROUTE_BASE_URL = "https://router.project-osrm.org/route/v1/driving"
OSRM_PROVIDER_NAME = "OSRM / OpenStreetMap"
INSUFFICIENT_FORECAST_MESSAGE = "Insufficient historical data for a reliable price forecast."
MIN_HISTORICAL_POINTS_FOR_TREND_SIGNAL = 14
STALE_RECORD_DAYS = 14
LIVE_PRICE_CACHE_TTL_SECONDS = 180
LIVE_PRICE_EMPTY_CACHE_TTL_SECONDS = 30
LIVE_PRICE_CACHE_MAX_ENTRIES = 64

# NIC uproxy / Tyk gateway on api.data.gov.in drops connections carrying the default
# `python-httpx/*` User-Agent and stalls until ReadTimeout; explicit browser-like headers resolve it.
DATA_GOV_REQUEST_HEADERS: Dict[str, str] = {
    "User-Agent": "Mozilla/5.0 (compatible; AgroTechAI/1.0; +https://agrotech-xi-blond.vercel.app)",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-IN,en;q=0.9",
}
DATA_GOV_HTTP_TIMEOUT = httpx.Timeout(connect=10.0, read=20.0, write=10.0, pool=10.0)

_LIVE_PRICE_CACHE_LOCK = threading.Lock()
_LIVE_PRICE_CACHE: Dict[Tuple[Any, ...], Dict[str, Any]] = {}
_LIVE_PRICE_INFLIGHT: Dict[Tuple[Any, ...], asyncio.Task] = {}
_REAL_HTTPX_ASYNC_CLIENT = httpx.AsyncClient
_REAL_HTTPX_ASYNC_CLIENT_GET = httpx.AsyncClient.get
_ALLOW_MOCKED_CACHE = False


def _should_use_live_cache() -> bool:
    if _ALLOW_MOCKED_CACHE:
        return True
    return (
        httpx.AsyncClient is _REAL_HTTPX_ASYNC_CLIENT
        and httpx.AsyncClient.get is _REAL_HTTPX_ASYNC_CLIENT_GET
    )


def clear_live_market_cache() -> None:
    """Clear in-memory cached live AGMARKNET market snapshots."""
    with _LIVE_PRICE_CACHE_LOCK:
        _LIVE_PRICE_CACHE.clear()
        _LIVE_PRICE_INFLIGHT.clear()

_UNIT_ALIASES: Dict[str, str] = {
    "quintal": "quintal",
    "quintals": "quintal",
    "qtl": "quintal",
    "q": "quintal",
    "rs/quintal": "quintal",
    "inr/quintal": "quintal",
    "per quintal": "quintal",
    "kg": "kg",
    "kgs": "kg",
    "kilogram": "kg",
    "kilograms": "kg",
    "rs/kg": "kg",
    "per kg": "kg",
    "tonne": "tonne",
    "tonnes": "tonne",
    "t": "tonne",
    "metric tonne": "tonne",
    "metric tonnes": "tonne",
    "mt": "tonne",
    "per tonne": "tonne",
}

# Weight multiplier relative to 1 quintal (100 kg):
# 1 quintal = 100 kg, 1 tonne = 10 quintals = 1,000 kg.
_QUINTAL_PER_UNIT: Dict[str, float] = {
    "quintal": 1.0,
    "kg": 0.01,
    "tonne": 10.0,
}

# Helpful AGMARKNET commodity alias mappings when catalog name differs from AGMARKNET naming
_AGMARKNET_COMMODITY_ALIASES: Dict[str, str] = {
    "soybean": "Soyabean",
    "rice": "Paddy(Dhan)(Common)",
    "rice (paddy)": "Paddy(Dhan)(Common)",
    "chickpea": "Bengal Gram(Gram)(Whole)",
    "pigeon pea": "Arhar (Tur/Red Gram)(Whole)",
    "pigeon_pea": "Arhar (Tur/Red Gram)(Whole)",
    "green gram": "Green Gram (Moong)(Whole)",
    "black gram": "Black Gram (Urd Beans)(Whole)",
    "sorghum": "Jowar(Sorghum)",
    "pearl millet": "Bajra(Pearl Millet/Cumbu)",
    "finger millet": "Ragi (Finger Millet)",
    "green chilli": "Green Chilli",
    "citrus orange": "Orange",
}


# Verified APMC / major mandi reference coordinates (lat, lon) strictly for straight-line geodesic estimates.
# Never fabricated when a market is absent from verified data.
VERIFIED_MANDI_COORDS: Dict[str, Tuple[float, float]] = {
    "nashik": (19.9975, 73.7898),
    "lasalgaon": (20.1456, 74.2286),
    "pimpalgaon": (20.1684, 73.9896),
    "pune": (18.4875, 73.8685),
    "gultekdi": (18.4875, 73.8685),
    "latur": (18.4088, 76.5604),
    "akola": (20.7002, 77.0082),
    "amravati": (20.9320, 77.7523),
    "nagpur": (21.1458, 79.0882),
    "jalgaon": (21.0077, 75.5626),
    "solapur": (17.6599, 75.9064),
    "kolhapur": (16.7050, 74.2433),
    "satara": (17.6805, 74.0183),
    "sangli": (16.8524, 74.5815),
    "ahmadnagar": (19.0948, 74.7480),
    "ahmednagar": (19.0948, 74.7480),
    "aurangabad": (19.8762, 75.3433),
    "chhatrapati sambhajinagar": (19.8762, 75.3433),
    "vashi": (19.0771, 72.9986),
    "mumbai": (19.0771, 72.9986),
    "indore": (22.7196, 75.8577),
    "yavatmal": (20.3888, 78.1204),
    "wardha": (20.7453, 78.6022),
    "washim": (20.1119, 77.1319),
    "gondia": (21.4624, 80.1920),
    "bhandara": (21.1669, 79.6500),
    "chandrapur": (19.9615, 79.2961),
    "baramati": (18.1517, 74.5844),
    "malegaon": (20.5579, 74.5089),
}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute straight-line great-circle distance in km using the Haversine formula."""
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return round(2.0 * r * math.asin(min(1.0, math.sqrt(a))), 1)


def _parse_valid_coord(val: Any, min_val: float, max_val: float) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(str(val).strip())
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num) or num < min_val or num > max_val:
        return None
    return num


def resolve_verified_mandi_coords(row: Dict[str, Any]) -> Tuple[Optional[Tuple[float, float]], str]:
    """Return verified `(lat, lon)` from explicit row fields or matched APMC market name, never inventing unknowns."""
    row_lat = _parse_valid_coord(_field(row, "latitude"), -90.0, 90.0)
    row_lon = _parse_valid_coord(_field(row, "longitude"), -180.0, 180.0)
    if row_lat is not None and row_lon is not None:
        return (row_lat, row_lon), "upstream_record_coords"

    market_text = str(row.get("market") or "").strip().lower()
    if not market_text:
        return None, "unavailable"
    # Match longest/most-specific verified APMC token in the market name strictly
    for token in sorted(VERIFIED_MANDI_COORDS.keys(), key=len, reverse=True):
        if token in market_text:
            return VERIFIED_MANDI_COORDS[token], "verified_apmc_directory"
    return None, "unavailable"


def get_active_data_gov_key() -> str:
    """Resolve DATA_GOV_IN_API_KEY while respecting explicit empty env overrides in tests."""
    if "DATA_GOV_IN_API_KEY" in os.environ:
        return os.environ["DATA_GOV_IN_API_KEY"].strip()
    return (DATA_GOV_IN_API_KEY or "").strip()


def _field(record: Dict[str, Any], name: str) -> Any:
    return next((v for k, v in record.items() if str(k).casefold() == name.casefold()), None)


def _parse_price_number(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    cleaned = str(value).replace(",", "").strip()
    if not cleaned or cleaned in {"-", "--", "NA", "N/A", "null", "None"}:
        return None
    try:
        num = float(cleaned)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num) or num <= 0:
        return None
    return round(num, 2)


def normalize_weight_unit(raw_unit: Optional[str]) -> Optional[str]:
    """Return canonical weight unit (`quintal`, `kg`, `tonne`) or None when unknown/ambiguous."""
    cleaned = " ".join(str(raw_unit or "").strip().lower().split())
    if not cleaned:
        return None
    return _UNIT_ALIASES.get(cleaned)


def convert_price_value(price: Optional[float], source_unit: Optional[str], target_unit: str) -> Optional[float]:
    """
    Convert a price expressed per `source_unit` into price per `target_unit`.
    Rejects unknown/ambiguous units with HTTP 422 when explicitly requested by a caller.
    1 quintal = 100 kg; 1 tonne = 10 quintals = 1,000 kg.
    """
    if price is None:
        return None
    if not isinstance(price, (int, float)) or isinstance(price, bool) or not math.isfinite(price) or price < 0:
        raise HTTPException(status_code=422, detail="Price must be a non-negative finite number.")
    src = normalize_weight_unit(source_unit)
    tgt = normalize_weight_unit(target_unit)
    if not src or not tgt:
        raise HTTPException(
            status_code=422,
            detail=f"Cannot safely convert unknown or ambiguous price unit ('{source_unit}' -> '{target_unit}'). Supported weight units: quintal, kg, tonne.",
        )
    if src == tgt:
        return round(float(price), 2)
    # Price per quintal = price / _QUINTAL_PER_UNIT[src]
    price_per_quintal = float(price) / _QUINTAL_PER_UNIT[src]
    converted = price_per_quintal * _QUINTAL_PER_UNIT[tgt]
    return round(converted, 2)


def convert_quantity_to_unit(quantity: float, source_unit: Optional[str], target_unit: str) -> float:
    """Convert harvest/sale quantity cleanly from `source_unit` to `target_unit`."""
    if not isinstance(quantity, (int, float)) or isinstance(quantity, bool) or not math.isfinite(quantity) or quantity <= 0:
        raise HTTPException(status_code=422, detail="Quantity must be greater than 0.")
    src = normalize_weight_unit(source_unit)
    tgt = normalize_weight_unit(target_unit)
    if not src or not tgt:
        raise HTTPException(
            status_code=422,
            detail=f"Cannot convert unknown weight unit ('{source_unit}' -> '{target_unit}').",
        )
    if src == tgt:
        return round(float(quantity), 3)
    qty_quintals = float(quantity) * _QUINTAL_PER_UNIT[src]
    return round(qty_quintals / _QUINTAL_PER_UNIT[tgt], 3)


def _parse_arrival_date(raw_date: Any) -> Optional[date]:
    text = str(raw_date or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    return None


def _compute_freshness(arrival_iso: Optional[str], *, today: Optional[date] = None) -> Dict[str, Any]:
    parsed = _parse_arrival_date(arrival_iso)
    ref_today = today or datetime.now(timezone.utc).date()
    if not parsed:
        return {"status": "date_unavailable", "age_days": None, "is_stale": True, "label": "Date unavailable"}
    age = (ref_today - parsed).days
    if age <= 0:
        return {"status": "current", "age_days": 0, "is_stale": False, "label": "Current (today)"}
    if age <= 3:
        return {"status": "recent", "age_days": age, "is_stale": False, "label": f"{age} day(s) ago"}
    if age <= STALE_RECORD_DAYS:
        return {"status": "aged", "age_days": age, "is_stale": False, "label": f"{age} days ago (older quote)"}
    return {"status": "historical", "age_days": age, "is_stale": True, "label": f"{age} days old (historical, not current)"}


def _resolve_commodity_query_terms(commodity: str) -> List[str]:
    clean = re.sub(r"\s*\(.*?\)", "", (commodity or "").strip()).strip()
    low = clean.casefold()
    terms = [clean] if clean else []
    if low in _AGMARKNET_COMMODITY_ALIASES:
        alias = _AGMARKNET_COMMODITY_ALIASES[low]
        if alias not in terms:
            terms.append(alias)
    cat = resolve_catalog_crop(commodity)
    if cat:
        cat_clean = re.sub(r"\s*\(.*?\)", "", str(cat.get("name") or "")).strip()
        if cat_clean and cat_clean not in terms:
            terms.append(cat_clean)
        cid_low = str(cat.get("id") or "").replace("_", " ").casefold()
        if cid_low in _AGMARKNET_COMMODITY_ALIASES:
            alias = _AGMARKNET_COMMODITY_ALIASES[cid_low]
            if alias not in terms:
                terms.append(alias)
    return terms or [commodity.strip()]


def _normalize_mandi_row(
    row: Dict[str, Any],
    *,
    fallback_commodity: str,
    target_unit: Optional[str] = None,
    today: Optional[date] = None,
) -> Optional[Dict[str, Any]]:
    raw_unit_val = _field(row, "unit")
    if raw_unit_val is not None and str(raw_unit_val).strip():
        norm_unit = normalize_weight_unit(str(raw_unit_val))
        unit_known = norm_unit is not None
        source_unit_label = str(raw_unit_val).strip()
        unit_source = "source_field"
    else:
        # AGMARKNET 9ef84268 schema documents prices in Rs./Quintal when `unit` column is omitted
        norm_unit = "quintal"
        unit_known = True
        source_unit_label = "Rs/Quintal (AGMARKNET schema)"
        unit_source = "agmarknet_dataset_default"

    min_p = _parse_price_number(_field(row, "min_price"))
    max_p = _parse_price_number(_field(row, "max_price"))
    modal_p = _parse_price_number(_field(row, "modal_price"))
    if modal_p is None and min_p is None and max_p is None:
        return None

    arr_raw = str(_field(row, "arrival_date") or "").strip()
    arr_date = _parse_arrival_date(arr_raw)
    arr_iso = arr_date.isoformat() if arr_date else arr_raw
    freshness = _compute_freshness(arr_iso, today=today)

    converted_modal: Optional[Dict[str, Optional[float]]] = None
    converted_min: Optional[Dict[str, Optional[float]]] = None
    converted_max: Optional[Dict[str, Optional[float]]] = None
    display_price = modal_p
    display_unit = norm_unit or source_unit_label
    if unit_known and norm_unit:
        converted_modal = {
            "quintal": convert_price_value(modal_p, norm_unit, "quintal") if modal_p is not None else None,
            "kg": convert_price_value(modal_p, norm_unit, "kg") if modal_p is not None else None,
            "tonne": convert_price_value(modal_p, norm_unit, "tonne") if modal_p is not None else None,
        }
        converted_min = {
            "quintal": convert_price_value(min_p, norm_unit, "quintal") if min_p is not None else None,
            "kg": convert_price_value(min_p, norm_unit, "kg") if min_p is not None else None,
            "tonne": convert_price_value(min_p, norm_unit, "tonne") if min_p is not None else None,
        }
        converted_max = {
            "quintal": convert_price_value(max_p, norm_unit, "quintal") if max_p is not None else None,
            "kg": convert_price_value(max_p, norm_unit, "kg") if max_p is not None else None,
            "tonne": convert_price_value(max_p, norm_unit, "tonne") if max_p is not None else None,
        }
        if target_unit:
            tgt = normalize_weight_unit(target_unit)
            if tgt and modal_p is not None:
                display_price = converted_modal.get(tgt)
                display_unit = tgt

    record_type = "historical" if (freshness["status"] in {"historical", "date_unavailable"} or freshness["is_stale"]) else "current"
    upstream_lat = _parse_valid_coord(_field(row, "latitude"), -90.0, 90.0)
    upstream_lon = _parse_valid_coord(_field(row, "longitude"), -180.0, 180.0)

    out_row: Dict[str, Any] = {
        "state": str(_field(row, "state") or "").strip(),
        "district": str(_field(row, "district") or "").strip(),
        "market": str(_field(row, "market") or "").strip(),
        "commodity": str(_field(row, "commodity") or fallback_commodity).strip(),
        "variety": str(_field(row, "variety") or "").strip(),
        "grade": str(_field(row, "grade") or "").strip(),
        "arrival_date": arr_iso,
        "min_price": min_p,
        "max_price": max_p,
        "modal_price": modal_p,
        "source_unit": norm_unit or source_unit_label,
        "source_unit_label": source_unit_label,
        "unit_known": unit_known,
        "unit_source": unit_source,
        "display_unit": display_unit,
        "display_modal_price": display_price,
        "converted_modal_prices": converted_modal,
        "converted_min_prices": converted_min,
        "converted_max_prices": converted_max,
        "price_per_quintal": converted_modal.get("quintal") if converted_modal else None,
        "price_per_kg": converted_modal.get("kg") if converted_modal else None,
        "freshness": freshness,
        "record_type": record_type,
        "data_quality": {
            "source_name": MANDI_SOURCE_NAME,
            "arrival_date": arr_iso or None,
            "freshness_status": freshness["status"],
            "is_stale": freshness["is_stale"],
            "unit": norm_unit or source_unit_label,
            "unit_known": unit_known,
            "record_type": record_type,
        },
        "source": MANDI_SOURCE_NAME,
        "source_url": MANDI_PRICE_SOURCE_URL,
        "provenance": "verified_historical_mandi" if record_type == "historical" else "verified_live_mandi",
    }
    if upstream_lat is not None and upstream_lon is not None:
        out_row["_upstream_coords"] = (upstream_lat, upstream_lon)
    return out_row


def _build_unavailable_market_payload(
    *,
    configured: bool,
    status: str,
    commodity: str,
    state: Optional[str],
    district: Optional[str],
    fetched_at: str,
    target_unit: Optional[str],
    err_msg: str,
    upstream_http_status: Optional[int] = None,
) -> Dict[str, Any]:
    data_quality: Dict[str, Any] = {
        "source_name": MANDI_SOURCE_NAME,
        "retrieved_at": fetched_at,
        "latest_arrival_date": None,
        "unit": normalize_weight_unit(target_unit) or "quintal",
        "has_current_records": False,
        "has_historical_records": False,
        "freshness_status": "unavailable",
        "provider_status": status,
        "error": err_msg,
    }
    if upstream_http_status is not None:
        data_quality["upstream_http_status"] = upstream_http_status
    return {
        "configured": configured,
        "status": status,
        "commodity": commodity.strip(),
        "state": (state or "").strip() or None,
        "district": (district or "").strip() or None,
        "source": MANDI_SOURCE_NAME,
        "source_url": MANDI_PRICE_SOURCE_URL,
        "fetched_at": fetched_at,
        "data_quality": data_quality,
        "records": [],
        "message": err_msg,
    }


async def _get_agmarknet_with_retry(
    client: httpx.AsyncClient,
    params: Dict[str, Any],
    *,
    max_attempts: int = 2,
) -> Dict[str, Any]:
    """Fetch a single AGMARKNET page with bounded retry on transient timeout or 502/503/504."""
    for attempt in range(1, max_attempts + 1):
        try:
            resp = await client.get(MANDI_PRICE_URL, params=params)
            if getattr(resp, "status_code", 200) in {502, 503, 504} and attempt < max_attempts:
                await asyncio.sleep(0.25)
                continue
            resp.raise_for_status()
            payload = resp.json()
            return payload if isinstance(payload, dict) else {}
        except httpx.TimeoutException:
            if attempt < max_attempts:
                await asyncio.sleep(0.25)
                continue
            raise


async def _fetch_agmarknet_raw_records(
    *,
    api_key: str,
    terms: List[str],
    state: Optional[str],
    district: Optional[str],
    market: Optional[str],
    fetch_limit: int,
) -> Tuple[List[Dict[str, Any]], str]:
    raw_records: List[Dict[str, Any]] = []
    search_scope = "district" if district else "state" if state else "nationwide"
    async with httpx.AsyncClient(timeout=DATA_GOV_HTTP_TIMEOUT, headers=DATA_GOV_REQUEST_HEADERS) as client:
        for term in terms:
            base_params: Dict[str, Any] = {
                "api-key": api_key,
                "format": "json",
                "offset": 0,
                "limit": fetch_limit,
                "filters[commodity]": term,
            }
            params = {**base_params}
            if state and state.strip():
                params["filters[state]"] = state.strip()
            if district and district.strip():
                params["filters[district]"] = district.strip()
            if market and market.strip():
                params["filters[market]"] = market.strip()

            payload = await _get_agmarknet_with_retry(client, params)
            candidate = payload.get("records")
            raw_records = candidate if isinstance(candidate, list) else []

            if not raw_records and district and state:
                search_scope = "state"
                fallback_params = {**base_params, "filters[state]": state.strip()}
                payload2 = await _get_agmarknet_with_retry(client, fallback_params)
                candidate2 = payload2.get("records")
                raw_records = candidate2 if isinstance(candidate2, list) else []

            if raw_records:
                break
    return raw_records, search_scope


def _project_cached_records(
    base_records: List[Dict[str, Any]],
    *,
    variety: Optional[str],
    market: Optional[str],
    target_unit: Optional[str],
    preserve_upstream_coords: bool,
    limit: int,
) -> List[Dict[str, Any]]:
    variety_q = (variety or "").strip().casefold()
    market_q = (market or "").strip().casefold()
    tgt = normalize_weight_unit(target_unit) if target_unit else None
    projected: List[Dict[str, Any]] = []
    for row in base_records:
        if variety_q and variety_q not in str(row.get("variety") or "").casefold():
            continue
        if market_q and market_q not in str(row.get("market") or "").casefold():
            continue
        out = copy.deepcopy(row)
        if tgt and out.get("unit_known") and isinstance(out.get("converted_modal_prices"), dict):
            conv_val = out["converted_modal_prices"].get(tgt)
            if conv_val is not None:
                out["display_modal_price"] = conv_val
                out["display_unit"] = tgt
        if not preserve_upstream_coords:
            out.pop("_upstream_coords", None)
        projected.append(out)
        if len(projected) >= limit:
            break
    return projected


async def fetch_live_mandi_prices(
    *,
    commodity: str,
    variety: Optional[str] = None,
    state: Optional[str] = None,
    district: Optional[str] = None,
    market: Optional[str] = None,
    target_unit: Optional[str] = "quintal",
    limit: int = 100,
    preserve_upstream_coords: bool = False,
    bypass_cache: bool = False,
) -> Dict[str, Any]:
    """
    Fetch genuine AGMARKNET/data.gov.in commodity prices with safe TTL caching and request coalescing.
    Never logs or returns API keys, and never fabricates prices or substitutes historical snapshots as live quotes.
    """
    if target_unit and not normalize_weight_unit(target_unit):
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported display unit '{target_unit}'. Supported units: quintal, kg, tonne.",
        )

    api_key = get_active_data_gov_key()
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if not api_key:
        return _build_unavailable_market_payload(
            configured=False,
            status="api_key_missing",
            commodity=commodity,
            state=state,
            district=district,
            fetched_at=fetched_at,
            target_unit=target_unit,
            err_msg="Live market data is unavailable because DATA_GOV_IN_API_KEY is not configured on the backend.",
        )

    fetch_limit = max(20, min(limit, 200))
    terms = _resolve_commodity_query_terms(commodity)
    use_cache = _should_use_live_cache()
    key_digest = hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:16]
    cache_key: Tuple[Any, ...] = (
        key_digest,
        commodity.strip().casefold(),
        (state or "").strip().casefold(),
        (district or "").strip().casefold(),
        (market or "").strip().casefold(),
    )

    now_mono = time.monotonic()
    if use_cache and not bypass_cache:
        with _LIVE_PRICE_CACHE_LOCK:
            cached = _LIVE_PRICE_CACHE.get(cache_key)
            if cached and cached["expires_at"] > now_mono and cached["fetch_limit"] >= fetch_limit:
                clean_records = _project_cached_records(
                    cached["base_records"],
                    variety=variety,
                    market=market,
                    target_unit=target_unit,
                    preserve_upstream_coords=preserve_upstream_coords,
                    limit=limit,
                )
                has_current = any(r.get("record_type") == "current" for r in clean_records)
                has_hist = any(r.get("record_type") == "historical" for r in clean_records)
                latest_arr = next((r.get("arrival_date") for r in clean_records if r.get("arrival_date")), None)
                return {
                    "configured": True,
                    "status": "ok" if clean_records else "no_records",
                    "commodity": commodity.strip(),
                    "state": (state or "").strip() or None,
                    "district": (district or "").strip() or None,
                    "search_scope": cached["search_scope"] if clean_records else None,
                    "source": MANDI_SOURCE_NAME,
                    "source_url": MANDI_PRICE_SOURCE_URL,
                    "fetched_at": cached["fetched_at"],
                    "display_unit": normalize_weight_unit(target_unit) or "quintal",
                    "cache_hit": True,
                    "data_quality": {
                        "source_name": MANDI_SOURCE_NAME,
                        "retrieved_at": cached["fetched_at"],
                        "latest_arrival_date": latest_arr,
                        "unit": normalize_weight_unit(target_unit) or "quintal",
                        "has_current_records": has_current,
                        "has_historical_records": has_hist,
                        "freshness_status": (clean_records[0]["freshness"]["status"] if clean_records else "unavailable"),
                        "provider_status": "ok" if clean_records else "no_records",
                        "error": None,
                    },
                    "records": clean_records,
                    "count": len(clean_records),
                    "message": (
                        f"Loaded {len(clean_records)} verified market record(s) from {MANDI_SOURCE_NAME}."
                        if clean_records
                        else f"No matching AGMARKNET records found for '{commodity.strip()}'"
                        + (f" in {district or state}." if (district or state) else ".")
                    ),
                }

    inflight_key = (*cache_key, fetch_limit)
    created_task = False
    with _LIVE_PRICE_CACHE_LOCK:
        inflight_task = _LIVE_PRICE_INFLIGHT.get(inflight_key) if (use_cache and not bypass_cache) else None
        if inflight_task is None:
            inflight_task = asyncio.create_task(
                _fetch_agmarknet_raw_records(
                    api_key=api_key,
                    terms=terms,
                    state=state,
                    district=district,
                    market=market,
                    fetch_limit=fetch_limit,
                )
            )
            if use_cache:
                _LIVE_PRICE_INFLIGHT[inflight_key] = inflight_task
                created_task = True

    try:
        raw_records, search_scope = await asyncio.shield(inflight_task)
    except httpx.TimeoutException:
        return _build_unavailable_market_payload(
            configured=True,
            status="timeout",
            commodity=commodity,
            state=state,
            district=district,
            fetched_at=fetched_at,
            target_unit=target_unit,
            err_msg="The live market price service timed out. No prices were fabricated; please retry shortly.",
        )
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code if exc.response is not None else None
        if code in {401, 403}:
            err_msg = f"Live market API credentials were rejected by data.gov.in (HTTP {code}). No prices were fabricated."
        elif code == 429:
            err_msg = "The data.gov.in market API rate limit was temporarily exceeded (HTTP 429). Please retry shortly."
        else:
            err_msg = "Live market price source is currently unavailable or returned an error. No prices were fabricated."
        return _build_unavailable_market_payload(
            configured=True,
            status="source_unavailable",
            commodity=commodity,
            state=state,
            district=district,
            fetched_at=fetched_at,
            target_unit=target_unit,
            err_msg=err_msg,
            upstream_http_status=code,
        )
    except (httpx.HTTPError, ValueError):
        return _build_unavailable_market_payload(
            configured=True,
            status="source_unavailable",
            commodity=commodity,
            state=state,
            district=district,
            fetched_at=fetched_at,
            target_unit=target_unit,
            err_msg="Live market price source is currently unavailable or returned an error. No prices were fabricated.",
        )
    finally:
        if created_task:
            with _LIVE_PRICE_CACHE_LOCK:
                if _LIVE_PRICE_INFLIGHT.get(inflight_key) is inflight_task:
                    _LIVE_PRICE_INFLIGHT.pop(inflight_key, None)

    base_records: List[Dict[str, Any]] = []
    for row in raw_records:
        if not isinstance(row, dict):
            continue
        parsed = _normalize_mandi_row(row, fallback_commodity=commodity.strip(), target_unit="quintal")
        if parsed:
            base_records.append(parsed)

    base_records.sort(key=lambda r: (str(r.get("arrival_date") or ""), float(r.get("modal_price") or 0.0)), reverse=True)

    ttl = LIVE_PRICE_CACHE_TTL_SECONDS if base_records else LIVE_PRICE_EMPTY_CACHE_TTL_SECONDS
    if use_cache:
        with _LIVE_PRICE_CACHE_LOCK:
            if len(_LIVE_PRICE_CACHE) >= LIVE_PRICE_CACHE_MAX_ENTRIES:
                oldest_key = min(_LIVE_PRICE_CACHE, key=lambda k: _LIVE_PRICE_CACHE[k]["expires_at"])
                _LIVE_PRICE_CACHE.pop(oldest_key, None)
            _LIVE_PRICE_CACHE[cache_key] = {
                "base_records": base_records,
                "search_scope": search_scope,
                "fetched_at": fetched_at,
                "fetch_limit": fetch_limit,
                "expires_at": time.monotonic() + ttl,
            }

    clean_records = _project_cached_records(
        base_records,
        variety=variety,
        market=market,
        target_unit=target_unit,
        preserve_upstream_coords=preserve_upstream_coords,
        limit=limit,
    )

    has_current = any(r.get("record_type") == "current" for r in clean_records)
    has_hist = any(r.get("record_type") == "historical" for r in clean_records)
    latest_arr = next((r.get("arrival_date") for r in clean_records if r.get("arrival_date")), None)

    return {
        "configured": True,
        "status": "ok" if clean_records else "no_records",
        "commodity": commodity.strip(),
        "state": (state or "").strip() or None,
        "district": (district or "").strip() or None,
        "search_scope": search_scope if clean_records else None,
        "source": MANDI_SOURCE_NAME,
        "source_url": MANDI_PRICE_SOURCE_URL,
        "fetched_at": fetched_at,
        "display_unit": normalize_weight_unit(target_unit) or "quintal",
        "cache_hit": False,
        "data_quality": {
            "source_name": MANDI_SOURCE_NAME,
            "retrieved_at": fetched_at,
            "latest_arrival_date": latest_arr,
            "unit": normalize_weight_unit(target_unit) or "quintal",
            "has_current_records": has_current,
            "has_historical_records": has_hist,
            "freshness_status": (clean_records[0]["freshness"]["status"] if clean_records else "unavailable"),
            "provider_status": "ok" if clean_records else "no_records",
            "error": None,
        },
        "records": clean_records,
        "count": len(clean_records),
        "message": (
            f"Loaded {len(clean_records)} verified market record(s) from {MANDI_SOURCE_NAME}."
            if clean_records
            else f"No matching AGMARKNET records found for '{commodity.strip()}'"
            + (f" in {district or state}." if (district or state) else ".")
        ),
    }


def _extract_row_coords(row: Dict[str, Any]) -> Tuple[Optional[Tuple[float, float]], str]:
    up = row.pop("_upstream_coords", None)
    if isinstance(up, (list, tuple)) and len(up) == 2:
        return (float(up[0]), float(up[1])), "upstream_record_coords"
    return resolve_verified_mandi_coords(row)


def list_supported_market_crops(farmer: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Return catalog crops cleanly highlighting farmer's active/planned and harvested crops."""
    active_names = set()
    harvested_names = set()
    if farmer:
        for alloc in farmer.get("allocations") or []:
            if isinstance(alloc, dict) and alloc.get("cropName"):
                active_names.add(str(alloc["cropName"]).strip().casefold())
        h_recs = ((farmer.get("harvestData") or {}).get("records") or []) if isinstance(farmer.get("harvestData"), dict) else []
        for hr in h_recs:
            if isinstance(hr, dict) and hr.get("crop_name"):
                harvested_names.add(str(hr["crop_name"]).strip().casefold())

    crops: List[Dict[str, Any]] = []
    for item in CATALOG_ITEMS:
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        low = name.casefold()
        base_low = re.sub(r"\s*\(.*?\)", "", low).strip()
        on_farm = low in active_names or base_low in active_names or low in harvested_names or base_low in harvested_names
        crops.append({
            "id": item.get("id"),
            "name": name,
            "local_names": item.get("local_names") or "",
            "category": item.get("category_name") or item.get("category") or "",
            "icon": item.get("icon") or "🌾",
            "on_farmer_farm": on_farm,
            "has_harvest_record": low in harvested_names or base_low in harvested_names,
        })
    crops.sort(key=lambda c: (not c["has_harvest_record"], not c["on_farmer_farm"], c["name"]))
    return crops


def _validate_expense_amount(val: Any, *, field_name: str, max_val: float = 10_000_000.0) -> Optional[float]:
    if val is None or val == "":
        return None
    if isinstance(val, bool):
        raise HTTPException(status_code=422, detail=f"{field_name} must be a valid number.")
    try:
        num = float(val)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"{field_name} must be a valid number.") from exc
    if not math.isfinite(num) or num < 0 or num > max_val:
        raise HTTPException(status_code=422, detail=f"{field_name} must be between 0 and {max_val:,.0f}.")
    return round(num, 2)


def compare_mandis(
    *,
    commodity: str,
    market_records: List[Dict[str, Any]],
    quantity: Optional[float] = None,
    quantity_unit: Optional[str] = None,
    expenses_by_market: Optional[Dict[str, Dict[str, Any]]] = None,
    shared_expenses: Optional[Dict[str, Any]] = None,
    harvest_record: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Compare selling markets using verified market prices, actual harvested or entered quantity,
    and optional farmer-entered selling expenses. Never invents transport costs, commissions,
    market fees, or road distances.
    """
    effective_qty = quantity
    effective_unit = quantity_unit
    quantity_source = "farmer_entered" if quantity is not None else "unavailable"
    linked_harvest: Optional[Dict[str, Any]] = None

    if harvest_record:
        linked_harvest = {
            "id": harvest_record.get("id"),
            "allocation_id": harvest_record.get("allocation_id"),
            "crop_name": harvest_record.get("crop_name"),
            "variety": harvest_record.get("variety") or "",
            "plot_id": harvest_record.get("plot_id"),
            "plot_name": harvest_record.get("plot_name") or "",
            "harvest_date": harvest_record.get("harvest_date"),
            "round_number": harvest_record.get("round_number"),
            "actual_quantity": harvest_record.get("actual_quantity"),
            "quantity_unit": harvest_record.get("quantity_unit"),
            "quality_grade": harvest_record.get("quality_grade"),
        }
        if effective_qty is None:
            effective_qty = float(harvest_record["actual_quantity"])
            effective_unit = str(harvest_record.get("quantity_unit") or "quintals")
            quantity_source = "actual_harvest_record"

    norm_qty_unit: Optional[str] = None
    if effective_qty is not None:
        if not isinstance(effective_qty, (int, float)) or isinstance(effective_qty, bool) or not math.isfinite(effective_qty) or effective_qty <= 0:
            raise HTTPException(status_code=422, detail="Harvest or sale quantity must be greater than 0.")
        norm_qty_unit = normalize_weight_unit(effective_unit or "")
        if not norm_qty_unit:
            raise HTTPException(
                status_code=422,
                detail=f"Cannot convert unknown quantity unit '{effective_unit}'. Supported units: quintal, kg, tonne.",
            )

    comparisons: List[Dict[str, Any]] = []
    highest_modal_row: Optional[Dict[str, Any]] = None
    highest_net_row: Optional[Dict[str, Any]] = None

    for row in market_records:
        market_name = str(row.get("market") or row.get("name") or "").strip()
        if not market_name:
            continue
        raw_unit = row.get("source_unit") or row.get("unit")
        norm_price_unit = normalize_weight_unit(raw_unit)
        modal_p = row.get("modal_price")
        min_p = row.get("min_price")
        max_p = row.get("max_price")

        if modal_p is None or not norm_price_unit:
            continue

        modal_per_quintal = convert_price_value(float(modal_p), norm_price_unit, "quintal")

        # Resolve farmer-entered expenses for this mandi (per-market overrides shared)
        exp_input = {}
        if isinstance(shared_expenses, dict):
            exp_input.update(shared_expenses)
        if isinstance(expenses_by_market, dict) and isinstance(expenses_by_market.get(market_name), dict):
            exp_input.update(expenses_by_market[market_name])

        transport_cost = _validate_expense_amount(exp_input.get("transport_cost"), field_name="transport_cost")
        commission_pct = _validate_expense_amount(exp_input.get("commission_pct"), field_name="commission_pct", max_val=25.0)
        market_fee_pct = _validate_expense_amount(exp_input.get("market_fee_pct"), field_name="market_fee_pct", max_val=25.0)
        other_expenses = _validate_expense_amount(exp_input.get("other_selling_expenses"), field_name="other_selling_expenses")

        gross_est: Optional[float] = None
        commission_amt: Optional[float] = None
        market_fee_amt: Optional[float] = None
        total_expenses: Optional[float] = None
        net_realization: Optional[float] = None
        missing_inputs: List[str] = []

        if effective_qty is not None and norm_qty_unit:
            qty_in_price_unit = convert_quantity_to_unit(float(effective_qty), norm_qty_unit, norm_price_unit)
            gross_est = round(float(modal_p) * qty_in_price_unit, 2)
        else:
            missing_inputs.append("quantity")

        if transport_cost is None:
            missing_inputs.append("transport_cost")

        # Commission/fees can only be subtracted if percentage is explicitly supplied or marked 0 by the farmer
        if gross_est is not None:
            if commission_pct is not None:
                commission_amt = round(gross_est * (commission_pct / 100.0), 2)
            if market_fee_pct is not None:
                market_fee_amt = round(gross_est * (market_fee_pct / 100.0), 2)

        # Calculate net realization ONLY when gross estimate AND transport_cost are both provided
        if gross_est is not None and transport_cost is not None:
            total_expenses = round(
                transport_cost + (commission_amt or 0.0) + (market_fee_amt or 0.0) + (other_expenses or 0.0),
                2,
            )
            net_realization = round(gross_est - total_expenses, 2)

        entry = {
            "market": market_name,
            "district": row.get("district") or "",
            "state": row.get("state") or "",
            "commodity": row.get("commodity") or commodity,
            "variety": row.get("variety") or "",
            "grade": row.get("grade") or "",
            "arrival_date": row.get("arrival_date") or "",
            "freshness": row.get("freshness") or _compute_freshness(row.get("arrival_date")),
            "min_price": min_p,
            "max_price": max_p,
            "modal_price": float(modal_p),
            "price_unit": norm_price_unit,
            "modal_price_per_quintal": modal_per_quintal,
            "price_provenance": row.get("provenance") or "verified_live_mandi",
            "quantity_used": effective_qty,
            "quantity_unit": norm_qty_unit,
            "quantity_source": quantity_source,
            "gross_estimated_value": gross_est,
            "gross_provenance": "calculated_estimate" if gross_est is not None else "unavailable",
            "expenses": {
                "transport_cost": transport_cost,
                "commission_pct": commission_pct,
                "commission_amount": commission_amt,
                "market_fee_pct": market_fee_pct,
                "market_fee_amount": market_fee_amt,
                "other_selling_expenses": other_expenses,
                "total_known_expenses": total_expenses,
                "provenance": "farmer_entered" if transport_cost is not None else "unavailable",
            },
            "net_estimated_realization": net_realization,
            "net_status": "calculated" if net_realization is not None else "incomplete_inputs",
            "missing_for_net_calculation": missing_inputs,
            "distance_available": False,
            "distance_note": "Mandi distance is unavailable without a verified route lookup.",
        }
        comparisons.append(entry)

        if highest_modal_row is None or (entry["modal_price_per_quintal"] or 0) > (highest_modal_row["modal_price_per_quintal"] or 0):
            highest_modal_row = entry
        if net_realization is not None:
            if highest_net_row is None or net_realization > (highest_net_row["net_estimated_realization"] or float("-inf")):
                highest_net_row = entry

    comparisons.sort(
        key=lambda c: (
            c["net_estimated_realization"] if c["net_estimated_realization"] is not None else float("-inf"),
            c["modal_price_per_quintal"] or 0.0,
        ),
        reverse=True,
    )

    return {
        "commodity": commodity,
        "linked_harvest_record": linked_harvest,
        "comparisons": comparisons,
        "count": len(comparisons),
        "highest_modal_mandi": (
            {
                "market": highest_modal_row["market"],
                "modal_price": highest_modal_row["modal_price"],
                "price_unit": highest_modal_row["price_unit"],
                "note": "Highest reported modal price does NOT guarantee best net return after transport, grading deductions, and mandi fees.",
            }
            if highest_modal_row
            else None
        ),
        "highest_net_mandi": (
            {
                "market": highest_net_row["market"],
                "net_estimated_realization": highest_net_row["net_estimated_realization"],
                "gross_estimated_value": highest_net_row["gross_estimated_value"],
            }
            if highest_net_row
            else None
        ),
        "disclosure": (
            "Verified market modal prices are kept separate from farmer-entered expenses and calculated estimates. "
            "Net realization is computed only when quantity and transport cost are provided."
        ),
    }


def analyze_historical_trends(
    *,
    commodity: str,
    records: List[Dict[str, Any]],
    state: Optional[str] = None,
    district: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Build verified chronological price trends from retrieved records without mixing current
    single-snapshot prices with multi-day history or inventing future price forecasts.
    """
    dated_points: Dict[str, List[Dict[str, Any]]] = {}
    arrivals_by_date: Dict[str, float] = {}
    total_obs = 0
    for rec in records:
        arr = str(rec.get("arrival_date") or "").strip()
        p = rec.get("price_per_quintal") or rec.get("modal_price_per_quintal") or rec.get("modal_price")
        if arr and _parse_arrival_date(arr) and isinstance(p, (int, float)):
            dated_points.setdefault(arr, []).append(rec)
            total_obs += 1
            raw_arr_qty = rec.get("arrivals") or rec.get("arrival_quantity")
            if isinstance(raw_arr_qty, (int, float)) and math.isfinite(raw_arr_qty) and raw_arr_qty >= 0:
                arrivals_by_date[arr] = round(arrivals_by_date.get(arr, 0.0) + float(raw_arr_qty), 2)

    series: List[Dict[str, Any]] = []
    sorted_dates = sorted(dated_points.keys())
    for dt_str in sorted_dates:
        pts = dated_points[dt_str]
        modals = [float(x.get("price_per_quintal") or x.get("modal_price_per_quintal") or x.get("modal_price")) for x in pts]
        mins = [float(x["min_price"]) for x in pts if isinstance(x.get("min_price"), (int, float))]
        maxs = [float(x["max_price"]) for x in pts if isinstance(x.get("max_price"), (int, float))]
        series.append({
            "date": dt_str,
            "avg_modal_price_quintal": round(sum(modals) / len(modals), 2),
            "min_observed_price": round(min(mins), 2) if mins else round(min(modals), 2),
            "max_observed_price": round(max(maxs), 2) if maxs else round(max(modals), 2),
            "markets_count": len(pts),
        })

    if not series:
        return {
            "commodity": commodity,
            "state": state,
            "district": district,
            "source": MANDI_SOURCE_NAME,
            "history_available": False,
            "observation_count": 0,
            "series": [],
            "coverage_period": None,
            "missing_periods": [],
            "historical_high": None,
            "historical_low": None,
            "price_movement_pct": None,
            "volatility_pct": None,
            "price_std_dev_quintal": None,
            "volatility_label": "insufficient_data",
            "market_spread_quintal": None,
            "arrival_trend": {"available": False, "reason": "No market records retrieved."},
            "observed_historical_data": {"dates_count": 0, "observations": 0, "series": []},
            "calculated_indicators": {"sufficient_for_volatility": False},
            "correlation_disclaimer": "Observed historical indicators describe past trades only and never guarantee future prices.",
            "forecast_available": False,
            "forecast_message": INSUFFICIENT_FORECAST_MESSAGE,
            "forecast_points": [],
        }

    # Missing period detection (> 3 calendar days between observed arrival dates)
    missing_periods: List[Dict[str, Any]] = []
    for idx in range(1, len(sorted_dates)):
        prev_d = _parse_arrival_date(sorted_dates[idx - 1])
        cur_d = _parse_arrival_date(sorted_dates[idx])
        if prev_d and cur_d:
            gap = (cur_d - prev_d).days
            if gap > 3:
                missing_periods.append({
                    "from_date": sorted_dates[idx - 1],
                    "to_date": sorted_dates[idx],
                    "gap_days": gap,
                })

    all_modals = [pt["avg_modal_price_quintal"] for pt in series]
    hist_high = max(pt["max_observed_price"] for pt in series)
    hist_low = min(pt["min_observed_price"] for pt in series)
    movement_pct: Optional[float] = None
    if len(series) >= 2 and series[0]["avg_modal_price_quintal"] > 0:
        movement_pct = round(
            ((series[-1]["avg_modal_price_quintal"] - series[0]["avg_modal_price_quintal"]) / series[0]["avg_modal_price_quintal"]) * 100.0,
            2,
        )

    # Statistical price volatility (sample std dev & CoV) strictly when >= 3 distinct dates exist
    volatility_pct: Optional[float] = None
    std_dev_q: Optional[float] = None
    volatility_label = "insufficient_data"
    if len(all_modals) >= 3:
        mean_p = sum(all_modals) / len(all_modals)
        if mean_p > 0:
            var = sum((p - mean_p) ** 2 for p in all_modals) / (len(all_modals) - 1)
            std_dev_q = round(math.sqrt(var), 2)
            volatility_pct = round((std_dev_q / mean_p) * 100.0, 2)
            volatility_label = "low" if volatility_pct < 5.0 else ("moderate" if volatility_pct <= 15.0 else "high")

    latest_pts = dated_points[sorted_dates[-1]]
    latest_modals = [float(x.get("price_per_quintal") or x.get("modal_price_per_quintal") or x.get("modal_price")) for x in latest_pts]
    market_spread_q = round(max(latest_modals) - min(latest_modals), 2) if len(latest_modals) >= 2 else 0.0

    arrival_trend: Dict[str, Any]
    if len(arrivals_by_date) >= 2:
        arr_dates = sorted(arrivals_by_date.keys())
        first_a, last_a = arrivals_by_date[arr_dates[0]], arrivals_by_date[arr_dates[-1]]
        arr_chg = round(((last_a - first_a) / first_a) * 100.0, 2) if first_a > 0 else None
        arrival_trend = {"available": True, "change_pct": arr_chg, "dates_covered": len(arr_dates)}
    else:
        arrival_trend = {
            "available": False,
            "reason": "Upstream AGMARKNET price records did not report daily arrival tonnage across multiple dates.",
        }

    enough_for_forecast = len(series) >= MIN_HISTORICAL_POINTS_FOR_TREND_SIGNAL
    return {
        "commodity": commodity,
        "state": state,
        "district": district,
        "source": MANDI_SOURCE_NAME,
        "history_available": True,
        "observation_count": total_obs,
        "series": series,
        "coverage_period": {
            "start_date": series[0]["date"],
            "end_date": series[-1]["date"],
            "distinct_dates": len(series),
        },
        "missing_periods": missing_periods,
        "historical_high": hist_high,
        "historical_low": hist_low,
        "latest_avg_modal": all_modals[-1],
        "price_movement_pct": movement_pct,
        "volatility_pct": volatility_pct,
        "price_std_dev_quintal": std_dev_q,
        "volatility_label": volatility_label,
        "market_spread_quintal": market_spread_q,
        "arrival_trend": arrival_trend,
        "observed_historical_data": {
            "start_date": series[0]["date"],
            "end_date": series[-1]["date"],
            "distinct_dates": len(series),
            "observations": total_obs,
            "missing_periods_count": len(missing_periods),
        },
        "calculated_indicators": {
            "sufficient_for_volatility": len(all_modals) >= 3,
            "volatility_pct": volatility_pct,
            "volatility_label": volatility_label,
            "price_movement_pct": movement_pct,
            "market_spread_quintal": market_spread_q,
        },
        "correlation_disclaimer": "Observed historical price movement and volatility summarize past trades only and do NOT prove or guarantee future price direction.",
        "forecast_available": False,
        "forecast_message": (
            "Indicators summarize observed historical movement only (no guaranteed future price forecast)."
            if enough_for_forecast
            else INSUFFICIENT_FORECAST_MESSAGE
        ),
        "forecast_points": [],
    }


async def build_farmer_multi_crop_market_overview(
    farmer: Dict[str, Any],
    *,
    state: Optional[str] = None,
    district: Optional[str] = None,
    target_unit: str = "quintal",
    reference_date: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Build multi-crop market intelligence for all farmer crop allocations, integrating
    Session 8 harvest planners, unsold harvested quantities, genuine realized sales,
    and verified live market quotes without ever fabricating revenue or auto-marking sales.
    """
    harvest_dash = build_harvest_dashboard_summary(farmer, reference_date=reference_date)
    planners = harvest_dash.get("planners") or []
    records = harvest_dash.get("records") or []

    resolved_state = (state or "").strip() or (str(farmer.get("state") or "").strip() or None)
    resolved_district = (district or "").strip() or (str(farmer.get("district") or "").strip() or None)
    norm_unit = normalize_weight_unit(target_unit) or "quintal"

    # Group allocations by normalized commodity name so unique crops share market fetch efficiently
    allocs_by_crop: Dict[str, List[Dict[str, Any]]] = {}
    for p in planners:
        cname = str(p.get("crop_name") or "").strip()
        if not cname:
            continue
        key = cname.casefold()
        allocs_by_crop.setdefault(key, []).append(p)

    # Include any preserved standalone harvest crops if not already represented
    for rec in records:
        cname = str(rec.get("crop_name") or "").strip()
        if not cname:
            continue
        key = cname.casefold()
        if key not in allocs_by_crop:
            allocs_by_crop[key] = []

    crops_overview: List[Dict[str, Any]] = []
    # Cap upstream market queries per request cleanly
    for key, crop_planners in list(allocs_by_crop.items())[:8]:
        display_name = (
            str(crop_planners[0].get("crop_name"))
            if crop_planners
            else next((str(r.get("crop_name")) for r in records if str(r.get("crop_name") or "").casefold() == key), key.title())
        )
        live = await fetch_live_mandi_prices(
            commodity=display_name,
            state=resolved_state,
            district=resolved_district,
            target_unit=norm_unit,
            limit=50,
        )
        market_recs = live.get("records") or []
        trend = analyze_historical_trends(
            commodity=display_name,
            records=market_recs,
            state=resolved_state,
            district=resolved_district,
        )

        best_rec = market_recs[0] if market_recs else None
        modals_display = [r["display_modal_price"] for r in market_recs if r.get("display_modal_price") is not None]
        mins_conv = [
            (r.get("converted_min_prices") or {}).get(norm_unit)
            for r in market_recs
            if (r.get("converted_min_prices") or {}).get(norm_unit) is not None
        ]
        maxs_conv = [
            (r.get("converted_max_prices") or {}).get(norm_unit)
            for r in market_recs
            if (r.get("converted_max_prices") or {}).get(norm_unit) is not None
        ]

        # Session 8 harvest & financial totals across matching allocations
        total_harvested_dec = Decimal("0")
        total_unsold_dec = Decimal("0")
        total_sold_dec = Decimal("0")
        total_realized_rev_dec = Decimal("0")
        has_realized_sale = False
        approaching_or_harvested = False
        alloc_summaries = []

        for p in crop_planners:
            asum = p.get("actual_summary") or {}
            total_harvested_dec += Decimal(str(asum.get("total_actual_quintals") or 0))
            total_unsold_dec += Decimal(str(asum.get("total_remaining_quintals") or 0))
            total_sold_dec += Decimal(str(asum.get("total_sold_quintals") or 0))
            if asum.get("linked_realized_revenue_inr") is not None:
                has_realized_sale = True
                total_realized_rev_dec += Decimal(str(asum["linked_realized_revenue_inr"]))
            rcode = (p.get("readiness") or {}).get("code")
            if rcode in {"approaching_maturity", "harvest_window_open", "past_estimated_window", "harvest_completed"} or asum.get("record_count", 0) > 0:
                approaching_or_harvested = True
            alloc_summaries.append({
                "allocation_id": p.get("allocation_id"),
                "plot_id": p.get("plot_id"),
                "plot_name": p.get("plot_name"),
                "variety": p.get("variety") or "",
                "allocated_acres": p.get("allocated_acres"),
                "readiness_code": rcode,
                "readiness_label": (p.get("readiness") or {}).get("label"),
                "harvested_quintals": asum.get("total_actual_quintals", 0.0),
                "unsold_quintals": asum.get("total_remaining_quintals", 0.0),
                "realized_revenue_inr": asum.get("linked_realized_revenue_inr"),
            })

        total_unsold_q = float(total_unsold_dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        latest_modal_q = best_rec.get("price_per_quintal") if best_rec else None
        est_potential_val: Optional[float] = None
        if total_unsold_q > 0 and latest_modal_q is not None:
            est_potential_val = float(
                (Decimal(str(total_unsold_q)) * Decimal(str(latest_modal_q))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            )

        crops_overview.append({
            "commodity": display_name,
            "allocations": alloc_summaries,
            "approaching_or_harvested": approaching_or_harvested,
            "harvest_summary": {
                "total_harvested_quintals": float(total_harvested_dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                "unsold_harvested_quintals": total_unsold_q,
                "sold_quintals": float(total_sold_dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                "realized_sales_revenue_inr": (
                    float(total_realized_rev_dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                    if has_realized_sale
                    else None
                ),
                "estimated_potential_unsold_value_inr": est_potential_val,
                "potential_value_provenance": (
                    "estimated_market_modal_reference" if est_potential_val is not None else "unavailable"
                ),
                "financial_note": (
                    "Estimated potential unsold value uses latest reported AGMARKNET modal price for reference only; "
                    "actual realized sales revenue is tracked separately and never inferred from market prices."
                ),
            },
            "market_summary": {
                "configured": live["configured"],
                "status": live["status"],
                "message": live["message"],
                "source_name": MANDI_SOURCE_NAME,
                "retrieved_at": live["fetched_at"],
                "display_unit": norm_unit,
                "latest_modal_price": best_rec.get("display_modal_price") if best_rec else None,
                "latest_modal_per_quintal": latest_modal_q,
                "latest_modal_per_kg": best_rec.get("price_per_kg") if best_rec else None,
                "min_price": min(mins_conv) if mins_conv else None,
                "max_price": max(maxs_conv) if maxs_conv else None,
                "avg_modal_price": round(sum(modals_display) / len(modals_display), 2) if modals_display else None,
                "latest_market": best_rec.get("market") if best_rec else None,
                "latest_location": (
                    ", ".join(x for x in [best_rec.get("district"), best_rec.get("state")] if x)
                    if best_rec
                    else None
                ),
                "latest_arrival_date": best_rec.get("arrival_date") if best_rec else None,
                "freshness": best_rec.get("freshness") if best_rec else None,
                "record_type": best_rec.get("record_type") if best_rec else "unavailable",
                "markets_count": len(market_recs),
                "top_markets": [
                    {
                        "market": r.get("market"),
                        "district": r.get("district"),
                        "state": r.get("state"),
                        "variety": r.get("variety"),
                        "arrival_date": r.get("arrival_date"),
                        "display_modal_price": r.get("display_modal_price"),
                        "price_per_quintal": r.get("price_per_quintal"),
                        "price_per_kg": r.get("price_per_kg"),
                        "min_price": r.get("min_price"),
                        "max_price": r.get("max_price"),
                        "source_unit": r.get("source_unit"),
                        "freshness": r.get("freshness"),
                        "record_type": r.get("record_type"),
                    }
                    for r in market_recs[:5]
                ],
                "historical_movement_pct": trend.get("price_movement_pct"),
                "history_available": trend.get("history_available", False),
            },
        })

    return {
        "farmer_id": farmer.get("id"),
        "region": {"state": resolved_state, "district": resolved_district},
        "display_unit": norm_unit,
        "crops_count": len(crops_overview),
        "crops": crops_overview,
        "harvest_records": records,
        "financial_separation_notice": (
            "Harvested stock is never marked sold by market analysis. Realized sales revenue comes exclusively "
            "from confirmed Session 8/10 sale records."
        ),
    }


def get_active_osrm_url() -> str:
    return (os.environ.get("AGROTECH_OSRM_BASE_URL") or OSRM_ROUTE_BASE_URL).strip().rstrip("/")


async def fetch_mandi_route(
    *,
    market_name: str,
    state: Optional[str] = None,
    district: Optional[str] = None,
    mandi_latitude: Optional[float] = None,
    mandi_longitude: Optional[float] = None,
    farmer: Optional[Dict[str, Any]] = None,
    is_daily_use: bool = False,
) -> Dict[str, Any]:
    """
    Calculate route geometry, genuine driving road distance, and travel time via free OSRM
    when verified mandi coordinates and consented My Farm coordinates are both available.
    Never exposes raw farmer coordinates in responses and never fabricates routes or ETAs.
    """
    clean_market = " ".join(str(market_name or "").split()).strip()
    if not clean_market:
        raise HTTPException(status_code=422, detail="market name is required for route calculation.")

    # Resolve & validate target mandi coordinates strictly from verified sources
    m_lat: Optional[float] = None
    m_lon: Optional[float] = None
    coord_basis = "unavailable"
    if mandi_latitude is not None or mandi_longitude is not None:
        if mandi_latitude is None or mandi_longitude is None:
            raise HTTPException(status_code=422, detail="Both mandi_latitude and mandi_longitude must be supplied together.")
        m_lat = _parse_valid_coord(mandi_latitude, -90.0, 90.0)
        m_lon = _parse_valid_coord(mandi_longitude, -180.0, 180.0)
        if m_lat is None or m_lon is None:
            raise HTTPException(status_code=422, detail="Invalid mandi coordinates supplied.")
        coord_basis = "supplied_mandi_coords"
    else:
        coords, coord_basis = resolve_verified_mandi_coords({"market": clean_market, "district": district or ""})
        if coords:
            m_lat, m_lon = coords

    if m_lat is None or m_lon is None:
        return {
            "market": clean_market,
            "state": state,
            "district": district,
            "route_available": False,
            "status": "mandi_coordinates_unavailable",
            "provider": OSRM_PROVIDER_NAME,
            "mandi_coordinates_verified": False,
            "mandi_location": None,
            "straight_line_distance_km": None,
            "road_distance_km": None,
            "estimated_travel_minutes": None,
            "distance_type": "unavailable",
            "route_geometry": None,
            "message": f"Verified map coordinates are unavailable for '{clean_market}'; route cannot be computed without fabricated coordinates.",
        }

    mandi_loc = {"latitude": m_lat, "longitude": m_lon, "source": coord_basis}

    if is_daily_use:
        return {
            "market": clean_market,
            "state": state,
            "district": district,
            "route_available": False,
            "status": "daily_use_private",
            "provider": OSRM_PROVIDER_NAME,
            "mandi_coordinates_verified": True,
            "mandi_location": mandi_loc,
            "straight_line_distance_km": None,
            "road_distance_km": None,
            "estimated_travel_minutes": None,
            "distance_type": "unavailable",
            "route_geometry": None,
            "message": "Saved farm coordinates are protected in Daily Use mode. Switch to My Farm mode to calculate routes from your farm.",
        }

    if not farmer:
        return {
            "market": clean_market,
            "state": state,
            "district": district,
            "route_available": False,
            "status": "authentication_required",
            "provider": OSRM_PROVIDER_NAME,
            "mandi_coordinates_verified": True,
            "mandi_location": mandi_loc,
            "straight_line_distance_km": None,
            "road_distance_km": None,
            "estimated_travel_minutes": None,
            "distance_type": "unavailable",
            "route_geometry": None,
            "message": "Sign in under My Farm mode with saved farm location permission to compute driving routes.",
        }

    perm = str(farmer.get("locationPermissionStatus") or farmer.get("locationPermission") or "").strip().lower()
    if perm in {"denied", "unavailable"}:
        return {
            "market": clean_market,
            "state": state,
            "district": district,
            "route_available": False,
            "status": "location_permission_denied",
            "provider": OSRM_PROVIDER_NAME,
            "mandi_coordinates_verified": True,
            "mandi_location": mandi_loc,
            "straight_line_distance_km": None,
            "road_distance_km": None,
            "estimated_travel_minutes": None,
            "distance_type": "unavailable",
            "route_geometry": None,
            "message": "Farm location permission is denied or unavailable; route calculation is disabled to respect your privacy.",
        }

    f_lat = _parse_valid_coord(farmer.get("latitude"), -90.0, 90.0)
    f_lon = _parse_valid_coord(farmer.get("longitude"), -180.0, 180.0)
    if f_lat is None or f_lon is None:
        return {
            "market": clean_market,
            "state": state,
            "district": district,
            "route_available": False,
            "status": "farmer_coordinates_unavailable",
            "provider": OSRM_PROVIDER_NAME,
            "mandi_coordinates_verified": True,
            "mandi_location": mandi_loc,
            "straight_line_distance_km": None,
            "road_distance_km": None,
            "estimated_travel_minutes": None,
            "distance_type": "unavailable",
            "route_geometry": None,
            "message": "No saved farm coordinates found. Enable GPS location in My Farm Profile to compute straight-line or road routes.",
        }

    straight_km = haversine_km(f_lat, f_lon, m_lat, m_lon)
    osrm_url = f"{get_active_osrm_url()}/{f_lon:.6f},{f_lat:.6f};{m_lon:.6f},{m_lat:.6f}"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(osrm_url, params={"overview": "full", "geometries": "geojson"})
            resp.raise_for_status()
            payload = resp.json()
    except (httpx.TimeoutException, httpx.HTTPError, ValueError):
        return {
            "market": clean_market,
            "state": state,
            "district": district,
            "route_available": False,
            "status": "routing_unavailable",
            "provider": OSRM_PROVIDER_NAME,
            "mandi_coordinates_verified": True,
            "mandi_location": mandi_loc,
            "straight_line_distance_km": straight_km,
            "road_distance_km": None,
            "estimated_travel_minutes": None,
            "distance_type": "straight_line_haversine",
            "route_geometry": None,
            "message": "Driving route service is temporarily unavailable; displaying straight-line geodesic distance only (not road distance).",
        }

    routes = payload.get("routes") if isinstance(payload, dict) else None
    if not isinstance(payload, dict) or payload.get("code") != "Ok" or not isinstance(routes, list) or not routes:
        return {
            "market": clean_market,
            "state": state,
            "district": district,
            "route_available": False,
            "status": "routing_unavailable",
            "provider": OSRM_PROVIDER_NAME,
            "mandi_coordinates_verified": True,
            "mandi_location": mandi_loc,
            "straight_line_distance_km": straight_km,
            "road_distance_km": None,
            "estimated_travel_minutes": None,
            "distance_type": "straight_line_haversine",
            "route_geometry": None,
            "message": "No driving route returned by OSRM; showing straight-line distance only.",
        }

    top = routes[0] if isinstance(routes[0], dict) else {}
    dist_m = top.get("distance")
    dur_s = top.get("duration")
    raw_geom = top.get("geometry") if isinstance(top.get("geometry"), dict) else {}
    raw_coords = raw_geom.get("coordinates") if isinstance(raw_geom.get("coordinates"), list) else []

    if not isinstance(dist_m, (int, float)) or not math.isfinite(dist_m) or dist_m < 0:
        return {
            "market": clean_market,
            "state": state,
            "district": district,
            "route_available": False,
            "status": "routing_unavailable",
            "provider": OSRM_PROVIDER_NAME,
            "mandi_coordinates_verified": True,
            "mandi_location": mandi_loc,
            "straight_line_distance_km": straight_km,
            "road_distance_km": None,
            "estimated_travel_minutes": None,
            "distance_type": "straight_line_haversine",
            "route_geometry": None,
            "message": "Routing provider returned incomplete route metrics; showing straight-line distance only.",
        }

    # Privacy protection: coarsen/anonymize the first vertex (origin proximity) to 2 decimal places
    # so raw farmer coordinates are never exposed in serialized JSON responses.
    safe_coords: List[List[float]] = []
    for idx, pt in enumerate(raw_coords):
        if isinstance(pt, (list, tuple)) and len(pt) >= 2:
            lon_v = _parse_valid_coord(pt[0], -180.0, 180.0)
            lat_v = _parse_valid_coord(pt[1], -90.0, 90.0)
            if lon_v is None or lat_v is None:
                continue
            if idx == 0 or (abs(lon_v - f_lon) < 0.002 and abs(lat_v - f_lat) < 0.002):
                safe_coords.append([round(lon_v, 2), round(lat_v, 2)])
            else:
                safe_coords.append([round(lon_v, 5), round(lat_v, 5)])

    road_km = round(float(dist_m) / 1000.0, 2)
    eta_min = round(float(dur_s) / 60.0, 1) if isinstance(dur_s, (int, float)) and math.isfinite(dur_s) and dur_s >= 0 else None

    return {
        "market": clean_market,
        "state": state,
        "district": district,
        "route_available": True,
        "status": "ok",
        "provider": OSRM_PROVIDER_NAME,
        "mandi_coordinates_verified": True,
        "mandi_location": mandi_loc,
        "straight_line_distance_km": straight_km,
        "road_distance_km": road_km,
        "estimated_travel_minutes": eta_min,
        "distance_type": "driving_road_route",
        "route_geometry": {"type": "LineString", "coordinates": safe_coords} if safe_coords else None,
        "message": (
            f"Driving route via {OSRM_PROVIDER_NAME}: {road_km} km"
            + (f" (~{round(eta_min)} min)" if eta_min is not None else "")
            + f" vs {straight_km} km straight-line distance."
        ),
    }


def classify_market_evidence(
    records: List[Dict[str, Any]],
    trend: Dict[str, Any],
    *,
    provider_status: str = "ok",
) -> Dict[str, Any]:
    """
    Classify market evidence quality transparently using freshness and observation counts.
    Never manufactures synthetic numerical confidence percentages.
    """
    obs_count = int(trend.get("observation_count") or len(records))
    distinct_dates = int((trend.get("coverage_period") or {}).get("distinct_dates") or 0)
    has_current = any(r.get("record_type") == "current" for r in records)
    has_historical = any(r.get("record_type") == "historical" for r in records)
    latest_arr = next((r.get("arrival_date") for r in records if r.get("arrival_date")), None)

    if provider_status != "ok" or not records:
        return {
            "code": "insufficient_evidence",
            "label": "Insufficient Evidence",
            "criteria_summary": "No verified AGMARKNET market quotes were retrieved for this crop and filter.",
            "observation_count": 0,
            "distinct_dates": 0,
            "latest_arrival_date": None,
            "has_current_records": False,
            "has_historical_records": False,
        }

    if not has_current:
        return {
            "code": "stale_market_data",
            "label": "Stale Market Data",
            "criteria_summary": (
                f"Retrieved {obs_count} record(s) across {distinct_dates} date(s), but all arrival dates are "
                f"older than {STALE_RECORD_DAYS} days or undated; not reliable as current live prices."
            ),
            "observation_count": obs_count,
            "distinct_dates": distinct_dates,
            "latest_arrival_date": latest_arr,
            "has_current_records": False,
            "has_historical_records": has_historical or True,
        }

    if distinct_dates >= 7 and obs_count >= 5:
        return {
            "code": "strong_historical_evidence",
            "label": "Strong Historical Evidence",
            "criteria_summary": (
                f"Current market quotes exist alongside {obs_count} verified observations across "
                f"{distinct_dates} distinct trading dates."
            ),
            "observation_count": obs_count,
            "distinct_dates": distinct_dates,
            "latest_arrival_date": latest_arr,
            "has_current_records": True,
            "has_historical_records": has_historical,
        }

    return {
        "code": "limited_historical_evidence",
        "label": "Limited Historical Evidence",
        "criteria_summary": (
            f"Current quote(s) available (latest {latest_arr or 'recent'}), but only {distinct_dates} distinct date(s) "
            f"and {obs_count} observation(s) exist (< 7 trading days or < 5 observations)."
        ),
        "observation_count": obs_count,
        "distinct_dates": distinct_dates,
        "latest_arrival_date": latest_arr,
        "has_current_records": True,
        "has_historical_records": has_historical,
    }


async def build_selling_decision_intelligence(
    *,
    commodity: str,
    state: Optional[str] = None,
    district: Optional[str] = None,
    market: Optional[str] = None,
    farmer: Optional[Dict[str, Any]] = None,
    is_daily_use: bool = False,
    allocation_id: Optional[str] = None,
    harvest_record_id: Optional[str] = None,
    reference_date: Optional[str] = None,
    transport_cost: Optional[float] = None,
    bypass_cache: bool = False,
) -> Dict[str, Any]:
    """
    Build transparent, non-fabricated Market Timing & Selling Decision Intelligence
    combining verified AGMARKNET history, evidence classification, Session 8 harvest/stock,
    Session 9/10 mandi options, and Session 5/8 actual expenses vs sales separation.
    """
    clean_commodity = commodity.strip()
    if transport_cost is not None:
        transport_cost = _validate_expense_amount(transport_cost, field_name="transport_cost")

    # Enforce strict Daily Use privacy vs explicit My Farm IDs
    active_farmer = None if is_daily_use else farmer
    if is_daily_use and (allocation_id or harvest_record_id):
        raise HTTPException(
            status_code=403,
            detail="Private allocation or harvest-linked timing intelligence requires My Farm mode.",
        )

    eff_state = (state or "").strip() or (str(active_farmer.get("state") or "").strip() if active_farmer else None) or None
    eff_district = (district or "").strip() or (str(active_farmer.get("district") or "").strip() if active_farmer else None) or None

    live = await fetch_live_mandi_prices(
        commodity=clean_commodity,
        state=eff_state,
        district=eff_district,
        market=market,
        target_unit="quintal",
        limit=200,
        bypass_cache=bypass_cache,
    )
    records = live.get("records") or []
    trend = analyze_historical_trends(
        commodity=clean_commodity,
        records=records,
        state=eff_state,
        district=eff_district,
    )
    evidence = classify_market_evidence(records, trend, provider_status=live["status"])

    current_recs = [r for r in records if r.get("record_type") == "current"]
    best_current_rec = (
        max(current_recs, key=lambda r: float(r.get("price_per_quintal") or r.get("modal_price") or 0.0))
        if current_recs
        else None
    )
    lowest_current_rec = (
        min(current_recs, key=lambda r: float(r.get("price_per_quintal") or r.get("modal_price") or 0.0))
        if current_recs
        else None
    )

    # Resolve My Farm Session 8 Harvest + Session 5 Expense & Realized Sales Context
    harvest_context: Dict[str, Any] = {
        "mode": "daily_use_public" if is_daily_use or not active_farmer else "my_farm",
        "allocation_matched": False,
        "allocation_id": None,
        "expected_harvest_date": None,
        "readiness_code": None,
        "readiness_label": None,
        "actual_harvested_quintals": None,
        "sold_quintals": None,
        "unsold_harvested_quintals": None,
        "stock_status": "not_linked",
    }
    financial_context: Dict[str, Any] = {
        "historical_estimated_market_value_inr": None,
        "estimated_potential_unsold_value_inr": None,
        "actual_realized_sales_revenue_inr": None,
        "actual_recorded_expenses_inr": None,
        "estimated_budget_cost_inr": None,
        "realized_net_cash_position_inr": None,
        "separation_notice": (
            "Estimated market values of unsold or planned crops are strictly separated from actual "
            "realized sales revenue and recorded expenses. Potential value is never reported as profit."
        ),
    }

    if active_farmer:
        from services.farm_financial_report_service import (
            _collect_actual_farming_expenses,
            _extract_estimated_crop_reference,
            extract_crop_sales,
        )

        h_dash = build_harvest_dashboard_summary(active_farmer, reference_date=reference_date)
        planners = h_dash.get("planners") or []
        all_h_recs = h_dash.get("records") or []
        target_tok = clean_commodity.casefold()

        if allocation_id:
            matched_planner = next((p for p in planners if str(p.get("allocation_id") or "") == allocation_id.strip()), None)
            if not matched_planner:
                raise HTTPException(status_code=404, detail=f"Crop allocation '{allocation_id}' was not found in your farm profile.")
            matched_planners = [matched_planner]
        else:
            matched_planners = [
                p for p in planners
                if target_tok in str(p.get("crop_name") or "").casefold()
                or str(p.get("crop_name") or "").casefold() in target_tok
            ]

        linked_h_rec: Optional[Dict[str, Any]] = None
        if harvest_record_id:
            linked_h_rec = next((r for r in all_h_recs if str(r.get("id") or "") == harvest_record_id.strip()), None)
            if not linked_h_rec:
                raise HTTPException(status_code=404, detail=f"Harvest record '{harvest_record_id}' was not found in your farm profile.")

        total_harv_dec = Decimal("0")
        total_unsold_dec = Decimal("0")
        total_sold_dec = Decimal("0")
        total_realized_dec = Decimal("0")
        has_real_sale = False
        first_planner = matched_planners[0] if matched_planners else None

        if linked_h_rec:
            total_harv_dec = Decimal(str(linked_h_rec.get("actual_quantity_quintals") or 0))
            total_unsold_dec = Decimal(str(linked_h_rec.get("remaining_quantity_quintals") or 0))
            total_sold_dec = Decimal(str(linked_h_rec.get("sold_quantity_quintals") or 0))
        elif matched_planners:
            for p in matched_planners:
                asum = p.get("actual_summary") or {}
                total_harv_dec += Decimal(str(asum.get("total_actual_quintals") or 0))
                total_unsold_dec += Decimal(str(asum.get("total_remaining_quintals") or 0))
                total_sold_dec += Decimal(str(asum.get("total_sold_quintals") or 0))

        # Genuine realized sales revenue matching crop (or allocation)
        sales_list = extract_crop_sales(active_farmer)
        matching_sales = [
            s for s in sales_list
            if (allocation_id and str(s.get("allocation_id") or "") == allocation_id.strip())
            or (not allocation_id and (
                target_tok in str(s.get("crop_name") or "").casefold()
                or str(s.get("crop_name") or "").casefold() in target_tok
            ))
        ]
        if matching_sales:
            has_real_sale = True
            for s in matching_sales:
                total_realized_dec += Decimal(str(s.get("total_sale_amount") or 0))

        # Session 5 actual recorded cultivation expenses matching crop
        exp_index = _collect_actual_farming_expenses(active_farmer)
        matching_exp_entries = [
            e for e in exp_index.get("entries", [])
            if target_tok in str(e.get("crop_name") or "").casefold()
            or str(e.get("crop_name") or "").casefold() in target_tok
        ]
        actual_exp_total = (
            float(sum((Decimal(str(e["amount"])) for e in matching_exp_entries), Decimal("0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
            if matching_exp_entries
            else None
        )

        # Optional budget estimate reference
        alloc_obj = next(
            (a for a in (active_farmer.get("allocations") or []) if first_planner and str(a.get("id") or "") == str(first_planner.get("allocation_id") or "")),
            None,
        )
        est_ref = _extract_estimated_crop_reference(active_farmer, alloc_obj) if alloc_obj else {}

        harv_q = float(total_harv_dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        unsold_q = float(total_unsold_dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        sold_q = float(total_sold_dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

        if first_planner or linked_h_rec:
            stock_status = (
                "unsold_stock_available"
                if unsold_q > 0
                else ("already_sold" if harv_q > 0 else "pre_harvest_not_ready")
            )
            hw = (first_planner or {}).get("harvest_window") or {}
            rd = (first_planner or {}).get("readiness") or {}
            harvest_context.update({
                "allocation_matched": True,
                "allocation_id": (first_planner or {}).get("allocation_id") or (linked_h_rec or {}).get("allocation_id"),
                "expected_harvest_date": hw.get("farmer_expected_harvest_date") or hw.get("expected_mid_date") or hw.get("expected_window_start"),
                "readiness_code": rd.get("code"),
                "readiness_label": rd.get("label"),
                "actual_harvested_quintals": harv_q,
                "sold_quintals": sold_q,
                "unsold_harvested_quintals": unsold_q,
                "stock_status": stock_status,
            })

            latest_curr_q = best_current_rec.get("price_per_quintal") if best_current_rec else None
            hist_avg_q = trend.get("latest_avg_modal")
            realized_rev_val = float(total_realized_dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) if has_real_sale else None

            financial_context.update({
                "historical_estimated_market_value_inr": (
                    float((Decimal(str(unsold_q)) * Decimal(str(hist_avg_q))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                    if (unsold_q > 0 and hist_avg_q is not None)
                    else None
                ),
                "estimated_potential_unsold_value_inr": (
                    float((Decimal(str(unsold_q)) * Decimal(str(latest_curr_q))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                    if (unsold_q > 0 and latest_curr_q is not None)
                    else None
                ),
                "actual_realized_sales_revenue_inr": realized_rev_val,
                "actual_recorded_expenses_inr": actual_exp_total,
                "estimated_budget_cost_inr": est_ref.get("estimated_cost") if isinstance(est_ref, dict) else None,
                "realized_net_cash_position_inr": (
                    round(realized_rev_val - actual_exp_total, 2)
                    if (realized_rev_val is not None and actual_exp_total is not None)
                    else None
                ),
            })

    # Market comparison snapshot (verified quotes + optional straight-line distance + explicit transport only)
    perm_ok = False
    f_lat: Optional[float] = None
    f_lon: Optional[float] = None
    if active_farmer:
        perm = str(active_farmer.get("locationPermissionStatus") or active_farmer.get("locationPermission") or "").strip().lower()
        if perm not in {"denied", "unavailable"}:
            f_lat = _parse_valid_coord(active_farmer.get("latitude"), -90.0, 90.0)
            f_lon = _parse_valid_coord(active_farmer.get("longitude"), -180.0, 180.0)
            perm_ok = f_lat is not None and f_lon is not None

    mandi_options: List[Dict[str, Any]] = []
    seen_mkt = set()
    unsold_for_calc = harvest_context.get("unsold_harvested_quintals")
    qty_calc = unsold_for_calc if (isinstance(unsold_for_calc, (int, float)) and unsold_for_calc > 0) else None
    for rec in current_recs or records:
        mkt = str(rec.get("market") or "").strip()
        if not mkt or mkt.casefold() in seen_mkt:
            continue
        seen_mkt.add(mkt.casefold())
        modal_q = rec.get("price_per_quintal") or rec.get("modal_price")
        m_coords, _ = resolve_verified_mandi_coords(rec)
        dist_km = haversine_km(f_lat, f_lon, m_coords[0], m_coords[1]) if (perm_ok and f_lat is not None and f_lon is not None and m_coords) else None
        gross_est = round(float(modal_q) * qty_calc, 2) if (qty_calc and modal_q) else None
        net_est = round(gross_est - transport_cost, 2) if (gross_est is not None and transport_cost is not None) else None
        mandi_options.append({
            "market": mkt,
            "district": rec.get("district") or "",
            "state": rec.get("state") or "",
            "modal_price_quintal": modal_q,
            "modal_price_per_kg": rec.get("price_per_kg"),
            "min_price": rec.get("min_price"),
            "max_price": rec.get("max_price"),
            "arrival_date": rec.get("arrival_date"),
            "record_type": rec.get("record_type"),
            "freshness": rec.get("freshness"),
            "straight_line_distance_km": dist_km,
            "transport_cost_used": transport_cost,
            "estimated_gross_value_inr": gross_est,
            "estimated_net_realization_inr": net_est,
        })
        if len(mandi_options) >= 5:
            break

    # Deterministic, transparent Selling Decision Rule Engine
    ev_code = evidence["code"]
    mov_pct = trend.get("price_movement_pct")
    vol_pct = trend.get("volatility_pct")
    # Compare spread strictly across distinct current markets (never across historical dates of the same mandi)
    distinct_curr_modals = [
        float(m["modal_price_quintal"])
        for m in mandi_options
        if m.get("record_type") == "current" and isinstance(m.get("modal_price_quintal"), (int, float))
    ]
    spread_q = round(max(distinct_curr_modals) - min(distinct_curr_modals), 2) if len(distinct_curr_modals) >= 2 else 0.0
    best_mkt_opt = max(
        (m for m in mandi_options if m.get("record_type") == "current" and m.get("modal_price_quintal")),
        key=lambda m: float(m["modal_price_quintal"]),
        default=None,
    )
    low_mkt_opt = min(
        (m for m in mandi_options if m.get("record_type") == "current" and m.get("modal_price_quintal")),
        key=lambda m: float(m["modal_price_quintal"]),
        default=None,
    )
    best_q = float(best_mkt_opt["modal_price_quintal"]) if best_mkt_opt else 0.0
    low_q = float(low_mkt_opt["modal_price_quintal"]) if low_mkt_opt else 0.0
    spread_pct = round(((best_q - low_q) / low_q) * 100.0, 2) if (best_q > 0 and low_q > 0 and best_q >= low_q) else 0.0

    important_risks = [
        "Historical price trends summarize past trades only and never guarantee future mandi rates.",
        "Final buyer payout depends on moisture, grading deductions, transport cost, and APMC fees.",
    ]
    if transport_cost is None:
        important_risks.append("Transport expense was not entered, so highest quoted modal price may not yield highest net return.")

    stock_state = harvest_context.get("stock_status")
    if ev_code in {"insufficient_evidence", "stale_market_data"}:
        decision = "insufficient_evidence"
        decision_label = "Insufficient Current Evidence"
        why = (
            "No current market quotes (within 14 days) are available from AGMARKNET to justify an active buy/sell timing call. "
            + evidence["criteria_summary"]
        )
        important_risks.append("Do not rely on stale or absent quotes as live selling rates.")
    elif stock_state == "pre_harvest_not_ready":
        decision = "monitor_prices"
        decision_label = "Monitor Prices (Crop Not Yet Harvested)"
        why = (
            f"Your {clean_commodity} allocation has no recorded harvested stock yet (readiness: {harvest_context.get('readiness_label') or 'growing'}). "
            "AgroTech AI never recommends selling unharvested crops as available stock; track current mandi quotes while preparing harvest."
        )
    elif stock_state == "already_sold":
        decision = "monitor_prices"
        decision_label = "Monitor Prices (Recorded Harvest Already Sold)"
        why = (
            "All recorded actual harvest stock for this crop has already been marked sold or committed in sales records. "
            "Review market quotes strictly for price benchmarking."
        )
    elif len(distinct_curr_modals) >= 2 and (spread_pct >= 8.0 or spread_q >= 250.0) and best_mkt_opt and low_mkt_opt:
        decision = "compare_another_mandi"
        decision_label = "Compare Another Mandi"
        why = (
            f"Current quotes show a {spread_pct}% spread across mandis "
            f"({best_mkt_opt['market']} at ₹{best_mkt_opt['modal_price_quintal']}/qtl vs "
            f"{low_mkt_opt['market']} at ₹{low_mkt_opt['modal_price_quintal']}/qtl). "
            "Compare net realization after entering actual transport costs before dispatching."
        )
    elif ev_code == "strong_historical_evidence" and mov_pct is not None and mov_pct >= 5.0 and (vol_pct is None or vol_pct <= 15.0):
        decision = "consider_waiting"
        decision_label = "Consider Waiting (Monitor Short-Term Strength)"
        why = (
            f"Observed modal prices moved +{mov_pct}% across {evidence['distinct_dates']} trading days with "
            f"{trend.get('volatility_label', 'measured')} volatility ({vol_pct}%). Holding briefly may capture upside if safe dry storage is available."
        )
        important_risks.append("Prices can reverse quickly during arrival surges, and storage/moisture shrinkage reduces weight.")
    elif mov_pct is not None and mov_pct <= -3.0:
        decision = "sell_now"
        decision_label = "Consider Selling Now (Observed Downward Drift)"
        why = (
            f"Observed modal prices eased {mov_pct}% over the recorded period ({evidence['latest_arrival_date']}). "
            "Compare verified nearby mandis and consider dispatching ready unsold stock if net realization meets your target."
        )
    else:
        decision = "monitor_prices"
        decision_label = "Monitor Prices"
        why = (
            f"Current quotes are active ({best_current_rec['market']}: ₹{best_current_rec['price_per_quintal']}/qtl on {best_current_rec['arrival_date']}), "
            f"with {evidence['label'].lower()} and no strong directional breakout ({mov_pct if mov_pct is not None else 'N/A'}%). Watch daily arrivals closely."
        )

    return {
        "commodity": clean_commodity,
        "region": {"state": eff_state, "district": eff_district, "market": market},
        "mode": harvest_context["mode"],
        "recommendation": {
            "code": decision,
            "label": decision_label,
            "why_recommended": why,
            "important_risks": important_risks,
            "no_guaranteed_outcome_notice": "Guidance reflects observed market history and farm records only — future prices and profits are never guaranteed.",
        },
        "evidence_quality": evidence,
        "evidence_used": {
            "source_name": MANDI_SOURCE_NAME,
            "retrieved_at": live["fetched_at"],
            "provider_status": live["status"],
            "records_considered": len(records),
            "current_records_count": len(current_recs),
            "historical_records_count": len(records) - len(current_recs),
            "observation_count": trend.get("observation_count", 0),
            "coverage_period": trend.get("coverage_period"),
            "missing_periods": trend.get("missing_periods", []),
            "volatility_pct": vol_pct,
            "volatility_label": trend.get("volatility_label"),
            "price_movement_pct": mov_pct,
            "market_spread_quintal": spread_q,
        },
        "trend": trend,
        "mandi_comparison": mandi_options,
        "harvest_context": harvest_context,
        "financial_context": financial_context,
    }
