"""Deterministic official Pingling bot (verified account).

Provides instant, zero-LLM commands, automated weekly progress reports,
and Russian holiday celebration messages for cultural immersion.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from pingling.db import PinglingDB

BOT_PERSONA_ID = "pingling_bot"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def load_holidays(pack_dir: Path | None) -> list[dict[str, Any]]:
    if pack_dir is None:
        return []
    path = Path(pack_dir) / "holidays.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def get_todays_holiday(pack_dir: Path | None, today: date | None = None) -> dict[str, Any] | None:
    d = today or date.today()
    for h in load_holidays(pack_dir):
        if int(h["month"]) == d.month and int(h["day"]) == d.day:
            return h
    return None


def format_holiday_greeting(holiday: dict[str, Any]) -> str:
    tag = "Official holiday" if holiday.get("is_official") else "Cultural date"
    return (
        f"🎉 {holiday['name_en']} · {holiday['name_ru']} ({holiday['translit']})\n"
        f"{holiday['greeting_en']}\n"
        f"[{tag}]"
    )


def format_upcoming_holidays(pack_dir: Path | None, today: date | None = None, limit: int = 5) -> str:
    holidays = load_holidays(pack_dir)
    if not holidays:
        return "No holiday calendar loaded for this language pack."
    d = today or date.today()
    upcoming: list[tuple[int, date, dict[str, Any]]] = []
    for h in holidays:
        cand = date(d.year, int(h["month"]), int(h["day"]))
        if cand < d:
            cand = date(d.year + 1, int(h["month"]), int(h["day"]))
        upcoming.append(((cand - d).days, cand, h))
    upcoming.sort(key=lambda t: t[0])

    lines = ["Upcoming Russian holidays:"]
    for days_away, hdate, h in upcoming[:limit]:
        when = "today!" if days_away == 0 else (f"in 1 day" if days_away == 1 else f"in {days_away} days")
        lines.append(f"• {hdate.strftime('%b %d')} ({when}) — {h['name_en']} · {h['translit']}")
    return "\n".join(lines)


def format_help() -> str:
    return (
        "Official Pingling bot ✓\n"
        "Text me anytime:\n"
        "• report — your last 7 days\n"
        "• stats — overall journey\n"
        "• words — recently mastered words\n"
        "• review — words you clicked most\n"
        "• holidays — upcoming Russian holidays\n"
        "• help — show this menu"
    )


def format_stats(db: PinglingDB, user_id: str = "default") -> str:
    profile = db.get_user_profile(user_id)
    sublevel = db.get_sublevel(int(profile["current_level_id"]))
    s = db.get_profile_stats(user_id)
    return (
        f"Your journey so far\n"
        f"• Level: {sublevel['cefr_band']}\n"
        f"• Words learned: {s['words_learned']}\n"
        f"• Words seen: {s['words_seen']}\n"
        f"• Messages sent: {s['messages_sent']}\n"
        f"• Days active: {s['days_active']}"
    )


def format_recent_words(db: PinglingDB, user_id: str = "default") -> str:
    s = db.get_profile_stats(user_id)
    recent: list[dict[str, Any]] = s.get("recent_words", [])
    if not recent:
        return "No mastered words yet—keep chatting with your friends and they'll appear here!"
    lines = ["Recently mastered words:"]
    for w in recent:
        lines.append(f"• {w['translit']} — {w['english']}")
    return "\n".join(lines)


def format_review_words(db: PinglingDB, user_id: str = "default", limit: int = 8) -> str:
    with db.transaction() as conn:
        rows = conn.execute(
            """
            SELECT i.translit, i.english, COUNT(*) AS clicks
            FROM item_events e
            JOIN items i ON i.item_id = e.item_id
            WHERE e.user_id = ? AND e.clicked = 1
            GROUP BY e.item_id
            ORDER BY clicks DESC
            LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()
    if not rows:
        return "Nothing flagged for review yet—you haven't clicked many words."
    lines = ["Words you peeked at most:"]
    for r in rows:
        lines.append(f"• {r['translit']} — {r['english']} ({r['clicks']}×)")
    return "\n".join(lines)


def format_weekly_report(db: PinglingDB, user_id: str = "default", now: datetime | None = None) -> str:
    now_utc = now or _utc_now()
    since_iso = (now_utc - timedelta(days=7)).isoformat()
    profile = db.get_user_profile(user_id)
    sublevel = db.get_sublevel(int(profile["current_level_id"]))

    with db.transaction() as conn:
        learned_week = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM item_mastery WHERE user_id = ? AND mastered_at >= ?",
                (user_id, since_iso),
            ).fetchone()["c"]
        )
        learned_total = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM item_mastery WHERE user_id = ? AND mastered_at IS NOT NULL",
                (user_id,),
            ).fetchone()["c"]
        )
        msgs_week = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM messages WHERE sender = 'user' AND persona_id != ? AND created_at >= ?",
                (BOT_PERSONA_ID, since_iso),
            ).fetchone()["c"]
        )
        days_week = int(
            conn.execute(
                "SELECT COUNT(DISTINCT substr(created_at, 1, 10)) AS c FROM messages WHERE sender = 'user' AND persona_id != ? AND created_at >= ?",
                (BOT_PERSONA_ID, since_iso),
            ).fetchone()["c"]
        )
        top_row = conn.execute(
            """
            SELECT p.name, COUNT(*) AS c
            FROM messages m
            JOIN personas p ON p.persona_id = m.persona_id
            WHERE m.sender = 'user' AND m.persona_id != ? AND m.created_at >= ?
            GROUP BY m.persona_id
            ORDER BY c DESC LIMIT 1
            """,
            (BOT_PERSONA_ID, since_iso),
        ).fetchone()

    top_line = f"• Most chatted: {top_row['name']} ({top_row['c']} msgs)" if top_row else "• Most chatted: —"
    return (
        f"Weekly Report · {sublevel['cefr_band']}\n"
        f"• Words mastered this week: {learned_week}\n"
        f"• Total words learned: {learned_total}\n"
        f"• Messages sent: {msgs_week}\n"
        f"• Active days: {days_week} / 7\n"
        f"{top_line}\n\n"
        "Send 'review' to see words you clicked most, or 'holidays' for upcoming Russian dates."
    )


def handle_bot_command(
    db: PinglingDB,
    user_id: str,
    user_text: str,
    pack_dir: Path | None = None,
) -> str:
    cmd = user_text.strip().lower()
    if any(k in cmd for k in ("holiday", "celebrat", "date", "calendar")):
        return format_upcoming_holidays(pack_dir)
    if any(k in cmd for k in ("report", "weekly", "week", "summary")):
        return format_weekly_report(db, user_id)
    if any(k in cmd for k in ("stat", "progress", "level", "journey")):
        return format_stats(db, user_id)
    if any(k in cmd for k in ("review", "click", "hard", "difficult", "peek")):
        return format_review_words(db, user_id)
    if any(k in cmd for k in ("word", "master", "learn")):
        return format_recent_words(db, user_id)
    return format_help()
