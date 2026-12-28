"""Tests for metadata-only JSONL logging and /logs dashboard APIs."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from pingling.api import create_app
from pingling.engine import DEFAULT_PACK_DIR, PinglingEngine
from pingling.llm import LocalLLMClient
from pingling.logging_utils import (
    DEFAULT_LOG_PATH,
    configure_logger,
    log_event,
    read_recent_events,
    summarize_logs,
)
from pingling.models import AppSettings


class _MetaMockLLM(LocalLLMClient):
    def __init__(self) -> None:
        super().__init__(AppSettings(llm_base_url="http://127.0.0.1:19999"))

    def persona_reply_english(self, **kwargs) -> str:
        self.last_call_meta = {
            "model": "mock-model",
            "latency_ms": 42.5,
            "had_think": True,
            "unclosed_think": False,
            "raw_len": 120,
            "clean_len": 56,
        }
        return "Hello Hambam! Good morning, please tell me how you are."

    def extract_memory(self, persona, recent_messages, existing_facts) -> list[str]:
        return ["Hambam loves logging tests."]


def test_metadata_only_logging_and_summary(tmp_path: Path) -> None:
    log_file = tmp_path / "pingling.jsonl"
    configure_logger(log_file)
    try:
        log_event("llm_reply", persona_id="artyom", latency_ms=100.0, had_think=True, unclosed_think=False, injected_count=2, band_fallback=False)
        log_event("llm_reply", persona_id="mariya", latency_ms=300.0, had_think=False, unclosed_think=False, injected_count=0, band_fallback=True)
        log_event("api_error", level="ERROR", path="/api/chats/artyom/messages", status_code=503, error="LLMUnavailableError")

        summary = summarize_logs(log_file)
        assert summary["total_events"] == 3
        assert summary["error_count"] == 1
        assert summary["llm_replies"] == 2
        assert summary["llm_avg_latency_ms"] == 200.0
        assert summary["think_rate_pct"] == 50.0
        assert summary["band_fallback_rate_pct"] == 50.0
        assert summary["zero_injection_count"] == 1

        only_errors = read_recent_events(limit=10, event_filter="api_error", log_path=log_file)
        assert len(only_errors) == 1
        assert only_errors[0]["status_code"] == 503
    finally:
        configure_logger(DEFAULT_LOG_PATH)


def test_logs_endpoints_and_no_raw_chat_leak(tmp_path: Path) -> None:
    log_file = tmp_path / "e2e.jsonl"
    configure_logger(log_file)
    try:
        eng = PinglingEngine(
            db_path=tmp_path / "api.sqlite",
            pack_dir=DEFAULT_PACK_DIR,
            llm_client=_MetaMockLLM(),
        )
        eng.update_settings(AppSettings(llm_base_url="http://127.0.0.1:19999", realistic_pace=False))
        client = TestClient(create_app(engine=eng))

        secret_phrase = "SUPER_SECRET_PRIVATE_CHAT_TEXT_98765"
        r = client.post("/api/chats/artyom/messages", json={"text": secret_phrase})
        assert r.status_code == 200

        # Click the same word twice — should only log ONE word_click event
        first_id = r.json()["reply"]["injected_items"][0]
        msg_id = r.json()["reply"]["message_id"]
        assert client.post(f"/api/messages/{msg_id}/click", json={"item_id": first_id}).status_code == 200
        assert client.post(f"/api/messages/{msg_id}/click", json={"item_id": first_id}).status_code == 200

        # Ensure metadata-only invariant: raw user text and raw LLM reply never appear in log
        raw_log = log_file.read_text(encoding="utf-8")
        assert secret_phrase not in raw_log
        assert "Hello Hambam! Good morning" not in raw_log

        # Check JSON lines are valid and expected events exist
        records = [json.loads(line) for line in raw_log.splitlines() if line.strip()]
        event_names = {rec["event"] for rec in records}
        assert "llm_reply" in event_names
        assert sum(1 for rec in records if rec["event"] == "word_click") == 1

        # Check dashboard HTML and API endpoints
        page = client.get("/logs")
        assert page.status_code == 200
        assert "Logs &amp; Telemetry" in page.text

        summary = client.get("/api/logs/summary").json()
        assert summary["llm_replies"] == 1
        assert summary["llm_avg_latency_ms"] == 42.5

        events = client.get("/api/logs?limit=50&event=llm_reply").json()["events"]
        assert len(events) == 1
        assert events[0]["model"] == "mock-model"

        dl = client.get("/api/logs/download")
        assert dl.status_code == 200
        assert "pingling.jsonl" in dl.headers.get("content-disposition", "")
        assert "llm_reply" in dl.text
    finally:
        configure_logger(DEFAULT_LOG_PATH)
