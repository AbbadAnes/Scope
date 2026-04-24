from __future__ import annotations

from simhash import simhash


def test_simhash_is_deterministic() -> None:
    text = "ScamScope detects suspicious pages"
    assert simhash(text) == simhash(text)


def test_simhash_changes_with_meaningful_text_change() -> None:
    text_a = "bank account verification support"
    text_b = "cat pictures and cooking recipes"
    assert simhash(text_a) != simhash(text_b)


def test_simhash_empty_text() -> None:
    assert simhash("") == "0000000000000000"
