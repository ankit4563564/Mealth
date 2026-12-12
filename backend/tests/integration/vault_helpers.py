"""Helpers for driving the vault upload flow through the API and real storage."""

from __future__ import annotations

import uuid
from typing import Any

import httpx2

from tests.integration.actors import API, Actor
from tests.samples import sha256


def docs(family_id: uuid.UUID | str, suffix: str = "") -> str:
    return f"{API}/families/{family_id}/documents{suffix}"


async def start_upload(
    client: httpx2.AsyncClient,
    actor: Actor,
    family_id: uuid.UUID | str,
    member_id: str,
    data: bytes,
    *,
    content_type: str = "application/pdf",
    filename: str = "report.pdf",
    key: str | None = None,
    **extra: Any,
) -> httpx2.Response:
    return await client.post(
        docs(family_id, "/uploads"),
        headers=actor.headers,
        json={
            "member_id": member_id,
            "filename": filename,
            "content_type": content_type,
            "size_bytes": len(data),
            "sha256": sha256(data),
            "idempotency_key": key or f"k-{uuid.uuid4().hex}",
            **extra,
        },
    )


async def put_bytes(session: dict[str, Any], data: bytes) -> list[dict[str, Any]]:
    """Upload to the signed URLs exactly as the app does. Returns completed parts."""
    async with httpx2.AsyncClient(timeout=30) as storage:
        if session["method"] == "single":
            response = await storage.put(session["url"], content=data, headers=session["headers"])
            response.raise_for_status()
            return []
        size = session["part_size"]
        parts = []
        for part in session["parts"]:
            n = part["number"]
            chunk = data[(n - 1) * size : n * size]
            response = await storage.put(part["url"], content=chunk)
            response.raise_for_status()
            parts.append({"number": n, "etag": response.headers["etag"]})
        return parts


async def upload(
    client: httpx2.AsyncClient,
    actor: Actor,
    family_id: uuid.UUID | str,
    member_id: str,
    data: bytes,
    **kwargs: Any,
) -> dict[str, Any]:
    """Register, upload and complete. Returns the document detail."""
    started = await start_upload(client, actor, family_id, member_id, data, **kwargs)
    assert started.status_code == 201, started.text
    session = started.json()
    parts = await put_bytes(session, data)
    done = await client.post(
        docs(family_id, f"/{session['document_id']}/upload/complete"),
        headers=actor.headers,
        json={"parts": parts},
    )
    assert done.status_code == 200, done.text
    body: dict[str, Any] = done.json()
    return body
