"""Tests for transliteration and proactive time/profile scheduler."""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from pingling.proactive import compute_initiation_probability, should_persona_initiate
from pingling.translit import cyrillic_to_phonetic


def test_translit_phonetic() -> None:
    assert cyrillic_to_phonetic("Привет") == "Privet"
    assert cyrillic_to_phonetic("Как дела?") == "Kak dela?"
    assert cyrillic_to_phonetic("Есть") == "Yest'"


def test_proactive_scheduler_windows_cooldown_and_unread() -> None:
    elena = {
        "persona_id": "elena",
        "base_init_prob": 0.5,
        "cooldown_hours": 12.0,
        "max_unread": 1,
        "active_windows": [{"days": [0, 1, 2, 3, 4], "start_hour": 10.0, "end_hour": 17.5, "weight": 1.0}],
    }
    mon_noon = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
    mon_night = datetime(2026, 12, 28, 23, 0, tzinfo=timezone.utc)
    sun_noon = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)

    assert compute_initiation_probability(elena, mon_noon, None, 0) == 0.5
    assert compute_initiation_probability(elena, mon_night, None, 0) == 0.0
    assert compute_initiation_probability(elena, sun_noon, None, 0) == 0.0
    assert compute_initiation_probability(elena, mon_noon, None, 1) == 0.0
    recent = mon_noon - timedelta(hours=3)
    assert compute_initiation_probability(elena, mon_noon, recent, 0) == 0.0
    old = mon_noon - timedelta(hours=13)
    assert compute_initiation_probability(elena, mon_noon, old, 0) == 0.5
    assert isinstance(should_persona_initiate(elena, mon_noon, old, 0, rng=random.Random(1)), bool)
