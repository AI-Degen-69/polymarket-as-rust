
const DATA = __DATA__;
const M = DATA.meta, ROWS = DATA.rows;
/* canonical IDs: block NN-mnemonic (global 44-61), config NN-letter by order in block */
const BLOCKCANON = {"S2-01a-anchor-and-kelly-prob":[44,"anchor-kelly"],"S2-01b-kelly-ep07-toxic-plateau":[45,"kelly-toxic"],"S2-02a-kelly-ep07-cap100":[46,"kelly-cap100"],"S2-02b-kelly-scale-grid":[47,"kelly-scale"],"S2-02c-kelly-250-c35":[48,"kelly-250"],"S2-03a-nonkelly-price-cutoff-core":[49,"price-core"],"S2-03b1-nonkelly-gamma":[50,"nk-gamma"],"S2-03b2-nonkelly-varfalse":[51,"nk-varoff"],"S2-03b3-nonkelly-g25-varfalse":[52,"nk-g25-varoff"],"S2-04a-small-safe-canary":[53,"canary"],"S2-04b-large-flat-50sh":[54,"flat50"],"S2-04c-vmax100-20sh":[55,"vmax100-20"],"S2-04d-leg1-const-notional":[56,"notional-leg1"],"S2-04e-base35-gamma08":[57,"base35-g08"],"S2-05a-hedge-skew":[58,"hedge-skew"],"S2-05b-ep07-delay0":[59,"ep07-delay0"],"S2-05c-nonkelly-toxic":[60,"nk-toxic"],"S2-05d-maxpair-970k":[61,"maxpair970"]};
const bnum = slug => { const m = BLOCKCANON[slug]; return m ? String(m[0]).padStart(2,"0") : null; };
const bcodeOf = slug => { const m = BLOCKCANON[slug]; return m ? String(m[0]).padStart(2,"0") + "-" + m[1] : slug; };
const bcode = r => bcodeOf(r.block);
const ccode = r => { const m = /^#(\d+)\//.exec(r.id || ""); const n = bnum(r.block); return m && n ? n + "-" + String.fromCharCode(96 + (+m[1])) : r.id; };
const money = v => v==null ? "—" : "<bdi dir=\"ltr\">" + (v<0?"−$":"+$") + Math.abs(v).toFixed(2) + "</bdi>";
const plain = v => v==null ? "—" : "$" + v.toFixed(2);
const pp = v => v==null ? "—" : "<bdi dir=\"ltr\">" + v.toFixed(0) + "%</bdi>";
const cls = v => v==null ? "" : v>0 ? "g" : v<0 ? "r" : "";
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const fmtTime = s => (s||"").replace("T"," ").replace("Z"," UTC");

document.getElementById("metaline").innerHTML = [
  ["חלונות", M.windows], ["תאריכי UTC", M.dates], ["בלוקים", M.blocks],
  ["מצב", "הקריאה הושלמה"]
].map(([k,v]) => `<span class="chip">${k} <b>${v}</b></span>`).join("");
document.getElementById("built").textContent = fmtTime(M.built);
document.getElementById("sha").textContent = M.sha;

document.getElementById("statusBanner").innerHTML =
  `<div><b>הקריאה הושלמה.</b> חמש הגדרות עומדות בכל 6 תנאי המעבר ב־<bdi dir="ltr">0%</bdi> וב־<bdi dir="ltr">3%</bdi> החזר. כל <bdi dir="ltr">18</bdi> הבלוקים מגיעים מהרצת התיקון ב־<code>logs/sweeps/stage2-gatefix/</code>, ואף סף לא זז אחרי הקריאה. <b>קוראים את הפיצולים לפי קבוצה:</b> פיצולי <b>אקראי 70/30</b> מערבבים חלונות ומזינים את <bdi dir="ltr">IS_NET_0_USD / OOS_NET_0_USD</bdi>. פיצול <b>סדר זמן</b> משתמש ב־<bdi dir="ltr">387</bdi> החלונות הראשונים ואז ב־<bdi dir="ltr">166</bdi> האחרונים ומזין את <bdi dir="ltr">CHRON_RET_PCT</bdi>. השימור לא שווה לחלוקת מחוץ למדגם במדגם.</div>`;

document.getElementById("kpis").innerHTML = [
  ["שורות שנמדדו", M.configs, `${M.blocks} בלוקים · <bdi dir="ltr">47</bdi> הגדרות ייחודיות (רשום בלדג'ר)`],
  ["עברו שערי שלב", `<bdi dir="ltr">${M.approved0}</bdi> מתוך <bdi dir="ltr">${M.configs}</bdi>`, "שערי Tier A ב־0% וב־3% החזר · כולן Kelly"],
  ["התקדמו", M.groups ? `<bdi dir="ltr">${M.groups.G1 + M.groups.G2}</bdi> מתוך <bdi dir="ltr">${M.configs}</bdi>` : "—", M.groups ? `${M.groups.G1} עברו שערים · ${M.groups.G2} נבחרו ידנית למעבר` : "לא נרשם בריצה"],
].map(([k,v,s]) => `<div class="kpi"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${s}</div></div>`).join("");

// Run record
const recRows = [
  ["חלונות במאגר", M.windows],
  ["תאריכי UTC", M.dates],
  ["בלוקים", M.blocks],
  ["הגדרות שנמדדו", M.configs],
  ["בלוקי Kelly", M.kellyBlocks],
  ["בלוקים לא Kelly", M.nonKellyBlocks],
  ["אושרו ב־0% החזר", `${M.approved0} מתוך ${M.configs}`],
  ["אושרו ב־3% החזר", `${M.approved3} מתוך ${M.configs}`],
  ["רווח חיובי מחוץ למדגם", `${M.oosPositive} מתוך ${M.configs}`],
  ["תיקיית הריצה", "logs/sweeps/stage2-gatefix/"],
  ["חתימת המקור", M.sha],
  ["נבנה", fmtTime(M.built)],
];
document.querySelector("#recTbl tbody").innerHTML = recRows.map(([k,v]) =>
  `<tr><td>${esc(k)}</td><td class="src">${esc(v==null?"—":v)}</td></tr>`).join("");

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
    const grp = r.group ? (r.group + (r.metric ? " · " + r.metric : "")) : "—";
    /* Stage 2 rows carry no measured flag; a recorded gate verdict is the measured marker. */
    return {g:[bcode(r), ccode(r), grp], p:p, m:!!((r.gate || {}).verdict), q:(bcode(r) + " " + ccode(r) + " " + r.block + " " + r.id + " " + (r.label || ""))};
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
      cellHTML(k, r.p)).join("")}<td>${r.m ? '<span class="pill pass">נמדד</span>' : '<span class="pill n">ממתין</span>'}</td></tr>`).join("");
    tbl.innerHTML = head + `<tbody>${defRow}${body}</tbody>`;
    cntEl.textContent = `${shown.length} מתוך ${rows.length} שורות · ${cols.length} עמודות פרמטר`;
  }
  qEl.oninput = render; bEl.onchange = render; chEl.onchange = render; naEl.onchange = render;
  render();
})();
function vdOf(r){ return ((r.gate||{}).verdict) || "n/a"; }
const blocks = [...new Set(ROWS.map(r=>r.block))];
const vk = Object.keys(M.verdicts).sort((a,b)=>M.verdicts[b]-M.verdicts[a]);

// filters
const bf = document.getElementById("blockFilter"), vf = document.getElementById("verdictFilter"), gf = document.getElementById("groupFilter");
blocks.forEach(b => bf.insertAdjacentHTML("beforeend", `<option value="${esc(b)}">${esc(bcodeOf(b))}</option>`));
vk.forEach(v => vf.insertAdjacentHTML("beforeend", `<option value="${esc(v)}">${esc(v)}</option>`));

const resultCollator=new Intl.Collator(undefined,{numeric:true,sensitivity:"base"});
let sortK="net0", sortDir=-1, lastFilteredRows=ROWS;
const tbl = document.querySelector("#cfg tbody");
const pw = v => v==null ? "—" : "$"+Number(v).toFixed(2);
function chronDetail(g){
  if(!g || g.chron_early_pw==null || g.chron_late_pw==null) return '<span class="chron-detail"><bdi dir="ltr">—</bdi> / <bdi dir="ltr">—</bdi></span>';
  return '<span class="chron-detail"><bdi dir="ltr">'+pw(g.chron_early_pw)+'</bdi> / <bdi dir="ltr">'+pw(g.chron_late_pw)+'</bdi></span>';
}
function retClass(v){ return v==null ? "c-na" : v>=100 ? "c-good" : v>=50 ? "c-ok" : "c-bad"; }
function dragClass(v){ return v==null ? "c-na" : v<=30 ? "c-good" : v<=50 ? "c-ok" : "c-bad"; }
function tailClass(v){ return v==null ? "c-na" : v<=50 ? "c-good" : v<=80 ? "c-ok" : "c-bad"; }
function nbrClass(s){ const v=parseFloat(s); return Number.isFinite(v) ? (v>=60 ? "c-good" : v>=50 ? "c-ok" : "c-bad") : "c-na"; }
function ddClass(v){ return v==null ? "c-na" : v>25 ? "c-bad" : "c-good"; }
function reasonText(r){
  const v=vdOf(r);
  if(r.group==="G2") return "מוביל מדד: "+(r.metric||"");
  if(r.group==="G1") return "עברה את כל 6 תנאי המעבר בשני שערי החזר";
  return v==="NEEDS-OOS" ? "ממתינה ל־OOS" : "לא קודמה: "+v;
}
function dragTailHTML(s){
  if(!s || s==="—") return "—";
  const parts=String(s).replace(/%/g,"").split("/").map(x=>parseFloat(x));
  if(parts.length!==2 || parts.some(isNaN)) return esc(s);
  return '<bdi dir="ltr"><span class="'+dragClass(parts[0])+'">'+parts[0]+'%</span><span class="dt-sep"> / </span><span class="'+tailClass(parts[1])+'">'+parts[1]+'%</span></bdi>';
}
function resolvedSearchText(r){
  const p = parseCandLabel(r.label || "");
  Object.assign(p, CAND_BLOCK_OVR[r.block.split("-").slice(0, 2).join("-")] || {});
  return Object.entries(p).map(([k,v]) => k + " " + v).join(" ");
}
function defaultsRowHTML(){
  return `<tr class="defaults-row">
    <td><span class="def-badge">DEFAULTS</span></td>
    <td class="num" style="text-align:start">בסיס</td>
    <td><span class="val-default">DEFAULTS.json (ללא שינוי)</span></td>
    <td class="num c-na">—</td>
    <td class="num c-na">—</td>
    <td class="num c-na">—</td>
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
    <td class="why">שורת ייחוס קפואה — לא הורצה בשלב 2</td></tr>`;
}
function rowHTML(r){
  const g = r.gate || {}, v = vdOf(r);
  const pass = v==="APPROVED";
  const ddW = g.maxdd==null?0:Math.min(g.maxdd,100);
  const p = parseCandLabel(r.label || "");
  Object.assign(p, CAND_BLOCK_OVR[r.block.split("-").slice(0, 2).join("-")] || {});
  const mod = Object.keys(p).filter(k => String(p[k]) !== String(CAND_DEFAULTS[k]));
  const chips = mod.length ? mod.map(k => '<span class="val-mod" title="' + esc(k) + '">' + esc(k) + ' ' + esc(p[k]) + '</span>').join(" ") : '<span class="val-default">—</span>';
  const why = esc(reasonText(r));
  const ddBar = g.maxdd == null ? "" : '<span class="mini"><span style="width:' + ddW + '%;background:' + (g.maxdd > 25 ? '#ef6a6a' : '#56d364') + '"></span></span>';
  return `<tr tabindex="0" data-row="${ROWS.indexOf(r)}">
    <td class="cg-id"><span class="src">${esc(bcode(r))}</span></td>
    <td class="num cg-id" style="text-align:start"><bdi dir="ltr">${esc(ccode(r))}</bdi></td>
    <td class="cg-id">${chips}</td>
    <td class="num cg-perf ${cls(r.net0)}">${money(r.net0)}</td>
    <td class="num cg-perf ${cls(r.net3)}">${money(r.net3)}</td>
    <td class="num cg-perf">${r.roi==null?"—":r.roi.toFixed(2)+"%"}</td>
    <td class="num cg-perf">${pp(r.win)}</td>
    <td class="num cg-perf"><span class="${ddClass(g.maxdd)}">${pp(g.maxdd)}</span>${ddBar}</td>
    <td class="num cg-perf">${r.deployed==null?"—":money(r.deployed)}</td>
    <td class="num cg-perf">${r.returned==null?"—":money(r.returned)}</td>
    <td class="num cg-perf">${r.equity==null?"—":money(r.equity)}</td>
    <td class="num cg-perf dt-cell">${dragTailHTML(g.drag_tail)}</td>
    <td class="num cg-gate"><span class="${retClass(g.retention)}">${pp(g.retention)}</span>${chronDetail(g)}</td>
    <td class="num cg-gate ${retClass(g.retentionR)}">${pp(g.retentionR)}</td>
    <td class="num cg-gate ${nbrClass(g.neighbors)}">${esc(g.neighbors||"—")}</td>
    <td class="cg-verdict"><span class="pill ${pass?'pass':v==='n/a'?'n':'fail'}">${esc(v)}</span></td>
    <td class="why cg-verdict">${why}</td></tr>`;
}
function syncFilterButtons(){
  var box = document.getElementById("resFilters2");
  if(!box) return;
  box.querySelectorAll(".f-btn").forEach(function(x){
    var active=x.getAttribute("data-v") === resV;
    x.classList.toggle("active",active);
    x.setAttribute("aria-pressed",String(active));
  });
}
function render(){
  const b = bf.value, v = vf.value, gr = gf.value, q = "";
  const rows = ROWS.filter(r => (!b || r.block===b) && (!gr || r.group===gr) && okV(r) &&
    (!v || ((r.gate||{}).verdict||"n/a").includes(v)) &&
    (!q || (ccode(r)+" "+bcode(r)+" "+r.block+" "+r.id+" "+resolvedSearchText(r)+" "+r.blockName+" "+(r.group||"")+" "+(r.metric||"")+" "+(r.label||"")).toLowerCase().includes(q)));
  const val = r => {
    if (sortK === "id") return ccode(r);
    if (sortK === "params") return resolvedSearchText(r);
    if (sortK === "why") return reasonText(r);
    const g = r.gate || {};
    let v = r[sortK]; if (v == null) v = g[sortK];
    if (sortK === "neighbors") { const n = v == null ? NaN : parseFloat(String(v)); return Number.isFinite(n) ? n : null; }
    return v;
  };
  rows.sort((a,b2)=>{ const x=val(a), y=val(b2);
    if(x==null) return 1; if(y==null) return -1;
    return (typeof x==="string" ? resultCollator.compare(String(x),String(y)) : x-y)*sortDir; });
  tbl.innerHTML = defaultsRowHTML() + (rows.length ? rows.map(rowHTML).join("") : '<tr><td colspan="17" class="gates-empty">אין הגדרות התואמות לסינון הנוכחי.</td></tr>');
  document.querySelectorAll("#cfg thead tr:last-child th").forEach(th => {
    if(th.dataset.k===sortK) th.setAttribute("aria-sort",sortDir===1?"ascending":"descending");
    else th.removeAttribute("aria-sort");
  });
  document.getElementById("count").textContent = rows.length + " מתוך " + ROWS.length + " הגדרות";
  lastFilteredRows = rows;
  if(window.__renderGates) window.__renderGates(rows);
}
bf.onchange = render;
vf.onchange = () => { if(vf.value && resV){ resV = ""; syncFilterButtons(); } render(); };
gf.onchange = () => { if(gf.value === "G2" && resV){ resV = ""; syncFilterButtons(); } render(); };
document.querySelectorAll("#cfg thead tr:last-child th").forEach(th => { th.scope="col"; const b=th.querySelector("button"); if(b) { b.setAttribute("aria-description","Sortable"); b.onclick = () => {
  const k = th.dataset.k; sortDir = (k===sortK) ? -sortDir : 1; sortK = k; render();
}; } });
var resV = "APPROVED";
render();


/* cross-stage additions: verdict strip, named roster, result filters, charts */
function okV(r){
  if(!resV) return true;
  var v = vdOf(r);
  if(resV === "APPROVED") return v === "APPROVED";
  if(resV === "measured") return v !== "n/a";
  if(resV === "pending") return v === "n/a";
  return true;
}
function gateIdx(v){
  if(v === "APPROVED") return 99;
  if(v === "NEEDS-OOS") return 3;
  var m = /G(\d)/.exec(v || "");
  return m ? +m[1] : 0;
}
function survived(k){ return ROWS.filter(function(r){ return gateIdx(vdOf(r)) > k; }).length; }

(function strip(){
  var el = document.getElementById("verdictStrip");
  if(!el) return;
  var g1 = ROWS.filter(function(r){ return r.group === "G1"; }).length;
  var g2 = ROWS.filter(function(r){ return r.group === "G2"; }).length;
  var f = {};
  ROWS.forEach(function(r){ var v = vdOf(r); if(v.indexOf("FAIL(") === 0){ var k = v.slice(5, -1); f[k] = (f[k]||0)+1; } });
  var failsTxt = Object.keys(f).sort().map(function(k){ return k + " " + f[k]; }).join(" · ") || "אין";
  var failAll = Object.keys(f).reduce(function(a,k){ return a + f[k]; }, 0);
  var g2fail = ROWS.filter(function(r){ return r.group === "G2" && vdOf(r).indexOf("FAIL(") === 0; }).length;
  var needsOos = ROWS.filter(function(r){ return vdOf(r) === "NEEDS-OOS"; }).length;
  var top = ROWS.filter(function(r){ return r.net0 != null; }).sort(function(a,b){ return b.net0 - a.net0; })[0];
  var cards = [
    { c:"ok", k:"שערי Tier A", v:g1 + " מתוך " + M.configs, s:"אושרו ב־0% וב־3% החזר. קידום ישיר." },
    { c:"info", k:"מובילי מדד", v:String(g2), s:"Net 0%, Net 3%, ROI, שימור, שימור R, שער הזנב. סט נפרד." },
    { c:"fail", k:"לא קודמו", v:String(M.configs - g1 - g2), s:(failAll - g2fail) + " FAIL שלא נבחרו · " + needsOos + " NEEDS-OOS · פירוט כל ה־FAIL: " + failsTxt },
    { c:"info", k:"מוביל הרווח", v: top ? money(top.net0) : "—", s: top ? "<bdi dir=\"ltr\">" + esc(bcode(top)) + " " + esc(ccode(top)) + "</bdi>" + " · Net 0%" : "אין שורה עם Net" }
  ];
    el.innerHTML = cards.map(function(o){
    return '<div class="vcard ' + o.c + '"><div class="vk"><span>' + o.k + '</span></div><div class="vv">' + o.v + '</div><div class="vs">' + o.s + '</div></div>';
  }).join("");
})();

(function filters(){
  var box = document.getElementById("resFilters2");
  if(!box) return;
  var defs = [
    ["APPROVED","הגדרות שאושרו"],
    ["","הכול"],
    ["measured","נמדדו"],
    ["pending","ממתינות"]
  ];
  var counts={APPROVED:ROWS.filter(function(r){return vdOf(r)==="APPROVED";}).length,"":ROWS.length,measured:ROWS.filter(function(r){return vdOf(r)!=="n/a";}).length,pending:ROWS.filter(function(r){return vdOf(r)==="n/a";}).length};
  box.innerHTML = defs.map(function(d){
    var active=d[0]===resV;
    return '<button type="button" class="f-btn' + (active ? " active" : "") + '" aria-pressed="' + active + '" data-v="' + d[0] + '">' + d[1] + ' <span class="f-count">(' + counts[d[0]] + ')</span></button>';
  }).join("");
  box.addEventListener("click", function(e){
    var b = e.target.closest(".f-btn"); if(!b) return;
    resV = b.getAttribute("data-v");
    vf.value = "";
    syncFilterButtons();
    render();
  });
})();

(function charts(){
  var tipEl = document.getElementById("tip");
  function bindTip(el, html){
    if(!tipEl) return;
    el.style.cursor = "pointer";
    el.addEventListener("mouseenter", function(){ tipEl.innerHTML = html; tipEl.classList.add("on"); });
    el.addEventListener("mousemove", function(e){ tipEl.style.left = (e.clientX + 14) + "px"; tipEl.style.top = (e.clientY + 14) + "px"; });
    el.addEventListener("mouseleave", function(){ tipEl.classList.remove("on"); });
  }
  var vcol = function(r){ var v = vdOf(r); return v === "APPROVED" ? "var(--green)" : v.indexOf("FAIL(") === 0 ? (v === "FAIL(G1)" || v === "FAIL(G2)" ? "var(--red)" : "var(--amber)") : "var(--amber)"; };
  var stTxt = function(r){ var v = vdOf(r); return v === "APPROVED" ? "אושרה" : v; };

  var tag = document.getElementById("funnelTag2");
  if(tag) tag.textContent = (ROWS.filter(function(r){ return vdOf(r) === "APPROVED"; }).length) + " אושרו";

  // 1. funnel
  (function(){
    var box = document.getElementById("chartFunnel2");
    if(!box) return;
    var steps = [
      { label:"נכנסו למבחן", n:M.configs, c:"var(--blue)", note:"כל 49 ההגדרות (MIN_SAMPLE_N ≥ 400 מתקיים בכולן)" },
      { label:"עברו רווח IS ו־OOS (IS_NET + OOS_NET)", n:survived(2), c:"var(--blue)", note:"נפסלו ב־IS_NET / OOS_NET: " + (M.configs - survived(2)) },
      { label:"עברו שימור כרונולוגי (CHRON_RET_PCT)", n:survived(3), c:"var(--teal)", note:"לא עברו CHRON_RET_PCT או ללא שימור מדויק: " + (survived(2) - survived(3)) },
      { label:"עברו ירידה מקסימלית (MAX_DD_PCT)", n:survived(4), c:"var(--teal)", note:"נפסלו ב־MAX_DD_PCT: " + (survived(3) - survived(4)) },
      { label:"עברו שכנים (NBR_PCT)", n:survived(6), c:"var(--green)", note:"נפסלו ב־NBR_PCT: " + (survived(4) - survived(6)) + " · " + ROWS.filter(function(r){ return vdOf(r) === "NEEDS-OOS"; }).length + " שורות NEEDS-OOS לא נספרות בעברו CHRON_RET_PCT" },
      { label:"אושרו — קידום", n:ROWS.filter(function(r){ return vdOf(r) === "APPROVED"; }).length, c:"var(--amber)", note:"שורות שעולות לשלב 3 · " + ROWS.filter(function(r){ return vdOf(r) === "NEEDS-OOS"; }).length + " שורות NEEDS-OOS ממתינות" }
    ];
    var W = 520, rowH = 36, H = 12 + steps.length * rowH;
    var svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" width="' + W + '" height="' + H + '">';
    steps.forEach(function(s, i){
      var y = 12 + i * rowH, w = Math.max(120, s.n / M.configs * (W - 20)), x = (W - w) / 2;
      svg += '<g class="fstep2" data-i="' + i + '"><rect x="' + x.toFixed(1) + '" y="' + y + '" width="' + w.toFixed(1) + '" height="26" rx="7" fill="' + s.c + '" opacity="0.2" stroke="' + s.c + '" stroke-width="1.3"/>';
      svg += '<text x="' + (W/2) + '" y="' + (y + 17.5) + '" text-anchor="middle" font-size="11" font-weight="600" fill="var(--ink)">' + s.n + ' · ' + s.label + '</text></g>';
    });
    svg += '</svg>';
    box.innerHTML = svg;
    box.querySelectorAll(".fstep2").forEach(function(g){
      var s = steps[+g.getAttribute("data-i")];
      bindTip(g, "<b>" + s.label + "</b><br>" + s.n + " מתוך " + M.configs + "<br>" + s.note);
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
  var appRows = ROWS.filter(function(r){ return vdOf(r) === "APPROVED" && r.net0 != null; });
  var bestRow = (appRows.length ? appRows : ROWS.filter(function(r){ return r.net0 != null; }))
    .slice().sort(function(a,b){ return b.net0 - a.net0; })[0] || null;
  function legendHTML(id, best){
    var el = document.getElementById(id);
    if(!el) return;
    el.innerHTML =
      '<span><i class="dot g-mark"></i>אושרה</span>' +
      '<span><i class="dot a-mark"></i>נפסלה בתנאי אחר / ממתין</span>' +
      '<span><i class="dot r-mark"></i>נפסלה ב־IS_NET / OOS_NET</span>' +
      (best ? '<span class="star-legend"><svg width="14" height="14" viewBox="-10 -10 20 20" aria-hidden="true"><polygon points="' + starPts(0,0,8.5,3.8) + '" fill="#ffe066" stroke="var(--bg)" stroke-width="1.4"/></svg>התצפית הטובה ביותר (' + esc(ccode(best)) + ')</span>' : '');
  }

  // 2. net0 vs net3 bars: TradingView style with nice ticks & crosshair
  (function(){
    var box = document.getElementById("chartBars2");
    if(!box) return;
    var top = ROWS.filter(function(r){ return r.net0 != null; }).sort(function(a,b){ return b.net0 - a.net0; }).slice(0, 14);
    var W = 560, rowH = 23, padL = 68, padR = 66, padT = 12, padB = 38, H = padT + top.length * rowH + padB;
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
      var y = padT + i * rowH, vd = vdOf(r), c = vd === "APPROVED" ? "#26a69a" : (vd === "FAIL(G1)" || vd === "FAIL(G2)") ? "#ef5350" : "#f7931a";
      svg += '<g class="brow2" data-i="' + i + '">';
      svg += '<text x="' + (padL - 7) + '" y="' + (y + 13) + '" text-anchor="end" font-size="10" fill="#cbd5e1" font-family="var(--mono)">' + esc(ccode(r)) + '</text>';
      svg += bar(r.net3 || 0, "#2962ff", "0.35", y + 3, 12);
      svg += bar(r.net0, c, "0.94", y + 3, 12);
      svg += '<text x="' + (W - padR + 6) + '" y="' + (y + 13) + '" text-anchor="start" font-size="9.5" fill="#8fa0b6" font-family="var(--mono)">' + fmtSignedDollar(r.net0) + '</text></g>';
    });
    svg += '</svg></div>';
    box.innerHTML = svg;
    window.tvAttachCrosshair(box.querySelector("svg"), { W: W, H: H, pL: padL, pR: padR, pT: padT, pB: padB, xMin: minV, xMax: maxV, noHoriz: true, fmtX: function(v){ return window.tvFmtAxisDollar(v, xSc.step); } });
    box.querySelectorAll(".brow2").forEach(function(g){
      var r = top[+g.getAttribute("data-i")];
      bindTip(g, "<b>" + esc(bcode(r)) + " · " + esc(ccode(r)) + "</b><br>Net 0%: " + money(r.net0) + "<br>Net 3%: " + money(r.net3||0) + "<br>" + esc(stTxt(r)));
    });
  })();

  // 3. scatter net0 vs maxdd: TradingView template (right Y-axis + nice ticks + crosshair)
  (function(){
    var box = document.getElementById("chartScatter2");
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
      var isZ = Math.abs(yv) < 1e-9;
      svg += '<line x1="' + padL + '" x2="' + (W-padR) + '" y1="' + Y(yv).toFixed(1) + '" y2="' + Y(yv).toFixed(1) + '" stroke="' + (isZ?"#334155":"#182234") + '"' + (isZ?' stroke-dasharray="4 3"':'') + '/>';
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
      if(g.maxdd == null || r.net0 == null || r === bestRow) return;
      var vd = vdOf(r), c = vd === "APPROVED" ? "#26a69a" : (vd === "FAIL(G1)" || vd === "FAIL(G2)") ? "#ef5350" : "#f7931a";
      svg += '<circle class="sp2" data-i="' + i + '" cx="' + X(g.maxdd).toFixed(1) + '" cy="' + Y(r.net0).toFixed(1) + '" r="5" fill="' + c + '" stroke="#0b0f17" stroke-width="1.3" opacity="0.94"/>';
    });
    if(bestRow && (bestRow.gate||{}).maxdd != null && bestRow.net0 != null){
      var bi = ROWS.indexOf(bestRow);
      svg += '<polygon class="sp2 star-best" data-i="' + bi + '" points="' + starPts(X(bestRow.gate.maxdd), Y(bestRow.net0), 9, 4) + '" fill="#ffe066" stroke="#0b0f17" stroke-width="1.5"/>';
    }
    svg += '</svg></div>';
    box.innerHTML = svg;
    window.tvAttachCrosshair(box.querySelector("svg"), { W: W, H: H, pL: padL, pR: padR, pT: padT, pB: padB, xMin: 0, xMax: maxX, yMin: minY, yMax: maxY, fmtX: function(v){ return v.toFixed(0) + "%"; }, fmtY: function(v){ return window.tvFmtAxisDollar(v, ySc.step); } });
    legendHTML("legendScatter2", bestRow);
    box.querySelectorAll(".sp2").forEach(function(c){
      var r = ROWS[+c.getAttribute("data-i")], g = r.gate || {};
      var bTag = r === bestRow ? '<span style="color:#b8860b;font-weight:700">★ התצפית הטובה ביותר</span><br>' : '';
      bindTip(c, bTag + "<b>" + esc(bcode(r)) + " · " + esc(ccode(r)) + "</b><br>Net 0%: " + money(r.net0) + "<br>MaxDD: " + g.maxdd + "%<br>שימור: " + (g.retention==null?"—":g.retention + "%") + "<br>" + esc(stTxt(r)));
    });
  })();

  // 4. stability IS vs OOS: TradingView template (right Y-axis + nice ticks + crosshair)
  (function(){
    var box = document.getElementById("chartStability2");
    if(!box) return;
    var W = 560, H = 310, padL = 18, padR = 64, padT = 18, padB = 40;
    var pts = ROWS.filter(function(r){ return (r.gate||{}).is != null && (r.gate||{}).oos != null; });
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
    svg += '<line x1="' + X(0) + '" y1="' + Y(0) + '" x2="' + X(maxX) + '" y2="' + Y(Math.min(maxY, maxX * 166/387)) + '" stroke="#26a69a" stroke-width="1.2" stroke-dasharray="4 3" opacity="0.75"/>';
    svg += '<text x="' + X(maxX*0.62) + '" y="' + Y(Math.min(maxY, maxX*0.62*166/387)) + '" font-size="9" fill="#26a69a" font-family="var(--mono)">30/70</text>';
    svg += '<text x="' + ((padL + W - padR)/2) + '" y="' + (H - 4) + '" text-anchor="middle" font-size="9.5" fill="#64748b">Net IS · 387 חלונות ($)</text>';
    pts.forEach(function(r){
      if(r === bestRow) return;
      var i = ROWS.indexOf(r), vd = vdOf(r), c = vd === "APPROVED" ? "#26a69a" : (vd === "FAIL(G1)" || vd === "FAIL(G2)") ? "#ef5350" : "#f7931a";
      svg += '<circle class="st2" data-i="' + i + '" cx="' + X(r.gate.is).toFixed(1) + '" cy="' + Y(r.gate.oos).toFixed(1) + '" r="4.8" fill="' + c + '" stroke="#0b0f17" stroke-width="1.3" opacity="0.94"/>';
    });
    if(bestRow && (bestRow.gate||{}).is != null && (bestRow.gate||{}).oos != null){
      var bi2 = ROWS.indexOf(bestRow);
      svg += '<polygon class="st2 star-best" data-i="' + bi2 + '" points="' + starPts(X(bestRow.gate.is), Y(bestRow.gate.oos), 9, 4) + '" fill="#ffe066" stroke="#0b0f17" stroke-width="1.5"/>';
    }
    svg += '</svg></div>';
    box.innerHTML = svg;
    window.tvAttachCrosshair(box.querySelector("svg"), { W: W, H: H, pL: padL, pR: padR, pT: padT, pB: padB, xMin: minX, xMax: maxX, yMin: minY, yMax: maxY, fmtX: function(v){ return window.tvFmtAxisDollar(v, xSc.step); }, fmtY: function(v){ return window.tvFmtAxisDollar(v, ySc.step); } });
    legendHTML("legendStability2", bestRow);
    box.querySelectorAll(".st2").forEach(function(c){
      var r = ROWS[+c.getAttribute("data-i")], g = r.gate || {};
      var bTag = r === bestRow ? '<span style="color:#b8860b;font-weight:700">★ התצפית הטובה ביותר</span><br>' : '';
      bindTip(c, bTag + "<b>" + esc(bcode(r)) + " · " + esc(ccode(r)) + "</b><br>IS: " + money(g.is) + "<br>OOS: " + money(g.oos) + "<br>" + esc(stTxt(r)));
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
  const g = r.gate || {}, v = vdOf(r);
  const p = parseCandLabel(r.label || "");
  Object.assign(p, CAND_BLOCK_OVR[r.block.split("-").slice(0,2).join("-")] || {});
  const items = [
    ["Block", "<bdi dir=\"ltr\">" + esc(bcode(r)) + "</bdi>"], ["Config", "<bdi dir=\"ltr\">" + esc(ccode(r)) + "</bdi>"], ["Group", esc(r.group ? (r.group + (r.metric ? " · " + r.metric : "")) : "—")],
    ["Verdict", esc(v)],
    ["Net 0%", money(r.net0)], ["Net 3%", money(r.net3)],
    ["ROI", r.roi == null ? "—" : r.roi.toFixed(2) + "%"], ["Win", pp(r.win)],
    ["In sample", money(g.is)], ["Out sample", money(g.oos)],
    ["Retention (CHRON_RET_PCT)", '<span class="' + retClass(g.retention) + '">' + pp(g.retention) + '</span>'],
    ["Retention R", '<span class="' + retClass(g.retentionR) + '">' + pp(g.retentionR) + '</span>'],
    ["Chron early / late per window", esc(pw(g.chron_early_pw)) + " / " + esc(pw(g.chron_late_pw))],
    ["MaxDD (MAX_DD_PCT)", '<span class="' + ddClass(g.maxdd) + '">' + pp(g.maxdd) + "</span>"],
    ["Drag / Tail", dragTailHTML(g.drag_tail)],
    ["Nbr (NBR_PCT)", '<span class="' + nbrClass(g.neighbors) + '">' + esc(g.neighbors || "—") + "</span>"],
    ["Deployed", plain(r.deployed)], ["Returned", plain(r.returned)], ["Equity end", plain(r.equity)],
  ];
  sheet.innerHTML = '<button type="button" class="close">✕ סגירה</button>' +
    '<h3 id="modalTitle"><span class="mono">' + esc(ccode(r)) + '</span> · <span class="mono">' + esc(bcode(r)) + '</span></h3>' +
    '<div class="small">' + esc(r.blockName || "") + (r.group ? " · " + esc(r.group) + (r.metric ? " · " + esc(r.metric) : "") : "") + '</div>' +
    window.__rowModalKv(items) + window.__rowModalGrid(p) +
    '<p class="small" style="margin-top:10px">כל פרמטר שנרשם לשורה הזו ב־<code>summary.txt</code>.</p>';
  window.__rowModalShow(op);
}

/* ---------- pass conditions matrix (section 03, table 2) ---------- */
(function gatesMatrix(){
  var headEl = document.getElementById("gatesHead");
  var bodyEl = document.getElementById("gatesBody");
  var countEl = document.getElementById("gatesCount");
  if(!headEl || !bodyEl) return;
  function nbrNum(r){ var n = parseFloat(((r.gate || {}).neighbors)); return isNaN(n) ? null : n; }
  function winCount(r){
    var g = r.gate || {};
    if(g.is_windows != null && g.oos_windows != null) return (+g.is_windows) + (+g.oos_windows);
    return M.windows != null ? +M.windows : null;
  }
  var ACTIVE_GATES = ["MIN_SAMPLE_N","IS_NET_0_USD","OOS_NET_0_USD","CHRON_RET_PCT","MAX_DD_PCT","NBR_PCT"];
  function gatePass(r, id){
    var g = r.gate || {};
    var st = null;
    var legacy = null;
    if(id === "MIN_SAMPLE_N"){
      var w = winCount(r);
      st = w == null ? null : w >= 400;
    } else if(id === "IS_NET_0_USD" || id === "G1"){
      legacy = "G1";
      st = g.is == null ? null : g.is > 0;
    } else if(id === "OOS_NET_0_USD" || id === "G2"){
      legacy = "G2";
      st = g.oos == null ? null : g.oos > 0;
    } else if(id === "CHRON_RET_PCT" || id === "G3"){
      legacy = "G3";
      st = g.retention == null ? null : g.retention >= 50;
    } else if(id === "MAX_DD_PCT" || id === "G4"){
      legacy = "G4";
      if(g.is != null && g.is > 0) st = g.maxdd == null ? null : g.maxdd <= 25;
    } else if(id === "NBR_PCT" || id === "G6"){
      legacy = "G6";
      st = nbrNum(r) == null ? null : nbrNum(r) >= 60;
    }
    /* Displayed gate values are rounded (MaxDD 25.4% prints as 25%); the recorded
       verdict is computed from exact values, so it overrides a rounded pass. */
    var vd = g.verdict || "";
    if(st === true && (vd === "FAIL(" + id + ")" || (legacy && vd === "FAIL(" + legacy + ")"))) return false;
    return st;
  }
  /* Verdict and heading counts are derived from the 6 active conditions (null never passes);
     the payload verdict string stays as the displayed text. */
  function approvedOf(r){ return ACTIVE_GATES.every(function(id){ return gatePass(r, id) === true; }); }
  function gateVal(r, id){
    var g = r.gate || {};
    switch(id){
      case "MIN_SAMPLE_N": { var w = winCount(r); return w == null ? "—" : '<bdi dir="ltr">' + w + 'w</bdi>'; }
      case "IS_NET_0_USD": return g.is == null ? "—" : money(g.is);
      case "OOS_NET_0_USD": return g.oos == null ? "—" : money(g.oos);
      case "CHRON_RET_PCT": return pp(g.retention);
      case "MAX_DD_PCT": return pp(g.maxdd);
      case "NBR_PCT": return esc(g.neighbors || "—");
    }
    return "—";
  }
  var gates = [
    {id:"MIN_SAMPLE_N", sub:"חלונות שלמים ≥ 400 (300 שניות לחלון)"},
    {id:"IS_NET_0_USD", sub:"חציון רווח 70% פנימי (200 פיצולים) > $0"},
    {id:"OOS_NET_0_USD", sub:"חציון רווח 30% חיצוני (200 פיצולים) > $0"},
    {id:"CHRON_RET_PCT", sub:"שימור כרונולוגי (30% אחרונים / 70% ראשונים) ≥ 50%"},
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
    var verdictRow = '<tr class="gates-verdict-row"><td class="gate-name">פסק דין<span class="g-sub">כל 6 התנאים יחד (AND) · 0% החזר</span></td>' + cols.map(function(r){
      var v = vdOf(r);
      var ok = approvedOf(r);
      var wait = !ok && ACTIVE_GATES.every(function(id){ return gatePass(r, id) !== false; });
      var cls = ok ? "g-pass" : wait ? "g-na" : "g-fail";
      var txt = ok ? "עובר" : wait ? "ממתין" : "נכשל";
      return '<td class="' + cls + '">' + esc(v) + '<span class="g-note">' + txt + '</span></td>';
    }).join("") + "</tr>";
    bodyEl.innerHTML = verdictRow + gates.map(function(gt){
      return '<tr><td class="gate-name"><span class="mono">' + gt.id + '</span><span class="g-sub">' + gt.sub + '</span></td>' + cols.map(function(r){
        var st = gatePass(r, gt.id);
        var cls = st === true ? "g-pass" : st === false ? "g-fail" : "g-na";
        var txt = st === true ? "עובר" : st === false ? "לא עובר"
          : (gt.id === "MAX_DD_PCT" && (r.gate||{}).is != null && (r.gate||{}).is <= 0 ? "GATED" : "—");
        return '<td class="' + cls + '">' + gateVal(r, gt.id) + '<span class="g-note">' + txt + '</span></td>';
      }).join("") + "</tr>";
    }).join("");
  }
  window.__renderGates = renderGates;
  renderGates(lastFilteredRows);
  var pc = document.getElementById("promCount2");
  if(pc) pc.textContent = String(ROWS.filter(approvedOf).length);
  var pt = document.getElementById("promTotal2");
  if(pt) pt.textContent = String(ROWS.length);
})();

/* ---- §04 account-value chart: TradingView style ---- */
(function eqChart(){
  const S = ROWS.filter(r => r.eq && r.eq.length).map(r => ({
    label: bcode(r) + " " + ccode(r), shortLabel: ccode(r), verdict: (r.gate || {}).verdict || "n/a",
    block: bcode(r), grp: r.group || "ללא קבוצה", b0: r.b0 || 0, eq: r.eq }));
  window.renderTVEquityChart({
    boxId: "eqChart2", countId: "eqCount2", shownId: "eqShown2",
    verdictId: "eqVerdict2", groupId: "eqGroup2", legendId: "eqLegend2",
    series: S, totalPlanned: ROWS.length,
    defaultColorMode: "grp",
    emptyHtml: "אין נתוני ערך לפי חלון בבנייה זו — לוגי הריצה לא היו זמינים לבונה."
  });
})();

