from __future__ import annotations

import re

from .base import PlatformHandler


def build() -> PlatformHandler:
    return PlatformHandler(
        name="linkedin",
        content_hosts={"linkedin.com", "www.linkedin.com"},
        non_content_hosts={"developer.linkedin.com", "business.linkedin.com", "learning.linkedin.com"},
        publication_patterns=[
            re.compile(r"^/posts/.+"),
            re.compile(r"^/feed/update/.+"),
        ],
        discovery_patterns=[
            re.compile(r"^/feed/?$"),
            re.compile(r"^/search/results/all/?$"),
            re.compile(r"^/search/?$"),
        ],
        profile_patterns=[
            re.compile(r"^/in/[^/]+/?$"),
            re.compile(r"^/company/[^/]+/?$"),
        ],
        login_markers=(
            "sign in to linkedin",
            "linkedin login",
            "sign in",
        ),
    )
