---
name: structure-preserving-spreadsheet-edits
description: Make workbook edits by inferring real table structure, preserving formulas/layout, and auditing the saved XLSX against the input.
---

# Structure-Preserving Spreadsheet Edits

## Overview
For spreadsheet manipulation tasks, do not treat visible rectangular regions, formula-filled rows, or copied summary formulas as sufficient proof of the editable area. First infer the real table boundaries from workbook structure, then reuse that same inferred model for counting, editing, and validation.

## High-Confidence Workflow

### 1. Inspect Before Editing
- Inspect workbook sheets, headers, merged ranges, populated regions, formulas, styles, and cached/displayed values before choosing the target range.
- For repeated table layouts, infer the editable grid from stable structural markers such as header labels, record identifier columns, numeric/date headers, and real displayed names or IDs.
- When rows contain formulas, check both formula view and cached-value view before deciding whether a row is a real record. Exclude formula-only summary rows, blank placeholder rows, and trailing copied formulas unless displayed record identifiers show they are real data rows.
- When adding a calculated/list output to an existing table, distinguish editable record rows from the formula/template span that must receive the new output. Do not stop filling solely because later rows have blank cached display values if the table's formula, style, border, or template pattern shows they belong to the requested output range.
- If a sheet references another sheet for names or row structure, inspect the referenced/source structure as part of boundary discovery.

### 2. Edit Narrowly
- Reuse the same inferred range for pre-change counting, the actual edit, and post-change auditing.
- Apply changes only to cells that match the requested scope and expected existing values.
- Avoid shifting populated workbook regions unless insertion is clearly required. If the request is satisfied by an existing blank adjacent area, prefer using it over inserting columns or rows.
- When writing formulas whose results will be calculated by spreadsheet software, set workbook recalculation-on-open settings when local formula calculation is unavailable.
- If verification shows that a low-level or bulk edit matched the wrong cells, discard that output, regenerate from the original workbook, and retry with stricter structural matching instead of patching over the mistaken file.

### 3. Verify The Saved Workbook
- Reopen the saved workbook after writing it. Use formula view to confirm formulas are preserved or added as intended, and cached-value view when visible displayed values matter.
- Compare the output workbook against the input workbook, not just the edited range.
- Report or assert the exact changed cells and confirm there are no unexpected changes outside the intended target set.
- For preservation-sensitive edits, compare existing formulas between input and output while excluding only intentionally added or modified cells.
- Check structure-sensitive properties such as sheet dimensions, merged ranges, row/column counts, styled-cell counts, and formula counts when the task risks layout or formula damage.
- Confirm no expected edits are missing and no old target values remain inside the inferred editable range.
- For calculated/list outputs, verify every inferred target row has the expected persisted workbook state: literal computed results when the deliverable is checked by values, or live formulas only when the task explicitly requires formulas or spreadsheet-side recalculation.

## Lower-Confidence Heuristics
- Existing blank columns near a requested summary location may be preferable to inserting a new column, but placement intent must be interpreted from the workbook layout and user request.
- The exact structural signals for real employee or attendance rows vary by workbook; merged name blocks, source-sheet references, displayed identifiers, and trailing row inspection are reusable tactics, not fixed row rules.
- Additional workbook features such as charts, pivot tables, macros, comments, external links, or protected sheets may require broader preservation checks than the core workflow lists.
