"""Compatibility wrapper around the switchable model backends."""
from __future__ import annotations

import json
import re
from typing import Any

from llm_clients import Message, ModelConfig, create_model_client
from llm_clients.factory import config_from_env


LLMConfig = ModelConfig


def llm_config_from_env(**overrides: Any) -> LLMConfig:
    return config_from_env(**overrides)


def call_llm(messages: list[Message], config: LLMConfig) -> str:
    client = create_model_client(config)
    return client.complete(messages)


def extract_json(text: str) -> Any:
    """Extract the first JSON object/array from a model response."""
    stripped = text.strip()
    if not stripped:
        return None
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        pass

    fenced = re.search(r"```(?:json)?\s*(.*?)```", stripped, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        candidate = fenced.group(1).strip()
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

    for opener, closer in (("{", "}"), ("[", "]")):
        start = stripped.find(opener)
        end = stripped.rfind(closer)
        if start != -1 and end != -1 and end > start:
            candidate = stripped[start : end + 1]
            try:
                return json.loads(candidate)
            except json.JSONDecodeError:
                continue
    return None
