from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from scripts.save_x_state import (
    build_upload_request,
    detect_platform,
    env_examples,
    extract_platform_status,
    is_facebook_login_page,
    is_platform_login_page,
    poll_social_auth_status,
    platform_login_url,
    resolve_admin_token,
    status_has_updated,
)


def test_detect_platform_prefers_url_host() -> None:
    platform = detect_platform(
        "https://www.facebook.com/accounts/login/",
        Path("/tmp/x_state.json"),
    )

    assert platform == "facebook"


def test_detect_platform_falls_back_to_filename() -> None:
    platform = detect_platform(
        "https://example.com/login",
        Path("/tmp/facebook_state.json"),
    )

    assert platform == "facebook"


def test_build_upload_request_for_x() -> None:
    endpoint, payload = build_upload_request("x", '{"cookies":[],"origins":[]}')

    assert endpoint == "/api/settings/x-auth"
    assert payload == {"storage_state_json": '{"cookies":[],"origins":[]}'}


def test_build_upload_request_for_facebook() -> None:
    endpoint, payload = build_upload_request("facebook", '{"cookies":[],"origins":[]}')

    assert endpoint == "/api/settings/social-auth"
    assert payload == {
        "platform": "facebook",
        "storage_state_json": '{"cookies":[],"origins":[]}',
    }


def test_env_examples_for_facebook_path() -> None:
    examples = env_examples("facebook", Path("/tmp/facebook_state.json"))

    assert examples == ["CRAWLER_FACEBOOK_STORAGE_STATE_PATH=/tmp/facebook_state.json"]


def test_env_examples_for_linkedin_path() -> None:
    examples = env_examples("linkedin", Path("/tmp/linkedin_state.json"))

    assert examples == ["CRAWLER_LINKEDIN_STORAGE_STATE_PATH=/tmp/linkedin_state.json"]


def test_platform_login_url_for_youtube() -> None:
    assert platform_login_url("youtube").startswith("https://accounts.google.com/")


def test_resolve_admin_token_prefers_explicit_value(monkeypatch) -> None:
    monkeypatch.setenv("ADMIN_API_TOKEN", "env-token")

    token = resolve_admin_token(" cli-token ")

    assert token == "cli-token"


def test_resolve_admin_token_falls_back_to_env(monkeypatch) -> None:
    monkeypatch.delenv("ADMIN_API_TOKEN", raising=False)
    monkeypatch.setenv("SCAMSCOPE_ADMIN_TOKEN", "fallback-token")

    token = resolve_admin_token("")

    assert token == "fallback-token"


def test_is_facebook_login_page_detects_login_form() -> None:
    html = """
    <html><body>
      <form>
        <input type="password" />
        <div>Log in</div>
        <div>Create new account</div>
      </form>
    </body></html>
    """

    assert is_facebook_login_page(
        final_url="https://www.facebook.com/login/",
        html=html,
        has_search_box=False,
    )


def test_is_facebook_login_page_allows_connected_home_when_search_visible() -> None:
    html = """
    <html><body>
      <div>Log in to another account</div>
      <input type="search" aria-label="Search Facebook" />
    </body></html>
    """

    assert not is_facebook_login_page(
        final_url="https://www.facebook.com/",
        html=html,
        has_search_box=True,
    )


def test_is_platform_login_page_detects_linkedin_login_when_search_missing() -> None:
    html = """
    <html><body>
      <form>
        <input type="password" />
        <div>Sign in to LinkedIn</div>
        <div>Email or phone</div>
      </form>
    </body></html>
    """

    assert is_platform_login_page(
        platform="linkedin",
        final_url="https://www.linkedin.com/login",
        html=html,
        has_success_selector=False,
    )


def test_is_platform_login_page_allows_youtube_home_when_search_visible() -> None:
    html = """
    <html><body>
      <input id="search" />
      <div>Sign in</div>
    </body></html>
    """

    assert not is_platform_login_page(
        platform="youtube",
        final_url="https://www.youtube.com/",
        html=html,
        has_success_selector=True,
    )


def test_extract_platform_status_defaults_unknown() -> None:
    status = extract_platform_status({}, "facebook")

    assert status == {
        "status": "unknown",
        "message": None,
        "last_checked_at": None,
        "last_ok_at": None,
    }


def test_status_has_updated_detects_new_timestamp() -> None:
    assert status_has_updated(
        "2026-03-12T10:00:00",
        {"last_checked_at": "2026-03-12T10:00:01"},
    )


def test_poll_social_auth_status_returns_updated_payload() -> None:
    responses = [
        {"facebook": {"status": "unknown", "message": None, "last_checked_at": None, "last_ok_at": None}},
        {
            "facebook": {
                "status": "valid",
                "message": "ok",
                "last_checked_at": "2026-03-12T10:05:00",
                "last_ok_at": "2026-03-12T10:05:00",
            }
        },
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        return httpx.Response(200, json=responses.pop(0))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        payload = poll_social_auth_status(
            client=client,
            api_base="http://localhost:8000",
            platform="facebook",
            initial_last_checked_at="",
            timeout_s=1.0,
            interval_s=0.0,
        )
    finally:
        client.close()

    assert payload["status"] == "valid"
    assert payload["message"] == "ok"


def test_poll_social_auth_status_times_out_when_timestamp_does_not_change() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        return httpx.Response(
            200,
            json={
                "facebook": {
                    "status": "unknown",
                    "message": None,
                    "last_checked_at": None,
                    "last_ok_at": None,
                }
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(TimeoutError):
            poll_social_auth_status(
                client=client,
                api_base="http://localhost:8000",
                platform="facebook",
                initial_last_checked_at="",
                timeout_s=0.0,
                interval_s=0.0,
            )
    finally:
        client.close()
