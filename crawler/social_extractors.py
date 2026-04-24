from __future__ import annotations

import html
import re
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlparse

from platforms.facebook_payloads import extract_facebook_payload_signals

MAX_TEXT_CHARS = 2000
_REDDIT_POST_PATH_RE = re.compile(
    r"^/r/([^/\s]+)/comments/([A-Za-z0-9]+)(?:/([^/\s?#]+))?(?:/.*)?$",
    re.IGNORECASE,
)
_MEDIA_IMAGE_HINT_RE = re.compile(r"\.(?:png|jpe?g|webp|gif)(?:$|[?#])", re.IGNORECASE)
_MEDIA_VIDEO_HINT_RE = re.compile(r"\.(?:mp4|webm|m3u8)(?:$|[?#])", re.IGNORECASE)


def extract_platform_entities(
    entities: dict,
    platform: Optional[str],
    *,
    source_url: str | None = None,
    raw_html: str | None = None,
    network_json: list | None = None,
) -> dict:
    if not platform:
        return {}
    meta = entities.get("meta", {}) if isinstance(entities, dict) else {}
    json_ld = entities.get("json_ld", []) if isinstance(entities, dict) else []
    embedded = entities.get("embedded_json", {}) if isinstance(entities, dict) else {}

    result: dict = {"platform": platform}

    post = _extract_post_from_json_ld(json_ld)
    profile = _extract_profile_from_json_ld(json_ld)
    if post:
        result["post"] = post
        result["source"] = "json_ld"
    if profile:
        result["profile"] = profile

    platform_data = {}
    if platform == "youtube":
        platform_data = _extract_youtube(embedded)
    elif platform == "reddit":
        platform_data = _extract_reddit(
            embedded,
            source_url=source_url
            or (entities.get("source_url") if isinstance(entities, dict) else None),
        )
    elif platform == "tiktok":
        platform_data = _extract_tiktok(embedded)
    elif platform == "instagram":
        platform_data = _extract_instagram(embedded)
    elif platform == "x":
        _x_url = source_url or (entities.get("source_url") if isinstance(entities, dict) else None)
        platform_data = _extract_x(embedded, network_json=network_json, source_url=_x_url)
    elif platform == "facebook":
        platform_data = _extract_facebook(
            meta,
            embedded,
            source_url=source_url
            or (entities.get("source_url") if isinstance(entities, dict) else None),
            raw_html=raw_html,
            network_json=network_json,
            page_hints=entities.get("page_hints") if isinstance(entities, dict) else None,
        )
    elif platform == "linkedin":
        platform_data = _extract_meta_post(meta)

    if platform_data:
        result.update(platform_data)
        result["source"] = result.get("source") or "embedded_json"

    if "post" not in result:
        fallback = _extract_meta_post(meta)
        if fallback:
            result.update(fallback)
            result["source"] = result.get("source") or "meta"

    return result if len(result) > 1 else {}


def _extract_facebook(
    meta: Any,
    embedded: Any,
    *,
    source_url: str | None = None,
    raw_html: str | None = None,
    network_json: list | None = None,
    page_hints: dict | None = None,
) -> dict:
    meta_post_payload = _extract_meta_post(meta)
    meta_post = meta_post_payload.get("post", {}) if isinstance(meta_post_payload, dict) else {}
    payload_signals = extract_facebook_payload_signals(
        raw_html or "",
        source_url=source_url,
        embedded_json=embedded,
        network_json=network_json,
        page_hints=page_hints if isinstance(page_hints, dict) else None,
        limit=12,
    )
    # Extract publication date from meta tags (article:published_time, og:updated_time)
    og_meta = meta.get("og", {}) if isinstance(meta, dict) else {}
    article_meta = meta.get("article", {}) if isinstance(meta, dict) else {}
    published_time = _first_text(
        article_meta.get("article:published_time"),
        og_meta.get("og:updated_time"),
        og_meta.get("article:published_time"),
    )
    post = {
        "title": _first_text(
            *(payload_signals.get("titles") or []),
            meta_post.get("title"),
        ),
        "text": _first_text(
            *(payload_signals.get("captions") or []),
            *(payload_signals.get("texts") or []),
            meta_post.get("description"),
        ),
        "caption": _first_text(*(payload_signals.get("captions") or [])),
        "description": _first_text(
            *(payload_signals.get("descriptions") or []),
            meta_post.get("description"),
        ),
        "author": _first_text(
            *(payload_signals.get("authors") or []),
            meta_post.get("author"),
        ),
        "published_at": published_time,
        "image": _first_text(
            *(payload_signals.get("images") or []),
            meta_post.get("image"),
            meta_post.get("thumbnail"),
        ),
        "images": (payload_signals.get("images") or [])[:4],
        "image_contexts": (payload_signals.get("image_contexts") or [])[:6],
        "thumbnail": _first_text(
            *(payload_signals.get("images") or []),
            meta_post.get("thumbnail"),
            meta_post.get("image"),
        ),
        "video_url": _first_text(
            *(payload_signals.get("videos") or []),
            meta_post.get("video_url"),
        ),
        "videos": (payload_signals.get("videos") or [])[:2],
        "video_contexts": (payload_signals.get("video_contexts") or [])[:6],
        "signal_texts": (payload_signals.get("texts") or [])[:8],
        "signal_titles": (payload_signals.get("titles") or [])[:6],
        "signal_descriptions": (payload_signals.get("descriptions") or [])[:6],
    }
    post = _drop_empty(post)
    result: dict = {}
    if post:
        result["post"] = post
    if payload_signals:
        result["signals"] = {
            "text_count": len(payload_signals.get("texts") or []),
            "caption_count": len(payload_signals.get("captions") or []),
            "title_count": len(payload_signals.get("titles") or []),
            "author_count": len(payload_signals.get("authors") or []),
            "image_count": len(payload_signals.get("images") or []),
            "video_count": len(payload_signals.get("videos") or []),
        }
    return result


def _extract_post_from_json_ld(items: Any) -> dict:
    for item in _iter_items(items):
        if not isinstance(item, dict):
            continue
        types = _types(item)
        if not types:
            continue
        if not any(t in ("socialmediaposting", "videoobject", "newsarticle", "article", "blogposting") for t in types):
            continue
        post = {
            "title": _first_text(item.get("headline"), item.get("name")),
            "description": _first_text(item.get("description"), item.get("articleBody")),
            "url": _first_text(item.get("url"), item.get("mainEntityOfPage")),
            "date_published": _first_text(item.get("datePublished"), item.get("uploadDate")),
            "date_modified": _first_text(item.get("dateModified")),
            "author": _extract_author(item.get("author")),
            "image": _extract_image(item.get("image")),
        }
        post = _drop_empty(post)
        if post:
            stats = _extract_interactions(item.get("interactionStatistic"))
            if stats:
                post["engagement"] = stats
            return post
    return {}


def _extract_profile_from_json_ld(items: Any) -> dict:
    for item in _iter_items(items):
        if not isinstance(item, dict):
            continue
        types = _types(item)
        if not types:
            continue
        if not any(t in ("person", "organization", "profilepage") for t in types):
            continue
        profile = {
            "name": _first_text(item.get("name")),
            "url": _first_text(item.get("url")),
            "description": _first_text(item.get("description")),
            "image": _extract_image(item.get("image")),
            "same_as": _as_list(item.get("sameAs")),
        }
        return _drop_empty(profile)
    return {}


def _extract_youtube(embedded: Any) -> dict:
    if not isinstance(embedded, dict):
        return {}
    player = embedded.get("yt_initial_player_response") or embedded.get("ytInitialPlayerResponse")
    if not isinstance(player, dict):
        return {}
    details = player.get("videoDetails", {}) if isinstance(player.get("videoDetails"), dict) else {}
    micro = {}
    micro_root = player.get("microformat", {})
    if isinstance(micro_root, dict):
        micro = micro_root.get("playerMicroformatRenderer", {}) if isinstance(micro_root.get("playerMicroformatRenderer"), dict) else {}
    post = {
        "id": details.get("videoId"),
        "title": _first_text(details.get("title")),
        "description": _first_text(details.get("shortDescription")),
        "author": _first_text(details.get("author")),
        "channel_id": details.get("channelId"),
        "view_count": _coerce_int(details.get("viewCount")),
        "length_seconds": _coerce_int(details.get("lengthSeconds")),
        "publish_date": _first_text(micro.get("publishDate")),
        "category": _first_text(micro.get("category")),
        "thumbnail": _extract_image(details.get("thumbnail")),
    }
    post = _drop_empty(post)
    return {"post": post} if post else {}


def _extract_reddit(embedded: Any, source_url: str | None = None) -> dict:
    if embedded is None:
        return {}
    target_subreddit, target_post_id, target_path = _extract_reddit_target(source_url)
    candidates: list[tuple[int, Dict[str, Any]]] = []
    seen: set[tuple[str, str, str]] = set()
    for node in _iter_reddit_post_nodes(embedded):
        post = _build_reddit_post(node, fallback_source_url=source_url)
        if not post:
            continue
        key = (
            str(post.get("permalink") or ""),
            str(post.get("title") or ""),
            str(post.get("author") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        score = _score_reddit_post(
            node,
            post,
            target_subreddit=target_subreddit,
            target_post_id=target_post_id,
            target_path=target_path,
        )
        candidates.append((score, post))
    if not candidates:
        return {}
    candidates.sort(key=lambda item: item[0], reverse=True)
    return {"post": candidates[0][1]}


def _extract_reddit_target(
    source_url: str | None,
) -> tuple[str | None, str | None, str | None]:
    if not source_url:
        return None, None, None
    try:
        parsed = urlparse(str(source_url))
    except ValueError:
        return None, None, None
    match = _REDDIT_POST_PATH_RE.match(parsed.path or "")
    if not match:
        return None, None, None
    subreddit = match.group(1).strip().lower()
    post_id = match.group(2).strip().lower()
    slug = (match.group(3) or "").strip()
    canonical_path = f"/r/{subreddit}/comments/{post_id}/"
    if slug:
        canonical_path += f"{slug}/"
    return subreddit, post_id, canonical_path


def _iter_reddit_post_nodes(data: Any) -> Iterable[dict]:
    for node in _iter_nodes(data, max_nodes=12000, max_depth=9):
        if not isinstance(node, dict):
            continue
        kind = str(node.get("kind") or "").strip().lower()
        if kind == "t3" and isinstance(node.get("data"), dict):
            yield node["data"]
            continue
        if all(key in node for key in ("title", "subreddit", "author")):
            yield node


def _extract_reddit_post_id(node: dict, permalink: str | None = None) -> str | None:
    if not isinstance(node, dict):
        return None
    raw_id = node.get("id")
    if isinstance(raw_id, str) and raw_id.strip():
        return raw_id.strip().lower()
    name = node.get("name")
    if isinstance(name, str) and name.lower().startswith("t3_"):
        value = name[3:].strip()
        if value:
            return value.lower()
    _, post_id, _ = _extract_reddit_target(permalink)
    return post_id


def _extract_reddit_subreddit(node: dict) -> str | None:
    if not isinstance(node, dict):
        return None
    raw = node.get("subreddit")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    prefixed = node.get("subreddit_name_prefixed")
    if isinstance(prefixed, str):
        cleaned = prefixed.strip()
        if cleaned.lower().startswith("r/"):
            cleaned = cleaned[2:]
        if cleaned:
            return cleaned
    return None


def _clean_reddit_html_text(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = html.unescape(value)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return None
    return _truncate(text)


def _normalize_reddit_permalink(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = html.unescape(value).strip()
    if not raw:
        return None
    if raw.startswith("//"):
        raw = f"https:{raw}"
    elif raw.startswith("/"):
        raw = f"https://www.reddit.com{raw}"
    try:
        parsed = urlparse(raw)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    if "reddit.com" not in (parsed.netloc or "").lower():
        return raw
    path = parsed.path or "/"
    return f"https://www.reddit.com{path}"


def _normalize_reddit_media_url(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = html.unescape(value).strip()
    if not raw:
        return None
    if raw.startswith("//"):
        raw = f"https:{raw}"
    elif raw.startswith("/"):
        raw = f"https://www.reddit.com{raw}"
    try:
        parsed = urlparse(raw)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    return raw


def _is_probable_image_url(url: str) -> bool:
    lower = url.lower()
    if _MEDIA_IMAGE_HINT_RE.search(lower):
        return True
    return any(host in lower for host in ("i.redd.it", "preview.redd.it", "external-preview.redd.it"))


def _is_probable_video_url(url: str) -> bool:
    lower = url.lower()
    if _MEDIA_VIDEO_HINT_RE.search(lower):
        return True
    if "v.redd.it" in lower:
        return True
    if "reddit_video" in lower:
        return True
    return False


def _extract_reddit_media(node: dict) -> tuple[list[str], list[str]]:
    images: list[str] = []
    videos: list[str] = []
    seen_images: set[str] = set()
    seen_videos: set[str] = set()

    def add_image(value: Any) -> None:
        cleaned = _normalize_reddit_media_url(value)
        if not cleaned or not _is_probable_image_url(cleaned):
            return
        key = cleaned.lower()
        if key in seen_images:
            return
        seen_images.add(key)
        images.append(cleaned)

    def add_video(value: Any) -> None:
        cleaned = _normalize_reddit_media_url(value)
        if not cleaned or not _is_probable_video_url(cleaned):
            return
        key = cleaned.lower()
        if key in seen_videos:
            return
        seen_videos.add(key)
        videos.append(cleaned)

    def add_media(value: Any) -> None:
        cleaned = _normalize_reddit_media_url(value)
        if not cleaned:
            return
        if _is_probable_video_url(cleaned):
            add_video(cleaned)
        elif _is_probable_image_url(cleaned):
            add_image(cleaned)

    preview = node.get("preview")
    if isinstance(preview, dict):
        images_list = preview.get("images")
        if isinstance(images_list, list):
            for item in images_list:
                if not isinstance(item, dict):
                    continue
                source = item.get("source")
                if isinstance(source, dict):
                    add_image(source.get("url"))
                resolutions = item.get("resolutions")
                if isinstance(resolutions, list):
                    for resolution in resolutions:
                        if isinstance(resolution, dict):
                            add_image(resolution.get("url"))
        video_preview = preview.get("reddit_video_preview")
        if isinstance(video_preview, dict):
            add_video(video_preview.get("fallback_url"))

    media_metadata = node.get("media_metadata")
    if isinstance(media_metadata, dict):
        for media_item in media_metadata.values():
            if not isinstance(media_item, dict):
                continue
            source = media_item.get("s")
            if isinstance(source, dict):
                add_image(source.get("u"))
                add_video(source.get("mp4"))
                add_video(source.get("gif"))
            previews = media_item.get("p")
            if isinstance(previews, list):
                for preview_item in previews:
                    if isinstance(preview_item, dict):
                        add_image(preview_item.get("u"))

    for media_key in ("secure_media", "media"):
        media = node.get(media_key)
        if not isinstance(media, dict):
            continue
        reddit_video = media.get("reddit_video")
        if isinstance(reddit_video, dict):
            add_video(reddit_video.get("fallback_url"))

    add_media(node.get("url_overridden_by_dest"))
    add_media(node.get("url"))
    add_image(node.get("thumbnail"))

    return images, videos


def _build_reddit_post(node: dict, *, fallback_source_url: str | None = None) -> dict:
    if not isinstance(node, dict):
        return {}
    title = _first_text(node.get("title"))
    if not title:
        return {}
    text_value = _first_text(node.get("selftext")) or _clean_reddit_html_text(node.get("selftext_html"))
    permalink = _normalize_reddit_permalink(node.get("permalink"))
    if not permalink and fallback_source_url:
        _, _, fallback_path = _extract_reddit_target(fallback_source_url)
        if fallback_path:
            permalink = f"https://www.reddit.com{fallback_path}"
    images, videos = _extract_reddit_media(node)
    # Convert created_utc (Unix timestamp) to ISO 8601 string
    created_utc_raw = node.get("created_utc")
    published_at: str | None = None
    if created_utc_raw is not None:
        try:
            import datetime as _dt
            ts = float(created_utc_raw)
            published_at = _dt.datetime.utcfromtimestamp(ts).strftime("%Y-%m-%dT%H:%M:%SZ")
        except (TypeError, ValueError, OSError):
            published_at = _first_text(created_utc_raw)
    payload = {
        "title": title,
        "text": text_value,
        "description": text_value or title,
        "author": _first_text(node.get("author")),
        "subreddit": _first_text(_extract_reddit_subreddit(node)),
        "permalink": permalink,
        "url": permalink
        or _normalize_reddit_permalink(node.get("url"))
        or _normalize_reddit_media_url(node.get("url")),
        "score": _coerce_int(node.get("score")),
        "num_comments": _coerce_int(node.get("num_comments")),
        "created_utc": _first_text(node.get("created_utc")),
        "published_at": published_at,
    }
    if images:
        payload["image"] = images[0]
        payload["images"] = images[:6]
    if videos:
        payload["video_url"] = videos[0]
        payload["videos"] = videos[:3]
    return _drop_empty(payload)


def _score_reddit_post(
    node: dict,
    post: dict,
    *,
    target_subreddit: str | None,
    target_post_id: str | None,
    target_path: str | None,
) -> int:
    score = 0
    title = str(post.get("title") or "")
    text_value = str(post.get("text") or "")
    score += min(40, len(title) // 8) if title else 0
    score += min(40, len(text_value) // 40) if text_value else 0
    if post.get("image"):
        score += 24
    if post.get("video_url"):
        score += 30
    comments_count = _coerce_int(node.get("num_comments"))
    if comments_count and comments_count > 0:
        score += min(30, comments_count // 10)

    permalink = str(post.get("permalink") or "")
    post_id = _extract_reddit_post_id(node, permalink)
    subreddit = str(post.get("subreddit") or "").strip().lower()

    if target_post_id:
        if post_id == target_post_id:
            score += 320
        elif post_id:
            score -= 140
    if target_subreddit:
        if subreddit == target_subreddit:
            score += 90
        elif subreddit:
            score -= 25
    if target_path and permalink:
        try:
            permalink_path = (urlparse(permalink).path or "").lower()
        except ValueError:
            permalink_path = ""
        if permalink_path.startswith(target_path):
            score += 140

    return score


def _extract_tiktok(embedded: Any) -> dict:
    item_module = _find_value_by_key(embedded, "ItemModule")
    if not isinstance(item_module, dict):
        item_module = _find_value_by_key(embedded, "itemModule")
    if not isinstance(item_module, dict) or not item_module:
        return {}
    item = next(iter(item_module.values()))
    if not isinstance(item, dict):
        return {}
    stats = item.get("stats", {}) if isinstance(item.get("stats"), dict) else {}
    post = {
        "id": item.get("id") or item.get("itemId"),
        "description": _first_text(item.get("desc")),
        "create_time": _first_text(item.get("createTime")),
        "author": _first_text(item.get("author"), item.get("authorName")),
        "play_count": _coerce_int(stats.get("playCount")),
        "digg_count": _coerce_int(stats.get("diggCount")),
        "share_count": _coerce_int(stats.get("shareCount")),
        "comment_count": _coerce_int(stats.get("commentCount")),
        "cover": _first_text(item.get("cover"), item.get("originCover")),
    }
    post = _drop_empty(post)
    return {"post": post} if post else {}


def _extract_instagram(embedded: Any) -> dict:
    node = _find_first_dict_with_keys(embedded, ["shortcode_media"])
    if not isinstance(node, dict):
        return {}
    media = node.get("shortcode_media")
    if not isinstance(media, dict):
        return {}
    caption = None
    caption_edges = media.get("edge_media_to_caption", {}).get("edges") if isinstance(media.get("edge_media_to_caption"), dict) else None
    if isinstance(caption_edges, list) and caption_edges:
        first_edge = caption_edges[0].get("node") if isinstance(caption_edges[0], dict) else None
        if isinstance(first_edge, dict):
            caption = first_edge.get("text")
    owner = media.get("owner", {}) if isinstance(media.get("owner"), dict) else {}
    likes = None
    if isinstance(media.get("edge_media_preview_like"), dict):
        likes = media.get("edge_media_preview_like", {}).get("count")
    comments = None
    if isinstance(media.get("edge_media_to_comment"), dict):
        comments = media.get("edge_media_to_comment", {}).get("count")
    post = {
        "id": media.get("id"),
        "shortcode": media.get("shortcode"),
        "caption": _first_text(caption),
        "timestamp": _first_text(media.get("taken_at_timestamp")),
        "is_video": media.get("is_video"),
        "video_url": _first_text(media.get("video_url")),
        "display_url": _first_text(media.get("display_url")),
        "like_count": _coerce_int(likes),
        "comment_count": _coerce_int(comments),
        "author": _first_text(owner.get("username")),
    }
    post = _drop_empty(post)
    return {"post": post} if post else {}


_X_STATUS_ID_RE = re.compile(r"/(?:i/(?:web/)?)?status/(\d+)", re.IGNORECASE)
_X_USERNAME_RE = re.compile(r"x\.com/([A-Za-z0-9_]{1,50})/status/", re.IGNORECASE)


def _x_tweet_id_from_url(url: str | None) -> str | None:
    """Extract the tweet ID from an X status URL."""
    if not url:
        return None
    m = _X_STATUS_ID_RE.search(url)
    return m.group(1) if m else None


def _x_author_from_url(url: str | None) -> str | None:
    """Extract the author username from an X status URL like x.com/username/status/..."""
    if not url:
        return None
    m = _X_USERNAME_RE.search(url)
    if m:
        username = m.group(1)
        # /i/status/ URLs have no real username
        if username.lower() == "i":
            return None
        return username
    return None


def _build_x_post_from_tweet_node(tweet: dict, payload: Any) -> dict | None:
    """Build a post dict from a tweet result node (must have a 'legacy' sub-dict with text)."""
    legacy = tweet.get("legacy")
    if not isinstance(legacy, dict):
        return None
    text = _first_text(legacy.get("full_text"), legacy.get("text"))
    if not text:
        return None
    user: dict = {}
    core = tweet.get("core", {})
    if isinstance(core, dict):
        user_result = core.get("user_results", {}).get("result") if isinstance(core.get("user_results"), dict) else None
        if isinstance(user_result, dict):
            user = user_result.get("legacy", {}) if isinstance(user_result.get("legacy"), dict) else user_result
    if not user:
        user = _find_first_dict_with_keys(payload, ["screen_name", "name"]) or {}
    post = {
        "id": tweet.get("rest_id") or legacy.get("id_str"),
        "text": text,
        "created_at": _first_text(legacy.get("created_at")),
        "favorite_count": _coerce_int(legacy.get("favorite_count")),
        "retweet_count": _coerce_int(legacy.get("retweet_count")),
        "reply_count": _coerce_int(legacy.get("reply_count")),
        "quote_count": _coerce_int(legacy.get("quote_count")),
        "author": _first_text(user.get("screen_name"), user.get("name")),
        "author_id": _first_text(user.get("id_str"), user.get("rest_id")),
        "author_display_name": _first_text(user.get("name")) if user.get("screen_name") else None,
    }
    post = _drop_empty(post)
    return post if post else None


def _extract_x_from_payload(payload: Any, tweet_id: str | None = None) -> dict:
    """Extract tweet metadata from a single JSON payload (embedded or network).

    If tweet_id is provided, only returns the tweet matching that ID.
    Otherwise returns the first tweet found with a non-empty text.
    """
    best: dict | None = None
    for node in _iter_nodes(payload):
        if not isinstance(node, dict):
            continue
        if "legacy" not in node:
            continue
        node_id = str(node.get("rest_id") or "").strip()
        legacy = node.get("legacy")
        if not isinstance(legacy, dict):
            continue
        node_id = node_id or str(legacy.get("id_str") or "").strip()
        if tweet_id and node_id == tweet_id:
            # Exact match — use this tweet
            post = _build_x_post_from_tweet_node(node, payload)
            if post:
                return {"post": post}
        elif not tweet_id and best is None:
            post = _build_x_post_from_tweet_node(node, payload)
            if post:
                best = post
    if best is not None:
        return {"post": best}
    return {}


def _extract_x(embedded: Any, network_json: list | None = None, source_url: str | None = None) -> dict:
    tweet_id = _x_tweet_id_from_url(source_url)
    # Try embedded JSON first (script tags with __NEXT_DATA__ etc.)
    result = _extract_x_from_payload(embedded, tweet_id=tweet_id)
    if result:
        _x_fill_author_from_url(result, source_url)
        return result
    # Fall back to network_json GraphQL API responses (primary source for modern X)
    if network_json:
        for payload in network_json:
            result = _extract_x_from_payload(payload, tweet_id=tweet_id)
            if result:
                _x_fill_author_from_url(result, source_url)
                return result
    # JSON extraction failed — build minimal post from URL metadata if possible
    author = _x_author_from_url(source_url)
    if author or tweet_id:
        post: dict = {}
        if tweet_id:
            post["id"] = tweet_id
        if author:
            post["author"] = author
        return {"post": post}
    return {}


def _x_fill_author_from_url(result: dict, source_url: str | None) -> None:
    """Backfill missing author from the URL path (e.g. x.com/username/status/...)."""
    post = result.get("post")
    if not isinstance(post, dict):
        return
    if post.get("author"):
        return
    username = _x_author_from_url(source_url)
    if username:
        post["author"] = username


def _extract_meta_post(meta: Any) -> dict:
    if not isinstance(meta, dict):
        return {}
    og = meta.get("og", {}) if isinstance(meta.get("og"), dict) else {}
    tw = meta.get("twitter", {}) if isinstance(meta.get("twitter"), dict) else {}
    image = _first_text(og.get("og:image"), tw.get("twitter:image"))
    post = {
        "title": _first_text(og.get("og:title"), tw.get("twitter:title")),
        "description": _first_text(og.get("og:description"), tw.get("twitter:description")),
        "url": _first_text(og.get("og:url")),
        "image": image,
        "thumbnail": image,
        "video_url": _first_text(
            og.get("og:video:secure_url"),
            og.get("og:video:url"),
            og.get("og:video"),
            tw.get("twitter:player:stream"),
            tw.get("twitter:player"),
        ),
        "author": _first_text(tw.get("twitter:creator")),
    }
    post = _drop_empty(post)
    return {"post": post} if post else {}


def _extract_author(author: Any) -> Optional[str]:
    if isinstance(author, dict):
        return author.get("name")
    if isinstance(author, list):
        for item in author:
            if isinstance(item, dict) and item.get("name"):
                return item.get("name")
            if isinstance(item, str):
                return item
    if isinstance(author, str):
        return author
    return None


def _extract_image(image: Any) -> Optional[str]:
    if isinstance(image, dict):
        return image.get("url") or image.get("contentUrl")
    if isinstance(image, list):
        for item in image:
            if isinstance(item, dict) and (item.get("url") or item.get("contentUrl")):
                return item.get("url") or item.get("contentUrl")
            if isinstance(item, str):
                return item
    if isinstance(image, str):
        return image
    return None


def _extract_interactions(stats: Any) -> dict:
    if not stats:
        return {}
    stats_list = stats if isinstance(stats, list) else [stats]
    output: dict = {}
    for item in stats_list:
        if not isinstance(item, dict):
            continue
        count = item.get("userInteractionCount")
        interaction_type = item.get("interactionType") or item.get("name")
        if isinstance(interaction_type, dict):
            interaction_type = interaction_type.get("@type") or interaction_type.get("name")
        if interaction_type:
            key = str(interaction_type).split("/")[-1].lower()
            output[key] = _coerce_int(count) if count is not None else count
    return _drop_empty(output)


def _iter_items(value: Any) -> Iterable[Any]:
    if isinstance(value, list):
        return value
    if value is None:
        return []
    return [value]


def _types(item: dict) -> List[str]:
    raw = item.get("@type")
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(t).lower() for t in raw]
    return [str(raw).lower()]


def _find_first_dict_with_keys(data: Any, keys: List[str]) -> Optional[dict]:
    for node in _iter_nodes(data):
        if isinstance(node, dict) and all(key in node for key in keys):
            return node
    return None


def _find_value_by_key(data: Any, key: str) -> Any:
    for node in _iter_nodes(data):
        if isinstance(node, dict) and key in node:
            return node.get(key)
    return None


def _iter_nodes(data: Any, max_nodes: int = 5000, max_depth: int = 6) -> Iterable[Any]:
    stack = [(data, 0)]
    seen = 0
    while stack and seen < max_nodes:
        node, depth = stack.pop()
        seen += 1
        yield node
        if depth >= max_depth:
            continue
        if isinstance(node, dict):
            for value in node.values():
                stack.append((value, depth + 1))
        elif isinstance(node, list):
            for value in node:
                stack.append((value, depth + 1))


def _first_text(*values: Any) -> Optional[str]:
    for value in values:
        if value is None:
            continue
        if isinstance(value, str):
            return _truncate(value)
        if isinstance(value, (int, float)):
            return str(value)
    return None


def _as_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _truncate(text: str, limit: int = MAX_TEXT_CHARS) -> str:
    if text is None:
        return text
    if len(text) <= limit:
        return text
    return text[:limit] + "..."


def _coerce_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def _drop_empty(payload: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in payload.items() if value not in (None, "", [], {})}
