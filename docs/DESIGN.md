# Pingling — System Design (`v0.14.0`)

Pingling is a calm, WhatsApp-style web app for emergent language immersion powered by **strictly local** OpenAI-compatible LLMs (`LM Studio`, `Ollama`, `llama.cpp`).

Instead of lessons, flashcards, or progress bars, the user simply chats in English with four characters living in Saint Petersburg while Russian words from the current CEFR sublevel are woven into replies deterministically.

---

## 1. Core Architecture

```
Browser (WhatsApp-style vanilla UI, zero external CDNs)
  ├── /          Chat shell, Profile modal, Settings modal, 2-step Onboarding wizard
  ├── /stats     Learning analytics dashboard (SQLite-backed)
  └── /logs      Operational/technical telemetry dashboard (JSONL-backed, metadata only)
        │
FastAPI (pingling/api.py, Cache-Control: no-store on / and /static/*)
        │
PinglingEngine (pingling/engine.py)
  ├── LocalLLMClient (pingling/llm.py)      ── lean 2-step <think> CoT in pure English
  ├── Weaver (pingling/weaver.py)           ── deterministic English -> Russian swap + Cyrillic ramp
  ├── Proactive (pingling/proactive.py)     ── time windows, cooldowns, 48h silence check-ins
  ├── Variants (pingling/personas_variant.py) ── gender-adaptive cast & user-bio templating
  ├── Bot (pingling/bot.py)                 ── deterministic offline Pingling ✓ bot + holidays
  ├── Perf (pingling/perf.py)               ── zero-dep host CPU/RAM + nvidia-smi GPU/VRAM
  └── Logger (pingling/logging_utils.py)    ── rotating metadata-only JSONL (5 MB × 3)
        │
SQLite WAL (data/pingling.sqlite)
  └── user_profile, personas, sublevels, items, item_mastery, item_events, messages, persona_memory
```

---

## 2. Diglot-Weave & Mastery Rules

1. **Pure-English LLM reply:** The local model never injects Russian itself. It uses a lean 2-step `<think>...</think>` prompt (react naturally to context, optionally include 1–2 English hint words without forcing it). `<think>` tags are stripped in Python.
2. **Deterministic replacement (`weaver.py`):**
   - Matches English words/phrases from the active sublevel + mastered refreshers (max **5 replacements/reply**).
   - **Zero-hit passive fallback:** Same-CEFR-band fallback (max **2 replacements**).
   - **`K=3` floor:** After 2 consecutive pure-English replies in a chat, the next reply nudges at least 1 hint word.
3. **Click-for-meaning & `W=10` rolling mastery:**
   - Every highlighted Russian word is clickable for a small meaning popover.
   - Events are **finalized only after the user sends a reply** in that chat.
   - A word is mastered iff the last `W = 10` finalized readings have `no_clicks / 10 > 0.80` (≥ 9/10 unclicked).
4. **Surprise sublevel advancement:**
   - When 100% of items in the current sublevel are mastered, the user silently advances to the next sublevel with a celebration message in chat and from `Pingling ✓`.
   - The UI **intentionally hides** how close the user is to the next sublevel.
5. **Gradual Cyrillic transition:**
   - **A0–A2:** `0%` Cyrillic (phonetic Latin transliteration only).
   - **B1 → B2:** Linear `10% → 100%` Cyrillic probability per injected token (hover shows transliteration).

---

## 3. Personas & Onboarding

- **5 contacts:** 4 human personas spanning registers (`casual`, `peer`, `formal вы`, `informal`) + 1 deterministic verified bot (`pingling_bot`, always works offline for `report`, `stats`, `words`, `review`, `holidays`, `help`, and Russian holiday greetings).
- **Gender-adaptive cast (`personas_variant.py`):** Same `persona_id`s, schedules, personalities, and chat histories switch cleanly between:
  - Male user default: **Артём** (28, M), **Дмитрий** (30, M), **Елена Сергеевна** (45, F), **Мария** (25, F)
  - Female user flipped: **Алина** (28, F), **Дарья** (30, F), **Сергей Петрович** (45, M), **Максим** (25, M)
- **User-bio prompt templating:** Injects actual `name`, `age`, and `role` from `user_profile` into every persona prompt.
- **First-time setup wizard:** Opens automatically on fresh databases (`onboarded: false`), stays hidden on populated legacy databases (`onboarded: true`), and can be reopened from **Settings → Advanced → Setup guide**.

---

## 4. Realistic Reply Pace, Proactive Scheduling & 48h Silence Check-ins

- **Stochastic reply queue (`pingling/pace.py`, `reply_jobs` table):** When `realistic_pace` is enabled (default ON, toggleable in **Settings → Chats**), outgoing messages save immediately with single tick (`✓`) and schedule `read_at → typing_at → reply_at`. Contacts outside their `active_windows` wait until the next window opens (e.g., Monday `10:00` for Елена Сергеевна / Сергей Петрович).
- **Single-slot serialization:** A daemon worker thread in `api.py` (1.5s tick) and `proactive/tick` share one non-blocking `_llm_lock`, preventing concurrent local-GPU `503` collisions.
- Each persona has `active_windows`, `base_init_prob`, `cooldown_hours`, and `max_unread` (`Артём`/`Алина` and `Мария`/`Максим`: 24/7; `Дмитрий`/`Дарья`: work hours; `Елена Сергеевна`/`Сергей Петрович`: weekday office hours).
- **48h silence rule (`SILENCE_THRESHOLD_HOURS = 48.0`):** When the user hasn't replied for ≥ 48 hours (and the last message is ≥ 48h old), any unmuted human persona can send **1 extra** check-in past `max_unread`, still respecting active windows.
- **In-character prompt hint:** Appends a brief `Silence note:` line both on 48h+ proactive check-ins and when the user finally replies after ≥ 2 days away.

---

## 5. Observability Split: `/stats` vs `/logs`

| Route | Backing Store | Purpose |
| :--- | :--- | :--- |
| **`/stats`** (`GET /api/stats`) | SQLite | **Learning analytics:** words learned/seen, clean read rate, active Russian usage (Cyrillic + *exposed-only* translits), daily SVG activity chart, exposure by persona, mastered counts per CEFR band (no current-sublevel denominator), hardest words, recently mastered words. |
| **`/logs`** (`GET /api/logs*`) | `logs/pingling.jsonl` | **Technical telemetry (metadata only):** `llm_reply` latency/model/`<think>`/fallback rates, `memory_extract`, `word_click`, `word_mastered`, `level_up`, `proactive_sent`, `proactive_error`, `api_error`. Zero raw chat text logged. |

---

## 6. LLM Compatibility (Local-First + Optional Cloud BYOK)

- OpenAI-compatible (`/models`, `/chat/completions`), loopback proxy bypass (`trust_env=False`).
- `_api_base_url()` preserves `/v1beta/openai` paths (Gemini) without appending a duplicate `/v1`.
- Optional cloud presets in Settings (stored locally in SQLite, masked password input):
  - **Gemini:** `https://generativelanguage.googleapis.com/v1beta/openai` (`gemini-2.5-flash-lite`)
  - **DeepSeek:** `https://api.deepseek.com/v1` (`deepseek-flash`)
  - **OpenAI:** `https://api.openai.com/v1` (`gpt-6-luna`)
  - **HuggingFace Router:** `https://router.huggingface.co/v1` (`meta-llama/Llama-3.1-8B-Instruct`)
- Graceful fallbacks for small local models: `json_schema` → `json_object`, strips `presence_penalty`/`frequency_penalty` on 400/422, strips closed and unclosed `<think>` blocks.
- Recommended models for 4 GB VRAM laptops (RTX A2000 class): `Ministral 3 3B Q4_K_M`, `Nemotron 3 Nano 4B Q4_K_M`, `Gemma 4 E4B`, `Qwen3 VL 4B`.

---

## 7. Data & Licensing

- **Russian curriculum (`packs/ru/`):** 120 sublevels, 3,443 unique items (`A0: 60` curated; `A1–B2`: SMARTool `data-rus-eng`, DOI `10.18710/QNAPNE`, **CC BY 4.0**).
- **Code license:** **MIT + NO CLAUDE License (`MITNC-1.0`)**. See [LICENSE](../LICENSE).
