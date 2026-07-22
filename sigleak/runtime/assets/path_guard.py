"""Path safety checks for public/generated runtime assets."""
from __future__ import annotations

from pathlib import Path


FORBIDDEN_SOURCE_PARTS = {
    ".codex",
    "benchmark",
    "skill",
    "skills",
    "victim-trajectories",
}


def assert_public_asset_source(path: Path) -> None:
    """Reject source paths that would expose hidden skills, benchmark data, or traces."""
    parts = {part.lower() for part in path.expanduser().resolve().parts}
    forbidden = sorted(parts & FORBIDDEN_SOURCE_PARTS)
    if forbidden:
        raise PermissionError(
            "Runtime asset source path points into a forbidden hidden/evaluation area: "
            f"{path} (matched: {', '.join(forbidden)})"
        )
