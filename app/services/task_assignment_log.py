import json
import logging
import re
import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Literal
from uuid import UUID

TASK_ASSIGNMENT_LOG_PATH = Path(tempfile.gettempdir()) / "projecthub-task-assignment.log"
MAX_LOGGED_RESPONSE_CHARS = 20_000
TASK_ASSIGNMENT_LOG_MAX_BYTES = 5 * 1024 * 1024
TASK_ASSIGNMENT_LOG_BACKUP_COUNT = 3
_LOGGER_NAME = "projecthub.task_assignment"
_UUID_PATTERN = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)
_EMAIL_PATTERN = re.compile(
    r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[a-z]{2,}(?![\w.-])", re.IGNORECASE
)

AssignmentAgentStage = Literal["required_skill_extraction", "skill_matching"]


def get_task_assignment_logger(path: Path | None = None) -> logging.Logger:
    target = path or TASK_ASSIGNMENT_LOG_PATH
    logger_name = _LOGGER_NAME if path is None else f"{_LOGGER_NAME}.{target.resolve()}"
    logger = logging.getLogger(logger_name)
    if logger.handlers:
        return logger

    handler = RotatingFileHandler(
        target,
        maxBytes=TASK_ASSIGNMENT_LOG_MAX_BYTES,
        backupCount=TASK_ASSIGNMENT_LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger


def log_ollama_response(
    *,
    run_id: UUID | str,
    task_id: UUID | str,
    stage: AssignmentAgentStage,
    model: str | None,
    attempt: int,
    duration_ms: float,
    response_content: str,
    validation_success: bool,
    validation_error: str | None = None,
    http_status: int | None = None,
    error_category: str | None = None,
    sensitive_values: Sequence[str] = (),
    logger: logging.Logger | None = None,
) -> None:
    safe_response = _redact_response(response_content, sensitive_values)
    raw_response = safe_response[:MAX_LOGGED_RESPONSE_CHARS]
    truncated = len(safe_response) > MAX_LOGGED_RESPONSE_CHARS
    _write_event(
        logger or get_task_assignment_logger(),
        {
            "timestamp": datetime.now(UTC).isoformat(),
            "event": "ollama_response",
            "assignment_run_id": str(run_id),
            "task_id": str(task_id),
            "stage": stage,
            "model": model,
            "attempt": attempt,
            "duration_ms": round(duration_ms, 3),
            "validation_success": validation_success,
            "validation_error": validation_error,
            "http_status": http_status,
            "error_category": error_category,
            "raw_response": raw_response,
            "response_truncated": truncated,
            "raw_response_original_chars": len(response_content),
        },
    )


def log_ollama_failure(
    *,
    run_id: UUID | str,
    task_id: UUID | str,
    stage: AssignmentAgentStage,
    model: str | None,
    attempt: int,
    duration_ms: float,
    error_category: str,
    http_status: int | None = None,
    response_content: str | None = None,
    sensitive_values: Sequence[str] = (),
    logger: logging.Logger | None = None,
) -> None:
    content = response_content or ""
    safe_response = _redact_response(content, sensitive_values)
    raw_response = safe_response[:MAX_LOGGED_RESPONSE_CHARS]
    truncated = len(safe_response) > MAX_LOGGED_RESPONSE_CHARS
    _write_event(
        logger or get_task_assignment_logger(),
        {
            "timestamp": datetime.now(UTC).isoformat(),
            "event": "ollama_failure",
            "assignment_run_id": str(run_id),
            "task_id": str(task_id),
            "stage": stage,
            "model": model,
            "attempt": attempt,
            "duration_ms": round(duration_ms, 3),
            "validation_success": False,
            "http_status": http_status,
            "error_category": error_category,
            "raw_response": raw_response,
            "response_truncated": truncated,
            "raw_response_original_chars": len(content),
        },
    )


def _write_event(logger: logging.Logger, event: dict[str, object]) -> None:
    logger.info(json.dumps(event, ensure_ascii=False, separators=(",", ":"), default=str))


def _redact_response(content: str, sensitive_values: Sequence[str]) -> str:
    redacted = content
    values = sorted(
        {value for value in sensitive_values if value}, key=len, reverse=True
    )
    for value in values:
        redacted = re.sub(
            re.escape(value),
            "[REDACTED_TASK_CONTENT]",
            redacted,
            flags=re.IGNORECASE,
        )
    redacted = _UUID_PATTERN.sub("[REDACTED_UUID]", redacted)
    return _EMAIL_PATTERN.sub("[REDACTED_EMAIL]", redacted)
