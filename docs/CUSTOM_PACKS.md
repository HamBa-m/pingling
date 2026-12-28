# Creating a Custom Language Pack

Pingling's engine, UI, Diglot-Weave, `W=10` mastery, and `/stats` dashboard are language-agnostic. You can create a pack for any target language (e.g., German, Spanish, Arabic, Japanese) by adding a directory under `packs/<lang_code>/` with the JSON files below.

## Required Files

```
packs/<lang_code>/
├── manifest.json     # Pack metadata & default user profile
├── personas.json     # 4 human personas + optional pingling_bot
├── sublevels.json    # Ordered CEFR sublevels (level_id = 1..N)
├── items.json        # Vocabulary/phrases mapped to level_id
└── holidays.json     # Optional cultural dates for the bot
```

### 1. `manifest.json`
```json
{
  "pack_id": "de",
  "language": "German",
  "total_sublevels": 60,
  "user_profile_default": {
    "name": "Alex",
    "age": 26,
    "gender": "male",
    "role": "visiting student in Berlin"
  }
}
```

### 2. `sublevels.json`
Each entry defines one ordered topic sublevel:
```json
[
  {
    "level_id": 1,
    "cefr_band": "A0",
    "title": "A0 · First Hellos & Everyday Basics",
    "script_mode": "translit",
    "theme_en": "First Hellos",
    "topic": "basics"
  }
]
```
- `cefr_band` must be one of `A0`, `A1`, `A2`, `B1`, `B2`.
- `A0–A2` render `translit`; `B1–B2` linearly ramp from `10% → 100%` `target_script`.

### 3. `items.json`
```json
[
  {
    "item_id": "de_a0_001",
    "level_id": 1,
    "target_script": "Guten Morgen",
    "translit": "Guten Morgen",
    "english": "good morning",
    "pos": "phrase",
    "topic": "greetings",
    "register_fit": "neutral",
    "example_ru": null,
    "example_en": null,
    "source": "curated",
    "media_ref": null
  }
]
```
- For Latin-script languages (German, Spanish, French), set `translit` equal to `target_script`.
- Keep `english` clean and lowercase (comma- or slash-separated aliases are supported).

### 4. `personas.json`
Array of personas with `persona_id`, `name`, `name_en`, `gender`, `age`, `role`, `register`, `pronoun`, `avatar_color`, `avatar_initials`, `preferred_topics`, `active_windows`, `base_init_prob`, `cooldown_hours`, `max_unread_before_pause`, and `system_prompt`.

- Use `{user_name}`, `{user_age}`, and `{user_role}` inside `system_prompt` to personalize automatically from onboarding.
- Drop square portrait images into `pingling/static/avatars/<persona_id>.jpg` (or `.png`/`.webp`).

### 5. `holidays.json` *(optional)*
Array of `{"month": 1, "day": 1, "name_en": "...", "name_ru": "...", "greeting": "..."}` entries read by `pingling/bot.py`.

## Loading Your Pack

Pass `--pack-dir` (or initialize `PinglingEngine(pack_dir=Path("packs/de"))`) and run tests to verify schema sync:
```bash
pytest -v
```
