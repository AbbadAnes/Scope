from __future__ import annotations

from app.feeds.social import SeedTerm, build_seed_based_urls


def test_reddit_seed_urls_require_keyword_combo() -> None:
    urls = build_seed_based_urls(
        platforms=["reddit", "x"],
        persons=[SeedTerm(value="MrBeast", weight=5)],
        orgs=[SeedTerm(value="Whatnot", weight=4)],
        keys=[SeedTerm(value="giveaway", weight=3)],
        max_queries_per_platform=10,
    )

    reddit_sources = {item["source"] for item in urls if item["platform"] == "reddit"}
    x_sources = {item["source"] for item in urls if item["platform"] == "x"}

    assert reddit_sources == {
        "seed_based:person_orga_key",
        "seed_based:person_key",
        "seed_based:orga_key",
    }
    assert "seed_based:person_orga" in x_sources
    assert "seed_based:person" in x_sources


def test_reddit_seed_urls_are_skipped_without_keyword_terms() -> None:
    urls = build_seed_based_urls(
        platforms=["reddit", "x"],
        persons=[SeedTerm(value="MrBeast", weight=5)],
        orgs=[SeedTerm(value="Whatnot", weight=4)],
        keys=[],
        max_queries_per_platform=10,
    )

    reddit_urls = [item for item in urls if item["platform"] == "reddit"]
    x_urls = [item for item in urls if item["platform"] == "x"]

    assert reddit_urls == []
    assert x_urls


def test_instagram_and_facebook_skip_person_only_queries_when_keys_exist() -> None:
    urls = build_seed_based_urls(
        platforms=["instagram", "facebook"],
        persons=[SeedTerm(value="MrBeast", weight=5)],
        orgs=[],
        keys=[SeedTerm(value="giveaway", weight=3)],
        max_queries_per_platform=10,
    )

    sources_by_platform = {
        platform: {item["source"] for item in urls if item["platform"] == platform}
        for platform in ("instagram", "facebook")
    }

    assert sources_by_platform["instagram"] == {"seed_based:person_key"}
    assert sources_by_platform["facebook"] == {"seed_based:person_key"}


def test_facebook_seed_urls_use_www_search_surfaces_only() -> None:
    urls = build_seed_based_urls(
        platforms=["facebook"],
        persons=[SeedTerm(value="MrBeast", weight=5)],
        orgs=[],
        keys=[SeedTerm(value="giveaway", weight=3)],
        max_queries_per_platform=10,
    )

    facebook_urls = [item["url"] for item in urls if item["platform"] == "facebook"]

    assert facebook_urls == [
        "https://www.facebook.com/search/top/?q=MrBeast+giveaway",
        "https://www.facebook.com/search/posts/?q=MrBeast+giveaway",
    ]


def test_instagram_and_facebook_keep_person_only_queries_without_keys() -> None:
    urls = build_seed_based_urls(
        platforms=["instagram", "facebook"],
        persons=[SeedTerm(value="MrBeast", weight=5)],
        orgs=[],
        keys=[],
        max_queries_per_platform=10,
    )

    sources_by_platform = {
        platform: {item["source"] for item in urls if item["platform"] == platform}
        for platform in ("instagram", "facebook")
    }

    assert sources_by_platform["instagram"] == {"seed_based:person"}
    assert sources_by_platform["facebook"] == {"seed_based:person"}
