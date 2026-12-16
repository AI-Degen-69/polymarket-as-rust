
const D = __DATA__;
document.getElementById('metaSw').textContent = D.meta.sweeps;
document.getElementById('metaCfg').textContent = D.meta.configs;
const SW = D.sweeps, P = D.meta.pkeys, VV = D.meta.pvals, IDS = D.meta.sweep_ids, BAR = D.meta.bar;
const BUCKET = D.meta.bucket;
const CFG = D.configs.map(a => ({
  si:a[0], id:a[1], rank:a[2], net0:a[3], w:a[4], d:a[5], roi:a[6], drag:a[7], tail:a[8],
  nbr:a[9], b:BUCKET[a[10]], p:Object.fromEntries(Object.entries(a[11]).map(([k,v])=>[P[+k], VV[v]])),
  dep:a[12], eq:a[13], dd:a[14], ddp:a[15], romad:a[16], romadPct:a[17], eqs:a[18], b0:a[19]
}));
CFG.forEach(c => { c.droi = c.roi - SW[c.si].base.roi; c.tailDrop = SW[c.si].base.tail - c.tail; });
/* canonical IDs: block NN-mnemonic (global 01-43), config NN-letter by order in block */
const BLOCKSHORT = ["bank-frac","slice-a010","slice-a035","kcap100","kcap600","gamma-var","spread-hyst","entry-price","entry-prob","cross-loss","leadlag-thr","leadlag-cd","hedge-skew","tier1-trig","toxic-spread","toxic-usd","toxic-flat","leg2-cross","k-gamma","shares5-v50","shares10-v50","shares35-v50","shares50-v100","shares10-v25","shares20-v100","notional10","notional20","notional35","notional50","notional-grid","k-bank-lo","k-bank-hi","k-fine-frac","k-entry-price","k-varprob","syn-price-var","syn-gamma-price","maxpair960","maxpair970","maxpair990","k-toxic-leg2","k-ep07-toxic","k-ep07-cap100"];
const pad2 = n => String(n).padStart(2, "0");
const sweepNum = slug => { const m = /^S1-(\d+)-/.exec(slug || ""); return m ? +m[1] : null; };
/* Block numbers come from the source sweep ID, never from record position,
   so a reordered ledger rebuild keeps the same canonical IDs. */
const canonBlock = i => { const n = sweepNum(IDS[i]); const num = n == null ? i + 1 : n; const short = BLOCKSHORT[num - 1]; return short == null ? String(IDS[i] || i) : pad2(num) + "-" + short; };
const cfgLetter = n => String.fromCharCode(96 + n);
const canonSlug = slug => { const n = sweepNum(slug); const short = n == null ? null : BLOCKSHORT[n - 1]; return short == null ? slug : pad2(n) + "-" + short; };
const canonCfgSlug = (slug, hashId) => { const m = /^#(\d+)\//.exec(hashId || ""); const b = /^S1-(\d+)-/.exec(slug || ""); return m && b ? pad2(+b[1]) + "-" + cfgLetter(+m[1]) : hashId; };
CFG.forEach(c => { const m = /^#(\d+)\//.exec(c.id || ""); if (m) { c.rawId = c.id; c.id = pad2(sweepNum(IDS[c.si]) ?? (c.si + 1)) + "-" + cfgLetter(+m[1]); } });
const AX = D.axes.map(a => ({
  si:a[0], axis:a[1], col:a[2], best:a[3], bestD:a[4], spread:a[5], label:a[6], verdict:a[7],
  ledMat:a[8], ledSweet:a[9], sizing:a[10], interior:a[11], flat:a[12], single:a[13],
  curve:a[14].map(c=>({v:c[0], m:c[1], n:c[2], d:c[3]}))
}));
const F = D.flags;
const cfgOf = i => CFG.filter(c => c.si === i);

/* ---------- format ---------- */
const bdi = s => `<bdi dir="ltr">${s}</bdi>`;
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
function money(x, dp=4){ if(x==null||isNaN(x)) return '—'; const s=x>=0?'+':'−'; return bdi(`${s}$${Math.abs(x).toFixed(dp)}`); }
function usd(x, dp=2){ if(x==null||isNaN(x)) return '—'; return bdi(`${x<0?'−':''}$${Math.abs(x).toFixed(dp)}`); }
function pct(x, dp=1){ if(x==null||isNaN(x)) return '—'; return bdi(`${x>0?'+':''}${x.toFixed(dp)}%`); }
function dragClass(v){ return v==null ? "c-na" : v<=30 ? "c-good" : v<=50 ? "c-ok" : "c-bad"; }
function tailClass(v){ return v==null ? "c-na" : v<=50 ? "c-good" : v<=80 ? "c-ok" : "c-bad"; }
function dragTxt(c){ return `<bdi dir="ltr"><span class="${dragClass(c.drag)}">${c.drag}%</span><span class="dt-sep"> / </span><span class="${tailClass(c.tail)}">${c.tail}%</span></bdi>`; }
function ppGap(v){ return bdi(`${v>0?'+':v<0?'−':''}${Math.abs(v).toFixed(2)}pp`); }
function romadTxt(x){ if(x==null||isNaN(x)) return '—'; return bdi(`${x>0?'+':''}${x.toFixed(2)}`); }
function romadColor(x){ return x==null?'var(--muted)':x>0?'var(--green)':'var(--red)'; }
function romadCell(c){
  const unit = `<span style="color:${romadColor(c.romad)}">${romadTxt(c.romad)}</span>`;
  if(c.romadPct==null) return unit;
  return `${unit} <span class="small" title="ROMAD באחוזים (Kelly, מול שיא ההון)">${bdi('pct '+(c.romadPct>0?'+':'')+c.romadPct.toFixed(2))}</span>`;
}
const BADGE = {material:'<span class="badge b-mat">✓ מעל הרף</span>', risk:'<span class="badge b-risk">◑ בקרת סיכון</span>',
               below:'<span class="badge b-below">✕ מתחת לבסיס</span>', noise:'<span class="badge b-noise">· רעש</span>'};
const COLOR = {material:'var(--green)', risk:'var(--amber)', below:'var(--red)', noise:'var(--grey)'};

/* ---------- family ---------- */
function family(id){
  if(/nonkelly/.test(id)) return 'Non-Kelly';
  if(/kelly/.test(id)) return 'Kelly';
  if(/const-notional/.test(id)) return 'Const-Notional';
  if(/synergy/.test(id)) return 'Synergy';
  if(/maxpair/.test(id)) return 'MaxPair';
  return 'Parameters';
}
const FAMC = {'Kelly':'var(--f1)','Non-Kelly':'var(--f2)','Const-Notional':'var(--f3)','Synergy':'var(--f4)','MaxPair':'var(--f5)','Parameters':'var(--f6)'};
if (window.self !== window.top) {
  document.documentElement.classList.add('embedded');
}


/* ---------- promoted configurations: the rows that cleared the stage ---------- */
const PROM_ROWS = CFG.filter(c => c.tail <= SW[c.si].base.tail + 5 && c.d >= BAR)
                     .sort((a, b) => b.d - a.d || b.net0 - a.net0);

/* ---------- KPIs (section 03 summary tiles) ---------- */
(function kpis(){
  const total = CFG.length;
  const passed = PROM_ROWS.length;
  const failed = total - passed;
  const top = CFG.slice().sort((a2, b2) => b2.net0 - a2.net0)[0];
  const topId = top ? ('<bdi dir="ltr">' + shortSweep(top.si) + ' ' + top.id + '</bdi>') : '—';
  const cards = [
    {c:'ok',  k:'עברו את השלב', v:`<bdi dir="ltr">${passed}</bdi> מתוך <bdi dir="ltr">${total}</bdi>`, s:'מסננת שלב 1: Δ לחלון מעל הרף והזנב בתוך 5pp מהבסיס'},
    {c:'info',k:'נשלחו לשלב 2', v:`<bdi dir="ltr">${D.meta.promoted ?? '—'}</bdi>`, s:D.meta.promoted == null ? 'לא נרשם ב־build_data.py' : `<bdi dir="ltr">${D.meta.promotedA}</bdi> Tier A · <bdi dir="ltr">${D.meta.promotedB}</bdi> Tier B`},
    {c:'fail',k:'לא עברו', v:`<bdi dir="ltr">${failed}</bdi>`, s:'מתחת לרף או מחוץ לתחום הזנב'},
    {c:'info',k:'מוביל הרווח', v:top ? usd(top.net0) : '—', s:top ? `${topId} · Net 0%` : 'אין שורה מדודה'}
  ];
  const el = document.getElementById('verdictStrip');
  if(el) el.innerHTML = cards.map(o => `<div class="vcard ${o.c}"><div class="vk"><span>${o.k}</span></div><div class="vv">${o.v}</div><div class="vs">${o.s}</div></div>`).join('');
  const hk = document.getElementById('kpis');
  if(hk) hk.innerHTML = [
    ['שורות שנמדדו', `<bdi dir="ltr">${total}</bdi>`, `${D.meta.sweeps} בלוקים · ${D.meta.windows} חלונות באיחוד`],
    ['עברו את השלב', `<bdi dir="ltr">${passed}</bdi> מתוך <bdi dir="ltr">${total}</bdi>`, `${new Set(PROM_ROWS.map(c=>c.si)).size} בלוקים סיפקו עוברות · ממבחן המסננת בלבד`],
    ['נשלחו לשלב 2', `<bdi dir="ltr">${D.meta.promoted ?? '—'}</bdi>`, D.meta.promoted == null ? 'לא נרשם ב־build_data.py' : `${D.meta.promotedA} Tier A · ${D.meta.promotedB} Tier B`]
  ].map(([k,v,s]) => `<div class="kpi"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${s}</div></div>`).join('');
})();


/* ---------- hide empty ROMAD columns ---------- */
const ROMAD_COLS = {'#tbl':[6,7]};
function hideRomadCols(){
  if(D.meta.has_romad) return;
  Object.entries(ROMAD_COLS).forEach(([sel,cols])=>{
    const t = document.querySelector(sel);
    if(!t) return;
    cols.forEach(n=>{
      const th = t.querySelector('thead tr th:nth-child('+n+')');
      if(th) th.style.display = 'none';
      t.querySelectorAll('tbody tr td:nth-child('+n+')').forEach(td=>{ td.style.display = 'none'; });
    });
  });
}

function shortSweep(i){
  return canonBlock(i);
}

/* ---------- sweeps bar ---------- */
let barMode = 'd', barWin = 300;
(function romadAvail(){
  if(D.meta.has_romad) return;
  const b = document.getElementById('segRomad');
  if(b){ b.dataset.b = 'med'; b.textContent = 'Δ חציוני'; }
  const rn = document.getElementById('romadNote');
  if(rn) rn.innerHTML = '<b>ROMAD חסר בדף הזה.</b> ה־<bdi dir="ltr">MaxDD</bdi> מגיע מ־<span class="mono">drawdown.json</span>, והקובץ לא היה קיים בזמן הבנייה. לכן עמודות <bdi dir="ltr">MaxDD</bdi> ו־<bdi dir="ltr">ROMAD</bdi> ריקות. להריץ <span class="mono">drawdown.py</span> ואז <span class="mono">build_data.py</span>. עד אז הכפתור השני מציג את הדלתא החציונית של כל בלוק, שמחושבת מהלוג עצמו.';
})();
(function initBarWin(){
  const wins = [...new Set(SW.map(s=>s.W))].sort((a,b)=>b-a);
  if(!wins.includes(barWin)) barWin = wins[0];
  const segW = document.getElementById('segW');
  segW.innerHTML = wins.map(w=>`<button data-w="${w}" class="${w===barWin?'on':''}">${w}w (${SW.filter(s=>s.W===w).length})</button>`).join('');
  segW.onclick = e => {
    if(!e.target.dataset.w) return;
    barWin = +e.target.dataset.w;
    [...segW.children].forEach(b=>b.classList.toggle('on', b===e.target));
    drawBars();
  };
})();
const HAS_ROMAD = !!D.meta.has_romad;
function drawBars(){
  const romad = barMode === 'romad', med = barMode === 'med';
  document.getElementById('segW').style.display = romad ? 'inline-flex' : 'none';
  const pick = s => romad ? s.romad_med : med ? s.dist.med : s.best_d;
  const data = SW.map((s,i)=>({i, id:s.id, w:s.W, d:pick(s), n:s.n}))
                 .filter(r=>r.d!=null && (!romad || r.w===barWin))
                 .sort((a,b)=>b.d-a.d);
  const W = 900, rowH = 17, padL = 66, padR = 84, padT = 26, H = padT + data.length*rowH + 34;
  const min = romad ? Math.min(0, ...data.map(d=>d.d)) : Math.min(-0.05, ...data.map(d=>d.d));
  const max = romad ? Math.max(1, ...data.map(d=>d.d)) : Math.max(0.1, ...data.map(d=>d.d));
  const x = v => padL + (v - min)/(max-min)*(W-padL-padR);
  const fmtAx = v => romad ? v.toFixed(1) : (v<0 ? '−$' + Math.abs(v).toFixed(2) : (v>0 ? '+$' : '$') + v.toFixed(2));
  const fmtVal = v => romad ? (v>=0?'+':'') + v.toFixed(2) + '×' : (v<0 ? '−$' + Math.abs(v).toFixed(3) : '+$' + v.toFixed(3));
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="הדלתה הטובה בכל בלוק">`;
  // grid
  (romad ? [0,2,4,6,8,10,12,14] : [ -0.05, 0, 0.03, 0.1, 0.2, 0.3, 0.4, 0.5 ]).filter(v=>v>=min&&v<=max).forEach(v=>{
    const X = x(v);
    svg += `<line x1="${X.toFixed(1)}" x2="${X.toFixed(1)}" y1="${padT-6}" y2="${H-30}" stroke="var(--line2)" stroke-width="1"/>`;
    svg += `<text x="${X.toFixed(1)}" y="${H-14}" text-anchor="middle" font-size="10.5" fill="var(--muted)" class="mono-t">${fmtAx(v)}</text>`;
  });
  // materiality line
  if(!romad){
    const XM = x(BAR);
    svg += `<line x1="${XM}" x2="${XM}" y1="${padT-10}" y2="${H-30}" stroke="var(--green)" stroke-width="1.4" stroke-dasharray="4 3"/>`;
    svg += `<text x="${XM+5}" y="${padT-14}" font-size="10.5" fill="var(--green)">bar +$0.03/w</text>`;
  }
  const X0 = x(0);
  svg += `<line x1="${X0}" x2="${X0}" y1="${padT-10}" y2="${H-30}" stroke="var(--ink)" stroke-width="1" opacity=".45"/>`;
  svg += `<text x="${X0-5}" y="${padT-14}" font-size="10.5" fill="var(--muted)" text-anchor="end">$0</text>`;
  data.forEach((d, r)=>{
    const y = padT + r*rowH, h = rowH-6;
    const v = d.d, zero = x(0), X = x(v);
    const col = romad ? (v>0 ? 'var(--green)' : v<0 ? 'var(--red)' : 'var(--grey)')
                      : (v >= BAR ? 'var(--green)' : v >= 0 ? 'var(--grey)' : 'var(--red)');
    const left = Math.min(zero, X), wdt = Math.max(1.6, Math.abs(X-zero));
    svg += `<g class="hbar" data-si="${d.i}">`;
    svg += `<rect x="${padL-4}" y="${y-2}" width="${W-padL-padR+8}" height="${h+4}" fill="transparent"/>`;
    svg += `<rect x="${left.toFixed(1)}" y="${y}" width="${wdt.toFixed(1)}" height="${h}" rx="2" fill="${col}"/>`;
    svg += `<text x="${padL-8}" y="${y+h-3}" text-anchor="end" font-size="10.5" fill="var(--ink)" class="mono-t">${shortSweep(d.i)}</text>`;
    svg += `<text x="${(v>=0?(X+5):(X-5)).toFixed(1)}" y="${y+h-3}" text-anchor="${v>=0?'start':'end'}" font-size="10" fill="var(--muted)" class="mono-t">${fmtVal(v)}</text>`;
    svg += `<title>${shortSweep(d.i)} — ${romad?'median ROMAD':med?'median Δ/w':'best Δ/w'} ${fmtVal(v)} (n=${d.n} · ${SW[d.i].W}w)</title></g>`;
  });
  svg += `<text x="${(padL+W-padR)/2}" y="${H-2}" text-anchor="middle" font-size="10" fill="var(--muted)" class="mono-t">${romad?'ROMAD (Net0 ÷ MaxDD)':'Δ/w ($)'}</text>`;
  svg += `</svg>`;
  document.getElementById('bars').innerHTML = svg;
  document.querySelectorAll('#bars .hbar').forEach(g=>g.onclick=()=>openSweep(+g.dataset.si));
  const mat = SW.filter(s=>s.best_d>=BAR).length;
  document.getElementById('barcap').innerHTML = romad
    ? `ROMAD חציוני לכל בלוק (רק ${barWin} חלונות). <b>${data.filter(d=>d.d>0).length}</b> בלוקים חיוביים, <b>${data.filter(d=>d.d<=0).length}</b> לא.`
    : med
    ? `החציון של כל בלוק. <b>${data.filter(d=>d.d>=BAR).length}</b> מתוך <b>${data.length}</b> בלוקים שהחציון שלהם עובר את הרף.`
    : `<bdi dir="ltr">${PROM_ROWS.length}</bdi> מתוך <bdi dir="ltr">${CFG.length}</bdi> שורות עוברות את מסננת השלב (רף וזנב). <bdi dir="ltr">${mat}</bdi> מתוך <bdi dir="ltr">${SW.length}</bdi> בלוקים מגיעים לרף בשורה הטובה שלהם.`;
  document.getElementById('s2lead').innerHTML =
    `<bdi dir="ltr">${mat}</bdi> מתוך <bdi dir="ltr">${SW.length}</bdi> בלוקים מגיעים ל־<bdi dir="ltr">Δ ≥ +$0.03/w</bdi> בשורה הטובה שלהם. ` +
    `${SW.filter(s=>s.best_d<0).length} בלוקים לא מנצחים את הבסיס בכלל.`;
}

/* ---------- distribution (box plot per sweep) ---------- */
let distMode='w';
// exclusive quartiles over the raw per-config deltas (no pre-rounded values)
function quart(vals){
  const a=vals.slice().sort((x,y)=>x-y), n=a.length;
  const q = (k,m) => {
    const j=(n+1)*k/m, lo=Math.floor(j), hi=Math.ceil(j);
    if(lo<1) return a[0];
    if(hi>n) return a[n-1];
    return a[lo-1] + (j-lo)*(a[hi-1]-a[lo-1]);
  };
  return {min:a[0], q1:q(1,4), med:q(2,4), q3:q(3,4), max:a[n-1], n};
}
function drawDist(){
  const bySweep = {};
  CFG.forEach(c => (bySweep[c.si] ||= []).push(c.d));
  const rows = SW.map((s,i)=>{
    const d = quart(bySweep[i]), off = distMode==='w' ? s.base.w : 0;
    return {i, min:d.min+off, q1:d.q1+off, med:d.med+off, q3:d.q3+off, max:d.max+off,
            base:off, bar:off+BAR, n:d.n, best:s.best_d};
  }).sort((a,b)=>b.med-a.med);
  const allVals = rows.flatMap(r=>[r.min,r.max]).sort((a,b)=>a-b);
  const p = q => allVals[Math.min(allVals.length-1, Math.max(0, Math.round(q*(allVals.length-1))))];
  const lo = p(0.05), hi = Math.max(p(0.95), ...rows.map(r=>r.bar));
  const pad = (hi-lo)*0.06 || 0.05;
  const xmin = lo-pad, xmax = hi+pad;
  const clipped = rows.filter(r=>r.min<xmin||r.max>xmax).length;
  const W=900, rowH=17, padL=68, padR=84, padT=26;
  const H = padT + rows.length*rowH + 30;
  const Xraw = v => padL + (v-xmin)/(xmax-xmin)*(W-padL-padR);
  const X = v => Math.max(padL, Math.min(W-padR, Xraw(v)));
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="פיזור Net0 לחלון לפי בלוק">`;
  for(let i=0;i<=5;i++){
    const v = xmin + (xmax-xmin)*i/5, XT = X(v);
    svg += `<line x1="${XT.toFixed(1)}" x2="${XT.toFixed(1)}" y1="${padT-6}" y2="${H-24}" stroke="var(--line2)"/>`;
    svg += `<text x="${XT.toFixed(1)}" y="${H-9}" text-anchor="middle" font-size="10" fill="var(--muted)" class="mono-t">${v<0?'−$':'+$'}${Math.abs(v).toFixed(2)}</text>`;
  }
  rows.forEach((r, k)=>{
    const y = padT + k*rowH + rowH/2;
    const aboveBase = (r.med - r.base) > 1e-9;   // ties at baseline do not count as above
    const col = r.med >= r.bar ? 'var(--green)' : aboveBase ? 'var(--grey)' : 'var(--red)';
    const fill = r.med >= r.bar ? 'var(--green-bg)' : aboveBase ? 'var(--grey-bg)' : 'var(--red-bg)';
    svg += `<g class="drow" data-si="${r.i}">`;
    svg += `<rect x="${padL-4}" y="${y-rowH/2}" width="${W-padL-padR+8}" height="${rowH}" fill="transparent"/>`;
    svg += `<line x1="${X(r.min).toFixed(1)}" x2="${X(r.max).toFixed(1)}" y1="${y}" y2="${y}" stroke="var(--grey)" stroke-width="1"/>`;
    svg += `<line x1="${X(r.min).toFixed(1)}" x2="${X(r.min).toFixed(1)}" y1="${y-3}" y2="${y+3}" stroke="var(--grey)"/>`;
    svg += `<line x1="${X(r.max).toFixed(1)}" x2="${X(r.max).toFixed(1)}" y1="${y-3}" y2="${y+3}" stroke="var(--grey)"/>`;
    if(r.max>xmax) svg += `<text x="${W-padR+2}" y="${y+3.5}" font-size="10" fill="var(--muted)">▸</text>`;
    if(r.min<xmin) svg += `<text x="${padL-13}" y="${y+3.5}" font-size="10" fill="var(--muted)">◂</text>`;
    svg += `<rect x="${X(r.q1).toFixed(1)}" y="${(y-4.5).toFixed(1)}" width="${Math.max(1.5, X(r.q3)-X(r.q1)).toFixed(1)}" height="9" fill="${fill}" stroke="${col}" stroke-width="1" rx="1.5"/>`;
    svg += `<line x1="${X(r.med).toFixed(1)}" x2="${X(r.med).toFixed(1)}" y1="${y-5}" y2="${y+5}" stroke="var(--ink)" stroke-width="1.8"/>`;
    svg += `<circle cx="${X(r.base).toFixed(1)}" cy="${y}" r="2" fill="var(--amber)"/>`;
    svg += `<line x1="${X(r.bar).toFixed(1)}" x2="${X(r.bar).toFixed(1)}" y1="${y-6}" y2="${y+6}" stroke="var(--green)" stroke-width="1.4"/>`;
    svg += `<text x="${padL-8}" y="${y+3.5}" text-anchor="end" font-size="10" fill="var(--ink)" class="mono-t">${shortSweep(r.i)}</text>`;
    svg += `<text x="${W-padR+6}" y="${y+3.5}" font-size="10" fill="var(--muted)" class="mono-t">${r.med<0?'−$':'+$'}${Math.abs(r.med).toFixed(3)}</text>`;
    svg += `<title>${shortSweep(r.i)}\nmin ${r.min.toFixed(3)} · q1 ${r.q1.toFixed(3)} · median ${r.med.toFixed(3)} · q3 ${r.q3.toFixed(3)} · max ${r.max.toFixed(3)}\nn=${r.n}</title>`;
    svg += `</g>`;
  });
  svg += `<text x="${W-padR}" y="${H-1}" text-anchor="end" font-size="10" fill="var(--muted)" class="mono-t">${distMode==='w'?'Net0/w':'Δ/w'} $</text>`;
  svg += `</svg>`;
  document.getElementById('dist').innerHTML = svg;
  document.getElementById('distlegend').innerHTML =
    `<span>תיבה = הרביעון האמצעי (q1–q3)</span><span>קו שחור = חציון</span><span>השפמות = מינימום עד מקסימום</span>`+
    `<span><i style="background:var(--amber)"></i>בסיס הבלוק</span>`+
    `<span><i style="background:var(--green);border-radius:1px"></i>רף +$0.03 לחלון</span>`;
  const abvBar = rows.filter(r=>r.med>=r.bar).length, abvBase = rows.filter(r=>(r.med-r.base)>1e-9).length;
  document.getElementById('distcap').innerHTML =
    `החציון של הבלוק עובר את הרף ב־<b>${abvBar}</b> מתוך <b>${rows.length}</b> בלוקים, ומנצח את ה<b>בסיס</b> ב־<b>${abvBase}</b>.`;
  document.getElementById('distHint').innerHTML =
    `ב־${rows.length-abvBase} בלוקים החציון נמוך מה<b>בסיס</b> — חצי מהשורות גרועות מברירת המחדל.` +
    (clipped ? ` הציר מציג את הטווח 5%–95%. ${clipped} שפמות מחוצה לו נושאות חץ.` : '');
  document.querySelectorAll('#dist .drow').forEach(g=>g.onclick=()=>openSweep(+g.dataset.si));
}

/* ---------- scatter ---------- */
let scX='drag', scY='w', onlyMat=false;
function q(arr,p){ const a=arr.slice().sort((x,y)=>x-y); return a[Math.min(a.length-1,Math.max(0,Math.floor(p*(a.length-1))))]; }
function starPts(cx, cy, ro, ri){
  const pts = [];
  for(let k=0;k<10;k++){
    const a = -Math.PI/2 + k*Math.PI/5, rad = k%2===0 ? ro : ri;
    pts.push(`${(cx+rad*Math.cos(a)).toFixed(1)},${(cy+rad*Math.sin(a)).toFixed(1)}`);
  }
  return pts.join(' ');
}
function drawScatter(){
  const W=900,H=430,padL=68,padR=16,padT=16,padB=42;
  const xs = CFG.map(c=>c[scX]), ys = CFG.map(c=>c[scY]);
  const xmin=0, xmax=Math.ceil(Math.max(...xs)/10)*10;
  const ymin=Math.min(0,...ys), ymax=Math.max(...ys);
  const X=v=>padL+(v-xmin)/(xmax-xmin)*(W-padL-padR);
  const Y=v=>H-padB-(v-ymin)/(ymax-ymin)*(H-padT-padB);
  const gx=q(xs,.25), gy=q(ys,.75);
  let svg=`<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img">`;
  svg+=`<rect x="${X(xmin)}" y="${Y(ymax)}" width="${X(gx)-X(xmin)}" height="${Y(gy)-Y(ymax)}" fill="var(--green)" opacity=".06"/>`;
  svg+=`<text x="${X(xmin)+8}" y="${Y(ymax)+14}" font-size="10.5" fill="var(--green)">אזור טוב: תשואה גבוהה, סיכון נמוך</text>`;
  for(let i=0;i<=5;i++){
    const xv=xmin+(xmax-xmin)*i/5, yv=ymin+(ymax-ymin)*i/5;
    svg+=`<line x1="${X(xv)}" x2="${X(xv)}" y1="${padT}" y2="${H-padB}" stroke="var(--line2)"/>`;
    svg+=`<line x1="${padL}" x2="${W-padR}" y1="${Y(yv)}" y2="${Y(yv)}" stroke="var(--line2)"/>`;
    svg+=`<text x="${X(xv)}" y="${H-padB+15}" text-anchor="middle" font-size="10.5" fill="var(--muted)" class="mono-t">${xv.toFixed(0)}%</text>`;
    svg+=`<text x="${padL-7}" y="${Y(yv)+3.5}" text-anchor="end" font-size="10.5" fill="var(--muted)" class="mono-t">${yv<0?'−$':'+$'}${Math.abs(yv).toFixed(2)}</text>`;
  }
  svg+=`<text x="${(padL+W-padR)/2}" y="${H-6}" text-anchor="middle" font-size="11" fill="var(--muted)" class="mono-t">${scX==='drag'?'Drag (%)':'Tail (%)'}</text>`;
  svg+=`<text transform="translate(13 ${(padT+H-padB)/2}) rotate(-90)" text-anchor="middle" font-size="11" fill="var(--muted)" class="mono-t">${scY==='w'?'Net0/w ($)':'Δ/w ($)'}</text>`;
  // baseline reference line for Net0/w: median of sweep baselines
  if(scY==='w'){
    const med = q(SW.map(s=>s.base.w),.5);
    svg+=`<line x1="${padL}" x2="${W-padR}" y1="${Y(med)}" y2="${Y(med)}" stroke="var(--amber)" stroke-dasharray="5 3" stroke-width="1.2"/>`;
    svg+=`<text x="${W-padR-2}" y="${Y(med)-5}" text-anchor="end" font-size="10" fill="var(--amber)">בסיס חציוני · +$${med.toFixed(3)}</text>`;
  }
  const pts = CFG.filter(c=>!onlyMat||c.b==='material');
  const poolBest = pts.filter(c=>c.b==='material');
  const bestList = (poolBest.length ? poolBest : pts).slice().sort((a,b)=>(b[scY]-a[scY])||(a[scX]-b[scX]));
  const best = bestList[0] || null;
  pts.sort((a,b)=> (a.b==='material'?1:0)-(b.b==='material'?1:0));
  pts.forEach(c=>{
    if(c===best) return;
    const cx=X(c[scX]), cy=Y(c[scY]);
    svg+=`<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="4" fill="${FAMC[family(IDS[c.si])]}" stroke="${COLOR[c.b]}" stroke-width="1.6" opacity=".85" data-si="${c.si}" data-id="${c.id}" class="pt"/>`;
  });
  if(best){
    const bx=X(best[scX]), by=Y(best[scY]);
    svg+=`<polygon points="${starPts(bx,by,9,4)}" fill="#ffe066" stroke="var(--bg)" stroke-width="1.5" data-si="${best.si}" data-id="${best.id}" class="pt star-best"/>`;
  }
  svg+=`</svg>`;
  document.getElementById('scatter').innerHTML=svg;
  document.getElementById('sclegend').innerHTML =
    Object.entries(FAMC).map(([k,v])=>`<span><i style="background:${v}"></i>${k}</span>`).join('') +
    `<span style="opacity:.6">|</span>` +
    ['material','risk','below','noise'].map(b=>`<span><i style="background:transparent;border:1.6px solid ${COLOR[b]};width:8px;height:8px"></i>${b==='material'?'מעל הרף':b==='risk'?'בקרת סיכון':b==='below'?'מתחת לבסיס':'רעש'}</span>`).join('') +
    (best ? `<span style="opacity:.6">|</span><span class="star-legend"><svg width="14" height="14" viewBox="-10 -10 20 20" aria-hidden="true"><polygon points="${starPts(0,0,8.5,3.8)}" fill="#ffe066" stroke="var(--bg)" stroke-width="1.4"/></svg>התצפית הטובה ביותר (${shortSweep(best.si)} ${best.id})</span>` : '') +
    `<span style="opacity:.6">|</span><span>מילוי = משפחת הבלוק, טבעת = מצב</span>`;
  const tip=document.getElementById('tip');
  document.querySelectorAll('#scatter .pt').forEach(el=>{
    el.addEventListener('mouseenter',e=>{
      const c=CFG.find(c=>c.si==el.dataset.si&&c.id===el.dataset.id);
      const isBest = best && c === best;
      tip.innerHTML = `${isBest?'<span style="color:#b8860b;font-weight:700">★ התצפית הטובה ביותר</span><br>':''}<b>${shortSweep(c.si)}</b><br>${c.id} · ${money(c.d)}/w<br>Net0 ${usd(c.net0)} · Net0/w ${money(c.w)}<br>ROI ${pct(c.roi,2)} · Drag/Tail ${c.drag}/${c.tail}%<br>שיעור שכנים ${c.nbr==null?'n/a':c.nbr+'%'}`;
      tip.classList.add('on');
    });
    el.addEventListener('mousemove',e=>{ tip.style.left=(e.clientX+14)+'px'; tip.style.top=(e.clientY+14)+'px'; });
    el.addEventListener('mouseleave',()=>tip.classList.remove('on'));
    el.addEventListener('click',()=>openCfg(+el.dataset.si,el.dataset.id));
  });
  const above = CFG.filter(c=>c.b==='material').length;
  const sortedW = CFG.slice().sort((a,b)=>b.w-a.w);
  const cut = Math.max(1, Math.round(sortedW.length/4));
  const medT = arr => arr.slice().sort((a,b)=>a-b)[Math.floor(arr.length/2)];
  const topTail = medT(sortedW.slice(0,cut).map(c=>c.tail));
  const botTail = medT(sortedW.slice(-cut).map(c=>c.tail));
  document.getElementById('sccap').innerHTML =
    `לרביעון התשואה העליון (${cut} שורות) יש חציון <bdi dir="ltr">זנב ${topTail}%</bdi>. לרביעון התחתון <bdi dir="ltr">${botTail}%</bdi>. התשואה לא באה במחיר זנב גבוה יותר.`;
  document.getElementById('s3lead').innerHTML =
    `כל ${CFG.length} השורות. ${above} עוברות <bdi dir="ltr">+$0.03/w</bdi> מעל הבסיס. ` +
    `רוב הנקודות עם <bdi dir="ltr">זנב</bdi> מעל <bdi dir="ltr">70%</bdi> מגיעות מהון גדול או מגודל בסיס גבוה: מינוף, לא יתרון.`;
}

/* ---------- axis explorer ---------- */
const AXNAMES = [...new Set(AX.map(a=>a.axis))];
const axisExpanded = {};
function drawAxisSel(){
  const sel=document.getElementById('axisSel');
  const counts={}; AX.forEach(a=>counts[a.axis]=(counts[a.axis]||0)+1);
  sel.innerHTML = AXNAMES.sort((a,b)=>counts[b]-counts[a]).map(n=>
    `<option value="${n}">${n} · ${counts[n]} בלוקים</option>`).join('');
  sel.onchange=()=>drawAxes();
  drawAxes();
}
function drawAxisSummary(name){
  const box = document.getElementById('axisSum');
  if(!box) return;
  const rows = D.axis_rank.filter(a => a.axis === name && a.sweeps >= 2)
                            .sort((a,b) => b.mean_d - a.mean_d);
  if(rows.length < 2){ box.style.display = 'none'; box.innerHTML = ''; return; }
  box.style.display = '';
  const W = 900, rowH = 26, padL = 88, padR = 122, padT = 24, H = padT + rows.length*rowH + 38;
  const vals = rows.flatMap(r => [r.min_d, r.max_d]).concat([0, BAR]);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = (hi - lo) * 0.08 || 0.01; lo -= pad; hi += pad;
  const X = v => padL + (v - lo)/(hi - lo)*(W - padL - padR);
  const fmtD = v => (v<0?'−$':'+$') + Math.abs(v).toFixed(3);
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="כל הערכים של הציר מול הבסיס">`;
  for(let i = 0; i <= 4; i++){
    const v = lo + (hi-lo)*i/4;
    svg += `<line x1="${X(v).toFixed(1)}" x2="${X(v).toFixed(1)}" y1="${padT-6}" y2="${H-30}" stroke="var(--line2)"/>`;
    svg += `<text x="${X(v).toFixed(1)}" y="${H-14}" text-anchor="middle" font-size="10" fill="var(--muted)" class="mono-t">${fmtD(v)}</text>`;
  }
  svg += `<line x1="${X(0)}" x2="${X(0)}" y1="${padT-6}" y2="${H-30}" stroke="var(--ink)" opacity=".45"/>`;
  svg += `<line x1="${X(BAR)}" x2="${X(BAR)}" y1="${padT-6}" y2="${H-30}" stroke="var(--green)" stroke-dasharray="4 3"/>`;
  rows.forEach((r,k)=>{
    const y = padT + k*rowH + rowH/2;
    const col = r.mean_d >= BAR ? 'var(--green)' : r.mean_d >= 0 ? 'var(--grey)' : 'var(--red)';
    const x0 = X(0), x1 = X(r.mean_d);
    svg += `<g class="hbar">`;
    svg += `<line x1="${X(r.min_d).toFixed(1)}" x2="${X(r.max_d).toFixed(1)}" y1="${y}" y2="${y}" stroke="var(--muted)" stroke-width="1"/>`;
    svg += `<line x1="${X(r.min_d).toFixed(1)}" x2="${X(r.min_d).toFixed(1)}" y1="${y-4}" y2="${y+4}" stroke="var(--muted)"/>`;
    svg += `<line x1="${X(r.max_d).toFixed(1)}" x2="${X(r.max_d).toFixed(1)}" y1="${y-4}" y2="${y+4}" stroke="var(--muted)"/>`;
    svg += `<rect x="${Math.min(x0,x1).toFixed(1)}" y="${(y-5).toFixed(1)}" width="${Math.max(1.6,Math.abs(x1-x0)).toFixed(1)}" height="10" rx="2" fill="${col}" opacity=".9"/>`;
    svg += `<text x="${padL-8}" y="${y+3.5}" text-anchor="end" font-size="10" fill="var(--ink)" class="mono-t">${r.value}</text>`;
    svg += `<text x="${W-padR+6}" y="${y+3.5}" font-size="10" fill="var(--muted)" class="mono-t">${fmtD(r.mean_d)} · ${r.sweeps}×</text>`;
    svg += `<title>${r.axis}=${r.value} · mean Δ/w ${fmtD(r.mean_d)} · range ${fmtD(r.min_d)}..${fmtD(r.max_d)} · ${r.sweeps} sweeps</title></g>`;
  });
  svg += `<text x="${(padL+W-padR)/2}" y="${H-2}" text-anchor="middle" font-size="10" fill="var(--muted)" class="mono-t">Δ/w ($)</text>`;
  svg += `</svg>`;
  box.innerHTML = `<p class="cap">כל הערכים של הציר הזה בכל ${rows.reduce((m,r)=>Math.max(m,r.sweeps),0)} בלוקים. הפס הוא הממוצע בין הבלוקים, והקו הדק הוא הטווח בין הבלוקים. אין כאן רווח סמך.</p>
    <div class="chartbox">${svg}</div>
    <div class="legend"><span><i style="background:var(--green)"></i>מעל הרף</span><span><i style="background:var(--grey)"></i>מעל 0</span><span><i style="background:var(--red)"></i>מתחת ל־0</span><span>מיקום אופקי = הדלתא מול הבסיס של אותו בלוק</span></div>`;
}

function drawAxes(){
  const name=document.getElementById('axisSel').value;
  drawAxisSummary(name);
  const allItems=AX.filter(a=>a.axis===name).sort((a,b)=>Math.abs(b.bestD)-Math.abs(a.bestD));
  const shown = axisExpanded[name] ? allItems : allItems.slice(0,6);
  const box=document.getElementById('axisCharts');
  if(!allItems.length){box.innerHTML='<p class="small">אין נתונים.</p>';return;}
  const more = allItems.length > shown.length;
  box.innerHTML = shown.map(a=>{
    const s=SW[a.si], base=s.base.w;
    const Wd=430, Ht=170, padL=54, padR=10, padT=22, padB=42;
    const vals=a.curve.map(c=>c.m).concat([base, base+BAR]);
    let lo=Math.min(...vals), hi=Math.max(...vals);
    if(hi-lo<0.02){hi+=0.01;lo-=0.01;}
    const pad=(hi-lo)*0.15; lo-=pad; hi+=pad;
    const Y=v=>Ht-padB-(v-lo)/(hi-lo)*(Ht-padT-padB);
    const bw=Math.max(18,Math.min(46,(Wd-padL-padR)/Math.max(1,a.curve.length)-10));
    const step=(Wd-padL-padR)/Math.max(1,a.curve.length);
    let svg=`<svg viewBox="0 0 ${Wd} ${Ht}" width="${Wd}" height="${Ht}" role="img">`;
    // materiality band
    svg+=`<rect x="${padL}" y="${Y(base+BAR)}" width="${Wd-padL-padR}" height="${Math.max(1,Y(base)-Y(base+BAR))}" fill="var(--green)" opacity=".08"/>`;
    svg+=`<line x1="${padL}" x2="${Wd-padR}" y1="${Y(base)}" y2="${Y(base)}" stroke="var(--amber)" stroke-dasharray="4 3" stroke-width="1.2"/>`;
    svg+=`<text x="${padL+3}" y="${Y(base)-4}" font-size="9.5" fill="var(--amber)">בסיס ${base.toFixed(3)}</text>`;
    svg+=`<text x="${Wd-padR}" y="${Y(base+BAR)-3}" text-anchor="end" font-size="9.5" fill="var(--green)">+$0.03</text>`;
    // zero
    if(lo<0){ svg+=`<line x1="${padL}" x2="${Wd-padR}" y1="${Y(0)}" y2="${Y(0)}" stroke="var(--ink)" opacity=".25" stroke-width="1"/>`; }
    a.curve.forEach((c,i)=>{
      const cx=padL+step*i+step/2, x0=cx-bw/2;
      const top=Math.min(Y(c.m),Y(base)), bot=Math.max(Y(c.m),Y(base));
      const col = c.m>=base+BAR?'var(--green)':c.m>=base?'var(--grey)':c.m<base?'var(--red)':'var(--grey)';
      svg+=`<rect x="${x0.toFixed(1)}" y="${top.toFixed(1)}" width="${bw}" height="${Math.max(1, bot-top).toFixed(1)}" fill="${col}" rx="2" opacity=".9"/>`;
      svg+=`<circle cx="${cx.toFixed(1)}" cy="${Y(c.m).toFixed(1)}" r="2.6" fill="var(--ink)" opacity=".5"/>`;
      svg+=`<text x="${cx.toFixed(1)}" y="${Ht-24}" text-anchor="middle" font-size="10" fill="var(--muted)" class="mono-t">${c.v}</text>`;
      svg+=`<text x="${cx.toFixed(1)}" y="${(Y(c.m)-7).toFixed(1)}" text-anchor="middle" font-size="9.5" fill="var(--ink)" class="mono-t">${c.m>=0?'+':''}${c.m.toFixed(3)}</text>`;
      svg+=`<text x="${cx.toFixed(1)}" y="${Ht-9}" text-anchor="middle" font-size="9" fill="var(--muted)" class="mono-t">n=${c.n}</text>`;
    });
    svg+=`</svg>`;
    const stat = a.verdict==='MATERIAL'?'material':a.verdict==='RISK/TAIL'?'risk':a.verdict==='BELOW'?'below':'noise';
    const concl = a.verdict==='MATERIAL'
      ? `הערך <bdi dir="ltr">${a.best}</bdi> מוסיף ${money(a.bestD)} לחלון מעל הבסיס של הבלוק.`
      : a.verdict==='BELOW'
      ? `אף ערך לא מגיע לבסיס. הטוב ביותר: <bdi dir="ltr">${a.best}</bdi> עם ${money(a.bestD)} לחלון.`
      : a.verdict==='RISK/TAIL'
      ? `<bdi dir="ltr">${a.best}</bdi> מוריד את Drag/Tail ביותר מ־<bdi dir="ltr">5pp</bdi> בלי הפסד ב־Net0.`
      : `הפער הגדול בין הערכים: <bdi dir="ltr">$${Math.abs(a.spread).toFixed(3)} לחלון</bdi>. בתוך הרעש.`;
    return `<div class="axis-item">
      <div class="axis-head">
        <span class="sid">${shortSweep(a.si)}</span>
        ${BADGE[stat]}
        <span class="concl">${concl}</span>
      </div>
      <div class="chartbox">${svg}</div>
      <div class="small">בלוק <span class="mono">${shortSweep(a.si)}</span> · ${a.curve.length} ערכים · ציר <span class="mono">${name}</span>${a.sizing?' · <b>ציר גודל פוזיציה: הדלתא מגיעה ממינוף, לא מיתרון</b>':''}</div>
    </div>`;
  }).join('') + (more ? `<div style="margin-top:12px"><button class="segbtn" id="showAll" style="border:1px solid var(--line);background:var(--panel);color:var(--ink);border-radius:8px;padding:6px 12px;font:inherit;font-size:12.5px;cursor:pointer">להציג את כל ${allItems.length} הבלוקים</button></div>` : '');
  const ba = allItems.reduce((a,b)=>Math.abs(b.bestD)>Math.abs(a.bestD)?b:a);
  document.getElementById('axisHint').innerHTML = `${allItems.length} בלוקים נבדקו על <span class="mono">${name}</span>. האפקט הגדול ביותר: <span class="mono">${shortSweep(ba.si)}</span>.`;
  const sa=document.getElementById('showAll');
  if(sa) sa.onclick=()=>{axisExpanded[name]=true;drawAxes();};
}

/* ---------- heatmap ---------- */
function gridSweeps(){
  const out=[];
  SW.forEach((s,i)=>{
    const two=AX.filter(a=>a.si===i&&a.col&&a.curve.length>1);
    if(two.length>=2 && cfgOf(i).length>=6) out.push({i,axes:two});
  });
  return out;
}
function drawHeatSel(){
  const gs=gridSweeps();
  const sel=document.getElementById('heatSel');
  sel.innerHTML=gs.map(g=>`<option value="${g.i}">${shortSweep(g.i)}</option>`).join('');
  sel.onchange=()=>drawHeat();
  drawHeat();
}
function drawHeat(){
  const i=+document.getElementById('heatSel').value;
  const g=gridSweeps().find(x=>x.i===i); if(!g) return;
  const [A,B]=g.axes;
  const rows=[...new Set(cfgOf(i).map(c=>c.p[A.col]))];
  const cols=[...new Set(cfgOf(i).map(c=>c.p[B.col]))];
  const cell={};
  cfgOf(i).forEach(c=>{
    const k=c.p[A.col]+'|'+c.p[B.col];
    (cell[k] ||= []).push(c);
  });
  const mean=k=>{const a=cell[k]; return a? a.reduce((s,c)=>s+c.w,0)/a.length : null;};
  const all=Object.values(cell).map(a=>a.reduce((s,c)=>s+c.w,0)/a.length);
  const lo=Math.min(...all), hi=Math.max(...all);
  let bestK=null,bestV=-Infinity;
  Object.keys(cell).forEach(k=>{const m=mean(k); if(m>bestV){bestV=m;bestK=k;}});
  const [br,bc]=bestK.split('|');
  const ri=rows.indexOf(br), ci=cols.indexOf(bc);
  const nb=[];
  [[ri-1,ci],[ri+1,ci],[ri,ci-1],[ri,ci+1]].forEach(([r,c])=>{
    if(r>=0&&r<rows.length&&c>=0&&c<cols.length){
      const m=mean(rows[r]+'|'+cols[c]); if(m!=null) nb.push(Math.abs(m-bestV));
    }
  });
  const bestCfg=cell[bestK].sort((a,b)=>b.d-a.d)[0];
  const g6 = bestCfg.nbr;
  const stable = g6!=null && g6 >= 75;
  const cw=78, ch=46, padL=110, padT=44;
  const W=padL+cols.length*cw+20, H=padT+rows.length*ch+30;
  let svg=`<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img">`;
  svg+=`<text x="${padL+cols.length*cw/2}" y="14" text-anchor="middle" font-size="11" fill="var(--muted)" class="mono-t">${B.col}</text>`;
  svg+=`<text transform="translate(16 ${padT+rows.length*ch/2}) rotate(-90)" text-anchor="middle" font-size="11" fill="var(--muted)" class="mono-t">${A.col}</text>`;
  cols.forEach((c,j)=>{ svg+=`<text x="${padL+j*cw+cw/2}" y="${padT-8}" text-anchor="middle" font-size="9.5" fill="var(--muted)" class="mono-t">${c}</text>`; });
  rows.forEach((r,k)=>{ svg+=`<text x="${padL-6}" y="${padT+k*ch+ch/2+3}" text-anchor="end" font-size="9.5" fill="var(--muted)" class="mono-t">${r}</text>`; });
  rows.forEach((r,k)=>cols.forEach((c,j)=>{
    const m=mean(r+'|'+c), x=padL+j*cw, y=padT+k*ch;
    if(m==null){ svg+=`<rect x="${x+1}" y="${y+1}" width="${cw-2}" height="${ch-2}" fill="var(--surface2)" rx="3"/>`; return; }
    const t=(m-lo)/Math.max(1e-9,hi-lo);
    const col = m>=SW[i].base.w+BAR ? `color-mix(in srgb, var(--green) ${25+t*60}%, var(--surface))`
              : m>=SW[i].base.w ? `color-mix(in srgb, var(--grey) ${20+t*40}%, var(--surface))`
              : `color-mix(in srgb, var(--red) ${18+(1-t)*45}%, var(--surface))`;
    const isBest = r===br&&c===bc;
    svg+=`<rect x="${x+1}" y="${y+1}" width="${cw-2}" height="${ch-2}" fill="${col}" rx="3" ${isBest?'stroke="var(--ink)" stroke-width="2"':''}/>`;
    svg+=`<text x="${x+cw/2}" y="${y+ch/2+2}" text-anchor="middle" font-size="10.5" fill="var(--ink)" class="mono-t">${m>=0?'+':''}${m.toFixed(3)}</text>`;
    if(isBest) svg+=`<text x="${x+cw/2}" y="${y+ch/2+14}" text-anchor="middle" font-size="8.5" fill="var(--ink)">★</text>`;
  }));
  svg+=`</svg>`;
  document.getElementById('heat').innerHTML=`<div class="chartbox">${svg}</div>
    <div class="legend">
      <span>${BADGE.material} התא הטוב</span>
      <span>${bdi(`${SW[i].base.drag}% / ${SW[i].base.tail}%`)} = בסיס</span>
      <span>שיעור השכנים של התא הטוב: <b>${g6==null?'n/a':bdi(g6+'%')}</b></span>
      <span>${stable?'<span class="badge b-mat">✓ יציב</span>':'<span class="badge b-risk">◑ לא יציב</span>'}</span>
    </div>`;
  document.getElementById('heatcap').innerHTML =
    `התא הטוב הוא <bdi dir="ltr">${A.col}=${br}</bdi> × <bdi dir="ltr">${B.col}=${bc}</bdi> עם <bdi dir="ltr">$${bestV.toFixed(3)}/w</bdi>${stable?', והוא מחזיק עם השכנים שלו':', אבל הוא מבודד'}.`;
  document.getElementById('heatHint').innerHTML=
    `התא הטוב: <span class="mono">${A.col}=${br}</span> × <span class="mono">${B.col}=${bc}</span> עם ${money(bestV)} לחלון. ` +
    (stable?'שיעור שכנים גבוה: הפסגה מחזיקה עם השכנים שלה.':'שיעור שכנים נמוך: הפסגה מבודדת.');
}

/* ---------- table ---------- */
const resultCollator=new Intl.Collator(undefined,{numeric:true,sensitivity:'base'});
let sortK='d', sortDir=-1, filtered=[], resF='passed';
function reasonOf(c){
  const baseTxt = `זנב ${c.tail}% מול בסיס ${SW[c.si].base.tail}%`;
  if(c.d >= BAR && c.tail <= SW[c.si].base.tail + 5) return `עברה: Δ ${money(c.d)} מעל הרף $${BAR.toFixed(2)}/w · ${baseTxt}`;
  if(c.d >= BAR) return `הזנב מעל הגבול: Δ ${money(c.d)} מעל הרף אך ${baseTxt} (מותר עד ${SW[c.si].base.tail + 5}%)`;
  if(c.b === 'risk') return `בקרת סיכון: ירידת Drag/Tail בלי הפסד מעבר ל־$0.001/w · ${baseTxt}`;
  if(c.d < 0) return `מתחת לבסיס: Δ ${money(c.d)} · ${baseTxt}`;
  return `מתחת לרף: Δ ${money(c.d)} נדרש $${BAR.toFixed(2)}/w · ${baseTxt}`;
}
function defaultsRowHTML(){
  return `<tr class="defaults-row"><td><span class="def-badge">DEFAULTS</span></td><td class="num" style="text-align:start">בסיס</td><td><span class="val-default">ללא וריאנט — נמדד מול בסיס הבלוק</span></td>` +
    '<td class="num c-na">—</td>'.repeat(8) +
    '<td class="num c-na">—</td>'.repeat(4) +
    '<td><span class="pill n">בסיס</span></td><td class="why">שורת ייחוס קפואה — בסיס הבלוק; כל הגדרה נמדדת מול הבסיס של הבלוק שלה</td></tr>';
}
function drawTable(){
  const fs=document.getElementById('fSweep').value;
  const fw=document.getElementById('fWin').value;
  const ft=document.getElementById('fTail').value;
  filtered=CFG.filter(c=>{
    if(fs && String(c.si)!==fs) return false;
    if(fw && String(SW[c.si].W)!==fw) return false;
    if(resF==='passed' && !(c.d>=BAR && c.tail<=SW[c.si].base.tail+5)) return false;
    if(resF==='risk' && c.b!=='risk') return false;
    if(ft && c.tail>+ft) return false;
    return true;
  });
  const dir=sortDir;
  filtered.sort((a,b)=>{
    const value=c=>sortK==='sweep'?IDS[c.si]:sortK==='params'?Object.entries(c.p||{}).sort(([x],[y])=>resultCollator.compare(x,y)).map(([k,v])=>k+' '+v).join(' '):sortK==='reason'?reasonOf(c):c[sortK];
    const va=value(a), vb=value(b);
    if(va==null && vb==null) return 0;
    if(va==null) return 1;
    if(vb==null) return -1;
    if(typeof va==='string') return dir*resultCollator.compare(va,vb);
    return dir*(va-vb);
  });
  document.querySelectorAll('#tbl thead th').forEach(th=>{
    if(th.dataset.k===sortK) th.setAttribute('aria-sort',sortDir===-1?'descending':'ascending');
    else th.removeAttribute('aria-sort');
  });
  document.getElementById('winHint').textContent = sortK==='romad' ? `מיון לפי ROMAD מסנן למספר חלונות שווה (${fw||'300'} חלונות)` : '';
    const DEFp = D.meta.defaults || {};
  const chipsOf = p => {
    const mod = Object.keys(p).filter(k => String(p[k]) !== String(DEFp[k]));
    if(!mod.length) return '<span class="val-default">—</span>';
    return mod.map(k => `<span class="val-mod" title="${esc(k)}">${esc(k)} ${esc(p[k])}</span>`).join(' ');
  };
  document.querySelector('#tbl tbody').innerHTML=defaultsRowHTML()+(filtered.length?filtered.map(c=>`
    <tr data-si="${c.si}" data-id="${c.id}">
      <td class="mono cg-id">${shortSweep(c.si)}</td>
      <td class="mono cg-id"><button type="button" class="rowbtn" data-si="${c.si}" data-id="${c.id}">${c.id}</button></td>
      <td class="cg-id">${chipsOf(c.p)}</td>
      <td class="mono num cg-perf" style="color:${c.net0>=0?'var(--green)':'var(--red)'}">${usd(c.net0)}</td>
      <td class="mono num cg-perf">${money(c.w)}</td>
      <td class="mono num cg-perf">${pct(c.roi,2)}</td>
      <td class="mono num cg-perf">${usd(c.dd)}</td>
      <td class="mono num cg-perf">${romadCell(c)}</td>
      <td class="mono num cg-perf">${dragTxt(c)}</td>
      <td class="mono num cg-perf">${usd(c.dep,0)}</td>
      <td class="mono num cg-perf">${usd(c.eq,0)}</td>
      <td class="mono num cg-gate" style="color:${c.d>=BAR?'var(--green)':c.d<0?'var(--red)':'var(--muted)'}">${money(c.d)}</td>
      <td class="mono num cg-gate" style="color:${c.droi>=0?'var(--green)':'var(--red)'}">${ppGap(c.droi)}</td>
      <td class="mono num cg-gate">${bdi(c.tail+'%')} <span style="color:${c.tailDrop>0.05?'var(--green)':c.tailDrop<-0.05?'var(--red)':'var(--muted)'}">${bdi(c.tailDrop===0?'0pp':`${c.tailDrop>0?'−':'+'}${Math.abs(c.tailDrop).toFixed(1)}pp`)}</span></td>
      <td class="mono num cg-gate">${c.nbr==null?'—':bdi(c.nbr+'%')}</td>
      <td class="cg-verdict">${BADGE[c.b]}${(c.d>=BAR && c.tail<=SW[c.si].base.tail+5) ? ' <span class="pill pass">עבר סינון</span>' : ''}</td>
      <td class="why cg-verdict">${reasonOf(c)}</td>
    </tr>`).join(''):'<tr><td colspan="17" class="gates-empty">אין הגדרות התואמות לסינון הנוכחי.</td></tr>');
  document.getElementById('rowcount').textContent=`${filtered.length} מתוך ${CFG.length} שורות`;
  if(window.__renderGates) window.__renderGates(filtered);
  hideRomadCols();
  document.querySelectorAll('#tbl tbody .rowbtn').forEach(btn=>btn.onclick=()=>openCfg(+btn.dataset.si,btn.dataset.id,btn));
  document.querySelectorAll('#tbl tbody tr').forEach(tr=>tr.onclick=e=>{
    if(tr.classList.contains('defaults-row')) return;
    if(e.target.closest('button')) return;
    openCfg(+tr.dataset.si,tr.dataset.id,tr.querySelector('.rowbtn'));
  });
}
function initTable(){
  const sel=document.getElementById('fSweep'), fw=document.getElementById('fWin');
  sel.innerHTML='<option value="">כל הבלוקים</option>'+IDS.map((id,i)=>`<option value="${i}">${shortSweep(i)}</option>`).join('');
  ['fSweep','fTail'].forEach(id=>document.getElementById(id).addEventListener('input',drawTable));
  fw.addEventListener('input', ()=>{
    if(!fw.value && sortK==='romad'){ sortK='d'; sortDir=-1; }
    drawTable();
  });
  document.querySelectorAll('#tbl th .thbtn').forEach(btn=>{ btn.setAttribute('aria-description','Sortable'); btn.closest('th').scope='col'; btn.onclick=()=>{
    const k=btn.dataset.k;
    if(k==='romad' && !fw.value) fw.value='300';
    if(sortK===k) sortDir=-sortDir; else {sortK=k; sortDir=1;}
    drawTable();
  }; });
  const filterCounts={passed:CFG.filter(c=>c.d>=BAR&&c.tail<=SW[c.si].base.tail+5).length,'':CFG.length,risk:CFG.filter(c=>c.b==='risk').length};
  document.getElementById('resFilters').innerHTML=[['passed','עברו את השלב'],['','הכול'],['risk','בקרת סיכון']]
    .map(([v,t],i)=>`<button type="button" class="f-btn${i===0?' active':''}" aria-pressed="${i===0}" data-v="${v}">${t} <span class="f-count">(${filterCounts[v]})</span></button>`).join('');
  document.getElementById('resFilters').addEventListener('click',e=>{
    const btn=e.target.closest('.f-btn'); if(!btn) return;
    document.querySelectorAll('#resFilters .f-btn').forEach(x=>{x.classList.remove('active');x.setAttribute('aria-pressed','false');});
    btn.classList.add('active');btn.setAttribute('aria-pressed','true');resF=btn.getAttribute('data-v');drawTable();
  });
  drawTable();
}

/* ---------- modals ---------- */
const modal=document.getElementById('modal'), sheet=document.getElementById('sheet'), appWrap=document.getElementById('main');
let modalOpener=null;
function showModal(opener){
  if(!modal.classList.contains('on')){
    modalOpener = opener || document.activeElement;
    if(appWrap) appWrap.inert = true;
  }
  modal.classList.add('on');
  const closeBtn = sheet.querySelector('.close');
  if(closeBtn){
    closeBtn.onclick = closeModal;
    closeBtn.focus();
  }
}
function closeModal(){
  modal.classList.remove('on');
  if(appWrap) appWrap.inert = false;
  const target = modalOpener;
  modalOpener = null;
  if(target && target.isConnected && typeof target.focus === 'function') target.focus();
}
modal.onclick=e=>{if(e.target===modal) closeModal();};
document.addEventListener('keydown', e=>{
  if(e.key==='Escape' && modal.classList.contains('on')) closeModal();
  if(e.key==='Tab' && modal.classList.contains('on')){
    const f=[...sheet.querySelectorAll('button:not([disabled]),a[href],input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])')];
    if(!f.length) return;
    const first=f[0], last=f[f.length-1];
    if(e.shiftKey && document.activeElement===first){ e.preventDefault(); last.focus(); }
    else if(!e.shiftKey && document.activeElement===last){ e.preventDefault(); first.focus(); }
  }
});
function openCfg(si,id,opener){
  const c=CFG.find(x=>x.si===si&&x.id===id); if(!c) return;
  const s=SW[si];
  const params=Object.entries(c.p).sort((a,b)=>a[0].localeCompare(b[0]));
  sheet.innerHTML=`
   <button type="button" class="close">✕ סגירה</button>
   <h3 id="modalTitle"><span class="mono">${c.id}</span> · <span class="mono">${shortSweep(si)}</span></h3>
   <div class="small">מקום ${c.rank} מתוך ${s.n} בבלוק · ${BADGE[c.b]}</div>
   <div class="kv">
     <div><div class="k">Net0</div><div class="v">${usd(c.net0)}</div></div>
     <div><div class="k">Net0 לחלון</div><div class="v">${money(c.w)}</div></div>
     <div><div class="k">Δ לחלון מול הבסיס</div><div class="v" style="color:${c.d>=BAR?'var(--green)':c.d<0?'var(--red)':'var(--muted)'}">${money(c.d)}</div></div>
     <div><div class="k">ROI</div><div class="v">${pct(c.roi,2)}</div></div>
     <div><div class="k">ROI מול הבסיס</div><div class="v" style="color:${c.droi>=0?'var(--green)':'var(--red)'}">${ppGap(c.droi)}</div></div>
     <div><div class="k">MaxDD</div><div class="v">${usd(c.dd)}${c.ddp==null?'':` · ${bdi(c.ddp.toFixed(2)+'%')}`}</div></div>
     <div><div class="k">ROMAD (יחידות)</div><div class="v" style="color:${romadColor(c.romad)}">${romadTxt(c.romad)}</div></div>
     <div><div class="k">ROMAD (%)</div><div class="v" style="color:${romadColor(c.romadPct)}">${c.romadPct==null?'—':romadTxt(c.romadPct)}</div></div>
     <div><div class="k">Drag / Tail</div><div class="v">${bdi(c.drag+'% / '+c.tail+'%')}</div></div>
     <div><div class="k">שיעור שכנים</div><div class="v">${c.nbr==null?'n/a':bdi(c.nbr+'%')}</div></div>
     <div><div class="k">Deployed</div><div class="v">${usd(c.dep,0)}</div></div>
     <div><div class="k">ROI של הבסיס</div><div class="v">${pct(s.base.roi,2)}</div></div>
     <div><div class="k">הון בסוף</div><div class="v">${c.eq==null?'n/a':usd(c.eq,0)}</div></div>
   </div>
   <div class="small">בסיס הבלוק: ${money(s.base.w)} לחלון · ROI ${bdi(s.base.roi+'%')} · Drag/Tail ${bdi(s.base.drag+'% / '+s.base.tail+'%')} · חלון ${bdi(s.W+' חלונות')}</div>
   <div class="paramgrid">${params.map(([k,v])=>`<span><b>${esc(k)}</b> ${esc(v)}</span>`).join('')}</div>
   <p class="small" style="margin-top:10px">כל פרמטר שנרשם לשורה הזו בלוג. ${s.notes?`הערת בלוק: ${esc(s.notes)}`:''}</p>`;
  showModal(opener);
}
function openSweep(i,opener){
  const s=SW[i], cf=cfgOf(i).slice().sort((a,b)=>b.d-a.d);
  sheet.innerHTML=`
   <button type="button" class="close">✕ סגירה</button>
   <h3 id="modalTitle"><span class="mono">${shortSweep(i)}</span></h3>
   <div class="small">${esc(s.notes||'')}</div>
   <div class="kv">
     <div><div class="k">שורות</div><div class="v">${s.n}</div></div>
     <div><div class="k">Net0 לחלון בבסיס</div><div class="v">${money(s.base.w)}</div></div>
     <div><div class="k">Δ הטוב לחלון</div><div class="v" style="color:var(--green)">${money(s.best_d)}</div></div>
     <div><div class="k">מעל הרף</div><div class="v">${s.mat} / ${s.n}</div></div>
     <div><div class="k">מעל הבסיס</div><div class="v">${s.beat} / ${s.n}</div></div>
     <div><div class="k">Δ חציוני לחלון</div><div class="v">${money(s.dist.med)}</div></div>
     <div><div class="k">רביעון תחתון / עליון</div><div class="v">${money(s.dist.q1)} / ${money(s.dist.q3)}</div></div>
     <div><div class="k">טווח Δ לחלון</div><div class="v">${money(s.dist.min)} … ${money(s.dist.max)}</div></div>
     <div><div class="k">VMax / BaseSize</div><div class="v">${bdi('$'+s.vmax+' / '+s.base_size)}</div></div>
     <div><div class="k">MaxPair</div><div class="v">${bdi(s.maxpair)}</div></div>
   </div>
   <div class="tscroll" style="max-height:340px">
    <table><thead><tr><th>#</th><th>הגדרה</th><th>Net0 לחלון</th><th>Δ לחלון</th><th>ROI</th><th>MaxDD</th><th>ROMAD</th><th>Drag / Tail</th><th>מצב</th></tr></thead>
    <tbody>${cf.map(c=>`<tr data-id="${c.id}"><td class="mono">${c.rank}</td><td class="mono"><button type="button" class="rowbtn" data-id="${c.id}">${c.id}</button></td>
      <td class="mono">${money(c.w)}</td><td class="mono">${money(c.d)}</td><td class="mono">${pct(c.roi,2)}</td>
      <td class="mono">${usd(c.dd)}</td><td class="mono">${romadCell(c)}</td>
      <td class="mono">${dragTxt(c)}</td><td>${BADGE[c.b]}</td></tr>`).join('')}</tbody></table>
   </div>`;
  sheet.querySelectorAll('tbody .rowbtn').forEach(btn=>btn.onclick=()=>openCfg(i,btn.dataset.id,btn));
  sheet.querySelectorAll('tbody tr').forEach(tr=>tr.onclick=e=>{
    if(e.target.closest('button')) return;
    openCfg(i,tr.dataset.id,tr.querySelector('.rowbtn'));
  });
  showModal(opener);
}

/* ---------- suspects ---------- */
function drawSuspects(){
  const ident = F.identical||[], flat=F.flat||[], inter=F.interior||[], contr=F.contradiction||[],
        rich=F.rich_drag||[], ld=F.ledger_axis_diff||[], single=F.single_value||[],
        trunc=F.truncated||[];
  const cards=[];
  cards.push(`<details open><summary><span>אותו Net0, Drag ו־Tail (MaxDD% יכול להיות שונה)</span><span class="badge b-noise">${ident.length} קבוצות</span></summary>
    <div class="body">${ident.slice(0,8).map(g=>`<div>· <span class="mono">${canonSlug(g.sweep)}</span> — ${g.ids.length} שורות עם Net0 ${usd(g.net0)} ו־Drag/Tail ${g.drag}/${g.tail}%.${g.varied&&g.varied.length?` בכל זאת השתנו כאן: <span class="mono">${g.varied.join(', ')}</span>`:''}</div>`).join('')}
    ${ident.length>8?`<div class="small" style="margin-top:6px">ועוד ${ident.length-8} קבוצות.</div>`:''}</div></details>`);
  cards.push(`<details><summary><span>צירים שטוחים לחלוטין</span><span class="badge b-noise">${flat.length}</span></summary>
    <div class="body">${flat.map(f=>`<div>· <span class="mono">${f.axis}</span> ב־<span class="mono">${canonSlug(f.sweep)}</span>: כל ערך (${f.values.join(', ')}) נותן אותה תוצאה.</div>`).join('')||'<div>אין.</div>'}</div></details>`);
  cards.push(`<details><summary><span>פסגות באמצע הציר — אולי רעש</span><span class="badge b-risk">${inter.length}</span></summary>
    <div class="body">${inter.sort((a,b)=>b.d-a.d).slice(0,8).map(x=>`<div>· <span class="mono">${x.axis}=${x.value}</span> ב־<span class="mono">${canonSlug(x.sweep)}</span> — ${money(x.m)} לחלון, ${x.d>=0?'מעל':'מתחת ל'}בסיס ב־${money(x.d)} לחלון. שני השכנים נמוכים יותר.</div>`).join('')}
    <div class="small" style="margin-top:6px">פסגה באמצע ולא בקצה נוטה להתהפך במדגם נשמר.</div></div></details>`);
  cards.push(`<details><summary><span>סתירות בין בלוקים</span><span class="badge b-risk">${contr.length}</span></summary>
    <div class="body">${contr.slice(0,6).map(c=>`<div>· <span class="mono">${c.axis}=${c.value}</span> עזר ב־${c.helps.map(h=>canonSlug(h.sweep)).join(', ')} והזיק ב־${c.hurts.map(h=>canonSlug(h.sweep)).join(', ')}.</div>`).join('')}
    <div class="small" style="margin-top:6px">אותו שם, הגדרה אחרת. לא להעתיק ערך מבלוק אחד לאחר בלי בדיקה חדשה.</div></div></details>`);
  cards.push(`<details><summary><span>תשואה גבוהה עם Drag/Tail גבוה</span><span class="badge b-risk">${F.rich_total||rich.length}</span></summary>
    <div class="body">${rich.sort((a,b)=>b.d-a.d).slice(0,6).map(x=>`<div>· <span class="mono">${canonCfgSlug(x.sweep, x.id)}</span> ב־<span class="mono">${canonSlug(x.sweep)}</span> — ${money(x.d)} לחלון אבל זנב ${x.tail}% מול ${x.base_tail}% בבסיס.</div>`).join('')}
    <div class="small" style="margin-top:6px">הרווח אמיתי, אבל הוא נקנה בזנב גדול יותר.</div></div></details>`);
  cards.push(`<details><summary><span>הכרזות לוג שמפספסות את הרף</span><span class="badge b-risk">${ld.length}</span></summary>
    <div class="body">${ld.slice(0,8).map(x=>`<div>· <span class="mono">${x.axis}</span> ב־<span class="mono">${canonSlug(x.sweep)}</span>: הלוג קורא <span class="mono">${esc(x.ledger)}</span>, והמדידה מול הבסיס היא ${money(x.best_delta)} לחלון.</div>`).join('')}
    <div class="small" style="margin-top:6px">הסיבה: הלוג משווה את הערך הטוב לברירת המחדל של הציר. כשהברירת מחדל היא לא DEFAULTS, פסק הדין מתנפח.</div></div></details>`);
  if(single.length) cards.push(`<details><summary><span>ציר עם ערך אחד שסומן MATERIAL</span><span class="badge b-risk">${single.length}</span></summary>
    <div class="body">${single.map(x=>`<div>· <span class="mono">${x.axis}=${x.value}</span> ב־<span class="mono">${canonSlug(x.sweep)}</span>. ציר עם ערך אחד לא יכול להראות אפקט.</div>`).join('')}</div></details>`);
  cards.push(`<details><summary><span>רשומות חסרות או קטומות</span><span class="badge b-noise">${trunc.length}</span></summary>
    <div class="body">${trunc.map(x=>`<div>· <span class="mono">${canonSlug(x.sweep)}</span>: ${x.top?`רק ${x.top} שורות בטבלה העליונה`:`${x.all} שורות מול ${x.declared} שהוצהרו`}</div>`).join('')||'<div>אין.</div>'}</div></details>`);
  document.getElementById('suspects').innerHTML=cards.join('');
}

/* ---------- wiring ---------- */
document.getElementById('segX').onclick=e=>{
  if(!e.target.dataset.x) return;
  scX=e.target.dataset.x;
  [...e.currentTarget.children].forEach(b=>b.classList.toggle('on',b===e.target));
  drawScatter();
};
document.getElementById('segY').onclick=e=>{
  if(!e.target.dataset.y) return;
  scY=e.target.dataset.y;
  [...e.currentTarget.children].forEach(b=>b.classList.toggle('on',b===e.target));
  drawScatter();
};
document.getElementById('onlyMat').onchange=e=>{onlyMat=e.target.checked;drawScatter();};
document.getElementById('segD').onclick=e=>{
  if(!e.target.dataset.d) return;
  distMode=e.target.dataset.d;
  [...e.currentTarget.children].forEach(b=>b.classList.toggle('on',b===e.target));
  drawDist();
};
document.getElementById('segB').onclick=e=>{
  if(!e.target.dataset.b) return;
  barMode=e.target.dataset.b;
  [...e.currentTarget.children].forEach(b=>b.classList.toggle('on',b===e.target));
  drawBars();
};
function drawAll(){ drawBars(); drawDist(); drawScatter(); drawAxes(); drawHeat(); }
drawAxisSel(); drawHeatSel(); initTable(); drawSuspects(); drawAll();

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
function candRows(){
  return CFG.map(c => {
    const s = SW[c.si], p = {};
    CAND_ALL.forEach(k => { if(c.p[k] != null && c.p[k] !== "") p[k] = String(c.p[k]); });
    p.VMax = s.vmax != null ? "$" + s.vmax : null;
    p.BaseSize = s.base_size != null ? String(s.base_size) : null;
    p.MaxPair = s.maxpair != null ? String(s.maxpair) : null;
    p.KellyHardCap = s.kcap != null ? "$" + s.kcap : null;
    p.SliceAlpha = s.kalpha != null ? String(s.kalpha) : null;
    return {g:[shortSweep(c.si), c.id], p:p, q:(c.id + " " + (c.rawId || "") + " " + IDS[c.si])};
  });
}
const CAND_STICKY = ["בלוק", "הגדרה"];

(function candMatrix(){
  const tbl = document.getElementById("candMatrix");
  if(!tbl) return;
  const qEl = document.getElementById("cmQ"), bEl = document.getElementById("cmBlock");
  const chEl = document.getElementById("cmChanged"), naEl = document.getElementById("cmHideNA");
  const cntEl = document.getElementById("cmCount");
  const esc2 = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
  const rows = candRows();
  const blocks = [...new Set(rows.map(r => r.g[0]))];
  bEl.innerHTML = '<option value="">כל הבלוקים</option>' +
    blocks.map(b => `<option value="${esc2(b)}">${esc2(b)}</option>`).join("");
  const eff = (p, k) => { const v = p[k]; return (v == null || v === "") ? CAND_DEFAULTS[k] : v; };
  const isOn = v => { const s = String(v).toLowerCase(); return s === "true" || s === "on" || s === "yes"; };
  const isOff = v => { const s = String(v).toLowerCase(); return s === "false" || s === "off"; };
  const normVal = v => { const s = String(v == null ? "" : v).toLowerCase(); return isOn(s) ? "on" : isOff(s) ? "off" : s; };
  function cellHTML(k, p){
    const v = eff(p, k);
    if(v == null || v === "") return `<td class="cell-na" data-k="${esc2(k)}"></td>`;
    const s = String(v);
    const d = CAND_DEFAULTS[k];
    const mod = d == null || normVal(d) !== normVal(s);
    if(isOn(s)) return `<td data-k="${esc2(k)}"><span class="v val-on">on</span></td>`;
    if(isOff(s)) return `<td data-k="${esc2(k)}"><span class="v val-off">off</span></td>`;
    return `<td data-k="${esc2(k)}"><span class="v${mod ? " val-mod" : ""}">${esc2(s)}</span></td>`;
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
    const changed = k => shown.some(r => normVal(eff(r.p, k) ?? "") !== normVal(CAND_DEFAULTS[k] ?? ""));
    const defined = k => shown.some(r => { const v = eff(r.p, k); return v != null && v !== ""; });
    let cols = CAND_ALL;
    if(chEl.checked) cols = cols.filter(changed);
    if(naEl.checked) cols = cols.filter(defined);
    const head = `<thead><tr>${CAND_STICKY.map((h, i) =>
      `<th class="col-stick-${i + 1}">${esc2(h)}</th>`).join("")}${cols.map(k =>
      `<th data-k="${esc2(k)}" class="${CAND_RUN.indexOf(k) >= 0 ? "arg-col" : "param-col"}">${esc2(k)}</th>`).join("")}<th class="he-col">סטטוס</th></tr></thead>`;
    const defRow = `<tr class="defaults-row">${CAND_STICKY.map((_, i) =>
      `<td class="col-stick-${i + 1}">${i === 0 ? "DEFAULTS" : i === 1 ? "DEFAULTS.json" : "—"}</td>`).join("")}${cols.map(k =>
      cellHTML(k, {})).join("")}<td>—</td></tr>`;
    const body = shown.map(r => `<tr>${r.g.map((v, i) =>
      `<td class="col-stick-${i + 1}">${esc2(v)}</td>`).join("")}${cols.map(k =>
      cellHTML(k, r.p)).join("")}<td><span class="pill pass">נמדד</span></td></tr>`).join("");
    tbl.innerHTML = head + `<tbody>${defRow}${body}</tbody>`;
    cntEl.textContent = `${shown.length} מתוך ${rows.length} שורות · ${cols.length} עמודות פרמטר`;
  }
  qEl.oninput = render; bEl.onchange = render; chEl.onchange = render; naEl.onchange = render;
  render();
})();



/* ---------- gates matrix (section 03, table 2) ---------- */
(function gatesMatrix(){
  const headEl = document.getElementById('gatesHead');
  const bodyEl = document.getElementById('gatesBody');
  const countEl = document.getElementById('gatesCount');
  if(!headEl || !bodyEl) return;
  const passed = c => c.d >= BAR && c.tail <= SW[c.si].base.tail + 5;
  const cell = (st, val) => {
    const cls = st === true ? 'g-pass' : st === false ? 'g-fail' : 'g-na';
    const txt = st === true ? 'עובר' : st === false ? 'לא עובר' : '—';
    const sval = String(val);
    const vhtml = /[\u0590-\u05FF]/.test(sval) ? sval : bdi(sval);
    return `<td class="${cls}">${vhtml}<span class="g-note">${txt}</span></td>`;
  };
  const rowsDef = [
    {name:'DELTA_NET_0_USD_W', sub:'Δ לחלון ≥ +$' + BAR.toFixed(2) + '/w מול בסיס הבלוק',
     val:c => money(c.d), st:c => c.d >= BAR},
    {name:'TAIL_DELTA_PP', sub:'לא יותר מ־5pp מעל בסיס הבלוק',
     val:c => SW[c.si].base.tail + '% → ' + c.tail + '%', st:c => c.tail <= SW[c.si].base.tail + 5},
  ];
  function renderGates(cols){
    cols = cols || CFG;
    if(countEl) countEl.textContent = cols.length + ' מתוך ' + CFG.length + ' עמודות';
    if(!cols.length){
      headEl.innerHTML = '<tr><th>תנאי מעבר</th></tr>';
      bodyEl.innerHTML = '<tr><td class="gates-empty">אין הגדרות התואמות לסינון הנוכחי.</td></tr>';
      return;
    }
    headEl.innerHTML = '<tr><th>תנאי מעבר</th>' + cols.map(c =>
      `<th><span class="mono">${c.id}</span></th>`).join('') + '</tr>';
    bodyEl.innerHTML =
      '<tr class="gates-verdict-row"><td class="gate-name">פסק דין<span class="g-sub">כל 2 התנאים יחד (AND)</span></td>' +
      cols.map(c => {
        const ok = passed(c);
        return `<td class="${ok ? 'g-pass' : 'g-fail'}">${ok ? 'עבר' : 'לא עבר'}<span class="g-note">${BADGE[c.b].replace(/<[^>]+>/g, '')}</span></td>`;
      }).join('') + '</tr>' +
      rowsDef.map(g => '<tr><td class="gate-name">' + g.name + '<span class="g-sub">' + g.sub + '</span></td>' +
        cols.map(c => cell(g.st(c), g.val(c))).join('') + '</tr>').join('');
  }
  window.__renderGates = renderGates;
  renderGates(filtered);
  const pc = document.getElementById('promCount'); if(pc) pc.textContent = String(PROM_ROWS.length);
  const pt = document.getElementById('promTotal'); if(pt) pt.textContent = String(CFG.length);
})();

/* ---- §04 account-value chart: TradingView style ---- */
(function eqChart(){
  const BKHE = {material:"מעל הרף", risk:"בקרת סיכון", below:"מתחת לבסיס", noise:"רעש"};
  const S = CFG.filter(c => c.eqs && c.eqs.length).map(c => ({
    label: shortSweep(c.si) + " " + c.id, verdict: c.b, vhe: BKHE[c.b] || c.b,
    block: shortSweep(c.si), b0: c.b0 || 0, eq: c.eqs }));
  window.renderTVEquityChart({
    boxId: "eqChart1", countId: "eqCount1", shownId: "eqShown1",
    verdictId: "eqVerdict1", groupId: "eqGroup1", legendId: "eqLegend1",
    series: S, totalPlanned: CFG.length,
    allVerdictLabel: "כל התוצאות",
    verdictLabel: v => BKHE[v] || v,
    verdictColor: s => COLOR[s.verdict] || "#8fa0b6",
    emptyHtml: "אין נתוני ערך לפי חלון בבנייה זו — לוגי החלונות של שלב 1 נוקו לאחר ההרצה, ולכן אין סדרת חלונות לשחזר. הגרף יתמלא אוטומטית בבנייה שתקרא drawdown.json תקין."
  });
})();

