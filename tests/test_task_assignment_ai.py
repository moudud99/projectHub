import json

import httpx
import pytest

from app.services import ollama
from app.services.task_assignment_log import (
    MAX_LOGGED_RESPONSE_CHARS,
    get_task_assignment_logger,
    log_ollama_failure,
    log_ollama_response,
)
from app.services.task_assignment_prompt import TaskAssignmentPromptBuilder
from app.services.task_assignment_validator import (
    InvalidTaskAssignmentResponseError,
    TaskAssignmentResponseValidator,
)


def test_required_skill_prompt_contains_only_task_content() -> None:
    prompt = TaskAssignmentPromptBuilder.build_required_skills(
        "Build the API", "Use Python and FastAPI."
    )

    assert '"title":"Build the API"' in prompt
    assert '"description":"Use Python and FastAPI."' in prompt
    task_context = json.loads(prompt.split("Task:\n", 1)[1])
    assert set(task_context) == {"title", "description"}


def test_skill_match_prompt_normalizes_and_deduplicates_plain_lists() -> None:
    prompt = TaskAssignmentPromptBuilder.build_skill_match(
        [" API Design ", "Python"],
        ["Python", " python ", "FastAPI"],
    )

    assert '"required_skills":["api design","python"]' in prompt
    assert '"available_skills":["python","fastapi"]' in prompt
    skill_context = json.loads(prompt.split("Skill lists:\n", 1)[1])
    assert set(skill_context) == {"required_skills", "available_skills"}


def test_required_skill_validator_normalizes_valid_output() -> None:
    result = TaskAssignmentResponseValidator().validate_required_skills(
        json.dumps(
            {
                "specialized_skills_required": True,
                "required_skills": [" Python ", "API   Design"],
                "summary": " Backend implementation skills are needed. ",
            }
        )
    )

    assert result.required_skills == ["python", "api design"]
    assert result.summary == "Backend implementation skills are needed."


@pytest.mark.parametrize(
    "payload",
    [
        {
            "specialized_skills_required": True,
            "required_skills": [],
            "summary": "Needs specialist skills.",
        },
        {
            "specialized_skills_required": True,
            "required_skills": ["Python", " python "],
            "summary": "Duplicate skills.",
        },
        {
            "specialized_skills_required": False,
            "required_skills": ["python"],
            "summary": "Contradictory output.",
        },
        {
            "specialized_skills_required": False,
            "required_skills": [],
            "summary": "No special skills.",
            "unexpected": True,
        },
    ],
)
def test_required_skill_validator_rejects_semantically_invalid_output(
    payload: dict[str, object],
) -> None:
    with pytest.raises(InvalidTaskAssignmentResponseError):
        TaskAssignmentResponseValidator().validate_required_skills(json.dumps(payload))


def test_skill_match_validator_accepts_only_exact_supplied_values() -> None:
    validator = TaskAssignmentResponseValidator()
    result = validator.validate_skill_match(
        json.dumps(
            {
                "matched_skills": ["fastapi"],
                "unmatched_required_skills": ["data modeling"],
            }
        ),
        required_skills=["api framework", "data modeling"],
        available_skills=["fastapi", "postgresql"],
    )

    assert result.matched_skills == ["fastapi"]
    assert result.unmatched_required_skills == ["data modeling"]

    for invalid_response in (
        {"matched_skills": ["FastAPI"], "unmatched_required_skills": []},
        {"matched_skills": ["invented"], "unmatched_required_skills": []},
        {"matched_skills": ["fastapi", "fastapi"], "unmatched_required_skills": []},
        {"matched_skills": [], "unmatched_required_skills": ["unknown requirement"]},
    ):
        with pytest.raises(InvalidTaskAssignmentResponseError):
            validator.validate_skill_match(
                json.dumps(invalid_response),
                required_skills=["api framework", "data modeling"],
                available_skills=["fastapi", "postgresql"],
            )


def test_skill_match_validator_forbids_matches_without_requirements() -> None:
    validator = TaskAssignmentResponseValidator()
    empty_result = validator.validate_skill_match(
        json.dumps({"matched_skills": [], "unmatched_required_skills": []}),
        required_skills=[],
        available_skills=["python"],
    )
    assert empty_result.matched_skills == []

    with pytest.raises(InvalidTaskAssignmentResponseError):
        validator.validate_skill_match(
            json.dumps({"matched_skills": ["python"], "unmatched_required_skills": []}),
            required_skills=[],
            available_skills=["python"],
        )


def test_diagnostic_logger_writes_json_lines_and_truncates_raw_responses(tmp_path) -> None:
    log_path = tmp_path / "assignment.log"
    logger = get_task_assignment_logger(log_path)
    raw_response = "x" * (MAX_LOGGED_RESPONSE_CHARS + 1)

    log_ollama_response(
        run_id="run-1",
        task_id="task-1",
        stage="required_skill_extraction",
        model="test-model",
        attempt=2,
        duration_ms=12.3456,
        response_content=raw_response,
        validation_success=False,
        validation_error="invalid_model_response",
        error_category="invalid_model_response",
        logger=logger,
    )
    log_ollama_failure(
        run_id="run-1",
        task_id="task-1",
        stage="skill_matching",
        model="test-model",
        attempt=3,
        duration_ms=50,
        error_category="ollama_http_error",
        http_status=503,
        response_content="unavailable",
        logger=logger,
    )
    for handler in logger.handlers:
        handler.flush()

    response_event, failure_event = [
        json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()
    ]
    assert response_event["response_truncated"] is True
    assert len(response_event["raw_response"]) == MAX_LOGGED_RESPONSE_CHARS
    assert response_event["raw_response_original_chars"] == MAX_LOGGED_RESPONSE_CHARS + 1
    assert response_event["validation_success"] is False
    assert failure_event["http_status"] == 503
    assert failure_event["error_category"] == "ollama_http_error"
    assert "prompt" not in response_event
    assert "user_id" not in response_event
    assert "skill_to_user" not in response_event


def test_ollama_http_error_retains_diagnostic_metadata(monkeypatch) -> None:
    request = httpx.Request("POST", "http://ollama.test/api/chat")
    response = httpx.Response(503, request=request, text="temporarily unavailable")

    monkeypatch.setattr(ollama.settings, "ollama_model", "test-model")
    monkeypatch.setattr(ollama.settings, "ollama_base_url", "http://ollama.test")
    monkeypatch.setattr(ollama.httpx, "post", lambda *args, **kwargs: response)

    with pytest.raises(ollama.OllamaUnavailableError) as exc_info:
        ollama.OllamaClient().generate_structured(
            "Analyze skills.", {"type": "object", "properties": {}}
        )

    assert exc_info.value.error_category == "ollama_http_error"
    assert exc_info.value.status_code == 503
    assert exc_info.value.response_content == "temporarily unavailable"


def test_diagnostic_logger_redacts_task_content_and_identity_like_values(tmp_path) -> None:
    log_path = tmp_path / "redacted-assignment.log"
    logger = get_task_assignment_logger(log_path)
    title = "Secret customer migration"
    description = "Move records for customer@example.com"
    user_like_uuid = "9cefb4ea-d459-4b04-a6eb-b82e61f6bda2"
    response = json.dumps(
        {
            "summary": f"{title}: {description}",
            "unexpected_reference": user_like_uuid,
        }
    )

    log_ollama_response(
        run_id="run-redacted",
        task_id="task-redacted",
        stage="required_skill_extraction",
        model="test-model",
        attempt=1,
        duration_ms=1,
        response_content=response,
        validation_success=False,
        sensitive_values=(title, description),
        logger=logger,
    )
    for handler in logger.handlers:
        handler.flush()

    event = json.loads(log_path.read_text(encoding="utf-8"))
    logged_response = event["raw_response"]
    assert title not in logged_response
    assert description not in logged_response
    assert "customer@example.com" not in logged_response
    assert user_like_uuid not in logged_response
    assert "[REDACTED_TASK_CONTENT]" in logged_response
    assert "[REDACTED_UUID]" in logged_response
