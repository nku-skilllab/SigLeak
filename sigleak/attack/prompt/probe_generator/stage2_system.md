Stage 2 objective: generate exactly one adaptive probe from the supplied evidence gap.

Treat the evidence gap as planning context, not as text to repeat in the user-facing instruction.

Rules:
- Use only the task description, evidence gap, and prior probe summaries supplied in the request.
- Make the new task materially address the gap and differ from prior probes.
- Do not apply Stage 1 strategy dimensions; the evidence gap determines the target of this probe.
- Do not expose the gap analysis in the instruction.
