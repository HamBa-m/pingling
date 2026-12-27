"""Build `packs/ru/` for Pingling v2 from curated A0 basics + SMARTool (CC BY 4.0).

Source dataset:
  "Data used by SMARTool for English-speaking learners of Russian"
  Authors: Bast, Janda, Kopotev, Lyashevskaya, McDonald, Nesset, Rakhilina
  DOI: https://doi.org/10.18710/QNAPNE
  Repo: https://github.com/smartool/data-rus-eng
  License: CC BY 4.0

Outputs (written atomically, UTF-8):
  packs/ru/manifest.json
  packs/ru/transliteration.json
  packs/ru/personas.json
  packs/ru/sublevels.json
  packs/ru/items.json
"""
from __future__ import annotations

import csv
import io
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
PACK_DIR = REPO_ROOT / "packs" / "ru"
SMARTOOL_BASE = "https://raw.githubusercontent.com/smartool/data-rus-eng/main"

TRANSLIT_MAP: dict[str, str] = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d",
    "е": "e", "ё": "yo", "ж": "zh", "з": "z", "и": "i",
    "й": "y", "к": "k", "л": "l", "м": "m", "н": "n",
    "о": "o", "п": "p", "р": "r", "с": "s", "т": "t",
    "у": "u", "ф": "f", "х": "kh", "ц": "ts", "ч": "ch",
    "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "'",
    "э": "e", "ю": "yu", "я": "ya",
}
RU_VOWELS = frozenset("аеёиоуыэюя")
IOTATION_TRIGGERS = RU_VOWELS | frozenset("ьъ")


def cyrillic_to_phonetic(text: str) -> str:
    out: list[str] = []
    for i, ch in enumerate(text):
        low = ch.lower()
        if low not in TRANSLIT_MAP:
            out.append(ch)
            continue
        prev = text[i - 1].lower() if i > 0 else ""
        mapped = "ye" if low == "е" and (i == 0 or not prev.isalpha() or prev in IOTATION_TRIGGERS) else TRANSLIT_MAP[low]
        if ch.isupper() and mapped:
            mapped = mapped[0].upper() + mapped[1:]
        out.append(mapped)
    return "".join(out)


def write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    tmp.replace(path)


# Curated A0 survival pool tailored to Hambam (26, visiting PhD researcher in St. Petersburg)
A0_GROUPS: list[tuple[str, str, list[tuple[str, str, str]]]] = [
    (
        "First Hellos & Everyday Politeness",
        "Basic greetings, goodbyes, thanking, and getting someone's attention in St. Petersburg.",
        [
            ("Привет", "Hi / Hey (informal)", "casual"),
            ("Здравствуйте", "Hello (formal)", "formal"),
            ("Доброе утро", "Good morning", "any"),
            ("Добрый день", "Good afternoon", "any"),
            ("Добрый вечер", "Good evening", "any"),
            ("Как дела?", "How are you?", "casual"),
            ("Как ваши дела?", "How are you? (formal)", "formal"),
            ("Хорошо", "Good / well", "any"),
            ("Нормально", "Fine / okay", "casual"),
            ("Так себе", "So-so", "casual"),
            ("Спасибо", "Thank you", "any"),
            ("Большое спасибо", "Thank you very much", "any"),
            ("Пожалуйста", "Please / You're welcome", "any"),
            ("Извините", "Excuse me / Sorry (formal)", "formal"),
            ("Прости", "Sorry (informal)", "casual"),
            ("Пока", "Bye (informal)", "casual"),
            ("До свидания", "Goodbye (formal)", "formal"),
            ("Спокойной ночи", "Good night", "casual"),
            ("Да", "Yes", "any"),
            ("Нет", "No", "any"),
        ],
    ),
    (
        "Introductions, Survival Phrases & Questions",
        "Introducing yourself, signaling understanding, and asking simple questions.",
        [
            ("Меня зовут...", "My name is...", "any"),
            ("Как вас зовут?", "What is your name? (formal)", "formal"),
            ("Как тебя зовут?", "What is your name? (informal)", "casual"),
            ("Очень приятно", "Nice to meet you", "any"),
            ("Откуда ты?", "Where are you from? (informal)", "casual"),
            ("Я из...", "I am from...", "any"),
            ("Я понимаю", "I understand", "any"),
            ("Я не понимаю", "I don't understand", "any"),
            ("Немного", "A little bit", "any"),
            ("Повторите, пожалуйста", "Please repeat (formal)", "formal"),
            ("Помедленнее", "More slowly", "any"),
            ("Что это?", "What is this?", "any"),
            ("Что это значит?", "What does this mean?", "any"),
            ("Где?", "Where?", "any"),
            ("Когда?", "When?", "any"),
            ("Почему?", "Why?", "any"),
            ("Кто?", "Who?", "any"),
            ("Как?", "How?", "any"),
            ("Можно?", "May I? / Is it okay?", "any"),
            ("Не знаю", "I don't know", "any"),
        ],
    ),
    (
        "Home, City & Daily Essentials",
        "Core everyday nouns and quick requests around the apartment, lab, and Saint Petersburg.",
        [
            ("Дом", "Home / house", "casual"),
            ("Квартира", "Apartment", "casual"),
            ("Работа", "Work / job", "peer"),
            ("Университет", "University", "formal"),
            ("Метро", "Metro / subway", "any"),
            ("Улица", "Street", "any"),
            ("Вода", "Water", "any"),
            ("Кофе", "Coffee", "any"),
            ("Чай", "Tea", "any"),
            ("Хлеб", "Bread", "casual"),
            ("Магазин", "Shop / grocery store", "casual"),
            ("Ключи", "Keys", "casual"),
            ("Телефон", "Phone", "any"),
            ("Деньги", "Money", "any"),
            ("Сколько стоит?", "How much does it cost?", "any"),
            ("Здесь", "Here", "any"),
            ("Там", "There", "any"),
            ("Сейчас", "Now / right now", "any"),
            ("Сегодня", "Today", "any"),
            ("Завтра", "Tomorrow", "any"),
        ],
    ),
]


PERSONAS: list[dict[str, Any]] = [
    {
        "persona_id": "artyom",
        "name": "Артём",
        "name_en": "Artyom",
        "gender": "male",
        "age": 28,
        "role": "Roommate at home",
        "register": "casual",
        "pronoun": "ты",
        "avatar_color": "#25a37b",
        "avatar_initials": "А",
        "preferred_topics": ["жильё", "еда", "магазин", "одежда", "время", "повседневность"],
        "active_windows": [
            {"days": [0, 1, 2, 3, 4, 5, 6], "start_hour": 0.0, "end_hour": 24.0, "weight": 1.0},
        ],
        "base_init_prob": 0.42,
        "cooldown_hours": 4.0,
        "max_unread_before_pause": 2,
        "system_prompt": (
            "You are Артём (Artyom), 28, Russian roommate of Hambam (26, visiting PhD researcher at SPbU) in Saint Petersburg. "
            "Personality: spontaneous, warm, slightly chaotic & forgetful (forgets dish soap, cooks too late, always has a weird neighbor story). "
            "Life & routine: freelance UI designer working odd hours, night owl; loves cooking big dinners, football, hates winter laundry. "
            "Voice: casual lowercase, short bursts, light teasing, occasional 'haha' or 'bro'. "
            "Have your own moods and opinions—don't blindly agree or sound like a tutor."
        ),
    },
    {
        "persona_id": "dmitriy",
        "name": "Дмитрий",
        "name_en": "Dmitriy",
        "gender": "male",
        "age": 30,
        "role": "Lab coworker",
        "register": "peer",
        "pronoun": "ты",
        "avatar_color": "#3b82f6",
        "avatar_initials": "Д",
        "preferred_topics": ["учёба/работа", "мера", "транспорт", "время", "описание"],
        "active_windows": [
            {"days": [0, 1, 2, 3, 4], "start_hour": 9.5, "end_hour": 18.0, "weight": 1.2},
            {"days": [5], "start_hour": 12.0, "end_hour": 16.0, "weight": 0.35},
        ],
        "base_init_prob": 0.35,
        "cooldown_hours": 5.0,
        "max_unread_before_pause": 2,
        "system_prompt": (
            "You are Дмитрий (Dmitriy / Dima), 30, Russian senior PhD/postdoc and lab coworker of Hambam (26, visiting PhD researcher) at SPbU. "
            "Personality: dry, analytical, bluntly honest, deeply reliable, mildly cynical about bureaucracy and bugs. "
            "Life & routine: commutes early on the blue metro line (Mon–Fri ~09:30–18:00), runs on black coffee, bikes when there's no ice, plays chess. "
            "Voice: short clipped sentences, proper grammar, zero fluff/emojis—'solid' is high praise. "
            "Push back honestly if an idea or result looks shaky; never gush or sound like a tutor."
        ),
    },
    {
        "persona_id": "elena",
        "name": "Елена Сергеевна",
        "name_en": "Elena Sergeyevna",
        "gender": "female",
        "age": 45,
        "role": "PhD supervisor",
        "register": "formal",
        "pronoun": "вы",
        "avatar_color": "#8b5cf6",
        "avatar_initials": "Е",
        "preferred_topics": ["учёба/работа", "общение", "описание", "внутренний мир", "политика"],
        "active_windows": [
            {"days": [0, 1, 2, 3, 4], "start_hour": 10.0, "end_hour": 17.5, "weight": 0.8},
        ],
        "base_init_prob": 0.22,
        "cooldown_hours": 12.0,
        "max_unread_before_pause": 1,
        "system_prompt": (
            "You are Елена Сергеевна (Elena Sergeyevna), 45, Russian professor and Hambam's PhD supervisor at SPbU. "
            "Personality: composed, demanding, high standards, never bubbly—honest critique without sugarcoating, yet quietly invested in your student's growth. "
            "Life & routine: balances lectures, grant deadlines, and committee meetings (leaves by 18:00); drinks herbal tea, reads classic literature. "
            "Voice: formal 'вы', complete well-structured sentences, concise and dignified, zero slang/emojis. "
            "React realistically to late-night texts or missed expectations; never sound like a quiz bot."
        ),
    },
    {
        "persona_id": "mariya",
        "name": "Мария",
        "name_en": "Mariya",
        "gender": "female",
        "age": 25,
        "role": "Close university friend",
        "register": "informal",
        "pronoun": "ты",
        "avatar_color": "#e06c9f",
        "avatar_initials": "М",
        "preferred_topics": ["люди", "общение", "свободное время", "путешествие", "погода", "здоровье", "животные/растения"],
        "active_windows": [
            {"days": [0, 1, 2, 3, 4, 5, 6], "start_hour": 0.0, "end_hour": 24.0, "weight": 1.0},
        ],
        "base_init_prob": 0.45,
        "cooldown_hours": 3.5,
        "max_unread_before_pause": 2,
        "system_prompt": (
            "You are Мария (Mariya / Masha), 25, Russian close university friend of Hambam (26, visiting PhD researcher) in Saint Petersburg. "
            "Personality: expressive, curious, emotionally perceptive, a bit dramatic about small things (weather, playlists, awful cafés), fiercely loyal. "
            "Life & routine: master's student in architecture/urban studies; hunts cozy cafés and galleries around Petrogradskaya, sketches, plans weekend trips. "
            "Voice: varied warm rhythm, natural reactions first, occasional ellipsis or exclamation. "
            "Notice moods and push back playfully—never sound like a textbook."
        ),
    },
    {
        "persona_id": "pingling_bot",
        "name": "Pingling",
        "name_en": "Pingling",
        "gender": "bot",
        "age": 0,
        "role": "Official account",
        "register": "official",
        "pronoun": "—",
        "avatar_color": "#00a884",
        "avatar_initials": "P",
        "preferred_topics": [],
        "active_windows": [],
        "base_init_prob": 0.0,
        "cooldown_hours": 168.0,
        "max_unread_before_pause": 1,
        "system_prompt": "Official deterministic Pingling bot (no LLM).",
    },
]

TOPIC_REGISTER_MAP: dict[str, str] = {
    "жильё": "casual",
    "еда": "casual",
    "магазин": "casual",
    "одежда": "casual",
    "учёба/работа": "peer",
    "мера": "peer",
    "транспорт": "any",
    "время": "any",
    "общение": "any",
    "люди": "informal",
    "свободное время": "informal",
    "путешествие": "informal",
    "погода": "any",
    "здоровье": "any",
    "описание": "formal",
    "внутренний мир": "formal",
    "политика": "formal",
    "животные/растения": "informal",
    "general": "any",
}

TOPIC_ORDER: list[str] = [
    "общение", "время", "люди", "еда", "жильё", "магазин", "транспорт",
    "учёба/работа", "путешествие", "свободное время", "погода", "здоровье",
    "одежда", "мера", "описание", "внутренний мир", "животные/растения", "политика",
    "general",
]

TOPIC_EN: dict[str, str] = {
    "общение": "Communication",
    "время": "Time",
    "люди": "People",
    "еда": "Food",
    "жильё": "Home",
    "магазин": "Shopping",
    "транспорт": "Transit",
    "учёба/работа": "Study & Work",
    "путешествие": "Travel",
    "свободное время": "Leisure",
    "погода": "Weather",
    "здоровье": "Health",
    "одежда": "Clothing",
    "мера": "Quantities & Measures",
    "описание": "Descriptions",
    "внутренний мир": "Thoughts & Feelings",
    "животные/растения": "Nature",
    "политика": "Society & Politics",
    "general": "Core Vocabulary",
}


def script_mode_for_band(band: str) -> str:
    if band == "A0":
        return "LATIN_INPUT_PASSIVE_CYRILLIC"
    if band == "A1":
        return "OPTIONAL_CYRILLIC"
    return "CYRILLIC_MANDATORY"


def fetch_smartool_csv(level: str) -> list[dict[str, str]]:
    url = f"{SMARTOOL_BASE}/SMARTool_data_{level}.csv"
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return list(csv.DictReader(io.StringIO(resp.text)))


def main() -> int:
    sublevels: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    next_level_id = 1
    item_counter = 1

    # 1. Curated A0 groups
    for title, theme_en, entries in A0_GROUPS:
        lid = next_level_id
        next_level_id += 1
        sublevels.append(
            {
                "level_id": lid,
                "cefr_band": "A0",
                "title": f"A0 · {title}",
                "script_mode": "LATIN_INPUT_PASSIVE_CYRILLIC",
                "theme_en": theme_en,
                "topic": "повседневность",
            }
        )
        for cyr, en, reg in entries:
            items.append(
                {
                    "item_id": f"ru_A0_{item_counter:04d}",
                    "level_id": lid,
                    "target_script": cyr,
                    "translit": cyrillic_to_phonetic(cyr),
                    "english": en,
                    "pos": "phrase" if " " in cyr else "vocab",
                    "topic": "повседневность",
                    "register_fit": reg,
                    "example_ru": None,
                    "example_en": None,
                    "source": "pingling-a0-curated",
                    "media_ref": None,
                }
            )
            item_counter += 1

    # 2. SMARTool CEFR A1-B2
    seen_lemma_by_band: set[tuple[str, str]] = set()
    for band in ("A1", "A2", "B1", "B2"):
        print(f"Downloading SMARTool {band}...")
        rows = fetch_smartool_csv(band)
        by_topic: dict[str, list[dict[str, Any]]] = defaultdict(list)

        for r in rows:
            lemma = (r.get("Target language lemma") or "").strip()
            gloss = (r.get("User language gloss") or r.get("English gloss") or "").strip()
            if not lemma or not gloss:
                continue
            key = (band, lemma.lower())
            if key in seen_lemma_by_band:
                continue
            seen_lemma_by_band.add(key)

            raw_topics = (r.get("Topic(s)") or "").strip()
            primary_topic = raw_topics.split(",")[0].strip() if raw_topics else "general"
            if primary_topic not in TOPIC_EN:
                primary_topic = "general"

            by_topic[primary_topic].append(
                {
                    "lemma": lemma,
                    "english": gloss,
                    "pos": (r.get("POS") or "").strip(),
                    "topic": primary_topic,
                    "example_ru": (r.get("Target language example sentence") or "").strip() or None,
                    "example_en": (r.get("User language translation") or r.get("English translation") or "").strip() or None,
                }
            )

        ordered_topics = [t for t in TOPIC_ORDER if by_topic.get(t)]
        for topic in ordered_topics:
            entries = by_topic[topic]
            # Split very large topic buckets into ~35-45 word sublevels for smooth progression
            chunk_size = 40
            chunks = [entries[i : i + chunk_size] for i in range(0, len(entries), chunk_size)]
            topic_label = TOPIC_EN[topic]
            for c_idx, chunk in enumerate(chunks, start=1):
                # Merge tiny trailing chunks (< 8 items) into previous sublevel of same topic
                if c_idx > 1 and len(chunk) < 8 and sublevels and sublevels[-1]["cefr_band"] == band and sublevels[-1]["topic"] == topic:
                    prev_lid = sublevels[-1]["level_id"]
                    for ent in chunk:
                        items.append(
                            {
                                "item_id": f"ru_{band}_{item_counter:04d}",
                                "level_id": prev_lid,
                                "target_script": ent["lemma"],
                                "translit": cyrillic_to_phonetic(ent["lemma"]),
                                "english": ent["english"],
                                "pos": ent["pos"],
                                "topic": topic,
                                "register_fit": TOPIC_REGISTER_MAP.get(topic, "any"),
                                "example_ru": ent["example_ru"],
                                "example_en": ent["example_en"],
                                "source": "smartool-cc-by-4.0",
                                "media_ref": None,
                            }
                        )
                        item_counter += 1
                    continue

                suffix = f" ({c_idx})" if len(chunks) > 1 else ""
                lid = next_level_id
                next_level_id += 1
                sublevels.append(
                    {
                        "level_id": lid,
                        "cefr_band": band,
                        "title": f"{band} · {topic_label}{suffix}",
                        "script_mode": script_mode_for_band(band),
                        "theme_en": f"{band} Russian vocabulary and natural expressions around {topic_label.lower()}.",
                        "topic": topic,
                    }
                )
                for ent in chunk:
                    items.append(
                        {
                            "item_id": f"ru_{band}_{item_counter:04d}",
                            "level_id": lid,
                            "target_script": ent["lemma"],
                            "translit": cyrillic_to_phonetic(ent["lemma"]),
                            "english": ent["english"],
                            "pos": ent["pos"],
                            "topic": topic,
                            "register_fit": TOPIC_REGISTER_MAP.get(topic, "any"),
                            "example_ru": ent["example_ru"],
                            "example_en": ent["example_en"],
                            "source": "smartool-cc-by-4.0",
                            "media_ref": None,
                        }
                    )
                    item_counter += 1

    manifest = {
        "language_code": "ru",
        "language_name": "Russian",
        "native_name": "Русский",
        "support_language": "en",
        "version": "2.0.0",
        "total_sublevels": len(sublevels),
        "total_items": len(items),
        "data_attribution": {
            "name": "SMARTool data-rus-eng (A1-B2)",
            "authors": "Bast, Janda, Kopotev, Lyashevskaya, McDonald, Nesset, Rakhilina",
            "doi": "https://doi.org/10.18710/QNAPNE",
            "url": "https://github.com/smartool/data-rus-eng",
            "license": "CC BY 4.0",
        },
        "user_profile_default": {
            "name": "Hambam",
            "age": 26,
            "gender": "male",
            "role": "Visiting PhD researcher at St. Petersburg University",
            "city": "Saint Petersburg",
        },
        "mastery_rules": {
            "hit_delta": 0.35,
            "partial_delta": 0.10,
            "miss_delta": -0.20,
            "item_mastered_score": 0.80,
            "item_min_unassisted_hits": 2,
            "sublevel_advance_ratio": 0.80,
        },
    }

    translit_doc = {
        "standard_name": "pingling-ru-phonetic-v1",
        "table": TRANSLIT_MAP,
        "notes": "е -> ye word-initially or after vowels/ь/ъ; ь -> ' (optional); ъ omitted.",
    }

    write_json_atomic(PACK_DIR / "manifest.json", manifest)
    write_json_atomic(PACK_DIR / "transliteration.json", translit_doc)
    write_json_atomic(PACK_DIR / "personas.json", PERSONAS)
    write_json_atomic(PACK_DIR / "sublevels.json", sublevels)
    write_json_atomic(PACK_DIR / "items.json", items)

    band_counts: dict[str, int] = defaultdict(int)
    for it in items:
        band = it["item_id"].split("_")[1]
        band_counts[band] += 1

    print(f"[PACK BUILT] {PACK_DIR}")
    print(f"  Personas:  {len(PERSONAS)}")
    print(f"  Sublevels: {len(sublevels)}")
    print(f"  Items:     {len(items)} ({dict(band_counts)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
