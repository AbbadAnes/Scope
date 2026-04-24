from __future__ import annotations

from worker import _prepare_bootstrap_urls_source


def test_prepare_bootstrap_urls_source_uses_seed_urls_without_fallback() -> None:
    items = _prepare_bootstrap_urls_source([], ["https://x.com/explore"])

    assert items == []


def test_prepare_bootstrap_urls_source_falls_back_only_when_seed_urls_is_none() -> None:
    items = _prepare_bootstrap_urls_source(None, ["https://x.com/explore"])

    assert items == [{"url": "https://x.com/explore"}]
