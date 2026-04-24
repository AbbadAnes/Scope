from __future__ import annotations

from platforms.instagram import build


def test_instagram_normalize_link_strips_publication_query_params() -> None:
    handler = build()

    assert handler.normalize_link("https://www.instagram.com/p/ABC123/?hl=fr&img_index=2") == (
        "https://www.instagram.com/p/ABC123/"
    )
    assert handler.normalize_link("https://www.instagram.com/reel/XYZ789?hl=es-la") == (
        "https://www.instagram.com/reel/XYZ789"
    )
    assert handler.normalize_link("https://www.instagram.com/tv/QWE456/?utm_source=ig_web_copy_link") == (
        "https://www.instagram.com/tv/QWE456/"
    )


def test_instagram_normalize_link_preserves_non_publication_query_params() -> None:
    handler = build()

    assert handler.normalize_link("https://www.instagram.com/explore/tags/mrbeastgiveaway/?hl=fr") == (
        "https://www.instagram.com/explore/tags/mrbeastgiveaway/?hl=fr"
    )
