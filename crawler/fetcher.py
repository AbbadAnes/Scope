from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
import threading
import time
from typing import Any, List, Optional
from urllib.parse import parse_qs, unquote_plus, urljoin, urlparse

import httpx

from fetcher_facebook_utils import (
    FacebookSearchTarget,
    _FACEBOOK_SEARCHBOX_SELECTORS,
    _FACEBOOK_TAB_LABELS,
    _FACEBOOK_LOGIN_MARKERS,
    _FACEBOOK_QUERY_TOKEN_RE,
    _FACEBOOK_SEARCH_NOISE_RE,
    _FACEBOOK_TEXT_BLOCK_NOISE_RE,
    _FACEBOOK_ALT_TEXT_RE,
    _FACEBOOK_PROFILE_PATH_RE,
    _FACEBOOK_GIBBERISH_TOKEN_RE,
    _parse_facebook_search_target,
    _should_use_facebook_ui_search,
    _facebook_query_terms,
    _facebook_primary_query_terms,
    _facebook_query_required_matches,
    _facebook_query_score_text,
    _facebook_query_match_count,
    _facebook_text_block_is_useful,
    _looks_like_facebook_publication_url,
    _looks_like_facebook_profile_url,
)
from platforms.facebook_payloads import _looks_like_template_candidate, _looks_like_video_asset
from social import guess_platform
from utils import get_registrable_domain

try:
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
except ImportError:  # pragma: no cover - optional dependency at runtime
    sync_playwright = None
    PlaywrightTimeoutError = Exception


@dataclass
class FetchResult:
    final_url: str
    status_code: int
    content_type: str
    raw_html: Optional[str]
    redirect_chain: List[str]
    fetch_s: float
    rendered: bool
    dom_links: List[str]
    network_json: List[Any]
    screenshot_bytes: Optional[bytes] = None
    auth_used: bool = False
    auth_platform: Optional[str] = None
    page_hints: dict[str, Any] = field(default_factory=dict)
    ocr_region_bytes: List[bytes] = field(default_factory=list)


class FetchError(Exception):
    pass


@dataclass
class BrowserState:
    playwright: Any
    browser: Any
    context: Any | None
    x_context: Any | None
    auth_contexts: dict[str, Any]


class HttpFetcher:
    def __init__(self, config, client_pool) -> None:
        self._config = config
        self._client_pool = client_pool

    def fetch(self, url: str) -> FetchResult:
        start = time.perf_counter()
        client = self._client_pool.get()
        resp = client.get(url, follow_redirects=True)
        content_type = resp.headers.get("content-type", "")
        redirect_chain = [str(h.url) for h in resp.history]
        return FetchResult(
            final_url=str(resp.url),
            status_code=resp.status_code,
            content_type=content_type,
            raw_html=resp.text,
            redirect_chain=redirect_chain,
            fetch_s=time.perf_counter() - start,
            rendered=False,
            dom_links=[],
            network_json=[],
            screenshot_bytes=None,
            auth_used=False,
            auth_platform=None,
        )


class ThreadLocalBrowser:
    def __init__(self, config) -> None:
        self._config = config
        self._local = threading.local()
        self._lock = threading.Lock()
        self._instances: list[BrowserState] = []

    def get(self):
        if sync_playwright is None:
            raise FetchError("playwright_not_installed")
        state = getattr(self._local, "state", None)
        if state is None:
            playwright = sync_playwright().start()
            browser = playwright.chromium.launch(headless=self._config.browser_headless)
            state = BrowserState(
                playwright=playwright,
                browser=browser,
                context=None,
                x_context=None,
                auth_contexts={},
            )
            with self._lock:
                self._instances.append(state)
            self._local.state = state
        return state

    def invalidate_auth_context(self, platform: str) -> None:
        """Close and remove the cached auth context for a platform so it is rebuilt with fresh credentials."""
        with self._lock:
            instances = list(self._instances)
        for state in instances:
            ctx = state.auth_contexts.pop(platform, None)
            if ctx is not None:
                try:
                    ctx.close()
                except Exception:
                    pass

    def close_all(self) -> None:
        with self._lock:
            instances = list(self._instances)
            self._instances.clear()
        for state in instances:
            try:
                if state.context is not None:
                    try:
                        state.context.close()
                    except Exception:
                        pass
                if state.x_context is not None and state.x_context is not state.context:
                    try:
                        state.x_context.close()
                    except Exception:
                        pass
                for context in list(state.auth_contexts.values()):
                    try:
                        if context is not state.context and context is not state.x_context:
                            context.close()
                    except Exception:
                        pass
                try:
                    state.browser.close()
                except Exception:
                    pass
            finally:
                try:
                    state.playwright.stop()
                except Exception:
                    pass


class BrowserFetcher:
    def __init__(self, config, browser_pool: ThreadLocalBrowser) -> None:
        self._config = config
        self._browser_pool = browser_pool

    def fetch(self, url: str) -> FetchResult:
        if sync_playwright is None:
            raise FetchError("playwright_not_installed")
        start = time.perf_counter()
        state = self._browser_pool.get()
        browser = state.browser
        reuse_context = self._config.browser_reuse_context
        context = None
        page = None
        close_context = True
        network_json: list[Any] = []
        total_network_bytes = 0
        screenshot_bytes: bytes | None = None
        page_hints: dict[str, Any] = {}
        ocr_region_bytes: list[bytes] = []
        base_registrable = get_registrable_domain(urlparse(url).netloc)
        max_items = max(0, self._config.browser_network_json_max_items)
        max_bytes = max(0, self._config.browser_network_json_max_bytes)
        allow_registrables = {
            get_registrable_domain(value) for value in self._config.browser_network_allow_registrables
        }
        host = urlparse(url).netloc.lower()
        platform = guess_platform(host)
        wait_until = self._config.browser_wait_until
        if wait_until == "networkidle" and platform in ("facebook", "linkedin", "tiktok", "x"):
            wait_until = "domcontentloaded"

        def resolve_auth_profile(platform_name: str | None) -> dict | None:
            if not platform_name:
                return None
            if platform_name == "x":
                return {
                    "platform": "x",
                    "storage_state_json": self._config.x_storage_state_json,
                    "storage_state_path": self._config.x_storage_state_path,
                    "cookies_json": self._config.x_cookies_json,
                    "cookie_header": self._config.x_cookie_header,
                    "cookie_domains": self._config.x_cookie_domains,
                }
            if platform_name == "facebook":
                return {
                    "platform": "facebook",
                    "storage_state_json": self._config.facebook_storage_state_json,
                    "storage_state_path": self._config.facebook_storage_state_path,
                    "cookies_json": "",
                    "cookie_header": self._config.facebook_cookie_header,
                    "cookie_domains": self._config.facebook_cookie_domains,
                }
            if platform_name == "linkedin":
                return {
                    "platform": "linkedin",
                    "storage_state_json": self._config.linkedin_storage_state_json,
                    "storage_state_path": self._config.linkedin_storage_state_path,
                    "cookies_json": "",
                    "cookie_header": self._config.linkedin_cookie_header,
                    "cookie_domains": self._config.linkedin_cookie_domains,
                }
            if platform_name == "tiktok":
                return {
                    "platform": "tiktok",
                    "storage_state_json": self._config.tiktok_storage_state_json,
                    "storage_state_path": self._config.tiktok_storage_state_path,
                    "cookies_json": "",
                    "cookie_header": self._config.tiktok_cookie_header,
                    "cookie_domains": self._config.tiktok_cookie_domains,
                }
            if platform_name == "instagram":
                return {
                    "platform": "instagram",
                    "storage_state_json": self._config.instagram_storage_state_json,
                    "storage_state_path": self._config.instagram_storage_state_path,
                    "cookies_json": "",
                    "cookie_header": self._config.instagram_cookie_header,
                    "cookie_domains": self._config.instagram_cookie_domains,
                }
            if platform_name == "youtube":
                return {
                    "platform": "youtube",
                    "storage_state_json": self._config.youtube_storage_state_json,
                    "storage_state_path": self._config.youtube_storage_state_path,
                    "cookies_json": "",
                    "cookie_header": self._config.youtube_cookie_header,
                    "cookie_domains": self._config.youtube_cookie_domains,
                }
            return None

        auth_profile = resolve_auth_profile(platform)
        use_auth = False
        auth_key = None
        if auth_profile:
            use_auth = bool(
                auth_profile.get("storage_state_json")
                or auth_profile.get("storage_state_path")
                or auth_profile.get("cookies_json")
                or auth_profile.get("cookie_header")
            )
            auth_key = auth_profile.get("platform")

        def normalize_cookie_domain(value: str) -> str | None:
            if not value:
                return None
            value = value.strip().lower()
            if not value:
                return None
            return value if value.startswith(".") else f".{value}"

        def load_cookie_json(raw: str):
            if not raw:
                return []
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                return []
            if isinstance(data, dict) and isinstance(data.get("cookies"), list):
                data = data["cookies"]
            if not isinstance(data, list):
                return []
            cookies = []
            for item in data:
                if not isinstance(item, dict):
                    continue
                if not item.get("name") or "value" not in item:
                    continue
                cookies.append(item)
            return cookies

        def parse_cookie_header(raw: str, domains: list[str]):
            if not raw:
                return []
            parts = [part.strip() for part in raw.split(";") if part.strip() and "=" in part]
            if not parts:
                return []
            domains = [normalize_cookie_domain(d) for d in domains]
            domains = [d for d in domains if d]
            cookies = []
            for part in parts:
                name, value = part.split("=", 1)
                name = name.strip()
                value = value.strip()
                if not name:
                    continue
                for domain in domains:
                    cookies.append({"name": name, "value": value, "domain": domain, "path": "/"})
            return cookies

        def build_context(*, cache_context: bool) -> Any:
            target_context = browser.new_context(
                user_agent=self._config.user_agent,
                viewport={"width": 1280, "height": 720},
                storage_state=resolve_storage_state(auth_profile),
            )
            if self._config.browser_block_media:
                allow_facebook_media = platform == "facebook" and self._config.ocr_enabled
                target_context.route(
                    "**/*",
                    lambda route: route.abort()
                    if route.request.resource_type in ("image", "media")
                    and not allow_facebook_media
                    else route.abort()
                    if route.request.resource_type == "font"
                    else route.continue_(),
                )
            if use_auth:
                cookies = []
                cookies_json = auth_profile.get("cookies_json") if auth_profile else ""
                cookie_header = auth_profile.get("cookie_header") if auth_profile else ""
                cookie_domains = auth_profile.get("cookie_domains") if auth_profile else []
                cookies.extend(load_cookie_json(cookies_json))
                cookies.extend(parse_cookie_header(cookie_header, cookie_domains or []))
                if cookies:
                    try:
                        target_context.add_cookies(cookies)
                    except Exception:
                        pass
            if cache_context and reuse_context:
                if use_auth and auth_key:
                    state.auth_contexts[auth_key] = target_context
                else:
                    state.context = target_context
            return target_context

        def reset_cached_auth_context() -> None:
            if not (reuse_context and use_auth and auth_key):
                return
            cached = state.auth_contexts.pop(auth_key, None)
            if cached is not None:
                try:
                    cached.close()
                except Exception:
                    pass

        def build_page(target_context) -> Any:
            target_page = target_context.new_page()
            if self._config.browser_capture_network_json and max_items > 0:
                target_page.on("response", handle_response)
            target_page.set_default_timeout(self._config.browser_timeout_s * 1000)
            return target_page

        def warm_facebook_auth_context(target_context) -> None:
            if platform != "facebook" or not use_auth:
                return
            warm_page = None
            try:
                warm_page = target_context.new_page()
                warm_page.set_default_timeout(self._config.browser_timeout_s * 1000)
                warm_page.goto(
                    "https://www.facebook.com/",
                    wait_until="domcontentloaded",
                    timeout=self._config.browser_timeout_s * 1000,
                )
                try:
                    warm_page.wait_for_load_state("networkidle", timeout=self._config.browser_timeout_s * 1000)
                except PlaywrightTimeoutError:
                    pass
            except Exception:
                return
            finally:
                if warm_page is not None:
                    try:
                        warm_page.close()
                    except Exception:
                        pass

        def wait_page_settle(target_page) -> None:
            try:
                target_page.wait_for_load_state("networkidle", timeout=self._config.browser_timeout_s * 1000)
            except PlaywrightTimeoutError:
                pass

        def looks_like_facebook_login_page(target_page) -> bool:
            if platform != "facebook":
                return False
            try:
                snapshot = target_page.evaluate(
                    """
                    () => {
                      const text = (document.body && document.body.innerText ? document.body.innerText : "")
                        .toLowerCase()
                        .slice(0, 4000);
                      const hasPassword = !!document.querySelector('input[type="password"]');
                      const hasLoginForm = !!document.querySelector('form[action*="login"], #login_form, button[name="login"]');
                      return { text, hasPassword, hasLoginForm };
                    }
                    """
                )
            except Exception:
                return False
            if not isinstance(snapshot, dict):
                return False
            if snapshot.get("hasPassword") or snapshot.get("hasLoginForm"):
                return True
            body_text = str(snapshot.get("text") or "")
            return any(marker in body_text for marker in _FACEBOOK_LOGIN_MARKERS)

        def fill_facebook_search_box(target_page, query: str) -> bool:
            for selector in _FACEBOOK_SEARCHBOX_SELECTORS:
                try:
                    locator = target_page.locator(selector).first
                    if locator.count() < 1:
                        continue
                    if not locator.is_visible():
                        continue
                    locator.click(timeout=self._config.browser_timeout_s * 1000)
                    locator.fill("", timeout=self._config.browser_timeout_s * 1000)
                    locator.fill(query, timeout=self._config.browser_timeout_s * 1000)
                    return True
                except Exception:
                    continue
            try:
                return bool(
                    target_page.evaluate(
                        """
                        (query) => {
                          const keywords = ["search", "recherch"];
                          const candidates = Array.from(document.querySelectorAll("input, textarea"))
                            .filter((el) => {
                              if (!(el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement)) {
                                return false;
                              }
                              if (el.disabled || el.readOnly) {
                                return false;
                              }
                              const type = (el.getAttribute("type") || "").toLowerCase();
                              if (["hidden", "password", "checkbox", "radio", "submit", "button"].includes(type)) {
                                return false;
                              }
                              const rect = el.getBoundingClientRect();
                              return rect.width >= 120 && rect.height >= 20;
                            })
                            .map((el) => {
                              const type = (el.getAttribute("type") || "").toLowerCase();
                              const label = `${el.getAttribute("aria-label") || ""} ${el.getAttribute("placeholder") || ""}`.toLowerCase();
                              let score = 0;
                              if (keywords.some((token) => label.includes(token))) score += 20;
                              if (type === "search") score += 10;
                              if (type === "text") score += 4;
                              return [score, el];
                            })
                            .sort((a, b) => b[0] - a[0]);
                          const target = candidates.length ? candidates[0][1] : null;
                          if (!target) return false;
                          target.focus();
                          const proto = target instanceof HTMLTextAreaElement
                            ? HTMLTextAreaElement.prototype
                            : HTMLInputElement.prototype;
                          const descriptor = Object.getOwnPropertyDescriptor(proto, "value");
                          if (!descriptor || !descriptor.set) return false;
                          descriptor.set.call(target, "");
                          target.dispatchEvent(new Event("input", { bubbles: true }));
                          descriptor.set.call(target, query);
                          target.dispatchEvent(new Event("input", { bubbles: true }));
                          target.dispatchEvent(new Event("change", { bubbles: true }));
                          return true;
                        }
                        """,
                        query,
                    )
                )
            except Exception:
                return False

        def submit_facebook_search(target_page) -> Any | None:
            response = None
            try:
                with target_page.expect_navigation(
                    wait_until="domcontentloaded",
                    timeout=self._config.browser_timeout_s * 1000,
                ) as nav_info:
                    target_page.keyboard.press("Enter")
                response = nav_info.value
            except Exception:
                try:
                    target_page.keyboard.press("Enter")
                except Exception:
                    return None
            try:
                target_page.wait_for_url("**/search/**", timeout=self._config.browser_timeout_s * 1000)
            except Exception:
                pass
            wait_page_settle(target_page)
            return response

        def click_facebook_search_surface(target_page, surface: str) -> Any | None:
            if surface not in ("posts", "videos"):
                return None
            href_fragment = f"/search/{surface}"
            selectors = [
                f'a[href*="{href_fragment}"]',
                f'[role="tab"][href*="{href_fragment}"]',
            ]
            for selector in selectors:
                try:
                    locator = target_page.locator(selector).first
                    if locator.count() < 1:
                        continue
                    response = None
                    try:
                        with target_page.expect_navigation(
                            wait_until="domcontentloaded",
                            timeout=self._config.browser_timeout_s * 1000,
                        ) as nav_info:
                            locator.click(timeout=self._config.browser_timeout_s * 1000)
                        response = nav_info.value
                    except Exception:
                        locator.click(timeout=self._config.browser_timeout_s * 1000)
                    try:
                        target_page.wait_for_url(f"**/search/{surface}**", timeout=self._config.browser_timeout_s * 1000)
                    except Exception:
                        pass
                    wait_page_settle(target_page)
                    return response
                except Exception:
                    continue
            label_pattern = _FACEBOOK_TAB_LABELS.get(surface)
            if label_pattern is None:
                return None
            for role_name in ("link", "tab"):
                try:
                    locator = target_page.get_by_role(role_name, name=label_pattern).first
                    if locator.count() < 1:
                        continue
                    response = None
                    try:
                        with target_page.expect_navigation(
                            wait_until="domcontentloaded",
                            timeout=self._config.browser_timeout_s * 1000,
                        ) as nav_info:
                            locator.click(timeout=self._config.browser_timeout_s * 1000)
                        response = nav_info.value
                    except Exception:
                        locator.click(timeout=self._config.browser_timeout_s * 1000)
                    wait_page_settle(target_page)
                    return response
                except Exception:
                    continue
            return None

        def should_retry_facebook_ui_search(target_page, target_response, target_url: str) -> bool:
            if not _should_use_facebook_ui_search(platform, use_auth, target_url):
                return False
            if target_response is None:
                return True
            if looks_like_facebook_login_page(target_page):
                return True
            try:
                target_status = int(getattr(target_response, "status", 0) or 0)
            except (ValueError, TypeError):
                target_status = 0
            if target_status == 404:
                return True
            page_url = str(getattr(target_page, "url", "") or "")
            try:
                parsed = urlparse(page_url)
            except ValueError:
                return False
            path = (parsed.path or "").rstrip("/") or "/"
            if path.startswith("/search/"):
                return False
            return path == "/"

        def expand_facebook_see_more(target_page) -> None:
            """Click 'Voir plus' / 'See more' / 'En voir plus' buttons to reveal full text."""
            if platform != "facebook":
                return
            try:
                target_page.evaluate(
                    """
                    () => {
                      const labels = ['voir plus', 'see more', 'en voir plus', 'en savoir plus'];
                      const clicked = new WeakSet();
                      const tryClick = (node) => {
                        if (!node || clicked.has(node)) return;
                        const role = (node.getAttribute('role') || '').toLowerCase();
                        const tag = node.tagName.toLowerCase();
                        if (role !== 'button' && tag !== 'a' && tag !== 'button') return;
                        const text = (node.innerText || node.textContent || '').toLowerCase().trim();
                        if (!labels.some(l => text === l || text.startsWith(l))) return;
                        clicked.add(node);
                        try { node.click(); } catch(e) {}
                      };
                      // All elements with role="button" or tag button/a inside post areas.
                      document.querySelectorAll(
                        '[role="main"] [role="button"], [role="dialog"] [role="button"],' +
                        '[role="main"] a, [role="main"] button,' +
                        '[role="dialog"] a, [role="dialog"] button'
                      ).forEach(tryClick);
                    }
                    """
                )
            except Exception:
                pass
            # Give React time to re-render the expanded content.
            try:
                target_page.wait_for_timeout(800)
            except Exception:
                pass

        def collect_facebook_text_blocks(target_page, *, limit: int = 18) -> list[str]:
            if platform != "facebook":
                return []
            expand_facebook_see_more(target_page)
            try:
                values = target_page.evaluate(
                    """
                    (limit) => {
                      const clean = (value) => (value || "").replace(/\\s+/g, " ").trim();
                      const altTextRe = /^(?:peut[- ]\\xeatre|pourrait \\xeatre|may be|might be)\\s+(?:une?|an?)\\s+(?:image|photo|vid[e\\xe9]o|picture)\\s+(?:de|of)\\b/i;
                      const isReelOrVideo = /\\/(reel|videos?|watch)\\b/i.test(location.pathname);
                      const main = document.querySelector('[role="main"]');
                      const isPermalinkUrl = /\\/permalink\\.php\\b/i.test(location.pathname);
                      // Pick the best dialog to use as focal scope:
                      //   1. Prefer a dialog that has [role="article"] inside (post modal / group post).
                      //   2. Then a dialog that does not look like a system panel (Notifications, etc.).
                      //   3. Fall back to the first dialog found.
                      // This covers: group posts (article inside dialog), /posts/ URLs shown as modals,
                      // and permalink.php pages where the post dialog has no article but the
                      // Notifications panel must be skipped.
                      const dialog = (() => {
                        const all = Array.from(document.querySelectorAll('[role="dialog"]'));
                        if (!all.length) return null;
                        const withArticle = all.find(d => d.querySelector('[role="article"]'));
                        if (withArticle) return withArticle;
                        const nonSystem = all.find(d => {
                          const lbl = (d.getAttribute('aria-label') || '').toLowerCase();
                          return !lbl.includes('notification') && !lbl.includes('notif');
                        });
                        return nonSystem || all[0];
                      })();
                      const focalScope = (dialog && (dialog.querySelector('[role="article"]') || isPermalinkUrl))
                        ? dialog
                        : (main || document);
                      const scope = main || document;
                      // On Facebook watch (/watch?v=…) pages every [role="article"] is a
                      // comment card — the actual post caption lives outside any article.
                      // On /posts/ and permalink.php pages shown as dialogs, the post body is
                      // often OUTSIDE any [role="article"] while comments ARE wrapped in articles.
                      // Detect this by checking whether the first [dir="auto"] text node in the
                      // focalScope is inside an article: if yes, that article IS the post and its
                      // nested articles are comments; if no, all articles are comments.
                      const isWatchPage = /\\/watch\\b/i.test(location.pathname)
                        || (/[?&]v=/.test(location.search) && !/\\/reel\\//.test(location.pathname));
                      const mainArticle = (() => {
                        if (isWatchPage) return null;
                        const firstDir = focalScope.querySelector('[dir="auto"]');
                        if (firstDir && firstDir.closest('[role="article"]')) {
                          // Post body is inside an article — that article is the post container.
                          return focalScope.querySelector('[role="article"]');
                        }
                        // Post body is outside any article (all articles are comments).
                        return null;
                      })();
                      const articleScope = mainArticle || focalScope;
                      const S = (sel) => Array.from(articleScope.querySelectorAll(sel));
                      const out = [];
                      const seen = new Set();
                      const noiseWordsRe = /^(?:voir la traduction|see translation|voir l['']original|notez cette traduction|rate this translation|trouver (?:vos|des) amis?(?:\\(e\\)s)?|find friends?|facebook|rechercher sur facebook|search on facebook|en savoir plus|learn more|en voir plus|j['']aime|notifications?|non lu|nouveau|voir tout|photos?|suivre|plus t[oô]t|earlier|s['']abonner|actualiser la page|refresh the page|vid[eé]os? enregistr[eé]es?|saved videos?|en direct|go live|parcourir|browse|vue d['']ensemble|plus pertinents?|most relevant|voir les notifications.*|see previous notifications|suivi\(e\)s|suivis|suivies|voir (?:les? )?\d+ r[eé]ponses?|voir (?:les? )?\d+ commentaires?|voir (?:les? )?\d+ r[eé]actions?|view \d+ repl\w*|view \d+ comment\w*|publication de .+|commenter|partager|share|envoyer un message|send message|.+ a r[eé]pondu\b.*|aucun commentaire.*|[eé]crivez le premier commentaire.*|[\d,.\s]+k?\s*(?:commentaires?|comments?|partages?|shares?|r[eé]actions?|reactions?)|photos? de la publication.*)$/i;
                      const postSelectors = [
                        '[data-ad-preview="message"]',
                        '[data-ad-comet-preview="message"]',
                        '[dir="auto"]',
                        'h1',
                        'h2',
                      ];
                      const nodes = [];
                      for (const sel of postSelectors) {
                        for (const node of S(sel)) nodes.push(node);
                      }
                      // Reel/video: caption may render outside the dialog in a full-screen
                      // player — add targeted fallbacks.
                      if (isReelOrVideo) {
                        for (const sel of [
                          '[role="dialog"] [dir="auto"]',
                          '[role="article"] [dir="auto"]',
                          'h1[dir="auto"]',
                          'span[dir="auto"]',
                          'div[data-ad-comet-preview="message"]',
                          'div[data-ad-preview="message"]',
                        ]) {
                          for (const node of document.querySelectorAll(sel)) nodes.push(node);
                        }
                      }
                      // 1. Drop off-screen / zero-size nodes — Facebook sometimes renders
                      //    a hidden SSR duplicate of the post that produces identical text.
                      // 2. Deduplicate ancestor/descendant pairs: keep only leaf-level nodes.
                      //    When both a parent div[dir="auto"] and its child span[dir="auto"]
                      //    are collected, the parent's innerText includes the child's text,
                      //    causing the same content to appear multiple times.
                      const visibleNodes = nodes.filter(n => {
                        const r = n.getBoundingClientRect();
                        return r.width > 0 || r.height > 0;
                      });
                      const nodeSet = new Set(visibleNodes);
                      const leafNodes = visibleNodes.filter(n => {
                        for (const other of nodeSet) {
                          if (other !== n && n.contains(other)) return false;
                        }
                        return true;
                      });
                      // Find the comment input box — this marks the boundary between the
                      // post content and the comment section.  Any text node that appears
                      // AFTER this element in document order is a comment and should be skipped.
                      // We search in mainArticle when available, falling back to focalScope.
                      const commentBoxSelectors = [
                        '[aria-label*="omment" i]',
                        '[aria-placeholder*="omment" i]',
                        '[placeholder*="omment" i]',
                        '[aria-label*="ommentaire" i]',
                        '[aria-placeholder*="ommentaire" i]',
                        '[placeholder*="ommentaire" i]',
                      ];
                      let commentBoundary = null;
                      const cbScope = mainArticle || focalScope;
                      for (const sel of commentBoxSelectors) {
                        commentBoundary = cbScope.querySelector(sel);
                        if (commentBoundary) break;
                      }
                      // Only use commentBoundary if it appears AFTER the first content node.
                      // On some pages (e.g. permalink.php) Facebook places the comment input
                      // BEFORE the post body in DOM order — using it as a boundary there would
                      // incorrectly filter out the post content.
                      let useCommentBoundary = false;
                      if (commentBoundary) {
                        const firstContent = articleScope.querySelector(
                          '[dir="auto"], [data-ad-preview="message"], [data-ad-comet-preview="message"]'
                        );
                        if (firstContent) {
                          const pos = firstContent.compareDocumentPosition(commentBoundary);
                          useCommentBoundary = !!(pos & Node.DOCUMENT_POSITION_FOLLOWING);
                        } else {
                          useCommentBoundary = !!mainArticle;
                        }
                      }
                      for (const node of leafNodes) {
                        // On watch pages all [role="article"] elements are comment cards —
                        // any node inside one is comment content, not post content.
                        if (isWatchPage && node.closest('[role="article"]')) continue;
                        // On regular post pages: skip nodes inside a nested [role="article"]
                        // (those are comment threads), but allow the outermost post article.
                        if (mainArticle) {
                          const closestArticle = node.closest('[role="article"]');
                          if (closestArticle && closestArticle !== mainArticle) continue;
                        }
                        // Skip text nodes that appear after the comment input boundary.
                        // Node.DOCUMENT_POSITION_FOLLOWING (4) means commentBoundary is after node.
                        if (useCommentBoundary) {
                          const pos = node.compareDocumentPosition(commentBoundary);
                          if (!(pos & Node.DOCUMENT_POSITION_FOLLOWING)) continue;
                        }
                        // When mainArticle is null, all [role="article"] elements are comment
                        // cards — skip any node nested inside one.
                        if (!isWatchPage && !mainArticle && node.closest('[role="article"]')) continue;
                        const text = clean(
                          node.innerText
                          || node.textContent
                          || node.getAttribute('alt')
                          || node.getAttribute('aria-label')
                          || ''
                        );
                        if (!text || text.length < 8) continue;
                        const lower = text.toLowerCase();
                        if (noiseWordsRe.test(lower)) continue;
                        if (altTextRe.test(text)) continue;
                        if (seen.has(lower)) continue;
                        seen.add(lower);
                        out.push(text);
                        if (out.length >= limit) break;
                      }
                      return out;
                    }
                    """,
                    limit,
                )
            except Exception:
                return []
            output: list[str] = []
            seen: set[str] = set()
            for value in values:
                if not isinstance(value, str):
                    continue
                cleaned = " ".join(value.split()).strip()
                if not _facebook_text_block_is_useful(cleaned):
                    continue
                key = cleaned.lower()
                if key in seen:
                    continue
                seen.add(key)
                output.append(cleaned)
            return output

        def collect_facebook_search_candidates(
            target_page,
            *,
            query_terms: set[str],
            primary_terms: list[str],
            min_match_count: int,
            limit: int = 18,
        ) -> list[dict[str, Any]]:
            if platform != "facebook" or not query_terms:
                return []
            try:
                payload = target_page.evaluate(
                    """
                    ({ limit, queryTerms, primaryTerms, minMatchCount }) => {
                      const clean = (value) => (value || "").replace(/\\s+/g, " ").trim();
                      const noiseRe = /(voir la traduction|people|personnes|amis|photos|videos|vidéos|comment|j'aime|like|suivre|follow|notifications?|groups\\/discover|watch\\/hashtag|\\/hashtag\\/)/i;
                      const genericFacebookRe = /^facebook(?:\\s+facebook){3,}$/i;
                      const cardSelector = '[role="article"], [aria-posinset], [role="feed"] > div, [data-pagelet], [role="main"] > div';
                      const candidates = [];
                      const seen = new Set();
                      let nextId = 0;
                      let nextCardId = 0;
                      const matchCount = (...values) => {
                        if (!Array.isArray(primaryTerms) || primaryTerms.length === 0) return 0;
                        const joined = clean(values.filter(Boolean).join(' ')).toLowerCase();
                        if (!joined) return 0;
                        const compact = joined.replace(/[^a-z0-9]+/g, '');
                        let matched = 0;
                        for (const term of primaryTerms) {
                          if (!term) continue;
                          if (compact.includes(term) || joined.includes(term)) matched += 1;
                        }
                        return matched;
                      };
                      const scoreText = (text) => {
                        const lower = clean(text).toLowerCase();
                        if (!lower) return 0;
                        const compact = lower.replace(/[^a-z0-9]+/g, "");
                        let score = 0;
                        for (const term of queryTerms) {
                          if (!term) continue;
                          if (compact.includes(term)) score += 4;
                          else if (lower.includes(term)) score += 2;
                        }
                        if (noiseRe.test(lower)) score -= 2;
                        return score;
                      };
                      const blocks = Array.from(
                        document.querySelectorAll(
                          '[role="main"] [data-ad-preview="message"], [role="main"] [data-ad-comet-preview="message"], [role="main"] [dir="auto"]'
                        )
                      );
                      // Resolve Facebook l.php redirect URLs (e.g. l.facebook.com/l.php?u=...)
                      // before classification. The raw href has the target URL-encoded so
                      // patterns like /reel/ appear as %2Freel%2F and are not detected.
                      const resolveLphp = (href) => {
                        const val = clean(href);
                        if (!val) return val;
                        const m = val.match(/[?&]u=([^&"'\\s<>]+)/i);
                        if (!m) return val;
                        try { return decodeURIComponent(m[1]); } catch (e) { return val; }
                      };
                      const publicationLike = (href) => {
                        const value = resolveLphp(clean(href));
                        if (!value) return false;
                        if (/\\/watch\\/hashtag\\//i.test(value) || /\\/hashtag\\//i.test(value)) return false;
                        return /\\/posts\\/|\\/reel\\/|story_fbid=|\\/watch(?:\\/|[?#]|$)|\\/videos\\/|\\/permalink\\/|\\/share\\//i.test(value);
                      };
                      const hashtagLike = (href) => {
                        const value = clean(href);
                        if (!value) return false;
                        return /\\/watch\\/hashtag\\//i.test(value) || /\\/hashtag\\//i.test(value);
                      };
                      const navigationLike = (href) => {
                        const value = clean(href);
                        if (!value) return false;
                        return /\\/notifications|\\/friends|\\/groups|login_alerts|group_recommendation/i.test(value);
                      };
                      const profileLike = (href) => {
                        const value = clean(href);
                        if (!value || publicationLike(value)) return false;
                        return /facebook\\.com\\/(?!search\\/|groups\\/|watch\\/|reel\\/|videos\\/|stories\\/|story\\.php|permalink\\.php|photo\\.php)([^/?#]+)($|[?#/])/i.test(value);
                      };
                      const ensureCardId = (node) => {
                        if (!node || !node.setAttribute) return '';
                        let id = node.getAttribute('data-codex-fb-card');
                        if (!id) {
                          id = `codex-fb-card-${nextCardId++}`;
                          node.setAttribute('data-codex-fb-card', id);
                        }
                        return id;
                      };
                      const findCardRoot = (node) => {
                        if (!node) return null;
                        if (node.closest) {
                          const closest = node.closest(cardSelector);
                          if (closest) return closest;
                        }
                        let current = node.parentElement;
                        for (let depth = 0; current && depth < 6; depth += 1) {
                          const rect = current.getBoundingClientRect();
                          if (rect.width >= 180 && rect.height >= 80) return current;
                          current = current.parentElement;
                        }
                        return node.parentElement || node;
                      };
                      const pickClickable = (node) => {
                        const cardRoot = findCardRoot(node);
                        const visited = new Set();
                        const candidates = [];
                        const queue = [];
                        let current = node;
                        for (let depth = 0; current && depth < 6; depth += 1) {
                          queue.push(current);
                          current = current.parentElement;
                        }
                        if (cardRoot) queue.push(cardRoot);
                        for (const scope of queue) {
                          if (!scope) continue;
                          const clickables = [];
                          if (scope.matches && scope.matches('a, [role="link"], [role="button"], [tabindex="0"]')) {
                            clickables.push(scope);
                          }
                          if (scope.querySelectorAll) {
                            for (const child of scope.querySelectorAll('a, [role="link"], [role="button"], [tabindex="0"]')) {
                              clickables.push(child);
                            }
                          }
                          for (const clickable of clickables) {
                            if (!clickable || visited.has(clickable)) continue;
                            visited.add(clickable);
                            const hrefRaw = clickable.getAttribute('href') || clickable.getAttribute('data-href') || clickable.getAttribute('data-uri') || clickable.getAttribute('data-lynx-uri') || '';
                            // Resolve l.php redirects so publication detection works on the real URL
                            const href = resolveLphp(hrefRaw);
                            const aria = clean(clickable.getAttribute('aria-label') || '');
                            const clickableText = clean(clickable.innerText || clickable.textContent || '');
                            const rect = clickable.getBoundingClientRect();
                            if (rect.width < 18 || rect.height < 14) continue;
                            const isPublication = publicationLike(href);
                            const isHashtag = hashtagLike(href);
                            const isNavigation = navigationLike(href);
                            const isProfile = profileLike(href);
                            let signal = scoreText(href) + scoreText(aria) + scoreText(clickableText) + (isPublication ? 8 : 0) - (isProfile ? 10 : 0) - (isHashtag ? 14 : 0) - (isNavigation ? 16 : 0);
                            if (!href && rect.width >= 120 && rect.height >= 40) {
                              signal += 4;
                            }
                            if (scope === cardRoot && rect.width >= 220 && rect.height >= 120) {
                              signal += 3;
                            }
                            if (genericFacebookRe.test(clickableText) || genericFacebookRe.test(aria)) {
                              signal -= 12;
                            }
                            if (signal <= 0) continue;
                            candidates.push({
                              clickable,
                              href,
                              aria,
                              clickableText,
                              signal,
                              area: rect.width * rect.height,
                              kind: isPublication ? 'publication' : isHashtag ? 'hashtag' : isNavigation ? 'navigation' : isProfile ? 'profile' : 'generic',
                            });
                          }
                        }
                        if (cardRoot) {
                          const rect = cardRoot.getBoundingClientRect();
                          if (rect.width >= 220 && rect.height >= 120) {
                            candidates.push({
                              clickable: cardRoot,
                              href: '',
                              aria: '',
                              clickableText: clean(cardRoot.innerText || cardRoot.textContent || ''),
                              signal: 2,
                              area: rect.width * rect.height,
                              kind: 'card',
                            });
                          }
                        }
                        candidates.sort((a, b) => b.signal - a.signal || b.area - a.area);
                        const picked = candidates.length ? candidates[0] : null;
                        return picked ? { ...picked, cardRoot } : null;
                      };
                      for (const node of blocks) {
                        const text = clean(node.innerText || node.textContent || "");
                        if (!text || text.length < 14) continue;
                        const score = scoreText(text);
                        if (score <= 0) continue;
                        const picked = pickClickable(node);
                        if (!picked) continue;
                        const clickable = picked.clickable;
                        const container = picked.cardRoot || node.closest('[role="feed"] > div, [role="main"] [data-ad-preview], [role="main"] > div, [role="main"]');
                        const containerText = clean(container && container.innerText ? container.innerText : text).slice(0, 640);
                        if (genericFacebookRe.test(containerText)) continue;
                        const href = picked.href;
                        const aria = picked.aria;
                        const localMatchCount = matchCount(
                          text,
                          containerText,
                          aria,
                          picked.clickableText,
                          href,
                        );
                        if (minMatchCount > 0 && localMatchCount < minMatchCount) continue;
                        const cardId = ensureCardId(container || clickable);
                        const key = `${href}|${containerText.slice(0, 120)}|${aria}`;
                        if (seen.has(key)) continue;
                        seen.add(key);
                        const id = `codex-fb-${nextId++}`;
                        clickable.setAttribute('data-codex-fb-candidate', id);
                        candidates.push({
                          id,
                          href,
                          text: text.slice(0, 240),
                          aria: aria.slice(0, 160),
                          context: containerText,
                          kind: picked.kind || '',
                          card_id: cardId,
                          match_count: localMatchCount,
                          score: score + scoreText(containerText) + scoreText(aria) + scoreText(href) + picked.signal + (localMatchCount * 12),
                        });
                        if (candidates.length >= limit) break;
                      }
                      // Fallback: scan all article cards for direct publication links (e.g. reels
                      // whose caption is not rendered in the DOM). This ensures reel/video cards
                      // that have no visible [dir="auto"] text blocks still get discovered.
                      const articleCards = Array.from(document.querySelectorAll('[role="article"], [aria-posinset]'));
                      for (const card of articleCards) {
                        if (candidates.length >= limit * 2) break;
                        let bestLink = null;
                        let bestArea = 0;
                        for (const link of card.querySelectorAll('a[href]')) {
                          const href = resolveLphp(link.getAttribute('href') || '');
                          if (!publicationLike(href) || hashtagLike(href) || navigationLike(href)) continue;
                          const rect = link.getBoundingClientRect();
                          const area = rect.width * rect.height;
                          if (area > bestArea) { bestArea = area; bestLink = link; }
                        }
                        if (!bestLink) continue;
                        const fallbackHref = resolveLphp(bestLink.getAttribute('href') || '');
                        const fallbackKey = `${fallbackHref}|`;
                        if (seen.has(fallbackKey)) continue;
                        seen.add(fallbackKey);
                        const cardText = clean(card.innerText || card.textContent || '').slice(0, 640);
                        const localMatchCountFb = matchCount(cardText, fallbackHref);
                        const scoreFb = scoreText(cardText) + scoreText(fallbackHref) + 4;
                        const cardIdFb = ensureCardId(card);
                        const idFb = `codex-fb-${nextId++}`;
                        bestLink.setAttribute('data-codex-fb-candidate', idFb);
                        candidates.push({
                          id: idFb,
                          href: fallbackHref,
                          text: cardText.slice(0, 240),
                          aria: '',
                          context: cardText,
                          kind: 'publication',
                          card_id: cardIdFb,
                          match_count: localMatchCountFb,
                          score: scoreFb + (localMatchCountFb * 12),
                        });
                      }
                      candidates.sort((a, b) => b.score - a.score || b.context.length - a.context.length);
                      return candidates.slice(0, limit);
                    }
                    """,
                    {
                        "limit": limit,
                        "queryTerms": sorted(query_terms),
                        "primaryTerms": primary_terms,
                        "minMatchCount": int(min_match_count or 0),
                    },
                )
            except Exception:
                return []
            if not isinstance(payload, list):
                return []
            output: list[dict[str, Any]] = []
            for index, item in enumerate(payload):
                if not isinstance(item, dict):
                    continue
                record = {
                    "ordinal": index,
                    "id": str(item.get("id") or ""),
                    "href": str(item.get("href") or ""),
                    "text": str(item.get("text") or ""),
                    "aria": str(item.get("aria") or ""),
                    "context": str(item.get("context") or ""),
                    "kind": str(item.get("kind") or ""),
                    "card_id": str(item.get("card_id") or ""),
                    "match_count": int(item.get("match_count") or 0),
                    "score": int(item.get("score") or 0),
                }
                if record["score"] <= 0:
                    continue
                if record["kind"] in {"hashtag", "navigation"}:
                    continue
                output.append(record)
            return output

        def collect_facebook_media_hints(
            target_page,
            *,
            query_terms: set[str],
            limit_images: int = 10,
            limit_videos: int = 4,
            limit_text: int = 10,
        ) -> dict[str, Any]:
            if platform != "facebook":
                return {}
            try:
                payload = target_page.evaluate(
                    """
                    ({ limitImages, limitVideos, limitText, queryTerms }) => {
                      const clean = (value) => (value || "").replace(/\\s+/g, " ").trim();
                      const noiseRe = /(voir la traduction|commentaires?|comments?|partages?|shares?|commenter|partager|envoyer un message|rechercher sur facebook|nous rencontrons des problèmes pour lire cette vidéo)/i;
                      const scoreText = (text) => {
                        const lower = clean(text).toLowerCase();
                        if (!lower) return 0;
                        const compact = lower.replace(/[^a-z0-9]+/g, "");
                        let score = 0;
                        for (const term of queryTerms) {
                          if (!term) continue;
                          if (compact.includes(term)) score += 4;
                          else if (lower.includes(term)) score += 2;
                        }
                        if (noiseRe.test(lower)) score -= 3;
                        return score;
                      };
                      const media = { images: [], videos: [], textBlocks: [] };
                      const seenImages = new Set();
                      const seenVideos = new Set();
                      const seenText = new Set();
                      const addText = (value) => {
                        const text = clean(value);
                        if (!text || text.length < 8) return;
                        if (noiseRe.test(text)) return;
                        const key = text.toLowerCase();
                        if (seenText.has(key)) return;
                        seenText.add(key);
                        media.textBlocks.push(text);
                      };
                      const resolveContext = (node) => {
                        let best = '';
                        let current = node;
                        for (let depth = 0; current && depth < 5; depth += 1) {
                          const rect = current.getBoundingClientRect();
                          const text = clean(current.innerText || current.textContent || current.getAttribute('aria-label') || '');
                          if (rect.width >= 140 && rect.height >= 60 && text.length > best.length) {
                            best = text.slice(0, 640);
                          }
                          current = current.parentElement;
                        }
                        return best;
                      };
                      const addMedia = (bucket, url, node, bonus = 0) => {
                        const cleanUrl = clean(url);
                        if (!cleanUrl || !/^https?:/i.test(cleanUrl)) return;
                        const seen = bucket === 'videos' ? seenVideos : seenImages;
                        if (seen.has(cleanUrl)) return;
                        seen.add(cleanUrl);
                        const context = resolveContext(node);
                        addText(context);
                        addText(node && (node.getAttribute('alt') || node.getAttribute('aria-label') || ''));
                        const score = scoreText(cleanUrl) + scoreText(context) + bonus;
                        media[bucket].push({ url: cleanUrl, score, context });
                      };
                      for (const video of document.querySelectorAll('[role="main"] video')) {
                        const src = video.currentSrc || video.getAttribute('src') || video.getAttribute('data-src') || '';
                        const poster = video.getAttribute('poster') || '';
                        addMedia('videos', src, video, 8);
                        addMedia('images', poster, video, 6);
                      }
                      for (const img of document.querySelectorAll('[role="main"] img')) {
                        const rect = img.getBoundingClientRect();
                        if (rect.width < 80 || rect.height < 80) continue;
                        const src = img.currentSrc || img.getAttribute('src') || img.getAttribute('data-src') || '';
                        addMedia('images', src, img, 5);
                      }
                      media.images.sort((a, b) => b.score - a.score || b.context.length - a.context.length);
                      media.videos.sort((a, b) => b.score - a.score || b.context.length - a.context.length);
                      media.textBlocks = media.textBlocks.slice(0, limitText);
                      return {
                        images: media.images.slice(0, limitImages),
                        videos: media.videos.slice(0, limitVideos),
                        textBlocks: media.textBlocks,
                      };
                    }
                    """,
                    {
                        "limitImages": limit_images,
                        "limitVideos": limit_videos,
                        "limitText": limit_text,
                        "queryTerms": sorted(query_terms),
                    },
                )
            except Exception:
                return {}
            if not isinstance(payload, dict):
                return {}
            output: dict[str, list[str]] = {}
            images = payload.get("images")
            videos = payload.get("videos")
            text_blocks = payload.get("textBlocks")
            image_objects: list[dict[str, str | int]] = []
            video_objects: list[dict[str, str | int]] = []
            if isinstance(images, list):
                seen_images: set[str] = set()
                image_urls: list[str] = []
                for item in images:
                    if not isinstance(item, dict):
                        continue
                    url = str(item.get("url") or "").strip()
                    if not url or url in seen_images:
                        continue
                    seen_images.add(url)
                    image_urls.append(url)
                    image_objects.append(
                        {
                            "url": url,
                            "context": str(item.get("context") or "").strip(),
                            "score": int(item.get("score") or 0),
                        }
                    )
                if image_urls:
                    output["media_images"] = image_urls
                if image_objects:
                    output["media_image_objects"] = image_objects
            if isinstance(videos, list):
                seen_videos: set[str] = set()
                video_urls: list[str] = []
                for item in videos:
                    if not isinstance(item, dict):
                        continue
                    url = str(item.get("url") or "").strip()
                    if not url or url in seen_videos:
                        continue
                    seen_videos.add(url)
                    video_urls.append(url)
                    video_objects.append(
                        {
                            "url": url,
                            "context": str(item.get("context") or "").strip(),
                            "score": int(item.get("score") or 0),
                        }
                    )
                if video_urls:
                    output["media_videos"] = video_urls
                if video_objects:
                    output["media_video_objects"] = video_objects
            if isinstance(text_blocks, list):
                seen_text: set[str] = set()
                texts: list[str] = []
                for value in text_blocks:
                    if not isinstance(value, str):
                        continue
                    cleaned = " ".join(value.split()).strip()
                    if not cleaned or _FACEBOOK_TEXT_BLOCK_NOISE_RE.search(cleaned):
                        continue
                    key = cleaned.lower()
                    if key in seen_text:
                        continue
                    seen_text.add(key)
                    texts.append(cleaned)
                if texts:
                    output["media_text_blocks"] = texts
            return output

        def capture_facebook_ocr_regions(target_page, *, limit: int) -> list[bytes]:
            if platform != "facebook" or limit <= 0:
                return []
            try:
                region_ids = target_page.evaluate(
                    """
                    (limit) => {
                      const out = [];
                      let nextId = 0;
                      const selectors = [
                        '[role="main"] video',
                        '[role="main"] img',
                        '[role="main"] [role="img"]',
                      ];
                      const seenNodes = new WeakSet();
                      const mediaUrlOf = (node) => {
                        if (!node || !node.getAttribute) return '';
                        const direct = node.currentSrc || node.getAttribute('src') || node.getAttribute('data-src') || node.getAttribute('poster') || '';
                        if (direct) return clean(direct);
                        const style = clean(node.getAttribute('style') || '');
                        const match = style.match(/url\\((['\"]?)(.*?)\\1\\)/i);
                        return match ? clean(match[2]) : '';
                      };
                      const isLikelyContentMedia = (node) => {
                        const url = mediaUrlOf(node).toLowerCase();
                        if (!url) return false;
                        if (/static\\.xx\\.fbcdn\\.net|\\/rsrc\\.php|emoji|profile_pic/i.test(url)) return false;
                        return /scontent\\.|fbcdn\\.net|cdninstagram|\\.jpg|\\.jpeg|\\.png|\\.webp|\\.mp4|mime_type=video/i.test(url);
                      };
                      const markTarget = (node, kind = 'media') => {
                        if (kind === 'media' && !isLikelyContentMedia(node)) return false;
                        let current = node;
                        let best = null;
                        let bestArea = Number.POSITIVE_INFINITY;
                        for (let depth = 0; current && depth < 5; depth += 1) {
                          const rect = current.getBoundingClientRect();
                          const area = rect.width * rect.height;
                          const fitsMediaBox =
                            rect.width >= 180
                            && rect.height >= 100
                            && rect.width <= 1200
                            && rect.height <= 1200
                            && rect.top >= 0
                            && (rect.top >= 120 || (rect.width >= 320 && rect.height >= 220));
                          if (fitsMediaBox && area < bestArea) {
                            best = current;
                            bestArea = area;
                          }
                          current = current.parentElement;
                        }
                        if (!best || seenNodes.has(best)) return false;
                        seenNodes.add(best);
                        const id = `codex-fb-ocr-${nextId++}`;
                        best.setAttribute('data-codex-fb-ocr', id);
                        out.push(id);
                        return true;
                      };
                      for (const selector of selectors) {
                        for (const node of document.querySelectorAll(selector)) {
                          if (!markTarget(node, 'media')) continue;
                          if (out.length >= limit) return out;
                        }
                      }
                      for (const node of document.querySelectorAll('[role="main"] [data-ad-preview="message"], [role="main"] [data-ad-comet-preview="message"]')) {
                        if (!markTarget(node, 'text')) continue;
                        if (out.length >= limit) return out;
                      }
                      return out;
                    }
                    """,
                    limit,
                )
            except Exception:
                return []
            output: list[bytes] = []
            if not isinstance(region_ids, list):
                return output
            for region_id in region_ids:
                if not isinstance(region_id, str) or not region_id:
                    continue
                try:
                    locator = target_page.locator(f'[data-codex-fb-ocr="{region_id}"]').first
                    if locator.count() < 1:
                        continue
                    output.append(locator.screenshot(type="jpeg", quality=70))
                except Exception:
                    continue
            return output

        def resolve_facebook_search_clickthrough_links(
            target_context,
            *,
            target_url: str,
            query_terms: set[str],
            primary_terms: list[str],
            seed_candidates: list[dict[str, Any]],
            min_match_count: int,
            max_clicks: int,
        ) -> list[dict[str, Any]]:
            if platform != "facebook" or max_clicks <= 0 or not seed_candidates:
                return []
            resolved: list[dict[str, Any]] = []
            seen: set[str] = set()
            for candidate in seed_candidates[:max_clicks]:
                if int(candidate.get("match_count") or 0) < int(min_match_count or 0):
                    continue
                href = str(candidate.get("href") or "").strip()
                kind = str(candidate.get("kind") or "").strip().lower()
                if kind in {"profile", "hashtag", "navigation"}:
                    continue
                if href and kind != "profile":
                    absolute = urljoin(target_url, href)
                    if _looks_like_facebook_publication_url(absolute) and absolute not in seen:
                        seen.add(absolute)
                        resolved.append(
                            {
                                "url": absolute,
                                "text": str(candidate.get("text") or "").strip(),
                                "context": str(candidate.get("context") or "").strip(),
                                "aria": str(candidate.get("aria") or "").strip(),
                                "kind": kind,
                                "match_count": int(candidate.get("match_count") or 0),
                                "score": int(candidate.get("score") or 0),
                                "card_id": str(candidate.get("card_id") or "").strip(),
                            }
                        )
                        continue
                scratch_page = None
                try:
                    scratch_page = target_context.new_page()
                    scratch_page.set_default_timeout(self._config.browser_timeout_s * 1000)
                    scratch_response = scratch_page.goto(
                        target_url,
                        wait_until="domcontentloaded",
                        timeout=self._config.browser_timeout_s * 1000,
                    )
                    if should_retry_facebook_ui_search(scratch_page, scratch_response, target_url):
                        scratch_response = run_facebook_search_via_ui(scratch_page, target_url)[0] or scratch_response
                    wait_page_settle(scratch_page)
                    scratch_candidates = collect_facebook_search_candidates(
                        scratch_page,
                        query_terms=query_terms,
                        primary_terms=primary_terms,
                        min_match_count=min_match_count,
                        limit=max(8, int(candidate.get("ordinal") or 0) + 3),
                    )
                    ordinal = int(candidate.get("ordinal") or 0)
                    if ordinal >= len(scratch_candidates):
                        continue
                    scratch_item = scratch_candidates[ordinal]
                    scratch_id = str(scratch_item.get("id") or "")
                    scratch_card_id = str(scratch_item.get("card_id") or "")
                    if not scratch_id and not scratch_card_id:
                        continue
                    locators = []
                    if scratch_card_id:
                        card_locator = scratch_page.locator(f'[data-codex-fb-card="{scratch_card_id}"]').first
                        if card_locator.count() >= 1:
                            locators.append(card_locator)
                    if scratch_id:
                        candidate_locator = scratch_page.locator(f'[data-codex-fb-candidate="{scratch_id}"]').first
                        if candidate_locator.count() >= 1:
                            locators.append(candidate_locator)
                    final_value = ""
                    for locator in locators:
                        popup_page = None
                        try:
                            with target_context.expect_page(timeout=1500) as popup_info:
                                locator.click(button="middle", timeout=self._config.browser_timeout_s * 1000)
                            popup_page = popup_info.value
                        except Exception:
                            popup_page = None
                        if popup_page is not None:
                            try:
                                popup_page.wait_for_load_state(
                                    "domcontentloaded",
                                    timeout=self._config.browser_timeout_s * 1000,
                                )
                            except Exception:
                                pass
                            wait_page_settle(popup_page)
                            final_value = popup_page.url
                            popup_page.close()
                        else:
                            try:
                                with scratch_page.expect_navigation(
                                    wait_until="domcontentloaded",
                                    timeout=self._config.browser_timeout_s * 1000,
                                ) as nav_info:
                                    locator.click(timeout=self._config.browser_timeout_s * 1000)
                                _ = nav_info.value
                            except Exception:
                                try:
                                    locator.click(timeout=self._config.browser_timeout_s * 1000)
                                except Exception:
                                    continue
                            wait_page_settle(scratch_page)
                            final_value = scratch_page.url
                        final_value = str(final_value or "").strip()
                        if not final_value:
                            continue
                        if _looks_like_facebook_publication_url(final_value):
                            break
                    final_value = str(final_value or "").strip()
                    if not final_value:
                        continue
                    if final_value in seen:
                        continue
                    if not _looks_like_facebook_publication_url(final_value):
                        continue
                    seen.add(final_value)
                    resolved.append(
                        {
                            "url": final_value,
                            "text": str(candidate.get("text") or "").strip(),
                            "context": str(candidate.get("context") or "").strip(),
                            "aria": str(candidate.get("aria") or "").strip(),
                            "kind": kind,
                            "match_count": int(candidate.get("match_count") or 0),
                            "score": int(candidate.get("score") or 0),
                            "card_id": str(candidate.get("card_id") or "").strip(),
                        }
                    )
                except Exception:
                    continue
                finally:
                    if scratch_page is not None:
                        try:
                            scratch_page.close()
                        except Exception:
                            pass
            return resolved

        def run_facebook_search_via_ui(target_page, target_url: str) -> tuple[Any | None, bool]:
            search_target = _parse_facebook_search_target(target_url)
            if search_target is None:
                return None, False
            home_response = target_page.goto(
                "https://www.facebook.com/",
                wait_until="domcontentloaded",
                timeout=self._config.browser_timeout_s * 1000,
            )
            wait_page_settle(target_page)
            if looks_like_facebook_login_page(target_page):
                return home_response, True
            if not fill_facebook_search_box(target_page, search_target.query):
                return home_response, True
            response = submit_facebook_search(target_page) or home_response
            if looks_like_facebook_login_page(target_page):
                return response, True
            if search_target.surface in ("posts", "videos"):
                surface_response = click_facebook_search_surface(target_page, search_target.surface)
                if surface_response is not None:
                    response = surface_response
            return response, True

        def resolve_storage_state(profile: dict | None):
            if not profile:
                return None
            storage_state_json = profile.get("storage_state_json") or ""
            storage_state_path = profile.get("storage_state_path") or ""
            if storage_state_json:
                try:
                    return json.loads(storage_state_json)
                except json.JSONDecodeError:
                    return None
            if storage_state_path:
                return storage_state_path
            return None

        def parse_json_body(body: bytes):
            if not body:
                return None
            try:
                return json.loads(body)
            except (json.JSONDecodeError, TypeError):
                try:
                    text = body.decode("utf-8", errors="ignore").strip()
                except (UnicodeDecodeError, AttributeError):
                    return None
                for prefix in ("for(;;);", ")]}',", "while(1);"):
                    if text.startswith(prefix):
                        text = text[len(prefix) :].lstrip()
                        break
                if not text:
                    return None
                try:
                    return json.loads(text)
                except json.JSONDecodeError:
                    return None

        def handle_response(response) -> None:
            nonlocal total_network_bytes
            capture_media_responses = platform == "facebook" and self._config.ocr_enabled
            if not self._config.browser_capture_network_json and not capture_media_responses:
                return
            if len(network_json) >= max_items and not capture_media_responses:
                return
            try:
                resp_url = response.url
                headers = response.headers or {}
            except Exception:
                return
            resp_host = urlparse(resp_url).netloc
            if base_registrable:
                resp_registrable = get_registrable_domain(resp_host)
                if resp_registrable != base_registrable and resp_registrable not in allow_registrables:
                    return
            else:
                resp_registrable = get_registrable_domain(resp_host)
            content_type = headers.get("content-type", "").lower()
            if capture_media_responses:
                media_key = None
                resp_host_lower = resp_host.lower()
                if content_type.startswith("video/") or _looks_like_video_asset(resp_url):
                    media_key = "network_video_urls"
                elif content_type.startswith("image/") and (
                    "fbcdn.net" in resp_host_lower or "scontent." in resp_host_lower
                ):
                    media_key = "network_image_urls"
                if media_key:
                    values = page_hints.setdefault(media_key, [])
                    if isinstance(values, list) and resp_url not in values and len(values) < 12:
                        values.append(resp_url)
            if not self._config.browser_capture_network_json:
                return
            if len(network_json) >= max_items:
                return
            is_json_content = "json" in content_type or resp_url.endswith(".json")
            if not is_json_content:
                if resp_registrable in allow_registrables:
                    path = urlparse(resp_url).path.lower()
                    if not any(token in path for token in ("graphql", "api", "rest", "ajax")):
                        return
                else:
                    return
            try:
                length_header = headers.get("content-length")
                if length_header:
                    length_value = int(length_header)
                    if max_bytes and (total_network_bytes + length_value) > max_bytes:
                        return
            except Exception:
                pass
            try:
                body = response.body()
            except Exception:
                return
            if not body:
                return
            if max_bytes and (total_network_bytes + len(body)) > max_bytes:
                return
            total_network_bytes += len(body)
            payload = parse_json_body(body)
            if payload is None:
                return
            network_json.append(payload)

        try:
            if reuse_context:
                if use_auth and auth_key:
                    context = state.auth_contexts.get(auth_key)
                else:
                    context = state.context
            if context is None:
                context = build_context(cache_context=True)
                if reuse_context and not use_auth:
                    context.add_init_script(
                        "(() => { try { localStorage.clear(); sessionStorage.clear(); } catch (e) {} })();"
                    )
            if reuse_context:
                close_context = False
                if not use_auth:
                    try:
                        context.clear_cookies()
                    except Exception:
                        pass
            page = build_page(context)
            request_path = urlparse(url).path or ""
            request_host = urlparse(url).netloc.lower()
            used_facebook_ui_search = False
            response = page.goto(
                url,
                wait_until=wait_until,
                timeout=self._config.browser_timeout_s * 1000,
            )
            if response is None:
                raise FetchError("browser_no_response")
            if should_retry_facebook_ui_search(page, response, url):
                try:
                    page.close()
                except Exception:
                    pass
                page = None
                network_json.clear()
                total_network_bytes = 0
                if reuse_context:
                    reset_cached_auth_context()
                else:
                    try:
                        context.close()
                    except Exception:
                        pass
                context = build_context(cache_context=True)
                if reuse_context:
                    close_context = False
                warm_facebook_auth_context(context)
                page = build_page(context)
                response, used_facebook_ui_search = run_facebook_search_via_ui(page, url)
                if response is None:
                    response = page.goto(
                        url,
                        wait_until=wait_until,
                        timeout=self._config.browser_timeout_s * 1000,
                    )
                if response is None:
                    raise FetchError("browser_no_response")

            max_scrolls = max(0, self._config.browser_scrolls)
            if platform == "instagram":
                max_scrolls = max(max_scrolls, 10)
            stable_rounds = 0
            last_height = page.evaluate("document.body.scrollHeight")
            for _ in range(max_scrolls):
                page.evaluate("window.scrollBy(0, document.body.scrollHeight)")
                page.wait_for_timeout(int(self._config.browser_scroll_pause_s * 1000))
                new_height = page.evaluate("document.body.scrollHeight")
                if new_height <= last_height:
                    stable_rounds += 1
                else:
                    stable_rounds = 0
                last_height = new_height
                if stable_rounds >= max(1, self._config.browser_scroll_stable_rounds):
                    break

            if wait_until != "networkidle":
                try:
                    page.wait_for_load_state("networkidle", timeout=self._config.browser_timeout_s * 1000)
                except PlaywrightTimeoutError:
                    pass

            dom_links: list[str] = []
            platform = guess_platform(urlparse(url).netloc)
            link_limit = (
                self._config.max_links_social
                if platform is not None
                else self._config.max_links_per_page
            )
            final_page_url = page.url
            if platform == "facebook":
                text_blocks = collect_facebook_text_blocks(page, limit=20)
                if text_blocks:
                    page_hints["text_blocks"] = text_blocks
                search_target = _parse_facebook_search_target(final_page_url) or _parse_facebook_search_target(url)
                query_terms = _facebook_query_terms(search_target.query) if search_target is not None else set()
                primary_query_terms = _facebook_primary_query_terms(search_target.query) if search_target is not None else []
                min_query_matches = _facebook_query_required_matches(primary_query_terms)
                media_hints = collect_facebook_media_hints(
                    page,
                    query_terms=query_terms,
                    limit_images=10,
                    limit_videos=4,
                    limit_text=10,
                )
                for key, values in media_hints.items():
                    if values:
                        page_hints[key] = values
                if search_target is not None and urlparse(final_page_url).path.startswith("/search/"):
                    search_cards = collect_facebook_search_candidates(
                        page,
                        query_terms=query_terms,
                        primary_terms=primary_query_terms,
                        min_match_count=min_query_matches,
                        limit=18,
                    )
                    if search_cards:
                        page_hints["search_cards"] = search_cards
                        matched_card_links: list[str] = []
                        search_link_contexts: list[dict[str, Any]] = []
                        seen_card_links: set[str] = set()
                        for item in search_cards:
                            href = str(item.get("href") or "").strip()
                            if not href:
                                continue
                            absolute = urljoin(final_page_url, href)
                            if not _looks_like_facebook_publication_url(absolute):
                                continue
                            if absolute in seen_card_links:
                                continue
                            seen_card_links.add(absolute)
                            matched_card_links.append(absolute)
                            search_link_contexts.append(
                                {
                                    "url": absolute,
                                    "text": str(item.get("text") or "").strip(),
                                    "context": str(item.get("context") or "").strip(),
                                    "aria": str(item.get("aria") or "").strip(),
                                    "kind": str(item.get("kind") or "").strip(),
                                    "match_count": int(item.get("match_count") or 0),
                                    "score": int(item.get("score") or 0),
                                    "origin": "card_href",
                                }
                            )
                        if matched_card_links:
                            page_hints["matched_card_links"] = matched_card_links
                        if search_link_contexts:
                            page_hints["search_link_contexts"] = search_link_contexts
            try:
                if platform == "facebook":
                    raw_links = page.evaluate(
                        """
                        () => {
                          const attrs = ["href", "data-href", "data-uri", "data-lynx-uri"];
                          const nodes = Array.from(document.querySelectorAll("a, [data-href], [data-uri], [data-lynx-uri]"));
                          const out = [];
                          for (const el of nodes) {
                            for (const attr of attrs) {
                              const value = el.getAttribute(attr);
                              if (value) {
                                out.push(value);
                                break;
                              }
                            }
                          }
                          return out;
                        }
                        """
                    )
                else:
                    raw_links = page.eval_on_selector_all(
                        "a[href]",
                        "els => els.map(el => el.getAttribute('href')).filter(Boolean)",
                    )
                if isinstance(raw_links, list):
                    seen = set()
                    for href in raw_links:
                        if not isinstance(href, str):
                            continue
                        href = href.strip()
                        if not href or href.startswith("#"):
                            continue
                        if href.startswith(("mailto:", "javascript:", "tel:")):
                            continue
                        absolute = urljoin(final_page_url, href)
                        parsed = urlparse(absolute)
                        if parsed.scheme not in ("http", "https"):
                            continue
                        if absolute in seen:
                            continue
                        if _looks_like_template_candidate(absolute):
                            continue
                        seen.add(absolute)
                        dom_links.append(absolute)
                        if len(dom_links) >= link_limit:
                            break
            except Exception:
                dom_links = []

            if platform == "facebook" and page_hints.get("matched_card_links"):
                allowed_publication_links = {
                    str(value).strip()
                    for value in page_hints.get("matched_card_links") or []
                    if str(value or "").strip()
                }
                if allowed_publication_links:
                    dom_links = [
                        value
                        for value in dom_links
                        if not _looks_like_facebook_publication_url(value) or value in allowed_publication_links
                    ]

            if platform == "facebook" and page_hints.get("search_cards"):
                publication_count = sum(1 for value in dom_links if _looks_like_facebook_publication_url(value))
                if publication_count < 5:
                    clickthrough_records = resolve_facebook_search_clickthrough_links(
                        context,
                        target_url=url,
                        query_terms=_facebook_query_terms(
                            (_parse_facebook_search_target(final_page_url) or _parse_facebook_search_target(url) or FacebookSearchTarget(query="")).query
                        ),
                        primary_terms=_facebook_primary_query_terms(
                            (_parse_facebook_search_target(final_page_url) or _parse_facebook_search_target(url) or FacebookSearchTarget(query="")).query
                        ),
                        seed_candidates=list(page_hints.get("search_cards") or []),
                        min_match_count=_facebook_query_required_matches(
                            _facebook_primary_query_terms(
                                (_parse_facebook_search_target(final_page_url) or _parse_facebook_search_target(url) or FacebookSearchTarget(query="")).query
                            )
                        ),
                        max_clicks=max(0, int(getattr(self._config, "facebook_search_clickthrough_max", 3) or 0)),
                    )
                    if clickthrough_records:
                        clickthrough_links = [
                            str(item.get("url") or "").strip()
                            for item in clickthrough_records
                            if str(item.get("url") or "").strip()
                        ]
                        page_hints["clickthrough_links"] = clickthrough_links
                        existing_contexts = page_hints.get("search_link_contexts")
                        if not isinstance(existing_contexts, list):
                            existing_contexts = []
                        seen_context_urls = {
                            str(item.get("url") or "").strip()
                            for item in existing_contexts
                            if isinstance(item, dict)
                        }
                        for item in clickthrough_records:
                            url_value = str(item.get("url") or "").strip()
                            if not url_value or url_value in seen_context_urls:
                                continue
                            seen_context_urls.add(url_value)
                            enriched = dict(item)
                            enriched["origin"] = "clickthrough"
                            existing_contexts.append(enriched)
                        if existing_contexts:
                            page_hints["search_link_contexts"] = existing_contexts
                        seen_links = set(dom_links)
                        for value in clickthrough_links:
                            if value in seen_links:
                                continue
                            seen_links.add(value)
                            dom_links.append(value)
                            if len(dom_links) >= link_limit:
                                break

            raw_html = page.content()
            if platform == "facebook" and self._config.ocr_enabled:
                ocr_region_bytes = capture_facebook_ocr_regions(
                    page,
                    limit=max(0, int(getattr(self._config, "facebook_ocr_region_max", 3) or 0)),
                )
            if self._config.ocr_enabled:
                try:
                    screenshot_bytes = page.screenshot(full_page=False, type="jpeg", quality=70)
                except Exception:
                    screenshot_bytes = None
            response_url = str(response.url) if response is not None else ""
            content_type = response.headers.get("content-type", "") if response is not None else ""
            if not content_type:
                content_type = "text/html"
            redirect_chain = _redirect_chain(response.request) if response is not None and response_url == final_page_url else []
            status_code = response.status if response is not None else 200
            if response_url and response_url != final_page_url:
                status_code = 200
            return FetchResult(
                final_url=final_page_url,
                status_code=status_code,
                content_type=content_type,
                raw_html=raw_html,
                redirect_chain=redirect_chain,
                fetch_s=time.perf_counter() - start,
                rendered=True,
                dom_links=dom_links,
                network_json=network_json,
                screenshot_bytes=screenshot_bytes,
                auth_used=use_auth,
                auth_platform=auth_key,
                page_hints=page_hints,
                ocr_region_bytes=ocr_region_bytes,
            )
        except PlaywrightTimeoutError as exc:
            raise FetchError("browser_timeout") from exc
        finally:
            try:
                if page is not None:
                    page.close()
            except Exception:
                pass
            try:
                if context is not None and close_context:
                    context.close()
            except Exception:
                pass


class Fetcher:
    def __init__(self, config, client_pool, browser_pool: Optional[ThreadLocalBrowser]) -> None:
        self._config = config
        self._http = HttpFetcher(config, client_pool)
        self._browser = BrowserFetcher(config, browser_pool) if browser_pool is not None else None

    def fetch(self, url: str, use_browser: bool) -> FetchResult:
        if use_browser and self._browser is not None:
            try:
                return self._browser.fetch(url)
            except Exception as exc:
                if self._config.browser_fallback_http:
                    return self._http.fetch(url)
                raise exc
        return self._http.fetch(url)


def _redirect_chain(request) -> List[str]:
    chain: List[str] = []
    current = request.redirected_from
    while current is not None:
        chain.append(current.url)
        current = current.redirected_from
    chain.reverse()
    return chain
