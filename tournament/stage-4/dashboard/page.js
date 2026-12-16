
const DATA = __DATA__;
const M = DATA.meta, ROWS = DATA.rows;
/* canonical IDs: block NN-mnemonic (global 62-70), config NN-letter by order in block; parent codes reuse Stage 2 numbers */
const BLOCKCANON = {"S4-01a-cap100":[62,"cap100-anchor"],"S4-01b-cap100":[63,"cap100-ktoxic"],"S4-02b-cap100":[64,"cap100-scale"],"S4-01c-ep08-toxic":[65,"ep08-toxic"],"S4-02b-tox20000":[66,"tox20-scale"],"S4-L01a-lat100":[67,"lat100-anchor"],"S4-L01b-lat100":[68,"lat100-ktoxic"],"S4-L02a-lat100":[69,"lat100-cap100"],"S4-L02b-lat100":[70,"lat100-scale"]};
const PARENTNUM = {"S2-01a":44,"S2-01b":45,"S2-02a":46,"S2-02b":47};
const bnum = slug => { const m = BLOCKCANON[slug]; return m ? String(m[0]).padStart(2,"0") : null; };
const bcodeOf = slug => { const m = BLOCKCANON[slug]; return m ? String(m[0]).padStart(2,"0") + "-" + m[1] : slug; };
const bcode = r => bcodeOf(r.block);
const ccode = r => { const m = /^#(\d+)\//.exec(r.id || ""); const n = bnum(r.block); return m && n ? n + "-" + String.fromCharCode(96 + (+m[1])) : r.id; };
const pcode = p => { const m = /^(\S+) #(\d+)\//.exec(p || ""); if (!m) return p; const n = bnum(m[1]) || (PARENTNUM[m[1]] ? String(PARENTNUM[m[1]]).padStart(2,"0") : null); return n ? n + "-" + String.fromCharCode(96 + (+m[2])) : p; };
const money = v => v==null ? "—" : `<bdi dir="ltr">${v<0?"−$":"+$"}${Math.abs(v).toFixed(2)}</bdi>`;
const pp = v => v==null ? "—" : "<bdi dir=\"ltr\">" + v.toFixed(0) + "%</bdi>";
const ci = p => p==null ? "" : `<bdi dir="ltr">${Math.round(p.lo)}…${Math.round(p.hi)}</bdi>`;
/* In RTL, two numbers in one run swap order. Isolate each number and keep the Hebrew word between them. */
const frac = (a,b) => `<bdi dir="ltr">${a}</bdi> מתוך <bdi dir="ltr">${b}</bdi>`;
const cls = v => v==null ? "" : v>0 ? "g" : v<0 ? "r" : "";
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const fmtTime = s => (s||"").replace("T"," ").replace("Z"," UTC");
const ARM = {cap:"תקרת Kelly $100", tox:"מרווח רעילות שכן", lat:"ריפרליי 100ms"};
const STATUS_HE = {"READ COMPLETE":"הקריאה הושלמה", "NOT RUN":"לא רץ"};
const statusHe = s => STATUS_HE[s] || String(s)
  .replace(/^RUNNING - (\d+) of (\d+) blocks$/, "ריצה בעיצומה — $1 מתוך $2 בלוקים")
  .replace(/^PARTIAL - (\d+) of (\d+) blocks$/, "חלקי — $1 מתוך $2 בלוקים");
/* Complete-window count and log-sync check, derived from record.json fields
   (eq is the cumulative per-window PnL series; its last value is Net0). */
function winCount(r){
  const g = r.gate || {};
  if(r.eq && r.eq.length) return r.eq.length;
  if(g.is_windows != null && g.oos_windows != null) return (+g.is_windows) + (+g.oos_windows);
  return M.windows != null ? +M.windows : null;
}
function logSyncOf(r){
  if(!r.measured || !r.eq || !r.eq.length || r.net0 == null) return null;
  return {n: r.eq.length, diff: Math.abs(r.eq[r.eq.length - 1] - r.net0)};
}
function logSyncPass(r){
  const s = logSyncOf(r);
  if(!s) return null;
  const want = M.windows != null ? +M.windows : 903;
  return s.n === want && s.diff <= 0.005;
}
/* Eligibility is derived from the gate values, never from the payload flag alone:
   APPROVED (IS/OOS/Chron/MaxDD/Nbr, null fails) + MIN_SAMPLE_N + LOG_SYNC_N
   + NET_0_USD > 0 + PARENT_RET_PCT >= 50%. */
function eligOf(r){
  if(!r.measured) return false;
  const g = r.gate || {};
  /* Displayed gate values are rounded (MaxDD 25.4% prints as 25%); the recorded
     verdict is computed from exact values and overrides a rounded pass. */
  if(g.verdict != null && g.verdict !== "APPROVED") return false;
  const n = parseFloat(g.neighbors);
  const w = winCount(r);
  const approved = w != null && w >= 400
    && g.is != null && g.is > 0 && g.oos != null && g.oos > 0
    && g.retention != null && g.retention >= 50
    && g.maxdd != null && g.maxdd <= 25
    && Number.isFinite(n) && n >= 60;
  return approved && logSyncPass(r) === true
    && r.net0 != null && r.net0 > 0 && r.retention != null && r.retention >= 50;
}
const ELIG_COUNT = ROWS.filter(eligOf).length;

document.getElementById("metaline").innerHTML = [
  ["חלונות", M.windows], ["תאריכי UTC", M.dates], ["בלוקים", M.blocks],
  ["מצב", statusHe(M.status)]
].map(([k,v]) => `<span class="chip">${k} <b>${esc(v)}</b></span>`).join("");
document.getElementById("built").textContent = fmtTime(M.built);
document.getElementById("sha").textContent = M.sha;
document.getElementById("srcFooter").textContent = M.source === "archive"
  ? "הערכים נרשמו מהריצה המקומית (record.json), כי לוגי summary.txt חסרים."
  : "הערכים נקראו מ־summary.txt של כל בלוק.";

const sb = document.getElementById("statusBanner");
sb.className = "banner" + (M.status==="READ COMPLETE" ? "" : " warn");
sb.innerHTML = `<div><b>${esc(statusHe(M.status))}.</b> ${esc(M.statusNote)} <b>נעול:</b> המאגר, תשעת הבלוקים, הדגלים, תנאי המעבר וכלל ההתקדמות לא משתנים אחרי הסיכום הראשון.</div>`;

const APPROVED_ROWS = ROWS.filter(r => r.measured && (r.gate || {}).verdict === "APPROVED").length;
/* Advancement rule: 4 rows carry no flag, every closed flag moves its row, and every eligible latency variant moves too. */
const UNFLAGGED = 4;
const FLAGS = M.cleared + M.held + (M.pending || 0);
/* One advancing config per parent row: an eligible latency row whose parent already
   advanced through a cleared flag does not add a second count. */
const ADV_PARENTS = new Set((M.flagsCleared || []).concat(ROWS.filter(r => r.arm === "lat" && eligOf(r)).map(r => r.parent)));
const TO_STAGE5 = UNFLAGGED + ADV_PARENTS.size;
const TO_STAGE5_OF = UNFLAGGED + FLAGS;
document.getElementById("kpis").innerHTML = [
  ["שורות שנמדדו", frac(M.scored, M.planned), `${M.blocks} בלוקים · ${M.windows} חלונות`],
  ["עברו שערי שלב", frac(APPROVED_ROWS, M.scored), "9 תנאי מעבר · Drag/Tail מדווח בלבד"],
  ["התקדמו", frac(TO_STAGE5, TO_STAGE5_OF), `${UNFLAGGED} ללא דגל (רשום בתכנית) · ${M.cleared} דגלים נסגרו · ${M.held} נשאר`],

].map(([k,v,s]) => `<div class="kpi"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${esc(s)}</div></div>`).join("");

/* ---- 01 parameter matrix (shared Stage 1/2 candMatrix template) ---- */
const CAND_DEFAULTS = {"Bankroll":"off","EP":"0.8","c":"off","Tox":"off","Cap":"$300","Lat":"40"};
const CAND_ARG = ["Cap","Lat"];
const CAND_COLS = ["Bankroll","EP","c","Tox","Cap","Lat"];
const CAND_NAMES = {Bankroll:"Bankroll", EP:"Entry Prob", c:"Kelly c", Tox:"Toxic Spr", Cap:"KellyHardCap", Lat:"Latency ms"};
const CAND_STICKY = ["בלוק", "הגדרה", "ציר"];
function candRows(){
  return ROWS.map(r => ({g:[bcode(r), ccode(r), ARM[r.arm] || r.arm], p:r.params || {}, m:r.measured,
    q:(bcode(r) + " " + ccode(r) + " " + r.block + " " + r.id + " " + (ARM[r.arm] || "") + " " + pcode(r.parent) + " " + JSON.stringify(r.params || {}))}));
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
  /* No eff() fallback to CAND_DEFAULTS: Stage 4 records only the params that vary
     in each block, so a missing key stays diagonal instead of showing a default
     that may not match the block's parent. Baselines only drive coloring. */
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
      `<td class="col-stick-${i + 1}">${esc(v)}</td>`).join("")}${cols.map(k =>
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
  const pass = v==="APPROVED", wait = v==="GATED" || v==="N/A";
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
const bf = document.getElementById("fBlock"), af = document.getElementById("fArm");
[...new Set(ROWS.map(r=>r.block))].forEach(b=>bf.insertAdjacentHTML("beforeend",`<option value="${esc(b)}">${esc(bcodeOf(b))}</option>`));
const tblBody = document.querySelector("#tbl tbody");
function defaultsRowHTML(){
  return `<tr class="defaults-row">
    <td><span class="def-badge">DEFAULTS</span></td>
    <td class="num" style="text-align:start">בסיס</td>
    <td><span class="val-default">ללא וריאנט — נמדד מול ההורה</span></td>
    <td class="num c-na">—</td>
    <td class="num c-na">—</td>
    <td class="num c-na">—</td>
    <td class="num c-na">—</td>
    <td class="num c-na">—</td>
    <td class="num c-na">—</td>
    <td class="num c-na">—</td>
    <td class="num c-na">—</td>
    <td class="num c-na">—</td>
    <td><span class="pill n">בסיס</span></td>
    <td><span class="pill n">—</span></td>
    <td class="why">שורת ייחוס קפואה — לא נמדדה בשלב 4; כל וריאנט נמדד מול ההורה שלו</td></tr>`;
}
function rowHTML(r){
  const g = r.gate || {}, dd = g.maxdd==null?0:Math.min(g.maxdd,100);
  const chips = Object.entries(r.params || {}).map(([k,v]) => '<span class="val-mod" title="' + esc(k) + '">' + esc(k) + ' ' + esc(v) + '</span>').join(" ");
  const why = !r.measured ? "ממתין למדידה"
    : eligOf(r) ? "זכאית: APPROVED, Net חיובי, שימור מול הורה 50%+"
    : "לא זכאית: נדרש APPROVED, Net חיובי ושימור מול הורה 50%+";
  return `<tr tabindex="0" data-row="${ROWS.indexOf(r)}">
    <td class="src cg-id">${esc(bcode(r))}</td><td class="cg-id"><span class="src">${esc(ccode(r))}</span></td><td class="cg-id">${chips}</td>
    <td class="num cg-perf ${cls(r.net0)}">${r.measured?money(r.net0):"—"}</td>
    <td class="num cg-perf ${r.measured?cls(r.net3):""}">${r.measured?(r.net3==null?"—":money(r.net3)):"—"}</td>
    <td class="num cg-perf">${r.parentNet==null?"—":money(r.parentNet)}</td>
    <td class="num cg-perf">${r.worst==null?"—":money(r.worst)}</td>
    <td class="num cg-perf"><span class="${ddClass(g.maxdd)}">${r.measured?pp(g.maxdd):"—"}</span>${r.measured?`<span class="mini"><span style="width:${dd}%;background:${(g.maxdd||0)>25?'#ef6a6a':'#56d364'}"></span></span>`:""}</td>
    <td class="num cg-perf dt-cell">${r.measured?dragTailHTML(g.drag_tail):"—"}</td>
    <td class="num cg-gate"><span class="${retClass(g.retention)}">${r.measured?pp(g.retention):"—"}</span></td>
    <td class="num cg-gate"><span class="${retClass(r.retention)}">${r.retention==null?"—":pp(r.retention)}</span>${r.retention==null?"":(r.paired?`<span class="ci">${ci(r.paired)}</span>`:"")}</td>
    <td class="num cg-gate ${nbrClass(g.neighbors)}">${r.measured?esc(g.neighbors||"—"):"—"}</td>
    <td class="cg-verdict">${verdictPill(r.measured?(g.verdict||"n/a"):null)}</td>
    <td class="cg-verdict">${r.measured?`<span class="pill ${eligOf(r)?"pass":"n"}">${eligOf(r)?"כן":"לא"}</span>`:"—"}</td>
    <td class="why cg-verdict">${why}</td></tr>`;
}
let stateFilter = "eligible", lastFilteredRows = ROWS;
function okState(r){
  if(stateFilter==="measured") return r.measured;
  if(stateFilter==="pending") return !r.measured;
  if(stateFilter==="eligible") return eligOf(r);
  return true;
}
function render(){
  const b = bf.value, a = af.value;
  const rows = ROWS.filter(r => (!b || r.block===b) && (!a || r.arm===a) && okState(r));
  tblBody.innerHTML = defaultsRowHTML() + (rows.length ? rows.map(rowHTML).join("") : '<tr><td colspan="15" class="gates-empty">אין הגדרות התואמות לסינון הנוכחי.</td></tr>');
  document.getElementById("count").textContent = rows.length + " מתוך " + ROWS.length + " הגדרות";
  lastFilteredRows = rows;
  if(window.__renderGates) window.__renderGates(rows);
}
bf.onchange = af.onchange = render;
document.getElementById("resFilters").innerHTML = [["eligible","הגדרות שאושרו"],["","הכול"],["measured","נמדדו"],["pending","ממתינות"]]
  .map(([v,t],i)=>{
    const count=v==="eligible"?ROWS.filter(eligOf).length:v===""?ROWS.length:v==="measured"?ROWS.filter(r=>r.measured).length:ROWS.filter(r=>!r.measured).length;
    return `<button type="button" class="f-btn${i===0?" active":""}" aria-pressed="${i===0}" data-v="${v}">${t} <span class="f-count">(${count})</span></button>`;
  }).join("");
document.getElementById("resFilters").addEventListener("click", e=>{
  const btn = e.target.closest(".f-btn"); if(!btn) return;
  document.querySelectorAll("#resFilters .f-btn").forEach(x=>{x.classList.remove("active");x.setAttribute("aria-pressed","false");});
  btn.classList.add("active");btn.setAttribute("aria-pressed","true");stateFilter = btn.getAttribute("data-v");render();
});
render();

document.getElementById("verdictStrip").innerHTML = [
  {c:"ok", k:"וריאנטים זכאים", v:ELIG_COUNT, s:"פסק דין, Net חיובי, שימור Net מול הורה 50%+"},
  {c:"warn", k:"דגלים שנשארו", v:M.held, s:"<bdi dir=\"ltr\">" + (((M.flagsHeld||[]).map(x=>esc(pcode(x))).join(", ")) || "אין") + "</bdi> · PENDING " + (M.pending||0)},
  {c:"ok", k:"דגלים שנסגרו", v:M.cleared, s:"<bdi dir=\"ltr\">" + (((M.flagsCleared||[]).map(x=>esc(pcode(x))).join(", ")) || "אין עדיין") + "</bdi>"},
  {c:"info", k:"מוביל Net (דיווח)", v:M.best==null?"—":money(M.best), s: M.bestId ? "<bdi dir=\"ltr\">" + esc(pcode(M.bestId)) + "</bdi>" : "אין שורה נמדדת"}
].map(o=>`<div class="vcard ${o.c}"><div class="vk"><span>${o.k}</span></div><div class="vv">${o.v}</div><div class="vs">${o.s}</div></div>`).join("");

/* ---- 04 analysis ---- */
document.getElementById("armCards").innerHTML = ["cap","tox","lat"].map(a=>{
  const st = (M.armStat||{})[a] || {measured:0, eligible:0};
  const blocks = [...new Set(ROWS.filter(r=>r.arm===a).map(r=>r.block))];
  const done = blocks.filter(b => (M.blocksInfo||[]).find(x=>x.block===b&&x.run)).length;
  return `<div class="card ${a==="cap"?"trackB":a==="tox"?"trackR":"trackA"}">
    <h3>${ARM[a]}</h3>
    <div class="big">${ROWS.filter(r=>r.arm===a && eligOf(r)).length} <span style="font-size:14px;color:var(--dim);font-weight:400">זכאים</span></div>
    <div class="small">${st.measured} נמדדו · ${done} מתוך ${blocks.length} בלוקים</div>
    <div class="small" style="margin-top:8px">${{cap:"משתנה: KellyHardCap $300 → $100. מבודד את השפעת הגודל על הזנב.",
      tox:"משתנה: ToxicEntrySpread לערך שכן. מבודד את השפעת ספי הרעילות.",
      lat:"משתנה: Latency 40ms → 100ms. בודק עמידות השהיה."}[a]}</div></div>`;
}).join("");

const tipEl = document.getElementById("tip");
function bindTip(el, html){
  if(!tipEl) return;
  el.style.cursor = "pointer";
  el.addEventListener("mouseenter", ()=>{ tipEl.innerHTML = html; tipEl.classList.add("on"); });
  el.addEventListener("mousemove", e=>{ tipEl.style.left = (e.clientX+14)+"px"; tipEl.style.top = (e.clientY+14)+"px"; });
  el.addEventListener("mouseleave", ()=>tipEl.classList.remove("on"));
}
const fmtDollar = v => (v < 0 ? "−$" : "$") + Math.abs(Math.round(v));
const fmtSignedDollar = (v, d=0) => (v < 0 ? "−$" : "+$") + Math.abs(v).toFixed(d);
const cmp = ROWS.filter(r=>r.measured && r.net0!=null);
document.getElementById("cmpTag").textContent = cmp.length + " שורות";
(function chartCmp(){
  const box = document.getElementById("chartCmp");
  if(!box) return;
  if(!cmp.length){ box.innerHTML = `<p class="small">אין שורות נמדדות עדיין.</p>`; return; }
  const W = 580, rowH = 26, padL = 74, padR = 66, padT = 12, padB = 38, H = padT + cmp.length*rowH + padB;
  const vals = [0]; cmp.forEach(r=>{ vals.push(r.net0, r.parentNet||0); });
  const xSc = window.tvNiceTicks(Math.min(...vals), Math.max(...vals), 5, { padFrac: 0.05 });
  const minV = xSc.lo, maxV = xSc.hi, span = (maxV-minV)||1;
  const X = v => padL + (v-minV)/span*(W-padL-padR), x0 = X(0);
  let svg = `<div class="tv-chart-wrap"><svg viewBox="0 0 ${W} ${H}" width="100%">`;
  svg += `<rect x="${padL}" y="${padT}" width="${W-padL-padR}" height="${cmp.length*rowH}" fill="#0b0f17"/>`;
  xSc.ticks.forEach(tv=>{
    const tx = X(tv), isZero = Math.abs(tv) < 1e-9;
    svg += `<line x1="${tx.toFixed(1)}" x2="${tx.toFixed(1)}" y1="${padT}" y2="${padT+cmp.length*rowH}" stroke="${isZero?"#334155":"#182234"}"${isZero?' stroke-width="1.2" stroke-dasharray="4 3"':""}/>`;
    svg += `<text x="${tx.toFixed(1)}" y="${padT+cmp.length*rowH+15}" text-anchor="middle" font-size="9.5" fill="#8fa0b6" font-family="var(--mono)">${window.tvFmtAxisDollar(tv, xSc.step)}</text>`;
  });
  svg += `<line x1="${padL}" x2="${W-padR}" y1="${padT+cmp.length*rowH}" y2="${padT+cmp.length*rowH}" stroke="#253348"/>`;
  svg += `<text x="${(padL+W-padR)/2}" y="${H-3}" text-anchor="middle" font-size="9.5" fill="#64748b">Net ($)</text>`;
  cmp.forEach((r,i)=>{
    const y = padT + i*rowH;
    const bar = (v,c,op,yy,hh)=>{ const x1=Math.min(x0,X(v)), w=Math.abs(X(v)-x0);
      return `<rect x="${x1.toFixed(1)}" y="${yy}" width="${Math.max(1,w).toFixed(1)}" height="${hh}" rx="2.5" fill="${c}" opacity="${op}"/>`; };
    svg += `<g class="cwr" data-i="${i}">`;
    svg += `<text x="${padL-8}" y="${y+14}" text-anchor="end" font-size="9.5" fill="#cbd5e1" font-family="var(--mono)">${esc(ccode(r))}</text>`;
    svg += bar(r.parentNet||0,"#2962ff","0.42",y+3,9);
    svg += bar(r.net0, eligOf(r)?"#26a69a":"#ef5350","0.94",y+13,9);
    svg += `<text x="${W-padR+6}" y="${y+14}" text-anchor="start" font-size="9.5" fill="#8fa0b6" font-family="var(--mono)">${fmtSignedDollar(r.net0)}</text></g>`;
  });
  svg += `</svg></div>`;
  box.innerHTML = svg;
  window.tvAttachCrosshair(box.querySelector("svg"), {
    W, H, pL: padL, pR: padR, pT: padT, pB: padB,
    xMin: minV, xMax: maxV, noHoriz: true,
    fmtX: v => window.tvFmtAxisDollar(v, xSc.step)
  });
  box.querySelectorAll(".cwr").forEach(g=>{
    const r = cmp[+g.getAttribute("data-i")];
    bindTip(g, `<b>${esc(bcode(r))} · ${esc(ccode(r))}</b><br>${ARM[r.arm]}<br>Net: ${money(r.net0)}<br>הורה: ${r.parentNet==null?"—":money(r.parentNet)}<br>שימור Net מול הורה: ${r.retention==null?"—":r.retention.toFixed(0)+"%"}${r.paired?` · 95% ${ci(r.paired)}`:""}<br>${esc(((r.gate||{}).verdict)||"—")}`);
  });
})();

/* ---- 05 record ---- */
const rec = M.record || {};
const rowsRec = [
  ["קומיט הבנייה", rec.head],
  ["שינוי ה־Rust האחרון", rec.lastRust],
  ["חתימת SHA-256 של הקובץ הבינארי", (M.binary||{}).hash],
  ["זמן הקובץ הבינארי", (M.binary||{}).time],
  ["חתימת קובץ המאגר", rec.poolSha],
  ["חתימת המאגר הקפואה", rec.poolShaPinned],
  ["חתימת קובץ התכנית", rec.planSha],
  ["שורות במאגר", rec.poolRows],
  ["חלונות במניפסט", rec.manifest],
  ["תיקיית הריצה", rec.runDir],
];
const srcBadge = s => s==="recorded" ? `<span class="pill warn">נרשם בקריאה</span>` : `<span class="pill n">נמדד בבנייה</span>`;
document.querySelector("#recTbl tbody").innerHTML = rowsRec.map(([k,v]) =>
  `<tr><td>${esc(k)}</td><td class="src" style="word-break:break-all">${esc(v==null?"—":v)}</td><td>${srcBadge(M.source==="archive"?"recorded":"measured")}</td></tr>`).join("");
document.getElementById("poolSrc").textContent = M.source === "archive"
  ? "מקור: הערכים נרשמו בקריאת הריצה המקומית."
  : "מקור: הערכים נמדדו בזמן הבנייה מהקובץ המקומי.";

document.querySelector("#chkTbl tbody").innerHTML = M.checklist.map(c => {
  const [txt, cl] = c.ok===true ? ["עבר","badge-ok"] : c.ok===false ? ["נכשל","badge-no"] : ["לבדיקה","badge-wait"];
  return `<tr><td>${esc(c.n)}</td><td>${esc(c.item)}</td><td><span class="${cl}">${txt}</span></td><td class="muted">${esc(c.detail)}</td><td>${srcBadge(c.src)}</td></tr>`;
}).join("");

const poolRows = Object.entries(M.pool || {});
const poolMax = Math.max(1, ...poolRows.map(([,n])=>n));
document.querySelector("#poolTbl tbody").innerHTML =
  poolRows.map(([d,n]) => `<tr><td class="src">${esc(d)}</td><td class="num">${n}</td><td class="num">${(n/M.windows*100).toFixed(1)}%<span class="poolbar"><span style="width:${(n/poolMax*100).toFixed(1)}%"></span></span></td></tr>`).join("") +
  `<tr class="summary-row"><td><b>סך הכול</b></td><td class="num"><b>${poolRows.reduce((a,[,n])=>a+n,0)}</b></td><td class="num">100%</td></tr>`;

/* ---- row detail modal (shared pattern, Stage 1) ---- */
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
    if(e.key === "Tab" && modal.classList.contains("on")){
      const f = [...sheet.querySelectorAll('button:not([disabled]),a[href],input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])')];
      if(!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if(e.shiftKey && document.activeElement === first){ e.preventDefault(); last.focus(); }
      else if(!e.shiftKey && document.activeElement === last){ e.preventDefault(); first.focus(); }
    }
  });
  document.addEventListener("click", e => { const tr = e.target.closest("tr[data-row]"); if(tr) openRow(ROWS[+tr.dataset.row], tr); });
  document.addEventListener("keydown", e => { if(e.key !== "Enter" && e.key !== " ") return; const tr = e.target.closest && e.target.closest("tr[data-row]"); if(tr){ e.preventDefault(); openRow(ROWS[+tr.dataset.row], tr); } });
  window.__rowModalShow = show; window.__rowModalKv = kv; window.__rowModalGrid = grid;
})();

function openRow(r, op){
  if(!r) return;
  const g = r.gate || {};
  const items = [
    ["Block", "<bdi dir=\"ltr\">" + esc(bcode(r)) + "</bdi>"], ["Config", "<bdi dir=\"ltr\">" + esc(ccode(r)) + "</bdi>"], ["Arm", esc(ARM[r.arm] || r.arm)], ["Parent", "<bdi dir=\"ltr\">" + esc(pcode(r.parent || "—")) + "</bdi>"],
    ["Measured", r.measured ? "נמדד" : "ממתין"], ["Eligible", r.measured ? (eligOf(r) ? "כן" : "לא") : "—"],
    ["Verdict", r.measured ? esc(g.verdict || "n/a") : "ממתין"],
    ["Net 0%", r.measured ? money(r.net0) : "—"], ["Parent Net", r.parentNet == null ? "—" : money(r.parentNet)],
    ["Retention vs parent", '<span class="' + retClass(r.retention) + '">' + (r.retention == null ? "—" : pp(r.retention)) + "</span>"],
    ["Paired 95% CI", r.paired ? ci(r.paired) : "—"],
    ["MaxDD", '<span class="' + ddClass(g.maxdd) + '">' + (r.measured ? pp(g.maxdd) : "—") + "</span>"],
    ["Drag / Tail", r.measured ? dragTailHTML(g.drag_tail) : "—"],
    ["Worst window", r.worst == null ? "—" : money(r.worst)],
    ["In sample", money(g.is)], ["Out sample", money(g.oos)],
    ["Retention (CHRON_RET_PCT)", '<span class="' + retClass(g.retention) + '">' + pp(g.retention) + '</span>'],
    ["Nbr (NBR_PCT)", '<span class="' + nbrClass(g.neighbors) + '">' + esc(g.neighbors || "—") + "</span>"],
  ];
  sheet.innerHTML = '<button type="button" class="close">✕ סגירה</button>' +
    '<h3 id="modalTitle"><span class="mono">' + esc(ccode(r)) + '</span> · <span class="mono">' + esc(bcode(r)) + '</span></h3>' +
    '<div class="small">' + esc(ARM[r.arm] || "") + ' · הורה ' + esc(pcode(r.parent || "—")) + '</div>' +
    window.__rowModalKv(items) + window.__rowModalGrid(r.params || {}) +
    '<p class="small" style="margin-top:10px">כל פרמטרי הווריאנט כפי שנרשמו לריצה.</p>';
  window.__rowModalShow(op);
}

/* ---------- pass conditions matrix (section 03, table 2) ---------- */
(function gatesMatrix(){
  var headEl = document.getElementById("gatesHead");
  var bodyEl = document.getElementById("gatesBody");
  var countEl = document.getElementById("gatesCount");
  if(!headEl || !bodyEl) return;
  function nbrNum(r){ var n = parseFloat(((r.gate || {}).neighbors)); return isNaN(n) ? null : n; }
  var ACTIVE_GATES = ["MIN_SAMPLE_N","LOG_SYNC_N","IS_NET_0_USD","OOS_NET_0_USD","NET_0_USD","CHRON_RET_PCT","PARENT_RET_PCT","MAX_DD_PCT","NBR_PCT"];
  function gatePass(r, id){
    if(!r.measured) return null;
    var g = r.gate || {};
    var st = null, legacy = null;
    if(id === "MIN_SAMPLE_N"){ var w = winCount(r); st = w == null ? null : w >= 400; }
    else if(id === "IS_NET_0_USD" || id === "G1"){ legacy = "G1"; st = g.is == null ? null : g.is > 0; }
    else if(id === "OOS_NET_0_USD" || id === "G2"){ legacy = "G2"; st = g.oos == null ? null : g.oos > 0; }
    else if(id === "CHRON_RET_PCT" || id === "G3"){ legacy = "G3"; st = g.retention == null ? null : g.retention >= 50; }
    else if(id === "MAX_DD_PCT" || id === "G4"){ legacy = "G4"; if(g.is != null && g.is > 0) st = g.maxdd == null ? null : g.maxdd <= 25; }
    else if(id === "NBR_PCT" || id === "G6"){ legacy = "G6"; st = nbrNum(r) == null ? null : nbrNum(r) >= 60; }
    else if(id === "NET_0_USD") st = r.net0 == null ? null : r.net0 > 0;
    else if(id === "PARENT_RET_PCT"){
      if(r.parentNet != null && r.parentNet > 0) st = r.retention == null ? null : r.retention >= 50;
      else if(r.retention != null) st = r.retention >= 50;
    }
    else if(id === "LOG_SYNC_N") st = logSyncPass(r);
    else if(id === "ELIG") st = eligOf(r);
    /* Displayed gate values are rounded (MaxDD 25.4% prints as 25%); the recorded
       verdict is computed from exact values, so it overrides a rounded pass. */
    var vd = g.verdict || "";
    if(st === true && (vd === "FAIL(" + id + ")" || (legacy && vd === "FAIL(" + legacy + ")"))) return false;
    return st;
  }
  function gateVal(r, id){
    var g = r.gate || {};
    if(!r.measured) return "—";
    switch(id){
      case "MIN_SAMPLE_N": { var w = winCount(r); return w == null ? "—" : '<bdi dir="ltr">' + w + 'w</bdi>'; }
      case "IS_NET_0_USD": return g.is == null ? "—" : money(g.is);
      case "OOS_NET_0_USD": return g.oos == null ? "—" : money(g.oos);
      case "CHRON_RET_PCT": return pp(g.retention);
      case "MAX_DD_PCT": return pp(g.maxdd);
      case "NBR_PCT": return esc(g.neighbors || "—");
      case "NET_0_USD": return r.net0 == null ? "—" : money(r.net0);
      case "PARENT_RET_PCT": return pp(r.retention);
      case "LOG_SYNC_N": { var s = logSyncOf(r); return s == null ? "—" : '<bdi dir="ltr">' + s.n + 'w · Δ$' + s.diff.toFixed(2) + '</bdi>'; }
    }
    return "—";
  }
  var gates = [
    {id:"MIN_SAMPLE_N", sub:"חלונות שלמים ≥ 400 (300 שניות לחלון)"},
    {id:"LOG_SYNC_N", sub:"903 חלונות שלמים ו-|סכום יומני חלונות − NET_0_USD| ≤ $0.005"},
    {id:"IS_NET_0_USD", sub:"חציון רווח 70% פנימי (200 פיצולים) > $0"},
    {id:"OOS_NET_0_USD", sub:"חציון רווח 30% חיצוני (200 פיצולים) > $0"},
    {id:"NET_0_USD", sub:"סך רווח ב-0% החזר על פני כל 903 החלונות > $0"},
    {id:"CHRON_RET_PCT", sub:"שימור כרונולוגי (30% אחרונים / 70% ראשונים) ≥ 50%"},
    {id:"PARENT_RET_PCT", sub:"שימור Net מול הורה ≥ 50% | בהינתן Net הורה חיובי"},
    {id:"MAX_DD_PCT", sub:"ירידה מקסימלית ≤ 25% | בהינתן IS_NET_0_USD > $0"},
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
    headEl.innerHTML = "<tr><th>תנאי מעבר</th>" + cols.map(function(r){
      return "<th>" + esc(ccode(r)) + "</th>";
    }).join("") + "</tr>";
    var verdictRow = '<tr class="gates-verdict-row"><td class="gate-name">פסק דין<span class="g-sub">כל 9 התנאים יחד (AND)</span></td>' + cols.map(function(r){
      if(!r.measured) return '<td class="g-na">ממתין<span class="g-note">ממתין</span></td>';
      var v = (r.gate || {}).verdict || "n/a";
      var states = ACTIVE_GATES.map(function(id){ return gatePass(r, id); });
      var ok = states.every(function(s){ return s === true; });
      var wait = !ok && states.indexOf(false) === -1;
      var cls = ok ? "g-pass" : wait ? "g-na" : "g-fail";
      var txt = ok ? "עובר" : wait ? "ממתין" : "נכשל";
      return '<td class="' + cls + '">' + esc(v) + '<span class="g-note">' + txt + '</span></td>';
    }).join("") + "</tr>";
    bodyEl.innerHTML = verdictRow + gates.map(function(gt){
      return '<tr><td class="gate-name">' + gt.id + '<span class="g-sub">' + gt.sub + '</span></td>' + cols.map(function(r){
        var st = gatePass(r, gt.id);
        var txt = st === true ? "עובר" : st === false ? "לא עובר" : (gt.id === "MAX_DD_PCT" && r.measured && (r.gate||{}).is != null && (r.gate||{}).is <= 0 ? "GATED" : "—");
        var cls = st === true ? "g-pass" : st === false ? "g-fail" : "g-na";
        return '<td class="' + cls + '">' + gateVal(r, gt.id) + '<span class="g-note">' + txt + '</span></td>';
      }).join("") + "</tr>";
    }).join("");
  }
  window.__renderGates = renderGates;
  renderGates(lastFilteredRows);
  var pc = document.getElementById("promCount4");
  if(pc) pc.textContent = String(ROWS.filter(eligOf).length);
  var pt = document.getElementById("promTotal4");
  if(pt) pt.textContent = String(ROWS.length);
})();

/* ---- §04 account-value chart: TradingView style ---- */
(function eqChart(){
  const S = ROWS.filter(r => r.eq && r.eq.length).map(r => ({
    label: bcode(r) + " " + ccode(r), shortLabel: ccode(r), verdict: (r.gate || {}).verdict || "n/a",
    block: bcode(r), grp: ARM[r.arm] || r.arm, elig: eligOf(r), b0: r.b0 || 0, eq: r.eq }));
  window.renderTVEquityChart({
    boxId: "eqChart4", countId: "eqCount4", shownId: "eqShown4",
    verdictId: "eqVerdict4", groupId: "eqGroup4", legendId: "eqLegend4",
    series: S, totalPlanned: ROWS.length, pool: M.pool,
    defaultColorMode: "grp",
    eligFilterLabel: "זכאיות בלבד",
    emptyHtml: "אין נתוני ערך לפי חלון בבנייה זו — לוגי הריצה לא היו זמינים לבונה."
  });
})();

