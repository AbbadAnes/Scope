from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.security import ApiTokenConfig, ApiTokenMiddleware


def make_client() -> TestClient:
    app = FastAPI()
    app.add_middleware(
        ApiTokenMiddleware,
        config=ApiTokenConfig(admin_token="admin-token", internal_token="internal-token"),
    )

    @app.get("/api/public/ping")
    def public_ping() -> dict:
        return {"ok": True}

    @app.get("/api/admin/ping")
    def admin_ping() -> dict:
        return {"ok": True}

    @app.get("/api/internal/ping")
    def internal_ping() -> dict:
        return {"ok": True}

    return TestClient(app)


def test_public_route_without_token() -> None:
    client = make_client()
    response = client.get("/api/public/ping")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_admin_route_requires_token() -> None:
    client = make_client()
    response = client.get("/api/admin/ping")
    assert response.status_code == 401


def test_admin_route_accepts_admin_header() -> None:
    client = make_client()
    response = client.get("/api/admin/ping", headers={"X-Admin-Token": "admin-token"})
    assert response.status_code == 200


def test_admin_route_accepts_bearer_token() -> None:
    client = make_client()
    response = client.get(
        "/api/admin/ping",
        headers={"Authorization": "Bearer admin-token"},
    )
    assert response.status_code == 200


def test_internal_route_requires_token() -> None:
    client = make_client()
    response = client.get("/api/internal/ping")
    assert response.status_code == 401


def test_internal_route_accepts_internal_header() -> None:
    client = make_client()
    response = client.get("/api/internal/ping", headers={"X-Internal-Token": "internal-token"})
    assert response.status_code == 200
