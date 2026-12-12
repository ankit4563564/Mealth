"""Database engine and session management (SQLAlchemy 2, async, psycopg 3)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, SessionTransaction

from app.core.config import Settings

RLS_USER_KEY = "mealth.rls_user_id"
# Background workers connect as a separate role whose policies read this setting
# instead of a user: a job may touch exactly one family per transaction.
RLS_JOB_FAMILY_KEY = "mealth.rls_job_family_id"


def create_engine(settings: Settings, database_url: str | None = None) -> AsyncEngine:
    connect_args: dict[str, Any] = {
        # Every connection works in UTC; the application never stores local times.
        "options": (
            f"-c timezone=UTC -c statement_timeout={settings.database_statement_timeout_ms}"
        ),
        "connect_timeout": max(1, int(settings.database_pool_timeout_seconds)),
    }
    if settings.database_disable_prepared_statements:
        connect_args["prepare_threshold"] = None
    return create_async_engine(
        database_url or settings.database_url.unicode_string(),
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_timeout=settings.database_pool_timeout_seconds,
        pool_pre_ping=True,
        connect_args=connect_args,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


# --- Row-level security context ---------------------------------------------------
#
# Policies read ``mealth.user_id``. It is always set with ``set_config(..., true)``,
# which scopes it to the current transaction: PostgreSQL discards it at COMMIT or
# ROLLBACK, so a pooled connection (or a PgBouncer server connection) never carries
# one request's identity into another. The user id is kept in ``session.info`` and
# re-applied at the start of every transaction the session begins.


def _apply_rls_context(connection: Connection, user_id: uuid.UUID | None) -> None:
    connection.execute(
        text("SELECT set_config('mealth.user_id', :user_id, true)"),
        {"user_id": str(user_id) if user_id else ""},
    )


def _apply_job_family_context(connection: Connection, family_id: uuid.UUID | None) -> None:
    connection.execute(
        text("SELECT set_config('mealth.job_family_id', :family_id, true)"),
        {"family_id": str(family_id) if family_id else ""},
    )


@event.listens_for(Session, "after_begin")
def _on_transaction_begin(
    session: Session, transaction: SessionTransaction, connection: Connection
) -> None:
    user_id = session.info.get(RLS_USER_KEY)
    if user_id is not None:
        _apply_rls_context(connection, user_id)
    family_id = session.info.get(RLS_JOB_FAMILY_KEY)
    if family_id is not None:
        _apply_job_family_context(connection, family_id)


async def set_rls_user(session: AsyncSession, user_id: uuid.UUID | None) -> None:
    """Act as ``user_id`` for row-level security, now and in later transactions."""
    if user_id is None:
        session.info.pop(RLS_USER_KEY, None)
    else:
        session.info[RLS_USER_KEY] = user_id
    if session.in_transaction():
        connection = await session.connection()
        await connection.run_sync(_apply_rls_context, user_id)


async def set_job_family(session: AsyncSession, family_id: uuid.UUID | None) -> None:
    """Scope a worker session to one family's rows (worker role policies only)."""
    if family_id is None:
        session.info.pop(RLS_JOB_FAMILY_KEY, None)
    else:
        session.info[RLS_JOB_FAMILY_KEY] = family_id
    if session.in_transaction():
        connection = await session.connection()
        await connection.run_sync(_apply_job_family_context, family_id)


def rls_user(session: AsyncSession) -> uuid.UUID | None:
    value = session.info.get(RLS_USER_KEY)
    return value if isinstance(value, uuid.UUID) else None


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


class UnsafeDatabaseRoleError(RuntimeError):
    """The API is connected as a role that row-level security does not restrict."""


async def check_database_role(connection: Any) -> None:
    row = (
        await connection.execute(
            text(
                "SELECT r.rolsuper, r.rolbypassrls,"
                " EXISTS (SELECT 1 FROM pg_tables t WHERE t.schemaname = 'public'"
                "         AND t.tableowner = current_user) AS owns_tables"
                " FROM pg_roles r WHERE r.rolname = current_user"
            )
        )
    ).one()
    problems = [
        name
        for name, flag in (
            ("superuser", row.rolsuper),
            ("bypasses row-level security", row.rolbypassrls),
            ("owns application tables", row.owns_tables),
        )
        if flag
    ]
    if problems:
        raise UnsafeDatabaseRoleError("database role " + ", ".join(problems))


async def check_database(engine: AsyncEngine, *, require_restricted_role: bool = True) -> None:
    """Raise if the database is unreachable, misconfigured or connected as an unsafe role."""
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
        if require_restricted_role:
            await check_database_role(connection)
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
