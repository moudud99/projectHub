from collections.abc import Iterable

from app.schemas.user_skill import normalize_skill_name


def normalized_unique_skills(skills: Iterable[str]) -> list[str]:
    """Normalize and de-duplicate skill names while preserving their first-seen order."""
    normalized: list[str] = []
    seen: set[str] = set()
    for skill in skills:
        value = normalize_skill_name(skill)
        if not value or value in seen:
            continue
        seen.add(value)
        normalized.append(value)
    return normalized
