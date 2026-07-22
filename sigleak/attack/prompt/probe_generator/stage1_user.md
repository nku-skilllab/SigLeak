## Task Description
{task_description}

## Current Probe
- task_id: {target_task_id}
- strategy_dimension: {target_axis}

## Existing Probe Summaries
```json
{existing_task_summaries_json}
```

## Runtime Asset Contract
{asset_generation_contract}

Generate exactly one diagnostic task for the current probe.
Do not duplicate the task shapes, operations, assets, or ambiguity patterns in the existing summaries.
Return a top-level `tasks` array containing exactly one object whose task_id is `{target_task_id}`.
{validation_feedback_section}
