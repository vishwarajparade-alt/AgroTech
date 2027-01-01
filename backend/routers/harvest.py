"""AgroTech AI — Session 7 Crop-Specific Harvest Planner & Actual Harvest Management Router."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field

from database import is_database_configured
from routers import farmer as farmer_router
from routers.farmer import get_authenticated_farmer
from services.disease_health_service import list_farmer_diagnosis_history
from services.farmer_db import db_update_farmer_profile
from services.harvest_planner_service import (
    build_actual_harvest_entry,
    build_harvest_dashboard_summary,
    validate_positive_finite,
)
from services.seasonal_planner_service import parse_strict_iso_date

router = APIRouter(prefix="/api/harvest", tags=["harvest planner"])


class HarvestPlannerUpdateRequest(BaseModel):
    sowing_date: Optional[str] = Field(default=None, max_length=32)
    expected_harvest_date: Optional[str] = Field(default=None, max_length=32)
    clear_expected_harvest_date: bool = False
    clear_review_required: bool = False
    farmer_yield_per_acre: Optional[float] = Field(default=None)
    farmer_yield_unit: Literal["quintals_per_acre", "tonnes_per_acre", "kg_per_acre"] = "quintals_per_acre"
    clear_farmer_yield: bool = False
    checklist_updates: Optional[Dict[str, bool]] = None
    notes: Optional[str] = Field(default=None, max_length=1000)
    mode: Optional[Literal["daily_use", "my_farm"]] = None
    confirmed: bool = False


class ActualHarvestCreateRequest(BaseModel):
    allocation_id: str = Field(min_length=1, max_length=64)
    plot_id: Optional[str] = Field(default=None, max_length=64)
    harvest_date: str = Field(min_length=8, max_length=32)
    actual_quantity: float
    quantity_unit: Literal["quintals", "tonnes", "kg"] = "quintals"
    quality_grade: str = Field(default="Standard / Fair", min_length=1, max_length=64)
    damaged_quantity: float = 0.0
    wastage_quantity: float = 0.0
    storage_quantity: float = 0.0
    sold_quantity: float = 0.0
    round_number: int = Field(default=1, ge=1, le=100)
    notes: Optional[str] = Field(default="", max_length=1000)
    client_request_id: Optional[str] = Field(default=None, max_length=80)
    mode: Optional[Literal["daily_use", "my_farm"]] = None
    confirmed: bool = False


class ActualHarvestUpdateRequest(BaseModel):
    harvest_date: Optional[str] = Field(default=None, min_length=8, max_length=32)
    plot_id: Optional[str] = Field(default=None, max_length=64)
    actual_quantity: Optional[float] = None
    quantity_unit: Optional[Literal["quintals", "tonnes", "kg"]] = None
    quality_grade: Optional[str] = Field(default=None, min_length=1, max_length=64)
    damaged_quantity: Optional[float] = None
    wastage_quantity: Optional[float] = None
    storage_quantity: Optional[float] = None
    sold_quantity: Optional[float] = None
    round_number: Optional[int] = Field(default=None, ge=1, le=100)
    notes: Optional[str] = Field(default=None, max_length=1000)
    mode: Optional[Literal["daily_use", "my_farm"]] = None
    confirmed: bool = False


def _assert_my_farm_harvest_access(
    farmer_obj: Dict[str, Any],
    *,
    request_mode: Optional[str] = None,
    header_mode: Optional[str] = None,
) -> None:
    pref_mode = ""
    prefs = farmer_obj.get("preferences")
    if isinstance(prefs, dict):
        pref_mode = str(prefs.get("appMode") or "").strip().lower()
    if not pref_mode:
        pref_mode = str(farmer_obj.get("appMode") or "").strip().lower()
    effective_mode = (request_mode or "").strip().lower() or (header_mode or "").strip().lower() or pref_mode
    if effective_mode == "daily_use":
        raise HTTPException(
            status_code=403,
            detail="Crop harvest planners and harvest records are private to My Farm mode.",
        )


def _extract_harvest_state(farmer_obj: Dict[str, Any]) -> Dict[str, Any]:
    raw = farmer_obj.get("harvestData")
    state = dict(raw) if isinstance(raw, dict) else {}
    return {
        "planners": dict(state.get("planners")) if isinstance(state.get("planners"), dict) else {},
        "checklists": dict(state.get("checklists")) if isinstance(state.get("checklists"), dict) else {},
        "farmer_yield_estimates": (
            dict(state.get("farmer_yield_estimates"))
            if isinstance(state.get("farmer_yield_estimates"), dict)
            else {}
        ),
        "records": list(state.get("records")) if isinstance(state.get("records"), list) else [],
        "cropChangeNotices": list(state.get("cropChangeNotices")) if isinstance(state.get("cropChangeNotices"), list) else [],
    }


def _find_allocation(farmer_obj: Dict[str, Any], allocation_id: str) -> Dict[str, Any]:
    allocs = farmer_obj.get("allocations") or []
    if not isinstance(allocs, list):
        allocs = []
    match = next((a for a in allocs if str(a.get("id") or "") == allocation_id), None)
    if not match:
        raise HTTPException(
            status_code=404,
            detail=f"Crop allocation '{allocation_id}' was not found in your farm profile.",
        )
    return match


def _persist_harvest_state_in_json(
    farmers: Dict[str, Any],
    user_email: str,
    farmer: Dict[str, Any],
    next_state: Dict[str, Any],
) -> None:
    farmer["harvestData"] = next_state
    farmers[user_email] = farmer
    if farmer.get("mobile"):
        farmers[farmer["mobile"]] = farmer
    farmer_router.save_farmers(farmers)


def _require_confirmed(confirmed: bool, action_desc: str) -> None:
    if not confirmed:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONFIRMATION_REQUIRED",
                "message": f"Please confirm before {action_desc}.",
            },
        )


def _farmer_disease_history(farmer_obj: Dict[str, Any], user_email: str) -> List[Dict[str, Any]]:
    try:
        return list_farmer_diagnosis_history(
            user_id=str(farmer_obj.get("id") or "") or None,
            user_email=user_email,
            limit=20,
        )
    except Exception:
        return []


@router.get("/guide")
def get_general_harvest_guide(
    authorization: Optional[str] = Header(default=None),
):
    """Non-private general harvest best-practice guide usable in Daily Use and My Farm modes."""
    get_authenticated_farmer(authorization)
    return {
        "mode": "general_guide",
        "tips": [
            "Observe Pre-Harvest Interval (PHI) strictly before picking fruits, vegetables, or field crops.",
            "Confirm physical maturity indicators (grain moisture, pod rattle, fruit color/brix) rather than relying solely on calendar dates.",
            "Harvest during cool morning or dry afternoon hours and avoid stacking wet produce to reduce fungal rot.",
            "Keep separate records for harvested total, stored stock, sold lots, and damaged/wastage losses.",
        ],
    }


@router.get("/planners")
def get_harvest_planners(
    reference_date: Optional[str] = Query(default=None),
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Return independent crop harvest planners, production summaries, calendar, and actual harvest records."""
    _, user_email, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_harvest_access(farmer, request_mode=mode, header_mode=x_app_mode)
    if farmer and not is_database_configured():
        farmer = farmer_router._enrich_json_profile(farmer)
    d_hist = _farmer_disease_history(farmer, user_email)
    return build_harvest_dashboard_summary(farmer, disease_history=d_hist, reference_date=reference_date)


@router.put("/planners/{allocation_id}")
def update_harvest_planner(
    allocation_id: str,
    req: HarvestPlannerUpdateRequest,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Save or update farmer-confirmed harvest planner settings (sowing date, expected harvest date, yield estimate, checklist)."""
    _require_confirmed(req.confirmed, "saving harvest planner updates")

    def _apply_update(farmer_obj: Dict[str, Any]) -> Dict[str, Any]:
        _find_allocation(farmer_obj, allocation_id)
        state = _extract_harvest_state(farmer_obj)
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

        planners = dict(state["planners"])
        cfg = dict(planners.get(allocation_id) or {})
        if req.sowing_date is not None:
            s_dt = parse_strict_iso_date(req.sowing_date, field_name="sowing_date")
            cfg["sowing_date"] = s_dt.isoformat()
        if req.clear_expected_harvest_date:
            cfg.pop("expected_harvest_date", None)
        elif req.expected_harvest_date is not None:
            e_dt = parse_strict_iso_date(req.expected_harvest_date, field_name="expected_harvest_date")
            cfg["expected_harvest_date"] = e_dt.isoformat()
        if req.clear_review_required or req.sowing_date is not None or req.expected_harvest_date is not None:
            cfg["review_required"] = False
        if req.notes is not None:
            cfg["notes"] = req.notes.strip()[:1000]
        cfg["updated_at"] = now_iso
        planners[allocation_id] = cfg
        state["planners"] = planners

        yield_map = dict(state["farmer_yield_estimates"])
        if req.clear_farmer_yield:
            yield_map.pop(allocation_id, None)
        elif req.farmer_yield_per_acre is not None:
            val = validate_positive_finite(req.farmer_yield_per_acre, field_name="farmer_yield_per_acre", allow_zero=False)
            yield_map[allocation_id] = {
                "yield_per_acre": val,
                "yield_unit": req.farmer_yield_unit,
                "provenance": "farmer_estimate",
                "updated_at": now_iso,
            }
        state["farmer_yield_estimates"] = yield_map

        if req.checklist_updates:
            chk_map = dict(state["checklists"])
            cur_chk = dict(chk_map.get(allocation_id) or {})
            for k, v in req.checklist_updates.items():
                if isinstance(k, str) and len(k) <= 64:
                    cur_chk[k] = bool(v)
            chk_map[allocation_id] = cur_chk
            state["checklists"] = chk_map

        return state

    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        _assert_my_farm_harvest_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        next_state = _apply_update(farmer)
        updated_farmer = db_update_farmer_profile(user_email, {"harvestData": next_state})
        d_hist = _farmer_disease_history(updated_farmer, user_email)
        return {
            "status": "updated",
            **build_harvest_dashboard_summary(updated_farmer, disease_history=d_hist),
        }

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        _assert_my_farm_harvest_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        enriched = farmer_router._enrich_json_profile(farmer)
        next_state = _apply_update(enriched)
        _persist_harvest_state_in_json(farmers, user_email, farmer, next_state)
        enriched["harvestData"] = next_state
    d_hist = _farmer_disease_history(enriched, user_email)
    return {
        "status": "updated",
        **build_harvest_dashboard_summary(enriched, disease_history=d_hist),
    }


@router.get("/records")
def list_harvest_records(
    allocation_id: Optional[str] = Query(default=None),
    plot_id: Optional[str] = Query(default=None),
    crop: Optional[str] = Query(default=None),
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Return authenticated farmer's actual harvest history filtered optionally by allocation, plot, or crop."""
    _, _, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_harvest_access(farmer, request_mode=mode, header_mode=x_app_mode)
    state = _extract_harvest_state(farmer)
    records = state["records"]
    crop_q = (crop or "").strip().lower()
    filtered = [
        r for r in records
        if (not allocation_id or r.get("allocation_id") == allocation_id.strip())
        and (not plot_id or r.get("plot_id") == plot_id.strip())
        and (not crop_q or crop_q in str(r.get("crop_name") or "").lower())
    ]
    filtered.sort(
        key=lambda r: (str(r.get("harvest_date") or ""), int(r.get("round_number") or 1), str(r.get("recorded_at") or "")),
        reverse=True,
    )
    return {"records": filtered, "count": len(filtered)}


@router.post("/records", status_code=201)
def create_harvest_record(
    req: ActualHarvestCreateRequest,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Record a farmer-confirmed actual harvest round, preventing duplicates and invalid quantities."""
    _require_confirmed(req.confirmed, "saving this harvest record")

    def _build_next(farmer_obj: Dict[str, Any]):
        alloc = _find_allocation(farmer_obj, req.allocation_id)
        plots = farmer_obj.get("plots") or []
        state = _extract_harvest_state(farmer_obj)
        new_entry = build_actual_harvest_entry(
            allocation=alloc,
            farmer_plots=plots,
            harvest_date=req.harvest_date,
            actual_quantity=req.actual_quantity,
            quantity_unit=req.quantity_unit,
            quality_grade=req.quality_grade,
            damaged_quantity=req.damaged_quantity,
            wastage_quantity=req.wastage_quantity,
            storage_quantity=req.storage_quantity,
            sold_quantity=req.sold_quantity,
            round_number=req.round_number,
            notes=req.notes or "",
            existing_records=state["records"],
            farmer_id=str(farmer_obj.get("id") or "") or None,
            client_request_id=req.client_request_id,
            plot_id=req.plot_id,
        )
        state["records"] = [new_entry, *state["records"]]
        return new_entry, state

    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        _assert_my_farm_harvest_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        entry, next_state = _build_next(farmer)
        updated_farmer = db_update_farmer_profile(user_email, {"harvestData": next_state})
        d_hist = _farmer_disease_history(updated_farmer, user_email)
        return {
            "status": "recorded",
            "record": entry,
            **build_harvest_dashboard_summary(updated_farmer, disease_history=d_hist),
        }

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        _assert_my_farm_harvest_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        enriched = farmer_router._enrich_json_profile(farmer)
        entry, next_state = _build_next(enriched)
        _persist_harvest_state_in_json(farmers, user_email, farmer, next_state)
        enriched["harvestData"] = next_state
    d_hist = _farmer_disease_history(enriched, user_email)
    return {
        "status": "recorded",
        "record": entry,
        **build_harvest_dashboard_summary(enriched, disease_history=d_hist),
    }


@router.put("/records/{record_id}")
def update_harvest_record(
    record_id: str,
    req: ActualHarvestUpdateRequest,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Update a farmer-owned actual harvest record after explicit confirmation."""
    _require_confirmed(req.confirmed, "updating this harvest record")

    def _apply_edit(farmer_obj: Dict[str, Any]):
        state = _extract_harvest_state(farmer_obj)
        existing = next((r for r in state["records"] if r.get("id") == record_id), None)
        if not existing:
            raise HTTPException(status_code=404, detail="Harvest record not found.")

        alloc = _find_allocation(farmer_obj, existing["allocation_id"])
        plots = farmer_obj.get("plots") or []
        updated = build_actual_harvest_entry(
            allocation=alloc,
            farmer_plots=plots,
            harvest_date=req.harvest_date if req.harvest_date is not None else existing["harvest_date"],
            actual_quantity=req.actual_quantity if req.actual_quantity is not None else existing["actual_quantity"],
            quantity_unit=req.quantity_unit if req.quantity_unit is not None else existing["quantity_unit"],
            quality_grade=req.quality_grade if req.quality_grade is not None else existing["quality_grade"],
            damaged_quantity=req.damaged_quantity if req.damaged_quantity is not None else existing.get("damaged_quantity", 0.0),
            wastage_quantity=req.wastage_quantity if req.wastage_quantity is not None else existing.get("wastage_quantity", 0.0),
            storage_quantity=req.storage_quantity if req.storage_quantity is not None else existing.get("storage_quantity", 0.0),
            sold_quantity=req.sold_quantity if req.sold_quantity is not None else existing.get("sold_quantity", 0.0),
            round_number=req.round_number if req.round_number is not None else int(existing.get("round_number") or 1),
            notes=req.notes if req.notes is not None else existing.get("notes", ""),
            existing_records=state["records"],
            farmer_id=str(farmer_obj.get("id") or "") or None,
            plot_id=req.plot_id if req.plot_id is not None else existing.get("plot_id"),
            editing_record_id=record_id,
        )
        updated["recorded_at"] = existing.get("recorded_at") or updated["recorded_at"]
        state["records"] = [updated if r.get("id") == record_id else r for r in state["records"]]
        return updated, state

    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        _assert_my_farm_harvest_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        updated, next_state = _apply_edit(farmer)
        updated_farmer = db_update_farmer_profile(user_email, {"harvestData": next_state})
        d_hist = _farmer_disease_history(updated_farmer, user_email)
        return {
            "status": "updated",
            "record": updated,
            **build_harvest_dashboard_summary(updated_farmer, disease_history=d_hist),
        }

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        _assert_my_farm_harvest_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        enriched = farmer_router._enrich_json_profile(farmer)
        updated, next_state = _apply_edit(enriched)
        _persist_harvest_state_in_json(farmers, user_email, farmer, next_state)
        enriched["harvestData"] = next_state
    d_hist = _farmer_disease_history(enriched, user_email)
    return {
        "status": "updated",
        "record": updated,
        **build_harvest_dashboard_summary(enriched, disease_history=d_hist),
    }
