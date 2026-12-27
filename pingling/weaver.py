"""Deterministic English -> Russian Diglot-Weave token injector & B1-B2 Cyrillic ramp.

Replaces matching English words/phrases in fluent English LLM output with canonical
Russian items from the active sublevel (plus optional mastered refreshers).
Zero LLM hallucination of Russian spelling or transliteration.
"""
from __future__ import annotations

import random
import re
from typing import Any

_PAREN_RE = re.compile(r"\([^)]*\)")
_CLEAN_EDGE_RE = re.compile(r"^[\s\"'.,!?;:…]+|[\s\"'.,!?;:…]+$")


def extract_english_aliases(gloss: str) -> list[str]:
    """Turn a gloss like 'Hi / Hey (informal)' into clean lowercase match phrases."""
    stripped = _PAREN_RE.sub("", gloss)
    parts = re.split(r"[/;,]", stripped)
    out: list[str] = []
    seen: set[str] = set()
    for raw in parts:
        cleaned = _CLEAN_EDGE_RE.sub("", raw).strip().lower()
        # Drop placeholder ellipses and super-short ambiguous 1-letter tokens
        cleaned = cleaned.replace("...", "").strip()
        if len(cleaned) < 2:
            continue
        # Avoid replacing ultra-high-frequency glue words like "to", "a", "in", "it", "be"
        if cleaned in {"to", "in", "on", "at", "of", "is", "it", "be", "an", "as", "or", "by", "my", "we", "me", "he"}:
            continue
        if cleaned not in seen:
            seen.add(cleaned)
            out.append(cleaned)
    return out


def cyrillic_probability_for_level(
    cefr_band: str,
    level_id: int,
    first_b1_level: int,
    last_b2_level: int,
) -> float:
    """Return probability p in [0.0, 1.0] that a woven Russian token renders in Cyrillic.

    - A0, A1, A2: 0.0 (100% transliterated Latin, Cyrillic dropped entirely)
    - B1 start -> B2 end: linear ramp from 0.10 to 1.00
    """
    if cefr_band in ("A0", "A1", "A2"):
        return 0.0
    if last_b2_level <= first_b1_level:
        return 1.0 if cefr_band == "B2" else 0.10
    progress = (level_id - first_b1_level) / (last_b2_level - first_b1_level)
    progress = max(0.0, min(1.0, progress))
    return round(0.10 + 0.90 * progress, 4)


def _match_case(src: str, target: str) -> str:
    if not src or not target:
        return target
    if src[0].isupper():
        return target[0].upper() + target[1:]
    return target.lower() if len(target) > 1 and target[0].isupper() and not target[1].isupper() else target


def _clean_ru_display(text: str) -> str:
    return text.rstrip(".?!").strip()


def _alias_regex(alias: str) -> re.Pattern[str]:
    esc = re.escape(alias)
    # Allow simple English plural suffix 's'/'es' for single-word nouns/verbs >= 3 chars
    if " " not in alias and len(alias) >= 3 and alias.isalpha():
        return re.compile(rf"(?<!\w)({esc}(?:es|s)?)(?!\w)", flags=re.IGNORECASE)
    return re.compile(rf"(?<!\w)({esc})(?!\w)", flags=re.IGNORECASE)


def weave_russian_tokens(
    english_text: str,
    candidate_items: list[dict[str, Any]],
    cyrillic_prob: float = 0.0,
    max_replacements: int = 5,
    rng: random.Random | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Replace matching English words/phrases with structured Russian tokens.

    Returns:
      tokens: list of {"type": "text", "text": str} OR
              {"type": "ru", "item_id": str, "display": str, "render_script": "translit"|"cyrillic",
               "target_script": str, "translit": str, "english": str, "original": str}
      injected_item_ids: ordered list of distinct item_ids woven into this message
    """
    if not english_text:
        return [], []
    if not candidate_items:
        return [{"type": "text", "text": english_text}], []

    chooser = rng if rng is not None else random
    # Build (alias, item) pairs sorted longest-phrase-first to prefer richer matches
    pairs: list[tuple[str, re.Pattern[str], dict[str, Any]]] = []
    for it in candidate_items:
        for alias in extract_english_aliases(str(it.get("english", ""))):
            pairs.append((alias, _alias_regex(alias), it))
    pairs.sort(key=lambda t: len(t[0]), reverse=True)

    # Find non-overlapping match spans, limiting to 1 occurrence per item_id (up to max_replacements)
    chosen_spans: list[tuple[int, int, str, dict[str, Any]]] = []
    used_items: set[str] = set()

    def _overlaps(start: int, end: int) -> bool:
        return any(not (end <= s or start >= e) for s, e, _, _ in chosen_spans)

    for _alias, pat, it in pairs:
        if len(chosen_spans) >= max_replacements:
            break
        iid = str(it["item_id"])
        if iid in used_items:
            continue
        for match in pat.finditer(english_text):
            s, e = match.span()
            if _overlaps(s, e):
                continue
            chosen_spans.append((s, e, match.group(0), it))
            used_items.add(iid)
            break

    if not chosen_spans:
        return [{"type": "text", "text": english_text}], []

    chosen_spans.sort(key=lambda t: t[0])
    tokens: list[dict[str, Any]] = []
    injected_ids: list[str] = []
    cursor = 0

    for s, e, orig, it in chosen_spans:
        if s > cursor:
            tokens.append({"type": "text", "text": english_text[cursor:s]})
        use_cyrillic = cyrillic_prob >= 1.0 or (cyrillic_prob > 0.0 and chooser.random() < cyrillic_prob)
        cyr = _clean_ru_display(str(it["target_script"]))
        tr = _clean_ru_display(str(it["translit"]))
        display = _match_case(orig, cyr if use_cyrillic else tr)
        iid = str(it["item_id"])
        tokens.append(
            {
                "type": "ru",
                "item_id": iid,
                "display": display,
                "render_script": "cyrillic" if use_cyrillic else "translit",
                "target_script": cyr,
                "translit": tr,
                "english": str(it["english"]),
                "original": orig,
            }
        )
        injected_ids.append(iid)
        cursor = e

    if cursor < len(english_text):
        tokens.append({"type": "text", "text": english_text[cursor:]})

    return tokens, injected_ids
