from __future__ import annotations

import importlib
import sys

from fastapi.testclient import TestClient


def _load_app(monkeypatch):
    monkeypatch.setenv("SKIP_DB_INIT", "true")
    monkeypatch.setenv("ADMIN_API_TOKEN", "admin-token")
    monkeypatch.setenv("INTERNAL_API_TOKEN", "internal-token")

    sys.modules.pop("app.main", None)
    sys.modules.pop("app.core.config", None)
    sys.modules.pop("app.core.security", None)

    module = importlib.import_module("app.main")
    return module.app


def test_healthz_is_public(monkeypatch) -> None:
    app = _load_app(monkeypatch)
    client = TestClient(app)

    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_admin_requires_token_on_main_app(monkeypatch) -> None:
    app = _load_app(monkeypatch)
    client = TestClient(app, raise_server_exceptions=False)

    response = client.post("/api/admin/crawl/start")
    assert response.status_code == 401
