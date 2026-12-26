"""
AgroTech AI — User-Isolated Persistent Chat History Store

Stores per-user ChatGPT-style conversations cleanly inside DATA_DIR/chat_threads/<owner_hash>.json:
- Authenticated farmers are strictly scoped to their verified token email (`farmer:<email>`).
- Unauthenticated sessions are strictly scoped to a valid caller-supplied `X-Chat-Client-Id`
  (min 16 alphanumeric/hyphen chars), never sharing history with other users or guests.
- Uses atomic writes + file permissions (0o600) and never logs or leaks conversation contents.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

_STORE_LOCK = threading.Lock()
_MAX_THREADS_PER_USER = 60
_MAX_MESSAGES_PER_THREAD = 100


def resolve_chat_owner_key(
    authorization: Optional[str],
    client_id: Optional[str],
    resolve_token_fn,
) -> str:
    """
    Determine isolated storage scope for this caller.
    Raises HTTP 401 if an invalid/expired Bearer token is supplied.
    Raises HTTP 400 if neither valid auth nor valid X-Chat-Client-Id is supplied.
    """
    if authorization and authorization.strip():
        if not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Invalid authentication header.")
        token = authorization.split(" ", 1)[1].strip()
        email = resolve_token_fn(token)
        if not email:
            raise HTTPException(status_code=401, detail="Session expired. Please log in again.")
        raw_scope = f"farmer:{email.lower()}"
        return hashlib.sha256(raw_scope.encode("utf-8")).hexdigest()[:32]

    cid = (client_id or "").strip()
    if not cid or not re.fullmatch(r"[A-Za-z0-9_-]{16,80}", cid):
        raise HTTPException(
            status_code=400,
            detail="Missing valid user session or X-Chat-Client-Id header for isolated chat storage.",
        )
    raw_scope = f"guest:{cid}"
    return hashlib.sha256(raw_scope.encode("utf-8")).hexdigest()[:32]


def _owner_store_path(data_dir: Path, owner_key: str) -> Path:
    threads_dir = data_dir / "chat_threads"
    threads_dir.mkdir(parents=True, exist_ok=True)
    return threads_dir / f"{owner_key}.json"


def _read_store(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {"conversations": {}}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("conversations"), dict):
                return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"conversations": {}}


def _write_store(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
            temp_path = tmp.name
            json.dump(data, tmp, indent=2, ensure_ascii=False)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.chmod(temp_path, 0o600)
        os.replace(temp_path, path)
    except OSError as exc:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)
        raise HTTPException(status_code=500, detail="Could not save conversation history.") from exc


def _derive_title(text: str, fallback: str = "New Chat") -> str:
    cleaned = " ".join((text or "").split()).strip()
    if not cleaned:
        return fallback
    return cleaned[:54] + ("…" if len(cleaned) > 54 else "")


def _summarize_thread(conv: Dict[str, Any]) -> Dict[str, Any]:
    msgs = conv.get("messages") or []
    last_preview = ""
    if msgs:
        last_preview = " ".join(str(msgs[-1].get("content") or "").split())[:90]
    return {
        "id": conv["id"],
        "title": conv.get("title") or "New Chat",
        "model": conv.get("model"),
        "language": conv.get("language") or "auto",
        "message_count": len(msgs),
        "last_preview": last_preview,
        "created_at": conv.get("created_at", 0),
        "updated_at": conv.get("updated_at", 0),
    }


def list_conversations(data_dir: Path, owner_key: str, query: str = "") -> List[Dict[str, Any]]:
    path = _owner_store_path(data_dir, owner_key)
    with _STORE_LOCK:
        store = _read_store(path)
    q = (query or "").strip().lower()
    items = []
    for conv in store["conversations"].values():
        if q:
            in_title = q in str(conv.get("title") or "").lower()
            in_msgs = any(q in str(m.get("content") or "").lower() for m in conv.get("messages") or [])
            if not (in_title or in_msgs):
                continue
        items.append(_summarize_thread(conv))
    items.sort(key=lambda x: x.get("updated_at", 0), reverse=True)
    return items


def create_conversation(
    data_dir: Path,
    owner_key: str,
    title: str = "New Chat",
    model: Optional[str] = None,
    language: str = "auto",
) -> Dict[str, Any]:
    path = _owner_store_path(data_dir, owner_key)
    now = time.time()
    conv_id = f"conv_{uuid.uuid4().hex[:16]}"
    conv = {
        "id": conv_id,
        "title": _derive_title(title, "New Chat"),
        "model": model,
        "language": language or "auto",
        "created_at": now,
        "updated_at": now,
        "messages": [],
    }
    with _STORE_LOCK:
        store = _read_store(path)
        convs = store["conversations"]
        convs[conv_id] = conv
        if len(convs) > _MAX_THREADS_PER_USER:
            ordered = sorted(convs.values(), key=lambda c: c.get("updated_at", 0), reverse=True)
            store["conversations"] = {c["id"]: c for c in ordered[:_MAX_THREADS_PER_USER]}
        _write_store(path, store)
    return conv


def get_conversation(data_dir: Path, owner_key: str, conv_id: str) -> Dict[str, Any]:
    path = _owner_store_path(data_dir, owner_key)
    with _STORE_LOCK:
        store = _read_store(path)
    conv = store["conversations"].get(conv_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return conv


def rename_conversation(data_dir: Path, owner_key: str, conv_id: str, new_title: str) -> Dict[str, Any]:
    cleaned = " ".join((new_title or "").split()).strip()
    if not cleaned:
        raise HTTPException(status_code=422, detail="Conversation title cannot be empty.")
    path = _owner_store_path(data_dir, owner_key)
    with _STORE_LOCK:
        store = _read_store(path)
        conv = store["conversations"].get(conv_id)
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        conv["title"] = cleaned[:80]
        conv["updated_at"] = time.time()
        _write_store(path, store)
    return _summarize_thread(conv)


def delete_conversation(data_dir: Path, owner_key: str, conv_id: str) -> Dict[str, Any]:
    path = _owner_store_path(data_dir, owner_key)
    with _STORE_LOCK:
        store = _read_store(path)
        if conv_id not in store["conversations"]:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        store["conversations"].pop(conv_id, None)
        _write_store(path, store)
    return {"status": "deleted", "id": conv_id}


def clear_conversations(data_dir: Path, owner_key: str) -> Dict[str, Any]:
    path = _owner_store_path(data_dir, owner_key)
    with _STORE_LOCK:
        store = _read_store(path)
        count = len(store["conversations"])
        store["conversations"] = {}
        _write_store(path, store)
    return {"status": "cleared", "deleted_count": count}


def save_exchange_to_conversation(
    data_dir: Path,
    owner_key: str,
    conv_id: Optional[str],
    user_msg: Dict[str, Any],
    assistant_msg: Dict[str, Any],
    model: Optional[str] = None,
    language: str = "auto",
    replace_last_assistant: bool = False,
) -> Dict[str, Any]:
    """
    Persist a completed user + assistant turn inside the user's conversation thread,
    creating a new thread automatically when `conv_id` is omitted or not yet saved.
    """
    path = _owner_store_path(data_dir, owner_key)
    now = time.time()

    with _STORE_LOCK:
        store = _read_store(path)
        convs = store["conversations"]
        conv = convs.get(conv_id) if conv_id else None
        if not conv:
            new_id = conv_id if (conv_id and re.fullmatch(r"conv_[A-Za-z0-9_-]{8,32}", conv_id)) else f"conv_{uuid.uuid4().hex[:16]}"
            conv = {
                "id": new_id,
                "title": _derive_title(user_msg.get("content") or "New Chat"),
                "model": model,
                "language": language or "auto",
                "created_at": now,
                "updated_at": now,
                "messages": [],
            }
            convs[new_id] = conv

        msgs: List[Dict[str, Any]] = conv.setdefault("messages", [])
        if replace_last_assistant and msgs and msgs[-1].get("role") == "assistant":
            msgs[-1] = assistant_msg
        else:
            if len(msgs) == 0 and (not conv.get("title") or conv.get("title") == "New Chat"):
                conv["title"] = _derive_title(user_msg.get("content") or "New Chat")
            if user_msg and not replace_last_assistant:
                msgs.append(user_msg)
            msgs.append(assistant_msg)

        if len(msgs) > _MAX_MESSAGES_PER_THREAD:
            conv["messages"] = msgs[-_MAX_MESSAGES_PER_THREAD:]
        conv["model"] = model or conv.get("model")
        conv["language"] = language or conv.get("language") or "auto"
        conv["updated_at"] = now

        if len(convs) > _MAX_THREADS_PER_USER:
            ordered = sorted(convs.values(), key=lambda c: c.get("updated_at", 0), reverse=True)
            store["conversations"] = {c["id"]: c for c in ordered[:_MAX_THREADS_PER_USER]}

        _write_store(path, store)

    return _summarize_thread(conv)


def set_message_feedback(
    data_dir: Path,
    owner_key: str,
    conv_id: str,
    message_id: str,
    rating: str,
) -> Dict[str, Any]:
    path = _owner_store_path(data_dir, owner_key)
    with _STORE_LOCK:
        store = _read_store(path)
        conv = store["conversations"].get(conv_id)
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        updated = False
        for msg in conv.get("messages") or []:
            if msg.get("id") == message_id and msg.get("role") == "assistant":
                msg["feedback"] = rating
                updated = True
                break
        if not updated:
            raise HTTPException(status_code=404, detail="Assistant message not found.")
        conv["updated_at"] = time.time()
        _write_store(path, store)
    return {"status": "saved", "message_id": message_id, "feedback": rating}
