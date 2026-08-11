import unicodedata

from pydantic import BaseModel, Field, field_validator

MAX_USER_SKILLS = 50
MAX_SKILL_NAME_LENGTH = 100


def clean_skill_name(value: str) -> str:
    """Return a display-safe skill name with normalized whitespace."""
    return " ".join(unicodedata.normalize("NFKC", value).split())


def normalize_skill_name(value: str) -> str:
    """Return the canonical form used for comparisons and database lookups."""
    return clean_skill_name(value).casefold()


class UserSkillsUpdate(BaseModel):
    skills: list[str] = Field(max_length=MAX_USER_SKILLS)

    @field_validator("skills")
    @classmethod
    def validate_skills(cls, skills: list[str]) -> list[str]:
        if len(skills) > MAX_USER_SKILLS:
            raise ValueError(f"A user may have at most {MAX_USER_SKILLS} skills")

        cleaned_skills: list[str] = []
        normalized_skills: set[str] = set()
        for skill in skills:
            cleaned = clean_skill_name(skill)
            if not cleaned:
                raise ValueError("Skill names cannot be blank")
            if len(cleaned) > MAX_SKILL_NAME_LENGTH:
                raise ValueError(
                    f"Skill names may contain at most {MAX_SKILL_NAME_LENGTH} characters"
                )

            normalized = normalize_skill_name(cleaned)
            if len(normalized) > MAX_SKILL_NAME_LENGTH:
                raise ValueError(
                    f"Normalized skill names may contain at most {MAX_SKILL_NAME_LENGTH} characters"
                )
            if normalized in normalized_skills:
                raise ValueError("Skill names must be unique, ignoring casing and whitespace")

            normalized_skills.add(normalized)
            cleaned_skills.append(cleaned)

        return cleaned_skills


class UserSkillsResponse(BaseModel):
    skills: list[str]
