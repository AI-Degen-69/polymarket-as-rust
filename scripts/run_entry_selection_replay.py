#!/usr/bin/env python3
"""Causal L2 replay runner for entry-selection toxicity gate evaluation.

Runs `poly-as lifecycle --source replay` across the 21 validated Development
captures (fail-closed via `dev_dataset_guard.py`) in isolated subprocesses with
`POLY_*` environment variables stripped, and verifies Config #6 baseline
micro-USDC parity before comparing candidate entry-selection modes.
"""

from __future__ import annotations

import argparse
import concurrent.futures
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from typing import Any

from dev_dataset_guard import (
    DEFAULT_MANIFEST_PATH,
    DatasetGuardError,
    load_dev_manifest,
    resolve_logs_path,
    validate_raw_captures,
)


MICRO_PER_USD = 1_000_000
FIVE_SHARES_MICRO = 5_000_000

CONFIG6_EXPECTED_BASELINE: dict[str, int] = {
    "windows": 241,
    "fills": 351,
    "merges": 255,
    "flattens": 0,
    "taker_fills": 0,
    "fees_micro": 0,
    "merge_micro": 65_241_500,
    "settle_micro": -33_560_700,
    "unreal_micro": 1_605_600,
    "realized_micro": 31_680_800,
    "net_micro": 33_286_400,
}

# Exact PR #80 / signal-script target and control windows keyed by market slug.
TARGET_SLUGS = (
    ("T#15", "btc-updown-5m-1795362900"),
    ("T#86", "btc-updown-5m-1795517100"),
    ("T#227", "btc-updown-5m-1795654500"),
    ("T#238", "btc-updown-5m-1795657800"),
    ("M#123", "btc-updown-5m-1795534800"),
)
CONTROL_SLUGS = (
    ("C#29", "btc-updown-5m-1795389600"),
    ("C#33", "btc-updown-5m-1795390800"),
    ("C#66", "btc-updown-5m-1795449300"),
    ("C#81", "btc-updown-5m-1795515600"),
    ("C#176", "btc-updown-5m-1795559100"),
)
CAP21_STEM = "26-11_00-50-00Z_1h14m59s_15w"


@dataclass(frozen=True)
class VariantSpec:
    name: str
    extra_args: tuple[str, ...]


VARIANTS: dict[str, VariantSpec] = {
    "baseline": VariantSpec(name="baseline", extra_args=()),
    "cand_a_admit": VariantSpec(
        name="cand_a_admit",
        extra_args=(
            "--exp-entry-toxic-spread-micro",
            "30000",
            "--exp-entry-toxic-flow-window-ms",
            "5000",
            "--exp-entry-toxic-mode",
            "admit",
        ),
    ),
    "cand_b_admit_cancel": VariantSpec(
        name="cand_b_admit_cancel",
        extra_args=(
            "--exp-entry-toxic-spread-micro",
            "30000",
            "--exp-entry-toxic-flow-window-ms",
            "5000",
            "--exp-entry-toxic-mode",
            "admit-cancel",
        ),
    ),
    "abl_2c_5s": VariantSpec(
        name="abl_2c_5s",
        extra_args=(
            "--exp-entry-toxic-spread-micro",
            "20000",
            "--exp-entry-toxic-flow-window-ms",
            "5000",
            "--exp-entry-toxic-mode",
            "admit-cancel",
        ),
    ),
    "abl_4c_5s": VariantSpec(
        name="abl_4c_5s",
        extra_args=(
            "--exp-entry-toxic-spread-micro",
            "40000",
            "--exp-entry-toxic-flow-window-ms",
            "5000",
            "--exp-entry-toxic-mode",
            "admit-cancel",
        ),
    ),
    "abl_3c_3s": VariantSpec(
        name="abl_3c_3s",
        extra_args=(
            "--exp-entry-toxic-spread-micro",
            "30000",
            "--exp-entry-toxic-flow-window-ms",
            "3000",
            "--exp-entry-toxic-mode",
            "admit-cancel",
        ),
    ),
    "abl_3c_10s": VariantSpec(
        name="abl_3c_10s",
        extra_args=(
            "--exp-entry-toxic-spread-micro",
            "30000",
            "--exp-entry-toxic-flow-window-ms",
            "10000",
            "--exp-entry-toxic-mode",
            "admit-cancel",
        ),
    ),
}


def fmt_usd(micro: int) -> str:
    sign = "-" if micro < 0 else "+"
    return f"{sign}${abs(micro) / MICRO_PER_USD:.4f}"


def fmt_usd_plain(micro: int) -> str:
    return f"${micro / MICRO_PER_USD:+.4f}"


def build_base_cli_args(input_path: Path, jsonl_path: Path) -> list[str]:
    return [
        "lifecycle",
        "--source",
        "replay",
        "--input",
        str(input_path),
        "--jsonl",
        str(jsonl_path),
        "--display",
        "stream",
        "--v-max",
        "50",
        "--base-size",
        "20",
        "--latency-ms",
        "40",
        "--queue-decay",
        "conservative",
        "--gamma",
        "0.12",
        "--include-variance-spread",
        "true",
        "--min-spread-ticks",
        "1",
        "--max-combined-bid-micro",
        "980000",
        "--max-cross-tick-loss-micro",
        "80000",
        "--max-entry-prob",
        "0.8",
        "--max-entry-price",
        "0.65",
        "--lead-lag-threshold",
        "0.015",
        "--lead-lag-window-ms",
        "1000",
        "--lead-lag-cooldown-ms",
        "1000",
        "--lead-lag-directional",
        "true",
        "--hedge-skew-mult",
        "1",
        "--cap-tier1-hedge",
        "true",
        "--tier1-hedge-trigger-price",
        "off",
        "--entry-open-delay-secs",
        "15",
        "--entry-cutoff-secs",
        "120",
        "--source-filter",
        "all",
        "--min-book-quality",
        "any",
    ]


def clean_subprocess_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.startswith("POLY_")}


def parse_and_reconcile_jsonl(jsonl_path: Path, stem: str, variant: str) -> dict[str, Any]:
    windows: list[dict[str, Any]] = []
    merges: list[dict[str, Any]] = []
    fills: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []
    cancels_entry_toxic = 0

    with jsonl_path.open("r", encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, 1):
            raw = raw.strip()
            if not raw:
                continue
            try:
                rec = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise RuntimeError(
                    f"[{variant}:{stem}] invalid JSON on line {line_no}: {exc}"
                ) from exc
            ev = rec.get("event")
            payload = rec.get("payload") or {}
            if ev == "window_end":
                windows.append(payload)
            elif ev == "merge":
                merges.append(payload)
            elif ev == "fill":
                fills.append(payload)
            elif ev == "summary":
                summaries.append(payload)
            elif ev == "order_action":
                action = payload.get("action")
                if isinstance(action, dict) and "Cancel" in action:
                    reason = (action.get("Cancel") or {}).get("reason", "")
                    if "EntryToxicity" in str(reason) or "entry_toxic" in str(reason).lower():
                        cancels_entry_toxic += 1

    if len(summaries) != 1:
        raise RuntimeError(
            f"[{variant}:{stem}] expected exactly 1 summary event, got {len(summaries)}"
        )
    if not windows:
        raise RuntimeError(f"[{variant}:{stem}] expected >=1 window_end event, got 0")

    summary = summaries[0]
    win_net = sum(int(w["net_pnl_micro"]) for w in windows)
    win_real = sum(int(w["realized_pnl_micro"]) for w in windows)
    win_unreal = sum(int(w["unrealized_pnl_micro"]) for w in windows)
    win_settle = sum(int(w["settlement_pnl_delta_micro"]) for w in windows)
    win_fills = sum(int(w["fills_count"]) for w in windows)
    win_merges = sum(int(w["merges_count"]) for w in windows)
    win_flattens = sum(int(w["flattens_executed"]) for w in windows)
    win_fees = sum(int(w["fees_paid_micro"]) for w in windows)
    win_rebate = sum(int(w["estimated_rebate_micro"]) for w in windows)

    merge_gain_sum = sum(int(m["realized_gain_micro"]) for m in merges)
    pos_merge = sum(int(m["realized_gain_micro"]) for m in merges if int(m["realized_gain_micro"]) > 0)
    neg_merge = sum(int(m["realized_gain_micro"]) for m in merges if int(m["realized_gain_micro"]) < 0)
    maker_fills = sum(1 for f in fills if f.get("is_maker", True))
    taker_fills = len(fills) - maker_fills

    # Map merge gains per market_slug so each window gets exact merge breakdown.
    merge_by_slug: dict[str, dict[str, int]] = {}
    for m in merges:
        slug = str(m["market_slug"])
        slot = merge_by_slug.setdefault(slug, {"merge_micro": 0, "pos_merge_micro": 0, "neg_merge_micro": 0})
        g = int(m["realized_gain_micro"])
        slot["merge_micro"] += g
        if g > 0:
            slot["pos_merge_micro"] += g
        elif g < 0:
            slot["neg_merge_micro"] += g

    # Strict accounting reconciliation checks.
    checks = [
        ("net_pnl_micro", win_net, int(summary["net_pnl_micro"])),
        ("realized_pnl_micro", win_real, int(summary["realized_pnl_micro"])),
        ("unrealized_pnl_micro", win_unreal, int(summary["unrealized_pnl_micro"])),
        ("settlement_pnl_micro", win_settle, int(summary["settlement_pnl_micro"])),
        ("fills_count_win_vs_summary", win_fills, int(summary["fills_count"])),
        ("fills_count_ev_vs_summary", len(fills), int(summary["fills_count"])),
        ("merges_count_win_vs_summary", win_merges, int(summary["merges_count"])),
        ("merges_count_ev_vs_summary", len(merges), int(summary["merges_count"])),
        ("total_merge_gain_micro", merge_gain_sum, int(summary["total_merge_gain_micro"])),
        ("positive_merge_gain_micro", pos_merge, int(summary["positive_merge_gain_micro"])),
        ("negative_merge_loss_micro", abs(neg_merge), int(summary["negative_merge_loss_micro"])),
        ("flattens_executed", win_flattens, int(summary["flattens_executed"])),
        ("fees_paid_micro", win_fees, int(summary["fees_paid_micro"])),
        ("estimated_rebate_micro", win_rebate, int(summary["estimated_rebate_micro"])),
    ]
    for label, lhs, rhs in checks:
        if lhs != rhs:
            raise RuntimeError(
                f"[{variant}:{stem}] reconciliation mismatch on {label}: {lhs} != {rhs}"
            )

    windows_sorted = sorted(windows, key=lambda w: (int(w["window_index"]), str(w["market_slug"])))
    enriched_windows: list[dict[str, Any]] = []
    for w in windows_sorted:
        slug = str(w["market_slug"])
        ms = merge_by_slug.get(slug, {"merge_micro": 0, "pos_merge_micro": 0, "neg_merge_micro": 0})
        res_up = int(w["residual_q_up_micro"])
        res_dn = int(w["residual_q_dn_micro"])
        res_max = max(res_up, res_dn)
        enriched_windows.append(
            {
                "stem": stem,
                "day": stem[:5],
                "slug": slug,
                "cap_window_index": int(w["window_index"]),
                "complete": bool(w["complete"]),
                "winning_outcome": w.get("winning_outcome"),
                "net_micro": int(w["net_pnl_micro"]),
                "realized_micro": int(w["realized_pnl_micro"]),
                "unreal_micro": int(w["unrealized_pnl_micro"]),
                "settle_micro": int(w["settlement_pnl_delta_micro"]),
                "merge_micro": ms["merge_micro"],
                "pos_merge_micro": ms["pos_merge_micro"],
                "neg_merge_micro": ms["neg_merge_micro"],
                "fills": int(w["fills_count"]),
                "merges": int(w["merges_count"]),
                "flattens": int(w["flattens_executed"]),
                "residual_up_micro": res_up,
                "residual_dn_micro": res_dn,
                "residual_max_micro": res_max,
                "max_abs_unpaired_micro": int(w["max_abs_unpaired_micro"]),
            }
        )

    return {
        "stem": stem,
        "summary": summary,
        "windows": enriched_windows,
        "maker_fills": maker_fills,
        "taker_fills": taker_fills,
        "cancels_entry_toxic": cancels_entry_toxic,
    }


def run_single_capture(
    binary: Path,
    variant: VariantSpec,
    stem: str,
    raw_path: Path,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix=f"poly_replay_{variant.name}_{stem}_") as tmp_str:
        tmp_dir = Path(tmp_str)
        out_jsonl = tmp_dir / "replay.jsonl"
        cmd = [str(binary), *build_base_cli_args(raw_path, out_jsonl), *variant.extra_args]
        proc = subprocess.run(
            cmd,
            cwd=tmp_dir,
            env=clean_subprocess_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"[{variant.name}:{stem}] exited with {proc.returncode}\n"
                f"STDOUT tail:\n{proc.stdout[-1500:]}\nSTDERR tail:\n{proc.stderr[-1500:]}"
            )
        parsed = parse_and_reconcile_jsonl(out_jsonl, stem, variant.name)
    parsed["elapsed_secs"] = round(time.perf_counter() - t0, 3)
    return parsed


def aggregate_variant(
    variant_name: str,
    ordered_stems: list[str],
    per_capture: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    all_windows: list[dict[str, Any]] = []
    global_idx = 0
    for cap_idx, stem in enumerate(ordered_stems, 1):
        cap = per_capture[stem]
        for w in cap["windows"]:
            global_idx += 1
            entry = dict(w)
            entry["cap_idx"] = cap_idx
            entry["win_idx"] = global_idx
            all_windows.append(entry)

    def summarize_subset(win_list: list[dict[str, Any]]) -> dict[str, int | float]:
        merges_cnt = sum(w["merges"] for w in win_list)
        merge_m = sum(w["merge_micro"] for w in win_list)
        pos_m = sum(w["pos_merge_micro"] for w in win_list)
        neg_m = sum(w["neg_merge_micro"] for w in win_list)
        settle_m = sum(w["settle_micro"] for w in win_list)
        unreal_m = sum(w["unreal_micro"] for w in win_list)
        real_m = sum(w["realized_micro"] for w in win_list)
        net_m = sum(w["net_micro"] for w in win_list)
        fills_cnt = sum(w["fills"] for w in win_list)
        flattens_cnt = sum(w["flattens"] for w in win_list)
        paired_w = sum(1 for w in win_list if w["merges"] > 0)
        exposed_w = sum(
            1
            for w in win_list
            if w["complete"] and (w["residual_up_micro"] > 0 or w["residual_dn_micro"] > 0)
        )
        stranded_ge5_w = sum(
            1 for w in win_list if w["complete"] and w["residual_max_micro"] >= FIVE_SHARES_MICRO
        )
        dust_lt5_w = sum(
            1
            for w in win_list
            if w["complete"] and 0 < w["residual_max_micro"] < FIVE_SHARES_MICRO
        )
        return {
            "windows": len(win_list),
            "complete_windows": sum(1 for w in win_list if w["complete"]),
            "incomplete_windows": sum(1 for w in win_list if not w["complete"]),
            "fills": fills_cnt,
            "merges": merges_cnt,
            "flattens": flattens_cnt,
            "merge_micro": merge_m,
            "pos_merge_micro": pos_m,
            "neg_merge_micro": neg_m,
            "settle_micro": settle_m,
            "unreal_micro": unreal_m,
            "realized_micro": real_m,
            "net_micro": net_m,
            "paired_windows": paired_w,
            "settlement_exposed_windows": exposed_w,
            "stranded_ge5sh_windows": stranded_ge5_w,
            "dust_lt5sh_windows": dust_lt5_w,
        }

    totals = summarize_subset(all_windows)
    totals["maker_fills"] = sum(per_capture[s]["maker_fills"] for s in ordered_stems)
    totals["taker_fills"] = sum(per_capture[s]["taker_fills"] for s in ordered_stems)
    totals["fees_micro"] = sum(int(per_capture[s]["summary"]["fees_paid_micro"]) for s in ordered_stems)
    totals["rebate_micro"] = sum(
        int(per_capture[s]["summary"]["estimated_rebate_micro"]) for s in ordered_stems
    )
    totals["orders_submitted"] = sum(
        int(per_capture[s]["summary"]["orders_submitted"]) for s in ordered_stems
    )
    totals["orders_replaced"] = sum(
        int(per_capture[s]["summary"]["orders_replaced"]) for s in ordered_stems
    )
    totals["orders_canceled"] = sum(
        int(per_capture[s]["summary"]["orders_canceled"]) for s in ordered_stems
    )
    totals["orders_held"] = sum(int(per_capture[s]["summary"]["orders_held"]) for s in ordered_stems)
    totals["cancels_entry_toxic"] = sum(per_capture[s]["cancels_entry_toxic"] for s in ordered_stems)
    totals["max_capture_elapsed_secs"] = round(
        max(per_capture[s]["elapsed_secs"] for s in ordered_stems), 3
    )

    by_day: dict[str, dict[str, int | float]] = {}
    for day in sorted({w["day"] for w in all_windows}):
        by_day[day] = summarize_subset([w for w in all_windows if w["day"] == day])

    ex_cap21 = summarize_subset([w for w in all_windows if w["stem"] != CAP21_STEM])
    cap21_only = summarize_subset([w for w in all_windows if w["stem"] == CAP21_STEM])

    by_win_idx = {w["win_idx"]: w for w in all_windows}
    by_slug = {w["slug"]: w for w in all_windows}

    return {
        "variant": variant_name,
        "totals": totals,
        "by_day": by_day,
        "ex_cap21": ex_cap21,
        "cap21_only": cap21_only,
        "windows": all_windows,
        "by_win_idx": by_win_idx,
        "by_slug": by_slug,
    }


def verify_baseline_parity(baseline_agg: dict[str, Any]) -> None:
    t = baseline_agg["totals"]
    mismatches = []
    for k, expected in CONFIG6_EXPECTED_BASELINE.items():
        observed = int(t[k])
        if observed != expected:
            mismatches.append(f"{k}: expected={expected}, observed={observed}")
    if mismatches:
        raise RuntimeError(
            "Config #6 baseline parity FAILED:\n  " + "\n  ".join(mismatches)
        )


def print_comparison_report(results: dict[str, dict[str, Any]]) -> None:
    base = results.get("baseline")
    base_merge = int(base["totals"]["merge_micro"]) if base else 0
    base_net = int(base["totals"]["net_micro"]) if base else 0

    print("\n=== FULL-CORPUS CAUSAL L2 REPLAY COMPARISON ===")
    header = (
        f"{'Variant':<20} {'Win':>4} {'Fill':>5} {'Mrg':>4} "
        f"{'Merge$':>10} {'Ret%':>7} {'NegMrg$':>10} {'Settle$':>10} "
        f"{'Unreal$':>9} {'Real$':>10} {'Net$':>10} {'dNet$':>9} "
        f"{'Flt':>4} {'Exp':>4} {'>=5sh':>5}"
    )
    print(header)
    print("-" * len(header))
    for name, agg in results.items():
        t = agg["totals"]
        m_m = int(t["merge_micro"])
        ret_pct = (100.0 * m_m / base_merge) if base_merge else 0.0
        d_net = int(t["net_micro"]) - base_net if base else 0
        print(
            f"{name:<20} {int(t['windows']):>4} {int(t['fills']):>5} {int(t['merges']):>4} "
            f"{fmt_usd(m_m):>10} {ret_pct:>6.2f}% {fmt_usd(int(t['neg_merge_micro'])):>10} "
            f"{fmt_usd(int(t['settle_micro'])):>10} {fmt_usd(int(t['unreal_micro'])):>9} "
            f"{fmt_usd(int(t['realized_micro'])):>10} {fmt_usd(int(t['net_micro'])):>10} "
            f"{fmt_usd(d_net):>9} {int(t['flattens']):>4} "
            f"{int(t['settlement_exposed_windows']):>4} {int(t['stranded_ge5sh_windows']):>5}"
        )

    print("\n=== SUBSETS (EX-CAP #21 & PER-DAY NET$) ===")
    for name, agg in results.items():
        ex21 = agg["ex_cap21"]
        c21 = agg["cap21_only"]
        base_ex21 = int(base["ex_cap21"]["net_micro"]) if base else 0
        base_c21 = int(base["cap21_only"]["net_micro"]) if base else 0
        days_str = " ".join(
            f"{d}:{fmt_usd(int(v['net_micro']))}({int(v['fills'])}f)"
            for d, v in sorted(agg["by_day"].items())
        )
        print(
            f"{name:<20} ex21={fmt_usd(int(ex21['net_micro']))} "
            f"(d={fmt_usd(int(ex21['net_micro']) - base_ex21)}, {int(ex21['fills'])}f) | "
            f"cap21={fmt_usd(int(c21['net_micro']))} "
            f"(d={fmt_usd(int(c21['net_micro']) - base_c21)}, {int(c21['fills'])}f) | {days_str}"
        )

    if base is None:
        return

    def print_window_group(label: str, slug_items: tuple[tuple[str, str], ...]) -> None:
        print(f"\n=== {label} ===")
        for tag, slug in slug_items:
            bw = base["by_slug"].get(slug)
            if not bw:
                print(f"  {tag:<5} {slug}: not present in selected subset")
                continue
            parts = []
            for name, agg in results.items():
                vw = agg["by_slug"][slug]
                res_sh = vw["residual_max_micro"] / MICRO_PER_USD
                parts.append(
                    f"{name}: Net={fmt_usd(vw['net_micro'])} "
                    f"(M={fmt_usd(vw['merge_micro'])}, S={fmt_usd(vw['settle_micro'])}, "
                    f"f={vw['fills']}, res={res_sh:.2f}sh)"
                )
            print(f"  {tag:<5} {slug} ({bw['stem']}): " + " | ".join(parts))

    print_window_group("STRANDED TARGET WINDOWS (>=5sh) & #123", TARGET_SLUGS)
    print_window_group("SAVED-TARGET CONTROL WINDOWS", CONTROL_SLUGS)

    for name, agg in results.items():
        if name == "baseline":
            continue
        changed = []
        improved_m = 0
        hurt_m = 0
        for bw in base["windows"]:
            wid = bw["win_idx"]
            vw = agg["by_win_idx"][wid]
            d_net = vw["net_micro"] - bw["net_micro"]
            if (
                d_net != 0
                or vw["fills"] != bw["fills"]
                or vw["merges"] != bw["merges"]
                or vw["residual_up_micro"] != bw["residual_up_micro"]
                or vw["residual_dn_micro"] != bw["residual_dn_micro"]
            ):
                changed.append((wid, bw, vw, d_net))
                if d_net > 0:
                    improved_m += d_net
                elif d_net < 0:
                    hurt_m += d_net
        print(
            f"\n=== CHANGED WINDOWS: {name} ({len(changed)} windows; "
            f"gains={fmt_usd(improved_m)}, opp_cost={fmt_usd(hurt_m)}, net_delta={fmt_usd(improved_m + hurt_m)}) ==="
        )
        for wid, bw, vw, d_net in changed:
            print(
                f"  w#{wid:<3} {bw['slug']} ({bw['stem']}): "
                f"base={fmt_usd(bw['net_micro'])}({bw['fills']}f) -> "
                f"{name}={fmt_usd(vw['net_micro'])}({vw['fills']}f) | dNet={fmt_usd(d_net)}"
            )


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    default_binary = repo_root / "target" / "debug" / (
        "poly-as.exe" if sys.platform == "win32" else "poly-as"
    )

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--binary",
        type=Path,
        default=default_binary,
        help="Path to debug `poly-as` executable (never run release builds during live capture).",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST_PATH,
        help="Path to trusted 21-capture Dev manifest.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Max parallel replay subprocesses (default: 4).",
    )
    parser.add_argument(
        "--stems",
        type=str,
        default=None,
        help="Optional comma-separated subset of manifest stems (fail-closed validated).",
    )
    parser.add_argument(
        "--variants",
        type=str,
        default="baseline,cand_a_admit,cand_b_admit_cancel",
        help="Comma-separated variants to run.",
    )
    parser.add_argument(
        "--out-json",
        type=Path,
        default=None,
        help="Optional output path for full JSON results.",
    )
    args = parser.parse_args()

    if not args.binary.is_file():
        raise SystemExit(f"Replay binary not found: {args.binary}")

    variant_names = [v.strip() for v in args.variants.split(",") if v.strip()]
    unknown_variants = [v for v in variant_names if v not in VARIANTS]
    if unknown_variants:
        raise SystemExit(f"Unknown variants: {unknown_variants}; valid={list(VARIANTS)}")

    try:
        manifest = load_dev_manifest(args.manifest)
        manifest_stems = list(manifest["stems"])
        if len(manifest_stems) != 21:
            raise DatasetGuardError(f"Expected 21 stems in manifest, got {len(manifest_stems)}")

        captures_dir = resolve_logs_path("logs/captures", anchor_file=__file__)
        if args.stems:
            requested_stems = [s.strip() for s in args.stems.split(",") if s.strip()]
            require_complete = False
        else:
            requested_stems = manifest_stems
            require_complete = True

        # Fail-closed validation BEFORE opening or passing any capture to subprocesses.
        validated_paths = validate_raw_captures(
            captures_dir,
            requested_stems,
            manifest_path=args.manifest,
            verify_hashes=True,
            require_complete_set=require_complete,
        )
    except DatasetGuardError as exc:
        raise SystemExit(f"Dataset validation rejected request: {exc}") from exc

    ordered_stems = [s for s in manifest_stems if s in validated_paths]
    print(
        f"Validated {len(ordered_stems)} capture(s) against {args.manifest}. "
        f"Binary={args.binary}, workers={args.workers}, variants={variant_names}"
    )

    jobs: list[tuple[str, str, Path]] = [
        (vname, stem, validated_paths[stem])
        for vname in variant_names
        for stem in ordered_stems
    ]

    t_start = time.perf_counter()
    raw_results: dict[str, dict[str, dict[str, Any]]] = {v: {} for v in variant_names}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        future_map = {
            pool.submit(run_single_capture, args.binary, VARIANTS[vname], stem, path): (vname, stem)
            for vname, stem, path in jobs
        }
        for fut in concurrent.futures.as_completed(future_map):
            vname, stem = future_map[fut]
            res = fut.result()
            raw_results[vname][stem] = res
            print(
                f"  done [{vname:<19}] {stem} ({len(res['windows'])}w, "
                f"{res['summary']['fills_count']}f, {fmt_usd(int(res['summary']['net_pnl_micro']))}) "
                f"in {res['elapsed_secs']:.2f}s"
            )

    total_elapsed = round(time.perf_counter() - t_start, 3)
    aggregated = {
        vname: aggregate_variant(vname, ordered_stems, raw_results[vname])
        for vname in variant_names
    }

    if len(ordered_stems) == 21 and "baseline" in aggregated:
        verify_baseline_parity(aggregated["baseline"])
        print("Config #6 baseline parity check: EXACT MATCH (6/6 metrics, 0 fees, 0 flattens, 351 fills).")

    print_comparison_report(aggregated)
    print(f"\nTotal wall elapsed: {total_elapsed:.2f}s")

    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "binary": str(args.binary),
            "stems": ordered_stems,
            "total_elapsed_secs": total_elapsed,
            "results": {
                vname: {
                    "totals": agg["totals"],
                    "by_day": agg["by_day"],
                    "ex_cap21": agg["ex_cap21"],
                    "cap21_only": agg["cap21_only"],
                    "windows": agg["windows"],
                }
                for vname, agg in aggregated.items()
            },
        }
        args.out_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"Wrote JSON report: {args.out_json}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
