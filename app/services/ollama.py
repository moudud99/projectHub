import json
from collections.abc import Mapping
from typing import Any

import httpx

from app.core.config import settings


class OllamaUnavailableError(Exception):
    """Raised when the configured Ollama service cannot generate a response."""

    def __init__(
        self,
        message: str,
        *,
        error_category: str = "model_unavailable",
        status_code: int | None = None,
        response_content: str | None = None,
    ) -> None:
        super().__init__(message)
        self.error_category = error_category
        self.status_code = status_code
        self.response_content = response_content


class OllamaClient:
    def generate_structured(self, prompt: str, response_schema: Mapping[str, Any]) -> str:
        if not settings.ollama_model:
            raise OllamaUnavailableError(
                "OLLAMA_MODEL is not configured",
                error_category="model_not_configured",
            )

        request_body = {
            "model": settings.ollama_model,
            "messages": [
                {
                    "role": "system",
                    "content": "Return only valid JSON, with no Markdown or explanatory text.",
                },
                {
                    "role": "user",
                    "content": (
                        f"{prompt}\n\nReturn a JSON object matching this schema exactly:\n"
                        f"{json.dumps(response_schema, separators=(',', ':'))}"
                    ),
                },
            ],
            "format": "json",
            "options": {"temperature": 0},
            "stream": False,
        }
        try:
            response = httpx.post(
                f"{settings.ollama_base_url.rstrip('/')}/api/chat",
                json=request_body,
                timeout=settings.ollama_timeout_seconds,
            )
        except httpx.HTTPError as error:
            raise OllamaUnavailableError(
                "Ollama request failed",
                error_category="ollama_transport_error",
            ) from error

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            raise OllamaUnavailableError(
                "Ollama returned an HTTP error",
                error_category="ollama_http_error",
                status_code=error.response.status_code,
                response_content=error.response.text,
            ) from error

        try:
            content = response.json()["message"]["content"]
        except (KeyError, TypeError, ValueError) as error:
            raise OllamaUnavailableError(
                "Ollama did not return a usable response",
                error_category="invalid_ollama_response",
                status_code=response.status_code,
                response_content=response.text,
            ) from error

        if not isinstance(content, str):
            raise OllamaUnavailableError(
                "Ollama did not return text content",
                error_category="invalid_ollama_response",
                status_code=response.status_code,
                response_content=response.text,
            )
        return content
