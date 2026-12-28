"""Pytest configuration — isolate event logs from the user's real logs/pingling.jsonl."""
from __future__ import annotations

from pathlib import Path

import pytest

from pingling.logging_utils import DEFAULT_LOG_PATH, configure_logger


@pytest.fixture(autouse=True)
def _isolate_event_log(tmp_path: Path):
    configure_logger(tmp_path / "test_pingling.jsonl")
    yield
    configure_logger(DEFAULT_LOG_PATH)
