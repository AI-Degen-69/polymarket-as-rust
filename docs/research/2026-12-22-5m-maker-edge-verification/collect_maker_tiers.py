"""Fetch maker-tier snapshots for the researched wallets.

Read-only. Standard library only. No authentication.

Writes raw/maker_tiers.json.

Run from the repository root:
    python docs/research/2026-12-22-5m-maker-edge-verification/collect_maker_tiers.py
"""

from __future__ import annotations

import json
import pathlib
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
RAW = HERE / "raw"
UA = {"User-Agent": "Mozilla/5.0 (research; polymarket-as-rust)", "Content-Type": "application/json"}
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


def main() -> None:
    payload = json.dumps({"addresses": list(WALLETS.values())}).encode()
    req = urllib.request.Request(
        "https://gamma-api.polymarket.com/v1/maker-tier/tiers",
        data=payload,
        headers=UA,
        method="POST",
    )
    raw = json.loads(urllib.request.urlopen(req, timeout=30).read())
    by_addr = {row["address"].lower(): row for row in raw.get("tiers", [])}
    out = {
        "fetched_at_unix": int(time.time()),
        "raw": raw,
        "by_label": {label: by_addr.get(addr.lower()) for label, addr in WALLETS.items()},
    }
    (RAW / "maker_tiers.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    for label, row in out["by_label"].items():
        print(label, row)


if __name__ == "__main__":
    main()
