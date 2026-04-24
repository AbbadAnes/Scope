"""Comment extraction for Reddit, X (Twitter), and Facebook publications."""
from __future__ import annotations

import datetime
import json
import logging
import re
from typing import Any

logger = logging.getLogger("scamscope.crawler")

_X_STATUS_RE = re.compile(r"x\.com/(?:[^/]+)/status/(\d+)", re.IGNORECASE)
_REDDIT_PATH_RE = re.compile(
    r"reddit\.com/r/([^/\s]+)/comments/([A-Za-z0-9]+)", re.IGNORECASE
)


# ---------------------------------------------------------------------------
# Reddit
# ---------------------------------------------------------------------------

def extract_reddit_comments(
    embedded_json: Any,
    *,
    source_url: str | None = None,
    limit: int = 20,
) -> list[dict]:
    """Extract top-level comments from Reddit's embedded JSON (listing format)."""
    comments: list[dict] = []
    if not embedded_json:
        return comments

    # Reddit JSON API returns [post_listing, comments_listing]
    listings = embedded_json if isinstance(embedded_json, list) else [embedded_json]

    for listing in listings:
        if not isinstance(listing, dict):
            continue
        kind = listing.get("kind")
        data = listing.get("data") if isinstance(listing.get("data"), dict) else {}
        children = data.get("children") or []
        if kind != "Listing" and not children:
            continue
        for child in children:
            if not isinstance(child, dict):
                continue
            if child.get("kind") != "t1":  # t1 = comment
                continue
            cdata = child.get("data") if isinstance(child.get("data"), dict) else {}
            body = str(cdata.get("body") or "").strip()
            if not body or body in ("[deleted]", "[removed]"):
                continue
            author = str(cdata.get("author") or "").strip()
            comment_id = str(cdata.get("id") or "").strip()
            parent_raw = str(cdata.get("parent_id") or "")
            parent_id = parent_raw.split("_", 1)[-1] if "_" in parent_raw else None
            score = cdata.get("score")
            pub_at = None
            if cdata.get("created_utc") is not None:
                try:
                    ts = float(cdata["created_utc"])
                    pub_at = datetime.datetime.utcfromtimestamp(ts).strftime(
                        "%Y-%m-%dT%H:%M:%SZ"
                    )
                except (TypeError, ValueError):
                    pass
            comments.append(
                {
                    "comment_id": comment_id,
                    "parent_comment_id": parent_id,
                    "author": author or None,
                    "text": body,
                    "published_at": pub_at,
                    "score": int(score) if score is not None else None,
                }
            )
            if len(comments) >= limit:
                break
        if len(comments) >= limit:
            break

    return comments[:limit]


# ---------------------------------------------------------------------------
# X (Twitter)
# ---------------------------------------------------------------------------

def _iter_tweet_nodes(data: Any, max_nodes: int = 2000) -> Any:
    stack = [data]
    seen = 0
    while stack and seen < max_nodes:
        node = stack.pop()
        seen += 1
        yield node
        if isinstance(node, dict):
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)


def extract_x_comments(
    network_json: list | None,
    embedded_json: Any,
    *,
    source_url: str | None = None,
    limit: int = 20,
) -> list[dict]:
    """Extract reply tweets from X GraphQL network responses."""
    comments: list[dict] = []
    tweet_id = None
    if source_url:
        m = _X_STATUS_RE.search(source_url)
        if m:
            tweet_id = m.group(1)

    payloads = list(network_json or [])
    if embedded_json:
        payloads.insert(0, embedded_json)

    for payload in payloads:
        for node in _iter_tweet_nodes(payload):
            if not isinstance(node, dict):
                continue
            legacy = node.get("legacy")
            if not isinstance(legacy, dict):
                continue
            text = str(legacy.get("full_text") or legacy.get("text") or "").strip()
            if not text:
                continue
            node_id = str(node.get("rest_id") or legacy.get("id_str") or "").strip()
            if not node_id:
                continue
            # Skip the source tweet itself
            if tweet_id and node_id == tweet_id:
                continue
            # Only include replies to the source tweet
            in_reply_to = str(legacy.get("in_reply_to_status_id_str") or "").strip()
            if tweet_id and in_reply_to != tweet_id:
                continue
            # Extract author from core user data
            author = None
            core = node.get("core", {})
            if isinstance(core, dict):
                ur = core.get("user_results", {})
                if isinstance(ur, dict):
                    result = ur.get("result", {})
                    if isinstance(result, dict):
                        ul = result.get("legacy", result)
                        if isinstance(ul, dict):
                            author = ul.get("screen_name") or ul.get("name")
            pub_at = None
            created_at = legacy.get("created_at")
            if created_at:
                try:
                    pub_at = datetime.datetime.strptime(
                        created_at, "%a %b %d %H:%M:%S +0000 %Y"
                    ).strftime("%Y-%m-%dT%H:%M:%SZ")
                except (ValueError, TypeError):
                    pass
            score = None
            fav = legacy.get("favorite_count")
            if fav is not None:
                try:
                    score = int(fav)
                except (TypeError, ValueError):
                    pass
            comments.append(
                {
                    "comment_id": node_id,
                    "parent_comment_id": in_reply_to or None,
                    "author": str(author) if author else None,
                    "text": text,
                    "published_at": pub_at,
                    "score": score,
                }
            )
            if len(comments) >= limit:
                break
        if len(comments) >= limit:
            break

    return comments[:limit]


# ---------------------------------------------------------------------------
# Facebook
# ---------------------------------------------------------------------------

def extract_facebook_comments(
    page_hints: dict | None,
    *,
    limit: int = 20,
) -> list[dict]:
    """Extract comments from Facebook page_hints (extracted via browser).

    Facebook comment threads are stored in page_hints['comment_blocks'] if the
    browser extraction hook captures them.  We use visible_text_blocks as a
    fallback for pages where JS comments are in-DOM.
    """
    if not isinstance(page_hints, dict):
        return []
    comments: list[dict] = []
    raw_comments = page_hints.get("comment_blocks") or []
    if isinstance(raw_comments, list):
        for item in raw_comments:
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            comments.append(
                {
                    "comment_id": str(item.get("id") or "").strip() or None,
                    "parent_comment_id": None,
                    "author": str(item.get("author") or "").strip() or None,
                    "text": text,
                    "published_at": item.get("published_at"),
                    "score": item.get("score"),
                }
            )
            if len(comments) >= limit:
                break
    return comments[:limit]


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------

def extract_comments(
    platform: str | None,
    *,
    embedded_json: Any = None,
    network_json: list | None = None,
    page_hints: dict | None = None,
    source_url: str | None = None,
    limit: int = 20,
) -> list[dict]:
    """Dispatch comment extraction to the right platform handler."""
    if platform == "reddit":
        return extract_reddit_comments(embedded_json, source_url=source_url, limit=limit)
    if platform in ("x", "twitter"):
        return extract_x_comments(
            network_json, embedded_json, source_url=source_url, limit=limit
        )
    if platform == "facebook":
        return extract_facebook_comments(page_hints, limit=limit)
    return []
