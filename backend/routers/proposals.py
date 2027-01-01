"""AgroTech AI — Session 13 Unified Change Proposals & Approval Audit Governance Router."""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field

from database import is_database_configured
from routers import farmer as farmer_router
from routers.farmer import get_authenticated_farmer
from services.farmer_db import (
    db_atomic_mutate_farmer_proposal,
    db_find_farmer_by_unified_proposal_id,
    db_list_all_unified_proposals,
)
from services.gmail_oauth_service import verify_admin_secret
from services.proposal_governance_service import (
    MAX_UNIFIED_PROPOSALS,
    PROPOSAL_STATUSES,
    PROPOSAL_TYPES,
    append_audit_event,
    build_audit_event,
    build_new_proposal,
    execute_proposal_application,
    mark_proposal_apply_failed,
    mutate_edit_proposal,
    safe_admin_actor,
    safe_farmer_actor,
    transition_proposal_status,
)

router = APIRouter(prefix="/api/proposals", tags=["proposal governance"])


class UnifiedProposalCreateRequest(BaseModel):
    proposal_type: Literal["crop_change", "budget_revision", "seasonal_adjustment", "harvest_correction"]
    reference_id: str = Field(..., min_length=1, max_length=100)
    proposed_changes: Dict[str, Any] = Field(default_factory=dict)
    reason: str = Field(default="", max_length=400)
    submit_now: bool = False
    mode: Optional[Literal["daily_use", "my_farm"]] = None


class UnifiedProposalEditRequest(BaseModel):
    proposed_changes: Optional[Dict[str, Any]] = None
    reason: Optional[str] = Field(default=None, max_length=400)
    mode: Optional[Literal["daily_use", "my_farm"]] = None


class UnifiedProposalActionRequest(BaseModel):
    reason: Optional[str] = Field(default="", max_length=400)
    confirmed: bool = False
    mode: Optional[Literal["daily_use", "my_farm"]] = None


class AdminProposalReviewRequest(BaseModel):
    reason: Optional[str] = Field(default="", max_length=400)
    reviewer_label: Optional[str] = Field(default="admin", max_length=80)


def _assert_my_farm_proposal_access(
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
            detail="Farm change proposals and audit records are private to My Farm mode.",
        )


def _require_proposal_admin(
    x_admin_secret: Optional[str] = None,
    authorization: Optional[str] = None,
) -> None:
    supplied = farmer_router._extract_admin_secret(x_admin_secret, authorization, None)
    verify_admin_secret(supplied)


def _proposal_counts(items: List[Dict[str, Any]]) -> Dict[str, int]:
    counts = {st: 0 for st in sorted(PROPOSAL_STATUSES)}
    counts["total"] = len(items)
    for item in items:
        st = str(item.get("status") or "").lower()
        if st in counts:
            counts[st] += 1
    return counts


def _locate_owner_in_json(proposal_id: str) -> tuple[Dict[str, Any], str, Dict[str, Any]]:
    farmers = farmer_router.load_farmers()
    for key, rec in farmers.items():
        if not isinstance(rec, dict):
            continue
        props = rec.get("unifiedProposals")
        if isinstance(props, list) and any(isinstance(p, dict) and p.get("id") == proposal_id for p in props):
            canonical_email = str(rec.get("email") or key).strip().lower()
            return farmers, canonical_email, farmers.get(canonical_email, rec)
    raise HTTPException(status_code=404, detail=f"Proposal '{proposal_id}' was not found.")


def _save_json_farmer(farmers: Dict[str, Any], user_email: str, farmer: Dict[str, Any]) -> None:
    farmers[user_email] = farmer
    mobile = farmer.get("mobile")
    if mobile:
        farmers[mobile] = farmer
    farmer_router.save_farmers(farmers)


# ── Static & Admin Routes First ────────────────────────────────────────────────

@router.get("/audit/history")
def list_my_proposal_audit_history(
    proposal_id: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Read-only append-only audit trail for the authenticated farmer's proposals."""
    _, _, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_proposal_access(farmer, request_mode=mode, header_mode=x_app_mode)
    raw = farmer.get("proposalAuditLog") if isinstance(farmer.get("proposalAuditLog"), list) else []
    events = [dict(e) for e in raw if isinstance(e, dict)]
    if proposal_id:
        pid = proposal_id.strip()
        events = [e for e in events if e.get("proposal_id") == pid]
    return {
        "events": events[:limit],
        "count": len(events[:limit]),
        "total_recorded": len(events),
        "append_only": True,
    }


@router.get("/admin/queue")
def admin_list_proposal_queue(
    status: Optional[str] = Query(default=None),
    proposal_type: Optional[str] = Query(default=None),
    x_admin_secret: Optional[str] = Header(default=None, alias="X-Admin-Secret"),
    authorization: Optional[str] = Header(default=None),
):
    """Admin-only queue of farm change proposals across farmer accounts."""
    _require_proposal_admin(x_admin_secret, authorization)
    if status and status.strip().lower() not in PROPOSAL_STATUSES:
        raise HTTPException(status_code=422, detail=f"Invalid status filter '{status}'.")
    if proposal_type and proposal_type.strip().lower() not in PROPOSAL_TYPES:
        raise HTTPException(status_code=422, detail=f"Invalid proposal_type filter '{proposal_type}'.")

    if is_database_configured():
        items = db_list_all_unified_proposals(status=status, proposal_type=proposal_type)
        return {"proposals": items, "counts": _proposal_counts(items)}

    with farmer_router._JSON_FARMERS_LOCK:
        farmers = farmer_router.load_farmers()
        seen_ids = set()
        items: List[Dict[str, Any]] = []
        for rec in farmers.values():
            if not isinstance(rec, dict):
                continue
            for p in rec.get("unifiedProposals") or []:
                if not isinstance(p, dict) or not p.get("id") or p["id"] in seen_ids:
                    continue
                seen_ids.add(p["id"])
                if status and str(p.get("status") or "").lower() != status.strip().lower():
                    continue
                if proposal_type and str(p.get("proposal_type") or "").lower() != proposal_type.strip().lower():
                    continue
                items.append(copy.deepcopy(p))
        items.sort(key=lambda x: str(x.get("updated_at") or x.get("created_at") or ""), reverse=True)
        return {"proposals": items, "counts": _proposal_counts(items)}


@router.get("/admin/{proposal_id}")
def admin_get_proposal_detail(
    proposal_id: str,
    x_admin_secret: Optional[str] = Header(default=None, alias="X-Admin-Secret"),
    authorization: Optional[str] = Header(default=None),
):
    """Admin-only inspection of a specific proposal and its sanitized audit timeline."""
    _require_proposal_admin(x_admin_secret, authorization)
    clean_id = proposal_id.strip()
    if is_database_configured():
        _, farmer = db_find_farmer_by_unified_proposal_id(clean_id)
        if not farmer:
            raise HTTPException(status_code=404, detail=f"Proposal '{clean_id}' was not found.")
    else:
        with farmer_router._JSON_FARMERS_LOCK:
            _, _, farmer = _locate_owner_in_json(clean_id)
    prop = next((p for p in (farmer.get("unifiedProposals") or []) if isinstance(p, dict) and p.get("id") == clean_id), None)
    if not prop:
        raise HTTPException(status_code=404, detail=f"Proposal '{clean_id}' was not found.")
    audit = [e for e in (farmer.get("proposalAuditLog") or []) if isinstance(e, dict) and e.get("proposal_id") == clean_id]
    return {"proposal": prop, "audit_events": audit}


# ── Farmer Proposal CRUD & Lifecycle ───────────────────────────────────────────

@router.get("")
def list_my_proposals(
    status: Optional[str] = Query(default=None),
    proposal_type: Optional[str] = Query(default=None),
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """List unified change proposals owned by the authenticated farmer in My Farm mode."""
    _, _, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_proposal_access(farmer, request_mode=mode, header_mode=x_app_mode)

    all_items = [
        copy.deepcopy(p)
        for p in (farmer.get("unifiedProposals") or [])
        if isinstance(p, dict)
    ]
    filtered = all_items
    if status:
        st = status.strip().lower()
        if st not in PROPOSAL_STATUSES:
            raise HTTPException(status_code=422, detail=f"Unsupported status filter '{status}'.")
        filtered = [p for p in filtered if str(p.get("status") or "").lower() == st]
    if proposal_type:
        pt = proposal_type.strip().lower()
        if pt not in PROPOSAL_TYPES:
            raise HTTPException(status_code=422, detail=f"Unsupported proposal_type filter '{proposal_type}'.")
        filtered = [p for p in filtered if str(p.get("proposal_type") or "").lower() == pt]

    filtered.sort(key=lambda x: str(x.get("updated_at") or x.get("created_at") or ""), reverse=True)
    return {
        "proposals": filtered,
        "counts": _proposal_counts(all_items),
        "allowed_statuses": sorted(PROPOSAL_STATUSES),
        "allowed_types": sorted(PROPOSAL_TYPES),
    }


@router.post("", status_code=201)
def create_proposal(
    req: UnifiedProposalCreateRequest,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Create a new staged farm change proposal (`draft` or submitted `pending`)."""
    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        _assert_my_farm_proposal_access(farmer, request_mode=req.mode, header_mode=x_app_mode)

        def _mutate(live_farmer: Dict[str, Any]):
            prop, evt = build_new_proposal(
                user_email=user_email,
                farmer=live_farmer,
                proposal_type=req.proposal_type,
                reference_id=req.reference_id,
                proposed_changes=req.proposed_changes,
                reason=req.reason,
                submit_now=req.submit_now,
            )
            props = [copy.deepcopy(p) for p in (live_farmer.get("unifiedProposals") or []) if isinstance(p, dict)]
            props.insert(0, prop)
            audit_log = append_audit_event(live_farmer, evt)
            return {
                "unifiedProposals": props[:MAX_UNIFIED_PROPOSALS],
                "proposalAuditLog": audit_log,
            }, {"proposal": prop, "audit_event": evt}

        return db_atomic_mutate_farmer_proposal(user_email, _mutate)

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        _assert_my_farm_proposal_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        enriched = farmer_router._enrich_json_profile(farmer)
        prop, evt = build_new_proposal(
            user_email=user_email,
            farmer=enriched,
            proposal_type=req.proposal_type,
            reference_id=req.reference_id,
            proposed_changes=req.proposed_changes,
            reason=req.reason,
            submit_now=req.submit_now,
        )
        props = [copy.deepcopy(p) for p in (farmer.get("unifiedProposals") or []) if isinstance(p, dict)]
        props.insert(0, prop)
        farmer["unifiedProposals"] = props[:MAX_UNIFIED_PROPOSALS]
        farmer["proposalAuditLog"] = append_audit_event(farmer, evt)
        _save_json_farmer(farmers, user_email, farmer)
        return {"proposal": prop, "audit_event": evt}


@router.get("/{proposal_id}")
def get_my_proposal_detail(
    proposal_id: str,
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Get a specific owned proposal along with its version history and audit timeline."""
    _, _, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_proposal_access(farmer, request_mode=mode, header_mode=x_app_mode)
    clean_id = proposal_id.strip()
    prop = next((p for p in (farmer.get("unifiedProposals") or []) if isinstance(p, dict) and p.get("id") == clean_id), None)
    if not prop:
        raise HTTPException(status_code=404, detail="Proposal was not found for this farmer.")
    audit = [e for e in (farmer.get("proposalAuditLog") or []) if isinstance(e, dict) and e.get("proposal_id") == clean_id]
    return {"proposal": prop, "audit_events": audit}


@router.put("/{proposal_id}")
def edit_my_proposal(
    proposal_id: str,
    req: UnifiedProposalEditRequest,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Edit an owned proposal while in `draft` or `needs_review` state."""
    clean_id = proposal_id.strip()
    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        _assert_my_farm_proposal_access(farmer, request_mode=req.mode, header_mode=x_app_mode)

        def _mutate(live_farmer: Dict[str, Any]):
            props = [copy.deepcopy(p) for p in (live_farmer.get("unifiedProposals") or []) if isinstance(p, dict)]
            idx = next((i for i, p in enumerate(props) if p.get("id") == clean_id), None)
            if idx is None:
                raise HTTPException(status_code=404, detail="Proposal was not found for this farmer.")
            updated, evt = mutate_edit_proposal(
                user_email=user_email,
                farmer=live_farmer,
                proposal=props[idx],
                proposed_changes=req.proposed_changes,
                reason=req.reason,
                refresh_only=False,
            )
            props[idx] = updated
            return {
                "unifiedProposals": props,
                "proposalAuditLog": append_audit_event(live_farmer, evt),
            }, {"proposal": updated, "audit_event": evt}

        return db_atomic_mutate_farmer_proposal(user_email, _mutate)

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        _assert_my_farm_proposal_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        enriched = farmer_router._enrich_json_profile(farmer)
        props = [copy.deepcopy(p) for p in (farmer.get("unifiedProposals") or []) if isinstance(p, dict)]
        idx = next((i for i, p in enumerate(props) if p.get("id") == clean_id), None)
        if idx is None:
            raise HTTPException(status_code=404, detail="Proposal was not found for this farmer.")
        updated, evt = mutate_edit_proposal(
            user_email=user_email,
            farmer=enriched,
            proposal=props[idx],
            proposed_changes=req.proposed_changes,
            reason=req.reason,
            refresh_only=False,
        )
        props[idx] = updated
        farmer["unifiedProposals"] = props
        farmer["proposalAuditLog"] = append_audit_event(farmer, evt)
        _save_json_farmer(farmers, user_email, farmer)
        return {"proposal": updated, "audit_event": evt}


@router.post("/{proposal_id}/refresh")
def refresh_stale_proposal(
    proposal_id: str,
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Recompute baseline fingerprint & impact preview against current farm records for stale/needs_review proposals."""
    clean_id = proposal_id.strip()
    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        _assert_my_farm_proposal_access(farmer, request_mode=mode, header_mode=x_app_mode)

        def _mutate(live_farmer: Dict[str, Any]):
            props = [copy.deepcopy(p) for p in (live_farmer.get("unifiedProposals") or []) if isinstance(p, dict)]
            idx = next((i for i, p in enumerate(props) if p.get("id") == clean_id), None)
            if idx is None:
                raise HTTPException(status_code=404, detail="Proposal was not found for this farmer.")
            updated, evt = mutate_edit_proposal(
                user_email=user_email,
                farmer=live_farmer,
                proposal=props[idx],
                refresh_only=True,
            )
            props[idx] = updated
            return {
                "unifiedProposals": props,
                "proposalAuditLog": append_audit_event(live_farmer, evt),
            }, {"proposal": updated, "audit_event": evt}

        return db_atomic_mutate_farmer_proposal(user_email, _mutate)

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        _assert_my_farm_proposal_access(farmer, request_mode=mode, header_mode=x_app_mode)
        enriched = farmer_router._enrich_json_profile(farmer)
        props = [copy.deepcopy(p) for p in (farmer.get("unifiedProposals") or []) if isinstance(p, dict)]
        idx = next((i for i, p in enumerate(props) if p.get("id") == clean_id), None)
        if idx is None:
            raise HTTPException(status_code=404, detail="Proposal was not found for this farmer.")
        updated, evt = mutate_edit_proposal(
            user_email=user_email,
            farmer=enriched,
            proposal=props[idx],
            refresh_only=True,
        )
        props[idx] = updated
        farmer["unifiedProposals"] = props
        farmer["proposalAuditLog"] = append_audit_event(farmer, evt)
        _save_json_farmer(farmers, user_email, farmer)
        return {"proposal": updated, "audit_event": evt}


def _farmer_transition(
    *,
    proposal_id: str,
    target_status: str,
    req: Optional[UnifiedProposalActionRequest],
    authorization: Optional[str],
    x_app_mode: Optional[str],
) -> Dict[str, Any]:
    body = req or UnifiedProposalActionRequest()
    clean_id = proposal_id.strip()
    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        _assert_my_farm_proposal_access(farmer, request_mode=body.mode, header_mode=x_app_mode)

        def _mutate(live_farmer: Dict[str, Any]):
            props = [copy.deepcopy(p) for p in (live_farmer.get("unifiedProposals") or []) if isinstance(p, dict)]
            idx = next((i for i, p in enumerate(props) if p.get("id") == clean_id), None)
            if idx is None:
                raise HTTPException(status_code=404, detail="Proposal was not found for this farmer.")
            updated, evt = transition_proposal_status(
                proposal=props[idx],
                target_status=target_status,
                actor=safe_farmer_actor(user_email, live_farmer),
                reason=body.reason or "",
            )
            props[idx] = updated
            return {
                "unifiedProposals": props,
                "proposalAuditLog": append_audit_event(live_farmer, evt),
            }, {"proposal": updated, "audit_event": evt}

        return db_atomic_mutate_farmer_proposal(user_email, _mutate)

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        _assert_my_farm_proposal_access(farmer, request_mode=body.mode, header_mode=x_app_mode)
        props = [copy.deepcopy(p) for p in (farmer.get("unifiedProposals") or []) if isinstance(p, dict)]
        idx = next((i for i, p in enumerate(props) if p.get("id") == clean_id), None)
        if idx is None:
            raise HTTPException(status_code=404, detail="Proposal was not found for this farmer.")
        updated, evt = transition_proposal_status(
            proposal=props[idx],
            target_status=target_status,
            actor=safe_farmer_actor(user_email, farmer),
            reason=body.reason or "",
        )
        props[idx] = updated
        farmer["unifiedProposals"] = props
        farmer["proposalAuditLog"] = append_audit_event(farmer, evt)
        _save_json_farmer(farmers, user_email, farmer)
        return {"proposal": updated, "audit_event": evt}


@router.post("/{proposal_id}/submit")
def submit_proposal(
    proposal_id: str,
    req: Optional[UnifiedProposalActionRequest] = None,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Submit a draft or needs_review proposal into pending approval queue."""
    return _farmer_transition(
        proposal_id=proposal_id,
        target_status="pending",
        req=req,
        authorization=authorization,
        x_app_mode=x_app_mode,
    )


@router.post("/{proposal_id}/cancel")
def cancel_proposal(
    proposal_id: str,
    req: Optional[UnifiedProposalActionRequest] = None,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Cancel an unapplied proposal owned by the authenticated farmer."""
    return _farmer_transition(
        proposal_id=proposal_id,
        target_status="cancelled",
        req=req,
        authorization=authorization,
        x_app_mode=x_app_mode,
    )


@router.post("/{proposal_id}/apply")
def apply_approved_proposal(
    proposal_id: str,
    req: Optional[UnifiedProposalActionRequest] = None,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """
    Apply an already `approved` proposal to live farm state after explicit confirmation,
    stale-baseline conflict detection, and live domain validation.
    """
    body = req or UnifiedProposalActionRequest()
    if not body.confirmed:
        raise HTTPException(
            status_code=409,
            detail={"code": "CONFIRMATION_REQUIRED", "message": "Explicit farmer confirmation (confirmed=true) is required before applying changes."},
        )

    clean_id = proposal_id.strip()

    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        _assert_my_farm_proposal_access(farmer, request_mode=body.mode, header_mode=x_app_mode)

        failure_holder: Dict[str, Any] = {}

        def _mutate_apply(live_farmer: Dict[str, Any]):
            props = [copy.deepcopy(p) for p in (live_farmer.get("unifiedProposals") or []) if isinstance(p, dict)]
            idx = next((i for i, p in enumerate(props) if p.get("id") == clean_id), None)
            if idx is None:
                raise HTTPException(status_code=404, detail="Proposal was not found for this farmer.")
            updates, updated_prop, audit_evt, failure = execute_proposal_application(
                user_email=user_email,
                farmer=live_farmer,
                proposal=props[idx],
            )
            if failure is not None:
                status_code, err_code, msg, _ = failure
                failure_holder["failure"] = (status_code, err_code, msg)
                raise HTTPException(status_code=status_code, detail={"code": err_code, "message": msg})
            props[idx] = updated_prop
            updates["unifiedProposals"] = props
            updates["proposalAuditLog"] = append_audit_event(live_farmer, audit_evt)
            return updates, {"status": "applied", "proposal": updated_prop, "audit_event": audit_evt}

        try:
            return db_atomic_mutate_farmer_proposal(user_email, _mutate_apply)
        except HTTPException as exc:
            if failure_holder.get("failure"):
                status_code, err_code, msg = failure_holder["failure"]
                actor = safe_farmer_actor(user_email, farmer)

                def _persist_fail(live_farmer: Dict[str, Any]):
                    props = [copy.deepcopy(p) for p in (live_farmer.get("unifiedProposals") or []) if isinstance(p, dict)]
                    idx = next((i for i, p in enumerate(props) if p.get("id") == clean_id), None)
                    if idx is None:
                        return {}, None
                    upd_prop, evts = mark_proposal_apply_failed(proposal=props[idx], actor=actor, failure_reason=msg)
                    props[idx] = upd_prop
                    next_log = live_farmer.get("proposalAuditLog") or []
                    temp_farmer = {**live_farmer, "proposalAuditLog": next_log}
                    for e in evts:
                        temp_farmer["proposalAuditLog"] = append_audit_event(temp_farmer, e)
                    return {
                        "unifiedProposals": props,
                        "proposalAuditLog": temp_farmer["proposalAuditLog"],
                    }, upd_prop

                updated_failed = db_atomic_mutate_farmer_proposal(user_email, _persist_fail)
                raise HTTPException(
                    status_code=status_code,
                    detail={"code": err_code, "message": msg, "proposal": updated_failed},
                ) from exc
            raise

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        _assert_my_farm_proposal_access(farmer, request_mode=body.mode, header_mode=x_app_mode)
        enriched = farmer_router._enrich_json_profile(farmer)
        props = [copy.deepcopy(p) for p in (farmer.get("unifiedProposals") or []) if isinstance(p, dict)]
        idx = next((i for i, p in enumerate(props) if p.get("id") == clean_id), None)
        if idx is None:
            raise HTTPException(status_code=404, detail="Proposal was not found for this farmer.")

        updates, updated_prop, audit_evt, failure = execute_proposal_application(
            user_email=user_email,
            farmer=enriched,
            proposal=props[idx],
        )
        if failure is not None:
            status_code, err_code, msg, _ = failure
            actor = safe_farmer_actor(user_email, farmer)
            upd_prop, evts = mark_proposal_apply_failed(proposal=props[idx], actor=actor, failure_reason=msg)
            props[idx] = upd_prop
            farmer["unifiedProposals"] = props
            for e in evts:
                farmer["proposalAuditLog"] = append_audit_event(farmer, e)
            _save_json_farmer(farmers, user_email, farmer)
            raise HTTPException(
                status_code=status_code,
                detail={"code": err_code, "message": msg, "proposal": upd_prop},
            )

        for k in ("allocations", "budgetPlan", "budgetRevisions", "seasonalPlan", "harvestData"):
            if k in updates:
                farmer[k] = updates[k]
        if "totalBudget" in updates:
            farmer["totalBudget"] = updates["totalBudget"]
        props[idx] = updated_prop
        farmer["unifiedProposals"] = props
        farmer["proposalAuditLog"] = append_audit_event(farmer, audit_evt)
        _save_json_farmer(farmers, user_email, farmer)
        return {"status": "applied", "proposal": updated_prop, "audit_event": audit_evt}


# ── Admin / Reviewer Transition Endpoints (Strict Admin Auth Required) ─────────

def _admin_transition_proposal(
    *,
    proposal_id: str,
    target_status: str,
    req: Optional[AdminProposalReviewRequest],
    x_admin_secret: Optional[str],
    authorization: Optional[str],
) -> Dict[str, Any]:
    _require_proposal_admin(x_admin_secret, authorization)
    body = req or AdminProposalReviewRequest()
    clean_id = proposal_id.strip()
    actor = safe_admin_actor(body.reviewer_label)

    if is_database_configured():
        owner_email, _ = db_find_farmer_by_unified_proposal_id(clean_id)
        if not owner_email:
            raise HTTPException(status_code=404, detail=f"Proposal '{clean_id}' was not found.")

        def _mutate(live_farmer: Dict[str, Any]):
            props = [copy.deepcopy(p) for p in (live_farmer.get("unifiedProposals") or []) if isinstance(p, dict)]
            idx = next((i for i, p in enumerate(props) if p.get("id") == clean_id), None)
            if idx is None:
                raise HTTPException(status_code=404, detail=f"Proposal '{clean_id}' was not found.")
            updated, evt = transition_proposal_status(
                proposal=props[idx],
                target_status=target_status,
                actor=actor,
                reason=body.reason or "",
            )
            props[idx] = updated
            return {
                "unifiedProposals": props,
                "proposalAuditLog": append_audit_event(live_farmer, evt),
            }, {"proposal": updated, "audit_event": evt}

        return db_atomic_mutate_farmer_proposal(owner_email, _mutate)

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, owner_email, farmer = _locate_owner_in_json(clean_id)
        props = [copy.deepcopy(p) for p in (farmer.get("unifiedProposals") or []) if isinstance(p, dict)]
        idx = next((i for i, p in enumerate(props) if p.get("id") == clean_id), None)
        if idx is None:
            raise HTTPException(status_code=404, detail=f"Proposal '{clean_id}' was not found.")
        updated, evt = transition_proposal_status(
            proposal=props[idx],
            target_status=target_status,
            actor=actor,
            reason=body.reason or "",
        )
        props[idx] = updated
        farmer["unifiedProposals"] = props
        farmer["proposalAuditLog"] = append_audit_event(farmer, evt)
        _save_json_farmer(farmers, owner_email, farmer)
        return {"proposal": updated, "audit_event": evt}


@router.post("/{proposal_id}/approve")
@router.post("/admin/{proposal_id}/approve")
def admin_approve_proposal(
    proposal_id: str,
    req: Optional[AdminProposalReviewRequest] = None,
    x_admin_secret: Optional[str] = Header(default=None, alias="X-Admin-Secret"),
    authorization: Optional[str] = Header(default=None),
):
    """
    Admin-only proposal approval. Transitions `pending` or `needs_review` -> `approved`.
    Never accepts ordinary farmer auth and never auto-applies changes to official farm state.
    """
    return _admin_transition_proposal(
        proposal_id=proposal_id,
        target_status="approved",
        req=req,
        x_admin_secret=x_admin_secret,
        authorization=authorization,
    )


@router.post("/{proposal_id}/reject")
@router.post("/admin/{proposal_id}/reject")
def admin_reject_proposal(
    proposal_id: str,
    req: AdminProposalReviewRequest,
    x_admin_secret: Optional[str] = Header(default=None, alias="X-Admin-Secret"),
    authorization: Optional[str] = Header(default=None),
):
    """Admin-only proposal rejection (requires explicit decision reason)."""
    return _admin_transition_proposal(
        proposal_id=proposal_id,
        target_status="rejected",
        req=req,
        x_admin_secret=x_admin_secret,
        authorization=authorization,
    )


@router.post("/{proposal_id}/needs-review")
@router.post("/admin/{proposal_id}/needs-review")
def admin_flag_proposal_needs_review(
    proposal_id: str,
    req: AdminProposalReviewRequest,
    x_admin_secret: Optional[str] = Header(default=None, alias="X-Admin-Secret"),
    authorization: Optional[str] = Header(default=None),
):
    """Admin-only flagging of a proposal as `needs_review` with required reason."""
    return _admin_transition_proposal(
        proposal_id=proposal_id,
        target_status="needs_review",
        req=req,
        x_admin_secret=x_admin_secret,
        authorization=authorization,
    )
