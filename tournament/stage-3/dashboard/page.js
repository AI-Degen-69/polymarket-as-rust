
const DATA = __DATA__;
const M = DATA.meta, ROWS = DATA.rows;
/* canonical IDs: block NN-mnemonic (Stage 2 global 44-61, reused here), config NN-letter by order in block */
const BLOCKCANON = {"S2-01a-anchor-and-kelly-prob":[44,"anchor-kelly"],"S2-01b-kelly-ep07-toxic-plateau":[45,"kelly-toxic"],"S2-02a-kelly-ep07-cap100":[46,"kelly-cap100"],"S2-02b-kelly-scale-grid":[47,"kelly-scale"],"S2-02c-kelly-250-c35":[48,"kelly-250"],"S2-03a-nonkelly-price-cutoff-core":[49,"price-core"],"S2-03b1-nonkelly-gamma":[50,"nk-gamma"],"S2-03b2-nonkelly-varfalse":[51,"nk-varoff"],"S2-03b3-nonkelly-g25-varfalse":[52,"nk-g25-varoff"],"S2-04a-small-safe-canary":[53,"canary"],"S2-04b-large-flat-50sh":[54,"flat50"],"S2-04c-vmax100-20sh":[55,"vmax100-20"],"S2-04d-leg1-const-notional":[56,"notional-leg1"],"S2-04e-base35-gamma08":[57,"base35-g08"],"S2-05a-hedge-skew":[58,"hedge-skew"],"S2-05b-ep07-delay0":[59,"ep07-delay0"],"S2-05c-nonkelly-toxic":[60,"nk-toxic"],"S2-05d-maxpair-970k":[61,"maxpair970"]};
const bnum = slug => { const m = BLOCKCANON[slug]; return m ? String(m[0]).padStart(2,"0") : null; };
const bcodeOf = slug => { const m = BLOCKCANON[slug]; return m ? String(m[0]).padStart(2,"0") + "-" + m[1] : slug; };
const bcode = r => bcodeOf(r.block);
const ccode = r => { const m = /^#(\d+)\//.exec(r.id || ""); const n = bnum(r.block); return m && n ? n + "-" + String.fromCharCode(96 + (+m[1])) : r.id; };
const ccodeText = s => { const m = /^(\S+) #(\d+)\//.exec(s || ""); if (!m) return s; const slug = Object.keys(BLOCKCANON).find(k => k.split("-").slice(0,2).join("-") === m[1]) || m[1]; const n = bnum(slug); return n ? n + "-" + String.fromCharCode(96 + (+m[2])) : s; };
const money = v => v==null ? "—" : `<bdi dir="ltr">${v<0?"−$":"+$"}${Math.abs(v).toFixed(2)}</bdi>`;
const plain = v => v==null ? "—" : "$" + v.toFixed(2);
const pp = v => v==null ? "—" : "<bdi dir=\"ltr\">" + v.toFixed(0) + "%</bdi>";
const cls = v => v==null ? "" : v>0 ? "g" : v<0 ? "r" : "";
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const fmtTime = s => (s||"").replace("T"," ").replace("Z"," UTC");

const STATUS_HE = {"READ COMPLETE":"הקריאה הושלמה", "NOT RUN":"לא רץ"};
const statusHe = s => STATUS_HE[s] || s;

document.getElementById("metaline").innerHTML = [
  ["חלונות", M.windows], ["תאריכי UTC", M.dates], ["בלוקים", M.blocks],
  ["מצב", statusHe(M.status)]
].map(([k,v]) => `<span class="chip">${k} <b>${esc(v)}</b></span>`).join("");
document.getElementById("built").textContent = fmtTime(M.built);
document.getElementById("sha").textContent = M.sha;
document.getElementById("srcFooter").textContent = M.source === "archive"
  ? "הערכים נרשמו מהקריאה של 2026-12-11 (record.json), כי לוגי summary.txt חסרים."
  : "הערכים נקראו מ־summary.txt של כל בלוק.";

const sb = document.getElementById("statusBanner");
sb.className = "banner" + (M.status==="READ COMPLETE" ? "" : " warn");
sb.innerHTML = `<div><b>${esc(statusHe(M.status))}.</b> ${esc(M.statusNote)} <b>נעול:</b> המאגר, הרשימה, הדגלים, השערים וכלל ההתקדמות לא משתנים אחרי הסיכום הראשון. בלוק שקרס או נקטע הוא הסיבה היחידה להרצה חוזרת, והיא מריצה את אותה פקודה בדיוק.</div>`;

const approvedRows = ROWS.filter(r => (r.gate || {}).verdict === "APPROVED").length;
document.getElementById("kpis").innerHTML = [
  ["שורות שנמדדו", `<bdi dir="ltr">${M.rows}</bdi>`, `${M.blocks} בלוקים · ${M.windows} חלונות`],
  ["עברו שערי שלב", `<bdi dir="ltr">${M.approved0}</bdi> מתוך <bdi dir="ltr">${M.rows}</bdi>`, "MIN_SAMPLE_N · IS · OOS · CHRON · MaxDD · NBR · LOG"],
  ["התקדמו", `<bdi dir="ltr">${approvedRows}</bdi> מתוך <bdi dir="ltr">${M.rows}</bdi>`, "כל שורה שאושרה · אין תקרה · אין פיינליסט"],
].map(([k,v,s]) => `<div class="kpi"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${esc(s)}</div></div>`).join("");

const TRACK = {
  A: ["מסלול A — קנרית", "מסלול A", "tA", "לא Kelly, עד VMax $25. רק שורות אלה מתאימות לקנרית החיה."],
  B: ["מסלול B — Kelly מוגדל", "מסלול B", "tB", "שורות Kelly, הון $250–$1000. גבול הדיווח של הזנב גדל עם ההון."],
  reserve: ["עתודה למסלול A", "עתודה", "tR", "גודל קבוע VMax $50. מוצג להקשר. אינו מתאים לקנרית החיה."],
  diag: ["אבחון", "אבחון", "tD", "גודל קבוע VMax $100. לתיעוד בלבד."],
};
document.getElementById("trackCards").innerHTML = ["A","B","reserve","diag"].map(t => {
  const [title, short, pillCls, note] = TRACK[t];
  const n = M.rosterByTrack[t], all = M.tracks[t];
  const adv = (M.advance||{}).byTrack ? (M.advance.byTrack[t]||0) : 0;
  const best = ROWS.filter(r => r.track===t && r.stage3).sort((a,b)=>(b.net0??-9e9)-(a.net0??-9e9))[0];
  return `<div class="card ${t==="A"?"trackA":t==="B"?"trackB":"trackR"}">
    <h3>${title}</h3>
    <div class="big">${adv} <span style="font-size:14px;color:var(--dim);font-weight:400">מתקדמים לשלב 4</span></div>
    <div class="small">${all} שורות · ${n} בשם</div>
    <div class="small" style="margin-top:8px">Net הטוב ביותר בשלב 3: ${best?money(best.net0):"—"}</div>
    <div class="small">${note}</div>
  </div>`;
}).join("");

function trackPill(t){
  const p = TRACK[t]; if(!p) return "";
  return `<span class="pill ${p[2]}">${p[1]}</span>`;
}
function verdictPill(v){
  if(!v) return `<span class="pill n">ממתין</span>`;
  const pass = v==="APPROVED";
  const wait = v==="GATED" || v==="N/A";
  return `<span class="pill ${pass?"pass":wait?"warn":"fail"}">${esc(v)}</span>`;
}
function tailPill(r){
  if(!r.stage3) return `<span class="pill n">ממתין</span>`;
  if(r.tail==null) return `<span class="pill n">n/a</span>`;
  const bound = "גבול " + plain(-r.tail);
  if(r.tailFlag==="FLAG") return `<span class="pill warn" title="${esc(bound)}">TAIL-REVIEW</span>`;
  if(r.tailFlag==="PASS") return `<span class="pill pass" title="${esc(bound)}">בתוך הגבול</span>`;
  return `<span class="pill n">לא נמדד</span>`;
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


// Filters
/* ---------- candidate parameter matrix ---------- */
const CAND_DEFAULTS = {
  "VMax":"$50","BaseSize":"20","MaxPair":"980000","KellyHardCap":null,"SliceAlpha":null,
  "Bankroll":"off","Kelly c":"off","Leg1 Cap":"off","Tier 1 Cap":"on","T1 Trigger":"off",
  "Hedge Skew":"1","Gamma":"0.12","Variance":"on","Entry Price":"$0.65","Entry Cut":"120s",
  "Entry Prob":"0.8","Entry Delay":"15s","Min Ticks":"1","Fee Floor":"off","Hysteresis":"0.25",
  "Toxic Spr":"off","Admit Cxl":"off","Toxic USD":"off","Toxic Win":"5000","Flat Tol":"0sh",
  "Cross Loss":"$0.08","Threshold":"$0.015","Window Ms":"1000","Cooldown Ms":"1000",
  "Direction":"on","L2 Edge":"off","L2 Mode":"on-crosses-book","L2 Tau":"off"
};
const CAND_RUN = ["VMax","BaseSize","MaxPair","KellyHardCap","SliceAlpha"];
const CAND_MODEL = ["Bankroll","Kelly c","Leg1 Cap","Tier 1 Cap","T1 Trigger","Hedge Skew","Gamma",
  "Variance","Entry Price","Entry Cut","Entry Prob","Entry Delay","Min Ticks","Fee Floor",
  "Hysteresis","Toxic Spr","Admit Cxl","Toxic USD","Toxic Win","Flat Tol","Cross Loss",
  "Threshold","Window Ms","Cooldown Ms","Direction","L2 Edge","L2 Mode","L2 Tau"];
const CAND_ALL = CAND_RUN.concat(CAND_MODEL);
const CAND_BLOCK_OVR = {
  "S2-02a":{"KellyHardCap":"$100"},
  "S2-04a":{"VMax":"$25","BaseSize":"10"},
  "S2-04b":{"VMax":"$100","BaseSize":"50"},
  "S2-04c":{"VMax":"$100","BaseSize":"20"},
  "S2-04d":{"VMax":"$100","BaseSize":"100"},
  "S2-04e":{"BaseSize":"35"},
  "S2-05d":{"MaxPair":"970000"}
};
const CAND_LABEL_KEYS = {"BK":"Bankroll","c":"Kelly c","EP":"Entry Prob","Px":"Entry Price",
  "Cut":"Entry Cut","γ":"Gamma","g":"Gamma","Var":"Variance","Skew":"Hedge Skew",
  "Delay":"Entry Delay","Tox":"Toxic Spr","Leg1":"Leg1 Cap"};
function parseCandLabel(label){
  const p = {};
  String(label || "").split(/[·|]/).forEach(seg => {
    const m = seg.trim().match(/^(\S+)\s+(.+)$/);
    if(!m) return;
    const k = CAND_LABEL_KEYS[m[1]];
    if(k) p[k] = m[2].trim();
  });
  return p;
}
function candRows(){
  return ROWS.map(r => {
    const p = parseCandLabel(r.label);
    const okey = r.block.split("-").slice(0, 2).join("-");
    Object.assign(p, CAND_BLOCK_OVR[okey] || {});
    const tr = (typeof TRACK !== "undefined" && TRACK[r.track]) ? TRACK[r.track][1] : (r.track || "—");
    const grp = tr + (r.group ? " · " + r.group : "");
    return {g:[bcode(r), ccode(r), grp], p:p, m:!!r.stage3, q:(bcode(r) + " " + ccode(r) + " " + r.block + " " + r.id + " " + (r.label || ""))};
  });
}
const CAND_STICKY = ["סבב/בלוק", "הגדרה", "מסלול/קבוצה"];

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
  const eff = (p, k) => { const v = p[k]; return (v == null || v === "") ? CAND_DEFAULTS[k] : v; };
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
      const hay = (r.g.join(" ") + " " + (r.q || "") + " " +
        CAND_ALL.map(k => eff(r.p, k)).join(" ")).toLowerCase();
      return hay.includes(q);
    });
    const changed = k => shown.some(r => String(eff(r.p, k) ?? "") !== String(CAND_DEFAULTS[k] ?? ""));
    const defined = k => shown.some(r => { const v = eff(r.p, k); return v != null && v !== ""; });
    let cols = CAND_ALL;
    if(chEl.checked) cols = cols.filter(changed);
    if(naEl.checked) cols = cols.filter(defined);
    const head = `<thead><tr>${CAND_STICKY.map((h, i) =>
      `<th class="col-stick-${i + 1}">${esc(h)}</th>`).join("")}${cols.map(k =>
      `<th data-k="${esc(k)}" class="${CAND_RUN.indexOf(k) >= 0 ? "arg-col" : "param-col"}">${esc(k)}</th>`).join("")}<th class="he-col">סטטוס</th></tr></thead>`;
    const defRow = `<tr class="defaults-row">${CAND_STICKY.map((_, i) =>
      `<td class="col-stick-${i + 1}">${i === 0 ? "DEFAULTS" : i === 1 ? "DEFAULTS.json" : "—"}</td>`).join("")}${cols.map(k =>
      cellHTML(k, {})).join("")}<td>—</td></tr>`;
    const body = shown.map(r => `<tr>${r.g.map((v, i) =>
      `<td class="col-stick-${i + 1}">${esc(v)}</td>`).join("")}${cols.map(k =>
      cellHTML(k, r.p)).join("")}<td>${r.m?`<span class="pill pass">נמדד</span>`:`<span class="pill n">ממתין</span>`}</td></tr>`).join("");
    tbl.innerHTML = head + `<tbody>${defRow}${body}</tbody>`;
    cntEl.textContent = `${shown.length} מתוך ${rows.length} שורות · ${cols.length} עמודות פרמטר`;
  }
  qEl.oninput = render; bEl.onchange = render; chEl.onchange = render; naEl.onchange = render;
  render();
})();
function vd3(r){ return r.stage3 ? (((r.gate||{}).verdict) || "n/a") : "PENDING"; }
const bf = document.getElementById("fBlock"), tf = document.getElementById("fTrack"),
      gf = document.getElementById("fGroup");
[...new Set(ROWS.map(r=>r.block))].forEach(b => {
  bf.insertAdjacentHTML("beforeend", `<option value="${esc(b)}">${esc(bcodeOf(b))}</option>`);
});

const tblBody = document.querySelector("#tbl tbody");
function rowHTML(r){
  const g = r.gate || {};
  const ddW = g.maxdd==null?0:Math.min(g.maxdd,100);
  const p = parseCandLabel(r.label || "");
  Object.assign(p, CAND_BLOCK_OVR[r.block.split("-").slice(0,2).join("-")] || {});
  const mod = Object.keys(p).filter(k => String(p[k]) !== String(CAND_DEFAULTS[k]));
  const chips = mod.length ? mod.map(k => '<span class="val-mod" title="' + esc(k) + '">' + esc(k) + ' ' + esc(p[k]) + '</span>').join(" ") : '<span class="val-default">—</span>';
  const v = vd3(r);
  const why = !r.stage3 ? "טרם נמדדה בשלב 3"
    : v === "APPROVED" ? ((r.track === "A" ? "אושרה במסלול A" : "אושרה: כל 7 התנאים עברו") + (r.tailFlag === "FLAG" ? " · TAIL-REVIEW לבדיקה בשלב 4" : ""))
    : "לא קודמה: " + esc(v);
  const ddBar = r.stage3 ? '<span class="mini"><span style="width:' + ddW + '%;background:' + ((g.maxdd||0) > 25 ? '#ef6a6a' : '#56d364') + '"></span></span>' : "";
  return `<tr tabindex="0" data-row="${ROWS.indexOf(r)}">
    <td class="cg-id"><span class="src">${esc(bcode(r))}</span>${TRACK[r.track]?`<span style="display:block;margin-top:2px">${trackPill(r.track)}</span>`:""}</td>
    <td class="num cg-id" style="text-align:start"><bdi dir="ltr">${esc(ccode(r))}</bdi></td>
    <td class="cg-id">${chips}</td>
    <td class="num cg-perf ${r.stage3?cls(r.net0):""}">${r.stage3?money(r.net0):"—"}</td>
    <td class="num cg-perf ${r.stage3?cls(r.net3):""}">${r.stage3?money(r.net3):"—"}</td>
    <td class="num cg-perf">${r.stage3?(r.roi==null?"—":r.roi.toFixed(2)+"%"):"—"}</td>
    <td class="num cg-perf">${r.stage3?pp(r.win):"—"}</td>
    <td class="num cg-perf"><span class="${r.stage3?ddClass(g.maxdd):"c-na"}">${r.stage3?pp(g.maxdd):"—"}</span>${ddBar}</td>
    <td class="num cg-gate"><span class="${r.stage3?retClass(g.retention):"c-na"}">${r.stage3?pp(g.retention):"—"}</span></td>
    <td class="num cg-gate"><span class="${r.stage3?retClass(g.retentionR):"c-na"}">${r.stage3?pp(g.retentionR):"—"}</span></td>
    <td class="num cg-gate"><span class="${r.stage3?nbrClass(g.neighbors):"c-na"}">${r.stage3?esc(g.neighbors||"—"):"—"}</span></td>
    <td class="num dt-cell cg-gate">${r.stage3?dragTailHTML(g.drag_tail):"—"}</td>
    <td class="num cg-perf">${r.worst==null?"—":money(r.worst)}</td>
    <td class="cg-verdict">${tailPill(r)}</td>
    <td class="cg-verdict">${verdictPill(r.stage3?(g.verdict||"n/a"):null)}</td>
    <td class="why cg-verdict">${why}</td></tr>`;
}
function defaultsRowHTML(){
  return '<tr class="defaults-row"><td class="cg-id"><span class="def-badge">DEFAULTS</span></td><td class="cg-id num" style="text-align:start">בסיס</td><td class="cg-id"><span class="val-default">ללא וריאנט — ערכי ברירת מחדל</span></td>' +
    '<td class="num cg-perf c-na">—</td><td class="num cg-perf c-na">—</td><td class="num cg-perf c-na">—</td><td class="num cg-perf c-na">—</td><td class="num cg-perf c-na">—</td>' +
    '<td class="num cg-gate c-na">—</td><td class="num cg-gate c-na">—</td><td class="num cg-gate c-na">—</td><td class="num cg-gate c-na">—</td>' +
    '<td class="num cg-perf c-na">—</td><td class="cg-verdict"><span class="pill n">—</span></td><td class="cg-verdict"><span class="pill n">בסיס</span></td><td class="why cg-verdict">שורת ייחוס קפואה — ערכי DEFAULTS להשוואה; לא נמדדה בשלב 3</td></tr>';
}
var resV3 = "APPROVED";
let lastFilteredRows = ROWS;
function render(){
  const b = bf.value, t = tf.value, gr = gf.value;
  const rows = ROWS.filter(r =>
    (!b || r.block===b) && (!t || r.track===t) &&
    (gr==="roster" ? !!r.group : gr==="ctx" ? !r.group : (!gr || r.group===gr)) && okV3(r));
  tblBody.innerHTML = defaultsRowHTML() + (rows.length ? rows.map(rowHTML).join("") : '<tr><td colspan="16" class="gates-empty">אין הגדרות התואמות לסינון הנוכחי.</td></tr>');
  document.getElementById("count").textContent = rows.length + " מתוך " + ROWS.length + " שורות";
  lastFilteredRows = rows;
  if(window.__renderGates) window.__renderGates(rows);
}
bf.onchange = tf.onchange = gf.onchange = render;
render();

// Run record
const rec = M.record || {};
const recRows = [
  ["קומיט הבנייה", rec.head],
  ["שינוי ה־Rust האחרון", rec.lastRust],
  ["חתימת SHA-256 של הקובץ הבינארי", (M.binary||{}).hash],
  ["זמן הקובץ הבינארי", (M.binary||{}).time],
  ["חתימת קובץ המאגר", rec.poolSha],
  ["חתימת קובץ התכנית", rec.planSha],
  ["שורות במאגר", rec.poolRows],
  ["חלונות במניפסט", rec.manifest],
];
const srcBadge = s => s==="recorded"
  ? `<span class="pill warn">נרשם בקריאה</span>`
  : `<span class="pill n">נמדד בבנייה</span>`;
document.querySelector("#recTbl tbody").innerHTML = recRows.map(([k,v]) =>
  `<tr><td>${esc(k)}</td><td class="src" style="word-break:break-all">${esc(v==null?"—":v)}</td><td>${srcBadge(M.source==="archive"?"recorded":"measured")}</td></tr>`).join("");

const arc = M.source === "archive";
document.getElementById("srcNote").textContent = arc
  ? "בבנייה הזו הדף קרא את record.json, כי לוגי הריצה חסרים. פריטים 1–5 ברשימת הבדיקה, נתוני המאגר והבינארי הם הערכים שנרשמו בקריאה של 2026-12-11. פריטים 6–7 נמדדים בזמן הבנייה."
  : "בבנייה הזו הדף קרא את לוגי הריצה המקומיים. רשימת הבדיקה, המאגר והבינארי נמדדו בזמן הבנייה.";
document.getElementById("poolSrc").textContent = arc
  ? "מקור: הערכים נרשמו בקריאה של 2026-12-11."
  : "מקור: הערכים נמדדו בזמן הבנייה מהקובץ המקומי.";

// Checklist
document.querySelector("#chkTbl tbody").innerHTML = M.checklist.map(c => {
  const [txt, cl] = c.ok===true ? ["עבר","badge-ok"] : c.ok===false ? ["נכשל","badge-no"] : ["לבדיקה","badge-wait"];
  return `<tr><td>${esc(c.n)}</td><td>${esc(c.item)}</td><td><span class="${cl}">${txt}</span></td><td class="muted">${esc(c.detail)}</td><td>${srcBadge(c.src)}</td></tr>`;
}).join("");

// Pool
const poolRows = Object.entries(M.pool);
const poolMax = Math.max(...poolRows.map(([,n])=>n));
document.querySelector("#poolTbl tbody").innerHTML =
  poolRows.map(([d,n]) => `<tr><td class="src">${esc(d)}</td><td class="num">${n}</td><td class="num">${(n/M.windows*100).toFixed(1)}%<span class="poolbar"><span style="width:${(n/poolMax*100).toFixed(1)}%"></span></span></td></tr>`).join("") +
  `<tr class="summary-row"><td><b>סך הכול</b></td><td class="num"><b>${poolRows.reduce((a,[,n])=>a+n,0)}</b></td><td class="num">100%</td></tr>`;


/* cross-stage additions: result filters, charts */
function okV3(r){
  if(!resV3) return true;
  var v = vd3(r);
  if(resV3 === "APPROVED") return v === "APPROVED";
  if(resV3 === "MEASURED") return !!r.stage3;
  if(resV3 === "PENDING") return v === "PENDING";
  return true;
}
function gateIdx3(v){
  if(v === "APPROVED") return 99;
  var m = /G(\d)/.exec(v || "");
  return m ? +m[1] : 0;
}
function survived3(k){ return ROWS.filter(function(r){ return gateIdx3(vd3(r)) > k; }).length; }
function vcol3(r){ var v = vd3(r); return v === "APPROVED" ? "var(--green)" : v === "PENDING" ? "var(--dim)" : "var(--red)"; }

(function strip3(){
  var el = document.getElementById("verdictStrip");
  if(!el) return;
  var approved = ROWS.filter(function(r){ return vd3(r) === "APPROVED"; }).length;
  var pending = ROWS.filter(function(r){ return vd3(r) === "PENDING"; }).length;
  var adv = M.advance || {};
  var cards = [
    { c:"ok", k:"מתקדמים לשלב 4", v:(adv.total ?? approved) + " מתוך " + M.rows, s:"כל שורה שאושרה · ללא תקרת מספר · מסלול B " + (adv.B ?? 0) },
    { c:"warn", k:"TAIL-REVIEW", v:(adv.flagged ?? "—") + " שורות", s:"חריגה מגבול הזנב = בדיקת מנגנון בשלב 4, לא פסילה" },
    { c:"fail", k:"מסלול A", v:(adv.A ?? 0) + " מתקדמים", s:"שתי שורות הקנרית נפסלו ב־MAX_DD_PCT (MaxDD 33% ו־38%). אין קידום עתודה." },
    { c:"info", k:"מוביל Net (דיווח בלבד)", v:money(M.best), s: "<bdi dir=\"ltr\">" + esc(ccodeText(M.bestId || "")) + "</bdi> · אינו פיינליסט" }
  ];
  el.innerHTML = cards.map(function(o){
    return '<div class="vcard ' + o.c + '"><div class="vk"><span>' + o.k + '</span></div><div class="vv">' + o.v + '</div><div class="vs">' + o.s + '</div></div>';
  }).join("");
})();

(function filters3(){
  var box = document.getElementById("resFilters3");
  if(!box) return;
  var counts={APPROVED:ROWS.filter(function(r){return vd3(r)==="APPROVED";}).length,"":ROWS.length,MEASURED:ROWS.filter(function(r){return !!r.stage3;}).length,PENDING:ROWS.filter(function(r){return vd3(r)==="PENDING";}).length};
  var defs = [["APPROVED","הגדרות שאושרו"],["","הכול"],["MEASURED","נמדדו"],["PENDING","ממתינות"]];
  box.innerHTML = defs.map(function(d){
    var active=d[0]===resV3;
    return '<button type="button" class="f-btn' + (active ? " active" : "") + '" aria-pressed="' + active + '" data-v="' + d[0] + '">' + d[1] + ' <span class="f-count">(' + counts[d[0]] + ')</span></button>';
  }).join("");
  box.addEventListener("click", function(e){
    var b = e.target.closest(".f-btn"); if(!b) return;
    box.querySelectorAll(".f-btn").forEach(function(x){ x.classList.remove("active");x.setAttribute("aria-pressed","false"); });
    b.classList.add("active");b.setAttribute("aria-pressed","true");
    resV3 = b.getAttribute("data-v");
    render();
  });
})();

(function charts3(){
  var tipEl = document.getElementById("tip");
  function bindTip(el, html){
    if(!tipEl) return;
    el.style.cursor = "pointer";
    el.addEventListener("mouseenter", function(){ tipEl.innerHTML = html; tipEl.classList.add("on"); });
    el.addEventListener("mousemove", function(e){ tipEl.style.left = (e.clientX + 14) + "px"; tipEl.style.top = (e.clientY + 14) + "px"; });
    el.addEventListener("mouseleave", function(){ tipEl.classList.remove("on"); });
  }
  var tag = document.getElementById("funnelTag3");
  if(tag) tag.textContent = ROWS.filter(function(r){ return vd3(r) === "APPROVED"; }).length + " אושרו";

  // 1. funnel
  (function(){
    var box = document.getElementById("chartFunnel3");
    if(!box) return;
    var steps = [
      { label:"נכנסו למבחן", n:M.rows, c:"var(--blue)", note:"7 בלוקים, 903 חלונות" },
      { label:"עברו רווח IS ו־OOS (IS_NET_0_USD + OOS_NET_0_USD)", n:survived3(2), c:"var(--blue)", note:"נפסלו בתנאי הרווח IS/OOS: " + (M.rows - survived3(2)) },
      { label:"עברו שימור כרונולוגי (CHRON_RET_PCT)", n:survived3(3), c:"var(--teal)", note:"נפסלו בתנאי השימור הכרונולוגי: " + (survived3(2) - survived3(3)) },
      { label:"עברו ירידה מקסימלית (MAX_DD_PCT)", n:survived3(4), c:"var(--teal)", note:"נפסלו בתנאי הירידה המקסימלית: " + (survived3(3) - survived3(4)) },
      { label:"עברו שכנים (NBR_PCT)", n:survived3(6), c:"var(--green)", note:"נפסלו בתנאי השכנים: " + (survived3(4) - survived3(6)) },
      { label:"אושרו — מתקדמים לשלב 4", n:ROWS.filter(function(r){ return vd3(r) === "APPROVED"; }).length, c:"var(--amber)", note:"ללא תקרת מספר · אין פיינליסט בשלב 3 · מועמד אחד ננעל לפני שלב 6" }
    ];
    var W = 520, rowH = 36, H = 12 + steps.length * rowH;
    var svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" width="' + W + '" height="' + H + '">';
    steps.forEach(function(s, i){
      var y = 12 + i * rowH, w = Math.max(120, s.n / M.rows * (W - 20)), x = (W - w) / 2;
      svg += '<g class="fstep3" data-i="' + i + '"><rect x="' + x.toFixed(1) + '" y="' + y + '" width="' + w.toFixed(1) + '" height="26" rx="7" fill="' + s.c + '" opacity="0.2" stroke="' + s.c + '" stroke-width="1.3"/>';
      svg += '<text x="' + (W/2) + '" y="' + (y + 17.5) + '" text-anchor="middle" font-size="11" font-weight="600" fill="var(--ink)">' + s.n + ' · ' + s.label + '</text></g>';
    });
    svg += '</svg>';
    box.innerHTML = svg;
    box.querySelectorAll(".fstep3").forEach(function(g){
      var s = steps[+g.getAttribute("data-i")];
      bindTip(g, "<b>" + s.label + "</b><br>" + s.n + " מתוך " + M.rows + "<br>" + s.note);
    });
  })();

  function starPts(cx, cy, ro, ri){
    var pts = [];
    for(var k = 0; k < 10; k++){
      var a = -Math.PI / 2 + k * Math.PI / 5, rad = (k % 2 === 0) ? ro : ri;
      pts.push((cx + rad * Math.cos(a)).toFixed(1) + "," + (cy + rad * Math.sin(a)).toFixed(1));
    }
    return pts.join(" ");
  }
  function fmtDollar(v){ return (v < 0 ? "−$" : "$") + Math.abs(Math.round(v)); }
  function fmtSignedDollar(v){ return (v < 0 ? "−$" : "+$") + Math.abs(Math.round(v)); }
  var s3Rows = ROWS.filter(function(r){ return r.stage3 && r.net0 != null; });
  var appRows3 = s3Rows.filter(function(r){ return vd3(r) === "APPROVED"; });
  var bestRow3 = (appRows3.length ? appRows3 : s3Rows).slice().sort(function(a,b){ return b.net0 - a.net0; })[0] || null;
  function legendHTML3(id, best){
    var el = document.getElementById(id);
    if(!el) return;
    el.innerHTML =
      '<span><i class="dot g-mark"></i>אושרה</span>' +
      '<span><i class="dot r-mark"></i>נפסלה בשער</span>' +
      (best ? '<span class="star-legend"><svg width="14" height="14" viewBox="-10 -10 20 20" aria-hidden="true"><polygon points="' + starPts(0,0,8.5,3.8) + '" fill="#ffe066" stroke="var(--bg)" stroke-width="1.4"/></svg>התצפית הטובה ביותר (' + esc(ccode(best)) + ')</span>' : '');
  }

  // 2. net0 vs net3 bars: TradingView style with nice ticks & crosshair
  (function(){
    var box = document.getElementById("chartBars3");
    if(!box) return;
    var top = ROWS.filter(function(r){ return r.stage3 && r.net0 != null; }).sort(function(a,b){ return b.net0 - a.net0; });
    var W = 560, rowH = 21, padL = 68, padR = 66, padT = 12, padB = 38, H = padT + top.length * rowH + padB;
    var vals = [0];
    top.forEach(function(r){ vals.push(r.net0, r.net3 || 0); });
    var xSc = window.tvNiceTicks(Math.min.apply(null, vals), Math.max.apply(null, vals), 5, { padFrac: 0.05 });
    var minV = xSc.lo, maxV = xSc.hi, span = (maxV - minV) || 1;
    var X = function(v){ return padL + (v - minV) / span * (W - padL - padR); };
    var x0 = X(0);
    var svg = '<div class="tv-chart-wrap"><svg viewBox="0 0 ' + W + ' ' + H + '" width="100%">';
    svg += '<rect x="' + padL + '" y="' + padT + '" width="' + (W - padL - padR) + '" height="' + (top.length * rowH) + '" fill="#0b0f17"/>';
    xSc.ticks.forEach(function(tv){
      var tx = X(tv), isZero = Math.abs(tv) < 1e-9;
      svg += '<line x1="' + tx.toFixed(1) + '" x2="' + tx.toFixed(1) + '" y1="' + padT + '" y2="' + (padT + top.length * rowH) + '" stroke="' + (isZero?"#334155":"#182234") + '"' + (isZero?' stroke-width="1.2" stroke-dasharray="4 3"':'') + '/>';
      svg += '<text x="' + tx.toFixed(1) + '" y="' + (padT + top.length * rowH + 15) + '" text-anchor="middle" font-size="9.5" fill="#8fa0b6" font-family="var(--mono)">' + window.tvFmtAxisDollar(tv, xSc.step) + '</text>';
    });
    svg += '<line x1="' + padL + '" x2="' + (W - padR) + '" y1="' + (padT + top.length * rowH) + '" y2="' + (padT + top.length * rowH) + '" stroke="#253348"/>';
    svg += '<text x="' + ((padL + W - padR) / 2) + '" y="' + (H - 3) + '" text-anchor="middle" font-size="9.5" fill="#64748b">Net ($)</text>';
    var bar = function(v, color, op, y, h){
      var x1 = Math.min(x0, X(v)), w = Math.abs(X(v) - x0);
      return '<rect x="' + x1.toFixed(1) + '" y="' + y + '" width="' + Math.max(1, w).toFixed(1) + '" height="' + h + '" rx="2.5" fill="' + color + '" opacity="' + op + '"/>';
    };
    top.forEach(function(r, i){
      var y = padT + i * rowH, c = vd3(r) === "APPROVED" ? "#26a69a" : vd3(r) === "PENDING" ? "#64748b" : "#ef5350";
      svg += '<g class="brow3" data-i="' + i + '">';
      svg += '<text x="' + (padL - 7) + '" y="' + (y + 12) + '" text-anchor="end" font-size="9.5" fill="#cbd5e1" font-family="var(--mono)">' + esc(ccode(r)) + '</text>';
      svg += bar(r.net3 || 0, "#2962ff", "0.35", y + 2, 11);
      svg += bar(r.net0, c, "0.94", y + 2, 11);
      svg += '<text x="' + (W - padR + 6) + '" y="' + (y + 12) + '" text-anchor="start" font-size="9.5" fill="#8fa0b6" font-family="var(--mono)">' + fmtSignedDollar(r.net0) + '</text></g>';
    });
    svg += '</svg></div>';
    box.innerHTML = svg;
    window.tvAttachCrosshair(box.querySelector("svg"), { W: W, H: H, pL: padL, pR: padR, pT: padT, pB: padB, xMin: minV, xMax: maxV, noHoriz: true, fmtX: function(v){ return window.tvFmtAxisDollar(v, xSc.step); } });
    box.querySelectorAll(".brow3").forEach(function(g){
      var r = top[+g.getAttribute("data-i")];
      bindTip(g, "<b>" + esc(bcode(r)) + " · " + esc(ccode(r)) + "</b><br>Net 0%: " + money(r.net0) + "<br>Net 3%: " + money(r.net3||0) + "<br>" + esc(vd3(r)));
    });
  })();

  // 3. scatter net0 vs maxdd: TradingView template (right Y-axis + nice ticks + crosshair)
  (function(){
    var box = document.getElementById("chartScatter3");
    if(!box) return;
    var W = 560, H = 310, padL = 18, padR = 64, padT = 18, padB = 40;
    var dds = ROWS.map(function(r){ return (r.gate || {}).maxdd; }).filter(function(v){ return v != null; });
    var maxX = Math.max(75, Math.ceil(Math.max.apply(null, dds.concat([25])) / 25) * 25);
    var nets = ROWS.map(function(r){ return r.net0; }).filter(function(v){ return v != null; });
    var ySc = window.tvNiceTicks(Math.min.apply(null, nets.concat([0])), Math.max.apply(null, nets.concat([0])), 5, { padFrac: 0.06 });
    var minY = ySc.lo, maxY = ySc.hi, spanY = (maxY - minY) || 1;
    var X = function(v){ return padL + Math.min(maxX, Math.max(0, v)) / maxX * (W - padL - padR); };
    var Y = function(v){ return H - padB - (Math.min(maxY, Math.max(minY, v)) - minY) / spanY * (H - padT - padB); };
    var svg = '<div class="tv-chart-wrap"><svg viewBox="0 0 ' + W + ' ' + H + '" width="100%">';
    svg += '<rect x="' + padL + '" y="' + padT + '" width="' + (W - padL - padR) + '" height="' + (H - padT - padB) + '" fill="#0b0f17"/>';
    for(var t = 0; t <= maxX; t += 25){
      svg += '<line x1="' + X(t) + '" x2="' + X(t) + '" y1="' + padT + '" y2="' + (H-padB) + '" stroke="#151e2e"/>';
      svg += '<text x="' + X(t) + '" y="' + (H-padB+15) + '" text-anchor="middle" font-size="9.5" fill="#94a3b8" font-family="var(--mono)">' + t + '%</text>';
    }
    ySc.ticks.forEach(function(yv){
      var isZero = Math.abs(yv) < 1e-9;
      svg += '<line x1="' + padL + '" x2="' + (W-padR) + '" y1="' + Y(yv).toFixed(1) + '" y2="' + Y(yv).toFixed(1) + '" stroke="' + (isZero?"#334155":"#182234") + '"' + (isZero?' stroke-dasharray="4 3"':'') + '/>';
      svg += '<text x="' + (W-padR+7) + '" y="' + (Y(yv)+3.5).toFixed(1) + '" text-anchor="start" font-size="9.5" fill="#8fa0b6" font-family="var(--mono)">' + window.tvFmtAxisDollar(yv, ySc.step) + '</text>';
    });
    var x25 = X(25);
    svg += '<rect x="' + padL + '" y="' + padT + '" width="' + (x25-padL) + '" height="' + (H-padT-padB) + '" fill="#26a69a" opacity="0.06"/>';
    svg += '<line x1="' + x25 + '" x2="' + x25 + '" y1="' + padT + '" y2="' + (H-padB) + '" stroke="#f7931a" stroke-width="1.4" stroke-dasharray="5 3"/>';
    svg += '<text x="' + (x25 + 5) + '" y="' + (padT + 11) + '" font-size="9" font-weight="700" fill="#f7931a">MAX_DD_PCT · 25%</text>';
    svg += '<line x1="' + (W-padR) + '" x2="' + (W-padR) + '" y1="' + padT + '" y2="' + (H-padB) + '" stroke="#253348"/>';
    svg += '<line x1="' + padL + '" x2="' + (W-padR) + '" y1="' + (H-padB) + '" y2="' + (H-padB) + '" stroke="#253348"/>';
    svg += '<text x="' + ((padL + W - padR)/2) + '" y="' + (H - 4) + '" text-anchor="middle" font-size="9.5" fill="#64748b">MaxDD %</text>';
    ROWS.forEach(function(r, i){
      var g = r.gate || {};
      if(!r.stage3 || g.maxdd == null || r.net0 == null || r === bestRow3) return;
      var c = vd3(r) === "APPROVED" ? "#26a69a" : vd3(r) === "PENDING" ? "#64748b" : "#ef5350";
      svg += '<circle class="sp3" data-i="' + i + '" cx="' + X(g.maxdd).toFixed(1) + '" cy="' + Y(r.net0).toFixed(1) + '" r="5" fill="' + c + '" stroke="#0b0f17" stroke-width="1.3" opacity="0.94"/>';
    });
    if(bestRow3 && (bestRow3.gate||{}).maxdd != null && bestRow3.net0 != null){
      var bi = ROWS.indexOf(bestRow3);
      svg += '<polygon class="sp3 star-best" data-i="' + bi + '" points="' + starPts(X(bestRow3.gate.maxdd), Y(bestRow3.net0), 9, 4) + '" fill="#ffe066" stroke="#0b0f17" stroke-width="1.5"/>';
    }
    svg += '</svg></div>';
    box.innerHTML = svg;
    window.tvAttachCrosshair(box.querySelector("svg"), { W: W, H: H, pL: padL, pR: padR, pT: padT, pB: padB, xMin: 0, xMax: maxX, yMin: minY, yMax: maxY, fmtX: function(v){ return v.toFixed(0) + "%"; }, fmtY: function(v){ return window.tvFmtAxisDollar(v, ySc.step); } });
    legendHTML3("legendScatter3", bestRow3);
    box.querySelectorAll(".sp3").forEach(function(c){
      var r = ROWS[+c.getAttribute("data-i")], g = r.gate || {};
      var bTag = r === bestRow3 ? '<span style="color:#b8860b;font-weight:700">★ התצפית הטובה ביותר</span><br>' : '';
      bindTip(c, bTag + "<b>" + esc(bcode(r)) + " · " + esc(ccode(r)) + "</b><br>Net 0%: " + money(r.net0) + "<br>MaxDD: " + g.maxdd + "%<br>שימור: " + (g.retention==null?"—":g.retention + "%") + "<br>" + esc(vd3(r)));
    });
  })();

  // 4. stability IS vs OOS: TradingView template (right Y-axis + nice ticks + crosshair)
  (function(){
    var box = document.getElementById("chartStability3");
    if(!box) return;
    var W = 560, H = 310, padL = 18, padR = 64, padT = 18, padB = 40;
    var pts = ROWS.filter(function(r){ return r.stage3 && (r.gate||{}).is != null && (r.gate||{}).oos != null; });
    var xs = pts.map(function(r){ return r.gate.is; }), ys = pts.map(function(r){ return r.gate.oos; });
    var xSc = window.tvNiceTicks(Math.min.apply(null, xs.concat([0])), Math.max.apply(null, xs.concat([0])), 5, { padFrac: 0.06 });
    var ySc = window.tvNiceTicks(Math.min.apply(null, ys.concat([0])), Math.max.apply(null, ys.concat([0])), 5, { padFrac: 0.06 });
    var minX = xSc.lo, maxX = xSc.hi, spanX = (maxX - minX) || 1;
    var minY = ySc.lo, maxY = ySc.hi, spanY = (maxY - minY) || 1;
    var X = function(v){ return padL + (v - minX) / spanX * (W - padL - padR); };
    var Y = function(v){ return H - padB - (v - minY) / spanY * (H - padT - padB); };
    var svg = '<div class="tv-chart-wrap"><svg viewBox="0 0 ' + W + ' ' + H + '" width="100%">';
    svg += '<rect x="' + padL + '" y="' + padT + '" width="' + (W - padL - padR) + '" height="' + (H - padT - padB) + '" fill="#0b0f17"/>';
    xSc.ticks.forEach(function(xv){
      var isZ = Math.abs(xv) < 1e-9;
      svg += '<line x1="' + X(xv).toFixed(1) + '" x2="' + X(xv).toFixed(1) + '" y1="' + padT + '" y2="' + (H-padB) + '" stroke="' + (isZ?"#334155":"#151e2e") + '"/>';
      svg += '<text x="' + X(xv).toFixed(1) + '" y="' + (H-padB+15) + '" text-anchor="middle" font-size="9.5" fill="#94a3b8" font-family="var(--mono)">' + window.tvFmtAxisDollar(xv, xSc.step) + '</text>';
    });
    ySc.ticks.forEach(function(yv){
      var isZ = Math.abs(yv) < 1e-9;
      svg += '<line x1="' + padL + '" x2="' + (W-padR) + '" y1="' + Y(yv).toFixed(1) + '" y2="' + Y(yv).toFixed(1) + '" stroke="' + (isZ?"#334155":"#182234") + '"' + (isZ?' stroke-dasharray="4 3"':'') + '/>';
      svg += '<text x="' + (W-padR+7) + '" y="' + (Y(yv)+3.5).toFixed(1) + '" text-anchor="start" font-size="9.5" fill="#8fa0b6" font-family="var(--mono)">' + window.tvFmtAxisDollar(yv, ySc.step) + '</text>';
    });
    svg += '<line x1="' + (W-padR) + '" x2="' + (W-padR) + '" y1="' + padT + '" y2="' + (H-padB) + '" stroke="#253348"/>';
    svg += '<line x1="' + padL + '" x2="' + (W-padR) + '" y1="' + (H-padB) + '" y2="' + (H-padB) + '" stroke="#253348"/>';
    svg += '<line x1="' + X(0) + '" y1="' + Y(0) + '" x2="' + X(maxX) + '" y2="' + Y(Math.min(maxY, maxX * 3/7)) + '" stroke="#26a69a" stroke-width="1.2" stroke-dasharray="4 3" opacity="0.75"/>';
    svg += '<text x="' + X(maxX*0.62) + '" y="' + Y(Math.min(maxY, maxX*0.62*3/7)) + '" font-size="9" fill="#26a69a" font-family="var(--mono)">30/70</text>';
    svg += '<text x="' + ((padL + W - padR)/2) + '" y="' + (H - 4) + '" text-anchor="middle" font-size="9.5" fill="#64748b">Net IS · 70% ($)</text>';
    pts.forEach(function(r){
      if(r === bestRow3) return;
      var i = ROWS.indexOf(r), c = vd3(r) === "APPROVED" ? "#26a69a" : vd3(r) === "PENDING" ? "#64748b" : "#ef5350";
      svg += '<circle class="st3" data-i="' + i + '" cx="' + X(r.gate.is).toFixed(1) + '" cy="' + Y(r.gate.oos).toFixed(1) + '" r="4.8" fill="' + c + '" stroke="#0b0f17" stroke-width="1.3" opacity="0.94"/>';
    });
    if(bestRow3 && (bestRow3.gate||{}).is != null && (bestRow3.gate||{}).oos != null){
      var bi2 = ROWS.indexOf(bestRow3);
      svg += '<polygon class="st3 star-best" data-i="' + bi2 + '" points="' + starPts(X(bestRow3.gate.is), Y(bestRow3.gate.oos), 9, 4) + '" fill="#ffe066" stroke="#0b0f17" stroke-width="1.5"/>';
    }
    svg += '</svg></div>';
    box.innerHTML = svg;
    window.tvAttachCrosshair(box.querySelector("svg"), { W: W, H: H, pL: padL, pR: padR, pT: padT, pB: padB, xMin: minX, xMax: maxX, yMin: minY, yMax: maxY, fmtX: function(v){ return window.tvFmtAxisDollar(v, xSc.step); }, fmtY: function(v){ return window.tvFmtAxisDollar(v, ySc.step); } });
    legendHTML3("legendStability3", bestRow3);
    box.querySelectorAll(".st3").forEach(function(c){
      var r = ROWS[+c.getAttribute("data-i")], g = r.gate || {};
      var bTag = r === bestRow3 ? '<span style="color:#b8860b;font-weight:700">★ התצפית הטובה ביותר</span><br>' : '';
      bindTip(c, bTag + "<b>" + esc(bcode(r)) + " · " + esc(ccode(r)) + "</b><br>IS: " + money(g.is) + "<br>OOS: " + money(g.oos) + "<br>" + esc(vd3(r)));
    });
  })();
})();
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
  const p = parseCandLabel(r.label || "");
  if(typeof CAND_BLOCK_OVR !== "undefined") Object.assign(p, CAND_BLOCK_OVR[r.block.split("-").slice(0,2).join("-")] || {});
  const items = [
    ["Block", "<bdi dir=\"ltr\">" + esc(bcode(r)) + "</bdi>"], ["Config", "<bdi dir=\"ltr\">" + esc(ccode(r)) + "</bdi>"],
    ["Track", esc(r.track || "—")], ["Group", esc(r.group ? (r.group + (r.metric ? " · " + r.metric : "")) : "—")],
    ["Verdict", r.stage3 ? esc(g.verdict || "n/a") : "ממתין"],
    ["Net 0%", r.stage3 ? money(r.net0) : "—"], ["Net 3%", r.stage3 ? money(r.net3) : "—"],
    ["ROI", r.roi == null ? "—" : r.roi.toFixed(2) + "%"], ["Win", pp(r.win)],
    ["In sample", money(g.is)], ["Out sample", money(g.oos)],
    ["שימור כרונולוגי", '<span class="' + retClass(g.retention) + '">' + pp(g.retention) + '</span>'],
    ["Retention R", '<span class="' + retClass(g.retentionR) + '">' + pp(g.retentionR) + '</span>'],
    ["MaxDD", '<span class="' + ddClass(g.maxdd) + '">' + (r.stage3 ? pp(g.maxdd) : "—") + "</span>"],
    ["Drag / Tail", r.stage3 ? dragTailHTML(g.drag_tail) : "—"],
    ["Nbr", '<span class="' + nbrClass(g.neighbors) + '">' + esc(g.neighbors || "—") + "</span>"],
    ["Worst window", r.worst == null ? "—" : money(r.worst)],
    ["Tail bound", r.tail == null ? "—" : plain(-r.tail)],
    ["TAIL-REVIEW", esc(r.tailFlag || "—")],
    ["Stage 2 Net / verdict", money(r.s2net) + " · " + esc(r.s2verdict || "—")],
  ];
  sheet.innerHTML = '<button type="button" class="close">✕ סגירה</button>' +
    '<h3 id="modalTitle"><span class="mono">' + esc(ccode(r)) + '</span> · <span class="mono">' + esc(bcode(r)) + '</span></h3>' +
    '<div class="small">' + esc(r.blockName || "") + '</div>' +
    window.__rowModalKv(items) + window.__rowModalGrid(p) +
    '<p class="small" style="margin-top:10px">כל פרמטר שנרשם לשורה הזו בתווית שלה.</p>';
  window.__rowModalShow(op);
}

/* ---------- gates matrix (section 03, table 2) ---------- */
(function gatesMatrix(){
  var headEl = document.getElementById("gatesHead");
  var bodyEl = document.getElementById("gatesBody");
  var countEl = document.getElementById("gatesCount");
  if(!headEl || !bodyEl) return;
  function nbrNum(r){ var n = parseFloat(((r.gate || {}).neighbors)); return isNaN(n) ? null : n; }
  function eqLen(r){ return (r.eq && r.eq.length) ? r.eq.length : null; }
  function logSync(r){
    var eq = r.eq || [];
    if(!eq.length || r.net0 == null) return null;
    return Math.abs(eq[eq.length - 1] - r.net0);
  }
  /* Canonical Stage 3 IDs map onto the recorded gate fields (G1..G6) so an
     older record.json still resolves every condition. */
  function gatePass(r, id){
    if(!r.stage3) return null;
    var g = r.gate || {};
    var failKey = {IS_NET_0_USD:"G1", OOS_NET_0_USD:"G2", CHRON_RET_PCT:"G3", MAX_DD_PCT:"G4", NBR_PCT:"G6"}[id] || id;
    var st = null;
    if(id === "MIN_SAMPLE_N" || id === "MIN_WIN_N"){ var n = eqLen(r); st = n == null ? null : n >= 400; }
    else if(id === "LOG_SYNC_N"){ var ls = logSync(r); var w = eqLen(r); if(ls != null && w != null) st = w === 903 && ls <= 0.005; }
    else if(id === "IS_NET_0_USD" || id === "G1") st = g.is == null ? null : g.is > 0;
    else if(id === "OOS_NET_0_USD" || id === "G2") st = g.oos == null ? null : g.oos > 0;
    else if(id === "CHRON_RET_PCT" || id === "G3") st = g.retention == null ? null : g.retention >= 50;
    else if(id === "MAX_DD_PCT" || id === "G4"){ if(g.is != null && g.is > 0) st = g.maxdd == null ? null : g.maxdd <= 25; }
    else if(id === "NBR_PCT" || id === "G6") st = nbrNum(r) == null ? null : nbrNum(r) >= 60;
    /* Displayed gate values are rounded (MaxDD 25.4% prints as 25%); the recorded
       verdict is computed from exact values, so it overrides a rounded pass. */
    if(st === true && (g.verdict || "") === "FAIL(" + failKey + ")") return false;
    return st;
  }
  /* Verdict and heading counts are derived from the gate values (null never passes);
     the payload verdict string stays as the displayed text. */
  var ACTIVE_GATES = ["MIN_SAMPLE_N","LOG_SYNC_N","IS_NET_0_USD","OOS_NET_0_USD","CHRON_RET_PCT","MAX_DD_PCT","NBR_PCT"];
  function approvedOf(r){ return ACTIVE_GATES.every(function(id){ return gatePass(r, id) === true; }); }
  function gateVal(r, id){
    var g = r.gate || {};
    if(!r.stage3) return "—";
    switch(id){
      case "MIN_SAMPLE_N": var n = eqLen(r); return n == null ? "—" : String(n);
      case "IS_NET_0_USD": case "G1": return g.is == null ? "—" : money(g.is);
      case "OOS_NET_0_USD": case "G2": return g.oos == null ? "—" : money(g.oos);
      case "CHRON_RET_PCT": case "G3": return pp(g.retention);
      case "MAX_DD_PCT": case "G4": return pp(g.maxdd);
      case "NBR_PCT": case "G6": return g.neighbors || "—";
      case "LOG_SYNC_N": var ls = logSync(r); return ls == null ? "—" : "$" + ls.toFixed(3);
    }
    return "—";
  }
  var gates = [
    {id:"MIN_SAMPLE_N", sub:"≥ 400 חלונות שלמים"},
    {id:"LOG_SYNC_N", sub:"903 חלונות · הפרש לוג ≤ $0.005"},
    {id:"IS_NET_0_USD", sub:"חציון IS > $0 · 200 פיצולים"},
    {id:"OOS_NET_0_USD", sub:"חציון OOS > $0 · 903 חלונות"},
    {id:"CHRON_RET_PCT", sub:"שימור ≥ 50% · סדר זמן"},
    {id:"MAX_DD_PCT", sub:"MaxDD ≤ 25% · נקרא רק כש־IS עובר"},
    {id:"NBR_PCT", sub:"Nbr ≥ 60% · שכנים בצעד ציר אחד"}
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
    var verdictRow = '<tr class="gates-verdict-row"><td class="gate-name">פסק דין<span class="g-sub">כל 7 התנאים יחד (AND)</span></td>' + cols.map(function(r){
      var v = vd3(r);
      var ok = approvedOf(r);
      var wait = !ok && ACTIVE_GATES.every(function(id){ return gatePass(r, id) !== false; });
      var cls = ok ? "g-pass" : wait ? "g-na" : "g-fail";
      var txt = ok ? "עובר" : wait ? "ממתין" : "נכשל";
      return '<td class="' + cls + '">' + esc(v) + '<span class="g-note">' + txt + '</span></td>';
    }).join("") + "</tr>";
    bodyEl.innerHTML = verdictRow + gates.map(function(gt){
      return '<tr><td class="gate-name">' + gt.id + '<span class="g-sub">' + gt.sub + '</span></td>' + cols.map(function(r){
        var st = gatePass(r, gt.id);
        var gated = (gt.id === "MAX_DD_PCT" || gt.id === "G4") && r.stage3 && (r.gate||{}).is != null && (r.gate||{}).is <= 0;
        var txt = st === true ? "עובר" : st === false ? "לא עובר" : gated ? "GATED" : "—";
        var cls = st === true ? "g-pass" : st === false ? "g-fail" : "g-na";
        return '<td class="' + cls + '">' + gateVal(r, gt.id) + '<span class="g-note">' + txt + '</span></td>';
      }).join("") + "</tr>";
    }).join("");
  }
  window.__renderGates = renderGates;
  renderGates(lastFilteredRows);
  var pc = document.getElementById("promCount3");
  if(pc) pc.textContent = String(ROWS.filter(approvedOf).length);
  var pt = document.getElementById("promTotal3");
  if(pt) pt.textContent = String(ROWS.length);
})();

/* ---- §04 account-value chart: TradingView style ---- */
(function eqChart(){
  const TRK = {A:"מסלול A", B:"מסלול B", reserve:"עתודה", diag:"אבחון"};
  const S = ROWS.filter(r => r.eq && r.eq.length).map(r => ({
    label: bcode(r) + " " + ccode(r), shortLabel: ccode(r), verdict: (r.gate || {}).verdict || "n/a",
    block: bcode(r), grp: TRK[r.track] || r.track || "—", b0: r.b0 || 0, eq: r.eq }));
  window.renderTVEquityChart({
    boxId: "eqChart3", countId: "eqCount3", shownId: "eqShown3",
    verdictId: "eqVerdict3", groupId: "eqGroup3", legendId: "eqLegend3",
    series: S, totalPlanned: ROWS.length, pool: M.pool,
    defaultColorMode: "grp",
    emptyHtml: "אין נתוני ערך לפי חלון בבנייה זו — לוגי הריצה לא היו זמינים לבונה."
  });
})();

