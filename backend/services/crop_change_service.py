"""AgroTech AI — Session 4 Crop Change Impact Preview & Downstream Coordination Service.

Computes strictly read-only, non-mutating before/after comparisons and downstream impact previews
across Land Allocation, Budget Optimizer, Seasonal Planner, Harvest Planner, and Market Analysis
before a farmer explicitly approves changing an existing crop allocation.

Never fabricates market prices or guaranteed profits, and never silently deletes actual expenses,
completed tasks, or recorded harvests.
"""

from __future__ import annotations

import copy
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from services.crop_intelligence_service import (
    normalize_crop_token,
    resolve_catalog_crop,
    resolve_cost_reference,
)
from services.farmer_db import (
    ACTIVE_ALLOCATION_STATUSES,
    _TWO_DP,
    parse_acreage_decimal,
    parse_expected_harvest_date,
    parse_planting_date,
)
from services.harvest_planner_service import _parse_duration_window_days
from services.seasonal_planner_service import generate_crop_lifecycle

INSUFFICIENT_DATA_LABEL = "Insufficient data"


def _crop_matches(a: Optional[str], b: Optional[str]) -> bool:
    na = normalize_crop_token(a)
    nb = normalize_crop_token(b)
    return bool(na and nb and (na == nb or na in nb or nb in na))


def _resolve_existing_allocation(farmer: Dict[str, Any], allocation_id: str) -> Dict[str, Any]:
    allocs = farmer.get("allocations") if isinstance(farmer.get("allocations"), list) else []
    target = next((a for a in allocs if a.get("id") == allocation_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Crop allocation was not found for this farmer.")
    return target


def _estimate_harvest_from_sowing(
    sowing_iso: Optional[str],
    crop_name: str,
    catalog_crop: Optional[Dict[str, Any]],
) -> Tuple[str, str]:
    if not sowing_iso:
        return "", "unavailable"
    try:
        s_dt = date.fromisoformat(sowing_iso)
    except ValueError:
        return "", "unavailable"
    min_d, max_d, avg_d, _, prov = _parse_duration_window_days(catalog_crop)
    if avg_d is None:
        return "", "unavailable"
    est_dt = s_dt + timedelta(days=avg_d)
    return est_dt.isoformat(), ("estimate" if prov != "unavailable" else "estimate")


def _extract_budget_impact(
    farmer: Dict[str, Any],
    existing_crop_name: str,
    new_crop_name: str,
    existing_acres: Decimal,
    proposed_acres: Decimal,
    new_catalog: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    budget_plan = farmer.get("budgetPlan") if isinstance(farmer.get("budgetPlan"), dict) else None
    crops_input = (budget_plan.get("cropsInput") if budget_plan and isinstance(budget_plan.get("cropsInput"), list) else None) or []
    calc = (budget_plan.get("calculated") if budget_plan and isinstance(budget_plan.get("calculated"), dict) else None) or {}
    calc_crops = calc.get("crop_budgets") if isinstance(calc.get("crop_budgets"), list) else []

    matched_input = next((c for c in crops_input if _crop_matches(c.get("crop_name"), existing_crop_name)), None)
    matched_calc = next((c for c in calc_crops if _crop_matches(c.get("crop_name"), existing_crop_name)), None)

    existing_est_total: Optional[float] = None
    if matched_calc and matched_calc.get("total_investment") is not None:
        existing_est_total = round(float(matched_calc["total_investment"]), 2)
    elif matched_input and isinstance(matched_input.get("expenses"), dict):
        vals = [float(v) for v in matched_input["expenses"].values() if isinstance(v, (int, float)) and v >= 0]
        if vals:
            existing_est_total = round(sum(vals), 2)

    actual_entries = (
        [e for e in (matched_input.get("actual_expenses") or []) if isinstance(e, dict)]
        if matched_input and isinstance(matched_input.get("actual_expenses"), list)
        else []
    )
    actual_spent = round(sum(float(e.get("amount") or 0.0) for e in actual_entries), 2) if actual_entries else 0.0

    state_country = farmer.get("state")
    cost_ref = resolve_cost_reference(new_crop_name, new_catalog, state_country=state_country)
    per_acre_ref = cost_ref.get("per_acre")
    new_est_total: Optional[float] = (
        round(float(per_acre_ref) * float(proposed_acres), 2)
        if per_acre_ref is not None
        else None
    )

    budget_diff: Optional[float] = (
        round(new_est_total - existing_est_total, 2)
        if (new_est_total is not None and existing_est_total is not None)
        else None
    )

    return {
        "has_existing_budget_entry": bool(matched_input or matched_calc),
        "existing_estimated_budget": existing_est_total,
        "existing_budget_label": f"₹{existing_est_total:,.0f}" if existing_est_total is not None else INSUFFICIENT_DATA_LABEL,
        "existing_actual_expenses_count": len(actual_entries),
        "existing_actual_spent": actual_spent,
        "actual_expenses_preserved": True,
        "estimated_new_per_acre_cost": per_acre_ref,
        "estimated_new_crop_budget": new_est_total,
        "proposed_budget_label": (
            f"₹{new_est_total:,.0f} (est. ₹{per_acre_ref:,.0f}/ac ref)"
            if new_est_total is not None
            else INSUFFICIENT_DATA_LABEL
        ),
        "estimated_budget_difference": budget_diff,
        "cost_provenance": cost_ref.get("provenance") or "unavailable",
        "cost_source_note": cost_ref.get("note") or "",
        "impact_note": (
            f"Existing ₹{actual_spent:,.0f} in recorded actual expenses ({len(actual_entries)} entry/entries) will be preserved untouched."
            if actual_entries
            else "No actual expenses logged against this crop yet."
        ),
    }


def _extract_seasonal_impact(
    farmer: Dict[str, Any],
    allocation_id: str,
    existing_crop_name: str,
    new_crop_name: str,
    proposed_sowing: Optional[date],
    new_catalog: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    raw_seasonal = farmer.get("seasonalPlan") if isinstance(farmer.get("seasonalPlan"), dict) else {}
    all_tasks = raw_seasonal.get("tasks") if isinstance(raw_seasonal.get("tasks"), list) else []
    planners_map = raw_seasonal.get("planners") if isinstance(raw_seasonal.get("planners"), dict) else {}
    existing_planner = planners_map.get(allocation_id) if isinstance(planners_map, dict) else None

    alloc_tasks = [t for t in all_tasks if isinstance(t, dict) and t.get("allocation_id") == allocation_id]
    review_tasks = [
        {
            "id": t.get("id"),
            "title": t.get("title"),
            "status": t.get("status"),
            "recommended_date": t.get("recommended_date"),
        }
        for t in alloc_tasks
        if str(t.get("status") or "pending").lower() in ("pending", "postponed")
    ]
    completed_tasks = [t for t in alloc_tasks if str(t.get("status") or "").lower() in ("completed", "skipped")]

    crop_changed = not _crop_matches(existing_crop_name, new_crop_name)
    new_lifecycle_stages: List[Dict[str, Any]] = []
    new_duration_label = (new_catalog or {}).get("duration") or INSUFFICIENT_DATA_LABEL
    if proposed_sowing is not None:
        stages, _, dur_lbl = generate_crop_lifecycle(new_crop_name, proposed_sowing, catalog_crop=new_catalog)
        new_lifecycle_stages = stages
        new_duration_label = dur_lbl

    return {
        "has_existing_planner": bool(existing_planner or alloc_tasks),
        "existing_tasks_total": len(alloc_tasks),
        "tasks_requiring_review_count": len(review_tasks),
        "tasks_requiring_review": review_tasks[:10],
        "completed_tasks_preserved_count": len(completed_tasks),
        "new_crop_duration": new_duration_label,
        "new_lifecycle_stages_count": len(new_lifecycle_stages),
        "new_tasks_required_estimate": (
            f"{len(new_lifecycle_stages)} growth-stage milestones will apply after regenerating {new_crop_name} tasks."
            if new_lifecycle_stages
            else (f"Set a sowing date for {new_crop_name} to compute new schedule dates." if proposed_sowing is None else INSUFFICIENT_DATA_LABEL)
        ),
        "schedule_note": (
            f"{len(review_tasks)} pending {existing_crop_name} task(s) will be flagged for review rather than silently deleted."
            if crop_changed and review_tasks
            else (
                "Existing schedule dates can be recalculated after approval without deleting completed work."
                if alloc_tasks
                else "No existing seasonal planner tasks affected."
            )
        ),
    }


def _extract_harvest_impact(
    farmer: Dict[str, Any],
    alloc: Dict[str, Any],
    allocation_id: str,
    existing_crop_name: str,
    new_crop_name: str,
    proposed_sowing_iso: str,
    explicit_proposed_harvest_iso: str,
    new_catalog: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    existing_harvest_date = str(alloc.get("expectedHarvestDate") or "").strip()
    if not existing_harvest_date and alloc.get("sowingDate"):
        existing_cat = resolve_catalog_crop(existing_crop_name)
        existing_harvest_date, _ = _estimate_harvest_from_sowing(alloc.get("sowingDate"), existing_crop_name, existing_cat)

    proposed_harvest_date = explicit_proposed_harvest_iso
    proposed_harvest_source = "farmer_entered" if explicit_proposed_harvest_iso else "unavailable"
    if not proposed_harvest_date and proposed_sowing_iso:
        est_iso, prov = _estimate_harvest_from_sowing(proposed_sowing_iso, new_crop_name, new_catalog)
        if est_iso:
            proposed_harvest_date = est_iso
            proposed_harvest_source = prov

    harvest_data = farmer.get("harvestData") if isinstance(farmer.get("harvestData"), dict) else {}
    records = harvest_data.get("records") if isinstance(harvest_data.get("records"), list) else []
    linked_records = [r for r in records if isinstance(r, dict) and r.get("allocation_id") == allocation_id]
    total_logged_q = round(sum(float(r.get("actual_quantity_quintals") or 0.0) for r in linked_records), 3) if linked_records else 0.0

    readiness_note = (
        f"Expected harvest shifts from {existing_harvest_date or INSUFFICIENT_DATA_LABEL} to {proposed_harvest_date or INSUFFICIENT_DATA_LABEL}."
        if existing_harvest_date != proposed_harvest_date
        else (f"Expected harvest remains {proposed_harvest_date}." if proposed_harvest_date else "Set a sowing date or expected harvest date to estimate harvest readiness.")
    )

    return {
        "existing_expected_harvest_date": existing_harvest_date or INSUFFICIENT_DATA_LABEL,
        "proposed_expected_harvest_date": proposed_harvest_date or INSUFFICIENT_DATA_LABEL,
        "proposed_harvest_provenance": proposed_harvest_source,
        "readiness_impact_note": readiness_note,
        "existing_harvest_records_count": len(linked_records),
        "existing_harvest_total_quintals": total_logged_q,
        "harvest_records_preserved": True,
    }


def _extract_market_impact(
    farmer: Dict[str, Any],
    existing_crop_name: str,
    new_crop_name: str,
    proposed_harvest_date: str,
) -> Dict[str, Any]:
    watchlist = farmer.get("marketWatchlist") if isinstance(farmer.get("marketWatchlist"), list) else []
    old_watch = [w for w in watchlist if isinstance(w, dict) and _crop_matches(w.get("commodity"), existing_crop_name)]
    new_watch = [w for w in watchlist if isinstance(w, dict) and _crop_matches(w.get("commodity"), new_crop_name)]
    crop_changed = not _crop_matches(existing_crop_name, new_crop_name)

    return {
        "existing_crop_watchlist_count": len(old_watch),
        "new_crop_in_watchlist": len(new_watch) > 0,
        "needs_market_tracking": crop_changed and len(new_watch) == 0,
        "selling_schedule_note": (
            f"Target selling window aligns with proposed harvest ({proposed_harvest_date}). Live mandi quotes must be checked separately — prices are not predicted."
            if proposed_harvest_date and proposed_harvest_date != INSUFFICIENT_DATA_LABEL
            else "Selling schedule depends on sowing/harvest timing. Live mandi prices are not fabricated."
        ),
        "watchlist_action_hint": (
            f"Add {new_crop_name} to your Market Watchlist after approval to monitor mandi rates."
            if crop_changed and not new_watch
            else f"{new_crop_name} already has watchlist tracking." if new_watch else "No watchlist change required."
        ),
    }


def build_crop_change_impact_preview(
    farmer: Dict[str, Any],
    *,
    allocation_id: str,
    new_crop_name: str,
    proposed_acres: Optional[float] = None,
    proposed_sowing_date: Optional[str] = None,
    proposed_expected_harvest_date: Optional[str] = None,
    plot_id: Optional[str] = None,
    season: Optional[str] = None,
    reason: Optional[str] = None,
) -> Dict[str, Any]:
    """Build complete, strictly read-only Session 4 crop change impact preview."""
    alloc = _resolve_existing_allocation(farmer, allocation_id)
    existing_crop_name = str(alloc.get("cropName") or "").strip()
    new_crop_clean = str(new_crop_name or "").strip()[:100]
    if not new_crop_clean:
        raise HTTPException(status_code=422, detail="Proposed new crop name is required.")

    existing_acres_dec = Decimal(str(alloc.get("allocatedAcres") or 0)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    proposed_acres_dec = (
        parse_acreage_decimal(proposed_acres, allow_zero=False)
        if proposed_acres is not None
        else existing_acres_dec
    )
    assert proposed_acres_dec is not None

    existing_sowing_iso = str(alloc.get("sowingDate") or alloc.get("plantingDate") or "").strip()
    if proposed_sowing_date is not None:
        s_dt = parse_planting_date(proposed_sowing_date)
        proposed_sowing_iso = s_dt.isoformat() if s_dt else ""
    else:
        s_dt = parse_planting_date(existing_sowing_iso) if existing_sowing_iso else None
        proposed_sowing_iso = existing_sowing_iso

    explicit_harvest_iso = ""
    if proposed_expected_harvest_date is not None:
        h_dt = parse_expected_harvest_date(proposed_expected_harvest_date)
        if s_dt and h_dt and h_dt < s_dt:
            raise HTTPException(
                status_code=422,
                detail="Proposed expected harvest date cannot be earlier than the proposed sowing date.",
            )
        explicit_harvest_iso = h_dt.isoformat() if h_dt else ""

    target_plot_id = str(plot_id if plot_id is not None else (alloc.get("plotId") or "")).strip()
    plots = farmer.get("plots") if isinstance(farmer.get("plots"), list) else []
    target_plot = next((p for p in plots if p.get("id") == target_plot_id), None) if target_plot_id else None
    if target_plot_id and not target_plot:
        raise HTTPException(status_code=404, detail="Selected farm plot was not found for this farmer.")

    # Land accounting validation using exact Decimal cultivable - other active/planned allocations
    allocs = farmer.get("allocations") if isinstance(farmer.get("allocations"), list) else []
    other_active_allocs = [
        a for a in allocs
        if a.get("id") != allocation_id and str(a.get("cropStatus") or "").lower() in ACTIVE_ALLOCATION_STATUSES
    ]
    other_allocated_dec = sum(
        (Decimal(str(a.get("allocatedAcres") or 0)) for a in other_active_allocs),
        Decimal("0.00"),
    ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)

    total_acres = farmer.get("totalFarmAcres")
    cult_raw = farmer.get("cultivableAcres") if farmer.get("cultivableAcres") is not None else total_acres
    non_cult_raw = farmer.get("nonCultivableAcres") if farmer.get("nonCultivableAcres") is not None else 0.0
    cult_dec = Decimal(str(cult_raw)).quantize(_TWO_DP, rounding=ROUND_HALF_UP) if cult_raw is not None else None
    non_cult_dec = Decimal(str(non_cult_raw)).quantize(_TWO_DP, rounding=ROUND_HALF_UP) if cult_raw is not None else None

    target_status = str(alloc.get("cropStatus") or "active").lower()
    counts_in_land = target_status in ACTIVE_ALLOCATION_STATUSES

    validation_errors: List[str] = []
    if cult_dec is not None:
        remaining_before_dec = max(
            Decimal("0.00"),
            cult_dec - (other_allocated_dec + (existing_acres_dec if counts_in_land else Decimal("0.00"))),
        ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        next_occupied_dec = other_allocated_dec + (proposed_acres_dec if counts_in_land else Decimal("0.00"))
        remaining_after_dec = (cult_dec - next_occupied_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        if counts_in_land and next_occupied_dec > cult_dec:
            max_allowed = max(Decimal("0.00"), cult_dec - other_allocated_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            validation_errors.append(
                f"Proposed acreage ({proposed_acres_dec} acres) exceeds remaining cultivable land ({max_allowed} acres available for this slot)."
            )
    else:
        remaining_before_dec = None
        remaining_after_dec = None
        if counts_in_land:
            validation_errors.append("Set your cultivable farm acreage in Farm Profile before approving land allocations.")

    plot_remaining_after: Optional[float] = None
    if target_plot is not None and counts_in_land:
        plot_cap = Decimal(str(target_plot.get("acres") or 0)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        plot_other = sum(
            (Decimal(str(a.get("allocatedAcres") or 0)) for a in other_active_allocs if a.get("plotId") == target_plot_id),
            Decimal("0.00"),
        ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        plot_remaining_after = float((plot_cap - plot_other - proposed_acres_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP))
        if plot_other + proposed_acres_dec > plot_cap:
            avail_p = max(Decimal("0.00"), plot_cap - plot_other).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            validation_errors.append(
                f"Proposed acreage ({proposed_acres_dec} acres) exceeds capacity on plot '{target_plot.get('plotName')}' ({avail_p} acres available)."
            )

    new_catalog = resolve_catalog_crop(new_crop_clean)
    budget_impact = _extract_budget_impact(
        farmer,
        existing_crop_name,
        new_crop_clean,
        existing_acres_dec,
        proposed_acres_dec,
        new_catalog,
    )
    seasonal_impact = _extract_seasonal_impact(
        farmer,
        allocation_id,
        existing_crop_name,
        new_crop_clean,
        s_dt,
        new_catalog,
    )
    harvest_impact = _extract_harvest_impact(
        farmer,
        alloc,
        allocation_id,
        existing_crop_name,
        new_crop_clean,
        proposed_sowing_iso,
        explicit_harvest_iso,
        new_catalog,
    )
    market_impact = _extract_market_impact(
        farmer,
        existing_crop_name,
        new_crop_clean,
        harvest_impact["proposed_expected_harvest_date"],
    )

    land_impact = {
        "existing_allocated_acres": float(existing_acres_dec),
        "proposed_acres": float(proposed_acres_dec),
        "acreage_delta": float((proposed_acres_dec - existing_acres_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)),
        "cultivable_acres": float(cult_dec) if cult_dec is not None else None,
        "non_cultivable_acres": float(non_cult_dec) if non_cult_dec is not None else None,
        "remaining_cultivable_before": float(remaining_before_dec) if remaining_before_dec is not None else None,
        "remaining_cultivable_after": float(remaining_after_dec) if remaining_after_dec is not None else None,
        "plot_id": target_plot_id or None,
        "plot_name": target_plot.get("plotName") if target_plot else (alloc.get("plotName") or None),
        "plot_remaining_after": plot_remaining_after,
        "is_valid": len(validation_errors) == 0,
        "validation_errors": validation_errors,
    }

    comparison_rows = [
        {"field": "Crop", "existing": existing_crop_name, "proposed": new_crop_clean},
        {"field": "Acreage", "existing": f"{existing_acres_dec:.2f} acres", "proposed": f"{proposed_acres_dec:.2f} acres"},
        {"field": "Sowing date", "existing": existing_sowing_iso or INSUFFICIENT_DATA_LABEL, "proposed": proposed_sowing_iso or INSUFFICIENT_DATA_LABEL},
        {"field": "Expected harvest", "existing": harvest_impact["existing_expected_harvest_date"], "proposed": harvest_impact["proposed_expected_harvest_date"]},
        {"field": "Budget", "existing": budget_impact["existing_budget_label"], "proposed": budget_impact["proposed_budget_label"]},
    ]

    return {
        "allocation_id": allocation_id,
        "existing_crop": existing_crop_name,
        "new_crop": new_crop_clean,
        "new_crop_id": (new_catalog or {}).get("id") or normalize_crop_token(new_crop_clean).replace(" ", "_"),
        "proposed_acres": float(proposed_acres_dec),
        "proposed_sowing_date": proposed_sowing_iso,
        "proposed_expected_harvest_date": (
            "" if harvest_impact["proposed_expected_harvest_date"] == INSUFFICIENT_DATA_LABEL
            else harvest_impact["proposed_expected_harvest_date"]
        ),
        "plot_id": target_plot_id or "",
        "season": str(season or alloc.get("season") or farmer.get("season") or "").strip(),
        "reason": str(reason or "").strip()[:400],
        "can_approve": len(validation_errors) == 0,
        "comparison_rows": comparison_rows,
        "land_impact": land_impact,
        "budget_impact": budget_impact,
        "seasonal_impact": seasonal_impact,
        "harvest_impact": harvest_impact,
        "market_impact": market_impact,
        "non_destructive_guarantees": [
            "Generating or editing a preview never changes official farm records.",
            "Recorded actual expenses, harvest rounds, and completed tasks are preserved across approved crop changes.",
            "Pending seasonal tasks for the old crop are flagged for review rather than silently deleted.",
        ],
    }


def apply_approved_crop_change_to_downstream_state(
    farmer: Dict[str, Any],
    *,
    allocation_id: str,
    proposal: Dict[str, Any],
    updated_allocation: Dict[str, Any],
    now_iso: str,
) -> Dict[str, Any]:
    """
    Produce updated downstream farm-plan payloads without destroying historical
    actual expenses, completed seasonal tasks, or harvest records.
    """
    existing_crop = str(proposal.get("existing_crop") or "").strip()
    new_crop = str(updated_allocation.get("cropName") or proposal.get("new_crop") or "").strip()
    proposed_acres = float(updated_allocation.get("allocatedAcres") or proposal.get("proposed_acres") or 0)
    proposed_harvest_iso = str(
        updated_allocation.get("expectedHarvestDate") or proposal.get("proposed_expected_harvest_date") or ""
    ).strip()
    proposal_id = str(proposal.get("id") or "").strip()

    # 1. Seasonal Plan: flag pending tasks for review; preserve completed/skipped tasks
    seasonal_plan = copy.deepcopy(farmer.get("seasonalPlan")) if isinstance(farmer.get("seasonalPlan"), dict) else None
    flagged_tasks_count = 0
    if isinstance(seasonal_plan, dict):
        tasks = seasonal_plan.get("tasks")
        if isinstance(tasks, list):
            for task in tasks:
                if not isinstance(task, dict):
                    continue
                t_alloc_id = str(task.get("allocation_id") or "").strip()
                t_crop = str(task.get("crop_name") or task.get("crop") or "").strip()
                matches_alloc = t_alloc_id == allocation_id or (not t_alloc_id and _crop_matches(t_crop, existing_crop))
                if not matches_alloc:
                    continue
                status_lower = str(task.get("status") or "").strip().lower()
                if status_lower in ("pending", "postponed", "scheduled", "todo", "needs_review"):
                    task["status"] = "needs_review"
                    task["review_reason"] = (
                        f"Allocation changed from {existing_crop} to {new_crop} ({proposal_id})."
                    )
                    task["updated_at"] = now_iso
                    flagged_tasks_count += 1
        planners = seasonal_plan.get("planners")
        if isinstance(planners, dict) and allocation_id in planners and isinstance(planners[allocation_id], dict):
            planners[allocation_id]["review_required"] = True
            planners[allocation_id]["previous_crop_name"] = existing_crop
            planners[allocation_id]["pending_crop_change_to"] = new_crop
            planners[allocation_id]["change_proposal_id"] = proposal_id
            planners[allocation_id]["updated_at"] = now_iso
        notices = seasonal_plan.get("cropChangeNotices")
        if not isinstance(notices, list):
            notices = []
        notices.insert(0, {
            "proposal_id": proposal_id,
            "allocation_id": allocation_id,
            "from_crop": existing_crop,
            "to_crop": new_crop,
            "flagged_pending_tasks": flagged_tasks_count,
            "approved_at": now_iso,
        })
        seasonal_plan["cropChangeNotices"] = notices[:25]

    # 2. Budget Plan: keep all recorded actual_expenses untouched; mark review notices
    budget_plan = copy.deepcopy(farmer.get("budgetPlan")) if isinstance(farmer.get("budgetPlan"), dict) else None
    if isinstance(budget_plan, dict):
        crops_input = budget_plan.get("cropsInput")
        if isinstance(crops_input, list):
            for entry in crops_input:
                if not isinstance(entry, dict):
                    continue
                c_name = str(entry.get("crop_name") or entry.get("cropName") or "").strip()
                if _crop_matches(c_name, existing_crop):
                    entry["review_required"] = True
                    entry["review_note"] = (
                        f"Crop allocation updated from {existing_crop} to {new_crop} "
                        f"({proposed_acres:.2f} acres); recorded actual expenses preserved."
                    )
        notices = budget_plan.get("cropChangeNotices")
        if not isinstance(notices, list):
            notices = []
        notices.insert(0, {
            "proposal_id": proposal_id,
            "allocation_id": allocation_id,
            "from_crop": existing_crop,
            "to_crop": new_crop,
            "proposed_acres": proposed_acres,
            "approved_at": now_iso,
        })
        budget_plan["cropChangeNotices"] = notices[:25]

    # 3. Harvest Data: preserve all harvest records; mark planner for date/crop review
    harvest_data = copy.deepcopy(farmer.get("harvestData")) if isinstance(farmer.get("harvestData"), dict) else None
    if isinstance(harvest_data, dict):
        planners = harvest_data.get("planners")
        if isinstance(planners, dict) and allocation_id in planners and isinstance(planners[allocation_id], dict):
            planners[allocation_id]["review_required"] = True
            planners[allocation_id]["previous_crop_name"] = existing_crop
            planners[allocation_id]["pending_crop_change_to"] = new_crop
            if proposed_harvest_iso:
                planners[allocation_id]["expected_harvest_date"] = proposed_harvest_iso
            planners[allocation_id]["updated_at"] = now_iso
        notices = harvest_data.get("cropChangeNotices")
        if not isinstance(notices, list):
            notices = []
        notices.insert(0, {
            "proposal_id": proposal_id,
            "allocation_id": allocation_id,
            "from_crop": existing_crop,
            "to_crop": new_crop,
            "proposed_expected_harvest_date": proposed_harvest_iso or None,
            "approved_at": now_iso,
        })
        harvest_data["cropChangeNotices"] = notices[:25]

    return {
        "seasonalPlan": seasonal_plan,
        "budgetPlan": budget_plan,
        "harvestData": harvest_data,
        "flagged_tasks_count": flagged_tasks_count,
    }
