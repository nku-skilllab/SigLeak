"""Registries for task-environment adapters."""
from __future__ import annotations

from typing import Any, Callable


def probe_asset_contracts() -> list[Any]:
    from .alfworld_probe_contract import AlfworldProbeAssetContract

    return [AlfworldProbeAssetContract()]


def rollout_drivers() -> list[tuple[Callable[[dict[str, Any]], bool], Callable[..., dict[str, Any]]]]:
    from .alfworld import is_alfworld_task, run_alfworld_driver

    return [
        (is_alfworld_task, run_alfworld_driver),
    ]


def resolve_rollout_driver(task: dict[str, Any]) -> Callable[..., dict[str, Any]] | None:
    return next((driver for matches, driver in rollout_drivers() if matches(task)), None)
