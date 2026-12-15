// A clickable span / cell (names, values to edit) reachable by keyboard too: Tab to it, Enter or
// Space opens it, screen readers hear it as a button with `label`.
function keyActivate(el, label, open) {
  el.tabIndex = 0;
  el.setAttribute("role", "button");
  if (label) el.setAttribute("aria-label", label);
  el.addEventListener("keydown", e => {
    if ((e.key === "Enter" || e.key === " ") && e.target === el) { e.preventDefault(); open(); }
  });
}

// Shared number formatting for Goalz-tracker.
// Russian-style decimals: comma separator, thin-space thousands grouping (ru-RU locale).
// General rule: every value shows at least 4 significant display digits, at most 2 decimals
// (parity №12, as goalz-workbook/pages/common.py value):
//   1-2 int digits -> 2 decimals (5 -> "5,00", 12 -> "12,00")
//   3 int digits -> 1 decimal  (123 -> "123,0")
//   >=4 int digits -> 0 decimals (1234 -> "1 234")

function _decimalsFor(n) {
  const intDigits = Math.max(1, Math.floor(Math.abs(n)).toString().length);
  return Math.min(2, Math.max(0, 4 - intDigits));
}

// Value columns (target / result / year): the min-4-digit rule.
function fmtVal(v) {
  if (v === null || v === undefined || v === "") return "—";
  const n = Number(v);
  if (Number.isNaN(n)) return "—";
  const dec = _decimalsFor(n);
  return n.toLocaleString("ru-RU", { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

// Weight columns and coefficients (attainment, the headline scores): fixed 2 decimals.
function fmtFixed(v, decimals = 2) {
  if (v === null || v === undefined || v === "") return "—";
  const n = Number(v);
  if (Number.isNaN(n)) return "—";
  return n.toLocaleString("ru-RU", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

// Scores and attainment: a coefficient (1,00 == on target) with 2 decimals and no "%" sign,
// "1,06", the same figure the kit pages show (pages/common.py coef).
function fmtScore(v) {
  return fmtFixed(v, 2);
}

// Weight columns: one decimal unless the page's set needs two (setDecimals), e.g. "45,0 %".
function fmtPct(v, decimals = 1) {
  return v === null || v === undefined || v === "" ? "—" : fmtFixed(v, decimals) + "\u00a0%";  // no-break space: "%" never wraps alone
}

// The decimals a set of weights shown together uses (parity №12, as the kit's
// pages/common.py set_decimals): 1, unless rounding to 1 would make two different values read the
// same, then 2. Values are in percent ("8.75", "45.5"); blanks are left out.
function setDecimals(values) {
  const r = (n, d) => (Math.round(Math.abs(n) * 10 ** d + 1e-9) / 10 ** d) * Math.sign(n);
  const two = new Set(), one = new Set();
  values.forEach(v => {
    if (v === null || v === undefined || v === "" || Number.isNaN(Number(v))) return;
    const n2 = r(Number(v), 2);
    if (two.has(n2)) return;
    two.add(n2); one.add(r(n2, 1));
  });
  return one.size === two.size ? 1 : 2;
}


// Parse a user-typed number tolerant of the ru-RU formatting we display back:
// comma decimals ("12,5") and any-whitespace thousands separators ("1 234").
// \s covers regular, thin, and non-breaking spaces. Empty input -> null;
// anything unparseable -> NaN, which callers guard on to revert the field.
function parseNum(s) {
  if (s === null || s === undefined) return null;
  const t = String(s).trim();
  if (t === "") return null;
  return Number(t.replace(/\s/g, "").replace(",", "."));
}

// Inline text rename, shared by the editing page (metric / arch-goal names) and
// the dashboard header (product name / CPO). Escape cancels; empty or unchanged
// input reverts without a write. onSave is expected to trigger a reload.
function startNameEdit(span, current, onSave, { allowEmpty = false } = {}) {
  if (span.querySelector("input")) return;
  const input = document.createElement("input");
  input.className = "result-input name-input";
  input.value = current;
  span.textContent = "";
  span.appendChild(input);
  input.focus(); input.select();
  let cancelled = false;
  const commit = async () => {
    if (cancelled) return;
    const v = input.value.trim();
    if ((!v && !allowEmpty) || v === current) { span.textContent = current; return; }
    await onSave(v);
  };
  input.addEventListener("blur", commit);
  input.addEventListener("keydown", e => {
    if (e.key === "Enter") input.blur();
    if (e.key === "Escape") {
      cancelled = true;
      input.removeEventListener("blur", commit);
      span.textContent = current;
    }
  });
}

// ---------------------------------------------------------------- app edits
// A value changed in the app (backend app/change_log.py) carries «изменено в приложении ДД.ММ.ГГГГ,
// было …» and the kit's track-changes look (DESIGN.md "Track changes"; goalz-workbook/pages/diff.py):
// a number — old struck, then the new one with ▲ / ▼; text — old struck, new highlighted; a value that
// appeared — highlighted; one that went — struck. `ch` is {old, new, date} as /api/dashboard gives it
// (canonical text: "100", "0.9", "true"). Words a screen reader hears: было / стало / добавлено / удалено.
const _appEsc = s => String(s ?? "").replace(/[&<>"']/g, c =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const APP_FIELD_KIND = {
  weight: "pct", attainment: "score", attainment_cap: "clamp", attainment_floor: "clamp",
  include_in_semaforo: "bool", has_submetrics: "bool", inverted: "direction",
  name: "text", unit: "text", methodology: "text", reference_comments: "text", benchmark: "text",
};
const _APP_NUMERIC = new Set(["num", "pct", "score", "clamp"]);

// A logged value as the page shows it ("100,0", "45,0 %", "0,95", «да»); none → «—».
function appValueText(field, raw) {
  if (raw === null || raw === undefined || raw === "") return "—";
  const kind = APP_FIELD_KIND[field] || "num";
  if (kind === "pct") return fmtPct(Number(raw));
  if (kind === "score") return fmtScore(Number(raw));
  if (kind === "clamp") return fmtFixed(Number(raw) / 100, 2);
  if (kind === "bool") return raw === "true" ? "да" : "нет";
  if (kind === "direction") return raw === "lower_better" ? "меньше — лучше" : "больше — лучше";
  if (kind === "text") return String(raw);
  return fmtVal(Number(raw));
}

// Fact values (a KR's result, a submetric's value) show no note under the number: the note is the
// number's hover tooltip instead, so the fact column stays one clean number.
const APP_FACT_FIELDS = new Set(["result", "value"]);

// «изменено в приложении 15.12.2026, было 100,0» as plain text (a tooltip).
function appChangeTitle(field, ch, words = "изменено в приложении") {
  return ch ? `${words} ${ch.date}, было ${appValueText(field, ch.old)}` : "";
}

// «изменено в приложении 15.12.2026, было 100,0»: never shown as text on the page, only as the hover
// bubble of the cell it sits in (styles.css span.app-chg); screen readers still hear it.
function appChangeNote(field, ch, words = "изменено в приложении") {
  return ch ? `<span class="app-chg">${_appEsc(appChangeTitle(field, ch, words))}</span>` : "";
}

// The value with its change, then the note. `shown` (HTML) replaces the new value's text when given.
function appChangeHTML(field, ch, shown) {
  const sr = w => `<span class="sr-only">${w} </span>`;
  const kind = APP_FIELD_KIND[field] || "num";
  const o = appValueText(field, ch.old), n = shown ?? _appEsc(appValueText(field, ch.new));
  let look;
  if (ch.old === null || ch.old === undefined) look = `<ins class="tc tc-added">${sr("добавлено")}${n}</ins>`;
  else if (ch.new === null || ch.new === undefined) look = `<del class="tc tc-del">${sr("удалено")}${_appEsc(o)}</del>`;
  else if (_APP_NUMERIC.has(kind) && !Number.isNaN(Number(ch.old)) && !Number.isNaN(Number(ch.new)) &&
           Number(ch.new) !== Number(ch.old)) {
    const up = Number(ch.new) > Number(ch.old);
    // stacked, as the report's ЦЕЛИ: the old number on the first line, the new one with its arrow on the second
    look = `<del class="tc tc-old">${sr("было")}${_appEsc(o)}</del><br>` +
      `<ins class="tc tc-${up ? "up" : "down"}">${sr("стало")}${n} ` +
      `<span class="tc-arrow" aria-hidden="true">${up ? "▲" : "▼"}</span></ins>`;
  } else {
    look = `<del class="tc tc-old">${sr("было")}${_appEsc(o)}</del> <ins class="tc tc-text">${sr("стало")}${n}</ins>`;
  }
  if (APP_FACT_FIELDS.has(field)) {
    const tip = _appEsc(appChangeTitle(field, ch));
    return `<span class="app-chg-tip" tabindex="0" data-tip="${tip}">${look}<span class="sr-only">, ${tip}</span></span>`;
  }
  return look + appChangeNote(field, ch);
}

// A whole row's look: NEW (a KR added in the app) or moved here, as the report's rows; `prefix` is the
// tab's anchor prefix (gl- / res-). Returns {cls, lead}: the row's class and what starts its metric cell.
function appRowLook(row, prefix) {
  const look = row && row.look;
  if (look === "new") {
    return { cls: "row-new", lead: '<span class="badge badge-new">новая</span>',
             note: `<span class="app-chg">добавлено в приложении ${_appEsc(row.date)}</span>` };
  }
  if (look === "moved-to") {
    const words = `перенесён из «${row.from_goal || ""}» в приложении ${row.date}`;
    return { cls: "row-moved-to",
             lead: `<a class="mv-icon" href="#${prefix}${_appEsc(row.from_anchor)}" aria-label="${_appEsc(words)}" ` +
               `title="${_appEsc(words)}">${GoalzShell.MOVED_ICON_SVG}</a>`,
             note: `<span class="app-chg">${_appEsc(words)}</span>` };
  }
  return { cls: "", lead: "", note: "" };
}

// A row gone from its objective (deleted in the app, or moved away): {cls, metric} — the row's class
// and its metric cell; the caller fills the other cells (a removed row keeps the values it had).
function appGoneRow(r, prefix) {
  const sr = w => `<span class="sr-only">${w} </span>`;
  const unit = r.unit ? ` <span class="score-label">${_appEsc(r.unit)}</span>` : "";
  if (r.look === "removed") {
    return { cls: "row-removed",
             metric: `<span class="badge badge-removed">удалена</span><del class="tc tc-del">${sr("удалено")}${_appEsc(r.name)}</del>${unit}` +
               `<span class="app-chg">удалено в приложении ${_appEsc(r.date)}</span>` };
  }
  const words = `перенесён в «${r.to_goal || ""}» в приложении ${r.date}`;
  return { cls: "row-moved-from",
           metric: `<a class="mv-icon" href="#${prefix}${_appEsc(r.to_anchor)}" aria-label="${_appEsc(words)}" ` +
             `title="${_appEsc(words)}">${GoalzShell.MOVED_ICON_SVG}</a> <del class="tc tc-moved">${_appEsc(r.name)}</del>${unit}` +
             `<span class="app-chg">${_appEsc(words)}</span>` };
}
