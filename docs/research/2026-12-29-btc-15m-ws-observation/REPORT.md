# Live WebSocket Microstructure Observation — `BTC 15m` (`4` Full Epochs)

- **Date:** `2026-12-29` (UTC capture span: `00:30:00Z – 01:30:00Z`, `60 min`, `4 × 900s` epochs)
- **Mode:** Read-only live WebSocket observation via `target/release/poly-as.exe feeds --discover --interval 15m --windows 4` (zero Rust edits, zero credentials, zero orders, zero `data/` changes)
- **Raw artifact (git-ignored):** `logs/research/2026-12-29-btc-15m-ws-observation/btc-15m-4w.jsonl` (`906,870,342` bytes, `SHA-256: 6aa0f444e80b23cd155bb1717e92a1398fb352194097f6c202cc375d3821e65b`)
- **Derived artifact:** [analysis.json](analysis.json)
- **Analyzer:** [analyze_15m_ws.py](analyze_15m_ws.py)
- **Fee & rebate schedule:** `BTC 15m` taker fee rate `0.05` (`C × 0.05 × p × (1 - p)`), maker fee `0`, rebates `0%` below `$200K` 30-day weighted maker volume (`3%` Tier 1, `15%` Tier 4)

---

## 1. Executive Verdict: **CONDITIONAL / NO-GO for `46-b`-style Near-Fair Market Making; Narrow Lead for Favourite-Maker (`> $0.75`) and Mid-Band Swing Pairing (`$0.30–$0.45`), NOT Cheap-Tail Buys**

> **Correction (`2026-12-29`):** Splitting the `4`-epoch markout by actual maker side (`Taker Sell` = maker **bought** `p`; `Taker Buy` = maker **sold** `p`, equivalent to synthetically **buying the opposite token at `1 − p`**) revealed a sign inversion in the initial band interpretation. The positive `< $0.25` print markout came from **makers SELLING `< $0.25`** (= buying `> $0.75` favourites), not buying `< $0.25`. See §4.1 below.

1. **Standard near-fair passive market making (`46-b` / `0.25–0.75`) is a `NO-GO` on `BTC 15m` too.**
   - Across `4` full epochs (`12,056` trade prints, `284,739` shares, `$145,017` taker flow), **`BTC 15m` is already `85.0%–92.5%` at a `1¢` spread** (median `1.0¢` in all `4/4` epochs).
   - Combined `UP + DOWN` passive-maker markout across all prints is **flat-to-negative** after `5s`: **`+0.07¢/sh` (`1s`), `+0.02¢/sh` (`5s`), `0.00¢/sh` (`15s`), `-0.49¢/sh` (`30s`), `-0.15¢/sh` (`60s`)**.
   - In the core `0.25–0.45` band (`55.5K` sh), maker markout lost **`-1.85¢/sh` (`15s`)** and **`-1.50¢/sh` (`60s`)**.
   - The `2026-12-22` scan's impression that `BTC 15m` moved "`8×` slower" (`0.5¢/1.0¢/3.0¢`) came from a single calm late slice (`04:18Z`). During this active `00:30–01:30Z` session (`BTC` `28–92 bps` epoch range), `BTC 15m` median `|Δmid|` was **`1.0–2.0¢` (`5s`), `3.0–4.0¢` (`15s`), `8.0–10.0¢` (`60s`)** — **`2×–8×` larger than the `0.5¢` half-spread**.
2. **Compared to `BTC 5m`, `BTC 15m` *does* have meaningfully better book physics:**
   - Top-of-book queues are **`3.4×–8.4×` thinner** (`158–386 sh` median vs `1,201–1,318 sh` on `BTC 5m`).
   - Combined gross spread pool is **`$23.73/min`** (`4,746 sh/min × 0.5¢`).
   - All-print markout (`0.00¢/sh` at `15s`) is far less toxic than `BTC 5m`'s `-1.21¢/sh` mean / `-2.20¢/sh` median (`-$2,064` over `81.7K sh` in the `Dec 22` scan).
3. **Corrected structural signal separating `@mo-money`'s profit from generic making:**
   - **Maker `BUY > $0.75` favourites (`= SELL < $0.25`) earned positive markout:** **`+1.39¢/sh` (`15s`, `+$710`)** and **`+2.30¢/sh` (`60s`, `+$1,172`)** across `50.9K` synthetic shares (plus `+0.56¢ / +1.03¢` direct on `10.3K` shares).
   - **Maker `BUY < $0.25` cheap underdogs LOST:** **`-1.26¢/sh` (`15s`) / `-1.33¢/sh` (`60s`)** direct (`4.2K sh`), and **`-0.89¢/sh` (`15s`) / `-2.22¢/sh` (`60s`)** synthetic (`47.2K sh`).
   - **Intraday swing pairing appeared in `4 / 4` epochs:** instantaneous `Up_ask + Down_ask < $1.00` occurred **`0.000%`** of the time, yet `min(Up_ask) + min(Down_ask)` was **`$0.201–$0.391`** (`4/4` epochs traded both `Up` and `Down` `<= $0.40`).
   - **`@mo-money` made `+$596.00` (`+37.8%` ROI on `$1,575.78` cost) on these exact 4 epochs:** winning `+$492.66` on `1798505100` by entering mid-band (`34¢–40¢`) and merging `Up @ 14¢` later (`pair_sum = 0.508`), and winning `+$153.70` on `1798506900` by buying the favourite (`56¢–90¢`, avg `78.6¢`) with a `1.4¢–3¢` cover (`pair_sum = 0.825`), with small equalized losses (`-$38.36`, `-$12.00`) on the other two.

---

## 2. Capture Health & Integrity

| Metric | Value |
| --- | --- |
| Epochs requested / observed / complete | `4 / 4 / 4` (`0` incomplete) |
| Shutdown reason | `completed_requested_windows` |
| Clock sync | `-31 ms` (`binance_rest_ms`, `drift=ok`) |
| Disconnections / stale / overflows | `0 / 0 / 0` (`health_drops = 0`, `reconnects = 0`) |
| Polymarket WS events | `book = 14,132`, `price_change = 2,655,240`, `trade = 12,056`, `bba = 37,552`, `tick_size = 8` |
| Binance Spot WS events | `bookTicker = 623,868`, `aggTrade = 61,408` |
| `LastTrade.side` vs live BBO alignment | `Up`: `4,396` aligned (`3,925 Buy`, `471 Sell`) vs `9` mismatches (`0.20%`). `Down`: `5,553` aligned (`5,216 Buy`, `337 Sell`) vs `27` mismatches (`0.48%`). |

*Note on `LastTrade` mirroring:* `89–94%` of prints on **both** `Up` and `Down` are taker `BUY`s (lifting the ask). `Up` and `Down` taker flows are therefore complementary rather than 1:1 duplicates, so combined `UP + DOWN` totals are reported for all-print markout and flow. Order-book depth and spread statistics are reported per single token (`Up` canonical) to avoid double-counting mirrored resting liquidity.

---

## 3. Per-Epoch Order-Book Geometry, Volatility, Flow & `@mo-money` Cross-Check

| Epoch (`UTC Start`) | Winner | `BTC` Range / Whip (`bps`) | `2-side` (`s`) | Spread Med (`@1¢`) | Top Bid (`sh`) | Depth `≤1¢` (`sh`) | `\|Δmid\|` `5s/15s/60s` (`¢`) | Swing `min(U)+min(D)` | `UP+DN` `MO15s` (`¢/sh`) | `UP+DN` `MO60s` (`¢/sh`) | `@mo-money` Pair Sum / PnL |
| --- | :---: | :---: | ---: | :---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: |
| `1798504200` (`00:30Z`) | `Up` | `28.2 / 16.3` | `845` | `1.0¢` (`92.5%`) | `306.2` | `1,027.2` | `2.0 / 3.5 / 9.0` | `$0.391` | `+1.029` | `-1.099` | `1.143` / `-$38.36` |
| `1798505100` (`00:45Z`) | `Down` | `31.8 / 15.3` | `828` | `1.0¢` (`85.0%`) | `157.6` | `581.0` | `2.0 / 4.0 / 8.0` | `$0.301` | `-0.083` | `+0.440` | `0.508` / `+$492.66` |
| `1798506000` (`01:00Z`) | `Up` | `92.2 / 53.7` | `822` | `1.0¢` (`91.0%`) | `246.8` | `1,152.5` | `1.0 / 3.0 / 10.0` | `$0.201` | `-0.216` | `-0.467` | `1.036` / `-$12.00` |
| `1798506900` (`01:15Z`) | `Down`* | `47.8 / 23.0` | `838` | `1.0¢` (`88.9%`) | `386.1` | `1,080.3` | `2.0 / 3.0 / 8.0` | `$0.331` | `-0.461` | `-0.341` | `0.825` / `+$153.70` |

*\*`1798506900` Gamma `closed` flag was still `false` at `01:31Z`; `Down` settlement is confirmed by the final-60s book (`Up --/0.1¢`, `Down 99.9¢/--`) and `@mo-money`'s exact closed payout (`780.17 - 626.47 = +$153.70`).*

### Phase Dynamics (`Up` Canonical, Range Across 4 Epochs)

| Epoch Phase | Two-Sided Seconds | Spread Med | `@1¢` % | Top Bid (`sh`) | Depth `≤1¢` (`sh`) | `UP+DN` `MO15s` | `UP+DN` `MO60s` |
| --- | :---: | :---: | :---: | :---: | :---: | ---: | ---: |
| `0–180s` (open) | `180` (`4/4`) | `1.0¢` | `92.2–93.3%` | `397–968` | `1,206–2,586` | `+1.34¢` (`+$286`) | `-1.02¢` (`-$218`) |
| `180–720s` (core) | `538–540` | `1.0¢` | `82.4–95.0%` | `157–361` | `486–1,054` | `-0.06¢` (`-$119`) | `+0.30¢` (`+$552`) |
| `720–840s` (pre-close) | `104–120` | `0.2–1.0¢` | `77.1–100%` | `45–60` | `334–1,737` | `-0.43¢` (`-$264`) | `-1.19¢` (`-$730`) |
| `840–900s` (final TWAP) | `0–5` | `0.2¢` | `80.0%` | `7,624+` | `10,769+` | `+0.77¢` (`+$96`) | `-0.80¢` (`-$11`) |

- The final `60s` TWAP window (`840–900s`) is effectively **one-sided and resolved** in `3/4` epochs (`0` two-sided seconds in `3/4` epochs, `5s` in the 4th).
- Queue depth shrinks sharply in `180–720s` (`157–361 sh`) and collapses to `45–60 sh` in `720–840s`, while tick size narrows to `0.001` below `$0.10`.

---

## 4. Pooled Flow, Fees, Markout Horizons & Price Bands (`UP + DOWN`)

| Metric | Value | Notes |
| --- | ---: | :--- |
| Total taker prints (`60 min`) | `12,056` (`200.9/min`) | `Up: 5,510`, `Down: 6,546` |
| Total shares / USDC | `284,739 sh` (`4,746/min`) / `$145,017` | `Up: $76.3K`, `Down: $68.7K` |
| Gross spread pool (`1¢` spread) | `$23.73/min` | Upper bound before queue share & adverse selection |
| Implied taker fees (`rate = 0.05`) | `$2,396.32` | `0%` rebate = `$0.00`; Tier 1 (`3%`) = `$71.89`; Tier 4 (`15%`) = `$359.45` |
| **Markout `+1s` / `+5s` / `+15s`** | **`+0.068¢` / `+0.017¢` / `-0.000¢`** | `+$194` / `+$48` / `-$0.25` |
| **Markout `+30s` / `+60s`** | **`-0.489¢` / `-0.151¢`** | `-$1,374` / `-$407` |
| **Markout to settlement (`3/4` closed)** | `+1.172¢/sh` (`+$2,672`) | Dominated by `1798505100` (`+$4,025`); noisy at `n=3` |

### Markout by Price Band (`UP + DOWN` Pooled)

| Price Band | Shares (`15s`) | `MO15s` (`¢/sh` / `$`) | `MO60s` (`¢/sh` / `$`) |
| --- | ---: | :---: | :---: |
| **`< $0.25`** | `55,143` | **`+1.23¢` (`+$679`)** | **`+3.14¢` (`+$1,619`)** |
| `$0.25 – $0.45` | `55,467` | **`-1.85¢` (`-$1,027`)** | **`-1.50¢` (`-$833`)** |
| `$0.45 – $0.55` | `41,930` | `-0.44¢` (`-$186`) | `+2.99¢` (`+$1,253`) |
| `$0.55 – $0.75` | `61,979` | `+1.38¢` (`+$854`) | `-1.30¢` (`-$804`) |
| **`> $0.75`** | `66,651` | **`-0.48¢` (`-$321`)** | **`-2.79¢` (`-$1,643`)** |

### 4.1 Correction: Effective Acquired-Token Buy Price (`Taker Sell` vs `Taker Buy`)

Pooling `Taker Sell` (maker **bought** `p`) and `Taker Buy` (maker **sold** `p` = synthetically **bought** opposite token at `1 − p`) inverted the `< $0.25` vs `> $0.75` interpretation. Splitting by actual maker side (`poly_bba` + `poly_book` mid series):

| Maker Role | Effective Buy Band | Fills | Shares | `MO15s` (`¢/sh` / `$`) | `MO60s` (`¢/sh` / `$`) |
| --- | --- | ---: | ---: | :---: | :---: |
| Direct Buy (`Taker Sell`) | `< $0.25` | `149` | `4,175` | `-1.26¢` (`-$52.7`) | `-1.33¢` (`-$55.6`) |
| Direct Buy (`Taker Sell`) | `$0.25 – $0.45` | `189` | `3,856` | `+0.50¢` (`+$19.3`) | `-5.82¢` (`-$224.3`) |
| Direct Buy (`Taker Sell`) | `$0.45 – $0.55` | `83` | `1,807` | `+0.43¢` (`+$7.7`) | `+8.74¢` (`+$157.9`) |
| Direct Buy (`Taker Sell`) | `$0.55 – $0.75` | `175` | `2,588` | `-2.31¢` (`-$59.8`) | `+3.81¢` (`+$98.5`) |
| Direct Buy (`Taker Sell`) | **`> $0.75`** | `332` | `10,298` | **`+0.56¢` (`+$57.7`)** | **`+1.03¢` (`+$105.8`)** |
| Synthetic Buy Opp (`Taker Buy`) | `< $0.25` | `2,154` | `47,239` | `-0.89¢` (`-$421.6`) | `-2.22¢` (`-$1,046.8`) |
| Synthetic Buy Opp (`Taker Buy`) | `$0.25 – $0.45` | `2,898` | `61,788` | `+1.54¢` (`+$952.9`) | `-1.76¢` (`-$1,085.3`) |
| Synthetic Buy Opp (`Taker Buy`) | `$0.45 – $0.55` | `1,825` | `35,778` | `-0.38¢` (`-$135.7`) | `+0.98¢` (`+$351.6`) |
| Synthetic Buy Opp (`Taker Buy`) | `$0.55 – $0.75` | `2,389` | `55,003` | `-2.00¢` (`-$1,101.9`) | `+0.04¢` (`+$21.6`) |
| Synthetic Buy Opp (`Taker Buy`) | **`> $0.75`** | `1,826` | `50,899` | **`+1.39¢` (`+$709.6`)** | **`+2.30¢` (`+$1,171.5`)** |

*Takeaway:* Buying cheap underdogs (`< $0.25`) was **negative** on both direct and synthetic prints. Buying favourites (`> $0.75`, i.e., taking the opposite side of retail lottery buys) was **positive** on both direct and synthetic prints.

### Queue-Drain Caveat

Our `queue_drain` metric counted `LastTrade.side == Sell` hitting the bid only (`471` `Up` prints, `337` `Down` prints), which gave `13%–40%` of minutes draining `>= 1×` top bid. Because **`~90%` of Polymarket takers execute as `BUY` on the opposite token** (equivalent to hitting the same token's bid via CTF mint/match), true effective bid-side queue drain is substantially higher than the `Sell`-only lower bound.

---

## 5. Exact Recommendation

1. **Do NOT invest engineering time modifying `lifecycle.rs` (`900s`) to run `46-b` or `g0p25_l2e40` on `BTC 15m`.** The `1¢` spread, `2×–8×` mid-move overshoot, and `-1.85¢/sh` adverse markout in `0.25–0.45` mean a standard near-fair dual-bid maker has no proven edge at `0%` rebate.
2. **Pre-register and test the three competing hypotheses offline across a fresh `48`-epoch (`12h`) `data/pristine-15m/` capture** (see [PREREG.md](PREREG.md)):
   - `fav_maker_75_92` (passive maker buying `> $0.75` favourites with cheap cover),
   - `mid_swing_30_45` (mid-band passive entry + delayed swing pairing + `MERGE`),
   - `cheap_buy_05_24` (refutation control testing whether buying `< $0.25` loses as §4.1 predicts).
3. **Sample-size caution:** `4` epochs (`1` hour, `1` UTC session) is a screening diagnostic, **not** a profitability proof. Settlement markout (`n=3`) and band splits are descriptive only.

---

## 6. Reproduction

```powershell
# Re-run analyzer on the saved capture (no network needed with --no-mo-money --no-resolutions)
python docs/research/2026-12-29-btc-15m-ws-observation/analyze_15m_ws.py `
  --input logs/research/2026-12-29-btc-15m-ws-observation/btc-15m-4w.jsonl
```
