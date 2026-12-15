// The one sticky bar of every page, the same as the kit's (goalz-workbook/pages/shell.py):
//   Карта продуктов › <Продукт> ▾ › <год> ▾ › Q1 | Q2 | Q3 | Q4 | FY ……… ЦЕЛИ | РЕЗУЛЬТАТЫ
// On Карта продуктов: Карта продуктов › <год> ▾ › Q1 … FY. Other pages: Карта продуктов ›
// <название> (Правка значений also keeps the product, year and period). Periods the shown goals
// version lacks are greyed (.off, aria-disabled) and never chosen. The page footer (.gz-foot) holds
// the legend and «Данные ▾». Each page keeps its UI state (tab, search, scroll) in one
// localStorage key: "goalz.ui:<page>".
//
// Symbols (DESIGN.md "Symbol registry"), shared with the kit's static pages:
//   ★ ● ◆ ■ semáforo bands (attainment.js SEMA_MARK) · ✓ ◐ ✗ ○ states.

const STATE_MARK = { ok: "✓", partial: "◐", missing: "✗", none: "○" };

// A value went up / down (the kit's symbols.CHANGE_ARROW; escaped, as in LEGEND, so no band glyph slips in).
const CHANGE_ARROW = { up: "\u25b2", down: "\u25bc" };

const PERIODS = ["Q1", "Q2", "Q3", "Q4", "FY"];
const PERIOD_KEYS = { Q1: "1", Q2: "2", Q3: "3", Q4: "4", FY: "Y" };
const MAP_TITLE = "Карта продуктов";
// The app's other pages, by the bar's data-page: their name in the bar and in <title>.
const PAGE_TITLE = { import: "Импорт", edit: "Правка значений", setup: "Настройка", evaluate: "Проверка файла" };
// The legend groups each page uses (the legend shows only those).
const PAGE_LEGEND = { product: ["Светофор", "Чек-лист", "Замечания"], portfolio: ["Чек-лист", "Замечания"], edit: ["Светофор"],
                      evaluate: ["Светофор"] };

const PERIOD_LABEL = q => (Number(q) === 0 ? "FY" : `Q${q}`);
const periodNumber = label => {
  if (label === null || label === undefined || label === "") return null;
  const s = String(label).toUpperCase();
  if (s === "FY" || s === "0") return 0;
  const m = s.match(/^Q?([1-4])$/);
  return m ? Number(m[1]) : null;
};

function productUrl(productId, year, { tab, period, missing } = {}) {
  const q = new URLSearchParams();
  if (tab && tab !== "results") q.set("tab", tab);
  if (period !== undefined && period !== null) q.set("period", PERIOD_LABEL(period));
  if (missing) q.set("missing", missing);  // Карта's one-off filter (R12): rows with that gap
  const qs = q.toString();
  return `${GOALZ_BASE}/product/${productId}/${year}${qs ? "?" + qs : ""}`;
}

const GoalzShell = {
  // The legend, same data as the kit (goalz-workbook/pages/symbols.py LEGEND); a test compares them.
  // Keep it a JSON literal between the markers.
  LEGEND: /* LEGEND:start */ {
    "Светофор": [
      [
        "★",
        "от 1,15"
      ],
      [
        "●",
        "0,98–1,15"
      ],
      [
        "◆",
        "0,85–0,98"
      ],
      [
        "■",
        "до 0,85"
      ]
    ],
    "Чек-лист": [
      [
        "✓",
        "готово"
      ],
      [
        "◐",
        "частично"
      ],
      [
        "✗",
        "нет"
      ],
      [
        "○",
        "пока нечего"
      ]
    ],
    "Изменения между версиями": [
      [
        "удалено",
        "удалено, ничего взамен"
      ],
      [
        "было → стало",
        "текст заменён"
      ],
      [
        "\u25b2",
        "значение выросло"
      ],
      [
        "\u25bc",
        "значение снизилось"
      ],
      [
        "+",
        "значение появилось"
      ],
      [
        "↳",
        "перестроено между версиями — сравните пошагово"
      ]
    ],
    "Строки целиком": [
      [
        "новая",
        "новая строка"
      ],
      [
        "удалена",
        "удалённая строка"
      ],
      [
        "KR было",
        "KR перенесён отсюда (значок ведёт на новое место)"
      ],
      [
        "KR стало",
        "KR перенесён сюда"
      ]
    ],
    "Требует внимания": [
      [
        "⚠",
        "план стал легче, изменилась методика или единица"
      ],
      [
        "?",
        "сопоставлено по похожей формулировке — проверьте, что это та же цель"
      ]
    ],
    "Замечания": [
      [
        "✱",
        "есть замечания: наведите или нажмите, чтобы прочитать"
      ],
      [
        "⚑",
        "проблема в данных"
      ],
      [
        "💬",
        "замечание согласующего"
      ]
    ]
  } /* LEGEND:end */,
  // Per-page UI state, one key per page.
  ui(page) {
    const key = `goalz.ui:${page}`;
    const read = () => {
      try { return JSON.parse(localStorage.getItem(key) || "{}") || {}; } catch (e) { return {}; }
    };
    return {
      get: (k, d) => (k in read() ? read()[k] : d),
      set: (k, v) => {
        const s = read(); s[k] = v;
        try { localStorage.setItem(key, JSON.stringify(s)); } catch (e) { /* full or blocked: forgets */ }
      },
    };
  },

  esc(v) {
    return String(v ?? "").replace(/[&<>"']/g, c =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" }[c]));
  },

  // The last quarter that has ended, as seen from `today`, for the shown year (null: none yet).
  lastClosedPeriod(year, today = new Date()) {
    const y = today.getFullYear();
    const q = Math.floor(today.getMonth() / 3);
    if (year < y) return "Q4";
    if (year === y && q > 0) return `Q${q}`;
    return null;
  },

  // R5: the period a page opens on: the wanted one when the shown version has it, else the last
  // closed quarter when it has that, else its first period; never a greyed one.
  openingPeriod(available, year, wanted) {
    const av = available && available.length ? available : PERIODS;
    if (wanted && av.includes(wanted)) return wanted;
    const closed = GoalzShell.lastClosedPeriod(Number(year));
    return closed && av.includes(closed) ? closed : av[0];
  },

  // Each product's results light for one period ({product id: state}), from /api/status (FY: the
  // year's own results, as the app scores FY). The year is the page's own, for goals and results alike.
  async lights(year, quarter) {
    try {
      const r = await fetch(GOALZ_BASE + `/api/status?year=${year}&quarter=${quarter}&goals_year=${year}`);
      if (!r.ok) return {};
      const data = await r.json();
      return Object.fromEntries((data.products || []).map(p => [p.id, (p.results || {}).state || "none"]));
    } catch (e) { return {}; }
  },

  // The year a product drop-down link opens: the shown year when the product has goals in it, else
  // the product's latest year (as the kit's drop-down does).
  yearFor(product, year) {
    const ys = (product && product.years) || [];
    return !ys.length || ys.includes(Number(year)) ? year : Math.max(...ys);
  },

  // The checklist word of a light (the legend's «Чек-лист» group, as the kit's bar says it).
  lightWord(state) {
    const mark = STATE_MARK[state] || STATE_MARK.none;
    const hit = (GoalzShell.LEGEND["Чек-лист"] || []).find(([m]) => m === mark);
    return hit ? hit[1] : "";
  },

  // ---------------------------------------------------------------- the bar
  // opts: {page, title, product: {id, name}, products: [{id, name, state}], productHref(p),
  //        year, years, yearHref(y) (none: the years are buttons that choose the year here),
  //        periods, available, active, tabs: [[id, label]], tab, on: {period, year, tab},
  //        keys (false: no 1–4 / Y shortcuts), guard() (false: stay — e.g. unsaved edits)}
  bar(opts) {
    const el = document.getElementById("app-bar");
    if (!el) return;
    const esc = GoalzShell.esc;
    const o = Object.assign({ periods: null, tabs: null, on: {} }, opts);
    GoalzShell._bar = o;
    const SEP = '<span class="gz-sep" aria-hidden="true">›</span>';
    const PIPE = '<span class="gz-pipe" aria-hidden="true">|</span>';
    const chain = [o.page === "portfolio"
      ? `<span class="gz-crumb" aria-current="page">${MAP_TITLE}</span>`
      : `<a class="gz-crumb" href="${GOALZ_BASE}/">${MAP_TITLE}</a>`];
    if (o.title) chain.push(`<span class="gz-crumb" aria-current="page">${esc(o.title)}</span>`);
    const drop = (kind, label, aria, items, search = "") =>
      `<div class="gz-drop ${kind}"><button type="button" class="gz-drop-btn" data-drop="${kind}" aria-haspopup="true" ` +
      `aria-expanded="false" aria-controls="gz-drop-${kind}" aria-label="${aria}">${label} ▾</button>` +
      `<div class="gz-drop-menu" id="gz-drop-${kind}" hidden>${search}<ul class="gz-drop-list">${items.join("")}</ul></div></div>`;
    if (o.products) {
      const period = o.active || "";
      const items = o.products.map(p => {
        const light = p.state ? `<span class="gz-light st-${esc(p.state)}"><span aria-hidden="true">` +
          `${STATE_MARK[p.state] || STATE_MARK.none}</span><span class="sr-only">результаты ${esc(period)}: ` +
          `${esc(GoalzShell.lightWord(p.state))}</span></span>` : "";
        const inner = `${light}<span class="gz-drop-name">${esc(p.name)}</span>`;
        return o.product && p.id === o.product.id
          ? `<li data-name="${esc(p.name)}"><a aria-current="page">${inner}</a></li>`
          : `<li data-name="${esc(p.name)}"><a href="${esc(o.productHref(p))}">${inner}</a></li>`;
      });
      const search = '<input type="search" class="gz-drop-search" data-drop-search="product" placeholder="Найти продукт" ' +
        'aria-label="Найти продукт" autocomplete="off">';
      chain.push(drop("product", `<span class="gz-drop-cur">${esc(o.product ? o.product.name : "")}</span>`,
        "Продукт", items, search));
    }
    if (o.years) {
      const cur = String(o.year);
      const items = o.years.map(y => String(y)).map(y => {
        if (o.yearHref) {
          return y === cur ? `<li data-name="${y}"><a aria-current="page">${y}</a></li>`
            : `<li data-name="${y}"><a href="${esc(o.yearHref(Number(y)))}">${y}</a></li>`;
        }
        return `<li data-name="${y}"><button type="button" data-year="${y}" aria-pressed="${y === cur}">${y}</button></li>`;
      });
      chain.push(drop("year", `<span class="gz-drop-cur">${esc(cur)}</span>`, "Год", items));
    }
    let pers = "";
    if (o.periods) {
      const av = o.available && o.available.length ? o.available : o.periods;
      pers = SEP + '<div class="gz-periods" role="group" aria-label="Период (клавиши 1–4, Y)">' + o.periods.map(p => {
        const off = !av.includes(p);
        return `<button type="button" data-period="${p}"${off ? ' class="off" aria-disabled="true"' : ""} ` +
          `aria-pressed="${p === o.active && !off}" aria-keyshortcuts="${PERIOD_KEYS[p] || ""}">${p}</button>`;
      }).join(PIPE) + "</div>";
    }
    const tabs = o.tabs ? '<div class="gz-tabs" role="tablist" aria-label="Вкладки">' + o.tabs.map(([t, label]) =>
      `<button type="button" role="tab" data-tab="${t}" aria-selected="${t === o.tab}">${esc(label)}</button>`).join(PIPE) +
      "</div>" : "";
    // a re-drawn bar (new data, lights) keeps an open drop-down open and the search box focused
    const open = el.querySelector('[data-drop][aria-expanded="true"]');
    const openKind = open ? open.getAttribute("data-drop") : null;
    const searching = document.activeElement && document.activeElement.matches &&
      document.activeElement.matches(".gz-bar input[data-drop-search]");
    el.classList.add("gz-bar");
    el.innerHTML = `<div class="gz-bar-in"><nav class="gz-chain" aria-label="${MAP_TITLE}">${chain.join(SEP)}</nav>` +
      `${pers}${tabs}</div>`;
    const search = GoalzShell.ui(o.page).get("search", {});
    el.querySelectorAll("input[data-drop-search]").forEach(inp => {
      inp.value = search[inp.getAttribute("data-drop-search")] || "";
      GoalzShell._filterDrop(inp);
    });
    if (openKind) {
      const b = el.querySelector(`[data-drop="${openKind}"]`);
      if (b) GoalzShell._setDrop(b, true, searching);
    }
    if (!el.dataset.wired) GoalzShell._wireBar(el);
  },

  _filterDrop(inp) {
    const q = inp.value.trim().toLowerCase();
    inp.closest(".gz-drop").querySelectorAll("li[data-name]").forEach(li => {
      li.hidden = !!q && !li.getAttribute("data-name").toLowerCase().includes(q);
    });
  },

  _setDrop(btn, open, focusSearch = true) {
    btn.setAttribute("aria-expanded", String(open));
    const menu = document.getElementById(btn.getAttribute("aria-controls"));
    if (menu) menu.hidden = !open;
    const inp = open && menu && focusSearch ? menu.querySelector("input[data-drop-search]") : null;
    if (inp) inp.focus();
  },

  _closeDrops(el) {
    el.querySelectorAll('[data-drop][aria-expanded="true"]').forEach(b => GoalzShell._setDrop(b, false));
  },

  _wireBar(el) {
    el.dataset.wired = "1";
    const o = () => GoalzShell._bar || { on: {} };
    const may = () => !o().guard || o().guard();
    const choose = p => {
      const b = el.querySelector(`.gz-periods [data-period="${p}"]`);
      if (!b || b.getAttribute("aria-disabled") === "true") return; // the shown goals version lacks it
      if (b.getAttribute("aria-pressed") === "true" || !o().on.period) return;
      if (may()) o().on.period(p);
    };
    el.addEventListener("click", e => {
      const drop = e.target.closest("[data-drop]");
      if (drop) {
        const open = drop.getAttribute("aria-expanded") !== "true";
        GoalzShell._closeDrops(el);
        GoalzShell._setDrop(drop, open);
        return;
      }
      const link = e.target.closest(".gz-drop-menu a[href]");
      if (link) { if (!may()) e.preventDefault(); return; } // another product / year
      const t = e.target.closest("[data-period],[data-tab],[data-year]");
      if (!t) return;
      if (t.hasAttribute("data-period")) choose(t.getAttribute("data-period"));
      else if (t.hasAttribute("data-tab") && o().on.tab) o().on.tab(t.getAttribute("data-tab"));
      else if (t.hasAttribute("data-year") && o().on.year) {
        GoalzShell._closeDrops(el);
        if (may()) o().on.year(Number(t.getAttribute("data-year")));
      }
    });
    el.addEventListener("input", e => {
      const inp = e.target;
      if (!inp.matches("input[data-drop-search]")) return;
      const ui = GoalzShell.ui(o().page);
      ui.set("search", Object.assign(ui.get("search", {}), { [inp.getAttribute("data-drop-search")]: inp.value }));
      GoalzShell._filterDrop(inp);
    });
    document.addEventListener("click", e => {
      if (!e.target.closest("#app-bar .gz-drop")) GoalzShell._closeDrops(el);
    });
    document.addEventListener("keydown", e => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === "Escape") { GoalzShell._closeDrops(el); return; }
      if (o().keys === false) return;
      const t = e.target;
      if (t && (["INPUT", "SELECT", "TEXTAREA"].includes(t.tagName) || t.isContentEditable)) return;
      const p = { 1: "Q1", 2: "Q2", 3: "Q3", 4: "Q4", y: "FY", Y: "FY" }[e.key];
      if (p) choose(p);
    });
  },

  // ---------------------------------------------------------------- the footer
  // «Данные ▾» links carry the current product, year and period, so the page opens on what the
  // user was just looking at.
  dataLinks() {
    const s = goalzState.read({ productId: null, year: new Date().getFullYear(), quarter: 1 });
    const q = s.productId ? `?product=${s.productId}&year=${s.year}&period=${PERIOD_LABEL(s.quarter)}` : "";
    return [
      ["Импорт", GOALZ_BASE + "/import"],
      ["Проверить файл", GOALZ_BASE + "/evaluate" + q],
      ["Значения", GOALZ_BASE + "/edit" + q],
      ["Настройка", GOALZ_BASE + "/admin" + q],
      // A download, not a page: every product of the year, one sheet each.
      ["Выгрузить год в Excel", GOALZ_BASE + `/api/export.xlsx?year=${s.year}`],
    ];
  },

  dataMenu(current) {
    const wrap = document.createElement("div");
    wrap.className = "gz-drop data";
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "gz-drop-btn";
    btn.id = "data-menu-btn";
    btn.setAttribute("aria-haspopup", "true");
    btn.setAttribute("aria-expanded", "false");
    btn.setAttribute("aria-controls", "data-menu");
    btn.textContent = "Данные ▾";
    const list = document.createElement("ul");
    list.id = "data-menu";
    list.className = "gz-drop-menu gz-drop-list";
    list.setAttribute("role", "menu");
    list.setAttribute("aria-labelledby", "data-menu-btn");
    list.hidden = true;
    const links = () => {
      list.innerHTML = GoalzShell.dataLinks().map(([label, href]) =>
        `<li role="none"><a role="menuitem" href="${href}"` +
        `${current === label ? ' aria-current="page"' : ""}>${label}</a></li>`).join("");
    };
    const close = (focusButton) => {
      list.hidden = true;
      btn.setAttribute("aria-expanded", "false");
      if (focusButton) btn.focus();
    };
    const open = () => {
      links();
      list.hidden = false;
      btn.setAttribute("aria-expanded", "true");
      const first = list.querySelector("a");
      if (first) first.focus();
    };
    btn.addEventListener("click", () => (list.hidden ? open() : close(false)));
    btn.addEventListener("keydown", e => {
      if (e.key === "ArrowDown") { e.preventDefault(); open(); }
    });
    list.addEventListener("keydown", e => {
      const items = [...list.querySelectorAll("a")];
      const i = items.indexOf(document.activeElement);
      if (e.key === "Escape") { e.preventDefault(); close(true); }
      else if (e.key === "ArrowDown") { e.preventDefault(); (items[i + 1] || items[0]).focus(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); (items[i - 1] || items[items.length - 1]).focus(); }
    });
    document.addEventListener("keydown", e => { if (e.key === "Escape" && !list.hidden) close(true); });
    document.addEventListener("click", e => { if (!wrap.contains(e.target)) close(false); });
    wrap.append(btn, list);
    return wrap;
  },

  // The moved / split / merged icon, the kit's MOVED_ICON_SVG (goalz-workbook/pages/symbols.py; a test compares).
  MOVED_ICON_SVG: '<svg class="mv-svg" width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" focusable="false">' +
    '<circle cx="8" cy="8" r="6.75" fill="none" stroke="currentColor" stroke-width="1.5"/>' +
    '<path d="M4.75 8H11M8.5 5.5 11 8 8.5 10.5" fill="none" stroke="currentColor" stroke-width="1.5" ' +
    'stroke-linecap="round" stroke-linejoin="round"/></svg>',

  // Live samples of the track-changes marks, as the kit's legend draws them (pages/legend.py _samples).
  changeSamples() {
    const sr = w => `<span class="sr-only">${w} </span>`;
    const icon = GoalzShell.MOVED_ICON_SVG;
    return {
      "удалено": `<del class="tc tc-del">${sr("удалено")}текст</del>`,
      "было → стало": `<del class="tc tc-old">${sr("было")}старое</del> <ins class="tc tc-text">${sr("стало")}новое</ins>`,
      [CHANGE_ARROW.up]: `<del class="tc tc-old">${sr("было")}9</del> <span class="nw"><ins class="tc tc-up">${sr("стало")}12</ins>` +
        `<span class="tc-arrow" aria-hidden="true">${CHANGE_ARROW.up}</span></span>`,
      [CHANGE_ARROW.down]: `<del class="tc tc-old">${sr("было")}12</del> <span class="nw"><ins class="tc tc-down">${sr("стало")}9</ins>` +
        `<span class="tc-arrow" aria-hidden="true">${CHANGE_ARROW.down}</span></span>`,
      "+": `<ins class="tc tc-added">${sr("добавлено")}10</ins>`,
      "новая": '<span class="lg-row lg-row-new"><span class="badge badge-new">новая</span>KR</span>',
      "удалена": `<span class="lg-row lg-row-removed"><span class="badge badge-removed">удалена</span><del class="tc tc-del">${sr("удалено")}KR</del></span>`,
      "KR было": `<span class="lg-row lg-row-moved-from">${icon} <del class="tc tc-moved">KR</del></span>`,
      "KR стало": `<span class="lg-row lg-row-moved-to">${icon} KR</span>`,
    };
  },

  // The legend (the kit's pages/legend.py markup) with only the groups the page uses, in the legend's
  // order. ↳ (compare step by step) is the report's only: the app has no version compare.
  legendHtml(groups) {
    const esc = GoalzShell.esc;
    const bands = { "★": "green", "●": "grey", "◆": "orange", "■": "red" };
    const changes = GoalzShell.changeSamples();
    const sample = (group, mark) => (group === "Светофор"
      ? `<span class="pg-band band-${bands[mark] || "grey"}">${esc(mark)}</span>`
      : mark === "✱" ? `<span class="iss iss-note">${esc(mark)}</span>` : changes[mark] || esc(mark));
    const order = Object.keys(GoalzShell.LEGEND);
    const html = [...new Set(groups || [])].filter(g => GoalzShell.LEGEND[g])
      .sort((a, b) => order.indexOf(a) - order.indexOf(b)).map(g =>
      `<section class="lg-group"><h3>${esc(g)}</h3><div class="lg-grid">` +
      GoalzShell.LEGEND[g].filter(([mark]) => mark !== "↳").map(([mark, words]) =>
        `<div class="lg-item"><span class="lg-sample">${sample(g, mark)}</span><span>${esc(words)}</span></div>`).join("") +
      "</div></section>").join("");
    return html ? `<footer class="pg-legend" id="legend" aria-label="Легенда"><h2>Легенда</h2>${html}</footer>` : "";
  },

  // After a page draws its data: the legend adds the track-changes groups when the page shows app
  // edits («изменено в приложении»), as the kit's legend shows the marks a page contains.
  refreshLegend(page) {
    const foot = document.querySelector(".gz-foot");
    if (!foot) return;
    const shown = sel => [...document.querySelectorAll(sel)].some(el => !el.closest(".pg-legend"));
    const groups = [...(PAGE_LEGEND[page] || [])];
    if (shown(".tc")) groups.push("Изменения между версиями");
    if (shown(".row-new, .row-removed, .row-moved-from, .row-moved-to")) groups.push("Строки целиком");
    const html = GoalzShell.legendHtml(groups);
    const old = foot.querySelector("footer.pg-legend");
    if (old) old.remove();
    if (html) foot.insertAdjacentHTML("afterbegin", html);
  },

  // The page footer: the legend, then «Данные ▾»; at the end of the page's content.
  footer(page) {
    const foot = document.createElement("div");
    foot.className = "gz-foot";
    foot.innerHTML = GoalzShell.legendHtml(PAGE_LEGEND[page]);
    const links = document.createElement("div");
    links.className = "gz-foot-links";
    const current = { import: "Импорт", edit: "Значения", setup: "Настройка", evaluate: "Проверить файл" }[page];
    links.appendChild(GoalzShell.dataMenu(current));
    foot.appendChild(links);
    (document.querySelector(".wrap") || document.body).appendChild(foot);
  },

  // The bar's height feeds `--bar-h`, so sticky table headers sit right under it
  // however the bar wraps (a narrow window wraps it onto two lines).
  trackHeight(bar) {
    const set = () => document.documentElement.style.setProperty("--bar-h", bar.offsetHeight + "px");
    set();
    if (window.ResizeObserver) new ResizeObserver(set).observe(bar);
    window.addEventListener("resize", set);
  },

  // Scroll position per page, restored once the page has drawn its content.
  keepScroll(page) {
    const ui = GoalzShell.ui(page);
    let t = null;
    window.addEventListener("scroll", () => {
      clearTimeout(t);
      t = setTimeout(() => ui.set("scroll", Math.round(window.scrollY)), 150);
    }, { passive: true });
    const y = ui.get("scroll", 0);
    if (y) {
      // Content arrives asynchronously; try again until the page is tall enough.
      let tries = 0;
      const go = () => {
        if (document.documentElement.scrollHeight - window.innerHeight >= y || tries > 20) {
          window.scrollTo(0, y);
          return;
        }
        tries += 1;
        setTimeout(go, 100);
      };
      setTimeout(go, 50);
    }
  },

  mount() {
    const bar = document.getElementById("app-bar");
    if (!bar) return;
    const page = bar.dataset.page || "page";
    // The product page, Карта продуктов and Правка значений draw their bar from their data.
    if (PAGE_TITLE[page] && page !== "edit") GoalzShell.bar({ page, title: PAGE_TITLE[page] });
    GoalzShell.footer(page);
    GoalzShell.trackHeight(bar);
    GoalzShell.keepScroll(page);
  },
};

// Data-menu links (/edit?product=7&year=2026&period=Q3) hand the selection over
// once: it is saved to the shared goalz.* keys and dropped from the URL, so a
// later change on the page is not undone by a refresh.
(function adoptLinkSelection() {
  if (appPath().startsWith("/product")) return;
  const q = new URLSearchParams(location.search);
  if (!q.has("product") && !q.has("period")) return;
  goalzState.save(goalzState.read({ productId: null, year: new Date().getFullYear(), quarter: 1 }));
  ["product", "year", "period"].forEach(k => q.delete(k));
  const rest = q.toString();
  history.replaceState(null, "", location.pathname + (rest ? "?" + rest : "") + location.hash);
})();

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", () => GoalzShell.mount());
} else {
  GoalzShell.mount();
}
