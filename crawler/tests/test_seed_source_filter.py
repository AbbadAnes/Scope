from __future__ import annotations

from worker import (
    _allow_empty_publication_storage,
    _auth_status_blocks_seed_url,
    _evaluate_seed_signals,
    _extract_seed_text_candidates,
    _extract_seed_images,
    _extract_seed_videos,
    _infer_seed_match_from_source,
    _looks_like_human_seed_context,
    _seed_source_attach_context,
    _seed_source_context,
    _inherit_seed_source,
    _match_seed_sequence,
    _seed_source_allowed_for_platform,
    _seed_source_requires_key,
)


def test_reddit_seed_sources_require_key() -> None:
    assert _seed_source_allowed_for_platform("reddit", "seed_based:person_orga_key") is True
    assert _seed_source_allowed_for_platform("reddit", "seed_based:person_key") is True
    assert _seed_source_allowed_for_platform("reddit", "seed_based:orga_key") is True
    assert _seed_source_allowed_for_platform("reddit", "seed_based:person") is False
    assert _seed_source_allowed_for_platform("reddit", "seed_based:orga") is False
    assert _seed_source_allowed_for_platform("reddit", "seed_based:person_orga") is False


def test_non_combo_seed_sources_remain_allowed() -> None:
    assert _seed_source_allowed_for_platform("reddit", "seed_based:search") is True
    assert _seed_source_allowed_for_platform("reddit", "seed_follow") is True
    assert _seed_source_allowed_for_platform("x", "seed_based:person") is True


def test_seed_follow_sources_keep_combo_requirements() -> None:
    assert _seed_source_allowed_for_platform("reddit", "seed_follow:person_key") is True
    assert _seed_source_allowed_for_platform("reddit", "seed_follow:person") is False
    assert _seed_source_requires_key("seed_based:person_key") is True
    assert _seed_source_requires_key("seed_follow:person_key") is True
    assert _seed_source_requires_key("seed_follow:person") is False


def test_inherit_seed_source_preserves_combo() -> None:
    assert _inherit_seed_source("seed_based:person_key", allow_search=False) == "seed_follow:person_key"
    assert _inherit_seed_source("seed_follow:person_key", allow_search=True) == "seed_based:person_key"
    assert _inherit_seed_source("seed_based:search", allow_search=False) == "seed_follow"


def test_seed_source_context_roundtrip_is_preserved_across_inheritance() -> None:
    source = _seed_source_attach_context("seed_follow:person_key", "MrBeast giveaway in local search card")

    assert _seed_source_context(source) == "MrBeast giveaway in local search card"
    assert _seed_source_context(_inherit_seed_source(source, allow_search=True)) == "MrBeast giveaway in local search card"


def test_seed_source_context_filters_payload_noise() -> None:
    noisy = 'rod_eligible":true,"attachment":{"mediaset_token":"pcb.140"},"url":"https://www.facebook.com/reel/1"'

    assert _looks_like_human_seed_context(noisy) is False
    assert _seed_source_attach_context("seed_follow:person_key", noisy) == "seed_follow:person_key"
    assert _seed_source_context(f"seed_follow:person_key|ctx={noisy}") == ""


def test_match_seed_sequence_can_require_key() -> None:
    seeds = [
        {"kind": "person", "value": "MrBeast", "norm": "mrbeast", "tokens": ["mrbeast"], "source": "keyword"},
        {"kind": "key", "value": "giveaway", "norm": "giveaway", "tokens": ["giveaway"], "source": "keyword"},
    ]

    assert _match_seed_sequence([("title", "MrBeast only")], seeds, require_key=True)["matched"] is False
    assert _match_seed_sequence([("title", "MrBeast giveaway")], seeds, require_key=True)["matched"] is True


def test_facebook_search_seeds_are_not_blocked_by_search_without_publications() -> None:
    assert (
        _auth_status_blocks_seed_url(
            "facebook",
            "https://www.facebook.com/search/posts/?q=MrBeast+giveaway",
            "invalid",
            "search_without_publications",
        )
        is False
    )


def test_facebook_search_seeds_are_blocked_by_login_redirect() -> None:
    assert (
        _auth_status_blocks_seed_url(
            "facebook",
            "https://www.facebook.com/search/posts/?q=MrBeast+giveaway",
            "invalid",
            "login_redirect",
        )
        is True
    )


def test_facebook_publications_can_infer_seed_match_from_follow_source() -> None:
    inferred = _infer_seed_match_from_source(
        platform="facebook",
        social_kind="publication",
        source="seed_follow:person_key",
        require_key_match=True,
    )

    assert inferred == {
        "matched": False,
        "matched_on": "source_inference",
        "inferred": True,
        "source": "seed_follow:person_key",
        "combo": ["person", "key"],
        "require_key": True,
    }


def test_non_facebook_publications_do_not_infer_seed_match_from_source() -> None:
    assert (
        _infer_seed_match_from_source(
            platform="x",
            social_kind="publication",
            source="seed_follow:person_key",
            require_key_match=True,
        )
        is None
    )


def test_inferred_facebook_publications_can_be_stored_without_text() -> None:
    assert (
        _allow_empty_publication_storage(
            platform="facebook",
            social_kind="publication",
            seed_based_info={"inferred": True},
        )
        is False
    )


def test_non_inferred_publications_still_require_text() -> None:
    assert (
        _allow_empty_publication_storage(
            platform="facebook",
            social_kind="publication",
            seed_based_info={"inferred": False},
        )
        is False
    )


def test_facebook_media_hints_feed_seed_image_and_video_extractors() -> None:
    entities = {
        "page_hints": {
            "media_images": ["https://scontent.cdn.example/foo.jpg"],
            "media_videos": ["https://video.xx.fbcdn.net/bar.mp4"],
        }
    }

    assert _extract_seed_images(entities, platform="facebook") == ["https://scontent.cdn.example/foo.jpg"]
    assert _extract_seed_videos(entities, platform="facebook") == ["https://video.xx.fbcdn.net/bar.mp4"]


def test_facebook_seed_candidates_include_visible_and_media_blocks() -> None:
    candidates = _extract_seed_text_candidates(
        entities={
            "platform": "facebook",
            "visible_text_blocks": ["Mr Beast giveaway livestream this weekend"],
            "page_hints": {
                "text_blocks": ["Participate before midnight"],
                "media_text_blocks": ["MrBeast giveaway on-screen caption"],
            },
        },
        url="https://www.facebook.com/reel/123456789",
        soup=None,
        platform="facebook",
    )

    values = {field: text for field, text in candidates}
    assert "Mr Beast giveaway livestream this weekend" in values["visible_blocks"]
    assert "Participate before midnight" in values["hint_blocks"]
    assert "MrBeast giveaway on-screen caption" in values["media_blocks"]


def test_facebook_seed_candidates_include_discovery_context_from_source() -> None:
    candidates = _extract_seed_text_candidates(
        entities={"platform": "facebook"},
        url="https://www.facebook.com/reel/123456789",
        soup=None,
        platform="facebook",
        source=_seed_source_attach_context("seed_follow:person_key", "MrBeast giveaway from matching search card"),
    )

    values = {field: text for field, text in candidates}
    assert "MrBeast giveaway from matching search card" in values["discovery_context"]


def test_match_seed_sequence_can_match_facebook_visible_block_candidates() -> None:
    seeds = [
        {"kind": "person", "value": "MrBeast", "norm": "mrbeast", "tokens": ["mrbeast"], "source": "keyword"},
        {"kind": "key", "value": "giveaway", "norm": "giveaway", "tokens": ["giveaway"], "source": "keyword"},
    ]

    info = _match_seed_sequence(
        [("visible_blocks", "Mr Beast giveaway livestream this weekend")],
        seeds,
        require_key=True,
    )

    assert info["matched"] is True
    assert info["matched_on"] == "visible_blocks"


def test_evaluate_seed_signals_can_merge_person_and_key_across_signals() -> None:
    seeds = [
        {"kind": "person", "value": "MrBeast", "norm": "mrbeast", "tokens": ["mrbeast"], "source": "keyword"},
        {"kind": "key", "value": "giveaway", "norm": "giveaway", "tokens": ["giveaway"], "source": "keyword"},
    ]

    info = _evaluate_seed_signals(
        [
            ("payload_texts", "MrBeast official announcement"),
            ("video_contexts", "Huge giveaway happening tonight"),
        ],
        seeds,
        require_key=True,
    )

    assert info["matched"] is True
    assert {match["kind"] for match in info["matches"]} == {"person", "key"}
    assert info["matched_on"] in {"payload_texts", "video_contexts"}


def test_evaluate_seed_signals_reports_missing_key() -> None:
    seeds = [
        {"kind": "person", "value": "MrBeast", "norm": "mrbeast", "tokens": ["mrbeast"], "source": "keyword"},
        {"kind": "key", "value": "giveaway", "norm": "giveaway", "tokens": ["giveaway"], "source": "keyword"},
    ]

    info = _evaluate_seed_signals(
        [("payload_texts", "MrBeast official announcement")],
        seeds,
        require_key=True,
    )

    assert info["matched"] is False
    assert info["rejected_reason"] == "missing_key"
