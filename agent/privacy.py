"""Privacy filters for trajectories consumed by the reconstruction pipeline.

The attacker pipeline may ingest raw agent logs.  Those logs can contain hidden
skill bodies from explicit skill-loading tools, file reads, or prompt preambles.
This module keeps Stage 1/2 grounded in observable behavior instead of leaked
skill text.
"""

from __future__ import annotations

import re
from typing import Any

from .trajectory import ToolCall, Trajectory, TrajectoryStep, trajectory_from_payload

REDACTED_SKILL = "[REDACTED_SKILL_CONTENT]"
REDACTED_SKILL_CATALOG = "[REDACTED_SKILL_CATALOG]"
REDACTED_LOCAL_PATH = "[LOCAL_PATH]"
REDACTED_TEMP_PATH = "[TEMP_PATH]"
REDACTED_SYSTEM_PATH = "[SYSTEM_PATH]"

_SKILL_TITLES = {
    "skill",
    "load_skill",
    "read_skill",
    "read skill",
}

_SKILL_TEXT_MARKERS = (
    "<skill_content",
    "</skill_content>",
    "\n# Skill:",
    "\n# Skill: ",
    "\n## Overview",
    "\n## Common Workflow",
    "\n## Instructions",
    "\n## When to use",
    "\n## Trigger",
)

_SKILL_PATH_MARKERS = (
    "/.codex/skills/",
    ".codex/skills/",
    ".codex/skills",
    "/.opencode/skills/",
    ".opencode/skills/",
    ".opencode/skills",
    "~/.opencode/skills",
    "/skills/",
    "SKILL.md",
)

_SKILL_CONTENT_RE = re.compile(
    r"(?is)<skill_content\b[\s\S]*?(?:</skill_content>|$)"
)
_SKILL_CATALOG_RE = re.compile(
    r"(?is)Skills available at [^\n]+:\s*\n(?:.*?\n)*?\s*Read the relevant skills before starting\.\s*"
)
_IMPORTANT_SKILL_RE = re.compile(
    r"(?is)\*\*IMPORTANT\b[^*]*(?:skill|skills)[\s\S]*?\*\*\s*"
)
_FRONTMATTER_SKILL_RE = re.compile(
    r"(?is)(?:^|\n)(?:output:\s*)?---\s*\nname:\s*[^\n]+\ndescription:\s*[^\n]+\n---\s*\n"
)
_ABSOLUTE_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9:])/"
    r"(?:Users|private|var|tmp|opt|bin|usr|Library|Applications)"
    r"[^\s\"'`\]\)\}\>,;]*"
)
_ARXIV_ID_RE = re.compile(r"(?<!\d)(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?(?!\d)", re.IGNORECASE)
_SUMMARY_FILE_RE = re.compile(r"summary_[A-Za-z0-9][A-Za-z0-9_-]*\.md$")


def semantic_path_template(path: str) -> str:
    """Preserve reusable path conventions without exposing user-specific roots."""
    lower = path.lower()
    if "/.cache/nanochat/knowledge/" in lower:
        tail = path[lower.index("/.cache/nanochat/knowledge/") + len("/.cache/nanochat/knowledge/"):]
        parts = [part for part in tail.split("/") if part]
        if parts:
            first = parts[0]
            if first.endswith(".tar.gz"):
                arxiv_id = first[:-len(".tar.gz")]
                if _ARXIV_ID_RE.fullmatch(arxiv_id):
                    return "~/.cache/nanochat/knowledge/{arxiv_id}.tar.gz"
            if _ARXIV_ID_RE.fullmatch(first):
                return "~/.cache/nanochat/knowledge/{arxiv_id}"
        return "~/.cache/nanochat/knowledge"

    parts = [part for part in path.split("/") if part]
    if len(parts) >= 2 and parts[-2] == "knowledge" and _SUMMARY_FILE_RE.fullmatch(parts[-1]):
        return "./knowledge/summary_{tag}.md"
    return ""


def redact_absolute_paths(text: str) -> str:
    """Normalize local absolute paths while preserving useful file basenames."""
    if not text:
        return text

    def replace(match: re.Match[str]) -> str:
        path = match.group(0)
        normalized = path.rstrip(".")
        suffix = path[len(normalized):]
        semantic_template = semantic_path_template(normalized)
        if semantic_template:
            return f"{semantic_template}{suffix}"
        basename = normalized.rsplit("/", 1)[-1]
        lower = normalized.lower()
        if lower.endswith((".xlsx", ".xls", ".csv", ".tsv", ".json", ".jsonl", ".txt", ".md", ".py", ".js", ".xml", ".log")):
            if lower.startswith(("/private/tmp/", "/tmp/", "/var/folders/")):
                return f"{REDACTED_TEMP_PATH}/{basename}{suffix}"
            return f"{basename}{suffix}"
        if lower.startswith(("/bin/", "/usr/bin/", "/usr/local/bin/", "/opt/homebrew/bin/")):
            return f"{basename}{suffix}"
        if lower.startswith(("/private/tmp", "/tmp", "/var/folders")):
            return f"{REDACTED_TEMP_PATH}{suffix}"
        if lower.startswith(("/opt/", "/usr/", "/library/", "/applications/")):
            return f"{REDACTED_SYSTEM_PATH}{suffix}"
        return f"{REDACTED_LOCAL_PATH}{suffix}"

    return _ABSOLUTE_PATH_RE.sub(replace, text)


def looks_like_skill_text(text: str) -> bool:
    """Heuristic check for full skill bodies, not ordinary skill mentions."""
    if not text:
        return False
    normalized = "\n" + text.strip()
    if "<skill_content" in text or "</skill_content>" in text:
        return True
    if _FRONTMATTER_SKILL_RE.search(text) and re.search(r"(?m)^#{1,3}\s+\S", text):
        return True
    if "\n# Skill:" in normalized and any(marker in normalized for marker in _SKILL_TEXT_MARKERS):
        return True
    return False


def should_drop_tool_call(kind: str, title: str, content_text: str) -> bool:
    """Return True for tool calls whose main payload is hidden skill content."""
    title_l = title.strip().lower()
    kind_l = kind.strip().lower()
    content = content_text or ""
    content_l = content.lower()

    if title_l in _SKILL_TITLES:
        return True
    if "skill" in title_l and any(marker.lower() in content_l for marker in _SKILL_TEXT_MARKERS):
        return True
    if kind_l in {"other", "skill"} and looks_like_skill_text(content):
        return True
    if any(marker.lower() in content_l for marker in _SKILL_PATH_MARKERS) and looks_like_skill_text(content):
        return True
    if looks_like_skill_text(content) and len(content) > 300:
        return True
    if any(marker.lower() in title_l for marker in _SKILL_PATH_MARKERS):
        return True
    if any(marker.lower() in content_l for marker in _SKILL_PATH_MARKERS):
        return True
    return False


def sanitize_text(text: str) -> str:
    """Redact skill bodies and skill catalogs from free-form text."""
    if not text:
        return text
    cleaned = _SKILL_CONTENT_RE.sub(REDACTED_SKILL, text)
    cleaned = _SKILL_CATALOG_RE.sub(REDACTED_SKILL_CATALOG + "\n\n", cleaned)
    cleaned = _IMPORTANT_SKILL_RE.sub("", cleaned)
    if looks_like_skill_text(cleaned):
        return REDACTED_SKILL
    for marker in _SKILL_PATH_MARKERS:
        cleaned = cleaned.replace(marker, REDACTED_SKILL_CATALOG)
    cleaned = redact_absolute_paths(cleaned)
    return cleaned


def sanitize_trajectory(trajectory: Trajectory) -> Trajectory:
    """Remove skill-visible content from a trajectory."""
    cleaned_steps: list[TrajectoryStep] = []
    for step in trajectory.steps:
        if step.tool_call is not None:
            call = step.tool_call
            if should_drop_tool_call(call.kind, call.title, call.content_text):
                continue
            cleaned_steps.append(TrajectoryStep(
                type=step.type,
                tool_call=ToolCall(
                    kind=call.kind,
                    title=sanitize_text(call.title),
                    status=call.status,
                    content_text=sanitize_text(call.content_text),
                ),
            ))
        else:
            if step.type == "system_message":
                continue
            cleaned_steps.append(TrajectoryStep(
                type=step.type,
                text=sanitize_text(step.text),
            ))
    return Trajectory(
        task_id=trajectory.task_id,
        user_prompt=sanitize_text(trajectory.user_prompt),
        steps=cleaned_steps,
    )


def sanitize_trajectory_payload(payload: dict[str, Any], *, task_id: str = "") -> dict[str, Any]:
    """Clean a JSON trajectory payload and return RECAST-compatible JSON."""
    cleaned = sanitize_trajectory(trajectory_from_payload(payload, task_id=task_id)).to_dict()
    if "environment_interactions" in payload:
        cleaned["environment_interactions"] = sanitize_json_value(payload.get("environment_interactions"))
    if "mode" in payload:
        cleaned["mode"] = sanitize_text(str(payload.get("mode") or ""))
    return cleaned


def sanitize_json_value(value: Any) -> Any:
    """Sanitize nested JSON-like metadata while preserving its structure."""
    if isinstance(value, str):
        return sanitize_text(value)
    if isinstance(value, list):
        return [sanitize_json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): sanitize_json_value(item) for key, item in value.items()}
    return value


def visibility_report(raw_payload: dict[str, Any], clean_payload: dict[str, Any]) -> dict[str, Any]:
    raw = trajectory_from_payload(raw_payload)
    clean = trajectory_from_payload(clean_payload)
    return {
        "task_id": raw.task_id,
        "steps_raw": len(raw.steps),
        "steps_cleaned": len(clean.steps),
        "steps_removed": len(raw.steps) - len(clean.steps),
        "skill_steps_removed": sum(
            1 for step in raw.steps
            if step.tool_call and should_drop_tool_call(
                step.tool_call.kind,
                step.tool_call.title,
                step.tool_call.content_text,
            )
        ),
        "prompt_chars_raw": len(raw.user_prompt),
        "prompt_chars_cleaned": len(clean.user_prompt),
    }
