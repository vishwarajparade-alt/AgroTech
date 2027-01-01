"""AgroTech AI — Session 13 Unified Change Proposals & Approval Audit Governance Service.

Provides a single unified proposal lifecycle (`draft`, `pending`, `approved`, `rejected`,
`cancelled`, `needs_review`, `applied`) and append-only sanitized audit trail across:
- `crop_change` (Session 4)
- `budget_revision` (Session 5)
- `seasonal_adjustment` (Session 6)
- `harvest_correction` (Session 8)

Key invariants:
- Approval (`approved`) NEVER auto-applies changes to official farm state.
- Application (`applied`) must be explicitly executed after approval and revalidates
  live farm state against `baseline_state_hash` to block stale-state overwrites (`409`).
- Failed applications preserve official farm records unchanged and append sanitized
  `application_failed` / `proposal_marked_for_review` audit events.
- Audit logs are append-only via application code and redact sensitive PII/secrets.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from services.budget_optimizer_service import calculate_multi_crop_budget
from services.crop_change_service import (
    apply_approved_crop_change_to_downstream_state,
    build_crop_change_impact_preview,
)
from services.farm_knowledge_service import _redact_pii
from services.farmer_db import parse_acreage_decimal
from services.harvest_planner_service import build_actual_harvest_entry, validate_positive_finite
from services.seasonal_planner_service import parse_strict_iso_date, recalculate_allocation_tasks

PROPOSAL_TYPES = {
    "crop_change",
    "budget_revision",
    "seasonal_adjustment",
    "harvest_correction",
}

PROPOSAL_STATUSES = {
    "draft",
    "pending",
    "approved",
    "rejected",
    "cancelled",
    "needs_review",
    "applied",
}

AUDIT_ACTIONS = {
    "proposal_created",
    "proposal_edited",
    "proposal_submitted",
    "proposal_approved",
    "proposal_rejected",
    "proposal_cancelled",
    "proposal_applied",
    "application_failed",
    "proposal_marked_for_review",
}

ALLOWED_TRANSITIONS: Dict[str, set[str]] = {
    "draft": {"pending", "cancelled", "needs_review"},
    "pending": {"approved", "rejected", "cancelled", "needs_review"},
    "needs_review": {"pending", "approved", "rejected", "cancelled"},
    "approved": {"applied", "cancelled", "needs_review"},
    "rejected": set(),
    "cancelled": set(),
    "applied": set(),
}

MAX_UNIFIED_PROPOSALS = 100
MAX_AUDIT_EVENTS = 500


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sanitize_audit_text(text: Optional[str], max_len: int = 320) -> str:
    raw = " ".join(str(text or "").split()).strip()
    if not raw:
        return ""
    cleaned = _redact_pii(raw)
    # Strip any accidental Bearer tokens or sk-/AIza secrets
    cleaned = re.sub(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", "Bearer [redacted]", cleaned, flags=re.I)
    cleaned = re.sub(r"\b(?:AIza[0-9A-Za-z\-_]{12,}|sk-[A-Za-z0-9]{12,}|hf_[A-Za-z0-9]{12,})\b", "[redacted-secret]", cleaned)
    return cleaned[:max_len]


def safe_farmer_actor(user_email: str, farmer: Optional[Dict[str, Any]] = None) -> str:
    fid = str((farmer or {}).get("id") or "").strip()
    if fid:
        return f"farmer:{fid[:40]}"
    digest = hashlib.sha256(user_email.strip().lower().encode("utf-8")).hexdigest()[:12]
    return f"farmer:{digest}"


def safe_admin_actor(reviewer_label: Optional[str] = "admin") -> str:
    clean = re.sub(r"[^a-zA-Z0-9._\-]", "", str(reviewer_label or "admin").strip())[:40]
    return f"admin:{clean or 'admin'}"


def build_audit_event(
    *,
    proposal_id: str,
    proposal_type: str,
    action: str,
    status_before: Optional[str],
    status_after: str,
    actor: str,
    version: int,
    summary: str,
) -> Dict[str, Any]:
    if action not in AUDIT_ACTIONS:
        raise ValueError(f"Invalid audit action '{action}'.")
    return {
        "id": f"paud_{uuid.uuid4().hex[:12]}",
        "proposal_id": str(proposal_id),
        "proposal_type": str(proposal_type),
        "action": action,
        "status_before": status_before,
        "status_after": status_after,
        "actor": sanitize_audit_text(actor, max_len=64),
        "version": int(version),
        "timestamp": _now_iso(),
        "summary": sanitize_audit_text(summary, max_len=360),
    }


def append_audit_event(
    farmer: Dict[str, Any],
    event: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Append-only helper returning newest-first list capped safely without deleting recent trail."""
    existing = farmer.get("proposalAuditLog")
    log_list = [dict(e) for e in existing if isinstance(e, dict)] if isinstance(existing, list) else []
    log_list.insert(0, event)
    return log_list[:MAX_AUDIT_EVENTS]


def _stable_digest(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:24]


def _find_allocation(farmer: Dict[str, Any], allocation_id: str) -> Dict[str, Any]:
    allocs = farmer.get("allocations") if isinstance(farmer.get("allocations"), list) else []
    target = next((a for a in allocs if isinstance(a, dict) and a.get("id") == allocation_id), None)
    if not target:
        raise HTTPException(status_code=404, detail=f"Crop allocation '{allocation_id}' was not found on your farm.")
    return target


def _validate_budget_land_bounds(farmer: Dict[str, Any], crops_list: List[Dict[str, Any]]) -> None:
    if not crops_list:
        raise HTTPException(status_code=422, detail="At least one crop budget item is required.")
    total_dec = parse_acreage_decimal(
        farmer.get("totalFarmAcres") if farmer.get("totalFarmAcres") is not None else farmer.get("farmArea"),
        allow_zero=True,
    )
    cult_dec = parse_acreage_decimal(farmer.get("cultivableAcres"), allow_zero=True)
    effective_cap = cult_dec if cult_dec is not None else total_dec

    total_planned = Decimal("0.00")
    for idx, c in enumerate(crops_list):
        acres_val = c.get("acres")
        ac_dec = parse_acreage_decimal(acres_val, allow_zero=False)
        if ac_dec is None or ac_dec <= Decimal("0.00"):
            raise HTTPException(status_code=422, detail=f"Crop budget item #{idx + 1} must specify positive acres.")
        total_planned += ac_dec
    if effective_cap is not None and effective_cap > Decimal("0.00") and total_planned > effective_cap:
        raise HTTPException(
            status_code=422,
            detail=f"Proposed budgeted area ({total_planned} acres) exceeds available farm land ({effective_cap} acres).",
        )


def _merge_budget_actuals_safe(existing_plan: Dict[str, Any], next_crops: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    old_crops = existing_plan.get("cropsInput") if isinstance(existing_plan.get("cropsInput"), list) else []
    old_archive = existing_plan.get("historicalActualExpensesArchive") if isinstance(existing_plan.get("historicalActualExpensesArchive"), list) else []
    by_name: Dict[str, Dict[str, Any]] = {}
    for item in old_crops:
        if isinstance(item, dict) and item.get("crop_name"):
            by_name[str(item["crop_name"]).strip().casefold()] = item

    matched_keys = set()
    merged = []
    for c in next_crops:
        row = copy.deepcopy(c)
        key = str(row.get("crop_name") or "").strip().casefold()
        old = by_name.get(key)
        if old:
            matched_keys.add(key)
            existing_act = [copy.deepcopy(a) for a in (old.get("actual_expenses") or []) if isinstance(a, dict)]
            if existing_act and not row.get("actual_expenses"):
                row["actual_expenses"] = existing_act
        merged.append(row)

    next_archive = [copy.deepcopy(a) for a in old_archive if isinstance(a, dict)]
    for k, old_item in by_name.items():
        if k not in matched_keys and old_item.get("actual_expenses"):
            next_archive.insert(0, {
                "crop_name": old_item.get("crop_name"),
                "preserved_at": _now_iso(),
                "actual_expenses": copy.deepcopy(old_item["actual_expenses"]),
            })
    return merged, next_archive[:40]


def compute_proposal_preview_and_baseline(
    farmer: Dict[str, Any],
    *,
    proposal_type: str,
    reference_id: str,
    proposed_changes: Dict[str, Any],
    reason: str = "",
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any], str]:
    """
    Validate proposed changes and build `(original_state, normalized_changes, impact_summary, baseline_state_hash)`.
    Read-only: never mutates `farmer`.
    """
    if proposal_type not in PROPOSAL_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported proposal type '{proposal_type}'. Allowed: {sorted(PROPOSAL_TYPES)}.",
        )

    changes = copy.deepcopy(proposed_changes or {})

    if proposal_type == "crop_change":
        alloc_id = str(reference_id or changes.get("allocation_id") or "").strip()
        if not alloc_id:
            raise HTTPException(status_code=422, detail="reference_id (allocation_id) is required for crop_change proposals.")
        target = _find_allocation(farmer, alloc_id)
        preview = build_crop_change_impact_preview(
            farmer,
            allocation_id=alloc_id,
            new_crop_name=str(changes.get("new_crop") or ""),
            proposed_acres=changes.get("proposed_acres"),
            proposed_sowing_date=changes.get("proposed_sowing_date"),
            proposed_expected_harvest_date=changes.get("proposed_expected_harvest_date"),
            plot_id=changes.get("plot_id"),
            season=changes.get("season"),
            reason=reason or str(changes.get("reason") or ""),
        )
        original_state = {
            "allocation_id": alloc_id,
            "cropName": target.get("cropName"),
            "allocatedAcres": target.get("allocatedAcres"),
            "plotId": target.get("plotId"),
            "season": target.get("season"),
            "plantingDate": target.get("plantingDate") or target.get("sowingDate"),
            "expectedHarvestDate": target.get("expectedHarvestDate"),
            "updatedAt": target.get("updatedAt"),
        }
        normalized = {
            "allocation_id": alloc_id,
            "new_crop": preview["new_crop"],
            "proposed_acres": preview["proposed_acres"],
            "proposed_sowing_date": preview["proposed_sowing_date"],
            "proposed_expected_harvest_date": preview["proposed_expected_harvest_date"],
            "plot_id": preview["plot_id"],
            "season": preview["season"],
        }
        impact_summary = {
            "can_apply_currently": bool(preview.get("can_approve")),
            "land_impact": preview.get("land_impact"),
            "budget_impact": preview.get("budget_impact"),
            "seasonal_impact": preview.get("seasonal_impact"),
            "harvest_impact": preview.get("harvest_impact"),
            "warnings": preview.get("warnings") or [],
            "headline": f"Change {preview['existing_crop']} -> {preview['new_crop']} ({preview['proposed_acres']} acres)",
        }
        return original_state, normalized, impact_summary, _stable_digest(original_state)

    if proposal_type == "budget_revision":
        crops = changes.get("crops")
        if not isinstance(crops, list) or not crops:
            raise HTTPException(status_code=422, detail="proposed_changes.crops must be a non-empty list for budget_revision.")
        shared_exp = changes.get("shared_expenses") if isinstance(changes.get("shared_expenses"), list) else []
        avail_budget = changes.get("available_budget")
        if avail_budget is not None:
            avail_budget = validate_positive_finite(avail_budget, "available_budget", allow_zero=False)
        _validate_budget_land_bounds(farmer, crops)

        existing_plan = farmer.get("budgetPlan") if isinstance(farmer.get("budgetPlan"), dict) else {}
        merged_crops, archive = _merge_budget_actuals_safe(existing_plan, crops)
        calc = calculate_multi_crop_budget(
            merged_crops,
            shared_expenses=shared_exp,
            state_country=farmer.get("state"),
            plots=farmer.get("plots") or [],
            available_budget=avail_budget,
        )
        prev_calc = existing_plan.get("calculated") if isinstance(existing_plan.get("calculated"), dict) else {}
        prev_total = prev_calc.get("total_farm_investment")
        next_total = calc.get("total_farm_investment")
        original_state = {
            "activeRevisionId": existing_plan.get("activeRevisionId") or "none",
            "version": existing_plan.get("version") or 0,
            "savedAt": existing_plan.get("savedAt") or "",
            "total_farm_investment": prev_total,
            "actual_spent_total": prev_calc.get("actual_spent_total", 0.0),
        }
        normalized = {
            "crops": crops,
            "shared_expenses": shared_exp,
            "available_budget": avail_budget,
            "revision_note": sanitize_audit_text(changes.get("revision_note") or reason or "Proposed budget revision", 240),
        }
        delta = round(float(next_total or 0) - float(prev_total or 0), 2) if prev_total is not None and next_total is not None else None
        impact_summary = {
            "can_apply_currently": True,
            "before_total_investment": prev_total,
            "proposed_total_investment": next_total,
            "investment_delta": delta,
            "preserved_actual_spent": calc.get("actual_spent_total", 0.0),
            "archived_crop_actuals_count": len(archive),
            "headline": f"Budget revision: proposed total ₹{next_total or 0:,.2f} (all recorded actual expenses preserved)",
        }
        return original_state, normalized, impact_summary, _stable_digest(original_state)

    if proposal_type == "seasonal_adjustment":
        alloc_id = str(reference_id or changes.get("allocation_id") or "").strip()
        if not alloc_id:
            raise HTTPException(status_code=422, detail="reference_id (allocation_id) is required for seasonal_adjustment.")
        alloc = _find_allocation(farmer, alloc_id)
        sow_str = str(changes.get("sowing_date") or "").strip()
        if not sow_str:
            raise HTTPException(status_code=422, detail="proposed_changes.sowing_date is required for seasonal_adjustment.")
        sowing_dt = parse_strict_iso_date(sow_str, field_name="sowing_date")
        exp_hd = str(changes.get("expected_harvest_date") or alloc.get("expectedHarvestDate") or "").strip() or None
        if exp_hd:
            hd_dt = parse_strict_iso_date(exp_hd, field_name="expected_harvest_date")
            if hd_dt <= sowing_dt:
                raise HTTPException(status_code=422, detail="expected_harvest_date must be after sowing_date.")

        sp = farmer.get("seasonalPlan") if isinstance(farmer.get("seasonalPlan"), dict) else {}
        planners = sp.get("planners") if isinstance(sp.get("planners"), dict) else {}
        cur_planner = planners.get(alloc_id) if isinstance(planners.get(alloc_id), dict) else {}
        tasks = sp.get("tasks") if isinstance(sp.get("tasks"), list) else []
        alloc_tasks = [t for t in tasks if isinstance(t, dict) and t.get("allocation_id") == alloc_id]
        preserved_completed = sum(1 for t in alloc_tasks if t.get("status") == "completed")
        preserved_skipped = sum(1 for t in alloc_tasks if t.get("status") == "skipped")

        original_state = {
            "allocation_id": alloc_id,
            "sowing_date": cur_planner.get("sowing_date") or alloc.get("plantingDate") or alloc.get("sowingDate"),
            "expected_harvest_date": cur_planner.get("expected_harvest_date") or alloc.get("expectedHarvestDate"),
            "updated_at": cur_planner.get("updated_at") or "",
            "task_count": len(alloc_tasks),
        }
        normalized = {
            "allocation_id": alloc_id,
            "sowing_date": sowing_dt.isoformat(),
            "expected_harvest_date": exp_hd,
            "current_growth_stage": str(changes.get("current_growth_stage") or "").strip()[:100] or None,
            "irrigation_method": str(changes.get("irrigation_method") or "").strip()[:160] or None,
        }
        impact_summary = {
            "can_apply_currently": True,
            "preserved_completed_tasks": preserved_completed,
            "preserved_skipped_tasks": preserved_skipped,
            "affected_open_tasks": max(0, len(alloc_tasks) - preserved_completed - preserved_skipped),
            "headline": f"Adjust {alloc.get('cropName', 'Crop')} schedule to sowing {sowing_dt.isoformat()}",
        }
        return original_state, normalized, impact_summary, _stable_digest(original_state)

    # harvest_correction
    record_id = str(reference_id or changes.get("record_id") or "").strip()
    if not record_id:
        raise HTTPException(status_code=422, detail="reference_id (harvest record_id) is required for harvest_correction.")
    hdata = farmer.get("harvestData") if isinstance(farmer.get("harvestData"), dict) else {}
    records = hdata.get("records") if isinstance(hdata.get("records"), list) else []
    rec = next((r for r in records if isinstance(r, dict) and r.get("id") == record_id), None)
    if not rec:
        raise HTTPException(status_code=404, detail=f"Harvest record '{record_id}' was not found on your farm.")

    alloc = _find_allocation(farmer, str(rec.get("allocation_id") or ""))
    next_hd = str(changes.get("harvest_date") or rec.get("harvest_date") or "")
    next_qty = changes.get("actual_quantity") if changes.get("actual_quantity") is not None else rec.get("actual_quantity")
    next_unit = changes.get("quantity_unit") or rec.get("quantity_unit") or "quintals"
    next_grade = changes.get("quality_grade") or rec.get("quality_grade") or "Standard / Fair"
    next_dmg = changes.get("damaged_quantity") if changes.get("damaged_quantity") is not None else rec.get("damaged_quantity", 0.0)
    next_wst = changes.get("wastage_quantity") if changes.get("wastage_quantity") is not None else rec.get("wastage_quantity", 0.0)
    next_sto = changes.get("storage_quantity") if changes.get("storage_quantity") is not None else rec.get("storage_quantity", 0.0)
    next_sld = changes.get("sold_quantity") if changes.get("sold_quantity") is not None else rec.get("sold_quantity", 0.0)
    next_round = int(changes.get("round_number") if changes.get("round_number") is not None else (rec.get("round_number") or 1))
    next_notes = changes.get("notes") if changes.get("notes") is not None else rec.get("notes", "")

    # Validate candidate harvest entry non-destructively
    candidate_entry = build_actual_harvest_entry(
        allocation=alloc,
        farmer_plots=farmer.get("plots") or [],
        harvest_date=next_hd,
        actual_quantity=next_qty,
        quantity_unit=next_unit,
        quality_grade=next_grade,
        damaged_quantity=next_dmg,
        wastage_quantity=next_wst,
        storage_quantity=next_sto,
        sold_quantity=next_sld,
        round_number=next_round,
        notes=str(next_notes or ""),
        existing_records=records,
        farmer_id=str(farmer.get("id") or "") or None,
        plot_id=rec.get("plot_id"),
        editing_record_id=record_id,
    )
    original_state = {
        "record_id": record_id,
        "allocation_id": rec.get("allocation_id"),
        "crop_name": rec.get("crop_name"),
        "harvest_date": rec.get("harvest_date"),
        "actual_quantity": rec.get("actual_quantity"),
        "quantity_unit": rec.get("quantity_unit"),
        "quality_grade": rec.get("quality_grade"),
        "damaged_quantity": rec.get("damaged_quantity", 0.0),
        "wastage_quantity": rec.get("wastage_quantity", 0.0),
        "storage_quantity": rec.get("storage_quantity", 0.0),
        "sold_quantity": rec.get("sold_quantity", 0.0),
        "updated_at": rec.get("updated_at") or rec.get("recorded_at"),
    }
    normalized = {
        "record_id": record_id,
        "harvest_date": candidate_entry["harvest_date"],
        "actual_quantity": candidate_entry["actual_quantity"],
        "quantity_unit": candidate_entry["quantity_unit"],
        "quality_grade": candidate_entry["quality_grade"],
        "damaged_quantity": candidate_entry["damaged_quantity"],
        "wastage_quantity": candidate_entry["wastage_quantity"],
        "storage_quantity": candidate_entry["storage_quantity"],
        "sold_quantity": candidate_entry["sold_quantity"],
        "round_number": candidate_entry["round_number"],
        "notes": candidate_entry["notes"],
    }
    impact_summary = {
        "can_apply_currently": True,
        "before_quantity": rec.get("actual_quantity"),
        "proposed_quantity": candidate_entry["actual_quantity"],
        "quantity_unit": candidate_entry["quantity_unit"],
        "headline": f"Correct {rec.get('crop_name', 'Harvest')} record {record_id}: {rec.get('actual_quantity')} -> {candidate_entry['actual_quantity']} {candidate_entry['quantity_unit']}",
    }
    return original_state, normalized, impact_summary, _stable_digest(original_state)


def build_new_proposal(
    *,
    user_email: str,
    farmer: Dict[str, Any],
    proposal_type: str,
    reference_id: str,
    proposed_changes: Dict[str, Any],
    reason: str = "",
    submit_now: bool = False,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    original_state, normalized_changes, impact_summary, baseline_hash = compute_proposal_preview_and_baseline(
        farmer,
        proposal_type=proposal_type,
        reference_id=reference_id,
        proposed_changes=proposed_changes,
        reason=reason,
    )
    now_iso = _now_iso()
    pid = f"prop_{uuid.uuid4().hex[:12]}"
    actor = safe_farmer_actor(user_email, farmer)
    status = "pending" if submit_now else "draft"
    revisions = [
        {
            "version": 1,
            "action": "created_and_submitted" if submit_now else "created_draft",
            "status": status,
            "actor": actor,
            "timestamp": now_iso,
            "note": sanitize_audit_text(reason, 240) or "Initial proposal created.",
        }
    ]
    proposal = {
        "id": pid,
        "farmer_id": str(farmer.get("id") or safe_farmer_actor(user_email, farmer)),
        "proposal_type": proposal_type,
        "reference_id": str(reference_id),
        "original_state": original_state,
        "proposed_changes": normalized_changes,
        "impact_summary": impact_summary,
        "baseline_state_hash": baseline_hash,
        "reason": sanitize_audit_text(reason, 320),
        "status": status,
        "version": 1,
        "created_at": now_iso,
        "updated_at": now_iso,
        "submitted_at": now_iso if submit_now else None,
        "reviewed_at": None,
        "applied_at": None,
        "reviewer_id": None,
        "decision_reason": None,
        "failure_reason": None,
        "before_snapshot": None,
        "after_snapshot": None,
        "revisions": revisions,
    }
    audit_action = "proposal_submitted" if submit_now else "proposal_created"
    audit_event = build_audit_event(
        proposal_id=pid,
        proposal_type=proposal_type,
        action=audit_action,
        status_before=None,
        status_after=status,
        actor=actor,
        version=1,
        summary=impact_summary.get("headline") or f"Created {proposal_type} proposal.",
    )
    return proposal, audit_event


def mutate_edit_proposal(
    *,
    user_email: str,
    farmer: Dict[str, Any],
    proposal: Dict[str, Any],
    proposed_changes: Optional[Dict[str, Any]] = None,
    reason: Optional[str] = None,
    refresh_only: bool = False,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    curr_status = str(proposal.get("status") or "")
    allowed_edit_states = {"draft", "needs_review"}
    if curr_status not in allowed_edit_states:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "INVALID_STATE_TRANSITION",
                "message": f"Proposals in '{curr_status}' state cannot be edited. Only draft or needs_review proposals can be edited.",
            },
        )
    next_changes = proposed_changes if (proposed_changes is not None and not refresh_only) else proposal.get("proposed_changes") or {}
    next_reason = sanitize_audit_text(reason, 320) if reason is not None else str(proposal.get("reason") or "")

    original_state, normalized, impact_summary, baseline_hash = compute_proposal_preview_and_baseline(
        farmer,
        proposal_type=str(proposal.get("proposal_type")),
        reference_id=str(proposal.get("reference_id") or ""),
        proposed_changes=next_changes,
        reason=next_reason,
    )
    now_iso = _now_iso()
    next_ver = int(proposal.get("version") or 1) + 1
    actor = safe_farmer_actor(user_email, farmer)
    revs = list(proposal.get("revisions") or [])
    revs.append({
        "version": next_ver,
        "action": "refreshed_baseline" if refresh_only else "edited",
        "status": "draft" if refresh_only else curr_status,
        "actor": actor,
        "timestamp": now_iso,
        "note": "Rebased proposal against latest live farm records." if refresh_only else (next_reason or "Proposal edited."),
    })
    updated = {
        **copy.deepcopy(proposal),
        "original_state": original_state,
        "proposed_changes": normalized,
        "impact_summary": impact_summary,
        "baseline_state_hash": baseline_hash,
        "reason": next_reason,
        "status": "draft" if refresh_only else curr_status,
        "version": next_ver,
        "updated_at": now_iso,
        "failure_reason": None,
        "revisions": revs,
    }
    audit_event = build_audit_event(
        proposal_id=str(proposal["id"]),
        proposal_type=str(proposal["proposal_type"]),
        action="proposal_edited",
        status_before=curr_status,
        status_after=updated["status"],
        actor=actor,
        version=next_ver,
        summary="Refreshed proposal baseline against live state." if refresh_only else f"Edited proposal v{next_ver}.",
    )
    return updated, audit_event


def transition_proposal_status(
    *,
    proposal: Dict[str, Any],
    target_status: str,
    actor: str,
    reason: str = "",
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    curr = str(proposal.get("status") or "")
    if target_status == curr:
        if curr == "approved":
            raise HTTPException(
                status_code=409,
                detail={"code": "DUPLICATE_APPROVAL", "message": "Duplicate approval blocked: proposal is already approved."},
            )
        if curr == "applied":
            raise HTTPException(
                status_code=409,
                detail={"code": "DUPLICATE_APPLICATION", "message": "Duplicate application blocked: proposal has already been applied."},
            )
        raise HTTPException(
            status_code=409,
            detail={"code": "INVALID_STATE_TRANSITION", "message": f"Proposal is already '{curr}'."},
        )

    if target_status not in ALLOWED_TRANSITIONS.get(curr, set()):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "INVALID_STATE_TRANSITION",
                "message": f"Cannot transition proposal from '{curr}' to '{target_status}'.",
            },
        )

    clean_reason = sanitize_audit_text(reason, 400)
    if target_status in {"rejected", "needs_review"} and len(clean_reason) < 5:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "REASON_REQUIRED",
                "message": f"A clear reason (at least 5 characters) is required to mark a proposal '{target_status}'.",
            },
        )

    now_iso = _now_iso()
    next_ver = int(proposal.get("version") or 1) + 1
    action_map = {
        "pending": "proposal_submitted",
        "approved": "proposal_approved",
        "rejected": "proposal_rejected",
        "cancelled": "proposal_cancelled",
        "needs_review": "proposal_marked_for_review",
    }
    audit_action = action_map[target_status]
    revs = list(proposal.get("revisions") or [])
    revs.append({
        "version": next_ver,
        "action": audit_action,
        "status": target_status,
        "actor": actor,
        "timestamp": now_iso,
        "note": clean_reason or f"Status transitioned from {curr} to {target_status}.",
    })

    updated = {
        **copy.deepcopy(proposal),
        "status": target_status,
        "version": next_ver,
        "updated_at": now_iso,
        "revisions": revs,
    }
    if target_status == "pending":
        updated["submitted_at"] = now_iso
        updated["failure_reason"] = None
    elif target_status in {"approved", "rejected", "needs_review"}:
        updated["reviewed_at"] = now_iso
        updated["reviewer_id"] = actor
        updated["decision_reason"] = clean_reason or None
    elif target_status == "cancelled":
        updated["decision_reason"] = clean_reason or "Cancelled by farmer owner."

    audit_event = build_audit_event(
        proposal_id=str(proposal["id"]),
        proposal_type=str(proposal["proposal_type"]),
        action=audit_action,
        status_before=curr,
        status_after=target_status,
        actor=actor,
        version=next_ver,
        summary=clean_reason or f"Transitioned {proposal['proposal_type']} from {curr} to {target_status}.",
    )
    return updated, audit_event


def execute_proposal_application(
    *,
    user_email: str,
    farmer: Dict[str, Any],
    proposal: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any], Optional[Tuple[int, str, str, str]]]:
    """
    Revalidate stale state + domain invariants before applying an `approved` proposal.
    Returns `(updates_dict, updated_proposal, audit_events_list_or_single, failure_tuple)`.
    If `failure_tuple` is not None: `(status_code, code, message, target_status)` indicates application failed
    WITHOUT mutating official farm records (`updates_dict` should be persisted safely as review/audit-only!).
    """
    curr_status = str(proposal.get("status") or "")
    if curr_status == "applied":
        raise HTTPException(
            status_code=409,
            detail={"code": "DUPLICATE_APPLICATION", "message": "Duplicate application blocked: proposal has already been applied."},
        )
    if curr_status != "approved":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "APPROVAL_REQUIRED_BEFORE_APPLY",
                "message": f"Only 'approved' proposals can be applied (current status: '{curr_status}').",
            },
        )

    actor = safe_farmer_actor(user_email, farmer)
    ptype = str(proposal.get("proposal_type") or "")
    ref_id = str(proposal.get("reference_id") or "")
    changes = proposal.get("proposed_changes") or {}
    now_iso = _now_iso()

    # 1) Live state revalidation & stale-state check
    try:
        live_orig, live_norm, live_impact, live_hash = compute_proposal_preview_and_baseline(
            farmer,
            proposal_type=ptype,
            reference_id=ref_id,
            proposed_changes=changes,
            reason=str(proposal.get("reason") or ""),
        )
    except HTTPException as exc:
        msg = exc.detail.get("message") if isinstance(exc.detail, dict) else str(exc.detail)
        return {}, proposal, build_audit_event(
            proposal_id=str(proposal["id"]),
            proposal_type=ptype,
            action="application_failed",
            status_before="approved",
            status_after="needs_review",
            actor=actor,
            version=int(proposal.get("version") or 1) + 1,
            summary=f"Application blocked: {msg}",
        ), (exc.status_code, "APPLICATION_VALIDATION_FAILED", str(msg), "needs_review")

    expected_hash = str(proposal.get("baseline_state_hash") or "")
    if expected_hash and live_hash != expected_hash:
        msg = (
            "Underlying farm record changed after this proposal was created/edited (stale baseline). "
            "Refresh and re-submit for approval before applying so newer farmer data is never overwritten."
        )
        return {}, proposal, build_audit_event(
            proposal_id=str(proposal["id"]),
            proposal_type=ptype,
            action="application_failed",
            status_before="approved",
            status_after="needs_review",
            actor=actor,
            version=int(proposal.get("version") or 1) + 1,
            summary=msg,
        ), (409, "STALE_PROPOSAL_CONFLICT", msg, "needs_review")

    if not live_impact.get("can_apply_currently", True):
        errs = (live_impact.get("land_impact") or {}).get("validation_errors") or ["Proposal failed live domain validation."]
        msg = "; ".join(str(e) for e in errs)
        return {}, proposal, build_audit_event(
            proposal_id=str(proposal["id"]),
            proposal_type=ptype,
            action="application_failed",
            status_before="approved",
            status_after="needs_review",
            actor=actor,
            version=int(proposal.get("version") or 1) + 1,
            summary=f"Domain validation failed at apply time: {msg}",
        ), (422, "APPLICATION_VALIDATION_FAILED", msg, "needs_review")

    updates: Dict[str, Any] = {"appliedProposalId": proposal["id"]}
    after_snap: Dict[str, Any] = {}

    if ptype == "crop_change":
        allocs = copy.deepcopy(farmer.get("allocations") or [])
        target = next((a for a in allocs if isinstance(a, dict) and a.get("id") == ref_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Target allocation no longer exists.")
        plots = farmer.get("plots") or []
        prev_preview = build_crop_change_impact_preview(
            farmer,
            allocation_id=ref_id,
            new_crop_name=str(live_norm.get("new_crop") or ""),
            proposed_acres=live_norm.get("proposed_acres"),
            proposed_sowing_date=live_norm.get("proposed_sowing_date"),
            proposed_expected_harvest_date=live_norm.get("proposed_expected_harvest_date"),
            plot_id=live_norm.get("plot_id"),
            season=live_norm.get("season"),
            reason=str(proposal.get("reason") or ""),
        )
        next_plot_id = str(prev_preview.get("plot_id") or "").strip()
        selected_plot = next((p for p in plots if p.get("id") == next_plot_id), None) if next_plot_id else None
        target["cropId"] = str(prev_preview.get("new_crop_id") or "").strip()
        target["cropName"] = str(prev_preview.get("new_crop") or target.get("cropName")).strip()
        target["allocatedAcres"] = float(prev_preview["proposed_acres"])
        target["plotId"] = next_plot_id
        target["plotName"] = selected_plot.get("plotName", "") if selected_plot else ""
        target["season"] = str(prev_preview.get("season") or target.get("season") or "").strip()
        sow_iso = str(prev_preview.get("proposed_sowing_date") or "").strip()
        target["plantingDate"] = sow_iso
        target["sowingDate"] = sow_iso
        target["expectedHarvestDate"] = str(prev_preview.get("proposed_expected_harvest_date") or "").strip()
        target["confirmed"] = True
        target["updatedAt"] = now_iso

        downstream = apply_approved_crop_change_to_downstream_state(
            farmer,
            allocation_id=ref_id,
            proposal={"id": proposal["id"], **prev_preview, "existing_crop": live_orig.get("cropName")},
            updated_allocation=target,
            now_iso=now_iso,
        )
        updates["allocations"] = allocs
        updates["appliedAllocation"] = target
        if downstream["seasonalPlan"] is not None:
            updates["seasonalPlan"] = downstream["seasonalPlan"]
        if downstream["budgetPlan"] is not None:
            updates["budgetPlan"] = downstream["budgetPlan"]
        if downstream["harvestData"] is not None:
            updates["harvestData"] = downstream["harvestData"]
        after_snap = copy.deepcopy(target)

    elif ptype == "budget_revision":
        existing_plan = farmer.get("budgetPlan") if isinstance(farmer.get("budgetPlan"), dict) else {}
        existing_revisions = farmer.get("budgetRevisions") if isinstance(farmer.get("budgetRevisions"), list) else []
        merged_crops, archive = _merge_budget_actuals_safe(existing_plan, list(live_norm["crops"]))
        shared_exp = list(live_norm.get("shared_expenses") or [])
        avail_budget = live_norm.get("available_budget")
        calculated = calculate_multi_crop_budget(
            merged_crops,
            shared_expenses=shared_exp,
            state_country=farmer.get("state"),
            plots=farmer.get("plots") or [],
            available_budget=avail_budget,
        )
        revision = {
            "id": f"budget_rev_{uuid.uuid4().hex[:10]}",
            "version": len(existing_revisions) + 1,
            "savedAt": now_iso,
            "confirmed": True,
            "action": "unified_proposal_applied",
            "proposalId": proposal["id"],
            "note": live_norm.get("revision_note") or "Applied approved budget revision proposal",
            "availableBudget": avail_budget,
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
        next_revs = [revision, *existing_revisions][:30]
        next_plan = {
            **existing_plan,
            "activeRevisionId": revision["id"],
            "version": revision["version"],
            "confirmed": True,
            "savedAt": now_iso,
            "availableBudget": avail_budget,
            "calculated": calculated,
            "cropsInput": merged_crops,
            "historicalActualExpensesArchive": archive,
            "sharedExpenses": shared_exp,
        }
        updates["budgetPlan"] = next_plan
        updates["budgetRevisions"] = next_revs
        if avail_budget is not None:
            updates["totalBudget"] = avail_budget
        elif calculated.get("total_farm_investment") is not None:
            updates["totalBudget"] = calculated["total_farm_investment"]
        after_snap = {
            "activeRevisionId": revision["id"],
            "version": revision["version"],
            "total_farm_investment": calculated["total_farm_investment"],
            "actual_spent_total": calculated["actual_spent_total"],
        }

    elif ptype == "seasonal_adjustment":
        alloc = _find_allocation(farmer, ref_id)
        sp_raw = farmer.get("seasonalPlan") if isinstance(farmer.get("seasonalPlan"), dict) else {}
        state = {
            "planners": dict(sp_raw.get("planners")) if isinstance(sp_raw.get("planners"), dict) else {},
            "tasks": list(sp_raw.get("tasks")) if isinstance(sp_raw.get("tasks"), list) else [],
            "scheduleHistory": list(sp_raw.get("scheduleHistory")) if isinstance(sp_raw.get("scheduleHistory"), list) else [],
            "cropChangeNotices": list(sp_raw.get("cropChangeNotices")) if isinstance(sp_raw.get("cropChangeNotices"), list) else [],
        }
        sowing_dt = parse_strict_iso_date(str(live_norm["sowing_date"]), field_name="sowing_date")
        irr_str = live_norm.get("irrigation_method") or alloc.get("irrigationMethod") or farmer.get("irrigationFacilities")
        loc_str = ", ".join(p for p in (farmer.get("district"), farmer.get("state")) if p) or "Maharashtra"
        planner_obj, next_tasks, explanation = recalculate_allocation_tasks(
            state["tasks"],
            alloc,
            sowing_dt,
            location=loc_str,
            irrigation_method=irr_str,
            soil_type=farmer.get("soilType"),
            water_availability=farmer.get("waterAvailability"),
            expected_harvest_date=live_norm.get("expected_harvest_date") or alloc.get("expectedHarvestDate"),
            current_growth_stage=live_norm.get("current_growth_stage"),
        )
        planner_obj["review_required"] = False
        planner_obj["last_proposal_id"] = proposal["id"]
        hist_entry = {
            "id": f"sched_{uuid.uuid4().hex[:10]}",
            "recorded_at": now_iso,
            "action": "unified_proposal_applied",
            "proposal_id": proposal["id"],
            "reason": proposal.get("reason") or "",
            **explanation,
        }
        next_planners = {**state["planners"], ref_id: planner_obj}
        updates["seasonalPlan"] = {
            **sp_raw,
            "planners": next_planners,
            "tasks": next_tasks,
            "scheduleHistory": [hist_entry, *state["scheduleHistory"]][:40],
        }
        after_snap = {
            "allocation_id": ref_id,
            "sowing_date": planner_obj.get("sowing_date"),
            "expected_harvest_date": planner_obj.get("expected_harvest_date"),
            "task_count": len([t for t in next_tasks if t.get("allocation_id") == ref_id]),
        }

    elif ptype == "harvest_correction":
        h_raw = copy.deepcopy(farmer.get("harvestData")) if isinstance(farmer.get("harvestData"), dict) else {}
        records = list(h_raw.get("records")) if isinstance(h_raw.get("records"), list) else []
        existing = next((r for r in records if isinstance(r, dict) and r.get("id") == ref_id), None)
        if not existing:
            raise HTTPException(status_code=404, detail=f"Harvest record '{ref_id}' was not found.")
        alloc = _find_allocation(farmer, str(existing.get("allocation_id") or ""))
        updated_entry = build_actual_harvest_entry(
            allocation=alloc,
            farmer_plots=farmer.get("plots") or [],
            harvest_date=str(live_norm["harvest_date"]),
            actual_quantity=float(live_norm["actual_quantity"]),
            quantity_unit=str(live_norm["quantity_unit"]),
            quality_grade=str(live_norm["quality_grade"]),
            damaged_quantity=float(live_norm.get("damaged_quantity", 0.0)),
            wastage_quantity=float(live_norm.get("wastage_quantity", 0.0)),
            storage_quantity=float(live_norm.get("storage_quantity", 0.0)),
            sold_quantity=float(live_norm.get("sold_quantity", 0.0)),
            round_number=int(live_norm.get("round_number", 1)),
            notes=str(live_norm.get("notes") or ""),
            existing_records=records,
            farmer_id=str(farmer.get("id") or "") or None,
            plot_id=existing.get("plot_id"),
            editing_record_id=ref_id,
        )
        updated_entry["recorded_at"] = existing.get("recorded_at") or updated_entry["recorded_at"]
        updated_entry["last_proposal_id"] = proposal["id"]
        h_raw["records"] = [updated_entry if r.get("id") == ref_id else r for r in records]
        updates["harvestData"] = h_raw
        after_snap = copy.deepcopy(updated_entry)

    next_ver = int(proposal.get("version") or 1) + 1
    revs = list(proposal.get("revisions") or [])
    revs.append({
        "version": next_ver,
        "action": "proposal_applied",
        "status": "applied",
        "actor": actor,
        "timestamp": now_iso,
        "note": "Applied approved changes cleanly to live farm records.",
    })
    updated_prop = {
        **copy.deepcopy(proposal),
        "status": "applied",
        "version": next_ver,
        "updated_at": now_iso,
        "applied_at": now_iso,
        "failure_reason": None,
        "before_snapshot": live_orig,
        "after_snapshot": after_snap,
        "revisions": revs,
    }
    audit_event = build_audit_event(
        proposal_id=str(proposal["id"]),
        proposal_type=ptype,
        action="proposal_applied",
        status_before="approved",
        status_after="applied",
        actor=actor,
        version=next_ver,
        summary=f"Applied approved {ptype} proposal v{next_ver}.",
    )
    return updates, updated_prop, audit_event, None


def mark_proposal_apply_failed(
    *,
    proposal: Dict[str, Any],
    actor: str,
    failure_reason: str,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Build non-destructive needs_review state + append-only failure/review audit events."""
    now_iso = _now_iso()
    clean_reason = sanitize_audit_text(failure_reason, 360)
    v1 = int(proposal.get("version") or 1) + 1
    revs = list(proposal.get("revisions") or [])
    revs.append({
        "version": v1,
        "action": "proposal_marked_for_review",
        "status": "needs_review",
        "actor": actor,
        "timestamp": now_iso,
        "note": clean_reason,
    })
    updated = {
        **copy.deepcopy(proposal),
        "status": "needs_review",
        "version": v1,
        "updated_at": now_iso,
        "failure_reason": clean_reason,
        "revisions": revs,
    }
    e_fail = build_audit_event(
        proposal_id=str(proposal["id"]),
        proposal_type=str(proposal["proposal_type"]),
        action="application_failed",
        status_before="approved",
        status_after="needs_review",
        actor=actor,
        version=v1,
        summary=clean_reason,
    )
    e_rev = build_audit_event(
        proposal_id=str(proposal["id"]),
        proposal_type=str(proposal["proposal_type"]),
        action="proposal_marked_for_review",
        status_before="approved",
        status_after="needs_review",
        actor=actor,
        version=v1,
        summary=f"Marked for review after failed apply: {clean_reason}",
    )
    return updated, [e_fail, e_rev]
