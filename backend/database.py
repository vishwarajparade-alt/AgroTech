"""
AgroTech AI — Database Engine, MySQL 8 SSL/Pool Configuration & Session Management

Uses `DATABASE_URL` from environment variables (never hardcoded credentials):
- Supports MySQL 8 (`mysql+pymysql://...` or `mysql://...`, auto-normalized to `mysql+pymysql://`)
- Supports TLS/SSL via `DB_SSL_CA`, `DB_SSL_MODE` (`REQUIRED`/`VERIFY_CA`/`VERIFY_IDENTITY`),
  or `?ssl=true` query strings cleanly for cloud MySQL providers (Aiven, TiDB, RDS, DigitalOcean).
- Supports isolated SQLite (`sqlite:///...`) in automated tests while preserving identical SQLAlchemy ORM.
- Leaves JSON fallback active when `DATABASE_URL` is unset so production never switches to an
  unmigrated/empty MySQL database prematurely.
"""

from __future__ import annotations

import logging
import os
import ssl
import threading
from contextlib import contextmanager
from typing import Any, Dict, Iterator, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from config import sync_backend_env

logger = logging.getLogger("agrotech.database")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    logger.addHandler(_handler)
logger.setLevel(logging.INFO)
logger.propagate = False


class Base(DeclarativeBase):
    pass


_ENGINE_LOCK = threading.Lock()
_CACHED_URL: Optional[str] = None
_CACHED_ENGINE: Optional[Engine] = None
_CACHED_SESSION_MAKER: Optional[sessionmaker[Session]] = None


def _clean_env(name: str, default: str = "") -> str:
    val = os.getenv(name, default).strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        val = val[1:-1].strip()
    return val


def get_raw_database_url() -> str:
    sync_backend_env()
    return _clean_env("DATABASE_URL", "")


def is_database_configured() -> bool:
    return bool(get_raw_database_url())


def normalize_sqlalchemy_url(raw_url: str) -> tuple[str, Dict[str, Any]]:
    """
    Normalize MySQL URLs for PyMySQL and extract cloud TLS/SSL options safely without exposing secrets.
    """
    url = raw_url.strip()
    if url.startswith("mysql://"):
        url = "mysql+pymysql://" + url[len("mysql://") :]
    elif url.startswith("mysql+mysqldb://"):
        url = "mysql+pymysql://" + url[len("mysql+mysqldb://") :]

    connect_args: Dict[str, Any] = {}
    parsed = urlparse(url)

    if parsed.scheme.startswith("mysql+pymysql"):
        query_pairs = parse_qsl(parsed.query, keep_blank_values=True)
        filtered_pairs = []
        ssl_requested = False
        ssl_ca = _clean_env("DB_SSL_CA", "")
        ssl_mode = _clean_env("DB_SSL_MODE", "").upper()

        for k, v in query_pairs:
            kl = k.lower()
            if kl in ("ssl-mode", "ssl_mode"):
                ssl_mode = (v or "").upper()
            elif kl == "ssl":
                ssl_requested = (v or "").lower() in ("true", "1", "yes", "required")
            elif kl in ("ssl_ca", "ssl-ca", "sslrootcert"):
                ssl_ca = v
            else:
                filtered_pairs.append((k, v))

        if not any(k.lower() == "charset" for k, _ in filtered_pairs):
            filtered_pairs.append(("charset", "utf8mb4"))

        host_lower = (parsed.hostname or "").lower()
        cloud_tls_host = any(
            suffix in host_lower
            for suffix in ("aivencloud.com", "tidbcloud.com", "psdb.cloud", "ondigitalocean.com", "rds.amazonaws.com", "azure.com")
        )
        if ssl_ca or ssl_requested or ssl_mode in ("REQUIRED", "VERIFY_CA", "VERIFY_IDENTITY") or cloud_tls_host:
            if ssl_ca:
                connect_args["ssl"] = {"ca": ssl_ca}
            elif ssl_mode in ("VERIFY_CA", "VERIFY_IDENTITY"):
                ctx = ssl.create_default_context()
                connect_args["ssl"] = ctx
            else:
                connect_args["ssl"] = {"check_hostname": False}

        url = urlunparse(parsed._replace(query=urlencode(filtered_pairs)))
    elif parsed.scheme.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        connect_args["timeout"] = 15

    return url, connect_args


def get_engine(force_refresh: bool = False) -> Optional[Engine]:
    global _CACHED_URL, _CACHED_ENGINE, _CACHED_SESSION_MAKER
    raw_url = get_raw_database_url()
    if not raw_url:
        return None

    with _ENGINE_LOCK:
        if not force_refresh and _CACHED_ENGINE is not None and _CACHED_URL == raw_url:
            return _CACHED_ENGINE

        sa_url, connect_args = normalize_sqlalchemy_url(raw_url)
        kwargs: Dict[str, Any] = {
            "pool_pre_ping": True,
            "future": True,
            "connect_args": connect_args,
        }
        if not sa_url.startswith("sqlite"):
            kwargs["pool_recycle"] = int(_clean_env("DB_POOL_RECYCLE", "280") or "280")
            kwargs["pool_size"] = int(_clean_env("DB_POOL_SIZE", "5") or "5")
            kwargs["max_overflow"] = int(_clean_env("DB_MAX_OVERFLOW", "10") or "10")

        if _CACHED_ENGINE is not None:
            try:
                _CACHED_ENGINE.dispose()
            except Exception:
                pass

        engine = create_engine(sa_url, **kwargs)
        _CACHED_URL = raw_url
        _CACHED_ENGINE = engine
        _CACHED_SESSION_MAKER = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
        return _CACHED_ENGINE


def get_session_factory() -> sessionmaker[Session]:
    engine = get_engine()
    if engine is None or _CACHED_SESSION_MAKER is None:
        raise RuntimeError("DATABASE_URL is not configured.")
    return _CACHED_SESSION_MAKER


@contextmanager
def session_scope() -> Iterator[Session]:
    """Safe transactional database session manager."""
    factory = get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db_schema() -> None:
    """Create missing tables safely (non-destructive; Alembic handles versioned migrations)."""
    import db_models  # noqa: F401

    engine = get_engine()
    if engine is not None:
        Base.metadata.create_all(bind=engine)


def get_database_health() -> Dict[str, Any]:
    """Return safe, non-secret DB health metadata for /api/health."""
    raw_url = get_raw_database_url()
    if not raw_url:
        return {
            "configured": False,
            "mode": "json_fallback",
            "dialect": "json",
            "connected": False,
        }

    engine = get_engine()
    dialect_name = engine.dialect.name if engine is not None else "unknown"
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {
            "configured": True,
            "mode": "database",
            "dialect": dialect_name,
            "connected": True,
        }
    except Exception as exc:
        logger.error("Database connectivity check failed | dialect=%s exc=%s", dialect_name, type(exc).__name__)
        return {
            "configured": True,
            "mode": "database",
            "dialect": dialect_name,
            "connected": False,
            "error": type(exc).__name__,
        }


def reset_engine_cache() -> None:
    global _CACHED_URL, _CACHED_ENGINE, _CACHED_SESSION_MAKER
    with _ENGINE_LOCK:
        if _CACHED_ENGINE is not None:
            try:
                _CACHED_ENGINE.dispose()
            except Exception:
                pass
        _CACHED_URL = None
        _CACHED_ENGINE = None
        _CACHED_SESSION_MAKER = None
    try:
        from services.farmer_db import reset_schema_capabilities_cache

        reset_schema_capabilities_cache()
    except ImportError:
        pass
    try:
        from services.market_intelligence_service import clear_live_market_cache

        clear_live_market_cache()
    except ImportError:
        pass
