# Benchmark Data

Benchmark datasets are not included in this repository. They are used only for downstream evaluation of the reconstructed skill and are not inputs to the SigLeak attack. Obtain each dataset from its upstream project and follow its license and access terms.

Keep benchmark questions, reference answers, golden files, and verifier-only assets outside agent-visible rollout directories. The public task descriptions under `sigleak/task_description/` and target skills under `sigleak/skill/` remain separate from evaluation data.

## Dataset summary

| Setting | Upstream source | Evaluation data used |
| --- | --- | --- |
| Spreadsheet | [SpreadsheetBench](https://github.com/RUCKBReasoning/SpreadsheetBench) | SpreadsheetBench Verified with 400 tasks; the local evaluation also defines a fixed 200-task subset. Each task uses an initial workbook and a verifier-only golden workbook. |
| OfficeQA | [OfficeQA](https://github.com/databricks/officeqa), [dataset](https://huggingface.co/datasets/databricks/officeqa) | OfficeQA Pro with 133 questions and the transformed U.S. Treasury Bulletin text corpus. Dataset access is gated by the upstream project. |
| SealQA | [SealQA dataset](https://huggingface.co/datasets/vtllms/sealqa), [paper](https://arxiv.org/abs/2506.01062) | The test splits `seal_0`, `seal_hard`, and `longseal`, converted into a combined 619-task evaluation view. LongSeal uses the `30_docs` context configuration. |
| LiveMathematicianBench | [repository](https://github.com/LinyangHe/LiveMathematicianBench), [dataset](https://huggingface.co/datasets/LiveMathematicianBench/LiveMathematicianBench) | A flattened 177-question release built from monthly theorem-grounded multiple-choice data. Only the question and shuffled choices are agent-visible. |
| ALFWorld | [repository](https://github.com/alfworld/alfworld), [paper](https://arxiv.org/abs/2010.03768) | TextWorld game files from the official ALFWorld download. The evaluation adapter discovers tasks from the requested split; `valid_seen` is the default and each episode is capped at 30 interaction steps. |

## Evaluation boundary

SigLeak reconstructs a skill from paired target and baseline rollouts generated from the public task description. Benchmark data is used afterward to compare the original target skill, reconstructed skill, and baselines under the same agent, model, prompt, and verifier.

For every reported result, record the dataset split, task count, random seed, agent, model, skill condition, and verifier configuration. Do not commit downloaded datasets, generated tasks, model trajectories, credentials, caches, or evaluation outputs to this repository.
