# Goalz-tracker web app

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

## Run it

The app has **no login**: run it on your own machine or inside your network, never on an open
network. (The public demo runs in sandbox mode, below.)

```
./goalz serve
```

It needs Python 3.12+ (or [uv](https://docs.astral.sh/uv/)) and the PostgreSQL programs
(`brew install postgresql@16`, `sudo apt install postgresql`), but no running database server:

- first run: installs the app into `backend/.venv`;
- starts a private PostgreSQL in `backend/.pgdata`, on 127.0.0.1 only, stopped with the app (with
  `DATABASE_URL` set it uses that database instead and creates it if missing);
- loads 15 fictional products when the database is empty and opens http://127.0.0.1:8000.

Options: `--port N`, `--no-browser`, `--reset` (delete the private database and start over).

<details><summary>By hand, with your own PostgreSQL</summary>

```
createdb goalz
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/python seed.py           # optional: 15 fictional products
.venv/bin/uvicorn app.main:app --port 8000
```
</details>

The app creates its tables on the first start.

## Import and export

**Данные ▾ → Импорт** takes the skill's workbook (`<Product>_<Year>.xlsx`) or its `.snapshot.json`
(`python3 goalz-workbook/goalz.py export <workbook>`), a plain goals export, or an HR goals-system
export. You decide per group in the file: link, create or skip, the year, update or replace. The
review lists what changes before anything is written; a later import shows every value changed in
the app next to the file's, and you keep one or the other, value by value.

**Данные ▾ → Выгрузить год в Excel** downloads the year: a «Карта продуктов» sheet with every
product's weighted result per quarter and FY, and one sheet per product with weight, plan, fact and
attainment for every objective and key result.

## Settings (environment or `backend/.env`, see `backend/.env.example`)

| Variable | Default | |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://localhost:5432/goalz` | the app's database |
| `GOALZ_ALLOWED_HOSTS` | `localhost,127.0.0.1,[::1]` | host names the app answers; add your domain behind a proxy |
| `GOALZ_IMPORT_KEY` | random per start | signs an import between *analyze* and *apply*; set it for several workers or across restarts |
| `GOALZ_KIT_DIR` | `../goalz-workbook` | the bundled skill, used to read workbooks on import |
| `GOALZ_MAX_UPLOAD_MB` | `10` | largest file accepted on import |
| `GOALZ_BASE_PATH` | empty | the path behind a proxy, e.g. `/demo` |

## Sandbox mode (the public demo)

`GOALZ_SANDBOX=1` gives every visitor a private copy of a template database: a cookie names the
copy, made on the visitor's first API call and dropped after an idle hour. Build the template with
`python demo_sandbox.py prepare` (the role in `DATABASE_URL` needs `CREATEDB`); limits are in
`backend/app/sandbox.py`. Behind a proxy, start uvicorn with
`--proxy-headers --forwarded-allow-ips 127.0.0.1` and have the proxy strip the base path.

## What is where

| Path | |
|---|---|
| `backend/` | API, importers, scoring (the same rules as the skill), sandbox and limits |
| `frontend/` | the pages (plain HTML/JS, served by the backend) |
| `goalz-workbook/` | a bundled copy of the skill, used only to read uploaded workbooks |
| `goalz` | the one-command launcher |

## License

MIT, see `LICENSE`. The PostgreSQL driver (psycopg) is LGPL-3.0, used as a library.
