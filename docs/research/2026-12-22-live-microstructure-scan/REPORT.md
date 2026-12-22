# Live Microstructure Scan — BTC 15m vs Lower-Fee Crypto Markets

**Date:** 2026-12-22  
**Scan window:** `2026-12-22T04:18:01Z` → `2026-12-22T04:30:01Z` (`720 s`)  
**Mode:** read-only live observation; no orders, credentials, production changes, or capture started.  
**Active protected capture:** PID `39320` (`feeds --discover --windows 12`) was left untouched. `data/pristine/` was untouched.

## Scope and Method

- Polled both outcome books of `13` market families every `5 s` (`144` cycles, `0` book errors).
- Source endpoints: Gamma `events?slug=...`, CLOB `book?token_id=...`, Data API `v2/trades?condition=...&taker_only=true`.
- Families: `BTC 5m` (reference), `BTC 15m` (high-fee comparison), `ETH/SOL/XRP 15m`, `BTC/ETH/SOL/XRP 1h`, `BTC/ETH/SOL/XRP 4h`.
- Verified live fee metadata: `BTC 5m` and `BTC 15m` use `rate = 0.05`; all other families use `rate = 0.01`. Maker fee is `0` in all markets. Taker fee formula: `C × rate × p × (1 - p)`, peaking at `50%` probability (`1.25¢/share` for `0.05`; `0.25¢/share` for `0.01`).
- Maker rebates are volume-tiered: `0%` below `$200k` 30-day weighted maker volume, then `3% / 7% / 10% / 15%`. Rebates are shown separately and are not added to markout.
- **Mirrored books:** the Up and Down books mirror each other (`bid size` on one token equals `ask size` on the opposite token). Queue depth is reported per token side. Pooling both tokens duplicates the same liquidity.
- **Mid move:** `|Δmid|` over `5 s / 15 s / 60 s` on the `5 s` snapshot grid.
- **Gross spread pool per minute:** `taker shares/min × median half-spread`. This is an all-maker upper bound; it ignores queue share, fill probability, and adverse selection.
- **Maker markout:** for each printed taker trade, treat a maker as counterparty at the print price and mark to the token mid `15 s` later (`5 s` snapshot grid). Positive is maker profit. It ignores queue position, fill probability, inventory unwind, and maker rebates (`maker fee = 0`). This is a screening proxy, not a backtest.
- Observed live books used finer `0.001` ticks below `$0.10` (e.g. `0.020 / 0.021`) despite Gamma `orderPriceMinTickSize = 0.01` on 15m/1h metadata. Docs describe a `tick_size_change` event; spread statistics use observed books.

### Phase Coverage

| Family | Window(s) sampled | Phase of window | Zero-sided snapshots | Caveat |
|---|---|---:|---:|---|
| `BTC 5m` | 3 windows (`1797912900`, `1797913200`, `1797913500`) | `60–99%` (partial first), `0–99%` (two full) | `43 / 144` | Rolls every 5 min |
| `BTC 15m`, `ETH/SOL/XRP 15m` | `*-updown-15m-1797912900` | `20.1–99.6%` | `22 / 22 / 20 / 7` of `144` | Second half through expiry |
| `BTC/ETH/SOL/XRP 1h` | `*-updown-1h-1797912000` | `30.0–49.9%` | `0` | Mid-window sample |
| `BTC/ETH/SOL/XRP 4h` | `*-updown-4h-1797901200` | `82.5–87.5%` | `0` | Near resolution; not mid-window |

## Core Comparison

`Depth` is shares within `1¢` of the touch on bid / ask (medians). `Markout 15s` is median `(mean; total USD; n)` in cents per share on matched trades.

| Market | Fee rate | Spread median / p90 (¢) | Top queue (sh) | Depth ≤1¢ bid / ask (sh) | Mid move 5s / 15s / 60s (¢) | Trades/min | Shares/min | Gross spread pool $/min | Markout 15s (¢/sh) | Taker fees on matched trades ($) | 15% maker rebate ($) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `btc-5m` | 0.05 | 1.0 / 1.0 | 1201 | 2719 / 2654 | 4.00 / 8.00 / 23.00 | 253.3 | 11134 | 55.67 | -2.20 (-1.21; -2064.19; n=2768) | 769.37 | 115.41 |
| `btc-15m` | 0.05 | 1.0 / 1.0 | 790 | 2767 / 2767 | 0.50 / 1.00 / 3.00 | 14.5 | 1016 | 5.08 | -0.50 (-0.55; -0.36; n=174) | 60.02 | 9.00 |
| `eth-15m` | 0.01 | 1.0 / 1.0 | 130 | 624 / 621 | 0.75 / 1.00 / 3.00 | 2.8 | 121 | 0.61 | -0.50 (0.00; -10.08; n=34) | 2.14 | 0.32 |
| `sol-15m` | 0.01 | 1.0 / 1.0 | 48 | 292 / 293 | 0.50 / 1.00 / 3.00 | 0.6 | 9 | 0.05 | -0.50 (-0.21; -0.46; n=7) | 0.09 | 0.01 |
| `xrp-15m` | 0.01 | 2.0 / 3.0 | 30 | 86 / 86 | 1.50 / 3.08 / 9.00 | 1.9 | 19 | 0.19 | 0.00 (0.64; 3.25; n=23) | 0.46 | 0.07 |
| `btc-1h` | 0.01 | 1.0 / 2.0 | 296 | 1152 / 1153 | 1.00 / 2.00 / 5.00 | 2.9 | 36 | 0.18 | 0.00 (-0.57; -2.31; n=35) | 1.05 | 0.16 |
| `eth-1h` | 0.01 | 1.0 / 2.0 | 56 | 289 / 291 | 1.00 / 1.50 / 2.50 | 0.9 | 14 | 0.07 | -1.00 (-0.77; -1.76; n=11) | 0.32 | 0.05 |
| `sol-1h` | 0.01 | 5.0 / 6.0 | 150 | 179 / 180 | 0.50 / 2.00 / 4.00 | 0.1 | 1 | 0.02 | -0.50 (-0.50; -0.04; n=1) | 0.02 | 0.00 |
| `xrp-1h` | 0.01 | 3.0 / 5.0 | 30 | 60 / 60 | 0.50 / 1.50 / 3.00 | 0.2 | 3 | 0.04 | 2.25 (3.42; 0.45; n=3) | 0.06 | 0.01 |
| `btc-4h` | 0.01 | 0.6 / 0.8 | 452 | 3355 / 3355 | 0.00 / 0.00 / 0.00 | 0.3 | 8 | 0.03 | 0.30 (0.30; 0.30; n=4) | 0.00 | 0.00 |
| `eth-4h` | 0.01 | 0.3 / 1.1 | 8 | 1000 / 1000 | 0.00 / 0.05 / 0.10 | 0.1 | 1 | 0.00 | 0.05 (0.05; 0.00; n=1) | 0.00 | 0.00 |
| `sol-4h` | 0.01 | 4.0 / 5.0 | 605 | 675 / 675 | 0.00 / 1.00 / 1.50 | 0.1 | 2 | 0.03 | 1.00 (1.00; 0.18; n=1) | 0.02 | 0.00 |
| `xrp-4h` | 0.01 | 1.4 / 2.1 | 94 | 534 / 534 | 0.00 / 0.05 / 0.15 | 0.3 | 22 | 0.15 | 0.47 (0.41; 1.47; n=4) | 0.03 | 0.00 |

## Findings

### 1. Lower fees do not create maker liquidity or flow

- `BTC 15m` traded `14.5` trades/min (`1,016` shares/min, `$372/min`), with `790` shares at the top and `2,767` shares within `1¢`.
- `ETH 15m` traded `2.8` trades/min (`121` shares/min) with `130` top shares; `SOL 15m` traded `0.6` trades/min (`9` shares/min) with `48` top shares; `XRP 15m` traded `1.9` trades/min (`19` shares/min) with `30` top shares.
- `BTC 15m` gross spread pool was `$5.08/min`, versus `$0.61/min` on `ETH 15m`, `$0.19/min` on `XRP 15m`, `$0.05/min` on `SOL 15m`, and `$0.18/min` on `BTC 1h`.
- `ETH/SOL 15m` match `BTC 15m` at a `1¢` median spread, but their top queues are `6×` and `16×` thinner. Their flow is `5×` and `25×` lower in trades/min (`8×` and `109×` lower in shares/min). `XRP 15m` is wider (`2¢`) with thin depth and flow.
- `SOL 1h` and `XRP 1h` quote wide spreads (`5¢` and `3¢`), but saw only `1` and `3` trades in `12` minutes. The spread cannot be harvested without flow.

### 2. Fee advantage is smaller than the liquidity gap

- At `p = 0.5`, taker fee is `1.25¢/share` on `BTC 15m` versus `0.25¢/share` on the lower-fee families.
- The taker fee is a cost to takers, not revenue to makers. Makers pay `0` and earn only tiered rebates on eligible fills.
- In this scan, `BTC 15m` paid `$60.02` in taker fees; a Tier 4 (`15%`) maker rebate on those fills is `$9.00` (`$1.80` at Tier 1 `3%`). On `ETH 15m`, the same rebate is `$0.32` (`$0.06` at `3%`) because flow is tiny.
- Lower taker fee therefore lowers the fee pool and the rebate pool. It does not compensate for `8×` lower gross spread pool on `ETH 15m`.

### 3. Fast mid moves are larger than the spread

- `BTC 15m` median `|Δmid|` is `0.5¢` in `5 s`, `1.0¢` in `15 s`, and `3.0¢` in `60 s`. Median half-spread is `0.5¢`. About `50%` of `5 s` moves and `78%` of `15 s` moves exceed the half-spread.
- `BTC 5m` moves are much faster (`4¢ / 8¢ / 23¢` at `5 s / 15 s / 60 s`).
- `BTC 1h` moves `1¢` in `5 s` and `2¢` in `15 s` against a `0.5¢` half-spread. Static quotes fill before repricing.
- On `BTC 5m`, the all-print maker markout is clearly negative: `-2.20¢/share` median and `-1.21¢/share` mean at `15 s`, totaling `-$2,064.19` over `81,679` matched shares (`n=2,768`). The Tier 4 rebate (`$115.41`) is far too small to cover this. This independently supports the closed BTC `5m` passive-maker direction.

### 4. BTC 15m maker economics are inconclusive, not positive

- `BTC 15m` markout at `15 s` is `-0.50¢/share` median and `-0.55¢/share` mean across `174` trades, but share-weighted total is only `-$0.36` over `12,189` shares. Sign flips from `+$26.92` at `5 s` to `+$54.30` at `30 s` to `+$25.42` at `60 s`.
- The sample is one late-window slice (`20–100%` of one `15m` epoch), with expiry drift and a few large prints. It gives no evidence of positive maker edge and no reliable evidence of negative edge.
- `ETH/SOL/XRP 15m` have only `7–34` matched trades; `1h` and `4h` have `0–35`. Those samples cannot establish maker profitability.

### 5. 4h sample is not evaluable for maker economics

- The `4h` markets were sampled at `82.5–87.5%` of their window, with outcomes nearly resolved (`BTC 0.995`, `ETH 0.996`, `XRP 0.983`, `SOL 0.863` median mid). `1–4` trades occurred per market in `12` minutes. Tight spreads on `BTC/ETH/XRP` reflect near-certain outcomes, not useful mid-window market making conditions.

## Recommendation

1. **Do not start a new capture on `ETH/SOL/XRP 15m`, `1h`, or `4h`.** Flow, depth, and gross maker pool are too small. The lower taker fee does not improve maker economics.
2. **Do not pre-register a `BTC 15m` strategy from this scan.** It is the only alternative market with usable flow (`1,016` shares/min) and depth (`2,767` shares within `1¢`), but `174` trades in one late-window slice cannot resolve its maker edge.
3. **If `BTC 15m` is pursued, run one longer read-only observation first** across `4–6` full `15m` epochs (`60–90 min`) with WebSocket book updates, then measure queue position, fill markout, and end-of-window behavior before deciding on any capture.
4. **Keep BTC `5m` closed.** The live markout reproduces the adverse-selection problem at much larger scale.

## Artifacts and Reproduction

- Collector: `docs/research/2026-12-22-live-microstructure-scan/scan_live_microstructure.py`
- Analyzer: `docs/research/2026-12-22-live-microstructure-scan/analyze_scan.py`
- Raw snapshots: `raw/snapshots.jsonl.gz` (`302,354` bytes, SHA-256 prefix `83D14B2F7DE005AC`)
- Market metadata: `raw/markets.json` (`22,179` bytes, SHA-256 prefix `831BD70A50DD6C78`)
- Scan metadata: `raw/scan_meta.json` (`679` bytes, SHA-256 prefix `A3A3F0FB62C76DCD`)
- Computed metrics: `raw/analysis.json` (`99,059` bytes, SHA-256 prefix `DAB8EF1893C841CC`)
- Trades: `raw/trades/*.jsonl.gz` (`15` files)

Analyzer command (uses saved raw files; no network):
```powershell
python docs/research/2026-12-22-live-microstructure-scan/analyze_scan.py
```

Collector command (live network; overwrites `raw/`):
```powershell
python docs/research/2026-12-22-live-microstructure-scan/scan_live_microstructure.py --duration 720 --interval 5
```

Fee and rebate references: `https://docs.polymarket.com/trading/fees` and `https://docs.polymarket.com/programs/maker-rebates`, with local copies under `docs/research/2026-12-22-5m-maker-edge-verification/raw/docs/`.
