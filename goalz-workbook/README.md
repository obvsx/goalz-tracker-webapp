# Goalz-tracker skill

Goalz-tracker is two tools for one goal cycle, and the main difference is where they run.

- **The skill works inside the corporate environment.** No server and nothing to install or approve:
  Python 3.9+ standard library only, the pages open from disk, the data stays on your machine. It
  reads goals in any template, including HR-system exports; shows what changed between drafts (more
  or less ambitious, moved key results, new wording); and once the goals are approved, puts a
  traffic light on every results file.
- **The web app needs a running web server.** For strategy partners: one live picture of the
  approved goals; facts and attainment kept current on the page, every change marked; the major
  points for the report in one look and the year exported to Excel. The public demo runs outside the
  corporate network; the app can be deployed inside it when demand grows.

The skill hands approved goals to the app, one way.
[Landing page](https://goalz-tracker.obvs.me) ·
[live demo](https://goalz-tracker.obvs.me/demo/) ·
[skill repo](https://github.com/obvsx/goalz-tracker-skill) ·
[web app repo](https://github.com/obvsx/goalz-tracker-webapp)

## Install

```
git clone https://github.com/obvsx/goalz-tracker-skill ~/.claude/skills/goalz-workbook
python3 ~/.claude/skills/goalz-workbook/selftest.py     # must end with SELFTEST PASSED
```

Try it without an agent on three made-up products:

```
python3 ~/.claude/skills/goalz-workbook/goalz.py demo ~/goalz-demo
open ~/goalz-demo/goalz.html
```

The kit is the core of Goalz-tracker. One Excel **goal workbook** per product and year
(`<Product>_<Year>.xlsx`) holds every version of the goals (P1, P2 …), every results file
(F1, F2 …), review notes, review stages and the product's scoring rules. A model fills it from
source files through a step driver; scripts check every value and trace it to its source row.

Everything is Python standard library (3.9+). Nothing to install, no server, no network. The pages
open from disk in any browser.

## The journey

Everything is in **one file, `goalz.html`**, next to the workbooks. One sticky bar on every page
moves between them: `Карта продуктов › <Продукт> ▾ › <год> ▾ › Q1 | Q2 | Q3 | Q4 | FY ……… ЦЕЛИ | РЕЗУЛЬТАТЫ`
(periods the shown goals version does not have are greyed out; the legend and «Сбросить вид» are in
the page footer):

```
goalz.html
├─ Карта продуктов              one row per product and year: "2026 goals" and "Q3 results"
│                               lights, review stage, the worst gap; open a row for its checklist
└─ <Product> <Year>             one product and year, two tabs:
     ├─ ЦЕЛИ                    one goals version; Changes shows what moved, split, eased …
     └─ РЕЗУЛЬТАТЫ              scores of the period (Weighted, Semaforo by KR / by objective)
```

The file remembers what you chose (page, tab, period, year, version, toggles, open rows, drop-down
search, scroll) in the browser, in one localStorage key; the product and year drop-downs keep the tab
and period. Links from the portfolio switch to the product's tab filtered to the gap once. `--pages` (on `portfolio`, `refresh`, `finish`, `demo`) also writes
the separate files (`index.html`, `<Product>_<Year>.html`, `<Product>_<Year>_plan_P1.html` …): each is the
product page under the same bar, opened on one goals version, compared pair or results file.

## First run on a new machine

```
python3 selftest.py        # must end with SELFTEST PASSED
python3 probe.py           # shows whether PDFs can be read here (only an already installed library)
```

## Daily use

Give the model `SKILL.md` (it routes to the three step skills in `skills/`), or run
`python3 goalz.py help` for the same table. Then say e.g. *"Follow the skill. Workbook:
workbooks/События_2026.xlsx. Source: inbox/goals_v3.xlsx"*.

| Task | Command |
|---|---|
| a file arrived: which product, year, kind; new workbook or next version? | `python3 <kit>/goalz.py status <folder> --source <file>` (JSON intake report; the skill confirms it with you) |
| a new version of goals arrived | `skills/parse-plan.md` → `python3 <kit>/goalz.py start <workbook> <file> --plan`, then `python3 <kit>/goalz.py next` |
| results arrived | `skills/parse-facts.md` → `python3 <kit>/goalz.py start <workbook> <file> --facts`, then `python3 <kit>/goalz.py next` |
| review notes on a version | `skills/capture-issues.md` |
| a goals version was approved | `python3 <kit>/goalz.py stage <workbook> P3 signed --date ДД.ММ.ГГГГ` (the approval date is required) |
| after editing the workbook in Excel | `python3 <kit>/goalz.py refresh <workbook>` |
| all products at once | `python3 <kit>/goalz.py portfolio <folder>` → `goalz.html` |
| the approved goals for the web app | `python3 <kit>/goalz.py export <workbook>` → `<Product>_<Year>.snapshot.json` |
| an older (format 1) workbook | `python3 <kit>/goalz.py upgrade <workbook>` |

The workbook never loses data: every version is a new iteration, `check.py` findings go into the
`Checks` sheet and onto the pages, and each source is copied into `sources/` next to the workbook
(`value_not_at_source` / `value_not_in_source` mean a value is not in the cited row / anywhere in
the file).

You can edit any cell in Excel (fix a value, set `signed` to `yes`, write `your_verdict` on an
issue check). Then close the file in Excel and run `python3 goalz.py refresh <workbook>`: the pages
are snapshots. The scripts refuse to write while Excel has the workbook open (its `~$` lock file),
and never write into an .xlsx that is not a goal workbook. Keep the sheet and column names unchanged;
your own extra sheets are kept as they are.

**Signing.** Results are scored against the latest signed goals version (and its rules). Until one
is signed, results are stored but not scored: `finish` / `refresh` say so (Checks: `provisional`),
the periods stay greyed on РЕЗУЛЬТАТЫ and the goals show as «черновик».

**KR type.** Each line's `Items.kr_type` picks its formula, as in the web app
(`scoring.formula_for`): `binary` scores done (a result of 1) or not done; `kpi` with its own
minimum or maximum point scores on its points; `metric`, `unknown` or blank keep the product's
formula from `Settings`. The Results tab tags binary lines *done* / *not done* and KPI lines
*KPI points*.

## Export for the web app

```
python3 goalz.py export workbooks/События_2026.xlsx          # approved goals only
python3 goalz.py export workbooks/События_2026.xlsx --draft  # newest goals, unsigned periods marked DRAFT
```

The snapshot (format in `spec/snapshot.md`) carries the approved goals, the results, the scores and
the scoring rules that differ from the app's defaults. Upload it on the app's **Data → Import**
page; the app stores the approval and the rules and scores with them, so the app and the pages
show the same numbers. A draft imports only after an explicit tick.

## By hand

```
python3 goalz.py status workbooks/События_2026.xlsx             # iterations, next ids, open issues
python3 goalz.py status workbooks --source inbox/goals.xlsx   # intake report: product, year, new or next version
python3 render.py workbooks/События_2026.xlsx --plan P1           # the product page on ЦЕЛИ, one version
python3 render.py workbooks/События_2026.xlsx --compare P1 P2     # … on ЦЕЛИ, P2 compared with P1
python3 render.py workbooks/События_2026.xlsx --facts F1          # … on РЕЗУЛЬТАТЫ, the file's period
python3 check.py workbooks/События_2026.xlsx                     # re-run checks only
python3 dump.py inbox/some.xlsx                               # see what the model sees
python3 split_export.py export.xlsx products.csv --out inbox  # one file per product
```

## Installing the skill in a harness

The skill is `SKILL.md` plus `skills/`; the scripts sit next to them. The folder works on its own:
copy it or link it, from a repo checkout or from `goalz-skill.zip` on the landing page
(https://goalz-tracker.obvs.me).
The scoring rules and the page styles in `vendor/` are the same files the web app uses, so the
pages and the app show the same numbers. After installing, run `python3 <kit>/selftest.py`: it
builds and checks the fictional demo and must end with SELFTEST PASSED.

Keep your workbooks in your own folder, not in the skill folder. Run the commands from that folder
with the kit's path, e.g. `python3 ~/.claude/skills/goalz-workbook/goalz.py portfolio .`.

- **Claude Code:** copy or link this folder into `.claude/skills/goalz-workbook/` of the project
  (or `~/.claude/skills/`): `cp -R goalz-workbook ~/.claude/skills/` or
  `ln -s "$PWD/goalz-workbook" ~/.claude/skills/goalz-workbook`. The frontmatter
  `name: goalz-workbook` registers it.
- **claude.ai:** Settings → Capabilities → Skills → upload `goalz-skill.zip` (code execution must
  be on). Python is called `python3` there.
- **Codex:** add to the project's `AGENTS.md`:

  ```
  ## Goal workbooks
  For goals or results files, the portfolio, review stages or exports, read
  goalz-workbook/SKILL.md and follow it. Run python3 goalz-workbook/goalz.py from the folder
  that holds the workbooks.
  ```

- **Cursor:** add a rule (`.cursor/rules/goalz-workbook.mdc`) with the same two lines, or attach
  `SKILL.md` to the chat.
- **Qoder** and other harnesses: attach or paste `SKILL.md`; if skills cannot be loaded at all,
  tell the model to run `python3 goalz.py help` first.

## Offline demo

```
python3 goalz.py demo /tmp/goalz-demo --today 2026-10-20   # then open /tmp/goalz-demo/goalz.html
```

Three made-up products in Russian (События, Доставка, Кошелёк) with quarterly goals and Q1–Q3
results: a signed version and a draft with a split, a move and eased targets, an agreed attainment,
an off-target key result and a half-entered quarter. `входящие/Доставка_цели_2026.xlsx` is the
goals file the Доставка workbook was built from (kept in `sources/`; every target traces back to
its row). All names and numbers are invented.

## What is where

| Path | What |
|---|---|
| `SKILL.md` | the one skill: routing table, dialogue, troubleshooting |
| `skills/` | the three step skills (parse goals, parse results, capture issues) |
| `spec/fields.json` | every sheet and column: type, allowed values, where to look, when to fill or leave empty |
| `spec/snapshot.md` | the snapshot format the web app imports |
| `pages/` | the portfolio and product pages (shell, tabs, symbols, state script) |
| `changes.py`, `readiness.py` | what changed between versions; the readiness checklist |
| `snapshot.py`, `export.py` | the approved snapshot and its export |
| `views/` | the shared stylesheet plus the page styles (inlined into each page) |
| `vendor/` | the scoring rules and styles shared with the web app |
| `LICENSE` | MIT |

PDF sources are read only through a PDF library that is already installed (`probe.py` says which;
nothing is installed and no other program is run), and are **untested**. If a PDF cannot be read or
its dump looks garbled, use the xlsx/pptx or a .txt export instead.
