from __future__ import annotations

from fetcher import (
    FacebookSearchTarget,
    _facebook_primary_query_terms,
    _facebook_query_match_count,
    _facebook_query_required_matches,
    _looks_like_facebook_profile_url,
    _facebook_query_score_text,
    _facebook_text_block_is_useful,
    _facebook_query_terms,
    _looks_like_facebook_publication_url,
    _parse_facebook_search_target,
    _should_use_facebook_ui_search,
)


def test_parse_facebook_search_target_posts_surface() -> None:
    assert _parse_facebook_search_target(
        "https://www.facebook.com/search/posts/?q=MrBeast+giveaway"
    ) == FacebookSearchTarget(query="MrBeast giveaway", surface="posts")


def test_parse_facebook_search_target_top_surface_without_trailing_slash() -> None:
    assert _parse_facebook_search_target(
        "https://www.facebook.com/search/top?q=MrBeast+giveaway"
    ) == FacebookSearchTarget(query="MrBeast giveaway", surface="top")


def test_parse_facebook_search_target_rejects_non_www_hosts() -> None:
    assert _parse_facebook_search_target("https://m.facebook.com/search/posts?q=MrBeast+giveaway") is None


def test_should_use_facebook_ui_search_requires_auth() -> None:
    assert (
        _should_use_facebook_ui_search(
            "facebook",
            True,
            "https://www.facebook.com/search/posts?q=MrBeast+giveaway",
        )
        is True
    )
    assert (
        _should_use_facebook_ui_search(
            "facebook",
            False,
            "https://www.facebook.com/search/posts?q=MrBeast+giveaway",
        )
        is False
    )


def test_facebook_query_score_text_rewards_matching_context() -> None:
    terms = _facebook_query_terms("MrBeast giveaway")

    assert _facebook_query_score_text(terms, "Mr Beast giveaway livestream this weekend") > 0
    assert _facebook_query_score_text(terms, "Football highlights only") <= 0


def test_facebook_query_match_count_requires_both_primary_terms_for_multi_term_queries() -> None:
    primary_terms = _facebook_primary_query_terms("MrBeast giveaway")

    assert primary_terms == ["mrbeast", "giveaway"]
    assert _facebook_query_required_matches(primary_terms) == 2
    assert _facebook_query_match_count(primary_terms, "Mr Beast giveaway livestream this weekend") == 2
    assert _facebook_query_match_count(primary_terms, "Mr Beast livestream this weekend") == 1
    assert _facebook_query_match_count(primary_terms, "Football highlights only") == 0


def test_facebook_text_block_useful_filters_ui_noise_and_gibberish() -> None:
    assert _facebook_text_block_is_useful("Mr Beast giveaway livestream this weekend") is True
    assert _facebook_text_block_is_useful("Se souvenir du mot de passe") is False
    assert _facebook_text_block_is_useful("Fg9VcmRQh94tbnNjuZXo8E4fXUduQzZaP8") is False


def test_looks_like_facebook_publication_url_accepts_modern_publication_forms() -> None:
    assert _looks_like_facebook_publication_url("https://www.facebook.com/reel/123456789")
    assert _looks_like_facebook_publication_url(
        "https://www.facebook.com/profile.php?story_fbid=123456789&id=987654321"
    )
    assert not _looks_like_facebook_publication_url("https://www.facebook.com/search/posts?q=MrBeast")


def test_looks_like_facebook_profile_url_rejects_publication_and_search_forms() -> None:
    assert _looks_like_facebook_profile_url("https://www.facebook.com/MrBeast")
    assert not _looks_like_facebook_profile_url("https://www.facebook.com/reel/123456789")
    assert not _looks_like_facebook_profile_url("https://www.facebook.com/search/posts?q=MrBeast")
