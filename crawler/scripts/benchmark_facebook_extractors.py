from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import CrawlerConfig
from fetcher import BrowserFetcher, ThreadLocalBrowser
from parser import build_html_soup, extract_platform_links, extract_social_entities
from social_extractors import extract_platform_entities


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("urls", nargs="*", help="Facebook URLs to benchmark")
    parser.add_argument("--corpus", help="JSON file with [{url, label?, surface?, expect_terms?}]")
    parser.add_argument("--state-path", default="facebook_state.json")
    parser.add_argument("--headful", action="store_true")
    parser.add_argument("--summary-only", action="store_true")
    args = parser.parse_args()

    corpus_items: list[dict] = []
    if args.corpus:
        payload = json.loads(Path(args.corpus).read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            raise SystemExit("--corpus must contain a JSON list")
        for item in payload:
            if not isinstance(item, dict) or not str(item.get("url") or "").strip():
                continue
            corpus_items.append(item)
    for url in args.urls:
        corpus_items.append({"url": url})
    if not corpus_items:
        raise SystemExit("Provide at least one URL or --corpus")

    state_path = str(Path(args.state_path).expanduser().resolve())
    config = CrawlerConfig()
    config.browser_headless = not args.headful
    config.facebook_storage_state_path = state_path

    browser_pool = ThreadLocalBrowser(config)
    fetcher = BrowserFetcher(config, browser_pool)
    summary = {
        "total": 0,
        "with_platform_data": 0,
        "with_publications": 0,
        "with_useful_text": 0,
        "with_expect_match": 0,
        "by_surface": {},
    }
    try:
        for item in corpus_items:
            url = str(item.get("url") or "").strip()
            result = fetcher.fetch(url)
            html = result.raw_html or ""
            soup = build_html_soup(html) if html else None
            entities = extract_social_entities(
                html,
                result.final_url,
                max_script_chars=config.max_embedded_json_chars,
                include_embedded_json=config.extract_embedded_json,
                soup=soup,
            )
            entities["page_hints"] = dict(result.page_hints or {})
            platform_data = extract_platform_entities(
                entities,
                "facebook",
                source_url=result.final_url,
                raw_html=html,
                network_json=result.network_json,
            )
            platform_links = extract_platform_links(
                html,
                result.final_url,
                platform="facebook",
                limit=50,
                soup=soup,
                network_json=result.network_json,
            )
            output = {
                "url": url,
                "label": item.get("label"),
                "surface": item.get("surface") or _infer_surface(result.final_url or url),
                "final_url": result.final_url,
                "status_code": result.status_code,
                "dom_links": len(result.dom_links),
                "network_json": len(result.network_json),
                "search_cards": len(result.page_hints.get("search_cards") or []),
                "matched_card_links": len(result.page_hints.get("matched_card_links") or []),
                "clickthrough_links": len(result.page_hints.get("clickthrough_links") or []),
                "text_blocks": len(result.page_hints.get("text_blocks") or []),
                "media_text_blocks": len(result.page_hints.get("media_text_blocks") or []),
                "media_images": len(result.page_hints.get("media_images") or []),
                "media_videos": len(result.page_hints.get("media_videos") or []),
                "platform_links": len(platform_links),
                "platform_publications": sum(
                    1
                    for value in platform_links
                    if "/reel/" in value or "/posts/" in value or "watch?v=" in value or "story_fbid=" in value
                ),
                "platform_data": platform_data,
            }
            text_blob = _collapse_text_blob(platform_data)
            expect_terms = [
                str(value).strip().lower()
                for value in (item.get("expect_terms") or [])
                if str(value or "").strip()
            ]
            output["useful_text"] = bool(text_blob)
            output["expect_match"] = bool(expect_terms) and all(term in text_blob for term in expect_terms)
            summary["total"] += 1
            if platform_data:
                summary["with_platform_data"] += 1
            if output["platform_publications"] > 0:
                summary["with_publications"] += 1
            if output["useful_text"]:
                summary["with_useful_text"] += 1
            if output["expect_match"]:
                summary["with_expect_match"] += 1
            surface = str(output["surface"] or "unknown")
            stats = summary["by_surface"].setdefault(surface, {"total": 0, "useful_text": 0, "expect_match": 0})
            stats["total"] += 1
            stats["useful_text"] += int(output["useful_text"])
            stats["expect_match"] += int(output["expect_match"])
            if not args.summary_only:
                print(json.dumps(output, ensure_ascii=False))
        print(json.dumps({"summary": summary}, ensure_ascii=False))
    finally:
        browser_pool.close_all()
    return 0


def _infer_surface(url: str) -> str:
    path = (urlparse(url).path or "").lower()
    if path.startswith("/search/"):
        return "search"
    if path.startswith("/reel"):
        return "reel"
    if path.startswith("/watch"):
        return "watch"
    if path.startswith("/videos/"):
        return "video"
    if "/posts/" in path or path in {"/story.php", "/permalink.php", "/profile.php", "/photo.php"}:
        return "post"
    return "unknown"


def _collapse_text_blob(platform_data: dict) -> str:
    if not isinstance(platform_data, dict):
        return ""
    post = platform_data.get("post") if isinstance(platform_data.get("post"), dict) else {}
    parts = []
    for key in (
        "title",
        "text",
        "caption",
        "description",
        "author",
    ):
        value = post.get(key)
        if value:
            parts.append(str(value))
    for key in ("signal_texts", "signal_titles", "signal_descriptions", "image_contexts", "video_contexts"):
        values = post.get(key)
        if isinstance(values, list):
            parts.extend(str(value) for value in values if str(value or "").strip())
    return " ".join(parts).strip().lower()


if __name__ == "__main__":
    raise SystemExit(main())
