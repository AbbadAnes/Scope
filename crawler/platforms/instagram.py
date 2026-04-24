from __future__ import annotations

import re
from urllib.parse import urlparse, urlunparse

from .base import PlatformHandler


class InstagramHandler(PlatformHandler):
    def normalize_link(self, url: str) -> str:
        try:
            parsed = urlparse(url)
        except ValueError:
            return url
        if not self.is_publication_url(url):
            return url
        return urlunparse(
            (
                parsed.scheme,
                parsed.netloc,
                parsed.path,
                parsed.params,
                "",
                "",
            )
        )


def build() -> PlatformHandler:
    return InstagramHandler(
        name="instagram",
        content_hosts={"instagram.com", "www.instagram.com"},
        non_content_hosts={"developers.instagram.com", "business.instagram.com"},
        publication_patterns=[
            re.compile(r"^/p/[^/]+/?$"),
            re.compile(r"^/reel/[^/]+/?$"),
            re.compile(r"^/tv/[^/]+/?$"),
        ],
        discovery_patterns=[
            re.compile(r"^/explore/?$"),
            re.compile(r"^/explore/tags/[^/]+/?$"),
        ],
        profile_patterns=[re.compile(r"^/[A-Za-z0-9._]{1,30}/?$")],
        link_patterns=[
            re.compile(r"https?://(?:www\.)?instagram\.com/p/[^/\s]+"),
            re.compile(r"https?://(?:www\.)?instagram\.com/reel/[^/\s]+"),
            re.compile(r"https?://(?:www\.)?instagram\.com/tv/[^/\s]+"),
            re.compile(r"/p/[^/\s]+"),
            re.compile(r"/reel/[^/\s]+"),
            re.compile(r"/tv/[^/\s]+"),
        ],
        reserved_profile_segments={
            "explore",
            "accounts",
            "developer",
            "developers",
            "about",
            "privacy",
            "help",
            "business",
        },
        login_markers=(
            "log in",
            "login",
            "log in to instagram",
        ),
    )
