"""Time-window and persona-weighted proactive message initiation scheduler."""
from __future__ import annotations

import random
from datetime import datetime, timezone
from typing import Any


SILENCE_THRESHOLD_HOURS = 48.0


def _to_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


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


def is_silence_checkin_due(
    persona: dict[str, Any],
    now_local: datetime,
    last_message_at: datetime | None,
    last_user_message_at: datetime | None,
    unread_proactive_count: int,
    threshold_hours: float = SILENCE_THRESHOLD_HOURS,
) -> bool:
    """True when user has been silent >= 48h and 1 extra check-in is allowed (48h anti-spam cap)."""
    if last_user_message_at is None:
        return False
    max_unread = int(persona.get("max_unread", 2))
    # Only allow 1 extra proactive ping past max_unread
    if unread_proactive_count > max_unread:
        return False
    now_utc = _to_utc(now_local)
    silent_hours = (now_utc - _to_utc(last_user_message_at)).total_seconds() / 3600.0
    if silent_hours < threshold_hours:
        return False
    if last_message_at is not None:
        since_last_msg = (now_utc - _to_utc(last_message_at)).total_seconds() / 3600.0
        if since_last_msg < threshold_hours:
            return False
    return True


def compute_initiation_probability(
    persona: dict[str, Any],
    now_local: datetime,
    last_message_at: datetime | None,
    unread_proactive_count: int,
    allow_outside_window_floor: float = 0.0,
    last_user_message_at: datetime | None = None,
) -> float:
    """Compute exact probability that `persona` initiates a proactive message right now."""
    max_unread = int(persona.get("max_unread", 2))
    silence_due = is_silence_checkin_due(
        persona=persona,
        now_local=now_local,
        last_message_at=last_message_at,
        last_user_message_at=last_user_message_at,
        unread_proactive_count=unread_proactive_count,
    )
    if unread_proactive_count >= max_unread and not silence_due:
        return 0.0

    cooldown_hours = float(persona.get("cooldown_hours", 4.0))
    if last_message_at is not None and not silence_due:
        now_utc = _to_utc(now_local)
        last_utc = _to_utc(last_message_at)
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
    last_user_message_at: datetime | None = None,
) -> bool:
    """Roll against the persona's time-weighted probability and cooldown rules."""
    prob = compute_initiation_probability(
        persona=persona,
        now_local=now_local,
        last_message_at=last_message_at,
        unread_proactive_count=unread_proactive_count,
        last_user_message_at=last_user_message_at,
    )
    if prob <= 0.0:
        return False
    chooser = rng if rng is not None else random
    return chooser.random() < prob
