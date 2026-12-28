"""Tests for /stats learning analytics dashboard and SQLite aggregation."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from pingling.api import create_app
from pingling.engine import DEFAULT_PACK_DIR, PinglingEngine
from pingling.llm import LocalLLMClient
from pingling.models import AppSettings


class _StatsMockLLM(LocalLLMClient):
    def __init__(self) -> None:
        super().__init__(AppSettings(llm_base_url="http://127.0.0.1:19999"))

    def persona_reply_english(self, **kwargs) -> str:
        return "Hello Hambam! Good morning, please tell me how you are."

    def extract_memory(self, persona, recent_messages, existing_facts) -> list[str]:
        return []


def test_learning_stats_endpoint_and_active_russian(tmp_path: Path) -> None:
    eng = PinglingEngine(
        db_path=tmp_path / "stats.sqlite",
        pack_dir=DEFAULT_PACK_DIR,
        llm_client=_StatsMockLLM(),
    )
    eng.update_settings(AppSettings(llm_base_url="http://127.0.0.1:19999", realistic_pace=False))
    client = TestClient(create_app(engine=eng))

    # 1. Pure English + an unexposed Russian loanword/translit should NOT count
    assert client.post("/api/chats/artyom/messages", json={"text": "Hey bro, just got home from the bank"}).status_code == 200

    # Expose 'privet' by inserting a mock mastery row (exposures > 0) for active translit detection
    with eng.db.transaction() as conn:
        row = conn.execute("SELECT item_id FROM items WHERE LOWER(translit) = 'privet' LIMIT 1").fetchone()
        assert row is not None
        conn.execute(
            """
            INSERT INTO item_mastery (user_id, item_id, score, exposures, asked_meaning, unassisted_hits)
            VALUES (?, ?, 0.0, 1, 0, 0)
            ON CONFLICT(user_id, item_id) DO UPDATE SET exposures = exposures + 1
            """,
            (eng.user_id, row["item_id"]),
        )

    # 2. Exposed translit ('privet') SHOULD count
    assert client.post("/api/chats/artyom/messages", json={"text": "Privet! How are you?"}).status_code == 200
    # 3. Cyrillic SHOULD always count even if unexposed
    assert client.post("/api/chats/mariya/messages", json={"text": "Привет, coffee?"}).status_code == 200

    # Click one Russian word on the latest reply so clicks > 0
    msgs = client.get("/api/chats/artyom/messages").json()["messages"]
    p_msg = next(m for m in msgs if m["sender"] == "persona" and m["injected_items"])
    assert client.post(
        f"/api/messages/{p_msg['message_id']}/click",
        json={"item_id": p_msg["injected_items"][0]},
    ).status_code == 200

    # Send one more reply to finalize pending events
    assert client.post("/api/chats/artyom/messages", json={"text": "Sounds good"}).status_code == 200

    page = client.get("/stats")
    assert page.status_code == 200
    assert "Learning Stats" in page.text

    res = client.get("/api/stats?days=14")
    assert res.status_code == 200
    data = res.json()

    s = data["summary"]
    assert s["messages_sent"] == 4
    assert s["active_ru_messages"] == 2
    assert s["active_ru_rate_pct"] == 50.0
    assert s["total_exposures"] >= 1
    assert s["total_clicks"] >= 1
    assert len(data["daily"]) == 14
    assert len(data["by_persona"]) == 4
    assert [b["band"] for b in data["mastered_by_band"]] == ["A0", "A1", "A2", "B1", "B2"]
