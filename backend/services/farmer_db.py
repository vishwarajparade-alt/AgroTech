"""
AgroTech AI — SQLAlchemy Persistence Adapter for Farmer Accounts, Profiles,
Preferences, Farming Records, Crop Recommendations, and Farm Reports.

Provides a clean relational persistence layer backed by MySQL 8 (or SQLite in tests)
whenever `DATABASE_URL` is configured, while preserving the exact dictionary structure
expected by `routers/farmer.py` and downstream modules.
"""

from __future__ import annotations

import copy
import math
import re
import threading
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import JSON as SA_JSON, column as sa_column, inspect as sa_inspect, insert as sa_insert, select, table as sa_table, update as sa_update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, load_only, noload

from database import get_engine, is_database_configured, session_scope
from db_models import (
    CropRecommendationModel,
    FarmCropAllocationModel,
    FarmPlotModel,
    FarmerProfileModel,
    FarmReportModel,
    FarmingRecordModel,
    UserModel,
    UserPreferenceModel,
)

ACTIVE_ALLOCATION_STATUSES = {"active", "planned"}
VALID_ALLOCATION_STATUSES = {"planned", "active", "harvested", "archived"}
VALID_LOCATION_PERMISSIONS = {"unknown", "granted", "denied", "unavailable"}
VALID_LOCATION_SOURCES = {"gps", "manual"}
_HECTARES_TO_ACRES = Decimal("2.47105")
_TWO_DP = Decimal("0.01")
_SIX_DP = Decimal("0.000001")
_SQLITE_TX_LOCK = threading.Lock()
_SCHEMA_CAPS_LOCK = threading.Lock()
_SCHEMA_CAPS_CACHE: Dict[Tuple[int, str], Dict[str, Any]] = {}


def reset_schema_capabilities_cache() -> None:
    """Clear cached per-engine schema metadata (called when SQLAlchemy engines are reset)."""
    with _SCHEMA_CAPS_LOCK:
        _SCHEMA_CAPS_CACHE.clear()


def _get_schema_capabilities(session: Session) -> Dict[str, Any]:
    """Inspect existing DB tables and farmer_profiles columns once per SQLAlchemy Engine."""
    bind = session.get_bind()
    engine_obj = getattr(bind, "engine", bind)
    cache_key = (id(engine_obj), str(getattr(engine_obj, "url", "")))
    with _SCHEMA_CAPS_LOCK:
        cached = _SCHEMA_CAPS_CACHE.get(cache_key)
        if cached is not None:
            return cached

    insp = sa_inspect(bind)
    tables = set(insp.get_table_names())
    profile_cols = (
        {col["name"] for col in insp.get_columns("farmer_profiles")}
        if "farmer_profiles" in tables
        else set()
    )
    caps = {
        "has_farm_plots": "farm_plots" in tables,
        "has_crop_allocations": "farm_crop_allocations" in tables,
        "profile_cols": profile_cols,
        "has_full_profile_schema": {c.name for c in FarmerProfileModel.__table__.columns}.issubset(profile_cols),
    }
    with _SCHEMA_CAPS_LOCK:
        _SCHEMA_CAPS_CACHE[cache_key] = caps
    return caps


def _safe_loaded_attr(obj: Any, attr_name: str, default: Any = None) -> Any:
    """Read an ORM attribute only when loaded so unmigrated columns never trigger lazy SQL."""
    if obj is None:
        return default
    try:
        if attr_name in sa_inspect(obj).unloaded:
            return default
    except Exception:
        pass
    return getattr(obj, attr_name, default)


@contextmanager
def _sqlite_tx_guard() -> Iterator[None]:
    """Serialize write transactions when running against SQLite (MySQL uses SELECT ... FOR UPDATE)."""
    engine = get_engine()
    if engine is not None and engine.dialect.name == "sqlite":
        with _SQLITE_TX_LOCK:
            yield
    else:
        yield


def parse_acreage_decimal(raw_value: Any, *, allow_zero: bool = True) -> Optional[Decimal]:
    """Parse acreage (number or strings like '6.4 acres' / '2 ha') into Decimal(0.01) acres."""
    if raw_value is None:
        return None
    if isinstance(raw_value, bool):
        raise HTTPException(status_code=422, detail="Farm acreage must be a valid number.")
    if isinstance(raw_value, (int, float, Decimal)):
        try:
            dec = Decimal(str(raw_value))
        except InvalidOperation as exc:
            raise HTTPException(status_code=422, detail="Farm acreage must be a valid number.") from exc
        if not dec.is_finite():
            raise HTTPException(status_code=422, detail="Farm acreage must be a finite number.")
    else:
        text = str(raw_value).strip().lower()
        if not text:
            return None
        match = re.search(r"-?\d+(?:\.\d+)?", text)
        if not match:
            raise HTTPException(status_code=422, detail="Enter a valid numeric acreage value (e.g., 6.4 acres).")
        try:
            dec = Decimal(match.group(0))
        except InvalidOperation as exc:
            raise HTTPException(status_code=422, detail="Farm acreage must be a valid number.") from exc
        if re.search(r"\b(?:ha|hectare|hectares)\b", text):
            dec = dec * _HECTARES_TO_ACRES

    if dec < Decimal("0"):
        raise HTTPException(status_code=422, detail="Farm acreage cannot be negative.")
    if dec > Decimal("1000000"):
        raise HTTPException(status_code=422, detail="Farm acreage exceeds supported maximum (1,000,000 acres).")
    quantized = dec.quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    if not allow_zero and quantized <= Decimal("0.00"):
        raise HTTPException(status_code=422, detail="Allocated crop acreage must be greater than 0 acres.")
    return quantized


def format_farm_area_label(acres: Optional[Decimal]) -> str:
    if acres is None:
        return ""
    val = f"{acres:.2f}".rstrip("0").rstrip(".")
    return f"{val} acres"


def parse_planting_date(raw_date: Any) -> Optional[date]:
    if raw_date is None or raw_date == "":
        return None
    if isinstance(raw_date, date) and not isinstance(raw_date, datetime):
        return raw_date
    text = str(raw_date).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Planting date must use YYYY-MM-DD format.") from exc


def parse_expected_harvest_date(raw_date: Any) -> Optional[date]:
    if raw_date is None or raw_date == "":
        return None
    if isinstance(raw_date, date) and not isinstance(raw_date, datetime):
        return raw_date
    text = str(raw_date).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Expected harvesting date must use YYYY-MM-DD format.") from exc


def resolve_land_breakdown(
    *,
    total_acres: Optional[Decimal],
    cultivable_raw: Any = None,
    non_cultivable_raw: Any = None,
    cultivable_supplied: bool = False,
    non_cultivable_supplied: bool = False,
    current_cultivable: Optional[Decimal] = None,
    current_non_cultivable: Optional[Decimal] = None,
) -> Tuple[Optional[Decimal], Optional[Decimal], Optional[Decimal]]:
    """
    Validate and resolve `(total_acres, cultivable_acres, non_cultivable_acres)` in Decimal(0.01)
    without ever inventing values or silently altering conflicting farmer inputs.
    """
    cult_dec: Optional[Decimal] = None
    non_cult_dec: Optional[Decimal] = None
    if cultivable_supplied and cultivable_raw not in (None, ""):
        cult_dec = parse_acreage_decimal(cultivable_raw, allow_zero=True)
    if non_cultivable_supplied and non_cultivable_raw not in (None, ""):
        non_cult_dec = parse_acreage_decimal(non_cultivable_raw, allow_zero=True)

    if total_acres is None:
        if cult_dec is not None and non_cult_dec is not None:
            total_acres = (cult_dec + non_cult_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        elif cult_dec is not None:
            total_acres = cult_dec
            non_cult_dec = Decimal("0.00")
        elif non_cult_dec is not None:
            raise HTTPException(
                status_code=422,
                detail="Please enter total farm area or cultivable land alongside non-cultivable land.",
            )
        return total_acres, cult_dec, non_cult_dec

    if cult_dec is not None and non_cult_dec is not None:
        if (cult_dec + non_cult_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP) != total_acres:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Cultivable land ({cult_dec} acres) + non-cultivable land ({non_cult_dec} acres) "
                    f"must equal total farm area ({total_acres} acres)."
                ),
            )
        return total_acres, cult_dec, non_cult_dec

    if cult_dec is not None:
        if cult_dec > total_acres:
            raise HTTPException(
                status_code=422,
                detail=f"Cultivable land ({cult_dec} acres) cannot exceed total farm area ({total_acres} acres).",
            )
        return total_acres, cult_dec, (total_acres - cult_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)

    if non_cult_dec is not None:
        if non_cult_dec > total_acres:
            raise HTTPException(
                status_code=422,
                detail=f"Non-cultivable land ({non_cult_dec} acres) cannot exceed total farm area ({total_acres} acres).",
            )
        return total_acres, (total_acres - non_cult_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP), non_cult_dec

    # Neither cultivable nor non-cultivable explicitly supplied in this update:
    if current_non_cultivable is not None:
        if total_acres < current_non_cultivable:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Total farm area ({total_acres} acres) cannot be smaller than recorded non-cultivable land "
                    f"({current_non_cultivable} acres). Adjust land breakdown first."
                ),
            )
        derived_cult = (total_acres - current_non_cultivable).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        return total_acres, derived_cult, current_non_cultivable

    if current_cultivable is not None and current_cultivable <= total_acres:
        return total_acres, current_cultivable, (total_acres - current_cultivable).quantize(_TWO_DP, rounding=ROUND_HALF_UP)

    return total_acres, total_acres, Decimal("0.00")


def validate_initial_crop_allocations(
    initial_crops: Any,
    *,
    cultivable_cap: Optional[Decimal],
    default_season: str = "",
) -> List[Dict[str, Any]]:
    """Validate optional multi-crop registration allocations against cultivable land in Decimal(0.01)."""
    if not initial_crops:
        return []
    if not isinstance(initial_crops, list):
        raise HTTPException(status_code=422, detail="initialCrops must be a list of crop allocations.")

    normalized: List[Dict[str, Any]] = []
    running_sum = Decimal("0.00")
    for idx, item in enumerate(initial_crops, start=1):
        if not isinstance(item, dict):
            raise HTTPException(status_code=422, detail=f"Crop allocation #{idx} must be an object.")
        crop_name = str(item.get("cropName") or "").strip()[:100]
        if not crop_name:
            raise HTTPException(status_code=422, detail=f"Crop name is required for crop #{idx}.")
        acres_dec = parse_acreage_decimal(item.get("allocatedAcres"), allow_zero=False)
        assert acres_dec is not None

        raw_sowing = item.get("sowingDate") if item.get("sowingDate") not in (None, "") else item.get("plantingDate")
        sowing_dt = parse_planting_date(raw_sowing)
        harvest_dt = parse_expected_harvest_date(item.get("expectedHarvestDate"))
        if sowing_dt and harvest_dt and harvest_dt < sowing_dt:
            raise HTTPException(
                status_code=422,
                detail=f"Expected harvesting date for '{crop_name}' cannot be earlier than its sowing date.",
            )

        status = str(item.get("cropStatus") or "active").strip().lower()
        if status not in ACTIVE_ALLOCATION_STATUSES:
            status = "active"

        running_sum = (running_sum + acres_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        sowing_iso = sowing_dt.isoformat() if sowing_dt else ""
        harvest_iso = harvest_dt.isoformat() if harvest_dt else ""
        irr_clean = str(item.get("irrigationInfo") or item.get("irrigationMethod") or "").strip()[:160]
        normalized.append(
            {
                "id": f"alloc_{uuid.uuid4().hex[:12]}",
                "cropId": str(item.get("cropId") or "").strip()[:64],
                "cropName": crop_name,
                "variety": str(item.get("variety") or "").strip()[:100],
                "allocatedAcres": float(acres_dec),
                "season": str(item.get("season") or default_season or "").strip()[:64],
                "plantingDate": sowing_iso,
                "sowingDate": sowing_iso,
                "expectedHarvestDate": harvest_iso,
                "currentGrowthStage": str(item.get("currentGrowthStage") or "").strip()[:80],
                "cropStatus": status,
                "irrigationInfo": irr_clean,
                "irrigationMethod": irr_clean,
                "soilNotes": str(item.get("soilNotes") or "").strip()[:1000],
                "confirmed": True,
            }
        )

    if cultivable_cap is None or cultivable_cap <= Decimal("0.00"):
        raise HTTPException(
            status_code=422,
            detail="Please enter positive cultivable land acreage before allocating crops.",
        )
    if running_sum > cultivable_cap:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Total allocated crop area ({running_sum} acres) exceeds cultivable land "
                f"({cultivable_cap} acres)."
            ),
        )
    return normalized


def parse_coord_decimal(raw_val: Any, *, min_val: float, max_val: float, field_label: str) -> Optional[Decimal]:
    if raw_val is None or raw_val == "":
        return None
    if isinstance(raw_val, bool):
        raise HTTPException(status_code=422, detail=f"{field_label} must be a valid coordinate.")
    try:
        fval = float(raw_val)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"{field_label} must be a valid coordinate.") from exc
    if not math.isfinite(fval) or fval < min_val or fval > max_val:
        raise HTTPException(status_code=422, detail=f"{field_label} must be between {min_val} and {max_val}.")
    return Decimal(str(fval)).quantize(_SIX_DP, rounding=ROUND_HALF_UP)


def validate_location_fields(
    updates: Dict[str, Any],
    *,
    current_lat: Optional[Decimal] = None,
    current_lon: Optional[Decimal] = None,
    current_perm: str = "unknown",
    current_source: str = "manual",
) -> Tuple[Optional[Decimal], Optional[Decimal], str, str]:
    perm = str(
        updates.get("locationPermissionStatus", current_perm) or "unknown"
    ).strip().lower()
    if perm not in VALID_LOCATION_PERMISSIONS:
        raise HTTPException(
            status_code=422,
            detail=f"locationPermissionStatus must be one of {sorted(VALID_LOCATION_PERMISSIONS)}.",
        )
    source = str(
        updates.get("locationSource", current_source) or "manual"
    ).strip().lower()
    if source not in VALID_LOCATION_SOURCES:
        raise HTTPException(
            status_code=422,
            detail=f"locationSource must be one of {sorted(VALID_LOCATION_SOURCES)}.",
        )

    lat = (
        parse_coord_decimal(updates["latitude"], min_val=-90.0, max_val=90.0, field_label="latitude")
        if "latitude" in updates
        else current_lat
    )
    lon = (
        parse_coord_decimal(updates["longitude"], min_val=-180.0, max_val=180.0, field_label="longitude")
        if "longitude" in updates
        else current_lon
    )

    if ("latitude" in updates and lat is not None) or ("longitude" in updates and lon is not None):
        if source == "gps" and perm != "granted":
            raise HTTPException(
                status_code=422,
                detail="GPS coordinates cannot be saved unless location permission is granted.",
            )
    if perm in ("denied", "unavailable"):
        source = "manual"
        if "latitude" not in updates:
            lat = None
        if "longitude" not in updates:
            lon = None
    return lat, lon, perm, source


def compute_land_summary(
    total_acres: Optional[Decimal],
    allocations: List[Dict[str, Any]],
    plots: Optional[List[Dict[str, Any]]] = None,
    *,
    cultivable_acres: Optional[Decimal] = None,
    non_cultivable_acres: Optional[Decimal] = None,
) -> Dict[str, Any]:
    allocated_dec = Decimal("0.00")
    for alloc in allocations:
        status = str(alloc.get("cropStatus") or "planned").lower()
        if status in ACTIVE_ALLOCATION_STATUSES:
            try:
                allocated_dec += Decimal(str(alloc.get("allocatedAcres") or 0))
            except (InvalidOperation, ValueError):
                pass
    allocated_dec = allocated_dec.quantize(_TWO_DP, rounding=ROUND_HALF_UP)

    plot_list = plots or []
    plot_acres_dec = Decimal("0.00")
    for pl in plot_list:
        try:
            plot_acres_dec += Decimal(str(pl.get("acres") or 0))
        except (InvalidOperation, ValueError):
            pass
    plot_acres_dec = plot_acres_dec.quantize(_TWO_DP, rounding=ROUND_HALF_UP)

    eff_cult_dec = cultivable_acres
    eff_non_cult_dec = non_cultivable_acres
    if eff_cult_dec is None and total_acres is not None:
        if eff_non_cult_dec is not None:
            eff_cult_dec = max(Decimal("0.00"), total_acres - eff_non_cult_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        else:
            eff_cult_dec = total_acres
            eff_non_cult_dec = Decimal("0.00")
    elif eff_cult_dec is not None and eff_non_cult_dec is None and total_acres is not None:
        eff_non_cult_dec = max(Decimal("0.00"), total_acres - eff_cult_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)

    remaining_dec: Optional[Decimal] = None
    if eff_cult_dec is not None:
        remaining_dec = (eff_cult_dec - allocated_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    allocated_float = float(allocated_dec)
    return {
        "totalAcres": float(total_acres) if total_acres is not None else None,
        "cultivableAcres": float(eff_cult_dec) if eff_cult_dec is not None else None,
        "nonCultivableAcres": float(eff_non_cult_dec) if eff_non_cult_dec is not None else None,
        "allocatedAcres": allocated_float,
        "occupiedAcres": allocated_float,
        "remainingAcres": float(remaining_dec) if remaining_dec is not None else None,
        "plotCount": len(plot_list),
        "totalPlotAcres": float(plot_acres_dec),
        "allocations": allocations,
    }


def build_farm_dashboard_summary(farmer: Dict[str, Any]) -> Dict[str, Any]:
    """Compute real, unfabricated farm overview KPIs and breakdowns from saved profile, plots, and crops."""
    total_acres = farmer.get("totalFarmAcres")
    cultivable_acres = farmer.get("cultivableAcres") if farmer.get("cultivableAcres") is not None else total_acres
    non_cultivable_acres = farmer.get("nonCultivableAcres") if farmer.get("nonCultivableAcres") is not None else (0.0 if total_acres is not None else None)
    occupied_acres = float(farmer.get("occupiedAcres") if farmer.get("occupiedAcres") is not None else (farmer.get("allocatedAcres") or 0.0))
    remaining_acres = farmer.get("remainingAcres")
    allocs = farmer.get("allocations") if isinstance(farmer.get("allocations"), list) else []
    plots = farmer.get("plots") if isinstance(farmer.get("plots"), list) else []
    active_allocs = [a for a in allocs if str(a.get("cropStatus") or "planned").lower() in ACTIVE_ALLOCATION_STATUSES]
    denom = float(cultivable_acres) if (cultivable_acres is not None and float(cultivable_acres) > 0) else (float(total_acres) if total_acres else 0.0)
    utilization_pct = round(min(100.0, (occupied_acres / denom) * 100.0), 1) if denom > 0 else 0.0

    budget_plan = farmer.get("budgetPlan") if isinstance(farmer.get("budgetPlan"), dict) else None
    budget_revs = farmer.get("budgetRevisions") if isinstance(farmer.get("budgetRevisions"), list) else []
    calc = (budget_plan.get("calculated") if budget_plan and isinstance(budget_plan.get("calculated"), dict) else None) or {}
    actual_spent_val = calc.get("actual_spent_total")
    if actual_spent_val is None and budget_plan and isinstance(budget_plan.get("actualExpenses"), list):
        actual_spent_val = sum(float(e.get("amount") or 0.0) for e in budget_plan["actualExpenses"] if isinstance(e, dict))
    budget_summary = {
        "hasPlan": bool(budget_plan),
        "totalBudget": farmer.get("totalBudget") if farmer.get("totalBudget") is not None else (budget_plan.get("availableBudget") if budget_plan else None),
        "estimatedInvestment": calc.get("total_farm_investment"),
        "actualSpentTotal": round(float(actual_spent_val), 2) if actual_spent_val is not None else None,
        "expectedRevenue": calc.get("total_expected_revenue"),
        "estimatedProfit": calc.get("overall_estimated_profit"),
        "revisionsCount": len(budget_revs),
        "currency": "INR",
    }

    raw_sales = farmer.get("cropSales") if isinstance(farmer.get("cropSales"), list) else []
    valid_sales = [s for s in raw_sales if isinstance(s, dict) and s.get("id")]
    total_gross_rev = round(sum(float(s.get("total_sale_amount") or 0.0) for s in valid_sales), 2) if valid_sales else None
    total_selling_exp = round(sum(float(s.get("total_selling_expenses") or 0.0) for s in valid_sales), 2) if valid_sales else None
    has_actual_exp = actual_spent_val is not None and float(actual_spent_val) > 0
    net_pl = (
        round(float(total_gross_rev) - float(actual_spent_val) - float(total_selling_exp or 0.0), 2)
        if (valid_sales and has_actual_exp)
        else None
    )
    financial_summary = {
        "salesCount": len(valid_sales),
        "totalGrossRevenue": total_gross_rev,
        "totalSellingExpenses": total_selling_exp,
        "actualExpensesTotal": round(float(actual_spent_val), 2) if has_actual_exp else None,
        "hasSales": bool(valid_sales),
        "hasExpenses": has_actual_exp,
        "netProfitLoss": net_pl,
        "currency": "INR",
    }

    has_location = bool((farmer.get("district") or "").strip() and ((farmer.get("village") or "").strip() or (farmer.get("state") or "").strip()))
    has_water = bool((farmer.get("waterAvailability") or "").strip() or (farmer.get("waterSource") or "").strip())
    completeness_checks = [
        ("Farmer Name", bool((farmer.get("name") or "").strip())),
        ("Farm Location", has_location),
        ("Total Land Acreage", total_acres is not None and float(total_acres) > 0),
        ("Soil Type", bool((farmer.get("soilType") or "").strip())),
        ("Water / Irrigation", has_water),
        ("Farming Type", bool((farmer.get("farmingType") or "").strip())),
        ("Crop Allocations", len(allocs) > 0),
    ]
    completed_count = sum(1 for _, ok in completeness_checks if ok)
    missing_fields = [label for label, ok in completeness_checks if not ok]
    completeness_pct = round((completed_count / len(completeness_checks)) * 100)

    if total_acres is None or float(total_acres) <= 0:
        farm_status = "No land configured"
    elif not allocs:
        farm_status = "Setup needed"
    elif any(str(a.get("cropStatus") or "").lower() == "active" for a in allocs):
        farm_status = "Active cultivation"
    else:
        farm_status = "Planning"

    return {
        "farmerName": farmer.get("name") or "",
        "season": farmer.get("season") or "",
        "farmingExperience": farmer.get("farmingExperience") or "",
        "farmingType": farmer.get("farmingType") or "",
        "soilTestInfo": farmer.get("soilTestInfo") or "",
        "verified": bool(farmer.get("verified", True)),
        "totalAcres": total_acres,
        "cultivableAcres": cultivable_acres,
        "nonCultivableAcres": non_cultivable_acres,
        "occupiedAcres": occupied_acres,
        "remainingAcres": remaining_acres,
        "utilizationPct": utilization_pct,
        "plotCount": len(plots),
        "totalPlotAcres": farmer.get("totalPlotAcres") or 0.0,
        "activeCropCount": len(active_allocs),
        "totalCropCount": len(allocs),
        "farmStatus": farm_status,
        "profileCompleteness": {
            "percentage": completeness_pct,
            "completedCount": completed_count,
            "totalChecks": len(completeness_checks),
            "missingFields": missing_fields,
        },
        "budgetSummary": budget_summary,
        "financialSummary": financial_summary,
        "plots": plots,
        "allocations": allocs,
        "location": {
            "village": farmer.get("village") or "",
            "taluka": farmer.get("taluka") or "",
            "district": farmer.get("district") or "",
            "state": farmer.get("state") or "",
            "country": farmer.get("country") or "India",
            "latitude": farmer.get("latitude"),
            "longitude": farmer.get("longitude"),
            "locationPermissionStatus": farmer.get("locationPermissionStatus") or "unknown",
            "locationSource": farmer.get("locationSource") or "manual",
        },
        "soilAndWater": {
            "soilType": farmer.get("soilType") or "",
            "waterAvailability": farmer.get("waterAvailability") or "",
            "waterSource": farmer.get("waterSource") or "",
            "irrigationFacilities": farmer.get("irrigationFacilities") or "",
        },
    }


def detect_dependent_plans(farmer_or_user: Any) -> List[str]:
    """Identify existing plans that depend on the farmer's crop allocations."""
    affected: List[str] = []
    if isinstance(farmer_or_user, dict):
        checks = [
            ("Budget Plan", farmer_or_user.get("budgetPlan") or farmer_or_user.get("budgetRevisions")),
            ("Seasonal Planner", farmer_or_user.get("seasonalPlan")),
            (
                "Crop Recommendations",
                farmer_or_user.get("activeCropRecommendation") or farmer_or_user.get("cropRecommendations"),
            ),
            ("Selected Crop Plan", farmer_or_user.get("selectedCropRequirements")),
        ]
    else:
        profile = farmer_or_user.profile
        checks = [
            ("Budget Plan", (profile.budget_plan_json if profile else None) or (profile.budget_revisions_json if profile else None)),
            ("Seasonal Planner", profile.seasonal_plan_json if profile else None),
            (
                "Crop Recommendations",
                (profile.active_crop_recommendation_json if profile else None)
                or getattr(farmer_or_user, "crop_recommendations", None),
            ),
            ("Selected Crop Plan", profile.selected_crop_requirements_json if profile else None),
        ]
    for label, val in checks:
        if val:
            affected.append(label)
    return affected


def normalize_email(raw_email: Optional[str]) -> str:
    return (raw_email or "").strip().lower()


def normalize_mobile(raw_mobile: Optional[str]) -> str:
    digits = re.sub(r"\D", "", raw_mobile or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits


def _optional_mobile(raw_mobile: Optional[str]) -> Optional[str]:
    norm = normalize_mobile(raw_mobile)
    if re.fullmatch(r"[6-9]\d{9}", norm):
        return norm
    return None


def _ensure_hashed_password(raw_or_hashed: str, hash_pw_fn: Callable[[str], str]) -> str:
    val = (raw_or_hashed or "").strip()
    if val.startswith("pbkdf2_sha256$") and len(val.split("$")) == 4:
        return val
    return hash_pw_fn(val)


def _farming_record_to_dict(row: FarmingRecordModel) -> Dict[str, Any]:
    return {
        "id": row.id,
        "season": row.season,
        "crop": row.crop,
        "yield": row.yield_text,
        "revenue": row.revenue,
        "profit": row.profit,
        "risk": row.risk,
        "score": row.score,
        "loggedAt": row.logged_at,
    }


def _crop_rec_to_dict(row: CropRecommendationModel) -> Dict[str, Any]:
    farm_details = row.farm_details_json or {}
    farmer_selected = row.farmer_selected_crops_json or []
    ai_alts = row.ai_alternatives_json or []
    final_plan = row.final_plan_json or []
    fin_summary = row.financial_summary_json or {}
    return {
        "id": row.id,
        "farmerId": row.farmer_code or row.user_id,
        "createdAt": row.created_at,
        "budget": row.budget,
        "confirmed": bool(fin_summary.get("confirmed", True)),
        "farmDetails": farm_details,
        "farm_details": farm_details,
        "farmerSelectedCrops": farmer_selected,
        "farmer_selected_crops": farmer_selected,
        "aiAlternatives": ai_alts,
        "ai_alternatives": ai_alts,
        "finalPlan": final_plan,
        "final_plan": final_plan,
        "financialSummary": fin_summary,
        "financial_summary": fin_summary,
    }


def _farm_report_to_dict(row: FarmReportModel) -> Dict[str, Any]:
    return {
        "id": row.id,
        "title": row.title,
        "format": row.report_format,
        "generatedAt": row.generated_at,
        "source": row.source,
        "summary": row.summary_json or {},
    }


def _plot_to_dict(row: FarmPlotModel) -> Dict[str, Any]:
    return {
        "id": row.id,
        "farmerId": row.user_id,
        "plotName": row.plot_name,
        "acres": float(Decimal(str(row.acres)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)),
        "soilType": row.soil_type or "",
        "waterAvailability": row.water_availability or "",
        "irrigationFacility": row.irrigation_facility or "",
        "waterSource": row.water_source or "",
        "notes": row.notes or "",
        "createdAt": row.created_at.isoformat() if row.created_at else "",
        "updatedAt": row.updated_at.isoformat() if row.updated_at else "",
    }


def _extra_dict(prefs: Optional[UserPreferenceModel]) -> Dict[str, Any]:
    if prefs and isinstance(prefs.extra_json, dict):
        return dict(prefs.extra_json)
    return {}


def _alloc_meta_map(prefs: Optional[UserPreferenceModel]) -> Dict[str, Dict[str, Any]]:
    extra = _extra_dict(prefs)
    raw = extra.get("allocationMeta")
    return dict(raw) if isinstance(raw, dict) else {}


def _resolve_profile_land_breakdown(
    profile: Optional[FarmerProfileModel],
    prefs: Optional[UserPreferenceModel],
) -> Tuple[Optional[Decimal], Optional[Decimal], Optional[Decimal]]:
    total_acres = _resolve_profile_total_acres(profile)
    extra = _extra_dict(prefs)
    cult_dec: Optional[Decimal] = None
    non_cult_dec: Optional[Decimal] = None
    if extra.get("cultivableAcres") is not None:
        try:
            cult_dec = parse_acreage_decimal(extra.get("cultivableAcres"), allow_zero=True)
        except HTTPException:
            cult_dec = None
    if extra.get("nonCultivableAcres") is not None:
        try:
            non_cult_dec = parse_acreage_decimal(extra.get("nonCultivableAcres"), allow_zero=True)
        except HTTPException:
            non_cult_dec = None
    if total_acres is not None:
        if cult_dec is None and non_cult_dec is None:
            cult_dec = total_acres
            non_cult_dec = Decimal("0.00")
        elif cult_dec is not None and non_cult_dec is None:
            non_cult_dec = max(Decimal("0.00"), total_acres - cult_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        elif non_cult_dec is not None and cult_dec is None:
            cult_dec = max(Decimal("0.00"), total_acres - non_cult_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    return total_acres, cult_dec, non_cult_dec


def _allocation_to_dict(
    row: FarmCropAllocationModel,
    plot_name_map: Optional[Dict[str, str]] = None,
    alloc_meta_map: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    sowing_iso = row.planting_date.isoformat() if row.planting_date else ""
    irr_val = row.irrigation_info or ""
    p_name = ""
    if row.plot_id:
        if plot_name_map and row.plot_id in plot_name_map:
            p_name = plot_name_map[row.plot_id]
        elif getattr(row, "plot", None) is not None:
            p_name = row.plot.plot_name
    meta = (alloc_meta_map or {}).get(row.id) or {}
    return {
        "id": row.id,
        "farmerId": row.user_id,
        "plotId": row.plot_id or "",
        "plotName": p_name,
        "cropId": row.crop_id or "",
        "cropName": row.crop_name,
        "variety": row.variety or "",
        "allocatedAcres": float(Decimal(str(row.allocated_acres)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)),
        "season": row.season or "",
        "plantingDate": sowing_iso,
        "sowingDate": sowing_iso,
        "expectedHarvestDate": str(meta.get("expectedHarvestDate") or ""),
        "currentGrowthStage": row.current_growth_stage or "",
        "cropStatus": row.crop_status,
        "irrigationInfo": irr_val,
        "irrigationMethod": irr_val,
        "soilNotes": row.soil_notes or "",
        "confirmed": bool(row.confirmed),
        "createdAt": row.created_at.isoformat() if row.created_at else "",
        "updatedAt": row.updated_at.isoformat() if row.updated_at else "",
    }


def _resolve_profile_total_acres(profile: Optional[FarmerProfileModel]) -> Optional[Decimal]:
    if not profile:
        return None
    total_farm_acres = _safe_loaded_attr(profile, "total_farm_acres", None)
    if total_farm_acres is not None:
        return Decimal(str(total_farm_acres)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    farm_area = _safe_loaded_attr(profile, "farm_area", None)
    if farm_area:
        try:
            return parse_acreage_decimal(farm_area, allow_zero=True)
        except HTTPException:
            return None
    return None


def orm_to_farmer_dict(user: UserModel, include_children: bool = True) -> Dict[str, Any]:
    profile = user.profile
    prefs = user.preferences
    farmer_id = (_safe_loaded_attr(profile, "farmer_code", None) if profile else None) or user.id
    prof_lang = _safe_loaded_attr(profile, "language", None)
    lang = (
        (prof_lang if prof_lang else None)
        or (prefs.preferred_language if prefs and prefs.preferred_language else None)
        or "English"
    )
    raw_plots = _safe_loaded_attr(user, "farm_plots", []) or []
    plot_list = sorted(
        [_plot_to_dict(p) for p in raw_plots],
        key=lambda x: x.get("updatedAt") or x.get("createdAt") or "",
        reverse=True,
    )
    plot_name_map = {p["id"]: p["plotName"] for p in plot_list}
    raw_allocs = _safe_loaded_attr(user, "crop_allocations", []) or []
    alloc_meta = _alloc_meta_map(prefs)
    alloc_list = sorted(
        [_allocation_to_dict(a, plot_name_map, alloc_meta) for a in raw_allocs],
        key=lambda x: x.get("updatedAt") or x.get("createdAt") or "",
        reverse=True,
    )
    total_acres, cultiv_acres, non_cultiv_acres = _resolve_profile_land_breakdown(profile, prefs)
    land_summary = compute_land_summary(
        total_acres,
        alloc_list,
        plot_list,
        cultivable_acres=cultiv_acres,
        non_cultivable_acres=non_cultiv_acres,
    )
    extra = _extra_dict(prefs)

    prof_phone = _safe_loaded_attr(profile, "phone", None)
    prof_country = _safe_loaded_attr(profile, "country", None) or extra.get("country")
    prof_state = _safe_loaded_attr(profile, "state", None)
    prof_district = _safe_loaded_attr(profile, "district", None)
    prof_taluka = _safe_loaded_attr(profile, "taluka", None)
    prof_village = _safe_loaded_attr(profile, "village", None)
    prof_farm_area = _safe_loaded_attr(profile, "farm_area", None)
    prof_lat = _safe_loaded_attr(profile, "latitude", None)
    if prof_lat is None:
        prof_lat = extra.get("latitude")
    prof_lon = _safe_loaded_attr(profile, "longitude", None)
    if prof_lon is None:
        prof_lon = extra.get("longitude")
    prof_loc_perm = _safe_loaded_attr(profile, "location_permission_status", None) or extra.get("locationPermissionStatus")
    prof_loc_src = _safe_loaded_attr(profile, "location_source", None) or extra.get("locationSource")
    prof_soil = _safe_loaded_attr(profile, "soil_type", None)
    prof_water = _safe_loaded_attr(profile, "water_availability", None)
    prof_irr = _safe_loaded_attr(profile, "irrigation_facilities", None)
    if prof_irr is None:
        prof_irr = extra.get("irrigationFacilities")
    prof_water_src = _safe_loaded_attr(profile, "water_source", None)
    if prof_water_src is None:
        prof_water_src = extra.get("waterSource")
    prof_crop = _safe_loaded_attr(profile, "current_crop", None)
    prof_crop_id = _safe_loaded_attr(profile, "current_crop_id", None)
    prof_season = _safe_loaded_attr(profile, "season", None)
    prof_wloc = _safe_loaded_attr(profile, "weather_location", None)

    data: Dict[str, Any] = {
        "id": user.id,
        "farmerId": farmer_id,
        "name": _safe_loaded_attr(profile, "name", None) or (user.email.split("@")[0] or "Farmer"),
        "email": user.email,
        "mobile": user.mobile or "",
        "phone": (prof_phone if prof_phone else None) or user.mobile or "",
        "password": user.password_hash,
        "verified": bool(user.verified),
        "verifiedVia": user.verified_via or "email",
        "registeredAt": user.registered_at or "",
        "country": (prof_country if prof_country else None) or "India",
        "state": prof_state if prof_state is not None else "",
        "district": prof_district if prof_district is not None else "",
        "taluka": prof_taluka if prof_taluka is not None else "",
        "village": prof_village if prof_village is not None else "",
        "farmArea": (
            (prof_farm_area if prof_farm_area is not None else "")
            or format_farm_area_label(total_acres)
        ),
        "totalFarmAcres": land_summary["totalAcres"],
        "cultivableAcres": land_summary["cultivableAcres"],
        "nonCultivableAcres": land_summary["nonCultivableAcres"],
        "allocatedAcres": land_summary["allocatedAcres"],
        "occupiedAcres": land_summary["occupiedAcres"],
        "remainingAcres": land_summary["remainingAcres"],
        "plotCount": land_summary["plotCount"],
        "totalPlotAcres": land_summary["totalPlotAcres"],
        "plots": plot_list,
        "allocations": alloc_list,
        "farmingExperience": str(extra.get("farmingExperience") or ""),
        "farmingType": str(extra.get("farmingType") or ""),
        "soilTestInfo": str(extra.get("soilTestInfo") or ""),
        "latitude": float(prof_lat) if prof_lat is not None else None,
        "longitude": float(prof_lon) if prof_lon is not None else None,
        "locationPermissionStatus": prof_loc_perm or "unknown",
        "locationSource": prof_loc_src or "manual",
        "soilType": prof_soil if prof_soil is not None else "",
        "waterAvailability": prof_water if prof_water is not None else "",
        "irrigationFacilities": (prof_irr if prof_irr is not None else ""),
        "waterSource": (prof_water_src if prof_water_src is not None else ""),
        "currentCrop": prof_crop if prof_crop is not None else "",
        "currentCropId": prof_crop_id if prof_crop_id is not None else "",
        "season": prof_season if prof_season is not None else "",
        "language": lang,
        "weatherLocation": (
            (prof_wloc if prof_wloc is not None else None)
            or (prefs.weather_location if prefs and prefs.weather_location is not None else None)
            or ""
        ),
        "totalBudget": _safe_loaded_attr(profile, "total_budget", None),
        "budgetPlan": _safe_loaded_attr(profile, "budget_plan_json", None),
        "budgetRevisions": _safe_loaded_attr(profile, "budget_revisions_json", None),
        "seasonalPlan": _safe_loaded_attr(profile, "seasonal_plan_json", None),
        "selectedCropRequirements": _safe_loaded_attr(profile, "selected_crop_requirements_json", None),
        "cropRecommendationInputs": _safe_loaded_attr(profile, "crop_recommendation_inputs_json", None),
        "activeCropRecommendation": _safe_loaded_attr(profile, "active_crop_recommendation_json", None),
        "harvestData": (prefs.extra_json.get("harvestData") if prefs and isinstance(prefs.extra_json, dict) else None),
        "marketWatchlist": (prefs.extra_json.get("marketWatchlist") if prefs and isinstance(prefs.extra_json, dict) else None),
        "farmKnowledge": (prefs.extra_json.get("farmKnowledge") if prefs and isinstance(prefs.extra_json, dict) else []),
        "cropSales": (prefs.extra_json.get("cropSales") if prefs and isinstance(prefs.extra_json, dict) else []),
        "cropChangeProposals": (prefs.extra_json.get("cropChangeProposals") if prefs and isinstance(prefs.extra_json, dict) else []),
        "unifiedProposals": (prefs.extra_json.get("unifiedProposals") if prefs and isinstance(prefs.extra_json, dict) else []),
        "proposalAuditLog": (prefs.extra_json.get("proposalAuditLog") if prefs and isinstance(prefs.extra_json, dict) else []),
        "preferences": {
            "preferredLanguage": prefs.preferred_language if prefs else lang,
            "weatherLocation": (prefs.weather_location if prefs else None) or "",
            "preferredChatModel": (prefs.preferred_chat_model if prefs else None) or "",
            "theme": prefs.theme if prefs else "light",
            "appMode": (extra.get("appMode") if extra.get("appMode") in ("daily_use", "my_farm") else None),
        },
    }

    if include_children:
        recs = sorted(
            [_crop_rec_to_dict(r) for r in (user.crop_recommendations or [])],
            key=lambda x: x.get("createdAt", ""),
            reverse=True,
        )
        hist = sorted(
            [_farming_record_to_dict(h) for h in (user.farming_records or [])],
            key=lambda x: x.get("loggedAt", ""),
            reverse=True,
        )
        reps = sorted(
            [_farm_report_to_dict(rep) for rep in (user.farm_reports or [])],
            key=lambda x: x.get("generatedAt", ""),
            reverse=True,
        )
        data["cropRecommendations"] = recs
        data["history"] = hist
        data["reports"] = reps
    else:
        data["cropRecommendations"] = []
        data["history"] = []
        data["reports"] = []

    return data


def _load_user_query(include_children: bool = True, schema_caps: Optional[Dict[str, Any]] = None):
    if schema_caps and schema_caps.get("profile_cols"):
        profile_cols = schema_caps["profile_cols"]
        present_attrs = [
            getattr(FarmerProfileModel, attr.key)
            for attr in sa_inspect(FarmerProfileModel).mapper.column_attrs
            if attr.columns[0].name in profile_cols
        ]
        profile_opt = joinedload(UserModel.profile).load_only(*present_attrs) if present_attrs else joinedload(UserModel.profile)
    else:
        profile_opt = joinedload(UserModel.profile)

    plots_opt = (
        joinedload(UserModel.farm_plots)
        if (schema_caps is None or schema_caps.get("has_farm_plots", True))
        else noload(UserModel.farm_plots)
    )
    allocs_opt = (
        joinedload(UserModel.crop_allocations)
        if (schema_caps is None or schema_caps.get("has_crop_allocations", True))
        else noload(UserModel.crop_allocations)
    )

    stmt = select(UserModel).options(
        profile_opt,
        joinedload(UserModel.preferences),
        plots_opt,
        allocs_opt,
    )
    if include_children:
        stmt = stmt.options(
            joinedload(UserModel.farming_records),
            joinedload(UserModel.crop_recommendations),
            joinedload(UserModel.farm_reports),
        )
    return stmt


def find_user_in_session(
    session: Session,
    identifier: str,
    include_children: bool = True,
) -> Optional[UserModel]:
    raw = (identifier or "").strip()
    if not raw:
        return None
    caps = _get_schema_capabilities(session)
    email_key = normalize_email(raw)
    stmt = _load_user_query(include_children=include_children, schema_caps=caps).where(UserModel.email == email_key)
    user = session.execute(stmt).unique().scalar_one_or_none()
    if user:
        return user

    mobile_key = _optional_mobile(raw)
    if mobile_key:
        stmt_mob = _load_user_query(include_children=include_children, schema_caps=caps).where(UserModel.mobile == mobile_key)
        user = session.execute(stmt_mob).unique().scalar_one_or_none()
        if user:
            return user

    return None


def upsert_farmer_in_session(
    session: Session,
    farmer: Dict[str, Any],
    hash_pw_fn: Callable[[str], str],
    preserve_existing_password_if_empty: bool = False,
) -> Tuple[UserModel, bool]:
    """
    Idempotently insert or update a farmer account, profile, preferences,
    and child farming/recommendation/report rows inside an active SQLAlchemy session.
    """
    email = normalize_email(farmer.get("email"))
    if not email:
        raise ValueError("Farmer record is missing a valid email address.")
    mobile = _optional_mobile(farmer.get("mobile") or farmer.get("phone"))
    uid = str(farmer.get("id") or "").strip() or f"farmer_{email}"

    caps = _get_schema_capabilities(session)
    existing = session.execute(
        _load_user_query(include_children=True, schema_caps=caps).where(UserModel.id == uid)
    ).unique().scalar_one_or_none()
    if not existing:
        existing = session.execute(
            _load_user_query(include_children=True, schema_caps=caps).where(UserModel.email == email)
        ).unique().scalar_one_or_none()

    raw_pw = str(farmer.get("password") or "")
    if existing:
        pw_hash = (
            existing.password_hash
            if (preserve_existing_password_if_empty and not raw_pw)
            else _ensure_hashed_password(raw_pw, hash_pw_fn)
        )
        existing.email = email
        if mobile is not None:
            existing.mobile = mobile
        existing.password_hash = pw_hash
        if "verified" in farmer:
            existing.verified = bool(farmer.get("verified", True))
        if farmer.get("verifiedVia"):
            existing.verified_via = str(farmer["verifiedVia"])[:20]
        if farmer.get("registeredAt"):
            existing.registered_at = str(farmer["registeredAt"])[:32]
        user = existing
        created = False
    else:
        pw_hash = _ensure_hashed_password(raw_pw, hash_pw_fn)
        user = UserModel(
            id=uid,
            email=email,
            mobile=mobile,
            password_hash=pw_hash,
            verified=bool(farmer.get("verified", True)),
            verified_via=str(farmer.get("verifiedVia") or "email")[:20],
            registered_at=str(farmer.get("registeredAt") or "")[:32] or None,
        )
        session.add(user)
        created = True

    profile = user.profile
    profile_cols = caps.get("profile_cols") or set()
    full_profile_schema = caps.get("has_full_profile_schema", True)

    if full_profile_schema:
        if not profile:
            profile = FarmerProfileModel(user=user, name=str(farmer.get("name") or "Farmer")[:160])
            session.add(profile)

        profile.farmer_code = str(farmer.get("farmerId") or user.id)[:64]
        profile.name = str(farmer.get("name") or profile.name or "Farmer")[:160]
        profile.phone = str(farmer.get("phone") or mobile or profile.phone or "")[:32] or None
        profile.country = (str(farmer["country"])[:80] if farmer.get("country") else (profile.country or "India"))
        profile.state = (str(farmer["state"])[:80] if farmer.get("state") is not None else profile.state)
        profile.district = (str(farmer["district"])[:80] if farmer.get("district") is not None else profile.district)
        profile.taluka = (str(farmer["taluka"])[:80] if farmer.get("taluka") is not None else profile.taluka)
        profile.village = (str(farmer["village"])[:120] if farmer.get("village") is not None else profile.village)
        profile.farm_area = (str(farmer["farmArea"])[:64] if farmer.get("farmArea") is not None else profile.farm_area)
        if farmer.get("totalFarmAcres") is not None:
            parsed_acres = parse_acreage_decimal(farmer.get("totalFarmAcres"), allow_zero=True)
            profile.total_farm_acres = parsed_acres
            if parsed_acres is not None and not profile.farm_area:
                profile.farm_area = format_farm_area_label(parsed_acres)
        elif profile.total_farm_acres is None and profile.farm_area:
            try:
                profile.total_farm_acres = parse_acreage_decimal(profile.farm_area, allow_zero=True)
            except HTTPException:
                pass
        if any(
            k in farmer
            for k in ("latitude", "longitude", "locationPermissionStatus", "locationSource")
        ):
            lat, lon, perm, loc_src = validate_location_fields(
                farmer,
                current_lat=profile.latitude,
                current_lon=profile.longitude,
                current_perm=profile.location_permission_status or "unknown",
                current_source=profile.location_source or "manual",
            )
            profile.latitude = lat
            profile.longitude = lon
            profile.location_permission_status = perm
            profile.location_source = loc_src
        profile.soil_type = (str(farmer["soilType"])[:80] if farmer.get("soilType") is not None else profile.soil_type)
        profile.water_availability = (
            str(farmer["waterAvailability"])[:120]
            if farmer.get("waterAvailability") is not None
            else profile.water_availability
        )
        profile.irrigation_facilities = (
            str(farmer["irrigationFacilities"])[:160]
            if farmer.get("irrigationFacilities") is not None
            else profile.irrigation_facilities
        )
        profile.water_source = (
            str(farmer["waterSource"])[:160]
            if farmer.get("waterSource") is not None
            else profile.water_source
        )
        profile.current_crop = (str(farmer["currentCrop"])[:80] if farmer.get("currentCrop") is not None else profile.current_crop)
        profile.current_crop_id = (
            str(farmer["currentCropId"])[:64] if farmer.get("currentCropId") is not None else profile.current_crop_id
        )
        profile.season = (str(farmer["season"])[:64] if farmer.get("season") is not None else profile.season)
        profile.language = str(farmer.get("language") or profile.language or "English")[:32]
        profile.weather_location = (
            str(farmer["weatherLocation"])[:120] if farmer.get("weatherLocation") is not None else profile.weather_location
        )
        if farmer.get("totalBudget") is not None:
            try:
                profile.total_budget = float(farmer["totalBudget"])
            except (TypeError, ValueError):
                pass
        if "budgetPlan" in farmer:
            profile.budget_plan_json = farmer.get("budgetPlan")
        if "budgetRevisions" in farmer:
            profile.budget_revisions_json = farmer.get("budgetRevisions")
        if "seasonalPlan" in farmer:
            profile.seasonal_plan_json = farmer.get("seasonalPlan")
        if "selectedCropRequirements" in farmer:
            profile.selected_crop_requirements_json = farmer.get("selectedCropRequirements")
        if "cropRecommendationInputs" in farmer:
            profile.crop_recommendation_inputs_json = farmer.get("cropRecommendationInputs")
        if "activeCropRecommendation" in farmer:
            profile.active_crop_recommendation_json = farmer.get("activeCropRecommendation")
        prof_lang_val = profile.language
        prof_wloc_val = profile.weather_location
        prof_code_val = profile.farmer_code
    else:
        session.flush()
        existing_farm_area = _safe_loaded_attr(profile, "farm_area", None)
        resolved_farm_area = (
            str(farmer["farmArea"])[:64]
            if farmer.get("farmArea") is not None
            else existing_farm_area
        )
        parsed_acres = (
            parse_acreage_decimal(farmer.get("totalFarmAcres"), allow_zero=True)
            if farmer.get("totalFarmAcres") is not None
            else None
        )
        if parsed_acres is not None and not resolved_farm_area:
            resolved_farm_area = format_farm_area_label(parsed_acres)
        prof_lang_val = str(farmer.get("language") or _safe_loaded_attr(profile, "language", None) or "English")[:32]
        prof_wloc_val = (
            str(farmer["weatherLocation"])[:120]
            if farmer.get("weatherLocation") is not None
            else _safe_loaded_attr(profile, "weather_location", None)
        )
        prof_code_val = str(farmer.get("farmerId") or user.id)[:64]
        core_vals: Dict[str, Any] = {
            "user_id": user.id,
            "farmer_code": prof_code_val,
            "name": str(farmer.get("name") or _safe_loaded_attr(profile, "name", None) or "Farmer")[:160],
            "phone": str(farmer.get("phone") or mobile or _safe_loaded_attr(profile, "phone", None) or "")[:32] or None,
            "state": (str(farmer["state"])[:80] if farmer.get("state") is not None else _safe_loaded_attr(profile, "state", None)),
            "district": (str(farmer["district"])[:80] if farmer.get("district") is not None else _safe_loaded_attr(profile, "district", None)),
            "taluka": (str(farmer["taluka"])[:80] if farmer.get("taluka") is not None else _safe_loaded_attr(profile, "taluka", None)),
            "village": (str(farmer["village"])[:120] if farmer.get("village") is not None else _safe_loaded_attr(profile, "village", None)),
            "farm_area": resolved_farm_area,
            "soil_type": (str(farmer["soilType"])[:80] if farmer.get("soilType") is not None else _safe_loaded_attr(profile, "soil_type", None)),
            "water_availability": (
                str(farmer["waterAvailability"])[:120]
                if farmer.get("waterAvailability") is not None
                else _safe_loaded_attr(profile, "water_availability", None)
            ),
            "current_crop": (str(farmer["currentCrop"])[:80] if farmer.get("currentCrop") is not None else _safe_loaded_attr(profile, "current_crop", None)),
            "current_crop_id": (str(farmer["currentCropId"])[:64] if farmer.get("currentCropId") is not None else _safe_loaded_attr(profile, "current_crop_id", None)),
            "season": (str(farmer["season"])[:64] if farmer.get("season") is not None else _safe_loaded_attr(profile, "season", None)),
            "language": prof_lang_val,
            "weather_location": prof_wloc_val,
            "updated_at": datetime.now(timezone.utc),
        }
        if farmer.get("totalBudget") is not None:
            try:
                core_vals["total_budget"] = float(farmer["totalBudget"])
            except (TypeError, ValueError):
                pass
        for json_api, json_col in (
            ("budgetPlan", "budget_plan_json"),
            ("budgetRevisions", "budget_revisions_json"),
            ("seasonalPlan", "seasonal_plan_json"),
            ("selectedCropRequirements", "selected_crop_requirements_json"),
            ("cropRecommendationInputs", "crop_recommendation_inputs_json"),
            ("activeCropRecommendation", "active_crop_recommendation_json"),
        ):
            if json_api in farmer:
                core_vals[json_col] = farmer.get(json_api)
        filtered_vals = {k: v for k, v in core_vals.items() if k in profile_cols}
        if profile is None:
            filtered_vals.setdefault("user_id", user.id)
            tbl = sa_table("farmer_profiles", *(sa_column(k) for k in filtered_vals.keys()))
            session.execute(sa_insert(tbl).values(**filtered_vals))
        else:
            upd_vals = {k: v for k, v in filtered_vals.items() if k != "user_id"}
            if upd_vals:
                tbl = sa_table("farmer_profiles", *(sa_column(k) for k in set(upd_vals.keys()) | {"user_id"}))
                session.execute(
                    sa_update(tbl).where(sa_column("user_id") == user.id).values(**upd_vals)
                )

    prefs = user.preferences
    if not prefs:
        prefs = UserPreferenceModel(
            user=user,
            preferred_language=prof_lang_val,
            weather_location=prof_wloc_val,
            theme="light",
        )
        session.add(prefs)
    else:
        prefs.preferred_language = prof_lang_val or prefs.preferred_language
        if prof_wloc_val is not None:
            prefs.weather_location = prof_wloc_val
    raw_prefs = farmer.get("preferences")
    if isinstance(raw_prefs, dict):
        if raw_prefs.get("preferredChatModel"):
            prefs.preferred_chat_model = str(raw_prefs["preferredChatModel"])[:120]
        if raw_prefs.get("theme") in ("light", "dark", "system"):
            prefs.theme = raw_prefs["theme"]
        if raw_prefs.get("appMode") in ("daily_use", "my_farm"):
            existing_extra = dict(prefs.extra_json) if isinstance(prefs.extra_json, dict) else {}
            existing_extra["appMode"] = raw_prefs["appMode"]
            prefs.extra_json = existing_extra
    if farmer.get("appMode") in ("daily_use", "my_farm"):
        existing_extra = dict(prefs.extra_json) if isinstance(prefs.extra_json, dict) else {}
        existing_extra["appMode"] = farmer["appMode"]
        prefs.extra_json = existing_extra
    if "harvestData" in farmer:
        existing_extra = dict(prefs.extra_json) if isinstance(prefs.extra_json, dict) else {}
        existing_extra["harvestData"] = farmer.get("harvestData")
        prefs.extra_json = existing_extra
    if "marketWatchlist" in farmer:
        existing_extra = dict(prefs.extra_json) if isinstance(prefs.extra_json, dict) else {}
        existing_extra["marketWatchlist"] = farmer.get("marketWatchlist")
        prefs.extra_json = existing_extra
    if "farmKnowledge" in farmer:
        existing_extra = dict(prefs.extra_json) if isinstance(prefs.extra_json, dict) else {}
        existing_extra["farmKnowledge"] = farmer.get("farmKnowledge")
        prefs.extra_json = existing_extra
    if "cropSales" in farmer:
        existing_extra = dict(prefs.extra_json) if isinstance(prefs.extra_json, dict) else {}
        existing_extra["cropSales"] = farmer.get("cropSales")
        prefs.extra_json = existing_extra
    if "unifiedProposals" in farmer:
        existing_extra = dict(prefs.extra_json) if isinstance(prefs.extra_json, dict) else {}
        existing_extra["unifiedProposals"] = farmer.get("unifiedProposals")
        prefs.extra_json = existing_extra
    if "proposalAuditLog" in farmer:
        existing_extra = dict(prefs.extra_json) if isinstance(prefs.extra_json, dict) else {}
        existing_extra["proposalAuditLog"] = farmer.get("proposalAuditLog")
        prefs.extra_json = existing_extra

    if not full_profile_schema:
        existing_extra = _extra_dict(prefs)
        if farmer.get("country"):
            existing_extra["country"] = str(farmer["country"])[:80]
        if farmer.get("irrigationFacilities") is not None:
            existing_extra["irrigationFacilities"] = str(farmer["irrigationFacilities"])[:160]
        if farmer.get("waterSource") is not None:
            existing_extra["waterSource"] = str(farmer["waterSource"])[:160]
        if any(k in farmer for k in ("latitude", "longitude", "locationPermissionStatus", "locationSource")):
            lat, lon, perm, loc_src = validate_location_fields(
                farmer,
                current_lat=existing_extra.get("latitude"),
                current_lon=existing_extra.get("longitude"),
                current_perm=str(existing_extra.get("locationPermissionStatus") or "unknown"),
                current_source=str(existing_extra.get("locationSource") or "manual"),
            )
            existing_extra["latitude"] = float(lat) if lat is not None else None
            existing_extra["longitude"] = float(lon) if lon is not None else None
            existing_extra["locationPermissionStatus"] = perm
            existing_extra["locationSource"] = loc_src
        prefs.extra_json = existing_extra

    extra_profile_keys = ("farmingExperience", "farmingType", "soilTestInfo", "cultivableAcres", "nonCultivableAcres")
    if any(k in farmer for k in extra_profile_keys):
        existing_extra = dict(prefs.extra_json) if isinstance(prefs.extra_json, dict) else {}
        for k in ("farmingExperience", "farmingType", "soilTestInfo"):
            if k in farmer:
                existing_extra[k] = str(farmer.get(k) or "").strip()
        if "cultivableAcres" in farmer:
            c_val = parse_acreage_decimal(farmer.get("cultivableAcres"), allow_zero=True) if farmer.get("cultivableAcres") is not None else None
            existing_extra["cultivableAcres"] = float(c_val) if c_val is not None else None
        if "nonCultivableAcres" in farmer:
            nc_val = parse_acreage_decimal(farmer.get("nonCultivableAcres"), allow_zero=True) if farmer.get("nonCultivableAcres") is not None else None
            existing_extra["nonCultivableAcres"] = float(nc_val) if nc_val is not None else None
        prefs.extra_json = existing_extra

    if caps.get("has_crop_allocations") and isinstance(farmer.get("allocations"), list) and farmer["allocations"]:
        session.flush()
        existing_alloc_ids = {a.id for a in (user.crop_allocations or [])}
        existing_extra = dict(prefs.extra_json) if isinstance(prefs.extra_json, dict) else {}
        alloc_meta = dict(existing_extra.get("allocationMeta") or {}) if isinstance(existing_extra.get("allocationMeta"), dict) else {}
        for item in farmer["allocations"]:
            if not isinstance(item, dict) or not item.get("cropName"):
                continue
            aid = str(item.get("id") or f"alloc_{uuid.uuid4().hex[:12]}")[:64]
            if aid in existing_alloc_ids:
                continue
            existing_alloc_ids.add(aid)
            acres_val = parse_acreage_decimal(item.get("allocatedAcres"), allow_zero=False)
            assert acres_val is not None
            sd = parse_planting_date(item.get("plantingDate") or item.get("sowingDate"))
            hd = parse_expected_harvest_date(item.get("expectedHarvestDate"))
            if sd and hd and hd < sd:
                raise HTTPException(
                    status_code=422,
                    detail=f"Expected harvesting date for '{item['cropName']}' cannot be earlier than its sowing date.",
                )
            session.add(
                FarmCropAllocationModel(
                    id=aid,
                    user=user,
                    plot_id=(str(item.get("plotId") or "").strip()[:64] or None),
                    crop_id=(str(item.get("cropId") or "").strip()[:64] or None),
                    crop_name=str(item["cropName"]).strip()[:100],
                    variety=(str(item.get("variety") or "").strip()[:100] or None),
                    allocated_acres=acres_val,
                    season=(str(item.get("season") or "").strip()[:64] or None),
                    planting_date=sd,
                    current_growth_stage=(str(item.get("currentGrowthStage") or "").strip()[:80] or None),
                    crop_status=str(item.get("cropStatus") or "active").strip().lower(),
                    irrigation_info=(str(item.get("irrigationInfo") or item.get("irrigationMethod") or "").strip()[:160] or None),
                    soil_notes=(str(item.get("soilNotes") or "").strip() or None),
                    confirmed=bool(item.get("confirmed", True)),
                )
            )
            if hd:
                alloc_meta[aid] = {"expectedHarvestDate": hd.isoformat()}
        existing_extra["allocationMeta"] = alloc_meta
        prefs.extra_json = existing_extra

    existing_hist_ids = {h.id for h in (user.farming_records or [])}
    for rec in farmer.get("history") or []:
        if not isinstance(rec, dict) or not rec.get("id"):
            continue
        rid = str(rec["id"])[:64]
        if rid in existing_hist_ids:
            continue
        existing_hist_ids.add(rid)
        session.add(
            FarmingRecordModel(
                id=rid,
                user=user,
                season=str(rec.get("season") or "")[:80],
                crop=str(rec.get("crop") or "")[:80],
                yield_text=str(rec.get("yield") or "")[:80],
                revenue=str(rec.get("revenue") or "")[:64],
                profit=str(rec.get("profit") or "")[:64],
                risk=str(rec.get("risk") or "Medium")[:32],
                score=int(rec.get("score") or 0),
                logged_at=str(rec.get("loggedAt") or "")[:64],
            )
        )

    existing_rec_ids = {r.id for r in (user.crop_recommendations or [])}
    for rec in farmer.get("cropRecommendations") or []:
        if not isinstance(rec, dict) or not rec.get("id"):
            continue
        rid = str(rec["id"])[:64]
        if rid in existing_rec_ids:
            continue
        existing_rec_ids.add(rid)
        session.add(
            CropRecommendationModel(
                id=rid,
                user=user,
                farmer_code=str(rec.get("farmerId") or prof_code_val or user.id)[:64],
                budget=float(rec.get("budget") or 0.0),
                farm_details_json=rec.get("farmDetails") or {},
                farmer_selected_crops_json=rec.get("farmerSelectedCrops") or [],
                ai_alternatives_json=rec.get("aiAlternatives") or [],
                final_plan_json=rec.get("finalPlan") or [],
                financial_summary_json=rec.get("financialSummary") or {},
                created_at=str(rec.get("createdAt") or "")[:64],
            )
        )

    existing_rep_ids = {rep.id for rep in (user.farm_reports or [])}
    for rep in farmer.get("reports") or []:
        if not isinstance(rep, dict) or not rep.get("id"):
            continue
        rid = str(rep["id"])[:64]
        if rid in existing_rep_ids:
            continue
        existing_rep_ids.add(rid)
        session.add(
            FarmReportModel(
                id=rid,
                user=user,
                title=str(rep.get("title") or "Farm Report")[:160],
                report_format=str(rep.get("format") or "CSV")[:32],
                source=str(rep.get("source") or "AgroTech AI")[:64],
                summary_json=rep.get("summary") or {},
                generated_at=str(rep.get("generatedAt") or "")[:64],
            )
        )

    return user, created


def db_find_farmer(identifier: str, include_children: bool = True) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    with session_scope() as session:
        user = find_user_in_session(session, identifier, include_children=include_children)
        if not user:
            return None, None
        return user.email, orm_to_farmer_dict(user, include_children=include_children)


def db_ensure_not_duplicate(email_key: str, mobile_key: str) -> None:
    norm_email = normalize_email(email_key)
    norm_mobile = _optional_mobile(mobile_key)
    with session_scope() as session:
        if session.execute(select(UserModel.id).where(UserModel.email == norm_email)).first():
            raise HTTPException(status_code=409, detail="This email is already registered. Please log in.")
        if norm_mobile and session.execute(select(UserModel.id).where(UserModel.mobile == norm_mobile)).first():
            raise HTTPException(status_code=409, detail="This mobile number is already registered.")


def db_create_farmer(farmer: Dict[str, Any], hash_pw_fn: Callable[[str], str]) -> Dict[str, Any]:
    norm_email = normalize_email(farmer.get("email"))
    norm_mobile = _optional_mobile(farmer.get("mobile") or farmer.get("phone"))
    try:
        with session_scope() as session:
            if session.execute(select(UserModel.id).where(UserModel.email == norm_email)).first():
                raise HTTPException(status_code=409, detail="This email is already registered. Please log in.")
            if norm_mobile and session.execute(select(UserModel.id).where(UserModel.mobile == norm_mobile)).first():
                raise HTTPException(status_code=409, detail="This mobile number is already registered.")
            user, _ = upsert_farmer_in_session(session, farmer, hash_pw_fn)
            session.flush()
            caps = _get_schema_capabilities(session)
            if not caps.get("has_full_profile_schema", True):
                session.expire_all()
                reloaded = find_user_in_session(session, norm_email, include_children=True)
                if reloaded:
                    return orm_to_farmer_dict(reloaded, include_children=True)
            return orm_to_farmer_dict(user, include_children=True)
    except HTTPException:
        raise
    except IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="This email or mobile number is already registered. Please log in.",
        ) from exc


def db_update_farmer_password(identifier: str, new_password_hash: str) -> Optional[str]:
    with session_scope() as session:
        user = find_user_in_session(session, identifier, include_children=False)
        if not user:
            return None
        user.password_hash = new_password_hash
        return user.email


def db_update_farmer_profile(user_email: str, updates: Dict[str, Any]) -> Dict[str, Any]:
    with _sqlite_tx_guard(), session_scope() as session:
        caps = _get_schema_capabilities(session)
        profile_cols = caps.get("profile_cols") or set()
        full_profile_schema = caps.get("has_full_profile_schema", True)

        user = find_user_in_session(session, user_email, include_children=True)
        if not user:
            raise HTTPException(status_code=404, detail="Farmer account no longer exists.")
        profile = user.profile
        prefs = user.preferences
        if not prefs:
            prof_lang = _safe_loaded_attr(profile, "language", None) or "English"
            prefs = UserPreferenceModel(user=user, preferred_language=prof_lang)
            session.add(prefs)

        if not full_profile_schema:
            existing_extra = _extra_dict(prefs)
            legacy_upd: Dict[str, Any] = {}
            legacy_scalar_map = {
                "name": ("name", 160),
                "phone": ("phone", 32),
                "state": ("state", 80),
                "district": ("district", 80),
                "taluka": ("taluka", 80),
                "village": ("village", 120),
                "soilType": ("soil_type", 80),
                "waterAvailability": ("water_availability", 120),
                "currentCrop": ("current_crop", 80),
                "currentCropId": ("current_crop_id", 64),
                "season": ("season", 64),
                "language": ("language", 32),
                "weatherLocation": ("weather_location", 120),
            }
            for api_key, (col_name, max_len) in legacy_scalar_map.items():
                if api_key in updates and col_name in profile_cols:
                    val = updates[api_key]
                    legacy_upd[col_name] = None if val is None else str(val)[:max_len]
            if "country" in updates:
                existing_extra["country"] = str(updates["country"] or "India")[:80]
            if "irrigationFacilities" in updates:
                existing_extra["irrigationFacilities"] = str(updates["irrigationFacilities"] or "")[:160]
            if "waterSource" in updates:
                existing_extra["waterSource"] = str(updates["waterSource"] or "")[:160]
            if any(k in updates for k in ("totalFarmAcres", "farmArea", "cultivableAcres", "nonCultivableAcres")):
                cur_total, cur_cult, cur_non_cult = _resolve_profile_land_breakdown(profile, prefs)
                next_total: Optional[Decimal] = cur_total
                if "totalFarmAcres" in updates or "farmArea" in updates:
                    if updates.get("totalFarmAcres") is not None:
                        next_total = parse_acreage_decimal(updates["totalFarmAcres"], allow_zero=True)
                    elif updates.get("farmArea") is not None:
                        next_total = parse_acreage_decimal(updates["farmArea"], allow_zero=True)
                    elif ("farmArea" in updates and updates["farmArea"] is None) or (
                        "totalFarmAcres" in updates and updates["totalFarmAcres"] is None
                    ):
                        next_total = None
                resolved_total, next_cult, next_non_cult = resolve_land_breakdown(
                    total_acres=next_total,
                    cultivable_raw=updates.get("cultivableAcres"),
                    non_cultivable_raw=updates.get("nonCultivableAcres"),
                    cultivable_supplied="cultivableAcres" in updates,
                    non_cultivable_supplied="nonCultivableAcres" in updates,
                    current_cultivable=cur_cult,
                    current_non_cultivable=cur_non_cult,
                )
                if resolved_total is not None:
                    explicit_label = str(updates.get("farmArea") or "").strip()
                    if "farm_area" in profile_cols:
                        legacy_upd["farm_area"] = (
                            explicit_label[:64]
                            if ("farmArea" in updates and explicit_label)
                            else format_farm_area_label(resolved_total)
                        )
                    existing_extra["cultivableAcres"] = float(next_cult) if next_cult is not None else float(resolved_total)
                    existing_extra["nonCultivableAcres"] = float(next_non_cult) if next_non_cult is not None else 0.0
                elif "farmArea" in updates and updates["farmArea"] is None:
                    if "farm_area" in profile_cols:
                        legacy_upd["farm_area"] = None
                    existing_extra["cultivableAcres"] = None
                    existing_extra["nonCultivableAcres"] = None
            if any(k in updates for k in ("latitude", "longitude", "locationPermissionStatus", "locationSource")):
                lat, lon, perm, loc_src = validate_location_fields(
                    updates,
                    current_lat=existing_extra.get("latitude"),
                    current_lon=existing_extra.get("longitude"),
                    current_perm=str(existing_extra.get("locationPermissionStatus") or "unknown"),
                    current_source=str(existing_extra.get("locationSource") or "manual"),
                )
                existing_extra["latitude"] = float(lat) if lat is not None else None
                existing_extra["longitude"] = float(lon) if lon is not None else None
                existing_extra["locationPermissionStatus"] = perm
                existing_extra["locationSource"] = loc_src
            for k in ("harvestData", "marketWatchlist", "farmKnowledge", "cropSales", "unifiedProposals", "proposalAuditLog"):
                if k in updates:
                    existing_extra[k] = updates[k]
            if "farmingExperience" in updates:
                existing_extra["farmingExperience"] = str(updates["farmingExperience"] or "").strip()[:80]
            if "farmingType" in updates:
                existing_extra["farmingType"] = str(updates["farmingType"] or "").strip()[:80]
            if "soilTestInfo" in updates:
                existing_extra["soilTestInfo"] = str(updates["soilTestInfo"] or "").strip()[:500]
            if updates.get("appMode") in ("daily_use", "my_farm"):
                existing_extra["appMode"] = updates["appMode"]
            prefs.extra_json = existing_extra
            if "language" in updates and updates["language"]:
                prefs.preferred_language = str(updates["language"])[:32]
            if "weatherLocation" in updates:
                prefs.weather_location = str(updates["weatherLocation"])[:120] if updates["weatherLocation"] is not None else None
            if "updated_at" in profile_cols:
                legacy_upd["updated_at"] = datetime.now(timezone.utc)
            legacy_json_map = {
                "budgetPlan": "budget_plan_json",
                "budgetRevisions": "budget_revisions_json",
                "seasonalPlan": "seasonal_plan_json",
                "selectedCropRequirements": "selected_crop_requirements_json",
                "cropRecommendationInputs": "crop_recommendation_inputs_json",
                "activeCropRecommendation": "active_crop_recommendation_json",
            }
            for api_key, col_name in legacy_json_map.items():
                if api_key in updates and col_name in profile_cols:
                    legacy_upd[col_name] = updates[api_key]
            if "totalBudget" in updates and "total_budget" in profile_cols:
                try:
                    legacy_upd["total_budget"] = None if updates["totalBudget"] is None else float(updates["totalBudget"])
                except (TypeError, ValueError):
                    pass
            if profile is None:
                legacy_upd["user_id"] = user.id
                legacy_upd.setdefault("name", "Farmer")
                tbl = sa_table(
                    "farmer_profiles",
                    *(sa_column(k, SA_JSON) if k.endswith("_json") else sa_column(k) for k in legacy_upd.keys()),
                )
                session.execute(sa_insert(tbl).values(**legacy_upd))
            elif legacy_upd:
                tbl = sa_table(
                    "farmer_profiles",
                    *(sa_column(k, SA_JSON) if k.endswith("_json") else sa_column(k) for k in set(legacy_upd.keys()) | {"user_id"}),
                )
                session.execute(sa_update(tbl).where(sa_column("user_id") == user.id).values(**legacy_upd))
            session.flush()
            session.expire_all()
            reloaded = find_user_in_session(session, user_email, include_children=True)
            return orm_to_farmer_dict(reloaded or user, include_children=True)

        if not profile:
            profile = FarmerProfileModel(user=user, name="Farmer")
            session.add(profile)
            session.flush()
        else:
            session.execute(
                select(FarmerProfileModel).where(FarmerProfileModel.id == profile.id).with_for_update()
            ).scalar_one_or_none()

        scalar_map = {
            "name": ("name", 160),
            "phone": ("phone", 32),
            "country": ("country", 80),
            "state": ("state", 80),
            "district": ("district", 80),
            "taluka": ("taluka", 80),
            "village": ("village", 120),
            "soilType": ("soil_type", 80),
            "waterAvailability": ("water_availability", 120),
            "irrigationFacilities": ("irrigation_facilities", 160),
            "waterSource": ("water_source", 160),
            "currentCrop": ("current_crop", 80),
            "currentCropId": ("current_crop_id", 64),
            "season": ("season", 64),
            "language": ("language", 32),
            "weatherLocation": ("weather_location", 120),
        }
        for api_key, (attr, max_len) in scalar_map.items():
            if api_key in updates:
                val = updates[api_key]
                setattr(profile, attr, None if val is None else str(val)[:max_len])

        if any(k in updates for k in ("totalFarmAcres", "farmArea", "cultivableAcres", "nonCultivableAcres")):
            cur_total, cur_cult, cur_non_cult = _resolve_profile_land_breakdown(profile, prefs)
            next_total: Optional[Decimal] = cur_total
            if "totalFarmAcres" in updates or "farmArea" in updates:
                if updates.get("totalFarmAcres") is not None:
                    next_total = parse_acreage_decimal(updates["totalFarmAcres"], allow_zero=True)
                elif updates.get("farmArea") is not None:
                    next_total = parse_acreage_decimal(updates["farmArea"], allow_zero=True)
                elif ("farmArea" in updates and updates["farmArea"] is None) or (
                    "totalFarmAcres" in updates and updates["totalFarmAcres"] is None
                ):
                    next_total = None

            resolved_total, next_cult, next_non_cult = resolve_land_breakdown(
                total_acres=next_total,
                cultivable_raw=updates.get("cultivableAcres"),
                non_cultivable_raw=updates.get("nonCultivableAcres"),
                cultivable_supplied="cultivableAcres" in updates,
                non_cultivable_supplied="nonCultivableAcres" in updates,
                current_cultivable=cur_cult,
                current_non_cultivable=cur_non_cult,
            )

            alloc_rows = session.execute(
                select(FarmCropAllocationModel).where(FarmCropAllocationModel.user_id == user.id).with_for_update()
            ).scalars().all()
            plot_rows = session.execute(
                select(FarmPlotModel).where(FarmPlotModel.user_id == user.id).with_for_update()
            ).scalars().all()
            active_allocated = sum(
                (Decimal(str(a.allocated_acres)) for a in alloc_rows if a.crop_status in ACTIVE_ALLOCATION_STATUSES),
                Decimal("0.00"),
            ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            total_plots_acres = sum(
                (Decimal(str(p.acres)) for p in plot_rows),
                Decimal("0.00"),
            ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)

            if resolved_total is not None and resolved_total < active_allocated:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Total farm acreage ({resolved_total} acres) cannot be less than your active/planned crop "
                        f"allocations ({active_allocated} acres). Adjust crop allocations first."
                    ),
                )
            eff_cult = next_cult if next_cult is not None else resolved_total
            if eff_cult is not None and eff_cult < active_allocated:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Cultivable land ({eff_cult} acres) cannot be less than your active/planned crop "
                        f"allocations ({active_allocated} acres). Adjust crop allocations first."
                    ),
                )
            if resolved_total is not None and resolved_total < total_plots_acres:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Total farm acreage ({resolved_total} acres) cannot be less than your defined farm "
                        f"plots ({total_plots_acres} acres). Adjust plot acreages first."
                    ),
                )
            if resolved_total is not None:
                profile.total_farm_acres = resolved_total
                explicit_label = str(updates.get("farmArea") or "").strip()
                profile.farm_area = (
                    explicit_label[:64]
                    if ("farmArea" in updates and explicit_label)
                    else format_farm_area_label(resolved_total)
                )
                existing_extra = _extra_dict(prefs)
                existing_extra["cultivableAcres"] = float(next_cult) if next_cult is not None else float(resolved_total)
                existing_extra["nonCultivableAcres"] = float(next_non_cult) if next_non_cult is not None else 0.0
                prefs.extra_json = existing_extra
            elif "farmArea" in updates and updates["farmArea"] is None:
                if active_allocated > Decimal("0.00") or total_plots_acres > Decimal("0.00"):
                    raise HTTPException(
                        status_code=422,
                        detail=(
                            f"Cannot clear farm acreage while {active_allocated} crop acres or "
                            f"{total_plots_acres} plot acres are configured."
                        ),
                    )
                profile.total_farm_acres = None
                profile.farm_area = None
                existing_extra = _extra_dict(prefs)
                existing_extra["cultivableAcres"] = None
                existing_extra["nonCultivableAcres"] = None
                prefs.extra_json = existing_extra

        if any(k in updates for k in ("latitude", "longitude", "locationPermissionStatus", "locationSource")):
            lat, lon, perm, loc_src = validate_location_fields(
                updates,
                current_lat=profile.latitude,
                current_lon=profile.longitude,
                current_perm=profile.location_permission_status or "unknown",
                current_source=profile.location_source or "manual",
            )
            profile.latitude = lat
            profile.longitude = lon
            profile.location_permission_status = perm
            profile.location_source = loc_src

        if "totalBudget" in updates:
            try:
                profile.total_budget = None if updates["totalBudget"] is None else float(updates["totalBudget"])
            except (TypeError, ValueError):
                pass
        if "budgetPlan" in updates:
            profile.budget_plan_json = updates["budgetPlan"]
        if "budgetRevisions" in updates:
            profile.budget_revisions_json = updates["budgetRevisions"]
        if "seasonalPlan" in updates:
            profile.seasonal_plan_json = updates["seasonalPlan"]
        if "selectedCropRequirements" in updates:
            profile.selected_crop_requirements_json = updates["selectedCropRequirements"]
        if "cropRecommendationInputs" in updates:
            profile.crop_recommendation_inputs_json = updates["cropRecommendationInputs"]
        if "activeCropRecommendation" in updates:
            profile.active_crop_recommendation_json = updates["activeCropRecommendation"]
        if "harvestData" in updates:
            existing_extra = dict(prefs.extra_json) if isinstance(prefs.extra_json, dict) else {}
            existing_extra["harvestData"] = updates["harvestData"]
            prefs.extra_json = existing_extra
        if "marketWatchlist" in updates:
            existing_extra = dict(prefs.extra_json) if isinstance(prefs.extra_json, dict) else {}
            existing_extra["marketWatchlist"] = updates["marketWatchlist"]
            prefs.extra_json = existing_extra
        if "farmKnowledge" in updates:
            existing_extra = dict(prefs.extra_json) if isinstance(prefs.extra_json, dict) else {}
            existing_extra["farmKnowledge"] = updates["farmKnowledge"]
            prefs.extra_json = existing_extra
        if "cropSales" in updates:
            existing_extra = dict(prefs.extra_json) if isinstance(prefs.extra_json, dict) else {}
            existing_extra["cropSales"] = updates["cropSales"]
            prefs.extra_json = existing_extra
        if "unifiedProposals" in updates:
            existing_extra = dict(prefs.extra_json) if isinstance(prefs.extra_json, dict) else {}
            existing_extra["unifiedProposals"] = updates["unifiedProposals"]
            prefs.extra_json = existing_extra
        if "proposalAuditLog" in updates:
            existing_extra = dict(prefs.extra_json) if isinstance(prefs.extra_json, dict) else {}
            existing_extra["proposalAuditLog"] = updates["proposalAuditLog"]
            prefs.extra_json = existing_extra
        if any(k in updates for k in ("farmingExperience", "farmingType", "soilTestInfo", "appMode")):
            existing_extra = _extra_dict(prefs)
            if "farmingExperience" in updates:
                existing_extra["farmingExperience"] = str(updates["farmingExperience"] or "").strip()[:80]
            if "farmingType" in updates:
                existing_extra["farmingType"] = str(updates["farmingType"] or "").strip()[:80]
            if "soilTestInfo" in updates:
                existing_extra["soilTestInfo"] = str(updates["soilTestInfo"] or "").strip()[:500]
            if updates.get("appMode") in ("daily_use", "my_farm"):
                existing_extra["appMode"] = updates["appMode"]
            prefs.extra_json = existing_extra

        if "language" in updates and updates["language"]:
            prefs.preferred_language = str(updates["language"])[:32]
        if "weatherLocation" in updates:
            prefs.weather_location = str(updates["weatherLocation"])[:120] if updates["weatherLocation"] is not None else None

        session.flush()
        return orm_to_farmer_dict(user, include_children=True)


def db_add_farming_record(user_email: str, record: Dict[str, Any]) -> Dict[str, Any]:
    with session_scope() as session:
        user = find_user_in_session(session, user_email, include_children=False)
        if not user:
            raise HTTPException(status_code=404, detail="Farmer account no longer exists.")
        row = FarmingRecordModel(
            id=str(record["id"])[:64],
            user_id=user.id,
            season=str(record.get("season") or "")[:80],
            crop=str(record.get("crop") or "")[:80],
            yield_text=str(record.get("yield") or "")[:80],
            revenue=str(record.get("revenue") or "")[:64],
            profit=str(record.get("profit") or "")[:64],
            risk=str(record.get("risk") or "Medium")[:32],
            score=int(record.get("score") or 0),
            logged_at=str(record.get("loggedAt") or "")[:64],
        )
        session.add(row)
        session.flush()
        return _farming_record_to_dict(row)


def db_add_crop_recommendation(user_email: str, record: Dict[str, Any]) -> Dict[str, Any]:
    with session_scope() as session:
        user = find_user_in_session(session, user_email, include_children=False)
        if not user:
            raise HTTPException(status_code=404, detail="Farmer account no longer exists.")
        farm_details = record.get("farmDetails") if record.get("farmDetails") is not None else (record.get("farm_details") or {})
        selected = record.get("farmerSelectedCrops") if record.get("farmerSelectedCrops") is not None else (record.get("farmer_selected_crops") or [])
        alts = record.get("aiAlternatives") if record.get("aiAlternatives") is not None else (record.get("ai_alternatives") or [])
        final_plan = record.get("finalPlan") if record.get("finalPlan") is not None else (record.get("final_plan") or [])
        fin_summary = dict(record.get("financialSummary") if record.get("financialSummary") is not None else (record.get("financial_summary") or {}))
        fin_summary.setdefault("confirmed", bool(record.get("confirmed", True)))
        row = CropRecommendationModel(
            id=str(record["id"])[:64],
            user_id=user.id,
            farmer_code=str(record.get("farmerId") or user.id)[:64],
            budget=float(record.get("budget") or 0.0),
            farm_details_json=farm_details,
            farmer_selected_crops_json=selected,
            ai_alternatives_json=alts,
            final_plan_json=final_plan,
            financial_summary_json=fin_summary,
            created_at=str(record.get("createdAt") or "")[:64],
        )
        session.add(row)
        session.flush()
        return _crop_rec_to_dict(row)


def db_save_confirmed_crop_plan(
    user_email: str,
    record: Dict[str, Any],
    *,
    apply_to_allocations: bool = False,
    overwrite_existing_allocations: bool = False,
) -> Dict[str, Any]:
    """Validate land/plot limits, persist a confirmed crop plan, and optionally create planned allocations."""
    final_plan = list(record.get("finalPlan") or record.get("final_plan") or [])
    if not final_plan:
        raise HTTPException(status_code=422, detail="Final crop plan must contain at least one selected crop.")

    with _sqlite_tx_guard(), session_scope() as session:
        user, profile, plot_rows, alloc_rows, total_acres = _locked_user_and_land(session, user_email)
        _, cult_acres, _ = _resolve_profile_land_breakdown(profile, user.preferences)
        land_limit = cult_acres if cult_acres is not None else total_acres
        plots_by_id = {p.id: p for p in plot_rows}

        if overwrite_existing_allocations and apply_to_allocations:
            retained_allocs = [a for a in alloc_rows if a.crop_status != "planned"]
        else:
            retained_allocs = list(alloc_rows)

        occupied_other = sum(
            (Decimal(str(a.allocated_acres)) for a in retained_allocs if a.crop_status in ACTIVE_ALLOCATION_STATUSES),
            Decimal("0.00"),
        ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)

        plot_used: Dict[str, Decimal] = {}
        for a in retained_allocs:
            if a.plot_id and a.crop_status in ACTIVE_ALLOCATION_STATUSES:
                plot_used[a.plot_id] = (plot_used.get(a.plot_id, Decimal("0.00")) + Decimal(str(a.allocated_acres))).quantize(_TWO_DP, rounding=ROUND_HALF_UP)

        plan_total_dec = Decimal("0.00")
        validated_entries: List[Tuple[Dict[str, Any], Decimal, Optional[str]]] = []
        for idx, entry in enumerate(final_plan, start=1):
            crop_name = str(entry.get("crop_name") or entry.get("cropName") or "").strip()
            if not crop_name:
                raise HTTPException(status_code=422, detail=f"Plan item #{idx} is missing a crop name.")
            raw_acres = entry.get("acres") if entry.get("acres") is not None else entry.get("allocatedAcres")
            if raw_acres is None:
                raise HTTPException(status_code=422, detail=f"Plan item '{crop_name}' requires a valid acreage greater than 0.")
            acres_dec = parse_acreage_decimal(raw_acres, allow_zero=False)
            assert acres_dec is not None
            plot_id = str(entry.get("plot_id") or entry.get("plotId") or "").strip() or None
            if plot_id:
                target_plot = plots_by_id.get(plot_id)
                if not target_plot:
                    raise HTTPException(status_code=404, detail=f"Plot '{plot_id}' for '{crop_name}' was not found.")
                plot_cap = Decimal(str(target_plot.acres)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
                next_plot_used = (plot_used.get(plot_id, Decimal("0.00")) + acres_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
                if next_plot_used > plot_cap:
                    avail = (plot_cap - plot_used.get(plot_id, Decimal("0.00"))).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
                    raise HTTPException(
                        status_code=422,
                        detail=f"Plan allocation for '{crop_name}' ({acres_dec} acres) exceeds remaining capacity on plot '{target_plot.plot_name}' ({avail} acres available).",
                    )
                plot_used[plot_id] = next_plot_used
                entry["plot_id"] = plot_id
                entry["plot_name"] = target_plot.plot_name
            plan_total_dec = (plan_total_dec + acres_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            validated_entries.append((entry, acres_dec, plot_id))

        if land_limit is not None:
            if land_limit <= Decimal("0.00") or (occupied_other + plan_total_dec > land_limit):
                rem = max(Decimal("0.00"), land_limit - occupied_other).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
                raise HTTPException(
                    status_code=422,
                    detail=f"Total planned acreage ({plan_total_dec} acres) exceeds remaining cultivable land ({rem} acres).",
                )
        elif apply_to_allocations:
            raise HTTPException(status_code=422, detail="Please set your total farm acreage first before applying allocations.")

        farm_details = record.get("farmDetails") if record.get("farmDetails") is not None else (record.get("farm_details") or {})
        selected = record.get("farmerSelectedCrops") if record.get("farmerSelectedCrops") is not None else (record.get("farmer_selected_crops") or [])
        alts = record.get("aiAlternatives") if record.get("aiAlternatives") is not None else (record.get("ai_alternatives") or [])
        fin_summary = dict(record.get("financialSummary") if record.get("financialSummary") is not None else (record.get("financial_summary") or {}))
        fin_summary["confirmed"] = True
        fin_summary["allocated_acres"] = float(plan_total_dec)

        rec_row = CropRecommendationModel(
            id=str(record["id"])[:64],
            user_id=user.id,
            farmer_code=str(record.get("farmerId") or user.id)[:64],
            budget=float(record.get("budget") or 0.0),
            farm_details_json=farm_details,
            farmer_selected_crops_json=selected,
            ai_alternatives_json=alts,
            final_plan_json=final_plan,
            financial_summary_json=fin_summary,
            created_at=str(record.get("createdAt") or "")[:64],
        )
        session.add(rec_row)

        if apply_to_allocations:
            if overwrite_existing_allocations:
                for row in list(alloc_rows):
                    if row.crop_status == "planned":
                        session.delete(row)
            season_default = str(farm_details.get("season") or profile.season or "").strip()[:64] or None
            for entry, acres_dec, plot_id in validated_entries:
                crop_name = str(entry.get("crop_name") or entry.get("cropName") or "").strip()[:100]
                crop_id = str(entry.get("crop_id") or entry.get("cropId") or "").strip()[:64] or None
                new_alloc = FarmCropAllocationModel(
                    id=f"alloc_{uuid.uuid4().hex[:12]}",
                    user_id=user.id,
                    plot_id=plot_id,
                    crop_id=crop_id,
                    crop_name=crop_name,
                    variety=str(entry.get("variety") or "").strip()[:100] or None,
                    allocated_acres=acres_dec,
                    season=str(entry.get("season") or season_default or "").strip()[:64] or None,
                    planting_date=None,
                    current_growth_stage="Land Preparation",
                    crop_status="planned",
                    irrigation_info=str(entry.get("irrigation_method") or entry.get("irrigation") or "").strip()[:160] or None,
                    soil_notes=str(entry.get("suitability_explanation") or entry.get("considerations") or "").strip()[:1000] or None,
                    confirmed=True,
                )
                session.add(new_alloc)

        session.flush()
        saved_dict = _crop_rec_to_dict(rec_row)
        if apply_to_allocations:
            session.expire(user, ["crop_allocations", "farm_plots"])
            plot_dicts = [_plot_to_dict(p) for p in user.farm_plots]
            plot_map = {p["id"]: p["plotName"] for p in plot_dicts}
            alloc_dicts = [_allocation_to_dict(a, plot_map) for a in user.crop_allocations]
            saved_dict["summary"] = compute_land_summary(total_acres, alloc_dicts, plot_dicts)
        return saved_dict


def db_add_farm_report(user_email: str, report: Dict[str, Any]) -> Dict[str, Any]:
    with session_scope() as session:
        user = find_user_in_session(session, user_email, include_children=False)
        if not user:
            raise HTTPException(status_code=404, detail="Farmer account no longer exists.")
        row = FarmReportModel(
            id=str(report["id"])[:64],
            user_id=user.id,
            title=str(report.get("title") or "Farm Report")[:160],
            report_format=str(report.get("format") or "CSV")[:32],
            source=str(report.get("source") or "AgroTech AI")[:64],
            summary_json=report.get("summary") or {},
            generated_at=str(report.get("generatedAt") or "")[:64],
        )
        session.add(row)
        session.flush()
        return _farm_report_to_dict(row)


def _locked_user_and_allocations(
    session: Session,
    user_email: str,
) -> Tuple[UserModel, FarmerProfileModel, List[FarmCropAllocationModel], Optional[Decimal]]:
    user, profile, _, alloc_rows, total_acres = _locked_user_and_land(session, user_email)
    return user, profile, alloc_rows, total_acres


def _locked_user_and_land(
    session: Session,
    user_email: str,
) -> Tuple[UserModel, FarmerProfileModel, List[FarmPlotModel], List[FarmCropAllocationModel], Optional[Decimal]]:
    user = find_user_in_session(session, user_email, include_children=True)
    if not user:
        raise HTTPException(status_code=404, detail="Farmer account no longer exists.")
    profile = user.profile
    if not profile:
        profile = FarmerProfileModel(user=user, name="Farmer")
        session.add(profile)
        session.flush()
    else:
        session.execute(
            select(FarmerProfileModel).where(FarmerProfileModel.id == profile.id).with_for_update()
        ).scalar_one_or_none()
    plot_rows = list(
        session.execute(
            select(FarmPlotModel).where(FarmPlotModel.user_id == user.id).with_for_update()
        ).scalars().all()
    )
    alloc_rows = list(
        session.execute(
            select(FarmCropAllocationModel).where(FarmCropAllocationModel.user_id == user.id).with_for_update()
        ).scalars().all()
    )
    total_acres = _resolve_profile_total_acres(profile)
    return user, profile, plot_rows, alloc_rows, total_acres


def db_get_dashboard_summary(user_email: str) -> Dict[str, Any]:
    with session_scope() as session:
        user = find_user_in_session(session, user_email, include_children=True)
        if not user:
            raise HTTPException(status_code=404, detail="Farmer account no longer exists.")
        return build_farm_dashboard_summary(orm_to_farmer_dict(user, include_children=True))


def db_list_plots(user_email: str) -> Dict[str, Any]:
    with session_scope() as session:
        user = find_user_in_session(session, user_email, include_children=False)
        if not user:
            raise HTTPException(status_code=404, detail="Farmer account no longer exists.")
        total_acres, cult_acres, non_cult_acres = _resolve_profile_land_breakdown(user.profile, user.preferences)
        alloc_meta = _alloc_meta_map(user.preferences)
        plot_dicts = sorted(
            [_plot_to_dict(p) for p in (getattr(user, "farm_plots", None) or [])],
            key=lambda x: x.get("updatedAt") or x.get("createdAt") or "",
            reverse=True,
        )
        plot_name_map = {p["id"]: p["plotName"] for p in plot_dicts}
        alloc_dicts = sorted(
            [_allocation_to_dict(a, plot_name_map, alloc_meta) for a in (user.crop_allocations or [])],
            key=lambda x: x.get("updatedAt") or x.get("createdAt") or "",
            reverse=True,
        )
        summary = compute_land_summary(
            total_acres,
            alloc_dicts,
            plot_dicts,
            cultivable_acres=cult_acres,
            non_cultivable_acres=non_cult_acres,
        )
        return {"plots": plot_dicts, "summary": summary}


def db_create_plot(user_email: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    plot_name = str(payload.get("plotName") or "").strip()[:100]
    if not plot_name:
        raise HTTPException(status_code=422, detail="Plot name is required.")
    plot_acres = parse_acreage_decimal(payload.get("acres"), allow_zero=False)
    assert plot_acres is not None

    with _sqlite_tx_guard(), session_scope() as session:
        user, profile, plot_rows, alloc_rows, total_acres = _locked_user_and_land(session, user_email)
        _, cult_acres, non_cult_acres = _resolve_profile_land_breakdown(profile, user.preferences)
        alloc_meta = _alloc_meta_map(user.preferences)
        if total_acres is None or total_acres <= Decimal("0.00"):
            raise HTTPException(
                status_code=422,
                detail="Please set your total farm acreage in your farmer profile before adding plots.",
            )
        existing_plot_sum = sum(
            (Decimal(str(p.acres)) for p in plot_rows),
            Decimal("0.00"),
        ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        if existing_plot_sum + plot_acres > total_acres:
            unassigned = (total_acres - existing_plot_sum).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Plot area ({plot_acres} acres) exceeds unassigned farm land "
                    f"({unassigned} acres remaining out of {total_acres} total acres)."
                ),
            )

        row = FarmPlotModel(
            id=f"plot_{uuid.uuid4().hex[:12]}",
            user_id=user.id,
            plot_name=plot_name,
            acres=plot_acres,
            soil_type=(str(payload.get("soilType") or "").strip()[:80] or None),
            water_availability=(str(payload.get("waterAvailability") or "").strip()[:120] or None),
            irrigation_facility=(str(payload.get("irrigationFacility") or "").strip()[:120] or None),
            water_source=(str(payload.get("waterSource") or "").strip()[:120] or None),
            notes=(str(payload.get("notes") or "").strip() or None),
        )
        session.add(row)
        session.flush()
        session.refresh(row)

        all_plots = sorted(
            [*plot_rows, row],
            key=lambda p: (p.updated_at or p.created_at).isoformat() if (p.updated_at or p.created_at) else "",
            reverse=True,
        )
        plot_dicts = [_plot_to_dict(p) for p in all_plots]
        plot_name_map = {p["id"]: p["plotName"] for p in plot_dicts}
        alloc_dicts = [_allocation_to_dict(a, plot_name_map, alloc_meta) for a in alloc_rows]
        summary = compute_land_summary(
            total_acres,
            alloc_dicts,
            plot_dicts,
            cultivable_acres=cult_acres,
            non_cultivable_acres=non_cult_acres,
        )
        return {"plot": _plot_to_dict(row), "plots": plot_dicts, "summary": summary}


def db_update_plot(user_email: str, plot_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    with _sqlite_tx_guard(), session_scope() as session:
        user, profile, plot_rows, alloc_rows, total_acres = _locked_user_and_land(session, user_email)
        _, cult_acres, non_cult_acres = _resolve_profile_land_breakdown(profile, user.preferences)
        alloc_meta = _alloc_meta_map(user.preferences)
        target = next((p for p in plot_rows if p.id == plot_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Farm plot was not found for this farmer.")

        next_name = (
            str(payload["plotName"]).strip()[:100]
            if payload.get("plotName") is not None
            else target.plot_name
        )
        if not next_name:
            raise HTTPException(status_code=422, detail="Plot name is required.")

        next_acres = (
            parse_acreage_decimal(payload["acres"], allow_zero=False)
            if payload.get("acres") is not None
            else Decimal(str(target.acres)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        )
        assert next_acres is not None

        if total_acres is None or total_acres <= Decimal("0.00"):
            raise HTTPException(status_code=422, detail="Please set your total farm acreage first.")

        other_plots_sum = sum(
            (Decimal(str(p.acres)) for p in plot_rows if p.id != plot_id),
            Decimal("0.00"),
        ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        if other_plots_sum + next_acres > total_acres:
            available_for_plot = (total_acres - other_plots_sum).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Updated plot area ({next_acres} acres) exceeds available farm land "
                    f"({available_for_plot} acres remaining out of {total_acres} total acres)."
                ),
            )

        linked_active_acres = sum(
            (
                Decimal(str(a.allocated_acres))
                for a in alloc_rows
                if a.plot_id == plot_id and a.crop_status in ACTIVE_ALLOCATION_STATUSES
            ),
            Decimal("0.00"),
        ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        if next_acres < linked_active_acres:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Plot area ({next_acres} acres) cannot be smaller than active/planned crops "
                    f"assigned to this plot ({linked_active_acres} acres)."
                ),
            )

        target.plot_name = next_name
        target.acres = next_acres
        if "soilType" in payload:
            target.soil_type = str(payload.get("soilType") or "").strip()[:80] or None
        if "waterAvailability" in payload:
            target.water_availability = str(payload.get("waterAvailability") or "").strip()[:120] or None
        if "irrigationFacility" in payload:
            target.irrigation_facility = str(payload.get("irrigationFacility") or "").strip()[:120] or None
        if "waterSource" in payload:
            target.water_source = str(payload.get("waterSource") or "").strip()[:120] or None
        if "notes" in payload:
            target.notes = str(payload.get("notes") or "").strip() or None

        session.flush()
        session.refresh(target)
        plot_dicts = [
            _plot_to_dict(p)
            for p in sorted(
                plot_rows,
                key=lambda p: (p.updated_at or p.created_at).isoformat() if (p.updated_at or p.created_at) else "",
                reverse=True,
            )
        ]
        plot_name_map = {p["id"]: p["plotName"] for p in plot_dicts}
        alloc_dicts = [_allocation_to_dict(a, plot_name_map, alloc_meta) for a in alloc_rows]
        summary = compute_land_summary(
            total_acres,
            alloc_dicts,
            plot_dicts,
            cultivable_acres=cult_acres,
            non_cultivable_acres=non_cult_acres,
        )
        return {"plot": _plot_to_dict(target), "plots": plot_dicts, "summary": summary}


def db_delete_plot(user_email: str, plot_id: str, confirm: bool = False) -> Dict[str, Any]:
    with _sqlite_tx_guard(), session_scope() as session:
        user, profile, plot_rows, alloc_rows, total_acres = _locked_user_and_land(session, user_email)
        _, cult_acres, non_cult_acres = _resolve_profile_land_breakdown(profile, user.preferences)
        alloc_meta = _alloc_meta_map(user.preferences)
        target = next((p for p in plot_rows if p.id == plot_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Farm plot was not found for this farmer.")

        linked_allocs = [a for a in alloc_rows if a.plot_id == plot_id]
        if linked_allocs and not confirm:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "CONFIRMATION_REQUIRED",
                    "message": (
                        f"Plot '{target.plot_name}' has {len(linked_allocs)} linked crop allocation(s). "
                        "Confirming will remove the plot while preserving your crop allocations."
                    ),
                    "affected_crops": [a.crop_name for a in linked_allocs],
                },
            )

        for alloc in linked_allocs:
            alloc.plot_id = None

        session.delete(target)
        session.flush()
        remaining_plots = [
            _plot_to_dict(p)
            for p in sorted(
                [p for p in plot_rows if p.id != plot_id],
                key=lambda p: (p.updated_at or p.created_at).isoformat() if (p.updated_at or p.created_at) else "",
                reverse=True,
            )
        ]
        plot_name_map = {p["id"]: p["plotName"] for p in remaining_plots}
        alloc_dicts = [_allocation_to_dict(a, plot_name_map, alloc_meta) for a in alloc_rows]
        summary = compute_land_summary(
            total_acres,
            alloc_dicts,
            remaining_plots,
            cultivable_acres=cult_acres,
            non_cultivable_acres=non_cult_acres,
        )
        return {"deletedId": plot_id, "plots": remaining_plots, "summary": summary}


def db_list_allocations(user_email: str) -> Dict[str, Any]:
    with session_scope() as session:
        user = find_user_in_session(session, user_email, include_children=False)
        if not user:
            raise HTTPException(status_code=404, detail="Farmer account no longer exists.")
        total_acres, cult_acres, non_cult_acres = _resolve_profile_land_breakdown(user.profile, user.preferences)
        alloc_meta = _alloc_meta_map(user.preferences)
        plot_dicts = sorted(
            [_plot_to_dict(p) for p in (getattr(user, "farm_plots", None) or [])],
            key=lambda x: x.get("updatedAt") or x.get("createdAt") or "",
            reverse=True,
        )
        plot_name_map = {p["id"]: p["plotName"] for p in plot_dicts}
        allocs = sorted(
            [_allocation_to_dict(a, plot_name_map, alloc_meta) for a in (user.crop_allocations or [])],
            key=lambda x: x.get("updatedAt") or x.get("createdAt") or "",
            reverse=True,
        )
        return compute_land_summary(
            total_acres,
            allocs,
            plot_dicts,
            cultivable_acres=cult_acres,
            non_cultivable_acres=non_cult_acres,
        )


def db_create_allocation(user_email: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    crop_name = str(payload.get("cropName") or "").strip()[:100]
    if not crop_name:
        raise HTTPException(status_code=422, detail="Crop name is required.")
    crop_status = str(payload.get("cropStatus") or "planned").strip().lower()
    if crop_status not in VALID_ALLOCATION_STATUSES:
        raise HTTPException(status_code=422, detail=f"cropStatus must be one of {sorted(VALID_ALLOCATION_STATUSES)}.")
    new_acres = parse_acreage_decimal(payload.get("allocatedAcres"), allow_zero=False)
    assert new_acres is not None
    raw_sowing_date = payload.get("plantingDate") if payload.get("plantingDate") not in (None, "") else payload.get("sowingDate")
    planting_date_val = parse_planting_date(raw_sowing_date)
    expected_harvest_val = parse_expected_harvest_date(payload.get("expectedHarvestDate"))
    if planting_date_val and expected_harvest_val and expected_harvest_val < planting_date_val:
        raise HTTPException(
            status_code=422,
            detail="Expected harvesting date cannot be earlier than the sowing date.",
        )
    raw_irrigation = (
        payload.get("irrigationInfo")
        if payload.get("irrigationInfo") not in (None, "")
        else payload.get("irrigationMethod")
    )
    plot_id_clean = str(payload.get("plotId") or "").strip()[:64] or None

    with _sqlite_tx_guard(), session_scope() as session:
        user, profile, plot_rows, rows, total_acres = _locked_user_and_land(session, user_email)
        prefs = user.preferences
        if not prefs:
            prefs = UserPreferenceModel(user=user, preferred_language=profile.language or "English")
            session.add(prefs)
        _, cult_acres, non_cult_acres = _resolve_profile_land_breakdown(profile, prefs)
        cult_cap = cult_acres if cult_acres is not None else total_acres
        selected_plot: Optional[FarmPlotModel] = None
        if plot_id_clean:
            selected_plot = next((p for p in plot_rows if p.id == plot_id_clean), None)
            if not selected_plot:
                raise HTTPException(status_code=404, detail="Selected farm plot was not found for this farmer.")

        if crop_status in ACTIVE_ALLOCATION_STATUSES:
            if cult_cap is None or cult_cap <= Decimal("0.00"):
                raise HTTPException(
                    status_code=422,
                    detail="Please set your cultivable farm acreage in your farmer profile before allocating crops.",
                )
            active_sum = sum(
                (Decimal(str(r.allocated_acres)) for r in rows if r.crop_status in ACTIVE_ALLOCATION_STATUSES),
                Decimal("0.00"),
            ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            remaining = (cult_cap - active_sum).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            if active_sum + new_acres > cult_cap:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Allocation of {new_acres} acres exceeds remaining land ({remaining} cultivable acres available out of "
                        f"{cult_cap} cultivable acres)."
                    ),
                )
            if selected_plot is not None:
                plot_cap = Decimal(str(selected_plot.acres)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
                plot_used = sum(
                    (
                        Decimal(str(r.allocated_acres))
                        for r in rows
                        if r.plot_id == selected_plot.id and r.crop_status in ACTIVE_ALLOCATION_STATUSES
                    ),
                    Decimal("0.00"),
                ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
                if plot_used + new_acres > plot_cap:
                    raise HTTPException(
                        status_code=422,
                        detail=(
                            f"Allocation of {new_acres} acres exceeds remaining capacity on plot "
                            f"'{selected_plot.plot_name}' ({(plot_cap - plot_used):.2f} acres available)."
                        ),
                    )

        row = FarmCropAllocationModel(
            id=f"alloc_{uuid.uuid4().hex[:12]}",
            user_id=user.id,
            plot_id=plot_id_clean,
            crop_id=(str(payload.get("cropId") or "").strip()[:64] or None),
            crop_name=crop_name,
            variety=(str(payload.get("variety") or "").strip()[:100] or None),
            allocated_acres=new_acres,
            season=(str(payload.get("season") or "").strip()[:64] or None),
            planting_date=planting_date_val,
            current_growth_stage=(str(payload.get("currentGrowthStage") or "").strip()[:80] or None),
            crop_status=crop_status,
            irrigation_info=(str(raw_irrigation or "").strip()[:160] or None),
            soil_notes=(str(payload.get("soilNotes") or "").strip() or None),
            confirmed=bool(payload.get("confirmed", True)),
        )
        session.add(row)
        existing_extra = _extra_dict(prefs)
        alloc_meta = _alloc_meta_map(prefs)
        if expected_harvest_val:
            alloc_meta[row.id] = {"expectedHarvestDate": expected_harvest_val.isoformat()}
            existing_extra["allocationMeta"] = alloc_meta
            prefs.extra_json = existing_extra
        session.flush()
        session.refresh(row)

        plot_dicts = [_plot_to_dict(p) for p in plot_rows]
        plot_name_map = {p["id"]: p["plotName"] for p in plot_dicts}
        all_rows = sorted(
            [*rows, row],
            key=lambda r: (r.updated_at or r.created_at).isoformat() if (r.updated_at or r.created_at) else "",
            reverse=True,
        )
        summary = compute_land_summary(
            total_acres,
            [_allocation_to_dict(r, plot_name_map, alloc_meta) for r in all_rows],
            plot_dicts,
            cultivable_acres=cult_acres,
            non_cultivable_acres=non_cult_acres,
        )
        return {"allocation": _allocation_to_dict(row, plot_name_map, alloc_meta), "summary": summary}


def db_update_allocation(user_email: str, allocation_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    with _sqlite_tx_guard(), session_scope() as session:
        user, profile, plot_rows, rows, total_acres = _locked_user_and_land(session, user_email)
        prefs = user.preferences
        if not prefs:
            prefs = UserPreferenceModel(user=user, preferred_language=profile.language or "English")
            session.add(prefs)
        _, cult_acres, non_cult_acres = _resolve_profile_land_breakdown(profile, prefs)
        cult_cap = cult_acres if cult_acres is not None else total_acres
        target = next((r for r in rows if r.id == allocation_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Crop allocation was not found for this farmer.")

        next_status = str(
            payload.get("cropStatus") if payload.get("cropStatus") is not None else target.crop_status
        ).strip().lower()
        if next_status not in VALID_ALLOCATION_STATUSES:
            raise HTTPException(status_code=422, detail=f"cropStatus must be one of {sorted(VALID_ALLOCATION_STATUSES)}.")

        next_acres = (
            parse_acreage_decimal(payload["allocatedAcres"], allow_zero=False)
            if payload.get("allocatedAcres") is not None
            else Decimal(str(target.allocated_acres)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        )
        assert next_acres is not None

        next_crop_name = (
            str(payload["cropName"]).strip()[:100]
            if payload.get("cropName") is not None
            else target.crop_name
        )
        if not next_crop_name:
            raise HTTPException(status_code=422, detail="Crop name is required.")

        next_plot_id = (
            (str(payload.get("plotId") or "").strip()[:64] or None)
            if "plotId" in payload
            else target.plot_id
        )
        selected_plot: Optional[FarmPlotModel] = None
        if next_plot_id:
            selected_plot = next((p for p in plot_rows if p.id == next_plot_id), None)
            if not selected_plot:
                raise HTTPException(status_code=404, detail="Selected farm plot was not found for this farmer.")

        affects_other_plans = (
            next_crop_name != target.crop_name
            or next_acres != Decimal(str(target.allocated_acres)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            or next_status != target.crop_status
            or (payload.get("season") is not None and str(payload.get("season") or "").strip() != (target.season or ""))
        )
        affected_plans = detect_dependent_plans(user)
        if affects_other_plans and affected_plans and not bool(payload.get("confirm", False)):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "CONFIRMATION_REQUIRED",
                    "message": (
                        "Updating this crop allocation may affect your existing farm plans "
                        f"({', '.join(affected_plans)}). Please confirm to apply the change."
                    ),
                    "affected_plans": affected_plans,
                },
            )

        if next_status in ACTIVE_ALLOCATION_STATUSES:
            if cult_cap is None or cult_cap <= Decimal("0.00"):
                raise HTTPException(
                    status_code=422,
                    detail="Please set your cultivable farm acreage in your farmer profile before allocating crops.",
                )
            other_active_sum = sum(
                (
                    Decimal(str(r.allocated_acres))
                    for r in rows
                    if r.id != allocation_id and r.crop_status in ACTIVE_ALLOCATION_STATUSES
                ),
                Decimal("0.00"),
            ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            remaining_for_this = (cult_cap - other_active_sum).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            if other_active_sum + next_acres > cult_cap:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Updated allocation of {next_acres} acres exceeds remaining land "
                        f"({remaining_for_this} cultivable acres available for this crop out of {cult_cap} cultivable acres)."
                    ),
                )
            if selected_plot is not None:
                plot_cap = Decimal(str(selected_plot.acres)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
                other_plot_used = sum(
                    (
                        Decimal(str(r.allocated_acres))
                        for r in rows
                        if r.id != allocation_id and r.plot_id == selected_plot.id and r.crop_status in ACTIVE_ALLOCATION_STATUSES
                    ),
                    Decimal("0.00"),
                ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
                if other_plot_used + next_acres > plot_cap:
                    raise HTTPException(
                        status_code=422,
                        detail=(
                            f"Updated allocation ({next_acres} acres) exceeds remaining capacity on plot "
                            f"'{selected_plot.plot_name}' ({(plot_cap - other_plot_used):.2f} acres available)."
                        ),
                    )

        next_planting_date = target.planting_date
        if "plantingDate" in payload or "sowingDate" in payload:
            raw_sd = payload.get("plantingDate") if "plantingDate" in payload else payload.get("sowingDate")
            next_planting_date = parse_planting_date(raw_sd)

        alloc_meta = _alloc_meta_map(prefs)
        cur_hd_str = str((alloc_meta.get(allocation_id) or {}).get("expectedHarvestDate") or "")
        next_hd = parse_expected_harvest_date(payload["expectedHarvestDate"]) if "expectedHarvestDate" in payload else parse_expected_harvest_date(cur_hd_str)
        if next_planting_date and next_hd and next_hd < next_planting_date:
            raise HTTPException(
                status_code=422,
                detail="Expected harvesting date cannot be earlier than the sowing date.",
            )

        if "plotId" in payload:
            target.plot_id = next_plot_id
        if "cropId" in payload:
            target.crop_id = str(payload.get("cropId") or "").strip()[:64] or None
        target.crop_name = next_crop_name
        if "variety" in payload:
            target.variety = str(payload.get("variety") or "").strip()[:100] or None
        target.allocated_acres = next_acres
        target.crop_status = next_status
        if "season" in payload:
            target.season = str(payload.get("season") or "").strip()[:64] or None
        target.planting_date = next_planting_date
        if "currentGrowthStage" in payload:
            target.current_growth_stage = str(payload.get("currentGrowthStage") or "").strip()[:80] or None
        if "irrigationInfo" in payload or "irrigationMethod" in payload:
            raw_irr = payload.get("irrigationInfo") if "irrigationInfo" in payload else payload.get("irrigationMethod")
            target.irrigation_info = str(raw_irr or "").strip()[:160] or None
        if "soilNotes" in payload:
            target.soil_notes = str(payload.get("soilNotes") or "").strip() or None
        if "confirmed" in payload and payload["confirmed"] is not None:
            target.confirmed = bool(payload["confirmed"])

        if "expectedHarvestDate" in payload:
            existing_extra = _extra_dict(prefs)
            if next_hd:
                alloc_meta[allocation_id] = {"expectedHarvestDate": next_hd.isoformat()}
            else:
                alloc_meta.pop(allocation_id, None)
            existing_extra["allocationMeta"] = alloc_meta
            prefs.extra_json = existing_extra

        session.flush()
        session.refresh(target)
        plot_dicts = [_plot_to_dict(p) for p in plot_rows]
        plot_name_map = {p["id"]: p["plotName"] for p in plot_dicts}
        ordered = sorted(
            rows,
            key=lambda r: (r.updated_at or r.created_at).isoformat() if (r.updated_at or r.created_at) else "",
            reverse=True,
        )
        summary = compute_land_summary(
            total_acres,
            [_allocation_to_dict(r, plot_name_map, alloc_meta) for r in ordered],
            plot_dicts,
            cultivable_acres=cult_acres,
            non_cultivable_acres=non_cult_acres,
        )
        return {"allocation": _allocation_to_dict(target, plot_name_map, alloc_meta), "summary": summary}


def db_delete_allocation(user_email: str, allocation_id: str, confirm: bool = False) -> Dict[str, Any]:
    with _sqlite_tx_guard(), session_scope() as session:
        user, profile, plot_rows, rows, total_acres = _locked_user_and_land(session, user_email)
        prefs = user.preferences
        _, cult_acres, non_cult_acres = _resolve_profile_land_breakdown(profile, prefs)
        target = next((r for r in rows if r.id == allocation_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Crop allocation was not found for this farmer.")

        affected_plans = detect_dependent_plans(user)
        if affected_plans and not confirm:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "CONFIRMATION_REQUIRED",
                    "message": (
                        "Deleting this crop allocation may affect your existing farm plans "
                        f"({', '.join(affected_plans)}). Please confirm to delete it."
                    ),
                    "affected_plans": affected_plans,
                },
            )

        alloc_meta = _alloc_meta_map(prefs)
        if prefs and allocation_id in alloc_meta:
            existing_extra = _extra_dict(prefs)
            alloc_meta.pop(allocation_id, None)
            existing_extra["allocationMeta"] = alloc_meta
            prefs.extra_json = existing_extra

        session.delete(target)
        session.flush()
        plot_dicts = [_plot_to_dict(p) for p in plot_rows]
        plot_name_map = {p["id"]: p["plotName"] for p in plot_dicts}
        remaining_rows = sorted(
            [r for r in rows if r.id != allocation_id],
            key=lambda r: (r.updated_at or r.created_at).isoformat() if (r.updated_at or r.created_at) else "",
            reverse=True,
        )
        summary = compute_land_summary(
            total_acres,
            [_allocation_to_dict(r, plot_name_map, alloc_meta) for r in remaining_rows],
            plot_dicts,
            cultivable_acres=cult_acres,
            non_cultivable_acres=non_cult_acres,
        )
        return {"deletedId": allocation_id, "summary": summary}


def _ensure_user_prefs(session: Session, user: UserModel, profile: Optional[FarmerProfileModel]) -> Tuple[UserPreferenceModel, Dict[str, Any]]:
    prefs = user.preferences
    if not prefs:
        prof_lang = _safe_loaded_attr(profile, "language", None) or "English"
        prefs = UserPreferenceModel(user=user, preferred_language=str(prof_lang)[:32], extra_json={})
        session.add(prefs)
        session.flush()
    return prefs, _extra_dict(prefs)


def _persist_failed_crop_change_proposal(user_email: str, proposal_id: str, failure_reason: str, preview: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Best-effort status='failed' update on proposal metadata without touching official farm records."""
    now_iso = datetime.now(timezone.utc).isoformat()
    with _sqlite_tx_guard(), session_scope() as session:
        user = find_user_in_session(session, user_email, include_children=True)
        if not user:
            return None
        prefs, extra = _ensure_user_prefs(session, user, user.profile)
        proposals = copy.deepcopy(extra.get("cropChangeProposals") if isinstance(extra.get("cropChangeProposals"), list) else [])
        target = next((p for p in proposals if isinstance(p, dict) and p.get("id") == proposal_id), None)
        if not target:
            return None
        target["status"] = "failed"
        target["failure_reason"] = failure_reason[:500]
        target["updated_at"] = now_iso
        if preview is not None:
            target["preview"] = preview
        extra["cropChangeProposals"] = proposals
        try:
            from services.proposal_governance_service import append_audit_event, build_audit_event, safe_farmer_actor
            evt = build_audit_event(
                proposal_id=proposal_id,
                proposal_type="crop_change",
                action="application_failed",
                status_before=str(target.get("status") or "preview_ready"),
                status_after="failed",
                actor=safe_farmer_actor(user_email),
                version=int(target.get("version") or 1),
                summary=failure_reason,
            )
            extra["proposalAuditLog"] = append_audit_event({"proposalAuditLog": extra.get("proposalAuditLog")}, evt)
        except Exception:
            pass
        prefs.extra_json = extra
        session.flush()
        return copy.deepcopy(target)


def db_list_crop_change_proposals(user_email: str) -> List[Dict[str, Any]]:
    with session_scope() as session:
        user = find_user_in_session(session, user_email, include_children=False)
        if not user:
            raise HTTPException(status_code=404, detail="Farmer account no longer exists.")
        extra = _extra_dict(user.preferences)
        proposals = extra.get("cropChangeProposals")
        if not isinstance(proposals, list):
            return []
        return sorted(
            [copy.deepcopy(p) for p in proposals if isinstance(p, dict)],
            key=lambda p: str(p.get("updated_at") or p.get("created_at") or ""),
            reverse=True,
        )


def db_upsert_crop_change_proposal(user_email: str, proposal: Dict[str, Any]) -> Dict[str, Any]:
    with _sqlite_tx_guard(), session_scope() as session:
        user = find_user_in_session(session, user_email, include_children=True)
        if not user:
            raise HTTPException(status_code=404, detail="Farmer account no longer exists.")
        prefs, extra = _ensure_user_prefs(session, user, user.profile)
        proposals = copy.deepcopy(extra.get("cropChangeProposals") if isinstance(extra.get("cropChangeProposals"), list) else [])
        pid = str(proposal.get("id") or "").strip()
        replaced = False
        for idx, existing in enumerate(proposals):
            if isinstance(existing, dict) and existing.get("id") == pid:
                if existing.get("status") == "approved":
                    raise HTTPException(status_code=409, detail="Approved crop change proposals cannot be edited.")
                proposals[idx] = copy.deepcopy(proposal)
                replaced = True
                break
        if not replaced:
            proposals.insert(0, copy.deepcopy(proposal))
        extra["cropChangeProposals"] = proposals[:50]
        try:
            from services.proposal_governance_service import append_audit_event, build_audit_event, safe_farmer_actor
            evt = build_audit_event(
                proposal_id=pid,
                proposal_type="crop_change",
                action="proposal_edited" if replaced else "proposal_created",
                status_before=None if not replaced else "preview_ready",
                status_after=str(proposal.get("status") or "preview_ready"),
                actor=safe_farmer_actor(user_email),
                version=1,
                summary=f"Session 4 crop change preview {proposal.get('existing_crop', '')} -> {proposal.get('new_crop', '')}",
            )
            extra["proposalAuditLog"] = append_audit_event({"proposalAuditLog": extra.get("proposalAuditLog")}, evt)
        except Exception:
            pass
        prefs.extra_json = extra
        session.flush()
        return copy.deepcopy(proposal)


def db_reject_crop_change_proposal(user_email: str, proposal_id: str, reason: Optional[str] = None) -> Dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    with _sqlite_tx_guard(), session_scope() as session:
        user = find_user_in_session(session, user_email, include_children=True)
        if not user:
            raise HTTPException(status_code=404, detail="Farmer account no longer exists.")
        prefs, extra = _ensure_user_prefs(session, user, user.profile)
        proposals = copy.deepcopy(extra.get("cropChangeProposals") if isinstance(extra.get("cropChangeProposals"), list) else [])
        target = next((p for p in proposals if isinstance(p, dict) and p.get("id") == proposal_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Crop change proposal was not found for this farmer.")
        if target.get("status") == "approved":
            raise HTTPException(status_code=409, detail="An already approved crop change proposal cannot be rejected.")
        target["status"] = "rejected"
        target["rejected_at"] = now_iso
        target["updated_at"] = now_iso
        if reason is not None and str(reason).strip():
            target["rejection_reason"] = str(reason).strip()[:400]
        extra["cropChangeProposals"] = proposals
        try:
            from services.proposal_governance_service import append_audit_event, build_audit_event, safe_farmer_actor
            evt = build_audit_event(
                proposal_id=proposal_id,
                proposal_type="crop_change",
                action="proposal_rejected",
                status_before="preview_ready",
                status_after="rejected",
                actor=safe_farmer_actor(user_email),
                version=1,
                summary=str(reason or "Rejected Session 4 crop change proposal."),
            )
            extra["proposalAuditLog"] = append_audit_event({"proposalAuditLog": extra.get("proposalAuditLog")}, evt)
        except Exception:
            pass
        prefs.extra_json = extra
        session.flush()
        return copy.deepcopy(target)


def db_approve_crop_change_proposal(user_email: str, proposal_id: str) -> Dict[str, Any]:
    """
    Revalidate remaining land/plot capacity against live records and atomically apply
    an approved crop change across official allocation and downstream plans.
    """
    from services.crop_change_service import (
        apply_approved_crop_change_to_downstream_state,
        build_crop_change_impact_preview,
    )

    now_iso = datetime.now(timezone.utc).isoformat()
    validation_failure_info: Optional[Tuple[str, Optional[Dict[str, Any]]]] = None
    try:
        with _sqlite_tx_guard(), session_scope() as session:
            caps = _get_schema_capabilities(session)
            if not caps.get("has_crop_allocations"):
                raise HTTPException(
                    status_code=422,
                    detail="Crop allocation schema is unavailable in this legacy database; official crop records were not changed.",
                )

            user, profile, plot_rows, rows, total_acres = _locked_user_and_land(session, user_email)
            prefs, extra = _ensure_user_prefs(session, user, profile)
            proposals = copy.deepcopy(extra.get("cropChangeProposals") if isinstance(extra.get("cropChangeProposals"), list) else [])
            proposal = next((p for p in proposals if isinstance(p, dict) and p.get("id") == proposal_id), None)
            if not proposal:
                raise HTTPException(status_code=404, detail="Crop change proposal was not found for this farmer.")
            if proposal.get("status") == "approved":
                raise HTTPException(status_code=409, detail="Duplicate approval blocked: this crop change has already been approved.")
            if proposal.get("status") == "rejected":
                raise HTTPException(status_code=409, detail="This crop change proposal was rejected and cannot be approved.")

            allocation_id = str(proposal.get("allocation_id") or "").strip()
            target = next((r for r in rows if r.id == allocation_id), None)
            if not target:
                validation_failure_info = ("Target crop allocation no longer exists for this farmer.", None)
                raise HTTPException(status_code=404, detail="Target crop allocation no longer exists for this farmer.")

            live_farmer = orm_to_farmer_dict(user, include_children=True)
            live_preview = build_crop_change_impact_preview(
                live_farmer,
                allocation_id=allocation_id,
                new_crop_name=str(proposal.get("new_crop") or ""),
                proposed_acres=proposal.get("proposed_acres"),
                proposed_sowing_date=proposal.get("proposed_sowing_date"),
                proposed_expected_harvest_date=proposal.get("proposed_expected_harvest_date"),
                plot_id=proposal.get("plot_id"),
                season=proposal.get("season"),
                reason=proposal.get("reason"),
            )
            if not live_preview.get("can_approve"):
                errs = live_preview.get("land_impact", {}).get("validation_errors") or ["Land validation failed at approval time."]
                msg = "; ".join(str(e) for e in errs)
                validation_failure_info = (msg, live_preview)
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "CROP_CHANGE_VALIDATION_FAILED",
                        "message": msg,
                        "validation_errors": errs,
                    },
                )

            _, cult_acres, non_cult_acres = _resolve_profile_land_breakdown(profile, prefs)
            plot_dicts = [_plot_to_dict(p) for p in plot_rows]
            plot_name_map = {p["id"]: p["plotName"] for p in plot_dicts}
            alloc_meta = _alloc_meta_map(prefs)
            before_alloc_dict = _allocation_to_dict(target, plot_name_map, alloc_meta)

            next_crop_name = str(live_preview.get("new_crop") or target.crop_name).strip()[:100]
            next_crop_id = str(live_preview.get("new_crop_id") or "").strip()[:64] or None
            next_acres = parse_acreage_decimal(live_preview.get("proposed_acres"), allow_zero=False)
            assert next_acres is not None
            next_plot_id = str(live_preview.get("plot_id") or "").strip()[:64] or None
            next_season = str(live_preview.get("season") or target.season or "").strip()[:64] or None
            next_sowing_dt = parse_planting_date(live_preview.get("proposed_sowing_date") or None)
            next_hd_dt = parse_expected_harvest_date(live_preview.get("proposed_expected_harvest_date") or None)

            target.crop_id = next_crop_id
            target.crop_name = next_crop_name
            target.allocated_acres = next_acres
            target.plot_id = next_plot_id
            target.season = next_season
            target.planting_date = next_sowing_dt
            target.confirmed = True

            if next_hd_dt:
                existing_meta = alloc_meta.get(allocation_id) if isinstance(alloc_meta.get(allocation_id), dict) else {}
                existing_meta["expectedHarvestDate"] = next_hd_dt.isoformat()
                existing_meta["lastApprovedChangeId"] = proposal_id
                alloc_meta[allocation_id] = existing_meta
            elif allocation_id in alloc_meta:
                alloc_meta.pop(allocation_id, None)
            extra["allocationMeta"] = alloc_meta

            session.flush()
            session.refresh(target)
            updated_alloc_dict = _allocation_to_dict(target, plot_name_map, alloc_meta)

            downstream = apply_approved_crop_change_to_downstream_state(
                live_farmer,
                allocation_id=allocation_id,
                proposal=proposal,
                updated_allocation=updated_alloc_dict,
                now_iso=now_iso,
            )
            if downstream["seasonalPlan"] is not None and profile is not None:
                profile.seasonal_plan_json = downstream["seasonalPlan"]
            if downstream["budgetPlan"] is not None and profile is not None:
                profile.budget_plan_json = downstream["budgetPlan"]
            if downstream["harvestData"] is not None:
                extra["harvestData"] = downstream["harvestData"]

            proposal["status"] = "approved"
            proposal["approved_at"] = now_iso
            proposal["updated_at"] = now_iso
            proposal["failure_reason"] = None
            proposal["preview"] = live_preview
            proposal["before_snapshot"] = before_alloc_dict
            proposal["after_snapshot"] = updated_alloc_dict
            extra["cropChangeProposals"] = proposals
            try:
                from services.proposal_governance_service import append_audit_event, build_audit_event, safe_farmer_actor
                evt = build_audit_event(
                    proposal_id=proposal_id,
                    proposal_type="crop_change",
                    action="proposal_applied",
                    status_before="preview_ready",
                    status_after="approved",
                    actor=safe_farmer_actor(user_email),
                    version=2,
                    summary=f"Session 4 crop change approved & applied: {before_alloc_dict.get('cropName', '')} -> {next_crop_name}",
                )
                extra["proposalAuditLog"] = append_audit_event({"proposalAuditLog": extra.get("proposalAuditLog")}, evt)
            except Exception:
                pass
            prefs.extra_json = extra

            session.flush()
            ordered = sorted(
                rows,
                key=lambda r: (r.updated_at or r.created_at).isoformat() if (r.updated_at or r.created_at) else "",
                reverse=True,
            )
            summary = compute_land_summary(
                total_acres,
                [_allocation_to_dict(r, plot_name_map, alloc_meta) for r in ordered],
                plot_dicts,
                cultivable_acres=cult_acres,
                non_cultivable_acres=non_cult_acres,
            )
            return {
                "proposal": copy.deepcopy(proposal),
                "allocation": updated_alloc_dict,
                "summary": summary,
                "downstream_updates": {
                    "flagged_tasks_count": downstream["flagged_tasks_count"],
                    "seasonal_plan_flagged": downstream["seasonalPlan"] is not None,
                    "budget_plan_noted": downstream["budgetPlan"] is not None,
                    "harvest_plan_noted": downstream["harvestData"] is not None,
                },
            }
    except HTTPException as exc:
        if validation_failure_info is not None:
            msg, prev = validation_failure_info
            failed_prop = None
            try:
                failed_prop = _persist_failed_crop_change_proposal(user_email, proposal_id, msg, prev)
            except Exception:
                failed_prop = None
            if isinstance(exc.detail, dict) and failed_prop is not None:
                detail = dict(exc.detail)
                detail["proposal"] = failed_prop
                raise HTTPException(status_code=exc.status_code, detail=detail) from exc
        raise
    except Exception as exc:
        try:
            _persist_failed_crop_change_proposal(user_email, proposal_id, f"Approval rolled back safely: {exc}")
        except Exception:
            pass
        raise HTTPException(
            status_code=500,
            detail="Crop change approval failed before commit; official allocations and farm plans were preserved unchanged.",
        ) from exc


def db_find_farmer_by_unified_proposal_id(proposal_id: str) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    """Locate the owning user_email and hydrated farmer record for a unified proposal ID."""
    clean_id = str(proposal_id or "").strip()
    if not clean_id:
        return None, None
    with session_scope() as session:
        prefs_rows = session.query(UserPreferenceModel).all()
        for pref in prefs_rows:
            extra = _extra_dict(pref)
            items = extra.get("unifiedProposals")
            if isinstance(items, list) and any(isinstance(p, dict) and p.get("id") == clean_id for p in items):
                user = session.query(UserModel).filter(UserModel.id == pref.user_id).first()
                if user:
                    return user.email, orm_to_farmer_dict(user, include_children=True)
    return None, None


def db_list_all_unified_proposals(
    status: Optional[str] = None,
    proposal_type: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Admin-scoped listing across all farmer accounts (without leaking PII credentials)."""
    results: List[Dict[str, Any]] = []
    with session_scope() as session:
        prefs_rows = session.query(UserPreferenceModel).all()
        for pref in prefs_rows:
            extra = _extra_dict(pref)
            items = extra.get("unifiedProposals")
            if not isinstance(items, list):
                continue
            for p in items:
                if not isinstance(p, dict):
                    continue
                if status and str(p.get("status") or "").lower() != status.strip().lower():
                    continue
                if proposal_type and str(p.get("proposal_type") or "").lower() != proposal_type.strip().lower():
                    continue
                results.append(copy.deepcopy(p))
    results.sort(key=lambda x: str(x.get("updated_at") or x.get("created_at") or ""), reverse=True)
    return results


def db_atomic_mutate_farmer_proposal(
    user_email: str,
    mutate_fn: Callable[[Dict[str, Any]], Tuple[Dict[str, Any], Any]],
) -> Any:
    """
    Execute a unified proposal transition or atomic application inside a locked SQLAlchemy transaction.
    `mutate_fn(farmer_dict)` returns `(updates_dict, result_payload)`.
    Supports updating unifiedProposals, proposalAuditLog, budgetPlan, budgetRevisions,
    seasonalPlan, harvestData, cropChangeProposals, and an allocation row (`appliedAllocation`).
    """
    with _sqlite_tx_guard(), session_scope() as session:
        user, profile, plot_rows, rows, _ = _locked_user_and_land(session, user_email)
        prefs, extra = _ensure_user_prefs(session, user, profile)
        farmer_dict = orm_to_farmer_dict(user, include_children=True)

        updates, result = mutate_fn(farmer_dict)
        if not isinstance(updates, dict):
            return result

        if "unifiedProposals" in updates:
            extra["unifiedProposals"] = updates["unifiedProposals"]
        if "proposalAuditLog" in updates:
            extra["proposalAuditLog"] = updates["proposalAuditLog"]
        if "cropChangeProposals" in updates:
            extra["cropChangeProposals"] = updates["cropChangeProposals"]
        if "harvestData" in updates:
            extra["harvestData"] = updates["harvestData"]
        if "budgetPlan" in updates and profile is not None:
            profile.budget_plan_json = updates["budgetPlan"]
        if "budgetRevisions" in updates and profile is not None:
            profile.budget_revisions_json = updates["budgetRevisions"]
        if "totalBudget" in updates and profile is not None:
            try:
                profile.total_budget = None if updates["totalBudget"] is None else float(updates["totalBudget"])
            except (TypeError, ValueError):
                pass
        if "seasonalPlan" in updates and profile is not None:
            profile.seasonal_plan_json = updates["seasonalPlan"]

        alloc_upd = updates.get("appliedAllocation")
        if isinstance(alloc_upd, dict) and alloc_upd.get("id"):
            target = next((r for r in rows if r.id == alloc_upd["id"]), None)
            if not target:
                raise HTTPException(status_code=404, detail="Target crop allocation no longer exists.")
            target.crop_id = str(alloc_upd.get("cropId") or "").strip()[:64] or None
            target.crop_name = str(alloc_upd.get("cropName") or target.crop_name).strip()[:100]
            target.allocated_acres = parse_acreage_decimal(alloc_upd.get("allocatedAcres"), allow_zero=False)
            target.plot_id = str(alloc_upd.get("plotId") or "").strip()[:64] or None
            target.season = str(alloc_upd.get("season") or target.season or "").strip()[:64] or None
            sow_dt = parse_planting_date(alloc_upd.get("plantingDate") or alloc_upd.get("sowingDate") or None)
            target.planting_date = sow_dt
            target.confirmed = True
            alloc_meta = _alloc_meta_map(prefs)
            hd_dt = parse_expected_harvest_date(alloc_upd.get("expectedHarvestDate") or None)
            if hd_dt:
                meta_item = alloc_meta.get(target.id) if isinstance(alloc_meta.get(target.id), dict) else {}
                meta_item["expectedHarvestDate"] = hd_dt.isoformat()
                meta_item["lastAppliedProposalId"] = updates.get("appliedProposalId")
                alloc_meta[target.id] = meta_item
                extra["allocationMeta"] = alloc_meta

        prefs.extra_json = extra
        session.flush()
        return result
