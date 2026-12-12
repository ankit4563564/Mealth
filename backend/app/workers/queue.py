"""Durable job queue on PostgreSQL.

Guarantees:

* **Idempotent enqueue** — a ``(kind, idempotency_key)`` pair is stored at most once.
* **Exclusive claims** — ``FOR UPDATE SKIP LOCKED`` lets many workers poll safely.
* **Leases** — a claimed job belongs to one worker until its lease expires.
* **Recovery** — jobs whose lease expired (crashed worker) are re-queued.
* **Retries** — failures are retried with capped exponential backoff, then marked dead.

Delivery is at-least-once, so handlers must be idempotent.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

DEFAULT_QUEUE = "default"
MAX_BACKOFF_SECONDS = 3600
_MAX_ERROR_LENGTH = 2000

Executor = AsyncSession | AsyncConnection


@dataclass(frozen=True, slots=True)
class ClaimedJob:
    id: uuid.UUID
    queue: str
    kind: str
    payload: dict[str, Any]
    attempts: int
    max_attempts: int
    lease_expires_at: datetime


async def enqueue(
    db: Executor,
    kind: str,
    payload: dict[str, Any] | None = None,
    *,
    queue: str = DEFAULT_QUEUE,
    idempotency_key: str | None = None,
    run_at: datetime | None = None,
    priority: int = 0,
    max_attempts: int = 5,
) -> uuid.UUID:
    """Insert a job (or return the existing one for the same idempotency key).

    Runs inside the caller's transaction so a job is only visible if the business
    change that produced it commits.
    """
    params = {
        "kind": kind,
        "payload": payload or {},
        "queue": queue,
        "idempotency_key": idempotency_key,
        "run_at": run_at,
        "priority": priority,
        "max_attempts": max_attempts,
    }
    inserted = await db.execute(
        text(
            """
            INSERT INTO background_jobs
                (kind, payload, queue, idempotency_key, run_at, priority, max_attempts)
            VALUES (:kind, :payload, :queue, :idempotency_key,
                    COALESCE(:run_at, now()), :priority, :max_attempts)
            ON CONFLICT (kind, idempotency_key) WHERE idempotency_key IS NOT NULL
            DO NOTHING
            RETURNING id
            """
        ).bindparams(bindparam("payload", type_=JSONB)),
        params,
    )
    job_id = inserted.scalar_one_or_none()
    if job_id is not None:
        return uuid.UUID(str(job_id))
    existing = await db.execute(
        text("SELECT id FROM background_jobs WHERE kind = :kind AND idempotency_key = :key"),
        {"kind": kind, "key": idempotency_key},
    )
    return uuid.UUID(str(existing.scalar_one()))


async def claim(
    db: Executor,
    *,
    worker_id: str,
    kinds: list[str],
    queues: list[str] | None = None,
    lease_seconds: int = 300,
) -> ClaimedJob | None:
    """Atomically take the next due job of one of ``kinds`` and lease it to ``worker_id``."""
    row = (
        await db.execute(
            text(
                """
                UPDATE background_jobs AS job
                SET status = 'running',
                    attempts = job.attempts + 1,
                    locked_by = :worker_id,
                    lease_expires_at = now() + make_interval(secs => :lease_seconds)
                WHERE job.id = (
                    SELECT id FROM background_jobs
                    WHERE status = 'queued'
                      AND run_at <= now()
                      AND queue = ANY(:queues)
                      AND kind = ANY(:kinds)
                    ORDER BY priority DESC, run_at, created_at
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                )
                RETURNING job.id, job.queue, job.kind, job.payload, job.attempts,
                          job.max_attempts, job.lease_expires_at
                """
            ),
            {
                "worker_id": worker_id,
                "kinds": kinds,
                "queues": queues or [DEFAULT_QUEUE],
                "lease_seconds": lease_seconds,
            },
        )
    ).one_or_none()
    if row is None:
        return None
    return ClaimedJob(
        id=row.id,
        queue=row.queue,
        kind=row.kind,
        payload=row.payload,
        attempts=row.attempts,
        max_attempts=row.max_attempts,
        lease_expires_at=row.lease_expires_at,
    )


async def complete(db: Executor, job_id: uuid.UUID, *, worker_id: str) -> bool:
    """Mark a job succeeded. Returns False if this worker no longer holds the lease."""
    result = await db.execute(
        text(
            """
            UPDATE background_jobs
            SET status = 'succeeded', completed_at = now(),
                locked_by = NULL, lease_expires_at = NULL, last_error = NULL
            WHERE id = :id AND status = 'running' AND locked_by = :worker_id
            RETURNING id
            """
        ),
        {"id": job_id, "worker_id": worker_id},
    )
    return result.scalar_one_or_none() is not None


async def fail(db: Executor, job_id: uuid.UUID, *, worker_id: str, error: str) -> bool:
    """Record a failed attempt: retry with backoff, or mark dead when out of attempts."""
    result = await db.execute(
        text(
            """
            UPDATE background_jobs
            SET status = CASE WHEN attempts >= max_attempts THEN 'dead' ELSE 'queued' END,
                run_at = CASE WHEN attempts >= max_attempts THEN run_at
                              ELSE now() + make_interval(
                                  secs => LEAST(power(2, GREATEST(attempts, 1)), :max_backoff))
                         END,
                completed_at = CASE WHEN attempts >= max_attempts THEN now() END,
                locked_by = NULL, lease_expires_at = NULL, last_error = :error
            WHERE id = :id AND status = 'running' AND locked_by = :worker_id
            RETURNING id
            """
        ),
        {
            "id": job_id,
            "worker_id": worker_id,
            "error": error[:_MAX_ERROR_LENGTH],
            "max_backoff": MAX_BACKOFF_SECONDS,
        },
    )
    return result.scalar_one_or_none() is not None


async def extend_lease(
    db: Executor, job_id: uuid.UUID, *, worker_id: str, lease_seconds: int
) -> bool:
    """Heartbeat for long-running handlers. Returns False if the lease was lost."""
    result = await db.execute(
        text(
            """
            UPDATE background_jobs
            SET lease_expires_at = now() + make_interval(secs => :lease_seconds)
            WHERE id = :id AND status = 'running' AND locked_by = :worker_id
            RETURNING id
            """
        ),
        {"id": job_id, "worker_id": worker_id, "lease_seconds": lease_seconds},
    )
    return result.scalar_one_or_none() is not None


async def recover_expired_leases(db: Executor) -> int:
    """Return jobs abandoned by crashed workers to the queue (or mark them dead)."""
    result = await db.execute(
        text(
            """
            UPDATE background_jobs
            SET status = CASE WHEN attempts >= max_attempts THEN 'dead' ELSE 'queued' END,
                completed_at = CASE WHEN attempts >= max_attempts THEN now() END,
                locked_by = NULL, lease_expires_at = NULL,
                last_error = 'lease expired before the job finished'
            WHERE status = 'running' AND lease_expires_at < now()
            RETURNING id
            """
        )
    )
    return len(result.all())
