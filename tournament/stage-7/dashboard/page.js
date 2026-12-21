
const DATA = __DATA__;
const M = DATA.meta, ROWS = DATA.rows;
const G = M.gates;

const bcodeOf = slug => slug;
const bcode = r => r.canonBlock || r.block || "—";
const ccode = r => r.cand || r.id || "—";
const ARM = {lat20:"Ireland delay (20ms)"};
const ROLE = {lead:"ליד מגודר", diagnostic:"אבחון"};
const STATUS_HE = {
  "LOCKED - PRE-REGISTERED": "נעול מראש",
  "RUNNING": "ריצה בעיצומה",
  "READ COMPLETE": "הקריאה הושלמה",
  "INVALID": "פסול"
};
const statusHe = s => STATUS_HE[s] || String(s || "—");

const OUTCOME_HE = {
  PRE_REGISTERED: ["נעול מראש — ממתין לריצה", "warn", "התוכנית נעולה וטרם נמדדה. אין נתוני ריצה."],
  PASS: ["PASS — 46-b מאושר לשלב 8", "pass", "כל ששת השערים עברו. canary-live נשאר נעול."],
  NO_GO: ["NO_GO — אין אישור חי", "fail", "שער האישור המאוחד לא עבר. אין הרחבה ואין כוונון."],
  INVALID: ["פסול — אין מאגר", "fail", "שער מוכנות או שער סשן נכשל. נדרשת הרצה חדשה."]
};
const oc = OUTCOME_HE[M.decisionOutcome] || OUTCOME_HE.PRE_REGISTERED;

const money4 = v => v==null ? "—" : `<bdi dir="ltr">${v<0?"−$":"+$"}${Math.abs(v).toFixed(4)}/w</bdi>`;
const money2 = v => v==null ? "—" : `<bdi dir="ltr">${v<0?"−$":"+$"}${Math.abs(v).toFixed(2)}</bdi>`;
const signedUsd = v => v==null ? "—" : `${v<0?"−$":"+$"}${Math.abs(v).toFixed(2)}`;

function winCount(r){
  if(r.logN != null) return +r.logN;
  if(r.eq && r.eq.length) return r.eq.length;
  return null;
}
function gateMap(r){
  if(M.gateStatus && r.role === "lead"){
    const out = {};
    G.blocking.forEach(k => { out[k] = M.gateStatus[k] == null ? null : M.gateStatus[k] === true; });
    return out;
  }
  const src = r.gates || {};
  const out = {};
  G.blocking.forEach(k => { out[k] = src[k] == null ? null : src[k] === true; });
  return out;
}
function eligOf(r){
  if(!r.measured) return false;
  const gm = gateMap(r);
  return G.blocking.every(k => gm[k] === true);
}
function rowFailReason(r){
  if(!r.measured) return r.note || "ממתין לריצת שלב 7";
  if(r.role === "diagnostic") return "אבחוני בלבד · לא במאגר · לא מקודם";
  const gm = gateMap(r);
  const fails = G.blocking.filter(k => gm[k] === false);
  if(fails.length) return "נכשל: " + fails.join(" · ");
  return eligOf(r) ? "עובר את כל 6 השערים (ללא ויתור)" : "ממתין להשלמת תנאי מעבר";
}

document.getElementById("metaline").innerHTML = [
  ["מצב", statusHe(M.status)],
  ["ליד", "46-b"],
  ["חלונות חיים", M.liveWindows == null ? "—" : String(M.liveWindows)],
  ["שערים", String(G.blocking.length)]
].map(([k,v]) => `<span class="chip">${k} <b>${esc(v)}</b></span>`).join("");
document.getElementById("built").textContent = fmtTime(M.built);
document.getElementById("sha").textContent = M.sha;
document.getElementById("srcFooter").textContent = M.decisionOutcome === "INVALID"
  ? "הדף מציג את מצב הניסיון האחרון: ניסיון 3 נפסל. אף חלון לא נכנס למאגר."
  : "הדף במצב טרום־ריצה. כל המדדים המתוכננים יוצגו לאחר סיום הריצה.";

const sb = document.getElementById("statusBanner");
sb.className = M.decisionOutcome === "INVALID" ? "banner fail" : "banner warn";
sb.innerHTML = `<div><b>${esc(statusHe(M.status))}.</b> ${esc(M.statusNote)}</div>`;

const statusKnowEl = document.getElementById("statusKnowLi");
if(statusKnowEl){
  statusKnowEl.innerHTML = `<span class="pill ${oc[1]}">מצב</span> <b>${esc(oc[0])}.</b> ${esc(oc[2])}`;
}

const passedGates = G.blocking.filter(k => (M.gateStatus || {})[k] === true).length;
document.getElementById("kpis").innerHTML = [
  ["שורות מתוכננות", frac(M.planned, M.planned), M.decisionOutcome === "INVALID" ? "לא הורצו · ניסיון 3 נפסל" : "מתוכנן · טרם נמדד"],
  ["שערים חוסמים", frac(passedGates, G.blocking.length), "3 עברו · S7_LIVE_SESSION נפסל · 2 ממתינים"],
  ["חלונות חיים", M.liveWindows == null ? "—" : String(M.liveWindows), "425w בניסיון 3 נפסלו · לא במאגר"]
].map(([k,v,s]) => `<div class="kpi"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${esc(s)}</div></div>`).join("");

/* ---- 01 parameter matrix ---- */
const CAND_DEFAULTS = {"Bankroll":"off","EP":"0.8","c":"off","Tox":"off","AdmitCxl":"off","Cap":"$300","QueueDecay":"—","Duration":"—","Lat":"40"};
const CAND_ARG = ["Lat","Duration"];
const CAND_COLS = ["Bankroll","EP","c","Tox","AdmitCxl","Cap","QueueDecay","Duration","Lat"];
const CAND_NAMES = {Bankroll:"Bankroll", EP:"Entry Prob", c:"Kelly c", Tox:"Toxic Spr", AdmitCxl:"Admit Cxl", Cap:"KellyHardCap", QueueDecay:"Queue Decay", Duration:"Duration", Lat:"Latency ms"};
const CAND_STICKY = ["מסלול ריצה", "מועמד", "תפקיד"];
function candRows(){
  return ROWS.map(r => ({
    g:[bcode(r), ccode(r), ROLE[r.role] || r.role],
    p:r.params || {},
    m:r.measured,
    q:(bcode(r) + " " + ccode(r) + " " + r.block + " " + (r.sourceId || "") + " " + (ROLE[r.role] || "") + " " + JSON.stringify(r.params || {}))
  }));
}
initCandMatrix({defaults:CAND_DEFAULTS, cols:CAND_COLS, argCols:CAND_ARG, names:CAND_NAMES,
  sticky:CAND_STICKY, rows:candRows(), eff:function(p, k){ return p[k]; }, stickyMode:"auto"});

/* ---- 03 results ---- */
function defaultsRowHTML(){
  return `<tr class="defaults-row">
    <td><span class="def-badge">DEFAULTS</span></td>
    <td class="num" style="text-align:start">בסיס</td>
    <td><span class="val-default">DEFAULTS.json · $50 · EP 0.8 · Tox off</span></td>
    <td class="num c-na">—</td>
    <td class="num c-na">—</td>
    <td class="num c-na">—</td>
    <td class="num c-na">—</td>
    <td class="num c-na">—</td>
    <td><span class="pill n">בסיס</span></td>
    <td><span class="pill n">בסיס</span></td>
    <td class="why">שורת ייחוס קפואה — לא נמדדה בשלב 7</td></tr>`;
}
function rowHTML(r){
  const g = r.gate || {};
  const chips = Object.entries(r.params || {}).map(([k,v]) => '<span class="val-mod" title="' + esc(k) + '">' + esc(k) + ' ' + esc(v) + '</span>').join(" ");
  const why = rowFailReason(r);
  const gm = gateMap(r);
  const verdict = !r.measured
    ? (r.role === "diagnostic" ? '<span class="pill n">אבחוני</span>'
      : (M.decisionOutcome === "INVALID" && r.role === "lead" ? '<span class="pill fail">נפסל</span>' : '<span class="pill n">ממתין</span>'))
    : eligOf(r) ? '<span class="pill pass">PASS (6/6)</span>' : '<span class="pill fail">FAIL</span>';
  const execCell = gm.S7_EXEC_DRY_RUN === false || gm.S7_LIVE_SESSION === false ? '<span class="pill fail">פער</span>'
    : gm.S7_EXEC_DRY_RUN === true && gm.S7_LIVE_SESSION === true ? '<span class="pill pass">תקין</span>'
    : !r.measured ? '<span class="pill n">ממתין</span>'
    : '<span class="pill n">—</span>';
  return `<tr tabindex="0" data-row="${ROWS.indexOf(r)}">
    <td class="cg-id"><span class="src">${esc(bcode(r))}</span></td>
    <td class="cg-id"><span class="src">${esc(ccode(r))}</span></td>
    <td class="cg-id">${chips}</td>
    <td class="num cg-perf">${r.measured ? money2(r.net0) : "—"}</td>
    <td class="num cg-perf">${r.measured ? pp(g.maxdd ?? r.maxdd) : "—"}</td>
    <td class="num cg-perf">${r.measured ? esc(r.fills ?? "—") : "—"}</td>
    <td class="num cg-gate">${r.measured && winCount(r) != null ? `<bdi dir="ltr">${winCount(r)}</bdi>` : "—"}</td>
    <td class="num cg-gate">${r.measured ? money4(r.blockCiLo) : "—"}</td>
    <td class="cg-gate">${execCell}</td>
    <td class="cg-verdict">${verdict}</td>
    <td class="why cg-verdict">${esc(why)}</td></tr>`;
}
initResults({eligOf:eligOf, rowHTML:rowHTML, defaultsRowHTML:defaultsRowHTML, colspan:11,
  initialState:"",
  selects:[{id:"fBlock", fillBlocks:true, test:function(r, v){ return !v || r.block === v; }},
           {id:"fArm", test:function(r, v){ return !v || r.arm === v; }},
           {id:"fRole", test:function(r, v){ return !v || r.role === v; }}],
  buttons:[["","הכול"],["measured","נמדדו"],["pending","ממתינות"]]});

const invalid = M.decisionOutcome === "INVALID";
document.getElementById("verdictStrip").innerHTML = [
  {c:oc[1], k:"מצב השלב", v:esc(oc[0]), s:esc(oc[2])},
  {c:"info", k:"מועמד מגודר", v:"46-b", s:"Cap $100 · 20ms · 345600s · אפס הון אמיתי"},
  {c:invalid ? "fail" : "info", k:"שערים שנמדדו", v:invalid ? `${passedGates}/6 עברו` : frac(0, G.blocking.length),
   s:invalid ? "S7_LIVE_SESSION נפסל · 2 שערים ממתינים" : "כל השערים ממתינים לריצה"},
  {c:"info", k:"מאגר מאוחד", v:"321 + 0", s:invalid ? "שלב 6 קפוא · 425w של ניסיון 3 לא נכנסו" : "שלב 6 קפוא · שלב 7 ממתין"}
].map(o=>`<div class="vcard ${o.c}"><div class="vk"><span>${o.k}</span></div><div class="vv" style="font-size:${String(o.v).length>14?'16px':'24px'}">${o.v}</div><div class="vs">${o.s}</div></div>`).join("");

/* ---- 04 analysis ---- */
document.getElementById("armCards").innerHTML = [
  `<div class="card trackB">
    <h3><bdi dir="ltr">46-b</bdi> · ליד מגודר</h3>
    <div class="big">1 <span style="font-size:13px;color:var(--dim);font-weight:400">מועמד יחיד</span></div>
    <div class="small">Kelly <bdi dir="ltr">$1000</bdi> · <bdi dir="ltr">c = 0.25</bdi> · <bdi dir="ltr">Cap $100</bdi> · <bdi dir="ltr">EP 0.7</bdi></div>
    <div class="small" style="margin-top:8px">Tox <bdi dir="ltr">$0.02</bdi> · QueueDecay conservative · <bdi dir="ltr">20ms</bdi> · <bdi dir="ltr">345600s</bdi></div>
  </div>`,
  `<div class="card trackR">
    <h3>ריצות אבחון</h3>
    <div class="big">3 <span style="font-size:13px;color:var(--dim);font-weight:400">מבודדות</span></div>
    <div class="small"><bdi dir="ltr">toxoff</bdi> · <bdi dir="ltr">ep08</bdi> · <bdi dir="ltr">optimistic</bdi> · <bdi dir="ltr">86400s</bdi> כל אחת</div>
    <div class="small" style="margin-top:8px">לא במאגר · לא מקודם · לא מבטל שער של <bdi dir="ltr">46-b</bdi></div>
  </div>`,
  `<div class="card trackA">
    <h3>מאגר האישור</h3>
    <div class="big" style="font-size:18px"><bdi dir="ltr">BLOCK_CI95_LO_USD_W &gt; $0/w</bdi></div>
    <div class="small"><bdi dir="ltr">321w</bdi> שלב 6 + חלונות חיים · <bdi dir="ltr">K = max(12, round(N/25))</bdi></div>
    <div class="small" style="margin-top:8px"><bdi dir="ltr">10,000</bdi> דגימות · <bdi dir="ltr">seed 20261129+1</bdi> · אפס ויתור</div>
  </div>`
].join("");

const a3 = M.attempt3 || {};
document.getElementById("attempt3Tag").textContent = a3.status || "—";
document.getElementById("attempt3Tbl").querySelector("tbody").innerHTML = a3.windows == null ? "" : [
  ["חלונות שלמים", `<bdi dir="ltr">${a3.windows}</bdi>`],
  ["Net 0%", `${money2(a3.net0)} · <bdi dir="ltr">${signedUsd(a3.netPerW)}/w</bdi>`],
  ["MaxDD", `<bdi dir="ltr">$${Math.abs(a3.maxDdUsd).toFixed(2)} (${a3.maxDdPct}%)</bdi> · peak <bdi dir="ltr">$${a3.peakUsd.toLocaleString('en-US',{minimumFractionDigits:2})}</bdi> (W${a3.peakWindow}) → trough <bdi dir="ltr">$${a3.troughUsd.toFixed(2)}</bdi> (W${a3.troughWindow})`],
  ["Win%", `<bdi dir="ltr">${a3.winPct}%</bdi> (<bdi dir="ltr">${a3.winCount}</bdi> on fills &gt; 0)`],
  ["מיזוגים וסליקה", `PosMerge <bdi dir="ltr">${signedUsd(a3.posMerge)}</bdi> · NegMerge <bdi dir="ltr">$${a3.negMerge.toFixed(2)}</bdi> · Settle <bdi dir="ltr">${signedUsd(a3.settle)}</bdi>`],
  ["Stranded", `<bdi dir="ltr">${a3.strandedW}w</bdi> · <bdi dir="ltr">${signedUsd(a3.strandedPnl)}</bdi>`],
  ["Flattens", `<bdi dir="ltr">${a3.flattens}</bdi>`],
  ["Markouts", `<bdi dir="ltr">MO1s ${a3.mo1s} bps · MO5s ${a3.mo5s} bps</bdi>`],
  ["Kelly", `יציאה מ-warmup ב-<bdi dir="ltr">W${a3.kellyWarmupExitW}</bdi> · <bdi dir="ltr">f_eff ${a3.fEffFrom.toFixed(2)} → ${a3.fEffTo.toFixed(4)}</bdi> · <bdi dir="ltr">V_max $${a3.vmaxFrom} → ~$${a3.vmaxTo}</bdi>`],
  ["עצירות breaker", `<bdi dir="ltr">${esc(a3.breakers)}</bdi>`],
  ["סשן 1 תואם (288w)", `חי <bdi dir="ltr">${signedUsd(a3.session1LiveNet)} (${signedUsd(a3.session1LiveNetPerW)}/w)</bdi> · ריפליי אופליין <bdi dir="ltr">${signedUsd(a3.session1ReplayNet)} (${signedUsd(a3.session1ReplayNetPerW)}/w)</bdi>`]
].map(([k,v]) => `<tr><td>${esc(k)}</td><td>${v}</td></tr>`).join("");
document.getElementById("attempt3Note").textContent = a3.windows == null ? "" :
  "הנתונים מתוך tournament/stage-7/reports/live-paper.md. התוצאות מוצגות לשקיפות בלבד: הסשן נפסל בשער S7_LIVE_SESSION ואינו נכנס למאגר S7_POOLED_CONFIRM.";

document.getElementById("poolTag").textContent = invalid ? "ריק מחלונות חיים · ממתין למועמד 1¢" : "ממתין לריצה";
document.getElementById("poolChart").innerHTML = invalid
  ? '<p class="small">ניסיון 3 נפסל ולכן אף חלון חי לא נכנס למאגר. <bdi dir="ltr">321</bdi> חלונות שלב 6 נשארים קפואים, ומאגר האישור ממתין למועמד <bdi dir="ltr">1¢</bdi> נקי.</p>'
  : '<p class="small">המאגר המאוחד ייבנה אחרי סיום הריצה החיה. הוא יכלול <bdi dir="ltr">321</bdi> חלונות שלב 6 ואת כל חלונות <bdi dir="ltr">46-b</bdi> השלמים, בסדר כרונולוגי. Bootstrap בלוקים שווים ירוץ על <bdi dir="ltr">N</bdi> שיתקבל בפועל.</p>';

/* ---- 05 record ---- */
const rec = M.record || {};
const rowsRec = [
  ["קומיט הבנייה", rec.head, "measured"],
  ["שינוי ה־Rust האחרון", rec.lastRust, "measured"],
  ["חתימת PLAN.md", rec.planSha, "measured"],
  ["עוגן שלב 6", rec.stage6Anchor, "recorded"],
  ["חתימת מאגר שלב 6", rec.stage6PoolSha, "recorded"],
  ["Host", rec.host, "plan"],
  ["שעון", rec.clock, "plan"],
  ["מאגר מאוחד", rec.pooledPlan, "plan"],
  ["אבחונים", rec.diagnostics, "plan"],
  ["דוחות", rec.reports, "plan"],
  ["חתימת הקובץ הבינארי", (M.binary||{}).hash, "plan"],
  ["חתימה נעולה ב־PLAN.md", (M.binary||{}).pinnedHash, "plan"]
];
const srcBadge = s => s==="recorded" ? `<span class="pill warn">נרשם מהמקור</span>` : s==="plan" ? `<span class="pill n">מתוכנן</span>` : `<span class="pill n">נמדד בבנייה</span>`;
document.querySelector("#recTbl tbody").innerHTML = rowsRec.map(([k,v,src]) =>
  `<tr><td>${esc(k)}</td><td class="src" style="word-break:break-all">${esc(v==null?"—":v)}</td><td>${srcBadge(src)}</td></tr>`).join("");

document.getElementById("poolLeadNote").innerHTML = invalid
  ? `שלב <bdi dir="ltr">7</bdi> אינו מוסיף חלונות חיים. ניסיון <bdi dir="ltr">3</bdi> של <bdi dir="ltr">46-b</bdi> נפסל ב-<bdi dir="ltr">425</bdi> חלונות (<bdi dir="ltr">2</bdi> עצירות <code>breaker</code>), ולכן <bdi dir="ltr">321</bdi> חלונות שלב 6 נשארים קפואים בלבד.`
  : `שלב <bdi dir="ltr">7</bdi> טרם אסף חלונות חיים. המאגר המאוחד יחבר <bdi dir="ltr">321</bdi> חלונות שלב 6 עם חלונות <bdi dir="ltr">46-b</bdi> השלמים, לפי סדר כרונולוגי וללא חפיפה.`;

const poolRows = M.poolRows || [];
document.querySelector("#poolTbl tbody").innerHTML = poolRows.length
  ? poolRows.map(p => `<tr><td>${esc(p.source)}</td><td class="num">${p.windows==null?"—":`<bdi dir="ltr">${p.windows}</bdi>`}</td><td class="num">${esc(p.status)}</td></tr>`).join("")
  : '<tr><td colspan="3" class="gates-empty">אין נתוני מאגר עדיין.</td></tr>';

document.querySelector("#chkTbl tbody").innerHTML = (M.checklist || []).map(c => {
  const [txt, cl] = c.ok===true ? ["עבר","badge-ok"] : c.ok===false ? ["נכשל","badge-no"] : ["ממתין","badge-wait"];
  return `<tr><td>${esc(c.n)}</td><td>${esc(c.item)}</td><td><span class="${cl}">${txt}</span></td><td class="muted">${esc(c.detail)}</td><td>${srcBadge(c.src)}</td></tr>`;
}).join("");

/* ---- row detail modal ---- */
initRowModal(openRow);

function openRow(r, op){
  if(!r) return;
  const sheet = document.getElementById("sheet");
  const g = r.gate || {};
  const items = [
    ["מסלול / מועמד", `<bdi dir="ltr">${esc(bcode(r))} · ${esc(ccode(r))}</bdi>`],
    ["תפקיד", `<bdi dir="ltr">${esc(r.role)}</bdi> · ${esc(ROLE[r.role] || "")}`],
    ["רמת דיליי", `<bdi dir="ltr">${esc(ARM[r.arm] || r.arm)}</bdi>`],
    ["Net 0%", r.measured ? money2(r.net0) : "—"],
    ["MaxDD", r.measured ? pp(g.maxdd ?? r.maxdd) : "—"],
    ["Fills / חלונות", r.measured ? `<bdi dir="ltr">${r.fills ?? "—"} / ${winCount(r) ?? "—"}</bdi>` : "—"],
    ["BLOCK_CI95 Lo / Hi", r.measured ? `${money4(r.blockCiLo)} .. ${money4(r.blockCiHi)}` : "—"],
    ["BLOCK_BOOT_POS_PCT", r.measured && r.blockBootPosPct != null ? `<bdi dir="ltr">${r.blockBootPosPct.toFixed(2)}%</bdi>` : "—"],
    ["Win%", r.measured && r.winPct != null ? `<bdi dir="ltr">${r.winPct.toFixed(1)}%</bdi>` : "—"]
  ];
  sheet.innerHTML = '<button type="button" class="close">✕ סגירה</button>' +
    '<h3 id="modalTitle"><span class="mono">' + esc(ccode(r)) + '</span></h3>' +
    '<div class="small"><bdi dir="ltr">' + esc(ARM[r.arm] || "") + '</bdi> · ' + esc(ROLE[r.role] || "") + '</div>' +
    window.__rowModalKv(items) + window.__rowModalGrid(r.params || {}) +
    '<p class="small" style="margin-top:10px">' + esc(r.note || "") + '</p>';
  window.__rowModalShow(op);
}

/* ---- pass conditions matrix (section 03, table 2) ---- */
var ACTIVE_GATES = G.blocking;
var SHORT_GATE = {
  S7_EXEC_DRY_RUN:"dry-run",
  S7_WIRE_LATENCY:"השהיה",
  S7_LIVE_SESSION:"סשן",
  S7_POOLED_CONFIRM:"מאגר",
  S7_RELAYER_SIGNED:"רילאייר",
  S7_FILL_AUDIT:"מילוי"
};
var gates = [
  {id:"S7_EXEC_DRY_RUN", sub:"exit 0 · P50 <= 100us · P99 <= 500us · 0 violations · no live order endpoints"},
  {id:"S7_WIRE_LATENCY", sub:"REST p95 <= 100ms · WS p95 <= 100ms · |clock offset| < 1000ms"},
  {id:"S7_LIVE_SESSION", sub:"345600s · >= 1151 complete windows · session_valid · 0 diff / flatten / breaker"},
  {id:"S7_POOLED_CONFIRM", sub:"321w Stage 6 + live windows · equal-block bootstrap · BLOCK_CI95_LO_USD_W > $0/w"},
  {id:"S7_RELAYER_SIGNED", sub:"signed Deposit Wallet EIP-712 Batch · ABI calldata · Rust CI green"},
  {id:"S7_FILL_AUDIT", sub:"live vs replay fill_ratio · print classification · markouts · no numeric threshold"}
];
function gateVal(r, id){
  if(!r.measured) return "—";
  const v = (r.gateVals || {})[id];
  return v == null ? "—" : v;
}
initGatesMatrix({gates:gates, gatePass:function(r, id){ return gateMap(r)[id]; }, gateVal:gateVal,
  verdictLabel:"כל 6 התנאים יחד (AND)", nullTxt:"ממתין",
  headCell:function(r){ return esc(ccode(r)) + ' <span class="g-sub">' + esc(ROLE[r.role] || r.role) + '</span>'; },
  verdictCell:function(r, states){
    if(r.role === "diagnostic") return '<td class="g-na">אבחוני<span class="g-note">לא הורצה</span></td>';
    if(M.decisionOutcome === "INVALID") return '<td class="g-fail">נפסל<span class="g-note">ניסיון 3 · 425w</span></td>';
    return '<td class="g-na">ממתין<span class="g-note">טרם רץ</span></td>';
  },
  initialRows:function(){ return window.__filteredRows || ROWS; },
  promCountId:"promCount7", promTotalId:"promTotal7",
  promCountFn:function(){ return 0; }});
