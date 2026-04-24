from dataclasses import dataclass, field
import os


DEFAULT_SOCIAL_DOMAINS = "x.com,twitter.com,tiktok.com,reddit.com,old.reddit.com"
DEFAULT_SOCIAL_REGISTRABLES = (
    "x.com,twitter.com,instagram.com,facebook.com,fb.com,"
    "tiktok.com,linkedin.com,reddit.com,youtube.com,youtu.be"
)
DEFAULT_BOOTSTRAP_URLS = (
    "https://x.com/explore,"
    "https://x.com/explore/tabs/trending,"
    "https://x.com/explore/tabs/news,"
    "https://x.com/explore/tabs/sports,"
    "https://x.com/explore/tabs/entertainment,"
    "https://x.com/i/trends,"
    "https://x.com/sitemap.xml,"
    "https://x.com/sitemap_index.xml,"
    "https://www.tiktok.com/explore,"
    "https://www.tiktok.com/trending,"
    "https://www.tiktok.com/foryou,"
    "https://www.tiktok.com/sitemap.xml,"
    "https://www.tiktok.com/sitemap_index.xml,"
    "https://www.reddit.com/.json,"
    "https://www.reddit.com/r/all.json,"
    "https://www.reddit.com/r/all/new.json,"
    "https://www.reddit.com/r/all/top.json?t=day,"
    "https://www.reddit.com/r/popular.json,"
    "https://www.reddit.com/r/popular/new.json,"
    "https://www.reddit.com/r/popular/top.json?t=day,"
    "https://www.reddit.com/sitemap.xml,"
    "https://www.reddit.com/sitemap_index.xml,"
    "https://old.reddit.com/r/all.json,"
    "https://old.reddit.com/r/popular.json"
)
DEFAULT_PLATFORM_PRIORITIES = {
    "x": 85,
    "tiktok": 82,
    "reddit": 78,
}


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name, str(default))
    return raw.strip().lower() in ("1", "true", "yes", "y", "on")


def _csv_env(name: str, default: str) -> list[str]:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        raw = default
    return [item.strip().lower() for item in raw.split(",") if item.strip()]


def _int_map_env(name: str, default: dict[str, int]) -> dict[str, int]:
    raw = os.getenv(name, "")
    if not raw.strip():
        return dict(default)
    output: dict[str, int] = {}
    for part in raw.split(","):
        item = part.strip()
        if not item:
            continue
        if "=" in item:
            key, value = item.split("=", 1)
        elif ":" in item:
            key, value = item.split(":", 1)
        else:
            continue
        key = key.strip().lower()
        try:
            output[key] = int(value.strip())
        except ValueError:
            continue
    return output or dict(default)


def _crawl_mode_env(name: str, default: str = "all") -> str:
    raw = os.getenv(name, default).strip().lower()
    if raw in ("all", "any"):
        return "all"
    if raw in ("social", "social_only", "social-only"):
        return "social_only"
    if raw in ("non_social", "nonsocial", "non_social_only", "non-social", "non-social-only", "other", "others"):
        return "non_social_only"
    return "all"


def _social_submode_env(name: str, default: str = "default") -> str:
    raw = os.getenv(name, default).strip().lower()
    if raw in ("seed_based", "seed-based", "seeds", "seed"):
        return "seed_based"
    return "default"


def _compliance_mode_env(name: str, default: str = "compliance_first") -> str:
    raw = os.getenv(name, default).strip().lower()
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


@dataclass
class CrawlerConfig:
    database_url: str = os.getenv("DATABASE_URL", "")
    api_base: str = os.getenv("API_BASE", "http://api:8000")
    internal_api_token: str = os.getenv("INTERNAL_API_TOKEN", "").strip()
    user_agent: str = os.getenv("CRAWLER_USER_AGENT", "ScamScopeBot/0.1 (+contact)")
    per_host_delay_s: float = float(os.getenv("CRAWLER_PER_HOST_DELAY", "3.0"))
    batch_size: int = int(os.getenv("CRAWLER_BATCH_SIZE", "10"))
    max_bytes: int = int(os.getenv("CRAWLER_MAX_BYTES", "5000000"))
    timeout_s: float = float(os.getenv("CRAWLER_TIMEOUT", "15"))
    html_only: bool = os.getenv("CRAWLER_HTML_ONLY", "true").lower() in ("1", "true", "yes")
    max_links_per_page: int = int(os.getenv("CRAWLER_MAX_LINKS", "250"))
    max_links_social: int = int(os.getenv("CRAWLER_MAX_LINKS_SOCIAL", "800"))
    max_sitemap_links: int = int(os.getenv("CRAWLER_MAX_SITEMAP_LINKS", "4000"))
    follow_external: bool = os.getenv("CRAWLER_FOLLOW_EXTERNAL", "true").lower() in (
        "1",
        "true",
        "yes",
    )
    priority_same_domain: int = int(os.getenv("CRAWLER_PRIORITY_SAME", "60"))
    priority_external: int = int(os.getenv("CRAWLER_PRIORITY_EXTERNAL", "30"))
    metrics_log_every: int = int(os.getenv("CRAWLER_METRICS_EVERY", "50"))
    metrics_log_min_s: float = float(os.getenv("CRAWLER_METRICS_MIN_S", "30"))
    concurrency: int = int(os.getenv("CRAWLER_CONCURRENCY", "2"))
    robots_max_redirects: int = int(os.getenv("CRAWLER_ROBOTS_MAX_REDIRECTS", "5"))
    test_max_urls: int = int(os.getenv("CRAWLER_TEST_MAX_URLS", "0"))
    test_max_seconds: int = int(os.getenv("CRAWLER_TEST_MAX_SECONDS", "0"))
    empty_html_bytes: int = int(os.getenv("CRAWLER_EMPTY_HTML_BYTES", "200"))

    enable_browser: bool = _bool_env("CRAWLER_ENABLE_BROWSER", False)
    browser_headless: bool = _bool_env("CRAWLER_BROWSER_HEADLESS", True)
    browser_timeout_s: float = float(os.getenv("CRAWLER_BROWSER_TIMEOUT", "30"))
    browser_wait_until: str = os.getenv("CRAWLER_BROWSER_WAIT_UNTIL", "networkidle")
    browser_scrolls: int = int(os.getenv("CRAWLER_BROWSER_SCROLLS", "4"))
    browser_scroll_pause_s: float = float(os.getenv("CRAWLER_BROWSER_SCROLL_PAUSE", "1.0"))
    browser_scroll_stable_rounds: int = int(os.getenv("CRAWLER_BROWSER_SCROLL_STABLE_ROUNDS", "2"))
    browser_block_media: bool = _bool_env("CRAWLER_BROWSER_BLOCK_MEDIA", True)
    browser_reuse_context: bool = _bool_env("CRAWLER_BROWSER_REUSE_CONTEXT", True)
    browser_domains: list[str] = field(
        default_factory=lambda: _csv_env("CRAWLER_BROWSER_DOMAINS", DEFAULT_SOCIAL_DOMAINS)
    )
    browser_exclude_domains: list[str] = field(
        default_factory=lambda: _csv_env("CRAWLER_BROWSER_EXCLUDE_DOMAINS", "")
    )
    browser_fallback_http: bool = _bool_env("CRAWLER_BROWSER_FALLBACK_HTTP", True)
    browser_capture_network_json: bool = _bool_env("CRAWLER_BROWSER_CAPTURE_NETWORK_JSON", True)
    browser_network_json_max_items: int = int(
        os.getenv("CRAWLER_BROWSER_NETWORK_JSON_MAX_ITEMS", "50")
    )
    browser_network_json_max_bytes: int = int(
        os.getenv("CRAWLER_BROWSER_NETWORK_JSON_MAX_BYTES", "10000000")
    )
    browser_network_allow_registrables: list[str] = field(
        default_factory=lambda: _csv_env(
            "CRAWLER_BROWSER_NETWORK_ALLOW_REGISTRABLES", DEFAULT_SOCIAL_REGISTRABLES
        )
    )
    facebook_search_max_depth: int = int(os.getenv("CRAWLER_FACEBOOK_SEARCH_MAX_DEPTH", "2"))
    x_auth_enabled: bool = _bool_env("CRAWLER_X_AUTH_ENABLED", False)
    x_storage_state_path: str = os.getenv("CRAWLER_X_STORAGE_STATE_PATH", "").strip()
    x_storage_state_json: str = os.getenv("CRAWLER_X_STORAGE_STATE_JSON", "").strip()
    x_cookies_json: str = os.getenv("CRAWLER_X_COOKIES_JSON", "").strip()
    x_cookie_header: str = os.getenv("CRAWLER_X_COOKIE_HEADER", "").strip()
    x_cookie_domains: list[str] = field(
        default_factory=lambda: _csv_env("CRAWLER_X_COOKIE_DOMAINS", "x.com,twitter.com")
    )
    x_auth_refresh_s: int = int(os.getenv("CRAWLER_X_AUTH_REFRESH_S", "300"))
    facebook_storage_state_json: str = os.getenv("CRAWLER_FACEBOOK_STORAGE_STATE_JSON", "").strip()
    facebook_storage_state_path: str = os.getenv("CRAWLER_FACEBOOK_STORAGE_STATE_PATH", "").strip()
    facebook_cookie_header: str = os.getenv("CRAWLER_FACEBOOK_COOKIE_HEADER", "").strip()
    facebook_cookie_domains: list[str] = field(
        default_factory=lambda: _csv_env("CRAWLER_FACEBOOK_COOKIE_DOMAINS", "facebook.com,fb.com")
    )
    facebook_debug_enabled: bool = _bool_env("CRAWLER_FACEBOOK_DEBUG_ENABLED", False)
    facebook_debug_dir: str = os.getenv(
        "CRAWLER_FACEBOOK_DEBUG_DIR",
        "/tmp/scamscope/facebook-debug",
    ).strip()
    facebook_debug_max_html_bytes: int = int(
        os.getenv("CRAWLER_FACEBOOK_DEBUG_MAX_HTML_BYTES", "4000000")
    )
    facebook_debug_max_network_items: int = int(
        os.getenv("CRAWLER_FACEBOOK_DEBUG_MAX_NETWORK_ITEMS", "10")
    )
    facebook_search_clickthrough_max: int = int(
        os.getenv("CRAWLER_FACEBOOK_SEARCH_CLICKTHROUGH_MAX", "3")
    )
    facebook_ocr_region_max: int = int(
        os.getenv("CRAWLER_FACEBOOK_OCR_REGION_MAX", "3")
    )
    facebook_ocr_poster_max: int = int(
        os.getenv("CRAWLER_FACEBOOK_OCR_POSTER_MAX", "4")
    )
    linkedin_storage_state_json: str = os.getenv("CRAWLER_LINKEDIN_STORAGE_STATE_JSON", "").strip()
    linkedin_storage_state_path: str = os.getenv("CRAWLER_LINKEDIN_STORAGE_STATE_PATH", "").strip()
    linkedin_cookie_header: str = os.getenv("CRAWLER_LINKEDIN_COOKIE_HEADER", "").strip()
    linkedin_cookie_domains: list[str] = field(
        default_factory=lambda: _csv_env("CRAWLER_LINKEDIN_COOKIE_DOMAINS", "linkedin.com")
    )
    tiktok_storage_state_json: str = os.getenv("CRAWLER_TIKTOK_STORAGE_STATE_JSON", "").strip()
    tiktok_storage_state_path: str = os.getenv("CRAWLER_TIKTOK_STORAGE_STATE_PATH", "").strip()
    tiktok_cookie_header: str = os.getenv("CRAWLER_TIKTOK_COOKIE_HEADER", "").strip()
    tiktok_cookie_domains: list[str] = field(
        default_factory=lambda: _csv_env("CRAWLER_TIKTOK_COOKIE_DOMAINS", "tiktok.com")
    )
    instagram_storage_state_json: str = os.getenv("CRAWLER_INSTAGRAM_STORAGE_STATE_JSON", "").strip()
    instagram_storage_state_path: str = os.getenv("CRAWLER_INSTAGRAM_STORAGE_STATE_PATH", "").strip()
    instagram_cookie_header: str = os.getenv("CRAWLER_INSTAGRAM_COOKIE_HEADER", "").strip()
    instagram_cookie_domains: list[str] = field(
        default_factory=lambda: _csv_env("CRAWLER_INSTAGRAM_COOKIE_DOMAINS", "instagram.com")
    )
    youtube_storage_state_json: str = os.getenv("CRAWLER_YOUTUBE_STORAGE_STATE_JSON", "").strip()
    youtube_storage_state_path: str = os.getenv("CRAWLER_YOUTUBE_STORAGE_STATE_PATH", "").strip()
    youtube_cookie_header: str = os.getenv("CRAWLER_YOUTUBE_COOKIE_HEADER", "").strip()
    youtube_cookie_domains: list[str] = field(
        default_factory=lambda: _csv_env("CRAWLER_YOUTUBE_COOKIE_DOMAINS", "youtube.com,youtu.be")
    )

    extract_embedded_json: bool = _bool_env("CRAWLER_EXTRACT_EMBEDDED_JSON", True)
    max_embedded_json_chars: int = int(os.getenv("CRAWLER_MAX_EMBEDDED_JSON_CHARS", "2000000"))
    platform_priorities: dict[str, int] = field(
        default_factory=lambda: _int_map_env(
            "CRAWLER_PLATFORM_PRIORITIES", DEFAULT_PLATFORM_PRIORITIES
        )
    )
    crawl_mode: str = _crawl_mode_env("CRAWLER_MODE", "all")
    social_submode: str = _social_submode_env("CRAWLER_SOCIAL_SUBMODE", "default")
    compliance_mode: str = _compliance_mode_env("CRAWLER_COMPLIANCE_MODE", "compliance_first")
    ocr_enabled: bool = _bool_env("CRAWLER_OCR_ENABLED", True)
    ocr_max_images: int = int(os.getenv("CRAWLER_OCR_MAX_IMAGES", "1"))
    ocr_max_bytes: int = int(os.getenv("CRAWLER_OCR_MAX_BYTES", "2000000"))
    ocr_timeout_s: float = float(os.getenv("CRAWLER_OCR_TIMEOUT", "10"))
    ocr_min_text_chars: int = int(os.getenv("CRAWLER_OCR_MIN_TEXT_CHARS", "40"))
    ocr_video_enabled: bool = _bool_env("CRAWLER_OCR_VIDEO_ENABLED", False)
    ocr_video_every_s: int = int(os.getenv("CRAWLER_OCR_VIDEO_EVERY_S", "5"))
    ocr_video_max_frames: int = int(os.getenv("CRAWLER_OCR_VIDEO_MAX_FRAMES", "6"))
    ocr_video_max_videos: int = int(os.getenv("CRAWLER_OCR_VIDEO_MAX_VIDEOS", "1"))
    ocr_video_max_bytes: int = int(os.getenv("CRAWLER_OCR_VIDEO_MAX_BYTES", "20000000"))
    ocr_video_timeout_s: float = float(os.getenv("CRAWLER_OCR_VIDEO_TIMEOUT", "20"))
    seed_max_queries_per_platform: int = int(
        os.getenv("CRAWLER_SEED_MAX_QUERIES_PER_PLATFORM", "40")
    )
    seed_include_aliases: bool = _bool_env("CRAWLER_SEED_INCLUDE_ALIASES", False)
    seed_platforms: list[str] = field(
        default_factory=lambda: _csv_env("CRAWLER_SEED_PLATFORMS", "")
    )
    auto_bootstrap: bool = _bool_env("CRAWLER_AUTO_BOOTSTRAP", True)
    bootstrap_urls: list[str] = field(
        default_factory=lambda: _csv_env("CRAWLER_BOOTSTRAP_URLS", DEFAULT_BOOTSTRAP_URLS)
    )
    bootstrap_priority: int = int(os.getenv("CRAWLER_BOOTSTRAP_PRIORITY", "88"))
    bootstrap_interval_s: int = int(os.getenv("CRAWLER_BOOTSTRAP_INTERVAL", "300"))
