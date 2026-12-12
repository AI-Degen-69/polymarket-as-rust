"""Worst-window tail check for Stage 3 (PLAN.md section 6.3).

Usage:
    py -3 scripts/stage3-tailcheck.py
    py -3 scripts/stage3-tailcheck.py --dir logs/sweeps/stage2-gatefix
    py -3 scripts/stage3-tailcheck.py --blocks S2-01a-anchor-and-kelly-prob
    py -3 scripts/stage3-tailcheck.py --stage 4

`--stage 4` reads the Stage 4 blocks and defaults `--dir` to
`logs/sweeps/stage-4`.

For every configuration in every block it:
  1. reads the `window_end` rows of the run logs,
  2. sums `net_pnl_micro` over the rows where `complete` is true,
  3. compares that sum with the row Net in `summary.txt`,
  4. takes the worst single complete window and compares it with the track bound.

Track A bound is -$12.50. Track B bound is -3.5% of the bankroll. Rows outside
both tracks get no bound and are marked `n/a`.

The log is read from its tail first: `window_end` is the second-to-last line of
a window file. If the tail holds no `window_end`, the whole file is read.

Exit code 1 means at least one row is void: a sum mismatch, an incomplete
window, or a stem with no matching row.
"""
import argparse, importlib.util, json, pathlib, re, sys
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parents[1]
TAIL_BYTES = 16384
TOL_MICRO = 5000          # the summary prints cents, so half a cent is rounding
TRACK_A_BOUND = -12.50
TRACK_B_FRACTION = -0.035

spec = importlib.util.spec_from_file_location("s3report", ROOT / "scripts/stage3-report.py")
s3 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s3)

# Stem token -> column name in the CONFIG PARAMETERS table.
KEYMAP = {
    "g": "Gamma", "var": "Variance", "t1": "Min Ticks", "xt": "Cross Loss",
    "ep": "Entry Prob", "epx": "Entry Price", "ec": "Entry Cut",
    "bk": "Bankroll", "kf": "Kelly c", "ts": "Toxic Spread",
    "l1c": "Leg1 Cap", "lc": "Leg1 Cap", "MaxPair": "MaxPair",
}
# Columns whose summary value is dollars and whose stem value is micro-units.
MICRO = {"Cross Loss", "Leg1 Cap", "Toxic Spread", "MaxPair"}


def num(text):
    m = re.search(r"-?\d+(?:\.\d+)?", (text or "").replace(",", ""))
    return float(m.group()) if m else None


def norm_token(v):
    """Stems write decimals as 0p7. Turn that back into 0.7."""
    return v.replace("p", ".") if re.fullmatch(r"\d+p\d+", v or "") else v


def bankroll_of(cell):
    """Bankroll cell -> dollars, or None for flat rows."""
    if not cell or "off" in cell.lower():
        return None
    v = num(cell)
    return v if v and v >= 100 else None


def find_key(row, want):
    """Summary headers are cut to a fixed width, so match on a prefix."""
    if want in row:
        return want
    if want == "Leg1 Cap":
        cand = [k for k in row if "Leg1" in k]
    else:
        cand = [k for k in row if k.startswith(want) or want.startswith(k)]
    return cand[0] if len(cand) == 1 else None


def match_row(tokens, row, maxpair):
    """Score one stem against one parameter row. 0 means no match."""
    score = 0
    for key, val in tokens:
        want = KEYMAP.get(key)
        if want is None:
            continue
        if want == "MaxPair":
            have = maxpair
        else:
            name = find_key(row, want)
            if name is None:
                return 0
            have = row[name]
        tv_s = (val or "").lower().strip()
        hv_s = (have or "").lower().replace("$", "").replace(",", "").strip()
        if tv_s and tv_s in (hv_s, hv_s.split()[0] if hv_s else ""):
            score += 1                      # covers off / true / large
            continue
        if want == "Bankroll":
            hv, tv = bankroll_of(have), num(val)
            score += 1 if (hv is not None and tv is not None and abs(hv - tv) < 1) else 0
            continue
        hv, tv = num(have), num(val)
        if hv is None or tv is None:
            continue
        ok = abs(hv * 1e6 - tv) < 500 if want in MICRO or want == "MaxPair" \
            else abs(hv - tv) < 1e-9
        score += 1 if ok else 0
    return score


def tail_json(path):
    """Yield the parsed events near the end of one window log."""
    with path.open("rb") as fh:
        fh.seek(0, 2)
        size = fh.tell()
        fh.seek(max(0, size - TAIL_BYTES))
        buf = fh.read().decode("utf-8", "replace")
    parts = buf.splitlines()[1:] if size > TAIL_BYTES else buf.splitlines()
    found = [p for p in parts if '"window_end"' in p]
    if not found:
        for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if '"window_end"' in ln:
                found.append(ln)
    for ln in found:
        try:
            d = json.loads(ln)
        except ValueError:
            yield {"event": "<bad>"}
            continue
        yield d


def collect(base, block):
    rec = defaultdict(lambda: dict(sum=0, n=0, incomplete=0, worst=None, worst_at=None, bad=0))
    for cap in sorted((base / block).iterdir()):
        if not cap.is_dir():
            continue
        for f in cap.glob("*.jsonl"):
            r = rec[f.stem]
            for ev in tail_json(f):
                if ev.get("event") == "<bad>":
                    r["bad"] += 1
                    continue
                if ev.get("event") != "window_end":
                    continue
                p = ev.get("payload") or {}
                if p.get("complete") is not True:
                    r["incomplete"] += 1
                    continue
                v = p.get("net_pnl_micro") or 0
                r["sum"] += v
                r["n"] += 1
                if r["worst"] is None or v < r["worst"]:
                    r["worst"] = v
                    r["worst_at"] = p.get("market_slug")
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=None,
                    help="run directory (default: logs/sweeps/stage-<stage>)")
    ap.add_argument("--blocks", nargs="*", default=None)
    ap.add_argument("--maxpair", default="980000", help="default max pair bid in micro")
    ap.add_argument("--stage", type=int, default=3, choices=(3, 4),
                    help="3 reads the stage-3 blocks, 4 reads the stage-4 blocks")
    a = ap.parse_args()
    base = pathlib.Path(a.dir) if a.dir else ROOT / "logs/sweeps" / f"stage-{a.stage}"
    if not base.exists():
        sys.exit(f"no run directory at {base}")

    blocks = s3.BLOCKS
    if a.stage == 4:
        spec4 = importlib.util.spec_from_file_location("s4report", ROOT / "scripts/stage4-report.py")
        s4 = importlib.util.module_from_spec(spec4)
        spec4.loader.exec_module(s4)
        blocks = s4.BLOCKS

    bad_rows, lines = [], []
    tot_rows = tot_ok = 0
    for block, cls in blocks:
        if a.blocks and block not in a.blocks:
            continue
        summ = base / block / "summary.txt"
        if not summ.exists():
            print(f"{block}: no summary.txt, skipped")
            continue
        params, board, gates, wins = s3.parse(summ)
        mx = re.search(r"MaxPair=\$([\d.]+)", summ.read_text(encoding="utf-8-sig", errors="replace"))
        maxpair = f"{float(mx.group(1)) * 1e6:.0f}" if mx else a.maxpair
        rec = collect(base, block)
        stem_row = {}
        for stem in sorted(rec):
            toks = []
            for t in stem.split("_"):
                if "-" in t:
                    k, v = t.split("-", 1)
                elif re.fullmatch(r"b\d+", t):
                    k, v = "MaxPair", t[1:]
                else:
                    continue
                if k in KEYMAP:
                    toks.append((k, norm_token(v)))
            scored = []
            for rid, row in params.items():
                sc = match_row(toks, row, maxpair)
                scored.append((sc, rid))
            scored.sort(reverse=True)
            top = [r for s, r in scored if s == scored[0][0]] if scored else []
            if len(top) == 1 and scored[0][0] > 0:
                stem_row[stem] = top[0]
            else:
                stem_row[stem] = None
        for stem, rid in sorted((k, v) for k, v in stem_row.items()):
            r = rec[stem]
            if rid is None:
                bad_rows.append(f"{block}: no row matched stem {stem}")
                lines.append([block.split("-")[0] + "-" + block.split("-")[1], stem[:24] + "...", "-", "-", "-", "-", r["n"], r["incomplete"], "-", "-", "NO ROW"])
                continue
            bid = f"#{rid}/{len(params)}"
            net = next((b["net0"] for b in board if b["id"] == bid), None)
            prm = params.get(rid, {})
            trk = s3.track(cls, prm)
            bank = bankroll_of(prm.get("Bankroll", ""))
            if trk == "A":
                bound = TRACK_A_BOUND
            elif trk == "B" and bank:
                bound = round(TRACK_B_FRACTION * bank, 2)
            else:
                bound = None
            worst = None if r["worst"] is None else r["worst"] / 1e6
            tot_rows += 1
            delta = None if (net is None or r["n"] == 0) else r["sum"] - round(net * 1e6)
            diff = None if delta is None else delta / 1e6
            ok = (delta is not None and abs(delta) <= TOL_MICRO and r["incomplete"] == 0 and r["bad"] == 0)
            if ok:
                tot_ok += 1
            else:
                bad_rows.append(f"{block} {bid}: sum {r['sum']/1e6:+.2f} vs Net {net:+.2f}, incomplete={r['incomplete']}, bad={r['bad']}")
            tail = "n/a" if bound is None else ("PASS" if (worst is not None and worst >= bound) else "FAIL")
            lines.append([f"{block.split('-')[0]}-{block.split('-')[1]}", f"{bid} {stem[:18]}", trk, net, r["sum"] / 1e6,
                          f"{diff:+.2f}" if diff is not None else "-", r["n"], r["incomplete"],
                          f"{worst:+.2f}" if worst is not None else "-",
                          f"{bound:+.2f}" if bound is not None else "-", tail])

    print("| Block | Config | Track | Net 0% | Sum windows | Diff | Win | Incompl | Worst window | Bound | Tail |")
    print("| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |")
    for row in lines:
        block, cfg, trk, net, sm, diff, n, inc, worst, bound, tail = row
        net_s = f"{net:+.2f}" if isinstance(net, float) else "-"
        sum_s = f"{sm:+.2f}" if isinstance(sm, float) else "-"
        print(f"| {block} | {cfg} | {trk} | {net_s} | {sum_s} | {diff} | {n} | {inc} | {worst} | {bound} | {tail} |")
    print(f"\nrows={tot_rows} sum_ok={tot_ok} void={len(bad_rows)}")
    for b in bad_rows:
        print("VOID: " + b)
    if bad_rows:
        sys.exit(1)


if __name__ == "__main__":
    main()
