from __future__ import annotations

import importlib
import sys
from collections.abc import Generator

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import deps
from app.db.base import Base
from app.db.models import FrontierUrl, SeedKeyword


def _make_client(monkeypatch) -> tuple[TestClient, sessionmaker[Session], object]:
    monkeypatch.setenv("SKIP_DB_INIT", "true")
    monkeypatch.setenv("ADMIN_API_TOKEN", "admin-token")
    monkeypatch.delenv("INTERNAL_API_TOKEN", raising=False)

    sys.modules.pop("app.main", None)
    sys.modules.pop("app.core.config", None)
    sys.modules.pop("app.core.security", None)

    module = importlib.import_module("app.main")
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SessionLocal = sessionmaker(bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    module.app.dependency_overrides[deps.get_db] = override_get_db
    return TestClient(module.app), SessionLocal, module.app


def test_admin_social_auth_test_queues_probe_url(monkeypatch) -> None:
    client, SessionLocal, app = _make_client(monkeypatch)
    try:
        with SessionLocal() as db:
            db.add(SeedKeyword(kind="person", value="MrBeast", enabled=True, weight=5))
            db.add(SeedKeyword(kind="key", value="giveaway", enabled=True, weight=3))
            db.commit()

        response = client.post(
            "/api/admin/social-auth/test?platform=facebook",
            headers={"X-Admin-Token": "admin-token"},
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "queued"
        assert payload["platform"] == "facebook"

        with SessionLocal() as db:
            row = db.query(FrontierUrl).one()
            assert row.source == "auth_test:facebook"
            assert row.domain == "www.facebook.com"
            assert row.url.startswith("https://www.facebook.com/search/")
    finally:
        app.dependency_overrides.clear()
