# Session Brief and PR/Change History — 5m Maker-Edge Research Handoff

- **Prepared:** `2026-12-22` (UTC).
- **Audience:** Fresh reviewer/continuation agent.
- **Companion report:** `docs/research/2026-12-22-5m-maker-edge-verification/REPORT.md` (read this first).
- **Current worktree:** `C:\Users\Tiger\.local\share\opencode\worktree\e67ba2\witty-circuit`
- **Current branch:** `docs/5m-review-followup`, branched from `origin/main` at `e6cd39d` (merge of PR #353). Follow-up research changes are committed on this branch. Earlier PR #352 merge commit is `c33d6a9`; feature commit `3dba059`. No source-code edits were made after PR #352.
- **Important:** This brief is for continuity and verification. It does not authorize live trading, production parameter changes, or a 1h/4h pivot.

---

## 1. What This Session Was Trying To Answer

The user challenged the project to move from a losing Stage 7 paper run to a durable positive-expectancy Polymarket bot. The session covered:

1. Diagnosing Stage 7 Attempt 3 abort and the `1¢` deep-book regime shift.
2. Reviewing Stage 6/Stage 7 evidence and closed experiment families.
3. Launching three research subagents:
   - external research on profitable Polymarket traders/bots and market structure;
   - Polymarket microstructure and alternative-market research;
   - internal repo evidence synthesis.
4. Testing whether BTC 5m still has profitable participants by querying the live Polymarket data API/leaderboard.
5. Retracting the earlier 1h/4h pivot recommendation after the user rejected its time cost and pointed to profitable 5m traders.
6. Producing this English research report and raw verification files.

**No implementation of a new strategy was started.** The next proposed experiment is still a hypothesis awaiting approval.

---

## 2. PR and Change History

### 2.1 Recent session/relevant PRs

All PRs below are merged on `origin/main` (checked via `gh pr list --state all` on `2026-12-22`). Full PR list snapshot: `raw/pr_history.md` / `raw/pr_history.json` (`343` PRs returned by the API at snapshot time; this is the complete list available from GitHub for this repo).

| PR | Title | Files / scope | What changed / why |
| ---: | --- | --- | --- |
| #334 | `fix(feeds): keep planned rollover Ready without REST fault` | `crates/feeds` rollover handling | Prevented rollover from faulting when planned; part of Stage 7 live stability fixes. |
| #338 | `docs(stage7): trace probe WS closes to stale subscription` | latency probe report/docs | Traced probe disconnects to stale subscription state. |
| #340 | `fix(latency): reset WS frame timeout and unsubscribe before rollover` | `scripts/latency_probe.py` | Unsubscribe resolved token pair before subscribing new tokens; extend socket timeout after frame header so slow tails are not logged as disconnects. |
| #341 | `docs(aws): add PowerShell SSH shortcut for Stage 7 host` | docs | Operator shortcut; no strategy behavior. |
| #342 | `docs(state): refresh stale PROJECT_STATE claims` | `PROJECT_STATE.md` | Removed stale state/worktree claims. |
| #343 | `docs(stage7): record live run launch and invalidated attempts` | Stage 7 docs/dashboard | Recorded live launch and invalid attempts. |
| #344 | `docs(ledger): adopt probe WS close finding after reviewer pass` | ledger/docs | Adopted probe WS-close finding after reviewer verification. |
| #345 | `test(latency): cover PR #340 WS rollover fix and sync PROJECT_STATE` | `scripts/test_latency_probe.py`, `PROJECT_STATE.md` | Added 4 unit tests for frame timeout extension, header timeout, rollover unsubscribe, empty-token case; refreshed verification pin/worktree table. Verification: pytest 9 passed, full scripts pytest 176 passed/2 deselected, ruff clean, fmt clean, PowerShell style tests passed. |
| #346 | `docs(agents): define agent as co-decider with real weight` | `AGENTS.md` | Defined agent as co-decider over research direction/candidate/engineering choices; user retains final authority over live capital and Section 7 actions. |
| #347 | `docs(dashboard): add pre-run intro paragraphs to stages 1-7` | stage 1–7 dashboard HTML/JS/Python/record files | Replaced stage header sub-lines with approved pre-run opening paragraphs; trimmed KPI duplication; normalized terminology; re-synced dashboards. Data payloads unchanged except Stage 5/6 status-copy corrections. |
| #348 | `docs(stage-7): record Attempt 3 abort and 1c entry-gate study` | `PROJECT_STATE.md`, `docs/experiments/2026-12-21-1c-gate-study/2026-12-21-stage7-1c-regime-and-gate-study.md`, `docs/strategy-ledger/ledger.md`, `tournament/stage-7/reports/live-paper.md` | Recorded Attempt 3 invalidation and full gate study. Added `adopted` ledger finding. Reviewer corrections applied (see §3). |
| #349 | `docs(stage-7): mark dashboard INVALID and sync hub statuses` | Stage 7 dashboard + `tournament/dashboard.css`, `tournament/tournament-hub.html`, test | Stage 7 status `INVALID` after Attempt 3 stop; 3/6 readiness gates green; `S7_LIVE_SESSION` failed after 2 breaker trips; 0 live windows pooled; hub Stage 6 `GO_BOTH_20MS`. |
| #350 | `docs(stage-7): show invalid Attempt 3 results in dashboard` | Stage 7 dashboard + test | Added read-only Attempt 3 summary card: `425w`, Net `-$11.66`, MaxDD `6.52%`, Win `44.2%`, merges/settle/stranded/markouts, breaker trips. Status remains `INVALID`, 0 windows pooled. |
| #351 | `docs(stage-7): move Attempt 3 results into results table` | Stage 7 dashboard + test | Moved Attempt 3 results into existing results table on `46-b` lead row; removed separate card; status still `INVALID`. |
| #352 | `refactor(sim): remove queue decay switch and fix conservative FIFO` | 19 files across `DEFAULTS.json`, `crates/*`, `scripts/*` | Removed configurable `QueueDecayPolicy` / `--queue-decay` / defaults / sweep args; hardcoded conservative FIFO; kept historical `queue_decay="conservative"` manifest field for ledger compatibility; added tests. Verification: fmt/clippy/tests 358 passed, PowerShell style tests, 47 pytest passed, AST clean. Merge commit `c33d6a9`. |
| #353 | `docs(research): add 5m maker-edge verification report and raw data` | `docs/research/2026-12-22-5m-maker-edge-verification/*` | Added initial `REPORT.md`, `SESSION_BRIEF.md`, collectors, and raw snapshot files. Merge commit `e6cd39d`; feature commit `5569a91`. |

### 2.2 PR #352 detailed change list

Files changed (`git diff --stat 0987779..3dba059`):

- `DEFAULTS.json`
- `crates/cli/src/experiment_manifest.rs`
- `crates/cli/src/lifecycle_cmd.rs`
- `crates/cli/src/lifecycle_report.rs`
- `crates/cli/src/main.rs`
- `crates/cli/tests/mandatory_flatten_investigation.rs`
- `crates/core-types/src/config.rs`
- `crates/core-types/src/lib.rs`
- `crates/paper-sim/src/fifo_book.rs`
- `crates/paper-sim/src/lib.rs`
- `crates/paper-sim/tests/adversarial.rs`
- `crates/paper-sim/tests/vectors.rs`
- `scripts/audit_settlement_fallback.py`
- `scripts/exp_paired_replay.py`
- `scripts/run-stage.ps1`
- `scripts/run_entry_selection_replay.py`
- `scripts/sweep-params.ps1`
- `scripts/sweep-style.tests.ps1`
- `scripts/test_exp_paired_replay.py`

Behavioral rules established:

- Conservative FIFO queue behavior is the permanent platform-like model, hardcoded in `on_book_update` (`crates/paper-sim/src/fifo_book.rs`).
- `QueueDecay` must not remain selectable via CLI, config, or sweep parameters.
- Historical `queue_decay = "conservative"` stays in sweep output/manifests only for ledger compatibility.
- Queue/FIFO semantics were preserved; no optimistic queue mode.

### 2.3 Earlier relevant project history (context only)

- PR #330: `feat(execution): sign Deposit Wallet relayer merge batches` (settlement implementation).
- PR #323–#327: Stage 6 pool locking and virgin OOS read.
- PR #328–#329: Stage 7 pre-registered plan and dashboard scaffolding.
- PR #331–#336: Stage 7 binary pinning, host move, probe memory cap, rollover/live handoff docs.
- Full list is in `raw/pr_history.md`; do not infer every historical change from this brief.

---

## 3. Corrections, Retractions, and User/Reviewer Feedback

### User feedback in this session

1. **User rejected the 1h/4h pivot.** The user said it would take too long and that profitable 5m traders exist on the Polymarket leaderboard. The assistant retracted the recommendation and verified live 5m leaderboard/activity data.
2. **User required conservative queue behavior.** No optimistic/selectable queue-decay mode; PR #352 implemented this.
3. **User asked for careful English research documentation and raw data for independent verification.** This folder is the response.

### Assistant retractions/corrections

1. **Retracted:** “The `1¢` regime has no positive expectancy.” Evidence only supports that `46-b` and tested gate variants lose; it does not prove all 5m strategies fail.
2. **Retracted:** recommendation to move to 1h/4h crypto markets; live data shows profitable 5m makers, and the 1h/4h path requires major discovery/lifecycle work plus data capture.
3. **Retracted:** unsupported claim that cheap entries earn only a few cents in pair-merge profit. Existing Dev-21 evidence: entries `<$0.35` gave `+$25.69` Maker Merge Gain vs `-$12.69` Settlement Loss (`+$12.99` net); blocking `<$0.25/$0.30/$0.35` reduced Net PnL by `$1.94–$12.99`. Source: `docs/strategy-research/mandatory-flatten-root-cause-investigation.md`.
4. **Corrected:** entry-price floor/ceiling. There is no `min_entry_price` parameter. Effective band is `[0.30, 0.65]`: floor `$0.30` from `max_entry_prob = 0.70`, ceiling `$0.65` from `max_entry_price`. Earlier mention of `0.80` default was wrong; live logs show `Max Entry Prob: 70%`.
5. **Corrected:** snapshot counts. Earlier exploratory 47-window numbers in chat differ slightly from the saved 48-window snapshot at `2026-12-21T21:48:55Z`. Use saved `raw/` numbers in `REPORT.md`.
6. **Corrected:** top-wallet “today negative” statement depends on snapshot time; saved snapshot has 8/9 negative day PnL, `mopeytern` slightly positive. Always state snapshot timestamp.

### PR #348 reviewer corrections (already merged)

- Second Binance breaker trip corrected from `W276` (`1797816300`) to `W277` (`1797816600`, cleared `~1.1s`).
- Live `Win%` standardized to `fills > 0` denominator: `44.2%` on `425w`, `39.8%` on matched `288w`.
- `capture.log` `n = 9,622` scoped to integer-cent two-sided 10s snapshots (`10,403` total including `781` sub-cent `0.1¢` tick snapshots).

### External research caveats

- External subagent reported `websearch` returned HTTP 402; it relied on live Polymarket docs/API and paper URLs.
- Third-party study numbers from the subagent were not independently re-fetched into `raw/`. Re-verify before citing them as facts in code/decisions.

---

## 4. Stage 7 Attempt 3 and Internal Evidence Summary

### Attempt 3 live-paper abort

- Ran `425` complete windows (`1d 11h+`) on AWS `eu-west-1`, then gracefully stopped/invalidated on `2026-12-21`.
- Net `-$11.66`, MaxDD `$68.37` (`6.52%`), Win `44.2%` (`fills > 0` denominator), 2 Binance breaker trips while Idle (`W28` `BinanceFeedStale`, `W277` `BinanceFeedDisconnected`), never pooled into `S7_POOLED_CONFIRM`.
- Live session gate `breaker_trips == 0` failed with zero waiver.
- Raw Attempt 3 captures archived locally under `data/raw/stage7-attempt3/` (`~6.1 GB` compressed, hashes in `docs/experiments/2026-12-21-1c-gate-study/2026-12-21-stage7-1c-regime-and-gate-study.md`); AWS EC2 stopped, `800 GiB` EBS volume deleted.

### `1¢` regime shift (`2026-12-20..21`)

From `docs/experiments/2026-12-21-1c-gate-study/2026-12-21-stage7-1c-regime-and-gate-study.md`:

- `99.86%` (`9,609/9,622`) of integer-cent two-sided 10s snapshots at `1¢` spread, `0.14%` at `>=2¢`.
- Queue depth ahead rose `3.9×–4.4×`: mean `339.1` shares (Stage 6) → `1,318.1` (S7 replay) / `1,497.8` (live).
- Empty-queue fills fell `44.9%` → `2.5%` / `1.4%`.
- `46-b` toxic gate activations collapsed `110×`: `203.0/w` → `1.84/w` replay (`1.82/w` live); `46-b` behaves like `tox_off`.
- 5s markout flipped from `+160.1 bps` (Stage 6) to `-95.5 bps` replay / `-42.2 bps` live.
- Live matched `288w`: `+$25.92`; replay matched `288w`: `-$64.94`; live never replicates the historical Stage 6 edge and is concentration-driven.
- Entry-gate arm results on `S7 S1 288w`: control `-$64.94`; `tox_off` identical; `spr_1c` `-$23.69`; `usd_50` `-$25.00`; `usd_150` `-$53.11`; `usd_100_ac` `-$43.31`; `usd_50_ac` `-$33.91`; `usd_100` `+$1.74` (`ExTop5 -$7.85`, 14 stranded windows `-$108.31`).
- `admit-cancel` is `NO_GO` in deep `1¢` queues: cancelling resting bids forfeits FIFO priority and destroys merge completion.

### Stage 6 context (`46-b`, `321w`, Dec 09–17)

- Total `+$79.36`, `+$0.2472/w`, Win `67.2%`, MaxDD `1.69%`.
- Replay-only, sparse pool over 9 days, single regime; ex-top-5 `+$3.14`, ex-top-10 `-$20.12`.
- Positive merge gain `+$104.13` (155 maker events + 1 taker_flatten), settlements `-$44.98`.
- Top 5 windows contribute `+$76.22` (~96% of total). Edge depended on `>=2¢` spreads and empty-queue fills (`44.9%`), both gone in the `1¢` regime.

### Closed `NO_GO` families (do not silently re-open)

- `mep_045` (`$0.45` cap): NO_GO; cap family closed.
- Dust tolerance + leg-1 cap: NO_GO 0/3; dust lowers merge rate; small caps overfit Nov and fail Dev.
- Leg-1 constant notional `$10/$12`: NO_GO 0/2.
- Passive reducing hedge override: NO-GO; saves stranded but destroys merge margin.
- Settlement fallback audit: 900/903 CLOB match; 3 spot-vs-strike mismatches zero residual; no settlement bias found.
- Mandatory flatten root cause: 241w/40 settlement windows/0 flattens in audit; 36/40 dust `<5 sh` blocked by min order size; 4/4 eligible books collapsed `24.8–60.8s` before `tau=30s`.
- Merge edge retention: merge gain `+$65.24` / `1,090.43` pairs (`+$0.05983/pair`, `t=3.89`, 87.25% OOS retention); settlement `-$33.56`; net `+$33.29` (`t=1.57`), underpowered (`1,300–1,541` IID windows needed for 80% power).
- Entry selection `cand_b_admit_cancel`: Dev-21 `+$33.29 → +$53.33`, but 46% episode loss rate; later failed in Stage 7 `1¢` queues (`-$43.31`).
- Path 1 latency: home TCP p50 `103.98 ms` / HTTPS p50 `124.89 ms`; latency first-order constraint.
- Stage 3/4/5 gate fairness research: earlier gates had fairness defects; Stage 5 only V2 passed DayCI95.
- Paper fill print test: 69.52% trade-through; 41.26% no earlier print at our price; 20.23% never printed at our price in window; fill model may overstate queue-position realism.
- Forward 512w test: delta `+$23.16` (`+$0.0452/w`), 86.7% exact ties, top-5 carry 45% of abs delta; verdict `UNDETERMINED`.
- Forward 404w/512w artifacts in `docs/forward-verdict-*`; do not treat as validated profitability.

### Lifecycle/discovery limitation

- `crates/risk-lifecycle/src/lifecycle.rs`: lifecycle hardcoded for `300` seconds (`epoch_duration_secs: 300`).
- `crates/feeds/src/discovery.rs`: `MarketInterval` supports only `FiveMin` (`btc-updown-5m-`) and `FifteenMin` (`btc-updown-15m-`); no ETH/SOL/XRP, no 1h/4h/daily intervals.
- `crates/cli/src/feeds_cmd.rs` and `data/pristine` have 15m capture plumbing only; no 15m strategy evidence, no non-BTC data.
- Therefore 15m is the cheapest structural expansion, and 1h/4h needs real code/data work. The user rejected waiting for that.

---

## 5. External Research Subagent Summary (Treat as Secondary Until Re-verified)

### Profitable-trader / market-structure report (2026-12-21)

- Fees: `fee = C × feeRate × p × (1 − p)`; maker fee `0%`; BTC 5m/15m taker rate reported `0.05`, other crypto `0.01`.
- Maker rebates volume-tiered: `0%` below `$200k` 30-day weighted maker volume; then `3%/7%/10%/15%`.
- Reported that the August 2026 `$1M` crypto liquidity-rewards program ended; sampled 5m/15m markets had no active `clobRewards`.
- Live BTC 5m sample: `1¢` spread, tick `0.01`, top ask depth hundreds to thousands of shares; 2¢ depth thousands.
- Wider/thinner candidates: BTC 4h/1d `2¢`, ETH 1h `3¢`, ETH 4h `2¢`, SOL 1h/4h wider, XRP 1h/4h `3¢`, etc. This supported the now-retracted 1h/4h pivot; not needed for the 5m plan.
- Order types/mechanics: GTC/GTD/FOK/FAK/post-only/batch; no in-place edit; min order size `5` USDC notional; tick sizes `0.01/0.001/0.0001`; crypto taker delay `150 ms` reported (planned `100 ms` Dec 18, 2026, unconfirmed); Dublin PrivateLink beta exists; remote retail latency disadvantage.
- Research papers reported (SSRN/arXiv IDs) on concentration of PnL, maker vs taker returns, favorite-longshot bias, latency, and cross-venue lead-lag. Do not rely on specific study numbers without re-fetch.

### Internal evidence synthesis report

- Confirmed Stage 6/Stage 7 decompositions above.
- Recommended:
  1. Run a decisive kill-test/markout analysis on BTC 5m passive MM in `1¢` books (no new data).
  2. Or test BTC 15m as cheapest structural escape hatch (one week capture; rejected by user as too slow).
  3. Cross-asset/lead-lag taker only if a mechanism exists; `OpenMarket` paper reported simple Binance lead-lag did not beat the book historically.
- Important caveat from synthesis: Stage 6 `record.json` labels `source: "live"` but rows are offline replays over captured windows; no live-paper validation for Stage 6.

---

## 6. Live 5m Maker Investigation (This Session)

### How it started

After the user rejected the 1h/4h pivot, the assistant queried the live data API at `2026-12-21T21:48:55Z`:

- Leaderboard endpoint `v2/leaderboard` (day/week/month/all; overall/crypto).
- `v2/trades` for sampled active 5m wallets, both `taker_only=false` and `taker_only=true`.
- `v2/user-stats` for all-time PnL/rebates/volume.
- Gamma `/events` for 48 consecutive BTC 5m windows and winners.

### Main result

- Profitable 5m makers exist: all 9 sampled accounts have positive all-time PnL; 9/9 positive month; 7/9 positive week; 8/9 negative day in saved snapshot.
- 8 of 9 are pure maker in this sample (zero taker-only rows). `mopeytern` is pure taker.
- Price ladders: sampled makers fill across the full 0.01–0.99 range; outside `[0.30,0.65]` shares are `46.4%–73.2%`.
- High fill frequency: `11.2–126.4` fills/window; controls `0.84` fills/window.
- Both buys and sells occur for `oZbjLKy`, `ed2KAFE`, `lousy-llama`, `hairyrhino`, `smushyferret`, `crunchysquid`; `sharpe-shooter` and `bayes-jumper` are buy-only in this sample.
- Trade-only settlement PnL for the two buy-only accounts over 48 windows was negative (`sharpe-shooter -$68.91`, `bayes-jumper -$1,016.07`), while their week/month/all-time PnL is positive. This is consistent with the current `1¢` day being hostile, not with a simple always-on buy ladder being sufficient.
- `raw/wallet_4h_summary.json` includes per-window net positions; `trade_only_pnl_valid` is `false` for `oZbjLKy` and `ed2KAFE` due to negative net positions (likely split/mint activity not exposed by trades API).

### Proposed direction (unverified)

- Keep BTC 5m.
- Replace single mid dual-bid with full-range passive ladder + small clips + inventory caps + two-sided inventory recycling/merge.
- Test offline first on existing `288w` capture and Stage 6 data, no new capture.
- Pre-registered gate before production: ≥10× fills/window, positive net, positive ex-top-5, controlled inventory tail, markout not strongly negative.
- If offline replay fails, stop; do not drift into live capital or long 1h/4h capture without explicit user approval.

---

## 7. Git, Worktree, and Operational Safety Notes

- Worktree is clean except these new research files (uncommitted at time of writing). Check `git status` before touching anything.
- Active `poly-as.exe` release process may exist at `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\target\release\poly-as.exe`; avoid release builds in that profile while it runs.
- Do not commit `data/`, `logs/`, `.env`, secrets, or raw multi-GB captures. These research raw files are small JSON/gzip under `docs/research/.../raw/`; still review before commit.
- Follow repo `AGENTS.md`: branch + PR; no direct commits to `main`; run Rust fmt/clippy/tests, PowerShell checks, and relevant pytest before delivery.
- No live trading authorization is implied by this research.

---

## 8. What the Next Agent Should Do

1. Read `REPORT.md` first.
2. Audit the raw files and API claims with fresh queries. Do not trust the summary blindly.
3. Specifically try to falsify:
   - the claim that a ladder strategy can beat `46-b` in the existing `1¢` replay;
   - the claim that fills outside `[0.30,0.65]` carry positive expectancy after markout/adverse selection;
   - the interpretation of negative net positions/splits for `oZbjLKy`/`ed2KAFE`.
4. Report a verdict on the proposed Phase A experiment to the user before implementing production changes.
5. Preserve the user's rules: work in Hebrew with the user; concise; no long capture wait without approval; no live capital without explicit authorization.

---

## 9. Follow-Up Review Response (Branch `docs/5m-review-followup`)

After PR #353, the reviewer requested stronger evidence on isolated 5m PnL, the `oZbjLKy`/`ed2KAFE` anomaly, latency, queue depth, and rebate thresholds. New data and report addendum §10 respond:

- **Isolated 5m PnL:** 7-day trades are 100% `btc-updown-5m` for all 9 original wallets and for `dangerously-skip-permissions`. All-time CLOSED positions are BTC 5m except 1 BTC 15m row (`hairyrhino`, `+$53.95` row mark) and 69 BTC 15m rows (`lousy-llama`, `-$705.63` row mark). `bosona` is mixed (70.95% BTC 5m) and is excluded from pure-5m claims. Files: `raw/followup_7d_family_summary.json`, `raw/closed_positions/summary.json`, `raw/trades_7d/`.
- **Position endpoint caveat:** `/v2/positions` row `realized_pnl` sums are not account PnL (`sharpe-shooter` row sum `$8.64M` vs `/v2/user-stats` realized ~`$67.7k`). Use only for market-family classification.
- **Anomaly resolution:** `oZbjLKy` and `ed2KAFE` have ~1,995 SPLITs and ~2,004 REDEEMs each over 7 days, no MERGE. Reconstructed signed activity cash flow: `oZbjLKy` 7d `+$473.68`, 1d `-$281.74`; `ed2KAFE` 7d `-$2,526.81`, 1d `-$1,015.27`. `/v2/user-pnl` 1w position changes are `-$204.22` / `-$2,415.98`, far from leaderboard `-$534,882.97` / `-$431,730.46`. Open `/v2/positions` rows show 5,629/5,633 and 5,391/5,395 zero-price unredeemed losing legs, summing `-$5.72M` / `-$4.52M` unrealized, while `/v2/user-stats` unrealized is only `-$82.31` / `-$146.42`. This is an API mark inconsistency tied to split legs, not a trading collapse. Files: `raw/anomaly_activity_summary.json`, `raw/anomaly_cashflow_summary.json`, `raw/positions/`.
- **Order books / queue:** live BTC 5m snapshot (`2026-12-21T23:15Z`, 5 snapshots 15s apart, 2 outcomes): `1¢` spread, best bid range `0.15–0.83`, top bid median `1,352` shares (min 10, max 2,388), 1¢ bid depth median `2,481`, 5¢ bid depth median `9,324`, level size p50 ~`731` shares, `orderMinSize=5` shares, tick `0.01`, `clobRewards=null`. Files: `raw/orderbooks/orderbooks_snapshot.json`, `raw/orderbook_queue_analysis.json`.
- **Latency:** home HTTPS probe p50: CLOB time `118.19 ms`, CLOB book `104.48 ms`, Gamma event `45.12 ms`, user-stats `119.79 ms`; p90 ~`117–134 ms`. Exact crypto taker delay is not `50 ms`: changelog shows `50 ms` Aug 17, raised to `150 ms` Sep 4, Dec 18 plan to lower to `100 ms`; live endpoint returns `itode=true`, exact value unexposed. File: `raw/latency_probe.json`, `raw/docs/changelog-predictions.md`.
- **Rebates:** maker fee `0%`; maker rebate `0%` under `$200k` 30-day weighted volume, then `3%/7%/10%/15%`; small operator gets `0%`. Maker tier snapshot: among 11 checked wallets, 4 at Tier 0 (`0%`), 2 at Tier 1 (`3%`), 5 at Tier 2 (`7%`). Material rebate dependence only for `oZbjLKy` (~38% of all-time PnL) and `ed2KAFE` (~31%); rest ≤~7%. Files: `raw/maker_tiers.json`, `raw/docs/maker-rebates.md`.
- **Corrections:** minimum order size is 5 shares, not 5 USDC notional; do not use 50 ms as current taker delay; extreme leaderboard week losses for `oZbjLKy`/`ed2KAFE` are not real trading losses.
- **Scripts added:** `collect_followup_wallets.py`, `collect_closed_positions.py`, `collect_anomaly_cashflow.py`, `collect_market_sources.py`, `analyze_orderbooks.py`, `collect_maker_tiers.py`.
- **Remaining open:** exact vendor cause of the leaderboard mark bug; exact active taker delay; whether a 5-share multi-level ladder gets filled behind ~`700–1,300` shares per level; whether it is positive at `0%` rebate after markout. Phase A offline replay remains the next step after independent verification.

---

## 10. Independent Verification Verdict (2026-12-22)

The reviewer audited the full report, `raw/`, the `288w` control JSONL, and saved Polymarket docs. Full details are in addendum §11 of `REPORT.md`. Conclusion:

- **Phase A passive ladder is rejected as originally specified.** Do not implement or backtest it on the old premise.
- **Post-NEX (Dec 19-21) 0 of 8 sampled makers have positive `position_pnl`.** Their pre-NEX Dec 15-18 total was about `+$72k`; post-NEX total was about `-$23.3k`. `oZbjLKy` is positive only after rebates; `ed2KAFE` remains negative after rebates. The taker `dangerously-skip-permissions` is positive post-NEX (`+$3,153` position PnL).
- **Not 8 independent strategies:** `oZbjLKy`/`ed2KAFE` share identical `wv_30d` and split/redeem counts; `smushyferret`/`hairyrhino`/`lousy-llama`/`crunchysquid` have identical activity calendars (zero fills Dec 19-20) consistent with one cloned bot. Effective maker evidence is about 4 bots.
- **Ladder mechanism not supported:** the only clear wide-ladder account (`bayes-jumper`) lost `-$6,478` post-NEX; `sharpe-shooter` and clones are dynamic/favorite quoters, not symmetric pair-merge ladders.
- **Structural barriers:** `5.7%-24.6%` of maker fills occur before `t=0`; median out-of-band bid level depth is `1,132` shares vs `691` in-band.
- **Labeling correction:** section 3.2 `All-time PnL` is `user_stats.realized_market_pnl`, not `leaderboard.all`.
- **Next direction:** no production/live changes. Any new hypothesis must address pre-open queue priority or a viable taker/immediate-execution edge, and must be pre-registered with fresh evidence.

---

## 11. Taker Follow-Up (2026-12-22) - `dangerously-skip-permissions`

After PR #355 the operator asked what the only post-NEX profitable account actually does. New derived evidence is in `raw/taker_dsp_analysis.json` (script: `analyze_taker_dsp.py`) and `raw/taker_dsp_activity_7d.json`.

- **Strategy:** dual-side taker buyer, not a market maker. `100,853` fills over `1,424` windows (`2026-12-14T21:50Z` to `2026-12-20T11:00Z`), `100% BUY`, both outcomes in `1,403` windows (`98.5%`), `taker_only` share `73.4%`. Median `10` shares/fill, `61` fills and `41` prices per window, `$303` cost/window. `0%` pre-open fills; median fill time `+125s`.
- **Hold to redemption:** rolling 7-day activity (`2026-12-22T01:46Z`): `1,378` REDEEMs (`$530,577.54`), `0` SPLIT, `0` MERGE, `6` taker-rebate payouts (`$2,166.52`), `6` maker-rebate payouts (`$172.50`).
- **Gross engine:** average entry `48.43¢/share`; winner side `542,789` shares at avg `57.60¢`, loser side `547,947` shares at avg `39.34¢`, sum `96.94¢` per pair vs `$1` payout. Winner/loser share ratio `0.9906` (no directional prediction). Near-simultaneous fills (`≤2s`) sum to `99.18¢` mean / `100.00¢` median, so the discount comes from time-separated dip entries, not instantaneous cross-book arb.
- **Fee threshold correction:** at `49¢+49¢=98¢`, fee is `0.05×p(1-p)=1.25¢/side` (`2.5¢/pair`), so a `98¢` pair loses `0.5¢`. Break-even is about `<97.5¢` at `50¢` (`<98.1¢` with 25% taker rebate). Of `1,403` windows, `62.9%` have pair cost `< $1`, but only `49.0%` beat fees and `52.4%` beat fees with rebate.
- **After fees, before rebates (`1w` series):** gross `+$14,336.38`; fees `-$8,710.29` (`60.8%` of gross); position `+$5,626.09`; rebates `+$2,544.67` taker + `+$217.31` maker (`+$2,761.98`); economic `+$8,388.07`. Post-NEX: gross `+$5,462.92`; fees `-$2,309.45`; position `+$3,153.48`; rebates `+$1,096.73`; economic `+$4,250.21`.
- **Per-window profile:** gross mean `+$10.38`, median `+$3.65`, stdev `$60.92`, positive in `749/1,403` windows (`53.4%`). Inferred gross `$14,565` splits into pair edge `$9,355` (`64.2%`) and imbalance residual `$5,210` (`35.8%`, `t ≈ 2.5`; not proven skill).
- **All-time snapshot (`2026-12-21T23:00Z`):** `2,138,684` fills, `41.90M` shares (`$20.33M`), gross `+$546,080.68`, fees `-$401,431.85`, position `+$144,648.83`, rebates `+$213,308.14` (+`$1,044.34` rewards), economic `+$359,001.32`.
- **Next gate:** read-only offline replay on existing Stage 7 `288w` capture: fee-adjusted `ask_up + ask_dn` edge, latency `0/50/100/150/250 ms`, displayed-size limits, settlement outcomes, positive net PnL at `0%` rebates and `≥150 ms` latency before any code.
- **Not verified:** per-fill maker/taker flag (only `taker_only` feed split and fees), exact trigger algorithm, and whether the edge survives remote latency.

**Updated answer for the verifying agent:** the ladder rejection in §11 stands. Two additions change the recommendation: (1) the only clearly profitable sampled account post-NEX is the taker `dangerously-skip-permissions`, which buys both sides in small clips throughout the window, holds to redemption, and is positive after fees before rebates (`+$5,626` week; `+$3,153` post-NEX); (2) the fee break-even for a `98¢` pair is `-0.5¢`, so the pair threshold is `<97.5¢` pre-rebate (`<98.1¢` with 25% rebate), and only `49.0%` of its windows clear that. The next step is a pre-registered offline taker-replay gate on the existing Stage 7 capture, not a maker ladder prototype and not production changes.

---

**Status:** Independent verification complete for the ladder verdict. §12 of `REPORT.md` adds the taker follow-up; no new strategy code implemented.
