"""Alembic environment: runs migrations with the async psycopg engine."""

import asyncio
from logging.config import fileConfig

from alembic import context
from pydantic import PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from app.db.models import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


class MigrationSettings(BaseSettings):
    """Only the database URL is needed to migrate; other app settings are not required."""

    model_config = SettingsConfigDict(
        env_prefix="MEALTH_", env_file=("../.env", ".env"), extra="ignore"
    )
    database_url: PostgresDsn


def database_url() -> str:
    override = config.attributes.get("database_url")
    if isinstance(override, str):
        return override
    return MigrationSettings().database_url.unicode_string()  # type: ignore[call-arg]


def run_migrations_offline() -> None:
    context.configure(
        url=database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine = create_async_engine(database_url(), poolclass=pool.NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
