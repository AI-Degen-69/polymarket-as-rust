# Stage 1 Split A Tournament — Persistent Directional Ledger

Append-only log of `300w` stratified Split A sweeps (`seed=42`, `primary`, chronological order, forward windows omitted, `G1-G4=DEFERRED`, `QueueDecay=conservative`).
Materiality bar: `>= +$0.03/w` (`~$9.00` on `300w`) unless reducing `G5` Drag/Tail by `>= 5pp` without hurting Net0.

## Related Files & Parameter References
- **Official Parameter Reference & Defaults:** [docs/operations/sweep-param-reference.md](../../../docs/operations/sweep-param-reference.md) | [DEFAULTS.json](../../../DEFAULTS.json)
- **Sweep Checklist:** [sweep-roadmap-checklist.md](sweep-roadmap-checklist.md) | **Promotion Checklist:** [promotion-roadmap-checklist.md](../promotion-roadmap-checklist.md)
- **Staged Queues & Status:** [stage1-queue-wave1.json](stage1-queue-wave1.json) ([status](stage1-queue-wave1-status.json)) | [stage1-queue-wave2.json](stage1-queue-wave2.json) ([status](stage1-queue-wave2-status.json))
- **Machine-Readable Archives:** [stage1-directional-ledger.jsonl](stage1-directional-ledger.jsonl) | [sweep-ledger.json](../sweep-ledger.json)

## S1-01-kelly-bankroll-x-fraction

- **Completed UTC:** `2026-12-07T04:47:41Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-01-kelly-bankroll-x-fraction_07-12_04-25-14Z`
- **Sample:** `285w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`, `KellyHardCap=$300`, `KellySliceAlpha=0.2`
- **DEFAULTS Baseline Ref (`S1-01-kelly-bankroll-x-fraction`):** `Net0=$+63.16` (`$+0.2216/w`), `ROI=5.3%`, `Drag=27.0%/38.0%`
- **Notes:** DEFAULTS baseline (off) + 3x4 Kelly bankroll x kelly_fraction grid

| Rank | Config | Bankroll | Kelly c | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict | End Equity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #11/13 | large ($1000) | 0.25 | $+111.01 | $+0.3895 | +0.1679 | +4.10% | 57%/66% | 100% | SCREENING | $1111.01 |
| 2 | #12/13 | large ($1000) | 0.35 | $+108.54 | $+0.3808 | +0.1592 | +3.35% | 60%/71% | 100% | SCREENING | $1108.54 |
| 3 | #13/13 | large ($1000) | 0.5 | $+95.52 | $+0.3352 | +0.1135 | +2.58% | 60%/77% | 100% | SCREENING | $1095.52 |
| 4 | #9/13 | medium ($500) | 0.5 | $+68.25 | $+0.2395 | +0.0179 | +2.56% | 67%/77% | 100% | SCREENING | $568.25 |
| 5 | #1/13 | off | off | $+63.16 | $+0.2216 | +0.0000 | +5.30% | 27%/38% | n/a | SCREENING | n/a |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `bankrolls` | off, small, medium, large | off: $+0.222/w; small: $+0.037/w; medium: $+0.186/w; large: $+0.318/w | peaks at highest | large | MATERIAL (>= +$0.03/w) | `large` |
| `kelly_fractions` | off, 0.15, 0.25, 0.35, 0.5 | off: $+0.222/w; 0.15: $+0.094/w; 0.25: $+0.179/w; 0.35: $+0.226/w; 0.5: $+0.222/w | peaked at 0.35 (interior) | off, 0.35, 0.5 | NON-MATERIAL (< $0.03/w noise) | `keep default (off)` |

## S1-02-kelly-slice-alpha-010

- **Completed UTC:** `2026-12-07T04:58:22Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-02-kelly-slice-alpha-010_07-12_04-47-53Z`
- **Sample:** `285w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`, `KellyHardCap=$300`, `KellySliceAlpha=0.1`
- **DEFAULTS Baseline Ref (`S1-01-kelly-bankroll-x-fraction`):** `Net0=$+63.16` (`$+0.2216/w`), `ROI=5.3%`, `Drag=27.0%/38.0%`
- **Notes:** Kelly slice alpha 0.10 across small/medium/large x 0.25/0.35

| Rank | Config | Bankroll | Kelly c | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict | End Equity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #6/6 | large ($1000) | 0.35 | $+59.42 | $+0.2085 | -0.0131 | +2.82% | 64%/72% | 100% | SCREENING | $1059.42 |
| 2 | #5/6 | large ($1000) | 0.25 | $+54.68 | $+0.1919 | -0.0298 | +3.05% | 62%/69% | 100% | SCREENING | $1054.68 |
| 3 | #4/6 | medium ($500) | 0.35 | $+48.90 | $+0.1716 | -0.0500 | +3.21% | 59%/68% | 100% | SCREENING | $548.90 |
| 4 | #3/6 | medium ($500) | 0.25 | $+24.14 | $+0.0847 | -0.1369 | +2.10% | 65%/75% | 100% | SCREENING | $524.14 |
| 5 | #2/6 | small ($100) | 0.35 | $+20.21 | $+0.0709 | -0.1507 | +3.55% | 40%/51% | 100% | SCREENING | $120.21 |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `bankrolls` | small, medium, large | small: $+0.040/w; medium: $+0.128/w; large: $+0.200/w | higher improves | large | NON-MATERIAL (< $0.03/w noise) | `keep default (off)` |
| `kelly_fractions` | 0.25, 0.35 | 0.25: $+0.095/w; 0.35: $+0.150/w | higher/enabling improves | 0.35 | NON-MATERIAL (< $0.03/w noise) | `keep default (off)` |

## S1-03-kelly-slice-alpha-035

- **Completed UTC:** `2026-12-07T05:09:34Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-03-kelly-slice-alpha-035_07-12_04-58-44Z`
- **Sample:** `295w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`, `KellyHardCap=$300`, `KellySliceAlpha=0.35`
- **DEFAULTS Baseline Ref (`S1-01-kelly-bankroll-x-fraction`):** `Net0=$+63.16` (`$+0.2216/w`), `ROI=5.3%`, `Drag=27.0%/38.0%`
- **Notes:** Kelly slice alpha 0.35 across small/medium/large x 0.25/0.35

| Rank | Config | Bankroll | Kelly c | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict | End Equity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #5/6 | large ($1000) | 0.25 | $+112.72 | $+0.3821 | +0.1605 | +3.05% | 62%/75% | 100% | SCREENING | $1112.72 |
| 2 | #3/6 | medium ($500) | 0.25 | $+95.70 | $+0.3244 | +0.1028 | +3.79% | 58%/68% | 100% | SCREENING | $595.70 |
| 3 | #4/6 | medium ($500) | 0.35 | $+30.80 | $+0.1044 | -0.1172 | +1.02% | 76%/90% | 100% | SCREENING | $530.80 |
| 4 | #6/6 | large ($1000) | 0.35 | $+29.12 | $+0.0987 | -0.1229 | +0.89% | 61%/89% | 100% | SCREENING | $1029.12 |
| 5 | #2/6 | small ($100) | 0.35 | $+18.64 | $+0.0632 | -0.1584 | +1.64% | 71%/82% | 100% | SCREENING | $118.64 |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `bankrolls` | small, medium, large | small: $+0.063/w; medium: $+0.214/w; large: $+0.240/w | higher improves | large | NON-MATERIAL (< $0.03/w noise) | `keep default (off)` |
| `kelly_fractions` | 0.25, 0.35 | 0.25: $+0.256/w; 0.35: $+0.089/w | lower/disabling improves | 0.25 | MATERIAL (>= +$0.03/w) | `0.25` |

## S1-04-kelly-hardcap-100

- **Completed UTC:** `2026-12-07T05:20:49Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-04-kelly-hardcap-100_07-12_05-09-56Z`
- **Sample:** `295w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`, `KellyHardCap=$100`, `KellySliceAlpha=0.2`
- **DEFAULTS Baseline Ref (`S1-01-kelly-bankroll-x-fraction`):** `Net0=$+63.16` (`$+0.2216/w`), `ROI=5.3%`, `Drag=27.0%/38.0%`
- **Notes:** Kelly hard cap $100 across medium/large x 0.25/0.35/0.50

| Rank | Config | Bankroll | Kelly c | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict | End Equity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #3/6 | medium ($500) | 0.5 | $+73.18 | $+0.2481 | +0.0265 | +3.46% | 49%/61% | 100% | SCREENING | $573.18 |
| 2 | #4/6 | large ($1000) | 0.25 | $+73.18 | $+0.2481 | +0.0265 | +3.46% | 49%/61% | 100% | SCREENING | $1073.18 |
| 3 | #5/6 | large ($1000) | 0.35 | $+73.18 | $+0.2481 | +0.0265 | +3.46% | 49%/61% | 100% | SCREENING | $1073.18 |
| 4 | #6/6 | large ($1000) | 0.5 | $+73.18 | $+0.2481 | +0.0265 | +3.46% | 49%/61% | 100% | SCREENING | $1073.18 |
| 5 | #2/6 | medium ($500) | 0.35 | $+53.34 | $+0.1808 | -0.0408 | +2.65% | 60%/70% | 100% | SCREENING | $553.34 |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `bankrolls` | medium, large | medium: $+0.191/w; large: $+0.248/w | higher/enabling improves | large | NON-MATERIAL (< $0.03/w noise) | `keep default (off)` |
| `kelly_fractions` | 0.25, 0.35, 0.5 | 0.25: $+0.196/w; 0.35: $+0.214/w; 0.5: $+0.248/w | higher improves | 0.5 | NON-MATERIAL (< $0.03/w noise) | `keep default (off)` |

## S1-05-kelly-hardcap-600

- **Completed UTC:** `2026-12-07T05:31:28Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-05-kelly-hardcap-600_07-12_05-21-18Z`
- **Sample:** `295w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`, `KellyHardCap=$600`, `KellySliceAlpha=0.2`
- **DEFAULTS Baseline Ref (`S1-01-kelly-bankroll-x-fraction`):** `Net0=$+63.16` (`$+0.2216/w`), `ROI=5.3%`, `Drag=27.0%/38.0%`
- **Notes:** Kelly hard cap $600 across medium/large x 0.25/0.35/0.50

| Rank | Config | Bankroll | Kelly c | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict | End Equity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #6/6 | large ($1000) | 0.5 | $+134.26 | $+0.4551 | +0.2335 | +3.46% | 59%/73% | 100% | SCREENING | $1134.26 |
| 2 | #4/6 | large ($1000) | 0.25 | $+110.99 | $+0.3762 | +0.1546 | +4.10% | 57%/66% | 100% | SCREENING | $1110.99 |
| 3 | #5/6 | large ($1000) | 0.35 | $+105.82 | $+0.3587 | +0.1371 | +3.20% | 63%/74% | 100% | SCREENING | $1105.82 |
| 4 | #3/6 | medium ($500) | 0.5 | $+68.24 | $+0.2313 | +0.0097 | +2.56% | 67%/77% | 100% | SCREENING | $568.24 |
| 5 | #2/6 | medium ($500) | 0.35 | $+51.89 | $+0.1759 | -0.0457 | +2.42% | 68%/76% | 100% | SCREENING | $551.89 |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `bankrolls` | medium, large | medium: $+0.180/w; large: $+0.397/w | higher/enabling improves | large | MATERIAL (>= +$0.03/w) | `large` |
| `kelly_fractions` | 0.25, 0.35, 0.5 | 0.25: $+0.255/w; 0.35: $+0.267/w; 0.5: $+0.343/w | higher improves | 0.5 | MATERIAL (>= +$0.03/w) | `0.5` |

## S1-06-gamma-x-variance

- **Completed UTC:** `2026-12-07T05:47:45Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-06-gamma-x-variance_07-12_05-31-58Z`
- **Sample:** `295w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-06-gamma-x-variance`):** `Net0=$+63.15` (`$+0.2141/w`), `ROI=5.3%`, `Drag=27.0%/38.0%`
- **Notes:** CARA gamma x variance spread (5x2)

| Rank | Config | Gamma | Variance | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #9/10 | 0.25 | false | $+127.42 | $+0.4319 | +0.2179 | +3.70% | 44%/60% | 100% | SCREENING |
| 2 | #5/10 | 0.12 | false | $+111.41 | $+0.3777 | +0.1636 | +3.29% | 49%/64% | 100% | SCREENING |
| 3 | #7/10 | 0.18 | false | $+109.41 | $+0.3709 | +0.1568 | +3.21% | 49%/65% | 100% | SCREENING |
| 4 | #3/10 | 0.08 | false | $+107.58 | $+0.3647 | +0.1506 | +3.18% | 51%/66% | 100% | SCREENING |
| 5 | #2/10 | 0.04 | true | $+102.37 | $+0.3470 | +0.1329 | +3.98% | 40%/55% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `gamma` | 0.04, 0.08, 0.12, 0.18, 0.25 | 0.04: $+0.340/w; 0.08: $+0.344/w; 0.12: $+0.296/w; 0.18: $+0.243/w; 0.25: $+0.246/w | lower improves | 0.04, 0.08 | MATERIAL (>= +$0.03/w) | `0.04, 0.08` |
| `var_spreads` | false, true | false: $+0.376/w; true: $+0.212/w | lower/disabling improves | false | MATERIAL (>= +$0.03/w) | `false` |

## S1-07-spread-floor-hysteresis

- **Completed UTC:** `2026-12-07T06:07:04Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-07-spread-floor-hysteresis_07-12_05-47-50Z`
- **Sample:** `295w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-07-spread-floor-hysteresis`):** `Net0=$+63.15` (`$+0.2141/w`), `ROI=5.3%`, `Drag=27.0%/38.0%`
- **Notes:** MinSpreadTicks x FeeSpreadFloors x HysteresisTickBuffers (2x2x4)

| Rank | Config | Min Ticks | Fee Floor | Hysteresis | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #1/16 | 1 | false | 0.1 | $+63.15 | $+0.2141 | -0.0000 | +5.30% | 27%/38% | 100% | SCREENING |
| 2 | #2/16 | 1 | false | 0.25 | $+63.15 | $+0.2141 | -0.0000 | +5.30% | 27%/38% | 100% | SCREENING |
| 3 | #3/16 | 1 | false | 0.5 | $+63.15 | $+0.2141 | -0.0000 | +5.30% | 27%/38% | 100% | SCREENING |
| 4 | #4/16 | 1 | false | 1 | $+63.15 | $+0.2141 | -0.0000 | +5.30% | 27%/38% | 100% | SCREENING |
| 5 | #5/16 | 1 | true | 0.1 | $+63.15 | $+0.2141 | -0.0000 | +5.30% | 27%/38% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `min_ticks` | 1, 2 | 1: $+0.214/w; 2: $+0.214/w | flat / mixed (within noise) | 1, 2 | NON-MATERIAL (< $0.03/w noise) | `keep default (1)` |
| `fee_spread_floors` | false, true | false: $+0.214/w; true: $+0.214/w | flat / mixed (within noise) | false, true | NON-MATERIAL (< $0.03/w noise) | `keep default (false)` |
| `hysteresis_tick_buffers` | 0.1, 0.25, 0.5, 1 | 0.1: $+0.214/w; 0.25: $+0.214/w; 0.5: $+0.214/w; 1: $+0.214/w | flat / mixed (within noise) | 0.1, 0.25, 0.5, 1 | NON-MATERIAL (< $0.03/w noise) | `keep default (0.25)` |

## S1-08-entry-price-x-cutoff

- **Completed UTC:** `2026-12-07T06:35:19Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-08-entry-price-x-cutoff_07-12_06-07-40Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-08-entry-price-x-cutoff`):** `Net0=$+57.59` (`$+0.1920/w`), `ROI=4.8%`, `Drag=29.0%/41.0%`
- **Notes:** MaxEntryPrices x EntryCutoffs (5x4)

| Rank | Config | Entry Price | Entry Cut | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #20/20 | off | off | $+185.65 | $+0.6188 | +0.4269 | +5.69% | 17%/38% | 100% | SCREENING |
| 2 | #16/20 | $0.75 | off | $+181.62 | $+0.6054 | +0.4134 | +6.00% | 15%/36% | 100% | SCREENING |
| 3 | #12/20 | $0.65 | off | $+132.43 | $+0.4414 | +0.2495 | +4.82% | 24%/48% | 100% | SCREENING |
| 4 | #19/20 | off | 180s | $+127.72 | $+0.4257 | +0.2338 | +5.09% | 25%/41% | 100% | SCREENING |
| 5 | #15/20 | $0.75 | 180s | $+125.51 | $+0.4184 | +0.2264 | +5.43% | 23%/39% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `max_entry_prices` | off, 0.45, 0.55, 0.65, 0.75 | off: $+0.332/w; 0.45: $+0.166/w; 0.55: $+0.240/w; 0.65: $+0.265/w; 0.75: $+0.342/w | peaks at highest | off, 0.75 | MATERIAL (>= +$0.03/w) | `off, 0.75` |
| `entry_cutoffs` | off, 60, 120, 180 | off: $+0.465/w; 60: $+0.087/w; 120: $+0.186/w; 180: $+0.338/w | peaks at lowest / off | off | MATERIAL (>= +$0.03/w) | `off` |

## S1-09-entry-prob-x-delay

- **Completed UTC:** `2026-12-07T06:55:30Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-09-entry-prob-x-delay_07-12_06-35-24Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-09-entry-prob-x-delay`):** `Net0=$+63.54` (`$+0.2118/w`), `ROI=5.2%`, `Drag=26.0%/38.0%`
- **Notes:** MaxEntryProbs x EntryOpenDelays (4x4)

| Rank | Config | Entry Prob | Entry Delay | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #1/16 | 0.7 | 0s | $+69.14 | $+0.2305 | +0.0187 | +7.25% | 14%/21% | 100% | SCREENING |
| 2 | #13/16 | off | 0s | $+66.52 | $+0.2217 | +0.0099 | +4.42% | 31%/41% | 100% | SCREENING |
| 3 | #9/16 | 0.9 | 0s | $+64.92 | $+0.2164 | +0.0046 | +4.45% | 28%/41% | 100% | SCREENING |
| 4 | #5/16 | 0.8 | 0s | $+63.54 | $+0.2118 | +0.0000 | +5.20% | 26%/38% | 100% | SCREENING |
| 5 | #2/16 | 0.7 | 15s | $+61.62 | $+0.2054 | -0.0064 | +6.60% | 19%/27% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `max_entry_probs` | off, 0.7, 0.8, 0.9 | off: $+0.195/w; 0.7: $+0.202/w; 0.8: $+0.183/w; 0.9: $+0.190/w | peaked at 0.7 (interior) | off, 0.7, 0.8, 0.9 | RISK/TAIL CONTROL (-14pp drag) | `off, 0.7, 0.8, 0.9` |
| `entry_delays` | 0, 15, 30, 45 | 0: $+0.220/w; 15: $+0.200/w; 30: $+0.173/w; 45: $+0.176/w | lower improves | 0, 15 | NON-MATERIAL (< $0.03/w noise) | `keep default (15)` |

## S1-10-cross-loss-1d

- **Completed UTC:** `2026-12-07T07:03:23Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-10-cross-loss-1d_07-12_06-55-37Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-10-cross-loss-1d`):** `Net0=$+61.38` (`$+0.2046/w`), `ROI=5.41%`, `Drag=37.0%/42.0%`
- **Notes:** MaxCrossTickLossMicros 1D sweep (5 points)

| Rank | Config | Cross Loss | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #3/5 | $0.04 | $+61.38 | $+0.2046 | +0.0000 | +5.41% | 37%/42% | 100% | SCREENING |
| 2 | #4/5 | $0.08 | $+57.59 | $+0.1920 | -0.0126 | +4.80% | 29%/41% | 100% | SCREENING |
| 3 | #5/5 | $0.12 | $+53.41 | $+0.1780 | -0.0266 | +4.16% | 24%/45% | 100% | SCREENING |
| 4 | #2/5 | off | $+53.30 | $+0.1777 | -0.0269 | +5.39% | 53%/57% | 100% | SCREENING |
| 5 | #1/5 | off | $+39.92 | $+0.1331 | -0.0715 | +2.90% | 9%/57% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `cross_losses` | off, 40000, 80000, 120000 | off: $+0.155/w; 40000: $+0.205/w; 80000: $+0.192/w; 120000: $+0.178/w | peaked at 40000 (interior) | 40000, 80000 | NON-MATERIAL (< $0.03/w noise) | `keep default (80000)` |

## S1-11-lead-lag-thresh-x-window

- **Completed UTC:** `2026-12-07T07:24:50Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-11-lead-lag-thresh-x-window_07-12_07-03-44Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-11-lead-lag-thresh-x-window`):** `Net0=$+64.04` (`$+0.2135/w`), `ROI=4.99%`, `Drag=24.0%/33.0%`
- **Notes:** LeadLagThresholds x LeadLagWindows (4x4)

| Rank | Config | Threshold | Window Ms | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #10/16 | $0.015 | 500 | $+64.04 | $+0.2135 | -0.0000 | +4.99% | 24%/33% | 50% | SCREENING |
| 2 | #4/16 | $0.008 | 2000 | $+47.68 | $+0.1589 | -0.0545 | +5.00% | 25%/46% | 100% | SCREENING |
| 3 | #11/16 | $0.015 | 1000 | $+45.99 | $+0.1533 | -0.0602 | +3.81% | 40%/52% | 100% | SCREENING |
| 4 | #6/16 | $0.012 | 500 | $+42.80 | $+0.1427 | -0.0708 | +3.76% | 42%/58% | 75% | SCREENING |
| 5 | #7/16 | $0.012 | 1000 | $+40.75 | $+0.1358 | -0.0776 | +4.23% | 34%/50% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `ll_thresholds` | 0.008, 0.012, 0.015, 0.025 | 0.008: $+0.082/w; 0.012: $+0.061/w; 0.015: $+0.106/w; 0.025: $-0.018/w | peaked at 0.015 (interior) | 0.015 | NON-MATERIAL (< $0.03/w noise) | `keep default (0.015)` |
| `ll_windows` | 0, 500, 1000, 2000 | 0: $-0.113/w; 500: $+0.116/w; 1000: $+0.120/w; 2000: $+0.108/w | peaked at 1000 (interior) | 500, 1000, 2000 | NON-MATERIAL (< $0.03/w noise) | `keep default (1000)` |

## S1-12-lead-lag-cooldown-x-dir

- **Completed UTC:** `2026-12-07T07:36:02Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-12-lead-lag-cooldown-x-dir_07-12_07-24-59Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-12-lead-lag-cooldown-x-dir`):** `Net0=$+45.99` (`$+0.1533/w`), `ROI=3.81%`, `Drag=40.0%/52.0%`
- **Notes:** LeadLagCooldowns x LeadLagDirectionals (4x2)

| Rank | Config | Cooldown Ms | Direction | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #6/8 | 1000 | true | $+45.99 | $+0.1533 | +0.0000 | +3.81% | 40%/52% | 67% | SCREENING |
| 2 | #4/8 | 500 | true | $+43.50 | $+0.1450 | -0.0083 | +2.94% | 41%/56% | 67% | SCREENING |
| 3 | #2/8 | 0 | true | $+21.13 | $+0.0704 | -0.0829 | +1.06% | 58%/81% | 50% | SCREENING |
| 4 | #8/8 | 2000 | true | $+3.24 | $+0.0108 | -0.1425 | +0.50% | 61%/94% | 50% | SCREENING |
| 5 | #5/8 | 1000 | false | $-3.45 | $-0.0115 | -0.1648 | -0.69% | 87%/108% | 33% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `ll_cooldowns` | 0, 500, 1000, 2000 | 0: $-0.019/w; 500: $+0.016/w; 1000: $+0.071/w; 2000: $-0.006/w | peaked at 1000 (interior) | 1000 | NON-MATERIAL (< $0.03/w noise) | `keep default (1000)` |
| `ll_directionals` | false, true | false: $-0.064/w; true: $+0.095/w | higher/enabling improves | true | NON-MATERIAL (< $0.03/w noise) | `keep default (true)` |

## S1-13-hedge-skew-x-cap-t1

- **Completed UTC:** `2026-12-07T07:53:33Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-13-hedge-skew-x-cap-t1_07-12_07-36-08Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-13-hedge-skew-x-cap-t1`):** `Net0=$+45.99` (`$+0.1533/w`), `ROI=3.81%`, `Drag=40.0%/52.0%`
- **Notes:** HedgeSkewMults x CapTier1Hedges (5x2)

| Rank | Config | Hedge Skew | Tier 1 Cap | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #4/10 | 0.25 | true | $+61.42 | $+0.2047 | +0.0514 | +5.56% | 32%/39% | 100% | SCREENING |
| 2 | #3/10 | 0.25 | false | $+49.56 | $+0.1652 | +0.0119 | +3.26% | 46%/60% | 100% | SCREENING |
| 3 | #6/10 | 0.5 | true | $+49.34 | $+0.1645 | +0.0112 | +4.18% | 37%/50% | 100% | SCREENING |
| 4 | #8/10 | 0.75 | true | $+46.64 | $+0.1555 | +0.0022 | +3.79% | 39%/52% | 100% | SCREENING |
| 5 | #7/10 | 0.75 | false | $+46.43 | $+0.1548 | +0.0015 | +2.61% | 48%/68% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `hedge_skews` | 0, 0.25, 0.5, 0.75, 1 | 0: $+0.114/w; 0.25: $+0.185/w; 0.5: $+0.148/w; 0.75: $+0.155/w; 1: $+0.150/w | peaked at 0.25 (interior) | 0.25 | MATERIAL (>= +$0.03/w) | `0.25` |
| `cap_tier1` | false, true | false: $+0.139/w; true: $+0.161/w | higher/enabling improves | true | NON-MATERIAL (< $0.03/w noise) | `keep default (true)` |

## S1-14-tier1-trigger-1d

- **Completed UTC:** `2026-12-07T08:01:09Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-14-tier1-trigger-1d_07-12_07-53-43Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-14-tier1-trigger-1d`):** `Net0=$+45.99` (`$+0.1533/w`), `ROI=3.81%`, `Drag=40.0%/52.0%`
- **Notes:** Tier1HedgeTriggers 1D sweep (4 points)

| Rank | Config | T1 Trigger | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #1/4 | off | $+45.99 | $+0.1533 | +0.0000 | +3.81% | 40%/52% | 100% | SCREENING |
| 2 | #3/4 | $0.65 | $+29.55 | $+0.0985 | -0.0548 | +2.21% | 8%/66% | 100% | SCREENING |
| 3 | #4/4 | $0.75 | $+28.78 | $+0.0959 | -0.0574 | +2.23% | 13%/66% | 100% | SCREENING |
| 4 | #2/4 | $0.55 | $+27.95 | $+0.0932 | -0.0601 | +2.06% | 12%/66% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `t1_triggers` | off, 0.55, 0.65, 0.75 | off: $+0.153/w; 0.55: $+0.093/w; 0.65: $+0.099/w; 0.75: $+0.096/w | lower improves | off | NON-MATERIAL (< $0.03/w noise) | `keep default (off)` |

## S1-15-toxic-spread-x-admit

- **Completed UTC:** `2026-12-07T08:11:27Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-15-toxic-spread-x-admit_07-12_08-01-29Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-15-toxic-spread-x-admit`):** `Net0=$+45.99` (`$+0.1533/w`), `ROI=3.81%`, `Drag=40.0%/52.0%`
- **Notes:** ToxicEntrySpreads x AdmitCancelOrders (off collapses admit)

| Rank | Config | Toxic Spr | Admit Cxl | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #6/7 | $0.04 | false | $+52.84 | $+0.1761 | +0.0228 | +4.56% | 30%/43% | 100% | SCREENING |
| 2 | #2/7 | $0.02 | false | $+52.22 | $+0.1741 | +0.0208 | +4.92% | 35%/47% | 100% | SCREENING |
| 3 | #1/7 | off | false | $+45.99 | $+0.1533 | +0.0000 | +3.81% | 40%/52% | 100% | SCREENING |
| 4 | #4/7 | $0.03 | false | $+40.13 | $+0.1338 | -0.0195 | +3.62% | 34%/49% | 100% | SCREENING |
| 5 | #3/7 | $0.02 | true | $+31.73 | $+0.1058 | -0.0475 | +3.91% | 36%/45% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `toxic_entry_spreads` | off, 20000, 30000, 40000 | off: $+0.153/w; 20000: $+0.140/w; 30000: $+0.105/w; 40000: $+0.139/w | peaks at lowest / off | off, 20000, 40000 | NON-MATERIAL (< $0.03/w noise) | `keep default (off)` |
| `admit_cancel_orders` | false, true | false: $+0.159/w; true: $+0.095/w | lower/disabling improves | false | RISK/TAIL CONTROL (-5pp drag) | `false` |

## S1-16-toxic-usdflow-x-window

- **Completed UTC:** `2026-12-07T08:29:00Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-16-toxic-usdflow-x-window_07-12_08-12-06Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-16-toxic-usdflow-x-window`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** ToxicEntryUsdFlows x ToxicEntryFlowWindows (off collapses window)

| Rank | Config | Toxic USD | Toxic Win | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #5/10 | $100 | 2000 | $+54.92 | $+0.1831 | +0.0066 | +4.70% | 37%/47% | 100% | SCREENING |
| 2 | #1/10 | off | 5000 | $+52.95 | $+0.1765 | +0.0000 | +4.43% | 37%/49% | 100% | SCREENING |
| 3 | #8/10 | $150 | 2000 | $+52.12 | $+0.1737 | -0.0028 | +4.68% | 38%/49% | 100% | SCREENING |
| 4 | #3/10 | $50 | 5000 | $+44.87 | $+0.1496 | -0.0269 | +4.54% | 40%/47% | 100% | SCREENING |
| 5 | #9/10 | $150 | 5000 | $+43.42 | $+0.1447 | -0.0318 | +3.91% | 39%/51% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `toxic_entry_usd_flows` | off, 50000000, 100000000, 150000000 | off: $+0.176/w; 50000000: $+0.119/w; 100000000: $+0.128/w; 150000000: $+0.150/w | peaks at lowest / off | off | NON-MATERIAL (< $0.03/w noise) | `keep default (off)` |
| `toxic_entry_flow_windows` | 2000, 5000, 10000 | 2000: $+0.163/w; 5000: $+0.141/w; 10000: $+0.105/w | lower improves | 2000 | NON-MATERIAL (< $0.03/w noise) | `keep default (5000)` |

## S1-17-toxic-flattol-x-leg1cap

- **Completed UTC:** `2026-12-07T08:46:32Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-17-toxic-flattol-x-leg1cap_07-12_08-29-10Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-17-toxic-flattol-x-leg1cap`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** ToxicEntrySpreads (off/30000) x ToxicEntryFlatTols x Leg1MaxNotionals

| Rank | Config | Toxic Spr | Flat Tol | Leg1 Cap | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #1/12 | off | 0sh | off | $+52.95 | $+0.1765 | +0.0000 | +4.43% | 37%/49% | 100% | SCREENING |
| 2 | #9/12 | $0.03 | 1sh | off | $+52.65 | $+0.1755 | -0.0010 | +4.77% | 31%/40% | 100% | SCREENING |
| 3 | #4/12 | off | 0sh | $12 | $+52.01 | $+0.1734 | -0.0031 | +4.41% | 38%/49% | 100% | SCREENING |
| 4 | #10/12 | $0.03 | 1sh | $8 | $+51.98 | $+0.1733 | -0.0032 | +5.20% | 29%/38% | 100% | SCREENING |
| 5 | #12/12 | $0.03 | 1sh | $12 | $+51.76 | $+0.1725 | -0.0040 | +4.75% | 32%/41% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `toxic_entry_spreads` | off, 30000 | off: $+0.169/w; 30000: $+0.164/w | flat / mixed (within noise) | off, 30000 | NON-MATERIAL (< $0.03/w noise) | `keep default (off)` |
| `toxic_entry_flat_tols` | 0sh, 1sh | 0sh: $+0.162/w; 1sh: $+0.173/w | flat / mixed (within noise) | 0sh, 1sh | RISK/TAIL CONTROL (-9pp drag) | `0sh, 1sh` |
| `leg1_max_notionals` | off, 8000000, 10000000, 12000000 | off: $+0.170/w; 8000000: $+0.163/w; 10000000: $+0.163/w; 12000000: $+0.167/w | flat / mixed (within noise) | off, 8000000, 10000000, 12000000 | NON-MATERIAL (< $0.03/w noise) | `keep default (off)` |

## S1-18-leg2-profit-cross

- **Completed UTC:** `2026-12-07T09:14:22Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-18-leg2-profit-cross_07-12_08-46-50Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-18-leg2-profit-cross`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** Leg2ProfitCrossEdges x Modes x MaxTaus (off collapses mode+tau)

| Rank | Config | L2 Edge | L2 Mode | L2 Tau | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #1/19 | off | on-crosses-book | off | $+52.95 | $+0.1765 | +0.0000 | +4.43% | 37%/49% | 100% | SCREENING |
| 2 | #15/19 | $0.04 | on-crosses-book | 60s | $+52.28 | $+0.1743 | -0.0022 | +4.37% | 39%/50% | 100% | SCREENING |
| 3 | #18/19 | $0.04 | always | 60s | $+52.28 | $+0.1743 | -0.0022 | +4.37% | 39%/50% | 100% | SCREENING |
| 4 | #3/19 | $0.01 | on-crosses-book | 60s | $+49.60 | $+0.1653 | -0.0112 | +4.15% | 41%/52% | 100% | SCREENING |
| 5 | #12/19 | $0.02 | always | 60s | $+49.60 | $+0.1653 | -0.0112 | +4.15% | 41%/52% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `leg2_profit_cross_edges` | off, 10000, 20000, 40000 | off: $+0.176/w; 10000: $+0.103/w; 20000: $+0.104/w; 40000: $+0.114/w | lower improves | off | NON-MATERIAL (< $0.03/w noise) | `keep default (off)` |
| `leg2_profit_cross_modes` | on-crosses-book, always | on-crosses-book: $+0.114/w; always: $+0.107/w | flat / mixed (within noise) | on-crosses-book, always | NON-MATERIAL (< $0.03/w noise) | `keep default (on-crosses-book)` |
| `leg2_profit_cross_max_taus` | off, 60, 120 | off: $+0.032/w; 60: $+0.168/w; 120: $+0.145/w | peaked at 60 (interior) | 60 | MATERIAL (>= +$0.03/w) | `60` |

## S1-19-kelly-x-gamma

- **Completed UTC:** `2026-12-07T09:30:41Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-19-kelly-x-gamma_07-12_09-14-37Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`, `KellyHardCap=$300`, `KellySliceAlpha=0.2`
- **DEFAULTS Baseline Ref (`S1-18-leg2-profit-cross`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** Coupled Kelly (medium x 0.25/0.35) x CARA gamma (2x5)

| Rank | Config | Gamma | Bankroll | Kelly c | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict | End Equity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #6/10 | 0.12 | medium ($500) | 0.35 | $+120.97 | $+0.4032 | +0.2267 | +6.08% | 39%/47% | 67% | SCREENING | $620.97 |
| 2 | #5/10 | 0.12 | medium ($500) | 0.25 | $+70.35 | $+0.2345 | +0.0580 | +4.34% | 46%/54% | 67% | SCREENING | $570.35 |
| 3 | #3/10 | 0.08 | medium ($500) | 0.25 | $+53.36 | $+0.1779 | +0.0014 | +1.81% | 59%/81% | 100% | SCREENING | $553.36 |
| 4 | #1/10 | 0.04 | medium ($500) | 0.25 | $+32.73 | $+0.1091 | -0.0674 | +1.46% | 56%/81% | 100% | SCREENING | $532.73 |
| 5 | #4/10 | 0.08 | medium ($500) | 0.35 | $+13.76 | $+0.0459 | -0.1306 | +0.60% | 68%/92% | 100% | SCREENING | $513.76 |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `gamma` | 0.04, 0.08, 0.12, 0.18, 0.25 | 0.04: $+0.067/w; 0.08: $+0.112/w; 0.12: $+0.319/w; 0.18: $-0.000/w; 0.25: $+0.033/w | peaked at 0.12 (interior) | 0.12 | NON-MATERIAL (< $0.03/w noise) | `keep default (0.12)` |
| `bankrolls` | medium | medium: $+0.106/w | single-value | medium | MATERIAL (>= +$0.03/w) | `medium` |
| `kelly_fractions` | 0.25, 0.35 | 0.25: $+0.111/w; 0.35: $+0.101/w | flat / mixed (within noise) | 0.25, 0.35 | NON-MATERIAL (< $0.03/w noise) | `keep default (off)` |

## S1-20-nonkelly-shares-5-vmax50

- **Completed UTC:** `2026-12-07T09:38:54Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-20-nonkelly-shares-5-vmax50_07-12_09-30-52Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=5sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-18-leg2-profit-cross`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** Non-Kelly constant 5 shares (VMax=$50) across gamma x variance

| Rank | Config | Gamma | Variance | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #3/6 | 0.08 | false | $+49.21 | $+0.1640 | -0.0125 | +4.51% | 28%/39% | 100% | SCREENING |
| 2 | #5/6 | 0.12 | false | $+42.04 | $+0.1401 | -0.0364 | +3.83% | 36%/48% | 100% | SCREENING |
| 3 | #2/6 | 0.04 | true | $+31.19 | $+0.1040 | -0.0725 | +4.08% | 33%/46% | 100% | SCREENING |
| 4 | #1/6 | 0.04 | false | $+31.12 | $+0.1037 | -0.0728 | +2.84% | 51%/63% | 100% | SCREENING |
| 5 | #4/6 | 0.08 | true | $+30.19 | $+0.1006 | -0.0759 | +4.81% | 19%/32% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `gamma` | 0.04, 0.08, 0.12 | 0.04: $+0.104/w; 0.08: $+0.132/w; 0.12: $+0.093/w | peaked at 0.08 (interior) | 0.08 | MATERIAL (>= +$0.03/w) | `0.08` |
| `var_spreads` | false, true | false: $+0.136/w; true: $+0.084/w | lower/disabling improves | false | MATERIAL (>= +$0.03/w) | `false` |

## S1-21-nonkelly-shares-10-vmax50

- **Completed UTC:** `2026-12-07T09:47:50Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-21-nonkelly-shares-10-vmax50_07-12_09-39-17Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=10sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-18-leg2-profit-cross`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** Non-Kelly constant 10 shares (VMax=$50) across gamma x variance

| Rank | Config | Gamma | Variance | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #3/6 | 0.08 | false | $+70.91 | $+0.2364 | +0.0599 | +3.31% | 47%/62% | 100% | SCREENING |
| 2 | #5/6 | 0.12 | false | $+67.55 | $+0.2252 | +0.0487 | +3.20% | 48%/63% | 100% | SCREENING |
| 3 | #1/6 | 0.04 | false | $+66.43 | $+0.2214 | +0.0449 | +3.11% | 48%/63% | 100% | SCREENING |
| 4 | #2/6 | 0.04 | true | $+65.23 | $+0.2174 | +0.0409 | +4.19% | 30%/47% | 100% | SCREENING |
| 5 | #4/6 | 0.08 | true | $+50.77 | $+0.1692 | -0.0073 | +4.41% | 34%/50% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `gamma` | 0.04, 0.08, 0.12 | 0.04: $+0.219/w; 0.08: $+0.203/w; 0.12: $+0.158/w | lower improves | 0.04, 0.08 | MATERIAL (>= +$0.03/w) | `0.04, 0.08` |
| `var_spreads` | false, true | false: $+0.228/w; true: $+0.159/w | lower/disabling improves | false | MATERIAL (>= +$0.03/w) | `false` |

## S1-22-nonkelly-shares-35-vmax50

- **Completed UTC:** `2026-12-07T09:57:02Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-22-nonkelly-shares-35-vmax50_07-12_09-48-28Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=35sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-18-leg2-profit-cross`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** Non-Kelly constant 35 shares (VMax=$50) across gamma x variance

| Rank | Config | Gamma | Variance | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #4/6 | 0.08 | true | $+125.39 | $+0.4180 | +0.2415 | +4.71% | 35%/51% | 100% | SCREENING |
| 2 | #5/6 | 0.12 | false | $+118.71 | $+0.3957 | +0.2192 | +2.96% | 54%/69% | 100% | SCREENING |
| 3 | #3/6 | 0.08 | false | $+109.73 | $+0.3658 | +0.1893 | +2.68% | 57%/72% | 100% | SCREENING |
| 4 | #6/6 | 0.12 | true | $+96.43 | $+0.3214 | +0.1449 | +5.69% | 34%/41% | 100% | SCREENING |
| 5 | #2/6 | 0.04 | true | $+94.78 | $+0.3159 | +0.1394 | +2.77% | 48%/69% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `gamma` | 0.04, 0.08, 0.12 | 0.04: $+0.284/w; 0.08: $+0.392/w; 0.12: $+0.359/w | peaked at 0.08 (interior) | 0.08 | MATERIAL (>= +$0.03/w) | `0.08` |
| `var_spreads` | false, true | false: $+0.338/w; true: $+0.352/w | flat / mixed (within noise) | false, true | NON-MATERIAL (< $0.03/w noise) | `keep default (true)` |

## S1-23-nonkelly-shares-50-vmax100

- **Completed UTC:** `2026-12-07T10:05:53Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-23-nonkelly-shares-50-vmax100_07-12_09-57-28Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$100`, `Base=50sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-18-leg2-profit-cross`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** Non-Kelly constant 50 shares (VMax=$100) across gamma x variance

| Rank | Config | Gamma | Variance | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #6/6 | 0.12 | true | $+148.68 | $+0.4956 | +0.3191 | +6.64% | 27%/37% | 100% | SCREENING |
| 2 | #5/6 | 0.12 | false | $+142.00 | $+0.4733 | +0.2968 | +3.08% | 54%/69% | 100% | SCREENING |
| 3 | #3/6 | 0.08 | false | $+137.99 | $+0.4600 | +0.2835 | +2.91% | 54%/71% | 100% | SCREENING |
| 4 | #4/6 | 0.08 | true | $+136.76 | $+0.4559 | +0.2794 | +4.30% | 34%/55% | 100% | SCREENING |
| 5 | #1/6 | 0.04 | false | $+111.04 | $+0.3701 | +0.1936 | +2.30% | 62%/77% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `gamma` | 0.04, 0.08, 0.12 | 0.04: $+0.311/w; 0.08: $+0.458/w; 0.12: $+0.484/w | higher improves | 0.12 | NON-MATERIAL (< $0.03/w noise) | `keep default (0.12)` |
| `var_spreads` | false, true | false: $+0.434/w; true: $+0.401/w | lower/disabling improves | false | MATERIAL (>= +$0.03/w) | `false` |

## S1-24-nonkelly-shares-10-vmax25

- **Completed UTC:** `2026-12-07T10:15:50Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-24-nonkelly-shares-10-vmax25_07-12_10-06-19Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$25`, `Base=10sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-18-leg2-profit-cross`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** Non-Kelly constant 10 shares (VMax=$25) across MaxEntryPrices x EntryCutoffs

| Rank | Config | Entry Price | Entry Cut | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #4/6 | $0.75 | off | $+111.52 | $+0.3717 | +0.1952 | +5.83% | 3%/27% | 100% | SCREENING |
| 2 | #6/6 | off | off | $+100.50 | $+0.3350 | +0.1585 | +4.91% | 7%/34% | 100% | SCREENING |
| 3 | #2/6 | $0.65 | off | $+85.79 | $+0.2860 | +0.1095 | +5.07% | 11%/38% | 100% | SCREENING |
| 4 | #3/6 | $0.75 | 120s | $+39.61 | $+0.1320 | -0.0445 | +4.74% | 18%/30% | 100% | SCREENING |
| 5 | #5/6 | off | 120s | $+35.27 | $+0.1176 | -0.0589 | +3.81% | 28%/40% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `max_entry_prices` | off, 0.65, 0.75 | off: $+0.226/w; 0.65: $+0.189/w; 0.75: $+0.252/w | peaks at highest | 0.75 | MATERIAL (>= +$0.03/w) | `0.75` |
| `entry_cutoffs` | off, 120 | off: $+0.331/w; 120: $+0.114/w | lower/disabling improves | off | MATERIAL (>= +$0.03/w) | `off` |

## S1-25-nonkelly-shares-20-vmax100

- **Completed UTC:** `2026-12-07T10:25:18Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-25-nonkelly-shares-20-vmax100_07-12_10-15-55Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$100`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-18-leg2-profit-cross`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** Non-Kelly constant 20 shares (VMax=$100) across MaxEntryPrices x EntryCutoffs

| Rank | Config | Entry Price | Entry Cut | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #6/6 | off | off | $+185.38 | $+0.6179 | +0.4414 | +5.82% | 14%/35% | 100% | SCREENING |
| 2 | #4/6 | $0.75 | off | $+185.06 | $+0.6169 | +0.4404 | +6.21% | 11%/33% | 100% | SCREENING |
| 3 | #2/6 | $0.65 | off | $+127.74 | $+0.4258 | +0.2493 | +4.79% | 22%/47% | 100% | SCREENING |
| 4 | #3/6 | $0.75 | 120s | $+73.04 | $+0.2435 | +0.0670 | +5.68% | 23%/32% | 100% | SCREENING |
| 5 | #5/6 | off | 120s | $+63.39 | $+0.2113 | +0.0348 | +4.44% | 35%/44% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `max_entry_prices` | off, 0.65, 0.75 | off: $+0.415/w; 0.65: $+0.307/w; 0.75: $+0.430/w | peaks at highest | off, 0.75 | MATERIAL (>= +$0.03/w) | `off, 0.75` |
| `entry_cutoffs` | off, 120 | off: $+0.553/w; 120: $+0.214/w | lower/disabling improves | off | MATERIAL (>= +$0.03/w) | `off` |

## S1-26-const-notional-10usd

- **Completed UTC:** `2026-12-07T10:34:55Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-26-const-notional-10usd_07-12_10-25-24Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$10`, `Base=500sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-18-leg2-profit-cross`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** Non-Kelly constant $10 notional (USD/Price via VMax=$10, BaseSize=500)

| Rank | Config | Entry Price | Entry Cut | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #6/6 | $0.75 | off | $+33.96 | $+0.1132 | -0.0633 | +0.78% | 15%/56% | 50% | SCREENING |
| 2 | #4/6 | $0.65 | off | $+24.13 | $+0.0804 | -0.0961 | +0.60% | 25%/65% | 67% | SCREENING |
| 3 | #2/6 | $0.55 | off | $+21.41 | $+0.0714 | -0.1051 | +0.60% | 28%/67% | 50% | SCREENING |
| 4 | #5/6 | $0.75 | 120s | $-8.74 | $-0.0291 | -0.2056 | -0.53% | 34%/90% | 50% | SCREENING |
| 5 | #3/6 | $0.65 | 120s | $-23.35 | $-0.0778 | -0.2543 | -1.54% | 70%/136% | 33% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `max_entry_prices` | 0.55, 0.65, 0.75 | 0.55: $-0.017/w; 0.65: $+0.001/w; 0.75: $+0.042/w | higher improves | 0.75 | MATERIAL (>= +$0.03/w) | `0.75` |
| `entry_cutoffs` | off, 120 | off: $+0.088/w; 120: $-0.071/w | lower/disabling improves | off | MATERIAL (>= +$0.03/w) | `off` |

## S1-27-const-notional-20usd

- **Completed UTC:** `2026-12-07T10:44:32Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-27-const-notional-20usd_07-12_10-35-00Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$20`, `Base=500sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-18-leg2-profit-cross`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** Non-Kelly constant $20 notional (USD/Price via VMax=$20, BaseSize=500)

| Rank | Config | Entry Price | Entry Cut | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #6/6 | $0.75 | off | $+48.12 | $+0.1604 | -0.0161 | +0.71% | 19%/63% | 100% | SCREENING |
| 2 | #4/6 | $0.65 | off | $+28.01 | $+0.0934 | -0.0831 | +0.46% | 26%/72% | 67% | SCREENING |
| 3 | #2/6 | $0.55 | off | $+7.48 | $+0.0249 | -0.1516 | +0.14% | 32%/80% | 50% | SCREENING |
| 4 | #5/6 | $0.75 | 120s | $+2.10 | $+0.0070 | -0.1695 | +0.08% | 25%/78% | 50% | SCREENING |
| 5 | #3/6 | $0.65 | 120s | $-12.88 | $-0.0429 | -0.2194 | -0.54% | 35%/100% | 67% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `max_entry_prices` | 0.55, 0.65, 0.75 | 0.55: $-0.027/w; 0.65: $+0.025/w; 0.75: $+0.084/w | higher improves | 0.75 | MATERIAL (>= +$0.03/w) | `0.75` |
| `entry_cutoffs` | off, 120 | off: $+0.093/w; 120: $-0.038/w | lower/disabling improves | off | MATERIAL (>= +$0.03/w) | `off` |

## S1-28-const-notional-35usd

- **Completed UTC:** `2026-12-07T10:54:34Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-28-const-notional-35usd_07-12_10-44-38Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$35`, `Base=500sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-18-leg2-profit-cross`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** Non-Kelly constant $35 notional (USD/Price via VMax=$35, BaseSize=500)

| Rank | Config | Entry Price | Entry Cut | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #6/6 | $0.75 | off | $+98.13 | $+0.3271 | +0.1506 | +1.14% | 19%/66% | 100% | SCREENING |
| 2 | #4/6 | $0.65 | off | $+62.52 | $+0.2084 | +0.0319 | +0.79% | 22%/73% | 100% | SCREENING |
| 3 | #2/6 | $0.55 | off | $+40.85 | $+0.1362 | -0.0403 | +0.59% | 28%/79% | 50% | SCREENING |
| 4 | #5/6 | $0.75 | 120s | $+28.99 | $+0.0966 | -0.0799 | +0.86% | 37%/72% | 100% | SCREENING |
| 5 | #3/6 | $0.65 | 120s | $+14.07 | $+0.0469 | -0.1296 | +0.44% | 36%/79% | 67% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `max_entry_prices` | 0.55, 0.65, 0.75 | 0.55: $+0.035/w; 0.65: $+0.128/w; 0.75: $+0.212/w | higher improves | 0.75 | MATERIAL (>= +$0.03/w) | `0.75` |
| `entry_cutoffs` | off, 120 | off: $+0.224/w; 120: $+0.025/w | lower/disabling improves | off | MATERIAL (>= +$0.03/w) | `off` |

## S1-29-const-notional-50usd

- **Completed UTC:** `2026-12-07T11:06:16Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-29-const-notional-50usd_07-12_10-54-40Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=500sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-18-leg2-profit-cross`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** Non-Kelly constant $50 notional (USD/Price via VMax=$50, BaseSize=500)

| Rank | Config | Entry Price | Entry Cut | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #5/6 | $0.75 | 120s | $+65.53 | $+0.2184 | +0.0419 | +1.60% | 30%/59% | 100% | SCREENING |
| 2 | #3/6 | $0.65 | 120s | $+46.23 | $+0.1541 | -0.0224 | +1.21% | 30%/65% | 33% | SCREENING |
| 3 | #6/6 | $0.75 | off | $+11.54 | $+0.0385 | -0.1380 | +0.11% | 37%/87% | 50% | SCREENING |
| 4 | #1/6 | $0.55 | 120s | $-0.28 | $-0.0009 | -0.1774 | -0.01% | 48%/89% | 50% | SCREENING |
| 5 | #4/6 | $0.65 | off | $-10.30 | $-0.0343 | -0.2108 | -0.11% | 39%/92% | 67% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `max_entry_prices` | 0.55, 0.65, 0.75 | 0.55: $-0.025/w; 0.65: $+0.060/w; 0.75: $+0.129/w | higher improves | 0.75 | MATERIAL (>= +$0.03/w) | `0.75` |
| `entry_cutoffs` | off, 120 | off: $-0.015/w; 120: $+0.124/w | higher/enabling improves | 120 | NON-MATERIAL (< $0.03/w noise) | `keep default (120)` |

## S1-30-const-notional-leg1-grid

- **Completed UTC:** `2026-12-07T11:31:09Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-30-const-notional-leg1-grid_07-12_11-06-22Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$100`, `Base=100sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-18-leg2-profit-cross`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** Non-Kelly constant Leg-1 USD/Price ($5..$25) inside VMax=$100, BaseSize=100

| Rank | Config | Entry Cut | Leg1 Cap | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #15/15 | off | $25 | $+195.80 | $+0.6527 | +0.4762 | +3.41% | 32%/64% | 100% | SCREENING |
| 2 | #14/15 | off | $18 | $+187.16 | $+0.6239 | +0.4474 | +3.97% | 28%/58% | 100% | SCREENING |
| 3 | #10/15 | 180s | $25 | $+172.69 | $+0.5756 | +0.3991 | +4.25% | 34%/58% | 100% | SCREENING |
| 4 | #5/15 | 120s | $25 | $+162.34 | $+0.5411 | +0.3646 | +7.34% | 22%/35% | 100% | SCREENING |
| 5 | #9/15 | 180s | $18 | $+141.16 | $+0.4705 | +0.2940 | +4.26% | 34%/56% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `entry_cutoffs` | off, 120, 180 | off: $+0.465/w; 120: $+0.286/w; 180: $+0.389/w | peaks at lowest / off | off | MATERIAL (>= +$0.03/w) | `off` |
| `leg1_max_notionals` | 5000000, 8000000, 12000000, 18000000, 25000000 | 5000000: $+0.201/w; 8000000: $+0.284/w; 12000000: $+0.337/w; 18000000: $+0.489/w; 25000000: $+0.590/w | higher improves | 25000000 | MATERIAL (>= +$0.03/w) | `25000000` |

## S1-31-kelly-custom-bankrolls-low

- **Completed UTC:** `2026-12-07T11:53:15Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-31-kelly-custom-bankrolls-low_07-12_11-31-18Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`, `KellyHardCap=$300`, `KellySliceAlpha=0.2`
- **DEFAULTS Baseline Ref (`S1-18-leg2-profit-cross`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** Kelly custom starting bankrolls ($50, $100, $250, $500) x fractions

| Rank | Config | Bankroll | Kelly c | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict | End Equity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #12/12 | $500 | 0.35 | $+113.79 | $+0.3793 | +0.2028 | +6.05% | 41%/50% | 100% | SCREENING | $613.79 |
| 2 | #9/12 | $250 | 0.35 | $+85.37 | $+0.2846 | +0.1081 | +6.23% | 34%/44% | 100% | SCREENING | $335.37 |
| 3 | #10/12 | $500 | 0.15 | $+69.43 | $+0.2314 | +0.0549 | +6.08% | 30%/42% | 100% | SCREENING | $569.43 |
| 4 | #8/12 | $250 | 0.25 | $+63.15 | $+0.2105 | +0.0340 | +6.09% | 31%/44% | 100% | SCREENING | $313.15 |
| 5 | #7/12 | $250 | 0.15 | $+37.76 | $+0.1259 | -0.0506 | +5.14% | 32%/45% | 100% | SCREENING | $287.76 |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `bankrolls` | 50, 100, 250, 500 | 50: $+0.012/w; 100: $+0.055/w; 250: $+0.207/w; 500: $+0.232/w | higher improves | 500 | MATERIAL (>= +$0.03/w) | `500` |
| `kelly_fractions` | 0.15, 0.25, 0.35 | 0.15: $+0.094/w; 0.25: $+0.078/w; 0.35: $+0.207/w | peaks at highest | 0.35 | MATERIAL (>= +$0.03/w) | `0.35` |

## S1-32-kelly-custom-bankrolls-high

- **Completed UTC:** `2026-12-07T12:26:18Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-32-kelly-custom-bankrolls-high_07-12_12-06-39Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`, `KellyHardCap=$1000`, `KellySliceAlpha=0.2`
- **DEFAULTS Baseline Ref (`S1-18-leg2-profit-cross`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** Kelly custom starting bankrolls ($750, $1000, $2500, $5000) x fractions (HardCap=$1000)

| Rank | Config | Bankroll | Kelly c | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict | End Equity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #3/12 | $750 | 0.35 | $+217.02 | $+0.7234 | +0.5469 | +8.75% | 35%/43% | 50% | SCREENING | $967.02 |
| 2 | #5/12 | $1000 | 0.25 | $+208.15 | $+0.6938 | +0.5173 | +8.82% | 32%/42% | 50% | SCREENING | $1208.15 |
| 3 | #2/12 | $750 | 0.25 | $+160.60 | $+0.5353 | +0.3588 | +7.87% | 33%/42% | 100% | SCREENING | $910.60 |
| 4 | #4/12 | $1000 | 0.15 | $+117.70 | $+0.3923 | +0.2158 | +6.58% | 36%/44% | 100% | SCREENING | $1117.70 |
| 5 | #1/12 | $750 | 0.15 | $+86.75 | $+0.2892 | +0.1127 | +5.74% | 36%/46% | 100% | SCREENING | $836.75 |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `bankrolls` | 750, 1000, 2500, 5000 | 750: $+0.516/w; 1000: $+0.362/w; 2500: $-0.269/w; 5000: $-0.563/w | lower improves | 750 | MATERIAL (>= +$0.03/w) | `750` |
| `kelly_fractions` | 0.15, 0.25, 0.35 | 0.15: $+0.067/w; 0.25: $+0.080/w; 0.35: $-0.113/w | peaked at 0.25 (interior) | 0.15, 0.25 | NON-MATERIAL (< $0.03/w noise) | `keep default (off)` |

## S1-33-kelly-fine-fractions

- **Completed UTC:** `2026-12-07T12:48:01Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-33-kelly-fine-fractions_07-12_12-26-25Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`, `KellyHardCap=$300`, `KellySliceAlpha=0.2`
- **DEFAULTS Baseline Ref (`S1-18-leg2-profit-cross`):** `Net0=$+52.95` (`$+0.1765/w`), `ROI=4.43%`, `Drag=37.0%/49.0%`
- **Notes:** Kelly fine-grained fractions (0.05..0.45) x small/medium/large bankrolls

| Rank | Config | Bankroll | Kelly c | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict | End Equity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #14/15 | large ($1000) | 0.3 | $+221.96 | $+0.7399 | +0.5634 | +8.67% | 34%/43% | 67% | SCREENING | $1221.96 |
| 2 | #10/15 | medium ($500) | 0.45 | $+184.37 | $+0.6146 | +0.4381 | +8.39% | 34%/44% | 67% | SCREENING | $684.37 |
| 3 | #13/15 | large ($1000) | 0.2 | $+166.82 | $+0.5561 | +0.3796 | +8.00% | 32%/42% | 100% | SCREENING | $1166.82 |
| 4 | #9/15 | medium ($500) | 0.3 | $+137.44 | $+0.4581 | +0.2816 | +7.71% | 33%/41% | 100% | SCREENING | $637.44 |
| 5 | #8/15 | medium ($500) | 0.2 | $+85.19 | $+0.2840 | +0.1075 | +6.15% | 34%/44% | 100% | SCREENING | $585.19 |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `bankrolls` | small, medium, large | small: $+0.049/w; medium: $+0.313/w; large: $+0.318/w | higher improves | medium, large | MATERIAL (>= +$0.03/w) | `medium, large` |
| `kelly_fractions` | 0.05, 0.1, 0.2, 0.3, 0.45 | 0.05: $+0.045/w; 0.1: $+0.134/w; 0.2: $+0.302/w; 0.3: $+0.425/w; 0.45: $+0.228/w | peaked at 0.3 (interior) | 0.3 | MATERIAL (>= +$0.03/w) | `0.3` |

## S1-34-kelly-x-entry-price-cutoff

- **Completed UTC:** `2026-12-07T13:29:32Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-34-kelly-x-entry-price-cutoff_07-12_12-55-33Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `8`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`, `KellyHardCap=$300`, `KellySliceAlpha=0.2`
- **DEFAULTS Baseline Ref (`S1-34-kelly-x-entry-price-cutoff`):** `Net0=$+62.21` (`$+0.2074/w`), `ROI=5.77%`, `Drag=21.0%/33.0%`
- **Notes:** Coupled Kelly (off/medium/large) x MaxEntryPrices x EntryCutoffs

| Rank | Config | Entry Price | Entry Cut | Bankroll | Kelly c | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict | End Equity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #3/18 | $0.65 | 120s | large ($1000) | 0.25 | $+208.15 | $+0.6938 | +0.4865 | +8.82% | 32%/42% | 100% | SCREENING | $1208.15 |
| 2 | #16/18 | off | off | off | off | $+192.02 | $+0.6401 | +0.4327 | +6.00% | 9%/34% | 100% | SCREENING | n/a |
| 3 | #10/18 | $0.75 | off | off | off | $+175.04 | $+0.5835 | +0.3761 | +5.84% | 11%/37% | 100% | SCREENING | n/a |
| 4 | #9/18 | $0.75 | 120s | large ($1000) | 0.25 | $+173.46 | $+0.5782 | +0.3708 | +6.74% | 38%/47% | 100% | SCREENING | $1173.46 |
| 5 | #18/18 | off | off | large ($1000) | 0.25 | $+166.15 | $+0.5538 | +0.3465 | +2.15% | 44%/79% | 100% | SCREENING | $1166.15 |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `max_entry_prices` | off, 0.65, 0.75 | off: $+0.422/w; 0.65: $+0.400/w; 0.75: $+0.394/w | lower improves | off | NON-MATERIAL (< $0.03/w noise) | `keep default (0.65)` |
| `entry_cutoffs` | off, 120 | off: $+0.460/w; 120: $+0.350/w | lower/disabling improves | off | MATERIAL (>= +$0.03/w) | `off` |
| `bankrolls` | off, medium, large | off: $+0.404/w; medium: $+0.295/w; large: $+0.516/w | peaks at highest | large | MATERIAL (>= +$0.03/w) | `large` |
| `kelly_fractions` | off, 0.25 | off: $+0.404/w; 0.25: $+0.406/w | flat / mixed (within noise) | off, 0.25 | NON-MATERIAL (< $0.03/w noise) | `keep default (off)` |

## S1-35-kelly-x-variance-prob

- **Completed UTC:** `2026-12-07T13:54:53Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-35-kelly-x-variance-prob_07-12_13-40-28Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `12`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`, `KellyHardCap=$300`, `KellySliceAlpha=0.2`
- **DEFAULTS Baseline Ref (`S1-35-kelly-x-variance-prob`):** `Net0=$+62.21` (`$+0.2074/w`), `ROI=5.77%`, `Drag=21.0%/33.0%`
- **Notes:** Coupled Kelly (off/medium/large) x VarianceSpreads x MaxEntryProbs

| Rank | Config | Variance | Entry Prob | Bankroll | Kelly c | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict | End Equity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #9/12 | true | 0.7 | large ($1000) | 0.25 | $+216.13 | $+0.7204 | +0.5131 | +12.32% | 11%/22% | 100% | SCREENING | $1216.13 |
| 2 | #12/12 | true | 0.8 | large ($1000) | 0.25 | $+208.15 | $+0.6938 | +0.4865 | +8.82% | 32%/42% | 100% | SCREENING | $1208.15 |
| 3 | #4/12 | false | 0.8 | off | off | $+105.80 | $+0.3527 | +0.1453 | +3.55% | 49%/63% | 100% | SCREENING | n/a |
| 4 | #2/12 | false | 0.7 | medium ($500) | 0.25 | $+100.96 | $+0.3365 | +0.1292 | +2.48% | 59%/75% | 100% | SCREENING | $600.96 |
| 5 | #3/12 | false | 0.7 | large ($1000) | 0.25 | $+100.02 | $+0.3334 | +0.1260 | +2.03% | 67%/83% | 100% | SCREENING | $1100.02 |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `var_spreads` | false, true | false: $+0.302/w; true: $+0.376/w | higher/enabling improves | true | NON-MATERIAL (< $0.03/w noise) | `keep default (true)` |
| `max_entry_probs` | 0.7, 0.8 | 0.7: $+0.369/w; 0.8: $+0.309/w | lower/disabling improves | 0.7 | MATERIAL (>= +$0.03/w) | `0.7` |
| `bankrolls` | off, medium, large | off: $+0.263/w; medium: $+0.250/w; large: $+0.504/w | peaks at highest | large | MATERIAL (>= +$0.03/w) | `large` |
| `kelly_fractions` | off, 0.25 | off: $+0.263/w; 0.25: $+0.377/w | higher/enabling improves | 0.25 | MATERIAL (>= +$0.03/w) | `0.25` |

## S1-36-synergy-price-cutoff-var-prob

- **Completed UTC:** `2026-12-07T14:19:49Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-36-synergy-price-cutoff-var-prob_07-12_13-55-03Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `12`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-35-kelly-x-variance-prob`):** `Net0=$+62.21` (`$+0.2074/w`), `ROI=5.77%`, `Drag=21.0%/33.0%`
- **Notes:** Coupled top winners: MaxEntryPrices x EntryCutoffs x VarianceSpreads x MaxEntryProbs

| Rank | Config | Variance | Entry Prob | Entry Price | Entry Cut | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #8/16 | false | 0.8 | off | off | $+212.38 | $+0.7079 | +0.5006 | +3.86% | 32%/58% | 100% | SCREENING |
| 2 | #6/16 | false | 0.8 | $0.75 | off | $+194.42 | $+0.6481 | +0.4407 | +3.69% | 33%/60% | 100% | SCREENING |
| 3 | #16/16 | true | 0.8 | off | off | $+192.02 | $+0.6401 | +0.4327 | +6.00% | 9%/34% | 100% | SCREENING |
| 4 | #14/16 | true | 0.8 | $0.75 | off | $+175.04 | $+0.5835 | +0.3761 | +5.84% | 11%/37% | 100% | SCREENING |
| 5 | #7/16 | false | 0.8 | off | 180s | $+145.60 | $+0.4853 | +0.2780 | +3.06% | 40%/64% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `var_spreads` | false, true | false: $+0.471/w; true: $+0.434/w | lower/disabling improves | false | MATERIAL (>= +$0.03/w) | `false` |
| `max_entry_probs` | 0.7, 0.8 | 0.7: $+0.356/w; 0.8: $+0.549/w | higher/enabling improves | 0.8 | NON-MATERIAL (< $0.03/w noise) | `keep default (0.8)` |
| `max_entry_prices` | off, 0.75 | off: $+0.465/w; 0.75: $+0.441/w | lower/disabling improves | off | MATERIAL (>= +$0.03/w) | `off` |
| `entry_cutoffs` | off, 180 | off: $+0.529/w; 180: $+0.376/w | lower/disabling improves | off | MATERIAL (>= +$0.03/w) | `off` |

## S1-37-synergy-gamma-price-cutoff

- **Completed UTC:** `2026-12-07T14:48:16Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-37-synergy-gamma-price-cutoff_07-12_14-19-55Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `12`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-35-kelly-x-variance-prob`):** `Net0=$+62.21` (`$+0.2074/w`), `ROI=5.77%`, `Drag=21.0%/33.0%`
- **Notes:** Coupled Gammas x MaxEntryPrices x EntryCutoffs

| Rank | Config | Gamma | Entry Price | Entry Cut | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #6/18 | 0.04 | off | off | $+219.60 | $+0.7320 | +0.5246 | +4.46% | 26%/51% | 100% | SCREENING |
| 2 | #4/18 | 0.04 | $0.75 | off | $+193.31 | $+0.6444 | +0.4370 | +4.12% | 30%/55% | 100% | SCREENING |
| 3 | #18/18 | 0.12 | off | off | $+192.02 | $+0.6401 | +0.4327 | +6.00% | 9%/34% | 100% | SCREENING |
| 4 | #12/18 | 0.08 | off | off | $+184.78 | $+0.6159 | +0.4086 | +4.59% | 26%/49% | 100% | SCREENING |
| 5 | #16/18 | 0.12 | $0.75 | off | $+175.04 | $+0.5835 | +0.3761 | +5.84% | 11%/37% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `gamma` | 0.04, 0.08, 0.12 | 0.04: $+0.547/w; 0.08: $+0.466/w; 0.12: $+0.472/w | lower improves | 0.04 | MATERIAL (>= +$0.03/w) | `0.04` |
| `max_entry_prices` | off, 0.65, 0.75 | off: $+0.584/w; 0.65: $+0.391/w; 0.75: $+0.510/w | peaks at lowest / off | off | MATERIAL (>= +$0.03/w) | `off` |
| `entry_cutoffs` | off, 180 | off: $+0.557/w; 180: $+0.433/w | lower/disabling improves | off | MATERIAL (>= +$0.03/w) | `off` |

## S1-38-maxpair-960k

- **Completed UTC:** `2026-12-07T14:59:16Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-38-maxpair-960k_07-12_14-48-23Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `12`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=960000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-35-kelly-x-variance-prob`):** `Net0=$+62.21` (`$+0.2074/w`), `ROI=5.77%`, `Drag=21.0%/33.0%`
- **Notes:** MaxCombinedBidMicro=960000 ($0.96) across MaxEntryPrices x EntryCutoffs

| Rank | Config | Entry Price | Entry Cut | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #6/6 | off | off | $+159.82 | $+0.5327 | +0.3254 | +5.79% | 18%/38% | 100% | SCREENING |
| 2 | #4/6 | $0.75 | off | $+149.99 | $+0.5000 | +0.2926 | +5.72% | 19%/40% | 100% | SCREENING |
| 3 | #2/6 | $0.65 | off | $+107.62 | $+0.3587 | +0.1514 | +4.54% | 28%/52% | 100% | SCREENING |
| 4 | #5/6 | off | 120s | $+82.95 | $+0.2765 | +0.0691 | +6.29% | 17%/26% | 100% | SCREENING |
| 5 | #3/6 | $0.75 | 120s | $+77.30 | $+0.2577 | +0.0503 | +6.35% | 19%/28% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `max_entry_prices` | off, 0.65, 0.75 | off: $+0.405/w; 0.65: $+0.284/w; 0.75: $+0.379/w | peaks at lowest / off | off | MATERIAL (>= +$0.03/w) | `off` |
| `entry_cutoffs` | off, 120 | off: $+0.464/w; 120: $+0.248/w | lower/disabling improves | off | MATERIAL (>= +$0.03/w) | `off` |

## S1-39-maxpair-970k

- **Completed UTC:** `2026-12-07T15:10:13Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-39-maxpair-970k_07-12_14-59-23Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `12`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=970000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-35-kelly-x-variance-prob`):** `Net0=$+62.21` (`$+0.2074/w`), `ROI=5.77%`, `Drag=21.0%/33.0%`
- **Notes:** MaxCombinedBidMicro=970000 ($0.97) across MaxEntryPrices x EntryCutoffs

| Rank | Config | Entry Price | Entry Cut | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #6/6 | off | off | $+180.22 | $+0.6007 | +0.3934 | +5.67% | 13%/37% | 100% | SCREENING |
| 2 | #4/6 | $0.75 | off | $+164.02 | $+0.5467 | +0.3394 | +5.51% | 14%/40% | 100% | SCREENING |
| 3 | #2/6 | $0.65 | off | $+127.82 | $+0.4261 | +0.2187 | +4.92% | 23%/48% | 100% | SCREENING |
| 4 | #5/6 | off | 120s | $+82.05 | $+0.2735 | +0.0661 | +5.70% | 17%/28% | 100% | SCREENING |
| 5 | #3/6 | $0.75 | 120s | $+77.40 | $+0.2580 | +0.0506 | +5.88% | 18%/29% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `max_entry_prices` | off, 0.65, 0.75 | off: $+0.437/w; 0.65: $+0.318/w; 0.75: $+0.402/w | peaks at lowest / off | off | MATERIAL (>= +$0.03/w) | `off` |
| `entry_cutoffs` | off, 120 | off: $+0.524/w; 120: $+0.247/w | lower/disabling improves | off | MATERIAL (>= +$0.03/w) | `off` |

## S1-40-maxpair-990k

- **Completed UTC:** `2026-12-07T15:21:15Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-40-maxpair-990k_07-12_15-10-19Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `12`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=990000`, `Decay=conservative`
- **DEFAULTS Baseline Ref (`S1-35-kelly-x-variance-prob`):** `Net0=$+62.21` (`$+0.2074/w`), `ROI=5.77%`, `Drag=21.0%/33.0%`
- **Notes:** MaxCombinedBidMicro=990000 ($0.99) across MaxEntryPrices x EntryCutoffs

| Rank | Config | Entry Price | Entry Cut | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #6/6 | off | off | $+173.74 | $+0.5791 | +0.3718 | +5.39% | 9%/38% | 100% | SCREENING |
| 2 | #4/6 | $0.75 | off | $+157.04 | $+0.5235 | +0.3161 | +5.20% | 11%/41% | 100% | SCREENING |
| 3 | #2/6 | $0.65 | off | $+123.02 | $+0.4101 | +0.2027 | +4.63% | 21%/49% | 100% | SCREENING |
| 4 | #5/6 | off | 120s | $+79.34 | $+0.2645 | +0.0571 | +5.63% | 11%/24% | 100% | SCREENING |
| 5 | #3/6 | $0.75 | 120s | $+74.69 | $+0.2490 | +0.0416 | +5.82% | 11%/25% | 100% | SCREENING |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `max_entry_prices` | off, 0.65, 0.75 | off: $+0.422/w; 0.65: $+0.302/w; 0.75: $+0.386/w | peaks at lowest / off | off | MATERIAL (>= +$0.03/w) | `off` |
| `entry_cutoffs` | off, 120 | off: $+0.504/w; 120: $+0.236/w | lower/disabling improves | off | MATERIAL (>= +$0.03/w) | `off` |

## S1-41-kelly-x-toxic-x-leg2

- **Completed UTC:** `2026-12-07T15:44:18Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1_S1-41-kelly-x-toxic-x-leg2_07-12_15-21-21Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `12`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`, `KellyHardCap=$300`, `KellySliceAlpha=0.2`
- **DEFAULTS Baseline Ref (`S1-41-kelly-x-toxic-x-leg2`):** `Net0=$+62.21` (`$+0.2074/w`), `ROI=5.77%`, `Drag=21.0%/33.0%`
- **Notes:** Coupled Kelly (off/large) x ToxicEntrySpreads x Leg2ProfitCrossEdges x MaxEntryProbs

| Rank | Config | Entry Prob | Toxic Spr | L2 Edge | Bankroll | Kelly c | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict | End Equity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #7/16 | 0.7 | $0.03 | off | large ($1000) | 0.25 | $+229.63 | $+0.7654 | +0.5581 | +12.67% | 9%/19% | 100% | SCREENING | $1229.63 |
| 2 | #5/16 | 0.7 | off | off | large ($1000) | 0.25 | $+216.13 | $+0.7204 | +0.5131 | +12.32% | 11%/22% | 100% | SCREENING | $1216.13 |
| 3 | #13/16 | 0.8 | off | off | large ($1000) | 0.25 | $+208.15 | $+0.6938 | +0.4865 | +8.82% | 32%/42% | 100% | SCREENING | $1208.15 |
| 4 | #15/16 | 0.8 | $0.03 | off | large ($1000) | 0.25 | $+164.24 | $+0.5475 | +0.3401 | +7.52% | 37%/47% | 100% | SCREENING | $1164.24 |
| 5 | #1/16 | 0.7 | off | off | off | off | $+65.18 | $+0.2173 | +0.0099 | +7.40% | 5%/18% | 100% | SCREENING | n/a |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `max_entry_probs` | 0.7, 0.8 | 0.7: $+0.286/w; 0.8: $+0.222/w | lower/disabling improves | 0.7 | MATERIAL (>= +$0.03/w) | `0.7` |
| `toxic_entry_spreads` | off, 30000 | off: $+0.258/w; 30000: $+0.250/w | flat / mixed (within noise) | off, 30000 | NON-MATERIAL (< $0.03/w noise) | `keep default (off)` |
| `leg2_profit_cross_edges` | off, 20000 | off: $+0.441/w; 20000: $+0.067/w | lower/disabling improves | off | RISK/TAIL CONTROL (-5pp drag) | `off` |
| `bankrolls` | off, large | off: $+0.130/w; large: $+0.378/w | higher/enabling improves | large | MATERIAL (>= +$0.03/w) | `large` |
| `kelly_fractions` | off, 0.25 | off: $+0.130/w; 0.25: $+0.378/w | higher/enabling improves | 0.25 | MATERIAL (>= +$0.03/w) | `0.25` |

## S1-42-kelly-ep07-toxic-grid

- **Completed UTC:** `2026-12-08T22:45:30Z` | **Sweep Dir:** `C:\Users\Tiger\projects\ai-trading\polymarket-as-rust\logs\sweeps\stage1\stage1_S1-42-kelly-ep07-toxic-grid_08-12_22-33-31Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `12`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`, `KellyHardCap=$300`, `KellySliceAlpha=0.2`
- **DEFAULTS Baseline Ref (`S1-41-kelly-x-toxic-x-leg2`):** `Net0=$+62.21` (`$+0.2074/w`), `ROI=5.77%`, `Drag=21.0%/33.0%`
- **Notes:** Full symmetric ToxicEntrySpreads (off/$0.02/$0.03/$0.04/$0.05) x AdmitCancelOrders (false/true) on Entry Prob=0.7, Bankroll=large ($1000), Kelly c=0.25 over S1-41 exact 300w Set 7 (0 forward-campaign windows)

| Rank | Config | Entry Prob | Toxic Spr | Admit Cxl | Bankroll | Kelly c | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict | End Equity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #2/9 | 0.7 | $0.02 | false | large ($1000) | 0.25 | $+247.30 | $+0.8243 | +0.6170 | +13.47% | 9%/19% | 100% | SCREENING | $1247.30 |
| 2 | #6/9 | 0.7 | $0.04 | false | large ($1000) | 0.25 | $+244.55 | $+0.8152 | +0.6078 | +13.08% | 10%/20% | 100% | SCREENING | $1244.55 |
| 3 | #4/9 | 0.7 | $0.03 | false | large ($1000) | 0.25 | $+229.63 | $+0.7654 | +0.5581 | +12.67% | 9%/19% | 100% | SCREENING | $1229.63 |
| 4 | #1/9 | 0.7 | off | false | large ($1000) | 0.25 | $+216.13 | $+0.7204 | +0.5131 | +12.32% | 11%/22% | 100% | SCREENING | $1216.13 |
| 5 | #8/9 | 0.7 | $0.05 | false | large ($1000) | 0.25 | $+190.96 | $+0.6365 | +0.4292 | +10.68% | 11%/23% | 100% | SCREENING | $1190.96 |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `max_entry_probs` | 0.7 | 0.7: $+0.611/w | single-value | 0.7 | MATERIAL (>= +$0.03/w) | `0.7` |
| `toxic_entry_spreads` | off, 20000, 30000, 40000, 50000 | off: $+0.720/w; 20000: $+0.543/w; 30000: $+0.530/w; 40000: $+0.703/w; 50000: $+0.611/w | peaks at lowest / off | off, 40000 | RISK/TAIL CONTROL (-11pp drag) | `off, 40000` |
| `admit_cancel_orders` | false, true | false: $+0.752/w; true: $+0.433/w | lower/disabling improves | false | RISK/TAIL CONTROL (-12pp drag) | `false` |
| `bankrolls` | large | large: $+0.611/w | single-value | large | MATERIAL (>= +$0.03/w) | `large` |
| `kelly_fractions` | 0.25 | 0.25: $+0.611/w | single-value | 0.25 | MATERIAL (>= +$0.03/w) | `0.25` |

## S1-43-kelly-ep07-hardcap-100

- **Completed UTC:** `2026-12-09T11:59:57Z` | **Sweep Dir:** `logs\sweeps\stage1\stage1_S1-43-kelly-ep07-hardcap-100_09-12_11-50-00Z`
- **Sample:** `300w` (`primary`, `stratified`, seed `42`, workers `12`, `G1-G4=DEFERRED`, forward omitted)
- **Session:** `VMax=$50`, `Base=20sh`, `MaxPair=980000`, `Decay=conservative`, `KellyHardCap=$100`, `KellySliceAlpha=0.2`
- **DEFAULTS Baseline Ref (`S1-41-kelly-x-toxic-x-leg2`):** `Net0=$+62.21` (`$+0.2074/w`), `ROI=5.77%`, `Drag=21.0%/33.0%`
- **Notes:** KellyHardCap=$100 with MaxEntryProb=0.7, Bankroll=large ($1000), Kelly c=0.25, AdmitCancelOrders=false, ToxicEntrySpreads=off/$0.02/$0.03/$0.04 over exact S1-41 300w Set 7 (0 forward-campaign windows)

| Rank | Config | Entry Prob | Toxic Spr | Bankroll | Kelly c | Net0 | Net0/w | Δ/w vs Base | ROI% | Drag/Tail | G6 Nbrs | Verdict | End Equity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #2/4 | 0.7 | $0.02 | large ($1000) | 0.25 | $+146.20 | $+0.4873 | +0.2800 | +9.60% | 6%/19% | 100% | SCREENING | $1146.20 |
| 2 | #4/4 | 0.7 | $0.04 | large ($1000) | 0.25 | $+134.24 | $+0.4475 | +0.2401 | +8.75% | 9%/23% | 100% | SCREENING | $1134.24 |
| 3 | #3/4 | 0.7 | $0.03 | large ($1000) | 0.25 | $+121.35 | $+0.4045 | +0.1971 | +8.21% | 9%/24% | 100% | SCREENING | $1121.35 |
| 4 | #1/4 | 0.7 | off | large ($1000) | 0.25 | $+112.63 | $+0.3754 | +0.1681 | +7.64% | 10%/26% | 100% | SCREENING | $1112.63 |

### Directional Effects & Candidate Sweet Spots

| Axis | Values Tested | Curve (`val: mean/w`) | Direction | Plateau | Materiality (vs $0.03/w) | Candidate Sweet Spot |
| --- | --- | --- | --- | --- | --- | --- |
| `max_entry_probs` | 0.7 | 0.7: $+0.429/w | single-value | 0.7 | MATERIAL (>= +$0.03/w) | `0.7` |
| `toxic_entry_spreads` | off, 20000, 30000, 40000 | off: $+0.375/w; 20000: $+0.487/w; 30000: $+0.405/w; 40000: $+0.448/w | peaked at 20000 (interior) | 20000 | MATERIAL (>= +$0.03/w) | `20000` |
| `bankrolls` | large | large: $+0.429/w | single-value | large | MATERIAL (>= +$0.03/w) | `large` |
| `kelly_fractions` | 0.25 | 0.25: $+0.429/w | single-value | 0.25 | MATERIAL (>= +$0.03/w) | `0.25` |

