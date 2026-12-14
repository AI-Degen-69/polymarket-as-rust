#!/usr/bin/env python3
"""Inspect, export, and backfill the sweep parameter coverage ledger.

Reads `logs/sweeps/sweep-ledger.json` (written automatically by
`scripts/sweep-params.ps1`) and reports which of the 28 sweepable axes have
been tested vs. remain untested, along with run history.

Usage:
    python scripts/sweep_ledger.py
    python scripts/sweep_ledger.py --backfill logs/sweeps
    python scripts/sweep_ledger.py --markdown docs/sweep-coverage-report.md
    python scripts/sweep_ledger.py --json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_LEDGER_PATH = Path("logs/sweeps/sweep-ledger.json")


@dataclass(frozen=True)
class AxisSpec:
    name: str
    cli_flag: str
    default: str
    anchors: str
    group: str


CATALOG_AXES: tuple[AxisSpec, ...] = (
    AxisSpec("gamma", "-Gammas", "0.12", "0.04, 0.08, 0.12, 0.18, 0.25", "core"),
    AxisSpec("var_spreads", "-VarianceSpreads", "true", "false, true", "core"),
    AxisSpec("min_ticks", "-MinSpreadTicks", "1", "1, 2", "core"),
    AxisSpec(
        "cross_losses",
        "-MaxCrossTickLossMicros",
        "80000",
        "off, 0, 40000, 80000, 120000",
        "core",
    ),
    AxisSpec("max_entry_probs", "-MaxEntryProbs", "0.8", "off, 0.70, 0.80, 0.90", "core"),
    AxisSpec(
        "max_entry_prices",
        "-MaxEntryPrices",
        "0.65",
        "0.40, 0.45, 0.55, 0.65, 0.75, off",
        "core",
    ),
    AxisSpec(
        "ll_thresholds", "-LeadLagThresholds", "0.015", "0.008, 0.012, 0.015, 0.025", "core"
    ),
    AxisSpec("ll_windows", "-LeadLagWindows", "1000", "0, 500, 1000, 2000", "core"),
    AxisSpec("ll_cooldowns", "-LeadLagCooldowns", "1000", "0, 500, 1000, 2000", "core"),
    AxisSpec("ll_directionals", "-LeadLagDirectionals", "true", "false, true", "core"),
    AxisSpec("hedge_skews", "-HedgeSkewMults", "1", "0.0, 0.25, 0.50, 0.75, 1.0", "core"),
    AxisSpec("cap_tier1", "-CapTier1Hedges", "true", "false, true", "core"),
    AxisSpec("t1_triggers", "-Tier1HedgeTriggers", "off", "off, 0.55, 0.65, 0.75", "core"),
    AxisSpec("entry_delays", "-EntryOpenDelays", "15", "0, 15, 30, 45", "core"),
    AxisSpec("entry_cutoffs", "-EntryCutoffs", "120", "60, 120, 180, 210, off", "core"),
    AxisSpec("fee_spread_floors", "-FeeSpreadFloors", "false", "false, true", "core"),
    AxisSpec(
        "hysteresis_tick_buffers",
        "-HysteresisTickBuffers",
        "0.25",
        "0.10, 0.25, 0.50, 1.0",
        "core",
    ),
    AxisSpec(
        "toxic_entry_spreads",
        "-ToxicEntrySpreads",
        "off",
        "off, 20000, 30000, 40000",
        "behavior",
    ),
    AxisSpec(
        "toxic_entry_usd_flows",
        "-ToxicEntryUsdFlows",
        "off",
        "off, 50000000, 100000000, 150000000",
        "behavior",
    ),
    AxisSpec(
        "toxic_entry_flow_windows",
        "-ToxicEntryFlowWindows",
        "5000",
        "2000, 5000, 10000",
        "behavior",
    ),
    AxisSpec("admit_cancel_orders", "-AdmitCancelOrders", "false", "false, true", "behavior"),
    AxisSpec("toxic_entry_flat_tols", "-ToxicEntryFlatTols", "0", "0, 1000000", "behavior"),
    AxisSpec(
        "leg1_max_notionals",
        "-Leg1MaxNotionals",
        "off",
        "off, 8000000, 10000000, 12000000",
        "behavior",
    ),
    AxisSpec(
        "leg2_profit_cross_edges",
        "-Leg2ProfitCrossEdges",
        "off",
        "off, 10000, 20000, 40000",
        "behavior",
    ),
    AxisSpec(
        "leg2_profit_cross_modes",
        "-Leg2ProfitCrossModes",
        "on-crosses-book",
        "on-crosses-book, always",
        "behavior",
    ),
    AxisSpec(
        "leg2_profit_cross_max_taus",
        "-Leg2ProfitCrossMaxTaus",
        "off",
        "off, 60, 90, 120",
        "behavior",
    ),
    AxisSpec("bankrolls", "-Bankrolls", "off", "off, small, medium, large", "kelly"),
    AxisSpec("kelly_fractions", "-KellyFractions", "off", "0.25, 0.35, 0.50", "kelly"),
)

CATALOG_BY_NAME: dict[str, AxisSpec] = {ax.name: ax for ax in CATALOG_AXES}

_NUMERIC_EQUIV_AXES = {
    "gamma",
    "max_entry_probs",
    "max_entry_prices",
    "ll_thresholds",
    "hedge_skews",
    "hysteresis_tick_buffers",
}


def _values_differ_from_default(axis: str, values: list[str], default: str) -> bool:
    if len(values) > 1:
        return True
    if not values:
        return False
    v = values[0]
    if v == default:
        return False
    if axis in _NUMERIC_EQUIV_AXES and v not in ("off", "none", "") and default not in ("off", "none", ""):
        try:
            return abs(float(v) - float(default)) > 1e-12
        except ValueError:
            pass
    return True


def recompute_coverage(runs: list[dict[str, Any]]) -> dict[str, Any]:
    ordered_runs = sorted(
        runs,
        key=lambda r: (str(r.get("completed_utc", "")), str(r.get("run_id", ""))),
    )
    axes_map: dict[str, Any] = {}
    tested_axes: list[str] = []
    untested_axes: list[str] = []

    for spec in CATALOG_AXES:
        swept_vals: set[str] = set()
        fixed_vals: set[str] = set()
        run_count = 0
        last_run_id: str | None = None

        for r in ordered_runs:
            swept_obj = r.get("swept_axes") or {}
            fixed_obj = r.get("fixed_axes") or {}
            if spec.name in swept_obj:
                run_count += 1
                last_run_id = str(r.get("run_id", ""))
                raw_vals = swept_obj[spec.name]
                for v in raw_vals if isinstance(raw_vals, list) else [raw_vals]:
                    swept_vals.add(str(v))
            elif spec.name in fixed_obj:
                raw_vals = fixed_obj[spec.name]
                for v in raw_vals if isinstance(raw_vals, list) else [raw_vals]:
                    fixed_vals.add(str(v))

        status = "tested" if run_count > 0 else "untested"
        (tested_axes if status == "tested" else untested_axes).append(spec.name)
        axes_map[spec.name] = {
            "status": status,
            "default": spec.default,
            "swept_values": sorted(swept_vals),
            "fixed_values_seen": sorted(fixed_vals),
            "run_count": run_count,
            "last_run_id": last_run_id,
        }

    return {
        "schema_version": 1,
        "updated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "coverage": {
            "total_axes": len(CATALOG_AXES),
            "tested_count": len(tested_axes),
            "untested_count": len(untested_axes),
            "tested_axes": tested_axes,
            "untested_axes": untested_axes,
            "axes": axes_map,
        },
        "runs": ordered_runs,
    }


def load_ledger(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return recompute_coverage([])
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    runs = raw.get("runs") or []
    return recompute_coverage(runs)


def save_ledger(path: Path, ledger: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


_SUMMARY_WIN_RE = re.compile(r"Captures:\s+\d+\s+\((\d+)w\s+total\)")
_SUMMARY_ROW_RE = re.compile(r"^\s*(?:🥇|🥈|🥉|\d+)\s*\|\s*(#\d+/\d+)\s*\|")
_SUMMARY_MONEY_RE = re.compile(r"([-+]?)\$([\d,]+\.\d+)")


def _gate_verdict(lines: list[str]) -> str | None:
    """Verdict token of the top row at 0% rebate.

    Reads both gate-label generations verbatim: historical FAIL(G3) and canonical
    FAIL(CHRON_RET_PCT) / UNDERPOWERED(MIN_WIN_N), so no caller needs to map labels.
    """
    in_gates = False
    for line in lines:
        if "SURVIVAL GATES" in line:
            in_gates = True
            continue
        if not in_gates:
            continue
        toks = line.split()
        if len(toks) == 9 and toks[0] == "1" and toks[1] == "0%":
            return toks[8]
    return None


def _parse_summary_hint(summary_path: Path) -> tuple[int | None, dict[str, Any] | None]:
    if not summary_path.is_file():
        return None, None
    text = summary_path.read_text(encoding="utf-8", errors="replace")
    win_m = _SUMMARY_WIN_RE.search(text)
    windows = int(win_m.group(1)) if win_m else None
    top_result: dict[str, Any] | None = None
    verdict = _gate_verdict(text.splitlines())
    in_board = False
    for line in text.splitlines():
        if "CONFIG LEADERBOARD" in line:
            in_board = True
            continue
        if in_board:
            rm = _SUMMARY_ROW_RE.match(line)
            if rm:
                cells = [c.strip() for c in line.split("|")]
                if len(cells) >= 9:
                    mm = _SUMMARY_MONEY_RE.search(cells[8])
                    net0 = None
                    if mm:
                        val = float(mm.group(2).replace(",", ""))
                        net0 = -val if mm.group(1) == "-" else val
                    top_result = {
                        "config_id": rm.group(1),
                        "net0_usd": net0,
                        "roi0_pct": None,
                        "verdict": verdict,
                    }
                break
    return windows, top_result


def _record_from_sweep_dir(sweep_dir: Path) -> dict[str, Any] | None:
    rec_path = sweep_dir / "sweep-run-record.json"
    if rec_path.is_file():
        return json.loads(rec_path.read_text(encoding="utf-8-sig"))

    manifest_path = sweep_dir / "sweep-manifest.json"
    if not manifest_path.is_file():
        return None

    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    axes_raw = manifest.get("axes") or {}
    swept_axes: dict[str, list[str]] = {}
    fixed_axes: dict[str, list[str]] = {}
    for spec in CATALOG_AXES:
        raw_vals = axes_raw.get(spec.name)
        vals = [str(v) for v in (raw_vals if isinstance(raw_vals, list) else ([raw_vals] if raw_vals is not None else [spec.default]))]
        if _values_differ_from_default(spec.name, vals, spec.default):
            swept_axes[spec.name] = vals
        else:
            fixed_axes[spec.name] = vals

    cap_stems = manifest.get("capture_stems") or []
    summary_win, top_result = _parse_summary_hint(sweep_dir / "summary.txt")
    windows = summary_win if summary_win is not None else len(cap_stems)
    mtime_utc = datetime.fromtimestamp(manifest_path.stat().st_mtime, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    sample_win = int(manifest.get("sample_windows", 0) or 0)
    sample_split = str(manifest.get("sample_split", "primary") or "primary")
    input_list = manifest.get("input_list")
    stage_hint = (
        "stage2-holdback"
        if bool(input_list) or (sample_win > 0 and sample_split == "holdback")
        else ("stage1-primary" if sample_win > 0 else ("stage3-full-chrono" if len(cap_stems) > 1 else "single-capture"))
    )

    return {
        "schema_version": 1,
        "run_id": sweep_dir.name,
        "completed_utc": mtime_utc,
        "sweep_dir": str(sweep_dir),
        "stage_hint": stage_hint,
        "windows": windows,
        "captures": len(cap_stems),
        "configs_run": None,
        "sample": {
            "windows": sample_win,
            "seed": int(manifest.get("sample_seed", 42) or 42),
            "mode": str(manifest.get("sample_mode", "stratified") or "stratified"),
            "split": sample_split,
            "defer_order_gates": bool(manifest.get("defer_order_gates", sample_win > 0)),
        },
        "session": {
            "v_max": manifest.get("v_max"),
            "base_size": manifest.get("base_size"),
            "queue_decay": manifest.get("queue_decay"),
        },
        "swept_axes": swept_axes,
        "fixed_axes": fixed_axes,
        "top_result": top_result,
    }


def backfill_directory(sweeps_root: Path, ledger: dict[str, Any]) -> tuple[dict[str, Any], int]:
    runs_by_id: dict[str, dict[str, Any]] = {
        str(r["run_id"]): r for r in (ledger.get("runs") or []) if r.get("run_id")
    }
    added = 0
    if sweeps_root.is_dir():
        for child in sorted(sweeps_root.iterdir()):
            if not child.is_dir():
                continue
            rec = _record_from_sweep_dir(child)
            if rec is None:
                continue
            rid = str(rec["run_id"])
            if rid not in runs_by_id:
                added += 1
            runs_by_id[rid] = rec
    return recompute_coverage(list(runs_by_id.values())), added


def render_markdown(ledger: dict[str, Any]) -> str:
    cov = ledger["coverage"]
    axes = cov["axes"]
    lines = [
        "# Sweep Parameter Coverage Report",
        "",
        f"- **Updated:** `{ledger['updated_utc']}`",
        f"- **Coverage:** `{cov['tested_count']} / {cov['total_axes']}` axes tested (`{cov['untested_count']}` untested)",
        f"- **Recorded runs:** `{len(ledger['runs'])}`",
        "",
        "## Tested Parameters",
        "",
        "| Parameter | Flag | Default | Values Explored | Runs | Last Run |",
        "| :--- | :--- | ---: | :--- | ---: | :--- |",
    ]
    for name in cov["tested_axes"]:
        spec = CATALOG_BY_NAME[name]
        info = axes[name]
        vals = ", ".join(f"`{v}`" for v in info["swept_values"])
        lines.append(
            f"| `{name}` | `{spec.cli_flag}` | `{info['default']}` | {vals} | {info['run_count']} | `{info['last_run_id']}` |"
        )
    if not cov["tested_axes"]:
        lines.append("| _none yet_ | — | — | — | 0 | — |")

    lines.extend(
        [
            "",
            "## Untested Parameters",
            "",
            "| Parameter | Flag | Group | Default | Unbiased Fresh-Slate Anchors |",
            "| :--- | :--- | :--- | ---: | :--- |",
        ]
    )
    for name in cov["untested_axes"]:
        spec = CATALOG_BY_NAME[name]
        lines.append(
            f"| `{name}` | `{spec.cli_flag}` | {spec.group} | `{spec.default}` | `{spec.anchors}` |"
        )
    if not cov["untested_axes"]:
        lines.append(f"| _all {cov['total_axes']} axes tested_ | — | — | — | — |")

    lines.extend(
        [
            "",
            "## Run History",
            "",
            "| Run ID | Stage | Windows | Swept Axes | Top Net0 |",
            "| :--- | :--- | ---: | :--- | ---: |",
        ]
    )
    for r in reversed(ledger["runs"]):
        swept = ", ".join(f"`{k}`" for k in (r.get("swept_axes") or {})) or "_defaults only_"
        top = r.get("top_result") or {}
        net0 = top.get("net0_usd")
        net_str = f"`{net0:+.2f}`" if isinstance(net0, (int, float)) else "—"
        lines.append(
            f"| `{r.get('run_id')}` | `{r.get('stage_hint', 'n/a')}` | {r.get('windows', '?')} | {swept} | {net_str} |"
        )
    return "\n".join(lines) + "\n"


def render_terminal(ledger: dict[str, Any]) -> str:
    cov = ledger["coverage"]
    axes = cov["axes"]
    out = [
        f"Sweep Coverage Ledger: {cov['tested_count']}/{cov['total_axes']} axes tested | {len(ledger['runs'])} run(s)",
        "",
        "TESTED AXES:",
    ]
    if cov["tested_axes"]:
        for name in cov["tested_axes"]:
            info = axes[name]
            out.append(
                f"  [x] {name:<26s} ({info['run_count']} runs) values={','.join(info['swept_values'])}"
            )
    else:
        out.append("  (none yet)")

    out.extend(["", "UNTESTED AXES:"])
    if cov["untested_axes"]:
        for name in cov["untested_axes"]:
            spec = CATALOG_BY_NAME[name]
            out.append(
                f"  [ ] {name:<26s} default={spec.default:<15s} anchors={spec.anchors}"
            )
    else:
        out.append(f"  (all {cov['total_axes']} axes tested)")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER_PATH)
    ap.add_argument("--backfill", type=Path, default=None, help="Scan a sweeps directory and backfill runs")
    ap.add_argument("--markdown", type=Path, default=None, help="Write Markdown coverage report to path")
    ap.add_argument("--json", action="store_true", help="Print full ledger JSON to stdout")
    args = ap.parse_args(argv)

    ledger = load_ledger(args.ledger)
    if args.backfill is not None:
        ledger, added = backfill_directory(args.backfill, ledger)
        save_ledger(args.ledger, ledger)
        print(f"Backfilled {args.backfill} -> {args.ledger} ({added} new run(s), {len(ledger['runs'])} total)")

    if args.markdown is not None:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(render_markdown(ledger), encoding="utf-8")
        print(f"Wrote Markdown report: {args.markdown}")

    if args.json:
        print(json.dumps(ledger, indent=2))
    else:
        print(render_terminal(ledger))
    return 0


if __name__ == "__main__":
    sys.exit(main())
