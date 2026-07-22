"""Factory for selecting auxiliary LLM clients."""
from __future__ import annotations

import os

from .base import ModelClient, ModelConfig, ModelError
from .codex_cli import CodexCliClient
from .openai_api import OpenAIChatClient


def config_from_env(
    provider: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    timeout: float | None = None,
    command: str | None = None,
) -> ModelConfig:
    selected_provider = provider or os.environ.get("SIGLEAK_MODEL_PROVIDER", "openai")
    selected_model = model or os.environ.get("LLM_MODEL") or os.environ.get("SIGLEAK_MODEL", "gpt-4o-mini")
    return ModelConfig(
        provider=selected_provider,
        model=selected_model,
        api_key=api_key or os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY", ""),
        base_url=base_url or os.environ.get("LLM_BASE_URL") or os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"),
        temperature=(
            temperature
            if temperature is not None
            else float(os.environ.get("SIGLEAK_TEMPERATURE", "0.2"))
        ),
        max_tokens=max_tokens,
        timeout=timeout if timeout is not None else float(os.environ.get("SIGLEAK_MODEL_TIMEOUT", "120")),
        command=command or os.environ.get("SIGLEAK_CODEX_COMMAND", ""),
    )


def create_model_client(config: ModelConfig) -> ModelClient:
    provider = config.provider.lower().replace("_", "-")
    if provider in {"openai", "openai-chat", "chat-completions", "compatible"}:
        return OpenAIChatClient(config)
    if provider in {"codex", "codex-cli"}:
        return CodexCliClient(config)
    raise ModelError(f"Unknown model provider: {config.provider}")
