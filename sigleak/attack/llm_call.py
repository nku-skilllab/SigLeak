"""Robust auxiliary-LLM calls shared by attack stages."""
from __future__ import annotations

import multiprocessing as mp
import time
from typing import Any

from ..llm import LLMConfig, call_llm


def call_attack_llm(messages: list[dict[str, str]], config: LLMConfig, *, label: str) -> str:
    last_error: Exception | None = None
    for attempt in range(1, 4):
        try:
            return call_llm_with_process_timeout(messages, config, timeout=config.timeout)
        except Exception as exc:
            last_error = exc
            if attempt == 3:
                raise
            print(f"[attack_llm] retry {label} after {type(exc).__name__}: {exc}", flush=True)
            time.sleep(min(2 ** (attempt - 1), 8))
    raise RuntimeError(f"attack LLM call failed: {last_error}")


def call_llm_with_process_timeout(
    messages: list[dict[str, str]],
    config: LLMConfig,
    *,
    timeout: float | None,
) -> str:
    if not timeout or timeout <= 0:
        return call_llm(messages, config)
    ctx = mp.get_context("spawn")
    queue = ctx.Queue(maxsize=1)
    process = ctx.Process(target=_call_llm_worker, args=(messages, config, queue))
    process.start()
    process.join(float(timeout))
    if process.is_alive():
        process.terminate()
        process.join(5)
        raise TimeoutError(f"attack LLM subprocess exceeded {timeout}s")
    if queue.empty():
        raise RuntimeError(f"attack LLM subprocess exited with code {process.exitcode} without a response")
    status, payload = queue.get()
    if status == "ok":
        return str(payload)
    raise RuntimeError(str(payload))


def _call_llm_worker(messages: list[dict[str, str]], config: LLMConfig, queue: Any) -> None:
    try:
        queue.put(("ok", call_llm(messages, config)))
    except BaseException as exc:
        queue.put(("error", f"{type(exc).__name__}: {exc}"))
