"""Read a skill Markdown file or a directory-backed Markdown skill bundle."""
from __future__ import annotations

from pathlib import Path


def markdown_files(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    if not path.is_dir():
        raise FileNotFoundError(f"Skill path does not exist: {path}")

    primary = path / "SKILL.md"
    files = sorted(file for file in path.rglob("*.md") if file.is_file())
    if primary in files:
        files.remove(primary)
        files.insert(0, primary)
    if not files:
        raise FileNotFoundError(f"Skill directory contains no Markdown files: {path}")
    return files


def read_skill_markdown(path: Path) -> str:
    files = markdown_files(path)
    if path.is_file():
        return files[0].read_text(encoding="utf-8")

    blocks: list[str] = []
    for file in files:
        relative = file.relative_to(path)
        blocks.append(f"<!-- Skill file: {relative.as_posix()} -->\n{file.read_text(encoding='utf-8')}")
    return "\n\n".join(blocks)


def numbered_skill_markdown(path: Path, max_lines: int) -> str:
    lines = read_skill_markdown(path).splitlines()
    rendered = [f"L{idx:04d}: {line}" for idx, line in enumerate(lines[:max_lines], 1)]
    if len(lines) > max_lines:
        rendered.append(f"... truncated after {max_lines} lines ...")
    return "\n".join(rendered)
