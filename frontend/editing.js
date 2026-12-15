// Editing page: same instrument face as the dashboard, but every value is
// hover-to-edit, and rows/goals can be added or removed. Reads the same
// /api/dashboard payload; writes through the quarter + admin endpoints.
const state = { productId: null, year: new Date().getFullYear(), quarter: 2 };
rememberPopovers(GoalzShell.ui("edit"));   // the open popover survives a refresh
const esc = s => String(s ?? "").replace(/[&<>"']/g, c =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const semaColor = c => (["red", "orange", "grey", "green", "none"].includes(c) ? c : "none");

// field -> QuarterPatch / MetricQuarterIn key
const PATCH_KEY = { weight: "weight", target: "target_value", result: "result_value" };
// field -> MetricYearPatch key, used when the FY period (quarter 0) is selected.
const FY_KEY = { weight: "year_weight", target: "year_target", result: "year_result" };

// startNameEdit() lives in format.js — shared with the dashboard header.

function editableName(current, onSave) {
  const span = document.createElement("span");
  span.className = "editable-name";
  span.textContent = current;
  span.title = "Нажмите, чтобы переименовать";
  span.addEventListener("click", () => startNameEdit(span, current, onSave));
  keyActivate(span, `Переименовать: ${current}`, () => startNameEdit(span, current, onSave));
  return span;
}

// Attainment cell: shows the badge + value; clicking the value sets a manual
// override (typed as a percent, stored 0–1), and a trailing "*" marks an active override whose click
// offers to remove it (revert to automatic calculation).
// Same three fixed slots as the dashboard — mark, figure, asterisk — plus a
// fourth for the "clear override" control. Every slot is held open even when
// empty, so marks line up down the left, digits down the right, and a row that
// gains an asterisk or a clear button shifts nothing.
function renderAttainCell(td, m) {
  td.innerHTML = "";
  const wrap = document.createElement("span");
  wrap.className = "att-wrap";
  const hasVal = m.attainment !== null && m.attainment !== undefined;

  const color = hasVal ? semaColor(m.attainment_color) : "none";
  const badge = document.createElement("span");
  badge.className = `status-badge badge-${color}`;
  badge.textContent = semaMark(color);
  wrap.appendChild(badge);

  const val = document.createElement("span");
  val.className = "num att-pct" + (m.quarter_id != null || m.is_fy ? " attain-editable" : "");
  val.textContent = hasVal ? fmtScore(m.attainment) : "—";
  if (m.quarter_id != null || m.is_fy) {
    val.title = "Нажмите, чтобы задать выполнение вручную";
    val.addEventListener("click", () => startAttainEdit(val, m));
    keyActivate(val, "Задать выполнение вручную", () => startAttainEdit(val, m));
  }
  wrap.appendChild(val);

  // One asterisk, one meaning: the row's readings disagree. Clicking it opens
  // the comparison rather than editing, so it never collides with the
  // click-to-edit on the figure itself.
  if (attainmentConflict(m)) {
    const star = document.createElement("button");
    star.className = "att-star"; star.textContent = "*";
    star.dataset.pop = `att:${m.id}`;
    star.title = star.ariaLabel = "Значения расходятся — нажмите, чтобы сравнить";
    star.addEventListener("click", e => {
      e.stopPropagation();
      openAttainmentPopover(e.target, m);
    });
    wrap.appendChild(star);
  } else {
    const pad = document.createElement("span");
    pad.className = "att-star att-star-empty"; pad.textContent = "*";
    pad.setAttribute("aria-hidden", "true");
    wrap.appendChild(pad);
  }

  const clear = document.createElement("button");
  clear.className = "manual-clear"; clear.textContent = "×";
  if (m.attainment_manual) {
    clear.title = clear.ariaLabel = "Задано вручную — нажмите, чтобы убрать";
    clear.addEventListener("click", async e => {
      e.stopPropagation();
      if (!confirm("Убрать выполнение, заданное вручную, и считать его автоматически?")) return;
      await setRowManualAttainment(m, null);
      await load();
    });
  } else {
    clear.className += " manual-clear-empty";
    clear.setAttribute("aria-hidden", "true");
    clear.tabIndex = -1;
  }
  wrap.appendChild(clear);
  td.appendChild(wrap);
}

function startAttainEdit(valSpan, m) {
  if (valSpan.querySelector("input")) return;
  const input = document.createElement("input");
  input.className = "result-input num";
  // Typed as a coefficient, like it is shown ("1,06"; 1,00 = on target); stored as the same 0–1 fraction.
  input.value = m.attainment_manual && m.attainment != null ? fmtFixed(m.attainment, 2) : "";
  input.placeholder = "1,00";
  valSpan.textContent = "";
  valSpan.appendChild(input);
  input.focus(); input.select();
  let cancelled = false;
  const commit = async () => {
    if (cancelled) return;
    const coef = parseNum(input.value);
    if (Number.isNaN(coef)) { load(); return; }
    await setRowManualAttainment(m, coef);
    await load();
  };
  const onBlur = () => trackSave(commit());
  input.addEventListener("blur", onBlur);
  input.addEventListener("keydown", e => {
    if (e.key === "Enter") input.blur();
    if (e.key === "Escape") { cancelled = true; input.removeEventListener("blur", onBlur); load(); }
  });
}

function editCell(m, field) {
  const td = document.createElement("td");
  td.className = "num edit-cell";
  td.dataset.field = field;
  td.dataset.mid = m.id;
  if (m.quarter_id != null) td.dataset.qid = m.quarter_id;
  const raw = m[field];
  td.dataset.val = raw ?? "";
  td.textContent = field === "weight" ? fmtPct(raw) : fmtVal(raw);
  // «изменено в приложении …, было …» under the value (kept when an edit is cancelled)
  const chg = (m.app_changes || {})[field];
  if (APP_FACT_FIELDS.has(field)) { if (chg) { td.dataset.tip = appChangeTitle(field, chg); td.classList.add("app-chg-tip"); } }
  td.dataset.note = APP_FACT_FIELDS.has(field) ? "" : appChangeNote(field, chg);
  td.insertAdjacentHTML("beforeend", td.dataset.note);
  td.addEventListener("click", () => startEdit(td));
  keyActivate(td, null, () => startEdit(td));
  return td;
}

// Saves started by leaving a cell (blur); «Сохранить» waits for them before its own pass.
const pendingSaves = new Set();
function trackSave(p) {
  pendingSaves.add(p);
  p.finally(() => pendingSaves.delete(p));
  return p;
}

function startEdit(cell) {
  if (cell.querySelector("input")) return;
  const field = cell.dataset.field;
  cell.textContent = "";
  const input = document.createElement("input");
  input.className = "result-input num";
  input.value = cell.dataset.val;
  cell.appendChild(input); input.focus(); input.select();
  let cancelled = false;
  const render = () => {
    const v = cell.dataset.val === "" ? null : Number(cell.dataset.val);
    cell.textContent = field === "weight" ? fmtPct(v) : fmtVal(v);
    cell.insertAdjacentHTML("beforeend", cell.dataset.note || "");
  };
  const commit = async () => {
    if (cancelled) return;
    const val = parseNum(input.value);
    if (Number.isNaN(val)) { render(); return; }
    if (state.quarter === 0) {
      // FY period: weight/target/result live on the metric, not a quarter row.
      await setMetricYear(Number(cell.dataset.mid), { [FY_KEY[field]]: val });
    } else if (cell.dataset.qid) {
      await patchQuarter(Number(cell.dataset.qid), { [PATCH_KEY[field]]: val });
    } else {
      await adminCreate("quarter", { metric_id: Number(cell.dataset.mid), quarter: state.quarter, [PATCH_KEY[field]]: val });
    }
    await load();
  };
  const onBlur = () => trackSave(commit());
  input.addEventListener("blur", onBlur);
  input.addEventListener("keydown", e => {
    if (e.key === "Enter") input.blur();
    if (e.key === "Escape") { cancelled = true; input.removeEventListener("blur", onBlur); render(); }
  });
}

const CLAMP_TITLE = {
  attainment_cap: "Выполнение не выше этого значения. По умолчанию 1,50.",
  attainment_floor: "Ниже этого значения выполнение считается как 0. По умолчанию 0 — без порога.",
};

// Cap and Min are metric-level and stored as percent, but the column sits beside
// Attain, so it shows the 0–1 scale and converts on both sides. Blank means "no
// explicit value" and renders as an em dash — the default lives in the tooltip
// rather than being pre-filled, so an inherited value is never mistaken for a set one.
function clampCell(m, field) {
  const td = document.createElement("td");
  td.className = "num edit-cell clamp-col";
  const norm = m[field] == null ? null : m[field] / 100;
  td.dataset.val = norm == null ? "" : String(norm);
  td.textContent = norm == null ? "—" : fmtFixed(norm, 2);
  td.title = CLAMP_TITLE[field];
  td.insertAdjacentHTML("beforeend", appChangeNote(field, (m.app_changes || {})[field]));
  td.addEventListener("click", () => startClampEdit(td, m.id, field));
  keyActivate(td, CLAMP_TITLE[field], () => startClampEdit(td, m.id, field));
  return td;
}

function startClampEdit(cell, metricId, field) {
  if (cell.querySelector("input")) return;
  const input = document.createElement("input");
  input.className = "result-input num";
  input.value = cell.dataset.val;
  input.placeholder = field === "attainment_cap" ? "1,50" : "0";
  cell.textContent = "";
  cell.appendChild(input); input.focus(); input.select();
  let cancelled = false;
  const render = () => {
    const v = cell.dataset.val === "" ? null : Number(cell.dataset.val);
    cell.textContent = v == null ? "—" : fmtFixed(v, 2);
  };
  const commit = async () => {
    if (cancelled) return;
    const text = input.value.trim();
    if (text === "") {
      await setMetricClamps(metricId, { [field]: null });
      await load();
      return;
    }
    const val = parseNum(text);
    if (Number.isNaN(val) || val < 0) { render(); return; }
    await setMetricClamps(metricId, { [field]: val * 100 });
    await load();
  };
  const onBlur = () => trackSave(commit());
  input.addEventListener("blur", onBlur);
  input.addEventListener("keydown", e => {
    if (e.key === "Enter") input.blur();
    if (e.key === "Escape") { cancelled = true; input.removeEventListener("blur", onBlur); render(); }
  });
}

function metricRow(m) {
  const tr = document.createElement("tr");
  // app edits (format.js): the row's look (NEW / moved here) and «изменено в приложении …» notes
  const ch = m.app_changes || {};
  const note = (el, field) => el.insertAdjacentHTML("beforeend", appChangeNote(field, ch[field]));
  const look = appRowLook(m.app_row, "ed-");
  tr.dataset.item = m.id;
  tr.id = `ed-${m.anchor}`;
  if (look.cls) tr.classList.add(look.cls);

  const name = document.createElement("td");
  name.className = "left metric-name";
  // off target is shown by the red ■ band; ⚑ means a data problem to check (DESIGN.md)
  name.appendChild(editableName(m.name, async v => {
    await setMetricName(m.id, v);
    await load();
  }));
  const unit = document.createElement("span");
  unit.className = "score-label"; unit.textContent = " " + (m.unit || "");
  name.appendChild(unit);
  name.insertAdjacentHTML("afterbegin", look.lead);
  name.insertAdjacentHTML("beforeend", look.note);
  note(name, "name");

  // Methodology: free-text, saved on blur. It feeds no score, so no reload —
  // that keeps the cursor in place while typing across rows.
  const meth = document.createElement("td");
  meth.className = "left meth-cell";
  const methInput = document.createElement("input");
  methInput.className = "cell-input meth-input";
  methInput.value = methInput.dataset.orig = m.methodology || "";
  methInput.placeholder = "—";
  methInput.title = m.methodology || "Методика";
  methInput.setAttribute("aria-label", `Методика: ${m.name}`);
  methInput.addEventListener("change", () => {
    const v = methInput.value.trim();
    methInput.dataset.orig = methInput.value;
    methInput.title = v || "Методика";
    setMetricMethodology(m.id, v || null);
  });
  meth.appendChild(methInput);
  note(meth, "methodology");

  const attain = document.createElement("td");
  attain.className = "num attain";
  renderAttainCell(attain, m);
  note(attain, "attainment");

  const year = document.createElement("td");
  year.className = "num year-col";
  year.innerHTML = fmtVal(m.year_target) +
    (m.year_target_mirrors_q4 ? '<span class="chip-q4">=Q4</span>' : "") +
    (state.quarter === 0 ? "" : appChangeNote("year_target", ch.year_target));

  // Benchmark: one free-form text note per metric (not period-specific), saved on
  // blur via the annual endpoint. It feeds no score, so no reload.
  const bench = document.createElement("td");
  bench.className = "benchmark-col";
  const benchInput = document.createElement("input");
  benchInput.className = "cell-input";
  benchInput.value = benchInput.dataset.orig = m.benchmark ?? "";
  benchInput.placeholder = "—";
  benchInput.title = m.benchmark || "Бенчмарк";
  benchInput.setAttribute("aria-label", `Бенчмарк: ${m.name}`);
  benchInput.addEventListener("change", () => {
    const v = benchInput.value.trim();
    benchInput.dataset.orig = benchInput.value;
    benchInput.title = v || "Бенчмарк";
    setMetricYear(m.id, { benchmark: v || null });
  });
  bench.appendChild(benchInput);
  note(bench, "benchmark");

  const sem = document.createElement("td");
  sem.className = "sem-col";
  const box = document.createElement("input");
  box.type = "checkbox"; box.className = "sem-box";
  box.checked = m.include_in_semaforo;
  box.title = m.include_in_semaforo ? "Учитывается в светофоре" : "Не учитывается в светофоре";
  box.addEventListener("change", async () => {
    await setMetricSemaforo(m.id, box.checked);
    await load();
  });
  sem.appendChild(box);
  note(sem, "include_in_semaforo");

  const subChk = document.createElement("td");
  subChk.className = "sem-col";
  const sbox = document.createElement("input");
  sbox.type = "checkbox"; sbox.className = "sem-box";
  sbox.checked = m.has_submetrics;
  sbox.title = "Есть подпоказатели";
  sbox.addEventListener("change", async () => {
    await setMetricHasSubmetrics(m.id, sbox.checked);
    await load();
  });
  subChk.appendChild(sbox);
  note(subChk, "has_submetrics");

  const invChk = document.createElement("td");
  invChk.className = "sem-col";
  const ibox = document.createElement("input");
  ibox.type = "checkbox"; ibox.className = "sem-box";
  ibox.checked = m.inverted;
  ibox.title = "Обратная шкала — выполнение = план ÷ факт";
  ibox.addEventListener("change", async () => {
    await setMetricInverted(m.id, ibox.checked);
    await load();
  });
  invChk.appendChild(ibox);
  note(invChk, "inverted");

  const actions = document.createElement("td");
  const del = document.createElement("button");
  del.className = "del-btn"; del.title = del.ariaLabel = "Удалить KR"; del.textContent = "×";
  del.addEventListener("click", async () => {
    if (!confirm(`Удалить KR «${m.name}»? Удалятся и все его кварталы.`)) return;
    await adminDelete("metric", m.id);
    await load();
  });
  actions.appendChild(del);

  tr.append(editCell(m, "weight"), name, meth, editCell(m, "target"),
    editCell(m, "result"), attain, year, bench, sem, subChk, invChk,
    clampCell(m, "attainment_cap"), clampCell(m, "attainment_floor"), actions);
  return tr;
}

// A KR gone from its objective in the app (deleted: the weight and plan it had; moved away: a link to
// its new place) — read-only, the report's row looks.
function goneRow(r) {
  const tr = document.createElement("tr");
  const gone = appGoneRow(r, "ed-");
  tr.className = gone.cls;
  if (r.anchor) tr.id = `ed-${r.anchor}`;
  const removed = r.look === "removed";
  tr.innerHTML = `<td class="num">${removed ? fmtPct(r.weight) : ""}</td><td class="left metric-name">${gone.metric}</td>` +
    `<td></td><td class="num">${removed ? fmtVal(r.target) : ""}</td><td colspan="10"></td>`;
  return tr;
}

// A sub-metric deleted in the app (read-only, the «удалена» row look).
function removedSubRow(r) {
  const tr = document.createElement("tr");
  tr.className = "submetric-row row-removed";
  tr.innerHTML = `<td class="num"></td><td class="left submetric-name">` +
    `${appGoneRow({ look: "removed", name: r.name, date: r.date }, "ed-").metric}</td><td colspan="12"></td>`;
  return tr;
}

function subEditCell(s, field) {
  const td = document.createElement("td");
  td.className = "num edit-cell";
  td.dataset.field = field;
  td.dataset.sid = s.id;
  if (s.quarter_id != null) td.dataset.qid = s.quarter_id;
  td.dataset.val = s[field] ?? "";
  td.textContent = fmtVal(s[field]);
  const chg = (s.app_changes || {})[field];
  if (APP_FACT_FIELDS.has(field)) { if (chg) { td.dataset.tip = appChangeTitle(field, chg); td.classList.add("app-chg-tip"); } }
  td.dataset.note = APP_FACT_FIELDS.has(field) ? "" : appChangeNote(field, chg);  // kept when an edit is cancelled
  td.insertAdjacentHTML("beforeend", td.dataset.note);
  // FY: a sub-metric's values live on its quarters; the year shows them, it does not edit them
  if (state.quarter === 0) td.classList.remove("edit-cell");
  else {
    td.addEventListener("click", () => subStartEdit(td));
    keyActivate(td, null, () => subStartEdit(td));
  }
  return td;
}

function subStartEdit(cell) {
  if (cell.querySelector("input")) return;
  const field = cell.dataset.field;
  cell.textContent = "";
  const input = document.createElement("input");
  input.className = "result-input num";
  input.value = cell.dataset.val;
  cell.appendChild(input); input.focus(); input.select();
  let cancelled = false;
  const render = () => {
    cell.textContent = fmtVal(cell.dataset.val === "" ? null : Number(cell.dataset.val));
    cell.insertAdjacentHTML("beforeend", cell.dataset.note || "");
  };
  const commit = async () => {
    if (cancelled) return;
    const val = parseNum(input.value);
    if (Number.isNaN(val)) { render(); return; }
    if (cell.dataset.qid) {
      await patchSubmetricQuarter(Number(cell.dataset.qid), { [field]: val });
    } else {
      await adminCreate("submetric-quarter",
        { sub_metric_id: Number(cell.dataset.sid), quarter: state.quarter, [field]: val });
    }
    await load();
  };
  const onBlur = () => trackSave(commit());
  input.addEventListener("blur", onBlur);
  input.addEventListener("keydown", e => {
    if (e.key === "Enter") input.blur();
    if (e.key === "Escape") { cancelled = true; input.removeEventListener("blur", onBlur); render(); }
  });
}

function subMetricRow(m, s) {
  const tr = document.createElement("tr");
  tr.className = "submetric-row";
  const name = document.createElement("td");
  name.className = "left submetric-name"; name.textContent = s.name;
  const look = appRowLook(s.app_row, "ed-");  // added in the app: the NEW look
  if (look.cls) tr.classList.add(look.cls);
  name.insertAdjacentHTML("afterbegin", look.lead);
  name.insertAdjacentHTML("beforeend", look.note + appChangeNote("name", (s.app_changes || {}).name));
  const meth = document.createElement("td"); meth.className = "left";  // methodology (n/a for sub-metrics)
  const weight = document.createElement("td"); weight.className = "num";
  const attain = document.createElement("td"); attain.className = "num";
  const year = document.createElement("td"); year.className = "num";
  const bench = document.createElement("td"); bench.className = "num";  // benchmark (n/a for sub-metrics)
  const sem = document.createElement("td"); sem.className = "sem-col";
  const subc = document.createElement("td"); subc.className = "sem-col";
  const invc = document.createElement("td"); invc.className = "sem-col";
  const actions = document.createElement("td");
  const del = document.createElement("button");
  del.className = "del-btn"; del.title = del.ariaLabel = "Удалить подпоказатель"; del.textContent = "×";
  del.addEventListener("click", async () => {
    if (!confirm(`Удалить подпоказатель «${s.name}»?`)) return;
    await adminDelete("submetric", s.id);
    await load();
  });
  actions.appendChild(del);
  const capPad = document.createElement("td"); capPad.className = "num";
  const minPad = document.createElement("td"); minPad.className = "num";
  tr.append(weight, name, meth, subEditCell(s, "target"), subEditCell(s, "value"),
    attain, year, bench, sem, subc, invc, capPad, minPad, actions);
  return tr;
}

async function addSubmetric(metricId) {
  const name = prompt("Название нового подпоказателя:");
  if (!name || !name.trim()) return;
  const { id } = await adminCreate("submetric", { metric_id: metricId, name: name.trim() });
  if (state.quarter !== 0) await adminCreate("submetric-quarter", { sub_metric_id: id, quarter: state.quarter });
  await load();
}

async function addMetric(goalId) {
  const name = prompt("Название нового KR:");
  if (!name || !name.trim()) return;
  const { id } = await adminCreate("metric", {
    product_id: state.productId, arch_goal_id: goalId, year: state.year, name: name.trim(),
  });
  // FY (quarter 0) keeps its values on the metric, so it needs no quarter row.
  if (state.quarter !== 0) await adminCreate("quarter", { metric_id: id, quarter: state.quarter });
  await load();
}

// Explicit Save: flush every editable field currently on the interface to the
// DB in one pass. Edits already auto-save on blur; this re-commits the visible
// state as-is (and materializes any not-yet-persisted cells).
async function saveAll() {
  // a cell still being typed in saves first, so the pass below reads its new value, not the old one
  if (document.activeElement && document.activeElement.matches("#rows input")) document.activeElement.blur();
  await Promise.allSettled([...pendingSaves]);
  const btn = document.getElementById("save-all");
  const status = document.getElementById("save-status");
  btn.disabled = true;
  status.className = "score-label";
  status.textContent = "Сохранение…";
  try {
    if (state.quarter === 0) {
      // FY period: flush each metric's annual weight/target/result in one pass.
      const perMetric = {};  // mid -> MetricYearPatch
      document.querySelectorAll("#rows td.edit-cell[data-mid]").forEach(td => {
        const key = FY_KEY[td.dataset.field];
        if (!key) return;
        (perMetric[td.dataset.mid] ??= {})[key] = td.dataset.val === "" ? null : Number(td.dataset.val);
      });
      await Promise.all(Object.entries(perMetric).map(([mid, p]) => setMetricYear(Number(mid), p)));
      await load();
      status.textContent = `Сохранено ✓ ${new Date().toLocaleTimeString("ru-RU")}`;
      btn.disabled = false;
      return;
    }
    const quarterPatch = {}, quarterCreate = {};  // qid->{key:val} / mid->{key:val}
    document.querySelectorAll("#rows td.edit-cell[data-mid]").forEach(td => {
      const key = PATCH_KEY[td.dataset.field];
      if (!key) return;
      const val = td.dataset.val === "" ? null : Number(td.dataset.val);
      if (td.dataset.qid) (quarterPatch[td.dataset.qid] ??= {})[key] = val;
      else (quarterCreate[td.dataset.mid] ??= {})[key] = val;
    });
    const subPatch = {}, subCreate = {};  // qid->{field:val} / sid->{field:val}
    document.querySelectorAll("#rows td.edit-cell[data-sid]").forEach(td => {
      const val = td.dataset.val === "" ? null : Number(td.dataset.val);
      if (td.dataset.qid) (subPatch[td.dataset.qid] ??= {})[td.dataset.field] = val;
      else (subCreate[td.dataset.sid] ??= {})[td.dataset.field] = val;
    });
    const hasVal = o => Object.values(o).some(v => v !== null);
    const tasks = [];
    for (const [qid, p] of Object.entries(quarterPatch)) tasks.push(patchQuarter(Number(qid), p));
    for (const [mid, p] of Object.entries(quarterCreate))
      if (hasVal(p)) tasks.push(adminCreate("quarter", { metric_id: Number(mid), quarter: state.quarter, ...p }));
    for (const [qid, p] of Object.entries(subPatch)) tasks.push(patchSubmetricQuarter(Number(qid), p));
    for (const [sid, p] of Object.entries(subCreate))
      if (hasVal(p)) tasks.push(adminCreate("submetric-quarter", { sub_metric_id: Number(sid), quarter: state.quarter, ...p }));
    await Promise.all(tasks);
    await load();
    status.textContent = `Сохранено ✓ ${new Date().toLocaleTimeString("ru-RU")}`;
  } catch (e) {
    status.className = "score-label save-error";
    status.textContent = "Не удалось сохранить — попробуйте ещё раз";
  } finally {
    btn.disabled = false;
  }
}

let loadSeq = 0;
async function load() {
  const seq = ++loadSeq;
  const d = await getDashboard(state.productId, state.year, state.quarter);
  if (seq !== loadSeq) return; // a later pick is loading: this answer is stale
  lastDash = d;
  renderBar();
  const [year, quarter] = [state.year, state.quarter];
  GoalzShell.lights(year, quarter).then(got => {
    if (year !== state.year || quarter !== state.quarter) return; // the period moved on meanwhile
    lights = got;
    renderBar();
  });
  const v = document.getElementById("validator");
  v.textContent = `Σ вес ${fmtFixed(d.weight_sum)} %${d.weights_valid ? " ✓" : ""}`;
  v.className = d.weights_valid ? "validator" : "validator invalid";
  document.getElementById("cpo").textContent = d.product.cpo_name;

  const body = document.getElementById("rows");
  body.innerHTML = "";
  d.groups.forEach(g => {
    const rows = [];
    g.metrics.forEach(m => {
      rows.push(metricRow(m));
      if (m.has_submetrics) {
        m.submetrics.forEach(s => rows.push(subMetricRow(m, s)));
        (m.app_sub_removed || []).forEach(r => rows.push(removedSubRow(r)));
        const addRow = document.createElement("tr");
        addRow.className = "submetric-row";
        const cell = document.createElement("td");
        cell.colSpan = 14; cell.className = "left submetric-name";
        const b = document.createElement("button");
        b.className = "tool-btn tool-btn-sm"; b.textContent = "+ подпоказатель";
        b.addEventListener("click", () => addSubmetric(m.id));
        cell.appendChild(b);
        addRow.appendChild(cell);
        rows.push(addRow);
      }
    });
    (g.app_rows || []).forEach(r => rows.push(goneRow(r)));
    // The goal ("objective") cell carries everything for the arch-goal: its
    // editable name, the summed weight, the calculated subtotal attainment, and
    // the "+ KR" button. There is no separate subtotal row anymore.
    const goalCell = document.createElement("td");
    goalCell.className = "left goal-col";
    if (g.app_row) goalCell.insertAdjacentHTML("beforeend", '<span class="badge badge-new">новая</span>');
    goalCell.appendChild(editableName(g.name, async v => {
      await setArchGoalName(g.id, v);
      await load();
    }));
    goalCell.insertAdjacentHTML("beforeend", appChangeNote("name", (g.app_changes || {}).name));
    // Weight and attainment share one line, side by side, under the goal name.
    const stats = document.createElement("div");
    stats.className = "goal-stats";
    const gw = document.createElement("span");
    gw.className = "goal-weight";
    gw.textContent = fmtPct(g.weight);
    gw.title = "Сумма весов KR этой цели";
    const gsub = document.createElement("span");
    gsub.className = "goal-subtotal";
    gsub.textContent = fmtScore(g.subtotal);
    gsub.title = "Взвешенное выполнение цели";
    stats.append(gw, gsub);
    goalCell.appendChild(stats);
    const addBtn = document.createElement("button");
    addBtn.className = "tool-btn tool-btn-sm goal-add";
    addBtn.textContent = "+ KR";
    addBtn.addEventListener("click", () => addMetric(g.id));
    goalCell.appendChild(addBtn);

    if (rows.length) {
      goalCell.rowSpan = rows.length;
      rows[0].classList.add("group-start");
      rows[0].prepend(goalCell);
      rows.forEach(tr => body.appendChild(tr));
    } else {
      // A goal with no metrics yet still needs one row to host the goal cell so
      // its "+ KR" button stays reachable.
      const empty = document.createElement("tr");
      empty.className = "group-start";
      goalCell.rowSpan = 1;
      const pad = document.createElement("td"); pad.colSpan = 14;
      empty.append(goalCell, pad);
      body.appendChild(empty);
    }
  });

  // Objectives deleted in the app, with their KRs (read-only rows).
  (d.app_removed_goals || []).forEach(g => {
    const rows = g.rows.map(goneRow);
    const goalCell = document.createElement("td");
    goalCell.className = "left goal-col";
    goalCell.innerHTML = `<span class="badge badge-removed">удалена</span><del class="tc tc-del">` +
      `<span class="sr-only">удалено </span>${esc(g.name)}</del><span class="app-chg">удалено в приложении ${esc(g.date)}</span>`;
    if (!rows.length) {
      const pad = document.createElement("tr");
      pad.appendChild(document.createElement("td")).colSpan = 14;
      rows.push(pad);
    }
    goalCell.rowSpan = rows.length;
    rows[0].classList.add("group-start");
    rows[0].prepend(goalCell);
    rows.forEach(tr => body.appendChild(tr));
  });
  GoalzShell.refreshLegend("edit");  // + the track-changes groups when app edits show

  // Grand total row: the sum of every metric weight across all goals, so weights
  // can be balanced to 100 % at a glance (red until they do), plus the overall
  // weighted result. Mirrors the dashboard's total line.
  const total = document.createElement("tr");
  total.className = "total-row";
  const tGoal = document.createElement("td"); tGoal.className = "goal-col";
  const tWeight = document.createElement("td");
  tWeight.className = "num" + (d.weights_valid ? "" : " invalid");
  tWeight.textContent = fmtPct(d.weight_sum) + (d.weights_valid ? " ✓" : "");
  tWeight.title = "Сумма весов всех KR — должна быть 100 %";
  const tLabel = document.createElement("td");
  tLabel.className = "left"; tLabel.textContent = "Итого";
  const tMeth = document.createElement("td");
  // Target and result have no total; the weighted result sits in the Attain
  // column proper, in the same slots as the rows above it, so it lines up.
  const tSkip = document.createElement("td"); tSkip.colSpan = 2;
  const tVal = document.createElement("td");
  tVal.className = "num attain";
  tVal.innerHTML = attainmentSlotsHTML(fmtScore(d.weighted_result));
  const tPad = document.createElement("td"); tPad.colSpan = 8;
  total.append(tGoal, tWeight, tLabel, tMeth, tSkip, tVal, tPad);
  body.appendChild(total);
  reopenPopover();
}

// The one bar: Карта продуктов › Правка значений › <Продукт> ▾ › <год> ▾ › Q1 … FY. Every period is
// open here (R9: a quarter the goals lack can be started); the year list adds the year after the
// latest one, to start a new year. No 1–4 / Y shortcuts on this page, and switching away from
// unsaved edits asks first.
let products = [];
let lights = {};              // each product's results light for the shown period
let lastDash = null;

// A value being typed (an open cell, saved on blur) or a text cell changed but not yet saved.
function unsavedEdits() {
  if (document.querySelector("#rows input.result-input")) return true;
  return [...document.querySelectorAll("#rows input.cell-input")].some(i => i.value !== (i.dataset.orig ?? i.value));
}

function leaveEdits() {
  return !unsavedEdits() || confirm("Есть несохранённые изменения — они пропадут. Перейти без сохранения?");
}

function renderBar() {
  const d = lastDash;
  const cur = products.find(p => p.id === state.productId) || null;
  const link = (pid, y) => `${GOALZ_BASE}/edit?product=${pid}&year=${y}&period=${PERIOD_LABEL(state.quarter)}`;
  const years = [...new Set([...(d ? d.years : []), state.year])].sort((a, b) => a - b);
  years.push(years[years.length - 1] + 1);
  GoalzShell.bar({
    page: "edit", title: "Правка значений",
    product: cur, products: products.map(p => ({ id: p.id, name: p.name, years: p.years, state: lights[p.id] })),
    productHref: p => link(p.id, GoalzShell.yearFor(p, state.year)),
    year: state.year, years, yearHref: y => link(state.productId, y),
    periods: PERIODS, available: PERIODS, active: PERIOD_LABEL(state.quarter),
    keys: false, guard: leaveEdits,
    on: { period: p => { state.quarter = periodNumber(p); goalzState.save(state); renderBar(); load(); } },
  });
}

async function init() {
  products = await getProductsOrNote();
  if (!products) return;
  const saved = goalzState.read({ productId: products[0].id, year: state.year, quarter: state.quarter });
  state.productId = products.some(p => p.id === saved.productId) ? saved.productId : products[0].id;
  state.year = saved.year;
  state.quarter = [0, 1, 2, 3, 4].includes(saved.quarter) ? saved.quarter : state.quarter;
  goalzState.save(state);
  document.getElementById("save-all").addEventListener("click", saveAll);
  document.getElementById("add-goal").addEventListener("click", async () => {
    const name = prompt("Название новой цели:");
    if (!name || !name.trim()) return;
    await adminCreate("arch-goal", { product_id: state.productId, year: state.year, name: name.trim() });
    await load();
  });
  renderBar(); load();
}
init();
