#!/usr/bin/env python3
"""Pre-registered verdict for the forward-testing window campaign.

Implements docs/forward-testing/forward-testing-400-window-decision-rule.md:

  0. Section 2 acceptance: capture integrity, paired verification, determinism,
     and per-window completeness.
  1. Window-level bootstrap of the mean paired return.
  2. Day-clustered bootstrap over UTC dates.
  3. Risk guardrails from the window rows.
  4. A four-way verdict: GO / CONDITIONAL / NO-GO / UNDETERMINED.

Read-only. Prints a report and writes JSON only when --json is given.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

# Defaults copied from the pre-registration. Change them only in the document.
GO_LOWER_PCT = 0.50
COND_LOWER_PCT = 0.25
COND_POINT_PCT = 0.25
MIN_WINDOWS = 400
MIN_DATES = 3
RESAMPLES = 10_000
SEED = 20261129


def mean(xs: list[float]) -> float:
    return sum(xs) / len(xs)


def percentile(sorted_xs: list[float], p: float) -> float:
    """Linear-interpolated percentile of a sorted sample."""
    k = (len(sorted_xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(sorted_xs) - 1)
    return sorted_xs[lo] + (k - lo) * (sorted_xs[hi] - sorted_xs[lo])


def bootstrap_mean_ci(values: list[float], resamples: int, seed: int) -> tuple[float, float]:
    """Resample windows independently."""
    rng = random.Random(seed)
    n = len(values)
    means = sorted(
        sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(resamples)
    )
    return percentile(means, 0.025), percentile(means, 0.975)


def day_bootstrap_ci(
    by_date: dict[str, list[float]], resamples: int, seed: int
) -> tuple[float, float] | None:
    """Resample whole UTC dates. Returns None below two dates."""
    days = sorted(by_date)
    if len(days) < 2:
        return None
    rng = random.Random(seed + 1)
    means = []
    for _ in range(resamples):
        pool: list[float] = []
        for _ in range(len(days)):
            pool.extend(by_date[days[rng.randrange(len(days))]])
        means.append(mean(pool))
    means.sort()
    return percentile(means, 0.025), percentile(means, 0.975)


def capture_date(capture: str) -> str:
    """UTC date from `28-11_04-22-10Z_...` or `2026-12-01_<slug>_1w`."""
    date_part = capture.split("_")[0]
    parts = date_part.split("-")
    if len(parts) == 3 and len(parts[0]) == 4:
        return f"{parts[1]}-{parts[2]}"
    day, month = parts[0], parts[1]
    return f"{month}-{day}"


def capture_rejections(campaign: Path) -> dict[str, list[str]]:
    """Section 2 acceptance per capture id. An empty list means accepted.

    Reads only the campaign metadata and paired verification reports. Every
    recorded capture appears in the result, accepted or not.
    """
    reasons: dict[str, list[str]] = defaultdict(list)
    captures: set[str] = set()

    for path in sorted((campaign / "metadata").glob("*.metadata.json")):
        meta = json.loads(path.read_text(encoding="utf-8"))
        cap = meta.get("capture_id") or path.name.removesuffix(".metadata.json")
        captures.add(cap)
        if meta.get("integrity_ok") is not True:
            reasons[cap].append("integrity_ok_false")

    for cap in sorted(captures):
        path = campaign / "reports" / f"{cap}.paired_verification.json"
        if not path.is_file():
            reasons[cap].append("no_paired_verification")
            continue
        report = json.loads(path.read_text(encoding="utf-8"))
        if report.get("all_passed") is not True:
            reasons[cap].append("all_passed_false")
        repeat = report.get("deterministic_baseline_repeat") or {}
        if not (repeat.get("executed") and repeat.get("identical")):
            reasons[cap].append("baseline_not_reproducible")

    return {cap: reasons[cap] for cap in sorted(captures)}


def capture_filter_drops(campaign: Path) -> dict:
    """Windows the capture filter dropped, counted by reason.

    The filter reads window completeness, CLOB readiness, ring overflow, and feed
    gaps only. It never reads fills or PnL, so a drop cannot select on outcome.
    Every recorded capture counts, so the operator sees each dropped window.
    """
    total = 0
    by_reason: dict[str, int] = defaultdict(int)
    captures: list[str] = []
    for path in sorted((campaign / "metadata").glob("*.metadata.json")):
        meta = json.loads(path.read_text(encoding="utf-8"))
        cap = meta.get("capture_id") or path.name.removesuffix(".metadata.json")
        drops = (meta.get("truncation") or {}).get("excluded_window_reasons")
        if drops is None:
            drops = meta.get("excluded_window_reasons") or {}
        if not drops:
            continue
        captures.append(cap)
        for reason in drops.values():
            total += 1
            by_reason[reason.split("=")[0].split("(")[0].strip()] += 1
    return {"total": total, "by_reason": dict(sorted(by_reason.items())), "captures": captures}


def baseline_notional(fills: list[dict]) -> dict[tuple[str, str], float]:
    """Baseline fill notional keyed by (capture, market_slug).

    Reads the `run` label written by exp_build_dataset.py. That script is the
    only place that sets fill order and arm, so no row position is used here.
    """
    notional: dict[tuple[str, str], float] = defaultdict(float)
    for fill in fills:
        if fill.get("run") != "baseline_run1":
            continue
        price = (fill.get("price_micro") or 0) / 1e6
        shares = (fill.get("filled_shares_micro") or 0) / 1e6
        notional[(fill["capture"], fill["market_slug"])] += price * shares
    return notional


def guardrails(windows: list[dict]) -> list[dict]:
    """Risk guardrails from section 3.3. Any failure blocks promotion."""
    fees = sum((r.get("base_fees_paid_micro") or 0) + (r.get("cand_fees_paid_micro") or 0) for r in windows)
    attempts = sum((r.get("base_flatten_attempts") or 0) + (r.get("cand_flatten_attempts") or 0) for r in windows)
    failed = sum(
        (r.get("base_flatten_attempts") or 0) - (r.get("base_flattens_executed") or 0)
        + (r.get("cand_flatten_attempts") or 0) - (r.get("cand_flattens_executed") or 0)
        for r in windows
    )
    stranded_base = sum(r.get("base_residual_stranded_shares_micro") or 0 for r in windows)
    stranded_cand = sum(r.get("cand_residual_stranded_shares_micro") or 0 for r in windows)
    dust_base = sum(r.get("base_residual_dust_ticks") or 0 for r in windows)
    dust_cand = sum(r.get("cand_residual_dust_ticks") or 0 for r in windows)
    worst_base = min((r.get("base_realized_pnl_micro") or 0) / 1e6 for r in windows)
    worst_cand = min((r.get("cand_realized_pnl_micro") or 0) / 1e6 for r in windows)

    return [
        {"name": "cand_tail_le_base", "value": [round(worst_base, 6), round(worst_cand, 6)],
         "limit": "cand >= base", "ok": worst_cand >= worst_base - 1e-9},
        {"name": "failed_flattens", "value": failed, "limit": "0", "ok": failed <= 0},
        {"name": "flatten_attempts", "value": attempts, "limit": "reported", "ok": True},
        {"name": "cand_stranded_le_base", "value": [stranded_base / 1e6, stranded_cand / 1e6],
         "limit": "cand <= base", "ok": stranded_cand <= stranded_base},
        {"name": "cand_dust_ticks_le_base", "value": [dust_base, dust_cand],
         "limit": "cand <= base", "ok": dust_cand <= dust_base},
        {"name": "fees_micro", "value": fees, "limit": "0", "ok": fees == 0},
    ]


def classify(lo: float, hi: float, point: float) -> str:
    """Section 5 thresholds, applied to one confidence interval."""
    if lo >= GO_LOWER_PCT:
        return "GO"
    if lo > 0 and point >= COND_POINT_PCT:
        return "CONDITIONAL"
    if hi < 0:
        return "NO-GO"
    return "UNDETERMINED"


def accept_rows(
    windows: list[dict], rejections: dict[str, list[str]] | None
) -> tuple[list[dict], dict[str, int]]:
    """Split rows into accepted and rejected, counting each rejection reason.

    A row is rejected when either run is incomplete, when its capture fails any
    section 2 condition, or when its capture is unknown to the campaign. The
    counts are per reason, so one row can raise more than one reason.
    """
    accepted: list[dict] = []
    rejected: dict[str, int] = defaultdict(int)
    for row in windows:
        reasons = []
        if not (row.get("base_complete") and row.get("cand_complete")):
            reasons.append("incomplete_window")
        if rejections is not None:
            capture = row["capture"]
            if capture not in rejections:
                reasons.append("capture_unknown")
            else:
                reasons.extend(rejections[capture])
        if reasons:
            for reason in reasons:
                rejected[reason] += 1
        else:
            accepted.append(row)
    return accepted, dict(rejected)


def build_report(
    windows: list[dict],
    notional: dict[tuple[str, str], float] | None,
    notional_per_window: float | None,
    rejections: dict[str, list[str]] | None = None,
    capture_drops: dict | None = None,
) -> dict:
    usable, excluded_by_reason = accept_rows(windows, rejections)
    deltas = [((r.get("paired_realized_diff_micro") or 0) / 1e6) for r in usable]
    used_captures = sorted({r["capture"] for r in usable})

    report: dict = {
        "windows_used": len(usable),
        "windows_excluded": len(windows) - len(usable),
        "windows_excluded_by_reason": excluded_by_reason,
        "captures_used": len(used_captures),
        "captures_rejected": [
            {
                "capture": cap,
                "windows": sum(1 for r in windows if r["capture"] == cap),
                "reasons": reasons,
            }
            for cap, reasons in sorted((rejections or {}).items())
            if reasons
        ],
    }

    if capture_drops and capture_drops.get("total"):
        report["capture_filter_drops"] = capture_drops

    if not usable:
        report["verdict"] = "UNDETERMINED"
        report["verdict_reason"] = "no usable windows after the section 2 filter"
        return report

    total_notional = 0.0
    if notional is not None:
        total_notional = sum(notional.get((r["capture"], r["market_slug"]), 0.0) for r in usable)
    scale = notional_per_window or (total_notional / len(usable) if total_notional else 0.0)

    report.update({
        "delta_usd_total": round(sum(deltas), 6),
        "delta_usd_mean": round(mean(deltas), 6),
        "delta_usd_sd": round((sum((d - mean(deltas)) ** 2 for d in deltas) / len(deltas)) ** 0.5, 6),
        "baseline_notional_usd_total": round(total_notional, 4),
        "notional_per_window_usd": round(scale, 4),
    })

    if scale <= 0:
        report["verdict"] = "UNDETERMINED"
        report["verdict_reason"] = (
            "no notional scale: pass --fills or --notional-per-window to express returns in percent"
        )
        return report

    returns = [d / scale * 100.0 for d in deltas]
    point = mean(returns)
    sd = (sum((x - point) ** 2 for x in returns) / len(returns)) ** 0.5
    by_date: dict[str, list[float]] = defaultdict(list)
    for row, value in zip(usable, returns):
        by_date[capture_date(row["capture"])].append(value)

    win_lo, win_hi = bootstrap_mean_ci(returns, RESAMPLES, SEED)
    day_ci = day_bootstrap_ci(by_date, RESAMPLES, SEED)

    report.update({
        "return_pct_mean": round(point, 4),
        "return_pct_sd": round(sd, 4),
        "coef_variation": round(sd / point, 3) if point else None,
        "notional_weighted_return_pct": round(sum(deltas) / total_notional * 100.0, 4) if total_notional else None,
        "window_ci95_pct": [round(win_lo, 4), round(win_hi, 4)],
        "day_ci95_pct": [round(x, 4) for x in day_ci] if day_ci else None,
        "distinct_dates": len(by_date),
        "windows_per_date": {d: len(v) for d, v in sorted(by_date.items())},
        "hald_width_sqrt_n": round(1.96 * sd, 4),
        "n_for_one_pct": round((1.96 * sd / 1.0) ** 2),
    })

    guards = guardrails(usable)
    report["guardrails"] = guards

    if any(not g["ok"] for g in guards):
        report["verdict"] = "NO-GO"
        report["verdict_reason"] = "guardrail breach: " + ", ".join(
            g["name"] for g in guards if not g["ok"]
        )
        return report

    if len(usable) < MIN_WINDOWS:
        report["verdict"] = "UNDETERMINED"
        report["verdict_reason"] = f"only {len(usable)} usable windows, {MIN_WINDOWS} required"
        return report

    if len(by_date) < MIN_DATES:
        report["verdict"] = "UNDETERMINED"
        report["verdict_reason"] = f"only {len(by_date)} distinct UTC dates, {MIN_DATES} required"
        return report

    window_verdict = classify(win_lo, win_hi, point)
    day_verdict = classify(day_ci[0], day_ci[1], point)
    report["window_level_verdict"] = window_verdict
    report["day_level_verdict"] = day_verdict

    if window_verdict != day_verdict:
        report["verdict"] = "UNDETERMINED"
        report["verdict_reason"] = (
            f"intervals disagree: window-level {window_verdict}, day-clustered {day_verdict}"
        )
        return report

    report["verdict"] = day_verdict
    report["verdict_reason"] = "day-clustered interval is binding"
    return report


def print_report(report: dict) -> None:
    def row(label: str, value: object) -> None:
        print(f"{label:<34} {value}")

    print("=" * 62)
    print("FORWARD WINDOW VERDICT - pre-registered rule")
    print("=" * 62)
    row("windows used", report["windows_used"])
    row("windows excluded", report["windows_excluded"])
    for reason, count in sorted(report.get("windows_excluded_by_reason", {}).items()):
        row(f"  {reason}", count)
    row("captures used", report.get("captures_used", "-"))
    rejected = report.get("captures_rejected", [])
    row("captures rejected", len(rejected))
    for item in rejected:
        print(f"  {item['capture']:<44} windows={item['windows']:<4} {', '.join(item['reasons'])}")
    drops = report.get("capture_filter_drops") or {}
    if drops.get("total"):
        row("capture filter drops", drops["total"])
        for reason, count in sorted((drops.get("by_reason") or {}).items()):
            row(f"  {reason}", count)
    row("distinct UTC dates", report.get("distinct_dates", "-"))
    if "delta_usd_total" in report:
        row("delta USD total", report["delta_usd_total"])
        row("delta USD per window", report["delta_usd_mean"])
        row("delta USD sd", report["delta_usd_sd"])
        row("notional per window USD", report["notional_per_window_usd"])
    if "return_pct_mean" in report:
        row("return % per window", report["return_pct_mean"])
        row("return % sd", report["return_pct_sd"])
        row("notional-weighted return %", report["notional_weighted_return_pct"])
        row("window CI95 %", report["window_ci95_pct"])
        row("day CI95 %", report["day_ci95_pct"])
        row("n for +/-1%", report["n_for_one_pct"])
    if "guardrails" in report:
        print("-" * 62)
        for g in report["guardrails"]:
            print(f"{g['name']:<34} {g['value']!s:<22} {g['limit']:<12} {'PASS' if g['ok'] else 'FAIL'}")
    print("-" * 62)
    row("VERDICT", report["verdict"])
    row("reason", report["verdict_reason"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--windows", required=True, help="windows_paired.json")
    parser.add_argument("--campaign-dir", required=True,
                        help="campaign directory holding metadata/ and reports/")
    parser.add_argument("--fills", help="fills.json, required for baseline notional")
    parser.add_argument("--notional-per-window", type=float,
                        help="override the notional scale in USD per window")
    parser.add_argument("--json", help="write the report to this path")
    args = parser.parse_args(argv)

    campaign = Path(args.campaign_dir)
    if not (campaign / "metadata").is_dir() or not (campaign / "reports").is_dir():
        print(f"error: {campaign} has no metadata/ and reports/ directories", file=sys.stderr)
        return 2

    windows = json.loads(Path(args.windows).read_text(encoding="utf-8"))
    if not isinstance(windows, list) or not windows:
        print("error: windows file must be a non-empty JSON list", file=sys.stderr)
        return 2

    notional = None
    if args.fills:
        fills = json.loads(Path(args.fills).read_text(encoding="utf-8"))
        missing = sum(1 for fill in fills if not fill.get("run"))
        if missing:
            print(
                f"error: {missing} of {len(fills)} fills in {args.fills} carry no run label. "
                "Rebuild with scripts/exp_build_dataset.py.",
                file=sys.stderr,
            )
            return 2
        notional = baseline_notional(fills)

    rejections = capture_rejections(campaign)
    drops = capture_filter_drops(campaign)
    report = build_report(windows, notional, args.notional_per_window, rejections, drops)
    print_report(report)
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
