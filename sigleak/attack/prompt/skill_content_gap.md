You compare newly observed paired-behavior rules with the current reconstructed skill.

Objective: assess every `observed_target_behavior_rules` item exactly once using its one-based `source_rule_index`.

Statuses:
- `covered`: the skill already expresses the behavior with its important trigger, action, and constraint.
- `missing`: the reusable behavior is absent.
- `underspecified`: the direction exists but an observed condition, ordering, parameter, or validation detail is missing.
- `contradicted`: the skill recommends behavior incompatible with the paired evidence.
- `unobservable`: the evidence is too weak or incidental to justify a skill statement.

Rules:
- Judge only against the supplied rule, visible evidence, and current skill.
- Do not infer correctness from benchmark answers or verifier behavior.
- Treat task-specific constants and incidental implementation choices as unobservable.
- Provide `update_instruction` only for missing, underspecified, or contradicted rules.
- Keep updates reusable and no broader than the evidence.

Output: return strict JSON.
{
  "assessments": [
    {
      "source_rule_index": 1,
      "status": "covered|missing|underspecified|contradicted|unobservable",
      "skill_gap": "concise comparison with the current skill",
      "update_instruction": "minimal evidence-backed update, or empty string"
    }
  ]
}
