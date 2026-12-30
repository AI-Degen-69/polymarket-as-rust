#!/usr/bin/env python3
"""Recompute the recorded forward verdict from this bundle alone.

Reads windows_paired.csv and verdict.json, rebuilds the pre-registered figures,
and compares them with the recorded output. Needs only the Python standard
library. Exits non-zero on any mismatch.

Rewritten from scripts/forward_window_verdict.py. Keep the bootstrap identical:
same seed, same resample count, same percentile interpolation, same row order.

The CSV carries every row of the source table, the four gate exclusions included.
This script checks those exclusions and the row accounting, then recomputes the
figures from the rows that carry used_in_verdict=true.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED = 20261129
RESAMPLES = 10_000

# The four windows the gate dropped before this verdict run. Copied from
# analysis/replay_exclusions.json on 2026-12-02. Reasons keep the source text.
GATE_EXCLUSIONS = {
    ("02-12_06-00-58Z_1h25m18s_9w", "9"): "early_stop_58511ms",
    ("28-11_04-22-10Z_1h17m51s_15w", "10"): "health:Disconnected",
    ("28-11_07-23-00Z_1h17m1s_15w", "6"): "health:Disconnected,StaleTimeout",
    ("28-11_15-25-43Z_1h19m18s_15w", "3"): "health:Disconnected,StaleTimeout",
}


def percentile(sorted_xs: list[float], p: float) -> float:
    k = (len(sorted_xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(sorted_xs) - 1)
    return sorted_xs[lo] + (k - lo) * (sorted_xs[hi] - sorted_xs[lo])


def bootstrap_mean_ci(values: list[float]) -> tuple[float, float]:
    rng = random.Random(SEED)
    n = len(values)
    means = sorted(
        sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(RESAMPLES)
    )
    return percentile(means, 0.025), percentile(means, 0.975)


def day_bootstrap_ci(by_date: dict[str, list[float]]) -> tuple[float, float]:
    days = sorted(by_date)
    rng = random.Random(SEED + 1)
    means = []
    for _ in range(RESAMPLES):
        pool: list[float] = []
        for _ in range(len(days)):
            pool.extend(by_date[days[rng.randrange(len(days))]])
        means.append(sum(pool) / len(pool))
    means.sort()
    return percentile(means, 0.025), percentile(means, 0.975)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--campaign-dir", help="also re-check report hashes against this directory")
    args = parser.parse_args(argv)

    rows = list(csv.DictReader((HERE / "windows_paired.csv").open(encoding="utf-8")))
    recorded = json.loads((HERE / "verdict.json").read_text(encoding="utf-8"))
    used = [r for r in rows if r["used_in_verdict"] == "true"]
    gated = [r for r in rows if r["gate_exclusion"]]
    dropped_by_runner = [
        r for r in rows if r["used_in_verdict"] != "true" and not r["gate_exclusion"]
    ]

    deltas = [float(r["delta_usd"]) for r in used]
    scale = sum(float(r["baseline_notional_usd"]) for r in used) / len(used)
    returns = [d / scale * 100.0 for d in deltas]
    point = sum(returns) / len(returns)
    sd = (sum((x - point) ** 2 for x in returns) / len(returns)) ** 0.5

    # The runner keys dates as mm-dd. The CSV carries a full ISO date.
    by_date: dict[str, list[float]] = defaultdict(list)
    for row, value in zip(used, returns, strict=True):
        by_date[row["utc_date"][5:]].append(value)

    delta_mean = sum(deltas) / len(deltas)
    delta_sd = (sum((d - delta_mean) ** 2 for d in deltas) / len(deltas)) ** 0.5

    worst_base = min(float(r["base_realized_pnl_usd"]) for r in used)
    worst_cand = min(float(r["cand_realized_pnl_usd"]) for r in used)
    stranded_base = sum(float(r["base_stranded_shares"]) for r in used)
    stranded_cand = sum(float(r["cand_stranded_shares"]) for r in used)
    dust_base = sum(int(r["base_dust_ticks"]) for r in used)
    dust_cand = sum(int(r["cand_dust_ticks"]) for r in used)
    failed_flattens = sum(
        int(r["base_flatten_attempts"]) - int(r["base_flattens_executed"])
        + int(r["cand_flatten_attempts"]) - int(r["cand_flattens_executed"])
        for r in used
    )
    fees = sum(int(r["base_fees_micro"]) + int(r["cand_fees_micro"]) for r in used)
    guards = {g["name"]: g for g in recorded["guardrails"]}

    checks = [
        ("rows in file", len(rows),
         recorded["windows_used"] + recorded["windows_excluded"] + len(GATE_EXCLUSIONS)),
        ("windows used", len(used), recorded["windows_used"]),
        ("gate rows", len(gated), len(GATE_EXCLUSIONS)),
        ("gate exclusions",
         {(r["capture"], r["window_index"]): r["gate_exclusion"] for r in gated},
         GATE_EXCLUSIONS),
        ("runner excluded", len(dropped_by_runner), recorded["windows_excluded"]),
        ("distinct dates", len(by_date), recorded["distinct_dates"]),
        ("windows per date", dict(sorted((d, len(v)) for d, v in by_date.items())),
         recorded["windows_per_date"]),
        ("delta total", round(sum(deltas), 6), recorded["delta_usd_total"]),
        ("delta mean", round(delta_mean, 6), recorded["delta_usd_mean"]),
        ("delta sd", round(delta_sd, 6), recorded["delta_usd_sd"]),
        ("notional/window", round(scale, 4), recorded["notional_per_window_usd"]),
        ("return mean %", round(point, 4), recorded["return_pct_mean"]),
        ("return sd %", round(sd, 4), recorded["return_pct_sd"]),
        ("window CI95", [round(x, 4) for x in bootstrap_mean_ci(returns)],
         recorded["window_ci95_pct"]),
        ("day CI95", [round(x, 4) for x in day_bootstrap_ci(by_date)], recorded["day_ci95_pct"]),
        ("n for +/-1%", round((1.96 * sd / 1.0) ** 2), recorded["n_for_one_pct"]),
        ("guardrail tail", [round(worst_base, 6), round(worst_cand, 6)],
         guards["cand_tail_le_base"]["value"]),
        ("guardrail stranded", [stranded_base, stranded_cand],
         guards["cand_stranded_le_base"]["value"]),
        ("guardrail dust", [dust_base, dust_cand], guards["cand_dust_ticks_le_base"]["value"]),
        ("guardrail flattens", failed_flattens, guards["failed_flattens"]["value"]),
        ("guardrail fees", fees, guards["fees_micro"]["value"]),
    ]

    failures = 0
    for label, got, want in checks:
        ok = got == want
        failures += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'}  {label:20s} got={got} want={want}")

    if args.campaign_dir:
        campaign = Path(args.campaign_dir)
        mismatched = []
        for cap in csv.DictReader((HERE / "captures.csv").open(encoding="utf-8")):
            report = campaign / "reports" / f"{cap['capture']}.paired_verification.json"
            if not report.is_file():
                continue
            if hashlib.sha256(report.read_bytes()).hexdigest() != cap["report_sha256"]:
                mismatched.append(cap["capture"])
        failures += 0 if not mismatched else 1
        print(f"{'PASS' if not mismatched else 'FAIL'}  report hashes        mismatched={mismatched}")

    print(f"\nverdict={recorded['verdict']} reason={recorded['verdict_reason']}")
    print("RESULT:", "all checks passed" if not failures else f"{failures} check(s) failed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
