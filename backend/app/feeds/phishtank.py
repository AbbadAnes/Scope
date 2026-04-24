from __future__ import annotations

from typing import List

import httpx


def fetch_online_valid(api_key: str, user_agent: str, limit: int | None = None) -> List[dict]:
    if not api_key:
        return []
    url = f"https://data.phishtank.com/data/{api_key}/online-valid.json"
    headers = {"User-Agent": user_agent}
    with httpx.Client(timeout=60.0, headers=headers) as client:
        resp = client.get(url)
        resp.raise_for_status()
        payload = resp.json()
    if limit:
        return payload[:limit]
    return payload
