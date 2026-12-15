// Import page: one file can carry many products, so it is three steps —
// map books to products, review the diff, then apply. The parsed payload lives
// here in the browser between steps; the server keeps no state.
const st = {
  books: [],        // parsed books, exactly as returned by analyze
  products: [],     // existing products, for the "map to existing" picker
  decisions: {},    // group_key -> {action, product_id, year, name, cpo_name, mode}
  coverage: {},     // product id -> year -> period -> {krs, results}: what is already there
  preview: null,
};

const esc = s => String(s ?? "").replace(/[&<>"']/g, c =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" }[c]));

// PERIOD_LABEL comes from shell.js (loaded first on every page).

function show(id, visible) {
  document.getElementById(id).hidden = !visible;
}

function setError(message) {
  const el = document.getElementById("dz-error");
  el.textContent = message || "";
  el.hidden = !message;
}

function setHint(text) {
  document.getElementById("step-hint").textContent = text;
}

// --- step 1: what the file holds, and a proposed decision per product ----

// How the file was split into products, in the source's own column names.
const BASIS = {
  company: "Компания",
  person: "ФИО",
  tab_no: "Табельный номер",
  product: "Название продукта",
  owner: "участник",
};

// Russian plural: plural(5, "продукт", "продукта", "продуктов") → «5 продуктов».
const plural = (n, one, few, many) => {
  const a = Math.abs(n) % 100, b = a % 10;
  const word = a > 10 && a < 20 ? many : b === 1 ? one : b > 1 && b < 5 ? few : many;
  return `${n} ${word}`;
};
const KR = n => plural(n, "ключевой результат", "ключевых результата", "ключевых результатов");
const GOALS = n => plural(n, "цель", "цели", "целей");
const PRODUCTS = n => plural(n, "продукт", "продукта", "продуктов");

function countMetrics(book) {
  return book.goals.reduce((n, g) => n + g.metrics.length, 0);
}

function periodsLabel(book, year) {
  return (book.periods || []).map(p => PERIOD_LABEL(String(p))).join(", ") + ` ${year}`;
}

// Weights are validated per period; only a period that does not add up to 100 is
// worth a line (a balanced file says nothing).
function weightIssues(book) {
  return Object.entries(book.weight_sums || {})
    .filter(([, sum]) => sum === null || Math.abs(Number(sum) - 100) > 0.05)
    .map(([period, sum]) => `${PERIOD_LABEL(period)}: сумма весов ${fmtFixed(sum, 2)}, а не 100`);
}

// What the chosen product already holds for the periods this file brings.
function existing(book, d) {
  if (d.action !== "map" || !d.product_id || book.kind === "kit") return null;
  const years = (st.coverage || {})[String(d.product_id)] || {};
  const per = years[String(d.year)] || {};
  const hits = (book.periods || []).map(String).filter(p => per[p]);
  if (!hits.length) return null;
  const krs = Math.max(...hits.map(p => per[p].krs));
  const results = Math.max(...hits.map(p => per[p].results));
  return { periods: hits.map(PERIOD_LABEL).join(", "), krs, results };
}

function productName(id) {
  const p = st.products.find(x => x.id === id);
  return p ? p.name : `#${id}`;
}

// Why the proposal is what it is, in one line.
function reason(book, d) {
  const s = book.suggestion || {};
  if (d.action === "skip") return { tone: "muted", text: "Не загружается." };
  if (d.action === "map") {
    if (d.product_id === s.candidate_id) return { tone: "ok", text: "Похожее название; вы подтвердили." };
    if (d.product_id !== s.product_id) return { tone: "muted", text: "Ваш выбор." };
    if (s.basis === "remembered") return { tone: "ok", text: "Вы уже связывали эту группу с этим продуктом." };
    if (s.basis === "name") return { tone: "ok", text: "То же название, что у вашего продукта." };
    if (s.basis === "cpo") return { tone: "ok", text: `${book.cpo_name} уже ведёт ${productName(d.product_id)}.` };
    return { tone: "muted", text: "Ваш выбор." };
  }
  if (s.basis === "similar" && s.candidate_id) {
    return { tone: "ask", text: `Похоже на ${s.candidate_name}.`, use: s.candidate_id, useName: s.candidate_name };
  }
  return { tone: "muted", text: "Продукта с таким названием ещё нет, поэтому предложен новый." };
}

function radio(name, value, current, label, extra = "") {
  const id = `${name}-${value}`;
  return `<input type="radio" class="seg-input" name="${name}" id="${id}" value="${value}"` +
    `${current === value ? " checked" : ""}${extra}><label class="seg-btn" for="${id}">${label}</label>`;
}

function decisionCell(book, i) {
  const d = st.decisions[book.group_key];
  const key = esc(book.group_key);
  const seg = `<div class="seg" role="radiogroup" aria-label="Куда загрузить ${esc(book.suggested_name)}">` +
    radio(`act-${i}`, "map", d.action, "Существующий продукт", ` data-key="${key}" data-role="act"`) +
    radio(`act-${i}`, "create", d.action, "Новый продукт", ` data-key="${key}" data-role="act"`) +
    radio(`act-${i}`, "skip", d.action, "Пропустить", ` data-key="${key}" data-role="act"`) + `</div>`;
  let target = "";
  if (d.action === "map") {
    const options = st.products.map(p =>
      `<option value="${p.id}"${d.product_id === p.id ? " selected" : ""}>${esc(p.name)}</option>`).join("");
    target = `<select class="field pid" data-key="${key}" aria-label="Существующий продукт">${options}</select>`;
  } else if (d.action === "create") {
    target = `<input class="field newname" data-key="${key}" value="${esc(d.name)}" ` +
      `aria-label="Название нового продукта" spellcheck="false">`;
  }
  const r = reason(book, d);
  const use = r.use
    ? ` <button type="button" class="link-btn use-it" data-key="${key}" data-pid="${r.use}">Взять ${esc(r.useName)}</button>` : "";
  // two groups of one file going into the same product is allowed, but should be seen
  const others = d.action === "map" ? st.books.filter(b => b !== book &&
    st.decisions[b.group_key].action === "map" && st.decisions[b.group_key].product_id === d.product_id) : [];
  const shared = others.length
    ? `<div class="why why-ask">${plural(others.length + 1, "группа", "группы", "групп")} из файла идут в ${esc(productName(d.product_id))}: ` +
      `${esc([book, ...others].map(b => b.suggested_name).join(", "))}.</div>` : "";
  return `${seg}<div class="target">${target}</div>` +
    `<div class="why why-${r.tone}">${esc(r.text)}${use}</div>${shared}`;
}

function dataCell(book, i) {
  const d = st.decisions[book.group_key];
  const key = esc(book.group_key);
  if (d.action === "skip") return "";
  if (book.kind === "kit") {
    return `<p class="data-note">Книга целей задаёт план своих периодов; ` +
      `на проверке видно каждое изменение.</p>`;
  }
  if (d.action === "create") {
    return `<p class="data-note">Новый продукт: добавляется всё из файла.</p>`;
  }
  const ex = existing(book, d);
  const when = periodsLabel(book, d.year);
  if (!ex) {
    return `<p class="data-note">У продукта ${esc(productName(d.product_id))} ещё нет данных за ${esc(when)}: ` +
      `цели из файла добавятся.</p>`;
  }
  const what = `${KR(ex.krs)}, с фактом — ${ex.results}`;
  const explain = d.mode === "replace"
    ? `За ${esc(when)} останется ровно то, что в файле. Ключевые результаты, которых в нём нет, теряют значения за ${esc(ex.periods)} (и удаляются, если ничего не осталось); значения за ${esc(ex.periods)}, введённые вручную, заменяются.`
    : `Изменённые значения обновляются, новые ключевые результаты добавляются. Ничего не удаляется: то, чего в файле нет или что в нём пусто, остаётся.`;
  return `<p class="data-has">У продукта <b>${esc(productName(d.product_id))}</b> уже есть ${esc(ex.periods)} ${d.year}: ${esc(what)}.</p>` +
    `<div class="seg seg-sm" role="radiogroup" aria-label="Что сделать с данными за ${esc(ex.periods)}">` +
    radio(`mode-${i}`, "merge", d.mode, "Обновить и добавить", ` data-key="${key}" data-role="mode"`) +
    radio(`mode-${i}`, "replace", d.mode, `Заменить ${esc(ex.periods)}`, ` data-key="${key}" data-role="mode"`) +
    `</div><p class="data-note">${explain}</p>`;
}

// Which column named this group, and who is behind it.
function basisLine(book, who) {
  if (book.kind === "kit") return `книга целей · ${kitState(book)}`;
  const col = BASIS[book.grouped_by] || book.grouped_by;
  if (book.grouped_by === "company") return `Компания` + (book.cpo_name ? ` · ${book.cpo_name}` : "") + (who ? `, ${who}` : "");
  if (book.grouped_by === "person") return `ФИО · в этих строках нет компании`;
  if (book.grouped_by === "tab_no") return `Табельный номер · в этих строках нет компании и ФИО`;
  return col;
}

function sourceCell(book) {
  const d = st.decisions[book.group_key];
  const people = (book.people || []).filter(p => p !== book.suggested_name && p !== book.cpo_name);
  const who = book.grouped_by === "company" && people.length
    ? people.slice(0, 2).join(", ") + (people.length > 2 ? ` +${people.length - 2}` : "") : "";
  const facts = [
    GOALS(book.goals.length),
    KR(countMetrics(book)),
  ];
  const draft = book.draft && book.kind !== "kit"
    ? `<label class="kit-tick"><input type="checkbox" class="accept-draft" data-key="${esc(book.group_key)}"` +
      `${d.accept_draft ? " checked" : ""}> Загрузить, хотя цели не согласованы в системе целей</label>` : "";
  const issues = [...weightIssues(book), ...book.warnings];
  return `
    <div class="src-name">${esc(book.suggested_name)}</div>
    <div class="src-basis">${esc(basisLine(book, who))}</div>
    <div class="src-facts">${facts.join(" · ")} ·
      <label class="period-year">${esc((book.periods || []).map(p => PERIOD_LABEL(String(p))).join(", "))}
        <input class="yr num" data-key="${esc(book.group_key)}" value="${d.year}" inputmode="numeric" aria-label="Год"></label>
      ${book.draft && book.kind !== "kit" ? '<span class="draft-tag">не согласованы</span>' : ""}
    </div>
    ${draft}
    ${issues.length ? `<details class="src-issues"><summary>${plural(issues.length, "замечание", "замечания", "замечаний")} по этой группе</summary>` +
      issues.map(w => `<div>${esc(w)}</div>`).join("") + `</details>` : ""}`;
}

function renderSummary() {
  const books = st.books;
  const file = st.file ? st.file.name : "файле";
  document.getElementById("match-title").textContent =
    `${PRODUCTS(books.length)} в ${file}`;

  const kinds = {};
  books.forEach(b => { kinds[b.grouped_by] = (kinds[b.grouped_by] || 0) + 1; });
  const krs = books.reduce((n, b) => n + countMetrics(b), 0);
  let basis;
  if (books.every(b => b.kind === "kit")) {
    basis = "Книга целей, прочитанная набором.";
  } else {
    const main = kinds.company ? "Сгруппировано по столбцу Компания" : "Сгруппировано по столбцу " + (BASIS[Object.keys(kinds)[0]] || "участник");
    const rest = Object.entries(kinds).filter(([k]) => k !== "company" && kinds.company)
      .map(([k, n]) => `${n} по столбцу ${BASIS[k] || k}`);
    basis = main + (rest.length ? `; строки без компании: ${rest.join(", ")}` : "") +
      `. Всего ${KR(krs)}.`;
  }
  document.getElementById("match-basis").textContent = basis;

  const t = { map: 0, create: 0, skip: 0, replace: 0, existing: 0 };
  books.forEach(b => {
    const d = st.decisions[b.group_key];
    t[d.action] += 1;
    if (existing(b, d)) { t.existing += 1; if (d.mode === "replace") t.replace += 1; }
  });
  const parts = [];
  if (t.map) parts.push(`${t.map} в существующие продукты`);
  if (t.create) parts.push(plural(t.create, "новый", "новых", "новых"));
  if (t.skip) parts.push(`пропущено: ${t.skip}`);
  document.getElementById("match-plan").innerHTML =
    `Предложено: ${esc(parts.join(" · "))}.` +
    (t.existing ? ` <span class="plan-note">Уже есть данные за эти периоды: ${PRODUCTS(t.existing)}` +
      ` (${t.replace ? `заменить — ${t.replace}, обновить — ${t.existing - t.replace}` : "все обновляются, ничего не удаляется"}).</span>` : "");
  const go = t.map + t.create;
  document.getElementById("match-tally").textContent = go
    ? `К загрузке: ${PRODUCTS(go)}` + (t.skip ? ` · пропущено: ${t.skip}` : "")
    : "Всё пропущено";
  document.getElementById("to-review").disabled = !go;
}

function renderBooks() {
  const list = document.getElementById("books");
  list.innerHTML = st.books.map((book, i) => {
    const d = st.decisions[book.group_key];
    return `<li class="match-row${d.action === "skip" ? " is-skipped" : ""}" data-key="${esc(book.group_key)}">
      <div class="col-src">${sourceCell(book)}</div>
      <div class="col-arrow" aria-hidden="true">→</div>
      <div class="col-dec">${decisionCell(book, i)}</div>
      <div class="col-data">${dataCell(book, i)}</div>
    </li>`;
  }).join("");
  renderSummary();
  wireBookInputs();
}

function rerender(focusSelector) {
  renderBooks();
  saveState();
  if (focusSelector) {
    const el = document.querySelector(focusSelector);
    if (el) el.focus();
  }
}

function wireBookInputs() {
  const list = document.getElementById("books");
  list.querySelectorAll("input[data-role=act]").forEach(r => r.addEventListener("change", () => {
    const d = st.decisions[r.dataset.key];
    d.action = r.value;
    if (d.action === "map" && !d.product_id) d.product_id = (st.products[0] || {}).id || null;
    rerender(`#${r.id}`);
  }));
  list.querySelectorAll("input[data-role=mode]").forEach(r => r.addEventListener("change", () => {
    st.decisions[r.dataset.key].mode = r.value;
    rerender(`#${r.id}`);
  }));
  list.querySelectorAll(".pid").forEach(sel => sel.addEventListener("change", () => {
    st.decisions[sel.dataset.key].product_id = Number(sel.value);
    st.decisions[sel.dataset.key].mode = "merge";
    rerender();
  }));
  list.querySelectorAll(".newname").forEach(input => input.addEventListener("change", () => {
    st.decisions[input.dataset.key].name = input.value.trim() || input.defaultValue;
    saveState();
  }));
  list.querySelectorAll(".accept-draft").forEach(box => box.addEventListener("change", () => {
    st.decisions[box.dataset.key].accept_draft = box.checked;
    saveState();
  }));
  list.querySelectorAll(".use-it").forEach(btn => btn.addEventListener("click", () => {
    const d = st.decisions[btn.dataset.key];
    d.action = "map"; d.product_id = Number(btn.dataset.pid); d.mode = "merge";
    rerender();
  }));
  list.querySelectorAll(".yr").forEach(input => input.addEventListener("change", () => {
    const year = Number(input.value);
    if (Number.isInteger(year) && year > 1990 && year < 2200) {
      st.decisions[input.dataset.key].year = year;
      rerender();
    } else {
      input.value = st.decisions[input.dataset.key].year;
    }
  }));
  list.querySelectorAll(".src-issues").forEach(det => det.addEventListener("toggle", () => {
    const key = det.closest(".match-row").dataset.key;
    const open = new Set(st.openNotes || []);
    if (det.open) open.add(key); else open.delete(key);
    st.openNotes = [...open];
    saveState();
  }));
  (st.openNotes || []).forEach(key => {
    const row = [...list.children].find(li => li.dataset.key === key);
    const det = row && row.querySelector(".src-issues");
    if (det) det.open = true;
  });
}

// The proposal: a remembered or same-name product is taken; otherwise a new
// product named after the group. A product that already has the period is
// updated, never replaced, until the user says so.
function defaultDecision(book) {
  const suggested = book.suggestion.product_id;
  return {
    action: suggested ? "map" : "create",
    product_id: suggested || null,
    year: book.year || new Date().getFullYear(),
    // a bare personnel number makes a poor product name
    name: (book.grouped_by === "tab_no" ? `Табельный номер ${book.suggested_name}` : book.suggested_name) || "",
    cpo_name: book.cpo_name || "",
    accept_draft: false,
    mode: "merge",
  };
}

// --- step 2: review ------------------------------------------------------

// The server names a change by its field code ("Q1 weight", "Y target", "name"); the page says it
// in Russian. Period codes stay Latin (Q1…Q4, FY).
const FIELD_WORDS = {
  weight: "вес", target: "план", result: "факт", imported_attainment: "выполнение из файла",
  agreed: "согласованное выполнение", agreed_reason: "причина согласованного выполнения",
  min_value: "минимум шкалы", max_value: "максимум шкалы", min_coef: "коэффициент минимума",
  target_coef: "коэффициент плана", max_coef: "коэффициент максимума",
  name: "название", goal: "цель", objective: "цель", unit: "единица", direction: "направление",
  methodology: "методика", reference_comments: "комментарий", kr_type: "тип KR",
  start_value: "начальное значение", "in semaforo": "в светофоре", "re-pointed": "новый ID в книге целей",
  "scoring rules": "правила расчёта",
};
function fieldLabel(code) {
  const m = /^(Q[1-4]|Y|FY|period) (.+)$/.exec(code || "");
  if (m) {
    const period = m[1] === "Y" ? "FY" : m[1] === "period" ? "период" : m[1];
    return `${period} · ${FIELD_WORDS[m[2]] || m[2]}`;
  }
  return FIELD_WORDS[code] || code;
}
const VALUE_WORDS = { higher_better: "больше — лучше", lower_better: "меньше — лучше", true: "да", false: "нет" };
const valueText = v => (typeof v === "boolean" || v in VALUE_WORDS) ? VALUE_WORDS[String(v)] : v;
const STATUS_WORDS = { new: "новый", changed: "изменён", unchanged: "без изменений", existing: "есть" };

// One change, shown like the kit's compare page: the old value struck through,
// the new one marked, and ▲ ▼ when a number went up or down (DESIGN.md --chg-*).
function changeLine(c) {
  const none = v => v === null || v === undefined || v === "";
  const isNum = v => typeof v === "number";
  // numbers may come as text ("15.0000" from a stored column): show them as numbers
  const num = v => (typeof v === "string" && /^-?\d+(\.\d+)?$/.test(v.trim())) ? Number(v) : v;
  const from = num(valueText(c.from)), to = num(valueText(c.to));
  let body;
  if (none(from)) {
    body = `<ins class="tc tc-added">${esc(to)}</ins>`;
  } else if (none(to)) {
    body = `<del class="tc tc-del">${esc(from)}</del>`;
  } else if (isNum(from) && isNum(to)) {
    const up = to > from;
    body = `<del class="tc tc-old">${esc(fmtVal(from))}</del> <span class="nw">` +
      `<ins class="tc tc-${up ? "up" : "down"}">${esc(fmtVal(to))}</ins>` +
      `<span class="tc-arrow" aria-label="${up ? "больше" : "меньше"}">${up ? "▲" : "▼"}</span></span>`;
  } else {
    body = `<del class="tc tc-old">${esc(from)}</del> <ins class="tc tc-text">${esc(to)}</ins>`;
  }
  return `<div class="chg"><span class="chg-field">${esc(fieldLabel(c.field))}</span> ${body}</div>`;
}

function metricBlock(m) {
  const flags = [
    m.direction_recognized ? "" : "шкала не распознана — считается обычной (больше — лучше)",
    ...(m.conflicts || []).map(c => `строки расходятся: ${fieldLabel(c.field)}`),
  ].filter(Boolean);
  return `
    <div class="rev-metric rev-${m.status}">
      <div class="rev-metric-head">
        <span class="rev-status rev-badge-${m.status}">${esc(STATUS_WORDS[m.status] || m.status)}</span>
        <b>${esc(m.name)}</b>
        <span class="score-label">${esc(m.source_goal)}</span>
      </div>
      ${flags.map(f => `<div class="score-label rev-flag">⚑ ${esc(f)}</div>`).join("")}
      ${(m.changes || []).map(changeLine).join("")}
    </div>`;
}

// A goal workbook's goals by date, never by version code: «утверждены 14.02.2026» or «черновик».
function kitState(book) {
  const a = book.approval || {};
  if (a.approved && !a.draft) {
    const d = (a.signed_date || "").split("-");
    return d.length === 3 ? `утверждены ${d[2]}.${d[1]}.${d[0]}` : "утверждены";
  }
  return "черновик";
}

// Goal workbook snapshots: approval, rules and drafts (the correction is an ordinary
// RUN line, R7), and the explicit tick a draft needs before it can be applied.
function kitBlock(entry) {
  const k = entry.kit;
  if (!k) return "";
  const d = st.decisions[entry.group_key];
  const lines = [`<div><b>${esc(k.approval)}</b></div>`];
  lines.push(`<div class="score-label">Правила расчёта: ${esc(k.rules)}</div>`);
  if (k.rules_diff) {
    lines.push(changeLine({ field: "scoring rules", from: k.rules_diff.from, to: k.rules_diff.to }));
  }
  if (k.draft_periods.length) {
    lines.push(`<div class="book-warning">Черновик за ${esc(k.draft_periods.join(", "))}: ` +
      `эти цели не утверждены; на странице продукта эти периоды будут помечены «черновик».</div>`);
  }
  if (k.older_approval) lines.push(`<div class="book-warning">⚑ ${esc(k.older_approval)}</div>`);
  if (k.draft) {
    lines.push(`<label class="kit-tick"><input type="checkbox" class="accept-draft" ` +
      `data-key="${esc(entry.group_key)}"${d.accept_draft ? " checked" : ""}> ` +
      `загрузить черновик (цели не утверждены)</label>`);
  }
  return `<div class="rev-kit">${lines.join("")}</div>`;
}

// Values changed in the app that this import would write over. For each the owner keeps the app's
// value or takes the file's (default: the file's); the choice travels to apply as keep_app.
function keptSet() {
  return new Set(st.keep || []);
}

// A change the owner can choose about: not an objective apply cannot keep deleted (it says why).
const choosable = c => c.keepable !== false;

function appChangesBlock(entry) {
  const changes = entry.app_changes || [];
  const dropped = entry.app_dropped || [];
  // replace mode removes the rows the file omits: their app edits go with them (nothing to ask)
  const lost = dropped.length ? `<div class="book-warning app-dropped">⚠ Замена удалит строки, которых нет в
      файле, вместе с изменениями, сделанными в приложении: ${dropped.map(d =>
        `${esc(d.label)} — ${esc(d.app_value)} (изменено ${esc(d.date)})`).join("; ")}.</div>` : "";
  if (!changes.length) return lost;
  const kept = keptSet();
  const rows = changes.map((c, j) => {
    const name = `keep-${esc(entry.group_key)}-${j}`;
    const keep = kept.has(c.key);
    // a KR or objective deleted in the app that the file brings back (R15)
    const gone = c.kind === "deleted";
    const note = gone ? `удалена в приложении ${esc(c.date)}` : `изменено в приложении ${esc(c.date)}, было ${esc(c.was)}`;
    if (!choosable(c)) {
      return `<div class="chg app-chg" data-change="${esc(c.key)}">
      <span class="chg-field">${esc(c.label)}</span>
      <span class="imp-meta">${note} · вернётся из файла: ${esc(c.why)}</span></div>`;
    }
    // a KR of an objective listed above: kept deleted with it when the objective is (syncUnder)
    const under = c.under ? ` data-under="${esc(c.under)}"` : "";
    const dep = c.under ? `<span class="imp-meta dep-note" hidden>останется удалённой вместе с целью
      «${esc(c.under_name)}»</span>` : "";
    return `<div class="chg app-chg" data-change="${esc(c.key)}"${under}>
      <span class="chg-field">${esc(c.label)}</span>
      <span class="imp-meta">${note}</span>${dep}
      <div class="seg seg-sm" role="radiogroup" aria-label="${esc(c.label)}">` +
      radio(name, "app", keep ? "app" : "file", gone ? "оставить удалённой" : `оставить из приложения: ${esc(c.app_value)}`,
        ` data-change="${esc(c.key)}" data-role="keep"`) +
      radio(name, "file", keep ? "app" : "file", gone ? "вернуть из файла" : `взять из файла: ${esc(c.file_value)}`,
        ` data-change="${esc(c.key)}" data-role="keep"`) +
      `</div></div>`;
  }).join("");
  return `${lost}<div class="rev-app">
      <div class="imp-meta">Изменено в приложении — файл перепишет ${plural(changes.length, "значение", "значения", "значений")}
        (удалённое в приложении файл вернёт). Для каждого выберите, что оставить.</div>
      ${rows}
    </div>`;
}

// A KR whose objective stays deleted stays deleted too, whatever was picked for it: its choice is
// shown as «оставить удалённой», locked, with a note; the owner's own pick (st.keep) comes back when the
// objective is brought back.
function syncUnder() {
  const kept = keptSet();
  document.querySelectorAll("#review .app-chg[data-under]").forEach(row => {
    const locked = kept.has(row.dataset.under);
    row.querySelector(".dep-note").hidden = !locked;
    row.querySelectorAll("input[data-role=keep]").forEach(r => {
      r.disabled = locked;
      r.checked = (locked || kept.has(r.dataset.change)) ? r.value === "app" : r.value === "file";
    });
  });
}

function bookPanel(entry) {
  const book = st.books.find(b => b.group_key === entry.group_key);
  const c = entry.counts;
  const title = entry.action === "create"
    ? `${esc(book.suggested_name)} → новый продукт «${esc(st.decisions[entry.group_key].name)}»`
    : `${esc(book.suggested_name)} → ${esc(productName(entry.product_id))}` +
      (entry.mode === "replace" ? " · замена" : "");
  const orphans = entry.orphans.length ? `
    <div class="rev-orphans">
      <div class="score-label">${entry.kit
        ? "Нет в утверждённых целях — остаются с историей:"
        : entry.mode === "replace"
          ? "Нет в файле — их значения за эти периоды стираются; ключевой результат, у которого ничего не осталось, удаляется:"
          : "Нет в файле — остаются как есть, их вес по-прежнему учитывается:"}</div>
      ${entry.orphans.map(o =>
        `<div class="chg"><span class="chg-field">${esc(o.goal)}</span> ` +
        `${esc(o.name)} <span class="score-label">${esc(o.note || o.periods.map(p => p === "Y" ? "FY" : p).join(", "))}</span></div>`).join("")}
    </div>` : "";
  return `
    <details class="rev-book" data-key="${esc(entry.group_key)}"${closedBooks().has(entry.group_key) ? "" : " open"}>
      <summary>
        <b>${title}</b> · ${entry.year}
        <span class="score-label">
          новых ${c.new} · изменённых ${c.changed} · без изменений ${c.unchanged} · ${entry.mode === "replace" ? "стираются" : "нет в файле"} ${c.orphan}
        </span>
      </summary>
      ${entry.repoint ? `<div class="book-warning">⚑ ${esc(entry.repoint)}</div>` : ""}
      ${kitBlock(entry)}
      ${appChangesBlock(entry)}
      ${entry.goals.map(g => `
        <div class="rev-goal">
          <div class="rev-goal-head">${esc(g.name)}
            <span class="score-label">${esc(STATUS_WORDS[g.status] || g.status)}</span>
            ${g.is_run && g.source_names.length > 1
              ? `<span class="score-label">собрано из: ${g.source_names.map(esc).join(", ")}</span>`
              : ""}
          </div>
          ${g.metrics.map(metricBlock).join("")}
        </div>`).join("")}
      ${orphans}
    </details>`;
}

function allAppChanges() {
  return ((st.preview || {}).books || []).flatMap(b => b.app_changes || []);
}

function renderReview() {
  const all = allAppChanges();
  const shortcuts = all.length ? `<div class="match-tools app-tools">
      <span class="imp-meta">Значения, изменённые в приложении: ${all.length}.</span>
      <span class="match-tools-right">
        <button id="keep-all-app" class="tool-btn tool-btn-sm" type="button">оставить всё из приложения</button>
        <button id="take-all-file" class="tool-btn tool-btn-sm" type="button">взять всё из файла</button>
      </span>
    </div>` : "";
  document.getElementById("review").innerHTML =
    st.preview.books.length
      ? shortcuts + st.preview.books.map(bookPanel).join("")
      : '<p class="score-label edit-hint">Всё пропущено — загружать нечего.</p>';
  document.querySelectorAll("#review .accept-draft").forEach(box => {
    box.addEventListener("change", () => {
      st.decisions[box.dataset.key].accept_draft = box.checked;
      saveState();
    });
  });
  document.querySelectorAll("#review input[data-role=keep]").forEach(r => r.addEventListener("change", () => {
    const kept = keptSet();
    if (r.value === "app") kept.add(r.dataset.change); else kept.delete(r.dataset.change);
    st.keep = [...kept];
    saveState();
    syncUnder();
  }));
  syncUnder();
  const setAll = keep => {
    st.keep = keep ? all.filter(choosable).map(c => c.key) : [];
    saveState();
    renderReview();
  };
  if (all.length) {
    document.getElementById("keep-all-app").addEventListener("click", () => setAll(true));
    document.getElementById("take-all-file").addEventListener("click", () => setAll(false));
  }
  document.querySelectorAll("#review details.rev-book").forEach(det => {
    det.addEventListener("toggle", () => {
      const closed = closedBooks();
      if (det.open) closed.delete(det.dataset.key); else closed.add(det.dataset.key);
      st.closed = [...closed];
      saveState();
    });
  });
}

// --- step 3: applied -----------------------------------------------------

function renderResult(applied) {
  const box = document.getElementById("result");
  const parts = b => [
    b.created_product ? "Новый продукт" : null,
    b.metrics_created ? `добавлено: ${KR(b.metrics_created)}` : null,
    b.metrics_updated ? `обновлено: ${b.metrics_updated}` : null,
    b.metrics_cleared ? `стёрто за замененные периоды: ${b.metrics_cleared}` : null,
    b.metrics_removed ? `удалено: ${b.metrics_removed}` : null,
    b.goals_created ? `добавлено: ${GOALS(b.goals_created)}` : null,
  ].filter(Boolean).join(", ");
  box.innerHTML = applied.books.length ? `<ol class="match-list">` + applied.books.map(b => `
    <li class="done-row">
      <div><b>${esc(b.product_name)}</b> <span class="imp-meta">${Number(b.year)}${b.mode === "replace" ? " · заменено" : ""}</span></div>
      <div class="imp-meta">${esc(parts(b) || "ничего не изменилось")}.</div>
      ${(b.notes || []).map(n => `<div class="imp-meta">${esc(n)}</div>`).join("")}
      <a href="${GOALZ_BASE}/product/${Number(b.product_id)}/${Number(b.year)}" class="go-dash">Открыть ${esc(b.product_name)} →</a>
    </li>`).join("") + `</ol>` :
    '<p class="imp-meta">Ничего не записано.</p>';
}

// --- remembering the page across a refresh -------------------------------
// Choices (step, decisions, closed review sections) go to the page's one localStorage key
// (goalz.ui:import, which also keeps the scroll: GoalzShell.keepScroll); the analysed file itself
// (books, products, preview) to sessionStorage, so a refresh keeps the work while a new browser
// session starts clean.
const importUi = GoalzShell.ui("import");
const DATA_KEY = "goalz.import.data";

function closedBooks() {
  return new Set(st.closed || []);
}

function saveState() {
  try {
    importUi.set("work", {
      step: st.step || "books", decisions: st.decisions, closed: st.closed || [],
      openNotes: st.openNotes || [], keep: st.keep || [],
    });
    sessionStorage.setItem(DATA_KEY, JSON.stringify({
      books: st.books, products: st.products, coverage: st.coverage, preview: st.preview,
      file: st.file || null,
      result: st.result || null,
    }));
  } catch (e) { /* storage full or blocked: the page still works, it just forgets */ }
}

function clearState() {
  importUi.set("work", null);
  try { sessionStorage.removeItem(DATA_KEY); } catch (e) { /* ignore */ }
}

function restoreState() {
  let saved, data;
  try {
    saved = importUi.get("work", null);
    data = JSON.parse(sessionStorage.getItem(DATA_KEY) || "null");
  } catch (e) { return; }
  if (!saved || !data || !Array.isArray(data.books) || !data.books.length) return;
  st.books = data.books; st.products = data.products || []; st.preview = data.preview;
  st.file = data.file; st.result = data.result; st.closed = saved.closed || [];
  st.coverage = data.coverage || {}; st.openNotes = saved.openNotes || [];
  st.keep = saved.keep || [];
  st.decisions = {};
  st.books.forEach(b => {
    st.decisions[b.group_key] = { ...defaultDecision(b), ...((saved.decisions || {})[b.group_key] || {}) };
  });
  st.step = saved.step || "books";
  if (st.file) {
    const chip = document.getElementById("file-chip");
    chip.hidden = false;
    show("drop", false);
    chip.querySelector(".fc-name").textContent = st.file.name;
    chip.querySelector(".fc-size").textContent = `${st.file.kb} КБ`;
  }
  if (st.step === "result" && st.result) {
    renderResult(st.result);
    show("result-section", true);
    return;
  }
  renderBooks();
  show("books-section", true);
  setHint("Пока ничего не записано");
  if (st.step === "review" && st.preview) {
    renderReview();
    show("books-section", false);
    show("review-section", true);
    setHint("Проверка — пока ничего не записано");
  }
}


// --- wiring --------------------------------------------------------------

function decisionList() {
  return st.books.map(b => ({ group_key: b.group_key, ...st.decisions[b.group_key] }));
}

async function setFile(file) {
  const chip = document.getElementById("file-chip");
  setError("");
  if (!file) {
    chip.hidden = true;
    show("drop", true);
    st.books = []; st.preview = null; st.step = "books"; st.file = null; st.result = null;
    clearState();
    show("books-section", false); show("review-section", false);
    show("result-section", false);
    setHint("");
    return;
  }
  chip.hidden = false;
  chip.querySelector(".fc-name").textContent = file.name;
  chip.querySelector(".fc-size").textContent = `${Math.round(file.size / 1024)} КБ`;
  try {
    const body = await importAnalyze(file);
    st.books = body.books;
    st.products = body.products;
    st.coverage = body.coverage || {};
    st.openNotes = [];
    st.decisions = {};
    st.books.forEach(b => { st.decisions[b.group_key] = defaultDecision(b); });
    st.step = "books"; st.preview = null; st.result = null; st.closed = []; st.keep = [];
    st.file = { name: file.name, kb: Math.round(file.size / 1024) };
    show("drop", false);
    saveState();
    renderBooks();
    show("books-section", true);
    show("review-section", false);
    show("result-section", false);
    setHint("Пока ничего не записано");
  } catch (err) {
    setError(err.message);
    show("books-section", false);
  }
}

function wireDropzone() {
  const drop = document.getElementById("drop");
  const input = document.getElementById("file");
  drop.addEventListener("click", () => input.click());
  drop.addEventListener("keydown", e => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); }
  });
  input.addEventListener("change", () => setFile(input.files[0]));
  ["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => {
    e.preventDefault(); drop.classList.add("dz-over");
  }));
  ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => {
    e.preventDefault(); drop.classList.remove("dz-over");
  }));
  drop.addEventListener("drop", e => setFile(e.dataTransfer.files[0]));
  document.querySelector(".fc-clear").addEventListener("click", () => {
    input.value = "";
    setFile(null);
  });
}

function init() {
  wireDropzone();

  document.getElementById("bulk-reset").addEventListener("click", () => {
    st.books.forEach(b => { st.decisions[b.group_key] = defaultDecision(b); });
    rerender();
  });
  document.getElementById("bulk-skip").addEventListener("click", () => {
    st.books.forEach(b => { st.decisions[b.group_key].action = "skip"; });
    rerender();
  });

  document.getElementById("to-review").addEventListener("click", async () => {
    setError("");
    try {
      st.preview = await importPreview(st.books, decisionList());
      st.step = "review";
      // a choice stays only for a value the new review still asks about
      const asked = new Set(allAppChanges().map(c => c.key));
      st.keep = (st.keep || []).filter(k => asked.has(k));
      saveState();
      renderReview();
      show("books-section", false);
      show("review-section", true);
      setHint("Проверка — пока ничего не записано");
      window.scrollTo(0, 0);
    } catch (err) {
      setError(err.message);
    }
  });

  document.getElementById("back-to-books").addEventListener("click", () => {
    st.step = "books";
    saveState();
    show("review-section", false);
    show("books-section", true);
    renderBooks();
    setHint("Пока ничего не записано");
  });

  document.getElementById("apply").addEventListener("click", async () => {
    setError("");
    const button = document.getElementById("apply");
    button.disabled = true;
    try {
      const asked = new Set(allAppChanges().map(c => c.key));
      const applied = await importApply(st.books, decisionList(), (st.keep || []).filter(k => asked.has(k)), [...asked]);
      st.step = "result"; st.result = applied;
      saveState();
      renderResult(applied);
      show("result-section", true);
      show("review-section", false);
      show("books-section", false);
      setHint("Записано");
    } catch (err) {
      setError(err.message);
    } finally {
      button.disabled = false;
    }
  });

  restoreState();
}

init();
