from typing import Any

from app.services import ollama


def test_ollama_client_uses_json_mode_and_embeds_the_schema(monkeypatch) -> None:
    captured: dict[str, Any] = {}

    class FakeResponse:
        def raise_for_status(self) -> None:
            pass

        @staticmethod
        def json() -> dict[str, object]:
            return {"message": {"content": "{}"}}

    def fake_post(url: str, *, json: dict[str, Any], timeout: float) -> FakeResponse:
        captured["url"] = url
        captured["json"] = json
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(ollama.settings, "ollama_model", "gemma4:12b")
    monkeypatch.setattr(ollama.settings, "ollama_base_url", "http://ollama.test")
    monkeypatch.setattr(ollama.httpx, "post", fake_post)

    content = ollama.OllamaClient().generate_structured(
        "Create a plan.", {"type": "object", "properties": {"goal": {"type": "string"}}}
    )

    request = captured["json"]
    assert content == "{}"
    assert captured["url"] == "http://ollama.test/api/chat"
    assert request["format"] == "json"
    assert '"goal"' in request["messages"][1]["content"]
