"""Build the Stage 2 results dashboard (data.json + stage-2-dashboard.html).

Reads each block from the newest run that has it, in this order:

1. logs/sweeps/stage2-gatefix/ - rerun under the amended gates (PR #219).
2. logs/sweeps/stage2-win-fix/ - rerun under the PR #213 Win rule.
3. logs/sweeps/stage2-kellyfix/ - the five Kelly blocks after PR #212.
4. logs/sweeps/stage2/         - first run, kept as history.
"""
import argparse, json, pathlib, re, hashlib, datetime, sys

_ap = argparse.ArgumentParser()
_ap.add_argument("--logs-dir", default=None,
                 help="logs/sweeps parent (default: <root>/logs/sweeps)")
A = _ap.parse_args()

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tournament"))
import sweep_row
from sweep_row import parse_summary

BASE = pathlib.Path(__file__).resolve().parent
LOGS = pathlib.Path(A.logs_dir) if A.logs_dir else ROOT / "logs/sweeps"
SRC = {
    "gatefix": LOGS / "stage2-gatefix",
    "winfix": LOGS / "stage2-win-fix",
    "kellyfix": LOGS / "stage2-kellyfix",
    "old": LOGS / "stage2",
}
# Search order. The first folder that holds a block wins.
ORDER = ("gatefix", "winfix", "kellyfix", "old")
CSS = ROOT / "tournament/dashboard.css"

BLOCKS = [
    ("S2-01a-anchor-and-kelly-prob", "עוגן Kelly + רשת EP", "new"),
    ("S2-01b-kelly-ep07-toxic-plateau", "Kelly EP 0.7, מישור ספרדים רעילים", "new"),
    ("S2-02a-kelly-ep07-cap100", "Kelly EP 0.7, תקרה $100", "new"),
    ("S2-02b-kelly-scale-grid", "רשת גדלים של Kelly", "new"),
    ("S2-02c-kelly-250-c35", "Kelly $250 c=0.35", "new"),
    ("S2-03a-nonkelly-price-cutoff-core", "לא Kelly, מחיר וקיטוע", "old"),
    ("S2-03b1-nonkelly-gamma", "לא Kelly, גמא", "old"),
    ("S2-03b2-nonkelly-varfalse", "לא Kelly, שונות כבויה", "old"),
    ("S2-03b3-nonkelly-g25-varfalse", "לא Kelly, גמא .25 ושונות כבויה", "old"),
    ("S2-04a-small-safe-canary", "קנרית VMax $25", "old"),
    ("S2-04b-large-flat-50sh", "גודל קבוע VMax $100, 50 פיסות", "old"),
    ("S2-04c-vmax100-20sh", "גודל קבוע VMax $100, 20 פיסות", "old"),
    ("S2-04d-leg1-const-notional", "רגל 1 בגודל קבוע", "old"),
    ("S2-04e-base35-gamma08", "גודל בינוני VMax $50", "old"),
    ("S2-05a-hedge-skew", "הטיית גידור", "old"),
    ("S2-05b-ep07-delay0", "EP 0.7, השהיה 0 שניות", "old"),
    ("S2-05c-nonkelly-toxic", "לא Kelly, ספרדים רעילים", "old"),
    ("S2-05d-maxpair-970k", "זוג מקסימלי $0.97", "old"),
]

# Two advancement groups, labelled from the committed table in
# tournament/stage-2/plan.md 3.4. Group 1 is the five configurations that
# cleared the amended Tier A gates. Group 2 is one leader per Stage 2 metric.
GROUP1 = {
    ("S2-01a-anchor-and-kelly-prob", "#4/4"): "אושר",
    ("S2-01b-kelly-ep07-toxic-plateau", "#3/5"): "אושר",
    ("S2-02a-kelly-ep07-cap100", "#2/4"): "אושר",
    ("S2-02a-kelly-ep07-cap100", "#3/4"): "אושר",
    ("S2-02a-kelly-ep07-cap100", "#4/4"): "אושר",
}
GROUP2 = {
    ("S2-01b-kelly-ep07-toxic-plateau", "#2/5"): "Net 0% + ROI",
    ("S2-04d-leg1-const-notional", "#4/4"): "Net 3%",
    ("S2-05d-maxpair-970k", "#1/1"): "שימור",
    ("S2-02b-kelly-scale-grid", "#1/6"): "שימור R",
    # Tail gate = worst single window (Track A bound -$12.50), not the Drag / Tail percent.
    ("S2-04a-small-safe-canary", "#1/2"): "שער הזנב",
}

SHOW = [("Bankroll", "BK"), ("Kelly c", "c"), ("Entry Prob", "EP"), ("Entry Price", "Px"),
        ("Entry Cut", "Cut"), ("Gamma", "γ"), ("Variance", "Var"), ("Hedge Skew", "Skew"),
        ("Entry Delay", "Delay"), ("Toxic Spr", "Tox"), ("Leg1 Cap", "Leg1")]
SKIP = {("Variance", "true"), ("Hedge Skew", "1"), ("Gamma", "0.12"), ("Entry Cut", "off"),
        ("Entry Price", "$0.65"), ("Entry Delay", "15s")}

# Candidate parameter matrix. DEFAULTS is the frozen production baseline; every
# row starts from it and overrides what its label or block actually changed.
CAND_DEFAULTS = {
    "VMax": "$50", "BaseSize": "20", "MaxPair": "980000", "KellyHardCap": None, "SliceAlpha": None,
    "Bankroll": "off", "Kelly c": "off", "Leg1 Cap": "off", "Tier 1 Cap": "on", "T1 Trigger": "off",
    "Hedge Skew": "1", "Gamma": "0.12", "Variance": "on", "Entry Price": "$0.65", "Entry Cut": "120s",
    "Entry Prob": "0.8", "Entry Delay": "15s", "Min Ticks": "1", "Fee Floor": "off",
    "Hysteresis": "0.25", "Toxic Spr": "off", "Admit Cxl": "off", "Toxic USD": "off",
    "Toxic Win": "5000", "Flat Tol": "0sh", "Cross Loss": "$0.08", "Threshold": "$0.015",
    "Window Ms": "1000", "Cooldown Ms": "1000", "Direction": "on", "L2 Edge": "off",
    "L2 Mode": "on-crosses-book", "L2 Tau": "off",
}
CAND_BLOCK = {
    "S2-02a": {"KellyHardCap": "$100"},
    "S2-04a": {"VMax": "$25", "BaseSize": "10"},
    "S2-04b": {"VMax": "$100", "BaseSize": "50"},
    "S2-04c": {"VMax": "$100", "BaseSize": "20"},
    "S2-04d": {"VMax": "$100", "BaseSize": "100"},
    "S2-04e": {"BaseSize": "35"},
    "S2-05d": {"MaxPair": "970000"},
}
CAND_LABEL_KEYS = {
    "BK": "Bankroll", "c": "Kelly c", "EP": "Entry Prob", "Px": "Entry Price",
    "Cut": "Entry Cut", "γ": "Gamma", "g": "Gamma", "Var": "Variance",
    "Skew": "Hedge Skew", "Delay": "Entry Delay", "Tox": "Toxic Spr", "Leg1": "Leg1 Cap",
}


def cand_params(block, label):
    p = dict(CAND_DEFAULTS)
    for seg in re.split(r"[·|]", label or ""):
        m = re.match(r"^(\S+)\s+(.+)$", seg.strip())
        if not m:
            continue
        k = CAND_LABEL_KEYS.get(m.group(1))
        if k:
            p[k] = m.group(2).strip()
    p.update(CAND_BLOCK.get("-".join(block.split("-")[:2]), {}))
    return p


def chron_inputs(net, retention_pct, n_early, n_late):
    """Derive early/late totals from Net and chronological retention.

    Retention = (late/n_late) / (early/n_early) and Net = early + late.
    Solve for early and late. Returns None fields when the ratio or the
    split counts do not determine them (missing retention, equal counts
    missing, or early mean at or below zero, where the runner reports
    infinity or 0 instead of a signed ratio).
    """
    if net is None or retention_pct is None or not n_early or not n_late:
        return {"chron_early": None, "chron_late": None,
                "chron_early_pw": None, "chron_late_pw": None,
                "chron_source": "unavailable"}
    r = retention_pct / 100.0
    denom = 1.0 + r * n_late / n_early
    if denom == 0:
        return {"chron_early": None, "chron_late": None,
                "chron_early_pw": None, "chron_late_pw": None,
                "chron_source": "unavailable"}
    early = net / denom
    late = net - early
    if early / n_early <= 1e-9:
        return {"chron_early": None, "chron_late": None,
                "chron_early_pw": None, "chron_late_pw": None,
                "chron_source": "unavailable"}
    return {"chron_early": round(early, 2), "chron_late": round(late, 2),
            "chron_early_pw": round(early / n_early, 4),
            "chron_late_pw": round(late / n_late, 4),
            "chron_source": "derived"}


EQS_MOD = sweep_row.load_module(ROOT, "equity_series", "scripts/equity_series.py")


def build_rows(path):
    parsed = parse_summary(path)
    params, board, gates = parsed["params"], parsed["board"], parsed["gates"]
    # Merge SPLIT DIAGNOSTICS rows (present only in runs after PR #220) into the
    # gate rows. Window counts come from there when present; the builder
    # supplies 387/166 for the 553-window gatefix run otherwise.
    for g in gates:
        sp = parsed["splits"].get((g["rank"], g["tier"]))
        if sp:
            g.update({"is_windows": sp["is_windows"], "oos_windows": sp["oos_windows"],
                      "chron_early": sp["chron_is"], "chron_late": sp["chron_oos"]})
    # CONFIG PARAMETERS and the gate rows are both ranked by Net at 0% rebate.
    # params keeps that file order, so position + 1 is the gate rank for a config id.
    ranks = {cid: i + 1 for i, cid in enumerate(params)}
    rows = []
    for cid, p in params.items():
        b = board.get(cid, {})
        rank = ranks.get(cid, int(cid))
        gate0 = next((g for g in gates if g["rank"] == rank and g["tier"] == "0%"), None)
        gate3 = next((g for g in gates if g["rank"] == rank and g["tier"] == "3%"), None)
        # Chronological early/late inputs for G3. Use exact SPLIT DIAGNOSTICS
        # totals when the run record/summary carries them; else derive from
        # Net @0% and the printed chronological retention (see chron_inputs).
        for gobj, netv in ((gate0, b.get("net0")), (gate3, b.get("net3"))):
            if not gobj:
                continue
            ne = int(gobj["is_windows"]) if gobj.get("is_windows") else 387
            nl = int(gobj["oos_windows"]) if gobj.get("oos_windows") else 166
            gobj["is_windows"] = ne
            gobj["oos_windows"] = nl
            if gobj.get("chron_early") is not None and gobj.get("chron_late") is not None:
                e_pw = gobj["chron_early"] / ne if ne else None
                l_pw = gobj["chron_late"] / nl if nl else None
                gobj.update({"chron_early_pw": round(e_pw, 4) if e_pw is not None else None,
                             "chron_late_pw": round(l_pw, 4) if l_pw is not None else None,
                             "chron_source": "record"})
            else:
                gobj.update(chron_inputs(netv, gobj.get("retention"), ne, nl))
        rows.append({
            "id": f"#{cid}/{len(params)}", **b,
            "label": " · ".join(f"{short} {p[k].replace('large ($1000)', '$1000')[:9]}"
                                for k, short in SHOW if k in p and (k, p[k]) not in SKIP),
            "gate": gate0,
            "gate3": gate3})
    # Per-window account series from the same run's logs (path.parent is the
    # block dir). Verified inside attach(): stem match + sum vs Net.
    eqs = {}
    if EQS_MOD is not None and path.parent.is_dir():
        series = EQS_MOD.block_series(path.parent)
        if series:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
            mx = re.search(r"MaxPair=\$([\d.]+)", text)
            maxpair = f"{float(mx.group(1)) * 1e6:.0f}" if mx else "980000"
            net0_by_cid = {cid: b.get("net0") for cid, b in board.items()}
            eqs = EQS_MOD.attach(series, params, net0_by_cid, maxpair)
    for r in rows:
        cid = r["id"].split("/")[0].lstrip("#")
        hit = eqs.get(cid) or {}
        r["eq"], r["b0"] = hit.get("eq"), hit.get("b0")
    rows.sort(key=lambda r: (r.get("net0") is None, -(r.get("net0") or 0)))
    return rows


out, srcs, used = [], {}, {}
for bid, name, _src in BLOCKS:
    p = next((SRC[s] / bid / "summary.txt" for s in ORDER
              if (SRC[s] / bid / "summary.txt").exists()), None)
    if p is None:
        raise SystemExit(f"missing summary.txt for {bid} in {list(SRC)}")
    src = next(s for s in ORDER if SRC[s] / bid / "summary.txt" == p)
    used[src] = used.get(src, 0) + 1
    rows = build_rows(p)
    srcs[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    for r in rows:
        r["block"] = bid
        r["blockName"] = name
        r["source"] = src
        r["cand"] = cand_params(bid, r["label"])
        key = (bid, r["id"])
        if key in GROUP1:
            r["group"] = "G1"
            r["metric"] = GROUP1[key]
        elif key in GROUP2:
            r["group"] = "G2"
            r["metric"] = GROUP2[key]
        else:
            r["group"] = None
            r["metric"] = None
    out.extend(rows)

verdicts = {}
for r in out:
    v = (r["gate"] or {}).get("verdict") or "n/a"
    m = re.match(r"FAIL\((\w+)\)", v)
    key = m.group(1) if m else v
    verdicts[key] = verdicts.get(key, 0) + 1

new_rows = [r for r in out if r["source"] != "old"]
old_rows = [r for r in out if r["source"] == "old"]
meta = {
    "windows": 553, "dates": 7, "blocks": len(BLOCKS), "configs": len(out),
    "kellyBlocks": 5, "nonKellyBlocks": 13,
    "approved0": sum(1 for r in out if (r["gate"] or {}).get("verdict") == "APPROVED"),
    "approved3": sum(1 for r in out if (r["gate3"] or {}).get("verdict") == "APPROVED"),
    "positive": sum(1 for r in out if (r.get("net0") or 0) > 0),
    "best": max(out, key=lambda r: r.get("net0") or -1e9)["net0"],
    "bestBlock": max(out, key=lambda r: r.get("net0") or -1e9)["block"],
    "bestId": max(out, key=lambda r: r.get("net0") or -1e9)["id"],
    "oosPositive": sum(1 for r in out if ((r["gate"] or {}).get("oos") or -1) > 0),
    "verdicts": verdicts,
    "groups": {"G1": sum(1 for r in out if r["group"] == "G1"),
               "G2": sum(1 for r in out if r["group"] == "G2")},
    "sources": {"new": len(new_rows), "old": len(old_rows), "blocks": used},
    "built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
    "sha": hashlib.sha256(json.dumps(srcs, sort_keys=True).encode()).hexdigest()[:16],
}
payload = {"meta": meta, "rows": out}
js = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
(BASE / "data.json").write_text(js, encoding="utf-8")
tpl = (BASE / "template.html").read_text(encoding="utf-8")
shared_css = CSS.read_text(encoding="utf-8")
table_sorter = (ROOT / "tournament/dashboard-table-sort.js").read_text(encoding="utf-8")
charts_js = (ROOT / "tournament/dashboard-charts.js").read_text(encoding="utf-8")
page = (tpl.replace("__SHARED_CSS__", shared_css).replace("__CHARTS_JS__", charts_js)
        .replace("__TABLE_SORT__", table_sorter)
        .replace("__DATA__", js.replace("<", "\\u003c")))
(BASE / "stage-2-dashboard.html").write_text(page, encoding="utf-8")
print(f"blocks={len(BLOCKS)} configs={len(out)} new={len(new_rows)} old={len(old_rows)} used={used}")
print(f"best={meta['best']} {meta['bestBlock']} {meta['bestId']} positive={meta['positive']}")
print(f"approved0={meta['approved0']} approved3={meta['approved3']} oosPositive={meta['oosPositive']}")
print("verdicts", dict(sorted(verdicts.items(), key=lambda x: -x[1])))
print("stage-2-dashboard.html bytes", (BASE / "stage-2-dashboard.html").stat().st_size)
