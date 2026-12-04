"""
Groq REST client (OpenAI-compatible chat completions).

Same shape as the DeepSeek client: ``httpx`` only, key read from
``GROQ_API_KEY`` and never logged, only parsed JSON is returned.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import settings
from app.services.llm_client import (
    BaseLLMClient,
    LLMAPIError,
    LLMConfigurationError,
    LLMResponseError,
    LLMTimeoutError,
    extract_json,
)

logger = logging.getLogger(__name__)


class GroqClient(BaseLLMClient):
    """Synchronous client for Groq's OpenAI-compatible chat API."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: Optional[float] = None,
        max_output_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else settings.GROQ_API_KEY
        self.model = model or settings.GROQ_MODEL
        self.base_url = (base_url or settings.GROQ_API_BASE_URL).rstrip("/")
        self.timeout = timeout if timeout is not None else settings.GROQ_TIMEOUT_SECONDS
        self.max_output_tokens = (
            max_output_tokens if max_output_tokens is not None else settings.GROQ_MAX_OUTPUT_TOKENS
        )
        self.temperature = temperature if temperature is not None else settings.GROQ_TEMPERATURE

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key and self.api_key.strip())

    def _build_messages(self, prompt: str) -> List[Dict[str, str]]:
        return [
            {
                "role": "system",
                "content": (
                    "You generate technical assessment questions and evaluate interview answers. "
                    "Return only valid JSON and no commentary."
                ),
            },
            {"role": "user", "content": prompt},
        ]

    def generate_json(self, prompt: str) -> Any:
        """Send a prompt to Groq and return the parsed JSON response."""
        if not self.is_configured:
            raise LLMConfigurationError(
                "GROQ_API_KEY is not configured. Set it in the backend environment "
                "to enable Groq generation."
            )

        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": self._build_messages(prompt),
            "temperature": self.temperature,
            "max_tokens": self.max_output_tokens,
            "response_format": {"type": "json_object"},
            "stream": False,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            response = httpx.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=payload,
                timeout=self.timeout,
            )
        except httpx.TimeoutException as exc:
            logger.warning("Groq request timed out after %.1fs", self.timeout)
            raise LLMTimeoutError(f"Groq request timed out after {self.timeout:.0f} seconds.") from exc
        except httpx.RequestError as exc:
            logger.warning("Groq transport failure: %s", type(exc).__name__)
            raise LLMAPIError("Could not reach the Groq API.") from exc

        if response.status_code >= 400:
            # Never log the key or the response body.
            logger.warning("Groq returned HTTP %s", response.status_code)
            raise LLMAPIError(
                f"Groq API returned HTTP {response.status_code}. "
                "Check the API key, quota and model configuration."
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise LLMResponseError("Groq returned a non-JSON HTTP response.") from exc

        if isinstance(data, dict) and data.get("error"):
            error = data["error"]
            message = error.get("message") if isinstance(error, dict) else str(error)
            raise LLMAPIError(f"Groq API error: {message}")

        choices = data.get("choices") if isinstance(data, dict) else None
        if not isinstance(choices, list) or not choices:
            raise LLMResponseError("Groq returned no choices.")

        first = choices[0] if isinstance(choices[0], dict) else {}
        content = (first.get("message") or {}).get("content")
        text = content if isinstance(content, str) else ""
        if not text.strip():
            raise LLMResponseError("Groq returned an empty response.")

        return extract_json(text, provider="Groq")
