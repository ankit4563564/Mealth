from __future__ import annotations

from typing import Annotated

import pytest
from fastapi import Body
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from app.api import health as health_module
from app.core.config import Environment
from app.core.errors import ApiError
from tests.conftest import FakeStorage, build_client, make_settings


async def _database_ok(_: object, **__: object) -> None:
    return None


async def _database_down(_: object, **__: object) -> None:
    raise ConnectionError("connection refused: postgres://secret-host")


def test_liveness_never_depends_on_infrastructure(client: TestClient) -> None:
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_versioned_api_health(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "Mealth API",
        "version": "0.1.0",
        "api_version": "v1",
    }


def test_readiness_ok_when_all_dependencies_are_reachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(health_module, "check_database", _database_ok)
    _, client = build_client()
    with client:
        response = client.get("/health/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert {name: check["status"] for name, check in body["checks"].items()} == {
        "database": "ok",
        "object_storage": "ok",
    }


def test_readiness_fails_and_hides_internal_details_when_database_is_down(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(health_module, "check_database", _database_down)
    _, client = build_client()
    with client:
        response = client.get("/health/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["database"] == {
        "status": "failed",
        "duration_ms": body["checks"]["database"]["duration_ms"],
        "error": "unavailable",
    }
    assert body["checks"]["object_storage"]["status"] == "ok"
    assert "secret-host" not in response.text


def test_readiness_fails_when_object_storage_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health_module, "check_database", _database_ok)
    _, client = build_client(storage=FakeStorage(error=OSError("bucket missing")))
    with client:
        response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["checks"]["object_storage"]["status"] == "failed"


def test_readiness_against_unreachable_real_database_fails() -> None:
    # make_settings points at port 1 when no test database is configured.
    _, client = build_client(
        make_settings(
            database_url="postgresql+psycopg://mealth:unused@127.0.0.1:1/none",
            database_pool_timeout_seconds=1,
        )
    )
    with client:
        response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["checks"]["database"]["status"] == "failed"


def test_unknown_route_uses_error_envelope_and_request_id(client: TestClient) -> None:
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["request_id"] == response.headers["x-request-id"]


def test_valid_incoming_request_id_is_propagated(client: TestClient) -> None:
    response = client.get("/health/live", headers={"X-Request-ID": "abc-123"})
    assert response.headers["x-request-id"] == "abc-123"


def test_malformed_incoming_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/health/live", headers={"X-Request-ID": "bad id\nwith newline"})
    assert response.headers["x-request-id"] != "bad id\nwith newline"
    assert len(response.headers["x-request-id"]) == 32


class _Member(BaseModel):
    name: str = Field(min_length=1)
    age: int = Field(ge=0)


def test_validation_errors_use_envelope_and_never_echo_input() -> None:
    app, client = build_client()

    @app.post("/_test/members")
    async def create_member(member: Annotated[_Member, Body()]) -> _Member:
        return member

    with client:
        response = client.post(
            "/_test/members", json={"name": "", "age": "sensitive-diagnosis-text"}
        )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert {detail["field"] for detail in error["details"]} == {"name", "age"}
    assert "sensitive-diagnosis-text" not in response.text


def test_api_error_and_unhandled_exception_responses() -> None:
    app, client = build_client()

    @app.get("/_test/conflict")
    async def conflict() -> None:
        raise ApiError(409, "member_exists", "This family member already exists.")

    @app.get("/_test/crash")
    async def crash() -> None:
        raise RuntimeError("internal detail that must not leak")

    with client:
        conflict_response = client.get("/_test/conflict")
        crash_response = client.get("/_test/crash")

    assert conflict_response.status_code == 409
    assert conflict_response.json()["error"]["code"] == "member_exists"
    assert crash_response.status_code == 500
    assert crash_response.json()["error"]["code"] == "internal_error"
    assert "internal detail" not in crash_response.text


def test_cors_disabled_by_default(client: TestClient) -> None:
    response = client.options(
        "/api/v1/health",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in response.headers


def test_cors_allows_only_configured_origins() -> None:
    _, client = build_client(make_settings(cors_allowed_origins="https://app.mealth.example"))
    with client:
        allowed = client.get("/api/v1/health", headers={"Origin": "https://app.mealth.example"})
        denied = client.get("/api/v1/health", headers={"Origin": "https://evil.example"})
    assert allowed.headers["access-control-allow-origin"] == "https://app.mealth.example"
    assert "access-control-allow-origin" not in denied.headers


def test_docs_are_disabled_in_production() -> None:
    _, client = build_client(
        make_settings(
            environment=Environment.PRODUCTION,
            database_url="postgresql+psycopg://mealth:strong@db.internal/mealth",
            object_storage_endpoint_url="https://storage.example.com",
            otp_provider="webhook",
            otp_webhook_url="https://otp-relay.internal.example/send",
            otp_webhook_secret="webhook-signing-secret-0123456789",
        )
    )
    with client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404
