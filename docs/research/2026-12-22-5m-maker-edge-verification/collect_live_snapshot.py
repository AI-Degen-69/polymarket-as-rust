"""Collect a reproducible live Polymarket snapshot for the 5m maker-edge study.

Read-only. Standard library only. No credentials.
Fixed snapshot epoch: 2026-12-21T21:48:55Z (1797889735).
"""

from __future__ import annotations

import collections
import gzip
import json
import pathlib
import re
import time
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (research; polymarket-as-rust)"}
SNAPSHOT_EPOCH = 1797889735
WINDOW_SECS = 300
N_WINDOWS = 48
BASE = (SNAPSHOT_EPOCH // WINDOW_SECS) * WINDOW_SECS
START = BASE - N_WINDOWS * WINDOW_SECS - WINDOW_SECS
END = BASE + 310

WALLETS = {
    "sharpe-shooter": "0xa7349eac1895b021443ce742e1bd4586d3b081fd",
    "bayes-jumper": "0x28703e7ea95319ef9457b34efb9fa640f5057647",
    "smushyferret": "0x0632b4b43c8b8525c3c1717723be04865a5c92a5",
    "hairyrhino": "0x117c1375cac5a49993fd8743cc07763f88f0d30f",
    "lousy-llama": "0x6bc7940eee8b245d6b7b370804b6a070162e4e3d",
    "oZbjLKy": "0x0d5eae22d70a7ef12e5ba24a9c2c14dfa9f3f558",
    "ed2KAFE": "0x1afaaa7415f30d8f83b91a54534e0e04f2ac4370",
    "crunchysquid": "0x47899f86042a979130789c111a068b97b5c779b2",
    "mopeytern": "0xbfb70b9e1d804e8135847f062d7dd0ab8f924205",
}

ROOT = pathlib.Path(__file__).resolve().parent
RAW = ROOT / "raw"
TRADES = RAW / "trades"
RAW.mkdir(parents=True, exist_ok=True)
TRADES.mkdir(parents=True, exist_ok=True)


def get_json(url: str, tries: int = 3):
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as response:
                return json.loads(response.read())
        except Exception:
            if attempt + 1 == tries:
                raise
            time.sleep(1.0 + 0.5 * attempt)


def fetch_windows() -> dict:
    wins = {}
    for k in range(1, N_WINDOWS + 1):
        epoch = BASE - WINDOW_SECS * k
        slug = f"btc-updown-5m-{epoch}"
        events = get_json(f"https://gamma-api.polymarket.com/events?slug={slug}")
        if not events:
            continue
        market = events[0]["markets"][0]
        try:
            prices = json.loads(market.get("outcomePrices") or "[]")
            outcomes = json.loads(market.get("outcomes") or "[]")
        except Exception:
            continue
        if "1" not in prices:
            continue
        wins[slug] = {
            "epoch": epoch,
            "winner": outcomes[prices.index("1")],
            "condition_id": market.get("conditionId"),
            "volume": events[0].get("volume"),
        }
    return wins


def fetch_trades(user: str, taker_only: bool) -> list[dict]:
    rows = []
    cursor = None
    for _ in range(30):
        url = (
            "https://data-api.polymarket.com/v2/trades"
            f"?user={user}&limit=1000&taker_only={str(taker_only).lower()}"
            f"&start={START}&end={END}"
        )
        if cursor:
            url += f"&cursor={cursor}"
        data = get_json(url)
        page = data.get("data", [])
        rows.extend(page)
        cursor = (data.get("pagination") or {}).get("next_cursor")
        if not cursor or not page:
            break
    return rows


def q(values: list[float], frac: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(frac * (len(ordered) - 1)))
    return ordered[idx]


def summarize_wallet(label: str, user: str, wins: dict, all_rows: list[dict], taker_rows: list[dict]):
    rows = [r for r in all_rows if r.get("slug") in wins]
    by_window = collections.defaultdict(list)
    for r in rows:
        by_window[r["slug"]].append(r)

    price_deciles_buy = collections.Counter()
    price_deciles_sell = collections.Counter()
    levels = collections.Counter()
    sizes = []
    rel_times = []
    buys = sells = 0
    buy_shares = sell_shares = 0.0
    buy_cost = sell_proceeds = 0.0
    inside_band = outside_band = 0

    for r in rows:
        side = r.get("side")
        price = float(r.get("price") or 0.0)
        size = float(r.get("size") or 0.0)
        if size <= 0:
            continue
        rel_times.append(int(r.get("timestamp") or 0) - wins[r["slug"]]["epoch"])
        sizes.append(size)
        bucket = round(price, 1)
        levels[(side, f"{price:.2f}")] += 1
        if 0.30 <= price <= 0.65:
            inside_band += 1
        else:
            outside_band += 1
        if side == "BUY":
            buys += 1
            buy_shares += size
            buy_cost += size * price
            price_deciles_buy[bucket] += 1
        else:
            sells += 1
            sell_shares += size
            sell_proceeds += size * price
            price_deciles_sell[bucket] += 1

    per_window = []
    any_negative_net = False
    pnl_to_resolution = 0.0
    for slug in sorted(wins, key=lambda s: wins[s]["epoch"]):
        win = wins[slug]
        rs = by_window.get(slug, [])
        if not rs:
            continue
        cash = 0.0
        net = {"Up": 0.0, "Down": 0.0}
        bought = {"Up": 0.0, "Down": 0.0}
        sold = {"Up": 0.0, "Down": 0.0}
        buy_notional = {"Up": 0.0, "Down": 0.0}
        for r in rs:
            side = r.get("side")
            out = r.get("outcome")
            if out not in net:
                continue
            size = float(r.get("size") or 0.0)
            price = float(r.get("price") or 0.0)
            if side == "BUY":
                cash -= size * price
                net[out] += size
                bought[out] += size
                buy_notional[out] += size * price
            elif side == "SELL":
                cash += size * price
                net[out] -= size
                sold[out] += size
        for out in ("Up", "Down"):
            if net[out] < -1e-9:
                any_negative_net = True
        payout = sum(max(0.0, net[out]) for out in ("Up", "Down") if out == win["winner"])
        owed = sum(max(0.0, -net[out]) for out in ("Up", "Down") if out == win["winner"])
        pnl = cash + payout - owed
        pnl_to_resolution += pnl
        per_window.append(
            {
                "slug": slug,
                "epoch": win["epoch"],
                "winner": win["winner"],
                "fills": len(rs),
                "buys": sum(1 for r in rs if r.get("side") == "BUY"),
                "sells": sum(1 for r in rs if r.get("side") == "SELL"),
                "buy_shares_up": round(bought["Up"], 6),
                "buy_shares_down": round(bought["Down"], 6),
                "sell_shares_up": round(sold["Up"], 6),
                "sell_shares_down": round(sold["Down"], 6),
                "net_up": round(net["Up"], 6),
                "net_down": round(net["Down"], 6),
                "buy_notional_up": round(buy_notional["Up"], 6),
                "buy_notional_down": round(buy_notional["Down"], 6),
                "net_pnl": round(pnl, 6),
            }
        )

    total_rows = len(rows)
    return {
        "label": label,
        "user": user,
        "all_rows_in_period": len(all_rows),
        "rows_5m_in_resolved_windows": total_rows,
        "taker_only_rows_5m_in_resolved_windows": len(
            [r for r in taker_rows if r.get("slug") in wins]
        ),
        "active_windows": len(per_window),
        "buys": buys,
        "sells": sells,
        "fills_per_window": round(total_rows / max(len(per_window), 1), 3),
        "buy_shares": round(buy_shares, 6),
        "sell_shares": round(sell_shares, 6),
        "buy_cost_usd": round(buy_cost, 6),
        "sell_proceeds_usd": round(sell_proceeds, 6),
        "avg_buy_price": round(buy_cost / buy_shares, 6) if buy_shares else None,
        "inside_our_30_65_band_fills": inside_band,
        "outside_our_30_65_band_fills": outside_band,
        "outside_band_share": round(outside_band / total_rows, 4) if total_rows else None,
        "price_decile_buy": {f"{k:.1f}": v for k, v in sorted(price_deciles_buy.items())},
        "price_decile_sell": {f"{k:.1f}": v for k, v in sorted(price_deciles_sell.items())},
        "top_levels_by_count": [
            {"side": s, "price": p, "fills": c}
            for (s, p), c in levels.most_common(15)
        ],
        "size_p10": q(sizes, 0.10),
        "size_p50": q(sizes, 0.50),
        "size_p90": q(sizes, 0.90),
        "size_max": max(sizes) if sizes else 0.0,
        "rel_time_p10": q(rel_times, 0.10),
        "rel_time_p50": q(rel_times, 0.50),
        "rel_time_p90": q(rel_times, 0.90),
        "trade_only_pnl_to_resolution_usd": round(pnl_to_resolution, 6),
        "trade_only_pnl_valid": not any_negative_net,
        "trade_only_pnl_caveat": (
            "Exact settlement PnL from trades only for pure buy/maker flow without splits, merges, or negative net positions. "
            "Invalid when any net outcome position is negative or split/mint operations exist."
        ),
        "per_window": per_window,
    }


def main():
    wins = fetch_windows()
    (RAW / f"windows_{len(wins)}.json").write_text(
        json.dumps(
            {
                "snapshot_epoch_utc": "2026-12-21T21:48:55Z",
                "snapshot_epoch_unix": SNAPSHOT_EPOCH,
                "requested_windows": N_WINDOWS,
                "resolved_windows": len(wins),
                "wins": wins,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    wallet_api = {"snapshot_epoch_utc": "2026-12-21T21:48:55Z", "wallets": {}}
    summaries = {}
    for label, user in WALLETS.items():
        all_rows = fetch_trades(user, taker_only=False)
        taker_rows = fetch_trades(user, taker_only=True)
        filtered = [r for r in all_rows if r.get("slug") in wins]
        with gzip.open(TRADES / f"{label}.jsonl.gz", "wt", encoding="utf-8") as fh:
            for row in filtered:
                fh.write(json.dumps(row, separators=(",", ":")) + "\n")
        with gzip.open(TRADES / f"{label}_taker_only.jsonl.gz", "wt", encoding="utf-8") as fh:
            for row in taker_rows:
                if row.get("slug") in wins:
                    fh.write(json.dumps(row, separators=(",", ":")) + "\n")
        stats = get_json(f"https://data-api.polymarket.com/v2/user-stats?user={user}")
        board = {}
        for tp in ("day", "week", "month", "all"):
            board[tp] = get_json(
                f"https://data-api.polymarket.com/v2/leaderboard?time_period={tp}&user={user}"
            )
        wallet_api["wallets"][label] = {"user": user, "user_stats": stats, "leaderboard": board}
        summaries[label] = summarize_wallet(label, user, wins, all_rows, taker_rows)

    (RAW / "wallet_api_snapshots.json").write_text(
        json.dumps(wallet_api, indent=2), encoding="utf-8"
    )
    (RAW / "wallet_4h_summary.json").write_text(
        json.dumps(summaries, indent=2), encoding="utf-8"
    )

    boards = {"snapshot_epoch_utc": "2026-12-21T21:48:55Z", "boards": {}}
    for tp in ("day", "week"):
        for category in ("overall", "crypto"):
            key = f"{tp}_{category}"
            boards["boards"][key] = get_json(
                "https://data-api.polymarket.com/v2/leaderboard"
                f"?time_period={tp}&sort_by=PNL&category={category}&limit=50"
            )
    (RAW / "leaderboard_snapshots.json").write_text(
        json.dumps(boards, indent=2), encoding="utf-8"
    )
    print(json.dumps({"resolved_windows": len(wins), "wallets": list(summaries)}, indent=2))


if __name__ == "__main__":
    main()
