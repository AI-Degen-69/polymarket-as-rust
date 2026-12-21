# BTC 5m Maker-Edge Research Report — Verification Handoff

- **Prepared:** `2026-12-22` (UTC).
- **Author:** OpenCode agent for `polymarket-as-rust`.
- **Purpose:** Let a fresh reviewer agent verify every claim, number, and conclusion before implementation continues.
- **Status:** Exploratory live research plus internal evidence synthesis. Not a strategy validation, not a profitability proof, not an implementation plan approval.
- **Reviewer instruction:** Read this report, then audit it against `raw/` and the original APIs. Try to refute the claims. Do not trust the summary tables without recomputing them.

---

## 1. Executive Summary

1. **Do not pivot to 1h/4h crypto markets.** That earlier recommendation was retracted. It requires new discovery/lifecycle work and 7–10 days of capture. The user rejected it as too slow.
2. **BTC 5m has profitable participants.** A non-random sample of 9 active BTC 5m accounts shows positive month and all-time PnL on all 9 accounts. Seven of the 9 had positive week PnL in the saved snapshot. Their day PnL was negative for 8 of 9, consistent with the current `1¢` regime being hostile even to experienced makers.
3. **The sampled 5m makers do not trade like `46-b`.** They are predominantly pure makers with broad price ladders:
   - 8 of 9 accounts had **zero taker-only fills** in the 5m sample. The 9th (`mopeytern`) is a pure taker exception.
   - They quote across the full price range, not only near `0.50`.
   - `46.4%–73.2%` of fills for the 8 maker accounts fall outside our current `[0.30, 0.65]` entry band.
   - They receive `11–126` fills per 5m window, versus `0.84` fills per window for our `46-b` control replay (`242` fills / `288` windows).
   - Many sampled accounts use both buys and sells (`oZbjLKy`, `ed2KAFE`, `lousy-llama`, `hairyrhino`, `smushyferret`, `crunchysquid`), so inventory recycling and split/merge operations likely matter.
4. **The current bot loses in the `1¢` regime because its mechanism does not match the profitable participants.** `46-b` posts only a tight dual bid near fair value. In `1¢` books with `~1,318` shares ahead at submit, it gets almost no fills and suffers negative markout (`-95.5 bps` at 5s in the `288w` control replay).
5. **The proposed next step is a 5m full-range ladder prototype with inventory recycling.** Test it first on existing 5m capture (`288w` hostile regime and Stage 6 data). No new week-long capture is required. The earlier “1–2 days” estimate is engineering/test time; a read-only offline check can give a first signal in hours.
6. **This proposal is a hypothesis, not a proven edge.** We have not shown that our small operator can replicate top-wallet PnL after latency, inventory risk, lack of maker rebates, and splits/merges.

---

## 2. Data Provenance and Reproducibility

### 2.1 Saved snapshot

- **Snapshot epoch:** `2026-12-21T21:48:55Z` (`1797889735`).
- **Windows requested:** `48` consecutive `btc-updown-5m-<epoch>` windows ending near `2026-12-21T21:45Z`.
- **Resolved windows:** `48`.
- **API endpoints used (read-only, no credentials):**
  - `https://gamma-api.polymarket.com/events?slug=btc-updown-5m-<epoch>`
  - `https://data-api.polymarket.com/v2/trades?user=<wallet>&limit=1000&taker_only=<bool>&start=<unix>&end=<unix>`
  - `https://data-api.polymarket.com/v2/user-stats?user=<wallet>`
  - `https://data-api.polymarket.com/v2/leaderboard?time_period=<day|week|month|all>&user=<wallet>`
  - `https://data-api.polymarket.com/v2/leaderboard?time_period=<day|week>&sort_by=PNL&category=<overall|crypto>&limit=50`
- **Collector script:** `docs/research/2026-12-22-5m-maker-edge-verification/collect_live_snapshot.py`
- **Control replay extractor:** `docs/research/2026-12-22-5m-maker-edge-verification/extract_control_288w.py`
- **Internal control artifact:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\experiments\2026-12-21_1c-gate-study\s7-s1-288w\ctrl_46b_spr2c\ctrl_46b_spr2c.jsonl` (`323.5 MB`).

### 2.2 Raw files

| File | Contents |
| --- | --- |
| `raw/windows_48.json` | Resolved window metadata (`slug`, `epoch`, `winner`, `conditionId`, `volume`). |
| `raw/trades/<label>.jsonl.gz` | Full 5m trade rows in the 48-window period for each sampled wallet (`taker_only=false`). |
| `raw/trades/<label>_taker_only.jsonl.gz` | Same-period taker-only rows. Empty except `mopeytern`. |
| `raw/wallet_api_snapshots.json` | Raw `user-stats` and all four leaderboard window responses for each wallet. |
| `raw/wallet_4h_summary.json` | Derived per-wallet metrics, histograms, per-window buy/sell/net positions. |
| `raw/leaderboard_snapshots.json` | Top-50 day/week overall and crypto boards at snapshot time. |
| `raw/stage7_control_288w_summary.json` | Extracted `46-b` control summary and fill/merge buckets. |
| `raw/pr_history.json` / `raw/pr_history.md` | All PRs returned by `gh pr list --state all --limit 500` (343 PRs at snapshot). |

### 2.3 Sample selection caveat

The 9 accounts are an **exploratory, non-random sample** identified during live leaderboard/activity exploration on `2026-12-21`. The list is not a random sample of all profitable 5m traders and is not a formal leaderboard ranking of 5m-only PnL. The reviewer should treat cross-account distributions as descriptive evidence, not as population statistics.

### 2.4 Trade-endpoint limitations (critical)

- The `/v2/trades` endpoint exposes fills only. It does **not** expose split/mint or merge operations.
- If an account creates outcome tokens via split and then sells them, trade-only net positions become negative. `oZbjLKy` and `ed2KAFE` show negative per-window net positions in `raw/wallet_4h_summary.json` (`trade_only_pnl_valid: false`).
- For those accounts, **do not interpret `trade_only_pnl_to_resolution_usd` as true PnL**. Use leaderboard PnL for profitability and trades only for observed fill behavior.
- For pure buy-only accounts (`sharpe-shooter`, `bayes-jumper`), settlement PnL from trade rows is exact before rebates because no sells/splits are observed and all net positions are non-negative. `raw/wallet_4h_summary.json` records this as `trade_only_pnl_valid: true`.
- Leaderboard day/week/month PnL is marked equity change net of flows, so it can include unrealized marks and combos. The extreme negative day/week values for `oZbjLKy` and `ed2KAFE` (`-$344,436` day, `-$534,883` week for `oZbjLKy`; `-$277,990` day, `-$431,730` week for `ed2KAFE`) are inconsistent with their 5m trade flow and likely reflect a non-5m/position mark. This is unresolved and flagged for review.

---

## 3. Verified Findings

### 3.1 Sampled 5m fill behavior (48-window period)

Source: `raw/wallet_4h_summary.json`. “Outside band” = fills with price `<0.30` or `>0.65`. Time is seconds relative to window start (`t=0`).

| Wallet | Active windows | 5m fills | Taker-only fills | Fills/window | Buys | Sells | Buy shares | Avg buy px | Outside `[0.30,0.65]` | Median clip | Median t (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| sharpe-shooter | 48 | 1,248 | 0 | 26.0 | 1,248 | 0 | 60,082 | 0.665 | 73.2% | 19.00 | 168 |
| bayes-jumper | 47 | 5,943 | 0 | 126.4 | 5,943 | 0 | 92,089 | 0.464 | 69.2% | 5.08 | 158 |
| smushyferret | 48 | 991 | 0 | 20.6 | 887 | 104 | 45,034 | 0.644 | 59.3% | 11.28 | 159 |
| hairyrhino | 47 | 873 | 0 | 18.6 | 810 | 63 | 40,551 | 0.610 | 53.9% | 11.25 | 149 |
| lousy-llama | 48 | 1,037 | 0 | 21.6 | 918 | 119 | 41,244 | 0.601 | 51.3% | 11.11 | 155 |
| oZbjLKy | 48 | 2,943 | 0 | 61.3 | 968 | 1,975 | 23,618 | 0.440 | 57.4% | 9.26 | 143 |
| ed2KAFE | 48 | 3,165 | 0 | 65.9 | 1,145 | 2,020 | 25,854 | 0.437 | 61.4% | 8.65 | 143 |
| crunchysquid | 48 | 1,097 | 0 | 22.9 | 968 | 129 | 41,604 | 0.609 | 46.4% | 11.86 | 170 |
| mopeytern | 47 | 525 | 525 | 11.2 | 382 | 143 | 26,874 | 0.366 | 61.1% | 100.00 | 171 |

Key observations:

- The 8 maker accounts had **zero taker-only rows**. `mopeytern` is a pure taker and is not comparable to the maker group.
- Every account traded a large share of fills outside our current `[0.30, 0.65]` band.
- Median clip sizes are small (`5.08–19.00` shares for makers). Fill counts are two orders of magnitude above our control replay.
- Price histograms and top exact levels are preserved in `raw/wallet_4h_summary.json`. Example (`sharpe-shooter`): buy fills by price decile span `0.0` through `1.0`, with the largest counts at `0.8` (`269`), `0.9` (`334`), and `0.5` (`192`); top exact levels are `0.85` (`68` fills), `0.95` (`63`), `0.91` (`49`), and `0.86` (`48`). (`wallet_4h_summary.json` uses the full 48-window snapshot; earlier chat cited 47-window exploratory numbers that are superseded by this saved snapshot.)

### 3.2 Profitability snapshot (API leaderboard, 2026-12-21T21:48:55Z)

Source: `raw/wallet_api_snapshots.json`.

| Wallet | Day PnL | Week PnL | Month PnL | All-time PnL | Maker rebate (all-time) | Taker rebate | Fees | Volume (USDC) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| sharpe-shooter | $-1,998.55 | $11,636.30 | $61,213.89 | $68,301.97 | $1,929.10 | $0.00 | $0.00 | $2,968,399 |
| bayes-jumper | $-4,344.48 | $2,954.57 | $21,651.20 | $24,688.75 | $1,711.00 | $0.00 | $0.00 | $4,233,338 |
| smushyferret | $-1,253.97 | $6,728.28 | $6,728.28 | $5,539.73 | $14.84 | $0.00 | $-19.69 | $584,951 |
| hairyrhino | $-2,710.00 | $11,551.96 | $11,551.96 | $10,092.00 | $20.02 | $0.00 | $-14.18 | $582,607 |
| lousy-llama | $-1,834.64 | $9,619.39 | $48,086.69 | $48,546.69 | $1,406.74 | $12.32 | $-592.07 | $3,879,578 |
| oZbjLKy | $-344,436.10 | $-534,882.97 | $9,175.71 | $11,107.73 | $4,170.58 | $0.00 | $0.00 | $3,930,851 |
| ed2KAFE | $-277,989.75 | $-431,730.46 | $12,493.57 | $13,868.26 | $4,331.88 | $0.00 | $0.00 | $4,626,216 |
| crunchysquid | $-3,768.79 | $7,492.97 | $7,492.97 | $6,893.45 | $6.16 | $0.00 | $-54.78 | $611,127 |
| mopeytern | $285.82 | $10,924.94 | $10,924.94 | $4,119.00 | $0.00 | $0.00 | $-6,706.02 | $366,452 |

Caveats:

- 8 of 9 accounts have negative day PnL. The current day is not a profitable day for this sample.
- 7 of 9 have positive week PnL. `oZbjLKy` and `ed2KAFE` have extreme negative week PnL despite positive month/all-time PnL; their weekly mark is unexplained by 5m trades.
- Maker rebates are material for `oZbjLKy`/`ed2KAFE` (`~$4.2k–$4.3k` all-time), but their trading PnL (all-time minus rebate) remains positive. For `sharpe-shooter`, `lousy-llama`, `hairyrhino`, rebates are `≤$1.9k` against `$10k–$68k` all-time PnL.
- A small operator below the rebate volume threshold receives `0%` maker rebate; this reduces expected edge and must be included in any replication test.

### 3.3 Current bot control replay, `288w` hostile `1¢` regime

Source: `raw/stage7_control_288w_summary.json`; full details in `docs/experiments/2026-12-21-stage7-1c-regime-and-gate-study.md`.

| Metric | Value |
| --- | ---: |
| Windows complete | 288 |
| Fills | 242 |
| Fills per window | 0.84 |
| Partial fills | 202 / 242 (83.47%) |
| Empty-queue fills | 6 / 242 (2.48%) |
| Mean volume ahead at submit | 1,318.129 shares |
| Median fill size | 4.0 shares |
| Mean fill size | 6.9639 shares |
| Merges | 110 (`100` maker, `10` taker_flatten) |
| Pairs merged | 807.276929 |
| Merge gain | `+$77.18944` (`+$149.125538` positive, `-$71.936098` negative) |
| Settlement PnL | `-$141.888017` |
| Net PnL | `-$64.938137` |
| Markout 1s / 5s | `-148.76 bps` / `-95.45 bps` |
| Entry-gate activations | 530 (1.84/window) |

Fill price buckets: `0.30–0.65` `216`, `<0.30` `11`, `>0.65` `15` (min `0.08`, max `0.95`). Note: this bucket over all fills is not the same as entry price because merges/flatten activity spans time; use the replay JSONL if entry-level analysis is needed.

Merge pair-cost buckets:

| Pair cost | Events | Pairs | Gain |
| --- | ---: | ---: | ---: |
| `<0.75` | 13 | 243.231509 | `+$121.457027` |
| `0.75–0.90` | 23 | 136.366929 | `+$22.578110` |
| `0.90–0.99` | 27 | 88.44 | `+$5.055401` |
| `0.99–1.00` | 5 | 3.5 | `+$0.035000` |
| `>=1.00` | 42 | 335.738491 | `-$71.936098` |

### 3.4 Internal evidence synthesis (prior docs, not newly recomputed here)

The following comes from existing repository reports and was reported by the internal evidence subagent. The reviewer should spot-check the cited docs:

- **Stage 6 `46-b` (`321w`, Dec 09–17):** `+$79.36` total, `+$0.2472/w`. Ex-top-5 `+$3.14`; ex-top-10 `-$20.12`. Replay-only, sparse pool, single regime. Source: `tournament/stage-6/dashboard/record.json`, `docs/experiments/2026-12-21-stage7-1c-regime-and-gate-study.md`.
- **Stage 7 S1 replay (`288w`):** control `-$64.94`; `tox_off` identical; `spr_1c` `-$23.69`; `usd_50` `-$25.00`; `usd_150` `-$53.11`; `usd_100_ac` `-$43.31`; `usd_50_ac` `-$33.91`; `usd_100` `+$1.74` but ex-top-5 `-$7.85`, 14 stranded windows `-$108.31`. Source: same study.
- **Closed `NO_GO` families:** `mep_045`, dust tolerance/leg-1 cap, leg-1 constant notional, passive reducing hedge override, `admit-cancel` in deep `1¢` queues, `spr_1c`. Do not re-run these sweeps on the same data without a new mechanism.
- **Stage 7 Attempt 3 live-paper:** aborted at `425w`, Net `-$11.66`, MaxDD `$68.37` (`6.52%`), two Binance breaker trips (`W28`, `W277`), never pooled into `S7_POOLED_CONFIRM`. Source: `docs/experiments/2026-12-21-stage7-1c-regime-and-gate-study.md`, `tournament/stage-7/reports/live-paper.md`.
- **Microstructure shift:** `99.86%` of integer-cent two-sided 10s snapshots (`9,609/9,622`) at `1¢`; mean queue ahead `339.1 → 1,318.1` replay (`1,497.8` live); empty-queue fills `44.9% → 2.5%` replay (`1.4%` live); `46-b` toxic gate activations `203.0/w → 1.84/w` (`110×` collapse). Source: same study.
- **Lifecycle/discovery limitation (verified by code inspection):** lifecycle is hardcoded for 300-second epochs (`crates/risk-lifecycle/src/lifecycle.rs`, `epoch_duration_secs: 300`); discovery supports only `btc-updown-5m-` and `btc-updown-15m-` (`crates/feeds/src/discovery.rs`). No ETH/SOL/XRP discovery, no 1h/4h/daily market lifecycle support. This is why the 1h/4h pivot would not be quick.

### 3.5 External market-structure context (reported by subagent, not saved to raw API files)

The external research subagent queried Polymarket docs and live CLOB/Gamma data on `2026-12-21`. Treat as secondary evidence until re-fetched:

- Taker fee formula `fee = C × feeRate × p × (1 − p)`; maker fee `0`. Reported taker rates: BTC 5m/15m `0.05`; other crypto `0.01`; sports/finance/politics-elections `0.05`; some categories `0.01` or `0`. Docs: `https://docs.polymarket.com/trading/fees`.
- Maker rebates are volume-tiered: `0%` below `$200k` 30-day weighted maker volume, then `3%/7%/10%/15%`. Docs: `https://docs.polymarket.com/programs/maker-rebates`.
- Reported that the August 2026 `$1M` crypto liquidity-rewards program ended and sampled 5m/15m markets showed no active `clobRewards`. Reviewer should re-verify.
- Live order-book sampling reported `1¢` spreads with thousands of shares on the top side in BTC 5m/15m; longer markets (`1h/4h/1d`) showed wider spreads and thinner books. Not saved in `raw/`; this is context only.
- Order model: no in-place edit, cancel-replace loses queue priority; minimum order size `5` USDC notional; tick sizes vary (`0.01/0.001/0.0001`); crypto taker delay `150 ms` reported with planned `100 ms` change unconfirmed. Reviewer should verify against current docs before live execution.

---

## 4. Interpretation: Why 5m Has Profitable Makers and Why Our Bot Does Not

### What the saved data supports

- Profitable 5m accounts exist in the sampled leaderboard snapshot (positive month/all-time PnL).
- Their observable behavior is broad passive quoting across the price range with high fill counts and small clips. They are not just holding two tight bids near `0.50`.
- Our `46-b` control operates at the top-of-book mid with a narrow entry band and receives almost no fills in the deep `1¢` queue. Its fills have negative 5s markout.
- The current day is hostile even to top sampled accounts; a durable bot must survive these days rather than only perform in wide-spread regimes.

### What is not established

- That the top accounts' PnL comes primarily from a simple price ladder. They likely combine ladder quoting with inventory skew, fair-value modeling, splits/merges, risk limits, and possibly maker rebates.
- That a small remote operator with `~104 ms` home TCP latency (from earlier `docs/path1-measurement-results.md`) can replicate their fills and PnL.
- That any of these accounts is profitable specifically from BTC 5m alone; leaderboard PnL may include other markets/positions.
- That the sampled accounts are representative of all profitable 5m traders.

---

## 5. Proposed Next Experiment (Not Yet Run)

**Hypothesis H1:** A full-range passive ladder on BTC 5m, with small clips and strict inventory limits, increases fill count by `≥10×` and can produce positive net PnL in the existing `288w` `1¢` replay while keeping tail risk bounded.

**Hypothesis H2:** Removing the current `[0.30, 0.65]` entry band is required to access the fee/behavioral segments where sampled makers operate.

**Hypothesis H3:** Inventory recycling via sells/merges reduces stranded settlement loss relative to the current buy-only pair-merge cycle.

**Phase A (offline, existing data only):**

1. Build a read-only or prototype ladder simulator on the existing 5m replay data.
2. Quote multiple price levels on both outcomes, small clips, with inventory caps and risk limits.
3. Compare against `ctrl_46b_spr2c` on the same `288w` windows and Stage 6 data.
4. Pre-registered gate:
   - fills per window at least `10×` control (`≥8.4/w`);
   - Net PnL positive in replay;
   - Net PnL positive after removing top 5 windows;
   - no uncontrolled inventory/stranded tail;
   - markout at 1s/5s does not remain strongly negative.
5. If Phase A shows no fill/PnL improvement, stop the ladder line before touching production code.

**Phase B (only if Phase A passes):** integrate into paper engine, run forward paper on 5m, then consider small live capital. `1h/4h` remains out of scope.

**Expected time:** offline first signal in hours; integration/tests in 1–2 days if the offline result is positive. This is not a data-capture wait.

---

## 6. Contradictions, Retractions, and Corrections

1. **Earlier assistant recommendation to pivot to 1h/4h crypto markets — RETRACTED.** User rejected the time cost. Live 5m leaderboard evidence shows profitable 5m makers exist.
2. **Earlier assistant statement that the `1¢` regime has no positive expectancy — OVERGENERALIZED.** The evidence only shows that `46-b` and tested entry-gate variants lose. It does not prove all 5m strategies fail.
3. **Earlier assistant claim that cheap entries earn only a few cents — RETRACTED.** Existing Dev-21 evidence: entries `<$0.35` produced `+$25.69` Maker Merge Gain vs `-$12.69` Settlement Loss (`+$12.99` net); blocking `<$0.25/$0.30/$0.35` reduced Net PnL by `$1.94–$12.99`. Source: `docs/mandatory-flatten-root-cause-investigation.md` (from prior session).
4. **Entry-price band clarification:** there is no separate `min_entry_price` parameter. Effective floor `$0.30` comes from `max_entry_prob = 0.70`; ceiling `$0.65` comes from `max_entry_price`. The earlier mention of a `0.80` default was wrong; live logs show `Max Entry Prob: 70%`.
5. **Queue model:** `QueueDecay` was removed by PR #352. Conservative FIFO is now hardcoded in `paper-sim`; historical `queue_decay = "conservative"` remains only in sweep outputs/manifests for ledger compatibility. Do not reintroduce a selectable optimistic mode.
6. **`1¢` spread/deep-book regime:** treated as a fixed market datum, not a tunable parameter.
7. **PR #348 reviewer corrections:** second Binance breaker trip `W276 → W277` (`1797816600`); live Win% standardized to `fills > 0` denominator (`44.2%` on `425w`, `39.8%` on matched `288w`); `capture.log` `n=9,622` scoped to integer-cent two-sided 10s snapshots out of `10,403` total including `781` sub-cent `0.1¢` snapshots.
8. **Snapshot drift:** 47-window exploratory numbers from chat differ slightly from the saved 48-window snapshot (`2026-12-21T21:48:55Z`). Use the saved snapshot numbers in this report and `raw/` for verification; do not mix the two.
9. **Subagent `websearch` failure:** external research subagent reported `websearch` returned HTTP 402; external verification relied on live Polymarket docs/API and paper URLs. Third-party study numbers in subagent reports were not independently re-fetched into `raw/`.

---

## 7. Verification Checklist for the Reviewer

1. Read `docs/research/2026-12-22-5m-maker-edge-verification/SESSION_BRIEF.md` for full session/PR history.
2. Recompute section 3.1 from `raw/trades/*.jsonl.gz` + `raw/windows_48.json`. Confirm `taker_only` rows, fill counts, price band shares, median clip sizes.
3. Recompute section 3.2 from `raw/wallet_api_snapshots.json`. Re-query live API only to check drift; values will change over time.
4. Verify `raw/full` gzip files are complete and contain the exact filtered rows; check row counts against `wallet_4h_summary.json`.
5. Re-run `extract_control_288w.py` on the control replay JSONL and diff against `raw/stage7_control_288w_summary.json`.
6. Audit the claim that 8 of 9 sampled accounts are pure makers with zero taker-only fills; check `taker_only.jsonl.gz`.
7. Try to refute the interpretation that a ladder would work:
   - Find a failing counterexample in the sampled accounts (e.g., mix of buy/sell, negative day, extreme week marks).
   - Estimate adverse selection/markout for ladder fills; current replay has only `46-b` fills, not ladder fills.
   - Check whether `mopeytern` taker PnL or other accounts show the opposite mechanism.
8. Confirm no live trading or production behavior was changed by this research.

---

## 8. Open Questions for the Reviewer

1. What is the true PnL composition of `oZbjLKy` and `ed2KAFE` given negative trade-only net positions and extreme day/week leaderboard moves? Do they use splits/mints/merges?
2. Can a passive ladder at `~100 ms` latency achieve comparable fills once orders are behind existing queue depth at each level? We only measured top-of-book queue ahead for `46-b`.
3. How much of top-wallet month/all-time PnL requires maker rebates above `$200k` 30-day weighted volume? The sample suggests trading PnL is positive without rebates for large accounts, but not proven for all.
4. Does a full-range ladder remain profitable in the current `1¢` regime without causing large unpaired inventory tail risk?
5. Are there enough independent windows to distinguish ladder edge from concentration/luck? Pre-register gates before running Phase A.

---

## 9. File Index

| Path | Use |
| --- | --- |
| `docs/research/2026-12-22-5m-maker-edge-verification/REPORT.md` | This report. |
| `docs/research/2026-12-22-5m-maker-edge-verification/SESSION_BRIEF.md` | Full session and PR brief for another agent. |
| `collect_live_snapshot.py` | Reproducible API snapshot collector (fixed snapshot epoch). |
| `extract_control_288w.py` | Control replay summary extractor. |
| `raw/README.md` | Raw-file manifest and caveats. |

---

**Task complete for this report? No — reviewer verification is requested.** The author does not claim the proposed ladder strategy is validated or profitable.
