# Forward-Testing Smoke Test & Controlled Data Collection Protocol

**Branch:** `entry_selection_adverse_trend`  
**Commit (Pre-Doc):** `c1e3034de09f0085784c077c5936d35989025b46` (`git_dirty: false`)  
**Debug Binary SHA-256:** `1d514e1a23144171588237f0e33368a9783a7f5fab64fa3781c2161566b5b35d`  
**Baseline:** Config #6 (`DEFAULTS.json`, provisional research baseline)  
**Candidate:** `cand_b_admit_cancel` (frozen, replay-only opt-in)  
**Smoke Test Experiment ID:** `smoke-20261127-cand_b_v1`  

---

## 1. Exact Runtime Commands & Environment Configuration

All commands were verified directly against `target/debug/poly-as.exe --help`, `feeds --help`, `lifecycle --help`, [main.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/main.rs), [feeds_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/feeds_cmd.rs), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs), and [experiment_manifest.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/experiment_manifest.rs).

### 1.1 Core CLI & Pipeline Commands

1. **Market-data discovery and recording (`feeds --discover`):**

```powershell
.\target\debug\poly-as.exe feeds --discover --windows 4 --jsonl logs/forward-testing/<experiment_id>/raw/<stamp>_4w.inprogress.jsonl
```

2. **Finalizing a recording:**
   `poly-as feeds --discover --windows <N>` automatically waits for the next fresh 5-minute UTC boundary (unless `--allow-mid-window`), tracks each window via `WindowCaptureTracker`, holds `TRAILING_WINDOW_EXPIRY_GRACE_MS = 1500` (max `5000ms` extra wait) after window `N` expiry, drains all ring buffers, writes `feeds_summary`, and closes the JSONL writer ([feeds_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/feeds_cmd.rs#L274-L315)). In [forward_test_pipeline.py](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/scripts/forward_test_pipeline.py), `record` atomically promotes the verified `.inprogress.jsonl` file to `<stamp>_<actual_dur>_<retained>w.jsonl`, where `<retained>` counts only the windows that survive retention (Section 16). It promotes to `<stamp>_<actual_dur>_<observed>w.incomplete.jsonl` when no window survives or the run did not exit cleanly, and never overwrites existing files. Retention runs only on a clean exit, so the `.incomplete.jsonl` count is `observed_windows`, not `accepted_windows`.

3. **Validating recording completeness:**

```powershell
.\target\debug\poly-as.exe feeds --replay <raw_capture.jsonl> --replay-out <feeds_replay.jsonl>
$env:PYTHONDONTWRITEBYTECODE="1"; python -B scripts/forward_test_pipeline.py verify-capture --experiment-id <experiment_id> --input <raw_capture.jsonl>
```

4. **Running Lifecycle in Replay mode (`--source replay`):**

```powershell
.\target\debug\poly-as.exe lifecycle --source replay --input <raw_capture.jsonl> --jsonl <out.jsonl>
```

5. **Running Baseline Config #6 (frozen):**

```powershell
.\target\debug\poly-as.exe lifecycle --source replay --input <raw_capture.jsonl> --jsonl <baseline.jsonl> `
  --display stream --v-max 50 --base-size 20 --latency-ms 40 --queue-decay conservative `
  --gamma 0.12 --include-variance-spread true --min-spread-ticks 1 --max-combined-bid-micro 980000 `
  --max-cross-tick-loss-micro 80000 --max-entry-prob 0.8 --max-entry-price 0.65 `
  --lead-lag-threshold 0.015 --lead-lag-window-ms 1000 --lead-lag-cooldown-ms 1000 `
  --lead-lag-directional true --hedge-skew-mult 1 --cap-tier1-hedge true `
  --tier1-hedge-trigger-price off --entry-open-delay-secs 15 --entry-cutoff-secs 120 `
  --source-filter all --min-book-quality any
```

6. **Running `cand_b_admit_cancel` (frozen):**
   Identical to Baseline Config #6 plus:

```powershell
  --exp-entry-toxic-spread-micro 30000 --exp-entry-toxic-flow-window-ms 5000 --exp-entry-toxic-mode admit-cancel
```

7. **Comparing paired run manifests & deterministic repeat:**

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"; python -B scripts/forward_test_pipeline.py paired-replay --experiment-id <experiment_id> --capture <raw_capture.jsonl> --repeat-baseline
```

8. **Verifying finalization and accounting integrity:**
   `poly-as lifecycle` invokes `write_run_manifest_sidecar` at startup and `write_finalization_sidecar` after closing the JSONL file ([experiment_manifest.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/experiment_manifest.rs#L412-L464)). `paired-replay` verifies `compare_paired_manifests`, re-hashes `.manifest.json` and `.jsonl` against `.finalization.json`, checks `reconciliation_diff_micro == 0`, reconciles `window_end`/`fill`/`merge`/`order_lifecycle`/`entry_gate` events against `summary`, checks `baseline_run1` vs `baseline_run2` determinism, and writes `reports/<capture_id>.paired_verification.json`.

### 1.2 Environment Variable Contract (Zero Secrets)

`EngineConfig::from_env()` loads `.env` via `dotenvy::dotenv()` if present ([config.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/core-types/src/config.rs#L596-L611)). Therefore:

- `.env` **must not exist** in the working directory during recording or replay (`forward_test_pipeline.py` fails closed if `.env` exists).
- **Stripped environment prefixes:** `POLY_*`, `POLYMARKET_*`, `SIGNER_*`, `CLOB_*`, `RELAYER_*`, `CHAINLINK_*`, `NEX_*`, `GAMMA_*`, `AMOY_*`, `PMDATA_*`, plus all 29 engine override variables (`ENGINE_GAMMA`, `MAX_ENTRY_PRICE`, `EXECUTION_MODE`, `DRY_RUN`, etc.).
- **Explicit safe environment values set by the runner:**
  - `EXECUTION_MODE=paper`
  - `DRY_RUN=true`
  - `POLYBOLT_ENABLED=false`

---

## 2. Safety Verification

| Safety Boundary | Enforcement Mechanism | Source Evidence | Verified? |
|---|---|---|---|
| **No real-money order execution** | `lifecycle_cmd.rs` has zero imports from `execution`. `ClobRestClient` and `RelayerClient` are unreachable from `feeds` and `lifecycle`. | [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L10-L44), [clob_rest.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/execution/src/clob_rest.rs#L347-L664) | Yes |
| **Candidate isolated to Replay** | `--exp-entry-toxic-spread-micro` has no `DEFAULTS.json` or `EngineConfig` field and returns an error at startup unless `--source replay`. | [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L572-L584) | Yes |
| **No signing / wallet keys** | `.env` absent on disk, sensitive env prefixes stripped in subprocesses, `scan_object_for_secrets` returned 0 findings across all manifests and finalizations. | [forward_test_pipeline.py](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/scripts/forward_test_pipeline.py#L140-L162) | Yes |
| **Holdout & Dev isolation** | `assert_not_holdout_or_dev_path` blocks `logs/captures/`, `dev_captures_manifest.json`, Holdout `#22`, and `#24`–`#26`. | [forward_test_pipeline.py](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/scripts/forward_test_pipeline.py#L104-L121) | Yes |

---

## 3. Smoke Test Procedure & Stage A Results

### 3.1 Procedure

Ran 1 controlled 4-window capture session starting at a fresh 5-minute UTC boundary:

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"; rtk python -B scripts/forward_test_pipeline.py record --experiment-id smoke-20261127-cand_b_v1 --windows 4 --sessions 1
```

### 3.2 Stage A Observed Results

- **Raw Capture File:** [27-11_09-36-16Z_23m45s_4w.jsonl](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/logs/forward-testing/smoke-20261127-cand_b_v1/raw/27-11_09-36-16Z_23m45s_4w.jsonl)
- **SHA-256:** `5eef07fb52b82a5ca28589869c4062f2795b36bea1e6cf52f4f4d486a3b4de20` (`451,791,716` bytes, `1,677,958` lines)
- **Clock Preflight & Sync:** Initial preflight `+151ms` vs `binance_rest_ms`, in-session sync `+127ms` (`clob=+387ms`, `binance=+127ms`, `drift_exceeded=false`)
- **Capture Window Span:** `2026-11-27T09:40:00Z` to `2026-11-27T10:00:01Z` (`completed_requested_windows`, `requested=4`, `observed=4`, `completed=4`, `incomplete=0`)
- **Event Counts:** `poly_price_change=1,509,148`, `poly_book=7,939`, `poly_trade=3,963`, `poly_bba=1,346`, `poly_tick_size=12`, `binance_tick=155,533`, `feed_health=11`, `market_discovered=4`, `clock_sync=1`, `feeds_summary=1`
- **Feed Health:** `CLOB=Ready`, `Binance=Ready`, `PolyBolt=Disabled (local Binance TWAP canonical)`, `ring_overflows=0`, `stale_timeouts=0`, `disconnects=0`, `health_drops=0`
- **Completeness & Monotonicity (`feeds --replay`):** `feeds_replay_ok=true`, `total_lines=1677958`, `non_monotonic_rows=0`, `inner_non_monotonic_rows=0`, `invalid_lines=0`, `integrity_ok=true`

| Window | Slug | Start (UTC ms) | Expiry (UTC ms) | Events | Post-Expiry Events | Reached Expiry | Complete |
|---:|---|---:|---:|---:|---:|---|---|
| 1 | `btc-updown-5m-1795772400` | `1795772400000` | `1795772700000` | 339,677 | 991 | `true` | `true` |
| 2 | `btc-updown-5m-1795772700` | `1795772700000` | `1795773000000` | 430,019 | 906 | `true` | `true` |
| 3 | `btc-updown-5m-1795773000` | `1795773000000` | `1795773300000` | 414,097 | 986 | `true` | `true` |
| 4 | `btc-updown-5m-1795773300` | `1795773300000` | `1795773600000` | 494,148 | 1,517 | `true` | `true` |

---

## 4. Paired Replay Procedure & Stage B Results

### 4.1 Procedure

Ran independent Replay subprocesses (`baseline_run1`, `candidate_run1`, `baseline_run2`) on the exact Stage A capture:

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"; rtk python -B scripts/forward_test_pipeline.py paired-replay --experiment-id smoke-20261127-cand_b_v1 --capture logs/forward-testing/smoke-20261127-cand_b_v1/raw/27-11_09-36-16Z_23m45s_4w.jsonl --repeat-baseline
```

### 4.2 Paired Verification & Candidate Telemetry Results

Verification report: [27-11_09-36-16Z_23m45s_4w.paired_verification.json](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/logs/forward-testing/smoke-20261127-cand_b_v1/reports/27-11_09-36-16Z_23m45s_4w.paired_verification.json) (`all_passed: true`, `errors: []`).

- **Identical Inputs & Ordering:** All 3 runs report `input_capture_sha256 = 5eef07fb52b82a5ca28589869c4062f2795b36bea1e6cf52f4f4d486a3b4de20`, `ticks_evaluated = 11982`, identical 4-slug window sequence, and `out_of_order_events = 0`.
- **Shared Config & Binary Hashes:** All 3 runs share `git_commit_sha = c1e3034de09f0085784c077c5936d35989025b46`, `git_dirty = false`, `binary_sha256 = 1d514e1a23144171588237f0e33368a9783a7f5fab64fa3781c2161566b5b35d`, `strategy_config_sha256 = 0527314db758ca90f6fb44c4fd9457efb6f7b46131c21dbe852f632319361eac`, and `simulator_config_sha256 = d2f591b5bc896da5ff393bb3239c29aa5d37ed2c846e588853bc5152a6bd5b50`.
- **Isolated Candidate Settings:** Baseline runs have `candidate_settings = {enabled: false, mode: null, spread_threshold_micro: null, flow_window_ms: 5000}`. `candidate_run1` has `{enabled: true, mode: "admit-cancel", spread_threshold_micro: 30000, flow_window_ms: 5000}`.
- **Candidate Telemetry Observed:**
  - `entry_gate` events emitted: `339` (`entry_gate_evals=16564`, `entry_gate_activations=234`, `entry_gate_suppressions=113`, `entry_gate_cancels=20`)
  - Spread & flow ranges on emitted events: `spread_micro` in `[10000, 210000]` (`243` events `>= 30000`), `326` events with positive adverse flow, `234` flat events meeting both conditions.
  - `order_lifecycle` events: `1184` in `candidate_run1` (`296` each of `submitted`, `place_ack`, `cancel_requested`, `cancel_ack`, `cancel_latency_samples=296`, `max_cancel_latency_ms=40`), vs `1220` (`305` each) in `baseline_run1`.
  - **Smoke-Sample Fills Note:** Zero simulated fills occurred in this short 4-window smoke sample (`fills_count=0` in both Baseline and Candidate), which reflects actual market quote/trade distances during those 20 minutes. Fill-level telemetry fields (`is_partial_fill`, `order_original_size_micro`, `order_remaining_size_micro`, `queue_depth_state`, `volume_ahead_at_submit_micro`) are enforced in `lifecycle_report.rs` and verified by unit tests in both Rust (`telemetry_emits_order_lifecycle_partial_fill_unknown_depth_and_flatten_latency`) and Python ([test_forward_test_pipeline.py](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/scripts/test_forward_test_pipeline.py)).

---

## 5. Deterministic Baseline Repeat Results

- **Comparison Scope:** `baseline_run1.jsonl` vs `baseline_run2.jsonl` across all `25,213` JSONL lines (`event`, `ts_unix_ms`, `mono_ns`, and full `payload`, excluding only wall-clock profiling histograms `summary.{pricing_latency, risk_latency, total_latency}`).
- **Result:** `identical: true`, `diffs: []` (`0` differences across all `25,213` events).
- **Summary Parity:** `ticks_evaluated=11982`, `orders_submitted=57`, `orders_replaced=248`, `orders_canceled=57`, `orders_held=2653`, `cancel_latency_samples=305`, `windows_complete=4`, `windows_incomplete=0`, `reconciliation_diff_micro=0`.

---

## 6. Manifest & Accounting Integrity Results

| Run | Manifest SHA-256 (prefix) | Output JSONL SHA-256 (prefix) | Windows (C/I) | Reconcile Diff | Valid? |
|---|---|---|---|---:|---|
| `baseline_run1` | `8135a51065fe54d6...` | `87bf9a5606a50a9a...` | 4 / 0 | `0` micro-USDC | `true` |
| `candidate_run1` | `00424a7f91b4a248...` | `a5fc195c076bdfc1...` | 4 / 0 | `0` micro-USDC | `true` |
| `baseline_run2` | `945fe7cb3aa1d536...` | `8f02360498e0a9aa...` | 4 / 0 | `0` micro-USDC | `true` |

- `incomplete_window_mtm_pnl_micro == 0` and strictly separated from `realized_pnl_micro`.
- All `window_end`, `merge`, `fill`, `order_lifecycle`, and `entry_gate` sums match `summary` with zero unexplained difference.

---

## 7. Simulator Limitation Assessment (Part 5)

### 7.1 Limitation 1 — Atomic Zero-Delay Pair Merge Capital Recycling

- **Exact Code Path:** [accounting.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/paper-sim/src/accounting.rs#L180-L266) (`PaperLedger::record_fill` immediately runs `execute_pair_merge`), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L1522-L1552) (`build_registry_snapshot` computes `available_usdc_micro`), [station7_risk.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/risk-lifecycle/src/station7_risk.rs#L453-L540), and [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L2092-L2148) (`cap_order_size_for_leg`).
- **Affected Behavior:** Merging matched UP and DOWN shares immediately clears `cost_basis_up_micro`/`cost_basis_dn_micro` and credits `available_usdc_micro` on the same tick instead of waiting for Polygon/relayer settlement confirmation (`~15–30s`) and batch minimums (`SettlementConfig`).
- **Relative Bias & Ranking Impact:** **Does not flip ranking (non-blocking).** With `v_max=$50` (`two_leg_budget=$100`) and `base_size=20sh` (`~$10` per leg), normal merge turnover (`~1–2` merges per window) leaves ample capital headroom. Moreover, `cand_b_admit_cancel` only blocks or cancels *flat* Leg-1 entries, so Candidate turns over capital *at most as fast as* Baseline. Any capital-recycling optimism either affects both strategies equally or favors Baseline slightly, keeping Candidate's relative comparison conservative.
- **Conservative Mitigation / Sensitivity Check:** After collecting the 400–500w dataset, flag any window where rolling 15s merged notional + committed inventory exceeds `$100`, and verify paired outcomes exclude or re-check those windows under a conservative simulated settlement lockup.

### 7.2 Limitation 2 — Zero Passive Market Impact on Trade-Through Fills

- **Exact Code Path:** [fifo_book.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/paper-sim/src/fifo_book.rs#L522-L646) (`FifoPaperBroker::on_public_trade_inner` fills `min(remaining_size, trade_avail)` on `trade_price < order.price` without removing liquidity from future recorded book/trade events).
- **Affected Behavior:** During sell sweeps strictly below our resting bid, our simulated order fills without reducing the recorded downstream market trade flow or L2 depth seen on later ticks.
- **Relative Bias & Ranking Impact:** **Acceptable for relative mechanism testing (non-blocking), with monitoring.** Both strategies use identical quoting logic when active and identical `base_size=20` shares (small relative to L2 book depth). The exact behavioral divergence is that Baseline stays resting during wide-spread (`>=$0.03`) sell-flow windows while `cand_b_admit_cancel` suppresses or cancels flat bids there. Therefore, Baseline incurs *more* exposure to simulated trade-through prints during toxic sell sweeps, which is the genuine adverse-selection mechanism under test, though absolute fill frequency on thin sweeps can be optimistic.
- **Conservative Mitigation / Sensitivity Check:** In post-collection analysis, report the split between at-price (`trade_price == order.price`) and trade-through (`trade_price < order.price`) fills for both Baseline and Candidate, and run a sensitivity replay requiring larger print headroom (or `base_size=10` shares) before any live deployment.

---

## 8. Forward Data-Collection Command

Do **not** launch the multi-day campaign automatically from this verification run. Once ready to begin formal collection toward **400–500 complete windows across 7–10 UTC days**, run with a fresh formal experiment ID (never reusing `smoke-*`):

```powershell
# Run in repository root with no .env file present (15 windows ~= 75 minutes per session)
$env:PYTHONDONTWRITEBYTECODE="1"
python -B scripts/forward_test_pipeline.py record `
  --experiment-id fwd-20261127-cand_b_v1 `
  --windows 15 `
  --sessions 4 `
  --gap-secs 300
```

> [!NOTE]
> `400–500` complete windows (`~27–34` 15-window captures across `7–10` distinct UTC days) is an initial mechanism-confirmation target (~25–31 expected changed windows). It does **not** guarantee 80% statistical power on Net PnL, which was estimated at `1,500–3,000` complete windows.

---

## 9. Collection Directory Layout

Isolated strictly from `logs/captures/`, `scripts/dev_captures_manifest.json`, and locked Holdout files (`#22`, `#24`–`#26`):

```text
logs/forward-testing/<experiment_id>/
  raw/          # Immutable finalized <stamp>_<dur>_<retained>w.jsonl captures (.inprogress / .incomplete separated)
  metadata/     # experiment_identity.json, <capture_id>.metadata.json, <capture_id>.feeds_replay.jsonl
  manifests/    # <capture_id>/{baseline_run1,candidate_run1,baseline_run2}.{jsonl,manifest.json,finalization.json}
  reports/      # <capture_id>.paired_verification.json, collection_progress.{json,md}
```

---

## 10. Expected Artifacts & Immutable Experiment Identity

Every experiment directory locks `metadata/experiment_identity.json` on first write and refuses mixing runs if `git_commit_sha` or `binary_sha256` changes. Recorded identity fields:

- `experiment_id`, `created_utc`, `git_commit_sha`, `git_dirty`, `binary_sha256`
- `runtime_mode` (`option_b_feeds_discover_paired_replay`), `market_data_source`
- `feed_health_policy`, `simulator_version`, `baseline_config`, `candidate_config`, `candidate_settings`
- Per-capture `capture_sha256`, `start_utc`, `end_utc`, `window_slugs`, completeness summary, and per-run `.manifest.json` + `.finalization.json`.

Any code change to `cand_b_admit_cancel` or the simulator requires a **new** `--experiment-id`. Never aggregate results across incompatible binaries or configurations.

---

## 11. Collection Monitoring Instructions

Check collection progress at any time without computing strategy performance:

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"
python -B scripts/forward_test_pipeline.py progress-report --experiment-id fwd-20261127-cand_b_v1
```

Run paired replay verification on finalized captures as sessions accumulate:

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"
python -B scripts/forward_test_pipeline.py paired-replay --experiment-id fwd-20261127-cand_b_v1 --capture <path-to-raw.jsonl> --repeat-baseline
```

When all collection targets are met and all paired verifications pass, evaluate performance with capture-level clustering and separate incomplete-window MTM:

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"
python -B scripts/forward_test_pipeline.py progress-report --experiment-id fwd-20261127-cand_b_v1 --include-performance
```

---

## 12. Stop & Recovery Procedure

- **Graceful Stop:** Press `Ctrl+C` once. `forward_test_pipeline.py` forwards the interrupt to `poly-as`, waits up to 15s for `feeds_summary` flush, renames the file to `.incomplete.jsonl`, and writes metadata with `integrity_ok: false`. Retention does not apply to an interrupted run.
- **Never Resume Mid-Window:** Do not append to or replay `.inprogress.jsonl` or `.incomplete.jsonl` files in formal evaluation. Start a fresh session; `feeds --discover` automatically waits for the next clean 5-minute UTC boundary.
- **Duplicate / Overlap Protection:** `verify_capture_file` checks SHA-256 and window slugs against all existing `metadata/*.metadata.json` files and flags any duplicate or overlapping session.

---

## 13. Remaining Limitations

1. **Sample size:** Only `4` smoke windows were collected here; formal Gate M requires `>= 400–500` complete OOS windows across `>= 7–10` UTC days (`1,500–3,000` windows for 80% Net PnL power).
2. **Atomic pair merge:** Frees `available_usdc_micro` immediately without relayer settlement batching delay.
3. **Zero passive market impact:** Trade-through prints do not deplete downstream recorded tape.
4. **Live `poly-as lifecycle --source live`:** Remains baseline-only; paired comparison uses deterministic Option B replay on identical captured JSONL data.

---

## 14. Formal Acceptance Criteria

A forward-testing session is valid for inclusion only when ALL hold:

1. `capture.integrity_ok == true`. This requires a present `feeds_summary`, `outer_non_monotonic == 0`, `inner_non_monotonic == 0`, `clock_drift_exceeded == false`, `duplicate_of == []`, `overlaps_with == []`, no `ring_overflows_unattributed` issue, and no `no_complete_windows_retained` issue.
2. `capture.accepted_windows >= 1` and the filename count equals `capture.accepted_windows` (Section 16).
3. `paired_verification.all_passed == true` (`compare_paired_manifests` empty, `verify_finalization_integrity` empty, `reconciliation_diff_micro == 0`, `out_of_order_events == 0`, `git_dirty == false`).
4. Baseline repeat passes with `0` non-profiling diffs.
5. Only retained complete windows (`complete == true`, not overflow-damaged) enter realized paired Net PnL comparisons. Excluded windows enter no comparison.
6. Capture-level clustering (per-capture and per-UTC-day summaries) is reported alongside window-level metrics.

---

## Final Decision Table

| Check | Result | Evidence | Blocker? |
|---|---|---|---|
| Demo/recording is isolated from real execution | **PASS** | `lifecycle_cmd.rs` has zero `execution` import; `feeds_cmd.rs` uses read-only WS/Gamma; `.env` absent; sensitive env vars stripped; `scan_object_for_secrets` returned 0 findings | No |
| Smoke Test completed | **PASS** | `smoke-20261127-cand_b_v1` recorded `27-11_09-36-16Z_23m45s_4w.jsonl` cleanly (`rc=0`, `451,791,716` bytes, `1,677,958` lines) | No |
| Recording completeness verified | **PASS** | `observed_windows=4`, `completed_windows=4`, `incomplete_windows=0`, `shutdown_reason=completed_requested_windows`, `feeds --replay` `non_monotonic=0` | No |
| Baseline Replay passed | **PASS** | `baseline_run1` completed `11,982` ticks across 4/4 complete windows with `session_valid=true` | No |
| Candidate Replay passed | **PASS** | `candidate_run1` completed `11,982` ticks across 4/4 complete windows with `session_valid=true` and `entry_gate_activations=234` | No |
| Baseline repeat deterministic | **PASS** | `baseline_run1` vs `baseline_run2` compared `25,213` JSONL events with `0` non-profiling differences | No |
| Paired inputs identical | **PASS** | All 3 manifests share `input_capture_sha256 = 5eef07fb...`, `ticks_evaluated=11982`, and identical 4-slug window sequence | No |
| Manifests verified | **PASS** | `compare_paired_manifests` and `verify_finalization_integrity` passed with `0` mismatches across all 3 runs | No |
| Accounting reconciled | **PASS** | `reconciliation_ok=true`, `reconciliation_diff_micro=0`, realized PnL separated from incomplete-window MTM across all 3 runs | No |
| Telemetry complete | **PASS** | Candidate emitted `339` `entry_gate` events (`16,564` evals, `234` activations, `113` suppressions, `20` cancels) and `1,184` `order_lifecycle` events (`40ms` cancel ack); 0 fills occurred in this 4-window smoke sample | No |
| Remaining simulator limitations acceptable for relative comparison | **PASS** | Atomic merge and zero passive impact audited in Section 7; neither invalidates relative Baseline-vs-Candidate mechanism comparison | No |
| Multi-day collection command ready | **PASS** | `scripts/forward_test_pipeline.py` implemented, unit-tested (`12/12` pytest passed), and documented in Section 8 | No |

---

**READY TO START CONTROLLED DATA COLLECTION**

Exact PowerShell command to start controlled collection:

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"
python -B scripts/forward_test_pipeline.py record --experiment-id fwd-20261127-cand_b_v1 --windows 15 --sessions 4 --gap-secs 300
```

---

## 15. Pre-Launch Code Audit & Actual Runtime Behavior of `forward_test_pipeline.py`

Audited against [forward_test_pipeline.py](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/scripts/forward_test_pipeline.py) at commit `d5c8b5a15473fd1e9690ed89c56d432fee131543`, [feeds_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/feeds_cmd.rs), [window_gate.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/window_gate.rs), and [telemetry.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/core-types/src/telemetry.rs).

### 15.1 Exact Execution Flow (`record`)

When invoked with `record --experiment-id fwd-20261127-cand_b_v1 --windows 15 --sessions 4 --gap-secs 300`:

1. `cmd_record` (`forward_test_pipeline.py:1603-1704`) validates `--windows >= 1` and `--sessions >= 1`.
2. `prepare_experiment_dirs` (`line 226`) validates `experiment_id`, blocks `logs/captures/`, and creates `logs/forward-testing/<experiment_id>/{raw,metadata,manifests,reports}/` (`mkdir(parents=True, exist_ok=True)`).
3. `assert_no_dotenv` (`line 244`) fails closed if `.env` exists in the repository root.
4. `ensure_or_verify_experiment_identity` (`line 461`) requires `git status --porcelain` to be clean (`git_dirty == false`) and either writes `metadata/experiment_identity.json` with `O_EXCL` or verifies that `experiment_id`, `git_commit_sha`, and `binary_sha256` match the existing identity file.
5. `acquire_record_lock` (`line 402`) creates `logs/forward-testing/<experiment_id>/.record.lock` with `O_EXCL` containing `{"pid", "started_utc", "experiment_id"}`. If an existing lock holds a live PID, the run aborts immediately. If the PID is dead, the stale lock is removed once and re-acquired.
6. For `session_idx` in `1..=4`:
   - `reserve_unique_path` (`line 340`) atomically reserves `raw/<stamp>_15w.inprogress.jsonl` (`O_EXCL`, appending `-2`, `-3`, ... on collision).
   - `subprocess.Popen` launches `poly-as.exe feeds --discover --windows 15 --jsonl <inprogress_path>` with `cwd = REPO_ROOT` and `build_safe_env()`.
   - `poly-as feeds --discover` checks host clock offset, waits until the next fresh 5-minute UTC boundary (`window_gate.rs:146-220`), discovers 15 sequential 5m BTC markets via Gamma, records live Polymarket CLOB + Binance Spot WS streams, holds `TRAILING_WINDOW_EXPIRY_GRACE_MS = 1500` after window 15 expiry, drains rings, writes `feeds_summary`, and exits.
   - `verify_capture_file` (`line 614`) probes the `.inprogress.jsonl` file (`poly-as feeds --replay`, JSONL scan, completeness checks, SHA-256, duplicate/overlap checks).
   - `promote_capture_file` (`line 354`) moves the file via `os.link` + `unlink` (collision-safe `-2`, `-3`, ...) to `raw/<stamp>_<dur>_<obs>w.jsonl` if `rc == 0 and not interrupted and probe["integrity_ok"]`, or to `.incomplete.jsonl` otherwise.
   - `verify_capture_file` runs again on the promoted file, writing `metadata/<capture_id>.feeds_replay.jsonl` and immutable `metadata/<capture_id>.metadata.json` (`write_immutable_json`, `O_EXCL`).
   - `write_or_refresh_progress_reports` (`line 1561`) atomically updates `reports/collection_progress.{json,md}` via temp-file `os.replace`.
   - If `clean_final` is `False`, `cmd_record` raises `PipelineError` and aborts before sleeping or starting the next session.
   - Otherwise, if `session_idx < 4`, `time.sleep(300)` pauses 300 seconds before session `session_idx + 1`.
7. The `finally` block calls `release_record_lock` (`line 450`) to remove `.record.lock` only if it still belongs to the current PID.

### 15.2 Window Semantics

- **`--windows 15` means 15 requested windows**, tracked by `WindowCaptureTracker` (`feeds_cmd.rs:386-522`).
- `can_rollover` (`feeds_cmd.rs:449-458`) stops starting new windows once `windows.len() >= 15` (`max_rollovers = 14`).
- `feeds` **does not** wait for replacement windows if any window is truncated or interrupted early.
- A window counts as `complete = true` only if it rolled over at/after `expiry_ts_ms` (`feeds_cmd.rs:401-409`) or, for the final window, `adj_now_ms.max(last_event_ts_ms) >= expiry_ts_ms` and either `market_resolved_seen` or expiry grace elapsed without an early interrupt (`feeds_cmd.rs:481-509`).
- Incomplete windows **never** count toward `completed_windows`.
- Post-capture, `verify_capture_file` treats `incomplete_windows > 0`, `completed_windows < requested_windows`, and `shutdown_reason != "completed_requested_windows"` as truncation notes (`truncation_issues`), not hard faults. A partial trailing window shortens the retained set instead of rejecting the capture (Section 16).
- `integrity_ok = False` now requires a hard fault: `missing_feeds_summary`, `feeds_replay_failed`, `invalid_json_lines`, `outer_non_monotonic`, `clock_drift_exceeded`, `zero_markets_discovered`, `feed_ready_missing`, `ring_overflows_unattributed`, `duplicate_sha256_of`, `overlapping_windows`, or `no_complete_windows_retained`.

### 15.3 Session Semantics (`--sessions 4 --gap-secs 300`)

- **Processes launched:** 4 sequential independent `poly-as.exe feeds --discover` processes (plus `poly-as.exe feeds --replay` verification invocations after each capture). Each session starts a brand-new capture file, independent WS connections, and fresh boundary alignment.
- **Gap timing:** `time.sleep(300)` starts **after** `poly-as` exits and post-capture verification completes (`line 1699`), not from recording start.
- **Skipped market windows:** Because each capture ends ~1.5s *after* a 5m UTC boundary, a 300s sleep ends ~1.5s into the next boundary. `window_gate` (`window_gate.rs:17, 56-63`) allows a 1.0s grace window, so `feeds` waits idle for the *following* 5m UTC boundary (`~298s`). Each gap therefore skips **2 complete 5m windows (~10 minutes)** plus verification time (`~1–2` min; if verification pushes past 5m, 3 windows).
- **Zero overlap:** Sessions run strictly sequentially, and `verify_capture_file` (`lines 640-643`) rejects any shared `window_slugs` across captures.
- **Failure behavior:** Any failure in session `k` raises `PipelineError` immediately (`line 1694`), **aborting sessions `k+1..4` with zero retries**.
- **Expected output:** `4 × 15 = 60` complete windows per clean batch (`~5h 00m` pure recording time plus `~25–45m` for initial/inter-session boundary waits, verification scans, and `3 × 300s` gaps = **`~5h 25m–5h 45m` wall-clock**).

### 15.4 Expected Timing, Window Count, and Campaign Target

- **One 4 × 15 batch:** `60` complete windows (`~6–10 GB` raw JSONL based on the `451.8 MB` 4-window Smoke Test), taking `~5.5 hours` wall-clock.
- **Reaching `400–500` complete windows:** Requires **7–8 batches** (`420–480` complete windows, `~42–80 GB` raw data).
- **Distinct UTC days (`3` required for a verdict, Amendment 5):** `build_progress_report` counts `distinct_utc_days` from each valid capture's `utc_days` list (`window_slugs` / `market_discovered.start_ts_ms` UTC calendar dates, `lines 610-616, 1397-1404`), **not** raw elapsed wall-clock time. Running 1 batch per UTC day over 7–8 UTC days reaches the `400–500` window target but covers only `7–8` dates. The verdict rule needs `3` distinct UTC dates. `400–500` windows is an initial mechanism-confirmation target and does **not** prove 80% Net PnL statistical power (`1,500–3,000` windows).

### 15.5 File & Directory Behavior and Overwrite Protection

| Path / Artifact | Creation Mode | Overwrite Protection |
|---|---|---|
| `logs/forward-testing/<exp_id>/{raw,metadata,manifests,reports}/` | `mkdir(parents=True, exist_ok=True)` | Directories only; never truncates files |
| `metadata/experiment_identity.json` | `write_immutable_json` (`O_EXCL`) | Immutable; mismatches on `git_commit_sha` / `binary_sha256` fail closed |
| `.record.lock` | `os.open(..., O_EXCL)` | Blocks live concurrent PID; auto-recovers only dead PID |
| `raw/<stamp>_15w.inprogress.jsonl` | `reserve_unique_path` (`O_EXCL`, `-2`, `-3`...) | Direct write into reserved inode (no TOCTOU unlink) |
| `raw/<stamp>_<dur>_<retained>w[.incomplete].jsonl` | `promote_capture_file` (`os.link` + `unlink`, `-2`...) | Never overwrites existing captures. For `.jsonl`, `<retained>` is `accepted_windows` after exclusion (Section 16). For `.incomplete.jsonl`, the count is `observed_windows`, because retention is skipped |
| `metadata/<capture_id>.metadata.json` | `write_immutable_json` (`O_EXCL`) | Never overwrites existing metadata |
| `manifests/<capture_id>/*` & `reports/*.paired_verification.json` | `run_replay_variant` pre-check + `O_EXCL` | Never overwrites existing replay outputs or verification reports |
| `reports/collection_progress.{json,md}` | `_atomic_write_text` (`tmp.<pid>` + `os.replace`) | Derived summary refreshed atomically; counts valid non-duplicate captures only |

### 15.6 Audit Fixes Applied (Commit `d5c8b5a`)

Before launch, the code audit identified and fixed three concrete risks in `forward_test_pipeline.py` (with unit tests in `test_forward_test_pipeline.py`, `15/15` passing):

1. **Incomplete-window validation & valid-only progress accounting:** `verify_capture_file` now marks `incomplete_windows > 0`, `completed_windows < requested_windows`, or `shutdown_reason != "completed_requested_windows"` as `integrity_ok = False` (forcing `.incomplete.jsonl` archival). `build_progress_report` now counts `complete_5m_windows` and `distinct_utc_days` exclusively from valid, non-duplicate captures (`integrity_ok == True`), while reporting `raw_complete_5m_windows_all_recordings` separately. Section 16 supersedes the `integrity_ok = False` part of this item for incomplete windows and ring overflows. Hard faults still set `integrity_ok = False`.
2. **Concurrent-run `.record.lock`, TOCTOU removal, and atomic progress reports:** Added PID-verified `.record.lock` (`acquire_record_lock` / `release_record_lock`), removed the `.unlink()` gap after `reserve_unique_path` (`JsonlWriter::create` writes straight to the reserved path), and switched progress report writes to temp-file `os.replace`.
3. **Safe Windows Ctrl+C handling:** Removed duplicate `proc.send_signal(signal.CTRL_C_EVENT)` after `KeyboardInterrupt` on Windows so Python waits cleanly up to 15s for `poly-as.exe` to flush `feeds_summary` instead of aborting itself on a second console-group interrupt.

### 15.7 Failure & Recovery Matrix (All 10 Scenarios)

| # | Scenario | What Happens Today | Files Remaining | Recoverable? | Rerun Safe? | Manual Intervention? |
|---|---|---|---|---|---|---|
| 1 | **Network disconnect during recording** | `ClobMarketWsActor` / `BinanceSpotWsActor` auto-reconnect and log `feed_health` `Disconnected`/`Ready`. If the run exits `rc=0`, the capture finalizes as `_<retained>w.jsonl`. Windows with ring overflow or a feed gap are dropped. | Finalized `_<retained>w.jsonl` or `.incomplete.jsonl` + `.metadata.json` + `.feeds_replay.jsonl` | Every retained window stays valid for Gate M. An `.incomplete.jsonl` stays excluded from formal paired replay | **Yes** | Inspect `stale_timeouts` / `disconnects` in metadata |
| 2 | **Feed process (`poly-as`) exits unexpectedly** | If 0 bytes written, empty placeholder removed and `PipelineError` raised. If partial data written, the nonzero exit keeps the file as `.incomplete.jsonl` + metadata (`integrity_ok=False`), because retention needs a clean `rc=0`. The run releases `.record.lock` and aborts the batch. | `.incomplete.jsonl` + `.metadata.json` (or none if 0 bytes) | Partial file preserved for diagnostics; earlier sessions untouched | **Yes** | Restart batch for remaining windows |
| 3 | **Python process interrupted with `Ctrl+C`** | `_wait_for_interrupted_child` lets `poly-as` flush `feeds_summary` (up to 15s), archives as `.incomplete.jsonl` + metadata (`interrupted=True, integrity_ok=False`), releases `.record.lock`, exits with code 2. | `.incomplete.jsonl` + `.metadata.json` | Preserved for diagnostics; excluded from `complete_5m_windows` | **Yes** | Wait for next run; no mid-window resume |
| 4 | **Windows terminal closes (`CTRL_CLOSE_EVENT`)** | OS terminates `python` and `poly-as` immediately without running `finally`. | Orphaned `raw/*.inprogress.jsonl` and stale `.record.lock` | Partial raw JSONL remains on disk; valid earlier sessions untouched | **Yes** (stale `.record.lock` auto-clears on dead PID) | Optionally rename/run `verify-capture` or move `.inprogress.jsonl` to `.incomplete.jsonl` |
| 5 | **Machine reboots** | Same as terminal close; OS kills processes mid-write. | Orphaned `raw/*.inprogress.jsonl` and stale `.record.lock` | Earlier finalized sessions intact; active session truncated | **Yes** (dead PID lock auto-clears) | Clean up/archive orphaned `.inprogress.jsonl` |
| 6 | **Session `k` finishes, session `k+1` fails** | Session `k` is already finalized in `raw/`, `metadata/`, and `collection_progress.{json,md}`. Session `k+1` lands as `_<retained>w.jsonl` when its run exits `rc=0` with surviving windows, otherwise as `.incomplete.jsonl`, and exits before `k+2`. | Valid session `1..k` `.jsonl` + failed `k+1` capture | Sessions `1..k` 100% preserved and replayable | **Yes** | Run `record` for remaining sessions |
| 7 | **Recording exists, metadata/replay manifest missing** | `raw/<id>.jsonl` exists without `<id>.metadata.json` or `manifests/<id>/`. | `raw/<id>.jsonl` | **Yes:** run `verify-capture --input ...` then `paired-replay --capture ... --repeat-baseline` | **Yes** | Run `verify-capture` / `paired-replay` |
| 8 | **Metadata exists, raw recording incomplete** | `metadata/<id>.metadata.json` has `integrity_ok=False`, raw file is `.incomplete.jsonl`, `build_progress_report` excludes it from `complete_5m_windows`, `paired-replay` refuses `.incomplete`/`.inprogress`. | `.incomplete.jsonl` + `.metadata.json` (`integrity_ok=False`) | Not usable for formal Gate M (excluded by guard) | **Yes** | None required (safely quarantined) |
| 9 | **Same experiment command executed twice sequentially** | Reuses `experiment_identity.json` (only if `git_commit_sha` & `binary_sha256` match), allocates new timestamped capture names (`-2` if same second), records fresh non-overlapping windows, updates progress report. | All prior + new captures preserved | Fully additive | **Yes** | None |
| 10 | **Two instances started simultaneously with same `experiment_id`** | Second process hits `acquire_record_lock` (`O_EXCL`), verifies first PID is alive, and exits immediately with `PipelineError` (rc=2) without touching files. | First session unaffected; second writes nothing | No conflict | **Yes** | None |

### 15.8 Security & Execution Isolation (Subprocess Trace)

Direct inspection of `cmd_record` (`lines 1603-1704`) and `verify_capture_file` (`lines 540-556`) confirms:

- `cmd_record` **only** spawns:
  1. `poly-as.exe feeds --discover --windows <N> --jsonl <inprogress_path>`
  2. `poly-as.exe feeds --replay <path> [--replay-out <feeds_replay.jsonl>]`
- It **never** invokes `lifecycle`, `exec`, `sandbox`, `trace`, or any strategy/execution subcommand. Baseline and Candidate replay run only when `paired-replay` is explicitly invoked.
- `assert_no_dotenv` blocks `.env` presence; `build_safe_env` strips all `POLY_*`, `POLYMARKET_*`, `SIGNER_*`, `CLOB_*`, `RELAYER_*`, `CHAINLINK_*`, `NEX_*`, `GAMMA_*`, `AMOY_*`, `PMDATA_*`, and all 29 engine override env vars, forcing `EXECUTION_MODE=paper`, `DRY_RUN=true`, `POLYBOLT_ENABLED=false`.
- `assert_not_holdout_or_dev_path` blocks `logs/captures/`, Holdout `#22`, and Holdout `#24`–`#26`.

### 15.9 Remaining Operational Risks

1. **Disk capacity:** Each 15-window capture is ~1.5–2.5 GB; `400–500` windows require **~45–80 GB** free disk space (plus replay JSONL logs if retained).
2. **Orphaned `.inprogress.jsonl` after abrupt kill/reboot:** Requires manual archival or `verify-capture` inspection; `paired-replay` already refuses `.inprogress` files.
3. **Post-capture double verification overhead:** `verify_capture_file` scans each multi-GB JSONL file twice (before and after promotion), adding ~1–3 minutes between sessions.
4. **No unattended auto-retry:** Any transient failure stops the remaining sessions in that batch so the operator can inspect the cause before restarting.
5. **Host clock drift:** `poly-as` aborts if host clock offset exceeds `1000ms`; keep Windows Time (`w32time`) synced across multi-day runs.

### 15.10 Recommended Next Command & Launch Verdict

**READY TO RUN THE FIRST COLLECTION BATCH**

Exact PowerShell command to launch the first controlled collection batch (do not run automatically during audit):

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"
python -B scripts/forward_test_pipeline.py record --experiment-id fwd-20261127-cand_b_v1 --windows 15 --sessions 4 --gap-secs 300
```

---

## 16. Window Retention Rule

A capture keeps every complete window that ring overflow did not damage. The filename states how many windows survived.

### 16.1 What Gets Excluded

| Case | Effect |
|---|---|
| Incomplete window (`complete == false`) | That window only is dropped |
| Ring-overflow window (one or more `RingOverflow` events inside its span) | That window alone is dropped. Windows after it are kept |
| Window with a feed gap (`Disconnected` or `StaleTimeout` event inside its span) | That window alone is dropped |
| Window with no CLOB `Ready` inside its span | That window alone is dropped |
| Overflow event that matches no window | Capture rejected (`ring_overflows_unattributed`) |
| Hard data fault (bad JSON, non-monotonic rows, clock drift, feed not ready, duplicate, overlap) | Capture rejected |
| No window survives | Capture rejected (`no_complete_windows_retained`) and archived as `.incomplete.jsonl` |

Retention needs a clean process exit (`rc == 0`, no interrupt). A killed or interrupted `poly-as` still archives as `.incomplete.jsonl`.

### 16.2 How Windows Map to Events

`_marks_by_window` assigns each `RingOverflow`, `Disconnected`, `StaleTimeout`, and CLOB `Ready` event to the window whose `[start_ts_ms, expiry_ts_ms)` span contains the event `ts_unix_ms`. The event timestamp is the only attribution signal.

A window is retained when it is complete, a CLOB `Ready` falls inside its span, and no damage event falls inside its span. A dropped frame cannot leak into the next window.

### 16.2.1 Why the Next Window Is Safe

Each window subscribes to a new market and rebuilds both books from fresh snapshots. `commit_rollover` creates new `BookMaintainer` values and requires a snapshot for both outcomes before `Ready`.

A dropped delta corrupts only the rest of its own window. The window after it starts clean.

Binance uses `@bookTicker` and `@aggTrade`. A dropped `bookTicker` frame is replaced by the next one within about one tick. A `StaleTimeout` means the Binance book was silent for 3,000 ms, which is a real blind spot.

### 16.3 Rewrite

`truncate_capture_to_retained_windows` streams a new file. It keeps events in `[window.start_ts_ms, next_window.start_ts_ms)` for each retained window, so post-expiry events survive. Two rows outside those spans also survive, on purpose:

- The first `Ready` event per feed. Binance emits `Ready` once per connection, so dropping the window that holds it would fail re-verification with `feed_ready_missing` and lose every retained window. Health rows carry no market data.
- One post-expiry record after the last retained window's expiry, when later windows are excluded. Replay settles a window only when an event reaches its expiry (`lifecycle_cmd.rs` settles at `cur_sim_ms >= expiry_ts_ms`). Without that record the last retained window replays as `complete=false` and its realized PnL leaves the paired comparison.

Then it:

- Drops the old `feeds_summary` line and appends a new one.
- Sets `requested_windows`, `observed_windows`, and `completed_windows` to the retained count.
- Sets `incomplete_windows` to `0` and `shutdown_reason` to `completed_requested_windows`.
- Renumbers retained windows from `1`.
- Reduces `health.disconnects`, `health.stale_timeouts`, `health.ring_overflows`, and `health.parse_warnings` by the counts dropped.

`clob_stats` and `binance_stats` stay session-wide. They cannot be recomputed from JSONL, so the metadata records `stats_note`.

The rewritten file must pass `verify_capture_file` again. If it does not, the original is archived as `.incomplete.jsonl` and the batch aborts.

### 16.4 Filename and Metadata

The filename uses `accepted_windows` as `<retained>`: `<stamp>_<dur>_<retained>w.jsonl`. A capture with 15 observed windows and 2 overflow-damaged windows becomes `_13w.jsonl`.

Metadata gains a `truncation` block:

| Field | Meaning |
|---|---|
| `observed_windows_before_truncation` | Window count before exclusion |
| `accepted_windows` | Retained window count |
| `excluded_windows` | Number of dropped windows |
| `excluded_window_slugs` | Slugs of dropped windows |
| `excluded_window_reasons` | Reason per slug, for example `ring_overflow_events=13` |
| `source_requested_windows` | Requested count before exclusion |
| `source_observed_windows` | Observed count before exclusion |
| `source_completed_windows` | Completed count before exclusion |
| `source_incomplete_windows` | Incomplete count before exclusion |
| `source_shutdown_reason` | Shutdown reason before exclusion |
| `source_feed_health` | Session health counters before exclusion |
| `dropped_events` | Raw JSONL events removed |
| `dropped_health_counts` | Health counters removed |
| `retained_ranges` | Kept time spans in milliseconds |
| `kept_ready_feeds` | Feeds whose `Ready` row survived from an excluded window |
| `settlement_marker_kept` | Whether a post-expiry record was kept so the last retained window settles |
| `stats_note` | Reminder that feed stats stay session-wide |

The block is also written into the capture's rewritten `feeds_summary`. `verify_capture_file` promotes it to top-level `truncation`, `excluded_window_reasons`, and `source_feed_health`. A promoted partial capture therefore never reads as pristine, even when re-verified later.

`build_progress_report` counts these captures in `truncated_captures` and `truncated_windows_dropped`. Retained windows still count toward `complete_5m_windows`.

### 16.5 Consequence

A retained capture has a real gap in its timeline where a window was dropped. Replay tolerates the gap because window completeness is time-based:

- A retained window after a gap carries its own `market_discovered` row inside its span. When its first event arrives, replay settles the previous retained window at its expiry, then rolls over to the new market.
- The last retained window, when excluded windows follow it, relies on the settlement marker. Without a post-expiry record it replays as `complete=false`.
- Retained windows renumber cleanly from `1`.

### 16.6 Commands Other Than `record`

- `verify-capture` never rewrites its input. When `accepted_windows < completed_windows`, it sets `integrity_ok = false` and records `excluded_windows_require_retention(...)`. The capture stays out of valid-only totals until it is recorded again.
- An interrupted or nonzero-exit run always writes `integrity_ok = false` with `not_finalized_cleanly(...)`, so an `.incomplete.jsonl` never enters `complete_5m_windows`.
- `build_progress_report` counts `accepted_windows` when the metadata has it, and falls back to `completed_windows` otherwise.
