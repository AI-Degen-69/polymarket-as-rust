# Forward verdict bundle — `fwd-20261128-cand_b_v1` (404 windows)

**Status:** evidence bundle. Read-only record of one verdict run.
**Verdict:** `UNDETERMINED`. Reason: the day-clustered interval is binding.
**Verdict date:** `2026-12-01`.
**Rule:** [../forward-testing-400-window-decision-rule.md](../forward-testing-400-window-decision-rule.md).
**Runner:** [../../scripts/forward_window_verdict.py](../../../scripts/forward_window_verdict.py).

## 1. Why this directory exists

The campaign artifacts are untracked. `logs/` and `*.jsonl` are gitignored by
[CONSTRAINTS.md](../../../CONSTRAINTS.md). The raw tapes total `33 GB`.

Before this bundle, no one could recompute the verdict from a clone of `main`.
Every number lived in a local worktree.

This bundle carries the smallest record that reproduces the verdict: the
per-window rows, the runner output, and the input hashes. It changes no
threshold, metric, or figure.

## 2. Files

| File | Contents |
| :--- | :--- |
| `windows_paired.csv` | `405` window rows. One row per paired window. `404` rows carry `used_in_verdict=true`. |
| `verdict.json` | The runner output for this dataset, unedited. |
| `captures.csv` | `32` captures: `30` used, `2` rejected. Provenance and hashes per capture. |
| `inputs.sha256` | SHA-256 of the two uncommitted verdict inputs and of every paired report and tape. |
| `build_bundle.py` | Regenerates the two CSV files and `inputs.sha256` from the campaign artifacts. |
| `verify_bundle.py` | Recomputes the verdict from the two CSV files and compares it with `verdict.json`. |

## 3. Result under record

| Figure | Value |
| :--- | :--- |
| Windows used | `404` of `405` rows |
| Captures used | `30` |
| Distinct UTC dates | `4` |
| Delta total | `+$7.1592` |
| Delta per window | `+$0.017721` |
| Delta standard deviation | `$0.913938` |
| Baseline notional per window | `$7.5058` |
| Return per window | `+0.2361%` |
| Return standard deviation | `12.1764%` |
| Window CI95 | `[-0.9522%, +1.4163%]` |
| Day-clustered CI95 | `[-0.9799%, +1.0809%]` |
| Windows for `±1%` | `570` |
| Verdict | `UNDETERMINED` |

All six guardrails pass. See `verdict.json` for the values.

## 4. Exclusions

The runner excluded one window and rejected two captures.

| Item | Reason |
| :--- | :--- |
| `btc-updown-5m-1795966200` (`29-11_14-20-42Z_1h19m19s_13w`, row `source_index=261`) | `incomplete_window` |
| `28-11_18-30-52Z_1h19m28s_15w.incomplete` | `integrity_ok_false`, `no_paired_verification` |
| `01-12_15-33-06Z_3m47s_1w.incomplete` | `integrity_ok_false`, `no_paired_verification` |

The runner reports `9` capture-filter drops: `8` `feed_gap_events` and `1`
`incomplete_window`.
`PROJECT_STATE.md` reports `8` drops from `6` truncated captures, read from
`reports/collection_progress.json`.
The two counters come from different sources. This bundle records the runner
figure and does not reconcile the difference.

## 5. Recompute the verdict from this bundle

`verify_bundle.py` needs only Python 3 and the two CSV files. It rebuilds the
returns, both bootstrap intervals, and all six guardrails.

```powershell
cd "C:\Users\Tiger\Agents\Projects\AI Trading\polymarket-as-rust"
rtk python docs\forward-verdict-404w\verify_bundle.py
```

Expected output ends with `RESULT: all checks passed`.

Optionally pass `--campaign-dir <path>` to also re-check the report hashes in
`captures.csv` against the campaign directory.
Run this verifier after any rebuild in section 6.

## 6. Rebuild the bundle from the campaign

Run these from a clone with access to the campaign directory. This rebuilds the
bundle from the raw artifacts, not from the committed CSV files.

```powershell
cd "C:\Users\Tiger\Agents\Projects\AI Trading\polymarket-as-rust"
$camp = "C:\Users\Tiger\.gemini\antigravity\worktrees\polymarket-as-rust\forward-campaign-fwd-20261128-cand-b-v1\logs\forward-testing\fwd-20261128-cand_b_v1"

rtk python scripts\forward_window_verdict.py --windows "$camp\analysis\windows_paired.json" --campaign-dir $camp --fills "$camp\analysis\fills.json" --json docs\forward-verdict-404w\verdict.json

rtk python docs\forward-verdict-404w\build_bundle.py --campaign-dir $camp

rtk python docs\forward-verdict-404w\verify_bundle.py
```

`build_bundle.py` writes `windows_paired.csv`, `captures.csv` and `inputs.sha256`
into this directory. It reads the campaign read-only.
On the recorded dataset it reproduces the committed files byte for byte, so
`git status` stays clean after a rebuild.
Git normalises line endings on commit. A clone with `core.autocrlf=false` may
show line-ending-only changes after a rebuild.
If a row changes, the dataset changed. Do not hand-edit a row.

## 7. Column notes

`windows_paired.csv` holds these groups.

- Identity: `source_index`, `utc_date`, `capture`, `window_index`, `market_slug`, `winning_outcome`.
- Acceptance: `base_complete`, `cand_complete`, `used_in_verdict`.
- Outcome: `base_net_pnl_usd`, `cand_net_pnl_usd`, `delta_usd`.
- Scale: `baseline_notional_usd`, `delta_return_pct`.
- Activity: fill and merge counts per arm.
- Risk: stranded shares, dust ticks, flatten attempts, flatten executions, fees per arm.

`delta_return_pct` uses the mean baseline notional over all `404` windows, which
is `$7.5058`. It does not divide by its own row's notional.
The runner works the same way.

`source_index` is the row position in the source `windows_paired.json`.
**Row order is part of the input.** The pre-registered window bootstrap draws by
position with a fixed seed. Re-sorting the CSV changes the window-level interval.
When that happens, `verify_bundle.py` reports a window-CI mismatch and the other
checks still pass.

## 8. Provenance

| Item | Value |
| :--- | :--- |
| Engine binary SHA-256 | `a027c322fd8167393186768811b53c49d354f879be48f51a32f76c1c87742cdf` |
| Strategy config SHA-256 | `0527314db758ca90f6fb44c4fd9457efb6f7b46131c21dbe852f632319361eac` |
| Engine commits in the manifests | `7059363ae2a93f64cda376ee3a1dbbafd736e68a`, `64da9dac365f8d36131d240d7992ad4bb799b912`, `d8fb14bbc04e` |
| Binary and config across all `32` captures | identical |

`captures.csv` lists the commit per capture. The manifests record three commits
across the campaign. All `32` captures record the same binary and the same
strategy config, and every manifest records `git_dirty: false`.
The decision rule names `7059363` as the engine commit. Later captures were
replayed from worktrees that carry extra commits, with the same binary.
The executed code is identical across arms. The commit field is build provenance,
not strategy identity.

`capture_sha256` is carried from each paired verification report. It was computed
when the capture was verified. This bundle does not re-read the `33 GB` of tapes.
`report_sha256` and the two input hashes were computed on `2026-12-01` on the
campaign machine.

## 9. Limits

- The bundle holds no fill-level rows and no raw tapes. Notional is the only fills-derived column.
- The bundle cannot re-derive `fills.json`. It can reproduce every verdict figure, and that is all it claims.
- Capture hashes are carried, not recomputed. A tape change would not show here.
- The `9` versus `8` capture-filter drop count stays unresolved.
- This bundle records one verdict run. It is not a new evaluation and it reopens no pre-registered threshold.
