# Changelog

All notable changes to Pingling are documented in this file. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

## [0.16.2] - 2026-12-28

### Fixed
- **Small-model output sanitizer (`pingling/llm.py`):** Strips leaked `**Message:**` / `Reply:` prefixes, bracketed template placeholders (`[briefly mention ...]`), and wrapping quotes.
- **Identity & formatting prompt rules (`pingling/llm.py`):** Explicitly tells the model who *it* is vs. who it is texting (prevents addressing the user by the persona's own name) and forbids markdown labels/brackets.

## [0.16.1] - 2026-12-28

### Fixed & Polished
- **Deduplicated `word_click` logs:** `record_word_click()` now logs only the first click per `(message_id, item_id)` pair instead of spamming repeated clicks.
- **Cloud (BYOK) presets in Onboarding Step 2:** Added `Gemini`, `DeepSeek`, `OpenAI`, and `HuggingFace` presets plus a masked API key input directly inside the first-time setup wizard.
- **Docs sync (`README.md`, `docs/DESIGN.md`):** Documented realistic reply pace, `✓ → ✓✓` read receipts, and the single-slot reply queue.
- **Clean pytest output:** Silenced upstream Starlette `httpx2` deprecation warning in `pyproject.toml`.

## [0.16.0] - 2026-12-28

### Added
- **Realistic reply pace & serialized LLM queue (`pingling/pace.py`, `reply_jobs` table):** When enabled (default ON, toggleable in **Settings → Chats → Realistic reply pace**), replies are scheduled stochastically per persona (`read_at` → `typing_at` → `reply_at`). Contacts outside their active windows wait until their next window opens (e.g., Monday 10:00 for Елена Сергеевна / Сергей Петрович).
- **1-tick → 2-tick read receipts:** Outgoing messages stay single-tick (`✓`) until `read_at` passes, then flip to blue double-tick (`✓✓`) before `typing…` and the reply arrive.
- **Single-slot LLM serialization:** Background reply worker and `proactive/tick` share one non-blocking `_llm_lock`, preventing concurrent LM Studio `503` collisions.

## [0.15.0] - 2026-12-28

### Added
- **Optional Cloud (BYOK) presets in Settings:** One-click presets for **Gemini** (`gemini-2.5-flash-lite`), **DeepSeek** (`deepseek-flash`), **OpenAI** (`gpt-6-luna`), and **HuggingFace Router** (`meta-llama/Llama-3.1-8B-Instruct`), reusing the existing OpenAI-compatible client while keeping local LLMs as default.
- **Masked API key input:** Changed **Settings → Advanced → API key** to `type="password"` with **Show/Hide** and **Clear** buttons; clicking any cloud preset auto-expands **Advanced** and focuses the key field.

### Fixed
- **Gemini OpenAI-compatibility URL path (`pingling/llm.py`):** Added `_api_base_url()` so URLs ending in `/openai` (like Gemini's `/v1beta/openai`) don't get a broken extra `/v1` appended.

## [0.14.0] - 2026-12-28

### Added
- **4 flipped persona portraits:** Added realistic Saint Petersburg portraits for `alina.jpg`, `darya.jpg`, `sergey.jpg`, and `maksim.jpg` in `pingling/static/avatars/`.
- **GitHub Actions CI (`.github/workflows/test.yml`):** Runs `pytest -v` on Python 3.11 & 3.12 on every push/PR to `main` (with status badge in `README.md`).
- **Custom language packs guide (`docs/CUSTOM_PACKS.md`):** Documents the JSON schema to build packs for other languages.

### Changed
- **Gender-aware `CONTACT_META` (`pingling/static/app.js`):** Contact Info drawer bios now match the flipped cast (`Алина`, `Дарья`, `Сергей Петрович`, `Максим`).
- **Cross-platform Quickstart (`README.md`):** Added macOS/Linux commands alongside Windows PowerShell.
- **Synced `docs/DESIGN.md`:** Brought architecture documentation fully up to date with `v0.14.0`.

## [0.13.0] - 2026-12-28

### Added
- **First-time onboarding wizard (`#onboarding-modal`):** Launches automatically on fresh databases (`onboarded: false`), keeping existing populated databases untouched (`onboarded: true`). Two calm steps: **1. About you** (Name, Age, Gender, Role/context) and **2. Local LLM** (`LM Studio` / `Ollama` / `llama.cpp` preset + optional connection test). Re-openable anytime from **Settings → Advanced → Setup guide**.
- **Gender-adaptive persona cast (`pingling/personas_variant.py`):** Switching user gender between `male` and `female` swaps each persona's name, gender, avatar, and prompt while preserving identical `persona_id`s, schedules, personalities, and chat histories (**Артём → Алина**, **Дмитрий → Дарья**, **Елена Сергеевна → Сергей Петрович**, **Мария → Максим**). Automatically uses `alina`/`darya`/`sergey`/`maksim` image files when present, with clean initial-letter fallback avatars otherwise.
- **Dynamic user-bio prompt templating:** Injects each user's actual `name`, `age`, and `role` into persona system prompts instead of hardcoded defaults.
- **Age & Gender fields in Profile modal:** Edit profile gender/age anytime with instant live cast updates.

## [0.12.0] - 2026-12-28

### Added
- **48h silence check-ins (`pingling/proactive.py`):** When you haven't replied to a persona for ≥ 48 hours, that persona can send **1 extra** proactive check-in past `max_unread` (with a 48h anti-spam cap between messages), across all 4 human personas.
- **In-character silence hints (`pingling/engine.py`, `pingling/llm.py`):** Passes a brief `Silence note:` line in the `Now:` block both on 48h+ proactive check-ins and when you finally reply after ≥ 2 days away, so personas react naturally in character without lecturing.

## [0.11.1] - 2026-12-28

### Fixed
- **Active Russian false positives (`GET /api/stats`):** Transliteration matching now checks only words already exposed to the user (`item_mastery.exposures > 0`) instead of the entire 3,443-word pack, preventing English/Russian loanwords from inflating the metric. Cyrillic characters continue to count unconditionally.

## [0.11.0] - 2026-12-28

### Added
- **Learning Stats dashboard (`/stats`, `GET /api/stats`):** Dedicated SQLite-backed learning analytics page keeping `/logs` strictly technical. Shows `Words learned`, `Clean read rate`, `Active Russian` (outgoing messages containing Cyrillic or unambiguous Russian transliteration), daily exposure/message SVG chart, exposure by persona, mastered counts per CEFR band (no current-sublevel denominator, preserving surprise level-ups), hardest/most-clicked words, and recently mastered words.
- **Navigation links:** Added **Full stats ↗** inside the **Profile → Journey** card and cross-links between `/stats` and `/logs`.

## [0.10.0] - 2026-12-28

### Added
- **Metadata-only structured logging (`pingling/logging_utils.py`):** Rotating JSONL event log (`logs/pingling.jsonl`, 5 MB × 3 backups, zero extra dependencies, gitignored). Records `llm_reply`, `memory_extract`, `word_click`, `word_mastered`, `level_up`, `proactive_sent`, `proactive_error`, and `api_error` without logging raw chat text.
- **Logs & Telemetry dashboard (`/logs`):** Standalone page matching Pingling's dark/light theme with KPI cards (`Total events`, `Errors`, `LLM latency avg/p95`, `Think rate`, `Band fallback`, `Zero injections`), event filter dropdown, clickable count chips, and recent events table.
- **Logs API:** Added `GET /api/logs/summary`, `GET /api/logs`, and `GET /api/logs/download`.
- **Settings → Advanced links:** Added **Open dashboard** and **Download logs** buttons right next to **Test connection**.

## [0.9.2] - 2026-12-27

### Added
- **Unread count in browser tab title:** Shows `(N) Pingling` in the tab title (just like WhatsApp Web) whenever there are unread messages, returning to `Pingling` once read.

## [0.9.1] - 2026-12-27

### Fixed & Polished
- **Scrollable modals:** Added `max-height: calc(100vh - 32px)` and `overflow-y: auto` on `.modal-card` (plus backdrop scrolling and subtle custom scrollbars) so expanded **Advanced** settings and **Save** stay cleanly reachable at any screen height.
- **Smooth UI transitions:** Added subtle cubic-bezier animations for modals, backdrop blur/fade, Contact Info drawer slide-in, composer drawers, word meaning popovers, and the `Advanced` accordion.

## [0.9.0] - 2026-12-27

### Added
- **Russian holiday celebrations (`packs/ru/holidays.json`):** Curated list of official federal holidays and key cultural dates (New Year's, Orthodox Christmas, Tatiana's/Students' Day, Women's Day, Cosmonautics Day, Victory Day, Russia Day, Knowledge Day, Unity Day, etc.).
- **Bot integration:** The verified `Pingling ✓` bot automatically sends a celebration message once on each holiday (respecting Mute) and supports the new **`holidays`** command to view upcoming dates.

## [0.8.4] - 2026-12-27

### Added
- **Editable profile picture:** Click your photo inside the Profile modal to upload a new PNG, JPEG, or WebP image (up to 5 MB) via `POST /api/profile/avatar` (zero extra dependencies, atomic file write, instant live refresh in sidebar & modal).

## [0.8.3] - 2026-12-27

### Added
- **Favicon & webmanifest suite:** Extracted `favicon_io.zip` into `pingling/static/favicons/` and wired `favicon.ico`, `16x16`, `32x32`, `apple-touch-icon.png`, and `site.webmanifest` (for standalone/PWA install).

## [0.8.2] - 2026-12-27

### Added
- **Brand logo & favicon:** Saved full logo (`pingling/static/logo.jpg`) and cropped woven emblem (`pingling/static/avatars/pingling_bot.jpg`), wired into the browser tab favicon, empty-state hero, and verified `Pingling ✓` bot avatar.

## [0.8.1] - 2026-12-27

### Changed
- **24/7 proactive windows for Артём & Мария:** Updated roommate and close friend schedules to `00:00–24:00` daily (retaining cooldowns and unread caps) to maximize natural Russian exposure while keeping Дмитрий and Елена Сергеевна on realistic work/office hours.

## [0.8.0] - 2026-12-27

### Added
- **Model preset pills in Settings:** One-click presets for `Ministral 3 3B`, `Nemotron 3 Nano 4B`, `Gemma 4 E4B`, and `Qwen3 VL 4B`, while keeping the **Advanced → Model** input fully editable for custom models.
- **Live "network ping" performance strip (`GET /api/system/perf`, `pingling/perf.py`):** Zero-dependency telemetry inside Settings showing LLM `PING` latency (with 4-bar signal strength icon), `GPU` utilization & VRAM (`nvidia-smi`), `CPU` %, and `RAM` usage—polled only while Settings is open.

## [0.7.0] - 2026-12-27

### Added
- **Official verified `Pingling` bot (`pingling_bot`):** Added a 5th chat with a verified `✓` badge and instant, deterministic, zero-LLM replies (`report`, `stats`, `words`, `review`, `help`).
- **Automated weekly reports & milestone pings:** Sends a 7-day summary into the `Pingling` chat once per week (respecting mute) and posts a clean celebration message whenever you silently advance to a new sublevel.

## [0.6.2] - 2026-12-27

### Added
- **Journey stats in Profile modal:** Added `GET /api/profile/stats` and a compact `Journey` card inside Profile showing `Words learned`, `Words seen`, `Messages sent`, `Days active`, and `Recently mastered` word chips (intentionally hiding current-sublevel distance to preserve surprise level-ups).

## [0.6.1] - 2026-12-27

### Fixed
- **Profile save error visibility:** Added inline error display inside the Profile modal when `PUT /api/profile` fails (e.g., if the backend server needs a restart after updating).

## [0.6.0] - 2026-12-27

### Added
- **User profile & avatar:** Added Hamza's profile photo (`pingling/static/avatars/user.jpg`) to the top-left sidebar avatar and wired it to an editable **Profile** modal (`PUT /api/profile`) for `Name`, `About`, and chat `Context note`.

## [0.5.9] - 2026-12-27

### Changed
- **Calm, de-jargoned Settings modal:** Replaced developer-facing form layout with clean `LM Studio` / `Ollama` / `llama.cpp` selector cards, live connection status line, toggle switch for **Proactive messages**, collapsible **Advanced** section (hiding Server address, Model, API key, and Test connection), and a quiet **Reset all chats** link.

## [0.5.8] - 2026-12-27

### Added
- **Same-CEFR-band passive fallback:** When the active sublevel yields 0 natural matches in a reply, the weaver now checks the rest of the current CEFR band (e.g. `"where???"` → `"gde???"` at A0) without altering sentence flow.
- **`K = 3` Russian word floor:** After 2 consecutive pure-English persona replies, the next turn gently asks the LLM to include at least one hint word naturally.

## [0.5.7] - 2026-12-27

### Fixed
- **Per-persona typing state across chat switches:** Tracked in-flight replies per `persona_id` so switching conversations while a character is typing keeps green `typing…` in the sidebar, restores the animated 3-dot bubble when switching back, lets you message other contacts concurrently, and prevents replies from rendering into the wrong chat.

## [0.5.6] - 2026-12-27

### Changed
- **WhatsApp sidebar polish:** Sort chats by most recent message, show italic `No messages yet` on empty threads (removing `PhD supervisor` / `Close university friend` fallbacks), add `✓✓` prefix on outgoing message previews, and keep the header level label crisp (`A0` with full sublevel title on hover).

## [0.5.5] - 2026-12-27

### Fixed
- **Clear chat error visibility:** Surface `DELETE /api/chats/{persona_id}/messages` errors directly in the chat error banner and close the Contact Info drawer after clearing.

## [0.5.4] - 2026-12-27

### Changed
- **Authentic WhatsApp Contact Info drawer:** Stripped out profile-database rows (`City`, `Neighborhood`, `Workplace`, `Office`) and replaced them with the standard 5 WhatsApp sections: avatar/name/phone, `About`, `Media, links and docs (0)`, real per-contact **Mute notifications** toggle (`muted_personas`, silences proactive pings), and **Clear chat** (`DELETE /api/chats/{persona_id}/messages`).

## [0.5.3] - 2026-12-27

### Fixed
- **Natural contact labels:** Replaced mechanical `Role: Close university friend` text with realistic phone-contact details (`Neighborhood: Petrogradskaya`, `Home: Vasilievsky Island`, `Workplace: SPbU Lab`, `Office: SPbU Main Campus`) and natural header subtitles.

## [0.5.2] - 2026-12-27

### Added
- **Persona profile photos:** Added and wired candid Saint Petersburg avatars (`pingling/static/avatars/{artyom,dmitriy,elena,mariya}.jpg`) across the chat list, active chat header, and Contact Info drawer.

## [0.5.1] - 2026-12-27

### Changed
- **Natural phone-contact UI:** Removed mechanical `Register`, `Pronoun`, `Age`, and character-sheet bio labels from the Contact Info drawer and chat header chip. Contacts now show a realistic Russian phone number, authentic WhatsApp `About` status line, role, and city (`Saint Petersburg`).

## [0.5.0] - 2026-12-27

Major WhatsApp-native UI polish (zero external CDNs, zero dashboard clutter):

### Added
- **Message tails, grouping & date dividers:** Authentic corner tails on the first bubble of each burst, tighter consecutive spacing, and centered `Today` / `Yesterday` / date pills.
- **Contact Info drawer:** Click any character's header to view avatar, age, role, register (`ты`/`вы`), and bio.
- **Tiled SVG chat wallpaper:** Subtle geometric dark/light wallpaper replacing the plain dot grid.
- **Smooth micro-interactions:** Fade/slide-in on new messages, floating scroll-to-bottom `↓` button, and a compact green/amber LLM status dot beside `Pingling` (replacing the large offline banner).
- **Responsive mobile layout:** Narrow screens (`≤ 820px`) show one pane at a time with a `←` back button in the chat header.
- **Built-in emoji picker:** Lightweight `☺` drawer right beside the `Я` Cyrillic helper drawer.

## [0.4.2] - 2026-12-27

### Changed
- **Re-engineered 4 personas across the personality spectrum** (`packs/ru/personas.json`, `scripts/build_ru_pack.py`): each character now has a distinct temperament, real flaw/pushback rule, concrete daily routine, and recognizable texting voice fingerprint (**Артём**: spontaneous/chaotic lowercase; **Дмитрий**: dry/blunt clipped sentences; **Елена Сергеевна**: composed/demanding formal `вы`; **Мария**: expressive/perceptive warm rhythm).

## [0.4.1] - 2026-12-27

### Added
- **Animated typing bubble:** Classic 3-dot WhatsApp-style incoming typing bubble rendered at the bottom of the chat feed while waiting for the character's reply.

## [0.4.0] - 2026-12-27

Natural conversation consistency improvements (kept intentionally lean for small local models):

### Added
- **Clock & time-gap context:** Injects current local time/part-of-day (`Sunday, 03:10 (late night)`) and relative gap since the last message (`just now`, `12 min ago`, `2 days ago`).
- **Lean 2-step CoT prompting:** Prompts the local model to think briefly inside `<think>...</think>` (1. react naturally to Hambam's actual point, 2. optionally include 1–2 hint words without forcing it — zero is fine), then output only the final WhatsApp message. `<think>` blocks (including truncated unclosed ones) are stripped before display.
- **Time- and thread-aware hint filtering:** Drops mismatched time-of-day greetings (`good evening` at 9 AM) and suppresses greeting hints mid-conversation (within 30 min of a persona turn).
- **Light anti-repetition sampling:** Sends `presence_penalty: 0.3` and `frequency_penalty: 0.2` with automatic fallback retry on HTTP 400/422 for servers that omit them.

### Changed
- **Faster memory extraction:** Extracts durable facts and open plans/meetings every **4** user turns instead of 8.

## [0.3.2] - 2026-12-27

### Fixed
- **Instant outgoing message display:** Render the user's message optimistically on Enter with a single pending tick (`✓`), upgrading to double blue ticks (`✓✓`) once the server responds (and rolling back cleanly if the local LLM request fails).

## [0.3.1] - 2026-12-27

### Fixed
- **Stale browser cache:** Added `Cache-Control: no-store, max-age=0` middleware on `/` and `/static/*` plus `?v=0.3.1` asset URLs in `index.html` so Chrome always loads the latest WhatsApp bubble styles and Diglot-Weave token renderer immediately.

## [0.3.0] - 2026-12-27

Diglot-Weave architecture and WhatsApp bubble polish:

### Changed
- **English-only LLM + deterministic Python injection (`pingling/weaver.py`):** Local LLMs now generate **100% fluent English** in character (guided by subtle target-word hints); Python deterministically weaves canonical Russian words/phrases from the active sublevel (plus mastered refreshers). Eliminates LLM transliteration errors and cuts LLM calls per turn in half.
- **Script progression (`A0–A2` vs `B1–B2`):** Cyrillic is dropped completely in **A0–A2** (100% phonetic Latin transliteration). Starting at **B1 → B2**, `p%` of woven Russian tokens render linearly from **`10%` to `100%` Cyrillic**, with **transliteration on hover**.
- **Rolling-window mastery (`W = 10`):** Replaced LLM-based turn grading with deterministic click telemetry stored in `item_events`. An item is mastered when `no_click / 10 > 0.80` (≥ 9 clean reads out of the last 10 finalized appearances). Events commit **only after Hambam sends a reply**. Sublevels advance silently when **all (100%)** words in the pool are mastered.

### Added
- **Click-for-meaning popover:** Clicking any highlighted Russian word opens a floating bubble showing its English meaning (and transliteration for B1–B2 Cyrillic tokens) and logs `POST /api/messages/{message_id}/click`.
- **Unit tests:** `tests/test_weaver.py` and updated `tests/test_engine_and_llm.py` / `tests/test_api_e2e.py`.

### Fixed
- **Oversized WhatsApp message bubbles:** Moved `white-space: pre-wrap` strictly onto `.bubble-text` and removed HTML template indentation newlines inside `.bubble`.

## [0.2.0] - 2026-12-26

Complete redesign around calm, emergent bilingual immersion:

### Added
- **WhatsApp-style web UI** (`pingling/static/`): dark/light theme, left chat list with circular avatars and unread green badges, patterned chat background, rounded bubbles with timestamps and `✓✓` ticks, `typing…` indicator, quiet level headline + decoupled `words learned` badge, surprise level-up event pills, and optional Cyrillic key drawer.
- **4 St. Petersburg personas** (`packs/ru/personas.json`) anchored to learner **Hambam** (26, visiting PhD researcher at СПбГУ): **Артём** (roommate, 28, `ты`), **Дмитрий** (lab coworker, 30, `ты`), **Елена Сергеевна** (supervisor, 45, `вы`), and **Мария** (close friend, 25, `ты`).
- **Real CEFR A0–B2 Russian pack** (`scripts/build_ru_pack.py` → `packs/ru/`): 120 topic-based sublevels and **3,443 unique Russian items** combining curated A0 survival basics with **SMARTool (`smartool/data-rus-eng`, CC BY 4.0, DOI `10.18710/QNAPNE`)** across A1–B2.
- **Silent evaluation & surprise progression** (`pingling/engine.py`): hidden per-item mastery scores (`0.0 → 1.0`, mastered at `≥ 0.80` with `≥ 2` unassisted hits), non-accumulative refreshers from past sublevels, and silent advancement at `≥ 80%` pool mastery.
- **Persistent per-persona memory** (`persona_memory` SQLite table + silent fact extraction every 8 user turns) paired with fixed identity anchoring in every system prompt.
- **Proactive messaging scheduler** (`pingling/proactive.py`): time-window, weekday, cooldown, and unread-cap rules per persona.
- **Strictly local LLM client** (`pingling/llm.py`) supporting `LM Studio`, `Ollama`, and `llama.cpp` with loopback proxy bypass, `<think>...</think>` stripping, `json_schema` → `json_object` fallback, and temperature-0 repair retry (no canned offline fallback).
- **License:** MIT + NO CLAUDE License (`MITNC-1.0`).
