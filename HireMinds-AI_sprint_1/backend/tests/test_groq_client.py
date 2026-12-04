"""Groq provider: selection, request shape, error mapping. No network."""
import httpx
import pytest

from app.services import groq_client
from app.services.groq_client import GroqClient
from app.services.llm_client import (
    LLMAPIError,
    LLMConfigurationError,
    LLMResponseError,
    LLMTimeoutError,
    get_llm_client,
)


def _response(status=200, body=None):
    return httpx.Response(status, json=body if body is not None else {}, request=httpx.Request("POST", "http://x"))


def _ok(content):
    return _response(200, {"choices": [{"message": {"content": content}}]})


def test_factory_returns_groq_client():
    assert isinstance(get_llm_client("groq", api_key="k"), GroqClient)


def test_missing_key_is_a_configuration_error():
    with pytest.raises(LLMConfigurationError):
        GroqClient(api_key="").generate_json("hi")


def test_request_shape_and_parsed_json(monkeypatch):
    seen = {}

    def fake_post(url, headers, json, timeout):
        seen.update(url=url, headers=headers, json=json)
        return _ok('{"a": 1}')

    monkeypatch.setattr(groq_client.httpx, "post", fake_post)
    assert GroqClient(api_key="secret", model="m").generate_json("prompt") == {"a": 1}
    assert seen["url"].endswith("/chat/completions")
    assert seen["headers"]["Authorization"] == "Bearer secret"
    assert seen["json"]["model"] == "m"
    assert seen["json"]["response_format"] == {"type": "json_object"}


def test_http_error_message_never_contains_the_key(monkeypatch):
    monkeypatch.setattr(groq_client.httpx, "post", lambda *a, **k: _response(401, {"error": "bad"}))
    with pytest.raises(LLMAPIError) as info:
        GroqClient(api_key="topsecret").generate_json("x")
    assert "topsecret" not in str(info.value)


def test_timeout_and_transport_errors_are_mapped(monkeypatch):
    def timeout(*a, **k):
        raise httpx.ReadTimeout("slow")

    def down(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(groq_client.httpx, "post", timeout)
    with pytest.raises(LLMTimeoutError):
        GroqClient(api_key="k").generate_json("x")
    monkeypatch.setattr(groq_client.httpx, "post", down)
    with pytest.raises(LLMAPIError):
        GroqClient(api_key="k").generate_json("x")


def test_empty_and_non_json_content_are_response_errors(monkeypatch):
    monkeypatch.setattr(groq_client.httpx, "post", lambda *a, **k: _ok("  "))
    with pytest.raises(LLMResponseError):
        GroqClient(api_key="k").generate_json("x")
    monkeypatch.setattr(groq_client.httpx, "post", lambda *a, **k: _ok("not json at all"))
    with pytest.raises(LLMResponseError):
        GroqClient(api_key="k").generate_json("x")
