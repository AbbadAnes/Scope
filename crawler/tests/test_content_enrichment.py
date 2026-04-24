from __future__ import annotations

from content_enrichment import build_page_enrichment, filter_ocr_text


def test_build_page_enrichment_merges_platform_text_and_ocr() -> None:
    entities = {
        "platform_data": {
            "post": {
                "title": "Alerte phishing bancaire",
                "text": "Message frauduleux detecte.",
                "description": "Veuillez verifier ce compte suspect.",
            }
        },
        "meta": {
            "og": {"og:title": "Alerte phishing bancaire"},
            "twitter": {"twitter:description": "Veuillez verifier ce compte suspect."},
        },
    }

    result = build_page_enrichment(
        entities=entities,
        ocr_text="Capture ecran: votre compte est bloque.",
        max_text_chars=5000,
        snippet_len=280,
    )

    assert result["title"] == "Alerte phishing bancaire"
    assert result["text"] is not None
    assert "Message frauduleux detecte." in result["text"]
    assert "Capture ecran: votre compte est bloque." in result["text"]
    assert result["snippet"] is not None


def test_build_page_enrichment_uses_ocr_only_when_no_entities() -> None:
    result = build_page_enrichment(
        entities={},
        ocr_text="Texte OCR only\nLigne 2",
        max_text_chars=5000,
        snippet_len=20,
    )

    assert result["title"] == "Texte OCR only"
    assert result["text"] == "Texte OCR only\nLigne 2"
    assert result["snippet"] == "Texte OCR only\nLigne..."


def test_build_page_enrichment_ignores_generic_instagram_page_title() -> None:
    entities = {
        "platform": "instagram",
        "page_title": "(6) Instagram",
        "platform_data": {
            "post": {
                "title": 'Account on Instagram: "MrBeast giveaway update"',
                "text": "MrBeast giveaway update",
            }
        },
        "meta": {
            "og": {"og:title": 'Account on Instagram: "MrBeast giveaway update"'},
        },
    }

    result = build_page_enrichment(
        entities=entities,
        ocr_text=None,
        max_text_chars=5000,
        snippet_len=120,
    )

    assert result["title"] == 'Account on Instagram: "MrBeast giveaway update"'
    assert result["text"] is not None
    assert not result["text"].startswith("(6) Instagram")


def test_build_page_enrichment_filters_facebook_ui_noise_and_uses_visible_text() -> None:
    entities = {
        "platform": "facebook",
        "page_title": "Trouver vos ... | Facebook",
        "visible_text": "Mr Beast giveaway livestream this weekend",
        "platform_data": {
            "post": {
                "title": "2,9 K vues | Mr Beast giveaway livestream | Example Creator",
                "description": "Trouver vos ...",
            }
        },
        "meta": {
            "og": {
                "og:title": "2,9 K vues | Mr Beast giveaway livestream | Example Creator",
                "og:description": "Trouver vos ...",
            }
        },
    }

    result = build_page_enrichment(
        entities=entities,
        ocr_text="Trouver vos ...",
        max_text_chars=5000,
        snippet_len=120,
    )

    assert result["title"] == "Mr Beast giveaway livestream"
    assert result["text"] is not None
    assert "Mr Beast giveaway livestream this weekend" in result["text"]
    assert "Trouver vos ..." not in result["text"]


def test_filter_ocr_text_drops_facebook_ui_noise() -> None:
    filtered = filter_ocr_text(
        entities={
            "platform": "facebook",
            "visible_text": "Mr Beast giveaway official announcement",
            "platform_data": {
                "post": {
                    "title": "Mr Beast giveaway official announcement",
                }
            },
        },
        ocr_text="Trouver vos ...\nAccéder au Fil\nMr Beast giveaway official announcement",
    )

    assert filtered == "Mr Beast giveaway official announcement"


def test_build_page_enrichment_uses_fetcher_text_blocks_for_facebook() -> None:
    result = build_page_enrichment(
        entities={
            "platform": "facebook",
            "page_hints": {
                "text_blocks": [
                    "Mr Beast giveaway drops tonight",
                    "Participate before midnight",
                ]
            },
        },
        ocr_text=None,
        max_text_chars=5000,
        snippet_len=120,
    )

    assert result["title"] == "Mr Beast giveaway drops tonight"
    assert result["text"] == "Mr Beast giveaway drops tonight\nParticipate before midnight"


def test_build_page_enrichment_filters_facebook_interaction_noise_and_see_more() -> None:
    result = build_page_enrichment(
        entities={
            "platform": "facebook",
            "visible_text_blocks": [
                "Imaginez : MrBeast vous met au défi de gagner ça. … En voir plus",
                "213 commentaires",
                "53 partages",
                "Commenter",
                "Partager",
            ],
        },
        ocr_text=None,
        max_text_chars=5000,
        snippet_len=120,
    )

    assert result["title"] == "Imaginez : MrBeast vous met au défi de gagner ça."
    assert result["text"] == "Imaginez : MrBeast vous met au défi de gagner ça."


def test_build_page_enrichment_uses_facebook_media_text_blocks() -> None:
    result = build_page_enrichment(
        entities={
            "platform": "facebook",
            "page_hints": {
                "media_text_blocks": [
                    "MrBeast giveaway on-screen caption",
                    "Rechercher sur Facebook",
                ]
            },
        },
        ocr_text=None,
        max_text_chars=5000,
        snippet_len=120,
    )

    assert result["title"] == "MrBeast giveaway on-screen caption"
    assert result["text"] == "MrBeast giveaway on-screen caption"


def test_filter_ocr_text_drops_facebook_search_ui_noise() -> None:
    filtered = filter_ocr_text(
        entities={
            "platform": "facebook",
            "page_hints": {
                "media_text_blocks": ["MrBeast giveaway hidden caption"],
            },
        },
        ocr_text="Rechercher sur Facebook\nMrBeast giveaway hidden caption",
    )

    assert filtered == "MrBeast giveaway hidden caption"


def test_build_page_enrichment_filters_facebook_login_and_profile_noise() -> None:
    result = build_page_enrichment(
        entities={
            "platform": "facebook",
            "visible_text_blocks": [
                "Se souvenir du mot de passe",
                "Plus tard",
                "Photo de profil",
                "Partagez une photo ou un message",
                "MrBeast giveaway official announcement",
            ],
        },
        ocr_text=None,
        max_text_chars=5000,
        snippet_len=120,
    )

    assert result["title"] == "MrBeast giveaway official announcement"
    assert result["text"] == "MrBeast giveaway official announcement"
