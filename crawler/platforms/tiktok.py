from __future__ import annotations

import re
from urllib.parse import urlparse

from .base import PlatformHandler


class TikTokHandler(PlatformHandler):
    def should_skip_url(self, url: str) -> bool:
        parsed = urlparse(url)
        return parsed.path.rstrip("/") == "/404"


def build() -> TikTokHandler:
    return TikTokHandler(
        name="tiktok",
        content_hosts={"tiktok.com", "www.tiktok.com", "m.tiktok.com"},
        non_content_hosts={"dev.tiktok.com", "developers.tiktok.com", "business.tiktok.com"},
        publication_patterns=[re.compile(r"^/@[\\w\\.-]+/video/\\d+/?$")],
        discovery_patterns=[
            re.compile(r"^/explore/?$"),
            re.compile(r"^/trending/?$"),
            re.compile(r"^/foryou/?$"),
            re.compile(r"^/discover/?$"),
            re.compile(r"^/tag/[^/]+/?$"),
            re.compile(r"^/music/[^/]+/?$"),
        ],
        profile_patterns=[re.compile(r"^/@[\\w\\.-]+/?$")],
        link_patterns=[
            re.compile(r"https?://(?:www\\.)?tiktok\\.com/@[\\w\\.-]+/video/\\d+"),
            re.compile(r"/@[\\w\\.-]+/video/\\d+"),
        ],
        login_markers=(
            "log in",
            "tiktok login",
            "log in to tiktok",
        ),
    )
