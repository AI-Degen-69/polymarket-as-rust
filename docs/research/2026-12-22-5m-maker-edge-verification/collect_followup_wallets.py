"""Follow-up wallet evidence for the 5m maker-edge review.

Read-only. Standard library only. No credentials.

Covers:
- 7-day trade composition for the 9 original wallets plus bosona and
  dangerously-skip-permissions (fixed window ending at SNAPSHOT_EPOCH).
- Leaderboard / user-stats / user-pnl snapshots for the same wallets.
- Non-closed position books for the anomaly and candidate wallets.
- 48-window taker-only check and 48-window fill summary for the two new
  candidates.

Run from the repository root:
    python docs/research/2026-12-22-5m-maker-edge-verification/collect_followup_wallets.py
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
SNAPSHOT_EPOCH = 1797889735  # 2026-12-21T21:48:55Z, same as revision 1.
DAYS = 7
START = SNAPSHOT_EPOCH - DAYS * 86400
END = SNAPSHOT_EPOCH

HERE = pathlib.Path(__file__).resolve().parent
RAW = HERE / "raw"
TRADES_7D = RAW / "trades_7d"
TRADES_48W = RAW / "trades_48w"
SERIES = RAW / "wallet_pnl_series"
POSITIONS = RAW / "positions"
for d in (RAW, TRADES_7D, TRADES_48W, SERIES, POSITIONS):
    d.mkdir(parents=True, exist_ok=True)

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
    "bosona": "0xc2ad03f79ca3f3c17d8c7de2612ce0c89b7d40ed",
    "dangerously-skip-permissions": "0xc53375ff94e96100f2b30a4b5775db35218d69a9",
}

CANDIDATES = ["bosona", "dangerously-skip-permissions"]
POSITION_WALLETS = ["oZbjLKy", "ed2KAFE", "bosona", "dangerously-skip-permissions"]

FAMILY_RE = re.compile(r"^(btc|eth|sol|xrp|doge|bnb|ada|link|avax|ltc|dot|matic|hbar|sui)-updown-(\d+)(m|h|d)-")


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


def family(slug: str) -> str:
    s = slug or ""
    if s.startswith("btc-updown-5m-"):
        return "btc-updown-5m"
    if s.startswith("btc-updown-15m-"):
        return "btc-updown-15m"
    m = FAMILY_RE.match(s)
    if m:
        asset, n, unit = m.group(1), int(m.group(2)), m.group(3)
        if unit == "m" and n in (5, 15):
            return f"{asset}-updown-{n}m"
        return "crypto-updown-longer"
    if "updown" in s or "up-or-down" in s:
        return "crypto-updown-longer"
    return "other-markets"


def fetch_trades(user: str, start: int, end: int, taker_only: bool, max_pages: int = 2000):
    rows = []
    cursor = None
    pages = 0
    while True:
        url = (
            "https://data-api.polymarket.com/v2/trades"
            f"?user={user}&limit=1000&taker_only={str(taker_only).lower()}"
            f"&start={start}&end={end}"
        )
        if cursor:
            url += f"&cursor={cursor}"
        data = get_json(url)
        page = data.get("data", [])
        rows.extend(page)
        pages += 1
        cursor = (data.get("pagination") or {}).get("next_cursor")
        if not cursor or not page or pages >= max_pages:
            break
    return rows, pages


def compact_trade(r: dict) -> dict:
    return {
        "timestamp": r.get("timestamp"),
        "slug": r.get("slug"),
        "side": r.get("side"),
        "outcome": r.get("outcome"),
        "price": r.get("price"),
        "size": r.get("size"),
    }


def q(values: list[float], frac: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(frac * (len(ordered) - 1)))]


def summarize_48w(rows: list[dict], wins: dict) -> dict:
    rows = [r for r in rows if r.get("slug") in wins]
    by_window = collections.defaultdict(list)
    levels = collections.Counter()
    deciles = collections.Counter()
    sizes = []
    rel_times = []
    buys = sells = 0
    buy_shares = buy_cost = 0.0
    inside = outside = 0
    for r in rows:
        slug = r.get("slug")
        side = r.get("side")
        price = float(r.get("price") or 0.0)
        size = float(r.get("size") or 0.0)
        if size <= 0:
            continue
        by_window[slug].append(r)
        rel_times.append(int(r.get("timestamp") or 0) - wins[slug]["epoch"])
        sizes.append(size)
        levels[(side, f"{price:.2f}")] += 1
        if 0.30 <= price <= 0.65:
            inside += 1
        else:
            outside += 1
        if side == "BUY":
            buys += 1
            buy_shares += size
            buy_cost += size * price
            deciles[f"{round(price, 1):.1f}"] += 1
        else:
            sells += 1
    return {
        "rows_5m_in_resolved_windows": len(rows),
        "active_windows": len(by_window),
        "fills_per_window": round(len(rows) / max(len(by_window), 1), 3),
        "buys": buys,
        "sells": sells,
        "buy_shares": round(buy_shares, 6),
        "buy_cost_usd": round(buy_cost, 6),
        "avg_buy_price": round(buy_cost / buy_shares, 6) if buy_shares else None,
        "inside_our_30_65_band_fills": inside,
        "outside_our_30_65_band_fills": outside,
        "outside_band_share": round(outside / len(rows), 4) if rows else None,
        "price_decile_buy": dict(sorted(deciles.items())),
        "top_levels_by_count": [
            {"side": s, "price": p, "fills": c} for (s, p), c in levels.most_common(15)
        ],
        "size_p10": q(sizes, 0.10),
        "size_p50": q(sizes, 0.50),
        "size_p90": q(sizes, 0.90),
        "size_max": max(sizes) if sizes else 0.0,
        "rel_time_p10": q(rel_times, 0.10),
        "rel_time_p50": q(rel_times, 0.50),
        "rel_time_p90": q(rel_times, 0.90),
    }


def main() -> None:
    windows_doc = json.loads((RAW / "windows_48.json").read_text(encoding="utf-8"))
    wins = windows_doc["wins"]
    win_slugs = set(wins)

    family_summary = {
        "window_start_unix": START,
        "window_end_unix": END,
        "window_days": DAYS,
        "wallets": {},
    }
    pnl_snaps = {"snapshot_epoch_unix": SNAPSHOT_EPOCH, "wallets": {}}
    candidate_48w = {"wallets": {}}

    for label, user in WALLETS.items():
        t0 = time.time()
        rows, pages = fetch_trades(user, START, END, taker_only=False)
        with gzip.open(TRADES_7D / f"{label}.jsonl.gz", "wt", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(compact_trade(row), separators=(",", ":")) + "\n")

        fams = collections.defaultdict(lambda: {"trades": 0, "volume_usd": 0.0, "slugs": set()})
        other_slugs = collections.Counter()
        for r in rows:
            fam = family(r.get("slug"))
            price = float(r.get("price") or 0.0)
            size = float(r.get("size") or 0.0)
            entry = fams[fam]
            entry["trades"] += 1
            entry["volume_usd"] += size * price
            entry["slugs"].add(r.get("slug"))
            if fam != "btc-updown-5m":
                other_slugs[r.get("slug") or ""] += 1
        total = len(rows)
        family_summary["wallets"][label] = {
            "user": user,
            "pages": pages,
            "total_trades": total,
            "families": {
                fam: {
                    "trades": v["trades"],
                    "trade_share": round(v["trades"] / max(total, 1), 4),
                    "volume_usd": round(v["volume_usd"], 2),
                    "unique_slugs": len(v["slugs"]),
                }
                for fam, v in sorted(fams.items(), key=lambda kv: -kv[1]["trades"])
            },
            "non_btc_5m_trade_share": round(
                sum(v["trades"] for k, v in fams.items() if k != "btc-updown-5m") / max(total, 1),
                4,
            ),
            "top_non_btc_5m_slugs": other_slugs.most_common(12),
        }

        stats = get_json(f"https://data-api.polymarket.com/v2/user-stats?user={user}")
        boards = {}
        for tp in ("day", "week", "month", "all"):
            boards[tp] = get_json(
                f"https://data-api.polymarket.com/v2/leaderboard?time_period={tp}&user={user}"
            )
        series = {}
        for iv in ("1d", "1w"):
            s = get_json(
                f"https://data-api.polymarket.com/v2/user-pnl?user={user}&interval={iv}&fidelity=1h"
            )
            points = (s.get("data") or {}).get("points", [])
            (SERIES / f"{label}_{iv}.json").write_text(
                json.dumps(s, separators=(",", ":")), encoding="utf-8"
            )
            if points:
                p0, p1 = points[0], points[-1]
                series[iv] = {
                    "points": len(points),
                    "first_timestamp": p0.get("timestamp"),
                    "last_timestamp": p1.get("timestamp"),
                    "position_pnl_change": round(
                        (p1.get("position_pnl") or 0) - (p0.get("position_pnl") or 0), 2
                    ),
                    "realized_market_pnl_change": round(
                        (p1.get("realized_market_pnl") or 0)
                        - (p0.get("realized_market_pnl") or 0),
                        2,
                    ),
                    "unrealized_pnl_change": round(
                        (p1.get("unrealized_pnl") or 0) - (p0.get("unrealized_pnl") or 0), 2
                    ),
                    "last_position_pnl": round(p1.get("position_pnl") or 0, 2),
                }
        pnl_snaps["wallets"][label] = {
            "user": user,
            "user_stats": stats,
            "leaderboard": boards,
            "user_pnl_changes": series,
        }
        print(
            f"{label}: 7d trades={total} pages={pages} btc5m_share="
            f"{family_summary['wallets'][label]['families'].get('btc-updown-5m', {}).get('trade_share', 0)} "
            f"secs={round(time.time() - t0, 1)}",
            flush=True,
        )

        if label in CANDIDATES:
            taker_rows, taker_pages = fetch_trades(user, START, END, taker_only=True)
            with gzip.open(TRADES_48W / f"{label}_taker_only_7d.jsonl.gz", "wt", encoding="utf-8") as fh:
                for row in taker_rows:
                    fh.write(json.dumps(compact_trade(row), separators=(",", ":")) + "\n")
            sub = summarize_48w(rows, wins)
            sub["taker_only_rows_7d"] = len(taker_rows)
            sub["taker_only_pages_7d"] = taker_pages
            candidate_48w["wallets"][label] = sub

    (RAW / "followup_7d_family_summary.json").write_text(
        json.dumps(family_summary, indent=2), encoding="utf-8"
    )
    (RAW / "wallet_pnl_snapshots_v2.json").write_text(
        json.dumps(pnl_snaps, indent=2), encoding="utf-8"
    )
    (RAW / "followup_48w_candidate_summary.json").write_text(
        json.dumps(candidate_48w, indent=2), encoding="utf-8"
    )

    for label in POSITION_WALLETS:
        user = WALLETS[label]
        rows = []
        cursor = None
        pages = 0
        while True:
            url = (
                "https://data-api.polymarket.com/v2/positions"
                f"?user={user}&limit=500&filter_amount=0&include_archived=true"
            )
            if cursor:
                url += f"&cursor={cursor}"
            data = get_json(url)
            page = data.get("data", [])
            rows.extend(page)
            pages += 1
            cursor = (data.get("pagination") or {}).get("next_cursor")
            if not cursor or not page or pages >= 100:
                break
        compact = [
            {
                "slug": r.get("slug"),
                "condition_id": r.get("condition_id"),
                "outcome": r.get("outcome"),
                "status": r.get("status"),
                "current_size": r.get("current_size"),
                "avg_price": r.get("avg_price"),
                "current_price": r.get("current_price"),
                "total_size": r.get("total_size"),
                "realized_pnl": r.get("realized_pnl"),
                "unrealized_pnl": r.get("unrealized_pnl"),
                "total_pnl": r.get("total_pnl"),
                "end_date": r.get("end_date"),
            }
            for r in rows
        ]
        with gzip.open(POSITIONS / f"{label}.jsonl.gz", "wt", encoding="utf-8") as fh:
            for row in compact:
                fh.write(json.dumps(row, separators=(",", ":")) + "\n")
        status_counts = collections.Counter(r.get("status") for r in compact)
        fam_unreal = collections.defaultdict(float)
        fam_count = collections.Counter()
        for r in compact:
            f = family(r.get("slug"))
            fam_unreal[f] += r.get("unrealized_pnl") or 0.0
            fam_count[f] += 1
        losers = sorted(compact, key=lambda r: r.get("unrealized_pnl") or 0.0)[:10]
        summary = {
            "rows": len(compact),
            "pages": pages,
            "status_counts": dict(status_counts),
            "sum_realized_pnl": round(sum(r.get("realized_pnl") or 0.0 for r in compact), 2),
            "sum_unrealized_pnl": round(sum(r.get("unrealized_pnl") or 0.0 for r in compact), 2),
            "rows_current_price_zero": sum(
                1 for r in compact if (r.get("current_price") or 0.0) == 0.0
            ),
            "families": {
                f: {
                    "rows": fam_count[f],
                    "sum_unrealized_pnl": round(fam_unreal[f], 2),
                }
                for f in fam_count
            },
            "top_10_negative_unrealized": losers,
        }
        (POSITIONS / f"{label}_summary.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
        print(
            f"positions {label}: rows={len(compact)} pages={pages} sum_unreal="
            f"{summary['sum_unrealized_pnl']} zeros={summary['rows_current_price_zero']}",
            flush=True,
        )


if __name__ == "__main__":
    main()
