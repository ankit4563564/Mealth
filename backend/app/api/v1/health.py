"""Versioned API status endpoint used by clients (e.g. the Android app) on startup."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import Resources

router = APIRouter(tags=["health"])


class ApiHealthResponse(BaseModel):
    status: str
    service: str
    version: str
    api_version: str


@router.get("/health", response_model=ApiHealthResponse, summary="API status")
async def api_health(resources: Resources) -> ApiHealthResponse:
    """Confirms the v1 API is being served and reports the server version.

    This is intentionally lightweight; dependency readiness is reported by
    ``GET /health/ready``.
    """
    return ApiHealthResponse(
        status="ok",
        service=resources.settings.app_name,
        version=resources.settings.app_version,
        api_version="v1",
    )
