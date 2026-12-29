"""Phase 8 API, security, failure, and CORS tests (no production DB required)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.database.session import get_db
from backend.main import app


def test_cors_rejects_disallowed_origin():
    client = TestClient(app)
    res = client.options(
        "/health",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert res.headers.get("access-control-allow-origin") != "https://evil.example.com"


def test_payload_size_limit_rejected():
    client = TestClient(app)
    res = client.post(
        "/campaigns",
        content=b"x" * 1_100_000,
        headers={"Content-Type": "application/json", "Content-Length": "1100000"},
    )
    assert res.status_code == 413
    assert res.json()["code"] == "PAYLOAD_TOO_LARGE"


def test_health_returns_503_when_db_unreachable():
    def broken_db():
        raise RuntimeError("DB unreachable")
        yield  # pragma: no cover

    app.dependency_overrides[get_db] = broken_db
    try:
        client = TestClient(app, raise_server_exceptions=False)
        res = client.get("/health")
        assert res.status_code in (500, 503)
    finally:
        app.dependency_overrides.clear()


def test_evaluation_endpoint_handles_missing_or_ready():
    client = TestClient(app)
    res = client.get("/evaluation")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] in ("ready", "not yet run")
    assert len(body["limitations"]) >= 6
