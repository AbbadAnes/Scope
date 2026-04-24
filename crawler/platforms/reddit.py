from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse, urlunparse

from .base import PlatformHandler


class RedditHandler(PlatformHandler):
    _COMMENT_QUERY_KEYS = {"comment", "comment_id", "context"}

    def _path_parts(self, path: str) -> list[str]:
        return [segment for segment in (path or "/").split("/") if segment]

    def _is_comment_permalink(self, parsed) -> bool:
        params = parse_qs(parsed.query or "")
        keys = {str(key).lower() for key in params.keys()}
        if keys & self._COMMENT_QUERY_KEYS:
            return True
        parts = self._path_parts(parsed.path)
        if len(parts) >= 6 and parts[0].lower() == "r" and parts[2].lower() == "comments":
            return True
        return False

    def _normalize_comment_permalink(self, parsed) -> str:
        parts = self._path_parts(parsed.path)
        if len(parts) < 4 or parts[0].lower() != "r" or parts[2].lower() != "comments":
            return urlunparse(
                (
                    parsed.scheme or "https",
                    parsed.netloc,
                    parsed.path,
                    parsed.params,
                    "",
                    "",
                )
            )
        canonical_parts = parts[:5] if len(parts) >= 5 else parts[:4]
        canonical_path = "/" + "/".join(canonical_parts) + "/"
        return urlunparse(
            (
                parsed.scheme or "https",
                parsed.netloc,
                canonical_path,
                "",
                "",
                "",
            )
        )

    def normalize_link(self, url: str) -> str:
        try:
            parsed = urlparse(url)
        except ValueError:
            return url
        if self._is_comment_permalink(parsed):
            return self._normalize_comment_permalink(parsed)
        return url

    def is_publication_url(self, url: str) -> bool:
        parsed = urlparse(url)
        if self._is_comment_permalink(parsed):
            return False
        return super().is_publication_url(url)

    def should_skip_url(self, url: str) -> bool:
        try:
            parsed = urlparse(url)
        except ValueError:
            return False
        return self._is_comment_permalink(parsed)


def build() -> RedditHandler:
    return RedditHandler(
        name="reddit",
        content_hosts={"reddit.com", "www.reddit.com", "old.reddit.com"},
        publication_patterns=[
            re.compile(r"^/r/[^/\s]+/comments/[A-Za-z0-9]+(?:/[^/\s?#]+)?/?$"),
        ],
        discovery_patterns=[
            re.compile(r"^/r/(all|popular)/?$"),
            re.compile(r"^/r/[^/]+/?$"),
            re.compile(r"^/r/[^/]+/(hot|new|top|rising)/?$"),
            re.compile(r"^/search/?$"),
            re.compile(r"^/search\.json$"),  # JSON API endpoint — avoids bot detection
        ],
        profile_patterns=[re.compile(r"^/user/[^/]+/?$")],
        link_patterns=[
            re.compile(r"https?://(?:www\.)?reddit\.com/r/[^/\s]+/comments/[A-Za-z0-9]+(?:/[^\"'\s<>]+)?"),
            re.compile(r"/r/[^/\s]+/comments/[A-Za-z0-9]+(?:/[^\"'\s<>]+)?"),
        ],
    )
