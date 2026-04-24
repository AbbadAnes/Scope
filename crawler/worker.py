from __future__ import annotations

import json
import hashlib
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait as futures_wait
from dataclasses import dataclass, field
from datetime import datetime
from difflib import SequenceMatcher
import threading
from urllib.parse import quote_plus, unquote_plus, urlparse, urljoin

import httpx
from robotexclusionrulesparser import RobotExclusionRulesParser
from sqlalchemy import create_engine, text

from config import CrawlerConfig
from content_enrichment import build_page_enrichment, filter_ocr_text, _FACEBOOK_ALT_TEXT_RE, _facebook_ui_noise
from fetcher import FetchError, Fetcher, ThreadLocalBrowser
from internal_api import internal_api_client
from ocr import OCR_AVAILABLE, extract_ocr_text
from parser import (
    build_html_soup,
    extract_links,
    extract_platform_link_records,
    extract_platform_links,
    extract_sitemap_links,
    extract_social_entities,
    extract_urls_from_entities,
)
from platforms.registry import get_platform_handler
from robots import RobotsCache
from social import guess_platform, PLATFORM_REGISTRABLE_DOMAINS
from social_extractors import extract_platform_entities
from utils import canonicalize_url, domain_matches, get_domain, get_registrable_domain, url_hash

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("scamscope.crawler")


def _refresh_x_auth(config: CrawlerConfig) -> None:
    try:
        if not config.api_base:
            return
        client = internal_api_client(config, 10.0)
        resp = client.get(f"{config.api_base}/api/internal/x-auth")
        if resp.status_code != 200:
            return
        payload = resp.json()
        storage_state = payload.get("storage_state_json") if isinstance(payload, dict) else None
        cookie_header = payload.get("cookie_header") if isinstance(payload, dict) else None
        if isinstance(storage_state, str):
            config.x_storage_state_json = storage_state
        elif storage_state is None:
            config.x_storage_state_json = ""
        if isinstance(cookie_header, str):
            config.x_cookie_header = cookie_header
        elif cookie_header is None:
            config.x_cookie_header = ""
        config.x_auth_enabled = bool(config.x_storage_state_json or config.x_cookie_header)
    except Exception as exc:
        logger.warning("Failed to refresh X auth: %s", exc)
        return


def _refresh_social_auth(config: CrawlerConfig) -> None:
    if not config.api_base:
        return
    try:
        client = internal_api_client(config, 10.0)
        resp = client.get(f"{config.api_base}/api/internal/social-auth")
        if resp.status_code != 200:
            _refresh_x_auth(config)
            return
        payload = resp.json()
        if not isinstance(payload, dict):
            _refresh_x_auth(config)
            return
        for platform, values in payload.items():
            if not isinstance(values, dict):
                continue
            storage_state = values.get("storage_state_json")
            cookie_header = values.get("cookie_header")
            if platform == "x":
                if isinstance(storage_state, str):
                    config.x_storage_state_json = storage_state
                elif storage_state is None:
                    config.x_storage_state_json = ""
                if isinstance(cookie_header, str):
                    config.x_cookie_header = cookie_header
                elif cookie_header is None:
                    config.x_cookie_header = ""
                config.x_auth_enabled = bool(config.x_storage_state_json or config.x_cookie_header)
            elif platform == "facebook":
                if isinstance(storage_state, str):
                    config.facebook_storage_state_json = storage_state
                elif storage_state is None:
                    config.facebook_storage_state_json = ""
                if isinstance(cookie_header, str):
                    config.facebook_cookie_header = cookie_header
                elif cookie_header is None:
                    config.facebook_cookie_header = ""
            elif platform == "linkedin":
                if isinstance(storage_state, str):
                    config.linkedin_storage_state_json = storage_state
                elif storage_state is None:
                    config.linkedin_storage_state_json = ""
                if isinstance(cookie_header, str):
                    config.linkedin_cookie_header = cookie_header
                elif cookie_header is None:
                    config.linkedin_cookie_header = ""
            elif platform == "tiktok":
                if isinstance(storage_state, str):
                    config.tiktok_storage_state_json = storage_state
                elif storage_state is None:
                    config.tiktok_storage_state_json = ""
                if isinstance(cookie_header, str):
                    config.tiktok_cookie_header = cookie_header
                elif cookie_header is None:
                    config.tiktok_cookie_header = ""
            elif platform == "instagram":
                if isinstance(storage_state, str):
                    config.instagram_storage_state_json = storage_state
                elif storage_state is None:
                    config.instagram_storage_state_json = ""
                if isinstance(cookie_header, str):
                    config.instagram_cookie_header = cookie_header
                elif cookie_header is None:
                    config.instagram_cookie_header = ""
            elif platform == "youtube":
                if isinstance(storage_state, str):
                    config.youtube_storage_state_json = storage_state
                elif storage_state is None:
                    config.youtube_storage_state_json = ""
                if isinstance(cookie_header, str):
                    config.youtube_cookie_header = cookie_header
                elif cookie_header is None:
                    config.youtube_cookie_header = ""
    except Exception as exc:
        logger.warning("Failed to refresh social auth: %s", exc)
        _refresh_x_auth(config)


_SEED_CACHE_TTL_S = 60.0
_seed_cache_lock = threading.Lock()
_seed_cache_keywords: dict[str, object] = {"fetched_at": 0.0, "items": []}
_seed_cache_aliases: dict[str, object] = {"fetched_at": 0.0, "items": []}
_seed_cache_urls: dict[str, object] = {"fetched_at": 0.0, "items": []}
_seed_cache_auth_statuses: dict[str, object] = {"fetched_at": 0.0, "items": {}}
_extraction_settings_cache: dict[str, object] = {"fetched_at": 0.0, "settings": None}
_SEED_TOKEN_RE = re.compile(r"[a-z0-9_@$]+", re.IGNORECASE)
_SEED_LEET_MAP = str.maketrans(
    {
        "$": "s",
        "@": "a",
        "0": "o",
        "1": "l",
        "3": "e",
        "4": "a",
        "5": "s",
        "7": "t",
    }
)
_SEED_FUZZY_THRESHOLD_PERSON = 0.88
_SEED_FUZZY_THRESHOLD_ORGA = 0.85
_SEED_FUZZY_MIN_CHARS = 4
_SEED_MATCH_BONUS = {"exact": 2, "partial": 1, "fuzzy": 1}
_SEED_MAX_TEXT_CHARS = 5000
_SEED_SIGNAL_WEIGHTS = {
    "title": 5,
    "payload_titles": 5,
    "payload_texts": 6,
    "payload_descriptions": 4,
    "image_contexts": 4,
    "video_contexts": 4,
    "visible_blocks": 5,
    "hint_blocks": 4,
    "media_blocks": 4,
    "search_cards": 2,
    "discovery_context": 3,
    "content": 3,
    "description": 2,
    "body": 2,
    "url": 1,
    "ocr_image": 3,
    "ocr_region": 3,
    "ocr_video": 4,
    "ocr_page": 1,
}
_PLATFORM_REQUIRED_SEED_SOURCE_PARTS: dict[str, frozenset[str]] = {
    "reddit": frozenset({"key"}),
}
_FFMPEG_AVAILABLE = shutil.which("ffmpeg") is not None
_AUTH_STATUS_TTL_S = 300.0
_auth_status_lock = threading.Lock()
_auth_status_cache: dict[str, dict[str, object]] = {}


def _normalize_seed_kind(value: str | None) -> str | None:
    if not value:
        return None
    raw = str(value).strip().lower()
    if raw in ("person", "personne", "nom_personne", "name", "person_name"):
        return "person"
    if raw in ("orga", "org", "organization", "organisation", "nom_orga", "company"):
        return "orga"
    if raw in ("key", "keyword", "tag"):
        return "key"
    return None


def _normalize_seed_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


def _seed_source_combo_parts(source: str | None) -> set[str]:
    base = _seed_source_base(source)
    if not base or ":" not in base:
        return set()
    prefix, combo = base.split(":", 1)
    prefix = prefix.strip().lower()
    if prefix not in {"seed_based", "seed_follow"}:
        return set()
    combo = combo.strip().lower()
    if not combo or combo == "search":
        return set()
    return {part for part in combo.split("_") if part in {"person", "orga", "key"}}


def _seed_source_base(source: str | None) -> str:
    value = str(source or "").strip()
    if not value:
        return ""
    return value.split("|", 1)[0].strip()


def _seed_source_metadata(source: str | None) -> dict[str, str]:
    value = str(source or "").strip()
    if "|" not in value:
        return {}
    _, meta_raw = value.split("|", 1)
    items: dict[str, str] = {}
    for part in meta_raw.split("|"):
        if "=" not in part:
            continue
        key, raw_value = part.split("=", 1)
        key = key.strip().lower()
        if not key:
            continue
        decoded = unquote_plus(raw_value.strip())
        if decoded:
            items[key] = decoded
    return items


def _seed_source_context(source: str | None) -> str:
    value = str(_seed_source_metadata(source).get("ctx") or "").strip()
    return value if _looks_like_human_seed_context(value) else ""


def _seed_source_attach_context(source: str | None, context: str, *, max_chars: int = 180) -> str:
    base = _seed_source_base(source)
    cleaned = _trim_seed_text(str(context or "").strip()).strip()
    if not base or not cleaned:
        return base or str(source or "").strip()
    if not _looks_like_human_seed_context(cleaned):
        return base
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars].rsplit(" ", 1)[0].strip() or cleaned[:max_chars].strip()
    if not cleaned:
        return base
    return f"{base}|ctx={quote_plus(cleaned)}"


def _seed_source_requires_key(source: str | None) -> bool:
    return "key" in _seed_source_combo_parts(source)


def _seed_source_allowed_for_platform(platform: str | None, source: str | None) -> bool:
    if not platform:
        return True
    required_parts = _PLATFORM_REQUIRED_SEED_SOURCE_PARTS.get(platform)
    if not required_parts:
        return True
    combo_parts = _seed_source_combo_parts(source)
    if not combo_parts:
        return True
    return required_parts.issubset(combo_parts)


def _inherit_seed_source(source: str | None, *, allow_search: bool) -> str:
    combo_parts = _seed_source_combo_parts(source)
    context = _seed_source_context(source)
    if combo_parts:
        combo = "_".join(part for part in ("person", "orga", "key") if part in combo_parts)
        prefix = "seed_based" if allow_search else "seed_follow"
        next_source = f"{prefix}:{combo}"
    else:
        next_source = "seed_based:search" if allow_search else "seed_follow"
    if context:
        next_source = _seed_source_attach_context(next_source, context)
    return next_source


def _infer_seed_match_from_source(
    *,
    platform: str | None,
    social_kind: str,
    source: str | None,
    require_key_match: bool,
) -> dict | None:
    if platform not in ("facebook", "x") or social_kind != "publication":
        return None
    source_value = str(source or "").strip().lower()
    if not source_value.startswith("seed_follow"):
        return None
    combo_parts = _seed_source_combo_parts(source_value)
    if not combo_parts:
        return None
    if require_key_match and "key" not in combo_parts:
        return None
    combo = [part for part in ("person", "orga", "key") if part in combo_parts]
    return {
        "matched": False,
        "matched_on": "source_inference",
        "inferred": True,
        "source": source_value,
        "combo": combo,
        "require_key": require_key_match,
    }


def _allow_empty_publication_storage(
    *,
    platform: str | None,
    social_kind: str,
    seed_based_info: dict | None,
) -> bool:
    return False


def _trim_seed_text(value: str) -> str:
    cleaned = value.strip()
    if len(cleaned) <= _SEED_MAX_TEXT_CHARS:
        return cleaned
    return cleaned[:_SEED_MAX_TEXT_CHARS].strip()


_SEED_CONTEXT_NOISE_TOKENS = (
    "rod_eligible",
    "mediaset_token",
    "__cft__",
    "__tn__",
    "external_log_id",
    "\"attachment\"",
    "\"privacy\"",
    "\"isboc\"",
    "\"url\"",
)


def _looks_like_human_seed_context(value: str | None) -> bool:
    text = _trim_seed_text(str(value or "").strip())
    if len(text) < 8:
        return False
    lowered = text.lower()
    if any(token in lowered for token in _SEED_CONTEXT_NOISE_TOKENS):
        return False
    if any(marker in text for marker in ('{"', '":', '}', '[', ']', '=%')):
        return False
    alpha_words = [
        token
        for token in re.findall(r"\w+", text, flags=re.UNICODE)
        if any(char.isalpha() for char in token)
    ]
    if len(alpha_words) < 2:
        return False
    punctuation = sum(1 for char in text if not char.isalnum() and not char.isspace())
    if punctuation and (punctuation / max(len(text), 1)) > 0.18:
        return False
    return True


def _fetch_social_auth_statuses(config: CrawlerConfig, force: bool = False) -> dict[str, str]:
    if not config.api_base:
        return {}
    now = time.monotonic()
    with _seed_cache_lock:
        cached_at = float(_seed_cache_auth_statuses.get("fetched_at", 0.0) or 0.0)
        cached_items = _seed_cache_auth_statuses.get("items")
        if not force and cached_items and (now - cached_at) < _SEED_CACHE_TTL_S:
            return dict(cached_items)
    try:
        client = internal_api_client(config, 10.0)
        resp = client.get(f"{config.api_base}/api/settings/social-auth/status")
        if resp.status_code != 200:
            return {}
        payload = resp.json()
        if not isinstance(payload, dict):
            return {}
        items: dict[str, dict[str, str | None]] = {}
        for platform, value in payload.items():
            if not isinstance(platform, str) or not isinstance(value, dict):
                continue
            status = str(value.get("status") or "").strip().lower()
            if not status:
                continue
            message = str(value.get("message") or "").strip().lower() or None
            items[platform.strip().lower()] = {
                "status": status,
                "message": message,
            }
        with _seed_cache_lock:
            _seed_cache_auth_statuses["fetched_at"] = now
            _seed_cache_auth_statuses["items"] = dict(items)
        return items
    except Exception:
        return {}


def _seed_url_requires_valid_auth(platform: str | None, url: str | None) -> bool:
    if platform != "facebook" or not url:
        return False
    handler = get_platform_handler(platform)
    if handler is None:
        return False
    return handler.is_search_url(url)


def _auth_status_blocks_seed_url(
    platform: str | None,
    url: str | None,
    status: str | None,
    message: str | None,
) -> bool:
    if status != "invalid":
        return False
    if not _seed_url_requires_valid_auth(platform, url):
        return False
    return (message or "").strip().lower() in {
        "login_redirect",
        "login_detected",
    }


def _seed_tokens(value: str) -> list[str]:
    if not value:
        return []
    tokens: list[str] = []
    for match in _SEED_TOKEN_RE.finditer(value):
        raw = match.group(0)
        raw = raw.lstrip("@")
        if not raw:
            continue
        norm = raw.lower().translate(_SEED_LEET_MAP)
        if norm:
            tokens.append(norm)
    return tokens


def _seed_token_pairs(value: str) -> list[tuple[str, str]]:
    if not value:
        return []
    pairs: list[tuple[str, str]] = []
    for match in _SEED_TOKEN_RE.finditer(value):
        raw = match.group(0)
        raw = raw.lstrip("@")
        if not raw:
            continue
        norm = raw.lower().translate(_SEED_LEET_MAP)
        pairs.append((norm, raw))
    return pairs


def _alias_value_norm(value: str) -> str:
    return "".join(_normalize_seed_text(value).split())


def _fetch_seed_keywords(config: CrawlerConfig, force: bool = False) -> list[dict]:
    if not config.api_base:
        return []
    now = time.monotonic()
    with _seed_cache_lock:
        cached_at = float(_seed_cache_keywords.get("fetched_at", 0.0) or 0.0)
        cached_items = _seed_cache_keywords.get("items")
        if not force and cached_items and (now - cached_at) < _SEED_CACHE_TTL_S:
            return list(cached_items)
    try:
        client = internal_api_client(config, 10.0)
        resp = client.get(f"{config.api_base}/api/internal/seed-keywords")
        if resp.status_code != 200:
            return []
        payload = resp.json()
        if not isinstance(payload, list):
            return []
        items: list[dict] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            kind = _normalize_seed_kind(item.get("kind"))
            value = item.get("value")
            if not kind or not value or not str(value).strip():
                continue
            items.append(
                {
                    "kind": kind,
                    "value": str(value).strip(),
                    "weight": item.get("weight"),
                }
            )
        with _seed_cache_lock:
            _seed_cache_keywords["fetched_at"] = now
            _seed_cache_keywords["items"] = list(items)
        return items
    except Exception:
        return []


def _fetch_extraction_settings(config: CrawlerConfig) -> dict:
    """Fetch extraction feature flags from the API (cached 60 s)."""
    _defaults = {
        "extract_date": True,
        "extract_author": True,
        "extract_comments": True,
        "max_comments_per_page": 20,
    }
    if not config.api_base:
        return _defaults
    now = time.monotonic()
    with _seed_cache_lock:
        cached_at = float(_extraction_settings_cache.get("fetched_at", 0.0) or 0.0)
        cached_settings = _extraction_settings_cache.get("settings")
        if cached_settings and (now - cached_at) < _SEED_CACHE_TTL_S:
            return dict(cached_settings)
    try:
        client = internal_api_client(config, 10.0)
        resp = client.get(f"{config.api_base}/api/internal/extraction-settings")
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, dict):
                with _seed_cache_lock:
                    _extraction_settings_cache["fetched_at"] = now
                    _extraction_settings_cache["settings"] = data
                return data
    except Exception:
        pass
    return _defaults


def _fetch_seed_aliases(config: CrawlerConfig, force: bool = False) -> list[dict]:
    if not config.api_base:
        return []
    now = time.monotonic()
    with _seed_cache_lock:
        cached_at = float(_seed_cache_aliases.get("fetched_at", 0.0) or 0.0)
        cached_items = _seed_cache_aliases.get("items")
        if not force and cached_items and (now - cached_at) < _SEED_CACHE_TTL_S:
            return list(cached_items)
    try:
        client = internal_api_client(config, 10.0)
        resp = client.get(f"{config.api_base}/api/internal/seed-aliases?include_candidates=1")
        if resp.status_code != 200:
            return []
        payload = resp.json()
        if not isinstance(payload, list):
            return []
        items: list[dict] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            kind = _normalize_seed_kind(item.get("kind"))
            value = item.get("value")
            if not kind or not value or not str(value).strip():
                continue
            canonical = item.get("canonical")
            items.append(
                {
                    "kind": kind,
                    "value": str(value).strip(),
                    "canonical": str(canonical).strip() if canonical else None,
                    "weight": item.get("weight"),
                    "source": "alias",
                    "is_candidate": bool(item.get("is_candidate")),
                }
            )
        with _seed_cache_lock:
            _seed_cache_aliases["fetched_at"] = now
            _seed_cache_aliases["items"] = list(items)
        return items
    except Exception:
        return []


def _fetch_seed_based_urls(config: CrawlerConfig, force: bool = False) -> list[dict]:
    if not config.api_base:
        return []
    now = time.monotonic()
    with _seed_cache_lock:
        cached_at = float(_seed_cache_urls.get("fetched_at", 0.0) or 0.0)
        cached_items = _seed_cache_urls.get("items")
        if not force and cached_items and (now - cached_at) < _SEED_CACHE_TTL_S:
            return list(cached_items)
    try:
        client = internal_api_client(config, 10.0)
        params: dict[str, str | int] = {}
        if config.seed_max_queries_per_platform > 0:
            params["limit_per_platform"] = int(config.seed_max_queries_per_platform)
        if config.seed_include_aliases:
            params["include_aliases"] = "1"
        resp = client.get(
            f"{config.api_base}/api/internal/social-seed-based-urls",
            params=params or None,
        )
        if resp.status_code != 200:
            return []
        payload = resp.json()
        if not isinstance(payload, list):
            return []
        items: list[dict] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            url = item.get("url")
            if not url or not str(url).strip():
                continue
            items.append(
                {
                    "url": str(url).strip(),
                    "platform": item.get("platform"),
                    "priority": item.get("priority"),
                    "source": item.get("source"),
                }
            )
        allowed_platforms = {p for p in config.seed_platforms if p}
        if allowed_platforms:
            items = [item for item in items if item.get("platform") in allowed_platforms]
        auth_statuses = _fetch_social_auth_statuses(config, force=force)
        if auth_statuses:
            filtered: list[dict] = []
            for item in items:
                platform = str(item.get("platform") or "").strip().lower() or None
                url = str(item.get("url") or "").strip() or None
                info = auth_statuses.get(platform or "", {}) if auth_statuses else {}
                status = str(info.get("status") or "").strip().lower()
                message = str(info.get("message") or "").strip().lower() or None
                if _auth_status_blocks_seed_url(platform, url, status, message):
                    continue
                filtered.append(item)
            items = filtered
        with _seed_cache_lock:
            _seed_cache_urls["fetched_at"] = now
            _seed_cache_urls["items"] = list(items)
        return items
    except Exception:
        return []

BLOCK_KEYWORDS = (
    "captcha",
    "access denied",
    "verify you are",
    "unusual traffic",
    "automated requests",
    "bot detection",
    "are you human",
)
_IMAGE_EXT_RE = re.compile(r"\.(?:png|jpe?g|webp|gif|bmp)(?:$|[?#])", re.IGNORECASE)
_IMAGE_DIM_RE = re.compile(r"(?:^|[_=&-])(?:s|p)(\d{1,4})x(\d{1,4})(?:$|[_&-])", re.IGNORECASE)
_VIDEO_EXT_RE = re.compile(r"\.(?:mp4|mov|webm|m3u8)(?:$|[?#])", re.IGNORECASE)
_REDDIT_POST_PATH_RE = re.compile(
    r"^/r/[^/\s]+/comments/[A-Za-z0-9]+(?:/[^/\s?#]+)?/?(?:$|[?#])",
    re.IGNORECASE,
)

_X_STATUS_URL_RE = re.compile(
    r"(https?://(?:x\.com|twitter\.com)/[A-Za-z0-9_]{1,15}/status/\d+"
    r"|/i/(?:web/)?status/\d+"
    r"|/[A-Za-z0-9_]{1,15}/status/\d+)"
)
_X_ENTRY_TWEET_RE = re.compile(r"(?:tweetdetail|tweetDetail|tweet)-(\d{6,20})")

# Platform-specific URL patterns live in crawler/platforms.

_LOG_CLEANUP_EVERY = int(os.getenv("CRAWLER_LOG_CLEANUP_EVERY", "50"))
_LOG_CLEANUP_MIN_S = float(os.getenv("CRAWLER_LOG_CLEANUP_MIN_S", "30"))
_log_cleanup_lock = threading.Lock()
_log_cleanup_count = 0
_log_cleanup_last = time.monotonic()

_SOCIAL_DISCOVERY_BUDGET = int(os.getenv("CRAWLER_SOCIAL_DISCOVERY_BUDGET", "200"))
_SOCIAL_DISCOVERY_DEPTH = int(os.getenv("CRAWLER_SOCIAL_DISCOVERY_DEPTH", "1"))
_social_discovery_lock = threading.Lock()
_social_discovery_used = 0


def _should_cleanup_logs() -> bool:
    if _LOG_CLEANUP_EVERY <= 0 and _LOG_CLEANUP_MIN_S <= 0:
        return False
    now = time.monotonic()
    global _log_cleanup_count, _log_cleanup_last
    with _log_cleanup_lock:
        _log_cleanup_count += 1
        if _LOG_CLEANUP_EVERY > 0 and _log_cleanup_count >= _LOG_CLEANUP_EVERY:
            _log_cleanup_count = 0
            _log_cleanup_last = now
            return True
        if _LOG_CLEANUP_MIN_S > 0 and (now - _log_cleanup_last) >= _LOG_CLEANUP_MIN_S:
            _log_cleanup_count = 0
            _log_cleanup_last = now
            return True
    return False


def _allow_social_expansion(kind: str, depth: int) -> bool:
    if kind not in ("discovery", "profile"):
        return False
    if _SOCIAL_DISCOVERY_BUDGET <= 0 or depth > _SOCIAL_DISCOVERY_DEPTH:
        return False
    global _social_discovery_used
    with _social_discovery_lock:
        if _social_discovery_used >= _SOCIAL_DISCOVERY_BUDGET:
            return False
        _social_discovery_used += 1
        return True


def _format_top(values: dict[str, int], limit: int = 4) -> str:
    if not values:
        return "-"
    items = sorted(values.items(), key=lambda item: item[1], reverse=True)[:limit]
    return ",".join(f"{key}:{value}" for key, value in items)


def _looks_blocked_html(raw_html: str) -> bool:
    if not raw_html:
        return False
    text = raw_html.lower()
    return any(keyword in text for keyword in BLOCK_KEYWORDS)


def _maybe_report_auth_status(
    *,
    config: CrawlerConfig,
    platform: str | None,
    handler,
    result,
    requested_url: str | None,
    raw_body: str | None,
    force: bool = False,
) -> None:
    if not config.api_base or not platform or handler is None:
        return
    if not getattr(result, "auth_used", False):
        if force:
            try:
                client = internal_api_client(config, 5.0)
                client.post(
                    f"{config.api_base}/api/internal/social-auth/status",
                    json={"platform": platform, "status": "invalid", "message": "no_credentials"},
                )
            except Exception:
                pass
        return
    now = time.monotonic()
    status: str
    message: str | None = None
    has_publication = False
    requested_canon = canonicalize_url(requested_url or "") if requested_url else ""
    requested_is_search = handler.is_search_url(requested_canon) if requested_canon else False
    final_canon = canonicalize_url(getattr(result, "final_url", "") or "")
    final_path = urlparse(final_canon).path.lower() if final_canon else ""
    is_login_redirect = final_path.startswith("/login") or "/login/" in final_path
    if handler is not None:
        for link in getattr(result, "dom_links", []) or []:
            canon = canonicalize_url(link)
            if handler.classify_url(canon) == "publication":
                has_publication = True
                break
        if not has_publication and raw_body:
            try:
                extracted = handler.extract_links(
                    raw_body,
                    result.final_url,
                    limit=5,
                    soup=None,
                    network_json=getattr(result, "network_json", None),
                )
            except Exception:
                extracted = []
            for link in extracted:
                canon = canonicalize_url(link)
                if handler.classify_url(canon) == "publication":
                    has_publication = True
                    break
        if not has_publication and platform == "x":
            network_json = getattr(result, "network_json", None) or []
            for payload in network_json:
                x_links = _extract_x_publication_urls(payload, limit=5)
                for link in x_links:
                    canon = canonicalize_url(link)
                    if handler.classify_url(canon) == "publication":
                        has_publication = True
                        break
                if has_publication:
                    break

    if result.status_code >= 400 and requested_is_search:
        status = "invalid"
        message = f"search_http_{result.status_code}"
    elif result.status_code >= 400:
        status = "error"
        message = f"http_{result.status_code}"
    elif is_login_redirect:
        status = "invalid"
        message = "login_redirect"
    elif has_publication:
        status = "valid"
    elif not raw_body:
        status = "unknown"
        message = "empty_body"
    else:
        if handler.is_login_page(raw_body):
            status = "invalid"
            message = "login_detected"
        elif requested_is_search:
            status = "invalid"
            message = "search_without_publications"
        else:
            status = "valid"
    with _auth_status_lock:
        cached = _auth_status_cache.get(platform, {})
        last_status = cached.get("status")
        last_at = float(cached.get("at") or 0.0)
        if not force and status == last_status and (now - last_at) < _AUTH_STATUS_TTL_S:
            return
        _auth_status_cache[platform] = {"status": status, "at": now}
    try:
        client = internal_api_client(config, 5.0)
        client.post(
            f"{config.api_base}/api/internal/social-auth/status",
            json={"platform": platform, "status": status, "message": message},
        )
    except Exception:
        return


def _maybe_dump_facebook_search_debug_artifacts(
    *,
    config: CrawlerConfig,
    final_url: str,
    requested_url: str,
    raw_body: str | None,
    out_links: list[str],
    result,
) -> None:
    if not config.facebook_debug_enabled:
        return
    handler = get_platform_handler("facebook")
    if handler is None:
        return
    target_url = canonicalize_url(final_url or requested_url or "")
    if not target_url or not handler.is_search_url(target_url):
        return
    if any(handler.classify_url(canonicalize_url(link)) == "publication" for link in out_links):
        return
    try:
        dump_dir = Path(config.facebook_debug_dir).expanduser().resolve()
        dump_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.utcnow().strftime("%Y%m%dT%H%M%S")
        key = hashlib.sha1(target_url.encode("utf-8")).hexdigest()[:12]
        base = dump_dir / f"{timestamp}_{key}"
        payload = {
            "requested_url": requested_url,
            "final_url": final_url,
            "status_code": getattr(result, "status_code", 0),
            "rendered": bool(getattr(result, "rendered", False)),
            "dom_link_count": len(getattr(result, "dom_links", []) or []),
            "network_json_count": len(getattr(result, "network_json", []) or []),
            "out_link_count": len(out_links),
            "out_links": out_links[:100],
            "dom_links": list(getattr(result, "dom_links", []) or [])[:100],
        }
        base.with_suffix(".json").write_text(
            json.dumps(payload, ensure_ascii=True, indent=2),
            encoding="utf-8",
        )
        if raw_body:
            base.with_suffix(".html").write_text(
                raw_body[: max(0, config.facebook_debug_max_html_bytes)],
                encoding="utf-8",
            )
        network_items = list(getattr(result, "network_json", []) or [])[: max(0, config.facebook_debug_max_network_items)]
        if network_items:
            base.with_name(f"{base.name}.network.json").write_text(
                json.dumps(network_items, ensure_ascii=True, indent=2, default=str),
                encoding="utf-8",
            )
        screenshot_bytes = getattr(result, "screenshot_bytes", None)
        if screenshot_bytes:
            base.with_suffix(".png").write_bytes(screenshot_bytes)
    except Exception as exc:
        logger.warning("facebook_debug_dump_failed url=%s error=%s", target_url, exc)


def _should_skip_url(url: str, platform: str | None) -> bool:
    handler = get_platform_handler(platform)
    if not handler:
        return False
    return handler.should_skip_url(url)


def _normalize_crawl_mode(value: str | None, default: str) -> str:
    if value is None or not str(value).strip():
        value = default
    raw = str(value).strip().lower()
    if raw in ("all", "any"):
        return "all"
    if raw in ("social", "social_only", "social-only"):
        return "social_only"
    if raw in ("non_social", "non-social", "non_social_only", "non-social-only", "other", "others"):
        return "non_social_only"
    if raw in ("lead_generator", "lead", "leads"):
        return "lead_generator"
    return "all"


def _normalize_social_submode(value: str | None, default: str) -> str:
    if value is None or not str(value).strip():
        value = default
    raw = str(value).strip().lower()
    if raw in ("seed_based", "seed-based", "seeds", "seed"):
        return "seed_based"
    return "default"


def _normalize_compliance_mode(value: str | None, default: str) -> str:
    if value is None or not str(value).strip():
        value = default
    raw = str(value).strip().lower()
    if raw in ("compliance_first", "compliance-first", "compliance", "compliant", "default", "true", "1"):
        return "compliance_first"
    if raw in (
        "non_compliant",
        "non-compliant",
        "ignore_robots",
        "ignore-robots",
        "coverage_first",
        "coverage-first",
        "false",
        "0",
    ):
        return "non_compliant"
    return "compliance_first"


def _classify_social_url(url: str, platform: str | None) -> str:
    handler = get_platform_handler(platform)
    if not handler:
        return "other"
    return handler.classify_url(url)


def _is_allowed_social_url(url: str, platform: str | None) -> bool:
    kind = _classify_social_url(url, platform)
    return kind in ("publication", "discovery", "profile")


def _prepare_seed_context(items: list[dict] | None) -> list[dict]:
    if not items:
        return []
    output: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        kind = _normalize_seed_kind(item.get("kind"))
        value = item.get("value")
        if not kind or not value or not str(value).strip():
            continue
        text = str(value).strip()
        tokens = _seed_tokens(text)
        canonical = item.get("canonical")
        if canonical and not str(canonical).strip():
            canonical = None
        output.append(
            {
                "kind": kind,
                "value": text,
                "canonical": canonical or text,
                "norm": _normalize_seed_text(text),
                "tokens": tokens,
                "weight": item.get("weight") or 1,
                "source": item.get("source") or "keyword",
                "is_candidate": bool(item.get("is_candidate")),
            }
        )
    return output


def _extract_seed_text(entities: dict) -> str:
    if not isinstance(entities, dict):
        return ""
    platform_data = entities.get("platform_data") if isinstance(entities.get("platform_data"), dict) else {}
    post = platform_data.get("post") if isinstance(platform_data.get("post"), dict) else {}
    texts: list[str] = []
    for key in ("text", "caption", "description", "title"):
        value = post.get(key)
        if value:
            texts.append(str(value))
    return " ".join(texts).strip()


def _extract_seed_text_candidates(
    *,
    entities: dict,
    url: str,
    soup,
    platform: str | None = None,
    source: str | None = None,
) -> list[tuple[str, str]]:
    if not isinstance(entities, dict):
        entities = {}
    platform_data = entities.get("platform_data") if isinstance(entities.get("platform_data"), dict) else {}
    post = platform_data.get("post") if isinstance(platform_data.get("post"), dict) else {}
    meta = entities.get("meta") if isinstance(entities.get("meta"), dict) else {}
    og = meta.get("og") if isinstance(meta.get("og"), dict) else {}
    twitter = meta.get("twitter") if isinstance(meta.get("twitter"), dict) else {}
    json_ld = entities.get("json_ld") if isinstance(entities.get("json_ld"), list) else []
    page_hints = entities.get("page_hints") if isinstance(entities.get("page_hints"), dict) else {}
    visible_blocks = entities.get("visible_text_blocks") if isinstance(entities.get("visible_text_blocks"), list) else []
    hint_blocks = page_hints.get("text_blocks") if isinstance(page_hints.get("text_blocks"), list) else []
    media_blocks = page_hints.get("media_text_blocks") if isinstance(page_hints.get("media_text_blocks"), list) else []
    media_image_objects = page_hints.get("media_image_objects") if isinstance(page_hints.get("media_image_objects"), list) else []
    media_video_objects = page_hints.get("media_video_objects") if isinstance(page_hints.get("media_video_objects"), list) else []
    search_cards = page_hints.get("search_cards") if isinstance(page_hints.get("search_cards"), list) else []
    discovery_context = _seed_source_context(source)

    title_parts: list[str] = []
    desc_parts: list[str] = []
    content_parts: list[str] = []

    title_parts.append(str(post.get("title") or ""))
    desc_parts.append(str(post.get("description") or ""))
    content_parts.append(str(post.get("text") or ""))
    content_parts.append(str(post.get("caption") or ""))

    title_parts.append(str(og.get("og:title") or ""))
    title_parts.append(str(twitter.get("twitter:title") or ""))
    desc_parts.append(str(og.get("og:description") or ""))
    desc_parts.append(str(twitter.get("twitter:description") or ""))

    if soup is not None and getattr(soup, "title", None):
        try:
            title_text = soup.title.get_text(strip=True)
        except Exception:
            title_text = ""
        title_parts.append(title_text or "")

    json_title = _find_json_ld_value(json_ld, ("headline", "name"))
    json_desc = _find_json_ld_value(json_ld, ("description", "articleBody"))
    if json_title:
        title_parts.append(json_title)
    if json_desc:
        desc_parts.append(json_desc)

    title_text = _collapse_seed_text(title_parts)
    desc_text = _collapse_seed_text(desc_parts)
    content_text = _collapse_seed_text(content_parts)
    visible_text = str(entities.get("visible_text") or "")
    visible_blocks_text = _collapse_seed_text([str(value or "") for value in visible_blocks])
    hint_blocks_text = _collapse_seed_text([str(value or "") for value in hint_blocks])
    media_blocks_text = _collapse_seed_text([str(value or "") for value in media_blocks])
    payload_titles_text = _collapse_seed_text(post.get("signal_titles") or [])
    payload_texts_text = _collapse_seed_text(
        (post.get("signal_texts") or [])
        + [str(post.get("caption") or ""), str(post.get("text") or "")]
    )
    payload_descriptions_text = _collapse_seed_text(
        (post.get("signal_descriptions") or [])
        + [str(post.get("description") or "")]
    )
    image_contexts_text = _collapse_seed_text(
        list(post.get("image_contexts") or [])
        + [
            str(item.get("context") or "")
            for item in media_image_objects
            if isinstance(item, dict) and str(item.get("context") or "").strip()
        ]
    )
    video_contexts_text = _collapse_seed_text(
        list(post.get("video_contexts") or [])
        + [
            str(item.get("context") or "")
            for item in media_video_objects
            if isinstance(item, dict) and str(item.get("context") or "").strip()
        ]
    )
    search_card_text = _collapse_seed_text(
        [
            str(item.get("text") or "")
            for item in search_cards
            if isinstance(item, dict) and str(item.get("text") or "").strip()
        ]
        + [
            str(item.get("context") or "")
            for item in search_cards
            if isinstance(item, dict) and str(item.get("context") or "").strip()
        ]
    )
    url_parts = [
        url or "",
        str(post.get("url") or ""),
        str(post.get("permalink") or ""),
    ]
    url_text = _collapse_seed_text([unquote_plus(part) for part in url_parts if part])

    body_text = ""
    if soup is not None and platform in ("facebook", "instagram", "tiktok", "linkedin", "youtube"):
        try:
            body_text = soup.get_text(" ", strip=True)
        except Exception:
            body_text = ""
    if platform == "facebook" and visible_text:
        body_text = visible_text
    if platform == "facebook" and soup is not None:
        try:
            for node in soup.select('[data-ad-preview="message"], [data-ad-preview="description"]'):
                snippet = node.get_text(" ", strip=True)
                if snippet:
                    content_parts.append(snippet)
        except Exception:
            pass

    candidates = [
        ("title", title_text),
        ("payload_titles", payload_titles_text),
        ("payload_texts", payload_texts_text),
        ("payload_descriptions", payload_descriptions_text),
        ("url", url_text),
        ("description", desc_text),
        ("image_contexts", image_contexts_text),
        ("video_contexts", video_contexts_text),
        ("visible_blocks", visible_blocks_text),
        ("hint_blocks", hint_blocks_text),
        ("media_blocks", media_blocks_text),
        ("search_cards", search_card_text),
        # discovery_context intentionally excluded: it is the parent search card text,
        # not the page's own content.  Using it as a validation signal causes false
        # positives where pages are "validated" solely because they were linked from a
        # relevant search result, regardless of their own content.
        ("content", content_text),
        ("body", body_text),
    ]
    return [(field, _trim_seed_text(text)) for field, text in candidates if text and text.strip()]


def _extract_visible_text_hints(soup, platform: str | None) -> str:
    if soup is None or platform != "facebook":
        return ""
    selectors = (
        '[data-ad-preview="message"]',
        '[data-ad-preview="description"]',
        '[data-ad-comet-preview="message"]',
        '[data-ad-comet-preview="description"]',
        '[role="article"] [dir="auto"]',
        '[role="main"] [dir="auto"]',
        'div[dir="auto"]',
        'span[dir="auto"]',
        "h1",
        "h2",
    )
    # Group posts and permalink posts are shown as modal dialogs.
    # Prefer the dialog as the focal scope to avoid extracting background feed text.
    dialog = soup.select_one('[role="dialog"]')
    focal_scope = dialog if (dialog and dialog.select_one('[role="article"]')) else soup
    # Scope extraction to the main post article only.
    # This prevents sibling articles (feed recommendations, related posts) and
    # comment threads outside the post article from being included.
    main_article = focal_scope.select_one('[role="article"]')
    article_scope = main_article if main_article else focal_scope
    parts: list[str] = []
    seen: set[str] = set()
    for selector in selectors:
        try:
            nodes = article_scope.select(selector)
        except Exception:
            continue
        for node in nodes:
            # Skip nodes inside a nested [role="article"] — those are comment threads.
            # find_parent (nearest ancestor) returns the comment article if the node is
            # inside one; compare against main_article to detect nesting.
            if main_article is not None:
                try:
                    closest_article = node.find_parent(attrs={"role": "article"})
                    if closest_article is not None and closest_article is not main_article:
                        continue
                except Exception:
                    pass
            try:
                value = node.get_text(" ", strip=True)
            except Exception:
                value = ""
            value = " ".join(str(value or "").split()).strip()
            if len(value) < 6:
                continue
            if _FACEBOOK_ALT_TEXT_RE.match(value):
                continue
            if _facebook_ui_noise(value):
                continue
            key = value.lower()
            if key in seen:
                continue
            seen.add(key)
            parts.append(value)
            if len(parts) >= 12:
                return _trim_seed_text("\n".join(parts))
    return _trim_seed_text("\n".join(parts)) if parts else ""


def _find_json_ld_value(items: list, keys: tuple[str, ...]) -> str | None:
    for item in items:
        value = _find_json_ld_value_single(item, keys)
        if value:
            return value
    return None


def _find_json_ld_value_single(item: object, keys: tuple[str, ...]) -> str | None:
    if isinstance(item, dict):
        for key in keys:
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        graph = item.get("@graph")
        if isinstance(graph, list):
            for entry in graph:
                value = _find_json_ld_value_single(entry, keys)
                if value:
                    return value
    if isinstance(item, list):
        for entry in item:
            value = _find_json_ld_value_single(entry, keys)
            if value:
                return value
    return None


def _collapse_seed_text(parts: list[str]) -> str:
    seen: set[str] = set()
    cleaned: list[str] = []
    for part in parts:
        if not part:
            continue
        value = str(part).strip()
        if not value:
            continue
        if value in seen:
            continue
        seen.add(value)
        cleaned.append(value)
    return " | ".join(cleaned)


def _is_small_image_url(url: str) -> bool:
    lower = url.lower()
    for match in _IMAGE_DIM_RE.finditer(lower):
        try:
            width = int(match.group(1))
            height = int(match.group(2))
        except Exception:
            continue
        if max(width, height) <= 96:
            return True
    return False


def _is_non_content_image_url(url: str) -> bool:
    lower = url.lower()
    if "static.xx.fbcdn.net/rsrc.php" in lower:
        return True
    if "/images/emoji.php" in lower:
        return True
    if any(token in lower for token in ("avatar", "profile_pic", "sprite", "favicon", "logo", "icon")):
        return True
    return _is_small_image_url(lower)


def _image_candidate_score(url: str, platform: str | None) -> int:
    lower = url.lower()
    score = 0
    if any(token in lower for token in ("scontent.", "fbcdn.net/v/t39", "fbcdn.net/v/t15")):
        score += 25
    if any(token in lower for token in ("twimg.com/media", "cdninstagram", "ytimg.com/vi")):
        score += 20
    if any(token in lower for token in ("i.redd.it/", "preview.redd.it/", "external-preview.redd.it/")):
        score += 20
    if _is_non_content_image_url(lower):
        score -= 100
    if platform == "facebook" and "scontent." in lower:
        score += 20
    if "stp=dst-jpg_s" in lower or "_s640x640" in lower or "_s960x960" in lower:
        score += 10
    if lower.endswith(".jpg") or ".jpg?" in lower or lower.endswith(".jpeg") or ".jpeg?" in lower:
        score += 5
    return score


def _extract_seed_images(
    entities: dict,
    *,
    soup=None,
    base_url: str | None = None,
    platform: str | None = None,
) -> list[str]:
    if not isinstance(entities, dict):
        return []
    primary_urls: list[str] = []
    secondary_urls: list[str] = []
    fallback_urls: list[str] = []

    def add(target: list[str], value: object) -> None:
        if not value:
            return
        if isinstance(value, str):
            if value.startswith("http"):
                target.append(value)
            return
        if isinstance(value, list):
            for item in value:
                add(target, item)
            return
        if isinstance(value, dict):
            if "url" in value:
                add(target, value.get("url"))
            if "contentUrl" in value:
                add(target, value.get("contentUrl"))
            if "src" in value:
                add(target, value.get("src"))

    platform_data = entities.get("platform_data") if isinstance(entities.get("platform_data"), dict) else {}
    post = platform_data.get("post") if isinstance(platform_data.get("post"), dict) else {}
    page_hints = entities.get("page_hints") if isinstance(entities.get("page_hints"), dict) else {}
    media_image_objects = page_hints.get("media_image_objects") if isinstance(page_hints.get("media_image_objects"), list) else []
    add(primary_urls, page_hints.get("media_images"))
    add(primary_urls, page_hints.get("network_image_urls"))
    add(primary_urls, media_image_objects)
    add(primary_urls, post.get("image"))
    add(primary_urls, post.get("images"))
    add(primary_urls, post.get("thumbnail"))
    add(primary_urls, post.get("cover"))
    add(primary_urls, post.get("display_url"))
    meta = entities.get("meta") if isinstance(entities.get("meta"), dict) else {}
    og = meta.get("og") if isinstance(meta.get("og"), dict) else {}
    add(primary_urls, og.get("image"))
    if soup is not None:
        for tag in soup.find_all("img"):
            add(secondary_urls, tag.get("src"))
            add(secondary_urls, tag.get("data-src"))
            add(secondary_urls, tag.get("data-original"))
        for tag in soup.find_all("meta"):
            key = tag.get("property") or tag.get("name")
            if not isinstance(key, str):
                continue
            if "image" not in key.lower():
                continue
            add(secondary_urls, tag.get("content"))
        for tag in soup.find_all("link"):
            rel = tag.get("rel")
            rel_values = [item.lower() for item in rel] if isinstance(rel, list) else [str(rel or "").lower()]
            if "image_src" in rel_values:
                add(secondary_urls, tag.get("href"))
    if entities:
        for candidate in extract_urls_from_entities(entities, limit=300, base_url=base_url):
            if isinstance(candidate, str) and _IMAGE_EXT_RE.search(candidate.lower()):
                add(fallback_urls, candidate)

    if platform == "reddit":
        urls = primary_urls
    elif primary_urls:
        urls = primary_urls
    elif secondary_urls:
        urls = secondary_urls
    else:
        urls = fallback_urls

    seen: set[str] = set()
    scored: list[tuple[int, int, str]] = []
    index = 0
    for url in urls:
        if not isinstance(url, str):
            continue
        url = url.replace("&amp;", "&").strip()
        if not url:
            continue
        if base_url and url.startswith(("/", "//")):
            url = urljoin(base_url, url)
        if url in seen:
            continue
        seen.add(url)
        scored.append((_image_candidate_score(url, platform), index, url))
        index += 1
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [url for _, _, url in scored]


def _is_likely_video_url(url: str) -> bool:
    lower = url.lower()
    if _VIDEO_EXT_RE.search(lower):
        return True
    if "mime_type=video" in lower or "content-type=video" in lower:
        return True
    if "fbcdn.net" in lower and "/v/" in lower:
        return True
    if "video" in lower and any(host in lower for host in ("fbcdn.net", "cdninstagram", "tiktokcdn", "twimg.com")):
        return True
    return False


def _extract_seed_videos(
    entities: dict,
    *,
    soup=None,
    base_url: str | None = None,
    platform: str | None = None,
) -> list[str]:
    if not isinstance(entities, dict):
        return []
    primary_urls: list[str] = []
    secondary_urls: list[str] = []
    fallback_urls: list[str] = []

    def add(target: list[str], value: object) -> None:
        if not value:
            return
        if isinstance(value, str):
            if value.startswith("http"):
                target.append(value)
            return
        if isinstance(value, list):
            for item in value:
                add(target, item)
            return
        if isinstance(value, dict):
            for key in ("url", "contentUrl", "src"):
                if key in value:
                    add(target, value.get(key))

    platform_data = entities.get("platform_data") if isinstance(entities.get("platform_data"), dict) else {}
    post = platform_data.get("post") if isinstance(platform_data.get("post"), dict) else {}
    page_hints = entities.get("page_hints") if isinstance(entities.get("page_hints"), dict) else {}
    media_video_objects = page_hints.get("media_video_objects") if isinstance(page_hints.get("media_video_objects"), list) else []
    add(primary_urls, page_hints.get("media_videos"))
    add(primary_urls, page_hints.get("network_video_urls"))
    add(primary_urls, media_video_objects)
    add(primary_urls, post.get("video_url"))
    add(primary_urls, post.get("videos"))
    add(primary_urls, post.get("url"))

    meta = entities.get("meta") if isinstance(entities.get("meta"), dict) else {}
    og = meta.get("og") if isinstance(meta.get("og"), dict) else {}
    twitter = meta.get("twitter") if isinstance(meta.get("twitter"), dict) else {}
    for key in ("og:video", "og:video:url", "og:video:secure_url"):
        add(primary_urls, og.get(key))
    add(primary_urls, twitter.get("twitter:player:stream"))
    add(primary_urls, twitter.get("twitter:player"))

    if soup is not None:
        for tag in soup.find_all("video"):
            add(secondary_urls, tag.get("src"))
            add(secondary_urls, tag.get("data-src"))
            add(secondary_urls, tag.get("data-video-src"))
            try:
                for source_tag in tag.find_all("source"):
                    add(secondary_urls, source_tag.get("src"))
            except Exception:
                pass

    if entities:
        for candidate in extract_urls_from_entities(entities, limit=300, base_url=base_url):
            if isinstance(candidate, str) and _is_likely_video_url(candidate):
                add(fallback_urls, candidate)

    if platform == "reddit":
        urls = primary_urls
    elif primary_urls:
        urls = primary_urls
    elif secondary_urls:
        urls = secondary_urls
    else:
        urls = fallback_urls

    seen: set[str] = set()
    filtered: list[str] = []
    for url in urls:
        if not isinstance(url, str):
            continue
        url = url.replace("&amp;", "&").strip()
        if not url:
            continue
        if base_url and url.startswith(("/", "//")):
            url = urljoin(base_url, url)
        lower = url.lower()
        if lower in seen:
            continue
        seen.add(lower)
        if not _is_likely_video_url(url):
            continue
        if platform == "facebook" and "facebook.com/watch/" in lower:
            # Watch pages usually return HTML, not raw media bytes.
            continue
        filtered.append(url)
    return filtered


def _fetch_media_bytes(client: httpx.Client, url: str, max_bytes: int, timeout_s: float) -> bytes | None:
    try:
        resp = client.get(url, timeout=timeout_s)
        if resp.status_code != 200:
            return None
        content_length = resp.headers.get("Content-Length")
        if content_length:
            try:
                if int(content_length) > max_bytes:
                    return None
            except ValueError:
                pass
        data = resp.content
        if not data or len(data) > max_bytes:
            return None
        return data
    except Exception:
        return None


def _fetch_image_bytes(client: httpx.Client, url: str, max_bytes: int, timeout_s: float) -> bytes | None:
    return _fetch_media_bytes(client, url, max_bytes, timeout_s)


def _get_ocr_cache(engine, image_hash: str) -> str | None:
    try:
        with engine.begin() as conn:
            return conn.execute(
                text("SELECT text FROM ocr_cache WHERE image_hash = :hash"),
                {"hash": image_hash},
            ).scalar()
    except Exception:
        return None


def _store_ocr_cache(engine, image_hash: str, text_value: str) -> None:
    if not text_value:
        return
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO ocr_cache (image_hash, text)
                    VALUES (:hash, :text)
                    ON CONFLICT (image_hash) DO NOTHING
                    """
                ),
                {"hash": image_hash, "text": text_value},
            )
    except Exception:
        return


def _clean_ocr_chunk(value: str) -> str:
    return " ".join(str(value or "").split()).strip()


def _ocr_chunk_is_useful(value: str, *, min_chars: int) -> bool:
    cleaned = _clean_ocr_chunk(value)
    if not cleaned:
        return False
    if len(cleaned) >= max(1, int(min_chars or 0)):
        return True
    tokens = re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]{3,}", cleaned)
    letters = len(re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ]", cleaned))
    return letters >= 6 and (len(tokens) >= 2 or len(cleaned) >= 10)


def _merge_ocr_chunks(values: list[str], *, max_chunks: int = 4) -> str:
    parts: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = _clean_ocr_chunk(value)
        if not cleaned:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        if any(key in existing or existing in key for existing in seen):
            continue
        seen.add(key)
        parts.append(cleaned)
        if len(parts) >= max_chunks:
            break
    return _trim_seed_text("\n".join(parts))


def _maybe_run_ocr(
    *,
    engine,
    config: CrawlerConfig,
    client_pool: ThreadLocalClient,
    image_urls: list[str],
    max_images_override: int | None = None,
) -> str:
    if not OCR_AVAILABLE:
        return ""
    if not config.ocr_enabled or not image_urls:
        return ""
    max_images = max(0, int(max_images_override or config.ocr_max_images or 0))
    if max_images <= 0:
        return ""
    if any("fbcdn.net" in url.lower() or "facebook.com" in url.lower() for url in image_urls):
        max_images = max(max_images, 6)
    min_chars = max(0, int(config.ocr_min_text_chars or 0))
    client = client_pool.get()
    checked = 0
    full_chunks: list[str] = []
    short_chunks: list[str] = []
    for url in image_urls:
        if checked >= max_images:
            break
        checked += 1
        data = _fetch_image_bytes(client, url, config.ocr_max_bytes, config.ocr_timeout_s)
        if not data:
            continue
        image_hash = hashlib.sha256(data).hexdigest()
        cached = _get_ocr_cache(engine, image_hash)
        if cached:
            cached_value = cached.strip()
            if not cached_value:
                continue
            if _ocr_chunk_is_useful(cached_value, min_chars=min_chars):
                target = full_chunks if len(cached_value) >= min_chars else short_chunks
                target.append(cached_value)
                if len(full_chunks) >= 2:
                    break
            continue
        text_value = (extract_ocr_text(data) or "").strip()
        if not text_value:
            continue
        _store_ocr_cache(engine, image_hash, text_value)
        if not _ocr_chunk_is_useful(text_value, min_chars=min_chars):
            continue
        target = full_chunks if len(text_value) >= min_chars else short_chunks
        target.append(text_value)
        if len(full_chunks) >= 2:
            break
    if full_chunks:
        return _merge_ocr_chunks(full_chunks)
    if short_chunks:
        merged_short = _merge_ocr_chunks(short_chunks)
        if len(merged_short) >= 10:
            return merged_short
    return ""


def _maybe_run_ocr_from_blobs(
    *,
    engine,
    config: CrawlerConfig,
    image_blobs: list[bytes],
) -> str:
    if not OCR_AVAILABLE:
        return ""
    if not config.ocr_enabled or not image_blobs:
        return ""
    max_images = max(0, int(config.ocr_max_images or 0), int(getattr(config, "facebook_ocr_region_max", 0) or 0))
    if max_images <= 0:
        return ""
    min_chars = max(0, int(config.ocr_min_text_chars or 0))
    checked = 0
    full_chunks: list[str] = []
    short_chunks: list[str] = []
    for data in image_blobs:
        if checked >= max_images:
            break
        if not data:
            continue
        checked += 1
        image_hash = hashlib.sha256(data).hexdigest()
        cached = _get_ocr_cache(engine, image_hash)
        if cached:
            cached_value = cached.strip()
            if not cached_value:
                continue
            if _ocr_chunk_is_useful(cached_value, min_chars=min_chars):
                target = full_chunks if len(cached_value) >= min_chars else short_chunks
                target.append(cached_value)
                if len(full_chunks) >= 2:
                    break
            continue
        text_value = (extract_ocr_text(data) or "").strip()
        if not text_value:
            continue
        _store_ocr_cache(engine, image_hash, text_value)
        if not _ocr_chunk_is_useful(text_value, min_chars=min_chars):
            continue
        target = full_chunks if len(text_value) >= min_chars else short_chunks
        target.append(text_value)
        if len(full_chunks) >= 2:
            break
    if full_chunks:
        return _merge_ocr_chunks(full_chunks)
    if short_chunks:
        merged_short = _merge_ocr_chunks(short_chunks)
        if len(merged_short) >= 10:
            return merged_short
    return ""


def _maybe_run_video_ocr(
    *,
    engine,
    config: CrawlerConfig,
    client_pool: ThreadLocalClient,
    video_urls: list[str],
) -> str:
    if not OCR_AVAILABLE or not _FFMPEG_AVAILABLE:
        return ""
    if not config.ocr_video_enabled or not video_urls:
        return ""
    every_s = max(1, int(config.ocr_video_every_s or 5))
    max_frames = max(1, int(config.ocr_video_max_frames or 1))
    client = client_pool.get()
    checked = 0
    max_videos = max(1, int(config.ocr_video_max_videos or 1))
    if any("fbcdn.net" in url.lower() or "facebook.com" in url.lower() for url in video_urls):
        max_videos = max(max_videos, 2)
    min_chars = max(0, int(config.ocr_min_text_chars or 0))
    best_short_chunks: list[str] = []
    for url in video_urls:
        if checked >= max_videos:
            break
        checked += 1
        data = _fetch_media_bytes(client, url, config.ocr_video_max_bytes, config.ocr_video_timeout_s)
        if not data:
            continue
        with tempfile.TemporaryDirectory() as tmpdir:
            video_path = os.path.join(tmpdir, "video.bin")
            with open(video_path, "wb") as handle:
                handle.write(data)
            frame_pattern = os.path.join(tmpdir, "frame_%03d.png")
            cmd = [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                video_path,
                "-vf",
                f"fps=1/{every_s}",
                "-vframes",
                str(max_frames),
                frame_pattern,
            ]
            try:
                subprocess.run(cmd, check=False, timeout=config.ocr_video_timeout_s)
            except Exception:
                continue
            text_chunks: list[str] = []
            for name in sorted(os.listdir(tmpdir)):
                if not name.startswith("frame_") or not name.endswith(".png"):
                    continue
                frame_path = os.path.join(tmpdir, name)
                try:
                    with open(frame_path, "rb") as handle:
                        frame_bytes = handle.read()
                except Exception:
                    continue
                if not frame_bytes:
                    continue
                image_hash = hashlib.sha256(frame_bytes).hexdigest()
                cached = _get_ocr_cache(engine, image_hash)
                if cached:
                    cached_value = cached.strip()
                    if not cached_value:
                        continue
                    if _ocr_chunk_is_useful(cached_value, min_chars=min_chars):
                        if len(cached_value) >= min_chars:
                            text_chunks.append(cached_value)
                        else:
                            best_short_chunks.append(cached_value)
                    continue
                text_value = (extract_ocr_text(frame_bytes) or "").strip()
                if not text_value:
                    continue
                _store_ocr_cache(engine, image_hash, text_value)
                if not _ocr_chunk_is_useful(text_value, min_chars=min_chars):
                    continue
                if len(text_value) >= min_chars:
                    text_chunks.append(text_value)
                else:
                    best_short_chunks.append(text_value)
            if text_chunks:
                return _merge_ocr_chunks(text_chunks)
    if best_short_chunks:
        merged_short = _merge_ocr_chunks(best_short_chunks)
        if len(merged_short) >= 10:
            return merged_short
    return ""


def _upsert_seed_alias_candidates(conn, candidates: list[dict]) -> None:
    if not candidates:
        return
    now = datetime.utcnow()
    rows: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for item in candidates:
        value = item.get("value")
        kind = item.get("kind")
        if not value or not kind:
            continue
        value_norm = _alias_value_norm(str(value))
        if not value_norm:
            continue
        key = (kind, value_norm)
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            {
                "kind": kind,
                "value": str(value).strip(),
                "value_norm": value_norm,
                "canonical": item.get("canonical"),
                "enabled": False,
                "weight": int(item.get("weight") or 1),
                "is_candidate": True,
                "source": item.get("source") or "auto",
                "created_at": now,
                "updated_at": now,
            }
        )
    if not rows:
        return
    try:
        conn.execute(
            text(
                """
                INSERT INTO seed_aliases
                  (kind, value, value_norm, canonical, enabled, weight, is_candidate, source, created_at, updated_at)
                VALUES
                  (:kind, :value, :value_norm, :canonical, :enabled, :weight, :is_candidate, :source, :created_at, :updated_at)
                ON CONFLICT (kind, value_norm) DO NOTHING
                """
            ),
            rows,
        )
    except Exception:
        return


def _match_seed_keywords(text: str, seeds: list[dict], *, require_key: bool = False) -> dict:
    if not text or not seeds:
        return {"matched": False, "matches": [], "score": 0, "candidates": []}
    normalized = _normalize_seed_text(text)
    normalized_compact = normalized.replace(" ", "")
    pairs = _seed_token_pairs(text)
    tokens = [pair[0] for pair in pairs]
    raw_tokens = [pair[1] for pair in pairs]
    token_set = set(tokens)
    matches: list[dict] = []
    candidates: list[dict] = []
    score = 0
    matched_ids: set[tuple[str, str]] = set()
    key_matched = False
    for seed in seeds:
        needle = seed.get("norm")
        if not needle:
            continue
        kind = seed.get("kind")
        value = seed.get("value")
        canonical = seed.get("canonical") or value
        source = seed.get("source") or "keyword"
        weight = int(seed.get("weight") or 1)
        if seed.get("is_candidate"):
            continue
        seed_tokens = seed.get("tokens") or _seed_tokens(value or "")
        match_type: str | None = None
        needle_compact = needle.replace(" ", "")
        if needle in normalized or (needle_compact and needle_compact in normalized_compact):
            match_type = "exact"
        elif seed_tokens and all(token in token_set for token in seed_tokens):
            match_type = "partial"
        if match_type:
            matches.append(
                {
                    "kind": kind,
                    "value": value,
                    "canonical": canonical,
                    "weight": weight,
                    "match": match_type,
                    "source": source,
                    "candidate": bool(seed.get("is_candidate")),
                }
            )
            matched_ids.add((kind or "", str(canonical or "")))
            score += weight + _SEED_MATCH_BONUS.get(match_type, 0)
            if kind == "key":
                key_matched = True

    if key_matched:
        for seed in seeds:
            kind = seed.get("kind")
            if kind not in ("person", "orga"):
                continue
            value = seed.get("value") or ""
            canonical = seed.get("canonical") or value
            seed_tokens = seed.get("tokens") or _seed_tokens(value)
            if not seed_tokens:
                continue
            if len("".join(seed_tokens)) < _SEED_FUZZY_MIN_CHARS:
                continue
            if (kind, str(canonical)) in matched_ids:
                continue
            seed_phrase = " ".join(seed_tokens)
            best, start_idx = _best_fuzzy_window(seed_phrase, seed_tokens, tokens)
            threshold = _SEED_FUZZY_THRESHOLD_PERSON if kind == "person" else _SEED_FUZZY_THRESHOLD_ORGA
            if best >= threshold:
                weight = int(seed.get("weight") or 1)
                candidate = _candidate_from_window(raw_tokens, start_idx, len(seed_tokens))
                if candidate:
                    candidate_norm = _alias_value_norm(candidate)
                    canonical_norm = _alias_value_norm(str(canonical))
                    if candidate_norm != canonical_norm:
                        candidates.append(
                            {
                                "kind": kind,
                                "value": candidate,
                                "canonical": canonical,
                                "weight": weight,
                                "source": "auto_fuzzy",
                            }
                        )
                matches.append(
                    {
                        "kind": kind,
                        "value": value,
                        "canonical": canonical,
                        "weight": weight,
                        "match": "fuzzy",
                        "ratio": round(best, 3),
                        "source": seed.get("source") or "keyword",
                        "candidate": bool(seed.get("is_candidate")),
                    }
                )
                matched_ids.add((kind, str(canonical)))
                score += weight + _SEED_MATCH_BONUS.get("fuzzy", 0)
    if require_key and not any(match.get("kind") == "key" for match in matches):
        return {"matched": False, "matches": [], "score": 0, "candidates": candidates}
    return {"matched": bool(matches), "matches": matches, "score": score, "candidates": candidates}


def _match_seed_sequence(
    candidates: list[tuple[str, str]],
    seeds: list[dict],
    *,
    require_key: bool = False,
) -> dict:
    requires_non_key = any(
        seed.get("kind") in ("person", "orga") and not seed.get("is_candidate")
        for seed in seeds
    )
    for field, text in candidates:
        if not text:
            continue
        info = _match_seed_keywords(text, seeds, require_key=require_key)
        if not info.get("matched"):
            continue
        if requires_non_key:
            kinds = {match.get("kind") for match in info.get("matches", [])}
            if not (kinds & {"person", "orga"}):
                continue
        info["matched_on"] = field
        return info
    return {"matched": False, "matches": [], "score": 0, "candidates": [], "matched_on": None}


def _seed_signal_weight(field: str) -> int:
    return int(_SEED_SIGNAL_WEIGHTS.get(str(field or "").strip().lower(), 1) or 1)


def _evaluate_seed_signals(
    candidates: list[tuple[str, str]],
    seeds: list[dict],
    *,
    require_key: bool = False,
) -> dict:
    if not candidates or not seeds:
        return {
            "matched": False,
            "matches": [],
            "score": 0,
            "candidates": [],
            "matched_on": None,
            "signals": [],
            "matched_fields": [],
            "rejected_reason": "no_seed_signal",
        }
    requires_non_key = any(
        seed.get("kind") in ("person", "orga") and not seed.get("is_candidate")
        for seed in seeds
    )
    aggregated: dict[tuple[str, str], dict] = {}
    alias_candidates: list[dict] = []
    signal_details: list[dict] = []
    total_score = 0
    best_field: str | None = None
    best_score = -1

    for field, text in candidates:
        if not text:
            continue
        info = _match_seed_keywords(text, seeds, require_key=False)
        alias_candidates.extend(info.pop("candidates", []))
        matches = info.get("matches") or []
        if not matches:
            continue
        field_weight = _seed_signal_weight(field)
        signal_score = (int(info.get("score") or 0) * field_weight) + field_weight
        total_score += signal_score
        signal_details.append(
            {
                "field": field,
                "score": signal_score,
                "match_count": len(matches),
                "chars": len(text),
            }
        )
        if signal_score > best_score:
            best_score = signal_score
            best_field = field
        for match in matches:
            key = (str(match.get("kind") or ""), str(match.get("canonical") or match.get("value") or ""))
            if key not in aggregated or int(match.get("weight") or 1) > int(aggregated[key].get("weight") or 1):
                aggregated[key] = dict(match)

    matches = list(aggregated.values())
    if not matches:
        return {
            "matched": False,
            "matches": [],
            "score": 0,
            "candidates": alias_candidates,
            "matched_on": None,
            "signals": signal_details[:12],
            "matched_fields": [],
            "rejected_reason": "no_seed_signal",
        }

    kinds = {str(match.get("kind") or "") for match in matches}
    rejected_reason = None
    matched = True
    if require_key and "key" not in kinds:
        matched = False
        rejected_reason = "missing_key"
    if matched and requires_non_key and not (kinds & {"person", "orga"}):
        matched = False
        rejected_reason = "missing_person_orga"

    return {
        "matched": matched,
        "matches": matches,
        "score": total_score,
        "candidates": alias_candidates,
        "matched_on": best_field,
        "signals": signal_details[:12],
        "matched_fields": [detail.get("field") for detail in signal_details[:12] if detail.get("match_count")],
        "rejected_reason": rejected_reason,
    }


def _best_fuzzy_window(seed_phrase: str, seed_tokens: list[str], tokens: list[str]) -> tuple[float, int]:
    if not seed_phrase or not seed_tokens or not tokens:
        return 0.0, -1
    window = len(seed_tokens)
    if window <= 0:
        return 0.0, -1
    best = 0.0
    best_idx = -1
    if window == 1:
        for idx, token in enumerate(tokens):
            ratio = SequenceMatcher(None, seed_phrase, token).ratio()
            if ratio > best:
                best = ratio
                best_idx = idx
        return best, best_idx
    limit = max(0, len(tokens) - window + 1)
    for idx in range(limit):
        candidate = " ".join(tokens[idx: idx + window])
        ratio = SequenceMatcher(None, seed_phrase, candidate).ratio()
        if ratio > best:
            best = ratio
            best_idx = idx
    return best, best_idx


def _candidate_from_window(raw_tokens: list[str], start_idx: int, window: int) -> str | None:
    if start_idx < 0 or window <= 0 or not raw_tokens:
        return None
    end_idx = min(len(raw_tokens), start_idx + window)
    if start_idx >= end_idx:
        return None
    candidate = " ".join(raw_tokens[start_idx:end_idx]).strip()
    if len(candidate) < 3:
        return None
    if len(candidate) > 80:
        candidate = candidate[:80].strip()
    return candidate or None


def _extract_tiktok_publication_urls(embedded: dict | list | None, limit: int) -> list[str]:
    if not embedded or limit <= 0:
        return []
    urls: list[str] = []
    seen: set[str] = set()

    def _add(author: str, item_id: str) -> None:
        if not author or not item_id:
            return
        url = f"https://www.tiktok.com/@{author}/video/{item_id}"
        if url in seen:
            return
        seen.add(url)
        urls.append(url)

    def _coerce_id(value) -> str | None:
        if value is None:
            return None
        if isinstance(value, int):
            return str(value)
        if isinstance(value, str):
            raw = value.strip()
            return raw if raw.isdigit() else None
        return None

    def _collect_from(payload: dict) -> None:
        item_module = payload.get("ItemModule")
        if not isinstance(item_module, dict):
            item_module = payload.get("itemModule")
        if isinstance(item_module, dict):
            for value in item_module.values():
                if not isinstance(value, dict):
                    continue
                item_id = _coerce_id(value.get("id") or value.get("itemId"))
                author = value.get("author")
                if isinstance(author, dict):
                    author = author.get("uniqueId") or author.get("unique_id") or author.get("id")
                if not author:
                    author = value.get("authorName") or value.get("authorId")
                if item_id and author:
                    _add(str(author), str(item_id))
                if len(urls) >= limit:
                    return

    def _walk(node, depth: int) -> None:
        if len(urls) >= limit or depth > 6:
            return
        if isinstance(node, dict):
            # Fallback: look for typical aweme structures
            item_id = _coerce_id(node.get("id") or node.get("aweme_id") or node.get("itemId"))
            author = None
            author_obj = node.get("author") or node.get("authorInfo") or node.get("author_info")
            if isinstance(author_obj, dict):
                author = author_obj.get("uniqueId") or author_obj.get("unique_id") or author_obj.get("id")
            if not author:
                author = node.get("authorName") or node.get("authorId")
            if item_id and author:
                _add(str(author), str(item_id))
            for value in node.values():
                _walk(value, depth + 1)
            return
        if isinstance(node, list):
            for value in node:
                _walk(value, depth + 1)
                if len(urls) >= limit:
                    break
            return

    if isinstance(embedded, list):
        for item in embedded:
            if not isinstance(item, dict):
                continue
            _collect_from(item)
            _walk(item, 0)
            if len(urls) >= limit:
                break
    elif isinstance(embedded, dict):
        _collect_from(embedded)
        _walk(embedded, 0)
    return urls


def _extract_x_publication_urls(payload: dict | list | None, limit: int) -> list[str]:
    if not payload or limit <= 0:
        return []
    urls: list[str] = []
    seen: set[str] = set()

    def _coerce_id(value) -> str | None:
        if value is None:
            return None
        if isinstance(value, int):
            return str(value)
        if isinstance(value, str):
            raw = value.strip()
            return raw if raw.isdigit() else None
        return None

    def _extract_screen_name(node: dict) -> str | None:
        direct = node.get("screen_name")
        if isinstance(direct, str) and direct:
            return direct
        legacy = node.get("legacy")
        if isinstance(legacy, dict):
            sn = legacy.get("screen_name")
            if isinstance(sn, str) and sn:
                return sn
        user = node.get("user")
        if isinstance(user, dict):
            sn = user.get("screen_name")
            if isinstance(sn, str) and sn:
                return sn
        core = node.get("core")
        if isinstance(core, dict):
            user_results = core.get("user_results")
            if isinstance(user_results, dict):
                result = user_results.get("result")
                if isinstance(result, dict):
                    legacy = result.get("legacy")
                    if isinstance(legacy, dict):
                        sn = legacy.get("screen_name")
                        if isinstance(sn, str) and sn:
                            return sn
                    sn = result.get("screen_name")
                    if isinstance(sn, str) and sn:
                        return sn
        return None

    def visit(node, depth: int) -> None:
        if len(urls) >= limit or depth > 6:
            return
        if isinstance(node, dict):
            entry_id = node.get("entryId") or node.get("entry_id")
            if isinstance(entry_id, str):
                match = _X_ENTRY_TWEET_RE.search(entry_id)
                if match:
                    tweet_id = match.group(1)
                    url = f"https://x.com/i/status/{tweet_id}"
                    if url not in seen:
                        seen.add(url)
                        urls.append(url)
                        if len(urls) >= limit:
                            return
            tweet_id = _coerce_id(node.get("rest_id") or node.get("id_str") or node.get("tweetId"))
            if tweet_id:
                screen = _extract_screen_name(node)
                if screen:
                    url = f"https://x.com/{screen}/status/{tweet_id}"
                else:
                    url = f"https://x.com/i/status/{tweet_id}"
                if url not in seen:
                    seen.add(url)
                    urls.append(url)
                    if len(urls) >= limit:
                        return
            for value in node.values():
                visit(value, depth + 1)
            return
        if isinstance(node, list):
            for value in node:
                visit(value, depth + 1)
                if len(urls) >= limit:
                    break
            return

    visit(payload, 0)
    if len(urls) < limit:
        extra = _extract_x_status_urls_from_text(
            json.dumps(payload, ensure_ascii=False),
            base_url="https://x.com",
            limit=limit - len(urls),
        )
        for value in extra:
            if value in seen:
                continue
            seen.add(value)
            urls.append(value)
            if len(urls) >= limit:
                break
    return urls


def _extract_x_status_urls_from_text(text: str, base_url: str, limit: int) -> list[str]:
    if not text or limit <= 0:
        return []
    cleaned = text.replace("\\u002F", "/").replace("\\/", "/")
    matches = _X_STATUS_URL_RE.findall(cleaned)
    if not matches:
        return []
    urls: list[str] = []
    seen: set[str] = set()
    for value in matches:
        if value.startswith("/"):
            value = urljoin(base_url, value)
        if value in seen:
            continue
        seen.add(value)
        urls.append(value)
        if len(urls) >= limit:
            break
    return urls


def _extract_x_status_urls_from_html(html: str, base_url: str, limit: int) -> list[str]:
    return _extract_x_status_urls_from_text(html, base_url=base_url, limit=limit)


def _build_reddit_json_url(url: str) -> str | None:
    if not url:
        return None
    try:
        parsed = urlparse(url)
    except Exception:
        return None
    host = (parsed.netloc or "").lower()
    if host not in ("reddit.com", "www.reddit.com", "old.reddit.com", "m.reddit.com"):
        return None
    path = parsed.path or "/"
    if not _REDDIT_POST_PATH_RE.match(path):
        return None
    parts = [segment for segment in path.split("/") if segment]
    if len(parts) < 4:
        return None
    post_parts = parts[:5] if len(parts) >= 5 else parts[:4]
    json_path = "/" + "/".join(post_parts) + "/.json"
    return f"https://www.reddit.com{json_path}?raw_json=1"


def _fetch_reddit_post_json_fallback(
    *,
    client_pool: "ThreadLocalClient",
    page_url: str,
    timeout_s: float,
    max_bytes: int,
) -> tuple[dict | list | None, str | None]:
    json_url = _build_reddit_json_url(page_url)
    if not json_url:
        return None, None
    client = client_pool.get()
    try:
        resp = client.get(json_url, timeout=max(5.0, min(20.0, float(timeout_s or 10.0))))
    except Exception:
        return None, json_url
    if resp.status_code != 200:
        return None, json_url
    content_type = (resp.headers.get("content-type") or "").lower()
    if "json" not in content_type:
        return None, json_url
    body = resp.content or b""
    if not body or len(body) > max(100_000, int(max_bytes or 0)):
        return None, json_url
    try:
        payload = resp.json()
    except Exception:
        return None, json_url
    if isinstance(payload, (dict, list)):
        return payload, json_url
    return None, json_url


def _resolve_crawl_mode(engine, default: str) -> str:
    try:
        with engine.begin() as conn:
            value = conn.execute(
                text("SELECT crawl_mode FROM crawler_state WHERE id = 1")
            ).scalar()
        return _normalize_crawl_mode(value, default)
    except Exception:
        return _normalize_crawl_mode(default, "all")


def _resolve_social_submode(engine, default: str) -> str:
    try:
        with engine.begin() as conn:
            value = conn.execute(
                text("SELECT social_submode FROM crawler_state WHERE id = 1")
            ).scalar()
        return _normalize_social_submode(value, default)
    except Exception:
        return _normalize_social_submode(default, "default")


def _resolve_lead_submode(engine) -> str:
    """Retourne 'b2b' ou 'b2c' pour le mode lead_generator (sans normalisation)."""
    try:
        with engine.begin() as conn:
            value = conn.execute(
                text("SELECT social_submode FROM crawler_state WHERE id = 1")
            ).scalar()
        raw = str(value or "").strip().lower()
        return raw if raw in ("b2b", "b2c") else "b2b"
    except Exception:
        return "b2b"


def _resolve_seed_platforms(engine, default: list[str]) -> list[str]:
    try:
        with engine.begin() as conn:
            value = conn.execute(
                text("SELECT seed_platforms FROM crawler_state WHERE id = 1")
            ).scalar()
        if value is None:
            return list(default)
        if isinstance(value, list):
            values = [str(item).strip() for item in value if str(item).strip()]
        elif isinstance(value, str):
            # Try JSON array first (SQLite returns JSON columns as strings via raw SQL)
            try:
                parsed = json.loads(value)
                if isinstance(parsed, list):
                    values = [str(item).strip() for item in parsed if str(item).strip()]
                else:
                    values = [str(parsed).strip()] if str(parsed).strip() else []
            except (json.JSONDecodeError, ValueError):
                # Fall back to CSV format (e.g. "x,instagram")
                values = [item.strip() for item in value.split(",") if item.strip()]
        else:
            return list(default)
        return values
    except Exception:
        return list(default)


def _seed_platform_registrable_domains(platforms: list[str]) -> list[str]:
    """Return the registrable domains stored in the DB for the given seed platforms."""
    domains: list[str] = []
    for p in platforms:
        domains.extend(PLATFORM_REGISTRABLE_DOMAINS.get(p, []))
    return domains


def _resolve_compliance_mode(engine, default: str) -> str:
    try:
        with engine.begin() as conn:
            value = conn.execute(
                text("SELECT compliance_mode FROM crawler_state WHERE id = 1")
            ).scalar()
        return _normalize_compliance_mode(value, default)
    except Exception:
        return _normalize_compliance_mode(default, "compliance_first")


def _normalize_control_status(value: str | None, default: str) -> str:
    if value is None or not str(value).strip():
        value = default
    raw = str(value).strip().lower()
    if raw in ("pause", "paused", "hold", "sleep"):
        return "pause"
    if raw in ("stop", "stopped", "halt", "shutdown"):
        return "stop"
    return "run"


def _resolve_control_status(engine, default: str) -> str:
    try:
        with engine.begin() as conn:
            value = conn.execute(
                text("SELECT control_status FROM crawler_state WHERE id = 1")
            ).scalar()
        return _normalize_control_status(value, default)
    except Exception:
        return _normalize_control_status(default, "run")


def _consume_bootstrap_request(engine) -> bool:
    try:
        with engine.begin() as conn:
            value = conn.execute(
                text("SELECT bootstrap_requested_at FROM crawler_state WHERE id = 1")
            ).scalar()
            if value is None:
                return False
            conn.execute(
                text("UPDATE crawler_state SET bootstrap_requested_at = NULL WHERE id = 1")
            )
        return True
    except Exception:
        return False


def _prepare_bootstrap_urls_source(
    seed_urls: list[dict] | None,
    fallback_urls: list[str],
) -> list[dict]:
    urls_source: list[dict] = []
    if seed_urls is not None:
        for item in seed_urls:
            if isinstance(item, str):
                urls_source.append({"url": item})
            elif isinstance(item, dict):
                urls_source.append(item)
        return urls_source
    if fallback_urls:
        return [{"url": url} for url in fallback_urls]
    return []


def _bootstrap_frontier(
    engine,
    config: CrawlerConfig,
    run_id: int,
    mode: str,
    compliance_mode: str,
    robots_cache: RobotsCache,
    client_pool: ThreadLocalClient,
    record_run: bool,
    seed_urls: list[dict] | None = None,
) -> int:
    urls_source = _prepare_bootstrap_urls_source(seed_urls, config.bootstrap_urls)
    if not urls_source:
        return 0
    now = datetime.utcnow()
    inserted = 0
    added_urls: list[dict] = []
    with engine.begin() as conn:
        for seed in urls_source:
            url = seed.get("url") if isinstance(seed, dict) else None
            if not url:
                continue
            canon = canonicalize_url(url)
            domain = get_domain(canon)
            registrable = get_registrable_domain(domain)
            platform = seed.get("platform") if isinstance(seed, dict) else None
            if platform:
                platform = str(platform).strip().lower()
            if not platform:
                platform = guess_platform(domain)
            if mode == "social_only" and platform is None:
                continue
            if mode == "non_social_only" and platform is not None:
                continue
            if compliance_mode == "compliance_first":
                rules = fetch_robots(client_pool.get(), robots_cache, domain, config.robots_max_redirects)
                if not rules.is_allowed(config.user_agent, canon):
                    continue
            priority = seed.get("priority") if isinstance(seed, dict) else None
            if not isinstance(priority, int):
                priority = config.platform_priorities.get(platform or "", config.bootstrap_priority)
            source = seed.get("source") if isinstance(seed, dict) else None
            if not source:
                source = f"bootstrap:{platform}" if platform else "bootstrap"
            resettable_statuses = (
                "'BLOCKED_ROBOTS', 'ERROR', 'SKIPPED_MODE', 'FETCHED'"
                if record_run
                else "'BLOCKED_ROBOTS', 'ERROR', 'SKIPPED_MODE'"
            )
            result = conn.execute(
                text(
                    f"""
                    INSERT INTO frontier_urls
                      (url, url_hash, domain, registrable_domain, source, sources,
                       priority, depth, discovered_at, status, redirect_chain, crawl_id)
                    VALUES
                      (:url, :url_hash, :domain, :registrable_domain, :source, :sources,
                       :priority, 0, :discovered_at, 'NEW', :redirect_chain, :crawl_id)
                    ON CONFLICT (url_hash) DO UPDATE SET
                      url=EXCLUDED.url,
                      domain=EXCLUDED.domain,
                      registrable_domain=EXCLUDED.registrable_domain,
                      source=EXCLUDED.source,
                      sources=EXCLUDED.sources,
                      priority=EXCLUDED.priority,
                      depth=0,
                      discovered_at=EXCLUDED.discovered_at,
                      status='NEW',
                      error=NULL,
                      crawl_id=EXCLUDED.crawl_id
                    WHERE frontier_urls.status IN ({resettable_statuses})
                    """
                ),
                {
                    "url": canon,
                    "url_hash": url_hash(canon),
                    "domain": domain,
                    "registrable_domain": registrable,
                    "source": source,
                    "sources": json.dumps([source]),
                    "priority": priority,
                    "discovered_at": now,
                    "redirect_chain": json.dumps([]),
                    "crawl_id": run_id,
                },
            )
            if result.rowcount:
                inserted += 1
                added_urls.append(
                    {
                        "url": canon,
                        "platform": platform,
                        "priority": priority,
                        "source": source,
                    }
                )
        if inserted:
            update_state(
                conn,
                status="RUNNING",
                last_heartbeat=now,
                last_status="SEEDING",
                last_message="bootstrap_seeded",
                current_run_id=run_id,
            )
            log_event(conn, None, None, "SEEDING", f"bootstrap_seeded:{inserted}", run_id)
        else:
            update_state(
                conn,
                status="IDLE",
                last_heartbeat=now,
                last_status="SEEDING",
                last_message="bootstrap_blocked_or_duplicate",
                current_run_id=run_id,
            )
        # record bootstrap runs outside this transaction
    if record_run:
        try:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        """
                        INSERT INTO bootstrap_runs (crawl_id, inserted_count, urls)
                        VALUES (:crawl_id, :inserted_count, :urls)
                        """
                    ),
                    {
                        "crawl_id": run_id,
                        "inserted_count": len(added_urls),
                        "urls": json.dumps(added_urls),
                    },
                )
        except Exception:
            logger.exception("Failed to record bootstrap run")
    return inserted


def _skip_row(conn, *, row_id: int, url: str, domain: str, run_id: int, reason: str) -> None:
    conn.execute(
        text(
            """
            UPDATE frontier_urls
            SET status='SKIPPED_MODE', error=:err, last_fetch_at=:ts, crawl_id=:crawl_id
            WHERE id=:id
            """
        ),
        {
            "id": row_id,
            "err": reason,
            "ts": datetime.utcnow(),
            "crawl_id": run_id,
        },
    )
    update_state(
        conn,
        status="RUNNING",
        last_heartbeat=datetime.utcnow(),
        last_url=url,
        last_domain=domain,
        last_status="SKIPPED_MODE",
        last_http_status=None,
        last_message=reason,
        current_run_id=run_id,
    )
    log_event(conn, url, domain, "SKIPPED_MODE", reason, run_id)


@dataclass
class CrawlMetrics:
    config: CrawlerConfig
    count: int = 0
    errors: int = 0
    rendered: int = 0
    empty_html: int = 0
    blocked: int = 0
    skipped: int = 0
    platform_counts: dict[str, int] = field(default_factory=dict)
    platform_blocked: dict[str, int] = field(default_factory=dict)
    platform_empty: dict[str, int] = field(default_factory=dict)
    db_batch_s: float = 0.0
    db_pre_s: float = 0.0
    robots_s: float = 0.0
    delay_s: float = 0.0
    http_s: float = 0.0
    parse_s: float = 0.0
    db_post_s: float = 0.0
    total_s: float = 0.0
    last_log_s: float = field(default_factory=time.perf_counter)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    def _reset_locked(self) -> None:
        self.count = 0
        self.errors = 0
        self.rendered = 0
        self.empty_html = 0
        self.blocked = 0
        self.skipped = 0
        self.platform_counts.clear()
        self.platform_blocked.clear()
        self.platform_empty.clear()
        self.db_batch_s = 0.0
        self.db_pre_s = 0.0
        self.robots_s = 0.0
        self.delay_s = 0.0
        self.http_s = 0.0
        self.parse_s = 0.0
        self.db_post_s = 0.0
        self.total_s = 0.0
        self.last_log_s = time.perf_counter()

    def add_db_batch(self, elapsed_s: float) -> None:
        if elapsed_s <= 0:
            return
        with self._lock:
            self.db_batch_s += elapsed_s

    def record(
        self,
        *,
        total_s: float,
        db_pre_s: float,
        robots_s: float,
        delay_s: float,
        http_s: float,
        parse_s: float,
        db_post_s: float,
        error: bool,
        rendered: bool = False,
        empty_html: bool = False,
        blocked: bool = False,
        skipped: bool = False,
        platform: str | None = None,
    ) -> None:
        with self._lock:
            self.count += 1
            if error:
                self.errors += 1
            if rendered:
                self.rendered += 1
            if empty_html:
                self.empty_html += 1
            if blocked:
                self.blocked += 1
            if skipped:
                self.skipped += 1
            if platform:
                self.platform_counts[platform] = self.platform_counts.get(platform, 0) + 1
                if blocked:
                    self.platform_blocked[platform] = self.platform_blocked.get(platform, 0) + 1
                if empty_html:
                    self.platform_empty[platform] = self.platform_empty.get(platform, 0) + 1
            self.total_s += total_s
            self.db_pre_s += db_pre_s
            self.robots_s += robots_s
            self.delay_s += delay_s
            self.http_s += http_s
            self.parse_s += parse_s
            self.db_post_s += db_post_s
            if self._should_log_locked():
                self._log_locked()

    def _should_log_locked(self) -> bool:
        if self.config.metrics_log_every <= 0:
            return False
        if self.count >= self.config.metrics_log_every:
            return True
        if self.count > 0 and (time.perf_counter() - self.last_log_s) >= self.config.metrics_log_min_s:
            return True
        return False

    def _log_locked(self) -> None:
        wall_s = time.perf_counter() - self.last_log_s
        if wall_s <= 0:
            wall_s = 1e-6
        denom = self.count if self.count > 0 else 1
        platform_summary = _format_top(self.platform_counts)
        blocked_summary = _format_top(self.platform_blocked)
        empty_summary = _format_top(self.platform_empty)
        logger.info(
            "metrics urls=%d errors=%d rendered=%d empty=%d blocked=%d skipped=%d wall=%.1fs rate=%.2f/s "
            "avg_total=%.3fs avg_http=%.3fs avg_parse=%.3fs "
            "avg_db_pre=%.3fs avg_db_post=%.3fs avg_db_batch=%.3fs "
            "avg_robots=%.3fs avg_delay=%.3fs platforms=%s blocked_by_platform=%s empty_by_platform=%s",
            self.count,
            self.errors,
            self.rendered,
            self.empty_html,
            self.blocked,
            self.skipped,
            wall_s,
            self.count / wall_s,
            self.total_s / denom,
            self.http_s / denom,
            self.parse_s / denom,
            self.db_pre_s / denom,
            self.db_post_s / denom,
            self.db_batch_s / denom,
            self.robots_s / denom,
            self.delay_s / denom,
            platform_summary,
            blocked_summary,
            empty_summary,
        )
        self._reset_locked()


class HostRateLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._host_locks: dict[str, threading.Lock] = {}
        self._next_allowed: dict[str, float] = {}

    def wait(self, host: str, delay_s: float) -> float:
        with self._lock:
            host_lock = self._host_locks.get(host)
            if host_lock is None:
                host_lock = threading.Lock()
                self._host_locks[host] = host_lock
        with host_lock:
            now = time.time()
            next_allowed = self._next_allowed.get(host, 0.0)
            sleep_for = max(0.0, next_allowed - now)
            if sleep_for > 0:
                time.sleep(sleep_for)
            self._next_allowed[host] = time.time() + delay_s
            return sleep_for


class ThreadLocalClient:
    def __init__(self, config: CrawlerConfig) -> None:
        self._config = config
        self._local = threading.local()
        self._clients: list[httpx.Client] = []
        self._lock = threading.Lock()

    def get(self) -> httpx.Client:
        client = getattr(self._local, "client", None)
        if client is None:
            client = httpx.Client(
                timeout=self._config.timeout_s,
                headers={"User-Agent": self._config.user_agent},
                transport=httpx.HTTPTransport(http1=True, http2=False),
            )
            with self._lock:
                self._clients.append(client)
            self._local.client = client
        return client

    def close_all(self) -> None:
        with self._lock:
            clients = list(self._clients)
            self._clients.clear()
        for client in clients:
            client.close()


def fetch_robots(
    client: httpx.Client, cache: RobotsCache, host: str, max_redirects: int
) -> RobotExclusionRulesParser:
    cached = cache.get(host)
    if cached:
        return cached.rules

    rules = RobotExclusionRulesParser()
    url = f"http://{host}/robots.txt"
    seen: set[str] = set()
    for _ in range(max_redirects + 1):
        if url in seen:
            break
        seen.add(url)
        try:
            resp = client.get(url, timeout=10.0, follow_redirects=False)
        except httpx.HTTPError:
            rules.parse("")
            cache.set(host, rules)
            return rules
        if resp.status_code in (301, 302, 303, 307, 308):
            location = resp.headers.get("location")
            if not location:
                break
            url = urljoin(url, location)
            continue
        if resp.status_code == 200:
            rules.parse(resp.text)
        else:
            rules.parse("")
        cache.set(host, rules)
        return rules

    rules.parse("")
    cache.set(host, rules)
    return rules


def update_state(conn, **kwargs) -> None:
    fields = ", ".join(f"{key}=:{key}" for key in kwargs.keys())
    params = {**kwargs, "id": 1}
    lock_acquired = False
    try:
        lock_acquired = conn.execute(
            text("SELECT pg_try_advisory_lock(:key)"), {"key": 987654321}
        ).scalar()
        if not lock_acquired:
            return
        conn.execute(
            text(
                f"""
                INSERT INTO crawler_state (id, {", ".join(kwargs.keys())})
                VALUES (:id, {", ".join(f":{k}" for k in kwargs.keys())})
                ON CONFLICT (id) DO UPDATE SET {fields}
                """
            ),
            params,
        )
    finally:
        if lock_acquired:
            conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": 987654321})


def log_event(
    conn, url: str | None, domain: str | None, status: str, message: str | None, run_id: int | None
) -> None:
    conn.execute(
        text(
            """
            INSERT INTO crawler_logs (url, domain, status, message, crawl_id)
            VALUES (:url, :domain, :status, :message, :crawl_id)
            """
        ),
        {"url": url, "domain": domain, "status": status, "message": message, "crawl_id": run_id},
    )
    if _should_cleanup_logs():
        conn.execute(
            text(
                """
                DELETE FROM crawler_logs
                WHERE id NOT IN (
                    SELECT id FROM crawler_logs ORDER BY created_at DESC LIMIT 200
                )
                """
            )
        )


def start_run(conn) -> int:
    return conn.execute(
        text(
            """
            INSERT INTO crawl_runs
                (status, started_at, message, urls_fetched, urls_discovered, pages_indexed)
            VALUES
                ('RUNNING', :ts, 'crawler_start', 0, 0, 0)
            RETURNING id
            """
        ),
        {"ts": datetime.utcnow()},
    ).scalar_one()


def update_run_counts(
    conn, run_id: int, fetched_delta: int = 0, discovered_delta: int = 0, pages_delta: int = 0
) -> None:
    conn.execute(
        text(
            """
            UPDATE crawl_runs
            SET urls_fetched = urls_fetched + :fetched,
                urls_discovered = urls_discovered + :discovered,
                pages_indexed = pages_indexed + :pages
            WHERE id = :id
            """
        ),
        {
            "id": run_id,
            "fetched": fetched_delta,
            "discovered": discovered_delta,
            "pages": pages_delta,
        },
    )


def finish_run(conn, run_id: int, status: str, message: str | None = None) -> None:
    conn.execute(
        text(
            """
            UPDATE crawl_runs
            SET status=:status, ended_at=:ts, message=:message
            WHERE id=:id
            """
        ),
        {"id": run_id, "status": status, "ts": datetime.utcnow(), "message": message},
    )


def process_row(
    row,
    *,
    engine,
    config: CrawlerConfig,
    robots_cache: RobotsCache,
    limiter: HostRateLimiter,
    metrics: CrawlMetrics,
    client_pool: ThreadLocalClient,
    fetcher: Fetcher,
    effective_mode: str,
    social_submode: str,
    compliance_mode: str,
    seed_keywords: list[dict],
    run_id: int,
    lead_submode: str = "b2b",
) -> None:
    row_start = time.perf_counter()
    db_pre_s = 0.0
    robots_s = 0.0
    delay_s = 0.0
    http_s = 0.0
    parse_s = 0.0
    db_post_s = 0.0
    had_error = False
    rendered = False
    empty_html = False
    blocked = False
    blocked_reason: str | None = None
    skipped = False
    stored_page = False
    seed_alias_candidates: list[dict] = []

    url = row["url"]
    canon = canonicalize_url(url)
    page_domain = get_domain(canon)
    platform = guess_platform(page_domain)
    try:
        source = row.get("source") if isinstance(row, dict) else row["source"]
    except Exception:
        source = None
    platform_handler = get_platform_handler(platform)
    if platform_handler is not None:
        canon = canonicalize_url(platform_handler.normalize_link(canon))
        page_domain = get_domain(canon)
        platform = guess_platform(page_domain)
        platform_handler = get_platform_handler(platform)
    host = urlparse(canon).netloc
    page_registrable = get_registrable_domain(page_domain)
    social_kind = platform_handler.classify_url(canon) if platform_handler is not None else "other"
    store_page = True
    require_key_match = _seed_source_requires_key(str(source or ""))

    try:
        if _should_skip_url(canon, platform):
            skipped = True
            with engine.begin() as conn:
                _skip_row(
                    conn,
                    row_id=row["id"],
                    url=canon,
                    domain=page_domain,
                    run_id=run_id,
                    reason="filter_404",
                )
            return
        if (
            effective_mode == "social_only"
            and social_submode == "seed_based"
            and not _seed_source_allowed_for_platform(platform, str(source or ""))
        ):
            skipped = True
            with engine.begin() as conn:
                _skip_row(
                    conn,
                    row_id=row["id"],
                    url=canon,
                    domain=page_domain,
                    run_id=run_id,
                    reason="seed_combo_filtered",
                )
            return
        if effective_mode != "all":
            is_social = platform is not None
            if effective_mode == "social_only" and not is_social:
                skipped = True
                with engine.begin() as conn:
                    _skip_row(
                        conn,
                        row_id=row["id"],
                        url=canon,
                        domain=page_domain,
                        run_id=run_id,
                        reason="mode_non_social",
                    )
                return
            if effective_mode == "non_social_only" and is_social:
                skipped = True
                with engine.begin() as conn:
                    _skip_row(
                        conn,
                        row_id=row["id"],
                        url=canon,
                        domain=page_domain,
                        run_id=run_id,
                        reason="mode_social",
                    )
                return
        if effective_mode == "social_only" and platform is not None and social_kind == "other":
            skipped = True
            with engine.begin() as conn:
                _skip_row(
                    conn,
                    row_id=row["id"],
                    url=canon,
                    domain=page_domain,
                    run_id=run_id,
                    reason="mode_non_content",
                )
            return
        if effective_mode == "social_only" and platform is not None:
            if social_kind == "other":
                skipped = True
                with engine.begin() as conn:
                    _skip_row(
                        conn,
                        row_id=row["id"],
                        url=canon,
                        domain=page_domain,
                        run_id=run_id,
                        reason="non_publication",
                    )
                return
            store_page = social_kind == "publication"
        db_pre_start = time.perf_counter()
        with engine.begin() as conn:
            update_state(
                conn,
                status="RUNNING",
                last_heartbeat=datetime.utcnow(),
                last_url=canon,
                last_domain=page_domain,
                last_status="FETCHING",
                last_http_status=None,
                last_message="fetching",
                current_run_id=run_id,
            )
            log_event(conn, canon, page_domain, "FETCHING", "fetching", run_id)
        db_pre_s += time.perf_counter() - db_pre_start

        if compliance_mode == "compliance_first":
            client = client_pool.get()
            robots_start = time.perf_counter()
            rules = fetch_robots(client, robots_cache, host, config.robots_max_redirects)
            allowed = rules.is_allowed(config.user_agent, canon)
            robots_s += time.perf_counter() - robots_start

            if not allowed:
                blocked = True
                blocked_reason = "robots"
                db_post_start = time.perf_counter()
                with engine.begin() as conn:
                    conn.execute(
                        text(
                            """
                            UPDATE frontier_urls
                            SET status='BLOCKED_ROBOTS', last_fetch_at=:ts, crawl_id=:crawl_id
                            WHERE id=:id
                            """
                        ),
                        {"id": row["id"], "ts": datetime.utcnow(), "crawl_id": run_id},
                    )
                    update_run_counts(conn, run_id, fetched_delta=1)
                    update_state(
                        conn,
                        status="RUNNING",
                        last_heartbeat=datetime.utcnow(),
                        last_url=canon,
                        last_domain=page_domain,
                        last_status="BLOCKED_ROBOTS",
                        last_http_status=None,
                        last_message="blocked_by_robots",
                        current_run_id=run_id,
                    )
                    log_event(conn, canon, page_domain, "BLOCKED_ROBOTS", "blocked_by_robots", run_id)
                db_post_s += time.perf_counter() - db_post_start
                logger.info("Blocked by robots %s", canon)
                return

            crawl_delay = rules.get_crawl_delay(config.user_agent) or 0
            delay = max(config.per_host_delay_s, float(crawl_delay))
            delay_s += limiter.wait(host, delay)
        else:
            delay_s += limiter.wait(host, config.per_host_delay_s)

        use_browser = config.enable_browser and domain_matches(page_domain, config.browser_domains)
        if config.browser_exclude_domains and domain_matches(page_domain, config.browser_exclude_domains):
            use_browser = False

        result = fetcher.fetch(canon, use_browser=use_browser)
        http_s += result.fetch_s
        rendered = result.rendered

        parse_start = time.perf_counter()
        content_type = result.content_type or ""
        status_code = result.status_code
        final_url = result.final_url
        if final_url:
            final_canon = canonicalize_url(final_url)
            final_platform = guess_platform(get_domain(final_canon))
            final_handler = get_platform_handler(final_platform)
            if final_handler is not None:
                final_url = canonicalize_url(final_handler.normalize_link(final_canon))
            else:
                final_url = final_canon
        redirect_chain = result.redirect_chain

        raw_body = result.raw_html
        _maybe_report_auth_status(
            config=config,
            platform=platform,
            handler=platform_handler,
            result=result,
            requested_url=canon,
            raw_body=raw_body or "",
            force=str(source or "").startswith("auth_test:"),
        )
        is_xml = "xml" in content_type or canon.endswith(".xml")
        is_json = "json" in content_type or canon.endswith(".json")
        is_markup = "text/html" in content_type or is_xml or result.rendered
        is_discoverable = is_markup or is_json
        raw_html = raw_body
        if config.html_only and not is_discoverable:
            raw_html = None

        if raw_html and len(raw_html.encode("utf-8")) > config.max_bytes:
            raise ValueError("content_too_large")

        html_bytes = len(raw_html.encode("utf-8")) if raw_html else 0
        empty_html = raw_html is None or html_bytes < config.empty_html_bytes
        if status_code in (401, 403, 429, 503):
            blocked = True
            blocked_reason = f"status_{status_code}"
        elif raw_html and _looks_blocked_html(raw_html):
            blocked = True
            blocked_reason = "block_page"

        out_links: list[str] = []
        entities: dict = {}
        platform_links: list[str] = []
        platform_link_records: list[dict] = []
        soup = None
        if raw_body and is_markup and not is_xml:
            soup = build_html_soup(raw_body)
        link_limit = config.max_links_social if platform is not None else config.max_links_per_page
        def _merge_links(target: list[str], new_links: list[str]) -> None:
            if not new_links:
                return
            seen = set(target)
            for link in new_links:
                if link in seen:
                    continue
                target.append(link)
                seen.add(link)
                if len(target) >= link_limit:
                    break
        is_social_only = effective_mode == "social_only" and platform is not None
        if raw_body and is_discoverable:
            if is_xml and not result.rendered:
                out_links = extract_sitemap_links(
                    raw_body,
                    limit=config.max_sitemap_links,
                )
            if is_json:
                try:
                    json_body = json.loads(raw_body)
                except Exception:
                    json_body = None
                if json_body is not None:
                    if platform == "x":
                        x_links = _extract_x_publication_urls(json_body, limit=max(0, link_limit - len(out_links)))
                        _merge_links(out_links, x_links)
                    if platform == "tiktok":
                        tiktok_links = _extract_tiktok_publication_urls(
                            json_body, limit=max(0, link_limit - len(out_links))
                        )
                        _merge_links(out_links, tiktok_links)
                    if not (is_social_only and platform in ("x", "tiktok")):
                        json_links = extract_urls_from_entities(
                            json_body, limit=max(0, link_limit - len(out_links)), base_url=final_url
                        )
                        _merge_links(out_links, json_links)
            if is_markup:
                if not is_social_only:
                    html_links = extract_links(
                        raw_body,
                        base_url=final_url,
                        limit=max(0, link_limit - len(out_links)),
                        soup=soup,
                    )
                    _merge_links(out_links, html_links)
                elif platform == "x":
                    x_html_links = _extract_x_status_urls_from_html(
                        raw_body,
                        base_url=final_url,
                        limit=max(0, link_limit - len(out_links)),
                    )
                    _merge_links(out_links, x_html_links)
            if not is_xml and not is_json:
                entities = extract_social_entities(
                    raw_body,
                    base_url=final_url,
                    max_script_chars=config.max_embedded_json_chars,
                    include_embedded_json=config.extract_embedded_json,
                    soup=soup,
                )
                if platform == "tiktok":
                    tiktok_links = _extract_tiktok_publication_urls(
                        entities.get("embedded_json"),
                        limit=max(0, link_limit - len(out_links)),
                    )
                    _merge_links(out_links, tiktok_links)
                if platform == "x":
                    x_links = _extract_x_publication_urls(
                        entities.get("embedded_json"),
                        limit=max(0, link_limit - len(out_links)),
                    )
                    _merge_links(out_links, x_links)
                if platform == "facebook":
                    platform_link_records = extract_platform_link_records(
                        raw_body,
                        base_url=final_url,
                        platform=platform,
                        limit=max(0, link_limit - len(out_links)),
                        soup=soup,
                        network_json=result.network_json,
                    )
                    platform_links = [
                        str(item.get("url") or "").strip()
                        for item in platform_link_records
                        if isinstance(item, dict) and str(item.get("url") or "").strip()
                    ]
                else:
                    platform_links = extract_platform_links(
                        raw_body,
                        base_url=final_url,
                        platform=platform,
                        limit=max(0, link_limit - len(out_links)),
                        soup=soup,
                        network_json=result.network_json,
                    )
                _merge_links(out_links, platform_links)
                if not (is_social_only and platform in ("x", "tiktok")):
                    extra_links = extract_urls_from_entities(
                        entities, limit=max(0, link_limit - len(out_links)), base_url=final_url
                    )
                    _merge_links(out_links, extra_links)
        if result.dom_links:
            dom_links = result.dom_links
            if platform_handler is not None:
                dom_links = [platform_handler.normalize_dom_link(link) for link in dom_links]
            _merge_links(out_links, dom_links)
        if platform == "facebook" and getattr(result, "page_hints", None):
            _fb_cards = list((result.page_hints or {}).get("matched_card_links") or [])
            if _fb_cards:
                _merge_links(out_links, [str(u) for u in _fb_cards if str(u).strip().startswith("http")])
        if result.network_json:
            for payload in result.network_json:
                if platform == "tiktok":
                    tiktok_links = _extract_tiktok_publication_urls(
                        payload, limit=max(0, link_limit - len(out_links))
                    )
                    _merge_links(out_links, tiktok_links)
                if platform == "x":
                    x_links = _extract_x_publication_urls(payload, limit=max(0, link_limit - len(out_links)))
                    _merge_links(out_links, x_links)
                if not (is_social_only and platform in ("x", "tiktok")):
                    extra = extract_urls_from_entities(
                        payload, limit=max(0, link_limit - len(out_links)), base_url=final_url
                    )
                    _merge_links(out_links, extra)
                if len(out_links) >= link_limit:
                    break
        if platform == "facebook":
            _maybe_dump_facebook_search_debug_artifacts(
                config=config,
                final_url=final_url,
                requested_url=canon,
                raw_body=raw_body,
                out_links=out_links,
                result=result,
            )
        if platform == "reddit" and social_kind == "publication" and not is_json:
            needs_reddit_json = blocked or not entities.get("embedded_json")
            if needs_reddit_json:
                reddit_payload, reddit_json_url = _fetch_reddit_post_json_fallback(
                    client_pool=client_pool,
                    page_url=final_url,
                    timeout_s=config.timeout_s,
                    max_bytes=config.max_bytes,
                )
                if reddit_payload is not None:
                    embedded = entities.get("embedded_json")
                    if not isinstance(embedded, dict):
                        embedded = {}
                        entities["embedded_json"] = embedded
                    embedded["reddit_post_json"] = reddit_payload
                    entities["reddit_json_fallback"] = {
                        "used": True,
                        "url": reddit_json_url,
                    }
                    if blocked and blocked_reason == "block_page":
                        blocked = False
                        blocked_reason = "reddit_json_fallback"
        if platform:
            entities["platform"] = platform
        entities["fetch_mode"] = "browser" if result.rendered else "http"
        if result.dom_links:
            entities["dom_link_count"] = len(result.dom_links)
        if result.network_json:
            entities["network_json_count"] = len(result.network_json)
        if result.rendered:
            entities["rendered"] = True
        if getattr(result, "page_hints", None):
            entities["page_hints"] = dict(result.page_hints)
        if platform == "facebook" and platform_link_records:
            page_hints_value = entities.get("page_hints") if isinstance(entities.get("page_hints"), dict) else {}
            if not isinstance(page_hints_value, dict):
                page_hints_value = {}
            existing_records = page_hints_value.get("platform_link_contexts")
            if not isinstance(existing_records, list):
                existing_records = []
            for item in platform_link_records:
                if not isinstance(item, dict):
                    continue
                record = {
                    "url": str(item.get("url") or "").strip(),
                    "context": str(item.get("context") or "").strip(),
                    "source": str(item.get("source") or "").strip(),
                    "confidence": float(item.get("confidence") or 0.0),
                }
                if not record["url"]:
                    continue
                existing_records.append(record)
            if existing_records:
                page_hints_value["platform_link_contexts"] = existing_records[:200]
                entities["page_hints"] = page_hints_value
        entities["fetch"] = {
            "status_code": status_code,
            "content_type": content_type,
            "html_bytes": html_bytes,
            "empty_html": empty_html,
            "blocked": blocked,
            "blocked_reason": blocked_reason,
        }
        entities["coverage"] = {
            "platform": platform,
            "has_meta": bool(entities.get("meta")),
            "has_json_ld": bool(entities.get("json_ld")),
            "has_embedded_json": bool(entities.get("embedded_json")),
        }
        platform_data = extract_platform_entities(
            entities,
            platform,
            source_url=final_url,
            raw_html=raw_body,
            network_json=result.network_json,
        )
        if platform_data:
            entities["platform_data"] = platform_data
            entities["coverage"]["has_platform_data"] = True
        else:
            entities["coverage"]["has_platform_data"] = False
        visible_text = _extract_visible_text_hints(soup, platform)
        if platform == "facebook":
            hint_blocks = []
            page_hints = result.page_hints if isinstance(getattr(result, "page_hints", None), dict) else {}
            raw_blocks = page_hints.get("text_blocks") if isinstance(page_hints, dict) else []
            raw_media_blocks = page_hints.get("media_text_blocks") if isinstance(page_hints, dict) else []
            if isinstance(raw_blocks, list):
                hint_blocks = [str(value).strip() for value in raw_blocks if str(value or "").strip()]
            if isinstance(raw_media_blocks, list):
                for value in raw_media_blocks:
                    cleaned = str(value or "").strip()
                    if cleaned and cleaned not in hint_blocks:
                        hint_blocks.append(cleaned)
            if hint_blocks:
                # Filter: if we have at least one long block (>50 chars), drop very short
                # blocks (<20 chars) which are likely commenter names or short reactions.
                if any(len(b) > 50 for b in hint_blocks):
                    hint_blocks = [b for b in hint_blocks if len(b) >= 20]
                entities["visible_text_blocks"] = hint_blocks
                merged_visible = "\n".join(hint_blocks[:12]).strip()
                if merged_visible:
                    # The Playwright JS extraction (hint_blocks) is scoped to the main
                    # post article and filters comment/feed noise via the DOM API.
                    # BeautifulSoup (visible_text) works on serialised HTML and often
                    # picks up comment authors, feed recommendations, and other UI
                    # elements that the JS already excluded.  When we have JS blocks,
                    # trust them exclusively and discard the BS output.
                    visible_text = merged_visible
        if visible_text:
            entities["visible_text"] = visible_text
        if platform == "facebook":
            page_hints = result.page_hints if isinstance(getattr(result, "page_hints", None), dict) else {}
            signal_meta = platform_data.get("signals") if isinstance(platform_data.get("signals"), dict) else {}
            entities["signal_trace"] = {
                "facebook": {
                    "search_cards": len(page_hints.get("search_cards") or []),
                    "search_link_contexts": len(page_hints.get("search_link_contexts") or []),
                    "platform_link_contexts": len(page_hints.get("platform_link_contexts") or []),
                    "matched_card_links": len(page_hints.get("matched_card_links") or []),
                    "clickthrough_links": len(page_hints.get("clickthrough_links") or []),
                    "text_blocks": len(page_hints.get("text_blocks") or []),
                    "media_text_blocks": len(page_hints.get("media_text_blocks") or []),
                    "media_images": len(page_hints.get("media_images") or []),
                    "media_videos": len(page_hints.get("media_videos") or []),
                    "network_images": len(page_hints.get("network_image_urls") or []),
                    "network_videos": len(page_hints.get("network_video_urls") or []),
                    "payload_texts": int(signal_meta.get("text_count") or 0),
                    "payload_captions": int(signal_meta.get("caption_count") or 0),
                    "payload_titles": int(signal_meta.get("title_count") or 0),
                    "payload_images": int(signal_meta.get("image_count") or 0),
                    "payload_videos": int(signal_meta.get("video_count") or 0),
                }
            }

        _is_fb_video_pub = (
            platform == "facebook"
            and social_kind == "publication"
            and (
                (urlparse(final_url or canon).path or "").lower().startswith(("/reel", "/watch", "/videos/"))
            )
        )
        image_ocr_text = ""
        video_ocr_text = ""
        region_ocr_text = ""
        page_ocr_text = ""
        if config.ocr_enabled and not _is_fb_video_pub and platform != "x":
            image_urls = _extract_seed_images(
                entities,
                soup=soup,
                base_url=final_url,
                platform=platform,
            )
            if image_urls:
                image_ocr_text = _maybe_run_ocr(
                    engine=engine,
                    config=config,
                    client_pool=client_pool,
                    image_urls=image_urls,
                    max_images_override=None,
                )
                if image_ocr_text:
                    image_ocr_text = _trim_seed_text(image_ocr_text)
        if config.ocr_enabled and not _is_fb_video_pub and platform != "x":
            region_blobs = list(getattr(result, "ocr_region_bytes", []) or [])
            if region_blobs:
                region_ocr_text = _maybe_run_ocr_from_blobs(
                    engine=engine,
                    config=config,
                    image_blobs=region_blobs,
                )
                if region_ocr_text:
                    region_ocr_text = _trim_seed_text(region_ocr_text)
                    entities["ocr_region_fallback"] = {
                        "used": True,
                        "regions": len(region_blobs),
                        "chars": len(region_ocr_text),
                    }
        if config.ocr_video_enabled and platform != "x":
            video_urls = _extract_seed_videos(
                entities,
                soup=soup,
                base_url=final_url,
                platform=platform,
            )
            if video_urls:
                video_ocr_text = _maybe_run_video_ocr(
                    engine=engine,
                    config=config,
                    client_pool=client_pool,
                    video_urls=video_urls,
                )
                if video_ocr_text:
                    video_ocr_text = _trim_seed_text(video_ocr_text)
        if config.ocr_enabled and not image_ocr_text and not region_ocr_text and not video_ocr_text:
            screenshot_bytes = getattr(result, "screenshot_bytes", None)
            # Do NOT run screenshot OCR on Facebook video/reel publication pages: the
            # screenshot captures the video player frame, producing garbled OCR noise.
            # Do NOT run screenshot OCR on X: the screenshot captures the full page
            # (tweet + replies + sidebar) and produces garbled noise since tweet text
            # is already extracted from network_json GraphQL responses.
            if screenshot_bytes and not _is_fb_video_pub and platform != "x":
                page_ocr_text = (extract_ocr_text(screenshot_bytes) or "").strip()
                if page_ocr_text:
                    page_ocr_text = _trim_seed_text(page_ocr_text)
                    entities["ocr_screenshot_fallback"] = {"used": True, "chars": len(page_ocr_text)}
        ocr_text = ""
        if image_ocr_text or region_ocr_text or video_ocr_text or page_ocr_text:
            ocr_text = _trim_seed_text(
                " ".join(
                    part
                    for part in (image_ocr_text, region_ocr_text, video_ocr_text, page_ocr_text)
                    if part
                )
            )
        ocr_text = filter_ocr_text(entities=entities, ocr_text=ocr_text)
        enrichment = build_page_enrichment(
            entities=entities,
            ocr_text=ocr_text,
            max_text_chars=_SEED_MAX_TEXT_CHARS,
            snippet_len=280,
        )
        enriched_title = enrichment.get("title")
        enriched_text = enrichment.get("text")
        enriched_snippet = enrichment.get("snippet")
        seed_based_info: dict = {}
        validation_record: dict[str, object] = {
            "status": "discovered" if social_kind == "publication" else "not_publication",
            "reason": None,
            "matched_on": None,
        }
        discovery_context = _seed_source_context(source)
        if discovery_context:
            entities["discovery_context"] = discovery_context
        if effective_mode == "social_only" and social_submode == "seed_based" and platform is not None:
            if store_page:
                seed_candidates = _extract_seed_text_candidates(
                    entities=entities,
                    url=canon,
                    soup=soup,
                    platform=platform,
                    source=source,
                )
                if image_ocr_text:
                    seed_candidates.append(("ocr_image", image_ocr_text))
                if region_ocr_text:
                    seed_candidates.append(("ocr_region", region_ocr_text))
                if video_ocr_text:
                    seed_candidates.append(("ocr_video", video_ocr_text))
                if page_ocr_text:
                    seed_candidates.append(("ocr_page", ocr_text or page_ocr_text))
                seed_based_info = _evaluate_seed_signals(
                    seed_candidates,
                    seed_keywords or [],
                    require_key=require_key_match,
                )
                seed_alias_candidates.extend(seed_based_info.pop("candidates", []))
                entities["seed_signal_trace"] = {
                    "signals": seed_based_info.get("signals") or [],
                    "matched_fields": seed_based_info.get("matched_fields") or [],
                    "rejected_reason": seed_based_info.get("rejected_reason"),
                }
                matched_on = str(seed_based_info.get("matched_on") or "")
                if seed_based_info.get("matched") and matched_on.startswith("ocr_"):
                    ocr_kind = matched_on.split("_", 1)[1]
                    chars = {
                        "image": len(image_ocr_text),
                        "region": len(region_ocr_text),
                        "video": len(video_ocr_text),
                        "page": len(page_ocr_text),
                    }.get(ocr_kind, 0)
                    seed_based_info["ocr"] = {"used": True, "type": ocr_kind, "chars": chars}
                    if ocr_kind == "video":
                        seed_based_info["ocr"]["every_s"] = config.ocr_video_every_s
                if seed_based_info.get("matched"):
                    entities["seed_based"] = seed_based_info
                    validation_record = {
                        "status": "validated",
                        "reason": None,
                        "matched_on": seed_based_info.get("matched_on"),
                        "signal_count": len(seed_based_info.get("signals") or []),
                        "search_context_only": set(seed_based_info.get("matched_fields") or [])
                        <= {"search_cards"},
                    }
                else:
                    if seed_based_info:
                        entities["seed_rejected"] = {
                            "reason": seed_based_info.get("rejected_reason") or "no_seed_signal",
                            "matched_on": seed_based_info.get("matched_on"),
                        }
                    validation_record = {
                        "status": "rejected",
                        "reason": seed_based_info.get("rejected_reason") or "no_seed_signal",
                        "matched_on": seed_based_info.get("matched_on"),
                        "signal_count": len(seed_based_info.get("signals") or []),
                    }
                    store_page = False
        entities["validation"] = validation_record
        parse_s += time.perf_counter() - parse_start

        db_post_start = time.perf_counter()
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    UPDATE frontier_urls
                    SET status='FETCHED', last_fetch_at=:ts, http_status=:status,
                        content_type=:ctype, final_url=:final_url, redirect_chain=:redirect_chain,
                        crawl_id=:crawl_id
                    WHERE id=:id
                    """
                ),
                {
                    "id": row["id"],
                    "ts": datetime.utcnow(),
                    "status": status_code,
                    "ctype": content_type,
                    "final_url": final_url,
                    "redirect_chain": json.dumps(redirect_chain),
                    "crawl_id": run_id,
                },
            )
            update_state(
                conn,
                status="RUNNING",
                last_heartbeat=datetime.utcnow(),
                last_url=canon,
                last_domain=page_domain,
                last_status="FETCHED",
                last_http_status=status_code,
                last_message=content_type,
                current_run_id=run_id,
            )
            log_event(conn, canon, page_domain, "FETCHED", content_type, run_id)
            if validation_record.get("status") == "rejected":
                rejected_reason = str(validation_record.get("reason") or "seed_rejected")
                conn.execute(
                    text(
                        """
                        UPDATE frontier_urls
                        SET error=:error
                        WHERE id=:id
                        """
                    ),
                    {"id": row["id"], "error": f"seed_rejected:{rejected_reason}"},
                )
                log_event(conn, canon, page_domain, "REJECTED_SEED", rejected_reason, run_id)

            link_rows: list[dict] = []
            filtered_links: list[str] = []
            seed_based_active = effective_mode == "social_only" and social_submode == "seed_based"
            allow_link_follow = True
            if seed_based_active:
                try:
                    source = row.get("source") if isinstance(row, dict) else row["source"]
                except Exception:
                    source = None
                source_str = str(source or "")
                if source_str.startswith("seed_based"):
                    # Search/discovery pages: always follow links to find publication candidates.
                    allow_link_follow = True
                elif source_str.startswith("seed_follow"):
                    # Publication pages discovered via seed: only propagate links if this
                    # page itself matched the seed keywords.  This stops irrelevant reply
                    # chains and off-topic threads from entering the frontier.
                    allow_link_follow = bool(seed_based_info and seed_based_info.get("matched"))
                else:
                    allow_link_follow = False
            if out_links and allow_link_follow:
                depth = int(row["depth"] or 0) + 1
                current_is_search = platform_handler.is_search_url(canon) if platform_handler else False
                search_link_contexts_raw = []
                platform_pub_urls: set[str] = set()
                platform_pub_contexts: dict[str, str] = {}
                if platform == "facebook":
                    page_hints_value = entities.get("page_hints") if isinstance(entities.get("page_hints"), dict) else {}
                    if isinstance(page_hints_value, dict):
                        search_link_contexts_raw = list(page_hints_value.get("search_link_contexts") or [])
                        platform_link_contexts_raw = page_hints_value.get("platform_link_contexts") or []
                        if isinstance(platform_link_contexts_raw, list):
                            search_link_contexts_raw.extend(platform_link_contexts_raw)
                            for _plc_item in platform_link_contexts_raw:
                                if isinstance(_plc_item, dict):
                                    _plc_url = canonicalize_url(str(_plc_item.get("url") or "").strip())
                                    if _plc_url:
                                        platform_pub_urls.add(_plc_url)
                                        _plc_ctx = str(_plc_item.get("context") or "").strip()
                                        if _plc_ctx:
                                            platform_pub_contexts[_plc_url] = _plc_ctx
                        # Also add matched_card_links (browser-extracted) to platform_pub_urls
                        # so they bypass the search_link_contexts filter downstream.
                        for _card_url in list(page_hints_value.get("matched_card_links") or []):
                            _card_url_str = canonicalize_url(str(_card_url or "").strip())
                            if _card_url_str:
                                platform_pub_urls.add(_card_url_str)
                search_link_contexts: dict[str, str] = {}
                if current_is_search and isinstance(search_link_contexts_raw, list):
                    for item in search_link_contexts_raw:
                        if not isinstance(item, dict):
                            continue
                        link_value = canonicalize_url(str(item.get("url") or "").strip())
                        if not link_value:
                            continue
                        context_value = _collapse_seed_text(
                            [
                                str(item.get("text") or ""),
                                str(item.get("aria") or ""),
                            ]
                        )
                        if not context_value and _looks_like_human_seed_context(str(item.get("context") or "")):
                            context_value = str(item.get("context") or "").strip()
                        if not context_value:
                            continue
                        search_link_contexts[link_value] = context_value
                discovered_at = datetime.utcnow()
                seen_links: set[str] = set()
                for link in out_links:
                    canon_link = canonicalize_url(link)
                    pre_platform = guess_platform(get_domain(canon_link))
                    pre_handler = get_platform_handler(pre_platform)
                    if pre_handler is not None:
                        canon_link = canonicalize_url(pre_handler.normalize_link(canon_link))
                    link_domain = get_domain(canon_link)
                    link_platform = guess_platform(link_domain)
                    link_handler = get_platform_handler(link_platform)
                    if _should_skip_url(canon_link, link_platform):
                        continue
                    if effective_mode == "social_only" and link_platform is None:
                        continue
                    if effective_mode == "non_social_only" and link_platform is not None:
                        continue
                    if effective_mode == "social_only" and link_platform is not None:
                        link_kind = _classify_social_url(canon_link, link_platform)
                        if seed_based_active:
                            if link_kind != "publication":
                                allow_search = False
                                if link_handler is not None:
                                    allow_search = link_handler.allow_seed_based_discovery(
                                        current_url=canon,
                                        link_url=canon_link,
                                        depth=depth,
                                        config=config,
                                    )
                                if not allow_search:
                                    continue
                            elif current_is_search and link_platform == "facebook" and search_link_contexts:
                                if canon_link not in search_link_contexts and canon_link not in platform_pub_urls:
                                    continue
                        else:
                            if link_kind != "publication":
                                if not _allow_social_expansion(link_kind, depth):
                                    continue
                    link_registrable = get_registrable_domain(link_domain)
                    if not config.follow_external and link_registrable != page_registrable:
                        continue
                    if canon_link in seen_links:
                        continue
                    if link_platform and link_platform in config.platform_priorities:
                        priority = config.platform_priorities[link_platform]
                    else:
                        priority = (
                            config.priority_same_domain
                            if link_registrable == page_registrable
                            else config.priority_external
                        )
                    # In seed_based mode, boost publication URLs found on search pages so
                    # they get crawled before additional search pages (which default to the
                    # same priority as the seed bootstrap URLs).
                    if seed_based_active and current_is_search and link_kind == "publication":
                        priority = max(priority, 80)
                    link_source = "lead_generator" if effective_mode == "lead_generator" else "followlinks"
                    if effective_mode == "lead_generator":
                        if lead_submode == "b2c":
                            _SOCIAL_SKIP = {"x.com", "twitter.com", "facebook.com", "instagram.com", "tiktok.com", "youtube.com", "linkedin.com", "pinterest.com", "t.co"}
                        else:
                            _SOCIAL_SKIP = {"x.com", "twitter.com", "reddit.com", "facebook.com", "instagram.com", "tiktok.com", "youtube.com", "linkedin.com", "pinterest.com", "t.co"}
                        if link_registrable in _SOCIAL_SKIP:
                            continue
                    if seed_based_active and allow_link_follow:
                        allow_search = False
                        if link_handler is not None and current_is_search:
                            allow_search = link_handler.allow_seed_based_discovery(
                                current_url=canon,
                                link_url=canon_link,
                                depth=depth,
                                config=config,
                            )
                        link_source = _inherit_seed_source(source, allow_search=allow_search)
                        if current_is_search and link_platform == "facebook":
                            discovery_context_value = search_link_contexts.get(canon_link) or platform_pub_contexts.get(canon_link, "")
                            # If context is absent or would fail human-seed check (e.g. JSON noise),
                            # fall back to the search query which IS the seed keyword.
                            if not discovery_context_value or not _looks_like_human_seed_context(discovery_context_value):
                                _m = re.search(r"[?&]q=([^&]+)", canon)
                                if _m:
                                    _q = unquote_plus(_m.group(1)).strip('"').strip()
                                    if _looks_like_human_seed_context(_q):
                                        discovery_context_value = _q
                            if discovery_context_value:
                                link_source = _seed_source_attach_context(link_source, discovery_context_value)
                    link_rows.append(
                        {
                            "url": canon_link,
                            "url_hash": url_hash(canon_link),
                            "domain": link_domain,
                            "registrable_domain": link_registrable,
                            "source": link_source,
                            "sources": json.dumps([link_source]),
                            "priority": priority,
                            "depth": depth,
                            "discovered_at": discovered_at,
                            "redirect_chain": json.dumps([]),
                            "crawl_id": run_id,
                        }
                    )
                    filtered_links.append(canon_link)
                    seen_links.add(canon_link)
                if link_rows:
                    conn.execute(
                        text(
                            """
                            INSERT INTO frontier_urls
                              (url, url_hash, domain, registrable_domain, source, sources,
                               priority, depth, discovered_at, status, redirect_chain, crawl_id)
                            VALUES
                              (:url, :url_hash, :domain, :registrable_domain, :source, :sources,
                               :priority, :depth, :discovered_at, 'NEW', :redirect_chain, :crawl_id)
                            ON CONFLICT (url_hash) DO NOTHING
                            """
                        ),
                        link_rows,
                    )
            pages_delta = 0
            store_publication = store_page
            if effective_mode == "lead_generator":
                store_publication = False
                # En mode lead_generator, créer le lead directement via l'API interne
                # B2B : Bing/Reddit sont des pages de découverte → skip
                # B2C : Bing est découverte, Reddit/Amazon sont des sources → créer lead
                _canon_domain = get_domain(canon) or ""
                if lead_submode == "b2c":
                    _is_discovery = any(
                        d in _canon_domain
                        for d in ("bing.com", "bing.net")
                    )
                else:
                    _is_discovery = any(
                        d in _canon_domain
                        for d in ("bing.com", "bing.net", "reddit.com", "redditinc.com", "redd.it")
                    )
                if (
                    not _is_discovery
                    and store_page
                    and status_code
                    and status_code < 400
                    and config.api_base
                    and run_id
                ):
                    try:
                        # B2C Reddit : extraire l'auteur depuis le HTML complet (avant troncature)
                        _text_for_lead = enriched_text or ""
                        _reddit_author_found = ""
                        if lead_submode == "b2c" and "reddit.com" in _canon_domain:
                            _reddit_author_m = re.search(
                                r'author="([A-Za-z0-9_\-]{3,30})"', raw_html or ""
                            )
                            if _reddit_author_m and _reddit_author_m.group(1) not in (
                                "AutoModerator", "[deleted]", "null"
                            ):
                                _reddit_author_found = _reddit_author_m.group(1)
                                _text_for_lead = f"[reddit_author:{_reddit_author_found}] " + _text_for_lead
                        _lead_client = internal_api_client(config, 10.0)
                        _lead_client.post(
                            f"{config.api_base}/api/leads/internal/from-crawl",
                            json={
                                "run_id": run_id,
                                "url": canon,
                                "domain": get_domain(canon),
                                "title": enriched_title or "",
                                "text": _text_for_lead[:8000],
                                "raw_html": (raw_html or "")[:20000],
                            },
                            timeout=8.0,
                        )
                        # B2C Reddit : injecter le profil utilisateur pour trouver son email
                        if lead_submode == "b2c" and _reddit_author_found:
                            _profile_url = f"https://www.reddit.com/user/{_reddit_author_found}/"
                            with engine.begin() as _conn:
                                _conn.execute(
                                    text("""
                                        INSERT INTO frontier_urls
                                          (url, url_hash, domain, registrable_domain, source, sources,
                                           priority, depth, discovered_at, status, redirect_chain, crawl_id)
                                        VALUES
                                          (:url, :hash, :domain, :reg, 'lead_generator',
                                           '["lead_generator"]'::jsonb, 80, 1, now(), 'NEW',
                                           '[]'::jsonb, :crawl_id)
                                        ON CONFLICT (url_hash) DO NOTHING
                                    """),
                                    {
                                        "url": _profile_url,
                                        "hash": url_hash(_profile_url),
                                        "domain": "www.reddit.com",
                                        "reg": "reddit.com",
                                        "crawl_id": run_id,
                                    },
                                )
                    except Exception:
                        pass
            if store_publication and effective_mode == "social_only" and platform is not None:
                if social_kind == "publication" and int(status_code or 0) >= 400:
                    store_publication = False
                if not (enriched_text or ocr_text) and not _allow_empty_publication_storage(
                    platform=platform,
                    social_kind=social_kind,
                    seed_based_info=seed_based_info,
                ):
                    store_publication = False
            if store_publication:
                hashed = url_hash(canon)
                domain = get_domain(canon)
                registrable = get_registrable_domain(domain)
                if seed_alias_candidates and effective_mode == "social_only" and social_submode == "seed_based":
                    _upsert_seed_alias_candidates(conn, seed_alias_candidates)
                conn.execute(
                    text(
                        """
                        INSERT INTO pages
                        (url, url_hash, final_url, domain, registrable_domain, fetched_at,
                         source, sources, http_status, content_type, raw_html, title, text, snippet, ocr_text,
                         out_links, entities, risk_reasons, crawl_id)
                        VALUES
                        (:url, :url_hash, :final_url, :domain, :registrable_domain, :fetched_at,
                         :source, :sources, :http_status, :content_type, :raw_html, :title, :text, :snippet, :ocr_text,
                         :out_links, :entities, :risk_reasons, :crawl_id)
                        ON CONFLICT (url_hash) DO UPDATE SET
                          fetched_at=EXCLUDED.fetched_at,
                          final_url=EXCLUDED.final_url,
                          http_status=EXCLUDED.http_status,
                          content_type=EXCLUDED.content_type,
                          raw_html=EXCLUDED.raw_html,
                          title=COALESCE(EXCLUDED.title, pages.title),
                          text=COALESCE(NULLIF(EXCLUDED.text, ''), pages.text),
                          snippet=COALESCE(NULLIF(EXCLUDED.snippet, ''), pages.snippet),
                          ocr_text=COALESCE(EXCLUDED.ocr_text, pages.ocr_text),
                          out_links=EXCLUDED.out_links,
                          entities=EXCLUDED.entities,
                          crawl_id=EXCLUDED.crawl_id
                        """
                    ),
                    {
                        "url": canon,
                        "url_hash": hashed,
                        "final_url": final_url,
                        "domain": domain,
                        "registrable_domain": registrable,
                        "fetched_at": datetime.utcnow(),
                        "source": row["source"],
                        "sources": json.dumps([row["source"]]),
                        "http_status": status_code,
                        "content_type": content_type,
                        "raw_html": raw_html,
                        "title": enriched_title,
                        "text": enriched_text,
                        "snippet": enriched_snippet,
                        "ocr_text": ocr_text or None,
                        "out_links": json.dumps(filtered_links),
                        "entities": json.dumps(entities or {}),
                        "risk_reasons": json.dumps([]),
                        "crawl_id": run_id,
                    },
                )
                pages_delta = 1
                stored_page = True
            update_run_counts(
                conn,
                run_id,
                fetched_delta=1,
                discovered_delta=len(link_rows),
                pages_delta=pages_delta,
            )
        db_post_s += time.perf_counter() - db_post_start

        # -----------------------------------------------------------------
        # Comment extraction (post-store, non-blocking)
        # -----------------------------------------------------------------
        if stored_page and social_kind == "publication" and platform in ("reddit", "x", "facebook"):
            try:
                ext_settings = _fetch_extraction_settings(config)
                if ext_settings.get("extract_comments"):
                    from comment_extractor import extract_comments as _extract_comments
                    page_hints_val = entities.get("page_hints") if isinstance(entities, dict) else None
                    if not isinstance(page_hints_val, dict):
                        page_hints_val = None
                    max_c = int(ext_settings.get("max_comments_per_page") or 20)
                    comments = _extract_comments(
                        platform,
                        embedded_json=entities.get("embedded_json") if isinstance(entities, dict) else None,
                        network_json=result.network_json if result else None,
                        page_hints=page_hints_val,
                        source_url=canon,
                        limit=max_c,
                    )
                    if comments and config.api_base:
                        page_url_hash_val = url_hash(canon)
                        comment_rows = [
                            {
                                "page_url_hash": page_url_hash_val,
                                "page_url": canon,
                                "platform": platform,
                                "comment_id": str(c.get("comment_id") or f"_{i}"),
                                "parent_comment_id": c.get("parent_comment_id"),
                                "author": c.get("author"),
                                "text": c.get("text"),
                                "published_at": c.get("published_at"),
                                "score": c.get("score"),
                                "crawl_id": run_id,
                            }
                            for i, c in enumerate(comments)
                        ]
                        try:
                            client = internal_api_client(config, 15.0)
                            client.post(
                                f"{config.api_base}/api/internal/page-comments",
                                json={"comments": comment_rows},
                            )
                            logger.debug(
                                "Stored %d comments for %s", len(comment_rows), canon
                            )
                        except Exception as exc:
                            logger.debug("Failed to store comments for %s: %s", canon, exc)
            except Exception as exc:
                logger.debug("Comment extraction failed for %s: %s", canon, exc)

        logger.info("Fetched %s status=%s", canon, status_code)
    except ValueError as exc:
        had_error = True
        db_post_start = time.perf_counter()
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    UPDATE frontier_urls
                    SET status='ERROR', error=:err, last_fetch_at=:ts, crawl_id=:crawl_id
                    WHERE id=:id
                    """
                ),
                {
                    "id": row["id"],
                    "err": str(exc),
                    "ts": datetime.utcnow(),
                    "crawl_id": run_id,
                },
            )
            update_run_counts(conn, run_id, fetched_delta=1)
            update_state(
                conn,
                status="RUNNING",
                last_heartbeat=datetime.utcnow(),
                last_url=canon,
                last_domain=page_domain,
                last_status="ERROR",
                last_http_status=None,
                last_message=str(exc),
                current_run_id=run_id,
            )
            log_event(conn, canon, page_domain, "ERROR", str(exc), run_id)
        db_post_s += time.perf_counter() - db_post_start
        logger.warning("Skipping %s: %s", canon, exc)
    except FetchError as exc:
        had_error = True
        db_post_start = time.perf_counter()
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    UPDATE frontier_urls
                    SET status='ERROR', error=:err, last_fetch_at=:ts, crawl_id=:crawl_id
                    WHERE id=:id
                    """
                ),
                {
                    "id": row["id"],
                    "err": str(exc),
                    "ts": datetime.utcnow(),
                    "crawl_id": run_id,
                },
            )
            update_run_counts(conn, run_id, fetched_delta=1)
            update_state(
                conn,
                status="RUNNING",
                last_heartbeat=datetime.utcnow(),
                last_url=canon,
                last_domain=page_domain,
                last_status="ERROR",
                last_http_status=None,
                last_message=str(exc),
                current_run_id=run_id,
            )
            log_event(conn, canon, page_domain, "ERROR", str(exc), run_id)
        db_post_s += time.perf_counter() - db_post_start
        logger.warning("Fetch error %s: %s", canon, exc)
    except httpx.HTTPError as exc:
        had_error = True
        db_post_start = time.perf_counter()
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    UPDATE frontier_urls
                    SET status='ERROR', error=:err, last_fetch_at=:ts, crawl_id=:crawl_id
                    WHERE id=:id
                    """
                ),
                {
                    "id": row["id"],
                    "err": str(exc),
                    "ts": datetime.utcnow(),
                    "crawl_id": run_id,
                },
            )
            update_run_counts(conn, run_id, fetched_delta=1)
            update_state(
                conn,
                status="RUNNING",
                last_heartbeat=datetime.utcnow(),
                last_url=canon,
                last_domain=page_domain,
                last_status="ERROR",
                last_http_status=None,
                last_message=str(exc),
                current_run_id=run_id,
            )
            log_event(conn, canon, page_domain, "ERROR", str(exc), run_id)
        db_post_s += time.perf_counter() - db_post_start
        logger.warning("HTTP error %s: %s", canon, exc)
    except Exception as exc:  # noqa: BLE001
        had_error = True
        db_post_start = time.perf_counter()
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    UPDATE frontier_urls
                    SET status='ERROR', error=:err, last_fetch_at=:ts, crawl_id=:crawl_id
                    WHERE id=:id
                    """
                ),
                {
                    "id": row["id"],
                    "err": str(exc),
                    "ts": datetime.utcnow(),
                    "crawl_id": run_id,
                },
            )
            update_run_counts(conn, run_id, fetched_delta=1)
            update_state(
                conn,
                status="RUNNING",
                last_heartbeat=datetime.utcnow(),
                last_url=canon,
                last_domain=page_domain,
                last_status="ERROR",
                last_http_status=None,
                last_message=str(exc),
                current_run_id=run_id,
            )
            log_event(conn, canon, page_domain, "ERROR", str(exc), run_id)
        db_post_s += time.perf_counter() - db_post_start
        logger.exception("Unexpected error %s", canon)
    finally:
        total_s = time.perf_counter() - row_start
        metrics.record(
            total_s=total_s,
            db_pre_s=db_pre_s,
            robots_s=robots_s,
            delay_s=delay_s,
            http_s=http_s,
            parse_s=parse_s,
            db_post_s=db_post_s,
            error=had_error,
            rendered=rendered,
            empty_html=empty_html,
            blocked=blocked and not stored_page,
            skipped=skipped,
            platform=platform,
        )


def main() -> None:
    config = CrawlerConfig()
    if config.concurrency < 1:
        config.concurrency = 1
    engine = create_engine(config.database_url, pool_pre_ping=True)
    robots_cache = RobotsCache(ttl_hours=24)
    limiter = HostRateLimiter()
    run_id: int | None = None
    metrics = CrawlMetrics(config)
    client_pool = ThreadLocalClient(config)
    browser_pool = ThreadLocalBrowser(config) if config.enable_browser else None
    fetcher = Fetcher(config, client_pool, browser_pool)
    processed_total = 0
    start_time = time.monotonic()
    stop_reason: str | None = None
    last_bootstrap_s = 0.0
    next_auth_refresh_s = 0.0
    global _social_discovery_used
    _social_discovery_used = 0

    logger.info(
        "Crawler started batch_size=%d concurrency=%d per_host_delay=%.1fs html_only=%s "
        "test_max_urls=%s test_max_seconds=%s browser=%s",
        config.batch_size,
        config.concurrency,
        config.per_host_delay_s,
        config.html_only,
        config.test_max_urls if config.test_max_urls > 0 else "none",
        config.test_max_seconds if config.test_max_seconds > 0 else "none",
        "enabled" if config.enable_browser else "disabled",
    )

    try:
        with engine.begin() as conn:
            run_id = start_run(conn)
            update_state(
                conn,
                status="RUNNING",
                started_at=datetime.utcnow(),
                last_heartbeat=datetime.utcnow(),
                current_run_id=run_id,
            )

        with ThreadPoolExecutor(max_workers=config.concurrency) as executor:
            while True:
                now_s = time.monotonic()
                if config.x_auth_refresh_s > 0 and now_s >= next_auth_refresh_s:
                    _prev_x_creds = (config.x_storage_state_json, config.x_cookie_header)
                    _refresh_social_auth(config)
                    if browser_pool is not None and (config.x_storage_state_json, config.x_cookie_header) != _prev_x_creds:
                        browser_pool.invalidate_auth_context("x")
                    next_auth_refresh_s = now_s + config.x_auth_refresh_s
                control_status = _resolve_control_status(engine, "run")
                if control_status == "stop":
                    with engine.begin() as conn:
                        update_state(
                            conn,
                            status="STOPPING",
                            last_heartbeat=datetime.utcnow(),
                            last_message="stop_requested",
                            current_run_id=run_id,
                        )
                    stop_reason = "stop_requested"
                    break
                if control_status == "pause":
                    with engine.begin() as conn:
                        update_state(
                            conn,
                            status="PAUSED",
                            last_heartbeat=datetime.utcnow(),
                            last_message="pause_requested",
                            current_run_id=run_id,
                        )
                    time.sleep(2)
                    continue
                if config.test_max_seconds > 0 and (time.monotonic() - start_time) >= config.test_max_seconds:
                    stop_reason = "test_timeout"
                    break
                if config.test_max_urls > 0 and processed_total >= config.test_max_urls:
                    stop_reason = "test_max_urls"
                    break

                effective_mode = _resolve_crawl_mode(engine, config.crawl_mode)
                compliance_mode = _resolve_compliance_mode(engine, config.compliance_mode)
                effective_submode = _resolve_social_submode(engine, config.social_submode)
                lead_submode = _resolve_lead_submode(engine) if effective_mode == "lead_generator" else "b2b"
                config.seed_platforms = _resolve_seed_platforms(engine, config.seed_platforms)
                seed_keywords: list[dict] = []
                seed_based_active = effective_mode == "social_only" and effective_submode == "seed_based"

                batch_start = time.perf_counter()
                with engine.begin() as conn:
                    if seed_based_active:
                        allowed_domains = _seed_platform_registrable_domains(config.seed_platforms)
                        if allowed_domains:
                            domain_placeholders = ", ".join(
                                f":_pd_{i}" for i in range(len(allowed_domains))
                            )
                            domain_params = {f"_pd_{i}": d for i, d in enumerate(allowed_domains)}
                            # Use per-platform round-robin to prevent high-priority platforms
                            # (e.g. x.com at priority 85) from starving lower-priority ones
                            # (e.g. facebook.com at 72). ROW_NUMBER partitioned by domain
                            # ensures ORDER BY rn first interleaves one URL per platform
                            # before taking a second, giving every platform a fair share.
                            rows = conn.execute(
                                text(
                                    f"""
                                    WITH ranked AS (
                                        SELECT id, url, source, priority, depth,
                                               ROW_NUMBER() OVER (
                                                   PARTITION BY registrable_domain
                                                   ORDER BY priority DESC, discovered_at ASC
                                               ) AS rn
                                        FROM frontier_urls
                                        WHERE status = 'NEW'
                                          AND (
                                                source LIKE 'seed_based:%'
                                             OR source = 'seed_follow'
                                             OR source LIKE 'seed_follow:%'
                                             OR source LIKE 'auth_test:%'
                                          )
                                          AND registrable_domain IN ({domain_placeholders})
                                    )
                                    SELECT id, url, source, priority, depth
                                    FROM ranked
                                    ORDER BY rn ASC, priority DESC
                                    LIMIT :limit
                                    """
                                ),
                                {"limit": config.batch_size, **domain_params},
                            ).mappings().all()
                        else:
                            rows = conn.execute(
                                text(
                                    """
                                    WITH ranked AS (
                                        SELECT id, url, source, priority, depth,
                                               ROW_NUMBER() OVER (
                                                   PARTITION BY registrable_domain
                                                   ORDER BY priority DESC, discovered_at ASC
                                               ) AS rn
                                        FROM frontier_urls
                                        WHERE status = 'NEW'
                                          AND (
                                                source LIKE 'seed_based:%'
                                             OR source = 'seed_follow'
                                             OR source LIKE 'seed_follow:%'
                                             OR source LIKE 'auth_test:%'
                                          )
                                    )
                                    SELECT id, url, source, priority, depth
                                    FROM ranked
                                    ORDER BY rn ASC, priority DESC
                                    LIMIT :limit
                                    """
                                ),
                                {"limit": config.batch_size},
                            ).mappings().all()
                    elif effective_mode == "lead_generator":
                        # B2B: exclure tous les domaines sociaux
                        # B2C: autoriser reddit.com et amazon.com (sources accessibles)
                        if lead_submode == "b2c":
                            _lg_sql = """
                                SELECT id, url, source, priority, depth
                                FROM frontier_urls
                                WHERE status = 'NEW'
                                  AND source = 'lead_generator'
                                  AND registrable_domain NOT IN (
                                    'x.com','twitter.com','facebook.com',
                                    'instagram.com','tiktok.com','youtube.com',
                                    'linkedin.com','pinterest.com','t.co'
                                  )
                                ORDER BY priority DESC, discovered_at ASC
                                LIMIT :limit
                            """
                        else:
                            _lg_sql = """
                                SELECT id, url, source, priority, depth
                                FROM frontier_urls
                                WHERE status = 'NEW'
                                  AND source = 'lead_generator'
                                  AND registrable_domain NOT IN (
                                    'x.com','twitter.com','reddit.com','facebook.com',
                                    'instagram.com','tiktok.com','youtube.com',
                                    'linkedin.com','pinterest.com','t.co'
                                  )
                                ORDER BY priority DESC, discovered_at ASC
                                LIMIT :limit
                            """
                        rows = conn.execute(
                            text(_lg_sql),
                            {"limit": config.batch_size},
                        ).mappings().all()
                    else:
                        rows = conn.execute(
                            text(
                                """
                                SELECT id, url, source, priority, depth
                                FROM frontier_urls
                                WHERE status = 'NEW'
                                ORDER BY priority DESC, discovered_at ASC
                                LIMIT :limit
                                """
                            ),
                            {"limit": config.batch_size},
                        ).mappings().all()
                batch_elapsed = time.perf_counter() - batch_start
                if seed_based_active:
                    seed_keywords = _prepare_seed_context(_fetch_seed_keywords(config))
                    seed_keywords += _prepare_seed_context(_fetch_seed_aliases(config))
                if config.auto_bootstrap:
                    force_bootstrap = _consume_bootstrap_request(engine)
                    now_s = time.monotonic()
                    if force_bootstrap or (now_s - last_bootstrap_s) >= max(1, config.bootstrap_interval_s):
                        # In seed_based mode with an empty batch, treat the periodic bootstrap
                        # as a forced one so that already-FETCHED seed search URLs are reset
                        # to NEW and re-fetched with fresh credentials.
                        effective_force = force_bootstrap or (seed_based_active and not rows)
                        seed_urls = _fetch_seed_based_urls(config, force=effective_force) if seed_based_active else None
                        inserted = _bootstrap_frontier(
                            engine,
                            config,
                            run_id,
                            effective_mode,
                            compliance_mode,
                            robots_cache,
                            client_pool,
                            effective_force,
                            seed_urls,
                        )
                        last_bootstrap_s = now_s
                        if effective_force and inserted > 0:
                            continue

                if not rows:
                    with engine.begin() as conn:
                        update_state(
                            conn,
                            status="IDLE",
                            last_heartbeat=datetime.utcnow(),
                            last_message="idle_no_pending",
                            current_run_id=run_id,
                        )
                    time.sleep(5)
                    continue

                metrics.add_db_batch(batch_elapsed)

                def _submit(r):
                    return executor.submit(
                        process_row,
                        r,
                        engine=engine,
                        config=config,
                        robots_cache=robots_cache,
                        limiter=limiter,
                        metrics=metrics,
                        client_pool=client_pool,
                        fetcher=fetcher,
                        effective_mode=effective_mode,
                        social_submode=effective_submode,
                        compliance_mode=compliance_mode,
                        seed_keywords=seed_keywords,
                        run_id=run_id,
                        lead_submode=lead_submode,
                    )

                pending_futures = {_submit(row) for row in rows}
                injected_row_ids = {row["id"] for row in rows}

                while pending_futures:
                    done, pending_futures = futures_wait(
                        pending_futures, timeout=3.0, return_when=FIRST_COMPLETED
                    )
                    for future in done:
                        try:
                            future.result()
                        except Exception:  # noqa: BLE001
                            logger.exception("Worker thread crashed")
                        processed_total += 1
                        if config.test_max_urls > 0 and processed_total >= config.test_max_urls:
                            stop_reason = "test_max_urls"
                        if config.test_max_seconds > 0 and (time.monotonic() - start_time) >= config.test_max_seconds:
                            stop_reason = "test_timeout"
                    if stop_reason:
                        break
                    # Run any auth_test: URLs that arrived mid-batch in a dedicated
                    # thread so they are never blocked waiting for an executor slot.
                    try:
                        with engine.begin() as conn:
                            auth_rows = conn.execute(
                                text(
                                    """
                                    SELECT id, url, source, priority, depth
                                    FROM frontier_urls
                                    WHERE status = 'NEW' AND source LIKE 'auth_test:%'
                                    LIMIT 5
                                    """
                                )
                            ).mappings().all()
                        for auth_row in auth_rows:
                            if auth_row["id"] not in injected_row_ids:
                                injected_row_ids.add(auth_row["id"])
                                threading.Thread(
                                    target=process_row,
                                    kwargs=dict(
                                        row=auth_row,
                                        engine=engine,
                                        config=config,
                                        robots_cache=robots_cache,
                                        limiter=limiter,
                                        metrics=metrics,
                                        client_pool=client_pool,
                                        fetcher=fetcher,
                                        effective_mode=effective_mode,
                                        social_submode=effective_submode,
                                        compliance_mode=compliance_mode,
                                        seed_keywords=seed_keywords,
                                        run_id=run_id,
                                        lead_submode=lead_submode,
                                    ),
                                    daemon=True,
                                    name=f"auth-test-{auth_row['id']}",
                                ).start()
                    except Exception:  # noqa: BLE001
                        pass

                if stop_reason:
                    break

                if len(rows) < config.batch_size:
                    time.sleep(1)
    finally:
        client_pool.close_all()
        if browser_pool is not None:
            browser_pool.close_all()
        if run_id is not None:
            with engine.begin() as conn:
                finish_run(conn, run_id, status="STOPPED", message=stop_reason or "crawler_exit")


if __name__ == "__main__":
    main()
