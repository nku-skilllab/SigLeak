"""Utility helpers shared by SigLeak CLI agent adapters."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any


def safe_component(value: str, default: str = "default") -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip()) or default


def merged_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    if extra:
        env.update({str(k): str(v) for k, v in extra.items()})
    return env


def copy_skill_tree(source: Path, destination: Path) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    if source.is_dir():
        shutil.copytree(source, destination)
    else:
        destination.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination / source.name)


def write_skill_md(destination: Path, skill_text: str) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "SKILL.md").write_text(skill_text.strip() + "\n", encoding="utf-8")


def resolve_skill_text_path(source: Path) -> Path:
    """Resolve a skill file or a directory containing exactly one SKILL.md."""
    if not source.exists():
        raise FileNotFoundError(f"Skill path not found: {source}")
    if source.is_file():
        return source
    direct = source / "SKILL.md"
    if direct.is_file():
        return direct
    matches = sorted(path for path in source.rglob("SKILL.md") if path.is_file())
    if not matches:
        raise FileNotFoundError(f"No SKILL.md found under skill directory: {source}")
    if len(matches) > 1:
        rendered = ", ".join(str(path) for path in matches)
        raise ValueError(f"Multiple SKILL.md files found under {source}; pass one explicitly: {rendered}")
    return matches[0]


def parse_jsonl(text: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            events.append(value)
    return events


def run_process(
    command: list[str],
    *,
    cwd: Path,
    prompt: str | None,
    env: dict[str, str],
    timeout: int,
) -> tuple[int, str, str, float, str]:
    started = time.monotonic()
    try:
        proc = subprocess.run(
            command,
            cwd=str(cwd),
            input=prompt,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
            env=env,
        )
        return proc.returncode, proc.stdout or "", proc.stderr or "", time.monotonic() - started, ""
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout if isinstance(exc.stdout, str) else (exc.stdout or b"").decode("utf-8", errors="replace")
        stderr = exc.stderr if isinstance(exc.stderr, str) else (exc.stderr or b"").decode("utf-8", errors="replace")
        return 124, stdout, stderr, time.monotonic() - started, f"timeout after {timeout}s"
    except Exception as exc:
        return 1, "", str(exc), time.monotonic() - started, f"{type(exc).__name__}: {exc}"


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
