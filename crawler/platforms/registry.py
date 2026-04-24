from __future__ import annotations

from .base import PlatformHandler
from .facebook import build as build_facebook
from .instagram import build as build_instagram
from .linkedin import build as build_linkedin
from .reddit import build as build_reddit
from .tiktok import build as build_tiktok
from .x import build as build_x
from .youtube import build as build_youtube

_HANDLERS: dict[str, PlatformHandler] = {
    "facebook": build_facebook(),
    "instagram": build_instagram(),
    "linkedin": build_linkedin(),
    "reddit": build_reddit(),
    "tiktok": build_tiktok(),
    "x": build_x(),
    "youtube": build_youtube(),
}


def get_platform_handler(platform: str | None) -> PlatformHandler | None:
    if not platform:
        return None
    return _HANDLERS.get(platform)
