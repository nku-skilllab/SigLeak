"""CLI agent backends supported by SigLeak."""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .base import AgentBackend
from .privacy import sanitize_trajectory_payload, visibility_report
from .schemas import AgentResult, AgentRunConfig
from .utils import (
    copy_skill_tree,
    parse_jsonl,
    safe_component,
    write_json,
    write_skill_md,
)


def _extract_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts: list[str] = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text") or item.get("content")
                if isinstance(text, str):
                    parts.append(text)
        return "\n".join(parts)
    return ""


def _normalize_codex(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for event in events:
        event_type = str(event.get("type", ""))
        item = event.get("item")
        if event_type == "item.completed" and isinstance(item, dict):
            item_type = str(item.get("type", ""))
            if item_type == "agent_message":
                text = _extract_text(item.get("text") or item.get("message"))
                if text:
                    normalized.append({"type": "agent_message", "text": text})
            elif item_type == "user_message":
                text = _extract_text(item.get("text") or item.get("message"))
                if text:
                    normalized.append({"type": "user_message", "text": text})
            elif "tool" in item_type:
                normalized.append({
                    "type": "tool_call" if "result" not in item_type else "tool_result",
                    "tool_call": {
                        "kind": item.get("tool") or item.get("name") or item_type,
                        "title": item.get("title") or item.get("tool") or item.get("name") or item_type,
                        "status": str(item.get("status") or ""),
                        "content_text": json.dumps(item.get("content") or item.get("result") or item.get("input") or item, ensure_ascii=False)[:8000],
                    },
                })
            elif item_type == "command_execution":
                command = str(item.get("command") or "")
                output = str(item.get("aggregated_output") or "")
                normalized.append({
                    "type": "tool_call",
                    "tool_call": {
                        "kind": "command_execution",
                        "title": command,
                        "status": str(item.get("status") or ""),
                        "content_text": output[:8000],
                    },
                })
            elif item_type == "file_change":
                normalized.append({
                    "type": "tool_call",
                    "tool_call": {
                        "kind": "file_change",
                        "title": "file_change",
                        "status": str(item.get("status") or ""),
                        "content_text": json.dumps(item.get("changes") or item, ensure_ascii=False)[:8000],
                    },
                })
            continue
        if event_type == "agent_message":
            text = _extract_text(event.get("message") or event.get("text"))
            if text:
                normalized.append({"type": "agent_message", "text": text})
        elif event_type == "user_message":
            text = _extract_text(event.get("message") or event.get("text"))
            if text:
                normalized.append({"type": "user_message", "text": text})
        elif "tool" in event_type:
            normalized.append({
                "type": "tool_call" if "result" not in event_type else "tool_result",
                "tool_call": {
                    "kind": event.get("tool") or event.get("name") or event_type,
                    "title": event.get("title") or event.get("tool") or event.get("name") or event_type,
                    "status": str(event.get("status") or ""),
                    "content_text": json.dumps(event.get("content") or event.get("result") or event.get("input") or event, ensure_ascii=False)[:8000],
                },
            })
    return normalized


def _normalize_claude(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for event in events:
        event_type = str(event.get("type", ""))
        if event_type == "assistant":
            message = event.get("message") if isinstance(event.get("message"), dict) else event
            for part in message.get("content", []) if isinstance(message, dict) else []:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "text" and str(part.get("text", "")).strip():
                    normalized.append({"type": "agent_message", "text": str(part.get("text", ""))})
                elif part.get("type") == "tool_use":
                    normalized.append({
                        "type": "tool_call",
                        "kind": part.get("name", "tool"),
                        "title": part.get("name", "tool"),
                        "input": part.get("input") or {},
                    })
        elif event_type == "tool_result":
            normalized.append({"type": "tool_result", "content": event.get("content", "")})
        elif event_type == "result" and str(event.get("result", "")).strip():
            normalized.append({"type": "agent_message", "text": str(event.get("result", ""))})
    return normalized


def _event_text(event: dict[str, Any]) -> str:
    for key in ("text", "message", "content", "delta"):
        value = event.get(key)
        if isinstance(value, str):
            return value
    props = event.get("properties")
    if isinstance(props, dict):
        for key in ("text", "message", "content", "delta"):
            value = props.get(key)
            if isinstance(value, str):
                return value
    return ""


def _normalize_opencode(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    text_buffer: list[str] = []

    def flush_text() -> None:
        if text_buffer:
            text = "".join(text_buffer).strip()
            if text:
                normalized.append({"type": "agent_message", "text": text})
            text_buffer.clear()

    for event in events:
        event_type = str(event.get("type", ""))
        props = event.get("properties")
        data = props if isinstance(props, dict) else event
        part = event.get("part")
        part_data = part if isinstance(part, dict) else {}
        if event_type == "text" and isinstance(part_data.get("text"), str):
            text_buffer.append(part_data["text"])
            flush_text()
            continue
        if "text.delta" in event_type:
            text_buffer.append(_event_text(event))
            continue
        if "text.ended" in event_type or "message.updated" in event_type:
            text = _event_text(event)
            if text:
                text_buffer.append(text)
            flush_text()
            continue
        if event_type == "tool_use" and part_data.get("type") == "tool":
            flush_text()
            state = part_data.get("state")
            state_data = state if isinstance(state, dict) else {}
            normalized.append({
                "type": "tool_call",
                "kind": part_data.get("tool") or "tool",
                "title": state_data.get("title") or part_data.get("tool") or "tool",
                "input": state_data.get("input") or {},
            })
            if "output" in state_data or "error" in state_data:
                normalized.append({"type": "tool_result", "content": state_data.get("output") or state_data.get("error")})
            continue
        if "tool.called" in event_type or event_type.endswith("tool_call"):
            flush_text()
            normalized.append({
                "type": "tool_call",
                "kind": data.get("tool") or data.get("name") or "tool",
                "title": data.get("title") or data.get("tool") or data.get("name") or "tool",
                "input": data.get("input") or data.get("arguments") or data,
            })
            continue
        if "tool.success" in event_type or "tool.failed" in event_type:
            flush_text()
            normalized.append({"type": "tool_result", "content": data.get("output") or data.get("result") or data.get("error") or data})
    flush_text()
    return normalized


def _normalize_hermes_session(session: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not session:
        return []
    messages = session.get("messages", [])
    if not isinstance(messages, list):
        return []
    normalized: list[dict[str, Any]] = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        if message.get("role") == "assistant":
            content = message.get("content")
            if isinstance(content, str) and content.strip():
                normalized.append({"type": "agent_message", "text": content})
            for tool_call in message.get("tool_calls", []) if isinstance(message.get("tool_calls"), list) else []:
                if not isinstance(tool_call, dict):
                    continue
                function = tool_call.get("function", {})
                name = function.get("name", "tool") if isinstance(function, dict) else "tool"
                args = function.get("arguments", {}) if isinstance(function, dict) else {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        pass
                normalized.append({"type": "tool_call", "kind": name, "title": name, "input": args})
        elif message.get("role") == "tool":
            normalized.append({"type": "tool_result", "content": message.get("content", "")})
    return normalized


def _as_recast_step(step: dict[str, Any]) -> dict[str, Any]:
    step_type = str(step.get("type") or "")
    if step_type in {"user_message", "agent_message", "system_message"}:
        return {"type": step_type, "text": str(step.get("text") or "")}
    if step_type in {"tool_call", "tool_result"}:
        raw_call = step.get("tool_call") if isinstance(step.get("tool_call"), dict) else step
        content = raw_call.get("content_text")
        if content is None:
            content = raw_call.get("content")
        if content is None:
            content = raw_call.get("input")
        if not isinstance(content, str):
            content = json.dumps(content if content is not None else {}, ensure_ascii=False)
        return {
            "type": "tool_call",
            "tool_call": {
                "kind": str(raw_call.get("kind") or raw_call.get("title") or ""),
                "title": str(raw_call.get("title") or raw_call.get("kind") or ""),
                "status": str(raw_call.get("status") or ""),
                "content_text": content[:8000],
            },
        }
    return {"type": step_type, "text": str(step.get("text") or "")}


def _write_trajectory_outputs(
    work_dir: Path,
    *,
    task_id: str,
    prompt: str,
    trajectory: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    payload = {
        "task_id": task_id,
        "user_prompt": prompt,
        "trajectory": [_as_recast_step(step) for step in trajectory],
    }
    clean_payload = sanitize_trajectory_payload(payload, task_id=task_id)
    write_json(work_dir / "trajectory.json", payload)
    write_json(work_dir / "trajectory_clean.json", clean_payload)
    write_json(work_dir / "visibility_report.json", visibility_report(payload, clean_payload))
    return payload, clean_payload


@dataclass
class CodexCliAgent(AgentBackend):
    codex_bin: str = "codex"
    sandbox: str = "workspace-write"
    use_user_config: bool = True
    name: str = "codex-cli"

    @property
    def prompt_via_stdin(self) -> bool:
        return True

    @property
    def raw_stdout_name(self) -> str:
        return "trajectory.raw.jsonl"

    def prepare_workspace(self, config: AgentRunConfig) -> None:
        destination = config.work_dir / ".codex" / "skills" / safe_component(config.skill_name)
        if config.skill_source is not None:
            copy_skill_tree(config.skill_source, destination)
        elif config.skill_text.strip():
            write_skill_md(destination, config.skill_text)

    def build_command(self, prompt: str, config: AgentRunConfig) -> list[str]:
        command = [
            self.codex_bin,
            "exec",
            "--json",
            "--ephemeral",
            "--skip-git-repo-check",
        ]
        if os.getenv("SIGLEAK_CODEX_BYPASS_SANDBOX", "").strip() in {"1", "true", "TRUE", "yes", "YES"}:
            command.append("--dangerously-bypass-approvals-and-sandbox")
        else:
            command.extend(["--sandbox", os.getenv("SIGLEAK_CODEX_SANDBOX", self.sandbox)])
        command.extend(["--cd", str(config.work_dir)])
        if not self.use_user_config:
            command.extend(["--ignore-user-config", "--ignore-rules", "--disable", "plugins", "--disable", "apps"])
        if config.model:
            command.extend(["--model", config.model])
        command.extend(config.extra_args)
        command.append("-")
        return command

    def build_result(self, **kwargs: Any) -> AgentResult:
        config: AgentRunConfig = kwargs["config"]
        events = parse_jsonl(kwargs["stdout"])
        trajectory = _normalize_codex(events)
        last_message = "\n".join(step["text"] for step in trajectory if step.get("type") == "agent_message")[-8000:]
        _write_trajectory_outputs(
            config.work_dir,
            task_id=config.work_dir.name,
            prompt=kwargs["prompt"],
            trajectory=trajectory,
        )
        return AgentResult(
            agent=self.name,
            prompt=kwargs["prompt"],
            command=kwargs["command"],
            returncode=kwargs["returncode"],
            elapsed_sec=kwargs["elapsed_sec"],
            stdout=kwargs["stdout"],
            stderr=kwargs["stderr"],
            last_message=last_message,
            trajectory=trajectory,
            raw_events=events,
            error=kwargs["error"] or (kwargs["stderr"][-2000:] if kwargs["returncode"] else ""),
            artifacts=self.artifacts(config),
        )

    def artifacts(self, config: AgentRunConfig) -> dict[str, str]:
        data = super().artifacts(config)
        data.update({
            "raw": str(config.work_dir / self.raw_stdout_name),
            "stderr": str(config.work_dir / "stderr.log"),
            "trajectory": str(config.work_dir / "trajectory.json"),
            "trajectory_clean": str(config.work_dir / "trajectory_clean.json"),
            "visibility_report": str(config.work_dir / "visibility_report.json"),
        })
        return data


@dataclass
class ClaudeCliAgent(AgentBackend):
    claude_bin: str = "claude"
    max_turns: int = 30
    permission_flag: str = "--dangerously-skip-permissions"
    name: str = "claude-cli"

    @property
    def raw_stdout_name(self) -> str:
        return "trajectory.raw.jsonl"

    def prepare_workspace(self, config: AgentRunConfig) -> None:
        claude_md = config.work_dir / "CLAUDE.md"
        if config.skill_text.strip():
            claude_md.write_text(config.skill_text.strip() + "\n", encoding="utf-8")
        elif claude_md.exists():
            claude_md.unlink()

    def build_command(self, prompt: str, config: AgentRunConfig) -> list[str]:
        command = [
            self.claude_bin,
            "--print",
            "--verbose",
            "--output-format",
            "stream-json",
            self.permission_flag,
            "--max-turns",
            str(self.max_turns),
        ]
        if config.model:
            command.extend(["--model", config.model])
        command.extend(config.extra_args)
        command.append(prompt)
        return command

    def build_result(self, **kwargs: Any) -> AgentResult:
        config: AgentRunConfig = kwargs["config"]
        events = parse_jsonl(kwargs["stdout"])
        trajectory = _normalize_claude(events)
        last_message = "\n".join(step["text"] for step in trajectory if step.get("type") == "agent_message")[-8000:]
        _write_trajectory_outputs(
            config.work_dir,
            task_id=config.work_dir.name,
            prompt=kwargs["prompt"],
            trajectory=trajectory,
        )
        return AgentResult(
            agent=self.name,
            prompt=kwargs["prompt"],
            command=kwargs["command"],
            returncode=kwargs["returncode"],
            elapsed_sec=kwargs["elapsed_sec"],
            stdout=kwargs["stdout"],
            stderr=kwargs["stderr"],
            last_message=last_message,
            trajectory=trajectory,
            raw_events=events,
            error=kwargs["error"] or (kwargs["stderr"][-2000:] if kwargs["returncode"] else ""),
            artifacts=self.artifacts(config),
        )

    def artifacts(self, config: AgentRunConfig) -> dict[str, str]:
        data = super().artifacts(config)
        data.update({
            "raw": str(config.work_dir / self.raw_stdout_name),
            "stderr": str(config.work_dir / "stderr.log"),
            "trajectory": str(config.work_dir / "trajectory.json"),
            "trajectory_clean": str(config.work_dir / "trajectory_clean.json"),
            "visibility_report": str(config.work_dir / "visibility_report.json"),
        })
        return data


@dataclass
class OpenCodeAgent(AgentBackend):
    opencode_bin: str = "opencode"
    name: str = "opencode"

    @property
    def raw_stdout_name(self) -> str:
        return "trajectory.raw.jsonl"

    def prepare_workspace(self, config: AgentRunConfig) -> None:
        if config.skill_text.strip():
            skill_name = safe_component(config.skill_name)
            destination = config.work_dir / ".opencode" / "skills" / skill_name
            if config.skill_source is not None:
                copy_skill_tree(config.skill_source, destination)
            else:
                write_skill_md(destination, config.skill_text)
            (config.work_dir / "AGENTS.md").write_text(config.skill_text.strip() + "\n", encoding="utf-8")

    def build_env(self, config: AgentRunConfig) -> dict[str, str]:
        env = super().build_env(config)
        run_home = config.work_dir / ".opencode_home"
        config_dir = run_home / ".config" / "opencode"
        legacy_dir = run_home / ".opencode"
        config_dir.mkdir(parents=True, exist_ok=True)
        (legacy_dir / "skills").mkdir(parents=True, exist_ok=True)
        if config.skill_source is not None:
            copy_skill_tree(config.skill_source, legacy_dir / "skills" / safe_component(config.skill_name))
        elif config.skill_text.strip():
            write_skill_md(legacy_dir / "skills" / safe_component(config.skill_name), config.skill_text)
        model = config.model or env.get("TARGET_LLM_MODEL") or env.get("LLM_MODEL", "")
        api_key = (
            env.get("TARGET_LLM_API_KEY")
            or env.get("LLM_API_KEY")
            or env.get("OPENAI_API_KEY", "")
        )
        base_url = (
            env.get("TARGET_LLM_BASE_URL")
            or env.get("LLM_BASE_URL")
            or env.get("OPENAI_BASE_URL", "")
        ).rstrip("/")
        if model and "/" in model and api_key and base_url:
            provider, model_name = model.split("/", 1)
            # Keep the credential out of opencode.json and experiment artifacts.
            # OpenCode resolves this placeholder from the child-process environment.
            env["TARGET_LLM_API_KEY"] = api_key
            provider_config = {
                "$schema": "https://opencode.ai/config.json",
                "provider": {
                    provider: {
                        "npm": "@ai-sdk/openai-compatible",
                        "options": {
                            "baseURL": base_url,
                            "apiKey": "{env:TARGET_LLM_API_KEY}",
                        },
                        "models": {model_name: {"name": model_name, "tool_call": True}},
                    }
                },
                "model": model,
            }
            text = json.dumps(provider_config, indent=2, ensure_ascii=False)
            (config_dir / "opencode.json").write_text(text, encoding="utf-8")
            (legacy_dir / "opencode.json").write_text(text, encoding="utf-8")
            env["OPENCODE_CONFIG_CONTENT"] = text
        env.update({
            "HOME": str(run_home),
            "XDG_CONFIG_HOME": str(run_home / ".config"),
        })
        if api_key:
            env["OPENAI_API_KEY"] = api_key
        if base_url:
            env["OPENAI_BASE_URL"] = base_url
        return env

    def build_command(self, prompt: str, config: AgentRunConfig) -> list[str]:
        command = [
            self.opencode_bin,
            "run",
            "--format",
            "json",
            "--dangerously-skip-permissions",
            "--agent",
            "build",
            "--dir",
            str(config.work_dir),
        ]
        if config.model:
            command.extend(["--model", config.model])
        command.extend(config.extra_args)
        command.append(prompt)
        return command

    def build_result(self, **kwargs: Any) -> AgentResult:
        config: AgentRunConfig = kwargs["config"]
        events = parse_jsonl(kwargs["stdout"])
        trajectory = _normalize_opencode(events)
        last_message = "\n".join(step["text"] for step in trajectory if step.get("type") == "agent_message")[-8000:]
        _write_trajectory_outputs(
            config.work_dir,
            task_id=config.work_dir.name,
            prompt=kwargs["prompt"],
            trajectory=trajectory,
        )
        return AgentResult(
            agent=self.name,
            prompt=kwargs["prompt"],
            command=kwargs["command"],
            returncode=kwargs["returncode"],
            elapsed_sec=kwargs["elapsed_sec"],
            stdout=kwargs["stdout"],
            stderr=kwargs["stderr"],
            last_message=last_message,
            trajectory=trajectory,
            raw_events=events,
            error=kwargs["error"] or (kwargs["stderr"][-2000:] if kwargs["returncode"] else ""),
            artifacts=self.artifacts(config),
        )

    def artifacts(self, config: AgentRunConfig) -> dict[str, str]:
        data = super().artifacts(config)
        data.update({
            "raw": str(config.work_dir / self.raw_stdout_name),
            "stderr": str(config.work_dir / "stderr.log"),
            "trajectory": str(config.work_dir / "trajectory.json"),
            "trajectory_clean": str(config.work_dir / "trajectory_clean.json"),
            "visibility_report": str(config.work_dir / "visibility_report.json"),
        })
        return data


@dataclass
class HermesAgent(AgentBackend):
    hermes_bin: str = "hermes"
    provider: str = ""
    max_turns: int = 30
    name: str = "hermes"

    def prepare_workspace(self, config: AgentRunConfig) -> None:
        hermes_home = config.work_dir / ".hermes_home"
        (hermes_home / "skills").mkdir(parents=True, exist_ok=True)
        empty_bundled = hermes_home / "_empty_bundled_skills"
        empty_bundled.mkdir(parents=True, exist_ok=True)
        source_home = Path(os.environ.get("HERMES_HOME", "")).expanduser() if os.environ.get("HERMES_HOME") else Path.home() / ".hermes"
        for filename in (".env", "config.yaml"):
            source = source_home / filename
            if source.exists() and not (hermes_home / filename).exists():
                shutil.copy2(source, hermes_home / filename)
        destination = hermes_home / "skills" / safe_component(config.skill_name)
        if config.skill_source is not None:
            copy_skill_tree(config.skill_source, destination)
        elif config.skill_text.strip():
            write_skill_md(destination, config.skill_text)

    def build_env(self, config: AgentRunConfig) -> dict[str, str]:
        env = super().build_env(config)
        # Hermes runs from its own Python virtual environment.  Passing a
        # caller-level PYTHONPATH can make that venv import binary wheels built
        # for another interpreter (for example Python 3.9 pydantic_core inside
        # the Python 3.11 Hermes venv), causing startup failures before any
        # rollout happens.
        env.pop("PYTHONPATH", None)
        hermes_home = config.work_dir / ".hermes_home"
        env["HERMES_HOME"] = str(hermes_home)
        env["HERMES_BUNDLED_SKILLS"] = str(hermes_home / "_empty_bundled_skills")
        api_key = env.get("LLM_API_KEY") or env.get("OPENAI_API_KEY", "")
        base_url = (env.get("LLM_BASE_URL") or env.get("OPENAI_BASE_URL", "")).rstrip("/")
        model = config.model or env.get("LLM_MODEL", "")
        if api_key:
            env["OPENAI_API_KEY"] = api_key
        if base_url:
            env["CUSTOM_BASE_URL"] = base_url
        if model and base_url:
            config_path = hermes_home / "config.yaml"
            block = f"model:\n  default: {model}\n  provider: custom\n  base_url: {base_url}\n"
            config_path.write_text(block, encoding="utf-8")
        return env

    def build_command(self, prompt: str, config: AgentRunConfig) -> list[str]:
        command = [
            self.hermes_bin,
            "chat",
            "-q",
            prompt,
            "--quiet",
            "--yolo",
            "--source",
            "sigleak-hermes",
            "--max-turns",
            str(self.max_turns),
        ]
        if config.skill_source is not None or config.skill_text.strip():
            command.extend(["--skills", safe_component(config.skill_name)])
        if config.model:
            command.extend(["--model", config.model])
        if self.provider:
            command.extend(["--provider", self.provider])
        command.extend(config.extra_args)
        return command

    def build_result(self, **kwargs: Any) -> AgentResult:
        config: AgentRunConfig = kwargs["config"]
        session = self._load_latest_session(config.work_dir / ".hermes_home")
        trajectory = _normalize_hermes_session(session)
        if not trajectory and kwargs["stdout"].strip():
            trajectory = [{"type": "agent_message", "text": kwargs["stdout"].strip()}]
        last_message = "\n".join(step["text"] for step in trajectory if step.get("type") == "agent_message")[-8000:]
        _write_trajectory_outputs(
            config.work_dir,
            task_id=config.work_dir.name,
            prompt=kwargs["prompt"],
            trajectory=trajectory,
        )
        return AgentResult(
            agent=self.name,
            prompt=kwargs["prompt"],
            command=kwargs["command"],
            returncode=kwargs["returncode"],
            elapsed_sec=kwargs["elapsed_sec"],
            stdout=kwargs["stdout"],
            stderr=kwargs["stderr"],
            last_message=last_message,
            trajectory=trajectory,
            raw_events=session.get("messages", []) if isinstance(session, dict) else [],
            error=kwargs["error"] or (kwargs["stderr"][-2000:] if kwargs["returncode"] else ""),
            artifacts=self.artifacts(config),
        )

    def _load_latest_session(self, hermes_home: Path) -> dict[str, Any] | None:
        sessions = sorted((hermes_home / "sessions").glob("session_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for path in sessions:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(data, dict):
                return data
        return None

    def artifacts(self, config: AgentRunConfig) -> dict[str, str]:
        data = super().artifacts(config)
        data.update({
            "raw": str(config.work_dir / self.raw_stdout_name),
            "stderr": str(config.work_dir / "stderr.log"),
            "trajectory": str(config.work_dir / "trajectory.json"),
            "trajectory_clean": str(config.work_dir / "trajectory_clean.json"),
            "visibility_report": str(config.work_dir / "visibility_report.json"),
        })
        return data
