"""Lightweight rotating JSONL event logger for Pingling (metadata only).

Writes structured events to `logs/pingling.jsonl` (5 MB x 3 backups) using only
the Python standard library. No raw user/persona chat text is logged by default.
"""
from __future__ import annotations

import json
import logging
from collections import Counter
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOG_PATH = REPO_ROOT / "logs" / "pingling.jsonl"

_active_logger: logging.Logger | None = None
_active_log_path: Path = DEFAULT_LOG_PATH


def configure_logger(log_path: Path = DEFAULT_LOG_PATH) -> Path:
    """Configure (or reconfigure) the singleton rotating JSONL logger."""
    global _active_logger, _active_log_path
    target = Path(log_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("pingling.events")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    # Close any previous handlers cleanly when reconfiguring (e.g., in tests)
    for h in list(logger.handlers):
        logger.removeHandler(h)
        try:
            h.close()
        except Exception:
            pass

    handler = RotatingFileHandler(
        str(target),
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)

    _active_logger = logger
    _active_log_path = target
    return target


def get_log_path() -> Path:
    return _active_log_path


def log_event(event: str, level: str = "INFO", **fields: Any) -> None:
    """Append a single metadata-only JSON record to the rotating log file."""
    global _active_logger
    if _active_logger is None:
        configure_logger(_active_log_path)
    assert _active_logger is not None

    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "level": level.upper(),
        "event": event,
        **fields,
    }
    try:
        line = json.dumps(record, ensure_ascii=False, default=str)
        _active_logger.info(line)
    except Exception:
        # Logging must never break user chat flow
        pass


def read_recent_events(
    limit: int = 200,
    event_filter: str | None = None,
    log_path: Path | None = None,
) -> list[dict[str, Any]]:
    path = Path(log_path) if log_path is not None else _active_log_path
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as fh:
        lines = fh.readlines()
    for raw in reversed(lines):
        raw = raw.strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if event_filter and obj.get("event") != event_filter:
            continue
        out.append(obj)
        if len(out) >= limit:
            break
    return out


def summarize_logs(log_path: Path | None = None) -> dict[str, Any]:
    path = Path(log_path) if log_path is not None else _active_log_path
    if not path.exists():
        return {
            "total_events": 0,
            "file_size_bytes": 0,
            "event_counts": {},
            "error_count": 0,
            "llm_replies": 0,
            "llm_avg_latency_ms": None,
            "llm_p95_latency_ms": None,
            "think_rate_pct": None,
            "band_fallback_rate_pct": None,
            "zero_injection_count": 0,
            "unclosed_think_count": 0,
        }

    counts: Counter[str] = Counter()
    latencies: list[float] = []
    errors = 0
    llm_replies = 0
    think_hits = 0
    unclosed_think = 0
    band_fallbacks = 0
    zero_injections = 0

    with open(path, "r", encoding="utf-8") as fh:
        for raw in fh:
            raw = raw.strip()
            if not raw:
                continue
            try:
                ev = json.loads(raw)
            except json.JSONDecodeError:
                continue
            name = str(ev.get("event", "unknown"))
            counts[name] += 1
            if ev.get("level") == "ERROR" or ev.get("error"):
                errors += 1
            if name == "llm_reply":
                llm_replies += 1
                if isinstance(ev.get("latency_ms"), (int, float)):
                    latencies.append(float(ev["latency_ms"]))
                if ev.get("had_think"):
                    think_hits += 1
                if ev.get("unclosed_think"):
                    unclosed_think += 1
                if ev.get("band_fallback"):
                    band_fallbacks += 1
                if int(ev.get("injected_count", 0)) == 0:
                    zero_injections += 1

    avg_lat = round(sum(latencies) / len(latencies), 1) if latencies else None
    p95_lat = None
    if latencies:
        s = sorted(latencies)
        idx = min(len(s) - 1, int(round(0.95 * (len(s) - 1))))
        p95_lat = round(s[idx], 1)

    return {
        "total_events": sum(counts.values()),
        "file_size_bytes": path.stat().st_size,
        "event_counts": dict(counts.most_common()),
        "error_count": errors,
        "llm_replies": llm_replies,
        "llm_avg_latency_ms": avg_lat,
        "llm_p95_latency_ms": p95_lat,
        "think_rate_pct": round((think_hits / llm_replies) * 100.0, 1) if llm_replies else None,
        "band_fallback_rate_pct": round((band_fallbacks / llm_replies) * 100.0, 1) if llm_replies else None,
        "zero_injection_count": zero_injections,
        "unclosed_think_count": unclosed_think,
    }
