# Skill: capture review issues into the goal workbook

Skill version: goalz-workbook 1

The user pastes review notes about a version of the goals (a plan iteration). You turn them into
`[Issues]` rows. Later, when the next version arrives, `parse-plan` checks each open issue.

## Procedure

1. `python3 <kit>/goalz.py status workbooks/<Product>_<Year>.xlsx` → note `next issue` (e.g. `I03`)
   and the latest plan iteration (e.g. `P2`): issues are raised about it unless the user says otherwise.
2. `python3 <kit>/dump.py --workbook workbooks/<Product>_<Year>.xlsx` → the items with their IDs, to
   point each issue at the right `item_id`.
3. Split the notes into separate issues: one problem per row. Do not merge, do not invent, do
   not drop any. Keep the user's words in `text` (shorten only obvious filler).
4. Write the CSV (only an `[Issues]` section) and run
   `python3 <kit>/append.py workbooks/<Product>_<Year>.xlsx issues.csv`. Fix reported errors and rerun.
5. Run `python3 <kit>/goalz.py refresh workbooks/<Product>_<Year>.xlsx` so the pages show the new issues.
   Tell the user the issue ids you added and the page paths it prints.

## Columns

```
[Issues]
issue_id,raised_in,scope,category,text,raised_by
```

- `issue_id`: `I03`, `I04` … starting from `next issue`.
- `raised_in`: the plan iteration the notes are about.
- `scope`: `set` (about the whole goal set), an item id (`G03.KR2`), or `item › period › field`
  (`G03.KR2 › FY › target_value`) when the note is about one value.
- `category`: `kr_set` (a KR is missing or extra) · `wording` · `ambition` (target too low/high) ·
  `methodology` · `consistency` (two places disagree) · `weight` · `other`.
- `raised_by`: `me` for the user's notes; `llm` only for a model suggestion the user explicitly kept.

## Example

Notes: "The orders target is too low, want at least 260. Courier rating still has no target or
method. Too many KPIs overall."

```
[Issues]
issue_id,raised_in,scope,category,text,raised_by
I01,P1,G01.KR1 › FY › target_value,ambition,"The orders target is too low, want at least 260",me
I02,P1,G03.KR1,methodology,Courier rating still has no target or method,me
I03,P1,set,kr_set,Too many KPIs overall,me
```
