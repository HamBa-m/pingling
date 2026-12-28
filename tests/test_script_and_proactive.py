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


def test_proactive_48h_silence_checkin() -> None:
    from pingling.engine import _format_silence_note
    from pingling.proactive import is_silence_checkin_due

    artyom = {
        "persona_id": "artyom",
        "base_init_prob": 0.5,
        "cooldown_hours": 4.0,
        "max_unread": 2,
        "active_windows": [{"days": [0, 1, 2, 3, 4, 5, 6], "start_hour": 0.0, "end_hour": 24.0, "weight": 1.0}],
    }
    now = datetime(2026, 12, 28, 14, 0, tzinfo=timezone.utc)
    user_50h_ago = now - timedelta(hours=50)
    last_49h_ago = now - timedelta(hours=49)
    last_10h_ago = now - timedelta(hours=10)
    user_20h_ago = now - timedelta(hours=20)

    # Silent < 48h -> blocked at max_unread
    assert not is_silence_checkin_due(artyom, now, last_49h_ago, user_20h_ago, unread_proactive_count=2)
    assert compute_initiation_probability(artyom, now, last_49h_ago, 2, last_user_message_at=user_20h_ago) == 0.0

    # Silent >= 48h AND last message >= 48h -> 1 extra check-in allowed at max_unread
    assert is_silence_checkin_due(artyom, now, last_49h_ago, user_50h_ago, unread_proactive_count=2)
    assert compute_initiation_probability(artyom, now, last_49h_ago, 2, last_user_message_at=user_50h_ago) == 0.5

    # Anti-spam: last message only 10h ago -> blocked
    assert not is_silence_checkin_due(artyom, now, last_10h_ago, user_50h_ago, unread_proactive_count=2)
    assert compute_initiation_probability(artyom, now, last_10h_ago, 2, last_user_message_at=user_50h_ago) == 0.0

    # Hard cap: already sent the 1 extra check-in (unread == max_unread + 1) -> blocked
    assert not is_silence_checkin_due(artyom, now, last_49h_ago, user_50h_ago, unread_proactive_count=3)
    assert compute_initiation_probability(artyom, now, last_49h_ago, 3, last_user_message_at=user_50h_ago) == 0.0

    # In-character silence prompt hints
    assert _format_silence_note(user_20h_ago, now, is_proactive=True) == ""
    assert "2 days" in _format_silence_note(user_50h_ago, now, is_proactive=True)
    assert "2 days" in _format_silence_note(user_50h_ago, now, is_proactive=False)
