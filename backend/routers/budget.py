"""AgroTech AI — Session 4 Budget Optimizer & Crop-Wise Financial Planning Router."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field

from database import is_database_configured
from routers import farmer as farmer_router
from routers.farmer import get_authenticated_farmer
from services.budget_optimizer_service import (
    EXPENSE_CATEGORIES,
    SCENARIO_DEFINITIONS,
    _TWO_DP,
    _positive_dec,
    calculate_multi_crop_budget,
    normalize_actual_expense_entry,
    parse_expense_date,
)
from services.farmer_db import db_update_farmer_profile, parse_acreage_decimal

router = APIRouter(prefix="/api/budget", tags=["budget"])


class BudgetCropInput(BaseModel):
    allocation_id: Optional[str] = Field(default=None, max_length=64)
    crop_name: str = Field(min_length=1, max_length=120)
    acres: float = Field(gt=0)
    plot_id: Optional[str] = Field(default=None, max_length=64)
    plot_name: Optional[str] = Field(default=None, max_length=120)
    review_required: Optional[bool] = None
    review_note: Optional[str] = Field(default=None, max_length=400)
    expense_input_mode: str = Field(default="total")
    use_historical_reference: bool = False
    expenses: Dict[str, Optional[float]] = Field(default_factory=dict)
    expected_yield_per_acre: Optional[float] = Field(default=None, gt=0)
    expected_price_per_quintal: Optional[float] = Field(default=None, gt=0)
    verified_market_price_per_quintal: Optional[float] = Field(default=None, gt=0)
    verified_price_source_note: Optional[str] = Field(default=None, max_length=240)
    actual_expenses: List[Dict[str, Any]] = Field(default_factory=list)


class SharedExpenseInput(BaseModel):
    id: Optional[str] = None
    category: str = Field(default="other_expenses", max_length=64)
    label: str = Field(min_length=1, max_length=160)
    amount: float = Field(ge=0)
    note: Optional[str] = Field(default=None, max_length=300)


class BudgetCalculateRequest(BaseModel):
    crops: List[BudgetCropInput] = Field(min_length=1, max_length=30)
    shared_expenses: List[SharedExpenseInput] = Field(default_factory=list, max_length=30)
    state_country: Optional[str] = Field(default=None, max_length=120)
    available_budget: Optional[float] = Field(default=None, gt=0)
    mode: Optional[Literal["daily_use", "my_farm"]] = None


class BudgetSaveRequest(BudgetCalculateRequest):
    confirmed: bool = False
    available_budget: Optional[float] = Field(default=None, gt=0)
    recommendation_id: Optional[str] = Field(default=None, max_length=80)
    revision_note: Optional[str] = Field(default=None, max_length=240)


class ActualExpenseEntryRequest(BaseModel):
    confirmed: bool = False
    allocation_id: Optional[str] = Field(default=None, max_length=64)
    crop_name: Optional[str] = Field(default=None, max_length=120)
    category: str = Field(default="other_expenses", max_length=64)
    amount: float = Field(gt=0)
    quantity: Optional[float] = Field(default=None, gt=0)
    unit: Optional[str] = Field(default=None, max_length=32)
    vendor: Optional[str] = Field(default=None, max_length=160)
    notes: Optional[str] = Field(default=None, max_length=300)
    description: Optional[str] = Field(default="", max_length=240)
    paid_at: Optional[str] = Field(default=None, max_length=40)
    date: Optional[str] = Field(default=None, max_length=40)
    client_request_id: Optional[str] = Field(default=None, max_length=80)
    allow_duplicate: bool = False
    mode: Optional[Literal["daily_use", "my_farm"]] = None


def _optional_farmer(
    authorization: Optional[str],
    *,
    request_mode: Optional[str] = None,
    header_mode: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    if (request_mode or "").strip().lower() == "daily_use" or (header_mode or "").strip().lower() == "daily_use":
        return None
    if not (isinstance(authorization, str) and authorization.strip()):
        return None
    _, _, farmer = get_authenticated_farmer(authorization)
    if farmer:
        prefs = farmer.get("preferences")
        pref_mode = str(prefs.get("appMode") or "").strip().lower() if isinstance(prefs, dict) else ""
        if pref_mode == "daily_use":
            return None
    if farmer and not is_database_configured():
        return farmer_router._enrich_json_profile(farmer)
    return farmer


def _assert_my_farm_budget_access(
    farmer: Dict[str, Any],
    *,
    request_mode: Optional[str] = None,
    header_mode: Optional[str] = None,
) -> None:
    pref_mode = ""
    prefs = farmer.get("preferences")
    if isinstance(prefs, dict):
        pref_mode = str(prefs.get("appMode") or "").strip().lower()
    if not pref_mode:
        pref_mode = str(farmer.get("appMode") or "").strip().lower()
    effective_mode = (request_mode or "").strip().lower() or (header_mode or "").strip().lower() or pref_mode
    if effective_mode == "daily_use":
        raise HTTPException(
            status_code=403,
            detail="Private farm budgets and actual expense records are restricted in Daily Use mode. Switch to My Farm mode.",
        )


def _validate_farm_land_bounds(farmer: Dict[str, Any], crop_inputs: List[BudgetCropInput]) -> None:
    total_farm_acres = farmer.get("totalFarmAcres")
    plots = farmer.get("plots") or []
    plots_by_id = {p.get("id"): p for p in plots if p.get("id")}
    allocs_by_id = {str(a.get("id")): a for a in (farmer.get("allocations") or []) if a.get("id")}

    plot_totals: Dict[str, Decimal] = {}
    grand_total = Decimal("0.00")
    for item in crop_inputs:
        if item.allocation_id and item.allocation_id not in allocs_by_id:
            raise HTTPException(status_code=404, detail=f"Crop allocation '{item.allocation_id}' was not found on your farm.")
        ac_dec = parse_acreage_decimal(item.acres, allow_zero=False)
        assert ac_dec is not None
        grand_total += ac_dec
        if item.plot_id:
            pl = plots_by_id.get(item.plot_id)
            if not pl:
                raise HTTPException(status_code=404, detail=f"Plot '{item.plot_id}' was not found on your farm.")
            plot_cap = Decimal(str(pl.get("acres") or 0))
            next_plot = plot_totals.get(item.plot_id, Decimal("0.00")) + ac_dec
            if next_plot > plot_cap:
                raise HTTPException(
                    status_code=422,
                    detail=f"Budgeted area for plot '{pl.get('plotName')}' ({next_plot} acres) exceeds plot capacity ({plot_cap} acres).",
                )
            plot_totals[item.plot_id] = next_plot

    if total_farm_acres is not None and float(total_farm_acres) > 0:
        farm_cap = Decimal(str(total_farm_acres))
        if grand_total > farm_cap:
            raise HTTPException(
                status_code=422,
                detail=f"Total budgeted acreage ({grand_total} acres) exceeds your total farm acreage ({farm_cap} acres).",
            )


def _merge_preserved_actuals(
    existing_plan: Optional[Dict[str, Any]],
    new_crops_dicts: List[Dict[str, Any]],
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Ensure re-saving a budget plan never silently overwrites or transfers recorded actual expenses."""
    prev_archive = (
        list(existing_plan.get("historicalActualExpensesArchive") or [])
        if isinstance(existing_plan, dict) and isinstance(existing_plan.get("historicalActualExpensesArchive"), list)
        else []
    )
    prev_crops = (
        list(existing_plan.get("cropsInput") or [])
        if isinstance(existing_plan, dict) and isinstance(existing_plan.get("cropsInput"), list)
        else []
    )
    consumed_prev_indices = set()
    merged_crops: List[Dict[str, Any]] = []

    for item in new_crops_dicts:
        row = dict(item)
        incoming_actuals = list(row.get("actual_expenses") or [])
        seen_ids = {str(a.get("id")) for a in incoming_actuals if isinstance(a, dict) and a.get("id")}
        alloc_id = str(row.get("allocation_id") or "").strip()
        crop_norm = str(row.get("crop_name") or "").strip().casefold()

        for pidx, prev in enumerate(prev_crops):
            if pidx in consumed_prev_indices or not isinstance(prev, dict):
                continue
            prev_alloc = str(prev.get("allocation_id") or "").strip()
            prev_crop = str(prev.get("crop_name") or "").strip().casefold()
            same_alloc = bool(alloc_id and prev_alloc and alloc_id == prev_alloc and prev_crop == crop_norm)
            same_name = bool(not alloc_id and not prev_alloc and prev_crop == crop_norm)
            same_name_fallback = bool(prev_crop == crop_norm and (not alloc_id or not prev_alloc))
            if same_alloc or same_name or same_name_fallback:
                consumed_prev_indices.add(pidx)
                for old_act in (prev.get("actual_expenses") or []):
                    if isinstance(old_act, dict):
                        oid = str(old_act.get("id") or "")
                        if not oid or oid not in seen_ids:
                            incoming_actuals.append(old_act)
                            if oid:
                                seen_ids.add(oid)
                if prev.get("review_required") and row.get("review_required") is None:
                    row["review_required"] = bool(prev.get("review_required"))
                if prev.get("review_note") and not row.get("review_note"):
                    row["review_note"] = prev.get("review_note")
                break
        row["actual_expenses"] = incoming_actuals
        merged_crops.append(row)

    # Preserve any actual expenses from removed/changed crops inside historical archive (never deleted or transferred)
    archived_ids = {str(a.get("id")) for a in prev_archive if isinstance(a, dict) and a.get("id")}
    for pidx, prev in enumerate(prev_crops):
        if pidx in consumed_prev_indices or not isinstance(prev, dict):
            continue
        for old_act in (prev.get("actual_expenses") or []):
            if not isinstance(old_act, dict):
                continue
            oid = str(old_act.get("id") or "")
            if oid and oid in archived_ids:
                continue
            prev_archive.append({
                **old_act,
                "crop_name": old_act.get("crop_name") or prev.get("crop_name") or "",
                "allocation_id": old_act.get("allocation_id") or prev.get("allocation_id"),
                "preserved_from_previous_plan": True,
            })
            if oid:
                archived_ids.add(oid)

    return merged_crops, prev_archive


def _build_actual_expenses_ledger(
    crops_input: List[Dict[str, Any]],
    archive: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    cat_labels = {c["key"]: c["label"] for c in EXPENSE_CATEGORIES}
    rows: List[Dict[str, Any]] = []
    seen_ids = set()
    for crop_row in crops_input:
        if not isinstance(crop_row, dict):
            continue
        cname = str(crop_row.get("crop_name") or "").strip()
        alloc_id = str(crop_row.get("allocation_id") or "").strip() or None
        for idx, rec in enumerate(crop_row.get("actual_expenses") or [], start=1):
            norm = normalize_actual_expense_entry(rec, crop_name=cname, allocation_id=alloc_id, fallback_idx=idx)
            if not norm:
                continue
            if norm["id"] in seen_ids:
                continue
            seen_ids.add(norm["id"])
            rows.append({
                **norm,
                "category_label": cat_labels.get(norm["category"], norm["category"]),
                "archived": False,
            })
    for idx, rec in enumerate(archive or [], start=1):
        norm = normalize_actual_expense_entry(rec, fallback_idx=idx)
        if not norm or norm["id"] in seen_ids:
            continue
        seen_ids.add(norm["id"])
        rows.append({
            **norm,
            "category_label": cat_labels.get(norm["category"], norm["category"]),
            "archived": True,
        })
    return sorted(rows, key=lambda r: str(r.get("paid_at") or ""), reverse=True)


@router.get("/categories")
def get_budget_categories():
    """Return the 13 supported cultivation expense categories and financial scenario metadata."""
    return {
        "categories": EXPENSE_CATEGORIES,
        "scenarios": [
            {
                "id": s["id"],
                "label": s["label"],
                "assumptions": s["assumptions"],
            }
            for s in SCENARIO_DEFINITIONS
        ],
    }


@router.post("/calculate")
def calculate_budget_plan(
    req: BudgetCalculateRequest,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Calculate crop-wise expenses, revenue, profit, break-even price, variance, and scenarios."""
    farmer = _optional_farmer(authorization, request_mode=req.mode, header_mode=x_app_mode)
    state_val = req.state_country or (farmer.get("state") if farmer else None)
    plots = (farmer.get("plots") if farmer else None) or []
    return calculate_multi_crop_budget(
        [c.model_dump() for c in req.crops],
        shared_expenses=[s.model_dump() for s in req.shared_expenses],
        state_country=state_val,
        plots=plots,
        available_budget=req.available_budget,
    )


@router.get("/history")
def get_budget_history(
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Return active saved budget plan and historical versioned revisions for the authenticated farmer."""
    _, _, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_budget_access(farmer, request_mode=mode, header_mode=x_app_mode)
    if farmer and not is_database_configured():
        farmer = farmer_router._enrich_json_profile(farmer)
    revisions = farmer.get("budgetRevisions")
    if not isinstance(revisions, list):
        revisions = []
    return {
        "activePlan": farmer.get("budgetPlan"),
        "revisions": sorted(revisions, key=lambda r: str(r.get("savedAt") or ""), reverse=True),
    }


@router.get("/dashboard")
def get_budget_dashboard(
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Return consolidated multi-crop budget variance, actual expense ledger, allocations context, and crop-change notices."""
    _, _, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_budget_access(farmer, request_mode=mode, header_mode=x_app_mode)
    if farmer and not is_database_configured():
        farmer = farmer_router._enrich_json_profile(farmer)

    active_plan = farmer.get("budgetPlan") if isinstance(farmer.get("budgetPlan"), dict) else None
    allocs = [a for a in (farmer.get("allocations") or []) if isinstance(a, dict)]
    active_allocs = [a for a in allocs if str(a.get("cropStatus") or "").lower() in ("active", "planned")]
    revisions = farmer.get("budgetRevisions") if isinstance(farmer.get("budgetRevisions"), list) else []
    revisions_sorted = sorted(revisions, key=lambda r: str(r.get("savedAt") or ""), reverse=True)

    crops_input = (active_plan.get("cropsInput") or []) if (active_plan and isinstance(active_plan.get("cropsInput"), list)) else []
    archive = (active_plan.get("historicalActualExpensesArchive") or []) if active_plan else []
    avail_budget = active_plan.get("availableBudget") if active_plan else farmer.get("totalBudget")

    calculated = None
    if crops_input:
        calculated = calculate_multi_crop_budget(
            crops_input,
            shared_expenses=(active_plan.get("sharedExpenses") or []) if active_plan else [],
            state_country=farmer.get("state"),
            plots=farmer.get("plots") or [],
            available_budget=avail_budget,
        )

    budgeted_alloc_ids = {str(c.get("allocation_id")) for c in crops_input if isinstance(c, dict) and c.get("allocation_id")}
    budgeted_names = {str(c.get("crop_name") or "").strip().casefold() for c in crops_input if isinstance(c, dict)}
    unbudgeted_allocs = [
        a for a in active_allocs
        if str(a.get("id") or "") not in budgeted_alloc_ids
        and str(a.get("cropName") or "").strip().casefold() not in budgeted_names
    ]
    notices = list(active_plan.get("cropChangeNotices") or []) if active_plan else []

    return {
        "has_saved_budget": bool(crops_input),
        "farmer_name": farmer.get("name"),
        "available_budget": avail_budget,
        "allocations": active_allocs,
        "unbudgeted_allocations": unbudgeted_allocs,
        "activePlan": active_plan,
        "calculated": calculated,
        "variance_summary": calculated["variance_summary"] if calculated else None,
        "actual_expenses_ledger": _build_actual_expenses_ledger(crops_input, archive),
        "crop_change_notices": notices,
        "revisions": revisions_sorted,
    }


@router.post("/save", status_code=201)
def save_confirmed_budget_plan(
    req: BudgetSaveRequest,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Explicitly confirm and persist a versioned crop-wise budget plan (DB and JSON parity)."""
    if not req.confirmed:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONFIRMATION_REQUIRED",
                "message": "Please explicitly confirm your crop-wise expense assumptions and financial plan before saving.",
            },
        )

    saved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        _assert_my_farm_budget_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        _validate_farm_land_bounds(farmer, req.crops)
        state_val = req.state_country or farmer.get("state")
        existing_plan = farmer.get("budgetPlan") if isinstance(farmer.get("budgetPlan"), dict) else {}
        merged_crops, archive = _merge_preserved_actuals(existing_plan, [c.model_dump() for c in req.crops])
        calculated = calculate_multi_crop_budget(
            merged_crops,
            shared_expenses=[s.model_dump() for s in req.shared_expenses],
            state_country=state_val,
            plots=farmer.get("plots") or [],
            available_budget=req.available_budget,
        )
        existing_revisions = farmer.get("budgetRevisions")
        if not isinstance(existing_revisions, list):
            existing_revisions = []

        revision = {
            "id": f"budget_rev_{uuid.uuid4().hex[:10]}",
            "version": len(existing_revisions) + 1,
            "savedAt": saved_at,
            "confirmed": True,
            "action": "budget_plan_saved",
            "note": (req.revision_note or "").strip() or "Confirmed crop-wise budget plan",
            "recommendationId": req.recommendation_id,
            "availableBudget": req.available_budget,
            "total_farm_investment": calculated["total_farm_investment"],
            "weighted_per_acre_investment": calculated["weighted_per_acre_investment"],
            "actual_spent_total": calculated["actual_spent_total"],
            "variance_summary": calculated["variance_summary"],
            "total_expected_revenue": calculated["total_expected_revenue"],
            "overall_estimated_profit": calculated["overall_estimated_profit"],
            "crop_budgets": calculated["crop_budgets"],
            "shared_expenses": calculated["shared_expenses"],
            "plot_wise_investment": calculated["plot_wise_investment"],
            "crops_input": merged_crops,
        }
        next_revisions = [revision, *existing_revisions][:30]
        next_budget_plan = {
            **existing_plan,
            "activeRevisionId": revision["id"],
            "version": revision["version"],
            "confirmed": True,
            "savedAt": saved_at,
            "recommendationId": req.recommendation_id,
            "availableBudget": req.available_budget,
            "calculated": calculated,
            "cropsInput": merged_crops,
            "historicalActualExpensesArchive": archive,
            "sharedExpenses": [s.model_dump() for s in req.shared_expenses],
        }
        updates: Dict[str, Any] = {
            "budgetPlan": next_budget_plan,
            "budgetRevisions": next_revisions,
        }
        if req.available_budget is not None:
            updates["totalBudget"] = req.available_budget
        elif calculated["total_farm_investment"] is not None:
            updates["totalBudget"] = calculated["total_farm_investment"]

        updated_profile = db_update_farmer_profile(user_email, updates)
        return {
            "status": "saved",
            "revision": revision,
            "activePlan": updated_profile.get("budgetPlan"),
            "revisions": updated_profile.get("budgetRevisions") or [],
        }

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        _assert_my_farm_budget_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        enriched = farmer_router._enrich_json_profile(farmer)
        _validate_farm_land_bounds(enriched, req.crops)
        state_val = req.state_country or enriched.get("state")
        existing_plan = farmer.get("budgetPlan") if isinstance(farmer.get("budgetPlan"), dict) else {}
        merged_crops, archive = _merge_preserved_actuals(existing_plan, [c.model_dump() for c in req.crops])
        calculated = calculate_multi_crop_budget(
            merged_crops,
            shared_expenses=[s.model_dump() for s in req.shared_expenses],
            state_country=state_val,
            plots=enriched.get("plots") or [],
            available_budget=req.available_budget,
        )
        existing_revisions = farmer.get("budgetRevisions")
        if not isinstance(existing_revisions, list):
            existing_revisions = []

        revision = {
            "id": f"budget_rev_{uuid.uuid4().hex[:10]}",
            "version": len(existing_revisions) + 1,
            "savedAt": saved_at,
            "confirmed": True,
            "action": "budget_plan_saved",
            "note": (req.revision_note or "").strip() or "Confirmed crop-wise budget plan",
            "recommendationId": req.recommendation_id,
            "availableBudget": req.available_budget,
            "total_farm_investment": calculated["total_farm_investment"],
            "weighted_per_acre_investment": calculated["weighted_per_acre_investment"],
            "actual_spent_total": calculated["actual_spent_total"],
            "variance_summary": calculated["variance_summary"],
            "total_expected_revenue": calculated["total_expected_revenue"],
            "overall_estimated_profit": calculated["overall_estimated_profit"],
            "crop_budgets": calculated["crop_budgets"],
            "shared_expenses": calculated["shared_expenses"],
            "plot_wise_investment": calculated["plot_wise_investment"],
            "crops_input": merged_crops,
        }
        next_revisions = [revision, *existing_revisions][:30]
        next_budget_plan = {
            **existing_plan,
            "activeRevisionId": revision["id"],
            "version": revision["version"],
            "confirmed": True,
            "savedAt": saved_at,
            "recommendationId": req.recommendation_id,
            "availableBudget": req.available_budget,
            "calculated": calculated,
            "cropsInput": merged_crops,
            "historicalActualExpensesArchive": archive,
            "sharedExpenses": [s.model_dump() for s in req.shared_expenses],
        }
        farmer["budgetPlan"] = next_budget_plan
        farmer["budgetRevisions"] = next_revisions
        if req.available_budget is not None:
            farmer["totalBudget"] = req.available_budget
        elif calculated["total_farm_investment"] is not None:
            farmer["totalBudget"] = calculated["total_farm_investment"]

        farmers[user_email] = farmer
        if farmer.get("mobile"):
            farmers[farmer["mobile"]] = farmer
        farmer_router.save_farmers(farmers)
        return {
            "status": "saved",
            "revision": revision,
            "activePlan": next_budget_plan,
            "revisions": next_revisions,
        }


@router.put("/actual-expenses")
def add_actual_expense_record(
    req: ActualExpenseEntryRequest,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Record an actual payment/expense on an existing saved crop budget with explicit confirmation & duplicate guard."""
    if not req.confirmed:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONFIRMATION_REQUIRED",
                "message": "Please explicitly confirm before logging an actual expense entry.",
            },
        )

    valid_keys = {c["key"] for c in EXPENSE_CATEGORIES}
    if req.category not in valid_keys:
        raise HTTPException(status_code=422, detail=f"Unknown expense category '{req.category}'.")

    if not (req.allocation_id or (req.crop_name and req.crop_name.strip())):
        raise HTTPException(status_code=422, detail="Either allocation_id or crop_name is required to record an actual expense.")

    paid_at = parse_expense_date(req.paid_at if req.paid_at is not None else req.date)
    amt_dec = _positive_dec(req.amount, field_name="Expense amount")
    assert amt_dec is not None
    qty_dec = _positive_dec(req.quantity, field_name="Expense quantity") if req.quantity is not None else None
    notes_clean = (req.notes if req.notes is not None else (req.description or "")).strip()[:300]
    vendor_clean = (req.vendor or "").strip()[:160]
    unit_clean = (req.unit or "").strip()[:32] or None
    client_req_id = (req.client_request_id or "").strip()[:80] or None

    def _apply_actual(farmer_obj: Dict[str, Any]) -> tuple[Dict[str, Any], List[Dict[str, Any]], Dict[str, Any], Dict[str, Any]]:
        active_plan = farmer_obj.get("budgetPlan") if isinstance(farmer_obj.get("budgetPlan"), dict) else None
        if not active_plan or not isinstance(active_plan.get("cropsInput"), list) or not active_plan["cropsInput"]:
            raise HTTPException(status_code=404, detail="No saved crop budget plan found. Save a budget plan before logging actual expenses.")

        allocs_by_id = {str(a.get("id")): a for a in (farmer_obj.get("allocations") or []) if isinstance(a, dict) and a.get("id")}
        req_alloc_id = (req.allocation_id or "").strip() or None
        if req_alloc_id and allocs_by_id and req_alloc_id not in allocs_by_id:
            # Verify ownership if farmer has allocations configured
            raise HTTPException(status_code=404, detail=f"Crop allocation '{req_alloc_id}' was not found for this farmer.")

        crops_input = [dict(c) for c in active_plan["cropsInput"]]
        target_row = None
        if req_alloc_id:
            target_row = next((c for c in crops_input if str(c.get("allocation_id") or "").strip() == req_alloc_id), None)
        if target_row is None and req.crop_name:
            target_norm = req.crop_name.strip().casefold()
            target_row = next((c for c in crops_input if str(c.get("crop_name") or "").strip().casefold() == target_norm), None)
        if target_row is None and req_alloc_id and req_alloc_id in allocs_by_id:
            alloc_crop_norm = str(allocs_by_id[req_alloc_id].get("cropName") or "").strip().casefold()
            target_row = next((c for c in crops_input if str(c.get("crop_name") or "").strip().casefold() == alloc_crop_norm), None)
        if target_row is None:
            label_target = req.crop_name or req_alloc_id
            raise HTTPException(status_code=404, detail=f"Crop '{label_target}' was not found in the active saved budget plan.")

        actuals = list(target_row.get("actual_expenses") or [])
        for existing_act in actuals:
            if not isinstance(existing_act, dict):
                continue
            if client_req_id and existing_act.get("client_request_id") == client_req_id:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "DUPLICATE_ACTUAL_EXPENSE",
                        "message": "Duplicate actual expense submission detected (client_request_id already recorded).",
                    },
                )
            if not req.allow_duplicate:
                same_cat = str(existing_act.get("category") or "") == req.category
                same_amt = Decimal(str(existing_act.get("amount") or 0)).quantize(_TWO_DP, rounding=ROUND_HALF_UP) == amt_dec
                same_date = str(existing_act.get("paid_at") or existing_act.get("date") or "") == paid_at
                same_vendor = str(existing_act.get("vendor") or "").strip().casefold() == vendor_clean.casefold()
                same_notes = str(existing_act.get("notes") or existing_act.get("description") or "").strip().casefold() == notes_clean.casefold()
                if same_cat and same_amt and same_date and same_vendor and same_notes:
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "code": "DUPLICATE_ACTUAL_EXPENSE",
                            "message": "An identical actual expense for this crop, category, amount, and date already exists.",
                        },
                    )

        resolved_crop_name = str(target_row.get("crop_name") or req.crop_name or "").strip()
        resolved_alloc_id = req_alloc_id or (str(target_row.get("allocation_id") or "").strip() or None)
        entry = {
            "id": f"exp_{uuid.uuid4().hex[:10]}",
            "allocation_id": resolved_alloc_id,
            "crop_name": resolved_crop_name,
            "category": req.category,
            "amount": float(amt_dec),
            "paid_at": paid_at,
            "date": paid_at,
            "quantity": float(qty_dec) if qty_dec is not None else None,
            "unit": unit_clean,
            "vendor": vendor_clean,
            "notes": notes_clean,
            "description": notes_clean,
            **({"client_request_id": client_req_id} if client_req_id else {}),
        }
        actuals.append(entry)
        target_row["actual_expenses"] = actuals

        calculated = calculate_multi_crop_budget(
            crops_input,
            shared_expenses=active_plan.get("sharedExpenses") or [],
            state_country=farmer_obj.get("state"),
            plots=farmer_obj.get("plots") or [],
            available_budget=active_plan.get("availableBudget"),
        )
        revs = list(farmer_obj.get("budgetRevisions") or []) if isinstance(farmer_obj.get("budgetRevisions"), list) else []
        saved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        new_rev = {
            "id": f"budget_rev_{uuid.uuid4().hex[:10]}",
            "version": len(revs) + 1,
            "savedAt": saved_at,
            "confirmed": True,
            "action": "actual_expense_logged",
            "note": f"Logged ₹{entry['amount']:,.2f} actual ({req.category}) for {resolved_crop_name}",
            "recommendationId": active_plan.get("recommendationId"),
            "availableBudget": active_plan.get("availableBudget"),
            "total_farm_investment": calculated["total_farm_investment"],
            "weighted_per_acre_investment": calculated["weighted_per_acre_investment"],
            "actual_spent_total": calculated["actual_spent_total"],
            "variance_summary": calculated["variance_summary"],
            "total_expected_revenue": calculated["total_expected_revenue"],
            "overall_estimated_profit": calculated["overall_estimated_profit"],
            "crop_budgets": calculated["crop_budgets"],
            "shared_expenses": calculated["shared_expenses"],
            "plot_wise_investment": calculated["plot_wise_investment"],
            "crops_input": crops_input,
        }
        next_revs = [new_rev, *revs][:30]
        next_plan = {
            **active_plan,
            "activeRevisionId": new_rev["id"],
            "version": new_rev["version"],
            "savedAt": saved_at,
            "calculated": calculated,
            "cropsInput": crops_input,
        }
        return next_plan, next_revs, new_rev, entry

    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        _assert_my_farm_budget_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        next_plan, next_revs, new_rev, entry = _apply_actual(farmer)
        updated = db_update_farmer_profile(user_email, {"budgetPlan": next_plan, "budgetRevisions": next_revs})
        return {
            "status": "updated",
            "expenseEntry": entry,
            "revision": new_rev,
            "activePlan": updated.get("budgetPlan"),
            "revisions": updated.get("budgetRevisions") or [],
        }

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        _assert_my_farm_budget_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        enriched = farmer_router._enrich_json_profile(farmer)
        next_plan, next_revs, new_rev, entry = _apply_actual(enriched)
        farmer["budgetPlan"] = next_plan
        farmer["budgetRevisions"] = next_revs
        farmers[user_email] = farmer
        if farmer.get("mobile"):
            farmers[farmer["mobile"]] = farmer
        farmer_router.save_farmers(farmers)
        return {
            "status": "updated",
            "expenseEntry": entry,
            "revision": new_rev,
            "activePlan": next_plan,
            "revisions": next_revs,
        }


@router.get("/compare-revisions")
def compare_budget_revisions(
    revision_a: Optional[str] = Query(default=None),
    revision_b: Optional[str] = Query(default=None),
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Compare two saved budget revisions to inspect cost, revenue, and actual-spend changes."""
    _, _, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_budget_access(farmer, request_mode=mode, header_mode=x_app_mode)
    if farmer and not is_database_configured():
        farmer = farmer_router._enrich_json_profile(farmer)
    revs = farmer.get("budgetRevisions") if isinstance(farmer.get("budgetRevisions"), list) else []
    revs_sorted = sorted(revs, key=lambda r: str(r.get("savedAt") or ""), reverse=True)
    if len(revs_sorted) < 2:
        raise HTTPException(status_code=404, detail="At least two saved budget revisions are required for comparison.")

    if revision_a and revision_b:
        rec_a = next((r for r in revs_sorted if r.get("id") == revision_a), None)
        rec_b = next((r for r in revs_sorted if r.get("id") == revision_b), None)
        if not rec_a or not rec_b:
            raise HTTPException(status_code=404, detail="One or both specified budget revisions were not found.")
    else:
        # Compare newest (rec_b) vs previous (rec_a)
        rec_b = revs_sorted[0]
        rec_a = revs_sorted[1]

    inv_a = rec_a.get("total_farm_investment")
    inv_b = rec_b.get("total_farm_investment")
    inv_delta = round(inv_b - inv_a, 2) if inv_a is not None and inv_b is not None else None

    act_a = float(rec_a.get("actual_spent_total") or 0)
    act_b = float(rec_b.get("actual_spent_total") or 0)

    rev_a_val = (rec_a.get("total_expected_revenue") or {}).get("total")
    rev_b_val = (rec_b.get("total_expected_revenue") or {}).get("total")
    rev_delta = round(rev_b_val - rev_a_val, 2) if rev_a_val is not None and rev_b_val is not None else None

    prof_a_val = (rec_a.get("overall_estimated_profit") or {}).get("total")
    prof_b_val = (rec_b.get("overall_estimated_profit") or {}).get("total")
    prof_delta = round(prof_b_val - prof_a_val, 2) if prof_a_val is not None and prof_b_val is not None else None

    return {
        "previous_revision": {
            "id": rec_a.get("id"),
            "version": rec_a.get("version"),
            "savedAt": rec_a.get("savedAt"),
            "note": rec_a.get("note"),
            "total_farm_investment": inv_a,
            "actual_spent_total": act_a,
            "total_expected_revenue": rev_a_val,
            "overall_estimated_profit": prof_a_val,
        },
        "current_revision": {
            "id": rec_b.get("id"),
            "version": rec_b.get("version"),
            "savedAt": rec_b.get("savedAt"),
            "note": rec_b.get("note"),
            "total_farm_investment": inv_b,
            "actual_spent_total": act_b,
            "total_expected_revenue": rev_b_val,
            "overall_estimated_profit": prof_b_val,
        },
        "deltas": {
            "investment_delta": inv_delta,
            "actual_spent_delta": round(act_b - act_a, 2),
            "expected_revenue_delta": rev_delta,
            "estimated_profit_delta": prof_delta,
        },
    }
