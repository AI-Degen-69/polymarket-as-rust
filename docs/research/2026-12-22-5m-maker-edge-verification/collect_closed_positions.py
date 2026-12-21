"""Collect all-time CLOSED position books for the 9 sampled wallets.

Read-only. Standard library only. Aggregates realized PnL by market family and
saves compact per-wallet rows for independent recomputation.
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
HERE = pathlib.Path(__file__).resolve().parent
RAW = HERE / "raw" / "closed_positions"
RAW.mkdir(parents=True, exist_ok=True)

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


def main() -> None:
    out = {"wallets": {}}
    for label, user in WALLETS.items():
        t0 = time.time()
        rows = []
        cursor = None
        pages = 0
        capped = False
        while True:
            url = (
                "https://data-api.polymarket.com/v2/positions"
                f"?user={user}&status=CLOSED&limit=1000"
                "&sort_by=TIMESTAMP&sort_direction=ASC"
            )
            if cursor:
                url += f"&cursor={cursor}"
            data = get_json(url)
            page = data.get("data", [])
            rows.extend(page)
            pages += 1
            cursor = (data.get("pagination") or {}).get("next_cursor")
            if not cursor or not page:
                break
            if pages >= 500:
                capped = True
                break
        agg = collections.defaultdict(lambda: {"rows": 0, "realized_pnl": 0.0})
        compact = []
        for r in rows:
            fam = family(r.get("slug"))
            rp = r.get("realized_pnl") or 0.0
            agg[fam]["rows"] += 1
            agg[fam]["realized_pnl"] += rp
            compact.append(
                {
                    "slug": r.get("slug"),
                    "condition_id": r.get("condition_id"),
                    "outcome": r.get("outcome"),
                    "realized_pnl": r.get("realized_pnl"),
                    "total_size": r.get("total_size"),
                    "avg_price": r.get("avg_price"),
                    "end_date": r.get("end_date"),
                    "last_event_at": r.get("last_event_at"),
                }
            )
        with gzip.open(RAW / f"{label}.jsonl.gz", "wt", encoding="utf-8") as fh:
            for row in compact:
                fh.write(json.dumps(row, separators=(",", ":")) + "\n")
        out["wallets"][label] = {
            "user": user,
            "pages": pages,
            "rows": len(rows),
            "capped": capped,
            # Do not interpret this as account PnL: split legs and unredeemed
            # losing tokens distort position-level marks.
            "row_realized_pnl_sum_not_account_pnl": round(
                sum(v["realized_pnl"] for v in agg.values()), 2
            ),
            "families": {
                f: {"rows": v["rows"], "realized_pnl": round(v["realized_pnl"], 2)}
                for f, v in sorted(agg.items(), key=lambda kv: -kv[1]["rows"])
            },
            "secs": round(time.time() - t0, 1),
        }
        print(label, out["wallets"][label], flush=True)
        (RAW / "summary.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
