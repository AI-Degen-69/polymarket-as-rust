"""Collect primary market-structure sources for the review response.

Read-only. Standard library only. No credentials.

Writes:
- raw/docs/*.md and raw/docs/data-api-v2-openapi.json
- raw/orderbooks/orderbooks_snapshot.json (Gamma metadata + CLOB books)
- raw/orderbook_depth_summary.json
- raw/latency_probe.json (HTTPS RTT from this workstation)
"""

from __future__ import annotations

import json
import pathlib
import time
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (research; polymarket-as-rust)"}
HERE = pathlib.Path(__file__).resolve().parent
RAW = HERE / "raw"
DOCS = RAW / "docs"
BOOKS = RAW / "orderbooks"
DOCS.mkdir(parents=True, exist_ok=True)
BOOKS.mkdir(parents=True, exist_ok=True)

DOC_URLS = {
    "fees.md": "https://docs.polymarket.com/trading/fees.md",
    "maker-rebates.md": "https://docs.polymarket.com/programs/maker-rebates.md",
    "taker-rebates.md": "https://docs.polymarket.com/programs/taker-rebates.md",
    "liquidity-rewards.md": "https://docs.polymarket.com/programs/liquidity-rewards.md",
    "market-making.md": "https://docs.polymarket.com/trading/market-making.md",
    "place-orders.md": "https://docs.polymarket.com/trading/place-orders.md",
    "prices-order-books.md": "https://docs.polymarket.com/market-data/prices-order-books.md",
    "data-api-v1-to-v2.md": "https://docs.polymarket.com/migrate/data-api-v1-to-v2.md",
    "changelog-predictions.md": "https://docs.polymarket.com/changelog/predictions.md",
    "data-api-v2-openapi.json": "https://data-api.polymarket.com/v2/openapi.json",
}


def http_get(url: str, timeout: float = 30.0) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read()


def get_json(url: str, tries: int = 3):
    for attempt in range(tries):
        try:
            return json.loads(http_get(url))
        except Exception:
            if attempt + 1 == tries:
                raise
            time.sleep(1.0 + attempt)


def fetch_docs() -> None:
    for name, url in DOC_URLS.items():
        data = http_get(url, timeout=45.0)
        (DOCS / name).write_bytes(data)
        print(f"doc {name}: {len(data)} bytes", flush=True)


def event_for_slug(slug: str):
    events = get_json(f"https://gamma-api.polymarket.com/events?slug={slug}")
    if isinstance(events, list) and events:
        return events[0]
    return None


def active_search_slug(prefix: str):
    data = get_json(
        "https://gamma-api.polymarket.com/public-search"
        "?q=Bitcoin%20Up%20or%20Down&limit_per_type=50&events_status=active"
    )
    for event in data.get("events", []):
        slug = event.get("slug") or ""
        if slug.startswith(prefix) and not event.get("closed"):
            return slug
    return None


def market_record(slug: str) -> dict | None:
    event = event_for_slug(slug)
    if not event:
        return None
    markets = event.get("markets") or []
    if not markets:
        return None
    m = markets[0]
    try:
        tokens = json.loads(m.get("clobTokenIds") or "[]")
    except Exception:
        tokens = []
    keep = {
        "slug": slug,
        "event_title": event.get("title"),
        "conditionId": m.get("conditionId"),
        "question": m.get("question"),
        "clobTokenIds": tokens,
        "outcomes": m.get("outcomes"),
        "orderMinSize": m.get("orderMinSize"),
        "orderPriceMinTickSize": m.get("orderPriceMinTickSize"),
        "feesEnabled": m.get("feesEnabled"),
        "makerRebatesFeeShareBps": m.get("makerRebatesFeeShareBps"),
        "clobRewards": m.get("clobRewards"),
        "spread": m.get("spread"),
        "bestBid": m.get("bestBid"),
        "bestAsk": m.get("bestAsk"),
        "volume": m.get("volume"),
        "liquidity": m.get("liquidity"),
        "active": m.get("active"),
        "closed": m.get("closed"),
        "endDate": m.get("endDate"),
    }
    return keep


def fetch_books(tokens: list[str]) -> list[dict]:
    books = []
    for token in tokens:
        book = get_json(f"https://clob.polymarket.com/book?token_id={token}")
        books.append(book)
    return books


def side_depth(levels: list[dict], best_price: float, is_bid: bool) -> dict:
    parsed = sorted(
        [(float(x.get("price") or 0.0), float(x.get("size") or 0.0)) for x in levels],
        key=lambda x: x[0],
        reverse=is_bid,
    )
    out = {
        "levels": len(parsed),
        "top_size": parsed[0][1] if parsed else 0.0,
        "top_price": parsed[0][0] if parsed else None,
        "depth_levels": {},
        "depth_within_cents": {},
    }
    for n in (1, 2, 3, 5, 10, 20):
        out["depth_levels"][str(n)] = round(sum(x[1] for x in parsed[:n]), 4)
    for cents in (1, 2, 3, 5, 10):
        dist = cents / 100.0 + 1e-9
        if is_bid:
            total = sum(sz for px, sz in parsed if px >= best_price - dist)
        else:
            total = sum(sz for px, sz in parsed if px <= best_price + dist)
        out["depth_within_cents"][str(cents)] = round(total, 4)
    return out


def summarize_book(book: dict) -> dict:
    bids = book.get("bids") or []
    asks = book.get("asks") or []
    bid_prices = [float(x.get("price") or 0.0) for x in bids]
    ask_prices = [float(x.get("price") or 0.0) for x in asks]
    best_bid = max(bid_prices) if bid_prices else None
    best_ask = min(ask_prices) if ask_prices else None
    return {
        "asset_id": book.get("asset_id"),
        "timestamp": book.get("timestamp"),
        "min_order_size": book.get("min_order_size"),
        "tick_size": book.get("tick_size"),
        "best_bid": best_bid,
        "best_ask": best_ask,
        "spread_cents": round((best_ask - best_bid) * 100, 3)
        if best_bid is not None and best_ask is not None
        else None,
        "bids": side_depth(bids, best_bid, True) if best_bid is not None else None,
        "asks": side_depth(asks, best_ask, False) if best_ask is not None else None,
    }


def collect_orderbooks() -> None:
    now = int(time.time())
    e5 = (now // 300) * 300
    e15 = (now // 900) * 900
    e1h = (now // 3600) * 3600
    slugs = {
        "btc-updown-5m": f"btc-updown-5m-{e5}",
        "btc-updown-15m": f"btc-updown-15m-{e15}",
        "btc-updown-1h": f"btc-updown-1h-{e1h}",
        "eth-updown-5m": f"eth-updown-5m-{e5}",
        "eth-updown-15m": f"eth-updown-15m-{e15}",
        "eth-updown-1h": f"eth-updown-1h-{e1h}",
        "sol-updown-1h": f"sol-updown-1h-{e1h}",
        "xrp-updown-1h": f"xrp-updown-1h-{e1h}",
    }
    for fam, prefix in (("btc-updown-4h", "btc-updown-4h-"), ("btc-updown-1d", "btc-updown-1d-")):
        found = active_search_slug(prefix)
        if found:
            slugs[fam] = found

    doc = {
        "fetched_start_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
        "note": "CLOB /book returns bids and asks sorted descending by price in some responses; summaries sort explicitly.",
        "markets": {},
    }
    for fam, slug in slugs.items():
        rec = market_record(slug)
        if not rec:
            print(f"skip {fam}: no event for {slug}", flush=True)
            continue
        entry = {"market": rec, "book_snapshots": []}
        repeat = 5 if fam == "btc-updown-5m" else 1
        for i in range(repeat):
            if i:
                time.sleep(15)
            fetched_at = int(time.time())
            books = fetch_books(rec["clobTokenIds"])
            entry["book_snapshots"].append(
                {
                    "fetched_at_unix": fetched_at,
                    "fetched_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(fetched_at)),
                    "books": books,
                }
            )
        doc["markets"][fam] = entry
        print(f"orderbook {fam}: {slug} snapshots={len(entry['book_snapshots'])}", flush=True)

    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now))
    out = BOOKS / f"orderbooks_{stamp}.json"
    out.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    (BOOKS / "orderbooks_snapshot.json").write_text(
        json.dumps(doc, separators=(",", ":")), encoding="utf-8"
    )

    summary = {"fetched_at_utc": doc["fetched_start_utc"], "source_file": out.name, "markets": {}}
    for fam, entry in doc["markets"].items():
        snaps = []
        for snap in entry["book_snapshots"]:
            per_outcome = []
            for book in snap["books"]:
                s = summarize_book(book)
                s["fetched_at_unix"] = snap["fetched_at_unix"]
                per_outcome.append(s)
            snaps.append(per_outcome)
        summary["markets"][fam] = {
            "slug": entry["market"]["slug"],
            "metadata": {
                k: entry["market"].get(k)
                for k in (
                    "orderMinSize",
                    "orderPriceMinTickSize",
                    "feesEnabled",
                    "makerRebatesFeeShareBps",
                    "clobRewards",
                    "spread",
                    "bestBid",
                    "bestAsk",
                    "volume",
                    "liquidity",
                )
            },
            "snapshot_count": len(snaps),
            "first_snapshot": snaps[0] if snaps else None,
        }
    (RAW / "orderbook_depth_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )


def latency_probe() -> None:
    now = int(time.time())
    e5 = (now // 300) * 300
    tokens_event = event_for_slug(f"btc-updown-5m-{e5}")
    token = ""
    if tokens_event:
        m = (tokens_event.get("markets") or [{}])[0]
        try:
            token = json.loads(m.get("clobTokenIds") or "[]")[0]
        except Exception:
            token = ""
    endpoints = {
        "clob_time": "https://clob.polymarket.com/time",
        "gamma_event": f"https://gamma-api.polymarket.com/events?slug=btc-updown-5m-{e5}",
        "data_api_user_stats": "https://data-api.polymarket.com/v2/user-stats?user=0xc2ad03f79ca3f3c17d8c7de2612ce0c89b7d40ed",
    }
    if token:
        endpoints["clob_book"] = f"https://clob.polymarket.com/book?token_id={token}"
    samples = []
    for name, url in endpoints.items():
        count = 15 if name == "clob_time" else 10
        times_ms = []
        statuses = []
        for _ in range(count):
            t0 = time.perf_counter()
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
                    status = r.status
                    r.read()
            except Exception as e:
                status = f"ERR:{e}"
            dt = (time.perf_counter() - t0) * 1000
            times_ms.append(round(dt, 2))
            statuses.append(status)
            time.sleep(0.1)
        ordered = sorted(times_ms)
        p = lambda f: ordered[min(len(ordered) - 1, int(f * (len(ordered) - 1)))]
        samples.append(
            {
                "name": name,
                "url": url,
                "count": count,
                "times_ms": times_ms,
                "statuses": statuses,
                "min_ms": ordered[0],
                "p50_ms": p(0.50),
                "p90_ms": p(0.90),
                "p99_ms": p(0.99),
                "max_ms": ordered[-1],
                "mean_ms": round(sum(times_ms) / len(times_ms), 2),
            }
        )
        print(f"latency {name}: p50={p(0.50)} p90={p(0.90)} ms", flush=True)
    doc = {
        "probe_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
        "host_note": "Windows workstation (home path), same machine used for the prior path1 measurements when referenced.",
        "method": "Sequential Python urllib GET; full response body read; wall time in ms via perf_counter.",
        "endpoints": samples,
    }
    (RAW / "latency_probe.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")


if __name__ == "__main__":
    fetch_docs()
    collect_orderbooks()
    latency_probe()
