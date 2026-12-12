"""Sign-in, tokens, sessions and recovery against the real database (restricted role)."""

from __future__ import annotations

import asyncio

import httpx2
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.integrations.otp import RecordingOtpSender
from tests.integration.actors import API, request_code, sign_in

pytestmark = pytest.mark.integration

Api = tuple[httpx2.AsyncClient, RecordingOtpSender]
DEVICE = {"device_name": "Pixel 9", "platform": "android", "app_version": "1.0"}


async def _verify(client: httpx2.AsyncClient, challenge_id: str, code: str) -> httpx2.Response:
    return await client.post(
        f"{API}/auth/otp/verify",
        json={"challenge_id": challenge_id, "code": code, "device": DEVICE},
    )


def _wrong(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


async def _age_challenges(engine: AsyncEngine, seconds: int) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            text("UPDATE otp_challenges SET created_at = created_at - make_interval(secs => :s)"),
            {"s": seconds},
        )


# --- one-time codes ------------------------------------------------------------------


async def test_code_is_delivered_but_never_returned_or_stored_in_plaintext(
    api: Api, engine: AsyncEngine
) -> None:
    client, sender = api
    response = await request_code(client, "Asha@Example.com")
    assert response.status_code == 202
    body = response.json()
    code = sender.last_code()
    assert sender.messages[-1].destination == "asha@example.com"
    assert code not in response.text
    assert body["destination_masked"] != "asha@example.com"
    assert set(body) == {
        "challenge_id",
        "channel",
        "destination_masked",
        "expires_in_seconds",
        "resend_available_in_seconds",
    }
    async with engine.connect() as connection:
        dump = (
            await connection.execute(
                text(
                    "SELECT string_agg(t::text, '|') FROM ("
                    " SELECT row_to_json(c)::text AS t FROM otp_challenges c) s"
                )
            )
        ).scalar_one()
    assert code not in dump
    assert "asha@example.com" not in dump.lower()


async def test_response_does_not_reveal_whether_account_exists(
    api: Api, engine: AsyncEngine
) -> None:
    client, sender = api
    await sign_in(client, sender, "existing@example.com")
    await _age_challenges(engine, 120)
    existing = (await request_code(client, "existing@example.com")).json()
    new = (await request_code(client, "brand-new@example.com")).json()
    for body in (existing, new):
        body.pop("challenge_id")
        body.pop("destination_masked")
    assert existing == new


async def test_verification_creates_account_once_and_then_signs_in(api: Api) -> None:
    client, sender = api
    first = await request_code(client, "+91 98765 43210")
    assert first.json()["channel"] == "phone"
    created = await _verify(client, first.json()["challenge_id"], sender.last_code())
    assert created.status_code == 200
    assert created.json()["is_new_user"] is True
    assert created.json()["needs_profile"] is True

    await asyncio.sleep(0)
    second = await request_code(client, "+919876543210")
    assert second.status_code == 429  # resend cooldown applies to the same number
    assert int(second.headers["Retry-After"]) > 0


async def test_existing_user_signs_in_to_same_account(api: Api, engine: AsyncEngine) -> None:
    client, sender = api
    actor = await sign_in(client, sender, "same@example.com", "Same")
    await _age_challenges(engine, 120)
    again = await sign_in(client, sender, "same@example.com")
    assert again.user_id == actor.user_id
    assert again.session_id != actor.session_id


async def test_wrong_codes_are_counted_and_the_challenge_burns_out(api: Api) -> None:
    client, sender = api
    challenge = (await request_code(client, "guess@example.com")).json()["challenge_id"]
    code = sender.last_code()
    for remaining in (4, 3, 2, 1):
        response = await _verify(client, challenge, _wrong(code))
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "otp_invalid"
        assert response.json()["error"]["details"][0]["message"].startswith(str(remaining))
    final = await _verify(client, challenge, _wrong(code))
    assert final.json()["error"]["code"] == "otp_attempts_exceeded"
    # Even the right code no longer works once the challenge is burnt.
    burnt = await _verify(client, challenge, code)
    assert burnt.status_code == 400
    assert burnt.json()["error"]["code"] == "otp_invalid"


async def test_failed_verifications_lock_the_identifier_for_an_hour(
    api: Api, engine: AsyncEngine
) -> None:
    client, sender = api
    for _ in range(2):
        challenge = (await request_code(client, "lock@example.com")).json()["challenge_id"]
        code = sender.last_code()
        for _ in range(5):
            await _verify(client, challenge, _wrong(code))
        await _age_challenges(engine, 120)
    challenge = (await request_code(client, "lock@example.com")).json()["challenge_id"]
    locked = await _verify(client, challenge, sender.last_code())
    assert locked.status_code == 429
    assert "Retry-After" in locked.headers


async def test_expired_code_is_rejected(api: Api, engine: AsyncEngine) -> None:
    client, sender = api
    challenge = (await request_code(client, "late@example.com")).json()["challenge_id"]
    async with engine.begin() as connection:
        await connection.execute(
            text("UPDATE otp_challenges SET expires_at = now() - interval '1 second'")
        )
    response = await _verify(client, challenge, sender.last_code())
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "otp_expired"


async def test_a_new_code_invalidates_the_previous_one(api: Api, engine: AsyncEngine) -> None:
    client, sender = api
    old_challenge = (await request_code(client, "twice@example.com")).json()["challenge_id"]
    old_code = sender.last_code()
    await _age_challenges(engine, 60)
    new_challenge = (await request_code(client, "twice@example.com")).json()["challenge_id"]
    assert (await _verify(client, old_challenge, old_code)).status_code == 400
    assert (await _verify(client, new_challenge, sender.last_code())).status_code == 200


async def test_requests_per_identifier_are_limited_per_hour(api: Api, engine: AsyncEngine) -> None:
    client, _ = api
    for _ in range(5):
        assert (await request_code(client, "spam@example.com")).status_code == 202
        await _age_challenges(engine, 60)
    limited = await request_code(client, "spam@example.com")
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"


async def test_requests_per_ip_are_limited_per_hour(api: Api) -> None:
    client, _ = api
    statuses = [(await request_code(client, f"ip{i}@example.com")).status_code for i in range(31)]
    assert statuses[:30] == [202] * 30
    assert statuses[30] == 429


async def test_invalid_identifiers_are_rejected(api: Api) -> None:
    client, _ = api
    for bad in ("not-an-email@", "12", "+1 555"):
        response = await request_code(client, bad)
        assert response.status_code == 422
        assert response.json()["error"]["code"] in {"invalid_identifier", "validation_error"}


async def test_delivery_failure_returns_503_and_saves_nothing(
    api: Api, engine: AsyncEngine
) -> None:
    client, sender = api
    sender.fail = True
    response = await request_code(client, "down@example.com")
    assert response.status_code == 503
    async with engine.connect() as connection:
        count = (await connection.execute(text("SELECT count(*) FROM otp_challenges"))).scalar()
    assert count == 0


async def test_failed_sign_ins_are_audited(api: Api, engine: AsyncEngine) -> None:
    client, sender = api
    challenge = (await request_code(client, "audit@example.com")).json()["challenge_id"]
    await _verify(client, challenge, _wrong(sender.last_code()))
    async with engine.connect() as connection:
        rows = (
            await connection.execute(
                text("SELECT outcome, details FROM audit_events WHERE action = 'auth.login_failed'")
            )
        ).all()
    assert len(rows) == 1
    assert rows[0].outcome == "failure"
    assert sender.last_code() not in str(rows[0].details)


# --- tokens and sessions -------------------------------------------------------------


async def _refresh(client: httpx2.AsyncClient, token: str) -> httpx2.Response:
    return await client.post(f"{API}/auth/token/refresh", json={"refresh_token": token})


async def test_refresh_rotates_tokens(api: Api) -> None:
    client, sender = api
    actor = await sign_in(client, sender, "rotate@example.com")
    first = await _refresh(client, actor.refresh_token)
    assert first.status_code == 200
    rotated = first.json()
    assert rotated["refresh_token"] != actor.refresh_token
    assert rotated["session_id"] == str(actor.session_id)
    me = await client.get(
        f"{API}/users/me", headers={"Authorization": f"Bearer {rotated['access_token']}"}
    )
    assert me.status_code == 200
    assert (await _refresh(client, rotated["refresh_token"])).status_code == 200


async def test_refresh_token_reuse_revokes_the_whole_session(api: Api, engine: AsyncEngine) -> None:
    client, sender = api
    actor = await sign_in(client, sender, "reuse@example.com")
    rotated = (await _refresh(client, actor.refresh_token)).json()

    replay = await _refresh(client, actor.refresh_token)
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "refresh_token_reused"
    # The legitimate holder's newer tokens are dead too.
    assert (await _refresh(client, rotated["refresh_token"])).status_code == 401
    me = await client.get(
        f"{API}/users/me", headers={"Authorization": f"Bearer {rotated['access_token']}"}
    )
    assert me.status_code == 401
    assert me.json()["error"]["code"] == "session_revoked"
    async with engine.connect() as connection:
        reason, audited = (
            await connection.execute(
                text(
                    "SELECT s.revoke_reason, (SELECT count(*) FROM audit_events"
                    " WHERE action = 'auth.refresh_token_reuse') FROM auth_sessions s"
                    " WHERE s.id = :id"
                ),
                {"id": actor.session_id},
            )
        ).one()
    assert reason == "refresh_token_reuse"
    assert audited == 1


async def test_concurrent_use_of_one_refresh_token_is_treated_as_reuse(api: Api) -> None:
    client, sender = api
    actor = await sign_in(client, sender, "race@example.com")
    results = await asyncio.gather(
        _refresh(client, actor.refresh_token), _refresh(client, actor.refresh_token)
    )
    assert sorted(r.status_code for r in results) == [200, 401]
    winner = next(r for r in results if r.status_code == 200).json()
    assert (await _refresh(client, winner["refresh_token"])).status_code == 401


async def test_unknown_and_malformed_tokens_are_rejected(api: Api) -> None:
    client, _ = api
    assert (await _refresh(client, "x" * 43)).status_code == 401
    for headers in ({}, {"Authorization": "Bearer nonsense"}, {"Authorization": "Basic abc"}):
        response = await client.get(f"{API}/users/me", headers=headers)
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"


async def test_logout_ends_the_session_immediately(api: Api) -> None:
    client, sender = api
    actor = await sign_in(client, sender, "bye@example.com")
    assert (await client.post(f"{API}/auth/logout", headers=actor.headers)).status_code == 204
    assert (await client.get(f"{API}/users/me", headers=actor.headers)).status_code == 401
    assert (await _refresh(client, actor.refresh_token)).status_code == 401


async def test_device_list_and_remote_sign_out(api: Api, engine: AsyncEngine) -> None:
    client, sender = api
    phone = await sign_in(client, sender, "devices@example.com", "Dev", device="Phone")
    await _age_challenges(engine, 120)
    tablet = await sign_in(client, sender, "devices@example.com", device="Tablet")

    listed = (await client.get(f"{API}/devices", headers=phone.headers)).json()
    assert {d["device_name"] for d in listed} == {"Phone", "Tablet"}
    assert [d["current"] for d in listed if d["device_name"] == "Phone"] == [True]

    revoked = await client.delete(f"{API}/devices/{tablet.session_id}", headers=phone.headers)
    assert revoked.status_code == 204
    assert (await client.get(f"{API}/users/me", headers=tablet.headers)).status_code == 401
    assert (await client.get(f"{API}/users/me", headers=phone.headers)).status_code == 200


async def test_users_cannot_see_or_revoke_each_others_devices(api: Api) -> None:
    client, sender = api
    alice = await sign_in(client, sender, "alice-dev@example.com")
    bob = await sign_in(client, sender, "bob-dev@example.com")
    response = await client.delete(f"{API}/devices/{bob.session_id}", headers=alice.headers)
    assert response.status_code == 404
    assert (await client.get(f"{API}/users/me", headers=bob.headers)).status_code == 200


async def test_revoke_other_devices(api: Api, engine: AsyncEngine) -> None:
    client, sender = api
    sessions = []
    for i in range(3):
        sessions.append(await sign_in(client, sender, "many@example.com", device=f"D{i}"))
        await _age_challenges(engine, 120)
    response = await client.post(f"{API}/devices/revoke-others", headers=sessions[0].headers)
    assert response.json() == {"revoked": 2}
    statuses = [
        (await client.get(f"{API}/users/me", headers=s.headers)).status_code for s in sessions
    ]
    assert statuses == [200, 401, 401]


# --- profile and recovery ------------------------------------------------------------


async def test_profile_returns_masked_identity_only(api: Api) -> None:
    client, sender = api
    actor = await sign_in(client, sender, "profile@example.com", "Priya")
    me = (await client.get(f"{API}/users/me", headers=actor.headers)).json()
    assert me["display_name"] == "Priya"
    assert me["identities"][0]["kind"] == "email"
    assert "profile@example.com" not in str(me)


async def _recover(client: httpx2.AsyncClient, identifier: str, code: str) -> httpx2.Response:
    return await client.post(
        f"{API}/auth/recovery",
        json={"identifier": identifier, "recovery_code": code, "device": DEVICE},
    )


async def test_recovery_codes_require_recent_sign_in(api: Api, engine: AsyncEngine) -> None:
    client, sender = api
    actor = await sign_in(client, sender, "stale@example.com")
    async with engine.begin() as connection:
        await connection.execute(
            text("UPDATE auth_sessions SET authenticated_at = now() - interval '1 hour'")
        )
    response = await client.post(f"{API}/users/me/recovery-codes", headers=actor.headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "reauthentication_required"


async def test_recovery_code_signs_in_once_and_revokes_other_devices(
    api: Api, engine: AsyncEngine
) -> None:
    client, sender = api
    actor = await sign_in(client, sender, "lost@example.com")
    generated = await client.post(f"{API}/users/me/recovery-codes", headers=actor.headers)
    assert generated.status_code == 201
    codes: list[str] = generated.json()["codes"]
    assert len(set(codes)) == 10
    async with engine.connect() as connection:
        stored = (await connection.execute(text("SELECT code_hash FROM recovery_codes"))).scalars()
        assert not set(codes) & set(stored)

    recovered = await _recover(client, "lost@example.com", codes[0].lower().replace("-", ""))
    assert recovered.status_code == 200
    assert recovered.json()["user_id"] == str(actor.user_id)
    assert (await client.get(f"{API}/users/me", headers=actor.headers)).status_code == 401

    reused = await _recover(client, "lost@example.com", codes[0])
    assert reused.status_code == 400
    assert reused.json()["error"]["code"] == "invalid_recovery"


async def test_recovery_attempts_are_rate_limited_and_uniform(api: Api) -> None:
    client, sender = api
    await sign_in(client, sender, "target@example.com")
    unknown = await _recover(client, "nobody@example.com", "AAAA-BBBB-CCCC")
    known = await _recover(client, "target@example.com", "AAAA-BBBB-CCCC")
    assert unknown.json()["error"]["code"] == known.json()["error"]["code"] == "invalid_recovery"
    for _ in range(4):
        await _recover(client, "target@example.com", "AAAA-BBBB-CCCC")
    limited = await _recover(client, "target@example.com", "AAAA-BBBB-CCCC")
    assert limited.status_code == 429


async def test_suspended_account_cannot_use_tokens(api: Api, engine: AsyncEngine) -> None:
    client, sender = api
    actor = await sign_in(client, sender, "suspended@example.com")
    async with engine.begin() as connection:
        await connection.execute(
            text("UPDATE users SET status = 'suspended' WHERE id = :id"), {"id": actor.user_id}
        )
    assert (await client.get(f"{API}/users/me", headers=actor.headers)).status_code == 401
    assert (await _refresh(client, actor.refresh_token)).status_code == 401
