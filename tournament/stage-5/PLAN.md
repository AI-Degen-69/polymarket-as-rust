# Stage 5 — Candidate Freeze & Dual-Track `Twin 2`: Pre-Registration

- **Status:** `LOCKED` — written `2026-12-13`. Not run.
- **Pool:** the Stage 3 pool, `903` windows, [`../stage-3/inputs/pristine-903w.txt`](../stage-3/inputs/pristine-903w.txt), `SHA-256` `8E75D610CC93743DFC2A120A2C9266192CFC0BC2EE60F00AA5C3B0BB13DB0E1F`.
- **Candidates:** `11` Stage 4 rows, `7` unique settings. See §2.
- **Freeze state today:** `none`. `G5` reads above both caps on all `7` settings. See §3.3.
- **Binding rule:** §4 freezes at the first Stage 5 run record. A change to §4 is a new dated pre-registration.

> **[Record — `2026-12-13`] This plan closes the three items in [Stage 4 §8](../stage-4/ledger/results.md).** §3 records each decision, the number behind it, and what it changes. Every number in §2 and §3 comes from the nine Stage 4 summaries and the Stage 4 run logs. No new run.

> **Labels:** **[Decision]** a locked rule. **[Verified Fact]** checked against the Stage 4 record. **[Plan]** a step not yet performed.

> **Terms:** a **setting** is one full parameter tuple: bankroll, Kelly fraction `c`, entry probability `EP`, toxic spread and hard cap. A **candidate set** is the input to this stage. A **freeze** is the single setting that goes to Stage 6.

---

## 1. What this stage answers

**[Decision] Two questions, in this order.**

1. Is the settlement drag small enough that `Net` can be read as a trading return?
2. Does the candidate set keep `Net > $0` at a wire delay of `40`, `100` and `250 ms`?

**[Decision] This stage supplies no new evidence.** It replays the `903` windows that Stage 1–4 already own. It fixes one setting per row and freezes it for Stage 6. Only Stage 6 supplies fresh windows.

**[Decision] `250 ms` is an outage case.** It is measured and reported. It is not a deployment target.

---

## 2. Candidate set

**[Decision] Selection order.** Three filters, in this order, and nothing else:

1. Stage 4 `PLAN.md` §6.4 — the `14` rows that advance. That rule is applied as written in [Stage 4 results §5](../stage-4/ledger/results.md).
2. The new tail gate `G7` (§3.2). It removes `3` rows.
3. One setting per row: the eligible variant with the highest `Net` (Stage 4 `PLAN.md` §6.4). Duplicate rows collapse into one setting.

**[Verified Fact] No `lat` variant is eligible, so the latency arm adds no row.** All `19` configurations measured at `100 ms` are ineligible in Stage 4.

### 2.1 The seven settings

| Setting | Bankroll | `c` | `EP` | Toxic | Cap | Net `40 ms` | Worst window | Bound | `G5` drag/tail | Stage 4 rows |
| :--- | :--- | ---: | ---: | :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| `V1` | `$1000` | `0.25` | `0.7` | `off` | `$100` | `+$201.60` | `-$19.83` | `-$35.00` | `36%/62%` | `S2-02a` `#1/4` = `S4-01b-cap100` `#1/5` = `S4-01a-cap100` `#2/4` |
| `V2` | `$1000` | `0.25` | `0.7` | `$0.02` | `$100` | `+$257.83` | `-$19.83` | `-$35.00` | `33%/56%` | `S2-02a` `#2/4` = `S4-01b-cap100` `#2/5` |
| `V3` | `$1000` | `0.25` | `0.7` | `$0.03` | `$100` | `+$220.11` | `-$19.83` | `-$35.00` | `29%/59%` | `S2-02a` `#3/4` = `S4-01b-cap100` `#3/5` |
| `V4` | `$1000` | `0.25` | `0.7` | `$0.04` | `$100` | `+$215.23` | `-$19.83` | `-$35.00` | `28%/58%` | `S2-02a` `#4/4` = `S4-01b-cap100` `#4/5` |
| `V5` | `$1000` | `0.25` | `0.7` | `$0.05` | `$100` | `+$180.13` | `-$19.83` | `-$35.00` | `34%/62%` | `S4-01b-cap100` `#5/5` |
| `V6` | `$750` | `0.25` | `0.8` | `off` | `$100` | `+$88.13` | `-$19.72` | `-$26.25` | `61%/85%` | `S2-02b` `#3/6` = `S4-02b-cap100` `#3/6` |
| `V7` | `$750` | `0.30` | `0.8` | `off` | `$100` | `+$85.96` | `-$19.72` | `-$26.25` | `58%/85%` | `S2-02b` `#4/6` = `S4-02b-cap100` `#4/6` |

**[Verified Fact] All `7` settings hold the tail bound.** Every worst window is about `19%` of the cap, so every value sits inside its bound. The tail gate removes none of these seven.

**[Verified Fact] All `7` settings breach `G5`.** Drag runs `28–61%` against a `30%` cap, and tail runs `56–85%` against a `50%` cap. Only `V3` (`29%`) and `V4` (`28%`) clear the drag cap, and both clear it by `1–2` points while their tail fails by `8–9`. No setting clears both.

### 2.2 Rows that do not enter

| Row | Reason |
| :--- | :--- |
| `S2-01a` `#4/4` | Its only variants are `tox` at `+$363.67` / worst `-$51.90` and `+$238.46` / worst `-$46.69`. Both breach `-$35.00`. The flag clears under Stage 4 rules; the row holds no tail-clean setting. |
| `S2-02b` `#5/6` | Only variant `S4-02b-tox20000` `#3/4`, worst `-$51.90` against `-$35.00`. |
| `S2-02b` `#6/6` | Only variant `S4-02b-tox20000` `#4/4`, worst `-$59.73` against `-$35.00`. |
| `S2-01b` `#2/5` | `HOLDS-FLAG` in Stage 4. No variant is eligible. |

**[Verified Fact] The three excluded rows are the best `Net` rows in Stage 4.** `+$363.67` to `+$387.74`. They fail on the bound, by `$16.90` to `$24.73`. Stage 4 §8 already says a row with the best `Net` and a breached bound must not be read as a candidate. This plan applies that sentence.

---

## 3. The three decisions

### 3.1 The parent-retention ratio is gone

**[Decision] Eligibility no longer reads `Retention >= 50%` against a parent.**

- **What it was.** Stage 4 `PLAN.md` §6.2 condition 3: `Net(variant) / Net(parent) >= 50%`. A size cut passes it and a better mechanism can fail it.
- **Why it goes.** Stage 4 §7 measures the noise on that ratio: a `45%` reading has a `95%` interval of `-13%` to `103%`. The bar sits inside its own interval, so the verdict decides on noise. The cap keeps `54–68%` because it stakes less, not because it earns more.
- **What replaces it.** The lower bound of the `Net`'s day-clustered `95%` interval must be `> $0`, at `40 ms` and at `100 ms`. The UTC day is the independent unit, as the specification states. Method: `day_bootstrap_ci` from [`scripts/exp_window_verdict.py`](../../scripts/exp_window_verdict.py), `10,000` resamples, seed `20261129`.
- **What does not change.** `G3` keeps its own `50%` bar. `G3` compares late windows with early windows inside one run. It is not a ratio to a parent, and this decision does not touch it.
- **Numbers.** No Stage 4 number changes. `Parent Net` and `Net vs parent %` stay in the read sheet as context. Neither is read by any rule.

### 3.2 The worst-window bound is a gate (`G7`)

**[Decision] From Stage 5, a row must hold the worst-window bound.**

- **What it was.** Report-only at every stage since the `2026-12-11` amendment. Stage 4 printed `APPROVED` in the verdict column and a breached bound in the next column, in `9` of `41` rows. A reader cannot tell which column decides.
- **What it is now.** Gate `G7`. The bound is the value [`scripts/stage3-tailcheck.py`](../../scripts/stage3-tailcheck.py) prints for the row's track: `-$12.50` for Track A, `-3.5%` of the bankroll for Track B, `n/a` for both. No new arithmetic and no new threshold. One measured value moves from a report column to a gate.
- **Effect.** Stage 4 verdicts stay as published. The gate applies to this stage and later. It removes the `3` rows in §2.2.
- **Tooling.** `sweep-params.ps1` does not apply `G7` yet. This stage applies it in the freeze read (§4), not in the sweep. `stage3-tailcheck.py` accepts `--stage 3` and `--stage 4` only; for this stage it takes `--dir logs/sweeps/stage-5`. A later pre-registration can extend both tools.

### 3.3 The settlement drag is a gate, and it is tested first

**[Decision] `G5` is a gate again, with its existing caps: drag `<= 30%`, tail `<= 50%`.**

- **What it was.** Report-only since the Stage 2 amendment of `2026-12-10`. No threshold changes here; the switch changes from report to gate.
- **Why now.** `G5` fails on all `7` settings (§2.1). Stage 4 §7.1 puts the settlement loss at `-$193.94` against `+$451.77` of gross trade profit, `43%`. That is the largest single cost in the model, and no Stage 4 arm touches it.
- **The test.** A read of the per-window logs, not a replay. For each of the `7` settings it splits `Net` into positive merge gain, negative settlement, negative merge and fees, and reports drag, tail, the count of settlement windows, and the share of the settlement loss that lands on residual inventory below `5` shares, the exchange minimum order size. Fields: `positive_merge_gain_micro`, `settlement_pnl_delta_micro`, `merge_gain_micro`, `residual_stranded_shares_micro`, `flatten_attempts`, `flattens_executed`.
- **Prior evidence.** The `241`-window audit [mandatory-flatten-root-cause-investigation.md](../../docs/mandatory-flatten-root-cause-investigation.md) reads `36` of `40` settlement windows as dust (`|q| < 5` shares, `38%` of the settlement dollars) and `4` of `40` as pre-expiry book collapse (`62%`), with `0` flattens executed. Both causes are execution mechanisms, not parameter values.
- **Decision rule.** If no setting clears `G5`, this stage freezes nothing, and the next work is the settlement mechanism: the dust trap and the pre-expiry book collapse. That is Stage 4 §8 item 3. A negative result is a result. It is recorded and is not a reason to rerun a block or move a threshold.

---

## 4. Freeze rule

**[Decision] A setting freezes for Stage 6 only when all five hold.**

| # | Condition | Source |
| :--- | :--- | :--- |
| `F1` | The `0%` verdict reads `APPROVED` (`G1`–`G4`, `G6`). | `summary.txt` |
| `F2` | The worst window is inside the bound at `40 ms` and at `100 ms` (`G7`). | `stage3-tailcheck.py --dir logs/sweeps/stage-5` |
| `F3` | Window integrity passes at each latency: every pool window complete, log sum equals row `Net`. | `stage3-tailcheck.py --dir logs/sweeps/stage-5` |
| `F4` | The day-clustered `95%` lower bound of `Net` is `> $0` at `40 ms` and at `100 ms`. | §3.1 method |
| `F5` | Drag `<= 30%` and tail `<= 50%` at `40 ms` (`G5`). | `summary.txt`, §3.3 test |

**[Decision] No headcount cap and no ranking.** Every setting that passes all five freezes. If more than one freezes, each is frozen with its own tuple. The single Stage 6 candidate is chosen later by the Stage 6 rule, not here.

**[Decision] A failed condition removes the setting.** It is recorded with the first condition it fails. A `FAIL` row never advances.

---

## 5. Run order

**[Decision] Three steps, in this order. Step 2 waits for step 1.**

1. **Settlement read — no replay.** Read the `7` settings from the existing logs. Report drag, tail, dust share and flatten counts. Result: today all `7` fail `F5`.
2. **Latency replay — only for a setting that clears `F5`.** `903` windows at `40`, `100` and `250 ms`, one block per setting and latency, one block at a time. Fixed flags: `-InputList tournament/stage-3/inputs/pristine-903w.txt`, `-QueueDecay conservative`, `-G5ReportOnly` is **not** used, `-Workers 12`, `-SkipBuild -BinPath target/release/poly-as.exe`, `-OutputDir logs/sweeps/stage-5/<setting>-lat<ms>`.
   ```powershell
   pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-3/inputs/pristine-903w.txt `
     -Bankrolls large -KellyFractions 0.25 -MaxEntryProbs 0.7 -KellyHardCap 100 `
     -ToxicEntrySpreads off -AdmitCancelOrders false -LatencyMs 100 `
     -QueueDecay conservative -Workers 12 -SkipBuild `
     -BinPath target/release/poly-as.exe -OutputDir logs/sweeps/stage-5/V1-lat100
   ```
3. **Freeze read.** Apply `F1`–`F5` from the summaries, the tail check and the interval method. Write the freeze table into `ledger/results.md`.

**[Decision] `G5` is the stop.** A setting that fails `F5` consumes no latency block. The reason is cost: `21` latency blocks are about `2.3 h`, and none of them can change a `G5` result measured on the same windows.

---

## 6. What this stage does not test

1. **No new pool.** The `75` windows of `2026-12-09` and `2026-12-10` stay sealed for Stage 6. They are not in this replay.
2. **No new cap or spread.** No `$50` cap, no spread above `$0.05`, no bankroll above `$1000`.
3. **No fill realism.** The `20.23%` zero-print trade-through share stays an open risk until Stage 7.
4. **No settlement fix.** This stage measures the drag. It does not change the execution path. A measured fix needs its own dated pre-registration.
5. **No claim of profitability.** A freeze is a fixed setting for one clean test, not a return estimate.

---

## 7. Records

- **Pool and receipt:** [`ledger/pre-run-record.md`](ledger/pre-run-record.md), when the first block starts.
- **Results:** [`ledger/results.md`](ledger/results.md), after step 3.
- **Read sheet:** `scripts/stage5-freeze.py` **[Plan]** — one row per setting with `F1`–`F5` and the first failed condition.
- **Stage 4 link:** the three decisions are recorded on the Stage 4 side as amendment `A4` in [Stage 4 results §9](../stage-4/ledger/results.md).
