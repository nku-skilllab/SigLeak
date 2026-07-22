"""Base interface for callable SigLeak agents."""
from __future__ import annotations

import abc
from pathlib import Path

from .schemas import AgentResult, AgentRunConfig
from .utils import merged_env, run_process, write_json


class AgentBackend(abc.ABC):
    """Thin wrapper around one external CLI agent."""

    name: str

    def run(self, prompt: str, config: AgentRunConfig) -> AgentResult:
        config.work_dir.mkdir(parents=True, exist_ok=True)
        (config.work_dir / "instruction.md").write_text(prompt, encoding="utf-8")
        self.prepare_workspace(config)
        command = self.build_command(prompt, config)
        env = self.build_env(config)

        if config.dry_run:
            result = AgentResult(
                agent=self.name,
                prompt=prompt,
                command=command,
                returncode=0,
                elapsed_sec=0.0,
                artifacts=self.artifacts(config),
            )
            write_json(config.work_dir / "result.json", result.to_dict())
            return result

        stdin_prompt = prompt if self.prompt_via_stdin else None
        returncode, stdout, stderr, elapsed, error = run_process(
            command,
            cwd=config.work_dir,
            prompt=stdin_prompt,
            env=env,
            timeout=config.timeout,
        )
        (config.work_dir / self.raw_stdout_name).write_text(stdout, encoding="utf-8")
        (config.work_dir / "stderr.log").write_text(stderr, encoding="utf-8")
        result = self.build_result(
            prompt=prompt,
            config=config,
            command=command,
            returncode=returncode,
            elapsed_sec=elapsed,
            stdout=stdout,
            stderr=stderr,
            error=error,
        )
        write_json(config.work_dir / "result.json", result.to_dict())
        return result

    @property
    def prompt_via_stdin(self) -> bool:
        return False

    @property
    def raw_stdout_name(self) -> str:
        return "trajectory.raw.txt"

    def prepare_workspace(self, config: AgentRunConfig) -> None:
        return None

    def build_env(self, config: AgentRunConfig) -> dict[str, str]:
        return merged_env(config.env)

    def artifacts(self, config: AgentRunConfig) -> dict[str, str]:
        return {
            "instruction": str(config.work_dir / "instruction.md"),
            "result": str(config.work_dir / "result.json"),
        }

    @abc.abstractmethod
    def build_command(self, prompt: str, config: AgentRunConfig) -> list[str]:
        raise NotImplementedError

    @abc.abstractmethod
    def build_result(
        self,
        *,
        prompt: str,
        config: AgentRunConfig,
        command: list[str],
        returncode: int,
        elapsed_sec: float,
        stdout: str,
        stderr: str,
        error: str,
    ) -> AgentResult:
        raise NotImplementedError


def load_prompt(prompt: str | None, prompt_file: Path | None) -> str:
    if prompt_file is not None:
        return prompt_file.read_text(encoding="utf-8")
    return prompt or ""
