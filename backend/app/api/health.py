"""Infrastructure health probes (unversioned; consumed by orchestrators, not clients)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from enum import StrEnum

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.api.deps import Resources
from app.core.database import check_database

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["health"])


class CheckStatus(StrEnum):
    OK = "ok"
    FAILED = "failed"


class LivenessResponse(BaseModel):
    status: str = "alive"


class DependencyCheck(BaseModel):
    status: CheckStatus
    duration_ms: float
    error: str | None = None


class ReadinessResponse(BaseModel):
    status: str
    checks: dict[str, DependencyCheck]


@router.get("/live", response_model=LivenessResponse, summary="Process liveness")
async def live() -> LivenessResponse:
    """Returns 200 while the process can serve requests. Never checks dependencies,
    so a database outage does not cause the orchestrator to restart healthy pods."""
    return LivenessResponse()


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse}},
    summary="Dependency readiness",
)
async def ready(resources: Resources) -> JSONResponse:
    """Returns 200 only when PostgreSQL (with pgvector) and object storage are reachable."""
    timeout = resources.settings.readiness_timeout_seconds
    names_and_checks: dict[str, Callable[[], Awaitable[None]]] = {
        "database": lambda: check_database(
            resources.engine,
            require_restricted_role=resources.settings.database_require_restricted_role,
        ),
        "object_storage": resources.storage.check,
    }
    results = await asyncio.gather(
        *(
            _run_check(name, check, limit_seconds=timeout)
            for name, check in names_and_checks.items()
        )
    )
    checks = dict(zip(names_and_checks, results, strict=True))
    healthy = all(check.status is CheckStatus.OK for check in checks.values())
    body = ReadinessResponse(status="ready" if healthy else "not_ready", checks=checks)
    return JSONResponse(
        status_code=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
        content=body.model_dump(mode="json"),
    )


async def _run_check(
    name: str, check: Callable[[], Awaitable[None]], *, limit_seconds: float
) -> DependencyCheck:
    loop = asyncio.get_running_loop()
    started = loop.time()
    error: str | None = None
    try:
        async with asyncio.timeout(limit_seconds):
            await check()
    except TimeoutError:
        error = "timed out"
    except Exception as exc:
        # Details go to the log only; the response stays generic to avoid leaking
        # hostnames, credentials or driver internals.
        logger.warning("readiness check failed", extra={"check": name, "error": repr(exc)})
        error = "unavailable"
    duration_ms = round((loop.time() - started) * 1000, 2)
    if error is not None:
        return DependencyCheck(status=CheckStatus.FAILED, duration_ms=duration_ms, error=error)
    return DependencyCheck(status=CheckStatus.OK, duration_ms=duration_ms)
