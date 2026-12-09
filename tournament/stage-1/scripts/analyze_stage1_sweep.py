#!/usr/bin/env python3
"""Append-only Stage 1 Split A directional analyzer & persistent ledger writer."""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any


NOISE_BAR_PER_W = 0.03
RISK_CONTROL_DRAG_IMPROVEMENT_PP = 5.0
PLATEAU_TOL_PER_W = 0.02

AXIS_TO_COL = {
    "gamma": "Gamma",
    "var_spreads": "Variance",
    "min_ticks": "Min Ticks",
    "cross_losses": "Cross Loss",
    "max_entry_probs": "Entry Prob",
    "max_entry_prices": "Entry Price",
    "ll_thresholds": "Threshold",
    "ll_windows": "Window Ms",
    "ll_cooldowns": "Cooldown Ms",
    "ll_directionals": "Direction",
    "hedge_skews": "Hedge Skew",
    "cap_tier1": "Tier 1 Cap",
    "t1_triggers": "T1 Trigger",
    "entry_delays": "Entry Delay",
    "entry_cutoffs": "Entry Cut",
    "fee_spread_floors": "Fee Floor",
    "hysteresis_tick_buffers": "Hysteresis",
    "toxic_entry_spreads": "Toxic Spr",
    "toxic_entry_usd_flows": "Toxic USD",
    "toxic_entry_flow_windows": "Toxic Win",
    "admit_cancel_orders": "Admit Cxl",
    "toxic_entry_flat_tols": "Flat Tol",
    "leg1_max_notionals": "Leg1 Cap",
    "leg2_profit_cross_edges": "L2 Edge",
    "leg2_profit_cross_modes": "L2 Mode",
    "leg2_profit_cross_max_taus": "L2 Tau",
    "bankrolls": "Bankroll",
    "kelly_fractions": "Kelly c",
}

AXIS_DEFAULTS = {
    "gamma": "0.12",
    "var_spreads": "true",
    "min_ticks": "1",
    "cross_losses": "80000",
    "max_entry_probs": "0.8",
    "max_entry_prices": "0.65",
    "ll_thresholds": "0.015",
    "ll_windows": "1000",
    "ll_cooldowns": "1000",
    "ll_directionals": "true",
    "hedge_skews": "1",
    "cap_tier1": "true",
    "t1_triggers": "off",
    "entry_delays": "15",
    "entry_cutoffs": "120",
    "fee_spread_floors": "false",
    "hysteresis_tick_buffers": "0.25",
    "toxic_entry_spreads": "off",
    "toxic_entry_usd_flows": "off",
    "toxic_entry_flow_windows": "5000",
    "admit_cancel_orders": "false",
    "toxic_entry_flat_tols": "0",
    "leg1_max_notionals": "off",
    "leg2_profit_cross_edges": "off",
    "leg2_profit_cross_modes": "on-crosses-book",
    "leg2_profit_cross_max_taus": "off",
    "bankrolls": "off",
    "kelly_fractions": "off",
}

MONEY_PCT_RE = re.compile(r"([+-]?\$[\d,]+(?:\.\d+)?)\s*\(([^)]+)\)")
VERIF_ROW_RE = re.compile(r"^\s*(\d+)\s+(0%|3%)\s+(.+)$")


def parse_money(raw: str) -> float:
    cleaned = raw.strip().replace("$", "").replace(",", "")
    return float(cleaned)


def parse_pct(raw: str) -> float | None:
    s = raw.strip().replace("%", "")
    if not s or s.lower() in {"n/a", "deferred", "na"}:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def parse_pipe_table(lines: list[str], start_idx: int) -> tuple[list[str], list[dict[str, str]]]:
    header: list[str] = []
    rows: list[dict[str, str]] = []
    i = start_idx
    while i < len(lines):
        line = lines[i].rstrip("\r\n")
        if "|" in line and not line.strip().startswith("--"):
            header = [c.strip() for c in line.split("|")]
            i += 1
            break
        i += 1
    while i < len(lines):
        line = lines[i].rstrip("\r\n")
        stripped = line.strip()
        if not stripped:
            break
        if stripped.startswith("--") or "-+-" in stripped:
            i += 1
            continue
        if "|" not in line:
            break
        parts = [c.strip() for c in line.split("|")]
        if len(parts) == len(header):
            rows.append(dict(zip(header, parts)))
        i += 1
    return header, rows


def parse_summary(summary_path: Path) -> dict[str, Any]:
    lines = summary_path.read_text(encoding="utf-8-sig").splitlines()

    param_idx = next(
        (i + 1 for i, l in enumerate(lines) if l.startswith("CONFIG PARAMETERS")), -1
    )
    metric_idx = next(
        (i + 1 for i, l in enumerate(lines) if l.startswith("CONFIG LEADERBOARD")), -1
    )
    verif_idx = next(
        (i + 1 for i, l in enumerate(lines) if "STRATEGY VERIFICATION" in l), -1
    )
    if param_idx < 0 or metric_idx < 0 or verif_idx < 0:
        raise ValueError(f"Could not locate all 3 tables in {summary_path}")

    _, param_rows = parse_pipe_table(lines, param_idx)
    _, metric_rows = parse_pipe_table(lines, metric_idx)

    verif_by_rank: dict[int, dict[str, Any]] = {}
    for line in lines[verif_idx:]:
        m = VERIF_ROW_RE.match(line)
        if not m:
            if line.strip().startswith("Verdicts:"):
                break
            continue
        rank_num = int(m.group(1))
        tier = m.group(2)
        if tier != "0%":
            continue
        tokens = m.group(3).split()
        # Expected trailing columns: IS, OOS, Retention, MaxDD, Drag/Tail, Neighbors, Verdict
        if len(tokens) < 7:
            continue
        drag_tail_str = tokens[-3]
        neighbors_str = tokens[-2]
        verdict_str = tokens[-1]
        drag_parts = drag_tail_str.split("/")
        drag_pct = parse_pct(drag_parts[0]) if len(drag_parts) >= 1 else None
        tail_drag_pct = parse_pct(drag_parts[1]) if len(drag_parts) >= 2 else None
        neighbors_pct = parse_pct(neighbors_str)
        verif_by_rank[rank_num] = {
            "drag_tail_raw": drag_tail_str,
            "drag_pct": drag_pct,
            "tail_drag_pct": tail_drag_pct,
            "neighbors_pct": neighbors_pct,
            "verdict": verdict_str,
        }

    metric_by_cfg = {r["Config"]: r for r in metric_rows}
    configs: list[dict[str, Any]] = []
    for idx, pr in enumerate(param_rows, start=1):
        cfg_id = pr["Config"]
        mr = metric_by_cfg.get(cfg_id)
        if mr is None:
            raise ValueError(f"Missing metric row for {cfg_id} in {summary_path}")
        net0_m = MONEY_PCT_RE.search(mr.get("Net @ 0% Rebate", ""))
        net3_m = MONEY_PCT_RE.search(mr.get("Net @ 3% Rebate", ""))
        if not net0_m:
            raise ValueError(f"Cannot parse Net @ 0% Rebate '{mr.get('Net @ 0% Rebate')}'")
        net0_usd = parse_money(net0_m.group(1))
        roi0_pct = parse_pct(net0_m.group(2))
        net3_usd = parse_money(net3_m.group(1)) if net3_m else None
        roi3_pct = parse_pct(net3_m.group(2)) if net3_m else None
        win_pct = parse_pct(mr.get("Win", ""))
        deployed_usd = parse_money(mr["Deployed"]) if mr.get("Deployed") else None
        pairs = float(mr["Pairs"]) if mr.get("Pairs") else None
        end_equity = (
            parse_money(mr["End Equity"])
            if "End Equity" in mr and mr["End Equity"] not in ("", "n/a")
            else None
        )
        verif = verif_by_rank.get(idx, {})
        configs.append(
            {
                "rank": idx,
                "config_id": cfg_id,
                "params": {k: v for k, v in pr.items() if k not in ("Rank", "Config")},
                "deployed_usd": deployed_usd,
                "pairs": pairs,
                "win_pct": win_pct,
                "net0_usd": net0_usd,
                "roi0_pct": roi0_pct,
                "net3_usd": net3_usd,
                "roi3_pct": roi3_pct,
                "end_equity_usd": end_equity,
                "drag_tail_raw": verif.get("drag_tail_raw", "n/a"),
                "drag_pct": verif.get("drag_pct"),
                "tail_drag_pct": verif.get("tail_drag_pct"),
                "neighbors_pct": verif.get("neighbors_pct"),
                "verdict": verif.get("verdict", "N/A"),
            }
        )

    return {"configs": configs}


def normalize_table_val(axis_name: str, raw: str) -> str:
    s = raw.strip()
    if axis_name == "bankrolls":
        # "small ($100)" -> "small"
        if " (" in s:
            return s.split(" (", 1)[0].strip()
        return s.lstrip("$")
    if s.startswith("$"):
        # Money formatted like $0.08 or $0.65 or $300.00 -> compare nicely
        num_str = s[1:].replace(",", "")
        try:
            f = float(num_str)
            if axis_name in {"cross_losses", "toxic_entry_spreads", "toxic_entry_usd_flows", "leg1_max_notionals", "leg2_profit_cross_edges"}:
                return str(int(round(f * 1_000_000)))
            return f"{f:g}"
        except ValueError:
            return s
    if s.endswith("s") and axis_name in {"entry_delays", "entry_cutoffs", "leg2_profit_cross_max_taus"}:
        return s[:-1]
    if s.endswith("ms") and axis_name in {"toxic_entry_flow_windows"}:
        return s[:-2]
    if s.endswith("sh") and axis_name == "toxic_entry_flat_tols":
        try:
            return str(int(round(float(s[:-2]) * 1_000_000)))
        except ValueError:
            return s
    return s


def sort_axis_key(axis_name: str, val: str) -> tuple[int, float, str]:
    low = val.lower()
    if low in {"off", "none", "false", "on-crosses-book"}:
        return (0, 0.0, low)
    if low == "true" or low == "always":
        return (2, 1.0, low)
    tier_map = {"small": 100.0, "medium": 500.0, "large": 1000.0}
    if low in tier_map:
        return (1, tier_map[low], low)
    try:
        return (1, float(val), low)
    except ValueError:
        return (3, 0.0, low)


def classify_direction(ordered_means: list[tuple[str, float]]) -> str:
    if len(ordered_means) < 2:
        return "single-value"
    vals = [m for _, m in ordered_means]
    spread = max(vals) - min(vals)
    if spread < 0.015:
        return "flat / mixed (within noise)"
    if len(vals) == 2:
        return "higher/enabling improves" if vals[1] > vals[0] else "lower/disabling improves"
    diffs = [vals[i + 1] - vals[i] for i in range(len(vals) - 1)]
    if all(d >= -0.01 for d in diffs) and vals[-1] > vals[0] + 0.015:
        return "higher improves"
    if all(d <= 0.01 for d in diffs) and vals[0] > vals[-1] + 0.015:
        return "lower improves"
    peak_idx = vals.index(max(vals))
    if 0 < peak_idx < len(vals) - 1:
        return f"peaked at {ordered_means[peak_idx][0]} (interior)"
    if peak_idx == 0:
        return "peaks at lowest / off"
    if peak_idx == len(vals) - 1:
        return "peaks at highest"
    return "non-monotonic / mixed"


def analyze_axes(
    swept_axes: dict[str, list[str]],
    configs: list[dict[str, Any]],
    windows: int,
    baseline: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    base_net0_w = baseline["net0_per_w"] if baseline else None
    base_drag = baseline.get("drag_pct") if baseline else None
    base_tail = baseline.get("tail_drag_pct") if baseline else None

    for axis_name, tested_raw in swept_axes.items():
        col_name = AXIS_TO_COL.get(axis_name)
        if not col_name or not configs or col_name not in configs[0]["params"]:
            continue

        grouped: dict[str, list[dict[str, Any]]] = {}
        for cfg in configs:
            raw_v = cfg["params"][col_name]
            norm_v = normalize_table_val(axis_name, raw_v)
            grouped.setdefault(norm_v, []).append(cfg)

        if len(grouped) < 1:
            continue

        ordered_keys = sorted(grouped.keys(), key=lambda k: sort_axis_key(axis_name, k))
        curve: list[dict[str, Any]] = []
        for k in ordered_keys:
            rows = grouped[k]
            mean_net0_w = sum(r["net0_usd"] / windows for r in rows) / len(rows)
            best_row = max(rows, key=lambda r: r["net0_usd"])
            best_net0_w = best_row["net0_usd"] / windows
            rois = [r["roi0_pct"] for r in rows if r["roi0_pct"] is not None]
            drags = [r["drag_pct"] for r in rows if r["drag_pct"] is not None]
            tails = [r["tail_drag_pct"] for r in rows if r["tail_drag_pct"] is not None]
            nbrs = [r["neighbors_pct"] for r in rows if r["neighbors_pct"] is not None]
            curve.append(
                {
                    "value": k,
                    "count": len(rows),
                    "mean_net0_w": round(mean_net0_w, 4),
                    "best_net0_w": round(best_net0_w, 4),
                    "mean_roi_pct": round(sum(rois) / len(rois), 2) if rois else None,
                    "mean_drag_pct": round(sum(drags) / len(drags), 1) if drags else None,
                    "mean_tail_pct": round(sum(tails) / len(tails), 1) if tails else None,
                    "mean_nbr_pct": round(sum(nbrs) / len(nbrs), 1) if nbrs else None,
                }
            )

        best_by_mean = max(curve, key=lambda x: x["mean_net0_w"])
        best_by_peak = max(curve, key=lambda x: x["best_net0_w"])
        default_val = AXIS_DEFAULTS.get(axis_name)
        default_entry = next((c for c in curve if c["value"] == default_val), None)

        ref_net0_w = (
            default_entry["mean_net0_w"]
            if default_entry is not None
            else (base_net0_w if base_net0_w is not None else min(c["mean_net0_w"] for c in curve))
        )
        delta_vs_ref = best_by_mean["mean_net0_w"] - ref_net0_w
        peak_delta_vs_base = (
            (best_by_peak["best_net0_w"] - base_net0_w) if base_net0_w is not None else delta_vs_ref
        )

        # Plateau: values whose mean_net0_w is within PLATEAU_TOL_PER_W of best mean_net0_w
        plateau_vals = [
            c["value"]
            for c in curve
            if (best_by_mean["mean_net0_w"] - c["mean_net0_w"]) <= PLATEAU_TOL_PER_W
        ]

        # Risk/tail control check
        drag_drop = 0.0
        tail_drop = 0.0
        if base_drag is not None and best_by_mean["mean_drag_pct"] is not None:
            drag_drop = base_drag - best_by_mean["mean_drag_pct"]
        elif default_entry and default_entry["mean_drag_pct"] is not None and best_by_mean["mean_drag_pct"] is not None:
            drag_drop = default_entry["mean_drag_pct"] - best_by_mean["mean_drag_pct"]
        if base_tail is not None and best_by_mean["mean_tail_pct"] is not None:
            tail_drop = base_tail - best_by_mean["mean_tail_pct"]
        elif default_entry and default_entry["mean_tail_pct"] is not None and best_by_mean["mean_tail_pct"] is not None:
            tail_drop = default_entry["mean_tail_pct"] - best_by_mean["mean_tail_pct"]

        if len(curve) == 1:
            materiality = "FIXED (single-value)"
            sweet_spot = ", ".join(plateau_vals)
        elif delta_vs_ref >= NOISE_BAR_PER_W:
            materiality = "MATERIAL (>= +$0.03/w)"
            sweet_spot = ", ".join(plateau_vals)
        elif (drag_drop >= RISK_CONTROL_DRAG_IMPROVEMENT_PP or tail_drop >= RISK_CONTROL_DRAG_IMPROVEMENT_PP) and delta_vs_ref >= -NOISE_BAR_PER_W:
            materiality = f"RISK/TAIL CONTROL (-{max(drag_drop, tail_drop):.0f}pp drag)"
            sweet_spot = ", ".join(plateau_vals)
        else:
            materiality = "NON-MATERIAL (< $0.03/w noise)"
            sweet_spot = f"keep default ({default_val})" if default_val else ", ".join(plateau_vals)

        direction = classify_direction([(c["value"], c["mean_net0_w"]) for c in curve])
        findings.append(
            {
                "axis": axis_name,
                "column": col_name,
                "tested_values": [c["value"] for c in curve],
                "curve": curve,
                "best_mean_value": best_by_mean["value"],
                "best_mean_net0_w": best_by_mean["mean_net0_w"],
                "best_peak_value": best_by_peak["value"],
                "best_peak_net0_w": best_by_peak["best_net0_w"],
                "delta_vs_ref_per_w": round(delta_vs_ref, 4),
                "direction": direction,
                "plateau": plateau_vals,
                "materiality": materiality,
                "candidate_sweet_spot": sweet_spot,
            }
        )
    return findings


def is_defaults_config(cfg: dict[str, Any]) -> bool:
    p = cfg["params"]
    return (
        p.get("Bankroll", "off") == "off"
        and p.get("Gamma") == "0.12"
        and p.get("Variance") == "true"
        and p.get("Min Ticks") == "1"
        and p.get("Cross Loss") == "$0.08"
        and p.get("Entry Prob") == "0.8"
        and p.get("Entry Price") == "$0.65"
        and p.get("Threshold") == "$0.015"
        and p.get("Window Ms") == "1000"
        and p.get("Cooldown Ms") == "1000"
        and p.get("Direction") == "true"
        and p.get("Hedge Skew") == "1"
        and p.get("Tier 1 Cap") == "true"
        and p.get("T1 Trigger") == "off"
        and p.get("Entry Delay") == "15s"
        and p.get("Entry Cut") == "120s"
        and p.get("Fee Floor", "false") == "false"
        and p.get("Hysteresis", "0.25") == "0.25"
        and p.get("Toxic Spr", "off") == "off"
        and p.get("Toxic USD", "off") == "off"
        and p.get("Leg1 Cap", "off") == "off"
        and p.get("L2 Edge", "off") == "off"
    )


def format_md_entry(entry: dict[str, Any]) -> str:
    lines: list[str] = []
    sample = entry["sample"]
    session = entry["session"]
    lines.append(f"## {entry['sweep_id']}")
    lines.append("")
    lines.append(
        f"- **Completed UTC:** `{entry['completed_utc']}` | **Sweep Dir:** `{entry['sweep_dir']}`"
    )
    lines.append(
        f"- **Sample:** `{entry['windows']}w` (`{sample.get('split')}`, `{sample.get('mode')}`, seed `{sample.get('seed')}`, workers `{entry['workers']}`, `G1-G4={ 'DEFERRED' if sample.get('defer_order_gates') else 'ACTIVE' }`, forward omitted)"
    )
    session_bits = [
        f"VMax=${session.get('v_max')}",
        f"Base={session.get('base_size')}sh",
        f"MaxPair={session.get('max_combined_bid_micro')}",
        f"Decay={session.get('queue_decay')}",
    ]
    if "kelly_hard_cap" in entry:
        session_bits.append(f"KellyHardCap=${entry['kelly_hard_cap']}")
    if "kelly_slice_alpha" in entry:
        session_bits.append(f"KellySliceAlpha={entry['kelly_slice_alpha']}")
    lines.append(f"- **Session:** {', '.join(f'`{b}`' for b in session_bits)}")
    if entry.get("baseline_ref"):
        b = entry["baseline_ref"]
        lines.append(
            f"- **DEFAULTS Baseline Ref (`{b['sweep_id']}`):** `Net0=${b['net0_usd']:+.2f}` (`${b['net0_per_w']:+.4f}/w`), `ROI={b['roi0_pct']}%`, `Drag={b.get('drag_pct')}%/{b.get('tail_drag_pct')}%`"
        )
    if entry.get("notes"):
        lines.append(f"- **Notes:** {entry['notes']}")
    lines.append("")

    # Top configs table (up to top 5)
    swept_cols = [AXIS_TO_COL[ax] for ax in entry["swept_axes"] if ax in AXIS_TO_COL]
    has_equity = any(c.get("end_equity_usd") is not None for c in entry["top_configs"])
    headers = ["Rank", "Config"] + swept_cols + ["Net0", "Net0/w", "Δ/w vs Base", "ROI%", "Drag/Tail", "G6 Nbrs", "Verdict"]
    if has_equity:
        headers.append("End Equity")
    lines.append("| " + " | ".join(headers) + " |")
    lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
    base_per_w = entry["baseline_ref"]["net0_per_w"] if entry.get("baseline_ref") else None
    for c in entry["top_configs"]:
        net0_w = c["net0_usd"] / entry["windows"]
        delta_str = f"{(net0_w - base_per_w):+.4f}" if base_per_w is not None else "n/a"
        roi_str = f"{c['roi0_pct']:+.2f}%" if c["roi0_pct"] is not None else "n/a"
        nbr_str = f"{c['neighbors_pct']:.0f}%" if c["neighbors_pct"] is not None else "n/a"
        row = (
            [str(c["rank"]), c["config_id"]]
            + [c["params"].get(col, "-") for col in swept_cols]
            + [
                f"${c['net0_usd']:+.2f}",
                f"${net0_w:+.4f}",
                delta_str,
                roi_str,
                c["drag_tail_raw"],
                nbr_str,
                c["verdict"],
            ]
        )
        if has_equity:
            eq = c.get("end_equity_usd")
            row.append(f"${eq:.2f}" if eq is not None else "n/a")
        lines.append("| " + " | ".join(row) + " |")
    lines.append("")

    if entry["directional_findings"]:
        lines.append("### Directional Effects & Candidate Sweet Spots")
        lines.append("")
        lines.append("| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for f in entry["directional_findings"]:
            curve_str = "; ".join(f"{pt['value']}: ${pt['mean_net0_w']:+.3f}/w" for pt in f["curve"])
            lines.append(
                f"| `{f['axis']}` | {', '.join(f['tested_values'])} | {curve_str} | {f['direction']} | {', '.join(f['plateau'])} | {f['materiality']} | `{f['candidate_sweet_spot']}` |"
            )
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sweep-id", required=True)
    ap.add_argument("--sweep-dir", required=True)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--ledger-md", required=True)
    ap.add_argument("--ledger-jsonl", required=True)
    ap.add_argument("--baseline-json", required=True)
    ap.add_argument("--notes", default="")
    args = ap.parse_args()

    sweep_dir = Path(args.sweep_dir)
    record_path = sweep_dir / "sweep-run-record.json"
    summary_path = sweep_dir / "summary.txt"
    manifest_path = sweep_dir / "sweep-manifest.json"
    ledger_md_path = Path(args.ledger_md)
    ledger_jsonl_path = Path(args.ledger_jsonl)
    baseline_path = Path(args.baseline_json)

    ledger_jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    ledger_md_path.parent.mkdir(parents=True, exist_ok=True)
    baseline_path.parent.mkdir(parents=True, exist_ok=True)

    if ledger_jsonl_path.exists():
        for raw_line in ledger_jsonl_path.read_text(encoding="utf-8-sig").splitlines():
            if not raw_line.strip():
                continue
            try:
                existing = json.loads(raw_line)
                if existing.get("sweep_id") == args.sweep_id:
                    md_header = f"## {args.sweep_id}"
                    md_text = ledger_md_path.read_text(encoding="utf-8") if ledger_md_path.exists() else ""
                    if md_header not in md_text:
                        if not ledger_md_path.exists():
                            ledger_md_path.write_text(
                                "# Stage 1 Split A Tournament — Persistent Directional Ledger\n\n"
                                "Append-only log of `300w` stratified Split A sweeps (`seed=42`, `primary`, chronological order, forward windows omitted, `G1-G4=DEFERRED`, `QueueDecay=conservative`).\n"
                                f"Materiality bar: `>= +$0.03/w` (`~$9.00` on `300w`) unless reducing `G5` Drag/Tail by `>= 5pp` without hurting Net0.\n\n",
                                encoding="utf-8",
                            )
                        with ledger_md_path.open("a", encoding="utf-8") as fh:
                            fh.write(format_md_entry(existing))
                        print(f"[REPAIRED] Appended missing Markdown section for '{args.sweep_id}'")
                    print(f"[SKIP] sweep_id '{args.sweep_id}' already logged in {ledger_jsonl_path}")
                    return 0
            except json.JSONDecodeError:
                continue

    run_record = json.loads(record_path.read_text(encoding="utf-8-sig"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig")) if manifest_path.exists() else {}
    parsed = parse_summary(summary_path)
    windows = int(run_record["windows"])
    configs = parsed["configs"]

    baseline = json.loads(baseline_path.read_text(encoding="utf-8-sig")) if baseline_path.exists() else None
    sess = run_record.get("session", {})
    is_default_session = (
        sess.get("v_max") == 50
        and sess.get("base_size") == 20
        and sess.get("max_combined_bid_micro") == 980000
        and sess.get("queue_decay") == "conservative"
    )
    if is_default_session:
        for cfg in configs:
            if is_defaults_config(cfg):
                baseline = {
                    "sweep_id": args.sweep_id,
                    "windows": windows,
                    "seed": run_record.get("sample", {}).get("seed"),
                    "net0_usd": cfg["net0_usd"],
                    "net0_per_w": round(cfg["net0_usd"] / windows, 6),
                    "roi0_pct": cfg["roi0_pct"],
                    "drag_pct": cfg["drag_pct"],
                    "tail_drag_pct": cfg["tail_drag_pct"],
                    "win_pct": cfg["win_pct"],
                }
                tmp_b = baseline_path.with_suffix(".json.tmp")
                tmp_b.write_text(json.dumps(baseline, indent=2), encoding="utf-8")
                os.replace(tmp_b, baseline_path)
                break

    swept_axes = run_record.get("swept_axes", {})
    findings = analyze_axes(swept_axes, configs, windows, baseline)

    entry: dict[str, Any] = {
        "sweep_id": args.sweep_id,
        "completed_utc": run_record.get("completed_utc"),
        "sweep_dir": str(sweep_dir),
        "stage_hint": run_record.get("stage_hint"),
        "windows": windows,
        "captures": run_record.get("captures"),
        "configs_run": run_record.get("configs_run"),
        "workers": args.workers,
        "sample": run_record.get("sample", {}),
        "session": run_record.get("session", {}),
        "swept_axes": swept_axes,
        "baseline_ref": baseline,
        "top_configs": configs[:5],
        "all_configs": configs,
        "directional_findings": findings,
        "notes": args.notes,
    }
    if "kelly_hard_cap" in manifest:
        entry["kelly_hard_cap"] = manifest["kelly_hard_cap"]
    if "kelly_slice_alpha" in manifest:
        entry["kelly_slice_alpha"] = manifest["kelly_slice_alpha"]

    with ledger_jsonl_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")

    if not ledger_md_path.exists():
        ledger_md_path.write_text(
            "# Stage 1 Split A Tournament — Persistent Directional Ledger\n\n"
            "Append-only log of `300w` stratified Split A sweeps (`seed=42`, `primary`, chronological order, forward windows omitted, `G1-G4=DEFERRED`, `QueueDecay=conservative`).\n"
            f"Materiality bar: `>= +$0.03/w` (`~$9.00` on `300w`) unless reducing `G5` Drag/Tail by `>= 5pp` without hurting Net0.\n\n",
            encoding="utf-8",
        )

    with ledger_md_path.open("a", encoding="utf-8") as fh:
        fh.write(format_md_entry(entry))

    print(f"[OK] Appended directional analysis for '{args.sweep_id}' ({len(findings)} axes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
