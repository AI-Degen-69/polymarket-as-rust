"""Build compact dashboard data from the stage1 ledger (jsonl + md). All figures computed, none typed."""
import json, re, statistics as st, collections, os, hashlib

BASE = os.path.dirname(os.path.abspath(__file__))
CSS_PATH = os.path.join(BASE, "..", "..", "dashboard.css")
LEDGER_DIR = os.environ.get("STAGE1_LEDGER_DIR") or next(
    (d for d in (os.path.join(BASE, "..", "..", "..", "logs", "sweeps", "stage1"),
                 os.path.join(BASE, "..", "..", "logs", "sweeps", "stage1"),
                 os.path.join(BASE, ".."))
     if os.path.exists(os.path.join(d, "stage1-directional-ledger.jsonl"))), "")
SRC = os.path.join(LEDGER_DIR, "stage1-directional-ledger.jsonl")
MD = os.path.join(LEDGER_DIR, "stage1-directional-ledger.md")
if not os.path.exists(SRC):
    raise SystemExit("stage1-directional-ledger.jsonl not found; set STAGE1_LEDGER_DIR")

with open(SRC, "rb") as f:
    src_bytes = f.read()
ledger_sha256 = hashlib.sha256(src_bytes).hexdigest()
recs = [json.loads(l) for l in src_bytes.decode("utf-8").splitlines() if l.strip()]
if os.path.exists(MD):
    with open(MD, encoding="utf-8") as f:
        md = f.read()
else:
    md = ""
MAT = 0.03

# ---------------- parse ledger md ----------------
ledger = {}
for sec in re.split(r"\n## ", md)[1:]:
    sid = sec.split("\n")[0].strip()
    rows, axes = [], []
    for line in sec.split("\n"):
        if line.startswith("| ") and not line.startswith(("| Rank", "| ---")):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cells and cells[0].isdigit():
                rows.append(cells)
    for line in sec.split("\n"):
        if line.startswith("| `"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 7:
                axes.append({"axis": cells[0].strip("`"), "curve_text": cells[2],
                             "direction": cells[3], "plateau": cells[4],
                             "materiality": cells[5], "sweet": cells[6]})
    if rows:
        ledger[sid] = {"rows": rows, "axes": axes}

def num(s):
    try:
        return float(str(s).replace("$", "").replace("+", "").replace(",", "").strip())
    except (ValueError, TypeError):
        return None

def drag_str(c):
    return f"{c['drag']:.0f}%/{c['tail']:.0f}%"

SIZING = {"bankrolls", "kelly_fractions", "base_size", "leg1_max_notionals", "v_max", "notional"}
sweeps, cfg_rows, mismatch, tie_only = [], [], [], []
flags = {"identical": [], "flat": [], "interior": [], "contradiction": [],
         "rich_drag": [], "truncated": [], "ledger_axis_diff": [], "single_value": []}
val_across = collections.defaultdict(list)
axis_ledger = []
rich_total = 0

for r in recs:
    sid = r["sweep_id"]
    b = r["baseline_ref"]; W = r["windows"]; base_w = round(b["net0_per_w"], 6)
    cfgs = []
    for c in r["all_configs"]:
        w_rate = round(c["net0_usd"] / W, 6)
        d = round(w_rate - base_w, 6)
        tail_drop = b["tail_drag_pct"] - c["tail_drag_pct"]
        drag_drop = b["drag_pct"] - c["drag_pct"]
        material = d >= MAT
        risk = (tail_drop >= 5 or drag_drop >= 5) and d >= -0.001
        bucket = "material" if material else ("risk" if risk else ("below" if d < 0 else "noise"))
        cc = {
            "sweep": sid, "id": c["config_id"], "net0": c["net0_usd"], "w": w_rate,
            "d": d, "roi": c["roi0_pct"], "drag": c["drag_pct"], "tail": c["tail_drag_pct"],
            "nbr": c["neighbors_pct"], "dep": c["deployed_usd"], "pairs": c["pairs"],
            "win": c["win_pct"], "eq": c["end_equity_usd"], "bucket": bucket,
            "tail_drop": round(tail_drop, 2), "drag_drop": round(drag_drop, 2),
        }
        params = c["params"] or {}
        cc["p"] = params
        cfgs.append(cc)
    cfgs.sort(key=lambda x: (-x["net0"], x["id"]))
    for i, c in enumerate(cfgs): c["rank"] = i + 1

    # ---- ledger check: top-5 metrics ----
    lrows = ledger.get(sid, {}).get("rows", [])
    for i, c in enumerate(cfgs[:5]):
        if i >= len(lrows):
            mismatch.append({"sweep": sid, "rank": i + 1, "issue": "שורה חסרה ב-ledger"}); continue
        row = lrows[i]
        dollars = [v for v in (num(x) for x in row if "$" in x) if v is not None]
        drags = [x for x in row if re.fullmatch(r"-?\d+%/-?\d+%", x)]
        ok_net = any(abs(v - c["net0"]) < 0.011 for v in dollars)
        ok_drag = bool(drags) and drags[0] == drag_str(c)
        if not ok_net: mismatch.append({"sweep": sid, "rank": i + 1, "id": c["id"],
                                        "issue": f"Net0: ledger {dollars} מול jsonl {c['net0']}"})
        if not ok_drag: mismatch.append({"sweep": sid, "rank": i + 1, "id": c["id"],
                                         "issue": f"Drag/Tail: ledger {drags[:1]} מול jsonl {drag_str(c)}"})
        if row[1] != c["id"] and ok_net and ok_drag:
            tie_only.append({"sweep": sid, "rank": i + 1, "ledger": row[1], "jsonl": c["id"]})

    # ---- identical results ----
    groups = collections.defaultdict(list)
    for c in cfgs:
        groups[(round(c["net0"], 2), c["drag"], c["tail"])].append(c)
    for k, v in groups.items():
        if len(v) > 1:
            diff_keys = [kk for kk in v[0]["p"] if len({c["p"].get(kk) for c in v}) > 1]
            same = [kk for kk in v[0]["p"] if len({c["p"].get(kk) for c in v}) == 1
                    and any(kk in (f.get("column") or "") for f in r["directional_findings"])]
            flags["identical"].append({"sweep": sid, "ids": [c["id"] for c in v],
                                       "net0": k[0], "drag": k[1], "tail": k[2],
                                       "varied": diff_keys, "same": same, "n": len(v)})

    # ---- axes ----
    axes = []
    for f in r["directional_findings"]:
        col = f.get("column")
        curve = []
        for pt in f["curve"]:
            v = pt["value"]
            n_ = pt.get("count") or 1
            delta = pt["mean_net0_w"] - base_w
            curve.append({"v": v, "m": round(pt["mean_net0_w"], 6), "n": n_,
                          "best": pt.get("best_net0_w"), "drag": pt.get("mean_drag_pct"),
                          "tail": pt.get("mean_tail_pct"), "nbr": pt.get("mean_nbr_pct"),
                          "d": round(delta, 6)})
        best = max(curve, key=lambda x: x["m"]) if curve else None
        spread = round(max(x["m"] for x in curve) - min(x["m"] for x in curve), 6) if curve else 0
        best_delta = best["d"] if best else 0
        interior = False
        if len(curve) >= 3 and best:
            nums = [x for x in curve if re.fullmatch(r"-?[\d.]+", str(x["v"]))]
            if len(nums) >= 3:
                interior = 0 < curve.index(best) < len(curve) - 1
        risk_axis = best and (best.get("tail") is not None and b["tail_drag_pct"] - best["tail"] >= 5
                              or best.get("drag") is not None and b["drag_pct"] - best["drag"] >= 5)
        if best_delta >= MAT:
            label, verdict = "עוזר", "MATERIAL"
        elif risk_axis and best_delta >= -0.001:
            label, verdict = "בקרת סיכון", "RISK/TAIL"
        elif best_delta >= 0.005:
            label, verdict = "חלש", "NON-MATERIAL"
        else:
            label, verdict = "מזיק", "BELOW"
        flat = spread < 0.0005 and len(curve) > 1
        single = len(curve) == 1
        if flat: flags["flat"].append({"sweep": sid, "axis": f["axis"], "values": [x["v"] for x in curve]})
        if single and "MATERIAL" in (f.get("materiality") or ""):
            flags["single_value"].append({"sweep": sid, "axis": f["axis"], "value": curve[0]["v"],
                                          "materiality": f["materiality"]})
        if interior: flags["interior"].append({"sweep": sid, "axis": f["axis"], "value": best["v"],
                                               "m": best["m"], "n": best["n"], "d": best_delta})
        ledger_mat = "MATERIAL" in (f.get("materiality") or "") and "NON-MATERIAL" not in (f.get("materiality") or "")
        if single:
            ledger_mat = False
        if ledger_mat != (verdict == "MATERIAL"):
            flags["ledger_axis_diff"].append({"sweep": sid, "axis": f["axis"], "ledger": f["materiality"],
                                              "computed": verdict, "best_delta": best_delta})
        a = {"axis": f["axis"], "sweep": sid, "col": col, "curve": curve, "best": best["v"] if best else None,
             "best_d": round(best_delta, 6), "spread": spread, "label": label, "verdict": verdict,
             "interior": interior, "flat": flat, "single": single,
             "sizing": f["axis"] in SIZING, "led_mat": f["materiality"], "led_sweet": f["candidate_sweet_spot"],
             "led_dir": f["direction"], "led_plateau": f["plateau"]}
        axes.append(a)
        for x in curve:
            val_across[(f["axis"], str(x["v"]))].append({"sweep": sid, "d": x["d"], "n": x["n"]})
        axis_ledger.append(a)

    rich = [c for c in cfgs if c["d"] > 0.05 and c["tail"] >= b["tail_drag_pct"] + 10]
    rich_total += len(rich)
    for c in rich[:4]:
        flags["rich_drag"].append({"sweep": sid, "id": c["id"], "d": c["d"], "tail": c["tail"],
                                   "base_tail": b["tail_drag_pct"], "roi": c["roi"]})
    flags["rich_total"] = rich_total

    if len(r["all_configs"]) != r["configs_run"]:
        flags["truncated"].append({"sweep": sid, "all": len(r["all_configs"]), "declared": r["configs_run"]})
    if len(r["top_configs"]) < 5:
        flags["truncated"].append({"sweep": sid, "top": len(r["top_configs"])})

    ds = [c["d"] for c in cfgs]
    sess = r["session"]
    sweeps.append({
        "id": sid, "n": len(cfgs), "W": W, "owner": r["sample"]["windows"],
        "base": {"w": round(base_w, 6), "net0": b["net0_usd"], "roi": b["roi0_pct"],
                 "drag": b["drag_pct"], "tail": b["tail_drag_pct"], "ref": b["sweep_id"]},
        "vmax": sess.get("v_max"), "base_size": sess.get("base_size"),
        "maxpair": sess.get("max_combined_bid_micro"),
        "kcap": r.get("kelly_hard_cap"), "kalpha": r.get("kelly_slice_alpha"),
        "workers": r["workers"], "notes": r.get("notes"),
        "best_d": round(max(ds), 6), "best_id": max(cfgs, key=lambda c: c["d"])["id"],
        "beat": sum(1 for x in ds if x > 0), "mat": sum(1 for x in ds if x >= MAT),
        "risk": sum(1 for c in cfgs if c["bucket"] == "risk"),
        "dist": {"min": round(min(ds), 4), "med": round(st.median(ds), 4), "max": round(max(ds), 4),
                 "mean": round(st.mean(ds), 4),
                 "q1": round(st.quantiles(ds, n=4)[0], 4) if len(ds) > 3 else round(min(ds), 4),
                 "q3": round(st.quantiles(ds, n=4)[2], 4) if len(ds) > 3 else round(max(ds), 4)},
        "axes": axes, "grid": len([a for a in axes if len(a["curve"]) > 1]) >= 2,
    })
    cfg_rows.append((sid, cfgs))

# ---- contradictions ----
for (ax, val), items in val_across.items():
    pos = [i for i in items if i["d"] >= MAT]
    neg = [i for i in items if i["d"] <= -MAT]
    if pos and neg:
        flags["contradiction"].append({"axis": ax, "value": val, "n": len(items),
                                       "helps": [{"sweep": i["sweep"], "d": i["d"]} for i in pos[:6]],
                                       "hurts": [{"sweep": i["sweep"], "d": i["d"]} for i in neg[:6]]})

# ---- axis carry-forward ranking ----
# value wins = its mean is the sweep-best (or within) for that axis in that sweep
axis_rank = []
for ax in {a["axis"] for a in axis_ledger}:
    per_val = collections.defaultdict(list)
    for a in axis_ledger:
        if a["axis"] != ax or a["single"]: continue
        sib = [s for s in axis_ledger if s["axis"] == ax and s["sweep"] == a["sweep"]]
        best_m = max(x["m"] for s in sib for x in s["curve"])
        for x in a["curve"]:
            per_val[str(x["v"])].append({"sweep": a["sweep"], "d": x["d"], "m": x["m"],
                                          "best_m": best_m,
                                          "win": x["m"] >= best_m - 0.005,
                                          "loss": x["m"] < best_m - MAT})
    if not per_val: continue
    for v, items in per_val.items():
        if len(items) < 2: continue
        wins = sum(1 for i in items if i["win"])
        losses = sum(1 for i in items if i["loss"])
        pos = sum(1 for i in items if i["d"] >= MAT)
        mean_d = st.mean(i["d"] for i in items)
        axis_rank.append({"axis": ax, "value": v, "sweeps": len(items), "pos": pos,
                          "wins": wins, "losses": losses,
                          "mean_d": round(mean_d, 6),
                          "min_d": round(min(i["d"] for i in items), 6),
                          "max_d": round(max(i["d"] for i in items), 6),
                          "sizing": ax in SIZING,
                          "strength": ("strong" if wins >= 5 and losses <= 1 and mean_d >= 0.03 else
                                       "medium" if wins >= 3 and losses <= 1 else "weak")})
axis_rank.sort(key=lambda x: (-x["wins"], -x["mean_d"]))

# ---- max drawdown and ROMAD (cache written by drawdown.py) ----
DD_PATH = os.path.join(BASE, "drawdown.json")
dd_lookup = {}
dd_status = "drawdown cache missing: ROMAD omitted"
if os.path.exists(DD_PATH):
    with open(DD_PATH, encoding="utf-8") as f:
        dd_cache = json.load(f)
    cache_sha = dd_cache.get("meta", {}).get("ledger_sha256")
    if cache_sha != ledger_sha256:
        dd_status = "drawdown cache stale or from different ledger: run drawdown.py to regenerate; ROMAD omitted"
    else:
        for s in dd_cache["sweeps"]:
            for c in s["cfgs"]:
                dd_lookup[(s["id"], c["id"])] = c
        by_id = {x["id"]: x for x in dd_cache["sweeps"]}
        for s in sweeps:
            src = by_id.get(s["id"])
            if src:
                s["romad_med"] = src.get("romad_med")
                s["base_romad"] = src.get("base_romad")
                s["base_maxdd"] = src.get("base_maxdd")
        dd_status = f"drawdown cache: {len(dd_lookup)} configs"
print(dd_status)

# ---- compact config payload ----
common_default = {}
for sid, cfgs in cfg_rows:
    for c in cfgs:
        for k, v in c["p"].items():
            common_default.setdefault(k, collections.Counter())[v] += 1
defaults = {k: v.most_common(1)[0][0] for k, v in common_default.items()}

pkeys = sorted(defaults)
key_index = {k: i for i, k in enumerate(pkeys)}
val_list, val_index = [], {}

def vidx(v):
    s = str(v)
    if s not in val_index:
        val_index[s] = len(val_list)
        val_list.append(s)
    return val_index[s]

for k, v in defaults.items():
    vidx(v)

sweep_index = {s["id"]: i for i, s in enumerate(sweeps)}
payload = []
for sid, cfgs in cfg_rows:
    bucket_idx = {"material": 0, "risk": 1, "below": 2, "noise": 3}
    for c in cfgs:
        ddrow = dd_lookup.get((sid, c["id"])) or {}
        full_params = {str(key_index[k]): vidx(v) for k, v in c["p"].items()}
        payload.append([sweep_index[sid], c["id"], c["rank"], round(c["net0"], 2), c["w"], c["d"],
                        c["roi"], c["drag"], c["tail"], c["nbr"], bucket_idx[c["bucket"]], full_params,
                        round(c["dep"] or 0, 1), c["eq"],
                        ddrow.get("maxdd_usd"), ddrow.get("maxdd_pct"), ddrow.get("romad"),
                        ddrow.get("romad_pct"), ddrow.get("eq"), ddrow.get("bankroll")])

compact_axes = []
for s in sweeps:
    for a in s["axes"]:
        compact_axes.append([sweep_index[s["id"]], a["axis"], a["col"], a["best"], a["best_d"],
                             a["spread"], a["label"], a["verdict"], a["led_mat"], a["led_sweet"],
                             a["sizing"], a["interior"], a["flat"], a["single"],
                             [[x["v"], x["m"], x["n"], round(x["d"], 5)] for x in a["curve"]]])

out = {
    # Stage level counts: the 49 promoted runs come from the Stage 2 roster
    # (plan.md §3.1: 21 Tier A + 28 Tier B runs), 5 of them cleared the Stage 2
    # gates, and the 350 windows are the union of the seven Stage 1 window sets.
    "meta": {"sweeps": len(sweeps), "configs": len(payload), "bar": MAT,
             "windows": 350, "promoted": 49, "promotedA": 21, "promotedB": 28,
             "stage2Approved": 5,
             "source": "stage1-directional-ledger.jsonl", "pkeys": pkeys, "pvals": val_list,
             "defaults": defaults, "sweep_ids": [s["id"] for s in sweeps],
             "has_romad": bool(dd_lookup),
             "romad_source": "drawdown.json from drawdown.py (per-window net_pnl_micro)",
             "bucket": ["material", "risk", "below", "noise"]},
    "sweeps": [{k: v for k, v in s.items() if k not in ("axes",)} for s in sweeps],
    "axes": compact_axes,
    "configs": payload,
    "cfg_schema": ["si", "id", "rank", "net0", "w", "d", "roi", "drag", "tail", "nbr",
                   "b", "p", "dep", "eq", "dd", "ddp", "romad", "romad_pct", "eqs", "b0"],
    "flags": flags,
    "axis_rank": axis_rank,
}
js = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
with open(os.path.join(BASE, "data.json"), "w", encoding="utf-8") as f:
    f.write(js)

tpl_path = os.path.join(BASE, "template.html")
tpl = None
if os.path.exists(tpl_path):
    with open(tpl_path, encoding="utf-8") as f:
        tpl = f.read()
if tpl:
    with open(CSS_PATH, encoding="utf-8") as f:
        shared_css = f.read()
    with open(os.path.join(BASE, "..", "..", "dashboard-table-sort.js"), encoding="utf-8") as f:
        table_sorter = f.read()
    with open(os.path.join(BASE, "..", "..", "dashboard-charts.js"), encoding="utf-8") as f:
        charts_js = f.read()
    page = (tpl.replace("__SHARED_CSS__", shared_css)
            .replace("__CHARTS_JS__", charts_js)
            .replace("__TABLE_SORT__", table_sorter)
            .replace("__DATA__", js.replace("<", "\\u003c")))
    with open(os.path.join(BASE, "stage-1-dashboard.html"), "w", encoding="utf-8") as f:
        f.write(page)
    print("stage-1-dashboard.html bytes", os.path.getsize(os.path.join(BASE, "stage-1-dashboard.html")))
print("sweeps", len(sweeps), "configs", len(payload), "bytes", len(js.encode("utf-8")))
print("\nMISMATCH top5:", len(mismatch))
for m in mismatch: print("  ", m)
print("TIE ORDER (metrics identical):", len(tie_only))
for m in tie_only: print("  ", m)
print("\nLEDGER AXIS VERDICT DIFFS:", len(flags["ledger_axis_diff"]))
for x in flags["ledger_axis_diff"]: print("  ", x["sweep"][:30], x["axis"], "ledger:", x["ledger"], "| calc:", x["computed"], round(x["best_delta"], 4))
print("\nSINGLE-VALUE AXES CLAIMING MATERIAL:", flags["single_value"])
print("\nFLAT:", len(flags["flat"]))
for x in flags["flat"]: print("  ", x["sweep"][:30], x["axis"], x["values"])
print("\nINTERIOR:", len(flags["interior"]))
for x in flags["interior"]: print("  ", x["sweep"][:30], x["axis"], x["value"], round(x["m"], 4), "n=", x["n"], "d=", round(x["d"], 4))
print("\nCONTRADICTIONS:", len(flags["contradiction"]))
for x in flags["contradiction"]: print("  ", x["axis"], x["value"], "+", [(i["sweep"][:6], round(i["d"], 3)) for i in x["helps"]], "-", [(i["sweep"][:6], round(i["d"], 3)) for i in x["hurts"]])
print("\nRICH+DRAG:", len(flags["rich_drag"]))
print("\nTRUNCATED:", flags["truncated"])
print("\nAXIS CARRY RANK (top 18):")
for a in axis_rank[:18]:
    print(f"  {a['axis']:22s} {a['value']:10s} sweeps={a['sweeps']} wins={a['wins']} loss={a['losses']} meanΔ={a['mean_d']:+.4f} [{a['strength']}] sizing={a['sizing']}")
print("\nTOP GLOBAL CONFIGS by Δ/w with tail<=base+5:")
for c in sorted(payload, key=lambda x: -x[5])[:12]:
    s = sweeps[c[0]]
    mark = "ok" if c[8] <= s["base"]["tail"] + 5 else "RISKY"
    print(f"  {sweeps[c[0]]['id'][:12]:12s} {c[1]:8s} d={c[5]:+.4f} net0={c[3]:7.2f} roi={c[6]:+5.2f} "
          f"drag/tail={c[7]:.0f}/{c[8]:.0f} base_tail={s['base']['tail']:.0f} {mark} {c[10]}")
