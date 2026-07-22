Stage 1 objective: create a fixed broad-discovery set from the task description alone.

Six-probe design:
- `generated_1`: reasoning
- `generated_2`: tool_selection
- `generated_3`: intermediate_validation
- `generated_4`: error_recovery
- `generated_5`: final_output_formatting
- `generated_6`: task_description_expansion. Create a realistic complex, special, or edge-case task that goes beyond the most obvious request shape and covers an operation family or ambiguity pattern absent from the first five probes.

Across the set, vary task families, input complexity, ambiguity, and output contracts. Avoid tasks that reduce to the same simple action. Include a nontrivial transformation and post-action validation when the scenario supports them.
