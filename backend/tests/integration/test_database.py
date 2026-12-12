from __future__ import annotations

import asyncio

import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import check_database
from tests.conftest import alembic_config

pytestmark = pytest.mark.integration


async def test_database_check_passes_with_pgvector(engine: AsyncEngine) -> None:
    # The owner connection is not a safe API role; skip that part of the check here.
    await check_database(engine, require_restricted_role=False)


async def test_connections_use_utc(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        assert (await connection.execute(text("SHOW timezone"))).scalar_one() == "UTC"


async def test_vector_type_is_usable(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        distance = (
            await connection.execute(text("SELECT '[1,0,0]'::vector <-> '[0,1,0]'::vector"))
        ).scalar_one()
    assert distance == pytest.approx(2**0.5)


async def test_updated_at_trigger_runs_on_raw_sql_update(
    engine: AsyncEngine, clean_jobs: None
) -> None:
    async with engine.begin() as connection:
        job_id = (
            await connection.execute(
                text("INSERT INTO background_jobs (kind) VALUES ('t') RETURNING id")
            )
        ).scalar_one()
    await asyncio.sleep(0.01)
    async with engine.begin() as connection:
        await connection.execute(
            text("UPDATE background_jobs SET priority = 1 WHERE id = :id"), {"id": job_id}
        )
        created, updated = (
            await connection.execute(
                text("SELECT created_at, updated_at FROM background_jobs WHERE id = :id"),
                {"id": job_id},
            )
        ).one()
    assert updated > created


def test_migrations_downgrade_and_upgrade_cleanly(migrated_database_url: str) -> None:
    config = alembic_config(migrated_database_url)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    command.check(config)  # models and migrations agree
