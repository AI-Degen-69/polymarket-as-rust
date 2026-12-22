"""Derive the taker profile of dangerously-skip-permissions from saved raw data.

Reads raw/trades_7d, raw/trades_48w, raw/wallet_pnl_series, raw/maker_tiers, and
raw/orderbooks. Optionally refreshes the 7-day activity summary from the public
Data API and writes raw/taker_dsp_activity_7d.json.
"""

from __future__ import annotations

import collections
import datetime
import gzip
import json
import pathlib
import statistics
import urllib.parse
import urllib.request

RAW = pathlib.Path(__file__).parent / "raw"
LABEL = "dangerously-skip-permissions"
ADDRESS = "0xc53375ff94e96100f2b30a4b5775db35218d69a9"
DATA_API = "https://data-api.polymarket.com/v2/activity"
FEE_RATE = 0.05
REBATE_RATE = 0.25


def utc(ts: float) -> str:
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_trades(path: pathlib.Path) -> list[dict]:
    with gzip.open(path, "rt") as fh:
        return [json.loads(line) for line in fh]


def series_delta(points: list[dict], start_ts: int, end_ts: int) -> dict:
    pts = [p for p in points if start_ts <= p["timestamp"] <= end_ts]
    a, b = pts[0], pts[-1]
    fields = [
        "position_pnl",
        "trade_pnl",
        "realized_market_pnl",
        "economic_pnl",
        "unrealized_pnl",
        "fees",
        "maker_rebate",
        "taker_rebate",
        "reward_income",
        "volume",
        "volume_usdc",
    ]
    out = {f: round(b[f] - a[f], 4) for f in fields if a.get(f) is not None and b.get(f) is not None}
    out["trade_count_delta"] = b["trade_count"] - a["trade_count"]
    out["window"] = [utc(a["timestamp"]), utc(b["timestamp"])]
    return out


def fetch_activity_summary() -> dict:
    end = int(datetime.datetime.now(datetime.timezone.utc).timestamp())
    start = end - 7 * 86400
    out = {"fetched_at_unix": end, "fetched_at_utc": utc(end), "start_unix": start, "types": {}}
    for activity_type in ["TAKER_REBATE", "MAKER_REBATE", "REDEEM", "SPLIT", "MERGE"]:
        total = 0.0
        count = 0
        cursor = None
        pages = 0
        while True:
            params = {
                "user": ADDRESS,
                "type": activity_type,
                "start": start,
                "end": end,
                "limit": 1000,
            }
            if cursor:
                params["cursor"] = cursor
            url = DATA_API + "?" + urllib.parse.urlencode(params)
            with urllib.request.urlopen(  # default urllib agent is blocked by the API
                urllib.request.Request(url, headers={"User-Agent": "polymarket-as-rust-research/1.0"}), timeout=60
            ) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            for row in body.get("data") or []:
                total += float(row.get("usdc_size") or 0.0)
                count += 1
            cursor = (body.get("pagination") or {}).get("next_cursor")
            pages += 1
            if not cursor or pages >= 20:
                break
        out["types"][activity_type] = {
            "count": count,
            "usdc": round(total, 2),
            "pages": pages,
            "complete": not cursor,
        }
    return out


def main() -> None:
    trades = load_trades(RAW / "trades_7d" / f"{LABEL}.jsonl.gz")
    taker_rows = load_trades(RAW / "trades_48w" / f"{LABEL}_taker_only_7d.jsonl.gz")
    ts_all = [int(r["timestamp"]) for r in trades]

    by_win: dict[str, list[dict]] = collections.defaultdict(list)
    for r in trades:
        by_win[r["slug"]].append(r)

    shares = sum(float(r["size"]) for r in trades)
    cost = sum(float(r["size"]) * float(r["price"]) for r in trades)
    fee_formula = sum(FEE_RATE * float(r["size"]) * float(r["price"]) * (1 - float(r["price"])) for r in trades)

    def outcome_stats(v: list[dict], outcome: str):
        rows = [r for r in v if r["outcome"] == outcome]
        if not rows:
            return None
        rows.sort(key=lambda r: int(r["timestamp"]))
        sh = sum(float(r["size"]) for r in rows)
        co = sum(float(r["size"]) * float(r["price"]) for r in rows)
        return sh, co / sh, co, float(rows[-1]["price"])

    windows = []
    for slug, v in by_win.items():
        up, dn = outcome_stats(v, "Up"), outcome_stats(v, "Down")
        if not up or not dn:
            windows.append({"slug": slug, "both_sides": False, "fills": len(v)})
            continue
        su, au, cu, pu = up
        sd, ad, cd, pd = dn
        pair = min(su, sd)
        fee_pair = FEE_RATE * (au * (1 - au) + ad * (1 - ad))
        winner = "Up" if pu > pd else "Down"
        gross = (su if winner == "Up" else sd) - cu - cd
        pair_edge = pair * (1 - au - ad)
        total = su + sd
        windows.append(
            {
                "slug": slug,
                "both_sides": True,
                "fills": len(v),
                "distinct_prices": len({r["price"] for r in v}),
                "shares": total,
                "cost": cu + cd,
                "up_avg": au,
                "down_avg": ad,
                "pair_cost": au + ad,
                "pair_fee": fee_pair,
                "pair_fee_rebate": fee_pair * (1 - REBATE_RATE),
                "imbalance": abs(su - sd) / total,
                "winner": winner,
                "winner_shares": su if winner == "Up" else sd,
                "loser_shares": sd if winner == "Up" else su,
                "winner_avg": au if winner == "Up" else ad,
                "loser_avg": ad if winner == "Up" else au,
                "gross": gross,
                "pair_edge": pair_edge,
                "imbalance_residual": gross - pair_edge,
            }
        )
    both = [w for w in windows if w["both_sides"]]
    n = len(both)

    # Near-simultaneous pair sum: fill of one outcome paired with nearest fill of the other within 2s.
    near_sums = []
    for slug, v in by_win.items():
        seq = {o: sorted((int(r["timestamp"]), float(r["price"])) for r in v if r["outcome"] == o) for o in ["Up", "Down"]}
        if not seq["Up"] or not seq["Down"]:
            continue
        ot = [x[0] for x in seq["Down"]]
        import bisect

        for t, p in seq["Up"]:
            j = bisect.bisect_left(ot, t)
            cand = [k for k in (j - 1, j) if 0 <= k < len(ot)]
            if not cand:
                continue
            k = min(cand, key=lambda k: abs(ot[k] - t))
            if abs(ot[k] - t) <= 2:
                near_sums.append(p + seq["Down"][k][1])

    rel = [int(r["timestamp"]) - int(r["slug"].rsplit("-", 1)[1]) for r in trades]
    per_sec = collections.Counter(int(r["timestamp"]) for r in trades)

    def q(vals, p):
        s = sorted(vals)
        return round(s[int(p * (len(s) - 1))], 4)

    points = json.loads((RAW / "wallet_pnl_series" / f"{LABEL}_1w.json").read_text())["data"]["points"]
    split = int(datetime.datetime(2026, 12, 19, tzinfo=datetime.timezone.utc).timestamp())
    end = int(datetime.datetime(2026, 12, 21, 23, tzinfo=datetime.timezone.utc).timestamp())
    pre = series_delta(points, int(datetime.datetime(2026, 12, 15, tzinfo=datetime.timezone.utc).timestamp()), split - 1)
    post = series_delta(points, split, end)
    week = series_delta(points, int(datetime.datetime(2026, 12, 15, tzinfo=datetime.timezone.utc).timestamp()), end)
    last_pt = points[-1]
    all_time = {k: round(last_pt.get(k), 4) if isinstance(last_pt.get(k), (int, float)) else last_pt.get(k) for k in ["position_pnl", "economic_pnl", "trade_pnl", "realized_market_pnl", "maker_rebate", "taker_rebate", "reward_income", "fees", "fees_paid", "volume", "volume_usdc", "trade_count"]}
    all_time["as_of"] = utc(last_pt["timestamp"])

    out = {
        "label": LABEL,
        "address": ADDRESS,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "trade_feed": {
            "rows": len(trades),
            "taker_only_rows": len(taker_rows),
            "taker_only_share": round(len(taker_rows) / len(trades), 4),
            "range_utc": [utc(min(ts_all)), utc(max(ts_all))],
            "sides": dict(collections.Counter(r["side"] for r in trades)),
            "outcomes": dict(collections.Counter(r["outcome"] for r in trades)),
            "windows": len(by_win),
            "windows_both_outcomes": len(both),
            "shares": round(shares, 2),
            "cost_usdc": round(cost, 2),
            "vwap": round(cost / shares, 4),
            "formula_fee_all_fills_usdc": round(fee_formula, 2),
            "median_fill_time_secs": statistics.median(rel),
            "pre_open_fills": sum(1 for x in rel if x < 0),
            "rel_secs_p10_p90": [q(rel, 0.1), q(rel, 0.9)],
            "fills_per_active_second_max": max(per_sec.values()),
            "median_fills_per_active_second": statistics.median(per_sec.values()),
        },
        "window_stats": {
            "n_both_sides": n,
            "median_fills": statistics.median(w["fills"] for w in both),
            "median_distinct_prices": statistics.median(w["distinct_prices"] for w in both),
            "median_shares": round(statistics.median(w["shares"] for w in both), 1),
            "median_cost_usdc": round(statistics.median(w["cost"] for w in both), 2),
            "pair_cost_mean": round(statistics.mean(w["pair_cost"] for w in both), 4),
            "pair_cost_median": round(statistics.median(w["pair_cost"] for w in both), 4),
            "pair_cost_p10_p90": [q([w["pair_cost"] for w in both], 0.1), q([w["pair_cost"] for w in both], 0.9)],
            "windows_pair_cost_below_1": sum(1 for w in both if w["pair_cost"] < 1),
            "windows_below_fee_breakeven": sum(1 for w in both if w["pair_cost"] < 1 - w["pair_fee"]),
            "windows_below_rebate_breakeven": sum(1 for w in both if w["pair_cost"] < 1 - w["pair_fee_rebate"]),
            "imbalance_median": round(statistics.median(w["imbalance"] for w in both), 4),
            "winner_shares": round(sum(w["winner_shares"] for w in both), 1),
            "loser_shares": round(sum(w["loser_shares"] for w in both), 1),
            "winner_loser_share_ratio": round(
                sum(w["winner_shares"] for w in both) / sum(w["loser_shares"] for w in both), 4
            ),
            "winner_avg_price": round(
                sum(w["winner_shares"] * w["winner_avg"] for w in both) / sum(w["winner_shares"] for w in both), 4
            ),
            "loser_avg_price": round(
                sum(w["loser_shares"] * w["loser_avg"] for w in both) / sum(w["loser_shares"] for w in both), 4
            ),
            "near_simultaneous_pair_sum": {
                "n": len(near_sums),
                "mean": round(statistics.mean(near_sums), 4),
                "median": round(statistics.median(near_sums), 4),
                "p10_p90": [q(near_sums, 0.1), q(near_sums, 0.9)],
            },
            "inferred_gross_usdc": round(sum(w["gross"] for w in both), 2),
            "pair_edge_usdc": round(sum(w["pair_edge"] for w in both), 2),
            "imbalance_residual_usdc": round(sum(w["imbalance_residual"] for w in both), 2),
            "gross_per_window": {
                "mean": round(statistics.mean(w["gross"] for w in both), 2),
                "median": round(statistics.median(w["gross"] for w in both), 2),
                "stdev": round(statistics.pstdev(w["gross"] for w in both), 2),
                "positive_windows": sum(1 for w in both if w["gross"] > 0),
                "p10_p25_p75_p90": [q([w["gross"] for w in both], p) for p in (0.1, 0.25, 0.75, 0.9)],
            },
        },
        "pnl_series_1w": {"week": week, "pre_nex": pre, "post_nex": post},
        "all_time_snapshot": all_time,
        "maker_tier": json.loads((RAW / "maker_tiers.json").read_text())["by_label"].get(LABEL),
    }

    try:
        activity = fetch_activity_summary()
    except Exception as exc:  # keep saved summary if refresh fails
        saved = RAW / "taker_dsp_activity_7d.json"
        activity = json.loads(saved.read_text()) if saved.exists() else {"error": str(exc)}
    out["activity_7d"] = activity
    (RAW / "taker_dsp_activity_7d.json").write_text(json.dumps(activity, indent=2) + "\n")
    (RAW / "taker_dsp_analysis.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
