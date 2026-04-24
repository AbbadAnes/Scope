from __future__ import annotations

from typing import List

import httpx

OPENPHISH_FEED = "https://openphish.com/feed.txt"


def fetch_feed(limit: int | None = None, user_agent: str | None = None) -> List[str]:
    headers = {"User-Agent": user_agent or "ScamScopeBot/0.1 (+contact)"}
    with httpx.Client(timeout=30.0, headers=headers, follow_redirects=True) as client:
        resp = client.get(OPENPHISH_FEED)
        resp.raise_for_status()
        lines = [line.strip() for line in resp.text.splitlines() if line.strip()]
    if limit is not None and limit > 0:
        return lines[:limit]
    return lines
