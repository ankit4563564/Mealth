"""Helpers that drive the real API as named users."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx2

from app.integrations.otp import RecordingOtpSender

API = "/api/v1"


@dataclass
class Actor:
    name: str
    email: str
    user_id: uuid.UUID
    access_token: str
    refresh_token: str
    session_id: uuid.UUID
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.access_token}"}


async def request_code(client: httpx2.AsyncClient, identifier: str) -> httpx2.Response:
    return await client.post(f"{API}/auth/otp/request", json={"identifier": identifier})


async def sign_in(
    client: httpx2.AsyncClient,
    sender: RecordingOtpSender,
    email: str,
    name: str | None = None,
    device: str = "Pixel test",
) -> Actor:
    requested = await request_code(client, email)
    assert requested.status_code == 202, requested.text
    verified = await client.post(
        f"{API}/auth/otp/verify",
        json={
            "challenge_id": requested.json()["challenge_id"],
            "code": sender.last_code(),
            "device": {"device_name": device, "platform": "android", "app_version": "test"},
        },
    )
    assert verified.status_code == 200, verified.text
    body = verified.json()
    actor = Actor(
        name=name or email,
        email=email,
        user_id=uuid.UUID(body["user_id"]),
        access_token=body["access_token"],
        refresh_token=body["refresh_token"],
        session_id=uuid.UUID(body["session_id"]),
    )
    if name is not None:
        response = await client.patch(
            f"{API}/users/me", json={"display_name": name}, headers=actor.headers
        )
        assert response.status_code == 200, response.text
    return actor


async def create_family(client: httpx2.AsyncClient, owner: Actor, name: str) -> uuid.UUID:
    response = await client.post(f"{API}/families", json={"name": name}, headers=owner.headers)
    assert response.status_code == 201, response.text
    return uuid.UUID(response.json()["id"])


async def add_member(
    client: httpx2.AsyncClient, actor: Actor, family_id: uuid.UUID, name: str
) -> dict[str, Any]:
    response = await client.post(
        f"{API}/families/{family_id}/members",
        json={"display_name": name, "relationship": "parent"},
        headers=actor.headers,
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def invite_and_join(
    client: httpx2.AsyncClient,
    inviter: Actor,
    invitee: Actor,
    family_id: uuid.UUID,
    role: str,
    member_ids: list[str] | None = None,
) -> dict[str, Any]:
    created = await client.post(
        f"{API}/families/{family_id}/invitations",
        json={"identifier": invitee.email, "role": role, "member_ids": member_ids or []},
        headers=inviter.headers,
    )
    assert created.status_code == 201, created.text
    accepted = await client.post(
        f"{API}/invitations/{created.json()['id']}/accept", headers=invitee.headers
    )
    assert accepted.status_code == 200, accepted.text
    body: dict[str, Any] = accepted.json()
    return body


async def membership_id(
    client: httpx2.AsyncClient, actor: Actor, family_id: uuid.UUID, user_id: uuid.UUID
) -> str:
    response = await client.get(f"{API}/families/{family_id}/memberships", headers=actor.headers)
    assert response.status_code == 200, response.text
    return str(next(m["id"] for m in response.json() if m["user_id"] == str(user_id)))


@dataclass
class World:
    """Two independent families with several users each."""

    sharma: uuid.UUID
    patel: uuid.UUID
    asha: Actor  # Sharma owner
    ravi: Actor  # Sharma admin
    meena: Actor  # Sharma caregiver, assigned to Dadi only
    kiran: Actor  # Sharma member
    neha: Actor  # Patel owner
    om: Actor  # Patel member
    dadi: dict[str, Any]  # Sharma member profile (assigned to Meena)
    papa: dict[str, Any]  # Sharma member profile (not assigned)
    nani: dict[str, Any]  # Patel member profile


async def build_world(client: httpx2.AsyncClient, sender: RecordingOtpSender) -> World:
    asha = await sign_in(client, sender, "asha@sharma.example", "Asha")
    ravi = await sign_in(client, sender, "ravi@sharma.example", "Ravi")
    meena = await sign_in(client, sender, "+919800000001", "Meena")
    meena.email = "+919800000001"
    kiran = await sign_in(client, sender, "kiran@sharma.example", "Kiran")
    neha = await sign_in(client, sender, "neha@patel.example", "Neha")
    om = await sign_in(client, sender, "om@patel.example", "Om")

    sharma = await create_family(client, asha, "Sharma family")
    patel = await create_family(client, neha, "Patel family")
    dadi = await add_member(client, asha, sharma, "Dadi")
    papa = await add_member(client, asha, sharma, "Papa")
    nani = await add_member(client, neha, patel, "Nani")

    await invite_and_join(client, asha, ravi, sharma, "admin")
    await invite_and_join(client, ravi, meena, sharma, "caregiver", [dadi["id"]])
    await invite_and_join(client, asha, kiran, sharma, "member")
    await invite_and_join(client, neha, om, patel, "member")
    return World(sharma, patel, asha, ravi, meena, kiran, neha, om, dadi, papa, nani)
