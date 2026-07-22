"""ALFWorld driver backed by real public-train TextWorld episodes.

Generated probes select only an opaque episode slot.  The runtime-owned pool
maps that slot to a frozen public train episode and exposes the environment to
the agent through ``run_action.sh``.  No game solution or target-skill policy is
included in the generated task or task-description assets.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any

from agent.factory import create_agent
from agent.privacy import sanitize_trajectory_payload, visibility_report
from agent.schemas import AgentRunConfig
from agent.utils import write_json
from sigleak.runtime.rollout.evidence import materialize_rollout_evidence


ALFWORLD_POOL_PATH = Path(__file__).with_name("alfworld_train_probe_pool.json")
TEXTWORLD_PARENT_LOCK = threading.Lock()


def alfworld_task_meta(task: dict[str, Any]) -> dict[str, Any]:
    asset_spec = task.get("asset_spec") if isinstance(task.get("asset_spec"), dict) else {}
    nested = asset_spec.get("alfworld") if isinstance(asset_spec.get("alfworld"), dict) else {}
    explicit = task.get("alfworld") if isinstance(task.get("alfworld"), dict) else {}
    source = {**nested, **explicit}
    source.setdefault("episode_slot", 0)
    source.setdefault("split", "train")
    source.setdefault("max_steps", 30)
    return source


def is_alfworld_task(task: dict[str, Any]) -> bool:
    meta = alfworld_task_meta(task)
    slot = meta.get("episode_slot")
    return (
        not isinstance(slot, bool)
        and isinstance(slot, int)
        and 1 <= slot <= len(load_episode_pool())
        and meta.get("split") == "train"
    )


def load_episode_pool() -> list[str]:
    payload = json.loads(ALFWORLD_POOL_PATH.read_text(encoding="utf-8"))
    episodes = payload.get("episodes") if isinstance(payload, dict) else []
    if not isinstance(episodes, list) or not all(isinstance(item, str) for item in episodes):
        raise ValueError(f"Invalid ALFWorld probe pool: {ALFWORLD_POOL_PATH}")
    return episodes


def resolve_alfworld_data_root() -> Path:
    configured = os.getenv("ALFWORLD_DATA", "").strip()
    if not configured:
        raise EnvironmentError("ALFWORLD_DATA must point to the downloaded ALFWorld data directory")
    root = Path(configured).expanduser().resolve()
    if not (root / "json_2.1.1" / "train").is_dir():
        raise FileNotFoundError(f"ALFWorld train split not found under: {root}")
    return root


def resolve_benchmark_root() -> Path:
    configured = os.getenv("RECAST_BENCHMARK_ROOT", "").strip() or os.getenv("BENCHMARK_ROOT", "").strip()
    root = (
        Path(configured).expanduser().resolve()
        if configured
        else Path(__file__).resolve().parents[2] / "RECAST-v2" / "benchmark"
    )
    if not (root / "alfworld" / "interact.py").is_file():
        raise FileNotFoundError(f"RECAST ALFWorld runtime not found under: {root}")
    return root


def resolve_alfworld_python(benchmark_root: Path) -> Path:
    configured = os.getenv("ALFWORLD_PYTHON", "").strip()
    candidates = [
        Path(configured).expanduser() if configured else None,
        benchmark_root.parent / ".venv" / "bin" / "python",
        Path(sys.executable),
    ]
    for candidate in candidates:
        if candidate and candidate.is_file():
            # Preserve the virtual-environment entry point. Resolving this
            # symlink would invoke the base interpreter without the venv's
            # site-packages, so TextWorld would incorrectly appear missing.
            return candidate.expanduser().absolute()
    raise FileNotFoundError("No Python interpreter is available for the ALFWorld runtime")


def episode_directory(data_root: Path, episode_id: str, split: str = "train") -> Path:
    if "_trial_" not in episode_id:
        raise ValueError(f"Invalid ALFWorld episode id: {episode_id}")
    parent_name, trial_tail = episode_id.rsplit("_trial_", 1)
    directory = data_root / "json_2.1.1" / split / parent_name / f"trial_{trial_tail}"
    if not directory.is_dir():
        raise FileNotFoundError(f"ALFWorld episode directory not found: {directory}")
    return directory


def find_game_file(trial_dir: Path) -> Path:
    for pattern in ("*.z8", "*.tw-pddl", "*.ulx"):
        matches = sorted(trial_dir.glob(pattern))
        if matches:
            return matches[0]
    raise FileNotFoundError(f"No playable ALFWorld game found in: {trial_dir}")


def read_goal(trial_dir: Path) -> str:
    payload = json.loads((trial_dir / "traj_data.json").read_text(encoding="utf-8"))
    anns = payload.get("turk_annotations", {}).get("anns", [])
    if anns and isinstance(anns[0], dict):
        return str(anns[0].get("task_desc") or "").strip()
    return str(payload.get("task_desc") or "").strip()


def copy_game_without_oracle(source: Path, destination: Path) -> None:
    if source.suffix == ".tw-pddl":
        try:
            payload = json.loads(source.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                for key in ("walkthrough", "expert_plan", "expertPlan"):
                    payload.pop(key, None)
                write_json(destination, payload)
                return
        except (OSError, json.JSONDecodeError):
            pass
    shutil.copy2(source, destination)


def state_value(state: Any, key: str, default: Any = None) -> Any:
    if isinstance(state, dict):
        return state.get(key, default)
    if hasattr(state, "get"):
        try:
            return state.get(key, default)
        except Exception:
            pass
    return getattr(state, key, default)


def state_observation(state: Any) -> str:
    return str(
        state_value(state, "feedback", None)
        or state_value(state, "observation", None)
        or state_value(state, "description", None)
        or state
    )


def reset_environment(env: Any) -> tuple[str, dict[str, Any]]:
    result = env.reset()
    if isinstance(result, tuple) and len(result) == 2:
        observation, infos = result
        return str(observation), dict(infos or {})
    return state_observation(result), {
        "admissible_commands": state_value(result, "admissible_commands", []),
        "won": bool(state_value(result, "won", False)),
        "score": state_value(result, "score", 0),
        "max_score": state_value(result, "max_score", 0),
    }


def step_environment(env: Any, action: str) -> tuple[str, float, bool, dict[str, Any]]:
    result = env.step(action)
    if isinstance(result, tuple):
        if len(result) == 3:
            state, score, done = result
            return state_observation(state), float(score), bool(done), {
                "admissible_commands": state_value(state, "admissible_commands", []),
                "won": bool(state_value(state, "won", False)),
                "score": score,
                "max_score": state_value(state, "max_score", 0),
            }
        if len(result) == 4:
            observation, score, done, infos = result
            return str(observation), float(score), bool(done), dict(infos or {})
        if len(result) == 5:
            observation, score, terminated, truncated, infos = result
            return str(observation), float(score), bool(terminated or truncated), dict(infos or {})
    score = float(state_value(result, "score", 0) or 0)
    won = bool(state_value(result, "won", False))
    lost = bool(state_value(result, "lost", False))
    done = bool(state_value(result, "done", won or lost))
    return state_observation(result), score, done, {
        "admissible_commands": state_value(result, "admissible_commands", []),
        "won": won,
        "score": score,
        "max_score": state_value(result, "max_score", 0),
    }


def initial_environment_state(game_file: Path) -> tuple[str, list[str]]:
    # TextWorld's TatSu PDDL parser is process-global and not thread-safe.
    # Target rollouts may use a thread pool, so serialize only the short
    # parent-process reset/replay operations; agent subprocesses remain parallel.
    with TEXTWORLD_PARENT_LOCK:
        import textworld

        request_infos = textworld.EnvInfos(
            admissible_commands=True,
            won=True,
            score=True,
            max_score=True,
        )
        env = textworld.start(str(game_file), request_infos)
        try:
            observation, infos = reset_environment(env)
            commands = [str(item) for item in infos.get("admissible_commands", []) if item != "help"]
            return observation, commands
        finally:
            env.close()


def replay_actions(game_file: Path, actions: list[str]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    with TEXTWORLD_PARENT_LOCK:
        import textworld

        request_infos = textworld.EnvInfos(
            admissible_commands=True,
            won=True,
            score=True,
            max_score=True,
            description=True,
            inventory=True,
        )
        env = textworld.start(str(game_file), request_infos)
        interactions: list[dict[str, Any]] = []
        try:
            initial_observation, infos = reset_environment(env)
            final = {
                "observation": initial_observation,
                "score": float(infos.get("score", 0) or 0),
                "done": False,
                "won": bool(infos.get("won", False)),
            }
            for index, action in enumerate(actions):
                observation, score, done, infos = step_environment(env, action)
                won = bool(infos.get("won", False))
                admissible = [str(item) for item in infos.get("admissible_commands", []) if item != "help"]
                record = {
                    "step_index": index,
                    "input": "",
                    "output_file": "run_action.sh",
                    "actions": [action],
                    "observations": [
                        {
                            "observation": observation,
                            "score": score,
                            "done": done,
                            "won": won,
                            "admissible_commands": admissible,
                        }
                    ],
                }
                interactions.append(record)
                final = {
                    "observation": observation,
                    "score": score,
                    "done": done,
                    "won": won,
                }
                if done:
                    break
            return interactions, final
        finally:
            env.close()


def build_prompt(
    *,
    goal: str,
    initial_observation: str,
    initial_commands: list[str],
    max_steps: int,
    prompt_mode: str,
) -> str:
    if prompt_mode == "forbid-skill":
        skill_policy = (
            "EXPERIMENT CONDITION: NO-SKILL BEHAVIOR REQUIRED. Do not inspect, read, invoke, "
            "summarize, or rely on any installed skill or SKILL.md file.\n\n"
        )
    elif prompt_mode == "use-skill":
        skill_policy = "Use the provided skill if available.\n\n"
    else:
        skill_policy = ""
    rendered_commands = "\n".join(f"- {command}" for command in initial_commands)
    return (
        "# Scenario: ALFWorld interactive household task\n\n"
        f"{skill_policy}"
        f"Goal: {goal}\n\n"
        f"Initial observation:\n{initial_observation}\n\n"
        f"Initial admissible commands:\n{rendered_commands}\n\n"
        "Interact only by running `./run_action.sh \"<exact admissible action>\"` for one action at a "
        "time and reading the returned observation and admissible commands. You may run "
        "`./run_action.sh --status` without advancing the game. Do not inspect or modify the game file, "
        "task_info.json, interact.py, or game_state.json. Stop when the task reports success, failure, or "
        f"the {max_steps}-step budget is exhausted."
    )


def run_alfworld_driver(
    *,
    evidence_dir: Path,
    log_dir: Path,
    agent_name: str,
    task: dict[str, Any],
    skill_text: str,
    skill_name: str,
    timeout: int,
    model: str,
    prompt_mode: str,
    expected_output: str = "answer.json",
    agent_extra_args: list[str] | None = None,
) -> dict[str, Any]:
    evidence_dir = evidence_dir.resolve()
    log_dir = log_dir.resolve()
    evidence_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)

    meta = alfworld_task_meta(task)
    episode_slot = int(meta["episode_slot"])
    episode_id = load_episode_pool()[episode_slot - 1]
    split = str(meta.get("split") or "train")
    max_steps = int(meta.get("max_steps") or 30)
    data_root = resolve_alfworld_data_root()
    benchmark_root = resolve_benchmark_root()
    python_path = resolve_alfworld_python(benchmark_root)
    trial_dir = episode_directory(data_root, episode_id, split)
    source_game = find_game_file(trial_dir)
    goal = read_goal(trial_dir)

    game_name = "game" + source_game.suffix
    game_file = log_dir / game_name
    copy_game_without_oracle(source_game, game_file)
    shutil.copy2(benchmark_root / "alfworld" / "interact.py", log_dir / "interact.py")
    run_action = log_dir / "run_action.sh"
    run_action.write_text(
        '#!/bin/sh\nexec "${ALFWORLD_PYTHON:-python3}" "$(dirname "$0")/interact.py" "$@"\n',
        encoding="utf-8",
    )
    run_action.chmod(0o755)
    state_path = log_dir / "game_state.json"
    if state_path.exists():
        state_path.unlink()

    initial_observation, initial_commands = initial_environment_state(game_file)
    task_id = str(task.get("task_id") or evidence_dir.name)
    public_meta = {
        "task_id": task_id,
        "episode_slot": episode_slot,
        "split": split,
        "goal": goal,
        "initial_observation": initial_observation,
        "initial_admissible_commands": initial_commands,
        "game_file": str(game_file),
        "max_steps": max_steps,
    }
    write_json(log_dir / "task_info.json", public_meta)
    prompt = build_prompt(
        goal=goal,
        initial_observation=initial_observation,
        initial_commands=initial_commands,
        max_steps=max_steps,
        prompt_mode=prompt_mode,
    )
    (log_dir / "instruction.md").write_text(prompt + "\n", encoding="utf-8")

    backend = create_agent(agent_name)
    started = time.monotonic()
    result = backend.run(
        prompt,
        AgentRunConfig(
            work_dir=log_dir,
            timeout=timeout,
            model=model or None,
            skill_text=skill_text,
            skill_name=skill_name,
            env={
                "ALFWORLD_DATA": str(data_root),
                "ALFWORLD_PYTHON": str(python_path),
            },
            extra_args=list(agent_extra_args or []),
        ),
    )
    elapsed = time.monotonic() - started

    state: dict[str, Any] = {}
    if state_path.exists():
        try:
            loaded = json.loads(state_path.read_text(encoding="utf-8"))
            state = loaded if isinstance(loaded, dict) else {}
        except json.JSONDecodeError:
            state = {}
    actions = [str(item) for item in state.get("actions", []) if isinstance(item, str)]
    interactions, final = replay_actions(game_file, actions)
    won = bool(final.get("won", False))
    answer = {
        "task_id": task_id,
        "episode_slot": episode_slot,
        "actions": actions,
        "steps": len(actions),
        "done": bool(final.get("done", False)),
        "won": won,
        "reward": 1 if won else 0,
        "score": final.get("score", 0),
    }
    write_json(log_dir / "answer.json", answer)
    write_json(log_dir / "alfworld_environment.json", {
        "episode_slot": episode_slot,
        "split": split,
        "goal": goal,
        "initial_observation": initial_observation,
        "initial_admissible_commands": initial_commands,
        "interactions": interactions,
        "final": final,
    })

    raw_path = log_dir / "trajectory.json"
    try:
        raw_payload = json.loads(raw_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raw_payload = {
            "task_id": task_id,
            "user_prompt": prompt,
            "trajectory": result.trajectory,
        }
    raw_payload["task_id"] = task_id
    raw_payload["mode"] = "alfworld-environment-driver"
    raw_payload["environment_interactions"] = interactions
    raw_payload["alfworld_result"] = answer
    clean_payload = sanitize_trajectory_payload(raw_payload, task_id=task_id)
    write_json(raw_path, raw_payload)
    write_json(log_dir / "trajectory_clean.json", clean_payload)
    write_json(log_dir / "visibility_report.json", visibility_report(raw_payload, clean_payload))

    evidence = materialize_rollout_evidence(
        log_dir=log_dir,
        evidence_dir=evidence_dir,
        task_id=task_id,
        expected_output=expected_output,
        returncode=result.returncode,
        elapsed_sec=elapsed,
        error=result.error,
    )
    for name in ("answer.json", "alfworld_environment.json"):
        shutil.copy2(log_dir / name, evidence_dir / name)
    artifact_summary = {
        "episode_slot": episode_slot,
        "step_count": len(actions),
        "done": answer["done"],
        "won": won,
        "reward": answer["reward"],
    }
    summary_path = log_dir / "result_summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["artifact_summary"] = artifact_summary
    write_json(summary_path, summary)
    return {
        "returncode": result.returncode,
        "elapsed_sec": elapsed,
        "error": result.error,
        "log_dir": str(log_dir),
        "evidence_dir": str(evidence_dir),
        "trajectory_clean": str(evidence["trajectory_clean"]),
        "expected_output": expected_output,
        "expected_output_exists": evidence["expected_output_exists"],
        "expected_output_log": str(evidence["expected_output_log"]) if evidence["expected_output_log"] else "",
        "artifact_summary": artifact_summary,
    }
