from __future__ import annotations

import httpx

from config import CrawlerConfig


def internal_api_headers(config: CrawlerConfig) -> dict[str, str] | None:
    token = (config.internal_api_token or "").strip()
    if not token:
        return None
    return {"X-Internal-Token": token}


def internal_api_client(config: CrawlerConfig, timeout_s: float) -> httpx.Client:
    return httpx.Client(timeout=timeout_s, headers=internal_api_headers(config))
