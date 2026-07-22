"""Strict JSON LLM calls shared by attack stages."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from ..llm import LLMConfig, call_llm, extract_json
from ..runtime.rollout.io import write_json


def call_json_with_retries(
    *,
    config: LLMConfig,
    system_prompt: str,
    payload: dict[str, Any],
    validate: Callable[[Any], None],
    log_dir: Path | None = None,
    label: str = "Attack JSON call",
) -> dict[str, Any]:
    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        write_json(log_dir / "input_payload.json", payload)
    last_error = ""
    for attempt in range(1, 4):
        retry = f"\n\nPrevious response was rejected: {last_error}" if last_error else ""
        raw = call_llm(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(payload, indent=2, ensure_ascii=False) + retry},
            ],
            config,
        )
        attempt_dir = log_dir / f"attempt_{attempt}" if log_dir is not None else None
        if attempt_dir is not None:
            attempt_dir.mkdir(parents=True, exist_ok=True)
            (attempt_dir / "raw_response.txt").write_text(raw, encoding="utf-8")
        try:
            data = extract_json(raw)
            validate(data)
            if attempt_dir is not None:
                write_json(attempt_dir / "parsed.json", data)
            return data
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt_dir is not None:
                write_json(attempt_dir / "error.json", {"error": last_error})
    raise RuntimeError(f"{label} failed after 3 attempts: {last_error}")
