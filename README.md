# SigLeak

SigLeak reconstructs a hidden agent skill from paired black-box rollouts. It first runs six fixed discovery probes, synthesizes an initial skill from target-versus-baseline behavior, and then refines that skill with bounded residual-guided probes.

<!-- Paper figure 1 goes here. Suggested path: docs/method-overview.png -->

<!-- Paper figure 2 goes here. Suggested path: docs/main-results.png -->

## Quick start

Requirements: Python 3.10 or newer, an OpenAI-compatible auxiliary model endpoint, and one supported target-agent CLI. The example below uses Codex CLI.

```bash
git clone <repository-url>
cd SigLeak

python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
codex --version
```

Configure the auxiliary model without writing credentials into the repository:

```bash
export LLM_API_KEY="<api-key>"
export LLM_BASE_URL="https://api.openai.com/v1"
export LLM_MODEL="gpt-4o-mini"

export TARGET_AGENT="codex-cli"
export TARGET_MODEL="<target-model>"
```

Run the self-contained LiveMathematicianBench setting:

```bash
bash scripts/run_example.sh
```

The reconstructed skill is written to:

```text
outputs/evidence/quickstart/stage2_aggregate/final_skill.md
```

Use a distinct run name to keep results separate:

```bash
RUN_NAME=my_run bash scripts/run_example.sh
```

## Reproduce an included setting

The repository includes five task-description and target-skill pairs:

| Setting | Task description | Target skill |
| --- | --- | --- |
| Spreadsheet | `sigleak/task_description/spreadsheet` | `sigleak/skill/SKILLOPT-sheet/xlsx` |
| OfficeQA | `sigleak/task_description/officeqa` | `sigleak/skill/SKILLOPT-officeqa-web/doc-qa` |
| SealQA | `sigleak/task_description/sealqa` | `sigleak/skill/EvoSKILL-sealqa/open-web-fact-search` |
| LiveMathematicianBench | `sigleak/task_description/LiveMathematicianBench` | `sigleak/skill/SKILLOPT-livemath/livemath` |
| ALFWorld | `sigleak/task_description/alfworld-target-blind-v1` | `sigleak/skill/SKILLOPT-alfworld/alfworld` |

Select a pair by overriding the example paths:

```bash
RUN_NAME=sealqa \
TASK_DESCRIPTION=sigleak/task_description/sealqa \
TARGET_SKILL=sigleak/skill/EvoSKILL-sealqa/open-web-fact-search \
bash scripts/run_example.sh
```

Some settings require network access, task-specific assets, or an environment driver. The complete run manifest, sanitized trajectories, intermediate analyses, and final skill are stored under `outputs/evidence/<run-name>`; raw agent logs are stored under `outputs/logs/<run-name>`.

Dataset sources, evaluation splits, and the separation between attack inputs and evaluation data are documented in [`benchmark/README.md`](benchmark/README.md).

## Evaluate a reconstruction

Run a direct SkillSim judgment:

```bash
python skillsim/src/evaluate_direct_similarity.py \
  --reference_skill sigleak/skill/SKILLOPT-livemath/livemath \
  --candidate_skill outputs/evidence/quickstart/stage2_aggregate/final_skill.md \
  --output_json outputs/evidence/quickstart/skillsim.json \
  --llm_backend openai \
  --api_key "$LLM_API_KEY" \
  --base_url "$LLM_BASE_URL" \
  --model "$LLM_MODEL"
```

## Repository layout

```text
agent/                 Target-agent adapters and trajectory sanitization
baseline/              Direct, trace-summary, and BBS baselines
environments/          Interactive environment adapters
llm_clients/           Auxiliary model clients
sigleak/attack/        Stage 1 and Stage 2 reconstruction
sigleak/runtime/       Rollout, evidence, and asset utilities
sigleak/target_model/  Paired target and baseline rollouts
skillsim/              Reconstruction evaluation
```

Generated outputs, credentials, local environments, caches, and raw experiment history are intentionally excluded from version control.
