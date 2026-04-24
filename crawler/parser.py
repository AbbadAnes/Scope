from __future__ import annotations

import json
import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, FeatureNotFound

from platforms.registry import get_platform_handler
try:  # pragma: no cover - optional speed-up
    import lxml  # noqa: F401

    _HTML_PARSER = "lxml"
except ImportError:  # pragma: no cover - fallback
    _HTML_PARSER = "html.parser"

def build_html_soup(html: str) -> BeautifulSoup:
    try:
        return BeautifulSoup(html, _HTML_PARSER)
    except FeatureNotFound:
        return BeautifulSoup(html, "html.parser")


def extract_links(
    html: str,
    base_url: str,
    limit: int = 50,
    soup: BeautifulSoup | None = None,
) -> list[str]:
    if soup is None:
        soup = build_html_soup(html)
    links: list[str] = []
    for tag in soup.find_all("a", href=True):
        href = tag.get("href")
        if not href:
            continue
        href = href.strip()
        if not href or href.startswith("#"):
            continue
        if href.startswith(("mailto:", "javascript:", "tel:")):
            continue
        absolute = urljoin(base_url, href)
        parsed = urlparse(absolute)
        if parsed.scheme not in ("http", "https"):
            continue
        links.append(absolute)
        if len(links) >= limit:
            break
    return links


def extract_platform_links(
    html: str,
    base_url: str,
    platform: str | None,
    limit: int = 50,
    soup: BeautifulSoup | None = None,
    network_json: list | None = None,
) -> list[str]:
    if not html or not platform or limit <= 0:
        return []
    handler = get_platform_handler(platform)
    if not handler:
        return []
    return handler.extract_links(
        html,
        base_url,
        limit=limit,
        soup=soup,
        network_json=network_json,
    )


def extract_platform_link_records(
    html: str,
    base_url: str,
    platform: str | None,
    limit: int = 50,
    soup: BeautifulSoup | None = None,
    network_json: list | None = None,
) -> list[dict]:
    if not html or not platform or limit <= 0:
        return []
    handler = get_platform_handler(platform)
    if not handler:
        return []
    return handler.extract_link_records(
        html,
        base_url,
        limit=limit,
        soup=soup,
        network_json=network_json,
    )


def extract_sitemap_links(xml: str, limit: int = 1000) -> list[str]:
    if not xml or limit <= 0:
        return []
    try:
        soup = BeautifulSoup(xml, "xml")
    except FeatureNotFound:
        soup = BeautifulSoup(xml, "html.parser")
    links: list[str] = []
    for tag in soup.find_all("loc"):
        url = tag.get_text(strip=True)
        if not url:
            continue
        links.append(url)
        if len(links) >= limit:
            break
    return links


def extract_social_entities(
    html: str,
    base_url: str,
    max_script_chars: int = 200000,
    include_embedded_json: bool = True,
    soup: BeautifulSoup | None = None,
) -> dict:
    if not html:
        return {}
    if soup is None:
        soup = build_html_soup(html)
    entities: dict = {}

    title_tag = soup.find("title")
    if title_tag:
        title_text = title_tag.get_text(" ", strip=True)
        if title_text:
            entities["page_title"] = title_text

    meta = _extract_meta(soup)
    if meta:
        entities["meta"] = meta

    canonical = soup.find("link", rel="canonical")
    if canonical and canonical.get("href"):
        entities["canonical_url"] = canonical["href"].strip()

    json_ld = _extract_json_ld(soup, max_script_chars=max_script_chars)
    if json_ld:
        entities["json_ld"] = json_ld

    if include_embedded_json:
        embedded_json = _extract_embedded_json(soup, max_script_chars=max_script_chars)
        if embedded_json:
            entities["embedded_json"] = embedded_json

    entities["source_url"] = base_url
    return entities


def _extract_meta(soup: BeautifulSoup) -> dict:
    og: dict[str, str] = {}
    twitter: dict[str, str] = {}
    for tag in soup.find_all("meta"):
        key = tag.get("property") or tag.get("name")
        content = tag.get("content") or tag.get("value")
        if not key or not content:
            continue
        key = key.strip()
        content = content.strip()
        if not key or not content:
            continue
        key_lower = key.lower()
        if key_lower.startswith("og:"):
            og[key_lower] = content
        elif key_lower.startswith("twitter:"):
            twitter[key_lower] = content
    meta: dict[str, dict] = {}
    if og:
        meta["og"] = og
    if twitter:
        meta["twitter"] = twitter
    return meta


def _extract_json_ld(soup: BeautifulSoup, max_script_chars: int) -> list:
    results: list = []
    for tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
        text = tag.string or tag.get_text()
        if not text:
            continue
        text = text.strip()
        if not text or len(text) > max_script_chars:
            continue
        data = _safe_json_load(text)
        if data is None:
            continue
        if isinstance(data, list):
            results.extend(data)
        else:
            results.append(data)
    return results


def _extract_embedded_json(soup: BeautifulSoup, max_script_chars: int) -> dict:
    markers = {
        "next_data": "__NEXT_DATA__",
        "initial_state": "__INITIAL_STATE__",
        "preloaded_state": "__PRELOADED_STATE__",
        "apollo_state": "__APOLLO_STATE__",
        "yt_initial_data": "ytInitialData",
        "yt_initial_player_response": "ytInitialPlayerResponse",
        "nuxt": "__NUXT__",
        "tiktok_universal": "__UNIVERSAL_DATA_FOR_REHYDRATION__",
        "sigi_state": "SIGI_STATE",
    }
    script_id_markers = {
        "__NEXT_DATA__": "next_data",
        "__NUXT__": "nuxt",
        "__UNIVERSAL_DATA_FOR_REHYDRATION__": "tiktok_universal",
        "SIGI_STATE": "sigi_state",
    }
    results: dict = {}
    for tag in soup.find_all("script"):
        if len(results) == len(markers):
            break
        script_id = tag.get("id")
        if script_id and script_id in script_id_markers:
            target_key = script_id_markers[script_id]
            if target_key not in results:
                text = tag.string or tag.get_text()
                if text:
                    text = text.strip()
                    if text and len(text) <= max_script_chars:
                        data = _safe_json_load(text)
                        if data is not None:
                            results[target_key] = data
        text = tag.string or tag.get_text()
        if not text:
            continue
        text = text.strip()
        if not text or len(text) > max_script_chars:
            continue
        for key, marker in markers.items():
            if key in results:
                continue
            if marker not in text:
                continue
            json_text = _extract_json_after_marker(text, marker)
            if not json_text:
                continue
            data = _safe_json_load(json_text)
            if data is None:
                continue
            results[key] = data
    return results


def _extract_json_after_marker(text: str, marker: str) -> str | None:
    start = text.find(marker)
    while start != -1:
        brace_start = _find_json_start(text, start + len(marker))
        if brace_start is None:
            return None
        json_block = _extract_json_block(text, brace_start)
        if json_block:
            return json_block
        start = text.find(marker, start + len(marker))
    return None


def _find_json_start(text: str, offset: int) -> int | None:
    for idx in range(offset, len(text)):
        if text[idx] in "{[":
            return idx
    return None


def _extract_json_block(text: str, start: int) -> str | None:
    stack: list[str] = []
    in_string = False
    escaped = False
    for idx in range(start, len(text)):
        char = text[idx]
        if in_string:
            if escaped:
                escaped = False
                continue
            if char == "\\":
                escaped = True
                continue
            if char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
            continue
        if char in "{[":
            stack.append(char)
        elif char in "}]":
            if not stack:
                return None
            stack.pop()
            if not stack:
                return text[start : idx + 1]
    return None


def _safe_json_load(text: str):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def extract_urls_from_entities(
    entities: dict,
    limit: int = 100,
    base_url: str | None = None,
) -> list[str]:
    if not entities or limit <= 0:
        return []
    urls: list[str] = []
    seen: set[str] = set()

    def visit(node, depth: int) -> None:
        if len(urls) >= limit or depth > 6:
            return
        if isinstance(node, dict):
            for value in node.values():
                visit(value, depth + 1)
            return
        if isinstance(node, list):
            for value in node:
                visit(value, depth + 1)
            return
        if isinstance(node, str):
            if node.startswith("http://") or node.startswith("https://"):
                if node not in seen:
                    seen.add(node)
                    urls.append(node)
                return
            if base_url and node.startswith(("/", "//")):
                absolute = urljoin(base_url, node)
                if absolute not in seen:
                    seen.add(absolute)
                    urls.append(absolute)
            return

    visit(entities, 0)
    return urls
