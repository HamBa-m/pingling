"""SQLite persistence layer for Pingling v0.3.0 (Diglot Weave + W=10 rolling window)."""
from __future__ import annotations

import json
import re
import sqlite3
import uuid
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from pingling.models import AppSettings

_CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]")
_WORD_RE = re.compile(r"[a-zA-Z0-9']+")
# Short transliterations that collide with everyday English words
_AMBIGUOUS_TRANSLIT = frozenset({
    "a", "i", "v", "k", "s", "o", "u", "no", "to", "on", "my", "do", "so",
    "in", "is", "it", "or", "as", "at", "be", "by", "he", "me", "we", "up",
    "go", "an", "am", "of", "net", "bar", "cat", "son", "tam", "dom", "rok",
    "mir", "dar", "sad", "ton", "rot", "kot", "bit", "mat", "var", "got",
    "god", "ves", "let", "ten", "sam", "tut", "kak", "vot",
})

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS user_profile (
    user_id           TEXT PRIMARY KEY,
    name              TEXT NOT NULL,
    bio_json          TEXT NOT NULL,
    current_level_id  INTEGER NOT NULL DEFAULT 1,
    settings_json     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS personas (
    persona_id        TEXT PRIMARY KEY,
    name              TEXT NOT NULL,
    name_en           TEXT NOT NULL,
    gender            TEXT NOT NULL,
    age               INTEGER NOT NULL,
    role              TEXT NOT NULL,
    register          TEXT NOT NULL,
    pronoun           TEXT NOT NULL,
    avatar_color      TEXT NOT NULL,
    avatar_initials   TEXT NOT NULL,
    preferred_topics  TEXT NOT NULL,
    active_windows    TEXT NOT NULL,
    base_init_prob    REAL NOT NULL,
    cooldown_hours    REAL NOT NULL,
    max_unread        INTEGER NOT NULL DEFAULT 2,
    system_prompt     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sublevels (
    level_id          INTEGER PRIMARY KEY,
    cefr_band         TEXT NOT NULL,
    title             TEXT NOT NULL,
    script_mode       TEXT NOT NULL,
    theme_en          TEXT NOT NULL,
    topic             TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS items (
    item_id           TEXT PRIMARY KEY,
    level_id          INTEGER NOT NULL REFERENCES sublevels(level_id),
    target_script     TEXT NOT NULL,
    translit          TEXT NOT NULL,
    english           TEXT NOT NULL,
    pos               TEXT NOT NULL,
    topic             TEXT NOT NULL,
    register_fit      TEXT NOT NULL,
    example_ru        TEXT,
    example_en        TEXT,
    source            TEXT NOT NULL,
    media_ref         TEXT
);

CREATE TABLE IF NOT EXISTS item_mastery (
    user_id           TEXT NOT NULL,
    item_id           TEXT NOT NULL REFERENCES items(item_id),
    score             REAL NOT NULL DEFAULT 0.0,
    exposures         INTEGER NOT NULL DEFAULT 0,
    asked_meaning     INTEGER NOT NULL DEFAULT 0,
    unassisted_hits   INTEGER NOT NULL DEFAULT 0,
    last_seen_at      TEXT,
    mastered_at       TEXT,
    PRIMARY KEY (user_id, item_id)
);

CREATE TABLE IF NOT EXISTS item_events (
    event_id          TEXT PRIMARY KEY,
    user_id           TEXT NOT NULL,
    item_id           TEXT NOT NULL REFERENCES items(item_id),
    message_id        TEXT NOT NULL,
    clicked           INTEGER NOT NULL,
    created_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    message_id        TEXT PRIMARY KEY,
    persona_id        TEXT NOT NULL REFERENCES personas(persona_id),
    sender            TEXT NOT NULL,
    text              TEXT NOT NULL,
    tokens_json       TEXT NOT NULL DEFAULT '[]',
    injected_items    TEXT NOT NULL DEFAULT '[]',
    clicked_items     TEXT NOT NULL DEFAULT '[]',
    events_finalized  INTEGER NOT NULL DEFAULT 0,
    is_proactive      INTEGER NOT NULL DEFAULT 0,
    is_read           INTEGER NOT NULL DEFAULT 1,
    media_ref         TEXT,
    created_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS persona_memory (
    memory_id         TEXT PRIMARY KEY,
    persona_id        TEXT NOT NULL REFERENCES personas(persona_id),
    fact_text         TEXT NOT NULL,
    importance        INTEGER NOT NULL DEFAULT 1,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reply_jobs (
    job_id            TEXT PRIMARY KEY,
    persona_id        TEXT NOT NULL REFERENCES personas(persona_id),
    status            TEXT NOT NULL DEFAULT 'pending',
    read_at           TEXT NOT NULL,
    typing_at         TEXT NOT NULL,
    reply_at          TEXT NOT NULL,
    error             TEXT,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_items_level ON items(level_id);
CREATE INDEX IF NOT EXISTS idx_messages_persona_time ON messages(persona_id, created_at);
CREATE INDEX IF NOT EXISTS idx_memory_persona ON persona_memory(persona_id, updated_at);
CREATE INDEX IF NOT EXISTS idx_events_user_item ON item_events(user_id, item_id, created_at);
CREATE INDEX IF NOT EXISTS idx_reply_jobs_due ON reply_jobs(status, reply_at);
"""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class PinglingDB:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as conn:
            conn.executescript(SCHEMA_SQL)
            # Lightweight forward-migration for existing v0.2 databases
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(messages)").fetchall()}
            if "tokens_json" not in cols:
                conn.execute("ALTER TABLE messages ADD COLUMN tokens_json TEXT NOT NULL DEFAULT '[]'")
            if "clicked_items" not in cols:
                conn.execute("ALTER TABLE messages ADD COLUMN clicked_items TEXT NOT NULL DEFAULT '[]'")
            if "events_finalized" not in cols:
                conn.execute("ALTER TABLE messages ADD COLUMN events_finalized INTEGER NOT NULL DEFAULT 0")
            if "read_at" not in cols:
                conn.execute("ALTER TABLE messages ADD COLUMN read_at TEXT")
            # Backfill read_at on answered historical user messages (idempotent)
            conn.execute(
                """
                UPDATE messages AS u
                SET read_at = (
                    SELECT MIN(p.created_at) FROM messages AS p
                    WHERE p.persona_id = u.persona_id
                      AND p.sender = 'persona'
                      AND p.created_at >= u.created_at
                )
                WHERE u.sender = 'user' AND u.read_at IS NULL
                  AND EXISTS (
                      SELECT 1 FROM messages AS p
                      WHERE p.persona_id = u.persona_id
                        AND p.sender = 'persona'
                        AND p.created_at >= u.created_at
                  )
                """
            )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def sync_pack(self, pack_dir: Path, user_id: str = "default") -> dict[str, Any]:
        pack_dir = Path(pack_dir)
        manifest = json.loads((pack_dir / "manifest.json").read_text(encoding="utf-8"))
        personas = json.loads((pack_dir / "personas.json").read_text(encoding="utf-8"))
        sublevels = json.loads((pack_dir / "sublevels.json").read_text(encoding="utf-8"))
        items = json.loads((pack_dir / "items.json").read_text(encoding="utf-8"))

        with self.transaction() as conn:
            for p in personas:
                conn.execute(
                    """
                    INSERT INTO personas (
                        persona_id, name, name_en, gender, age, role, register,
                        pronoun, avatar_color, avatar_initials, preferred_topics,
                        active_windows, base_init_prob, cooldown_hours, max_unread, system_prompt
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(persona_id) DO UPDATE SET
                        name = excluded.name,
                        name_en = excluded.name_en,
                        gender = excluded.gender,
                        age = excluded.age,
                        role = excluded.role,
                        register = excluded.register,
                        pronoun = excluded.pronoun,
                        avatar_color = excluded.avatar_color,
                        avatar_initials = excluded.avatar_initials,
                        preferred_topics = excluded.preferred_topics,
                        active_windows = excluded.active_windows,
                        base_init_prob = excluded.base_init_prob,
                        cooldown_hours = excluded.cooldown_hours,
                        max_unread = excluded.max_unread,
                        system_prompt = excluded.system_prompt
                    """,
                    (
                        p["persona_id"], p["name"], p["name_en"], p["gender"], int(p["age"]),
                        p["role"], p["register"], p["pronoun"], p["avatar_color"], p["avatar_initials"],
                        json.dumps(p["preferred_topics"], ensure_ascii=False),
                        json.dumps(p["active_windows"], ensure_ascii=False),
                        float(p["base_init_prob"]), float(p["cooldown_hours"]),
                        int(p.get("max_unread_before_pause", 2)),
                        p["system_prompt"],
                    ),
                )

            conn.executemany(
                """
                INSERT INTO sublevels (level_id, cefr_band, title, script_mode, theme_en, topic)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(level_id) DO UPDATE SET
                    cefr_band = excluded.cefr_band,
                    title = excluded.title,
                    script_mode = excluded.script_mode,
                    theme_en = excluded.theme_en,
                    topic = excluded.topic
                """,
                [
                    (int(s["level_id"]), s["cefr_band"], s["title"], s["script_mode"], s["theme_en"], s["topic"])
                    for s in sublevels
                ],
            )

            conn.executemany(
                """
                INSERT INTO items (
                    item_id, level_id, target_script, translit, english,
                    pos, topic, register_fit, example_ru, example_en, source, media_ref
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(item_id) DO UPDATE SET
                    level_id = excluded.level_id,
                    target_script = excluded.target_script,
                    translit = excluded.translit,
                    english = excluded.english,
                    pos = excluded.pos,
                    topic = excluded.topic,
                    register_fit = excluded.register_fit,
                    example_ru = excluded.example_ru,
                    example_en = excluded.example_en,
                    source = excluded.source,
                    media_ref = excluded.media_ref
                """,
                [
                    (
                        it["item_id"], int(it["level_id"]), it["target_script"], it["translit"],
                        it["english"], it["pos"], it["topic"], it["register_fit"],
                        it.get("example_ru"), it.get("example_en"), it["source"], it.get("media_ref"),
                    )
                    for it in items
                ],
            )

            existing_user = conn.execute("SELECT bio_json FROM user_profile WHERE user_id = ?", (user_id,)).fetchone()
            if existing_user is None:
                bio = dict(manifest.get("user_profile_default", {}))
                bio.setdefault("gender", "male")
                bio.setdefault("onboarded", False)
                conn.execute(
                    """
                    INSERT INTO user_profile (user_id, name, bio_json, current_level_id, settings_json)
                    VALUES (?, ?, ?, 1, ?)
                    """,
                    (
                        user_id,
                        str(bio.get("name", "Hambam")),
                        json.dumps(bio, ensure_ascii=False),
                        json.dumps(AppSettings().model_dump(), ensure_ascii=False),
                    ),
                )
            else:
                bio = json.loads(existing_user["bio_json"] or "{}")
                if "onboarded" not in bio:
                    msg_cnt = int(
                        conn.execute("SELECT COUNT(*) AS c FROM messages WHERE sender = 'user'").fetchone()["c"]
                    )
                    # Keep existing populated DBs marked onboarded so returning users aren't interrupted
                    bio["onboarded"] = msg_cnt > 0
                    bio.setdefault("gender", "male")
                    conn.execute(
                        "UPDATE user_profile SET bio_json = ? WHERE user_id = ?",
                        (json.dumps(bio, ensure_ascii=False), user_id),
                    )
        return manifest

    def get_b1_b2_bounds(self) -> tuple[int, int]:
        with self.transaction() as conn:
            row_b1 = conn.execute("SELECT MIN(level_id) AS m FROM sublevels WHERE cefr_band = 'B1'").fetchone()
            row_b2 = conn.execute("SELECT MAX(level_id) AS m FROM sublevels WHERE cefr_band = 'B2'").fetchone()
            first_b1 = int(row_b1["m"]) if row_b1 and row_b1["m"] is not None else 999
            last_b2 = int(row_b2["m"]) if row_b2 and row_b2["m"] is not None else 999
            return first_b1, last_b2

    def get_user_profile(self, user_id: str = "default") -> dict[str, Any]:
        with self.transaction() as conn:
            row = conn.execute("SELECT * FROM user_profile WHERE user_id = ?", (user_id,)).fetchone()
            assert row is not None, f"User {user_id!r} not found"
            d = dict(row)
            d["bio"] = json.loads(d["bio_json"])
            d["settings"] = AppSettings.model_validate(json.loads(d["settings_json"]))
            return d

    def update_settings(self, settings: AppSettings, user_id: str = "default") -> AppSettings:
        with self.transaction() as conn:
            conn.execute(
                "UPDATE user_profile SET settings_json = ? WHERE user_id = ?",
                (json.dumps(settings.model_dump(), ensure_ascii=False), user_id),
            )
        return settings

    def update_user_profile(
        self,
        updates: dict[str, Any],
        user_id: str = "default",
    ) -> dict[str, Any]:
        with self.transaction() as conn:
            row = conn.execute("SELECT name, bio_json FROM user_profile WHERE user_id = ?", (user_id,)).fetchone()
            assert row is not None, f"User {user_id!r} not found"
            bio = json.loads(row["bio_json"])
            bio.update(updates)
            new_name = str(bio.get("name") or row["name"])
            conn.execute(
                "UPDATE user_profile SET name = ?, bio_json = ? WHERE user_id = ?",
                (new_name, json.dumps(bio, ensure_ascii=False), user_id),
            )
            return bio

    def get_sublevel(self, level_id: int) -> dict[str, Any]:
        with self.transaction() as conn:
            row = conn.execute("SELECT * FROM sublevels WHERE level_id = ?", (level_id,)).fetchone()
            assert row is not None, f"Sublevel {level_id} not found"
            return dict(row)

    def list_personas(self) -> list[dict[str, Any]]:
        with self.transaction() as conn:
            rows = conn.execute("SELECT * FROM personas ORDER BY rowid ASC").fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["preferred_topics"] = json.loads(d["preferred_topics"])
                d["active_windows"] = json.loads(d["active_windows"])
                out.append(d)
            return out

    def get_persona(self, persona_id: str) -> dict[str, Any]:
        with self.transaction() as conn:
            row = conn.execute("SELECT * FROM personas WHERE persona_id = ?", (persona_id,)).fetchone()
            assert row is not None, f"Persona {persona_id!r} not found"
            d = dict(row)
            d["preferred_topics"] = json.loads(d["preferred_topics"])
            d["active_windows"] = json.loads(d["active_windows"])
            return d

    def get_persona_memory(self, persona_id: str, limit: int = 12) -> list[str]:
        with self.transaction() as conn:
            rows = conn.execute(
                """
                SELECT fact_text FROM persona_memory
                WHERE persona_id = ?
                ORDER BY importance DESC, updated_at DESC
                LIMIT ?
                """,
                (persona_id, limit),
            ).fetchall()
            return [str(r["fact_text"]) for r in rows]

    def add_persona_memory_facts(self, persona_id: str, facts: list[str], max_facts: int = 24) -> None:
        clean = [f.strip() for f in facts if f and f.strip()]
        if not clean:
            return
        now = _utc_now_iso()
        with self.transaction() as conn:
            existing = {
                str(r["fact_text"]).strip().lower()
                for r in conn.execute("SELECT fact_text FROM persona_memory WHERE persona_id = ?", (persona_id,)).fetchall()
            }
            for fact in clean:
                if fact.lower() in existing:
                    continue
                conn.execute(
                    """
                    INSERT INTO persona_memory (memory_id, persona_id, fact_text, importance, created_at, updated_at)
                    VALUES (?, ?, ?, 1, ?, ?)
                    """,
                    (uuid.uuid4().hex, persona_id, fact[:240], now, now),
                )
                existing.add(fact.lower())
            conn.execute(
                """
                DELETE FROM persona_memory
                WHERE persona_id = ? AND memory_id NOT IN (
                    SELECT memory_id FROM persona_memory
                    WHERE persona_id = ?
                    ORDER BY importance DESC, updated_at DESC
                    LIMIT ?
                )
                """,
                (persona_id, persona_id, max_facts),
            )

    def get_messages(self, persona_id: str, limit: int = 80) -> list[dict[str, Any]]:
        with self.transaction() as conn:
            rows = conn.execute(
                """
                SELECT message_id, persona_id, sender, text, tokens_json,
                       injected_items, clicked_items, events_finalized,
                       is_proactive, is_read, read_at, media_ref, created_at
                FROM (
                    SELECT rowid AS _rid, message_id, persona_id, sender, text, tokens_json,
                           injected_items, clicked_items, events_finalized,
                           is_proactive, is_read, read_at, media_ref, created_at
                    FROM messages
                    WHERE persona_id = ?
                    ORDER BY created_at DESC, _rid DESC
                    LIMIT ?
                ) ORDER BY created_at ASC, _rid ASC
                """,
                (persona_id, limit),
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["tokens"] = json.loads(d.pop("tokens_json") or "[]")
                d["injected_items"] = json.loads(d["injected_items"] or "[]")
                d["clicked_items"] = json.loads(d["clicked_items"] or "[]")
                d["events_finalized"] = bool(d["events_finalized"])
                d["is_proactive"] = bool(d["is_proactive"])
                d["is_read"] = bool(d["is_read"])
                out.append(d)
            return out

    def mark_persona_read(self, persona_id: str) -> None:
        with self.transaction() as conn:
            conn.execute("UPDATE messages SET is_read = 1 WHERE persona_id = ? AND is_read = 0", (persona_id,))

    def record_word_click(self, message_id: str, item_id: str) -> dict[str, Any]:
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT message_id, injected_items, clicked_items FROM messages WHERE message_id = ?",
                (message_id,),
            ).fetchone()
            assert row is not None, f"Message {message_id!r} not found"
            clicked = json.loads(row["clicked_items"] or "[]")
            is_new = item_id not in clicked
            if is_new:
                clicked.append(item_id)
                conn.execute(
                    "UPDATE messages SET clicked_items = ? WHERE message_id = ?",
                    (json.dumps(clicked), message_id),
                )
            # If the message was already finalized before this click, flip that event to clicked=1
            conn.execute(
                """
                UPDATE item_events SET clicked = 1
                WHERE message_id = ? AND item_id = ?
                """,
                (message_id, item_id),
            )
            return {"message_id": message_id, "item_id": item_id, "clicked_items": clicked, "is_new": is_new}

    def total_mastered_words(self, user_id: str = "default") -> int:
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM item_mastery WHERE user_id = ? AND mastered_at IS NOT NULL",
                (user_id,),
            ).fetchone()
            return int(row["c"]) if row else 0

    def get_profile_stats(self, user_id: str = "default") -> dict[str, Any]:
        """Return calm, non-leaky journey stats for the user's Profile modal."""
        with self.transaction() as conn:
            mastered = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM item_mastery WHERE user_id = ? AND mastered_at IS NOT NULL",
                    (user_id,),
                ).fetchone()["c"]
            )
            seen = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM item_mastery WHERE user_id = ? AND exposures > 0",
                    (user_id,),
                ).fetchone()["c"]
            )
            messages_sent = int(
                conn.execute("SELECT COUNT(*) AS c FROM messages WHERE sender = 'user'").fetchone()["c"]
            )
            days_active = int(
                conn.execute(
                    "SELECT COUNT(DISTINCT substr(created_at, 1, 10)) AS c FROM messages WHERE sender = 'user'"
                ).fetchone()["c"]
            )
            recent_rows = conn.execute(
                """
                SELECT i.translit, i.english
                FROM item_mastery m
                JOIN items i ON i.item_id = m.item_id
                WHERE m.user_id = ? AND m.mastered_at IS NOT NULL
                ORDER BY m.mastered_at DESC
                LIMIT 8
                """,
                (user_id,),
            ).fetchall()
            recent = [{"translit": str(r["translit"]), "english": str(r["english"])} for r in recent_rows]
            return {
                "words_learned": mastered,
                "words_seen": seen,
                "messages_sent": messages_sent,
                "days_active": days_active,
                "recent_words": recent,
            }

    def get_learning_stats(self, user_id: str = "default", days: int = 14) -> dict[str, Any]:
        """Return learning analytics from SQLite without leaking current-sublevel distance."""
        days = max(7, min(90, int(days)))
        today = datetime.now(timezone.utc).date()
        day_keys = [(today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]

        with self.transaction() as conn:
            mastered = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM item_mastery WHERE user_id = ? AND mastered_at IS NOT NULL",
                    (user_id,),
                ).fetchone()["c"]
            )
            seen = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM item_mastery WHERE user_id = ? AND exposures > 0",
                    (user_id,),
                ).fetchone()["c"]
            )
            user_msgs = conn.execute(
                """
                SELECT persona_id, text, created_at
                FROM messages
                WHERE sender = 'user' AND persona_id != 'pingling_bot'
                ORDER BY created_at ASC
                """
            ).fetchall()
            messages_sent = len(user_msgs)
            days_active = len({str(r["created_at"])[:10] for r in user_msgs})

            # Build transliteration vocabulary ONLY from words already exposed to the user
            # (prevents false positives from unexposed English/Russian loanwords like bank, park, plan)
            translit_rows = conn.execute(
                """
                SELECT DISTINCT LOWER(i.translit) AS t
                FROM items i
                JOIN item_mastery m ON m.item_id = i.item_id
                WHERE m.user_id = ? AND m.exposures > 0
                """,
                (user_id,),
            ).fetchall()
            ru_vocab: set[str] = set()
            for r in translit_rows:
                tok = str(r["t"] or "").strip()
                if not tok:
                    continue
                if " " in tok:
                    continue
                tok_clean = tok.strip(".,?!\"'()")
                if len(tok_clean) >= 3 and tok_clean not in _AMBIGUOUS_TRANSLIT:
                    ru_vocab.add(tok_clean)

            active_ru_msgs = 0
            daily_msgs: dict[str, int] = defaultdict(int)
            daily_ru_msgs: dict[str, int] = defaultdict(int)
            persona_user_msgs: dict[str, int] = defaultdict(int)
            for r in user_msgs:
                txt = str(r["text"] or "")
                dkey = str(r["created_at"])[:10]
                pid = str(r["persona_id"])
                daily_msgs[dkey] += 1
                persona_user_msgs[pid] += 1
                has_ru = bool(_CYRILLIC_RE.search(txt))
                if not has_ru:
                    words = {w.lower() for w in _WORD_RE.findall(txt)}
                    if words & ru_vocab:
                        has_ru = True
                if has_ru:
                    active_ru_msgs += 1
                    daily_ru_msgs[dkey] += 1

            # Reading events (finalized exposures & clicks)
            ev_rows = conn.execute(
                """
                SELECT clicked, substr(created_at, 1, 10) AS d
                FROM item_events
                WHERE user_id = ?
                """,
                (user_id,),
            ).fetchall()
            total_events = len(ev_rows)
            total_clicks = sum(1 for r in ev_rows if int(r["clicked"]) == 1)
            clean_rate = round(((total_events - total_clicks) / total_events) * 100.0, 1) if total_events else None

            daily_exp: dict[str, int] = defaultdict(int)
            daily_clicks: dict[str, int] = defaultdict(int)
            for r in ev_rows:
                dkey = str(r["d"])
                daily_exp[dkey] += 1
                if int(r["clicked"]) == 1:
                    daily_clicks[dkey] += 1

            daily_series = []
            for dkey in day_keys:
                exp = daily_exp.get(dkey, 0)
                clk = daily_clicks.get(dkey, 0)
                rate = round(((exp - clk) / exp) * 100.0, 1) if exp else None
                daily_series.append({
                    "date": dkey,
                    "messages_sent": daily_msgs.get(dkey, 0),
                    "active_ru_messages": daily_ru_msgs.get(dkey, 0),
                    "exposures": exp,
                    "clicks": clk,
                    "clean_read_rate_pct": rate,
                })

            # Persona breakdown (human personas only)
            persona_rows = conn.execute(
                "SELECT persona_id, name, avatar_color FROM personas WHERE persona_id != 'pingling_bot' ORDER BY rowid ASC"
            ).fetchall()
            p_msg_rows = conn.execute(
                """
                SELECT persona_id, injected_items
                FROM messages
                WHERE sender = 'persona' AND persona_id != 'pingling_bot'
                """
            ).fetchall()
            persona_replies: dict[str, int] = defaultdict(int)
            persona_exposures: dict[str, int] = defaultdict(int)
            for r in p_msg_rows:
                pid = str(r["persona_id"])
                persona_replies[pid] += 1
                try:
                    inj = json.loads(r["injected_items"] or "[]")
                    persona_exposures[pid] += len(inj)
                except Exception:
                    pass

            by_persona = [
                {
                    "persona_id": str(r["persona_id"]),
                    "name": str(r["name"]),
                    "avatar_color": str(r["avatar_color"]),
                    "user_messages": persona_user_msgs.get(str(r["persona_id"]), 0),
                    "persona_messages": persona_replies.get(str(r["persona_id"]), 0),
                    "exposures": persona_exposures.get(str(r["persona_id"]), 0),
                }
                for r in persona_rows
            ]

            # Mastered counts per CEFR band (no denominator -> keeps surprise level-ups intact)
            band_rows = conn.execute(
                """
                SELECT s.cefr_band, COUNT(*) AS c
                FROM item_mastery m
                JOIN items i ON i.item_id = m.item_id
                JOIN sublevels s ON s.level_id = i.level_id
                WHERE m.user_id = ? AND m.mastered_at IS NOT NULL
                GROUP BY s.cefr_band
                """,
                (user_id,),
            ).fetchall()
            band_map = {str(r["cefr_band"]): int(r["c"]) for r in band_rows}
            mastered_by_band = [
                {"band": b, "count": band_map.get(b, 0)}
                for b in ("A0", "A1", "A2", "B1", "B2")
            ]

            # Hardest words (most clicked / lowest rolling score), computed accurately from item_events
            hard_rows = conn.execute(
                """
                SELECT i.translit, i.target_script, i.english,
                       COALESCE(e.ev_total, m.exposures) AS exp_cnt,
                       COALESCE(e.ev_clicks, m.asked_meaning) AS clk_cnt,
                       m.score
                FROM item_mastery m
                JOIN items i ON i.item_id = m.item_id
                LEFT JOIN (
                    SELECT item_id, COUNT(*) AS ev_total, SUM(clicked) AS ev_clicks
                    FROM item_events
                    WHERE user_id = ?
                    GROUP BY item_id
                ) e ON e.item_id = m.item_id
                WHERE m.user_id = ? AND m.exposures > 0 AND m.mastered_at IS NULL
                ORDER BY clk_cnt DESC, m.score ASC, exp_cnt DESC
                LIMIT 12
                """,
                (user_id, user_id),
            ).fetchall()
            hardest_words = [
                {
                    "translit": str(r["translit"]),
                    "target_script": str(r["target_script"]),
                    "english": str(r["english"]),
                    "exposures": int(r["exp_cnt"]),
                    "clicks": int(r["clk_cnt"]),
                    "score_pct": round(float(r["score"]) * 100.0, 0),
                }
                for r in hard_rows
            ]

            # Recently mastered words
            recent_rows = conn.execute(
                """
                SELECT i.translit, i.target_script, i.english, m.mastered_at
                FROM item_mastery m
                JOIN items i ON i.item_id = m.item_id
                WHERE m.user_id = ? AND m.mastered_at IS NOT NULL
                ORDER BY m.mastered_at DESC
                LIMIT 16
                """,
                (user_id,),
            ).fetchall()
            recent_mastered = [
                {
                    "translit": str(r["translit"]),
                    "target_script": str(r["target_script"]),
                    "english": str(r["english"]),
                    "mastered_at": str(r["mastered_at"]),
                }
                for r in recent_rows
            ]

            return {
                "summary": {
                    "words_learned": mastered,
                    "words_seen": seen,
                    "messages_sent": messages_sent,
                    "days_active": days_active,
                    "total_exposures": total_events,
                    "total_clicks": total_clicks,
                    "clean_read_rate_pct": clean_rate,
                    "active_ru_messages": active_ru_msgs,
                    "active_ru_rate_pct": round((active_ru_msgs / messages_sent) * 100.0, 1) if messages_sent else None,
                },
                "daily": daily_series,
                "by_persona": by_persona,
                "mastered_by_band": mastered_by_band,
                "hardest_words": hardest_words,
                "recent_mastered": recent_mastered,
            }

    def enqueue_reply_job(
        self,
        persona_id: str,
        read_at: str,
        typing_at: str,
        reply_at: str,
    ) -> dict[str, Any]:
        """Insert a pending reply job or coalesce into an existing pending job for this persona."""
        now = _utc_now_iso()
        with self.transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM reply_jobs WHERE persona_id = ? AND status = 'pending' ORDER BY created_at DESC LIMIT 1",
                (persona_id,),
            ).fetchone()
            if existing is not None:
                job_id = str(existing["job_id"])
                conn.execute(
                    """
                    UPDATE reply_jobs SET updated_at = ? WHERE job_id = ?
                    """,
                    (now, job_id),
                )
                return dict(existing)
            job_id = uuid.uuid4().hex
            conn.execute(
                """
                INSERT INTO reply_jobs (job_id, persona_id, status, read_at, typing_at, reply_at, created_at, updated_at)
                VALUES (?, ?, 'pending', ?, ?, ?, ?, ?)
                """,
                (job_id, persona_id, read_at, typing_at, reply_at, now, now),
            )
            return {
                "job_id": job_id,
                "persona_id": persona_id,
                "status": "pending",
                "read_at": read_at,
                "typing_at": typing_at,
                "reply_at": reply_at,
            }

    def get_active_reply_jobs(self) -> dict[str, dict[str, Any]]:
        with self.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM reply_jobs WHERE status IN ('pending', 'running') ORDER BY created_at DESC"
            ).fetchall()
            out: dict[str, dict[str, Any]] = {}
            for r in rows:
                pid = str(r["persona_id"])
                if pid not in out:
                    out[pid] = dict(r)
            return out

    def mark_user_messages_read_before(self, persona_id: str, cutoff_iso: str) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                UPDATE messages SET read_at = ?
                WHERE persona_id = ? AND sender = 'user' AND read_at IS NULL AND created_at <= ?
                """,
                (cutoff_iso, persona_id, cutoff_iso),
            )

    def claim_due_reply_job(self, now_iso: str) -> dict[str, Any] | None:
        with self.transaction() as conn:
            row = conn.execute(
                """
                SELECT * FROM reply_jobs
                WHERE status = 'pending' AND reply_at <= ?
                ORDER BY reply_at ASC
                LIMIT 1
                """,
                (now_iso,),
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE reply_jobs SET status = 'running', updated_at = ? WHERE job_id = ?",
                (now_iso, row["job_id"]),
            )
            return dict(row)

    def finish_reply_job(self, job_id: str, status: str = "done", error: str | None = None) -> None:
        with self.transaction() as conn:
            conn.execute(
                "UPDATE reply_jobs SET status = ?, error = ?, updated_at = ? WHERE job_id = ?",
                (status, error, _utc_now_iso(), job_id),
            )

    def cancel_persona_jobs(self, persona_id: str | None = None) -> None:
        with self.transaction() as conn:
            if persona_id:
                conn.execute("DELETE FROM reply_jobs WHERE persona_id = ?", (persona_id,))
            else:
                conn.execute("DELETE FROM reply_jobs")

    def reset_progress(self, user_id: str = "default") -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM reply_jobs")
            conn.execute("DELETE FROM messages")
            conn.execute("DELETE FROM persona_memory")
            conn.execute("DELETE FROM item_events WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM item_mastery WHERE user_id = ?", (user_id,))
            conn.execute("UPDATE user_profile SET current_level_id = 1 WHERE user_id = ?", (user_id,))
