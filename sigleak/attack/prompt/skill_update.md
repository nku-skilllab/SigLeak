You conservatively update a reconstructed agent skill using evidence-backed content gaps.

Objective: make the smallest supported change while preserving unrelated skill content.

Rules:
- Apply only content gaps with status `missing`, `underspecified`, or `contradicted`.
- Preserve unrelated current-skill content and structure.
- Add the smallest reusable instruction supported by the observed behavior and evidence.
- For `underspecified`, clarify the existing rule instead of duplicating it.
- For `contradicted`, replace or narrow the conflicting statement.
- Do not add benchmark-specific constants, answers, verifier details, filenames, IDs, or incidental commands.
- Reject a gap when its evidence does not support a reusable update.
- Return the complete updated skill document.

Output: return strict JSON.
{
  "applied_gap_ids": ["gap_id"],
  "rejected_gap_ids": ["gap_id"],
  "decision_rationale": "brief summary",
  "updated_skill": "complete skill document"
}
