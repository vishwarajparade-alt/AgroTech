"""AgroTech AI — Session 5 Seasonal Planner & Daily Farming Task Management Router."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field

from database import is_database_configured
from routers import farmer as farmer_router
from routers.farmer import get_authenticated_farmer
from services.farmer_db import db_update_farmer_profile
from services.seasonal_planner_service import (
    VALID_TASK_PRIORITIES,
    build_tasks_dashboard_summary,
    generate_crop_tasks,
    parse_strict_iso_date,
    recalculate_allocation_tasks,
)

router = APIRouter(prefix="/api/seasonal", tags=["seasonal planner"])


class GeneratePlannerRequest(BaseModel):
    allocation_id: str = Field(min_length=1, max_length=64)
    sowing_date: Optional[str] = Field(default=None, max_length=32)
    expected_harvest_date: Optional[str] = Field(default=None, max_length=32)
    current_growth_stage: Optional[str] = Field(default=None, max_length=100)
    irrigation_method: Optional[str] = Field(default=None, max_length=160)
    actual_weather: Optional[Dict[str, Any]] = None
    weather_forecast: Optional[List[Dict[str, Any]]] = None
    weather_source: Optional[str] = Field(default=None, max_length=120)
    weather_fetched_at: Optional[str] = Field(default=None, max_length=64)
    confirmed: bool = False
    mode: Optional[Literal["daily_use", "my_farm"]] = None


class AdjustScheduleRequest(BaseModel):
    sowing_date: str = Field(min_length=8, max_length=32)
    expected_harvest_date: Optional[str] = Field(default=None, max_length=32)
    current_growth_stage: Optional[str] = Field(default=None, max_length=100)
    irrigation_method: Optional[str] = Field(default=None, max_length=160)
    actual_weather: Optional[Dict[str, Any]] = None
    weather_forecast: Optional[List[Dict[str, Any]]] = None
    weather_source: Optional[str] = Field(default=None, max_length=120)
    weather_fetched_at: Optional[str] = Field(default=None, max_length=64)
    confirmed: bool = False
    reason: Optional[str] = Field(default=None, max_length=240)
    mode: Optional[Literal["daily_use", "my_farm"]] = None


class CustomTaskCreateRequest(BaseModel):
    allocation_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=160)
    description: Optional[str] = Field(default="", max_length=1000)
    recommended_date: str = Field(min_length=8, max_length=32)
    recommended_end_date: Optional[str] = Field(default=None, max_length=32)
    growth_stage: Optional[str] = Field(default=None, max_length=100)
    priority: Literal["high", "medium", "low"] = "medium"
    mode: Optional[Literal["daily_use", "my_farm"]] = None


class TaskUpdateRequest(BaseModel):
    status: Optional[Literal["pending", "in_progress", "completed", "postponed", "skipped", "needs_review"]] = None
    title: Optional[str] = Field(default=None, min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=1000)
    recommended_date: Optional[str] = Field(default=None, max_length=32)
    recommended_end_date: Optional[str] = Field(default=None, max_length=32)
    growth_stage: Optional[str] = Field(default=None, max_length=100)
    priority: Optional[Literal["high", "medium", "low"]] = None
    completion_notes: Optional[str] = Field(default=None, max_length=1000)
    notes: Optional[str] = Field(default=None, max_length=1000)
    skip_reason: Optional[str] = Field(default=None, max_length=500)
    observation_note: Optional[str] = Field(default=None, max_length=1000)
    mode: Optional[Literal["daily_use", "my_farm"]] = None


def _assert_my_farm_seasonal_access(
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
            detail="Farmer seasonal planners and daily farm tasks are private to My Farm mode.",
        )


def _extract_seasonal_state(farmer_obj: Dict[str, Any]) -> Dict[str, Any]:
    raw = farmer_obj.get("seasonalPlan")
    state = dict(raw) if isinstance(raw, dict) else {}
    planners = state.get("planners")
    if not isinstance(planners, dict):
        planners = {}
    tasks = state.get("tasks")
    if not isinstance(tasks, list):
        tasks = []
    history = state.get("scheduleHistory")
    if not isinstance(history, list):
        history = []
    return {
        **state,
        "planners": dict(planners),
        "tasks": list(tasks),
        "scheduleHistory": list(history),
    }


def _find_farmer_allocation(farmer_obj: Dict[str, Any], allocation_id: str) -> Dict[str, Any]:
    allocs = farmer_obj.get("allocations") or []
    if not isinstance(allocs, list):
        allocs = []
    target = next((a for a in allocs if a.get("id") == allocation_id), None)
    if not target:
        raise HTTPException(
            status_code=404,
            detail=f"Crop allocation '{allocation_id}' was not found for this farmer.",
        )
    return target


def _farmer_location_label(farmer_obj: Dict[str, Any]) -> str:
    return ", ".join(
        part.strip()
        for part in (
            farmer_obj.get("village") or "",
            farmer_obj.get("taluka") or "",
            farmer_obj.get("district") or "",
            farmer_obj.get("state") or "",
        )
        if isinstance(part, str) and part.strip()
    )


def _persist_seasonal_state_in_json(
    farmers: Dict[str, Any],
    user_email: str,
    farmer: Dict[str, Any],
    next_state: Dict[str, Any],
) -> None:
    farmer["seasonalPlan"] = next_state
    farmers[user_email] = farmer
    if farmer.get("mobile"):
        farmers[farmer["mobile"]] = farmer
    farmer_router.save_farmers(farmers)


@router.get("/planners")
def get_seasonal_planners(
    reference_date: Optional[str] = Query(default=None),
    allocation_id: Optional[str] = Query(default=None),
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Return independent crop planners, daily/weekly/upcoming/overdue/completed tasks, and farm allocations."""
    _, _, farmer = get_authenticated_farmer(authorization)
    _assert_my_farm_seasonal_access(farmer, request_mode=mode, header_mode=x_app_mode)
    if farmer and not is_database_configured():
        farmer = farmer_router._enrich_json_profile(farmer)

    state = _extract_seasonal_state(farmer)
    summary = build_tasks_dashboard_summary(
        state["planners"],
        state["tasks"],
        reference_date=reference_date,
        allocation_filter=allocation_id,
    )
    return {
        **summary,
        "allocations": farmer.get("allocations") or [],
        "plots": farmer.get("plots") or [],
        "crop_change_notices": state.get("cropChangeNotices") or [],
        "scheduleHistory": state["scheduleHistory"][:20],
        "reminders_note": (
            "Browser notifications run only when permitted and while the web app is open; "
            "offline background push delivery when closed is not claimed."
        ),
    }


@router.post("/planners/generate", status_code=201)
def generate_crop_planner(
    req: GeneratePlannerRequest,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Create (or confirmed-regenerate) an independent crop-specific lifecycle planner & task set."""
    def _build_next(farmer_obj: Dict[str, Any]):
        alloc = _find_farmer_allocation(farmer_obj, req.allocation_id)
        raw_date = req.sowing_date or alloc.get("sowingDate") or alloc.get("plantingDate")
        sowing_dt = parse_strict_iso_date(raw_date, field_name="sowing_date")
        state = _extract_seasonal_state(farmer_obj)
        existing_planner = state["planners"].get(req.allocation_id)

        if existing_planner and not req.confirmed:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "CONFIRMATION_REQUIRED",
                    "message": (
                        f"A seasonal planner for '{existing_planner.get('crop_name')}' already exists. "
                        "Confirm to recalculate pending dates while preserving completed task history."
                    ),
                },
            )

        location_str = _farmer_location_label(farmer_obj)
        irr_str = req.irrigation_method or alloc.get("irrigationMethod") or alloc.get("irrigationInfo") or farmer_obj.get("irrigationFacilities")
        soil_str = farmer_obj.get("soilType")
        water_str = farmer_obj.get("waterAvailability")
        exp_hd = req.expected_harvest_date or alloc.get("expectedHarvestDate")
        explanation = None
        if existing_planner:
            planner_obj, next_tasks, explanation = recalculate_allocation_tasks(
                state["tasks"],
                alloc,
                sowing_dt,
                location=location_str,
                irrigation_method=irr_str,
                soil_type=soil_str,
                water_availability=water_str,
                expected_harvest_date=exp_hd,
                current_growth_stage=req.current_growth_stage,
                actual_weather=req.actual_weather,
                weather_forecast=req.weather_forecast,
                weather_source=req.weather_source,
                weather_fetched_at=req.weather_fetched_at,
            )
            history_entry = {
                "id": f"sched_{uuid.uuid4().hex[:10]}",
                "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "action": "planner_recalculated",
                **explanation,
            }
            next_history = [history_entry, *state["scheduleHistory"]][:30]
        else:
            alloc_with_stage = {
                **alloc,
                **({"currentGrowthStage": req.current_growth_stage} if req.current_growth_stage else {}),
            }
            planner_obj, crop_tasks = generate_crop_tasks(
                alloc_with_stage,
                sowing_dt,
                location=location_str,
                irrigation_method=irr_str,
                soil_type=soil_str,
                water_availability=water_str,
                expected_harvest_date=exp_hd,
                actual_weather=req.actual_weather,
                weather_forecast=req.weather_forecast,
                weather_source=req.weather_source,
                weather_fetched_at=req.weather_fetched_at,
            )
            next_tasks = [t for t in state["tasks"] if t.get("allocation_id") != req.allocation_id] + crop_tasks
            next_history = state["scheduleHistory"]

        next_planners = {**state["planners"], req.allocation_id: planner_obj}
        next_state = {
            **state,
            "cropId": planner_obj["crop_id"],
            "cropName": planner_obj["crop_name"],
            "startDate": planner_obj["sowing_date"],
            "activeAllocationId": req.allocation_id,
            "planners": next_planners,
            "tasks": next_tasks,
            "scheduleHistory": next_history,
        }
        return planner_obj, next_state, explanation

    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        _assert_my_farm_seasonal_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        planner_obj, next_state, explanation = _build_next(farmer)
        db_update_farmer_profile(user_email, {"seasonalPlan": next_state})
        summary = build_tasks_dashboard_summary(next_state["planners"], next_state["tasks"])
        return {
            "status": "generated",
            "planner": planner_obj,
            "schedule_explanation": explanation,
            "crop_change_notices": next_state.get("cropChangeNotices") or [],
            **summary,
        }

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        _assert_my_farm_seasonal_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        enriched = farmer_router._enrich_json_profile(farmer)
        planner_obj, next_state, explanation = _build_next(enriched)
        _persist_seasonal_state_in_json(farmers, user_email, farmer, next_state)
        summary = build_tasks_dashboard_summary(next_state["planners"], next_state["tasks"])
        return {
            "status": "generated",
            "planner": planner_obj,
            "schedule_explanation": explanation,
            "crop_change_notices": next_state.get("cropChangeNotices") or [],
            **summary,
        }


@router.put("/planners/{allocation_id}/schedule")
def adjust_crop_schedule(
    allocation_id: str,
    req: AdjustScheduleRequest,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Confirmed schedule adjustment: shifts pending future tasks, keeps completed history, avoids duplicates."""
    if not req.confirmed:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONFIRMATION_REQUIRED",
                "message": "Please explicitly confirm before recalculating the crop schedule.",
            },
        )
    sowing_dt = parse_strict_iso_date(req.sowing_date, field_name="sowing_date")

    def _adjust(farmer_obj: Dict[str, Any]):
        alloc = _find_farmer_allocation(farmer_obj, allocation_id)
        state = _extract_seasonal_state(farmer_obj)
        location_str = _farmer_location_label(farmer_obj)
        irr_str = req.irrigation_method or alloc.get("irrigationMethod") or alloc.get("irrigationInfo") or farmer_obj.get("irrigationFacilities")
        planner_obj, next_tasks, explanation = recalculate_allocation_tasks(
            state["tasks"],
            alloc,
            sowing_dt,
            location=location_str,
            irrigation_method=irr_str,
            soil_type=farmer_obj.get("soilType"),
            water_availability=farmer_obj.get("waterAvailability"),
            expected_harvest_date=req.expected_harvest_date or alloc.get("expectedHarvestDate"),
            current_growth_stage=req.current_growth_stage,
            actual_weather=req.actual_weather,
            weather_forecast=req.weather_forecast,
            weather_source=req.weather_source,
            weather_fetched_at=req.weather_fetched_at,
        )
        history_entry = {
            "id": f"sched_{uuid.uuid4().hex[:10]}",
            "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "action": "schedule_adjusted",
            "reason": (req.reason or "").strip(),
            **explanation,
        }
        next_planners = {**state["planners"], allocation_id: planner_obj}
        next_state = {
            **state,
            "planners": next_planners,
            "tasks": next_tasks,
            "scheduleHistory": [history_entry, *state["scheduleHistory"]][:30],
        }
        return planner_obj, next_state, explanation

    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        _assert_my_farm_seasonal_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        planner_obj, next_state, explanation = _adjust(farmer)
        db_update_farmer_profile(user_email, {"seasonalPlan": next_state})
        summary = build_tasks_dashboard_summary(next_state["planners"], next_state["tasks"])
        return {
            "status": "adjusted",
            "planner": planner_obj,
            "schedule_explanation": explanation,
            "crop_change_notices": next_state.get("cropChangeNotices") or [],
            "scheduleHistory": next_state["scheduleHistory"],
            **summary,
        }

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        _assert_my_farm_seasonal_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        enriched = farmer_router._enrich_json_profile(farmer)
        planner_obj, next_state, explanation = _adjust(enriched)
        _persist_seasonal_state_in_json(farmers, user_email, farmer, next_state)
        summary = build_tasks_dashboard_summary(next_state["planners"], next_state["tasks"])
        return {
            "status": "adjusted",
            "planner": planner_obj,
            "schedule_explanation": explanation,
            "crop_change_notices": next_state.get("cropChangeNotices") or [],
            "scheduleHistory": next_state["scheduleHistory"],
            **summary,
        }


@router.post("/tasks", status_code=201)
def create_custom_task(
    req: CustomTaskCreateRequest,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Add a farmer custom farming task bound strictly to an existing crop allocation."""
    start_dt = parse_strict_iso_date(req.recommended_date, field_name="recommended_date")
    end_dt = (
        parse_strict_iso_date(req.recommended_end_date, field_name="recommended_end_date")
        if req.recommended_end_date
        else start_dt
    )
    if end_dt < start_dt:
        raise HTTPException(status_code=422, detail="recommended_end_date cannot be before recommended_date.")

    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    def _add(farmer_obj: Dict[str, Any]):
        alloc = _find_farmer_allocation(farmer_obj, req.allocation_id)
        state = _extract_seasonal_state(farmer_obj)
        planner = state["planners"].get(req.allocation_id) or {}
        stage_val = (req.growth_stage or "").strip() or planner.get("current_growth_stage") or alloc.get("currentGrowthStage") or "Field Care"
        new_task = {
            "id": f"task_{uuid.uuid4().hex[:10]}",
            "task_key": None,
            "allocation_id": req.allocation_id,
            "crop_name": alloc.get("cropName") or planner.get("crop_name") or "",
            "variety": alloc.get("variety") or planner.get("variety") or "",
            "plot_id": alloc.get("plotId") or planner.get("plot_id"),
            "plot_name": alloc.get("plotName") or planner.get("plot_name") or "",
            "allocated_acres": alloc.get("allocatedAcres"),
            "title": req.title.strip(),
            "task_type": "custom",
            "description": (req.description or "").strip(),
            "recommended_date": start_dt.isoformat(),
            "recommended_end_date": end_dt.isoformat(),
            "growth_stage": stage_val,
            "priority": req.priority,
            "status": "pending",
            "source": "farmer_custom",
            "provenance": "farmer_entered",
            "weather_note": "",
            "weather_note_type": None,
            "completion_notes": "",
            "completed_at": None,
            "postponed_from": None,
            "skip_reason": "",
            "observations": [],
            "updated_at": now_iso,
        }
        next_tasks = [new_task, *state["tasks"]]
        next_state = {**state, "tasks": next_tasks}
        return new_task, next_state

    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        _assert_my_farm_seasonal_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        new_task, next_state = _add(farmer)
        db_update_farmer_profile(user_email, {"seasonalPlan": next_state})
        summary = build_tasks_dashboard_summary(next_state["planners"], next_state["tasks"])
        return {"task": new_task, **summary}

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        _assert_my_farm_seasonal_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        enriched = farmer_router._enrich_json_profile(farmer)
        new_task, next_state = _add(enriched)
        _persist_seasonal_state_in_json(farmers, user_email, farmer, next_state)
        summary = build_tasks_dashboard_summary(next_state["planners"], next_state["tasks"])
        return {"task": new_task, **summary}


@router.put("/tasks/{task_id}")
def update_farming_task(
    task_id: str,
    req: TaskUpdateRequest,
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Complete, mark in-progress, postpone, skip (with reason), edit, or record field observations on a task."""
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    def _update(farmer_obj: Dict[str, Any]):
        state = _extract_seasonal_state(farmer_obj)
        tasks = [dict(t) for t in state["tasks"]]
        target = next((t for t in tasks if t.get("id") == task_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Farming task was not found for this farmer.")

        if req.title is not None:
            target["title"] = req.title.strip()
        if req.description is not None:
            target["description"] = req.description.strip()
        if req.growth_stage is not None:
            target["growth_stage"] = req.growth_stage.strip()
        if req.priority is not None and req.priority in VALID_TASK_PRIORITIES:
            target["priority"] = req.priority
        note_text = req.completion_notes if req.completion_notes is not None else req.notes
        if note_text is not None:
            target["completion_notes"] = note_text.strip()

        if req.recommended_date is not None:
            start_dt = parse_strict_iso_date(req.recommended_date, field_name="recommended_date")
            if req.status == "postponed" and target.get("recommended_date") != start_dt.isoformat():
                target["postponed_from"] = target.get("recommended_date")
            target["recommended_date"] = start_dt.isoformat()
            if req.recommended_end_date is not None:
                end_dt = parse_strict_iso_date(req.recommended_end_date, field_name="recommended_end_date")
                if end_dt < start_dt:
                    raise HTTPException(status_code=422, detail="recommended_end_date cannot be before recommended_date.")
                target["recommended_end_date"] = end_dt.isoformat()
            elif req.status == "postponed" or not target.get("recommended_end_date") or target["recommended_end_date"] < start_dt.isoformat():
                target["recommended_end_date"] = start_dt.isoformat()
        elif req.recommended_end_date is not None:
            end_dt = parse_strict_iso_date(req.recommended_end_date, field_name="recommended_end_date")
            cur_start = parse_strict_iso_date(target.get("recommended_date"), field_name="recommended_date")
            if end_dt < cur_start:
                raise HTTPException(status_code=422, detail="recommended_end_date cannot be before recommended_date.")
            target["recommended_end_date"] = end_dt.isoformat()

        if req.status is not None:
            if req.status == "skipped":
                reason = (req.skip_reason or "").strip()
                if not reason:
                    raise HTTPException(status_code=422, detail="Please enter a reason when skipping a farming task.")
                target["skip_reason"] = reason
            elif req.status == "postponed" and req.recommended_date is None:
                raise HTTPException(status_code=422, detail="Specify a new recommended_date (YYYY-MM-DD) when postponing a task.")
            elif req.status == "in_progress":
                target.setdefault("started_at", now_iso)
            elif req.status == "completed":
                target["completed_at"] = now_iso
            target["status"] = req.status

        if req.observation_note and req.observation_note.strip():
            obs = list(target.get("observations") or [])
            obs.append({
                "id": f"obs_{uuid.uuid4().hex[:8]}",
                "note": req.observation_note.strip(),
                "recorded_at": now_iso,
            })
            target["observations"] = obs

        target["updated_at"] = now_iso
        next_state = {**state, "tasks": tasks}
        return target, next_state

    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        _assert_my_farm_seasonal_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        updated_task, next_state = _update(farmer)
        db_update_farmer_profile(user_email, {"seasonalPlan": next_state})
        summary = build_tasks_dashboard_summary(next_state["planners"], next_state["tasks"])
        return {"task": updated_task, **summary}

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        _assert_my_farm_seasonal_access(farmer, request_mode=req.mode, header_mode=x_app_mode)
        enriched = farmer_router._enrich_json_profile(farmer)
        updated_task, next_state = _update(enriched)
        _persist_seasonal_state_in_json(farmers, user_email, farmer, next_state)
        summary = build_tasks_dashboard_summary(next_state["planners"], next_state["tasks"])
        return {"task": updated_task, **summary}


@router.delete("/tasks/{task_id}")
def delete_farming_task(
    task_id: str,
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Remove a farmer-created custom task cleanly."""
    def _delete(farmer_obj: Dict[str, Any]):
        state = _extract_seasonal_state(farmer_obj)
        tasks = list(state["tasks"])
        target = next((t for t in tasks if t.get("id") == task_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Farming task was not found.")
        if target.get("status") == "completed" and target.get("task_type") != "custom":
            raise HTTPException(status_code=409, detail="Completed seasonal task history is preserved and cannot be deleted.")
        remaining = [t for t in tasks if t.get("id") != task_id]
        next_state = {**state, "tasks": remaining}
        return next_state

    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        _assert_my_farm_seasonal_access(farmer, request_mode=mode, header_mode=x_app_mode)
        next_state = _delete(farmer)
        db_update_farmer_profile(user_email, {"seasonalPlan": next_state})
        summary = build_tasks_dashboard_summary(next_state["planners"], next_state["tasks"])
        return {"deletedId": task_id, **summary}

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        _assert_my_farm_seasonal_access(farmer, request_mode=mode, header_mode=x_app_mode)
        enriched = farmer_router._enrich_json_profile(farmer)
        next_state = _delete(enriched)
        _persist_seasonal_state_in_json(farmers, user_email, farmer, next_state)
        summary = build_tasks_dashboard_summary(next_state["planners"], next_state["tasks"])
        return {"deletedId": task_id, **summary}
