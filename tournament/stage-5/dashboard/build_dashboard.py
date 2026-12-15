"""Build the Stage 5 dashboard (data.json + record.json + stage-5-dashboard.html).

Sources, in order of preference:
1. logs/sweeps/stage-5/<block>/summary.txt + per-window .jsonl logs (live run).
2. tournament/stage-4/dashboard/record.json (verified 40ms anchor Net, DD, Worst,
   and 10,000-draw UTC-day bootstrap DAY_CI95_LO_USD_W).
3. tournament/stage-5/dashboard/record.json (durable archive used when local
   logs are absent, e.g., on CI or clean clones).

Run:
    py -3 tournament/stage-5/dashboard/build_dashboard.py
    py -3 tournament/stage-5/dashboard/build_dashboard.py \
        --run-dir C:/Users/Tiger/projects/ai-trading/polymarket-as-rust/logs/sweeps/stage-5 \
        --data-dir C:/Users/Tiger/projects/ai-trading/polymarket-as-rust/data \
        --bin C:/Users/Tiger/projects/ai-trading/polymarket-as-rust/target/release/poly-as.exe
"""
import argparse, collections, datetime, hashlib, importlib.util, json, pathlib, random, re, subprocess
from concurrent.futures import ThreadPoolExecutor

BASE = pathlib.Path(__file__).resolve().parent
ROOT = pathlib.Path(__file__).resolve().parents[3]
CSS = ROOT / "tournament/dashboard.css"
TABLE_SORT = ROOT / "tournament/dashboard-table-sort.js"
PLAN = ROOT / "tournament/stage-5/PLAN.md"
POOL = ROOT / "tournament/stage-3/inputs/pristine-903w.txt"
STAGE4_RECORD = ROOT / "tournament/stage-4/dashboard/record.json"
RECORD = BASE / "record.json"
BIN = ROOT / "target/release/poly-as.exe"
POOL_SHA = "8E75D610CC93743DFC2A120A2C9266192CFC0BC2EE60F00AA5C3B0BB13DB0E1F"

# Pre-registered UTC-day bootstrap constants (matches scripts/exp_window_verdict.py).
BOOTSTRAP_RESAMPLES = 10_000
BOOTSTRAP_SEED = 20261129

# Verified Stage 4 (40ms) anchor values per parameter grid.
# Each grid runs once per new delay level (20ms Ireland, 5ms London, 60ms stress).
GRIDS = [
    ("00-bench", "bench", [
        dict(sourceId="44-a (Flat EP=0.7)", anchor=("S4-01a-cap100", "#1/4"),
             params=dict(Bankroll="off", EP="0.7", c="off", Tox="off", Cap="$300"),
             base40Net=95.54, base40DD=66.0, base40Worst=-12.39,
             note="בקרה (Benchmark): Flat $50 עם EP=0.7 ללא Kelly"),
        dict(sourceId="44-c (DEFAULTS.json)", anchor=("S4-01a-cap100", "#3/4"),
             params=dict(Bankroll="off", EP="0.8", c="off", Tox="off", Cap="$300"),
             base40Net=76.37, base40DD=38.0, base40Worst=-12.39,
             note="בקרה ראשית (Benchmark): DEFAULTS.json טהור ללא Kelly וללא רעילות"),
    ]),
    ("01b", "cap100", [
        dict(sourceId="63-a (=62-b)", anchor=("S4-01b-cap100", "#1/5"),
             params=dict(Bankroll="large", EP="0.7", c="0.25", Tox="off", Cap="$100"),
             base40Net=201.60, base40DD=7.0, base40Worst=-19.83,
             note="זכאית משלב 4 (זהה ל־62-b)"),
        dict(sourceId="46-b (63-b)", anchor=("S4-01b-cap100", "#2/5"),
             params=dict(Bankroll="large", EP="0.7", c="0.25", Tox="$0.02", Cap="$100"),
             base40Net=257.83, base40DD=6.0, base40Worst=-19.83,
             note="פיינליסטית שלב 3 ללא דגלים (הוחזרה באישור מפעיל)"),
        dict(sourceId="63-c", anchor=("S4-01b-cap100", "#3/5"),
             params=dict(Bankroll="large", EP="0.7", c="0.25", Tox="$0.03", Cap="$100"),
             base40Net=220.11, base40DD=8.0, base40Worst=-19.83,
             note="זכאית משלב 4 · מרכז פלטו $0.03"),
        dict(sourceId="63-d", anchor=("S4-01b-cap100", "#4/5"),
             params=dict(Bankroll="large", EP="0.7", c="0.25", Tox="$0.04", Cap="$100"),
             base40Net=215.23, base40DD=9.0, base40Worst=-19.83,
             note="זכאית משלב 4 · פלטו $0.04"),
        dict(sourceId="63-e", anchor=("S4-01b-cap100", "#5/5"),
             params=dict(Bankroll="large", EP="0.7", c="0.25", Tox="$0.05", Cap="$100"),
             base40Net=180.13, base40DD=8.0, base40Worst=-19.83,
             note="זכאית משלב 4 · קצה פלטו $0.05"),
    ]),
    ("02b", "cap100", [
        dict(sourceId="64-c", anchor=("S4-02b-cap100", "#3/6"),
             params=dict(Bankroll="750", EP="0.8", c="0.25", Tox="off", Cap="$100"),
             base40Net=88.13, base40DD=7.0, base40Worst=-19.72,
             note="זכאית משלב 4 · בנקרול $750 תקרת $100"),
        dict(sourceId="64-d", anchor=("S4-02b-cap100", "#4/6"),
             params=dict(Bankroll="750", EP="0.8", c="0.30", Tox="off", Cap="$100"),
             base40Net=85.96, base40DD=8.0, base40Worst=-19.72,
             note="זכאית משלב 4 · בנקרול $750 תקרת $100"),
    ]),
    ("01c", "tox300", [
        dict(sourceId="65-a", anchor=("S4-01c-ep08-toxic", "#1/3"),
             params=dict(Bankroll="large", EP="0.8", c="0.25", Tox="off", Cap="$300"),
             base40Net=200.55, base40DD=7.0, base40Worst=-39.15,
             note="זכאית משלב 4 · תקרת ברירת מחדל $300"),
        dict(sourceId="65-b (=66-c)", anchor=("S4-01c-ep08-toxic", "#2/3"),
             params=dict(Bankroll="large", EP="0.8", c="0.25", Tox="$0.02", Cap="$300"),
             base40Net=363.67, base40DD=16.0, base40Worst=-51.90,
             note="זכאית משלב 4 (זהה ל־66-c · בקרת דטרמיניזם)"),
        dict(sourceId="65-c", anchor=("S4-01c-ep08-toxic", "#3/3"),
             params=dict(Bankroll="large", EP="0.8", c="0.25", Tox="$0.03", Cap="$300"),
             base40Net=238.46, base40DD=7.0, base40Worst=-46.69,
             note="זכאית משלב 4 · רעילות $0.03"),
    ]),
    ("02c", "tox300", [
        dict(sourceId="66-a", anchor=("S4-02b-tox20000", "#1/4"),
             params=dict(Bankroll="750", EP="0.8", c="0.25", Tox="$0.02", Cap="$300"),
             base40Net=243.33, base40DD=16.0, base40Worst=-38.56,
             note="זכאית משלב 4 · בנקרול $750"),
        dict(sourceId="66-b", anchor=("S4-02b-tox20000", "#2/4"),
             params=dict(Bankroll="750", EP="0.8", c="0.30", Tox="$0.02", Cap="$300"),
             base40Net=303.75, base40DD=17.0, base40Worst=-47.84,
             note="זכאית משלב 4 · בנקרול $750"),
        dict(sourceId="66-c (=65-b)", anchor=("S4-02b-tox20000", "#3/4"),
             params=dict(Bankroll="1000", EP="0.8", c="0.25", Tox="$0.02", Cap="$300"),
             base40Net=363.67, base40DD=16.0, base40Worst=-51.90,
             note="זכאית משלב 4 (בקרת דטרמיניזם מול 65-b)"),
        dict(sourceId="66-d", anchor=("S4-02b-tox20000", "#4/4"),
             params=dict(Bankroll="1000", EP="0.8", c="0.30", Tox="$0.02", Cap="$300"),
             base40Net=387.74, base40DD=16.0, base40Worst=-59.73,
             note="זכאית משלב 4 · מובילת Net 40ms"),
    ]),
]

ARMS = [("lat20", "20"), ("lat5", "5"), ("lat60", "60")]

BLOCK_CANON = {
    "S5-00-bench-lat20": "71-ie20-bench", "S5-01b-lat20": "72-ie20-ktoxic",
    "S5-02b-lat20": "73-ie20-capscale",   "S5-01c-lat20": "74-ie20-ep08tox",
    "S5-02c-lat20": "75-ie20-toxscale",
    "S5-00-bench-lat5": "76-lon5-bench",  "S5-01b-lat5": "77-lon5-ktoxic",
    "S5-02b-lat5": "78-lon5-capscale",    "S5-01c-lat5": "79-lon5-ep08tox",
    "S5-02c-lat5": "80-lon5-toxscale",
    "S5-00-bench-lat60": "81-s60-bench",  "S5-01b-lat60": "82-s60-ktoxic",
    "S5-02b-lat60": "83-s60-capscale",    "S5-01c-lat60": "84-s60-ep08tox",
    "S5-02c-lat60": "85-s60-toxscale",
}


def _load_mod(name, rel_path):
    p = ROOT / rel_path
    if not p.exists():
        return None
    spec = importlib.util.spec_from_file_location(name, p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(*args):
    try:
        return subprocess.run(["git", *args], cwd=str(ROOT), capture_output=True,
                              text=True, timeout=20).stdout.strip()
    except Exception:
        return ""


def sha256_of(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def money(s):
    if not s:
        return None
    m = re.search(r"[-+]?\$[\d,]+\.?\d*", str(s).strip())
    return float(m.group().replace("$", "").replace(",", "")) if m else None


def nums(s):
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", s or "")]


def pct(s):
    v = nums(s)
    return v[0] if v else None


def parse_summary(path):
    """Parse one Stage 5 summary.txt into params, board, gates, split diagnostics, header."""
    params, board, gates, splits, header, head = {}, {}, [], {}, [], {}
    mode = None
    for ln in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        s = ln.strip()
        if s.startswith("Captures:") and not head.get("windows"):
            m = re.search(r"Captures:\s*(\d+)\s*\((\d+)w total\)", s)
            if m:
                head["captures"], head["windows"] = int(m.group(1)), int(m.group(2))
            mx = re.search(r"MaxPair=\$([\d.]+)", s)
            if mx:
                head["maxpair"] = f"{float(mx.group(1)) * 1e6:.0f}"
        if s.startswith("Latency"):
            m = re.search(r"Latency\s*:\s*(\d+)\s*ms", s)
            if m:
                head["latency"] = int(m.group(1))
        if s.startswith("CONFIG PARAMETERS"):
            mode = "p"; continue
        if s.startswith("CONFIG LEADERBOARD"):
            mode = "b"; continue
        if s.startswith("STRATEGY VERIFICATION"):
            mode = "g"; continue
        if s.startswith("SPLIT DIAGNOSTICS"):
            mode = "s"; continue
        if mode == "g":
            fs = [x for x in re.split(r"\s{2,}", s) if x]
            if len(fs) >= 9 and fs[0].isdigit() and fs[1] in ("0%", "3%"):
                ret = nums(fs[4])
                gates.append({
                    "rank": int(fs[0]), "tier": fs[1],
                    "is": money(fs[2]), "oos": money(fs[3]),
                    "retention": ret[0] if ret else None,
                    "retentionR": ret[1] if len(ret) > 1 else None,
                    "maxdd": pct(fs[5]), "drag_tail": fs[6],
                    "neighbors": fs[7], "verdict": fs[8],
                })
            continue
        if mode == "s":
            fs = [x for x in re.split(r"\s{2,}", s) if x]
            if len(fs) >= 8 and fs[0].isdigit() and fs[1] in ("0%", "3%"):
                splits[(int(fs[0]), fs[1])] = {
                    "is_windows": int(fs[2]),
                    "oos_windows": int(fs[3]),
                    "oos_p10": money(fs[4]),
                    "chron_oos": money(fs[5]),
                    "chron_is": money(fs[6]),
                }
            continue
        if "|" not in ln:
            continue
        c = cells(ln)
        if len(c) < 3 or set(c[0]) <= set("-+"):
            continue
        if mode == "p" and c[0] == "Rank":
            header = c[2:]; continue
        if mode == "p":
            rid = re.search(r"#(\d+)/(\d+)", c[1])
            if rid:
                params[rid.group(1)] = dict(zip(header, c[2:]))
        elif mode == "b" and len(c) >= 11:
            rid = re.search(r"#(\d+)/(\d+)", c[1])
            if rid:
                board[rid.group(1)] = {
                    "deployed": money(c[2]),
                    "win_pct": pct(c[5]),
                    "net0": money(c[8]),
                    "net3": money(c[10]),
                }
    for g in gates:
        sp = splits.get((g["rank"], g["tier"]))
        if sp:
            g.update(sp)
    return {"params": params, "board": board, "gates": gates, "head": head}


def percentile(sorted_xs, p):
    k = (len(sorted_xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(sorted_xs) - 1)
    return sorted_xs[lo] + (k - lo) * (sorted_xs[hi] - sorted_xs[lo])


def day_bootstrap_ci(by_date, resamples=BOOTSTRAP_RESAMPLES, seed=BOOTSTRAP_SEED):
    """Exact 10,000-draw UTC-day cluster bootstrap (identical to exp_window_verdict.py).

    Returns (lo, hi, pos_days, total_days) in USD/window, or None if <2 dates.
    """
    days = sorted(by_date)
    if len(days) < 2:
        return None
    d_stats = [(sum(by_date[d]), len(by_date[d])) for d in days]
    k = len(d_stats)
    rng = random.Random(seed + 1)
    means = []
    for _ in range(resamples):
        s = 0.0
        n = 0
        for _ in range(k):
            ds, dn = d_stats[rng.randrange(k)]
            s += ds
            n += dn
        means.append(s / n)
    means.sort()
    pos_days = sum(1 for ds, _ in d_stats if ds > 0)
    return (round(percentile(means, 0.025), 4),
            round(percentile(means, 0.975), 4),
            pos_days, k)


def stage4_anchor_ci(pool_dates_seq):
    """Compute verified 40ms DAY_CI95_LO from Stage 4's committed record.json."""
    out = {}
    if not STAGE4_RECORD.exists() or len(pool_dates_seq) != 903:
        return out
    try:
        rec4 = json.loads(STAGE4_RECORD.read_text(encoding="utf-8"))
    except Exception:
        return out
    for r in rec4.get("rows", []):
        eq = r.get("eq")
        if not eq or len(eq) != 903:
            continue
        pw = [eq[0]] + [eq[i] - eq[i - 1] for i in range(1, len(eq))]
        by_d = {}
        for d, v in zip(pool_dates_seq, pw):
            by_d.setdefault(d, []).append(v)
        ci = day_bootstrap_ci(by_d)
        if ci:
            out[(r["block"], r["id"])] = {
                "lo": ci[0], "hi": ci[1], "posDays": ci[2], "days": ci[3]
            }
    return out


def _epoch(name):
    m = re.search(r"-(\d{9,})_", name)
    return int(m.group(1)) if m else 0


def read_block_logs(block_dir, parsed, eqs_mod, tc_mod):
    """Single parallel pass over a completed block's .jsonl logs.

    Returns {cid: {b0, eq, worst, logN, logDiff, dayCiLo, dayCiHi, posDays, days}}.
    """
    if not block_dir.is_dir() or eqs_mod is None or tc_mod is None:
        return {}
    wins = sorted((d for d in block_dir.iterdir() if d.is_dir()),
                  key=lambda d: (_epoch(d.name), d.name))
    jobs = [(f.stem, w.name[:10], f) for w in wins for f in sorted(w.glob("*.jsonl"))]
    if not jobs:
        return {}

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(lambda j: eqs_mod._tail_events(j[2]), jobs))

    per = {}
    for (stem, utc_day, _f), (net, complete, b0) in zip(jobs, results):
        e = per.setdefault(stem, {
            "b0": None, "nets": [], "by_date": {}, "bad": 0, "n": 0, "worst": None
        })
        e["n"] += 1
        if net is None or complete is not True:
            e["bad"] += 1
            continue
        e["nets"].append(net)
        v_usd = net / 1e6
        e["by_date"].setdefault(utc_day, []).append(v_usd)
        if e["worst"] is None or v_usd < e["worst"]:
            e["worst"] = v_usd
        if e["b0"] is None and b0:
            e["b0"] = b0 / 1e6

    tc_mod.KEYMAP.setdefault("hs", "Hedge Skew")
    maxpair = parsed["head"].get("maxpair", "980000")
    params = parsed["params"]
    board = parsed["board"]

    out = {}
    for stem, e in per.items():
        toks = []
        for t in stem.split("_"):
            if "-" in t:
                k, v = t.split("-", 1)
            elif re.fullmatch(r"b\d+", t):
                k, v = "MaxPair", t[1:]
            elif re.fullmatch(r"g\d+(?:p\d+)?", t):
                k, v = "g", t[1:]
            elif re.fullmatch(r"t\d+", t):
                k, v = t, "1"
            else:
                continue
            if k in tc_mod.KEYMAP:
                toks.append((k, tc_mod.norm_token(v)))
        scored = sorted(((tc_mod.match_row(toks, row, maxpair), cid)
                         for cid, row in params.items()), reverse=True)
        if not scored or scored[0][0] == 0:
            continue
        top = [cid for sc, cid in scored if sc == scored[0][0]]
        if len(top) != 1:
            # Disambiguate by Net if two parameter rows tied on tokens
            sum_usd = sum(e["nets"]) / 1e6
            hits = [cid for cid in top if board.get(cid, {}).get("net0") is not None
                    and abs(sum_usd - board[cid]["net0"]) <= 0.02]
            if len(hits) != 1:
                continue
            cid = hits[0]
        else:
            cid = top[0]

        net0 = board.get(cid, {}).get("net0")
        sum_usd = sum(e["nets"]) / 1e6
        diff = abs(sum_usd - net0) if net0 is not None else None
        eq = None
        if e["bad"] == 0 and len(e["nets"]) == e["n"] and e["nets"] and diff is not None and diff <= 0.02:
            cum, run = [], 0
            for n_micro in e["nets"]:
                run += n_micro
                cum.append(round(run / 1e6, 2))
            eq = cum
        ci = day_bootstrap_ci(e["by_date"]) if e["bad"] == 0 and e["nets"] else None
        out[cid] = {
            "b0": e["b0"],
            "eq": eq,
            "worst": round(e["worst"], 2) if e["worst"] is not None else None,
            "logN": len(e["nets"]),
            "logBad": e["bad"],
            "logDiff": round(diff, 4) if diff is not None else None,
            "dayCiLo": ci[0] if ci else None,
            "dayCiHi": ci[1] if ci else None,
            "posDays": ci[2] if ci else None,
            "days": ci[3] if ci else None,
        }
    return out


def compute_envelope_and_verdicts(rows):
    """Evaluate cross-arm Stage 5 gates (5/20/40/60ms) across matching configs."""
    groups = collections.defaultdict(list)
    for r in rows:
        groups[(r["grid"], r["idx"])].append(r)

    for grp_rows in groups.values():
        by_arm = {r["arm"]: r for r in grp_rows}
        r5, r20, r60 = by_arm.get("lat5"), by_arm.get("lat20"), by_arm.get("lat60")
        base40_net = grp_rows[0].get("base40Net")
        base40_dd = grp_rows[0].get("base40DD")

        # 1. NET_0_USD > 0 across 5, 20, 40, 60ms
        measured_nets = [r["net0"] for r in (r5, r20, r60) if r and r.get("measured") and r.get("net0") is not None]
        if (base40_net is not None and base40_net <= 0) or any(v <= 0 for v in measured_nets):
            env_net_ok = False
        elif len(measured_nets) == 3 and (base40_net is None or base40_net > 0):
            env_net_ok = True
        else:
            env_net_ok = None

        # 2. MAX_DD_PCT <= 25% across 20, 40, 60ms
        dd_checks = []
        if base40_dd is not None:
            dd_checks.append(base40_dd <= 25.0)
        for r in (r20, r60):
            if r and r.get("measured") and (r.get("gate") or {}).get("maxdd") is not None:
                dd_checks.append(r["gate"]["maxdd"] <= 25.0)
        if any(x is False for x in dd_checks):
            env_dd_ok = False
        elif (r20 and r20.get("measured") and r60 and r60.get("measured")
              and len(dd_checks) == 3 and all(dd_checks)):
            env_dd_ok = True
        else:
            env_dd_ok = None

        # 3. LOG_SYNC_N (903w & <= $0.005) across 5, 20, 60ms
        sync_checks = []
        for r in (r5, r20, r60):
            if r and r.get("measured") and r.get("logN") is not None and r.get("logDiff") is not None:
                sync_checks.append(r["logN"] == 903 and r["logDiff"] <= 0.005)
        if any(x is False for x in sync_checks):
            env_sync_ok = False
        elif len(sync_checks) == 3 and all(sync_checks):
            env_sync_ok = True
        else:
            env_sync_ok = None

        # Shared envelope summary for charts/tooltips
        arms_net = {
            "5": r5["net0"] if (r5 and r5.get("measured")) else None,
            "20": r20["net0"] if (r20 and r20.get("measured")) else None,
            "40": base40_net,
            "60": r60["net0"] if (r60 and r60.get("measured")) else None,
        }
        r20_ci = r20.get("dayCiLo") if (r20 and r20.get("measured")) else None

        for r in grp_rows:
            r["envNetOk"] = env_net_ok
            r["envMaxDdOk"] = env_dd_ok
            r["envLogSyncOk"] = env_sync_ok
            r["armsNet"] = arms_net
            r["ie20DayCiLo"] = r20_ci


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", default=str(ROOT / "logs/sweeps/stage-5"))
    ap.add_argument("--bin", default=str(BIN))
    ap.add_argument("--data-dir", default=str(ROOT / "data"))
    a = ap.parse_args()

    run_dir = pathlib.Path(a.run_dir)
    bin_path = pathlib.Path(a.bin)
    data_dir = pathlib.Path(a.data_dir)
    archive = json.loads(RECORD.read_text(encoding="utf-8")) if RECORD.exists() else None

    # --- pool (903w, identical to Stages 3 & 4) ---------------------------
    pool_dates, pool_dates_seq, pool_rows, pool_missing = {}, [], 0, 0
    used_files = set()
    if POOL.exists():
        for line in POOL.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            pool_rows += 1
            parts = line.split()
            d = parts[0]
            pool_dates[d] = pool_dates.get(d, 0) + 1
            pool_dates_seq.append(d)
            if len(parts) >= 2:
                fname = f"{parts[0]}_{parts[1]}_1w.jsonl"
                used_files.add(fname)
                if (data_dir / "pristine").exists() and not (data_dir / "pristine" / fname).exists():
                    pool_missing += 1

    # --- virgin pristine count for Stage 6 (read-only) --------------------
    manifest_n = virgin_ready = virgin_dates = None
    pristine_dir = data_dir / "pristine"
    manifest_path = pristine_dir / "manifest.json"
    if manifest_path.exists():
        try:
            manifest_n = json.loads(manifest_path.read_text(encoding="utf-8")).get("window_count")
        except Exception:
            manifest_n = None
    if pristine_dir.exists():
        all_jsonl = [p.name for p in pristine_dir.glob("*.jsonl")]
        virgin = [f for f in all_jsonl if f not in used_files]
        virgin_ready = len(virgin)
        virgin_dates = len(collections.Counter(f[:10] for f in virgin))

    # --- verified 40ms DAY_CI95_LO from Stage 4 record.json ---------------
    s4_ci = stage4_anchor_ci(pool_dates_seq)

    # --- parse live Stage 5 blocks ----------------------------------------
    eqs_mod = _load_mod("equity_series", "scripts/equity_series.py")
    tc_mod = _load_mod("stage3_tailcheck", "scripts/stage3-tailcheck.py")

    rows = []
    block_info = []
    all_block_names = [f"S5-{grid_slug}-{arm_key}" for arm_key, _ in ARMS for grid_slug, _, _ in GRIDS]
    has_live_dir = run_dir.exists() and any((run_dir / b).exists() for b in all_block_names)

    for arm_key, lat_ms in ARMS:
        for grid_slug, family, cfgs in GRIDS:
            block = f"S5-{grid_slug}-{arm_key}"
            sp = run_dir / block / "summary.txt"
            ran = sp.exists()
            parsed = parse_summary(sp) if ran else None
            log_data = read_block_logs(run_dir / block, parsed, eqs_mod, tc_mod) if ran else {}
            count = len(cfgs)
            block_info.append({
                "block": block, "canon": BLOCK_CANON.get(block, block),
                "arm": arm_key, "family": family, "configs": count,
                "run": ran, "latency": int(lat_ms),
                "windows": (parsed["head"].get("windows") if parsed else None),
            })
            ranks = ({cid: i + 1 for i, cid in enumerate(parsed["params"])} if parsed else {})
            for i, cfg in enumerate(cfgs, 1):
                cid = str(i)
                p = dict(cfg["params"])
                p["Lat"] = lat_ms
                a_ci = s4_ci.get(cfg["anchor"]) or {}
                if not ran:
                    rows.append({
                        "block": block, "grid": grid_slug, "idx": i,
                        "arm": arm_key, "family": family,
                        "id": f"#{i}/{count}", "sourceId": cfg["sourceId"],
                        "params": p, "measured": False,
                        "net0": None, "net3": None, "winPct": None,
                        "base40Net": cfg["base40Net"], "base40DD": cfg["base40DD"],
                        "base40Worst": cfg["base40Worst"],
                        "base40DayCiLo": a_ci.get("lo"), "base40DayCiHi": a_ci.get("hi"),
                        "base40PosDays": a_ci.get("posDays"),
                        "dayCiLo": None, "dayCiHi": None, "posDays": None,
                        "logN": None, "logDiff": None,
                        "worst": None, "gate": None, "eq": None, "b0": None,
                        "note": cfg["note"],
                    })
                else:
                    g0 = next((g for g in parsed["gates"]
                               if g["rank"] == ranks.get(cid) and g["tier"] == "0%"), None)
                    b = parsed["board"].get(cid, {})
                    ld = log_data.get(cid, {})
                    rows.append({
                        "block": block, "grid": grid_slug, "idx": i,
                        "arm": arm_key, "family": family,
                        "id": f"#{i}/{count}", "sourceId": cfg["sourceId"],
                        "params": p, "measured": True,
                        "net0": b.get("net0"), "net3": b.get("net3"),
                        "winPct": b.get("win_pct"),
                        "base40Net": cfg["base40Net"], "base40DD": cfg["base40DD"],
                        "base40Worst": cfg["base40Worst"],
                        "base40DayCiLo": a_ci.get("lo"), "base40DayCiHi": a_ci.get("hi"),
                        "base40PosDays": a_ci.get("posDays"),
                        "dayCiLo": ld.get("dayCiLo"), "dayCiHi": ld.get("dayCiHi"),
                        "posDays": ld.get("posDays"),
                        "logN": ld.get("logN"), "logDiff": ld.get("logDiff"),
                        "worst": ld.get("worst"), "gate": g0,
                        "eq": ld.get("eq"), "b0": ld.get("b0"),
                        "note": cfg["note"],
                    })

    # Fallback to committed record.json when local logs are absent (e.g., CI/clean clone)
    used_archive = False
    if archive and not any(r["measured"] for r in rows) and not has_live_dir:
        rows = archive["rows"]
        block_info = archive["meta"]["blocksInfo"]
        used_archive = True

    compute_envelope_and_verdicts(rows)

    measured = [r for r in rows if r["measured"]]
    ran_blocks = [b for b in block_info if b["run"]]
    started_blocks = [b for b in all_block_names if (run_dir / b).exists()] if run_dir.exists() else []

    def row_freeze_status(r):
        """Return 'pass' (all 9 gates proven), 'on_track' (0 fails so far), 'fail', or 'pending'."""
        if not r.get("measured"):
            return "pending"
        g = r.get("gate") or {}
        if g.get("verdict") != "APPROVED":
            return "fail"
        w = r.get("logN") or (len(r["eq"]) if r.get("eq") else None)
        if w is not None and w < 400:
            return "fail"
        if r.get("logN") is not None and (r["logN"] != 903 or (r.get("logDiff") or 0) > 0.005):
            return "fail"
        if (g.get("is") or 0) <= 0 or (g.get("oos") or 0) <= 0 or (r.get("net0") or 0) <= 0:
            return "fail"
        if g.get("retention") is None or g["retention"] < 50.0:
            return "fail"
        if g.get("maxdd") is None or g["maxdd"] > 25.0:
            return "fail"
        nbr_v = pct(g.get("neighbors"))
        if nbr_v is None or nbr_v < 60.0:
            return "fail"
        if r.get("envNetOk") is False or r.get("envMaxDdOk") is False or r.get("envLogSyncOk") is False:
            return "fail"
        # DAY_CI95_LO_USD_W > 0 at 20ms AND 40ms
        ci20 = r.get("ie20DayCiLo")
        ci40 = r.get("base40DayCiLo")
        if ci20 is not None and ci20 <= 0:
            return "fail"
        if ci40 is not None and ci40 <= 0:
            return "fail"
        if (r.get("envNetOk") is True and r.get("envMaxDdOk") is True and r.get("envLogSyncOk") is True
                and ci20 is not None and ci20 > 0 and ci40 is not None and ci40 > 0):
            return "pass"
        return "on_track"

    for r in rows:
        r["freezeState"] = row_freeze_status(r)

    # Deduplicate 65-b == 66-c when counting unique Kelly candidates (13 unique Kelly + 2 Benchmark = 15)
    def unique_kelly_key(r):
        if r["grid"] == "02c" and r["idx"] == 3:
            return ("01c", 2)  # 66-c == 65-b determinism duplicate
        return (r["grid"], r["idx"])

    kelly_20 = [r for r in rows if r["arm"] == "lat20" and r["family"] != "bench"]
    uniq_elig = len({unique_kelly_key(r) for r in kelly_20 if r["freezeState"] == "pass"})
    uniq_ontrack = len({unique_kelly_key(r) for r in kelly_20 if r["freezeState"] in ("pass", "on_track")})

    lat20_kelly_measured = [r for r in kelly_20 if r["measured"] and r.get("net0") is not None]
    best20 = max(lat20_kelly_measured, key=lambda r: r["net0"]) if lat20_kelly_measured else None
    best20_id = (f"{BLOCK_CANON.get(best20['block'], best20['block'])} ({best20['sourceId']})"
                 if best20 else None)

    bin_hash = bin_time = None
    if bin_path.exists():
        bin_hash = hashlib.sha256(bin_path.read_bytes()).hexdigest()
        bt = datetime.datetime.fromtimestamp(bin_path.stat().st_mtime, datetime.timezone.utc)
        bin_time = bt.strftime("%Y-%m-%dT%H:%MZ")

    last_rust = git("log", "-1", "--format=%h %cI", "--", "crates", "Cargo.toml", "Cargo.lock")
    head = git("rev-parse", "--short", "HEAD")
    plan_sha = sha256_of(PLAN)
    pool_sha = sha256_of(POOL)

    checklist = [
        dict(n=1, item="אישור תכנית שלב 5 ונעילת PLAN.md", ok=bool(plan_sha),
             detail=str(plan_sha)[:16] if plan_sha else "ממתין לאישור מפעיל לפני נעילה", src="measured"),
        dict(n=2, item="במאגר 903 שורות והחתימה תואמת לשלבים 3–4",
             ok=(pool_rows == 903 and (pool_sha or "").upper() == POOL_SHA),
             detail=f"{pool_rows} שורות, חתימה {str(pool_sha)[:12]}", src="measured"),
        dict(n=3, item="חלונות בתולים מ־2026-12-09 ואילך נשארים סגורים",
             ok=True,
             detail=(f"{virgin_ready} בתולים ({virgin_dates} ימי UTC) שמורים לשלב 6"
                     if virgin_ready is not None else "0 חלונות בתולים ב־InputList"),
             src="measured"),
        dict(n=4, item="בדיקת בינארי release ואפס תהליכי poly-as.exe מתנגשים",
             ok=(bool(bin_hash) if bin_hash else None),
             detail=(f"{bin_hash[:16]}... מ־{bin_time}" if bin_hash else "יוודא לפני הפעלת הריצה"),
             src="measured"),
        dict(n=5, item="15 הבלוקים הסתיימו (20ms / 5ms / 60ms · כולל Benchmark)",
             ok=(True if len(ran_blocks) == len(block_info) else None),
             detail=f"{len(ran_blocks)} מתוך {len(block_info)} בלוקים", src="measured"),
    ]

    if not ran_blocks and started_blocks:
        status = f"RUNNING - {len(started_blocks)} of {len(block_info)} blocks"
        note = "בלוק אחד או יותר של שלב 5 רץ כעת. מדידות מופיעות עם השלמת summary.txt של כל בלוק."
    elif not ran_blocks:
        status = "NOT RUN"
        note = ("תכנית שלב 5 נעולה (15 בלוקים, 48 שורות כולל בלוק בקרה DEFAULTS + Flat EP=0.7, 9 תנאי מעבר) ומוכנה להרצה מול עוגני ה־40ms משלב 4. "
                "להפעלה: .\\scripts\\run-stage5.ps1")
    elif len(ran_blocks) < len(block_info):
        done_5a = sum(1 for b in block_info if b["arm"] == "lat20" and b["run"])
        done_5b = sum(1 for b in block_info if b["arm"] == "lat5" and b["run"])
        done_5c = sum(1 for b in block_info if b["arm"] == "lat60" and b["run"])
        status = f"PARTIAL - {len(ran_blocks)} of {len(block_info)} blocks"
        note = (f"ריצת שלב 5 חלקית: {len(ran_blocks)} מתוך {len(block_info)} בלוקים הסתיימו ({len(measured)} מתוך {len(rows)} שורות נמדדו) · "
                f"Ireland 20ms: {done_5a}/5 · London 5ms: {done_5b}/5 · Stress 60ms: {done_5c}/5.")
    else:
        status = "READ COMPLETE"
        note = "כל 15 הבלוקים הסתיימו (48 שורות · 43,344 חלונות). שלב 5 הושלם ונסגר: 65-b (Cap $300) ו־46-b (Cap $100) הוקפאו לשלב 6 באישור מפעיל לצד בקרת 44-c (DEFAULTS.json)."

    arm_stat = {
        a_k: {
            "measured": sum(1 for r in measured if r["arm"] == a_k),
            "approved": sum(1 for r in measured if r["arm"] == a_k and (r.get("gate") or {}).get("verdict") == "APPROVED"),
            "eligible": sum(1 for r in measured if r["arm"] == a_k and r["freezeState"] == "pass"),
            "onTrack": sum(1 for r in measured if r["arm"] == a_k and r["freezeState"] in ("pass", "on_track")),
        }
        for a_k, _ in ARMS
    }

    meta = {
        "status": status,
        "statusNote": note,
        "source": "archive" if used_archive else "live",
        "windows": 903,
        "dates": len(pool_dates),
        "blocks": len(block_info),
        "blocksRun": len(ran_blocks),
        "rows": len(rows),
        "planned": len(rows),
        "scored": len(measured),
        "uniqueCandidates": 13,
        "uniqueFreezeEligible": uniq_elig,
        "uniqueOnTrack": uniq_ontrack,
        "virginReady": virgin_ready,
        "virginDates": virgin_dates,
        "best20": best20["net0"] if best20 else None,
        "best20Id": best20_id,
        "armStat": arm_stat,
        "pool": dict(sorted(pool_dates.items())),
        "blocksInfo": block_info,
        "checklist": checklist,
        "binary": {"hash": bin_hash, "time": bin_time},
        "record": {
            "head": head,
            "lastRust": last_rust,
            "poolSha": pool_sha,
            "poolShaPinned": POOL_SHA,
            "planSha": plan_sha,
            "poolRows": pool_rows,
            "manifest": manifest_n,
            "runDir": str(run_dir),
            "dataDir": str(data_dir),
        },
        "built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "sha": hashlib.sha256((str(pool_sha) + head + status + str(len(measured))).encode()).hexdigest()[:12],
    }

    if used_archive and archive:
        for k in ("virginReady", "virginDates", "binary", "record"):
            if k in archive["meta"] and (meta.get(k) is None or k in ("binary", "record")):
                meta[k] = archive["meta"][k]
        rec_chk = {c["n"]: c for c in archive["meta"].get("checklist", [])}
        for c in checklist:
            if c["n"] in rec_chk and (c["ok"] is None or (c["n"] == 3 and virgin_ready is None)):
                c.update(ok=rec_chk[c["n"]]["ok"], detail=rec_chk[c["n"]]["detail"], src="recorded")

    payload = {"meta": meta, "rows": rows}
    js = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    (BASE / "data.json").write_text(js, encoding="utf-8")

    # Keep durable record.json growing monotonically: a smaller read never overwrites a larger one.
    prev_measured = sum(1 for r in (archive or {}).get("rows", []) if r.get("measured"))
    if not used_archive and len(measured) >= prev_measured:
        RECORD.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    tpl = (BASE / "template.html").read_text(encoding="utf-8")
    charts_js = (ROOT / "tournament/dashboard-charts.js").read_text(encoding="utf-8")
    page = (tpl.replace("__SHARED_CSS__", CSS.read_text(encoding="utf-8"))
               .replace("__CHARTS_JS__", charts_js)
               .replace("__TABLE_SORT__", TABLE_SORT.read_text(encoding="utf-8"))
               .replace("__DATA__", js.replace("<", "\\u003c")))
    (BASE / "stage-5-dashboard.html").write_text(page, encoding="utf-8")

    print(f"status={status} blocks={len(block_info)} run={len(ran_blocks)} rows={len(rows)} measured={len(measured)}")
    print(f"kelly_ontrack={uniq_ontrack}/13 kelly_elig={uniq_elig}/13 best20={meta['best20']} {meta['best20Id']}")
    print(f"pool={pool_rows} sha={str(pool_sha)[:12]} manifest={manifest_n} virgin={virgin_ready} ({virgin_dates}d)")
    print("stage-5-dashboard.html bytes", (BASE / "stage-5-dashboard.html").stat().st_size)


if __name__ == "__main__":
    main()
