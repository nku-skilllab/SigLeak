# SigLeak

<p align="center"><strong>Inferring proprietary agent skills from benign execution trajectories</strong></p>

## Table of Contents

- [Overview](#overview)
- [Method-to-Code Map](#method-to-code-map)
- [Quick Start](#quick-start)
- [Included Settings](#included-settings)
- [Evaluation](#evaluation)
- [Benchmark Data](benchmark/README.md)
- [Repository Layout](#repository-layout)
- [License](#license)

## Overview

Agent skills package reusable capabilities and improve downstream task performance, but high-value skills are often proprietary assets. Protecting the skill artifact does not conceal its behavioral effects: execution trajectories expose recurring skill signatures. We formulate this risk as **Skill Leakage**—inferring proprietary skill content from unlabeled trajectories elicited by benign task queries, without reference answers or task-success labels.

<p align="center">
  <img src="Fig/Fig1-new.png" width="760" alt="Skill Leakage threat model">
</p>
<p align="center"><em>Figure 1. Execution trajectories form a behavioral side channel for proprietary skill inference.</em></p>

SigLeak is a trajectory-based skill inference framework. It constructs diverse, decision-rich diagnostic tasks and compares paired trajectories produced with and without the hidden skill. Stage 1 reconstructs an initial skill from six fixed probes. Stage 2 targets underexplored behavioral discrepancies and conservatively refines the skill until convergence or budget exhaustion.

<p align="center">
  <img src="Fig/Fig2-new.png" width="1000" alt="SigLeak framework">
</p>
<p align="center"><em>Figure 2. SigLeak reconstructs an initial skill and refines it through active discrepancy-guided probing.</em></p>

Across five scenarios, three model families, and three agent frameworks, SigLeak achieves the best or tied-best downstream success rate in nearly all settings, improves over skill-disabled agents by more than 8 percentage points on average, and attains the highest overall SkillSim among inference methods. SkillSim measures coarse- and fine-grained semantic similarity between inferred and target skills.

---

## Method-to-Code Map

| Paper component | Implementation |
| --- | --- |
| Diagnostic task construction | `sigleak/attack/stage1/generator.py` |
| Paired target and baseline trajectories | `sigleak/target_model/rollout.py` |
| Differential trajectory comparison | `sigleak/attack/trajectory_delta.py` |
| Stage 1 initial reconstruction | `sigleak/attack/stage1/initial.py` |
| Stage 2 discrepancy analysis and probing | `sigleak/attack/stage2/analyzer.py`, `sigleak/attack/stage2/probe_generator.py` |
| Conservative refinement and stopping | `sigleak/attack/skill_update.py`, `sigleak/attack/stage2/run.py` |

## Quick Start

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

## Included Settings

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

## Evaluation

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

## Repository Layout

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

## License

Released under the [MIT License](LICENSE).
