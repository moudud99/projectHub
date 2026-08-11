import json
from collections.abc import Sequence

from app.services.task_assignment_skills import normalized_unique_skills


class TaskAssignmentPromptBuilder:
    """Build identity-free prompts for the two assignment-agent stages."""

    @staticmethod
    def build_required_skills(title: str, description: str | None) -> str:
        task = {"title": title, "description": description or ""}
        return (
            "Analyze the task below and identify only the skills a person must have to complete "
            "it. Do not infer an assignee. Use short, normalized, lowercase skill names. Set "
            "specialized_skills_required to false and return an empty required_skills list when "
            "the task needs no specialized skill. The summary must briefly explain the skill "
            "requirements without naming a person.\n\n"
            f"Task:\n{json.dumps(task, ensure_ascii=False, separators=(',', ':'))}"
        )

    @staticmethod
    def build_skill_match(
        required_skills: Sequence[str], available_skills: Sequence[str]
    ) -> str:
        normalized_requirements = normalized_unique_skills(required_skills)
        normalized_vocabulary = normalized_unique_skills(available_skills)
        context = {
            "required_skills": normalized_requirements,
            "available_skills": normalized_vocabulary,
        }
        return (
            "Match the required skills to the available organization-member skill vocabulary. "
            "A match may account for equivalent terminology, but every value in matched_skills "
            "must be copied exactly from available_skills. Every value in "
            "unmatched_required_skills must be copied exactly from required_skills. Do not return "
            "names, user IDs, workloads, explanations, or skill-to-user mappings. Do not invent "
            "skills and do not return duplicates.\n\n"
            f"Skill lists:\n{json.dumps(context, ensure_ascii=False, separators=(',', ':'))}"
        )
