"""Tests for the official deterministic Pingling bot (pingling_bot)."""
from __future__ import annotations

from pathlib import Path

from pingling.bot import BOT_PERSONA_ID
from pingling.engine import DEFAULT_PACK_DIR, PinglingEngine


def test_bot_commands_work_offline_and_report_accurately(tmp_path: Path) -> None:
    # No LLM client provided -> proves bot works 100% deterministically offline
    eng = PinglingEngine(db_path=tmp_path / "bot.sqlite", pack_dir=DEFAULT_PACK_DIR)

    help_res = eng.send_message(BOT_PERSONA_ID, "hello")
    assert "report" in help_res["reply"]["text"]
    assert "stats" in help_res["reply"]["text"]

    stats_res = eng.send_message(BOT_PERSONA_ID, "stats")
    assert "Level: A0" in stats_res["reply"]["text"]
    assert "Words learned: 0" in stats_res["reply"]["text"]

    rep_res = eng.send_message(BOT_PERSONA_ID, "report")
    assert "Weekly Report · A0" in rep_res["reply"]["text"]

    words_res = eng.send_message(BOT_PERSONA_ID, "words")
    assert "No mastered words yet" in words_res["reply"]["text"]

    rev_res = eng.send_message(BOT_PERSONA_ID, "review")
    assert "Nothing flagged" in rev_res["reply"]["text"]

    hol_res = eng.send_message(BOT_PERSONA_ID, "holidays")
    assert "Upcoming Russian holidays:" in hol_res["reply"]["text"]

    # Holiday celebration auto-delivers once on New Year's Day (Jan 1)
    from datetime import datetime, timezone
    nyd = datetime(2027, 1, 1, 10, 0, tzinfo=timezone.utc)
    created_hol = eng.check_proactive(now_local=nyd)
    assert any("New Year's Day" in m["text"] for m in created_hol)
    # Second tick on same day must NOT duplicate the holiday message
    created_dup = eng.check_proactive(now_local=nyd)
    assert not any("New Year's Day" in m["text"] for m in created_dup)

    # Proactive forced report lands unread in pingling_bot
    created = eng.check_proactive(force_persona_id=BOT_PERSONA_ID)
    assert len(created) == 1
    assert created[0]["is_read"] is False
    assert "Weekly Report" in created[0]["text"]
