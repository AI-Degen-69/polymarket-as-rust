# Stage 4 — Targeted Mechanism Ablation: Pre-Registration

- **Status:** `LOCKED` — written `2026-12-12`, before any Stage 4 replay. Not run.
- **Pool:** the Stage 3 pool, `903` windows, [../stage-3/inputs/pristine-903w.txt](../stage-3/inputs/pristine-903w.txt), `SHA-256` `8E75D610CC93743DFC2A120A2C9266192CFC0BC2EE60F00AA5C3B0BB13DB0E1F`.
- **Roster:** the `15` approved Stage 3 rows. `11` carry a `TAIL-REVIEW` flag. `0` Track A rows.
- **Runs:** `9` blocks, `41` configurations, single-variable arms only.
- **Binding rule:** no threshold, pool, block or selection rule changes after the read. See §8.

> **[Record — `2026-12-12`] Stage 4 ran and closed.** `9` of `9` blocks, `41` of `41` configurations, `14` eligible. The status line above records the lock, not the current state. Read: [ledger/results.md](ledger/results.md).

> **Labels:** **[Decision]** a locked rule. **[Verified Fact]** checked against the repository or the Stage 3 record. **[Plan]** an execution step not yet performed.

> **Terms:** an **arm** is one single-variable change to a parent configuration. A **parent** is one Stage 3 approved row. A **flag** is the `TAIL-REVIEW` marker. A **variant** is the parent plus one arm.

---

## 1. What this stage answers

**[Decision] One question.** Does a flagged Stage 3 row keep its measured behaviour when one named mechanism is changed, and does it survive a `100 ms` wire delay?

**[Verified Fact] It supplies `0` new out-of-sample windows.** Stage 4 replays the same `903` windows as Stage 3. It measures mechanism, not new evidence. Only Stage 6 supplies new evidence.

**[Decision] Stage 4 claims three things only:**

1. Whether a single-variable variant of each flagged row still clears `G1`–`G6` on `903w`.
2. Whether each approved row keeps `Net > $0` and `Retention >= 50%` at a `100 ms` wire delay.
3. Which rows advance to Stage 5, each with a fixed setting and its mechanism flag state.

**[Decision] Stage 4 does not claim:** profitability, robustness to a future regime, or fill realism. Stage 6 tests a new regime. Stage 7 audits fills.

---

## 2. Roster and flags

**[Verified Fact]** `15` of `26` Stage 3 rows read `APPROVED` at the `0%` rebate floor. The source is [../stage-3/ledger/results.md](../stage-3/ledger/results.md) §7, read `2026-12-11`.

| Parent block | Configs approved | Flag | Worst window | Reason for the flag |
| :--- | :--- | :--- | ---: | :--- |
| `S2-01a-anchor-and-kelly-prob` | `#2/4`, `#4/4` | `TAIL-REVIEW` | `-$45.04`, `-$39.15` | Past `-3.5%` of `$1000` (`-$35.00`) |
| `S2-01b-kelly-ep07-toxic-plateau` | `#1/5`–`#5/5` | `TAIL-REVIEW` | `-$44.18` to `-$55.79` | Past the same bound |
| `S2-02a-kelly-ep07-cap100` | `#1/4`–`#4/4` | none | `-$19.83` | Inside the bound |
| `S2-02b-kelly-scale-grid` | `#3/6`–`#6/6` | `TAIL-REVIEW` | `-$31.61` to `-$40.60` | Past `-3.5%` of `$750` and `$1000` |
| `S2-04a`, `S2-04d`, `S2-05d` | `0` | — | — | No approved row |

**[Verified Fact] `S2-01a` `#2/4` is the same configuration as `S2-01b` `#1/5`.** Both read `+$321.14` and `-$45.04` in Stage 3. Stage 4 therefore has `14` unique parent configurations.

**[Decision] No Track A row exists.** Both `S2-04a` canary rows fail `G4` (MaxDD `33%`, `38%`). Stage 4 does not add a `$25` grid. A canary candidate needs its own dated pre-registration.

---

## 3. Pinned pool

**[Decision] One input source.** Every block passes `-InputList tournament/stage-3/inputs/pristine-903w.txt`. `-AllCaptures` and `-Latest` are forbidden, because `data/pristine/` holds more windows than this pool.

**[Verified Fact] Pool bounds:**

| Check | Value |
| :--- | ---: |
| Windows in the pool file | `903` |
| UTC days | `11` (`2026-11-28` to `2026-12-08`) |
| Windows replayed before (Stage 1 or Stage 2) | `903` |
| New out-of-sample windows | `0` |
| Windows held for Stage 6 (`2026-12-09`, `2026-12-10`) | `75` |

**[Decision] The `75` Dec 09–10 windows stay untouched.** Reading them now spends them. Stage 6 needs at least `300` windows across at least `3` new UTC dates.

**[Decision] A pool hash mismatch stops the run.** The hash in the header is the pinned value. A different file is a new pre-registration, not a rerun.

---

## 4. Arms

**[Decision] One variable per arm.** Each arm changes exactly one setting of a parent row. Every other parameter stays as recorded in the parent block.

### 4.1 Arm `cap` — sizing cap `$100`

**Hypothesis.** The tail breach comes from Kelly active sizing, which can reach the default `$300` cap. `S2-02a` already runs at `$100` and holds the smallest worst window (`-$19.83`).

| Block | Parent block | Change | Configs |
| :--- | :--- | :--- | ---: |
| `S4-01a-cap100` | `S2-01a` | `-KellyHardCap 100` | `4` |
| `S4-01b-cap100` | `S2-01b` | `-KellyHardCap 100` | `5` |
| `S4-02b-cap100` | `S2-02b` | `-KellyHardCap 100` | `6` |

**[Decision] `$100` is the only cap level.** A `$50` level is a separate arm and is not part of this run. Add it only if `$100` fails for every flagged row.

### 4.2 Arm `tox` — neighbouring toxic spread

**Hypothesis.** The tail breach depends on the entry-toxicity gate value. A neighbour tells whether the parent sits on a plateau or on a spike.

| Block | Parent block | Change | Configs |
| :--- | :--- | :--- | ---: |
| `S4-01c-ep08-toxic` | `S2-01a` `#4/4` | Toxic spread `off -> $0.02, $0.03` at `EP 0.8` | `3` |
| `S4-02b-tox20000` | `S2-02b` `#3/6`–`#6/6` | Toxic spread `off -> $0.02` | `4` |

**[Verified Fact] `S2-01b` needs no new toxic block.** Its Stage 3 block already spans `off`, `$0.02`, `$0.03`, `$0.04`, `$0.05`. Every flagged `S2-01b` row sits inside that measured plateau. Stage 4 reads it, and runs nothing.

### 4.3 Arm `lat` — `100 ms` wire delay

**Hypothesis.** The edge survives a `100 ms` round trip, as the `769w` stress suggested for `arm0_control` (`75%` retention).

| Block | Parent block | Change | Configs |
| :--- | :--- | :--- | ---: |
| `S4-L01a-lat100` | `S2-01a` | `-LatencyMs 100` | `4` |
| `S4-L01b-lat100` | `S2-01b` | `-LatencyMs 100` | `5` |
| `S4-L02a-lat100` | `S2-02a` | `-LatencyMs 100` | `4` |
| `S4-L02b-lat100` | `S2-02b` | `-LatencyMs 100` | `6` |

**[Decision] `100 ms` only.** `40 ms` is the parent measurement from Stage 3. `250 ms` belongs to Stage 5, which tests both tracks in one replay design.

### 4.4 Run size

| Arm | Blocks | Configs |
| :--- | ---: | ---: |
| `cap` | `3` | `15` |
| `tox` | `2` | `7` |
| `lat` | `4` | `19` |
| **Total** | **`9`** | **`41`** |

**[Verified Fact] Duration estimate.** Stage 3 ran `26` configurations on `903w` in `10,409 s` of block time at `-Workers 12`, about `400 s` per configuration. `41` configurations give about `16,400 s`, or `4.6 h`. This is an estimate, not a measurement.

---

## 5. Exact sweep commands

**[Decision] Fixed flags on every command:**

- `-InputList tournament/stage-3/inputs/pristine-903w.txt`
- `-QueueDecay conservative`
- `-G5ReportOnly`
- No `-DeferOrderGates`
- `-Workers 12`
- `-SkipBuild -BinPath target/release/poly-as.exe`
- `-OutputDir logs/sweeps/stage-4/<block-id>`

**[Decision] Run one block at a time.** The launcher enforces this. Two sweeps in one worktree disturb timing.

```powershell
# cap arm — Kelly hard cap $100
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -Bankrolls off,large -KellyFractions 0.25 -MaxEntryProbs 0.7,0.8 -KellyHardCap 100 `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe -OutputDir logs/sweeps/stage-4/S4-01a-cap100

pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -Bankrolls large -KellyFractions 0.25 -MaxEntryProbs 0.7 `
  -ToxicEntrySpreads off,20000,30000,40000,50000 -AdmitCancelOrders false -KellyHardCap 100 `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe -OutputDir logs/sweeps/stage-4/S4-01b-cap100

pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -Bankrolls 500,750,1000 -KellyFractions 0.25,0.30 -KellyHardCap 100 `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe -OutputDir logs/sweeps/stage-4/S4-02b-cap100

# tox arm — neighbouring entry-toxicity spread
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -Bankrolls large -KellyFractions 0.25 -MaxEntryProbs 0.8 `
  -ToxicEntrySpreads off,20000,30000 `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe -OutputDir logs/sweeps/stage-4/S4-01c-ep08-toxic

pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -Bankrolls 750,1000 -KellyFractions 0.25,0.30 -ToxicEntrySpreads 20000 `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe -OutputDir logs/sweeps/stage-4/S4-02b-tox20000

# lat arm — 100 ms wire delay
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -Bankrolls off,large -KellyFractions 0.25 -MaxEntryProbs 0.7,0.8 -LatencyMs 100 `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe -OutputDir logs/sweeps/stage-4/S4-L01a-lat100

pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -Bankrolls large -KellyFractions 0.25 -MaxEntryProbs 0.7 `
  -ToxicEntrySpreads off,20000,30000,40000,50000 -AdmitCancelOrders false -LatencyMs 100 `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe -OutputDir logs/sweeps/stage-4/S4-L01b-lat100

pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -Bankrolls large -KellyFractions 0.25 -MaxEntryProbs 0.7 -KellyHardCap 100 `
  -ToxicEntrySpreads off,20000,30000,40000 -AdmitCancelOrders false -LatencyMs 100 `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe -OutputDir logs/sweeps/stage-4/S4-L02a-lat100

pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -Bankrolls 500,750,1000 -KellyFractions 0.25,0.30 -LatencyMs 100 `
  -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath target/release/poly-as.exe -OutputDir logs/sweeps/stage-4/S4-L02b-lat100
```

**[Decision] The launcher is the supported path.** `pwsh -File scripts/run-stage4.ps1` runs the nine blocks in order, checks the pre-flight list, and writes one log per block. The commands above are the record of what it sends.

---

## 6. Gates and decision rule

### 6.1 Gates

**[Decision] No gate changes.** `G1`–`G6` keep the amended `2026-12-10` reading. `G5` is report-only. The `0%` rebate floor decides.

| Gate | Rule |
| :--- | :--- |
| `G1` | In-sample Net `> $0` (median of `200` seeded `70/30` splits, seed `20261210`) |
| `G2` | Out-of-sample Net `> $0` (same median) |
| `G3` | Retention `>= 50%`, per window, chronological tail |
| `G4` | Max drawdown `<= 25%` of peak equity, read only when `G1` passes |
| `G5` | Drag and tail reported, not gated |
| `G6` | Profitable neighbours `>= 60%` |

**[Decision] The worst window is report-only at every stage.** A single bad window never blocks a row. It is measured from the run logs and printed.

**[Decision] Window integrity is mandatory.** A block is `VOID` when a row has fewer than `903` complete windows, or when the sum of `net_pnl_micro` over `complete` `window_end` rows does not match the row Net. Rerun the identical command into a new directory. Read the second run only.

### 6.2 Eligibility

**[Decision] A variant is eligible when all four hold:**

1. The `0%` verdict reads `APPROVED`.
2. Net at `0%` is `> $0`.
3. Retention `>= 50%` against its parent, per window.
4. Window integrity passes.

**[Decision] Retention is parent-relative, not gate-relative.** Retention = `Net(variant) / Net(parent)`. Both cover `903` windows. The parent Net is the Stage 3 row value. A parent Net of `<= $0` makes retention undefined, and the variant fails condition 3.

### 6.3 Flag clearance

**[Decision] These rules apply once, after all nine summaries exist:**

1. Keep the `4` unflagged `S2-02a` rows. They advance without review.
2. For each flagged parent row, clear the flag when at least one of its pre-registered variants is eligible.
3. Do not clear a flag from a variant of a different parent.
4. A flagged row with no eligible variant does not advance. It stays in the record as `HOLDS-FLAG`.
5. No fallback arm, no new cap level, and no new spread value after the read. A new idea needs a new dated pre-registration.
6. Rank nothing at this stage. Net order is a report order.

### 6.4 Advancement to Stage 5

**[Decision] The Stage 5 set is the union of:**

- The `4` unflagged `S2-02a` rows.
- Every flagged row with at least one eligible variant.
- Every eligible `lat` variant of a row in the union above.

**[Decision] Each advancing row carries one fixed setting.** When more than one variant is eligible, the row advances as the eligible variant with the highest Net. Record every other variant as context.

**[Decision] No headcount cap.** No track finalist is named here. The single frozen candidate is chosen before Stage 6 by the pre-registered freeze rule.

### 6.5 Outcomes

| Outcome | Reading | Next step |
| :--- | :--- | :--- |
| Flag cleared by `cap` | Tail breach tracks sizing | Stage 5 freezes the `$100` cap setting |
| Flag cleared by `tox` | Tail breach tracks the toxicity value | Stage 5 freezes the neighbouring spread |
| Flag cleared by `lat` only | Row needs the parent mechanism but tolerates delay | Stage 5 sets the latency bar from this arm |
| Flag `HOLDS-FLAG` | No arm explains the breach | Row stays out of Stage 5. Record the negative result |
| All `lat` variants fail | Edge does not survive `100 ms` | Stage 5 has no candidate. Revisit execution, not the gate |

**[Decision] A negative result is a result.** It is recorded and published. It is not a reason to rerun a block or to move the pool.

---

## 7. What this stage does not test

1. No new pool. All `903` windows were seen by an earlier stage.
2. No `$50` cap, no spread above `$0.05`, no bankroll above `$1000`.
3. No `250 ms` latency. That is Stage 5.
4. No Track A row. There is no canary candidate at this stage.
5. Fill realism is simulated. The `20.23%` zero-print trade-through share stays an open risk until Stage 7.

---

## 8. No changes after the read

**[Decision] These freeze once the first Stage 4 `summary.txt` exists:** the pool and its hash, the nine blocks, every sweep flag, `G1`–`G6`, the eligibility rule, the flag-clearance order, and the advancement rule.

**[Decision] Forbidden after the read:** editing a threshold, adding or removing a block or config, rerunning to look for a better verdict, tuning on the `903` windows, or advancing a `FAIL` row.

**[Decision] Mechanical failure is the only rerun reason.** A crash, a truncated log, or a window count other than `903` voids the block. Rerun the identical command into a new directory and record both runs.

**[Decision] A changed rule is a new pre-registration.** This document is then superseded by a new dated one. The old result stays published beside it.

---

## 9. Outputs and records

**[Plan] Per block:** `logs/sweeps/stage-4/<block-id>/summary.txt`, `sweep-run-record.json`, and one `.jsonl` per capture. These stay local and git-ignored.

**[Plan] Pre-run record:** [ledger/pre-run-record.md](ledger/pre-run-record.md) holds the commit, the binary hash, the pool hash, the plan hash, and the checklist result.

**[Plan] Results, once all blocks finish:**

1. Read the sheet: `py -3 scripts/stage4-report.py`.
2. Read the worst window and the integrity sum: `py -3 scripts/stage3-tailcheck.py --stage 4`.
3. Write the advancement table into `ledger/results.md`.
4. Update `PROJECT_STATE.md`, [../README.md](../README.md), and the roadmap.
5. Publish a result page under `dashboard/` in the Stage 3 style. It restates the record. It cannot change it.

---

## 10. Pre-run checklist

Run every item before block 1. Stop if any item fails.

1. `git status` is clean on the working branch.
2. No `poly-as.exe` is running: `Get-CimInstance Win32_Process -Filter "Name = 'poly-as.exe'"` returns nothing.
3. `target/release/poly-as.exe` exists and matches the current Rust source. Record its SHA-256.
4. The pool file has `903` non-blank lines and its `SHA-256` matches the header.
5. `sweep-params.ps1` parses, and `pwsh -NoProfile -File scripts/sweep-style.tests.ps1` passes.
6. `logs/sweeps/stage-4/` holds no block directory yet.
7. The nine commands are the ones in §5, each with `-G5ReportOnly`.

**[Decision] `run-stage4.ps1` checks items 2, 3, 4 and 6 itself.** It refuses to start when one fails.
