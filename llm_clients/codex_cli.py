"""Codex CLI auxiliary LLM client.

The default command is conservative and can be overridden with
``SIGLEAK_CODEX_COMMAND``. The command is formatted with ``{model}``,
``{prompt_file}``, and ``{output_file}``, then executed with the full chat
prompt written to a temporary file.
"""
from __future__ import annotations

import os
import shlex
import subprocess
import tempfile
from pathlib import Path

from .base import Message, ModelConfig, ModelError


DEFAULT_CODEX_COMMAND = (
    "codex exec --model {model} --skip-git-repo-check "
    "--sandbox read-only "
    "--output-last-message {output_file} - < {prompt_file}"
)


class CodexCliClient:
    def __init__(self, config: ModelConfig):
        self.config = config

    def complete(self, messages: list[Message]) -> str:
        prompt = self._messages_to_prompt(messages)
        command_template = (
            self.config.command
            or os.environ.get("SIGLEAK_CODEX_COMMAND", "")
            or DEFAULT_CODEX_COMMAND
        )
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as handle:
            handle.write(prompt)
            prompt_path = handle.name
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as handle:
            output_path = handle.name
        try:
            command = command_template.format(
                model=shlex.quote(self.config.model),
                prompt_file=shlex.quote(prompt_path),
                output_file=shlex.quote(output_path),
            )
            result = subprocess.run(
                command,
                shell=True,
                cwd=self.config.cwd or None,
                text=True,
                capture_output=True,
                timeout=self.config.timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ModelError(f"Codex CLI timed out after {self.config.timeout}s.") from exc
        finally:
            Path(prompt_path).unlink(missing_ok=True)

        if result.returncode != 0:
            stderr = result.stderr.strip()
            stdout = result.stdout.strip()
            detail = stderr or stdout or f"exit code {result.returncode}"
            Path(output_path).unlink(missing_ok=True)
            raise ModelError(f"Codex CLI request failed: {detail[:2000]}")
        output_file = Path(output_path)
        try:
            if output_file.exists() and output_file.read_text(encoding="utf-8").strip():
                return output_file.read_text(encoding="utf-8").strip()
            return result.stdout.strip()
        finally:
            output_file.unlink(missing_ok=True)

    @staticmethod
    def _messages_to_prompt(messages: list[Message]) -> str:
        blocks = []
        for message in messages:
            role = message.get("role", "user").upper()
            content = message.get("content", "")
            blocks.append(f"## {role}\n\n{content}")
        return "\n\n".join(blocks).strip() + "\n"
