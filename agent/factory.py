"""Factory for SigLeak agent backends."""
from __future__ import annotations

from .base import AgentBackend
from .backends import ClaudeCliAgent, CodexCliAgent, HermesAgent, OpenCodeAgent


def create_agent(name: str) -> AgentBackend:
    normalized = name.strip().lower().replace("_", "-")
    if normalized in {"codex", "codex-cli"}:
        return CodexCliAgent()
    if normalized in {"opencode", "open-code"}:
        return OpenCodeAgent()
    if normalized in {"hermes", "hermes-agent"}:
        return HermesAgent()
    if normalized in {"claude", "claude-cli", "claude-code"}:
        return ClaudeCliAgent()
    raise ValueError(f"Unknown agent backend: {name}")


def available_agents() -> list[str]:
    return ["codex-cli", "opencode", "hermes", "claude-cli"]
