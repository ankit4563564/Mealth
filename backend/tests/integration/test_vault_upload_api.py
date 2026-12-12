"""Medical Vault (M2-A): upload, storage, listing, management and isolation, end to end
through the API, the restricted database role and real S3-compatible storage."""

from __future__ import annotations

import asyncio
import os
import time
import uuid
from typing import Any

import httpx2
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.conftest import VaultApi
from tests.integration.actors import API, World, build_world
from tests.integration.vault_helpers import docs, put_bytes, start_upload, upload
from tests.samples import sha256, text_image, text_pdf

pytestmark = pytest.mark.integration

REPORT = text_pdf(["Complete Blood Count", "Hemoglobin 13.2 g/dL 13.0 - 17.0"])


@pytest.fixture
async def world(vault_api: VaultApi) -> World:
    return await build_world(vault_api.client, vault_api.sender)


async def _jobs(engine: AsyncEngine, document_id: str) -> list[Any]:
    async with engine.connect() as connection:
        return list(
            await connection.execute(
                text(
                    "SELECT kind, queue, payload FROM background_jobs"
                    " WHERE payload->>'document_id' = :d"
                ),
                {"d": document_id},
            )
        )


# --- the fast path -----------------------------------------------------------------------
async def test_upload_registers_immediately_and_queues_processing(
    vault_api: VaultApi, world: World, engine: AsyncEngine
) -> None:
    client = vault_api.client
    started = time.perf_counter()
    response = await start_upload(
        client, world.asha, world.sharma, world.dadi["id"], REPORT, tags=["cbc", "Annual"]
    )
    registration_ms = (time.perf_counter() - started) * 1000
    assert response.status_code == 201, response.text
    session = response.json()
    assert session["method"] == "single"
    assert session["url"].startswith(os.environ["MEALTH_TEST_OBJECT_STORAGE_ENDPOINT_URL"])
    assert "X-Amz-Signature" in session["url"]
    assert registration_ms < 1000, registration_ms

    # Visible in the vault before the bytes even arrive.
    listed = await client.get(docs(world.sharma), headers=world.asha.headers)
    assert [d["status"] for d in listed.json()["items"]] == ["uploading"]

    await put_bytes(session, REPORT)
    done = await client.post(
        docs(world.sharma, f"/{session['document_id']}/upload/complete"),
        headers=world.asha.headers,
        json={},
    )
    assert done.status_code == 200, done.text
    detail = done.json()
    assert detail["status"] == "uploaded"
    assert detail["processing_stage"] == "queued"
    assert detail["tags"] == ["annual", "cbc"]
    assert detail["title"] == "report"
    assert detail["size_bytes"] == len(REPORT)

    jobs = await _jobs(engine, session["document_id"])
    assert [(j.kind, j.queue) for j in jobs] == [("document.process", "documents")]
    # Job payloads carry identifiers only.
    assert set(jobs[0].payload) == {"document_id", "version_id", "family_id"}

    # The original is stored byte for byte in private storage.
    async with engine.connect() as connection:
        key = await connection.scalar(
            text("SELECT storage_key FROM document_versions WHERE document_id = :d"),
            {"d": session["document_id"]},
        )
    assert key == f"families/{world.sharma}/documents/{session['document_id']}/v1/original"
    assert await vault_api.storage.read(key) == REPORT


async def test_completing_twice_is_harmless(vault_api: VaultApi, world: World) -> None:
    doc = await upload(vault_api.client, world.asha, world.sharma, world.dadi["id"], REPORT)
    again = await vault_api.client.post(
        docs(world.sharma, f"/{doc['id']}/upload/complete"), headers=world.asha.headers, json={}
    )
    assert again.status_code == 200
    assert again.json()["status"] == "uploaded"


async def test_retrying_registration_with_the_same_key_returns_the_same_upload(
    vault_api: VaultApi, world: World
) -> None:
    client = vault_api.client
    first = await start_upload(
        client, world.asha, world.sharma, world.dadi["id"], REPORT, key="same-key-1"
    )
    second = await start_upload(
        client, world.asha, world.sharma, world.dadi["id"], REPORT, key="same-key-1"
    )
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["document_id"] == second.json()["document_id"]
    other_file = await start_upload(
        client, world.asha, world.sharma, world.dadi["id"], REPORT + b"x", key="same-key-1"
    )
    assert other_file.status_code == 409
    assert other_file.json()["error"]["code"] == "idempotency_key_reused"


async def test_large_files_upload_in_resumable_parts(vault_api: VaultApi, world: World) -> None:
    client = vault_api.client
    data = text_pdf(["Discharge summary"]) + os.urandom(11 * 1024 * 1024)
    started = await start_upload(client, world.asha, world.sharma, world.papa["id"], data)
    session = started.json()
    assert session["method"] == "multipart"
    assert session["part_count"] == 3

    # The connection drops after the first part.
    first_only = {**session, "parts": session["parts"][:1]}
    await put_bytes(first_only, data)
    early = await client.post(
        docs(world.sharma, f"/{session['document_id']}/upload/complete"),
        headers=world.asha.headers,
        json={},
    )
    assert early.status_code == 409
    assert early.json()["error"]["code"] == "upload_incomplete"

    # Resume: the server reports what is stored and signs only the missing parts.
    resumed = await client.get(
        docs(world.sharma, f"/{session['document_id']}/upload"), headers=world.asha.headers
    )
    body = resumed.json()
    assert body["uploaded_parts"] == [1]
    assert [p["number"] for p in body["parts"]] == [2, 3]
    await put_bytes(body, data)
    done = await client.post(
        docs(world.sharma, f"/{session['document_id']}/upload/complete"),
        headers=world.asha.headers,
        json={},
    )
    assert done.status_code == 200, done.text
    assert done.json()["size_bytes"] == len(data)


async def test_cancelling_an_upload_removes_it(vault_api: VaultApi, world: World) -> None:
    client = vault_api.client
    started = (
        await start_upload(client, world.asha, world.sharma, world.dadi["id"], REPORT)
    ).json()
    await put_bytes(started, REPORT)
    cancelled = await client.delete(
        docs(world.sharma, f"/{started['document_id']}/upload"), headers=world.asha.headers
    )
    assert cancelled.status_code == 204
    listed = await client.get(docs(world.sharma), headers=world.asha.headers)
    assert listed.json()["items"] == []
    key = f"families/{world.sharma}/documents/{started['document_id']}/v1/original"
    with pytest.raises(LookupError):
        await vault_api.storage.head(key)


# --- validation -------------------------------------------------------------------------
async def test_files_that_are_not_what_they_claim_are_rejected(
    vault_api: VaultApi, world: World
) -> None:
    client = vault_api.client
    fake = b"MZ\x90\x00 this is an executable, not a PDF" + b"\x00" * 64
    started = (await start_upload(client, world.asha, world.sharma, world.dadi["id"], fake)).json()
    await put_bytes(started, fake)
    done = await client.post(
        docs(world.sharma, f"/{started['document_id']}/upload/complete"),
        headers=world.asha.headers,
        json={},
    )
    assert done.status_code == 422
    assert done.json()["error"]["code"] == "unsupported_file"
    detail = await client.get(
        docs(world.sharma, f"/{started['document_id']}"), headers=world.asha.headers
    )
    assert detail.json()["status"] == "failed"
    assert detail.json()["failure_message"]


async def test_a_truncated_upload_is_rejected(vault_api: VaultApi, world: World) -> None:
    client = vault_api.client
    started = (
        await start_upload(client, world.asha, world.sharma, world.dadi["id"], REPORT)
    ).json()
    await put_bytes(started, REPORT[:-10])
    done = await client.post(
        docs(world.sharma, f"/{started['document_id']}/upload/complete"),
        headers=world.asha.headers,
        json={},
    )
    assert done.json()["error"]["code"] == "size_mismatch"
    detail = await client.get(
        docs(world.sharma, f"/{started['document_id']}"), headers=world.asha.headers
    )
    assert detail.json()["status"] == "failed"


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"content_type": "application/zip"}, 422),
        ({"size_bytes": 60 * 1024 * 1024}, 413),
        ({"sha256": "not-a-hash"}, 422),
        ({"tags": ["Bad Tag!"]}, 422),
        ({"member_id": str(uuid.uuid4())}, 422),
    ],
)
async def test_invalid_upload_requests(
    vault_api: VaultApi, world: World, changes: dict[str, Any], code: int
) -> None:
    body = {
        "member_id": world.dadi["id"],
        "filename": "x.pdf",
        "content_type": "application/pdf",
        "size_bytes": 100,
        "sha256": sha256(b"x"),
        "idempotency_key": "key-12345678",
        **changes,
    }
    response = await vault_api.client.post(
        docs(world.sharma, "/uploads"), headers=world.asha.headers, json=body
    )
    assert response.status_code == code, response.text


async def test_signed_upload_url_is_bound_to_the_declared_content_type(
    vault_api: VaultApi, world: World
) -> None:
    started = (
        await start_upload(vault_api.client, world.asha, world.sharma, world.dadi["id"], REPORT)
    ).json()
    async with httpx2.AsyncClient() as raw:
        response = await raw.put(
            started["url"], content=REPORT, headers={"Content-Type": "text/html"}
        )
    assert response.status_code == 403


async def test_filenames_are_sanitised(vault_api: VaultApi, world: World) -> None:
    doc = await upload(
        vault_api.client,
        world.asha,
        world.sharma,
        world.dadi["id"],
        REPORT,
        filename="../../etc/‮passwd<script>.exe.pdf",
    )
    assert doc["original_filename"] == "passwd_script_.exe.pdf"
    assert "/" not in doc["original_filename"]


async def test_duplicates_are_detected_unless_explicitly_allowed(
    vault_api: VaultApi, world: World
) -> None:
    client = vault_api.client
    first = await upload(client, world.asha, world.sharma, world.dadi["id"], REPORT)
    dup = await start_upload(client, world.ravi, world.sharma, world.papa["id"], REPORT)
    assert dup.status_code == 409
    error = dup.json()["error"]
    assert error["code"] == "duplicate_document"
    assert error["details"][0]["message"] == first["id"]
    allowed = await start_upload(
        client, world.ravi, world.sharma, world.papa["id"], REPORT, allow_duplicate=True
    )
    assert allowed.status_code == 201
    # Another family uploading the same file learns nothing about this one.
    other = await start_upload(client, world.neha, world.patel, world.nani["id"], REPORT)
    assert other.status_code == 201


async def test_images_and_heic_signatures(vault_api: VaultApi, world: World) -> None:
    png = text_image(["Vaccination record"])
    doc = await upload(
        vault_api.client,
        world.asha,
        world.sharma,
        world.dadi["id"],
        png,
        content_type="image/png",
        filename="photo.png",
    )
    assert doc["content_type"] == "image/png"
    jpeg = text_image(["Prescription"], fmt="JPEG")
    mislabelled = (
        await start_upload(
            vault_api.client,
            world.asha,
            world.sharma,
            world.dadi["id"],
            jpeg,
            content_type="image/png",
            filename="photo.png",
        )
    ).json()
    await put_bytes(mislabelled, jpeg)
    done = await vault_api.client.post(
        docs(world.sharma, f"/{mislabelled['document_id']}/upload/complete"),
        headers=world.asha.headers,
        json={},
    )
    assert done.status_code == 422


# --- listing and management -------------------------------------------------------------
async def test_list_filter_sort_search_and_overview(vault_api: VaultApi, world: World) -> None:
    client = vault_api.client
    a = await upload(
        client,
        world.asha,
        world.sharma,
        world.dadi["id"],
        text_pdf(["a"]),
        title="Thyroid panel",
        category="lab_report",
        tags=["thyroid"],
        document_date="2026-03-01",
    )
    b = await upload(
        client,
        world.asha,
        world.sharma,
        world.papa["id"],
        text_pdf(["b"]),
        title="Dr Rao prescription",
        category="prescription",
        document_date="2026-05-10",
    )
    await upload(client, world.asha, world.sharma, world.papa["id"], text_pdf(["c"]), title="Bill")

    async def ids(query: str) -> list[str]:
        response = await client.get(docs(world.sharma, query), headers=world.asha.headers)
        assert response.status_code == 200, response.text
        return [d["id"] for d in response.json()["items"]]

    assert await ids(f"?member_id={world.dadi['id']}") == [a["id"]]
    assert await ids("?category=prescription") == [b["id"]]
    assert await ids("?tag=thyroid") == [a["id"]]
    assert await ids("?q=rao") == [b["id"]]
    assert await ids("?q=100%25") == []
    assert (await ids("?sort=document_date"))[:2] == [b["id"], a["id"]]
    assert await ids("?date_from=2026-04-01") == [b["id"]]
    page = await client.get(docs(world.sharma, "?limit=2&sort=title"), headers=world.asha.headers)
    assert len(page.json()["items"]) == 2
    assert page.json()["next_cursor"]
    rest = await client.get(
        docs(world.sharma, f"?limit=2&sort=title&cursor={page.json()['next_cursor']}"),
        headers=world.asha.headers,
    )
    assert len(rest.json()["items"]) == 1
    assert rest.json()["next_cursor"] is None

    overview = (
        await client.get(docs(world.sharma, "/overview"), headers=world.asha.headers)
    ).json()
    assert overview["total"] == 3
    assert overview["by_category"]["lab_report"] == 1
    assert overview["processing"] == 3
    assert len(overview["recent"]) == 3


async def test_edit_metadata_with_optimistic_concurrency_and_history(
    vault_api: VaultApi, world: World
) -> None:
    client = vault_api.client
    doc = await upload(client, world.asha, world.sharma, world.dadi["id"], REPORT)
    path = docs(world.sharma, f"/{doc['id']}")
    edited = await client.patch(
        path,
        headers=world.ravi.headers,
        json={
            "version": doc["version"],
            "title": "CBC March",
            "category": "lab_report",
            "document_date": "2026-03-04",
            "member_id": world.papa["id"],
        },
    )
    assert edited.status_code == 200, edited.text
    body = edited.json()
    assert (body["title"], body["category"], body["category_source"]) == (
        "CBC March",
        "lab_report",
        "user",
    )
    assert body["member_id"] == world.papa["id"]
    assert body["classification"]["source"] == "user"
    stale = await client.patch(
        path, headers=world.asha.headers, json={"version": doc["version"], "title": "x"}
    )
    assert stale.status_code == 409
    tags = await client.put(
        f"{path}/tags", headers=world.asha.headers, json={"tags": ["blood", "Blood", "2026"]}
    )
    assert tags.json() == ["2026", "blood"]
    history = (await client.get(f"{path}/history", headers=world.asha.headers)).json()
    events = [e["event"] for e in history["events"]]
    assert {"upload_started", "uploaded", "member_changed", "updated", "tags_changed"} <= set(
        events
    )
    assert history["versions"][0]["version_number"] == 1
    # History never contains the title or other content.
    assert "CBC March" not in str(history["events"])


async def test_delete_restore_and_download(
    vault_api: VaultApi, world: World, engine: AsyncEngine
) -> None:
    client = vault_api.client
    doc = await upload(client, world.kiran, world.sharma, world.papa["id"], REPORT)
    path = docs(world.sharma, f"/{doc['id']}")

    link = await client.get(f"{path}/download", headers=world.kiran.headers)
    assert link.status_code == 200
    async with httpx2.AsyncClient() as raw:
        fetched = await raw.get(link.json()["url"])
    assert fetched.status_code == 200
    assert fetched.content == REPORT
    assert "attachment" in fetched.headers.get("content-disposition", "")

    assert (
        await client.delete(path, headers=world.kiran.headers)
    ).status_code == 403  # members cannot delete
    assert (await client.delete(path, headers=world.ravi.headers)).status_code == 204
    assert (await client.get(docs(world.sharma), headers=world.asha.headers)).json()["items"] == []
    assert (await client.get(f"{path}/download", headers=world.asha.headers)).status_code == 404
    deleted = await client.get(path, headers=world.asha.headers)
    assert deleted.json()["deleted_at"] is not None
    assert (await client.get(path, headers=world.kiran.headers)).status_code == 404
    async with engine.connect() as connection:
        purge = await connection.scalar(
            text(
                "SELECT run_at > now() + interval '29 days' FROM background_jobs"
                " WHERE kind = 'document.purge'"
            )
        )
    assert purge is True
    restored = await client.post(f"{path}/restore", headers=world.asha.headers)
    assert restored.status_code == 200
    assert restored.json()["deleted_at"] is None


# --- isolation --------------------------------------------------------------------------
async def test_another_family_cannot_reach_documents_by_any_id(
    vault_api: VaultApi, world: World
) -> None:
    client = vault_api.client
    doc = await upload(client, world.asha, world.sharma, world.dadi["id"], REPORT)
    attacker = world.neha
    # Their own family id in the path with Sharma's document id: not found.
    for path in ("", "/download", "/pages", "/history", "/pages/1/text", "/upload"):
        response = await client.get(
            docs(world.patel, f"/{doc['id']}{path}"), headers=attacker.headers
        )
        assert response.status_code == 404, (path, response.text)
    # Sharma's family id: not a member → family not found.
    response = await client.get(docs(world.sharma, f"/{doc['id']}"), headers=attacker.headers)
    assert response.json()["error"]["code"] == "family_not_found"
    for method, path, body in (
        ("PATCH", "", {"version": 1, "title": "x"}),
        ("PUT", "/tags", {"tags": ["x"]}),
        ("DELETE", "", None),
        ("POST", "/reprocess", None),
        ("POST", "/restore", None),
    ):
        response = await client.request(
            method, docs(world.patel, f"/{doc['id']}{path}"), headers=attacker.headers, json=body
        )
        assert response.status_code == 404, (method, path, response.text)
    # Uploading into their family for a Sharma member is refused.
    sneaky = await start_upload(client, attacker, world.patel, world.dadi["id"], b"%PDF-1.4 x")
    assert sneaky.status_code == 422
    assert (await client.get(docs(world.patel), headers=attacker.headers)).json()["items"] == []


async def test_caregivers_only_reach_assigned_members(vault_api: VaultApi, world: World) -> None:
    client = vault_api.client
    dadi_doc = await upload(client, world.asha, world.sharma, world.dadi["id"], text_pdf(["dadi"]))
    papa_doc = await upload(client, world.asha, world.sharma, world.papa["id"], text_pdf(["papa"]))
    meena = world.meena
    listed = (await client.get(docs(world.sharma), headers=meena.headers)).json()["items"]
    assert [d["id"] for d in listed] == [dadi_doc["id"]]
    assert (
        await client.get(docs(world.sharma, f"/{papa_doc['id']}"), headers=meena.headers)
    ).status_code == 404
    assert (
        await client.get(docs(world.sharma, f"/{papa_doc['id']}/download"), headers=meena.headers)
    ).status_code == 404
    # A caregiver can upload for Dadi but not for Papa …
    assert (
        await start_upload(client, meena, world.sharma, world.dadi["id"], text_pdf(["m"]))
    ).status_code == 201
    assert (
        await start_upload(client, meena, world.sharma, world.papa["id"], text_pdf(["n"]))
    ).status_code == 422
    # … and cannot move Dadi's document to Papa.
    moved = await client.patch(
        docs(world.sharma, f"/{dadi_doc['id']}"),
        headers=meena.headers,
        json={"version": dadi_doc["version"], "member_id": world.papa["id"]},
    )
    assert moved.status_code == 422
    # Caregivers cannot delete.
    assert (
        await client.delete(docs(world.sharma, f"/{dadi_doc['id']}"), headers=meena.headers)
    ).status_code == 403


async def test_signed_download_urls_expire(vault_api: VaultApi, world: World) -> None:
    doc = await upload(vault_api.client, world.asha, world.sharma, world.dadi["id"], REPORT)
    key = f"families/{world.sharma}/documents/{doc['id']}/v1/original"
    url = vault_api.storage.presign_get(key, 1, content_type="application/pdf")
    await asyncio.sleep(2.5)
    async with httpx2.AsyncClient() as raw:
        assert (await raw.get(url)).status_code == 403
        # Unsigned access to the private bucket is refused too.
        bare = url.split("?")[0]
        assert (await raw.get(bare)).status_code == 403


async def test_revoked_sessions_lose_vault_access_immediately(
    vault_api: VaultApi, world: World
) -> None:
    client = vault_api.client
    doc = await upload(client, world.asha, world.sharma, world.dadi["id"], REPORT)
    assert (await client.post(f"{API}/auth/logout", headers=world.asha.headers)).status_code == 204
    for path in ("", f"/{doc['id']}", f"/{doc['id']}/download"):
        assert (
            await client.get(docs(world.sharma, path), headers=world.asha.headers)
        ).status_code == 401
    anonymous = await client.get(docs(world.sharma))
    assert anonymous.status_code == 401
