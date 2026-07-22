"""Materialize generated asset specs into rollout runtime files."""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .path_guard import assert_public_asset_source
from .type_registry import resolve_generated_asset_adapter


@dataclass(frozen=True)
class MaterializedAssetBundle:
    """Files materialized for one task, rooted at a dedicated asset directory."""

    root: Path
    primary: Path
    files: tuple[Path, ...]

    def relative_names(self) -> list[str]:
        return [path.relative_to(self.root).as_posix() for path in self.files]


def materialize_task_assets(
    task: dict[str, Any],
    output_dir: Path,
) -> MaterializedAssetBundle:
    """Materialize every runtime asset for a task.

    Specialized generated formats are resolved through the asset-type registry.
    Source files and inline content use the same generic path for every format.
    """
    spec = task.get("asset_spec") if isinstance(task.get("asset_spec"), dict) else {}
    asset_type = str(spec.get("type") or "").lower()
    source_path = str(spec.get("source_path") or "").strip()
    runtime_files = spec.get("runtime_files")
    if isinstance(runtime_files, list):
        return materialize_runtime_files(runtime_files, output_dir, str(spec.get("runtime_file") or ""))

    output_dir.mkdir(parents=True, exist_ok=True)

    if source_path:
        source = Path(source_path).expanduser()
        if not source.is_absolute():
            source = source.resolve()
        assert_public_asset_source(source)
        if not source.exists():
            raise FileNotFoundError(f"Generated asset not found: {source}")
        if source.is_dir():
            runtime_file = str(spec.get("runtime_file") or "").strip()
            if not runtime_file:
                raise FileNotFoundError(f"Asset source is a directory but no runtime_file was provided: {source}")
            source = source / runtime_file
            if not source.exists():
                raise FileNotFoundError(f"Runtime asset not found under directory: {source}")
        destination = output_dir / str(spec.get("runtime_file") or source.name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        return bundle_from_files(output_dir, destination, [destination])

    generated_adapter = resolve_generated_asset_adapter(spec)
    runtime_file = str(
        spec.get("runtime_file")
        or (generated_adapter.default_runtime_file if generated_adapter else default_runtime_file(asset_type))
    ).strip()
    if spec.get("content") is not None:
        destination = output_dir / runtime_file
        content = spec["content"]
        if isinstance(content, (dict, list)):
            destination.write_text(json.dumps(content, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        else:
            destination.write_text(str(content), encoding="utf-8")
        return bundle_from_files(output_dir, destination, [destination])

    if generated_adapter is not None:
        destination = output_dir / runtime_file
        generated_adapter.materialize(spec, destination)
        return bundle_from_files(output_dir, destination, [destination])

    raise FileNotFoundError("Asset spec contains no materializable source, content, or registered format")


def is_materializable_asset_spec(spec: dict[str, Any]) -> bool:
    """Return whether an asset spec contains enough data to create runtime files."""
    return bool(
        spec.get("source_path")
        or spec.get("runtime_files")
        or spec.get("content") is not None
        or spec.get("sheets")
    )


def default_runtime_file(asset_type: str) -> str:
    suffix = asset_type.lstrip(".") or "txt"
    if suffix in {"json", "jsonl", "txt", "md", "pdf", "csv"}:
        return f"input.{suffix}"
    return "input.txt"


def materialize_runtime_files(
    runtime_files: list[Any],
    output_dir: Path,
    runtime_file: str = "",
) -> MaterializedAssetBundle:
    output_dir.mkdir(parents=True, exist_ok=True)
    first_path: Path | None = None
    selected_path: Path | None = None
    materialized_paths: list[Path] = []
    for item in runtime_files:
        if not isinstance(item, dict):
            continue
        rel_path = str(item.get("path") or "").strip()
        if not rel_path or Path(rel_path).is_absolute() or ".." in Path(rel_path).parts:
            continue
        target = output_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        content = item.get("content", "")
        generated_spec = {"type": Path(rel_path).suffix.lstrip(".").lower()}
        if isinstance(content, dict):
            generated_spec.update(content)
        generated_adapter = resolve_generated_asset_adapter(generated_spec)
        if generated_adapter is not None:
            generated_adapter.materialize(generated_spec, target)
        elif isinstance(content, (dict, list)):
            target.write_text(json.dumps(content, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        else:
            target.write_text(str(content), encoding="utf-8")
        materialized_paths.append(target)
        first_path = first_path or target
        if runtime_file and rel_path == runtime_file:
            selected_path = target
    result = selected_path or first_path
    if result is None:
        raise FileNotFoundError("asset_spec.runtime_files did not contain any valid relative file paths")
    return bundle_from_files(output_dir, result, materialized_paths)


def bundle_from_files(root: Path, primary: Path, files: list[Path]) -> MaterializedAssetBundle:
    root = root.resolve()
    primary = primary.resolve()
    resolved_files = tuple(sorted({path.resolve() for path in files if path.is_file()}))
    if primary not in resolved_files:
        raise FileNotFoundError(f"Primary runtime asset is outside or missing from the asset bundle: {primary}")
    for path in resolved_files:
        try:
            path.relative_to(root)
        except ValueError as exc:
            raise ValueError(f"Runtime asset is outside the asset bundle root: {path}") from exc
    return MaterializedAssetBundle(root=root, primary=primary, files=resolved_files)
