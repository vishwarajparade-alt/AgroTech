"""
AgroTech AI — SQLAlchemy Persistence Adapter for Farmer Accounts, Profiles,
Preferences, Farming Records, Crop Recommendations, and Farm Reports.

Provides a clean relational persistence layer backed by MySQL 8 (or SQLite in tests)
whenever `DATABASE_URL` is configured, while preserving the exact dictionary structure
expected by `routers/farmer.py` and downstream modules.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from database import is_database_configured, session_scope
from db_models import (
    CropRecommendationModel,
    FarmerProfileModel,
    FarmReportModel,
    FarmingRecordModel,
    UserModel,
    UserPreferenceModel,
)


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
    return {
        "id": row.id,
        "farmerId": row.farmer_code or row.user_id,
        "createdAt": row.created_at,
        "budget": row.budget,
        "farmDetails": row.farm_details_json or {},
        "farmerSelectedCrops": row.farmer_selected_crops_json or [],
        "aiAlternatives": row.ai_alternatives_json or [],
        "finalPlan": row.final_plan_json or [],
        "financialSummary": row.financial_summary_json or {},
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


def orm_to_farmer_dict(user: UserModel, include_children: bool = True) -> Dict[str, Any]:
    profile = user.profile
    prefs = user.preferences
    farmer_id = (profile.farmer_code if profile and profile.farmer_code else None) or user.id
    lang = (
        (profile.language if profile and profile.language else None)
        or (prefs.preferred_language if prefs and prefs.preferred_language else None)
        or "English"
    )
    data: Dict[str, Any] = {
        "id": user.id,
        "farmerId": farmer_id,
        "name": profile.name if profile else (user.email.split("@")[0] or "Farmer"),
        "email": user.email,
        "mobile": user.mobile or "",
        "phone": (profile.phone if profile and profile.phone else None) or user.mobile or "",
        "password": user.password_hash,
        "verified": bool(user.verified),
        "verifiedVia": user.verified_via or "email",
        "registeredAt": user.registered_at or "",
        "state": profile.state if profile and profile.state is not None else "",
        "district": profile.district if profile and profile.district is not None else "",
        "taluka": profile.taluka if profile and profile.taluka is not None else "",
        "village": profile.village if profile and profile.village is not None else "",
        "farmArea": profile.farm_area if profile and profile.farm_area is not None else "",
        "soilType": profile.soil_type if profile and profile.soil_type is not None else "",
        "waterAvailability": profile.water_availability if profile and profile.water_availability is not None else "",
        "currentCrop": profile.current_crop if profile and profile.current_crop is not None else "",
        "currentCropId": profile.current_crop_id if profile and profile.current_crop_id is not None else "",
        "season": profile.season if profile and profile.season is not None else "",
        "language": lang,
        "weatherLocation": (
            (profile.weather_location if profile and profile.weather_location is not None else None)
            or (prefs.weather_location if prefs and prefs.weather_location is not None else None)
            or ""
        ),
        "totalBudget": profile.total_budget if profile else None,
        "budgetPlan": profile.budget_plan_json if profile else None,
        "budgetRevisions": profile.budget_revisions_json if profile else None,
        "seasonalPlan": profile.seasonal_plan_json if profile else None,
        "selectedCropRequirements": profile.selected_crop_requirements_json if profile else None,
        "cropRecommendationInputs": profile.crop_recommendation_inputs_json if profile else None,
        "activeCropRecommendation": profile.active_crop_recommendation_json if profile else None,
        "preferences": {
            "preferredLanguage": prefs.preferred_language if prefs else lang,
            "weatherLocation": (prefs.weather_location if prefs else None) or "",
            "preferredChatModel": (prefs.preferred_chat_model if prefs else None) or "",
            "theme": prefs.theme if prefs else "light",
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


def _load_user_query(include_children: bool = True):
    stmt = select(UserModel).options(
        joinedload(UserModel.profile),
        joinedload(UserModel.preferences),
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
    email_key = normalize_email(raw)
    stmt = _load_user_query(include_children=include_children).where(UserModel.email == email_key)
    user = session.execute(stmt).unique().scalar_one_or_none()
    if user:
        return user

    mobile_key = _optional_mobile(raw)
    if mobile_key:
        stmt_mob = _load_user_query(include_children=include_children).where(UserModel.mobile == mobile_key)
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

    existing = session.execute(
        _load_user_query(include_children=True).where(UserModel.id == uid)
    ).unique().scalar_one_or_none()
    if not existing:
        existing = session.execute(
            _load_user_query(include_children=True).where(UserModel.email == email)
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
    if not profile:
        profile = FarmerProfileModel(user=user, name=str(farmer.get("name") or "Farmer")[:160])
        session.add(profile)

    profile.farmer_code = str(farmer.get("farmerId") or user.id)[:64]
    profile.name = str(farmer.get("name") or profile.name or "Farmer")[:160]
    profile.phone = str(farmer.get("phone") or mobile or profile.phone or "")[:32] or None
    profile.state = (str(farmer["state"])[:80] if farmer.get("state") is not None else profile.state)
    profile.district = (str(farmer["district"])[:80] if farmer.get("district") is not None else profile.district)
    profile.taluka = (str(farmer["taluka"])[:80] if farmer.get("taluka") is not None else profile.taluka)
    profile.village = (str(farmer["village"])[:120] if farmer.get("village") is not None else profile.village)
    profile.farm_area = (str(farmer["farmArea"])[:64] if farmer.get("farmArea") is not None else profile.farm_area)
    profile.soil_type = (str(farmer["soilType"])[:80] if farmer.get("soilType") is not None else profile.soil_type)
    profile.water_availability = (
        str(farmer["waterAvailability"])[:120]
        if farmer.get("waterAvailability") is not None
        else profile.water_availability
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

    prefs = user.preferences
    if not prefs:
        prefs = UserPreferenceModel(
            user=user,
            preferred_language=profile.language,
            weather_location=profile.weather_location,
            theme="light",
        )
        session.add(prefs)
    else:
        prefs.preferred_language = profile.language or prefs.preferred_language
        if profile.weather_location is not None:
            prefs.weather_location = profile.weather_location
    raw_prefs = farmer.get("preferences")
    if isinstance(raw_prefs, dict):
        if raw_prefs.get("preferredChatModel"):
            prefs.preferred_chat_model = str(raw_prefs["preferredChatModel"])[:120]
        if raw_prefs.get("theme") in ("light", "dark", "system"):
            prefs.theme = raw_prefs["theme"]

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
                farmer_code=str(rec.get("farmerId") or profile.farmer_code or user.id)[:64],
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
    with session_scope() as session:
        user = find_user_in_session(session, user_email, include_children=True)
        if not user:
            raise HTTPException(status_code=404, detail="Farmer account no longer exists.")
        profile = user.profile
        if not profile:
            profile = FarmerProfileModel(user=user, name="Farmer")
            session.add(profile)
        prefs = user.preferences
        if not prefs:
            prefs = UserPreferenceModel(user=user, preferred_language=profile.language or "English")
            session.add(prefs)

        scalar_map = {
            "name": ("name", 160),
            "phone": ("phone", 32),
            "state": ("state", 80),
            "district": ("district", 80),
            "taluka": ("taluka", 80),
            "village": ("village", 120),
            "farmArea": ("farm_area", 64),
            "soilType": ("soil_type", 80),
            "waterAvailability": ("water_availability", 120),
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
        row = CropRecommendationModel(
            id=str(record["id"])[:64],
            user_id=user.id,
            farmer_code=str(record.get("farmerId") or user.id)[:64],
            budget=float(record.get("budget") or 0.0),
            farm_details_json=record.get("farmDetails") or {},
            farmer_selected_crops_json=record.get("farmerSelectedCrops") or [],
            ai_alternatives_json=record.get("aiAlternatives") or [],
            final_plan_json=record.get("finalPlan") or [],
            financial_summary_json=record.get("financialSummary") or {},
            created_at=str(record.get("createdAt") or "")[:64],
        )
        session.add(row)
        session.flush()
        return _crop_rec_to_dict(row)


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
