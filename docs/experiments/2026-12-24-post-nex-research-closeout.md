# Post-NEX 100 ms Research Closeout (2026-12-24)

**Status:** Closeout record for the `2026-12-24` research round (ledger entry drafted as `pending`; awaits fresh-context reviewer pass).  
**Scope:** Cold verification of `TW_bin` spot taker, `Momentum Maker` (`1,248w`), `g0p25_l2e40` expanded to `1,536w` (`2026-12-18..2026-12-23`), real Rust `Leg-1` notional caps (`$8` / `$10`) on `2026-12-23`, live 5-venue lead-lag probe, and cross-asset wallet audit (`0x73adf00f`).  
**Repository state:** Code and `DEFAULTS.json` unchanged (`main` at `8e80b5b`).

## 1. Pinned Inputs

- **Binary:** `target/release/poly-as.exe` SHA-256 `dcd56c6e35eb244ae30386c78f8e898a57c54bbfd7b4d38eccce5f86fb604a33`.
- **Previous 1,248w dataset (`2026-12-18..2026-12-22`):** See [2026-12-24-post-nex-1272w-g0p25-l2e40.md](2026-12-24-post-nex-1272w-g0p25-l2e40.md) and its pinned JSON.
- **New `2026-12-23` `Fahri-5` day (`288w`, `00:00–24:00Z`, `taker_delay_ms=100`, `fee_rate_e6=50000`, `0%` rebate, `20 ms` wire, `conservative` FIFO decay):**
  - `btc/2026-12-23.parquet` (`287.3 MB`) SHA-256 `c5d55dfafe52a5b1e3cfade5f74aaa708d715cc4173520b761d304ecc57fdf91`
  - `polymarket/2026-12-23.parquet` (`1,815.8 MB`) SHA-256 `8609ab6a22c3f822ea44f3f1aaf95f014cddcf5764941b4439dc146cb528ad6a`
- **On-chain post-NEX fills:** `post_nex_fills.parquet` (`nex_100ms`: `8,316,931` fills; `nex_150ms`: `7,792,124` fills).

## 2. Summary of Measured Results

### 2.1 Cold `1,248w` `Momentum Maker` Backtest (`FAIL`)

Tested `20` theory-driven Maker configs (`DEV 432w`: `Dec 19` + `Dec 20 H1`; `Cold OOS 816w`: `Dec 18`, `Dec 20 H2`, `Dec 21`, `Dec 22`) on TRUE Polymarket `exchangeTimestampMs` (`pm_exch`) with `1 ms` `last_trade_price` queue simulation, `0%` maker fee, `$0.25–$0.80` band, hard cutoff `t <= 240s`, `TTL = 15s`, `clip = 20sh`, `max_entries = 2`.

- **DEV `432w`:** `0 / 20` configs profitable (`-$221.40` to `-$821.80`; paired `<= $0.98`: `-$419.00` to `-$726.20`).
- **Cold OOS `816w` (`Q200`, `50 ms` cancel):**

| Config | `DEV 432w` | `OOS 816w` | `t-stat` (`OOS`) | `STRICT` (`OOS`) | `150 ms` Cancel (`OOS`) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `PRE_MOM_10s_2bp_BBO_FV0` | `-$488.80` | `-$1,686.00` | `-4.15` | `-$1,652.00` | `-$1,747.20` |
| `MOM_10s_3bp_BBO` | `-$221.40` | `-$923.20` | `-2.53` | `-$899.00` | `-$983.20` |
| `DIP_PMm3c_OFF1_FV2` | `-$734.20` | `-$901.40` | `-2.11` | `-$915.20` | `-$928.60` |
| `PRD_MOM_10s_2bp_FV0_P98` | `-$419.00` | `-$1,204.80` | `-7.61` | `-$1,207.60` | `-$1,143.40` |

- **Root cause (adverse selection, verified polarity `corr(p_up, win) = +0.573`):**
  - `2026-12-19` (`PRE`, `Q200`): filled `-3.42¢/sh` (`+15s` markout `-2.14¢`) vs unfilled `+3.79¢/sh` (`+15s` markout `+5.43¢`).
  - `2026-12-22` (`PRE`, `Q200`): filled `-7.88¢/sh` vs unfilled `+4.04¢/sh`.
  - Adding `Q1` (`TTL = 3s`) or complementary mint-matching (`Q200_MINT`) remained negative (`-$268.80` `Dec 19`, `-$873.80` `Dec 22`, `t = -3.33`).
  - `SHUFFLED_SANITY` on `OOS 816w`: `-$2,406.00` (`t = -5.49`), consistent with average entry `$0.584` vs `50%` shuffled win rate.

### 2.2 Reactive Taker Latency Wall (`CLOSED`)

- **`TW_bin` Spot Taker on `pm_exch` (`816w` OOS):** Earlier `RX_OLD` profit was a VPS receive-queue lag artifact (`receivedTimestampMs - exchangeTimestampMs` `p90 = 227–403 ms`). On `pm_exch`, `ALL 1,248w = -$108.91` (`t = -1.08`).
- **Live 5-venue probe (`480s`, `794,230` messages):** `pm_exch` repriced `+1¢` in `p50 = 38–91 ms` after BTC jumps. Simulated `eu-west-1` headroom `> 120 ms` (`20 ms` wire + `100 ms` NEX) was `0.0%` for `Binance Spot` and `0%` on `>= 4 bp` jumps across all 4 venues (`Spot`, `PERP`, `Coinbase`, `Deribit`).

### 2.3 `g0p25_l2e40` Expanded to `1,536w` (`2026-12-18..2026-12-23`, `INCONCLUSIVE`)

| Slice | `N` | Active | Fills | Net (`$`) | Fees (`$`) | `Maker` (`$`) | `PCross` (`$`) | `STL` (`$`) | `t-stat` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `2026-12-18` | `96` | `5` | `9` | `+$0.53` | `$0.18` | `+$0.65` | `+$1.10` | `-$1.03` | `+0.40` |
| `t1_l2hi_g25` (`Dec 19–20`) | `144` | `9` | `11` | `+$7.08` | `$1.02` | `$0.00` | `+$8.05` | `+$0.06` | `+1.51` |
| `t2_l2hi_g25` (`Dec 19–20`) | `288` | `16` | `27` | `+$4.20` | `$2.45` | `-$0.60` | `+$14.31` | `-$7.06` | `+0.58` |
| `2026-12-20 H2` | `144` | `10` | `16` | `-$14.42` | `$1.59` | `$0.00` | `+$9.33` | `-$22.15` | `-0.72` |
| `2026-12-21` | `288` | `28` | `62` | `+$15.43` | `$2.14` | `+$2.38` | `+$15.12` | `+$0.07` | `+1.73` |
| `2026-12-22` | `288` | `37` | `74` | `-$1.39` | `$2.66` | `+$1.73` | `+$17.32` | `-$17.78` | `-0.07` |
| `2026-12-23` (new) | `288` | `34` | `59` | `-$5.71` | `$4.40` | `-$6.62` | `+$27.52` | `-$22.21` | `-0.24` |
| **Total `1,536w`** | **`1,536`** | **`139`** | **`258`** | **`+$5.73`** | **`$14.44`** | **`-$2.47`** | **`+$92.75`** | **`-$70.11`** | **`+0.15`** |

- `MaxDD = $41.68`, `ex3 = -$9.93`, active win rate `65.5%`.
- Worst 4 windows (`-$66.00` of `-$91.27` total losses): `1798022100` (`-$19.89`, `39sh Up @ $0.51`), `1797768300` (`-$19.78`, `46sh Down @ $0.43`), `1797948000` (`-$19.78`, `46sh Down @ $0.43`), and `1798023000` (`-$6.55`, passive reducing-only Maker hedge bought `Down @ $0.97` at `t = 264.82s` during `PreExpiryLockout`).
- **Pre-existing `g0p25_l2e40` timing check (`1,248w`):** `0 / 199` fills occurred at `t >= 240s` and `0` `taker_flatten` merges executed, confirming a `TWAP60` + `t <= 240s` entry-cutoff ablation would be a near NO-OP.

### 2.4 Real Rust Replay: `Leg-1` Notional Caps on `2026-12-23` (`288w`)

| Arm | Net (`$`) | Fill Notional (`$`) | `ROI%` | `t-stat` | `MaxDD` (`$`) | `ex3` (`$`) | Worst (`$`) | Active | Fills | Win% |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| No cap (`$20`) | `-$5.71` | `$269.78` | `-2.12%` | `-0.24` | `$29.55` | `-$19.69` | `-$19.89` | `34` | `59` | `61.8%` |
| `CAP $8` (`l1c-8000000`) | `-$2.49` | `$114.55` | `-2.17%` | `-0.24` | `$11.84` | `-$10.64` | `-$7.65` | `29` | `43` | `58.6%` |
| `CAP $10` (`l1c-10000000`) | `-$3.03` | `$137.94` | `-2.20%` | `-0.25` | `$13.37` | `-$11.80` | `-$9.69` | `29` | `43` | `58.6%` |

Real `Leg-1` caps scaled down dollar PnL, `MaxDD`, and worst window by `~50–60%`, but did **not** improve `ROI%` or `t-stat`.

### 2.5 Cross-Asset Wallet Audit (`0x73adf00f`, `CLOSED`)

- **No cross-asset hedging:** `BTC 5m` vs `ETH 5m` (`1,173` matched windows) `corr(net_up) = -0.062`, `corr(pnl) = +0.030`; `SOL 15m` vs `BTC 15m` (`355` windows) `corr(net_up) = +0.064`, `corr(pnl) = 0.000`.
- **Only `Taker BUY` survived both `100 ms` and `150 ms` regimes**, but `60s` kill-or-keep audit disqualified it:
  - `ETH 5m` (`+$1,478.44`, `t = +2.56`): `+$1,235.70` (`83.6%`) came from `< $0.25` deep underdogs (`$0.25–$1.00`: `+$242.74` on `$53,600`, `+0.45%` ROI). Same-second taker crowding `2.5` vs market `1.6`.
  - `BTC 15m` (`+$284.17`, `t = +1.90`): `+$216.10` (`76.0%`) came from `< $0.25` (`$0.25–$1.00`: `+$68.07` on `$6,626`, `+1.03%` ROI). Same-second taker crowding `6.6` vs market `1.73` (`3.8×`).

## 3. Open Caveats

- Analysis scripts and raw `2026-12-23` sweep outputs live outside git; a fresh-context reviewer pass should verify hashes and numbers if promoting any claim to `adopted`.
- `g0p25_l2e40` remains statistically inconclusive (`t = +0.15` on `1,536w`); live mainnet remains hard-gated off.
