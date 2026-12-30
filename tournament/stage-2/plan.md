# Stage 2 Holdback Validation Plan, Promoted Roster, and Stages 0–8 Roadmap

> **Epistemic labels:** **[Verified Fact]** checked against repository state, Rust code, and measured manifests; **[Decision]** binding operational rule; **[Plan]** locked Stage 2 execution specification; **[Draft]** broad Stages 3–8 blueprint subject to refinement after Stage 2–3 results.
>
> **Terminology:** Qualified ordinal terms follow [GLOSSARY.md](../../GLOSSARY.md): `survival gate G1–G6`, `verification filter 4`, `protocol stage 2`, `risk tier 1`, and `live-readiness tier 2`.
>
> **References:** [PROJECT_STATE.md](../../PROJECT_STATE.md) · [stage1-unseen-553w.txt](inputs/stage1-unseen-553w.txt) · [Stage 1 Split A Dashboard](../stage-1/dashboard/stage-1-dashboard.html) · [sweep-param-reference.md](../../docs/operations/sweep-param-reference.md) · [sweep-params.ps1](../../scripts/sweep-params.ps1) · [kelly.rs](../../crates/risk-lifecycle/src/kelly.rs) · [exec_cmd.rs](../../crates/cli/src/exec_cmd.rs)

---

## 1. Stage 2 Holdback Pool & Zero-Overlap Proof

### 1.1 Exact Pristine Pool Breakdown (`903 = 350 + 553`)

**[Verified Fact]** `data/pristine/` holds `903` gate-verified 300-second windows across `11` UTC dates (`2026-11-28` through `2026-12-08`). Across all `43` Stage 1 sweeps (`S1-01..S1-43`, `425` configuration rows), Stage 1 replayed `7` distinct capture sets (`285w`, `295w`, and five `300w` sets as new `Dec 07–08` captures entered `data/pristine/`). Their union is `350` unique windows across `5` UTC dates.

The exact complement listed in [stage1-unseen-553w.txt](inputs/stage1-unseen-553w.txt) contains `553` windows strictly sorted chronologically across `7` UTC dates:

| UTC Date | Total Pristine | Stage 1 Union | Stage 2 Unseen | Notes |
| :--- | ---: | ---: | ---: | :--- |
| `2026-11-28` | `117` | `0` | `117` | Closed `fwd-20261128-cand_b_v1` origin |
| `2026-11-29` | `70` | `0` | `70` | Closed `fwd-20261128-cand_b_v1` origin |
| `2026-11-30` | `90` | `0` | `90` | Closed `fwd-20261128-cand_b_v1` origin |
| `2026-12-01` | `147` | `0` | `147` | Closed `fwd-20261128-cand_b_v1` origin (adverse stress cluster) |
| `2026-12-02` | `89` | `0` | `89` | Closed `fwd-20261128-cand_b_v1` origin (adverse stress cluster) |
| `2026-12-03` | `69` | `69` | `0` | Consumed in Stage 1 |
| `2026-12-04` | `30` | `30` | `0` | Consumed in Stage 1 |
| `2026-12-05` | `53` | `53` | `0` | Consumed in Stage 1 |
| `2026-12-06` | `104` | `104` | `0` | Consumed in Stage 1 |
| `2026-12-07` | `110` | `94` | `16` | `94w` Stage 1; `16w` Stage 2 unseen |
| `2026-12-08` | `24` | `0` | `24` | Unseen in Stage 1 |
| **Total** | **`903`** | **`350`** | **`553`** | **`0` overlap (`ExactComplement = True`)** |

**Stage 2 origin composition (`553w`):** `513` windows from `forward-campaign-fwd-20261128-cand_b_v1` (closed; per `PROJECT_STATE.md` §5, abandoned campaigns do not consume clean windows as long as no Stage 2 arm inherits a parameter tuned on them), `39` from `live-record-raw`, and `1` from `track1-dec07-oos`.

**Researcher Regime-Awareness Caveat:** Although mechanical overlap with Stage 1 is `0%`, `513 / 553` (`92.8%`) of Stage 2 windows (`Nov 28–Dec 02`) were previously inspected in closed campaigns (`fwd-20261128-cand_b_v1`, `654w` ablations, `769w` sweeps). True virgin out-of-sample evidence exists only in **Stage 6** on freshly captured post-freeze recordings.

### 1.2 Why `-AllCaptures -SampleSplit holdback` Was Removed

**[Verified Fact]** Inspection of `Select-SampledCaptures` in [sweep-params.ps1](../../scripts/sweep-params.ps1) showed why `-SampleSplit holdback` broke after PR #200:

1. `-AllCaptures` loads every finalized `*_Nw.jsonl` file in `data/pristine/` (`903` files across `11` UTC dates after PR #200 removed the forward-campaign origin filter).
2. The old `holdback` branch computed the complement of `primary` inside that `903`-file pool (`603` files), **not** the complement of Stage 1's `350`-window union.
3. Measured directly against all `43` Stage 1 `sweep-manifest.json` files:
   - `Select-SampledCaptures(903, 300, 42, stratified, primary)` selected `300` files (`117` in Stage 1 union + `183` in `553w` unseen).
   - The old `holdback` branch selected `603` files, of which **`233` (`38.64%`) overlapped the `350`-window Stage 1 union** (only `370` were unseen).

**[Decision]** `-SampleSplit holdback` has been **removed** from [sweep-params.ps1](../../scripts/sweep-params.ps1) (it now fails closed with an explicit error). For Stage 2, **"holdback"** means the exact `553`-window complement listed in [stage1-unseen-553w.txt](inputs/stage1-unseen-553w.txt), passed via **`-InputList tournament/stage-2/inputs/stage1-unseen-553w.txt`**.

### 1.3 Reproducible Zero-Overlap Verification Output

Measured directly against `data/pristine/` (`903w`) and all `43` Stage 1 `sweep-manifest.json` files (`7` distinct sets):
`Manifests=43 Pristine=903 Stage1Union=350 Stage2Pool=553 Missing=0 Overlap=0 ExactComplement=True Holdback603Overlap=233`

### 1.4 Why the `553w` Pool Is Not Sub-Split with Stage 6

**[Decision]** All `553` windows are allocated to Stage 2:
- A day-disjoint split cannot give both Stage 2 and Stage 6 `>= 300` windows (`2026-11-28..30` = `277w`, `2026-12-01..08` = `276w`).
- A within-day stratified split breaks UTC-day cluster independence.
- Running all `553` windows clears `verification filter 4` (`553 >= 400`) on its own across `7` UTC dates.
- **Stage 6 (Pre-Registered Clean OOS)** will therefore require `>= 300` virgin pristine windows across `>= 3` UTC dates. A virgin window has not been seen, replayed, or used for selection by any configuration, stage, or sweep, regardless of capture date relative to the Stage 5 freeze (amended `2026-12-13`: virginity replaces the capture-after-freeze condition).

---

## 2. Stage 2 Execution Properties, Risk Mechanics & Evaluation Contract

### 2.1 Execution Setup (`-InputList` Eliminates Both Overlap and Win32 CLI Limits)

**[Plan]** Run all Stage 2 blocks via `-InputList tournament/stage-2/inputs/stage1-unseen-553w.txt` after confirming zero active `poly-as.exe` processes (`Get-CimInstance Win32_Process -Filter "Name = 'poly-as.exe'"`). `Resolve-InputListCaptures` in [sweep-params.ps1](../../scripts/sweep-params.ps1) reads `tournament/stage-2/inputs/stage1-unseen-553w.txt` in memory, verifies all `553` files exist in `data/pristine/` with zero duplicates, sorts them chronologically, bypasses the `32,767`-char Win32 `CreateProcessW` limit, and tags `stage_hint = "stage2-holdback"` in `sweep-run-record.json`.

**Mandatory Stage 2 Flags:**
- `pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt ...`
- `-QueueDecay conservative` — mandatory for promotion (`40ms` wire delay, `0%` maker rebate floor).
- **Omit `-DeferOrderGates`** — passing `-DeferOrderGates` masks `IS`, `OOS`, `Retain`, and `MaxDD` as `"deferred"` in `summary.txt` (`scripts/sweep-params.ps1` lines `3540–3543`). Omitting it on `553w` (`>= 400w` `verification filter 4` floor) computes live `G1–G6`, `IS/OOS` (`387w / 166w`), `Retain%`, and `MaxDD%`.
- `-Workers 12` (or `8`) and `-SkipBuild` once the release binary is built from `main`.
- `-OutputDir logs/sweeps/stage2/<block-id>` — isolates Stage 2 outputs cleanly from Stage 1 and Stage 3.

### 2.2 Critical Risk & Simulation Mechanics Verified in Code

1. **Kelly Warmup-vs-Active Regime ([kelly.rs](../../crates/risk-lifecycle/src/kelly.rs)):**
   - `KellyConfig` requires `min_sample_windows = 100` *filled* windows before empirical Kelly activates. During `Warmup`, `warmup_f_eff = 0.50`, capping `V_max` at `c * 0.50 * Bankroll` (`$125` on `$1000`). Once `Active` triggers, `V_max` jumps up to `hard_cap_micro = $300`.
   - Measured Stage 1 JSONL audit: `S1-42` champions (`Kelly L c=0.25 EP=0.7`) spent `246–252 / 300w` in `Warmup` (`$125`) and only `48–54w` in `Active` (`$300`). Top 5 windows supplied `69%` of Net0 (`BestW = +$84.88`), though `99.8%–100.0%` of top-5 gains came from genuine pair merges (`ExTop5 = +$61.70..+$77.16`, `DayCI95_Lo = +$0.28..+$0.43`). Conversely, `Kelly EP=0.8` (`S1-41 #13`, `S1-33 #14`) had **negative `ExTop5` (`-$2.97`, `-$8.15`)** and **negative `DayCI95_Lo` (`-$0.205`, `-$0.290`)**.
   - On Stage 2 (`553w`), depending on the empirical `f_eff*`, bankroll, and capture fill frequency, Kelly could cross into `Active` (for example around window `~250` if Stage 1 fill rates hold) and scale up as high as `hard_cap_micro = $300` right before `Dec 01–02`'s adverse-trend cluster (`6x` `DEFAULTS`'s notional at cap). `S2-02a` (`-KellyHardCap 100`, promoted from `S1-43` where all `4` configs earned `+$112.63..+$146.20` with `6%/19%..10%/26%` drag/tail and `MaxDD $15.80`) explicitly tests whether the edge holds on `553w` when active sizing is capped at `$100`.
2. **Two Parallel Promotion Tracks (Resolving `Canary <= $25` vs `Kelly $1000`):**
   - `exec_cmd.rs` line `126` rejects `--canary-max-usd > 25` on the CLI latch while live dispatch is disabled (`exec_cmd.rs` does not enforce runtime order or position exposure limits yet — real exposure limits must be implemented before lifting the latch in Stage 8a). At a `$25` bankroll (`V_max = $3.125` during warmup), `price_adjusted_base_shares` (`kelly.rs:365–380`) blocks entries above `$0.62` (`< 5sh` minimum order) and caps `<= $0.62` quotes at `5–6sh`, and Stage 1 (`S1-31`) already showed `$50–$100` bankrolls degrade to `+$0.012–$0.055/w`, excluding Kelly from Track A.
   - **Track A (Canary-Compatible Non-Kelly, `VMax <= $25–$50`):** Eligible for **Stage 8a Canary Live (`<= $25`)** to prove real-money order execution, fills, and signed relayer merges. (`S2-04a` `VMax=$25, BaseSize=10sh` is promoted to Tier A as the Track A Canary Hero.)
   - **Track B (Scaled Capital Kelly, `Bankroll $250–$1000`):** Eligible for **Stage 8b Scale-Up (`Bankroll >= $500`)** only *after* Stage 8a proves live plumbing, formerly governed by a **bankroll-relative tail gate** (`WorstWin >= -3.5%` of bankroll, e.g. `-$35` on `$1000`) instead of the fixed `-$12.50` cap (both bounds superseded 2026-12-11, report-only; see §2.3 amendment).
3. **`MaxDD%` Denominator Asymmetry & Single-Config `G6 = N/A`:**
   - `sweep-params.ps1` lines `941–970` divide `MaxDD$` by `Bankroll` (`$500–$1000`) for Kelly vs `VMax` (`$25–$100`) for Non-Kelly. Evaluate both `MaxDD$` and `ROMAD` (`Net0 / MaxDD$`) alongside `MaxDD%`.
   - 1-config invocations (`S2-02c`, `S2-03b3`, `S2-04b`, `S2-04e`, `S2-05b`, `S2-05d`) emit `G6 = N/A` (`Verdict = N/A`) by design and are scored on the unified cross-block Stage 2 scorecard against `S2-01a`'s `DEFAULTS` control.

### 2.3 Expanded Stage 2 Scorecard & Zero-Tuning Contract

**[Decision]** Stage 2 is **evaluation-only on frozen Stage 1 configurations** (`49` promoted Stage 1 runs, `100%` Stage 1 survivors). Do **not** tune parameters on `553w`.

**Mandatory Metrics Computed from `window_end` JSONL Logs:**
1. `Net0`, `Net0/w`, `Δ/w vs 553w DEFAULTS`, `ROI%`, `G5 Drag/Tail` (reported against `30%` / `50%`, not gated — see §3.3), `MaxDD$`, `MaxDD%`, `ROMAD`.
2. **Concentration & Tail:** `ExTop5` (Net0 excluding top 5 windows), `Top5Merge%` (pair-merge share of top-5 gains), `WorstWin`, `StrandedW` (windows with `residual_stranded_shares_micro > 0`), and `Settle Loss`.
3. **Kelly Regime Split:** Separate Net0, WorstWin, and window counts for `Warmup` vs `Active` (`kelly_regime`).
4. **Fill Realism:** `fill_ratio` and `posted_shares / filled_shares` (guarding against `paper-fill-print-test.md`'s `20.23%` observed zero-print trade-through fill share).
5. **Temporal & Regime Consistency:** **Window-weighted cluster-robust `DayCI95`** across the `7` uneven UTC days (`117, 70, 90, 147, 89, 16, 24`) plus 3 sub-cohort totals: `Nov 28–30` (`277w` calm), `Dec 01–02` (`236w` adverse stress), and `Dec 07–08` (`40w` recent).

**Multiple-Testing Discipline (Pre-Registered Promotion Rules):**
- **No Headcount Cap (Gate-Only Promotion):** **Every** Stage 2 configuration that clears its locked Tier A or Tier B gates below advances to Stage 3 (`903w`) — there is no arbitrary `2–5` finalist quota. If `10` configurations clear the gates, all `10` advance so no valid candidate is left behind before full chronological confirmation.
- **[Amendment — 2026-12-11, operator directive, retroactive] Tail bound removed as a promotion condition:** Tier A condition 4 below is superseded at every stage. `WorstWin` (Track A `-$12.50`, Track B `-3.5%` of starting bankroll) is report-only and flags a Stage 4 mechanism review. No configuration is blocked at any stage because of one bad window. The §4 Stage 6 row is amended the same way. Historical Stage 2 counts are unchanged: Stage 3 replayed the full parent blocks, so every affected configuration already carries 903-window logs and is restored by the Stage 3 amendment.
- **Tier A (`21` confirmatory runs) advances to Stage 3 if it meets all 5 conditions:**
  1. `Net0/w` beats `553w` `DEFAULTS` by `>= +$0.03/w` (or cuts `Drag`/`Tail` by `>= 5pp` with `Δ/w >= $0.00/w`).
  2. `ExTop5 > $0.00`.
  3. `G5` is a report measure for Stage 2 (`Drag <= 30%`, `Tail <= 50%` stay visible in every row; `-G5ReportOnly`, §3.3). It does not block a verdict.
  4. `WorstWin` clears track bound (`>= -$12.50` Track A / `>= -3.5%` bankroll Track B).
  5. Positive `Net0` on `>= 4 / 7` UTC days (with combined `Dec 01–02` `>= $0` or `>= 1` of those two stress days positive).
- **The runner's survival gates also decide the verdict:** `G1` in-sample `Net > $0`, `G2` out-of-sample `Net > $0` on the seeded random median, `G3` retention `>= 50%` on the chronological tail per window, `G4` drawdown `<= 25%` of peak equity (read only when `G1` passes), `G5` reported, `G6` neighbors `>= 60%`. See §3.3.
- **Tier B (`28` secondary/uncertain runs) advances to Stage 3 ONLY if it clears ALL Tier A conditions AND meets EITHER:**
  - **(a) Plateau beat:** exceeds the best same-track Tier A finalist on both `Net0/w` (`>= +$0.03/w`) and `ROMAD` (`>= +1.0`), with at least one adjacent swept neighbor (`±1` step) also clearing all Tier A conditions; **OR**
  - **(b) Higher consistency bar:** positive on `>= 5 / 7` UTC days, window-weighted `DayCI95_Lo > $0.00/w`, and `ExTop5 >= 50%` of `Net0`. `G5` readings are reported and may rank candidates, but they do not gate Tier B (§3.3).

---

## 3. Promoted Stage 1 Configs & Exact Stage 2 Sweep Blocks (`49` Runs / `47` Unique Configs)

### Priority Tier A — Confirmatory Primary Hypotheses (`21` runs, ~`50 min` at `-Workers 12`)

#### Block `S2-01a-anchor-and-kelly-prob` (`4` configs)
```powershell
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -Bankrolls off,large -KellyFractions 0.25 -MaxEntryProbs 0.7,0.8 `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-01a-anchor-and-kelly-prob
```
- `off, EP=0.8` (`DEFAULTS` Control): `Net0 +$62.21`, `WorstW -$6.07`, `ExTop5 +$30.74`, `DayCI95_Lo +$0.0797`, `5/5` days.
- `off, EP=0.7` (`S1-41 #1/16`): `Net0 +$65.18`, `WorstW -$6.07`, `ExTop5 +$33.42`, `DayCI95_Lo +$0.0848`, `ROMAD 10.73`.
- `large ($1000), c=0.25, EP=0.8` (`S1-41 #13/16`): `Net0 +$208.15`, `WorstW -$26.68`, `ExTop5 -$2.97`, `DayCI95_Lo -$0.2046`, `ROMAD 5.36`.
- `large ($1000), c=0.25, EP=0.7` (`S1-42 #1/9`): `Net0 +$216.13`, `WorstW -$23.54`, `ExTop5 +$50.85`, `DayCI95_Lo +$0.1949`, `ROMAD 9.18`.

#### Block `S2-01b-kelly-ep07-toxic-plateau` (`5` configs)
```powershell
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -Bankrolls large -KellyFractions 0.25 -MaxEntryProbs 0.7 `
  -ToxicEntrySpreads off,20000,30000,40000,50000 -AdmitCancelOrders false `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-01b-kelly-ep07-toxic-plateau
```
- Tests `S1-42` champion plateau (`off` parity + `$0.02 / $0.03 / $0.04 / $0.05`): `Net0 +$190.96..+$247.30`, `ROI +10.68%..+13.47%`, `9%/19%..11%/23%`, `WorstW -$20.76..-$24.40`, `ExTop5 +$61.70..+$77.16`, `DayCI95_Lo +$0.28..+$0.43`, `ROMAD 9.09..11.06`.

#### Block `S2-03a-nonkelly-price-cutoff-core` (`6` configs)
```powershell
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -MaxEntryPrices 0.75,off -EntryCutoffs 120,180,off `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-03a-nonkelly-price-cutoff-core
```
- Tests flat-share (`VMax=$50`, `BaseSize=20sh`) plateau: `$0.75/120s` (`+$83.48`, `ROMAD 13.74`, `DayCI95_Lo +$0.0628`), `off/120s` (`+$88.13`, `ROMAD 14.51`, `DayCI95_Lo +$0.0746`), `$0.75/180s`, `off/180s` (`+$137.81`, `ROMAD 8.11`), `$0.75/off` (`+$175.04`, `DayCI95_Lo -$0.0346`), `off/off` (`+$192.02`, `ExTop5 +$144.89`, `DayCI95_Lo -$0.0609`, `10` stranded windows).

#### Block `S2-04a-small-safe-canary` (`2` configs — **Track A Canary Hero**)
```powershell
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -VMax 25 -BaseSize 10 -MaxEntryPrices 0.75,off -EntryCutoffs off `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-04a-small-safe-canary
```
- Directly matches Stage 8a's `$25` cap (`S1-24 #4,#6`): `$0.75/off` earned `+$111.52`, `3%/27%`, `WorstW -$5.61`, `ExTop5 +$80.36`, `DayCI95_Lo +$0.0178`, `5/5` days, `ROMAD 12.82`.

#### Block `S2-02a-kelly-ep07-cap100` (`4` configs — Promoted from `S1-43`)
```powershell
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -Bankrolls large -KellyFractions 0.25 -MaxEntryProbs 0.7 -KellyHardCap 100 `
  -ToxicEntrySpreads off,20000,30000,40000 -AdmitCancelOrders false `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-02a-kelly-ep07-cap100
```
- Promoted from `S1-43-kelly-ep07-hardcap-100` (`300w` Set 7, `0` Stage 2 overlap): `#2/4` (`$0.02`) earned `+$146.20` (`+9.60%` ROI, `6%/19%`, `MaxDD $15.80`, `ROMAD 9.25`, `ExTop5 +$64.08`, `5/5` days), `#4/4` (`$0.04`) `+$134.24` (`9%/23%`), `#3/4` (`$0.03`) `+$121.35` (`9%/24%`), `#1/4` (`off`) `+$112.63` (`10%/26%`) — testing whether active sizing capped at `$100` holds on `553w` across `Dec 01–02`.

---

### Priority Tier B — Secondary & Uncertain Challengers (`28` runs, ~`70 min` at `-Workers 12`)

#### Block `S2-02b` & `S2-02c` — Kelly Scale & Medium-Bankroll Challengers (`7` configs)
```powershell
# S2-02b: Focused Kelly scale grid ($500/$750/$1000 x 0.25/0.30, 6 configs; $1000/0.25 = parity)
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -Bankrolls 500,750,1000 -KellyFractions 0.25,0.30 `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-02b-kelly-scale-grid

# S2-02c: Small-Kelly $250 c=0.35 (1 config: S1-31 #9/12 — +$85.37, WorstW -$10.70, DayCI95_Lo +$0.1786)
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -Bankrolls 250 -KellyFractions 0.35 `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-02c-kelly-250-c35
```

#### Block `S2-03b` — Non-Kelly Gamma & Variance Challengers (`7` configs across 3 commands)
```powershell
# S2-03b1: Gamma 0.04, 0.08 on EntryPrice {0.75, off} x EntryCutoff off (4 configs: S1-37 #4,#6,#10,#12)
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -Gammas 0.04,0.08 -MaxEntryPrices 0.75,off -EntryCutoffs off `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-03b1-nonkelly-gamma

# S2-03b2: VarianceSpreads false on EntryPrice {0.75, off} x EntryCutoff off (2 configs: S1-36 #6,#8)
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -VarianceSpreads false -MaxEntryPrices 0.75,off -EntryCutoffs off `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-03b2-nonkelly-varfalse

# S2-03b3: Gamma 0.25 + VarianceSpreads false (1 config: S1-06 #9/10 — +$127.42, 5/5 days, ExTop5 +$84.33)
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -Gammas 0.25 -VarianceSpreads false `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-03b3-nonkelly-g25-varfalse
```

#### Block `S2-04b..e` — Alternative Non-Kelly Sizing (`8` configs across 4 commands)
```powershell
# S2-04b: Large-Flat VMax=$100, BaseSize=50sh (1 config: S1-23 #6 — +$148.68, +6.64%, 27%/37%)
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -VMax 100 -BaseSize 50 `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-04b-large-flat-50sh

# S2-04c: VMax=$100, BaseSize=20sh (2 configs: S1-25 #4,#6 — +$185.06, +6.21%, 11%/33%)
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -VMax 100 -BaseSize 20 -MaxEntryPrices 0.75,off -EntryCutoffs off `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-04c-vmax100-20sh

# S2-04d: Leg-1 Constant Notional $18/$25 inside VMax=$100, BaseSize=100sh (4 configs: S1-30 #4,#5,#14,#15)
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -VMax 100 -BaseSize 100 -Leg1MaxNotionals 18000000,25000000 -EntryCutoffs 120,off `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-04d-leg1-const-notional

# S2-04e: Mid-Size VMax=$50, BaseSize=35sh, Gamma=0.08 (1 config: S1-22 #4/6 — +$125.39, DayCI95_Lo +$0.0269)
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -VMax 50 -BaseSize 35 -Gammas 0.08 `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-04e-base35-gamma08
```

#### Block `S2-05a..d` — Uncertain Standalone Mechanisms (`6` configs across 4 commands)
```powershell
# S2-05a: Asymmetric HedgeSkewMults 0.25, 0.50 (2 configs: S1-13 #4,#6 — +$61.42 vs $45.99, -13pp tail)
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -HedgeSkewMults 0.25,0.50 `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-05a-hedge-skew

# S2-05b: EntryProb=0.7 + EntryOpenDelay=0s (1 config: S1-09 #1 — +$69.14, +7.25%, 14%/21%)
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -MaxEntryProbs 0.7 -EntryOpenDelays 0 `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-05b-ep07-delay0

# S2-05c: Non-Kelly ToxicEntrySpreads $0.02, $0.04 w/ AdmitCancel=false (2 configs: S1-15 #2,#6)
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -ToxicEntrySpreads 20000,40000 -AdmitCancelOrders false `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-05c-nonkelly-toxic

# S2-05d: MaxCombinedBidMicro=970000 ($0.97) on off/off (1 config: S1-39 #6 — +$180.22, ExTop5 +$134.21)
pwsh -File scripts/sweep-params.ps1 -InputList tournament/stage-2/inputs/stage1-unseen-553w.txt `
  -MaxCombinedBidMicro 970000 -MaxEntryPrices off -EntryCutoffs off `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-05d-maxpair-970k
```

### 3.1 Rejected / Not Promoted from Stage 1 (`NO_GO` or Non-Material)

| Axis / Family | Stage 1 Sweep Evidence | Reason Excluded from Stage 2 |
| :--- | :--- | :--- |
| `Leg2ProfitCross` (`1c/2c/4c`, `always/on-crosses-book`, `tau`) | `S1-18`, `S1-41` | Degrades Net0 across every tested arm (`-$0.106/w` mean in `S1-41`) |
| `AdmitCancelOrders = true` | `S1-15`, `S1-42` | Hurts at all four active spreads (`+$78.56..+$177.14` vs `+$190.96..+$247.30`) |
| `ToxicEntryUsdFlows` (`$50/$100/$150`) | `S1-16` | All active values underperformed `off` (`+$52.95`) |
| `Tier1HedgeTriggers` (`$0.55/$0.65/$0.75`) | `S1-14` | Lost `-$0.055` to `-$0.060/w` vs `off` (`+$45.99`) |
| Non-default `LeadLag` (`thresh/win/cd/dir`) | `S1-11`, `S1-12` | Every deviation from `DEFAULTS` (`0.015/1000/1000/true`) lost money |
| `MinSpreadTicks=2`, `FeeFloor=true`, `Hysteresis` | `S1-07` | Completely flat (`+$63.15` across all `16` configs, `0` spread) |
| `MaxCrossTickLossMicros` (`off/0/$0.04/$0.12`) | `S1-10` | Non-material (`< $0.03/w`) around `$0.04–$0.08` |
| `MaxEntryPrices <= $0.55` & `EntryCutoffs=60s` | `S1-08`, `S1-26..29` | Starves pair-merge engine (`-$0.138/w` at `$0.55`, `+$0.087/w` at `60s`) |
| Constant-Notional `VMax` + `BaseSize=500sh` | `S1-26..29` | Inferior ROI (`0.11%–1.60%`) and high tail drag (`59%–136%`) |
| `Kelly Bankroll >= $2500` or `small ($50/$100)` | `S1-01`, `S1-31`, `S1-32` | `$50/$100` underperform; `$2500/$5000` turn negative (`-$0.269/w`, `-$0.563/w`) |
| `KellySliceAlpha != 0.20` (`0.10`, `0.35`) | `S1-02`, `S1-03` | `0.10` collapses returns; `0.35` hurts `c >= 0.35` |

---

### 3.2 Measured results (`2026-12-10`)

**[Verified Fact]** All `18` blocks ran on the `553` windows with `-QueueDecay conservative` and no `-DeferOrderGates`. `49 / 49` configurations completed at least `400` windows and carry live `G1–G6` rows.

| Measure | Value |
| :--- | :--- |
| Configurations | `49` (`18` Kelly-sized, `31` non-Kelly; two `S2-01a` rows run flat with `Bankroll=off`) |
| Net > `$0` | `45 / 49` |
| Out-of-sample Net > `$0` | `31 / 49` |
| Approved at `0%` rebate | `0 / 49` |
| Approved at `3%` rebate | `0 / 49` |
| Best Net | `+$291.62` (`S2-01b` `#2/5`) |

**First failed gate (`0%`):** `G2` `17`, `G4` `17`, `G5` `6`, `G3` `5`, `G1` `4`.

**Best configuration per block (`Net @ 0%`):**

| Block | Best config | Net | Win | Verdict |
| :--- | :--- | ---: | ---: | :--- |
| `S2-01a` | `#2/4` | `+$47.53` | `54%` | `FAIL(G2)` |
| `S2-01b` | `#2/5` | `+$291.62` | `58%` | `FAIL(G3)` |
| `S2-02a` | `#2/4` | `+$103.41` | `55%` | `FAIL(G5)` |
| `S2-02b` | `#5/6` | `+$33.03` | `52%` | `FAIL(G5)` |
| `S2-02c` | `#1/1` | `+$11.85` | `51%` | `FAIL(G2)` |
| `S2-03a` | `#3/6` | `+$72.94` | `54%` | `FAIL(G4)` |
| `S2-03b1` | `#2/4` | `+$167.13` | `57%` | `FAIL(G4)` |
| `S2-03b2` | `#2/2` | `+$154.26` | `56%` | `FAIL(G4)` |
| `S2-03b3` | `#1/1` | `+$98.24` | `54%` | `FAIL(G4)` |
| `S2-04a` | `#2/2` | `+$56.16` | `55%` | `FAIL(G4)` |
| `S2-04b` | `#1/1` | `+$15.76` | `55%` | `FAIL(G2)` |
| `S2-04c` | `#1/2` | `+$78.11` | `54%` | `FAIL(G4)` |
| `S2-04d` | `#4/4` | `+$288.67` | `53%` | `FAIL(G2)` |
| `S2-04e` | `#1/1` | `+$128.63` | `52%` | `FAIL(G3)` |
| `S2-05a` | `#1/2` | `+$36.96` | `53%` | `FAIL(G2)` |
| `S2-05b` | `#1/1` | `+$29.98` | `53%` | `FAIL(G4)` |
| `S2-05c` | `#1/2` | `+$55.58` | `53%` | `FAIL(G4)` |
| `S2-05d` | `#1/1` | `+$42.04` | `53%` | `FAIL(G4)` |

All `Win` values use the PR #213 rule: windows won over windows with results. The `13` non-Kelly blocks reran into `logs/sweeps/stage2-win-fix/`; Net, gates and verdicts did not move. Verdicts in this table are read from each block's `summary.txt` and match [dashboard/stage-2-dashboard.html](dashboard/stage-2-dashboard.html). They were produced before the §3.3 amendment, so a rerun under the amended gates will replace them.

**[Verified Fact] Kelly freeze closed.** The first Kelly run stopped `17 / 18` configurations at `total_observed_cycles = 100` with `f_eff_star = 0.0`: zero edge gave `V_max = 0`, so no quote filled and the estimator never recalibrated. After PR #212 (probe floor `min_f_eff = 0.05`, shrink toward `warmup_f_eff` with a `100`-window prior, `0.25` step cap) all `18` configurations pass `100` observed cycles and hold `f_eff` between `0.167` and `0.832`. New against old best: `S2-01a` `+$47.53` vs `-$28.19`, `S2-02a` `+$103.41` vs `+$18.54`, `S2-01b` `+$291.62` vs `+$387.55`, `S2-02b` `+$33.03` vs `+$32.42`. `S2-01b` is lower because the one configuration that escaped the old freeze traded larger before the shrink and step cap took effect.

**[Decision — first pass, superseded by §3.3 for the rerun]** Stage 2 promotes nothing, so Stage 3 has no input. The negative out-of-sample Net (`G2`) and the old drag/tail gate (`G5`) were the binding failures; Kelly sizing is not the cause, because non-Kelly blocks fail the same gates with flat sizing.

### 3.3 Pre-Registered Gate Amendment (`2026-12-10`, before the Stage 2 rerun)

**[Decision]** Written before any new count is seen. The amendment below changes how `G3`, `G4` and `G5` are read. It does not change a single threshold. It superseded §2.3 promotion rule 3 and the earlier `G3`/`G5` wording. Section 2.3 now shows the amended rules, and this section stays as the dated record of the decision.

**Why it is needed.** The first Stage 2 pass promoted `0 / 49` configurations, and two of the measures behind that result were defective or unreachable:

1. `G4` divided a dollar dip by one window's capital. It is now peak-to-trough of account equity (fixed in `18eb021`).
2. `G3` compared a raw `OOS / IS` dollar ratio against `50%` on a `166 / 387` window split. `OOS / IS = 42.9%`, so `50%` demanded about `16.6%` more Net per OOS window than per IS window. The threshold is not proportional to the split.
3. `G5` caps (`30%` drag, `50%` tail) are unreachable on this sample: worst measured drag `34%`, worst measured tail `65%`. `G5` failed `49 / 49` configurations and blocked `13` reruns without changing a verdict.

**Decision 1 — `G3` is normalized per window (option a).** `Retention = (OOS Net / OOS windows) / (IS Net / IS windows)`. `50%` now means the same edge per window on both sides, so the `166 / 387` count gap cannot penalize the OOS side. Option (b) (raw ratio plus a minimum OOS dollar floor) is rejected because it hides the count gap instead of removing it. Option (c) (`67/33` split) is rejected because the split must not follow the threshold.

**Decision 2 — each split has one named job.** `G2` reads the seeded random `70/30` median (`seed 20261210`, `200` repeats): it asks whether the edge is stable under resampling. `G3` reads the chronological tail (last `30%` of the window order) with the per-window normalization above: it asks whether the edge decays over time. A random split cannot measure decay, and a single tail cannot measure stability. Both splits are printed in `summary.txt` as `G3 C/R` (renamed from `Retain C/R` on `2026-12-12`, wording only; summaries written before that date keep the old label).

**Decision 3 — `G5` is report-only for Stage 2.** The caps stay at `30%` drag and `50%` tail and the measured values stay in every row, but `G5` no longer blocks a verdict (`-G5ReportOnly`, cell reads `REPORT`). A calibrated hard cap will be pre-registered before the next pre-registered question on fresh windows, set from the measured distribution on that sample, not from today's result. If the owner keeps `G5` hard instead, then Stage 2 must be written to expect zero promotions.

**Decision 4 — `G4` is conditional on `G1`.** `G1` runs first. When `G1` is not `PASS`, `G4` reads `GATED`, so a configuration that earns nothing cannot pass on a near-zero drawdown. No configuration can pass on `G4` alone.

**Decision 5 — one rerun replaces the old command set.** The earlier `stage2-win-fix` command set was built for the old gates. It is not run as a separate job. The `18` blocks rerun once with the new code into `logs/sweeps/stage2-gatefix/`. Old results stay in `logs/sweeps/stage2/` and `logs/sweeps/stage2-kellyfix/` as history. No gate changes after the new counts are read.

**Predictions (recorded before the run).** From the audit counts `G1 45/49`, `G2 31/49`, `G3 23/49`, `G4 18/49`, `G5 0/49`, `G6 19/49`:

| `G3` option | `G5` kept hard | `G5` report-only |
| :--- | ---: | ---: |
| (a) per-window normalized | `0` | `10` (range `7–13`) |
| (b) raw ratio + dollar floor | `0` | `5` (range `3–7`) |
| (c) `67/33` raw ratio | `0` | `9` (range `6–12`) |

Expected `0%` gate pass counts under (a) + report-only: `G1 ~45`, `G2 ~28`, `G3 ~40`, `G4 ~40`, `G5` all reported, `G6 19`. `G6` (neighbors `>= 60%`) becomes the binding gate. `3%` rebate is expected to add `1–2` promotions. These are predictions, not findings.

**[Verified Fact — 2026-12-10, gatefix rerun read]** The `18` blocks reran into `logs/sweeps/stage2-gatefix/` under this amendment. Result: `5 / 49` approved at `0%` and `5 / 49` at `3%` rebate (`S2-01a` `#4/4`, `S2-01b` `#3/5`, `S2-02a` `#2/4`, `#3/4`, `#4/4` — all Kelly). First fail @0%: `G3` 18, `G4` 17, `APPROVED` 5, `G2` 3, `G1` 3, `NEEDS-OOS` 2, `G6` 1. Out-of-sample Net > `$0`: `43 / 49`. The option (a) prediction of `10` (range `7–13`) is not met. The count matches the option (b) prediction (`5`, range `3–7`). `G6` did not become the binding gate, and `3%` rebate added no promotion. Read with [scripts/stage2-gate-report.py](../../scripts/stage2-gate-report.py). The `5` qualifiers advance to Stage 3 only. No threshold changed after this read.

### 3.4 Advancement groups for Stage 3 (`2026-12-11`)

**[Decision]** Stage 3 runs two labelled groups. The label only classifies a configuration. Both groups replay the same `903` windows under the same locked gates. No threshold changes.

| Group | Rule | Configurations |
| :--- | :--- | ---: |
| **Group 1** | Cleared the amended Tier A gates in the gatefix rerun | `5` |
| **Group 2** | Leader of one Stage 2 metric, owner-directed | `5` |

**Group 1 (gate qualifiers, unchanged):** `S2-01a` `#4/4`, `S2-01b` `#3/5`, `S2-02a` `#2/4`, `#3/4`, `#4/4`.

**Group 2 (one leader per metric, measured on the `553w` gatefix run):**

| Metric | Block | Config | Value | Verdict |
| :--- | :--- | :--- | ---: | :--- |
| Net at `0%` | `S2-01b-kelly-ep07-toxic-plateau` | `#2/5` (Tox `$0.02`) | `+$291.62` | `FAIL(G3)` |
| Net at `3%` | `S2-04d-leg1-const-notional` | `#4/4` (Leg1 `$25`, cutoff off) | `+$299.19` | `FAIL(G3)` |
| ROI | `S2-01b-kelly-ep07-toxic-plateau` | `#2/5` | `4.11%` | `FAIL(G3)` |
| Retention (`G3`, time order) | `S2-05d-maxpair-970k` | `#1/1` | `1,254%` | `FAIL(G4)` |
| Retain R (random split) | `S2-02b-kelly-scale-grid` | `#1/6` (`$500`, c `0.25`) | `204%` | `FAIL(G3)` |
| Tail gate (worst single window) | `S2-04a-small-safe-canary` | `#1/2` (Px `$0.75`) | `-$6.24` | `FAIL(G3)` |

Notes on the table:

1. `S2-01b` `#2/5` leads two metrics, so Group 2 holds `5` unique configurations, not `6`.
2. The Tail gate reads the worst single complete window, the Track A bound of `-$12.50`. It is not the `Drag / Tail` percent column, where `S2-04a` reads `35% / 84%` and `34% / 84%`.
3. Worst window in `S2-04a` (computed from the `553` complete `window_end` rows): `#1/2` `-$6.24`, `#2/2` `-$7.21`. `#1/2` therefore leads the tail gate, and `#2/2` leads Net (`+$56.16` against `+$55.68`).
4. All six metrics are read from `logs/sweeps/stage2-gatefix/`, the same run as Group 1. Five values are read from `summary.txt`. The worst-window value is summed from `net_pnl_micro` on the `553` `window_end` rows and matches each row's Net to the cent.

**[Decision] Group 2 is a disclosed exception.** §2.3 says that no `FAIL` configuration advances to Stage 3. Every Group 2 row fails at least one gate. The owner directed this set so that the metric extremes get the same `903w` replay as the gate qualifiers. Group 2 therefore does not replace, outrank, or merge with Group 1. Stage 3 selects its `1` Track A and `1` Track B finalist from the gate results, and a Group 2 row can only inform that choice when it clears the same gates on `903w`.

**[Status — complete `2026-12-11`]** All `7` blocks ran on `903` windows each. `15 / 26` rows approved, `11` fail the Stage 3 tail bound, `4` survive. Track B finalist `S2-02a` `#2/4` (`+$257.83`, MaxDD `6%`, worst window `-$19.83`). Track A reads `none` because both canary rows fail `G4`. Record: [../stage-3/ledger/results.md](../stage-3/ledger/results.md).

---

## 4. Broad End-to-End Roadmap (`Stages 0–8a/8b`)

| Stage | Name | Status | Scope, Dataset & Key Gate |
| :--- | :--- | :--- | :--- |
| **Stage 0** | Code & Clean Data | **Done** | `cargo test --workspace`, `data_guard.py --verify-pristine`, `data_verify_gates.py`. `903w` pristine verified; `data/holdout-sealed/` (`60w`, `1` UTC day) stays permanently sealed as a historical regression vault. |
| **Stage 1** | Split A Tournament | **Done** | `43` sweeps (`425` configs) across `350w` union (`5` UTC dates), `QueueDecay=conservative`, `G1–G4=DEFERRED`. Dashboard at [index.html](../stage-1/dashboard/stage-1-dashboard.html). |
| **Stage 2** | **Holdback Validation** | **Done — 5 promoted** | All `18` blocks (`49` configs: `21` Tier A + `28` Tier B) ran on the `553` unseen windows ([stage1-unseen-553w.txt](inputs/stage1-unseen-553w.txt), `7` UTC dates, `0%` overlap). The gatefix rerun under the §3.3 amendment gives `5 / 49` approved at `0%` and `3%` rebate (`S2-01a` `#4/4`, `S2-01b` `#3/5`, `S2-02a` `#2/4`, `#3/4`, `#4/4`). The `5` qualifiers advance to Stage 3. The option (a) prediction of `10` (range `7–13`) is not met. See §3.2, §3.3 and [dashboard/stage-2-dashboard.html](dashboard/stage-2-dashboard.html). |
| **Stage 3** | Full Chronological Confirmation | **Done — `2026-12-11`, `1` Track B finalist, `0` Track A** | Replay **all** Stage 2 qualifiers (uncapped, Group 1) plus the `5` owner-directed metric leaders (Group 2, §3.4) across all `903` pristine windows (`11` contiguous UTC dates `Nov 28–Dec 08`). **Supplies `0` new OOS windows** — tests unbroken chronological path (`MaxDD <= 25%`, `70/30 >= 50%`, continuous Kelly `Warmup -> Active` curve, `score_sweep.py`) and advances all approved rows (amended 2026-12-11; no tail drop, no one-winner cap). |
| **Stage 4** | Targeted Mechanism Ablation | **Broad Plan** | Single-variable ablation vs the Stage 3 winners (only unresolved high-value interactions: e.g., `HedgeSkew=0.25`, `EP=0.7` on `$500/$750` Kelly, or standalone `--order-notional-usd` if needed) under pre-registered rules. |
| **Stage 5** | Candidate Freeze & Dual-Track `Twin 2` | **Plan locked `2026-12-13`** | Freeze one setting on absolute rules (`[Stage 5 Plan](../stage-5/PLAN.md)`): worst-window bound (`G7`), drag/tail (`G5`), window integrity, and a day-clustered `95%` lower bound on `Net` above zero at `40 ms` and `100 ms`. Replay the `7` candidate settings at `40 / 100 / 250 ms` across `903w`. The `40 ms` retention ratio is retired. |
| **Stage 6** | Pre-Registered Clean OOS (`Protocol Stage 2`) | **Broad Plan (Needs Fresh Data)** | Capture `>= 300` **virgin** pristine windows (never seen, replayed, or used for selection by any configuration, stage, or sweep; capture date relative to the Stage 5 freeze is not a condition, amended `2026-12-13`) across `>= 3` UTC dates (because Stage 2 consumes all `553w`). Single-shot evaluation (`Net > $0`, `Day CI95 lower > $0`, `100ms` retention `>= 50%`, `MaxDD < 25%`, `WorstWin` reported (not gated, amended 2026-12-11), `0` failed flattens / diffs). |
| **Stage 7** | `Live-Readiness Tier 2`, Fill-Rate Audit & Relayer | **Broad Plan** | Live paper (`poly-as lifecycle --source live`) + `exec --mode dry-run` (`wire <= 100ms`, `0` clock-drift/signing/diff errors). Audit live-vs-simulated maker `fill_ratio` (addressing `paper-fill-print-test.md`'s `20.23%` zero-print fills) and replace `RelayerClient::submit_merge` `"calldataPreview"` with signed ABI-encoded relayer transactions. |
| **Stage 8a** | Operator Approval & `Canary Live` (Track A) | **Broad Plan (Hard-Gated)** | Sync `DEFAULTS.json` (`AGENTS.md` §10), obtain explicit human sign-off, lift the latch in [exec_cmd.rs](../../crates/cli/src/exec_cmd.rs), and run **Track A Non-Kelly (`VMax <= $25`)** live to verify real-money fills, merges, and latency. |
| **Stage 8b** | Scaled Capital Rollout (Track B Kelly) | **Broad Plan (Post-8a Gate)** | Only after Stage 8a proves live execution and fill-rate parity, enable **Track B Kelly (`Bankroll >= $500`)** under explicit capital-tier sign-off and live drawdown monitoring. |
