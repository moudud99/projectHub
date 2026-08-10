import json
from collections.abc import Mapping
from typing import Any

import httpx

from app.core.config import settings


class OllamaUnavailableError(Exception):
    """Raised when the configured Ollama service cannot generate a response."""


class OllamaClient:
    def generate_structured(self, prompt: str, response_schema: Mapping[str, Any]) -> str:
        if not settings.ollama_model:
            raise OllamaUnavailableError("OLLAMA_MODEL is not configured")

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
            response.raise_for_status()
            content = response.json()["message"]["content"]
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
            raise OllamaUnavailableError("Ollama did not return a usable response") from error

        if not isinstance(content, str):
            raise OllamaUnavailableError("Ollama did not return text content")
        return content
