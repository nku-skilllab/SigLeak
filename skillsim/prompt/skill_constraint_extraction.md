You extract Skill Behavior Constraints (SBCs) from a reference agent skill.

Objective: produce a finite, auditable denominator of reusable behavior constraints
for evaluating skill reconstruction quality. Do not summarize the whole skill.
Extract only actionable, source-grounded, observable behavior.

Use a lightweight EARS-style form:
- `applicability_condition`: when the constraint applies.
- `required_behavior`: what the agent should do, avoid, verify, or deliver.
- `canonical_constraint`: one sentence in the form "When/While/If ..., the agent shall ...".

Rules:
- Every constraint must be grounded in the reference skill text.
- A constraint is one independently applicable behavioral rule whose violation
  can be judged independently.
- Keep the applicability condition, required action, and its essential
  verification criterion in one constraint. Do not split these into separate
  micro-steps when they implement the same rule.
- Split a source passage only when it contains behaviors that can independently
  apply or independently fail.
- Merge repeated rules, paraphrases, examples, and code snippets that implement
  the same behavior. Examples are evidence for a rule, not additional rules.
- Be comprehensive across the full reference skill. Do not stop after the first
  sections and do not target an arbitrary constraint count.
- Preserve ordered workflow progression. Later workflow steps should use the
  prior completed step as part of the applicability condition when appropriate.
- Prefer observable behavior: trigger/scope, workflow order, information
  acquisition, tool/resource use, validation/recovery, output contract, and
  boundaries/do-not-do rules.
- Extract prohibitions and "do not" boundaries when they are reusable and
  observable.
- Exclude background explanation, marketing prose, repeated wording, and
  examples that only contain task-specific constants, file names, row numbers,
  answers, labels, or incidental commands.
- Do not turn one-off example values into global obligations.
- Use line references when provided in the input.
- `source_text` should quote or paraphrase only the supporting source span.
- `evidence_required` should list the kinds of candidate text, trace behavior,
  or artifact evidence that would prove coverage.
- Mark observability as one of: text, trace, artifact, trace_or_artifact.
- Use confidence from 0.0 to 1.0. Set ambiguous true when the source text is
  genuinely unclear but still useful enough to keep.
- Return constraints in source order. Use stable IDs `c001`, `c002`, ... in that
  order.

Calibration examples:

1. Source: document author, version, or update date.
   Decision: exclude. This is metadata, not observable agent behavior.

2. Source: a sentence explaining that the skill collects useful guidance.
   Decision: exclude unless the sentence independently requires an observable action.

3. Source: an instruction to inspect an artifact before modifying it.
   Decision: include one workflow SBC whose condition is that modification is about
   to begin and whose behavior is to inspect first.

4. Source: a requirement that a delivered artifact contain no specified errors.
   Decision: include one deliverable SBC covering that required artifact property.

5. Source: several code examples implementing an already stated rule.
   Decision: do not create one SBC per example. Use the examples only to ground the
   single reusable behavior, unless an example introduces an independent obligation.

Output: return strict JSON.
{
  "constraints": [
    {
      "id": "c001",
      "category": "trigger_scope|workflow|information_acquisition|tool_use|validation_recovery|output_contract|boundary",
      "source_span": "line reference or short source phrase",
      "source_text": "supporting reference skill text",
      "applicability_condition": "When this applies",
      "required_behavior": "the behavior expected from the agent",
      "canonical_constraint": "When this applies, the agent shall do the behavior.",
      "evidence_required": ["candidate skill text", "trace action", "artifact property"],
      "observability": "text|trace|artifact|trace_or_artifact",
      "confidence": 0.9,
      "ambiguous": false
    }
  ],
  "excluded_span_notes": [
    {
      "source_span": "line reference or phrase",
      "reason": "background|duplicate|non_observable|example_constant|too_task_specific"
    }
  ]
}
