from __future__ import annotations

from dataclasses import dataclass
from html import unescape as html_unescape
import json
import re
from typing import Any, Iterable
from urllib.parse import urlencode, urljoin, urlparse


_UNICODE_ESCAPE_RE = re.compile(r"\\u([0-9a-fA-F]{4})")
_FB_CAPTION_RE = re.compile(
    r'"(?:message|caption|message_preferred_body)"\s*:\s*\{\s*"text"\s*:\s*"((?:[^"\\]|\\["\\/bfnrtu]|\\u[0-9a-fA-F]{4})*)"',
    re.DOTALL,
)
_ABSOLUTE_FACEBOOK_URL_RE = re.compile(
    r"https?://(?:www\.|m\.|mbasic\.|web\.)?facebook\.com/[^\s\"'<>\\]+",
    re.IGNORECASE,
)
_ABSOLUTE_FB_WATCH_URL_RE = re.compile(
    r"https?://(?:www\.)?fb\.watch/[^\s\"'<>\\]+",
    re.IGNORECASE,
)
_RELATIVE_PUBLICATION_URL_RE = re.compile(
    r"(?:/)?(?:"
    r"[^/\s\"'<>]+/posts/[^\s\"'<>]+"
    r"|story\.php\?[^\s\"'<>]+"
    r"|permalink\.php\?[^\s\"'<>]+"
    r"|photo\.php\?[^\s\"'<>]+"
    r"|profile\.php\?[^\s\"'<>]*(?:story_fbid|fbid)=\d+[^\s\"'<>]*"
    r"|watch/\?v=\d+[^\s\"'<>]*"
    r"|videos/\d+/?"
    r"|reel/\d+/?"
    r"|groups/[^/\s\"'<>]+/permalink/\d+/?"
    r"|share/[A-Za-z0-9._/-]+"
    r")",
    re.IGNORECASE,
)
_STORY_ID_RE = re.compile(
    r"['\"]?(?:story_fbid|post_id|fbid)['\"]?\s*[:=]\s*(?:\[\s*)?['\"]?(\d{6,})",
    re.IGNORECASE,
)
_OWNER_ID_RE = re.compile(
    r"['\"]?(?:profile_id|page_id|actor_id|owner_id|user_id|author_id)['\"]?\s*[:=]\s*(?:\[\s*)?['\"]?(\d{5,})",
    re.IGNORECASE,
)
_FACEBOOK_TEMPLATE_URL_RE = re.compile(
    r"(?:\{[^}]+(?:token|id)[^}]*\}|%7b[^%]*(?:token|id)[^%]*%7d|%257b[^%]*(?:token|id)[^%]*%257d|(?:^|[/_])(?:page|story|post|video|actor|owner|profile)_token(?:$|[/_]))",
    re.IGNORECASE,
)

_URL_KEYS = {
    "canonical_story_url",
    "canonical_url",
    "fallback_url",
    "link_url",
    "navigation_url",
    "permalink",
    "permalink_path",
    "permalink_url",
    "post_url",
    "story_permalink_url",
    "story_url",
    "url",
    "url_override",
    "url_path",
    "web_url",
    "browser_url",
    "browser_native_url",
    "wwwurl",
}
_STORY_KEYS = ("story_fbid", "post_id", "fbid")
_OWNER_KEYS = ("profile_id", "page_id", "actor_id", "owner_id", "user_id", "author_id")
_VIDEO_KEYS = ("video_id", "videoid")
_FACEBOOK_SIGNAL_TEXT_KEYS = {
    "body",
    "caption",
    "description",
    "headline",
    "message",
    "message_preferred_body",
    "subtitle",
    "summary",
    "text",
    "translated_text",
}
_FACEBOOK_SIGNAL_TITLE_KEYS = {
    "name",
    "title",
}
_FACEBOOK_SIGNAL_AUTHOR_KEYS = {
    "actor_name",
    "author",
    "author_name",
    "name",
    "owner_name",
    "page_name",
}
_FACEBOOK_SIGNAL_IMAGE_KEYS = {
    "display_url",
    "image",
    "image_url",
    "image_uri",
    "poster",
    "poster_image",
    "preferred_thumbnail",
    "thumbnail",
    "thumbnail_image",
}
_FACEBOOK_SIGNAL_VIDEO_KEYS = {
    "browser_native_hd_url",
    "browser_native_sd_url",
    "browser_native_url",
    "hd_src",
    "playable_url",
    "playable_url_quality_hd",
    "progressive_url",
    "sd_src",
    "video_url",
}
_FACEBOOK_PAYLOAD_NOISE_RE = re.compile(
    r"(bootstrap_keywords|entity_bootstrap|item_logging_|search_result|rechercher sur facebook|nous rencontrons des problemes pour lire cette video|voir la traduction|facebook facebook facebook|nouvelle connexion|new login|login alert|plus tot|nouveau|voir tout|non lu|tout$|parametres de confidentialite|pages d aide|amis|evenements|pokes|vous aimerez peut etre|you may like|notifications?)",
    re.IGNORECASE,
)
_FACEBOOK_SEARCH_UI_RE = re.compile(
    r"(notifications?|login_alerts|group_recommendation|search/top|search/people|watch/hashtag|/hashtag/)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CandidateLink:
    url: str
    source: str
    confidence: float = 0.0
    context: str = ""


def extract_candidate_link_objects(
    raw_html: str,
    base_url: str,
    *,
    network_json: list[Any] | None = None,
    limit: int = 50,
) -> list[CandidateLink]:
    if limit <= 0:
        return []
    found: list[CandidateLink] = []
    seen: set[str] = set()

    def _merge(candidates: Iterable[CandidateLink]) -> None:
        for candidate in candidates:
            if not candidate.url or candidate.url in seen:
                continue
            seen.add(candidate.url)
            found.append(candidate)
            if len(found) >= limit:
                break

    if raw_html:
        decoded_html = _decode_blob(raw_html)
        _merge(_candidate_urls_from_text(decoded_html, base_url=base_url, source="html_urls"))
        if len(found) < limit:
            _merge(
                _reconstruct_story_links_from_text(
                    decoded_html,
                    base_url=base_url,
                    source="html_story_ids",
                )
            )
    if len(found) < limit and network_json:
        for payload in network_json:
            _merge(_candidate_urls_from_payload(payload, base_url=base_url))
            if len(found) >= limit:
                break
    return found


def extract_candidate_links(
    raw_html: str,
    base_url: str,
    *,
    network_json: list[Any] | None = None,
    limit: int = 50,
) -> list[str]:
    return [
        candidate.url
        for candidate in extract_candidate_link_objects(
            raw_html,
            base_url,
            network_json=network_json,
            limit=limit,
        )
    ]


def extract_facebook_payload_signals(
    raw_html: str,
    *,
    source_url: str | None = None,
    embedded_json: Any = None,
    network_json: list[Any] | None = None,
    page_hints: dict[str, Any] | None = None,
    limit: int = 12,
) -> dict[str, Any]:
    if limit <= 0:
        return {}
    texts: list[str] = []
    captions: list[str] = []
    titles: list[str] = []
    descriptions: list[str] = []
    authors: list[str] = []
    images: list[str] = []
    videos: list[str] = []
    image_contexts: list[str] = []
    video_contexts: list[str] = []
    seen_text: set[tuple[str, str]] = set()
    seen_url: set[str] = set()

    def add_text(bucket: list[str], bucket_name: str, value: Any, *, allow_short: bool = False) -> None:
        for text_value in _coerce_signal_texts(value):
            cleaned = _clean_payload_signal_text(text_value, allow_short=allow_short)
            if not cleaned:
                continue
            key = (bucket_name, cleaned.lower())
            if key in seen_text:
                continue
            seen_text.add(key)
            bucket.append(cleaned)
            if len(bucket) >= limit:
                break

    def add_url(bucket: list[str], value: Any, *, allow_video: bool) -> None:
        for url in _coerce_signal_urls(value):
            if not url or url in seen_url:
                continue
            if _FACEBOOK_SEARCH_UI_RE.search(url):
                continue
            if allow_video:
                if not (_looks_like_video_asset(url) or _looks_like_facebook_publication_url(url)):
                    continue
            else:
                if _looks_like_video_asset(url):
                    continue
            seen_url.add(url)
            bucket.append(url)
            if len(bucket) >= limit:
                break

    page_hints = page_hints if isinstance(page_hints, dict) else {}
    for value in page_hints.get("text_blocks") or []:
        add_text(texts, "hint_text", value)
    for value in page_hints.get("media_text_blocks") or []:
        add_text(texts, "media_text", value)
    for item in page_hints.get("media_image_objects") or []:
        if not isinstance(item, dict):
            continue
        add_url(images, item.get("url"), allow_video=False)
        add_text(image_contexts, "image_context", item.get("context"))
    for item in page_hints.get("media_video_objects") or []:
        if not isinstance(item, dict):
            continue
        add_url(videos, item.get("url"), allow_video=True)
        add_text(video_contexts, "video_context", item.get("context"))
    for value in page_hints.get("network_image_urls") or []:
        add_url(images, value, allow_video=False)
    for value in page_hints.get("network_video_urls") or []:
        add_url(videos, value, allow_video=True)

    payload_sources: list[Any] = []
    if embedded_json:
        payload_sources.append(embedded_json)
    if network_json:
        payload_sources.extend(list(network_json)[:20])
    video_surface = _looks_like_facebook_video_surface(source_url or "")
    for source in payload_sources:
        for node in _iter_nodes(source, max_nodes=10000, max_depth=9, skip_dict=_skip_payload_node):
            if not isinstance(node, dict):
                continue
            if video_surface and not _looks_like_video_signal_node(node):
                continue
            context = _extract_context_text(node)
            for key, value in node.items():
                lower = str(key).lower()
                if lower in _FACEBOOK_SIGNAL_TEXT_KEYS:
                    add_text(texts, "text", value)
                    if lower in {"caption", "message", "message_preferred_body"}:
                        add_text(captions, "caption", value)
                    elif lower in {"description", "summary", "subtitle"}:
                        add_text(descriptions, "description", value)
                elif lower in _FACEBOOK_SIGNAL_TITLE_KEYS:
                    add_text(titles, "title", value)
                elif lower in _FACEBOOK_SIGNAL_AUTHOR_KEYS and lower != "name":
                    add_text(authors, "author", value, allow_short=True)
                elif lower in _FACEBOOK_SIGNAL_IMAGE_KEYS:
                    add_url(images, value, allow_video=False)
                    if context:
                        add_text(image_contexts, "image_context", context)
                elif lower in _FACEBOOK_SIGNAL_VIDEO_KEYS:
                    add_url(videos, value, allow_video=True)
                    if context:
                        add_text(video_contexts, "video_context", context)
            if "owner" in node and isinstance(node.get("owner"), dict):
                add_text(authors, "author", node.get("owner"), allow_short=True)
            if "actor" in node and isinstance(node.get("actor"), dict):
                add_text(authors, "author", node.get("actor"), allow_short=True)

    # Fallback: scan raw HTML for inline caption data when video pages fail to render
    # (e.g. Docker can't play the video → DOM text blocks empty → caption hidden).
    if not captions and not texts and raw_html:
        for match in _FB_CAPTION_RE.finditer(raw_html[:3_000_000]):
            value = _decode_blob(match.group(1))
            cleaned = _clean_payload_signal_text(value)
            if not cleaned:
                continue
            key = ("caption", cleaned.lower())
            if key in seen_text:
                continue
            seen_text.add(key)
            captions.append(cleaned)
            texts.append(cleaned)
            if len(captions) >= min(limit, 3):
                break

    summary = {
        "texts": texts[:limit],
        "captions": captions[:limit],
        "titles": titles[:limit],
        "descriptions": descriptions[:limit],
        "authors": authors[:6],
        "images": images[:limit],
        "videos": videos[:limit],
        "image_contexts": image_contexts[:limit],
        "video_contexts": video_contexts[:limit],
    }
    return {key: value for key, value in summary.items() if value}


def _looks_like_facebook_video_surface(url: str) -> bool:
    if not url:
        return False
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    path = (parsed.path or "").rstrip("/").lower()
    return (
        path.startswith("/reel")
        or path.startswith("/watch")
        or path.startswith("/videos/")
        or "watch" in path
    )


def _looks_like_video_signal_node(node: dict[str, Any]) -> bool:
    if not isinstance(node, dict):
        return False
    lowered = {str(key).lower() for key in node.keys()}
    direct_video_keys = {
        *{value.lower() for value in _VIDEO_KEYS},
        *{value.lower() for value in _FACEBOOK_SIGNAL_VIDEO_KEYS},
        "video",
        "video_id",
        "videoid",
        "video_url",
        "video_delivery_response_fragment",
        "playable_duration_in_ms",
        "video_home_story",
        "short_form_video_context",
    }
    if lowered & direct_video_keys:
        return True
    if {"message", "owner"} <= lowered or {"message", "actor"} <= lowered:
        return True
    if {"caption", "owner"} <= lowered or {"caption", "actor"} <= lowered:
        return True
    if {"story", "attachments"} <= lowered or {"creation_story", "attachments"} <= lowered:
        return True
    if "media" in lowered and (lowered & (_FACEBOOK_SIGNAL_TEXT_KEYS | _FACEBOOK_SIGNAL_IMAGE_KEYS | _FACEBOOK_SIGNAL_AUTHOR_KEYS)):
        return True
    for key, value in node.items():
        lower = str(key).lower()
        if lower in _FACEBOOK_SIGNAL_VIDEO_KEYS:
            return True
        if isinstance(value, str):
            value_lower = value.lower()
            if _looks_like_video_asset(value_lower):
                return True
            if "/reel/" in value_lower or "/watch/" in value_lower or "watch?v=" in value_lower:
                return True
        elif isinstance(value, dict):
            if lower in {"media", "owner", "actor", "story", "attachments", "creation_story"}:
                nested_keys = {str(nested_key).lower() for nested_key in value.keys()}
                if nested_keys & (
                    _FACEBOOK_SIGNAL_TEXT_KEYS
                    | _FACEBOOK_SIGNAL_IMAGE_KEYS
                    | _FACEBOOK_SIGNAL_VIDEO_KEYS
                    | _FACEBOOK_SIGNAL_AUTHOR_KEYS
                ):
                    return True
    return False


def _candidate_urls_from_payload(payload: Any, *, base_url: str) -> Iterable[CandidateLink]:
    for node in _iter_nodes(payload, skip_dict=_skip_payload_node):
        if isinstance(node, dict):
            context = _extract_context_text(node)
            for key, value in node.items():
                if str(key).lower() in _URL_KEYS and isinstance(value, str):
                    for candidate in _candidate_urls_from_text(
                        value,
                        base_url=base_url,
                        source=f"payload_url:{key}",
                    ):
                        yield _with_context(candidate, context)
            story_id = _first_numeric(node, _STORY_KEYS)
            owner_id = _first_numeric(node, _OWNER_KEYS)
            if story_id and owner_id:
                yield CandidateLink(
                    url=_build_story_url(base_url, story_id, owner_id),
                    source="payload_story_ids",
                    confidence=0.82,
                    context=context,
                )
            video_id = _first_numeric(node, _VIDEO_KEYS)
            if video_id:
                yield CandidateLink(
                    url=_build_watch_url(base_url, video_id),
                    source="payload_video_id",
                    confidence=0.65,
                    context=context,
                )
        elif isinstance(node, str):
            decoded = _decode_blob(node)
            context = _clean_context_text(decoded)
            nested = _parse_nested_json_string(decoded)
            if nested is not None:
                yield from _candidate_urls_from_payload(nested, base_url=base_url)
            for candidate in _candidate_urls_from_text(decoded, base_url=base_url, source="payload_text"):
                yield _with_context(candidate, context)
            yield from _reconstruct_story_links_from_text(
                decoded,
                base_url=base_url,
                source="payload_story_text",
                default_context=context,
            )


def _candidate_urls_from_text(text: str, *, base_url: str, source: str) -> Iterable[CandidateLink]:
    if not text:
        return
    for pattern in (
        _ABSOLUTE_FACEBOOK_URL_RE,
        _ABSOLUTE_FB_WATCH_URL_RE,
        _RELATIVE_PUBLICATION_URL_RE,
    ):
        for match in pattern.finditer(text):
            url = _finalize_candidate_url(match.group(0), base_url=base_url)
            if not url:
                continue
            snippet = text[max(0, match.start() - 80): match.end() + 120]
            cleaned_snippet = re.sub(r"<[^>]+>", " ", snippet)
            context = ""
            if cleaned_snippet == snippet:
                context = _clean_context_text(cleaned_snippet)
            yield CandidateLink(
                url=url,
                source=source,
                confidence=0.9,
                context=context,
            )


def _reconstruct_story_links_from_text(
    text: str,
    *,
    base_url: str,
    source: str,
    window_radius: int = 900,
    default_context: str = "",
) -> Iterable[CandidateLink]:
    if not text:
        return
    owner_matches = [(match.start(), match.group(1)) for match in _OWNER_ID_RE.finditer(text)]
    if not owner_matches:
        return
    emitted: set[str] = set()
    for story_match in _STORY_ID_RE.finditer(text):
        story_id = story_match.group(1)
        position = story_match.start()
        owner_id = _nearest_owner_id(owner_matches, position, window_radius=window_radius)
        if not owner_id:
            continue
        url = _build_story_url(base_url, story_id, owner_id)
        if url in emitted:
            continue
        emitted.add(url)
        snippet = text[max(0, position - 220): position + 220]
        context = _clean_context_text(snippet) or default_context
        yield CandidateLink(url=url, source=source, confidence=0.7, context=context)


def _nearest_owner_id(
    owner_matches: list[tuple[int, str]],
    story_position: int,
    *,
    window_radius: int,
) -> str | None:
    best_distance: int | None = None
    best_owner: str | None = None
    for owner_position, owner_id in owner_matches:
        distance = abs(owner_position - story_position)
        if distance > window_radius:
            continue
        if best_distance is None or distance < best_distance:
            best_distance = distance
            best_owner = owner_id
    return best_owner


def _finalize_candidate_url(candidate: str, *, base_url: str) -> str | None:
    value = _decode_blob(candidate.strip()).strip("\"'<>),.; ")
    if not value:
        return None
    if _looks_like_template_candidate(value):
        return None
    if value.startswith(("http://", "https://")):
        return value
    if not value.startswith("/"):
        value = f"/{value}"
    absolute = urljoin(base_url, value)
    return None if _looks_like_template_candidate(absolute) else absolute


def _looks_like_template_candidate(value: str) -> bool:
    if not value:
        return False
    decoded = _decode_blob(str(value)).strip().lower()
    if not decoded:
        return False
    return _FACEBOOK_TEMPLATE_URL_RE.search(decoded) is not None


def _build_story_url(base_url: str, story_id: str, owner_id: str) -> str:
    parsed = urlparse(base_url)
    scheme = parsed.scheme or "https"
    host = parsed.netloc.lower() or "www.facebook.com"
    if not host.endswith("facebook.com"):
        host = "www.facebook.com"
    query = urlencode((("story_fbid", story_id), ("id", owner_id)))
    return f"{scheme}://{host}/profile.php?{query}"


def _build_watch_url(base_url: str, video_id: str) -> str:
    parsed = urlparse(base_url)
    scheme = parsed.scheme or "https"
    host = parsed.netloc.lower() or "www.facebook.com"
    if host not in ("facebook.com", "www.facebook.com", "m.facebook.com", "mbasic.facebook.com"):
        host = "www.facebook.com"
    query = urlencode((("v", video_id),))
    return f"{scheme}://{host}/watch/?{query}"


def _first_numeric(node: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    wanted = {key.lower() for key in keys}
    for key, value in node.items():
        if str(key).lower() not in wanted:
            continue
        if value:
            output = _coerce_numeric(value)
            if output:
                return output
    return None


def _coerce_numeric(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        digits = value.strip()
        return digits if digits.isdigit() else None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, list):
        for item in value:
            output = _coerce_numeric(item)
            if output:
                return output
    return None


def _parse_nested_json_string(value: str) -> Any | None:
    if not value:
        return None
    stripped = value.strip()
    if len(stripped) < 2 or len(stripped) > 200000:
        return None
    if stripped[0] not in "[{":
        return None
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        return None


def _decode_blob(text: str) -> str:
    if not text:
        return ""
    value = html_unescape(text)
    value = _UNICODE_ESCAPE_RE.sub(lambda match: chr(int(match.group(1), 16)), value)
    return value.replace("\\/", "/")


def _with_context(candidate: CandidateLink, context: str) -> CandidateLink:
    if not context or candidate.context:
        return candidate
    return CandidateLink(
        url=candidate.url,
        source=candidate.source,
        confidence=candidate.confidence,
        context=context,
    )


def _extract_context_text(node: dict[str, Any]) -> str:
    values: list[str] = []
    wanted = {
        "accessibility_caption",
        "text",
        "message",
        "message_preferred_body",
        "title",
        "headline",
        "description",
        "caption",
        "summary",
        "subtitle",
        "translation",
        "translated_text",
        "body",
        "name",
    }
    for child in _iter_nodes(node, max_nodes=80, max_depth=4):
        if not isinstance(child, dict):
            continue
        for key, value in child.items():
            if str(key).lower() not in wanted:
                continue
            text_value = _coerce_context_value(value)
            if text_value:
                values.append(text_value)
    return _clean_context_text(" | ".join(values[:6]))


def _coerce_context_value(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        text_value = value.get("text")
        if isinstance(text_value, str):
            return text_value
    return ""


def _clean_context_text(text: str, limit: int = 320) -> str:
    if not text:
        return ""
    cleaned = _decode_blob(text)
    cleaned = re.sub(r"https?://\S+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" |")
    if _FACEBOOK_PAYLOAD_NOISE_RE.search(cleaned):
        return ""
    if len(cleaned) > limit:
        cleaned = cleaned[:limit].rsplit(" ", 1)[0].strip()
    return cleaned


def _skip_payload_node(node: dict[str, Any]) -> bool:
    if not isinstance(node, dict):
        return False
    lowered = {str(key).lower() for key in node.keys()}
    if "bootstrap_keywords" in lowered or "item_logging_info" in lowered or "item_logging_id" in lowered:
        return True
    if "keyword_text" in lowered and ("item_logging_info" in lowered or "item_logging_id" in lowered):
        return True
    if "notif_id" in lowered or "notif_t" in lowered:
        return True
    if "notifications" in lowered or "viewer_notifications" in lowered:
        return True
    if "direct_nav_result" in lowered or "shortcut" in lowered:
        return True
    entity_type = str(node.get("entity_type") or "").strip().lower()
    node_type = str(node.get("type") or "").strip().lower()
    if entity_type in {"shortcut", "navigation"} or node_type in {"shortcut", "notification"}:
        return True
    link_url = str(node.get("link_url") or node.get("url") or "").strip().lower()
    if _FACEBOOK_SEARCH_UI_RE.search(link_url):
        return True
    return False


def _coerce_signal_texts(value: Any) -> list[str]:
    output: list[str] = []
    if isinstance(value, str):
        output.append(value)
    elif isinstance(value, dict):
        for key in ("text", "message", "name", "title", "caption", "description", "subtitle"):
            nested = value.get(key)
            if isinstance(nested, str):
                output.append(nested)
    elif isinstance(value, list):
        for item in value[:6]:
            output.extend(_coerce_signal_texts(item))
    return output


def _coerce_signal_urls(value: Any) -> list[str]:
    output: list[str] = []
    if isinstance(value, str):
        candidate = _finalize_candidate_url(value, base_url="https://www.facebook.com/")
        if candidate:
            output.append(candidate)
    elif isinstance(value, dict):
        for key in ("url", "uri", "src", "playable_url", "playable_url_quality_hd", "browser_native_hd_url", "browser_native_sd_url"):
            nested = value.get(key)
            if isinstance(nested, str):
                candidate = _finalize_candidate_url(nested, base_url="https://www.facebook.com/")
                if candidate:
                    output.append(candidate)
    elif isinstance(value, list):
        for item in value[:8]:
            output.extend(_coerce_signal_urls(item))
    return output


def _clean_payload_signal_text(text: str, limit: int = 320, *, allow_short: bool = False) -> str:
    if not text:
        return ""
    cleaned = _decode_blob(text)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = re.sub(r"https?://\S+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" |")
    if not cleaned:
        return ""
    if _FACEBOOK_PAYLOAD_NOISE_RE.search(cleaned):
        return ""
    if _FACEBOOK_SEARCH_UI_RE.search(cleaned):
        return ""
    letters = len(re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ]", cleaned))
    if letters < 4:
        return ""
    tokens = re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]{3,}", cleaned)
    if not allow_short and len(tokens) < 2 and len(cleaned) < 18:
        return ""
    if len(cleaned) > limit:
        cleaned = cleaned[:limit].rsplit(" ", 1)[0].strip()
    return cleaned


def _looks_like_video_asset(url: str) -> bool:
    lower = str(url or "").lower()
    return any(token in lower for token in ("mime_type=video", ".mp4", ".webm", "fbcdn.net/v/", "/video.", "playable_url"))


def _iter_nodes(
    data: Any,
    max_nodes: int = 7000,
    max_depth: int = 8,
    *,
    skip_dict=None,
) -> Iterable[Any]:
    stack = [(data, 0)]
    seen = 0
    while stack and seen < max_nodes:
        node, depth = stack.pop()
        seen += 1
        yield node
        if depth >= max_depth:
            continue
        if isinstance(node, dict):
            if skip_dict is not None:
                try:
                    if skip_dict(node):
                        continue
                except Exception:
                    pass
            for value in node.values():
                stack.append((value, depth + 1))
        elif isinstance(node, list):
            for value in node:
                stack.append((value, depth + 1))
