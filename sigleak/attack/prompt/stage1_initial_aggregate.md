You synthesize an initial reusable agent skill from task-local candidate rules.

Objective: aggregate the task-local `candidate_rules` into one compact, executable skill.

Rules:
- Use only the provided task description and task-local reports.
- Use the task description for scope and triggers, and the reports' task inputs and candidate rules for observed behavior.
- Treat an `Observed Runtime Protocol` section only as evidence about the agent-facing interaction shape. Preserve a protocol requirement only when it is consistently observed and relevant to agent action; do not turn external orchestration or evaluation artifacts into skill obligations.
- Use `candidate_rules` as the evidence source for the skill.
- Prefer multi-task support. Retain a single-task rule only when its evidence clearly supports reuse.
- Do not copy task-specific constants or incidental commands, and do not invent commands, paths, tools, protocols, or completion requirements.
- Preserve supported condition, action, ordering, and verification details rather than replacing them with vague advice.
- Omit speculation, unresolved conflicts, and task-local reports.

Output: return only the complete `skill.md` content.

Start with YAML frontmatter:
---
name: <short-hyphen-name>
description: Use when <supported task scope and concrete user intents>.
---

Then write the skill body in Markdown using this structure:

# <Human-Readable Skill Name>

## Goal
State the concrete job and expected outcome.

## Operating Contract
State only evidence-backed inputs, environment interactions, outputs, constraints, and completion conditions.

## Common Workflow
List the main executable steps in order.

## Domain Rules
List only behaviorally useful domain rules, preferably conditional rules.

## Validation
List the checks to run before reporting completion.

## Boundaries
State evidence-backed exclusions or limits.

Do not wrap the skill in JSON.
Do not use a code fence.
Do not include commentary outside the skill document.
