"""Time-window and persona-weighted proactive message initiation scheduler."""
from __future__ import annotations

import random
from datetime import datetime, timezone
from typing import Any


def _window_weight(windows: list[dict[str, Any]], now_local: datetime) -> float:
    """Return active probability multiplier for the current local weekday and hour."""
    weekday = now_local.weekday()  # 0=Mon .. 6=Sun
    hour_float = now_local.hour + now_local.minute / 60.0
    best = 0.0
    for w in windows:
        if weekday not in w.get("days", []):
            continue
        start = float(w["start_hour"])
        end = float(w["end_hour"])
        if start <= hour_float <= end:
            best = max(best, float(w.get("weight", 1.0)))
    return best


def compute_initiation_probability(
    persona: dict[str, Any],
    now_local: datetime,
    last_message_at: datetime | None,
    unread_proactive_count: int,
    allow_outside_window_floor: float = 0.0,
) -> float:
    """Compute exact probability that `persona` initiates a proactive message right now."""
    max_unread = int(persona.get("max_unread", 2))
    if unread_proactive_count >= max_unread:
        return 0.0

    cooldown_hours = float(persona.get("cooldown_hours", 4.0))
    if last_message_at is not None:
        now_utc = now_local.astimezone(timezone.utc) if now_local.tzinfo else now_local.replace(tzinfo=timezone.utc)
        last_utc = last_message_at.astimezone(timezone.utc) if last_message_at.tzinfo else last_message_at.replace(tzinfo=timezone.utc)
        elapsed_hours = (now_utc - last_utc).total_seconds() / 3600.0
        if elapsed_hours < cooldown_hours:
            return 0.0

    weight = _window_weight(persona.get("active_windows", []), now_local)
    if weight <= 0.0:
        if allow_outside_window_floor <= 0.0:
            return 0.0
        weight = allow_outside_window_floor

    prob = float(persona.get("base_init_prob", 0.3)) * weight
    return max(0.0, min(0.95, prob))


def should_persona_initiate(
    persona: dict[str, Any],
    now_local: datetime,
    last_message_at: datetime | None,
    unread_proactive_count: int,
    rng: random.Random | None = None,
) -> bool:
    """Roll against the persona's time-weighted probability and cooldown rules."""
    prob = compute_initiation_probability(
        persona=persona,
        now_local=now_local,
        last_message_at=last_message_at,
        unread_proactive_count=unread_proactive_count,
    )
    if prob <= 0.0:
        return False
    chooser = rng if rng is not None else random
    return chooser.random() < prob
