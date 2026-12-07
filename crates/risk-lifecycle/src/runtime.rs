use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Condvar, Mutex};
use std::thread::JoinHandle;

use arc_swap::ArcSwap;
use core_types::{FeeSchedule, MicroUsdc, ONE_DOLLAR_MICRO, ONE_SHARE_MICRO, Outcome, SharesMicro};
use math_engine::QuoteOutput;
use serde::{Deserialize, Serialize};
use tokio::sync::mpsc::{self, error::TrySendError};

use crate::breakers::{
    BreakerConfig, BreakerStatus, CircuitBreakers, FeedHealthSnapshot, TrackedFeed,
};
use crate::error::RiskLifecycleError;
use crate::lifecycle::{EpochLifecycleController, EpochPhase, LifecycleAction, LifecycleInput};
use crate::station7_risk::{
    DollarNotionalRiskEngine, FlattenAction, OrderRegistrySnapshot, RiskConfig, RiskDecision,
    RiskEvaluationInput, RiskTier,
};
use crate::station8_hysteresis::{
    CancelReason, HysteresisGate, HysteresisInput, OrderAction, OrderSlotState, SizedQuote,
};

/// Conflated, latest-wins quote proposal published lock-free from Pricing to Risk.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct QuoteProposal {
    /// Monotonic proposal sequence.
    pub seq: u64,
    /// Evaluation timestamp in milliseconds.
    pub now_ms: u64,
    /// Active 5m epoch expiration timestamp in ms.
    pub expiry_ms: u64,
    /// Active market tick size in micro-USDC.
    pub tick_size_micro: MicroUsdc,
    /// Station 6 dual-bid quote output.
    pub quote: QuoteOutput,
    /// Raw unrounded UP target bid price in USD.
    pub bid_up_raw: f64,
    /// Raw unrounded DOWN target bid price in USD.
    pub bid_dn_raw: f64,
    /// `true` when Station 6 capped UP bid below its raw target.
    #[serde(default)]
    pub price_capped_up: bool,
    /// `true` when Station 6 capped DOWN bid below its raw target.
    #[serde(default)]
    pub price_capped_dn: bool,
    /// `true` when UP bid lies outside `max_entry_prob` and is authorized only to offset held DOWN shares.
    #[serde(default)]
    pub hedge_only_up: bool,
    /// `true` when DOWN bid lies outside `max_entry_prob` and is authorized only to offset held UP shares.
    #[serde(default)]
    pub hedge_only_dn: bool,
    /// Orderbook best bid for UP outcome.
    pub best_bid_up: Option<MicroUsdc>,
    /// Orderbook best bid for DOWN outcome.
    pub best_bid_dn: Option<MicroUsdc>,
    /// Orderbook best ask for UP outcome.
    pub best_ask_up: Option<MicroUsdc>,
    /// Orderbook best ask for DOWN outcome.
    pub best_ask_dn: Option<MicroUsdc>,
    /// Fast-path Binance spot jump defensive cancel flag.
    pub defensive_cancel: bool,
    /// Per-side Binance lead-lag cancel / cooldown flag for UP bids.
    #[serde(default)]
    pub defensive_cancel_up: bool,
    /// Per-side Binance lead-lag cancel / cooldown flag for DOWN bids.
    #[serde(default)]
    pub defensive_cancel_dn: bool,
    /// Replay-only entry toxicity flag for UP leg (only enforced when inventory is flat).
    #[serde(default)]
    pub entry_toxic_up: bool,
    /// Replay-only entry toxicity flag for DOWN leg (only enforced when inventory is flat).
    #[serde(default)]
    pub entry_toxic_dn: bool,
    /// When `true`, flat toxic entries also cancel resting quotes (`admit-cancel`);
    /// when `false`, only suppresses new quote admission/replace (`admit`).
    #[serde(default)]
    pub entry_toxic_cancel_resting: bool,
    /// Replay-only dust tolerance in micro-shares for treating near-flat inventory as flat
    /// in the entry toxicity gate (`0` = strict equality `unhedged_up == unhedged_dn`).
    #[serde(default)]
    pub entry_toxic_flat_tol_micro: u64,
    /// Active market taker fee rate scaled by `10^6` (default `50_000` = `0.05`).
    #[serde(default = "default_fee_rate_e6")]
    pub fee_rate_e6: u64,
    /// `true` when Station 6 UP pre-Post-Only target bid was `>= best_ask_up`.
    #[serde(default)]
    pub post_only_crossed_ask_up: bool,
    /// `true` when Station 6 DOWN pre-Post-Only target bid was `>= best_ask_dn`.
    #[serde(default)]
    pub post_only_crossed_ask_dn: bool,
    /// Nanosecond latency from pricing ingress to proposal publish.
    pub total_compute_ns: u64,
}

const fn default_fee_rate_e6() -> u64 {
    FeeSchedule::btc_5m_default().fee_rate_e6
}

impl Default for QuoteProposal {
    fn default() -> Self {
        Self {
            seq: 0,
            now_ms: 0,
            expiry_ms: 0,
            tick_size_micro: MicroUsdc(10_000),
            quote: QuoteOutput::Suppressed(math_engine::SuppressionReason::WarmingUp),
            bid_up_raw: 0.0,
            bid_dn_raw: 0.0,
            price_capped_up: false,
            price_capped_dn: false,
            hedge_only_up: false,
            hedge_only_dn: false,
            best_bid_up: None,
            best_bid_dn: None,
            best_ask_up: None,
            best_ask_dn: None,
            defensive_cancel: false,
            defensive_cancel_up: false,
            defensive_cancel_dn: false,
            entry_toxic_up: false,
            entry_toxic_dn: false,
            entry_toxic_cancel_resting: false,
            entry_toxic_flat_tol_micro: 0,
            fee_rate_e6: default_fee_rate_e6(),
            post_only_crossed_ask_up: false,
            post_only_crossed_ask_dn: false,
            total_compute_ns: 0,
        }
    }
}

/// Commands dispatched from Risk thread to Execution/Paper actor.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum ExecutionCommand {
    /// Submit a new resting maker limit order.
    SubmitNew {
        /// Target outcome.
        outcome: Outcome,
        /// Limit price in micro-USDC.
        price: MicroUsdc,
        /// Order size in micro-shares.
        size: SharesMicro,
    },
    /// Cancel a resting order.
    Cancel {
        /// Target outcome.
        outcome: Outcome,
        /// Exchange or sim order identifier.
        order_id: String,
        /// Cancellation reason.
        reason: CancelReason,
    },
    /// Atomically replace old order with new quote.
    CancelAndReplace {
        /// Target outcome.
        outcome: Outcome,
        /// Old order identifier.
        old_order_id: String,
        /// New limit price.
        new_price: MicroUsdc,
        /// New limit size.
        new_size: SharesMicro,
        /// Reason for update.
        reason: CancelReason,
    },
    /// Immediate high-priority cancel across all markets and legs.
    CancelAll {
        /// Explanation for emergency cancel.
        reason: String,
    },
    /// Immediate high-priority aggressive taker flatten order.
    ExecuteFlattenFak {
        /// Target outcome leg.
        outcome: Outcome,
        /// Limit price.
        price: MicroUsdc,
        /// Size to rebalance.
        size: SharesMicro,
        /// Rationale.
        reason: String,
    },
}

/// Adversarial fault modes that can be injected for testing.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum FaultInjection {
    /// No fault injected.
    #[default]
    None,
    /// Simulates Polymarket feed going silent (> 3.5s).
    StalePoly,
    /// Simulates Binance feed going silent (> 2.0s).
    StaleBinance,
    /// Forces cost-basis utilization `u = 0.95` to trigger Tier 4 Hard Stop.
    ForceTier4,
    /// Emits `tick_size_change 0.01 -> 0.001` to trigger freeze.
    TickChange,
    /// Injects sudden Binance `+$150` jump triggering lead-lag cancel.
    BinanceJump,
}

/// Default maximum duration (`2s`) a single-flight flatten lock remains active without ACK/clear.
pub const DEFAULT_FLATTEN_IN_FLIGHT_TIMEOUT_NS: u64 = 2_000_000_000;

/// Default cooldown (`500ms`) after an unfilled profitable-cross Leg-2 FAK attempt.
pub const DEFAULT_PROFIT_CROSS_COOLDOWN_MS: u64 = 500;

/// Mode controlling when the replay-only fee-aware profitable-cross Leg-2 hedge fires.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
pub enum ProfitableCrossMode {
    /// Fires only when Station 8 would cancel a resting Leg-2 bid for `CrossesBook` or
    /// Station 6 clamped the reducing leg's pre-Post-Only target (`tgt >= opp_ask`).
    #[default]
    OnCrossesBook,
    /// Fires any time `net_edge >= min_net_edge_micro`, even if the passive bid sits below `opp_ask`.
    Always,
}

impl ProfitableCrossMode {
    /// Canonical lowercase CLI/manifest name.
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::OnCrossesBook => "on-crosses-book",
            Self::Always => "always",
        }
    }
}

/// Configuration for the replay-only fee-aware profitable-cross Leg-2 hedge.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct ProfitableCrossConfig {
    /// Trigger mode (`on-crosses-book` or `always`).
    pub mode: ProfitableCrossMode,
    /// Minimum guaranteed net edge per share in micro-USDC after Leg-1 VWAP, opp ask, and taker fee.
    pub min_net_edge_micro: u64,
    /// Cooldown in milliseconds after an unfilled profitable-cross FAK before retrying.
    pub cooldown_ms: u64,
    /// Optional maximum time-to-expiry (`tau_secs` in `1..=300`) when profitable-cross may fire.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub max_tau_secs: Option<u64>,
}

impl ProfitableCrossConfig {
    /// Validates profitable-cross configuration bounds.
    pub fn validate(&self) -> Result<(), RiskLifecycleError> {
        if self.min_net_edge_micro == 0 || self.min_net_edge_micro >= ONE_DOLLAR_MICRO {
            return Err(RiskLifecycleError::InvalidConfig(
                "min_net_edge_micro must be in (0, 1_000_000)".to_string(),
            ));
        }
        if let Some(max_tau) = self.max_tau_secs
            && (max_tau == 0 || max_tau > 300)
        {
            return Err(RiskLifecycleError::InvalidConfig(
                "max_tau_secs must be in 1..=300".to_string(),
            ));
        }
        Ok(())
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct ProfitableCrossCandidate {
    outcome: Outcome,
    price: MicroUsdc,
    size: SharesMicro,
    net_edge_micro: u64,
    avg_leg1_micro: u64,
    fee_1sh_micro: u64,
}

#[allow(clippy::too_many_arguments)]
fn evaluate_profitable_cross(
    cfg: ProfitableCrossConfig,
    phase: EpochPhase,
    tau_secs: u64,
    snapshot: &OrderRegistrySnapshot,
    min_order_micro: u64,
    fee_rate_e6: u64,
    best_ask_up: Option<MicroUsdc>,
    best_ask_dn: Option<MicroUsdc>,
    resting_bid_up: Option<MicroUsdc>,
    resting_bid_dn: Option<MicroUsdc>,
    post_only_crossed_ask_up: bool,
    post_only_crossed_ask_dn: bool,
) -> Option<ProfitableCrossCandidate> {
    if !matches!(
        phase,
        EpochPhase::ActiveQuoting | EpochPhase::PreExpiryLockout
    ) {
        return None;
    }
    if cfg.max_tau_secs.is_some_and(|max_tau| tau_secs > max_tau) {
        return None;
    }

    let (
        reducing_leg,
        unhedged_heavy,
        unhedged_cost_heavy,
        delta,
        opp_ask,
        resting_bid,
        crossed_ask,
    ) = if snapshot.unhedged_up > snapshot.unhedged_dn {
        (
            Outcome::Down,
            snapshot.unhedged_up.0,
            snapshot.unhedged_cost_up_micro.0,
            snapshot
                .unhedged_up
                .0
                .saturating_sub(snapshot.unhedged_dn.0),
            best_ask_dn,
            resting_bid_dn,
            post_only_crossed_ask_dn,
        )
    } else if snapshot.unhedged_dn > snapshot.unhedged_up {
        (
            Outcome::Up,
            snapshot.unhedged_dn.0,
            snapshot.unhedged_cost_dn_micro.0,
            snapshot
                .unhedged_dn
                .0
                .saturating_sub(snapshot.unhedged_up.0),
            best_ask_up,
            resting_bid_up,
            post_only_crossed_ask_up,
        )
    } else {
        return None;
    };

    if unhedged_heavy == 0 || delta < min_order_micro {
        return None;
    }
    let ask = opp_ask.filter(|p| p.0 > 0 && p.0 < ONE_DOLLAR_MICRO)?;

    if cfg.mode == ProfitableCrossMode::OnCrossesBook {
        let live_crosses = resting_bid.is_some_and(|p| p >= ask);
        if !live_crosses && !crossed_ask {
            return None;
        }
    }

    let num = u128::from(unhedged_cost_heavy)
        .checked_mul(u128::from(ONE_SHARE_MICRO))?
        .checked_add(u128::from(unhedged_heavy) - 1)?;
    let avg_leg1_u128 = num / u128::from(unhedged_heavy);
    let avg_leg1 = u64::try_from(avg_leg1_u128).ok()?;

    let fee_schedule = FeeSchedule::new(fee_rate_e6, true).ok()?;
    let fee_1sh = fee_schedule
        .compute_taker_fee_micro(SharesMicro::from_raw(ONE_SHARE_MICRO), ask)
        .ok()?;

    let all_in = avg_leg1.checked_add(ask.0)?.checked_add(fee_1sh.0)?;
    if all_in >= ONE_DOLLAR_MICRO {
        return None;
    }
    let net_edge = ONE_DOLLAR_MICRO - all_in;
    if net_edge < cfg.min_net_edge_micro {
        return None;
    }

    Some(ProfitableCrossCandidate {
        outcome: reducing_leg,
        price: ask,
        size: SharesMicro::from_raw(delta),
        net_edge_micro: net_edge,
        avg_leg1_micro: avg_leg1,
        fee_1sh_micro: fee_1sh.0,
    })
}

/// Per-tick values shared by every trace exit, captured before the first check runs.
struct TraceCtx {
    now_ms: u64,
    tau_secs: u64,
    breaker: BreakerStatus,
    best_bid_up: Option<MicroUsdc>,
    best_ask_up: Option<MicroUsdc>,
    best_bid_dn: Option<MicroUsdc>,
    best_ask_dn: Option<MicroUsdc>,
    started: std::time::Instant,
}

/// The parts of a trace that each exit path decides for itself.
struct TraceExit {
    phase: EpochPhase,
    tier: RiskTier,
    utilization_u_e6: u64,
    action_up: OrderAction,
    action_dn: OrderAction,
    flatten_action: FlattenAction,
    cancel_all_reason: Option<String>,
}

impl TraceExit {
    /// Exit that ends before Station 7 measures exposure, so risk values stay at 0.
    fn placeholder(phase: EpochPhase, tier: RiskTier, cancel_all_reason: Option<String>) -> Self {
        Self {
            phase,
            tier,
            utilization_u_e6: 0,
            action_up: OrderAction::Hold,
            action_dn: OrderAction::Hold,
            flatten_action: FlattenAction::None,
            cancel_all_reason,
        }
    }
}

/// Unified telemetry trace record emitted by the Risk Actor on every evaluation.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RiskActorTrace {
    /// Wall-clock timestamp in ms.
    pub now_ms: u64,
    /// Remaining time to expiry in seconds.
    pub tau_secs: u64,
    /// Active 300s epoch lifecycle phase.
    pub phase: EpochPhase,
    /// Active cost-basis risk tier.
    pub tier: RiskTier,
    /// Cost-basis utilization ratio `u` in micro-units.
    pub utilization_u_e6: u64,
    /// Circuit breaker status.
    pub breaker: BreakerStatus,
    /// Emitted order actions for UP leg.
    pub action_up: OrderAction,
    /// Emitted order actions for DOWN leg.
    pub action_dn: OrderAction,
    /// Whether emergency flatten was commanded.
    pub flatten_action: FlattenAction,
    /// Reason when `CancelAll` or a flatten hold/failure occurred.
    pub cancel_all_reason: Option<String>,
    /// Whether the single-flight flatten guard is currently armed.
    pub flatten_in_flight: bool,
    /// Orderbook best bid for UP outcome observed on this tick.
    pub best_bid_up: Option<MicroUsdc>,
    /// Orderbook best ask for UP outcome observed on this tick.
    pub best_ask_up: Option<MicroUsdc>,
    /// Orderbook best bid for DOWN outcome observed on this tick.
    pub best_bid_dn: Option<MicroUsdc>,
    /// Orderbook best ask for DOWN outcome observed on this tick.
    pub best_ask_dn: Option<MicroUsdc>,
    /// Risk thread evaluation latency in nanoseconds.
    pub risk_eval_ns: u64,
}

/// Actor communication harness coupling Pricing, Risk, and Execution.
#[derive(Clone)]
pub struct ActorPipelineHarness {
    /// Lock-free latest-wins slot for QuoteProposal (Pricing -> Risk).
    pub pricing_slot: Arc<ArcSwap<QuoteProposal>>,
    /// Lock-free latest-wins slot for OrderRegistrySnapshot (Execution -> Risk).
    pub registry_slot: Arc<ArcSwap<OrderRegistrySnapshot>>,
    /// High-priority non-blocking channel for cancels and flattens.
    pub priority_tx: mpsc::Sender<ExecutionCommand>,
    /// Routine non-blocking channel for normal quoting.
    pub routine_tx: mpsc::Sender<ExecutionCommand>,
    /// Condvar signaling Risk thread when Pricing publishes a new quote.
    pub wake_signal: Arc<(Mutex<bool>, Condvar)>,
    /// Global cancellation / shutdown flag.
    pub shutdown: Arc<AtomicBool>,
}

impl ActorPipelineHarness {
    /// Initializes lock-free shared slots and bounded Tokio channels.
    pub fn new(
        priority_cap: usize,
        routine_cap: usize,
    ) -> (
        Self,
        mpsc::Receiver<ExecutionCommand>,
        mpsc::Receiver<ExecutionCommand>,
    ) {
        let (priority_tx, priority_rx) = mpsc::channel(priority_cap);
        let (routine_tx, routine_rx) = mpsc::channel(routine_cap);

        let harness = Self {
            pricing_slot: Arc::new(ArcSwap::from_pointee(QuoteProposal::default())),
            registry_slot: Arc::new(ArcSwap::from_pointee(OrderRegistrySnapshot::default())),
            priority_tx,
            routine_tx,
            wake_signal: Arc::new((Mutex::new(false), Condvar::new())),
            shutdown: Arc::new(AtomicBool::new(false)),
        };

        (harness, priority_rx, routine_rx)
    }

    /// Publishes a new quote proposal from the Pricing thread (latest-wins).
    pub fn publish_quote(&self, proposal: QuoteProposal) {
        self.pricing_slot.store(Arc::new(proposal));
        let (lock, cvar) = &*self.wake_signal;
        if let Ok(mut ready) = lock.lock() {
            *ready = true;
            cvar.notify_one();
        }
    }

    /// Updates the order registry snapshot from the Execution actor.
    pub fn publish_registry_snapshot(&self, snapshot: OrderRegistrySnapshot) {
        self.registry_slot.store(Arc::new(snapshot));
    }
}

/// Optional zero-based logical processor assignment for the dedicated actor threads.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct CorePinning {
    /// Logical core for the Pricing actor thread (`--pin-pricing-core`).
    pub pricing_core: Option<usize>,
    /// Logical core for the Risk actor thread (`--pin-risk-core`).
    pub risk_core: Option<usize>,
}

impl CorePinning {
    /// Returns `true` when at least one actor thread is explicitly pinned.
    pub fn is_active(&self) -> bool {
        self.pricing_core.is_some() || self.risk_core.is_some()
    }

    /// Renders the human-readable pinning status for the CLI startup banner.
    pub fn summary(&self) -> String {
        let pricing = self
            .pricing_core
            .map_or_else(|| "unpinned".to_string(), |core| format!("core {core}"));
        let risk = self
            .risk_core
            .map_or_else(|| "unpinned".to_string(), |core| format!("core {core}"));
        format!("Pricing {pricing}, Risk {risk}")
    }
}

/// Pins the calling OS thread to a zero-based logical core (`--pin-*-core`).
///
/// Returns `Err(ThreadPinning)` when the core index is outside the host's logical
/// processor set or the OS rejects the affinity mask, so a bad flag never silently
/// degrades into unpinned scheduling.
pub fn pin_thread_to_core(core: usize) -> Result<(), RiskLifecycleError> {
    let cores = core_affinity::get_core_ids().ok_or_else(|| {
        RiskLifecycleError::ThreadPinning("logical core enumeration unavailable".to_string())
    })?;
    let id = *cores.get(core).ok_or_else(|| {
        RiskLifecycleError::ThreadPinning(format!(
            "logical core {core} out of range ({} available)",
            cores.len()
        ))
    })?;
    if core_affinity::set_for_current(id) {
        Ok(())
    } else {
        Err(RiskLifecycleError::ThreadPinning(format!(
            "OS rejected affinity mask for logical core {core}"
        )))
    }
}

/// Named handle for one supervised actor OS thread.
struct SupervisedActor {
    name: &'static str,
    handle: JoinHandle<()>,
}

/// Watches the dedicated Pricing and Risk actor threads for unexpected exits.
///
/// A healthy actor thread only returns after `shutdown_flag()` is raised. A panic
/// or premature return is a fatal topology fault: the supervisor fires an
/// emergency `CancelAll` on the priority lane and reports the fault so the caller
/// can exit non-zero instead of leaving orphan resting quotes.
pub struct ActorSupervisor {
    harness: ActorPipelineHarness,
    shutdown: Arc<AtomicBool>,
    threads: Vec<SupervisedActor>,
    pin_fault: Arc<Mutex<Option<String>>>,
}

impl ActorSupervisor {
    /// Creates a supervisor bound to the shared actor harness and shutdown flag.
    pub fn new(harness: ActorPipelineHarness) -> Self {
        let shutdown = Arc::clone(&harness.shutdown);
        Self {
            harness,
            shutdown,
            threads: Vec::new(),
            pin_fault: Arc::new(Mutex::new(None)),
        }
    }

    /// Shared shutdown flag; set it to request a clean actor exit.
    pub fn shutdown_flag(&self) -> Arc<AtomicBool> {
        Arc::clone(&self.shutdown)
    }

    /// Spawns a dedicated OS thread for one actor, pinning it to `core` when provided.
    pub fn spawn<F>(
        &mut self,
        name: &'static str,
        core: Option<usize>,
        body: F,
    ) -> Result<(), RiskLifecycleError>
    where
        F: FnOnce() + Send + 'static,
    {
        let pin_fault = Arc::clone(&self.pin_fault);
        let handle = std::thread::Builder::new()
            .name(format!("poly-as-{name}"))
            .spawn(move || {
                let pinned = match core {
                    Some(core) => match pin_thread_to_core(core) {
                        Ok(()) => true,
                        Err(err) => {
                            if let Ok(mut slot) = pin_fault.lock() {
                                *slot = Some(err.to_string());
                            }
                            false
                        }
                    },
                    None => true,
                };
                if pinned {
                    body();
                }
            })
            .map_err(|err| {
                RiskLifecycleError::ThreadPinning(format!("cannot spawn {name} thread: {err}"))
            })?;
        self.threads.push(SupervisedActor { name, handle });
        Ok(())
    }

    /// Joins every actor thread, firing an emergency `CancelAll` if one exit was unexpected.
    pub fn join(mut self) -> Result<(), RiskLifecycleError> {
        let mut fault: Option<(String, String)> = None;
        let threads = std::mem::take(&mut self.threads);
        for actor in threads {
            let outcome = actor.handle.join();
            if fault.is_some() {
                continue;
            }
            match outcome {
                Ok(()) if self.shutdown.load(Ordering::Acquire) => {}
                Ok(()) => {
                    fault = Some((
                        actor.name.to_string(),
                        "actor thread exited before shutdown was requested".to_string(),
                    ));
                }
                Err(payload) => {
                    fault = Some((actor.name.to_string(), panic_message(payload.as_ref())));
                }
            }
        }
        if fault.is_none()
            && let Ok(slot) = self.pin_fault.lock()
            && let Some(reason) = slot.clone()
        {
            fault = Some(("pinning".to_string(), reason));
        }
        match fault {
            None => Ok(()),
            Some((actor, reason)) => {
                self.fire_emergency_cancel(format!("Actor thread '{actor}' faulted: {reason}"));
                Err(RiskLifecycleError::ActorThreadFault { actor, reason })
            }
        }
    }

    /// Sends `CancelAll` on the priority lane, guaranteeing delivery off the async runtime.
    fn fire_emergency_cancel(&self, reason: String) {
        let tx = self.harness.priority_tx.clone();
        if tx
            .try_send(ExecutionCommand::CancelAll {
                reason: reason.clone(),
            })
            .is_ok()
        {
            return;
        }
        let spawned = std::thread::Builder::new()
            .name("poly-as-emergency-cancel".to_string())
            .spawn(move || {
                let _ = tx.blocking_send(ExecutionCommand::CancelAll { reason });
            });
        if let Ok(handle) = spawned {
            let _ = handle.join();
        }
    }
}

/// Extracts a printable message from a caught panic payload.
fn panic_message(payload: &(dyn std::any::Any + Send)) -> String {
    if let Some(msg) = payload.downcast_ref::<&str>() {
        (*msg).to_string()
    } else if let Some(msg) = payload.downcast_ref::<String>() {
        msg.clone()
    } else {
        "panicked with a non-string payload".to_string()
    }
}

/// Controls whether `RiskActor` enforces real feed heartbeats or synthetic fallback ticks.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
pub enum FeedHealthMode {
    /// Enforces real arrival timestamps and `FeedHealthEvent` transitions (`--source live` and live-JSONL `--source replay`).
    #[default]
    Organic,
    /// Stamps synthetic heartbeats each tick when running without real feed actors (`sim-epoch`).
    SyntheticFallback,
}

/// Dedicated Risk Actor managing Stations 7, 8, Lifecycle, and Breakers.
pub struct RiskActor {
    harness: ActorPipelineHarness,
    risk_engine: DollarNotionalRiskEngine,
    hysteresis: HysteresisGate,
    lifecycle: EpochLifecycleController,
    breakers: CircuitBreakers,
    fault: FaultInjection,
    feed_health_mode: FeedHealthMode,
    flatten_in_flight: bool,
    flatten_in_flight_since_ns: Option<u64>,
    flatten_in_flight_timeout_ns: u64,
    profit_cross_cfg: Option<ProfitableCrossConfig>,
    profit_cross_in_flight: bool,
    profit_cross_cooldown_until_ms: Option<u64>,
    last_expiry_ms: Option<u64>,
    last_processed_seq: u64,
}

impl RiskActor {
    /// Constructs a new Risk Actor with component configurations (organic feed tracking enabled by default).
    pub fn new(
        harness: ActorPipelineHarness,
        risk_engine: DollarNotionalRiskEngine,
        hysteresis: HysteresisGate,
        lifecycle: EpochLifecycleController,
        breakers: CircuitBreakers,
        fault: FaultInjection,
    ) -> Self {
        Self {
            harness,
            risk_engine,
            hysteresis,
            lifecycle,
            breakers,
            fault,
            feed_health_mode: FeedHealthMode::Organic,
            flatten_in_flight: false,
            flatten_in_flight_since_ns: None,
            flatten_in_flight_timeout_ns: DEFAULT_FLATTEN_IN_FLIGHT_TIMEOUT_NS,
            profit_cross_cfg: None,
            profit_cross_in_flight: false,
            profit_cross_cooldown_until_ms: None,
            last_expiry_ms: None,
            last_processed_seq: 0,
        }
    }

    /// Configures whether feed liveness uses organic timestamps or synthetic fallback heartbeats.
    #[must_use]
    pub const fn with_feed_health_mode(mut self, mode: FeedHealthMode) -> Self {
        self.feed_health_mode = mode;
        self
    }

    /// Configures the replay-only fee-aware profitable-cross Leg-2 hedge.
    pub fn with_profitable_cross_config(
        mut self,
        cfg: Option<ProfitableCrossConfig>,
    ) -> Result<Self, RiskLifecycleError> {
        if let Some(c) = cfg {
            c.validate()?;
        }
        self.profit_cross_cfg = cfg;
        Ok(self)
    }

    /// Arms the post-unfilled cooldown after a profitable-cross FAK fails to fill.
    pub fn on_profit_cross_unfilled(&mut self, now_ms: u64) {
        self.profit_cross_cooldown_until_ms = self
            .profit_cross_cfg
            .map(|c| now_ms.saturating_add(c.cooldown_ms));
    }

    /// Runs a single step of the Risk Actor evaluation loop.
    pub fn step(
        &mut self,
        now_ns: u64,
        clock_offset_ms: i64,
    ) -> Result<Option<RiskActorTrace>, RiskLifecycleError> {
        let start_time = std::time::Instant::now();
        let proposal = self.harness.pricing_slot.load();
        let mut snapshot = **self.harness.registry_slot.load();

        // 1. Apply simulated fault injections if active:
        match self.fault {
            FaultInjection::StalePoly => {
                // Do not update Polymarket heartbeat; let staleness accumulate.
            }
            FaultInjection::StaleBinance => {
                // Do not update Binance heartbeat.
            }
            FaultInjection::ForceTier4 => {
                // Force cost-basis to 95% of V_max.
                snapshot.unhedged_up = SharesMicro::from_raw(100 * core_types::ONE_SHARE_MICRO);
                snapshot.unhedged_cost_up_micro = MicroUsdc(47_500_000); // 0.95 * $50
            }
            FaultInjection::TickChange => {
                self.breakers.on_tick_size_change(MicroUsdc(1_000));
            }
            FaultInjection::BinanceJump => {
                // Covered via defensive_cancel flag in proposal.
            }
            FaultInjection::None if self.feed_health_mode == FeedHealthMode::SyntheticFallback => {
                self.breakers.record_poly_heartbeat(now_ns);
                self.breakers.record_binance_heartbeat(now_ns);
            }
            FaultInjection::None => {}
        }

        let now_ms = proposal.now_ms;
        let expiry_ms = proposal.expiry_ms;
        let tau_secs = expiry_ms.saturating_sub(now_ms) / 1000;

        // 2. Evaluate Circuit Breakers:
        let breaker_status = self.breakers.check_status(now_ns, clock_offset_ms);
        let ctx = TraceCtx {
            now_ms,
            tau_secs,
            breaker: breaker_status,
            best_bid_up: proposal.best_bid_up,
            best_ask_up: proposal.best_ask_up,
            best_bid_dn: proposal.best_bid_dn,
            best_ask_dn: proposal.best_ask_dn,
            started: start_time,
        };
        if let BreakerStatus::Tripped { reason } = breaker_status {
            let cancel_reason = format!("Circuit breaker tripped: {reason:?}");
            let _ = self
                .harness
                .priority_tx
                .try_send(ExecutionCommand::CancelAll {
                    reason: cancel_reason.clone(),
                });
            return Ok(Some(self.build_trace(
                &ctx,
                TraceExit::placeholder(
                    EpochPhase::ActiveQuoting,
                    RiskTier::Tier4HardStop,
                    Some(cancel_reason),
                ),
            )));
        }

        // Clear stale or completed single-flight flatten guards before evaluating lifecycle/risk.
        if self.last_expiry_ms.is_some_and(|prev| prev != expiry_ms) {
            self.clear_flatten_in_flight();
            self.profit_cross_cooldown_until_ms = None;
            self.lifecycle.reset_for_new_epoch();
        } else if now_ms >= expiry_ms {
            self.clear_flatten_in_flight();
        }
        self.last_expiry_ms = Some(expiry_ms);

        let flatten_timed_out = self.flatten_in_flight
            && self.flatten_in_flight_since_ns.is_some_and(|since| {
                now_ns.saturating_sub(since) >= self.flatten_in_flight_timeout_ns
            });
        if snapshot.unhedged_up == snapshot.unhedged_dn || flatten_timed_out {
            self.clear_flatten_in_flight();
        }

        // 3. Evaluate 300s Epoch Lifecycle:
        let lifecycle_input = LifecycleInput {
            now_ms,
            expiry_ms,
            best_ask_up: proposal.best_ask_up,
            best_ask_dn: proposal.best_ask_dn,
            best_bid_up: proposal.best_bid_up,
            best_bid_dn: proposal.best_bid_dn,
            flatten_in_flight: self.flatten_in_flight,
        };

        let lifecycle_action = self.lifecycle.evaluate(&lifecycle_input, &snapshot);
        let phase = match &lifecycle_action {
            LifecycleAction::ContinueQuoting { phase, .. } => *phase,
            LifecycleAction::CancelAllResting { phase, .. } => *phase,
            LifecycleAction::ExecuteFlattenFak { .. } => EpochPhase::MandatoryFlatten,
            LifecycleAction::ResidualDustUnflattenable { phase, .. } => *phase,
            LifecycleAction::EpochRollover { .. } => EpochPhase::TerminalLockout,
        };

        // Handle lifecycle emergency actions:
        match lifecycle_action {
            LifecycleAction::CancelAllResting { reason, .. } => {
                if phase == EpochPhase::TerminalLockout {
                    self.clear_flatten_in_flight();
                }
                let _ = self
                    .harness
                    .priority_tx
                    .try_send(ExecutionCommand::CancelAll {
                        reason: reason.clone(),
                    });
                Ok(Some(self.build_trace(
                    &ctx,
                    TraceExit::placeholder(phase, RiskTier::Tier1Normal, Some(reason)),
                )))
            }
            LifecycleAction::ExecuteFlattenFak {
                outcome,
                price,
                size,
                reason,
            } => {
                let (flatten_action, cancel_all_reason) =
                    match self
                        .harness
                        .priority_tx
                        .try_send(ExecutionCommand::ExecuteFlattenFak {
                            outcome,
                            price,
                            size,
                            reason: reason.clone(),
                        }) {
                        Ok(()) => {
                            self.flatten_in_flight = true;
                            self.flatten_in_flight_since_ns = Some(now_ns);
                            (
                                FlattenAction::FlattenFak {
                                    outcome,
                                    price,
                                    size,
                                },
                                None,
                            )
                        }
                        Err(TrySendError::Full(_)) => {
                            self.clear_flatten_in_flight();
                            (
                                FlattenAction::None,
                                Some(format!(
                                    "Flatten try_send failed (priority channel full): {reason}"
                                )),
                            )
                        }
                        Err(TrySendError::Closed(_)) => {
                            self.clear_flatten_in_flight();
                            (
                                FlattenAction::None,
                                Some(format!(
                                    "Flatten try_send failed (priority channel closed): {reason}"
                                )),
                            )
                        }
                    };
                Ok(Some(self.build_trace(
                    &ctx,
                    TraceExit {
                        flatten_action,
                        cancel_all_reason,
                        ..TraceExit::placeholder(phase, RiskTier::Tier4HardStop, None)
                    },
                )))
            }
            LifecycleAction::ResidualDustUnflattenable {
                unhedged_shares,
                min_order_size,
                ..
            } => {
                let reason = "Residual dust below min order size".to_string();
                let _ = self
                    .harness
                    .priority_tx
                    .try_send(ExecutionCommand::CancelAll {
                        reason: reason.clone(),
                    });
                Ok(Some(self.build_trace(
                    &ctx,
                    TraceExit {
                        flatten_action: FlattenAction::ResidualDust {
                            unhedged_shares,
                            min_order_size,
                        },
                        ..TraceExit::placeholder(phase, RiskTier::Tier4HardStop, Some(reason))
                    },
                )))
            }
            LifecycleAction::EpochRollover {
                expired_expiry_ms,
                paired_shares_to_settle,
            } => {
                self.clear_flatten_in_flight();
                let reason = format!(
                    "Epoch rollover for expiry {expired_expiry_ms} with {paired_shares_to_settle:?} paired"
                );
                let _ = self
                    .harness
                    .priority_tx
                    .try_send(ExecutionCommand::CancelAll {
                        reason: reason.clone(),
                    });
                Ok(Some(self.build_trace(
                    &ctx,
                    TraceExit::placeholder(phase, RiskTier::Tier1Normal, Some(reason)),
                )))
            }
            LifecycleAction::ContinueQuoting {
                prohibit_accumulation,
                block_new_entries,
                ..
            } => {
                // 4. Station 7 Dollar-Notional Risk Engine:
                let (target_bid_up, target_bid_dn) = match proposal.quote {
                    QuoteOutput::Active { bid_up, bid_dn, .. } => (bid_up, bid_dn),
                    QuoteOutput::Suppressed(_) => (None, None),
                };

                let risk_input = RiskEvaluationInput {
                    bid_up: target_bid_up,
                    bid_dn: target_bid_dn,
                    best_bid_up: proposal.best_bid_up,
                    best_bid_dn: proposal.best_bid_dn,
                    best_ask_up: proposal.best_ask_up,
                    best_ask_dn: proposal.best_ask_dn,
                    flatten_in_flight: self.flatten_in_flight,
                };

                let eval_snapshot = self.snapshot_without_own_slots(&snapshot);
                let risk_decision = self.risk_engine.evaluate(&eval_snapshot, &risk_input)?;

                let (mut trace_flatten, mut cancel_all_reason) =
                    self.send_risk_flatten(risk_decision.flatten, now_ns);

                if let Some(px_cfg) = self.profit_cross_cfg
                    && risk_decision.tier != RiskTier::Tier4HardStop
                    && trace_flatten == FlattenAction::None
                    && !self.flatten_in_flight
                    && !self
                        .profit_cross_cooldown_until_ms
                        .is_some_and(|until| now_ms < until)
                {
                    let min_order_micro = self
                        .risk_engine
                        .config()
                        .min_order_size_shares
                        .saturating_mul(ONE_SHARE_MICRO);
                    let resting_bid_up = match self.hysteresis.state(Outcome::Up) {
                        OrderSlotState::Live { price, .. } => Some(*price),
                        _ => None,
                    };
                    let resting_bid_dn = match self.hysteresis.state(Outcome::Down) {
                        OrderSlotState::Live { price, .. } => Some(*price),
                        _ => None,
                    };
                    if let Some(cand) = evaluate_profitable_cross(
                        px_cfg,
                        phase,
                        tau_secs,
                        &snapshot,
                        min_order_micro,
                        proposal.fee_rate_e6,
                        proposal.best_ask_up,
                        proposal.best_ask_dn,
                        resting_bid_up,
                        resting_bid_dn,
                        proposal.post_only_crossed_ask_up,
                        proposal.post_only_crossed_ask_dn,
                    ) {
                        let reason = format!(
                            "ProfitableCrossHedge(mode={},edge={},avg1={},ask={},fee={},tau={})",
                            px_cfg.mode.as_str(),
                            cand.net_edge_micro,
                            cand.avg_leg1_micro,
                            cand.price.0,
                            cand.fee_1sh_micro,
                            tau_secs,
                        );
                        match self.harness.priority_tx.try_send(
                            ExecutionCommand::ExecuteFlattenFak {
                                outcome: cand.outcome,
                                price: cand.price,
                                size: cand.size,
                                reason: reason.clone(),
                            },
                        ) {
                            Ok(()) => {
                                self.flatten_in_flight = true;
                                self.flatten_in_flight_since_ns = Some(now_ns);
                                self.profit_cross_in_flight = true;
                                trace_flatten = FlattenAction::FlattenFak {
                                    outcome: cand.outcome,
                                    price: cand.price,
                                    size: cand.size,
                                };
                            }
                            Err(TrySendError::Full(_)) => {
                                self.clear_flatten_in_flight();
                                cancel_all_reason = Some(format!(
                                    "Flatten try_send failed (priority channel full): {reason}"
                                ));
                            }
                            Err(TrySendError::Closed(_)) => {
                                self.clear_flatten_in_flight();
                                cancel_all_reason = Some(format!(
                                    "Flatten try_send failed (priority channel closed): {reason}"
                                ));
                            }
                        }
                    }
                }

                if self.profit_cross_in_flight {
                    self.last_processed_seq = proposal.seq;
                    return Ok(Some(self.build_trace(
                        &ctx,
                        TraceExit {
                            phase,
                            tier: risk_decision.tier,
                            utilization_u_e6: risk_decision.utilization_u_e6,
                            action_up: OrderAction::Hold,
                            action_dn: OrderAction::Hold,
                            flatten_action: trace_flatten,
                            cancel_all_reason,
                        },
                    )));
                }

                let is_flat = if proposal.entry_toxic_flat_tol_micro == 0 {
                    snapshot.unhedged_up == snapshot.unhedged_dn
                } else {
                    snapshot.unhedged_up.0.abs_diff(snapshot.unhedged_dn.0)
                        < proposal.entry_toxic_flat_tol_micro
                };
                let (mut auth_size_up, mut auth_size_dn) = self.apply_size_overlay(
                    &snapshot,
                    &risk_decision,
                    prohibit_accumulation,
                    block_new_entries,
                    proposal.hedge_only_up,
                    proposal.hedge_only_dn,
                );
                let (block_entry_up, block_entry_dn) = if is_flat {
                    if proposal.entry_toxic_cancel_resting {
                        if proposal.entry_toxic_up {
                            auth_size_up = None;
                        }
                        if proposal.entry_toxic_dn {
                            auth_size_dn = None;
                        }
                        (false, false)
                    } else {
                        (proposal.entry_toxic_up, proposal.entry_toxic_dn)
                    }
                } else {
                    (false, false)
                };

                let (cancel_up, cancel_dn) =
                    if proposal.defensive_cancel_up || proposal.defensive_cancel_dn {
                        (proposal.defensive_cancel_up, proposal.defensive_cancel_dn)
                    } else {
                        (proposal.defensive_cancel, proposal.defensive_cancel)
                    };

                // 5. Station 8 Continuous Hysteresis Gate for UP leg:
                let quote_up = match (target_bid_up, auth_size_up) {
                    (Some(p), Some(s)) => Some(SizedQuote {
                        price: p,
                        size: s,
                        price_raw_usd: proposal.bid_up_raw,
                        price_capped: proposal.price_capped_up,
                    }),
                    _ => None,
                };

                let hyst_input_up = HysteresisInput {
                    outcome: Outcome::Up,
                    proposed_quote: quote_up,
                    tick_size_micro: proposal.tick_size_micro,
                    best_ask: proposal.best_ask_up,
                    defensive_cancel: cancel_up,
                    block_new_entry: block_entry_up,
                    now_ns,
                    next_seq: proposal.seq.saturating_mul(2),
                };
                let action_up = self.hysteresis.evaluate_leg(&hyst_input_up);
                self.dispatch_action(&action_up);

                // 6. Station 8 Continuous Hysteresis Gate for DOWN leg:
                let quote_dn = match (target_bid_dn, auth_size_dn) {
                    (Some(p), Some(s)) => Some(SizedQuote {
                        price: p,
                        size: s,
                        price_raw_usd: proposal.bid_dn_raw,
                        price_capped: proposal.price_capped_dn,
                    }),
                    _ => None,
                };

                let hyst_input_dn = HysteresisInput {
                    outcome: Outcome::Down,
                    proposed_quote: quote_dn,
                    tick_size_micro: proposal.tick_size_micro,
                    best_ask: proposal.best_ask_dn,
                    defensive_cancel: cancel_dn,
                    block_new_entry: block_entry_dn,
                    now_ns,
                    next_seq: proposal.seq.saturating_mul(2).saturating_add(1),
                };
                let action_dn = self.hysteresis.evaluate_leg(&hyst_input_dn);
                self.dispatch_action(&action_dn);

                self.last_processed_seq = proposal.seq;

                Ok(Some(self.build_trace(
                    &ctx,
                    TraceExit {
                        phase,
                        tier: risk_decision.tier,
                        utilization_u_e6: risk_decision.utilization_u_e6,
                        action_up,
                        action_dn,
                        flatten_action: trace_flatten,
                        cancel_all_reason,
                    },
                )))
            }
        }
    }

    /// Dispatches an order action over the appropriate Tokio channel (priority vs routine).
    fn dispatch_action(&self, action: &OrderAction) {
        match action {
            OrderAction::Hold => {}
            OrderAction::SubmitNew {
                outcome,
                price,
                size,
            } => {
                let _ = self
                    .harness
                    .routine_tx
                    .try_send(ExecutionCommand::SubmitNew {
                        outcome: *outcome,
                        price: *price,
                        size: *size,
                    });
            }
            OrderAction::Cancel {
                outcome,
                order_id,
                reason,
            } => {
                // Defensive cancels or cross-book cancels go over the priority channel!
                if matches!(
                    reason,
                    CancelReason::DefensiveCancel
                        | CancelReason::CrossesBook
                        | CancelReason::CircuitBreaker
                ) {
                    let _ = self.harness.priority_tx.try_send(ExecutionCommand::Cancel {
                        outcome: *outcome,
                        order_id: order_id.clone(),
                        reason: *reason,
                    });
                } else {
                    let _ = self.harness.routine_tx.try_send(ExecutionCommand::Cancel {
                        outcome: *outcome,
                        order_id: order_id.clone(),
                        reason: *reason,
                    });
                }
            }
            OrderAction::CancelAndReplace {
                outcome,
                old_order_id,
                new_price,
                new_size,
                reason,
            } => {
                let _ = self
                    .harness
                    .routine_tx
                    .try_send(ExecutionCommand::CancelAndReplace {
                        outcome: *outcome,
                        old_order_id: old_order_id.clone(),
                        new_price: *new_price,
                        new_size: *new_size,
                        reason: *reason,
                    });
            }
        }
    }

    /// Accessor for hysteresis gate.
    pub fn hysteresis_mut(&mut self) -> &mut HysteresisGate {
        &mut self.hysteresis
    }

    /// Updates Station 7 risk limits (for example, after epoch-end Kelly compounding).
    pub fn update_risk_config(&mut self, config: RiskConfig) -> Result<(), RiskLifecycleError> {
        self.risk_engine.update_config(config)
    }

    /// Returns whether the single-flight emergency flatten guard is currently armed.
    #[must_use]
    pub fn flatten_in_flight(&self) -> bool {
        self.flatten_in_flight
    }

    /// Overrides the single-flight flatten timeout in nanoseconds (for bounded recovery).
    pub fn set_flatten_in_flight_timeout_ns(&mut self, timeout_ns: u64) {
        self.flatten_in_flight_timeout_ns = timeout_ns;
    }

    /// Clears the single-flight emergency flatten guard after execution completes or is canceled.
    pub fn clear_flatten_in_flight(&mut self) {
        self.flatten_in_flight = false;
        self.flatten_in_flight_since_ns = None;
        self.profit_cross_in_flight = false;
    }

    /// Builds the one trace record for this tick from the shared context and the exit's outcome.
    fn build_trace(&self, ctx: &TraceCtx, exit: TraceExit) -> RiskActorTrace {
        RiskActorTrace {
            now_ms: ctx.now_ms,
            tau_secs: ctx.tau_secs,
            phase: exit.phase,
            tier: exit.tier,
            utilization_u_e6: exit.utilization_u_e6,
            breaker: ctx.breaker,
            action_up: exit.action_up,
            action_dn: exit.action_dn,
            flatten_action: exit.flatten_action,
            cancel_all_reason: exit.cancel_all_reason,
            flatten_in_flight: self.flatten_in_flight,
            best_bid_up: ctx.best_bid_up,
            best_ask_up: ctx.best_ask_up,
            best_bid_dn: ctx.best_bid_dn,
            best_ask_dn: ctx.best_ask_dn,
            risk_eval_ns: ctx.started.elapsed().as_nanos() as u64,
        }
    }

    /// Removes this actor's own live resting orders from a snapshot so a single-slot
    /// replacement cannot count itself as external exposure or as committed cash.
    fn snapshot_without_own_slots(
        &self,
        snapshot: &OrderRegistrySnapshot,
    ) -> OrderRegistrySnapshot {
        let mut eval_snapshot = *snapshot;
        for outcome in [Outcome::Up, Outcome::Down] {
            if let OrderSlotState::Live {
                price,
                remaining_size,
                ..
            } = self.hysteresis.state(outcome)
            {
                let slot_notional = ((remaining_size.0 as u128 * price.0 as u128)
                    / core_types::MICRO_SCALE as u128) as u64;
                match outcome {
                    Outcome::Up => {
                        eval_snapshot.open_bid_shares_up = eval_snapshot
                            .open_bid_shares_up
                            .saturating_sub(*remaining_size);
                        eval_snapshot.open_bid_notional_up = eval_snapshot
                            .open_bid_notional_up
                            .saturating_sub(MicroUsdc(slot_notional));
                    }
                    Outcome::Down => {
                        eval_snapshot.open_bid_shares_dn = eval_snapshot
                            .open_bid_shares_dn
                            .saturating_sub(*remaining_size);
                        eval_snapshot.open_bid_notional_dn = eval_snapshot
                            .open_bid_notional_dn
                            .saturating_sub(MicroUsdc(slot_notional));
                    }
                }
                eval_snapshot.available_usdc_micro = MicroUsdc(
                    eval_snapshot
                        .available_usdc_micro
                        .0
                        .saturating_add(slot_notional),
                );
            }
        }
        eval_snapshot
    }

    /// Sends a Station 7 Tier-4 flatten on the priority lane and reports how the trace
    /// should describe it: the flatten action plus any channel-failure reason.
    fn send_risk_flatten(
        &mut self,
        flatten: FlattenAction,
        now_ns: u64,
    ) -> (FlattenAction, Option<String>) {
        let FlattenAction::FlattenFak {
            outcome,
            price,
            size,
        } = flatten
        else {
            return (flatten, None);
        };
        let reason = "Station 7 Tier 4 Hard Stop flatten".to_string();
        match self
            .harness
            .priority_tx
            .try_send(ExecutionCommand::ExecuteFlattenFak {
                outcome,
                price,
                size,
                reason: reason.clone(),
            }) {
            Ok(()) => {
                self.flatten_in_flight = true;
                self.flatten_in_flight_since_ns = Some(now_ns);
                (flatten, None)
            }
            Err(TrySendError::Full(_)) => {
                self.clear_flatten_in_flight();
                (
                    FlattenAction::None,
                    Some(format!(
                        "Flatten try_send failed (priority channel full): {reason}"
                    )),
                )
            }
            Err(TrySendError::Closed(_)) => {
                self.clear_flatten_in_flight();
                (
                    FlattenAction::None,
                    Some(format!(
                        "Flatten try_send failed (priority channel closed): {reason}"
                    )),
                )
            }
        }
    }

    /// Applies the phase overlay (no accumulation near expiry, entry-time guard) and the
    /// hedge-only caps to Station 7's authorized sizes.
    fn apply_size_overlay(
        &self,
        snapshot: &OrderRegistrySnapshot,
        decision: &RiskDecision,
        prohibit_accumulation: bool,
        block_new_entries: bool,
        hedge_only_up: bool,
        hedge_only_dn: bool,
    ) -> (Option<SharesMicro>, Option<SharesMicro>) {
        let min_order_micro = self
            .risk_engine
            .config()
            .min_order_size_shares
            .saturating_mul(core_types::ONE_SHARE_MICRO);
        let (mut size_up, mut size_dn) = if prohibit_accumulation {
            if snapshot.unhedged_up > snapshot.unhedged_dn {
                (
                    None,
                    cap_size_to_offset(
                        decision.size_dn,
                        snapshot.unhedged_up,
                        snapshot.unhedged_dn,
                        min_order_micro,
                    ),
                )
            } else if snapshot.unhedged_dn > snapshot.unhedged_up {
                (
                    cap_size_to_offset(
                        decision.size_up,
                        snapshot.unhedged_dn,
                        snapshot.unhedged_up,
                        min_order_micro,
                    ),
                    None,
                )
            } else {
                (None, None)
            }
        } else if block_new_entries {
            // Entry-time guard: suppress fresh Leg-1 accumulation while allowing existing
            // inventory (including dust < 5 sh) to hedge or reduce.
            if snapshot.unhedged_up > snapshot.unhedged_dn {
                (None, decision.size_dn)
            } else if snapshot.unhedged_dn > snapshot.unhedged_up {
                (decision.size_up, None)
            } else {
                (None, None)
            }
        } else {
            (decision.size_up, decision.size_dn)
        };

        // Extreme-probability hedge exemption: cap reducing leg strictly to offsetting delta.
        if hedge_only_up {
            size_up = cap_size_to_offset(
                size_up,
                snapshot.unhedged_dn,
                snapshot.unhedged_up,
                min_order_micro,
            );
        }
        if hedge_only_dn {
            size_dn = cap_size_to_offset(
                size_dn,
                snapshot.unhedged_up,
                snapshot.unhedged_dn,
                min_order_micro,
            );
        }

        (size_up, size_dn)
    }

    /// Records receipt of a Polymarket feed message for the staleness breaker.
    pub fn record_poly_heartbeat(&mut self, now_ns: u64) {
        self.breakers.record_poly_heartbeat(now_ns);
    }

    /// Records receipt of a Binance feed message for the staleness breaker.
    pub fn record_binance_heartbeat(&mut self, now_ns: u64) {
        self.breakers.record_binance_heartbeat(now_ns);
    }

    /// Records an explicit WebSocket disconnection for `feed`.
    pub fn on_feed_disconnected(&mut self, feed: TrackedFeed, now_ns: u64) {
        self.breakers.on_feed_disconnected(feed, now_ns);
    }

    /// Records a REST resync transition for `feed`.
    pub fn on_feed_resyncing(&mut self, feed: TrackedFeed, now_ns: u64) {
        self.breakers.on_feed_resyncing(feed, now_ns);
    }

    /// Records an explicit `StaleTimeout` event for `feed`.
    pub fn on_feed_stale_timeout(&mut self, feed: TrackedFeed, now_ns: u64) {
        self.breakers.on_feed_stale_timeout(feed, now_ns);
    }

    /// Records a `Ready` recovery event for `feed`.
    pub fn on_feed_ready(&mut self, feed: TrackedFeed, now_ns: u64) {
        self.breakers.on_feed_ready(feed, now_ns);
    }

    /// Returns a point-in-time organic liveness snapshot at `now_ns`.
    #[must_use]
    pub fn feed_health_snapshot(&self, now_ns: u64) -> FeedHealthSnapshot {
        self.breakers.health_snapshot(now_ns)
    }

    /// Returns the active breaker threshold configuration.
    #[must_use]
    pub const fn breaker_config(&self) -> BreakerConfig {
        self.breakers.config()
    }

    /// Signals a dynamic tick-size change to the circuit breakers.
    pub fn on_tick_size_change(&mut self, new_tick: MicroUsdc) {
        self.breakers.on_tick_size_change(new_tick);
    }

    /// Acknowledges that the pricing pipeline has recomputed using the updated tick size.
    pub fn acknowledge_tick_size_sync(&mut self) {
        self.breakers.acknowledge_tick_size_sync();
    }

    /// Resets lifecycle, hysteresis order slots, flatten guard, and circuit breakers for a new 300s epoch.
    pub fn reset_for_new_epoch(&mut self, new_tick_size: MicroUsdc, now_ns: u64) {
        self.lifecycle.reset_for_new_epoch();
        self.hysteresis.set_state(Outcome::Up, OrderSlotState::Idle);
        self.hysteresis
            .set_state(Outcome::Down, OrderSlotState::Idle);
        self.clear_flatten_in_flight();
        self.profit_cross_cooldown_until_ms = None;
        self.last_expiry_ms = None;
        self.breakers = self.breakers.next_epoch(new_tick_size, now_ns);
    }
}

/// Caps a reducing order size strictly to the offsetting share delta, filtering out sub-min dust.
fn cap_size_to_offset(
    size: Option<SharesMicro>,
    held_opp: SharesMicro,
    held_leg: SharesMicro,
    min_order_micro: u64,
) -> Option<SharesMicro> {
    let offset = held_opp.as_u64().saturating_sub(held_leg.as_u64());
    size.map(|s| s.min(SharesMicro::from_raw(offset)))
        .filter(|s| s.as_u64() >= min_order_micro)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::breakers::BreakerConfig;
    use crate::breakers::BreakerReason;
    use crate::lifecycle::LifecycleConfig;
    use crate::station7_risk::RiskConfig;
    use crate::station8_hysteresis::HysteresisConfig;

    #[test]
    fn test_adversarial_slow_execution_backpressure() {
        // Slow Execution Backpressure Test:
        // Block Execution consumer for 500ms while Pricing emits 500 quotes
        // -> Risk & Pricing NEVER block/deadlock; when Execution resumes,
        // it immediately sees the latest quote (zero 500-item stale backlog!).
        let (harness, _priority_rx, mut routine_rx) = ActorPipelineHarness::new(16, 16);

        let risk_cfg = RiskConfig::default();
        let engine = DollarNotionalRiskEngine::new(risk_cfg).unwrap();
        let hyst_cfg = HysteresisConfig::default();
        let hysteresis = HysteresisGate::new(hyst_cfg).unwrap();
        let life_cfg = LifecycleConfig::default();
        let lifecycle = EpochLifecycleController::new(life_cfg).unwrap();
        let breaker_cfg = BreakerConfig::default();
        let breakers = CircuitBreakers::new(breaker_cfg, MicroUsdc(10_000), 0);

        let mut risk_actor = RiskActor::new(
            harness.clone(),
            engine,
            hysteresis,
            lifecycle,
            breakers,
            FaultInjection::None,
        );

        // 1. Pricing emits 500 quotes rapidly:
        for i in 1..=500 {
            let proposal = QuoteProposal {
                seq: i,
                now_ms: 100_000 + i,
                expiry_ms: 300_000,
                tick_size_micro: MicroUsdc(10_000),
                quote: QuoteOutput::Active {
                    bid_up: Some(MicroUsdc(480_000)),
                    bid_dn: Some(MicroUsdc(480_000)),
                    pair_cost_micro: Some(MicroUsdc(960_000)),
                    gross_margin_bps: Some(400),
                },
                bid_up_raw: 0.48,
                bid_dn_raw: 0.48,
                best_bid_up: Some(MicroUsdc(470_000)),
                best_bid_dn: Some(MicroUsdc(470_000)),
                best_ask_up: Some(MicroUsdc(520_000)),
                best_ask_dn: Some(MicroUsdc(520_000)),
                defensive_cancel: false,
                total_compute_ns: 12_000,
                ..Default::default()
            };
            harness.publish_quote(proposal);
        }

        // Pricing never blocked! Slot holds latest proposal (seq = 500).
        assert_eq!(harness.pricing_slot.load().seq, 500);

        // 2. Risk step evaluates latest proposal directly:
        let trace = risk_actor.step(1_000_000_000, 0).unwrap();
        assert!(trace.is_some());

        // 3. Execution consumer empties channel:
        let mut received = 0;
        while routine_rx.try_recv().is_ok() {
            received += 1;
        }
        // Channel was bounded to 16, so backpressure dropped stale updates rather than accumulating 500!
        assert!(received <= 16);
    }

    #[test]
    fn test_adversarial_lead_lag_defensive_cancel() {
        // Lead-Lag <15ms Defensive Cancel Test:
        // Inject sudden Binance +$150 BTC jump -> LeadLagDefensiveCancel bypasses
        // 100ms SG grid and dispatches Cancel in < 1ms internal latency.
        let (harness, mut priority_rx, _routine_rx) = ActorPipelineHarness::new(16, 16);

        let risk_cfg = RiskConfig::default();
        let engine = DollarNotionalRiskEngine::new(risk_cfg).unwrap();
        let hyst_cfg = HysteresisConfig::default();
        let mut hysteresis = HysteresisGate::new(hyst_cfg).unwrap();
        hysteresis.set_state(
            Outcome::Up,
            crate::station8_hysteresis::OrderSlotState::Live {
                order_id: "order_up_1".to_string(),
                price: MicroUsdc(480_000),
                original_size: SharesMicro::from_raw(20 * core_types::ONE_SHARE_MICRO),
                remaining_size: SharesMicro::from_raw(20 * core_types::ONE_SHARE_MICRO),
            },
        );

        let life_cfg = LifecycleConfig::default();
        let lifecycle = EpochLifecycleController::new(life_cfg).unwrap();
        let breaker_cfg = BreakerConfig::default();
        let breakers = CircuitBreakers::new(breaker_cfg, MicroUsdc(10_000), 0);

        let mut risk_actor = RiskActor::new(
            harness.clone(),
            engine,
            hysteresis,
            lifecycle,
            breakers,
            FaultInjection::None,
        );

        // Publish proposal with defensive_cancel = true
        let proposal = QuoteProposal {
            seq: 1,
            now_ms: 100_000,
            expiry_ms: 300_000,
            tick_size_micro: MicroUsdc(10_000),
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(480_000)),
                bid_dn: Some(MicroUsdc(480_000)),
                pair_cost_micro: Some(MicroUsdc(960_000)),
                gross_margin_bps: Some(400),
            },
            bid_up_raw: 0.48,
            bid_dn_raw: 0.48,
            best_bid_up: Some(MicroUsdc(470_000)),
            best_bid_dn: Some(MicroUsdc(470_000)),
            best_ask_up: Some(MicroUsdc(520_000)),
            best_ask_dn: Some(MicroUsdc(520_000)),
            defensive_cancel: true,
            total_compute_ns: 5_000,
            ..Default::default()
        };
        harness.publish_quote(proposal);

        let trace = risk_actor.step(1_000_000, 0).unwrap().unwrap();
        // Compute latency for risk eval must be < 100 us (< 100_000 ns)
        assert!(trace.risk_eval_ns < 1_000_000); // well under 1ms!

        // Must receive Cancel on priority channel:
        let cmd = priority_rx.try_recv().unwrap();
        assert_eq!(
            cmd,
            ExecutionCommand::Cancel {
                outcome: Outcome::Up,
                order_id: "order_up_1".to_string(),
                reason: CancelReason::DefensiveCancel,
            }
        );
    }

    #[test]
    fn test_adversarial_fault_stale_feed() {
        // Adversarial test: FaultInjection::StalePoly triggers feed staleness breaker
        let (harness, mut priority_rx, _routine_rx) = ActorPipelineHarness::new(16, 16);

        let risk_cfg = RiskConfig::default();
        let engine = DollarNotionalRiskEngine::new(risk_cfg).unwrap();
        let hyst_cfg = HysteresisConfig::default();
        let hysteresis = HysteresisGate::new(hyst_cfg).unwrap();
        let life_cfg = LifecycleConfig::default();
        let lifecycle = EpochLifecycleController::new(life_cfg).unwrap();
        let breaker_cfg = BreakerConfig {
            poly_stale_ms: 3_000,
            ..Default::default()
        };
        let breakers = CircuitBreakers::new(breaker_cfg, MicroUsdc(10_000), 0);

        let mut risk_actor = RiskActor::new(
            harness.clone(),
            engine,
            hysteresis,
            lifecycle,
            breakers,
            FaultInjection::StalePoly,
        );

        // Advance 3.5s (3_500_000_000 ns) -> Staleness breaker must trip!
        let trace = risk_actor.step(3_500_000_000, 0).unwrap().unwrap();
        assert_eq!(
            trace.breaker,
            BreakerStatus::Tripped {
                reason: BreakerReason::PolymarketFeedStale,
            }
        );

        // Characterization: the breaker exits before exposure is measured, so the trace
        // carries placeholder risk values and emits no per-leg order actions.
        assert_eq!(trace.phase, EpochPhase::ActiveQuoting);
        assert_eq!(trace.tier, RiskTier::Tier4HardStop);
        assert_eq!(trace.utilization_u_e6, 0);
        assert_eq!(trace.action_up, OrderAction::Hold);
        assert_eq!(trace.action_dn, OrderAction::Hold);
        assert_eq!(trace.flatten_action, FlattenAction::None);
        assert!(!trace.flatten_in_flight);
        assert_eq!(
            trace.cancel_all_reason.as_deref(),
            Some("Circuit breaker tripped: PolymarketFeedStale")
        );

        let cmd = priority_rx.try_recv().unwrap();
        assert_eq!(
            cmd,
            ExecutionCommand::CancelAll {
                reason: "Circuit breaker tripped: PolymarketFeedStale".to_string(),
            }
        );
    }

    #[test]
    fn test_adversarial_fault_tier4_flatten() {
        // Adversarial test: FaultInjection::ForceTier4 triggers Tier 4 Hard Stop + FlattenFak
        let (harness, mut priority_rx, _routine_rx) = ActorPipelineHarness::new(16, 16);

        let risk_cfg = RiskConfig::default();
        let engine = DollarNotionalRiskEngine::new(risk_cfg).unwrap();
        let hyst_cfg = HysteresisConfig::default();
        let hysteresis = HysteresisGate::new(hyst_cfg).unwrap();
        let life_cfg = LifecycleConfig::default();
        let lifecycle = EpochLifecycleController::new(life_cfg).unwrap();
        let breaker_cfg = BreakerConfig::default();
        let breakers = CircuitBreakers::new(breaker_cfg, MicroUsdc(10_000), 0);

        let mut risk_actor = RiskActor::new(
            harness.clone(),
            engine,
            hysteresis,
            lifecycle,
            breakers,
            FaultInjection::ForceTier4,
        );

        let proposal = QuoteProposal {
            seq: 1,
            now_ms: 100_000,
            expiry_ms: 300_000,
            tick_size_micro: MicroUsdc(10_000),
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(480_000)),
                bid_dn: Some(MicroUsdc(480_000)),
                pair_cost_micro: Some(MicroUsdc(960_000)),
                gross_margin_bps: Some(400),
            },
            bid_up_raw: 0.48,
            bid_dn_raw: 0.48,
            best_bid_up: Some(MicroUsdc(470_000)),
            best_bid_dn: Some(MicroUsdc(470_000)),
            best_ask_up: Some(MicroUsdc(520_000)),
            best_ask_dn: Some(MicroUsdc(520_000)),
            defensive_cancel: false,
            total_compute_ns: 10_000,
            ..Default::default()
        };
        harness.publish_quote(proposal);

        let trace = risk_actor.step(1_000_000, 0).unwrap().unwrap();
        assert_eq!(trace.tier, RiskTier::Tier4HardStop);

        let cmd = priority_rx.try_recv().unwrap();
        assert!(matches!(cmd, ExecutionCommand::ExecuteFlattenFak { .. }));
    }

    #[test]
    fn test_supervisor_fires_emergency_cancel_on_actor_panic() {
        // Fault injection: a Risk actor thread panics mid-run. The supervisor must
        // catch the exit, fire emergency CancelAll on the priority lane, and report
        // the fault so the CLI exits non-zero.
        let (harness, mut priority_rx, _routine_rx) = ActorPipelineHarness::new(16, 16);
        let mut supervisor = ActorSupervisor::new(harness);

        supervisor
            .spawn("risk", None, || {
                std::panic::panic_any("injected risk actor fault");
            })
            .unwrap();

        let err = supervisor.join().unwrap_err();
        assert!(matches!(
            err,
            RiskLifecycleError::ActorThreadFault { ref actor, .. } if actor == "risk"
        ));

        match priority_rx.try_recv() {
            Ok(ExecutionCommand::CancelAll { reason }) => {
                assert!(reason.contains("risk"), "unexpected reason: {reason}");
            }
            other => panic!("expected emergency CancelAll, got {other:?}"),
        }
    }

    #[test]
    fn test_supervisor_flags_actor_exit_before_shutdown() {
        // An actor that returns without the shutdown flag set leaves orphan quotes:
        // the supervisor must treat the clean-but-premature exit as a fault.
        let (harness, mut priority_rx, _routine_rx) = ActorPipelineHarness::new(16, 16);
        let mut supervisor = ActorSupervisor::new(harness);

        supervisor.spawn("pricing", None, || {}).unwrap();

        let err = supervisor.join().unwrap_err();
        assert!(matches!(
            err,
            RiskLifecycleError::ActorThreadFault { ref actor, .. } if actor == "pricing"
        ));
        assert!(matches!(
            priority_rx.try_recv(),
            Ok(ExecutionCommand::CancelAll { .. })
        ));
    }

    #[test]
    fn test_supervisor_accepts_ordered_shutdown() {
        let (harness, mut priority_rx, _routine_rx) = ActorPipelineHarness::new(16, 16);
        let mut supervisor = ActorSupervisor::new(harness);
        let shutdown = supervisor.shutdown_flag();

        supervisor
            .spawn("risk", None, move || {
                while !shutdown.load(Ordering::Acquire) {
                    std::thread::sleep(std::time::Duration::from_millis(1));
                }
            })
            .unwrap();

        supervisor.shutdown_flag().store(true, Ordering::Release);
        supervisor.join().unwrap();
        assert!(priority_rx.try_recv().is_err());
    }

    #[test]
    fn test_pin_thread_to_core_rejects_out_of_range_core() {
        assert!(matches!(
            pin_thread_to_core(usize::MAX),
            Err(RiskLifecycleError::ThreadPinning(_))
        ));
    }

    #[test]
    fn test_pin_thread_to_core_accepts_available_core() {
        let cores = core_affinity::get_core_ids().unwrap_or_default();
        if cores.is_empty() {
            return;
        }
        pin_thread_to_core(0).unwrap();
    }

    #[test]
    fn test_supervisor_pinned_thread_join_is_clean() {
        let (harness, mut priority_rx, _routine_rx) = ActorPipelineHarness::new(16, 16);
        let mut supervisor = ActorSupervisor::new(harness.clone());
        let shutdown = supervisor.shutdown_flag();

        supervisor
            .spawn("pricing", Some(0), move || {
                while !shutdown.load(Ordering::Acquire) {
                    std::thread::sleep(std::time::Duration::from_millis(1));
                }
            })
            .unwrap();

        harness.shutdown.store(true, Ordering::Release);
        supervisor.join().unwrap();
        assert!(priority_rx.try_recv().is_err());
    }

    #[test]
    fn test_mandatory_flatten_net_19_and_try_send_drop_recovery() {
        // Bounded priority capacity = 1 so we can simulate a dropped priority try_send.
        let (harness, mut priority_rx, _routine_rx) = ActorPipelineHarness::new(1, 16);

        let engine = DollarNotionalRiskEngine::new(RiskConfig::default()).unwrap();
        let hysteresis = HysteresisGate::new(HysteresisConfig::default()).unwrap();
        let lifecycle = EpochLifecycleController::new(LifecycleConfig::default()).unwrap();
        let breakers = CircuitBreakers::new(BreakerConfig::default(), MicroUsdc(10_000), 0);

        let mut risk_actor = RiskActor::new(
            harness.clone(),
            engine,
            hysteresis,
            lifecycle,
            breakers,
            FaultInjection::None,
        );

        // Q = (0, 19) -> net = -19 shares.
        harness.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_up: SharesMicro::ZERO,
            unhedged_dn: SharesMicro::from_raw(19 * core_types::ONE_SHARE_MICRO),
            ..Default::default()
        });

        let expiry_ms = 300_000;
        let proposal = QuoteProposal {
            seq: 1,
            now_ms: expiry_ms - 25_000, // T-25s -> MandatoryFlatten
            expiry_ms,
            tick_size_micro: MicroUsdc(10_000),
            quote: QuoteOutput::Suppressed(math_engine::SuppressionReason::WarmingUp),
            bid_up_raw: 0.48,
            bid_dn_raw: 0.48,
            best_bid_up: Some(MicroUsdc(500_000)),
            best_bid_dn: Some(MicroUsdc(480_000)),
            best_ask_up: Some(MicroUsdc(520_000)),
            best_ask_dn: Some(MicroUsdc(490_000)),
            defensive_cancel: false,
            total_compute_ns: 5_000,
            ..Default::default()
        };
        harness.publish_quote(proposal);

        // Pre-fill the priority channel so try_send(ExecuteFlattenFak) fails on tick 1.
        harness
            .priority_tx
            .try_send(ExecutionCommand::CancelAll {
                reason: "saturate priority channel".to_string(),
            })
            .unwrap();

        let trace_dropped = risk_actor.step(1_000_000, 0).unwrap().unwrap();
        assert_eq!(trace_dropped.phase, EpochPhase::MandatoryFlatten);
        assert_eq!(trace_dropped.flatten_action, FlattenAction::None);
        assert!(!trace_dropped.flatten_in_flight);
        assert!(!risk_actor.flatten_in_flight());
        assert!(
            trace_dropped
                .cancel_all_reason
                .as_deref()
                .is_some_and(|r| r.contains("try_send failed"))
        );

        // Drain the pre-filled command and run the next tick.
        let _ = priority_rx.try_recv().unwrap();
        let trace_recovered = risk_actor.step(101_000_000, 0).unwrap().unwrap();
        assert_eq!(trace_recovered.phase, EpochPhase::MandatoryFlatten);
        assert!(trace_recovered.flatten_in_flight);
        assert!(risk_actor.flatten_in_flight());
        assert_eq!(
            trace_recovered.flatten_action,
            FlattenAction::FlattenFak {
                outcome: Outcome::Up,
                price: MicroUsdc(520_000),
                size: SharesMicro::from_raw(19 * core_types::ONE_SHARE_MICRO),
            }
        );
        // Characterization: the flatten exit reports placeholder risk values, holds both
        // legs, and carries no cancel-all reason once the FAK is accepted.
        assert_eq!(trace_recovered.phase, EpochPhase::MandatoryFlatten);
        assert_eq!(trace_recovered.tier, RiskTier::Tier4HardStop);
        assert_eq!(trace_recovered.utilization_u_e6, 0);
        assert_eq!(trace_recovered.action_up, OrderAction::Hold);
        assert_eq!(trace_recovered.action_dn, OrderAction::Hold);
        assert!(trace_recovered.cancel_all_reason.is_none());

        let cmd = priority_rx.try_recv().unwrap();
        assert_eq!(
            cmd,
            ExecutionCommand::ExecuteFlattenFak {
                outcome: Outcome::Up,
                price: MicroUsdc(520_000),
                size: SharesMicro::from_raw(19 * core_types::ONE_SHARE_MICRO),
                reason: "Mandatory flatten BUY UP at ask".to_string(),
            }
        );
    }

    #[test]
    fn test_mandatory_flatten_residual_dust_is_unflattenable() {
        // 3 unhedged UP shares sit below the 5-share market minimum: the flatten window
        // cannot trade out of it, so the actor cancels everything and reports the dust.
        let (harness, mut priority_rx, _routine_rx) = ActorPipelineHarness::new(16, 16);

        let engine = DollarNotionalRiskEngine::new(RiskConfig::default()).unwrap();
        let hysteresis = HysteresisGate::new(HysteresisConfig::default()).unwrap();
        let lifecycle = EpochLifecycleController::new(LifecycleConfig::default()).unwrap();
        let breakers = CircuitBreakers::new(BreakerConfig::default(), MicroUsdc(10_000), 0);

        let mut risk_actor = RiskActor::new(
            harness.clone(),
            engine,
            hysteresis,
            lifecycle,
            breakers,
            FaultInjection::None,
        );

        harness.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_up: SharesMicro::from_raw(3 * core_types::ONE_SHARE_MICRO),
            unhedged_cost_up_micro: MicroUsdc(1_500_000), // $1.50 acquisition cost
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });

        let expiry_ms = 300_000;
        harness.publish_quote(QuoteProposal {
            seq: 1,
            now_ms: expiry_ms - 20_000, // T-20s -> MandatoryFlatten
            expiry_ms,
            tick_size_micro: MicroUsdc(10_000),
            best_bid_up: Some(MicroUsdc(490_000)),
            best_ask_up: Some(MicroUsdc(510_000)),
            best_bid_dn: Some(MicroUsdc(460_000)),
            best_ask_dn: Some(MicroUsdc(480_000)),
            ..Default::default()
        });

        let trace = risk_actor.step(1_000_000, 0).unwrap().unwrap();

        assert_eq!(trace.phase, EpochPhase::MandatoryFlatten);
        assert_eq!(
            trace.flatten_action,
            FlattenAction::ResidualDust {
                unhedged_shares: SharesMicro::from_raw(3 * core_types::ONE_SHARE_MICRO),
                min_order_size: SharesMicro::from_raw(5 * core_types::ONE_SHARE_MICRO),
            }
        );
        assert_eq!(
            trace.cancel_all_reason.as_deref(),
            Some("Residual dust below min order size")
        );
        assert!(!trace.flatten_in_flight);
        assert_eq!(trace.action_up, OrderAction::Hold);
        assert_eq!(trace.action_dn, OrderAction::Hold);
        assert_eq!(trace.tier, RiskTier::Tier4HardStop);
        assert_eq!(trace.utilization_u_e6, 0);

        assert_eq!(
            priority_rx.try_recv().unwrap(),
            ExecutionCommand::CancelAll {
                reason: "Residual dust below min order size".to_string(),
            }
        );
    }

    fn actor_for_snapshot_tests() -> RiskActor {
        let (harness, _priority_rx, _routine_rx) = ActorPipelineHarness::new(16, 16);
        let engine = DollarNotionalRiskEngine::new(RiskConfig::default()).unwrap();
        let hysteresis = HysteresisGate::new(HysteresisConfig::default()).unwrap();
        let lifecycle = EpochLifecycleController::new(LifecycleConfig::default()).unwrap();
        let breakers = CircuitBreakers::new(BreakerConfig::default(), MicroUsdc(10_000), 0);
        RiskActor::new(
            harness,
            engine,
            hysteresis,
            lifecycle,
            breakers,
            FaultInjection::None,
        )
    }

    fn slot_live(price: u64, placed: u64, remaining: u64) -> OrderSlotState {
        OrderSlotState::Live {
            order_id: "order".to_string(),
            price: MicroUsdc(price),
            original_size: SharesMicro::from_raw(placed * core_types::ONE_SHARE_MICRO),
            remaining_size: SharesMicro::from_raw(remaining * core_types::ONE_SHARE_MICRO),
        }
    }

    #[test]
    fn test_snapshot_without_own_slots_deducts_both_live_legs_and_releases_cash() {
        let mut actor = actor_for_snapshot_tests();
        actor
            .hysteresis_mut()
            .set_state(Outcome::Up, slot_live(480_000, 20, 20));
        actor
            .hysteresis_mut()
            .set_state(Outcome::Down, slot_live(460_000, 10, 10));

        let snapshot = OrderRegistrySnapshot {
            open_bid_shares_up: SharesMicro::from_raw(20 * core_types::ONE_SHARE_MICRO),
            open_bid_notional_up: MicroUsdc(9_600_000),
            open_bid_shares_dn: SharesMicro::from_raw(10 * core_types::ONE_SHARE_MICRO),
            open_bid_notional_dn: MicroUsdc(4_600_000),
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        };

        let eval = actor.snapshot_without_own_slots(&snapshot);

        // Our own resting orders are not external exposure and not committed cash.
        assert_eq!(eval.open_bid_shares_up, SharesMicro::ZERO);
        assert_eq!(eval.open_bid_notional_up, MicroUsdc::ZERO);
        assert_eq!(eval.open_bid_shares_dn, SharesMicro::ZERO);
        assert_eq!(eval.open_bid_notional_dn, MicroUsdc::ZERO);
        // Released notional returns to available cash: 9.60 + 4.60.
        assert_eq!(eval.available_usdc_micro, MicroUsdc(114_200_000));
        // The caller's snapshot is untouched.
        assert_eq!(snapshot.open_bid_notional_up, MicroUsdc(9_600_000));
    }

    #[test]
    fn test_snapshot_without_own_slots_uses_remaining_size_not_original() {
        let mut actor = actor_for_snapshot_tests();
        // 20 placed, 6 filled: only the 14 still resting may be removed.
        actor
            .hysteresis_mut()
            .set_state(Outcome::Up, slot_live(480_000, 20, 14));

        let snapshot = OrderRegistrySnapshot {
            unhedged_up: SharesMicro::from_raw(6 * core_types::ONE_SHARE_MICRO),
            unhedged_cost_up_micro: MicroUsdc(2_880_000),
            open_bid_shares_up: SharesMicro::from_raw(20 * core_types::ONE_SHARE_MICRO),
            open_bid_notional_up: MicroUsdc(9_600_000),
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        };

        let eval = actor.snapshot_without_own_slots(&snapshot);

        assert_eq!(
            eval.open_bid_shares_up,
            SharesMicro::from_raw(6 * core_types::ONE_SHARE_MICRO)
        );
        assert_eq!(eval.open_bid_notional_up, MicroUsdc(2_880_000));
        assert_eq!(eval.available_usdc_micro, MicroUsdc(106_720_000));
        // Filled inventory is real exposure and must survive the subtraction.
        assert_eq!(
            eval.unhedged_up,
            SharesMicro::from_raw(6 * core_types::ONE_SHARE_MICRO)
        );
        assert_eq!(eval.unhedged_cost_up_micro, MicroUsdc(2_880_000));
    }

    #[test]
    fn test_snapshot_without_own_slots_leaves_external_exposure_alone() {
        let mut actor = actor_for_snapshot_tests();
        actor
            .hysteresis_mut()
            .set_state(Outcome::Up, slot_live(480_000, 20, 20));

        // 40 shares resting at the exchange, only 20 of them ours.
        let shared = OrderRegistrySnapshot {
            open_bid_shares_up: SharesMicro::from_raw(40 * core_types::ONE_SHARE_MICRO),
            open_bid_notional_up: MicroUsdc(19_200_000),
            available_usdc_micro: MicroUsdc(50_000_000),
            ..Default::default()
        };
        let eval = actor.snapshot_without_own_slots(&shared);
        assert_eq!(
            eval.open_bid_shares_up,
            SharesMicro::from_raw(20 * core_types::ONE_SHARE_MICRO)
        );
        assert_eq!(eval.open_bid_notional_up, MicroUsdc(9_600_000));
        assert_eq!(eval.available_usdc_micro, MicroUsdc(59_600_000));

        // Idle slot: a cancelled order that is still listed is not ours to remove.
        actor
            .hysteresis_mut()
            .set_state(Outcome::Up, OrderSlotState::Idle);
        let eval_idle = actor.snapshot_without_own_slots(&shared);
        assert_eq!(eval_idle.open_bid_shares_up, shared.open_bid_shares_up);
        assert_eq!(eval_idle.open_bid_notional_up, shared.open_bid_notional_up);
        assert_eq!(eval_idle.available_usdc_micro, shared.available_usdc_micro);

        // Zero-size resting order: subtracts nothing, releases nothing.
        actor
            .hysteresis_mut()
            .set_state(Outcome::Up, slot_live(480_000, 20, 0));
        let eval_zero = actor.snapshot_without_own_slots(&shared);
        assert_eq!(eval_zero.open_bid_shares_up, shared.open_bid_shares_up);
        assert_eq!(eval_zero.open_bid_notional_up, shared.open_bid_notional_up);
        assert_eq!(eval_zero.available_usdc_micro, shared.available_usdc_micro);

        // Residual stub (3 shares, below the market minimum) is still removed.
        actor
            .hysteresis_mut()
            .set_state(Outcome::Up, slot_live(480_000, 20, 3));
        let stub = OrderRegistrySnapshot {
            open_bid_shares_up: SharesMicro::from_raw(3 * core_types::ONE_SHARE_MICRO),
            open_bid_notional_up: MicroUsdc(1_440_000),
            available_usdc_micro: MicroUsdc(10_000_000),
            ..Default::default()
        };
        let eval_stub = actor.snapshot_without_own_slots(&stub);
        assert_eq!(eval_stub.open_bid_shares_up, SharesMicro::ZERO);
        assert_eq!(eval_stub.open_bid_notional_up, MicroUsdc::ZERO);
        assert_eq!(eval_stub.available_usdc_micro, MicroUsdc(11_440_000));
    }

    #[test]
    fn test_snapshot_without_own_slots_uses_slot_price_after_replacement() {
        let mut actor = actor_for_snapshot_tests();
        // The slot already carries the replacement price; the snapshot still shows the
        // old order's notional. Subtraction follows the slot, so a stale snapshot
        // cannot strand cash.
        actor
            .hysteresis_mut()
            .set_state(Outcome::Up, slot_live(490_000, 20, 20));
        let snapshot = OrderRegistrySnapshot {
            open_bid_shares_up: SharesMicro::from_raw(20 * core_types::ONE_SHARE_MICRO),
            open_bid_notional_up: MicroUsdc(9_600_000),
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        };

        let eval = actor.snapshot_without_own_slots(&snapshot);

        assert_eq!(eval.open_bid_shares_up, SharesMicro::ZERO);
        // The stale snapshot notional is 9.60 at the old price; the slot releases 9.80.
        // Saturating subtraction floors the leftover notional at zero rather than wrapping.
        assert_eq!(eval.open_bid_notional_up, MicroUsdc::ZERO);
        assert_eq!(eval.available_usdc_micro, MicroUsdc(109_800_000));
    }

    #[test]
    fn test_epoch_rollover_emits_terminal_lockout_cancel_all() {
        // First step at/after expiry emits the one-shot rollover (clearing any flatten
        // guard); the following step in the same epoch falls back to a plain cancel-all.
        let (harness, mut priority_rx, _routine_rx) = ActorPipelineHarness::new(16, 16);

        let engine = DollarNotionalRiskEngine::new(RiskConfig::default()).unwrap();
        let hysteresis = HysteresisGate::new(HysteresisConfig::default()).unwrap();
        let lifecycle = EpochLifecycleController::new(LifecycleConfig::default()).unwrap();
        let breakers = CircuitBreakers::new(BreakerConfig::default(), MicroUsdc(10_000), 0);

        let mut risk_actor = RiskActor::new(
            harness.clone(),
            engine,
            hysteresis,
            lifecycle,
            breakers,
            FaultInjection::None,
        );

        harness.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_up: SharesMicro::from_raw(10 * core_types::ONE_SHARE_MICRO),
            unhedged_cost_up_micro: MicroUsdc(5_000_000),
            unhedged_dn: SharesMicro::from_raw(4 * core_types::ONE_SHARE_MICRO),
            unhedged_cost_dn_micro: MicroUsdc(1_880_000),
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });

        let expiry_ms = 300_000;
        harness.publish_quote(QuoteProposal {
            seq: 1,
            now_ms: expiry_ms, // tau = 0
            expiry_ms,
            tick_size_micro: MicroUsdc(10_000),
            ..Default::default()
        });

        let rollover = risk_actor.step(1_000_000, 0).unwrap().unwrap();

        assert_eq!(rollover.phase, EpochPhase::TerminalLockout);
        assert_eq!(rollover.tau_secs, 0);
        assert!(!rollover.flatten_in_flight);
        assert_eq!(rollover.flatten_action, FlattenAction::None);
        assert_eq!(rollover.action_up, OrderAction::Hold);
        assert_eq!(rollover.action_dn, OrderAction::Hold);
        assert_eq!(rollover.tier, RiskTier::Tier1Normal);
        assert_eq!(rollover.utilization_u_e6, 0);
        let rollover_reason = rollover
            .cancel_all_reason
            .clone()
            .expect("rollover must carry a cancel-all reason");
        assert!(rollover_reason.starts_with("Epoch rollover for expiry 300000"));
        assert!(rollover_reason.contains("paired"));

        assert_eq!(
            priority_rx.try_recv().unwrap(),
            ExecutionCommand::CancelAll {
                reason: rollover_reason,
            }
        );

        // Second step in the expired epoch: no second rollover, plain terminal cancel-all.
        harness.publish_quote(QuoteProposal {
            seq: 2,
            now_ms: expiry_ms,
            expiry_ms,
            tick_size_micro: MicroUsdc(10_000),
            ..Default::default()
        });
        let terminal = risk_actor.step(2_000_000, 0).unwrap().unwrap();
        assert_eq!(terminal.phase, EpochPhase::TerminalLockout);
        assert_eq!(
            terminal.cancel_all_reason.as_deref(),
            Some("Market expired (tau = 0s)")
        );
        assert_eq!(
            priority_rx.try_recv().unwrap(),
            ExecutionCommand::CancelAll {
                reason: "Market expired (tau = 0s)".to_string(),
            }
        );
    }

    #[test]
    fn test_flatten_in_flight_timeout_and_epoch_reset_recovery() {
        let (harness, mut priority_rx, _routine_rx) = ActorPipelineHarness::new(16, 16);

        let engine = DollarNotionalRiskEngine::new(RiskConfig::default()).unwrap();
        let hysteresis = HysteresisGate::new(HysteresisConfig::default()).unwrap();
        let lifecycle = EpochLifecycleController::new(LifecycleConfig::default()).unwrap();
        let breakers = CircuitBreakers::new(BreakerConfig::default(), MicroUsdc(10_000), 0);

        let mut risk_actor = RiskActor::new(
            harness.clone(),
            engine,
            hysteresis,
            lifecycle,
            breakers,
            FaultInjection::None,
        );
        risk_actor.set_flatten_in_flight_timeout_ns(500_000_000); // 500ms bounded expiry

        harness.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_up: SharesMicro::ZERO,
            unhedged_dn: SharesMicro::from_raw(19 * core_types::ONE_SHARE_MICRO),
            ..Default::default()
        });

        let expiry_1 = 300_000;
        let base_proposal = QuoteProposal {
            seq: 1,
            now_ms: expiry_1 - 25_000,
            expiry_ms: expiry_1,
            tick_size_micro: MicroUsdc(10_000),
            quote: QuoteOutput::Suppressed(math_engine::SuppressionReason::WarmingUp),
            bid_up_raw: 0.48,
            bid_dn_raw: 0.48,
            best_bid_up: Some(MicroUsdc(500_000)),
            best_bid_dn: Some(MicroUsdc(480_000)),
            best_ask_up: Some(MicroUsdc(520_000)),
            best_ask_dn: Some(MicroUsdc(490_000)),
            defensive_cancel: false,
            total_compute_ns: 5_000,
            ..Default::default()
        };
        harness.publish_quote(base_proposal);

        // Tick 1 at t=100ms sends initial ExecuteFlattenFak and arms flatten_in_flight.
        let t1 = risk_actor.step(100_000_000, 0).unwrap().unwrap();
        assert!(t1.flatten_in_flight);
        assert!(matches!(
            priority_rx.try_recv().unwrap(),
            ExecutionCommand::ExecuteFlattenFak { .. }
        ));

        // Tick 2 at t=300ms (< 500ms timeout) holds via CancelAllResting with explicit reason.
        let t2 = risk_actor.step(300_000_000, 0).unwrap().unwrap();
        assert!(t2.flatten_in_flight);
        assert_eq!(t2.flatten_action, FlattenAction::None);
        assert!(
            t2.cancel_all_reason
                .as_deref()
                .is_some_and(|r| r.contains("Flatten order in flight"))
        );
        assert!(matches!(
            priority_rx.try_recv().unwrap(),
            ExecutionCommand::CancelAll { .. }
        ));

        // Tick 3 at t=700ms (>= 500ms timeout) auto-clears guard and retries ExecuteFlattenFak.
        let t3 = risk_actor.step(700_000_000, 0).unwrap().unwrap();
        assert!(t3.flatten_in_flight);
        assert!(matches!(
            t3.flatten_action,
            FlattenAction::FlattenFak { .. }
        ));
        assert!(matches!(
            priority_rx.try_recv().unwrap(),
            ExecutionCommand::ExecuteFlattenFak { .. }
        ));

        // Tick 4: epoch changes to expiry_2 -> clears stale flatten_in_flight automatically.
        let expiry_2 = 600_000;
        harness.publish_quote(QuoteProposal {
            seq: 2,
            now_ms: expiry_2 - 25_000,
            expiry_ms: expiry_2,
            ..base_proposal
        });
        // Even with timeout set very large, expiry change resets the guard so a new flatten fires.
        risk_actor.set_flatten_in_flight_timeout_ns(60_000_000_000);
        let t4 = risk_actor.step(800_000_000, 0).unwrap().unwrap();
        assert!(t4.flatten_in_flight);
        assert!(matches!(
            t4.flatten_action,
            FlattenAction::FlattenFak { .. }
        ));
        assert!(matches!(
            priority_rx.try_recv().unwrap(),
            ExecutionCommand::ExecuteFlattenFak { .. }
        ));
    }

    #[test]
    fn test_hedge_only_caps_order_size_to_offsetting_inventory_in_tier1() {
        let (harness, _priority_rx, mut routine_rx) = ActorPipelineHarness::new(16, 16);
        let engine = DollarNotionalRiskEngine::new(RiskConfig::default()).unwrap();
        let hysteresis = HysteresisGate::new(HysteresisConfig::default()).unwrap();
        let lifecycle = EpochLifecycleController::new(LifecycleConfig::default()).unwrap();
        let breakers = CircuitBreakers::new(BreakerConfig::default(), MicroUsdc(10_000), 0);

        let mut risk_actor = RiskActor::new(
            harness.clone(),
            engine,
            hysteresis,
            lifecycle,
            breakers,
            FaultInjection::None,
        );

        // Hold 5 UP shares at $0.10 ($0.50 total => u = 0.01 Tier1Normal).
        // Without hedge_only_dn, Tier 1 would quote ~19-20 shares DN!
        harness.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_up: SharesMicro::from_raw(5 * core_types::ONE_SHARE_MICRO),
            unhedged_cost_up_micro: MicroUsdc(500_000),
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });

        harness.publish_quote(QuoteProposal {
            seq: 1,
            now_ms: 100_000,
            expiry_ms: 300_000,
            tick_size_micro: MicroUsdc(10_000),
            quote: QuoteOutput::Active {
                bid_up: None,
                bid_dn: Some(MicroUsdc(900_000)),
                pair_cost_micro: None,
                gross_margin_bps: None,
            },
            bid_dn_raw: 0.90,
            hedge_only_dn: true,
            best_bid_up: Some(MicroUsdc(90_000)),
            best_ask_up: Some(MicroUsdc(110_000)),
            best_bid_dn: Some(MicroUsdc(890_000)),
            best_ask_dn: Some(MicroUsdc(910_000)),
            ..Default::default()
        });

        let trace = risk_actor.step(1_000_000, 0).unwrap().unwrap();
        assert_eq!(trace.tier, RiskTier::Tier1Normal);
        // Characterization: the normal-path trace reports the measured tier and utilization.
        assert_eq!(trace.phase, EpochPhase::ActiveQuoting);
        assert_eq!(trace.utilization_u_e6, 10_000); // $0.50 / $50.00 = 1%
        assert_eq!(trace.flatten_action, FlattenAction::None);
        assert_eq!(
            trace.action_dn,
            OrderAction::SubmitNew {
                outcome: Outcome::Down,
                price: MicroUsdc(900_000),
                size: SharesMicro::from_raw(5 * core_types::ONE_SHARE_MICRO),
            }
        );
        assert_eq!(
            routine_rx.try_recv().unwrap(),
            ExecutionCommand::SubmitNew {
                outcome: Outcome::Down,
                price: MicroUsdc(900_000),
                size: SharesMicro::from_raw(5 * core_types::ONE_SHARE_MICRO),
            }
        );
    }

    #[test]
    fn test_price_capped_forces_cancel_and_replace_even_inside_deadband() {
        let (harness, _priority_rx, mut routine_rx) = ActorPipelineHarness::new(16, 16);
        let engine = DollarNotionalRiskEngine::new(RiskConfig::default()).unwrap();
        let mut hysteresis = HysteresisGate::new(HysteresisConfig::default()).unwrap();
        let active_size = SharesMicro::from_raw(20 * core_types::ONE_SHARE_MICRO);
        hysteresis.set_state(
            Outcome::Down,
            crate::station8_hysteresis::OrderSlotState::Live {
                order_id: "dn_live_1".to_string(),
                price: MicroUsdc(500_000),
                original_size: active_size,
                remaining_size: active_size,
            },
        );
        let lifecycle = EpochLifecycleController::new(LifecycleConfig::default()).unwrap();
        let breakers = CircuitBreakers::new(BreakerConfig::default(), MicroUsdc(10_000), 0);

        let mut risk_actor = RiskActor::new(
            harness.clone(),
            engine,
            hysteresis,
            lifecycle,
            breakers,
            FaultInjection::None,
        );
        harness.publish_registry_snapshot(OrderRegistrySnapshot {
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });

        // Capped DN target is $0.49 (1 tick below resting $0.50, inside 1.25-tick deadband),
        // with price_capped_dn = true and bid_dn_raw clamped to 0.49.
        harness.publish_quote(QuoteProposal {
            seq: 1,
            now_ms: 100_000,
            expiry_ms: 300_000,
            tick_size_micro: MicroUsdc(10_000),
            quote: QuoteOutput::Active {
                bid_up: None,
                bid_dn: Some(MicroUsdc(490_000)),
                pair_cost_micro: None,
                gross_margin_bps: None,
            },
            bid_dn_raw: 0.49,
            price_capped_dn: true,
            best_bid_up: Some(MicroUsdc(480_000)),
            best_ask_up: Some(MicroUsdc(510_000)),
            best_bid_dn: Some(MicroUsdc(480_000)),
            best_ask_dn: Some(MicroUsdc(520_000)),
            ..Default::default()
        });

        let trace = risk_actor.step(1_000_000, 0).unwrap().unwrap();
        assert_eq!(
            trace.action_dn,
            OrderAction::CancelAndReplace {
                outcome: Outcome::Down,
                old_order_id: "dn_live_1".to_string(),
                new_price: MicroUsdc(490_000),
                new_size: active_size,
                reason: CancelReason::DeadbandDrift,
            }
        );
        assert!(matches!(
            routine_rx.try_recv().unwrap(),
            ExecutionCommand::CancelAndReplace {
                outcome: Outcome::Down,
                new_price: MicroUsdc(490_000),
                ..
            }
        ));
    }

    #[test]
    fn test_per_side_directional_defensive_cancel() {
        let active_size = SharesMicro::from_raw(20 * core_types::ONE_SHARE_MICRO);
        let setup_actor = || {
            let (harness, priority_rx, routine_rx) = ActorPipelineHarness::new(16, 16);
            let engine = DollarNotionalRiskEngine::new(RiskConfig::default()).unwrap();
            let mut hysteresis = HysteresisGate::new(HysteresisConfig::default()).unwrap();
            hysteresis.set_state(
                Outcome::Up,
                crate::station8_hysteresis::OrderSlotState::Live {
                    order_id: "up_1".to_string(),
                    price: MicroUsdc(480_000),
                    original_size: active_size,
                    remaining_size: active_size,
                },
            );
            hysteresis.set_state(
                Outcome::Down,
                crate::station8_hysteresis::OrderSlotState::Live {
                    order_id: "dn_1".to_string(),
                    price: MicroUsdc(480_000),
                    original_size: active_size,
                    remaining_size: active_size,
                },
            );
            let lifecycle = EpochLifecycleController::new(LifecycleConfig::default()).unwrap();
            let breakers = CircuitBreakers::new(BreakerConfig::default(), MicroUsdc(10_000), 0);
            let risk_actor = RiskActor::new(
                harness.clone(),
                engine,
                hysteresis,
                lifecycle,
                breakers,
                FaultInjection::None,
            );
            harness.publish_registry_snapshot(OrderRegistrySnapshot {
                available_usdc_micro: MicroUsdc(100_000_000),
                ..Default::default()
            });
            (harness, priority_rx, routine_rx, risk_actor)
        };

        let base = QuoteProposal {
            seq: 1,
            now_ms: 100_000,
            expiry_ms: 300_000,
            tick_size_micro: MicroUsdc(10_000),
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(480_000)),
                bid_dn: Some(MicroUsdc(480_000)),
                pair_cost_micro: Some(MicroUsdc(960_000)),
                gross_margin_bps: Some(400),
            },
            bid_up_raw: 0.48,
            bid_dn_raw: 0.48,
            best_bid_up: Some(MicroUsdc(480_000)),
            best_bid_dn: Some(MicroUsdc(480_000)),
            best_ask_up: Some(MicroUsdc(520_000)),
            best_ask_dn: Some(MicroUsdc(520_000)),
            ..Default::default()
        };

        // 1. UP-only directional cancel: UP cancels on priority channel, DOWN holds Live.
        let (h1, mut p1, _r1, mut a1) = setup_actor();
        h1.publish_quote(QuoteProposal {
            defensive_cancel: true,
            defensive_cancel_up: true,
            defensive_cancel_dn: false,
            ..base
        });
        let tr1 = a1.step(1_000_000, 0).unwrap().unwrap();
        assert_eq!(
            tr1.action_up,
            OrderAction::Cancel {
                outcome: Outcome::Up,
                order_id: "up_1".to_string(),
                reason: CancelReason::DefensiveCancel,
            }
        );
        assert_eq!(tr1.action_dn, OrderAction::Hold);
        assert!(matches!(
            p1.try_recv().unwrap(),
            ExecutionCommand::Cancel {
                outcome: Outcome::Up,
                reason: CancelReason::DefensiveCancel,
                ..
            }
        ));
        assert!(p1.try_recv().is_err());

        // 2. DOWN-only directional cancel: DOWN cancels, UP holds Live.
        let (h2, mut p2, _r2, mut a2) = setup_actor();
        h2.publish_quote(QuoteProposal {
            defensive_cancel: true,
            defensive_cancel_up: false,
            defensive_cancel_dn: true,
            ..base
        });
        let tr2 = a2.step(1_000_000, 0).unwrap().unwrap();
        assert_eq!(tr2.action_up, OrderAction::Hold);
        assert_eq!(
            tr2.action_dn,
            OrderAction::Cancel {
                outcome: Outcome::Down,
                order_id: "dn_1".to_string(),
                reason: CancelReason::DefensiveCancel,
            }
        );
        assert!(matches!(
            p2.try_recv().unwrap(),
            ExecutionCommand::Cancel {
                outcome: Outcome::Down,
                reason: CancelReason::DefensiveCancel,
                ..
            }
        ));
        assert!(p2.try_recv().is_err());

        // 3. Legacy symmetric flag (up=false, dn=false, defensive_cancel=true) cancels both.
        let (h3, mut p3, _r3, mut a3) = setup_actor();
        h3.publish_quote(QuoteProposal {
            defensive_cancel: true,
            defensive_cancel_up: false,
            defensive_cancel_dn: false,
            ..base
        });
        let tr3 = a3.step(1_000_000, 0).unwrap().unwrap();
        assert!(matches!(tr3.action_up, OrderAction::Cancel { .. }));
        assert!(matches!(tr3.action_dn, OrderAction::Cancel { .. }));
        assert!(p3.try_recv().is_ok());
        assert!(p3.try_recv().is_ok());
    }

    #[test]
    fn test_pre_expiry_lockout_caps_reducing_order_to_delta_and_blocks_submin_flips() {
        let make_actor = || {
            let (harness, priority_rx, routine_rx) = ActorPipelineHarness::new(16, 16);
            let engine = DollarNotionalRiskEngine::new(RiskConfig::default()).unwrap();
            let hysteresis = HysteresisGate::new(HysteresisConfig::default()).unwrap();
            let lifecycle = EpochLifecycleController::new(LifecycleConfig::default()).unwrap();
            let breakers = CircuitBreakers::new(BreakerConfig::default(), MicroUsdc(10_000), 0);
            let actor = RiskActor::new(
                harness.clone(),
                engine,
                hysteresis,
                lifecycle,
                breakers,
                FaultInjection::None,
            );
            (actor, harness, priority_rx, routine_rx)
        };

        // 1. tau = 53s (PreExpiryLockout) with q = +11.94sh (Tier1Normal, cost=$2.51, hedge_only_dn=false)
        // -> authorizes strictly 11.94sh DN and None UP.
        let (mut actor_up, harness_up, _p_up, mut r_up) = make_actor();
        harness_up.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_up: SharesMicro::from_raw(11_940_000),
            unhedged_cost_up_micro: MicroUsdc(2_507_400),
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });
        harness_up.publish_quote(QuoteProposal {
            seq: 1,
            now_ms: 247_000, // tau = 53s
            expiry_ms: 300_000,
            tick_size_micro: MicroUsdc(10_000),
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(210_000)),
                bid_dn: Some(MicroUsdc(690_000)),
                pair_cost_micro: Some(MicroUsdc(900_000)),
                gross_margin_bps: Some(1_000),
            },
            bid_up_raw: 0.21,
            bid_dn_raw: 0.69,
            hedge_only_dn: false,
            best_bid_up: Some(MicroUsdc(210_000)),
            best_ask_up: Some(MicroUsdc(220_000)),
            best_bid_dn: Some(MicroUsdc(680_000)),
            best_ask_dn: Some(MicroUsdc(700_000)),
            ..Default::default()
        });
        let trace_1 = actor_up.step(1_000_000, 0).unwrap().unwrap();
        assert_eq!(trace_1.phase, EpochPhase::PreExpiryLockout);
        assert_eq!(trace_1.tier, RiskTier::Tier1Normal);
        assert_eq!(trace_1.action_up, OrderAction::Hold);
        assert_eq!(
            trace_1.action_dn,
            OrderAction::SubmitNew {
                outcome: Outcome::Down,
                price: MicroUsdc(690_000),
                size: SharesMicro::from_raw(11_940_000),
            }
        );
        assert_eq!(
            r_up.try_recv().unwrap(),
            ExecutionCommand::SubmitNew {
                outcome: Outcome::Down,
                price: MicroUsdc(690_000),
                size: SharesMicro::from_raw(11_940_000),
            }
        );

        // 2. tau = 53s with q = +2.08sh (< 5sh min) -> suppresses both legs instead of submitting 20sh flip!
        let (mut actor_dust, harness_dust, _p_dust, mut r_dust) = make_actor();
        harness_dust.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_up: SharesMicro::from_raw(2_080_000),
            unhedged_cost_up_micro: MicroUsdc(436_800),
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });
        harness_dust.publish_quote(QuoteProposal {
            seq: 1,
            now_ms: 247_000,
            expiry_ms: 300_000,
            tick_size_micro: MicroUsdc(10_000),
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(210_000)),
                bid_dn: Some(MicroUsdc(690_000)),
                pair_cost_micro: Some(MicroUsdc(900_000)),
                gross_margin_bps: Some(1_000),
            },
            bid_up_raw: 0.21,
            bid_dn_raw: 0.69,
            best_bid_up: Some(MicroUsdc(210_000)),
            best_ask_up: Some(MicroUsdc(220_000)),
            best_bid_dn: Some(MicroUsdc(680_000)),
            best_ask_dn: Some(MicroUsdc(700_000)),
            ..Default::default()
        });
        let trace_2 = actor_dust.step(1_000_000, 0).unwrap().unwrap();
        assert_eq!(trace_2.phase, EpochPhase::PreExpiryLockout);
        assert_eq!(trace_2.action_up, OrderAction::Hold);
        assert_eq!(trace_2.action_dn, OrderAction::Hold);
        assert!(r_dust.try_recv().is_err());

        // 3. Symmetric q = -11.94sh -> authorizes strictly 11.94sh UP and None DN.
        let (mut actor_dn, harness_dn, _p_dn, mut r_dn) = make_actor();
        harness_dn.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_dn: SharesMicro::from_raw(11_940_000),
            unhedged_cost_dn_micro: MicroUsdc(2_507_400),
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });
        harness_dn.publish_quote(QuoteProposal {
            seq: 1,
            now_ms: 247_000,
            expiry_ms: 300_000,
            tick_size_micro: MicroUsdc(10_000),
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(690_000)),
                bid_dn: Some(MicroUsdc(210_000)),
                pair_cost_micro: Some(MicroUsdc(900_000)),
                gross_margin_bps: Some(1_000),
            },
            bid_up_raw: 0.69,
            bid_dn_raw: 0.21,
            best_bid_up: Some(MicroUsdc(680_000)),
            best_ask_up: Some(MicroUsdc(700_000)),
            best_bid_dn: Some(MicroUsdc(210_000)),
            best_ask_dn: Some(MicroUsdc(220_000)),
            ..Default::default()
        });
        let trace_3 = actor_dn.step(1_000_000, 0).unwrap().unwrap();
        assert_eq!(trace_3.phase, EpochPhase::PreExpiryLockout);
        assert_eq!(
            trace_3.action_up,
            OrderAction::SubmitNew {
                outcome: Outcome::Up,
                price: MicroUsdc(690_000),
                size: SharesMicro::from_raw(11_940_000),
            }
        );
        assert_eq!(trace_3.action_dn, OrderAction::Hold);
        assert_eq!(
            r_dn.try_recv().unwrap(),
            ExecutionCommand::SubmitNew {
                outcome: Outcome::Up,
                price: MicroUsdc(690_000),
                size: SharesMicro::from_raw(11_940_000),
            }
        );

        // 4. Symmetric q = -2.08sh (< 5sh min) -> suppresses both legs cleanly.
        let (mut actor_dn_dust, harness_dn_dust, _p_dn_dust, mut r_dn_dust) = make_actor();
        harness_dn_dust.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_dn: SharesMicro::from_raw(2_080_000),
            unhedged_cost_dn_micro: MicroUsdc(436_800),
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });
        harness_dn_dust.publish_quote(QuoteProposal {
            seq: 1,
            now_ms: 247_000,
            expiry_ms: 300_000,
            tick_size_micro: MicroUsdc(10_000),
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(690_000)),
                bid_dn: Some(MicroUsdc(210_000)),
                pair_cost_micro: Some(MicroUsdc(900_000)),
                gross_margin_bps: Some(1_000),
            },
            bid_up_raw: 0.69,
            bid_dn_raw: 0.21,
            best_bid_up: Some(MicroUsdc(680_000)),
            best_ask_up: Some(MicroUsdc(700_000)),
            best_bid_dn: Some(MicroUsdc(210_000)),
            best_ask_dn: Some(MicroUsdc(220_000)),
            ..Default::default()
        });
        let trace_4 = actor_dn_dust.step(1_000_000, 0).unwrap().unwrap();
        assert_eq!(trace_4.phase, EpochPhase::PreExpiryLockout);
        assert_eq!(trace_4.action_up, OrderAction::Hold);
        assert_eq!(trace_4.action_dn, OrderAction::Hold);
        assert!(r_dn_dust.try_recv().is_err());
    }

    #[test]
    fn test_entry_time_guard_blocks_fresh_entries_but_preserves_hedges_and_flatten() {
        let make_actor = || {
            let (harness, priority_rx, routine_rx) = ActorPipelineHarness::new(16, 16);
            let risk_cfg = RiskConfig {
                cap_tier1_reducing_to_delta: true,
                ..Default::default()
            };
            let engine = DollarNotionalRiskEngine::new(risk_cfg).unwrap();
            let hysteresis = HysteresisGate::new(HysteresisConfig::default()).unwrap();
            let lifecycle = EpochLifecycleController::new(LifecycleConfig {
                entry_open_delay_secs: 15,
                entry_cutoff_secs: Some(120),
                ..Default::default()
            })
            .unwrap();
            let breakers = CircuitBreakers::new(BreakerConfig::default(), MicroUsdc(10_000), 0);
            let actor = RiskActor::new(
                harness.clone(),
                engine,
                hysteresis,
                lifecycle,
                breakers,
                FaultInjection::None,
            );
            (actor, harness, priority_rx, routine_rx)
        };

        let make_proposal = |seq: u64, now_ms: u64| QuoteProposal {
            seq,
            now_ms,
            expiry_ms: 300_000,
            tick_size_micro: MicroUsdc(10_000),
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(480_000)),
                bid_dn: Some(MicroUsdc(490_000)),
                pair_cost_micro: Some(MicroUsdc(970_000)),
                gross_margin_bps: Some(300),
            },
            bid_up_raw: 0.48,
            bid_dn_raw: 0.49,
            best_bid_up: Some(MicroUsdc(470_000)),
            best_ask_up: Some(MicroUsdc(500_000)),
            best_bid_dn: Some(MicroUsdc(480_000)),
            best_ask_dn: Some(MicroUsdc(510_000)),
            ..Default::default()
        };

        // 1. Opening exclusion (0-15s, elapsed=5s -> tau=295s): flat -> both legs blocked.
        let (mut actor_flat, harness_flat, _p_flat, mut r_flat) = make_actor();
        harness_flat.publish_registry_snapshot(OrderRegistrySnapshot {
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });
        harness_flat.publish_quote(make_proposal(1, 5_000));
        let t_open = actor_flat.step(1_000_000, 0).unwrap().unwrap();
        assert_eq!(t_open.phase, EpochPhase::ActiveQuoting);
        assert_eq!(t_open.action_up, OrderAction::Hold);
        assert_eq!(t_open.action_dn, OrderAction::Hold);
        assert!(r_flat.try_recv().is_err());

        // 2. Inside permitted window (elapsed=15s -> tau=285s): flat -> both legs active!
        harness_flat.publish_quote(make_proposal(2, 15_000));
        let t_inside = actor_flat.step(2_000_000, 0).unwrap().unwrap();
        assert!(matches!(t_inside.action_up, OrderAction::SubmitNew { .. }));
        assert!(matches!(t_inside.action_dn, OrderAction::SubmitNew { .. }));
        assert!(r_flat.try_recv().is_ok());
        assert!(r_flat.try_recv().is_ok());

        // 3. Past cutoff (elapsed=125s -> tau=175s): resting Live orders are canceled when flat!
        actor_flat.hysteresis.set_state(
            Outcome::Up,
            crate::station8_hysteresis::OrderSlotState::Live {
                order_id: "ord_up".to_string(),
                price: MicroUsdc(480_000),
                original_size: SharesMicro::from_raw(20 * core_types::ONE_SHARE_MICRO),
                remaining_size: SharesMicro::from_raw(20 * core_types::ONE_SHARE_MICRO),
            },
        );
        actor_flat.hysteresis.set_state(
            Outcome::Down,
            crate::station8_hysteresis::OrderSlotState::Live {
                order_id: "ord_dn".to_string(),
                price: MicroUsdc(490_000),
                original_size: SharesMicro::from_raw(20 * core_types::ONE_SHARE_MICRO),
                remaining_size: SharesMicro::from_raw(20 * core_types::ONE_SHARE_MICRO),
            },
        );
        harness_flat.publish_quote(make_proposal(3, 125_000));
        let t_after = actor_flat.step(3_000_000, 0).unwrap().unwrap();
        assert!(matches!(t_after.action_up, OrderAction::Cancel { .. }));
        assert!(matches!(t_after.action_dn, OrderAction::Cancel { .. }));

        // 4. Past cutoff with non-dust inventory (q = +15sh UP): UP suppressed, DN hedge active!
        let (mut actor_inv, harness_inv, _p_inv, mut r_inv) = make_actor();
        harness_inv.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_up: SharesMicro::from_raw(15 * core_types::ONE_SHARE_MICRO),
            unhedged_cost_up_micro: MicroUsdc(7_200_000),
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });
        harness_inv.publish_quote(make_proposal(1, 130_000));
        let t_hedge = actor_inv.step(1_000_000, 0).unwrap().unwrap();
        assert_eq!(t_hedge.action_up, OrderAction::Hold);
        assert_eq!(
            t_hedge.action_dn,
            OrderAction::SubmitNew {
                outcome: Outcome::Down,
                price: MicroUsdc(490_000),
                size: SharesMicro::from_raw(15 * core_types::ONE_SHARE_MICRO),
            }
        );
        assert!(r_inv.try_recv().is_ok());

        // 5. Past cutoff with dust inventory (q = +2sh < 5sh): reducing leg still allowed to repair dust!
        let (mut actor_dust, harness_dust, _p_dust, _r_dust) = make_actor();
        harness_dust.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_up: SharesMicro::from_raw(2 * core_types::ONE_SHARE_MICRO),
            unhedged_cost_up_micro: MicroUsdc(960_000),
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });
        harness_dust.publish_quote(make_proposal(1, 130_000));
        let t_dust = actor_dust.step(1_000_000, 0).unwrap().unwrap();
        assert_eq!(t_dust.action_up, OrderAction::Hold);
        assert_eq!(
            t_dust.action_dn,
            OrderAction::SubmitNew {
                outcome: Outcome::Down,
                price: MicroUsdc(490_000),
                size: SharesMicro::from_raw(5 * core_types::ONE_SHARE_MICRO),
            }
        );

        // 6. MandatoryFlatten (tau=25s) still emits FlattenFak even when entry cutoff is 120s.
        let (mut actor_flat_end, harness_flat_end, mut p_end, _r_end) = make_actor();
        harness_flat_end.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_up: SharesMicro::from_raw(15 * core_types::ONE_SHARE_MICRO),
            unhedged_cost_up_micro: MicroUsdc(7_200_000),
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });
        harness_flat_end.publish_quote(make_proposal(1, 275_000));
        let t_flatten = actor_flat_end.step(1_000_000, 0).unwrap().unwrap();
        assert_eq!(t_flatten.phase, EpochPhase::MandatoryFlatten);
        assert!(matches!(
            t_flatten.flatten_action,
            FlattenAction::FlattenFak {
                outcome: Outcome::Down,
                ..
            }
        ));
        assert!(matches!(
            p_end.try_recv().unwrap(),
            ExecutionCommand::ExecuteFlattenFak { .. }
        ));
    }

    #[test]
    fn entry_toxicity_gate_respects_admit_vs_cancel_and_nonflat_exemption() {
        let build = || {
            let (harness, p_rx, r_rx) = ActorPipelineHarness::new(16, 16);
            let engine = DollarNotionalRiskEngine::new(RiskConfig::default()).unwrap();
            let hysteresis = HysteresisGate::new(HysteresisConfig::default()).unwrap();
            let lifecycle = EpochLifecycleController::new(LifecycleConfig::default()).unwrap();
            let breakers = CircuitBreakers::new(BreakerConfig::default(), MicroUsdc(10_000), 0);
            let actor = RiskActor::new(
                harness.clone(),
                engine,
                hysteresis,
                lifecycle,
                breakers,
                FaultInjection::None,
            );
            (actor, harness, p_rx, r_rx)
        };

        let make_prop = |toxic_up: bool, cancel_resting: bool| QuoteProposal {
            seq: 1,
            now_ms: 100_000,
            expiry_ms: 300_000,
            tick_size_micro: MicroUsdc(10_000),
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(480_000)),
                bid_dn: Some(MicroUsdc(490_000)),
                pair_cost_micro: Some(MicroUsdc(970_000)),
                gross_margin_bps: Some(300),
            },
            bid_up_raw: 0.48,
            bid_dn_raw: 0.49,
            best_bid_up: Some(MicroUsdc(470_000)),
            best_ask_up: Some(MicroUsdc(500_000)),
            best_bid_dn: Some(MicroUsdc(480_000)),
            best_ask_dn: Some(MicroUsdc(510_000)),
            entry_toxic_up: toxic_up,
            entry_toxic_dn: false,
            entry_toxic_cancel_resting: cancel_resting,
            ..Default::default()
        };

        // 1. Flat + admit mode (cancel_resting=false): Idle UP is suppressed, DN submits.
        let (mut a1, h1, _, _) = build();
        h1.publish_registry_snapshot(OrderRegistrySnapshot {
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });
        h1.publish_quote(make_prop(true, false));
        let t1 = a1.step(1_000_000, 0).unwrap().unwrap();
        assert_eq!(t1.action_up, OrderAction::Hold);
        assert!(matches!(t1.action_dn, OrderAction::SubmitNew { .. }));

        // 2. Flat + Live UP + admit mode: UP stays Live (Hold), not canceled.
        a1.hysteresis.set_state(
            Outcome::Up,
            OrderSlotState::Live {
                order_id: "up_1".to_string(),
                price: MicroUsdc(480_000),
                original_size: SharesMicro::from_raw(20 * core_types::ONE_SHARE_MICRO),
                remaining_size: SharesMicro::from_raw(20 * core_types::ONE_SHARE_MICRO),
            },
        );
        h1.publish_quote(make_prop(true, false));
        let t2 = a1.step(2_000_000, 0).unwrap().unwrap();
        assert_eq!(t2.action_up, OrderAction::Hold);

        // 3. Flat + Live UP + admit-cancel mode: UP cancels via RiskSuppressed.
        h1.publish_quote(make_prop(true, true));
        let t3 = a1.step(3_000_000, 0).unwrap().unwrap();
        assert_eq!(
            t3.action_up,
            OrderAction::Cancel {
                outcome: Outcome::Up,
                order_id: "up_1".to_string(),
                reason: CancelReason::RiskSuppressed,
            }
        );

        // 4. Non-flat (long 20 DN) + toxic UP + admit-cancel mode: UP is reducing leg -> NOT blocked!
        let (mut a4, h4, _, _) = build();
        h4.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_dn: SharesMicro::from_raw(20 * core_types::ONE_SHARE_MICRO),
            unhedged_cost_dn_micro: MicroUsdc(9_800_000),
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });
        h4.publish_quote(make_prop(true, true));
        let t4 = a4.step(1_000_000, 0).unwrap().unwrap();
        assert!(matches!(t4.action_up, OrderAction::SubmitNew { .. }));
    }

    #[test]
    fn entry_toxicity_gate_respects_dust_flat_tolerance() {
        let build = || {
            let (harness, p_rx, r_rx) = ActorPipelineHarness::new(16, 16);
            let engine = DollarNotionalRiskEngine::new(RiskConfig::default()).unwrap();
            let hysteresis = HysteresisGate::new(HysteresisConfig::default()).unwrap();
            let lifecycle = EpochLifecycleController::new(LifecycleConfig::default()).unwrap();
            let breakers = CircuitBreakers::new(BreakerConfig::default(), MicroUsdc(10_000), 0);
            let actor = RiskActor::new(
                harness.clone(),
                engine,
                hysteresis,
                lifecycle,
                breakers,
                FaultInjection::None,
            );
            (actor, harness, p_rx, r_rx)
        };
        let make_prop = |tol_micro: u64| QuoteProposal {
            seq: 1,
            now_ms: 100_000,
            expiry_ms: 300_000,
            tick_size_micro: MicroUsdc(10_000),
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(480_000)),
                bid_dn: Some(MicroUsdc(490_000)),
                pair_cost_micro: Some(MicroUsdc(970_000)),
                gross_margin_bps: Some(300),
            },
            bid_up_raw: 0.48,
            bid_dn_raw: 0.49,
            best_bid_up: Some(MicroUsdc(470_000)),
            best_ask_up: Some(MicroUsdc(510_000)),
            best_bid_dn: Some(MicroUsdc(480_000)),
            best_ask_dn: Some(MicroUsdc(510_000)),
            entry_toxic_up: true,
            entry_toxic_dn: false,
            entry_toxic_cancel_resting: true,
            entry_toxic_flat_tol_micro: tol_micro,
            ..Default::default()
        };

        // 1. 0.01sh imbalance with tol=0 -> NOT flat -> gate bypassed -> UP submits.
        let (mut a1, h1, _, _) = build();
        h1.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_up: SharesMicro::from_raw(10_000),
            unhedged_cost_up_micro: MicroUsdc(4_800),
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });
        h1.publish_quote(make_prop(0));
        let t1 = a1.step(1_000_000, 0).unwrap().unwrap();
        assert!(matches!(t1.action_up, OrderAction::SubmitNew { .. }));

        // 2. 0.01sh imbalance with tol=1.0sh -> treated as flat -> toxic UP blocked.
        let (mut a2, h2, _, _) = build();
        h2.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_up: SharesMicro::from_raw(10_000),
            unhedged_cost_up_micro: MicroUsdc(4_800),
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });
        h2.publish_quote(make_prop(core_types::ONE_SHARE_MICRO));
        let t2 = a2.step(1_000_000, 0).unwrap().unwrap();
        assert_eq!(t2.action_up, OrderAction::Hold);

        // 3. 1.0sh imbalance with tol=1.0sh (strict `<`) -> NOT flat -> gate bypassed.
        let (mut a3, h3, _, _) = build();
        h3.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_up: SharesMicro::from_raw(core_types::ONE_SHARE_MICRO),
            unhedged_cost_up_micro: MicroUsdc(480_000),
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });
        h3.publish_quote(make_prop(core_types::ONE_SHARE_MICRO));
        let t3 = a3.step(1_000_000, 0).unwrap().unwrap();
        assert!(matches!(t3.action_up, OrderAction::SubmitNew { .. }));
    }

    #[test]
    fn organic_feed_staleness_disconnect_and_recovery_without_fault_injection() {
        let (harness, mut priority_rx, _routine_rx) = ActorPipelineHarness::new(16, 16);
        let engine = DollarNotionalRiskEngine::new(RiskConfig::default()).unwrap();
        let hysteresis = HysteresisGate::new(HysteresisConfig::default()).unwrap();
        let lifecycle = EpochLifecycleController::new(LifecycleConfig::default()).unwrap();
        let breakers = CircuitBreakers::new(BreakerConfig::default(), MicroUsdc(10_000), 0);

        let mut actor = RiskActor::new(
            harness.clone(),
            engine,
            hysteresis,
            lifecycle,
            breakers,
            FaultInjection::None,
        );
        harness.publish_registry_snapshot(OrderRegistrySnapshot {
            available_usdc_micro: MicroUsdc(100_000_000),
            ..Default::default()
        });
        harness.publish_quote(QuoteProposal {
            seq: 1,
            now_ms: 100_000,
            expiry_ms: 300_000,
            tick_size_micro: MicroUsdc(10_000),
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(480_000)),
                bid_dn: Some(MicroUsdc(490_000)),
                pair_cost_micro: Some(MicroUsdc(970_000)),
                gross_margin_bps: Some(300),
            },
            bid_up_raw: 0.48,
            bid_dn_raw: 0.49,
            best_bid_up: Some(MicroUsdc(470_000)),
            best_ask_up: Some(MicroUsdc(500_000)),
            best_bid_dn: Some(MicroUsdc(480_000)),
            best_ask_dn: Some(MicroUsdc(510_000)),
            ..Default::default()
        });

        // Healthy within thresholds -> ArmActive
        actor.record_poly_heartbeat(1_000_000_000);
        actor.record_binance_heartbeat(1_000_000_000);
        let tr_ok = actor.step(1_500_000_000, 0).unwrap().unwrap();
        assert_eq!(tr_ok.breaker, BreakerStatus::ArmActive);

        // No heartbeats for >2s on Binance -> organically trips BinanceFeedStale & emits CancelAll!
        let tr_bin_stale = actor.step(3_100_000_000, 0).unwrap().unwrap();
        assert_eq!(
            tr_bin_stale.breaker,
            BreakerStatus::Tripped {
                reason: crate::breakers::BreakerReason::BinanceFeedStale,
            }
        );
        assert!(matches!(
            priority_rx.try_recv().unwrap(),
            ExecutionCommand::CancelAll { .. }
        ));

        // Explicit disconnect trips immediately, and recovery restores ArmActive
        actor.record_poly_heartbeat(3_100_000_000);
        actor.record_binance_heartbeat(3_100_000_000);
        actor.on_feed_disconnected(TrackedFeed::Polymarket, 3_200_000_000);
        let tr_disc = actor.step(3_250_000_000, 0).unwrap().unwrap();
        assert_eq!(
            tr_disc.breaker,
            BreakerStatus::Tripped {
                reason: crate::breakers::BreakerReason::PolymarketFeedDisconnected,
            }
        );
        assert!(matches!(
            priority_rx.try_recv().unwrap(),
            ExecutionCommand::CancelAll { .. }
        ));

        actor.on_feed_ready(TrackedFeed::Polymarket, 3_400_000_000);
        let tr_rec = actor.step(3_450_000_000, 0).unwrap().unwrap();
        assert_eq!(tr_rec.breaker, BreakerStatus::ArmActive);
    }

    fn make_px_actor(
        px_cfg: Option<ProfitableCrossConfig>,
    ) -> (
        ActorPipelineHarness,
        mpsc::Receiver<ExecutionCommand>,
        mpsc::Receiver<ExecutionCommand>,
        RiskActor,
    ) {
        let (harness, priority_rx, routine_rx) = ActorPipelineHarness::new(16, 16);
        let engine = DollarNotionalRiskEngine::new(RiskConfig::default()).unwrap();
        let hysteresis = HysteresisGate::new(HysteresisConfig::default()).unwrap();
        let lifecycle = EpochLifecycleController::new(LifecycleConfig::default()).unwrap();
        let breakers = CircuitBreakers::new(BreakerConfig::default(), MicroUsdc(10_000), 0);
        let actor = RiskActor::new(
            harness.clone(),
            engine,
            hysteresis,
            lifecycle,
            breakers,
            FaultInjection::None,
        )
        .with_feed_health_mode(FeedHealthMode::SyntheticFallback)
        .with_profitable_cross_config(px_cfg)
        .unwrap();
        (harness, priority_rx, routine_rx, actor)
    }

    #[test]
    fn profitable_cross_disabled_by_default_emits_normal_crosses_book_cancel() {
        let (harness, mut priority_rx, _routine_rx, mut actor) = make_px_actor(None);
        actor.hysteresis_mut().on_place_ack(
            Outcome::Down,
            "dn_1".into(),
            MicroUsdc(560_000),
            SharesMicro(20_000_000),
        );
        harness.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_up: SharesMicro(20_000_000),
            unhedged_cost_up_micro: MicroUsdc(7_000_000), // $0.35 avg
            available_usdc_micro: MicroUsdc(50_000_000),
            ..Default::default()
        });
        harness.publish_quote(QuoteProposal {
            seq: 1,
            now_ms: 100_000,
            expiry_ms: 300_000,
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(350_000)),
                bid_dn: Some(MicroUsdc(550_000)),
                pair_cost_micro: Some(MicroUsdc(900_000)),
                gross_margin_bps: Some(1000),
            },
            best_bid_up: Some(MicroUsdc(430_000)),
            best_ask_up: Some(MicroUsdc(450_000)),
            best_bid_dn: Some(MicroUsdc(540_000)),
            best_ask_dn: Some(MicroUsdc(560_000)),
            post_only_crossed_ask_dn: true,
            ..Default::default()
        });

        let tr = actor.step(1_000_000_000, 0).unwrap().unwrap();
        assert_eq!(tr.flatten_action, FlattenAction::None);
        assert!(matches!(
            tr.action_dn,
            OrderAction::Cancel {
                reason: CancelReason::CrossesBook,
                ..
            }
        ));
        assert!(matches!(
            priority_rx.try_recv().unwrap(),
            ExecutionCommand::Cancel {
                reason: CancelReason::CrossesBook,
                ..
            }
        ));
    }

    #[test]
    fn profitable_cross_on_crosses_book_triggers_on_live_or_proposal_and_suppresses_routine() {
        let cfg = ProfitableCrossConfig {
            mode: ProfitableCrossMode::OnCrossesBook,
            min_net_edge_micro: 20_000,
            cooldown_ms: DEFAULT_PROFIT_CROSS_COOLDOWN_MS,
            max_tau_secs: None,
        };
        let (harness, mut priority_rx, mut routine_rx, mut actor) = make_px_actor(Some(cfg));

        // 1. Passive bid sits strictly below opp_ask and post_only_crossed_ask_dn=false -> does NOT fire.
        harness.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_up: SharesMicro(20_000_000),
            unhedged_cost_up_micro: MicroUsdc(4_400_000), // $0.22 avg
            available_usdc_micro: MicroUsdc(50_000_000),
            ..Default::default()
        });
        harness.publish_quote(QuoteProposal {
            seq: 1,
            now_ms: 100_000,
            expiry_ms: 300_000,
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(250_000)),
                bid_dn: Some(MicroUsdc(680_000)),
                pair_cost_micro: Some(MicroUsdc(930_000)),
                gross_margin_bps: Some(700),
            },
            best_bid_up: Some(MicroUsdc(290_000)),
            best_ask_up: Some(MicroUsdc(300_000)),
            best_bid_dn: Some(MicroUsdc(680_000)),
            best_ask_dn: Some(MicroUsdc(700_000)),
            post_only_crossed_ask_dn: false,
            ..Default::default()
        });
        let tr1 = actor.step(1_000_000_000, 0).unwrap().unwrap();
        assert_eq!(tr1.flatten_action, FlattenAction::None);
        assert!(priority_rx.try_recv().is_err());
        assert!(routine_rx.try_recv().is_ok());
        while routine_rx.try_recv().is_ok() {}

        // 2. Now post_only_crossed_ask_dn=true ($0.35 + $0.56 + $0.0123 fee = $0.9223 -> +$0.0777 >= $0.02) -> fires!
        harness.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_up: SharesMicro(20_000_000),
            unhedged_cost_up_micro: MicroUsdc(7_000_000), // $0.35 avg
            available_usdc_micro: MicroUsdc(50_000_000),
            ..Default::default()
        });
        harness.publish_quote(QuoteProposal {
            seq: 2,
            now_ms: 100_100,
            expiry_ms: 300_000,
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(430_000)),
                bid_dn: Some(MicroUsdc(550_000)),
                pair_cost_micro: Some(MicroUsdc(980_000)),
                gross_margin_bps: Some(200),
            },
            best_bid_up: Some(MicroUsdc(430_000)),
            best_ask_up: Some(MicroUsdc(450_000)),
            best_bid_dn: Some(MicroUsdc(540_000)),
            best_ask_dn: Some(MicroUsdc(560_000)),
            post_only_crossed_ask_dn: true,
            ..Default::default()
        });
        let tr2 = actor.step(1_100_000_000, 0).unwrap().unwrap();
        assert_eq!(
            tr2.flatten_action,
            FlattenAction::FlattenFak {
                outcome: Outcome::Down,
                price: MicroUsdc(560_000),
                size: SharesMicro(20_000_000),
            }
        );
        assert_eq!(tr2.action_up, OrderAction::Hold);
        assert_eq!(tr2.action_dn, OrderAction::Hold);
        assert!(tr2.flatten_in_flight);
        assert!(matches!(
            priority_rx.try_recv().unwrap(),
            ExecutionCommand::ExecuteFlattenFak {
                outcome: Outcome::Down,
                price: MicroUsdc(560_000),
                size: SharesMicro(20_000_000),
                ref reason,
            } if reason.starts_with("ProfitableCrossHedge(")
        ));
        assert!(routine_rx.try_recv().is_err());

        // 3. Subsequent tick while in flight continues suppressing routine quoting (no double-fill).
        harness.publish_quote(QuoteProposal {
            seq: 3,
            now_ms: 100_150,
            expiry_ms: 300_000,
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(430_000)),
                bid_dn: Some(MicroUsdc(550_000)),
                pair_cost_micro: Some(MicroUsdc(980_000)),
                gross_margin_bps: Some(200),
            },
            best_bid_up: Some(MicroUsdc(430_000)),
            best_ask_up: Some(MicroUsdc(450_000)),
            best_bid_dn: Some(MicroUsdc(540_000)),
            best_ask_dn: Some(MicroUsdc(560_000)),
            post_only_crossed_ask_dn: true,
            ..Default::default()
        });
        let tr3 = actor.step(1_150_000_000, 0).unwrap().unwrap();
        assert_eq!(tr3.flatten_action, FlattenAction::None);
        assert_eq!(tr3.action_up, OrderAction::Hold);
        assert_eq!(tr3.action_dn, OrderAction::Hold);
        assert!(priority_rx.try_recv().is_err());
        assert!(routine_rx.try_recv().is_err());
    }

    #[test]
    fn profitable_cross_always_mode_and_fee_edge_floor_sanity() {
        // Test Dec 01-02 case 1796180400: $0.24 Leg-1 + $0.73 opp_ask + $0.00986 fee (= $0.00986 -> 9860 micro)
        // All-in = 240_000 + 730_000 + 9_860 = 979_860 -> net_edge = 20_140 (passes 2c, fails 4c).
        let snap = OrderRegistrySnapshot {
            unhedged_up: SharesMicro(20_000_000),
            unhedged_cost_up_micro: MicroUsdc(4_800_000), // $0.24
            ..Default::default()
        };
        let cfg_2c = ProfitableCrossConfig {
            mode: ProfitableCrossMode::Always,
            min_net_edge_micro: 20_000,
            cooldown_ms: 500,
            max_tau_secs: None,
        };
        let cfg_4c = ProfitableCrossConfig {
            mode: ProfitableCrossMode::Always,
            min_net_edge_micro: 40_000,
            cooldown_ms: 500,
            max_tau_secs: None,
        };
        let cand_2c = evaluate_profitable_cross(
            cfg_2c,
            EpochPhase::ActiveQuoting,
            200,
            &snap,
            5_000_000,
            50_000,
            Some(MicroUsdc(270_000)),
            Some(MicroUsdc(730_000)),
            None,
            None,
            false,
            false,
        )
        .unwrap();
        assert_eq!(cand_2c.outcome, Outcome::Down);
        assert_eq!(cand_2c.fee_1sh_micro, 9_860);
        assert_eq!(cand_2c.net_edge_micro, 20_140);

        assert!(
            evaluate_profitable_cross(
                cfg_4c,
                EpochPhase::ActiveQuoting,
                200,
                &snap,
                5_000_000,
                50_000,
                Some(MicroUsdc(270_000)),
                Some(MicroUsdc(730_000)),
                None,
                None,
                false,
                false,
            )
            .is_none()
        );

        // Dust guard (< 5sh): 4sh unhedged -> None
        let dust_snap = OrderRegistrySnapshot {
            unhedged_up: SharesMicro(4_000_000),
            unhedged_cost_up_micro: MicroUsdc(960_000),
            ..Default::default()
        };
        assert!(
            evaluate_profitable_cross(
                cfg_2c,
                EpochPhase::ActiveQuoting,
                200,
                &dust_snap,
                5_000_000,
                50_000,
                Some(MicroUsdc(270_000)),
                Some(MicroUsdc(730_000)),
                None,
                None,
                false,
                false,
            )
            .is_none()
        );
    }

    #[test]
    fn profitable_cross_cooldown_and_precedence_guards() {
        let cfg = ProfitableCrossConfig {
            mode: ProfitableCrossMode::Always,
            min_net_edge_micro: 20_000,
            cooldown_ms: 500,
            max_tau_secs: None,
        };
        let (harness, mut priority_rx, _routine_rx, mut actor) = make_px_actor(Some(cfg));
        harness.publish_registry_snapshot(OrderRegistrySnapshot {
            unhedged_up: SharesMicro(20_000_000),
            unhedged_cost_up_micro: MicroUsdc(4_400_000), // $0.22
            available_usdc_micro: MicroUsdc(50_000_000),
            ..Default::default()
        });

        // Arm unfilled cooldown at t=100_000 -> blocked until 100_500.
        actor.on_profit_cross_unfilled(100_000);
        harness.publish_quote(QuoteProposal {
            seq: 1,
            now_ms: 100_400,
            expiry_ms: 300_000,
            best_ask_dn: Some(MicroUsdc(700_000)),
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(250_000)),
                bid_dn: Some(MicroUsdc(680_000)),
                pair_cost_micro: Some(MicroUsdc(930_000)),
                gross_margin_bps: Some(700),
            },
            ..Default::default()
        });
        let tr_cd = actor.step(1_400_000_000, 0).unwrap().unwrap();
        assert_eq!(tr_cd.flatten_action, FlattenAction::None);

        // At t=100_500 cooldown expires -> fires!
        harness.publish_quote(QuoteProposal {
            seq: 2,
            now_ms: 100_500,
            expiry_ms: 300_000,
            best_ask_dn: Some(MicroUsdc(700_000)),
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(250_000)),
                bid_dn: Some(MicroUsdc(680_000)),
                pair_cost_micro: Some(MicroUsdc(930_000)),
                gross_margin_bps: Some(700),
            },
            ..Default::default()
        });
        let tr_ok = actor.step(1_500_000_000, 0).unwrap().unwrap();
        assert!(matches!(
            tr_ok.flatten_action,
            FlattenAction::FlattenFak { .. }
        ));
        assert!(matches!(
            priority_rx.try_recv().unwrap(),
            ExecutionCommand::ExecuteFlattenFak { .. }
        ));

        // Epoch rollover clears in-flight & cooldown.
        actor.on_profit_cross_unfilled(100_500);
        actor.reset_for_new_epoch(MicroUsdc(10_000), 1_600_000_000);
        assert!(!actor.flatten_in_flight());
        assert!(actor.profit_cross_cooldown_until_ms.is_none());

        // MandatoryFlatten (tau = 20s) takes precedence over profitable cross.
        harness.publish_quote(QuoteProposal {
            seq: 3,
            now_ms: 580_000,
            expiry_ms: 600_000,
            best_ask_dn: Some(MicroUsdc(700_000)),
            ..Default::default()
        });
        let tr_mf = actor.step(1_700_000_000, 0).unwrap().unwrap();
        assert_eq!(tr_mf.phase, EpochPhase::MandatoryFlatten);
        assert!(matches!(
            priority_rx.try_recv().unwrap(),
            ExecutionCommand::ExecuteFlattenFak { ref reason, .. } if !reason.starts_with("ProfitableCrossHedge")
        ));
    }

    #[test]
    fn profitable_cross_max_tau_secs_gates_early_ticks_and_allows_late_ticks() {
        for bad_tau in [0_u64, 301_u64] {
            let bad = ProfitableCrossConfig {
                mode: ProfitableCrossMode::OnCrossesBook,
                min_net_edge_micro: 20_000,
                cooldown_ms: 500,
                max_tau_secs: Some(bad_tau),
            };
            assert!(bad.validate().is_err(), "expected error for tau={bad_tau}");
        }
        for good_tau in [1_u64, 60_u64, 300_u64] {
            let good = ProfitableCrossConfig {
                mode: ProfitableCrossMode::OnCrossesBook,
                min_net_edge_micro: 20_000,
                cooldown_ms: 500,
                max_tau_secs: Some(good_tau),
            };
            assert!(good.validate().is_ok(), "expected ok for tau={good_tau}");
        }

        let snap = OrderRegistrySnapshot {
            unhedged_up: SharesMicro(20_000_000),
            unhedged_cost_up_micro: MicroUsdc(7_000_000), // $0.35 avg
            available_usdc_micro: MicroUsdc(50_000_000),
            ..Default::default()
        };
        let cfg_90 = ProfitableCrossConfig {
            mode: ProfitableCrossMode::Always,
            min_net_edge_micro: 20_000,
            cooldown_ms: 500,
            max_tau_secs: Some(90),
        };
        assert!(
            evaluate_profitable_cross(
                cfg_90,
                EpochPhase::ActiveQuoting,
                91,
                &snap,
                5_000_000,
                50_000,
                Some(MicroUsdc(450_000)),
                Some(MicroUsdc(560_000)),
                None,
                None,
                false,
                false,
            )
            .is_none()
        );
        assert!(
            evaluate_profitable_cross(
                cfg_90,
                EpochPhase::ActiveQuoting,
                90,
                &snap,
                5_000_000,
                50_000,
                Some(MicroUsdc(450_000)),
                Some(MicroUsdc(560_000)),
                None,
                None,
                false,
                false,
            )
            .is_some()
        );
        assert!(
            evaluate_profitable_cross(
                cfg_90,
                EpochPhase::ActiveQuoting,
                45,
                &snap,
                5_000_000,
                50_000,
                Some(MicroUsdc(450_000)),
                Some(MicroUsdc(560_000)),
                None,
                None,
                false,
                false,
            )
            .is_some()
        );

        let cfg_60 = ProfitableCrossConfig {
            mode: ProfitableCrossMode::OnCrossesBook,
            min_net_edge_micro: 20_000,
            cooldown_ms: 500,
            max_tau_secs: Some(60),
        };
        let (harness, mut priority_rx, mut routine_rx, mut actor) = make_px_actor(Some(cfg_60));
        harness.publish_registry_snapshot(snap);

        // tau = 70s (> 60s) -> gated out, does not fire.
        harness.publish_quote(QuoteProposal {
            seq: 1,
            now_ms: 230_000,
            expiry_ms: 300_000,
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(430_000)),
                bid_dn: Some(MicroUsdc(550_000)),
                pair_cost_micro: Some(MicroUsdc(980_000)),
                gross_margin_bps: Some(200),
            },
            best_bid_up: Some(MicroUsdc(430_000)),
            best_ask_up: Some(MicroUsdc(450_000)),
            best_bid_dn: Some(MicroUsdc(540_000)),
            best_ask_dn: Some(MicroUsdc(560_000)),
            post_only_crossed_ask_dn: true,
            ..Default::default()
        });
        let tr_early = actor.step(1_000_000_000, 0).unwrap().unwrap();
        assert_eq!(tr_early.flatten_action, FlattenAction::None);
        assert!(priority_rx.try_recv().is_err());
        while routine_rx.try_recv().is_ok() {}

        // tau = 60s (<= 60s) -> fires with tau=60 in reason!
        harness.publish_quote(QuoteProposal {
            seq: 2,
            now_ms: 240_000,
            expiry_ms: 300_000,
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(430_000)),
                bid_dn: Some(MicroUsdc(550_000)),
                pair_cost_micro: Some(MicroUsdc(980_000)),
                gross_margin_bps: Some(200),
            },
            best_bid_up: Some(MicroUsdc(430_000)),
            best_ask_up: Some(MicroUsdc(450_000)),
            best_bid_dn: Some(MicroUsdc(540_000)),
            best_ask_dn: Some(MicroUsdc(560_000)),
            post_only_crossed_ask_dn: true,
            ..Default::default()
        });
        let tr_late = actor.step(1_100_000_000, 0).unwrap().unwrap();
        assert!(matches!(
            tr_late.flatten_action,
            FlattenAction::FlattenFak {
                outcome: Outcome::Down,
                price: MicroUsdc(560_000),
                size: SharesMicro(20_000_000),
            }
        ));
        assert!(matches!(
            priority_rx.try_recv().unwrap(),
            ExecutionCommand::ExecuteFlattenFak { ref reason, .. }
                if reason.starts_with("ProfitableCrossHedge(") && reason.contains("tau=60)")
        ));
        assert!(routine_rx.try_recv().is_err());
    }
}
