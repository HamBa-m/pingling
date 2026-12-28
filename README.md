# Pingling

[![Tests](https://github.com/HamBa-m/pingling/actions/workflows/test.yml/badge.svg)](https://github.com/HamBa-m/pingling/actions/workflows/test.yml)
[![Release](https://img.shields.io/github/v/release/HamBa-m/pingling)](https://github.com/HamBa-m/pingling/releases/latest)
[![Last Commit](https://img.shields.io/github/last-commit/HamBa-m/pingling)](https://github.com/HamBa-m/pingling/commits/main)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
[![License: MITNC-1.0](https://img.shields.io/badge/license-MITNC--1.0-orange)](LICENSE)
[![Dataset: CC BY 4.0](https://img.shields.io/badge/data-CC%20BY%204.0-4c1)](https://github.com/smartool/data-rus-eng)

![Ollama](https://img.shields.io/badge/Ollama-000000?logo=ollama&logoColor=white)
![LM Studio](https://img.shields.io/badge/LM%20Studio-5B4FE9)
![llama.cpp](https://img.shields.io/badge/llama.cpp-333333)
![Gemini](https://img.shields.io/badge/Gemini-4285F4?logo=googlegemini&logoColor=white)
![DeepSeek](https://img.shields.io/badge/DeepSeek-4D6BFE)
![OpenAI](https://img.shields.io/badge/OpenAI-412991?logo=openai&logoColor=white)
![HuggingFace](https://img.shields.io/badge/HuggingFace-FFD21E?logo=huggingface&logoColor=black)

A calm, WhatsApp-style app for learning Russian just by chatting—**local-first** (`LM Studio`, `Ollama`, `llama.cpp`), with optional cloud API keys (`Gemini`, `DeepSeek`, `OpenAI`, `HuggingFace`).

No courses, no flashcards, no progress bars. Just text four characters living in Saint Petersburg while Russian words naturally slip into the conversation.

![Pingling Demo](docs/assets/demo.gif)

| Home | Chat & Meaning Popover | Learning Stats (`/stats`) |
| :---: | :---: | :---: |
| ![Pingling Home](docs/assets/home.jpg) | ![Chat view with Russian word popover](docs/assets/chat.png) | ![Learning Stats dashboard](docs/assets/stats.png) |

<details>
<summary>Settings (Local & Cloud presets + live GPU/CPU/RAM telemetry)</summary>

![Settings modal](docs/assets/settings.png)

</details>

---

## How It Works

1. **You chat normally in English.** Your local LLM replies in character in natural English.
2. **Russian swaps in automatically.** Matching words from your current level are swapped into Russian (**up to 5 per reply**, with at least **1 every 3 messages**).
3. **Click if you're stuck.** Tap any highlighted Russian word to see its meaning.
4. **Silent progress.** If you read a word cleanly **9 out of the last 10 times** (counted after you reply), it counts as learned. Finish a level's words and you quietly move up—surprise!
5. **Gradual Cyrillic.** Levels **A0–A2** use Latin letters only. From **B1 → B2**, Cyrillic fades in from **10% to 100%** (hover for transliteration).

---

## Characters

| Name | Who they are | Style |
| :--- | :--- | :--- |
| **Артём / Алина** | Roommate, 28 | Casual, chaotic, night owl |
| **Дмитрий / Дарья** | Lab coworker, 30 | Dry, blunt, coffee-fueled |
| **Елена Сергеевна / Сергей Петрович** | PhD supervisor, 45 | Formal (`вы`), sharp, demanding |
| **Мария / Максим** | Close friend, 25 | Warm, expressive, café-hunter |
| **Pingling ✓** | Official bot | Weekly reports, stats, Russian holidays *(works offline)* |

Names & genders adapt to your profile (switchable in onboarding or **Profile**). Characters remember past chats, reply on realistic schedules (`✓` sent → `✓✓` read → `typing…`, toggleable in **Settings → Chats → Realistic reply pace**), text you first during the day (mute anyone in Contact Info), and notice if you go quiet for **2+ days** (sending one in-character check-in and reacting naturally when you return).

---

## Data (`A0 → B2`)

- **120 sublevels**, **3,443 Russian words & phrases** (`A0: 60`, `A1: 482`, `A2: 478`, `B1: 778`, `B2: 1,645`).
- **A0:** Curated survival basics.
- **A1–B2:** [SMARTool `data-rus-eng`](https://github.com/smartool/data-rus-eng) — Bast, Janda, Kopotev, Lyashevskaya, McDonald, Nesset, Rakhilina (DOI: `10.18710/QNAPNE`, **CC BY 4.0**).

---

## Quickstart

**Windows (PowerShell):**
```bash
uv venv .venv
uv pip install --python .venv/Scripts/python.exe -e ".[dev]"
.venv/Scripts/python -m pingling --host 127.0.0.1 --port 8000
```

**macOS / Linux:**
```bash
uv venv .venv
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/python -m pingling --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` — on first launch, a quick **2-step setup guide** asks for your name, age, gender (adapting the cast to you), and local LLM (`LM Studio`, `Ollama`, or `llama.cpp`).

- **Learning stats dashboard:** `http://127.0.0.1:8000/stats` *(also linked inside **Profile → Journey**)*.
- **Logs & telemetry dashboard:** `http://127.0.0.1:8000/logs` *(metadata only, no chat text; also linked under **Settings → Advanced**)*.

*(Optional)* Run tests: `pytest -v` *(inside `.venv`)*  
*(Optional)* Rebuild the Russian pack: `python scripts/build_ru_pack.py`

> **LLM required:** Human chats need either a local LLM server (`LM Studio`, `Ollama`, `llama.cpp`) or an optional API key under **Settings → Cloud**. The **`Pingling ✓`** bot (`report`, `stats`, `words`, `review`, `holidays`, `help`) always works offline.

---

## Roadmap & Contributor To-Do

PRs and language packs are welcome! Good places to jump in:

- [ ] **New language packs** — build a second pack (e.g., German, Spanish, Arabic) following [docs/CUSTOM_PACKS.md](docs/CUSTOM_PACKS.md).
- [ ] **Smarter Diglot-Weave matching** — avoid replacing English discourse fillers (e.g., `"hey"` in `"But hey, ..."`, `"well"` in `"aligns well"`).
- [ ] **Images in chat (v2)** — one-way system → user images to illustrate words and situations.
- [ ] **Voice / TTS audio bubbles** — listening comprehension and pronunciation practice.
- [ ] **Backup & export** — one-click export/import of `item_mastery` and learned words (JSON / SQLite).
- [ ] **PWA / desktop notifications** — notify when a delayed realistic-pace reply arrives.
- [ ] **Light-mode & mobile polish** — audit spacing, popovers, and modals on narrow viewports.
- [ ] **Sidebar read-tick sync** — match the chat-list preview `✓` / `✓✓` to the actual `read_at` state of the last outgoing message.

---

## Docs & License

- Architecture: [docs/DESIGN.md](docs/DESIGN.md) · Custom language packs: [docs/CUSTOM_PACKS.md](docs/CUSTOM_PACKS.md) · Changes: [CHANGELOG.md](CHANGELOG.md)
- Code license: **MIT + NO CLAUDE License (`MITNC-1.0`)** — source-available, not OSI-approved open source. See [LICENSE](LICENSE).
- A1–B2 Russian dataset: **CC BY 4.0** (SMARTool).
