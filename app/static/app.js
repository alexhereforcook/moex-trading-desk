"use strict";
/* ============ utils ============ */
const $ = (s) => document.querySelector(s);
const nf = (d) => new Intl.NumberFormat("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
const fmt = (x, d = 1) => (x === null || x === undefined || Number.isNaN(x) ? "—" : nf(d).format(x));
const sgn = (x, d = 0) => (x === null || x === undefined ? "—" : (x > 0 ? "+" : x < 0 ? "−" : "") + nf(d).format(Math.abs(x)));
const rub = (x) => sgn(x, 0) + " RUB";
const cls = (x) => (x > 0 ? "pos" : x < 0 ? "neg" : "");
// paper-trade marks: no two-sided quote -> "NO QUOTES", never a P&L from a zero price
const noq = (r) => r && r.quotes === 0;
const pnlq = (r, k) => (noq(r) ? "NO QUOTES" : rub(r[k]));
async function api(url, opts) {
  const r = await fetch(url, opts);
  if (!r.ok) throw Object.assign(new Error((await r.json().catch(() => ({}))).detail || r.statusText), { status: r.status });
  return r.json();
}
const VERD = { rich: "rich", cheap: "cheap", fair: "fair" };
const tag = (v, reliable) =>
  `<span class="tag ${VERD[v] || "fair"}">${(v || "—").toUpperCase()}</span>` + (reliable === false ? ` <span class="tag warn" title="spread wider than a third of the IV level">SPREAD</span>` : "");

const C = { text: "#7a7a7a", grid: "#1a1a1a", zero: "#333", amber: "#ff9e1b", yellow: "#ffd23f", cyan: "#4fc3f7", green: "#3ddc84", red: "#ff5a5a", white: "#e6e6e6" };
const SERIES = [C.amber, C.cyan, C.white, C.green, C.yellow, "#c792ea", C.red, "#89ddff"];
const MONO = '"IBM Plex Mono", Menlo, monospace';
function layout(extra = {}) {
  return Object.assign({
    paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
    font: { family: MONO, size: 10.5, color: C.text },
    margin: { l: 44, r: 10, t: 6, b: 30 },
    xaxis: { gridcolor: C.grid, zerolinecolor: C.zero, linecolor: C.zero },
    yaxis: { gridcolor: C.grid, zerolinecolor: C.zero, linecolor: C.zero },
    legend: { orientation: "h", y: 1.1, x: 0, font: { size: 10.5 } },
    hoverlabel: { bgcolor: "#000", bordercolor: C.amber, font: { family: MONO, size: 11, color: C.white } },
  }, extra);
}
const ax = (title, more = {}) => Object.assign({ title: title ? { text: title, font: { size: 10.5 } } : undefined, gridcolor: C.grid, zerolinecolor: C.zero, linecolor: C.zero }, more);
const PCFG = { displayModeBar: false, responsive: true };

/* ============ state ============ */
const S = { overview: null, asset: null, data: null, exps: new Set(), optsLoaded: false };

/* ============ tabs, clock, hotkeys ============ */
function showTab(t) {
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === t));
  document.querySelectorAll(".tab").forEach((s) => s.classList.toggle("active", s.id === "tab-" + t));
  if (t === "opts" && !S.optsLoaded) { S.optsLoaded = true; loadAsset(S.asset || "SBER"); }
  if (t === "paper") renderPaper();
  if (t === "strat") loadStrategies();
  setTimeout(() => document.querySelectorAll(".tab.active .js-plotly-plot").forEach((el) => Plotly.Plots.resize(el)), 30);
}
document.querySelectorAll("#tabs button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
const TABS = ["dash", "opts", "paper", "strat"];
document.addEventListener("keydown", (e) => {
  const typing = ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName);
  if (e.key === "Escape") { $("#job").classList.add("hidden"); $("#cmd-msg").classList.add("hidden"); document.activeElement.blur(); return; }
  if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "/") { e.preventDefault(); $("#cmd").focus(); }
  else if ("1234".includes(e.key)) showTab(TABS[+e.key - 1]);
});
function tickClock() {
  const t = new Date().toLocaleTimeString("en-GB", { timeZone: "Europe/Moscow", hour: "2-digit", minute: "2-digit", second: "2-digit" });
  const d = new Date().toLocaleDateString("en-GB", { timeZone: "Europe/Moscow", day: "2-digit", month: "short" }).toUpperCase();
  $("#clock").textContent = `${d} ${t} MSK`;
}
tickClock(); setInterval(tickClock, 1000);

/* ============ command line ============ */
function say(text) { const m = $("#cmd-msg"); m.textContent = text; m.classList.remove("hidden"); clearTimeout(say.t); say.t = setTimeout(() => m.classList.add("hidden"), 6000); }
$("#cmd-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const raw = $("#cmd").value.trim(), q = raw.toUpperCase();
  $("#cmd").value = ""; $("#cmd").blur();
  if (!q) return;
  const tabs = { DASH: "dash", DASHBOARD: "dash", OPT: "opts", OPTIONS: "opts", TRADES: "paper", STRAT: "strat", STRATEGIES: "strat" };
  const a = S.overview && S.overview.assets.find((x) => x.key.toUpperCase() === q);
  if (a) return openAsset(a.key);
  if (tabs[q]) return showTab(tabs[q]);
  if (q === "MARK") return startJob("/api/paper/mark");
  if (q === "BUILD") return S.asset ? startJob(`/api/vol/${S.asset}/rebuild`) : say("Pick an asset first: type a ticker");
  if (q.startsWith("BT ") || q === "BT") return runBacktestCmd(raw);
  if (q === "DIST" || q.startsWith("DIST ")) {
    const parts = raw.split(/\s+/).slice(1);
    const tk = parts[0] ? M.distTickers.find((t) => t.toUpperCase() === parts[0].toUpperCase()) : M.dist.tk;
    if (!tk) return say(`DIST <ticker> [D|H]: ${M.distTickers.join(" ")}`);
    if (parts[1] && "DH".includes(parts[1].toUpperCase())) M.dist.tf = parts[1].toUpperCase();
    M.dist.tk = tk; $("#dist-tk").value = tk; loadDist();
    return focusPanel("p-dist");
  }
  if (q === "POS") { loadPos(); return focusPanel("p-pos"); }
  if (q === "HEAT") { loadHeat(true); return focusPanel("p-heat"); }
  if (q === "HELP" || q === "?")
    return say(`Tickers: ${S.overview.assets.map((x) => x.key).join(" ")} · DASH OPT TRADES STRAT · MARK — mark the paper trade · BUILD — rebuild the current asset · BT <strategy> <ticker> [D|H] — run the backtest protocol · DIST <ticker> [D|H] — return distribution · POS — FUTOI positioning · HEAT — returns heatmap (refresh)`);
  say(`Unknown command "${raw}". Type HELP`);
});

/* ============ dashboard ============ */
async function loadOverview() {
  S.overview = await api("/api/overview");
  renderDash();
  fillAssetSelect();
  if (S.overview.job && !jobTimer) followJob(S.overview.job.id);
}
const dmy = (s) => s.split(".").reverse().join("");

function renderDash() {
  const { assets, paper } = S.overview;
  const snap = assets.filter((a) => a.snapshot && a.verdict);
  const last = paper.last || {};
  const asof = snap.map((a) => a.asof).sort((a, b) => (dmy(a) < dmy(b) ? 1 : -1))[0];

  $("#status").innerHTML = [
    `<span>LIVE: <b>VOLATILITY, RISK, PAPER TRADES</b></span>`,
    `<span>IN DEVELOPMENT: TECHNICAL, SENTIMENT, EXECUTION</span>`,
    `<span class="sep">│</span><span>BROKER: <b class="neg">NOT CONNECTED</b></span>`,
    `<span class="sep">│</span><span>ISS <b>${asof || "—"}</b></span>`,
    `<span class="sep">│</span><span>ASSETS <b>${snap.length}/${assets.length}</b></span>`,
    noq(last) ? `<span class="sep">│</span><span>P&L <b>NO QUOTES</b> · SETTLE <b class="${cls(last.pnl_settle)}">${rub(last.pnl_settle)}</b></span>`
      : `<span class="sep">│</span><span>P&L <b class="${cls(last.pnl_close)}">${rub(last.pnl_close)}</b></span>`,
  ].join("");

  // signals
  const rel = snap.filter((a) => a.reliable);
  const top = [...rel].sort((a, b) => b.ratio - a.ratio)[0];
  const low = [...rel].sort((a, b) => a.ratio - b.ratio)[0];
  const med = snap.map((a) => a.ratio).sort((a, b) => a - b)[Math.floor(snap.length / 2)];
  $("#sig-asof").textContent = asof;
  $("#sig-top").innerHTML =
    `<span>RICHEST<b class="neg">${top ? `${top.key} ×${fmt(top.ratio, 2)}` : "—"}</b></span>` +
    `<span>CHEAPEST<b class="pos">${low ? `${low.key} ×${fmt(low.ratio, 2)}` : "—"}</b></span>` +
    `<span>MEDIAN<b>×${fmt(med, 2)}</b></span>` +
    `<span>RICH<b>${snap.filter((a) => a.verdict === "rich").length}</b></span>` +
    `<span>CHEAP<b>${snap.filter((a) => a.verdict === "cheap").length}</b></span>`;
  const rows = [...snap].sort((a, b) => b.ratio - a.ratio);
  $("#sig-table").innerHTML = `<tr><th>TICKER</th><th class="l">UNDERLYING</th><th>SERIES</th><th>ATM IV</th><th>RV20</th><th>RV60</th><th>IV/RV60</th><th>SPREAD PP</th><th>±1σ</th><th>VERDICT</th></tr>` +
    rows.map((a) => `<tr class="click" data-k="${a.key}"><td class="key">${a.key}</td><td class="l">${a.name.replace(/ \(.*\)/, "")}</td><td>${a.exp.slice(0, 5)}</td>
      <td>${fmt(a.iv)}</td><td>${fmt(a.rv20)}</td><td>${fmt(a.rv60)}</td><td class="${a.ratio >= 1.25 ? "neg" : a.ratio <= 0.9 ? "pos" : ""}">×${fmt(a.ratio, 2)}</td>
      <td>${fmt(a.spread)}</td><td>${fmt(a.move_pct)}%</td><td>${tag(a.verdict, a.reliable)}</td></tr>`).join("");
  $("#sig-table").querySelectorAll("tr.click").forEach((tr) => tr.addEventListener("click", () => openAsset(tr.dataset.k)));

  // position
  const t = paper.trade, h = paper.history;
  $("#pos-name").textContent = t.name.toUpperCase();
  $("#pos-time").textContent = last.time_msk ? last.time_msk + " MSK" : "";
  $("#pos-pnl").textContent = pnlq(last, "pnl_close");
  $("#pos-pnl").className = noq(last) ? "" : cls(last.pnl_close);
  $("#pos-kv").innerHTML = [
    ["P&L AT MID", pnlq(last, "pnl_mid"), noq(last) ? "" : cls(last.pnl_mid)], ["P&L AT SETTLE", rub(last.pnl_settle), cls(last.pnl_settle)], ["DAYS TO EXPIRY", fmt(last.days_left)],
    ["DELTA", sgn(last.delta, 3)], ["VEGA RUB/VOL PT", fmt(last.vega_rub, 0)], ["THETA RUB/DAY", fmt(last.theta_rub, 0), "neg"],
  ].map(([k, v, c]) => `<div><span>${k}</span><b class="${c || ""}">${v}</b></div>`).join("");
  Plotly.react("pos-chart", [
    { x: h.map((r) => r.time_msk), y: h.map((r) => r.pnl_close), name: "bid", mode: "lines+markers", line: { color: C.amber, width: 1.5 }, marker: { size: 4 } },
    { x: h.map((r) => r.time_msk), y: h.map((r) => r.pnl_mid), name: "mid", mode: "lines", line: { color: C.cyan, width: 1, dash: "dot" } },
  ], layout({ margin: { l: 48, r: 4, t: 2, b: 4 }, showlegend: false, xaxis: ax("", { type: "category", showticklabels: false }), yaxis: ax("", { ticksuffix: " ₽", nticks: 4 }) }), PCFG);

  // map
  const mx = Math.max(...snap.map((a) => Math.max(a.iv, a.rv60))) * 1.12;
  const line = (k, name, dash, color) => ({ x: [0, mx], y: [0, mx * k], mode: "lines", name, line: { dash, color, width: 1 }, hoverinfo: "skip" });
  const col = (a) => (a.verdict === "rich" ? C.red : a.verdict === "cheap" ? C.green : C.white);
  Plotly.react("map-chart", [
    line(1, "IV = RV", "solid", "#444"), line(1.25, "×1.25", "dot", C.red), line(0.9, "×0.9", "dot", C.green),
    { x: snap.map((a) => a.rv60), y: snap.map((a) => a.iv), text: snap.map((a) => a.key), mode: "markers+text", textposition: "top center",
      textfont: { color: C.yellow, size: 10.5, family: MONO }, showlegend: false,
      marker: { size: 9, symbol: "square", color: snap.map((a) => (a.reliable ? col(a) : "rgba(0,0,0,0)")), line: { color: snap.map(col), width: 1.5 } },
      customdata: snap.map((a) => [a.ratio, a.spread]),
      hovertemplate: "%{text}  IV %{y:.1f}  RV60 %{x:.1f}<br>×%{customdata[0]:.2f}  spread %{customdata[1]:.1f}<extra></extra>" },
  ], layout({ xaxis: ax("RV60, %", { range: [0, mx] }), yaxis: ax("ATM IV ~35D, %", { range: [0, mx] }), margin: { l: 46, r: 6, t: 20, b: 36 } }), PCFG);
}

/* ============ market panels ============ */
const M = { distTickers: ["Si", "RTS", "CNY", "BR", "GOLD", "MIX"], dist: { tk: "Si", tf: "D" } };
function focusPanel(id) {
  showTab("dash");
  const el = document.getElementById(id);
  el.scrollIntoView({ behavior: "smooth", block: "center" });
  el.classList.add("flash"); setTimeout(() => el.classList.remove("flash"), 1200);
}
// a "no data" message replaces a chart div's content: purge Plotly first, and clear the message before plotting again
function chartMsg(id, html) { Plotly.purge(id); document.getElementById(id).innerHTML = html; }
function chartReady(id) { const el = document.getElementById(id); if (el.querySelector(".nodata")) el.innerHTML = ""; }
const noData = (title, text) => `<div class="nodata"><div class="amber">${title}</div><p>${text}</p></div>`;
const pctv = (x, d = 2) => (x === null || x === undefined ? "—" : sgn(x, d) + "%");
const big = (x) => (x === null || x === undefined ? "—" : Math.abs(x) >= 1e6 ? sgn(x / 1e6, 2) + "M" : Math.abs(x) >= 1e3 ? sgn(x / 1e3, 1) + "K" : sgn(x, 0));

function initMarket() {
  $("#dist-tk").innerHTML = M.distTickers.map((t) => `<option>${t}</option>`).join("");
  $("#dist-tk").addEventListener("change", (e) => { M.dist.tk = e.target.value; loadDist(); });
  $("#dist-tf").innerHTML = ["D", "H"].map((t) => `<button class="tg" data-tf="${t}" style="--c:${C.amber}">${t === "D" ? "DAILY" : "HOURLY"}</button>`).join("");
  $("#dist-tf").querySelectorAll(".tg").forEach((b) => b.addEventListener("click", () => { M.dist.tf = b.dataset.tf; loadDist(); }));
  $("#btn-futoi").addEventListener("click", () => startJob("/api/market/positioning/update"));
  loadDist(); loadPos(); loadHeat(false);
}

async function loadDist() {
  const { tk, tf } = M.dist;
  $("#dist-tf").querySelectorAll(".tg").forEach((b) => b.classList.toggle("on", b.dataset.tf === tf));
  $("#dist-tk").value = tk;
  let d;
  try { d = await api(`/api/market/dist/${tk}?tf=${tf}`); }
  catch (e) { $("#dist-kv").innerHTML = ""; chartMsg("dist-chart", noData("NO DATA", e.message)); $("#dist-note").textContent = ""; $("#dist-asof").textContent = ""; return; }
  chartReady("dist-chart");
  const t = d.today;
  $("#dist-asof").textContent = `history ${d.start} → ${d.end.slice(0, 10)} · ${d.n} returns`;
  $("#dist-kv").innerHTML =
    `<span>σ ${tf === "D" ? "DAY" : "HOUR"}<b>${fmt(d.std, tf === "D" ? 2 : 3)}%</b></span>` +
    `<span>σ ANNUAL<b>${fmt(d.std_ann, 1)}%</b></span>` +
    `<span>EXCESS KURTOSIS<b>${fmt(d.kurt, 2)}</b></span>` +
    `<span>SKEW<b>${fmt(d.skew, 2)}</b></span>` +
    `<span>|z|&gt;3<b>${fmt(d.tail3, 2)}%</b><i class="dim"> normal ${fmt(d.tail3_normal, 2)}%</i></span>` +
    (t ? `<span>${tf === "D" ? "TODAY" : "LAST HOUR"}<b class="${cls(t.ret)}">${pctv(t.ret, tf === "D" ? 2 : 3)} · ${sgn(t.sigma, 2)}σ</b><i class="dim"> ${t.label}</i></span>`
       : `<span>${tf === "D" ? "TODAY" : "LAST HOUR"}<b>no data</b><i class="dim"> ${d.today_error || ""}</i></span>`);
  const lo = d.mean - 6 * d.std, hi = d.mean + 6 * d.std;
  const out = d.returns.filter((x) => x < lo || x > hi).length;
  const xs = Array.from({ length: 161 }, (_, i) => lo + ((hi - lo) * i) / 160);
  const pdf = xs.map((x) => Math.exp(-0.5 * ((x - d.mean) / d.std) ** 2) / (d.std * Math.sqrt(2 * Math.PI)));
  const shapes = t ? [{ type: "line", x0: t.ret, x1: t.ret, yref: "paper", y0: 0, y1: 1, line: { color: C.white, width: 1.5 } }] : [];
  const ann = t ? [{ x: t.ret, yref: "paper", y: 1, text: `${tf === "D" ? "TODAY" : "LAST HOUR"} ${sgn(t.sigma, 2)}σ`, showarrow: false, yanchor: "bottom", font: { color: C.white, size: 10.5 } }] : [];
  Plotly.react("dist-chart", [
    { x: d.returns, type: "histogram", histnorm: "probability density", nbinsx: tf === "D" ? 70 : 140, name: "returns",
      marker: { color: "rgba(255,158,27,0.55)", line: { color: C.amber, width: 0.5 } }, hovertemplate: "%{x}%: %{y:.3f}<extra></extra>" },
    { x: xs, y: pdf, mode: "lines", name: "normal, same σ", line: { color: C.cyan, width: 1.5, dash: "dot" }, hoverinfo: "skip" },
  ], layout({ shapes, annotations: ann, bargap: 0.02, margin: { l: 44, r: 10, t: 22, b: 34 },
              xaxis: ax(`log return, % (${tf === "D" ? "daily" : "hourly"})`, { range: [lo, hi] }), yaxis: ax("density") }), PCFG);
  $("#dist-note").textContent =
    `${d.ticker}: ratio-adjusted continuous series (no roll gaps), ${d.note}; ${tf === "D" ? "weekday trading dates" : "intraday hours, overnight gaps excluded"}. ` +
    `Normal curve with the same σ: fat tails show where the bars sit above it. x clipped at ±6σ (${out} returns outside). ` +
    (t ? `Today: ${t.secid} on ISS (${t.source}); ${fmt(t.rank, 0)}% of historical moves were smaller in size.` : "");
}

async function loadPos() {
  let d;
  try { d = await api("/api/market/positioning"); }
  catch (e) { $("#pos-table").innerHTML = ""; chartMsg("pos-chart2", noData("NO DATA", e.message)); return; }
  const ok = d.items.filter((i) => !i.error);
  if (!ok.length) { $("#pos-table").innerHTML = ""; chartMsg("pos-chart2", noData("NO DATA", d.items.map((i) => i.error).join(" · "))); return; }
  $("#pos-table").innerHTML = `<tr><th>TICKER</th><th>AS OF</th><th>INDIVIDUALS NET</th><th>Δ 1W</th><th>LEGAL NET</th><th>Δ 1W</th><th>IND. % OI</th><th>1Y PCTL</th><th>HOLDERS L / S</th></tr>` +
    d.items.map((i) => i.error ? `<tr class="dimrow"><td class="key">${i.ticker}</td><td colspan="8" class="l">no data: ${i.error}</td></tr>` :
      `<tr><td class="key">${i.ticker}</td><td>${i.asof.slice(0, 5)}</td><td>${big(i.fiz)}</td><td>${big(i.fiz_w)}</td><td>${big(i.yur)}</td><td>${big(i.yur_w)}</td>
       <td>${sgn(i.fiz_oi, 1)}%</td><td>${fmt(i.fiz_pct, 0)}</td><td>${fmt(i.holders_long, 0)} / ${fmt(i.holders_short, 0)}</td></tr>`).join("");
  chartReady("pos-chart2");
  const z = (i) => { const s = i.fiz_series, m = s.reduce((a, b) => a + b, 0) / s.length, sd = Math.sqrt(s.reduce((a, b) => a + (b - m) ** 2, 0) / s.length) || 1; return s.map((v) => (v - m) / sd); };
  Plotly.react("pos-chart2", ok.map((i, k) => ({ x: i.dates, y: z(i), name: i.ticker, mode: "lines", line: { color: SERIES[k + 1], width: 1.3 },
    customdata: i.fiz_series, hovertemplate: `${i.ticker} %{x}: individuals net %{customdata:,.0f} (z %{y:.2f})<extra></extra>` })),
    layout({ margin: { l: 40, r: 6, t: 18, b: 24 }, yaxis: ax("individuals net, z (1y)") }), PCFG);
  const asof = ok.map((i) => i.asof).sort((a, b) => (dmy(a) < dmy(b) ? 1 : -1))[0];
  const stale = ok[0].lag_days;
  $("#pos-note").innerHTML = `Contracts, last snapshot of each weekday. Data as of <b>${asof}</b> (${stale} days ago): the free FUTOI feed has a ${d.delay}-day delay, ` +
    `newest available ${d.horizon.slice(0, 10)}${stale > d.delay + 3 ? ` — <b class="neg">cache older than the feed allows: UPDATE FROM ISS</b>` : ""}. ` +
    `Legal entities = −individuals (the two groups cover the whole open interest). Positioning context, not a signal: I-004 (retail extremes, contrarian) was rejected.`;
}

async function loadHeat(force) {
  $("#heat-asof").textContent = "loading from ISS…";
  let d;
  try { d = await api("/api/market/heat" + (force ? "?force=1" : "")); }
  catch (e) { $("#heat-table").innerHTML = `<tr><td>${noData("NO DATA", e.message)}</td></tr>`; $("#heat-asof").textContent = ""; return; }
  $("#heat-asof").textContent = `ISS · loaded ${d.asof} MSK`;
  const H = d.horizons;
  const mx = Object.fromEntries(H.map((h) => [h, Math.max(1e-9, ...d.rows.filter((r) => r[h] != null).map((r) => Math.abs(r[h])))]));
  const cell = (r, h) => {
    const v = r[h];
    if (v === null || v === undefined) return `<td class="hc">—</td>`;
    const a = Math.min(1, Math.abs(v) / mx[h]) * 0.75 + 0.05;
    const bg = v > 0 ? `rgba(61,220,132,${a})` : v < 0 ? `rgba(255,90,90,${a})` : "transparent";
    return `<td class="hc" style="background:${bg};color:${a > 0.45 ? "#000" : C.white}">${pctv(v * 100, 1)}</td>`;
  };
  const rows = [...d.rows].sort((a, b) => (b["1d"] ?? -9) - (a["1d"] ?? -9));
  $("#heat-table").innerHTML = `<tr><th>TICKER</th><th class="l">NAME</th><th>CONTRACT</th><th>LAST</th><th>DATE</th>${H.map((h) => `<th>${h.toUpperCase()}</th>`).join("")}</tr>` +
    rows.map((r) => r.error ? `<tr class="err"><td class="key">${r.key}</td><td class="l">${r.name.replace(/ \(.*\)/, "")}</td><td colspan="${3 + H.length}" class="l">no data: ${r.error}</td></tr>` :
      `<tr><td class="key">${r.key}</td><td class="l">${r.name.replace(/ \(.*\)/, "")}</td><td>${r.secid}</td><td>${fmt(r.close, r.close < 100 ? 3 : 0)}</td><td>${r.date}</td>${H.map((h) => cell(r, h)).join("")}</tr>`).join("");
}

/* ============ options ============ */
function fillAssetSelect() {
  const sel = $("#asset-select");
  const opt = (a) => `<option value="${a.key}">${a.key} · ${a.name}${a.snapshot ? (a.note ? " · NO QUOTES" : "") : " · NO DATA"}</option>`;
  const as = S.overview.assets;
  sel.innerHTML = `<optgroup label="STOCK OPTIONS">${as.filter((a) => !a.fut).map(opt).join("")}</optgroup>
                   <optgroup label="FUTURES OPTIONS">${as.filter((a) => a.fut).map(opt).join("")}</optgroup>`;
  sel.value = S.asset || "SBER";
}
$("#asset-select").addEventListener("change", (e) => loadAsset(e.target.value));
function openAsset(k) { S.asset = k; S.optsLoaded = true; showTab("opts"); loadAsset(k); }

async function loadAsset(key) {
  S.asset = key;
  $("#asset-select").value = key;
  const meta = S.overview.assets.find((a) => a.key === key);
  try {
    S.data = await api("/api/vol/" + key);
  } catch (e) {
    if (e.status !== 404) throw e;
    S.data = null;
    $("#opt-body").classList.add("hidden");
    $("#opt-empty").classList.remove("hidden");
    $("#opt-sub").textContent = meta.fut ? "OPTIONS ON FUTURES" : "OPTIONS ON STOCK";
    return;
  }
  $("#opt-empty").classList.add("hidden");
  $("#opt-body").classList.remove("hidden");
  const d = S.data;
  $("#opt-sub").textContent = `${d.fut ? "OPTIONS ON FUTURES · MARGINED" : "OPTIONS ON STOCK"} · IV FROM CLEARING SETTLEMENT PRICES, SNAPSHOT ${d.asof} · ${d.fut ? "F" : "S"} ${fmt(d.spot, 2)}`;
  S.exps = new Set(d.smiles.map((s) => s.exp));
  renderOpts();
}

function renderOpts() {
  const d = S.data, s = d.summary || {};
  const col = (i) => SERIES[i % SERIES.length];
  $("#opt-kpis").innerHTML = [
    ["SERIES", s.exp ? `${s.exp.slice(0, 5)} (${s.days}D)` : "—"], ["ATM IV", fmt(s.iv) + "%"], ["RV20", fmt(s.rv20) + "%"], ["RV60", fmt(s.rv60) + "%"],
    ["IV/RV60", `×${fmt(s.ratio, 2)}`], ["SPREAD", fmt(s.spread) + " pp"], ["IMPLIED MOVE ±1σ", fmt(s.move_pct) + "%"],
  ].map(([k, v]) => `<span>${k}<b>${v}</b></span>`).join("") + (s.verdict ? `<span>${tag(s.verdict, s.reliable)}</span>` : "");
  if (!d.smiles.length)
    $("#opt-kpis").innerHTML = `<span class="amber">NO QUOTED SERIES.</span><span>Market makers are not quoting or spreads are too wide. Numbers in the parameters table are exchange settlement prices, not a market — do not trade on them.</span>`;

  $("#exp-chips").innerHTML = `<span class="lbl">EXPIRIES</span>` + d.smiles.map((m, i) =>
    `<button class="tg ${S.exps.has(m.exp) ? "on" : ""}" style="--c:${col(i)}" data-e="${m.exp}">${m.exp} · ${m.days}D</button>`).join("");
  $("#exp-chips").querySelectorAll(".tg").forEach((b) => b.addEventListener("click", () => {
    S.exps.has(b.dataset.e) ? S.exps.delete(b.dataset.e) : S.exps.add(b.dataset.e);
    renderOpts();
  }));

  const rv = d.rv;
  Plotly.react("ch-rv", [
    { x: rv.dates, y: rv.rv20, name: "RV20", line: { color: C.white, width: 1.2 } },
    { x: rv.dates, y: rv.rv60, name: "RV60", line: { color: C.cyan, width: 1.2, dash: "dot" } },
    { x: d.rich.map((r) => r.date), y: d.rich.map((r) => r.iv), name: "ATM IV", mode: "lines+markers", line: { color: C.amber, width: 2 }, marker: { size: 6, symbol: "square" } },
  ], layout({ yaxis: ax("", { ticksuffix: "%", rangemode: "tozero" }), xaxis: ax(""),
    shapes: [{ type: "line", x0: rv.dates[rv.dates.length - 1], x1: rv.dates[rv.dates.length - 1], yref: "paper", y0: 0, y1: 1, line: { color: "#444", dash: "dot", width: 1 } }] }), PCFG);

  const sm = d.smiles.map((m, i) => ({ ...m, c: col(i) })).filter((m) => S.exps.has(m.exp));
  const tr = [];
  sm.forEach((m) => {
    tr.push({ x: m.svi_strike, y: m.svi_iv, name: m.exp, mode: "lines", line: { color: m.c, width: 1.5 }, legendgroup: m.exp, hoverinfo: "skip" });
    tr.push({ x: m.strike, y: m.iv, mode: "markers", marker: { color: m.c, size: 5, symbol: "square" }, legendgroup: m.exp, showlegend: false,
      customdata: m.strike.map((_, i) => [m.typ[i] === "P" ? "PUT" : "CALL", m.price[i]]),
      hovertemplate: `${m.exp} %{customdata[0]} %{x}<br>IV %{y:.1f}%  price %{customdata[1]}<extra></extra>` });
  });
  if (!tr.length) { Plotly.purge("ch-smile"); $("#ch-smile").innerHTML = `<div class="note big" style="padding-top:120px;text-align:center">${d.smiles.length ? "Select at least one expiry." : "No quoted series — nothing to build a smile from."}</div>`; }
  else Plotly.react("ch-smile", tr, layout({ xaxis: ax("STRIKE"), yaxis: ax("", { ticksuffix: "%" }), margin: { l: 44, r: 10, t: 20, b: 34 },
    shapes: [{ type: "line", x0: d.spot, x1: d.spot, yref: "paper", y0: 0, y1: 1, line: { color: "#555", dash: "dot", width: 1 } }] }), PCFG);

  const q = d.params.filter((p) => p.quoted), nq = d.params.filter((p) => !p.quoted && p.days <= 420);
  Plotly.react("ch-term", [
    { x: q.map((p) => p.days), y: q.map((p) => p.atm), name: "QUOTED", mode: "lines+markers", line: { color: C.amber, width: 1.8 }, marker: { size: 7, symbol: "square" } },
    { x: nq.map((p) => p.days), y: nq.map((p) => p.atm), name: "NOT QUOTED", mode: "markers", marker: { size: 7, symbol: "square-open", color: C.text } },
  ], layout({ xaxis: ax("DAYS TO EXPIRY"), yaxis: ax("", { ticksuffix: "%" }), margin: { l: 44, r: 10, t: 20, b: 34 } }), PCFG);

  const sf = d.surface;
  if (sf.y.length >= 2) {
    const axis3 = (t) => ({ title: { text: t }, gridcolor: "#222", color: C.text, backgroundcolor: "rgba(0,0,0,0)", showbackground: false });
    Plotly.react("ch-surf", [{ type: "surface", x: sf.x, y: sf.y, z: sf.z, showscale: false,
      colorscale: [[0, "#1a0d00"], [0.3, "#7a4300"], [0.6, "#ff9e1b"], [1, "#fff1c9"]],
      hovertemplate: "K/F %{x:.1f}%  %{y:.0f}D<br>IV %{z:.1f}%<extra></extra>" }],
    layout({ margin: { l: 0, r: 0, t: 0, b: 0 },
      scene: { bgcolor: "rgba(0,0,0,0)", camera: { eye: { x: 1.55, y: -1.55, z: 0.75 } }, aspectmode: "manual", aspectratio: { x: 1.3, y: 1.1, z: 0.75 },
        xaxis: axis3("K/F %"), yaxis: axis3("DAYS"), zaxis: axis3("IV %") } }), PCFG);
  } else {
    Plotly.purge("ch-surf");
    $("#ch-surf").innerHTML = `<div class="note big" style="padding-top:120px;text-align:center">A surface needs ≥2 quoted series, this asset has ${sf.y.length ? "one" : "none"}.</div>`;
  }

  const u = d.unit;
  $("#tbl-rich").innerHTML = `<tr><th>EXPIRY</th><th>DAYS</th><th>ATM IV</th><th>RV20</th><th>RV60</th><th>IV/RV20</th><th>IMPLIED 1σ</th><th>REALIZED 1σ</th></tr>` +
    d.rich.map((r) => `<tr><td>${r.exp}</td><td>${r.days}</td><td>${fmt(r.iv)}</td><td>${fmt(r.rv20)}</td><td>${fmt(r.rv60)}</td>
      <td class="${r.ratio >= 1.25 ? "neg" : r.ratio <= 0.9 ? "pos" : ""}">×${fmt(r.ratio, 2)}</td><td>±${fmt(r.m_iv, 2)} ${u}</td><td>±${fmt(r.m_rv, 2)} ${u}</td></tr>`).join("");
  $("#rich-note").textContent = `RV20 over the past year: median ${fmt(rv.p50)}%, 75th percentile ${fmt(rv.p75)}%, max ${fmt(rv.mx)}%.`;
  $("#tbl-params").innerHTML = `<tr><th>EXPIRY</th><th>DAYS</th><th>FORWARD</th>${d.fut ? "" : "<th>RATE</th>"}<th>ATM IV</th><th>ρ</th><th>QUOTES</th><th>SPREAD</th></tr>` +
    d.params.map((p) => `<tr class="${p.quoted ? "" : "dimrow"}"><td>${p.exp}</td><td>${p.days}</td><td>${fmt(p.F, 2)}</td>${d.fut ? "" : `<td>${fmt(p.r)}</td>`}
      <td>${fmt(p.atm)}</td><td>${sgn(p.rho, 2)}</td><td>${p.n_quoted}</td><td>${fmt(p.spread)}</td></tr>`).join("");
  const pts = d.points.filter((p) => S.exps.has(p.exp));
  $("#pts-count").textContent = `${pts.length} POINTS`;
  $("#tbl-points").innerHTML = `<tr><th>EXPIRY</th><th>TYPE</th><th>STRIKE</th><th>PRICE</th><th>LN(K/F)</th><th>IV</th><th>OPEN INT.</th></tr>` +
    pts.map((p, i) => `<tr class="click" data-i="${i}"><td>${p.exp}</td><td>${p.typ.toUpperCase()}</td><td class="key">${fmt(p.strike, p.strike < 1000 ? 2 : 0)}</td><td>${fmt(p.price, 2)}</td>
      <td>${sgn(p.k, 3)}</td><td>${fmt(p.iv)}</td><td>${fmt(p.oi, 0)}</td></tr>`).join("");
  $("#tbl-points").querySelectorAll("tr.click").forEach((tr) => tr.addEventListener("click", () => fillCalcFromPoint(pts[+tr.dataset.i])));

  const ref = q.find((p) => p.exp === (s.exp || "")) || q[0] || d.params[0];
  if (ref) setCalc({ F: ref.F, K: roundStrike(ref.F), d: ref.days, s: ref.atm, r: d.fut ? 0 : ref.r || 0, t: "C", p: "" });
}

/* ============ Black-76 calculator ============ */
function ncdf(x) { // Abramowitz–Stegun 7.1.26, accuracy ~1e-7
  const t = 1 / (1 + 0.3275911 * Math.abs(x) / Math.SQRT2);
  const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x / 2);
  return x >= 0 ? (1 + y) / 2 : (1 - y) / 2;
}
const npdf = (x) => Math.exp(-x * x / 2) / Math.sqrt(2 * Math.PI);
function b76(F, K, T, s, r, call) {
  const DF = Math.exp(-r * T), v = s * Math.sqrt(T);
  const d1 = (Math.log(F / K) + v * v / 2) / v, d2 = d1 - v;
  const price = call ? DF * (F * ncdf(d1) - K * ncdf(d2)) : DF * (K * ncdf(-d2) - F * ncdf(-d1));
  return {
    price, delta: call ? DF * ncdf(d1) : DF * (ncdf(d1) - 1), gamma: DF * npdf(d1) / (F * v),
    vega: DF * F * npdf(d1) * Math.sqrt(T) / 100, theta: (-DF * F * npdf(d1) * s / (2 * Math.sqrt(T)) + r * price) / 365,
  };
}
function implied(price, F, K, T, r, call) {
  const DF = Math.exp(-r * T), intr = DF * Math.max(call ? F - K : K - F, 0);
  if (!(price > intr) || price >= DF * (call ? F : K)) return null;
  let lo = 1e-4, hi = 5;
  for (let i = 0; i < 100; i++) { const m = (lo + hi) / 2; (b76(F, K, T, m, r, call).price > price ? (hi = m) : (lo = m)); }
  return (lo + hi) / 2;
}
const roundStrike = (F) => { const st = F > 50000 ? 2500 : F > 5000 ? 250 : F > 500 ? 50 : F > 50 ? 10 : 1; return Math.round(F / st) * st; };
function setCalc(v) {
  $("#c-F").value = +(+v.F).toFixed(2); $("#c-K").value = v.K; $("#c-d").value = v.d;
  $("#c-s").value = +(+v.s).toFixed(1); $("#c-r").value = +(+v.r).toFixed(2); $("#c-t").value = v.t; $("#c-p").value = v.p;
  calc();
}
function fillCalcFromPoint(p) {
  const par = S.data.params.find((x) => x.exp.slice(0, 6) + x.exp.slice(8) === p.exp);
  setCalc({ F: par ? par.F : S.data.spot, K: p.strike, d: par ? par.days : 30, s: p.iv, r: S.data.fut ? 0 : (par && par.r) || 0, t: p.typ === "put" ? "P" : "C", p: p.price });
}
function calc() {
  const F = +$("#c-F").value, K = +$("#c-K").value, T = +$("#c-d").value / 365, s = +$("#c-s").value / 100, r = +$("#c-r").value / 100, call = $("#c-t").value === "C";
  if (!(F > 0 && K > 0 && T > 0 && s > 0)) { $("#c-out").innerHTML = ""; return; }
  const g = b76(F, K, T, s, r, call);
  $("#c-out").innerHTML = `<div class="main"><span>THEORETICAL PRICE</span><b>${fmt(g.price, 2)}</b></div>
    <div><span>DELTA</span><b>${fmt(g.delta, 3)}</b></div><div><span>GAMMA</span><b>${g.gamma.toExponential(2)}</b></div><div><span>VEGA PER VOL PT</span><b>${fmt(g.vega, 3)}</b></div>
    <div><span>THETA / DAY</span><b>${fmt(g.theta, 3)}</b></div><div><span>LN(K/F)</span><b>${sgn(Math.log(K / F), 3)}</b></div><div><span>1σ MOVE</span><b>±${fmt(F * s * Math.sqrt(T), 2)}</b></div>`;
  const p = +$("#c-p").value;
  const iv = p > 0 ? implied(p, F, K, T, r, call) : null;
  $("#c-iv").textContent = p > 0 ? (iv ? fmt(iv * 100, 2) + "%" : "OUT OF BOUNDS") : "—";
}
["#c-F", "#c-K", "#c-d", "#c-s", "#c-r", "#c-t", "#c-p"].forEach((id) => $(id).addEventListener("input", calc));

/* ============ paper trades ============ */
function renderPaper() {
  if (!S.overview) return;
  const { trade: t, history: h, last: l } = S.overview.paper;
  $("#pp-name").textContent = t.name.toUpperCase();
  $("#pp-meta").innerHTML = `OPENED <b>${t.opened}</b><br>BROKER ${t.broker}<br>UNDERLYING <b>${t.underlying}</b> · AT ENTRY ${fmt(t.underlying_at_entry)} · EXPIRY <b>${t.expiry}</b><br>ENTRY: ${t.entry_rule}`;
  $("#pp-legs").innerHTML = `<tr><th>LEG</th><th>STRIKE</th><th>QTY</th><th>ENTRY</th><th>BID AT ENTRY</th></tr>` +
    t.legs.map((g) => `<tr><td>${g.name.toUpperCase()}</td><td class="key">${g.strike}</td><td>${g.qty}</td><td>${fmt(g.entry)}</td><td>${fmt(g.bid_at_entry)}</td></tr>`).join("");
  Plotly.react("pp-chart", [
    { x: h.map((r) => r.time_msk), y: h.map((r) => r.pnl_close), name: "CLOSE (BID)", mode: "lines+markers", line: { color: C.amber, width: 1.8 }, marker: { size: 5, symbol: "square" } },
    { x: h.map((r) => r.time_msk), y: h.map((r) => r.pnl_mid), name: "MID", mode: "lines+markers", line: { color: C.cyan, width: 1.2, dash: "dot" }, marker: { size: 4 } },
    { x: h.map((r) => r.time_msk), y: h.map((r) => r.pnl_settle), name: "SETTLE", mode: "lines+markers", line: { color: C.white, width: 1.2, dash: "dash" }, marker: { size: 4 } },
  ], layout({ yaxis: ax("", { ticksuffix: " ₽" }), xaxis: ax("", { type: "category" }), margin: { l: 56, r: 10, t: 20, b: 30 } }), PCFG);
  $("#pp-time").textContent = l ? l.time_msk + " MSK" : "";
  $("#pp-stats").innerHTML = l ? [
    ["CLOSE NOW", pnlq(l, "pnl_close"), noq(l) ? "" : cls(l.pnl_close)], ["AT MID", pnlq(l, "pnl_mid"), noq(l) ? "" : cls(l.pnl_mid)],
    ["AT SETTLE", rub(l.pnl_settle), cls(l.pnl_settle)], ["UNDERLYING", fmt(l.underlying)],
    ["POSITION MID, PTS", noq(l) ? "NO QUOTES" : fmt(l.mid_pts)], [l.iv_source === "settle" ? "IV (FROM SETTLE)" : "IV MID", fmt(l.iv_mid * 100) + "%"],
    ["DELTA", sgn(l.delta, 3)], ["VEGA RUB/VOL PT", fmt(l.vega_rub, 0)], ["THETA RUB/DAY", fmt(l.theta_rub, 0), "neg"], ["DAYS TO EXPIRY", fmt(l.days_left)],
  ].map(([k, v, c]) => `<div><span>${k}</span><b class="${c || ""}">${v}</b></div>`).join("") : "";
  const cols = [["time_msk", "TIME"], ["underlying", "UNDERLYING"], ["days_left", "DAYS"], ["bid_pts", "BID"], ["mid_pts", "MID"], ["settle_pts", "SETTLE"],
    ["iv_mid", "IV"], ["pnl_close", "P&L BID"], ["pnl_mid", "P&L MID"], ["pnl_settle", "P&L SETTLE"], ["delta", "Δ"], ["vega_rub", "VEGA"], ["theta_rub", "THETA"]];
  const val = (r, k) => (k === "iv_mid" ? fmt(r[k] * 100) : k.startsWith("pnl") ? `<span class="${cls(r[k])}">${sgn(r[k])}</span>` : k === "time_msk" ? r[k] : fmt(r[k], k === "delta" ? 3 : k.endsWith("rub") ? 0 : 1));
  $("#pp-hist").innerHTML = `<tr>${cols.map((c) => `<th>${c[1]}</th>`).join("")}</tr>` + [...h].reverse().map((r) => `<tr>${cols.map(([k]) => `<td>${val(r, k)}</td>`).join("")}</tr>`).join("");
}

/* ============ strategies ============ */
const ST = { list: null, sel: null, detail: null, gridMode: "net" };
const pct = (x, d = 1) => (x === null || x === undefined ? "—" : sgn(x * 100, d) + "%");
const shr = (x, d = 0) => (x === null || x === undefined ? "—" : fmt(x * 100, d) + "%");   // shares: no sign
const stTag = (s) => `<span class="tag st-${s}">${s.toUpperCase()}</span>`;
const pf = (ok) => `<span class="tag ${ok ? "pass" : "fail"}">${ok ? "PASS" : "FAIL"}</span>`;
const esc = (t) => String(t).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));

async function loadStrategies() {
  const r = await api("/api/strategies");
  ST.list = r.items; ST.available = r.available;
  $("#st-count").textContent = `${r.items.length} entries`;
  $("#st-sub").textContent = `strategies: ${r.available.strategies.join(", ")} · tickers: ${r.available.tickers.join(" ")}`;
  $("#st-list").innerHTML = `<tr><th>KEY</th><th>STATUS</th><th>PROTOCOL</th><th>SHARPE</th><th>OOS</th><th>HOLDOUT</th></tr>` +
    r.items.map((x) => `<tr class="click ${ST.sel === x.slug ? "sel" : ""}" data-s="${x.slug}">
      <td class="key">${esc(x.key)}</td><td>${stTag(x.status)}</td>
      <td>${x.has_report ? `<span class="${x.passed ? "pos" : "neg"}">${x.checks_passed}/${x.checks_total}</span>${x.regime_red_flag ? ' <span class="tag warn">REGIME</span>' : ""}` : '<span class="dim">no report</span>'}</td>
      <td>${x.has_report ? fmt(x.sharpe, 2) : "—"}</td><td>${x.has_report ? fmt(x.oos_sharpe, 2) : "—"}</td>
      <td>${x.holdout ? `<span class="${x.holdout.verdict === "PASS" ? "pos" : "neg"}">${x.holdout.verdict}</span>` : '<span class="dim">locked</span>'}</td></tr>`).join("");
  $("#st-list").querySelectorAll("tr.click").forEach((tr) => tr.addEventListener("click", () => openStrategy(tr.dataset.s)));
  if (!ST.sel) { const first = r.items.find((x) => x.status !== "archived") || r.items[0]; if (first) openStrategy(first.slug); }
  else if (ST.sel) openStrategy(ST.sel);
}

async function openStrategy(slug) {
  ST.sel = slug;
  document.querySelectorAll("#st-list tr.click").forEach((tr) => tr.classList.toggle("sel", tr.dataset.s === slug));
  const d = await api("/api/strategies/" + slug);
  ST.detail = d;
  $("#btn-bt").disabled = false;
  $("#btn-bt").textContent = `RERUN PROTOCOL · ${d.status.key.toUpperCase()}`;
  $("#st-empty").classList.add("hidden"); $("#st-body").classList.remove("hidden");
  const rep = d.report, st = d.status;
  if (!rep) {
    $("#st-kpis").innerHTML = `${stTag(st.status)}<span>${esc(st.key)}</span><span class="dim">NO REPORT YET — RUN: BT ${esc(st.key)}</span>`;
    ["#st-checks", "#st-regimes", "#st-wf", "#st-crises"].forEach((id) => ($(id).innerHTML = ""));
    ["#st-mc", "#st-attr", "#st-holdout"].forEach((id) => ($(id).innerHTML = ""));
    Plotly.purge("st-eq"); Plotly.purge("st-grid");
    return;
  }
  const m = rep.metrics;
  $("#st-kpis").innerHTML = [
    stTag(st.status), `<span class="key">${esc(st.key)}</span>`,
    `<span>VERSION<b>${rep.version}</b></span>`, `<span>PARAMS<b>${esc(Object.entries(rep.params).map(([k, v]) => k + "=" + v).join(" "))}</b></span>`,
    `<span>PERIOD<b>${m.start} … ${m.end}</b></span>`, `<span>SIZING<b>${rep.sizing === "vol" ? "12% VOL TARGET" : "1 CONTRACT"}</b></span>`,
    `<span>SHARPE<b>${fmt(m.sharpe, 2)}</b></span>`, `<span>${m.compound ? "CAGR" : "ANNUAL"}<b class="${cls(m.cagr)}">${pct(m.cagr)}</b></span>`,
    `<span>MAX DD<b class="neg">${pct(m.max_dd)}</b></span>`, `<span>TRADES<b>${m.trades}</b></span>`,
  ].join("");
  $("#st-verdict").innerHTML = `${rep.passed ? '<span class="pos">ALL PASSED</span>' : '<span class="neg">FAILED</span>'} · report ${rep.generated.replace("T", " ")}`;
  const rows = Object.entries(rep.checks).map(([k, c]) => `<tr><td>${k[0]}</td><td class="l">${esc(c.name)}</td><td>${pf(c.pass)}</td><td class="num">${esc(c.detail)}</td></tr>`);
  rows.push(`<tr><td>+</td><td class="l">Regimes</td><td>${pf(!rep.regime_red_flag)}</td><td class="num">${rep.regime_red_flag ? "positive in only one regime with enough trades: red flag" : "no single-regime dependence flagged"}</td></tr>`);
  $("#st-checks").innerHTML = `<tr><th>#</th><th>CHECK</th><th>RESULT</th><th class="l">NUMBERS</th></tr>` + rows.join("");
  renderHoldout(d.holdout);
  renderEquity(rep);
  renderGrid(rep);
  $("#st-regimes").innerHTML = `<tr><th>REGIME</th><th>DAYS</th><th>TRADES</th><th>SHARPE</th><th>RETURN</th><th>MAX DD</th><th></th></tr>` +
    rep.regimes.map((r) => `<tr class="${r.flag ? "dimrow" : ""}"><td>${r.regime}</td><td>${r.days}</td><td>${r.trades}</td><td class="${cls(r.sharpe)}">${fmt(r.sharpe, 2)}</td>
      <td class="${cls(r.ret)}">${pct(r.ret)}</td><td>${pct(r.max_dd)}</td><td>${r.flag ? `<span class="tag warn">${r.flag}</span>` : ""}</td></tr>`).join("");
  const mc = rep.monte_carlo, b = mc.bootstrap, nz = mc.noise, sy = mc.synthetic;
  const q3 = (o, f) => (o ? [o.p5, o.p50, o.p95].map(f).join(" / ") : "—");
  $("#st-mc").innerHTML = [
    ["BOOTSTRAP ANNUAL RETURN", q3(b && b.annual_return, (v) => pct(v))], ["BOOTSTRAP MAX DD", q3(b && b.max_dd, (v) => pct(v))],
    ["BOOTSTRAP UNDERWATER, YRS", q3(b && b.underwater_years, (v) => fmt(v, 1))], ["P(LOSING PERIOD)", b ? shr(b.prob_loss, 1) : "—"],
    ["NOISE: PROFITABLE RUNS", shr(nz.share_profitable)], ["NOISE: MEDIAN SHARPE", fmt(nz.median_sharpe, 2)],
    ["NOISE: ANNUAL RETURN P5", pct(nz.annual_return_p5)], ["SYNTHETIC SHARPE REAL / 20D / IID", `${fmt(sy.real, 2)} / ${fmt(sy.block20.median, 2)} / ${fmt(sy.iid.median, 2)}`],
  ].map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join("");
  const wf = rep.walk_forward;
  $("#st-wf-note").textContent = `WFE ${fmt(wf.wfe, 2)} · stability ${shr(wf.param_stability)} · anchored WFE ${fmt(wf.wfe_anchored, 2)}`;
  $("#st-wf").innerHTML = `<tr><th>TEST</th><th class="l">PARAMS</th><th>TRAIN SH</th><th>TEST SH</th><th>TEST RET</th></tr>` +
    wf.rolling.map((r) => `<tr><td>${r.test}</td><td class="l">${esc(Object.values(r.params).join(" / "))}</td><td>${fmt(r.train_sharpe, 2)}</td>
      <td class="${cls(r.test_sharpe)}">${fmt(r.test_sharpe, 2)}</td><td class="${cls(r.test_return)}">${pct(r.test_return)}</td></tr>`).join("");
  const at = rep.attribution;
  $("#st-attr").innerHTML = [
    ...at.sides.map((s) => [`${s.side.toUpperCase()} P&L SHARE`, `${shr(s.share)} · ${s.trades} trades`]),
    ["SHARPE OUTSIDE CRISES", fmt(at.sharpe_ex_crises, 2)], ["TOP 5 / TOP 10 TRADES", `${shr(at.top5_share)} / ${shr(at.top10_share)} of P&L`],
    ["SHARPE WITHOUT TOP 10", fmt(at.ex_top10_sharpe, 2)], ["LONGEST UNDERWATER", `${fmt(at.underwater_years, 1)} yrs`],
  ].map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join("");
  $("#st-crises").innerHTML = `<tr><th>PERIOD</th><th>DAYS</th><th>P&L SHARE</th></tr>` +
    at.crises.map((c) => `<tr><td>${c.period}</td><td>${c.days}</td><td class="${cls(c.share)}">${shr(c.share)}</td></tr>`).join("");
}

function renderHoldout(h) {
  if (!h) { $("#st-ho-file").textContent = ""; $("#st-holdout").innerHTML = `<div class="note big">No preregistration. The last 12 months stay locked: one final run per version, only after its success criteria are committed in strategies/preregistration/.</div>`; return; }
  $("#st-ho-file").textContent = h.prereg_file;
  const f = h.frozen, r = h.result;
  let html = `<div class="meta">FROZEN VERSION <b>${f.version}</b> · PARAMS <b>${esc(JSON.stringify(f.params))}</b><br>DATA SHA256 <b>${f.data_sha256}</b> · HOLDOUT <b>${f.holdout_start} … ${f.holdout_end}</b></div>`;
  if (!r) return ($("#st-holdout").innerHTML = html + `<div class="note big">Preregistered, not run yet.</div>`);
  html += `<div class="ho-verdict ${r.verdict === "PASS" ? "pos" : "neg"}">HOLDOUT ${r.verdict}</div>`;
  html += `<table class="tbl"><tr><th>CRITERION</th><th>RESULT</th></tr>` + r.criteria.map((c) => `<tr><td>${esc(c.name)}</td><td>${pf(c.pass)}</td></tr>`).join("") + `</table>`;
  html += `<div class="kv-grid two mt">` + [
    ["SHARPE (NORMAL / STRESS)", `${fmt(r.normal.sharpe, 2)} / ${fmt(r.stress.sharpe, 2)}`], ["RETURN", pct(r.normal.cagr)],
    ["MAX DD (NORMAL / STRESS)", `${pct(r.normal.max_dd)} / ${pct(r.stress.max_dd)}`], ["ROUND TRIPS", r.normal.trades],
  ].map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join("") + `</div>`;
  $("#st-holdout").innerHTML = html + `<div class="note">One year of returns: Sharpe standard error ≈ 1.0. A pass makes a strategy provisional, not proven.</div>`;
}

function renderEquity(rep) {
  const c = rep.curves, tr = [];
  const add = (k, name, color, width, dash) => c[k].x.length && tr.push({ x: c[k].x, y: c[k].y, name, mode: "lines", line: { color, width, dash } });
  add("oos", "OOS ROLLING", C.amber, 1.8);
  add("oos_anchored", "OOS ANCHORED", C.cyan, 1.1);
  add("in_sample", "IN-SAMPLE (REFERENCE)", "#6b5a2e", 1);
  add("buy_hold", "BUY & HOLD", "#555", 1, "dot");
  $("#st-eq-note").textContent = c.compound ? "equity, compounded, log scale" : "equity on a fixed account, 1.0 = start, not compounded";
  Plotly.react("st-eq", tr, layout({ yaxis: ax("", c.compound ? { type: "log" } : {}), margin: { l: 44, r: 10, t: 24, b: 30 } }), PCFG);
}

function renderGrid(rep) {
  const g = rep.grid;
  if (!g) { Plotly.purge("st-grid"); $("#st-grid-note").textContent = "no parameter grid"; $("#st-grid-tg").innerHTML = ""; return; }
  $("#st-grid-tg").innerHTML = ["net", "gross"].map((m) => `<button class="tg ${ST.gridMode === m ? "on" : ""}" style="--c:${C.amber}" data-m="${m}">${m === "net" ? "AFTER COSTS" : "BEFORE COSTS"}</button>`).join("");
  $("#st-grid-tg").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => { ST.gridMode = b.dataset.m; renderGrid(rep); }));
  const [k0, k1] = g.keys, v0 = g.values[k0], v1 = g.values[k1] || [0];
  const vals = ST.gridMode === "net" ? g.sharpe_net : g.sharpe_gross;
  const z = v0.map(() => v1.map(() => null));
  g.points.forEach((p, i) => { z[v0.indexOf(p[k0])][v1.indexOf(k1 ? p[k1] : 0)] = vals[i]; });
  const lim = Math.max(...vals.filter((v) => v !== null).map(Math.abs), 0.01);
  const at = (i) => ({ x: String(k1 ? g.points[i][k1] : 0), y: String(g.points[i][k0]) });
  Plotly.react("st-grid", [
    { type: "heatmap", x: v1.map(String), y: v0.map(String), z, zmin: -lim, zmax: lim, xgap: 2, ygap: 2,
      colorscale: [[0, C.red], [0.5, "#111"], [1, C.green]], text: z.map((r) => r.map((v) => (v === null ? "" : v.toFixed(2)))),
      texttemplate: "%{text}", textfont: { family: MONO, size: 10, color: C.white }, hovertemplate: `${k0} %{y} · ${k1} %{x}<br>Sharpe %{z:.2f}<extra></extra>`, colorbar: { thickness: 8, tickfont: { size: 9 } } },
    { type: "scatter", mode: "markers", x: [at(g.chosen).x], y: [at(g.chosen).y], name: "CHOSEN", marker: { symbol: "square-open", size: 26, color: C.cyan, line: { width: 2 } }, hoverinfo: "skip" },
    { type: "scatter", mode: "markers", x: [at(g.best).x], y: [at(g.best).y], name: "RAW MAX", marker: { symbol: "x-thin-open", size: 16, color: C.white, line: { width: 2 } }, hoverinfo: "skip" },
  ], layout({ xaxis: ax(k1, { type: "category" }), yaxis: ax(k0, { type: "category" }), margin: { l: 50, r: 10, t: 24, b: 40 } }), PCFG);
  $("#st-grid-note").innerHTML = `Square — chosen (plateau centre), × — raw maximum. Good region around the choice: <b>${g.region_chosen}</b> points; ${shr(g.good_share)} of the grid has Sharpe &gt; 0 and &gt; 50% of max.` +
    (g.edge && g.edge.length ? ` <span class="amber">CHOSEN POINT AT GRID EDGE (${g.edge.join(", ")}).</span>` : " Chosen point is inside the grid.") +
    (g.best_isolated ? ` <span class="neg">RAW MAXIMUM IS AN ISOLATED PEAK.</span>` : "");
}

async function runBacktestCmd(raw) {
  const parts = raw.trim().split(/\s+/).slice(1);
  if (parts.length < 2) return say("Usage: BT <strategy> <ticker> [D|H], e.g. BT donchian Si H");
  const [strategy, ticker, tf = "D"] = parts;
  try {
    const r = await api("/api/strategies/backtest", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ strategy: strategy.toLowerCase(), ticker, tf: tf.toUpperCase() }) });
    if (!r.started) say(`A job is already running: ${r.job.title}. One job at a time.`);
    showTab("strat");
    followJob(r.job.id);
  } catch (e) { say(e.message); }
}
$("#btn-bt").addEventListener("click", () => ST.detail && runBacktestCmd("BT " + ST.detail.status.key));

/* ============ background jobs ============ */
let jobTimer = null;
async function startJob(url) {
  const r = await api(url, { method: "POST" });
  if (!r.started) say(`A job is already running: ${r.job.title}. ISS dislikes parallel downloads — wait for it to finish.`);
  followJob(r.job.id);
}
function followJob(id) {
  clearInterval(jobTimer);
  const box = $("#job");
  box.className = "job";
  const tick = async () => {
    const j = await api("/api/jobs/" + id);
    $("#job-title").textContent = j.title.toUpperCase();
    $("#job-step").textContent = j.status === "done" ? (j.warning ? "DONE — " + j.warning.toUpperCase() : "DONE") : j.status === "error" ? "ERROR — SEE LOG" : `STEP ${j.step}/${j.steps}: ${j.step_title}`;
    $("#job-fill").style.width = (j.status === "done" ? 100 : ((Math.max(j.step, 1) - 0.5) / j.steps) * 100) + "%";
    const log = $("#job-log");
    log.textContent = j.log.slice(-120).join("\n");
    log.scrollTop = log.scrollHeight;
    document.querySelectorAll("#btn-rebuild, #btn-mark2, #btn-bt, #btn-futoi").forEach((b) => (b.disabled = j.status === "running" || j.status === "queued"));
    if (j.status === "done" || j.status === "error") {
      clearInterval(jobTimer); jobTimer = null;
      box.classList.add(j.status);
      if (j.status === "done") {
        await loadOverview();
        if (j.kind === "rebuild" && S.asset && j.title.endsWith(" " + S.asset)) loadAsset(S.asset);
        if (j.kind === "backtest") loadStrategies();
        if (j.kind === "futoi") loadPos();
        renderPaper();
      }
    }
  };
  tick();
  jobTimer = setInterval(tick, 1200);
}
$("#job-close").addEventListener("click", () => $("#job").classList.add("hidden"));
$("#btn-rebuild").addEventListener("click", () => startJob(`/api/vol/${S.asset}/rebuild`));
$("#btn-mark2").addEventListener("click", () => startJob("/api/paper/mark"));

loadOverview().catch((e) => say("Load error: " + e.message));
initMarket();
if (TABS.includes(location.hash.slice(1))) showTab(location.hash.slice(1));     // e.g. /#strat
