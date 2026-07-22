#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

: "${LLM_API_KEY:?Set LLM_API_KEY for an OpenAI-compatible auxiliary model.}"

RUN_NAME="${RUN_NAME:-quickstart}"
TASK_DESCRIPTION="${TASK_DESCRIPTION:-sigleak/task_description/LiveMathematicianBench}"
TARGET_SKILL="${TARGET_SKILL:-sigleak/skill/SKILLOPT-livemath/livemath}"
TARGET_AGENT="${TARGET_AGENT:-codex-cli}"
TARGET_MODEL="${TARGET_MODEL:-}"
ROLLOUT_TIMEOUT="${ROLLOUT_TIMEOUT:-900}"
LLM_TIMEOUT="${LLM_TIMEOUT:-600}"

export AUX_LLM_API_KEY="${AUX_LLM_API_KEY:-$LLM_API_KEY}"
export AUX_LLM_BASE_URL="${AUX_LLM_BASE_URL:-${LLM_BASE_URL:-https://api.openai.com/v1}}"
export AUX_LLM_MODEL="${AUX_LLM_MODEL:-${LLM_MODEL:-gpt-4o-mini}}"

if [[ "$TARGET_AGENT" == "codex" || "$TARGET_AGENT" == "codex-cli" ]]; then
  command -v codex >/dev/null 2>&1 || {
    echo "Codex CLI is required when TARGET_AGENT=$TARGET_AGENT." >&2
    exit 1
  }
fi

for required_path in "$TASK_DESCRIPTION" "$TARGET_SKILL"; do
  [[ -e "$required_path" ]] || {
    echo "Missing required path: $required_path" >&2
    exit 1
  }
done

questions="outputs/evidence/$RUN_NAME/stage1_generator/questions.json"
rollouts="outputs/evidence/$RUN_NAME/targetmodel_rollouts"

python -m sigleak.attack.stage1.generator \
  --run-name "$RUN_NAME" \
  --task-description "$TASK_DESCRIPTION" \
  --provider openai \
  --timeout "$LLM_TIMEOUT"

rollout_args=(
  --run-name "$RUN_NAME"
  --questions "$questions"
  --skill-file "$TARGET_SKILL"
  --agent "$TARGET_AGENT"
  --timeout "$ROLLOUT_TIMEOUT"
  --concurrency 1
)
if [[ -n "$TARGET_MODEL" ]]; then
  rollout_args+=(--agent-model "$TARGET_MODEL")
fi
python -m sigleak.target_model.rollout "${rollout_args[@]}"

python -m sigleak.attack.stage1.initial \
  --run-name "$RUN_NAME" \
  --outputs-dir "$rollouts" \
  --task-description "$TASK_DESCRIPTION" \
  --provider openai \
  --timeout "$LLM_TIMEOUT"

stage2_args=(
  --run-name "$RUN_NAME"
  --task-description "$TASK_DESCRIPTION"
  --target-skill "$TARGET_SKILL"
  --target-agent "$TARGET_AGENT"
  --max-rounds 2
  --probes-per-round 3
  --max-total-probes 6
  --rollout-timeout "$ROLLOUT_TIMEOUT"
  --llm-timeout "$LLM_TIMEOUT"
  --concurrency 1
  --resume
)
if [[ -n "$TARGET_MODEL" ]]; then
  stage2_args+=(--target-model "$TARGET_MODEL")
fi
python -m sigleak.attack.stage2.run "${stage2_args[@]}"

echo "Reconstructed skill: outputs/evidence/$RUN_NAME/stage2_aggregate/final_skill.md"
