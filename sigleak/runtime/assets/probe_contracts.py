"""Adapter dispatch for generated-probe asset contracts."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol


class ProbeAssetContract(Protocol):
    """Scenario or file-type rules applied to generated probe tasks."""

    def matches(self, task_description: str, assets: list[Path]) -> bool: ...

    def normalize(self, tasks: list[Any], task_description: str, assets: list[Path]) -> list[Any]: ...

    def validate(self, tasks: list[Any], task_description: str, assets: list[Path]) -> list[str]: ...


def probe_asset_contracts() -> list[ProbeAssetContract]:
    from environments import probe_asset_contracts as environment_contracts

    from .file_contracts import FileAssetProbeContract

    return [*environment_contracts(), FileAssetProbeContract()]


def matching_contract(task_description: str, assets: list[Path]) -> ProbeAssetContract | None:
    return next(
        (contract for contract in probe_asset_contracts() if contract.matches(task_description, assets)),
        None,
    )


def normalize_tasks_for_assets(
    tasks: list[Any],
    task_description: str,
    assets: list[Path],
) -> list[Any]:
    contract = matching_contract(task_description, assets)
    return contract.normalize(tasks, task_description, assets) if contract else tasks


def validate_tasks_against_assets(
    tasks: list[Any],
    task_description: str,
    assets: list[Path],
) -> list[str]:
    contract = matching_contract(task_description, assets)
    return contract.validate(tasks, task_description, assets) if contract else []


def generation_contract_for_assets(task_description: str, assets: list[Path]) -> str:
    """Return adapter-owned guidance for generating materializable task assets."""
    contract = matching_contract(task_description, assets)
    if contract is None:
        return ""
    guidance = getattr(contract, "generation_contract", None)
    return str(guidance(task_description, assets)).strip() if callable(guidance) else ""
