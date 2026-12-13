# Stage 3 — Full Chronological Confirmation: Pre-Registration

- **Status:** `LOCKED` — written `2026-12-11`, before any Stage 3 replay. Not run.
- **Pool:** `903` windows, pinned in [inputs/pristine-903w.txt](inputs/pristine-903w.txt).
- **Roster:** `10` configurations in two labelled groups, see §2.
- **Decision:** every `APPROVED` row advances to Stage 4. No finalist is named at this stage (amended `2026-12-11`, see the banner below and §6.3).
- **Binding rule:** no threshold, pool, roster or selection rule changes after the read. See §8.

> **[Amendment — 2026-12-11, operator directive, retroactive]** §6.3 steps 2 and 4 are superseded. Step 2 (drop tail failures) is removed: no configuration is blocked at any stage because of one bad window. The track bounds (`-$12.50` A, `-3.5%` of bankroll B) survive only as `TAIL-REVIEW` flags. Step 4 (one finalist per track by Net) is removed: every `APPROVED` row advances, with no headcount cap. The corrected Stage 3 pool is the 15 approved rows (11 flagged for Stage 4 mechanism review, 0 Track A because both canary rows failed `G4`). Per §8, the original read stays published beside this amendment in [ledger/results.md](ledger/results.md) §7.

> **Labels:** **[Decision]** a locked rule. **[Verified Fact]** checked against the repository or the `logs/sweeps/stage2-gatefix/` summaries. **[Plan]** an execution step not yet performed.

> **Terms:** a **gate** is one pass/fail survival check (`G1`–`G6`). A **track** is a capital route: Track A is the small canary route, Track B is the scaled Kelly route. A **candidate** is one configuration that advances to Stage 4. A **window** is one `300`-second recorded BTC UP/DOWN epoch.

---

## 1. What this stage answers

**[Decision] One question.** Does a Stage 2 configuration keep its measured behaviour when replayed in one unbroken chronological path over all `903` pristine windows?

**[Verified Fact] It supplies `0` new out-of-sample windows.** Stage 1 spent `350` windows. Stage 2 spent the complementary `553`. Stage 3 reads all `903`, so every window here was already seen by an earlier stage. Stage 3 measures path behaviour, not new evidence. Only Stage 6, on virgin windows that no earlier stage or configuration has seen, replayed, or used for selection, supplies new evidence (amended `2026-12-13`: virginity replaces the capture-after-freeze condition).

**[Decision] Stage 3 therefore claims three things only:**

1. Whether each retained configuration still clears `G1`–`G6` on a longer, unbroken series.
2. Which of them has the best path shape per capital track, by a fixed rule.
3. Which one Track A row and one Track B row move to Stage 4.

**[Decision] Stage 3 does not claim:** profitability, robustness to latency, or anything about a future regime. Latency is Stage 5. A future regime is Stage 6.

---

## 2. Roster

**[Verified Fact]** Ten configurations were named before this run. Five cleared the amended `G1`–`G6` gates in the Stage 2 gatefix rerun (Group 1). Five lead one Stage 2 metric each and were directed by the owner (Group 2). Group 2 is a disclosed exception to the no-`FAIL`-to-Stage-3 rule. Every Group 2 row failed at least one Stage 2 gate.

The parameter values below were read from each block's `summary.txt` config table, not copied from memory.

| # | Block | Config | Kelly / flat | Key non-default parameters | Stage 2 Net @ 0% | Stage 2 verdict | Group |
| ---: | :--- | :--- | :--- | :--- | ---: | :--- | :--- |
| 1 | `S2-01a` | `#4/4` | Kelly `$1000`, `c 0.25` | `EP 0.8`, `EPx $0.65`, `cutoff 120s`, tox `off` | `+$33.03` | `APPROVED` | G1 |
| 2 | `S2-01b` | `#3/5` | Kelly `$1000`, `c 0.25` | `EP 0.7`, tox `$0.03`, `AdmitCxl false` | `+$69.49` | `APPROVED` | G1 |
| 3 | `S2-02a` | `#2/4` | Kelly `$1000`, `c 0.25`, cap `$100` | `EP 0.7`, tox `$0.02` | `+$103.41` | `APPROVED` | G1 |
| 4 | `S2-02a` | `#3/4` | Kelly `$1000`, `c 0.25`, cap `$100` | `EP 0.7`, tox `$0.03` | `+$70.95` | `APPROVED` | G1 |
| 5 | `S2-02a` | `#4/4` | Kelly `$1000`, `c 0.25`, cap `$100` | `EP 0.7`, tox `$0.04` | `+$51.58` | `APPROVED` | G1 |
| 6 | `S2-01b` | `#2/5` | Kelly `$1000`, `c 0.25` | `EP 0.7`, tox `$0.02` | `+$291.62` | `FAIL(G3)` | G2 |
| 7 | `S2-04d` | `#4/4` | flat `VMax $100`, `Base 100sh` | `EPx $0.65`, `cutoff off`, leg-1 `$25` | `+$288.67` | `FAIL(G2)` | G2 |
| 8 | `S2-05d` | `#1/1` | flat `VMax $50`, `Base 20sh` | `EP 0.8`, `EPx off`, `cutoff off`, pair `$0.97` | `+$42.04` | `FAIL(G4)` | G2 |
| 9 | `S2-02b` | `#1/6` | Kelly `$500`, `c 0.25` | `EP 0.8`, `EPx $0.65`, `cutoff 120s` | `+$6.40` | `FAIL(G3)` | G2 |
| 10 | `S2-04a` | `#1/2` | flat `VMax $25`, `Base 10sh` | `EPx $0.75`, `cutoff off` | `+$55.68` | `FAIL(G3)` | G2 |

**[Verified Fact] Group 2 metric leaders, measured on `553w`:**

| Metric | Config | Value |
| :--- | :--- | ---: |
| Net at `0%` and ROI | `S2-01b` `#2/5` | `+$291.62`, `4.11%` |
| Net at `3%` | `S2-04d` `#4/4` | `+$299.19` |
| Retention `G3` (time order) | `S2-05d` `#1/1` | `1,254%` |
| Retain R (random split) | `S2-02b` `#1/6` | `204%` |
| Tail gate, worst window | `S2-04a` `#1/2` | `-$6.24` |

**[Decision] The group label does not decide anything.** It labels a row. A Group 2 row wins a track only by passing every gate on `903w` and ranking first under §6. A Group 1 row has no advantage.

---

## 3. Pinned pool

**[Decision] One input source.** Every block passes `-InputList tournament/stage-3/inputs/pristine-903w.txt`. `-AllCaptures` and `-Latest` are forbidden for this stage, because `data/pristine/` now holds `978` windows.

**[Verified Fact] Pool bounds, measured `2026-12-11` against `data/pristine/manifest.json` (`updated_utc 2026-12-10T17:19Z`, `window_count 978`):**

| Check | Value |
| :--- | ---: |
| Windows on disk and in the manifest | `978` |
| Stage 3 pool, `utc_date <= 2026-12-08` | `903` |
| Held back for Stage 6 (`2026-12-09` `10`, `2026-12-10` `65`) | `75` |
| Overlap between pool and held set | `0` |
| Pool plus held equals disk | `True` |
| Pool rows missing from disk | `0` |
| UTC days in the pool | `11` |

| UTC date | Windows | | UTC date | Windows |
| :--- | ---: | :--- | :--- | ---: |
| `2026-11-28` | `117` | | `2026-12-04` | `30` |
| `2026-11-29` | `70` | | `2026-12-05` | `53` |
| `2026-11-30` | `90` | | `2026-12-06` | `104` |
| `2026-12-01` | `147` | | `2026-12-07` | `110` |
| `2026-12-02` | `89` | | `2026-12-08` | `24` |
| `2026-12-03` | `69` | | **Total** | **`903`** |

**[Decision] The `75` Dec 09–10 windows stay untouched.** They are the only new UTC dates available for the Stage 6 fresh capture. Stage 6 needs at least `300` windows across at least `3` new dates, so these two dates are a start, not a finish. Reading them now would spend them.

**[Verified Fact]** The Stage 2 `553` windows are a strict subset of this file (`0` missing rows). Filter 4 needs `400` windows, so `903 >= 400` clears it on every row.

---

## 4. Run design

**[Decision] Replay the seven parent blocks in full, not the ten rows alone.** `G6` counts profitable neighbours inside one block. A block replayed with one configuration produces no neighbour count, so its verdict reads `N/A`, and no row in it can be `APPROVED`. Full blocks keep `G6` defined and keep the run comparable with Stage 2 row for row.

**[Decision] The decision set is the `26` rows in these seven blocks.** The ten roster rows are guaranteed entry. The other sixteen are neighbours that `G6` needs, and they must be judged by the same rule. Excluding them would discard a gate-passing row for no scientific reason. They are reported as context rows and they may win a track.

| Block | Axis under test | Configs | Track membership |
| :--- | :--- | ---: | :--- |
| `S2-01a` | Kelly anchor vs flat control, entry prob `0.7 / 0.8` | `4` | `2` Kelly (B), `2` flat `$50` (A reserve) |
| `S2-01b` | Toxic spread `off / $0.02 … $0.05`, Kelly `$1000` | `5` | B |
| `S2-02a` | Toxic spread `off / $0.02 … $0.04`, Kelly cap `$100` | `4` | B |
| `S2-02b` | Bankroll `$500 / $750 / $1000` × `c 0.25 / 0.30` | `6` | B |
| `S2-04a` | Flat `$25`, entry price `$0.75 / off` | `2` | A |
| `S2-04d` | Flat `$100`, leg-1 notional `$18 / $25`, cutoff `120s / off` | `4` | none, diagnostic |
| `S2-05d` | Pair cap `$0.97` on `off/off` | `1` | A reserve |
| **Total** | | **`26`** | |

**[Verified Fact] Duration estimate.** Stage 2 averaged `702 s` per configuration on `553` windows. The pool is `1.63×` larger, so expect about `1,145 s` per configuration, or about `8.3` hours for `26` configurations at `-Workers 12`. This is an estimate, not a measurement.

---

## 5. Exact sweep commands

**[Decision] Seven commands, one per block.** Each one copies its Stage 2 command and changes only three things: the input list, the output directory, and `-G5ReportOnly`. Every parameter value stays as recorded.

**[Decision] Fixed flags on every command:**

- `-InputList tournament/stage-3/inputs/pristine-903w.txt`
- `-QueueDecay conservative`
- `-G5ReportOnly` — required. Without it, `G5` becomes binding again and its measured minimum (`34%` drag, `65%` tail) blocks all `26` rows.
- No `-DeferOrderGates`. That flag masks `G1`–`G4` as `DEFERRED`.
- `-Workers 12`
- `-SkipBuild -BinPath target/release/poly-as.exe` — record the binary hash in the run record.
- `-OutputDir logs/sweeps/stage-3/<block-id>` — the runner refuses an existing directory. A new directory is a fresh run.

```powershell
# 1) S2-01a — anchor and Kelly entry prob
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -Bankrolls off,large -KellyFractions 0.25 -MaxEntryProbs 0.7,0.8 `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe `
  -OutputDir logs/sweeps/stage-3/S2-01a-anchor-and-kelly-prob

# 2) S2-01b — Kelly entry prob 0.7, toxic plateau
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -Bankrolls large -KellyFractions 0.25 -MaxEntryProbs 0.7 `
  -ToxicEntrySpreads off,20000,30000,40000,50000 -AdmitCancelOrders false `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe `
  -OutputDir logs/sweeps/stage-3/S2-01b-kelly-ep07-toxic-plateau

# 3) S2-02a — Kelly entry prob 0.7, hard cap $100
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -Bankrolls large -KellyFractions 0.25 -MaxEntryProbs 0.7 -KellyHardCap 100 `
  -ToxicEntrySpreads off,20000,30000,40000 -AdmitCancelOrders false `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe `
  -OutputDir logs/sweeps/stage-3/S2-02a-kelly-ep07-cap100

# 4) S2-02b — Kelly scale grid
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -Bankrolls 500,750,1000 -KellyFractions 0.25,0.30 `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe `
  -OutputDir logs/sweeps/stage-3/S2-02b-kelly-scale-grid

# 5) S2-04a — small safe canary, Track A
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -VMax 25 -BaseSize 10 -MaxEntryPrices 0.75,off -EntryCutoffs off `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe `
  -OutputDir logs/sweeps/stage-3/S2-04a-small-safe-canary

# 6) S2-04d — leg-1 constant notional
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -VMax 100 -BaseSize 100 -Leg1MaxNotionals 18000000,25000000 -EntryCutoffs 120,off `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe `
  -OutputDir logs/sweeps/stage-3/S2-04d-leg1-const-notional

# 7) S2-05d — max pair bid $0.97
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -MaxCombinedBidMicro 970000 -MaxEntryPrices off -EntryCutoffs off `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe `
  -OutputDir logs/sweeps/stage-3/S2-05d-maxpair-970k
```

**[Decision] Run the commands one at a time.** A second sweep in the same worktree disturbs timing and can interleave two writers into one ledger.

**[Decision] The `0%` rebate floor decides.** The `3%` Tier-1 reading is a memo and can never turn a fail into a pass.

---

## 6. Gate rules and advancement (amended `2026-12-11`)

> **[Operative rule]** The original §6.3 steps 2 and 4 are superseded by the banner at the top of this document. Read the steps below as the locked original. The current rule is: `APPROVED` advances, a tail breach adds a `TAIL-REVIEW` flag, and no finalist is named at Stage 3.

### 6.1 Gates, as amended on `2026-12-10`

**[Decision] No threshold changes.** These are the gates Stage 2 read after the amendment.

| Gate | Rule | Reading |
| :--- | :--- | :--- |
| `G1` | In-sample Net `> $0` | median of `200` seeded random `70/30` splits, seed `20261210` |
| `G2` | Out-of-sample Net `> $0` | the same random median |
| `G3` | Retention `>= 50%`, per window | chronological tail, last `30%` of the window order |
| `G4` | Max drawdown `<= 25%` of peak equity | read only when `G1` passes, else `GATED` |
| `G5` | Drag `<= 30%`, tail `<= 50%` | **report-only**, cell reads `REPORT`, both values recorded |
| `G6` | Profitable neighbours `>= 60%` | same-block `±1` axis neighbours |

**[Verified Fact] `G6` is a proxy.** The specification has no `±1` collapse test behind it. `G6` still gates here because the owner has not ruled on its authority. The audit recommends report-only until that test exists. This plan does not change it, and it does not hide it: a `FAIL(G6)` row is reported as a `G6` failure.

**[Decision] A row is eligible only if its `0%` verdict reads `APPROVED`.** `APPROVED` means `G1`–`G4` pass, `G5` is reported, and `G6` passes. `UNDERPOWERED` cannot occur, because `903 >= 400`.

### 6.2 Track assignment

**[Decision] Track A is the canary route.** Non-Kelly rows with `VMax <= $25`. Only `S2-04a` `#1/2` and `#2/2` qualify. The `VMax $50` flat rows (`S2-05d`, `S2-01a` `#1`, `#3`) are **Track A reserve**: they may show a result, but they cannot become the finalist, because the `canary-live` latch rejects `--canary-max-usd > 25`. Changing that cap needs its own decision.

**[Decision] Track B is the scaled Kelly route.** Kelly rows with bankroll `$250–$1000`. That is every Kelly row in the seven blocks.

**[Decision] `S2-04d` stays diagnostic.** Flat `VMax $100` fits neither track. It informs the record and cannot be named a finalist.

### 6.3 Selection rule

**[Decision] Apply these steps in order, once, after all seven summaries exist.**

1. Drop every row whose `0%` verdict is not `APPROVED`.
2. Drop every row that fails its track's tail condition:
   - Track A: worst single complete window `>= -$12.50`.
   - Track B: worst single complete window `>= -3.5%` of its bankroll. At `$500` that is `-$17.50`, at `$750` `-$26.25`, at `$1000` `-$35.00`.
3. Rank the remaining rows in each track by:
   1. Net at `0%`, descending. All rows cover `903` windows, so this equals `Net/w` and the ordering is the same.
   2. Lower `MaxDD%`, as the first tie-break.
   3. Higher day-clustered `95%` lower bound in `$/w`, as the second tie-break.
   4. Smaller absolute worst window, as the third tie-break.
4. Name the top row of each track the finalist. At most one per track.
5. If a tie remains after step 3.4, record a tie and name no finalist for that track. The owner decides.
6. If a track has no eligible row, record `none` for that track. Do not promote the reserve, and do not relax a gate.

**[Decision] Worst window is computed from the run, not read from the summary.** Sum `net_pnl_micro` over the `complete` `window_end` rows per configuration, take the minimum, and confirm the sum equals the row's Net. A mismatch means the log is damaged and the row is void.

**[Decision] No fallback ordering.** The group label, the Stage 2 rank, and the Stage 2 Net are not tie-breaks. They appear in the report as context only.

> **[Amendment — `2026-12-11`] The operative flow replaces steps 2 and 4:**
> 1. Keep every row whose `0%` verdict is `APPROVED`.
> 2. Compute the worst complete window. If it is below the track bound, add a `TAIL-REVIEW` flag. Do not drop the row.
> 3. Advance every `APPROVED` row to Stage 4. There is no headcount cap. Net order is a report order, not a selection.
> 4. Any `TAIL-REVIEW` row gets a Stage 4 mechanism review: sizing-cap variant, neighbouring toxic spread, `100ms` replay.
> 5. One candidate is frozen only before Stage 6, by the pre-registered freeze rule (`100ms` pass, then plateau centre, then tail/`MaxDD` tie-breaks). Not by Net argmax.
> 6. A track with no `APPROVED` row records `0` advancing. The reserve is not promoted and no gate is relaxed.

---

## 7. What each outcome means

> **[Amendment — `2026-12-11`]** The two finalist rows below describe the original §6.3 rule. Under the operative rule every `APPROVED` row advances, so read them as `track has advancing rows` and `track has zero advancing rows`.

| Outcome | Reading | Next step |
| :--- | :--- | :--- |
| Track A finalist named | A `$25` canary-compatible row holds `G1`–`G6` and the tail bound over `11` days | Stage 4 ablation on that row, then Stage 5 latency |
| Track B finalist named | A Kelly row holds the gates over `11` days | Same, with the `3.5%` bankroll tail bound |
| Track A `none` | No `$25` row holds the gates | Stage 4 either reduces the `$25` grid or accepts no canary candidate yet |
| Track B `none` | No Kelly row holds the gates | Stage 3 closes with no scaled candidate. The edge claim stays at Stage 2 |
| Both `none` | Nothing survives the full path | Stage 3 records a negative result. No threshold changes. Revisit the design, not the gate |

**[Decision] A `none` result is a valid result.** It is recorded and published. It is not a reason to rerun a block, change a cap, or move the pool.

---

## 8. No changes after the read

**[Decision] These are frozen once the first Stage 3 `summary.txt` exists:** the pool list, the seven block definitions, every sweep flag, the `G1`–`G6` rules, the track assignment, the tail bounds, and the ranking order.

**[Decision] Forbidden after the read:**

- Editing a threshold, a cap, or a selection step.
- Adding or removing a configuration, or a block.
- Rerunning a block to look for a better verdict.
- Tuning any parameter on the `903` windows.
- Treating a `3%` rebate reading as a promotion.
- Naming a finalist that failed a gate.

**[Decision] Mechanical failure is the only rerun reason.** A crash, a truncated log, or a count other than `903` windows voids the block. Rerun the identical command into a new directory and record both runs. Its Net and gates are read from the second run only.

**[Decision] A changed plan is a new pre-registration.** If a rule in §6 needs to change after the read, this document is superseded by a new dated one. The old result stays published beside it.

---

## 9. Outputs and records

**[Plan] Per block:** `logs/sweeps/stage-3/<block-id>/summary.txt`, `sweep-run-record.json`, and one `.jsonl` per configuration. These stay local and git-ignored, as in Stage 2.

**[Plan] Stage record:** `tournament/stage-3/ledger/` holds the block list, the binary hash, the pool file hash, and the read date.

**[Plan] Results, once all blocks finish:**

1. Build the Stage 3 scorecard from the seven summaries, including all `26` rows and both tiers.
2. Compute worst window per row from the `window_end` rows and confirm the sum against Net.
3. Write the advancement table: gate row, track, worst window and `TAIL-REVIEW` flag for every advancing row, plus any frozen candidate and its freeze rule.
4. Publish the Stage 3 result page under `tournament/stage-3/dashboard/`, in the Stage 2 style, with a `G1`/`G2` badge and a track column.
5. Update `PROJECT_STATE.md` and `tournament/stage-2/plan.md` §4 with the read date and the outcome.

**[Decision] A dashboard is a record, not a selector.** It restates the ranking. It cannot change it.

---

## 10. Pre-run checklist

Run every item before command 1. Stop if any item fails.

1. `git status` is clean and `HEAD` is `origin/main`.
2. No `poly-as.exe` is running: `Get-CimInstance Win32_Process -Filter "Name = 'poly-as.exe'"` returns nothing.
3. `target/release/poly-as.exe` is built from this `HEAD`. Record its SHA-256.
4. `tournament/stage-3/inputs/pristine-903w.txt` has `903` non-blank, non-comment lines, and every path resolves in `data/pristine/`.
5. `data/pristine/manifest.json` reports `978` windows.
6. `logs/sweeps/stage-3/` does not contain a block directory yet.
7. The seven commands in §5 are copied exactly, including `-G5ReportOnly`.

**[Decision] If item 4 or 5 changed, stop.** A pool that moved is a new pre-registration, not a rerun.

---

## 11. Known limits of this stage

**[Verified Fact]**

1. `903` windows hold `0` new out-of-sample data. Every window was already seen by Stage 1 or Stage 2.
2. `92.8%` of the Stage 2 windows came from a closed forward campaign. Stage 3 inherits that history.
3. `G3` reads a chronological tail that is not a locked holdout.
4. `G6` is a neighbour proxy with no collapse test.
5. One path over `11` days is one sample of regime order. Stage 3 cannot estimate how the path varies.
6. Fill realism is simulated. The `20.23%` zero-print trade-through share from the paper-fill print test stays an open risk until Stage 7.

**[Decision] The plan does not claim around these limits.** They are printed with the result.
