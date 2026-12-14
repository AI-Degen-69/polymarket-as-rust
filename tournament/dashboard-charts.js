/* Shared TradingView-style equity chart & nice-axis tick utilities (Stages 1-5).
   Inlined into each standalone stage dashboard HTML by the stage builders. */
(function(){
  "use strict";

  function niceStep(span, targetTicks, steps){
    if(!Number.isFinite(span) || span <= 0) return 1;
    const raw = span / Math.max(2, targetTicks || 6);
    const pow = Math.pow(10, Math.floor(Math.log10(raw)));
    const norm = raw / pow;
    const allowed = steps || [1, 2, 2.5, 5, 10];
    for(let i = 0; i < allowed.length; i++){
      if(norm <= allowed[i] * 1.0001) return allowed[i] * pow;
    }
    return 10 * pow;
  }

  function tvNiceTicks(minVal, maxVal, targetTicks, opts){
    opts = opts || {};
    let lo = minVal, hi = maxVal;
    if(!Number.isFinite(lo) || !Number.isFinite(hi)) return { lo: 0, hi: 100, step: 25, ticks: [0,25,50,75,100] };
    if(lo === hi){ lo -= 10; hi += 10; }
    const pad = (hi - lo) * (opts.padFrac != null ? opts.padFrac : 0.05);
    const step = niceStep((hi - lo) + 2 * pad, targetTicks || 6, opts.steps);
    let nLo = Math.floor((lo - pad) / step) * step;
    let nHi = Math.ceil((hi + pad) / step) * step;
    if(opts.clampMin != null && nLo < opts.clampMin) nLo = opts.clampMin;
    const ticks = [];
    const decimals = step < 1 ? Math.max(1, -Math.floor(Math.log10(step)) + 1) : 0;
    const fix = v => Number(v.toFixed(Math.min(6, decimals + 2)));
    for(let v = nLo, guard = 0; v <= nHi + step * 1e-6 && guard < 40; v += step, guard++){
      const fv = fix(v);
      ticks.push(Math.abs(fv) < 1e-9 ? 0 : fv);
    }
    return { lo: nLo, hi: nHi, step: step, ticks: ticks };
  }

  function niceWindowTicks(N, targetTicks){
    if(!N || N <= 0) return [0];
    const step = niceStep(N, targetTicks || 8, [1, 2, 2.5, 5, 10]);
    const ticks = [];
    for(let x = 0; x <= N; x += step){
      ticks.push(Math.round(x));
    }
    if(ticks.length && N - ticks[ticks.length - 1] > step * 0.45){
      ticks.push(N);
    }
    return ticks;
  }

  function fmtAxisDollar(v, step){
    const abs = Math.abs(v);
    const sign = v < -1e-9 ? "−$" : "$";
    if(step != null && step < 1){
      const d = step < 0.05 ? 2 : (step < 0.5 ? 2 : 1);
      return sign + abs.toFixed(d);
    }
    return sign + Math.round(abs).toLocaleString("en-US");
  }

  function fmtSignedDollar(v){
    return (v < 0 ? "−$" : "+$") + Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function buildDateLookup(poolObj){
    if(!poolObj || typeof poolObj !== "object") return null;
    const entries = Object.entries(poolObj).sort((a, b) => a[0].localeCompare(b[0]));
    if(!entries.length) return null;
    const arr = [];
    entries.forEach(([dt, cnt]) => {
      const n = +cnt || 0;
      for(let i = 0; i < n; i++) arr.push(dt);
    });
    return arr.length ? arr : null;
  }

  function shortDate(iso){
    if(!iso) return "";
    const parts = String(iso).split("-");
    if(parts.length !== 3) return iso;
    const mos = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
    const m = mos[(+parts[1]) - 1] || parts[1];
    return m + " " + String(+parts[2]);
  }

  function escHtml(s){
    return String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
  }

  function renderTVEquityChart(opts){
    const box = document.getElementById(opts.boxId);
    if(!box) return;
    const S = opts.series || [];
    const cnt = opts.countId ? document.getElementById(opts.countId) : null;
    const shownEl = opts.shownId ? document.getElementById(opts.shownId) : null;
    const vSel = opts.verdictId ? document.getElementById(opts.verdictId) : null;
    const gSel = opts.groupId ? document.getElementById(opts.groupId) : null;
    const leg = opts.legendId ? document.getElementById(opts.legendId) : null;
    if(cnt) cnt.textContent = S.length + " הגדרות עם נתוני חלונות";
    if(!S.length){
      if(vSel) vSel.innerHTML = `<option value="">${escHtml(opts.allVerdictLabel || "כל פסקי הדין")}</option>`;
      if(shownEl) shownEl.textContent = "0 מתוך " + (opts.totalPlanned || 0) + " קווים";
      box.innerHTML = `<p class="small" style="padding:18px 8px">${opts.emptyHtml || "אין נתוני ערך לפי חלון בבנייה זו."}</p>`;
      return;
    }

    const verdicts = [...new Set(S.map(s => s.verdict))].sort();
    if(vSel){
      let html = `<option value="">${escHtml(opts.allVerdictLabel || "כל פסקי הדין")}</option>`;
      if(opts.eligFilterLabel){
        html += `<option value="__elig">${escHtml(opts.eligFilterLabel)} (${S.filter(s => s.elig).length})</option>`;
      }
      html += verdicts.map(v => {
        const lbl = opts.verdictLabel ? opts.verdictLabel(v) : v;
        return `<option value="${escHtml(v)}">${escHtml(lbl)} (${S.filter(s => s.verdict === v).length})</option>`;
      }).join("");
      vSel.innerHTML = html;
    }

    const PAL = ["#26a69a","#2962ff","#f7931a","#ab47bc","#ef5350","#42a5f5","#66bb6a","#ffa726","#ec407a","#26c6da","#d4e157","#8d6e63"];
    const hidden = new Set();
    const dateByIdx = buildDateLookup(opts.pool);
    const matchV = (s, vf) => !vf || (vf === "__elig" ? !!s.elig : s.verdict === vf);

    function colors(mode){
      if(mode === "verdict"){
        if(opts.verdictColor) return S.map(opts.verdictColor);
        return S.map(s => s.verdict === "APPROVED" ? "#26a69a" : /^FAIL/.test(s.verdict) ? "#ef5350" : "#f59e0b");
      }
      if(mode === "config") return S.map((s, i) => PAL[i % PAL.length]);
      const key = mode === "block" ? (s => s.block) : (s => s.grp || s.block);
      const keys = [...new Set(S.map(key))], at = {};
      keys.forEach((k, i) => at[k] = PAL[i % PAL.length]);
      return S.map(s => at[key(s)]);
    }

    const gradId = "tvGrad_" + opts.boxId;

    function render(){
      const vf = vSel ? vSel.value : "", mode = gSel ? gSel.value : "config", cols = colors(mode);
      const visIdx = S.map((s, i) => i).filter(i => !hidden.has(i) && matchV(S[i], vf));
      if(shownEl) shownEl.textContent = visIdx.length + " מתוך " + S.length + " קווים";
      if(!visIdx.length){
        box.innerHTML = '<p class="small" style="padding:18px 8px">אין קווים בסינון הנוכחי.</p>';
        if(leg) leg.innerHTML = "";
        return;
      }

      const N = Math.max(...visIdx.map(i => S[i].eq.length));
      let rawLo = Infinity, rawHi = -Infinity;
      let leadIdx = visIdx[0], leadFin = -Infinity;
      visIdx.forEach(i => {
        const s = S[i];
        if(s.b0 < rawLo) rawLo = s.b0;
        if(s.b0 > rawHi) rawHi = s.b0;
        for(let k = 0; k < s.eq.length; k++){
          const a = s.b0 + s.eq[k];
          if(a < rawLo) rawLo = a;
          if(a > rawHi) rawHi = a;
        }
        const fin = s.b0 + s.eq[s.eq.length - 1];
        if(fin > leadFin){ leadFin = fin; leadIdx = i; }
      });

      const yScale = tvNiceTicks(rawLo, rawHi, 6, { padFrac: 0.05 });
      const xTicks = niceWindowTicks(N, 9);
      const lo = yScale.lo, hi = yScale.hi;

      const W = 1140, H = 415, pL = 16, pR = 78, pT = 16, pB = 42, pw = W - pL - pR, ph = H - pT - pB;
      const X = x => pL + pw * x / N;
      const Y = v => pT + ph * (1 - (v - lo) / ((hi - lo) || 1));

      let svg = `<div class="tv-chart-wrap"><svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="ערך חשבון לאורך חלונות">`;
      svg += `<defs><linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${cols[leadIdx]}" stop-opacity="0.16"/><stop offset="100%" stop-color="${cols[leadIdx]}" stop-opacity="0.0"/></linearGradient></defs>`;

      // Plot background
      svg += `<rect x="${pL}" y="${pT}" width="${pw}" height="${ph}" fill="#0b0f17"/>`;

      // Horizontal gridlines & right-side TradingView price scale
      const yLastLead = Y(leadFin);
      yScale.ticks.forEach(v => {
        const y = Y(v);
        if(y < pT - 1 || y > pT + ph + 1) return;
        const isZero = Math.abs(v) < 1e-9;
        svg += `<line x1="${pL}" x2="${W - pR}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" stroke="${isZero ? "#334155" : "#182234"}" stroke-width="${isZero ? 1.1 : 1}"${isZero ? ' stroke-dasharray="4 3"' : ""}/>`;
        if(Math.abs(y - yLastLead) >= 13){
          svg += `<text x="${W - pR + 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="start" font-size="10.5" fill="${isZero ? "#cbd5e1" : "#8fa0b6"}" font-family="var(--mono)">${fmtAxisDollar(v, yScale.step)}</text>`;
        }
      });

      // Vertical gridlines & clean round window ticks on bottom axis
      xTicks.forEach(x => {
        const gx = X(x);
        svg += `<line x1="${gx.toFixed(1)}" x2="${gx.toFixed(1)}" y1="${pT}" y2="${pT + ph}" stroke="#151e2e" stroke-width="1"/>`;
        svg += `<line x1="${gx.toFixed(1)}" x2="${gx.toFixed(1)}" y1="${pT + ph}" y2="${pT + ph + 4}" stroke="#334155" stroke-width="1"/>`;
        const dtLbl = (dateByIdx && x > 0 && x <= dateByIdx.length) ? shortDate(dateByIdx[x - 1]) : (dateByIdx && x === 0 ? shortDate(dateByIdx[0]) : "");
        svg += `<text x="${gx.toFixed(1)}" y="${pT + ph + 16}" text-anchor="middle" font-size="10.5" fill="#94a3b8" font-family="var(--mono)">${x}</text>`;
        if(dtLbl){
          svg += `<text x="${gx.toFixed(1)}" y="${pT + ph + 29}" text-anchor="middle" font-size="9" fill="#64748b" font-family="var(--mono)">${escHtml(dtLbl)}</text>`;
        }
      });

      // Axis hairlines (right price axis + bottom time/window axis)
      svg += `<line x1="${W - pR}" x2="${W - pR}" y1="${pT}" y2="${pT + ph}" stroke="#253348" stroke-width="1"/>`;
      svg += `<line x1="${pL}" x2="${W - pR}" y1="${pT + ph}" y2="${pT + ph}" stroke="#253348" stroke-width="1"/>`;

      // Subtle TradingView area fill under leading curve
      {
        const s = S[leadIdx];
        let area = `M${X(0).toFixed(1)},${Y(s.b0).toFixed(1)}`;
        for(let k = 0; k < s.eq.length; k++){
          area += ` L${X(k + 1).toFixed(1)},${Y(s.b0 + s.eq[k]).toFixed(1)}`;
        }
        area += ` L${X(s.eq.length).toFixed(1)},${(pT + ph).toFixed(1)} L${X(0).toFixed(1)},${(pT + ph).toFixed(1)} Z`;
        svg += `<path d="${area}" fill="url(#${gradId})" pointer-events="none"/>`;
      }

      // Equity series lines
      visIdx.forEach(i => {
        const s = S[i];
        const isLead = i === leadIdx;
        let d = `M${X(0).toFixed(1)},${Y(s.b0).toFixed(1)}`;
        for(let k = 0; k < s.eq.length; k++){
          d += ` L${X(k + 1).toFixed(1)},${Y(s.b0 + s.eq[k]).toFixed(1)}`;
        }
        svg += `<path d="${d}" fill="none" stroke="${cols[i]}" stroke-width="${isLead ? 1.9 : 1.35}" opacity="${isLead ? 0.98 : 0.82}" pointer-events="none"/>`;
      });

      // TradingView right-axis "last price" pill for leading curve
      {
        const yLast = Y(leadFin);
        const col = cols[leadIdx];
        svg += `<line x1="${pL}" x2="${W - pR}" y1="${yLast.toFixed(1)}" y2="${yLast.toFixed(1)}" stroke="${col}" stroke-width="0.9" stroke-dasharray="2 3" opacity="0.55" pointer-events="none"/>`;
        svg += `<rect x="${W - pR + 2}" y="${(yLast - 9.5).toFixed(1)}" width="${pR - 4}" height="19" rx="3" fill="${col}" pointer-events="none"/>`;
        svg += `<text x="${W - pR + 7}" y="${(yLast + 3.5).toFixed(1)}" text-anchor="start" font-size="10" font-weight="700" fill="#081018" font-family="var(--mono)" pointer-events="none">${fmtAxisDollar(leadFin, yScale.step)}</text>`;
      }

      // Interactive crosshair layer + hit target
      svg += `<g class="eq-cross" style="display:none" pointer-events="none"></g>`;
      svg += `<rect class="eq-hit" x="${pL}" y="${pT}" width="${pw}" height="${ph}" fill="transparent"/>`;
      svg += `</svg></div>`;
      box.innerHTML = svg;

      if(leg){
        leg.innerHTML = S.map((s, i) => {
          const fin = s.b0 + s.eq[s.eq.length - 1], off = hidden.has(i) || !matchV(s, vf);
          const vDisp = s.vhe || s.verdict;
          return `<button type="button" class="eq-chip${off ? " off" : ""}" data-i="${i}" title="${escHtml(s.label)} · ${escHtml(vDisp)}"><i style="background:${cols[i]}"></i><bdi dir="ltr">${escHtml(s.label)}</bdi> <span class="mono"><bdi dir="ltr">${fmtSignedDollar(fin)}</bdi></span></button>`;
        }).join("");
        leg.querySelectorAll(".eq-chip").forEach(ch => ch.onclick = () => {
          const i = +ch.dataset.i;
          if(hidden.has(i)) hidden.delete(i); else hidden.add(i);
          render();
        });
      }

      const svgEl = box.querySelector("svg"), hit = box.querySelector(".eq-hit"), cross = box.querySelector(".eq-cross"), tip = document.getElementById("tip");
      hit.addEventListener("mousemove", e => {
        const r = svgEl.getBoundingClientRect();
        const mx = (e.clientX - r.left) / r.width * W;
        const my = Math.max(pT, Math.min(pT + ph, (e.clientY - r.top) / r.height * H));
        const k = Math.max(0, Math.min(N, Math.round((mx - pL) / pw * N)));
        const curYVal = lo + (1 - (my - pT) / ph) * (hi - lo);
        const cx = X(k);

        const near = visIdx.filter(i => k <= S[i].eq.length)
          .map(i => ({ i, d: Math.abs(Y(k === 0 ? S[i].b0 : S[i].b0 + S[i].eq[k - 1]) - my) }))
          .sort((a, b) => a.d - b.d).slice(0, 8);

        // TradingView dual dashed crosshair + live axis tags
        let ov = `<line x1="${cx.toFixed(1)}" x2="${cx.toFixed(1)}" y1="${pT}" y2="${pT + ph}" stroke="#788ca8" stroke-width="1" stroke-dasharray="3 3"/>`;
        ov += `<line x1="${pL}" x2="${W - pR}" y1="${my.toFixed(1)}" y2="${my.toFixed(1)}" stroke="#788ca8" stroke-width="1" stroke-dasharray="3 3"/>`;
        near.forEach(n => {
          const s = S[n.i], v = k === 0 ? s.b0 : s.b0 + s.eq[k - 1];
          ov += `<circle cx="${cx.toFixed(1)}" cy="${Y(v).toFixed(1)}" r="3.5" fill="${cols[n.i]}" stroke="#0b0f17" stroke-width="1.4"/>`;
        });
        // Live Y-axis price pill
        ov += `<rect x="${W - pR + 2}" y="${(my - 9.5).toFixed(1)}" width="${pR - 4}" height="19" rx="3" fill="#2a364c" stroke="#64748b" stroke-width="0.8"/>`;
        ov += `<text x="${W - pR + 7}" y="${(my + 3.5).toFixed(1)}" text-anchor="start" font-size="10" font-weight="700" fill="#f1f5f9" font-family="var(--mono)">${fmtAxisDollar(curYVal, yScale.step)}</text>`;
        // Live X-axis window (+ UTC date) pill
        const dtTag = (dateByIdx && k > 0 && k <= dateByIdx.length) ? (" · " + shortDate(dateByIdx[k - 1])) : "";
        const xLbl = (k === 0 ? "W0" : ("W" + k)) + dtTag;
        const xw = Math.max(46, xLbl.length * 6.5 + 12);
        const bx = Math.max(pL, Math.min(W - pR - xw, cx - xw / 2));
        ov += `<rect x="${bx.toFixed(1)}" y="${(pT + ph + 3).toFixed(1)}" width="${xw.toFixed(1)}" height="18" rx="3" fill="#2a364c" stroke="#64748b" stroke-width="0.8"/>`;
        ov += `<text x="${(bx + xw / 2).toFixed(1)}" y="${(pT + ph + 15.5).toFixed(1)}" text-anchor="middle" font-size="10" font-weight="700" fill="#f1f5f9" font-family="var(--mono)">${escHtml(xLbl)}</text>`;

        cross.innerHTML = ov;
        cross.style.display = "";

        if(tip){
          const dtTitle = (dateByIdx && k > 0 && k <= dateByIdx.length) ? (" · " + dateByIdx[k - 1]) : "";
          const lines = near.map(n => {
            const s = S[n.i];
            const close = k === 0 ? s.b0 : s.b0 + s.eq[k - 1];
            const open = k <= 1 ? s.b0 : s.b0 + s.eq[k - 2];
            const vDisp = s.vhe || s.verdict;
            return `<span style="color:${cols[n.i]}">●</span> <b><bdi dir="ltr">${escHtml(s.label)}</bdi></b> <bdi dir="ltr">${escHtml(vDisp)}</bdi><br>פתיחה <bdi dir="ltr">${fmtSignedDollar(open)}</bdi> ← סגירה <bdi dir="ltr">${fmtSignedDollar(close)}</bdi>${k === 0 ? "" : ` · Net <bdi dir="ltr">${fmtSignedDollar(close - open)}</bdi>`}`;
          }).join("<br>");
          tip.innerHTML = `<div dir="rtl" style="text-align:right"><b>${k === 0 ? "פתיחת חלון 1" : "סגירת חלון " + k + " מתוך " + N}<bdi dir="ltr">${escHtml(dtTitle)}</bdi></b><br>${lines}</div>`;
          tip.classList.add("on");
          const preferLeft = e.clientX > window.innerWidth * 0.52;
          tip.style.left = (preferLeft ? Math.max(12, e.clientX - 330) : Math.min(e.clientX + 18, window.innerWidth - 350)) + "px";
          tip.style.top = Math.max(12, Math.min(e.clientY - 40, window.innerHeight - 310)) + "px";
        }
      });
      hit.addEventListener("mouseleave", () => {
        cross.style.display = "none";
        if(tip) tip.classList.remove("on");
      });
    }

    if(vSel) vSel.onchange = () => render();
    if(gSel) gSel.onchange = () => render();
    render();
  }

  window.tvNiceTicks = tvNiceTicks;
  window.tvFmtAxisDollar = fmtAxisDollar;
  window.renderTVEquityChart = renderTVEquityChart;
})();
