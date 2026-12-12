"""Row-level security, tested directly against PostgreSQL as the application role.

These tests bypass the API entirely: they prove that even raw SQL from the application's
database role cannot read or change another family's rows, and that nothing is visible
without an access context.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from app.core.database import (
    UnsafeDatabaseRoleError,
    check_database,
    create_session_factory,
    rls_user,
    set_rls_user,
)
from app.integrations.otp import RecordingOtpSender
from tests.conftest import TEST_APP_DATABASE_URL
from tests.integration.actors import World, build_world

pytestmark = pytest.mark.integration

Api = tuple[httpx2.AsyncClient, RecordingOtpSender]

FAMILY_TABLES = (
    "families",
    "family_memberships",
    "family_members",
    "caregiver_assignments",
    "family_invitations",
)


@pytest.fixture
async def world(api: Api) -> World:
    client, sender = api
    return await build_world(client, sender)


async def _as(connection: AsyncConnection, user_id: uuid.UUID | None) -> None:
    await connection.execute(
        text("SELECT set_config('mealth.user_id', :u, true)"),
        {"u": str(user_id) if user_id else ""},
    )


async def _family_ids(connection: AsyncConnection, table: str) -> set[uuid.UUID]:
    column = "id" if table == "families" else "family_id"
    rows = await connection.execute(text(f"SELECT {column} FROM {table}"))  # noqa: S608
    return set(rows.scalars())


async def _sqlstate(connection: AsyncConnection, sql: str, params: dict[str, Any]) -> str | None:
    """Run ``sql`` in a savepoint; return the SQLSTATE it failed with, or None."""
    savepoint = await connection.begin_nested()
    try:
        await connection.execute(text(sql), params)
    except DBAPIError as exc:
        await savepoint.rollback()
        return getattr(exc.orig, "sqlstate", "unknown")
    await savepoint.rollback()
    return None


# --- the role itself -----------------------------------------------------------------


async def test_application_role_cannot_bypass_row_level_security(
    app_engine: AsyncEngine, engine: AsyncEngine
) -> None:
    async with app_engine.connect() as connection:
        row = (
            await connection.execute(
                text(
                    "SELECT current_user, rolsuper, rolbypassrls FROM pg_roles"
                    " WHERE rolname = current_user"
                )
            )
        ).one()
        owned = (
            await connection.execute(
                text("SELECT count(*) FROM pg_tables WHERE tableowner = current_user")
            )
        ).scalar()
        forced = (
            await connection.execute(
                text("SELECT relname FROM pg_class WHERE relname = ANY(:t) AND relrowsecurity"),
                {"t": [*FAMILY_TABLES, "audit_events"]},
            )
        ).scalars()
    assert row.current_user == "mealth_app"
    assert row.rolsuper is False
    assert row.rolbypassrls is False
    assert owned == 0
    assert set(forced) == {*FAMILY_TABLES, "audit_events"}
    await check_database(app_engine)  # readiness accepts the restricted role
    with pytest.raises(UnsafeDatabaseRoleError):
        await check_database(engine)  # and refuses the owner


# --- missing context -----------------------------------------------------------------


async def test_without_context_nothing_is_visible_or_writable(
    world: World, app_engine: AsyncEngine
) -> None:
    async with app_engine.connect() as connection, connection.begin():
        for table in (*FAMILY_TABLES, "audit_events"):
            count = (await connection.execute(text(f"SELECT count(*) FROM {table}"))).scalar()  # noqa: S608
            assert count == 0, table
        state = await _sqlstate(
            connection,
            "INSERT INTO families (name, created_by_user_id) VALUES ('x', :u)",
            {"u": world.asha.user_id},
        )
        assert state == "42501"
        updated = await connection.execute(text("UPDATE families SET name = 'x'"))
        assert updated.rowcount == 0


async def test_an_unknown_user_context_sees_nothing(world: World, app_engine: AsyncEngine) -> None:
    async with app_engine.connect() as connection, connection.begin():
        await _as(connection, uuid.uuid4())
        for table in FAMILY_TABLES:
            assert await _family_ids(connection, table) == set(), table


# --- cross-family isolation ----------------------------------------------------------


async def test_each_family_sees_only_its_own_rows(world: World, app_engine: AsyncEngine) -> None:
    expectations = [
        (world.asha, world.sharma),
        (world.ravi, world.sharma),
        (world.kiran, world.sharma),
        (world.neha, world.patel),
        (world.om, world.patel),
    ]
    async with app_engine.connect() as connection:
        for actor, family in expectations:
            async with connection.begin():
                await _as(connection, actor.user_id)
                for table in ("families", "family_memberships", "family_members"):
                    assert await _family_ids(connection, table) == {family}, (actor.name, table)
                audit_families = await _family_ids(connection, "audit_events")
                assert audit_families <= {family, None}, actor.name


async def test_other_familys_rows_cannot_be_changed_with_raw_sql(
    world: World, app_engine: AsyncEngine
) -> None:
    async with app_engine.connect() as connection, connection.begin():
        await _as(connection, world.neha.user_id)
        renamed = await connection.execute(
            text("UPDATE families SET name = 'pwned' WHERE id = :f"), {"f": world.sharma}
        )
        assert renamed.rowcount == 0
        edited = await connection.execute(
            text("UPDATE family_members SET display_name = 'pwned' WHERE family_id = :f"),
            {"f": world.sharma},
        )
        assert edited.rowcount == 0
        # Joining another family directly, as owner or as anything else, is refused.
        for role in ("owner", "admin", "member"):
            state = await _sqlstate(
                connection,
                "INSERT INTO family_memberships (family_id, user_id, role, status)"
                " VALUES (:f, :u, :r, 'active')",
                {"f": world.sharma, "u": world.neha.user_id, "r": role},
            )
            assert state == "42501", role
        state = await _sqlstate(
            connection,
            "INSERT INTO family_members (family_id, display_name) VALUES (:f, 'x')",
            {"f": world.sharma},
        )
        assert state == "42501"
        state = await _sqlstate(
            connection,
            "INSERT INTO family_invitations (family_id, family_name, inviter_name,"
            " invited_by_user_id, role, identifier_kind, lookup_hash, identifier_masked,"
            " expires_at) VALUES (:f, 'x', 'x', :u, 'admin', 'email', 'h', 'm',"
            " now() + interval '1 day')",
            {"f": world.sharma, "u": world.neha.user_id},
        )
        assert state == "42501"
    async with app_engine.connect() as connection, connection.begin():
        await _as(connection, world.asha.user_id)
        name = (
            await connection.execute(
                text("SELECT name FROM families WHERE id = :f"), {"f": world.sharma}
            )
        ).scalar()
    assert name == "Sharma family"


async def test_family_id_in_new_rows_cannot_point_at_another_family(
    world: World, app_engine: AsyncEngine
) -> None:
    async with app_engine.connect() as connection, connection.begin():
        await _as(connection, world.neha.user_id)  # Patel owner
        state = await _sqlstate(
            connection,
            "INSERT INTO caregiver_assignments (family_id, membership_id, member_id)"
            " SELECT :f, m.id, :member FROM family_memberships m WHERE m.user_id = :u",
            {"f": world.sharma, "member": world.dadi["id"], "u": world.om.user_id},
        )
        assert state == "42501"


# --- roles inside one family ---------------------------------------------------------


async def test_caregiver_rows_are_limited_to_assignments(
    world: World, app_engine: AsyncEngine
) -> None:
    async with app_engine.connect() as connection, connection.begin():
        await _as(connection, world.meena.user_id)
        visible = (await connection.execute(text("SELECT id FROM family_members"))).scalars()
        assert {str(v) for v in visible} == {world.dadi["id"]}


async def test_members_cannot_escalate_or_manage(world: World, app_engine: AsyncEngine) -> None:
    async with app_engine.connect() as connection, connection.begin():
        await _as(connection, world.kiran.user_id)  # standard member
        for role in ("owner", "admin"):
            state = await _sqlstate(
                connection,
                "UPDATE family_memberships SET role = :r WHERE user_id = :u",
                {"r": role, "u": world.kiran.user_id},
            )
            assert state == "42501", role
        edited = await connection.execute(
            text("UPDATE family_members SET display_name = 'x' WHERE family_id = :f"),
            {"f": world.sharma},
        )
        assert edited.rowcount == 0
        revoked = await connection.execute(
            text("UPDATE family_memberships SET status = 'revoked' WHERE user_id <> :u"),
            {"u": world.kiran.user_id},
        )
        assert revoked.rowcount == 0
        state = await _sqlstate(
            connection,
            "SELECT mealth_transfer_family_ownership(:f, :u)",
            {"f": world.sharma, "u": world.kiran.user_id},
        )
        assert state == "42501"


async def test_admin_cannot_make_anyone_owner_or_touch_the_owner(
    world: World, app_engine: AsyncEngine
) -> None:
    async with app_engine.connect() as connection, connection.begin():
        await _as(connection, world.ravi.user_id)  # admin
        state = await _sqlstate(
            connection,
            "UPDATE family_memberships SET role = 'owner' WHERE user_id = :u",
            {"u": world.kiran.user_id},
        )
        assert state == "42501"
        demoted = await connection.execute(
            text("UPDATE family_memberships SET role = 'member' WHERE user_id = :u"),
            {"u": world.asha.user_id},
        )
        assert demoted.rowcount == 0


async def test_one_active_membership_and_one_owner_per_family(
    world: World, engine: AsyncEngine
) -> None:
    async with engine.connect() as connection, connection.begin():
        duplicate = await _sqlstate(
            connection,
            "INSERT INTO family_memberships (family_id, user_id, role) VALUES (:f, :u, 'member')",
            {"f": world.sharma, "u": world.kiran.user_id},
        )
        assert duplicate == "23505"
        second_owner = await _sqlstate(
            connection,
            "UPDATE family_memberships SET role = 'owner' WHERE user_id = :u AND family_id = :f",
            {"f": world.sharma, "u": world.ravi.user_id},
        )
        assert second_owner == "23505"


async def test_protected_columns_cannot_be_rewritten(world: World, app_engine: AsyncEngine) -> None:
    async with app_engine.connect() as connection, connection.begin():
        await _as(connection, world.asha.user_id)
        for sql in (
            "UPDATE families SET created_by_user_id = :u",
            "UPDATE family_memberships SET family_id = gen_random_uuid() WHERE user_id = :u",
            "UPDATE family_invitations SET role = 'admin' WHERE invited_by_user_id = :u",
            "DELETE FROM families WHERE created_by_user_id = :u",
            "DELETE FROM family_memberships WHERE user_id = :u",
        ):
            assert await _sqlstate(connection, sql, {"u": world.asha.user_id}) == "42501", sql


# --- pooled connections --------------------------------------------------------------


@pytest.fixture
async def single_connection_engine(app_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(app_database_url, pool_size=1, max_overflow=0)
    yield engine
    await engine.dispose()


async def test_context_never_survives_on_a_pooled_connection(
    world: World, single_connection_engine: AsyncEngine
) -> None:
    async with single_connection_engine.connect() as connection, connection.begin():
        await _as(connection, world.asha.user_id)
        backend = (await connection.execute(text("SELECT pg_backend_pid()"))).scalar()
        assert await _family_ids(connection, "families") == {world.sharma}
    # Same physical connection, next checkout: the identity is gone.
    async with single_connection_engine.connect() as connection, connection.begin():
        assert (await connection.execute(text("SELECT pg_backend_pid()"))).scalar() == backend
        setting = (
            await connection.execute(text("SELECT current_setting('mealth.user_id', true)"))
        ).scalar()
        assert setting in ("", None)
        assert await _family_ids(connection, "families") == set()


async def test_context_is_dropped_on_rollback_too(
    world: World, single_connection_engine: AsyncEngine
) -> None:
    async with single_connection_engine.connect() as connection:
        transaction = await connection.begin()
        await _as(connection, world.neha.user_id)
        await transaction.rollback()
        async with connection.begin():
            assert await _family_ids(connection, "families") == set()


async def test_session_context_is_reapplied_after_commit(
    world: World, single_connection_engine: AsyncEngine
) -> None:
    factory = create_session_factory(single_connection_engine)
    async with factory() as session:
        await set_rls_user(session, world.om.user_id)
        assert rls_user(session) == world.om.user_id
        first = set((await session.execute(text("SELECT id FROM families"))).scalars())
        await session.commit()
        second = set((await session.execute(text("SELECT id FROM families"))).scalars())
        assert first == second == {world.patel}
    async with factory() as other:  # a new session on the same connection
        assert set((await other.execute(text("SELECT id FROM families"))).scalars()) == set()


async def test_concurrent_sessions_do_not_share_identity(
    world: World, app_engine: AsyncEngine
) -> None:
    import asyncio

    async def families_for(user_id: uuid.UUID) -> set[uuid.UUID]:
        async with app_engine.connect() as connection, connection.begin():
            await _as(connection, user_id)
            await connection.execute(text("SELECT pg_sleep(0.05)"))
            return await _family_ids(connection, "families")

    results = await asyncio.gather(*(families_for(a.user_id) for a in (world.asha, world.neha) * 5))
    assert results == [{world.sharma}, {world.patel}] * 5


# --- audit log -----------------------------------------------------------------------


async def test_audit_log_is_append_only_for_the_application(
    world: World, app_engine: AsyncEngine
) -> None:
    async with app_engine.connect() as connection, connection.begin():
        await _as(connection, world.asha.user_id)
        for sql in (
            "UPDATE audit_events SET action = 'x'",
            "DELETE FROM audit_events",
            "TRUNCATE audit_events",
            "SELECT mealth_verify_audit_chain()",
        ):
            assert await _sqlstate(connection, sql, {}) == "42501", sql


async def test_audit_chain_is_assigned_by_the_database(
    world: World, app_engine: AsyncEngine, engine: AsyncEngine
) -> None:
    async with app_engine.connect() as connection, connection.begin():
        await connection.execute(
            text(
                "INSERT INTO audit_events (action, outcome, chain_position, prev_hash, hash)"
                " VALUES ('test.forged', 'success', 1, 'forged', 'forged')"
            )
        )
    async with engine.connect() as connection:
        forged = (
            await connection.execute(
                text(
                    "SELECT chain_position, prev_hash, hash FROM audit_events"
                    " WHERE action = 'test.forged'"
                )
            )
        ).one()
        broken = (await connection.execute(text("SELECT mealth_verify_audit_chain()"))).scalar()
    assert forged.chain_position > 1
    assert forged.hash != "forged"
    assert broken is None


async def test_audit_tampering_is_detected(world: World, engine: AsyncEngine) -> None:
    async def first_broken(connection: AsyncConnection) -> int | None:
        async with connection.begin():
            value = (await connection.execute(text("SELECT mealth_verify_audit_chain()"))).scalar()
        return int(value) if value is not None else None

    async with engine.connect() as connection:
        assert await first_broken(connection) is None
        # Even the owner cannot edit rows while the trigger is in place...
        async with connection.begin():
            state = await _sqlstate(
                connection, "UPDATE audit_events SET action = 'x' WHERE chain_position = 3", {}
            )
            assert state == "42501"
        # ...and if someone disables triggers (superuser), the chain exposes the edit.
        async with connection.begin():
            await connection.execute(text("SET LOCAL session_replication_role = replica"))
            await connection.execute(
                text("UPDATE audit_events SET outcome = 'denied' WHERE chain_position = 3")
            )
        assert await first_broken(connection) == 3
        async with connection.begin():
            await connection.execute(text("SET LOCAL session_replication_role = replica"))
            await connection.execute(text("DELETE FROM audit_events WHERE chain_position = 5"))
            await connection.execute(
                text("UPDATE audit_events SET outcome = 'success' WHERE chain_position = 3")
            )
        assert await first_broken(connection) == 5


async def test_audit_rows_hold_no_contact_details_or_codes(
    api: Api, world: World, engine: AsyncEngine
) -> None:
    _, sender = api
    codes = {m.code for m in sender.messages}
    async with engine.connect() as connection:
        dump = (
            await connection.execute(
                text("SELECT string_agg(row_to_json(a)::text, '|') FROM audit_events a")
            )
        ).scalar_one()
    for needle in ("@sharma.example", "@patel.example", "+9198", "Sharma family", "Dadi"):
        assert needle not in dump
    assert not any(f'"{code}"' in dump for code in codes)


def test_app_database_url_is_configured() -> None:
    assert TEST_APP_DATABASE_URL is None or "mealth_app" in TEST_APP_DATABASE_URL
