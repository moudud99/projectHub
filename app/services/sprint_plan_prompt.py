import json
from collections import Counter

from app.models.project import Project
from app.models.task import Task


class SprintPlanPromptBuilder:
    def build(self, project: Project, tasks: list[Task], max_tasks_per_assignee: int) -> str:
        workload = Counter(str(task.assignee_id) if task.assignee_id else "unassigned" for task in tasks)
        context = {
            "project": {
                "id": str(project.id),
                "title": project.title,
                "description": project.description,
                "status": project.status,
            },
            "planning_rules": {
                "unfinished_statuses": ["todo", "in_progress"],
                "max_recommended_tasks_per_assignee": max_tasks_per_assignee,
                "task_ids_must_come_from_the_supplied_tasks": True,
            },
            "workload": dict(workload),
            "unfinished_tasks": [
                {
                    "id": str(task.id),
                    "title": task.title,
                    "description": task.description,
                    "priority": task.priority,
                    "status": task.status,
                    "due_date": task.due_date.isoformat() if task.due_date else None,
                    "assignee_id": str(task.assignee_id) if task.assignee_id else None,
                }
                for task in tasks
            ],
        }
        return (
            "Create an achievable sprint proposal from this project context. Prioritize blockers, "
            "higher-priority work, and nearer due dates. Avoid overloading assignees, explain every "
            "recommended or deferred task, and identify project risks. Do not invent task IDs.\n\n"
            f"{json.dumps(context, separators=(',', ':'))}"
        )
