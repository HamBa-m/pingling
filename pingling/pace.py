"""Stochastic read/typing/reply scheduling aligned to persona active windows."""
from __future__ import annotations

import os
import random
import time
from datetime import datetime, timedelta, timezone
from typing import Any

# (read_min_s, read_max_s, typing_min_s, typing_max_s, off_window_jitter_min_s, off_window_jitter_max_s)
_PERSONA_DELAY_PROFILES: dict[str, tuple[float, float, float, float, float, float]] = {
    "artyom": (4.0, 25.0, 3.0, 10.0, 30.0, 120.0),
    "mariya": (5.0, 35.0, 4.0, 12.0, 30.0, 150.0),
    "dmitriy": (12.0, 60.0, 4.0, 12.0, 60.0, 300.0),
    "elena": (25.0, 120.0, 6.0, 18.0, 120.0, 600.0),
}
_DEFAULT_PROFILE = (10.0, 45.0, 4.0, 12.0, 60.0, 240.0)


def _fresh_rng() -> random.Random:
    """Seed RNG with monotonic clock + OS entropy so timings feel non-repetitive."""
    seed = time.monotonic_ns() ^ int.from_bytes(os.urandom(8), "big")
    return random.Random(seed)


def _is_in_window(windows: list[dict[str, Any]], dt_local: datetime) -> bool:
    if not windows:
        return True
    wd = dt_local.weekday()
    hf = dt_local.hour + dt_local.minute / 60.0
    for w in windows:
        if wd in w.get("days", []) and float(w["start_hour"]) <= hf <= float(w["end_hour"]):
            return True
    return False


def next_window_open(windows: list[dict[str, Any]], now_local: datetime) -> datetime:
    """Return the next local datetime when any of `windows` opens (scans up to 8 days)."""
    if not windows or _is_in_window(windows, now_local):
        return now_local

    candidates: list[datetime] = []
    base_date = now_local.date()
    for day_offset in range(0, 9):
        d = base_date + timedelta(days=day_offset)
        wd = d.weekday()
        for w in windows:
            if wd not in w.get("days", []):
                continue
            start_hr = float(w["start_hour"])
            hr = int(start_hr)
            minute = int(round((start_hr - hr) * 60))
            if hr >= 24:
                continue
            cand = datetime(d.year, d.month, d.day, hr, minute, tzinfo=now_local.tzinfo)
            if cand > now_local:
                candidates.append(cand)
    if candidates:
        return min(candidates)
    return now_local + timedelta(hours=8)


def compute_reply_schedule(
    persona: dict[str, Any],
    user_text: str,
    now_local: datetime,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Compute UTC ISO timestamps for read_at, typing_at, and reply_at."""
    chooser = rng if rng is not None else _fresh_rng()
    pid = str(persona.get("persona_id", ""))
    read_lo, read_hi, typ_lo, typ_hi, off_lo, off_hi = _PERSONA_DELAY_PROFILES.get(pid, _DEFAULT_PROFILE)

    # Slight length scaling (longer messages take a bit longer to read & answer)
    length_factor = min(1.8, 1.0 + len(user_text.strip()) / 240.0)
    windows = persona.get("active_windows", []) or []
    in_window = _is_in_window(windows, now_local)

    if in_window:
        read_delay = chooser.uniform(read_lo, read_hi) * length_factor
        # Occasional distracted burst for casual friends (20% chance of 1.5x–2.5x pause)
        if pid in ("artyom", "mariya") and chooser.random() < 0.2:
            read_delay *= chooser.uniform(1.5, 2.5)
        read_dt_local = now_local + timedelta(seconds=read_delay)
    else:
        open_dt = next_window_open(windows, now_local)
        read_dt_local = open_dt + timedelta(seconds=chooser.uniform(off_lo, off_hi))

    typing_delay = chooser.uniform(typ_lo, typ_hi) * length_factor
    pause_before_typing = chooser.uniform(1.0, 5.0)
    typing_dt_local = read_dt_local + timedelta(seconds=pause_before_typing)
    reply_dt_local = typing_dt_local + timedelta(seconds=typing_delay)

    return {
        "in_window": in_window,
        "read_at": read_dt_local.astimezone(timezone.utc).isoformat(),
        "typing_at": typing_dt_local.astimezone(timezone.utc).isoformat(),
        "reply_at": reply_dt_local.astimezone(timezone.utc).isoformat(),
    }
