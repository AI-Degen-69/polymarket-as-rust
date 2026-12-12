# Stage 5 — Candidate Freeze and Dual-Track `Twin 2` Latency: Pre-Registration

- **Status:** `LOCKED` — written `2026-12-12`, before any Stage 5 replay. Not run.
- **Pool:** the Stage 3 pool, `903` windows, [../stage-3/inputs/pristine-903w.txt](../stage-3/inputs/pristine-903w.txt), `SHA-256` `8E75D610CC93743DFC2A120A2C9266192CFC0BC2EE60F00AA5C3B0BB13DB0E1F`.
- **Frozen set:** the `14` Stage 4 advancing rows. They reduce to `9` unique configurations.
- **Runs:** `6` blocks, `27` configuration rows, at `40 / 100 / 250 ms` wire delay.
- **Binding rule:** no threshold, pool, block or freeze rule changes after the read. See §8.

> **Labels:** **[Decision]** a locked rule. **[Verified Fact]** checked against the repository or the Stage 4 record. **[Plan]** an execution step not yet performed.

> **Terms:** a **configuration** is one complete parameter set. A **cell** is one configuration at one wire delay. **Retention** is `Net(cell) / Net(same configuration at 40 ms)` over the same `903` windows.

---

## 1. What this stage answers

**[Decision] One question.** Does one configuration of the Stage 4 advancing set keep a positive Net and at least half of its `40 ms` Net at a `100 ms` wire delay, across the same `903` windows?

**[Verified Fact] Stage 4 supplies the answer's context.** All `19` Stage 4 latency cells read ineligible at `100 ms`. Kelly sizing kept `-11%` to `26%` of its Net. Two flat rows kept `43%` and `65%`, and both failed `G4` on drawdown. No Stage 4 row is a candidate on its own record ([../stage-4/ledger/results.md](../stage-4/ledger/results.md) §8).

**[Decision] Stage 5 declares one of two outcomes:**

1. `FREEZE` — one configuration passes every gate in §5. It becomes the single Track B candidate for Stage 6.
2. `NO-FREEZE` — no configuration passes. Stage 6 stays blocked. The negative result is published.

**[Decision] Track A freezes nothing.** No Track A row exists. Both canary rows fail `G4` (MaxDD `33%`, `38%`). A canary candidate needs its own dated pre-registration before Stage 8a.

---

## 2. Deviations from the roadmap, stated before the run

**[Decision] The pool is `903w`, not `988w`.** The roadmap names `988` windows. `85` of them are the `2026-12-09` to `2026-12-11` captures. Stage 4 PLAN §3 reserves those windows for Stage 6, and [stage-6/README.md](../stage-6/README.md) requires `>= 300` windows recorded after the freeze. Replaying them now spends the only fresh out-of-sample pool. Stage 5 adds no new evidence, so it uses the `903w` pool that Stages 3 and 4 already read.

**[Decision] The freeze rule is absolute, not a rank.** Stage 4 §8 lists three needed corrections. Stage 5 applies the first one: `Net > $0`, a positive retention, and a paired interval that excludes zero replace a bare `50%` cut. The `50%` bar stays as a second condition, so this change only adds a test. It removes none.

**[Decision] No gate is relaxed.** `G1`–`G6` keep the amended `2026-12-10` reading, `G5` is report-only, and the worst-window bound stays report-only.

---

## 3. Frozen set

**[Verified Fact]** Stage 4 PLAN §6.4 defines the advancing set. The `14` rows become `9` unique configurations because three rows are the same setting (`S2-02a #1/4`, `S2-01a #2/4`, `S2-01b #1/5`), and `S2-01a #4/4` is the same setting as `S2-02b #5/6`.

| Cell id | Bankroll | Kelly `c` | Entry prob | Toxic spread | Kelly cap | Stage 3 parents | Stage 4 net `0%` |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | ---: |
| `C1` | `large` | `0.25` | `0.7` | `off` | `$100` | `S2-02a #1/4`, `S2-01a #2/4`, `S2-01b #1/5` | `+$201.60` |
| `C2` | `large` | `0.25` | `0.7` | `$0.02` | `$100` | `S2-02a #2/4` | `+$257.83` |
| `C3` | `large` | `0.25` | `0.7` | `$0.03` | `$100` | `S2-02a #3/4`, `S2-01b #3/5` | `+$220.11` |
| `C4` | `large` | `0.25` | `0.7` | `$0.04` | `$100` | `S2-02a #4/4`, `S2-01b #4/5` | `+$215.23` |
| `C5` | `large` | `0.25` | `0.7` | `$0.05` | `$100` | `S2-01b #5/5` | `+$180.13` |
| `C6` | `$1000` | `0.25` | `0.8` | `$0.02` | `$300` | `S2-01a #4/4`, `S2-02b #5/6` | `+$363.67` |
| `C7` | `$750` | `0.25` | `0.8` | `$0.02` | `$300` | `S2-02b #3/6` | `+$243.33` |
| `C8` | `$750` | `0.30` | `0.8` | `$0.02` | `$300` | `S2-02b #4/6` | `+$303.75` |
| `C9` | `$1000` | `0.30` | `0.8` | `$0.02` | `$300` | `S2-02b #6/6` | `+$387.74` |

**[Verified Fact]** `C6` and `C9` carry the two largest Stage 4 Nets. Both also breach the report-only worst-window bound (`-$51.90`, `-$59.73`). Stage 5 reports the tail. It does not gate on it.

---

## 4. Blocks and exact commands

**[Decision] Fixed flags on every command:**

- `-InputList tournament/stage-3/inputs/pristine-903w.txt`
- `-QueueDecay conservative`
- `-G5ReportOnly`
- `-Workers 12`
- `-SkipBuild -BinPath <absolute path to target/release/poly-as.exe>`
- `-OutputDir logs/sweeps/stage-5/<block-id>`
- No `-DeferOrderGates`

**[Decision] Run one block at a time.** Two sweeps in one worktree disturb timing.

```powershell
# B1 — the five cap-$100 rows at EP 0.7 (C1–C5)
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -Bankrolls large -KellyFractions 0.25 -MaxEntryProbs 0.7 `
  -ToxicEntrySpreads off,20000,30000,40000,50000 -AdmitCancelOrders false -KellyHardCap 100 `
  -LatencyMs 40 -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath <abs>/target/release/poly-as.exe -OutputDir logs/sweeps/stage-5/S5-B1-lat40

# Repeat the B1 command at -LatencyMs 100 and 250 into S5-B1-lat100 and S5-B1-lat250.

# B2 — the four scale rows at EP 0.8, toxic $0.02, cap $300 (C6–C9)
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
  -Bankrolls 750,1000 -KellyFractions 0.25,0.30 -ToxicEntrySpreads 20000 `
  -LatencyMs 40 -QueueDecay conservative -G5ReportOnly -Workers 12 -SkipBuild `
  -BinPath <abs>/target/release/poly-as.exe -OutputDir logs/sweeps/stage-5/S5-B2-lat40

# Repeat the B2 command at -LatencyMs 100 and 250 into S5-B2-lat100 and S5-B2-lat250.
```

**[Decision] The launcher is the supported path.** `pwsh -NoProfile -File scripts/run-stage5.ps1` runs the six blocks in order and checks §7 before block 1.

| Block | Cells | Configs | Delay |
| :--- | :--- | ---: | ---: |
| `S5-B1-lat40` / `S5-B1-lat100` / `S5-B1-lat250` | `C1`–`C5` | `5` each | `40 / 100 / 250 ms` |
| `S5-B2-lat40` / `S5-B2-lat100` / `S5-B2-lat250` | `C6`–`C9` | `4` each | `40 / 100 / 250 ms` |
| **Total** | `9` cells | **`27` rows** | |

**[Verified Fact] Duration estimate.** Stage 4 averaged about `390 s` per configuration on `903w`. `27` rows give about `10,500 s`, or `2.9 h`. This is an estimate.

---

## 5. Gates and freeze rule

### 5.1 Gate set

| Step | Rule |
| :--- | :--- |
| `F0` | Window integrity: `903` complete windows, and the summed `net_pnl_micro` matches the summary Net in every row |
| `F1` | At `40 ms`: the `0%` verdict reads `APPROVED`, and Net `> $0` |
| `F2` | At `100 ms`: Net `> $0` |
| `F3` | At `100 ms`: retention `>= 50%` of the same cell at `40 ms` |
| `F4` | At `100 ms`: the paired `95%` interval of `Net(100) - Net(40)` excludes zero |
| `F5` | At `100 ms`: Max drawdown `<= 25%` of peak equity |
| `F6` | At `100 ms`: count of profitable neighbours `>= 60%` |

**[Decision] `F4` is computed per window.** The interval is `sum(d) ± t·sd(d)·√n` over the `903` windows, with `d = net_pnl(100) - net_pnl(40)` for the same capture and the same row. `t` uses `902` degrees of freedom.

### 5.2 Freeze rule

**[Decision] A cell is freeze-eligible when `F0`–`F6` all pass.**

**[Decision] The frozen candidate is the eligible cell with the highest `100 ms` Net.** A tie goes to the higher `250 ms` Net. Exactly one candidate freezes.

**[Decision] `250 ms` is measured and reported, not gated.** The roadmap gates `100 ms`. A frozen candidate whose `250 ms` Net is `<= $0` or keeps `< 50%` carries the label `LATENCY-250`. Stage 7 must read that label before live paper.

**[Decision] `NO-FREEZE` is a valid result.** If no cell passes, no candidate freezes. Stage 6 stays blocked, and the next step is execution work, not another gate change.

**[Decision] The discrete counts stay in the record.** A single cell at a single delay is one measurement. It is not four independent wins when four families clear the same rule.

### 5.3 Settlement and fee disclosure

**[Verified Fact]** Stage 4 read settlement as `-$193.94` against `+$451.77` of gross trade profit at cap `$100`, toxic `$0.02`, `40 ms`. Fees were about `$0.01`.

**[Decision]** Stage 5 reports the settlement component and the fee total for the frozen cell at every delay. This is a read from the logs. It does not change a gate.

---

## 6. What this stage does not test

1. No new pool. All `903` windows were read by Stage 3 and Stage 4.
2. No fill realism. The `20.23%` zero-print trade-through share stays open until Stage 7.
3. No Track A candidate, no `$25` canary grid, and no bankroll above `$1000`.
4. No parameter outside the Stage 4 advancing set.
5. No forward profitability claim. Only Stage 6 supplies fresh evidence.

---

## 7. Pre-run checklist

Run every item before block 1. Stop if any item fails.

1. `git status` is clean on the working branch.
2. No `poly-as.exe` is running: `Get-CimInstance Win32_Process -Filter "Name = 'poly-as.exe'"` returns nothing. An active capture is protected by [AGENTS.md](../../AGENTS.md) §9 and must finish first.
3. `target/release/poly-as.exe` exists and its `SHA-256` equals `72135CC8D585C501A5116EA6E3D3E99CB6878831909842709F4B1E240B24590A`, the Stage 4 binary.
4. The pool file holds `903` rows and its `SHA-256` matches the header.
5. `sweep-params.ps1` parses, and `pwsh -NoProfile -File scripts/sweep-style.tests.ps1` passes.
6. `logs/sweeps/stage-5/` holds no block directory yet.
7. Each block reports `Captures: 903`.

**[Decision] `run-stage5.ps1` checks items 2, 3, 4 and 6 itself.** It refuses to start when one fails.

---

## 8. No changes after the read

**[Decision] These freeze once the first Stage 5 `summary.txt` exists:** the pool and its hash, the six blocks, every sweep flag, `F0`–`F6`, the freeze rule, and the latency levels.

**[Decision] Forbidden after the read:** editing a threshold, adding or removing a block or cell, rerunning to look for a better verdict, or freezing a `FAIL` cell.

**[Decision] Mechanical failure is the only rerun reason.** A crash, a truncated log, or a window count other than `903` voids the block. Rerun the identical command into a new directory and record both runs.

**[Decision] A changed rule is a new pre-registration.** This document is then superseded by a new dated one. The old result stays published beside it.

---

## 9. Outputs and records

**[Plan] Per block:** `logs/sweeps/stage-5/<block-id>/summary.txt`, `sweep-run-record.json`, and one `.jsonl` per capture. These stay local and git-ignored.

**[Plan] Pre-run record:** [ledger/pre-run-record.md](ledger/pre-run-record.md) holds the commit, the binary hash, the pool hash, the plan hash, and the checklist result.

**[Plan] Results, once all blocks finish:**

1. Read sheet: `py -3 scripts/stage5-report.py`.
2. Window integrity and worst window: the same script reads every log.
3. Write the freeze decision into `ledger/results.md`.
4. Update `PROJECT_STATE.md`, [../README.md](../README.md), and [../general/roadmap.md](../general/roadmap.md).
5. Publish `dashboard/stage-5-dashboard.html` in the Stage 3 style. It restates the record.

---

## 10. Authorization and execution record

**[Decision]** The owner directed this run on `2026-12-12`. No financial exposure changes. The run is replay-only on recorded data.
