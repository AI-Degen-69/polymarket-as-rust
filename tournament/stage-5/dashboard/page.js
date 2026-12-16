
const DATA = __DATA__;
const M = DATA.meta, ROWS = DATA.rows;

/* Canonical IDs: Stage 5 blocks continue after Stage 4 (62-70) -> 71-85 (incl. Benchmark) */
const BLOCKCANON = {
  "S5-00-bench-lat20":[71,"ie20-bench"],
  "S5-01b-lat20":[72,"ie20-ktoxic"],  "S5-02b-lat20":[73,"ie20-capscale"],
  "S5-01c-lat20":[74,"ie20-ep08tox"], "S5-02c-lat20":[75,"ie20-toxscale"],
  "S5-00-bench-lat5":[76,"lon5-bench"],
  "S5-01b-lat5":[77,"lon5-ktoxic"],   "S5-02b-lat5":[78,"lon5-capscale"],
  "S5-01c-lat5":[79,"lon5-ep08tox"],  "S5-02c-lat5":[80,"lon5-toxscale"],
  "S5-00-bench-lat60":[81,"s60-bench"],
  "S5-01b-lat60":[82,"s60-ktoxic"],   "S5-02b-lat60":[83,"s60-capscale"],
  "S5-01c-lat60":[84,"s60-ep08tox"],  "S5-02c-lat60":[85,"s60-toxscale"]
};
const bnum = slug => { const m = BLOCKCANON[slug]; return m ? String(m[0]).padStart(2,"0") : null; };
const bcodeOf = slug => { const m = BLOCKCANON[slug]; return m ? String(m[0]).padStart(2,"0") + "-" + m[1] : slug; };
const bcode = r => bcodeOf(r.block);
const ccode = r => { const m = /^#(\d+)\//.exec(r.id || ""); const n = bnum(r.block); return m && n ? n + "-" + String.fromCharCode(96 + (+m[1])) : r.id; };

const money = v => v==null ? "—" : `<bdi dir="ltr">${v<0?"−$":"+$"}${Math.abs(v).toFixed(2)}</bdi>`;
const money4 = v => v==null ? "—" : `<bdi dir="ltr">${v<0?"−$":"+$"}${Math.abs(v).toFixed(4)}/w</bdi>`;
const pp = v => v==null ? "—" : `<bdi dir="ltr">${v.toFixed(0)}%</bdi>`;
const frac = (a,b) => `<bdi dir="ltr">${a}</bdi> מתוך <bdi dir="ltr">${b}</bdi>`;
const cls = v => v==null ? "" : v>0 ? "g" : v<0 ? "r" : "";
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const fmtTime = s => (s||"").replace("T"," ").replace("Z"," UTC");

const ARM = {lat20:"Ireland delay (20ms)", lat5:"London delay (5ms)", lat60:"לחץ רשת עליון (60ms)"};
const FAM = {bench:"בקרה (Benchmark)", cap100:"משפחה A — תקרת $100", tox300:"משפחה B — רעילות / $300"};
const STATUS_HE = {"READ COMPLETE":"הקריאה הושלמה", "NOT RUN":"נעול — מוכן להרצה"};
const statusHe = s => STATUS_HE[s] || String(s)
  .replace(/^RUNNING - (\d+) of (\d+) blocks$/, "ריצה בעיצומה — $1 מתוך $2 בלוקים")
  .replace(/^PARTIAL - (\d+) of (\d+) blocks$/, "חלקי — $1 מתוך $2 בלוקים");

function winCount(r){
  const g = r.gate || {};
  if(r.logN != null) return +r.logN;
  if(r.eq && r.eq.length) return r.eq.length;
  if(g.is_windows != null && g.oos_windows != null) return (+g.is_windows) + (+g.oos_windows);
  return M.windows != null ? +M.windows : null;
}
function logSyncOf(r){
  if(!r.measured || r.net0 == null) return null;
  if(r.logN != null && r.logDiff != null) return {n: +r.logN, diff: +r.logDiff};
  if(!r.eq || !r.eq.length) return null;
  return {n: r.eq.length, diff: Math.abs(r.eq[r.eq.length - 1] - r.net0)};
}
function logSyncPass(r){
  const s = logSyncOf(r);
  if(!s) return null;
  const want = M.windows != null ? +M.windows : 903;
  return s.n === want && s.diff <= 0.005;
}
function eligOf(r){
  if(!r.measured) return false;
  if(r.freezeState != null) return r.freezeState === "pass";
  const g = r.gate || {};
  if(g.verdict != null && g.verdict !== "APPROVED") return false;
  const n = parseFloat(g.neighbors);
  const w = winCount(r);
  const envOk = r.envNetOk === true;
  const ci20 = r.ie20DayCiLo != null ? r.ie20DayCiLo : r.dayCiLo;
  const ciOk = ci20 != null && ci20 > 0 && r.base40DayCiLo != null && r.base40DayCiLo > 0;
  return w != null && w >= 400
    && logSyncPass(r) === true
    && g.is != null && g.is > 0
    && g.oos != null && g.oos > 0
    && r.net0 != null && r.net0 > 0 && envOk
    && ciOk
    && g.retention != null && g.retention >= 50
    && g.maxdd != null && g.maxdd <= 25
    && Number.isFinite(n) && n >= 60;
}
function rowFailReason(r){
  if(!r.measured) return r.note || "ממתין לריצת שלב 5 (מקור שלב 4: " + (r.sourceId || "—") + ")";
  const g = r.gate || {};
  const fails = [];
  if(g.verdict && g.verdict !== "APPROVED") fails.push("פסק דין " + g.verdict);
  if(logSyncPass(r) === false) fails.push("LOG_SYNC_N");
  if(g.is != null && g.is <= 0) fails.push("IS ≤ $0");
  if(g.oos != null && g.oos <= 0) fails.push("OOS ≤ $0");
  if(r.net0 != null && r.net0 <= 0) fails.push("Net ≤ $0");
  if(r.envNetOk === false) fails.push("Net שלילי ברמת דיליי אחרת");
  if(g.retention != null && g.retention < 50) fails.push("שימור כרונולוגי < 50%");
  if(g.maxdd != null && g.maxdd > 25) fails.push("MaxDD > 25%");
  if(r.envMaxDdOk === false && (g.maxdd == null || g.maxdd <= 25)) fails.push("MaxDD > 25% ב־40ms/60ms");
  const nbr = parseFloat(g.neighbors);
  if(Number.isFinite(nbr) && nbr < 60) fails.push("שכנים < 60%");
  const ci20 = r.ie20DayCiLo != null ? r.ie20DayCiLo : (r.arm === "lat20" ? r.dayCiLo : null);
  if(ci20 != null && ci20 <= 0) fails.push(`DayCI95_Lo(20ms) ${ci20.toFixed(4)}/w ≤ $0`);
  if(r.base40DayCiLo != null && r.base40DayCiLo <= 0) fails.push(`DayCI95_Lo(40ms) ${r.base40DayCiLo.toFixed(4)}/w ≤ $0`);
  if(fails.length) return (r.family === "bench" ? "בקרה · " : "נכשל: ") + fails.join(" · ");
  if(r.freezeState === "on_track") return "עובר כל שער שנמדד — ממתין להשלמת 5ms ו־60ms";
  return "כשיר להקפאה: עומד בכל 9 התנאים כולל DayCI95_Lo ו־5–60ms";
}

const ELIG_COUNT = ROWS.filter(eligOf).length;
const ONTRACK_COUNT = ROWS.filter(r => r.measured && r.freezeState === "on_track").length;
const APPROVED_ROWS = ROWS.filter(r => r.measured && (r.gate || {}).verdict === "APPROVED").length;

document.getElementById("metaline").innerHTML = [
  ["חלונות", M.windows], ["תאריכי UTC", M.dates], ["בלוקים", M.blocks],
  ["מצב", statusHe(M.status)]
].map(([k,v]) => `<span class="chip">${k} <b>${esc(v)}</b></span>`).join("");
document.getElementById("built").textContent = fmtTime(M.built);
document.getElementById("sha").textContent = M.sha;
document.getElementById("srcFooter").textContent = M.scored === 0
  ? "הדף במצב שלד טרום־ריצה (עוגן 40ms נקרא משלב 4)."
  : "הערכים נקראו מ־summary.txt של כל בלוק.";
document.getElementById("virginCountInline").textContent = M.virginReady != null ? String(M.virginReady) : "—";

const sb = document.getElementById("statusBanner");
sb.className = "banner" + (M.status === "READ COMPLETE" ? "" : " warn");
sb.innerHTML = `<div><b>${esc(statusHe(M.status))}.</b> ${esc(M.statusNote)}</div>`;

const statusKnowEl = document.getElementById("statusKnowLi");
if(statusKnowEl){
  statusKnowEl.innerHTML = M.status === "READ COMPLETE"
    ? '<span class="pill pass">הושלם</span> <b>שלב <bdi dir="ltr">5</bdi> הושלם ונסגר (<bdi dir="ltr">15/15</bdi> בלוקים · <bdi dir="ltr">48/48</bdi> שורות).</b> המפעיל הקפיא את <bdi dir="ltr"><code>65-b</code></bdi> (<bdi dir="ltr">Cap $300</bdi>) ו־<bdi dir="ltr"><code>46-b</code></bdi> (<bdi dir="ltr">Cap $100</bdi>) לשלב <bdi dir="ltr">6</bdi> לצד בקרת <bdi dir="ltr"><code>44-c</code></bdi> (<bdi dir="ltr">DEFAULTS.json</bdi>).'
    : '<span class="pill warn">מצב</span> <b>שלב <bdi dir="ltr">5</bdi> פעיל.</b> להמשך ריצת הבלוקים הנותרים עם פלט התקדמות חי: <code>.\\scripts\\run-stage5.ps1 -Resume</code>.';
}

document.getElementById("kpis").innerHTML = [
  ["שורות שנמדדו", frac(M.scored, M.planned), `${M.blocksRun || 0} מתוך ${M.blocks} בלוקים הסתיימו · ${M.windows} חלונות`],
  ["APPROVED בסריקה", frac(APPROVED_ROWS, M.scored || M.planned), "עברו את שערי הבסיס של summary.txt"],
  ["כשירות להקפאה (Kelly)", frac(M.uniqueFreezeEligible || 0, M.uniqueCandidates || 13),
    (M.uniqueOnTrack && M.blocksRun < M.blocks)
      ? `${M.uniqueOnTrack} במסלול · ממתין ל־5ms/60ms`
      : '9 תנאי מעבר (כולל <bdi dir="ltr">DayCI95_Lo &gt; $0</bdi> ב־<bdi dir="ltr">20/40ms</bdi>)']
].map(([k,v,s]) => `<div class="kpi"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${s}</div></div>`).join("");

/* ---- 01 parameter matrix ---- */
const CAND_DEFAULTS = {"Bankroll":"off","EP":"0.8","c":"off","Tox":"off","Cap":"$300","Lat":"40"};
const CAND_ARG = ["Lat"];
const CAND_COLS = ["Bankroll","EP","c","Tox","Cap","Lat"];
const CAND_NAMES = {Bankroll:"Bankroll", EP:"Entry Prob", c:"Kelly c", Tox:"Toxic Spr", Cap:"KellyHardCap", Lat:"Latency ms"};
const CAND_STICKY = ["בלוק", "הגדרה", "רמת דיליי"];
function candRows(){
  return ROWS.map(r => ({
    g:[bcode(r), ccode(r), ARM[r.arm] || r.arm],
    p:r.params || {},
    m:r.measured,
    q:(bcode(r) + " " + ccode(r) + " " + r.block + " " + r.id + " " + (r.sourceId || "") + " " + (ARM[r.arm] || "") + " " + (FAM[r.family] || "") + " " + JSON.stringify(r.params || {}))
  }));
}
(function candMatrix(){
  const tbl = document.getElementById("candMatrix");
  if(!tbl) return;
  const qEl = document.getElementById("cmQ"), bEl = document.getElementById("cmBlock");
  const chEl = document.getElementById("cmChanged"), naEl = document.getElementById("cmHideNA");
  const cntEl = document.getElementById("cmCount");
  const rows = candRows();
  const blocks = [...new Set(rows.map(r => r.g[0]))];
  bEl.innerHTML = '<option value="">כל הבלוקים</option>' +
    blocks.map(b => `<option value="${esc(b)}">${esc(b)}</option>`).join("");
  const eff = (p, k) => p[k];
  const isOn = v => { const s = String(v).toLowerCase(); return s === "true" || s === "on" || s === "yes"; };
  const isOff = v => { const s = String(v).toLowerCase(); return s === "false" || s === "off"; };
  function cellHTML(k, p){
    const v = eff(p, k);
    if(v == null || v === "") return `<td class="cell-na" data-k="${esc(k)}"></td>`;
    const s = String(v);
    if(isOn(s)) return `<td data-k="${esc(k)}"><span class="v val-on">on</span></td>`;
    if(isOff(s)) return `<td data-k="${esc(k)}"><span class="v val-off">off</span></td>`;
    const d = CAND_DEFAULTS[k];
    const mod = d == null || String(d) !== s;
    return `<td data-k="${esc(k)}"><span class="v${mod ? " val-mod" : ""}">${esc(s)}</span></td>`;
  }
  function render(){
    const q = (qEl.value || "").trim().toLowerCase(), b = bEl.value;
    const shown = rows.filter(r => {
      if(b && r.g[0] !== b) return false;
      if(!q) return true;
      return (r.g.join(" ") + " " + (r.q || "")).toLowerCase().includes(q);
    });
    const changed = k => shown.some(r => { const v = eff(r.p, k); return v != null && v !== "" && String(v) !== String(CAND_DEFAULTS[k] ?? ""); });
    const defined = k => shown.some(r => { const v = eff(r.p, k); return v != null && v !== ""; });
    let cols = CAND_COLS;
    if(chEl.checked) cols = cols.filter(changed);
    if(naEl.checked) cols = cols.filter(defined);
    const head = `<thead><tr>${CAND_STICKY.map((h, i) =>
      `<th class="col-stick-${i + 1}">${esc(h)}</th>`).join("")}${cols.map(k =>
      `<th data-k="${esc(k)}" class="${CAND_ARG.indexOf(k) >= 0 ? "arg-col" : "param-col"}">${esc(CAND_NAMES[k])}</th>`).join("")}<th class="he-col">סטטוס</th></tr></thead>`;
    const defRow = `<tr class="defaults-row">${CAND_STICKY.map((_, i) =>
      `<td class="col-stick-${i + 1}">${i === 0 ? "DEFAULTS" : i === 1 ? "DEFAULTS.json" : "—"}</td>`).join("")}${cols.map(k =>
      cellHTML(k, CAND_DEFAULTS)).join("")}<td>—</td></tr>`;
    const body = shown.map(r => `<tr>${r.g.map((v, i) =>
      `<td class="col-stick-${i + 1}">${i < 2 || /^[A-Za-z]/.test(v) ? `<bdi dir="ltr">${esc(v)}</bdi>` : esc(v)}</td>`).join("")}${cols.map(k =>
      cellHTML(k, r.p)).join("")}<td>${r.m?`<span class="pill pass">נמדד</span>`:`<span class="pill n">ממתין</span>`}</td></tr>`).join("");
    tbl.innerHTML = head + `<tbody>${defRow}${body}</tbody>`;
    cntEl.textContent = `${shown.length} מתוך ${rows.length} שורות · ${cols.length} עמודות פרמטר`;
  }
  qEl.oninput = render; bEl.onchange = render; chEl.onchange = render; naEl.onchange = render;
  render();
})();

/* ---- 03 results ---- */
function verdictPill(v){
  if(!v) return `<span class="pill n">ממתין</span>`;
  const pass = v === "APPROVED", wait = v === "GATED" || v === "N/A";
  return `<span class="pill ${pass?"pass":wait?"warn":"fail"}">${esc(v)}</span>`;
}
function retClass(v){ return v==null ? "c-na" : v>=100 ? "c-good" : v>=50 ? "c-ok" : "c-bad"; }
function dragClass(v){ return v==null ? "c-na" : v<=30 ? "c-good" : v<=50 ? "c-ok" : "c-bad"; }
function tailClass(v){ return v==null ? "c-na" : v<=50 ? "c-good" : v<=80 ? "c-ok" : "c-bad"; }
function nbrClass(s){ const v=parseFloat(s); return Number.isFinite(v) ? (v>=60 ? "c-good" : v>=50 ? "c-ok" : "c-bad") : "c-na"; }
function ddClass(v){ return v==null ? "c-na" : v>25 ? "c-bad" : "c-good"; }
function dragTailHTML(s){
  if(!s || s==="—") return "—";
  const p = String(s).replace(/%/g,"").split("/").map(x=>parseFloat(x));
  if(p.length!==2 || p.some(isNaN)) return esc(s);
  return `<bdi dir="ltr"><span class="${dragClass(p[0])}">${p[0]}%</span><span class="dt-sep"> / </span><span class="${tailClass(p[1])}">${p[1]}%</span></bdi>`;
}

const bf = document.getElementById("fBlock"), af = document.getElementById("fArm"), ff = document.getElementById("fFam");
[...new Set(ROWS.map(r=>r.block))].forEach(b=>bf.insertAdjacentHTML("beforeend",`<option value="${esc(b)}">${esc(bcodeOf(b))}</option>`));
const tblBody = document.querySelector("#tbl tbody");

function defaultsRowHTML(){
  const d20 = ROWS.find(r => r.block === "S5-00-bench-lat20" && r.idx === 2 && r.measured);
  const d5  = ROWS.find(r => r.block === "S5-00-bench-lat5"  && r.idx === 2 && r.measured);
  const d60 = ROWS.find(r => r.block === "S5-00-bench-lat60" && r.idx === 2 && r.measured);
  const g20 = (d20 && d20.gate) || {};
  const delta = d20 ? (d20.net0 - 76.37) : null;
  const extra = [
    d5  ? `5ms: ${d5.net0 >= 0 ? "+" : "-"}$${Math.abs(d5.net0).toFixed(2)}` : null,
    d60 ? `60ms: ${d60.net0 >= 0 ? "+" : "-"}$${Math.abs(d60.net0).toFixed(2)}` : null
  ].filter(Boolean).join(" · ");
  const note = d20
    ? `בקרת DEFAULTS.json ב־20ms (${d20.net0 >= 0 ? "+" : "-"}$${Math.abs(d20.net0).toFixed(2)}) מול עוגן 40ms (+$76.37)` + (extra ? ` · ${extra}` : "")
    : "עוגן 40ms מאומת משלב 4 (44-c: +$76.37); יתעדכן אוטומטית ב־5/20/60ms מ־S5-00-bench";
  return `<tr class="defaults-row">
    <td><span class="def-badge">DEFAULTS</span></td>
    <td class="num" style="text-align:start">${d20 ? '<span class="src">71-b</span>' : "בסיס"}</td>
    <td><span class="val-default">בקרה ראשית (DEFAULTS.json · $50 · EP 0.8 · Tox off)</span></td>
    <td class="num ${d20 ? cls(d20.net0) : "c-na"}">${d20 ? money(d20.net0) : "—"}</td>
    <td class="num g">${money(76.37)}</td>
    <td class="num ${delta != null ? cls(delta) : "c-na"}">${delta != null ? money(delta) : "—"}</td>
    <td class="num ${d20 ? ddClass(g20.maxdd) : "c-bad"}"><bdi dir="ltr">${d20 && g20.maxdd != null ? g20.maxdd.toFixed(0) + "%" : "38%"}</bdi></td>
    <td class="num ${d20 ? cls(d20.dayCiLo) : "c-na"}">${d20 ? money4(d20.dayCiLo) : "—"}</td>
    <td class="num ${d20 ? retClass(g20.retention) : "c-na"}">${d20 ? pp(g20.retention) : "—"}</td>
    <td class="num ${d20 ? nbrClass(g20.neighbors) : "c-na"}">${d20 ? esc(g20.neighbors || "—") : "—"}</td>
    <td>${d20 ? verdictPill(g20.verdict) : '<span class="pill n">בקרה</span>'}</td>
    <td><span class="pill n">בקרה</span></td>
    <td class="why">${esc(note)}</td></tr>`;
}

function rowHTML(r){
  const g = r.gate || {}, dd = g.maxdd == null ? 0 : Math.min(g.maxdd, 100);
  const chips = Object.entries(r.params || {}).map(([k,v]) => '<span class="val-mod" title="' + esc(k) + '">' + esc(k) + ' ' + esc(v) + '</span>').join(" ");
  const delta40 = (r.measured && r.net0 != null && r.base40Net != null) ? (r.net0 - r.base40Net) : null;
  const why = rowFailReason(r);
  const freezeBadge = !r.measured ? `<span class="pill n">ממתין</span>`
    : r.family === "bench" ? `<span class="pill n">בקרה</span>`
    : r.freezeState === "pass" ? `<span class="pill pass">כן</span>`
    : r.freezeState === "on_track" ? `<span class="pill warn">במסלול</span>`
    : `<span class="pill fail">לא</span>`;
  return `<tr tabindex="0" data-row="${ROWS.indexOf(r)}">
    <td class="cg-id"><span class="src">${esc(bcode(r))}</span></td>
    <td class="cg-id"><span class="src">${esc(ccode(r))}</span></td>
    <td class="cg-id">${chips}</td>
    <td class="num cg-perf ${cls(r.net0)}">${r.measured?money(r.net0):"—"}</td>
    <td class="num cg-perf ${cls(r.base40Net)}">${r.base40Net==null?"—":money(r.base40Net)}</td>
    <td class="num cg-perf ${cls(delta40)}">${delta40==null?"—":money(delta40)}</td>
    <td class="num cg-perf"><span class="${ddClass(g.maxdd)}">${r.measured?pp(g.maxdd):"—"}</span>${r.measured?`<span class="mini"><span style="width:${dd}%;background:${(g.maxdd||0)>25?'#ef6a6a':'#56d364'}"></span></span>`:""}</td>
    <td class="num cg-gate ${cls(r.dayCiLo)}">${r.measured?money4(r.dayCiLo):"—"}</td>
    <td class="num cg-gate"><span class="${retClass(g.retention)}">${r.measured?pp(g.retention):"—"}</span></td>
    <td class="num cg-gate ${nbrClass(g.neighbors)}">${r.measured?esc(g.neighbors||"—"):"—"}</td>
    <td class="cg-verdict">${verdictPill(r.measured?(g.verdict||"n/a"):null)}</td>
    <td class="cg-verdict">${freezeBadge}</td>
    <td class="why cg-verdict">${esc(why)}</td></tr>`;
}

let stateFilter = ELIG_COUNT > 0 ? "eligible" : (M.scored > 0 ? "measured" : "");
let lastFilteredRows = ROWS;
function okState(r){
  if(stateFilter === "measured") return r.measured;
  if(stateFilter === "pending") return !r.measured;
  if(stateFilter === "eligible") return eligOf(r);
  return true;
}
function render(){
  const b = bf.value, a = af.value, f = ff.value;
  const rows = ROWS.filter(r => (!b || r.block===b) && (!a || r.arm===a) && (!f || r.family===f) && okState(r));
  tblBody.innerHTML = defaultsRowHTML() + (rows.length ? rows.map(rowHTML).join("") : '<tr><td colspan="13" class="gates-empty">אין הגדרות התואמות לסינון הנוכחי.</td></tr>');
  document.getElementById("count").textContent = rows.length + " מתוך " + ROWS.length + " הגדרות";
  lastFilteredRows = rows;
  if(window.__renderGates) window.__renderGates(rows);
}
bf.onchange = af.onchange = ff.onchange = render;

document.getElementById("resFilters").innerHTML = [["eligible","הגדרות שאושרו"],["","הכול"],["measured","נמדדו"],["pending","ממתינות"]]
  .map(([v,t])=>{
    const cnt = v==="eligible" ? ROWS.filter(eligOf).length : v==="" ? ROWS.length : v==="measured" ? ROWS.filter(r=>r.measured).length : ROWS.filter(r=>!r.measured).length;
    const act = v === stateFilter;
    return `<button type="button" class="f-btn${act?" active":""}" aria-pressed="${act}" data-v="${v}">${t} <span class="f-count">(${cnt})</span></button>`;
  }).join("");
document.getElementById("resFilters").addEventListener("click", e=>{
  const btn = e.target.closest(".f-btn"); if(!btn) return;
  document.querySelectorAll("#resFilters .f-btn").forEach(x=>{x.classList.remove("active");x.setAttribute("aria-pressed","false");});
  btn.classList.add("active"); btn.setAttribute("aria-pressed","true"); stateFilter = btn.getAttribute("data-v"); render();
});
render();

document.getElementById("verdictStrip").innerHTML = [
  {c:"ok", k:"עוברות 9 שערים", v:ELIG_COUNT, s:M.status === "READ COMPLETE" ? "ויתור מפעיל (2026-12-15): 65-b + 46-b הוקפאו לשלב 6 (+ 44-c)" : "החלטת הקפאה לשלב 6 תתקבל אחרי קריאת התוצאות"},
  {c:"warn", k:"ממתינות למדידה", v:M.planned - M.scored, s:"15 בלוקים (כולל 3 בלוקי בקרה Benchmark)"},
  {c:"info", k:"חלונות בתולים לשלב 6", v:frac(M.virginReady ?? 0, 300), s:`${M.virginDates ?? 0}/12 ימי UTC מוכנים · חסרים ${Math.max(0, 300 - (M.virginReady ?? 0))} חלונות`},
  {c:"info", k:"מוביל Ireland 20ms", v:M.best20==null?"—":money(M.best20), s:M.best20Id ? `<bdi dir="ltr">${esc(M.best20Id)}</bdi>` : "יחושב לאחר ריצת 20ms"}
].map(o=>`<div class="vcard ${o.c}"><div class="vk"><span>${o.k}</span></div><div class="vv">${o.v}</div><div class="vs">${o.s}</div></div>`).join("");

/* ---- 04 analysis ---- */
document.getElementById("armCards").innerHTML = ["lat5","lat20","lat60"].map(a=>{
  const armRows = ROWS.filter(r=>r.arm===a);
  const kellyRows = armRows.filter(r=>r.family!=="bench" && !(r.grid==="02c" && r.idx===3));
  const st = (M.armStat||{})[a] || {measured:0, approved:0, eligible:0, onTrack:0};
  const blocks = [...new Set(armRows.map(r=>r.block))];
  const done = blocks.filter(b => (M.blocksInfo||[]).find(x=>x.block===b&&x.run)).length;
  const ciPos = kellyRows.filter(r=>r.measured && r.dayCiLo!=null && r.dayCiLo>0).length;
  const bigNum = st.approved;
  const bigLbl = `APPROVED מתוך ${st.measured || armRows.length}`;
  return `<div class="card ${a==="lat20"?"trackB":a==="lat5"?"trackR":"trackA"}">
    <h3><bdi dir="ltr">${ARM[a]}</bdi></h3>
    <div class="big">${bigNum} <span style="font-size:13px;color:var(--dim);font-weight:400">${bigLbl}</span></div>
    <div class="small">${done} מתוך ${blocks.length} בלוקים · <bdi dir="ltr">DayCI95_Lo &gt; $0</bdi>: <b>${ciPos}/13</b> Kelly</div>
    <div class="small" style="margin-top:8px">${{
      lat5:"שרת AWS לונדון (eu-west-2 / euw2-az1) לאחר אישור KYC/KYB. מראה את הגבול המהיר ביותר וכמה דולרים שווה הגישה ללונדון.",
      lat20:"שרת AWS אירלנד (eu-west-1) לפי מדידת ה־smoke test (11.7ms WS · 22.2ms REST). נקודת הבדיקה הראשית שפתוחה לנו כבר היום.",
      lat60:"גבול עליון של לחץ רשת (עומס חריג או דיליי ביתי גבוה p95). בודק שהרווח לא מתרסק מיד מעל עוגן 40ms."
    }[a]}</div></div>`;
}).join("");

const tipEl = document.getElementById("tip");
function bindTip(el, html){
  if(!tipEl) return;
  el.style.cursor = "pointer";
  el.addEventListener("mouseenter", ()=>{ tipEl.innerHTML = html; tipEl.classList.add("on"); });
  el.addEventListener("mousemove", e=>{
    tipEl.style.left = Math.min(e.clientX + 14, window.innerWidth - 320) + "px";
    tipEl.style.top = (e.clientY + 14) + "px";
  });
  el.addEventListener("mouseleave", ()=>tipEl.classList.remove("on"));
}

/* 1. Latency curve chart (5 -> 20 -> 40 -> 60ms) — TradingView template with dual Y-axis & crosshair */
document.getElementById("latTag").textContent = M.scored === 0 ? "ממתין לנתונים" : (M.scored + " מדידות");
(function chartLatCurve(){
  const box = document.getElementById("chartLatCurve");
  if(!box) return;
  if(M.scored === 0){
    box.innerHTML = '<p class="small" style="padding:18px 8px">גרף עקומות הדיליי (<bdi dir="ltr">5ms → 20ms → 40ms → 60ms</bdi>) יתמלא אוטומטית עם סיום הבלוקים.</p>';
    return;
  }
  const lat20Rows = ROWS.filter(r => r.arm === "lat20" && !(r.grid === "02c" && r.idx === 3));
  const series = lat20Rows.map(r => {
    const an = r.armsNet || {"5":null, "20":r.measured?r.net0:null, "40":r.base40Net, "60":null};
    const pts = [["5",0],["20",1],["40",2],["60",3]]
      .filter(([k]) => an[k] != null)
      .map(([k, xi]) => ({k, xi, v: an[k]}));
    return {r, an, pts, color: r.family==="cap100" ? "#26a69a" : r.family==="tox300" ? "#2962ff" : "#f7931a", dash: r.family==="bench"};
  }).filter(s => s.pts.length >= 2);
  if(!series.length){
    box.innerHTML = '<p class="small" style="padding:18px 8px">ממתין לשתי רמות דיליי לפחות.</p>';
    return;
  }
  const allV = [0]; series.forEach(s => s.pts.forEach(p => allV.push(p.v)));
  const ySc = window.tvNiceTicks(Math.min(...allV), Math.max(...allV), 5, { padFrac: 0.06, clampMin: Math.min(...allV) >= 0 ? 0 : undefined });
  const lo = ySc.lo, hi = ySc.hi;
  const W = 580, H = 340, pL = 56, pR = 64, pT = 16, pB = 38, pw = W - pL - pR, ph = H - pT - pB;
  const X = xi => pL + pw * xi / 3;
  const Y = v => pT + ph * (1 - (v - lo) / ((hi - lo) || 1));
  const lead = series.reduce((a, b) => (b.pts[b.pts.length - 1].v > a.pts[a.pts.length - 1].v ? b : a), series[0]);
  const leadStartV = lead.pts[0].v, leadEndV = lead.pts[lead.pts.length - 1].v;

  let svg = `<div class="tv-chart-wrap"><svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="עקומת דיליי 5 עד 60ms">`;
  svg += `<rect x="${pL}" y="${pT}" width="${pw}" height="${ph}" fill="#0b0f17"/>`;
  ySc.ticks.forEach(v => {
    const y = Y(v), isZero = Math.abs(v) < 1e-9;
    svg += `<line x1="${pL}" x2="${W-pR}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" stroke="${isZero?"#334155":"#182234"}"${isZero?' stroke-dasharray="4 3"':""}/>`;
    const lbl = window.tvFmtAxisDollar(v, ySc.step);
    if(Math.abs(y - Y(leadEndV)) >= 13){
      svg += `<text x="${W-pR+7}" y="${(y+3.5).toFixed(1)}" text-anchor="start" font-size="9.5" fill="#8fa0b6" font-family="var(--mono)">${lbl}</text>`;
    }
    if(Math.abs(y - Y(leadStartV)) >= 13){
      svg += `<text x="${pL-7}" y="${(y+3.5).toFixed(1)}" text-anchor="end" font-size="9.5" fill="#64748b" font-family="var(--mono)">${lbl}</text>`;
    }
  });
  [["5ms",0],["20ms",1],["40ms",2],["60ms",3]].forEach(([lbl, xi]) => {
    const x = X(xi);
    svg += `<line x1="${x.toFixed(1)}" x2="${x.toFixed(1)}" y1="${pT}" y2="${pT+ph}" stroke="#151e2e"/>`;
    svg += `<text x="${x.toFixed(1)}" y="${pT+ph+15}" text-anchor="middle" font-size="10" fill="#94a3b8" font-family="var(--mono)">${lbl}</text>`;
  });
  svg += `<line x1="${pL}" x2="${pL}" y1="${pT}" y2="${pT+ph}" stroke="#253348"/>`;
  svg += `<line x1="${W-pR}" x2="${W-pR}" y1="${pT}" y2="${pT+ph}" stroke="#253348"/>`;
  svg += `<line x1="${pL}" x2="${W-pR}" y1="${pT+ph}" y2="${pT+ph}" stroke="#253348"/>`;
  svg += `<text x="${(pL+W-pR)/2}" y="${H-3}" text-anchor="middle" font-size="9" fill="#64748b">דיליי (ms) · לונדון ← אירלנד ← ברירת מחדל ← לחץ</text>`;

  const topTwo = series.slice().sort((a, b) => b.pts[b.pts.length - 1].v - a.pts[a.pts.length - 1].v).slice(0, 2);
  const topSet = new Set(topTwo.map(s => s.r.sourceId));
  series.forEach((s, idx) => {
    const d = s.pts.map((p, k) => `${k===0?"M":"L"}${X(p.xi).toFixed(1)},${Y(p.v).toFixed(1)}`).join(" ");
    const isTop = topSet.has(s.r.sourceId);
    svg += `<g class="lc-s" data-i="${idx}">`;
    svg += `<path d="${d}" fill="none" stroke="${s.color}" stroke-width="${isTop ? 2.2 : (s.dash ? 1.55 : 1.5)}" opacity="${isTop ? 1 : 0.72}"${s.dash?' stroke-dasharray="5 3"':""}/>`;
    s.pts.forEach(p => {
      svg += `<circle cx="${X(p.xi).toFixed(1)}" cy="${Y(p.v).toFixed(1)}" r="${isTop ? 3.8 : 3.0}" fill="${s.color}" stroke="#0b0f17" stroke-width="1.1"/>`;
    });
    if(isTop){
      const lp = s.pts[s.pts.length - 1];
      svg += `<text x="${(X(lp.xi) - 7).toFixed(1)}" y="${(Y(lp.v) - 7).toFixed(1)}" text-anchor="end" font-size="9.5" font-weight="700" fill="${s.color}" font-family="var(--mono)">${esc(s.r.sourceId.split(" ")[0])}</text>`;
    }
    svg += `</g>`;
  });
  // Left Start pill + Right End pill for leading curve
  svg += `<rect x="2" y="${(Y(leadStartV)-9).toFixed(1)}" width="${pL-5}" height="18" rx="3" fill="${lead.color}" pointer-events="none"/>`;
  svg += `<text x="${pL-7}" y="${(Y(leadStartV)+3.5).toFixed(1)}" text-anchor="end" font-size="9.5" font-weight="700" fill="#081018" font-family="var(--mono)" pointer-events="none">${window.tvFmtAxisDollar(leadStartV, ySc.step)}</text>`;
  svg += `<rect x="${W-pR+2}" y="${(Y(leadEndV)-9).toFixed(1)}" width="${pR-5}" height="18" rx="3" fill="${lead.color}" pointer-events="none"/>`;
  svg += `<text x="${W-pR+6}" y="${(Y(leadEndV)+3.5).toFixed(1)}" text-anchor="start" font-size="9.5" font-weight="700" fill="#081018" font-family="var(--mono)" pointer-events="none">${window.tvFmtAxisDollar(leadEndV, ySc.step)}</text>`;
  svg += `</svg></div>`;
  box.innerHTML = svg;
  window.tvAttachCrosshair(box.querySelector("svg"), {
    W, H, pL, pR, pT, pB, yMin: lo, yMax: hi,
    xCats: ["5ms (London)", "20ms (Ireland)", "40ms (Default)", "60ms (Stress)"],
    fmtY: v => window.tvFmtAxisDollar(v, ySc.step)
  });
  box.querySelectorAll(".lc-s").forEach(el => {
    const s = series[+el.getAttribute("data-i")];
    const an = s.an;
    bindTip(el, `<b>${esc(s.r.sourceId)}</b> (${esc(FAM[s.r.family])})<br>` +
      `5ms: ${an["5"]==null?"ממתין":money(an["5"])} · 20ms: ${an["20"]==null?"ממתין":money(an["20"])}<br>` +
      `40ms: ${an["40"]==null?"—":money(an["40"])} · 60ms: ${an["60"]==null?"ממתין":money(an["60"])}`);
  });
})();

/* 2. Risk scatter at Ireland delay 20ms (DayCI95_Lo vs MaxDD) — TradingView template with right Y-axis & crosshair */
const lat20Measured = ROWS.filter(r => r.arm === "lat20" && r.measured);
document.getElementById("riskTag").textContent = lat20Measured.length === 0 ? "ממתין ל־20ms" : (lat20Measured.length + " שורות");
(function chartRiskScatter(){
  const box = document.getElementById("chartRiskScatter");
  if(!box) return;
  const pts = lat20Measured.filter(r => r.dayCiLo != null && (r.gate || {}).maxdd != null);
  if(!pts.length){
    box.innerHTML = '<p class="small" style="padding:18px 8px">מפת <bdi dir="ltr">DayCI95_Lo</bdi> מול <bdi dir="ltr">MaxDD</bdi> ב־<bdi dir="ltr">20ms</bdi> תתמלא לאחר ריצת שלב 5A.</p>';
    return;
  }
  const W = 580, H = 340, pL = 18, pR = 66, pT = 16, pB = 38, pw = W - pL - pR, ph = H - pT - pB;
  const maxX = Math.max(26, ...pts.map(r => r.gate.maxdd + 2));
  const yVals = [0, 0.05, ...pts.map(r => r.dayCiLo)];
  const rSc = window.tvNiceTicks(Math.min(...yVals), Math.max(...yVals), 5, { padFrac: 0.06, steps: [1, 2, 2.5, 5, 10] });
  const loY = rSc.lo, hiY = rSc.hi;
  const X = dd => pL + pw * (dd / maxX);
  const Y = ci => pT + ph * (1 - (ci - loY) / ((hiY - loY) || 1));
  const fmtCi = v => (v < -1e-9 ? "−$" : (v > 1e-9 ? "+$" : "$")) + Math.abs(v).toFixed(2);
  let svg = `<div class="tv-chart-wrap"><svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="DayCI95_Lo מול MaxDD ב-20ms">`;
  svg += `<rect x="${pL}" y="${pT}" width="${pw}" height="${ph}" fill="#0b0f17"/>`;
  const x25 = X(25), y0 = Y(0);
  if(y0 > pT){
    svg += `<rect x="${pL}" y="${pT}" width="${Math.max(0, x25 - pL).toFixed(1)}" height="${Math.max(0, y0 - pT).toFixed(1)}" fill="#26a69a" opacity="0.08"/>`;
  }
  rSc.ticks.forEach(v => {
    const y = Y(v), isZero = Math.abs(v) < 1e-9;
    svg += `<line x1="${pL}" x2="${W-pR}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" stroke="${isZero?"#26a69a":"#182234"}"${isZero?' stroke-width="1.2" stroke-dasharray="4 3" opacity="0.8"':""}/>`;
    svg += `<text x="${W-pR+7}" y="${(y+3.5).toFixed(1)}" text-anchor="start" font-size="9.5" fill="${isZero?"#26a69a":"#8fa0b6"}" font-family="var(--mono)">${fmtCi(v)}</text>`;
  });
  [0, 5, 10, 15, 20, 25].forEach(dd => {
    const x = X(dd);
    svg += `<line x1="${x.toFixed(1)}" x2="${x.toFixed(1)}" y1="${pT}" y2="${pT+ph}" stroke="${dd===25?"#ef5350":"#151e2e"}"${dd===25?' stroke-width="1.2" stroke-dasharray="4 3" opacity="0.85"':""}/>`;
    svg += `<text x="${x.toFixed(1)}" y="${pT+ph+15}" text-anchor="middle" font-size="9.5" fill="${dd===25?"#ef5350":"#94a3b8"}" font-family="var(--mono)">${dd}%</text>`;
  });
  svg += `<line x1="${W-pR}" x2="${W-pR}" y1="${pT}" y2="${pT+ph}" stroke="#253348"/>`;
  svg += `<line x1="${pL}" x2="${W-pR}" y1="${pT+ph}" y2="${pT+ph}" stroke="#253348"/>`;
  svg += `<text x="${(pL+W-pR)/2}" y="${H-3}" text-anchor="middle" font-size="9" fill="#64748b">MaxDD % (20ms · סף חוסם 25%)</text>`;
  const rLbls = pts.map((r, idx) => ({
    idx, cx: X(r.gate.maxdd), cy: Y(r.dayCiLo), y: Y(r.dayCiLo) + 3,
    txt: (r.grid === "02c" && r.idx === 3) ? "" : ccode(r)
  }));
  const placed = rLbls.filter(l => l.txt).sort((a, b) => a.y - b.y);
  for(let i = 1; i < placed.length; i++){
    for(let j = i - 1; j >= 0; j--){
      if(Math.abs(placed[i].cx - placed[j].cx) < 42 && placed[i].y - placed[j].y < 11){
        placed[i].y = placed[j].y + 11;
      }
    }
  }
  const rLblMap = {}; rLbls.forEach(l => { rLblMap[l.idx] = l; });
  pts.forEach((r, idx) => {
    const cx = X(r.gate.maxdd), cy = Y(r.dayCiLo), lp = rLblMap[idx];
    const col = r.family === "bench" ? "#2962ff"
      : (r.gate.verdict !== "APPROVED") ? "#ef5350"
      : (r.dayCiLo > 0 && (r.base40DayCiLo == null || r.base40DayCiLo > 0)) ? "#26a69a"
      : "#f7931a";
    svg += `<g class="rs-pt" data-i="${idx}">`;
    svg += `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="5" fill="${col}" stroke="#0b0f17" stroke-width="1.3" opacity="0.94"/>`;
    if(lp.txt){
      const label = (r.grid === "01c" && r.idx === 2) ? "74-b / 75-c" : lp.txt;
      svg += `<text x="${(cx+8).toFixed(1)}" y="${lp.y.toFixed(1)}" font-size="8.5" fill="#cbd5e1" font-family="var(--mono)">${esc(label)}</text>`;
    }
    svg += `</g>`;
  });
  svg += `</svg></div>`;
  box.innerHTML = svg;
  window.tvAttachCrosshair(box.querySelector("svg"), {
    W, H, pL, pR, pT, pB, xMin: 0, xMax: maxX, yMin: loY, yMax: hiY,
    fmtX: v => v.toFixed(1) + "%", fmtY: fmtCi
  });
  box.querySelectorAll(".rs-pt").forEach(el => {
    const r = pts[+el.getAttribute("data-i")];
    bindTip(el, `<b>${esc(ccode(r))} · ${esc(r.sourceId)}</b><br>` +
      `Net 20ms: ${money(r.net0)} (40ms: ${money(r.base40Net)})<br>` +
      `MaxDD: ${pp(r.gate.maxdd)} · ימי UTC חיוביים: ${r.posDays ?? "—"}/11<br>` +
      `DayCI95_Lo 20ms: ${money4(r.dayCiLo)} (40ms: ${money4(r.base40DayCiLo)}) · ${esc(r.gate.verdict)}`);
  });
})();

/* ---- 05 record ---- */
const rec = M.record || {};
const rowsRec = [
  ["קומיט הבנייה", rec.head],
  ["שינוי ה־Rust האחרון", rec.lastRust],
  ["חתימת SHA-256 של הקובץ הבינארי", (M.binary||{}).hash],
  ["זמן הקובץ הבינארי", (M.binary||{}).time],
  ["חתימת קובץ המאגר (903w)", rec.poolSha],
  ["חתימת המאגר הקפואה", rec.poolShaPinned],
  ["חתימת קובץ התכנית (PLAN.md)", rec.planSha || "טרם ננעל — ממתין לאישור"],
  ["שורות במאגר שלב 5", rec.poolRows],
  ["חלונות במניפסט data/pristine", rec.manifest],
  ["חלונות בתולים שמורים לשלב 6", M.virginReady != null ? `${M.virginReady} (${M.virginDates} ימי UTC)` : "—"],
  ["תיקיית הריצה", rec.runDir],
];
const srcBadge = s => s==="recorded" ? `<span class="pill warn">נרשם בקריאה</span>` : `<span class="pill n">נמדד בבנייה</span>`;
document.querySelector("#recTbl tbody").innerHTML = rowsRec.map(([k,v]) =>
  `<tr><td>${esc(k)}</td><td class="src" style="word-break:break-all">${esc(v==null?"—":v)}</td><td>${srcBadge(M.source==="archive"?"recorded":"measured")}</td></tr>`).join("");
document.getElementById("poolSrc").textContent = "מקור: הערכים נמדדו בזמן הבנייה מהקובץ המקומי.";

document.querySelector("#chkTbl tbody").innerHTML = M.checklist.map(c => {
  const [txt, cl] = c.ok===true ? ["עבר","badge-ok"] : c.ok===false ? ["נכשל","badge-no"] : ["ממתין","badge-wait"];
  return `<tr><td>${esc(c.n)}</td><td>${esc(c.item)}</td><td><span class="${cl}">${txt}</span></td><td class="muted">${esc(c.detail)}</td><td>${srcBadge(c.src)}</td></tr>`;
}).join("");

const poolRows = Object.entries(M.pool || {});
const poolMax = Math.max(1, ...poolRows.map(([,n])=>n));
document.querySelector("#poolTbl tbody").innerHTML =
  poolRows.map(([d,n]) => `<tr><td class="src">${esc(d)}</td><td class="num">${n}</td><td class="num">${(n/M.windows*100).toFixed(1)}%<span class="poolbar"><span style="width:${(n/poolMax*100).toFixed(1)}%"></span></span></td></tr>`).join("") +
  `<tr><td><b>סך הכול</b></td><td class="num"><b>${poolRows.reduce((a,[,n])=>a+n,0)}</b></td><td class="num">100%</td></tr>`;

/* ---- row detail modal ---- */
(function rowModal(){
  const modal = document.getElementById("modal"), sheet = document.getElementById("sheet");
  if(!modal || !sheet) return;
  let opener = null;
  const kv = items => '<div class="kv">' + items.map(([k,v]) => '<div><div class="k">' + esc(k) + '</div><div class="v">' + v + '</div></div>').join("") + '</div>';
  const grid = p => '<div class="paramgrid">' + Object.entries(p).sort((a,b) => a[0].localeCompare(b[0])).map(([k,v]) => '<span><b>' + esc(k) + '</b> ' + esc(v) + '</span>').join("") + '</div>';
  function show(op){ if(!modal.classList.contains("on")){ opener = op || document.activeElement; const mw = document.getElementById("main"); if(mw) mw.inert = true; } modal.classList.add("on"); const c = sheet.querySelector(".close"); if(c){ c.onclick = closeModal; c.focus(); } }
  function closeModal(){ modal.classList.remove("on"); const mw = document.getElementById("main"); if(mw) mw.inert = false; const t = opener; opener = null; if(t && t.isConnected && typeof t.focus === "function") t.focus(); }
  modal.addEventListener("click", e => { if(e.target === modal) closeModal(); });
  document.addEventListener("keydown", e => {
    if(e.key === "Escape" && modal.classList.contains("on")) closeModal();
  });
  document.addEventListener("click", e => { const tr = e.target.closest("tr[data-row]"); if(tr) openRow(ROWS[+tr.dataset.row], tr); });
  document.addEventListener("keydown", e => { if(e.key !== "Enter" && e.key !== " ") return; const tr = e.target.closest && e.target.closest("tr[data-row]"); if(tr){ e.preventDefault(); openRow(ROWS[+tr.dataset.row], tr); } });
  window.__rowModalShow = show; window.__rowModalKv = kv; window.__rowModalGrid = grid;
})();

function openRow(r, op){
  if(!r) return;
  const g = r.gate || {};
  const sheet = document.getElementById("sheet");
  const items = [
    ["Block", `<bdi dir="ltr">${esc(bcode(r))}</bdi>`],
    ["Config", `<bdi dir="ltr">${esc(ccode(r))}</bdi>`],
    ["רמת דיליי", `<bdi dir="ltr">${esc(ARM[r.arm] || r.arm)}</bdi>`],
    ["משפחה", esc(FAM[r.family] || r.family)],
    ["מקור שלב 4/3", `<bdi dir="ltr">${esc(r.sourceId || "—")}</bdi>`],
    ["סטטוס", r.measured ? "נמדד" : "ממתין לריצה"],
    ["עוגן 40ms (שלב 4)", r.base40Net == null ? "—" : money(r.base40Net)],
    ["MaxDD ב־40ms", r.base40DD == null ? "—" : pp(r.base40DD)],
    ["Net 0% (שלב 5)", r.measured ? money(r.net0) : "—"],
    ["DayCI95_Lo (שלב 5)", r.measured ? money4(r.dayCiLo) : "—"],
    ["DayCI95_Lo ב־40ms", r.base40DayCiLo == null ? "—" : money4(r.base40DayCiLo)],
    ["ימי UTC חיוביים", r.measured && r.posDays != null ? `<bdi dir="ltr">${r.posDays}/11</bdi>` : "—"],
    ["MaxDD (שלב 5)", r.measured ? pp(g.maxdd) : "—"],
    ["שימור כרונולוגי", r.measured ? pp(g.retention) : "—"],
    ["שכנים (Nbr)", r.measured ? esc(g.neighbors || "—") : "—"],
  ];
  sheet.innerHTML = '<button type="button" class="close">✕ סגירה</button>' +
    '<h3 id="modalTitle"><span class="mono">' + esc(ccode(r)) + '</span> · <span class="mono">' + esc(bcode(r)) + '</span></h3>' +
    '<div class="small"><bdi dir="ltr">' + esc(ARM[r.arm] || "") + '</bdi> · מקור <bdi dir="ltr">' + esc(r.sourceId || "—") + '</bdi></div>' +
    window.__rowModalKv(items) + window.__rowModalGrid(r.params || {}) +
    '<p class="small" style="margin-top:10px">' + esc(r.note || "פרמטרי הריצה המתוכננים לשלב 5.") + '</p>';
  window.__rowModalShow(op);
}

/* ---- pass conditions matrix (section 03, table 2) ---- */
(function gatesMatrix(){
  var headEl = document.getElementById("gatesHead");
  var bodyEl = document.getElementById("gatesBody");
  var countEl = document.getElementById("gatesCount");
  if(!headEl || !bodyEl) return;
  function nbrNum(r){ var n = parseFloat(((r.gate || {}).neighbors)); return isNaN(n) ? null : n; }
  var ACTIVE_GATES = ["MIN_SAMPLE_N","LOG_SYNC_N","IS_NET_0_USD","OOS_NET_0_USD","NET_0_USD","DAY_CI95_LO_USD_W","CHRON_RET_PCT","MAX_DD_PCT","NBR_PCT"];
  function gatePass(r, id){
    if(!r.measured) return null;
    var g = r.gate || {};
    var st = null;
    if(id === "MIN_SAMPLE_N"){ var w = winCount(r); st = w == null ? null : w >= 400; }
    else if(id === "LOG_SYNC_N") st = logSyncPass(r);
    else if(id === "IS_NET_0_USD") st = g.is == null ? null : g.is > 0;
    else if(id === "OOS_NET_0_USD") st = g.oos == null ? null : g.oos > 0;
    else if(id === "NET_0_USD") st = (r.net0 == null) ? null : (r.net0 <= 0 || r.envNetOk === false ? false : r.envNetOk === true ? true : null);
    else if(id === "DAY_CI95_LO_USD_W"){
      var ci20 = r.ie20DayCiLo != null ? r.ie20DayCiLo : (r.arm === "lat20" ? r.dayCiLo : null);
      if(ci20 != null && ci20 <= 0) st = false;
      else if(r.base40DayCiLo != null && r.base40DayCiLo <= 0) st = false;
      else if(ci20 != null && r.base40DayCiLo != null) st = (ci20 > 0 && r.base40DayCiLo > 0);
      else st = null;
    }
    else if(id === "CHRON_RET_PCT") st = g.retention == null ? (g.verdict === "NEEDS-OOS" ? false : null) : g.retention >= 50;
    else if(id === "MAX_DD_PCT"){ if(g.is != null && g.is > 0) st = g.maxdd == null ? null : g.maxdd <= 25; }
    else if(id === "NBR_PCT") st = nbrNum(r) == null ? null : nbrNum(r) >= 60;
    return st;
  }
  function gateVal(r, id){
    var g = r.gate || {};
    if(!r.measured) return "—";
    switch(id){
      case "MIN_SAMPLE_N": { var w = winCount(r); return w == null ? "—" : '<bdi dir="ltr">' + w + 'w</bdi>'; }
      case "LOG_SYNC_N": { var s = logSyncOf(r); return s == null ? "—" : '<bdi dir="ltr">' + s.n + 'w · Δ$' + s.diff.toFixed(2) + '</bdi>'; }
      case "IS_NET_0_USD": return g.is == null ? "—" : money(g.is);
      case "OOS_NET_0_USD": return g.oos == null ? "—" : money(g.oos);
      case "NET_0_USD": return r.net0 == null ? "—" : money(r.net0);
      case "DAY_CI95_LO_USD_W": return r.dayCiLo == null ? "—" : money4(r.dayCiLo);
      case "CHRON_RET_PCT": return pp(g.retention);
      case "MAX_DD_PCT": return pp(g.maxdd);
      case "NBR_PCT": return esc(g.neighbors || "—");
    }
    return "—";
  }
  var gates = [
    {id:"MIN_SAMPLE_N", sub:"חלונות שלמים ≥ 400 (300 שניות לחלון)"},
    {id:"LOG_SYNC_N", sub:"903 חלונות שלמים ותאימות לוגים ≤ $0.005 (5–60ms)"},
    {id:"IS_NET_0_USD", sub:"חציון רווח 70% פנימי (200 פיצולים) > $0 ב־20ms"},
    {id:"OOS_NET_0_USD", sub:"חציון רווח 30% חיצוני (200 פיצולים) > $0 ב־20ms"},
    {id:"NET_0_USD", sub:"סך רווח 0% חיובי בכל רמות הדיליי (5/20/40/60ms)"},
    {id:"DAY_CI95_LO_USD_W", sub:"גבול תחתון 95% יומי > $0/w ב־20ms וב־40ms"},
    {id:"CHRON_RET_PCT", sub:"שימור כרונולוגי (30% אחרונים / 70% ראשונים) ≥ 50%"},
    {id:"MAX_DD_PCT", sub:"ירידה מקסימלית ≤ 25% (20/40/60ms) | IS > $0"},
    {id:"NBR_PCT", sub:"שכנים צמודים עוברים ≥ 60% | בהינתן ≥ 1 שכן"}
  ];
  function renderGates(cols){
    cols = cols || ROWS;
    if(countEl) countEl.textContent = cols.length + " מתוך " + ROWS.length + " עמודות";
    if(!cols.length){
      headEl.innerHTML = "<tr><th>תנאי מעבר</th></tr>";
      bodyEl.innerHTML = '<tr><td class="gates-empty">אין הגדרות התואמות לסינון הנוכחי.</td></tr>';
      return;
    }
    headEl.innerHTML = "<tr><th>תנאי מעבר</th>" + cols.map(function(r){ return "<th>" + esc(ccode(r)) + "</th>"; }).join("") + "</tr>";
    var SHORT_GATE = {
      MIN_SAMPLE_N: "מדגם", LOG_SYNC_N: "סנכרון", IS_NET_0_USD: "IS",
      OOS_NET_0_USD: "OOS", NET_0_USD: "Net 5–60ms", DAY_CI95_LO_USD_W: "DayCI95",
      CHRON_RET_PCT: "שימור", MAX_DD_PCT: "MaxDD", NBR_PCT: "שכנים"
    };
    var verdictRow = '<tr class="gates-verdict-row"><td class="gate-name">פסק דין<span class="g-sub">כל 9 התנאים יחד (AND)</span></td>' + cols.map(function(r){
      if(!r.measured) return '<td class="g-na">ממתין<span class="g-note">טרם רץ</span></td>';
      var states = ACTIVE_GATES.map(function(id){ return gatePass(r, id); });
      var passCnt = states.filter(function(s){ return s === true; }).length;
      if(r.family === "bench"){
        return '<td class="g-na">בקרה<span class="g-note"><bdi dir="ltr">' + passCnt + '/9</bdi> שערים</span></td>';
      }
      var ok = states.every(function(s){ return s === true; });
      var wait = !ok && states.indexOf(false) === -1;
      if(ok) return '<td class="g-pass">עובר<span class="g-note"><bdi dir="ltr">9/9</bdi> · כשיר להקפאה</span></td>';
      if(wait) return '<td class="g-na">ממתין<span class="g-note"><bdi dir="ltr">' + passCnt + '/9</bdi> נמדדו</span></td>';
      var firstFailIdx = states.indexOf(false);
      var failLbl = firstFailIdx >= 0 ? (SHORT_GATE[ACTIVE_GATES[firstFailIdx]] || ACTIVE_GATES[firstFailIdx]) : "";
      return '<td class="g-fail">לא עובר<span class="g-note"><bdi dir="ltr">' + passCnt + '/9</bdi>' + (failLbl ? ' · נפל ב־' + esc(failLbl) : '') + '</span></td>';
    }).join("") + "</tr>";
    bodyEl.innerHTML = verdictRow + gates.map(function(gt){
      return '<tr><td class="gate-name">' + gt.id + '<span class="g-sub">' + gt.sub + '</span></td>' + cols.map(function(r){
        var st = gatePass(r, gt.id);
        var txt = st === true ? "עובר" : st === false ? "לא עובר" : "ממתין";
        if(gt.id === "DAY_CI95_LO_USD_W" && st === false && r.arm !== "lat20" && r.dayCiLo != null && r.dayCiLo > 0){
          txt = "חיובי כאן · נכשל ב־20ms";
        }
        var cls = st === true ? "g-pass" : st === false ? "g-fail" : "g-na";
        return '<td class="' + cls + '">' + gateVal(r, gt.id) + '<span class="g-note">' + txt + '</span></td>';
      }).join("") + "</tr>";
    }).join("");
  }
  window.__renderGates = renderGates;
  renderGates(lastFilteredRows);
  var pc = document.getElementById("promCount5");
  if(pc) pc.textContent = String(ELIG_COUNT);
  var pt = document.getElementById("promTotal5");
  if(pt) pt.textContent = String(ROWS.length);
})();

/* ---- §04 account-value chart: TradingView style with Delay/Family/Benchmark filters ---- */
(function eqChart(){
  const S = ROWS.filter(r => r.eq && r.eq.length).map(r => {
    const srcShort = (r.sourceId || ccode(r)).split(" ")[0];
    const latLbl = r.arm === "lat5" ? "5ms" : r.arm === "lat20" ? "20ms" : "60ms";
    return {
      label: bcode(r) + " " + ccode(r),
      shortLabel: srcShort + " (" + latLbl + ")",
      verdict: (r.gate || {}).verdict || "n/a",
      block: bcode(r),
      grp: ARM[r.arm] || r.arm,
      delay: r.arm,
      family: r.family,
      isBench: r.family === "bench",
      elig: eligOf(r),
      b0: r.b0 || 0,
      eq: r.eq
    };
  });
  window.renderTVEquityChart({
    boxId: "eqChart5", countId: "eqCount5", shownId: "eqShown5",
    verdictId: "eqVerdict5", groupId: "eqGroup5", legendId: "eqLegend5",
    series: S, totalPlanned: ROWS.length, pool: M.pool,
    defaultColorMode: "grp",
    delayPills: [
      { v: "lat5", label: "5ms (לונדון)" },
      { v: "lat20", label: "20ms (אירלנד)" },
      { v: "lat60", label: "60ms (לחץ)" }
    ],
    familyPills: [
      { v: "cap100", label: "Cap $100" },
      { v: "tox300", label: "Cap $300" }
    ],
    eligFilterLabel: "כשירות להקפאה",
    emptyHtml: 'אין נתוני ערך חשבון עדיין — שלב <bdi dir="ltr">5</bdi> טרם רץ. עם סיום הריצה, כל סדרת חלונות תאומת מול <bdi dir="ltr">Net 0%</bdi> ותוצג כאן אוטומטית.'
  });
})();
