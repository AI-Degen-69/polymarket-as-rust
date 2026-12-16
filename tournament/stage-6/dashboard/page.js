
const DATA = __DATA__;
const M = DATA.meta, ROWS = DATA.rows;
const G = M.gates;

const BLOCKCANON = {
  "S6-01-cand-lat20": [86, "oos-ie20-cand"],
  "S6-00-bench-lat20": [87, "oos-ie20-bench"],
  "S6-01-cand-lat5": [88, "oos-lon5-cand"],
  "S6-00-bench-lat5": [89, "oos-lon5-bench"]
};
const bcodeOf = slug => { const m = BLOCKCANON[slug]; return m ? String(m[0]).padStart(2,"0") + "-" + m[1] : slug; };
const bcode = r => r.canonBlock || bcodeOf(r.block);
const ccode = r => r.cfgCanon || r.id;

const money = v => v==null ? "—" : `<bdi dir="ltr">${v<0?"−$":"+$"}${Math.abs(v).toFixed(2)}</bdi>`;
const money4 = v => v==null ? "—" : `<bdi dir="ltr">${v<0?"−$":"+$"}${Math.abs(v).toFixed(4)}/w</bdi>`;
const pp = v => v==null ? "—" : `<bdi dir="ltr">${v.toFixed(0)}%</bdi>`;
const bps = v => v==null ? "—" : `<bdi dir="ltr">${v>=0?"+":""}${v.toFixed(1)}</bdi>`;
const frac = (a,b) => `<bdi dir="ltr">${a}</bdi> מתוך <bdi dir="ltr">${b}</bdi>`;
const cls = v => v==null ? "" : v>0 ? "g" : v<0 ? "r" : "";
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const fmtTime = s => (s||"").replace("T"," ").replace("Z"," UTC");

const ARM = {lat20:"Ireland delay (20ms)", lat5:"London delay (5ms)"};
const ROLE = {primary:"ראשי — 65-b (Cap $300)", conservative:"שמרני — 46-b (Cap $100)", bench:"בקרה — 44-c (DEFAULTS)"};
const STATUS_HE = {
  "LOCKED — COLLECTING VIRGIN DATA": "נעול — אוסף חלונות בתולים",
  "READY TO RUN": "מאגר נעול — מוכן להרצה",
  "READ COMPLETE": "הקריאה הושלמה"
};
const statusHe = s => STATUS_HE[s] || String(s).replace(/^PARTIAL - (\d+) of (\d+) runs$/, "חלקי — $1 מתוך $2 הגדרות");

const OUTCOME_HE = {
  "PENDING": ["ממתין להרצה", "warn", "שלב 6 טרם רץ (אוסף חלונות בתולים או ממתין להפעלה)."],
  "PENDING_5MS": ["ממתין להשלמת 5ms", "warn", "זרוע 20ms נמדדה; ממתין להשלמת זרוע London 5ms."],
  "GO_BOTH_20MS": ["PASS (20ms) — 65-b + 46-b עוברים", "pass", "שני המועמדים עברו את כל 7 השערים ב־Ireland 20ms. נפתח שלב 7."],
  "GO_65B_20MS": ["PASS (20ms) — 65-b עובר", "pass", "65-b עבר את כל 7 השערים ב־Ireland 20ms. נפתח שלב 7 ל־65-b."],
  "GO_46B_20MS": ["PASS (20ms) — 46-b עובר", "pass", "46-b עבר את כל 7 השערים ב־Ireland 20ms. נפתח שלב 7 ל־46-b."],
  "CONDITIONAL_LONDON_5MS": ["GO מותנה ללונדון 5ms בלבד", "warn", "NO_GO ב־Ireland 20ms; לפחות מועמד אחד עבר ב־London 5ms (דורש KYC/KYB)."],
  "NO_GO": ["NO_GO — כשלון ב־20ms וב־5ms", "fail", "אף מועמד לא עבר את 7 השערים. אין מעבר לשלב 7 ואין פתיחת canary-live."]
};

function winCount(r){
  const g = r.gate || {};
  if(r.logN != null) return +r.logN;
  if(r.eq && r.eq.length) return r.eq.length;
  if(g.is_windows != null && g.oos_windows != null) return (+g.is_windows) + (+g.oos_windows);
  return M.poolFrozen && M.windows != null ? +M.windows : null;
}
function logSyncOf(r){
  if(!r.measured || r.net0 == null) return null;
  if(r.logN != null && r.logDiff != null) return {n: +r.logN, diff: +r.logDiff};
  if(!r.eq || !r.eq.length) return null;
  return {n: r.eq.length, diff: Math.abs(r.eq[r.eq.length - 1] - r.net0)};
}
function logSyncPass(r){
  const s = logSyncOf(r);
  if(!s || !M.poolFrozen || !M.windows) return null;
  return s.n === (+M.windows) && s.diff <= G.logSyncTolUsd && (r.logBad == null || r.logBad === 0);
}
function execIntegrityPass(r){
  if(!r.measured || r.flattenFailures == null || r.reconDiffAbsSum == null) return null;
  const s = logSyncOf(r);
  const nOk = M.poolFrozen && M.windows && s ? (s.n === (+M.windows) && (r.logBad == null || r.logBad === 0)) : true;
  return r.flattenFailures === 0 && r.reconDiffAbsSum === 0 && nOk;
}
function gateMap(r){
  const g = r.gate || {};
  const poolOk = M.virginPoolOk === true ? true : (M.poolFrozen ? false : null);
  if(!r.measured) return { VIRGIN_POOL_OK: poolOk };
  return {
    VIRGIN_POOL_OK: poolOk,
    LOG_SYNC_N: logSyncPass(r),
    EXEC_INTEGRITY: execIntegrityPass(r),
    NET_0_USD: r.net0 == null ? null : r.net0 > 0,
    BLOCK_BOOT_POS_PCT: r.blockBootPosPct == null ? null : r.blockBootPosPct >= G.blockBootPosPctMin,
    MAX_DD_PCT: g.maxdd == null ? null : g.maxdd <= G.maxDdPctMax,
    BEATS_BENCH_NET: r.role === "bench" ? null : (r.beatsBench == null ? null : r.beatsBench === true)
  };
}
function eligOf(r){
  if(!r.measured || r.role === "bench") return false;
  const gm = gateMap(r);
  return G.blocking.every(k => gm[k] === true);
}
function rowFailReason(r){
  if(!r.measured) return r.note || "ממתין להשלמת המאגר הבתולי ולריצת שלב 6";
  if(r.role === "bench") return "בקרת Benchmark (44-c DEFAULTS.json · אבחוני בלבד)";
  const gm = gateMap(r);
  const fails = [];
  if(gm.VIRGIN_POOL_OK === false) fails.push("VIRGIN_POOL_OK");
  if(gm.LOG_SYNC_N === false) fails.push("LOG_SYNC_N");
  if(gm.EXEC_INTEGRITY === false) fails.push("EXEC_INTEGRITY");
  if(gm.NET_0_USD === false) fails.push("NET_0_USD ≤ $0");
  if(gm.BLOCK_BOOT_POS_PCT === false) fails.push(`BLOCK_BOOT_POS_PCT ${r.blockBootPosPct.toFixed(1)}% < ${G.blockBootPosPctMin}%`);
  if(gm.MAX_DD_PCT === false) fails.push(`MaxDD > ${G.maxDdPctMax}%`);
  if(gm.BEATS_BENCH_NET === false) fails.push("לא עובר את בקרת 44-c");
  if(fails.length) return "נכשל: " + fails.join(" · ");
  if(!eligOf(r)) return "ממתין להשלמת תנאי מעבר";
  return "עובר את כל 7 השערים (ללא ויתור)";
}

const ELIG_20 = ROWS.filter(r => r.arm === "lat20" && eligOf(r)).length;
const ELIG_5 = ROWS.filter(r => r.arm === "lat5" && eligOf(r)).length;
const ELIG_TOTAL = ROWS.filter(eligOf).length;

document.getElementById("metaline").innerHTML = [
  ["חלונות בתולים", `${M.virginReady ?? 0}/${M.poolFrozen ? M.windows : G.virginPoolMinWindows}`],
  ["תאריכי UTC", `${M.virginDates ?? 0}/${G.virginPoolMinUtcDates}`],
  ["בלוקים", M.blocks],
  ["מצב", statusHe(M.status)]
].map(([k,v]) => `<span class="chip">${k} <b>${esc(v)}</b></span>`).join("");
document.getElementById("built").textContent = fmtTime(M.built);
document.getElementById("sha").textContent = M.sha;
document.getElementById("srcFooter").textContent = M.scored === 0
  ? `הדף במצב שלד נעול טרום־ריצה (ממתין למאגר בתולי >= ${G.virginPoolMinWindows}w / ${G.virginPoolMinUtcDates} ימים).`
  : "הערכים נקראו מ־summary.txt ומלוגי החלונות הבתולים.";
document.getElementById("virginCountInline").textContent = M.virginReady != null ? String(M.virginReady) : "—";
document.getElementById("virginDatesInline").textContent = M.virginDates != null ? String(M.virginDates) : "—";
document.getElementById("poolLeadNote").innerHTML = M.poolFrozen
  ? `המאגר הבתולי נעול ב־<code>tournament/stage-6/inputs/pristine-virgin-oos.txt</code> (<bdi dir="ltr">${M.windows}</bdi> חלונות על פני <bdi dir="ltr">${M.dates}</bdi> ימי <bdi dir="ltr">UTC</bdi>, <bdi dir="ltr">0</bdi> חפיפה לשלבים <bdi dir="ltr">1–5</bdi>).`
  : `תמונת מצב חיה (קריאת metadata בלבד מתוך <code>data/pristine/manifest.json</code> ללא פתיחת קובצי <code>.jsonl</code>): נאספו <bdi dir="ltr">${M.virginReady ?? 0}</bdi> מתוך <bdi dir="ltr">${G.virginPoolMinWindows}</bdi> חלונות בתולים על פני <bdi dir="ltr">${M.virginDates ?? 0}</bdi> מתוך <bdi dir="ltr">${G.virginPoolMinUtcDates}</bdi> ימי <bdi dir="ltr">UTC</bdi>.`;

const sb = document.getElementById("statusBanner");
sb.className = "banner" + (M.status === "READ COMPLETE" ? "" : " warn");
sb.innerHTML = `<div><b>${esc(statusHe(M.status))}.</b> ${esc(M.statusNote)}</div>`;

const statusKnowEl = document.getElementById("statusKnowLi");
if(statusKnowEl){
  if(M.status === "READ COMPLETE"){
    const oc = OUTCOME_HE[M.decisionOutcome] || OUTCOME_HE.PENDING;
    statusKnowEl.innerHTML = `<span class="pill ${oc[1]}">תוצאה</span> <b>${esc(oc[0])}.</b> ${esc(oc[2])}`;
  } else if(M.poolFrozen){
    statusKnowEl.innerHTML = '<span class="pill warn">מוכן</span> <b>המאגר הבתולי נעול.</b> להרצת כל שלב 6 בפקודה אחת: <code>.\\scripts\\run-stage6.ps1</code>.';
  } else {
    statusKnowEl.innerHTML = `<span class="pill warn">איסוף</span> <b>ממתינים ל־${G.virginPoolMinWindows}w בתולים על פני ${G.virginPoolMinUtcDates} ימי UTC (ב־20.12).</b> לנעילה והרצה: <code>.\\scripts\\run-stage6.ps1 -FreezePool</code> ← קומיט ← <code>.\\scripts\\run-stage6.ps1</code>.`;
  }
}

document.getElementById("kpis").innerHTML = [
  ["שורות שנמדדו", frac(M.scored, M.planned), `${M.blocksRun || 0} מתוך ${M.blocks} בלוקים הסתיימו (20ms + 5ms)`],
  ["עוברות 7 שערים (20ms ראשי)", frac(ELIG_20, 2), "65-b (Cap $300) + 46-b (Cap $100) · ללא ויתור"],
  ["מאגר בתולים מוכן", frac(M.virginReady ?? 0, G.virginPoolMinWindows), `${M.virginDates ?? 0}/${G.virginPoolMinUtcDates} ימי UTC · 0 חפיפה לשלבים 1–5`]
].map(([k,v,s]) => `<div class="kpi"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${s}</div></div>`).join("");

/* ---- 01 parameter matrix ---- */
const CAND_DEFAULTS = {"Bankroll":"off","EP":"0.8","c":"off","Tox":"off","AdmitCxl":"off","Cap":"$300","Lat":"40"};
const CAND_ARG = ["Lat"];
const CAND_COLS = ["Bankroll","EP","c","Tox","AdmitCxl","Cap","Lat"];
const CAND_NAMES = {Bankroll:"Bankroll", EP:"Entry Prob", c:"Kelly c", Tox:"Toxic Spr", AdmitCxl:"Admit Cxl", Cap:"KellyHardCap", Lat:"Latency ms"};
const CAND_STICKY = ["בלוק", "הגדרה", "רמת דיליי"];
function candRows(){
  return ROWS.map(r => ({
    g:[bcode(r), ccode(r), ARM[r.arm] || r.arm],
    p:r.params || {},
    m:r.measured,
    q:(bcode(r) + " " + ccode(r) + " " + r.block + " " + (r.sourceId || "") + " " + (ARM[r.arm] || "") + " " + (ROLE[r.role] || "") + " " + JSON.stringify(r.params || {}))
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
function ddClass(v){ return v==null ? "c-na" : v>G.maxDdPctMax ? "c-bad" : "c-good"; }
const bf = document.getElementById("fBlock"), af = document.getElementById("fArm"), rf = document.getElementById("fRole");
[...new Set(ROWS.map(r=>r.block))].forEach(b=>bf.insertAdjacentHTML("beforeend",`<option value="${esc(b)}">${esc(bcodeOf(b))}</option>`));
const tblBody = document.querySelector("#tbl tbody");

function defaultsRowHTML(){
  const d20 = ROWS.find(r => r.cfgCanon === "87-a" && r.measured);
  const d5 = ROWS.find(r => r.cfgCanon === "89-a" && r.measured);
  const g20 = (d20 && d20.gate) || {};
  const note = d20
    ? `בקרת DEFAULTS.json ב־20ms (${d20.net0 >= 0 ? "+" : "−"}$${Math.abs(d20.net0).toFixed(2)})` + (d5 ? ` · 5ms: ${d5.net0 >= 0 ? "+" : "−"}$${Math.abs(d5.net0).toFixed(2)}` : "")
    : "עוגן Stage 5: +$83.99 (20ms) / +$79.41 (5ms) · יימדד מחדש ב־S6-00-bench מול המועמדים";
  return `<tr class="defaults-row">
    <td><span class="def-badge">DEFAULTS</span></td>
    <td class="num" style="text-align:start">${d20 ? '<span class="src">87-a</span>' : "בסיס"}</td>
    <td><span class="val-default">בקרה (DEFAULTS.json · $50 · EP 0.8 · Tox off)</span></td>
    <td class="num ${d20 ? cls(d20.net0) : "c-na"}">${d20 ? money(d20.net0) : "—"}</td>
    <td class="num c-na">—</td>
    <td class="num ${d20 ? ddClass(g20.maxdd) : "c-na"}">${d20 ? pp(g20.maxdd) : "—"}</td>
    <td class="num">${d20 ? bps(d20.mo5s) : "—"}</td>
    <td class="num ${d20 ? cls(d20.dayCiLo) : "c-na"}">${d20 ? money4(d20.dayCiLo) : "—"}</td>
    <td class="num">${d20 && d20.posDays != null ? `<bdi dir="ltr">${d20.posDays}/${d20.days}</bdi>` : "—"}</td>
    <td>${d20 ? (execIntegrityPass(d20) && logSyncPass(d20) ? '<span class="pill pass">תקין</span>' : '<span class="pill fail">פער</span>') : '<span class="pill n">ממתין</span>'}</td>
    <td><span class="pill n">בקרה</span></td>
    <td class="why">${esc(note)}</td></tr>`;
}

function rowHTML(r){
  const g = r.gate || {}, dd = g.maxdd == null ? 0 : Math.min(g.maxdd, 100);
  const chips = Object.entries(r.params || {}).map(([k,v]) => '<span class="val-mod" title="' + esc(k) + '">' + esc(k) + ' ' + esc(v) + '</span>').join(" ");
  const why = rowFailReason(r);
  const passBadge = !r.measured ? `<span class="pill n">ממתין</span>`
    : r.role === "bench" ? `<span class="pill n">בקרה</span>`
    : eligOf(r) ? `<span class="pill pass">PASS (7/7)</span>`
    : `<span class="pill fail">FAIL</span>`;
  const syncOk = r.measured ? (logSyncPass(r) === true && execIntegrityPass(r) === true) : null;
  const syncCell = !r.measured ? "—" : syncOk ? `<span class="pill pass">0 err · ${r.logN}w</span>` : `<span class="pill fail">שגיאה</span>`;
  return `<tr tabindex="0" data-row="${ROWS.indexOf(r)}">
    <td class="cg-id"><span class="src">${esc(bcode(r))}</span></td>
    <td class="cg-id"><span class="src">${esc(ccode(r))} · ${esc(r.cand)}</span></td>
    <td class="cg-id">${chips}</td>
    <td class="num cg-perf ${cls(r.net0)}">${r.measured?money(r.net0):"—"}</td>
    <td class="num cg-perf ${cls(r.deltaBenchNet)}">${r.measured && r.role!=="bench" ? money(r.deltaBenchNet) : "—"}</td>
    <td class="num cg-perf"><span class="${ddClass(g.maxdd)}">${r.measured?pp(g.maxdd):"—"}</span>${r.measured?`<span class="mini"><span style="width:${dd}%;background:${(g.maxdd||0)>G.maxDdPctMax?'#ef6a6a':'#56d364'}"></span></span>`:""}</td>
    <td class="num cg-perf">${r.measured?bps(r.mo5s):"—"}</td>
    <td class="num cg-gate ${cls(r.dayCiLo)}">${r.measured?money4(r.dayCiLo):"—"}</td>
    <td class="num cg-gate">${r.measured && r.posDays!=null ? `<bdi dir="ltr">${r.posDays}/${r.days}</bdi>` : "—"}</td>
    <td class="cg-gate">${syncCell}</td>
    <td class="cg-verdict">${passBadge}</td>
    <td class="why cg-verdict">${esc(why)}</td></tr>`;
}

let stateFilter = ELIG_TOTAL > 0 ? "eligible" : (M.scored > 0 ? "measured" : "");
let lastFilteredRows = ROWS;
function okState(r){
  if(stateFilter === "measured") return r.measured;
  if(stateFilter === "pending") return !r.measured;
  if(stateFilter === "eligible") return eligOf(r);
  return true;
}
function render(){
  const b = bf.value, a = af.value, rl = rf.value;
  const rows = ROWS.filter(r => (!b || r.block===b) && (!a || r.arm===a) && (!rl || r.role===rl) && okState(r));
  tblBody.innerHTML = defaultsRowHTML() + (rows.length ? rows.map(rowHTML).join("") : '<tr><td colspan="12" class="gates-empty">אין הגדרות התואמות לסינון הנוכחי.</td></tr>');
  document.getElementById("count").textContent = rows.length + " מתוך " + ROWS.length + " הגדרות";
  lastFilteredRows = rows;
  if(window.__renderGates) window.__renderGates(rows);
}
bf.onchange = af.onchange = rf.onchange = render;

document.getElementById("resFilters").innerHTML = [["eligible","עוברות 7 שערים"],["","הכול"],["measured","נמדדו"],["pending","ממתינות"]]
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

const oc = OUTCOME_HE[M.decisionOutcome] || OUTCOME_HE.PENDING;
document.getElementById("verdictStrip").innerHTML = [
  {c:ELIG_20>0?"ok":"warn", k:"עוברות 7 שערים (20ms)", v:frac(ELIG_20, 2), s:"הזרוע הראשית החוסמת (Ireland 20ms)"},
  {c:ELIG_5>0?"ok":"info", k:"עוברות 7 שערים (5ms)", v:frac(ELIG_5, 2), s:"זרוע קו־לוקיישן (London 5ms)"},
  {c:M.virginPoolOk?"ok":"info", k:"מאגר בתולים", v:frac(M.virginReady ?? 0, G.virginPoolMinWindows), s:`${M.virginDates ?? 0}/${G.virginPoolMinUtcDates} ימי UTC · 0 חפיפה`},
  {c:oc[1]==="pass"?"ok":oc[1]==="fail"?"bad":"warn", k:"החלטת שלב 6", v:oc[0], s:oc[2]}
].map(o=>`<div class="vcard ${o.c}"><div class="vk"><span>${o.k}</span></div><div class="vv" style="font-size:${String(o.v).length>14?'16px':'24px'}">${o.v}</div><div class="vs">${o.s}</div></div>`).join("");

/* ---- 04 analysis ---- */
document.getElementById("armCards").innerHTML = [
  ...["lat20","lat5"].map(a => {
    const st = (M.armStat||{})[a] || {measured:0, pass:0, fail:0};
    const cands = ROWS.filter(r => r.arm === a && r.role !== "bench");
    const bench = ROWS.find(r => r.arm === a && r.role === "bench");
    const lead = cands.filter(r => r.measured && r.net0 != null).sort((x,y) => y.net0 - x.net0)[0];
    return `<div class="card ${a==="lat20"?"trackB":"trackR"}">
      <h3><bdi dir="ltr">${ARM[a]}</bdi></h3>
      <div class="big">${st.pass} <span style="font-size:13px;color:var(--dim);font-weight:400">PASS מתוך 2 מועמדים</span></div>
      <div class="small">${st.measured}/3 נמדדו · בקרת <bdi dir="ltr">44-c</bdi>: ${bench && bench.measured ? money(bench.net0) : "ממתין"}</div>
      <div class="small" style="margin-top:8px">${lead ? `מוביל: <b>${esc(lead.cand)}</b> (${money(lead.net0)}, <bdi dir="ltr">CI_Lo ${money4(lead.dayCiLo)}</bdi>)` : (a==="lat20" ? "זרוע חוסמת ראשית (AWS eu-west-1). מעבר של מועמד כאן פותח את שלב 7." : "זרוע קו־לוקיישן (AWS eu-west-2). מכמתת את רווח המהירות מול 20ms.")}</div></div>`;
  }),
  `<div class="card trackA">
    <h3>מטריצת החלטה (<bdi dir="ltr">PLAN §6</bdi>)</h3>
    <div class="big" style="font-size:18px">${esc(oc[0])}</div>
    <div class="small">${esc(oc[2])}</div>
    <div class="small" style="margin-top:8px">אפס ויתור על <bdi dir="ltr">BLOCK_BOOT_POS_PCT &ge; ${G.blockBootPosPctMin}%</bdi>.</div>
  </div>`
].join("");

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

/* 1. Comparison bar chart: Stage 6 Virgin OOS vs Stage 5 (903w) */
document.getElementById("cmpTag").textContent = M.scored === 0 ? "ממתין לנתונים" : (M.scored + " מדידות");
(function chartCompare(){
  const box = document.getElementById("chartCompare6");
  if(!box) return;
  const mRows = ROWS.filter(r => r.measured && r.net0 != null);
  if(!mRows.length){
    box.innerHTML = '<p class="small" style="padding:18px 8px">גרף ההשוואה מול שלב <bdi dir="ltr">5</bdi> (<bdi dir="ltr">65-b</bdi>, <bdi dir="ltr">46-b</bdi>, <bdi dir="ltr">44-c</bdi> ב־<bdi dir="ltr">20ms</bdi> וב־<bdi dir="ltr">5ms</bdi>) יתמלא אוטומטית עם סיום ריצת שלב <bdi dir="ltr">6</bdi>.</p>';
    return;
  }
  const W = 580, H = 320, pL = 54, pR = 24, pT = 20, pB = 46, pw = W - pL - pR, ph = H - pT - pB;
  const vals = [0]; mRows.forEach(r => { vals.push(r.net0); if(r.s5Net0 != null) vals.push(r.s5Net0); });
  const sc = window.tvNiceTicks(Math.min(...vals), Math.max(...vals), 5, { padFrac: 0.08 });
  const Y = v => pT + ph * (1 - (v - sc.lo) / ((sc.hi - sc.lo) || 1));
  const y0 = Y(0), bw = Math.min(26, (pw / ROWS.length) * 0.34);
  let svg = `<div class="tv-chart-wrap"><svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="השוואת Net שלב 6 מול שלב 5">`;
  svg += `<rect x="${pL}" y="${pT}" width="${pw}" height="${ph}" fill="#0b0f17"/>`;
  sc.ticks.forEach(v => {
    const y = Y(v), isZ = Math.abs(v) < 1e-9;
    svg += `<line x1="${pL}" x2="${W-pR}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" stroke="${isZ?"#334155":"#182234"}"${isZ?' stroke-dasharray="4 3"':""}/>`;
    svg += `<text x="${pL-6}" y="${(y+3.5).toFixed(1)}" text-anchor="end" font-size="9.5" fill="#8fa0b6" font-family="var(--mono)">${window.tvFmtAxisDollar(v, sc.step)}</text>`;
  });
  ROWS.forEach((r, i) => {
    const cx = pL + pw * (i + 0.5) / ROWS.length;
    svg += `<text x="${cx.toFixed(1)}" y="${pT+ph+16}" text-anchor="middle" font-size="9.5" fill="#cbd5e1" font-family="var(--mono)">${esc(r.cfgCanon)} ${esc(r.cand)}</text>`;
    svg += `<text x="${cx.toFixed(1)}" y="${pT+ph+29}" text-anchor="middle" font-size="8.5" fill="#64748b" font-family="var(--mono)">${r.arm==="lat20"?"20ms":"5ms"}</text>`;
    if(r.s5Net0 != null){
      const yTop = Math.min(y0, Y(r.s5Net0)), h = Math.max(2, Math.abs(Y(r.s5Net0) - y0));
      svg += `<rect class="cmp-bar" data-i="${i}" x="${(cx - bw - 2).toFixed(1)}" y="${yTop.toFixed(1)}" width="${bw.toFixed(1)}" height="${h.toFixed(1)}" rx="2" fill="#f7931a" opacity="0.55"/>`;
    }
    if(r.measured && r.net0 != null){
      const col = r.arm === "lat20" ? "#26a69a" : "#2962ff";
      const yTop = Math.min(y0, Y(r.net0)), h = Math.max(2, Math.abs(Y(r.net0) - y0));
      svg += `<rect class="cmp-bar" data-i="${i}" x="${(cx + 2).toFixed(1)}" y="${yTop.toFixed(1)}" width="${bw.toFixed(1)}" height="${h.toFixed(1)}" rx="2" fill="${col}"/>`;
    }
  });
  svg += `</svg></div>`;
  box.innerHTML = svg;
  box.querySelectorAll(".cmp-bar").forEach(el => {
    const r = ROWS[+el.getAttribute("data-i")];
    bindTip(el, `<b>${esc(r.cfgCanon)} · ${esc(r.cand)} (${r.arm==="lat20"?"20ms":"5ms"})</b><br>Stage 6 Virgin: ${money(r.net0)}<br>Stage 5 (903w): ${money(r.s5Net0)}`);
  });
})();

/* 2. Risk scatter: DAY_CI95_LO vs MaxDD */
document.getElementById("riskTag").textContent = M.scored === 0 ? "ממתין לנתונים" : (M.scored + " מדידות");
(function chartCiRisk(){
  const box = document.getElementById("chartCiRisk6");
  if(!box) return;
  const pts = ROWS.filter(r => r.measured && r.dayCiLo != null && (r.gate||{}).maxdd != null);
  if(!pts.length){
    box.innerHTML = '<p class="small" style="padding:18px 8px">מפת <bdi dir="ltr">DayCI95_Lo</bdi> מול <bdi dir="ltr">MaxDD</bdi> תתמלא אוטומטית לאחר מדידת החלונות הבתולים.</p>';
    return;
  }
  const W = 580, H = 320, pL = 20, pR = 66, pT = 16, pB = 38, pw = W - pL - pR, ph = H - pT - pB;
  const maxX = Math.max(26, ...pts.map(r => r.gate.maxdd + 2));
  const yVals = [0, 0.05, ...pts.map(r => r.dayCiLo)];
  const rSc = window.tvNiceTicks(Math.min(...yVals), Math.max(...yVals), 5, { padFrac: 0.06, steps: [1, 2, 2.5, 5, 10] });
  const X = dd => pL + pw * (dd / maxX), Y = ci => pT + ph * (1 - (ci - rSc.lo) / ((rSc.hi - rSc.lo) || 1));
  const fmtCi = v => (v < -1e-9 ? "−$" : (v > 1e-9 ? "+$" : "$")) + Math.abs(v).toFixed(2);
  let svg = `<div class="tv-chart-wrap"><svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="DayCI95_Lo מול MaxDD">`;
  svg += `<rect x="${pL}" y="${pT}" width="${pw}" height="${ph}" fill="#0b0f17"/>`;
  if(Y(0) > pT) svg += `<rect x="${pL}" y="${pT}" width="${Math.max(0, X(G.maxDdPctMax) - pL).toFixed(1)}" height="${Math.max(0, Y(0) - pT).toFixed(1)}" fill="#26a69a" opacity="0.08"/>`;
  rSc.ticks.forEach(v => {
    const y = Y(v), isZ = Math.abs(v) < 1e-9;
    svg += `<line x1="${pL}" x2="${W-pR}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" stroke="${isZ?"#26a69a":"#182234"}"${isZ?' stroke-dasharray="4 3"':""}/>`;
    svg += `<text x="${W-pR+7}" y="${(y+3.5).toFixed(1)}" text-anchor="start" font-size="9.5" fill="${isZ?"#26a69a":"#8fa0b6"}" font-family="var(--mono)">${fmtCi(v)}</text>`;
  });
  [0, 5, 10, 15, 20, G.maxDdPctMax].forEach(dd => {
    const x = X(dd);
    svg += `<line x1="${x.toFixed(1)}" x2="${x.toFixed(1)}" y1="${pT}" y2="${pT+ph}" stroke="${dd===G.maxDdPctMax?"#ef5350":"#151e2e"}"${dd===G.maxDdPctMax?' stroke-dasharray="4 3"':""}/>`;
    svg += `<text x="${x.toFixed(1)}" y="${pT+ph+15}" text-anchor="middle" font-size="9.5" fill="${dd===G.maxDdPctMax?"#ef5350":"#94a3b8"}" font-family="var(--mono)">${dd}%</text>`;
  });
  pts.forEach((r, idx) => {
    const cx = X(r.gate.maxdd), cy = Y(r.dayCiLo);
    const col = r.role === "bench" ? "#2962ff" : eligOf(r) ? "#26a69a" : "#ef5350";
    svg += `<g class="rs6-pt" data-i="${idx}"><circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="5.5" fill="${col}" stroke="#0b0f17" stroke-width="1.4"/>`;
    svg += `<text x="${(cx+8).toFixed(1)}" y="${(cy+3).toFixed(1)}" font-size="9" fill="#cbd5e1" font-family="var(--mono)">${esc(r.cfgCanon)} ${esc(r.cand)}</text></g>`;
  });
  svg += `</svg></div>`;
  box.innerHTML = svg;
  window.tvAttachCrosshair(box.querySelector("svg"), { W, H, pL, pR, pT, pB, xMin: 0, xMax: maxX, yMin: rSc.lo, yMax: rSc.hi, fmtX: v => v.toFixed(1) + "%", fmtY: fmtCi });
  box.querySelectorAll(".rs6-pt").forEach(el => {
    const r = pts[+el.getAttribute("data-i")];
    bindTip(el, `<b>${esc(r.cfgCanon)} · ${esc(r.cand)} (${esc(ARM[r.arm])})</b><br>Net: ${money(r.net0)} · MaxDD: ${pp(r.gate.maxdd)}<br>DayCI95_Lo: ${money4(r.dayCiLo)} · ימים חיוביים: ${r.posDays}/${r.days}`);
  });
})();

/* ---- 05 record ---- */
const rec = M.record || {};
const rowsRec = [
  ["קומיט הבנייה", rec.head],
  ["שינוי ה־Rust האחרון", rec.lastRust],
  ["חתימת SHA-256 של הקובץ הבינארי", (M.binary||{}).hash],
  ["חתימה נעולה ב־PLAN.md", (M.binary||{}).pinnedHash],
  ["חתימת PLAN.md", rec.planSha],
  ["חתימת המאגר הבתולי הנעול", rec.poolSha || `טרם ננעל — ממתין ל־${G.virginPoolMinWindows}w / ${G.virginPoolMinUtcDates} ימים`],
  ["חלונות בתולים / תאריכי UTC", `${M.virginReady ?? 0} חלונות · ${M.virginDates ?? 0} ימי UTC (חפיפה: ${rec.overlapCount ?? 0} · Holdout: ${rec.holdoutHits ?? 0})`],
  ["חלונות במניפסט data/pristine", rec.manifest],
  ["תיקיית הריצה", rec.runDir],
];
const srcBadge = s => s==="recorded" ? `<span class="pill warn">נרשם בקריאה</span>` : `<span class="pill n">נמדד בבנייה</span>`;
document.querySelector("#recTbl tbody").innerHTML = rowsRec.map(([k,v]) =>
  `<tr><td>${esc(k)}</td><td class="src" style="word-break:break-all">${esc(v==null?"—":v)}</td><td>${srcBadge(M.source==="archive"?"recorded":"measured")}</td></tr>`).join("");
document.getElementById("poolSrc").textContent = M.poolFrozen
  ? "מקור: קובץ המאגר הנעול tournament/stage-6/inputs/pristine-virgin-oos.txt."
  : "מקור: metadata בלבד מתוך data/pristine/manifest.json (אפס קובצי .jsonl נקראו).";

document.querySelector("#chkTbl tbody").innerHTML = M.checklist.map(c => {
  const [txt, cl] = c.ok===true ? ["עבר","badge-ok"] : c.ok===false ? ["נכשל","badge-no"] : ["ממתין","badge-wait"];
  return `<tr><td>${esc(c.n)}</td><td>${esc(c.item)}</td><td><span class="${cl}">${txt}</span></td><td class="muted">${esc(c.detail)}</td><td>${srcBadge(c.src)}</td></tr>`;
}).join("");

const poolRows = Object.entries(M.pool || {});
const poolTotal = Math.max(1, poolRows.reduce((a,[,n]) => a + n, 0));
const poolMax = Math.max(1, ...poolRows.map(([,n]) => n));
document.querySelector("#poolTbl tbody").innerHTML = poolRows.length
  ? poolRows.map(([d,n]) => `<tr><td class="src">${esc(d)}</td><td class="num">${n}</td><td class="num">${(n/poolTotal*100).toFixed(1)}%<span class="poolbar"><span style="width:${(n/poolMax*100).toFixed(1)}%"></span></span></td></tr>`).join("") +
    `<tr><td><b>סך הכול</b></td><td class="num"><b>${poolRows.reduce((a,[,n])=>a+n,0)}</b></td><td class="num">100%</td></tr>`
  : '<tr><td colspan="3" class="gates-empty">אין חלונות בתולים זמינים עדיין.</td></tr>';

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
  document.addEventListener("keydown", e => { if(e.key === "Escape" && modal.classList.contains("on")) closeModal(); });
  document.addEventListener("click", e => { const tr = e.target.closest("tr[data-row]"); if(tr) openRow(ROWS[+tr.dataset.row], tr); });
  document.addEventListener("keydown", e => { if(e.key !== "Enter" && e.key !== " ") return; const tr = e.target.closest && e.target.closest("tr[data-row]"); if(tr){ e.preventDefault(); openRow(ROWS[+tr.dataset.row], tr); } });
  window.__rowModalShow = show; window.__rowModalKv = kv; window.__rowModalGrid = grid;
})();

function openRow(r, op){
  if(!r) return;
  const g = r.gate || {};
  const sheet = document.getElementById("sheet");
  const items = [
    ["Block / Config", `<bdi dir="ltr">${esc(bcode(r))} · ${esc(ccode(r))}</bdi>`],
    ["מועמד / תפקיד", `<bdi dir="ltr">${esc(r.sourceId)} (${esc(r.role)})</bdi>`],
    ["רמת דיליי", `<bdi dir="ltr">${esc(ARM[r.arm] || r.arm)}</bdi>`],
    ["Net 0% (Virgin OOS)", r.measured ? money(r.net0) : "—"],
    ["Net 3% (אבחוני)", r.measured ? money(r.net3) : "—"],
    ["DayCI95_Lo / Hi", r.measured && r.dayCiLo != null ? `${money4(r.dayCiLo)} .. ${money4(r.dayCiHi)}` : "—"],
    ["P(bootstrap ≤ 0)", r.measured && r.pBootLe0 != null ? `<bdi dir="ltr">${(r.pBootLe0*100).toFixed(1)}%</bdi>` : "—"],
    ["ימי UTC חיוביים", r.measured && r.posDays != null ? `<bdi dir="ltr">${r.posDays}/${r.days}</bdi>` : "—"],
    ["MaxDD", r.measured ? pp(g.maxdd) : "—"],
    ["DayCI95_Lo / MaxDD", r.measured && r.riskAdj != null ? `<bdi dir="ltr">${r.riskAdj.toFixed(5)}</bdi>` : "—"],
    ["Δ מול 44-c (CI95)", r.measured && r.deltaBenchNet != null && r.role!=="bench" ? `${money(r.deltaBenchNet)} (${r.deltaBenchCiLo!=null ? money4(r.deltaBenchCiLo) + " .. " + money4(r.deltaBenchCiHi) : "—"})` : "—"],
    ["Δ London 5ms−20ms", r.measured && r.deltaLonNet != null ? `${money(r.deltaLonNet)} (${r.deltaLonCiLo!=null ? money4(r.deltaLonCiLo) + " .. " + money4(r.deltaLonCiHi) : "—"})` : "—"],
    ["Markout 1s / 5s (bps)", r.measured ? `<bdi dir="ltr">${bps(r.mo1s)} / ${bps(r.mo5s)}</bdi>` : "—"],
    ["Fills / Win%", r.measured ? `<bdi dir="ltr">${r.fills ?? "—"} / ${r.winPct != null ? r.winPct.toFixed(1) + "%" : "—"}</bdi>` : "—"],
    ["Merge$ / Settle$", r.measured ? `${money(r.mergeUsd)} / ${money(r.settleUsd)}` : "—"],
    ["WorstWin (G7) / Drag-Tail (G5)", r.measured ? `${money(r.worst)} / ${esc(g.drag_tail || "—")}` : "—"],
    ["Stage 5 Anchor (903w)", `${money(r.s5Net0)} (DD ${pp(r.s5DD)}, CI_Lo ${money4(r.s5DayCiLo)})`]
  ];
  sheet.innerHTML = '<button type="button" class="close">✕ סגירה</button>' +
    '<h3 id="modalTitle"><span class="mono">' + esc(ccode(r)) + '</span> · <span class="mono">' + esc(r.cand) + '</span></h3>' +
    '<div class="small"><bdi dir="ltr">' + esc(ARM[r.arm] || "") + '</bdi> · ' + esc(ROLE[r.role] || "") + '</div>' +
    window.__rowModalKv(items) + window.__rowModalGrid(r.params || {}) +
    '<p class="small" style="margin-top:10px">' + esc(r.note || "") + '</p>';
  window.__rowModalShow(op);
}

/* ---- pass conditions matrix (section 03, table 2) ---- */
(function gatesMatrix(){
  var headEl = document.getElementById("gatesHead"), bodyEl = document.getElementById("gatesBody"), countEl = document.getElementById("gatesCount");
  if(!headEl || !bodyEl) return;
  var ACTIVE_GATES = G.blocking;
  var SHORT_GATE = { VIRGIN_POOL_OK:"מאגר", LOG_SYNC_N:"סנכרון", EXEC_INTEGRITY:"ביצוע", NET_0_USD:"Net", BLOCK_BOOT_POS_PCT:"BlockBoot", MAX_DD_PCT:"MaxDD", BEATS_BENCH_NET:"מול 44-c" };
  var gates = [
    {id:"VIRGIN_POOL_OK", sub:`מאגר בתולי >= ${G.virginPoolMinWindows}w על פני >= ${G.virginPoolMinUtcDates} ימי UTC · 0 חפיפה · 0 Holdout`},
    {id:"LOG_SYNC_N", sub:`כל חלונות המאגר הושלמו וסכום הלוגים תואם עד $${G.logSyncTolUsd}`},
    {id:"EXEC_INTEGRITY", sub:"flatten_failures = 0 ואפס פערי התאמה חשבונאית"},
    {id:"NET_0_USD", sub:"סך רווח נקי 0% > $0 על החלונות הבתולים"},
    {id:"BLOCK_BOOT_POS_PCT", sub:`חלק הדגימות החיוביות ב-Bootstrap בלוקים כרונולוגי >= ${G.blockBootPosPctMin}% · ללא ויתור`},
    {id:"MAX_DD_PCT", sub:`ירידה מקסימלית משיא ההון <= ${G.maxDdPctMax}%`},
    {id:"BEATS_BENCH_NET", sub:"Net 0% גבוה מבקרת 44-c (DEFAULTS.json) באותו דיליי"}
  ];
  function gateVal(r, id){
    var g = r.gate || {};
    if(id === "VIRGIN_POOL_OK") return '<bdi dir="ltr">' + (M.virginReady ?? 0) + 'w / ' + (M.virginDates ?? 0) + 'd</bdi>';
    if(!r.measured) return "—";
    switch(id){
      case "LOG_SYNC_N": { var s = logSyncOf(r); return s ? '<bdi dir="ltr">' + s.n + 'w · Δ$' + s.diff.toFixed(3) + '</bdi>' : "—"; }
      case "EXEC_INTEGRITY": return (r.flattenFailures!=null && r.reconDiffAbsSum!=null) ? '<bdi dir="ltr">F:' + r.flattenFailures + ' R:' + r.reconDiffAbsSum + '</bdi>' : "—";
      case "NET_0_USD": return money(r.net0);
      case "BLOCK_BOOT_POS_PCT": return r.blockBootPosPct == null ? "—" : '<bdi dir="ltr">' + r.blockBootPosPct.toFixed(1) + '%</bdi>';
      case "MAX_DD_PCT": return pp(g.maxdd);
      case "BEATS_BENCH_NET": return r.role === "bench" ? "בקרה" : (r.deltaBenchNet == null ? "—" : money(r.deltaBenchNet));
    }
    return "—";
  }
  function renderGates(cols){
    cols = cols || ROWS;
    if(countEl) countEl.textContent = cols.length + " מתוך " + ROWS.length + " עמודות";
    if(!cols.length){
      headEl.innerHTML = "<tr><th>תנאי מעבר</th></tr>";
      bodyEl.innerHTML = '<tr><td class="gates-empty">אין הגדרות התואמות לסינון הנוכחי.</td></tr>';
      return;
    }
    headEl.innerHTML = "<tr><th>תנאי מעבר</th>" + cols.map(function(r){ return "<th>" + esc(ccode(r)) + " (" + esc(r.cand) + ")</th>"; }).join("") + "</tr>";
    var verdictRow = '<tr class="gates-verdict-row"><td class="gate-name">פסק דין<span class="g-sub">כל 7 התנאים יחד (AND)</span></td>' + cols.map(function(r){
      if(!r.measured) return '<td class="g-na">ממתין<span class="g-note">טרם רץ</span></td>';
      if(r.role === "bench") return '<td class="g-na">בקרה<span class="g-note">אבחוני בלבד</span></td>';
      var gm = gateMap(r);
      var states = ACTIVE_GATES.map(function(id){ return gm[id]; });
      var passCnt = states.filter(function(s){ return s === true; }).length;
      if(states.every(function(s){ return s === true; })) return '<td class="g-pass">עובר<span class="g-note"><bdi dir="ltr">7/7</bdi> · PASS</span></td>';
      var fi = states.indexOf(false);
      if(fi < 0) return '<td class="g-na">ממתין<span class="g-note"><bdi dir="ltr">' + passCnt + '/7</bdi></span></td>';
      return '<td class="g-fail">נכשל<span class="g-note"><bdi dir="ltr">' + passCnt + '/7</bdi> · נפל ב־' + esc(SHORT_GATE[ACTIVE_GATES[fi]] || ACTIVE_GATES[fi]) + '</span></td>';
    }).join("") + "</tr>";
    bodyEl.innerHTML = verdictRow + gates.map(function(gt){
      return '<tr><td class="gate-name">' + gt.id + '<span class="g-sub">' + gt.sub + '</span></td>' + cols.map(function(r){
        var st = gateMap(r)[gt.id];
        if(r.role === "bench" && gt.id === "BEATS_BENCH_NET"){
          return '<td class="g-na">בקרה<span class="g-note">עוגן השוואה</span></td>';
        }
        var txt = st === true ? "עובר" : st === false ? "לא עובר" : "ממתין";
        var cl = st === true ? "g-pass" : st === false ? "g-fail" : "g-na";
        return '<td class="' + cl + '">' + gateVal(r, gt.id) + '<span class="g-note">' + txt + '</span></td>';
      }).join("") + "</tr>";
    }).join("");
  }
  window.__renderGates = renderGates;
  renderGates(lastFilteredRows);
  var pc = document.getElementById("promCount6"); if(pc) pc.textContent = String(ELIG_TOTAL);
  var pt = document.getElementById("promTotal6"); if(pt) pt.textContent = String(ROWS.length);
})();

/* ---- §04 account-value chart ---- */
(function eqChart(){
  const S = ROWS.filter(r => r.eq && r.eq.length).map(r => ({
    label: bcode(r) + " " + ccode(r),
    shortLabel: r.cand + " (" + (r.arm === "lat5" ? "5ms" : "20ms") + ")",
    verdict: eligOf(r) ? "PASS" : (r.role === "bench" ? "BENCH" : "FAIL"),
    block: bcode(r),
    grp: ARM[r.arm] || r.arm,
    delay: r.arm,
    family: r.cand === "46-b" ? "cap100" : "tox300",
    isBench: r.role === "bench",
    elig: eligOf(r),
    b0: r.b0 || 0,
    eq: r.eq
  }));
  window.renderTVEquityChart({
    boxId: "eqChart6", countId: "eqCount6", shownId: "eqShown6",
    verdictId: "eqVerdict6", groupId: "eqGroup6", legendId: "eqLegend6",
    series: S, totalPlanned: ROWS.length, pool: M.pool,
    defaultColorMode: "grp",
    delayPills: [{ v: "lat20", label: "20ms (אירלנד)" }, { v: "lat5", label: "5ms (לונדון)" }],
    familyPills: [{ v: "tox300", label: "65-b (Cap $300)" }, { v: "cap100", label: "46-b (Cap $100)" }],
    eligFilterLabel: "עוברות 7 שערים",
    emptyHtml: 'אין נתוני ערך חשבון עדיין — שלב <bdi dir="ltr">6</bdi> ממתין להשלמת המאגר הבתולי ולהרצה ב־<bdi dir="ltr">20.12</bdi>.'
  });
})();
