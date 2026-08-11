from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.services.task_assignment_skills import normalize_skill_name, normalized_unique_skills


class InvalidTaskAssignmentResponseError(ValueError):
    """Raised when an assignment-agent response violates its contract."""

    reason_code = "invalid_model_response"


class RequiredSkillsAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    specialized_skills_required: bool
    required_skills: list[str] = Field(max_length=50)
    summary: str = Field(min_length=1, max_length=2_000)

    @field_validator("required_skills")
    @classmethod
    def normalize_required_skills(cls, skills: list[str]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for skill in skills:
            value = normalize_skill_name(skill)
            if not value or len(value) > 100:
                raise ValueError("Required skill names must contain 1 to 100 characters")
            if value in seen:
                raise ValueError("Required skills must not contain duplicates")
            seen.add(value)
            normalized.append(value)
        return normalized

    @field_validator("summary")
    @classmethod
    def validate_summary(cls, summary: str) -> str:
        value = summary.strip()
        if not value:
            raise ValueError("Summary must not be blank")
        return value

    @model_validator(mode="after")
    def specialized_flag_matches_skills(self) -> "RequiredSkillsAnalysis":
        if self.specialized_skills_required and not self.required_skills:
            raise ValueError("Specialized tasks must include at least one required skill")
        if not self.specialized_skills_required and self.required_skills:
            raise ValueError("Non-specialized tasks must not include required skills")
        return self


class SkillMatchAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    matched_skills: list[str] = Field(max_length=500)
    unmatched_required_skills: list[str] = Field(max_length=50)

    @model_validator(mode="after")
    def values_do_not_repeat_or_conflict(self) -> "SkillMatchAnalysis":
        if len(set(self.matched_skills)) != len(self.matched_skills):
            raise ValueError("Matched skills must not contain duplicates")
        if len(set(self.unmatched_required_skills)) != len(self.unmatched_required_skills):
            raise ValueError("Unmatched required skills must not contain duplicates")
        if set(self.matched_skills) & set(self.unmatched_required_skills):
            raise ValueError("A skill cannot be both matched and unmatched")
        return self


class TaskAssignmentResponseValidator:
    @staticmethod
    def required_skills_schema() -> dict[str, Any]:
        return RequiredSkillsAnalysis.model_json_schema()

    @staticmethod
    def skill_match_schema() -> dict[str, Any]:
        return SkillMatchAnalysis.model_json_schema()

    def validate_required_skills(self, response_content: str) -> RequiredSkillsAnalysis:
        try:
            return RequiredSkillsAnalysis.model_validate_json(response_content)
        except (ValidationError, ValueError) as error:
            raise InvalidTaskAssignmentResponseError(
                "Ollama returned invalid required-skill JSON"
            ) from error

    def validate_skill_match(
        self,
        response_content: str,
        *,
        required_skills: Sequence[str],
        available_skills: Sequence[str],
    ) -> SkillMatchAnalysis:
        requirements = normalized_unique_skills(required_skills)
        vocabulary = normalized_unique_skills(available_skills)
        try:
            result = SkillMatchAnalysis.model_validate_json(response_content)
        except (ValidationError, ValueError) as error:
            raise InvalidTaskAssignmentResponseError(
                "Ollama returned invalid skill-matching JSON"
            ) from error

        if not requirements and (
            result.matched_skills or result.unmatched_required_skills
        ):
            raise InvalidTaskAssignmentResponseError(
                "Ollama returned skills for a task without required skills"
            )
        if any(skill not in vocabulary for skill in result.matched_skills):
            raise InvalidTaskAssignmentResponseError(
                "Ollama returned a matched skill outside the supplied vocabulary"
            )
        if any(skill not in requirements for skill in result.unmatched_required_skills):
            raise InvalidTaskAssignmentResponseError(
                "Ollama returned an unknown unmatched requirement"
            )
        return result
