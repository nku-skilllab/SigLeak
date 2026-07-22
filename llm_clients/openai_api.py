"""OpenAI-compatible Chat Completions auxiliary LLM client.

This backend intentionally uses the Python standard library so SigLeak does not
need the OpenAI SDK just to generate diagnostic probes.
"""
from __future__ import annotations

import json
import http.client
import socket
import time
import urllib.error
import urllib.request
from typing import Any

from .base import Message, ModelConfig, ModelError


class OpenAIChatClient:
    max_attempts = 3

    def __init__(self, config: ModelConfig):
        if not config.api_key:
            raise ModelError("OpenAI-compatible backend requires an API key.")
        self.config = config

    def complete(self, messages: list[Message]) -> str:
        payload: dict[str, Any] = {
            "model": normalize_model_name(self.config.model, self.config.base_url),
            "messages": messages,
            "temperature": self.config.temperature,
        }
        if self.config.max_tokens is not None:
            payload["max_tokens"] = self.config.max_tokens
        payload.update(self.config.extra)

        url = self.config.base_url.rstrip("/") + "/chat/completions"
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.config.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        raw = self._read_with_retries(request)

        try:
            data = json.loads(raw)
            choice = data["choices"][0]
            message = choice.get("message") or {}
            content = message.get("content")
            if isinstance(content, str):
                return content
            text = choice.get("text")
            if isinstance(text, str):
                return text
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise ModelError(f"Could not parse OpenAI-compatible response: {raw[:1000]}") from exc
        raise ModelError(f"OpenAI-compatible response did not contain text: {raw[:1000]}")

    def _read_with_retries(self, request: urllib.request.Request) -> str:
        last_error: BaseException | None = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                with urllib.request.urlopen(request, timeout=self.config.timeout) as response:
                    return response.read().decode("utf-8")
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")
                if exc.code not in {408, 409, 425, 429, 500, 502, 503, 504} or attempt == self.max_attempts:
                    raise ModelError(f"OpenAI-compatible request failed: HTTP {exc.code}: {body}") from exc
                last_error = ModelError(f"HTTP {exc.code}: {body[:500]}")
            except (
                http.client.IncompleteRead,
                http.client.RemoteDisconnected,
                TimeoutError,
                socket.timeout,
                urllib.error.URLError,
            ) as exc:
                if attempt == self.max_attempts:
                    raise ModelError(
                        f"OpenAI-compatible request failed after {self.max_attempts} attempts: {exc}"
                    ) from exc
                last_error = exc
            time.sleep(min(2 ** (attempt - 1), 8))
        raise ModelError(f"OpenAI-compatible request failed: {last_error}")


def normalize_model_name(model: str, base_url: str) -> str:
    """Accept provider-qualified names while honoring DeepSeek's native API contract."""
    if "api.deepseek.com" in base_url.lower() and model.lower().startswith("deepseek/"):
        return model.split("/", 1)[1]
    return model
