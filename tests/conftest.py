"""Общие фикстуры для API-тестов на настоящей Postgres (#7).

Чистая логика (парсеры, расчёты) тестируется без БД. Тесты с фикстурой `client`
идут на реальной Postgres через ASGI-приложение: миграции `alembic upgrade head`
применяются один раз за сессию, между тестами таблицы очищаются.

Защита: схему пересоздаём только в БД, в имени которой есть «test», — чтобы случайно
не стереть рабочую базу. Нет Postgres или имя не тестовое — такие тесты
пропускаются (локально без БД всё остальное проходит).

Локально:  DATABASE_URL=postgresql+asyncpg://user:pw@127.0.0.1:5432/finance_test pytest
В CI — сервис postgres и REQUIRE_DB=1 (тесты с БД не пропускаются молча), см. .github/workflows/ci.yml.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-for-ci")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://local:local@127.0.0.1:5432/no_local_db")

ROOT = Path(__file__).resolve().parent.parent
# таблицы-справочники, заполняемые миграциями: их не очищаем между тестами
_KEEP_TABLES = {"alembic_version", "jira_project_links"}


def _database_url() -> str:
    return os.environ.get("DATABASE_URL", "")


def _db_unavailable_reason() -> str | None:
    url = _database_url()
    if not url:
        return "DATABASE_URL не задан"
    name = url.rsplit("/", 1)[-1].split("?")[0]
    if "test" not in name:
        return f"БД «{name}» не тестовая (в имени нет «test») — схему не трогаем"
    import time

    from sqlalchemy import create_engine, text

    last = "?"
    for attempt in range(15):  # сервис Postgres в CI поднимается параллельно с job
        try:
            engine = create_engine(url.replace("+asyncpg", "+psycopg2"))
            with engine.connect() as conn:
                conn.execute(text("select 1"))
            engine.dispose()
            return None
        except Exception as exc:  # noqa: BLE001
            last = type(exc).__name__
            if not os.environ.get("REQUIRE_DB") and attempt >= 1:
                break  # локально ждать нечего
            time.sleep(2)
    return f"Postgres недоступна: {last}"


@pytest.fixture(scope="session")
def database():
    """Схема приложения в тестовой БД (создаётся миграциями один раз за сессию)."""
    reason = _db_unavailable_reason()
    if reason:
        if os.environ.get("REQUIRE_DB"):
            pytest.fail(f"REQUIRE_DB=1, но БД недоступна: {reason}")  # в CI не пропускаем молча
        pytest.skip(reason)

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    sync_url = _database_url().replace("+asyncpg", "+psycopg2")
    engine = create_engine(sync_url, isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(cfg, "head")
    return sync_url


@pytest.fixture()
def sync_engine(database):
    from sqlalchemy import create_engine

    engine = create_engine(database)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=False)
def clean_db(sync_engine):
    """Очищает данные перед тестом; справочники из миграций оставляет, автосинк выключает."""
    from sqlalchemy import text

    with sync_engine.begin() as conn:
        tables = [
            r[0]
            for r in conn.execute(
                text("select tablename from pg_tables where schemaname = 'public'")
            )
            if r[0] not in _KEEP_TABLES
        ]
        conn.execute(text("TRUNCATE " + ", ".join(f'"{t}"' for t in tables) + " RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture()
def app_client(clean_db, database):
    """TestClient поверх приложения с БД без пула соединений (каждый запрос — свой цикл)."""
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.db.database import get_db
    from app.main import app

    engine = create_async_engine(_database_url(), poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def override_get_db():
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    # без `with` — lifespan (планировщик, bootstrap админа) не запускается
    client = TestClient(app)
    client.session_factory = sessions
    yield client
    app.dependency_overrides.pop(get_db, None)


def _make_user(sync_engine, role: str, email: str | None = None) -> dict:
    from sqlalchemy.orm import Session

    from app.auth import hash_password
    from app.models import User

    email = email or f"{role}-{uuid.uuid4().hex[:6]}@test.local"
    with Session(sync_engine) as session:
        session.add(
            User(
                email=email,
                hashed_password=hash_password("secret-pass-1"),
                full_name=f"Test {role}",
                role=role,
                is_active=True,
            )
        )
        session.commit()
    return {"email": email, "password": "secret-pass-1"}


def _login_headers(client, creds: dict) -> dict:
    resp = client.post("/api/auth/login", data={"username": creds["email"], "password": creds["password"]})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture()
def admin_headers(app_client, sync_engine):
    return _login_headers(app_client, _make_user(sync_engine, "admin"))


@pytest.fixture()
def accountant_headers(app_client, sync_engine):
    return _login_headers(app_client, _make_user(sync_engine, "accountant"))


@pytest.fixture()
def make_user(sync_engine):
    return lambda role, email=None: _make_user(sync_engine, role, email)
