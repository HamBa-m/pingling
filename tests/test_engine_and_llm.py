"""Tests for LocalLLMClient, W=10 click mastery finalized on reply, and surprise level-up."""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from pingling.engine import DEFAULT_PACK_DIR, PinglingEngine
from pingling.llm import LLMUnavailableError, LocalLLMClient, extract_json_object
from pingling.models import AppSettings


class _FakeEnglishLLM(LocalLLMClient):
    def __init__(self, reply_text: str = "Hey Hambam, want coffee tomorrow?") -> None:
        super().__init__(AppSettings())
        self.reply_text = reply_text

    def persona_reply_english(self, **kwargs) -> str:
        return self.reply_text

    def extract_memory(self, persona, recent_messages, existing_facts) -> list[str]:
        return ["Hambam drinks coffee."]


def test_extract_json_strips_think_and_fences() -> None:
    raw = '<think>ok</think>\n```json\n{"new_facts": ["likes tea"]}\n```'
    assert extract_json_object(raw) == {"new_facts": ["likes tea"]}


def test_json_schema_fallback_and_offline_error() -> None:
    calls: list[dict] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(json.loads(req.content.decode("utf-8")))
        if len(calls) == 1:
            return httpx.Response(400, json={"error": "no json_schema"})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"new_facts":["lives in Piter"]}'}}]})

    cli = LocalLLMClient(AppSettings(), transport=httpx.MockTransport(handler))
    assert cli.extract_memory({"name": "Артём"}, [{"sender": "user", "text": "hi"}], []) == ["lives in Piter"]
    assert calls[1]["response_format"] == {"type": "json_object"}

    def down(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    cli_down = LocalLLMClient(AppSettings(), transport=httpx.MockTransport(down))
    with pytest.raises(LLMUnavailableError):
        cli_down.extract_memory({"name": "Артём"}, [], [])


def test_w10_click_mastery_finalized_only_on_reply(tmp_path: Path) -> None:
    llm = _FakeEnglishLLM("Hello! Good morning, please reply.")
    eng = PinglingEngine(
        db_path=tmp_path / "w10.sqlite",
        pack_dir=DEFAULT_PACK_DIR,
        rng_seed=1,
        llm_client=llm,
    )

    # First reply creates a persona message with woven Russian words from Level 1
    res = eng.send_message("artyom", "hey!")
    msg = res["reply"]
    assert len(msg["injected_items"]) >= 1
    first_item = msg["injected_items"][0]

    # Before Hambam replies again, no item_events are finalized yet!
    with eng.db.transaction() as conn:
        cnt_before = conn.execute("SELECT COUNT(*) AS c FROM item_events").fetchone()["c"]
    assert cnt_before == 0

    # Click the word on that message -> marks clicked_items
    eng.record_word_click(msg["message_id"], first_item)

    # Sending next reply finalizes clicked=1 for first_item and clicked=0 for others
    eng.send_message("artyom", "got it")
    with eng.db.transaction() as conn:
        ev = conn.execute(
            "SELECT clicked FROM item_events WHERE message_id = ? AND item_id = ?",
            (msg["message_id"], first_item),
        ).fetchone()
    assert ev is not None and int(ev["clicked"]) == 1

    # 9 clean reads + 1 click in last 10 -> 0.90 > 0.80 -> mastered!
    for i in range(9):
        m = eng._save_message("artyom", "persona", "hi", injected_items=[first_item], events_finalized=False)
        eng._finalize_pending_events("artyom", f"2026-12-27T03:0{i}:00+00:00")
        assert m["message_id"]

    assert eng.db.total_mastered_words() == 1


def test_sublevel_advances_when_all_words_mastered(tmp_path: Path) -> None:
    eng = PinglingEngine(
        db_path=tmp_path / "adv.sqlite",
        pack_dir=DEFAULT_PACK_DIR,
        rng_seed=1,
        llm_client=_FakeEnglishLLM(),
    )
    with eng.db.transaction() as conn:
        lvl1_ids = [r["item_id"] for r in conn.execute("SELECT item_id FROM items WHERE level_id = 1").fetchall()]

    # Master all but 1 -> must NOT advance
    for iid in lvl1_ids[:-1]:
        for k in range(10):
            eng._save_message("artyom", "persona", "hi", injected_items=[iid], events_finalized=False)
            eng._finalize_pending_events("artyom", f"2026-12-27T04:{k:02d}:00+00:00")
    assert eng._maybe_advance_sublevel("artyom", "2026-12-27T05:00:00+00:00") is None

    # Master the final word -> advances silently to level 2!
    last_id = lvl1_ids[-1]
    for k in range(10):
        eng._save_message("artyom", "persona", "hi", injected_items=[last_id], events_finalized=False)
        eng._finalize_pending_events("artyom", f"2026-12-27T05:{k:02d}:00+00:00")
    ev = eng._maybe_advance_sublevel("artyom", "2026-12-27T06:00:00+00:00")
    assert ev is not None and ev["level_id"] == 2


def test_hint_filtering_time_and_ongoing_thread() -> None:
    from pingling.engine import filter_hints_for_context, _format_gap_context
    from datetime import datetime, timedelta, timezone

    # At 9 AM: allow good morning, block good evening & good night
    morning = filter_hints_for_context(["good morning", "good evening", "good night", "coffee"], hour=9, ongoing_thread=False)
    assert morning == ["good morning", "coffee"]

    # Mid-conversation: suppress all greetings
    mid = filter_hints_for_context(["hi", "good morning", "good evening", "coffee"], hour=9, ongoing_thread=True)
    assert mid == ["coffee"]

    now = datetime(2026, 12, 27, 9, 0, tzinfo=timezone.utc)
    assert _format_gap_context(None, now) == "Last message: first message in this chat"
    assert _format_gap_context(now - timedelta(seconds=30), now) == "Last message: just now"
    assert _format_gap_context(now - timedelta(minutes=12), now) == "Last message: 12 min ago"
    assert _format_gap_context(now - timedelta(days=2), now) == "Last message: 2 days ago"


def test_strip_reasoning_handles_closed_and_unclosed_think() -> None:
    from pingling.llm import strip_reasoning

    assert strip_reasoning("<think>plan</think>\nHey! What happened?") == "Hey! What happened?"
    assert strip_reasoning("Hey! <think>cut off") == "Hey!"
    assert (
        strip_reasoning("**Message:**\nGood morning! Nice to meet you [briefly mention a relevant topic if applicable; else omit].")
        == "Good morning! Nice to meet you."
    )
    assert strip_reasoning('Reply: "See you at 10!"') == "See you at 10!"


def test_api_base_url_for_local_and_cloud_providers() -> None:
    from pingling.llm import _api_base_url, normalize_base_url

    assert _api_base_url(normalize_base_url("http://127.0.0.1:1234")) == "http://127.0.0.1:1234/v1"
    assert _api_base_url(normalize_base_url("http://127.0.0.1:11434/v1")) == "http://127.0.0.1:11434/v1"
    assert _api_base_url(normalize_base_url("https://api.openai.com/v1")) == "https://api.openai.com/v1"
    assert _api_base_url(normalize_base_url("https://api.deepseek.com/v1")) == "https://api.deepseek.com/v1"
    assert _api_base_url(normalize_base_url("https://router.huggingface.co/v1")) == "https://router.huggingface.co/v1"
    assert (
        _api_base_url(normalize_base_url("https://generativelanguage.googleapis.com/v1beta/openai/"))
        == "https://generativelanguage.googleapis.com/v1beta/openai"
    )


def test_same_band_fallback_and_k3_streak(tmp_path: Path) -> None:
    class _SpyLLM(_FakeEnglishLLM):
        def __init__(self, reply: str) -> None:
            super().__init__(reply)
            self.last_require_one: bool | None = None

        def persona_reply_english(self, **kwargs) -> str:
            self.last_require_one = kwargs.get("require_one_hint")
            return self.reply_text

    # 'where' is in A0 Level 2 (not Level 1) -> same-band fallback weaves 'gde'
    spy_where = _SpyLLM("where??? again??? last time they were in the fridge")
    eng = PinglingEngine(
        db_path=tmp_path / "band.sqlite",
        pack_dir=DEFAULT_PACK_DIR,
        rng_seed=1,
        llm_client=spy_where,
    )
    res = eng.send_message("artyom", "did you see my jeans?")
    ru_displays = [t["display"].lower() for t in res["reply"]["tokens"] if t["type"] == "ru"]
    assert "gde" in ru_displays

    # K=3 streak: 2 consecutive pure-English persona messages trigger require_one_hint=True
    spy_plain = _SpyLLM("zzzz blank plain text")
    eng2 = PinglingEngine(
        db_path=tmp_path / "k3.sqlite",
        pack_dir=DEFAULT_PACK_DIR,
        rng_seed=1,
        llm_client=spy_plain,
    )
    eng2.send_message("dmitriy", "one")
    assert spy_plain.last_require_one is False
    eng2.send_message("dmitriy", "two")
    assert spy_plain.last_require_one is False
    eng2.send_message("dmitriy", "three")
    assert spy_plain.last_require_one is True
