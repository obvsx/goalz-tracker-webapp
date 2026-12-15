---
name: goalz-workbook
description: Use when the user hands over a goals file or a results file to process into a product's goal workbook, asks "what changed in the goals", "show the dashboard", "show the portfolio", "status of all products", wants to mark a goals version as approved (signed) on a given date, or wants to export the approved goals for the tracker (web app).
---

# Goal workbook

One Excel goal workbook per product and year (`<Product>_<Year>.xlsx`) keeps every goals version
(P1, P2 …), every results file (F1, F2 …), review notes and scoring rules. Scripts check every value
and trace it to its source row; you never invent or calculate a number.

`<kit>` below is the folder of this file. **Work in the user's folder**: the folder that holds their
workbooks, or one they name for a new product. Run `python3 <kit>/goalz.py …` from there, so
workbooks, `sources/`, `work/` and pages stay with the user's files and never land in the kit
folder. If your harness cannot load skills, run `python3 <kit>/goalz.py help` for the same table.

**Locked-down networks.** Everything here is Python's standard library and plain files: no server, no
installs, pages open from disk. Always start a script through `python3` (never `./goalz.py`), never
use inline code (`python3 -c`, one-liners, pipes): write the CSV or text to a file, then pass its path.
Every command the scripts print already carries the kit's full path; run it as printed.

## What do you want to do?

| The user wants to … | Do this |
|---|---|
| hand over **a file** (goals or results) | the **guided intake** below, then `skills/parse-plan.md` or `skills/parse-facts.md` |
| turn a **goals file** into the workbook (first or new version) | intake, read `skills/parse-plan.md`, then `python3 <kit>/goalz.py start <Product>_<Year>.xlsx <file> --plan` |
| turn a **results file** into the workbook | intake, read `skills/parse-facts.md`, then `python3 <kit>/goalz.py start <Product>_<Year>.xlsx <file> --facts` |
| record **review remarks** about a goals version | read `skills/capture-issues.md` |
| record an **approval** (a version signed on a date) | `python3 <kit>/goalz.py stage <workbook> <P#> signed --date ДД.ММ.ГГГГ` (the pages show only «черновик» or «утверждены <дата>») |
| see **one product**: results, goals & changes, readiness | `python3 <kit>/goalz.py refresh <workbook>` → `goalz.html`, the product's tab |
| see **all products** (portfolio, status of all products) | `python3 <kit>/goalz.py portfolio <folder>` → `goalz.html` |
| know **what changed in the goals** | `python3 <kit>/goalz.py refresh <workbook>`, then in `goalz.html` the product's ЦЕЛИ tab |
| **export** the approved goals for the tracker | `python3 <kit>/goalz.py export <workbook>` (or `--draft`, see below) |
| see a **demo** (no files of their own yet) | `python3 <kit>/goalz.py demo <empty folder>` → fictional products and `goalz.html` |

## Guided intake: lead the person like a wizard

When the user hands over a file, do not ask open questions and do not guess. Read the file with the
script, **propose** what it found, and let the person confirm or correct — one short step at a time.
The mechanical decisions (which workbook, new file or next version) are yours, from the script.
**Speak Russian with the person, and never name a version by its code** (P1, F2 …): goals are
«черновик от ДД.ММ.ГГГГ» when the file states a date, otherwise «черновик №N» (never today's date), or
«утверждены ДД.ММ.ГГГГ»; results «файл от ДД.ММ.ГГГГ» (undated: «файл результатов №N»). Say the
`label` the scripts print. The codes are for the commands only.

1. Run `python3 <kit>/goalz.py status <folder> --source <file>` (add `--plan` / `--facts`,
   `--product`, `--year` once the person has said them). It prints a JSON intake report:
   `read_from_file` (title, organisation, reporting period, year — each with the cell it came
   from), `proposed` (product, year, kind, signed), `periods` (each period the file has, with the
   cell that names it) and `periods_question`, `versions` (the workbook's goals versions:
   `label` to say, `id` for the commands), `workbooks_here`, `already_imported`, `similar_names`,
   `same_product_other_years`, `workbook`, `next_version`, `action`, `message` and sometimes
   `confirm_first`.
2. **Confirm, one item at a time**, quoting where each came from:
   - product: «Файл `Кошелёк_goals_2026.xlsx`; продукт читаю как **Кошелёк**. Верно?» (proposed from the
     file name or the organisation; if `product` is null, ask for it).
   - year: «Отчётный период в файле: **2026 год** (лист Цели 2026, строка 2), значит год **2026**. Верно?»
   - periods, from `periods_question`: «В файле есть: FY и Q1 (лист Кварталы, столбцы D–E);
     Q2–Q4 нет. Верно?»
   - goals or results: «Похоже, это файл **целей**. Верно?»
   - draft or approved: «Отметки об утверждении не вижу, поэтому это **черновик**. Или цели
     утверждены?» Record approval only with evidence (see Approval).
   After each correction run `status … --source` again with the corrected value.
3. **Say the decision plainly**, using the report's `message`, before anything is written:
   - `new_workbook`: «Книги для Кошелёк 2026 в этой папке ещё нет — создам новый файл Кошелёк_2026.xlsx.»
   - `new_version`: «Кошелёк_2026.xlsx уже есть (черновик от 10.02.2026); этот файл станет новым
     черновиком.»
   - `already_imported`: «Файл уже есть в Кошелёк_2026.xlsx как черновик от 10.02.2026 (то же
     содержимое): добавлять нечего.» Stop unless the person wants a duplicate (`--force`).
   - `needs_goals_first`: results need the goals: ask for the goals file first.
   - `ask`: ask only for what the report could not read.
   - `confirm_first` present (a similar product name such as `Audiо_2026.xlsx`, or the product
     in another year): ask that question first. Same product → use the existing name. A new
     product → `start … --new`.
4. Then follow the skill for the kind (`skills/parse-plan.md` or `skills/parse-facts.md`) with
   the confirmed workbook name. `start` itself repeats the decision; a new workbook is never
   created silently, and `start` refuses (`НЕ начато: …`) when a similar name or the same file
   is already there.

## Dialogue, journey steps 1–4

Say plainly what will happen, which files are written where, and what to check next. The scripts
check every value against the source and keep a copy of the source in `sources/`. **The only way
forward in a run is `python3 <kit>/goalz.py next <workbook>`**: it prints the one step to do now. Do
not skip steps, do not write values the source does not show, do not compute numbers. Every run
rebuilds the page from the whole workbook (all versions, all results).

**1. First draft.** The intake above, then: «этот файл станет черновиком от <дата>» when the file
states a date (or the person says the day it arrived), otherwise «этот файл станет черновиком №N» —
never today's date. `start … --plan`, the steps, `finish`. Open ЦЕЛИ: «первый
черновик — сравнивать не с чем».

**2. A new draft.** Ask «Это новый черновик для <продукт> <год>? Предыдущая версия — <label>»
(`versions` in the report). With one earlier version compare with it. With two or more ask:
«С чем сравнить черновик от <дата>?
1. с первым черновиком 2. с последней версией 3. с утверждёнными 4. с другой версией: …»
— offer «с утверждёнными» only when a `versions` label starts with «утверждены». Before building
the page confirm every uncertain match (`finish` and the Checks list low-confidence matches):
«"<старое>" → "<новое>" — это тот же KR?». Then open ЦЕЛИ on the chosen pair with «только
изменения» on, and write the page's summary line in the chat too: «По сравнению с <версия>: легче
— N плана, амбициознее — N, перенесено KR — N, новые формулировки — N».

**3. Approval.** «<продукт> <год>: черновик от <дата> утверждён <дата>» → if it is not clear which
version, ask (list the `versions` labels); if the approval date is missing, ask for it — **never
assume today**. Record only with evidence (a signature, an approval mail, a protocol):
`python3 <kit>/goalz.py stage <workbook> <P#> signed --date ДД.ММ.ГГГГ`. Without a date it refuses
(«укажите дату утверждения: --date ДД.ММ.ГГГГ»). From then on the version is «утверждены <дата>»;
`stage` rebuilds the pages. The pages name only two states, «черновик от <дата>» and «утверждены <дата>»;
`stage <workbook> <P#> draft` takes an approval back. The older stages (submitted, returned) are still
accepted for old workbooks but shown nowhere — do not offer them.

**4. Results.** The intake recognises a results file; confirm it and its period («Файл с
результатами за Q1 2026 для Кошелёк. Верно?»). No goals at all (`needs_goals_first`) → ask for the
goals file first. Stored as «файл от <дата>»; a correction file updates only its own values.
`start … --facts`, the steps, `finish`.
- Approved goals exist → `finish` scores them and prints the headline of each scored period (the
  figures of РЕЗУЛЬТАТЫ, coefficients, no percent); open РЕЗУЛЬТАТЫ and give it in the chat as printed
  («Q1: Взвешенный 0,96 ● · Светофор по целям 0,95 ● · Светофор по KR 0,93 ◆ · внесено 5 из 5»).
- No approved goals (`finish` / `refresh` print «результаты сохранены, но не посчитаны…») → ask
  «Отметить одну из версий как утверждённую и считать результаты по ней?» listing the drafts by
  date and «нет, пока не утверждено». A version picked → approval as in step 3 (with its date);
  `stage` prints the headline too; then РЕЗУЛЬТАТЫ and the headline. «Нет» → **store the facts only**: no scoring, no results page
  (the periods stay greyed on РЕЗУЛЬТАТЫ); when approval comes later the stored facts are scored
  and appear.

**Never offer the handover to the web app.** Moving goals into the app is separate and done by the
owner by hand; export only when the user asks (see Export).

**Review remarks.** Follow `skills/capture-issues.md`; the remarks become rows of the Issues
sheet, then run `python3 <kit>/goalz.py refresh <workbook>`.

**Pages.** One file, `goalz.html` next to the workbooks, holds every page: Карта продуктов (the
portfolio) and each product · year page with its ЦЕЛИ / РЕЗУЛЬТАТЫ tabs. One bar on top moves between
them: `Карта продуктов › <product> ▾ › <year> ▾ › Q1 … FY`. `refresh`, `finish`, `stage` and
`portfolio` rebuild it. The chosen page, tab, period, filters and scroll survive a refresh. It opens from disk, no server needed. `--pages` also writes the separate files
(`index.html`, `<Product>_<Year>.html`, `<Product>_<Year>_plan_P1.html` …): each is the same product
page opened on one goals version, compared pair or results file.

**Export.** `python3 <kit>/goalz.py export <workbook>` writes `<Product>_<Year>.snapshot.json` for the
web app's Import page. It refuses when the full-year goals are not signed. Then explain the choice:
- sign the version (`<kit>/goalz.py stage <workbook> <P#> signed --date ДД.ММ.ГГГГ`), only if the source shows approval; or
- export a draft: `python3 <kit>/goalz.py export <workbook> --draft` (the app marks those periods DRAFT
  and asks for an explicit tick before importing).

## Troubleshooting

- **«книга старого формата» from `refresh`:** the workbook is older. Run `python3 <kit>/goalz.py upgrade
  <workbook>` and tell the user you did (data is unchanged; columns are added).
- **A PDF source:** it is read only through a PDF library already installed; never install anything
  or run another program for it. If its text cannot be read (`this PDF cannot be read here`), ask
  the user for the xlsx, or a .txt export of the PDF.
- **«открыта в Excel» / «не книга целей»:** nothing was written. Ask the user to close the workbook
  in Excel, or check that the path is the product's `<Product>_<Year>.xlsx`, then run the command again.
- **No signed version:** see Export above. Never set `signed` yourself without evidence.
- **Findings after `finish`:** they are in the workbook's Checks sheet and on the product page.
  Fix the cell in Excel or re-run the step, then `python3 <kit>/goalz.py refresh <workbook>`.
- **Source file missing** (`source_unavailable`): put the original file into `sources/` next to the
  workbook and run `refresh`.
- **"ambiguous number" on submit:** the source shows e.g. `1,234`, which can be 1234 or 1.234.
  Copy the text into the `*_text` column and write the number the source means (look at the other
  numbers of the file); ask the user if you cannot tell.
- **«совпадает с исходным файлом версии …» / «уже есть в … как …»:** the same file was already processed;
  nothing is added. Use `--force` only if the user wants the duplicate version.
- **«НЕ начато: … книга с похожим названием»:** ask whether it is the same product; same →
  use that workbook, new → the same `start` with `--new`.
- **Lost in a run:** `python3 <kit>/goalz.py next <workbook>` prints the current step again;
  `python3 <kit>/goalz.py reset <workbook>` throws the unfinished version away.

## Always end like this

Print every path written, in full and relative to the working folder, then:

Open `goalz.html` to see the portfolio; every product is a page in it, chosen in the bar.
