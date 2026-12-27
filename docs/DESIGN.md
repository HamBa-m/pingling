# Pingling — System Design & Architecture Specification (v3.0 — Diglot Weave)

> **Concept:** A calm, WhatsApp-style messaging app for **emergent Russian immersion**. Small local LLMs write **100% natural, fluent English** in character; a **deterministic Python injector** weaves canonical Russian words/phrases from the active sublevel directly into the message.
> **Target Language (v1):** Russian (`ru`), built on **SMARTool (CC BY 4.0)** + curated A0 basics (**3,443 items**, **120 sublevels**).
> **Status:** v0.3.0 implementation.

---

## 1. Core Philosophy: Messaging App on the Front, Evaluation Engine in the Back

The user must never feel like they are operating a dashboard or a drill simulator.

| Layer | What It Does | Visible to User? |
| :--- | :--- | :--- |
| **Chat Experience (Front)** | Friendly messaging app with 4 persistent Russian personas. English-base conversation with Russian words, phrases, and expressions woven in naturally. Smooth human-like explanations when asked, gentle recasts when slipping, occasional prompts to ask a question back. | **Yes** — minimal chrome only |
| **Silent Evaluation Engine (Back)** | Predefined A0 → B2 sublevel pools, spontaneous selection of new + refresher words, hidden per-word mastery scoring (`0.0 → 1.0`), silent script transition checks, and surprise sublevel advancement. | **No** — only a quiet level headline, an optional decoupled *words learned* count, and surprise level-up moments |

---

## 2. Learner Profile & World Setting (v1 Default)

All conversations live inside one coherent, realistic world so vocabulary, scenarios, and relationships feel genuinely lived-in:

- **User Name:** `Hambam`
- **Profile:** Man, 26 years old
- **Role:** Visiting PhD researcher at **St. Petersburg University** (СПбГУ)
- **Themes:** Everyday home life, lab work & research, university/academia, friendships, cafés, metro, errands, and travel around Saint Petersburg.

---

## 3. Personas & Language Registers (v1: 4 Characters)

Each persona has a fixed name, age, profile avatar, personality, and **register**. Every character's **core identity block** (name, age, gender, role, relationship to Hambam, register `ты`/`вы`, personality traits, and boundaries) is injected verbatim into **every** LLM system prompt so small local models never forget who they are or slip out of register. Switching chats naturally teaches Russian register differences without abstract grammar lectures.

| Persona | Name | Profile | Register | Conversational Domain & Vibe | Typical Active Hours |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Roommate** | **Артём** *(Artyom)* | Man, 28 | **Casual / Domestic (`ты`)** | Warm, relaxed, lightly humorous. Apartment life, groceries, cooking, chores, rent, evening plans, everyday colloquial expressions. | Mornings `07:30–10:00`, Evenings `18:30–23:00` |
| **Lab Coworker** | **Дмитрий** *(Dmitriy / Dima)* | Man, 30 | **Peer-Professional (`ты`)** | Practical, collaborative, dry humor. Experiments, coding, deadlines, meetings, coffee breaks, commuting, teamwork phrasing. | Weekdays `09:30–18:00` |
| **Supervisor** | **Елена Сергеевна** *(Elena Sergeyevna)* | Woman, 45 | **Formal / Academic (`вы`)** | Articulate, encouraging, respectful, crisp. Research updates, papers, feedback, university procedures, conferences, polite formal Russian. | Weekdays `10:00–17:30` (lower frequency) |
| **Close Friend** | **Мария** *(Mariya / Masha)* | Woman, 25 | **Warm Informal (`ты`)** | Expressive, curious, social. Cafés, St. Petersburg streets & museums, metro, weekend trips, feelings, natural slang/idioms. | Afternoons/Evenings `13:00–22:30` & weekends |

*Extensibility: Personas are defined declaratively in `packs/ru/personas.json`, so adding personas 5–6+ later requires zero code changes.*

### 3.1 Proactive Message Initiation (Time & Profile Probability)
Characters can **text Hambam first** so the app feels alive like real WhatsApp:
- A lightweight background scheduler checks periodically (and once on app open as a catch-up check).
- Each persona has a declarative **time window + base probability + cooldown** in `packs/ru/personas.json`:
  - `active_windows` (local hour ranges + weekday/weekend weights)
  - `base_init_prob` (e.g., `Артём`/`Мария` higher than `Елена Сергеевна`)
  - `cooldown_hours` (prevents spamming if Hambam hasn't replied yet, e.g., `4h` for roommate/friend, `12h` for supervisor)
  - `max_unread_before_pause` (e.g., `1–2` unanswered proactive pings max)
- When triggered, the engine picks a natural life-context opener + 1 target/refresher word for the persona to send, increments that chat's **unread badge**, and saves the message to `messages`.
- Global toggle in Settings: `Proactive messages: On / Off`.

### 3.2 Persistent Per-Persona Memory
So characters genuinely remember past conversations across days and weeks:
1. **Fixed Identity Anchor:** The persona's permanent `system_prompt` (name, age, role, register, Hambam's profile) is always included.
2. **Recent Message Window:** Last ~14 raw messages from that persona's thread for immediate conversational continuity.
3. **Long-Term Memory Notes (`persona_memory`):** Every ~8–10 user turns (or when a notable personal detail appears), a silent LLM pass extracts concise bullet facts (e.g., *"Hambam mentioned his draft is due Friday"*, *"prefers tea over coffee"*, *"visited the Hermitage last weekend"*) stored in SQLite per `persona_id` and injected into future prompts (with oldest low-value facts pruned/consolidated to fit small-model context windows).

---

## 4. Diglot-Weave Immersion Loop (Every Turn)

1. **English-only LLM generation:** The character receives its fixed identity anchor, persistent memory, recent history, and a subtle hint of **2–3 target English words/phrases** from the current sublevel pool (plus optional older mastered refresher words). It responds in **100% natural, fluent English**—never attempting Russian or transliteration itself.
2. **Deterministic Python injection (`pingling/weaver.py`):** Matches active-level (and refresher) English words/phrases inside the reply (longest phrase first, word-boundary regex + simple English plural fallback) and converts them into interactive Russian token segments using canonical `{target_script, translit, english}` records.
3. **Click-for-meaning telemetry:**
   - Every Russian word in the chat bubble is clickable, opening a compact **popover bubble** right around the word with its English meaning.
   - Clicking a word records `clicked = 1` for that occurrence.
   - Unclicked words are counted as `clicked = 0` **only after Hambam sends his next reply** in that chat (so unread or ignored messages never fake mastery).

---

## 5. Script Progression Rule (`ru`)

| CEFR Band | Script Rendering of Injected Russian Tokens |
| :--- | :--- |
| **A0 – A2** | **100% phonetic Latin transliteration.** Cyrillic is dropped completely while building vocabulary and fluency. |
| **B1 start → B2 end** | Smooth linear ramp of **`p%` from `10%` to `100%`** of Russian tokens rendered in **Cyrillic** (with **transliteration shown on hover** and English meaning on click). |

---

## 6. Silent Rolling-Window Mastery (`W = 10`)

- Every finalized appearance is stored in `item_events (user_id, item_id, message_id, clicked, created_at)`.
- **Item mastery rule:** Looking at the last **`W = 10`** finalized appearances of an item, it is mastered when:
  `len(window) >= 10` AND `no_click / 10 > 0.80` (i.e., **at least 9 clean reads out of the last 10**).
- **Sublevel advancement (surprise progression):** When **all (100%)** words in the active sublevel are mastered, the engine silently advances to the next sublevel and posts a subtle inline event pill in the chat.
- **No progress bars / no distance leak:** The UI shows only a quiet level headline and a decoupled total `words` count.

---

## 7. Strictly Local LLM Architecture

Emergent bilingual conversation **requires a real LLM**—there is **no robotic offline canonical fallback**.

- **Protocol:** OpenAI-compatible HTTP endpoint (`POST {base_url}/v1/chat/completions`), supporting:
  - **LM Studio** (`http://127.0.0.1:1234`)
  - **Ollama** (`http://127.0.0.1:11434`)
  - **llama.cpp server** (`http://127.0.0.1:8080`)
- **Loopback Proxy Safety:** `httpx.Client(trust_env=False)` for `localhost`/`127.0.0.1`/`::1` so system proxies never block local model servers.
- **Small-Model Support:** Strips `<think>...</think>` reasoning blocks (e.g. DeepSeek/Qwen/Nemotron), supports `json_schema` → `json_object` fallback, and retries malformed JSON once at `temperature=0`.
- **Two Separate Calls per Exchange (Invisible to User):**
  1. **Evaluation Call (Silent, JSON):** Given the last persona message, the injected target/refresher items, and Hambam's reply → returns `{asked_meaning_items, hit_items, partial_items, missed_items, user_asked_question, needs_gentle_correction}`.
  2. **Character Reply Call (Natural Chat):** Given the persona profile, recent chat history, current script mode, chosen next target/refresher items, and any soft note from Call 1 (e.g., *"explain `кажется` naturally and re-ask"*) → returns the character's warm, natural message.
- **Offline Behavior:** If the local LLM server is unreachable, the UI shows a clean, calm notice in Settings/status asking to start `LM Studio`, `Ollama`, or `llama.cpp`—it never pretends to chat with canned phrases.

---

## 8. Minimal SQLite Schema (`pingling.sqlite`)

```sql
CREATE TABLE user_profile (
    user_id           TEXT PRIMARY KEY,
    name              TEXT NOT NULL,          -- 'Hambam'
    bio_json          TEXT NOT NULL,          -- age, gender, role, city
    current_level_id  INTEGER NOT NULL DEFAULT 1,
    settings_json     TEXT NOT NULL           -- LLM URL, model, api_key
);

CREATE TABLE personas (
    persona_id        TEXT PRIMARY KEY,       -- artyom, dmitriy, elena, mariya
    name              TEXT NOT NULL,
    name_ru           TEXT NOT NULL,
    gender            TEXT NOT NULL,
    age               INTEGER NOT NULL,
    role              TEXT NOT NULL,
    register          TEXT NOT NULL,          -- casual | peer | formal | informal
    avatar_ref        TEXT,                   -- SVG/image asset path
    system_prompt     TEXT NOT NULL
);

CREATE TABLE sublevels (
    level_id          INTEGER PRIMARY KEY,
    cefr_band         TEXT NOT NULL,          -- A0 | A1 | A2 | B1 | B2
    title             TEXT NOT NULL,          -- Quiet headline shown in UI
    script_mode       TEXT NOT NULL,          -- LATIN_INPUT_PASSIVE_CYRILLIC | OPTIONAL_CYRILLIC | CYRILLIC_MANDATORY
    theme_en          TEXT NOT NULL
);

CREATE TABLE items (
    item_id           TEXT PRIMARY KEY,
    level_id          INTEGER NOT NULL REFERENCES sublevels(level_id),
    target_script     TEXT NOT NULL,          -- Russian Cyrillic
    translit          TEXT NOT NULL,          -- Canonical phonetic Latin
    english           TEXT NOT NULL,
    register_fit      TEXT NOT NULL,          -- any | casual | peer | formal | informal
    media_ref         TEXT                    -- Reserved for v2 images
);

CREATE TABLE item_mastery (
    user_id           TEXT NOT NULL,
    item_id           TEXT NOT NULL REFERENCES items(item_id),
    score             REAL NOT NULL DEFAULT 0.0, -- 0.0..1.0 hidden mastery
    exposures         INTEGER NOT NULL DEFAULT 0,
    asked_meaning     INTEGER NOT NULL DEFAULT 0,
    unassisted_hits   INTEGER NOT NULL DEFAULT 0,
    last_seen_at      TEXT,
    mastered_at       TEXT,
    PRIMARY KEY (user_id, item_id)
);

CREATE TABLE messages (
    message_id        TEXT PRIMARY KEY,
    persona_id        TEXT NOT NULL REFERENCES personas(persona_id),
    sender            TEXT NOT NULL,          -- 'user' | 'persona' | 'system_event'
    text              TEXT NOT NULL,
    injected_items    TEXT NOT NULL DEFAULT '[]', -- JSON list of item_ids woven in
    is_proactive      INTEGER NOT NULL DEFAULT 0,
    is_read           INTEGER NOT NULL DEFAULT 1,
    media_ref         TEXT,                   -- Reserved for v2 images
    created_at        TEXT NOT NULL
);

CREATE TABLE persona_memory (
    memory_id         TEXT PRIMARY KEY,
    persona_id        TEXT NOT NULL REFERENCES personas(persona_id),
    fact_text         TEXT NOT NULL,          -- Concise persistent fact about Hambam / shared history
    importance        INTEGER NOT NULL DEFAULT 1, -- 1..3
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL
);
```

---

## 9. WhatsApp-Style Web UI Layout

Familiar, calm messaging experience inspired by WhatsApp Web (dark & light mode, zero external CDNs):
- **Left Sidebar (Chat List):**
  - App header with quiet level headline (`A0 · Getting Started`), total `words learned` badge, and Settings icon.
  - 4 persona rows with **circular avatar**, **name**, **last message snippet**, **time**, and **green unread badge** when a proactive message arrives.
- **Right Pane (Active Conversation):**
  - Chat header showing active persona's avatar, name, role, and live status (`online` / `typing…`).
  - Subtle WhatsApp-style patterned chat background.
  - Rounded incoming/outgoing message bubbles with timestamps, double-check ticks (`✓✓`) on Hambam's sent messages, and quiet inline *system event* pills for surprise level-ups.
  - Rounded bottom message composer with Enter-to-send and optional subtle Cyrillic key drawer (for A1–B2).

```text
┌───────────────────────────┬──────────────────────────────────────────────┐
│ Pingling     A0 · 42w  ⚙ │  [Avatar] Мария · Close friend      online   │
│                           ├──────────────────────────────────────────────┤
│ [A] Артём          19:12  │  ┌───────────────────────────────────────┐   │
│     buy milk?      (1)    │  │ Hey Hambam! Did you survive your      │   │
│                           │  │ first week in Piter? Kak dela         │   │
│ [Д] Дмитрий        15:40  │  │ (как дела)?                    18:04  │   │
│     sent the plot         │  └───────────────────────────────────────┘   │
│                           │          ┌───────────────────────────────┐   │
│ [Е] Елена Сергеевна Mon   │          │ Hey! Tired, what does kak     │   │
│     See you Thursday      │          │ dela mean?          18:05 ✓✓  │   │
│                           │          └───────────────────────────────┘   │
│ [М] Мария          18:06  │  ┌───────────────────────────────────────┐   │
│     typing…               │  │ Haha it means "how are you?" Super    │   │
│                           │  │ common here. So—kak dela today? 18:06 │   │
│                           │  └───────────────────────────────────────┘   │
│                           ├──────────────────────────────────────────────┤
│                           │  ( Type a message…                 )  [Send] │
└───────────────────────────┴──────────────────────────────────────────────┘
```

**Explicitly excluded from the UI (by design):**
- No mastery progress bars
- No `x / 100` prompt counters or `x / 7` day gates
- No `Score: %` / `FSRS rating` cards inside the chat
- No rigid session countdown timer blocking or pressuring the user

---

## 10. V2 Roadmap (Deferred)
- **Images in chat:** Characters send images illustrating words, places, or moments in St. Petersburg (uses reserved `media_ref` columns).
- **More personas:** Add 2 more profiles (e.g., café barista/local stranger, family/mentor) for even broader register coverage.
- **Voice / audio:** Optional pronunciation playback later.
