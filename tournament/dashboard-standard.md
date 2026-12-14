# Tournament Dashboard Standard

Every stage dashboard (Stage 1–8) and the tournament hub follow this standard.
Do not invent a new layout. Copy the canonical implementation in
`tournament/stage-4/dashboard/template.html` (and its siblings in
`tournament/dashboard.css`) and adapt only stage-specific data.

Last aligned: Stage 2 (PR #277), Stage 4 (PR #278), KaTeX restore + conditions
order/rename + paragraph cleanup (PR #280), Stage 3 conditions update (PR #279).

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
Notes in Sections 04/05/06 stay.

Shared design tokens and components live in `tournament/dashboard.css`.
The build inlines it via the `__SHARED_CSS__` placeholder. Page-local style
overrides belong in one scoped `<style>` block after `__SHARED_CSS__` in the
template (see Section 3.4 for the only sanctioned override).

## 2. Section 01 — candidates

Use the shared `candMatrix` template (canonical code in Stage 4):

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
| `_USD` | absolute money | `IS_NET_0_USD`, `NET_0_USD`, `LOG_SYNC_N` is count-based, its tolerance is USD |
| `_USD_W` | money per window | `DAY_CI95_LO_USD_W`, `DELTA_NET_0_USD_W` |
| `_PCT` | percent / ratio | `CHRON_RET_PCT`, `MAX_DD_PCT`, `NBR_PCT` |
| `_PP` | percentage points | `TAIL_DELTA_PP` |

Segment/level words go before the unit: `IS_`, `OOS_`, `PARENT_`, `CHRON_`,
`MAX_`, `DAY_`. Never invent a suffix. If a new measurement fits none of
these, propose the suffix in the PR description before merging.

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
3. Write the formula in KaTeX only (see 3.5): `\(...\)`, English words in
   `\text{}`, fractions with `\frac`, conditionals with `\mid`, money `\$`,
   percents `\%`.
4. Add it to the gates matrix JS in the stage template: `ACTIVE_GATES`
   (in 3.2 order), `gatePass()` (preserving the legacy `FAIL(Gx)` verdict
   override), `gateVal()`, and the `gates` array `{id, sub}` in the same
   order. Keep `gatePass()` backward-compatible with existing record fields:
   `gate.is`, `gate.oos`, `gate.retention`, `gate.maxdd`, `gate.neighbors`,
   row `net0`, row `retention` (vs parent), row `eq`.
5. Update any caption that enumerates condition IDs, in the same order.
6. Screenshot Section 02 in Preview and confirm no formula wraps (see 7).

### 3.4 Layout (exact)

No `legend-bar`, no `crit-head`, no `crit-card`. Plain `div.crit-list` with
single-line rows:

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
- `LOG_SYNC_N`: `\(\text{Sample Size} = 903\ \wedge\ \left|\text{Sum of window logs}-\text{NET\_0\_USD}\right| \le \$0.005\)`
- `IS_NET_0_USD`: `\(\text{median}_{200\ \text{splits}}\left[\text{Sum of PnL in }70\%\text{ of windows}\right] > \$0\)`
- `OOS_NET_0_USD`: `\(\text{median}_{200\ \text{splits}}\left[\text{Sum of PnL in remaining }30\%\right] > \$0\)`
- `NET_0_USD`: `\(\text{Sum of PnL (all 903 windows)} > \$0\)`
- `DAY_CI95_LO_USD_W`: `\(\text{Lower }95\%\text{ CI (10,000 UTC-day resamples)} > \$0/\text{w}\ \text{@ 40ms, 100ms}\)`
- `DELTA_NET_0_USD_W`: `\(\text{Avg PnL/w}-\text{Base Avg PnL/w} \ge +\$0.03/\text{w}\)`
- `CHRON_RET_PCT`: `\(\frac{\text{Avg PnL/w (last 30\%)}}{\text{Avg PnL/w (first 70\%)}}\times100\% \ge 50\% \mid \text{Avg PnL/w (first 70\%)} > \$0\)`
- `PARENT_RET_PCT`: `\(\frac{\text{Variant NET\_0\_USD}}{\text{Parent NET\_0\_USD (Stage 3)}}\times100\% \ge 50\% \mid \text{Parent NET\_0\_USD} > \$0\)`
- `MAX_DD_PCT`: `\(\max_{\text{time}}\frac{\text{Peak Equity}-\text{Current Equity}}{\text{Peak Equity}}\times100\% \le 25\% \mid \text{IS\_NET\_0\_USD} > \$0\)`
- `NBR_PCT`: `\(\frac{\text{Passing adjacent configs (1 step, 1 param)}}{\text{Total adjacent configs in block}}\times100\% \ge 60\% \mid \text{Adjacent configs} \ge 1\)`
- `TAIL_DELTA_PP`: `\(\text{Tail\%}-\text{Base Tail\%} \le +5\text{pp}\)`

Eligibility derivation: a config is eligible only if every condition in
Section 3.2 passes (logical AND) and the recorded verdict is `APPROVED`
where the stage has verdicts. `eligOf()` derives this from gate values
(null never passes), never from a payload flag alone. `MIN_SAMPLE_N` comes
from the window count (`eq` length, else `M.windows`); `LOG_SYNC_N` from
`eq` length plus `|last eq − net0|`.

## 4. Section 03 — results

- Starts directly with the main results table. The verdict strip goes below
  the gates table, before Section 04.
- Default filter on load: approved/eligible configs (per that stage's
  existing verdict logic), with a toggle to view all rows. No text search
  input in the results toolbar (remove the element and its JS wiring;
  block/arm/state filters stay).
- Frozen `DEFAULTS` reference row on top of tbody (Stage 4 pattern:
  `def-badge` DEFAULTS, `בסיס`, `—` cells, pill `בסיס`), column-count matched.
- Column groups, contiguous, classes on both `th` and `td`:
  - `.cg-id` — block, config, params
  - `.cg-perf` — Net, ROI, Win, MaxDD, Deployed, Returned, Equity, Drag/Tail
  - `.cg-gate` — retention measures, neighbours, other pass measurements
  - `.cg-verdict` — verdict, eligible, reason
  Assign any new column by meaning to exactly one group and extend header,
  rows, and defaults row together. Add `.res-group-legend` with the four
  Stage 4 pills (זהות ופרמטרים / ביצועים / מדידות מעבר / פסק דין וזכאות).
- Sticky header and sticky first two identity columns come from
  `dashboard.css` (`.res-wrap`). The table must sit inside `.res-wrap`; do
  not add page-local CSS for this.
- Second table: heading and first column header are both `תנאי מעבר`. Rows
  are the active conditions only (Section 3.2 order). The frozen verdict row
  on top requires all conditions (AND).

## 5. Data contract (what the templates expect)

Per row: `block`, `arm`/`group`/`track`, `id`, `parent`, `params{...}`,
`measured`, `net0`, `net3` (optional), `parentNet`, `retention` (vs parent,
percent), `worst` (optional), `gate{is, oos, retention, maxdd, neighbors,
verdict}` (legacy keys acceptable), `eligible`, `eq[]` (cumulative
per-window PnL), `paired` (optional).

Meta: `windows`, `blocks`, `scored`/`planned`, `dates`, `status`, `source`,
`checklist`, `pool`, `binary`, `record`, `built`, `sha`.

## 6. Sync and build rules

- The committed built HTML is the durable record. Sync it from the template
  by expanding placeholders only: `__SHARED_CSS__` → `tournament/dashboard.css`,
  `__DATA__` → the exact payload extracted from the current built HTML
  (Stage 1: `const D = ...;`, Stages 2/3/4: `const DATA = ...;`).
- Do not run a stage `build_dashboard.py` blindly: it rewrites meta and
  `record.json`. If you must rebuild from logs, follow that stage's script
  instructions and treat any `record.json` change as a deliberate, reviewed
  part of the PR.
- Never change data values, meta values, or counts as part of a layout PR.

## 7. Verification (required evidence in every dashboard PR)

1. Preview screenshots of Sections 01–03: 0 `.katex-error` elements, every
   formula on one line (`scrollWidth <= clientWidth` for every `.crit-val`),
   no overflow anywhere.
2. Counts unchanged: approved/eligible and scored row counts identical
   before/after (state the numbers).
3. `node --check` passes on each synced HTML main script.
4. Sync proof: built HTML equals template + `dashboard.css` + byte-identical
   DATA payload.
5. `git diff --check` clean; diff touches only the intended dashboard files.

## 8. Future stage checklist

1. Copy Stage 4's `template.html` and `build_dashboard.py` as the starting
   point. Rename only: title, eyebrow/H1/sub, PLAN.md link, stage-specific
   JS ids the script depends on, and DATA builder specifics.
2. Define the stage's conditions first (Section 3 naming + order). Write
   them into the Hub accordion, then the dashboard. Notes must match verbatim.
3. Build the candidate matrix columns from the stage's real params (Section 2:
   run-level = `arg-col`, model = `param-col`; document `CAND_DEFAULTS`
   baselines in the PR).
4. Provide rows/meta per the data contract (Section 5), including `eq[]` if
   the stage has sample-size/log-sync conditions.
5. Run Section 7 verification before opening the PR.
