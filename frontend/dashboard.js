// The product · year page (/product/{id}/{year}?tab=results|goals&period=Q3), like the report's product
// page (goalz-workbook/pages/goals.py, results.py): ЦЕЛИ (the approved goals the app holds, no version
// picker) and РЕЗУЛЬТАТЫ (+ «Динамика»; FY adds the quarter-by-quarter view). Sections: objectives, then
// RUN (the корректирующий коэффициент last, an ordinary line with its own weight, never a multiplier),
// then Мониторинг («не входит в итог»). A link from Карта продуктов (…&missing=<row>) shows only the rows
// with that gap until its chip is closed (R12). Product, year and period live in the shared goalz.*
// keys; the tab, open rows, popover and scroll in this page's own key (shell.js "goalz.ui:product").
const state = { productId: null, year: new Date().getFullYear(), quarter: 2, tab: "results", missing: null };
let products = [];            // the bar's product drop-down
let lights = {};              // each product's results light for the shown period
const ui = GoalzShell.ui("product");
rememberPopovers(ui);   // the open popover ("info:<metric id>", "mi:<metric id>") survives a refresh
const esc = s => String(s ?? "").replace(/[&<>"']/g, c =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const semaColor = c => (["red", "orange", "grey", "green", "none"].includes(c) ? c : "none");
const has = v => v !== null && v !== undefined && v !== "";

// Metric ids whose sub-metrics are open, kept across a refresh.
const expanded = new Set(ui.get("expanded", []));
let lastDash = null;          // last payload, so toggling re-renders without a refetch

// The report's words (goalz-workbook/pages/results.py, goals.py).
const GROUP_TITLE = { run: "RUN", monitoring: "Мониторинг" };
const OUT_OF_TOTAL = "не входит в итог";
const EXPLAIN = "Две оценки: «по KR» — средневзвешенное выполнение ключевых результатов, «по целям» — " +
  "средневзвешенное выполнение целей (каждая округлена до 0,01); цвет отметки — по доле веса в каждой зоне " +
  "(правило 20 %).";
const DEFAULT_RULES = "правила по умолчанию";
const FORMULA_WORD = { scale_points: "шкала баллов", deviation: "формула отклонения", ratio: "формула отношения",
                       binary: "бинарный: выполнено / не выполнено" };
const KR_TYPE = { binary: "бинарный (выполнено / не выполнено)", metric: "метрика",
                  kpi: "KPI (по своим точкам мин. / макс.)", development: "развитие", adaptation: "адаптация" };
const fmtW = v => Number(v).toLocaleString("ru-RU", { maximumFractionDigits: 2 });

// One number of decimals per set shown together (parity №12, as the kit): the weights of the shown
// table. Attainments are coefficients, always 2 decimals («1,06»). Set by render().
const dec = { w: 1 };
function setPageDecimals(d) {
  const rows = allRows(d);
  dec.w = setDecimals(rows.filter(m => m.kind !== "monitoring").map(m => m.weight)
    .concat((d.groups || []).filter(g => g.kind !== "monitoring").map(g => g.weight), [d.weight_sum]));
}
const fmtW1 = v => fmtPct(v, dec.w);
const fmtA = v => fmtScore(v);

// «Вес»: Мониторинг never counts («—»); a correction without a weight is 0 % (it counts for nothing).
function weightText(m) {
  if (m.kind === "monitoring") return "—";
  if (m.kind === "correction" && !has(m.weight)) return fmtW1(0);
  return fmtW1(m.weight);
}

// <colgroup> of named columns: the widths are the shared stylesheet's «columns» block, made by the
// kit's goalz-workbook/pages/columns.py (parity №11, №25: the KR column stays wide on a quarter too).
const colgroupHTML = names => `<colgroup>${names.map(n => `<col data-col="${n}">`).join("")}</colgroup>`;

// «Цели утверждены 16.02.2026» / «Цели: черновик от 10.07.2026»; no goals at all: «Целей на 2026 нет».
function versionGoals(d) {
  const label = (d.version && d.version.label) || "";
  if (!d.version || d.version.state === "none") return `Целей на ${state.year} нет`;
  return label.startsWith("утверждены") ? `Цели ${label}` : `Цели: ${label}`;
}

const allRows = d => (d.groups || []).flatMap(g => g.metrics);
// a period the shown goals set nothing for: no weight and no plan anywhere
const hasPlan = d => allRows(d).some(m => has(m.weight) || has(m.target));

// The goal cell of a section: an objective's name, weight, band and subtotal; RUN with its weight;
// Мониторинг «не входит в итог».
function goalCellHTML(g, withScore) {
  if (g.kind === "monitoring") {
    return `<div class="goal-name">${GROUP_TITLE.monitoring}</div>` +
      `<div class="goal-stats"><span class="goal-weight">${OUT_OF_TOTAL}</span></div>`;
  }
  const ch = g.app_changes || {};
  const name = g.kind === "run" ? GROUP_TITLE.run
    : (g.app_row ? '<span class="badge badge-new">новая</span>' : "") +
      (ch.name ? appChangeHTML("name", ch.name) : esc(g.name));
  let score = "";
  if (withScore && g.kind === "objective") {
    const band = semaColor(g.semaforo_color);
    const dot = band === "none" ? "" :
      `<span class="goal-dot dot-${band}" title="Светофор цели: ${SEMA_WORD[band]}">${SEMA_MARK[band]}</span>`;
    score = dot + `<span class="goal-subtotal" title="Взвешенное выполнение цели">${fmtA(g.subtotal)}</span>`;
  }
  return `<div class="goal-name">${name}</div>` +
    `<div class="goal-stats"><span class="goal-weight" title="Сумма весов строк">${fmtW1(g.weight)}</span>${score}</div>`;
}

// A group's rows in one tbody; the goal cell spans them (applyMissing moves it when rows hide).
function groupBody(g, rows, withScore, ncol) {
  const tb = document.createElement("tbody");
  tb.dataset.group = g.kind === "objective" ? `g${g.id}` : g.kind;
  const goalCell = document.createElement("td");
  goalCell.className = "left goal-col";
  goalCell.innerHTML = goalCellHTML(g, withScore);
  if (!rows.length) {  // an objective with no lines still shows
    const empty = document.createElement("tr");
    empty.dataset.missing = "";
    const pad = document.createElement("td"); pad.colSpan = ncol - 1;
    pad.className = "left score-label"; pad.textContent = "нет KR";
    empty.append(goalCell, pad);
    rows = [empty];
  } else {
    rows[0].prepend(goalCell);
  }
  goalCell.rowSpan = rows.length;
  rows[0].classList.add("group-start");
  rows.forEach(tr => tb.appendChild(tr));
  return tb;
}

// ---------------------------------------------------------------- РЕЗУЛЬТАТЫ

// The headline is whichever figure scores — the manual override when one is set, the formula's
// otherwise; an asterisk opens the comparison when the readings disagree. The band follows the scoring
// value: an imported file never drives the light.
function semaBadge(m) {
  const scored = has(m.attainment);
  const importedOnly = !scored && has(m.attainment_imported);
  const color = scored ? semaColor(m.attainment_color) : "none";
  const figure = scored ? fmtA(m.attainment)
    : importedOnly ? fmtA(m.attainment_imported) : "—";
  return attainmentRightHTML(figure, {
    color,
    star: attainmentConflict(m) ? attainmentStarHTML() : "",
    numClass: importedOnly ? "att-imported" : "",
    title: importedOnly
      ? ' title="Из загруженного файла: в приложении нет плана или факта для расчёта"' : "",
  });
}

function attainTags(m) {
  const tags = [];
  if (m.attainment_manual && has(m.attainment)) tags.push("согласовано");
  if (has(m.weight) && m.weight > 0 && !m.include_in_semaforo && m.kind !== "monitoring") tags.push("не в светофоре");
  return tags.map(t => ` <span class="score-label pg-tag">${t}</span>`).join("");
}

function metricRow(m, g, quarter) {
  const tr = document.createElement("tr");
  tr.id = `res-${m.anchor}`;
  tr.dataset.item = m.id;
  tr.dataset.kind = m.kind;
  tr.dataset.missing = (m.missing || []).join(" ");
  const q4 = m.year_target_mirrors_q4 ? '<span class="chip-q4">=Q4</span>' : "";
  const linkBadge = m.links.some(l => l.conflict)
    ? `<button class="link-badge" data-pop="links:${m.id}" title="План расходится со связанной метрикой" aria-label="План расходится со связанной метрикой"><span aria-hidden="true">⚑</span></button>` : "";
  const caret = m.has_submetrics
    ? `<button class="sub-toggle" aria-expanded="${expanded.has(m.id)}" title="Показать подпоказатели" aria-label="Подпоказатели"><span aria-hidden="true">${expanded.has(m.id) ? "▾" : "▸"}</span></button>`
    : "";
  // app edits: «изменено в приложении …» and the row's look (format.js appChangeHTML / appRowLook)
  const ch = m.app_changes || {};
  const look = appRowLook(m.app_row, "res-");
  if (look.cls) tr.classList.add(look.cls);
  tr.innerHTML = `
    <td class="spark trend-col"></td>
    <td class="num">${ch.weight ? appChangeHTML("weight", ch.weight) : weightText(m)}</td>
    <td class="left metric-name">${look.lead}${caret}${ch.name ? appChangeHTML("name", ch.name) : esc(m.name)}${m.unit ? ` <span class="pg-unit">${esc(m.unit)}</span>` : ""}${look.note}</td>
    <td class="num">${ch.target ? appChangeHTML("target", ch.target) : fmtVal(m.target)}</td>
    <td class="num result-cell" data-qid="${m.quarter_id}" data-val="${m.result ?? ""}">${ch.result ? appChangeHTML("result", ch.result) : fmtVal(m.result)}</td>
    <td class="num attain">${semaBadge(m)}${attainTags(m)}${appChangeNote("attainment", ch.attainment)}</td>
    ${quarter ? `<td class="num year-col">${ch.year_target ? appChangeHTML("year_target", ch.year_target) : fmtVal(m.year_target)}${q4}</td>` : ""}
    <td class="benchmark-col">${ch.benchmark ? appChangeHTML("benchmark", ch.benchmark) : m.benchmark ? esc(m.benchmark) : "—"}</td>
    <td><button type="button" class="info-btn pg-det-btn" data-pop="info:${m.id}" title="Подробнее"><span aria-hidden="true">(i)</span><span class="sr-only">Подробнее</span></button>${linkBadge}</td>`;

  // «Динамика»: the facts of the last quarters; fewer than two read «—» (as the kit)
  const spark = tr.querySelector(".spark");
  if ((m.sparkline || []).filter(p => p.value !== null && p.value !== undefined).length >= 2) {
    spark.appendChild(renderSparkline(m.sparkline));
  } else {
    spark.textContent = "—";
  }
  tr.querySelector(".info-btn").addEventListener("click", e => {
    e.stopPropagation();
    const body = [
      m.methodology ? `<p><b>Методика</b> ${esc(m.methodology)}</p>` : "",
      ch.methodology ? `<p>${appChangeNote("methodology", ch.methodology)}</p>` : "",
      m.reference_comments ? `<p>Комментарий: ${esc(m.reference_comments)}</p>` : "",
      ch.reference_comments ? `<p>${appChangeNote("reference_comments", ch.reference_comments)}</p>` : "",
      sourceFactsHTML(m, g),
    ].join("") || "<p class='score-label'>Методика не записана.</p>";
    openPopover(e.currentTarget, esc(m.name), body);
  });
  const star = tr.querySelector(".att-star");
  if (star) star.dataset.pop = `att:${m.id}`;
  if (star) star.addEventListener("click", e => {
    e.stopPropagation();
    openAttainmentPopover(e.currentTarget, m);
  });
  const lb = tr.querySelector(".link-badge");
  if (lb) lb.addEventListener("click", e => {
    e.stopPropagation();
    const rows = m.links.map(l =>
      `<p>${esc(l.product_name)} · ${esc(l.metric_name)}: план ${fmtVal(l.target)} ${l.conflict ? "⚑" : ""}</p>`).join("");
    openPopover(e.currentTarget, "Связанные метрики", rows);
  });

  const cell = tr.querySelector(".result-cell");
  if (m.quarter_id != null) {
    cell.classList.add("editable");
    cell.tabIndex = 0;
    cell.setAttribute("role", "button");
    cell.setAttribute("aria-label", `Изменить факт: ${m.name}`);
    cell.addEventListener("click", () => startEdit(cell));
    cell.addEventListener("keydown", e => {
      if ((e.key === "Enter" || e.key === " ") && !cell.querySelector("input")) {
        e.preventDefault();
        startEdit(cell);
      }
    });
  }
  const tog = tr.querySelector(".sub-toggle");
  if (tog) tog.addEventListener("click", e => {
    e.stopPropagation();
    if (expanded.has(m.id)) expanded.delete(m.id); else expanded.add(m.id);
    ui.set("expanded", [...expanded]);
    render(lastDash);
    applyMissing();
  });
  return tr;
}

// Goals-system export details, shown under the methodology in the (i) popover.
function sourceFactsHTML(m, g) {
  const lines = [];
  if (g && has(g.description)) lines.push(`Описание цели: ${esc(g.description)}`);
  if (has(m.kr_type)) lines.push(`Тип KR: ${esc(KR_TYPE[m.kr_type] || m.kr_type)}`);
  if (has(m.start_value)) lines.push(`Базовое значение: ${esc(fmtVal(m.start_value))}`);
  if (has(m.result_date)) lines.push(`Дата факта: ${esc(ddmmyyyy(m.result_date))}`);
  if (g && has(g.source_progress)) {
    lines.push(`Прогресс цели в системе целей: ${esc(fmtScore(Number(g.source_progress) / 100))}`);
  }
  return lines.map(l => `<p>${l}</p>`).join("");
}

function submetricRow(s, m, quarter) {
  const tr = document.createElement("tr");
  tr.className = "submetric-row";
  tr.dataset.missing = (m.missing || []).join(" ");  // filtered with its key result
  const ch = s.app_changes || {};  // app edits, as on the KR's own row
  const look = appRowLook(s.app_row, "res-");
  if (look.cls) tr.classList.add(look.cls);
  tr.innerHTML =
    `<td class="trend-col"></td><td class="num"></td>` +
    `<td class="left submetric-name">${look.lead}${ch.name ? appChangeHTML("name", ch.name) : esc(s.name)}${look.note}</td>` +
    `<td class="num">${ch.target ? appChangeHTML("target", ch.target) : fmtVal(s.target)}</td>` +
    `<td class="num">${ch.value ? appChangeHTML("value", ch.value) : fmtVal(s.value)}</td>` +
    `<td class="num"></td>${quarter ? '<td class="num"></td>' : ""}<td></td><td></td>`;
  return tr;
}

// A sub-metric deleted in the app (the «удалена» row look).
function removedSubRow(r, m, quarter) {
  const tr = document.createElement("tr");
  tr.className = "submetric-row row-removed";
  tr.dataset.missing = (m.missing || []).join(" ");
  tr.innerHTML = `<td class="trend-col"></td><td class="num"></td>` +
    `<td class="left submetric-name">${appGoneRow({ look: "removed", name: r.name, date: r.date }, "res-").metric}</td>` +
    `<td class="num"></td><td class="num"></td><td class="num"></td>${quarter ? '<td class="num"></td>' : ""}<td></td><td></td>`;
  return tr;
}

function startEdit(cell) {
  if (cell.querySelector("input")) return;
  const cur = cell.dataset.val;
  cell.textContent = "";
  const input = document.createElement("input");
  input.className = "result-input num"; input.value = cur;
  cell.appendChild(input); input.focus(); input.select();
  let cancelled = false;
  const commit = async () => {
    if (cancelled) return;
    const val = parseNum(input.value);
    if (Number.isNaN(val)) {
      cell.textContent = fmtVal(cell.dataset.val === "" ? null : Number(cell.dataset.val));
      return;
    }
    await patchQuarter(Number(cell.dataset.qid), { result_value: val });
    await load();
  };
  input.addEventListener("blur", commit);
  input.addEventListener("keydown", e => {
    if (e.key === "Enter") input.blur();
    if (e.key === "Escape") {
      cancelled = true;
      input.removeEventListener("blur", commit);
      cell.textContent = fmtVal(cell.dataset.val === "" ? null : Number(cell.dataset.val));
    }
  });
}

// One light tile: the mark and the figure are separate elements.
function renderSemaforo(markId, figureId, color, value) {
  const band = semaColor(color);
  const mark = document.getElementById(markId);
  mark.textContent = SEMA_MARK[band] || "";
  mark.className = `sema-mark band-${band}`;
  mark.title = SEMA_WORD[band] || "";
  document.getElementById(figureId).textContent =
    value === null || value === undefined ? "—" : fmtA(value);
}

// Weighted lines with a result (or an agreed attainment) against all weighted lines. A missing result
// counts as 0,00 (owner's choice), so the version line says how many are in.
function resultsEntered(d) {
  const rows = allRows(d).filter(m => m.weight > 0 && m.kind !== "monitoring");
  return [rows.filter(m => has(m.result) || m.attainment_manual).length, rows.length];
}

// [class, header, <col> name] as the kit's RESULTS_COLS (goalz-workbook/pages/columns.py)
const RESULTS_COLS = [["goal-col left", "Цель", "goal"], ["trend-col", "Динамика", "trend"], ["weight-col", "Вес", "weight"],
                      ["left", "Метрика", "metric"], ["", "План", "plan"], ["", "Факт", "fact"],
                      ["attain-col", "Выполнение", "attain"], ["year-col", "Год", "year"],
                      ["benchmark-col", "Бенчмарк", "benchmark"], ["", "", "info"]];

function render(d) {
  const period = PERIOD_LABEL(state.quarter);
  const quarter = state.quarter !== 0;
  const [entered, expected] = resultsEntered(d);
  const none = expected > 0 && entered === 0;   // no results yet: no figures, no lights
  const partial = entered > 0 && entered < expected;
  const planned = hasPlan(d);
  setPageDecimals(d);

  const goals = versionGoals(d);
  document.getElementById("version-line").textContent = !planned || expected === 0 ? goals
    : none ? `${goals} · факта за ${period} ещё нет`
    : `${goals} · факт за ${period}: ${entered} из ${expected} внесены`;
  document.querySelector("#results-tab .scores-header").hidden = !planned;
  document.getElementById("results-table").hidden = !planned;
  const empty = document.getElementById("results-empty");
  empty.hidden = planned;
  empty.textContent = planned ? "" : `Для ${period} в действующих целях плана нет.`;

  // a large light next to each headline figure (parity №6), also on an incomplete period (owner,
  // 2026-12-15, over review B7): the red line under the figures says the total is not final
  const band = c => (none ? null : c);
  renderSemaforo("weighted-mark", "weighted", band(d.weighted_color), none ? null : d.weighted_result);
  renderSemaforo("semaforo-obj-mark", "semaforo-obj", band(d.semaforo_color_obj), none ? null : d.semaforo_result_obj);
  renderSemaforo("semaforo-kr-mark", "semaforo-kr", band(d.semaforo_color), none ? null : d.semaforo_result);
  const grade = document.getElementById("grade");
  grade.hidden = none || !d.grade;
  document.getElementById("grade-value").textContent = d.grade || "—";
  document.getElementById("sema-rule").textContent = EXPLAIN;
  const pn = document.getElementById("partial");
  pn.hidden = !partial;
  pn.textContent = partial
    ? `Внесено ${entered} из ${expected}; недостающие считаются как 0,00, поэтому итог не окончательный.` : "";
  const v = document.getElementById("validator");
  v.textContent = `Σ вес ${fmtW(d.weight_sum)} %${d.weights_valid ? " ✓" : ""}`;
  v.className = d.weights_valid ? "validator" : "validator invalid";
  v.title = d.weights_valid ? "" : "веса целей и RUN в сумме должны давать 100 %";
  // Weighted key results with no plan score 0,00: say why the score is low.
  const u = document.getElementById("unscored");
  u.hidden = !d.unscored_count || none;
  u.textContent = d.unscored_count
    ? `⚠ KR с весом, которые нельзя оценить: ${d.unscored_count} (${fmtPct(Number(d.unscored_weight_share) * 100, dec.w)} веса).` : "";
  const rules = document.getElementById("rules-note");
  rules.hidden = !d.rules_note;
  rules.textContent = d.rules_note ? `Правила расчёта: ${d.rules_note}` : "";
  renderProductIdentity(d.product);

  const table = document.getElementById("results-table");
  const cols = RESULTS_COLS.filter(([cls]) => quarter || cls !== "year-col");
  table.dataset.cols = quarter ? "results" : "results-fy";
  table.querySelectorAll("colgroup").forEach(c => c.remove());
  table.insertAdjacentHTML("afterbegin", colgroupHTML(cols.map(c => c[2])));
  document.getElementById("results-head").innerHTML = cols.map(([cls, label]) =>
    `<th class="${cls}">${label || '<span class="sr-only">Подробнее</span>'}</th>`).join("");
  table.querySelectorAll("tbody").forEach(tb => tb.remove());
  d.groups.forEach(g => {
    const rows = [];
    g.metrics.forEach(m => {
      rows.push(metricRow(m, g, quarter));
      if (m.has_submetrics && expanded.has(m.id)) {
        m.submetrics.forEach(s => rows.push(submetricRow(s, m, quarter)));
        (m.app_sub_removed || []).forEach(r => rows.push(removedSubRow(r, m, quarter)));
      }
    });
    (g.app_rows || []).forEach(r => rows.push(goneResultRow(r, quarter)));
    table.appendChild(groupBody(g, rows, !none, cols.length));
  });
  (d.app_removed_goals || []).forEach(g =>
    table.appendChild(removedGoalBody(g, g.rows.map(r => goneResultRow(r, quarter)), cols.length)));

  const tb = document.createElement("tbody");
  const total = document.createElement("tr");
  total.className = "total-row";
  total.innerHTML =
    `<td class="goal-col"></td><td class="trend-col"></td>` +
    `<td class="num">${fmtW1(d.weight_sum)}</td><td class="left">Итого</td>` +
    // the weighted result sits in the Выполнение column, in the rows' slots, so it lines up
    `<td colspan="2"></td>` +
    `<td class="num attain">${attainmentRightHTML(none ? "—" : fmtA(d.weighted_result))}</td>` +
    `<td colspan="${quarter ? 3 : 2}"></td>`;
  tb.appendChild(total);
  table.appendChild(tb);
}

// A row gone from its objective in the app (deleted: the values it had; moved away: a link to its new
// place), in РЕЗУЛЬТАТЫ' columns.
function goneResultRow(r, quarter) {
  const tr = document.createElement("tr");
  const gone = appGoneRow(r, "res-");
  tr.className = gone.cls;
  tr.dataset.missing = "";
  if (r.anchor) tr.id = `res-${r.anchor}`;
  const removed = r.look === "removed";
  tr.innerHTML = `<td class="trend-col"></td><td class="num">${removed ? fmtW1(r.weight) : ""}</td>` +
    `<td class="left metric-name">${gone.metric}</td><td class="num">${removed ? fmtVal(r.target) : ""}</td>` +
    `<td class="num"></td><td class="num attain"></td>` +
    (quarter ? `<td class="num year-col">${removed ? fmtVal(r.year_target) : ""}</td>` : "") + "<td></td><td></td>";
  return tr;
}

// An objective deleted in the app, with its KRs, as a removed section.
function removedGoalBody(g, rows, ncol) {
  const goal = { kind: "removed", id: g.id };
  const tb = groupBody(goal, rows, false, ncol);
  tb.dataset.group = `removed-g${g.id}`;
  const cell = tb.querySelector("td.goal-col");
  cell.innerHTML = `<div class="goal-name"><span class="badge badge-removed">удалена</span>` +
    `<del class="tc tc-del"><span class="sr-only">удалено </span>${esc(g.name)}</del></div>` +
    `<span class="app-chg">удалено в приложении ${esc(g.date)}</span>`;
  return tb;
}

// ---------------------------------------------------------------- ЦЕЛИ

// Data problems the app can see on a row: ✱ after its name, the texts (⚑ as the legend's) in a bubble.
function issuesOf(m) {
  const out = [];
  if (m.weight > 0 && has(m.result) && !has(m.target) && !m.attainment_manual) out.push("факт без плана");
  if (m.links.some(l => l.conflict)) out.push("план расходится со связанной метрикой");
  return out;
}

// No «Замечания» column (parity №24, as the kit's pages/issues.py issues_mark): one small mark after the
// name; hover, focus or click shows the bubble, a click pins it, Esc or a click outside closes it.
function issuesMarkHTML(texts, uid) {
  if (!texts.length) return "";
  const pid = `${uid}-note`;
  return `<span class="iss-wrap iss-note-wrap"><button type="button" class="iss iss-note iss-has-problem" ` +
    `aria-expanded="false" aria-describedby="${esc(pid)}" aria-label="Замечания (проблем в данных: ${texts.length})">✱</button>` +
    `<span class="iss-pop" id="${esc(pid)}" role="tooltip">${texts.map(t => `⚑ ${esc(t)}`).join("\n")}</span></span>`;
}

(function issueBubbles() {
  let pinned = null;
  const popOf = b => document.getElementById(b.getAttribute("aria-describedby"));
  const show = b => {
    const pop = popOf(b);
    if (!pop) return;
    pop.classList.remove("flip"); pop.classList.add("show");
    b.setAttribute("aria-expanded", "true");
    if (pop.getBoundingClientRect().right > window.innerWidth - 8) pop.classList.add("flip");
  };
  const hide = b => {
    const pop = popOf(b);
    if (pop) pop.classList.remove("show", "flip");
    b.setAttribute("aria-expanded", "false");
  };
  const mark = t => (t && t.closest ? t.closest("button.iss") : null);
  document.addEventListener("mouseover", e => { const b = mark(e.target); if (b) show(b); });
  document.addEventListener("mouseout", e => {
    const b = mark(e.target);
    if (b && b !== pinned && !b.contains(e.relatedTarget)) hide(b);
  });
  document.addEventListener("focusin", e => { const b = mark(e.target); if (b) show(b); });
  document.addEventListener("focusout", e => { const b = mark(e.target); if (b && b !== pinned) hide(b); });
  document.addEventListener("click", e => {
    const b = mark(e.target);
    if (b) {
      e.stopPropagation();
      if (pinned && pinned !== b) hide(pinned);
      pinned = pinned === b ? null : b;
      if (pinned) show(b); else hide(b);
      return;
    }
    if (pinned && !(e.target.closest && e.target.closest(".iss-pop"))) { hide(pinned); pinned = null; }
  });
  document.addEventListener("keydown", e => {
    if (e.key !== "Escape") return;
    document.querySelectorAll('button.iss[aria-expanded="true"]').forEach(hide);
    pinned = null;
  });
}());

// A long methodology is cut to 3 lines with «показать всё» (parity №23, as the kit's pages/kit.js);
// opened cells are kept in this page's key, by stable ids clamp-gl-<anchor>-meth.
const clampOpen = new Set(ui.get("clamp", []));
function refreshClamps() {
  document.querySelectorAll("#goals-tab .clamp").forEach(c => {
    const btn = document.querySelector(`[data-clamp="${c.id}"]`);
    if (!btn) return;
    const open = clampOpen.has(c.id);
    c.classList.toggle("open", open);
    btn.setAttribute("aria-expanded", String(open));
    btn.setAttribute("aria-controls", c.id);
    if (open) { btn.hidden = false; btn.textContent = "свернуть"; return; }
    btn.textContent = "показать всё";
    if (!c.offsetParent) return;  // a hidden tab: measured when it is shown
    btn.hidden = !(c.scrollHeight > c.clientHeight + 1);
  });
}
document.addEventListener("click", e => {
  const btn = e.target.closest && e.target.closest("#goals-tab .clamp-btn");
  if (!btn) return;
  const id = btn.dataset.clamp;
  if (clampOpen.has(id)) clampOpen.delete(id); else clampOpen.add(id);
  ui.set("clamp", [...clampOpen]);
  refreshClamps();
});
window.addEventListener("resize", refreshClamps);

function methodCellHTML(m, inner) {
  const id = `clamp-gl-${m.anchor}-meth`;
  return `<div class="mcell"><div class="meth"><div class="clamp" id="${esc(id)}">${inner}</div>` +
    `<button type="button" class="clamp-btn" data-clamp="${esc(id)}" hidden>показать всё</button></div>` +
    `<button type="button" class="info-btn mi-btn" data-pop="mi:${m.id}" title="Порог, цель, направление и формула">` +
    `<span aria-hidden="true">(i)</span><span class="sr-only">Порог, цель, направление и формула</span></button></div>`;
}

// The methodology cell's (i): Мин. порог, Цель, Макс. порог, Направление, Формула, one per line.
function scaleHTML(m) {
  const items = [["Мин. порог", fmtVal(m.min_value)], ["Цель", fmtVal(m.target)], ["Макс. порог", fmtVal(m.max_value)],
                 ["Направление", m.inverted ? "меньше — лучше" : "больше — лучше"],
                 ["Формула", FORMULA_WORD[m.formula || "ratio"] || esc(m.formula)]];
  return `<dl class="mi-pop">${items.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>`;
}

function renderGoals(d) {
  const box = document.getElementById("goals-tab");
  const period = PERIOD_LABEL(state.quarter);
  const quarter = state.quarter !== 0;
  const rules = d.rules_note || DEFAULT_RULES;
  setPageDecimals(d);
  const head = `<p class="pg-ver score-label">${esc(versionGoals(d))}</p>` +
    `<p class="validator">Правила расчёта: ${esc(rules)}</p>`;
  if (!hasPlan(d)) {
    box.innerHTML = head + `<p class="pg-note score-label">В этой версии нет целей на ${esc(period)}.</p>`;
    return;
  }
  // [class, header, <col> name] as the kit's GOALS_COLS (goalz-workbook/pages/columns.py); no «Замечания»
  const cols = [["goal-col left", "Цель", "goal"], ["num", "Вес в итоге", "weight"], ["left", "Метрика", "metric"]]
    .concat(quarter ? [["num", `План ${period}`, "plan_q"]] : [])
    .concat([["num", "План на год", "plan_fy"], ["left", "Методика", "meth"], ["num", "Бенчмарк", "benchmark"]]);
  box.innerHTML = head + `<table id="goals-table" class="pg-table gl-table" data-cols="${quarter ? "goals" : "goals-fy"}">` +
    colgroupHTML(cols.map(c => c[2])) +
    `<thead><tr>${cols.map(([c, l]) => `<th class="${c}">${esc(l)}</th>`).join("")}</tr></thead></table>`;
  const table = box.querySelector("table");
  d.groups.forEach(g => {
    const rows = g.metrics.map(m => {
      const tr = document.createElement("tr");
      tr.id = `gl-${m.anchor}`;
      tr.dataset.item = m.id;
      tr.dataset.kind = m.kind;
      tr.dataset.missing = (m.missing || []).join(" ");
      const ch = m.app_changes || {};
      const look = appRowLook(m.app_row, "gl-");
      if (look.cls) tr.classList.add(look.cls);
      const mark = (field, plain) => (ch[field] ? appChangeHTML(field, ch[field]) : plain);
      tr.innerHTML =
        `<td class="num">${mark("weight", weightText(m))}</td>` +
        `<td class="left metric-name">${look.lead}${mark("name", esc(m.name))}${issuesMarkHTML(issuesOf(m), `pop-gl-${m.anchor}`)}` +
        `${m.unit ? ` <span class="pg-unit">${esc(m.unit)}</span>` : ""}${look.note}</td>` +
        (quarter ? `<td class="num">${mark("target", fmtVal(m.target))}</td>` : "") +
        `<td class="num">${mark("year_target", fmtVal(m.year_target))}</td>` +
        `<td class="left goals-method">${methodCellHTML(m, mark("methodology", m.methodology ? esc(m.methodology) : "—"))}</td>` +
        `<td class="num">${mark("benchmark", m.benchmark ? esc(m.benchmark) : "—")}</td>`;
      tr.querySelector(".mi-btn").addEventListener("click", e => {
        e.stopPropagation();
        openPopover(e.currentTarget, esc(m.name), scaleHTML(m));
      });
      return tr;
    });
    (g.app_rows || []).forEach(r => rows.push(goneGoalsRow(r, quarter)));
    table.appendChild(groupBody(g, rows, false, cols.length));
  });
  (d.app_removed_goals || []).forEach(g =>
    table.appendChild(removedGoalBody(g, g.rows.map(r => goneGoalsRow(r, quarter)), cols.length)));
  refreshClamps();
}

// A row gone from its objective in the app, in ЦЕЛИ's columns.
function goneGoalsRow(r, quarter) {
  const tr = document.createElement("tr");
  const gone = appGoneRow(r, "gl-");
  tr.className = gone.cls;
  tr.dataset.missing = "";
  if (r.anchor) tr.id = `gl-${r.anchor}`;
  const removed = r.look === "removed";
  tr.innerHTML = `<td class="num">${removed ? fmtW1(r.weight) : ""}</td><td class="left metric-name">${gone.metric}</td>` +
    (quarter ? `<td class="num">${removed ? fmtVal(r.target) : ""}</td>` : "") +
    `<td class="num">${removed ? fmtVal(r.year_target) : ""}</td><td class="left goals-method"></td><td class="num"></td>`;
  return tr;
}

// ---------------------------------------------------------------- the …&missing=<row> filter (R12)

// Only the rows with that gap show; a section with none hides; the goal cell moves to the first shown
// row. The chip names the filter; × removes it (and it is never saved: a link sets it once). A value
// the page does not know filters nothing: the chip says so instead of hiding every row.
function applyMissing() {
  const labels = (lastDash && lastDash.missing_labels) || {};
  const known = !state.missing || Object.prototype.hasOwnProperty.call(labels, state.missing);
  const want = known ? state.missing : null;
  document.querySelectorAll("#results-table tr[data-missing], #goals-tab tr[data-missing]").forEach(tr => {
    const show = !want || tr.dataset.missing.split(" ").includes(want);
    tr.hidden = !show;
    tr.classList.toggle("pg-filtered-out", !show);
  });
  document.querySelectorAll("#results-table tbody[data-group], #goals-tab tbody[data-group]").forEach(tb => {
    const shown = [...tb.rows].filter(r => !r.hidden);
    tb.hidden = shown.length === 0;
    const goal = tb.querySelector("td.goal-col");
    if (!goal || !shown.length) return;
    if (goal.parentNode !== shown[0]) shown[0].insertBefore(goal, shown[0].firstChild);
    goal.rowSpan = shown.length;
  });
  const chip = document.getElementById("missing-chip");
  chip.hidden = !state.missing;
  chip.querySelector("[data-chip-text]").textContent = !state.missing ? ""
    : want ? `отбор: не хватает — ${labels[want].toLowerCase()}`
    : `отбор «${state.missing}» не распознан — показаны все строки`;
}

function closeMissing() {
  state.missing = null;
  syncUrl();
  applyMissing();
}

// ---------------------------------------------------------------- page

let loadSeq = 0;
async function load() {
  closePopovers(false);
  const seq = ++loadSeq;
  let d = await getDashboard(state.productId, state.year, state.quarter);
  if (seq !== loadSeq) return; // a later pick is loading: this answer is stale
  // never a period the shown goals version lacks (R5)
  const want = PERIOD_LABEL(state.quarter);
  const open = GoalzShell.openingPeriod(d.periods_available, state.year, want);
  if (open !== want) {
    state.quarter = periodNumber(open);
    goalzState.save(state);
    d = await getDashboard(state.productId, state.year, state.quarter);
    if (seq !== loadSeq) return;
  }
  syncUrl();
  lastDash = d;
  document.title = `${d.product.name} · ${state.year}`;
  renderBar();
  loadLights();
  render(lastDash);
  renderGoals(lastDash);
  GoalzShell.refreshLegend("product");  // + the track-changes groups when app edits show
  applyMissing();
  renderTimeline();
  reopenPopover();
}

function syncUrl() {
  const url = productUrl(state.productId, state.year,
                         { tab: state.tab, period: state.quarter, missing: state.missing });
  if (location.pathname + location.search !== url) history.replaceState(null, "", url);
}

function showTab(tab, remember = true) {
  state.tab = tab === "goals" ? "goals" : "results";
  if (remember) ui.set("tab", state.tab);
  document.querySelectorAll(".gz-tabs [data-tab]").forEach(b => {
    b.setAttribute("aria-selected", String(b.dataset.tab === state.tab));
  });
  document.querySelectorAll("[data-tab-panel]").forEach(p => {
    p.hidden = p.dataset.tabPanel !== state.tab;
  });
  refreshClamps();  // a methodology cut on a hidden tab is measured once it shows
  syncUrl();
}

// FY only: the former timeline page, every metric quarter by quarter.
async function renderTimeline() {
  const box = document.getElementById("fy-timeline");
  box.hidden = state.quarter !== 0;
  if (state.quarter !== 0) return;
  const data = await getTimeline(state.productId, state.year).catch(() => null);
  const body = document.getElementById("tl-rows");
  body.innerHTML = "";
  if (!data) return;
  const cell = p => {
    const shown = p.is_fact ? p.result : p.target;
    if (shown === null || shown === undefined) return `<td class="num gnum tl-cell tl-blank">—</td>`;
    return `<td class="num gnum tl-cell ${p.is_fact ? "tl-fact" : "tl-plan"}">${p.is_fact ? "" : "~"}${fmtVal(shown)}</td>`;
  };
  data.metrics.forEach(m => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td class="left metric-name">${esc(m.name)}` +
      `${m.unit ? ` <span class="score-label">${esc(m.unit)}</span>` : ""}` +
      `${m.inverted ? ' <span class="score-label" title="меньше — лучше">↓</span>' : ""}</td>` +
      m.quarters.map(cell).join("") + cell(m.year).replace("tl-cell", "tl-cell grp-end") +
      `<td class="gnum tl-bench">${esc(m.benchmark || "—")}</td>`;
    body.appendChild(tr);
  });
}

// Product name and CPO are editable in place, from both tabs.
async function saveProductIdentity(name, cpoName) {
  await setProductIdentity(state.productId, name, cpoName);
  const p = products.find(x => x.id === state.productId);
  if (p) p.name = name;
  await load();
}

function renderProductIdentity(product) {
  const cpo = document.getElementById("cpo");
  const current = product.cpo_name || "";
  cpo.textContent = current || "— указать CPO —";
  cpo.onclick = () => startNameEdit(
    cpo, current, v => saveProductIdentity(product.name, v), { allowEmpty: true },
  );
  cpo.tabIndex = 0;
  cpo.setAttribute("role", "button");
  cpo.setAttribute("aria-label", current ? `CPO: ${current}, изменить` : "Указать CPO");
  cpo.onkeydown = e => {
    if ((e.key === "Enter" || e.key === " ") && e.target === cpo) { e.preventDefault(); cpo.onclick(); }
  };

  const btn = document.getElementById("product-rename");
  const nameSpan = document.getElementById("product-name-edit");
  btn.onclick = () => {
    btn.hidden = true;
    nameSpan.hidden = false;
    startNameEdit(nameSpan, product.name, async v => {
      await saveProductIdentity(v, product.cpo_name || "");
      nameSpan.hidden = true;
      btn.hidden = false;
    });
    // Escape/blur brings the button back even when nothing was saved.
    nameSpan.querySelector("input").addEventListener("blur", () => setTimeout(() => {
      nameSpan.hidden = true;
      btn.hidden = false;
    }, 0));
  };
}

function ddmmyyyy(iso) {
  if (!iso || iso.length !== 10) return iso || "";
  const [y, m, d] = iso.split("-");
  return `${d}.${m}.${y}`;
}

// The one bar (shell.js): product and year drop-downs keep the tab and period; periods the shown
// goals version lacks are greyed.
function renderBar() {
  const d = lastDash;
  const cur = products.find(p => p.id === state.productId) || (d ? d.product : null);
  GoalzShell.bar({
    page: "product",
    product: cur ? { id: cur.id, name: cur.name } : null,
    products: products.map(p => ({ id: p.id, name: p.name, years: p.years, state: lights[p.id] })),
    productHref: p => productUrl(p.id, GoalzShell.yearFor(p, state.year), { tab: state.tab, period: state.quarter }),
    year: state.year,
    years: d ? d.years : [state.year],
    yearHref: y => productUrl(state.productId, y, { tab: state.tab, period: state.quarter }),
    periods: PERIODS,
    available: d ? d.periods_available : PERIODS,
    active: PERIOD_LABEL(state.quarter),
    tabs: [["goals", "ЦЕЛИ"], ["results", "РЕЗУЛЬТАТЫ"]],
    tab: state.tab,
    on: {
      period: p => { state.quarter = periodNumber(p); goalzState.save(state); renderBar(); load(); },
      tab: t => { showTab(t); renderBar(); },
    },
  });
}

async function loadLights() {
  const year = state.year, quarter = state.quarter;
  const got = await GoalzShell.lights(year, quarter);
  if (year !== state.year || quarter !== state.quarter) return; // the period moved on meanwhile
  lights = got;
  renderBar();
}

async function init() {
  products = await getProductsOrNote();
  if (!products) return;
  // Restore the last-used product/year/quarter; fall back to the first product
  // when the remembered one no longer exists. Nothing saved: the last closed quarter.
  const closed = GoalzShell.lastClosedPeriod(new Date().getFullYear());
  const saved = goalzState.read({ productId: products[0].id, year: state.year,
                                  quarter: closed ? periodNumber(closed) : 1 });
  state.productId = products.some(p => p.id === saved.productId) ? saved.productId : products[0].id;
  state.year = saved.year;
  state.quarter = [0, 1, 2, 3, 4].includes(saved.quarter) ? saved.quarter : state.quarter;
  goalzState.save(state);
  const q = new URLSearchParams(location.search);
  // Карта's link (…&missing=<row>) opens the tab and period it names once, without saving the tab.
  state.missing = q.get("missing") || null;
  const tabParam = q.get("tab");
  state.tab = (tabParam || ui.get("tab", "results")) === "goals" ? "goals" : "results";
  document.getElementById("missing-chip-close").addEventListener("click", closeMissing);
  renderBar();
  showTab(state.tab, !state.missing);
  load();
}
init();
