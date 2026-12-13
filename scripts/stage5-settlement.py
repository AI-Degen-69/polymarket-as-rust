"""Settlement drag: one cell, one entry cutoff, the same 903 windows.

Compares two replay dirs of the same configuration. The only change is the
entry cutoff. It reports Net, settlement, fees and fills, then a day-level
bootstrap of the paired difference.

Usage:
    py -3 scripts/stage5-settlement.py \
        --a-dir logs/sweeps/stage-5/S5-B2-lat40 --a-match "_ep-0p8_bk-750_kf-0p3_ts-20000" \
        --b-dir logs/sweeps/stage-5-settlement180 --b-match "_ec-180_"
"""
import argparse, json, pathlib, random

ROOT = pathlib.Path(__file__).resolve().parents[1]
TAIL_BYTES = 1 << 19
REPS = 10000
SEED = 20261213


def window_end(path):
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
        p = json.loads(line).get("payload") or {}
    except json.JSONDecodeError:
        return None
    if p.get("complete") is not True:
        return None
    return {"slug": p.get("market_slug"), "net": int(p.get("net_pnl_micro") or 0),
            "settle": int(p.get("settlement_pnl_delta_micro") or 0),
            "fees": int(p.get("fees_paid_micro") or 0),
            "fills": int(p.get("fills_count") or 0),
            "residual": int(p.get("residual_q_up_micro") or 0) + int(p.get("residual_q_dn_micro") or 0),
            "flatten_try": int(p.get("flatten_attempts") or 0),
            "flatten_done": int(p.get("flattens_executed") or 0),
            "stranded": int(p.get("residual_stranded_shares_micro") or 0),
            "dust": int(p.get("residual_dust_shares_micro") or 0)}


def load(block, match):
    """{utc_date: {metric: micro}} plus {window_id: net} for the rows whose file name holds `match`."""
    days = {}
    wins = {}
    n = 0
    for cap in sorted(p for p in block.iterdir() if p.is_dir()):
        date = cap.name[:10]
        for f in sorted(cap.glob("*.jsonl")):
            if match not in f.stem:
                continue
            w = window_end(f)
            if w is None:
                continue
            n += 1
            wins[cap.name] = w["net"]
            d = days.setdefault(date, {"net": 0, "settle": 0, "fees": 0, "fills": 0})
            for k in ("net", "settle", "fees", "fills"):
                d[k] += w[k]
    return days, n, wins


def survey(block, match):
    tot = {k: 0 for k in ("net", "settle", "fees", "residual", "flatten_try",
                          "flatten_done", "stranded", "dust")}
    n = residual_n = 0
    settle_res = 0
    for cap in sorted(p for p in block.iterdir() if p.is_dir()):
        for f in sorted(cap.glob("*.jsonl")):
            if match not in f.stem:
                continue
            w = window_end(f)
            if w is None:
                continue
            n += 1
            for k in tot:
                tot[k] += w[k]
            if w["residual"] > 0:
                residual_n += 1
                settle_res += w["settle"]
    gross = tot["net"] + tot["fees"] - tot["settle"]
    print(f"windows={n}  residual_windows={residual_n}")
    print(f"Net `{tot['net'] / 1e6:+.2f}`  Settlement `{tot['settle'] / 1e6:+.2f}`  "
          f"Fees `{tot['fees'] / 1e6:+.2f}`  Gross `{gross / 1e6:+.2f}`")
    if gross > 0:
        print(f"Settlement share of gross: `{100 * -tot['settle'] / gross:.0f}%`")
    print(f"Settlement inside residual windows: `{settle_res / 1e6:+.2f}`  "
          f"outside: `{(tot['settle'] - settle_res) / 1e6:+.2f}`")
    print(f"Flatten attempts `{tot['flatten_try']}`, executed `{tot['flatten_done']}`, "
          f"stranded shares `{tot['stranded'] / 1e6:.1f}`, dust shares `{tot['dust'] / 1e6:.1f}`")


def q(vals, p):
    s = sorted(vals)
    return s[min(len(s) - 1, int(p * len(s)))]


def boot_diff(a, b, key, reps, seed):
    rng = random.Random(seed)
    n = len(a)
    out = []
    for _ in range(reps):
        idx = [rng.randrange(n) for _ in range(n)]
        out.append(sum(b[i][key] - a[i][key] for i in idx))
    return q(out, 0.025), q(out, 0.975)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--survey-block", default="")
    ap.add_argument("--match", default="")
    ap.add_argument("--a-dir")
    ap.add_argument("--a-match")
    ap.add_argument("--b-dir")
    ap.add_argument("--b-match")
    ap.add_argument("--reps", type=int, default=REPS)
    a = ap.parse_args()

    if a.survey_block:
        survey(pathlib.Path(a.survey_block), a.match)
        return
    if not all((a.a_dir, a.a_match, a.b_dir, a.b_match)):
        ap.error("pass --survey-block/--match, or all four A/B arguments")

    da, na, wa = load(pathlib.Path(a.a_dir), a.a_match)
    db, nb, wb = load(pathlib.Path(a.b_dir), a.b_match)
    if set(wa) != set(wb):
        only_a = len(set(wa) - set(wb))
        only_b = len(set(wb) - set(wa))
        raise SystemExit(f"window sets differ (baseline {na}, cutoff {nb}; "
                         f"only in A {only_a}, only in B {only_b}). A paired change needs the same windows.")
    dates = sorted(set(da) & set(db))
    if not dates:
        raise SystemExit("no shared days")
    print(f"days={len(dates)}  baseline_windows={na}  cutoff_windows={nb}  same_windows=yes")

    ta = {k: sum(da[d][k] for d in dates) for k in ("net", "settle", "fees", "fills")}
    tb = {k: sum(db[d][k] for d in dates) for k in ("net", "settle", "fees", "fills")}
    print(f"days with a nonzero settlement: baseline {sum(1 for v in da.values() if v['settle'])}, "
          f"cutoff {sum(1 for v in db.values() if v['settle'])}")
    print("\n| Metric | Baseline | Cutoff | Change |")
    print("| :--- | ---: | ---: | ---: |")
    for k, label in (("net", "Net"), ("settle", "Settlement"), ("fees", "Fees")):
        print(f"| {label} | `{ta[k] / 1e6:+.2f}` | `{tb[k] / 1e6:+.2f}` | `{(tb[k] - ta[k]) / 1e6:+.2f}` |")
    print(f"| Fills | `{ta['fills']}` | `{tb['fills']}` | `{tb['fills'] - ta['fills']:+d}` |")

    gross_a = ta["net"] + ta["fees"] - ta["settle"]
    gross_b = tb["net"] + tb["fees"] - tb["settle"]
    print(f"\nGross trade profit: baseline `{gross_a / 1e6:+.2f}`, cutoff `{gross_b / 1e6:+.2f}`.")
    if gross_a:
        print(f"Settlement as a share of gross, baseline: `{100 * -ta['settle'] / gross_a:.0f}%`.")
    if gross_b:
        print(f"Settlement as a share of gross, cutoff: `{100 * -tb['settle'] / gross_b:.0f}%`.")

    va = [da[d] for d in dates]
    vb = [db[d] for d in dates]
    for key in ("net", "settle"):
        lo, hi = boot_diff(va, vb, key, a.reps, SEED)
        print(f"Day-level CI95 of the change in {key}: `{lo / 1e6:+.2f}` to `{hi / 1e6:+.2f}`.")


if __name__ == "__main__":
    main()
