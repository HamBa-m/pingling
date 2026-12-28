"""Pingling v0.3.0 Engine — Diglot-Weave injection, W=10 click mastery, memory, and proactive chats."""
from __future__ import annotations

import json
import random
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pingling.bot import (
    BOT_PERSONA_ID,
    format_holiday_greeting,
    format_weekly_report,
    get_todays_holiday,
    handle_bot_command,
)
from pingling.db import PinglingDB
from pingling.llm import LLMUnavailableError, LocalLLMClient, probe_endpoint
from pingling.logging_utils import log_event
from pingling.models import AppSettings, LLMProbeResult
from pingling.pace import compute_reply_schedule
from pingling.personas_variant import resolve_persona_for_user
from pingling.proactive import SILENCE_THRESHOLD_HOURS, is_silence_checkin_due, should_persona_initiate
from pingling.weaver import cyrillic_probability_for_level, extract_english_aliases, weave_russian_tokens

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PACK_DIR = REPO_ROOT / "packs" / "ru"
DEFAULT_DB_PATH = REPO_ROOT / "data" / "pingling.sqlite"
DEFAULT_AVATARS_DIR = Path(__file__).resolve().parent / "static" / "avatars"

MASTERY_WINDOW = 10
MASTERY_THRESHOLD = 0.80  # strictly > 0.80 over last 10 finalized appearances (>= 9/10 unclicked)
MAX_PURE_ENGLISH_STREAK = 2  # K = 3: after 2 consecutive replies with 0 Russian, nudge 1 word


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso(val: str | None) -> datetime | None:
    if not val:
        return None
    dt = datetime.fromisoformat(val)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _part_of_day(hour: int) -> str:
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 22:
        return "evening"
    return "late night"


def _format_time_context(now_local: datetime) -> str:
    return f"Local time: {now_local.strftime('%A, %H:%M')} ({_part_of_day(now_local.hour)})"


def _format_gap_context(last_dt: datetime | None, now_local: datetime) -> str:
    if last_dt is None:
        return "Last message: first message in this chat"
    now_utc = now_local.astimezone(timezone.utc) if now_local.tzinfo else now_local.replace(tzinfo=timezone.utc)
    secs = max(0.0, (now_utc - last_dt).total_seconds())
    if secs < 120:
        return "Last message: just now"
    if secs < 3600:
        return f"Last message: {int(secs // 60)} min ago"
    if secs < 86400:
        return f"Last message: {int(secs // 3600)} hr ago"
    return f"Last message: {int(secs // 86400)} days ago"


def _format_silence_note(
    last_user_dt: datetime | None,
    now_local: datetime,
    is_proactive: bool = False,
) -> str:
    if last_user_dt is None:
        return ""
    now_utc = now_local.astimezone(timezone.utc) if now_local.tzinfo else now_local.replace(tzinfo=timezone.utc)
    hours = (now_utc - last_user_dt).total_seconds() / 3600.0
    if hours < SILENCE_THRESHOLD_HOURS:
        return ""
    days = max(2, int(hours // 24))
    if is_proactive:
        return f"Silence note: Hambam hasn't replied in {days} days — briefly check in or react in character (don't lecture)."
    return f"Silence note: Hambam is finally replying after {days} days of silence — briefly notice it in character before answering (don't lecture)."


_TIME_GREETING_HOURS: dict[str, tuple[int, ...]] = {
    "good morning": tuple(range(5, 12)),
    "good afternoon": tuple(range(12, 17)),
    "good evening": tuple(range(17, 22)),
    "good night": (21, 22, 23, 0, 1, 2, 3, 4),
}
_GREETING_WORDS = frozenset({"hi", "hey", "hello", "bye", "goodbye", "good morning", "good afternoon", "good evening", "good night"})


def filter_hints_for_context(
    aliases: list[str],
    hour: int,
    ongoing_thread: bool,
) -> list[str]:
    """Drop mismatched time greetings and skip greeting hints mid-conversation."""
    out: list[str] = []
    for a in aliases:
        low = a.strip().lower()
        if ongoing_thread and low in _GREETING_WORDS:
            continue
        allowed = _TIME_GREETING_HOURS.get(low)
        if allowed is not None and hour not in allowed:
            continue
        out.append(a)
    return out


class PinglingEngine:
    def __init__(
        self,
        db_path: Path = DEFAULT_DB_PATH,
        pack_dir: Path = DEFAULT_PACK_DIR,
        user_id: str = "default",
        rng_seed: int | None = None,
        llm_client: LocalLLMClient | None = None,
        mastery_window: int = MASTERY_WINDOW,
        mastery_threshold: float = MASTERY_THRESHOLD,
    ) -> None:
        self.user_id = user_id
        self.pack_dir = Path(pack_dir)
        self.db = PinglingDB(db_path)
        self.manifest = self.db.sync_pack(self.pack_dir, user_id=self.user_id)
        self._first_b1, self._last_b2 = self.db.get_b1_b2_bounds()
        self._rng = random.Random(rng_seed)
        self._injected_llm = llm_client
        self.mastery_window = mastery_window
        self.mastery_threshold = mastery_threshold
        self._llm_lock = threading.Lock()

    def _get_llm(self) -> LocalLLMClient:
        if self._injected_llm is not None:
            return self._injected_llm
        settings: AppSettings = self.db.get_user_profile(self.user_id)["settings"]
        return LocalLLMClient(settings)

    def _candidate_items_for_level(self, active_level_id: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Return (active_level_unmastered_and_all, mastered_refreshers_from_previous_levels)."""
        with self.db.transaction() as conn:
            # Active level pool: ALL items from current sublevel (prioritizing unmastered first)
            active_rows = conn.execute(
                """
                SELECT i.*, COALESCE(m.exposures, 0) AS m_exposures, m.mastered_at AS m_mastered_at
                FROM items i
                LEFT JOIN item_mastery m ON m.item_id = i.item_id AND m.user_id = ?
                WHERE i.level_id = ?
                ORDER BY (m.mastered_at IS NOT NULL) ASC, COALESCE(m.exposures, 0) ASC
                """,
                (self.user_id, active_level_id),
            ).fetchall()
            active_items = [dict(r) for r in active_rows]

            ref_rows = conn.execute(
                """
                SELECT i.*, m.last_seen_at AS m_last_seen
                FROM items i
                JOIN item_mastery m ON m.item_id = i.item_id AND m.user_id = ?
                WHERE i.level_id < ? AND m.mastered_at IS NOT NULL
                ORDER BY m.last_seen_at ASC
                LIMIT 20
                """,
                (self.user_id, active_level_id),
            ).fetchall()
            ref_items = [dict(r) for r in ref_rows]
            return active_items, ref_items

    def _same_band_fallback_items(self, active_level_id: int, cefr_band: str) -> list[dict[str, Any]]:
        """Return other items from the same CEFR band for zero-hit passive fallback."""
        with self.db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT i.* FROM items i
                JOIN sublevels s ON s.level_id = i.level_id
                WHERE s.cefr_band = ? AND i.level_id != ?
                """,
                (cefr_band, active_level_id),
            ).fetchall()
            return [dict(r) for r in rows]

    def _consecutive_empty_persona_replies(self, persona_id: str) -> int:
        """Count trailing persona messages in this chat that had 0 injected Russian words."""
        msgs = self.db.get_messages(persona_id, limit=12)
        count = 0
        for m in reversed(msgs):
            if m["sender"] != "persona":
                continue
            if m.get("injected_items"):
                break
            count += 1
        return count

    def _pick_hint_words(
        self,
        active_items: list[dict[str, Any]],
        count: int = 3,
        now_hour: int | None = None,
        ongoing_thread: bool = False,
    ) -> list[str]:
        """Pick 2-3 context-appropriate English words/phrases as optional hints."""
        unmastered = [it for it in active_items if not it.get("m_mastered_at")]
        pool = unmastered if unmastered else active_items
        if not pool:
            return []
        hour = now_hour if now_hour is not None else datetime.now().hour
        sample = pool[: min(len(pool), count * 5)]
        self._rng.shuffle(sample)
        hints: list[str] = []
        for it in sample:
            aliases = filter_hints_for_context(
                extract_english_aliases(str(it["english"])),
                hour=hour,
                ongoing_thread=ongoing_thread,
            )
            if aliases:
                hints.append(aliases[0])
            if len(hints) >= count:
                break
        return hints

    def _finalize_pending_events(self, persona_id: str, now_iso: str) -> list[str]:
        """Commit clicked/unclicked reading events ONLY after Hambam sends a reply."""
        affected_item_ids: set[str] = set()
        with self.db.transaction() as conn:
            pending_msgs = conn.execute(
                """
                SELECT message_id, injected_items, clicked_items
                FROM messages
                WHERE persona_id = ? AND sender = 'persona' AND events_finalized = 0
                """,
                (persona_id,),
            ).fetchall()
            for row in pending_msgs:
                msg_id = str(row["message_id"])
                injected = json.loads(row["injected_items"] or "[]")
                clicked_set = set(json.loads(row["clicked_items"] or "[]"))
                for iid in injected:
                    was_clicked = 1 if iid in clicked_set else 0
                    conn.execute(
                        """
                        INSERT INTO item_events (event_id, user_id, item_id, message_id, clicked, created_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (uuid.uuid4().hex, self.user_id, iid, msg_id, was_clicked, now_iso),
                    )
                    affected_item_ids.add(iid)
                conn.execute(
                    "UPDATE messages SET events_finalized = 1 WHERE message_id = ?",
                    (msg_id,),
                )
        if affected_item_ids:
            self._recompute_item_mastery(sorted(affected_item_ids), now_iso)
        return sorted(affected_item_ids)

    def _recompute_item_mastery(self, item_ids: list[str], now_iso: str) -> None:
        """Apply exact W=10 rolling window: mastered iff len(window)>=W and no_click/W > 0.80."""
        with self.db.transaction() as conn:
            for iid in item_ids:
                ev_rows = conn.execute(
                    """
                    SELECT clicked FROM item_events
                    WHERE user_id = ? AND item_id = ?
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ?
                    """,
                    (self.user_id, iid, self.mastery_window),
                ).fetchall()
                if not ev_rows:
                    continue
                n = len(ev_rows)
                no_clicks = sum(1 for r in ev_rows if int(r["clicked"]) == 0)
                clicks = n - no_clicks
                rate = no_clicks / n
                is_mastered = n >= self.mastery_window and rate > self.mastery_threshold

                existing = conn.execute(
                    "SELECT mastered_at FROM item_mastery WHERE user_id = ? AND item_id = ?",
                    (self.user_id, iid),
                ).fetchone()
                prev_mastered = existing["mastered_at"] if existing else None
                new_mastered = prev_mastered or (now_iso if is_mastered else None)
                newly_mastered = prev_mastered is None and new_mastered is not None

                conn.execute(
                    """
                    INSERT INTO item_mastery (user_id, item_id, score, exposures, asked_meaning, unassisted_hits, last_seen_at, mastered_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(user_id, item_id) DO UPDATE SET
                        score = excluded.score,
                        asked_meaning = item_mastery.asked_meaning + excluded.asked_meaning,
                        unassisted_hits = excluded.unassisted_hits,
                        last_seen_at = excluded.last_seen_at,
                        mastered_at = excluded.mastered_at
                    """,
                    (self.user_id, iid, round(rate, 4), n, clicks, no_clicks, now_iso, new_mastered),
                )
                if newly_mastered:
                    log_event(
                        "word_mastered",
                        item_id=iid,
                        window_size=n,
                        clean_reads=no_clicks,
                    )

    def _record_exposures(self, item_ids: list[str], now_iso: str) -> None:
        if not item_ids:
            return
        with self.db.transaction() as conn:
            for iid in item_ids:
                conn.execute(
                    """
                    INSERT INTO item_mastery (user_id, item_id, score, exposures, asked_meaning, unassisted_hits, last_seen_at)
                    VALUES (?, ?, 0.0, 1, 0, 0, ?)
                    ON CONFLICT(user_id, item_id) DO UPDATE SET
                        exposures = exposures + 1,
                        last_seen_at = excluded.last_seen_at
                    """,
                    (self.user_id, iid, now_iso),
                )

    def _maybe_advance_sublevel(self, persona_id: str, now_iso: str) -> dict[str, Any] | None:
        """Advance silently when ALL (100%) words in the current sublevel are mastered."""
        profile = self.db.get_user_profile(self.user_id)
        cur_lid = int(profile["current_level_id"])
        total_levels = int(self.manifest.get("total_sublevels", 1))
        if cur_lid >= total_levels:
            return None

        with self.db.transaction() as conn:
            total_in_lvl = int(
                conn.execute("SELECT COUNT(*) AS c FROM items WHERE level_id = ?", (cur_lid,)).fetchone()["c"]
            )
            if total_in_lvl == 0:
                return None
            mastered_in_lvl = int(
                conn.execute(
                    """
                    SELECT COUNT(*) AS c
                    FROM item_mastery m
                    JOIN items i ON i.item_id = m.item_id
                    WHERE m.user_id = ? AND i.level_id = ? AND m.mastered_at IS NOT NULL
                    """,
                    (self.user_id, cur_lid),
                ).fetchone()["c"]
            )
            if mastered_in_lvl < total_in_lvl:
                return None

            new_lid = cur_lid + 1
            conn.execute(
                "UPDATE user_profile SET current_level_id = ? WHERE user_id = ?",
                (new_lid, self.user_id),
            )
            new_lvl = dict(conn.execute("SELECT * FROM sublevels WHERE level_id = ?", (new_lid,)).fetchone())
            event_text = f"Surprise! You reached {new_lvl['title']}."
            conn.execute(
                """
                INSERT INTO messages (message_id, persona_id, sender, text, tokens_json, injected_items, clicked_items, events_finalized, is_proactive, is_read, created_at)
                VALUES (?, ?, 'system_event', ?, '[]', '[]', '[]', 1, 0, 1, ?)
                """,
                (uuid.uuid4().hex, persona_id, event_text, now_iso),
            )
            # Also drop an official milestone ping in the Pingling bot chat if it exists
            bot_exists = conn.execute("SELECT 1 FROM personas WHERE persona_id = ?", (BOT_PERSONA_ID,)).fetchone()
            if bot_exists and persona_id != BOT_PERSONA_ID:
                bot_msg = f"Milestone reached · {new_lvl['cefr_band']}\nYou naturally unlocked {new_lvl['title']}! Keep talking—no rush."
                conn.execute(
                    """
                    INSERT INTO messages (message_id, persona_id, sender, text, tokens_json, injected_items, clicked_items, events_finalized, is_proactive, is_read, created_at)
                    VALUES (?, ?, 'persona', ?, '[]', '[]', '[]', 1, 1, 0, ?)
                    """,
                    (uuid.uuid4().hex, BOT_PERSONA_ID, bot_msg, now_iso),
                )
            log_event(
                "level_up",
                from_level=cur_lid,
                to_level=new_lid,
                cefr_band=new_lvl["cefr_band"],
                persona_id=persona_id,
            )
            return {"level_id": new_lid, "cefr_band": new_lvl["cefr_band"], "title": new_lvl["title"], "event_text": event_text}

    def _save_message(
        self,
        persona_id: str,
        sender: str,
        text: str,
        tokens: list[dict[str, Any]] | None = None,
        injected_items: list[str] | None = None,
        is_proactive: bool = False,
        is_read: bool = True,
        events_finalized: bool = False,
        created_at: str | None = None,
    ) -> dict[str, Any]:
        msg_id = uuid.uuid4().hex
        ts = created_at or _utc_now().isoformat()
        toks = tokens or []
        inj = injected_items or []
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO messages (
                    message_id, persona_id, sender, text, tokens_json,
                    injected_items, clicked_items, events_finalized,
                    is_proactive, is_read, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, '[]', ?, ?, ?, ?)
                """,
                (
                    msg_id, persona_id, sender, text,
                    json.dumps(toks, ensure_ascii=False),
                    json.dumps(inj),
                    1 if events_finalized else 0,
                    1 if is_proactive else 0,
                    1 if is_read else 0,
                    ts,
                ),
            )
        return {
            "message_id": msg_id,
            "persona_id": persona_id,
            "sender": sender,
            "text": text,
            "tokens": toks,
            "injected_items": inj,
            "clicked_items": [],
            "events_finalized": events_finalized,
            "is_proactive": is_proactive,
            "is_read": is_read,
            "read_at": None,
            "created_at": ts,
        }

    def _render_preview(self, text: str, tokens: list[dict[str, Any]]) -> str:
        if not tokens:
            return text
        return "".join(t["text"] if t["type"] == "text" else t["display"] for t in tokens)

    def _maybe_extract_memory(self, persona: dict[str, Any], history: list[dict[str, Any]]) -> None:
        user_turns = sum(1 for m in history if m["sender"] == "user")
        if user_turns == 0 or user_turns % 4 != 0:
            return
        t0 = time.perf_counter()
        try:
            existing = self.db.get_persona_memory(persona["persona_id"], limit=20)
            new_facts = self._get_llm().extract_memory(persona, history, existing)
            self.db.add_persona_memory_facts(persona["persona_id"], new_facts)
            log_event(
                "memory_extract",
                persona_id=persona["persona_id"],
                facts_added=len(new_facts),
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 1),
            )
        except Exception as exc:
            log_event(
                "memory_extract",
                level="ERROR",
                persona_id=persona["persona_id"],
                facts_added=0,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                error=type(exc).__name__,
                detail=str(exc)[:240],
            )

    def get_app_state(self) -> dict[str, Any]:
        profile = self.db.get_user_profile(self.user_id)
        sublevel = self.db.get_sublevel(int(profile["current_level_id"]))
        personas = self.db.list_personas()
        active_jobs = self.db.get_active_reply_jobs()
        now_iso = _utc_now().isoformat()

        # Advance read_at ticks for any persona whose scheduled read_at has passed
        for pid, job in active_jobs.items():
            if job.get("read_at") and str(job["read_at"]) <= now_iso:
                self.db.mark_user_messages_read_before(pid, now_iso)

        chats: list[dict[str, Any]] = []
        with self.db.transaction() as conn:
            for p in personas:
                p = resolve_persona_for_user(p, profile["bio"], DEFAULT_AVATARS_DIR)
                pid = p["persona_id"]
                last_row = conn.execute(
                    """
                    SELECT text, tokens_json, sender, created_at FROM messages
                    WHERE persona_id = ?
                    ORDER BY created_at DESC, rowid DESC LIMIT 1
                    """,
                    (pid,),
                ).fetchone()
                unread_count = int(
                    conn.execute(
                        "SELECT COUNT(*) AS c FROM messages WHERE persona_id = ? AND is_read = 0 AND sender = 'persona'",
                        (pid,),
                    ).fetchone()["c"]
                )
                preview = ""
                if last_row:
                    toks = json.loads(last_row["tokens_json"] or "[]")
                    preview = self._render_preview(str(last_row["text"]), toks)
                job = active_jobs.get(pid)
                job_state = None
                if job is not None:
                    if job.get("status") == "running" or (job.get("typing_at") and str(job["typing_at"]) <= now_iso):
                        job_state = "typing"
                    else:
                        job_state = "queued"
                chats.append(
                    {
                        "persona_id": pid,
                        "name": p["name"],
                        "name_en": p["name_en"],
                        "role": p["role"],
                        "age": p["age"],
                        "gender": p["gender"],
                        "register": p["register"],
                        "pronoun": p["pronoun"],
                        "avatar_color": p["avatar_color"],
                        "avatar_initials": p["avatar_initials"],
                        "avatar_url": p.get("avatar_url"),
                        "last_message": preview,
                        "last_sender": last_row["sender"] if last_row else None,
                        "last_time": last_row["created_at"] if last_row else None,
                        "unread_count": unread_count,
                        "job_state": job_state,
                    }
                )

        cyr_prob = cyrillic_probability_for_level(
            sublevel["cefr_band"], int(sublevel["level_id"]), self._first_b1, self._last_b2
        )
        return {
            "user": profile["bio"],
            "level": {
                "cefr_band": sublevel["cefr_band"],
                "title": sublevel["title"],
                "cyrillic_ratio": cyr_prob,
            },
            "words_learned": self.db.total_mastered_words(self.user_id),
            "chats": chats,
            "settings": profile["settings"].model_dump(),
        }

    def get_chat_messages(self, persona_id: str) -> dict[str, Any]:
        profile = self.db.get_user_profile(self.user_id)
        persona = resolve_persona_for_user(self.db.get_persona(persona_id), profile["bio"], DEFAULT_AVATARS_DIR)
        self.db.mark_persona_read(persona_id)
        now_iso = _utc_now().isoformat()
        active_jobs = self.db.get_active_reply_jobs()
        job = active_jobs.get(persona_id)
        job_state = None
        if job is not None:
            if job.get("read_at") and str(job["read_at"]) <= now_iso:
                self.db.mark_user_messages_read_before(persona_id, now_iso)
            if job.get("status") == "running" or (job.get("typing_at") and str(job["typing_at"]) <= now_iso):
                job_state = "typing"
            else:
                job_state = "queued"
        messages = self.db.get_messages(persona_id, limit=80)
        return {
            "persona": {
                "persona_id": persona["persona_id"],
                "name": persona["name"],
                "name_en": persona["name_en"],
                "role": persona["role"],
                "age": persona["age"],
                "gender": persona["gender"],
                "register": persona["register"],
                "pronoun": persona["pronoun"],
                "avatar_color": persona["avatar_color"],
                "avatar_initials": persona["avatar_initials"],
                "avatar_url": persona.get("avatar_url"),
            },
            "job_state": job_state,
            "messages": messages,
        }

    def record_word_click(self, message_id: str, item_id: str) -> dict[str, Any]:
        res = self.db.record_word_click(message_id, item_id)
        if res.get("is_new"):
            log_event("word_click", message_id=message_id, item_id=item_id)
        # Recompute mastery immediately if that message was already finalized
        self._recompute_item_mastery([item_id], _utc_now().isoformat())
        return res

    def _generate_persona_reply(self, persona_id: str, now_iso: str, now_local: datetime) -> tuple[dict[str, Any], dict[str, Any] | None]:
        """Generate, weave, persist, and log a persona reply (expects caller to hold _llm_lock)."""
        profile = self.db.get_user_profile(self.user_id)
        persona = resolve_persona_for_user(self.db.get_persona(persona_id), profile["bio"], DEFAULT_AVATARS_DIR)
        prev_history = self.db.get_messages(persona_id, limit=16)
        last_prev = next((m for m in reversed(prev_history) if m["sender"] in ("persona", "user")), None)
        last_dt = _parse_iso(last_prev["created_at"]) if last_prev else None
        last_user_prev = next((m for m in reversed(prev_history) if m["sender"] == "user"), None)
        last_user_dt = _parse_iso(last_user_prev["created_at"]) if last_user_prev else None
        # For silence check, ignore the message just sent if another older user msg exists
        user_msgs = [m for m in prev_history if m["sender"] == "user"]
        prior_user_dt = _parse_iso(user_msgs[-2]["created_at"]) if len(user_msgs) >= 2 else None
        silence_note = _format_silence_note(prior_user_dt if prior_user_dt else last_user_dt, now_local, is_proactive=False)
        ongoing_thread = bool(
            last_dt and (now_local.astimezone(timezone.utc) - last_dt).total_seconds() < 1800
            and any(m["sender"] == "persona" for m in prev_history)
        )

        # Finalize reading events for earlier persona messages now that Hambam replied
        self._finalize_pending_events(persona_id, now_iso)

        # Check surprise sublevel advancement (100% of sublevel words mastered via W=10 > 0.80)
        level_up_event = self._maybe_advance_sublevel(persona_id, now_iso)
        profile = self.db.get_user_profile(self.user_id)
        active_level_id = int(profile["current_level_id"])
        sublevel = self.db.get_sublevel(active_level_id)

        active_items, ref_items = self._candidate_items_for_level(active_level_id)
        hint_words = self._pick_hint_words(
            active_items,
            count=3,
            now_hour=now_local.hour,
            ongoing_thread=ongoing_thread,
        )
        memory_facts = self.db.get_persona_memory(persona_id, limit=12)
        history_now = self.db.get_messages(persona_id, limit=16)
        require_one = self._consecutive_empty_persona_replies(persona_id) >= MAX_PURE_ENGLISH_STREAK

        llm = self._get_llm()
        english_reply = llm.persona_reply_english(
            persona=persona,
            user_bio=profile["bio"],
            memory_facts=memory_facts,
            history=history_now,
            hint_english_words=hint_words,
            time_context=_format_time_context(now_local),
            gap_context=_format_gap_context(last_dt, now_local),
            silence_note=silence_note,
            ask_user_to_ask=(self._rng.random() < 0.25),
            require_one_hint=require_one,
        )
        llm_meta = dict(getattr(llm, "last_call_meta", {}) or {})

        cyr_prob = cyrillic_probability_for_level(
            sublevel["cefr_band"], active_level_id, self._first_b1, self._last_b2
        )
        tokens, injected_ids = weave_russian_tokens(
            english_text=english_reply,
            candidate_items=active_items + ref_items,
            cyrillic_prob=cyr_prob,
            max_replacements=5,
            rng=self._rng,
        )
        used_band_fallback = False
        if not injected_ids:
            band_items = self._same_band_fallback_items(active_level_id, sublevel["cefr_band"])
            if band_items:
                tokens, injected_ids = weave_russian_tokens(
                    english_text=english_reply,
                    candidate_items=band_items,
                    cyrillic_prob=cyr_prob,
                    max_replacements=2,
                    rng=self._rng,
                )
                used_band_fallback = bool(injected_ids)

        log_event(
            "llm_reply",
            persona_id=persona_id,
            model=llm_meta.get("model"),
            latency_ms=llm_meta.get("latency_ms"),
            had_think=llm_meta.get("had_think", False),
            unclosed_think=llm_meta.get("unclosed_think", False),
            raw_len=llm_meta.get("raw_len", 0),
            clean_len=llm_meta.get("clean_len", 0),
            hints_count=len(hint_words),
            require_one_hint=require_one,
            injected_count=len(injected_ids),
            band_fallback=used_band_fallback,
            cyrillic_ratio=cyr_prob,
            level_id=active_level_id,
        )

        reply_msg = self._save_message(
            persona_id=persona_id,
            sender="persona",
            text=english_reply,
            tokens=tokens,
            injected_items=injected_ids,
            is_proactive=False,
            is_read=False,
            events_finalized=(len(injected_ids) == 0),
        )
        self._record_exposures(injected_ids, reply_msg["created_at"])
        self._maybe_extract_memory(persona, self.db.get_messages(persona_id, limit=16))
        return reply_msg, level_up_event

    def enqueue_or_send_message(
        self,
        persona_id: str,
        user_text: str,
        now_local: datetime | None = None,
    ) -> dict[str, Any]:
        """Queue a realistic paced reply when realistic_pace=True, else reply synchronously."""
        profile = self.db.get_user_profile(self.user_id)
        settings: AppSettings = profile["settings"]
        if persona_id == BOT_PERSONA_ID or not settings.realistic_pace:
            return self.send_message(persona_id, user_text)

        now = now_local or datetime.now().astimezone()
        now_iso = now.astimezone(timezone.utc).isoformat()
        persona = resolve_persona_for_user(self.db.get_persona(persona_id), profile["bio"], DEFAULT_AVATARS_DIR)
        user_msg = self._save_message(
            persona_id, "user", user_text.strip(),
            events_finalized=True, created_at=now_iso,
        )
        sched = compute_reply_schedule(persona, user_text, now)
        job = self.db.enqueue_reply_job(
            persona_id=persona_id,
            read_at=sched["read_at"],
            typing_at=sched["typing_at"],
            reply_at=sched["reply_at"],
        )
        log_event(
            "reply_queued",
            persona_id=persona_id,
            in_window=sched["in_window"],
            reply_at=sched["reply_at"],
        )
        return {
            "user_message": user_msg,
            "reply": None,
            "queued": True,
            "job": job,
            "level_up": None,
            "state": self.get_app_state(),
        }

    def process_due_reply_jobs(self, now_utc: datetime | None = None) -> dict[str, Any] | None:
        """Process at most one due reply job using the single serialized LLM lock."""
        now = now_utc or _utc_now()
        now_iso = now.isoformat()
        if not self._llm_lock.acquire(blocking=False):
            return None
        job = None
        try:
            job = self.db.claim_due_reply_job(now_iso)
            if job is None:
                return None
            pid = str(job["persona_id"])
            self.db.mark_user_messages_read_before(pid, now_iso)
            reply_msg, level_up_event = self._generate_persona_reply(pid, now_iso, now.astimezone())
            self.db.finish_reply_job(str(job["job_id"]), status="done")
            return {"job_id": job["job_id"], "persona_id": pid, "reply": reply_msg, "level_up": level_up_event}
        except Exception as exc:
            if job is not None:
                self.db.finish_reply_job(str(job["job_id"]), status="failed", error=type(exc).__name__)
                log_event(
                    "reply_job_error",
                    level="ERROR",
                    persona_id=str(job["persona_id"]),
                    error=type(exc).__name__,
                    detail=str(exc)[:240],
                )
            return None
        finally:
            self._llm_lock.release()

    def send_message(self, persona_id: str, user_text: str) -> dict[str, Any]:
        now_iso = _utc_now().isoformat()
        profile = self.db.get_user_profile(self.user_id)
        persona = resolve_persona_for_user(self.db.get_persona(persona_id), profile["bio"], DEFAULT_AVATARS_DIR)

        # Deterministic official Pingling bot: instant reply, zero LLM latency
        if persona_id == BOT_PERSONA_ID:
            user_msg = self._save_message(
                persona_id, "user", user_text.strip(),
                events_finalized=True, created_at=now_iso,
            )
            bot_text = handle_bot_command(self.db, self.user_id, user_text, pack_dir=self.pack_dir)
            reply_msg = self._save_message(
                persona_id=persona_id,
                sender="persona",
                text=bot_text,
                events_finalized=True,
                is_proactive=False,
                is_read=True,
            )
            return {
                "user_message": user_msg,
                "reply": reply_msg,
                "queued": False,
                "level_up": None,
                "state": self.get_app_state(),
            }

        now_local = datetime.now().astimezone()
        user_msg = self._save_message(
            persona_id, "user", user_text.strip(),
            events_finalized=True, created_at=now_iso,
        )
        self.db.mark_user_messages_read_before(persona_id, now_iso)
        with self._llm_lock:
            reply_msg, level_up_event = self._generate_persona_reply(persona_id, now_iso, now_local)
        self.db.mark_persona_read(persona_id)
        user_msg["read_at"] = now_iso
        reply_msg["is_read"] = True
        return {
            "user_message": user_msg,
            "reply": reply_msg,
            "queued": False,
            "level_up": level_up_event,
            "state": self.get_app_state(),
        }

    def clear_chat(self, persona_id: str) -> None:
        self.db.get_persona(persona_id)
        self.db.cancel_persona_jobs(persona_id)
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM messages WHERE persona_id = ?", (persona_id,))

    def check_proactive(
        self,
        now_local: datetime | None = None,
        force_persona_id: str | None = None,
    ) -> list[dict[str, Any]]:
        profile = self.db.get_user_profile(self.user_id)
        if not profile["settings"].proactive_enabled and force_persona_id is None:
            return []

        now = now_local or datetime.now().astimezone()
        active_level_id = int(profile["current_level_id"])
        sublevel = self.db.get_sublevel(active_level_id)
        cyr_prob = cyrillic_probability_for_level(
            sublevel["cefr_band"], active_level_id, self._first_b1, self._last_b2
        )
        generated: list[dict[str, Any]] = []

        muted = set(profile["settings"].muted_personas)
        for persona in self.db.list_personas():
            persona = resolve_persona_for_user(persona, profile["bio"], DEFAULT_AVATARS_DIR)
            pid = persona["persona_id"]
            if force_persona_id is not None and pid != force_persona_id:
                continue
            if force_persona_id is None and pid in muted:
                continue

            # Deterministic weekly report & holiday celebrations for the official Pingling bot
            if pid == BOT_PERSONA_ID:
                today_iso = now.strftime("%Y-%m-%d")
                holiday = get_todays_holiday(self.pack_dir, today=now.date())
                if holiday is not None and force_persona_id is None:
                    with self.db.transaction() as conn:
                        already = conn.execute(
                            """
                            SELECT 1 FROM messages
                            WHERE persona_id = ? AND is_proactive = 1
                              AND substr(created_at, 1, 10) = ?
                              AND text LIKE ?
                            LIMIT 1
                            """,
                            (BOT_PERSONA_ID, today_iso, f"%{holiday['name_en']}%"),
                        ).fetchone()
                    if already is None:
                        hmsg = self._save_message(
                            persona_id=BOT_PERSONA_ID,
                            sender="persona",
                            text=format_holiday_greeting(holiday),
                            is_proactive=True,
                            is_read=False,
                            events_finalized=True,
                            created_at=now.astimezone(timezone.utc).isoformat(),
                        )
                        generated.append(hmsg)
                        log_event(
                            "proactive_sent",
                            persona_id=BOT_PERSONA_ID,
                            kind="holiday",
                            injected_count=0,
                        )

                with self.db.transaction() as conn:
                    last_pro = conn.execute(
                        """
                        SELECT created_at FROM messages
                        WHERE persona_id = ? AND is_proactive = 1 AND text LIKE 'Weekly Report%'
                        ORDER BY created_at DESC LIMIT 1
                        """,
                        (BOT_PERSONA_ID,),
                    ).fetchone()
                    has_any_user_msgs = int(
                        conn.execute(
                            "SELECT COUNT(*) AS c FROM messages WHERE sender = 'user' AND persona_id != ?",
                            (BOT_PERSONA_ID,),
                        ).fetchone()["c"]
                    ) > 0
                if force_persona_id is None:
                    if not has_any_user_msgs:
                        continue
                    if last_pro is not None:
                        last_pro_dt = _parse_iso(last_pro["created_at"])
                        now_utc = now.astimezone(timezone.utc) if now.tzinfo else now.replace(tzinfo=timezone.utc)
                        if last_pro_dt and (now_utc - last_pro_dt).total_seconds() < 7 * 86400:
                            continue
                report_text = format_weekly_report(self.db, self.user_id, now=now)
                msg = self._save_message(
                    persona_id=BOT_PERSONA_ID,
                    sender="persona",
                    text=report_text,
                    is_proactive=True,
                    is_read=False,
                    events_finalized=True,
                )
                generated.append(msg)
                log_event(
                    "proactive_sent",
                    persona_id=BOT_PERSONA_ID,
                    kind="weekly",
                    injected_count=0,
                )
                continue

            with self.db.transaction() as conn:
                last_row = conn.execute(
                    "SELECT created_at FROM messages WHERE persona_id = ? ORDER BY created_at DESC LIMIT 1",
                    (pid,),
                ).fetchone()
                last_user_row = conn.execute(
                    "SELECT created_at FROM messages WHERE persona_id = ? AND sender = 'user' ORDER BY created_at DESC LIMIT 1",
                    (pid,),
                ).fetchone()
                unread_pro = int(
                    conn.execute(
                        "SELECT COUNT(*) AS c FROM messages WHERE persona_id = ? AND is_proactive = 1 AND is_read = 0",
                        (pid,),
                    ).fetchone()["c"]
                )
            last_dt = _parse_iso(last_row["created_at"]) if last_row else None
            last_user_dt = _parse_iso(last_user_row["created_at"]) if last_user_row else None
            silence_due = is_silence_checkin_due(
                persona=persona,
                now_local=now,
                last_message_at=last_dt,
                last_user_message_at=last_user_dt,
                unread_proactive_count=unread_pro,
            )

            if force_persona_id is None and not should_persona_initiate(
                persona=persona,
                now_local=now,
                last_message_at=last_dt,
                unread_proactive_count=unread_pro,
                rng=self._rng,
                last_user_message_at=last_user_dt,
            ):
                continue

            active_items, ref_items = self._candidate_items_for_level(active_level_id)
            hint_words = self._pick_hint_words(
                active_items, count=2, now_hour=now.hour, ongoing_thread=False
            )
            memory_facts = self.db.get_persona_memory(pid, limit=12)
            history = self.db.get_messages(pid, limit=10)
            pro_silence_note = _format_silence_note(last_user_dt, now, is_proactive=True)

            if not self._llm_lock.acquire(blocking=False):
                continue
            try:
                english_text = self._get_llm().persona_reply_english(
                    persona=persona,
                    user_bio=profile["bio"],
                    memory_facts=memory_facts,
                    history=history,
                    hint_english_words=hint_words,
                    time_context=_format_time_context(now),
                    gap_context=_format_gap_context(last_dt, now),
                    silence_note=pro_silence_note,
                    is_proactive=True,
                )
            except LLMUnavailableError as exc:
                log_event(
                    "proactive_error",
                    level="ERROR",
                    persona_id=pid,
                    error=type(exc).__name__,
                    detail=str(exc)[:240],
                )
                continue
            finally:
                self._llm_lock.release()

            tokens, injected_ids = weave_russian_tokens(
                english_text=english_text,
                candidate_items=active_items + ref_items,
                cyrillic_prob=cyr_prob,
                max_replacements=4,
                rng=self._rng,
            )
            msg = self._save_message(
                persona_id=pid,
                sender="persona",
                text=english_text,
                tokens=tokens,
                injected_items=injected_ids,
                is_proactive=True,
                is_read=False,
                events_finalized=(len(injected_ids) == 0),
            )
            self._record_exposures(injected_ids, msg["created_at"])
            log_event(
                "proactive_sent",
                persona_id=pid,
                kind="chat",
                injected_count=len(injected_ids),
                silence_checkin=silence_due,
            )
            generated.append(msg)

        return generated

    def get_settings(self) -> AppSettings:
        return self.db.get_user_profile(self.user_id)["settings"]

    def update_settings(self, settings: AppSettings) -> AppSettings:
        return self.db.update_settings(settings, user_id=self.user_id)

    def test_llm(self, base_url: str | None = None, api_key: str | None = None) -> LLMProbeResult:
        cur = self.get_settings()
        return probe_endpoint(
            base_url=base_url or cur.llm_base_url,
            api_key=api_key if api_key is not None else cur.llm_api_key,
            timeout=2.5,
        )
