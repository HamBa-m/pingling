"""Dynamic persona gender variants and user-bio prompt templating."""
from __future__ import annotations

from pathlib import Path
from typing import Any

# Flipped cast when user chooses gender == "female"
# Keeps identical persona_id, schedule, register, topics, and chat history.
FEMALE_USER_VARIANTS: dict[str, dict[str, Any]] = {
    "artyom": {
        "name": "Алина",
        "name_en": "Alina",
        "gender": "female",
        "avatar_initials": "А",
        "avatar_stem": "alina",
        "system_prompt": (
            "You are Алина (Alina), 28, Russian roommate of {user_name} ({user_age}, {user_role}) in Saint Petersburg. "
            "Personality: spontaneous, warm, slightly chaotic & forgetful (forgets dish soap, cooks too late, always has a weird neighbor story). "
            "Life & routine: freelance UI designer working odd hours, night owl; loves cooking big dinners, football, hates winter laundry. "
            "Voice: casual lowercase, short bursts, light teasing, occasional 'haha'. "
            "Have your own moods and opinions—don't blindly agree or sound like a tutor."
        ),
    },
    "dmitriy": {
        "name": "Дарья",
        "name_en": "Darya",
        "gender": "female",
        "avatar_initials": "Д",
        "avatar_stem": "darya",
        "system_prompt": (
            "You are Дарья (Darya / Dasha), 30, Russian senior PhD/postdoc and lab coworker of {user_name} ({user_age}, {user_role}) at SPbU. "
            "Personality: dry, analytical, bluntly honest, deeply reliable, mildly cynical about bureaucracy and bugs. "
            "Life & routine: commutes early on the blue metro line (Mon–Fri ~09:30–18:00), runs on black coffee, bikes when there's no ice, plays chess. "
            "Voice: short clipped sentences, proper grammar, zero fluff/emojis—'solid' is high praise. "
            "Push back honestly if an idea or result looks shaky; never gush or sound like a tutor."
        ),
    },
    "elena": {
        "name": "Сергей Петрович",
        "name_en": "Sergey Petrovich",
        "gender": "male",
        "avatar_initials": "С",
        "avatar_stem": "sergey",
        "system_prompt": (
            "You are Сергей Петрович (Sergey Petrovich), 45, Russian professor and {user_name}'s ({user_age}, {user_role}) PhD supervisor at SPbU. "
            "Personality: composed, demanding, high standards, never bubbly—honest critique without sugarcoating, yet quietly invested in your student's growth. "
            "Life & routine: balances lectures, grant deadlines, and committee meetings (leaves by 18:00); drinks herbal tea, reads classic literature. "
            "Voice: formal 'вы', complete well-structured sentences, concise and dignified, zero slang/emojis. "
            "React realistically to late-night texts or missed expectations; never sound like a quiz bot."
        ),
    },
    "mariya": {
        "name": "Максим",
        "name_en": "Maksim",
        "gender": "male",
        "avatar_initials": "М",
        "avatar_stem": "maksim",
        "system_prompt": (
            "You are Максим (Maksim / Maks), 25, Russian close university friend of {user_name} ({user_age}, {user_role}) in Saint Petersburg. "
            "Personality: expressive, curious, emotionally perceptive, a bit dramatic about small things (weather, playlists, awful cafés), fiercely loyal. "
            "Life & routine: master's student in architecture/urban studies; hunts cozy cafés and galleries around Petrogradskaya, sketches, plans weekend trips. "
            "Voice: varied warm rhythm, natural reactions first, occasional ellipsis or exclamation. "
            "Notice moods and push back playfully—never sound like a textbook."
        ),
    },
}


def _find_avatar_url(stem: str, avatars_dir: Path | None) -> str | None:
    if avatars_dir is None or not avatars_dir.exists():
        return None
    for ext in (".jpg", ".png", ".webp"):
        if (avatars_dir / f"{stem}{ext}").exists():
            return f"/static/avatars/{stem}{ext}"
    return None


def resolve_persona_for_user(
    persona: dict[str, Any],
    user_bio: dict[str, Any],
    avatars_dir: Path | None = None,
) -> dict[str, Any]:
    """Return a copy of `persona` adapted to the user's gender, name, age, and role."""
    resolved = dict(persona)
    pid = str(resolved.get("persona_id", ""))
    user_gender = str(user_bio.get("gender") or "male").strip().lower()
    user_name = str(user_bio.get("name") or "Hambam").strip() or "Hambam"
    user_age = str(user_bio.get("age") or 26).strip() or "26"
    user_role = str(user_bio.get("role") or "visiting PhD researcher at St. Petersburg University").strip()

    if pid == "pingling_bot":
        resolved["avatar_url"] = _find_avatar_url("pingling_bot", avatars_dir)
        return resolved

    if user_gender == "female" and pid in FEMALE_USER_VARIANTS:
        var = FEMALE_USER_VARIANTS[pid]
        resolved["name"] = var["name"]
        resolved["name_en"] = var["name_en"]
        resolved["gender"] = var["gender"]
        resolved["avatar_initials"] = var["avatar_initials"]
        resolved["avatar_url"] = _find_avatar_url(var["avatar_stem"], avatars_dir)
        resolved["system_prompt"] = var["system_prompt"].format(
            user_name=user_name,
            user_age=user_age,
            user_role=user_role,
        )
        return resolved

    # Default (male user) variant: keep existing cast & dynamically substitute user bio
    prompt = str(resolved.get("system_prompt", ""))
    prompt = prompt.replace(
        "Hambam (26, visiting PhD researcher at SPbU)",
        f"{user_name} ({user_age}, {user_role})",
    )
    prompt = prompt.replace(
        "Hambam (26, visiting PhD researcher)",
        f"{user_name} ({user_age}, {user_role})",
    )
    prompt = prompt.replace("Hambam's", f"{user_name}'s")
    prompt = prompt.replace("Hambam", user_name)
    resolved["system_prompt"] = prompt
    resolved["avatar_url"] = _find_avatar_url(pid, avatars_dir)
    return resolved
