"""
AgroTech AI — Idempotent, Non-Destructive JSON-to-MySQL Migration Utility.

Reads existing JSON data files (`farmers.json`, `otp_challenges.json`,
`pending_registrations.json`, `chat_threads/*.json`), preserves exact user IDs,
profiles, password hashes (upgrading any legacy plaintext password to PBKDF2-SHA256),
child farming/recommendation/report rows, and chat history, and inserts them safely
into the configured relational database (`DATABASE_URL`).

NEVER deletes source JSON files and NEVER prints passwords, password hashes, OTP hashes,
or secret tokens in logs or migration reports.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import func, inspect as sa_inspect, select

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import get_engine, init_db_schema, normalize_sqlalchemy_url, session_scope  # noqa: E402
from db_models import (  # noqa: E402
    ChatConversationModel,
    ChatMessageModel,
    CropRecommendationModel,
    DiseaseDetectionRecordModel,
    FarmerProfileModel,
    FarmReportModel,
    FarmingRecordModel,
    OtpRecordModel,
    PendingRegistrationModel,
    UserModel,
    UserPreferenceModel,
)
from services.farmer_db import (  # noqa: E402
    normalize_email,
    normalize_mobile,
    upsert_farmer_in_session,
)

PBKDF2_ITERATIONS = 310_000


def hash_password_compat(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return "pbkdf2_sha256${}${}${}".format(
        PBKDF2_ITERATIONS,
        base64.urlsafe_b64encode(salt).decode("ascii"),
        base64.urlsafe_b64encode(dk).decode("ascii"),
    )


def _read_json_dict(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _read_json_list_len(path: Path) -> int:
    if not path.exists():
        return 0
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        return len(data) if isinstance(data, list) else (len(data) if isinstance(data, dict) else 0)
    except Exception:
        return 0


def _dedupe_farmers(raw_farmers: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    unique: Dict[str, Dict[str, Any]] = {}
    for _key, rec in raw_farmers.items():
        if not isinstance(rec, dict):
            continue
        email = normalize_email(rec.get("email"))
        if not email:
            continue
        # Prefer richer record if duplicate keys exist
        existing = unique.get(email)
        if not existing:
            unique[email] = dict(rec)
        else:
            existing_recs = len(existing.get("cropRecommendations") or []) + len(existing.get("history") or [])
            new_recs = len(rec.get("cropRecommendations") or []) + len(rec.get("history") or [])
            if new_recs > existing_recs or (rec.get("id") and not existing.get("id")):
                unique[email] = dict(rec)
    return unique


def _count_db_rows(session) -> Dict[str, int]:
    return {
        "users": int(session.scalar(select(func.count()).select_from(UserModel)) or 0),
        "farmer_profiles": int(session.scalar(select(func.count()).select_from(FarmerProfileModel)) or 0),
        "user_preferences": int(session.scalar(select(func.count()).select_from(UserPreferenceModel)) or 0),
        "otp_records": int(session.scalar(select(func.count()).select_from(OtpRecordModel)) or 0),
        "pending_registrations": int(session.scalar(select(func.count()).select_from(PendingRegistrationModel)) or 0),
        "chat_conversations": int(session.scalar(select(func.count()).select_from(ChatConversationModel)) or 0),
        "chat_messages": int(session.scalar(select(func.count()).select_from(ChatMessageModel)) or 0),
        "crop_recommendations": int(session.scalar(select(func.count()).select_from(CropRecommendationModel)) or 0),
        "farming_records": int(session.scalar(select(func.count()).select_from(FarmingRecordModel)) or 0),
        "farm_reports": int(session.scalar(select(func.count()).select_from(FarmReportModel)) or 0),
        "disease_detection_records": int(session.scalar(select(func.count()).select_from(DiseaseDetectionRecordModel)) or 0),
    }


def _infer_owner_scope_from_filename(filename: str) -> str:
    stem = Path(filename).stem
    if stem.startswith("user_"):
        return f"user:{stem[len('user_'):]}"
    if stem.startswith("guest_"):
        return f"guest:{stem[len('guest_'):]}"
    return stem


def run_migration(
    data_dir: Path,
    dry_run: bool = False,
    db_url: Optional[str] = None,
) -> Dict[str, Any]:
    if db_url:
        os.environ["DATABASE_URL"] = db_url

    farmers_raw = _read_json_dict(data_dir / "farmers.json")
    unique_farmers = _dedupe_farmers(farmers_raw)
    otp_store = _read_json_dict(data_dir / "otp_challenges.json")
    pending_store = _read_json_dict(data_dir / "pending_registrations.json")

    chat_dir = data_dir / "chat_threads"
    chat_files = sorted(chat_dir.glob("*.json")) if chat_dir.exists() else []
    total_source_convs = 0
    total_source_msgs = 0
    parsed_chat_bundles: List[tuple[str, Dict[str, Any]]] = []
    for cf in chat_files:
        cdata = _read_json_dict(cf)
        convs = cdata.get("conversations") if isinstance(cdata.get("conversations"), dict) else {}
        if convs:
            scope = _infer_owner_scope_from_filename(cf.name)
            parsed_chat_bundles.append((scope, convs))
            total_source_convs += len(convs)
            for c in convs.values():
                if isinstance(c, dict):
                    total_source_msgs += len(c.get("messages") or [])

    pre_counts = {
        "farmers_json_keys": len(farmers_raw),
        "unique_farmers": len(unique_farmers),
        "history_records": sum(len(f.get("history") or []) for f in unique_farmers.values()),
        "crop_recommendations": sum(len(f.get("cropRecommendations") or []) for f in unique_farmers.values()),
        "farm_reports": sum(len(f.get("reports") or []) for f in unique_farmers.values()),
        "otp_challenges": len(otp_store),
        "pending_registrations": len(pending_store),
        "chat_conversations": total_source_convs,
        "chat_messages": total_source_msgs,
        "buyers_json_kept_local": _read_json_list_len(data_dir / "buyers.json"),
        "crop_negotiations_json_kept_local": _read_json_list_len(data_dir / "crop_negotiations.json"),
    }

    report: Dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dry_run": dry_run,
        "data_dir": str(data_dir),
        "source_counts": pre_counts,
        "migrated_actions": {
            "users_created": 0,
            "users_updated": 0,
            "plaintext_passwords_upgraded": 0,
            "otp_records_created": 0,
            "otp_records_skipped": 0,
            "pending_registrations_created": 0,
            "pending_registrations_skipped": 0,
            "chat_conversations_created": 0,
            "chat_messages_created": 0,
        },
        "database_counts_before": {},
        "database_counts_after": {},
        "migrated_account_emails": sorted(unique_farmers.keys()),
        "verification_passed": False,
    }

    if dry_run:
        engine = get_engine()
        if engine is not None and sa_inspect(engine).has_table("users"):
            with session_scope() as session:
                report["database_counts_before"] = _count_db_rows(session)
                report["database_counts_after"] = dict(report["database_counts_before"])
                existing_emails = {
                    row[0] for row in session.execute(select(UserModel.email)).all()
                }
                to_create = sum(1 for em in unique_farmers if em not in existing_emails)
                to_update = len(unique_farmers) - to_create
                report["migrated_actions"]["users_created"] = to_create
                report["migrated_actions"]["users_updated"] = to_update
        report["verification_passed"] = True
        return report

    init_db_schema()

    with session_scope() as session:
        report["database_counts_before"] = _count_db_rows(session)

        # 1. Users, profiles, preferences, and child records
        email_to_userid: Dict[str, str] = {}
        for email, farmer in unique_farmers.items():
            raw_pw = str(farmer.get("password") or "")
            if not (raw_pw.startswith("pbkdf2_sha256$") and len(raw_pw.split("$")) == 4):
                report["migrated_actions"]["plaintext_passwords_upgraded"] += 1
            user, created = upsert_farmer_in_session(session, farmer, hash_password_compat)
            session.flush()
            email_to_userid[email] = user.id
            if created:
                report["migrated_actions"]["users_created"] += 1
            else:
                report["migrated_actions"]["users_updated"] += 1

        # 2. OTP challenges
        for key, rec in otp_store.items():
            if not isinstance(rec, dict) or not rec.get("challenge_id"):
                continue
            existing_otp = session.get(OtpRecordModel, str(key)[:320])
            if existing_otp:
                report["migrated_actions"]["otp_records_skipped"] += 1
                continue
            session.add(
                OtpRecordModel(
                    challenge_key=str(key)[:320],
                    challenge_id=str(rec.get("challenge_id"))[:64],
                    purpose=str(rec.get("purpose") or "register")[:32],
                    channel=str(rec.get("channel") or "email")[:16],
                    target=str(rec.get("target") or "")[:254].lower(),
                    salt=str(rec.get("salt") or "")[:64],
                    otp_hash=str(rec.get("otp_hash") or "")[:128],
                    attempts=int(rec.get("attempts") or 0),
                    verified=bool(rec.get("verified", False)),
                    consumed=bool(rec.get("consumed", False)),
                    created_at_ts=int(rec.get("created_at") or 0),
                    last_sent_at_ts=int(rec.get("last_sent_at") or 0),
                    expires_at_ts=int(rec.get("expires_at") or 0),
                    send_history_json=[int(ts) for ts in (rec.get("send_history") or [])],
                )
            )
            report["migrated_actions"]["otp_records_created"] += 1

        # 3. Pending registrations
        for key, rec in pending_store.items():
            if not isinstance(rec, dict):
                continue
            email_key = normalize_email(rec.get("email") or key)
            if not email_key:
                continue
            if session.get(PendingRegistrationModel, email_key):
                report["migrated_actions"]["pending_registrations_skipped"] += 1
                continue
            payload = dict(rec)
            payload_pw = str(payload.get("password") or "")
            if payload_pw and not payload_pw.startswith("pbkdf2_sha256$"):
                payload["password"] = hash_password_compat(payload_pw)
            mobile_val = normalize_mobile(payload.get("mobile")) or None
            session.add(
                PendingRegistrationModel(
                    email=email_key,
                    mobile=mobile_val,
                    payload_json=payload,
                    created_at_ts=int(payload.get("created_at") or 0),
                )
            )
            report["migrated_actions"]["pending_registrations_created"] += 1

        # 4. Chat conversations & messages
        for owner_scope, convs in parsed_chat_bundles:
            user_id: Optional[str] = None
            if owner_scope.startswith("user:"):
                ident = owner_scope[len("user:") :].strip().lower()
                if ident in email_to_userid:
                    user_id = email_to_userid[ident]
                else:
                    matched_user = session.execute(
                        select(UserModel.id).where((UserModel.id == ident) | (UserModel.email == ident))
                    ).scalar_one_or_none()
                    if matched_user:
                        user_id = matched_user

            for conv_id, conv in convs.items():
                if not isinstance(conv, dict):
                    continue
                cid = str(conv.get("id") or conv_id)[:64]
                existing_conv = session.get(ChatConversationModel, cid)
                if not existing_conv:
                    existing_conv = ChatConversationModel(
                        id=cid,
                        owner_scope=owner_scope[:64],
                        user_id=user_id,
                        title=str(conv.get("title") or "New Chat")[:120],
                        model=str(conv["model"])[:120] if conv.get("model") else None,
                        language=str(conv.get("language") or "auto")[:32],
                        created_at_ts=float(conv.get("created_at") or 0.0),
                        updated_at_ts=float(conv.get("updated_at") or 0.0),
                    )
                    session.add(existing_conv)
                    session.flush()
                    report["migrated_actions"]["chat_conversations_created"] += 1

                for idx, msg in enumerate(conv.get("messages") or []):
                    if not isinstance(msg, dict):
                        continue
                    mid = str(msg.get("id") or f"{cid}_m{idx}")[:64]
                    if session.get(ChatMessageModel, mid):
                        continue
                    metadata = {
                        k: v
                        for k, v in msg.items()
                        if k not in ("id", "role", "content", "type", "source", "model", "model_id", "feedback", "timestamp")
                    }
                    session.add(
                        ChatMessageModel(
                            id=mid,
                            conversation_id=cid,
                            role=str(msg.get("role") or "user")[:20],
                            content=str(msg.get("content") or ""),
                            msg_type=str(msg.get("type") or "text")[:32],
                            source=str(msg["source"])[:64] if msg.get("source") else None,
                            model=str(msg["model"])[:120] if msg.get("model") else None,
                            model_id=str(msg["model_id"])[:140] if msg.get("model_id") else None,
                            feedback=str(msg.get("feedback") or "none")[:16],
                            metadata_json=metadata or None,
                            created_at_ts=float(msg.get("timestamp") or idx),
                        )
                    )
                    report["migrated_actions"]["chat_messages_created"] += 1

        session.flush()
        after = _count_db_rows(session)
        report["database_counts_after"] = after

        # Integrity assertion: every unique farmer email MUST exist in DB
        missing = [
            em for em in unique_farmers.keys()
            if not session.execute(select(UserModel.id).where(UserModel.email == em)).first()
        ]
        report["missing_emails_after_migration"] = missing
        report["verification_passed"] = (
            len(missing) == 0
            and after["users"] >= len(unique_farmers)
            and after["farmer_profiles"] >= len(unique_farmers)
            and after["crop_recommendations"] >= pre_counts["crop_recommendations"]
            and after["farming_records"] >= pre_counts["history_records"]
            and after["farm_reports"] >= pre_counts["farm_reports"]
            and after["chat_conversations"] >= pre_counts["chat_conversations"]
        )

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Safely migrate AgroTech AI JSON store to MySQL/SQLAlchemy.")
    parser.add_argument("--data-dir", default=str(BACKEND_DIR / "data"), help="Path to backend/data directory")
    parser.add_argument("--url", default=None, help="Optional DATABASE_URL override")
    parser.add_argument("--dry-run", action="store_true", help="Inspect counts without modifying the database")
    parser.add_argument("--report-out", default=None, help="Optional path to write non-secret JSON report")
    args = parser.parse_args()

    result = run_migration(Path(args.data_dir), dry_run=args.dry_run, db_url=args.url)
    if args.report_out:
        out_path = Path(args.report_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    print(json.dumps(result, indent=2))
    return 0 if result.get("verification_passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
