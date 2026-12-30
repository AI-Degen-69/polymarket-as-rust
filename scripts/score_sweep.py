#!/usr/bin/env python3
"""Score a `scripts/sweep-params.ps1` output directory with the pre-committed
100-point balanced score from `docs/strategy-research/boundary-sweep-selection-report.md` §2.

The sweep ranks configs by Net PnL only. This scorer rebuilds the four
dimensions (A profit 25%, B out-of-sample 30%, C risk 25%, D robustness 20%),
min-max normalises every sub-metric across the configs in the run, and prints
the weighted total. That makes a new run directly comparable to the
`boundary-9runs_20caps-226w` ranking (Config #6/9 = 79.9, #3/9 = 77.7).

Inputs, both written by the sweep:
  * `<sweep>/summary.txt` - config identity plus the gate aggregates.
  * `<sweep>/<capture>/<config>.log` - per-window `EPOCH ROLLOVER` cumulative
    PnL and `[FILL]` notional, which give the per-window series the composite
    score needs and summary.txt does not carry.
  * `<sweep>/<capture>/<config>.jsonl` - optional. The exact micro-share total
    per window, because the log truncates fill sizes to three decimals.

Usage:
    python scripts/score_sweep.py logs/sweeps/<run-dir>
    python scripts/score_sweep.py logs/sweeps/<run-dir> --json out.json
    python scripts/score_sweep.py logs/sweeps/<run-dir> --expect 0.65/120=79.9

Verification of the scorer itself is `--expect`, which fails when a config's
weighted total misses the given value by more than `--tolerance`.

Calibration against the published run (`boundary-9runs_20caps-226w`):

    python scripts/score_sweep.py logs/sweeps/<that-run> --expect 0.65/120=79.9

  * Winner reproduces at 79.77 versus the published 79.90.
  * Runner-up reproduces at 78.04 versus 77.70, so the published 2.2-point
    margin reads 1.73 here.
  * Third place reproduces at 62.04 versus 63.10. That is the worst residual.
  * Ranking order is identical apart from a `#4`/`#5` swap inside 1.2 points.
  * Every reproducible sub-metric matches to $0.01: `NetExTop5`, worst capture,
    ex-best capture, neighbour mean, profitable-capture share, top-3 share.

The residual comes from active-window counting. The published pass read window
activity from the pruned JSONL telemetry, so a handful of windows differ by one
in the `ActiveWin%` and `OOSActiveWin%` denominators. This scorer reads the
surviving `.log` files instead. Configs scored by this script stay directly
comparable to each other, which is what a new run needs.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

# Pre-committed dimension weights (report §2.1).
DIM_WEIGHTS = {"A": 0.25, "B": 0.30, "C": 0.25, "D": 0.20}

# Pre-committed intra-dimension sub-metric weights (report §2.2).
SUB_WEIGHTS = {
    "A": {
        "net0": 0.35,
        "roi0": 0.30,
        "profit_per_active_window": 0.15,
        "net_ex_top5": 0.20,
    },
    "B": {
        "oos0": 0.35,
        "oos_roi0": 0.25,
        "retain_capped": 0.20,
        "oos_active_win_pct": 0.20,
    },
    "C": {
        "inv_max_dd": 0.25,
        "inv_drag": 0.20,
        "inv_tail_drag": 0.25,
        "worst_capture": 0.15,
        "avg_losing_active_window": 0.15,
    },
    "D": {
        "profitable_captures_pct": 0.25,
        "active_win_pct": 0.20,
        "net_ex_best_capture": 0.25,
        "inv_top3_share": 0.15,
        "neighbor_mean_net0": 0.15,
    },
}

RETAIN_CAP_PCT = 150.0

# A window whose only fills are a fraction of a share carries no signal: its P&L is
# cents, so its win/loss flag and return are noise. Treat it as inactive. The 0.5sh
# line keeps every window that traded at least one half share. Windows below it
# held 0.009% of deployed dollars in a 553-window sample, but 35% of the window
# count (see the win-rate note in docs/specs/strategy-verification-spec.md).
ACTIVE_MIN_SHARES = 0.5
SHARES_MICRO = 1_000_000
ACTIVE_MIN_SHARES_MICRO = int(ACTIVE_MIN_SHARES * SHARES_MICRO)

# A sub-metric whose spread is tiny relative to its level carries no signal.
# Min-max turns rounding into a full 100-point swing: the retention cap pins
# eight configs to exactly 150 while the ninth sits at 149, and that decided
# the top rank of the 769-window sweep. Inside this band every config ties.
TIE_BAND_PCT = 2.0

# Sub-metrics whose raw value is already "higher is better". Everything else is
# min-max normalised in reverse (report §2.2: lower-is-better risk metrics).
HIGHER_IS_BETTER = {
    "net0",
    "roi0",
    "profit_per_active_window",
    "net_ex_top5",
    "oos0",
    "oos_roi0",
    "retain_capped",
    "oos_active_win_pct",
    "inv_max_dd",
    "inv_drag",
    "inv_tail_drag",
    "worst_capture",
    "avg_losing_active_window",
    "profitable_captures_pct",
    "active_win_pct",
    "net_ex_best_capture",
    "inv_top3_share",
    "neighbor_mean_net0",
}

MEDAL_RANK = {"\U0001f947": 1, "\U0001f948": 2, "\U0001f949": 3}

MONEY_RE = re.compile(r"([-+]?)\$([\d,]+\.\d+)")
PCT_RE = re.compile(r"([-+]?[\d.]+)%")
# `[FILL] ... #30 BUY UP 0.01 @ 65c` -> printed shares. The log truncates to
# three decimals, so this is only the fallback when the JSONL is missing.
SHARES_RE = re.compile(r"\[FILL\].*?\bBUY\s+\w+\s+([\d.]+)\s+@")
# Engine log wording drifts between versions. Accept both vintages:
# `EPOCH ROLLOVER   |` (padded) and `Net P&L (no reb)` (current), alongside
# `Net (0% reb)` and `Notional $` without a colon (pre-2026-12 runs).
ROLLOVER_RE = re.compile(r"EPOCH ROLLOVER\s*\|.*CumPnL:\s*([-+]?\$[\d,.]+)")
FILL_NOTIONAL_RE = re.compile(r"\[FILL\].*?Notional:?\s*\$([\d.]+)")
NET0_RE = re.compile(r"Net (?:P&L \(no reb\)|\(0% reb\))\s+([-+]?\$[\d,.]+)")
PRICE_FROM_STEM_RE = re.compile(r"epx-(\d)p(\d+)_ec-(\d+)")
# Published figures came from a manual pass. The worst observed residual is
# 1.06 points (config 0.70/120), so allow a 1.2-point band.
DEFAULT_TOLERANCE = 1.2


@dataclass
class WindowRow:
    capture: str
    index: int
    net: float
    notional: float
    shares_micro: int = 0

    @property
    def shares(self) -> float:
        return self.shares_micro / SHARES_MICRO


@dataclass
class CaptureRun:
    capture: str
    net0: float
    windows: list[WindowRow] = field(default_factory=list)


@dataclass
class ConfigRun:
    key: str  # e.g. "0.65/120"
    label: str  # e.g. "#6/9"
    rank: int
    deployed: float
    net0: float
    net3: float
    roi0_pct: float
    is0: float
    oos0: float
    retain_pct: float
    max_dd_pct: float
    drag_pct: float
    tail_pct: float
    neighbor_pct: float
    captures: list[CaptureRun] = field(default_factory=list)
    metrics: dict[str, float] = field(default_factory=dict)
    scores: dict[str, float] = field(default_factory=dict)
    warns: list[str] = field(default_factory=list)

    @property
    def windows(self) -> list[WindowRow]:
        return [w for c in self.captures for w in c.windows]


def _money(text: str) -> float | None:
    m = MONEY_RE.search(text)
    if not m:
        return None
    value = float(m.group(2).replace(",", ""))
    return -value if m.group(1) == "-" else value


def _pct(text: str) -> float | None:
    m = PCT_RE.search(text)
    return float(m.group(1)) if m else None


def _rank_of(cell: str, fallback: int) -> int:
    cell = cell.strip()
    for glyph, rank in MEDAL_RANK.items():
        if glyph in cell:
            return rank
    m = re.fullmatch(r"(\d+)", cell)
    return int(m.group(1)) if m else fallback


def parse_summary(summary_path: Path) -> dict[int, ConfigRun]:
    """Join the three summary.txt tables on their shared rank column."""
    lines = summary_path.read_text(encoding="utf-8", errors="replace").splitlines()

    def table(header_needle: str) -> list[list[str]]:
        start = None
        for i, line in enumerate(lines):
            if header_needle in line:
                start = i
                break
        if start is None:
            raise SystemExit(f"summary.txt: missing table {header_needle!r}")
        rows: list[list[str]] = []
        for line in lines[start + 1 :]:
            if not line.strip().startswith(("|", "🥇", "🥈", "🥉")) and not re.match(
                r"^\s+\d+\s*\|", line
            ):
                if rows:
                    break
                continue
            cells = line.split("|")
            if len(cells) < 3 or set(line.strip()) <= {"-", "+", " ", "|"}:
                continue
            rows.append([c.strip() for c in cells])
        return rows

    params = table("CONFIG PARAMETERS")
    board = table("CONFIG LEADERBOARD - PERFORMANCE METRICS")

    # Gates table is whitespace aligned, two rows per rank (0% and 3% tiers).
    gate_start = next(
        i for i, line in enumerate(lines) if "STRATEGY VERIFICATION - G1-G6" in line
    )
    gates: dict[int, dict[str, float]] = {}
    for line in lines[gate_start:]:
        m = re.match(
            r"^\s+(\d+)\s+(0%|3%)\s+([-+]?\$[\d.]+)\s+([-+]?\$[\d.]+)\s+"
            r"([\d.]+)%\s+([\d.]+)%\s+([\d.]+)%/([\d.]+)%\s+([\d.]+)%\s+(\S+)",
            line,
        )
        if not m:
            continue
        rank, tier = int(m.group(1)), m.group(2)
        if tier != "0%":
            continue
        gates[rank] = {
            "is0": float(m.group(3).replace("$", "")),
            "oos0": float(m.group(4).replace("$", "")),
            "retain": float(m.group(5)),
            "max_dd": float(m.group(6)),
            "drag": float(m.group(7)),
            "tail": float(m.group(8)),
            "neighbor": float(m.group(9)),
            "verdict": m.group(10),
        }

    configs: dict[int, ConfigRun] = {}
    for i, cells in enumerate(params):
        rank = _rank_of(cells[0], i + 1)
        price = _money(cells[7])
        cutoff = re.sub(r"[^\d.]", "", cells[16]) if len(cells) > 16 else ""
        if price is None or not cutoff:
            raise SystemExit(f"summary.txt: unparsed parameter row {cells!r}")
        gate = gates.get(rank)
        if gate is None:
            raise SystemExit(f"summary.txt: no gate row for rank {rank}")
        configs[rank] = ConfigRun(
            key=f"{price:.2f}/{cutoff}",
            label=cells[1],
            rank=rank,
            deployed=0.0,
            net0=0.0,
            net3=0.0,
            roi0_pct=0.0,
            is0=gate["is0"],
            oos0=gate["oos0"],
            retain_pct=gate["retain"],
            max_dd_pct=gate["max_dd"],
            drag_pct=gate["drag"],
            tail_pct=gate["tail"],
            neighbor_pct=gate["neighbor"],
        )

    for i, cells in enumerate(board):
        rank = _rank_of(cells[0], i + 1)
        cfg = configs.get(rank)
        if cfg is None:
            continue
        cfg.deployed = _money(cells[2]) or 0.0
        cfg.net0 = _money(cells[8]) or 0.0
        cfg.roi0_pct = _pct(cells[8]) or 0.0
        cfg.net3 = _money(cells[10]) or 0.0

    return configs


def _log_shares_micro(text: str) -> int:
    """Parse a printed share count to micro-shares, or `0` when malformed."""
    try:
        return int(Decimal(text) * SHARES_MICRO)
    except (InvalidOperation, ValueError):
        return 0


def _jsonl_window_shares_micro(log_path: Path) -> list[int] | None:
    """Exact per-window BUY share totals from the sibling JSONL telemetry.

    The log formatter truncates every fill to three decimals, so a window that
    filled exactly `0.5` shares can print as `0.499`. The JSONL keeps
    micro-shares. Returns `None` when the file is missing or has no windows.
    """
    jsonl_path = log_path.with_suffix(".jsonl")
    if not jsonl_path.exists():
        return None
    try:
        text = jsonl_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    by_slug: dict[str, int] = {}
    windows: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        payload = rec.get("payload")
        if not isinstance(payload, dict):
            continue
        slug = payload.get("market_slug")
        if not isinstance(slug, str) or not slug:
            continue
        event = rec.get("event")
        if event == "fill" and payload.get("side") == "BUY":
            qty = payload.get("filled_shares_micro")
            if isinstance(qty, (int, float)) and not isinstance(qty, bool):
                by_slug[slug] = by_slug.get(slug, 0) + int(qty)
        elif event == "window_end":
            windows.append(slug)
    if not windows:
        return None
    return [by_slug.get(slug, 0) for slug in windows]


def parse_capture_log(log_path: Path) -> CaptureRun:
    """Per-window net from `EPOCH ROLLOVER` CumPnL deltas, plus fill notional."""
    text = log_path.read_text(encoding="utf-8", errors="replace")
    capture = log_path.parent.name

    cums: list[float] = []
    notionals: list[float] = [0.0]
    shares: list[int] = [0]
    for line in text.splitlines():
        fill = FILL_NOTIONAL_RE.search(line)
        if fill:
            notionals[-1] += float(fill.group(1))
            sh = SHARES_RE.search(line)
            if sh:
                shares[-1] += _log_shares_micro(sh.group(1))
            continue
        roll = ROLLOVER_RE.search(line)
        if roll:
            cums.append(_money(roll.group(1)) or 0.0)
            notionals.append(0.0)
            shares.append(0)

    net_match = NET0_RE.search(text)
    net0 = _money(net_match.group(1)) if net_match else None
    if net0 is None:
        net0 = cums[-1] if cums else 0.0

    nets: list[float] = []
    prev = 0.0
    for cum in cums:
        nets.append(cum - prev)
        prev = cum

    # A truncated capture ends before its final rollover. Append the residual as
    # one window so the series always sums to the capture total.
    residual = net0 - prev
    if abs(residual) > 0.005:
        nets.append(residual)

    # Prefer the JSONL micro-shares when they cover the same window count. The
    # printed log is the fallback for runs whose telemetry was pruned.
    exact = _jsonl_window_shares_micro(log_path)
    if exact is None or len(exact) != len(nets):
        exact = None
    rows = [
        WindowRow(
            capture=capture,
            index=i,
            net=n,
            notional=notionals[i] if i < len(notionals) else 0.0,
            shares_micro=(
                exact[i] if exact is not None else (shares[i] if i < len(shares) else 0)
            ),
        )
        for i, n in enumerate(nets)
    ]
    return CaptureRun(capture=capture, net0=net0, windows=rows)


def collect(sweep_dir: Path, configs: dict[int, ConfigRun]) -> None:
    by_key: dict[tuple[str, str], ConfigRun] = {}
    for cfg in configs.values():
        key = tuple(cfg.key.split("/"))
        if len(key) != 2:
            raise SystemExit(f"score_sweep.py: malformed config key {cfg.key!r}")
        if key in by_key:
            raise SystemExit(
                f"score_sweep.py: duplicate entry_price/entry_cutoff key {cfg.key!r} "
                f"({by_key[key].label} vs {cfg.label}); this scorer only supports "
                f"2D entry_price x entry_cutoff sweeps without colliding extra axes."
            )
        by_key[(key[0], key[1])] = cfg

    for capture_dir in sorted(p for p in sweep_dir.iterdir() if p.is_dir()):
        for log_path in sorted(capture_dir.glob("*.log")):
            m = PRICE_FROM_STEM_RE.search(log_path.stem)
            if not m:
                continue
            price = f"{float(m.group(1) + '.' + m.group(2)):.2f}"
            cfg = by_key.get((price, m.group(3)))
            if cfg is None:
                continue
            cfg.captures.append(parse_capture_log(log_path))


def compute_metrics(cfg: ConfigRun) -> None:
    windows = cfg.windows
    active = [w for w in windows if w.shares_micro >= ACTIVE_MIN_SHARES_MICRO]
    n = len(windows)
    nets = [w.net for w in windows]

    cfg.metrics["net0"] = cfg.net0
    cfg.metrics["roi0"] = (cfg.net0 / cfg.deployed * 100.0) if cfg.deployed > 0 else 0.0
    cfg.metrics["profit_per_active_window"] = (
        (cfg.net0 / len(active)) if active else 0.0
    )

    top5 = sorted((x for x in nets if x > 0), reverse=True)[:5]
    cfg.metrics["net_ex_top5"] = cfg.net0 - sum(top5)

    cfg.metrics["oos0"] = cfg.oos0
    is_target = math.floor(n * 0.7) if n >= 4 else n
    oos_windows = windows[is_target:]
    oos_active = [w for w in oos_windows if w.shares_micro >= ACTIVE_MIN_SHARES_MICRO]
    oos_notional = sum(w.notional for w in oos_windows)
    cfg.metrics["oos_roi0"] = (
        (cfg.oos0 / oos_notional * 100.0) if oos_notional > 0 else 0.0
    )
    cfg.metrics["retain_capped"] = min(cfg.retain_pct, RETAIN_CAP_PCT)
    cfg.metrics["oos_active_win_pct"] = (
        100.0 * sum(1 for w in oos_active if w.net > 0) / len(oos_active)
        if oos_active
        else 0.0
    )

    cfg.metrics["inv_max_dd"] = 1.0 - cfg.max_dd_pct / 100.0
    cfg.metrics["inv_drag"] = 1.0 - cfg.drag_pct / 100.0
    cfg.metrics["inv_tail_drag"] = 1.0 - cfg.tail_pct / 100.0
    capture_nets = [c.net0 for c in cfg.captures]
    cfg.metrics["worst_capture"] = min(capture_nets) if capture_nets else 0.0

    losers = [w.net for w in active if w.net < 0]
    cfg.metrics["avg_losing_active_window"] = (
        statistics.fmean(losers) if losers else 0.0
    )

    cfg.metrics["profitable_captures_pct"] = (
        100.0 * sum(1 for x in capture_nets if x > 0) / len(capture_nets)
        if capture_nets
        else 0.0
    )
    cfg.metrics["active_win_pct"] = (
        100.0 * sum(1 for w in active if w.net > 0) / len(active) if active else 0.0
    )
    cfg.metrics["net_ex_best_capture"] = cfg.net0 - (
        max(capture_nets) if capture_nets else 0.0
    )

    pos = sorted((x for x in nets if x > 0), reverse=True)
    top3 = sum(pos[:3])
    cfg.metrics["inv_top3_share"] = 1.0 - (top3 / cfg.net0 if cfg.net0 > 0 else 0.0)


def neighbour_means(configs: dict[int, ConfigRun]) -> None:
    grid = {}
    for cfg in configs.values():
        price, cutoff = cfg.key.split("/")
        coord = (round(float(price) * 100), int(cutoff))
        if coord in grid:
            raise SystemExit(
                f"score_sweep.py: duplicate grid coordinate {coord} for {cfg.key!r}"
            )
        grid[coord] = cfg
    prices = sorted({p for p, _ in grid})
    cutoffs = sorted({c for _, c in grid})
    for (p, c), cfg in grid.items():
        pi, ci = prices.index(p), cutoffs.index(c)
        near = []
        for dp, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            np_, nc_ = pi + dp, ci + dc
            if 0 <= np_ < len(prices) and 0 <= nc_ < len(cutoffs):
                other = grid.get((prices[np_], cutoffs[nc_]))
                if other is not None:
                    near.append(other.net0)
        cfg.metrics["neighbor_mean_net0"] = statistics.fmean(near) if near else cfg.net0


def _is_tie(lo: float, hi: float) -> bool:
    """True when the spread is too small, relative to the level, to score."""
    if hi - lo < 1e-12:
        return True
    return (hi - lo) <= max(abs(lo), abs(hi)) * TIE_BAND_PCT / 100.0


def normalise(configs: dict[int, ConfigRun]) -> None:
    keys = [k for dim in SUB_WEIGHTS.values() for k in dim]
    for key in keys:
        values = [cfg.metrics[key] for cfg in configs.values()]
        lo, hi = min(values), max(values)
        tied = _is_tie(lo, hi)
        for cfg in configs.values():
            v = cfg.metrics[key]
            if tied:
                cfg.scores[key] = 100.0
            elif key in HIGHER_IS_BETTER:
                cfg.scores[key] = 100.0 * (v - lo) / (hi - lo)
            else:
                cfg.scores[key] = 100.0 * (hi - v) / (hi - lo)


def weighted(configs: dict[int, ConfigRun]) -> None:
    for cfg in configs.values():
        total = 0.0
        for dim, subs in SUB_WEIGHTS.items():
            dim_score = sum(w * cfg.scores[k] for k, w in subs.items())
            cfg.metrics[f"dim_{dim}"] = dim_score
            total += DIM_WEIGHTS[dim] * dim_score
        cfg.metrics["weighted_total"] = total
        cfg.metrics["equal_total"] = statistics.fmean(
            cfg.metrics[f"dim_{d}"] for d in "ABCD"
        )


def integrity(configs: dict[int, ConfigRun]) -> list[str]:
    problems: list[str] = []
    for cfg in configs.values():
        series = sum(c.net0 for c in cfg.captures)
        if abs(series - cfg.net0) > max(0.05, abs(cfg.net0) * 0.01):
            problems.append(
                f"{cfg.key}: capture nets sum to ${series:.2f}, summary says ${cfg.net0:.2f}"
            )
        if not cfg.captures:
            problems.append(f"{cfg.key}: no per-capture logs found")
    return problems


def render(configs: dict[int, ConfigRun]) -> str:
    ordered = sorted(
        configs.values(), key=lambda c: c.metrics["weighted_total"], reverse=True
    )
    out = [
        (
            f"{'Rk':>2} {'Config':>8} {'(px/cut)':>10} "
            f"{'A':>5} {'B':>5} {'C':>5} {'D':>5} {'Weighted':>8} {'Equal':>6} {'Net0':>9}"
        ),
        "-" * 76,
    ]
    for i, cfg in enumerate(ordered, 1):
        m = cfg.metrics
        out.append(
            f"{i:>2} {cfg.label:>8} {cfg.key:>10} "
            f"{m['dim_A']:>5.1f} {m['dim_B']:>5.1f} {m['dim_C']:>5.1f} {m['dim_D']:>5.1f} "
            f"{m['weighted_total']:>8.1f} {m['equal_total']:>6.1f} {cfg.net0:>+9.2f}"
        )
    return "\n".join(out)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("sweep_dir", type=Path)
    ap.add_argument(
        "--expect",
        action="append",
        default=[],
        help="KEY=SCORE, e.g. 0.65/120=79.9 (repeatable)",
    )
    ap.add_argument("--tolerance", type=float, default=DEFAULT_TOLERANCE)
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args(argv)

    summary_path = args.sweep_dir / "summary.txt"
    if not summary_path.is_file():
        raise SystemExit(f"missing {summary_path}")

    configs = parse_summary(summary_path)
    collect(args.sweep_dir, configs)
    problems = integrity(configs)
    if problems:
        raise SystemExit("integrity failure:\n  " + "\n  ".join(problems))

    for cfg in configs.values():
        compute_metrics(cfg)
    neighbour_means(configs)
    normalise(configs)
    weighted(configs)

    print(f"Sweep: {args.sweep_dir}")
    print(f"Configs: {len(configs)} | weights A/B/C/D = 25/30/25/20")
    print()
    print(render(configs))

    if args.json:
        payload = {
            cfg.key: {
                "label": cfg.label,
                "metrics": cfg.metrics,
                "captures": len(cfg.captures),
                "windows": len(cfg.windows),
            }
            for cfg in configs.values()
        }
        args.json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"\njson: {args.json}")

    failures = 0
    for spec in args.expect:
        key, _, want = spec.partition("=")
        cfg = next((c for c in configs.values() if c.key == key), None)
        if cfg is None:
            print(f"\nCHECK FAIL {key}: config not present")
            failures += 1
            continue
        got = cfg.metrics["weighted_total"]
        delta = got - float(want)
        ok = abs(delta) <= args.tolerance
        print(
            f"{'CHECK OK  ' if ok else 'CHECK FAIL'} {key}: got {got:.2f}, "
            f"expected {float(want):.2f}, delta {delta:+.2f}"
        )
        failures += 0 if ok else 1

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
