"""AgroTech AI — Session 7 Crop-Specific Harvest Planner & Harvest Management Engine.

Builds independent per-allocation harvest planners, expected production projections,
crop-specific preparation checklists, verified post-harvest storage specifications vs
management guidance, and multi-round actual harvest records using existing project datasets:
- `backend/data/crop_catalog.json` (duration, maturity indicators, harvesting method, expected yield, storage specs)
- `backend/data/maharashtra_district_crop_production.json` (regional context only; never fabricated into per-acre yields)
- Farmer profile, plots, allocations, seasonal planners, disease detection history, and budget plans.

Strict data integrity:
- Expected harvest windows are always labeled as non-guaranteed estimates requiring field maturity checks.
- Expected production never fabricates yield numbers when catalog acre-based yield is absent;
  supports farmer-entered yield estimates labeled strictly as `farmer_estimate`.
- Storage specs from the catalog (`verified_catalog_reference`) are strictly distinguished from
  agronomic handling recommendations (`agronomic_recommendation`).
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from services.crop_intelligence_service import (
    CATALOG_ID_TO_LOCAL_STATS_KEY,
    PRODUCTION_PATH,
    normalize_crop_token,
    parse_yield_quintals_per_acre,
    resolve_catalog_crop,
)
from services.seasonal_planner_service import parse_strict_iso_date

CATALOG_SOURCE_LABEL = "AgroTech Verified Crop Catalog (backend/data/crop_catalog.json)"
CATALOG_REFERENCE_YEAR = "2026 Catalog Baseline"

MULTI_ROUND_CROP_IDS = {
    "tomato",
    "brinjal",
    "green_chilli",
    "capsicum",
    "okra",
    "cucumber",
    "bottle_gourd",
    "bitter_gourd",
    "cotton",
    "grapes",
    "pomegranate",
    "papaya",
    "banana",
    "mango",
    "guava",
    "dragon_fruit",
    "tea",
    "coffee",
    "spinach",
    "green_peas",
}

COMBINE_SUITABLE_CROP_IDS = {"wheat", "rice", "soybean", "chickpea", "barley", "maize", "mustard"}
QUALITY_GRADES = ("Grade A", "Grade B", "Standard / Fair", "Mixed / Unsorted", "Processing / Feed")
QUANTITY_UNITS = ("quintals", "tonnes", "kg")


def _load_district_prod() -> Dict[str, Any]:
    if PRODUCTION_PATH.exists():
        try:
            with PRODUCTION_PATH.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
                if isinstance(data, dict):
                    return data
        except (OSError, json.JSONDecodeError):
            pass
    return {}


_DISTRICT_PROD_DATA: Dict[str, Any] = _load_district_prod()


def _parse_duration_window_days(catalog_crop: Optional[Dict[str, Any]]) -> Tuple[Optional[int], Optional[int], Optional[int], str, str]:
    """Return `(min_days, max_days, avg_days, label, provenance)` from verified catalog duration."""
    if not catalog_crop:
        return None, None, None, "Unavailable (crop not matched in catalog)", "unavailable"

    raw = str(catalog_crop.get("duration") or "").strip()
    if not raw:
        return None, None, None, "Unavailable", "unavailable"

    range_match = re.search(r"(\d+)\s*(?:–|-|—|to)\s*(\d+)\s*(days?|months?)", raw, re.IGNORECASE)
    if range_match:
        low = int(range_match.group(1))
        high = int(range_match.group(2))
        unit = range_match.group(3).lower()
        if unit.startswith("month"):
            min_d = round(low * 30.4)
            max_d = round(high * 30.4)
        else:
            min_d = low
            max_d = high
        avg_d = round((min_d + max_d) / 2.0)
        return max(20, min_d), max(20, max_d), max(20, avg_d), raw, "verified_catalog_reference"

    single_match = re.search(r"(\d+)\s*(days?|months?)", raw, re.IGNORECASE)
    if single_match:
        val = int(single_match.group(1))
        unit = single_match.group(2).lower()
        days = round(val * 30.4) if unit.startswith("month") else val
        min_d = max(20, round(days * 0.95))
        max_d = max(min_d, round(days * 1.05))
        return min_d, max_d, max(20, days), raw, "verified_catalog_reference"

    return None, None, None, raw, "unavailable"


def validate_decimal_quantity(val: Any, *, field_name: str, allow_zero: bool = False) -> Decimal:
    """Validate finite non-negative (or > 0) quantity strictly with Decimal precision."""
    if val is None or isinstance(val, bool):
        raise HTTPException(status_code=422, detail=f"{field_name} must be a valid number.")
    try:
        dec = Decimal(str(val).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=f"{field_name} must be a valid number.") from exc
    if not dec.is_finite():
        raise HTTPException(status_code=422, detail=f"{field_name} must be a finite number.")
    if allow_zero:
        if dec < Decimal("0"):
            raise HTTPException(status_code=422, detail=f"{field_name} cannot be negative.")
    else:
        if dec <= Decimal("0"):
            raise HTTPException(status_code=422, detail=f"{field_name} must be greater than 0.")
    if dec > Decimal("1000000"):
        raise HTTPException(status_code=422, detail=f"{field_name} exceeds maximum supported limit (1,000,000).")
    return dec.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


def convert_to_quintals_dec(value: Any, unit: str) -> Decimal:
    """Convert numeric harvest quantity or rate into standard quintals (100 kg) using Decimal arithmetic."""
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        dec = Decimal("0")
    u = (unit or "quintals").strip().lower()
    if u in {"tonne", "tonnes", "t", "tonnes_per_acre"}:
        res = dec * Decimal("10")
    elif u in {"kg", "kilogram", "kilograms", "kg_per_acre"}:
        res = dec / Decimal("100")
    else:
        res = dec
    return res.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


def convert_to_quintals(value: float, unit: str) -> float:
    """Convert numeric harvest quantity or rate into standard quintals (100 kg)."""
    return float(convert_to_quintals_dec(value, unit))


def validate_positive_finite(val: Any, *, field_name: str, allow_zero: bool = False) -> float:
    return float(validate_decimal_quantity(val, field_name=field_name, allow_zero=allow_zero))


def _lookup_regional_production_context(crop_id: str, district: Optional[str], state: Optional[str]) -> Optional[Dict[str, Any]]:
    if state and "maharashtra" not in state.casefold():
        return None
    dist_clean = (district or "").strip()
    stats_key = CATALOG_ID_TO_LOCAL_STATS_KEY.get(crop_id or "")
    if not dist_clean or not stats_key:
        return None
    districts = _DISTRICT_PROD_DATA.get("districts") or {}
    matched_dist = next((d for d in districts if d.casefold() == dist_clean.casefold()), None)
    if not matched_dist:
        return None
    crop_entry = (districts.get(matched_dist) or {}).get(stats_key)
    if not isinstance(crop_entry, dict):
        return None
    latest_yr = str(_DISTRICT_PROD_DATA.get("latest_year") or "2024-25")
    val = crop_entry.get(latest_yr)
    if val is None:
        return None
    return {
        "district": matched_dist,
        "crop": stats_key,
        "production_thousand_tonnes": val,
        "year": latest_yr,
        "source": str(_DISTRICT_PROD_DATA.get("source_name") or "Lok Sabha Annexure IV"),
        "note": f"Regional district output only ({val} thousand tonnes in {matched_dist}, {latest_yr}); not a plot-level per-acre guarantee.",
    }


def compute_expected_production(
    allocation: Dict[str, Any],
    *,
    catalog_crop: Optional[Dict[str, Any]],
    farmer_yield_override: Optional[Dict[str, Any]] = None,
    district: Optional[str] = None,
    state: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Compute expected production strictly from verified catalog yield references or explicit farmer-entered
    estimates. Never invents yield figures when neither is available.
    """
    crop_name = str(allocation.get("cropName") or "Crop")
    crop_id = (catalog_crop.get("id") if catalog_crop else None) or normalize_crop_token(crop_name).replace(" ", "_")
    plot_id = allocation.get("plotId") or None
    plot_name = allocation.get("plotName") or ("Plot " + plot_id[:6] if plot_id else "Unassigned / Farm-wide")
    try:
        acres_dec = Decimal(str(allocation.get("allocatedAcres") or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        acres_dec = Decimal("0.00")
    acres = float(acres_dec)

    regional_ctx = _lookup_regional_production_context(crop_id, district, state)
    units_assumptions = [
        "1 tonne = 10 quintals = 1,000 kg",
        "1 quintal = 100 kg",
        f"Plot/allocation acreage = {acres} acres",
    ]

    # 1. Farmer-entered estimate takes explicit farmer provenance when supplied
    if isinstance(farmer_yield_override, dict) and farmer_yield_override.get("yield_per_acre") is not None:
        raw_val = float(farmer_yield_override["yield_per_acre"])
        unit = str(farmer_yield_override.get("yield_unit") or "quintals_per_acre")
        q_per_acre = convert_to_quintals(raw_val, unit)
        total_q = round(q_per_acre * acres, 2)
        total_t = round(total_q / 10.0, 2)
        return {
            "status": "available",
            "provenance": "farmer_estimate",
            "source": "Farmer-Entered Yield Estimate",
            "reference_year": str(farmer_yield_override.get("updated_at") or datetime.now(timezone.utc).date().isoformat())[:10],
            "raw_yield_text": f"{raw_val} {unit.replace('_', ' ')}",
            "yield_per_acre_quintals": {"low": q_per_acre, "mid": q_per_acre, "high": q_per_acre},
            "yield_per_acre_tonnes": {"low": round(q_per_acre / 10.0, 2), "mid": round(q_per_acre / 10.0, 2), "high": round(q_per_acre / 10.0, 2)},
            "total_expected_quintals": {"low": total_q, "mid": total_q, "high": total_q},
            "total_expected_tonnes": {"low": total_t, "mid": total_t, "high": total_t},
            "plot_wise_production": {
                "allocation_id": allocation.get("id"),
                "plot_id": plot_id,
                "plot_name": plot_name,
                "allocated_acres": acres,
                "expected_quintals_mid": total_q,
                "expected_tonnes_mid": total_t,
            },
            "units_and_assumptions": units_assumptions,
            "regional_context": regional_ctx,
            "disclaimer": "Calculated from your farmer-entered yield estimate multiplied by allocated acreage; actual harvest depends on crop stand, weather, and management.",
        }

    # 2. Verified catalog yield reference
    yield_text = str(((catalog_crop or {}).get("harvesting") or {}).get("expected_yield") or "").strip()
    parsed = parse_yield_quintals_per_acre(yield_text)
    if parsed:
        low_q, high_q, _ = parsed
        mid_q = round((low_q + high_q) / 2.0, 2)
        tot_low_q = round(low_q * acres, 2)
        tot_mid_q = round(mid_q * acres, 2)
        tot_high_q = round(high_q * acres, 2)
        return {
            "status": "available",
            "provenance": "verified_catalog_reference",
            "source": CATALOG_SOURCE_LABEL,
            "reference_year": CATALOG_REFERENCE_YEAR,
            "raw_yield_text": yield_text,
            "yield_per_acre_quintals": {"low": round(low_q, 2), "mid": mid_q, "high": round(high_q, 2)},
            "yield_per_acre_tonnes": {
                "low": round(low_q / 10.0, 2),
                "mid": round(mid_q / 10.0, 2),
                "high": round(high_q / 10.0, 2),
            },
            "total_expected_quintals": {"low": tot_low_q, "mid": tot_mid_q, "high": tot_high_q},
            "total_expected_tonnes": {
                "low": round(tot_low_q / 10.0, 2),
                "mid": round(tot_mid_q / 10.0, 2),
                "high": round(tot_high_q / 10.0, 2),
            },
            "plot_wise_production": {
                "allocation_id": allocation.get("id"),
                "plot_id": plot_id,
                "plot_name": plot_name,
                "allocated_acres": acres,
                "expected_quintals_mid": tot_mid_q,
                "expected_tonnes_mid": round(tot_mid_q / 10.0, 2),
            },
            "units_and_assumptions": [
                *units_assumptions,
                f"Reference range parsed cleanly from catalog text: '{yield_text}'",
            ],
            "regional_context": regional_ctx,
            "disclaimer": "Projected from verified crop catalog benchmark range (under good management) and your allocated acreage; actual harvest varies by variety, rainfall, soil, and pest pressure.",
        }

    # 3. Missing / incompatible yield reference -> never invent figures
    return {
        "status": "unavailable",
        "provenance": "unavailable",
        "source": "No verified acre-based yield reference available",
        "reference_year": None,
        "raw_yield_text": yield_text or "Unavailable",
        "yield_per_acre_quintals": None,
        "yield_per_acre_tonnes": None,
        "total_expected_quintals": None,
        "total_expected_tonnes": None,
        "plot_wise_production": {
            "allocation_id": allocation.get("id"),
            "plot_id": plot_id,
            "plot_name": plot_name,
            "allocated_acres": acres,
            "expected_quintals_mid": None,
            "expected_tonnes_mid": None,
        },
        "units_and_assumptions": units_assumptions,
        "regional_context": regional_ctx,
        "disclaimer": (
            "No compatible verified acre-based yield benchmark is connected for this crop/variety"
            + (f" (catalog states '{yield_text}', which cannot be safely scaled per acre)" if yield_text else "")
            + ". Enter your own local/farmer yield estimate to project total output."
        ),
    }


def _build_preparation_guidance(
    allocation: Dict[str, Any],
    *,
    catalog_crop: Optional[Dict[str, Any]],
    acres: float,
    multi_round: bool,
    days_to_window: Optional[int],
    weather_forecast: Optional[List[Dict[str, Any]]] = None,
    checklist_state: Optional[Dict[str, bool]] = None,
    disease_alerts: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    crop_name = str(allocation.get("cropName") or "Crop")
    crop_id = (catalog_crop.get("id") if catalog_crop else None) or normalize_crop_token(crop_name).replace(" ", "_")
    category = str((catalog_crop or {}).get("category") or "field_crop")
    harvest_obj = (catalog_crop or {}).get("harvesting") or {}

    method_text = str(harvest_obj.get("method") or "").strip()
    indicators_text = str(harvest_obj.get("indicators") or "").strip()
    use_combine = crop_id in COMBINE_SUITABLE_CROP_IDS and acres >= 1.0

    if use_combine:
        labour_req = (
            f"Combine harvester operator + {max(2, round(acres * 1.5))} support workers for grain collection, bagging, and trailer loading across {acres} acres (operational estimate)."
        )
        equipment = [
            "Combine harvester (confirm clean drum/sieve setting for crop variety)",
            "Moisture meter (verify grain moisture before threshing/bagging)",
            "Clean PP/jute sacks, stitching twine, and waterproof tarpaulins",
        ]
        timing = "Cut during mid-morning to late afternoon once morning dew dries so grain moisture stays safe and straw feeds cleanly without clogging."
    elif multi_round:
        crew = max(3, round(acres * 6))
        labour_req = (
            f"Approximately {crew} pickers per harvest round across {acres} acres for selective multi-round picking without bruising vines/plants (operational estimate)."
        )
        equipment = [
            "Sharp harvesting clippers / secateurs (avoid pulling/tearing stems)",
            "Ventilated plastic crates (20 kg) or cushioned picking baskets",
            "Field shade net / clean grading tarps at collection point",
        ]
        timing = "Pick early morning (6:00–9:30 AM) while produce retains field coolness and turgor; avoid midday heat and harvest on a dry canopy."
    else:
        crew = max(3, round(acres * 5))
        labour_req = (
            f"Approximately {crew} field workers for manual cutting, bundling, or digging across {acres} acres (operational estimate)."
        )
        equipment = [
            "Clean sharp sickles, digging forks, or cane knives suited to the crop",
            "Dry tarpaulin sheets for temporary field curing / stacking off bare soil",
            "Weighing scale, 50 kg bags or crates, and labelling markers",
        ]
        timing = "Harvest during cool dry morning/late afternoon hours; keep cut crop off wet soil."

    rain_days = [
        d for d in (weather_forecast or [])
        if isinstance(d, dict) and ((d.get("rain") or 0) >= 40 or (d.get("rainfallMm") or 0) >= 4)
    ]
    if rain_days:
        weather_note = "Forecast shows rain risk in the next few days — avoid harvesting immediately before heavy rain, or keep dry shed space and waterproof tarpaulins ready."
    else:
        weather_note = "Inspect local 3–5 day dry weather outlook before scheduling harvest crews or booking machinery; humid or wet foliage accelerates post-harvest spoilage."

    phi_note = "Observe strict Pre-Harvest Interval (PHI): avoid all foliar chemical sprays within 10–14 days before harvesting or per registered product label."
    if disease_alerts:
        latest = disease_alerts[0]
        phi_note = (
            f"Crop health alert linked ({latest.get('disease')} recorded {str(latest.get('diagnosis_date') or '')[:10]}): "
            "sort out any symptomatic produce during picking and strictly verify pesticide Pre-Harvest Interval (PHI) before harvesting."
        )

    if category == "vegetable" or category == "fruit":
        handling = "Place produce gently in 20 kg ventilated crates (no over-stacking), keep crates in cool shade immediately after picking, and transport cleanly to packhouse/mandi."
    else:
        handling = "Dry cut crop cleanly on tarpaulins to target storage moisture, pack in dry 50 kg bags, keep off bare floor, and strap waterproof tarpaulin on transport trolleys."

    checklist_defs = [
        ("maturity_check", f"Confirm physical maturity signs across field corners ({indicators_text or 'check color, size & firmness'})"),
        ("phi_verify", "Confirm Pre-Harvest Interval (PHI) elapsed since last spray"),
        ("weather_clear", "Check 3-day dry weather forecast and prepare waterproof tarps"),
        ("crew_tools", f"Confirm {'combine booking & crew' if use_combine else 'picking crew & clean crates/tools'} ({'urgent' if days_to_window is not None and days_to_window <= 10 else 'advance planning'})"),
        ("containers_ready", "Clean and stage harvest bags/crates, weighing scale & grading area"),
        ("transport_mandi", "Verify buyer/APMC timing and shaded transport vehicle"),
    ]
    saved_checks = checklist_state if isinstance(checklist_state, dict) else {}
    checklist = [
        {"key": key, "label": label, "completed": bool(saved_checks.get(key, False))}
        for key, label in checklist_defs
    ]

    return {
        "harvesting_method": {
            "value": method_text or f"Selective manual picking or crop-appropriate harvesting for {crop_name}.",
            "provenance": "verified_catalog_reference" if method_text else "agronomic_recommendation",
        },
        "maturity_indicators": {
            "value": indicators_text or "Confirm crop-specific botanical color, firmness, and seed/grain moisture with local KVK guide before harvesting.",
            "provenance": "verified_catalog_reference" if indicators_text else "agronomic_recommendation",
        },
        "labour_requirements": {"value": labour_req, "provenance": "operational_estimate"},
        "equipment_and_tools": {"items": equipment, "provenance": "agronomic_recommendation"},
        "timing_considerations": {"value": timing, "phi_warning": phi_note, "provenance": "agronomic_recommendation"},
        "weather_considerations": {"value": weather_note, "rain_risk_detected": bool(rain_days), "provenance": "live_weather_or_advisory"},
        "handling_and_transportation": {"value": handling, "provenance": "agronomic_recommendation"},
        "checklist": checklist,
        "checklist_completed_count": sum(1 for c in checklist if c["completed"]),
        "checklist_total_count": len(checklist),
    }


def _build_post_harvest_management(
    crop_name: str,
    *,
    catalog_crop: Optional[Dict[str, Any]],
    total_damaged_q: float,
    total_wasted_q: float,
) -> Dict[str, Any]:
    category = str((catalog_crop or {}).get("category") or "field_crop")
    storage_obj = (catalog_crop or {}).get("storage") or {}
    curing_spec = str(storage_obj.get("curing_drying") or "").strip()
    conditions_spec = str(storage_obj.get("conditions") or "").strip()
    shelf_life_spec = str(storage_obj.get("shelf_life") or "").strip()
    has_verified_storage = bool(curing_spec or conditions_spec or shelf_life_spec)

    is_horti = category in {"vegetable", "fruit"}
    return {
        "verified_storage_specifications": {
            "provenance": "verified_catalog_reference" if has_verified_storage else "unavailable",
            "source": CATALOG_SOURCE_LABEL if has_verified_storage else "No verified storage specification found in catalog",
            "curing_drying": curing_spec or "Unavailable in catalog — confirm safe drying/curing moisture target with local KVK.",
            "storage_conditions": conditions_spec or "Unavailable in catalog — keep clean, dry, ventilated, and protected from pests/moisture.",
            "shelf_life": shelf_life_spec or "Unavailable in catalog — avoid unverified storage duration assumptions.",
        },
        "management_recommendations": {
            "provenance": "agronomic_recommendation",
            "sorting": f"Immediately separate bruised, rotten, pest-bored, or diseased {crop_name} lots from sound produce in shade so rot does not spread.",
            "grading": "Grade into uniform Grade A (clean, uniform size/color), Grade B (minor visual blemishes), and processing/reject lots to earn better mandi realization.",
            "cleaning": (
                "Dry-brush loose soil cleanly off tubers/bulbs or wipe fruits gently; avoid soaking produce prone to fungal neck/tuber rot unless washing & quick drying is standard."
                if is_horti
                else "Winnow and clean chaff, stones, and immature grains thoroughly on tarpaulins before bagging."
            ),
            "packaging": (
                "Pack in clean, smooth ventilated plastic crates or CFB cartons (20 kg) with lining paper; avoid overfilling or crushing bottom layers."
                if is_horti
                else "Pack into clean, dry 50 kg jute or woven PP sacks; stitch securely and label plot/variety/harvest round."
            ),
            "transportation": "Load produce during cooler hours on clean, dry vehicle beds, avoid sitting/stepping on crates/sacks, and secure tarpaulins against sudden rain.",
            "quality_preservation": "Stack sacks on wooden dunnage pallets away from damp walls; inspect stored lots weekly for heating, moisture condensation, or store-grain pests.",
            "wastage_tracking": {
                "recorded_damaged_quintals": round(total_damaged_q, 2),
                "recorded_wasted_quintals": round(total_wasted_q, 2),
                "note": "Log damaged, rejected, and post-harvest wastage weights after every harvest round to measure net marketable yield.",
            },
        },
    }


def _dec_sum(items: List[Dict[str, Any]], key: str) -> Decimal:
    total = Decimal("0")
    for item in items:
        try:
            total += Decimal(str(item.get(key) or 0))
        except (InvalidOperation, ValueError, TypeError):
            continue
    return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _compute_actual_harvest_rollups(
    records: List[Dict[str, Any]],
    allocation_id: str,
    crop_name: str,
    expected_mid_q: Optional[float],
    crop_sales: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    target_token = normalize_crop_token(crop_name)
    alloc_records = [r for r in records if r.get("allocation_id") == allocation_id]
    matching = [
        r for r in alloc_records
        if not r.get("crop_name") or normalize_crop_token(str(r.get("crop_name") or "")) == target_token
    ]
    prior_crop_records = [r for r in alloc_records if r not in matching]

    total_actual_dec = _dec_sum(matching, "actual_quantity_quintals")
    total_damaged_dec = _dec_sum(matching, "damaged_quantity_quintals")
    total_wasted_dec = _dec_sum(matching, "wastage_quantity_quintals")
    total_stored_dec = _dec_sum(matching, "storage_quantity_quintals")
    harvest_sold_dec = _dec_sum(matching, "sold_quantity_quintals")

    # Link only genuine recorded crop sales for this allocation/crop
    alloc_sales = [
        s for s in (crop_sales or [])
        if isinstance(s, dict)
        and str(s.get("allocation_id") or "") == allocation_id
        and (not s.get("crop_name") or normalize_crop_token(str(s.get("crop_name") or "")) == target_token)
    ]
    linked_sales_qty_dec = _dec_sum(alloc_sales, "quantity_sold_quintals")
    linked_gross_rev_dec = _dec_sum(alloc_sales, "total_sale_amount")
    linked_net_rev_dec = _dec_sum(alloc_sales, "net_sale_realization")

    effective_sold_dec = max(harvest_sold_dec, linked_sales_qty_dec)
    if effective_sold_dec > total_actual_dec:
        effective_sold_dec = total_actual_dec
    remaining_dec = max(Decimal("0.00"), total_actual_dec - effective_sold_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    total_actual_q = float(total_actual_dec)
    rounds = sorted({int(r.get("round_number") or 1) for r in matching})
    pct_of_expected = (
        round((total_actual_q / expected_mid_q) * 100.0, 1)
        if expected_mid_q and expected_mid_q > 0
        else None
    )
    return {
        "record_count": len(matching),
        "rounds_recorded": rounds,
        "total_actual_quintals": total_actual_q,
        "total_actual_tonnes": float((total_actual_dec / Decimal("10")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        "total_damaged_quintals": float(total_damaged_dec),
        "total_wasted_quintals": float(total_wasted_dec),
        "total_stored_quintals": float(total_stored_dec),
        "total_sold_quintals": float(effective_sold_dec),
        "total_remaining_quintals": float(remaining_dec),
        "expected_mid_quintals": expected_mid_q,
        "variance_vs_expected_quintals": round(total_actual_q - expected_mid_q, 2) if expected_mid_q is not None else None,
        "completion_vs_expected_pct": pct_of_expected,
        "linked_sales_count": len(alloc_sales),
        "linked_sales_quintals": float(linked_sales_qty_dec),
        "linked_realized_revenue_inr": float(linked_gross_rev_dec) if alloc_sales else None,
        "linked_net_sales_realization_inr": float(linked_net_rev_dec) if alloc_sales else None,
        "revenue_status": "realized" if alloc_sales else "not_sold_yet",
        "historical_prior_crop_records_count": len(prior_crop_records),
        "historical_prior_crop_quintals": float(_dec_sum(prior_crop_records, "actual_quantity_quintals")) if prior_crop_records else 0.0,
    }


def build_allocation_harvest_planner(
    allocation: Dict[str, Any],
    *,
    farmer: Optional[Dict[str, Any]] = None,
    harvest_state: Optional[Dict[str, Any]] = None,
    weather_forecast: Optional[List[Dict[str, Any]]] = None,
    disease_history: Optional[List[Dict[str, Any]]] = None,
    reference_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Build an independent crop-specific harvest planner for a single active/planned allocation."""
    alloc_id = str(allocation.get("id") or "")
    crop_name = str(allocation.get("cropName") or "Crop")
    cat_crop = resolve_catalog_crop(crop_name)
    crop_id = (cat_crop.get("id") if cat_crop else None) or allocation.get("cropId") or normalize_crop_token(crop_name).replace(" ", "_")

    h_state = harvest_state or {}
    saved_configs = h_state.get("planners") if isinstance(h_state.get("planners"), dict) else {}
    saved_cfg = saved_configs.get(alloc_id) if isinstance(saved_configs.get(alloc_id), dict) else {}
    checklists_map = h_state.get("checklists") if isinstance(h_state.get("checklists"), dict) else {}
    saved_checklist = checklists_map.get(alloc_id) if isinstance(checklists_map.get(alloc_id), dict) else {}
    yield_overrides = h_state.get("farmer_yield_estimates") if isinstance(h_state.get("farmer_yield_estimates"), dict) else {}
    farmer_yield_override = yield_overrides.get(alloc_id) if isinstance(yield_overrides.get(alloc_id), dict) else None
    all_records = h_state.get("records") if isinstance(h_state.get("records"), list) else []

    # Resolve sowing date and optional farmer-entered expected harvest date
    seasonal_planners = ((farmer or {}).get("seasonalPlan") or {}).get("planners") or {}
    seasonal_match = seasonal_planners.get(alloc_id) if isinstance(seasonal_planners, dict) else None
    raw_sow = (
        saved_cfg.get("sowing_date")
        or (seasonal_match.get("sowing_date") if isinstance(seasonal_match, dict) else None)
        or allocation.get("sowingDate")
        or allocation.get("plantingDate")
    )
    sowing_date_obj: Optional[date] = None
    if raw_sow:
        try:
            sowing_date_obj = date.fromisoformat(str(raw_sow)[:10])
        except ValueError:
            sowing_date_obj = None

    raw_farmer_exp = saved_cfg.get("expected_harvest_date") or allocation.get("expectedHarvestDate")
    farmer_exp_obj: Optional[date] = None
    if raw_farmer_exp:
        try:
            farmer_exp_obj = date.fromisoformat(str(raw_farmer_exp)[:10])
        except ValueError:
            farmer_exp_obj = None

    today = parse_strict_iso_date(reference_date, field_name="reference_date") if reference_date else datetime.now(timezone.utc).date()
    min_days, max_days, avg_days, duration_label, duration_prov = _parse_duration_window_days(cat_crop)
    multi_round = crop_id in MULTI_ROUND_CROP_IDS

    win_status = (
        "estimated"
        if (sowing_date_obj and min_days and max_days)
        else ("farmer_target_set" if farmer_exp_obj else ("duration_unavailable" if sowing_date_obj else "needs_sowing_date"))
    )
    harvest_window: Dict[str, Any] = {
        "status": win_status,
        "sowing_date": sowing_date_obj.isoformat() if sowing_date_obj else None,
        "farmer_expected_harvest_date": farmer_exp_obj.isoformat() if farmer_exp_obj else None,
        "expected_date_provenance": (
            "farmer_entered"
            if farmer_exp_obj
            else ("verified_catalog_estimate" if (sowing_date_obj and min_days and max_days) else "unavailable")
        ),
        "expected_window_start": None,
        "expected_window_end": None,
        "expected_mid_date": None,
        "days_elapsed": None,
        "days_to_window": None,
        "readiness_pct": None,
        "duration_days_range": [min_days, max_days] if (min_days and max_days) else None,
        "duration_label": duration_label,
        "duration_provenance": duration_prov,
        "disclaimer": (
            "Farmer-entered expected harvest date displayed alongside catalog reference. Confirm physical crop maturity signs before harvesting."
            if farmer_exp_obj
            else "Estimated harvest window derived from catalog maturity duration and sowing date. Confirm physical crop maturity signs in the field; estimated dates are never guaranteed."
        ),
    }

    if sowing_date_obj and min_days and max_days and avg_days:
        win_start = sowing_date_obj + timedelta(days=min_days)
        win_end = sowing_date_obj + timedelta(days=max_days)
        mid_dt = sowing_date_obj + timedelta(days=avg_days)
        days_elapsed = max(0, (today - sowing_date_obj).days)
        days_to_window = ((farmer_exp_obj - today).days if farmer_exp_obj else (win_start - today).days)
        readiness_pct = max(0, min(100, round((days_elapsed / max(1, avg_days)) * 100)))
        harvest_window.update(
            {
                "expected_window_start": win_start.isoformat(),
                "expected_window_end": win_end.isoformat(),
                "expected_mid_date": (farmer_exp_obj or mid_dt).isoformat(),
                "days_elapsed": days_elapsed,
                "days_to_window": days_to_window,
                "readiness_pct": readiness_pct,
            }
        )
    elif farmer_exp_obj:
        harvest_window.update(
            {
                "expected_window_start": farmer_exp_obj.isoformat(),
                "expected_window_end": farmer_exp_obj.isoformat(),
                "expected_mid_date": farmer_exp_obj.isoformat(),
                "days_to_window": (farmer_exp_obj - today).days,
            }
        )

    district = (farmer or {}).get("district")
    state = (farmer or {}).get("state")
    expected_prod = compute_expected_production(
        allocation,
        catalog_crop=cat_crop,
        farmer_yield_override=farmer_yield_override,
        district=district,
        state=state,
    )
    expected_mid_q = (expected_prod.get("total_expected_quintals") or {}).get("mid")
    crop_sales = (farmer or {}).get("cropSales") if isinstance((farmer or {}).get("cropSales"), list) else []
    actual_rollup = _compute_actual_harvest_rollups(
        all_records,
        alloc_id,
        crop_name,
        expected_mid_q,
        crop_sales=crop_sales,
    )

    # Pull crop health observations & seasonal observations for this allocation
    linked_disease = [
        d for d in (disease_history or [])
        if isinstance(d, dict) and (
            d.get("allocation_id") == alloc_id
            or (d.get("crop") and normalize_crop_token(d.get("crop")) == normalize_crop_token(crop_name))
        )
    ][:3]

    seasonal_stage = (
        (seasonal_match.get("current_growth_stage") if isinstance(seasonal_match, dict) else None)
        or allocation.get("currentGrowthStage")
        or ""
    )

    # Readiness classification
    if actual_rollup["record_count"] > 0 and str(allocation.get("cropStatus") or "").lower() == "harvested":
        readiness_code = "harvest_completed"
        readiness_label = "Harvest Recorded"
        next_steps = [
            f"{actual_rollup['total_actual_quintals']} quintals recorded across {actual_rollup['record_count']} harvest entry/entries.",
            "Continue post-harvest grading, drying/storage monitoring, and mandi price timing.",
        ]
    elif harvest_window["status"] == "needs_sowing_date":
        readiness_code = "needs_sowing_date"
        readiness_label = "Add Sowing Date to Estimate Harvest Window"
        next_steps = [
            "Enter and confirm your sowing/planting date to compute an estimated maturity window.",
            "Continue checking physical crop maturity signs in the field.",
        ]
    elif harvest_window["status"] == "duration_unavailable":
        readiness_code = "check_maturity_manually"
        readiness_label = "Verify Maturity Manually (Catalog Duration Unavailable)"
        next_steps = [
            "Catalog duration is not connected for this custom crop; track crop maturity signs directly in the field.",
        ]
    else:
        dtw = harvest_window["days_to_window"]
        if dtw is not None and dtw > 14:
            readiness_code = "growing_pre_maturity"
            readiness_label = f"Crop Developing (~{dtw} days to estimated window)"
            next_steps = [
                f"Maintain soil moisture and crop protection monitoring during {seasonal_stage or 'current stage'}.",
                "Plan advance labor/harvester booking and storage bags/crates.",
            ]
        elif dtw is not None and dtw > 0:
            readiness_code = "approaching_maturity"
            readiness_label = f"Maturity Approaching (~{dtw} days to window)"
            next_steps = [
                "Respect Pre-Harvest Interval (PHI): avoid foliar pesticide sprays.",
                "Inspect field maturity signs across multiple rows and check dry weather outlook.",
            ]
        else:
            win_end_iso = harvest_window["expected_window_end"]
            past_end = bool(win_end_iso and today > date.fromisoformat(win_end_iso))
            readiness_code = "past_estimated_window" if past_end else "harvest_window_open"
            readiness_label = "Overdue Field Inspection (Past Estimated Window)" if past_end else "Estimated Harvest Window Active"
            next_steps = [
                "Verify physical botanical maturity signs before harvesting.",
                "Complete harvest preparation checklist and record each harvest round as produce is picked/threshed.",
            ]

    try:
        acres = float(Decimal(str(allocation.get("allocatedAcres") or 0)).quantize(Decimal("0.01")))
    except (InvalidOperation, ValueError):
        acres = 0.0

    prep = _build_preparation_guidance(
        allocation,
        catalog_crop=cat_crop,
        acres=acres,
        multi_round=multi_round,
        days_to_window=harvest_window.get("days_to_window"),
        weather_forecast=weather_forecast,
        checklist_state=saved_checklist,
        disease_alerts=linked_disease,
    )
    post_harvest = _build_post_harvest_management(
        crop_name,
        catalog_crop=cat_crop,
        total_damaged_q=actual_rollup["total_damaged_quintals"],
        total_wasted_q=actual_rollup["total_wasted_quintals"],
    )

    return {
        "farmer_id": (farmer or {}).get("id"),
        "allocation_id": alloc_id,
        "crop_id": crop_id,
        "crop_name": crop_name,
        "variety": allocation.get("variety") or "",
        "allocated_acres": acres,
        "plot_id": allocation.get("plotId") or None,
        "plot_name": allocation.get("plotName") or "",
        "season": allocation.get("season") or (farmer or {}).get("season") or "",
        "crop_status": allocation.get("cropStatus") or "active",
        "current_growth_stage": seasonal_stage or "Not specified",
        "multi_round_supported": multi_round,
        "review_required": bool(saved_cfg.get("review_required")),
        "previous_crop_name": saved_cfg.get("previous_crop_name"),
        "pending_crop_change_to": saved_cfg.get("pending_crop_change_to"),
        "planning_notes": saved_cfg.get("notes") or "",
        "harvest_window": harvest_window,
        "readiness": {
            "code": readiness_code,
            "label": readiness_label,
            "next_steps": next_steps,
        },
        "expected_production": expected_prod,
        "harvest_preparation": prep,
        "post_harvest_management": post_harvest,
        "actual_summary": actual_rollup,
        "previous_observations": {
            "seasonal_stage": seasonal_stage or None,
            "seasonal_tasks_completed": seasonal_match.get("completed_tasks") if isinstance(seasonal_match, dict) else None,
            "recent_disease_alerts": [
                {
                    "id": d.get("id"),
                    "disease": d.get("disease"),
                    "date": d.get("diagnosis_date"),
                    "plot_name": d.get("plot_name"),
                }
                for d in linked_disease
            ],
            "farmer_notes": saved_cfg.get("notes") or "",
        },
        "in_catalog": bool(cat_crop),
        "catalog_icon": (cat_crop or {}).get("icon") or "🌾",
    }


def build_harvest_dashboard_summary(
    farmer: Dict[str, Any],
    *,
    weather_forecast: Optional[List[Dict[str, Any]]] = None,
    disease_history: Optional[List[Dict[str, Any]]] = None,
    reference_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Build complete multi-crop harvest planners, plot breakdown, calendar, and actual harvest history."""
    allocs = farmer.get("allocations") if isinstance(farmer.get("allocations"), list) else []
    harvest_state = farmer.get("harvestData") if isinstance(farmer.get("harvestData"), dict) else {}
    records = list(harvest_state.get("records") if isinstance(harvest_state.get("records"), list) else [])

    # Consider active/planned (plus harvested if they already have records) allocations independently
    relevant_allocs = [
        a for a in allocs
        if str(a.get("cropStatus") or "planned").lower() in {"active", "planned", "harvested"}
    ]

    planners: List[Dict[str, Any]] = []
    for alloc in relevant_allocs:
        planners.append(
            build_allocation_harvest_planner(
                alloc,
                farmer=farmer,
                harvest_state=harvest_state,
                weather_forecast=weather_forecast,
                disease_history=disease_history,
                reference_date=reference_date,
            )
        )

    # Aggregate expected & actual summaries cleanly without mixing unavailable crops as zero
    known_expected_q = [
        p["expected_production"]["total_expected_quintals"]["mid"]
        for p in planners
        if p["expected_production"].get("status") == "available"
        and p["expected_production"].get("total_expected_quintals")
    ]
    total_expected_mid_q = round(sum(known_expected_q), 2) if known_expected_q else None
    unavailable_yield_crops = [
        p["crop_name"] for p in planners if p["expected_production"].get("status") != "available"
    ]

    total_actual_dec = _dec_sum(records, "actual_quantity_quintals")
    total_damaged_dec = _dec_sum(records, "damaged_quantity_quintals")
    total_wasted_dec = _dec_sum(records, "wastage_quantity_quintals")
    total_stored_dec = sum((Decimal(str(p["actual_summary"]["total_stored_quintals"])) for p in planners), Decimal("0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    total_sold_dec = sum((Decimal(str(p["actual_summary"]["total_sold_quintals"])) for p in planners), Decimal("0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    total_remaining_dec = sum((Decimal(str(p["actual_summary"]["total_remaining_quintals"])) for p in planners), Decimal("0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    crop_sales = farmer.get("cropSales") if isinstance(farmer.get("cropSales"), list) else []
    realized_rev_dec = _dec_sum(crop_sales, "total_sale_amount") if crop_sales else None
    net_realized_dec = _dec_sum(crop_sales, "net_sale_realization") if crop_sales else None

    total_actual_q = float(total_actual_dec)
    total_damaged_q = float(total_damaged_dec)
    total_wasted_q = float(total_wasted_dec)

    active_crop_by_alloc = {
        str(a.get("id") or ""): normalize_crop_token(str(a.get("cropName") or ""))
        for a in allocs
    }
    annotated_records = []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        r_copy = dict(rec)
        alloc_token = active_crop_by_alloc.get(str(rec.get("allocation_id") or ""))
        rec_token = normalize_crop_token(str(rec.get("crop_name") or ""))
        if alloc_token and rec_token and alloc_token != rec_token:
            r_copy["historical_crop_mismatch"] = True
        annotated_records.append(r_copy)

    calendar_items = [
        {
            "allocation_id": p["allocation_id"],
            "crop_name": p["crop_name"],
            "plot_name": p["plot_name"],
            "allocated_acres": p["allocated_acres"],
            "sowing_date": p["harvest_window"]["sowing_date"],
            "farmer_expected_harvest_date": p["harvest_window"]["farmer_expected_harvest_date"],
            "expected_date_provenance": p["harvest_window"]["expected_date_provenance"],
            "expected_window_start": p["harvest_window"]["expected_window_start"],
            "expected_window_end": p["harvest_window"]["expected_window_end"],
            "readiness_code": p["readiness"]["code"],
            "readiness_label": p["readiness"]["label"],
            "review_required": p.get("review_required", False),
        }
        for p in planners
    ]
    calendar_items.sort(key=lambda c: c.get("expected_window_start") or "9999-12-31")

    ready_count = sum(
        1 for p in planners if p["readiness"]["code"] in {"harvest_window_open", "past_estimated_window", "approaching_maturity"}
    )

    records_sorted = sorted(annotated_records, key=lambda r: (str(r.get("harvest_date") or ""), int(r.get("round_number") or 1), str(r.get("recorded_at") or "")), reverse=True)
    notices = list(harvest_state.get("cropChangeNotices") or []) if isinstance(harvest_state.get("cropChangeNotices"), list) else []

    return {
        "farmer_id": farmer.get("id"),
        "planners": planners,
        "calendar": calendar_items,
        "records": records_sorted,
        "crop_change_notices": notices,
        "counts": {
            "active_planners": len(planners),
            "ready_or_approaching": ready_count,
            "total_records": len(records_sorted),
            "review_required_count": sum(1 for p in planners if p.get("review_required")),
        },
        "production_summary": {
            "total_expected_quintals_mid": total_expected_mid_q,
            "total_expected_tonnes_mid": round(total_expected_mid_q / 10.0, 2) if total_expected_mid_q is not None else None,
            "unavailable_yield_crops": unavailable_yield_crops,
            "total_actual_quintals": total_actual_q,
            "total_actual_tonnes": float((total_actual_dec / Decimal("10")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            "total_damaged_quintals": total_damaged_q,
            "total_wasted_quintals": total_wasted_q,
            "total_stored_quintals": float(total_stored_dec),
            "total_sold_quintals": float(total_sold_dec),
            "total_remaining_quintals": float(total_remaining_dec),
            "realized_sales_count": len(crop_sales),
            "total_realized_revenue_inr": float(realized_rev_dec) if realized_rev_dec is not None else None,
            "total_net_sales_realization_inr": float(net_realized_dec) if net_realized_dec is not None else None,
        },
    }


def build_actual_harvest_entry(
    *,
    allocation: Dict[str, Any],
    farmer_plots: List[Dict[str, Any]],
    harvest_date: str,
    actual_quantity: float,
    quantity_unit: str,
    quality_grade: str,
    damaged_quantity: float,
    wastage_quantity: float,
    round_number: int,
    notes: str,
    existing_records: List[Dict[str, Any]],
    storage_quantity: float = 0.0,
    sold_quantity: float = 0.0,
    farmer_id: Optional[str] = None,
    client_request_id: Optional[str] = None,
    plot_id: Optional[str] = None,
    editing_record_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate and construct an actual harvest record with Decimal precision, duplicate prevention, and unit normalization."""
    h_date = parse_strict_iso_date(harvest_date, field_name="harvest_date")
    actual_dec = validate_decimal_quantity(actual_quantity, field_name="actual_quantity", allow_zero=False)
    damaged_dec = validate_decimal_quantity(damaged_quantity, field_name="damaged_quantity", allow_zero=True)
    wastage_dec = validate_decimal_quantity(wastage_quantity, field_name="wastage_quantity", allow_zero=True)
    storage_dec = validate_decimal_quantity(storage_quantity, field_name="storage_quantity", allow_zero=True)
    sold_dec = validate_decimal_quantity(sold_quantity, field_name="sold_quantity", allow_zero=True)

    unit_clean = (quantity_unit or "quintals").strip().lower()
    if unit_clean not in QUANTITY_UNITS:
        raise HTTPException(status_code=422, detail=f"quantity_unit must be one of {list(QUANTITY_UNITS)}.")

    if storage_dec + sold_dec > actual_dec:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Stored quantity ({storage_dec} {unit_clean}) plus sold quantity ({sold_dec} {unit_clean}) "
                f"cannot exceed harvested quantity ({actual_dec} {unit_clean})."
            ),
        )

    remaining_dec = (actual_dec - sold_dec).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    unallocated_dec = (actual_dec - storage_dec - sold_dec).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)

    grade_clean = (quality_grade or "Standard / Fair").strip()
    if len(grade_clean) > 64:
        raise HTTPException(status_code=422, detail="quality_grade must be 64 characters or fewer.")

    if not isinstance(round_number, int) or round_number < 1 or round_number > 100:
        raise HTTPException(status_code=422, detail="round_number must be an integer between 1 and 100.")

    clean_req_id = " ".join(str(client_request_id or "").split()).strip()[:80] or None
    if clean_req_id and not editing_record_id:
        if any(str(rec.get("client_request_id") or "") == clean_req_id for rec in existing_records):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "DUPLICATE_HARVEST_RECORD",
                    "message": f"Harvest submission '{clean_req_id}' has already been recorded.",
                },
            )

    alloc_id = str(allocation.get("id") or "")
    resolved_plot_id = (plot_id or allocation.get("plotId") or "").strip() or None
    resolved_plot_name = allocation.get("plotName") or ""
    if resolved_plot_id:
        matched_plot = next((p for p in farmer_plots if str(p.get("id") or "") == resolved_plot_id), None)
        if not matched_plot:
            raise HTTPException(status_code=404, detail="Selected plot was not found in your farm profile.")
        resolved_plot_name = matched_plot.get("plotName") or resolved_plot_name

    # Prevent duplicate record for the same (allocation_id, harvest_date, round_number)
    for rec in existing_records:
        if editing_record_id and rec.get("id") == editing_record_id:
            continue
        if (
            rec.get("allocation_id") == alloc_id
            and rec.get("harvest_date") == h_date.isoformat()
            and int(rec.get("round_number") or 1) == round_number
        ):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "DUPLICATE_HARVEST_RECORD",
                    "message": (
                        f"A harvest record for '{allocation.get('cropName')}' on {h_date.isoformat()} "
                        f"(Round {round_number}) already exists. Edit the existing record or choose another round number."
                    ),
                },
            )

    actual_q = float(convert_to_quintals_dec(actual_dec, unit_clean))
    damaged_q = float(convert_to_quintals_dec(damaged_dec, unit_clean))
    wastage_q = float(convert_to_quintals_dec(wastage_dec, unit_clean))
    storage_q = float(convert_to_quintals_dec(storage_dec, unit_clean))
    sold_q = float(convert_to_quintals_dec(sold_dec, unit_clean))
    remaining_q = float(convert_to_quintals_dec(remaining_dec, unit_clean))
    unallocated_q = float(convert_to_quintals_dec(unallocated_dec, unit_clean))
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    return {
        "id": editing_record_id or f"harv_{uuid.uuid4().hex[:14]}",
        "farmer_id": farmer_id,
        "client_request_id": clean_req_id,
        "allocation_id": alloc_id,
        "plot_id": resolved_plot_id,
        "plot_name": resolved_plot_name,
        "crop_name": str(allocation.get("cropName") or ""),
        "variety": str(allocation.get("variety") or ""),
        "harvest_date": h_date.isoformat(),
        "round_number": round_number,
        "quantity_unit": unit_clean,
        "actual_quantity": float(actual_dec),
        "actual_quantity_quintals": actual_q,
        "damaged_quantity": float(damaged_dec),
        "damaged_quantity_quintals": damaged_q,
        "wastage_quantity": float(wastage_dec),
        "wastage_quantity_quintals": wastage_q,
        "storage_quantity": float(storage_dec),
        "storage_quantity_quintals": storage_q,
        "sold_quantity": float(sold_dec),
        "sold_quantity_quintals": sold_q,
        "remaining_quantity": float(remaining_dec),
        "remaining_quantity_quintals": remaining_q,
        "unallocated_quantity": float(unallocated_dec),
        "unallocated_quantity_quintals": unallocated_q,
        "quality_grade": grade_clean,
        "notes": (notes or "").strip()[:1000],
        "recorded_at": now_iso,
        "updated_at": now_iso,
    }
