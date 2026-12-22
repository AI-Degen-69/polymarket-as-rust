"""Read-only live microstructure scan for Polymarket crypto up/down markets.

No credentials, no order endpoints. Polls Gamma metadata, CLOB order books, and
the public Data API trades feed for selected 5m/15m/1h/4h crypto markets.

Run from the repository root:
    python docs/research/2026-12-22-live-microstructure-scan/scan_live_microstructure.py --duration 720 --interval 5
"""

from __future__ import annotations

import argparse
import concurrent.futures
import gzip
import json
import pathlib
import time
import urllib.parse
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (research; polymarket-as-rust)"}
HERE = pathlib.Path(__file__).resolve().parent
RAW = HERE / "raw"

# (key, coin prefix, period seconds)
FAMILIES = [
    ("btc-5m", "btc", 300),
    ("btc-15m", "btc", 900),
    ("eth-15m", "eth", 900),
    ("sol-15m", "sol", 900),
    ("xrp-15m", "xrp", 900),
    ("btc-1h", "btc", 3600),
    ("eth-1h", "eth", 3600),
    ("sol-1h", "sol", 3600),
    ("xrp-1h", "xrp", 3600),
    ("btc-4h", "btc", 14400),
    ("eth-4h", "eth", 14400),
    ("sol-4h", "sol", 14400),
    ("xrp-4h", "xrp", 14400),
]


def http_json(url: str, timeout: float = 20.0, tries: int = 3):
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read())
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.4 * (attempt + 1))
    raise last  # type: ignore[misc]


def window_start(period: int, now: float) -> int:
    now_i = int(now)
    if period == 14400:
        # 4h up/down windows start at 01:00Z, 05:00Z, 09:00Z, ...
        return ((now_i - 3600) // 14400) * 14400 + 3600
    return (now_i // period) * period


def fetch_metadata(slug: str) -> dict | None:
    events = http_json("https://gamma-api.polymarket.com/events?slug=" + urllib.parse.quote(slug))
    if not isinstance(events, list) or not events:
        return None
    event = events[0]
    markets = event.get("markets") or []
    if not markets:
        return None
    m = markets[0]
    tokens = m.get("clobTokenIds")
    if isinstance(tokens, str):
        tokens = json.loads(tokens)
    outcomes = m.get("outcomes")
    if isinstance(outcomes, str):
        outcomes = json.loads(outcomes)
    keep = {
        "slug": slug,
        "event_title": event.get("title"),
        "question": m.get("question"),
        "conditionId": m.get("conditionId"),
        "tokens": tokens or [],
        "outcomes": outcomes or [],
        "feesEnabled": m.get("feesEnabled"),
        "makerRebatesFeeShareBps": m.get("makerRebatesFeeShareBps"),
        "orderPriceMinTickSize": m.get("orderPriceMinTickSize"),
        "orderMinSize": m.get("orderMinSize"),
        "feeType": m.get("feeType"),
        "feeSchedule": m.get("feeSchedule"),
        "clobRewards": m.get("clobRewards"),
        "rewardsMinSize": m.get("rewardsMinSize"),
        "rewardsMaxSpread": m.get("rewardsMaxSpread"),
        "volume": m.get("volume"),
        "volume24hr": m.get("volume24hr"),
        "liquidity": m.get("liquidity"),
        "spread": m.get("spread"),
        "bestBid": m.get("bestBid"),
        "bestAsk": m.get("bestAsk"),
        "acceptingOrders": m.get("acceptingOrders"),
        "active": m.get("active"),
        "closed": m.get("closed"),
        "startDate": m.get("startDate"),
        "endDate": m.get("endDate"),
    }
    return keep


def parse_book(book: dict, token_id: str) -> dict:
    def sides(levels, is_bid):
        out = []
        for row in levels or []:
            try:
                p = float(row.get("price"))
                s = float(row.get("size"))
            except (TypeError, ValueError):
                continue
            if p > 0 and s > 0:
                out.append((p, s))
        out.sort(key=lambda z: -z[0] if is_bid else z[0])
        return out

    bids = sides(book.get("bids"), True)
    asks = sides(book.get("asks"), False)
    bb = bids[0] if bids else None
    ba = asks[0] if asks else None
    out = {
        "token_id": token_id,
        "ts_server": book.get("timestamp"),
        "best_bid": bb[0] if bb else None,
        "best_ask": ba[0] if ba else None,
        "top_bid_size": bb[1] if bb else None,
        "top_ask_size": ba[1] if ba else None,
        "bid_levels": len(bids),
        "ask_levels": len(asks),
    }
    if bb and ba:
        out["spread_c"] = round((ba[0] - bb[0]) * 100.0, 4)
        out["mid"] = round((ba[0] + bb[0]) / 2.0, 6)
    for c in (1, 2, 5):
        d = c / 100.0 + 1e-9
        out[f"bid_depth_{c}c"] = round(sum(s for p, s in bids if p >= bb[0] - d), 3) if bb else None
        out[f"ask_depth_{c}c"] = round(sum(s for p, s in asks if p <= ba[0] + d), 3) if ba else None
    out["top_bids"] = [[p, s] for p, s in bids[:10]]
    out["top_asks"] = [[p, s] for p, s in asks[:10]]
    return out


def fetch_book(token_id: str) -> dict | None:
    try:
        return http_json("https://clob.polymarket.com/book?token_id=" + urllib.parse.quote(token_id))
    except Exception:  # noqa: BLE001
        return None


def fetch_trades(condition_id: str, scan_start: int, scan_end: int, max_pages: int = 6) -> list[dict]:
    rows: list[dict] = []
    url = (
        "https://data-api.polymarket.com/v2/trades?condition="
        + urllib.parse.quote(condition_id)
        + "&limit=1000&taker_only=true"
    )
    for _ in range(max_pages):
        try:
            resp = http_json(url)
        except Exception:  # noqa: BLE001
            break
        data = resp.get("data") or []
        stop = False
        for row in data:
            ts = row.get("timestamp")
            if not isinstance(ts, (int, float)):
                continue
            if ts < scan_start - 1:
                stop = True
                break
            if scan_start <= ts <= scan_end:
                rows.append(
                    {
                        "ts": int(ts),
                        "side": row.get("side"),
                        "price": row.get("price"),
                        "size": row.get("size"),
                        "token_id": row.get("token_id"),
                        "outcome_index": row.get("outcome_index"),
                        "wallet": row.get("proxy_wallet"),
                        "tx": row.get("transaction_hash"),
                    }
                )
        cursor = (resp.get("pagination") or {}).get("next_cursor")
        if stop or not cursor or not data:
            break
        url = (
            "https://data-api.polymarket.com/v2/trades?condition="
            + urllib.parse.quote(condition_id)
            + "&limit=1000&taker_only=true&cursor="
            + urllib.parse.quote(str(cursor))
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=float, default=720.0)
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument("--out", default=str(RAW / "snapshots.jsonl.gz"))
    args = parser.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)
    start = time.time()
    end = start + args.duration
    scan_start_i = int(start)
    scan_end_i = int(end)

    registry: dict[str, dict] = {}
    slug_windows: dict[str, dict] = {}  # slug -> {key, coin, period, window_start}
    snapshot_path = pathlib.Path(args.out)
    cycle = 0
    errors = 0
    print(f"scan start {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(start))} duration={args.duration}s", flush=True)

    with gzip.open(snapshot_path, "wt", encoding="utf-8") as fh, concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        book_pool = concurrent.futures.ThreadPoolExecutor(max_workers=8)
        while time.time() < end:
            tick = time.time()
            wanted = []
            for key, coin, period in FAMILIES:
                ws = window_start(period, tick)
                slug = f"{coin}-updown-{key.split('-', 1)[1]}-{ws}"
                wanted.append((key, coin, period, ws, slug))

            missing = [slug for *_, slug in wanted if slug not in registry]
            if missing:
                fetched = list(pool.map(fetch_metadata, missing))
                for slug, meta in zip(missing, fetched):
                    if meta and meta.get("tokens"):
                        for key, coin, period, ws, s in wanted:
                            if s == slug:
                                slug_windows[slug] = {
                                    "key": key,
                                    "coin": coin,
                                    "period": period,
                                    "window_start": ws,
                                }
                        registry[slug] = meta

            jobs = []
            active = []
            for key, coin, period, ws, slug in wanted:
                meta = registry.get(slug)
                if not meta:
                    continue
                active.append((key, slug, ws, period, meta))
                for idx, token in enumerate(meta["tokens"]):
                    jobs.append((key, slug, idx, token))

            futures = {book_pool.submit(fetch_book, token): (key, slug, idx, token) for key, slug, idx, token in jobs}
            per_market: dict[str, dict] = {}
            for fut in concurrent.futures.as_completed(futures):
                key, slug, idx, token = futures[fut]
                try:
                    book = fut.result()
                except Exception:  # noqa: BLE001
                    book = None
                if book is None:
                    errors += 1
                    continue
                meta = registry[slug]
                outcome = meta["outcomes"][idx] if idx < len(meta["outcomes"]) else str(idx)
                summary = parse_book(book, token)
                summary["outcome"] = outcome
                summary["outcome_index"] = idx
                per_market.setdefault(key, {"slug": slug, "tokens": []})
                per_market[key]["tokens"].append(summary)

            for key, slug, ws, period, meta in active:
                rec = per_market.get(key)
                if rec is None:
                    continue
                rec["window_start"] = ws
                rec["period_s"] = period
                rec["tokens"].sort(key=lambda x: x["outcome_index"])

            record = {
                "cycle": cycle,
                "ts": round(tick, 3),
                "iso": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(tick)) + "Z",
                "markets": per_market,
            }
            fh.write(json.dumps(record, separators=(",", ":")) + "\n")
            fh.flush()
            cycle += 1
            if cycle % 12 == 0:
                print(f"cycle {cycle} {record['iso']} markets={len(per_market)} errors={errors}", flush=True)
            sleep_for = args.interval - (time.time() - tick)
            if sleep_for > 0:
                time.sleep(sleep_for)
        book_pool.shutdown(wait=True)

    print(f"snapshots done cycles={cycle} errors={errors}", flush=True)

    # Save market metadata registry.
    with (RAW / "markets.json").open("w", encoding="utf-8") as fh:
        json.dump({"scan_start": scan_start_i, "scan_end": scan_end_i, "slug_windows": slug_windows, "markets": registry}, fh, indent=2)

    # Fetch trades for every market window that was sampled.
    trade_summary = {}
    (RAW / "trades").mkdir(exist_ok=True)
    scanned_slugs = set()
    with gzip.open(snapshot_path, "rt", encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            scanned_slugs.update(m["slug"] for m in rec["markets"].values())

    for slug in sorted(scanned_slugs):
        meta = registry.get(slug)
        if not meta or not meta.get("conditionId"):
            continue
        rows = fetch_trades(meta["conditionId"], scan_start_i, scan_end_i + 5)
        out_path = RAW / "trades" / f"{slug}.jsonl.gz"
        with gzip.open(out_path, "wt", encoding="utf-8") as gz:
            for row in rows:
                gz.write(json.dumps(row, separators=(",", ":")) + "\n")
        trade_summary[slug] = len(rows)
        print(f"trades {slug}: {len(rows)} rows", flush=True)

    with (RAW / "scan_meta.json").open("w", encoding="utf-8") as fh:
        json.dump(
            {
                "scan_start": scan_start_i,
                "scan_end": scan_end_i,
                "cycles": cycle,
                "book_errors": errors,
                "trade_rows": trade_summary,
            },
            fh,
            indent=2,
        )
    print("scan complete", flush=True)


if __name__ == "__main__":
    main()
