"""AgroTech AI — Session 9 Farm AI & Persistent Knowledge Service.

Provides:
- Farmer-owned persistent farming knowledge management (preferred crops, district location,
  acreage, irrigation, varieties, confirmed decisions, crop observations, exclusions) with
  strict confirmation requirements (never turning unconfirmed AI suggestions into truth).
- Question-scoped, privacy-safe farm context retrieval across Profiles, Plots, Allocations,
  Crop Intelligence, Budgets/Expenses, Seasonal Tasks, Disease History, Harvests, and Markets.
- Strict separation between verified references, farmer inputs, non-guaranteed estimates,
  missing/unavailable fields, and unconfirmed past conversation snippets.
- Confirmation-gated AI action proposal & safe execution backed by existing Sessions 1–8 APIs.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from fastapi import HTTPException

from routers import farmer as farmer_router
from services.chat_store import get_conversation, list_conversations
from services.crop_intelligence_service import CATALOG_ITEMS, resolve_catalog_crop
from services.disease_health_service import (
    list_farmer_diagnosis_history,
    resolve_authenticated_farmer_optional,
)
from services.farm_financial_report_service import (
    build_budget_vs_actual_report,
    build_farm_financial_overview,
)
from services.farmer_db import build_farm_dashboard_summary
from services.harvest_planner_service import build_harvest_dashboard_summary
from services.market_intelligence_service import fetch_live_mandi_prices, get_active_data_gov_key
from services.seasonal_planner_service import build_tasks_dashboard_summary

KNOWLEDGE_CATEGORIES: Set[str] = {
    "preferred_crop",
    "location",
    "acreage",
    "irrigation",
    "variety",
    "preference",
    "confirmed_decision",
    "crop_observation",
    "soil",
    "other",
}

MAX_KNOWLEDGE_ENTRIES = 60

_PII_REDACT_PATTERNS = [
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[redacted-email]"),
    (re.compile(r"(?:\+?91[-\s]?)?[6-9]\d{9}\b"), "[redacted-phone]"),
]


def _redact_pii(text: str) -> str:
    cleaned = str(text or "")
    for pat, repl in _PII_REDACT_PATTERNS:
        cleaned = pat.sub(repl, cleaned)
    return cleaned


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def extract_farm_knowledge_entries(farmer: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = farmer.get("farmKnowledge")
    if not isinstance(raw, list):
        return []
    return [dict(item) for item in raw if isinstance(item, dict) and item.get("id")]


def validate_and_build_knowledge_entry(
    *,
    category: str,
    title: str,
    value: str,
    crop_name: Optional[str] = None,
    plot_id: Optional[str] = None,
    plot_name: Optional[str] = None,
    notes: Optional[str] = "",
    include_in_ai_context: bool = True,
    confirmed: bool = False,
    origin: str = "farmer_entered",
    existing_entry: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Validate and construct a persistent farm knowledge record; blocks unconfirmed AI suggestions."""
    if origin == "ai_suggestion" and not confirmed:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONFIRMATION_REQUIRED",
                "message": "AI suggestions cannot become saved farming knowledge without explicit farmer confirmation.",
            },
        )
    if not confirmed:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONFIRMATION_REQUIRED",
                "message": "Please explicitly confirm before saving or updating persistent farm knowledge.",
            },
        )

    cat = str(category or "").strip().lower()
    if cat not in KNOWLEDGE_CATEGORIES:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported knowledge category '{category}'. Allowed: {sorted(KNOWLEDGE_CATEGORIES)}.",
        )

    clean_title = " ".join(str(title or "").split()).strip()[:120]
    clean_value = " ".join(str(value or "").split()).strip()[:600]
    if not clean_title or not clean_value:
        raise HTTPException(status_code=422, detail="Both title and value are required for a farm knowledge entry.")

    now_iso = _now_iso()
    source_type = "confirmed_decision" if cat == "confirmed_decision" or origin == "confirmed_decision" else "farmer_entered"
    return {
        "id": existing_entry["id"] if existing_entry else f"fk_{uuid.uuid4().hex[:12]}",
        "category": cat,
        "title": clean_title,
        "value": clean_value,
        "crop_name": " ".join(str(crop_name or "").split()).strip()[:100] or None,
        "plot_id": str(plot_id or "").strip()[:64] or None,
        "plot_name": " ".join(str(plot_name or "").split()).strip()[:120] or None,
        "notes": " ".join(str(notes or "").split()).strip()[:400],
        "include_in_ai_context": bool(include_in_ai_context),
        "confirmed": True,
        "source_type": source_type,
        "created_at": existing_entry.get("created_at", now_iso) if existing_entry else now_iso,
        "updated_at": now_iso,
    }


def classify_question_intents(query: str) -> Set[str]:
    """Identify specific agricultural & farm-record intents to avoid dumping the entire database."""
    q = (query or "").casefold()
    intents: Set[str] = set()

    if re.search(r"\b(grow|growing|crop|acre|acres|land|plot|allocated|allocation|hectare|sow|variety|plan)\b|पीक|फसल|एकर|जमीन", q):
        intents.add("crops_and_acreage")
    if re.search(r"\b(task|tasks|pending|overdue|schedule|due|today|spraying|fertiliz|weeding|irrigat|stage|planner)\b|काम|कार्य|सिंचन", q):
        intents.add("tasks")
    if re.search(r"\b(disease|sick|pest|leaf|spot|blight|health|attention|symptom|yellow|curl|fung|rot|virus)\b|रोग|कीड|बीमारी", q):
        intents.add("crop_health")
    if re.search(r"\b(harvest|harvested|yield|picking|maturity|ready|storage|round|production|damage|wastage)\b|काढणी|उत्पादन|कटाई", q):
        intents.add("harvest")
    if re.search(r"\b(market|mandi|price|modal|sell|selling|rate|apmc|watchlist|quintal|buyer)\b|बाजार|भाव|मंडी", q):
        intents.add("market")
    if re.search(r"\b(budget|expense|expenses|spent|spend|cost|profit|revenue|investment|money|rupee|break.?even)\b|खर्च|बजट|नफा", q):
        intents.add("budget_expenses")
    if re.search(r"\b(earn|earned|profit|loss|income|sale|sales|sold|unsold|transport|commission|per acre|planned budget|actual|financial)\b|उत्पन्न|विक्री|नफा|तोटा", q):
        intents.add("financial")
    if re.search(r"\b(compar|previous|last plan|revision|vs|versus|difference|change)\b|तुलना|मागील", q):
        intents.add("plan_comparison")
    if re.search(r"\b(missing|incomplete|gap|check before|checklist|forgot|needed|lacking|ready)\b|काय राहिले|कमी", q):
        intents.add("missing_info")
    if re.search(r"\b(rotat|next season|intercrop|follow.?up crop|soil health)\b|फेरपालट|चक्र", q):
        intents.add("rotation")

    if not intents:
        intents.add("overview")
    return intents


def _detect_mentioned_crops(query: str, farmer: Dict[str, Any]) -> Set[str]:
    q = (query or "").casefold()
    matched: Set[str] = set()
    for alloc in farmer.get("allocations") or []:
        cname = str(alloc.get("cropName") or "").strip()
        if cname and cname.casefold() in q:
            matched.add(cname.casefold())
    for item in CATALOG_ITEMS:
        cname = str(item.get("name") or "").strip()
        base = re.sub(r"\s*\(.*?\)", "", cname).strip()
        if base and len(base) >= 3 and re.search(rf"\b{re.escape(base.casefold())}\b", q):
            matched.add(base.casefold())
    return matched


def _farmer_owner_hash(user_email: str) -> str:
    raw_scope = f"farmer:{user_email.strip().lower()}"
    return hashlib.sha256(raw_scope.encode("utf-8")).hexdigest()[:32]


def retrieve_relevant_conversation_memory(
    *,
    data_dir: Path,
    user_email: Optional[str],
    query: str,
    crop_hints: Optional[Set[str]] = None,
    exclude_conversation_id: Optional[str] = None,
    max_snippets: int = 3,
) -> List[Dict[str, Any]]:
    """
    Selectively retrieve concise relevant exchanges from the authenticated farmer's prior
    conversations without blindly injecting every past message or mixing other users' threads.
    """
    if not user_email:
        return []

    owner_key = _farmer_owner_hash(user_email)
    threads = list_conversations(data_dir, owner_key, "")
    if not threads:
        return []

    q_tokens = {w for w in re.findall(r"[a-zA-Z0-9\u0900-\u097F]{3,}", (query or "").casefold())}
    if crop_hints:
        q_tokens.update(crop_hints)

    scored: List[Tuple[float, Dict[str, Any]]] = []
    for summary in threads[:10]:
        cid = summary.get("id")
        if not cid or (exclude_conversation_id and cid == exclude_conversation_id):
            continue
        try:
            conv = get_conversation(data_dir, owner_key, cid)
        except HTTPException:
            continue

        msgs = conv.get("messages") or []
        for idx, msg in enumerate(msgs):
            if msg.get("role") != "user":
                continue
            u_text = _redact_pii(str(msg.get("content") or "").strip())
            if not u_text:
                continue
            a_text = ""
            if idx + 1 < len(msgs) and msgs[idx + 1].get("role") == "assistant":
                a_text = _redact_pii(str(msgs[idx + 1].get("content") or "").strip())

            combined = f"{u_text} {a_text}".casefold()
            overlap = sum(1 for tok in q_tokens if tok in combined) if q_tokens else 0
            recency_boost = 0.25 if idx >= max(0, len(msgs) - 4) else 0.0
            if overlap > 0 or not q_tokens:
                scored.append(
                    (
                        float(overlap) + recency_boost,
                        {
                            "conversation_id": cid,
                            "conversation_title": conv.get("title") or "Previous Chat",
                            "updated_at": conv.get("updated_at"),
                            "farmer_question": u_text[:180],
                            "assistant_note": a_text[:220] if a_text else "",
                            "confirmed": False,
                        },
                    )
                )

    scored.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in scored[:max_snippets]]


def _select_relevant_knowledge(
    entries: List[Dict[str, Any]],
    *,
    query: str,
    crop_hints: Set[str],
    allocation_crop: Optional[str] = None,
    plot_id: Optional[str] = None,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    active_entries = [e for e in entries if e.get("include_in_ai_context", True)]
    if not active_entries:
        return []

    q_low = (query or "").casefold()
    q_tokens = {w for w in re.findall(r"[a-zA-Z0-9\u0900-\u097F]{3,}", q_low)}

    def _score(entry: Dict[str, Any]) -> Tuple[int, str]:
        score = 1
        ecrop = str(entry.get("crop_name") or "").casefold()
        eplot = str(entry.get("plot_id") or "")
        ebody = f"{entry.get('title', '')} {entry.get('value', '')} {entry.get('notes', '')}".casefold()
        if allocation_crop and ecrop and allocation_crop.casefold() in ecrop:
            score += 6
        if plot_id and eplot and plot_id == eplot:
            score += 6
        if ecrop and any(c in ecrop for c in crop_hints):
            score += 5
        score += sum(2 for tok in q_tokens if tok in ebody or tok in ecrop)
        if entry.get("category") in {"confirmed_decision", "irrigation", "location", "preferred_crop"}:
            score += 1
        return (score, str(entry.get("updated_at") or ""))

    ranked = sorted(active_entries, key=_score, reverse=True)
    return ranked[:limit]


def detect_proposed_chat_action(query: str, farmer: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """
    Detect explicit action intent in chat without mutating farm state.
    Returns a confirmation-required proposal so the farmer must explicitly approve via API/UI.
    """
    if not farmer:
        return None
    raw = (query or "").strip()
    low = raw.casefold()

    # Pattern 1: Explicitly save / remember a farming fact or preference
    remember_match = re.match(
        r"^(?:please\s+)?(?:save|remember|record\s+preference|add\s+to\s+(?:my\s+)?(?:farm\s+)?knowledge)\s*(?:that|:|-)?\s+(.+)$",
        raw,
        flags=re.IGNORECASE,
    )
    if remember_match and len(remember_match.group(1).strip()) >= 5:
        fact_text = remember_match.group(1).strip()[:400]
        return {
            "action_type": "save_knowledge",
            "title": "Save Farmer Knowledge Note",
            "description": f"Save '{fact_text}' into your confirmed Farm Knowledge base.",
            "requires_confirmation": True,
            "payload": {
                "category": "preference",
                "title": "Farmer Chat Note",
                "value": fact_text,
            },
        }

    # Pattern 2: Explicitly ask to mark a pending seasonal task completed
    if re.search(r"\b(mark|complete|finish|done)\b.*\btask\b|\btask\b.*\b(done|completed)\b", low):
        tasks = ((farmer.get("seasonalPlan") or {}).get("tasks") or []) if isinstance(farmer.get("seasonalPlan"), dict) else []
        pending_tasks = [t for t in tasks if (t.get("status") or "pending") != "completed"]
        matched_task = None
        for t in pending_tasks:
            t_title = str(t.get("title") or "").strip()
            if t_title and (t_title.casefold() in low or str(t.get("id") or "") in raw):
                matched_task = t
                break
        if matched_task:
            return {
                "action_type": "complete_seasonal_task",
                "title": "Complete Seasonal Task",
                "description": f"Mark task '{matched_task.get('title')}' ({matched_task.get('crop_name', 'Farm')}) as completed.",
                "requires_confirmation": True,
                "payload": {
                    "task_id": matched_task.get("id"),
                    "task_title": matched_task.get("title"),
                    "crop_name": matched_task.get("crop_name"),
                },
            }

    return None


async def build_session9_chat_context(
    *,
    authorization: Optional[str],
    query: str,
    allocation_id: Optional[str] = None,
    plot_id: Optional[str] = None,
    exclude_conversation_id: Optional[str] = None,
    include_live_market: bool = True,
) -> Dict[str, Any]:
    """
    Retrieve authenticated farmer's selective, provenance-labeled farm context and conversation
    memory for Session 9 Farm AI. Never fabricates missing records or leaks another farmer's data.
    """
    uid, user_email, farmer = resolve_authenticated_farmer_optional(authorization)
    if not farmer:
        return {
            "authenticated": False,
            "context_text": "",
            "sources": [],
            "provenance_items": [],
            "missing_items": ["Authenticated farmer profile unavailable (log in to personalize using your farm plots, crops, budget, harvest, and watchlists)."],
            "used_knowledge_count": 0,
            "memory_snippets_count": 0,
            "proposed_action": None,
        }

    intents = classify_question_intents(query)
    crop_hints = _detect_mentioned_crops(query, farmer)
    summary = build_farm_dashboard_summary(farmer)
    plots = summary["plots"]
    allocations = summary["allocations"]

    # Filter allocations selectively when allocation_id / plot_id or crop name is targeted
    selected_allocs = allocations
    selected_alloc_crop = None
    if allocation_id:
        selected_allocs = [a for a in allocations if str(a.get("id") or "") == allocation_id]
        if selected_allocs:
            selected_alloc_crop = selected_allocs[0].get("cropName")
    elif plot_id:
        selected_allocs = [a for a in allocations if str(a.get("plotId") or "") == plot_id]
    elif crop_hints and "crops_and_acreage" not in intents and "overview" not in intents and "missing_info" not in intents:
        crop_filtered = [
            a for a in allocations if any(h in str(a.get("cropName") or "").casefold() for h in crop_hints)
        ]
        if crop_filtered:
            selected_allocs = crop_filtered

    farmer_inputs_lines: List[str] = []
    verified_ref_lines: List[str] = []
    estimates_lines: List[str] = []
    missing_items: List[str] = []
    provenance_items: List[Dict[str, Any]] = []
    sources: List[str] = []

    # 1. Core Farm Profile & Plots (strictly non-PII: district/state only, never email/mobile/GPS coords)
    loc = summary["location"]
    district_state = ", ".join(p for p in [loc.get("district"), loc.get("state")] if p) or "District not set"
    sw = summary["soilAndWater"]
    farmer_inputs_lines.append(
        f"- Location (district/state only): {district_state} | Season: {summary.get('season') or 'Not set'}"
    )
    if summary.get("totalAcres") is not None:
        farmer_inputs_lines.append(
            f"- Land Summary: Total {summary['totalAcres']} acres | Occupied {summary['occupiedAcres']} acres | Remaining {summary['remainingAcres']} acres across {summary['plotCount']} plot(s)"
        )
    else:
        missing_items.append("Total farm acreage is not recorded in your Farm Profile.")

    sw_parts = [
        f"Soil: {sw['soilType']}" if sw.get("soilType") else "",
        f"Water: {sw['waterAvailability']}" if sw.get("waterAvailability") else "",
        f"Source: {sw['waterSource']}" if sw.get("waterSource") else "",
        f"Irrigation: {sw['irrigationFacilities']}" if sw.get("irrigationFacilities") else "",
    ]
    if any(sw_parts):
        farmer_inputs_lines.append("- Soil & Water Setup: " + " | ".join(p for p in sw_parts if p))
    else:
        missing_items.append("Soil type and irrigation arrangement are not recorded.")

    if plots and ("crops_and_acreage" in intents or "overview" in intents or plot_id):
        plot_str = "; ".join(
            f"{p.get('plotName')} ({p.get('acres')} ac, {p.get('soilType') or 'soil unset'})" for p in plots[:6]
        )
        farmer_inputs_lines.append(f"- Farm Plots: {plot_str}")

    if selected_allocs:
        alloc_strs = []
        for a in selected_allocs[:8]:
            s_date = a.get("plantingDate") or "sowing date missing"
            alloc_strs.append(
                f"{a.get('cropName')}{(' (' + a['variety'] + ')') if a.get('variety') else ''}: "
                f"{a.get('allocatedAcres')} ac on {a.get('plotName') or 'Unassigned plot'} "
                f"[Status: {a.get('cropStatus') or 'planned'}, Stage: {a.get('currentGrowthStage') or 'unset'}, Sowing: {s_date}]"
            )
            if not a.get("plantingDate"):
                missing_items.append(f"Sowing date is missing for {a.get('cropName')}.")
        farmer_inputs_lines.append("- Crop Allocations: " + "; ".join(alloc_strs))
        sources.append("Farm Profile & Allocations")
        provenance_items.append({
            "label": "Farm Profile & Allocations",
            "category": "farm_profile",
            "provenance_type": "farmer_input",
            "summary": f"{len(selected_allocs)} crop allocation(s), {summary['plotCount']} plot(s)",
        })
    else:
        missing_items.append("No active or planned crop allocations are recorded yet.")

    # 2. Persistent Saved Farm Knowledge (confirmed entries with include_in_ai_context=True only)
    all_knowledge = extract_farm_knowledge_entries(farmer)
    rel_knowledge = _select_relevant_knowledge(
        all_knowledge,
        query=query,
        crop_hints=crop_hints,
        allocation_crop=selected_alloc_crop,
        plot_id=plot_id,
    )
    saved_knowledge_lines: List[str] = []
    if rel_knowledge:
        for k in rel_knowledge:
            crop_tag = f" [Crop: {k['crop_name']}]" if k.get("crop_name") else ""
            plot_tag = f" [Plot: {k['plot_name']}]" if k.get("plot_name") else ""
            date_tag = str(k.get("updated_at") or "")[:10]
            saved_knowledge_lines.append(
                f"- [{k.get('source_type', 'farmer_entered')} | {k.get('category')} | {date_tag}]{crop_tag}{plot_tag} {k['title']}: {k['value']}"
            )
        sources.append(f"Saved Farm Knowledge ({len(rel_knowledge)})")
        provenance_items.append({
            "label": f"Saved Farm Knowledge ({len(rel_knowledge)})",
            "category": "farm_knowledge",
            "provenance_type": "farmer_input",
            "summary": f"{len(rel_knowledge)} confirmed entry/entries applied",
        })

    # 3. Seasonal Planner & Daily Tasks
    seasonal_raw = farmer.get("seasonalPlan") if isinstance(farmer.get("seasonalPlan"), dict) else None
    if seasonal_raw and (seasonal_raw.get("planners") or seasonal_raw.get("tasks")):
        if intents & {"tasks", "crops_and_acreage", "crop_health", "harvest", "missing_info", "overview"}:
            planners_map = seasonal_raw.get("planners") if isinstance(seasonal_raw.get("planners"), dict) else {}
            tasks = seasonal_raw.get("tasks") if isinstance(seasonal_raw.get("tasks"), list) else []
            if allocation_id:
                tasks = [t for t in tasks if t.get("allocation_id") == allocation_id]
            elif crop_hints and "tasks" not in intents:
                tasks = [t for t in tasks if any(h in str(t.get("crop_name") or "").casefold() for h in crop_hints)] or tasks

            tsum = build_tasks_dashboard_summary(planners_map, tasks)
            overdue = tsum.get("overdue_tasks") or []
            today_t = tsum.get("today_tasks") or []
            upcoming_t = tsum.get("upcoming_tasks") or []
            completed_t = tsum.get("completed_tasks") or []
            pending_preview = "; ".join(
                f"{t.get('title')} ({t.get('crop_name')}, due {t.get('recommended_date')})"
                for t in (overdue + today_t + upcoming_t)[:5]
            )
            farmer_inputs_lines.append(
                f"- Seasonal Tasks Status: {len(overdue)} overdue, {len(today_t)} due today, {len(upcoming_t)} upcoming pending, {len(completed_t)} completed."
                + (f" Next/Pending: {pending_preview}" if pending_preview else "")
            )
            sources.append(f"Seasonal Tasks ({len(overdue) + len(today_t) + len(upcoming_t)} pending)")
            provenance_items.append({
                "label": "Seasonal Planner & Tasks",
                "category": "seasonal_planner",
                "provenance_type": "farmer_input",
                "summary": f"{len(overdue)} overdue, {len(today_t)} today, {len(upcoming_t)} upcoming",
            })
    elif allocations:
        missing_items.append("Seasonal crop planner / daily task schedule has not been generated yet.")

    # 4. Budget Plans, Expenses & Plan Revision Comparisons
    budget_plan = farmer.get("budgetPlan") if isinstance(farmer.get("budgetPlan"), dict) else None
    budget_revs = farmer.get("budgetRevisions") if isinstance(farmer.get("budgetRevisions"), list) else []
    if budget_plan and (intents & {"budget_expenses", "plan_comparison", "missing_info", "crops_and_acreage", "overview"}):
        calc = budget_plan.get("calculated") if isinstance(budget_plan.get("calculated"), dict) else {}
        inv = calc.get("total_farm_investment")
        act_spent = calc.get("actual_spent_total")
        exp_rev = (calc.get("total_expected_revenue") or {}).get("total")
        est_profit = (calc.get("overall_estimated_profit") or {}).get("total")
        farmer_inputs_lines.append(
            f"- Recorded Budget Plan (v{budget_plan.get('version', 1)}, saved {str(budget_plan.get('savedAt') or '')[:10]}): "
            f"Planned Investment: {f'₹{inv:,.0f}' if inv is not None else 'Not set'} | "
            f"Actual Recorded Spend: {f'₹{act_spent:,.0f}' if act_spent is not None else '₹0'}"
        )
        # Log crop-wise actual expenses if present
        crop_budgets = calc.get("crop_budgets") or []
        exp_details = []
        for cb in crop_budgets[:4]:
            cname = cb.get("crop_name")
            if act_list := (cb.get("actual_expenses") or []):
                total_c_act = sum(float(x.get("amount") or 0) for x in act_list)
                exp_details.append(f"{cname}: ₹{total_c_act:,.0f} across {len(act_list)} entry/entries")
        if exp_details:
            farmer_inputs_lines.append("- Actual Logged Crop Expenses: " + "; ".join(exp_details))

        if exp_rev is not None or est_profit is not None:
            estimates_lines.append(
                f"- Budget Projection (Estimated, non-guaranteed): Expected Revenue ₹{exp_rev:,.0f}" if exp_rev is not None else "- Budget Projection:"
                + (f" | Estimated Net Profit ₹{est_profit:,.0f}" if est_profit is not None else "")
            )
        sources.append(f"Budget Plan (v{budget_plan.get('version', 1)})")
        provenance_items.append({
            "label": f"Budget Plan (v{budget_plan.get('version', 1)})",
            "category": "budget",
            "provenance_type": "farmer_input",
            "summary": f"Recorded spend ₹{act_spent or 0:,.0f}",
        })

        # Plan comparison across revisions if asked or >=2 revisions exist
        if "plan_comparison" in intents and len(budget_revs) >= 2:
            revs_sorted = sorted(budget_revs, key=lambda r: str(r.get("savedAt") or ""), reverse=True)
            cur_r, prev_r = revs_sorted[0], revs_sorted[1]
            farmer_inputs_lines.append(
                f"- Plan Comparison (Current v{cur_r.get('version')} vs Previous v{prev_r.get('version')}): "
                f"Current investment ₹{cur_r.get('total_farm_investment') or 'N/A'} ({cur_r.get('note') or ''}) vs "
                f"Previous investment ₹{prev_r.get('total_farm_investment') or 'N/A'} ({prev_r.get('note') or ''})."
            )
        elif "plan_comparison" in intents and len(budget_revs) < 2:
            missing_items.append("Only one saved budget revision exists; no previous saved budget revision is available to compare against.")
    elif intents & {"budget_expenses", "plan_comparison", "missing_info"}:
        missing_items.append("No saved crop-wise budget plan or recorded expense log exists yet.")

    # 4B. Session 10 Actual Sales, Financial P/L, & Unsold Harvest Inventory (Strictly Read-Only)
    if intents & {"financial", "budget_expenses", "harvest", "market", "missing_info", "overview"}:
        fin = build_farm_financial_overview(farmer, allocation_id=allocation_id)
        ov = fin["overview"]
        if ov.get("total_actual_sales_count", 0) > 0 or ov.get("total_farming_expenses") is not None:
            rev_str = f"₹{ov['total_gross_revenue']:,.2f}" if ov.get("total_gross_revenue") is not None else "No sales recorded"
            fexp_str = f"₹{ov['total_farming_expenses']:,.2f}" if ov.get("total_farming_expenses") is not None else "Not recorded"
            sexp_str = f"₹{ov['total_selling_expenses']:,.2f}" if ov.get("total_selling_expenses") is not None else "₹0.00"
            pl_str = f"₹{ov['net_profit_loss']:,.2f}" if ov.get("net_profit_loss") is not None else "Incomplete financial data"
            unsold_str = f"{ov['total_unsold_quintals']} qtl" if ov.get("total_unsold_quintals") is not None else "N/A"
            farmer_inputs_lines.append(
                f"- Actual Farm Financial Performance ({ov.get('profit_loss_label')}): "
                f"Gross Sales Revenue={rev_str} ({ov.get('total_actual_sales_count', 0)} sale(s)) | "
                f"Actual Farming Expenses={fexp_str} | Selling Expenses (Transport/Commission/Fees)={sexp_str} | "
                f"Actual Net Profit/Loss={pl_str} | Sold={ov.get('total_sold_quintals', 0)} qtl | Unsold Harvest={unsold_str}"
            )
            crop_perf_strs = []
            for cp in (fin.get("crop_performance") or [])[:5]:
                cp_pl = f"₹{cp['net_profit_loss']:,.2f}" if cp.get("net_profit_loss") is not None else "Incomplete financial data"
                cp_ppa = f" (₹{cp['profit_per_acre']:,.2f}/ac)" if cp.get("profit_per_acre") is not None else ""
                crop_perf_strs.append(
                    f"{cp['crop_name']} ({cp.get('plot_name') or 'Plot'}): Sold={cp.get('quantity_sold_quintals', 0)} qtl, "
                    f"Unsold={cp.get('remaining_unsold_quintals') if cp.get('remaining_unsold_quintals') is not None else 'N/A'} qtl, "
                    f"Net P/L={cp_pl}{cp_ppa}"
                )
            if crop_perf_strs:
                farmer_inputs_lines.append("- Crop-Wise Financial Breakdown: " + "; ".join(crop_perf_strs))
            sources.append(f"Actual Financial Ledger ({ov.get('total_actual_sales_count', 0)} sales)")
            provenance_items.append({
                "label": "Actual Financial Ledger",
                "category": "financial_reports",
                "provenance_type": "farmer_input",
                "summary": f"{ov.get('total_actual_sales_count', 0)} actual sale(s); {ov.get('profit_loss_label')}",
            })
        else:
            missing_items.append("Actual crop sales and/or cultivation expenses have not been recorded yet, so actual profit/loss cannot be calculated.")

        bva = build_budget_vs_actual_report(farmer)
        if bva.get("available") and ("financial" in intents or "budget_expenses" in intents or "plan_comparison" in intents):
            tots = bva.get("totals") or {}
            farmer_inputs_lines.append(
                f"- Budget vs Actual Summary: Planned ₹{tots.get('planned_investment') or 'N/A'} vs "
                f"Actual Recorded Spend ₹{tots.get('actual_farming_expenses') if tots.get('actual_farming_expenses') is not None else 'Not recorded'} "
                + (f"(Variance: ₹{tots['variance_amount']:+,.2f})" if tots.get("variance_amount") is not None else "(Variance unavailable)")
            )

    # 5. Crop Health & Disease Observations
    d_hist = list_farmer_diagnosis_history(
        user_id=uid,
        user_email=user_email,
        allocation_id=allocation_id,
        plot_id=plot_id,
        limit=5,
    )
    if d_hist and (intents & {"crop_health", "crops_and_acreage", "harvest", "missing_info", "overview"}):
        recent_items = []
        for rec in d_hist[:3]:
            recent_items.append(
                f"{rec.get('crop') or 'Crop'} ({rec.get('plot_name') or 'Plot'} on {str(rec.get('diagnosis_date') or '')[:10]}): "
                f"Preliminary '{rec.get('disease')}' [Not a confirmed lab diagnosis]"
            )
        farmer_inputs_lines.append("- Saved Crop Health Screenings: " + "; ".join(recent_items))
        sources.append(f"Disease History ({len(d_hist)})")
        provenance_items.append({
            "label": f"Crop Health History ({len(d_hist)})",
            "category": "disease_health",
            "provenance_type": "estimate",
            "summary": "Preliminary screening observations (requires KVK verification)",
        })

    # 6. Harvest Planners (Expected Production) vs Actual Harvest Records
    h_sum = build_harvest_dashboard_summary(farmer, disease_history=d_hist)
    h_planners = h_sum.get("planners") or []
    h_records = ((farmer.get("harvestData") or {}).get("records") or []) if isinstance(farmer.get("harvestData"), dict) else []
    if h_planners and (intents & {"harvest", "crops_and_acreage", "missing_info", "market", "overview"}):
        hp_filtered = [p for p in h_planners if not allocation_id or p.get("allocation_id") == allocation_id]
        win_lines = []
        for hp in hp_filtered[:4]:
            hw = hp.get("harvest_window") or {}
            ep = hp.get("expected_production") or {}
            mid_q = (ep.get("total_expected_quintals") or {}).get("mid")
            win_str = (
                f"{hw.get('expected_window_start')} to {hw.get('expected_window_end')}"
                if hw.get("expected_window_start")
                else "Estimated window unavailable (sowing date missing)"
            )
            win_lines.append(
                f"{hp['crop_name']}: Readiness={hp['readiness'].get('label')} | Est. Window={win_str}"
                + (f" | Est. Mid Yield={mid_q} qtl (estimate only)" if mid_q is not None else " | Yield reference missing")
            )
        if win_lines:
            estimates_lines.append("- Expected Harvest & Yield Estimates (Non-guaranteed): " + "; ".join(win_lines))
        sources.append("Harvest Planner Estimates")
        provenance_items.append({
            "label": "Harvest Readiness & Estimates",
            "category": "harvest_estimate",
            "provenance_type": "estimate",
            "summary": f"{len(hp_filtered)} crop harvest planner(s)",
        })

    if h_records and (intents & {"harvest", "market", "missing_info", "crops_and_acreage", "overview"}):
        rec_filtered = [r for r in h_records if not allocation_id or r.get("allocation_id") == allocation_id]
        if rec_filtered:
            rec_strs = [
                f"{r.get('crop_name')} Round #{r.get('round_number', 1)} ({r.get('harvest_date')}): "
                f"{r.get('actual_quantity')} {r.get('quantity_unit')} ({r.get('quality_grade')}, "
                f"damaged={r.get('damaged_quantity_quintals', 0)} qtl, wastage={r.get('wastage_quantity_quintals', 0)} qtl)"
                for r in rec_filtered[:5]
            ]
            farmer_inputs_lines.append("- Recorded Actual Harvests (Farmer-Confirmed Lots): " + "; ".join(rec_strs))
            sources.append(f"Actual Harvest Records ({len(rec_filtered)})")
            provenance_items.append({
                "label": f"Actual Harvest Records ({len(rec_filtered)})",
                "category": "actual_harvest",
                "provenance_type": "farmer_input",
                "summary": f"Total {h_sum.get('summary', {}).get('total_actual_harvest_quintals', 0)} qtl recorded",
            })
    elif intents & {"harvest", "missing_info"}:
        missing_items.append("No actual harvest lots have been recorded yet.")

    # 7. Crop Intelligence & Rotation References (Catalog-grounded verified data)
    target_crop_names = set(crop_hints)
    if selected_alloc_crop:
        target_crop_names.add(selected_alloc_crop.casefold())
    elif not target_crop_names and allocations and (intents & {"rotation", "crops_and_acreage"}):
        target_crop_names.add(str(allocations[0].get("cropName") or "").casefold())

    for cname in sorted(target_crop_names)[:3]:
        cat_item = resolve_catalog_crop(cname)
        if cat_item:
            rot = cat_item.get("rotation_benefits") or cat_item.get("crop_rotation") or ""
            harv_signs = cat_item.get("harvest_indicators") or cat_item.get("maturity_signs") or ""
            verified_ref_lines.append(
                f"- Crop Intelligence ({cat_item.get('name')}): Duration ~{cat_item.get('duration_days') or 'N/A'} days | "
                f"Water={cat_item.get('water_requirement') or 'N/A'} | Soil={cat_item.get('soil_type') or 'N/A'}"
                + (f" | Rotation={rot}" if rot else "")
                + (f" | Harvest Indicators={harv_signs}" if harv_signs else "")
            )
    if verified_ref_lines:
        sources.append("AgroTech Verified Crop Catalog")
        provenance_items.append({
            "label": "AgroTech Verified Crop Catalog",
            "category": "crop_catalog",
            "provenance_type": "verified_reference",
            "summary": f"Catalog specifications for {len(verified_ref_lines)} crop(s)",
        })

    # 8. Market Watchlist & Verified Live AGMARKNET Prices (strict: never invent live prices)
    watchlist = farmer.get("marketWatchlist") if isinstance(farmer.get("marketWatchlist"), list) else []
    if watchlist and (intents & {"market", "harvest", "overview"}):
        w_str = "; ".join(
            f"{w.get('commodity')}{(' at ' + w['market']) if w.get('market') else ''}: target ₹{w.get('target_price') or 'unset'}/{w.get('unit', 'quintal')}"
            for w in watchlist[:4]
        )
        farmer_inputs_lines.append(f"- Saved Market Watchlist: {w_str}")
        sources.append(f"Market Watchlist ({len(watchlist)})")

    if include_live_market and "market" in intents:
        mkt_commodity = selected_alloc_crop or (next(iter(crop_hints)) if crop_hints else None) or (allocations[0].get("cropName") if allocations else None)
        if mkt_commodity:
            if get_active_data_gov_key():
                try:
                    live = await fetch_live_mandi_prices(
                        commodity=mkt_commodity,
                        state=loc.get("state") or None,
                        district=loc.get("district") or None,
                        target_unit="quintal",
                        limit=15,
                    )
                    recs = live.get("records") or []
                    if recs:
                        top_quotes = "; ".join(
                            f"{r['market']} ({r.get('district', '')}): modal ₹{r['modal_price']}/{r['source_unit']} on {r['arrival_date']}"
                            for r in recs[:4]
                        )
                        verified_ref_lines.append(f"- Live AGMARKNET Mandi Quotes ({mkt_commodity}): {top_quotes}")
                        sources.append("AGMARKNET Live Mandi Feed")
                        provenance_items.append({
                            "label": "AGMARKNET Live Mandi Feed",
                            "category": "market_live",
                            "provenance_type": "verified_reference",
                            "summary": f"{len(recs)} verified market quote(s)",
                        })
                    else:
                        missing_items.append(f"No matching live AGMARKNET mandi quotes found for {mkt_commodity} in {district_state}.")
                except Exception:
                    missing_items.append(f"Live AGMARKNET mandi prices for {mkt_commodity} could not be fetched right now.")
            else:
                missing_items.append("Live AGMARKNET mandi price feed is unconfigured (DATA_GOV_IN_API_KEY not set); do not invent live market rates.")

    # 9. Selective Conversation Memory (authenticated farmer only, separated from confirmed facts)
    memory_snippets = retrieve_relevant_conversation_memory(
        data_dir=farmer_router.DATA_DIR,
        user_email=user_email,
        query=query,
        crop_hints=crop_hints,
        exclude_conversation_id=exclude_conversation_id,
    )
    memory_lines: List[str] = []
    if memory_snippets:
        for sn in memory_snippets:
            memory_lines.append(
                f"- [Prior Thread: '{sn['conversation_title']}'] Farmer asked: \"{sn['farmer_question']}\""
                + (f" | Past AI reply snippet: \"{sn['assistant_note']}\"" if sn.get("assistant_note") else "")
            )
        sources.append(f"Conversation Memory ({len(memory_snippets)})")
        provenance_items.append({
            "label": f"Past Conversation Memory ({len(memory_snippets)})",
            "category": "conversation_memory",
            "provenance_type": "memory",
            "summary": "Unconfirmed prior dialogue snippets retrieved for continuity",
        })

    # Deduplicate missing_items preserving order
    dedup_missing: List[str] = []
    for m in missing_items:
        if m not in dedup_missing:
            dedup_missing.append(m)

    sections: List[str] = []
    if farmer_inputs_lines:
        sections.append("[FARMER-ENTERED PROFILE & CONFIRMED RECORDS]\n" + "\n".join(farmer_inputs_lines))
    if saved_knowledge_lines:
        sections.append("[SAVED FARM KNOWLEDGE (EXPLICITLY CONFIRMED BY FARMER)]\n" + "\n".join(saved_knowledge_lines))
    if verified_ref_lines:
        sections.append("[VERIFIED SYSTEM / CATALOG / AGMARKNET REFERENCES]\n" + "\n".join(verified_ref_lines))
    if estimates_lines:
        sections.append("[ESTIMATES & SCREENINGS — NOT GUARANTEED FACTS]\n" + "\n".join(estimates_lines))
    if dedup_missing:
        sections.append("[UNAVAILABLE / MISSING FARM INFORMATION — REPORT HONESTLY, NEVER INVENT]\n" + "\n".join(f"- {m}" for m in dedup_missing))
    if memory_lines:
        sections.append("[RELEVANT PAST CONVERSATION MEMORY — NOT CONFIRMED FARM RECORDS]\n" + "\n".join(memory_lines))

    proposed_action = detect_proposed_chat_action(query, farmer)

    return {
        "authenticated": True,
        "context_text": "\n\n".join(sections),
        "sources": list(dict.fromkeys(sources)),
        "provenance_items": provenance_items,
        "missing_items": dedup_missing,
        "used_knowledge_count": len(rel_knowledge),
        "total_saved_knowledge_count": len(all_knowledge),
        "memory_snippets_count": len(memory_snippets),
        "memory_snippets": memory_snippets,
        "proposed_action": proposed_action,
    }


# ── Session 12: Shared Knowledge Candidate Governance, Redaction & Admin Review ──

import json as _sk_json
import os as _sk_os
import threading as _sk_threading

_SHARED_KNOWLEDGE_LOCK = _sk_threading.RLock()
SHARED_KNOWLEDGE_FILENAME = "shared_knowledge.json"
SHARED_KNOWLEDGE_STATUSES = {"pending", "approved", "rejected"}
SHARED_KNOWLEDGE_CATEGORIES = KNOWLEDGE_CATEGORIES | {
    "disease_management",
    "harvest_practice",
    "market_insight",
    "weather_advisory",
}

_PROMPT_INJECTION_PATTERNS = [
    re.compile(r"\bignore\s+(?:all|any|previous|above|prior)\s+(?:instructions?|rules?|prompts?|guidelines?)\b", re.I),
    re.compile(r"\bdisregard\s+(?:all|previous|above|prior)\s+(?:instructions?|rules?)\b", re.I),
    re.compile(r"\boverride\s+(?:system|safety|guardrails?|rules?|instructions?)\b", re.I),
    re.compile(r"\b(?:system\s+prompt|developer\s+prompt|jailbreak)\b", re.I),
    re.compile(r"</?\s*(?:system|assistant|developer|instructions?|prompt|script)\b", re.I),
    re.compile(r"\byou\s+are\s+now\s+(?:in\s+developer|unrestricted|dan|root)\b", re.I),
    re.compile(r"\breveal\s+(?:api[\s_-]?keys?|secrets?|passwords?|tokens?|env)\b", re.I),
]

_COORD_PATTERN = re.compile(r"\b\d{1,2}\.\d{4,}\s*,\s*\d{1,3}\.\d{4,}\b")


def _resolve_shared_data_dir(data_dir: Optional[Path] = None) -> Path:
    if data_dir is not None:
        return Path(data_dir)
    return Path(farmer_router.DATA_DIR)


def _shared_knowledge_path(data_dir: Optional[Path] = None) -> Path:
    return _resolve_shared_data_dir(data_dir) / SHARED_KNOWLEDGE_FILENAME


def _load_shared_knowledge_store(data_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    path = _shared_knowledge_path(data_dir)
    with _SHARED_KNOWLEDGE_LOCK:
        if not path.exists():
            return []
        try:
            raw = _sk_json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("items"), list):
                return [x for x in raw["items"] if isinstance(x, dict)]
            if isinstance(raw, list):
                return [x for x in raw if isinstance(x, dict)]
        except Exception:
            return []
        return []


def _save_shared_knowledge_store(data_dir: Optional[Path], items: List[Dict[str, Any]]) -> None:
    path = _shared_knowledge_path(data_dir)
    with _SHARED_KNOWLEDGE_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(".json.tmp")
        payload = {
            "version": 1,
            "learning_architecture": "rag_only_not_model_training",
            "updated_at": _now_iso(),
            "items": items,
        }
        tmp_path.write_text(_sk_json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        _sk_os.replace(tmp_path, path)


def validate_safe_shared_text(text: str, field_name: str = "content") -> None:
    """Reject prompt-injection patterns or script payloads from entering community knowledge."""
    raw = str(text or "")
    for pat in _PROMPT_INJECTION_PATTERNS:
        if pat.search(raw):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "PROMPT_INJECTION_REJECTED",
                    "message": f"Shared knowledge {field_name} contains disallowed instruction-override or script syntax and was rejected.",
                },
            )


def redact_shared_knowledge_text(
    text: str,
    farmer: Optional[Dict[str, Any]] = None,
) -> tuple[str, int]:
    """
    Strip personal/farm-identifying information (emails, phones, coordinates,
    farmer name, village, taluka, street location, plot names) before shared review.
    General agronomic district/state zones are preserved only if not paired with plot/identity details.
    """
    cleaned = " ".join(str(text or "").split()).strip()
    redactions = 0

    for pat, label in (
        *[pair for pair in _PII_REDACT_PATTERNS],
        (_COORD_PATTERN, "[redacted-coordinates]"),
    ):
        updated, count = pat.subn(label, cleaned)
        if count:
            cleaned = updated
            redactions += count

    if isinstance(farmer, dict):
        sensitive_values: List[str] = []
        for k in ("name", "fullName", "email", "mobile", "phone", "village", "taluka", "address"):
            v = str(farmer.get(k) or "").strip()
            if len(v) >= 3:
                sensitive_values.append(v)
        # Redact individual words from multi-word full names (e.g. "Ramesh Kulkarni") when >=4 chars
        full_name = str(farmer.get("name") or farmer.get("fullName") or "").strip()
        for part in full_name.split():
            if len(part) >= 4:
                sensitive_values.append(part)
        for pl in farmer.get("plots") or []:
            if isinstance(pl, dict):
                pname = str(pl.get("plotName") or pl.get("name") or "").strip()
                if len(pname) >= 3:
                    sensitive_values.append(pname)

        # Deduplicate longest-first so full phrases get replaced before substrings
        seen_vals: Set[str] = set()
        ordered_vals: List[str] = []
        for val in sorted(sensitive_values, key=len, reverse=True):
            cf = val.casefold()
            if cf not in seen_vals and cf not in {"maharashtra", "india", "farmer", "farm", "plot"}:
                seen_vals.add(cf)
                ordered_vals.append(val)

        for val in ordered_vals:
            pat = re.compile(rf"(?<!\w){re.escape(val)}(?!\w)", re.I)
            updated, count = pat.subn("[redacted-private-info]", cleaned)
            if count:
                cleaned = updated
                redactions += count

    return cleaned, redactions


def _shared_fingerprint(category: str, crop_name: Optional[str], title: str, content: str) -> str:
    norm = "|".join([
        " ".join(str(category or "").casefold().split()),
        " ".join(str(crop_name or "").casefold().split()),
        " ".join(str(title or "").casefold().split()),
        " ".join(str(content or "").casefold().split()),
    ])
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:32]


def submit_shared_knowledge_candidate(
    *,
    data_dir: Optional[Path] = None,
    user_email: str,
    farmer: Optional[Dict[str, Any]],
    category: str,
    title: str,
    content: str,
    crop_name: Optional[str] = None,
    language: str = "English",
    source_provider: Optional[str] = None,
    source_model: Optional[str] = None,
    source_type: str = "ai_assisted_farmer_submission",
    confirmed: bool = False,
) -> Dict[str, Any]:
    """
    Create a pending shared-knowledge candidate ONLY after explicit confirmation,
    strict prompt-injection validation, PII/plot redaction, and duplicate blocking.
    """
    if not confirmed:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONFIRMATION_REQUIRED",
                "message": "Explicit farmer confirmation is required before submitting shared knowledge for review.",
            },
        )

    cat = str(category or "").strip().lower()
    if cat not in SHARED_KNOWLEDGE_CATEGORIES:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported knowledge category '{category}'. Allowed: {sorted(SHARED_KNOWLEDGE_CATEGORIES)}.",
        )

    validate_safe_shared_text(title, "title")
    validate_safe_shared_text(content, "content")

    clean_title, title_redactions = redact_shared_knowledge_text(title, farmer)
    clean_content, content_redactions = redact_shared_knowledge_text(content, farmer)
    clean_title = clean_title[:140].strip()
    clean_content = clean_content[:1200].strip()

    if len(clean_title) < 3 or len(clean_content) < 15:
        raise HTTPException(
            status_code=422,
            detail="Shared knowledge candidate requires a descriptive title (3+ chars) and practical content (15+ chars).",
        )

    clean_crop = " ".join(str(crop_name or "").split()).strip()[:100] or None
    fingerprint = _shared_fingerprint(cat, clean_crop, clean_title, clean_content)
    owner_hash = _farmer_owner_hash(user_email)
    now_iso = _now_iso()
    total_redactions = title_redactions + content_redactions

    with _SHARED_KNOWLEDGE_LOCK:
        items = _load_shared_knowledge_store(data_dir)
        dup = next(
            (
                item
                for item in items
                if item.get("fingerprint") == fingerprint and item.get("status") in {"pending", "approved"}
            ),
            None,
        )
        if dup:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "DUPLICATE_KNOWLEDGE_CANDIDATE",
                    "message": f"An identical or already {dup.get('status')} knowledge entry already exists (ID: {dup.get('id')}).",
                    "existing_id": dup.get("id"),
                    "existing_status": dup.get("status"),
                },
            )

        candidate = {
            "id": f"sk_{uuid.uuid4().hex[:12]}",
            "category": cat,
            "crop_name": clean_crop,
            "title": clean_title,
            "content": clean_content,
            "language": str(language or "English").strip()[:32] or "English",
            "region_state": str((farmer or {}).get("state") or "").strip()[:60] or None,
            "region_district": str((farmer or {}).get("district") or "").strip()[:60] or None,
            "status": "pending",
            "approved_for_rag": False,
            "version": 1,
            "submitted_by_hash": owner_hash,
            "submitted_at": now_iso,
            "updated_at": now_iso,
            "reviewed_at": None,
            "reviewed_by": None,
            "decision_reason": None,
            "source_type": str(source_type or "ai_assisted_farmer_submission").strip()[:64],
            "source_provider": str(source_provider or "").strip()[:64] or None,
            "source_model": str(source_model or "").strip()[:120] or None,
            "redaction_applied": total_redactions > 0,
            "redacted_fields_count": total_redactions,
            "learning_mode": "rag_retrieval_only_not_model_training",
            "fingerprint": fingerprint,
            "revisions": [
                {
                    "version": 1,
                    "action": "submitted",
                    "status": "pending",
                    "actor": f"farmer:{owner_hash[:10]}",
                    "timestamp": now_iso,
                    "note": (
                        f"Submitted for admin verification ({total_redactions} private identifier(s) redacted)."
                        if total_redactions
                        else "Submitted for admin verification after explicit preview confirmation."
                    ),
                }
            ],
        }
        items.insert(0, candidate)
        _save_shared_knowledge_store(data_dir, items)
        return candidate


def list_shared_knowledge_candidates(
    *,
    data_dir: Optional[Path] = None,
    status: Optional[str] = None,
    submitted_by_hash: Optional[str] = None,
    crop_name: Optional[str] = None,
    category: Optional[str] = None,
) -> List[Dict[str, Any]]:
    items = _load_shared_knowledge_store(data_dir)
    out = items
    if status:
        st = status.strip().lower()
        out = [i for i in out if str(i.get("status") or "").lower() == st]
    if submitted_by_hash:
        out = [i for i in out if i.get("submitted_by_hash") == submitted_by_hash]
    if crop_name:
        cf = crop_name.strip().casefold()
        out = [i for i in out if str(i.get("crop_name") or "").casefold() == cf]
    if category:
        cat_cf = category.strip().casefold()
        out = [i for i in out if str(i.get("category") or "").casefold() == cat_cf]
    return out


def get_shared_knowledge_candidate(
    candidate_id: str,
    *,
    data_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    clean_id = candidate_id.strip()
    items = _load_shared_knowledge_store(data_dir)
    match = next((i for i in items if i.get("id") == clean_id), None)
    if not match:
        raise HTTPException(status_code=404, detail=f"Shared knowledge candidate '{clean_id}' was not found.")
    return match


def review_shared_knowledge_candidate(
    *,
    data_dir: Optional[Path] = None,
    candidate_id: str,
    decision: str,
    reviewer_id: str = "admin",
    reason: str = "",
    edited_title: Optional[str] = None,
    edited_content: Optional[str] = None,
) -> Dict[str, Any]:
    clean_decision = str(decision or "").strip().lower()
    if clean_decision not in {"approve", "reject"}:
        raise HTTPException(status_code=422, detail="Review decision must be 'approve' or 'reject'.")

    clean_reason = " ".join(str(reason or "").split()).strip()[:500]
    if clean_decision == "reject" and len(clean_reason) < 5:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "REJECTION_REASON_REQUIRED",
                "message": "A clear rejection reason (at least 5 characters) is required when rejecting a candidate.",
            },
        )

    clean_id = candidate_id.strip()
    with _SHARED_KNOWLEDGE_LOCK:
        items = _load_shared_knowledge_store(data_dir)
        idx = next((i for i, item in enumerate(items) if item.get("id") == clean_id), None)
        if idx is None:
            raise HTTPException(status_code=404, detail=f"Shared knowledge candidate '{clean_id}' was not found.")

        cand = dict(items[idx])
        next_title = cand.get("title", "")
        next_content = cand.get("content", "")
        extra_redactions = 0

        if edited_title is not None:
            validate_safe_shared_text(edited_title, "title")
            next_title, r1 = redact_shared_knowledge_text(edited_title, None)
            extra_redactions += r1
            next_title = next_title[:140].strip()
        if edited_content is not None:
            validate_safe_shared_text(edited_content, "content")
            next_content, r2 = redact_shared_knowledge_text(edited_content, None)
            extra_redactions += r2
            next_content = next_content[:1200].strip()

        if len(next_title) < 3 or len(next_content) < 15:
            raise HTTPException(status_code=422, detail="Reviewed title and content cannot be empty or truncated.")

        next_status = "approved" if clean_decision == "approve" else "rejected"
        now_iso = _now_iso()
        next_version = int(cand.get("version") or 1) + 1
        revs = list(cand.get("revisions") or [])
        revs.append({
            "version": next_version,
            "action": "approved" if clean_decision == "approve" else "rejected",
            "status": next_status,
            "actor": reviewer_id,
            "timestamp": now_iso,
            "note": clean_reason or ("Approved for community RAG retrieval." if clean_decision == "approve" else "Rejected."),
            "edited": bool(edited_title is not None or edited_content is not None),
        })

        cand.update({
            "title": next_title,
            "content": next_content,
            "status": next_status,
            "approved_for_rag": clean_decision == "approve",
            "version": next_version,
            "updated_at": now_iso,
            "reviewed_at": now_iso,
            "reviewed_by": reviewer_id,
            "decision_reason": clean_reason or None,
            "redaction_applied": bool(cand.get("redaction_applied") or extra_redactions > 0),
            "redacted_fields_count": int(cand.get("redacted_fields_count") or 0) + extra_redactions,
            "fingerprint": _shared_fingerprint(cand.get("category", ""), cand.get("crop_name"), next_title, next_content),
            "revisions": revs,
        })
        items[idx] = cand
        _save_shared_knowledge_store(data_dir, items)
        return cand


def count_approved_shared_knowledge(data_dir: Optional[Path] = None) -> int:
    items = _load_shared_knowledge_store(data_dir)
    return sum(1 for item in items if item.get("status") == "approved" and item.get("approved_for_rag") is True)


def retrieve_approved_shared_knowledge(
    query: str,
    *,
    data_dir: Optional[Path] = None,
    crop_names: Optional[List[str]] = None,
    limit: int = 3,
) -> Dict[str, Any]:
    """
    Retrieve ONLY admin-approved shared community knowledge for RAG grounding.
    Pending and rejected entries are strictly excluded.
    """
    items = _load_shared_knowledge_store(data_dir)
    approved = [i for i in items if i.get("status") == "approved" and i.get("approved_for_rag") is True]
    if not approved:
        return {"entries": [], "approved_total": 0}

    q_tokens = {
        tok
        for tok in re.findall(r"[a-zA-Z0-9\u0900-\u097F]{3,}", (query or "").casefold())
    }
    crop_cf = {str(c).casefold() for c in (crop_names or []) if c}

    scored: List[tuple[int, Dict[str, Any]]] = []
    for item in approved:
        score = 0
        c_name = str(item.get("crop_name") or "").casefold()
        hay = f"{item.get('title', '')} {item.get('content', '')} {c_name} {item.get('category', '')}".casefold()
        if c_name and (c_name in crop_cf or c_name in (query or "").casefold()):
            score += 4
        for tok in q_tokens:
            if tok in hay:
                score += 1
        if score > 0:
            scored.append((score, item))

    scored.sort(key=lambda pair: (-pair[0], str(pair[1].get("reviewed_at") or pair[1].get("updated_at") or "")))
    selected = [pair[1] for pair in scored[: max(1, min(limit, 5))]]
    return {"entries": selected, "approved_total": len(approved)}

