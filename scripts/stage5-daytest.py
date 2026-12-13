"""Day-level significance test for the Stage 5 cells.

The Stage 5 read bootstraps the `903` windows as if they were independent.
They are `11` UTC days of five-minute windows, so the window is the wrong
unit. This script resamples the `11` days instead and prints the same
statistics with honest intervals.

Usage:
    py -3 scripts/stage5-daytest.py
    py -3 scripts/stage5-daytest.py --json tournament/stage-5/dashboard/daytest.json

The blocks are the same `40 / 100 ms` logs the read used. The `250 ms`
blocks are not read, because no gate uses them.
"""
import argparse, json, pathlib, random, re
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parents[1]
TAIL_BYTES = 1 << 19
REPS = 10000
SEED = 20261213

BLOCKS = [
    ("S5-B1-lat40", 40), ("S5-B1-lat100", 100),
    ("S5-B2-lat40", 40), ("S5-B2-lat100", 100),
]

# Canonical cell ids from PLAN.md section 3, in plan order.
IDS = [
    ("C1", ("large", "0.25", "0.7", "off")),
    ("C2", ("large", "0.25", "0.7", "20000")),
    ("C3", ("large", "0.25", "0.7", "30000")),
    ("C4", ("large", "0.25", "0.7", "40000")),
    ("C5", ("large", "0.25", "0.7", "50000")),
    ("C6", ("1000", "0.25", "0.8", "20000")),
    ("C7", ("750", "0.25", "0.8", "20000")),
    ("C8", ("750", "0.3", "0.8", "20000")),
    ("C9", ("1000", "0.3", "0.8", "20000")),
]


def num(text):
    m = re.search(r"-?\d+(?:\.\d+)?", (text or "").replace(",", ""))
    return float(m.group()) if m else None


def norm_bank(text):
    low = (text or "").lower()
    if "off" in low or "flat" in low or not low:
        return "off"
    if "large" in low:
        return "large"
    v = num(text)
    return str(int(v)) if v is not None else low


def norm_tox(text):
    low = (text or "").lower()
    if "off" in low or not low:
        return "off"
    v = num(text)
    if v is None:
        return low
    return str(int(round(v))) if v >= 1000 else str(int(round(v * 1e6)))


def stem_key(stem):
    toks = {}
    for t in stem.split("_"):
        if "-" in t:
            k, v = t.split("-", 1)
            toks.setdefault(k, v.replace("p", ".") if v.replace("p", "").isdigit() else v)
    if not {"bk", "ep", "ts", "kf"} <= set(toks):
        return None
    return (norm_bank(toks["bk"]), str(num(toks["kf"]) or "off"),
            str(num(toks["ep"])), norm_tox(toks["ts"]))


def cell_id(key):
    return next((cid for cid, want in IDS if want == key), "C?")


def window_net(path):
    """The `net_pnl_micro` of the complete `window_end` event."""
    size = path.stat().st_size
    with path.open("rb") as fh:
        fh.seek(max(0, size - TAIL_BYTES))
        data = fh.read()
    line = None
    for raw in reversed(data.splitlines()):
        if b'"window_end"' in raw:
            line = raw
            break
    if line is None:
        for raw in reversed(path.read_bytes().splitlines()):
            if b'"window_end"' in raw:
                line = raw
                break
    if line is None:
        return None
    try:
        payload = json.loads(line).get("payload") or {}
    except json.JSONDecodeError:
        return None
    if payload.get("complete") is not True:
        return None
    return int(payload.get("net_pnl_micro") or 0)


def load(base):
    """{(cell, latency, utc_date): net_micro} plus the window ids seen per row."""
    sums = defaultdict(int)
    seen = defaultdict(set)
    for block, lat in BLOCKS:
        bdir = base / block
        if not (bdir / "summary.txt").exists():
            continue
        for cap in sorted(p for p in bdir.iterdir() if p.is_dir()):
            date = cap.name[:10]
            for f in sorted(cap.glob("*.jsonl")):
                cid = cell_id(stem_key(f.stem))
                if cid == "C?":
                    continue
                v = window_net(f)
                if v is not None:
                    sums[(cid, lat, date)] += v
                    seen[(cid, lat)].add(cap.name)
    return sums, seen


def check_complete(seen):
    """Stop unless every cell at every delay holds the same 903 windows."""
    keys = [(cid, lat) for cid, _ in IDS for lat in (40, 100)]
    bad = sorted(k for k in keys if len(seen.get(k, ())) != 903)
    if bad:
        detail = ", ".join(f"{cid}@{lat} {len(seen.get((cid, lat), ()))}" for cid, lat in bad)
        raise SystemExit(f"incomplete window sets ({detail}); expected 903 each. No interval is reported.")
    for lat in (40, 100):
        ref = seen[(IDS[0][0], lat)]
        for cid, _ in IDS[1:]:
            if seen[(cid, lat)] != ref:
                raise SystemExit(f"window sets differ at {lat} ms for {cid} and {IDS[0][0]}. No interval is reported.")


def boot(v40, v100, reps, seed):
    rng = random.Random(seed)
    n = len(v40)
    net, diff, ret = [], [], []
    for _ in range(reps):
        idx = [rng.randrange(n) for _ in range(n)]
        s40 = sum(v40[i] for i in idx)
        s100 = sum(v100[i] for i in idx)
        net.append(s100)
        diff.append(s100 - s40)
        if s40 > 0:
            ret.append(s100 / s40)
    return net, diff, ret


def q(vals, p):
    s = sorted(vals)
    return s[min(len(s) - 1, int(p * len(s)))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(ROOT / "logs/sweeps/stage-5"))
    ap.add_argument("--json", default="")
    ap.add_argument("--data", default=str(ROOT / "tournament/stage-5/dashboard/data.json"),
                    help="read the window-level CI and retention from the read sheet")
    ap.add_argument("--reps", type=int, default=REPS)
    a = ap.parse_args()
    base = pathlib.Path(a.dir)
    window = {}
    if pathlib.Path(a.data).exists():
        for c in json.loads(pathlib.Path(a.data).read_text(encoding="utf-8"))["cells"]:
            window[c["id"]] = c

    sums, seen = load(base)
    if not sums:
        raise SystemExit(f"no Stage 5 logs under {base}")
    check_complete(seen)
    dates = sorted({d for (_, _, d) in sums})
    print(f"days={len(dates)}  ({dates[0]} to {dates[-1]})  cells=9  reps={a.reps}")

    out = []
    print("\n| Cell | Net40 | Net100 | Days+ 40 | Days+ 100 | CI95 Net100 (day, pool) | CI95 Net100 (window, per window) | CI95 retention (day) | Window retention |")
    print("| :--- | ---: | ---: | ---: | ---: | :--- | :--- | :--- | :--- |")
    for cid, want in IDS:
        v40 = [sums.get((cid, 40, d), 0) for d in dates]
        v100 = [sums.get((cid, 100, d), 0) for d in dates]
        net, diff, ret = boot(v40, v100, a.reps, SEED)
        n40, n100 = sum(v40) / 1e6, sum(v100) / 1e6
        pos40 = sum(1 for x in v40 if x > 0)
        pos100 = sum(1 for x in v100 if x > 0)
        lo, hi = q(net, 0.025) / 1e6, q(net, 0.975) / 1e6
        rlo, rhi = (q(ret, 0.025), q(ret, 0.975)) if ret else (None, None)
        row = {"cell": cid, "net40": n40, "net100": n100, "pos40": pos40,
               "pos100": pos100, "net_lo": lo, "net_hi": hi,
               "ret_lo": None if rlo is None else 100 * rlo,
               "ret_hi": None if rhi is None else 100 * rhi,
               "diff_lo": q(diff, 0.025) / 1e6, "diff_hi": q(diff, 0.975) / 1e6}
        out.append(row)
        lo_s = "n/a" if rlo is None else f"{100 * rlo:.0f}%…{100 * rhi:.0f}%"
        w = window.get(cid) or {}
        wci = "" if w.get("boot_lo") is None else f"`{w['boot_lo']:+.2f}`"
        wret = "" if w.get("ret100") is None else f"`{w['ret100']:.0f}%`"
        print(f"| `{cid}` | `{n40:+.2f}` | `{n100:+.2f}` | `{pos40}/{len(dates)}` | `{pos100}/{len(dates)}` | "
              f"`{lo:+.2f}`…`{hi:+.2f}` | {wci} | `{lo_s}` | {wret} |")
        row["window_lo"] = w.get("boot_lo")
        row["window_ret"] = w.get("ret100")

    print()
    print(f"day-level Net CI95 low > 0: {sum(1 for r in out if r['net_lo'] > 0)}/9")
    print(f"day-level retention CI95 low >= 50%: "
          f"{sum(1 for r in out if r['ret_lo'] is not None and r['ret_lo'] >= 50)}/9")
    print(f"day-level paired diff CI95 excludes zero (positive): "
          f"{sum(1 for r in out if r['diff_lo'] > 0)}/9")
    print(f"positive days, 100 ms: " + ", ".join(f"{r['cell']} {r['pos100']}" for r in out))

    if a.json:
        p = pathlib.Path(a.json)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"days": dates, "cells": out}, indent=1), encoding="utf-8")
        print(f"\nwrote {p}")


if __name__ == "__main__":
    main()
