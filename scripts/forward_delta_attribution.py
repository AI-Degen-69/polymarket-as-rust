#!/usr/bin/env python3
"""Delta attribution for a paired forward campaign. Read-only, no verdict logic.

Answers one question: does the campaign delta survive removal of its largest
windows? Every figure is recomputed from windows_paired.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from forward_window_verdict import capture_date  # noqa: E402

TOP_N = 5


def _share(delta: float, total: float) -> float:
    return 100.0 * delta / total if total else float("nan")


def _summary(deltas: list[float]) -> dict:
    total = sum(deltas)
    return {
        "windows": len(deltas),
        "total_usd": total,
        "per_window_usd": total / len(deltas) if deltas else float("nan"),
        "ties": sum(1 for d in deltas if d == 0),
        "positive": sum(1 for d in deltas if d > 0),
        "negative": sum(1 for d in deltas if d < 0),
    }


def _drop_largest(deltas: list[float], n: int) -> dict:
    """Summary with the n windows of largest absolute delta removed."""
    ranked = sorted(deltas, key=abs, reverse=True)
    return _summary(ranked[n:])


def build_attribution(rows: list[dict], notional_per_window: float) -> dict:
    """Removal test for one paired window table.

    ``notional_per_window`` is the mean baseline notional the verdict runner
    used. Pass the recorded ``notional_per_window_usd``, never a constant.
    """
    usable = [r for r in rows if r.get("base_complete") and r.get("cand_complete")]
    entries = [
        {
            "market_slug": r.get("market_slug") or r.get("base_market_slug"),
            "capture": r["capture"],
            "date": capture_date(r["capture"]),
            "delta_usd": (r.get("paired_realized_diff_micro") or 0) / 1e6,
        }
        for r in usable
    ]
    deltas = [e["delta_usd"] for e in entries]
    overall = _summary(deltas)
    total = overall["total_usd"]

    by_date: dict[str, list[float]] = defaultdict(list)
    for e in entries:
        by_date[e["date"]].append(e["delta_usd"])

    top = sorted(entries, key=lambda e: abs(e["delta_usd"]), reverse=True)[:TOP_N]

    return {
        "rows_read": len(rows),
        "notional_per_window": notional_per_window,
        "usable": overall,
        "top": [{**e, "share_pct": _share(e["delta_usd"], total)} for e in top],
        "without_largest": _drop_largest(deltas, 1),
        "without_top_two": _drop_largest(deltas, 2),
        "by_date": {
            date: {
                **_summary(ds),
                "without_top_two": _drop_largest(ds, 2),
            }
            for date, ds in sorted(by_date.items())
        },
        "return_pct": {
            "per_window": 100.0 * overall["per_window_usd"] / notional_per_window,
            "without_top_two": 100.0
            * _drop_largest(deltas, 2)["per_window_usd"]
            / notional_per_window,
        },
    }


def _print_block(label: str, s: dict) -> None:
    print(
        f"{label:<22} windows {s['windows']:>4}  total ${s['total_usd']:>10.4f}  "
        f"per window ${s['per_window_usd']:>9.6f}  "
        f"ties {s['ties']:>3}  pos {s['positive']:>3}  neg {s['negative']:>3}"
    )


def render(report: dict) -> None:
    print("FORWARD DELTA ATTRIBUTION - read-only, no verdict")
    print(f"rows read                {report['rows_read']}")
    print()
    _print_block("usable", report["usable"])
    print()
    print("top 5 windows by absolute delta")
    for e in report["top"]:
        print(
            f"  {e['market_slug']:<26} {e['date']}  ${e['delta_usd']:>9.4f}  "
            f"{e['share_pct']:>8.2f}% of total  {e['capture']}"
        )
    print()
    _print_block("without largest", report["without_largest"])
    _print_block("without top two", report["without_top_two"])
    print()
    print("by UTC date")
    for date, s in report["by_date"].items():
        _print_block(f"  {date}", s)
        print(
            f"{'':<22} without top two: total ${s['without_top_two']['total_usd']:>9.4f}  "
            f"per window ${s['without_top_two']['per_window_usd']:>9.6f}"
        )
    print()
    print(
        f"mean return on ${report['notional_per_window']:.4f} notional: "
        f"{report['return_pct']['per_window']:>7.4f}% per window, "
        f"{report['return_pct']['without_top_two']:>7.4f}% without top two"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--windows", required=True, help="windows_paired.json")
    parser.add_argument("--notional-per-window", type=float, required=True,
                        help="mean baseline notional per window, from verdict.json")
    args = parser.parse_args(argv)

    rows = json.loads(Path(args.windows).read_text(encoding="utf-8"))
    render(build_attribution(rows, args.notional_per_window))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
