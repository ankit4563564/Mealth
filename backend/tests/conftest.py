"""Shared test fixtures.

Unit tests need no infrastructure. Integration tests (``-m integration``) need a
PostgreSQL database with pgvector, given by ``MEALTH_TEST_DATABASE_URL``; they are
skipped when it is not set.

Two connections are used, exactly as in production:

* ``MEALTH_TEST_DATABASE_URL``: the schema owner. Runs migrations and test fixtures.
* ``MEALTH_TEST_APP_DATABASE_URL``: the restricted ``mealth_app`` role the API uses,
  so API and direct-database tests exercise row-level security for real.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Environment, LogFormat, Settings
from app.core.database import create_engine, create_session_factory
from app.core.state import AppResources
from app.integrations.otp import RecordingOtpSender
from app.main import create_app

BACKEND_ROOT = Path(__file__).resolve().parents[1]
TEST_DATABASE_URL = os.environ.get("MEALTH_TEST_DATABASE_URL")
TEST_APP_DATABASE_URL = os.environ.get("MEALTH_TEST_APP_DATABASE_URL")

TEST_TOKEN_SECRET = "test-token-secret-0123456789abcdefghijklmnop"
TEST_PEPPER = "test-pepper-0123456789abcdefghijklmnopqrstuv"


def make_settings(**overrides: Any) -> Settings:
    """Settings built only from explicit values, never from the developer's .env."""
    values: dict[str, Any] = {
        "environment": Environment.TEST,
        "log_format": LogFormat.CONSOLE,
        "log_level": "WARNING",
        "database_url": TEST_DATABASE_URL
        or "postgresql+psycopg://mealth:unused@127.0.0.1:1/mealth_unit_tests",
        "object_storage_endpoint_url": "http://127.0.0.1:1",
        "object_storage_bucket": "mealth-test",
        "object_storage_access_key_id": "test-access-key",
        "object_storage_secret_access_key": "test-secret-key",
        "readiness_timeout_seconds": 1.0,
        "auth_token_secret": TEST_TOKEN_SECRET,
        "auth_pepper": TEST_PEPPER,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


class FakeStorage:
    def __init__(self, error: Exception | None = None) -> None:
        self.bucket = "mealth-test"
        self.error = error

    async def check(self) -> None:
        if self.error is not None:
            raise self.error


def fake_resources(settings: Settings, storage: FakeStorage | None = None) -> AppResources:
    engine = create_engine(settings)  # lazy: never connects unless used
    return AppResources(
        settings=settings,
        engine=engine,
        session_factory=create_session_factory(engine),
        storage=storage or FakeStorage(),
        otp_sender=RecordingOtpSender(),
    )


def build_client(
    settings: Settings | None = None, storage: FakeStorage | None = None
) -> tuple[FastAPI, TestClient]:
    settings = settings or make_settings()
    app = create_app(settings, resource_factory=lambda s: fake_resources(s, storage))
    return app, TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def client() -> Iterator[TestClient]:
    _, test_client = build_client()
    with test_client:
        yield test_client


# --- integration fixtures -------------------------------------------------------------


def alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    config.attributes["database_url"] = database_url
    return config


@pytest.fixture(scope="session")
def migrated_database_url() -> str:
    if not TEST_DATABASE_URL:
        pytest.skip("MEALTH_TEST_DATABASE_URL is not set")
    config = alembic_config(TEST_DATABASE_URL)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    return TEST_DATABASE_URL


@pytest.fixture(scope="session")
async def engine(migrated_database_url: str) -> AsyncIterator[AsyncEngine]:
    test_engine = create_engine(make_settings(database_url=migrated_database_url))
    yield test_engine
    await test_engine.dispose()


@pytest.fixture(scope="session")
def session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return create_session_factory(engine)


@pytest.fixture
async def clean_jobs(engine: AsyncEngine) -> None:
    from sqlalchemy import text

    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE background_jobs"))


# --- access-control fixtures ----------------------------------------------------------

DATA_TABLES = (
    "caregiver_assignments",
    "family_invitations",
    "family_members",
    "family_memberships",
    "refresh_tokens",
    "recovery_codes",
    "auth_sessions",
    "user_identities",
    "otp_challenges",
    "auth_rate_events",
    "audit_events",
    "families",
    "users",
)


@pytest.fixture(scope="session")
def app_database_url(migrated_database_url: str) -> str:
    if not TEST_APP_DATABASE_URL:
        pytest.skip("MEALTH_TEST_APP_DATABASE_URL is not set")
    return TEST_APP_DATABASE_URL


@pytest.fixture(scope="session")
async def app_engine(app_database_url: str) -> AsyncIterator[AsyncEngine]:
    """Connects as the restricted application role, exactly like the API."""
    test_engine = create_engine(make_settings(database_url=app_database_url))
    yield test_engine
    await test_engine.dispose()


async def reset_data(owner_engine: AsyncEngine) -> None:
    """Empties every identity/family table. Runs as the owner with triggers disabled,
    because the audit log refuses TRUNCATE by design (local superuser only)."""
    from sqlalchemy import text

    async with owner_engine.begin() as connection:
        await connection.execute(text("SET LOCAL session_replication_role = replica"))
        await connection.execute(text(f"TRUNCATE {', '.join(DATA_TABLES)} CASCADE"))


@pytest.fixture
async def clean_db(engine: AsyncEngine) -> None:
    await reset_data(engine)


@pytest.fixture
async def api(
    app_engine: AsyncEngine, clean_db: None
) -> AsyncIterator[tuple[Any, RecordingOtpSender]]:
    """An in-process API backed by the real database through the restricted role."""
    import httpx2

    settings = make_settings(database_url=TEST_APP_DATABASE_URL)
    sender = RecordingOtpSender()
    resources = AppResources(
        settings=settings,
        engine=app_engine,
        session_factory=create_session_factory(app_engine),
        storage=FakeStorage(),
        otp_sender=sender,
    )
    app = create_app(settings, resource_factory=lambda _: resources)
    app.state.resources = resources  # ASGITransport does not run the lifespan
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://mealth.test") as client:
        yield client, sender
