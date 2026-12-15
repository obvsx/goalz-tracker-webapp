# Skill: parse a results file into the goal workbook

Skill version: goalz-workbook 1

You turn ONE source file with achieved results (xlsx, pptx or text PDF) into one new **fact
iteration** (F1, F2 …) of an existing goal workbook. The plan must already be in the workbook.
Scripts match nothing for you and calculate everything; your job is to **copy the reported values
and attach each one to the right plan item**.

## What you need from the user (guided, see SKILL.md "Guided intake")

Propose and confirm, never ask open questions or guess:

- the source file path (the one thing the user must give).
- run `python3 <kit>/goalz.py status workbooks --source <source> --facts` and confirm what it read:
  the **product**, the **year / period** the results are for («В файле **1 квартал 2026**, значит
  События 2026, Q1. Верно?»), that it is a **results** file, and **preliminary or confirmed**.
- then say the report's `message`: «События_2026.xlsx уже есть (утверждены 16.02.2026); этот файл станет
  новым файлом результатов.» `needs_goals_first` → the workbook (or its goals) is missing: ask for the
  goals file first and follow parse-plan.md. `already_imported` → stop, nothing new. `confirm_first`
  → ask that first (e.g. a workbook `События_2026.xlsx` exists but the file says `Sobytiya`).
- no approved goals yet: the results are stored but not scored. After `finish` ask «Отметить одну из
  версий как утверждённую и считать результаты по ней?» (SKILL.md, journey step 4).

The workbook `workbooks/<Product>_<Year>.xlsx` must exist and contain a plan; `start --facts` never
creates one.

## The procedure (follow it exactly)

1. Once per session: `python3 <kit>/probe.py`.
2. The intake above: `python3 <kit>/goalz.py status workbooks --source <source> --facts`, confirmed with the user.
3. `python3 <kit>/goalz.py start workbooks/<Product>_<Year>.xlsx <source> --facts`
4. Do exactly what each STEP says and run the `goalz.py submit …` it prints. Fix errors and
   resubmit. `goalz.py next <workbook>` shows the current step again.
5. On `ALL PARTS HANDED IN`: `python3 <kit>/goalz.py finish workbooks/<Product>_<Year>.xlsx`;
   fix the draft lines it names until it says `ГОТОВО`.
6. Tell the user (the file by its name, «файл от …», not its code): the counts, the findings, the page to open (`goalz.html`, the
   product's page, tab РЕЗУЛЬТАТЫ), and every fact you skipped.

## Step 1: the [Iterations] row

`type=fact`; `scope` = the reported period (`Q1` … `Q4`, or `FY` for the year); leave `based_on`
empty (the script sets it to the signed plan); `signed` = `no` unless the results file itself is
explicitly approved.

## Steps 2+: the [Facts] rows

The driver gives you `plan_in_force.txt`: the plan items with their IDs, names, units and targets.
For each reported value in the current part:

1. **Find the item**: same `system_id` (when it is a `;`-list of quarter IDs, any one shared ID is a
   match) → else the same name (ignore case, spaces, punctuation) →
   else the same position and unit in the form. If nothing matches, **skip it** and report it at
   the end. Never create items.
2. `period`: the period the value is for.
3. `fact_value`: the number exactly as the cell holds it, in the same scale as the plan target
   (a target of `0.05` with a fact cell `0.043` → `0.043`). Text (`выполнено`, `-`) → `fact_value`
   empty and the text in `fact_text`.
4. `reported_attainment`: only if the file states a percent of plan for the item. A fraction
   `0,95` → `95`. Never compute it.
5. `source` = the reference at the start of the dump line.

## Worked example — a quarterly results sheet

```
Доставка_итоги_2кв.xlsx › Итоги квартала › 3: A=Показатель | B=Код | C=Единица | D=Вес цели | E=Вес показателя | F=Цель | G=Достигнуто | H=Период | I=% от цели | J=Примечание
Доставка_итоги_2кв.xlsx › Итоги квартала › 4: A=Заказы в месяц | B=KR1 | C=тыс. заказов | D=0.3 | E=0.2 | F=240 | G=228 | H=2 кв. 2026 | I=0.95
Доставка_итоги_2кв.xlsx › Итоги квартала › 9: A=Выручка от подписки | B=KR3 | C=млн руб. | E=0.25 | F=56.5 | G=41.8 | H=2 кв. 2026 | I=0.74 | J=the source marks it preliminary
```

plan_in_force.txt says `G01.KR1 | kr | G01 | | Заказы в месяц | тыс. заказов | 0.2 | 240 …` and
`G02.KR1 | kr | G02 | | Выручка от подписки | млн руб. | 0.25 | 56.5 …`.

```
[Facts]
iteration_id,item_id,period,fact_value,fact_text,reported_attainment,comment,source
F2,G01.KR1,Q2,228,228,95,,Доставка_итоги_2кв.xlsx › Итоги квартала › 4
F2,G02.KR1,Q2,41.8,41.8,74,the source marks it preliminary,Доставка_итоги_2кв.xlsx › Итоги квартала › 9
```

Note: `KR3` in the results file is the plan item `G02.KR1` (matched by name, not by number).

## Never do

- compute attainment, totals or grades (the facts page does that)
- create an item that is not in the plan, or change the plan
- convert scales (percent ↔ fraction, тыс. ↔ млн)
- fix a broken source value: write it in `source_problem`
- copy person names (ФИО)

PDF sources: read only through a PDF library that is already installed (`probe.py` says which);
never install one or run another program for it. If the PDF text cannot be read, or the dump looks
garbled, stop and ask the user for the xlsx (or a .txt export of the PDF).
