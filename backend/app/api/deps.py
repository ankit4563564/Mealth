"""Shared FastAPI dependencies."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import session_scope
from app.core.state import AppResources


def get_resources(request: Request) -> AppResources:
    resources: AppResources = request.app.state.resources
    return resources


Resources = Annotated[AppResources, Depends(get_resources)]


async def get_db_session(resources: Resources) -> AsyncIterator[AsyncSession]:
    """A unit-of-work session: committed when the request succeeds, rolled back otherwise."""
    async for session in session_scope(resources.session_factory):
        yield session


DbSession = Annotated[AsyncSession, Depends(get_db_session)]
