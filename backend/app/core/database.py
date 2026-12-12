"""Database engine and session management (SQLAlchemy 2, async, psycopg 3)."""

from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings


def create_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.database_url.unicode_string(),
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_timeout=settings.database_pool_timeout_seconds,
        pool_pre_ping=True,
        connect_args={
            # Every connection works in UTC; the application never stores local times.
            "options": (
                f"-c timezone=UTC -c statement_timeout={settings.database_statement_timeout_ms}"
            ),
            "connect_timeout": max(1, int(settings.database_pool_timeout_seconds)),
        },
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


async def session_scope(
    factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """Yield a session that commits on success and rolls back on error."""
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except BaseException:
            await session.rollback()
            raise


REQUIRED_EXTENSIONS = ("vector",)


async def check_database(engine: AsyncEngine) -> None:
    """Raise if the database is unreachable or required extensions are missing."""
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
        installed = set(
            (
                await connection.execute(
                    text("SELECT extname FROM pg_extension WHERE extname = ANY(:names)"),
                    {"names": list(REQUIRED_EXTENSIONS)},
                )
            ).scalars()
        )
    missing = sorted(set(REQUIRED_EXTENSIONS) - installed)
    if missing:
        raise RuntimeError(f"missing database extensions: {', '.join(missing)}")
