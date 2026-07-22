"""Shared auxiliary LLM client types."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, TypedDict


class Message(TypedDict):
    role: str
    content: str


class ModelError(RuntimeError):
    """Raised when a model backend cannot complete a request."""


class ModelClient(Protocol):
    def complete(self, messages: list[Message]) -> str:
        """Return the model's text response for chat-style messages."""


@dataclass(frozen=True)
class ModelConfig:
    provider: str = "openai"
    model: str = "gpt-4o-mini"
    api_key: str = ""
    base_url: str = "https://api.openai.com/v1"
    temperature: float = 0.2
    max_tokens: int | None = None
    timeout: float = 120.0
    command: str = ""
    cwd: str = ""
    extra: dict[str, Any] = field(default_factory=dict)
