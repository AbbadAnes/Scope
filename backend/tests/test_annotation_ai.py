from __future__ import annotations

import importlib
import sys
from collections.abc import Generator

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.annotation_ai import parse_annotation_response
from app.db import deps
from app.db.base import Base
from app.db.models import Page


def _make_client(
    monkeypatch,
) -> tuple[TestClient, sessionmaker[Session], object]:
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


def test_parse_annotation_response_handles_code_fence() -> None:
    category, explanation = parse_annotation_response(
        '```json\n{"category":"scam","explanation":"fake payment login page"}\n```',
        ["scam", "not_scam", "unknown"],
    )
    assert category == "scam"
    assert explanation == "fake payment login page"


def test_annotation_settings_drive_allowed_labels(monkeypatch) -> None:
    client, SessionLocal, app = _make_client(monkeypatch)
    try:
        with SessionLocal() as db:
            db.add(
                Page(
                    url="https://example.test/page",
                    url_hash="page-1",
                    title="Urgent verification",
                    text="Confirm your account to avoid suspension.",
                    ocr_text="Secure banking portal",
                )
            )
            db.commit()

        response = client.get("/api/settings/annotation-ai")
        assert response.status_code == 200
        assert response.json()["categories"] == ["scam", "not_scam", "unknown"]
        assert response.json()["configured"] is False
        assert response.json()["active_model_key"] == "glm_47_flash"
        assert "qwen3_4b_instruct_2507" in response.json()["profiles"]
        assert "phi_4_mini_instruct" in response.json()["profiles"]

        response = client.post(
            "/api/settings/annotation-ai",
            json={
                "categories": ["phishing", "legit", "uncertain"],
                "active_model_key": "qwen3_4b_instruct_2507",
                "profiles": {
                    "glm_47_flash": {
                        "base_url": "http://host.docker.internal:11435/v1",
                        "model_name": "glm47flash-iq1",
                        "timeout_seconds": 45,
                    },
                    "qwen3_4b_instruct_2507": {
                        "base_url": "http://host.docker.internal:1234/v1",
                        "model_name": "Qwen/Qwen3-4B-Instruct-2507",
                        "timeout_seconds": 30,
                    },
                    "phi_4_mini_instruct": {
                        "base_url": None,
                        "model_name": "microsoft/Phi-4-mini-instruct",
                        "timeout_seconds": 30,
                    },
                },
            },
        )
        assert response.status_code == 200
        assert response.json()["categories"] == ["phishing", "legit", "uncertain"]
        assert response.json()["configured"] is True
        assert response.json()["active_model_key"] == "qwen3_4b_instruct_2507"
        assert response.json()["active_model_label"] == "Qwen3 4B Instruct 2507"
        assert response.json()["profiles"]["qwen3_4b_instruct_2507"]["model_name"] == "Qwen/Qwen3-4B-Instruct-2507"

        response = client.post(
            "/api/annotations/page",
            json={
                "url": "https://example.test/page",
                "label": "phishing",
                "comment": "credential theft indicators",
                "verified": False,
            },
        )
        assert response.status_code == 200
        assert response.json()["label"] == "phishing"

        response = client.post(
            "/api/annotations/page",
            json={
                "url": "https://example.test/page",
                "label": "scam",
                "comment": "legacy label should now fail",
                "verified": False,
            },
        )
        assert response.status_code == 400
        assert "phishing, legit, uncertain" in response.text

        response = client.get("/api/annotations/options")
        assert response.status_code == 200
        payload = response.json()
        assert payload["annotation_categories"] == ["phishing", "legit", "uncertain"]
        assert payload["annotation_ai_configured"] is True
    finally:
        app.dependency_overrides.clear()


def test_annotation_suggest_uses_glm_route(monkeypatch) -> None:
    client, SessionLocal, app = _make_client(monkeypatch)
    routes_module = importlib.import_module("app.api.routes")

    def fake_request_annotation_suggestion(page, *, settings):
        assert page.url == "https://example.test/offer"
        assert settings.categories == ["phishing", "legit", "uncertain"]
        assert settings.active_model_key == "qwen3_4b_instruct_2507"
        assert settings.llm_model == "Qwen/Qwen3-4B-Instruct-2507"
        return ("phishing", "asks for account credentials")

    monkeypatch.setattr(
        routes_module,
        "request_annotation_suggestion",
        fake_request_annotation_suggestion,
    )

    try:
        with SessionLocal() as db:
            db.add(
                Page(
                    url="https://example.test/offer",
                    url_hash="page-2",
                    title="Free upgrade",
                    text="Enter your password to claim the reward.",
                    ocr_text="Limited offer",
                )
            )
            db.commit()

        client.post(
            "/api/settings/annotation-ai",
            json={
                "categories": ["phishing", "legit", "uncertain"],
                "active_model_key": "qwen3_4b_instruct_2507",
                "profiles": {
                    "glm_47_flash": {
                        "base_url": "http://host.docker.internal:11435/v1",
                        "model_name": "glm47flash-iq1",
                        "timeout_seconds": 45,
                    },
                    "qwen3_4b_instruct_2507": {
                        "base_url": "http://host.docker.internal:1234/v1",
                        "model_name": "Qwen/Qwen3-4B-Instruct-2507",
                        "timeout_seconds": 30,
                    },
                },
            },
        )

        response = client.post(
            "/api/annotations/suggest",
            json={"url": "https://example.test/offer"},
        )
        assert response.status_code == 200
        assert response.json() == {
            "status": "suggested",
            "url": "https://example.test/offer",
            "category": "phishing",
            "explanation": "asks for account credentials",
            "model": "Qwen/Qwen3-4B-Instruct-2507",
            "model_key": "qwen3_4b_instruct_2507",
            "model_label": "Qwen3 4B Instruct 2507",
        }
    finally:
        app.dependency_overrides.clear()
