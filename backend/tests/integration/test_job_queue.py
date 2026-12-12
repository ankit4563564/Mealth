from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.workers import queue
from app.workers.queue import ClaimedJob
from app.workers.runner import HandlerRegistry, Worker

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("clean_jobs")]

KIND = "test.kind"


async def _job(engine: AsyncEngine, job_id: uuid.UUID) -> dict[str, Any]:
    async with engine.connect() as connection:
        row = (
            await connection.execute(
                text("SELECT * FROM background_jobs WHERE id = :id"), {"id": job_id}
            )
        ).one()
    return dict(row._mapping)


async def test_enqueue_is_idempotent(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory.begin() as session:
        first = await queue.enqueue(session, KIND, {"document_id": "d1"}, idempotency_key="d1")
        second = await queue.enqueue(session, KIND, {"document_id": "d1"}, idempotency_key="d1")
        other = await queue.enqueue(session, KIND, {"document_id": "d2"}, idempotency_key="d2")
    assert first == second
    assert other != first


async def test_enqueue_rolls_back_with_the_callers_transaction(
    engine: AsyncEngine, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    async with session_factory() as session:
        job_id = await queue.enqueue(session, KIND)
        await session.rollback()
    async with engine.connect() as connection:
        count = (
            await connection.execute(
                text("SELECT count(*) FROM background_jobs WHERE id = :id"), {"id": job_id}
            )
        ).scalar_one()
    assert count == 0


async def test_claims_are_exclusive_under_concurrency(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory.begin() as session:
        for index in range(5):
            await queue.enqueue(session, KIND, {"n": index})

    async def claim_one(worker: str) -> ClaimedJob | None:
        async with session_factory.begin() as session:
            return await queue.claim(session, worker_id=worker, kinds=[KIND])

    claimed = await asyncio.gather(*(claim_one(f"w{i}") for i in range(8)))
    job_ids = [job.id for job in claimed if job is not None]
    assert len(job_ids) == 5
    assert len(set(job_ids)) == 5


async def test_claim_respects_kind_priority_and_schedule(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory.begin() as session:
        await queue.enqueue(session, "other.kind")
        low = await queue.enqueue(session, KIND, priority=0)
        high = await queue.enqueue(session, KIND, priority=10)
        await session.execute(
            text("UPDATE background_jobs SET run_at = now() + interval '1 hour' WHERE id = :id"),
            {"id": high},
        )
        claimed = await queue.claim(session, worker_id="w", kinds=[KIND])
    assert claimed is not None
    assert claimed.id == low  # the high-priority job is not due yet


async def test_failure_retries_with_backoff_then_dies(
    engine: AsyncEngine, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    async with session_factory.begin() as session:
        job_id = await queue.enqueue(session, KIND, max_attempts=2)

    for attempt in (1, 2):
        async with session_factory.begin() as session:
            await session.execute(
                text("UPDATE background_jobs SET run_at = now() WHERE id = :id"), {"id": job_id}
            )
            job = await queue.claim(session, worker_id="w", kinds=[KIND])
            assert job is not None
            assert job.attempts == attempt
            assert await queue.fail(session, job.id, worker_id="w", error="boom")
        row = await _job(engine, job_id)
        if attempt == 1:
            assert row["status"] == "queued"
            assert row["run_at"] > row["updated_at"]  # scheduled in the future
        else:
            assert row["status"] == "dead"
            assert row["last_error"] == "boom"
            assert row["locked_by"] is None


async def test_only_the_lease_holder_can_finish_a_job(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory.begin() as session:
        await queue.enqueue(session, KIND)
        job = await queue.claim(session, worker_id="owner", kinds=[KIND])
        assert job is not None
        assert not await queue.complete(session, job.id, worker_id="intruder")
        assert await queue.extend_lease(session, job.id, worker_id="owner", lease_seconds=60)
        assert await queue.complete(session, job.id, worker_id="owner")


async def test_expired_leases_are_recovered(
    engine: AsyncEngine, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    async with session_factory.begin() as session:
        job_id = await queue.enqueue(session, KIND)
        await queue.claim(session, worker_id="crashed", kinds=[KIND], lease_seconds=60)
        await session.execute(
            text(
                "UPDATE background_jobs SET lease_expires_at = now() - interval '1 second' "
                "WHERE id = :id"
            ),
            {"id": job_id},
        )
        assert await queue.recover_expired_leases(session) == 1
    row = await _job(engine, job_id)
    assert row["status"] == "queued"
    assert row["locked_by"] is None


async def test_worker_runs_handlers_and_records_outcomes(
    engine: AsyncEngine, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    seen: list[dict[str, object]] = []

    async def succeed(job: ClaimedJob) -> None:
        seen.append(job.payload)

    async def explode(_: ClaimedJob) -> None:
        raise RuntimeError("provider unavailable")

    registry = HandlerRegistry()
    registry.register("test.ok", succeed)
    registry.register("test.fail", explode)
    worker = Worker(session_factory, registry, worker_id="test-worker")

    async with session_factory.begin() as session:
        ok_id = await queue.enqueue(session, "test.ok", {"document_id": "abc"})
        fail_id = await queue.enqueue(session, "test.fail")

    assert await worker.run_once()
    assert await worker.run_once()
    assert not await worker.run_once()

    assert seen == [{"document_id": "abc"}]
    assert (await _job(engine, ok_id))["status"] == "succeeded"
    failed = await _job(engine, fail_id)
    assert failed["status"] == "queued"
    assert failed["last_error"] == "RuntimeError: provider unavailable"
