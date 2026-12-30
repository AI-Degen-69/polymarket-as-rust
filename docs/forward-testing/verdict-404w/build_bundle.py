#!/usr/bin/env python3
"""Rebuild the tracked CSVs for this bundle from the campaign artifacts.

Writes windows_paired.csv, captures.csv and inputs.sha256 into this directory.
Reads the campaign read-only. Changes no threshold and no figure.

The verdict JSON is produced by scripts/forward_window_verdict.py, not here.
Run both commands in section 6 of README.md to rebuild the bundle.

What must not change:

  Row order. The pre-registered window bootstrap draws by position, so the CSV
  keeps the source order of windows_paired.json and records it as source_index.

  The notional scale. Returns divide by the mean baseline notional over all used
  windows, not by each row's own notional. forward_window_verdict.py does the same.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent

WINDOW_FIELDS = [
    "source_index", "utc_date", "capture", "window_index", "market_slug", "winning_outcome",
    "base_complete", "cand_complete", "used_in_verdict",
    "base_net_pnl_usd", "cand_net_pnl_usd", "delta_usd",
    "baseline_notional_usd", "delta_return_pct",
    "base_fills", "cand_fills", "base_merges", "cand_merges",
    "base_stranded_shares", "cand_stranded_shares",
    "base_dust_ticks", "cand_dust_ticks",
    "base_flatten_attempts", "cand_flatten_attempts",
    "base_flattens_executed", "cand_flattens_executed",
    "base_fees_micro", "cand_fees_micro",
]

CAPTURE_FIELDS = [
    "utc_date", "capture", "windows_in_dataset", "windows_used",
    "integrity_ok", "all_passed", "baseline_deterministic",
    "engine_commit", "binary_sha256", "strategy_config_sha256",
    "verified_utc", "capture_sha256", "report_sha256",
]


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def campaign_date(capture: str) -> str:
    """UTC date from a capture id such as 28-11_04-22-10Z_1h17m51s_15w."""
    day, month = capture.split("_")[0].split("-")
    return f"2026-{month}-{day}"


def build_windows(campaign: Path) -> tuple[list[dict], float]:
    windows = json.loads((campaign / "analysis/windows_paired.json").read_text(encoding="utf-8"))
    fills = json.loads((campaign / "analysis/fills.json").read_text(encoding="utf-8"))

    notional: dict[tuple[str, str], float] = defaultdict(float)
    for fill in fills:
        if fill.get("run") != "baseline_run1":
            continue
        notional[(fill["capture"], fill["market_slug"])] += (
            (fill.get("price_micro") or 0) / 1e6 * (fill.get("filled_shares_micro") or 0) / 1e6
        )

    used = [r for r in windows if r.get("base_complete") and r.get("cand_complete")]
    scale = sum(notional.get((r["capture"], r["market_slug"]), 0.0) for r in used) / len(used)

    rows = []
    for source_index, r in enumerate(windows):
        delta = (r.get("paired_realized_diff_micro") or 0) / 1e6
        rows.append({
            "source_index": source_index,
            "utc_date": campaign_date(r["capture"]),
            "capture": r["capture"],
            "window_index": r["window_index"],
            "market_slug": r["market_slug"],
            "winning_outcome": r.get("base_winning_outcome") or "",
            "base_complete": str(bool(r.get("base_complete"))).lower(),
            "cand_complete": str(bool(r.get("cand_complete"))).lower(),
            "used_in_verdict": str(bool(r.get("base_complete") and r.get("cand_complete"))).lower(),
            "base_net_pnl_usd": f"{(r.get('base_net_pnl_micro') or 0) / 1e6:.6f}",
            "cand_net_pnl_usd": f"{(r.get('cand_net_pnl_micro') or 0) / 1e6:.6f}",
            "delta_usd": f"{delta:.6f}",
            "baseline_notional_usd": f"{notional.get((r['capture'], r['market_slug']), 0.0):.6f}",
            "delta_return_pct": f"{delta / scale * 100.0:.8f}",
            "base_fills": r.get("base_fills_count") or 0,
            "cand_fills": r.get("cand_fills_count") or 0,
            "base_merges": r.get("base_merges_count") or 0,
            "cand_merges": r.get("cand_merges_count") or 0,
            "base_stranded_shares": f"{(r.get('base_residual_stranded_shares_micro') or 0) / 1e6:.4f}",
            "cand_stranded_shares": f"{(r.get('cand_residual_stranded_shares_micro') or 0) / 1e6:.4f}",
            "base_dust_ticks": r.get("base_residual_dust_ticks") or 0,
            "cand_dust_ticks": r.get("cand_residual_dust_ticks") or 0,
            "base_flatten_attempts": r.get("base_flatten_attempts") or 0,
            "cand_flatten_attempts": r.get("cand_flatten_attempts") or 0,
            "base_flattens_executed": r.get("base_flattens_executed") or 0,
            "cand_flattens_executed": r.get("cand_flattens_executed") or 0,
            "base_fees_micro": r.get("base_fees_paid_micro") or 0,
            "cand_fees_micro": r.get("cand_fees_paid_micro") or 0,
        })
    return rows, scale


def build_captures(campaign: Path, windows: list[dict]) -> tuple[list[dict], list[str]]:
    used_by_capture: dict[str, int] = defaultdict(int)
    rows_by_capture: dict[str, int] = defaultdict(int)
    for r in windows:
        rows_by_capture[r["capture"]] += 1
        if r["used_in_verdict"] == "true":
            used_by_capture[r["capture"]] += 1

    hash_lines = [
        "# sha256 of the uncommitted verdict inputs, hashed on this machine.",
        "# Paths are relative to the campaign directory. These files are not tracked.",
        "# Regenerate the CSVs from them with docs/forward-testing/verdict-404w/README.md.",
        "",
    ]
    cap_rows = []
    for path in sorted((campaign / "metadata").glob("*.metadata.json")):
        meta = json.loads(path.read_text(encoding="utf-8"))
        cap = meta.get("capture_id") or path.name.removesuffix(".metadata.json")
        report_path = campaign / "reports" / f"{cap}.paired_verification.json"
        report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else {}
        cand = ((report.get("runs") or {}).get("candidate_run1") or {}).get("manifest") or {}
        repeat = report.get("deterministic_baseline_repeat") or {}
        report_sha = sha256_of(report_path) if report_path.is_file() else ""
        cap_sha = report.get("capture_sha256") or ""

        if report_sha:
            hash_lines.append(f"{report_sha}  reports/{cap}.paired_verification.json")
        if cap_sha:
            capture_name = Path((report.get("capture_path") or "unknown").replace("\\", "/")).name
            hash_lines.append(f"{cap_sha}  raw/{capture_name}")

        cap_rows.append({
            "utc_date": campaign_date(cap),
            "capture": cap,
            "windows_in_dataset": rows_by_capture.get(cap, 0),
            "windows_used": used_by_capture.get(cap, 0),
            "integrity_ok": str(meta.get("integrity_ok") is True).lower(),
            "all_passed": str(report.get("all_passed") is True).lower() if report else "missing",
            "baseline_deterministic": str(bool(repeat.get("executed") and repeat.get("identical"))).lower(),
            "engine_commit": cand.get("git_commit_sha", ""),
            "binary_sha256": cand.get("binary_sha256", ""),
            "strategy_config_sha256": cand.get("strategy_config_sha256", ""),
            "verified_utc": report.get("verified_utc", ""),
            "capture_sha256": cap_sha,
            "report_sha256": report_sha,
        })
    return cap_rows, hash_lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--campaign-dir", required=True,
                        help="campaign directory holding analysis/, metadata/ and reports/")
    parser.add_argument("--out", default=str(HERE), help="output directory, defaults to this one")
    args = parser.parse_args(argv)

    campaign = Path(args.campaign_dir)
    if not (campaign / "metadata").is_dir() or not (campaign / "reports").is_dir():
        print(f"error: {campaign} has no metadata/ and reports/ directories", file=sys.stderr)
        return 2
    out = Path(args.out)

    window_rows, scale = build_windows(campaign)
    cap_rows, hash_lines = build_captures(campaign, window_rows)

    with (out / "windows_paired.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=WINDOW_FIELDS)
        writer.writeheader()
        writer.writerows(window_rows)

    with (out / "captures.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CAPTURE_FIELDS)
        writer.writeheader()
        writer.writerows(cap_rows)

    hash_lines.append("")
    hash_lines.append(f"{sha256_of(campaign / 'analysis/windows_paired.json')}  analysis/windows_paired.json")
    hash_lines.append(f"{sha256_of(campaign / 'analysis/fills.json')}  analysis/fills.json")
    (out / "inputs.sha256").write_text("\n".join(hash_lines) + "\n", encoding="utf-8")

    print(f"used={sum(1 for r in window_rows if r['used_in_verdict'] == 'true')} "
          f"scale(notional per window)=${scale:.4f}")
    print(f"wrote {len(window_rows)} window rows, {len(cap_rows)} capture rows into {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
