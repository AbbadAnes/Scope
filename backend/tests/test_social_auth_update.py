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
from app.db.models import SocialAuthStatus


def _make_client(monkeypatch) -> tuple[TestClient, sessionmaker[Session], object]:
    monkeypatch.setenv("SKIP_DB_INIT", "true")
    monkeypatch.delenv("ADMIN_API_TOKEN", raising=False)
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


def test_social_auth_update_resets_stale_health_status(monkeypatch) -> None:
    client, SessionLocal, app = _make_client(monkeypatch)
    try:
        with SessionLocal() as db:
            db.add(
                SocialAuthStatus(
                    platform="facebook",
                    status="invalid",
                    message="search_http_404",
                )
            )
            db.commit()

        response = client.post(
            "/api/settings/social-auth",
            json={
                "platform": "facebook",
                "storage_state_json": '{"cookies":[],"origins":[]}',
            },
        )

        assert response.status_code == 200

        with SessionLocal() as db:
            row = db.query(SocialAuthStatus).filter(SocialAuthStatus.platform == "facebook").one()
            assert row.status == "unknown"
            assert row.message == "credentials_updated"
            assert row.last_checked_at is None
    finally:
        app.dependency_overrides.clear()
