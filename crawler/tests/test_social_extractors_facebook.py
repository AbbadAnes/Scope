from __future__ import annotations

from platforms.facebook_payloads import extract_facebook_payload_signals
from social_extractors import extract_platform_entities


def test_extract_facebook_payload_signals_collects_text_and_media() -> None:
    signals = extract_facebook_payload_signals(
        "",
        embedded_json={
            "story": {
                "message": {"text": "MrBeast giveaway official announcement"},
                "title": {"text": "Watch now"},
                "owner": {"name": "MrBeast"},
                "playable_url": "https://video.xx.fbcdn.net/example.mp4",
                "image": {"uri": "https://scontent.xx.fbcdn.net/example.jpg"},
            }
        },
        page_hints={
            "media_video_objects": [
                {"url": "https://video.xx.fbcdn.net/example.mp4", "context": "MrBeast giveaway teaser"}
            ]
        },
    )

    assert "MrBeast giveaway official announcement" in signals["texts"]
    assert "MrBeast" in signals["authors"]
    assert "https://scontent.xx.fbcdn.net/example.jpg" in signals["images"]
    assert "https://video.xx.fbcdn.net/example.mp4" in signals["videos"]
    assert "MrBeast giveaway teaser" in signals["video_contexts"]


def test_extract_facebook_payload_signals_ignores_bootstrap_keyword_noise() -> None:
    signals = extract_facebook_payload_signals(
        "",
        network_json=[
            {
                "viewer": {
                    "bootstrap_keywords": {
                        "edges": [
                            {
                                "node": {
                                    "keyword_text": "mrbeast giveaway",
                                    "item_logging_info": "bootstrap noise",
                                }
                            }
                        ]
                    }
                }
            }
        ],
    )

    assert signals == {}


def test_extract_facebook_payload_signals_skips_bootstrap_descendants() -> None:
    signals = extract_facebook_payload_signals(
        "",
        network_json=[
            {
                "viewer": {
                    "bootstrap_keywords": {
                        "edges": [
                            {
                                "node": {
                                    "sts_info": {
                                        "direct_nav_result": {
                                            "entity_type": "shortcut",
                                            "title": "Paramètres de confidentialité",
                                            "snippet": "Gérer vos paramètres",
                                            "link_url": "https://www.facebook.com/settings?tab=privacy",
                                        }
                                    }
                                }
                            }
                        ]
                    }
                }
            }
        ],
    )

    assert signals == {}


def test_extract_platform_entities_uses_facebook_payload_signals() -> None:
    entities = extract_platform_entities(
        {
            "page_hints": {
                "media_image_objects": [
                    {
                        "url": "https://scontent.xx.fbcdn.net/example.jpg",
                        "context": "MrBeast giveaway image caption",
                    }
                ]
            },
            "embedded_json": {
                "story": {
                    "message": {"text": "MrBeast giveaway official announcement"},
                    "owner": {"name": "MrBeast"},
                }
            },
            "meta": {"og": {"og:title": "Fallback title"}},
        },
        "facebook",
        source_url="https://www.facebook.com/reel/123",
        raw_html="<html></html>",
        network_json=[],
    )

    post = entities["post"]
    assert post["text"] == "MrBeast giveaway official announcement"
    assert post["author"] == "MrBeast"
    assert post["image"] == "https://scontent.xx.fbcdn.net/example.jpg"
    assert "signals" in entities
