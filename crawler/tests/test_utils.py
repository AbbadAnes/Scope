from __future__ import annotations

from utils import canonicalize_url


def test_canonicalize_url_strips_trailing_slash_for_non_root_paths() -> None:
    assert canonicalize_url("https://www.instagram.com/p/ABC123/") == "https://www.instagram.com/p/ABC123"
    assert canonicalize_url("https://www.facebook.com/reel/1234567890/") == (
        "https://www.facebook.com/reel/1234567890"
    )


def test_canonicalize_url_preserves_root_path() -> None:
    assert canonicalize_url("https://www.instagram.com/") == "https://www.instagram.com/"


def test_canonicalize_url_preserves_facebook_search_trailing_slash() -> None:
    assert canonicalize_url("https://www.facebook.com/search/top/?q=MrBeast") == (
        "https://www.facebook.com/search/top/?q=MrBeast"
    )
