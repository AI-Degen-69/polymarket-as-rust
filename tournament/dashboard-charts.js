/* Shared TradingView-style chart engine & nice-axis utilities (Stages 1-5).
   Inlined into each standalone stage dashboard HTML by the stage builders. */
(function(){
  "use strict";

  const TV_PAL = ["#26a69a","#2962ff","#f7931a","#ab47bc","#ef5350","#42a5f5","#66bb6a","#ffa726","#ec407a","#26c6da","#d4e157","#8d6e63"];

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
    const pad = (hi - lo) * (opts.padFrac != null ? opts.padFrac : 0.04);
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
    for(let x = 0; x <= N; x += step) ticks.push(Math.round(x));
    if(ticks.length && N - ticks[ticks.length - 1] > step * 0.45) ticks.push(N);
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

  function fmtSignedAxisDollar(v, step){
    if(Math.abs(v) < 1e-9) return "$0";
    const abs = Math.abs(v);
    const sign = v < 0 ? "−$" : "+$";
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
    return (mos[(+parts[1]) - 1] || parts[1]) + " " + String(+parts[2]);
  }

  function escHtml(s){
    return String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
  }

  /* Reusable TradingView dual-crosshair overlay for ANY SVG chart (scatter, line, bar).
     Listens on the SVG itself so interactive data-point tooltips stay clickable/hoverable! */
  function tvAttachCrosshair(svgEl, cfg){
    if(!svgEl || !cfg) return;
    svgEl.classList.add("tv-xhair");
    const NS = "http://www.w3.org/2000/svg";
    const g = document.createElementNS(NS, "g");
    g.setAttribute("class", "tv-cross-g");
    g.setAttribute("pointer-events", "none");
    g.style.display = "none";
    svgEl.appendChild(g);

    const W = cfg.W, H = cfg.H, pL = cfg.pL, pR = cfg.pR, pT = cfg.pT, pB = cfg.pB;
    const pw = W - pL - pR, ph = H - pT - pB;

    svgEl.addEventListener("mousemove", e => {
      const rect = svgEl.getBoundingClientRect();
      if(!rect.width || !rect.height) return;
      const mx = (e.clientX - rect.left) / rect.width * W;
      const my = (e.clientY - rect.top) / rect.height * H;
      if(mx < pL || mx > W - pR || my < pT || my > pT + ph){
        g.style.display = "none";
        return;
      }
      let h = "";
      if(!cfg.noVert){
        h += `<line x1="${mx.toFixed(1)}" x2="${mx.toFixed(1)}" y1="${pT}" y2="${(pT + ph).toFixed(1)}" stroke="#788ca8" stroke-width="1" stroke-dasharray="3 3"/>`;
      }
      if(!cfg.noHoriz){
        h += `<line x1="${pL}" x2="${(W - pR).toFixed(1)}" y1="${my.toFixed(1)}" y2="${my.toFixed(1)}" stroke="#788ca8" stroke-width="1" stroke-dasharray="3 3"/>`;
      }
      if(!cfg.noHoriz && cfg.yMin != null && cfg.yMax != null){
        const yVal = cfg.yMin + (1 - (my - pT) / ph) * (cfg.yMax - cfg.yMin);
        const yTxt = cfg.fmtY ? cfg.fmtY(yVal) : String(Math.round(yVal));
        const yw = Math.max(46, Math.min(pR - 4, yTxt.length * 6.4 + 12));
        h += `<rect x="${(W - pR + 2).toFixed(1)}" y="${(my - 9).toFixed(1)}" width="${yw.toFixed(1)}" height="18" rx="3" fill="#2a364c" stroke="#64748b" stroke-width="0.8"/>`;
        h += `<text x="${(W - pR + 6).toFixed(1)}" y="${(my + 3.5).toFixed(1)}" text-anchor="start" font-size="9.5" font-weight="700" fill="#f1f5f9" font-family="var(--mono)">${escHtml(yTxt)}</text>`;
      }
      if(!cfg.noVert && (cfg.xCats || (cfg.xMin != null && cfg.xMax != null))){
        let xTxt = "";
        if(cfg.xCats && cfg.xCats.length){
          const idx = Math.max(0, Math.min(cfg.xCats.length - 1, Math.round((mx - pL) / pw * (cfg.xCats.length - 1))));
          xTxt = cfg.xCats[idx];
        } else {
          const xVal = cfg.xMin + (mx - pL) / pw * (cfg.xMax - cfg.xMin);
          xTxt = cfg.fmtX ? cfg.fmtX(xVal) : String(Math.round(xVal));
        }
        const xw = Math.max(44, xTxt.length * 6.4 + 12);
        const bx = Math.max(pL, Math.min(W - pR - xw, mx - xw / 2));
        h += `<rect x="${bx.toFixed(1)}" y="${(pT + ph + 3).toFixed(1)}" width="${xw.toFixed(1)}" height="18" rx="3" fill="#2a364c" stroke="#64748b" stroke-width="0.8"/>`;
        h += `<text x="${(bx + xw / 2).toFixed(1)}" y="${(pT + ph + 15).toFixed(1)}" text-anchor="middle" font-size="9.5" font-weight="700" fill="#f1f5f9" font-family="var(--mono)">${escHtml(xTxt)}</text>`;
      }
      g.innerHTML = h;
      g.style.display = "";
    });
    svgEl.addEventListener("mouseleave", () => { g.style.display = "none"; });
  }

  /* Main TradingView Equity / Cumulative PnL Chart (Stages 1-5) */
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

    // Default coloring by group (Delay/Arm/Track) when multiple groups exist so lines organize visually
    if(gSel && opts.defaultColorMode && gSel.querySelector(`option[value="${opts.defaultColorMode}"]`)){
      gSel.value = opts.defaultColorMode;
    }

    // Create interactive TradingView control strip directly above the chart box
    let ctrlBar = box.previousElementSibling;
    if(!ctrlBar || !ctrlBar.classList.contains("tv-bar")){
      ctrlBar = document.createElement("div");
      ctrlBar.className = "tv-bar";
      box.parentNode.insertBefore(ctrlBar, box);
    }

    // State: default to Cumulative PnL ($0 start) so lines spread across the full vertical height!
    const state = {
      yMode: "pnl", // "pnl" | "equity"
      delay: "",    // Stage 5 delay filter
      family: "",   // Stage 5 family filter
      grp: "",      // Generic group filter for Stages 2-4
      showBench: false, // Stage 5 optional Benchmark overlay
      hiddenGroups: new Set(),
      hiddenIdx: new Set(),
      expanded: false
    };

    const hasBench = S.some(s => s.isBench);
    const hasDelay = !!(opts.delayPills && opts.delayPills.length);
    const hasFamily = !!(opts.familyPills && opts.familyPills.length);
    const autoGroups = (!hasDelay && S.some(s => s.grp && s.grp !== "—"))
      ? [...new Set(S.map(s => s.grp))].filter(Boolean) : [];
    const dateByIdx = buildDateLookup(opts.pool);
    const matchV = (s, vf) => !vf || (vf === "__elig" ? !!s.elig : s.verdict === vf);

    function groupNameOf(s){
      if(s.isBench) return "בקרה (Benchmark)";
      return s.grp || s.block || "כללי";
    }

    function colors(mode){
      if(mode === "verdict"){
        if(opts.verdictColor) return S.map(opts.verdictColor);
        return S.map(s => s.isBench ? "#f7931a" : s.verdict === "APPROVED" ? "#26a69a" : /^FAIL/.test(s.verdict) ? "#ef5350" : "#ffa726");
      }
      if(mode === "config") return S.map((s, i) => s.isBench ? "#f7931a" : TV_PAL[i % TV_PAL.length]);
      const key = mode === "block" ? (s => s.block) : (s => groupNameOf(s));
      const keys = [...new Set(S.map(key))], at = {};
      keys.forEach((k, i) => at[k] = (k === "בקרה (Benchmark)" ? "#f7931a" : TV_PAL[i % TV_PAL.length]));
      return S.map(s => at[key(s)]);
    }

    function renderCtrlBar(){
      let h = `<div class="tv-grp-pills" role="group" aria-label="מצב ציר Y">` +
        `<button type="button" class="tv-pill${state.yMode === "pnl" ? " on" : ""}" data-ymode="pnl">רווח מצטבר ($ PnL)</button>` +
        `<button type="button" class="tv-pill${state.yMode === "equity" ? " on" : ""}" data-ymode="equity">ערך חשבון</button>` +
        `</div>`;

      if(hasDelay){
        h += `<span class="tv-sep"></span><div class="tv-grp-pills" role="group" aria-label="סינון לפי דיליי">`;
        h += `<button type="button" class="tv-pill${state.delay === "" ? " on" : ""}" data-delay="">כל הדילייז</button>`;
        opts.delayPills.forEach(dp => {
          const n = S.filter(s => !s.isBench && s.delay === dp.v).length;
          h += `<button type="button" class="tv-pill${state.delay === dp.v ? " on" : ""}" data-delay="${escHtml(dp.v)}"${n === 0 ? " disabled" : ""}>${escHtml(dp.label)} <span class="f-count">(${n})</span></button>`;
        });
        h += `</div>`;
      }

      if(hasFamily){
        h += `<span class="tv-sep"></span><div class="tv-grp-pills" role="group" aria-label="סינון לפי משפחה">`;
        h += `<button type="button" class="tv-pill${state.family === "" ? " on" : ""}" data-fam="">כל המשפחות</button>`;
        opts.familyPills.forEach(fp => {
          h += `<button type="button" class="tv-pill${state.family === fp.v ? " on" : ""}" data-fam="${escHtml(fp.v)}">${escHtml(fp.label)}</button>`;
        });
        h += `</div>`;
      }

      if(!hasDelay && autoGroups.length > 1){
        h += `<span class="tv-sep"></span><div class="tv-grp-pills" role="group" aria-label="סינון לפי קבוצה">`;
        h += `<button type="button" class="tv-pill${state.grp === "" ? " on" : ""}" data-grp="">כל הקבוצות</button>`;
        autoGroups.forEach(g => {
          const n = S.filter(s => s.grp === g).length;
          h += `<button type="button" class="tv-pill${state.grp === g ? " on" : ""}" data-grp="${escHtml(g)}">${escHtml(g)} <span class="f-count">(${n})</span></button>`;
        });
        h += `</div>`;
      }

      if(hasBench){
        const bn = S.filter(s => s.isBench && (!state.delay || s.delay === state.delay)).length;
        h += `<span class="tv-sep"></span><button type="button" class="tv-pill${state.showBench ? " bench-on" : ""}" data-bench="1">${state.showBench ? "✓ בקרה מוצגת" : "+ הוסף בקרה (Benchmark)"} <span class="f-count">(${bn})</span></button>`;
      }

      ctrlBar.innerHTML = h;
      ctrlBar.querySelectorAll("[data-ymode]").forEach(b => b.onclick = () => { state.yMode = b.dataset.ymode; render(); });
      ctrlBar.querySelectorAll("[data-delay]").forEach(b => b.onclick = () => { state.delay = b.dataset.delay; render(); });
      ctrlBar.querySelectorAll("[data-fam]").forEach(b => b.onclick = () => { state.family = b.dataset.fam; render(); });
      ctrlBar.querySelectorAll("[data-grp]").forEach(b => b.onclick = () => { state.grp = b.dataset.grp; render(); });
      const bb = ctrlBar.querySelector("[data-bench]");
      if(bb) bb.onclick = () => { state.showBench = !state.showBench; render(); };
    }

    const gradId = "tvGrad_" + opts.boxId;

    function baseOf(s){ return state.yMode === "pnl" ? 0 : (s.b0 || 0); }

    function passesFilters(s){
      const vf = vSel ? vSel.value : "";
      if(!matchV(s, vf)) return false;
      if(hasBench && s.isBench){
        if(!state.showBench) return false;
        if(hasDelay && state.delay && s.delay !== state.delay) return false;
        return true;
      }
      if(hasDelay && state.delay && s.delay !== state.delay) return false;
      if(hasFamily && state.family && s.family !== state.family) return false;
      if(autoGroups.length > 1 && state.grp && s.grp !== state.grp) return false;
      return true;
    }

    function render(){
      renderCtrlBar();
      const mode = gSel ? gSel.value : "config";
      const cols = colors(mode);
      const filteredIdx = S.map((s, i) => i).filter(i => passesFilters(S[i]));
      const visIdx = filteredIdx.filter(i => !state.hiddenGroups.has(groupNameOf(S[i])) && !state.hiddenIdx.has(i));

      if(shownEl) shownEl.textContent = visIdx.length + " מתוך " + S.length + " קווים";
      if(!visIdx.length){
        box.innerHTML = '<div class="tv-chart-wrap" style="padding:28px 16px;text-align:center"><p class="small">אין קווים בסינון הנוכחי.</p></div>';
        renderLegend(filteredIdx, cols);
        return;
      }

      const N = Math.max(...visIdx.map(i => S[i].eq.length));
      let rawLo = Infinity, rawHi = -Infinity;
      let leadIdx = visIdx[0], leadFin = -Infinity;
      visIdx.forEach(i => {
        const s = S[i], b0 = baseOf(s);
        if(b0 < rawLo) rawLo = b0;
        if(b0 > rawHi) rawHi = b0;
        for(let k = 0; k < s.eq.length; k++){
          const a = b0 + s.eq[k];
          if(a < rawLo) rawLo = a;
          if(a > rawHi) rawHi = a;
        }
        const fin = b0 + s.eq[s.eq.length - 1];
        if(fin > leadFin){ leadFin = fin; leadIdx = i; }
      });

      const yScale = tvNiceTicks(rawLo, rawHi, 7, { padFrac: 0.04 });
      const xTicks = niceWindowTicks(N, 9);
      const lo = yScale.lo, hi = yScale.hi;
      const fmtY = v => state.yMode === "pnl" ? fmtSignedAxisDollar(v, yScale.step) : fmtAxisDollar(v, yScale.step);

      // Taller canvas (H=490) + dual Y-axis (left = start scale + start tags, right = end scale + last & crosshair tags)
      const W = 1160, H = 490, pL = 74, pR = 80, pT = 18, pB = 44, pw = W - pL - pR, ph = H - pT - pB;
      const X = x => pL + pw * x / N;
      const Y = v => pT + ph * (1 - (v - lo) / ((hi - lo) || 1));

      let svg = `<div class="tv-chart-wrap"><svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="ערך חשבון ורווח מצטבר לאורך חלונות">`;
      svg += `<defs><linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${cols[leadIdx]}" stop-opacity="0.14"/><stop offset="100%" stop-color="${cols[leadIdx]}" stop-opacity="0.0"/></linearGradient></defs>`;
      svg += `<rect x="${pL}" y="${pT}" width="${pw}" height="${ph}" fill="#0b0f17"/>`;

      // Distinct starting levels for left-axis start pills
      const startMap = new Map();
      visIdx.forEach(i => {
        const b0 = baseOf(S[i]);
        const key = Math.round(b0);
        if(!startMap.has(key) || i === leadIdx){
          startMap.set(key, { val: b0, isLead: i === leadIdx, col: i === leadIdx ? cols[i] : "#334155" });
        }
      });
      const startTags = [...startMap.values()];
      const yLastLead = Y(leadFin);

      // Horizontal gridlines + DUAL Y-axis ticks (both Left and Right!)
      yScale.ticks.forEach(v => {
        const y = Y(v);
        if(y < pT - 1 || y > pT + ph + 1) return;
        const isZero = Math.abs(v) < 1e-9;
        svg += `<line x1="${pL}" x2="${W - pR}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" stroke="${isZero ? "#334155" : "#182234"}" stroke-width="${isZero ? 1.15 : 1}"${isZero ? ' stroke-dasharray="4 3"' : ""}/>`;
        const lbl = fmtY(v);
        // Right price axis label (skip if colliding with leader end pill)
        if(Math.abs(y - yLastLead) >= 13){
          svg += `<text x="${W - pR + 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="start" font-size="10.5" fill="${isZero ? "#cbd5e1" : "#8fa0b6"}" font-family="var(--mono)">${lbl}</text>`;
        }
        // Left start axis label (skip if colliding with any start tag pill)
        const hitStart = startTags.some(st => Math.abs(y - Y(st.val)) < 13);
        if(!hitStart){
          svg += `<text x="${pL - 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" font-size="10.5" fill="${isZero ? "#cbd5e1" : "#64748b"}" font-family="var(--mono)">${lbl}</text>`;
        }
      });

      // Vertical gridlines + round window ticks + UTC dates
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

      // Left, Right & Bottom axis hairlines
      svg += `<line x1="${pL}" x2="${pL}" y1="${pT}" y2="${pT + ph}" stroke="#253348" stroke-width="1"/>`;
      svg += `<line x1="${W - pR}" x2="${W - pR}" y1="${pT}" y2="${pT + ph}" stroke="#253348" stroke-width="1"/>`;
      svg += `<line x1="${pL}" x2="${W - pR}" y1="${pT + ph}" y2="${pT + ph}" stroke="#253348" stroke-width="1"/>`;

      // Subtle area gradient under leading curve
      {
        const s = S[leadIdx], b0 = baseOf(s);
        let area = `M${X(0).toFixed(1)},${Y(b0).toFixed(1)}`;
        for(let k = 0; k < s.eq.length; k++) area += ` L${X(k + 1).toFixed(1)},${Y(b0 + s.eq[k]).toFixed(1)}`;
        area += ` L${X(s.eq.length).toFixed(1)},${(pT + ph).toFixed(1)} L${X(0).toFixed(1)},${(pT + ph).toFixed(1)} Z`;
        svg += `<path d="${area}" fill="url(#${gradId})" pointer-events="none"/>`;
      }

      // Equity / PnL curves
      visIdx.forEach(i => {
        const s = S[i], b0 = baseOf(s);
        const isLead = i === leadIdx;
        let d = `M${X(0).toFixed(1)},${Y(b0).toFixed(1)}`;
        for(let k = 0; k < s.eq.length; k++) d += ` L${X(k + 1).toFixed(1)},${Y(b0 + s.eq[k]).toFixed(1)}`;
        svg += `<path d="${d}" fill="none" stroke="${cols[i]}" stroke-width="${isLead ? 2.1 : (s.isBench ? 1.6 : 1.4)}" opacity="${isLead ? 1 : (s.isBench ? 0.9 : 0.82)}"${s.isBench ? ' stroke-dasharray="5 3"' : ""} pointer-events="none"/>`;
      });

      // LEFT-axis Start Price Tag(s)
      startTags.forEach(st => {
        const ys = Y(st.val);
        const bg = st.isLead ? st.col : "#1e293b";
        const fg = st.isLead ? "#081018" : "#cbd5e1";
        svg += `<rect x="3" y="${(ys - 9.5).toFixed(1)}" width="${pL - 6}" height="19" rx="3" fill="${bg}"${st.isLead ? "" : ' stroke="#475569" stroke-width="0.8"'} pointer-events="none"/>`;
        svg += `<text x="${pL - 8}" y="${(ys + 3.5).toFixed(1)}" text-anchor="end" font-size="10" font-weight="700" fill="${fg}" font-family="var(--mono)" pointer-events="none">${fmtY(st.val)}</text>`;
      });

      // RIGHT-axis Leader End/Last Price Tag
      {
        const col = cols[leadIdx];
        svg += `<line x1="${pL}" x2="${W - pR}" y1="${yLastLead.toFixed(1)}" y2="${yLastLead.toFixed(1)}" stroke="${col}" stroke-width="0.9" stroke-dasharray="2 3" opacity="0.55" pointer-events="none"/>`;
        svg += `<rect x="${W - pR + 2}" y="${(yLastLead - 9.5).toFixed(1)}" width="${pR - 5}" height="19" rx="3" fill="${col}" pointer-events="none"/>`;
        svg += `<text x="${W - pR + 7}" y="${(yLastLead + 3.5).toFixed(1)}" text-anchor="start" font-size="10" font-weight="700" fill="#081018" font-family="var(--mono)" pointer-events="none">${fmtY(leadFin)}</text>`;
      }

      svg += `<g class="eq-cross" style="display:none" pointer-events="none"></g>`;
      svg += `<rect class="eq-hit" x="${pL}" y="${pT}" width="${pw}" height="${ph}" fill="transparent"/>`;
      svg += `</svg></div>`;
      box.innerHTML = svg;

      renderLegend(filteredIdx, cols);

      // TradingView dual crosshair + live left/right/bottom axis pills + RTL tooltip
      const svgEl = box.querySelector("svg"), hit = box.querySelector(".eq-hit"), cross = box.querySelector(".eq-cross"), tip = document.getElementById("tip");
      hit.addEventListener("mousemove", e => {
        const r = svgEl.getBoundingClientRect();
        const mx = (e.clientX - r.left) / r.width * W;
        const my = Math.max(pT, Math.min(pT + ph, (e.clientY - r.top) / r.height * H));
        const k = Math.max(0, Math.min(N, Math.round((mx - pL) / pw * N)));
        const curYVal = lo + (1 - (my - pT) / ph) * (hi - lo);
        const cx = X(k);

        const near = visIdx.filter(i => k <= S[i].eq.length)
          .map(i => ({ i, d: Math.abs(Y(k === 0 ? baseOf(S[i]) : baseOf(S[i]) + S[i].eq[k - 1]) - my) }))
          .sort((a, b) => a.d - b.d).slice(0, 8);

        let ov = `<line x1="${cx.toFixed(1)}" x2="${cx.toFixed(1)}" y1="${pT}" y2="${pT + ph}" stroke="#788ca8" stroke-width="1" stroke-dasharray="3 3"/>`;
        ov += `<line x1="${pL}" x2="${W - pR}" y1="${my.toFixed(1)}" y2="${my.toFixed(1)}" stroke="#788ca8" stroke-width="1" stroke-dasharray="3 3"/>`;
        near.forEach(n => {
          const s = S[n.i], b0 = baseOf(s), v = k === 0 ? b0 : b0 + s.eq[k - 1];
          ov += `<circle cx="${cx.toFixed(1)}" cy="${Y(v).toFixed(1)}" r="3.6" fill="${cols[n.i]}" stroke="#0b0f17" stroke-width="1.4"/>`;
        });
        // Live RIGHT price pill
        ov += `<rect x="${W - pR + 2}" y="${(my - 9.5).toFixed(1)}" width="${pR - 5}" height="19" rx="3" fill="#2a364c" stroke="#64748b" stroke-width="0.8"/>`;
        ov += `<text x="${W - pR + 7}" y="${(my + 3.5).toFixed(1)}" text-anchor="start" font-size="10" font-weight="700" fill="#f1f5f9" font-family="var(--mono)">${fmtY(curYVal)}</text>`;
        // Live BOTTOM window (+ UTC date) pill
        const dtTag = (dateByIdx && k > 0 && k <= dateByIdx.length) ? (" · " + shortDate(dateByIdx[k - 1])) : "";
        const xLbl = (k === 0 ? "W0" : ("W" + k)) + dtTag;
        const xw = Math.max(46, xLbl.length * 6.5 + 12);
        const bx = Math.max(pL, Math.min(W - pR - xw, cx - xw / 2));
        ov += `<rect x="${bx.toFixed(1)}" y="${(pT + ph + 3).toFixed(1)}" width="${xw.toFixed(1)}" height="18" rx="3" fill="#2a364c" stroke="#64748b" stroke-width="0.8"/>`;
        ov += `<text x="${(bx + xw / 2).toFixed(1)}" y="${(pT + ph + 15.5).toFixed(1)}" text-anchor="middle" font-size="10" font-weight="700" fill="#f1f5f9" font-family="var(--mono)">${escHtml(xLbl)}</text>`;

        cross.innerHTML = ov;
        cross.style.display = "";

        if(tip){
          const dtRaw = (dateByIdx && k > 0 && k <= dateByIdx.length) ? dateByIdx[k - 1] : "";
          const lines = near.map(n => {
            const s = S[n.i], b0 = baseOf(s);
            const close = k === 0 ? b0 : b0 + s.eq[k - 1];
            const open = k <= 1 ? b0 : b0 + s.eq[k - 2];
            const dispName = s.shortLabel || s.label;
            const vDisp = s.vhe || s.verdict;
            return `<span style="color:${cols[n.i]}">●</span> <b><bdi dir="ltr">${escHtml(dispName)}</bdi></b> <bdi dir="ltr">${escHtml(vDisp)}</bdi><br>${state.yMode === "pnl" ? "מצטבר" : "ערך"} <bdi dir="ltr">${state.yMode === "pnl" ? fmtSignedDollar(close) : fmtAxisDollar(close, 0.01)}</bdi>${k === 0 ? "" : ` · חלון <bdi dir="ltr">${fmtSignedDollar(close - open)}</bdi>`}`;
          }).join("<br>");
          const hdr = k === 0
            ? "פתיחת חלון 1"
            : `סגירת חלון <bdi dir="ltr">${k}</bdi> מתוך <bdi dir="ltr">${N}</bdi>${dtRaw ? ` · <bdi dir="ltr">${escHtml(dtRaw)}</bdi>` : ""}`;
          tip.innerHTML = `<div dir="rtl" style="text-align:right"><b>${hdr}</b><br>${lines}</div>`;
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

    function renderLegend(filteredIdx, cols){
      if(!leg) return;
      leg.style.maxHeight = "none";
      leg.style.overflow = "visible";
      const groups = new Map();
      filteredIdx.forEach(i => {
        const g = groupNameOf(S[i]);
        if(!groups.has(g)) groups.set(g, []);
        groups.get(g).push(i);
      });

      const fmtChip = v => state.yMode === "pnl" ? fmtSignedAxisDollar(v, 1) : fmtAxisDollar(v, 1);
      let html = `<div class="tv-legend-bar" style="width:100%">`;
      groups.forEach((idxs, gName) => {
        const off = state.hiddenGroups.has(gName);
        const bestVal = Math.max(...idxs.map(i => baseOf(S[i]) + S[i].eq[S[i].eq.length - 1]));
        const col = cols[idxs[0]];
        html += `<button type="button" class="tv-grp-chip${off ? " off" : ""}" data-gname="${escHtml(gName)}">` +
          `<i style="background:${col}"></i><b>${escHtml(gName)}</b>` +
          `<span class="g-meta">(${idxs.length})</span>` +
          `<span class="mono">שיא <bdi dir="ltr">${fmtChip(bestVal)}</bdi></span></button>`;
      });
      html += `<button type="button" class="tv-expand-btn" data-toggle-exp="1">${state.expanded ? "▲ סגור פירוט הגדרות" : `▼ פירוט הגדרות (${filteredIdx.length})`}</button>`;
      html += `</div>`;

      if(state.expanded){
        html += `<div class="tv-detail-groups" style="width:100%">`;
        groups.forEach((idxs, gName) => {
          const sorted = idxs.slice().sort((a, b) => (S[b].eq[S[b].eq.length - 1]) - (S[a].eq[S[a].eq.length - 1]));
          html += `<div class="tv-detail-card"><div class="tv-detail-hdr"><span>${escHtml(gName)}</span><span class="small">${idxs.length} הגדרות</span></div><div class="tv-detail-chips">`;
          sorted.forEach(i => {
            const s = S[i], fin = baseOf(s) + s.eq[s.eq.length - 1];
            const off = state.hiddenGroups.has(gName) || state.hiddenIdx.has(i);
            const nm = s.shortLabel || s.label;
            html += `<button type="button" class="eq-chip${off ? " off" : ""}" data-i="${i}" title="${escHtml(s.label)}"><i style="background:${cols[i]}"></i><bdi dir="ltr">${escHtml(nm)}</bdi> <span class="mono"><bdi dir="ltr">${fmtChip(fin)}</bdi></span></button>`;
          });
          html += `</div></div>`;
        });
        html += `</div>`;
      }

      leg.innerHTML = html;
      leg.querySelectorAll("[data-gname]").forEach(btn => btn.onclick = () => {
        const g = btn.dataset.gname;
        if(state.hiddenGroups.has(g)) state.hiddenGroups.delete(g); else state.hiddenGroups.add(g);
        render();
      });
      const expBtn = leg.querySelector("[data-toggle-exp]");
      if(expBtn) expBtn.onclick = () => { state.expanded = !state.expanded; render(); };
      leg.querySelectorAll(".eq-chip[data-i]").forEach(ch => ch.onclick = () => {
        const i = +ch.dataset.i;
        if(state.hiddenIdx.has(i)) state.hiddenIdx.delete(i); else state.hiddenIdx.add(i);
        render();
      });
    }

    if(vSel) vSel.onchange = () => render();
    if(gSel) gSel.onchange = () => render();
    render();
  }

  window.TV_PAL = TV_PAL;
  window.tvNiceTicks = tvNiceTicks;
  window.tvFmtAxisDollar = fmtAxisDollar;
  window.tvFmtSignedAxisDollar = fmtSignedAxisDollar;
  window.tvAttachCrosshair = tvAttachCrosshair;
  window.renderTVEquityChart = renderTVEquityChart;
})();
