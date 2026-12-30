# BTC 5m Maker-Edge Research Report — Verification Handoff

- **Prepared:** `2026-12-22` (UTC).
- **Author:** OpenCode agent for `polymarket-as-rust`.
- **Purpose:** Let a fresh reviewer agent verify every claim, number, and conclusion before implementation continues.
- **Status:** Exploratory live research plus internal evidence synthesis. Not a strategy validation, not a profitability proof, not an implementation plan approval.
- **Reviewer instruction:** Read this report, then audit it against `raw/` and the original APIs. Try to refute the claims. Do not trust the summary tables without recomputing them.

---

## 1. Executive Summary

1. **Do not pivot to 1h/4h crypto markets.** That earlier recommendation was retracted. It requires new discovery/lifecycle work and 7–10 days of capture. The user rejected it as too slow.
2. **BTC 5m had profitable makers before Dec 19, but not in the current `1¢` regime.** A non-random sample of 9 active BTC 5m accounts shows positive month and all-time PnL on all 9 accounts. Seven of the 9 had positive week PnL in the saved snapshot. Post-NEX (Dec 19-21), 0 of the 8 sampled makers have positive `position_pnl` without rebates. The only clearly profitable sampled account post-NEX is the taker `dangerously-skip-permissions` (see §12 for what it actually does).
3. **The sampled 5m makers do not trade like `46-b`.** They are predominantly pure makers with broad price ladders:
   - 8 of 9 accounts had **zero taker-only fills** in the 5m sample. The 9th (`mopeytern`) is a pure taker exception.
   - They quote across the full price range, not only near `0.50`.
   - `46.4%–73.2%` of fills for the 8 maker accounts fall outside our current `[0.30, 0.65]` entry band.
   - They receive `11–126` fills per 5m window, versus `0.84` fills per window for our `46-b` control replay (`242` fills / `288` windows).
   - Many sampled accounts use both buys and sells (`oZbjLKy`, `ed2KAFE`, `lousy-llama`, `hairyrhino`, `smushyferret`, `crunchysquid`), so inventory recycling and split/merge operations likely matter.
4. **The current bot loses in the `1¢` regime because its mechanism does not match the profitable participants.** `46-b` posts only a tight dual bid near fair value. In `1¢` books with `~1,318` shares ahead at submit, it gets almost no fills and suffers negative markout (`-95.5 bps` at 5s in the `288w` control replay).
5. **The proposed next step is a 5m full-range ladder prototype with inventory recycling.** **REJECTED by independent verification; see §11.** Do not run Phase A as written. Test it first on existing 5m capture (`288w` hostile regime and Stage 6 data). No new week-long capture is required. The earlier "1-2 days" estimate is engineering/test time; a read-only offline check can give a first signal in hours.
6. **This proposal is a hypothesis, not a proven edge.** We have not shown that our small operator can replicate top-wallet PnL after latency, inventory risk, lack of maker rebates, and splits/merges.
7. **The profitable account post-NEX is a taker, not a maker.** §12 documents `dangerously-skip-permissions`: it buys both Up and Down in small taker clips throughout the window, holds to redemption, and earns ~3¢ gross per matched pair before ~1.6¢ fees. Its edge survives without rebates, but it is thin, high-variance per window, and unproven at remote latency.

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
- Leaderboard day/week/month PnL is marked equity change net of flows, so it can include unrealized marks and combos. The extreme negative day/week values for `oZbjLKy` and `ed2KAFE` (`-$344,436` day, `-$534,883` week for `oZbjLKy`; `-$277,990` day, `-$431,730` week for `ed2KAFE`) conflict with their activity cash flow and `user-pnl`. Addendum §10.2 documents the evidence: an unredeemed split-leg mark artifact, not a 5m trading collapse. The exact vendor code path remains unconfirmed.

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
- 7 of 9 have positive week PnL. `oZbjLKy` and `ed2KAFE` show extreme negative week PnL despite positive month/all-time PnL. Addendum §10.2 shows this is an evidenced leaderboard/position-mark inconsistency tied to unredeemed split legs, not a realized 5m trading loss.
- Maker rebates are material for `oZbjLKy`/`ed2KAFE` (`~$4.2k–$4.3k` all-time), but their trading PnL (all-time minus rebate) remains positive. For `sharpe-shooter`, `lousy-llama`, `hairyrhino`, rebates are `≤$1.9k` against `$10k–$68k` all-time PnL.
- A small operator below the rebate volume threshold receives `0%` maker rebate; this reduces expected edge and must be included in any replication test.

### 3.3 Current bot control replay, `288w` hostile `1¢` regime

Source: `raw/stage7_control_288w_summary.json`; full details in `docs/experiments/2026-12-21-1c-gate-study/2026-12-21-stage7-1c-regime-and-gate-study.md`.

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

- **Stage 6 `46-b` (`321w`, Dec 09–17):** `+$79.36` total, `+$0.2472/w`. Ex-top-5 `+$3.14`; ex-top-10 `-$20.12`. Replay-only, sparse pool, single regime. Source: `tournament/stage-6/dashboard/record.json`, `docs/experiments/2026-12-21-1c-gate-study/2026-12-21-stage7-1c-regime-and-gate-study.md`.
- **Stage 7 S1 replay (`288w`):** control `-$64.94`; `tox_off` identical; `spr_1c` `-$23.69`; `usd_50` `-$25.00`; `usd_150` `-$53.11`; `usd_100_ac` `-$43.31`; `usd_50_ac` `-$33.91`; `usd_100` `+$1.74` but ex-top-5 `-$7.85`, 14 stranded windows `-$108.31`. Source: same study.
- **Closed `NO_GO` families:** `mep_045`, dust tolerance/leg-1 cap, leg-1 constant notional, passive reducing hedge override, `admit-cancel` in deep `1¢` queues, `spr_1c`. Do not re-run these sweeps on the same data without a new mechanism.
- **Stage 7 Attempt 3 live-paper:** aborted at `425w`, Net `-$11.66`, MaxDD `$68.37` (`6.52%`), two Binance breaker trips (`W28`, `W277`), never pooled into `S7_POOLED_CONFIRM`. Source: `docs/experiments/2026-12-21-1c-gate-study/2026-12-21-stage7-1c-regime-and-gate-study.md`, `tournament/stage-7/reports/live-paper.md`.
- **Microstructure shift:** `99.86%` of integer-cent two-sided 10s snapshots (`9,609/9,622`) at `1¢`; mean queue ahead `339.1 → 1,318.1` replay (`1,497.8` live); empty-queue fills `44.9% → 2.5%` replay (`1.4%` live); `46-b` toxic gate activations `203.0/w → 1.84/w` (`110×` collapse). Source: same study.
- **Lifecycle/discovery limitation (verified by code inspection):** lifecycle is hardcoded for 300-second epochs (`crates/risk-lifecycle/src/lifecycle.rs`, `epoch_duration_secs: 300`); discovery supports only `btc-updown-5m-` and `btc-updown-15m-` (`crates/feeds/src/discovery.rs`). No ETH/SOL/XRP discovery, no 1h/4h/daily market lifecycle support. This is why the 1h/4h pivot would not be quick.

### 3.5 External market-structure context (re-reported and partially corrected in addendum §10.4)

The external research subagent queried Polymarket docs and live CLOB/Gamma data on `2026-12-21`. Treat section 3.5 as secondary where addendum §10.4 does not supersede it. Saved primary docs are under `raw/docs/`.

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
- That a small remote operator with `~104 ms` home RTT latency (addendum §10.4) can replicate their fills and PnL.
- That the sampled accounts are a random or representative sample of all profitable 5m traders. Addendum §10.1 reduces, but does not remove, the “other markets” caveat: all-time closed positions are almost entirely BTC 5m.

---

## 5. Proposed Next Experiment (Not Yet Run) - SUPERSEDED BY §11

> **Independent verification rejected this Phase A ladder hypothesis.**
> Read §11 before using this section. Keep the section only as history of the original proposal.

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
3. **Earlier assistant claim that cheap entries earn only a few cents — RETRACTED.** Existing Dev-21 evidence: entries `<$0.35` produced `+$25.69` Maker Merge Gain vs `-$12.69` Settlement Loss (`+$12.99` net); blocking `<$0.25/$0.30/$0.35` reduced Net PnL by `$1.94–$12.99`. Source: `docs/strategy-research/mandatory-flatten-root-cause-investigation.md` (from prior session).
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

1. ~~What is the true PnL composition of `oZbjLKy` and `ed2KAFE`...~~ **Resolved in §10.2:** both use split/redeem operations; the leaderboard loss is an API mark inconsistency, not a realized trading loss.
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
| `analyze_taker_dsp.py` | Derives the `dangerously-skip-permissions` taker profile and refreshes its 7-day activity summary. |
| `raw/taker_dsp_analysis.json` | Derived taker metrics (§12). |
| `raw/taker_dsp_activity_7d.json` | Saved 7-day activity-type totals for the taker account. |
| `raw/README.md` | Raw-file manifest and caveats. |

---

## 10. Follow-Up Addendum — Reviewer Point-by-Point Evidence

Added `2026-12-22` UTC after the first PR. This addendum answers the review questions and supersedes earlier uncertain statements where noted. All values below are pinned to the JSON files named in each subsection.

### 10.1 Isolated BTC 5m PnL and market-family composition

**7-day trade composition** (`raw/followup_7d_family_summary.json`, `raw/trades_7d/`):

- All 9 original sampled wallets have **100% of 7-day fills in `btc-updown-5m`**.
- `dangerously-skip-permissions` also has 100% `btc-updown-5m` 7-day fills (`100,853` rows; `raw/trades_7d/`).
- `bosona` is **not** a pure BTC 5m account: `70.95%` `btc-updown-5m`, `12.73%` `btc-updown-15m`, `9.19%` longer crypto, remainder other assets (`28,574` rows). Exclude `bosona` from BTC 5m-only conclusions.

**All-time CLOSED positions** (`raw/closed_positions/summary.json`, `collect_closed_positions.py`):

- Pagination completed without caps (`capped: false`) for every wallet.
- `sharpe-shooter` 14,757 rows: 100% BTC 5m.
- `bayes-jumper` 11,415 rows: 100% BTC 5m.
- `smushyferret` 1,143 rows: 100% BTC 5m.
- `hairyrhino` 1,158 rows: 1,157 BTC 5m, **1 BTC 15m** (`+$53.95` row mark).
- `lousy-llama` 7,505 rows: 7,436 BTC 5m, **69 BTC 15m** (`-$705.63` row mark).
- `oZbjLKy` 9,140 rows, `ed2KAFE` 9,851 rows, `crunchysquid` 1,163 rows, `mopeytern` 938 rows: 100% BTC 5m.
- **Do not sum row `realized_pnl` as account PnL.** For `sharpe-shooter` the row sum is `$8,642,817.01`, while `/v2/user-stats` all-time `realized_market_pnl` is about `$67,673`. Split legs and unredeemed losing tokens inflate row marks. Use these rows only for market-family classification.
- Supported conclusion: these accounts are **almost entirely BTC 5m traders**, not multi-market accounts. `lousy-llama` has a small BTC 15m component that is immaterial to family classification.

**Candidate checks** (`raw/followup_48w_candidate_summary.json`, `raw/taker_only_7d_summary.json`):

- `bosona`: in the saved 48-window 5m slice, 571 fills, 43 active windows (`13.28`/window), 77.4% outside `[0.30, 0.65]`, buy-only in that slice, median clip `12.24` shares. 7-day `taker_only=true` returned `1,460` rows, so it is not a pure maker.
- `dangerously-skip-permissions`: 7-day `taker_only=true` returned `73,981` rows; it is primarily a taker. All-time `/v2/user-stats` shows `realized_market_pnl` `$144,604.92`, maker rebate `$25,845.48`, taker rebate `$187,462.66`, fees `-$401,431.85`, volume `$20.33M`, `2,138,684` trades. Its PnL is not evidence for a passive maker ladder.
- 7-day `taker_only=true` was `0` rows for each of the 9 original sampled wallets except `mopeytern` (`11,661` rows). The 8 pure-maker classification stands.

### 10.2 `oZbjLKy` / `ed2KAFE` anomaly: activity cash flow versus leaderboard

Sources: `raw/anomaly_activity_summary.json`, `raw/anomaly_cashflow_summary.json` (`collect_anomaly_cashflow.py`, 1-week window `1797292800..1797894000`), `raw/positions/`, `raw/wallet_pnl_snapshots_v2.json`.

| Wallet | Period | SPLIT rows / USD | REDEEM rows / USD | MERGE USD | Reconstructed net cash flow | `/v2/user-pnl` position change | Leaderboard PnL |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| oZbjLKy | 7d | 1,995 / `$4,987,500.00` | 2,004 / `$4,394,940.64` | `$0` | **`+$473.68`** | `-$204.22` | `-$534,882.97` |
| oZbjLKy | 1d | 288 / `$720,000.00` | 288 / `$622,326.32` | `$0` | **`-$281.74`** | `-$196.44` | `-$344,436.10` |
| ed2KAFE | 7d | 1,995 / `$3,990,000.00` | 2,004 / `$3,263,653.48` | `$0` | **`-$2,526.81`** | `-$2,415.98` | `-$431,730.46` |
| ed2KAFE | 1d | 288 / `$576,000.00` | 288 / `$465,461.17` | `$0` | **`-$1,015.27`** | `-$373.94` | `-$277,989.75` |

Definitions:

- `raw/anomaly_cashflow_summary.json` computes signed activity cash flow as `SELL proceeds − BUY cost − SPLIT cost + REDEEM + MERGE + rebates`. It excludes open inventory marks, so it is a cash-flow cross-check, not full economic PnL.
- 7-day activity for both wallets contains no `MERGE`, `CONVERSION`, or withdrawal rows.
- The cash-flow total is small and close in sign and magnitude to `/v2/user-pnl` 1d/1w changes. It contradicts a real `$432k–$535k` weekly trading loss.

**Open-position mark artifact** (`raw/positions/*_summary.json`, fetched with `status=OPEN&filter_amount=0&include_archived=true`):

- `oZbjLKy`: 5,633 open rows; **5,629 have `current_price = 0`**; summed open `unrealized_pnl` = **`-$5,716,192.92`**.
- `ed2KAFE`: 5,395 open rows; **5,391 have `current_price = 0`**; summed open `unrealized_pnl` = **`-$4,516,627.08`**.
- For comparison, `/v2/user-stats` all-time `unrealized_pnl` for the same wallets is only **`-$82.31`** and **`-$146.42`**.
- `/v2/positions` also reports large open `realized_pnl` sums (`-$146k` / `-$173k`) that do not reconcile with `/v2/user-pnl` or `/v2/user-stats`.

**Assessment:** `/v2/positions` marks thousands of unredeemed losing split legs at zero against their cost. That single-sided leg accounting is the likely source of both the huge open-position `unrealized_pnl` and the finite-window leaderboard loss. The reported day loss is not reconciled by `/v2/user-pnl` or activity cash flow, and its hundreds-of-thousands scale matches the position-mark distortion. The exact vendor implementation and daily attribution are not proven. **Use `/v2/user-stats`, `/v2/user-pnl`, and `/v2/activity` for PnL and cash flow.** Do not use `/v2/positions` row sums as account PnL. The inconsistency itself is verified.

Consequence for the main report: these two wallets are **not** evidence that a profitable 5m maker can abruptly lose `$500k` in a week. They remain evidence of active, high-volume BTC 5m split/redeem market making.

### 10.3 Rebate-tier dependence

Sources: `raw/maker_tiers.json` (`collect_maker_tiers.py`, Gamma `POST /v1/maker-tier/tiers`, snapshot date `2026-12-21` unless noted), `raw/docs/maker-rebates.md`, `raw/wallet_pnl_snapshots_v2.json`.

Tier distribution for the 11 checked wallets:

| Tier | Rebate rate | Wallets |
| --- | ---: | --- |
| 0 / none | 0% | `mopeytern` (`$0` wV), `smushyferret` (`$110,662`), `hairyrhino` (`$109,985`), `crunchysquid` (`$110,397`) |
| 1 | 3% | `sharpe-shooter` (`$803,303`), `lousy-llama` (`$955,910`) |
| 2 | 7% | `bayes-jumper` (`$1.107M`), `oZbjLKy` (`$1.173M` own), `ed2KAFE` (`$1.216M` own), `bosona` (`$1.030M` own), `dangerously-skip-permissions` (`$959,847` own, snapshot `2026-12-20`) |

- Docs confirm: maker fee `0%`; maker rebate `0%` under `$200,000` 30-day maker weighted volume, then `3% / 7% / 10% / 15%`. Fees are funded by taker fees; BTC 5m/15m taker fee rate is `0.05`, all other crypto `0.01`.
- All-time maker rebate as share of all-time PnL is small for most sampled accounts: `sharpe-shooter` ~2.8%, `bayes-jumper` ~6.9%, `smushyferret` ~0.3%, `hairyrhino` ~0.2%, `lousy-llama` ~2.9%, `crunchysquid` ~0.1%, `mopeytern` 0%. It is material for `oZbjLKy` (`$4,170.58` vs ~`$11.1k` all-time, ~37.6%) and `ed2KAFE` (`$4,331.88` vs ~`$13.9k`, ~31.2%).
- A small operator below `$200k` 30-day weighted volume receives `0%` rebate. At `p=0.50`, one share generates `$0.0125` taker fee; a 5-share clip generates `$0.0625`. A Tier 1 3% rebate on that clip is `$0.001875`; Tier 2 7% is `$0.004375`. Rebate is not the primary mechanism for most sampled PnL; it is a meaningful cushion for two high-volume accounts. Phase A must be evaluated at `0%` rebate.

### 10.4 Live order-book depth, latency, and queue position

Sources: `raw/orderbooks/orderbooks_snapshot.json`, `raw/orderbook_queue_analysis.json` (`analyze_orderbooks.py`), `raw/orderbook_depth_summary.json`, `raw/latency_probe.json`.

**BTC 5m book** (5 snapshots 15s apart at `2026-12-21T23:15:00Z..23:16:04Z`, 2 outcomes each; 10 outcome-snapshots):

| Metric | Value |
| --- | ---: |
| Spread | `1¢` on all 10 outcome-snapshots |
| Best-bid range across snapshots | `0.15` to `0.83` |
| Top bid size: median / min / max | `1,352.39` / `10` / `2,388` shares |
| Top ask size: median / min / max | `828.88` / `10` / `2,323` shares |
| Bid depth within 1¢: median | `2,480.88` shares |
| Bid depth within 5¢: median | `9,324.38` shares |
| Median single bid level size | `730.77` shares |
| Median single ask level size | `733.30` shares |
| `orderMinSize` / tick | `5` shares / `0.01` at snapshot |
| `feesEnabled` / `makerRebatesFeeShareBps` | `true` / `10000` |
| `clobRewards` | `null` on all sampled markets |

- The 5-snapshot BTC 5m path moved from about `0.50/0.51` at `23:15:00Z` to `0.68/0.69` (outcome 0) at `23:15:16Z`, then `0.76/0.77` at `23:15:31Z`. Fair value can move many cents per 15 seconds.
- A 5-share clip posted at the best bid joins behind a median of ~`1,352` shares at that level. The existing control replay's mean volume ahead (`1,318.129` shares) is consistent with this live snapshot. The queue is **not** a small retail queue.
- `orderMinSize` is **5 shares**, per saved `place-orders.md`, not 5 USDC notional. Correct the earlier external-research statement.
- `makerRebatesFeeShareBps=10000` means 100% of taker fees are shared through the maker program; it does not mean a given maker receives a rebate. `clobRewards=null` is consistent with no separate liquidity-reward allocation on these sampled markets.

**Latency probe** (`raw/latency_probe.json`, Windows home workstation, sequential Python urllib full-response GET, `2026-12-21T23:16:04Z`):

| Endpoint | Samples | p50 ms | p90 ms | min / max ms |
| --- | ---: | ---: | ---: | ---: |
| `clob.polymarket.com/time` | 15 | 118.19 | 133.99 | 101.61 / 197.80 |
| `gamma-api.../events` | 10 | 45.12 | 89.64 | 29.63 / 101.86 |
| `data-api.../user-stats` | 10 | 119.79 | 126.65 | 105.32 / 132.11 |
| `clob.../book` | 10 | 104.48 | 117.27 | 81.79 / 118.50 |

- These are HTTPS round-trip times from the home operator machine, not exchange colocation latency. One-way delay is not directly measured.
- Relative to a 300-second window, `~104 ms` is small. Relative to a `15 s` fair-value repricing observed in the snapshots, it is material for cancel/replace and stale-quote risk. Maker orders can rest, but repricing and protective cancels are latency-bound.
- Crypto taker delay docs correction: saved `raw/docs/changelog-predictions.md` shows `50 ms` on Aug 17, raised to `150 ms` on Sep 4, and a Dec 18 maintenance note saying crypto markets launch on NEX with `150 ms` and plan to lower to `100 ms`. The live market endpoint on `2026-12-21` returned `itode: true` (delay flag) and legacy `seconds_delay: 0`. The exact active value is not exposed by these endpoints. **Do not state `50 ms` as the Dec 21 delay.** Verify order-status timing before live execution.
- This probe measures API latency only. It does not measure WebSocket feed lag, order-ack latency, or queue-position changes. Phase A replay must still apply conservative FIFO and a latency assumption.

**Queue/rebate implication:** at `0%` rebate and a median top-level queue of ~`1,352` shares, a new 5-share ladder quote needs enough real flow or cancellations ahead to fill. Full-range quoting creates more price levels, but each level has its own queue. The data supports testing a multi-level ladder; it does not prove fills will improve by `10×`.

### 10.5 Corrections to earlier statements

1. **Taker delay:** earlier report said `50 ms` current; saved changelog shows that was Aug 17. Sep 4 raised it to `150 ms`; Dec 18 note planned `100 ms`. Live `itode=true`. Treat exact current delay as unverified.
2. **Minimum order size:** earlier external note said `5 USDC notional`; saved docs and Gamma say **5 shares**.
3. **“PnL may include other markets”:** mostly resolved. 7-day fills are 100% BTC 5m for all 9 original wallets; all-time CLOSED positions are BTC 5m except 1 row (`hairyrhino`) and 69 rows (`lousy-llama`) of BTC 15m. `bosona` is the mixed candidate and is excluded from pure-BTC-5m claims.
4. **`oZbjLKy`/`ed2KAFE` weekly collapse:** not a real trading loss. Activity cash flow is roughly flat and `/v2/user-pnl` shows small changes. The leaderboard/positions marks are inconsistent with `/v2/user-stats` and are tied to unredeemed zero-price split legs.
5. **`/v2/positions` PnL:** never use row sums as account PnL; use `/v2/user-stats`, `/v2/user-pnl`, and `/v2/activity`.

### 10.6 Open questions after this addendum

1. What exact vendor calculation produces the finite-window leaderboard loss and the zero-price open-leg mark? We have evidence of the inconsistency, not vendor confirmation.
2. What is the true active crypto taker delay after Dec 18, and what does it imply for fill timing? Measure from live order acknowledgements before risking capital.
3. Can a 5-share ladder at multiple levels get filled behind `~700–1,300` shares per level in the `1¢` regime? Only the Phase A replay can test this against conservative FIFO.
4. Does the ladder stay positive at `0%` maker rebate and after adverse selection/markout? This remains unproven.

### 10.7 Additional reproducibility commands

```
python docs/research/2026-12-22-5m-maker-edge-verification/collect_market_sources.py
python docs/research/2026-12-22-5m-maker-edge-verification/analyze_orderbooks.py
python docs/research/2026-12-22-5m-maker-edge-verification/collect_maker_tiers.py
python docs/research/2026-12-22-5m-maker-edge-verification/collect_followup_wallets.py
python docs/research/2026-12-22-5m-maker-edge-verification/collect_closed_positions.py
python docs/research/2026-12-22-5m-maker-edge-verification/collect_anomaly_cashflow.py
```

---



## 11. Independent Verification Verdict (2026-12-22) - Ladder Hypothesis Rejected

An independent reviewer audited the full report, `raw/`, the `288w` control JSONL, and the saved Polymarket docs. Technical checks passed for sections 3.1, 3.3, 10.1, 10.2, 10.3, and 10.4, and `git diff c33d6a9..06445b9` showed no code changes outside the research folder. One labeling inaccuracy: section 3.2's `All-time PnL` column comes from `user_stats.realized_market_pnl`, not the `leaderboard.all` endpoint (`$41-$820` per-account difference).

### 11.1 Post-NEX maker performance refutes the main premise

Split in `raw/wallet_pnl_series/*_1w.json` at `2026-12-19T00:00:00Z` (after the Dec 18 NEX launch and the move to `1` tick books). Exact boundary values depend on the first/last sampled point; the signs are unchanged.

| Wallet | Role | Pre-NEX `position_pnl` (Dec 15-18) | Post-NEX `position_pnl` (Dec 19-21) | Post-NEX note |
| --- | --- | ---: | ---: | --- |
| sharpe-shooter | Maker, buy-only | `+$19,095` | **`-$6,821`** | negative all 3 days |
| bayes-jumper | Maker, wide ladder | `+$8,984` | **`-$6,478`** | negative all 3 days |
| smushyferret | Maker, clone group | `+$7,982` | **`-$1,032`** | zero trades Dec 19-20 |
| hairyrhino | Maker, clone group | `+$14,265` | **`-$2,507`** | zero trades Dec 19-20 |
| lousy-llama | Maker, clone group | `+$10,984` | **`-$1,867`** | zero trades Dec 19-20 |
| crunchysquid | Maker, clone group | `+$11,267` | **`-$3,621`** | zero trades Dec 19-20 |
| oZbjLKy | Maker, split+sell | `+$773` | **`-$397`** | post-NEX `economic_pnl` `+$107` from rebates |
| ed2KAFE | Maker, split+sell | `-$1,309` | **`-$592`** | post-NEX `economic_pnl` `-$108` |
| **8 makers total** | | **`+$72,043`** | **`-$23,314`** | **0 / 8 positive without rebates** |
| dangerously-skip-permissions | Taker | `+$2,591` | **`+$3,153`** | taker-only profitable post-NEX |

- The sampled makers earned their month/week PnL **before Dec 19**, in the wider-spread regime where our own `46-b` also earned `+$79.36` in Stage 6.
- In the current `1` regime, **0 of 8 sampled makers are positive on position PnL**. `oZbjLKy` is positive only on `economic_pnl` after rebates; `ed2KAFE` is negative even with rebates.
- The only clearly profitable active account post-NEX is the taker `dangerously-skip-permissions`. That does not support a passive maker ladder.

### 11.2 The 8 makers are not 8 independent strategies

- `oZbjLKy` and `ed2KAFE` share the same `wv_30d` in `raw/maker_tiers.json` (`3,776,626.659437`) and the same 7-day split/redeem counts (`1,995` splits, `2,004` redeems). They are consistent with one operator running two addresses.
- `smushyferret`, `hairyrhino`, `lousy-llama`, and `crunchysquid` have identical 7-day activity calendars (`raw/trades_7d/`): active Dec 15-18, **zero fills Dec 19-20**, active again Dec 21. Their 7-day fill counts and price-grid structure are also nearly identical. They are consistent with one cloned bot, not four independent successes.
- Effective independent maker evidence is therefore about **4 bots**, not 8 accounts. All 4 were unprofitable post-NEX.

### 11.3 Price-ladder behavior is not supported as the winning mechanism

Reviewer calculations from `raw/trades/` and `raw/trades_7d/`:

- `bayes-jumper` is the only clear wide buy-ladder bot (`35` price levels/window, median clip `5.08`, `27.2%` multi-price fills in the same second). It won the correct side in only `13/47` windows (`28%`), lost `-$1,016` over `48w`, and lost `-$6,478` post-NEX.
- `sharpe-shooter` and the 4 clones are not passive pair-merge ladders: median pair cost is `1.05-1.27` (above `$1.00`), median balance `0.31-0.37`, and `72%-78%` of out-of-band fills occur after `t=120s`.
- `sharpe-shooter` picked the winning side in `41/48` windows (`85%`) and earned only in `>0.65` (`+$844`, `+2.26` cents/share) while losing in `<0.30` (`-$265`) and `0.30-0.65` (`-$648`). This is dynamic quoting toward the favorite, not a symmetric full-range ladder.

### 11.4 Two structural barriers a simple ladder does not solve

1. **Pre-open quoting (`t < 0`):** rechecked from `raw/trades_7d/` using `timestamp < slug_epoch`. Pre-open fills are `24.6%` for `sharpe-shooter`, `10.9%` for `oZbjLKy`, `8.9%` for `hairyrhino`, `8.4%` for `smushyferret`, `8.0%` for `lousy-llama`, `7.9%` for `ed2KAFE`, `7.9%` for `crunchysquid`, and `5.7%` for `bayes-jumper`. The current bot starts quoting at `t >= 0`, after the queue is already built.
2. **Out-of-band queue is deeper, not thinner:** rechecked from `raw/orderbooks/orderbooks_snapshot.json` BTC 5m bids. Median bid-level size is `1,131.8` shares outside `[0.30, 0.65]` (`n=307`) versus `691.2` inside (`n=187`). Expanding the price band does not escape queue depth.

### 11.5 Decision and revised direction

- **Reject Phase A passive full-range ladder as originally specified.** Do not implement or backtest it on the old premise.
- Do not treat "profitable 5m makers exist" as evidence that an on-exchange passive ladder works in the current `1` regime. Their current-regime PnL is negative.
- The honest conclusion is narrower: the sampled makers had a profitable wider-spread regime before Dec 19, and the current `1` regime is hostile to both them and `46-b`.
- Any next hypothesis must first explain how to get filled **before or at window open**, with queue priority, or why a taker/immediate-execution mechanism can beat the observed `100-150ms`-class delay and fees. A dynamic favorite-quoting model (`sharpe-shooter`-like) is a separate hypothesis; the existing data show it also lost post-NEX, so it is not yet a validated path. The dual-side taker profile of `dangerously-skip-permissions` is analyzed in §12.
- Do not run new production changes or live capital without a new pre-registered hypothesis and fresh evidence.

---

## 12. Taker Follow-Up - What the Profitable Account Actually Does (dangerously-skip-permissions)

Added `2026-12-22` after the operator asked how `dangerously-skip-permissions` stays profitable after fees and before rebates. Metrics are derived by `analyze_taker_dsp.py` into `raw/taker_dsp_analysis.json` and `raw/taker_dsp_activity_7d.json`. The 7-day trade feed covers `2026-12-14T21:50:03Z` to `2026-12-20T11:00:42Z` (`1,424` windows).

### 12.1 Profile: dual-side taker buyer, not a market maker

- `100,853` fills, `100% BUY`, zero `SELL`.
- `1,403 / 1,424` windows (`98.5%`) trade both `Up` and `Down`.
- `73,981 / 100,853` fills (`73.4%`) are returned by `taker_only=true`. It is predominantly a taker with a maker component.
- Small, dense clips: median `10` shares per fill (top sizes `10`, `5`, `20`, `30`); median per window `61` fills, `41` distinct prices, `647` shares, `$303` cost.
- `0%` of fills occur at `t < 0`; median fill at `+125s` (`p10 +22s`, `p90 +238s`). It does not compete for pre-open queue.
- Activity feed (rolling 7 days to `2026-12-22T01:46Z`): `1,378` REDEEMs totaling `$530,577.54`; `0` SPLIT; `0` MERGE; `6` TAKER_REBATE payouts (`$2,166.52`); `6` MAKER_REBATE payouts (`$172.50`). It holds both legs to resolution and redeems the winner.

### 12.2 Where the gross PnL comes from (without rebates)

- Total shares `1,091,553` at average price `48.43¢` (`$528,604.54` cost; simple mean fill `48.11¢`).
- Shares are balanced across outcomes: `Up` `534,663` (`49.0%`), `Down` `556,890` (`51.0%`). Winner/loser share ratio `0.9906`; median per-window imbalance `12.9%`; imbalance toward the last-price favorite averaged about `-1.7%` (no directional prediction).
- Winner side: `542,789` shares at average `57.60¢`. Loser side: `547,947` shares at average `39.34¢`. Sum = `96.94¢` per matched pair against a `$1` payout.
- Gross before fees = payout `49.76¢/share` minus cost `48.43¢/share` = `1.34¢/share`, about `3.06¢` per `$0.97` pair.
- Near-simultaneous pairs (opposite-side fills within `2s`, `n=26,121`) have mean pair sum `0.9918` and median `1.0000`. The discount is not an instantaneous cross-book arb; it comes from time-separated dip entries across the 5-minute oscillation.
- Per-window gross (winner inferred from last fill): mean `+$10.38`, median `+$3.65`, stdev `$60.92`, positive in `749/1,403` windows (`53.4%`). Small edge, high count.
- Decomposition of inferred gross `$14,565`: matched-pair edge `$9,355` (`64.2%`) plus imbalance residual `$5,210` (`35.8%`). The residual has median `-$0.33` and stdev `$55.67` per window (`t ≈ 2.5`). Do not treat the imbalance residual as proven skill.
- Inferred gross `$14,565` vs actual `trade_pnl` `+$14,336.38` (`1.6%` gap from inferring the winner by last fill price).

### 12.3 Fee break-even and net (threshold correction)

- BTC 5m taker fee = `0.05 × shares × p × (1-p)`. At `49¢` per side the fee is `1.25¢/share` (`2.5¢/pair`). A `98¢` pair loses `0.5¢`. Break-even is `p_up + p_dn < 1 − 0.05 × (p_up(1-p_up) + p_dn(1-p_dn))`, about `< 97.5¢` at `50¢`, or `< 98.1¢` with a 25% taker rebate.
- Of `1,403` both-side windows: `882` (`62.9%`) have average pair cost `< $1.00`, only `687` (`49.0%`) are below fee break-even, and `735` (`52.4%`) are below rebate-adjusted break-even.
- Saved 1w series (`2026-12-15T00:00Z` to `2026-12-21T23:00Z`): gross `trade_pnl` `+$14,336.38`; fees `-$8,710.29` (`60.8%` of gross); position PnL after fees `+$5,626.09`; taker rebates `+$2,544.67` and maker rebates `+$217.31`; economic `+$8,388.07`.
- Post-NEX (`2026-12-19T00:00Z` to `2026-12-21T23:00Z`): gross `+$5,462.92`; fees `-$2,309.45`; position `+$3,153.48`; rebates `+$1,096.73`; economic `+$4,250.21`. Positive after fees and before rebates.
- All-time snapshot (`2026-12-21T23:00Z`): `2,138,684` fills, `41.90M` shares (`$20.33M`), gross `+$546,080.68`, fees `-$401,431.85`, position `+$144,648.83`, taker rebates `+$187,462.66`, maker rebates `+$25,845.48`, rewards `+$1,044.34`, economic `+$359,001.32`. Per share: `1.30¢` gross, `0.35¢` net after fees, `0.86¢` economic.
- Formula fee estimate on all fills is `$11,224` vs actual `$8,710`. The gap is consistent with the ~27% maker-fill share and window-boundary differences. Treat per-fill fee attribution as approximate.

### 12.4 Implications for the next hypothesis

- The only clearly profitable sampled account in the `1¢` regime is this dual-side taker. Its gross edge is ~`3¢` per matched pair, fees take ~`1.6¢`, and rebates add ~`0.5¢`.
- This does not validate a passive maker ladder. It suggests a separate pre-registered hypothesis: taker dual-side dip accumulation in small paired clips bought below fee-adjusted par, held to redemption.
- First gate is read-only offline replay on the existing Stage 7 `288w` capture (post-NEX full Up/Down books with timestamps): compute the fee-adjusted pair edge at each timestamp, apply latency `0/50/100/150/250 ms` and displayed-size limits, include settlement outcomes, and require positive net PnL with zero rebates at `150 ms` latency or worse before any code or live test.
- Until that gate passes, no strategy, config, or production changes. The account's exact trigger logic is inferred from fills only.
- **Update (2026-12-22) — gate executed, `NO_GO` (`0/4` arms passed):** See [2026-12-22-stage7-288w-taker-pair-gate.md](../../experiments/2026-12-22-stage7-288w-gates/2026-12-22-stage7-288w-taker-pair-gate.md). Instantaneous ask sum `< $0.975` occurred in only `9 / 848,877` (`0.0011%`) snapshots; all 4 arms lost heavily at every latency `0–250 ms` even before fees and with a `25%` taker rebate (`-$514.42` to `-$2,249.54` at `150 ms`, `0%` rebate).
- **Update (2026-12-22) - Binance lead-lag diagnostic & taker gate (`NO_GO` `0/4` on sparse stale-ask arms, strong `D1` signal):** See [2026-12-22-stage7-288w-binance-lead-lag-gate.md](../../experiments/2026-12-22-stage7-288w-gates/2026-12-22-stage7-288w-binance-lead-lag-gate.md). `L1-L4` missed `75%-93%` of arrivals (`1-4` fills at `150 ms`), failing coverage. However, `D1` measured post-arrival `+2s` mid drift of `+10.02¢` (`5 bps`, `n=133`) and `+19.49¢` (`10 bps`, `n=27`), leaving `+2.69¢/sh` and `+7.63¢/sh` net after entry taker fee at `L = 150 ms` (`+94 ms` Dublin Binance lag). Hypothesis-generating on seen `288w` data only; needs marketable-chase follow-up and fresh unseen capture.
- **Update (2026-12-22) - Binance lead-lag chase + full round-trip exit follow-up executed, `NO_GO` (`0/8` arms passed):** See [2026-12-22-stage7-288w-binance-lead-lag-followup.md](../../experiments/2026-12-22-stage7-288w-gates/2026-12-22-stage7-288w-binance-lead-lag-followup.md). At `L = 150 ms`, `0%` rebate: chase+exit `5 bps` arms lost `-$9.44` to `-$13.06`, hold `5 bps` lost `-$65.13`, and all `10 bps` arms failed coverage (`9-17` fills against `28` triggers); every arm had negative `exTop5` (`-$2.04` to `-$105.85`). Chase+exit nets were strongly positive at `0 ms` (`+$39` to `+$91`) and decayed to negative by `150 ms` as the ask moved away. Seen-data kill-test; closes the Binance spot lead-lag chase/exit path for `5m` in the `1c` regime.

---

**Task complete for this report? Yes - §12 records the taker follow-up; the ladder hypothesis remains rejected.** The author does not claim the taker mechanism is validated, replicable, or profitable at remote latency.

---

## 13. DSP Algorithm Reverse-Engineering (2026-12-22, read-only)

Added `2026-12-22` after the operator asked to reverse-engineer the `dangerously-skip-permissions` (DSP) algorithm and test a matching rule under latency and rebate warmup. Read-only research: no production code, config, capital, or capture changed. All numbers below are recomputed from the DSP ledger and the 166 overlap slugs in the sibling recorded dataset; working scripts stay in the temporary `dsp_align/` cache, not in the repository.

### 13.1 Data and method

- **28-day ledger:** `590,307` TRADE rows, `7,215` unique slugs, `2026-10-20` to `2026-11-16`, plus REDEEM and REBATE rows. `100%` of TRADE rows are BUY.
- **Overlap sample:** `166` slugs where DSP traded and sibling recorded books/prints exist (`14` runs, `11,130` TRADE rows). Books are compressed top-5 snapshots; aligned to a 50 ms grid (`6,000` offsets `0..300s`) per side.
- **Alignment:** CSV ledger timestamps trail tape exchange prints by a median `-2.20s` (`-2.03` to `-2.45s` per run). Fill analysis uses the exact matched print timestamp where available, else the per-run shift. Book alignment is noisy on older runs; `37` slugs from `6` late runs with best lag fit (`L` about `-0.5s`) form the `clean37` validation subset.
- **Resolution:** winner outcome from positive REDEEM rows (`$1` per winning share).
- **BTC features:** Binance `1s` klines for every overlap window; fair probability fit by logistic on standardized Brownian-bridge `z` score, trained on the first `75%` of slugs by slot time and evaluated only on the last `25%` (`test42`).

### 13.2 Verified 28-day economics (exact recompute)

| Item | Value |
| :--- | ---: |
| Trade base notional (`sum px*shares`) | `$4,815,630.45` |
| Trade USD incl. embedded fee | `$4,920,539.66` |
| Fees (`USD - base`, all taker) | `$104,909.21` (`2.18%` of base) |
| Redemption payout | `$4,927,528.52` |
| Gross before fees | `+$111,898.07` (`2.32%` of base) |
| Net trading after fees | `+$6,988.86` (`0.15%` of base) |
| Rebates (taker `$54,361.66` + maker `$7,526.21`) | `+$61,887.88` (`1.29%` of base) |
| Economic total | `+$68,876.74` (`1.43%` of base) |
| Taker fill rows / cash share | `326,108` (`55.24%`) / `72.56%` |
| Taker wV / maker wV | `1,502,738.78` / `536,486.18` |

- Fee formula confirmed per row: `fee = 0.07 * p * (1-p) * shares` (median `fee/wV = 0.0700`).
- **Rebate conflict remains open:** observed taker rebate is `51.8%` of taker fees but 30-day taker wV is about `1.6M`, which the published tier table maps to Platinum `25%`. Maker rebate is `0.01403 * maker_wV`, about `20.0%` of fee-equivalent, while published maker tiers map about `0.57M` wV to Tier 1 `3%`. Both observed rates are about `2x` or more above published tiers. Possible explanations: campaign rates, link-pooled wV, or a historical schedule. Verify our own wallet tier through the public tier API before relying on rebate economics.
- Average run rate: base `$171,987/day`, taker wV `$53,669/day`, fee `$3,747/day`.

### 13.3 Overlap sample economics (166 slugs, Nov 15-16)

| Slice | Fills/w | Shares/w | Both sides | Cheap `<0.50` | Avg px | Pair vwap med | Gross | Fees | Net | Net + 50% taker rebate |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| DSP all | `67.0` | `1,060.7` | `99.4%` | `64.7%` | `0.463` | `0.974` | `-$121.02` | `$1,422.42` | `-$1,543.44` | `-$832.23` |
| DSP taker | `28.8` | `624.6` | - | `63.4%` | `0.463` | - | - | `$1,422.42` | - | - |
| DSP maker | `38.7` | `445.2` | - | `65.6%` | `0.431` | - | - | `$0` | - | - |
| DSP clean37 | `74.3` | `1,190.0` | `100%` | `56.2%` | `0.486` | `0.997` | `+$88.26` | `$330.30` | `-$242.04` | `-$76.89` |
| DSP test42 | `77.3` | `1,248.0` | `100%` | `58.4%` | `0.483` | `0.992` | `-$298.58` | `$436.10` | `-$734.69` | `-$516.63` |

The overlap window itself is a losing sample for DSP even after an estimated 50% taker rebate. This fits the wider pattern: 28-day economic PnL depends on rebates (`60%` of it), and trading alone was about break-even.

### 13.4 Behavioral fingerprint (verified observations)

1. **Structure:** `100%` BUY, both sides in `99.4%` of windows, hold to redemption, zero pre-open fills. Median first fill `+6s`, last fill `+212s`; entries spread across the window (`p10 ~22s`, `p90 ~252s`).
2. **Clip shape:** taker clips are dominated by `30` shares (`166,970` rows, `67.6%` of taker USD), with `5`, `10`, `20`, `15`, `25` smaller tiers. `50`-share clips are `3,850` rows (`2.9%` of USD) and behave differently: higher price (median `0.54`), cheap only `35%`, deficit fraction `0.36`, later in the window (`p90 252s`). Maker fills are mostly fractional/partial rows.
3. **Entry timing is dip-buying, not BTC momentum:** on `clean37`, grid states at DSP taker fills differ from all grid states. Fill-state medians: ask `0.47` vs `0.51`; ask drawdown from 10s high `6c` vs `3c`; from 30s high `10c` vs `6c`; ask change over 10s `-2c` vs `0c`; ask vs 10s mean `+1.24c`; offset `114s` vs `150s`.
4. **Book-state trigger is only weakly separable:** logistic classifier on clean37 fill states gets `AUC 0.696` (`AP 0.025`); shallow decision tree `0.646-0.692` (`AP 0.017-0.021`). Fill states are enriched for dips and cheap prices, but no single threshold uniquely identifies DSP fills.
5. **Dip-bias confirmed on prints and BTC:** cheap-side fraction `63-66%` vs `36%` for all BUY prints; BTC signed move over prior `30s`/`60s` on DSP taker buys averages `-$5.96`/`-$9.37` with next `5s` `+$2.42`; only `42.3%` of taker buys are on the BTC-favored side versus `63.4%` cheap side. This is short-horizon reversion/dip buying.
6. **Size/state split:** `30`-share taker fills are cheap/dip (`cheap 0.582`, deficit `0.496`, px `0.450`); clips `>=45` (including `50`) buy the leading side at higher price (`cheap 0.386`, deficit `0.330`, px `0.539`) and look like a separate conviction/momentum add-on. High-price buys are often hedges against an inventory deficit (`deficit` rises from `0.41-0.47` at low/mid price to `0.54-0.67` at `0.7-1.0`).
7. **Pair discount is time-separated:** `sum_last` median is `1.01`; only `21-27%` of fills have `sum_last < 1`. Realized pair vwap median is `0.974` on the overlap, so the edge comes from accumulating dips over time, not from instantaneous `sum < 1` arbitrage.
8. **Adverse selection / markout:** pre-fee fill price vs actual hit: maker `0.4285` vs `0.4141` (`-1.4c`, adverse); taker `0.4608` vs `0.4686` (`+0.8c`). Post-fill markout is about `+1c` median at `+1s/+5s` and decays by `+30s`.

### 13.5 Reconstructed DSP rule (best fit, not unique)

The evidence supports a **dual-side dip-accumulation grid with a separate leader add-on**, not an instantaneous pair arb and not a passive maker ladder:

1. Active from roughly `4s` to `285s` after window open, on both `Up` and `Down`.
2. Per-side trigger: buy when the side's ask is below its recent rolling mean (`10-30s`) by about `2c`, or below its `10s` high by about `5-6c`, preferring prices `<= ~0.55`; per-side cooldown roughly `3-5s`.
3. Base clip `30` shares, with smaller `5/10/15/20/25` tiers and a separate `50`-share leader add-on later in the window when the side is leading.
4. Hybrid execution: taker crosses at the ask on stronger dips (`42.7%` of overlap fills, `55-59%` of cash), while resting maker orders add partial fills (`~30-40%` of fills). All positions are held to redemption; no exits.
5. Inventory imbalance is tolerated and partially hedged with higher-price buys on the other side.

### 13.6 Simulation test (taker-only, full 0.07 fee, no maker leg)

Rules simulate both sides independently, execute at the recorded ask after `latency`, start `4s`, end `285s`, clip `30`. Fee is `0.07*p*(1-p)*shares`; `net+50%` assumes half of taker fee is rebated. Totals are dollars over each sample (`all166` or `clean37`).

| Rule | Sample | Gross | Net | Net + 50% rebate | Gross | Net | Net + 50% (at `150ms`) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `mean_W30_d2_cd5` | all166 | `-$4,520` | `-$6,697` | `-$5,609` | `-$4,379` | `-$6,552` | `-$5,465` |
| `mean_W30_d2_cd5` | clean37 | `+$244` | `-$242` | `+$1` | `+$279` | `-$206` | `+$36` |
| `mean_W10_d2_cd5` | all166 | `-$3,409` | `-$5,297` | `-$4,353` | `-$3,161` | `-$5,047` | `-$4,104` |
| `mean_W10_d2_cd5` | clean37 | `-$128` | `-$611` | `-$369` | `-$45` | `-$528` | `-$287` |
| `dd_W3_d4_cd5` | all166 | `-$2,030` | `-$3,397` | `-$2,713` | `-$1,843` | `-$3,210` | `-$2,526` |
| `dd_W3_d4_cd5` | clean37 | `-$398` | `-$857` | `-$628` | `-$330` | `-$789` | `-$559` |
| `cheap_cap0.45_cd5` | all166 | `-$6,999` | `-$9,196` | `-$8,098` | `-$7,007` | `-$9,196` | `-$8,102` |
| `cheap_cap0.45_cd5` | clean37 | `+$204` | `-$244` | `-$20` | `+$257` | `-$190` | `+$34` |
| OOS fair e=`0.02` | test42 | `-$195` | `-$724` | `-$460` | - | - | - |
| OOS fair e=`0.04` | test42 | `+$36` | `-$420` | `-$192` | - | - | - |
| OOS fair e=`0.05` | test42 | `+$269` | `-$150` | `+$60` | - | - | - |
| DSP actual | test42 | `-$299` | `-$735` | `-$517` | - | - | - |

- **Latency is not the binding constraint on these rules:** moving from `0ms` to `150ms` shifts gross by only about `$20-40` over `37` windows and `$30-290` over `166` windows, because the top-of-book ask at a `1c` spread rarely moves inside `150ms`.
- **Full-sample gross is negative** for every dip/mean/cheap rule on `all166`; only the `clean37` subset reaches about break-even. That subset difference is a warning, not a green light: the older-run book alignment is noisy, and selecting the clean runs after seeing results is post-hoc.
- **OOS BTC-fair rule** matches DSP's loss in `test42` at `e=0.02`, and only turns positive after rebates at `e=0.05`. It also fails the behavioral fingerprint: both-sides fraction is `0.57-0.69` versus DSP `100%`, and it trades the Binance-implied side rather than dual-side dip accumulation. Binance `1s` closes also disagree with Polymarket resolution on some windows, so its fair value is not exact truth.
- DSP's own loss on `test42` (`-$735` net, `-$517` after 50% rebate) is reproduced level-wise by the OOS fair rule at `e=0.02` (`-$724` net), consistent with the overlap period being a genuinely adverse window rather than a modeling artefact.

### 13.7 Rebate warmup break-even (published tiers)

At price `p=0.45`: `fee/base = 0.07 * (1-p) = 3.85%` of base (`3.71%` of trade USD); `wV/base = 0.55`, so `$200k` wV equals `$363,636` base (`~$378k` trade USD). Climbing published taker tiers with zero gross edge costs:

| Tier | 30d wV | Rebate after | Cumulative net fee | Base at p=0.45 | Required cumulative gross edge |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Gold | `$200,000` | `10%` | `$14,000` | `$363,636` | `3.85%` |
| Platinum | `$1,000,000` | `25%` | `$64,400` | `$1,818,182` | `3.54%` |
| Diamond | `$4,000,000` | `40%` | `$221,900` | `$7,272,727` | `3.05%` |
| Obsidian | `$10,000,000` | `50%` | `$473,900` | `$18,181,818` | `2.61%` |

- **Throughput requirement:** holding Obsidian (`50%` standard taker) needs `$18.2M` base per 30 days, about `$606k` base/day at `p=0.45`. DSP's 28-day run rate is `$172k` base/day (all flow) and `$53.7k` taker wV/day, which reaches Gold in about `3.7` days and sits near Platinum (`~1.6M` 30d wV), not Obsidian. At the overlap per-window flow (`$491` base/window x `288` windows/day), warmup to Gold takes about `5.7` days and `$14k` in fees.
- **Steady-state fee at `p=0.45`:** `3.85%` of base at `0%` rebate; `2.89%` at `25%`; `1.93%` at `50%`. With DSP's `72.5%` taker cash share, the blended fee falls to `2.79%` / `2.09%` / `1.40%`. DSP's 28-day `2.32%` gross edge cleared its `2.18%` blended fee by `+0.15%` of base, and rebates added `1.29%`.
- **Warmup verdict:** a pure taker version of the reconstructed rule needs at least `3.85%` gross edge of base just to break even through Gold, and at least `2.61%` cumulative to reach standard `50%`. Our simulated rules show `-5.6%` to `+1.5%` gross edge of base (negative on `all166`, about flat on `clean37`). They do not clear the warmup bar. DSP's own `2.32%` 28-day gross edge only works because its maker share lowers blended fees and its observed rebate rates are roughly double the published tiers. Treat the warmup path as requiring either (a) a real `>=2.6-3.9%` gross edge, (b) enough maker flow (zero fee) to pull blended fee below about `2%`, or (c) confirmation that our wallet can earn the higher observed rebate rates.

### 13.8 Verdict and next step

- **Verified:** DSP's behavior is a dual-side, cheap/dip-biased, high-fill-count accumulation held to redemption, with taker crossings, a maker component, `30`-share base clips, and a separate `50`-share leader add-on. Its 28-day trading edge before rebates is small (`2.32%` of base vs `2.18%` fee), and its profit depends on rebates (`~60%` of economic PnL).
- **Not established:** exact trigger thresholds, queue/maker fill logic, and the rebate-rate discrepancy. Public fills cannot uniquely identify the trigger predicate.
- **Test verdict:** no reconstructed rule currently matches DSP and survives realistic latency plus rebate warmup. Latency `0-150ms` is not the blocker on the recorded books. The blockers are signal quality (gross edge near zero or negative on the full overlap sample) and fee/rebate requirements.
- **Recommendation:** do not deploy code or capital from this reconstruction. First verify our wallet's actual taker and maker tiers via the public tier API, then run a read-only forward paper tracker of the dip-grid rule (with explicit thresholds and both sides) on fresh windows to test whether gross edge reaches `>=2.6-3.9%` of base or whether maker flow can lower the blended fee. Only a positive result there justifies pre-registering an implementation gate.

---

**Task complete for this report? Yes - §13 records the DSP reverse-engineering, simulation, and rebate-warmup analysis; the exact trigger stays unidentified and no strategy is validated.**
