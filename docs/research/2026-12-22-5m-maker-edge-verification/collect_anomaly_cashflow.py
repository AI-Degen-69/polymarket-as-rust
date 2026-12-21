"""Reproduce the 7-day activity cash flow behind the oZbjLKy / ed2KAFE marks.

Read-only. Standard library only. Fetches the /v2/activity feed over the exact
1w window used by the user-pnl series and reconstructs signed cash flow.

Run from the repository root:
    python docs/research/2026-12-22-5m-maker-edge-verification/collect_anomaly_cashflow.py
"""

from __future__ import annotations

import collections
import json
import pathlib
import time
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (research; polymarket-as-rust)"}
HERE = pathlib.Path(__file__).resolve().parent
RAW = HERE / "raw"
END = 1797894000  # 2026-12-21T23:00:00Z, last point of user-pnl 1w series
START = 1797292800  # first point of user-pnl 1w series
WALLETS = {
    "oZbjLKy": "0x0d5eae22d70a7ef12e5ba24a9c2c14dfa9f3f558",
    "ed2KAFE": "0x1afaaa7415f30d8f83b91a54534e0e04f2ac4370",
}


def get_json(url: str, tries: int = 4):
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=60) as response:
                return json.loads(response.read())
        except Exception:
            if attempt + 1 == tries:
                raise
            time.sleep(1.5 * (attempt + 1))


def zero_period():
    return {
        "types": collections.defaultdict(lambda: [0, 0.0]),
        "buy_count": 0,
        "sell_count": 0,
        "buy_usd": 0.0,
        "sell_usd": 0.0,
    }


def finish_period(p):
    return {
        "types": {k: {"n": v[0], "usdc": round(v[1], 2)} for k, v in p["types"].items()},
        "buy_count": p["buy_count"],
        "sell_count": p["sell_count"],
        "buy_usd": round(p["buy_usd"], 2),
        "sell_usd": round(p["sell_usd"], 2),
    }


def fetch_activity(user: str):
    week = zero_period()
    day = zero_period()
    cursor = None
    pages = 0
    while True:
        url = (
            "https://data-api.polymarket.com/v2/activity"
            f"?user={user}&limit=1000&start={START}&end={END}"
            "&exclude_deposits_withdrawals=true&sort_direction=DESC"
        )
        if cursor:
            url += f"&cursor={cursor}"
        data = get_json(url)
        page = data.get("data", [])
        pages += 1
        for row in page:
            typ = row.get("type")
            usd = float(row.get("usdc_size") or 0.0)
            ts = int(row.get("timestamp") or 0)
            targets = [week]
            if ts >= END - 86400:
                targets.append(day)
            for target in targets:
                target["types"][typ][0] += 1
                target["types"][typ][1] += usd
                if typ == "TRADE":
                    if row.get("side") == "BUY":
                        target["buy_count"] += 1
                        target["buy_usd"] += usd
                    elif row.get("side") == "SELL":
                        target["sell_count"] += 1
                        target["sell_usd"] += usd
        cursor = (data.get("pagination") or {}).get("next_cursor")
        if not cursor or not page or pages >= 2000:
            break
    return {"pages": pages, "7d": finish_period(week), "1d": finish_period(day)}


def main() -> None:
    prior = {}
    snaps_path = RAW / "wallet_pnl_snapshots_v2.json"
    if snaps_path.exists():
        prior = json.loads(snaps_path.read_text(encoding="utf-8")).get("wallets", {})

    activity = {}
    cash = {
        "window_start_unix": START,
        "window_end_unix": END,
        "note": (
            "Signed activity cash flow = SELL proceeds - BUY cost - SPLIT cost "
            "+ REDEEM/MERGE/rebate income. Activity types are sums; TRADE uses side."
        ),
        "wallets": {},
    }
    for label, user in WALLETS.items():
        a = fetch_activity(user)
        activity[label] = a
        periods = {}
        for period in ("7d", "1d"):
            p = a[period]
            types = p["types"]
            split = types.get("SPLIT", {}).get("usdc", 0.0)
            redeem = types.get("REDEEM", {}).get("usdc", 0.0)
            merge = types.get("MERGE", {}).get("usdc", 0.0)
            rebates = (
                types.get("MAKER_REBATE", {}).get("usdc", 0.0)
                + types.get("TAKER_REBATE", {}).get("usdc", 0.0)
            )
            net_trade = p["sell_usd"] - p["buy_usd"]
            periods[period] = {
                "buys": p["buy_count"],
                "buy_usd": p["buy_usd"],
                "sells": p["sell_count"],
                "sell_usd": p["sell_usd"],
                "net_trade_cash_usd": round(net_trade, 2),
                "split_usd": split,
                "redeem_usd": redeem,
                "merge_usd": merge,
                "rebates_usd": round(rebates, 2),
                "net_cash_usd": round(net_trade - split + redeem + merge + rebates, 2),
                "activity_trade_rows": types.get("TRADE", {}).get("n", 0),
                "activity_trade_usd_abs": types.get("TRADE", {}).get("usdc", 0.0),
            }
        if label in prior:
            w = prior[label]
            periods["comparison_at_snapshot"] = {
                "user_pnl_1w_position_change": w.get("user_pnl_changes", {})
                .get("1w", {})
                .get("position_pnl_change"),
                "user_pnl_1w_realized_change": w.get("user_pnl_changes", {})
                .get("1w", {})
                .get("realized_market_pnl_change"),
                "leaderboard_week_pnl": (w.get("leaderboard", {}).get("week", {}) or {})
                .get("data", {})
                .get("pnl")
                if (w.get("leaderboard", {}).get("week", {}) or {}).get("data")
                else None,
                "leaderboard_day_pnl": (w.get("leaderboard", {}).get("day", {}) or {})
                .get("data", {})
                .get("pnl")
                if (w.get("leaderboard", {}).get("day", {}) or {}).get("data")
                else None,
            }
        cash["wallets"][label] = periods
        print(label, json.dumps(periods, indent=2), flush=True)

    (RAW / "anomaly_activity_summary.json").write_text(
        json.dumps(activity, indent=2), encoding="utf-8"
    )
    (RAW / "anomaly_cashflow_summary.json").write_text(
        json.dumps(cash, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
