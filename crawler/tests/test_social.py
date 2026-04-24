from __future__ import annotations

from social import guess_platform


def test_guess_platform_known_domains() -> None:
    assert guess_platform("x.com") == "x"
    assert guess_platform("www.tiktok.com") == "tiktok"
    assert guess_platform("old.reddit.com") == "reddit"


def test_guess_platform_unknown_domain() -> None:
    assert guess_platform("example.org") is None
