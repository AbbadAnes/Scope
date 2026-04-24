from __future__ import annotations

import argparse
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from playwright.sync_api import Playwright, sync_playwright

SUPPORTED_UPLOAD_PLATFORMS = ("x", "facebook", "linkedin", "tiktok", "instagram", "youtube")
SOCIAL_AUTH_VERIFY_PLATFORMS = tuple(platform for platform in SUPPORTED_UPLOAD_PLATFORMS if platform != "x")
ADMIN_TOKEN_ENV_KEYS = ("ADMIN_API_TOKEN", "SCAMSCOPE_ADMIN_TOKEN")
PLATFORM_HOSTS: dict[str, tuple[str, ...]] = {
    "x": ("x.com", "twitter.com"),
    "facebook": ("facebook.com", "fb.com"),
    "linkedin": ("linkedin.com",),
    "tiktok": ("tiktok.com",),
    "instagram": ("instagram.com",),
    "youtube": ("youtube.com", "youtu.be"),
}
FACEBOOK_HOME_URL = "https://www.facebook.com/"
FACEBOOK_LOGIN_MARKERS = (
    "se connecter",
    "mot de passe",
    "log in",
    "password",
    "email or phone",
    "create new account",
    "creer un nouveau compte",
    "creer un compte",
)
FACEBOOK_SEARCHBOX_SELECTORS = (
    'input[aria-label*="Search" i]',
    'input[placeholder*="Search" i]',
    'input[aria-label*="Recherch" i]',
    'input[placeholder*="Recherch" i]',
    'input[type="search"]',
    '[role="search"] input:not([type="hidden"]):not([type="password"])',
)


@dataclass(frozen=True)
class LocalSessionProbe:
    ok: bool
    message: str
    final_url: str


@dataclass(frozen=True)
class PlatformProbeConfig:
    home_url: str
    success_selectors: tuple[str, ...]
    login_markers: tuple[str, ...]
    login_url_markers: tuple[str, ...] = ()


def detect_platform(url: str, output_path: Path) -> str:
    host = urlparse(url).netloc.lower().split(":", 1)[0]
    for platform, suffixes in PLATFORM_HOSTS.items():
        for suffix in suffixes:
            if host == suffix or host.endswith(f".{suffix}"):
                return platform
    filename = output_path.name.lower()
    for platform in SUPPORTED_UPLOAD_PLATFORMS:
        if platform in filename:
            return platform
    return "x"


PLATFORM_LOGIN_URLS: dict[str, str] = {
    "x": "https://x.com/login",
    "facebook": "https://www.facebook.com/accounts/login/",
    "linkedin": "https://www.linkedin.com/login",
    "tiktok": "https://www.tiktok.com/login",
    "instagram": "https://www.instagram.com/accounts/login/",
    "youtube": "https://accounts.google.com/ServiceLogin?service=youtube",
}
PLATFORM_STORAGE_STATE_ENV_KEYS: dict[str, str] = {
    "x": "CRAWLER_X_STORAGE_STATE_PATH",
    "facebook": "CRAWLER_FACEBOOK_STORAGE_STATE_PATH",
    "linkedin": "CRAWLER_LINKEDIN_STORAGE_STATE_PATH",
    "tiktok": "CRAWLER_TIKTOK_STORAGE_STATE_PATH",
    "instagram": "CRAWLER_INSTAGRAM_STORAGE_STATE_PATH",
    "youtube": "CRAWLER_YOUTUBE_STORAGE_STATE_PATH",
}
PLATFORM_PROBE_CONFIGS: dict[str, PlatformProbeConfig] = {
    "x": PlatformProbeConfig(
        home_url="https://x.com/home",
        success_selectors=(
            '[data-testid="SearchBox_Search_Input"]',
            '[data-testid="SideNav_NewTweet_Button"]',
            'a[href="/compose/post"]',
        ),
        login_markers=(
            "sign in to x",
            "log in to x",
            "phone, email, or username",
            "password",
        ),
        login_url_markers=("/login", "/i/flow/login"),
    ),
    "facebook": PlatformProbeConfig(
        home_url=FACEBOOK_HOME_URL,
        success_selectors=FACEBOOK_SEARCHBOX_SELECTORS,
        login_markers=FACEBOOK_LOGIN_MARKERS,
        login_url_markers=("/login", "/checkpoint/", "recover/initiate"),
    ),
    "linkedin": PlatformProbeConfig(
        home_url="https://www.linkedin.com/feed/",
        success_selectors=(
            'input[placeholder*="Search" i]',
            'input[aria-label*="Search" i]',
            'a[href="/feed/"]',
        ),
        login_markers=(
            "sign in to linkedin",
            "linkedin login",
            "email or phone",
            "password",
        ),
        login_url_markers=("/login", "/checkpoint/"),
    ),
    "tiktok": PlatformProbeConfig(
        home_url="https://www.tiktok.com/foryou",
        success_selectors=(
            'input[type="search"]',
            '[data-e2e="search-icon"]',
            'a[href="/foryou"]',
        ),
        login_markers=(
            "log in to tiktok",
            "sign up for tiktok",
            "use phone / email / username",
            "password",
        ),
        login_url_markers=("/login", "/signup"),
    ),
    "instagram": PlatformProbeConfig(
        home_url="https://www.instagram.com/",
        success_selectors=(
            'input[placeholder*="Search" i]',
            'input[aria-label*="Search" i]',
            'a[href="/explore/"]',
        ),
        login_markers=(
            "log in",
            "phone number, username, or email",
            "password",
            "sign up",
        ),
        login_url_markers=("/accounts/login/", "/challenge/"),
    ),
    "youtube": PlatformProbeConfig(
        home_url="https://www.youtube.com/",
        success_selectors=(
            "input#search",
            'button[aria-label*="Search" i]',
            'a[title="Home"]',
        ),
        login_markers=(
            "sign in",
            "to continue to youtube",
            "email or phone",
            "choose an account",
        ),
        login_url_markers=("accounts.google.com", "/signin"),
    ),
}


def platform_login_url(platform: str) -> str:
    return PLATFORM_LOGIN_URLS.get(platform, PLATFORM_LOGIN_URLS["x"])


def build_upload_request(platform: str, storage_state_json: str) -> tuple[str, dict]:
    if platform == "x":
        return "/api/settings/x-auth", {"storage_state_json": storage_state_json}
    if platform in SUPPORTED_UPLOAD_PLATFORMS:
        return "/api/settings/social-auth", {
            "platform": platform,
            "storage_state_json": storage_state_json,
        }
    raise ValueError(f"Unsupported upload platform: {platform}")


def upload_storage_state(
    *,
    api_base: str,
    platform: str,
    output_path: Path,
    timeout_s: float,
) -> str:
    endpoint, payload = build_upload_request(platform, output_path.read_text(encoding="utf-8"))
    base = api_base.rstrip("/")
    with httpx.Client(timeout=timeout_s) as client:
        response = client.post(f"{base}{endpoint}", json=payload)
    if response.status_code >= 400:
        detail = response.text.strip()
        raise RuntimeError(f"upload failed ({response.status_code}): {detail or 'empty response'}")
    return endpoint


def env_examples(platform: str, output_path: Path) -> list[str]:
    env_key = PLATFORM_STORAGE_STATE_ENV_KEYS.get(platform)
    if env_key is None:
        return []
    if platform == "x":
        return [
            "CRAWLER_X_AUTH_ENABLED=true",
            f"{env_key}={output_path}",
        ]
    if env_key:
        return [f"{env_key}={output_path}"]
    return []


def resolve_admin_token(explicit_token: str | None) -> str:
    token = (explicit_token or "").strip()
    if token:
        return token
    for env_key in ADMIN_TOKEN_ENV_KEYS:
        env_value = os.getenv(env_key, "").strip()
        if env_value:
            return env_value
    return ""


def build_admin_headers(admin_token: str) -> dict[str, str]:
    token = admin_token.strip()
    if not token:
        return {}
    return {"X-Admin-Token": token}


def is_platform_login_page(
    *,
    platform: str,
    final_url: str,
    html: str,
    has_success_selector: bool,
) -> bool:
    config = PLATFORM_PROBE_CONFIGS.get(platform)
    if config is None:
        return False
    lowered_url = final_url.lower()
    if platform == "facebook":
        return is_facebook_login_page(
            final_url=final_url,
            html=html,
            has_search_box=has_success_selector,
        )
    if any(marker in lowered_url for marker in config.login_url_markers):
        return True
    if has_success_selector:
        return False
    lowered_html = html.lower()
    marker_hits = sum(1 for marker in config.login_markers if marker in lowered_html)
    has_password_field = 'type="password"' in lowered_html or "password" in lowered_html
    has_form = "<form" in lowered_html
    return marker_hits >= 2 or (marker_hits >= 1 and has_password_field and has_form)


def is_facebook_login_page(*, final_url: str, html: str, has_search_box: bool) -> bool:
    lowered_url = final_url.lower()
    if any(marker in lowered_url for marker in ("/login", "/checkpoint/", "recover/initiate")):
        return True
    if has_search_box:
        return False
    lowered_html = html.lower()
    marker_hits = sum(1 for marker in FACEBOOK_LOGIN_MARKERS if marker in lowered_html)
    has_password_field = 'type="password"' in lowered_html or "mot de passe" in lowered_html
    has_form = "<form" in lowered_html
    return marker_hits >= 2 or (marker_hits >= 1 and has_password_field and has_form)


def extract_platform_status(payload: dict[str, Any], platform: str) -> dict[str, Any]:
    platform_payload = payload.get(platform)
    if isinstance(platform_payload, dict):
        return platform_payload
    return {
        "status": "unknown",
        "message": None,
        "last_checked_at": None,
        "last_ok_at": None,
    }


def status_has_updated(initial_last_checked_at: str | None, current_status: dict[str, Any]) -> bool:
    current_last_checked_at = str(current_status.get("last_checked_at") or "").strip()
    if not current_last_checked_at:
        return False
    return current_last_checked_at != str(initial_last_checked_at or "").strip()


def format_status_summary(platform: str, status_payload: dict[str, Any]) -> str:
    status = str(status_payload.get("status") or "unknown")
    message = str(status_payload.get("message") or "no_message")
    checked = str(status_payload.get("last_checked_at") or "never")
    return f"{platform}: status={status} message={message} last_checked_at={checked}"


def fetch_social_auth_status(
    *,
    client: httpx.Client,
    api_base: str,
    platform: str,
) -> dict[str, Any]:
    response = client.get(f"{api_base.rstrip('/')}/api/settings/social-auth/status")
    if response.status_code >= 400:
        detail = response.text.strip()
        raise RuntimeError(
            f"status fetch failed ({response.status_code}): {detail or 'empty response'}"
        )
    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("status fetch failed: invalid JSON payload")
    return extract_platform_status(payload, platform)


def queue_social_auth_test(
    *,
    client: httpx.Client,
    api_base: str,
    platform: str,
    admin_token: str,
) -> None:
    response = client.post(
        f"{api_base.rstrip('/')}/api/admin/social-auth/test",
        params={"platform": platform},
        headers=build_admin_headers(admin_token),
    )
    if response.status_code >= 400:
        detail = response.text.strip()
        raise RuntimeError(
            f"verification queue failed ({response.status_code}): {detail or 'empty response'}"
        )


def poll_social_auth_status(
    *,
    client: httpx.Client,
    api_base: str,
    platform: str,
    initial_last_checked_at: str | None,
    timeout_s: float,
    interval_s: float,
) -> dict[str, Any]:
    deadline = time.monotonic() + max(0.0, timeout_s)
    while True:
        current_status = fetch_social_auth_status(
            client=client,
            api_base=api_base,
            platform=platform,
        )
        if status_has_updated(initial_last_checked_at, current_status):
            return current_status
        if time.monotonic() >= deadline:
            raise TimeoutError(
                f"verification timed out after {timeout_s:.1f}s for platform={platform}"
            )
        time.sleep(max(0.0, interval_s))


def verify_social_auth_status(
    *,
    api_base: str,
    platform: str,
    admin_token: str,
    request_timeout_s: float,
    poll_timeout_s: float,
    poll_interval_s: float,
) -> dict[str, Any]:
    with httpx.Client(timeout=request_timeout_s) as client:
        initial_status = fetch_social_auth_status(
            client=client,
            api_base=api_base,
            platform=platform,
        )
        queue_social_auth_test(
            client=client,
            api_base=api_base,
            platform=platform,
            admin_token=admin_token,
        )
        return poll_social_auth_status(
            client=client,
            api_base=api_base,
            platform=platform,
            initial_last_checked_at=str(initial_status.get("last_checked_at") or ""),
            timeout_s=poll_timeout_s,
            interval_s=poll_interval_s,
        )


def build_launch_kwargs(*, browser: str, headless: bool, firefox_path: str) -> dict[str, Any]:
    launch_kwargs: dict[str, Any] = {"headless": headless}
    if browser == "firefox" and firefox_path:
        exec_path = Path(firefox_path).expanduser().resolve()
        if not exec_path.exists():
            raise SystemExit(f"Firefox executable not found at: {exec_path}")
        launch_kwargs["executable_path"] = str(exec_path)
    return launch_kwargs


def _has_any_selector(page: Any, selectors: tuple[str, ...]) -> bool:
    for selector in selectors:
        try:
            if page.locator(selector).count() > 0:
                return True
        except Exception:
            continue
    return False


def probe_local_storage_state(
    *,
    playwright: Playwright,
    platform: str,
    browser_name: str,
    firefox_path: str,
    output_path: Path,
) -> LocalSessionProbe | None:
    probe_config = PLATFORM_PROBE_CONFIGS.get(platform)
    if probe_config is None:
        return None
    engine = playwright.firefox if browser_name == "firefox" else playwright.chromium
    browser = engine.launch(**build_launch_kwargs(browser=browser_name, headless=True, firefox_path=firefox_path))
    try:
        context = browser.new_context(storage_state=str(output_path))
        page = context.new_page()
        page.goto(probe_config.home_url, wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
        final_url = page.url
        html = page.content()
        has_success_selector = _has_any_selector(page, probe_config.success_selectors)
        if is_platform_login_page(
            platform=platform,
            final_url=final_url,
            html=html,
            has_success_selector=has_success_selector,
        ):
            return LocalSessionProbe(
                ok=False,
                message=f"Local {platform} probe failed: saved state still opens a login or checkpoint page.",
                final_url=final_url,
            )
        if has_success_selector:
            return LocalSessionProbe(
                ok=True,
                message=f"Local {platform} probe passed: session looks connected and the expected UI is visible.",
                final_url=final_url,
            )
        return LocalSessionProbe(
            ok=True,
            message=f"Local {platform} probe passed: session loaded without obvious login markers.",
            final_url=final_url,
        )
    finally:
        browser.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Save an authenticated social session as Playwright storage state."
    )
    parser.add_argument(
        "--output",
        default="crawler/x_state.json",
        help="Where to write the storage state JSON.",
    )
    parser.add_argument(
        "--url",
        default=platform_login_url("x"),
        help="Login URL to open.",
    )
    parser.add_argument(
        "--platform",
        choices=("auto",) + SUPPORTED_UPLOAD_PLATFORMS,
        default="auto",
        help="Platform to upload after capture. Defaults to auto-detect from URL.",
    )
    parser.add_argument(
        "--api-base",
        default=os.getenv("SCAMSCOPE_API_BASE", "http://localhost:8000"),
        help="API base used for automatic upload after capture.",
    )
    parser.add_argument(
        "--upload-timeout",
        type=float,
        default=15.0,
        help="Timeout in seconds for the automatic upload request.",
    )
    parser.add_argument(
        "--no-upload",
        action="store_true",
        help="Only save the file locally and skip the automatic API upload.",
    )
    parser.add_argument(
        "--admin-token",
        default=os.getenv("ADMIN_API_TOKEN", ""),
        help="Admin API token used for /api/admin verification endpoints.",
    )
    parser.add_argument(
        "--verify-timeout",
        type=float,
        default=90.0,
        help="Timeout in seconds for remote social-auth verification polling.",
    )
    parser.add_argument(
        "--verify-interval",
        type=float,
        default=3.0,
        help="Polling interval in seconds for remote social-auth verification.",
    )
    parser.add_argument(
        "--no-verify",
        action="store_true",
        help="Skip automatic remote verification after upload.",
    )
    parser.add_argument(
        "--no-local-check",
        action="store_true",
        help="Skip the local post-capture session probe.",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run browser headless (not recommended for manual login).",
    )
    parser.add_argument(
        "--browser",
        choices=["firefox", "chromium"],
        default="firefox",
        help="Browser to use for login (default: firefox).",
    )
    parser.add_argument(
        "--firefox-path",
        default="",
        help="Path to system Firefox executable (optional).",
    )
    args = parser.parse_args()

    output_path = Path(args.output).expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    requested_url = (args.url or "").strip() or platform_login_url("x")
    platform = args.platform if args.platform != "auto" else detect_platform(requested_url, output_path)
    login_url = requested_url
    if requested_url == platform_login_url("x") and platform != "x":
        login_url = platform_login_url(platform)
    launch_kwargs = build_launch_kwargs(
        browser=args.browser,
        headless=args.headless,
        firefox_path=args.firefox_path,
    )
    local_probe: LocalSessionProbe | None = None

    with sync_playwright() as p:
        engine = p.firefox if args.browser == "firefox" else p.chromium
        browser = engine.launch(**launch_kwargs)
        context = browser.new_context()
        page = context.new_page()
        page.goto(login_url, wait_until="domcontentloaded")
        print(f"Connecte-toi à {platform} dans la fenêtre ouverte, puis appuie sur Entrée ici.")
        input()
        page.wait_for_timeout(1500)
        context.storage_state(path=str(output_path))
        browser.close()
        if not args.no_local_check:
            local_probe = probe_local_storage_state(
                playwright=p,
                platform=platform,
                browser_name=args.browser,
                firefox_path=args.firefox_path,
                output_path=output_path,
            )

    print(f"Storage state saved to: {output_path}")
    if local_probe is not None:
        print(f"{local_probe.message} final_url={local_probe.final_url}")

    upload_failed = False
    verify_failed = False
    if args.no_upload:
        print("Automatic upload skipped (--no-upload).")
    else:
        try:
            endpoint = upload_storage_state(
                api_base=args.api_base,
                platform=platform,
                output_path=output_path,
                timeout_s=args.upload_timeout,
            )
            print(f"Session uploaded to: {args.api_base.rstrip('/')}{endpoint}")
        except Exception as exc:
            upload_failed = True
            print(f"Automatic upload failed: {exc}")

    if args.no_verify:
        print("Remote verification skipped (--no-verify).")
    elif args.no_upload:
        print("Remote verification skipped because upload was skipped.")
    elif platform not in SOCIAL_AUTH_VERIFY_PLATFORMS:
        print(f"Remote verification skipped for platform={platform}.")
    else:
        admin_token = resolve_admin_token(args.admin_token)
        if not admin_token:
            print("Remote verification skipped: missing ADMIN_API_TOKEN.")
        else:
            try:
                status_payload = verify_social_auth_status(
                    api_base=args.api_base,
                    platform=platform,
                    admin_token=admin_token,
                    request_timeout_s=args.upload_timeout,
                    poll_timeout_s=args.verify_timeout,
                    poll_interval_s=args.verify_interval,
                )
                print(f"Remote verification result: {format_status_summary(platform, status_payload)}")
                verify_failed = str(status_payload.get("status") or "unknown") != "valid"
            except Exception as exc:
                verify_failed = True
                print(f"Remote verification failed: {exc}")

    examples = env_examples(platform, output_path)
    if examples:
        print("Env example:")
        for item in examples:
            print(item)

    if local_probe is not None and not local_probe.ok:
        raise SystemExit(1)
    if upload_failed or verify_failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
