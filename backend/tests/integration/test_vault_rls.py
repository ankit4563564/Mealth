"""Row-level security on the vault tables, tested with raw SQL as the API role and as the
worker role. Nothing here goes through the API's own checks."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from tests.conftest import VaultApi
from tests.integration.actors import World, build_world
from tests.integration.vault_helpers import upload
from tests.samples import text_pdf

pytestmark = pytest.mark.integration

VAULT_TABLES = (
    "medical_documents",
    "document_versions",
    "document_tags",
    "document_events",
    "document_pages",
    "extraction_runs",
    "document_classifications",
    "extracted_items",
    "extracted_fields",
    "extraction_corrections",
    "confirmed_facts",
    "vault_domain_events",
)


@pytest.fixture
async def seeded(vault_api: VaultApi) -> tuple[World, dict[str, Any]]:
    world = await build_world(vault_api.client, vault_api.sender)
    client = vault_api.client
    docs = {
        "dadi": await upload(
            client, world.asha, world.sharma, world.dadi["id"], text_pdf(["d"]), tags=["bp"]
        ),
        "papa": await upload(client, world.asha, world.sharma, world.papa["id"], text_pdf(["p"])),
        "nani": await upload(client, world.neha, world.patel, world.nani["id"], text_pdf(["n"])),
    }
    return world, docs


async def _as_user(connection: AsyncConnection, user_id: uuid.UUID | None) -> None:
    await connection.execute(
        text("SELECT set_config('mealth.user_id', :u, true)"), {"u": str(user_id or "")}
    )


async def _as_job(connection: AsyncConnection, family_id: uuid.UUID | str | None) -> None:
    await connection.execute(
        text("SELECT set_config('mealth.job_family_id', :f, true)"), {"f": str(family_id or "")}
    )


async def _families(connection: AsyncConnection, table: str) -> set[str]:
    rows = await connection.execute(text(f"SELECT family_id::text FROM {table}"))  # noqa: S608
    return set(rows.scalars())


async def _doc_ids(connection: AsyncConnection) -> set[str]:
    return set((await connection.execute(text("SELECT id::text FROM medical_documents"))).scalars())


async def _sqlstate(connection: AsyncConnection, sql: str, params: dict[str, Any]) -> str | None:
    savepoint = await connection.begin_nested()
    try:
        result = await connection.execute(text(sql), params)
    except DBAPIError as exc:
        await savepoint.rollback()
        return str(getattr(exc.orig, "sqlstate", "unknown"))
    await savepoint.rollback()
    return None if result.rowcount != 0 else "no_rows"


async def test_without_context_nothing_is_visible_to_either_role(
    seeded: Any, app_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    for engine in (app_engine, worker_engine):
        async with engine.begin() as connection:
            for table in VAULT_TABLES:
                assert await _families(connection, table) == set(), (engine.url.username, table)


async def test_app_role_sees_only_documents_of_members_it_may_access(
    seeded: Any, app_engine: AsyncEngine
) -> None:
    world, docs = seeded
    async with app_engine.begin() as connection:
        await _as_user(connection, world.asha.user_id)
        assert await _doc_ids(connection) == {docs["dadi"]["id"], docs["papa"]["id"]}
        for table in ("document_versions", "document_tags", "document_events"):
            assert await _families(connection, table) == {str(world.sharma)}
    async with app_engine.begin() as connection:
        await _as_user(connection, world.meena.user_id)  # caregiver assigned to Dadi only
        assert await _doc_ids(connection) == {docs["dadi"]["id"]}
        versions = await connection.execute(text("SELECT document_id::text FROM document_versions"))
        assert set(versions.scalars()) == {docs["dadi"]["id"]}
    async with app_engine.begin() as connection:
        await _as_user(connection, world.neha.user_id)
        assert await _doc_ids(connection) == {docs["nani"]["id"]}
    async with app_engine.begin() as connection:
        await _as_user(connection, uuid.uuid4())  # a valid-looking but unknown user
        assert await _doc_ids(connection) == set()


async def test_app_role_cannot_write_into_another_family(
    seeded: Any, app_engine: AsyncEngine
) -> None:
    world, docs = seeded
    async with app_engine.connect() as connection, connection.begin():
        await _as_user(connection, world.neha.user_id)
        # Update/delete of rows it cannot see touch nothing.
        assert (
            await _sqlstate(
                connection,
                "UPDATE medical_documents SET title = 'x' WHERE id = :d",
                {"d": docs["dadi"]["id"]},
            )
            == "no_rows"
        )
        # Inserting a document into Sharma (with a Sharma member) is refused.
        assert (
            await _sqlstate(
                connection,
                "INSERT INTO medical_documents"
                " (family_id, member_id, title, uploaded_by_user_id, content_sha256)"
                " VALUES (:f, :m, 't', :u, repeat('0', 64))",
                {"f": world.sharma, "m": world.dadi["id"], "u": world.neha.user_id},
            )
            == "42501"
        )
        # Mixing their own family with a Sharma member is refused too.
        assert (
            await _sqlstate(
                connection,
                "INSERT INTO medical_documents"
                " (family_id, member_id, title, uploaded_by_user_id, content_sha256)"
                " VALUES (:f, :m, 't', :u, repeat('0', 64))",
                {"f": world.patel, "m": world.dadi["id"], "u": world.neha.user_id},
            )
            == "42501"
        )
        # Tagging another family's document is refused.
        assert (
            await _sqlstate(
                connection,
                "INSERT INTO document_tags (document_id, family_id, tag) VALUES (:d, :f, 'x')",
                {"d": docs["dadi"]["id"], "f": world.patel},
            )
            == "42501"
        )
    async with app_engine.connect() as connection, connection.begin():
        await _as_user(connection, world.meena.user_id)
        # The caregiver cannot move Dadi's document to Papa at the database level either.
        assert (
            await _sqlstate(
                connection,
                "UPDATE medical_documents SET member_id = :m WHERE id = :d",
                {"m": world.papa["id"], "d": docs["dadi"]["id"]},
            )
            == "42501"
        )


async def test_app_role_cannot_rewrite_pipeline_output_or_history(
    seeded: Any, app_engine: AsyncEngine
) -> None:
    world, docs = seeded
    async with app_engine.connect() as connection, connection.begin():
        await _as_user(connection, world.asha.user_id)
        for sql in (
            "UPDATE document_versions SET sha256 = repeat('0', 64)",
            "UPDATE document_versions SET storage_key = 'elsewhere'",
            "UPDATE medical_documents SET content_sha256 = repeat('0', 64)",
            "UPDATE extracted_fields SET extracted_value = 'x'",
            "UPDATE document_events SET event = 'x'",
            "DELETE FROM document_events",
            "DELETE FROM medical_documents",
            "INSERT INTO document_pages (document_id, family_id, version_id, page_number)"
            " SELECT id, family_id, current_version_id, 1 FROM medical_documents",
        ):
            assert await _sqlstate(connection, sql, {}) == "42501", sql
    del docs


async def test_worker_is_confined_to_the_job_family(
    seeded: Any, worker_engine: AsyncEngine
) -> None:
    world, docs = seeded
    async with worker_engine.connect() as connection, connection.begin():
        await _as_job(connection, world.sharma)
        assert await _doc_ids(connection) == {docs["dadi"]["id"], docs["papa"]["id"]}
        for table in VAULT_TABLES:
            assert await _families(connection, table) <= {str(world.sharma)}, table
        # It can update its own family's processing state …
        assert (
            await _sqlstate(
                connection,
                "UPDATE medical_documents SET processing_stage = 'reading' WHERE id = :d",
                {"d": docs["dadi"]["id"]},
            )
            is None
        )
        # … but not touch Patel's, nor write rows into Patel.
        assert (
            await _sqlstate(
                connection,
                "UPDATE medical_documents SET status = 'failed' WHERE id = :d",
                {"d": docs["nani"]["id"]},
            )
            == "no_rows"
        )
        assert (
            await _sqlstate(
                connection,
                "INSERT INTO document_events (document_id, family_id, event) VALUES (:d, :f, 'x')",
                {"d": docs["nani"]["id"], "f": world.patel},
            )
            == "42501"
        )
        # Identity data is out of reach entirely.
        for sql in ("SELECT * FROM users", "SELECT * FROM auth_sessions", "SELECT * FROM families"):
            assert await _sqlstate(connection, sql, {}) == "42501", sql
    # A malformed context fails closed: the statement errors instead of matching rows.
    async with worker_engine.connect() as connection, connection.begin():
        await _as_job(connection, "not-a-uuid")
        assert await _sqlstate(connection, "SELECT id FROM medical_documents", {}) == "22P02"


async def test_worker_role_cannot_act_as_a_user(seeded: Any, worker_engine: AsyncEngine) -> None:
    world, _ = seeded
    async with worker_engine.begin() as connection:
        await _as_user(connection, world.asha.user_id)
        assert await _doc_ids(connection) == set()
