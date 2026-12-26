from __future__ import annotations

import os
import sys
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from database import Base, get_raw_database_url, normalize_sqlalchemy_url  # noqa: E402
import db_models  # noqa: F401,E402

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _resolve_url_and_args() -> tuple[str, dict]:
    x_args = context.get_x_argument(as_dictionary=True)
    raw_url = (
        x_args.get("url")
        or config.get_main_option("sqlalchemy.url")
        or get_raw_database_url()
        or ""
    ).strip()
    if not raw_url:
        raise RuntimeError(
            "DATABASE_URL is not configured. Set DATABASE_URL in backend/.env or environment, "
            "or pass `-x url=mysql+pymysql://...` before running Alembic migrations."
        )
    return normalize_sqlalchemy_url(raw_url)


def run_migrations_offline() -> None:
    sa_url, _ = _resolve_url_and_args()
    context.configure(
        url=sa_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    sa_url, connect_args = _resolve_url_and_args()
    connectable = create_engine(
        sa_url,
        connect_args=connect_args,
        poolclass=pool.NullPool,
        future=True,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
