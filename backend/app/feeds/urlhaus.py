from __future__ import annotations

from typing import List

import httpx

URLHAUS_RECENT = "https://urlhaus-api.abuse.ch/v1/urls/recent/"


def fetch_recent(
    limit: int = 100, user_agent: str | None = None, auth_key: str | None = None
) -> List[dict]:
    headers = {
        "User-Agent": user_agent or "ScamScopeBot/0.1 (+contact)",
    }
    if auth_key:
        headers["Auth-Key"] = auth_key
    params = {"limit": limit}
    with httpx.Client(timeout=30.0, headers=headers) as client:
        resp = client.get(URLHAUS_RECENT, params=params)
        resp.raise_for_status()
        payload = resp.json()
    if payload.get("query_status") != "ok":
        return []
    return payload.get("urls", [])
