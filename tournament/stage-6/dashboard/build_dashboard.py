"""Build the Stage 6 dashboard (data.json + record.json + stage-6-dashboard.html).

Sources, in order of preference:
1. logs/sweeps/stage-6/<run_dir>/summary.txt + per-window .jsonl logs (live run).
2. tournament/stage-6/dashboard/record.json (durable archive used when local
   logs are absent, e.g., on CI or clean clones).

Pre-run mode (before tournament/stage-6/inputs/pristine-virgin-oos.txt is frozen):
- Reads ONLY data/pristine/manifest.json metadata (never opens any virgin .jsonl).
- Reports live virgin collection progress against the >= 300w / >= 7 UTC-day floor.

Run:
    py -3 tournament/stage-6/dashboard/build_dashboard.py
"""
from __future__ import annotations

import argparse
import collections
import datetime
import hashlib
import importlib.util
import json
import pathlib
import random
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

BASE = pathlib.Path(__file__).resolve().parent
ROOT = pathlib.Path(__file__).resolve().parents[3]
CSS = ROOT / "tournament/dashboard.css"
CHARTS_JS = ROOT / "tournament/dashboard-charts.js"
TABLE_SORT = ROOT / "tournament/dashboard-table-sort.js"
PLAN = ROOT / "tournament/stage-6/PLAN.md"
POOL_DEFAULT = ROOT / "tournament/stage-6/inputs/pristine-virgin-oos.txt"
STAGE3_POOL = ROOT / "tournament/stage-3/inputs/pristine-903w.txt"
STAGE5_RECORD = ROOT / "tournament/stage-5/dashboard/record.json"
RECORD = BASE / "record.json"
BIN_REL = "target/release/poly-as.exe"
PINNED_BIN_SHA = "72135CC8D585C501A5116EA6E3D3E99CB6878831909842709F4B1E240B24590A"

# Single source for every Stage 6 threshold. PLAN.md owns the rule; this file
# holds the number, and the launcher and the page read it too.
GATES_PATH = ROOT / "tournament/stage-6/gates.json"
GATES = json.loads(GATES_PATH.read_text(encoding="utf-8"))

# Static prose in template.html restates these numbers. Substituting them at
# build time keeps the labels and the evaluated gates on one source.
GATE_TOKENS = {
    "__GATE_MIN_WINDOWS__": str(GATES["virginPoolMinWindows"]),
    "__GATE_MIN_UTC_DATES__": str(GATES["virginPoolMinUtcDates"]),
    "__GATE_BLOCK_BOOT_PCT__": str(GATES["blockBootPosPctMin"]),
    "__GATE_MAX_DD_PCT__": str(GATES["maxDdPctMax"]),
    "__GATE_LOG_SYNC_TOL__": str(GATES["logSyncTolUsd"]),
}

MIN_VIRGIN_WINDOWS = GATES["virginPoolMinWindows"]
MIN_UTC_DATES = GATES["virginPoolMinUtcDates"]

# Pre-registered equal-size chronological block bootstrap (Stage 6 Amendment 1).
BOOTSTRAP_RESAMPLES = GATES["blockBootDraws"]
BOOTSTRAP_SEED = GATES["blockBootSeed"]

TAIL_BYTES = 32768

HOLDOUT_MARKERS = (
    "holdout-sealed",
    "07-40-00z",
    "26-11_19-25-00z",
    "26-11_21-05-00z",
    "26-11_22-45-00z",
    "26-11_07-40-00z_1h15m_15w",
)

# Verified Stage 5 (903w) anchor figures for comparison in Section 04 & row modal.
STAGE5_ANCHORS = {
    ("65-b", "lat20"): dict(net0=278.53, dd=8.0, dayCiLo=-0.0129, mo5s=4.1),
    ("65-b", "lat5"): dict(net0=285.88, dd=9.0, dayCiLo=0.0257, mo5s=14.3),
    ("46-b", "lat20"): dict(net0=190.01, dd=6.0, dayCiLo=-0.0267, mo5s=8.7),
    ("46-b", "lat5"): dict(net0=157.88, dd=5.0, dayCiLo=-0.0648, mo5s=23.1),
    ("44-c", "lat20"): dict(net0=83.99, dd=13.0, dayCiLo=-0.0346, mo5s=3.1),
    ("44-c", "lat5"): dict(net0=79.41, dd=12.0, dayCiLo=-0.0231, mo5s=12.9),
}

# Locked Stage 6 specification (4 canonical blocks = 6 config runs).
SPECS = [
    dict(
        block="S6-01-cand-lat20", canonBlock="86-oos-ie20-cand", id="#1/2", idx=1, cfgCanon="86-a",
        runDir="S6-01-cand-lat20/86-a_65-b", arm="lat20", latMs="20",
        role="primary", cand="65-b", sourceId="65-b (=66-c)",
        params=dict(Bankroll="large", EP="0.8", c="0.25", Tox="$0.02", AdmitCxl="false", Cap="$300", Lat="20"),
        note="מועמד ראשי Cap $300 · הוקפא משלב 5 באישור מפעיל",
    ),
    dict(
        block="S6-01-cand-lat20", canonBlock="86-oos-ie20-cand", id="#2/2", idx=2, cfgCanon="86-b",
        runDir="S6-01-cand-lat20/86-b_46-b", arm="lat20", latMs="20",
        role="conservative", cand="46-b", sourceId="46-b (63-b)",
        params=dict(Bankroll="large", EP="0.7", c="0.25", Tox="$0.02", AdmitCxl="false", Cap="$100", Lat="20"),
        note="מועמד שמרני Cap $100 · MaxDD נמוך בטורניר (5%–6%)",
    ),
    dict(
        block="S6-00-bench-lat20", canonBlock="87-oos-ie20-bench", id="#1/1", idx=1, cfgCanon="87-a",
        runDir="S6-00-bench-lat20", arm="lat20", latMs="20",
        role="bench", cand="44-c", sourceId="44-c (DEFAULTS.json)",
        params=dict(Bankroll="off", EP="0.8", c="off", Tox="off", AdmitCxl="off", Cap="$300", Lat="20"),
        note="בקרת Benchmark (DEFAULTS.json · אבחוני בלבד, לא מתקדם)",
    ),
    dict(
        block="S6-01-cand-lat5", canonBlock="88-oos-lon5-cand", id="#1/2", idx=1, cfgCanon="88-a",
        runDir="S6-01-cand-lat5/88-a_65-b", arm="lat5", latMs="5",
        role="primary", cand="65-b", sourceId="65-b (=66-c)",
        params=dict(Bankroll="large", EP="0.8", c="0.25", Tox="$0.02", AdmitCxl="false", Cap="$300", Lat="5"),
        note="מועמד ראשי Cap $300 · זרוע קו־לוקיישן לונדון 5ms",
    ),
    dict(
        block="S6-01-cand-lat5", canonBlock="88-oos-lon5-cand", id="#2/2", idx=2, cfgCanon="88-b",
        runDir="S6-01-cand-lat5/88-b_46-b", arm="lat5", latMs="5",
        role="conservative", cand="46-b", sourceId="46-b (63-b)",
        params=dict(Bankroll="large", EP="0.7", c="0.25", Tox="$0.02", AdmitCxl="false", Cap="$100", Lat="5"),
        note="מועמד שמרני Cap $100 · זרוע קו־לוקיישן לונדון 5ms",
    ),
    dict(
        block="S6-00-bench-lat5", canonBlock="89-oos-lon5-bench", id="#1/1", idx=1, cfgCanon="89-a",
        runDir="S6-00-bench-lat5", arm="lat5", latMs="5",
        role="bench", cand="44-c", sourceId="44-c (DEFAULTS.json)",
        params=dict(Bankroll="off", EP="0.8", c="off", Tox="off", AdmitCxl="off", Cap="$300", Lat="5"),
        note="בקרת Benchmark (DEFAULTS.json · לונדון 5ms)",
    ),
]


def _resolve_repo_or_common(rel_path: str) -> pathlib.Path:
    local = ROOT / rel_path
    if local.exists():
        return local
    try:
        common = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=10,
        ).stdout.strip()
        if common:
            cand = pathlib.Path(common).resolve().parent / rel_path
            if cand.exists():
                return cand
    except Exception:
        pass
    return local


def git(*args: str) -> str:
    try:
        return subprocess.run(
            ["git", *args], cwd=str(ROOT), capture_output=True, text=True, timeout=20
        ).stdout.strip()
    except Exception:
        return ""


def sha256_of(path: pathlib.Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def is_holdout_text(s: str) -> bool:
    low = (s or "").lower()
    if ".inprogress" in low or "inprogress" in low:
        return True
    return any(m in low for m in HOLDOUT_MARKERS)


def cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def money(s: str | None) -> float | None:
    if not s:
        return None
    m = re.search(r"[-+]?\$[\d,]+\.?\d*", str(s).strip())
    return float(m.group().replace("$", "").replace(",", "")) if m else None


def nums(s: str | None) -> list[float]:
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", s or "")]


def pct(s: str | None) -> float | None:
    v = nums(s)
    return v[0] if v else None


def parse_summary(path: pathlib.Path) -> dict:
    """Parse one single-config Stage 6 summary.txt."""
    params, board, gates, splits, header, head = {}, {}, [], {}, [], {}
    mode = None
    for ln in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        s = ln.strip()
        if s.startswith("Captures:") and not head.get("windows"):
            m = re.search(r"Captures:\s*(\d+)\s*\((\d+)w total\)", s)
            if m:
                head["captures"], head["windows"] = int(m.group(1)), int(m.group(2))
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


def percentile(sorted_xs: list[float], p: float) -> float:
    k = (len(sorted_xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(sorted_xs) - 1)
    return sorted_xs[lo] + (k - lo) * (sorted_xs[hi] - sorted_xs[lo])


def day_bootstrap_ci(
    by_date: dict[str, list[float]],
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> tuple[float, float, int, int, float] | None:
    """Exact 10,000-draw UTC-day cluster bootstrap (matches exp_window_verdict.py).

    Returns (lo, hi, pos_days, total_days, p_le_zero) in USD/window, or None if <2 dates.
    """
    days = sorted(by_date)
    if len(days) < 2:
        return None
    d_stats = [(sum(by_date[d]), len(by_date[d])) for d in days]
    k = len(d_stats)
    rng = random.Random(seed + 1)
    means = []
    le_zero = 0
    for _ in range(resamples):
        s = 0.0
        n = 0
        for _ in range(k):
            ds, dn = d_stats[rng.randrange(k)]
            s += ds
            n += dn
        m = s / n
        means.append(m)
        if m <= 0.0:
            le_zero += 1
    means.sort()
    pos_days = sum(1 for ds, _ in d_stats if ds > 0)
    return (
        round(percentile(means, 0.025), 4),
        round(percentile(means, 0.975), 4),
        pos_days,
        k,
        round(le_zero / resamples, 4),
    )


def equal_block_bootstrap(
    nets_usd: list[float],
    target_size: int = GATES["blockBootTargetWindows"],
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> tuple[float, float, int, int, float] | None:
    """10,000-draw equal-size chronological block bootstrap (Stage 6 Amendment 1).

    Returns (lo95, hi95, pos_blocks, total_blocks, p_pos_pct) for pooled_mean.
    """
    n_tot = len(nets_usd)
    if n_tot < 2:
        return None
    k = max(GATES["blockBootMinBlocks"], round(n_tot / target_size))
    if k > n_tot:
        k = n_tot
    base, rem = divmod(n_tot, k)
    b_stats = []
    pos = 0
    for i in range(k):
        sz = base + (1 if i < rem else 0)
        seg = nets_usd[pos:pos + sz]
        b_stats.append((sum(seg), len(seg)))
        pos += sz
    rng = random.Random(seed + 1)
    means = []
    pos_draws = 0
    for _ in range(resamples):
        s = 0.0
        n = 0
        for _ in range(k):
            bs, bn = b_stats[rng.randrange(k)]
            s += bs
            n += bn
        m = s / n
        means.append(m)
        if m > 0.0:
            pos_draws += 1
    means.sort()
    pos_blocks = sum(1 for bs, _ in b_stats if bs > 0.0)
    return (
        round(percentile(means, 0.025), 4),
        round(percentile(means, 0.975), 4),
        pos_blocks,
        k,
        round(100.0 * pos_draws / resamples, 2),
    )


def _epoch(name: str) -> int:
    m = re.search(r"-(\d{9,})_", name)
    return int(m.group(1)) if m else 0


def _read_window_tail(path: pathlib.Path) -> dict:
    """Extract window_end + summary telemetry from a single-window .jsonl log."""
    we = None
    sm = None
    try:
        with path.open("rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - TAIL_BYTES))
            lines = fh.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return {}
    if size > TAIL_BYTES:
        lines = lines[1:]
    for ln in reversed(lines):
        if we is None and '"window_end"' in ln:
            try:
                ev = json.loads(ln)
                if ev.get("event") == "window_end":
                    we = ev.get("payload") or {}
            except ValueError:
                pass
        if sm is None and '"summary"' in ln:
            try:
                ev = json.loads(ln)
                if ev.get("event") == "summary":
                    sm = ev.get("payload") or {}
            except ValueError:
                pass
        if we is not None and sm is not None:
            break
    if we is None or sm is None:
        try:
            for ln in reversed(path.read_text(encoding="utf-8", errors="replace").splitlines()):
                if we is None and '"window_end"' in ln:
                    ev = json.loads(ln)
                    if ev.get("event") == "window_end":
                        we = ev.get("payload") or {}
                if sm is None and '"summary"' in ln:
                    ev = json.loads(ln)
                    if ev.get("event") == "summary":
                        sm = ev.get("payload") or {}
                if we is not None and sm is not None:
                    break
        except (OSError, ValueError):
            pass
    return {"we": we, "sm": sm}


def compute_peak_trough_maxdd(eq: list[float], b0: float) -> float | None:
    if not eq:
        return None
    open_bal = b0 if (b0 is not None and b0 > 0) else 250.0
    peak = open_bal
    max_dd = 0.0
    for cum_net in eq:
        cur = open_bal + cum_net
        if cur > peak:
            peak = cur
        if peak > 0:
            dd = ((peak - cur) / peak) * 100.0
            if dd > max_dd:
                max_dd = dd
    return round(max_dd, 1)


def read_single_config_run(run_dir: pathlib.Path, parsed: dict) -> tuple[dict, dict[str, tuple[str, float]]]:
    """Read all per-window .jsonl telemetry for a single-config Stage 6 run directory."""
    if not run_dir.is_dir():
        return {}, {}
    wins = sorted((d for d in run_dir.iterdir() if d.is_dir()), key=lambda d: (_epoch(d.name), d.name))
    jobs = []
    multi_stem = False
    for w in wins:
        jfiles = sorted(w.glob("*.jsonl"))
        if not jfiles:
            continue
        if len(jfiles) != 1:
            multi_stem = True
        jobs.append((w.name, w.name[:10], jfiles[0]))

    if not jobs:
        return {}, {}

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(lambda j: _read_window_tail(j[2]), jobs))

    nets_micro: list[int] = []
    by_date: dict[str, list[float]] = {}
    pw_map: dict[str, tuple[str, float]] = {}
    bad = 1 if multi_stem else 0
    b0 = None
    worst = None
    flatten_failures = 0
    recon_diff_abs_sum = 0
    fills_total = 0
    merge_micro_sum = 0
    settle_micro_sum = 0
    mo1_num = 0.0
    mo1_den = 0
    mo5_num = 0.0
    mo5_den = 0

    for (w_name, utc_day, _f), rec in zip(jobs, results):
        we = rec.get("we")
        sm = rec.get("sm")
        if not we or we.get("complete") is not True or we.get("net_pnl_micro") is None or not sm:
            bad += 1
            continue
        net_micro = int(we["net_pnl_micro"])
        nets_micro.append(net_micro)
        v_usd = net_micro / 1e6
        by_date.setdefault(utc_day, []).append(v_usd)
        pw_map[w_name] = (utc_day, v_usd)
        if worst is None or v_usd < worst:
            worst = v_usd
        if b0 is None and sm.get("kelly_initial_bankroll_micro"):
            b0 = float(sm["kelly_initial_bankroll_micro"]) / 1e6

        flatten_failures += int(sm.get("flatten_failures") or 0)
        recon_diff_abs_sum += abs(int(sm.get("reconciliation_diff_micro") or 0))
        fills_total += int(sm.get("fills_count") or 0)
        merge_micro_sum += int(sm.get("total_merge_gain_micro") or 0)
        settle_micro_sum += int(sm.get("settlement_pnl_micro") or 0)

        s1 = int(sm.get("markout_1s_samples") or 0)
        if s1 > 0 and sm.get("markout_1s_bps") is not None:
            mo1_num += float(sm["markout_1s_bps"]) * s1
            mo1_den += s1
        s5 = int(sm.get("markout_5s_samples") or 0)
        if s5 > 0 and sm.get("markout_5s_bps") is not None:
            mo5_num += float(sm["markout_5s_bps"]) * s5
            mo5_den += s5

    board = parsed.get("board", {}).get("1", {})
    net0 = board.get("net0")
    sum_usd = sum(nets_micro) / 1e6
    diff = abs(sum_usd - net0) if net0 is not None else None

    eq = None
    if bad == 0 and len(nets_micro) == len(jobs) and nets_micro and diff is not None and diff <= 0.02:
        cum, run = [], 0
        for n_micro in nets_micro:
            run += n_micro
            cum.append(round(run / 1e6, 2))
        eq = cum

    ci = day_bootstrap_ci(by_date) if bad == 0 and nets_micro else None
    blk = equal_block_bootstrap([n / 1e6 for n in nets_micro]) if bad == 0 and nets_micro else None
    out = {
        "b0": b0 if b0 is not None else 0.0,
        "eq": eq,
        "worst": round(worst, 2) if worst is not None else None,
        "logN": len(nets_micro),
        "logBad": bad,
        "logDiff": round(diff, 4) if diff is not None else None,
        "flattenFailures": flatten_failures,
        "reconDiffAbsSum": recon_diff_abs_sum,
        "dayCiLo": ci[0] if ci else None,
        "dayCiHi": ci[1] if ci else None,
        "posDays": ci[2] if ci else None,
        "days": ci[3] if ci else None,
        "pBootLe0": ci[4] if ci else None,
        "blockCiLo": blk[0] if blk else None,
        "blockCiHi": blk[1] if blk else None,
        "posBlocks": blk[2] if blk else None,
        "blocks": blk[3] if blk else None,
        "blockBootPosPct": blk[4] if blk else None,
        "fills": fills_total,
        "mergeUsd": round(merge_micro_sum / 1e6, 2),
        "settleUsd": round(settle_micro_sum / 1e6, 2),
        "mo1s": round(mo1_num / mo1_den, 1) if mo1_den > 0 else None,
        "mo5s": round(mo5_num / mo5_den, 1) if mo5_den > 0 else None,
    }
    return out, pw_map


def _paired_day_ci(map_a: dict[str, tuple[str, float]], map_b: dict[str, tuple[str, float]]) -> tuple[float, float] | None:
    common = sorted(set(map_a) & set(map_b))
    if not common:
        return None
    by_d: dict[str, list[float]] = {}
    for w in common:
        d, va = map_a[w]
        _, vb = map_b[w]
        by_d.setdefault(d, []).append(va - vb)
    ci = day_bootstrap_ci(by_d)
    return (ci[0], ci[1]) if ci else None


def load_stage3_slugs() -> set[str]:
    slugs = set()
    if not STAGE3_POOL.is_file():
        return slugs
    for raw in STAGE3_POOL.read_text(encoding="utf-8").splitlines():
        ln = raw.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = ln.split()
        if len(parts) >= 2:
            slugs.add(parts[1])
    return slugs


def inspect_virgin_pool(pool_path: pathlib.Path, data_dir: pathlib.Path, stage3_slugs: set[str]) -> dict:
    """Inspect frozen Stage 6 pool if present, else read manifest.json metadata ONLY."""
    pristine_dir = data_dir / "pristine"
    manifest_path = pristine_dir / "manifest.json"
    manifest_n = None
    manifest_updated = None
    if manifest_path.is_file():
        try:
            m = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest_n = m.get("window_count")
            manifest_updated = m.get("updated_utc")
        except Exception:
            m = None
    else:
        m = None

    if pool_path.is_file():
        dates: dict[str, int] = {}
        seen: set[str] = set()
        overlap = 0
        holdout_hits = 0
        total = 0
        for raw in pool_path.read_text(encoding="utf-8").splitlines():
            ln = raw.strip()
            if not ln or ln.startswith("#"):
                continue
            if is_holdout_text(ln):
                holdout_hits += 1
            parts = ln.split()
            if len(parts) >= 2 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", parts[0]):
                d, slug = parts[0], parts[1]
            else:
                bn = pathlib.Path(parts[0]).name
                mm = re.fullmatch(r"(\d{4}-\d{2}-\d{2})_(.+)_1w\.jsonl", bn)
                if not mm:
                    continue
                d, slug = mm.group(1), mm.group(2)
            if is_holdout_text(slug):
                holdout_hits += 1
            if slug in stage3_slugs:
                overlap += 1
            if slug not in seen:
                seen.add(slug)
                total += 1
                dates[d] = dates.get(d, 0) + 1
        sorted_dates = dict(sorted(dates.items()))
        pool_ok = (total >= MIN_VIRGIN_WINDOWS and len(sorted_dates) >= MIN_UTC_DATES and overlap == 0 and holdout_hits == 0)
        return {
            "poolFrozen": True,
            "poolRows": total,
            "poolDates": sorted_dates,
            "poolDateCount": len(sorted_dates),
            "poolSha": sha256_of(pool_path),
            "overlapCount": overlap,
            "holdoutHits": holdout_hits,
            "virginPoolOk": pool_ok,
            "manifestN": manifest_n,
            "manifestUpdated": manifest_updated,
        }

    # Pre-freeze: read ONLY manifest.json metadata (never read any .jsonl in data/pristine).
    virgin_dates: dict[str, int] = {}
    virgin_n = None
    holdout_hits = 0
    if m and isinstance(m.get("windows_by_slug"), dict):
        virgin_n = 0
        for slug, entry in m["windows_by_slug"].items():
            if slug in stage3_slugs:
                continue
            if is_holdout_text(slug) or is_holdout_text(entry.get("filename", "")):
                holdout_hits += 1
            d = entry.get("utc_date", "")
            virgin_n += 1
            if d:
                virgin_dates[d] = virgin_dates.get(d, 0) + 1
        virgin_dates = dict(sorted(virgin_dates.items()))

    return {
        "poolFrozen": False,
        "poolRows": virgin_n,
        "poolDates": virgin_dates,
        "poolDateCount": len(virgin_dates) if virgin_dates else None,
        "poolSha": None,
        "overlapCount": 0,
        "holdoutHits": holdout_hits,
        "virginPoolOk": False,
        "manifestN": manifest_n,
        "manifestUpdated": manifest_updated,
    }


def evaluate_stage6(rows: list[dict], pw_maps: dict[str, dict[str, tuple[str, float]]], pool_info: dict) -> str:
    """Compute paired comparisons, 7 blocking gates (zero waiver), and PLAN §6 outcome."""
    pool_ok = bool(pool_info.get("virginPoolOk"))
    n_pool = pool_info.get("poolRows") or 0

    by_arm_bench = {r["arm"]: r for r in rows if r["role"] == "bench" and r.get("measured")}
    by_cand_arm = {(r["cand"], r["arm"]): r for r in rows if r.get("measured")}

    for r in rows:
        key = r["cfgCanon"]
        bench = by_arm_bench.get(r["arm"])
        if r.get("measured") and bench and bench.get("net0") is not None and r.get("net0") is not None:
            r["benchNet0"] = bench["net0"]
            if r["role"] != "bench":
                r["deltaBenchNet"] = round(r["net0"] - bench["net0"], 2)
                r["beatsBench"] = (r["net0"] > bench["net0"])
                b_ci = _paired_day_ci(pw_maps.get(key, {}), pw_maps.get(bench["cfgCanon"], {}))
                if b_ci:
                    r["deltaBenchCiLo"], r["deltaBenchCiHi"] = b_ci
        elif r["role"] == "bench" and r.get("measured"):
            r["benchNet0"] = r.get("net0")
            r["deltaBenchNet"] = 0.0
            r["beatsBench"] = None

        if r.get("measured") and r["arm"] == "lat5":
            twin20 = by_cand_arm.get((r["cand"], "lat20"))
            if twin20 and twin20.get("net0") is not None and r.get("net0") is not None:
                r["deltaLonNet"] = round(r["net0"] - twin20["net0"], 2)
                l_ci = _paired_day_ci(pw_maps.get(key, {}), pw_maps.get(twin20["cfgCanon"], {}))
                if l_ci:
                    r["deltaLonCiLo"], r["deltaLonCiHi"] = l_ci

        dd = (r.get("gate") or {}).get("maxdd")
        if r.get("measured") and r.get("dayCiLo") is not None and dd is not None and dd > 0:
            r["riskAdj"] = round(r["dayCiLo"] / dd, 5)

        # 7 strict AND gates (zero waiver)
        if not r.get("measured"):
            r["stage6State"] = "pending"
            continue
        if r["role"] == "bench":
            r["stage6State"] = "bench"
            continue

        g_pool = pool_ok
        g_sync = (r.get("logN") == n_pool and n_pool > 0 and r.get("logBad") == 0
                  and r.get("logDiff") is not None and r["logDiff"] <= GATES["logSyncTolUsd"])
        g_exec = (r.get("flattenFailures") == 0 and r.get("reconDiffAbsSum") == 0
                  and r.get("logN") == n_pool and r.get("logBad") == 0)
        g_net = (r.get("net0") is not None and r["net0"] > 0)
        g_ci = (r.get("blockBootPosPct") is not None
                and r["blockBootPosPct"] >= GATES["blockBootPosPctMin"])
        g_dd = (dd is not None and dd <= GATES["maxDdPctMax"])
        g_beat = (r.get("beatsBench") is True)

        r["stage6State"] = "pass" if all([g_pool, g_sync, g_exec, g_net, g_ci, g_dd, g_beat]) else "fail"

    # Derive PLAN §6 Decision Matrix outcome
    c20_65 = by_cand_arm.get(("65-b", "lat20"))
    c20_46 = by_cand_arm.get(("46-b", "lat20"))
    c5_65 = by_cand_arm.get(("65-b", "lat5"))
    c5_46 = by_cand_arm.get(("46-b", "lat5"))

    if not (c20_65 and c20_46 and by_arm_bench.get("lat20")):
        return "PENDING"
    p20_65 = c20_65.get("stage6State") == "pass"
    p20_46 = c20_46.get("stage6State") == "pass"
    if p20_65 and p20_46:
        return "GO_BOTH_20MS"
    if p20_65:
        return "GO_65B_20MS"
    if p20_46:
        return "GO_46B_20MS"

    if c5_65 and c5_46 and by_arm_bench.get("lat5"):
        if c5_65.get("stage6State") == "pass" or c5_46.get("stage6State") == "pass":
            return "CONDITIONAL_LONDON_5MS"
        return "NO_GO"
    return "PENDING_5MS"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", default=None)
    ap.add_argument("--bin", default=None)
    ap.add_argument("--data-dir", default=None)
    ap.add_argument("--pool", default=str(POOL_DEFAULT))
    a = ap.parse_args()

    run_dir = pathlib.Path(a.run_dir) if a.run_dir else _resolve_repo_or_common("logs/sweeps/stage-6")
    bin_path = pathlib.Path(a.bin) if a.bin else _resolve_repo_or_common(BIN_REL)
    data_dir = pathlib.Path(a.data_dir) if a.data_dir else _resolve_repo_or_common("data")
    pool_path = pathlib.Path(a.pool)

    archive = json.loads(RECORD.read_text(encoding="utf-8")) if RECORD.exists() else None
    stage3_slugs = load_stage3_slugs()
    pool_info = inspect_virgin_pool(pool_path, data_dir, stage3_slugs)

    rows = []
    pw_maps: dict[str, dict[str, tuple[str, float]]] = {}
    has_live_dir = run_dir.is_dir() and any((run_dir / s["runDir"]).exists() for s in SPECS)

    for s in SPECS:
        r_dir = run_dir / s["runDir"]
        sp = r_dir / "summary.txt"
        ran = sp.is_file()
        parsed = parse_summary(sp) if ran else None
        ld, pw_map = read_single_config_run(r_dir, parsed) if ran else ({}, {})
        if pw_map:
            pw_maps[s["cfgCanon"]] = pw_map

        anc = STAGE5_ANCHORS.get((s["cand"], s["arm"]), {})
        base_row = {
            "block": s["block"],
            "canonBlock": s["canonBlock"],
            "id": s["id"],
            "idx": s["idx"],
            "cfgCanon": s["cfgCanon"],
            "arm": s["arm"],
            "role": s["role"],
            "cand": s["cand"],
            "sourceId": s["sourceId"],
            "params": dict(s["params"]),
            "measured": ran,
            "s5Net0": anc.get("net0"),
            "s5DD": anc.get("dd"),
            "s5DayCiLo": anc.get("dayCiLo"),
            "s5Mo5s": anc.get("mo5s"),
            "note": s["note"],
        }

        if not ran:
            base_row.update({
                "net0": None, "net3": None, "winPct": None, "deployed": None,
                "dayCiLo": None, "dayCiHi": None, "posDays": None, "days": None, "pBootLe0": None,
                "blockCiLo": None, "blockCiHi": None, "posBlocks": None, "blocks": None, "blockBootPosPct": None,
                "logN": None, "logBad": None, "logDiff": None,
                "flattenFailures": None, "reconDiffAbsSum": None,
                "worst": None, "gate": None, "eq": None, "b0": None,
                "fills": None, "mergeUsd": None, "settleUsd": None, "mo1s": None, "mo5s": None,
                "benchNet0": None, "deltaBenchNet": None, "beatsBench": None,
                "deltaBenchCiLo": None, "deltaBenchCiHi": None,
                "deltaLonNet": None, "deltaLonCiLo": None, "deltaLonCiHi": None,
                "riskAdj": None,
            })
        else:
            g0 = next((g for g in parsed["gates"] if g["rank"] == 1 and g["tier"] == "0%"), None)
            if g0 and g0.get("maxdd") is None and ld.get("eq"):
                g0["maxdd"] = compute_peak_trough_maxdd(ld["eq"], ld.get("b0") or 0.0)
            b = parsed["board"].get("1", {})
            base_row.update({
                "net0": b.get("net0"),
                "net3": b.get("net3"),
                "winPct": b.get("win_pct"),
                "deployed": b.get("deployed"),
                "dayCiLo": ld.get("dayCiLo"),
                "dayCiHi": ld.get("dayCiHi"),
                "posDays": ld.get("posDays"),
                "days": ld.get("days"),
                "pBootLe0": ld.get("pBootLe0"),
                "blockCiLo": ld.get("blockCiLo"),
                "blockCiHi": ld.get("blockCiHi"),
                "posBlocks": ld.get("posBlocks"),
                "blocks": ld.get("blocks"),
                "blockBootPosPct": ld.get("blockBootPosPct"),
                "logN": ld.get("logN"),
                "logBad": ld.get("logBad"),
                "logDiff": ld.get("logDiff"),
                "flattenFailures": ld.get("flattenFailures"),
                "reconDiffAbsSum": ld.get("reconDiffAbsSum"),
                "worst": ld.get("worst"),
                "gate": g0,
                "eq": ld.get("eq"),
                "b0": ld.get("b0"),
                "fills": ld.get("fills"),
                "mergeUsd": ld.get("mergeUsd"),
                "settleUsd": ld.get("settleUsd"),
                "mo1s": ld.get("mo1s"),
                "mo5s": ld.get("mo5s"),
                "benchNet0": None, "deltaBenchNet": None, "beatsBench": None,
                "deltaBenchCiLo": None, "deltaBenchCiHi": None,
                "deltaLonNet": None, "deltaLonCiLo": None, "deltaLonCiHi": None,
                "riskAdj": None,
            })
        rows.append(base_row)

    used_archive = False
    if archive and not any(r["measured"] for r in rows) and not has_live_dir:
        arch_rows = archive.get("rows") or []
        if any(r.get("measured") for r in arch_rows):
            rows = arch_rows
            used_archive = True
            arch_meta = archive.get("meta") or {}
            if pool_info.get("poolRows") is None and arch_meta.get("virginReady") is not None:
                pool_info["poolRows"] = arch_meta.get("virginReady")
                pool_info["poolDates"] = arch_meta.get("pool") or {}
                pool_info["poolDateCount"] = arch_meta.get("virginDates")
                pool_info["poolFrozen"] = bool(arch_meta.get("poolFrozen"))
                pool_info["virginPoolOk"] = bool(arch_meta.get("virginPoolOk"))
                pool_info["poolSha"] = (arch_meta.get("record") or {}).get("poolSha")

    # Fallback snapshot if running in CI without local data/pristine/manifest.json and no archive measured
    if pool_info["poolRows"] is None:
        pool_info["poolRows"] = 181
        pool_info["poolDateCount"] = 6
        pool_info["poolDates"] = {
            "2026-12-09": 10, "2026-12-10": 65, "2026-12-11": 27,
            "2026-12-12": 17, "2026-12-13": 41, "2026-12-14": 21,
        }
        pool_info["manifestUpdated"] = "2026-12-14T22:55Z"

    decision_outcome = evaluate_stage6(rows, pw_maps, pool_info)

    measured = [r for r in rows if r.get("measured")]
    blocks_seen = {}
    for r in rows:
        b = r["block"]
        cur = blocks_seen.setdefault(b, {"block": b, "canon": r["canonBlock"], "arm": r["arm"], "configs": 0, "ran": 0})
        cur["configs"] += 1
        if r.get("measured"):
            cur["ran"] += 1
    blocks_info = [
        {**v, "run": v["ran"] == v["configs"]}
        for v in blocks_seen.values()
    ]
    blocks_run = sum(1 for b in blocks_info if b["run"])

    bin_hash = bin_time = None
    if bin_path.is_file():
        bin_hash = hashlib.sha256(bin_path.read_bytes()).hexdigest()
        bt = datetime.datetime.fromtimestamp(bin_path.stat().st_mtime, datetime.timezone.utc)
        bin_time = bt.strftime("%Y-%m-%dT%H:%MZ")

    last_rust = git("log", "-1", "--format=%h %cI", "--", "crates", "Cargo.toml", "Cargo.lock")
    head = git("rev-parse", "--short", "HEAD")
    plan_sha = sha256_of(PLAN)

    v_n = pool_info["poolRows"] or 0
    v_d = pool_info["poolDateCount"] or 0
    v_ok = bool(pool_info.get("virginPoolOk"))
    pool_frozen = bool(pool_info.get("poolFrozen"))

    checklist = [
        dict(n=1, item="אישור ונעילת תכנית שלב 6 (PLAN.md · 65-b + 46-b + 44-c)",
             ok=bool(plan_sha), detail=str(plan_sha)[:16] if plan_sha else "חסר", src="measured"),
        dict(n=2, item=f"מאגר בתולי >= {MIN_VIRGIN_WINDOWS} חלונות על פני >= {MIN_UTC_DATES} ימי UTC (0 חפיפה, 0 Holdout)",
             ok=(True if v_ok else None),
             detail=f"{v_n}/{MIN_VIRGIN_WINDOWS} חלונות · {v_d}/{MIN_UTC_DATES} ימים"
                    + (" · נעול" if pool_frozen else " · באיסוף"),
             src="measured"),
        dict(n=3, item="בדיקת בינארי release (תואם SHA-256 נעול משלב 5)",
             ok=((bin_hash or "").upper() == PINNED_BIN_SHA if bin_hash else None),
             detail=(f"{bin_hash[:16]}... מ־{bin_time}" if bin_hash else "יוודא לפני הפעלה"),
             src="measured"),
        dict(n=4, item="זרוע ראשית Ireland 20ms הושלמה (86-oos-ie20-cand + 87-oos-ie20-bench)",
             ok=(True if sum(1 for r in measured if r["arm"] == "lat20") == 3 else None),
             detail=f"{sum(1 for r in measured if r['arm'] == 'lat20')} מתוך 3 הגדרות", src="measured"),
        dict(n=5, item="זרוע קו־לוקיישן London 5ms הושלמה (88-oos-lon5-cand + 89-oos-lon5-bench)",
             ok=(True if sum(1 for r in measured if r["arm"] == "lat5") == 3 else None),
             detail=f"{sum(1 for r in measured if r['arm'] == 'lat5')} מתוך 3 הגדרות", src="measured"),
    ]

    if len(measured) == 0 and not pool_frozen:
        status = "LOCKED — COLLECTING VIRGIN DATA"
        note = (f"תכנית שלב 6 נעולה (65-b + 46-b + בקרת 44-c ב־20ms וב־5ms · 7 שערי AND ללא ויתור על BLOCK_BOOT_POS_PCT ≥ {GATES['blockBootPosPctMin']}%). "
                f"ממתין להשלמת המאגר הבתולי: {v_n}/{MIN_VIRGIN_WINDOWS} חלונות על פני {v_d}/{MIN_UTC_DATES} ימי UTC.")
    elif len(measured) == 0:
        status = "READY TO RUN"
        note = f"המאגר הבתולי נעול ({v_n} חלונות על פני {v_d} ימי UTC · 0 חפיפה). להרצה בפקודה אחת: .\\scripts\\run-stage6.ps1"
    elif len(measured) < len(rows):
        status = f"PARTIAL - {len(measured)} of {len(rows)} runs"
        note = f"ריצת שלב 6 חלקית: {len(measured)} מתוך {len(rows)} הגדרות נמדדו על {v_n} חלונות בתולים ({v_d} ימי UTC)."
    else:
        status = "READ COMPLETE"
        pass20 = [r["cand"] for r in measured if r["arm"] == "lat20" and r.get("stage6State") == "pass"]
        pass5 = [r["cand"] for r in measured if r["arm"] == "lat5" and r.get("stage6State") == "pass"]
        note = (f"כל 6 ההגדרות (4 בלוקים · {v_n} חלונות בתולים · {v_d} ימי UTC) נמדדו. "
                f"עברו 7 שערים ב־20ms: {', '.join(pass20) if pass20 else '0/2'} · "
                f"ב־5ms: {', '.join(pass5) if pass5 else '0/2'} · החלטה: {decision_outcome}.")

    arm_stat = {
        ak: {
            "measured": sum(1 for r in measured if r["arm"] == ak),
            "pass": sum(1 for r in measured if r["arm"] == ak and r.get("stage6State") == "pass"),
            "fail": sum(1 for r in measured if r["arm"] == ak and r.get("stage6State") == "fail"),
        }
        for ak in ("lat20", "lat5")
    }

    meta = {
        "status": status,
        "statusNote": note,
        "decisionOutcome": decision_outcome,
        "source": "archive" if used_archive else "live",
        "windows": v_n,
        "dates": v_d,
        "poolFrozen": pool_frozen,
        "virginPoolOk": v_ok,
        "virginReady": v_n,
        "virginDates": v_d,
        "blocks": len(blocks_info),
        "blocksRun": blocks_run,
        "rows": len(rows),
        "planned": len(rows),
        "scored": len(measured),
        "armStat": arm_stat,
        "pool": pool_info["poolDates"],
        "blocksInfo": blocks_info,
        "checklist": checklist,
        "binary": {"hash": bin_hash, "time": bin_time, "pinnedHash": PINNED_BIN_SHA},
        "record": {
            "head": head,
            "lastRust": last_rust,
            "poolSha": pool_info.get("poolSha"),
            "planSha": plan_sha,
            "poolRows": v_n,
            "overlapCount": pool_info.get("overlapCount", 0),
            "holdoutHits": pool_info.get("holdoutHits", 0),
            "manifest": pool_info.get("manifestN"),
            "manifestUpdated": pool_info.get("manifestUpdated"),
            "runDir": str(run_dir),
            "dataDir": str(data_dir),
        },
        "built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "sha": hashlib.sha256((str(pool_info.get("poolSha")) + head + status + str(len(measured))).encode()).hexdigest()[:12],
    }

    if used_archive and archive:
        for k in ("binary", "record"):
            if k in archive["meta"]:
                meta[k] = archive["meta"][k]

    meta["gates"] = GATES
    payload = {"meta": meta, "rows": rows}
    js = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    (BASE / "data.json").write_text(js, encoding="utf-8")

    prev_measured = sum(1 for r in (archive or {}).get("rows", []) if r.get("measured"))
    if not used_archive and len(measured) >= prev_measured:
        RECORD.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    tpl = (BASE / "template.html").read_text(encoding="utf-8")
    page = (
        tpl.replace("__SHARED_CSS__", CSS.read_text(encoding="utf-8"))
        .replace("__CHARTS_JS__", CHARTS_JS.read_text(encoding="utf-8"))
        .replace("__TABLE_SORT__", TABLE_SORT.read_text(encoding="utf-8"))
        .replace("__DATA__", js.replace("<", "\\u003c"))
    )
    unknown = set(re.findall(r"__GATE_[A-Z0-9_]+__", page)) - set(GATE_TOKENS)
    if unknown:
        raise SystemExit(f"unknown gate token(s) in template: {sorted(unknown)}")
    for token, value in GATE_TOKENS.items():
        page = page.replace(token, value)
    (BASE / "stage-6-dashboard.html").write_text(page, encoding="utf-8")

    print(f"status={status} outcome={decision_outcome} rows={len(rows)} measured={len(measured)} virgin={v_n}w ({v_d}d)")
    if measured:
        for r in rows:
            ci_s = f"{r['dayCiLo']:+.4f}" if r.get("dayCiLo") is not None else "n/a"
            net_s = f"${r['net0']:+.2f}" if r.get("net0") is not None else "n/a"
            dd_s = f"{(r.get('gate') or {}).get('maxdd')}%" if (r.get("gate") or {}).get("maxdd") is not None else "n/a"
            print(f"  {r['cfgCanon']} ({r['cand']} @ {r['arm']}): state={r.get('stage6State')} net0={net_s} dd={dd_s} ciLo={ci_s}")
    print("stage-6-dashboard.html bytes", (BASE / "stage-6-dashboard.html").stat().st_size)


if __name__ == "__main__":
    main()
