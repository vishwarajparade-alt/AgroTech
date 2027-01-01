"""AgroTech AI — Session 9 Farm Knowledge, Context Inspection & Action Safety Router."""

from __future__ import annotations

import hashlib
import math
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, Tuple

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field

from database import is_database_configured
from routers import farmer as farmer_router
from routers.farmer import get_authenticated_farmer
from services.budget_optimizer_service import EXPENSE_CATEGORIES, calculate_multi_crop_budget
from services.chat_store import list_conversations
from services.farm_knowledge_service import (
    KNOWLEDGE_CATEGORIES,
    MAX_KNOWLEDGE_ENTRIES,
    build_session9_chat_context,
    extract_farm_knowledge_entries,
    validate_and_build_knowledge_entry,
)
from services.farmer_db import db_update_farmer_profile

router = APIRouter(prefix="/api/farm-knowledge", tags=["farm knowledge"])


class KnowledgeCreateRequest(BaseModel):
    category: str = Field(..., min_length=1, max_length=48)
    title: str = Field(..., min_length=1, max_length=120)
    value: str = Field(..., min_length=1, max_length=600)
    crop_name: Optional[str] = Field(default=None, max_length=100)
    plot_id: Optional[str] = Field(default=None, max_length=64)
    plot_name: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default="", max_length=400)
    include_in_ai_context: bool = True
    confirmed: bool = False
    origin: Literal["farmer_entered", "ai_suggestion", "confirmed_decision"] = "farmer_entered"


class KnowledgeUpdateRequest(BaseModel):
    category: Optional[str] = Field(default=None, min_length=1, max_length=48)
    title: Optional[str] = Field(default=None, min_length=1, max_length=120)
    value: Optional[str] = Field(default=None, min_length=1, max_length=600)
    crop_name: Optional[str] = Field(default=None, max_length=100)
    plot_id: Optional[str] = Field(default=None, max_length=64)
    plot_name: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=400)
    include_in_ai_context: Optional[bool] = None
    confirmed: bool = False


class ConfirmedChatActionRequest(BaseModel):
    action_type: Literal["save_knowledge", "complete_seasonal_task", "add_budget_expense"]
    confirmed: bool = False
    payload: Dict[str, Any] = Field(default_factory=dict)


def _save_knowledge_for_farmer(authorization: Optional[str], mutate_fn) -> Tuple[List[Dict[str, Any]], Any]:
    """Persist farmKnowledge updates cleanly across SQLite/MySQL and JSON fallback."""
    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        existing = extract_farm_knowledge_entries(farmer)
        next_entries, result = mutate_fn(farmer, existing)
        db_update_farmer_profile(user_email, {"farmKnowledge": next_entries})
        return next_entries, result

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        existing = extract_farm_knowledge_entries(farmer)
        next_entries, result = mutate_fn(farmer, existing)
        farmer["farmKnowledge"] = next_entries
        farmers[user_email] = farmer
        if farmer.get("mobile"):
            farmers[farmer["mobile"]] = farmer
        farmer_router.save_farmers(farmers)
        return next_entries, result


@router.get("")
def list_farm_knowledge(
    category: Optional[str] = Query(default=None),
    include_excluded: bool = Query(default=True),
    authorization: Optional[str] = Header(default=None),
):
    """List the authenticated farmer's saved persistent farming knowledge entries."""
    _, _, farmer = get_authenticated_farmer(authorization)
    entries = extract_farm_knowledge_entries(farmer)
    if category:
        cat_low = category.strip().lower()
        entries = [e for e in entries if str(e.get("category") or "").lower() == cat_low]
    if not include_excluded:
        entries = [e for e in entries if e.get("include_in_ai_context", True)]
    entries.sort(key=lambda e: str(e.get("updated_at") or e.get("created_at") or ""), reverse=True)
    return {
        "entries": entries,
        "count": len(entries),
        "categories": sorted(KNOWLEDGE_CATEGORIES),
    }


@router.post("", status_code=201)
def create_farm_knowledge(
    req: KnowledgeCreateRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Create a farmer-confirmed persistent knowledge entry (blocks unconfirmed AI suggestions)."""
    entry = validate_and_build_knowledge_entry(
        category=req.category,
        title=req.title,
        value=req.value,
        crop_name=req.crop_name,
        plot_id=req.plot_id,
        plot_name=req.plot_name,
        notes=req.notes,
        include_in_ai_context=req.include_in_ai_context,
        confirmed=req.confirmed,
        origin=req.origin,
    )

    def _mutate(farmer: Dict[str, Any], existing: List[Dict[str, Any]]):
        if len(existing) >= MAX_KNOWLEDGE_ENTRIES:
            raise HTTPException(
                status_code=400,
                detail=f"Maximum of {MAX_KNOWLEDGE_ENTRIES} farm knowledge entries reached. Delete old entries first.",
            )
        # Resolve plot_name from farmer plots if plot_id is provided and plot_name empty
        if entry.get("plot_id") and not entry.get("plot_name"):
            pl = next((p for p in (farmer.get("plots") or []) if p.get("id") == entry["plot_id"]), None)
            if not pl:
                raise HTTPException(status_code=404, detail=f"Plot '{entry['plot_id']}' was not found on your farm.")
            entry["plot_name"] = pl.get("plotName")
        next_entries = [entry, *existing]
        return next_entries, entry

    next_entries, saved_entry = _save_knowledge_for_farmer(authorization, _mutate)
    return {"status": "saved", "entry": saved_entry, "entries": next_entries, "count": len(next_entries)}


@router.put("/{entry_id}")
def update_farm_knowledge(
    entry_id: str,
    req: KnowledgeUpdateRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Correct or toggle inclusion of an owned persistent farm knowledge entry."""
    clean_id = entry_id.strip()

    def _mutate(farmer: Dict[str, Any], existing: List[Dict[str, Any]]):
        target = next((e for e in existing if e.get("id") == clean_id), None)
        if not target:
            raise HTTPException(status_code=404, detail=f"Knowledge entry '{clean_id}' was not found.")
        updated = validate_and_build_knowledge_entry(
            category=req.category if req.category is not None else target.get("category", "other"),
            title=req.title if req.title is not None else target.get("title", ""),
            value=req.value if req.value is not None else target.get("value", ""),
            crop_name=req.crop_name if req.crop_name is not None else target.get("crop_name"),
            plot_id=req.plot_id if req.plot_id is not None else target.get("plot_id"),
            plot_name=req.plot_name if req.plot_name is not None else target.get("plot_name"),
            notes=req.notes if req.notes is not None else target.get("notes", ""),
            include_in_ai_context=(
                req.include_in_ai_context
                if req.include_in_ai_context is not None
                else target.get("include_in_ai_context", True)
            ),
            confirmed=req.confirmed,
            origin=target.get("source_type", "farmer_entered"),
            existing_entry=target,
        )
        next_entries = [updated if e.get("id") == clean_id else e for e in existing]
        return next_entries, updated

    next_entries, updated_entry = _save_knowledge_for_farmer(authorization, _mutate)
    return {"status": "updated", "entry": updated_entry, "entries": next_entries, "count": len(next_entries)}


@router.delete("/{entry_id}")
def delete_farm_knowledge(
    entry_id: str,
    authorization: Optional[str] = Header(default=None),
):
    """Delete an owned farm knowledge entry."""
    clean_id = entry_id.strip()

    def _mutate(_farmer: Dict[str, Any], existing: List[Dict[str, Any]]):
        next_entries = [e for e in existing if e.get("id") != clean_id]
        if len(next_entries) == len(existing):
            raise HTTPException(status_code=404, detail=f"Knowledge entry '{clean_id}' was not found.")
        return next_entries, clean_id

    next_entries, deleted_id = _save_knowledge_for_farmer(authorization, _mutate)
    return {"status": "deleted", "deleted_id": deleted_id, "entries": next_entries, "count": len(next_entries)}


@router.get("/context")
async def get_farm_ai_context_preview(
    query: str = Query(default="farm overview crops tasks harvest budget market"),
    allocation_id: Optional[str] = Query(default=None),
    plot_id: Optional[str] = Query(default=None),
    exclude_conversation_id: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
):
    """Inspect the scoped, provenance-labeled farm context retrieved for the authenticated farmer."""
    _, _, _farmer = get_authenticated_farmer(authorization)
    return await build_session9_chat_context(
        authorization=authorization,
        query=query,
        allocation_id=allocation_id,
        plot_id=plot_id,
        exclude_conversation_id=exclude_conversation_id,
        include_live_market=False,
    )


@router.get("/conversations")
def list_isolated_farmer_conversations(
    q: str = Query(default="", max_length=120),
    authorization: Optional[str] = Header(default=None),
):
    """List only the authenticated farmer's conversation history threads (separate from farm knowledge)."""
    _, user_email, _ = get_authenticated_farmer(authorization)
    owner_hash = hashlib.sha256(f"farmer:{user_email.strip().lower()}".encode("utf-8")).hexdigest()[:32]
    threads = list_conversations(farmer_router.DATA_DIR, owner_hash, q)
    return {"conversations": threads, "count": len(threads)}


@router.post("/actions/execute")
def execute_confirmed_chat_action(
    req: ConfirmedChatActionRequest,
    authorization: Optional[str] = Header(default=None),
):
    """
    Execute a proposed Farm AI action ONLY after explicit farmer confirmation (`confirmed=True`),
    enforcing Sessions 1–8 ownership and input validation before reporting success.
    """
    if not req.confirmed:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONFIRMATION_REQUIRED",
                "message": "Explicit farmer confirmation is required before modifying farm data.",
            },
        )

    payload = req.payload or {}

    if req.action_type == "save_knowledge":
        entry = validate_and_build_knowledge_entry(
            category=payload.get("category") or "confirmed_decision",
            title=payload.get("title") or "Confirmed Chat Decision",
            value=payload.get("value") or "",
            crop_name=payload.get("crop_name"),
            plot_id=payload.get("plot_id"),
            plot_name=payload.get("plot_name"),
            notes=payload.get("notes") or "Confirmed via AgroTech AI chat action",
            include_in_ai_context=True,
            confirmed=True,
            origin="confirmed_decision",
        )

        def _add_entry(_farmer: Dict[str, Any], existing: List[Dict[str, Any]]):
            return [entry, *existing][:MAX_KNOWLEDGE_ENTRIES], entry

        _, saved = _save_knowledge_for_farmer(authorization, _add_entry)
        return {
            "status": "executed",
            "action_type": "save_knowledge",
            "message": f"Saved '{saved['title']}' to your Farm Knowledge.",
            "result": saved,
        }

    if req.action_type == "complete_seasonal_task":
        task_id = str(payload.get("task_id") or "").strip()
        if not task_id:
            raise HTTPException(status_code=422, detail="task_id is required to complete a seasonal task.")

        def _mark_task_done(farmer_obj: Dict[str, Any]):
            raw = farmer_obj.get("seasonalPlan")
            if not isinstance(raw, dict) or not isinstance(raw.get("tasks"), list):
                raise HTTPException(status_code=404, detail="No seasonal tasks found on your farm.")
            tasks = list(raw["tasks"])
            found_idx = next((i for i, t in enumerate(tasks) if str(t.get("id") or "") == task_id), None)
            if found_idx is None:
                raise HTTPException(status_code=404, detail=f"Seasonal task '{task_id}' was not found on your farm.")
            now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
            updated_task = {
                **tasks[found_idx],
                "status": "completed",
                "completed_at": now_iso,
                "updated_at": now_iso,
                **({"completion_notes": str(payload["notes"])[:500]} if payload.get("notes") else {}),
            }
            tasks[found_idx] = updated_task
            next_state = {**raw, "tasks": tasks}
            return next_state, updated_task

        if is_database_configured():
            _, user_email, farmer = get_authenticated_farmer(authorization)
            next_state, updated_task = _mark_task_done(farmer)
            db_update_farmer_profile(user_email, {"seasonalPlan": next_state})
        else:
            with farmer_router._JSON_FARMERS_LOCK:
                farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
                next_state, updated_task = _mark_task_done(farmer)
                farmer["seasonalPlan"] = next_state
                farmers[user_email] = farmer
                if farmer.get("mobile"):
                    farmers[farmer["mobile"]] = farmer
                farmer_router.save_farmers(farmers)

        return {
            "status": "executed",
            "action_type": "complete_seasonal_task",
            "message": f"Marked task '{updated_task.get('title')}' as completed.",
            "result": updated_task,
        }

    # add_budget_expense
    crop_name = str(payload.get("crop_name") or "").strip()
    cat = str(payload.get("category") or "other_expenses").strip()
    try:
        amount = float(payload.get("amount"))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Expense amount must be a valid positive number.") from exc
    if not math.isfinite(amount) or amount <= 0:
        raise HTTPException(status_code=422, detail="Expense amount must be greater than 0.")
    if cat not in {c["key"] for c in EXPENSE_CATEGORIES}:
        raise HTTPException(status_code=422, detail=f"Unknown expense category '{cat}'.")

    def _log_expense(farmer_obj: Dict[str, Any]):
        plan = farmer_obj.get("budgetPlan")
        crops_input = plan.get("cropsInput") if isinstance(plan, dict) else None
        if not crops_input:
            raise HTTPException(status_code=404, detail="No saved budget plan found on your farm.")
        match_crop = next((c for c in crops_input if str(c.get("crop_name") or "").casefold() == crop_name.casefold()), None)
        if not match_crop:
            raise HTTPException(status_code=404, detail=f"No saved budget plan found for '{crop_name}'.")
        exp_entry = {
            "id": f"exp_{uuid.uuid4().hex[:10]}",
            "category": cat,
            "amount": round(amount, 2),
            "description": str(payload.get("description") or "Logged from Farm AI chat").strip()[:240],
            "paid_at": datetime.now(timezone.utc).date().isoformat(),
        }
        updated_crops = []
        for c in crops_input:
            if str(c.get("crop_name") or "").casefold() == crop_name.casefold():
                updated_crops.append({**c, "actual_expenses": [exp_entry, *(c.get("actual_expenses") or [])]})
            else:
                updated_crops.append(c)
        recalculated = calculate_multi_crop_budget(
            updated_crops,
            shared_expenses=plan.get("sharedExpenses") or [],
            state_country=farmer_obj.get("state"),
            plots=farmer_obj.get("plots") or [],
        )
        next_plan = {**plan, "cropsInput": updated_crops, "calculated": recalculated}
        return next_plan, exp_entry

    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        next_plan, exp_entry = _log_expense(farmer)
        db_update_farmer_profile(user_email, {"budgetPlan": next_plan})
    else:
        with farmer_router._JSON_FARMERS_LOCK:
            farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
            next_plan, exp_entry = _log_expense(farmer)
            farmer["budgetPlan"] = next_plan
            farmers[user_email] = farmer
            if farmer.get("mobile"):
                farmers[farmer["mobile"]] = farmer
            farmer_router.save_farmers(farmers)

    return {
        "status": "executed",
        "action_type": "add_budget_expense",
        "message": f"Recorded ₹{exp_entry['amount']:,.2f} expense for {crop_name}.",
        "result": exp_entry,
    }


# ── Session 12: Shared Community Knowledge Submission & Admin Governance ──

class SharedKnowledgeSubmitRequest(BaseModel):
    category: str = Field(default="crop_observation", max_length=40)
    title: str = Field(..., min_length=3, max_length=160)
    content: str = Field(..., min_length=15, max_length=1400)
    crop_name: Optional[str] = Field(default=None, max_length=100)
    language: str = Field(default="English", max_length=32)
    source_provider: Optional[str] = Field(default=None, max_length=64)
    source_model: Optional[str] = Field(default=None, max_length=120)
    source_type: str = Field(default="ai_assisted_farmer_submission", max_length=64)
    confirmed: bool = False


class SharedKnowledgeReviewRequest(BaseModel):
    reason: Optional[str] = Field(default="", max_length=500)
    reviewer_label: Optional[str] = Field(default="admin", max_length=80)
    title: Optional[str] = Field(default=None, max_length=160)
    content: Optional[str] = Field(default=None, max_length=1400)


def _require_shared_knowledge_admin(
    x_admin_secret: Optional[str] = None,
    authorization: Optional[str] = None,
) -> None:
    from services.gmail_oauth_service import verify_admin_secret

    supplied = farmer_router._extract_admin_secret(x_admin_secret, authorization, None)
    verify_admin_secret(supplied)


def _public_approved_projection(entry: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": entry.get("id"),
        "category": entry.get("category"),
        "crop_name": entry.get("crop_name"),
        "title": entry.get("title"),
        "content": entry.get("content"),
        "language": entry.get("language"),
        "status": entry.get("status"),
        "version": entry.get("version"),
        "source_type": entry.get("source_type"),
        "source_provider": entry.get("source_provider"),
        "source_model": entry.get("source_model"),
        "reviewed_at": entry.get("reviewed_at"),
        "learning_mode": entry.get("learning_mode", "rag_retrieval_only_not_model_training"),
    }


@router.post("/shared/submit", status_code=201)
def submit_shared_community_knowledge(
    req: SharedKnowledgeSubmitRequest,
    authorization: Optional[str] = Header(default=None),
):
    """
    Allow an authenticated farmer to submit a redacted, confirmed farming tip or verified
    chat insight into the admin review queue (never auto-published, never trains LLM weights).
    """
    from services.farm_knowledge_service import submit_shared_knowledge_candidate

    _, user_email, farmer = get_authenticated_farmer(authorization)
    candidate = submit_shared_knowledge_candidate(
        user_email=user_email,
        farmer=farmer,
        category=req.category,
        title=req.title,
        content=req.content,
        crop_name=req.crop_name,
        language=req.language,
        source_provider=req.source_provider,
        source_model=req.source_model,
        source_type=req.source_type,
        confirmed=req.confirmed,
    )
    return {
        "status": "submitted_pending_review",
        "learning_architecture": "rag_only_not_model_training",
        "message": (
            "Submitted for AgroTech Admin verification before any RAG retrieval use. "
            "Private profile details were stripped and base AI models are not retrained."
        ),
        "candidate": candidate,
    }


@router.get("/shared/my-submissions")
def list_my_shared_submissions(
    status: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
):
    """List only the authenticated farmer's own shared-knowledge submissions and review statuses."""
    from services.farm_knowledge_service import _farmer_owner_hash, list_shared_knowledge_candidates

    _, user_email, _ = get_authenticated_farmer(authorization)
    owner_hash = _farmer_owner_hash(user_email)
    items = list_shared_knowledge_candidates(status=status, submitted_by_hash=owner_hash)
    return {
        "submissions": items,
        "count": len(items),
        "learning_architecture": "rag_only_not_model_training",
    }


@router.get("/shared/approved")
def list_approved_shared_knowledge(
    crop_name: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
):
    """List admin-approved shared agricultural knowledge active in AgroTech Guide RAG."""
    from services.farm_knowledge_service import list_shared_knowledge_candidates

    items = list_shared_knowledge_candidates(status="approved", crop_name=crop_name, category=category)
    approved_only = [
        _public_approved_projection(item)
        for item in items
        if item.get("status") == "approved" and item.get("approved_for_rag") is True
    ]
    return {
        "entries": approved_only,
        "count": len(approved_only),
        "learning_architecture": "rag_only_not_model_training",
        "note": "Approved entries support retrieval-augmented generation (RAG) only; AI models are not retrained on user conversations.",
    }


@router.get("/admin/candidates")
def admin_list_shared_candidates(
    status: Optional[str] = Query(default="pending"),
    crop_name: Optional[str] = Query(default=None),
    x_admin_secret: Optional[str] = Header(default=None, alias="X-Admin-Secret"),
    authorization: Optional[str] = Header(default=None),
):
    """Admin-only queue of shared community knowledge candidates."""
    from services.farm_knowledge_service import list_shared_knowledge_candidates

    _require_shared_knowledge_admin(x_admin_secret, authorization)
    items = list_shared_knowledge_candidates(status=status, crop_name=crop_name)
    return {
        "candidates": items,
        "count": len(items),
        "filter_status": status,
        "learning_architecture": "rag_only_not_model_training",
    }


@router.get("/admin/candidates/{candidate_id}")
def admin_get_shared_candidate_detail(
    candidate_id: str,
    x_admin_secret: Optional[str] = Header(default=None, alias="X-Admin-Secret"),
    authorization: Optional[str] = Header(default=None),
):
    """Admin-only inspection of a candidate including its full revision history."""
    from services.farm_knowledge_service import get_shared_knowledge_candidate

    _require_shared_knowledge_admin(x_admin_secret, authorization)
    candidate = get_shared_knowledge_candidate(candidate_id)
    return {"candidate": candidate}


@router.post("/admin/candidates/{candidate_id}/approve")
def admin_approve_shared_candidate(
    candidate_id: str,
    req: Optional[SharedKnowledgeReviewRequest] = None,
    x_admin_secret: Optional[str] = Header(default=None, alias="X-Admin-Secret"),
    authorization: Optional[str] = Header(default=None),
):
    """Admin-only approval making a sanitized candidate eligible for RAG retrieval."""
    from services.farm_knowledge_service import review_shared_knowledge_candidate

    _require_shared_knowledge_admin(x_admin_secret, authorization)
    body = req or SharedKnowledgeReviewRequest()
    updated = review_shared_knowledge_candidate(
        candidate_id=candidate_id,
        decision="approve",
        reviewer_id=(body.reviewer_label or "admin").strip() or "admin",
        reason=body.reason or "",
        edited_title=body.title,
        edited_content=body.content,
    )
    return {
        "status": "approved",
        "learning_architecture": "rag_only_not_model_training",
        "candidate": updated,
    }


@router.post("/admin/candidates/{candidate_id}/reject")
def admin_reject_shared_candidate(
    candidate_id: str,
    req: SharedKnowledgeReviewRequest,
    x_admin_secret: Optional[str] = Header(default=None, alias="X-Admin-Secret"),
    authorization: Optional[str] = Header(default=None),
):
    """Admin-only rejection (requires explicit decision reason; entry never enters RAG)."""
    from services.farm_knowledge_service import review_shared_knowledge_candidate

    _require_shared_knowledge_admin(x_admin_secret, authorization)
    updated = review_shared_knowledge_candidate(
        candidate_id=candidate_id,
        decision="reject",
        reviewer_id=(req.reviewer_label or "admin").strip() or "admin",
        reason=req.reason or "",
    )
    return {
        "status": "rejected",
        "candidate": updated,
    }

