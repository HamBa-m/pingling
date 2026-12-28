"""Tests for first-time onboarding flag, user bio templating, and gender-flipped personas."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from pingling.api import create_app
from pingling.engine import DEFAULT_PACK_DIR, PinglingEngine
from pingling.llm import LocalLLMClient
from pingling.models import AppSettings
from pingling.personas_variant import resolve_persona_for_user


class _DummyLLM(LocalLLMClient):
    def __init__(self) -> None:
        super().__init__(AppSettings(llm_base_url="http://127.0.0.1:19999"))

    def persona_reply_english(self, **kwargs) -> str:
        return "Hello! Good morning."

    def extract_memory(self, persona, recent_messages, existing_facts) -> list[str]:
        return []


def test_fresh_db_starts_not_onboarded_and_gender_switches_cast(tmp_path: Path) -> None:
    eng = PinglingEngine(
        db_path=tmp_path / "fresh.sqlite",
        pack_dir=DEFAULT_PACK_DIR,
        llm_client=_DummyLLM(),
    )
    client = TestClient(create_app(engine=eng))

    st = client.get("/api/state").json()
    assert st["user"]["onboarded"] is False
    names_male = {c["persona_id"]: c["name"] for c in st["chats"]}
    assert names_male["artyom"] == "Артём"
    assert names_male["dmitriy"] == "Дмитрий"
    assert names_male["elena"] == "Елена Сергеевна"
    assert names_male["mariya"] == "Мария"

    # Switch to female user via onboarding profile update
    res = client.put(
        "/api/profile",
        json={"name": "Sara", "age": 24, "gender": "female", "role": "exchange student", "onboarded": True},
    )
    assert res.status_code == 200
    st2 = res.json()["state"]
    assert st2["user"]["onboarded"] is True
    assert st2["user"]["name"] == "Sara"
    assert st2["user"]["age"] == 24
    assert st2["user"]["gender"] == "female"

    names_female = {c["persona_id"]: c["name"] for c in st2["chats"]}
    assert names_female["artyom"] == "Алина"
    assert names_female["dmitriy"] == "Дарья"
    assert names_female["elena"] == "Сергей Петрович"
    assert names_female["mariya"] == "Максим"
    assert names_female["pingling_bot"] == "Pingling"

    # System prompt dynamically uses user's name/age/role
    raw_elena = eng.db.get_persona("elena")
    resolved_elena = resolve_persona_for_user(raw_elena, st2["user"], avatars_dir=tmp_path)
    assert "Сергей Петрович" in resolved_elena["system_prompt"]
    assert "Sara" in resolved_elena["system_prompt"]
    assert "24" in resolved_elena["system_prompt"]
    assert "exchange student" in resolved_elena["system_prompt"]
    assert "Hambam" not in resolved_elena["system_prompt"]
    # Missing portrait returns None so UI renders initial-letter avatar cleanly
    assert resolved_elena["avatar_url"] is None

    # Invalid gender is rejected
    assert client.put("/api/profile", json={"gender": "invalid"}).status_code == 400


def test_populated_legacy_db_stays_onboarded(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy.sqlite"
    eng = PinglingEngine(db_path=db_file, pack_dir=DEFAULT_PACK_DIR, llm_client=_DummyLLM())
    # Simulate an existing user who already sent messages before v0.13.0 (no 'onboarded' key)
    eng.send_message("artyom", "hi!")
    with eng.db.transaction() as conn:
        conn.execute(
            "UPDATE user_profile SET bio_json = ? WHERE user_id = ?",
            ('{"name": "Hambam", "age": 26, "role": "visiting PhD researcher"}', eng.user_id),
        )
    # Re-sync pack as happens on server restart
    eng2 = PinglingEngine(db_path=db_file, pack_dir=DEFAULT_PACK_DIR, llm_client=_DummyLLM())
    assert eng2.get_app_state()["user"]["onboarded"] is True
