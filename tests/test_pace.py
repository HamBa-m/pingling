"""Tests for realistic reply pace scheduling, single-slot queue, and 1->2 tick transitions."""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from pingling.api import create_app
from pingling.engine import DEFAULT_PACK_DIR, PinglingEngine
from pingling.llm import LocalLLMClient
from pingling.models import AppSettings
from pingling.pace import compute_reply_schedule, next_window_open


class _PaceMockLLM(LocalLLMClient):
    def __init__(self) -> None:
        super().__init__(AppSettings(llm_base_url="http://127.0.0.1:19999"))

    def persona_reply_english(self, **kwargs) -> str:
        return "Good morning! Just got into the office."

    def extract_memory(self, persona, recent_messages, existing_facts) -> list[str]:
        return []


def test_next_window_open_and_schedule_bounds() -> None:
    elena = {
        "persona_id": "elena",
        "active_windows": [{"days": [0, 1, 2, 3, 4], "start_hour": 10.0, "end_hour": 17.5, "weight": 0.8}],
    }
    # Friday 22:00 UTC -> next window is Monday 10:00 UTC
    fri_night = datetime(2026, 12, 25, 22, 0, tzinfo=timezone.utc)
    nxt = next_window_open(elena["active_windows"], fri_night)
    assert nxt.weekday() == 0 and nxt.hour == 10 and nxt.minute == 0

    off_sched = compute_reply_schedule(elena, "Quick question", fri_night, rng=random.Random(7))
    assert off_sched["in_window"] is False
    read_dt = datetime.fromisoformat(off_sched["read_at"])
    typ_dt = datetime.fromisoformat(off_sched["typing_at"])
    rep_dt = datetime.fromisoformat(off_sched["reply_at"])
    assert nxt <= read_dt <= typ_dt <= rep_dt

    # In-window weekday noon -> fast bounded delay
    mon_noon = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
    in_sched = compute_reply_schedule(elena, "hi", mon_noon, rng=random.Random(7))
    assert in_sched["in_window"] is True
    in_rep = datetime.fromisoformat(in_sched["reply_at"])
    assert 0 < (in_rep - mon_noon).total_seconds() < 300


def test_queued_reply_job_lifecycle_and_read_ticks(tmp_path: Path) -> None:
    eng = PinglingEngine(
        db_path=tmp_path / "pace.sqlite",
        pack_dir=DEFAULT_PACK_DIR,
        llm_client=_PaceMockLLM(),
    )
    # Default realistic_pace is True
    assert eng.get_settings().realistic_pace is True
    client = TestClient(create_app(engine=eng))

    r1 = client.post("/api/chats/artyom/messages", json={"text": "hey bro"})
    assert r1.status_code == 200
    data1 = r1.json()
    assert data1["queued"] is True
    assert data1["reply"] is None
    assert data1["user_message"]["read_at"] is None
    job_id = data1["job"]["job_id"]

    # Second rapid message coalesces into the same pending job (no double reply)
    r2 = client.post("/api/chats/artyom/messages", json={"text": "where are you"})
    assert r2.status_code == 200
    assert r2.json()["job"]["job_id"] == job_id

    # Before reply_at -> nothing processed
    assert eng.process_due_reply_jobs(now_utc=datetime.now(timezone.utc) - timedelta(seconds=5)) is None

    # After reply_at -> processed, user msgs get read_at (2 ticks), persona reply saved
    future = datetime.fromisoformat(data1["job"]["reply_at"]) + timedelta(seconds=5)
    done = eng.process_due_reply_jobs(now_utc=future)
    assert done is not None and done["persona_id"] == "artyom"

    msgs = client.get("/api/chats/artyom/messages").json()["messages"]
    user_msgs = [m for m in msgs if m["sender"] == "user"]
    persona_msgs = [m for m in msgs if m["sender"] == "persona"]
    assert len(persona_msgs) == 1
    assert all(m["read_at"] is not None for m in user_msgs)
