"""Background worker loop.

Each job runs in three short transactions — claim, handle, finish — so no database
connection is held while a handler talks to slow external systems (OCR, AI providers).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import socket
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.workers import queue
from app.workers.queue import ClaimedJob

logger = logging.getLogger(__name__)

JobHandler = Callable[[ClaimedJob], Awaitable[None]]


@dataclass
class HandlerRegistry:
    """Maps job kinds to handlers. Feature modules register their handlers at startup."""

    _handlers: dict[str, JobHandler] = field(default_factory=dict)

    def register(self, kind: str, handler: JobHandler) -> None:
        if kind in self._handlers:
            raise ValueError(f"handler already registered for job kind {kind!r}")
        self._handlers[kind] = handler

    def get(self, kind: str) -> JobHandler:
        return self._handlers[kind]

    @property
    def kinds(self) -> list[str]:
        return sorted(self._handlers)


def default_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"


class Worker:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        registry: HandlerRegistry,
        *,
        queues: list[str] | None = None,
        worker_id: str | None = None,
        lease_seconds: int = 300,
        poll_interval_seconds: float = 2.0,
    ) -> None:
        self._sessions = session_factory
        self._registry = registry
        self._queues = queues or [queue.DEFAULT_QUEUE]
        self.worker_id = worker_id or default_worker_id()
        self._lease_seconds = lease_seconds
        self._poll_interval = poll_interval_seconds

    async def run_once(self) -> bool:
        """Process at most one job. Returns True if a job was processed."""
        if not self._registry.kinds:
            return False
        async with self._sessions.begin() as session:
            await queue.recover_expired_leases(session)
            job = await queue.claim(
                session,
                worker_id=self.worker_id,
                kinds=self._registry.kinds,
                queues=self._queues,
                lease_seconds=self._lease_seconds,
            )
        if job is None:
            return False

        log_context: dict[str, Any] = {"job_id": str(job.id), "kind": job.kind}
        try:
            await asyncio.wait_for(self._registry.get(job.kind)(job), timeout=self._lease_seconds)
        except Exception as exc:
            logger.warning("job failed", extra={**log_context, "attempt": job.attempts})
            async with self._sessions.begin() as session:
                await queue.fail(
                    session, job.id, worker_id=self.worker_id, error=f"{type(exc).__name__}: {exc}"
                )
            return True

        async with self._sessions.begin() as session:
            if not await queue.complete(session, job.id, worker_id=self.worker_id):
                logger.warning("job lease lost before completion", extra=log_context)
        logger.info("job succeeded", extra=log_context)
        return True

    async def run_forever(self, stop: asyncio.Event) -> None:
        logger.info(
            "worker started", extra={"worker_id": self.worker_id, "kinds": self._registry.kinds}
        )
        while not stop.is_set():
            try:
                processed = await self.run_once()
            except Exception:
                logger.exception("worker iteration failed")
                processed = False
            if not processed:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=self._poll_interval)
        logger.info("worker stopped", extra={"worker_id": self.worker_id})
