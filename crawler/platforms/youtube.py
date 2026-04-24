from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

from .base import PlatformHandler


class YouTubeHandler(PlatformHandler):
    def is_publication_url(self, url: str) -> bool:
        parsed = urlparse(url)
        host = parsed.netloc.lower()
        path = parsed.path or "/"
        if host.endswith("youtu.be"):
            return True
        if path.startswith("/watch"):
            params = parse_qs(parsed.query or "")
            if "v" in params:
                return True
        return super().is_publication_url(url)


def build() -> YouTubeHandler:
    return YouTubeHandler(
        name="youtube",
        content_hosts={"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"},
        publication_patterns=[
            re.compile(r"^/watch/?$"),
            re.compile(r"^/shorts/[^/]+/?$"),
        ],
        discovery_patterns=[
            re.compile(r"^/feed/trending/?$"),
            re.compile(r"^/results/?$"),
        ],
        profile_patterns=[
            re.compile(r"^/channel/[^/]+/?$"),
            re.compile(r"^/@[^/]+/?$"),
            re.compile(r"^/c/[^/]+/?$"),
            re.compile(r"^/user/[^/]+/?$"),
        ],
        login_markers=(
            "sign in to continue",
            "sign in to youtube",
            "sign in",
        ),
    )
