import logging
import os
from pathlib import Path
from threading import Lock

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

load_dotenv()

logger = logging.getLogger(__name__)
_default_sqlite_path = Path(__file__).resolve().parents[1] / "invoice_guard.db"
SQLITE_FALLBACK_URL = os.getenv("SQLITE_FALLBACK_URL") or make_url(
    "sqlite://"
).set(database=str(_default_sqlite_path))

_database_url =os.getenv("DATABASE_URL")
SUPABASE_CONFIGURED = bool(_database_url and not _database_url.startswith("sqlite"))

fallback_engine = create_engine(
    SQLITE_FALLBACK_URL,
    connect_args={"check_same_thread": False},
)


def _create_primary_engine():
    if not _database_url:
        return fallback_engine

    url = make_url(_database_url)
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    connect_args = {"connect_timeout": 5} if url.drivername.startswith("postgresql") else {}
    return create_engine(
        url,
        connect_args=connect_args,
        pool_pre_ping=True,
    )


engine = _create_primary_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
FallbackSessionLocal = sessionmaker(bind=fallback_engine, autoflush=False, autocommit=False)
_remote_schema_lock = Lock()
_remote_schema_initialized = False


def _check_supabase_connection():
    global _remote_schema_initialized

    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))

    if not _remote_schema_initialized:
        with _remote_schema_lock:
            if not _remote_schema_initialized:
                from .models import Base

                Base.metadata.create_all(bind=engine)
                _remote_schema_initialized = True


def _select_session_factory():
    if not SUPABASE_CONFIGURED:
        return SessionLocal

    try:
        _check_supabase_connection()
    except SQLAlchemyError as error:
        logger.warning(
            "Supabase connection failed (%s); using local SQLite for this request.",
            type(error).__name__,
        )
        return FallbackSessionLocal
    return SessionLocal


def get_db():
    db = _select_session_factory()()
    try:
        yield db
    finally:
        db.close()
