#!/usr/bin/env python3
"""Descriptive deep dive for a paired forward campaign. Read-only on inputs.

Answers one question: what happens inside the windows? It does not classify a
verdict. When --verdict is given, the recorded verdict is quoted verbatim.

Every figure is recomputed from windows_paired.json and fills.json. The output
is one JSON document, and optionally one single-file HTML report.

Nothing is written next to the inputs. Output goes only to --out and --html.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

SEED = 20261129
RESAMPLES = 10_000
DATE_RESAMPLES = 2_000
TOP_N = 5

OBS = "observed"
DRV = "derived"
INT = "interpretation"


# ---------------------------------------------------------------- basic stats


def mean(xs: list[float]) -> float:
    return sum(xs) / len(xs)


def sd(xs: list[float]) -> float:
    """Population standard deviation of a full sample."""
    if len(xs) < 2:
        return 0.0
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / len(xs))


def percentile(sorted_xs: list[float], p: float) -> float:
    k = (len(sorted_xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(sorted_xs) - 1)
    return sorted_xs[lo] + (k - lo) * (sorted_xs[hi] - sorted_xs[lo])


def bootstrap(values: list[float], resamples: int, seed: int) -> dict:
    """Window bootstrap of the mean. Same scheme as the verdict runner."""
    rng = random.Random(seed)
    n = len(values)
    means = sorted(
        sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(resamples)
    )
    return {
        "ci95": [percentile(means, 0.025), percentile(means, 0.975)],
        "prob_positive_pct": 100.0 * sum(1 for m in means if m > 0) / len(means),
    }


def clustered_bootstrap(groups: dict[str, list[float]], resamples: int, seed: int) -> list[float]:
    """Resample whole clusters. One cluster returns an empty list."""
    keys = sorted(groups)
    if len(keys) < 2:
        return []
    rng = random.Random(seed)
    means = []
    for _ in range(resamples):
        pool: list[float] = []
        for _ in range(len(keys)):
            pool.extend(groups[keys[rng.randrange(len(keys))]])
        means.append(mean(pool))
    means.sort()
    return [percentile(means, 0.025), percentile(means, 0.975)]


def capture_parts(capture: str) -> tuple[int, int, int, int, int, int]:
    """Sort key from `01-12_01-04-08Z_1h53s_12w` or `2026-12-01_<slug>_1w`."""
    parts = capture.split("_")
    date_parts = parts[0].split("-")
    if len(date_parts) == 3 and len(date_parts[0]) == 4:
        year, month, day = int(date_parts[0]), int(date_parts[1]), int(date_parts[2])
        try:
            start = datetime.fromtimestamp(int(parts[1].rsplit("-", 1)[-1]), tz=timezone.utc)
        except (IndexError, ValueError, OverflowError, OSError):
            return year, month, day, 0, 0, 0
        return start.year, start.month, start.day, start.hour, start.minute, start.second
    day_month, clock = parts[:2]
    day, month = (int(x) for x in day_month.split("-"))
    hh, mm, ss = (int(x) for x in clock.rstrip("Z").split("-"))
    return 0, month, day, hh, mm, ss


def capture_date(capture: str) -> str:
    """UTC date from `28-11_04-22-10Z_...` or `2026-12-01_<slug>_1w`."""
    date_part = capture.split("_")[0]
    parts = date_part.split("-")
    if len(parts) == 3 and len(parts[0]) == 4:
        return f"{parts[1]}-{parts[2]}"
    day, month = parts[0], parts[1]
    return f"{month}-{day}"


def gini(xs: list[float]) -> float:
    """Gini coefficient of non-negative values."""
    if not xs or sum(xs) == 0:
        return 0.0
    s = sorted(xs)
    n = len(s)
    cum = sum((i + 1) * x for i, x in enumerate(s))
    return (2 * cum) / (n * sum(s)) - (n + 1) / n


def max_drawdown(cumulative: list[float]) -> tuple[float, int, int]:
    """Deepest peak-to-trough fall, plus the window count it lasted."""
    peak = 0.0
    peak_at = 0
    worst = 0.0
    worst_from = 0
    worst_to = 0
    for i, value in enumerate(cumulative):
        if value > peak:
            peak, peak_at = value, i
        if value - peak < worst:
            worst, worst_from, worst_to = value - peak, peak_at, i
    return worst, worst_from, worst_to


def binomial_two_sided(wins: int, losses: int) -> float | None:
    n = wins + losses
    if n == 0:
        return None
    tail = min(wins, losses)
    p = sum(math.comb(n, k) for k in range(tail + 1)) / 2**n
    return min(1.0, 2 * p)


# ---------------------------------------------------------------- data load


def load_windows(path: Path) -> list[dict]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows:
        raise SystemExit(f"error: {path} must hold a non-empty JSON list")
    return rows


def baseline_notional(fills: list[dict]) -> dict[tuple[str, str], float]:
    """Baseline fill notional per (capture, market). Fills carry a run label."""
    out: dict[tuple[str, str], float] = defaultdict(float)
    for fill in fills:
        if fill.get("run") != "baseline_run1":
            continue
        price = (fill.get("price_micro") or 0) / 1e6
        shares = (fill.get("filled_shares_micro") or 0) / 1e6
        out[(fill["capture"], fill["market_slug"])] += price * shares
    return out


# ---------------------------------------------------------------- blocks


def block_sample(rows: list[dict], usable: list[dict]) -> dict:
    dates = Counter(capture_date(r["capture"]) for r in usable)
    ties = sum(1 for r in usable if (r.get("paired_realized_diff_micro") or 0) == 0)
    zero_fills = sum(
        1 for r in usable if (r.get("base_fills_count") or 0) == 0 and (r.get("cand_fills_count") or 0) == 0
    )
    same_fills = sum(1 for r in usable if (r.get("paired_fills_diff") or 0) == 0)
    return {
        "rows_read": len(rows),
        "windows_used": len(usable),
        "windows_excluded": len(rows) - len(usable),
        "windows_excluded_by_reason": {"incomplete_window": len(rows) - len(usable)}
        if len(rows) != len(usable)
        else {},
        "captures": len({r["capture"] for r in usable}),
        "dates": sorted(dates, key=lambda d: (int(d[:2]), int(d[3:]))),
        "windows_per_date": {d: dates[d] for d in sorted(dates, key=lambda d: (int(d[:2]), int(d[3:])))},
        "ties": ties,
        "tie_share_pct": 100.0 * ties / len(usable),
        "informative": len(usable) - ties,
        "positive": sum(1 for r in usable if (r.get("paired_realized_diff_micro") or 0) > 0),
        "negative": sum(1 for r in usable if (r.get("paired_realized_diff_micro") or 0) < 0),
        "zero_fill_windows": zero_fills,
        "identical_fill_count_windows": same_fills,
    }


def block_effect(deltas: list[float], returns: list[float], scale: float, by_date: dict[str, list[float]]) -> dict:
    point = mean(returns)
    sigma = sd(returns)
    window = bootstrap(returns, RESAMPLES, SEED)
    day = clustered_bootstrap(by_date, RESAMPLES, SEED + 1)
    return {
        "delta_usd_total": mean(deltas) * len(deltas),
        "delta_usd_mean": mean(deltas),
        "delta_usd_sd": sd(deltas),
        "delta_usd_se": sd(deltas) / math.sqrt(len(deltas)),
        "notional_per_window_usd": scale,
        "baseline_notional_usd_total": scale * len(deltas),
        "return_pct_mean": point,
        "return_pct_sd": sigma,
        "return_pct_se": sigma / math.sqrt(len(returns)),
        "t_descriptive": point / (sigma / math.sqrt(len(returns))) if sigma else None,
        "window_ci95_pct": window["ci95"],
        "day_ci95_pct": day or None,
        "prob_positive_pct": window["prob_positive_pct"],
        "n_for_one_pct": (1.96 * sigma / 1.0) ** 2,
    }


def block_concentration(entries: list[dict], deltas: list[float], scale: float) -> dict:
    total = sum(deltas)
    ranked = sorted(entries, key=lambda e: abs(e["delta_usd"]), reverse=True)
    abs_total = sum(abs(d) for d in deltas)

    def without(k: int) -> dict:
        kept = [e["delta_usd"] for e in ranked[k:]]
        return {
            "windows": len(kept),
            "total_usd": sum(kept),
            "per_window_usd": mean(kept) if kept else None,
            "return_pct": 100.0 * mean(kept) / scale if kept and scale else None,
        }

    running = 0.0
    windows_for_80 = 0
    for e in ranked:
        running += abs(e["delta_usd"])
        windows_for_80 += 1
        if abs_total and running / abs_total >= 0.8:
            break

    top = [
        {
            "market_slug": e["market_slug"],
            "capture": e["capture"],
            "date": e["date"],
            "delta_usd": e["delta_usd"],
            "share_of_abs_pct": 100.0 * abs(e["delta_usd"]) / abs_total if abs_total else None,
        }
        for e in ranked[:TOP_N]
    ]
    return {
        "total_usd": total,
        "top": top,
        "top_abs_share_pct": 100.0 * sum(abs(e["delta_usd"]) for e in ranked[:TOP_N]) / abs_total
        if abs_total
        else None,
        "without_largest": without(1),
        "without_top_two": without(2),
        "without_top_five": without(TOP_N),
        "windows_for_80pct_of_abs": windows_for_80,
        "gini_abs": gini([abs(d) for d in deltas]),
        "largest_abs_delta_usd": ranked[0]["delta_usd"] if ranked else None,
        "largest_gain_usd": max(deltas) if deltas else None,
        "largest_loss_usd": min(deltas) if deltas else None,
        "largest_gain_share_of_total_pct": 100.0 * max(deltas) / total if total and deltas else None,
    }


def block_ratios(deltas: list[float], notional_total: float, order: list[float]) -> dict:
    gains = [d for d in deltas if d > 0]
    losses = [d for d in deltas if d < 0]
    gross_gain = sum(gains)
    gross_loss = -sum(losses)
    downside = math.sqrt(sum(min(d, 0.0) ** 2 for d in deltas) / len(deltas))
    point = mean(deltas)
    sigma = sd(deltas)
    worst, from_i, to_i = max_drawdown(order)
    return {
        "profit_factor": gross_gain / gross_loss if gross_loss else None,
        "gross_gain_usd": gross_gain,
        "gross_loss_usd": gross_loss,
        "hit_rate_all_pct": 100.0 * len(gains) / len(deltas),
        "hit_rate_informative_pct": 100.0 * len(gains) / (len(gains) + len(losses)) if gains or losses else None,
        "avg_win_usd": mean(gains) if gains else None,
        "avg_loss_usd": mean(losses) if losses else None,
        "payoff_ratio": (mean(gains) / -mean(losses)) if gains and losses else None,
        "expectancy_usd": point,
        "per_window_information_ratio": point / sigma if sigma else None,
        "downside_sd_usd": downside,
        "sortino_per_window": point / downside if downside else None,
        "max_drawdown_usd": worst,
        "max_drawdown_from_window": from_i,
        "max_drawdown_to_window": to_i,
        "return_on_notional_pct": 100.0 * sum(deltas) / notional_total if notional_total else None,
    }


def block_mechanism(usable: list[dict], fills: list[dict]) -> dict:
    base_fills = sum(r.get("base_fills_count") or 0 for r in usable)
    cand_fills = sum(r.get("cand_fills_count") or 0 for r in usable)
    evals = sum(r.get("cand_entry_gate_evals") or 0 for r in usable)
    act = sum(r.get("cand_entry_gate_activations") or 0 for r in usable)
    sup = sum(r.get("cand_entry_gate_suppressions") or 0 for r in usable)
    can = sum(r.get("cand_entry_gate_cancels") or 0 for r in usable)
    with_cancel = [r for r in usable if (r.get("cand_entry_gate_cancels") or 0) > 0]
    without_cancel = [r for r in usable if (r.get("cand_entry_gate_cancels") or 0) == 0]
    partial = Counter()
    price = defaultdict(list)
    for fill in fills:
        run = fill.get("run")
        if run not in ("baseline_run1", "candidate_run1"):
            continue
        if fill.get("is_partial_fill"):
            partial[run] += 1
        price[run].append((fill.get("price_micro") or 0) / 1e6)
    return {
        "fills": {
            "baseline_total": base_fills,
            "candidate_total": cand_fills,
            "baseline_per_window": base_fills / len(usable),
            "candidate_per_window": cand_fills / len(usable),
            "diff_mean_per_window": (cand_fills - base_fills) / len(usable),
            "windows_diff_positive": sum(1 for r in usable if (r.get("paired_fills_diff") or 0) > 0),
            "windows_diff_negative": sum(1 for r in usable if (r.get("paired_fills_diff") or 0) < 0),
            "windows_diff_zero": sum(1 for r in usable if (r.get("paired_fills_diff") or 0) == 0),
            "partial_share_baseline_pct": 100.0 * partial["baseline_run1"] / len(price["baseline_run1"])
            if price["baseline_run1"]
            else None,
            "partial_share_candidate_pct": 100.0 * partial["candidate_run1"] / len(price["candidate_run1"])
            if price["candidate_run1"]
            else None,
            "mean_price_baseline": mean(price["baseline_run1"]) if price["baseline_run1"] else None,
            "mean_price_candidate": mean(price["candidate_run1"]) if price["candidate_run1"] else None,
        },
        "merges": {
            "baseline_total": sum(r.get("base_merges_count") or 0 for r in usable),
            "candidate_total": sum(r.get("cand_merges_count") or 0 for r in usable),
            "pairs_baseline": sum(r.get("base_total_pairs_merged_micro") or 0 for r in usable) / 1e6,
            "pairs_candidate": sum(r.get("cand_total_pairs_merged_micro") or 0 for r in usable) / 1e6,
        },
        "gate": {
            "evaluations": evals,
            "activations": act,
            "suppressions": sup,
            "cancels": can,
            "activation_rate_pct": 100.0 * act / evals if evals else None,
            "suppression_rate_pct": 100.0 * sup / evals if evals else None,
            "cancel_per_activation_pct": 100.0 * can / act if act else None,
            "windows_with_cancel": len(with_cancel),
            "mean_delta_with_cancel_usd": mean(
                [(r.get("paired_realized_diff_micro") or 0) / 1e6 for r in with_cancel]
            )
            if with_cancel
            else None,
            "mean_delta_without_cancel_usd": mean(
                [(r.get("paired_realized_diff_micro") or 0) / 1e6 for r in without_cancel]
            )
            if without_cancel
            else None,
        },
    }


def block_levels(usable: list[dict]) -> dict:
    def total(key: str) -> float:
        return sum((r.get(key) or 0) for r in usable) / 1e6

    base_pnl = [(r.get("base_realized_pnl_micro") or 0) / 1e6 for r in usable]
    cand_pnl = [(r.get("cand_realized_pnl_micro") or 0) / 1e6 for r in usable]
    return {
        "baseline_realized_usd_total": sum(base_pnl),
        "candidate_realized_usd_total": sum(cand_pnl),
        "baseline_realized_usd_mean": mean(base_pnl),
        "candidate_realized_usd_mean": mean(cand_pnl),
        "baseline_net_usd_total": total("base_net_pnl_micro"),
        "candidate_net_usd_total": total("cand_net_pnl_micro"),
        "settlement_diff_usd_total": total("paired_settlement_diff_micro"),
        "baseline_rebate_usd_total": total("base_estimated_rebate_micro"),
        "candidate_rebate_usd_total": total("cand_estimated_rebate_micro"),
        "rebate_diff_usd_total": (total("cand_estimated_rebate_micro") - total("base_estimated_rebate_micro")),
        "fees_usd_total": total("base_fees_paid_micro") + total("cand_fees_paid_micro"),
        "baseline_worst_window_usd": min(base_pnl),
        "candidate_worst_window_usd": min(cand_pnl),
        "baseline_best_window_usd": max(base_pnl),
        "candidate_best_window_usd": max(cand_pnl),
        "baseline_win_rate_pct": 100.0 * sum(1 for p in base_pnl if p > 0) / len(base_pnl),
        "candidate_win_rate_pct": 100.0 * sum(1 for p in cand_pnl if p > 0) / len(cand_pnl),
        "baseline_stranded_shares": total("base_residual_stranded_shares_micro"),
        "candidate_stranded_shares": total("cand_residual_stranded_shares_micro"),
        "baseline_dust_ticks": sum(r.get("base_residual_dust_ticks") or 0 for r in usable),
        "candidate_dust_ticks": sum(r.get("cand_residual_dust_ticks") or 0 for r in usable),
        "baseline_flatten_attempts": sum(r.get("base_flatten_attempts") or 0 for r in usable),
        "candidate_flatten_attempts": sum(r.get("cand_flatten_attempts") or 0 for r in usable),
    }


def block_segments(entries: list[dict], scale: float) -> dict:
    def summarize(rows: list[dict]) -> dict:
        ds = [r["delta_usd"] for r in rows]
        return {
            "windows": len(rows),
            "delta_usd_total": sum(ds),
            "delta_usd_mean": mean(ds) if ds else None,
            "return_pct_mean": 100.0 * mean(ds) / scale if ds and scale else None,
            "positive": sum(1 for d in ds if d > 0),
            "negative": sum(1 for d in ds if d < 0),
            "ties": sum(1 for d in ds if d == 0),
        }

    by_date: dict[str, list[dict]] = defaultdict(list)
    by_outcome: dict[str, list[dict]] = defaultdict(list)
    by_bucket: dict[str, list[dict]] = defaultdict(list)
    for e in entries:
        by_date[e["date"]].append(e)
        by_outcome[e["outcome"]].append(e)
        fills = e["base_fills"]
        bucket = "0" if fills == 0 else "1" if fills == 1 else "2" if fills == 2 else "3+"
        by_bucket[bucket].append(e)

    notionals = sorted(entries, key=lambda e: e["notional_usd"])
    quartiles: list[list[dict]] = [[], [], [], []]
    for i, e in enumerate(notionals):
        quartiles[min(3, i * 4 // len(notionals))].append(e)
    return {
        "by_date": {d: summarize(by_date[d]) for d in sorted(by_date, key=lambda d: (int(d[:2]), int(d[3:])))},
        "by_outcome": {o: summarize(by_outcome[o]) for o in sorted(by_outcome)},
        "by_base_fills": {b: summarize(by_bucket[b]) for b in sorted(by_bucket)},
        "by_notional_quartile": [
            {
                "quartile": f"Q{i + 1}",
                "notional_low_usd": min((e["notional_usd"] for e in q), default=None),
                "notional_high_usd": max((e["notional_usd"] for e in q), default=None),
                **summarize(q),
            }
            for i, q in enumerate(quartiles)
            if q
        ],
    }


def block_robustness(entries: list[dict], deltas: list[float], returns: list[float], scale: float) -> dict:
    positives = sum(1 for d in deltas if d > 0)
    negatives = sum(1 for d in deltas if d < 0)
    by_date: dict[str, list[dict]] = defaultdict(list)
    by_capture: dict[str, list[float]] = defaultdict(list)
    for e in entries:
        by_date[e["date"]].append(e)
        by_capture[e["capture"]].append(e["delta_usd"])

    loo = []
    full = mean(returns)
    for date in sorted(by_date, key=lambda d: (int(d[:2]), int(d[3:]))):
        kept = [e for e in entries if e["date"] != date]
        kept_returns = [e["delta_usd"] / scale * 100.0 for e in kept]
        loo.append(
            {
                "date": date,
                "windows_removed": len(by_date[date]),
                "windows": len(kept),
                "delta_usd_total": sum(e["delta_usd"] for e in kept),
                "return_pct_mean": mean(kept_returns),
                "change_vs_full_pct": mean(kept_returns) - full,
                "sign_holds": mean(kept_returns) > 0,
            }
        )

    ranked = sorted((abs(d) for d in deltas), reverse=True)
    cuts = []
    for k in (1, 2, 5, max(1, len(deltas) // 100)):
        kept = deltas[:]
        for _ in range(k):
            kept.remove(max(kept, key=abs))
        cuts.append(
            {
                "removed": k,
                "windows": len(kept),
                "return_pct_mean": 100.0 * mean(kept) / scale,
                "per_window_usd": mean(kept),
            }
        )

    capture_means = {c: [d / scale * 100.0 for d in ds] for c, ds in by_capture.items()}
    capture_ci = clustered_bootstrap(capture_means, RESAMPLES, SEED + 2)
    nonzero = [d for d in deltas if d != 0]
    trimmed = sorted(deltas)[max(0, len(deltas) // 200) : len(deltas) - max(0, len(deltas) // 200)]
    return {
        "sign_test": {
            "positive": positives,
            "negative": negatives,
            "ties_excluded": len(deltas) - positives - negatives,
            "p_two_sided": binomial_two_sided(positives, negatives),
        },
        "capture_cluster_ci95_pct": capture_ci or None,
        "capture_clusters": len(by_capture),
        "leave_one_date_out": loo,
        "top_k_removal": cuts,
        "nonzero_mean_return_pct": 100.0 * mean(nonzero) / scale if nonzero else None,
        "nonzero_windows": len(nonzero),
        "trimmed_top_bottom_0_5pct_mean_return_pct": 100.0 * mean(trimmed) / scale,
        "top_abs_delta_usd": ranked[0] if ranked else None,
    }


# ---------------------------------------------------------------- figures


def fig_cumulative(ordered: list[dict]) -> list[dict]:
    series: list[dict] = []
    running = 0.0
    for i, e in enumerate(ordered):
        running += e["delta_usd"]
        if not series or series[-1]["date"] != e["date"]:
            series.append({"date": e["date"], "points": []})
        series[-1]["points"].append({"x": i, "y": running})
    return series


def fig_histogram(deltas: list[float]) -> dict:
    nonzero = [d for d in deltas if d != 0]
    if not nonzero:
        return {"bins": [], "ties": len(deltas), "bin_width_usd": 0.0}
    span = max(abs(min(nonzero)), abs(max(nonzero)))
    bins = 24
    width = 2 * span / bins
    counts = [0] * bins
    for d in nonzero:
        idx = min(bins - 1, max(0, int((d + span) / width)))
        counts[idx] += 1
    return {
        "bins": [
            {"lo": -span + i * width, "hi": -span + (i + 1) * width, "count": counts[i]}
            for i in range(bins)
        ],
        "ties": len(deltas) - len(nonzero),
        "bin_width_usd": width,
    }


def fig_by_date(entries: list[dict], scale: float) -> list[dict]:
    groups: dict[str, list[float]] = defaultdict(list)
    for e in entries:
        groups[e["date"]].append(e["delta_usd"] / scale * 100.0)
    out = []
    for date in sorted(groups, key=lambda d: (int(d[:2]), int(d[3:]))):
        values = groups[date]
        if len(values) >= 3:
            rng = random.Random(SEED + 7)
            means = sorted(
                sum(values[rng.randrange(len(values))] for _ in range(len(values))) / len(values)
                for _ in range(DATE_RESAMPLES)
            )
            lo, hi = percentile(means, 0.025), percentile(means, 0.975)
        else:
            lo = hi = mean(values)
        out.append(
            {"date": date, "windows": len(values), "mean_return_pct": mean(values), "ci_low_pct": lo, "ci_high_pct": hi}
        )
    return out


def fig_levels(entries: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for e in entries:
        groups[e["date"]].append(e)
    return [
        {
            "date": date,
            "base_mean_usd": mean([e["base_pnl"] for e in groups[date]]),
            "cand_mean_usd": mean([e["cand_pnl"] for e in groups[date]]),
            "windows": len(groups[date]),
        }
        for date in sorted(groups, key=lambda d: (int(d[:2]), int(d[3:])))
    ]


def fig_gate(rows_by_date: dict[str, list[dict]]) -> list[dict]:
    return [
        {
            "date": date,
            "activations_per_window": sum((r.get("cand_entry_gate_activations") or 0) for r in rows) / len(rows),
            "cancels_per_window": sum((r.get("cand_entry_gate_cancels") or 0) for r in rows) / len(rows),
        }
        for date, rows in sorted(rows_by_date.items(), key=lambda kv: (int(kv[0][:2]), int(kv[0][3:])))
    ]


# ---------------------------------------------------------------- assemble


def build_stats(rows: list[dict], fills: list[dict], experiment: str, windows_path: Path) -> dict:
    usable = [r for r in rows if r.get("base_complete") and r.get("cand_complete")]
    if not usable:
        raise SystemExit("error: no complete windows")

    # Keep file order for every bootstrap so the seeded interval matches the
    # verdict runner. Sort a copy only where time order is meaningful.
    chrono = sorted(usable, key=lambda r: (*capture_parts(r["capture"]), r.get("window_index") or 0))
    notional = baseline_notional(fills)
    scale = sum(notional.get((r["capture"], r["market_slug"]), 0.0) for r in usable) / len(usable)
    if scale <= 0:
        raise SystemExit("error: baseline notional is zero, pass --fills with run labels")

    deltas = [(r.get("paired_realized_diff_micro") or 0) / 1e6 for r in usable]
    returns = [d / scale * 100.0 for d in deltas]

    entries = [
        {
            "capture": r["capture"],
            "date": capture_date(r["capture"]),
            "market_slug": r["market_slug"],
            "window_index": r.get("window_index") or 0,
            "delta_usd": (r.get("paired_realized_diff_micro") or 0) / 1e6,
            "base_pnl": (r.get("base_realized_pnl_micro") or 0) / 1e6,
            "cand_pnl": (r.get("cand_realized_pnl_micro") or 0) / 1e6,
            "notional_usd": notional.get((r["capture"], r["market_slug"]), 0.0),
            "outcome": r.get("base_winning_outcome") or "unknown",
            "base_fills": r.get("base_fills_count") or 0,
            "cand_fills": r.get("cand_fills_count") or 0,
            "cand_entry_gate_activations": r.get("cand_entry_gate_activations") or 0,
            "cand_entry_gate_cancels": r.get("cand_entry_gate_cancels") or 0,
        }
        for r in usable
    ]

    by_date_groups: dict[str, list[float]] = defaultdict(list)
    by_date_rows: dict[str, list[dict]] = defaultdict(list)
    for e in entries:
        by_date_groups[e["date"]].append(e["delta_usd"] / scale * 100.0)
        by_date_rows[e["date"]].append(e)

    ordered_cum: list[float] = []
    running = 0.0
    for r in chrono:
        running += (r.get("paired_realized_diff_micro") or 0) / 1e6
        ordered_cum.append(running)
    chrono_entries = [
        e for e in entries if e["capture"] in {r["capture"] for r in chrono}
    ]
    chrono_entries.sort(key=lambda e: (*capture_parts(e["capture"]), e["window_index"]))

    effect = block_effect(deltas, returns, scale, by_date_groups)
    robustness = block_robustness(entries, deltas, returns, scale)
    segments = block_segments(entries, scale)

    stats = {
        "meta": {
            "experiment": experiment,
            "windows_file": windows_path.name,
            "windows_file_sha256": hashlib.sha256(windows_path.read_bytes()).hexdigest(),
            "fills_rows": len(fills),
            "scale_method": "mean baseline fill notional over usable windows, as in the verdict runner",
            "seed": SEED,
            "resamples": RESAMPLES,
            "labels": {
                OBS: "counted directly in the tables",
                DRV: "computed from observed values",
                INT: "reading of the numbers, not a decision",
            },
            "unused_inputs": {
                "tiers.json": "no run label, so risk tiers cannot be attributed to an arm",
                "merges.json": "no run label, so merge PnL cannot be attributed to an arm",
                "gates.json": "per-window gate counts already come from windows_paired.json",
            },
        },
        "sample": block_sample(rows, usable),
        "effect": effect,
        "concentration": block_concentration(entries, deltas, scale),
        "ratios": block_ratios(deltas, scale * len(deltas), ordered_cum),
        "mechanism": block_mechanism(usable, fills),
        "levels": block_levels(usable),
        "segments": segments,
        "robustness": robustness,
        "figures": {
            "cumulative": fig_cumulative(chrono_entries),
            "histogram": fig_histogram(deltas),
            "by_date": fig_by_date(entries, scale),
            "concentration": [
                {
                    "label": f"{e['market_slug'].replace('btc-updown-5m-', '')} · {e['date']}",
                    "delta_usd": e["delta_usd"],
                }
                for e in sorted(entries, key=lambda e: abs(e["delta_usd"]), reverse=True)[:10]
            ]
            + [{"label": "other windows", "delta_usd": sum(deltas) - sum(
                e["delta_usd"] for e in sorted(entries, key=lambda e: abs(e["delta_usd"]), reverse=True)[:10]
            )}],
            "levels_by_date": fig_levels(entries),
            "gate_by_date": fig_gate(by_date_rows),
            "fill_buckets": [
                {"bucket": b, "windows": s["windows"], "delta_usd_mean": s["delta_usd_mean"]}
                for b, s in segments["by_base_fills"].items()
            ],
            "leave_one_date_out": [
                {"date": x["date"], "delta_usd_total": x["delta_usd_total"], "return_pct_mean": x["return_pct_mean"]}
                for x in robustness["leave_one_date_out"]
            ],
        },
    }
    return stats


# ---------------------------------------------------------------- html


def render_html(stats: dict, template: Path, out: Path) -> None:
    payload = json.dumps(stats, ensure_ascii=False, allow_nan=False, default=float).replace("</", "<\\/")
    html = template.read_text(encoding="utf-8").replace("__STATS_JSON__", payload)
    out.write_text(html, encoding="utf-8")


def print_summary(stats: dict) -> None:
    effect = stats["effect"]
    sample = stats["sample"]
    print("FORWARD DEEP DIVE - descriptive, no verdict logic")
    print(f"windows used          {sample['windows_used']} of {sample['rows_read']}")
    print(f"captures / dates      {sample['captures']} / {len(sample['dates'])}")
    print(f"exact ties            {sample['ties']} ({sample['tie_share_pct']:.1f}%)")
    print(f"delta total USD       {effect['delta_usd_total']:.4f}")
    print(f"delta per window USD  {effect['delta_usd_mean']:.6f}")
    print(f"return per window %   {effect['return_pct_mean']:.4f}")
    print(f"window CI95 %         {effect['window_ci95_pct'][0]:.4f} to {effect['window_ci95_pct'][1]:.4f}")
    day = effect.get("day_ci95_pct")
    print(f"day CI95 %            {day[0]:.4f} to {day[1]:.4f}" if day else "day CI95 %            n/a")
    print(f"profit factor         {stats['ratios']['profit_factor']:.3f}")
    print(f"max drawdown USD      {stats['ratios']['max_drawdown_usd']:.4f}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--windows", required=True, help="windows_paired.json")
    parser.add_argument("--fills", required=True, help="fills.json with run labels")
    parser.add_argument("--out", required=True, help="stats.json output path")
    parser.add_argument("--html", help="single-file HTML output path")
    parser.add_argument("--template", help="HTML template, defaults to the file next to this script")
    parser.add_argument("--verdict", help="recorded verdict.json to quote verbatim")
    parser.add_argument("--experiment-id", default="fwd-20261128-cand_b_v1")
    args = parser.parse_args(argv)

    windows_path = Path(args.windows)
    rows = load_windows(windows_path)
    fills = json.loads(Path(args.fills).read_text(encoding="utf-8"))
    missing = sum(1 for f in fills if not f.get("run"))
    if missing:
        print(f"error: {missing} fills carry no run label, rebuild the dataset", file=sys.stderr)
        return 2

    stats = build_stats(rows, fills, args.experiment_id, windows_path)
    if args.verdict:
        verdict_path = Path(args.verdict)
        stats["verdict"] = json.loads(verdict_path.read_text(encoding="utf-8"))
        stats["meta"]["verdict_file"] = verdict_path.name
        stats["meta"]["verdict_file_sha256"] = hashlib.sha256(verdict_path.read_bytes()).hexdigest()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(stats, indent=1, allow_nan=False) + "\n", encoding="utf-8")

    if args.html:
        template = Path(args.template) if args.template else Path(__file__).with_name(
            "exp_deep_dive_template.html"
        )
        html_out = Path(args.html)
        html_out.parent.mkdir(parents=True, exist_ok=True)
        render_html(stats, template, html_out)

    print_summary(stats)
    print(f"\nwrote {out}" + (f"\nwrote {args.html}" if args.html else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
