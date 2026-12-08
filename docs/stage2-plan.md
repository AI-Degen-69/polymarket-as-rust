# Stage 2 Holdback Validation Plan, Promoted Roster, and Stages 0–8 Roadmap

> **Epistemic labels:** **[Verified Fact]** checked against repository state and measured manifests; **[Decision]** binding operational rule; **[Plan]** locked Stage 2 execution specification; **[Draft]** broad Stages 3–8 blueprint subject to refinement after Stage 2–3 results.
>
> **Terminology:** Qualified ordinal terms follow [GLOSSARY.md](../GLOSSARY.md): `survival gate G1–G6`, `verification filter 4`, `protocol stage 2`, `risk tier 1`, and `live-readiness tier 2`.
>
> **References:** [PROJECT_STATE.md](../PROJECT_STATE.md) · [stage1-unseen-553w.txt](stage1-unseen-553w.txt) · [Stage 1 Split A Dashboard](explanations/stage1-dashboard/index.html) · [sweep-param-reference.md](sweep-param-reference.md) · [sweep-params.ps1](../scripts/sweep-params.ps1)

---

## 1. Stage 2 Holdback Pool & Zero-Overlap Proof

### 1.1 Exact Pristine Pool Breakdown (`903 = 350 + 553`)

**[Verified Fact]** `data/pristine/` holds `903` gate-verified 300-second windows across `11` UTC dates (`2026-11-28` through `2026-12-08`). Across all `42` Stage 1 sweeps (`S1-01..S1-42`, `421` configuration rows), Stage 1 replayed `7` distinct capture sets (`285w`, `295w`, and five `300w` sets as new `Dec 07–08` captures entered `data/pristine/`). Their union is `350` unique windows across `5` UTC dates.

The exact complement listed in [stage1-unseen-553w.txt](stage1-unseen-553w.txt) contains `553` windows strictly sorted chronologically across `7` UTC dates:

| UTC Date | Total Pristine | Stage 1 Union | Stage 2 Unseen | Notes |
| :--- | ---: | ---: | ---: | :--- |
| `2026-11-28` | `117` | `0` | `117` | Closed `fwd-20261128-cand_b_v1` origin |
| `2026-11-29` | `70` | `0` | `70` | Closed `fwd-20261128-cand_b_v1` origin |
| `2026-11-30` | `90` | `0` | `90` | Closed `fwd-20261128-cand_b_v1` origin |
| `2026-12-01` | `147` | `0` | `147` | Closed `fwd-20261128-cand_b_v1` origin |
| `2026-12-02` | `89` | `0` | `89` | Closed `fwd-20261128-cand_b_v1` origin |
| `2026-12-03` | `69` | `69` | `0` | Consumed in Stage 1 |
| `2026-12-04` | `30` | `30` | `0` | Consumed in Stage 1 |
| `2026-12-05` | `53` | `53` | `0` | Consumed in Stage 1 |
| `2026-12-06` | `104` | `104` | `0` | Consumed in Stage 1 |
| `2026-12-07` | `110` | `94` | `16` | `94w` Stage 1; `16w` Stage 2 unseen |
| `2026-12-08` | `24` | `0` | `24` | Unseen in Stage 1 |
| **Total** | **`903`** | **`350`** | **`553`** | **`0` overlap (`ExactComplement = True`)** |

**Stage 2 origin composition (`553w`):** `513` windows from `forward-campaign-fwd-20261128-cand_b_v1` (closed; per `PROJECT_STATE.md` §5, abandoned campaigns do not consume clean windows as long as no Stage 2 arm inherits a parameter tuned on them), `39` from `live-record-raw`, and `1` from `track1-dec07-oos`.

### 1.2 Why `-AllCaptures -SampleSplit holdback` Cannot Be Used

**[Verified Fact]** Inspection of `Select-SampledCaptures` in [sweep-params.ps1](../scripts/sweep-params.ps1) (lines `544–620`, call site lines `2423–2439`, `-SampleWindows` guard at line `2379`) shows:

1. `-AllCaptures` loads every finalized `*_Nw.jsonl` file in `data/pristine/` (`903` files across `11` UTC dates after PR #200 removed the forward-campaign origin filter).
2. `Select-SampledCaptures -SampleWindows 300 -SampleSeed 42 -SampleMode stratified -SampleSplit holdback` computes the complement of `primary` inside that `903`-file pool (`603` files), **not** the complement of Stage 1's `350`-window union.
3. Measured directly against the `42` Stage 1 `sweep-manifest.json` files:
   - `Select-SampledCaptures(903, 300, 42, stratified, primary)` selects `300` files (`117` in Stage 1 union + `183` in `553w` unseen).
   - `Select-SampledCaptures(903, 300, 42, stratified, holdback)` selects `603` files, of which **`233` (`38.64%`) overlap the `350`-window Stage 1 union** (only `370` are unseen).
4. Line `2379` forbids combining `-SampleWindows > 0` with `-InputPath`.

**[Decision]** For Stage 2, **"holdback"** means the exact `553`-window complement listed in [stage1-unseen-553w.txt](stage1-unseen-553w.txt), passed explicitly via `-InputPath` in chronological order. Do **not** use `-AllCaptures -SampleSplit holdback`.

### 1.3 Reproducible Zero-Overlap Verification Command & Output

```powershell
$mainRoot = (Resolve-Path ".").Path
$pristineDir = Join-Path $mainRoot "data\pristine"
$s1Dir = Join-Path $mainRoot "logs\sweeps\stage1"
$unseenPath = "docs/stage1-unseen-553w.txt"

$ast = [System.Management.Automation.Language.Parser]::ParseFile((Resolve-Path "scripts/sweep-params.ps1").Path, [ref]$null, [ref]$null)
$funcs = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -in @("Invoke-DeterministicShuffle", "Select-SampledCaptures") }, $true)
foreach ($f in $funcs) { Invoke-Expression $f.Extent.Text }

$allFinalized = @(Get-ChildItem -LiteralPath $pristineDir -Filter "*.jsonl" -File |
    Where-Object { -not $_.Name.EndsWith(".inprogress.jsonl", [System.StringComparison]::OrdinalIgnoreCase) -and $_.Name -match "_(\d+)w\.jsonl$" -and [int]$Matches[1] -ge 1 } |
    Sort-Object -Property Name, LastWriteTimeUtc)

$holdback603 = @(Select-SampledCaptures -Files $allFinalized -SampleWindows 300 -Seed 42 -Mode "stratified" -Split "holdback")
$manifests = @(Get-ChildItem -LiteralPath $s1Dir -Directory -Filter "stage1_*" | ForEach-Object { Join-Path $_.FullName "sweep-manifest.json" } | Where-Object { Test-Path $_ } | Sort-Object)
$s1Union = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
foreach ($mPath in $manifests) {
    $m = Get-Content -LiteralPath $mPath -Raw | ConvertFrom-Json
    foreach ($st in @($m.capture_stems)) { [void]$s1Union.Add($st) }
}
$unseenStems = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
foreach ($line in (Get-Content -LiteralPath $unseenPath | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })) {
    $parts = $line.Trim() -split "\s+"
    [void]$unseenStems.Add("$($parts[0])_$($parts[1])_1w")
}
$pristineStems = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
foreach ($f in $allFinalized) { [void]$pristineStems.Add([System.IO.Path]::GetFileNameWithoutExtension($f.Name)) }
$holdStems = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
foreach ($f in $holdback603) { [void]$holdStems.Add([System.IO.Path]::GetFileNameWithoutExtension($f.Name)) }

$holdOverlapS1 = @($holdStems | Where-Object { $s1Union.Contains($_) }).Count
$unseenOverlapS1 = @($unseenStems | Where-Object { $s1Union.Contains($_) }).Count
$missingFromPristine = @($unseenStems | Where-Object { -not $pristineStems.Contains($_) }).Count
$complementCount = @($pristineStems | Where-Object { -not $s1Union.Contains($_) }).Count
Write-Host "Manifests=$($manifests.Count) Pristine=$($pristineStems.Count) Stage1Union=$($s1Union.Count) Stage2Pool=$($unseenStems.Count) Missing=$missingFromPristine Overlap=$unseenOverlapS1 ExactComplement=$($complementCount -eq $unseenStems.Count -and $unseenOverlapS1 -eq 0 -and $missingFromPristine -eq 0) Holdback603Overlap=$holdOverlapS1"
```

Measured output against `42` Stage 1 manifests (`7` distinct sets):
`Manifests=42 Pristine=903 Stage1Union=350 Stage2Pool=553 Missing=0 Overlap=0 ExactComplement=True Holdback603Overlap=233`

### 1.4 Why the `553w` Pool Is Not Sub-Split with Stage 6

**[Decision]** All `553` windows are allocated to Stage 2:
- A day-disjoint split cannot give both Stage 2 and Stage 6 `>= 300` windows (`2026-11-28..30` = `277w`, `2026-12-01..08` = `276w`).
- A within-day stratified split breaks UTC-day cluster independence.
- Running all `553` windows clears `verification filter 4` (`553 >= 400`) on its own across `7` UTC dates.
- **Stage 6 (Pre-Registered Clean OOS)** will therefore require `>= 300` newly recorded pristine windows across `>= 3` new UTC dates captured after Stage 5 candidate freeze.

---

## 2. Stage 2 Execution Properties & Evaluation Contract

### 2.1 Execution Setup (`scripts/sweep-params.ps1`)

**[Plan]** Run all Stage 2 blocks from the repository checkout that holds `data/pristine/` (or pass full paths to `data/pristine/`). Before any build or sweep, verify zero active `poly-as.exe` processes (`Get-CimInstance Win32_Process -Filter "Name = 'poly-as.exe'"`).

```powershell
# Build the chronological 553-file Stage 2 input array
$stage2Files = @(
    Get-Content -LiteralPath "docs/stage1-unseen-553w.txt" |
    Where-Object { -not [string]::IsNullOrWhiteSpace($_) } |
    ForEach-Object {
        $p = $_.Trim() -split "\s+"
        "data/pristine/$($p[0])_$($p[1])_1w.jsonl"
    }
)
if ($stage2Files.Count -ne 553) { throw "Expected 553 Stage 2 files, got $($stage2Files.Count)" }
```

**Mandatory Stage 2 Flags:**
- `-InputPath $stage2Files` — enforces exact `553w` chronological order (`2026-11-28` to `2026-12-08`).
- `-QueueDecay conservative` — mandatory for promotion (`40ms` wire delay, `0%` maker rebate floor).
- **Omit `-DeferOrderGates`** — passing `-DeferOrderGates` masks `IS`, `OOS`, `Retain`, and `MaxDD` as `"deferred"` in `summary.txt` (lines `3443–3446`). Omitting it on `553w` (`>= 400w` `verification filter 4` floor) computes live `G1–G6`, `IS/OOS` (`387w / 166w`), `Retain%`, and `MaxDD%`.
- `-Workers 12` (or `8`) and `-SkipBuild` once the release binary is built from `main` (`24c97c3` or newer).
- `-OutputDir logs/sweeps/stage2/<block-id>` — isolates Stage 2 outputs cleanly from Stage 1 (`logs/sweeps/stage1/`) and Stage 3.

**Interpretation Nuances:**
1. **4-day gap in `553w`:** `513 / 553` (`92.8%`) of Stage 2 windows sit contiguously in `2026-11-28..2026-12-02`, followed by a 4-day gap (`Dec 03–06`, consumed by Stage 1) and `40w` on `Dec 07–08`. Treat `G1–G4` on `553w` as diagnostic confirmation while reserving true unbroken `903w` chronology for Stage 3.
2. **`stage_hint` metadata:** `sweep-params.ps1` line `3505` records `stage_hint = "stage3-full-chrono"` for multi-capture `-InputPath` runs without `-SampleWindows`. Organize runs by `-OutputDir logs/sweeps/stage2/<block-id>`.
3. **`MaxDD%` denominator asymmetry (`sweep-params.ps1` lines `863–892`):** `G4 MaxDD <= 25%` divides dollar drawdown by `Bankroll` (`$500–$1000`) for Kelly configs, versus `VMax` (`$25/$50/$100`) for non-Kelly configs. A `$19` drawdown reads `1.9%` under `Bankroll=$1000` (`PASS`) vs `38%` under `VMax=$50` (`FAIL`). Evaluate both `G4%` and scale-normalized metrics: `Net0/w`, `Δ/w vs 553w DEFAULTS`, `ROI%`, `G5 Drag/Tail`, `MaxDD$`, `ROMAD` (`Net0 / MaxDD$`, plus `ROMAD%` for Kelly), `WorstWin`, and **per-UTC-day breakdown (`7` days) + day-clustered `CI95`**.

### 2.2 Stage 2 Pass / Hold / Reject Rules (Zero-Tuning Rule)

**[Decision]** Stage 2 is **evaluation-only on frozen Stage 1 configurations**. Do **not** tune parameters or add new grid axes on the `553w` pool.

- **Advance to Stage 3 (`PASS`):**
  1. Beats the `553w` `DEFAULTS` control arm materially (`Δ/w >= +$0.03/w`, or `>= 5pp` Drag/Tail reduction with `Δ/w >= $0.00/w`).
  2. Clears `G5` (`Drag <= 30%`, `Tail <= 50%`) — or for high-edge non-Kelly challengers (`Gamma=0.04`, `Variance=false`), demonstrates clear risk-adjusted superiority over `DEFAULTS` for explicit owner review.
  3. Positive net PnL on a majority of the `7` UTC dates (`>= 4 / 7` days) with no single-day catastrophic collapse (`WorstWin` checked explicitly).
  4. Kelly configs pass `G4 MaxDD <= 25%` of bankroll (`<= 10%` preferred); non-Kelly configs retain `ROMAD >= 5.0` (or `MaxDD$ <= $30` at `VMax=$50`).
- **Reject (`NO_GO`):** Fails to beat `553w` `DEFAULTS`, collapses on `Nov 28–Dec 02` (`513w`), or degrades `Drag/Tail` without compensating `Net0` and `ROMAD`.

**Provenance Disclosure:** `ToxicEntrySpreads = 30000` (`$0.03`) was originally tuned on `Dev-21` (`241w`, `cand_b_admit_cancel`), never tuned on `fwd-20261128-cand_b_v1` (which only ran frozen `cand_b_admit_cancel`), and `S1-42` showed on Set 7 (`0` forward windows) that `AdmitCxl=false` with `$0.02–$0.04` forms the true Stage 1 plateau. Stage 2 tests that plateau cleanly on `553w`.

---

## 3. Promoted Stage 1 Configs & Exact Stage 2 Sweep Blocks

All `42` Stage 1 sweeps (`421` rows, `373` unique parameter signatures) were ranked by `Net0/w`, `Δ/w vs Base`, `ROI%`, `Drag/Tail`, `MaxDD$`, `ROMAD`, and `G6` neighbor stability. Below is the **inclusive Stage 2 roster** (`48` total runs / `47` unique frozen configs across `5` logical blocks), split into **Tier A (Core, 15 runs)** and **Tier B (Broad Plateaus & Uncertain Challengers, 33 runs)**.

### Priority Tier A — Run First (`15` runs, ~`35–40 min` at `-Workers 12`)

#### Block `S2-01a-anchor-and-kelly-prob` (`4` configs)
Tests the `DEFAULTS` control arm, the non-Kelly `EP=0.7` risk-control anchor, and Kelly `large ($1000), c=0.25` at `EP=0.7` vs `EP=0.8`.

```powershell
pwsh -File scripts/sweep-params.ps1 -InputPath $stage2Files `
  -Bankrolls off,large -KellyFractions 0.25 -MaxEntryProbs 0.7,0.8 `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-01a-anchor-and-kelly-prob
```

| Config Cell | Stage 1 Evidence (`300w`) | Role in Stage 2 |
| :--- | :--- | :--- |
| `Bankroll=off, EP=0.8` (`DEFAULTS`) | `+$62.21` (`+$0.2074/w`), `ROI +5.77%`, `21%/33%` | **Control baseline** on `553w` |
| `Bankroll=off, EP=0.7` | `S1-41 #1/16`: `+$65.18`, `ROI +7.40%`, `5%/18%`, `DD $6.07`, `ROMAD 10.73` | Low-tail non-Kelly risk control |
| `Bankroll=large, c=0.25, EP=0.8` | `S1-41 #13/16`: `+$208.15`, `ROI +8.82%`, `32%/42%`, `DD $38.81`, `ROMAD 5.36` | Default-`EP` Kelly baseline |
| `Bankroll=large, c=0.25, EP=0.7` | `S1-42 #1/9`: `+$216.13`, `ROI +12.32%`, `11%/22%`, `DD $23.54`, `ROMAD 9.18` | Kelly `EP=0.7` anchor (`Toxic=off`) |

#### Block `S2-01b-kelly-ep07-toxic-plateau` (`5` configs)
Tests the exact Stage 1 overall champion plateau (`S1-42`, `AdmitCxl=false`, `ToxicSpr = off, $0.02, $0.03, $0.04, $0.05`).

```powershell
pwsh -File scripts/sweep-params.ps1 -InputPath $stage2Files `
  -Bankrolls large -KellyFractions 0.25 -MaxEntryProbs 0.7 `
  -ToxicEntrySpreads off,20000,30000,40000,50000 -AdmitCancelOrders false `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-01b-kelly-ep07-toxic-plateau
```

| Config Cell | Stage 1 Evidence (`S1-42`, `300w`) | Role in Stage 2 |
| :--- | :--- | :--- |
| `ToxicSpr=off` | `#1/9`: `+$216.13`, `ROI +12.32%`, `11%/22%`, `ROMAD 9.18` | Parity check vs `S2-01a` |
| `ToxicSpr=$0.02` | `#2/9`: `+$247.30` (**#1 Net0**), `ROI +13.47%`, `9%/19%`, `DD $24.40`, `ROMAD 10.14` | Lower plateau edge |
| `ToxicSpr=$0.03` | `#4/9`: `+$229.63`, `ROI +12.67%`, `9%/19%`, `DD $20.77`, `ROMAD 11.06` (**Top Kelly ROMAD**) | Plateau center |
| `ToxicSpr=$0.04` | `#6/9`: `+$244.55`, `ROI +13.08%`, `10%/20%`, `DD $24.47`, `ROMAD 9.99` | Upper plateau edge |
| `ToxicSpr=$0.05` | `#8/9`: `+$190.96`, `ROI +10.68%`, `11%/23%`, `DD $21.01`, `ROMAD 9.09` | Upper boundary check |

#### Block `S2-03a-nonkelly-price-cutoff-core` (`6` configs)
Tests the top non-Kelly flat-share (`VMax=$50`, `BaseSize=20sh`) plateau across `MaxEntryPrices` (`0.75, off`) × `EntryCutoffs` (`120, 180, off`).

```powershell
pwsh -File scripts/sweep-params.ps1 -InputPath $stage2Files `
  -MaxEntryPrices 0.75,off -EntryCutoffs 120,180,off `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-03a-nonkelly-price-cutoff-core
```

| Config Cell | Stage 1 Evidence (`300w`) | Role in Stage 2 |
| :--- | :--- | :--- |
| `$0.75 / 120s` | `S1-34 #7/18`: `+$83.48`, `ROI +6.61%`, `13%/22%`, `DD $6.07`, `ROMAD 13.74` | Ultra-low DD non-Kelly |
| `off / 120s` | `S1-34 #13/18`: `+$88.13`, `ROI +6.35%`, `12%/21%`, `DD $6.07`, `ROMAD 14.51` (**#1 ROMAD**) | Ultra-low DD non-Kelly |
| `$0.75 / 180s` | Bridge cell in `2x3` plateau | Plateau continuity check |
| `off / 180s` | `S1-37 #17/18`: `+$137.81`, `ROI +5.72%`, `13%/35%`, `DD $17.00`, `ROMAD 8.11` | Mid-cutoff non-Kelly |
| `$0.75 / off` | `S1-37 #16/18`: `+$175.04`, `ROI +5.84%`, `11%/37%`, `DD $19.38`, `ROMAD 9.03` | High-Net0 non-Kelly |
| `off / off` | `S1-37 #18/18`: `+$192.02`, `ROI +6.00%`, `9%/34%`, `DD $19.38`, `ROMAD 9.91` | Top clean non-Kelly anchor |

---

### Priority Tier B — Broad Plateaus & Uncertain Challengers (`33` runs, ~`80–90 min` at `-Workers 12`)

#### Block `S2-02-kelly-bankroll-fraction-grid` (`12` configs)
Tests Kelly scaling across starting bankrolls (`$500, $750, $1000`) × fractions (`0.20, 0.25, 0.30, 0.35`) at `KellyHardCap=$300`, `EP=0.8`. Covers `S1-31 #12`, `S1-32 #2,#3`, `S1-33 #8,#9,#13,#14`.

```powershell
pwsh -File scripts/sweep-params.ps1 -InputPath $stage2Files `
  -Bankrolls 500,750,1000 -KellyFractions 0.20,0.25,0.30,0.35 `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-02-kelly-bankroll-fraction-grid
```

*(Note: `$1000, c=0.25` overlaps `S2-01a` and serves as cross-block parity. If `S2-01` confirms `EP=0.7` strictly dominates `EP=0.8` under Kelly, a Stage 3/4 follow-up can test `EP=0.7` on `$500/$750`.)*

#### Block `S2-03b-nonkelly-gamma-var-challengers` (`6` configs across 2 commands)
Tests the high-Net0 but borderline/elevated-Tail non-Kelly challengers (`Gamma=0.04, 0.08` and `VarianceSpreads=false` on `$0.75/off` and `off/off`).

```powershell
# S2-03b1: Gamma 0.04, 0.08 on EntryPrice {0.75, off} x EntryCutoff off (4 configs: S1-37 #4,#6,#10,#12)
pwsh -File scripts/sweep-params.ps1 -InputPath $stage2Files `
  -Gammas 0.04,0.08 -MaxEntryPrices 0.75,off -EntryCutoffs off `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-03b1-nonkelly-gamma

# S2-03b2: VarianceSpreads false on EntryPrice {0.75, off} x EntryCutoff off (2 configs: S1-36 #6,#8)
pwsh -File scripts/sweep-params.ps1 -InputPath $stage2Files `
  -VarianceSpreads false -MaxEntryPrices 0.75,off -EntryCutoffs off `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-03b2-nonkelly-varfalse
```

#### Block `S2-04-nonkelly-alt-sizing` (`9` configs across 4 commands)
Tests non-Kelly sizing variants that performed strongly or showed clean risk profiles in Stage 1 (`S1-23`, `S1-24`, `S1-25`, `S1-30`).

```powershell
# S2-04a: Small-Safe VMax=$25, BaseSize=10sh (2 configs: S1-24 #4,#6 — +$111.52, 3%/27%, ROMAD 12.82)
pwsh -File scripts/sweep-params.ps1 -InputPath $stage2Files `
  -VMax 25 -BaseSize 10 -MaxEntryPrices 0.75,off -EntryCutoffs off `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-04a-small-safe

# S2-04b: Large-Flat VMax=$100, BaseSize=50sh (1 config: S1-23 #6 — +$148.68, +6.64%, 27%/37%)
pwsh -File scripts/sweep-params.ps1 -InputPath $stage2Files `
  -VMax 100 -BaseSize 50 `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-04b-large-flat-50sh

# S2-04c: VMax=$100, BaseSize=20sh (2 configs: S1-25 #4,#6 — +$185.06, +6.21%, 11%/33%, ROMAD 9.55)
pwsh -File scripts/sweep-params.ps1 -InputPath $stage2Files `
  -VMax 100 -BaseSize 20 -MaxEntryPrices 0.75,off -EntryCutoffs off `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-04c-vmax100-20sh

# S2-04d: Leg-1 Constant Notional $18/$25 inside VMax=$100, BaseSize=100sh (4 configs: S1-30 #4,#5,#14,#15)
pwsh -File scripts/sweep-params.ps1 -InputPath $stage2Files `
  -VMax 100 -BaseSize 100 -Leg1MaxNotionals 18000000,25000000 -EntryCutoffs 120,off `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-04d-leg1-const-notional
```

#### Block `S2-05-uncertain-mechanisms` (`6` configs across 4 commands)
Tests uncertain standalone mechanisms that showed promising risk-control or mild gains in Stage 1 (`S1-09`, `S1-13`, `S1-15`, `S1-39`).

```powershell
# S2-05a: Asymmetric HedgeSkewMults 0.25, 0.50 (2 configs: S1-13 #4,#6 — +$61.42 vs $45.99, -13pp tail)
pwsh -File scripts/sweep-params.ps1 -InputPath $stage2Files `
  -HedgeSkewMults 0.25,0.50 `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-05a-hedge-skew

# S2-05b: EntryProb=0.7 + EntryOpenDelay=0s (1 config: S1-09 #1 — +$69.14, +7.25%, 14%/21%)
pwsh -File scripts/sweep-params.ps1 -InputPath $stage2Files `
  -MaxEntryProbs 0.7 -EntryOpenDelays 0 `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-05b-ep07-delay0

# S2-05c: Non-Kelly ToxicEntrySpreads $0.02, $0.04 w/ AdmitCancel=false (2 configs: S1-15 #2,#6)
pwsh -File scripts/sweep-params.ps1 -InputPath $stage2Files `
  -ToxicEntrySpreads 20000,40000 -AdmitCancelOrders false `
  -QueueDecay conservative -Workers 12 -SkipBuild `
  -OutputDir logs/sweeps/stage2/S2-05c-nonkelly-toxic

# S2-05d: MaxCombinedBidMicro=970000 ($0.97) on off/off (1 config: S1-39 #6 — +$180.22, +5.67%, 13%/37%)
pwsh -File scripts/sweep-params.ps1 -InputPath $stage2Files `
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

## 4. Broad End-to-End Roadmap (`Stages 0–8`)

| Stage | Name | Status | Scope, Dataset & Key Gate |
| :--- | :--- | :--- | :--- |
| **Stage 0** | Code & Clean Data | **Done** | `cargo test --workspace`, `data_guard.py --verify-pristine`, `data_verify_gates.py`. `903w` pristine verified; `data/holdout-sealed/` (`60w`) sealed. |
| **Stage 1** | Split A Tournament | **Done** | `42` sweeps (`421` configs) across `350w` union (`5` UTC dates), `QueueDecay=conservative`, `G1–G4=DEFERRED`. Dashboard at [index.html](explanations/stage1-dashboard/index.html). |
| **Stage 2** | **Holdback Validation** | **Next (Locked)** | Run Tier A (`15`) + Tier B (`33`) frozen configs on all `553` unseen windows ([stage1-unseen-553w.txt](stage1-unseen-553w.txt), `7` UTC dates, `0%` overlap) via `-InputPath`. Narrow to `2–5` finalists. |
| **Stage 3** | Full Chronological Confirmation | **Broad Plan** | Replay `2–5` Stage 2 finalists across all `903` pristine windows (`11` contiguous UTC dates `Nov 28–Dec 08`) with `G1–G6` active, `score_sweep.py`, `MaxDD <= 25%`, `70/30` retention `>= 50%`, day-clustered `CI95`, and plateau-center selection (`1–2` candidates). |
| **Stage 4** | Targeted Mechanism Ablation | **Broad Plan** | Single-variable ablation vs the Stage 3 winner (only unresolved high-value interactions: e.g., `HedgeSkew=0.25`, `EP=0.7` on `$500/$750` Kelly, or standalone `--order-notional-usd` if still needed) under pre-registered rules. |
| **Stage 5** | Candidate Freeze & `Twin 2` Latency Stress | **Broad Plan** | Freeze single candidate + commit hash. Replay at `40ms / 100ms / 250ms` (`--latency-ms`) across full clean corpus; require `100ms` net `> $0` and retention `>= 50%` of `40ms`. Optionally add seeded WS/REST jitter in `fifo_book.rs`. |
| **Stage 6** | Pre-Registered Clean OOS (`Protocol Stage 2`) | **Broad Plan (Needs Fresh Data)** | Capture `>= 300` **newly recorded** pristine windows across `>= 3` new UTC dates **after** Stage 5 freeze (because Stage 2 consumes all `553w`). Single-shot evaluation (`Net > $0`, `Day CI95 lower > $0`, `100ms` retention `>= 50%`, `MaxDD < 25%`, `WorstWin` bound calibrated to sizing tier, `0` failed flattens / diffs). Sealed `data/holdout-sealed/` (`60w`) stays locked unless formally unlocked. |
| **Stage 7** | `Live-Readiness Tier 2` & Relayer Prep | **Broad Plan** | Live paper (`poly-as lifecycle --source live`) + `exec --mode dry-run` (`wire <= 100ms`, `0` clock-drift, signing, or reconciliation diffs). Engineering prerequisite before Stage 8: replace preview-only `RelayerClient::submit_merge` `"calldataPreview"` with signed ABI-encoded relayer merge transactions. |
| **Stage 8** | Operator Approval & `Canary Live` | **Broad Plan (Hard-Gated)** | Sync `DEFAULTS.json` across all consumers (`AGENTS.md` §10), obtain explicit human sign-off, lift the `canary-live` latch in [exec_cmd.rs](../crates/cli/src/exec_cmd.rs), and run under `<= $25` capital cap with live monitoring. |
