// The path the app is served under ("/demo" on the public site, "" locally). The server
// puts it into every page as window.GOALZ_BASE; every URL below starts with it.
const GOALZ_BASE = window.GOALZ_BASE || "";
const appPath = () => location.pathname.slice(GOALZ_BASE.length) || "/";

// A refused request as an error to show: the server's own words (Russian), else a plain line.
async function _refusal(resp) {
  const detail = await resp.json().then(b => b.detail).catch(() => null);
  if (typeof detail === "string" && detail) return new Error(detail);
  if (Array.isArray(detail)) return new Error("Значение не подходит для этого поля.");
  return new Error(`Сервер не выполнил запрос (код ${resp.status}).`);
}

async function _json(resp) {
  if (!resp.ok) throw await _refusal(resp);
  return resp.json();
}

// Selected product / year / quarter, remembered across refreshes and shared by
// every page (dashboard, editing, setup). quarter 0 == the Full-Year (FY) period.
// A year the app can show (a cleared or mistyped year field never becomes year 0).
const validYear = y => Number.isInteger(y) && y >= 2000 && y <= 2100;
// A year field's value: the typed year, or null (the field is put back to `current`).
function yearInput(input, current) {
  const y = parseInt(input.value, 10);
  if (validYear(y)) return y;
  input.value = current;
  return null;
}
const goalzState = {
  read(defaults) {
    const num = (k, d) => {
      const v = localStorage.getItem("goalz." + k);
      const n = Number(v);
      return v === null || v === "" || Number.isNaN(n) || (k === "year" && !validYear(n)) ? d : n;
    };
    const out = {
      productId: num("productId", defaults.productId),
      year: num("year", defaults.year),
      quarter: num("quarter", defaults.quarter),
    };
    // A link (the Data menu, an old bookmark, /product/{id}/{year}) names the
    // product, year and period; it wins over the remembered selection.
    const q = new URLSearchParams(location.search);
    const path = appPath().match(/^\/product\/(\d+)\/(\d{4})/);
    const pid = path ? path[1] : q.get("product");
    const year = path ? path[2] : q.get("year");
    if (pid && !Number.isNaN(Number(pid))) out.productId = Number(pid);
    if (year && validYear(Number(year))) out.year = Number(year);
    const p = (q.get("period") || q.get("quarter") || "").toUpperCase();
    if (p === "FY" || p === "0") out.quarter = 0;
    else if (/^Q?[1-4]$/.test(p)) out.quarter = Number(p.replace("Q", ""));
    return out;
  },
  save(s) {
    for (const k of ["productId", "year", "quarter"])
      if (s[k] !== null && s[k] !== undefined && (k !== "year" || validYear(s[k])))
        localStorage.setItem("goalz." + k, s[k]);
  },
};
const getProducts = () => fetch(GOALZ_BASE + "/api/products").then(_json);
// The products, or null with a note on the page when there are none yet (a fresh database).
async function getProductsOrNote() {
  const products = await getProducts();
  if (products.length) return products;
  const main = document.querySelector("main") || document.body;
  main.insertAdjacentHTML("afterbegin", '<p class="gz-empty-note">Продуктов пока нет. ' +
    `<a href="${GOALZ_BASE}/import">Импортируйте файл целей</a>, чтобы начать.</p>`);
  return null;
}
const getDashboard = (pid, year, quarter) =>
  fetch(GOALZ_BASE + `/api/dashboard?product_id=${pid}&year=${year}&quarter=${quarter}`).then(_json);
const getTimeline = (pid, year) =>
  fetch(GOALZ_BASE + `/api/timeline?product_id=${pid}&year=${year}`).then(_json);
// Evaluate page: the workbook itself is the payload, so this one posts
// multipart/form-data rather than JSON. Nothing is stored server-side.
const postEvaluate = (file, pid, year, quarter) => {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("product_id", pid);
  fd.append("year", year);
  fd.append("quarter", quarter);
  // a rejection says what was wrong with the workbook (the server's detail, _refusal)
  return fetch(GOALZ_BASE + "/api/evaluate", { method: "POST", body: fd }).then(_json);
};
// Import page. analyze takes the file itself (multipart); preview and apply
// take the parsed books back from the browser, which holds them between steps.
// All three surface the server's detail (_refusal) — it says what was wrong with the file.
const importAnalyze = file => {
  const fd = new FormData();
  fd.append("file", file);
  return fetch(GOALZ_BASE + "/api/import/analyze", { method: "POST", body: fd }).then(_json);
};
const _importPost = (path, books, decisions, extra = {}) =>
  fetch(GOALZ_BASE + `/api/import/${path}`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ books, decisions, ...extra }),
  }).then(_json);
const importPreview = (books, decisions) => _importPost("preview", books, decisions);
// keepApp: the app-changed values (preview's app_changes keys) whose app value the owner keeps;
// seen: every key the review listed (an app change made since then refuses the apply)
const importApply = (books, decisions, keepApp = [], seen = null) =>
  _importPost("apply", books, decisions, seen ? { keep_app: keepApp, app_changes_seen: seen } : { keep_app: keepApp });
const _send = (method, path, body) =>
  fetch(GOALZ_BASE + path, {
    method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  }).then(_json);
const putJson = (path, body) => _send("PUT", path, body);
const patchQuarter = (id, patch) => putJson(`/api/quarter/${id}`, patch);
const setMetricSemaforo = (metricId, include) =>
  putJson(`/api/metric/${metricId}/semaforo`, { include_in_semaforo: include });
const setMetricHasSubmetrics = (metricId, has) =>
  putJson(`/api/metric/${metricId}/has-submetrics`, { has_submetrics: has });
const setManualAttainment = (quarterId, value) =>
  putJson(`/api/quarter/${quarterId}/manual-attainment`, { value });
const setYearManualAttainment = (metricId, value) =>
  putJson(`/api/metric/${metricId}/year-manual-attainment`, { value });
// The override lives on the quarter row, or on the metric for the full year.
const setRowManualAttainment = (m, value) =>
  m.is_fy ? setYearManualAttainment(m.id, value) : setManualAttainment(m.quarter_id, value);
const setMetricInverted = (metricId, inverted) => putJson(`/api/metric/${metricId}/inverted`, { inverted });
const setMetricName = (metricId, name) => putJson(`/api/metric/${metricId}/name`, { name });
const setMetricMethodology = (metricId, methodology) =>
  putJson(`/api/metric/${metricId}/methodology`, { methodology });
// Product name + CPO together: the endpoint sets both, so send both even when
// only one changed. Deliberately not the generic admin PUT, which would reset
// sort_order and reshuffle the product picker.
const setProductIdentity = (productId, name, cpoName) =>
  putJson(`/api/product/${productId}/identity`, { name, cpo_name: cpoName });
const setArchGoalName = (goalId, name) => putJson(`/api/arch-goal/${goalId}/name`, { name });
const getGrid = (pid, year) =>
  fetch(GOALZ_BASE + `/api/admin/grid?product_id=${pid}&year=${year}`).then(_json);
const setMetricYear = (metricId, patch) => putJson(`/api/metric/${metricId}/year`, patch);
// Cap and floor are metric-level. Percent scale on the wire (150 == 150%); only
// fields present in the body are applied, so null clears one without the other.
const setMetricClamps = (metricId, patch) => putJson(`/api/metric/${metricId}/clamps`, patch);
const patchSubmetricQuarter = (id, patch) => putJson(`/api/submetric-quarter/${id}`, patch);
const adminCreate = (path, body) => _send("POST", `/api/admin/${path}`, body);
const adminDelete = (path, id) =>
  fetch(GOALZ_BASE + `/api/admin/${path}/${id}`, { method: "DELETE" }).then(_json);

// A request that failed and that no page code caught (a save on blur, a page's first load) is never
// silent: its message shows in a bar at the bottom of the screen until closed or the page reloads.
function showRequestError(err) {
  const words = (err && err.message) || "Сервер не выполнил запрос.";
  let bar = document.getElementById("gz-error-bar");
  if (!bar) {
    bar = document.createElement("div");
    bar.id = "gz-error-bar";
    bar.className = "gz-error-bar";
    bar.setAttribute("role", "alert");
    bar.innerHTML = '<span class="gz-error-text"></span>' +
      '<button type="button" class="gz-error-reload">Обновить страницу</button>' +
      '<button type="button" class="gz-error-close" aria-label="Закрыть">×</button>';
    bar.querySelector(".gz-error-reload").addEventListener("click", () => location.reload());
    bar.querySelector(".gz-error-close").addEventListener("click", () => bar.remove());
    document.body.appendChild(bar);
  }
  bar.querySelector(".gz-error-text").textContent = words;
}
window.addEventListener("unhandledrejection", e => { e.preventDefault(); showRequestError(e.reason); });
