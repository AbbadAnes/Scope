from __future__ import annotations

from typing import Optional


PLATFORM_BY_DOMAIN: dict[str, str] = {
    "x.com": "x",
    "twitter.com": "x",
    "instagram.com": "instagram",
    "facebook.com": "facebook",
    "mbasic.facebook.com": "facebook",
    "fb.com": "facebook",
    "fb.watch": "facebook",
    "tiktok.com": "tiktok",
    "linkedin.com": "linkedin",
    "reddit.com": "reddit",
    "youtube.com": "youtube",
    "youtu.be": "youtube",
}

# Registrable domains stored in the DB for each platform (used for frontier filtering)
PLATFORM_REGISTRABLE_DOMAINS: dict[str, list[str]] = {
    "x": ["x.com", "twitter.com"],
    "instagram": ["instagram.com"],
    "facebook": ["facebook.com", "fb.com", "fb.watch"],
    "tiktok": ["tiktok.com"],
    "linkedin": ["linkedin.com"],
    "reddit": ["reddit.com"],
    "youtube": ["youtube.com", "youtu.be"],
}


def guess_platform(host: str) -> Optional[str]:
    host = (host or "").lower()
    if not host:
        return None
    for domain, platform in PLATFORM_BY_DOMAIN.items():
        if host == domain or host.endswith(f".{domain}"):
            return platform
    return None
