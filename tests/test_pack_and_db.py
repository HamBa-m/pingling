"""Tests for SMARTool-backed packs/ru/ and SQLite v2 schema."""
from __future__ import annotations

from pathlib import Path

from pingling.db import PinglingDB
from pingling.engine import DEFAULT_PACK_DIR


def test_pack_sync_and_schema(tmp_path: Path) -> None:
    db = PinglingDB(tmp_path / "v2.sqlite")
    manifest = db.sync_pack(DEFAULT_PACK_DIR)
    assert manifest["total_sublevels"] >= 100
    assert manifest["total_items"] >= 3400

    # Idempotent re-sync
    db.sync_pack(DEFAULT_PACK_DIR)

    personas = db.list_personas()
    assert [p["persona_id"] for p in personas] == ["artyom", "dmitriy", "elena", "mariya", "pingling_bot"]
    assert personas[2]["pronoun"] == "вы"
    assert personas[0]["pronoun"] == "ты"

    profile = db.get_user_profile()
    assert profile["bio"]["name"] == "Hambam"
    assert profile["current_level_id"] == 1


def test_persona_memory_and_reset(tmp_path: Path) -> None:
    db = PinglingDB(tmp_path / "mem.sqlite")
    db.sync_pack(DEFAULT_PACK_DIR)

    db.add_persona_memory_facts("artyom", ["Hambam prefers green tea.", "Hambam prefers green tea.", "Exam on Friday."])
    facts = db.get_persona_memory("artyom")
    assert len(facts) == 2

    db.reset_progress()
    assert db.get_persona_memory("artyom") == []
    assert db.total_mastered_words() == 0
    assert db.get_user_profile()["current_level_id"] == 1
