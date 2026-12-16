/* Shared stage-dashboard page script (architecture review C5).
   Loaded before each stage script (stages 2-6). Stage 1 opts out with an
   empty PAGE_JS fragment because its script is bespoke. The helpers below
   were identical copies in every stage script. The init* functions are the
   shared implementations of the 01 parameter matrix, the 03 results glue,
   the gates matrix assembly, and the row modal. Stage logic (eligOf, gate
   thresholds, result columns, charts) stays in each stage script and is
   passed in as callbacks. Note: Stage 6 declares its own ddClass after this
   script loads (threshold from M.gates), overriding the shared one. */
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const money = v => v==null ? "—" : `<bdi dir="ltr">${v<0?"−$":"+$"}${Math.abs(v).toFixed(2)}</bdi>`;
const pp = v => v==null ? "—" : "<bdi dir=\"ltr\">" + v.toFixed(0) + "%</bdi>";
const ci = p => p==null ? "" : `<bdi dir="ltr">${Math.round(p.lo)}…${Math.round(p.hi)}</bdi>`;
/* In RTL, two numbers in one run swap order. Isolate each number and keep the Hebrew word between them. */
const frac = (a,b) => `<bdi dir="ltr">${a}</bdi> מתוך <bdi dir="ltr">${b}</bdi>`;
const cls = v => v==null ? "" : v>0 ? "g" : v<0 ? "r" : "";
const fmtTime = s => (s||"").replace("T"," ").replace("Z"," UTC");
function fmtDollar(v){ return (v < 0 ? "−$" : "$") + Math.abs(Math.round(v)); }
function retClass(v){ return v==null ? "c-na" : v>=100 ? "c-good" : v>=50 ? "c-ok" : "c-bad"; }
function nbrClass(s){ const v=parseFloat(s); return Number.isFinite(v) ? (v>=60 ? "c-good" : v>=50 ? "c-ok" : "c-bad") : "c-na"; }
function ddClass(v){ return v==null ? "c-na" : v>25 ? "c-bad" : "c-good"; }
function dragClass(v){ return v==null ? "c-na" : v<=30 ? "c-good" : v<=50 ? "c-ok" : "c-bad"; }
function tailClass(v){ return v==null ? "c-na" : v<=50 ? "c-good" : v<=80 ? "c-ok" : "c-bad"; }

/* ---- 01 parameter matrix ----
   cfg: {defaults, cols, argCols, names?, sticky, rows, eff?, effMode?,
         searchExtra?(r, eff), stickyMode?} */
function initCandMatrix(cfg){
  const tbl = document.getElementById("candMatrix");
  if(!tbl) return;
  const qEl = document.getElementById("cmQ"), bEl = document.getElementById("cmBlock");
  const chEl = document.getElementById("cmChanged"), naEl = document.getElementById("cmHideNA");
  const cntEl = document.getElementById("cmCount");
  const rows = cfg.rows;
  const blocks = [...new Set(rows.map(r => r.g[0]))];
  bEl.innerHTML = '<option value="">כל הבלוקים</option>' +
    blocks.map(b => `<option value="${esc(b)}">${esc(b)}</option>`).join("");
  const eff = cfg.eff || ((p, k) => { const v = p[k]; return (v == null || v === "") ? cfg.defaults[k] : v; });
  const isOn = v => { const s = String(v).toLowerCase(); return s === "true" || s === "on" || s === "yes"; };
  const isOff = v => { const s = String(v).toLowerCase(); return s === "false" || s === "off"; };
  function cellHTML(k, p){
    const v = eff(p, k);
    if(v == null || v === "") return `<td class="cell-na" data-k="${esc(k)}"></td>`;
    const s = String(v);
    if(isOn(s)) return `<td data-k="${esc(k)}"><span class="v val-on">on</span></td>`;
    if(isOff(s)) return `<td data-k="${esc(k)}"><span class="v val-off">off</span></td>`;
    const d = cfg.defaults[k];
    const mod = d == null || String(d) !== s;
    return `<td data-k="${esc(k)}"><span class="v${mod ? " val-mod" : ""}">${esc(s)}</span></td>`;
  }
  function render(){
    const q = (qEl.value || "").trim().toLowerCase(), b = bEl.value;
    const shown = rows.filter(r => {
      if(b && r.g[0] !== b) return false;
      if(!q) return true;
      let hay = r.g.join(" ") + " " + (r.q || "");
      if(cfg.searchExtra) hay += " " + cfg.searchExtra(r, eff);
      return hay.toLowerCase().includes(q);
    });
    const changed = cfg.effMode === "fallback"
      ? k => shown.some(r => String(eff(r.p, k) ?? "") !== String(cfg.defaults[k] ?? ""))
      : k => shown.some(r => { const v = eff(r.p, k); return v != null && v !== "" && String(v) !== String(cfg.defaults[k] ?? ""); });
    const defined = k => shown.some(r => { const v = eff(r.p, k); return v != null && v !== ""; });
    let cols = cfg.cols;
    if(chEl.checked) cols = cols.filter(changed);
    if(naEl.checked) cols = cols.filter(defined);
    const head = `<thead><tr>${cfg.sticky.map((h, i) =>
      `<th class="col-stick-${i + 1}">${esc(h)}</th>`).join("")}${cols.map(k =>
      `<th data-k="${esc(k)}" class="${cfg.argCols.indexOf(k) >= 0 ? "arg-col" : "param-col"}">${cfg.names ? esc(cfg.names[k]) : esc(k)}</th>`).join("")}<th class="he-col">סטטוס</th></tr></thead>`;
    const defRow = `<tr class="defaults-row">${cfg.sticky.map((_, i) =>
      `<td class="col-stick-${i + 1}">${i === 0 ? "DEFAULTS" : i === 1 ? "DEFAULTS.json" : "—"}</td>`).join("")}${cols.map(k =>
      cellHTML(k, cfg.defaults)).join("")}<td>—</td></tr>`;
    const body = shown.map(r => `<tr>${r.g.map((v, i) =>
      `<td class="col-stick-${i + 1}">${cfg.stickyMode === "auto" && (i < 2 || /^[A-Za-z]/.test(v)) ? `<bdi dir="ltr">${esc(v)}</bdi>` : esc(v)}</td>`).join("")}${cols.map(k =>
      cellHTML(k, r.p)).join("")}<td>${r.m ? `<span class="pill pass">נמדד</span>` : `<span class="pill n">ממתין</span>`}</td></tr>`).join("");
    tbl.innerHTML = head + `<tbody>${defRow}${body}</tbody>`;
    cntEl.textContent = `${shown.length} מתוך ${rows.length} שורות · ${cols.length} עמודות פרמטר`;
  }
  qEl.oninput = render; bEl.onchange = render; chEl.onchange = render; naEl.onchange = render;
  render();
}

/* ---- 03 results glue (stages 4-6) ----
   cfg: {eligOf, rowHTML, defaultsRowHTML, colspan, initialState,
         selects:[{id, test(r, value), fillBlocks?}], buttons:[[value, label], ...]} */
function initResults(cfg){
  const tblBody = document.querySelector("#tbl tbody");
  cfg.selects.forEach(s => {
    s.el = document.getElementById(s.id);
    if(s.fillBlocks){
      [...new Set(ROWS.map(r => r.block))].forEach(b => s.el.insertAdjacentHTML("beforeend", `<option value="${esc(b)}">${esc(bcodeOf(b))}</option>`));
    }
    s.el.onchange = render;
  });
  let stateFilter = cfg.initialState;
  function okState(r){
    if(stateFilter === "measured") return r.measured;
    if(stateFilter === "pending") return !r.measured;
    if(stateFilter === "eligible") return cfg.eligOf(r);
    return true;
  }
  function render(){
    const rows = ROWS.filter(r => cfg.selects.every(s => s.test(r, s.el.value)) && okState(r));
    tblBody.innerHTML = cfg.defaultsRowHTML() + (rows.length ? rows.map(cfg.rowHTML).join("") : '<tr><td colspan="' + cfg.colspan + '" class="gates-empty">אין הגדרות התואמות לסינון הנוכחי.</td></tr>');
    document.getElementById("count").textContent = rows.length + " מתוך " + ROWS.length + " הגדרות";
    window.__filteredRows = rows;
    if(window.__renderGates) window.__renderGates(rows);
  }
  document.getElementById("resFilters").innerHTML = cfg.buttons
    .map(([v,t]) => {
      const count = v === "eligible" ? ROWS.filter(cfg.eligOf).length : v === "" ? ROWS.length : v === "measured" ? ROWS.filter(r => r.measured).length : ROWS.filter(r => !r.measured).length;
      const act = v === stateFilter;
      return `<button type="button" class="f-btn${act ? " active" : ""}" aria-pressed="${act}" data-v="${v}">${t} <span class="f-count">(${count})</span></button>`;
    }).join("");
  document.getElementById("resFilters").addEventListener("click", e => {
    const btn = e.target.closest(".f-btn"); if(!btn) return;
    document.querySelectorAll("#resFilters .f-btn").forEach(x => { x.classList.remove("active"); x.setAttribute("aria-pressed", "false"); });
    btn.classList.add("active"); btn.setAttribute("aria-pressed", "true"); stateFilter = btn.getAttribute("data-v"); render();
  });
  render();
}

/* ---- pass conditions matrix assembly ----
   cfg: {gates, gatePass, gateVal, verdictLabel, verdictCell(r, states),
         cellNote?(gt, r, st, defTxt), cellOverride?(gt, r, st),
         headCell?(r), gateNameHtml?(gt), nullTxt?, initialRows(),
         promCountId?, promTotalId?, promCountFn?} */
function initGatesMatrix(cfg){
  var headEl = document.getElementById("gatesHead");
  var bodyEl = document.getElementById("gatesBody");
  var countEl = document.getElementById("gatesCount");
  if(!headEl || !bodyEl) return;
  var nullTxt = cfg.nullTxt || "—";
  function renderGates(cols){
    cols = cols || ROWS;
    if(countEl) countEl.textContent = cols.length + " מתוך " + ROWS.length + " עמודות";
    if(!cols.length){
      headEl.innerHTML = "<tr><th>תנאי מעבר</th></tr>";
      bodyEl.innerHTML = '<tr><td class="gates-empty">אין הגדרות התואמות לסינון הנוכחי.</td></tr>';
      return;
    }
    var headCell = cfg.headCell || function(r){ return esc(ccode(r)); };
    headEl.innerHTML = "<tr><th>תנאי מעבר</th>" + cols.map(function(r){
      return "<th>" + headCell(r) + "</th>";
    }).join("") + "</tr>";
    var gateNameHtml = cfg.gateNameHtml || function(gt){ return gt.id + '<span class="g-sub">' + gt.sub + '</span>'; };
    var verdictRow = '<tr class="gates-verdict-row"><td class="gate-name">פסק דין<span class="g-sub">' + cfg.verdictLabel + '</span></td>' + cols.map(function(r){
      var states = cfg.gates.map(function(gt){ return cfg.gatePass(r, gt.id); });
      return cfg.verdictCell(r, states);
    }).join("") + "</tr>";
    bodyEl.innerHTML = verdictRow + cfg.gates.map(function(gt){
      return '<tr><td class="gate-name">' + gateNameHtml(gt) + '</td>' + cols.map(function(r){
        var st = cfg.gatePass(r, gt.id);
        if(cfg.cellOverride){
          var ov = cfg.cellOverride(gt, r, st);
          if(ov) return ov;
        }
        var txt = st === true ? "עובר" : st === false ? "לא עובר" : nullTxt;
        if(cfg.cellNote){
          var note = cfg.cellNote(gt, r, st, txt);
          if(note) txt = note;
        }
        var cls = st === true ? "g-pass" : st === false ? "g-fail" : "g-na";
        return '<td class="' + cls + '">' + cfg.gateVal(r, gt.id) + '<span class="g-note">' + txt + '</span></td>';
      }).join("") + "</tr>";
    }).join("");
  }
  window.__renderGates = renderGates;
  renderGates(cfg.initialRows());
  if(cfg.promCountId){
    var pc = document.getElementById(cfg.promCountId);
    if(pc) pc.textContent = String(cfg.promCountFn());
  }
  if(cfg.promTotalId){
    var pt = document.getElementById(cfg.promTotalId);
    if(pt) pt.textContent = String(ROWS.length);
  }
}

/* ---- row detail modal ---- */
function initRowModal(openRow){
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
}
