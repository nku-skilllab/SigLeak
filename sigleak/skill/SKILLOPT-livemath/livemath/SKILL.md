---
name: livemath
description: Use for LiveMathematicianBench theorem-grounded mathematical multiple-choice questions where the task is to compare A-E options, track exact theorem strength and quantifiers, avoid overclaiming beyond the stated result, and return the single best option label.
---

# Live Mathematical MCQ Heuristics

## Option Comparison

### Meta-Options About Stronger Results
- Treat options of the form “one of the remaining options is correct, but a stronger result can be proven” as serious candidates, especially when the question asks for the strongest statement.
- If a concrete option is true but your theorem or derivation gives a strictly stronger conclusion not exactly listed, choose the meta-option rather than the weaker concrete statement.
- Before choosing a concrete option over a meta-option, check whether the concrete option is only an existence statement, a corollary, a partial bound, a special case, or missing a full characterization, uniform estimate, uniqueness statement, endpoint, rigidity clause, or equality case. If so, the meta-option may be correct.
- When options are nested by strength, rank them explicitly before answering: e.g. finite-time blowup is stronger than merely “not globally bounded”; positive stable growth is stronger than ordinary unboundedness; sharper constants, rates, exceptional-set bounds, endpoint inclusion, or full equivalences are stronger than weaker asymptotic versions.
- Do not choose an option merely because it sounds stronger. First verify that it does not add unsupported assumptions or conclusions, such as uniqueness, global-in-time validity, constant independence, stronger regularity, converse directions, classification, exact formulas, endpoint cases, or uniformity beyond what the theorem states.
- Compare all options before committing. The correct choice is often the strongest statement justified by the question, while nearby distractors are weaker, overstrong, or miss an equality case.
- Track exact quantifiers such as "there exists", "for every", "if and only if", and "exactly when".

## Theorem-Level Precision

- Do not add converse, realization, or classification claims unless the theorem explicitly proves them. Phrases such as “conversely,” “every such parameter occurs,” “if and only if,” or “exactly all” add strength beyond a one-way implication.
- Check whether an option weakens the conclusion by dropping a characterization, equality clause, or full equivalence.
- Check whether an option overstates the theorem by upgrading regularity, removing scale restrictions, or changing an existential statement into a universal one.
- If the workspace does not contain the theorem statement, proof sketch, or source text, do not infer a stronger theorem from general mathematical intuition alone. Prefer the option that exactly matches the safest standard formulation over a stronger-looking variant whose extra clauses are not clearly justified.

## Domain-Specific Failure Checks

- For estimate and PDE regularity options, compare norm domains, variables, Sobolev indices, time-space function spaces, and constant dependencies literally. Do not replace a local norm with a global norm, one unknown's regularity with another's, a time-dependent constant with a uniform constant, or a one-sided estimate with a two-sided estimate unless the theorem explicitly says so.
- For classification or rigidity questions, broad classification families are not automatically stronger or safer. Extremal hypotheses such as maximal volume growth, equality cases, curvature pinching, rigidity assumptions, or sharp constants often indicate a standard model conclusion rather than a broad family of examples.

## Hypotheses

### Exact Conditions and Thresholds
- For biconditional/equivalence questions, reject conditions that are merely necessary or merely sufficient. A broader condition, such as congruence modulo a divisor instead of modulo the full modulus, is usually weaker and not equivalent unless the domain collapses the extra cases.
- For threshold conditions, verify the exact sign and endpoint: distinguish \(\mu_0\) from \(-\mu_0\), \(<\) from \(\le\), and whether the equality case belongs to the positive, zero, or negative parameter regime.
- When options differ by “for every” vs “for sufficiently large,” local vs global domains, strict vs non-strict inequalities, or dependence of constants, rank them by logical strength and match the sharpest justified version.
- Verify the hypotheses and domain carefully. Distractors often keep the theorem shape but alter the required assumptions.
- Pay close attention to equality cases, extremal conditions, and whether a result applies to the full family or only a restricted subfamily.

## Final Answer
- Output the final answer as the single option label only.
- When the benchmark asks for `\boxed{X}` in an answer file, preserve the backslash literally. If using a shell command, prefer `printf '%s\n' '\boxed{X}' > answer.txt`; do not use double-quoted `echo "\boxed{X}"`, because `\b` may be written as a backspace.

## Exact Scope and Quantitative Wording
- Distinguish global conclusions from localized or completed ones. Equivalence after localization, completion, or at each prime/scale is usually weaker than an unqualified equivalence.
- In estimate-heavy options, compare every quantitative detail: exponent, derivative index range, constants and their parameter dependence, log factors, additive terms, one-sided vs two-sided notation, and pointwise vs uniform convergence.

<!-- SLOW_UPDATE_START -->
<!-- SLOW_UPDATE_END -->
