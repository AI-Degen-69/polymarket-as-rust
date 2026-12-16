# Tournament Dashboard Standard

Every stage dashboard (Stage 1–8) must follow this standard, and the hub
accordions must follow Section 3's naming, order, formulas, and notes.
Do not invent a new layout. The canonical implementation is the shared
page module: shell `tournament/dashboard-page.html`, renderer
`tournament/dashboard_page.py`, shared script `tournament/dashboard-page.js`
(shared styles: `tournament/dashboard.css`). Adapt only stage-specific copy
(`page.html`), stage script logic (`page.js`), and builder data.

This document is a static design specification. It describes how every
tournament dashboard is built — in every case, at every stage, present and
future. It does not track migration state: which dashboards have been
aligned, when a change landed, or what remains open. That history lives in
git and pull requests, not here. When a dashboard and this document
disagree, this document governs and the dashboard is brought into line.

## 1. Page structure (all stage dashboards)

Sections in this exact order, tags 01–06:

| Tag | Heading |
|---|---|
| 01 | מועמדים והגדרות שנבחנו |
| 02 | דרישות מעבר (תנאים למעבר שלב / קידום) |
| 03 | תוצאות |
| 04 | ניתוח השלב מכיוונים שונים |
| 05 | קלטים ויומן ריצה (Stage 2: קלטים, הרכב חלונות ויומן ריצה) |
| 06 | מה כדאי לדעת |

No filler paragraphs: no `kpi-warn` under the KPIs, no `p.note` under headings
01/02/03, no `legend-inline` in Section 01, no `chart-cap` under the results,
gates, or equity cards, no small-print paragraph under the results table.
Notes in Sections 04/05/06 stay, including `chart-cap` on Section 04
analysis chart cards.

Shared design tokens and components live in `tournament/dashboard.css`.
The build inlines it via the `__SHARED_CSS__` placeholder. The shell carries
the one sanctioned page-local `<style>` override block after
`__SHARED_CSS__` (Section 3.4, identical on every stage); do not add
per-stage style blocks.

## 2. Section 01 — candidates

Use the shared `initCandMatrix` in `tournament/dashboard-page.js` (each
stage passes its `CAND_*` config and `candRows()`):

- Filters: search `cmQ`, block select `cmBlock`, checkboxes `cmChanged`
  ("הצג רק פרמטרים שהשתנו") and `cmHideNA` ("הסתר עמודות לא מוגדרות"), count text
  `<shown> מתוך <rows> שורות · <cols> עמודות פרמטר`.
- Three sticky identity columns (`col-stick-1/2/3`): block, config, third
  identity column (track/group/arm).
- Parameter columns: run-level columns get class `arg-col` (amber top border),
  model parameters get `param-col` (teal top border). Decide per column by
  meaning: set per run/block = arg; varied per config = param.
- Frozen `defaults-row` on top of tbody: sticky cells read `DEFAULTS` /
  `DEFAULTS.json` / `—`, then one cell per parameter column showing the
  baseline value from `CAND_DEFAULTS`.
- Trailing status column (Stage 4 canonical): `he-col` header `סטטוס`, pill
  `נמדד`/`ממתין` by `measured`, defaults-row cell `—`.
- Cell coloring: `val-on` for on, `val-off` for off, `val-mod` when the value
  differs from the column baseline in `CAND_DEFAULTS`, plain `.v` when equal,
  `cell-na` (diagonal) when undefined. Sticky header comes from
  `.matrix-wrap` in `dashboard.css`.
- If the stage record stores only per-block varied params, do **not** fall
  back to `CAND_DEFAULTS` for display (a missing key stays diagonal instead of
  showing a default that may not match the block's parent). Baselines then
  drive coloring and the changed-columns filter only.

## 3. Section 02 — pass conditions

### 3.1 Naming convention

Every condition ID is `<MEASURE>_<UNIT>` (underscores between words):

| Suffix | Meaning | Example |
|---|---|---|
| `_N` | count | `MIN_SAMPLE_N` |
| `_USD` | absolute money | `IS_NET_0_USD`, `NET_0_USD` |
| `_USD_W` | money per window | `DAY_CI95_LO_USD_W`, `DELTA_NET_0_USD_W` |
| `_PCT` | percent / ratio | `CHRON_RET_PCT`, `MAX_DD_PCT`, `NBR_PCT` |
| `_PP` | percentage points | `TAIL_DELTA_PP` |

Segment/level words go before the unit: `IS_`, `OOS_`, `PARENT_`, `CHRON_`,
`MAX_`, `DAY_`. Never invent a suffix. If a new measurement fits none of
these, propose the suffix in the PR description before merging.
`LOG_SYNC_N` keeps `_N`: its primary measure is the window count, the
$0.005 tolerance is secondary.

### 3.2 Fixed order

Conditions always appear in this group order. Within a group, prerequisites
come before dependents; a conditional gate (`| given X`) always appears
after `X`.

1. **Sample validity:** `MIN_SAMPLE_N`, `LOG_SYNC_N`
2. **Absolute money (USD):** `IS_NET_0_USD`, `OOS_NET_0_USD`, `NET_0_USD`
3. **Per-window money (USD_W):** `DELTA_NET_0_USD_W`, `DAY_CI95_LO_USD_W`
4. **Retention ratios (PCT):** `CHRON_RET_PCT`, `PARENT_RET_PCT`
5. **Risk and context:** `MAX_DD_PCT`, `NBR_PCT`, then `*_PP` measures

### 3.3 How to insert a new condition

1. Name it per 3.1. Place it per 3.2 (group, then after its prerequisite).
2. Add the row to the Hub accordion for that stage (row + `acc-preview`
   order). Write the Hebrew note in Hub style: one or two plain sentences,
   thresholds inline. The dashboard note must match the Hub verbatim.
   Hub rows use `div.crit-var`/`div.crit-val`/`div.crit-note`; dashboard
   Section 02 rows use the `span` version in 3.4.
3. Write the formula in KaTeX only (see 3.5): `\(...\)`, English words in
   `\text{}`, fractions with `\frac`, conditionals with `\mid`, money `\$`,
   percents `\%`.
4. Add it to the gates matrix config in the stage `page.js` (rendered by
   `initGatesMatrix` in `tournament/dashboard-page.js`): `ACTIVE_GATES`
   (in 3.2 order), `gatePass()` (preserving the legacy `FAIL(Gx)` verdict
   override), `gateVal()`, and the `gates` array `{id, sub}` in the same
   order. Keep `gatePass()` backward-compatible with existing record fields:
   `gate.is`, `gate.oos`, `gate.retention`, `gate.maxdd`, `gate.neighbors`,
   row `net0`, row `retention` (vs parent), row `eq`.
5. Update any remaining count or enumeration (KPI subtext, verdict-row
   subtitle) to the new condition count and order.
6. Screenshot Section 02 in Preview and confirm no formula wraps (see 7).

### 3.4 Layout (exact)

Stage dashboards only: no `legend-bar`, no `crit-head`, no `crit-card`.
Plain `div.crit-list` with single-line rows. (Hub accordions keep their
`crit-head` header row; see 3.3 step 2.)

```html
<div class="crit-row"><span class="crit-var">MIN_SAMPLE_N</span><span class="crit-val">\(\text{Sample Size} \ge 400\)</span><span class="crit-note">...</span></div>
```

Insert this exact scoped style after `<style>__SHARED_CSS__</style>`:

```css
.crit-list{direction:ltr;text-align:left}
.crit-row{grid-template-columns:185px 1fr 320px}
.crit-row>:nth-child(1){text-align:center}
.crit-row>:nth-child(2){text-align:center;align-self:stretch;display:flex;align-items:center;justify-content:center;border-inline-start:1px solid var(--line);border-inline-end:1px solid var(--line)}
.crit-var{font-family:var(--mono);font-size:12px;font-weight:600;color:var(--teal);letter-spacing:.01em}
.crit-val{background:transparent;border:0;border-radius:0;padding:0;overflow:visible}
.crit-val .katex{font-size:1.35em}
.res-wrap tbody tr.defaults-row{cursor:default}
@media(max-width:960px){.crit-row{grid-template-columns:1fr;gap:8px}.crit-row>:nth-child(2){border:0;align-self:auto}}
```

Iron rules (learned from mistakes):

- English/ID column on the **left**: the list is LTR (`direction:ltr`).
- Text centered in the ID and formula columns; vertical borders only around
  the middle (formula) column, like a table.
- **No box** around the formula: transparent background, no border.
- KaTeX at exactly `1.35em`. `1.5em` wraps long formulas onto a second line.
- The Hebrew note stays normal RTL flow, right-aligned by `dashboard.css`.
  Never put `display:flex` on the note cell — it turns inline `<code>` chips
  into flex items and shatters the text flow.
- KaTeX is mandatory: CDN stylesheet + deferred `katex.min.js` +
  auto-render + the `renderMathInElement` DOMContentLoaded snippet, exactly
  as in Stage 4's `<head>`. Never native `.math` spans.
- Known limitation: at viewport widths of roughly 961–1150px the longest
  formulas (e.g. `LOG_SYNC_N`, fraction conditionals) can wrap inside the
  middle column. This is inherited from the canonical CSS above and applies
  to all stages equally. Fix it once, for all stages, in a separate change —
  do not improvise per-stage font sizes.

### 3.5 Canonical formulas (copy verbatim)

- `MIN_SAMPLE_N`: `\(\text{Sample Size} \ge 400\)`
- `LOG_SYNC_N`: `\(\text{Sample Size} = 903\ \text{AND}\ \left|\text{Sum of window logs}-\text{NET\_0\_USD}\right| \le \$0.005\ \text{@ 40ms, 100ms}\)`
- `IS_NET_0_USD`: `\(\text{median}_{200\ \text{splits}}\left[\text{Sum of PnL in }70\%\text{ of windows}\right] > \$0\)`
- `OOS_NET_0_USD`: `\(\text{median}_{200\ \text{splits}}\left[\text{Sum of PnL in remaining }30\%\right] > \$0\)`
- `NET_0_USD`: `\(\text{Sum of PnL (all 903 windows)} > \$0\)`
- `DELTA_NET_0_USD_W`: `\(\text{Avg PnL/w}-\text{Base Avg PnL/w} \ge +\$0.03/\text{w}\)`
- `DAY_CI95_LO_USD_W`: `\(\text{Lower }95\%\text{ CI (10,000 UTC-day resamples)} > \$0/\text{w}\ \text{@ 40ms, 100ms}\)`
- `CHRON_RET_PCT`: `\(\frac{\text{Avg PnL/w (last 30\%)}}{\text{Avg PnL/w (first 70\%)}}\times100\% \ge 50\% \mid \text{Avg PnL/w (first 70\%)} > \$0\)`
- `PARENT_RET_PCT`: `\(\frac{\text{Variant NET\_0\_USD}}{\text{Parent NET\_0\_USD (Stage 3)}}\times100\% \ge 50\% \mid \text{Parent NET\_0\_USD} > \$0\)`
- `MAX_DD_PCT`: `\(\max_{\text{time}}\frac{\text{Peak Equity}-\text{Current Equity}}{\text{Peak Equity}}\times100\% \le 25\% \mid \text{IS\_NET\_0\_USD} > \$0\)`
- `NBR_PCT`: `\(\frac{\text{Passing adjacent configs (1 step, 1 param)}}{\text{Total adjacent configs in block}}\times100\% \ge 60\% \mid \text{Adjacent configs} \ge 1\)`
- `TAIL_DELTA_PP`: `\(\text{Tail\%}-\text{Base Tail\%} \le +5\text{pp}\)`

Window counts and thresholds in these formulas are stage values (e.g. 903
is the Stage 3/4/5 pool): copy the structure, substitute the stage's own
total where a formula embeds it (`LOG_SYNC_N`, `NET_0_USD`).

Eligibility derivation: a config is eligible only if every condition in
Section 3.2 passes (logical AND) and the recorded verdict is `APPROVED`
where the stage has verdicts. `eligOf()` derives this from gate values
(null never passes), never from a payload flag alone. `MIN_SAMPLE_N` comes
from `winCount()`: `eq` length, else `gate.is_windows + gate.oos_windows`,
else `M.windows`. `LOG_SYNC_N` comes from `eq` length plus
`|last eq − net0|` on measured rows.

## 4. Section 03 — results

- Starts directly with the main results table. The verdict strip goes below
  the gates table, before Section 04.
- Default filter on load: passed configs in Stage 1 and approved/eligible
  configs in Stages 2–4 (per that stage's existing verdict logic; Stage 4
  `stateFilter="eligible"`, Stage 2 `resV="APPROVED"`). It is the
  first/active button in the `.filters`
  button group; the `""`/all button views every row. No text search
  input in the results toolbar (remove the element and all JS wiring.
  Block/arm/state filters stay.)
- Frozen `DEFAULTS` reference row on top of tbody: copy Stage 4
  `defaultsRowHTML()` cell-for-cell (`def-badge` DEFAULTS, `בסיס`,
  baseline note, `—` cells, pill `בסיס`), column-count matched.
- The status banner must match the current stage record. Use canonical
  condition IDs when naming gates. Keep legacy `FAIL(Gx)` values only where
  the page is displaying a historical recorded verdict.
- Column groups, contiguous, classes on both `th` and `td`:
  - `.cg-id` — block, config, params
  - `.cg-perf` — Net 0%, Net 3% (where reported), parent Net and worst
    window (Stage 4), ROI, Win, MaxDD, Deployed, Returned, Equity, Drag/Tail
  - `.cg-gate` — retention measures, neighbours, other pass measurements
  - `.cg-verdict` — verdict, eligible (where the stage derives it), reason
  Assign any new column by meaning to exactly one group and extend header,
  rows, and defaults row together. Add `.res-group-legend` with the four
  Stage 4 pills (זהות ופרמטרים / ביצועים / מדידות מעבר / פסק דין וזכאות).
- Sticky header and sticky first two identity columns come from
  `dashboard.css` (`.res-wrap`). The table must sit inside `.res-wrap`; do
  not add page-local CSS for this.
- Put the status-filter pills first and the block/track/group selectors plus
  row-count text right next to them on **one single horizontal row** inside one
  `.result-controls` panel (pills at `inline-start`, subtle vertical divider,
  dropdowns, and row-count pushed to `inline-end`). Narrow screens may wrap
  the toolbar below the pills cleanly.
- Every status-filter pill shows its count in parentheses. Compute counts
  from the full stage row set, independent of the selected block, track, arm,
  or group. Stage 1 shows passed, all, and risk counts. Stages 2–4 show
  approved/eligible, all, measured, and pending counts. Derive every count
  from the same predicate that applies that filter.
- Put the default active pill first, mark the selected pill visually, and set
  `aria-pressed` to match. Give each control group an accessible Hebrew label.
  Do not hardcode counts.
- Make each meaningful data column sortable with a native button inside its
  `<th scope="col">`. Use a pointer cursor, a visible `↕` indicator, and a
  minimum 24px target with a visible keyboard focus outline. Set
  `aria-description="Sortable"` on the button. Show `↑` or `↓` for the
  active direction. The first click on a new column sorts ascending; clicking
  it again reverses the order. Set `aria-sort` on the active header only and
  keep the column label as the button text.
- Compare numeric, money, percentage, and date cells by their underlying
  values; compare text with `Intl.Collator` using numeric sorting. Move the
  existing rows instead of rebuilding them. Keep every `DEFAULTS` row pinned
  above sorted data and any summary row pinned below it.
- Keep gate matrices in condition order and checklists in review order. Those
  tables are intentionally fixed because their row order carries meaning.
  Other simple data tables with a one-row header are sortable.
- Second table: heading and first column header are both `תנאי מעבר`. Rows
  are the active conditions only (Section 3.2 order). The frozen verdict row
  on top requires all conditions (AND); its subtitle states the actual
  active count (Stage 4: `כל 9 התנאים יחד (AND)`).

## 5. Data contract (what the page scripts expect)

Canonical (Stage 4-style) row: `block`, `arm`, `id`, `parent`, `params{...}`,
`measured`, `net0`, `net3` (optional), `parentNet`, `retention` (vs parent,
percent), `worst` (optional), `eq[]` (cumulative per-window PnL), `b0`
(equity-chart opening value, else 0), `paired` (optional), and
`gate{is, oos, retention (chron, not vs parent), maxdd, neighbors,
verdict, drag_tail, is_windows?, oos_windows?}` (legacy keys acceptable).
There is no row `eligible` field: eligibility is derived by `eligOf()`
(Section 3.5), never read from the payload. Legacy Stage 2 rows instead
carry `label` (the stage script parses it into params), `group`/`metric`,
`blockName`, and `gate.retentionR`/`chron_early_pw`/`chron_late_pw` plus
row `roi`/`win`/`deployed`/`returned`/`equity`. New stages use the
canonical row shape; do not rename fields a stage script already reads
in a layout-only PR.

Meta (common): `windows`, `blocks`, `dates`, `status`, `statusNote`
(Stage 4 banner prints it verbatim), `source`, `built`, `sha`,
`checklist[]`, `pool{}`, `binary{hash, time}`, `record{...}`.
`scored`/`planned` (Stage 4) and `configs`/`verdicts`/`groups` (Stage 2)
are stage-specific meta: keep the names the stage script reads.

## 6. Sync and build rules

- The committed built HTML is the durable record. Sync it by rendering
  through `tournament/dashboard_page.py`: the `dashboard-page.html` shell
  tokens are filled from the stage's `page.html` copy blocks and `page.js`,
  then placeholders expand only: `__SHARED_CSS__` → the contents of
  `tournament/dashboard.css`; `__CHARTS_JS__` → the contents of
  `tournament/dashboard-charts.js` (TradingView-style equity chart with nice
  round axis intervals and dual crosshair); `__PAGE_JS__` →
  `tournament/dashboard-page.js` (Stage 1 opts out with an empty `PAGE_JS`
  fragment); `__TABLE_SORT__` → the contents of
  `tournament/dashboard-table-sort.js`; `__DATA__` → the RHS object literal
  only, copied byte-for-byte from the current built HTML. Keep the stage
  script's own prefix (`const D =` for Stage 1, `const DATA =` for
  Stages 2–6): never nest a second `const`, and never re-serialize the JSON.
- Do not run a stage builder blindly (`build_data.py` for Stage 1,
  `build_dashboard.py` for Stages 2–4): it recomputes meta and rewrites
  the built HTML and `data.json` (Stages 3/4 also rewrite `record.json`).
  If you must rebuild from logs, follow that stage's script instructions
  and treat any `data.json`/`record.json` change as a deliberate, reviewed
  part of the PR.
- Never change quantitative data, run metadata, or counts as part of a layout
  PR. A verified status-copy correction may change `statusNote`; keep the
  builder, fallback record, and built HTML consistent without changing results.

## 7. Verification (required evidence in every dashboard PR)

1. Preview screenshots of Sections 01–03 at viewport ≥1200px: 0
   `.katex-error` elements, every formula on one line
   (`scrollWidth <= clientWidth` for every `.crit-val`), no page-level
   horizontal overflow. (961–1150px wrapping is the known limitation in
   3.4, not a new failure.)
2. Counts unchanged: approved/eligible and scored row counts identical
   before/after (state the numbers). Every pill count matches its filter
   predicate and stays fixed when the other selectors change.
3. Classic-script parse passes on `tournament/dashboard-page.js` and each
   stage `page.js` (for example `node --check` per file, or `vm.Script`;
   plain `node --check` alone misses a top-level `return`).
4. Sort proof: click each sortable header in both directions. Verify numeric
   order, exactly one `aria-sort`, and a pinned `DEFAULTS` row after every sort.
5. Sync proof: built HTML equals shell (`dashboard-page.html`) + stage
   `page.html`/`page.js` + `dashboard.css` + `dashboard-charts.js` +
   `dashboard-page.js` (except Stage 1) + the sorter source + byte-identical
   DATA payload. Reconstruct with `dashboard_page.render_page` and diff it
   against the built HTML (`git diff --no-index`).
6. `git diff --check` clean; diff touches only the intended dashboard files.

## 8. Future stage checklist

1. Start from the shared page module; do not copy a stage template (there
   is none). Write the stage's `dashboard/page.html` copy blocks (title,
   eyebrow/H1/sub, criteria, results head, analysis, inputs, notes,
   footer) and `dashboard/page.js` (status banner, KPIs, verdict strip,
   Section 04 charts, Section 05 tables, modal rows, stage maps such as
   `BLOCKCANON`/`PARENTNUM`/`ARM`, and the gates config passed to
   `initGatesMatrix`), plus a builder that assembles rows/meta and calls
   `dashboard_page.render_page`. Layout, the 01 matrix, results glue,
   gates assembly, and the modal come from the shell and
   `dashboard-page.js`; only stage-specific copy and logic are new.
2. Define the stage's conditions first (Section 3 naming + order). Write
   them into the Hub accordion, then the dashboard. Notes must match verbatim.
3. Build the candidate matrix columns from the stage's real params (Section 2:
   run-level = `arg-col`, model = `param-col`; document `CAND_DEFAULTS`
   baselines in the PR).
4. Provide rows/meta per the data contract (Section 5), including `eq[]`
   if the stage has `LOG_SYNC_N` or an equity chart. `MIN_SAMPLE_N` alone
   can use `gate.is_windows`/`oos_windows` or `M.windows` instead.
5. Run Section 7 verification before opening the PR.
6. Include `.result-controls` counts and the shared sortable-table helper in
   every new dashboard. Keep gate matrices and ordered checklists fixed.
