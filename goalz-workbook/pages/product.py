"""The product · year page: two in-page tabs (ЦЕЛИ · РЕЗУЛЬТАТЫ) under one sticky bar. Written as
<Product>_<Year>.html next to the workbook; the `--pages` files (render.py) are the same page opened on
one goals version, compared pair or results file (product_views)."""
from __future__ import annotations

import copy
import datetime as _dt
import os

from pages import common as C
from pages.shell import esc, page
from pages.words import RU

TABS = [("goals", RU["goals_tab"]), ("results", RU["results_tab"])]  # ЦЕЛИ first; readiness lives on Карта продуктов


def issue_helpers(wb):
    verdict = {}
    for c in wb.rows("Issue checks"):  # later checks win
        verdict[c["issue_id"]] = c.get("your_verdict") or c.get("verdict") or ""
    issues = wb.rows("Issues")

    def word(iss):
        return (verdict.get(iss["issue_id"]) or "open").replace("_", " ")

    def for_item(item_id):
        return [i for i in issues if (i.get("scope") or "") == item_id
                or (i.get("scope") or "").split("›")[0].strip() == item_id]
    return for_item, word


def folder_nav(folder: str, today: _dt.date | None = None) -> list:
    """[{product, year, path, href, lights: {period: state}}] of the readable workbooks in a folder:
    what the bar's product and year drop-downs list (each product with its results light)."""
    from workbook import Workbook
    import readiness as R
    today = today or _dt.date.today()
    out = []
    for product, year, path in C.folder_workbooks(folder):
        try:
            wb = Workbook.load(path)
            lights = {p: R.results_light(wb, p, today)[0] for p in C.PERIODS}
        except Exception:  # noqa: BLE001 - a broken workbook is left out of the drop-downs
            continue
        out.append({"product": product, "year": year, "path": os.path.abspath(path), "href": C.page_href(path),
                    "lights": lights})
    return out


def bar_lists(nav: list, wb_path: str) -> tuple:
    """(products, years, year) for the bar of the page of `wb_path`: every product of the folder, linked
    to its workbook of the same year (else its latest), and the years this product has workbooks for."""
    me = os.path.abspath(wb_path)
    m = C.WB_NAME.match(os.path.basename(wb_path))
    product, year = (m.group(1), int(m.group(2))) if m else ("", 0)
    names = []
    for e in nav:
        if e["product"] not in names:
            names.append(e["product"])
    if product and product not in names:
        names.append(product)
    products = []
    for name in names:
        own = [e for e in nav if e["product"] == name]
        if name == product:
            cur = next((e for e in own if e["path"] == me), None)
            products.append({"name": name, "href": None, "lights": cur["lights"] if cur else {}})
            continue
        pick = next((e for e in own if e["year"] == year), None) or max(own, key=lambda e: e["year"])
        products.append({"name": name, "href": pick["href"], "lights": pick["lights"]})
    years = [(e["year"], None if e["path"] == me else e["href"]) for e in nav if e["product"] == product]
    if year and year not in [y for y, _h in years]:
        years = sorted(years + [(year, None)])
    return products, years, year


def available_periods(wb) -> list:
    """The periods the shown goals version has (the approved version in force, else the latest draft);
    every period when there are no goals yet."""
    have = [p for p in C.PERIODS if wb.plan_rows_in_force(p)[1]]
    return have or list(C.PERIODS)


def stage_line(wb, names: dict) -> str:
    """The line under the heading, only when it adds to the tabs' version lines: the latest goals are a
    draft («Последние цели: черновик от 10.07.2026»). Approved latest goals repeat the version line → ""."""
    plans = wb.plan_iterations()
    if not plans:
        return ""
    name = names.get(plans[-1]["iteration_id"], "")
    return "" if name.startswith(RU["approved"]) else ("Последние цели: " + name)


def render_product(wb_path: str, today: _dt.date | None = None, siblings: list | None = None,
                   portfolio_href: str = "index.html") -> str:
    return product_views(wb_path, {"": None}, today, siblings, portfolio_href)[""]


def plan_view(version: str, compare: str | None = None) -> dict:
    """The `--pages` file of a goals version (compare None) or of a compared pair: ЦЕЛИ on that picker
    choice; a pair opens with «только изменения» on, a version alone (no comparison, «ни с чем» in the
    picker, goals_tab alone=True) with all its rows."""
    return {"tab": "goals", "version": version, "compare": compare, "only_changed": bool(compare)}


def facts_view(wb, fact_id: str) -> dict:
    """The `--pages` file of a results file: РЕЗУЛЬТАТЫ on the file's first period."""
    have = {f["period"] for f in wb.facts(fact_id)}
    return {"tab": "results", "period": next((p for p in C.PERIODS if p in have), None)}


def _alone(view) -> bool:
    """Whether a view shows a goals version alone (a plan_P# file), not compared with an earlier one."""
    return bool(view and view.get("version") and not view.get("compare"))


def product_views(wb_path: str, views: dict, today: _dt.date | None = None, siblings: list | None = None,
                  portfolio_href: str = "index.html", wb=None) -> dict:
    """{name: page} — the product page once per view. A view (None = the product page itself) opens the
    page on a tab, goals version, compared version and period (plan_view, facts_view) under its own state
    key `goalz:<workbook>_<name>`; the content is the same whole page (spec "Report pages folded").
    `wb`: the workbook when the caller has already loaded it."""
    from workbook import Workbook
    import readiness as R
    from pages.goals import goals_tab
    from pages.results import results_tab
    today = today or _dt.date.today()
    wb = wb or Workbook.load(wb_path)
    a = wb.about()
    product, year = a.get("product", ""), a.get("year", "")
    title = "%s %s" % (product, year)
    period = C.default_period(wb, today)
    if siblings is None:
        siblings = folder_nav(os.path.dirname(os.path.abspath(wb_path)), today)
    products, years, year_now = bar_lists(siblings, wb_path)
    issues_for, issue_word = issue_helpers(wb)
    config = {"missingLabels": {k: v for k, v in R.LABELS.items()}}
    if not wb.plan_iterations():
        empty = ('<div class="pg-empty"><p><b>Целей в %s пока нет.</b></p>'
                 '<p>Заполните книгу навыком <b>parse-plan</b>: '
                 '<code>python3 goalz.py start %s &lt;файл целей&gt; --plan</code>, затем следуйте <code>goalz.py next</code>. '
                 'Результаты — после этого, навыком <b>parse-facts</b>.</p></div>') % (
            esc(os.path.basename(wb_path)), esc(os.path.basename(wb_path)))
        results_html = empty
        goals = {False: (empty, None), True: (empty, None)}
    else:
        results_html = results_tab(wb, wb_path, issues_for)
        # a version alone (a plan_P# file) gets the alone panels and «ни с чем»; the product page and the
        # compare files do not — each built once, only when a view needs it
        goals = {k: goals_tab(wb, issues_for, issue_word, alone=k)
                 for k in {_alone(v) for v in views.values()}}
        if not wb.latest_signed_plan():  # results wait for approval: no period to show on РЕЗУЛЬТАТЫ
            config["availableResults"] = []
    from pages.goals import version_names
    names = version_names(wb)
    notice = ""
    nd = C.newer_draft(wb)
    if nd:
        notice = ('<p class="pg-notice">Есть новый %s, ещё не утверждён; результаты считаются по целям, которые %s → '
                  '<button type="button" class="pg-link-btn" data-action="view-version" data-to-tab="goals" '
                  'data-version="%s" data-compare="%s">посмотреть его изменения</button></p>') % (
            esc(names.get(nd[0], "")), esc(names.get(nd[1], "")), esc(nd[0]),
            esc(nd[1] if nd[1] in C.ancestors(wb, nd[0]) else ""))
    owner = a.get("owner") or ""
    stage = stage_line(wb, names)
    # no «<Продукт> <год>» heading (parity №9): the bar names them; the CPO line as the app's
    heading = '<div class="controls product-ident"><span class="score-label pg-owner">%s</span></div>%s' % (
        esc(owner) if owner else "— CPO не указан —",
        ('<p class="pg-note">%s</p>' % esc(stage)) if stage else "")

    def body(goals_html):
        return (heading + notice
                + '<section data-tab-panel="goals" aria-label="%s">%s</section>' % (RU["goals_tab"], goals_html)
                + '<section data-tab-panel="results" aria-label="%s" hidden>%s</section>' % (RU["results_tab"], results_html)
                + '<p class="pg-foot">Страница создана %s из %s. Это статичная страница: после правки книги запустите <code>goalz.py refresh</code>.</p>' % (
                    esc(today.strftime("%d.%m.%Y")), esc(os.path.basename(wb_path))))
    base = "goalz:%s_%s" % (product, year)
    tag = "@" + C.folder_tag(os.path.dirname(os.path.abspath(wb_path)))  # R3: one folder's pages only
    out = {}
    for name, view in views.items():
        goals_html, gcfg = goals[_alone(view)]
        cfg = copy.deepcopy(config)  # each page its own copy (defaults differ)
        if gcfg:
            cfg.update({k: v for k, v in gcfg.items() if k != "defaults"})
            cfg["defaults"] = copy.deepcopy(gcfg["defaults"])
        tab, per = TABS[0][0], period
        if view:
            tab = view.get("tab") or tab
            per = view.get("period") or per
            if view.get("version") and "defaults" in cfg:
                cfg["defaults"].update({"version": view["version"], "compare": view.get("compare"),
                                        "alone": not view.get("compare")})
                cfg["defaults"]["toggles"] = dict(cfg["defaults"].get("toggles", {}), **{
                    "changes": bool(view.get("compare")), "only-changed": bool(view.get("only_changed"))})
        out[name] = page("%s · цели и результаты" % title, [(RU["map"], portfolio_href)], products, years, list(C.PERIODS),
                         available_periods(wb), per, TABS, tab, body(goals_html), state_key=base + ("_" + name if name else "") + tag,
                         config=cfg, year=year_now)
    return out
