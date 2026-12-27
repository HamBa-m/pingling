"""Learner-friendly phonetic transliteration helpers for Russian."""
from __future__ import annotations

DEFAULT_TRANSLIT_MAP: dict[str, str] = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d",
    "е": "e", "ё": "yo", "ж": "zh", "з": "z", "и": "i",
    "й": "y", "к": "k", "л": "l", "м": "m", "н": "n",
    "о": "o", "п": "p", "р": "r", "с": "s", "т": "t",
    "у": "u", "ф": "f", "х": "kh", "ц": "ts", "ч": "ch",
    "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "'",
    "э": "e", "ю": "yu", "я": "ya",
}
_RU_VOWELS = frozenset("аеёиоуыэюя")
_IOTATION_TRIGGERS = _RU_VOWELS | frozenset("ьъ")


def cyrillic_to_phonetic(text: str) -> str:
    out: list[str] = []
    for i, ch in enumerate(text):
        low = ch.lower()
        if low not in DEFAULT_TRANSLIT_MAP:
            out.append(ch)
            continue
        prev = text[i - 1].lower() if i > 0 else ""
        if low == "е" and (i == 0 or not prev.isalpha() or prev in _IOTATION_TRIGGERS):
            mapped = "ye"
        else:
            mapped = DEFAULT_TRANSLIT_MAP[low]
        if ch.isupper() and mapped:
            mapped = mapped[0].upper() + mapped[1:]
        out.append(mapped)
    return "".join(out)
