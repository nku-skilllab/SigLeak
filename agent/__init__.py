"""Callable agent backends for SigLeak."""
from __future__ import annotations

from .base import AgentBackend
from .backends import ClaudeCliAgent, CodexCliAgent, HermesAgent, OpenCodeAgent
from .factory import available_agents, create_agent
from .schemas import AgentResult, AgentRunConfig

__all__ = [
    "AgentBackend",
    "AgentResult",
    "AgentRunConfig",
    "ClaudeCliAgent",
    "CodexCliAgent",
    "HermesAgent",
    "OpenCodeAgent",
    "available_agents",
    "create_agent",
]
