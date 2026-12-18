# Tournament Directory (`Stage 1` -> `Stage 8a/8b`)

Central, consistent workspace for every stage of the `polymarket-as-rust` parameter tournament and validation pipeline.

> **Unified Hub:** Open [`tournament-hub.html`](tournament-hub.html) for the single entry point. It holds `לוח הטורניר` (the results table, live bracket board, stage cards, and pass criteria), one tab per stage with its embedded dashboard (`שלב 1`–`שלב 7`), an access card for every stage, and `שלבים 5–8` as the roadmap.

## Directory Layout

```text
tournament/
├── tournament-hub.html                         # Unified Tournament Hub (Board + Stage 1 + Stage 2 + Stage 3 + Stage 4 + Stage 5 + Stages 5–8)
├── README.md                          # Master index (this file)
├── general/
│   └── roadmap.md                     # End-to-end Stages 0–8a/8b roadmap & dual-track governance
├── stage-1/                           # Split A Tournament (350w union, 43 blocks, 425 rows) — DONE
│   ├── README.md                      # Stage 1 summary & changelog
│   ├── dashboard/                     # Interactive Stage 1 Split A dashboard (stage-1-dashboard.html, page.html, page.js, build_data.py, drawdown.py)
│   ├── ledger/                        # Persistent directional ledger (stage1-directional-ledger.md), stage1-baseline.json, checklist (JSONL stays local under logs/sweeps/stage1/)
│   ├── scripts/                       # Stage 1 directional analyzer (analyze_stage1_sweep.py)
│   └── inputs/                        # Input lists placeholder
├── stage-2/                           # Holdback Validation (553w unseen, 0% overlap, 49 rows) — DONE, 5 passed
│   ├── README.md                      # Stage 2 status & quickstart
│   ├── plan.md                        # Locked Stage 2 execution contract, 553w zero-overlap proof, 49-run roster
│   ├── inputs/                        # stage1-unseen-553w.txt (553 chronological windows)
│   ├── ledger/                        # Stage 2 results ledger (pending run)
│   ├── dashboard/                     # Stage 2 dashboard (pending run)
│   └── artifacts/                     # Stage 2 scorecards & analysis artifacts
├── stage-3/                           # Full Chronological Confirmation (903w, 0 new OOS) — DONE, 1 Track B finalist
├── stage-4/                           # Targeted Mechanism Ablation — DONE (9 blocks, 41 rows)
├── stage-5/                           # Delay Envelope & Benchmark — DONE (15 blocks, 48 rows, 65-b + 46-b frozen to Stage 6)
├── stage-6/                           # Pre-Registered Clean OOS — LOCKED (pool frozen 321w / 9 UTC dates, ready to run)
├── stage-7/                           # Live-Readiness Tier 2, Fill-Rate Audit & Signed Relayer — LOCKED, PRE-REGISTERED (not run)
└── stage-8/                           # Live Rollout: 8a Canary (<= $25) -> 8b Kelly Scale (>= $500) — HARD-GATED
```

## Stage Status Summary

| Stage | Name | Status | Scope & Key Artifacts |
| :--- | :--- | :--- | :--- |
| **Stage 1** | Split A Tournament | **Done** | `43` blocks (`425` rows) across `350w` union. [Dashboard](stage-1/dashboard/stage-1-dashboard.html) · [Ledger](stage-1/ledger/stage1-directional-ledger.md) |
| **Stage 2** | Holdback Validation | **Done** | `49` rows (`21` Tier A + `28` Tier B) on `553w` (`0%` overlap). `5/49` passed. [Dashboard](stage-2/dashboard/stage-2-dashboard.html) · [Plan](stage-2/plan.md) |
| **Stage 3** | Full Chronological Confirmation | **Done** | `26` rows on `903w` (`11` UTC dates). `15/26` passed, `4` survived the tail bound. Track B finalist `S2-02a #2/4`. [Dashboard](stage-3/dashboard/stage-3-dashboard.html) · [Results](stage-3/ledger/results.md) |
| **Stage 4** | Targeted Mechanism Ablation | **Done** | `9` blocks, `41` rows on `903w`: cap `$100`, toxic neighbour, `100 ms`. `22` rows pass the gates, `10` flags cleared, `1` held, and `14` of `15` rows advance to Stage 5. [Dashboard](stage-4/dashboard/stage-4-dashboard.html) |
| **Stage 5** | Delay Envelope & Benchmark | **Done (Frozen)** | `15` blocks (`71`–`85`, `48` runs) on `903w`: `5 ms` London, `20 ms` Ireland, `40 ms` anchor, `60 ms` stress. `65-b` + `46-b` frozen into Stage 6. [Plan](stage-5/PLAN.md) · [Results](stage-5/ledger/results.md) · [Dashboard](stage-5/dashboard/stage-5-dashboard.html) |
| **Stage 6** | Pre-Registered Clean OOS | **Locked (Pool Frozen, Ready to Run)** | `>= 300` virgin windows across `>= 7` UTC dates (`321/300` across `9` dates frozen; `SHA-256` `5488B1C7…0F44`). Frozen: `65-b` + `46-b` + `44-c` control at `20 ms` & `5 ms` (`86`–`89`); `~25w` equal-block gate. [Plan](stage-6/PLAN.md) · [Stage 6](stage-6/README.md) · [Dashboard](stage-6/dashboard/stage-6-dashboard.html) |
| **Stage 7** | `Live-Readiness Tier 2`, Fill-Rate Audit & Signed Relayer | **Locked (Pre-Registered, Not Run)** | Lead `46-b` live paper (`20 ms`, `345600s`, zero real capital) plus three diagnostic-only runs. Six `AND` gates: `S7_EXEC_DRY_RUN`, `S7_WIRE_LATENCY`, `S7_LIVE_SESSION`, `S7_POOLED_CONFIRM` (`BLOCK_CI95_LO_USD_W > $0/w`, no waiver), `S7_RELAYER_SIGNED`, `S7_FILL_AUDIT`. [Plan](stage-7/PLAN.md) · [Stage 7](stage-7/README.md) · [Dashboard](stage-7/dashboard/stage-7-dashboard.html) |
| **Stage 8** | Canary Live (`8a`) & Scale (`8b`) | **Hard-Gated** | Track A `<= $25` (`8a`) -> Track B Kelly `>= $500` (`8b`). [Stage 8](stage-8/README.md) |

## Dashboard section order

Every stage dashboard uses the same seven sections, in the same order, with the same style. A reader can move from one stage to the next and find each block in the same place.

| # | Section | Content |
| :--- | :--- | :--- |
| Header | Title and status | Stage number, title, one-line scope, four fact chips, status banner, three KPI cards, one warning line |
| `01` | Gates and thresholds | Stage-only rules, rendered with KaTeX formulas and a short reading |
| `02` | Candidates and tested settings | Full candidate parameter matrix, with a frozen `DEFAULTS` row |
| `03` | Method and selection rule | How the stage selects, promotes or ranks |
| `04` | Results | Verdict tiles, then the plain results table (all rows), then the gates matrix |
| `05` | Stage analysis | Charts and track cards that belong to this stage only |
| `06` | Inputs and run record | Pool, hashes, plan hash, binary, checklist |
| `07` | Read this with care | Limits and open risks |

The header keeps one shape on every stage page.

- **Four fact chips, in this order:** windows, UTC dates, blocks, run status.
- **Three KPI cards, in this order:** rows measured, rows that passed the stage gates, rows that advanced. A card shows a count, and where it applies the same count over the rows measured (`5` מתוך `49`).
- **One warning line under the cards:** the single limit a reader must know before the numbers.

A stage level number never mixes with a per-row metric. Interpretation, best values and round counts belong in the sections below, not in the KPI row. A metric that the run did not record shows a dash and a short reason, never `0`. A number that no field holds is marked as a recorded constant in the card or the footer.

### Results (section `04`)

Section `04` has three parts, in this order, on every stage page:

1. Tiles in `.verdict-strip`: passed / advanced / failed / best Net, mirroring the Stage 2 reading. The Stage 1 screen reads `עברו את השלב`, `נשלחו לשלב 2`, `לא עברו`, `מוביל הרווח`.
2. The plain results table: every row of the stage, with all metrics that belong to that row alone (Net at each fee, ROI, Win, MaxDD, retention, Drag / Tail, deployed / equity, worst window), plus the changed parameters, the verdict and the reason. Filters and sort headers work as before. The heading keeps one phrasing on all four pages: `הגדרות שעברו את השלב — X מתוך Y`.
3. The gates matrix (`#gatesTbl`): gates are the vertical axis, configurations the horizontal axis, matching the filtered and sorted rows of table 1. Each cell shows the value the row reached, green where it passes and red where it fails, with the pass text under the value. The first row is frozen and shows the stage verdict: pass only when the stage's own conditions hold. Report-only gates never change the verdict: in Stages 2–4 that is `G5`; Stage 3 also reports `TAIL-REVIEW`; Stage 4 adds a separate eligibility row (`APPROVED` + positive Net + 50%+ retention versus parent); Stage 1 is a screen, so its matrix rows are Δ versus base, tail versus base, the risk path (report-only, never passes a row), and `Nbr` (G6, report-only); the verdict row passes only the profit path (Δ at or above the bar and tail within 5pp of base), and `G1`–`G4` were deferred, so they do not appear as values.

The columns keep one order in every dashboard, grouped by meaning:

1. Identity: `בלוק`, the configuration id (`הגדרה`). The first two columns stay in place at the side (`156px` + `84px`, code only). The Stage 3 track pill sits inside the block cell, never in its own column. The changed-parameters column sits third in every stage (identity incl. changed parameters, then performance, stage gates, decision).
2. Performance: `Net`, `ROI`, `Win`, `MaxDD`, `ROMAD`, `Drag / Tail` — in this relative order where the stage measures them, in every later fee or window column. `ROMAD` exists only in Stage 1; Stage 4 measures no `ROI` or `Win` (exceptions below).
3. Stage gates: the columns that belong to that stage only, such as `Δ/w`, retention, `Nbr` or the worst window.
4. Decision: the verdict (`פסק דין`), then the reason (`סיבת …`) in the last column.

Section titles are identical in Stages 1–4: `01` gates and thresholds, `03` method and selection rule, `04` results (`תוצאות`), `05` stage analysis from different angles, `06` inputs and run record. Do not add `ודירוג`, `ומדידות` or `זכאות` to a title; put that detail in the section note.

Recorded exceptions — the only columns a stage may omit, each with a note on the page:

- `ROMAD` is shown only in Stage 1; Stages 2–4 omit the column.
- Stage 1 has no `Win` column (the unit was computed two ways before a fix), its screening verdict reads `עבר סינון`, its `MaxDD` is in dollars, `Net לחלון` sits right after `Net 0%`, and `Δ לחלון מול הבסיס`, `ROI מול הבסיס`, `זנב מול הבסיס` and `Nbr (G6)` sit after the shared columns, before the verdict.
- Stage 4 is an ablation: it measures no `ROI`, `Win` or `ROMAD`, and inserts parent `Net`, retention versus parent with the paired 95% interval, and worst window between `Net 3%` and `MaxDD`, then verdict, eligibility (`זכאי`) and the eligibility reason. It has no single `DEFAULTS` row.

Number formats and colours are shared: `Net` totals `$255.00` with two decimals and a sign (`+$18.80`), `ROI` two decimals (signed in Stage 1, unsigned in Stages 2–3), percents whole (`51%`), `Drag / Tail` as `57% / 92%`. Colour is by meaning, green / amber / red: `Net` by sign, retention good at 100%+ / ok 50–99% / bad below 50%, `Nbr` good at 60+ / ok 50–59%, `Drag` good at 30% or less / ok to 50%, `Tail` good at 50% or less / ok to 80%, `MaxDD` bad above 25%, `ROMAD` (Stage 1 only) green above 0 / red below. Stage 1 per-window money keeps four decimals (`+$0.8243`) because window means are near zero.

Every row in section `04` is clickable (and keyboard-focusable): it opens one shared modal with the full row detail — identity, all measured metrics, gates and every parameter. Stage 1 opened this modal before; Stages 2–4 now use the same `#modal` / `#sheet` pattern and the shared `.modal` / `.sheet` / `.kv` classes in `dashboard.css`.

Section `05` opens in every stage with the account-value chart: `X` is the window number `0..n` (`0` = opening of window 1, `n` = closing of the last window), `Y` is account value in dollars (opening bankroll + cumulative Net; a window's opening value is the previous window's closing value). Each configuration is its own coloured line. The filter narrows by verdict (Stage 4 also offers eligible-only); the grouping recolours by configuration, verdict, block, and the stage group (Stage 2 promotion group, Stage 3 track, Stage 4 arm). Hovering pins a window and reads opening, closing and per-window Net for the nearest lines; legend chips toggle lines. Builders verify every series against its row Net before charting it ([`scripts/equity_series.py`](../scripts/equity_series.py)); Stage 1 currently shows the empty state because its per-window logs were cleaned after the runs, and the chart fills automatically when a rebuild reads a valid `drawdown.json`. The Stage 4 worst-window chart is not part of section `05` (operator request, 2026-12-14); the worst-window value stays in the section `04` table as report-only.

### Block and configuration IDs

Every dashboard and the hub show one canonical ID form. A block code is `NN-mnemonic`: a two-digit global number plus a short English name for the block's salient feature (for example `42-k-ep07-toxic`, `45-kelly-toxic`, `66-tox20-scale`). Numbers run in stage order with no gaps: Stage 1 takes `01`–`43`, Stage 2 takes `44`–`61`, Stage 4 takes `62`–`70`. Stage 3 introduces no new blocks. It reuses the Stage 2 numbers, so a setting keeps one code across both pages. A configuration code is `NN-letter`: the block number plus a letter by the configuration's order inside the block (`#1` is `a`, `#2` is `b`). For example, block `45-kelly-toxic` holds settings `45-a` to `45-e`, and a Stage 4 parent reads `44-b`. Source sweep names (`S1-42-...`, `S2-01b-...`) stay unchanged in sweep folders, build inputs and historical plan and ledger documents. The canonical codes map from those source names in each template, so a rebuild keeps the same display. Identity columns are uniform in every results table: block `156px`, config `84px`, one line, code only. Badges and descriptions stay out of the identity cells (the Stage 3 track pill sits inside the block cell). The §02 candidate matrices keep one stage badge column of their own: track/group third in Stages 2–3, arm second in Stage 4. The row modal carries the full detail, including the Stage 4 parent code.

From Stage 6 onward, a parameter vector has one permanent candidate ID (`65-b`, `46-b`, `44-c`). It does not change with the stage or the arm. A run slot (`86-a`, `88-a`) is not a name. It is the position of one run inside a block and maps to the physical directory `NN-letter_candidate`. Dashboards and launcher output show the candidate ID as the identity and the block code as the run group. They do not show a run slot as a name. Stages 1–5 tables keep their recorded codes.

The header row, the two identity columns and the `DEFAULTS` row stay fixed while the table scrolls. The `DEFAULTS` row prints the baseline measurements, so a reader can compare each row against it. The class is `.res-wrap` in [`dashboard.css`](dashboard.css).

All four stage pages share one style file: [`dashboard.css`](dashboard.css). Each build script reads that file and inlines it into the page through the `__SHARED_CSS__` placeholder, so the committed `tournament-hub.html` stays self-contained and the pages cannot drift apart. Edit only `dashboard.css` for style.

All four stage pages are in Hebrew and read right to left: `<html lang="he" dir="rtl">`. The style file uses logical properties (`inline-start`, `inline-end`), so the layout mirrors without a second sheet. Numbers, config ids and gate names stay in Latin script inside `<bdi dir="ltr">`, so each one reads left to right and does not move in the run. One number, one `<bdi>`. A Hebrew word such as מתוך stays outside the two. Do not put the whole phrase `5 מתוך 49` inside one `<bdi dir="ltr">`: the two numbers swap.

Stage 1 states that it has no gates: `G1`–`G4` were deferred, so it screens and promotes. Stage 2 lists the six amended gates. Stage 3 adds the two track tail bounds. Stage 4 lists its eligibility rule (APPROVED verdict, positive Net, 50%+ retention versus parent).

## Quick Links

- [Unified Tournament Hub (HTML)](tournament-hub.html)
- [Stages 0–8a/8b Roadmap](general/roadmap.md)
- [Stage 1 Split A Dashboard](stage-1/dashboard/stage-1-dashboard.html) · [Section order](#dashboard-section-order)
- [Stage 2 Dashboard](stage-2/dashboard/stage-2-dashboard.html) · [Plan](stage-2/plan.md)
- [Stage 3 Dashboard](stage-3/dashboard/stage-3-dashboard.html) · [Results](stage-3/ledger/results.md)
- [Stage 4 Dashboard](stage-4/dashboard/stage-4-dashboard.html) · [Results](stage-4/ledger/results.md)
- [Stage 5 Dashboard](stage-5/dashboard/stage-5-dashboard.html) · [Plan](stage-5/PLAN.md) · [Results](stage-5/ledger/results.md)
- [Stage 6 Plan](stage-6/PLAN.md) · [Stage 6 README](stage-6/README.md) · [Stage 6 Dashboard](stage-6/dashboard/stage-6-dashboard.html)
- [Stage 7 Plan](stage-7/PLAN.md) · [Stage 7 README](stage-7/README.md) · [Stage 7 Dashboard](stage-7/dashboard/stage-7-dashboard.html)
- [Project State](../PROJECT_STATE.md) · [Documentation Index](../docs/README.md)
