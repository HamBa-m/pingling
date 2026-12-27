# Pingling

A calm, WhatsApp-style web app for **emergent Russian immersion** powered by local OpenAI-compatible LLMs (`LM Studio`, `Ollama`, `llama.cpp`).

No courses, no flashcards, no progress bars—just natural bilingual chats with four distinct Russian characters in Saint Petersburg while a silent engine tracks word mastery and advances sublevels by surprise.

See [docs/DESIGN.md](docs/DESIGN.md) for the full v2.0 architecture specification and [CHANGELOG.md](CHANGELOG.md) for release notes.

---

## Characters (v1)

You play **Hambam** (26, male, visiting PhD researcher at St. Petersburg University):

| Character | Profile | Register |
| :--- | :--- | :--- |
| **Артём** *(Artyom)* | Roommate at home, 28, male | Casual / domestic (`ты`) |
| **Дмитрий** *(Dmitriy)* | Lab coworker, 30, male | Peer-professional (`ты`) |
| **Елена Сергеевна** *(Elena Sergeyevna)* | PhD supervisor, 45, female | Formal / academic (`вы`) |
| **Мария** *(Mariya)* | Close university friend, 25, female | Warm informal (`ты`) |

Each persona keeps its fixed identity anchor in every system prompt, builds persistent long-term memory notes (`persona_memory`), and can initiate messages proactively based on local time windows and cooldowns.

---

## Curriculum Data (A0 → B2)

- **120 topic-based sublevels**, **3,443 unique Russian items** (`A0: 60`, `A1: 482`, `A2: 478`, `B1: 778`, `B2: 1,645`).
- **A0:** Curated Saint Petersburg survival basics (`LATIN_INPUT_PASSIVE_CYRILLIC`).
- **A1–B2:** Sourced from **SMARTool (`smartool/data-rus-eng`)** — Bast, Janda, Kopotev, Lyashevskaya, McDonald, Nesset, Rakhilina (DOI: `10.18710/QNAPNE`, **CC BY 4.0**).
- **Diglot-Weave immersion:** Your local LLM writes **100% fluent English** in character; Python deterministically swaps active-level words/phrases into canonical Russian.
- **Click & hover UI:** Click any highlighted Russian word for its English meaning popover. Cyrillic is dropped during **A0–A2**, then ramps linearly from **`10%` (B1 start) to `100%` (B2 end)** with **transliteration on hover**.
- **Silent `W = 10` mastery:** Reading events commit only after you reply; a word is mastered when `no_click / 10 > 0.80` (≥ 9/10 clean reads). Sublevels advance silently when all words are mastered.

---

## Quickstart

### 1. Environment Setup
```bash
uv venv .venv
uv pip install --python .venv/Scripts/python.exe -e ".[dev]"
```

### 2. Rebuild the Russian Pack (optional — prebuilt in `packs/ru/`)
```bash
.venv/Scripts/python scripts/build_ru_pack.py
```

### 3. Run Tests
```bash
.venv/Scripts/python -m pytest -v
```

### 4. Start Pingling
```bash
.venv/Scripts/python -m pingling --host 127.0.0.1 --port 8000
```
Open `http://127.0.0.1:8000`, click **⚙ Settings**, pick your local LLM server preset (`LM Studio :1234`, `Ollama :11434`, or `llama.cpp :8080`), click **Test**, save, and start chatting.

> **Strictly local LLM:** Pingling intentionally has no canned offline fallback—emergent bilingual conversation requires a running local LLM server.

---

## License & Attribution

- **Source code:** **MIT + NO CLAUDE License (MITNC-1.0)** (`SPDX-License-Identifier: LicenseRef-MITNC-1.0`). Source-available (not OSI-approved open source). See [LICENSE](LICENSE).
- **Russian A1–B2 dataset (`packs/ru/`):** Derived from [SMARTool `data-rus-eng`](https://github.com/smartool/data-rus-eng) (DOI: `10.18710/QNAPNE`), licensed under **CC BY 4.0**.
