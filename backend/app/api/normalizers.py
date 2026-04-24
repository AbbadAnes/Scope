from __future__ import annotations

from datetime import datetime

from app.feeds.social import SOCIAL_PLATFORMS

X_STORAGE_STATE_KEY = "x_storage_state_json"
X_COOKIE_HEADER_KEY = "x_cookie_header"
FACEBOOK_STORAGE_STATE_KEY = "facebook_storage_state_json"
FACEBOOK_COOKIE_HEADER_KEY = "facebook_cookie_header"
LINKEDIN_STORAGE_STATE_KEY = "linkedin_storage_state_json"
LINKEDIN_COOKIE_HEADER_KEY = "linkedin_cookie_header"
TIKTOK_STORAGE_STATE_KEY = "tiktok_storage_state_json"
TIKTOK_COOKIE_HEADER_KEY = "tiktok_cookie_header"
INSTAGRAM_STORAGE_STATE_KEY = "instagram_storage_state_json"
INSTAGRAM_COOKIE_HEADER_KEY = "instagram_cookie_header"
YOUTUBE_STORAGE_STATE_KEY = "youtube_storage_state_json"
YOUTUBE_COOKIE_HEADER_KEY = "youtube_cookie_header"

SOCIAL_AUTH_KEYS = {
    "x": (X_STORAGE_STATE_KEY, X_COOKIE_HEADER_KEY),
    "facebook": (FACEBOOK_STORAGE_STATE_KEY, FACEBOOK_COOKIE_HEADER_KEY),
    "linkedin": (LINKEDIN_STORAGE_STATE_KEY, LINKEDIN_COOKIE_HEADER_KEY),
    "tiktok": (TIKTOK_STORAGE_STATE_KEY, TIKTOK_COOKIE_HEADER_KEY),
    "instagram": (INSTAGRAM_STORAGE_STATE_KEY, INSTAGRAM_COOKIE_HEADER_KEY),
    "youtube": (YOUTUBE_STORAGE_STATE_KEY, YOUTUBE_COOKIE_HEADER_KEY),
}


def normalize_crawl_mode(value: str | None) -> str:
    if not value:
        return "all"
    raw = value.strip().lower()
    if raw in ("all", "any"):
        return "all"
    if raw in ("social", "social_only", "social-only"):
        return "social_only"
    if raw in (
        "non_social",
        "non-social",
        "non_social_only",
        "non-social-only",
        "other",
        "others",
    ):
        return "non_social_only"
    if raw in ("lead_generator", "lead", "leads"):
        return "lead_generator"
    return "all"


def normalize_lead_submode(value: str | None) -> str:
    if not value:
        return "b2b"
    raw = value.strip().lower()
    if raw == "b2c":
        return "b2c"
    return "b2b"


def normalize_compliance_mode(value: str | None) -> str:
    if not value:
        return "compliance_first"
    raw = value.strip().lower()
    if raw in (
        "compliance_first",
        "compliance-first",
        "compliance",
        "compliant",
        "default",
        "true",
        "1",
    ):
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


def normalize_social_submode(value: str | None) -> str:
    if not value:
        return "default"
    raw = value.strip().lower()
    if raw in ("default", "classic", "standard"):
        return "default"
    if raw in ("seed_based", "seed-based", "seeds", "seed"):
        return "seed_based"
    return "default"


def normalize_social_platform(platform: str | None) -> str | None:
    if not platform:
        return None
    raw = platform.strip().lower()
    if raw in ("twitter", "twitter.com", "x.com"):
        return "x"
    if raw in ("fb", "fb.com"):
        return "facebook"
    return raw


def parse_csv_values(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


def parse_csv_ints(raw: str | None) -> list[int]:
    values = parse_csv_values(raw)
    output: list[int] = []
    for value in values:
        try:
            output.append(int(value))
        except ValueError:
            continue
    return output


def normalize_seed_platforms(value: list[str] | str | None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = parse_csv_values(value)
    else:
        items = [str(item).strip() for item in value if str(item).strip()]
    allowed = set(SOCIAL_PLATFORMS)
    output: list[str] = []
    for item in items:
        normalized = normalize_social_platform(item) or item.strip().lower()
        if normalized in allowed and normalized not in output:
            output.append(normalized)
    return output


def social_auth_keys(platform: str | None) -> tuple[str, str] | None:
    if not platform:
        return None
    key = platform.strip().lower()
    return SOCIAL_AUTH_KEYS.get(key)


def normalize_seed_kind(value: str | None) -> str | None:
    if not value:
        return None
    raw = value.strip().lower()
    if raw in ("nom_personne", "person", "personne", "name", "person_name"):
        return "person"
    if raw in ("nom_orga", "orga", "org", "organization", "organisation", "company"):
        return "orga"
    if raw in ("key", "keyword", "tag"):
        return "key"
    return None


def seed_value_norm(value: str) -> str:
    return "".join(value.strip().lower().split())


def parse_iso_datetime(value: str) -> datetime:
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    return datetime.fromisoformat(raw)


def normalize_x_handle(value: str | None) -> str | None:
    if not value:
        return None
    handle = value.strip()
    if handle.startswith("@"):
        handle = handle[1:]
    handle = handle.strip().lower()
    if not handle:
        return None
    if handle in ("i", "unknown"):
        return "unknown"
    return handle
