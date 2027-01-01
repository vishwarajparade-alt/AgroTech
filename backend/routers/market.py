"""AgroTech AI — Session 8 Market Intelligence, Mandi Comparison & Watchlist Router."""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, Tuple

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field

from database import is_database_configured
from routers import farmer as farmer_router
from routers.farmer import get_authenticated_farmer
from services.farmer_db import db_update_farmer_profile
from services.market_intelligence_service import (
    MANDI_PRICE_SOURCE_URL,
    MANDI_SOURCE_NAME,
    _extract_row_coords,
    _parse_valid_coord,
    analyze_historical_trends,
    build_farmer_multi_crop_market_overview,
    build_selling_decision_intelligence,
    compare_mandis,
    convert_price_value,
    fetch_live_mandi_prices,
    fetch_mandi_route,
    haversine_km,
    list_supported_market_crops,
    normalize_weight_unit,
)

router = APIRouter(prefix="/api/market", tags=["market"])

NON_GUARANTEE_NOTICE = (
    "Reported AGMARKNET modal prices reflect recent wholesale trades and do NOT guarantee "
    "your realized selling price after grading deductions, moisture cuts, transport, or mandi fees."
)

MAX_WATCHLIST_ITEMS = 25


class MandiRouteRequest(BaseModel):
    market: str = Field(..., min_length=1, max_length=120)
    commodity: Optional[str] = Field(default=None, max_length=100)
    state: Optional[str] = Field(default=None, max_length=80)
    district: Optional[str] = Field(default=None, max_length=80)
    mandi_latitude: Optional[float] = Field(default=None)
    mandi_longitude: Optional[float] = Field(default=None)
    mode: Optional[Literal["daily_use", "my_farm"]] = None


class MandiCompareRequest(BaseModel):
    commodity: str = Field(..., min_length=1, max_length=100)
    variety: Optional[str] = Field(default=None, max_length=100)
    state: Optional[str] = Field(default=None, max_length=80)
    district: Optional[str] = Field(default=None, max_length=80)
    display_unit: str = Field(default="quintal", max_length=24)
    quantity: Optional[float] = Field(default=None)
    quantity_unit: Optional[str] = Field(default=None, max_length=24)
    harvest_record_id: Optional[str] = Field(default=None, max_length=64)
    shared_expenses: Optional[Dict[str, Any]] = None
    expenses_by_market: Optional[Dict[str, Dict[str, Any]]] = None
    mandis: Optional[List[Dict[str, Any]]] = None
    mode: Optional[Literal["daily_use", "my_farm"]] = None


class WatchlistCreateRequest(BaseModel):
    commodity: str = Field(..., min_length=1, max_length=100)
    variety: Optional[str] = Field(default="", max_length=100)
    state: Optional[str] = Field(default=None, max_length=80)
    district: Optional[str] = Field(default=None, max_length=80)
    market: Optional[str] = Field(default=None, max_length=100)
    target_price: Optional[float] = Field(default=None)
    unit: str = Field(default="quintal", max_length=24)
    notes: Optional[str] = Field(default="", max_length=300)
    mode: Optional[Literal["daily_use", "my_farm"]] = None


def _resolve_effective_mode(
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


def _assert_my_farm_market_access(
    farmer: Optional[Dict[str, Any]],
    *,
    request_mode: Optional[str] = None,
    header_mode: Optional[str] = None,
) -> None:
    if _resolve_effective_mode(farmer, request_mode=request_mode, header_mode=header_mode) == "daily_use":
        raise HTTPException(
            status_code=403,
            detail="Private farmer watchlists, farm allocations, and harvest-linked market intelligence require My Farm mode.",
        )


def _optional_authenticated_farmer(authorization: Optional[str]) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    """Resolve authenticated farmer when an Authorization header is supplied; return (None, None) when omitted."""
    if not authorization or not authorization.strip():
        return None, None
    _, user_email, farmer = get_authenticated_farmer(authorization)
    if farmer and not is_database_configured():
        farmer = farmer_router._enrich_json_profile(farmer)
    return user_email, farmer


def _resolve_non_precise_location(
    *,
    farmer: Optional[Dict[str, Any]],
    req_state: Optional[str],
    req_district: Optional[str],
    location_confirmed: Optional[bool],
) -> Dict[str, Any]:
    """Determine state/district safely without leaking GPS coordinates or ignoring denied permission."""
    clean_state = (req_state or "").strip() or None
    clean_district = (req_district or "").strip() or None
    if clean_state or clean_district:
        return {
            "state": clean_state,
            "district": clean_district,
            "location_source": "manual_query",
            "requires_manual_selection": False,
            "permission_respected": True,
            "note": "Using manually selected market state/district filter.",
        }

    if not farmer:
        return {
            "state": None,
            "district": None,
            "location_source": "unfiltered",
            "requires_manual_selection": False,
            "permission_respected": True,
            "note": "Select a state or district to narrow mandis, or log in to apply your saved farm district.",
        }

    perm = str(farmer.get("locationPermissionStatus") or farmer.get("locationPermission") or "").strip().lower()
    saved_state = str(farmer.get("state") or "").strip() or None
    saved_district = str(farmer.get("district") or "").strip() or None
    loc_source = str(farmer.get("locationSource") or "").strip().lower()

    if location_confirmed is False or (perm in {"denied", "unavailable"} and location_confirmed is not True):
        return {
            "state": None,
            "district": None,
            "location_source": "permission_denied",
            "requires_manual_selection": True,
            "permission_respected": True,
            "note": "Location permission is disabled; please choose a state or district manually to filter nearby mandis.",
        }

    if (saved_state or saved_district) and (
        location_confirmed is True or perm == "granted" or loc_source == "manual" or perm == ""
    ):
        return {
            "state": saved_state,
            "district": saved_district,
            "location_source": "farmer_saved_profile",
            "requires_manual_selection": False,
            "permission_respected": True,
            "note": "Using saved non-precise farm state/district without exposing coordinates.",
        }

    return {
        "state": None,
        "district": None,
        "location_source": "unconfirmed",
        "requires_manual_selection": bool(saved_state or saved_district),
        "permission_respected": True,
        "note": "Confirm your location or enter state/district manually to filter mandis.",
    }


def _extract_watchlist(farmer: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = farmer.get("marketWatchlist")
    return [dict(item) for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []


def _save_watchlist_for_farmer(authorization: Optional[str], next_items_fn) -> Tuple[str, List[Dict[str, Any]], Any]:
    """Persist marketWatchlist updates cleanly across SQLite/MySQL and JSON fallback."""
    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        existing = _extract_watchlist(farmer)
        next_items, extra_result = next_items_fn(farmer, existing)
        db_update_farmer_profile(user_email, {"marketWatchlist": next_items})
        return user_email, next_items, extra_result

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        existing = _extract_watchlist(farmer)
        next_items, extra_result = next_items_fn(farmer, existing)
        farmer["marketWatchlist"] = next_items
        farmers[user_email] = farmer
        if farmer.get("mobile"):
            farmers[farmer["mobile"]] = farmer
        farmer_router.save_farmers(farmers)
        return user_email, next_items, extra_result


@router.get("/budget-reference")
async def get_budget_market_reference(
    commodity: str = Query(..., min_length=1, max_length=100),
    state: Optional[str] = Query(default=None, max_length=80),
    district: Optional[str] = Query(default=None, max_length=80),
):
    """Preserved endpoint used by AI Chat enrichment and Budget Optimizer to inspect live AGMARKNET modal prices."""
    live = await fetch_live_mandi_prices(
        commodity=commodity,
        state=state,
        district=district,
        target_unit="quintal",
        limit=50,
    )
    records = live.get("records") or []
    modals = sorted(float(r["modal_price"]) for r in records if isinstance(r.get("modal_price"), (int, float)))
    median_modal = None
    if modals:
        mid = len(modals) // 2
        median_modal = modals[mid] if len(modals) % 2 == 1 else round((modals[mid - 1] + modals[mid]) / 2.0, 2)

    return {
        "configured": live["configured"],
        "status": live["status"],
        "source": live["source"],
        "source_url": live["source_url"],
        "search_scope": live.get("search_scope"),
        "median_modal_price": median_modal,
        "records": records[:20],
        "message": live.get("message"),
    }


@router.get("/prices")
async def get_market_prices(
    commodity: str = Query(..., min_length=1, max_length=100),
    variety: Optional[str] = Query(default=None, max_length=100),
    state: Optional[str] = Query(default=None, max_length=80),
    district: Optional[str] = Query(default=None, max_length=80),
    market: Optional[str] = Query(default=None, max_length=100),
    unit: str = Query(default="quintal", max_length=24),
    limit: int = Query(default=100, ge=1, le=200),
    refresh: bool = Query(default=False),
):
    """Return live AGMARKNET commodity prices with freshness metadata, unit conversion, and non-fabricated errors."""
    norm_unit = normalize_weight_unit(unit)
    if not norm_unit:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported display unit '{unit}'. Supported units: quintal, kg, tonne.",
        )

    result = await fetch_live_mandi_prices(
        commodity=commodity,
        variety=variety,
        state=state,
        district=district,
        market=market,
        target_unit=norm_unit,
        limit=limit,
        bypass_cache=refresh,
    )
    varieties = sorted({str(r.get("variety") or "").strip() for r in result.get("records") or [] if r.get("variety")})
    return {
        **result,
        "available_varieties": varieties,
        "non_guarantee_notice": NON_GUARANTEE_NOTICE,
    }


@router.get("/crops")
def get_market_crops(
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Return supported crops from catalog, highlighting authenticated farmer's crops only in My Farm mode."""
    _, farmer = _optional_authenticated_farmer(authorization)
    effective_mode = _resolve_effective_mode(farmer, request_mode=mode, header_mode=x_app_mode)
    exposed_farmer = None if effective_mode == "daily_use" else farmer
    crops = list_supported_market_crops(exposed_farmer)
    return {"crops": crops, "count": len(crops)}


@router.get("/farm-overview")
async def get_farmer_market_overview(
    state: Optional[str] = Query(default=None, max_length=80),
    district: Optional[str] = Query(default=None, max_length=80),
    unit: str = Query(default="quintal", max_length=24),
    reference_date: Optional[str] = Query(default=None),
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Return multi-crop market intelligence linked read-only with farmer's Session 8 harvest and sales records (My Farm only)."""
    _, _, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_market_access(farmer, request_mode=mode, header_mode=x_app_mode)
    if farmer and not is_database_configured():
        farmer = farmer_router._enrich_json_profile(farmer)
    norm_unit = normalize_weight_unit(unit)
    if not norm_unit:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported display unit '{unit}'. Supported units: quintal, kg, tonne.",
        )
    return await build_farmer_multi_crop_market_overview(
        farmer,
        state=state,
        district=district,
        target_unit=norm_unit,
        reference_date=reference_date,
    )


@router.get("/mandis")
async def get_nearby_mandis(
    commodity: str = Query(..., min_length=1, max_length=100),
    state: Optional[str] = Query(default=None, max_length=80),
    district: Optional[str] = Query(default=None, max_length=80),
    location_confirmed: Optional[bool] = Query(default=None),
    unit: str = Query(default="quintal", max_length=24),
    include_distance: bool = Query(default=False),
    sort_by: Literal["price", "distance"] = Query(default="price"),
    refresh: bool = Query(default=False),
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Discover mandis matching state/district and compute straight-line distance only where verified coordinates exist."""
    norm_unit = normalize_weight_unit(unit)
    if not norm_unit:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported unit '{unit}'. Supported units: quintal, kg, tonne.",
        )

    _, farmer = _optional_authenticated_farmer(authorization)
    effective_mode = _resolve_effective_mode(farmer, request_mode=mode, header_mode=x_app_mode)
    is_daily_use = effective_mode == "daily_use"
    loc_farmer = None if is_daily_use else farmer

    loc_info = _resolve_non_precise_location(
        farmer=loc_farmer,
        req_state=state,
        req_district=district,
        location_confirmed=location_confirmed,
    )

    if loc_info["requires_manual_selection"] and not (state or district):
        return {
            "configured": True,
            "status": "location_confirmation_required",
            "commodity": commodity.strip(),
            "location": loc_info,
            "mandis": [],
            "count": 0,
            "source": MANDI_SOURCE_NAME,
            "source_url": MANDI_PRICE_SOURCE_URL,
            "non_guarantee_notice": NON_GUARANTEE_NOTICE,
            "message": loc_info["note"],
        }

    live = await fetch_live_mandi_prices(
        commodity=commodity,
        state=loc_info["state"],
        district=loc_info["district"],
        target_unit=norm_unit,
        limit=100,
        preserve_upstream_coords=True,
        bypass_cache=refresh,
    )

    # Resolve saved farm coords server-side ONLY when permitted & not Daily Use (never leaked in response)
    farmer_lat: Optional[float] = None
    farmer_lon: Optional[float] = None
    if loc_farmer and not loc_info["requires_manual_selection"]:
        perm = str(loc_farmer.get("locationPermissionStatus") or loc_farmer.get("locationPermission") or "").strip().lower()
        if location_confirmed is True or perm not in {"denied", "unavailable"}:
            farmer_lat = _parse_valid_coord(loc_farmer.get("latitude"), -90.0, 90.0)
            farmer_lon = _parse_valid_coord(loc_farmer.get("longitude"), -180.0, 180.0)

    mandis: List[Dict[str, Any]] = []
    seen_keys = set()
    any_distance = False
    for rec in live.get("records") or []:
        rec_copy = dict(rec)
        has_explicit_upstream = "_upstream_coords" in rec_copy
        mandi_coords, coord_basis = _extract_row_coords(rec_copy)
        key = (rec_copy.get("market", "").casefold(), rec_copy.get("variety", "").casefold(), rec_copy.get("arrival_date", ""))
        if key in seen_keys:
            continue
        seen_keys.add(key)

        can_compute_dist = (
            farmer_lat is not None
            and farmer_lon is not None
            and mandi_coords is not None
            and (include_distance or has_explicit_upstream)
        )
        if can_compute_dist:
            dist_km = haversine_km(farmer_lat, farmer_lon, mandi_coords[0], mandi_coords[1])
            any_distance = True
            dist_payload = {
                "distance_available": True,
                "distance_km": dist_km,
                "distance_type": "straight_line_haversine",
                "distance_basis": coord_basis,
                "distance_note": "Approximate straight-line distance from saved farm coordinates to mandi reference point (not road distance).",
            }
        else:
            dist_payload = {
                "distance_available": False,
                "distance_km": None,
                "distance_type": "unavailable",
                "distance_basis": "unavailable",
                "distance_note": "Verified coordinates or route data unavailable; distance not fabricated.",
            }
        mandis.append({
            **rec_copy,
            **dist_payload,
            "coordinates_verified": mandi_coords is not None,
            "mandi_location": (
                {"latitude": mandi_coords[0], "longitude": mandi_coords[1], "source": coord_basis}
                if mandi_coords is not None
                else None
            ),
        })

    if sort_by == "distance" or (include_distance and any_distance):
        mandis.sort(
            key=lambda m: (
                not m.get("distance_available"),
                m.get("distance_km") if m.get("distance_km") is not None else float("inf"),
                -(float(m.get("display_modal_price") or m.get("modal_price") or 0.0)),
            )
        )

    verified_markers_count = sum(1 for m in mandis if m.get("coordinates_verified"))
    return {
        "configured": live["configured"],
        "status": live["status"],
        "commodity": live["commodity"],
        "search_scope": live.get("search_scope"),
        "display_unit": norm_unit,
        "location": loc_info,
        "mandis": mandis,
        "count": len(mandis),
        "verified_markers_count": verified_markers_count,
        "unverified_markets_count": len(mandis) - verified_markers_count,
        "source": live["source"],
        "source_url": live["source_url"],
        "fetched_at": live["fetched_at"],
        "data_quality": live.get("data_quality"),
        "non_guarantee_notice": NON_GUARANTEE_NOTICE,
        "message": live["message"],
    }


@router.post("/route")
async def calculate_mandi_route(
    req: MandiRouteRequest,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Calculate genuine OSRM driving route and ETA from consented farmer location to verified mandi."""
    _, farmer = _optional_authenticated_farmer(authorization)
    effective_mode = _resolve_effective_mode(farmer, request_mode=req.mode, header_mode=x_app_mode)
    return await fetch_mandi_route(
        market_name=req.market,
        state=req.state,
        district=req.district,
        mandi_latitude=req.mandi_latitude,
        mandi_longitude=req.mandi_longitude,
        farmer=farmer,
        is_daily_use=(effective_mode == "daily_use"),
    )


@router.post("/compare")
async def compare_market_mandis(
    req: MandiCompareRequest,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """
    Compare multiple mandis using live verified AGMARKNET prices (or validated supplied rows),
    optional Session 8 actual harvest record (read-only), and farmer-entered selling expenses.
    """
    norm_display_unit = normalize_weight_unit(req.display_unit)
    if not norm_display_unit:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported display unit '{req.display_unit}'. Supported units: quintal, kg, tonne.",
        )

    harvest_record: Optional[Dict[str, Any]] = None
    if req.harvest_record_id:
        _, _, farmer = get_authenticated_farmer(authorization)
        _assert_my_farm_market_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        if farmer and not is_database_configured():
            farmer = farmer_router._enrich_json_profile(farmer)
        records = ((farmer.get("harvestData") or {}).get("records") or []) if isinstance(farmer.get("harvestData"), dict) else []
        harvest_record = next((r for r in records if str(r.get("id") or "") == req.harvest_record_id.strip()), None)
        if not harvest_record:
            raise HTTPException(
                status_code=404,
                detail=f"Actual harvest record '{req.harvest_record_id}' was not found in your farm account.",
            )

    source_status = "ok"
    source_configured = True
    source_message = None
    market_rows: List[Dict[str, Any]] = []

    if req.mandis is not None:
        for row in req.mandis:
            if not isinstance(row, dict):
                continue
            raw_unit = row.get("source_unit") or row.get("unit")
            norm_row_unit = normalize_weight_unit(str(raw_unit or ""))
            if not raw_unit or not norm_row_unit:
                raise HTTPException(
                    status_code=422,
                    detail=f"Mandi row '{row.get('market') or 'unknown'}' has unknown or missing price unit '{raw_unit}'.",
                )
            modal_p = row.get("modal_price")
            if modal_p is not None:
                # Validates non-negative finite number cleanly
                convert_price_value(float(modal_p), norm_row_unit, norm_display_unit)
            market_rows.append({**row, "source_unit": norm_row_unit})
    else:
        live = await fetch_live_mandi_prices(
            commodity=req.commodity,
            variety=req.variety,
            state=req.state,
            district=req.district,
            target_unit=norm_display_unit,
            limit=50,
        )
        source_status = live["status"]
        source_configured = live["configured"]
        source_message = live["message"]
        market_rows = live.get("records") or []

    comparison = compare_mandis(
        commodity=req.commodity.strip(),
        market_records=market_rows,
        quantity=req.quantity,
        quantity_unit=req.quantity_unit,
        expenses_by_market=req.expenses_by_market,
        shared_expenses=req.shared_expenses,
        harvest_record=harvest_record,
    )

    return {
        **comparison,
        "configured": source_configured,
        "status": source_status if comparison["count"] == 0 and req.mandis is None else "ok",
        "display_unit": norm_display_unit,
        "source": MANDI_SOURCE_NAME,
        "source_url": MANDI_PRICE_SOURCE_URL,
        "non_guarantee_notice": NON_GUARANTEE_NOTICE,
        "message": source_message or f"Compared {comparison['count']} mandi quote(s) for {req.commodity.strip()}.",
    }


@router.get("/trends")
async def get_market_trends(
    commodity: str = Query(..., min_length=1, max_length=100),
    state: Optional[str] = Query(default=None, max_length=80),
    district: Optional[str] = Query(default=None, max_length=80),
    market: Optional[str] = Query(default=None, max_length=100),
    refresh: bool = Query(default=False),
):
    """Analyze chronological observed historical prices without fabricating future price forecasts."""
    live = await fetch_live_mandi_prices(
        commodity=commodity,
        state=state,
        district=district,
        market=market,
        target_unit="quintal",
        limit=200,
        bypass_cache=refresh,
    )
    records = live.get("records") or []
    trend = analyze_historical_trends(
        commodity=commodity.strip(),
        records=records,
        state=state,
        district=district,
    )
    return {
        **trend,
        "configured": live["configured"],
        "status": live["status"],
        "source_url": live["source_url"],
        "fetched_at": live["fetched_at"],
        "current_live_records_count": len(records),
        "message": live["message"],
    }


@router.get("/timing-decision")
async def get_market_timing_decision(
    commodity: str = Query(..., min_length=1, max_length=100),
    state: Optional[str] = Query(default=None, max_length=80),
    district: Optional[str] = Query(default=None, max_length=80),
    market: Optional[str] = Query(default=None, max_length=100),
    allocation_id: Optional[str] = Query(default=None, max_length=64),
    harvest_record_id: Optional[str] = Query(default=None, max_length=64),
    reference_date: Optional[str] = Query(default=None),
    transport_cost: Optional[float] = Query(default=None),
    refresh: bool = Query(default=False),
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """
    Transparent market timing & selling decision engine using observed AGMARKNET history,
    evidence quality classification, Session 8 harvest/stock, and Session 5 expenses.
    """
    _, farmer = _optional_authenticated_farmer(authorization)
    effective_mode = _resolve_effective_mode(farmer, request_mode=mode, header_mode=x_app_mode)
    return await build_selling_decision_intelligence(
        commodity=commodity,
        state=state,
        district=district,
        market=market,
        farmer=farmer,
        is_daily_use=(effective_mode == "daily_use"),
        allocation_id=allocation_id,
        harvest_record_id=harvest_record_id,
        reference_date=reference_date,
        transport_cost=transport_cost,
        bypass_cache=refresh,
    )


@router.get("/watchlist")
async def get_farmer_watchlist(
    refresh: bool = Query(default=False),
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Return authenticated farmer's Market Watchlist, optionally evaluating current AGMARKNET prices in-app (My Farm only)."""
    _, _, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_market_access(farmer, request_mode=mode, header_mode=x_app_mode)
    if farmer and not is_database_configured():
        farmer = farmer_router._enrich_json_profile(farmer)

    items = _extract_watchlist(farmer)
    evaluated: List[Dict[str, Any]] = []
    for item in items:
        entry = {**item, "live_evaluation": None}
        if refresh:
            live = await fetch_live_mandi_prices(
                commodity=str(item.get("commodity") or ""),
                variety=item.get("variety") or None,
                state=item.get("state") or None,
                district=item.get("district") or None,
                market=item.get("market") or None,
                target_unit=str(item.get("unit") or "quintal"),
                limit=25,
            )
            recs = live.get("records") or []
            best_rec = recs[0] if recs else None
            modal_val = best_rec.get("display_modal_price") if best_rec else None
            target = item.get("target_price")
            reached = bool(modal_val is not None and isinstance(target, (int, float)) and modal_val >= target) if target is not None else None
            delta = round(float(modal_val) - float(target), 2) if (modal_val is not None and isinstance(target, (int, float))) else None
            entry["live_evaluation"] = {
                "checked_at": live.get("fetched_at"),
                "status": live.get("status"),
                "configured": live.get("configured"),
                "latest_modal_price": modal_val,
                "unit": item.get("unit") or "quintal",
                "latest_market": best_rec.get("market") if best_rec else None,
                "latest_arrival_date": best_rec.get("arrival_date") if best_rec else None,
                "target_price_reached": reached,
                "delta_from_target": delta,
                "message": live.get("message"),
                "delivery_channel": "in_app_refresh",
            }
        evaluated.append(entry)

    return {
        "watchlist": evaluated,
        "count": len(evaluated),
        "alert_delivery_note": "Target-price checks run in-app when refreshed (no external SMS/push alerts are sent automatically).",
    }


@router.post("/watchlist")
def add_farmer_watchlist_item(
    req: WatchlistCreateRequest,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Save a crop/mandi target watch item to the authenticated farmer's profile (My Farm only)."""
    _, _, auth_farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_market_access(auth_farmer, request_mode=req.mode, header_mode=x_app_mode)
    norm_unit = normalize_weight_unit(req.unit)
    if not norm_unit:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported watchlist unit '{req.unit}'. Supported units: quintal, kg, tonne.",
        )

    if req.target_price is not None:
        if isinstance(req.target_price, bool) or not math.isfinite(req.target_price) or req.target_price <= 0:
            raise HTTPException(status_code=422, detail="Target price must be greater than 0.")

    def _mutate(_farmer: Dict[str, Any], existing: List[Dict[str, Any]]):
        if len(existing) >= MAX_WATCHLIST_ITEMS:
            raise HTTPException(
                status_code=400,
                detail=f"Maximum of {MAX_WATCHLIST_ITEMS} watchlist entries reached. Remove an item before adding another.",
            )
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        new_item = {
            "id": uuid.uuid4().hex[:12],
            "commodity": req.commodity.strip(),
            "variety": (req.variety or "").strip(),
            "state": (req.state or "").strip() or None,
            "district": (req.district or "").strip() or None,
            "market": (req.market or "").strip() or None,
            "target_price": round(float(req.target_price), 2) if req.target_price is not None else None,
            "unit": norm_unit,
            "notes": (req.notes or "").strip()[:300],
            "created_at": now_iso,
            "updated_at": now_iso,
        }
        next_items = [new_item, *existing]
        return next_items, new_item

    _, next_items, created_item = _save_watchlist_for_farmer(authorization, _mutate)
    return {
        "status": "saved",
        "item": created_item,
        "watchlist": next_items,
        "count": len(next_items),
    }


@router.delete("/watchlist/{item_id}")
def delete_farmer_watchlist_item(
    item_id: str,
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Remove an owned watchlist entry from the authenticated farmer's account (My Farm only)."""
    _, _, auth_farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_market_access(auth_farmer, request_mode=mode, header_mode=x_app_mode)
    clean_id = item_id.strip()

    def _mutate(_farmer: Dict[str, Any], existing: List[Dict[str, Any]]):
        next_items = [it for it in existing if str(it.get("id") or "") != clean_id]
        if len(next_items) == len(existing):
            raise HTTPException(status_code=404, detail=f"Watchlist item '{clean_id}' was not found.")
        return next_items, clean_id

    _, next_items, removed_id = _save_watchlist_for_farmer(authorization, _mutate)
    return {
        "status": "deleted",
        "deleted_id": removed_id,
        "watchlist": next_items,
        "count": len(next_items),
    }


# ── Preserved Legacy / Auxiliary Routes (Safe Non-Fabricated Behavior) ──

@router.get("/trend")
async def legacy_market_trend(
    commodity: str = Query(default="Soybean"),
    state: Optional[str] = Query(default=None),
    district: Optional[str] = Query(default=None),
):
    return await get_market_trends(commodity=commodity, state=state, district=district, market=None)


@router.get("/nearby")
async def legacy_nearby_markets(
    commodity: str = Query(default="Soybean"),
    state: Optional[str] = Query(default=None),
    district: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
):
    return await get_nearby_mandis(
        commodity=commodity,
        state=state,
        district=district,
        location_confirmed=None,
        unit="quintal",
        authorization=authorization,
    )


@router.get("/buyers")
def get_market_buyer_channels():
    """Return official agricultural market portals and licensed APMC channels."""
    return {
        "channels": [
            {
                "name": "e-NAM National Agriculture Market",
                "type": "Official Electronic APMC Trading",
                "url": "https://enam.gov.in/",
                "description": "Online bidding and transparent price discovery across integrated mandis.",
            },
            {
                "name": "AGMARKNET Daily Mandi Bulletins",
                "type": "Official Wholesale Price Portal",
                "url": "https://agmarknet.gov.in/",
                "description": "Daily minimum, maximum, and modal commodity price reporting.",
            },
            {
                "name": "SFAC Farmer Producer Organizations (FPO)",
                "type": "Collective Aggregation Channel",
                "url": "https://sfacindia.com/",
                "description": "Collectively sell graded lots with shared transport and better bargaining power.",
            },
        ]
    }
