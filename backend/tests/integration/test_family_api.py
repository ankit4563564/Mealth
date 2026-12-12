"""Families, roles, invitations, ownership and audit through the API (two families)."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import httpx2
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.integrations.otp import RecordingOtpSender
from tests.integration.actors import (
    API,
    Actor,
    World,
    build_world,
    create_family,
    membership_id,
    sign_in,
)

pytestmark = pytest.mark.integration

Api = tuple[httpx2.AsyncClient, RecordingOtpSender]


@pytest.fixture
async def world(api: Api) -> World:
    client, sender = api
    return await build_world(client, sender)


def _fam(family_id: uuid.UUID, suffix: str = "") -> str:
    return f"{API}/families/{family_id}{suffix}"


async def _get(client: httpx2.AsyncClient, actor: Actor, path: str) -> httpx2.Response:
    return await client.get(path, headers=actor.headers)


# --- creating and listing ------------------------------------------------------------


async def test_creator_becomes_owner_with_every_permission(api: Api) -> None:
    client, sender = api
    owner = await sign_in(client, sender, "first@example.com", "First")
    family_id = await create_family(client, owner, "First family")
    detail = (await _get(client, owner, _fam(family_id))).json()
    assert detail["role"] == "owner"
    assert detail["is_active"] is True
    assert detail["member_count"] == 1
    assert "family.transfer_ownership" in detail["permissions"]
    listed = (await _get(client, owner, f"{API}/families")).json()
    assert [f["id"] for f in listed] == [str(family_id)]
    me = (await _get(client, owner, f"{API}/users/me")).json()
    assert me["active_family_id"] == str(family_id)


async def test_each_user_lists_only_their_families(api: Api, world: World) -> None:
    client, _ = api
    expectations = [
        (world.asha, {world.sharma}),
        (world.meena, {world.sharma}),
        (world.neha, {world.patel}),
        (world.om, {world.patel}),
    ]
    for actor, families in expectations:
        listed = (await _get(client, actor, f"{API}/families")).json()
        assert {uuid.UUID(f["id"]) for f in listed} == families


# --- cross-family isolation ----------------------------------------------------------


async def test_no_family_can_reach_another_familys_data_through_the_api(
    api: Api, world: World
) -> None:
    client, _ = api
    sharma_paths = [
        _fam(world.sharma),
        _fam(world.sharma, "/members"),
        _fam(world.sharma, f"/members/{world.dadi['id']}"),
        _fam(world.sharma, "/memberships"),
        _fam(world.sharma, "/invitations"),
        _fam(world.sharma, "/audit-events"),
    ]
    for outsider in (world.neha, world.om):
        for path in sharma_paths:
            response = await _get(client, outsider, path)
            assert response.status_code == 404, (outsider.name, path)
            assert response.json()["error"]["code"] == "family_not_found"
    # A Sharma profile addressed through the Patel family is simply not found.
    crossed = await _get(client, world.neha, _fam(world.patel, f"/members/{world.dadi['id']}"))
    assert crossed.status_code == 404
    assert crossed.json()["error"]["code"] == "member_not_found"

    writes = [
        ("PATCH", _fam(world.sharma), {"name": "Hijacked"}),
        ("POST", _fam(world.sharma, "/members"), {"display_name": "Intruder"}),
        (
            "PATCH",
            _fam(world.patel, f"/members/{world.dadi['id']}"),
            {"version": 1, "display_name": "x"},
        ),
        ("DELETE", _fam(world.patel, f"/members/{world.dadi['id']}"), None),
        (
            "POST",
            _fam(world.sharma, "/invitations"),
            {"identifier": "x@y.example", "role": "member"},
        ),
        ("POST", _fam(world.sharma, "/leave"), None),
    ]
    for method, path, body in writes:
        response = await client.request(method, path, json=body, headers=world.neha.headers)
        assert response.status_code == 404, (method, path, response.text)
    still = (await _get(client, world.asha, _fam(world.sharma))).json()
    assert still["name"] == "Sharma family"


async def test_active_family_must_be_one_of_mine(api: Api, world: World) -> None:
    client, _ = api
    path = f"{API}/users/me/active-family"
    denied = await client.put(path, json={"family_id": str(world.sharma)}, headers=world.om.headers)
    assert denied.status_code == 404
    allowed = await client.put(path, json={"family_id": str(world.patel)}, headers=world.om.headers)
    assert allowed.json()["active_family_id"] == str(world.patel)
    cleared = await client.put(path, json={"family_id": None}, headers=world.om.headers)
    assert cleared.json()["active_family_id"] is None


# --- role permissions ----------------------------------------------------------------


async def _attempts(client: httpx2.AsyncClient, world: World, actor: Actor) -> dict[str, int]:
    kiran_membership = await membership_id(client, world.asha, world.sharma, world.kiran.user_id)

    async def call(method: str, path: str, body: Any = None) -> int:
        response = await client.request(method, path, json=body, headers=actor.headers)
        return response.status_code

    return {
        "read_family": await call("GET", _fam(world.sharma)),
        "list_members": await call("GET", _fam(world.sharma, "/members")),
        "list_access": await call("GET", _fam(world.sharma, "/memberships")),
        "rename": await call("PATCH", _fam(world.sharma), {"name": "Sharma family"}),
        "add_member": await call("POST", _fam(world.sharma, "/members"), {"display_name": "New"}),
        "list_invites": await call("GET", _fam(world.sharma, "/invitations")),
        "audit": await call("GET", _fam(world.sharma, "/audit-events")),
        "change_role": await call(
            "PATCH",
            _fam(world.sharma, f"/memberships/{kiran_membership}"),
            {"role": "member"},
        ),
    }


@pytest.mark.parametrize(
    ("who", "expected"),
    [
        ("asha", dict.fromkeys(["rename", "list_invites", "audit", "change_role"], 200)),
        ("ravi", dict.fromkeys(["rename", "list_invites", "audit", "change_role"], 200)),
        (
            "meena",
            dict.fromkeys(["rename", "add_member", "list_invites", "audit", "change_role"], 403),
        ),
        (
            "kiran",
            dict.fromkeys(["rename", "add_member", "list_invites", "audit", "change_role"], 403),
        ),
    ],
)
async def test_role_permissions_are_enforced(
    api: Api, world: World, who: str, expected: dict[str, int]
) -> None:
    client, _ = api
    actor: Actor = getattr(world, who)
    results = await _attempts(client, world, actor)
    for action in ("read_family", "list_members", "list_access"):
        assert results[action] == 200, (who, action)
    if who in {"asha", "ravi"}:
        assert results["add_member"] == 201
    for action, status_code in expected.items():
        if who == "kiran" and action == "change_role":
            status_code = 403  # cannot manage, and cannot manage self
        assert results[action] == status_code, (who, action, results)


async def test_caregiver_sees_only_assigned_profiles(api: Api, world: World) -> None:
    client, _ = api
    listed = (await _get(client, world.meena, _fam(world.sharma, "/members"))).json()
    assert [m["id"] for m in listed] == [world.dadi["id"]]
    hidden = await _get(client, world.meena, _fam(world.sharma, f"/members/{world.papa['id']}"))
    assert hidden.status_code == 404
    visible = await _get(client, world.meena, _fam(world.sharma, f"/members/{world.dadi['id']}"))
    assert visible.status_code == 200
    everyone = (await _get(client, world.kiran, _fam(world.sharma, "/members"))).json()
    assert {m["id"] for m in everyone} == {world.dadi["id"], world.papa["id"]}


async def test_reassigning_a_caregiver_changes_what_they_see(api: Api, world: World) -> None:
    client, _ = api
    meena = await membership_id(client, world.asha, world.sharma, world.meena.user_id)
    updated = await client.patch(
        _fam(world.sharma, f"/memberships/{meena}"),
        json={"assigned_member_ids": [world.papa["id"]]},
        headers=world.ravi.headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["assigned_member_ids"] == [world.papa["id"]]
    listed = (await _get(client, world.meena, _fam(world.sharma, "/members"))).json()
    assert [m["id"] for m in listed] == [world.papa["id"]]
    foreign = await client.patch(
        _fam(world.sharma, f"/memberships/{meena}"),
        json={"assigned_member_ids": [world.nani["id"]]},
        headers=world.asha.headers,
    )
    assert foreign.status_code == 422


async def test_role_change_rules(api: Api, world: World) -> None:
    client, _ = api
    ravi = await membership_id(client, world.asha, world.sharma, world.ravi.user_id)
    asha = await membership_id(client, world.asha, world.sharma, world.asha.user_id)
    kiran = await membership_id(client, world.asha, world.sharma, world.kiran.user_id)

    async def patch(actor: Actor, target: str, body: dict[str, Any]) -> httpx2.Response:
        return await client.patch(
            _fam(world.sharma, f"/memberships/{target}"), json=body, headers=actor.headers
        )

    assert (await patch(world.asha, asha, {"role": "admin"})).status_code == 403  # self
    assert (await patch(world.ravi, ravi, {"role": "member"})).status_code == 403  # self
    assert (await patch(world.ravi, asha, {"role": "member"})).status_code == 403  # owner
    assert (await patch(world.ravi, kiran, {"role": "admin"})).status_code == 403  # admin→admin
    assert (await patch(world.asha, kiran, {"role": "owner"})).status_code == 422  # never owner
    promoted = await patch(world.asha, kiran, {"role": "admin"})
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "admin"
    assert (await patch(world.ravi, kiran, {"role": "member"})).status_code == 403
    demoted = await patch(world.asha, kiran, {"role": "caregiver"})
    assert demoted.json()["role"] == "caregiver"
    assert demoted.json()["assigned_member_ids"] == []


# --- ownership -----------------------------------------------------------------------


async def test_ownership_transfer(api: Api, world: World) -> None:
    client, _ = api
    path = _fam(world.sharma, "/transfer-ownership")
    by_admin = await client.post(
        path, json={"new_owner_user_id": str(world.kiran.user_id)}, headers=world.ravi.headers
    )
    assert by_admin.status_code == 403
    to_outsider = await client.post(
        path, json={"new_owner_user_id": str(world.neha.user_id)}, headers=world.asha.headers
    )
    assert to_outsider.status_code == 404
    to_self = await client.post(
        path, json={"new_owner_user_id": str(world.asha.user_id)}, headers=world.asha.headers
    )
    assert to_self.status_code == 409

    leave = await client.post(_fam(world.sharma, "/leave"), headers=world.asha.headers)
    assert leave.status_code == 409
    assert leave.json()["error"]["code"] == "owner_must_transfer"

    moved = await client.post(
        path, json={"new_owner_user_id": str(world.ravi.user_id)}, headers=world.asha.headers
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["role"] == "admin"
    roles = {
        m["user_id"]: m["role"]
        for m in (await _get(client, world.ravi, _fam(world.sharma, "/memberships"))).json()
    }
    assert roles[str(world.ravi.user_id)] == "owner"
    assert roles[str(world.asha.user_id)] == "admin"
    assert list(roles.values()).count("owner") == 1
    left = await client.post(_fam(world.sharma, "/leave"), headers=world.asha.headers)
    assert left.status_code == 204
    assert (await _get(client, world.asha, _fam(world.sharma))).status_code == 404


async def test_concurrent_ownership_transfers_leave_exactly_one_owner(
    api: Api, world: World, engine: AsyncEngine
) -> None:
    client, _ = api
    path = _fam(world.sharma, "/transfer-ownership")
    results = await asyncio.gather(
        *(
            client.post(
                path, json={"new_owner_user_id": str(u.user_id)}, headers=world.asha.headers
            )
            for u in (world.ravi, world.kiran)
        )
    )
    assert sorted(r.status_code for r in results) in ([200, 403], [200, 200])
    async with engine.connect() as connection:
        owners = (
            await connection.execute(
                text(
                    "SELECT count(*) FROM family_memberships WHERE family_id = :f"
                    " AND role = 'owner' AND status = 'active'"
                ),
                {"f": world.sharma},
            )
        ).scalar()
    assert owners == 1


# --- invitations ---------------------------------------------------------------------


async def test_invitation_lifecycle(api: Api, world: World, engine: AsyncEngine) -> None:
    client, sender = api
    newbie = await sign_in(client, sender, "newbie@example.com", "Newbie")
    invite_path = _fam(world.patel, "/invitations")

    as_member = await client.post(
        invite_path, json={"identifier": newbie.email, "role": "member"}, headers=world.om.headers
    )
    assert as_member.status_code == 403
    as_owner_role = await client.post(
        invite_path, json={"identifier": newbie.email, "role": "owner"}, headers=world.neha.headers
    )
    assert as_owner_role.status_code == 422
    existing = await client.post(
        invite_path,
        json={"identifier": world.om.email, "role": "member"},
        headers=world.neha.headers,
    )
    assert existing.status_code == 409
    assert existing.json()["error"]["code"] == "already_member"

    created = await client.post(
        invite_path,
        json={"identifier": "NEWBIE@example.com", "role": "member"},
        headers=world.neha.headers,
    )
    assert created.status_code == 201, created.text
    invitation = created.json()
    assert "newbie@example.com" not in created.text
    duplicate = await client.post(
        invite_path, json={"identifier": newbie.email, "role": "member"}, headers=world.neha.headers
    )
    assert duplicate.status_code == 409

    # Only the addressee sees it or can act on it.
    mine = (await _get(client, newbie, f"{API}/invitations")).json()
    assert [i["id"] for i in mine] == [invitation["id"]]
    assert (await _get(client, world.kiran, f"{API}/invitations")).json() == []
    stolen = await client.post(
        f"{API}/invitations/{invitation['id']}/accept", headers=world.kiran.headers
    )
    assert stolen.status_code == 404

    accepted = await client.post(
        f"{API}/invitations/{invitation['id']}/accept", headers=newbie.headers
    )
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "accepted"
    again = await client.post(
        f"{API}/invitations/{invitation['id']}/accept", headers=newbie.headers
    )
    assert again.status_code == 409
    detail = (await _get(client, newbie, _fam(world.patel))).json()
    assert detail["role"] == "member"


async def test_declined_revoked_and_expired_invitations_cannot_be_accepted(
    api: Api, world: World, engine: AsyncEngine
) -> None:
    client, sender = api
    guest = await sign_in(client, sender, "guest@example.com")
    path = _fam(world.sharma, "/invitations")

    async def invite() -> str:
        response = await client.post(
            path, json={"identifier": guest.email, "role": "member"}, headers=world.asha.headers
        )
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    declined = await invite()
    assert (
        await client.post(f"{API}/invitations/{declined}/decline", headers=guest.headers)
    ).status_code == 200
    assert (
        await client.post(f"{API}/invitations/{declined}/accept", headers=guest.headers)
    ).status_code == 409

    revoked = await invite()
    assert (await client.delete(f"{path}/{revoked}", headers=world.ravi.headers)).status_code == 204
    assert (
        await client.post(f"{API}/invitations/{revoked}/accept", headers=guest.headers)
    ).status_code == 409

    expired = await invite()
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "UPDATE family_invitations SET expires_at = now() - interval '1 minute'"
                " WHERE id = :id"
            ),
            {"id": expired},
        )
    gone = await client.post(f"{API}/invitations/{expired}/accept", headers=guest.headers)
    assert gone.status_code == 410
    assert (await _get(client, guest, _fam(world.sharma))).status_code == 404


async def test_admin_can_only_invite_caregivers_and_members(api: Api, world: World) -> None:
    client, _ = api
    response = await client.post(
        _fam(world.sharma, "/invitations"),
        json={"identifier": "boss@example.com", "role": "admin"},
        headers=world.ravi.headers,
    )
    assert response.status_code == 403


async def test_invitation_before_sign_up_is_found_after_first_sign_in(
    api: Api, world: World
) -> None:
    client, sender = api
    created = await client.post(
        _fam(world.patel, "/invitations"),
        json={
            "identifier": "+91 98000 00077",
            "role": "caregiver",
            "member_ids": [world.nani["id"]],
        },
        headers=world.neha.headers,
    )
    assert created.status_code == 201, created.text
    newcomer = await sign_in(client, sender, "+919800000077", "Nurse")
    mine = (await _get(client, newcomer, f"{API}/invitations")).json()
    assert len(mine) == 1
    accepted = await client.post(
        f"{API}/invitations/{mine[0]['id']}/accept", headers=newcomer.headers
    )
    assert accepted.status_code == 200
    listed = (await _get(client, newcomer, _fam(world.patel, "/members"))).json()
    assert [m["id"] for m in listed] == [world.nani["id"]]


# --- revocation ----------------------------------------------------------------------


async def test_revoked_member_loses_access_immediately(api: Api, world: World) -> None:
    client, _ = api
    kiran = await membership_id(client, world.asha, world.sharma, world.kiran.user_id)
    await client.put(
        f"{API}/users/me/active-family",
        json={"family_id": str(world.sharma)},
        headers=world.kiran.headers,
    )
    revoked = await client.delete(
        _fam(world.sharma, f"/memberships/{kiran}"), headers=world.ravi.headers
    )
    assert revoked.status_code == 204
    assert (await _get(client, world.kiran, _fam(world.sharma))).status_code == 404
    assert (await _get(client, world.kiran, _fam(world.sharma, "/members"))).status_code == 404
    me = (await _get(client, world.kiran, f"{API}/users/me")).json()
    assert me["active_family_id"] is None
    owner = await membership_id(client, world.asha, world.sharma, world.asha.user_id)
    cannot = await client.delete(
        _fam(world.sharma, f"/memberships/{owner}"), headers=world.ravi.headers
    )
    assert cannot.status_code == 403


# --- member profiles -----------------------------------------------------------------


async def test_concurrent_profile_edits_conflict_instead_of_overwriting(
    api: Api, world: World
) -> None:
    client, _ = api
    path = _fam(world.sharma, f"/members/{world.dadi['id']}")
    results = await asyncio.gather(
        client.patch(
            path, json={"version": 1, "relationship": "grandmother"}, headers=world.asha.headers
        ),
        client.patch(path, json={"version": 1, "relationship": "nani"}, headers=world.ravi.headers),
    )
    assert sorted(r.status_code for r in results) == [200, 409]
    conflict = next(r for r in results if r.status_code == 409).json()
    assert conflict["error"]["code"] == "version_conflict"
    current = (await _get(client, world.asha, path)).json()
    assert current["version"] == 2


async def test_profile_can_link_only_to_a_family_user(api: Api, world: World) -> None:
    client, _ = api
    path = _fam(world.sharma, "/members")
    outsider = await client.post(
        path,
        json={"display_name": "Neha?", "linked_user_id": str(world.neha.user_id)},
        headers=world.asha.headers,
    )
    assert outsider.status_code == 422
    first = await client.post(
        path,
        json={"display_name": "Me", "linked_user_id": str(world.kiran.user_id)},
        headers=world.asha.headers,
    )
    assert first.status_code == 201
    second = await client.post(
        path,
        json={"display_name": "Me again", "linked_user_id": str(world.kiran.user_id)},
        headers=world.asha.headers,
    )
    assert second.status_code == 409


async def test_deleted_profile_disappears(api: Api, world: World) -> None:
    client, _ = api
    path = _fam(world.sharma, f"/members/{world.papa['id']}")
    assert (await client.delete(path, headers=world.kiran.headers)).status_code == 403
    assert (await client.delete(path, headers=world.ravi.headers)).status_code == 204
    assert (await _get(client, world.asha, path)).status_code == 404


# --- audit ---------------------------------------------------------------------------


async def test_family_audit_history_records_security_events(api: Api, world: World) -> None:
    client, _ = api
    await _get(client, world.kiran, _fam(world.sharma, f"/members/{world.dadi['id']}"))
    await _get(client, world.kiran, _fam(world.sharma, "/audit-events"))  # denied, audited
    events = (await _get(client, world.asha, _fam(world.sharma, "/audit-events?limit=200"))).json()
    actions = {e["action"] for e in events}
    assert {
        "family.created",
        "member.created",
        "invitation.created",
        "invitation.accepted",
        "member.viewed",
        "access.denied",
    } <= actions
    positions = [e["chain_position"] for e in events]
    assert positions == sorted(positions, reverse=True)
    patel_events = (await _get(client, world.neha, _fam(world.patel, "/audit-events"))).json()
    assert all(e["action"] != "member.viewed" for e in patel_events)
    text_dump = str(events)
    for secret_like in ("@sharma.example", "+9198", "Dadi"):
        assert secret_like not in text_dump
