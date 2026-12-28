"""End-to-end FastAPI tests for Pingling v0.3.0."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from pingling.api import create_app
from pingling.engine import DEFAULT_PACK_DIR, PinglingEngine
from pingling.llm import LocalLLMClient
from pingling.models import AppSettings


class _MockEnglishLLM(LocalLLMClient):
    def __init__(self) -> None:
        super().__init__(AppSettings(llm_base_url="http://127.0.0.1:19999"))

    def persona_reply_english(self, **kwargs) -> str:
        return "Hello Hambam! Good morning, please tell me how you are."

    def extract_memory(self, persona, recent_messages, existing_facts) -> list[str]:
        return ["Hambam is testing Pingling v0.3.0."]


def test_api_diglot_weave_click_and_offline_503(tmp_path: Path) -> None:
    eng = PinglingEngine(db_path=tmp_path / "api.sqlite", pack_dir=DEFAULT_PACK_DIR, llm_client=_MockEnglishLLM())
    eng.update_settings(AppSettings(llm_base_url="http://127.0.0.1:19999", realistic_pace=False))
    client = TestClient(create_app(engine=eng))

    assert client.get("/").status_code == 200
    assert client.get("/api/health").json()["version"] == "0.16.0"

    perf = client.get("/api/system/perf")
    assert perf.status_code == 200
    assert "ram_used_pct" in perf.json() and "cpu_pct" in perf.json()

    st = client.get("/api/state").json()
    assert len(st["chats"]) == 5
    assert st["level"]["cyrillic_ratio"] == 0.0

    r = client.post("/api/chats/mariya/messages", json={"text": "Hey Masha!"})
    assert r.status_code == 200
    reply = r.json()["reply"]
    assert len(reply["injected_items"]) >= 1
    assert any(t["type"] == "ru" and t["render_script"] == "translit" for t in reply["tokens"])

    first_id = reply["injected_items"][0]
    click = client.post(f"/api/messages/{reply['message_id']}/click", json={"item_id": first_id})
    assert click.status_code == 200
    assert first_id in click.json()["clicked_items"]

    pro = client.post("/api/proactive/tick?force_persona_id=dmitriy")
    assert pro.status_code == 200
    assert len(pro.json()["created"]) == 1

    prof = client.put("/api/profile", json={"name": "Hamza", "about": "building Pingling"})
    assert prof.status_code == 200 and prof.json()["user"]["name"] == "Hamza"

    stats = client.get("/api/profile/stats")
    assert stats.status_code == 200 and stats.json()["messages_sent"] >= 1

    clr = client.delete("/api/chats/mariya/messages")
    assert clr.status_code == 200 and clr.json()["ok"] is True

    rst = client.post("/api/reset")
    assert rst.status_code == 200
    assert rst.json()["state"]["words_learned"] == 0

    eng_off = PinglingEngine(db_path=tmp_path / "off.sqlite", pack_dir=DEFAULT_PACK_DIR)
    eng_off.update_settings(AppSettings(llm_base_url="http://127.0.0.1:19999", llm_timeout_sec=2.0, realistic_pace=False))
    off_client = TestClient(create_app(engine=eng_off))
    assert off_client.post("/api/chats/artyom/messages", json={"text": "hi"}).status_code == 503
