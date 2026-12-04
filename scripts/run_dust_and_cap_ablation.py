#!/usr/bin/env python3
"""Controlled 4-arm ablation runner for dust tolerance (|q| < 1sh) and $8 Leg-1 cap.

Enforces a strict data firewall:
- stage1-nov28-30: 276 verified pristine windows in Nov 28-30 (cross-checked with
  docs/forward-verdict-512w/windows_paired.csv so no Dec 01 UTC boundary leaks).
- stage1-dev21: 21 validated Dev captures (241 windows via data_guard.py).
- stage2-dec01-02: single-shot OOS verification requiring --arm and --confirm-single-shot.
- Dec 03+ and data/holdout-sealed/ are unconditionally rejected.

Arms are split into two stage lists so each experiment runs only its own arms.
stage1-all keeps the original four arms. stage1-notional-cap runs the control and
the $10 / $12 Leg-1 notional-cap arms from leg1-constant-notional-sizing-prereg.md.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import json
import math
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from data_guard import (
    DEFAULT_MANIFEST_PATH,
    load_dev_manifest,
    load_pristine_manifest,
    resolve_logs_path,
    validate_raw_captures,
)

REPO_ROOT = SCRIPTS_DIR.parent
DEFAULT_PRISTINE_MANIFEST = REPO_ROOT / "data" / "pristine" / "manifest.json"
DEFAULT_VERDICT_CSV = REPO_ROOT / "docs" / "forward-verdict-512w" / "windows_paired.csv"
DEFAULT_OUT_ROOT = REPO_ROOT / "logs" / "experiments" / "dust-cap-ablation"
DEFAULT_DEBUG_BINARY = REPO_ROOT / "target" / "debug" / (
    "poly-as.exe" if sys.platform == "win32" else "poly-as"
)

NOV_DATES = frozenset({"2026-11-28", "2026-11-29", "2026-11-30"})
DEC_OOS_DATES = frozenset({"2026-12-01", "2026-12-02"})
FORBIDDEN_HOLDOUT_MARKERS = (
    "holdout-sealed",
    "07-40-00Z",
    "19-25-00Z",
    "21-05-00Z",
    "22-45-00Z",
)

SENSITIVE_ENV_PREFIXES = (
    "POLY_",
    "POLYMARKET_",
    "SIGNER_",
    "CLOB_",
    "RELAYER_",
    "CHAINLINK_",
    "NEX_",
    "GAMMA_",
    "AMOY_",
    "PMDATA_",
)

ENGINE_OVERRIDE_ENV_KEYS = frozenset(
    {
        "EXECUTION_MODE",
        "DRY_RUN",
        "GASLESS_RELAYER_ENABLED",
        "POLYBOLT_ENABLED",
        "ENGINE_GAMMA",
        "MAX_NOTIONAL_PER_LEG_USD",
        "BASE_ORDER_SIZE_SHARES",
        "MIN_COMBINED_SPREAD_USD",
        "MIN_SPREAD_TICKS",
        "MAX_COMBINED_BID_USD",
        "HYSTERESIS_TICK_BUFFER",
        "VARIANCE_MODE",
        "KAPPA_MODE",
        "SG_MODE",
        "INCLUDE_VARIANCE_SPREAD",
        "ENFORCE_FEE_FLOOR",
        "MAX_CROSS_TICK_LOSS_MICRO",
        "MAX_ENTRY_PROB",
        "MAX_ENTRY_PRICE",
        "LEAD_LAG_CANCEL_THRESHOLD",
        "LEAD_LAG_WINDOW_MS",
        "LEAD_LAG_COOLDOWN_MS",
        "LEAD_LAG_DIRECTIONAL",
        "HEDGE_SKEW_MULT",
        "CAP_TIER1_REDUCING_TO_DELTA",
        "TIER1_HEDGE_TRIGGER_PRICE",
        "ENTRY_OPEN_DELAY_SECS",
        "ENTRY_CUTOFF_SECS",
        "CLOCK_DRIFT_MAX_MS",
    }
)

CONTROL_FLAGS: tuple[str, ...] = (
    "--exp-entry-toxic-spread-micro",
    "30000",
    "--exp-entry-toxic-flow-window-ms",
    "5000",
    "--exp-entry-toxic-mode",
    "admit-cancel",
)

ARMS: dict[str, tuple[str, ...]] = {
    "arm0_control": CONTROL_FLAGS,
    "arm_a_dust_1sh": CONTROL_FLAGS + ("--exp-entry-toxic-flat-tol-micro", "1000000"),
    "arm_b_cap_8usd": CONTROL_FLAGS + ("--exp-leg1-max-notional-micro", "8000000"),
    "arm_ab_combined": CONTROL_FLAGS
    + (
        "--exp-entry-toxic-flat-tol-micro",
        "1000000",
        "--exp-leg1-max-notional-micro",
        "8000000",
    ),
    # Constant-notional leg-1 sizing family (docs/experiments/
    # leg1-constant-notional-sizing-prereg.md, arms arm_a_cap_10usd / arm_b_cap_12usd).
    "arm_a_cap_10usd": CONTROL_FLAGS + ("--exp-leg1-max-notional-micro", "10000000"),
    "arm_b_cap_12usd": CONTROL_FLAGS + ("--exp-leg1-max-notional-micro", "12000000"),
}

# Parent dust/cap experiment. Frozen: do not add new arms to this list.
STAGE1_ALL_ARMS: tuple[str, ...] = (
    "arm0_control",
    "arm_a_dust_1sh",
    "arm_b_cap_8usd",
    "arm_ab_combined",
)

# Pre-registered constant-notional family. Control plus the $10 / $12 ceilings.
STAGE1_NOTIONAL_CAP_ARMS: tuple[str, ...] = (
    "arm0_control",
    "arm_a_cap_10usd",
    "arm_b_cap_12usd",
)


@dataclass(frozen=True)
class ReplayTarget:
    slug: str
    utc_date: str
    path: Path
    verified_winner: str | None = None


@dataclass(frozen=True)
class WindowRecord:
    market_slug: str
    net_pnl_micro: int
    realized_pnl_micro: int
    settled_net_pnl_micro: int
    merge_gain_micro: int
    fees_paid_micro: int
    residual_dust_shares_micro: int
    residual_stranded_shares_micro: int
    expiry_drag_micro: int
    markout_1s_bps: float | None
    markout_1s_samples: int
    complete: bool


def build_clean_subprocess_env() -> dict[str, str]:
    env = dict(os.environ)
    for key in list(env.keys()):
        if key.startswith(SENSITIVE_ENV_PREFIXES) or key in ENGINE_OVERRIDE_ENV_KEYS:
            env.pop(key, None)
    return env


def assert_path_allowed(path: Path, utc_date: str | None = None) -> None:
    norm = str(path).replace("\\", "/").lower()
    for marker in FORBIDDEN_HOLDOUT_MARKERS:
        if marker.lower() in norm:
            raise ValueError(f"Firewall violation: holdout marker '{marker}' in {path}")
    if utc_date is not None and utc_date >= "2026-12-03":
        raise ValueError(f"Firewall violation: sealed utc_date '{utc_date}' >= 2026-12-03")


def load_pristine_targets(
    allowed_dates: frozenset[str],
    manifest_path: Path = DEFAULT_PRISTINE_MANIFEST,
    verdict_csv_path: Path | None = DEFAULT_VERDICT_CSV,
) -> list[ReplayTarget]:
    if not allowed_dates.issubset(NOV_DATES | DEC_OOS_DATES):
        raise ValueError(f"Firewall violation: disallowed dates {sorted(allowed_dates)}")

    manifest = load_pristine_manifest(manifest_path)
    windows_by_slug = manifest.get("windows_by_slug", {})
    allowed_csv_slugs: set[str] | None = None
    verified_winners: dict[str, str] = {}
    if verdict_csv_path is not None:
        if not verdict_csv_path.is_file():
            raise FileNotFoundError(f"Verdict CSV not found: {verdict_csv_path}")
        allowed_csv_slugs = set()
        with verdict_csv_path.open("r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                if (
                    row.get("used_in_verdict", "").lower() == "true"
                    and row.get("utc_date") in allowed_dates
                ):
                    slug = row["market_slug"]
                    allowed_csv_slugs.add(slug)
                    winner = row.get("winning_outcome", "").strip()
                    if winner in ("Up", "Down"):
                        verified_winners[slug] = winner

    pristine_dir = manifest_path.parent
    targets: list[ReplayTarget] = []
    for slug, entry in sorted(windows_by_slug.items()):
        utc_date = str(entry.get("utc_date", ""))
        if utc_date not in allowed_dates:
            continue
        if allowed_csv_slugs is not None and slug not in allowed_csv_slugs:
            continue
        fpath = pristine_dir / str(entry["filename"])
        assert_path_allowed(fpath, utc_date)
        targets.append(
            ReplayTarget(
                slug=slug,
                utc_date=utc_date,
                path=fpath,
                verified_winner=verified_winners.get(slug),
            )
        )
    return targets


def load_dev21_targets(manifest_path: Path = DEFAULT_MANIFEST_PATH) -> list[ReplayTarget]:
    manifest = load_dev_manifest(manifest_path)
    stems = list(manifest["stems"])
    captures_dir = resolve_logs_path("logs/captures")
    validated_paths = validate_raw_captures(
        captures_dir,
        stems,
        manifest_path=manifest_path,
        verify_hashes=True,
    )
    targets: list[ReplayTarget] = []
    for stem, fpath in validated_paths.items():
        assert_path_allowed(fpath)
        targets.append(
            ReplayTarget(
                slug=stem,
                utc_date="dev21",
                path=fpath,
            )
        )
    return targets


def build_replay_command(
    binary: Path,
    input_path: Path,
    jsonl_out: Path,
    arm: str,
) -> list[str]:
    if arm not in ARMS:
        raise ValueError(f"Unknown arm '{arm}'; expected one of {sorted(ARMS)}")
    return [
        str(binary),
        "lifecycle",
        "--source",
        "replay",
        "--display",
        "raw",
        "--input",
        str(input_path),
        "--candidate-id",
        arm,
        "--jsonl",
        str(jsonl_out),
        *ARMS[arm],
    ]


def infer_terminal_winner_from_capture(capture_path: Path) -> str | None:
    """Read tail events of a 1w pristine capture to infer terminal Up vs Down winner."""
    last_up: int | None = None
    last_dn: int | None = None
    file_size = capture_path.stat().st_size
    read_start = max(0, file_size - 256 * 1024)
    with capture_path.open("rb") as fh:
        fh.seek(read_start)
        if read_start > 0:
            fh.readline()
        for raw in fh:
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            ev = obj.get("event")
            pl = obj.get("payload", {})
            if ev == "poly_bba":
                bba = pl.get("BestBidAsk", pl)
                out = bba.get("outcome")
                bid = bba.get("best_bid") or 0
                ask = bba.get("best_ask") or 1_000_000
                mid = (bid + ask) // 2
                if out == "Up":
                    last_up = mid
                elif out == "Down":
                    last_dn = mid
            elif ev == "poly_price_change":
                pc = pl.get("PriceChange", pl)
                out = pc.get("outcome")
                bid = pc.get("best_bid") or 0
                ask = pc.get("best_ask") or 1_000_000
                mid = (bid + ask) // 2
                if out == "Up":
                    last_up = mid
                elif out == "Down":
                    last_dn = mid
    if last_up is not None and last_dn is not None:
        if last_up == last_dn:
            return None
        return "Up" if last_up > last_dn else "Down"
    if last_up is not None:
        if last_up == 500_000:
            return None
        return "Up" if last_up > 500_000 else "Down"
    if last_dn is not None:
        if last_dn == 500_000:
            return None
        return "Down" if last_dn > 500_000 else "Up"
    return None


def parse_replay_windows(
    jsonl_path: Path,
    terminal_winner: str | None = None,
) -> list[WindowRecord]:
    records: list[WindowRecord] = []
    buy_cost_micro = 0
    sell_proceeds_micro = 0
    with jsonl_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            obj = json.loads(line)
            ev = obj.get("event")
            pl = obj.get("payload", {})
            if ev == "fill":
                notional = (
                    int(pl.get("filled_shares_micro", 0)) * int(pl.get("price_micro", 0))
                ) // 1_000_000
                if str(pl.get("side", "BUY")).upper() == "BUY":
                    buy_cost_micro += notional
                else:
                    sell_proceeds_micro += notional
                continue
            if ev == "flatten":
                notional = (
                    int(pl.get("size_micro", 0)) * int(pl.get("price_micro", 0))
                ) // 1_000_000
                if str(pl.get("side", "")).upper() == "BUY":
                    buy_cost_micro += notional
                else:
                    sell_proceeds_micro += notional
                continue
            if ev != "window_end":
                continue
            complete = bool(pl.get("complete", False))
            realized = int(pl.get("realized_pnl_micro", 0))
            net = int(pl.get("net_pnl_micro", 0))
            q_up = int(pl.get("residual_q_up_micro", 0))
            q_dn = int(pl.get("residual_q_dn_micro", 0))
            if complete or terminal_winner is None or (q_up == 0 and q_dn == 0):
                settled_net = net
            else:
                payout = q_up if terminal_winner == "Up" else q_dn
                total_merged = int(pl.get("total_pairs_merged_micro", 0))
                fees = int(pl.get("fees_paid_micro", 0))
                settled_net = total_merged + payout + sell_proceeds_micro - buy_cost_micro - fees
            buy_cost_micro = 0
            sell_proceeds_micro = 0
            merge_gain = int(pl.get("merge_gain_micro", 0))
            expiry_drag = max(0, merge_gain - settled_net)
            records.append(
                WindowRecord(
                    market_slug=str(pl["market_slug"]),
                    net_pnl_micro=net,
                    realized_pnl_micro=realized,
                    settled_net_pnl_micro=settled_net,
                    merge_gain_micro=merge_gain,
                    fees_paid_micro=int(pl.get("fees_paid_micro", 0)),
                    residual_dust_shares_micro=int(pl.get("residual_dust_shares_micro", 0)),
                    residual_stranded_shares_micro=int(pl.get("residual_stranded_shares_micro", 0)),
                    expiry_drag_micro=expiry_drag,
                    markout_1s_bps=(
                        float(pl["markout_1s_bps"])
                        if pl.get("markout_1s_bps") is not None
                        else None
                    ),
                    markout_1s_samples=int(pl.get("markout_1s_samples", 0)),
                    complete=complete,
                )
            )
    return records


def summarize_windows(windows: list[WindowRecord]) -> dict[str, Any]:
    n = len(windows)
    if n == 0:
        raise ValueError("Cannot summarize empty window list")
    pnls = [w.settled_net_pnl_micro for w in windows]
    total_net = sum(pnls)
    mean_net = total_net / n
    var = sum((p - mean_net) ** 2 for p in pnls) / (n - 1) if n > 1 else 0.0
    sd = math.sqrt(var)
    t_stat = (mean_net / (sd / math.sqrt(n))) if sd > 0 and n > 1 else 0.0
    stranded_loss = sum(
        w.settled_net_pnl_micro for w in windows if w.residual_stranded_shares_micro >= 5_000_000
    )
    mo_num = sum(
        (w.markout_1s_bps or 0.0) * w.markout_1s_samples
        for w in windows
        if w.markout_1s_bps is not None and w.markout_1s_samples > 0
    )
    mo_den = sum(
        w.markout_1s_samples
        for w in windows
        if w.markout_1s_bps is not None and w.markout_1s_samples > 0
    )
    return {
        "windows": n,
        "net_micro": total_net,
        "mean_micro": mean_net,
        "sd_micro": sd,
        "t_stat": t_stat,
        "worst_window_micro": min(pnls),
        "merge_gain_micro": sum(w.merge_gain_micro for w in windows),
        "stranded_loss_micro": stranded_loss,
        "expiry_drag_micro": sum(w.expiry_drag_micro for w in windows),
        "fees_micro": sum(w.fees_paid_micro for w in windows),
        "residual_dust_micro": sum(w.residual_dust_shares_micro for w in windows),
        "mo1s_bps": (mo_num / mo_den) if mo_den > 0 else 0.0,
    }


def evaluate_stage1_arm(
    nov_ctrl: list[WindowRecord],
    nov_arm: list[WindowRecord],
    dev_ctrl: list[WindowRecord],
    dev_arm: list[WindowRecord],
) -> dict[str, Any]:
    nc, na = summarize_windows(nov_ctrl), summarize_windows(nov_arm)
    dc, da = summarize_windows(dev_ctrl), summarize_windows(dev_arm)

    dnet_nov = na["net_micro"] - nc["net_micro"]
    dnet_dev = da["net_micro"] - dc["net_micro"]

    # Trim-2: remove top 2 per-window deltas on Nov 28-30.
    arm_by_slug = {w.market_slug: w.settled_net_pnl_micro for w in nov_arm}
    deltas = sorted(
        (arm_by_slug[w.market_slug] - w.settled_net_pnl_micro for w in nov_ctrl),
        reverse=True,
    )
    trim2_dnet_nov = sum(deltas[2:]) if len(deltas) > 2 else dnet_nov

    merge_ratio = (
        na["merge_gain_micro"] / nc["merge_gain_micro"]
        if nc["merge_gain_micro"] > 0
        else 1.0
    )
    dust_ratio = (
        na["residual_dust_micro"] / nc["residual_dust_micro"]
        if nc["residual_dust_micro"] > 0
        else (1.0 if na["residual_dust_micro"] == 0 else float("inf"))
    )

    gates = {
        "gate1_net_improvement": dnet_nov >= 5_000_000 and dnet_dev >= 0,
        "gate2_trim2_positive": trim2_dnet_nov > 0,
        "gate3_merge_retention_ge_90pct": merge_ratio >= 0.90,
        "gate4_tail_and_stranded": (
            na["worst_window_micro"] >= nc["worst_window_micro"]
            and na["stranded_loss_micro"] >= nc["stranded_loss_micro"]
            and na["expiry_drag_micro"] <= nc["expiry_drag_micro"]
        ),
        "gate5_execution_hygiene": (
            na["fees_micro"] == 0
            and da["fees_micro"] == 0
            and (na["mo1s_bps"] - nc["mo1s_bps"]) >= -5.0
            and dust_ratio <= 1.10
        ),
    }
    decision = "ADVANCE_TO_OOS" if all(gates.values()) else "NO_GO"
    return {
        "decision": decision,
        "gates": gates,
        "dnet_nov_micro": dnet_nov,
        "dnet_dev_micro": dnet_dev,
        "trim2_dnet_nov_micro": trim2_dnet_nov,
        "merge_ratio": merge_ratio,
        "dust_ratio": dust_ratio,
        "nov_control": nc,
        "nov_arm": na,
        "dev_control": dc,
        "dev_arm": da,
    }


def evaluate_stage2_verdict(
    oos_ctrl: list[WindowRecord],
    oos_arm: list[WindowRecord],
) -> dict[str, Any]:
    oc, oa = summarize_windows(oos_ctrl), summarize_windows(oos_arm)
    dnet = oa["net_micro"] - oc["net_micro"]
    merge_ratio = (
        oa["merge_gain_micro"] / oc["merge_gain_micro"]
        if oc["merge_gain_micro"] > 0
        else 1.0
    )
    sd_reduction = (
        (oc["sd_micro"] - oa["sd_micro"]) / oc["sd_micro"]
        if oc["sd_micro"] > 0
        else 0.0
    )

    if (
        dnet < 0
        or merge_ratio < 0.90
        or oa["worst_window_micro"] < oc["worst_window_micro"]
        or oa["fees_micro"] > 0
    ):
        verdict = "NO_GO"
    elif dnet > 0 and oa["t_stat"] > oc["t_stat"]:
        verdict = "GO"
    elif dnet >= 0 and sd_reduction >= 0.10:
        verdict = "HOLD"
    else:
        verdict = "NO_GO"

    return {
        "verdict": verdict,
        "dnet_oos_micro": dnet,
        "merge_ratio": merge_ratio,
        "sd_reduction": sd_reduction,
        "oos_control": oc,
        "oos_arm": oa,
    }


def _run_one_target(
    binary: Path,
    target: ReplayTarget,
    arm: str,
    out_dir: Path,
    clean_env: dict[str, str],
    infer_winner: bool,
) -> tuple[str, list[WindowRecord]]:
    jsonl_out = out_dir / f"{target.slug}_{arm}.jsonl"
    cmd = build_replay_command(binary, target.path, jsonl_out, arm)
    res = subprocess.run(cmd, env=clean_env, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(
            f"Replay failed ({arm} on {target.slug}): rc={res.returncode}\n{res.stderr[-800:]}"
        )
    winner = target.verified_winner
    if winner is None and infer_winner:
        winner = infer_terminal_winner_from_capture(target.path)
        if winner is None:
            raise ValueError(f"Could not infer unambiguous terminal winner for {target.slug}")
    return target.slug, parse_replay_windows(jsonl_out, terminal_winner=winner)


def run_arm_on_targets(
    binary: Path,
    targets: list[ReplayTarget],
    arm: str,
    stage_label: str,
    out_dir: Path,
    workers: int,
    infer_winner: bool,
) -> list[WindowRecord]:
    out_dir.mkdir(parents=True, exist_ok=True)
    clean_env = build_clean_subprocess_env()
    all_windows: list[WindowRecord] = []
    total = len(targets)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {
            pool.submit(_run_one_target, binary, t, arm, out_dir, clean_env, infer_winner): t
            for t in targets
        }
        for idx, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            slug, wins = fut.result()
            all_windows.extend(wins)
            print(f"[{stage_label}][{arm}] {idx}/{total} {slug} (windows={len(wins)})", flush=True)
    return all_windows


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--stage",
        choices=(
            "stage1-nov28-30",
            "stage1-dev21",
            "stage1-all",
            "stage1-notional-cap",
            "stage2-dec01-02",
        ),
        required=True,
    )
    p.add_argument("--arm", choices=tuple(ARMS.keys()), default=None)
    p.add_argument("--confirm-single-shot", action="store_true")
    p.add_argument("--binary", type=Path, default=DEFAULT_DEBUG_BINARY)
    p.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 2))
    p.add_argument("--out-root", type=Path, default=DEFAULT_OUT_ROOT)
    p.add_argument("--dry-run", action="store_true")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.stage == "stage2-dec01-02":
        if args.arm is None or args.arm == "arm0_control":
            raise SystemExit("stage2-dec01-02 requires --arm <non-control-arm>")
        if not args.confirm_single_shot:
            raise SystemExit("stage2-dec01-02 requires explicit --confirm-single-shot")

    if not args.dry_run and not args.binary.is_file():
        raise SystemExit(f"Binary not found: {args.binary}")

    run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%SZ") + f"_{args.stage}"
    run_dir = args.out_root / run_id

    if args.stage == "stage1-nov28-30":
        nov_targets = load_pristine_targets(NOV_DATES)
        print(f"[DRY-RUN={args.dry_run}] stage1-nov28-30 targets={len(nov_targets)}")
        if args.dry_run:
            return 0
        arms_to_run = [args.arm] if args.arm else list(STAGE1_ALL_ARMS)
        for arm in arms_to_run:
            wins = run_arm_on_targets(
                args.binary, nov_targets, arm, "nov28-30", run_dir / "nov28_30" / arm, args.workers, True
            )
            print(arm, summarize_windows(wins))
        return 0

    if args.stage == "stage1-dev21":
        dev_targets = load_dev21_targets()
        print(f"[DRY-RUN={args.dry_run}] stage1-dev21 captures={len(dev_targets)}")
        if args.dry_run:
            return 0
        arms_to_run = [args.arm] if args.arm else list(STAGE1_ALL_ARMS)
        for arm in arms_to_run:
            wins = run_arm_on_targets(
                args.binary, dev_targets, arm, "dev21", run_dir / "dev21" / arm, args.workers, False
            )
            print(arm, summarize_windows(wins))
        return 0

    if args.stage == "stage1-all":
        nov_targets = load_pristine_targets(NOV_DATES)
        dev_targets = load_dev21_targets()
        print(
            f"[DRY-RUN={args.dry_run}] stage1-all nov28-30={len(nov_targets)}w dev21={len(dev_targets)} captures"
        )
        if args.dry_run:
            return 0
        nov_res: dict[str, list[WindowRecord]] = {}
        dev_res: dict[str, list[WindowRecord]] = {}
        for arm in STAGE1_ALL_ARMS:
            nov_res[arm] = run_arm_on_targets(
                args.binary, nov_targets, arm, "nov28-30", run_dir / "nov28_30" / arm, args.workers, True
            )
            dev_res[arm] = run_arm_on_targets(
                args.binary, dev_targets, arm, "dev21", run_dir / "dev21" / arm, args.workers, False
            )
        summary = {
            arm: evaluate_stage1_arm(
                nov_res["arm0_control"], nov_res[arm], dev_res["arm0_control"], dev_res[arm]
            )
            for arm in STAGE1_ALL_ARMS
            if arm != "arm0_control"
        }
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "stage1_summary.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
        print(json.dumps(summary, indent=2))
        return 0

    if args.stage == "stage1-notional-cap":
        nov_targets = load_pristine_targets(NOV_DATES)
        dev_targets = load_dev21_targets()
        nov_dates = sorted({t.utc_date for t in nov_targets})
        print(
            f"[DRY-RUN={args.dry_run}] stage1-notional-cap nov28-30={len(nov_targets)}w "
            f"dev21={len(dev_targets)} captures arms={list(STAGE1_NOTIONAL_CAP_ARMS)}"
        )
        print(
            f"  firewall: nov_utc_dates={nov_dates} dec01_02_loaded=0 "
            f"sealed_utc_date_guard=2026-12-03"
        )
        if args.dry_run:
            return 0
        nov_res: dict[str, list[WindowRecord]] = {}
        dev_res: dict[str, list[WindowRecord]] = {}
        for arm in STAGE1_NOTIONAL_CAP_ARMS:
            nov_res[arm] = run_arm_on_targets(
                args.binary, nov_targets, arm, "nov28-30", run_dir / "nov28_30" / arm, args.workers, True
            )
            dev_res[arm] = run_arm_on_targets(
                args.binary, dev_targets, arm, "dev21", run_dir / "dev21" / arm, args.workers, False
            )
        summary = {
            arm: evaluate_stage1_arm(
                nov_res["arm0_control"], nov_res[arm], dev_res["arm0_control"], dev_res[arm]
            )
            for arm in STAGE1_NOTIONAL_CAP_ARMS
            if arm != "arm0_control"
        }
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "stage1_summary.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
        print(json.dumps(summary, indent=2))
        return 0

    # stage2-dec01-02
    oos_targets = load_pristine_targets(DEC_OOS_DATES)
    print(
        f"[DRY-RUN={args.dry_run}] stage2-dec01-02 targets={len(oos_targets)} arm={args.arm}"
    )
    if args.dry_run:
        return 0
    ctrl_wins = run_arm_on_targets(
        args.binary, oos_targets, "arm0_control", "dec01-02", run_dir / "arm0_control", args.workers, True
    )
    arm_wins = run_arm_on_targets(
        args.binary, oos_targets, args.arm, "dec01-02", run_dir / args.arm, args.workers, True
    )
    verdict = evaluate_stage2_verdict(ctrl_wins, arm_wins)
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "stage2_verdict.json").write_text(json.dumps(verdict, indent=2), encoding="utf-8")
    print(json.dumps(verdict, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
