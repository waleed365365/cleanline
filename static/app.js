// Operator dashboard: Pool + Analysis tabs sharing one simulated day.
const $ = id => document.getElementById(id);
const S = {tab: "pool", view: "grid", sort: {k: null, d: 1}, selected: null, playing: null, busy: false, pool: null, detail: null,
           ai: null, aiLoading: false, es: null, streaming: false, feedN: 0, anal: null, sim: null, aiTimer: null, tickAt: 0, tickTimer: null};
const F0 = () => ({q: "", status: "", cat: "", profile: "", premium: false, tenure: "", from: "", to: "", smin: null, smax: null, linked: false, notified: false});
let F = F0();
const sleep = ms => new Promise(r => setTimeout(r, ms));
const curDay = () => Number($("day").value);

const PRESETS = [
  {sender: "Khusoomat-KSA", type: "alphanumeric", sms: 4, calls: 0}, {sender: "Tahseel-Riyadh", type: "alphanumeric", sms: 6, calls: 0},
  {sender: "+966920012345", type: "unified", sms: 0, calls: 7}, {sender: "MadrasaAlNoor", type: "alphanumeric", sms: 3, calls: 0},
  {sender: "+966551112233", type: "mobile", sms: 2, calls: 3}, {sender: "Promo-Mall", type: "alphanumeric", sms: 9, calls: 0},
];

// ---------------- Chart.js loader (CDN, then local fallback) ----------------
let chartP = null;
function loadChart() {
  if (chartP) return chartP;
  const add = src => new Promise((res, rej) => { const s = document.createElement("script"); s.src = src; s.onload = res; s.onerror = rej; document.head.appendChild(s); });
  const timeout = new Promise((_, rej) => setTimeout(rej, 3500));
  chartP = Promise.race([add("https://cdn.jsdelivr.net/npm/chart.js@4.4.4/dist/chart.umd.min.js"), timeout])
    .catch(() => (window.Chart ? null : add("/static/vendor/chart.umd.js")))
    .then(() => { if (!window.Chart) return add("/static/vendor/chart.umd.js"); })
    .then(() => {
      Chart.defaults.color = "#61736d"; Chart.defaults.borderColor = "#e1ebe5";
      Chart.defaults.font.family = '"system-ui","IBM Plex Sans Arabic",system-ui,sans-serif';
      Chart.defaults.maintainAspectRatio = false; Chart.defaults.animation = false;
    });
  return chartP;
}

// ---------------- filters ----------------
function passes(n) {
  if (F.q && !(n.msisdn.includes(F.q.replace(/\s/g, "")) || n.id.toLowerCase().includes(F.q.toLowerCase()))) return false;
  if (F.status && n.status !== F.status) return false;
  if (F.cat && !n.top.includes(F.cat)) return false;
  if (F.profile && n.profile !== F.profile) return false;
  if (F.premium && !n.premium) return false;
  if (F.tenure === "1" && !(n.tenure_years < 2)) return false;
  if (F.tenure === "2" && !(n.tenure_years >= 2 && n.tenure_years <= 8)) return false;
  if (F.tenure === "3" && !(n.tenure_years > 8)) return false;
  if (F.from && n.cancel_date < F.from) return false;
  if (F.to && n.cancel_date > F.to) return false;
  if (F.smin !== null && !(n.score >= F.smin && n.score < F.smax + 1)) return false;
  if (F.linked && !(n.linked > 0)) return false;
  if (F.notified && !n.notified) return false;
  return true;
}
function fillSelects() {
  const keep = {s: $("fStatus").value, c: $("fCat").value, p: $("fProfile").value, t: $("fTen").value};
  $("fStatus").innerHTML = `<option value="">${t("f_status")}</option>` + ["red", "amber", "review", "green"].map(s => `<option value="${s}">${t("st_" + s)}</option>`).join("");
  $("fCat").innerHTML = `<option value="">${t("f_cat")}</option>` + Object.keys(CFG.categories).map(c => `<option value="${c}">${esc(catLabel(c))}</option>`).join("");
  const profs = [...new Set((S.pool ? S.pool.numbers : []).map(n => n.profile))].sort();
  $("fProfile").innerHTML = `<option value="">${t("f_profile")}</option>` + profs.map(p => `<option value="${esc(p)}">${esc(p)}</option>`).join("");
  $("fTen").innerHTML = `<option value="">${t("f_tenure")}</option><option value="1">${t("f_t1")}</option><option value="2">${t("f_t2")}</option><option value="3">${t("f_t3")}</option>`;
  syncFilterInputs();
}
function syncFilterInputs() {
  $("fQ").value = F.q; $("fStatus").value = F.status; $("fCat").value = F.cat; $("fProfile").value = F.profile; $("fTen").value = F.tenure;
  $("fPrem").checked = F.premium; $("fFrom").value = F.from; $("fTo").value = F.to;
}
function readFilterInputs() {
  F.q = $("fQ").value.trim(); F.status = $("fStatus").value; F.cat = $("fCat").value; F.profile = $("fProfile").value; F.tenure = $("fTen").value;
  F.premium = $("fPrem").checked; F.from = $("fFrom").value; F.to = $("fTo").value;
  renderPool();
}
function renderChips() {
  const c = [];
  if (F.cat) c.push(["cat", t("fc_cat", catLabel(F.cat))]);
  if (F.status) c.push(["status", t("fc_status", t("st_" + F.status))]);
  if (F.smin !== null) c.push(["score", t("fc_score", `${F.smin}–${F.smax}`)]);
  if (F.linked) c.push(["linked", t("fc_linked")]);
  if (F.notified) c.push(["notified", t("fc_notified")]);
  $("chips").innerHTML = c.map(([k, l]) => `<span class="fchip">${esc(t("filter_chip", l))}<button data-rm="${k}">✕</button></span>`).join("");
}
function chartFilter(patch) {
  F = Object.assign(F0(), patch);
  syncFilterInputs(); switchTab("pool"); renderPool();
}

// ---------------- pool rendering ----------------
const marks = n => `${n.demo ? "▸" : ""}${n.premium ? "★" : ""}${n.notified ? "●" : ""}${n.status === "review" ? "◇" : ""}`;
function renderKpis() {
  const d = S.pool; if (!d) return;
  const k = (cls, v, l, id) => `<div class="kpi ${cls}"><div class="v">${v}</div><div class="l" ${id || ""}>${l}</div></div>`;
  $("poolKpis").innerHTML = k("", d.total, t("k_total")) + k("red", d.summary.red, t("k_red")) + k("amber", d.summary.amber, t("k_amber")) +
    k("blue", d.summary.review, t("k_review")) + k("green", d.summary.green, t("k_green")) + k("", d.notified, t("k_notified")) +
    k("alert", d.risky_under_fixed_rule, t("k_risky", d.fixed_rule_days)) +
    k("green", d.avg_days_to_clean ?? "–", t("ak_avg"));
}
function renderPool() {
  const d = S.pool; if (!d) return;
  let list = d.numbers.filter(passes);
  if (S.sort.k) {
    const k = S.sort.k, dir = S.sort.d;
    list = list.slice().sort((a, b) => (a[k] > b[k] ? 1 : a[k] < b[k] ? -1 : 0) * dir);
  }
  $("shown").textContent = t("n_shown", list.length, d.numbers.length);
  renderChips();
  if (S.view === "grid") {
    $("grid").innerHTML = list.map(n => `<div class="tile ${n.status}${n.id === S.selected ? " sel" : ""}" data-id="${n.id}">
      <div class="tn ltr">${fmtNum(n.msisdn)}</div><div class="ts">${Math.round(n.score)}</div>
      <div class="tm"><span>${[...new Set(n.top)].slice(0, 3).map(c => catDot(c)).join("")}</span><span>${marks(n)}</span></div></div>`).join("");
  } else {
    const cols = [["msisdn", "th_num"], ["status", "th_status"], ["score", "th_score"], ["quarantine_days", "th_days"], ["linked", "th_linked"], ["attempts", "th_att"],
                  ["tenure_years", "th_tenure"], ["plan", "th_plan"], ["cancel_date", "th_cancel"]];
    $("tblWrap").innerHTML = `<table><thead><tr>${cols.map(([k, l]) => `<th data-sort="${k}">${t(l)}${S.sort.k === k ? (S.sort.d > 0 ? " ▲" : " ▼") : ""}</th>`).join("")}</tr></thead><tbody>` +
      list.map(n => `<tr data-id="${n.id}"><td class="ltr">${fmtNum(n.msisdn)} ${marks(n)}</td><td><span class="pill ${n.status}">${t("st_" + n.status)}</span></td>
        <td><b>${Math.round(n.score)}</b></td><td>${n.quarantine_days}</td><td>${n.linked}</td><td>${n.attempts}</td><td>${n.tenure_years}</td>
        <td>${esc(n.plan)}</td><td class="ltr">${n.cancel_date}</td></tr>`).join("") + "</tbody></table>";
  }
}
function setView(v) {
  S.view = v; $("grid").hidden = v !== "grid"; $("tblWrap").hidden = v !== "table";
  $("vGrid").classList.toggle("on", v === "grid"); $("vTbl").classList.toggle("on", v === "table"); renderPool();
}

// ---------------- refresh (coalesced) ----------------
let rLoop = null, rAgain = false;
function refresh() {
  if (rLoop) { rAgain = true; return rLoop; }
  rLoop = (async () => {
    try { do { rAgain = false; await doRefresh(); } while (rAgain); } finally { rLoop = null; }
  })();
  return rLoop;
}
async function doRefresh() {
  const day = curDay(); setDay(day);
  const [pool, anal, det] = await Promise.all([
    api(`/api/pool?day=${day}`),
    S.tab === "analysis" ? api(`/api/analytics?day=${day}`) : null,
    S.selected ? api(`/api/number/${S.selected}?day=${day}`) : null,
  ]);
  S.pool = pool;
  $("dayLabel").textContent = t("day", day, pool.date);
  updateEngine(pool.engine);
  const first = !$("fStatus").options.length || ($("fProfile").options.length <= 1 && pool.numbers.length);
  if (first) fillSelects();
  const au = pool.auto_notify; $("auto").classList.toggle("on", au); $("auto").dataset.i18n = au ? "auto_on" : "auto_off"; $("auto").textContent = t(au ? "auto_on" : "auto_off");
  renderKpis(); renderPool();
  if (anal) { S.anal = anal; await updateAnalysis(); }
  if (det && S.selected) { S.detail = det; renderDrawer(det); }
}

// ---------------- tabs ----------------
function switchTab(tab) {
  S.tab = tab;
  $("tab-pool").hidden = tab !== "pool"; $("tab-analysis").hidden = tab !== "analysis";
  document.querySelectorAll("header nav a[data-tab]").forEach(a => a.classList.toggle("active", a.dataset.tab === tab));
  $("pTitle").dataset.i18n = "p_" + tab; $("pSub").dataset.i18n = "p_" + tab + "_s"; applyI18n($("phead"));
  history.replaceState(null, "", tab === "analysis" ? "/analysis" : "/");
  if (tab === "analysis") { initAnalysis(); }
  refresh();
}

// ---------------- drawer ----------------
function openDrawer(id) {
  S.selected = id; S.ai = null; S.detail = null;
  $("drawer").classList.add("open"); $("drawer").setAttribute("aria-hidden", "false");
  $("dbody").innerHTML = `<div class="muted">…</div>`;
  renderPool();
  refresh().then(() => { if (!S.busy && !S.playing && !S.streaming) runAI(); });
}
function closeDrawer() { S.selected = null; $("drawer").classList.remove("open"); $("drawer").setAttribute("aria-hidden", "true"); renderPool(); }
function scheduleAI(ms) { clearTimeout(S.aiTimer); S.aiTimer = setTimeout(() => { if (!S.busy && !S.playing && !S.streaming) runAI(); }, ms); }
async function runAI() {
  const id = S.selected, day = curDay(); if (!id) return;
  S.aiLoading = true; if (S.detail) renderDrawer(S.detail);
  try {
    const r = await post(`/api/number/${id}/ai?day=${day}`);
    updateEngine(r.engine_info);
    if (S.selected === id && curDay() === day) S.ai = {id, day, explain: r.explain, notices: r.notices};
  } catch (e) { /* keep offline text */ }
  S.aiLoading = false;
  if (S.selected === id && S.detail) renderDrawer(S.detail);
}

function gauge(score, color) {
  return `<svg class="gauge" viewBox="0 0 200 118" width="170"><path d="M20 100 A80 80 0 0 1 180 100" pathLength="100" fill="none" stroke="#e1ebe5" stroke-width="16" stroke-linecap="round"/>
    <path d="M20 100 A80 80 0 0 1 180 100" pathLength="100" fill="none" stroke="${color}" stroke-width="16" stroke-linecap="round" stroke-dasharray="${Math.max(0.5, score)} 100"/>
    <text x="100" y="92" text-anchor="middle" font-size="38">${Math.round(score)}</text>
    <text x="100" y="114" text-anchor="middle" font-size="11" style="fill:#61736d;font-weight:400">/ 100</text></svg>`;
}
function sparkline(points, color) {
  if (points.length < 2) return "";
  const W = 400, H = 80, maxDay = points[points.length - 1].day, minDay = points[0].day;
  const x = d => ((d - minDay) / Math.max(1, maxDay - minDay)) * (W - 10) + 5;
  const y = s => H - 6 - (s / 100) * (H - 12);
  const path = points.map((p, i) => `${i ? "L" : "M"}${x(p.day).toFixed(1)},${y(p.score).toFixed(1)}`).join(" ");
  const g = y(CFG.thresholds.green_below), r = y(CFG.thresholds.red_from);
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
    <line x1="0" x2="${W}" y1="${r}" y2="${r}" stroke="#c24b58" stroke-dasharray="4 4" stroke-width="1"/>
    <line x1="0" x2="${W}" y1="${g}" y2="${g}" stroke="#15966c" stroke-dasharray="4 4" stroke-width="1"/>
    <path d="${path}" fill="none" stroke="${color}" stroke-width="2.5" vector-effect="non-scaling-stroke"/></svg>`;
}
const STATUS_COLOR = {red: "#c24b58", amber: "#d6a335", green: "#15966c", review: "#4f86b8"};
function timelines(d) {
  const keys = Object.keys(d.sender_days || {}); if (!keys.length) return `<span class="muted">${t("nothing")}</span>`;
  const lo = d.cancel_day, hi = Math.max(d.day, lo + 1), pos = x => Math.min(100, Math.max(0, ((x - lo) / (hi - lo)) * 100));
  const nd = d.notified_day;
  return keys.map(k => {
    const sc = (d.senders.find(s => s.sender_name === k) || {}).category;
    return `<div class="tline"><span class="lb" title="${esc(k)}">${esc(k)}</span><div class="strip">
      ${d.sender_days[k].filter(x => x <= hi).map(x => `<i class="dot" style="left:${pos(x).toFixed(1)}%;background:${catColor(sc)}"></i>`).join("")}
      ${nd !== null && nd !== undefined ? `<i class="mk" style="left:${pos(nd).toFixed(1)}%"></i>` : ""}</div></div>`;
  }).join("");
}
function renderDrawer(d) {
  const body = $("dbody"), keep = body.scrollTop;
  const color = STATUS_COLOR[d.status];
  $("dtitle").textContent = fmtNum(d.msisdn);
  const aiOk = S.ai && S.ai.id === d.id && S.ai.day === d.day;
  const ex = aiOk && S.ai.explain ? S.ai.explain : d.explain;
  const n = aiOk && S.ai.notices !== undefined ? S.ai.notices : d.notices;
  const th = d.thresholds, chip = (on, k) => `<span class="stepchip ${on ? "on" : ""}">${t(k)}</span>`;
  const rows = d.senders.filter(s => s.risk > 0).map(s => `<tr>
      <td>${catDot(s.category)}</td><td>${esc(s.sender_name)}<br><span class="muted">${esc(catLabel(s.category))}</span></td>
      <td>${s.sms}${s.calls ? ` / ${s.calls} calls` : ""}</td><td>${s.days_since}d</td>
      <td style="width:78px"><div class="bar"><span style="width:${Math.min(100, s.risk * 2)}%;background:${color}"></span></div>${s.risk}</td>
      <td>${s.notice === "stopped" ? `<span class="st-stopped">${t("stopped")}</span>` : s.notice === "still trying" ? `<span class="st-trying">${t("trying")}</span>` : ""}</td>
      <td><span class="badge ${esc(s.engine)}">${esc(s.engine)}</span></td></tr>`).join("");
  let gate;
  if (d.status === "green") gate = `<p class="gate-ok"><b>${t("rel_ok")}</b></p>`;
  else if (d.status === "review") gate = `<p class="gate-rev"><b>${t("rel_rev")}</b> <button id="approve" class="primary">${t("approve")}</button></p>`;
  else gate = `<ul class="reasons">${(d.reasons || []).map(r => `<li>${esc(r)}</li>`).join("")}</ul>`;
  let nhtml = `<div class="muted">${t("no_notice")}</div>`;
  if (n) nhtml = `${n.sent ? `<div class="muted">${t("sent_day", n.day)}</div>` : ""}
    <div class="notice"><b>${t("to_senders", (n.to_senders || []).length)}</b>
      ${(n.to_senders || []).map(s => `<span class="cchip" style="--c:${catColor(s.category)}">${catDot(s.category)}${esc(String(s.sender).split(" / ")[0])}</span>`).join(" ") || "–"}
      <div class="pl muted" style="margin-top:4px">${esc(n.sender_text)}</div><div class="pl muted ar">${esc(n.sender_text_ar)}</div></div>
    <div class="notice ar"><b>${t("to_owner_ar")}</b><span class="pl">${esc(n.owner_ar)}</span></div>
    <div class="notice"><b>${t("to_owner")}</b><span class="pl">${esc(n.owner_en)}</span></div>`;
  const tl = d.timeline.map(e => `<div>${e.ts.slice(5, 16).replace("T", " ")} · <span class="ty">${e.type === "call" ? "CALL" : "SMS"}</span> ${catDot(e.category)}<b>${esc(e.sender_name)}</b>
      <span class="muted">${esc(catLabel(e.category))}</span> <span class="badge ${esc(e.engine)}">${esc(e.engine)}</span></div>`).join("");
  body.innerHTML = `
    <h2><span class="ltr">${fmtNum(d.msisdn)}</span> <span class="pill ${d.status}">${t("pill_" + d.status)}</span></h2>
    <div class="muted">${t("d_cancelled", d.cancel_date, d.quarantine_days, d.attempts_seen)}</div>
    <div class="chipsrow">${chip(d.steps.detect, "step1")}${chip(d.steps.score, "step2")}${chip(d.steps.notify, "step3")}${chip(d.steps.release, "step4")}</div>
    <div class="gaugebox"><div style="text-align:center">${gauge(d.score, color)}<div class="muted" style="font-size:12px">${t("d_score")}</div></div>
      <div>${sparkline(d.history, color)}<div class="muted" style="font-size:11px">${t("d_hist")} · <span style="color:#c24b58">- - ${CFG.thresholds.red_from}</span> <span style="color:#15966c">- - ${CFG.thresholds.green_below}</span></div></div></div>
    <div class="signals"><span>${t("s_tenure", d.tenure_years)}</span>${d.premium ? `<span>${t("s_prem")}</span>` : ""}
      <span>${t("s_plan", esc(d.plan))}</span><span>${t("s_hold", th.min_quarantine)}</span><span>${t("s_quiet", th.quiet_days)}</span>${th.needs_review ? `<span>${t("s_rev")}</span>` : ""}</div>
    <div class="sec">${t("why")} ${S.aiLoading ? `<span class="badge">${t("writing")}</span>` : ex.engine === "claude" ? `<span class="badge claude">${t("by_claude")}</span>` : `<span class="badge">${t("by_tpl")}</span>`}
      <button id="regen" class="small">↻</button></div>
    <div class="explain"><div class="en">${esc(ex.en)}</div><div class="ar">${esc(ex.ar)}</div></div>
    ${gate}
    <div class="sec">${t("senders")}</div>
    <table><thead><tr><th></th><th>${t("th_sender")}</th><th>${t("th_sms")}</th><th>${t("th_last")}</th><th>${t("th_risk")}</th><th>${t("th_notice")}</th><th>${t("th_eng")}</th></tr></thead><tbody>${rows}</tbody></table>
    <div class="sec">${t("timeline_h")}</div>${timelines(d)}
    <div class="sec">${t("notices_h")} ${n ? `<span class="badge ${n.engine === "claude" ? "claude" : ""}">${n.engine === "claude" ? t("by_claude") : t("by_tpl")}</span>` : ""}
      ${n && !n.sent ? `<button id="notifyOne" class="primary small">${t("send_notices")}</button>` : ""}</div>${nhtml}
    <div class="sec">${t("attempts_h")}</div><div class="tl">${tl || `<span class="muted">${t("nothing")}</span>`}</div>`;
  body.scrollTop = keep;
}

// ---------------- Try a sender ----------------
async function tryMessage() {
  const r = await post("/api/try", {sender: $("trySender").value, sender_type: $("tryType").value, sms: $("trySms").value, calls: $("tryCalls").value});
  const box = (title, res, extra) => `<div><b>${title}</b><br>${res
    ? `${catDot(res.category)}${esc(cat(res.category).en)} · ${esc(cat(res.category).ar)}<br><span class="muted">${esc(res.reason || res.name || "")}${res.confidence !== undefined ? " · confidence " + res.confidence : ""}</span>`
    : `<span class="muted">${esc(extra)}</span>`}</div>`;
  $("tryOut").innerHTML = `<div class="muted" style="margin-top:10px">${esc(r.sender)} · ${esc(r.sender_type)} · ${$("trySms").value} SMS · ${$("tryCalls").value} calls</div>
    <div class="cols">${box("1. Sender registry", r.registry, "not registered: the AI judges the sender ID")}${box("2. Claude", r.claude, r.claude_error || "")}${box("3. Offline rules", r.rules, "")}</div>`;
  refreshEngine();
}

// ---------------- play / stream ----------------
function play() {
  if (S.playing) { clearInterval(S.playing); S.playing = null; $("play").textContent = t("play"); return; }
  stopStream();
  $("play").textContent = t("pause");
  S.playing = setInterval(() => {
    const d = curDay();
    if (d >= CFG.demo_days) return play();
    $("day").value = Math.min(CFG.demo_days, d + 2); refresh();
  }, 300);
}
function stopStream() {
  if (S.es) { S.es.close(); S.es = null; }
  S.streaming = false; $("stream").classList.remove("on");
}
function startStream() {
  if (S.playing) play();
  if (S.es) S.es.close();
  S.streaming = true; $("stream").classList.add("on");
  const es = S.es = new EventSource(`/api/stream?day=${curDay()}&speed=${$("speed").value}`);
  $("feedHint").hidden = true;
  es.addEventListener("tick", e => {
    const m = JSON.parse(e.data);
    $("simClock").textContent = (m.ts || "").slice(0, 16).replace("T", " ");
    if (m.day !== curDay()) {
      $("day").value = m.day;
      const wait = 1000 - (Date.now() - S.tickAt);
      if (wait <= 0) { S.tickAt = Date.now(); refresh(); }
      else if (!S.tickTimer) S.tickTimer = setTimeout(() => { S.tickTimer = null; S.tickAt = Date.now(); refresh(); }, wait);
    }
  });
  es.addEventListener("attempt", e => addFeed(JSON.parse(e.data)));
  es.addEventListener("classified", e => resolveFeed(JSON.parse(e.data)));
  es.addEventListener("end", () => { stopStream(); });
}
const tsShort = ts => String(ts || "").slice(5, 16).replace("T", " ");
function chipFor(a) {
  if (a.pending) return `<span class="pendchip">${t(ENGINE && ENGINE.live ? "classifying_c" : "classifying")}</span>`;
  return `<span class="cchip" style="--c:${catColor(a.category)}">${catDot(a.category)}${esc(catLabel(a.category))}</span>`;
}
function addFeed(a) {
  const f = $("feed");
  f.insertAdjacentHTML("afterbegin", `<div class="frow${a.pending ? " pend" : ""}" data-sender="${esc(a.sender)}"><span class="ft">${tsShort(a.ts)}</span>
    <span class="ltr">${esc(a.msisdn_masked)}</span><span class="ty">${a.type === "call" ? "CALL" : "SMS"}</span><span class="fs" title="${esc(a.sender_name)}">${esc(a.sender_name)}</span>
    <span class="badge ${esc(a.engine)}">${esc(a.engine)}</span><span class="fc">${chipFor(a)}</span></div>`);
  const rows = f.querySelectorAll(".frow"); for (let i = rows.length - 1; i >= 60; i--) rows[i].remove();
  S.feedN++; $("feedCount").textContent = t("feed_recv", S.feedN);
}
function resolveFeed(c) {
  document.querySelectorAll("#feed .frow.pend").forEach(r => {
    if (r.dataset.sender !== c.sender) return;
    r.classList.remove("pend");
    r.querySelector(".fc").innerHTML = chipFor({category: c.category});
    const b = r.querySelector(".badge"); b.className = "badge " + c.engine; b.textContent = c.engine;
  });
  refreshEngine();
}

// ---------------- demo scene ----------------
function say(en, ar, extra) {
  const b = $("sceneBar"); b.style.display = "block";
  b.innerHTML = `<button class="x" onclick="this.parentNode.style.display='none'">✕</button><div>${en}</div><div class="ar">${ar || ""}</div>${extra || ""}`;
}
async function scene() {
  if (S.busy) return; S.busy = true;
  try {
    if (S.playing) play(); stopStream();
    await post("/api/reset"); S.ai = null; F = F0(); syncFilterInputs(); $("feed").querySelectorAll(".frow").forEach(r => r.remove());
    switchTab("pool");
    S.selected = CFG.demo_number; $("day").value = 20;
    $("drawer").classList.add("open"); await refresh();
    say("1 · Detect: mall adverts, a telesales centre and a debt collector keep contacting this cancelled number", "١ · رصد: إعلانات المول ومركز تسويق هاتفي وجهة تحصيل ما زالت تتواصل مع هذا الرقم الملغى");
    await sleep(4000);
    let d = S.detail;
    say(`2 · Score: spam score ${Math.round(d.score)}/100 → RED. The shop cannot sell it.`, `٢ · تقييم: درجة الإزعاج ${Math.round(d.score)}/100 ← أحمر. المتجر لا يستطيع بيعه.`);
    await sleep(4000);
    $("day").value = 25; await refresh();
    await post(`/api/number/${S.selected}/notify?day=25`); S.ai = null; await refresh();
    say("3 · Notify: the operator tells the advertisers, the telesales centre and the collector the number is cancelled, and texts the old owner", "٣ · تبليغ: يخبر المشغّل المعلنين ومركز التسويق وجهة التحصيل بإلغاء الرقم ويراسل مالكه السابق");
    await sleep(4500);
    let mallStopped = false;
    for (let day = 26; day <= CFG.demo_days; day++) {
      $("day").value = day; await refresh(); d = S.detail;
      const mall = d.senders.find(s => s.sender === "Promo-Mall");
      if (!mallStopped && mall && mall.notice === "stopped") {
        mallStopped = true;
        say(`Day ${day}: the mall adverts stopped ✓ The score is falling…`, `اليوم ${day}: توقفت إعلانات المول ✓ الدرجة تنخفض…`);
        await sleep(2500);
      }
      if (d.status === "green") break;
      await sleep(120);
    }
    say(`4 · Release: score ${d.score} → GREEN. On sale with a clean-number guarantee.`, `٤ · إفراج: الدرجة ${d.score} ← أخضر. معروض للبيع مع ضمان رقم نظيف.`);
    await sleep(5000);
    say(`${t("scene_shop")}`, "", `<div style="margin-top:8px"><a href="/shop"><button class="primary">${t("open_shop")}</button></a></div>`);
  } finally { S.busy = false; }
}

// ---------------- analysis ----------------
const CH = {};
let analysisReady = false;
async function initAnalysis() {
  if (analysisReady) return; analysisReady = true;
  buildROI();
  try { await loadChart(); } catch (e) { return; }
  const click = fn => (evt, els, chart) => { if (els.length) fn(els[0], chart); };
  const opt = (extra) => Object.assign({responsive: true, maintainAspectRatio: false, plugins: {legend: {display: false}}}, extra);
  CH.time = new Chart($("chTime"), {type: "bar", data: {labels: [], datasets: []}, options: opt({
    plugins: {legend: {display: false}}, scales: {x: {stacked: true, ticks: {maxTicksLimit: 10}}, y: {stacked: true}},
    onClick: click((el, c) => { const k = c.data.datasets[el.datasetIndex].key; if (k) chartFilter({cat: k}); })})});
  CH.score = new Chart($("chScore"), {type: "bar", data: {labels: [], datasets: [{data: [], backgroundColor: []}]}, options: opt({
    onClick: click((el, c) => { const m = String(c.data.labels[el.index]).match(/(\d+)\D+(\d+)/); if (m) chartFilter({smin: +m[1], smax: +m[2]}); })})});
  CH.funnel = new Chart($("chFunnel"), {type: "bar", data: {labels: [], datasets: [{data: [], backgroundColor: ["#1F8A94", "#4f86b8", "#d6a335", "#15966c"]}]},
    options: opt({indexAxis: "y", onClick: click(el => { const k = ["detect", "score", "notify", "release"][el.index];
      chartFilter(k === "detect" ? {linked: true} : k === "notify" ? {notified: true} : k === "release" ? {status: "green"} : {}); })})});
  CH.cat = new Chart($("chCat"), {type: "bar", data: {labels: [], datasets: [{data: [], backgroundColor: []}]}, options: opt({indexAxis: "y",
    onClick: click((el, c) => { const k = c.data.keys[el.index]; if (k) chartFilter({cat: k}); }),
    plugins: {legend: {display: false}, tooltip: {callbacks: {afterLabel: ctx => { const a = S.anal; const k = ctx.chart.data.keys[ctx.dataIndex];
      return a ? `${a.senders_by_category[k] ?? 0} ${t("unique_s")}` : ""; }}}}})});
  CH.notice = new Chart($("chNotice"), {type: "bar", data: {labels: [], datasets: [{data: [], backgroundColor: ["#c24b58", "#15966c"]}]}, options: opt({scales: {y: {beginAtZero: true, suggestedMax: 10}}})});
  const rule = {id: "rule90", afterDraw(chart) {
    const labels = chart.data.labels, i = labels.findIndex(l => String(l).startsWith("91")); if (i < 1) return;
    const xs = chart.scales.x, x = (xs.getPixelForValue(i) + xs.getPixelForValue(i - 1)) / 2, ca = chart.chartArea, c = chart.ctx;
    c.save(); c.strokeStyle = "#d6a335"; c.setLineDash([5, 4]); c.lineWidth = 1.5; c.beginPath(); c.moveTo(x, ca.top); c.lineTo(x, ca.bottom); c.stroke();
    c.setLineDash([]); c.fillStyle = "#d6a335"; c.font = '11px "system-ui",sans-serif'; c.textAlign = "left"; c.fillText(t("fixed90"), x + 4, ca.top + 11); c.restore(); }};
  CH.days = new Chart($("chDays"), {type: "bar", data: {labels: [], datasets: [{data: [], backgroundColor: "#218b69"}]}, options: opt({}), plugins: [rule]});
  if (!S.sim) { try { S.sim = await api("/api/simulation"); } catch (e) {} }
  if (S.anal) await updateAnalysis();
  refresh();
}
function setData(chart, labels, ds) {
  chart.data.labels = labels;
  if (chart.data.datasets.length === ds.length) ds.forEach((d, i) => Object.assign(chart.data.datasets[i], d)); else chart.data.datasets = ds;
  chart.update("none");
}
async function updateAnalysis() {
  const a = S.anal; if (!a) return;
  const k = a.kpis, tile = (cls, v, l) => `<div class="kpi ${cls}"><div class="v">${v}</div><div class="l">${l}</div></div>`;
  const pc = v => (v === null || v === undefined ? "–" : v + "%");
  $("anKpis").innerHTML =
    `<div class="kpi head"><div class="v ltr">${k.fixed_rule_sold_linked} <small>/ ${k.in_quarantine} (${k.fixed_rule_sold_linked_pct}%)</small></div><div class="l">${t("ak_head", k.fixed_rule_days)}</div></div>` +
    tile("", k.in_quarantine, t("ak_total")) + tile("red", k.red, t("k_red")) + tile("amber", k.amber, t("k_amber")) + tile("blue", k.review, t("k_review")) + tile("green", k.green, t("k_green")) +
    tile("", k.attempts_today, t("ak_today")) + tile("red", k.sensitive_today, t("ak_sens")) + tile("", k.numbers_notified, t("ak_notified")) + tile("", k.sender_notices, t("ak_notices")) +
    tile("green", pc(k.senders_stopped_pct), t("ak_stopped")) + tile("green", k.released_clean, t("ak_clean")) + tile("", k.avg_days_to_clean ?? "–", t("ak_avg"));
  updateEngine(a.engine);
  const f = $("feedCount"); if (!S.feedN) f.textContent = "";
  if (!CH.time) return;
  // attempts over time
  let days = a.attempts_by_day.days, ser = a.attempts_by_day.series, labels = days.map(String);
  const cats = Object.keys(ser);
  let data = cats.map(c => ser[c]);
  if (days.length > 60) {
    const w = 7, nb = Math.ceil(days.length / w);
    data = data.map(arr => Array.from({length: nb}, (_, i) => arr.slice(i * w, i * w + w).reduce((p, q) => p + q, 0)));
    labels = Array.from({length: nb}, (_, i) => `d${days[i * w]}`);
  }
  setData(CH.time, labels, cats.map((c, i) => ({key: c, label: catLabel(c), data: data[i], backgroundColor: catColor(c)})));
  CH.time.options.plugins.legend.display = true; CH.time.options.plugins.legend.position = "bottom"; CH.time.options.plugins.legend.labels = {boxWidth: 10, font: {size: 10}};
  const sd = a.score_distribution;
  setData(CH.score, sd.bins, [{label: t("numbers_ax"), data: sd.counts, backgroundColor: sd.bins.map((b, i) => { const lo = parseInt(b); return lo >= CFG.thresholds.red_from ? "#c24b58" : lo < CFG.thresholds.green_below ? "#15966c" : "#d6a335"; })}]);
  setData(CH.funnel, [t("fn_detect"), t("fn_score"), t("fn_notify"), t("fn_release")], [{label: t("numbers_ax"), data: [a.funnel.detect, a.funnel.score, a.funnel.notify, a.funnel.release]}]);
  const ck = Object.keys(a.attempts_by_category).sort((x, y) => a.attempts_by_category[y] - a.attempts_by_category[x]);
  CH.cat.data.keys = ck;
  setData(CH.cat, ck.map(catLabel), [{label: t("attempts"), data: ck.map(c => a.attempts_by_category[c]), backgroundColor: ck.map(catColor)}]);
  const ne = a.notice_effect;
  setData(CH.notice, [t("nb_before"), t("nb_after")], [{label: t("attempts"), data: [ne.before_14d, ne.after_8_21d]}]);
  $("capNotice").textContent = ne.numbers ? t("nb_cap", ne.drop_pct ?? "–") + ` · ${ne.numbers} ${t("numbers")}` : t("nb_none");
  if (S.sim) {
    const s = S.sim.summary, h = s.histogram;
    setData(CH.days, h.bins, [{label: t("numbers_ax"), data: h.counts, backgroundColor: h.bins.map(b => parseInt(b) > 90 ? "#d6a335" : "#218b69")}]);
    $("capDays").textContent = t("hist_cap", s.clean_before_fixed_rule, s.held_longer_than_fixed_rule, s.guard_never_clean_in_window, s.need_reviewer);
  }
}

// AI insight
async function runInsight() {
  $("insightBtn").disabled = true; $("insightOut").innerHTML = `<div class="muted">…</div>`;
  try { S.insight = await post(`/api/insight?day=${curDay()}`); updateEngine(S.insight.engine_info); } catch (e) { S.insight = null; }
  $("insightBtn").disabled = false; renderInsight();
}
function renderInsight() {
  const r = S.insight; if (!r) { $("insightOut").innerHTML = ""; $("insightBadge").innerHTML = ""; return; }
  const L = LANG === "ar" ? "ar" : "en";
  $("insightBadge").innerHTML = r.engine === "claude" ? `<span class="badge claude">Claude · ${esc((r.engine_info || {}).model_writer)}</span>` : `<span class="badge">${t("insight_off")}</span>`;
  $("insightOut").innerHTML = `<div class="sec">${t("insight_f")}</div>${(r.findings || []).map(f => `<div class="f ${L === "ar" ? "ar" : ""}">• ${esc(f[L])}</div>`).join("")}
    <div class="sec">${t("insight_a")}</div><div class="f ${L === "ar" ? "ar" : ""}"><b>${esc((r.action || {})[L])}</b></div>`;
}

// ROI
const SLIDERS = [["rel", 1, 15, 0.1], ["prob", 0, 15, 0.5], ["cost", 20, 300, 1], ["pNum", 0, 3, 0.1], ["prev", 0, 100, 1]];
const OTHERS = ["contacts", "cpc", "swap", "churn", "ltv", "checks", "pChk"];
const roiCost = c => c.contacts * c.cpc + (c.swap / 100) * CFG.roi.swap_cost + (c.churn / 100) * c.ltv;
let ROI = null, roiCase = "mid";
function loadCase(name) { roiCase = name; ROI = Object.assign({}, CFG.roi.cases[name]); ROI.cost = Math.round(roiCost(ROI) * 10) / 10; }
function buildROI() {
  if (!ROI) loadCase("mid");
  const inp = Object.fromEntries(CFG.roi.inputs.map(i => [i.key, i]));
  const lab = k => (k === "cost" ? {label: t("r_cost"), source: t("r_cost_src")} : k === "rel" ? {label: t("r_rel"), source: inp.rel.source} : k === "prob" ? {label: t("r_prob"), source: inp.prob.source}
    : k === "pNum" ? {label: t("r_pnum"), source: inp.pNum.source} : k === "prev" ? {label: t("r_prev"), source: inp.prev.source} : inp[k]);
  const T = CFG.roi.table;
  $("roi").innerHTML = `<div class="row"><h3 style="margin:0">${t("roi_h")}</h3>
      ${["low", "mid", "high"].map(c => `<button class="small ${roiCase === c ? "primary" : ""}" data-case="${c}">${t("case_" + c)}</button>`).join("")}</div>
    <div class="muted" style="margin:6px 0 12px">${t("roi_note")}</div>
    <div class="rsl">${SLIDERS.map(([k, mn, mx, st]) => `<div><div>${esc(lab(k).label)}<span class="asm">${t("assumption")}</span></div>
      <div class="sl"><input type="range" data-roi="${k}" min="${mn}" max="${mx}" step="${st}" value="${ROI[k]}"><output id="o_${k}"></output></div><div class="src">${esc(lab(k).source)}</div></div>`).join("")}</div>
    <details><summary>${t("r_all")}</summary><div class="allin">${OTHERS.map(k => `<label><div>${esc(inp[k].label)}<span class="asm">${t("assumption")}</span></div>
      <input type="number" step="any" data-roi="${k}" value="${ROI[k]}"><div class="src">${esc(inp[k].source)}</div></label>`).join("")}</div></details>
    <div class="outs" id="roiOuts"></div>
    <table class="fixedtbl"><thead><tr><th></th>${["low", "mid", "high"].map(c => `<th>${t("case_" + c)}</th>`).join("")}</tr></thead><tbody>
      ${[["cases", "o_cases", fmtInt], ["cost_per_case", "o_cpc", v => fmtMoney(v)], ["problem_cost", "o_cost", fmtMoney], ["operator_saves", "o_saves", fmtMoney], ["operator_pays", "o_pays", fmtMoney],
         ["operator_return", "o_ret", v => v + "×"], ["api_revenue", "o_api", fmtMoney], ["revenue", "o_rev", fmtMoney]].map(([k, l, f]) =>
        `<tr><td>${t(l)}</td>${["low", "mid", "high"].map(c => `<td><span class="ltr">${f(T[c].outputs[k])}</span></td>`).join("")}</tr>`).join("")}</tbody></table>`;
  calcROI();
}
function calcROI() {
  const r = ROI, cases = r.rel * 1e6 * r.prob / 100, cost = cases * r.cost, saves = cost * r.prev / 100, pays = r.rel * 1e6 * r.pNum, api = r.checks * 1e6 * r.pChk;
  SLIDERS.forEach(([k]) => { const o = $("o_" + k); if (o) o.textContent = k === "cost" ? Math.round(r[k]) : k === "rel" ? r[k].toFixed(1) : r[k]; });
  const o = (cls, v, l) => `<div class="out ${cls}"><div class="v ltr">${v}</div><div class="l">${t(l)}</div></div>`;
  $("roiOuts").innerHTML = o("", fmtInt(cases), "o_cases") + o("", fmtMoney(cost), "o_cost") + o("", fmtMoney(saves), "o_saves") + o("", fmtMoney(pays), "o_pays") +
    o("hl", pays ? (saves / pays).toFixed(1) + "×" : "–", "o_ret") + o("", fmtMoney(api), "o_api") + o("hl", fmtMoney(pays + api), "o_rev");
}

// ---------------- language hook ----------------
function onLang() {
  fillSelects(); renderKpis(); renderPool(); $("play").textContent = t(S.playing ? "pause" : "play");
  if (S.pool) $("dayLabel").textContent = t("day", curDay(), S.pool.date);
  $("auto").textContent = t($("auto").classList.contains("on") ? "auto_on" : "auto_off");
  $("lgRed").textContent = `${t("st_red")} ≥ ${CFG.thresholds.red_from}`; $("lgGreen").textContent = `${t("st_green")}: < ${CFG.thresholds.green_below}`;
  if (S.detail && S.selected) renderDrawer(S.detail);
  if (analysisReady) { buildROI(); updateAnalysis(); renderInsight(); }
  if (S.feedN) $("feedCount").textContent = t("feed_recv", S.feedN);
}

// ---------------- init ----------------
(async () => {
  renderHeader("pool");
  await loadConfig(); updateEngine(CFG.engine);
  $("lgRed").textContent = `${t("st_red")} ≥ ${CFG.thresholds.red_from}`; $("lgGreen").textContent = `${t("st_green")}: < ${CFG.thresholds.green_below}`;
  $("day").max = CFG.demo_days; $("day").value = getDay();
  applyI18n(document);
  $("day").oninput = () => { if (S.streaming) { stopStream(); startStream(); } refresh().then(() => { if (S.selected) scheduleAI(800); }); };
  $("play").onclick = play; $("scene").onclick = scene;
  $("auto").onclick = async () => {
    await post(`/api/auto_notify?day=${curDay()}`, {on: !$("auto").classList.contains("on")});
    await refresh(); if (S.streaming) startStream();
  };
  $("stream").onclick = () => (S.streaming ? stopStream() : S.busy ? null : startStream());
  $("speed").onchange = () => { if (S.streaming) startStream(); };
  $("reset").onclick = async () => {
    if (S.playing) play(); stopStream(); await post("/api/reset");
    $("day").value = 0; S.ai = null; S.selected = null; S.feedN = 0; F = F0(); syncFilterInputs(); $("drawer").classList.remove("open");
    $("feed").querySelectorAll(".frow").forEach(r => r.remove()); $("feedHint").hidden = false; $("feedCount").textContent = ""; $("simClock").textContent = "";
    refresh();
  };
  ["fQ", "fStatus", "fCat", "fProfile", "fPrem", "fTen", "fFrom", "fTo"].forEach(i => $(i).addEventListener(i === "fQ" ? "input" : "change", readFilterInputs));
  $("fClear").onclick = () => { F = F0(); syncFilterInputs(); renderPool(); };
  $("chips").onclick = e => { const k = e.target.dataset.rm; if (!k) return;
    if (k === "score") { F.smin = F.smax = null; } else F[k] = typeof F[k] === "boolean" ? false : ""; syncFilterInputs(); renderPool(); };
  $("vGrid").onclick = () => setView("grid"); $("vTbl").onclick = () => setView("table");
  const pick = e => { const el = e.target.closest("[data-id]"); if (el) openDrawer(el.dataset.id); };
  $("grid").onclick = pick;
  $("tblWrap").onclick = e => {
    const th = e.target.closest("th[data-sort]");
    if (th) { const k = th.dataset.sort; S.sort = S.sort.k === k ? {k, d: -S.sort.d} : {k, d: 1}; renderPool(); return; }
    pick(e);
  };
  $("dclose").onclick = closeDrawer;
  document.addEventListener("keydown", e => { if (e.key === "Escape" && S.selected) closeDrawer(); });
  $("dbody").onclick = async e => {
    const id = S.selected, day = curDay();
    if (e.target.id === "notifyOne") { await post(`/api/number/${id}/notify?day=${day}`); S.ai = null; await refresh(); }
    else if (e.target.id === "approve") { await post(`/api/number/${id}/approve`); S.ai = null; await refresh(); }
    else if (e.target.id === "regen") runAI();
  };
  $("tryBtn").onclick = tryMessage;
  $("presets").innerHTML = `${t("examples")} ` + PRESETS.map((p, i) => `<button class="small" data-i="${i}">${esc(p.sender)}</button>`).join("");
  $("presets").onclick = e => { const b = e.target.closest("button[data-i]"); if (!b) return; const p = PRESETS[b.dataset.i];
    $("trySender").value = p.sender; $("tryType").value = p.type; $("trySms").value = p.sms; $("tryCalls").value = p.calls; tryMessage(); };
  document.querySelector("header nav").addEventListener("click", e => { const a = e.target.closest("a[data-tab]"); if (!a) return; e.preventDefault(); switchTab(a.dataset.tab); });
  $("insightBtn").onclick = runInsight;
  $("roi").addEventListener("input", e => { const k = e.target.dataset.roi; if (!k) return; ROI[k] = Number(e.target.value);
    if (OTHERS.includes(k) && ["contacts", "cpc", "swap", "churn", "ltv"].includes(k)) { ROI.cost = Math.round(roiCost(ROI) * 10) / 10; const s = $("roi").querySelector('[data-roi="cost"]'); if (s) s.value = ROI.cost; }
    calcROI(); });
  $("roi").addEventListener("click", e => { const c = e.target.dataset.case; if (!c) return; loadCase(c); buildROI(); });
  loadChart().catch(() => {});
  await refresh();
  if (location.pathname === "/analysis" || location.hash === "#analysis") switchTab("analysis");
  setInterval(() => { if (!S.busy && !S.playing && !S.streaming) refreshEngine(); }, 6000);
})();
