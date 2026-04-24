from __future__ import annotations

from typing import List

import httpx

CERTSI_ALL = "https://www.cert.si/misp/urls/all.txt"
CERTSI_LAST = "https://www.cert.si/misp/urls/last.txt"


def fetch_feed(list_name: str = "all", limit: int | None = None, user_agent: str | None = None) -> List[str]:
    url = CERTSI_ALL if list_name == "all" else CERTSI_LAST
    headers = {"User-Agent": user_agent or "ScamScopeBot/0.1 (+contact)"}
    with httpx.Client(timeout=30.0, headers=headers) as client:
        resp = client.get(url)
        resp.raise_for_status()
        lines = []
        for raw in resp.text.splitlines():
            raw = raw.strip()
            if not raw:
                continue
            if "," in raw:
                # format: date,url
                parts = raw.split(",", 1)
                if len(parts) == 2:
                    candidate = parts[1].strip()
                else:
                    candidate = raw
            else:
                candidate = raw
            if candidate:
                lines.append(candidate)
    if limit is not None and limit > 0:
        return lines[:limit]
    return lines
