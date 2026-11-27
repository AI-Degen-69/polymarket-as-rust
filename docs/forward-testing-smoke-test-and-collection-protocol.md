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
   `poly-as feeds --discover --windows <N>` automatically waits for the next fresh 5-minute UTC boundary (unless `--allow-mid-window`), tracks each window via `WindowCaptureTracker`, holds `TRAILING_WINDOW_EXPIRY_GRACE_MS = 1500` (max `5000ms` extra wait) after window `N` expiry, drains all ring buffers, writes `feeds_summary`, and closes the JSONL writer ([feeds_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/feeds_cmd.rs#L274-L315)). In [forward_test_pipeline.py](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/scripts/forward_test_pipeline.py), `record` atomically promotes the verified `.inprogress.jsonl` file to `<stamp>_<actual_dur>_<observed>w.jsonl` (or `.incomplete.jsonl` on error/interrupt) without overwriting existing files.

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
  raw/          # Immutable finalized <stamp>_<dur>_<N>w.jsonl captures (.inprogress / .incomplete separated)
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

- **Graceful Stop:** Press `Ctrl+C` once. `forward_test_pipeline.py` forwards the interrupt to `poly-as`, waits up to 15s for `feeds_summary` flush, renames the file to `.incomplete.jsonl`, and writes metadata with `integrity_ok: false`.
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

1. `capture.integrity_ok == true` (`feeds_summary` present, `outer_non_monotonic == 0`, `inner_non_monotonic == 0`, `clock_drift_exceeded == false`, `ring_overflows == 0`, `duplicate_of == []`, `overlaps_with == []`).
2. `paired_verification.all_passed == true` (`compare_paired_manifests` empty, `verify_finalization_integrity` empty, `reconciliation_diff_micro == 0`, `out_of_order_events == 0`, `git_dirty == false`).
3. Baseline repeat passes with `0` non-profiling diffs.
4. Only complete windows (`complete == true`) enter realized paired Net PnL comparisons; incomplete windows are reported separately as MTM.
5. Capture-level clustering (per-capture and per-UTC-day summaries) is reported alongside window-level metrics.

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
