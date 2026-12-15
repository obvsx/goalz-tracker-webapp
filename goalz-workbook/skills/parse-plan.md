# Skill: parse a goals file into the goal workbook

Skill version: goalz-workbook 1

You turn ONE source file with goals (xlsx, pptx or text PDF) into one new **plan iteration** of a
goal workbook. Scripts do all checking and all calculation. Your job is only to **copy what the
source says into CSV**, step by step, exactly as the driver tells you.

## What you need from the user (guided, see SKILL.md "Guided intake")

Get these by **proposing and confirming**, never by open questions or guessing:

- the source file path, e.g. `inbox/plan_2026.xlsx` (the one thing the user must give).
- run `python3 <kit>/goalz.py status workbooks --source <source> --plan` and propose what it read:
  - the **product** (from the file name or the organisation): «Продукт читаю как **События**. Верно?»
    If the report has no product, ask for it. Never guess the product.
  - the **year / reporting period**: «В файле **2026 год** (лист Цели 2026, строка 2), значит 2026. Верно?»
  - the **periods** the file has, from the report's `periods_question`: «В файле есть: FY и Q1 (лист
    Кварталы, столбцы D–E); Q2–Q4 нет. Верно?»
  - **goals, not results**: confirm it is a goals file (if it is results, switch to parse-facts.md).
  - **draft or approved**: propose from the report's `signed`; «черновик» unless the file shows approval.
- then say the report's `message` in plain words: a new workbook («Книги для События 2026 в этой папке
  ещё нет — создам новый файл События_2026.xlsx.») or the next version («События_2026.xlsx уже есть
  (черновик от 10.02.2026); этот файл станет новым черновиком.»). Name versions only by the report's
  `versions` labels, never by code. A new draft: ask which version to compare with (SKILL.md,
  journey step 2). If it says `already_imported` stop; if it has `confirm_first` (a similar name,
  another year) ask that first.

The workbook is `<Product>_<Year>.xlsx` (e.g. `workbooks/События_2026.xlsx`).

## The procedure (follow it exactly)

1. Once per session: `python3 <kit>/probe.py`. If it says the Python is too old, stop and tell the user.
2. The intake above: `python3 <kit>/goalz.py status workbooks --source <source> --plan`, confirmed with the user.
3. `python3 <kit>/goalz.py start workbooks/<Product>_<Year>.xlsx <source> --plan` (`--new` only when the
   user confirmed a new product despite a similar name). It repeats the new-or-next-version decision,
   splits the source into parts and prints **STEP 1**.
4. Do exactly what the STEP says: read the file(s) it names, write the CSV it asks for, save it
   where it says, and run the `goalz.py submit …` command it prints.
   - If submit prints errors: fix exactly those lines and submit the same file again.
   - If submit says `accepted`, it prints the next STEP. Do that one.
   - Lost? `python3 <kit>/goalz.py next workbooks/<Product>_<Year>.xlsx` prints the current step again.
5. When it says `ALL PARTS HANDED IN`, run `python3 <kit>/goalz.py finish workbooks/<Product>_<Year>.xlsx`.
   - If it prints errors, it names a draft file and line numbers. Open that file, fix those
     lines only, save it, and run `finish` again. Repeat until it says `ГОТОВО`.
6. Tell the user (by the version's name, «черновик от …», not its code): the counts, the check findings, and the page to open:
   `goalz.html` next to the workbook (the product's page, tab ЦЕЛИ; its version picker shows this version).

Never skip a step, never run steps out of order, and never edit the `.xlsx` yourself.

## How to write a CSV part

```
[Iterations]
iteration_id,type,scope,source_file,form,weight_basis,weight_scale,origin,filled_by,skill_version,signed
P1,plan,FY,plan_2026.xlsx,kpi_card,mixed,fraction,harness,claude-sonnet,goalz-workbook 1,no
```

- A section starts with its name in brackets on its own line, then the header row, then the rows.
- You may leave out columns you do not fill. Column names must be exactly as the step lists them.
- Put a value in double quotes if it contains a comma, a double quote or a line break.
- Numbers: digits with a dot decimal (`3.75`, `-120`, `0.05`). No spaces, no `%`, no units.

## The rules that matter most

1. **Copy, never compute.** No sums, no conversions, no percent → fraction, no rounding.
   `0.04` stays `0.04`; `7,3` becomes `7.3` (only the comma changes).
2. **A target cell that is a number** → `target_value` = the number AND `target_text` = the same.
   **A target that is text** (`TBD`, `ТОП-1`, `-7% YoY`, an objective's list of targets) →
   `target_value` empty, `target_text` = the text exactly.
3. **Errors in the source** (`#REF!`, `#DIV/0!`) → value empty and `source_problem` = `formula error #REF!`.
4. **Coded fields** (direction, kr_type, aggregation …) take only the allowed values. If the
   source does not say → `unknown`. Never decide from the meaning of the name.
5. **`source`** = the reference at the start of the dump line, e.g. `plan_2026.xlsx › Цели 2026 › 16`.
6. **IDs:** objectives `G01, G02 …`; their KRs `G01.KR1, G01.KR2 …`; standalone KPI/RUN lines
   `K01 …`; correction coefficients `C01 …`; monitoring indicators `M01 …`. Two digits.
7. **Header and total rows are not items** (`RUN` with only a total weight, `OKR`, `Общий вес`).
8. **Weights exactly as given.** Never make them add up.
9. **`signed=yes` only** when the file shows an explicit approval: `утверждено`, `подписано`,
   `согласовано`, a signature block. Otherwise `no`.
10. **No person names** (ФИО) and no personnel numbers anywhere.
11. **Long texts by reference, never retyped.** For `methodology`, `formula` and `data_source`
    write the cell that holds the text: `=<sheet>!<column><row>`, read off the dump line
    (`… › паспорт метрик › 7: … | F=Метод расчета: …` → `=паспорт метрик!F7`). The script copies
    the exact text on submit. Several cells: `=паспорт метрик!F7 + паспорт метрик!G7`. Fill
    `methodology` for every item whose methodology the source has; in a `kpi_card` it is
    `паспорт метрик` column `Порядок расчёта/Описание вехи ППР`, on the row with the same metric name.
    A wrong reference (no such sheet, empty cell) is refused with the reason: fix it and submit again.
12. **The goals-system export** (`company_export`, sheet `Цели`, one row per KR per quarter):
    `kr_type` from `Тип КР` (метрический → metric, бинарный → binary, KPI → kpi); `baseline` from
    `Начальное значение МКР`; `system_id` from `ID KP` (Latin letters), one ID per quarter row, so
    write all of an item's IDs `;`-separated in quarter order. `signed=yes` only when every goal's
    `Статус согласования цели` is `согласована`. One product per workbook: take the rows whose
    `Название продукта` is this product. Like rule 10: never copy 'ФИО', `ФИО владельца КР`,
    `Табельный Номер`, `Должность` or the `Подразделение` columns.

## Recognising the form (the `form` field)

| You see | form |
|---|---|
| title `ИНДИВИДУАЛЬНАЯ ФОРМА ОЦЕНКИ`, rows `RUN-1`, `OKR-1`, `KR-1.1`, `CORR-1`, `MON-1`, a sheet of metric definitions with thresholds (often `Паспорт метрик`) | `kpi_card` |
| sheet `Перечень целей`, columns `Вес 1 кв.` … `Вес год`, `Коценка_…`; sheets `Описание Key Results`, `Шкала оценки` | `admin_form` |
| one row per KR, columns `Номер цели`, `ID КР` (or `ID KP`), `Вес цели Q1` … (sheet `Цели`) | `company_export` |
| slides with a table Objective · Metric · Unit · Definition · Benchmark · Weight · Target | `deck` |
| anything else | `other` |

## Second and later versions (P2, P3 …)

The driver gives you `previous.txt`: the previous version's items and the open issues.
Match every new item to an old one (rules are printed in the step). **Every old item must
appear** in your new [Items]: matched, in `came_from` of a new item, or as a `removed` row.
New items get a fresh number that is not in "IDs ever used". The script works out what changed;
you only decide the match.

Then the driver asks for `[Issue checks]`: one row per open issue, with `verdict`
(`fixed | partly | not_fixed | obsolete`) and `evidence` quoting the actual change.

## Worked example 1 — KPI card (`kpi_card`)

Dump lines (shortened):

```
plan_2026.xlsx › Цели 2026 › 7: B=RUN-1 | C=Оборот заказов | D=млн руб. | E=2026 год | F=0.1 | G=820
plan_2026.xlsx › Цели 2026 › 15: B=OKR-1 | C=Сделать доставку за час стандартом в крупных городах | D=% | F=0.4 | G=1) Доля заказов за час: 60 % ⏎ 2) Города с доставкой за час: 12 ⏎ …
plan_2026.xlsx › Цели 2026 › 16: B=KR-1.1 | C=Доля заказов, доставленных за час | D=% | F=0.15 | G=60
plan_2026.xlsx › Цели 2026 › 29: B=KR-3.2 | C=Запуск доставки в постаматы | D=TBD | F=0.1 | G=TBD
plan_2026.xlsx › Метрики › 6: C=KR1 | D=KR | E=% | G=0.25 | H=0.8 | I=1 | J=1.3
```

Correct rows:

```
[Items]
iteration_id,item_id,kind,parent_id,scope,name,unit,direction,threshold_min,threshold_target,threshold_max,source,source_problem
P1,K01,kpi,,FY,Оборот заказов,млн руб.,unknown,80,100,130,plan_2026.xlsx › Цели 2026 › 7; Метрики › 2,
P1,G01,objective,,FY,Сделать доставку за час стандартом в крупных городах,%,,80,100,130,plan_2026.xlsx › Цели 2026 › 15; Метрики › 5,
P1,G01.KR1,kr,G01,FY,"Доля заказов, доставленных за час",%,unknown,80,100,130,plan_2026.xlsx › Цели 2026 › 16; Метрики › 6,"weight: Цели 2026 says 0.15, Метрики says 0.25"
P1,G03.KR2,kr,G03,FY,Запуск доставки в постаматы,TBD,unknown,80,100,130,plan_2026.xlsx › Цели 2026 › 29; Метрики › 19,target is TBD

[Plan]
iteration_id,item_id,period,weight,target_value,target_text,source
P1,K01,FY,0.1,820,820,plan_2026.xlsx › Цели 2026 › 7
P1,G01,FY,0.4,,"1) Доля заказов за час: 60 %
2) Города с доставкой за час: 12",plan_2026.xlsx › Цели 2026 › 15
P1,G01.KR1,FY,0.15,60,60,plan_2026.xlsx › Цели 2026 › 16
P1,G03.KR2,FY,0.1,,TBD,plan_2026.xlsx › Цели 2026 › 29
```

Note: thresholds 0.8 / 1 / 1.3 are written as percents 80 / 100 / 130 (the field rule says so);
the objective's list goes to `target_text` only; `direction` is `unknown` because the card never states it.
Settings from the card: `formula=deviation`, `cap=130`, `floor=80`, `floor_mode=zero_below`, `correction_applies=yes`.

## Worked example 2 — central-admin form (`admin_form`)

```
goals_form.xlsx › Перечень целей 2026 › 9: A=3 | I=Метрический | J=Абсолютное отклонение | K=тыс. курьеров | L=Больше-лучше | M=0.2 | N=0.15 | O=0.15 | P=0.1 | Q=0.1 | AG=55 | AH=#REF! | AI=#REF! | AJ=#REF! | AK=#REF! | AL=квартал
goals_form.xlsx › Описание Key Results › 11: C=За период | D=Продукт | E=Внутренняя аналитика | F=Прямой | L=Аналитика | M=5 | N=Число курьеров, выполнивших хотя бы один заказ за месяц: …
```

```
[Items]
iteration_id,item_id,kind,parent_id,scope,name,unit,direction,kr_type,deviation,aggregation,formula,data_source,responsible_unit,lag_days,source
P1,G03.KR1,kr,G03,FY,KR1,тыс. курьеров,higher_better,metric,absolute,period,"Число курьеров, выполнивших хотя бы один заказ за месяц: …",Внутренняя аналитика,Аналитика,5,goals_form.xlsx › Перечень целей 2026 › 9; Описание Key Results › 11

[Plan]
iteration_id,item_id,period,weight,target_value,target_text,source,source_problem
P1,G03.KR1,Q1,0.2,55,55,goals_form.xlsx › Перечень целей 2026 › 9,
P1,G03.KR1,Q2,0.15,,,goals_form.xlsx › Перечень целей 2026 › 9,formula error #REF!
P1,G03.KR1,FY,0.1,,,goals_form.xlsx › Перечень целей 2026 › 9,formula error #REF!
```

(Q3 and Q4 rows are like Q2.) Settings from this form: `formula=ratio`, `objective_cap=150`,
`grades=A:125-150;B:111-124.9;C:90-110;D:75-89.9;E:0-74.9`.

## Never do

- compute anything (attainment, totals, weights, conversions)
- fix a broken source value, or fill a value you inferred
- fill a coded field from a guess (use `unknown`)
- edit or delete earlier iterations, or open the `.xlsx` to change it
- invent items, names, IDs that break the numbering, or reuse a retired ID
- copy person names (ФИО)

PDF sources: read only through a PDF library that is already installed (`probe.py` says which);
never install one or run another program for it. If the PDF text cannot be read, or the dump looks
garbled, stop and ask the user for the xlsx (or a .txt export of the PDF).
