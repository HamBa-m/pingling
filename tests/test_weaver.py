"""Unit tests for deterministic Diglot-Weave injection and B1->B2 Cyrillic ramp."""
from __future__ import annotations

import random

from pingling.weaver import (
    cyrillic_probability_for_level,
    extract_english_aliases,
    weave_russian_tokens,
)


def test_extract_english_aliases() -> None:
    assert extract_english_aliases("Hi / Hey (informal)") == ["hi", "hey"]
    assert extract_english_aliases("Please / You're welcome") == ["please", "you're welcome"]
    assert extract_english_aliases("My name is...") == ["my name is"]


def test_cyrillic_ramp_a_levels_zero_and_b_linear() -> None:
    assert cyrillic_probability_for_level("A0", 1, 30, 120) == 0.0
    assert cyrillic_probability_for_level("A1", 10, 30, 120) == 0.0
    assert cyrillic_probability_for_level("A2", 29, 30, 120) == 0.0
    assert cyrillic_probability_for_level("B1", 30, 30, 120) == 0.10
    assert cyrillic_probability_for_level("B2", 120, 30, 120) == 1.00
    mid = cyrillic_probability_for_level("B1", 75, 30, 120)
    assert 0.50 < mid < 0.60


def test_weave_tokens_translit_and_cyrillic() -> None:
    items = [
        {"item_id": "i1", "target_script": "Кофе", "translit": "Kofe", "english": "Coffee"},
        {"item_id": "i2", "target_script": "Завтра", "translit": "Zavtra", "english": "Tomorrow"},
    ]
    tokens, ids = weave_russian_tokens(
        "Want coffee tomorrow morning?",
        items,
        cyrillic_prob=0.0,
        rng=random.Random(1),
    )
    assert ids == ["i1", "i2"]
    ru_toks = [t for t in tokens if t["type"] == "ru"]
    assert [t["display"] for t in ru_toks] == ["kofe", "zavtra"]
    assert all(t["render_script"] == "translit" for t in ru_toks)

    tokens_b2, _ = weave_russian_tokens(
        "Want Coffee tomorrow?",
        items,
        cyrillic_prob=1.0,
        rng=random.Random(1),
    )
    ru_b2 = [t for t in tokens_b2 if t["type"] == "ru"]
    assert [t["display"] for t in ru_b2] == ["Кофе", "завтра"]
    assert all(t["render_script"] == "cyrillic" for t in ru_b2)
