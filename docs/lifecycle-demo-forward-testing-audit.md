# Lifecycle Demo Capability Audit & Controlled Forward-Testing Experiment Design

**Branch:** `entry_selection_adverse_trend` (base `main` at `929a2f4`; archive `validate_strategy_edge_metric` at `fef4dd6`)  
**Baseline:** Config #6 (`DEFAULTS.json`, provisional research baseline)  
**Candidate:** `cand_b_admit_cancel` (flat-only entry toxicity gate, replay-only opt-in)  
**Mission Verdict:** **READY FOR CONTROLLED DEMO PREPARATION**

---

## 1. Executive Summary

This audit evaluates whether `poly-as lifecycle` can run safely as a Live Demo / forward-testing harness on live market data, compares candidate/baseline paired-evaluation architectures, inventories all recorded captures on disk, and specifies a statistical Walk-Forward and Live Demo forward-testing protocol.

### Core Findings

1. **Real-order safety is provably enforced at compile and call-graph boundaries.** `crates/cli/src/lifecycle_cmd.rs` does not import `execution` (`crates/cli/src/lifecycle_cmd.rs:10-40`). `poly-as lifecycle` has zero code paths to `ClobRestClient::post_order`, `post_orders_batch`, `cancel_order`, `cancel_all`, or `RelayerClient`. The only live-network calls in `lifecycle --source live` are unauthenticated read-only market discovery (`GammaDiscoveryClient`) and public market WebSockets (`ClobMarketWsActor`, `BinanceSpotWsActor`, and default-off `PolyBoltTwapWsActor`).
2. **The experimental candidate is safely isolated and off by default.** `cand_b_admit_cancel` has no setting in `DEFAULTS.json` or `EngineConfig` (`crates/core-types/src/config.rs:101-173`) and hard-errors at startup if `--exp-entry-toxic-spread-micro` is passed under `--source live` or `--source sim-epoch` (`crates/cli/src/lifecycle_cmd.rs:477-489`).
3. **Live Demo (`lifecycle --source live`) receives genuinely live market data, but its simulator loop has three correctness/realism blockers before formal forward testing:**
   - **Blocker 1 (Organic disconnect/staleness blindness):** `RiskActor::step` unconditionally refreshes both Polymarket and Binance heartbeats on every tick when `FaultInjection::None` (`crates/risk-lifecycle/src/runtime.rs:579-582`), so real WebSocket outages never trip `PolymarketFeedStale` (3s) or `BinanceFeedStale` (2s).
   - **Blocker 2 (Live 100ms batch timestamp skew & no raw recording):** `run_live_epoch` polls every 100ms (`crates/cli/src/lifecycle_cmd.rs:3466`) and drains Binance, Oracle, and Polymarket ring buffers in separate sequential loops, passing the batch `now_ms` rather than event `rx_mono_ns` to `on_poly_event` (`crates/cli/src/lifecycle_cmd.rs:3487-3508`). It also does not record raw market data, cannot run two simulators in parallel, and rejects `--exp-entry-toxic-*`.
   - **Blocker 3 (Trailing incomplete windows & rollover lag):** `feeds --discover --windows N` sets duration to exact `N * 300s` (`crates/cli/src/feeds_cmd.rs:813-821`), terminating trailing windows seconds/milliseconds before `expiry_ts_ms` (`16/241` Dev windows are `complete=false`), while `run_live_epoch` polls Gamma rollover only once per second (`crates/cli/src/lifecycle_cmd.rs:3541-3577`).
   - **Blocker 4 (Simulator execution & FSM fidelity gaps):** Top-10 `FixedBook<10>` truncation yields `volume_ahead = 0` for deep bids (`crates/cli/src/lifecycle_cmd.rs:1148-1160, 1886`), immediate `OnPlaceAck`/`OnCancelAck` feedback desynchronizes `HysteresisGate` from 40ms `FifoPaperBroker` wire latency (`crates/cli/src/lifecycle_cmd.rs:2236-2268`), `BookSnapshot` skips `PendingCancel` orders (`1530-1540`), and `ExecuteFlattenFak` fills at 0ms latency (`2115-2147`).
   - **Blocker 5 (Insufficient OOS sample):** Outside Dev-21 (`241` windows), `logs/captures/` contains only **60 finalized 5m windows** (`4` captures on a single UTC day `2026-11-26`, including locked Holdout #22) plus `1` incomplete `.inprogress` capture (`15` started windows). The `101` canonical files in `data/canonical/` are `2026-07-15` PMData **15m** markets lacking Binance spot and `mono_ns` timestamps, with live equivalence unverified. *(Recorded before 2026-12-02. The PMData pipeline and `data/canonical/` were removed from `main` that day; this audit describes the state it measured.)*
4. **Immediate paired-comparison recommendation:** Use **Option B (Record-Once via `feeds --discover`, Deterministic Paired Replay via dual `lifecycle --source replay`)** as the immediate paired forward-test workflow while fixing Blockers 1–4 before any formal validation run or Option C live shadow tee.

---

## 2. Repository State & Candidate Isolation Audit (Part 1)

### 2.1 Git & Process State at Audit Start

- **Active branch:** `entry_selection_adverse_trend` at commit `dc462ad` (`dc462ad0779955ceef5744d3d78fccbee2100451`), clean working tree.
- **Base `main`:** `929a2f4` (`Merge pull request #81 from AI-Degen-69/fix/name-real-flatten-coverage`).
- **Archive branch `validate_strategy_edge_metric`:** `fef4dd6` (`chore(research): archive no-go passive override experiment`), untouched.
- **Three existing research commits on top of `main`:**
  1. `db1b79f` — `chore(research): enforce fail-closed 21-capture dev dataset boundary`
  2. `5167088` — `feat(cli): add replay-only experimental flat entry toxicity gate`
  3. `dc462ad` — `docs(research): add entry-selection adverse trend study and replay tooling`
- **Live processes:** `Get-Process poly-as` returned zero running instances.

### 2.2 Baseline Config #6 & Candidate Implementation Locations

| Component | Exact Implementation & Defaults | Source Evidence |
|---|---|---|
| **Baseline Config #6** | `execution_mode="Paper"`, `dry_run=true`, `gamma=0.12`, `max_notional_per_leg_micro=50_000_000` (`$50`), `base_order_size_shares=20_000_000` (`20sh`), `min_combined_spread_micro=10_000` (`1` tick), `max_combined_bid_micro=980_000` (`$0.98`), `max_cross_tick_loss_micro=80_000`, `max_entry_prob=0.80`, `max_entry_price=0.65`, `lead_lag_cancel_threshold=0.015`, `lead_lag_window_ms=1000`, `lead_lag_cooldown_ms=1000`, `lead_lag_directional=true`, `hedge_skew_mult=1.0`, `cap_tier1_reducing_to_delta=true`, `tier1_hedge_trigger_price=null`, `entry_open_delay_secs=15`, `entry_cutoff_secs=120`, `simulation.queue_decay="conservative"` | [DEFAULTS.json](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/DEFAULTS.json#L13-L51), [config.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/core-types/src/config.rs#L7), [config.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/core-types/src/config.rs#L466-L592) |
| **`cand_b_admit_cancel` CLI Flags** | `--exp-entry-toxic-spread-micro <u64>` (`Option<u64>`, default `None`), `--exp-entry-toxic-flow-window-ms <u64>` (default `5000`), `--exp-entry-toxic-mode <admit\|admit-cancel>` (default `admit`) | [main.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/main.rs#L710-L717), [main.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/main.rs#L843-L883) |
| **Toxicity Tracker** | `EntryToxicityTracker` records `LastTrade` (`now_ms, outcome, side, size`), resets on rollover, computes `adverse_flow_micro` as `(tr_out == outcome && Sell) \|\| (tr_out != outcome && Buy)` minus opposite flow, triggers `is_toxic` when `ask - bid >= spread_threshold_micro && adverse_flow > 0` | [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L91-L164), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L1605-L1607), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L2328-L2337), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L2866-L2868) |
| **Flat-Only Risk Enforcement** | `QuoteProposal` carries `entry_toxic_up`, `entry_toxic_dn`, `entry_toxic_cancel_resting`. In `RiskActor::step`, only when `is_flat` (`unhedged_up == unhedged_dn`): `admit-cancel` sets `auth_size = None` (canceling resting quotes via `CancelReason::RiskSuppressed`); `admit` sets `block_new_entry = true` | [runtime.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/risk-lifecycle/src/runtime.rs#L67-L76), [runtime.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/risk-lifecycle/src/runtime.rs#L798-L821), [station8_hysteresis.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/risk-lifecycle/src/station8_hysteresis.rs#L173-L175), [station8_hysteresis.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/risk-lifecycle/src/station8_hysteresis.rs#L239), [station8_hysteresis.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/risk-lifecycle/src/station8_hysteresis.rs#L314-L330), [station8_hysteresis.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/risk-lifecycle/src/station8_hysteresis.rs#L376) |

### 2.3 Proof Candidate Cannot Activate by Accident in Live or Sim-Epoch Modes

1. **Disabled by default:** `exp_entry_toxic_spread_micro` is `Option<u64>` defaulting to `None` in Clap (`crates/cli/src/main.rs:711`), and `EngineConfig` (`crates/core-types/src/config.rs:101-173`) contains no field or environment variable parser for toxicity gating. When `None`, `LivePaperSimulator.entry_toxicity` is `None` (`crates/cli/src/lifecycle_cmd.rs:1354`) and `step_tick` hardcodes `(false, false, false)` (`crates/cli/src/lifecycle_cmd.rs:2335-2337`).
2. **Hard startup block:** In `lifecycle_cmd::run`, passing `--exp-entry-toxic-spread-micro` with any `--source` other than `Replay` immediately returns `Err("`--exp-entry-toxic-spread-micro` is replay-only (`--source replay`)")` before any timer, runtime, network socket, or actor starts (`crates/cli/src/lifecycle_cmd.rs:477-489`).

---

## 3. Exact Lifecycle Execution Path & Demo Runtime Command (Parts 2a & 9.2–9.3)

### 3.1 Exact CLI Command and Arguments

To start a live Demo / Lifecycle run on Windows PowerShell:

```powershell
# Baseline Config #6 Live Demo (example: 75 minutes = 4500s or 75m; --duration accepts ms/s/m only, NOT h)
cargo run -p cli -- lifecycle `
  --source live `
  --duration 75m `
  --display stream `
  --v-max 50 `
  --base-size 20 `
  --latency-ms 40 `
  --queue-decay conservative `
  --jsonl logs/lifecycle/demo-run.jsonl
```

Key CLI constraints observed directly in source:

- **Default `--source` is `sim-epoch`**, NOT `live` (`crates/cli/src/main.rs:659`). Demo runs MUST explicitly pass `--source live`.
- **Default `--duration` is `"90s"`** (`crates/cli/src/main.rs:671-672`). `parse_duration_arg` accepts only `ms`, `s`, and `m` suffixes (e.g., `75m`, `4500s`); `"1h"` fails (`crates/cli/src/feeds_cmd.rs:824-844`). `lifecycle` has no `--windows` flag (unlike `feeds`).
- **`--allow-mid-window`** defaults to `false` (`crates/cli/src/main.rs:674-675`): without it, `wait_and_discover_fresh_5m_market` waits until the next 300s UTC boundary unless within a `1000ms` grace period (`crates/cli/src/window_gate.rs:17, 51-69`).
- **`--jsonl`** defaults to `logs/lifecycle/<DD-MM_HH-MM-SSZ>.jsonl` (`crates/cli/src/main.rs:883`, `crates/cli/src/log_paths.rs:23-30`).
- **Config parity:** `EngineConfig::from_env()` loads `.env` (`crates/core-types/src/config.rs:596-611`), so operator `.env` variables override `DEFAULTS.json` unless cleared or overridden via `MathOverrides` (`crates/cli/src/main.rs:316-507`).

### 3.2 End-to-End Execution Path (Startup to Final Report)

1. **CLI Parse & Host Clock Preflight (`main.rs:955-979`, `preflight.rs:34-107`):**
   - `Commands::needs_host_clock()` returns `true` for `Lifecycle { source: Live, .. }` (`main.rs:761`).
   - `preflight::check_host_clock` loads `EngineConfig::from_env()`, queries Binance `GET /api/v3/time` (primary 1ms) and Polymarket CLOB `GET /time` (1s fallback) via `GammaDiscoveryClient::sync_clock` (`discovery.rs:101-141`), checks Windows `w32time` service state, and aborts if `|offset_ms| > clock_drift_max_ms` (`1000ms`).
2. **Validation & Runtime Init (`lifecycle_cmd.rs:470-569`):**
   - Re-loads `EngineConfig::from_env()`, applies `MathOverrides`, enforces `--input` and `--exp-entry-toxic-*` replay-only checks (`474-489`), acquires `HighResTimerGuard::acquire_1ms()` (`531`), starts `MonotonicClock` (`532`), prints header (`534-552`), and launches multi-thread Tokio runtime (`554-567`).
3. **Live Market Discovery & Boundary Gate (`lifecycle_cmd.rs:3375-3414`, `window_gate.rs:135-301`):**
   - `wait_and_discover_fresh_5m_market` re-syncs clock offset, waits until the next 300s UTC boundary (unless `--allow-mid-window`), retries Gamma `/events?slug=btc-updown-5m-<slot>` (then paginated `/events`, `discovery.rs:144-238`) up to 20 x 500ms, and hydrates `MarketDescriptor` from `/clob-markets/<cid>` and `/book?token_id=<up_id>` (`discovery.rs:240-250`).
   - Note: `run_live_epoch` re-checks `offset_est.is_drift_exceeded()` (`3405-3414`).
4. **Live Feed Actors & Shared Buffers (`lifecycle_cmd.rs:3430-3444`, `feeds_cmd.rs:300-337`):**
   - Spawns three Tokio feed tasks communicating via lock-free SPSC `rtrb::RingBuffer` (`DEFAULT_RING_CAPACITY`) plus `health_tx` mpsc channel:
     - `ClobMarketWsActor` -> `wss://ws-subscriptions-clob.polymarket.com/ws/market` (`clob_ws.rs:25`): genuine live Polymarket L2 book snapshots (`poly_book`), L2 price-level deltas (`poly_price_change`), public trades (`poly_trade`), tick size changes (`poly_tick_size`), and BBO (`poly_bba`).
     - `BinanceSpotWsActor` -> `wss://stream.binance.com:9443/stream?streams=btcusdt@bookTicker/btcusdt@aggTrade` (`binance_ws.rs:22-23`): genuine live BTC/USDT spot ticks and aggTrades.
     - `PolyBoltTwapWsActor` -> `wss://ws-live-v2.polymarket.com/ws` (`polybolt_ws.rs:27`): **disabled by default** (`polybolt_enabled=false` in `DEFAULTS.json:19`).
   - Thus, **incoming market data in `--source live` is genuinely live** (never delayed or synthetic). By contrast, `--source sim-epoch` uses a synthetic sine wave (`mid_up = 0.50 + 0.02*sin(...)`, `lifecycle_cmd.rs:653-696`), and `--source replay` reads recorded JSONL (`lifecycle_cmd.rs:3614-4299`).
5. **Actor Pipeline & 10 Hz Evaluation Loop (`lifecycle_cmd.rs:3102-3186, 3466-3581`):**
   - `spawn_managed_session` spawns two dedicated OS threads via `ActorSupervisor` (`runtime.rs:379-497`):
     - **Pricing OS thread (`pricing_actor_loop`, `265-403`):** Runs `MathPipeline` Stations 1–6 (SG causal filter, variance/TWAP, kappa, CARA reservation/spread, pair-cost/post-only/entry-guard clamping) and publishes `QuoteProposal` via `ArcSwap` (`runtime.rs:262, 301-308`).
     - **Risk OS thread (`risk_actor_loop`, `406-468`):** Applies `RiskFeedback`, runs `RiskActor::step` (`runtime.rs:551-894`: Circuit Breakers -> `EpochLifecycleController` 4-phase 300s/60s/30s/15s state machine -> `DollarNotionalRiskEngine` Station 7 -> `HysteresisGate` Station 8), and emits `ExecutionCommand` onto `priority_tx` or `routine_tx` (`runtime.rs:897-958`).
   - Every 100ms (`interval = tokio::time::interval(Duration::from_millis(100))`, `3466`), `run_live_epoch` drains Binance, Oracle, Polymarket, and Health rings into `LivePaperSimulator`, then calls `step_tick` (`2303-2609`).
6. **Book Updates, Order Simulation, Fills, Merges, & Settlement:**
   - **Book updates:** `on_poly_event` (`1474-1625`) updates `BookMaintainer` (`book_up`/`book_dn`) and unconsumed copies (`market_book_up`/`market_book_dn`), snapshots top-10 `FixedBook<10>`, and forwards `BookSnapshot`/`PriceChange` (Buy side) to `FifoPaperBroker::on_book_update` (`fifo_book.rs:498-518`).
   - **Order decisions -> simulated orders:** `execute_commands` (`2009-2301`) consumes `priority_rx` (`CancelAll`, priority `Cancel`, `ExecuteFlattenFak`) and `routine_rx` (`SubmitNew`, `CancelAndReplace`, routine `Cancel`). `submit_broker_order` (`1875-1900`) enforces `--v-max`/`--base-size`/`entry_guard` caps (`cap_order_size_for_leg`, `1817-1873`), reads `book_depth_at_price` from `FixedBook<10>`, and calls `FifoPaperBroker::submit_new` (`fifo_book.rs:213-281`) with post-only crossing rejection and `order_latency_ms = 40ms` (`PendingPlace { active_at_ms }`).
   - **Queue, fills, partials, cancels:** `FifoPaperBroker` tracks `volume_ahead` and `remaining_size` (`fifo_book.rs:95-116`). On `LastTrade`, `on_public_trade_with_side` (`fifo_book.rs:366-495`) fills `Live` and `PendingCancel` orders against sell-aggressor trades (`OrderSide::Buy` trades ignored for buy orders): strictly lower trade prices trade through (`min(remaining, trade_avail)` at our limit price); equal-price trades deplete `volume_ahead` first (`Conservative`: trades only; `Optimistic`: also shrinks `volume_ahead = min(volume_ahead, new_depth)` on bid depth drops). Partial fills decrement `remaining_size` until `0` (`Filled`); `HysteresisGate` triggers `StubRefresh` `CancelAndReplace` if remaining `< 5` shares (`station8_hysteresis.rs:351-366`).
   - **Fees, rebates, merges, settlement:**
     - Maker fills pay `$0` fee (`accounting.rs:122-124`), accrue `maker_weighted_volume_micro` (`shares * p * (1 - p)`) and informational `estimated_rebate_micro` at `3%` Tier-1 (`accounting.rs:14-19, 465-504`), while `realized_pnl_micro` uses the strict `0%` floor.
     - Taker FAK flatten fills deduct `FeeSchedule::compute_taker_fee_micro` (`shares * fee_rate * p * (1 - p)` rounded half-up to 5 decimals, `<$0.00001` -> `0`, `crates/core-types/src/money.rs:589-629`) from `realized_pnl_micro` (`accounting.rs:285-301`).
     - Whenever `filled_up > 0 && filled_dn > 0`, `PaperLedger::execute_pair_merge` (`accounting.rs:181-266`) immediately merges `min(filled_up, filled_dn)` pairs at VWAP cost basis, crediting `pairs * ($1.00 - avg_up - avg_dn)` to `realized_pnl_micro` and `total_merge_gain_micro`.
     - At `now_ms >= expiry_ts_ms`, `settle_expired_epoch_if_needed` (`2669-2805`) cancels active orders, resolves winner (`resolve_winning_outcome`, `2611-2667`: explicit resolution -> CLOB `>= $0.85` / `<= $0.15` -> `latest_spot >= strike_usd` -> book tiebreaker), calls `ledger.settle_epoch(winner)` (`accounting.rs:511-520`), and writes `WindowEndEvent { complete: true, .. }` (`2754-2781`).
     - Next epoch rollover (`3536-3578`, `2807-2889`) calls `handles.send_clob_rollover`, resets `FifoPaperBroker` and books, carries `PaperLedger` cumulative PnL forward, and resets `EntryToxicityTracker` / `MathPipeline` / `RiskActor`.
7. **Incomplete Windows, Termination, Reports & Artifacts (`lifecycle_cmd.rs:2891-3044, 3188-3219`):**
   - When `--duration` expires or `Ctrl+C` arrives, `run_live_epoch` exits the loop, shuts down actors (`3586-3597`), and calls `finalize_and_report_session` -> `sim.finalize_stats` (`2891-3044`).
   - `finalize_stats` cancels resting orders (`2898-2908`); if `!epoch_settled`, emits `WindowEndEvent { complete: false, winning_outcome: None, unrealized_pnl_micro, .. }` marked to current `fixed_book_mid` (defaulting to `$0.50` if book missing, `2932-3025`); prints `LIFECYCLE SUMMARY` (`lifecycle_report.rs:1645-1892`); and writes `"summary"` JSONL event (`lifecycle_report.rs:2230-2293`) to `logs/lifecycle/<stamp>.jsonl`.
8. **Session Resume Capability:** **Not supported.** Every invocation creates a new `JsonlWriter`, fresh `PaperLedger`, and fresh `FifoPaperBroker`, waiting for the next 5m boundary unless `--allow-mid-window` is passed. There is no checkpoint/restore state.

---

## 4. Real-Order Safety Analysis (Part 3)

### 4.1 Boundary Verdict: **PROVABLY SAFE (HARD COMPILE-TIME & ARCHITECTURAL BOUNDARY)**

`poly-as lifecycle` cannot place, sign, modify, or cancel a real order on Polymarket under any CLI flag or environment variable configuration.

### 4.2 Complete Execution Call-Graph Trace

| Crate / File | Symbol / Endpoint | Reachable from `lifecycle`? | Evidence & Safeguards |
|---|---|---|---|
| `crates/cli/Cargo.toml` | `execution = { path = "../execution" }` | **Indirect workspace dep only** | `cli` links `execution` for `exec` and `sandbox` subcommands ([Cargo.toml](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/Cargo.toml#L21)) |
| `crates/cli/src/lifecycle_cmd.rs` | Imports (`use ...`) | **NO `execution` import** | Imports only `core_types`, `feeds`, `historical_data`, `math_engine`, `paper_sim`, `risk_lifecycle` ([lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L10-L40)) |
| `crates/execution/src/clob_rest.rs` | `post_order`, `post_orders_batch`, `cancel_order`, `cancel_orders`, `cancel_market_orders`, `cancel_all` | **NO** | Zero callers in `lifecycle_cmd.rs`, `feeds_cmd.rs`, `trace_cmd.rs`, or `exec_cmd.rs`; only CLI caller is `sandbox validate` (`nex.rs:1210` on Amoy `80002` with `--confirm-sandbox-trade`) ([clob_rest.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/execution/src/clob_rest.rs#L347-L664), [sandbox_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/sandbox_cmd.rs#L212-L262)) |
| `crates/execution/src/settlement.rs` | `RelayerClient` (`POST` relayer) | **NO** | `exec_cmd.rs` only calls `SettlementWorker::preview_calldata` offline ([exec_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/exec_cmd.rs#L339-L351)) |
| `crates/cli/src/exec_cmd.rs` | `check_canary_latch` | **NO (`exec` only)** | Unconditionally returns `Err("canary-live dispatch is gated: dry-run verification only in this build")` ([exec_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/exec_cmd.rs#L140-L147)) |
| `crates/feeds/*` | `GammaDiscoveryClient`, `ClobMarketWsActor`, `BinanceSpotWsActor`, `PolyBoltTwapWsActor` | **YES (Read-only)** | Only `GET` REST discovery/time/book endpoints and read-only public WS subscriptions; `PolyBolt` disabled by default (`polybolt_enabled=false`) ([discovery.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/feeds/src/discovery.rs#L16-L20), [clob_ws.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/feeds/src/clob_ws.rs#L25), [binance_ws.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/feeds/src/binance_ws.rs#L22-L23)) |
| `crates/core-types/src/config.rs` | `EngineConfig::from_env()` | **YES** | Reads `.env` and `LiveCredentials` wrapped in `SecretString` (`#[serde(skip)]`, redacted `Debug`). `lifecycle_cmd.rs` never reads `cfg.credentials`, and if `POLYBOLT_ENABLED=false` (default) and `EXECUTION_MODE=paper` (`DRY_RUN=true`), credentials are unused ([config.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/core-types/src/config.rs#L29-L96), [config.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/core-types/src/config.rs#L596-L626), [config.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/core-types/src/config.rs#L872-L917)) |

**Defense-in-depth operational note:** Although `lifecycle` has no execution client, `EngineConfig::from_env()` still parses `.env` in the working directory (`config.rs:597`), and `validate_modes` rejects `EXECUTION_MODE=canary-live` if `DRY_RUN=true` or missing keys (`config.rs:872-917`). All Demo runs should execute with `POLY_*`/`SIGNER_SECRET_KEY`/`CLOB_*` stripped from the environment (matching `scripts/run_entry_selection_replay.py:213-214`).

---

## 5. Simulator Realism Assessment (Part 2b)

The Demo/Replay simulator is a **valuable causal filter and relative A/B testbed**, NOT a 1:1 mirror of live exchange execution. Below are all 10 required realism dimensions:

| # | Dimension | What Is Modeled vs Approximated | Source Evidence |
|---|---|---|---|
| 1 | **Queue-position realism** | New orders initialize `volume_ahead = book_depth_at_price`. `Conservative` (default) depletes `volume_ahead` only via public trades at our price; `Optimistic` also shrinks `volume_ahead` on Buy-side L2 depth drops. **Critical bug:** `fixed_book_depth_at` searches only `FixedBook<10>` (top 10 levels), so any bid >10 ticks below best bid gets **`volume_ahead = 0`**. Also on `BookSnapshot` (`lifecycle_cmd.rs:1530-1540`), `active_order` skips `PendingCancel`, leaving `Optimistic` queue updates unapplied while canceling. | [fifo_book.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/paper-sim/src/fifo_book.rs#L10-L16), [fifo_book.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/paper-sim/src/fifo_book.rs#L273), [fifo_book.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/paper-sim/src/fifo_book.rs#L498-L518), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L1148-L1160), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L1530-L1540), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L1886) |
| 2 | **Fill probability & trade-through** | Sell-aggressor trades strictly below our bid (`trade_price < order.price`) deterministically fill `min(remaining, trade_avail)` at our **limit price**; equal-price trades fill excess above `volume_ahead`. Assumes zero queue competition from hidden/iceberg orders, zero self-impact on downstream market flow, and zero missed fills when a single print splits across multiple unknown venue orders. | [fifo_book.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/paper-sim/src/fifo_book.rs#L377-L495) |
| 3 | **Partial fills** | Supported in `FifoPaperBroker` (`remaining_size` decrements; `HysteresisGate` emits `StubRefresh` `CancelAndReplace` when `0 < remaining < 5sh`). **Reporting gap:** `LifecycleSummaryEvent` counts `fills_count` (`lifecycle_report.rs:363`) without distinguishing partial vs full fills. | [fifo_book.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/paper-sim/src/fifo_book.rs#L405-L441), [station8_hysteresis.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/risk-lifecycle/src/station8_hysteresis.rs#L351-L366) |
| 4 | **Cancel & submission latency** | Fixed symmetric wire latency `order_latency_ms = cancel_latency_ms = 40ms` (`PendingPlace`, `PendingPlaceThenCancel`, `PendingCancel`). Orders remain fillable throughout `[active_at_ms, cancel_at_ms)`. **Two fidelity gaps:** (a) `execute_commands` sends `RiskFeedback::OnPlaceAck` / `OnCancelAck` immediately in the same tick (`2236-2268`), so `HysteresisGate` sees `Live` or `Idle` up to 40ms before the broker does (and `CancelAndReplace` can briefly keep `old` in `PendingCancel` alongside `new` in `PendingPlace`); (b) `ExecuteFlattenFak` matches at **0ms latency** (`2115-2147`), ignoring Polymarket's `taker_delay_ms` (50ms, `market.rs:120`) and network RTT. | [fifo_book.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/paper-sim/src/fifo_book.rs#L20-L58), [fifo_book.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/paper-sim/src/fifo_book.rs#L258-L331), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L2115-L2147), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L2236-L2268) |
| 5 | **Market-data latency & timestamp alignment** | **`--source replay` (live JSONL):** derives `cur_sim_ms` from recorded `mono_ns` (`3685-3688`) and preserves exact inter-event ordering. **`--source live` (CRITICAL GAP):** drains `binance_cons`, `oracle_cons`, then `poly_cons` only once per **100ms** `interval.tick()`, passing the batch `now_ms` (not `rx_mono_ns`) to `on_poly_event` (`3466, 3487-3508`). Thus sub-100ms event order between Binance lead-lag jumps and Polymarket trades is collapsed, distorting `40ms` `PendingPlace`/`PendingCancel` races and `5000ms` flow windows. | [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L3466), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L3487-L3508), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L3685-L3857) |
| 6 | **Order-book depth & liquidity** | `BookMaintainer` maintains full sorted tree (`top_n::<10>()` for `FixedBook<10>`). Passive fills do **not** deplete L2 book depth (avoiding stale-book lock, though ignoring our own market footprint); aggressive FAK flattens *do* call `consume_book_liquidity` (`1742-1814`) to prevent repeated multi-tick fills on the same quote, while keeping `market_book_*` untouched for settlement. | [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L1238-L1243), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L1742-L1814) |
| 7 | **Fees & execution costs** | Maker fills pay `$0` fee; PnL uses conservative `0%` rebate floor while logging `3%` Tier-1 rebate separately (`accounting.rs:10-19`). Taker FAK flattens pay exact 5dp-rounded `shares * fee_rate * p * (1 - p)` (`money.rs:589-629`). Relayer/gas fees are `$0` (`gasless_relayer_enabled=true`). No slippage beyond visible L2 levels or partial-RPC failure cost is modeled. | [accounting.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/paper-sim/src/accounting.rs#L10-L19), [accounting.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/paper-sim/src/accounting.rs#L292), [money.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/core-types/src/money.rs#L589-L629) |
| 8 | **Merge & settlement mechanics** | Merges occur **atomically and instantaneously** upon any paired fill (`accounting.rs:181-266`), immediately freeing `available_usdc_micro` (`1390-1400`) without waiting for `SettlementConfig::min_batch_micro` or Polygon/relayer confirmation delay. When Gamma `strike_price_usd` is `None`, `observe_spot` seeds `strike_usd` from the **first observed Binance spot tick** (`1425-1427, 2851-2854`), which can diverge slightly from Chainlink opening TWAP. Terminal resolution relies on CLOB consensus (`>= $0.85` / `<= $0.15`) before falling back to `latest_spot >= strike_usd` (`2611-2667`). | [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L1390-L1400), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L1425-L1427), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L2611-L2667), [accounting.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/paper-sim/src/accounting.rs#L181-L266) |
| 9 | **Disconnects, stale feeds, & missing updates** | **CRITICAL BUG:** Under `FaultInjection::None`, `RiskActor::step` unconditionally calls `record_poly_heartbeat(now_ns)` and `record_binance_heartbeat(now_ns)` every tick (`runtime.rs:579-582`). Real WS disconnects or silent feeds **never** trip `PolymarketFeedStale` (3s) or `BinanceFeedStale` (2s)! Meanwhile, `on_health_event` (`lifecycle_cmd.rs:1464-1472`) ignores `Disconnected`/`StaleTimeout`, `run_replay_epoch` ignores `feed_health` (`3858`), and live rollover polls Gamma only once per second (`3541-3577`). | [runtime.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/risk-lifecycle/src/runtime.rs#L579-L582), [breakers.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/risk-lifecycle/src/breakers.rs#L151-L167), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L1464-L1472), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L3541-L3577), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L3858) |
| 10 | **Non-executable fills possible?** | **YES.** Specifically via: (1) `volume_ahead = 0` for bids outside `FixedBook<10>`, (2) 100ms batch timestamp skew in `--source live` letting quotes activate/cancel at wrong millisecond boundaries vs trades, (3) 0ms instant FAK flatten during `MandatoryFlatten`, (4) un-tripped feed-staleness breakers keeping stale quotes "live" through WS outages, (5) same-tick `OnPlaceAck`/`OnCancelAck` state advance, and (6) zero market-impact assumption on trade-through prints. | All citations above |

---

## 6. Baseline vs Candidate Comparison Architecture (Part 4)

We must compare **Baseline Config #6** vs **frozen `cand_b_admit_cancel`** on identical market events without shared simulated liquidity.

| Architecture Option | Currently Supported? | Identical Market Events? | Independent Sim State? | Advantages | Limitations & Sources of Bias |
|---|---|---|---|---|---|
| **Option A: Parallel Shadow Simulation** (1 live process, 2 simulators) | **NO** | Yes (if implemented in-process) | Yes (if implemented with 2 `LivePaperSimulator`s) | Real-time side-by-side console telemetry; immediate per-window alertability | Requires refactoring `run_live_epoch`; naive alternative of running **two separate `poly-as` processes** is **INVALID** because independent WS sockets experience different TCP jitter, reconnect timing, Gamma discovery timing, and 100ms tick phase alignment |
| **Option B: Deterministic Paired Replay** (Record live once with `feeds --discover`, then run `lifecycle --source replay` twice) | **YES (today, zero strategy code edits)** | **YES (byte-identical event sequence & `mono_ns`)** | **YES (separate OS processes, zero shared liquidity)** | Zero strategy/runtime changes needed; 100% deterministic & reproducible; matches `run_entry_selection_replay.py` parity harness; avoids live 100ms batch timestamp skew by using recorded `mono_ns`; naturally gates `--exp-entry-toxic-*` | Not real-time during capture (results arrive after capture ends); relies on `feeds --discover` remaining clean and needs duration padding (`+5s` or exact window boundary fix) to avoid trailing incomplete windows; inherits `run_replay_epoch` ignoring `feed_health` events |
| **Option C: Single-Stream Live Tee + Raw Recorder** (1 live feed process writing raw capture JSONL while teeing identical timestamped events by `rx_mono_ns` to 2 `LivePaperSimulator`s) | **NO** | Yes | Yes | Combines live monitoring with deterministic post-hoc auditability; fixes 100ms timestamp skew if driven on event `rx_mono_ns` | Requires engineering refactor (`lifecycle_cmd.rs`), ring-buffer fan-out, and removing the replay-only CLI block safely without loosening `Paper`-only invariants |

**Verdict:** Adopt **Option B immediately** for the controlled forward-testing pipeline (record with `poly-as feeds --discover`, replay with `poly-as lifecycle --source replay` for Config #6 and `cand_b_admit_cancel`). Defer **Option C** until after fixing Blockers 1–4 if real-time dual-panel monitoring becomes necessary. **Never** run two separate `poly-as lifecycle --source live` processes for paired comparison.

---

## 7. Existing Capture Inventory & Holdout Audit (Part 5)

### 7.1 Metadata-Only Inventory Summary (`scripts/inventory_captures_metadata.py`)

Executed `rtk python scripts/inventory_captures_metadata.py` against `C:\Users\Tiger\Agents\Projects\AI Trading\polymarket-as-rust\logs\captures` and `data\canonical`.  
**Strict Safety Compliance:** Holdout Capture #22 (`26-11_07-40-00Z_1h15m_15w.jsonl`) was **NEVER opened, read, or hashed** (inspected only via filename and `os.stat()`). No PnL, fills, prices, books, trades, or settlement outcomes were inspected on any non-Dev file.

| # | Capture ID | Filename | Size (Bytes) | Start UTC | Mtime UTC | Windows | Gap Prev (min) | Classification | Completeness / Structural Status | Opened? |
|---:|---|---|---:|---|---|---:|---:|---|---|---|
| 1 | `DEV-01` | `22-11_10-10-00Z_29m59s_6w.jsonl` | 1,000,977,218 | 2026-11-22T10:10:00Z | 2026-11-22T10:40:00Z | 6 | — | `dev_is_21` | `complete_dev_manifest` | no |
| 2 | `DEV-02` | `22-11_14-25-00Z_25m_5w.jsonl` | 506,296,846 | 2026-11-22T14:25:00Z | 2026-11-22T14:50:00Z | 5 | +225.00 | `dev_is_21` | `complete_dev_manifest` | no |
| 3 | `DEV-03` | `22-11_15-35-00Z_25m_5w.jsonl` | 573,053,564 | 2026-11-22T15:35:00Z | 2026-11-22T16:00:00Z | 5 | +45.00 | `dev_is_21` | `complete_dev_manifest` | no |
| 4 | `DEV-04` | `22-11_16-40-00Z_29m59s_6w.jsonl` | 659,298,885 | 2026-11-22T16:40:00Z | 2026-11-22T17:09:59Z | 6 | +40.00 | `dev_is_21` | `complete_dev_manifest` | no |
| 5 | `DEV-05` | `22-11_19-45-00Z_30m_6w.jsonl` | 596,536,667 | 2026-11-22T19:45:00Z | 2026-11-22T20:14:59Z | 6 | +155.00 | `dev_is_21` | `complete_dev_manifest` | no |
| 6 | `DEV-06` | `22-11_23-15-00Z_30m_6w.jsonl` | 622,992,507 | 2026-11-22T23:15:00Z | 2026-11-22T23:44:59Z | 6 | +180.00 | `dev_is_21` | `complete_dev_manifest` | no |
| 7 | `DEV-07` | `23-11_00-55-00Z_30m_6w.jsonl` | 682,362,474 | 2026-11-23T00:55:00Z | 2026-11-23T01:24:59Z | 6 | +70.00 | `dev_is_21` | `complete_dev_manifest` | no |
| 8 | `DEV-08` | `23-11_01-40-00Z_49m59s_10w.jsonl` | 1,209,667,139 | 2026-11-23T01:40:00Z | 2026-11-23T02:29:59Z | 10 | +15.00 | `dev_is_21` | `complete_dev_manifest` | no |
| 9 | `DEV-09` | `23-11_05-45-00Z_1h14m59s_15w.jsonl` | 2,639,070,905 | 2026-11-23T05:45:00Z | 2026-11-23T06:59:59Z | 15 | +195.01 | `dev_is_21` | `complete_dev_manifest` | no |
| 10 | `DEV-10` | `23-11_15-50-00Z_1h15m2s_15w.jsonl` | 1,008,342,212 | 2026-11-23T15:50:00Z | 2026-11-23T17:05:02Z | 15 | +530.01 | `dev_is_21` | `complete_dev_manifest` | no |
| 11 | `DEV-11` | `24-11_10-15-00Z_58m31s_12w.jsonl` | 1,664,409,548 | 2026-11-24T10:15:00Z | 2026-11-24T11:13:31Z | 12 | +1,029.96 | `dev_is_21` | `complete_dev_manifest` | no |
| 12 | `DEV-12` | `24-11_11-40-00Z_1h15m_14w.jsonl` | 1,830,083,880 | 2026-11-24T11:40:00Z | 2026-11-24T12:55:00Z | 14 | +26.47 | `dev_is_21` | `complete_dev_manifest` | no |
| 13 | `DEV-13` | `24-11_13-40-00Z_1h14m59s_15w.jsonl` | 2,190,611,612 | 2026-11-24T13:40:00Z | 2026-11-24T14:55:00Z | 15 | +45.00 | `dev_is_21` | `complete_dev_manifest` | no |
| 14 | `DEV-14` | `24-11_15-30-00Z_1h15m_15w.jsonl` | 1,954,917,683 | 2026-11-24T15:30:00Z | 2026-11-24T16:45:00Z | 15 | +35.00 | `dev_is_21` | `complete_dev_manifest` | no |
| 15 | `DEV-15` | `24-11_16-55-00Z_1h14m59s_15w.jsonl` | 2,066,582,953 | 2026-11-24T16:55:00Z | 2026-11-24T18:09:59Z | 15 | +10.00 | `dev_is_21` | `complete_dev_manifest` | no |
| 16 | `DEV-16` | `24-11_19-45-00Z_1h14m59s_15w.jsonl` | 1,195,538,288 | 2026-11-24T19:45:00Z | 2026-11-24T21:00:00Z | 15 | +95.00 | `dev_is_21` | `complete_dev_manifest` | no |
| 17 | `DEV-17` | `24-11_21-35-00Z_1h14m59s_15w.jsonl` | 1,873,872,625 | 2026-11-24T21:35:00Z | 2026-11-24T22:49:59Z | 15 | +35.00 | `dev_is_21` | `complete_dev_manifest` | no |
| 18 | `DEV-18` | `24-11_23-05-00Z_1h14m59s_15w.jsonl` | 1,736,304,814 | 2026-11-24T23:05:00Z | 2026-11-25T00:20:00Z | 15 | +15.00 | `dev_is_21` | `complete_dev_manifest` | no |
| 19 | `DEV-19` | `25-11_10-35-01Z_1h14m59s_15w.jsonl` | 1,722,082,821 | 2026-11-25T10:35:01Z | 2026-11-25T11:50:00Z | 15 | +615.02 | `dev_is_21` | `complete_dev_manifest` | no |
| 20 | `DEV-20` | `25-11_12-50-01Z_1h14m58s_15w.jsonl` | 2,101,929,945 | 2026-11-25T12:50:01Z | 2026-11-25T14:04:59Z | 15 | +60.01 | `dev_is_21` | `complete_dev_manifest` | no |
| 21 | `DEV-21` | `26-11_00-50-00Z_1h14m59s_15w.jsonl` | 1,320,915,789 | 2026-11-26T00:50:00Z | 2026-11-26T02:05:00Z | 15 | +645.01 | `dev_is_21` | `complete_dev_manifest` | no |
| 22 | `HOLDOUT-22` | `26-11_07-40-00Z_1h15m_15w.jsonl` | 2,317,882,237 | 2026-11-26T07:40:00Z | 2026-11-26T08:55:00Z | 15 | +335.00 | `holdout_candidate_finalized` | `locked_holdout_unopened` | **NO** |
| 23 | `26-11_14-45-01Z_1h15m` | `26-11_14-45-01Z_1h15m.inprogress.jsonl` | 2,173,865,566 | 2026-11-26T14:45:01Z | 2026-11-26T15:56:50Z | 15 (14 comp) | +350.02 | `incomplete_or_unsuitable` | `incomplete_inprogress` (ends `poly_price_change` at `15:56:50Z`, no `feeds_summary`) | envelope only |
| 24 | `26-11_19-25-00Z_1h14m59s_15w` | `26-11_19-25-00Z_1h14m59s_15w.jsonl` | 1,199,169,117 | 2026-11-26T19:25:00Z | 2026-11-26T20:39:59Z | 15 | +208.16 | `holdout_candidate_finalized` | `complete_finalized` (`feeds_summary`, `19:25–20:40Z`) | envelope only |
| 25 | `26-11_21-05-00Z_1h14m59s_15w` | `26-11_21-05-00Z_1h14m59s_15w.jsonl` | 1,338,218,422 | 2026-11-26T21:05:00Z | 2026-11-26T22:19:59Z | 15 | +25.00 | `holdout_candidate_finalized` | `complete_finalized` (`feeds_summary`, `21:05–22:20Z`) | envelope only |
| 26 | `26-11_22-45-00Z_1h14m59s_15w` | `26-11_22-45-00Z_1h14m59s_15w.jsonl` | 1,979,522,946 | 2026-11-26T22:45:00Z | 2026-11-27T00:00:00Z | 15 | +25.00 | `holdout_candidate_finalized` | `complete_finalized` (`feeds_summary`, `22:45–00:00Z`) | envelope only |

All paths resolve under `C:\Users\Tiger\Agents\Projects\AI Trading\polymarket-as-rust\logs\captures\`. Byte-size duplicates: `0`. Temporal overlaps: `0`.

### 7.2 Reconciling the "300+ Recorded Windows" Expectation

1. **Across all 26 live 5m capture files:** `241` (Dev-21) + `60` (4 finalized post-Dev captures) + `15` (14 complete + 1 partial in `#23 .inprogress`) = **316 total windows started** (**315** excluding the truncated 15th window in `#23`). Therefore, "300+ windows" reflects the **corpus total**, NOT 300+ *new* windows outside Dev-21.
2. **Additional `data/canonical/` files (`101` files, `39,352,760,505` bytes):** All `101` files are `btc-updown-15m-<epoch>_1w.jsonl` spanning a single 25.25-hour PMData day (`2026-07-15T00:00:00Z` to `2026-07-16T01:15:00Z`). Per `docs/pmdata-phase0-historical-report.md:6, 51-54` and `docs/hybrid-historical-pipeline.md:38-44, 52`, PMData has `mono_ns = null`, `clock_sync = null`, `MissingBinanceSpot`, 15m horizon (vs 5m strategy), and **unverified live equivalence**. They are **unsuitable** (`Category 4`) for 5m lead-lag / microstructure validation.

### 7.3 Dataset Classification & Temporal Cluster Analysis

- **Category 1 — Existing Development Dataset (`21` files, `241` windows):** `DEV-01`..`DEV-21` (`2026-11-22T10:10Z` to `2026-11-26T02:05Z`). Locked in `scripts/dev_captures_manifest.json` (`16` trailing windows in Dev-21 are `complete=false` because `feeds --windows N` stops just before `expiry_ts_ms`, `feeds_cmd.rs:813-821`).
- **Category 2 — Additional Available Development Candidates:** **None recommended for Development absorption.** Absorbing `#24`–`#26` into Development would leave only Capture `#22` (`15w`) as Holdout. Keep `#24`–`#26` clean as OOS / Holdout Vault candidates unless explicitly reassigned by a pre-registered Walk-Forward fold.
- **Category 3 — Potential Untouched Holdout Candidates (`4` finalized files, `60` windows):**
  - `HOLDOUT-22` (`26-11_07-40-00Z_1h15m_15w.jsonl`, `15w`) — standalone morning session (`+335m` after `DEV-21`).
  - **Cluster 26-PM (`#24`, `#25`, `#26`, `45w`):** All three fall on the same UTC evening (`19:25Z`–`00:00Z`) separated by exactly **25.00 minutes** between `#24->#25` and `#25->#26`. Because BTC volatility, spread regimes, and Polymarket LP behavior auto-correlate over 25-minute gaps, `#24`–`#26` constitute **at most 1–2 semi-independent regime blocks**, not 3 independent captures.
- **Category 4 — Incomplete / Unsuitable (`1` raw + `101` PMData 15m):**
  - `26-11_14-45-01Z_1h15m.inprogress.jsonl`: ended mid-15th window at `15:56:50Z` (`~3m10s` early, no `feeds_summary`). Unsuitable for Holdout Vault; salvageable only as a 14-complete-window diagnostic trace if ever finalized/audited.
  - `data/canonical/btc-updown-15m-*_1w.jsonl` (`101` files): 15m PMData lacking Binance spot and `mono_ns`.

### 7.4 Proposed Holdout Vault Structure & Manifest

Create an immutable, separate manifest (do NOT modify `scripts/dev_captures_manifest.json` and do NOT open Capture #22 until single-shot unlock):

```text
scripts/holdout_vault_manifest.json    # Tracks locked Holdout Vault captures (#22, #24, #25, #26)
docs/holdout-receipts/<run-id>.json    # Single-shot unlock receipt written upon official evaluation
```

- **Vault rules:** `dev_dataset_guard.py` continues failing closed on any Holdout stem/marker. A dedicated `--unlock-holdout <vault-id>` runner hashes files *only* at the moment of the single-shot pre-registered run, writes an immutable unlock receipt, and permanently retires any evaluated vault capture from future parameter selection.

---

## 8. Walk-Forward Design & Statistical Sufficiency (Part 6)

### 8.1 Statistical Sufficiency Estimate (Computed from Dev IS-21 Data Only)

Using the `21` Development captures (`241` total windows: `225` complete, `16` incomplete) from `26-11_07-55-07Z_1runs_21caps-241w` and the `15` changed windows documented in `docs/entry-selection-adverse-trend-investigation.md:157-176`:

| Unit of Analysis | `N` | Mean `dNet` | Sample SD | SE | `t`-stat | 80%-Power `N` (`alpha=0.05`, two-sided) | Notes |
|---|---:|---:|---:|---:|---:|---:|---|
| **Per-Window (all Dev)** | 241 | +$0.08315 | $0.81297 | $0.05237 | 1.588 | **750** windows | Activation/change rate = `15/241` (`6.22%`) |
| **Per-Window (complete only)** | 225 | +$0.08907 | $0.84119 | $0.05608 | 1.588 | **700** windows | All 15 changed windows were complete (`15/225 = 6.67%`) |
| **Per-Window (ex-Cap #21)** | 226 | +$0.04973 | $0.58957 | $0.03922 | 1.268 | **1,103** windows | Excludes single `+$9.00` Cap #21 save (`T#238`) |
| **Per-Capture (all Dev)** | 21 | +$0.95428 | $2.49311 | $0.54404 | 1.754 | **54** captures | Cluster-adjusted window SE = `$0.04767` (`DEFF=0.829`, `t=1.744`) |
| **Per-Capture (ex-Cap #21)** | 20 | +$0.56199 | $1.77228 | $0.39629 | 1.418 | **78** captures | Shows heavy tail sensitivity to rare toxic episodes |
| **Per-UTC-Day** | 5 | +$4.00796 | $4.85436 | $2.17094 | 1.846 | **12** days | Days `22-11`..`26-11`; `23-11` was negative (`-$3.5140`) |

**Key statistical conclusion:**
1. **Why raw window counts mislead:** Because `cand_b_admit_cancel` alters only `~6.2%` of windows and its `dNet` is heavy-tailed (`+$9.00`, `+$4.80`, `+$4.00`, `-$5.23`), **the existing 21 Dev captures (`241w`) are themselves underpowered (`t = 1.59–1.75`)**, and the `60` post-Dev finalized windows (`4` captures on `1` UTC day) yield **~3.7 expected changed windows**—far too small for standalone Walk-Forward validation.
2. **Sample size needed for future forward-test / OOS data:**
   - **Minimum non-inferiority / mechanism confirmation bar (Gate M):** **`400–500` fresh complete OOS windows** (`~27–34` clean 15w captures spanning **`>= 7–10` distinct UTC days**), yielding `~25–31` expected changed windows to verify positive/non-negative `dNet`, merge-gain retention `>= 85%`, and `>= 5sh` stranding reduction without one outlier dominating.
   - **Full 80%-power net-PnL superiority bar (`alpha=0.05`):** Accounting for `30–50%` winner's-curse shrinkage from in-sample selection (`+$0.083/w` -> `+$0.04–$0.058/w`), **`1,500–3,000` complete OOS windows** (`100–200` 15w captures across **`>= 20–30` UTC days** and multiple BTC volatility regimes) are required.

### 8.2 Chronological Walk-Forward Architecture (Capture-Block Split + Purge Gaps)

- **Atomic unit:** Complete captures (`5–15` windows), grouped into **macro time-blocks separated by `>= 3 hours` (`180 min`)** so contiguous captures (`10–45 min` gaps on `22-11`, `23-11`, `24-11`, `26-11`) never split across Train/Test boundaries.
- **Dev-21 Retrospective Diagnostic Blocks (to verify temporal stability without re-tuning):**
  - **Block A (`DEV-01`..`DEV-06`, `22-11`, `34w`):** Gap after Block A = `70 min` (`DEV-06 -> DEV-07`); use Block A+`DEV-07..09` (`23-11 07:00Z`, `65w`) vs `DEV-10` (`23-11 15:50Z`, `+530m` gap) and `DEV-11..18` (`24-11`, `+1030m` gap) to respect `>= 3h` purging:
    - *Fold D1:* Train `[DEV-01..DEV-09]` (`65w`, ends `23-11 07:00Z`) -> Purge `8.8h` -> Test `[DEV-10..DEV-18]` (`131w`, `23-11 15:50Z`..`25-11 00:20Z`).
    - *Fold D2:* Train `[DEV-01..DEV-18]` (`196w`, ends `25-11 00:20Z`) -> Purge `10.2h` -> Test `[DEV-19..DEV-21]` (`45w`, `25-11 10:35Z`..`26-11 02:05Z`).
- **Prospective Expanding-Window Forward Folds (once new captures arrive):**
  - *Fold F1:* Development = `Dev-21` (`241w`, fixed `cand_b_admit_cancel` frozen) -> Purge `>= 3h` -> Forward Test Block 1 (target `>= 150–200` fresh complete windows across `>= 4` UTC days; existing `#22` + `#24..#26` = `60w` can serve as an initial `60w` pilot sub-block if `#22` is kept in Holdout Vault or folded per operator decision).
  - *Fold F2:* Forward Test Block 1 becomes eligible for Development **only after** (a) all sessions pass integrity audit, (b) F1 metrics are permanently frozen in a signed report, and (c) **any parameter revision triggered by F1 increments the candidate ID (`cand_c_*`) and prohibits re-scoring F1 as OOS.** If no parameters change, F1+F2 pool as cumulative OOS evidence, keeping a separate untouched final Holdout Vault (`>= 150w`) untouched until final promotion.
- **Selection-bias defense:** Track the cumulative trial counter `K` (number of gate variants/thresholds tested across Dev + Walk-Forward folds), enforce the pre-committed plateau check (`$0.02–$0.03`, `3s–10s`), and adjust confidence thresholds (Deflated Sharpe / Bonferroni-adjusted `p` over `K`) whenever any threshold changes.

---

## 9. Live Demo Forward-Testing Protocol & Integrity Rules (Parts 7–8)

### 9.1 Frozen Experiment Configurations

| Role | Config Identity | Exact Settings |
|---|---|---|
| **Baseline** | `Config #6` (`DEFAULTS.json`) | `gamma=0.12`, `v_max=$50`, `base_size=20sh`, `min_spread_ticks=1`, `max_combined_bid=$0.98`, `max_cross_tick_loss=$0.08`, `max_entry_prob=0.80`, `max_entry_price=0.65`, `lead_lag=(0.015, 1000ms, 1000ms, dir=true)`, `hedge_skew_mult=1.0`, `cap_tier1_reducing_to_delta=true`, `tier1_hedge_trigger_price=off`, `entry_open_delay=15s`, `entry_cutoff=120s`, `latency_ms=40ms`, `queue_decay=conservative` |
| **Candidate** | `cand_b_admit_cancel` (frozen) | Identical to Config #6 **plus**: `--exp-entry-toxic-spread-micro 30000` (`$0.03`), `--exp-entry-toxic-flow-window-ms 5000`, `--exp-entry-toxic-mode admit-cancel` (flat-only `q_up == q_dn`, trailing Sell-minus-Buy shares `> 0`) |

### 9.2 Experiment Controls & Invalidation Rules

1. **Identical Market-Data Source & Timestamps:** Record live sessions once using `poly-as feeds --discover --windows <N>` (or padded duration `N * 300s + 10s` after fixing trailing cutoff), then run Config #6 and `cand_b_admit_cancel` via `poly-as lifecycle --source replay` against that exact `.jsonl` with `POLY_*` env vars stripped.
2. **Independent Simulator State:** Separate OS subprocesses per configuration (`FifoPaperBroker`, `PaperLedger`, `RiskActor`, `MathPipeline`, `EntryToxicityTracker` isolated per run).
3. **Identical Binary, Version, Fee, & Latency Settings:** Both variants execute against the exact same `poly-as.exe` SHA-256, Git commit SHA, `40ms` wire latency, `conservative` queue decay, and `FeeSchedule`.
4. **Window Inclusion Rules:**
   - Primary paired evaluation uses **complete windows only** (`window_end.payload.complete == true`).
   - Incomplete trailing windows (`complete == false`) MUST be reported separately as mark-to-market (`unrealized_pnl_micro`) and excluded from realized paired PnL tests.
   - Sessions missing `feeds_summary` or starting mid-window (`--allow-mid-window`) are excluded from formal validation.
5. **Session Duration & Minimum Observation:** Target `>= 15` full windows (`75m`) per capture session (or `12–15` windows); accumulate across `>= 7–10` distinct UTC days to reach the `400–500` complete-window pilot bar (`>= 25` expected changed windows).
6. **Restart & Recovery:** Never attempt mid-window resume. If a capture crashes, close/mark it `incomplete_or_unsuitable`, wait for the next clean 5m UTC boundary, and start a fresh session ID.
7. **Artifact Retention:** Store raw capture `.jsonl`, both replay `.jsonl` outputs, terminal logs, and run-manifest `.json` under an immutable directory `logs/forward_tests/<experiment-id>/<session-id>/` with `0` overwrites.
8. **Session Invalidation Criteria (Disqualify Session Before Inspecting Candidate Delta):**
   - Host clock drift `|offset_ms| > 1000ms` at start or during capture.
   - Polymarket or Binance WebSocket disconnect / stale timeout `> 15s` inside an active window (requires `feed_health` logging/parsing).
   - Missing `feeds_summary` or JSON truncation (`tail_valid_json == false`).
   - Binary hash, Git SHA, or `EngineConfig` hash mismatch between Baseline and Candidate runs.
   - Any `window_end` sum-vs-`summary` reconciliation error (`!= 0` micro-USDC).

### 9.3 Required Metrics & Telemetry Coverage

| Metric | Current JSONL Source | Status / Gap |
|---|---|---|
| Realized Net PnL | `summary.realized_pnl_micro`, `window_end.realized_pnl_micro` | Available (separate from `unrealized_pnl_micro`) |
| Maker Merge Gain / Pos & Neg Merge | `summary.total_merge_gain_micro`, `positive_merge_gain_micro`, `negative_merge_loss_micro`; `merge.realized_gain_micro` | Available |
| Settlement PnL | `summary.settlement_pnl_micro`, `window_end.settlement_pnl_delta_micro` | Available |
| Residual Inventory, Stranded (`>=5sh`), Dust (`<5sh`) | `window_end.residual_q_up_micro`, `residual_q_dn_micro`, `residual_dust_ticks` | Available per window |
| Fill Count & Partial Fill Count | `summary.fills_count`, `window_end.fills_count`, `fill.filled_shares_micro` | **Gap:** partial vs full fill flag not explicitly emitted on `fill` event |
| Order Submissions & Cancels | `summary.orders_submitted`, `orders_replaced`, `orders_canceled`, `order_action` | Available |
| Cancellation Latency | Fixed `40ms` in `FifoBrokerConfig`; actual elapsed `cancel_ack - cancel_send` | **Gap:** explicit per-cancel latency histogram not logged |
| Gate Activations, Suppressed Entries, Opp Cost | Derive paired `baseline - candidate` on changed windows; direct gate-trigger telemetry | **Gap:** `EntryToxicityTracker` triggers not yet logged as a dedicated JSONL event |
| Max Drawdown & Worst Complete Window | Derived from chronological `window_end` (`complete=true`) series | Available post-hoc |
| Complete vs Incomplete Windows | `window_end.complete` (`true` vs `false`) | Available; always report both counts & separate MTM |

All reports must include: (1) aggregate paired totals, (2) per-capture breakdown, and (3) per-window distribution (`median`, `IQR`, `p5`, `min`, positive/negative changed-window counts, and `complete=false` MTM separated).

### 9.4 Experiment Integrity Rules & Exploratory vs Formal Validation

1. **Exploratory Demo Runs** (bug hunting, latency tuning, diagnostic inspection on Dev or disposable live captures): results count as **Development evidence** only and can never be cited as OOS validation.
2. **Formal Validation Runs** require: (a) a pre-committed, frozen candidate & protocol before the first market tick of the session, (b) zero code/parameter changes while the run is in progress, (c) clean `git status` (no uncommitted edits), and (d) blinded/automated invalidation checks before inspecting PnL deltas.
3. **Rule of Contamination:** Any experiment whose output motivates a parameter tweak, threshold change, or gate modification **permanently converts that dataset into Development evidence** and mandates a **new experiment identity** (`exp-id`) and fresh forward data.
4. **Never mix commits or simulator versions:** Every experiment manifest must record:

```json
{
  "experiment_id": "fwd-cand_b_admit_cancel-v1",
  "run_kind": "formal_validation | exploratory_demo",
  "git_commit_sha": "<40-char SHA>",
  "git_dirty": false,
  "strategy_config_sha256": "<sha256 of canonical EngineConfig + candidate flags>",
  "binary_sha256": "<sha256 of poly-as.exe>",
  "simulator_version": "poly-as <semver> / fifo-v1",
  "dataset_or_session_id": "<capture stem>",
  "start_utc": "2026-11-27T00:00:00Z",
  "end_utc": "2026-11-27T01:15:00Z",
  "runtime_mode": "option_b_paired_replay | option_c_live_shadow",
  "raw_capture_sha256": "<sha256>",
  "baseline_jsonl_sha256": "<sha256>",
  "candidate_jsonl_sha256": "<sha256>"
}
```

---

## 10. Known Limitations & Unresolved Blockers

### Hard Blockers (Must Fix Before Formal Demo Validation)

1. **B1 — Organic feed-staleness breakers disabled (`runtime.rs:579-582`):** `FaultInjection::None` stamps both heartbeats every tick regardless of actual WS arrival times, preventing `PolymarketFeedStale`/`BinanceFeedStale` protection and masking outage ticks during Demo/Replay.
2. **B2 — `run_live_epoch` 100ms batch timestamp skew & separate-ring draining (`lifecycle_cmd.rs:3466, 3487-3508`):** Direct `--source live` collapses sub-100ms cross-feed ordering and feeds batch `now_ms` to `FifoPaperBroker`/`EntryToxicityTracker`. (Bypassed by Option B `feeds --discover` + `lifecycle --source replay`, which uses recorded `mono_ns`, though `run_replay_epoch` still ignores `feed_health` at `3858`.)
3. **B3 — `FixedBook<10>` zero-depth queue bug (`lifecycle_cmd.rs:1148-1160, 1886`):** Orders placed below the top 10 levels get `volume_ahead = 0`, producing non-executable optimistic fills; `BookSnapshot` also skips `PendingCancel` (`1530-1540`).
4. **B4 — Immediate `RiskFeedback` vs 40ms broker wire delay (`lifecycle_cmd.rs:2236-2268`) & 0ms FAK flatten (`2115-2147`):** Same-tick `OnPlaceAck`/`OnCancelAck` causes FSM/broker state divergence, and instant FAK ignores `taker_delay_ms`.
5. **B5 — Insufficient OOS sample & incomplete trailing windows (`feeds_cmd.rs:813-821`):** Only `60` finalized post-Dev 5m windows (`1` UTC day) exist outside Dev-21, and `feeds --windows N` cuts off trailing windows milliseconds before `expiry_ts_ms`.

### Non-Blocking Approximations (Document & Monitor)

- Atomic zero-delay pair merge frees capital faster than on-chain/relayer settlement batching (`accounting.rs:181-266`).
- Zero market impact on passive trade-through prints (`fifo_book.rs:403-420`).
- Missing explicit `partial_fill` boolean and `entry_toxic_triggered` JSONL telemetry events (`lifecycle_report.rs:265-274, 2230-2293`).

---

## 11. Recommended Next Steps (Priority Order)

1. **Fix `feeds --windows N` trailing-window cutoff** (`feeds_cmd.rs:813-821`) and wire real feed-staleness timestamps + `feed_health` handling into `RiskActor` (`runtime.rs:579-582`) and `run_replay_epoch` (`lifecycle_cmd.rs:3858`).
2. **Fix simulator queue/ack fidelity bugs:** query full `BookMaintainer` depth (not `FixedBook<10>`) in `submit_broker_order`, apply `BookSnapshot` updates to `PendingCancel`, and align `OnPlaceAck`/`OnCancelAck` timing with broker latency.
3. **Add missing forward-test telemetry & run-manifest automation:** log `entry_toxic` trigger/cancel events, `partial_fill` flag, and auto-emit the Section 9.4 experiment-manifest JSON on every Option B paired replay.
4. **Create `scripts/holdout_vault_manifest.json`** locking `#22`, `#24`, `#25`, `#26` without inspecting them, and accumulate fresh Option B live captures across `>= 7–10` UTC days (`400–500` complete windows minimum) before executing any formal validation decision.
5. **Optionally build Option C (single-stream live Tee + raw recorder)** if real-time dual-strategy monitoring is desired alongside Option B paired replay.

---

## 12. Simulator Hardening Pass Addendum (2026-11-27)

All infrastructure blockers **B1–B4**, trailing-window capture truncation, telemetry gaps, and experiment-manifest automation identified in Sections 5, 9, and 10 have been fixed without altering Baseline Config #6, frozen `cand_b_admit_cancel` parameters, `MandatoryFlatten`, passive reducing-leg behavior, or `DEFAULTS.json`.

### 12.1 Summary of Hardening Fixes & Regression Tests

1. **Organic Feed-Health & Staleness Tracking (`bcc12f5`):**
   - *Root cause:* `RiskActor::step` unconditionally called synthetic Polymarket/Binance heartbeat refresh under `FaultInjection::None`, and `run_replay_epoch` dropped `"feed_health"` events.
   - *Code changes:* Added `FeedHealthMode::{Organic, SyntheticFallback}`, `FeedLivenessState::{Healthy, Delayed, Stale, Disconnected, Recovered}`, `TrackedFeed::{Polymarket, Binance}`, `BreakerReason::{PolymarketFeedDisconnected, BinanceFeedDisconnected}`, delayed thresholds (`1500ms`/`1000ms`), and `binance_required` in [breakers.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/risk-lifecycle/src/breakers.rs) and [runtime.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/risk-lifecycle/src/runtime.rs). Wired `Organic` mode and `"feed_health"` handling into `run_live_epoch` and `run_replay_epoch` using the monotonic replay clock (`cur_sim_ns`) in [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs), keeping `SyntheticFallback` only for synthetic/canonical harnesses (`run_sim_epoch`, `run_canonical_replay_epoch`, isolated test fixtures).
   - *Tests:* `test_feed_liveness_thresholds_boundaries_disconnect_recovery_and_ooo`, `organic_feed_staleness_disconnect_and_recovery_without_fault_injection`, `run_replay_epoch_enforces_organic_feed_health_and_replay_clock`.

2. **Trailing-Window Capture Completeness (`e0f02fb`):**
   - *Root cause:* `feeds --discover --windows N` computed exact `N * 300s` sleep durations, terminating trailing windows right before `expiry_ts_ms`.
   - *Code changes:* Added `TRAILING_WINDOW_EXPIRY_GRACE_MS = 1_500`, `TRAILING_WINDOW_MAX_EXTRA_WAIT_MS = 5_000`, `WindowCaptureTracker`, `CaptureCompletenessSummary`, `CaptureShutdownReason`, and `CapturedWindowStatus` across [feeds_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/feeds_cmd.rs) and [feeds_report.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/feeds_report.rs), with final ring drain on normal/graceful/interrupt exits.
   - *Tests:* `window_capture_tracker_covers_complete_delayed_missing_multi_shutdown_interrupt_and_boundary`.

3. **Execution Simulator Fidelity (`c844df1`):**
   - *Root cause:* `submit_broker_order` fell back to `FixedBook<10>` (`volume_ahead = 0` past top 10 levels), `BookSnapshot` ignored `PendingCancel` orders, `execute_commands` sent `OnPlaceAck`/`OnCancelAck` immediately on submission ticks, and `ExecuteFlattenFak` filled at `0ms` latency.
   - *Code changes:* Added `BookMaintainer::apply_fixed_book_snapshot`, `DepthLookup::{Known, Zero, Incomplete, Missing}`, and `depth_at` in [book_maintainer.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/feeds/src/book_maintainer.rs); added `QueueDepthState::{Known, Zero, Incomplete, Missing}` conservative fill rules (`Missing` refuses all fills, `Incomplete` refuses at-price queue fills) and `BrokerAckEvent::{PlaceAck, CancelAck}` ordering (`CancelAck` before `PlaceAck` on equal timestamps) in [fifo_book.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/paper-sim/src/fifo_book.rs); updated `BookSnapshot` to update `PendingCancel` orders via `fillable_prices`, aligned `OnPlaceAck`/`OnCancelAck` with broker latency (`0ms` immediate, `>0ms` via `advance_sim_time`), and scheduled `PendingFlattenFak` at `order_latency_ms + taker_delay_ms` (`90ms` default) against arrival L2 depth in [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs).
   - *Tests:* `book_maintainer_depth_at_distinguishes_missing_incomplete_zero_and_known`, `conservative_queue_depth_states_prevent_unrealistic_fills`, `pending_cancel_updates_queue_before_during_and_stops_at_cancel_ack`, `same_timestamp_orders_cancel_ack_before_place_ack`, `submit_broker_order_uses_full_book_maintainer_depth_and_unknown_state`, `book_snapshot_updates_pending_cancel_and_preserves_cancel_latency_window`, `delayed_fak_flatten_executes_against_arrival_book_and_clears_on_expiry`, `delayed_ack_timing_aligns_feedback_across_0ms_40ms_and_100ms`.

4. **Live Ingress Timestamp Ordering (`eb40e52`):**
   - *Root cause:* `run_live_epoch` drained Binance, Oracle, and Polymarket ring buffers once every 100ms and stamped Polymarket events with batch `now_ms`.
   - *Code changes:* Added `rx_mono_ns()` on ingress events in [events.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/feeds/src/events.rs), 10ms ingress draining in `run_live_epoch` sorted by `(rx_mono_ns, priority, source_seq)` (`Health < Poly < Binance < Oracle`), per-event `ev_ts_ms` conversion, and non-regressing out-of-order clock handling (`LiveEventOrderingStats`) while keeping strategy evaluation on its 100ms grid.
   - *Tests:* `live_event_ordering_sorts_by_rx_mono_ns_and_deterministic_tie_break`, `live_event_ordering_detects_out_of_order_without_regressing_sim_clock`.

5. **Forward-Testing Telemetry (`1f3adb0`):**
   - *Code changes:* Added `"entry_gate"` JSONL events (all 9 required fields plus mode/threshold metadata), `"order_lifecycle"` events (`submitted`, `place_ack`, `cancel_requested`, `cancel_ack`), additive `"fill"` fields (`is_partial_fill`, `order_original_size_micro`, `order_remaining_size_micro`, `queue_depth_state`, `volume_ahead_at_submit_micro`), `"flatten"`/`"flatten_unfilled"` submission & execution latency fields, strict separation of `realized_pnl_micro` vs `incomplete_window_mtm_pnl_micro`, explicit `residual_dust_shares_micro` vs `residual_stranded_shares_micro`, and `reconciliation_diff_micro` in [lifecycle_report.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_report.rs) and [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs).
   - *Tests:* `telemetry_emits_entry_gate_all_nine_fields_and_counters`, `telemetry_emits_order_lifecycle_partial_fill_unknown_depth_and_flatten_latency`, `telemetry_separates_realized_from_incomplete_mtm_dust_stranded_and_reconciles_zero`.

6. **Immutable Experiment Run Manifest & Finalization Integrity (`7c396b9`):**
   - *Usage:* Every `poly-as lifecycle` run writes `<stem>.manifest.json` (`OpenOptions::create_new` immutability, zero credentials/wallet addresses, SHA-256 of binary, canonical strategy config, simulator config, and capture input) at startup and `<stem>.finalization.json` (`output_jsonl_sha256`, window counts, `reconciliation_ok`, `feed_stale_trips`, `feed_disconnect_events`, `out_of_order_events`, `session_valid`) after closing JSONL, via [experiment_manifest.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/experiment_manifest.rs). Paired baseline/candidate runs can be verified with `compare_paired_manifests` and `verify_finalization_integrity`.
   - *Tests:* 5 unit tests in `experiment_manifest.rs` plus end-to-end verification in `run_replay_epoch_enforces_organic_feed_health_and_replay_clock`.

### 12.2 Remaining Non-Blocking Limitations

- **Atomic zero-delay pair merge:** `PaperLedger::execute_pair_merge` still frees capital immediately rather than modeling relayer confirmation batches.
- **Zero passive market impact:** Trade-through prints fill simulated resting bids without depleting downstream market order-flow liquidity.
- **Multi-day OOS sample size (`B5`):** Dataset volume outside Dev-21 remains `60` finalized post-Dev 5m windows (`1` UTC day). Formal Walk-Forward / Gate M confirmation still requires accumulating `>= 400–500` fresh complete OOS windows across `>= 7–10` UTC days via Option B (`feeds --discover` + paired `lifecycle --source replay`).

---

## Final Decision Table

| Question | Hardening Status | Finding | Evidence | Blocker? |
|---|---|---|---|---|
| **Can Lifecycle run in Demo safely?** | `Not applicable` | **Yes (unchanged).** `lifecycle_cmd.rs` has zero imports or calls to `execution::ClobRestClient` / `RelayerClient`; `cand_b_admit_cancel` is off by default and hard-blocked under `--source live`. | [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L10-L44), [clob_rest.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/execution/src/clob_rest.rs#L347-L664) | **No** (strip `POLY_*`/signing keys as defense-in-depth) |
| **Can it receive genuinely live market data accurately?** | `Fixed` | **Yes.** `run_live_epoch` polls every 10ms, sorts all four feeds by `rx_mono_ns` with deterministic tie-breaking, detects OOO arrivals without clock regression, and drives organic `RiskActor` staleness/disconnect breakers. | [events.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/feeds/src/events.rs#L142-L216), [breakers.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/risk-lifecycle/src/breakers.rs), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs#L4229-L4665) | **No** |
| **Does `feeds --windows N` capture full trailing windows?** | `Fixed` | **Yes.** `WindowCaptureTracker` holds shutdown through `expiry_ts_ms + 1500ms` grace (capped at `+5000ms`), drains rings at exit, and logs explicit completeness metadata. | [feeds_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/feeds_cmd.rs), [feeds_report.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/feeds_report.rs) | **No** |
| **Can it simulate execution credibly?** | `Partially fixed` | **Yes for controlled A/B Demo & Replay.** Full `BookMaintainer` depth, conservative `Incomplete`/`Missing` queue refusal, `PendingCancel` snapshot updates, latency-aligned acks, delayed FAK flatten, and organic replay `feed_health` are in place; atomic merges and zero passive impact remain as known non-blocking approximations. | [book_maintainer.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/feeds/src/book_maintainer.rs), [fifo_book.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/paper-sim/src/fifo_book.rs), [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs) | **No** |
| **Are telemetry and immutable manifests complete?** | `Fixed` | **Yes.** Emits `entry_gate` (9 fields), `order_lifecycle`, `is_partial_fill`, dust vs stranded inventory, strict realized vs incomplete MTM, `reconciliation_diff_micro`, and `create_new` `.manifest.json` + `.finalization.json`. | [lifecycle_report.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_report.rs), [experiment_manifest.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/experiment_manifest.rs) | **No** |
| **Can Baseline and Candidate run on identical events?** | `Fixed` | **Yes via Option B** (`feeds --discover` + paired `lifecycle --source replay`), now with full `feed_health` propagation and automated manifest pairing checks. | [lifecycle_cmd.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/lifecycle_cmd.rs), [experiment_manifest.rs](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/crates/cli/src/experiment_manifest.rs) | **No** |
| **Is there enough OOS data for formal Walk-Forward?** | `Not fixed` | **No (data-collection dependency).** Only `60` finalized post-Dev 5m windows (`1` UTC day) exist; requires collecting `>= 400–500` fresh complete OOS windows across `>= 7–10` UTC days. | [inventory_captures_metadata.py](file:///C:/Users/Tiger/.gemini/antigravity/worktrees/polymarket-as-rust/entry_selection_adverse_trend/scripts/inventory_captures_metadata.py), Section 8.1 | **Yes** (multi-day live collection) |

---

## Final Recommendation

**READY FOR CONTROLLED DEMO PREPARATION:**

1. Use Option B (`poly-as feeds --discover` followed by paired `poly-as lifecycle --source replay` for Config #6 vs `cand_b_admit_cancel`) with `POLY_*`/signing keys stripped from the environment.
2. Lock `#22`, `#24`, `#25`, `#26` without opening them, and collect `>= 400–500` fresh complete 5m windows across `>= 7–10` distinct UTC days while verifying every session's `<stem>.manifest.json` and `<stem>.finalization.json` (`session_valid == true`, `reconciliation_ok == true`).
