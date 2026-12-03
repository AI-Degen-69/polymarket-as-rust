#!/usr/bin/env python3
"""Rebuild the per-window paired dataset from paired verification reports.

Reads ``reports/<capture>.paired_verification.json``, follows each run's
``jsonl_path``, and writes the derived tables into the campaign analysis
directory. Read-only on replay artifacts.

Usage:
    python -B scripts/exp_build_dataset.py --campaign-dir <campaign dir>
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

RUN_TAGS = ("baseline_run1", "candidate_run1", "baseline_run2")

EVENT_TABLES = {
    "window_end": "windows",
    "entry_gate": "gates",
    "fill": "fills",
    "merge": "merges",
    "risk_tier": "tiers",
}

KEY_WINDOW = [
    "market_slug", "window_index", "complete", "winning_outcome",
    "net_pnl_micro", "realized_pnl_micro", "unrealized_pnl_micro",
    "settlement_pnl_delta_micro", "fees_paid_micro", "estimated_rebate_micro",
    "fills_count", "merges_count", "total_pairs_merged_micro",
    "flatten_attempts", "flattens_executed", "residual_dust_ticks",
    "residual_q_up_micro", "residual_q_dn_micro", "max_abs_unpaired_micro",
    "residual_dust_shares_micro", "residual_stranded_shares_micro",
    "entry_gate_evals", "entry_gate_activations", "entry_gate_suppressions",
    "entry_gate_cancels",
    "merge_gain_micro", "positive_merge_gain_micro", "negative_merge_loss_micro",
    "markout_1s_bps", "markout_5s_bps", "markout_1s_samples", "markout_5s_samples",
]


def read_run(path: Path) -> dict:
    """Split one replay JSONL into event tables. Last summary wins."""
    tables: dict[str, list] = {name: [] for name in EVENT_TABLES.values()}
    summary = None
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            obj = json.loads(line)
            event = obj["event"]
            if event == "summary":
                summary = obj["payload"]
                continue
            table = EVENT_TABLES.get(event)
            if table is not None:
                tables[table].append(obj["payload"])
    tables["summary"] = summary
    return tables


def _fill_fields(p: dict) -> dict:
    return {key: p.get(key) for key in (
        "market_slug", "outcome", "side", "price_micro", "filled_shares_micro",
        "is_partial_fill", "fill_ts_ms",
    )}


def _merge_fields(p: dict) -> dict:
    return {key: p.get(key) for key in (
        "market_slug", "merged_pairs_micro", "avg_cost_up_micro",
        "avg_cost_dn_micro", "pair_cost_micro", "realized_gain_micro",
        "source", "is_maker", "flatten_fee_micro",
    )}


def resolve_run_path(campaign: Path, capture: str, tag: str, run: dict) -> Path:
    """Prefer the recorded jsonl_path. Fall back to the capture manifest dir."""
    recorded = run.get("jsonl_path")
    if recorded and Path(recorded).is_file():
        return Path(recorded)
    fallback = campaign / "manifests" / capture / f"{tag}.jsonl"
    if fallback.is_file():
        return fallback
    raise SystemExit(f"missing replay jsonl for {capture} {tag}: {recorded}")


def build_dataset(campaign: Path, out: Path) -> dict:
    """Write every derived table. Returns the row counts."""
    reports = sorted((campaign / "reports").glob("*.paired_verification.json"))
    if not reports:
        raise SystemExit(f"no paired verification reports under {campaign / 'reports'}")

    rows: list[dict] = []
    gate_rows: list[dict] = []
    fill_rows: list[dict] = []
    merge_rows: list[dict] = []
    tier_rows: list[dict] = []
    consistency: list[dict] = []

    for report_path in reports:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        cap = report.get("capture_id") or report_path.name.removesuffix(
            ".paired_verification.json"
        )
        runs = report.get("runs") or {}
        missing = [tag for tag in RUN_TAGS if tag not in runs]
        if missing:
            raise SystemExit(f"report for {cap} lacks runs: {', '.join(missing)}")
        data = {
            tag: read_run(resolve_run_path(campaign, cap, tag, runs[tag]))
            for tag in RUN_TAGS
        }

        b1 = data["baseline_run1"]["windows"]
        b2 = data["baseline_run2"]["windows"]
        ca = data["candidate_run1"]["windows"]
        if not (len(b1) == len(b2) == len(ca)):
            raise SystemExit(
                f"window count mismatch {cap}: "
                f"baseline_run1={len(b1)} baseline_run2={len(b2)} candidate={len(ca)}"
            )
        repeat_identical = all(
            x["net_pnl_micro"] == y["net_pnl_micro"]
            and x["realized_pnl_micro"] == y["realized_pnl_micro"]
            and x["fills_count"] == y["fills_count"]
            and x["merges_count"] == y["merges_count"]
            for x, y in zip(b1, b2)
        )
        consistency.append({
            "capture": cap,
            "all_passed": report.get("all_passed"),
            "windows_baseline_run1": len(b1),
            "windows_baseline_run2": len(b2),
            "windows_candidate": len(ca),
            "baseline_repeat_identical_per_window": repeat_identical,
            "baseline1_total_net": sum(w["net_pnl_micro"] for w in b1),
            "baseline2_total_net": sum(w["net_pnl_micro"] for w in b2),
            "candidate_total_net": sum(w["net_pnl_micro"] for w in ca),
            "baseline1_summary_realized": data["baseline_run1"]["summary"]["realized_pnl_micro"],
            "candidate_summary_realized": data["candidate_run1"]["summary"]["realized_pnl_micro"],
        })

        for i, (wb, wc) in enumerate(zip(b1, ca)):
            if wb["market_slug"] != wc["market_slug"]:
                raise SystemExit(f"slug mismatch {cap} idx {i}")
            row = {"capture": cap, "window_index": wb["window_index"],
                   "market_slug": wb["market_slug"]}
            for k in KEY_WINDOW:
                row[f"base_{k}"] = wb.get(k)
                row[f"cand_{k}"] = wc.get(k)
            row["paired_net_diff_micro"] = wc["net_pnl_micro"] - wb["net_pnl_micro"]
            row["paired_realized_diff_micro"] = (
                wc["realized_pnl_micro"] - wb["realized_pnl_micro"])
            row["paired_settlement_diff_micro"] = (
                wc["settlement_pnl_delta_micro"] - wb["settlement_pnl_delta_micro"])
            row["paired_fills_diff"] = wc["fills_count"] - wb["fills_count"]
            row["paired_merges_diff"] = wc["merges_count"] - wb["merges_count"]
            wb_mrg = wb.get("merge_gain_micro")
            wc_mrg = wc.get("merge_gain_micro")
            row["paired_merge_gain_diff_micro"] = (
                wc_mrg - wb_mrg
                if wb_mrg is not None and wc_mrg is not None
                else None
            )
            rows.append(row)

        for p in data["candidate_run1"]["gates"]:
            gate_rows.append({
                "capture": cap,
                "market_slug": p.get("market_slug"),
                "outcome": p.get("outcome"),
                "evaluated": p.get("evaluated"),
                "activated": p.get("activated"),
                "is_flat": p.get("is_flat"),
                "entry_suppressed": p.get("entry_suppressed"),
                "resting_quote_canceled": p.get("resting_quote_canceled"),
                "spread_micro": p.get("spread_micro"),
                "trailing_signed_flow_micro": p.get("trailing_signed_flow_micro"),
            })

        # Candidate fills come first and baseline fills second. Every row carries
        # its `run` label, so downstream scripts read the arm, not the position.
        for p in data["candidate_run1"]["fills"]:
            fill_rows.append({"capture": cap, "run": "candidate_run1",
                              **_fill_fields(p)})
        for p in data["baseline_run1"]["fills"]:
            fill_rows.append({"capture": cap, "run": "baseline_run1",
                              **_fill_fields(p)})
        for p in data["candidate_run1"]["merges"]:
            merge_rows.append({"capture": cap, **_merge_fields(p)})
        for p in data["baseline_run1"]["merges"]:
            merge_rows.append({"capture": cap, **_merge_fields(p)})
        for p in data["candidate_run1"]["tiers"]:
            tier_rows.append({"capture": cap, **p})
        for p in data["baseline_run1"]["tiers"]:
            tier_rows.append({"capture": cap, **p})

    if not rows:
        raise SystemExit("no window rows produced")

    out.mkdir(parents=True, exist_ok=True)
    for name, payload in (
        ("windows_paired.json", rows),
        ("consistency.json", consistency),
        ("gates.json", gate_rows),
        ("fills.json", fill_rows),
        ("merges.json", merge_rows),
        ("tiers.json", tier_rows),
    ):
        (out / name).write_text(json.dumps(payload, indent=1), encoding="utf-8")

    with (out / "windows_paired.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    return {
        "captures": len(consistency),
        "windows": len(rows),
        "gates": len(gate_rows),
        "fills": len(fill_rows),
        "merges": len(merge_rows),
        "tiers": len(tier_rows),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--campaign-dir", required=True,
                        help="campaign directory holding reports/ and manifests/")
    parser.add_argument("--out-dir", default=None,
                        help="output directory, defaults to <campaign>/analysis")
    args = parser.parse_args(argv)

    campaign = Path(args.campaign_dir)
    if not (campaign / "reports").is_dir():
        print(f"error: {campaign} has no reports/ directory", file=sys.stderr)
        return 2
    out = Path(args.out_dir) if args.out_dir else campaign / "analysis"

    counts = build_dataset(campaign, out)
    print(" ".join(f"{key}={value}" for key, value in counts.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
