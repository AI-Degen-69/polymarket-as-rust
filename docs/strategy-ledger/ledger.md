---
ledger_id: polymarket-as-rust-strategy-findings
project: polymarket-as-rust
schema_version: 1.0.0
created: 2026-12-16
updated: 2026-12-24
source_of_truth: tournament/
---

# Polymarket-as-Rust Strategy Findings Ledger

> **Scope:** Measured findings that changed a tournament or experiment decision.
> **Reading order:** read Current best practice first. Read a run entry only when you need its evidence.
> **Evidence rule:** every number links to a pinned artifact. Raw artifacts under `tournament/` win on conflict.
> **Backfill snapshot:** 2026-12-16 at commit `48f0e626b9f2ed7aea5df9f34b5ceea119bd9451`.
> **Stage 6 note:** Virgin OOS read closed on 2026-12-18 (`GO_BOTH_20MS`). Finding is recorded under Latency.
> **Decision rule:** authors draft `pending` entries only. A separate reviewer pass in fresh context reads the evidence first and records the verdict for each entry.

## Tracks

| Track | Question | Last updated |
|:---|:---|:---|
| latency | Does delay change net profit and fill quality? | 2026-12-19 |
| entry-filter | Does the filter improve fills or only cut them? | 2026-12-24 |
| sizing | Do Leg-1 caps improve net without breaking the tail? | 2026-12-16 |

---

## 1. Latency

**Question:** Does delay change net profit and fill quality?

### Current best practice

- Keep the $0.02 toxic guard on Cap $300 candidates under delay stress. (entry: 2026-12-15)
- Stage 6 virgin OOS passes both candidates at 20 ms; only 46-b passes at 5 ms. (entry: 2026-12-18)
- Treat the 40 ms Net peak as a selection-effect hypothesis until virgin OOS separates it. (entry: 2026-12-15)
- Treat probe WS closes soon after a `300s` epoch boundary as a missing-unsubscribe artefact until the probe unsubscribes. (entry: 2026-12-19)

### Run log

#### 2026-12-19 - Probe WS closes are a missing-unsubscribe artefact, not feed behaviour

- **Inputs:** Two parallel `24h` latency probes on the `c7i.large` host (`2026-12-18T17:36Z` to `2026-12-19T18:08Z`), standard probe and `--no-stream-parse` control, each with `8697` / `8699` WS `PING/PONG` samples.
- **Result:** Each probe logged `292` clean WS disconnects in `24h`. `290 / 292` are server `CLOSE` frames `20.08-51.62s` after a `300s` epoch boundary (median `27.7s`, `284` and `283` inside `20-40s`; `290/290` on the `--no-stream-parse` control and `289/290` on the standard probe fall in that window, plus one standard-probe close at `242.5s`). The probe adds the new pair at each boundary and never sends `unsubscribe`, so the old pair resolves and the server closes the socket. The other `2 / 292` are `recv_frame` payload timeouts, and the two parallel probes never time out together. `poly-as` sends `unsubscribe` for the old pair at rollover (`crates/feeds/src/clob_ws.rs:1599`). The `1800s` live smoke reported `Disconnects = 0` over `6 / 6` rollovers, but its log is deleted, so that claim is unverifiable; the in-flight run showed `10` `epoch_rollover` events, `0` disconnect events, and `0` `[BREAKER]` log lines at `03:23Z`. Fix in PR #340 (`c061846`): unsubscribe the old token pair before subscribing the new one, and extend the socket timeout after the frame header arrives. `pytest scripts/test_latency_probe.py` `5` passed, but those tests do not cover the changed probe code, and no post-fix `24h` probe run exists yet. The `S7_WIRE_LATENCY` gate verdict `pass` is unchanged.
- **Evidence:** [live-paper.md](../../tournament/stage-7/reports/live-paper.md) `S7_WIRE_LATENCY` measurement. Raw summaries archived outside git: `logs/aws-eu-west-1-latency/stage7-24h/full/summary.json` SHA-256 `0F03C832EE169C064544044CE4339CEE62A1098BBCE2DDD56BDEABBEF656A183`, `noparse/summary.json` SHA-256 `7D33C6B55D1A9B5FB1C9AF7EC24ED0286EBB6D5567ED67D0BF8054252C14BF38`.
- **Decision:** `adopted` - reviewer verdict 2026-12-20 (fresh-context, evidence-first pass). Both summary hashes match. All load-bearing numbers reproduce from the pinned raw CSVs and git history: `292` disconnects per probe, `290` server `CLOSE` frames after the boundary, `2 / 292` uncaught payload timeouts, and pre-fix code sends no `unsubscribe`. Reviewer corrections applied: close range `20.08-51.62s` with one standard-probe outlier at `242.5s`, and the deleted smoke log marked unverifiable. Open caveat: the fix has no test coverage and no post-fix probe confirmation.
- **Lesson:** Do not count probe WS closes as a resilience requirement without unsubscribing at rollover. A real network drop during the live run still trips the breaker and invalidates it by the locked rule.

#### 2026-12-18 - Stage 6 virgin OOS clears both candidates at 20 ms; 46-b also clears 5 ms

- **Inputs:** Stage 6 frozen virgin pool held `321` windows across `9` UTC dates (`2026-12-09`..`2026-12-17`). It had `0` overlap with `pristine-903w.txt` and `0` Holdout files. Pool `SHA-256` is `5488B1C7…0F44`. Binary `target/release/poly-as.exe` was pinned at `SHA-256` `457D8935…8EC`. The run covered `4` blocks (`86`–`89`), `6` configuration rows, and `2` delay arms (`20 ms` Ireland primary, `5 ms` London). Each row replayed `321` windows at the `0%` rebate floor. `65-b` (Cap `$300`) and `46-b` (Cap `$100`) faced `7` blocking gates with zero waiver. `44-c` (`DEFAULTS.json`) was the diagnostic benchmark control. All `6` rows had `logN = 321`, `logBad = 0`, `flattenFailures = 0`, and `reconDiffAbsSum = 0`. Max log diff was `$0.0039`.
- **Result:** At `20 ms`, `46-b` earned Net `+$79.36` (`+6.86%`, Win `67%`, MaxDD `2%`, block-bootstrap positive `92.97%`). It beat benchmark `44-c` (`+$18.52`) by `+$60.84` with paired day CI `[+$0.0012, +$0.4638]/w`. `65-b` earned Net `+$48.61` (`+3.26%`, Win `59%`, MaxDD `3%`, block-bootstrap positive `76.29%`). It beat `44-c` by `+$30.09` with paired day CI `[-$0.1865, +$0.4708]/w`. Both candidates passed all `7` gates at `20 ms` (`GO_BOTH_20MS`). At `5 ms`, `46-b` earned Net `+$66.87` (`+5.92%`, Win `69%`, MaxDD `3%`, block-bootstrap positive `88.48%`, `BEATS_BENCH` `+$46.76`) and passed all `7` gates. `65-b` earned Net `+$14.14` (`+1.01%`, Win `61%`, MaxDD `5%`, block-bootstrap positive `57.42%`, `BEATS_BENCH` `-$5.97` against `44-c` `+$20.11`). It failed `BLOCK_BOOT_POS_PCT` and `BEATS_BENCH_NET`. Per-window retention against Stage 5 was `117.5%` for `46-b` and `49.1%` for `65-b` at `20 ms`. At `5 ms`, it was `119.1%` for `46-b` and `13.9%` for `65-b`.
- **Evidence:** [Stage 6 dashboard](../../tournament/stage-6/dashboard/stage-6-dashboard.html) · [Stage 6 record](../../tournament/stage-6/dashboard/record.json) · [Stage 6 plan](../../tournament/stage-6/PLAN.md) · [Stage 6 pool](../../tournament/stage-6/inputs/pristine-virgin-oos.txt).
- **Decision:** `adopted` - reviewer verdict 2026-12-18 (fresh-context, evidence-first pass). All load-bearing numbers matched the pinned record, raw per-window logs, summaries, and Stage 5 anchors. Both candidates pass all 7 blocking gates at 20 ms and 46-b also passes at 5 ms, so GO_BOTH_20MS holds.
- **Lesson:** Recommend `46-b` as the Stage 7 lead on the `20 ms` Ireland arm. It passes both delay arms, while `65-b` clears only `20 ms`.

#### 2026-12-15 - Delay envelope freezes 65-b and 46-b into Stage 6

- **Inputs:** Stage 5 blocks 71-85 (15 blocks), 48 configuration rows, 43,344 window replays. Pool `pristine-903w`: 903 windows across 11 UTC dates (2026-11-28 to 2026-12-08), dataset SHA-256 `8E75D610CC93...`, binary SHA-256 `72135CC8...`. Arms at 5 ms London, 20 ms Ireland, 40 ms anchor imported from verified Stage 4 runs, 60 ms stress.
- **Result:** `65-b` Net = +$285.88 at 5 ms, +$278.53 at 20 ms, +$363.67 at 40 ms anchor, +$191.83 at 60 ms. It is the only candidate with a positive 4-delay average `DAY_CI95_LO` (+$0.0104/w). `0/13` Kelly candidates pass the strict gate at 20 ms because none has `DAY_CI95_LO > $0/w` at 20 ms. Envelope survival (Net > $0 and MaxDD <= 25% at all four delays) is 13/13. `46-b` reads MinNet +$95.40 and AvgNet +$175.28.
- **Evidence:** [Stage 5 results](../../tournament/stage-5/ledger/results.md) · [Stage 5 dashboard](../../tournament/stage-5/dashboard/stage-5-dashboard.html) · [Stage 6 plan](../../tournament/stage-6/PLAN.md).
- **Decision:** `adopted` - reviewer verdict 2026-12-16 (fresh-context, evidence-first pass). All load-bearing numbers verified in the Stage 5 record. The record shows operator freeze approval on 2026-12-15.
- **Lesson:** Keep the $0.02 toxic guard under latency stress in replay, because tox-off `65-a` collapses from +$200.55 at 40 ms to +$41.35 at 60 ms while guarded `65-b` holds +$191.83, although the `65-b` 60 ms CI stays negative at -$0.0109/w.

---

## 2. Entry filter

**Question:** Does the filter improve fills or only cut them?

### Current best practice

- Judge a cap by worst-window bound and retention together, not Net alone. (entry: 2026-12-12)
- Check fill and merge retention with every entry-cap change. (entry: 2026-12-06)
- Do not lower the toxic spread gate to `$0.01` (`spr_1c`) or enable `admit-cancel` in deep `1¢` queues. (entry: 2026-12-21)
- Do not rely on `$100` USD-flow gating alone to restore wide-book edge in deep `1¢` books; reopen USD-flow or `1¢`-regime filters only through a fresh pre-registration and virgin OOS data (`2026-12-18` `39w` remains untouched). (entry: 2026-12-21)
- Do not build or tune a passive full-range maker ladder for BTC `5m` in the `1¢` regime; sampled post-NEX makers lost without rebates. (entry: 2026-12-22)
- Close simple price-rule taker/hybrid pair accumulation (`dip`, `<= 0.48`) for BTC `5m`; every arm lost gross before fees. (entry: 2026-12-22)
- Close the Binance spot lead-lag chase/exit path for BTC `5m` in the `1¢` regime unless a new independent rationale appears. (entry: 2026-12-22)
- Treat `288w` and Stage 6 pools as seen development data; any new BTC `5m` hypothesis needs fresh pre-registration and unseen data. (entry: 2026-12-22)

### Run log

#### 2026-12-24 - Stuck-inventory stop-loss, max-hold flatten, and xtick_off close NO_GO

- **Inputs:** Experimental `exp/unhedged-stop-loss` worktree (now deleted) on `g0p25_l2e40` over `432w` DEV (`Dec 19` + `Dec 20 H1`) and `840w` cold OOS (`Dec 18` + `Dec 20 H2` + `Dec 21` + `Dec 22` + `24w` native `Dec 23`), `20 ms` wire, `100 ms` NEX taker, `conservative` FIFO, `0%` rebate, `errs = 0`, `max_rec_diff = 0.0` everywhere.
- **Result:** On `432w` DEV, `sl_18c` (`+$15.09`, `t=+2.17`, `MaxDD $2.22`) and `sl_15c` (`+$15.05`, `t=+2.21`, `MaxDD $2.56`) beat `base` (`+$11.28`, `t=+1.31`, `MaxDD $5.43`), while `slice_010` (`-$0.16`), `leg1_cap_10` (`+$0.15`), and `leg1_cap_08` (`-$0.92`) collapsed. On `840w` cold OOS, every tested arm lost money and increased `MaxDD` vs `base` (`+$4.28`, `t=+0.14`, `MaxDD $20.81`, `worst -$19.78`): `xtick_off` `-$5.35` (`MaxDD $24.96`, `Maker -$21.66`), `sl_18c` `-$4.67` (`MaxDD $26.27`, `worst -$12.06`, `Flat -$48.61`), `hold_60s` `-$4.10` (`MaxDD $24.76`, `Flat -$50.02`), and `sl18_h60` `-$5.87` (`MaxDD $27.18`, `Flat -$49.46`).
- **Evidence:** [2026-12-24 stuck-inventory NO_GO](../experiments/2026-12-24-stuck-inventory-unhedged-stop-no-go.md) + pinned JSONs [Exp1 DEV](../experiments/2026-12-24-inv-exp1-dev-432w.json) (`SHA-256 1A093F5E...50BC531`), [Exp2 DEV](../experiments/2026-12-24-inv-exp2-dev-432w.json) (`SHA-256 B9B9578A...44B7EAD`), [OOS 840w](../experiments/2026-12-24-inv-oos-840w.json) (`SHA-256 D17B4EA0...2191BECD`).
- **Decision:** `pending` - awaiting fresh-context reviewer pass. No `Current best practice` bullet added.
- **Lesson:** Do not add unhedged stop-loss, max-hold flatten, or `xtick_off` to `g0p25_l2e40`; forced flattening turns `+$4.28` OOS into `-$4.10`..`-$5.87` via `-$48.61`..`-$50.02` in realized flatten losses.

#### 2026-12-24 - OBI3 maker pull/skew on 1,272w post-NEX closes NO_GO

- **Inputs:** Rust replay (`poly-as.exe` built from the uncommitted `exp/obi3-maker-filter` diff on `main` `4a004e9`) over `1,272` post-NEX BTC `5m` windows (`432w` DEV `Dec 19` + `Dec 20 H1`, `840w` cold OOS `Dec 18` + `Dec 20 H2` + `Dec 21` + `Dec 22` + `24w` native `Dec 23`), `20 ms` wire, `100 ms` NEX taker, `conservative` FIFO, `0%` rebate, `0` errors, `reconcile_diff = $0.000000` everywhere. Arms: `pull_60_ac` (`obi3 < -0.6`, `admit-cancel`), `skew_1t_70` (`-1¢` bid skew at `obi3 < -0.7`) on `g0p25_l2e40`; `pull_60_ac`, `skew_1t_60`, `skew_1t_70` on `46-b` (`gamma = 0.12`, DEV). `base` matched the [2026-12-24-post-nex-1272w-g0p25-l2e40.md](../experiments/2026-12-24-post-nex-1272w-g0p25-l2e40.md) report.
- **Result:** `g0p25_l2e40` on `1,272w`: `base` `+$15.55` (`t=+0.49`, `MaxDD $20.81`, `213` fills, `ROI +1.49%`, `PCross +$70.03`, `Settle -$48.00`, `M1/M5 -83/-149` on DEV, `-93/-47` on OOS); `pull_60_ac` `-$3.76` (`t=-0.18`, `47` fills, `ROI -1.85%`, `PCross +$13.36`, `Settle -$14.95`); `skew_1t_70` `+$11.18` (`t=+0.51`, `102` fills, `ROI +2.97%`, `PCross +$28.84`, `Settle -$14.67`). Paired delta vs `base`: `pull_60_ac` `-$19.31` (`paired_t=-0.80`, `28` better / `60` worse); `skew_1t_70` `-$4.37` (`paired_t=-0.19`, `43/43`); neither reduced `MaxDD` or the `-$19.78` worst window. On DEV `46-b`: `base` `-$64.67`, `pull_60_ac` `-$35.17` (`ROI -7.82%`, `M1/M5 -85/-121`), `skew_1t_60` `-$45.38`, `skew_1t_70` `-$30.90`; no arm rescues it. Blowup `1797768300` (`46sh Down @ $0.43`, `-$19.78`) had `markout_1s = 0 bps` and `markout_5s = +200 bps`; loss came from `flatten_attempts = 0` with `flatten_unavailable_ticks = 150` under `max_cross_tick_loss = $0.08`. Experimental code and branch were deleted; `main`, `DEFAULTS.json`, and `target/release/poly-as.exe` unchanged.
- **Evidence:** [2026-12-24 OBI3 maker filter NO_GO](../experiments/2026-12-24-obi3-maker-filter-no-go.md) + pinned JSONs [DEV g0p25](../experiments/2026-12-24-obi3-dev-g0p25.json) (`SHA-256 A5560161...CAA03C`), [OOS g0p25](../experiments/2026-12-24-obi3-oos-g0p25.json) (`SHA-256 35886F33...4FCDA`), [DEV 46-b](../experiments/2026-12-24-obi3-dev-46b.json) (`SHA-256 FC60B34D...31AD43`).
- **Decision:** `pending` - awaiting fresh-context reviewer pass. No `Current best practice` bullet added.
- **Lesson:** Do not filter or shade passive maker entries by OBI3 on post-NEX BTC `5m` data; a passive bid fills when sellers clear it, so OBI3 is low on both good and bad fills. Fix the flatten cap / stuck-inventory path before adding entry filters.

#### 2026-12-24 - Post-NEX 100 ms closeout: Momentum Maker, reactive Taker, and 0x73adf00f closed; g0p25_l2e40 flat on 1,536w

- **Inputs:** Expanded `Fahri-5` post-NEX `BTC 5m` pool to `1,536w` (`2026-12-18 16:00Z..2026-12-23 24:00Z`, adding `288w` `2026-12-23` with `btc` SHA-256 `c5d55dfa…f91` and `polymarket` SHA-256 `8609ab6a…d6a`), binary `target/release/poly-as.exe` SHA-256 `dcd56c6e35eb244ae30386c78f8e898a57c54bbfd7b4d38eccce5f86fb604a33`, `480s` live 5-venue lead-lag probe (`794,230` messages), and `post_nex_fills.parquet` (`nex_100ms`: `8,316,931` fills; `nex_150ms`: `7,792,124` fills).
- **Result:** (1) `Momentum Maker` (`1,248w`, `pm_exch` + `1 ms` `last_trade_price`, `0%` maker fee, `t <= 240s`): `0 / 20` DEV `432w` configs profitable (`-$221.40` to `-$821.80`); all `4` frozen OOS `816w` configs lost (`PRE_MOM_10s_2bp_BBO_FV0` `-$1,686.00`, `t=-4.15`; `MOM_10s_3bp_BBO` `-$923.20`, `t=-2.53`; `DIP_PMm3c_OFF1_FV2` `-$901.40`, `t=-2.11`; `PRD_MOM_10s_2bp_FV0_P98` `-$1,204.80`, `t=-7.61`). Adverse selection drove losses (`Dec 19`: filled `-3.42¢/sh` vs unfilled `+3.79¢/sh`; `Dec 22`: `-7.88¢/sh` vs `+4.04¢/sh`). (2) Reactive `BTC` Taker closed: live `pm_exch` repriced `+1¢` in `p50 = 38–91 ms` (simulated `eu-west-1` headroom `> 120 ms` was `0.0%` for Binance Spot and `0%` on `>= 4 bp` jumps across all 4 venues); `TW_bin` on `pm_exch` lost `-$108.91` (`t=-1.08`) over `1,248w`. (3) `g0p25_l2e40` on `2026-12-23` (`288w`) netted `-$5.71` (`t=-0.24`), pulling `1,536w` total to `+$5.73` (`t=+0.15`, `MaxDD $41.68`, `ex3 -$9.93`, `PCross +$92.75`, `Maker -$2.47`, `STL -$70.11`). Real Rust `Leg-1` caps on `2026-12-23` scaled size without adding edge (`CAP $8`: `-$2.49`, `-2.17%` ROI, `t=-0.24`, `DD $11.84`; `CAP $10`: `-$3.03`, `-2.20%` ROI, `t=-0.25`, `DD $13.37`; vs no cap `-$5.71`, `-2.12%` ROI, `t=-0.24`, `DD $29.55`). (4) Cross-asset wallet `0x73adf00f` showed zero cross-asset hedging (`corr(net_up) = -0.062` `BTC/ETH 5m`, `+0.064` `SOL/BTC 15m`); its `Taker BUY` profit concentrated in `< $0.25` deep underdogs (`ETH 5m`: `83.6%` / `+$1,235.70`, crowding `2.5` vs `1.6`; `BTC 15m`: `76.0%` / `+$216.10`, crowding `6.6` vs `1.73`).
- **Evidence:** [2026-12-24 post-NEX research closeout](../experiments/2026-12-24-post-nex-research-closeout.md).
- **Decision:** `pending` - awaiting fresh-context reviewer pass. No `Current best practice` bullet added.
- **Lesson:** Under the `100 ms` NEX delay, neither reactive BTC-jump Taker nor passive `bestBid` Momentum Maker is viable from `eu-west-1`. `Leg-1` caps scale drawdown without fixing expectancy. Close `post_nex_fills` wallet chasing and require a fresh pre-registration before testing slower or non-`5m` markets.

#### 2026-12-24 - Post-NEX 1,272w (1,248w Fahri-5 + 24w native) evaluation: g0p25_l2e40 beats 46-b by +$254.12, t=+0.36/+0.49 unproven

- **Inputs:** Five independent `Fahri-5/updown-5m-polymarket-raw` post-NEX UTC dates (`2026-12-18 16:00Z..2026-12-22 24:00Z`, `1,248` converted `1w` JSONLs: `432w` seen screening + `816w` cold unseen OOS; `near_bbo=0.15`, `post_window_pad_ms=2500`, `taker_delay_ms=100`, `fee_rate_e6=50000`, `0%` rebate floor, `20 ms` wire delay, `conservative` FIFO queue decay) plus `24` native `PolyV2` `2026-12-23` pristine `1w` captures (`20:30–22:35Z`, header `taker_delay_ms=50`; verified zero distortion on sole `ProfitableCross` window `1798064100`). Wire `book.hash` confirmed NEX cutover between `2026-12-18T15:20:00.155Z` and `15:25:00.234Z`; `278` trailing `15:55` rows were excluded. Binary `target/release/poly-as.exe` SHA-256 `dcd56c6e35eb244ae30386c78f8e898a57c54bbfd7b4d38eccce5f86fb604a33` (built off `0d29004`; PR #365 `b962188` later updated `DEFAULT_TAKER_DELAY_MS` to `100` for future native captures). Candidate `g0p25_l2e40` vs frozen `46-b` control.
- **Result:** On sealed `Tier 3` (`2026-12-21`, `288w`), only `g0p25_l2e40` passed (`+$15.43` raw, `+$13.60` `RabbitGo777` GT-corrected, `283/288` agreement, `0.5%` DD). On cold unseen `Dec 20 H2` (`144w`), `g0p25_l2e40` netted `-$14.42` (`DD 1.98%`, `t=-0.72`) vs `46-b` `+$19.89`. On cold unseen `Dec 22` (`T4`, `288w`), `g0p25_l2e40` netted `-$1.39` (`DD 1.95%`, `t=-0.07`) vs `46-b` `-$119.87`. On cold unseen `Dec 18` post-NEX (`96w`), `g0p25_l2e40` netted `+$0.53` (`DD 0.10%`, `t=+0.40`) vs `46-b` `+$20.93`. Across all `1,248w` `Fahri-5` (`reconcile_diff = $0.000000` everywhere), `g0p25_l2e40` netted `+$11.44` raw (`+$9.61` T3 GT-corrected, `3/5` days+, `Maker +$4.15`, `PCross +$65.23`, `Flat $0.00`, `Settle -$47.90`, `Fees -$10.04`, `199` fills, `MaxDD $19.78` / `1.95%`, `t=+0.36`, `exW3 +$56.37`) vs `46-b` `-$219.32` (`-$221.15` T3 GT-corrected, `1/5` days+, `Settle -$656.38`, `MaxDD 24.97%`, `t=-1.44`). On `24w` native `2026-12-23`, `g0p25_l2e40` netted `+$4.09` (`DD 0.01%`) vs `46-b` `-$19.26` (`DD 1.96%`). Combined `1,272w`: `g0p25_l2e40` `+$15.53` raw (`+$13.70` T3 GT-corrected, `t=+0.49`) vs `46-b` `-$238.59` (`t=-1.55`). Real-trade (`>=1sh`) breakdown across `1,272w`: `65` real trades (`+$15.55`, `46` fully hedged `+$60.24`) + `47` dust (`-$0.0239`). Full-slice (`>=$18`) bucket: `21` trades (`17` hedged / `2` partial / `2` naked), `+$3.22` net (`PCross +$56.52`, `Settle -$46.08`, `Fees -$8.51`). Twin `-$19.78` blowups (`1797768300` `Dec 20 H2` and `1797948000` `Dec 22`) were both `46/46sh` `Down @ $0.43` where `Up` never offered below `$0.55` (`$0.98` combined `< $0.04` `L2Edge` + fee), `MaxCrossTickLoss=$0.08` clamped passive `Up` bid at `$0.63`, and `Up` ran to `$0.999`. Observed `1,248w` active-window mean `+$0.1090` and sd `$3.0985` imply `3,235` active windows (`~133.5` days) for `t >= 2.0` (`1,904` / `~75.1` days including `24w` native).
- **Evidence:** [post-NEX 1,272w report](../experiments/2026-12-24-post-nex-1272w-g0p25-l2e40.md) · [pinned results JSON](../experiments/2026-12-24-post-nex-1272w-g0p25-l2e40-results.json) (includes SHA-256 hashes for all `10` `Fahri-5` parquets, binary, and `data/pristine/manifest.json` summary).
- **Decision:** `inconclusive` - reviewer verdict 2026-12-24 (fresh-context, evidence-first pass). All `312/312` numeric table cells (`§3.1` and `§3.2`), all `5` raw JSON cross-checks (`0` diffs), `reconcile_diff = $0.000000` across all `1,272` raw `g0p25_l2e40` replay `window_end` logs, `10/10` `Fahri-5` parquet byte sizes and SHA-256 hashes, pinned binary SHA-256 (`dcd56c6e...a33`, `9,376,256` bytes), `data/pristine/manifest.json` (`24` windows), `origin/main` PR #365 (`b962188`), active-window stats (`n_for_t2 = 3,235 / 1,904`), cost-bucket sums, twin-blowup `window_end` logs, code citations, zero leaked user paths, and zero `Current best practice` edits reproduced cleanly. However, `g0p25_l2e40` lost on two cold unseen segments (`Dec 20 H2`: `-$14.42`, `Dec 22 T4`: `-$1.39`), remains statistically underpowered (`t = +0.36` on `1,248w` `Fahri-5`, `+0.49` on `1,272w`), and has open provenance gaps. Missing evidence to resolve: (1) in-repo `Fahri-5` converter scripts, (2) in-repo raw `RabbitGo777` `283/288` ground-truth source/audit script behind the `-$1.83` `Tier 3` adjustment, and (3) full-day `2026-12-23`+ post-NEX unseen data (including native captures recorded with `DEFAULT_TAKER_DELAY_MS = 100`) to reach statistical power (`3,235` active windows / `~133.5` days on `1,248w`, `1,904` / `~75.1` days including `24w` native) and pin the true full-slice tail rate. No `Current best practice` bullet added.
- **Lesson:** Do not add an ad-hoc `$0.43` price filter from two blowups. `g0p25_l2e40` strongly protects capital vs `46-b` (`DD 1.95%` vs `24.97%`), yet full-slice adverse selection (`2/21` naked `-$19.78` tails vs `~88%` breakeven hedge rate) keeps profitability unproven (`t = +0.36`). Keep live capital gated off and accumulate unseen post-NEX days (`2026-12-23+`).

#### 2026-12-22 - Four BTC 5m directions closed in the 1c regime: passive ladder, simple taker pair accumulation, and Binance lead-lag

- **Inputs:** Seen post-NEX `288w` capture (`2026-12-20T02:30Z..2026-12-21T02:30Z`, `99.86%` `1¢` spread, compressed `SHA-256` `15a4083a38bf641f5e3f3b19af2e1e56ac9769488072ec4fa618244ad2477668`), same Stage 7 Attempt 3 Session 1 stream as the `2026-12-21` entry. Wallet `1w` PnL series for `8` sampled BTC `5m` makers and taker `dangerously-skip-permissions` under `raw/wallet_pnl_series/`. Three read-only gates run on `288w` (`0%` rebate primary, `L = 150 ms` blocking).
- **Result:** Passive ladder rejected (PR #355): post-NEX `position_pnl` from `2026-12-19T00:00Z` to series end summed `-$23,314.38` across `8` makers, `0 / 8` positive without rebates; only taker `dangerously-skip-permissions` was positive (`+$3,153.48`), and its last fill was `2026-12-20 11:00:42Z`. Simple pair accumulation (PR #357) read **`NO_GO` `0 / 4`** on `288/288` windows: at `150 ms`, `dip` arms `A1/B1` netted `-$2,196.25`/`-$2,249.54` and `<= 0.48` arms `A2/B2` `-$532.20`/`-$514.42`; `ExTop5` ran `-$591.90` to `-$2,316.53`; all `20/20` latency cells were negative gross before fees. `D0` instantaneous ask sum `< $0.975` in `9 / 848,877` snapshots (`0.0011%`), `< $0.981` `24` (`0.0028%`), `< $1.00` `54` (`0.0064%`), median `$1.01`. Binance lead-lag stale-ask gate `L1-L4` (PR #358) read **`NO_GO` `0 / 4`**: at `150 ms`, `1–2` entry fills on `10–20 bps` triggers (`7.1%–25%` fill rate for `L1–L3`, `2` on `L4`). Diagnostic `D1` showed positive post-arrival mid drift after entry fee at `150 ms` (`+2.69¢/sh` at `5 bps`, `n=133`; `+7.63¢/sh` at `10 bps`, `n=27`, to `+2s` mid), but `5 bps` to settlement was `-1.15¢/sh`; Dublin capture had Binance `AggTrade` p50 `105 ms` vs Polymarket `BestBidAsk` p50 `11 ms` (`~94 ms` disadvantage). Chase + exit follow-up `R1-R8` (PR #359) read **`NO_GO` `0 / 8`**: every arm had negative `ExTop5` at `150 ms` (`-$2.04` to `-$105.85`); `5 bps` chase+exit arms netted `-$10.36`/`-$9.44`/`-$13.06` and `R8` hold `-$65.13`; `10 bps` `R5/R6/R7` read `+$1.30`/`+$0.20`/`+$8.06` but failed `c1` (`9–17` of `28` entries filled) and `c3`. At `0 ms` nets were `+$39.47` to `+$90.77` and decayed sharply by `150 ms` as average entry rose from `~0.50` to `0.54–0.59`.
- **Evidence:** [5m maker-edge verification report](../research/2026-12-22-5m-maker-edge-verification/REPORT.md) · [taker pair gate](../experiments/2026-12-22-stage7-288w-taker-pair-gate.md) · [Binance lead-lag gate](../experiments/2026-12-22-stage7-288w-binance-lead-lag-gate.md) · [lead-lag follow-up](../experiments/2026-12-22-stage7-288w-binance-lead-lag-followup.md) · raw: [taker gate](../research/2026-12-22-5m-maker-edge-verification/raw/stage7_288w_taker_gate_results.json), [lead-lag gate](../research/2026-12-22-5m-maker-edge-verification/raw/stage7_288w_binance_lead_lag_results.json), [follow-up](../research/2026-12-22-5m-maker-edge-verification/raw/stage7_288w_binance_lead_lag_followup_results.json).
- **Decision:** `adopted` - reviewer verdict 2026-12-22 (fresh-context, evidence-first pass). All load-bearing figures reproduce from the pinned raw artifacts: post-NEX maker `position_pnl` sums to `-$23,314.38` with `0 / 8` positive, taker `dangerously-skip-permissions` is `+$3,153.48` with last fill `2026-12-20T11:00:42Z`, the `288w` pair gate is `NO_GO 0 / 4` with `150 ms` nets `-$2,249.54` to `-$514.42`, all `20 / 20` cells negative gross, and the `D0` counts (`9 / 24 / 54` of `848,877`) match; the lead-lag gate is `NO_GO 0 / 4` with `D1` residuals `+2.69¢/sh` (`5 bps`, `n=133`), `+7.63¢/sh` (`10 bps`, `n=27`), `-1.15¢/sh` settlement, and `105 ms` vs `11 ms` p50 feed lags; the chase+exit follow-up is `NO_GO 0 / 8` with all `ExTop5` negative (`-$2.04` to `-$105.85`) and `10 bps` `R5/R6/R7` failing `c1`/`c3`; all links resolve and all four Current best practice rules follow from the evidence. Reviewer text corrections applied: `PROJECT_STATE.md` net range and average-entry range `0.54–0.59`.
- **Lesson:** On `5m` in the `1¢` regime, passive makers, simple dual-side taker pair accumulation, and Binance spot lead-lag chase/exit are all closed. Do not spend a fresh capture on these mechanisms without a new independent rationale.

#### 2026-12-21 - 1c deep-book shift disables the $0.02 toxic gate; $100 USD flow stops bleed to breakeven only

- **Inputs:** Stage 7 Attempt 3 (`46-b` live `425w`, `2026-12-20..21`, AWS binary `ea3bb4d8…4b26`), matched Session 1 replay (`288w`), and a 9-arm controlled gate study on `s6-321w` (`2026-12-09..17`), `dec15-17` (`136w` fresh Kelly), and `s7-s1-288w` (`288w`) using `target/release/poly-as.exe` (`DCD56C6E…A33`). `2026-12-18` (`39w`) stayed untouched. Every run had `Rec=0`, `FlF=0`, `Cmp==N`, and exact control parity (`+$79.36` S6, `-$64.94` S7 S1).
- **Result:** Polymarket `BTC 5m` books shifted to `99.86%` `1¢` spread (`n=9,622`) with `3.9×–4.4×` deeper queues (`339.1 → 1,318.1 / 1,497.8 sh`), cutting `46-b`'s `$0.02` gate activations `110×` (`203.0 → 1.84/w`) so `ctrl_46b_spr2c` matched `tox_off` on both `dec15-17` (`+$17.64`) and `s7-s1-288w` (`-$64.94`). `spr_1c` (`$0.01`) failed (`-$76.12` on `dec15-17`, `-$36.23` on `s6-321w`, `-$23.69` on `s7-s1-288w`). `admit-cancel` degraded `usd_100` (`-$21.03` on `dec15-17`, `-$43.31` on `s7-s1-288w`) and `usd_50` (`-$22.52`, `-$33.91`). Spread-independent `usd_100` (`admit`) was the only arm positive across all cohorts (`+$82.87` `s6-321w`, `+$10.00` `dec15-17`, `+$1.74` `s7-s1-288w` = `+$66.68` vs. control, `MaxDD 6.76%` vs. `10.89%`), with `hybrid_spr2c_usd100` at `+$67.72` / `+$10.00` / `+$1.73`. However, `usd_100`'s `s7-s1-288w` gain is concentrated in `4` windows (`ExTop1 +$46.90`, `ExTop3 +$8.36`, `ExTop5 -$7.85`), leaves `14` stranded windows (`-$108.31`), nets only `+$0.0060/w` (breakeven), worsens `Dec 17` (`-$16.28` vs. `-$14.50`), and `--exp-entry-toxic-usd-flow-micro` is currently replay-only (`crates/cli/src/lifecycle_cmd.rs:748`).
- **Evidence:** [2026-12-21-stage7-1c-regime-and-gate-study.md](../experiments/2026-12-21-stage7-1c-regime-and-gate-study.md) · [live-paper.md](../../tournament/stage-7/reports/live-paper.md).
- **Decision:** `adopted` - reviewer verdict 2026-12-21 (fresh-context, evidence-first pass). All load-bearing replay metrics across `s6-321w`, `dec15-17`, and `s7-s1-288w`, attribution counts, archive and binary SHA-256 hashes, code citations (`lifecycle_cmd.rs:748, 2563-2565`), and links reproduced from raw files on disk. Supporting-report corrections applied: second Binance breaker trip corrected from `W276` (`1797816300`) to `W277` (`1797816600`), live `Win%` standardized to the `fills > 0` denominator (`44.2%` on `425w`, `39.8%` on matched `288w`), and `n = 9,622` scoped to integer-cent two-sided `capture.log` snapshots.
- **Lesson:** Do not lower the spread threshold to `$0.01` or enable `admit-cancel` in deep `1¢` queues. Replacing the spread gate with `$100` USD flow alone stops tail bleed to breakeven but does not restore the wide-book edge; any reopening of USD-flow or new `1¢`-regime strategy requires a fresh pre-registration and untouched virgin OOS data.

#### 2026-12-12 - Cap $100 pulls the toxic-grid worst window inside the bound

- **Inputs:** Stage 4 read of 2026-12-12, 9 blocks, 41 configurations, 903 windows per configuration. Pool `pristine-903w`, dataset SHA-256 `8E75D610.0E1F`, binary SHA-256 `72135CC8...`.
- **Result:** 14 of 41 configurations are eligible. In the toxic-grid cap block only, all five rows read worst window -$19.83 at the $100 cap, against -$44.18 to -$55.79 at the $300 parent cap. Net retention in that block is 45% to 68% of parent Net. The toxic $0.02 row retains only 45% and misses the 50% eligibility bar. Other cap blocks read differently, with retention from 16% to 103%. Flat rows in the anchor block are unchanged, which confirms the cap acts only on rows it can reach. Four toxic-grid rows repeat Stage 3 configurations and add 0 new evidence. They confirm deterministic replay.
- **Evidence:** [Stage 4 results](../../tournament/stage-4/ledger/results.md) · [Stage 4 plan](../../tournament/stage-4/PLAN.md) · [Stage 4 dashboard](../../tournament/stage-4/dashboard/stage-4-dashboard.html).
- **Decision:** `adopted` - reviewer verdict 2026-12-16 (fresh-context, evidence-first pass). The reviewer first rejected the entry as written for cap-arm scope overreach. Scope was narrowed to the toxic-grid block above, and the numbers were verified for that scope.
- **Lesson:** Judge a cap by worst window against its bound and by Net retention together, never by either metric alone.

#### 2026-12-06 - Entry cap $0.45 starves the pair-merge engine

- **Inputs:** 733 windows outside the Nov 28-30 discovery set, in 3 independent periods. Dev-21 (241 windows), Dec 01-05 (377 windows), and Dec 05-06 untouched OOS (115 windows). Candidate `mep_045` ($0.45 cap) against `arm0_control` ($0.65 cap). Entry date basis: the source OOS run `20261206_oos-115w`.
- **Result:** `mep_045` trails the control in 3 of 3 periods by -$55.35 combined. On untouched OOS it reads -$9.73 against +$5.68, with Maker Merge Gain retention of 7.9% (+$1.32 against +$16.76). The source record closes it as `NO_GO`.
- **Evidence:** [mep045 pre-registration and closeout](../../docs/experiments/mep045-track1-oos-prereg.md).
- **Decision:** `adopted` - reviewer verdict 2026-12-16 (fresh-context, evidence-first pass). All numbers verified in source section 5.
- **Lesson:** Do not cap entry below the $0.46-$0.60 pair-merge band without a fresh pre-registration.

---

## 3. Sizing

**Question:** Do Leg-1 caps improve net without breaking the tail?

### Current best practice

- The Leg-1 dust and notional-cap family stays closed. `DEFAULTS.json` stays unchanged. (entry: 2026-12-03)
- Reopen sizing only through a new pre-registration. (entry: 2026-12-03)

### Run log

#### 2026-12-03 - Leg-1 dust and notional-cap family closes NO_GO

- **Inputs:** Dust-tolerance ablation on 276 November replay windows (277 pristine), control plus three arms against `cand_b_admit_cancel`. Successor test of $10 against $12 Leg-1 caps, closed by verified local sweep `20261203_192735Z_leg1-cap-sweep`. The formal runner was not rerun, so the closure rests on that identical local sweep, recorded with `git_dirty=true`.
- **Result:** Dust protocol stage 1 is `NO_GO` with 0/3 arms passing all five gates. Protocol stage 2 OOS stays untouched. Sizing protocol stage 1 is `NO_GO` with 0/2 arms passing. The sizing family is closed and protocol stage 2 was not executed. `DEFAULTS.json` is unchanged in both records.
- **Evidence:** [Dust tolerance ablation](../../docs/experiments/dust-tolerance-and-leg1-cap-ablation.md) · [Leg-1 sizing pre-registration](../../docs/experiments/leg1-constant-notional-sizing-prereg.md).
- **Decision:** `adopted` - reviewer verdict 2026-12-16 (fresh-context, evidence-first pass). Status claims verified in both records. Provenance caveats above were added from the reviewer report.
- **Lesson:** Keep the shipped Leg-1 defaults and reopen sizing only by a new pre-registration.
