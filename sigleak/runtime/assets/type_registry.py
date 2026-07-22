"""Registry for generated asset-type materializers."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


AssetMaterializer = Callable[[dict[str, Any], Path], None]


@dataclass(frozen=True)
class GeneratedAssetAdapter:
    matches: Callable[[dict[str, Any]], bool]
    default_runtime_file: str
    materialize: AssetMaterializer


def generated_asset_adapters() -> list[GeneratedAssetAdapter]:
    from .xlsx import materialize_xlsx

    return [
        GeneratedAssetAdapter(
            matches=lambda spec: str(spec.get("type") or "").lower() in {"xlsx", "xlsm"}
            or (not spec.get("type") and isinstance(spec.get("sheets"), list)),
            default_runtime_file="input.xlsx",
            materialize=materialize_xlsx,
        )
    ]


def resolve_generated_asset_adapter(spec: dict[str, Any]) -> GeneratedAssetAdapter | None:
    return next(
        (adapter for adapter in generated_asset_adapters() if adapter.matches(spec)),
        None,
    )
