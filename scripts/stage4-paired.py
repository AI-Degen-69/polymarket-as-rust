"""Paired per-window interval for every Stage 4 Net-vs-parent figure.

Usage:
    py -3 scripts/stage4-paired.py
    py -3 scripts/stage4-paired.py --json tournament/stage-4/dashboard/paired.json

For each Stage 4 row it takes the per-window `net_pnl_micro` of the row and of
its Stage 3 parent, pairs them by capture, and forms the difference
`d = Net(variant, window) - Net(parent, window)`. The 95% interval is
`sum(d) +- t * sd(d) * sqrt(n)`, the same method as results.md section 7.
Divided by the parent Net it gives the interval for `Net vs parent %`, so a
reader can see that two ratios are one measure, not two.

Rows are matched to run files by Net: the log sum equals the row Net to the
cent, as the integrity check in results.md section 1 records.
"""
import argparse, importlib.util, json, math, pathlib, statistics

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load(name, file_name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file_name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


s3 = _load("s3report", "stage3-report.py")
s4 = _load("s4report", "stage4-report.py")
tc = _load("s3tail", "stage3-tailcheck.py")


def tcrit(df):
    """Two-sided 95% Student t."""
    z = 1.959963985
    if df <= 0:
        return z
    g1 = (z**3 + z) / 4
    g2 = (5 * z**5 + 16 * z**3 + 3 * z) / 96
    g3 = (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / 384
    g4 = (79 * z**9 + 776 * z**7 + 1482 * z**5 - 1920 * z**3 - 945 * z) / 92160
    return z + g1 / df + g2 / df**2 + g3 / df**3 + g4 / df**4


def block_series(block_dir):
    """{config stem: {capture: net dollars}}, plus the parse of summary.txt."""
    rec = {}
    for cap in sorted(block_dir.iterdir()):
        if not cap.is_dir():
            continue
        for f in cap.glob("*.jsonl"):
            d = rec.setdefault(f.stem, {})
            for ev in tc.tail_json(f):
                if ev.get("event") != "window_end":
                    continue
                p = ev.get("payload") or {}
                if p.get("complete") is not True:
                    continue
                d[cap.name] = (p.get("net_pnl_micro") or 0) / 1e6
    params, board, gates, _wins = s3.parse(block_dir / "summary.txt")
    return rec, board


def row_series(rec, board, block):
    """{row id: series}. Each row Net must match exactly one config sum."""
    sums = {stem: sum(v.values()) for stem, v in rec.items()}
    out, used = {}, set()
    for b in board:
        hits = [s for s, v in sums.items()
                if s not in used and b["net0"] is not None and abs(v - b["net0"]) < 0.005]
        if len(hits) != 1:
            raise SystemExit(f"{block} {b['id']}: {len(hits)} run files match Net {b['net0']}")
        used.add(hits[0])
        out[b["id"]] = rec[hits[0]]
    return out


def interval(child, parent):
    """Return n, paired diff, margin of error and the ratio interval."""
    common = sorted(set(child) & set(parent))
    d = [child[w] - parent[w] for w in common]
    n = len(d)
    total = sum(d)
    moe = tcrit(n - 1) * statistics.stdev(d) * math.sqrt(n)
    pnet = sum(parent[w] for w in common)
    if pnet <= 0:
        return dict(n=n, diff=round(total, 2), moe=round(moe, 2), pct=None, lo=None, hi=None)
    return dict(n=n, diff=round(total, 2), moe=round(moe, 2),
                pct=100.0 * (pnet + total) / pnet,
                lo=100.0 * (pnet + total - moe) / pnet,
                hi=100.0 * (pnet + total + moe) / pnet)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(ROOT / "logs/sweeps/stage-4"))
    ap.add_argument("--parent-dir", default=str(ROOT / "logs/sweeps/stage-3"))
    ap.add_argument("--blocks", nargs="*", default=None)
    ap.add_argument("--json", default=None, help="write the result to this path")
    a = ap.parse_args()
    base, pbase = pathlib.Path(a.dir), pathlib.Path(a.parent_dir)

    cache, out = {}, {}
    for block, _cls in s4.BLOCKS:
        if a.blocks and block not in a.blocks:
            continue
        if not (base / block / "summary.txt").exists():
            continue
        pblock = s4.PARENT_BLOCK[block][0]
        for name, path in ((block, base), (pblock, pbase)):
            if name not in cache:
                rec, board = block_series(path / name)
                cache[name] = row_series(rec, board, name)
        for rid, cser in cache[block].items():
            idx = int(rid.split("/")[0].lstrip("#"))
            pid = s4.PARENT_ROW.get(block, {}).get(idx, rid)
            out.setdefault(block, {})[rid] = dict(parent=pid,
                                                  **interval(cser, cache[pblock][pid]))

    print("| Block | Row | Parent | n | Paired diff | 95% MoE | Net vs parent % | 95% interval |")
    print("| :--- | :--- | :--- | ---: | ---: | ---: | ---: | :--- |")
    for block in out:
        for rid, r in out[block].items():
            pct = "-" if r["pct"] is None else f"{r['pct']:.1f}%"
            ci = "-" if r["lo"] is None else f"{r['lo']:.1f}% to {r['hi']:.1f}%"
            print(f"| {block} | {rid} | {r['parent']} | {r['n']} | {r['diff']:+.2f} | {r['moe']:.2f} | {pct} | {ci} |")
    print(f"\nrows={sum(len(v) for v in out.values())}")
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
