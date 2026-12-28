import logging

from sqlalchemy.exc import SQLAlchemyError

from app import database


def test_uses_sqlite_fallback_when_supabase_connection_fails(monkeypatch, caplog):
    def fail_connection():
        raise SQLAlchemyError("connection unavailable")

    monkeypatch.setattr(database, "SUPABASE_CONFIGURED", True)
    monkeypatch.setattr(database, "_check_supabase_connection", fail_connection)

    with caplog.at_level(logging.WARNING):
        factory = database._select_session_factory()

    assert factory is database.FallbackSessionLocal
    assert "using local SQLite" in caplog.text


def test_get_db_can_query_sqlite_when_supabase_is_unavailable(monkeypatch):
    def fail_connection():
        raise SQLAlchemyError("connection unavailable")

    monkeypatch.setattr(database, "SUPABASE_CONFIGURED", True)
    monkeypatch.setattr(database, "_check_supabase_connection", fail_connection)
    dependency = database.get_db()
    session = next(dependency)

    try:
        assert session.execute(database.text("SELECT 1")).scalar_one() == 1
        assert session.get_bind() is database.fallback_engine
    finally:
        dependency.close()


def test_uses_supabase_session_when_connection_succeeds(monkeypatch):
    monkeypatch.setattr(database, "SUPABASE_CONFIGURED", True)
    monkeypatch.setattr(database, "_check_supabase_connection", lambda: None)

    assert database._select_session_factory() is database.SessionLocal


def test_uses_configured_local_database_without_supabase(monkeypatch):
    monkeypatch.setattr(database, "SUPABASE_CONFIGURED", False)

    assert database._select_session_factory() is database.SessionLocal


def test_postgres_url_uses_psycopg_driver(monkeypatch):
    monkeypatch.setattr(database, "_database_url", "postgresql://user:pass@localhost/invoices")

    engine = database._create_primary_engine()
    try:
        assert engine.dialect.driver == "psycopg"
    finally:
        engine.dispose()
