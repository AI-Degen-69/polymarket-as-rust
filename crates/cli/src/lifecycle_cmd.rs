use std::collections::VecDeque;
use std::error::Error;
use std::fs::File;
use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

use core_types::{
    BookLevel, ClockOffsetEstimator, EngineConfig, FeeSchedule, FixedBook, HighResTimerGuard,
    JsonlWriter, LatencyTracker, MarketDescriptor, MicroUsdc, MonotonicClock, ONE_DOLLAR_MICRO,
    ONE_SHARE_MICRO, OrderSide, Outcome, SharesMicro, SignedSharesMicro,
};
use feeds::{
    BinanceSpotEvent, BookMaintainer, DEFAULT_RING_CAPACITY, DepthLookup, FeedHealthEvent, FeedId,
    GammaDiscoveryClient, OracleTwapEvent, PolyMarketEvent,
};
use math_engine::{
    CostContext, MathPipeline, MathPipelineConfig, PipelineInput, QuoteOutput, SuppressionReason,
};
use paper_sim::{
    BrokerAckEvent, FifoBrokerConfig, FifoPaperBroker, MergeEvent, NewOrderParams, PaperLedger,
    QueueDepthState, SimFill, SimOrderStatus, SimTelemetry, TrajectorySnapshot,
};
use risk_lifecycle::{
    ActorPipelineHarness, ActorSupervisor, BreakerConfig, BreakerReason, BreakerStatus,
    CancelReason, CircuitBreakers, CorePinning, DeficitHedgeOverrideLatch,
    DollarNotionalRiskEngine, EpochLifecycleController, EpochPhase, ExecutionCommand,
    FaultInjection, FeedHealthMode, FlattenAction, HysteresisConfig, HysteresisGate, KellySizer,
    LifecycleConfig, OrderAction, OrderRegistrySnapshot, OrderSlotState, QuoteProposal, RiskActor,
    RiskActorTrace, RiskConfig, RiskTier, TrackedFeed, price_adjusted_base_shares,
};
use rtrb::RingBuffer;
use tokio::sync::{mpsc, oneshot};

use crate::experiment_manifest::{
    ActiveManifestReceipt, ManifestBuildContext, ensure_run_output_available,
    write_finalization_sidecar, write_run_manifest_sidecar,
};
use crate::feeds_cmd::{parse_duration_arg, shutdown_actors, spawn_actors};
use crate::feeds_report::{RawJsonlEnvelope, ReplayPolyEvent};
use crate::lifecycle_report::{
    CancelAllRecord, CandidateGateHeaderConfig, EntryGateEvent, EntryGateLegSnapshot,
    EntryGateStepSnapshot, FillTelemetryMeta, LifecycleDisplayMode, LifecycleHeaderInfo,
    LifecycleReportStats, LifecycleStepRow, LifecycleStreamReporter, MergeProvenance,
    OrderActionTelemetry, OrderLifecycleEvent, SuppressionContext, WindowEndEvent, fmt_usd_full,
    format_kv_line, format_section_banner, print_breaker_trip, print_epoch_banner,
    print_epoch_rollover, print_lifecycle_fill, print_lifecycle_flatten, print_lifecycle_header,
    print_lifecycle_merge, print_lifecycle_summary, print_phase_transition,
    print_stream_column_header, print_tier_transition, record_breaker_jsonl,
    record_cancel_all_jsonl, record_entry_gate_jsonl, record_epoch_rollover_jsonl,
    record_lifecycle_fill_jsonl, record_lifecycle_flatten_jsonl,
    record_lifecycle_flatten_unfilled_jsonl, record_lifecycle_merge_jsonl,
    record_lifecycle_summary_jsonl, record_order_action_jsonl, record_order_lifecycle_jsonl,
    record_phase_transition_jsonl, record_risk_tier_jsonl, record_window_end_jsonl,
};
use crate::theme::{self, Badge, Theme};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum LifecycleSourceMode {
    Live,
    SimEpoch,
    Replay,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum CliFaultMode {
    None,
    Stale,
    Tier4,
    TickChange,
    Disconnect,
}

impl From<CliFaultMode> for FaultInjection {
    fn from(mode: CliFaultMode) -> Self {
        match mode {
            CliFaultMode::None => FaultInjection::None,
            CliFaultMode::Stale => FaultInjection::StalePoly,
            CliFaultMode::Tier4 => FaultInjection::ForceTier4,
            CliFaultMode::TickChange => FaultInjection::TickChange,
            CliFaultMode::Disconnect => FaultInjection::StalePoly,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum ExpEntryToxicMode {
    Admit,
    AdmitCancel,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct EntryToxicityConfig {
    spread_threshold_micro: Option<u64>,
    usd_flow_threshold_micro: Option<u64>,
    flow_window_ms: u64,
    cancel_resting: bool,
    flat_tol_micro: u64,
}

impl EntryToxicityConfig {
    fn mode_str(self) -> &'static str {
        if self.cancel_resting {
            "admit-cancel"
        } else {
            "admit"
        }
    }
}

#[derive(Debug, Clone, Copy)]
struct EntryToxicityEval {
    evaluated: bool,
    activated: bool,
    spread_micro: Option<u64>,
    trailing_signed_flow_micro: i64,
    trailing_signed_usd_flow_micro: i64,
    eval_ts_ms: u64,
}

/// Replay-only trailing trade-flow and spread toxicity detector for flat Leg-1 admission.
#[derive(Debug, Clone)]
struct EntryToxicityTracker {
    config: EntryToxicityConfig,
    trades: VecDeque<(u64, Outcome, OrderSide, u64, u64)>,
}

impl EntryToxicityTracker {
    fn new(config: EntryToxicityConfig) -> Self {
        Self {
            config,
            trades: VecDeque::with_capacity(64),
        }
    }

    fn reset(&mut self) {
        self.trades.clear();
    }

    fn record_trade(
        &mut self,
        ts_ms: u64,
        outcome: Outcome,
        side: OrderSide,
        price_micro: u64,
        size_micro: u64,
    ) {
        if size_micro > 0 {
            self.trades
                .push_back((ts_ms, outcome, side, price_micro, size_micro));
        }
        self.prune(ts_ms);
    }

    fn prune(&mut self, now_ms: u64) {
        let cutoff = now_ms.saturating_sub(self.config.flow_window_ms);
        while let Some(&(ts, _, _, _, _)) = self.trades.front() {
            if ts < cutoff {
                self.trades.pop_front();
            } else {
                break;
            }
        }
    }

    fn flow_metrics_micro(&self, outcome: Outcome, now_ms: u64) -> (i128, i128) {
        let cutoff = now_ms.saturating_sub(self.config.flow_window_ms);
        let mut share_net: i128 = 0;
        let mut usd_pico_net: i128 = 0;
        for &(ts, tr_out, tr_side, price_micro, size_micro) in &self.trades {
            if ts < cutoff || ts > now_ms {
                continue;
            }
            let is_adverse = (tr_out == outcome && tr_side == OrderSide::Sell)
                || (tr_out != outcome && tr_side == OrderSide::Buy);
            let sign: i128 = if is_adverse { 1 } else { -1 };
            share_net += sign * i128::from(size_micro);
            usd_pico_net += sign * i128::from(price_micro) * i128::from(size_micro);
        }
        (share_net, usd_pico_net / i128::from(ONE_SHARE_MICRO))
    }

    #[cfg(test)]
    fn adverse_flow_micro(&self, outcome: Outcome, now_ms: u64) -> i128 {
        self.flow_metrics_micro(outcome, now_ms).0
    }

    #[cfg(test)]
    fn usd_adverse_flow_micro(&self, outcome: Outcome, now_ms: u64) -> i128 {
        self.flow_metrics_micro(outcome, now_ms).1
    }

    fn evaluate(
        &mut self,
        outcome: Outcome,
        now_ms: u64,
        book: &FixedBook<10>,
    ) -> EntryToxicityEval {
        self.prune(now_ms);
        let (raw_share_flow, raw_usd_flow) = self.flow_metrics_micro(outcome, now_ms);
        let flow = raw_share_flow.clamp(i128::from(i64::MIN), i128::from(i64::MAX)) as i64;
        let usd_flow = raw_usd_flow.clamp(i128::from(i64::MIN), i128::from(i64::MAX)) as i64;
        let (Some(bid), Some(ask)) = (book.best_bid(), book.best_ask()) else {
            return EntryToxicityEval {
                evaluated: false,
                activated: false,
                spread_micro: None,
                trailing_signed_flow_micro: flow,
                trailing_signed_usd_flow_micro: usd_flow,
                eval_ts_ms: now_ms,
            };
        };
        if ask.price <= bid.price {
            return EntryToxicityEval {
                evaluated: false,
                activated: false,
                spread_micro: None,
                trailing_signed_flow_micro: flow,
                trailing_signed_usd_flow_micro: usd_flow,
                eval_ts_ms: now_ms,
            };
        }
        let spread = ask.price.0.saturating_sub(bid.price.0);
        let spread_toxic = self
            .config
            .spread_threshold_micro
            .is_some_and(|thr| spread >= thr && raw_share_flow > 0);
        let usd_toxic = self
            .config
            .usd_flow_threshold_micro
            .is_some_and(|thr| raw_usd_flow > i128::from(thr));
        EntryToxicityEval {
            evaluated: true,
            activated: spread_toxic || usd_toxic,
            spread_micro: Some(spread),
            trailing_signed_flow_micro: flow,
            trailing_signed_usd_flow_micro: usd_flow,
            eval_ts_ms: now_ms,
        }
    }

    #[cfg(test)]
    fn is_toxic(&mut self, outcome: Outcome, now_ms: u64, book: &FixedBook<10>) -> bool {
        self.evaluate(outcome, now_ms, book).activated
    }
}

pub(crate) struct LifecycleArgs {
    pub(crate) source: LifecycleSourceMode,
    pub(crate) display: LifecycleDisplayMode,
    pub(crate) verbose_latency: bool,
    pub(crate) input: Option<PathBuf>,
    pub(crate) duration: String,
    pub(crate) allow_mid_window: bool,
    pub(crate) fast_forward: bool,
    pub(crate) fault: CliFaultMode,
    pub(crate) v_max: u64,
    pub(crate) base_size: u64,
    pub(crate) latency_ms: u64,
    pub(crate) queue_decay: paper_sim::QueueDecayPolicy,
    pub(crate) math: crate::MathOverrides,
    pub(crate) kelly: crate::KellyCliArgs,
    pub(crate) pinning: CorePinning,
    pub(crate) exp_entry_toxic_spread_micro: Option<u64>,
    pub(crate) exp_entry_toxic_usd_flow_micro: Option<u64>,
    pub(crate) exp_entry_toxic_flow_window_ms: u64,
    pub(crate) exp_entry_toxic_mode: ExpEntryToxicMode,
    pub(crate) exp_entry_toxic_flat_tol_micro: u64,
    pub(crate) exp_leg1_max_notional_micro: Option<u64>,
    pub(crate) exp_leg2_profit_cross_min_edge_micro: Option<u64>,
    pub(crate) exp_leg2_profit_cross_mode: risk_lifecycle::ProfitableCrossMode,
    pub(crate) exp_leg2_profit_cross_max_tau_secs: Option<u64>,
    pub(crate) candidate_id: Option<String>,
    pub(crate) jsonl: PathBuf,
}

/// One Pricing actor tick handed to the pinned Pricing OS thread.
struct PricingJob {
    seq: u64,
    now_ms: u64,
    expiry_ms: u64,
    tick_size_micro: MicroUsdc,
    fee_schedule: FeeSchedule,
    inventory_q: SignedSharesMicro,
    book_up: FixedBook<10>,
    book_dn: FixedBook<10>,
    spot_usd: Option<f64>,
    strike_usd: Option<f64>,
    active_bid_up: Option<MicroUsdc>,
    active_bid_dn: Option<MicroUsdc>,
    cost_context: CostContext,
    entry_toxic_up: bool,
    entry_toxic_dn: bool,
    entry_toxic_cancel_resting: bool,
    entry_toxic_flat_tol_micro: u64,
    spot_ticks: Vec<(u64, f64)>,
    up_trade_sizes: Vec<SharesMicro>,
    reset_epoch: bool,
    epoch_secs: Option<f64>,
}

struct PricingAck {
    quote: QuoteOutput,
    suppression_ctx: Option<SuppressionContext>,
    s_star: f64,
    r_i: f64,
    bid_up_raw: f64,
    twap_60s: Option<f64>,
    total_compute_ns: u64,
    error: Option<String>,
}

/// Feed-health state transition forwarded to `RiskActor`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum FeedHealthTransition {
    Connected,
    Ready,
    Disconnected,
    ResyncingRest,
    StaleTimeout,
}

/// Feedback applied to `RiskActor` / `HysteresisGate` from local FIFO broker & market events.
#[derive(Debug, Clone)]
enum RiskFeedback {
    OnPlaceAck {
        outcome: Outcome,
        order_id: String,
        price: MicroUsdc,
        size: SharesMicro,
    },
    OnCancelAck {
        outcome: Outcome,
    },
    OnFill {
        outcome: Outcome,
        order_id: String,
        filled_shares: SharesMicro,
    },
    PolyHeartbeat {
        mono_ns: u64,
    },
    BinanceHeartbeat {
        mono_ns: u64,
    },
    FeedHealth {
        feed: TrackedFeed,
        transition: FeedHealthTransition,
        mono_ns: u64,
    },
    ClearFlattenInFlight,
    ProfitCrossUnfilled {
        now_ms: u64,
    },
    TickSizeChange(MicroUsdc),
    AckTickSizeSync,
    ResetEpoch {
        new_tick_size: MicroUsdc,
        now_ns: u64,
    },
    UpdateRiskConfig(RiskConfig),
}

/// One Risk actor tick handed to the pinned Risk OS thread.
struct RiskJob {
    now_ns: u64,
    clock_offset_ms: i64,
    feedback: Vec<RiskFeedback>,
}

#[derive(Default)]
struct RiskAck {
    trace: Option<RiskActorTrace>,
    risk_ns: u64,
    error: Option<String>,
}

/// Pricing actor body executed on its dedicated (optionally pinned) OS thread.
fn pricing_actor_loop(
    mut pipeline: MathPipeline,
    harness: ActorPipelineHarness,
    mut jobs: mpsc::Receiver<(PricingJob, oneshot::Sender<PricingAck>)>,
    shutdown: Arc<AtomicBool>,
) {
    while let Some((job, ack)) = jobs.blocking_recv() {
        if shutdown.load(Ordering::Acquire) {
            break;
        }
        if job.reset_epoch {
            pipeline.reset_epoch();
        }
        if let Some(secs) = job.epoch_secs {
            let _ = pipeline.set_epoch_secs(secs);
        }
        for (ts_ms, spot) in &job.spot_ticks {
            let _ = pipeline.on_binance_spot(*ts_ms, *spot, job.strike_usd, job.expiry_ms);
        }
        for trade_size in &job.up_trade_sizes {
            pipeline.on_poly_trade(Outcome::Up, *trade_size);
        }
        let input = PipelineInput {
            now_ms: job.now_ms,
            expiry_ms: job.expiry_ms,
            tick_size_micro: job.tick_size_micro,
            fee_schedule: job.fee_schedule,
            inventory_q: job.inventory_q,
            book_up: &job.book_up,
            book_dn: &job.book_dn,
            spot_usd: job.spot_usd,
            strike_usd: job.strike_usd,
            active_bid_up: job.active_bid_up,
            active_bid_dn: job.active_bid_dn,
            cost_context: job.cost_context,
        };

        let reply = match pipeline.evaluate(&input) {
            Ok(trace) => {
                let s_star = trace.pricer.map_or(0.0, |p| p.s_star);
                let r_i = trace.pricer.map_or(0.50, |p| p.r_i);
                let bid_up_raw = trace.pricer.map_or(0.0, |p| p.bid_up_raw);
                let bid_dn_raw = trace.pricer.map_or(0.0, |p| p.bid_dn_raw);
                let (bid_up_auth, bid_dn_auth) = match trace.quote {
                    QuoteOutput::Active { bid_up, bid_dn, .. } => (bid_up, bid_dn),
                    QuoteOutput::Suppressed(_) => (None, None),
                };
                let price_capped_up = trace.pricer.is_some_and(|p| {
                    p.cross_tick_clamped_up || p.post_only_clamped_up || p.pair_cost_adjusted
                });
                let price_capped_dn = trace.pricer.is_some_and(|p| {
                    p.cross_tick_clamped_dn || p.post_only_clamped_dn || p.pair_cost_adjusted
                });
                let proposal_bid_up_raw = if price_capped_up {
                    bid_up_auth.map_or(bid_up_raw, |p| bid_up_raw.min(p.to_usd_f64()))
                } else {
                    bid_up_raw
                };
                let proposal_bid_dn_raw = if price_capped_dn {
                    bid_dn_auth.map_or(bid_dn_raw, |p| bid_dn_raw.min(p.to_usd_f64()))
                } else {
                    bid_dn_raw
                };
                let max_entry_prob = pipeline.config().pricer.max_entry_prob;
                let max_entry_price = pipeline.config().pricer.max_entry_price;
                let hedge_only_up = bid_up_auth.is_some_and(|p| {
                    math_engine::is_entry_guarded(p, max_entry_prob, max_entry_price)
                });
                let hedge_only_dn = bid_dn_auth.is_some_and(|p| {
                    math_engine::is_entry_guarded(p, max_entry_prob, max_entry_price)
                });
                let twap_60s = trace.station2.and_then(|s| s.twap_60s_usd);
                harness.publish_quote(QuoteProposal {
                    seq: job.seq,
                    now_ms: job.now_ms,
                    expiry_ms: job.expiry_ms,
                    tick_size_micro: job.tick_size_micro,
                    quote: trace.quote,
                    bid_up_raw: proposal_bid_up_raw,
                    bid_dn_raw: proposal_bid_dn_raw,
                    price_capped_up,
                    price_capped_dn,
                    hedge_only_up,
                    hedge_only_dn,
                    best_bid_up: trace.best_bid_up,
                    best_bid_dn: trace.best_bid_dn,
                    best_ask_up: trace.best_ask_up,
                    best_ask_dn: trace.best_ask_dn,
                    defensive_cancel: trace.flags.defensive_cancel,
                    defensive_cancel_up: trace.flags.defensive_cancel_up,
                    defensive_cancel_dn: trace.flags.defensive_cancel_dn,
                    entry_toxic_up: job.entry_toxic_up,
                    entry_toxic_dn: job.entry_toxic_dn,
                    entry_toxic_cancel_resting: job.entry_toxic_cancel_resting,
                    entry_toxic_flat_tol_micro: job.entry_toxic_flat_tol_micro,
                    fee_rate_e6: job.fee_schedule.fee_rate_e6,
                    post_only_crossed_ask_up: trace
                        .pricer
                        .is_some_and(|p| p.post_only_crossed_ask_up),
                    post_only_crossed_ask_dn: trace
                        .pricer
                        .is_some_and(|p| p.post_only_crossed_ask_dn),
                    total_compute_ns: trace.timings.total_compute_ns,
                });
                let suppression_ctx = trace.pricer.map(|p| SuppressionContext {
                    bid_up_floored: p.bid_up_floored,
                    bid_dn_floored: p.bid_dn_floored,
                    entry_guard_suppressed_up: p.entry_guard_suppressed_up,
                    entry_guard_suppressed_dn: p.entry_guard_suppressed_dn,
                    post_only_clamped_up: p.post_only_clamped_up,
                    post_only_clamped_dn: p.post_only_clamped_dn,
                    post_only_suppressed_up: p.post_only_suppressed_up,
                    post_only_suppressed_dn: p.post_only_suppressed_dn,
                    cross_tick_clamped_up: p.cross_tick_clamped_up,
                    cross_tick_clamped_dn: p.cross_tick_clamped_dn,
                    max_entry_prob,
                    max_entry_price,
                });
                PricingAck {
                    quote: trace.quote,
                    suppression_ctx,
                    s_star,
                    r_i,
                    bid_up_raw,
                    twap_60s,
                    total_compute_ns: trace.timings.total_compute_ns,
                    error: None,
                }
            }
            Err(err) => PricingAck {
                quote: QuoteOutput::Suppressed(SuppressionReason::EmptyOrderBook),
                suppression_ctx: None,
                s_star: 0.0,
                r_i: 0.50,
                bid_up_raw: 0.0,
                twap_60s: None,
                total_compute_ns: 0,
                error: Some(err.to_string()),
            },
        };

        let failed = reply.error.is_some();
        if ack.send(reply).is_err() || failed {
            break;
        }
    }
}

/// Risk actor body executed on its dedicated (optionally pinned) OS thread.
fn risk_actor_loop(
    mut actor: RiskActor,
    mut jobs: mpsc::Receiver<(RiskJob, oneshot::Sender<RiskAck>)>,
    shutdown: Arc<AtomicBool>,
) {
    while let Some((job, ack)) = jobs.blocking_recv() {
        if shutdown.load(Ordering::Acquire) {
            break;
        }

        let mut feedback_error: Option<String> = None;
        for item in job.feedback {
            match item {
                RiskFeedback::OnPlaceAck {
                    outcome,
                    order_id,
                    price,
                    size,
                } => actor
                    .hysteresis_mut()
                    .on_place_ack(outcome, order_id, price, size),
                RiskFeedback::OnCancelAck { outcome } => {
                    let _ = actor.hysteresis_mut().on_cancel_ack(outcome);
                }
                RiskFeedback::OnFill {
                    outcome,
                    order_id,
                    filled_shares,
                } => {
                    actor
                        .hysteresis_mut()
                        .on_fill_for_order(outcome, &order_id, filled_shares);
                }
                RiskFeedback::PolyHeartbeat { mono_ns } => {
                    actor.record_poly_heartbeat(mono_ns);
                }
                RiskFeedback::BinanceHeartbeat { mono_ns } => {
                    actor.record_binance_heartbeat(mono_ns);
                }
                RiskFeedback::FeedHealth {
                    feed,
                    transition,
                    mono_ns,
                } => match transition {
                    FeedHealthTransition::Connected => {}
                    FeedHealthTransition::Ready => actor.on_feed_ready(feed, mono_ns),
                    FeedHealthTransition::Disconnected => actor.on_feed_disconnected(feed, mono_ns),
                    FeedHealthTransition::ResyncingRest => actor.on_feed_resyncing(feed, mono_ns),
                    FeedHealthTransition::StaleTimeout => {
                        actor.on_feed_stale_timeout(feed, mono_ns)
                    }
                },
                RiskFeedback::ClearFlattenInFlight => actor.clear_flatten_in_flight(),
                RiskFeedback::ProfitCrossUnfilled { now_ms } => {
                    actor.on_profit_cross_unfilled(now_ms);
                }
                RiskFeedback::TickSizeChange(new_tick) => actor.on_tick_size_change(new_tick),
                RiskFeedback::AckTickSizeSync => actor.acknowledge_tick_size_sync(),
                RiskFeedback::ResetEpoch {
                    new_tick_size,
                    now_ns,
                } => actor.reset_for_new_epoch(new_tick_size, now_ns),
                RiskFeedback::UpdateRiskConfig(cfg) => {
                    if let Err(err) = actor.update_risk_config(cfg) {
                        feedback_error = Some(err.to_string());
                        break;
                    }
                }
            }
        }
        if let Some(err) = feedback_error {
            let _ = ack.send(RiskAck {
                error: Some(err),
                ..Default::default()
            });
            break;
        }

        let start = std::time::Instant::now();
        let stepped = actor.step(job.now_ns, job.clock_offset_ms);
        let mut report = RiskAck {
            risk_ns: start.elapsed().as_nanos() as u64,
            ..Default::default()
        };

        match stepped {
            Ok(trace) => report.trace = trace,
            Err(err) => {
                report.error = Some(err.to_string());
                let _ = ack.send(report);
                break;
            }
        }

        if ack.send(report).is_err() {
            break;
        }
    }
}

fn normalize_path_for_overlap_check(path: &std::path::Path) -> Result<PathBuf, Box<dyn Error>> {
    let abs = if path.is_absolute() {
        path.to_path_buf()
    } else {
        std::env::current_dir()?.join(path)
    };
    let mut normalized = PathBuf::new();
    for comp in abs.components() {
        match comp {
            std::path::Component::CurDir => {}
            std::path::Component::ParentDir => {
                let _ = normalized.pop();
            }
            other => normalized.push(other.as_os_str()),
        }
    }
    Ok(normalized)
}

fn paths_overlap_for_outputs(
    a: &std::path::Path,
    b: &std::path::Path,
) -> Result<bool, Box<dyn Error>> {
    let na = normalize_path_for_overlap_check(a)?;
    let nb = normalize_path_for_overlap_check(b)?;
    if cfg!(windows) {
        Ok(na.to_string_lossy().to_ascii_lowercase() == nb.to_string_lossy().to_ascii_lowercase())
    } else {
        Ok(na == nb)
    }
}

fn validate_kelly_state_paths(
    state_path: &std::path::Path,
    is_sim_epoch: bool,
    jsonl: &std::path::Path,
    input: Option<&std::path::Path>,
) -> Result<(), Box<dyn Error>> {
    if is_sim_epoch {
        return Err(
            "`--kelly-state` is not supported with `--source sim-epoch` (use `--source replay` or `--source live` for state persistence)"
                .into(),
        );
    }
    let manifest_sidecar = crate::experiment_manifest::manifest_path_for_jsonl(jsonl);
    let finalization_sidecar = crate::experiment_manifest::finalization_path_for_jsonl(jsonl);
    if paths_overlap_for_outputs(state_path, jsonl)? {
        return Err("`--kelly-state` path must not overlap `--jsonl`".into());
    }
    if paths_overlap_for_outputs(state_path, &manifest_sidecar)? {
        return Err(
            "`--kelly-state` path must not overlap the `<jsonl>.manifest.json` sidecar".into(),
        );
    }
    if paths_overlap_for_outputs(state_path, &finalization_sidecar)? {
        return Err(
            "`--kelly-state` path must not overlap the `<jsonl>.finalization.json` sidecar".into(),
        );
    }
    if let Some(input_path) = input
        && paths_overlap_for_outputs(state_path, input_path)?
    {
        return Err("`--kelly-state` path must not overlap replay `--input`".into());
    }
    Ok(())
}

pub(crate) fn validate_lifecycle_args(args: &LifecycleArgs) -> Result<(), Box<dyn Error>> {
    if let Some(state_path) = &args.kelly.kelly_state {
        validate_kelly_state_paths(
            state_path,
            args.source == LifecycleSourceMode::SimEpoch,
            &args.jsonl,
            args.input.as_deref(),
        )?;
    }
    args.kelly
        .resolve()
        .map_err(|err| -> Box<dyn Error> { err.into() })?;
    if args.input.is_some() && args.source != LifecycleSourceMode::Replay {
        return Err("`--input` is only valid with `--source replay`".into());
    }
    if args.exp_entry_toxic_flat_tol_micro > 0 {
        if args.source != LifecycleSourceMode::Replay {
            return Err(
                "`--exp-entry-toxic-flat-tol-micro` is replay-only (`--source replay`)".into(),
            );
        }
        if args.exp_entry_toxic_spread_micro.is_none()
            && args.exp_entry_toxic_usd_flow_micro.is_none()
        {
            return Err(
                "`--exp-entry-toxic-flat-tol-micro` requires `--exp-entry-toxic-spread-micro` or `--exp-entry-toxic-usd-flow-micro`"
                    .into(),
            );
        }
    }
    if let Some(spread_micro) = args.exp_entry_toxic_spread_micro {
        if !matches!(
            args.source,
            LifecycleSourceMode::Live | LifecycleSourceMode::Replay
        ) {
            return Err(
                "`--exp-entry-toxic-spread-micro` is paper-only (`--source live` or `--source replay`)"
                    .into(),
            );
        }
        if spread_micro == 0 {
            return Err("`--exp-entry-toxic-spread-micro` must be > 0".into());
        }
        if args.exp_entry_toxic_flow_window_ms == 0 {
            return Err("`--exp-entry-toxic-flow-window-ms` must be > 0".into());
        }
    }
    if let Some(usd_flow_micro) = args.exp_entry_toxic_usd_flow_micro {
        if args.source != LifecycleSourceMode::Replay {
            return Err(
                "`--exp-entry-toxic-usd-flow-micro` is replay-only (`--source replay`)".into(),
            );
        }
        if usd_flow_micro == 0 {
            return Err("`--exp-entry-toxic-usd-flow-micro` must be > 0".into());
        }
        if args.exp_entry_toxic_flow_window_ms == 0 {
            return Err("`--exp-entry-toxic-flow-window-ms` must be > 0".into());
        }
    }
    if let Some(max_notional_micro) = args.exp_leg1_max_notional_micro {
        if args.source != LifecycleSourceMode::Replay {
            return Err(
                "`--exp-leg1-max-notional-micro` is replay-only (`--source replay`)".into(),
            );
        }
        if max_notional_micro == 0 {
            return Err("`--exp-leg1-max-notional-micro` must be > 0".into());
        }
    }
    if let Some(min_edge_micro) = args.exp_leg2_profit_cross_min_edge_micro {
        if args.source != LifecycleSourceMode::Replay {
            return Err(
                "`--exp-leg2-profit-cross-min-edge-micro` is replay-only (`--source replay`)"
                    .into(),
            );
        }
        if min_edge_micro == 0 || min_edge_micro >= core_types::ONE_DOLLAR_MICRO {
            return Err(
                "`--exp-leg2-profit-cross-min-edge-micro` must be in (0, 1_000_000)".into(),
            );
        }
        if let Some(max_tau) = args.exp_leg2_profit_cross_max_tau_secs
            && (max_tau == 0 || max_tau > 300)
        {
            return Err("`--exp-leg2-profit-cross-max-tau-secs` must be in 1..=300".into());
        }
        // The risk actor auto-clears its single-flight guard after 2,000 ms
        // (`DEFAULT_FLATTEN_IN_FLIGHT_TIMEOUT_NS`). A hedge FAK that stays pending past
        // that guard could overlap maker quotes or block an emergency flatten. Keep the
        // wire latency (plus the market taker delay, 50 ms on BTC 5m) well below it.
        const PROFIT_CROSS_MAX_LATENCY_MS: u64 = 1_000;
        if args.latency_ms >= PROFIT_CROSS_MAX_LATENCY_MS {
            return Err(
                "`--exp-leg2-profit-cross-min-edge-micro` requires `--latency-ms` < 1000 \
                 (hedge FAK must resolve before the 2000 ms flatten in-flight guard)"
                    .into(),
            );
        }
    } else if args.exp_leg2_profit_cross_mode != risk_lifecycle::ProfitableCrossMode::OnCrossesBook
    {
        return Err(
            "`--exp-leg2-profit-cross-mode` requires `--exp-leg2-profit-cross-min-edge-micro`"
                .into(),
        );
    } else if args.exp_leg2_profit_cross_max_tau_secs.is_some() {
        return Err(
            "`--exp-leg2-profit-cross-max-tau-secs` requires `--exp-leg2-profit-cross-min-edge-micro`"
                .into(),
        );
    }
    if args.source == LifecycleSourceMode::SimEpoch && args.math.is_any_set() {
        return Err(
            "math override flags (--gamma, --max-combined-bid-micro, --include-variance-spread, \
             --min-spread-ticks, --fee-spread-floor) apply only to `--source live` or `--source replay`; \
             sim-epoch uses synthetic quote proposals"
                .into(),
        );
    }
    if args.source == LifecycleSourceMode::SimEpoch && args.pinning.is_active() {
        return Err(
            "--pin-pricing-core/--pin-risk-core apply to the live actor topology; \
             sim-epoch runs a deterministic single-thread epoch loop"
                .into(),
        );
    }
    if args.source == LifecycleSourceMode::SimEpoch && args.latency_ms != crate::DEFAULT_LATENCY_MS
    {
        return Err(
            "`--latency-ms` applies only to `--source live` or `--source replay`; \
             sim-epoch has no broker fill model, so wire latency is not simulated"
                .into(),
        );
    }
    Ok(())
}

pub(crate) fn run(args: LifecycleArgs) -> Result<(), Box<dyn Error>> {
    let mut check_cfg = EngineConfig::from_env()?;
    args.math.apply_to(&mut check_cfg)?;

    validate_lifecycle_args(&args)?;
    let replay_input = if args.source == LifecycleSourceMode::Replay {
        if args.fault != CliFaultMode::None {
            return Err("`--inject-fault` is not supported with `--source replay`".into());
        }
        if args.pinning.is_active() {
            return Err(
                "--pin-pricing-core/--pin-risk-core are not supported with `--source replay`"
                    .into(),
            );
        }
        Some(crate::log_paths::resolve_replay_input(
            args.input.as_deref(),
            &args.jsonl,
        )?)
    } else {
        None
    };

    let _timer_guard = HighResTimerGuard::acquire_1ms()?;
    let clock = MonotonicClock::start();

    let source_label = match args.source {
        LifecycleSourceMode::Live => "Live WebSockets",
        LifecycleSourceMode::SimEpoch => "Simulated 5m Epoch (SimEpoch)",
        LifecycleSourceMode::Replay => "Offline Replay (JSONL)",
    };
    let fault_label = match args.fault {
        CliFaultMode::None => "None",
        CliFaultMode::Stale => "Stale Feed (> 3.5s silence)",
        CliFaultMode::Tier4 => "Force Tier 4 Hard Stop (u = 0.95)",
        CliFaultMode::TickChange => "Tick Size Change (0.01 -> 0.001)",
        CliFaultMode::Disconnect => "Polymarket WS Disconnect",
    };
    let candidate_gate = (args.exp_entry_toxic_spread_micro.is_some()
        || args.exp_entry_toxic_usd_flow_micro.is_some())
    .then_some(CandidateGateHeaderConfig {
        mode: match args.exp_entry_toxic_mode {
            ExpEntryToxicMode::Admit => "admit",
            ExpEntryToxicMode::AdmitCancel => "admit-cancel",
        },
        spread_threshold_micro: args.exp_entry_toxic_spread_micro.unwrap_or(0),
        usd_flow_threshold_micro: args.exp_entry_toxic_usd_flow_micro,
        flow_window_ms: args.exp_entry_toxic_flow_window_ms,
    });
    let baseline_config_label = if args.source == LifecycleSourceMode::SimEpoch {
        "synthetic (sim-epoch)"
    } else if args.math.is_any_set() {
        "defaults/env + CLI overrides"
    } else {
        "defaults/env"
    };
    let config_hash_short = if args.source == LifecycleSourceMode::SimEpoch {
        None
    } else {
        Some(
            crate::experiment_manifest::hash_strategy_config(&check_cfg)?
                .chars()
                .take(12)
                .collect::<String>(),
        )
    };
    let queue_decay_label = match args.queue_decay {
        paper_sim::QueueDecayPolicy::Conservative => "Conservative",
        paper_sim::QueueDecayPolicy::Optimistic => "Optimistic",
    };
    let kelly_summary = match args.kelly.resolve()? {
        Some((spec, k_cfg, k_state)) => {
            let sizer = match &k_state {
                Some(path) => KellySizer::load_or_init(path, k_cfg)?,
                None => KellySizer::new(k_cfg)?,
            };
            let snap = sizer.snapshot();
            Some(format!(
                "enabled | bankroll {} ({}) | c={:.2} | f_eff={:.2} | V_max={} | slice={} | regime={} (N={})",
                fmt_usd_full(snap.bankroll_micro),
                spec.label(),
                snap.effective_c,
                snap.f_eff,
                fmt_usd_full(snap.v_max_micro.0),
                fmt_usd_full(snap.slice_notional_micro.0),
                snap.regime.as_str(),
                snap.cycles_observed,
            ))
        }
        None => None,
    };
    print_lifecycle_header(&LifecycleHeaderInfo {
        source_label,
        replay_input: replay_input.as_deref(),
        display: args.display,
        verbose_latency: args.verbose_latency,
        candidate_gate,
        candidate_id: args.candidate_id.as_deref(),
        baseline_config_label,
        config_hash_short: config_hash_short.as_deref(),
        v_max_usd: args.v_max,
        base_size: args.base_size,
        latency_ms: (args.source != LifecycleSourceMode::SimEpoch).then_some(args.latency_ms),
        queue_decay: (args.source != LifecycleSourceMode::SimEpoch).then_some(queue_decay_label),
        fast_forward: (args.source == LifecycleSourceMode::SimEpoch).then_some(args.fast_forward),
        fault: fault_label,
        kelly_summary,
        jsonl_path: &args.jsonl,
    });

    let rt = tokio::runtime::Builder::new_multi_thread()
        .enable_all()
        .build()?;

    rt.block_on(async move {
        match args.source {
            LifecycleSourceMode::SimEpoch => run_sim_epoch(args, clock).await,
            LifecycleSourceMode::Live => run_live_epoch(args, clock).await,
            LifecycleSourceMode::Replay => {
                let input_path =
                    replay_input.ok_or_else(|| "missing resolved replay input path".to_string())?;
                run_replay_epoch(args, input_path, clock).await
            }
        }
    })
}

async fn run_sim_epoch(args: LifecycleArgs, clock: MonotonicClock) -> Result<(), Box<dyn Error>> {
    let sim_cfg = EngineConfig::default();
    ensure_run_output_available(&args.jsonl)?;
    let mut jsonl = JsonlWriter::create(&args.jsonl)?;
    let manifest_receipt = write_run_manifest_sidecar(&ManifestBuildContext {
        runtime_mode: "sim_epoch",
        dataset_or_session_id: "sim-epoch",
        input_capture_path: None,
        feed_health_policy: "synthetic_fallback",
        fee_schedule: FeeSchedule::btc_5m_default(),
        taker_delay_ms: 0,
        cfg: &sim_cfg,
        args: &args,
    })?;
    let mut pricing_lat = LatencyTracker::new()?;
    let mut risk_lat = LatencyTracker::new()?;
    let mut total_lat = LatencyTracker::new()?;
    let mut stats = LifecycleReportStats {
        ledger_accounting_available: false,
        entry_gate_enabled: false,
        ..Default::default()
    };

    let (harness, mut priority_rx, mut routine_rx) = ActorPipelineHarness::new(64, 16);

    let (kelly_enabled_sim, v_max_micro, dynamic_slice_notional_micro, kelly_halted) =
        match args.kelly.resolve()? {
            Some((_spec, k_cfg, k_state)) => {
                let sizer = match &k_state {
                    Some(path) => KellySizer::load_or_init(path, k_cfg)?,
                    None => KellySizer::new(k_cfg)?,
                };
                let snap = sizer.snapshot();
                (
                    true,
                    snap.exposure_v_max_micro,
                    (!snap.halted).then_some(snap.slice_notional_micro),
                    snap.halted,
                )
            }
            None => (
                false,
                MicroUsdc(args.v_max.saturating_mul(1_000_000)),
                None,
                false,
            ),
        };
    let risk_config = RiskConfig {
        v_max_micro,
        base_order_size_shares: args.base_size,
        min_order_size_shares: 5,
        dynamic_slice_notional_micro,
        kelly_halted,
        ..Default::default()
    };
    let risk_engine = DollarNotionalRiskEngine::new(risk_config)?;

    let hyst_config = HysteresisConfig {
        hysteresis_buf: 0.25,
        min_order_size_shares: 5,
    };
    let hysteresis = HysteresisGate::new(hyst_config)?;

    let lifecycle_config = LifecycleConfig {
        pre_expiry_lockout_secs: 60,
        mandatory_flatten_secs: 30,
        terminal_lockout_secs: 15,
        min_order_size_shares: 5,
        ..Default::default()
    };
    let lifecycle = EpochLifecycleController::new(lifecycle_config)?;

    let breaker_config = BreakerConfig {
        poly_stale_ms: 3_000,
        binance_stale_ms: 2_000,
        max_clock_drift_ms: 1_000,
        ..Default::default()
    };
    let breakers = CircuitBreakers::new(breaker_config, MicroUsdc(10_000), clock.now_ns()?);

    let mut risk_actor = RiskActor::new(
        harness.clone(),
        risk_engine,
        hysteresis,
        lifecycle,
        breakers,
        args.fault.into(),
    )
    .with_feed_health_mode(FeedHealthMode::SyntheticFallback);

    // Simulated 5m epoch time range: 300 seconds down to 0 seconds.
    let start_ms = 1_700_000_000_000u64;
    let expiry_ms = start_ms + 300_000; // 300s horizon
    print_stream_column_header(args.display);
    print_epoch_banner(1, "sim-epoch", None, start_ms, expiry_ms);
    let mut reporter = LifecycleStreamReporter::new(args.display, theme::current())
        .with_verbose_latency(args.verbose_latency);
    let mut resting_bid_up: Option<MicroUsdc> = None;
    let mut resting_bid_dn: Option<MicroUsdc> = None;

    let mut current_phase: Option<EpochPhase> = None;
    let mut current_tier = RiskTier::Tier1Normal;
    let mut last_breaker = BreakerStatus::ArmActive;
    let mut sim_q_up = SharesMicro::ZERO;
    let mut sim_q_dn = SharesMicro::ZERO;
    let mut sim_cost_up = MicroUsdc::ZERO;
    let mut sim_cost_dn = MicroUsdc::ZERO;

    // Simulation steps: advance from t=0s to t=305s
    let step_secs = if args.fast_forward { 5 } else { 1 };
    let total_steps = 305 / step_secs;

    let mut last_now_ms = start_ms;
    let mut last_now_ns = clock.now_ns()?;

    for step_idx in 0..=total_steps {
        let elapsed_secs = (step_idx * step_secs).min(305);
        let now_ms = start_ms + (elapsed_secs * 1000);
        let now_ns = clock.now_ns()? + (elapsed_secs * 1_000_000_000);
        last_now_ms = now_ms;
        last_now_ns = now_ns;
        let tau_secs = expiry_ms.saturating_sub(now_ms) / 1000;

        // Simulated market pricing & BBO
        let mid_up = 0.50 + 0.02 * ((elapsed_secs as f64 / 30.0).sin());
        let bid_up_val = ((mid_up - 0.02).clamp(0.05, 0.95) * 1_000_000.0).round() as u64;
        let bid_dn_val = (((1.0 - mid_up) - 0.02).clamp(0.05, 0.95) * 1_000_000.0).round() as u64;

        let pricing_start = clock.now_ns()?;
        let step_quote = QuoteOutput::Active {
            bid_up: Some(MicroUsdc(bid_up_val)),
            bid_dn: Some(MicroUsdc(bid_dn_val)),
            pair_cost_micro: Some(MicroUsdc(bid_up_val + bid_dn_val)),
            gross_margin_bps: Some(400),
        };
        let proposal = QuoteProposal {
            seq: step_idx + 1,
            now_ms,
            expiry_ms,
            tick_size_micro: MicroUsdc(10_000),
            quote: step_quote,
            bid_up_raw: mid_up - 0.02,
            bid_dn_raw: (1.0 - mid_up) - 0.02,
            price_capped_up: false,
            price_capped_dn: false,
            hedge_only_up: false,
            hedge_only_dn: false,
            best_bid_up: Some(MicroUsdc(bid_up_val.saturating_sub(10_000))),
            best_bid_dn: Some(MicroUsdc(bid_dn_val.saturating_sub(10_000))),
            best_ask_up: Some(MicroUsdc(bid_up_val.saturating_add(20_000))),
            best_ask_dn: Some(MicroUsdc(bid_dn_val.saturating_add(20_000))),
            defensive_cancel: args.fault == CliFaultMode::Disconnect,
            defensive_cancel_up: args.fault == CliFaultMode::Disconnect,
            defensive_cancel_dn: args.fault == CliFaultMode::Disconnect,
            entry_toxic_up: false,
            entry_toxic_dn: false,
            entry_toxic_cancel_resting: false,
            entry_toxic_flat_tol_micro: 0,
            fee_rate_e6: core_types::FeeSchedule::btc_5m_default().fee_rate_e6,
            post_only_crossed_ask_up: false,
            post_only_crossed_ask_dn: false,
            total_compute_ns: 12_500,
        };
        harness.publish_quote(proposal);
        let pricing_ns = clock.now_ns()?.saturating_sub(pricing_start).max(12_500);
        pricing_lat.record_ns(pricing_ns)?;

        // Simulate fills during ActiveQuoting to build realistic inventory
        if elapsed_secs == 40
            && sim_q_up == SharesMicro::ZERO
            && (!kelly_enabled_sim || (!kelly_halted && resting_bid_up.is_some()))
        {
            sim_q_up = SharesMicro::from_raw(args.base_size * ONE_SHARE_MICRO);
            sim_cost_up = MicroUsdc(args.base_size * bid_up_val);
        }

        // Publish updated order registry snapshot
        let snapshot = OrderRegistrySnapshot {
            unhedged_up: sim_q_up,
            unhedged_dn: sim_q_dn,
            unhedged_cost_up_micro: sim_cost_up,
            unhedged_cost_dn_micro: sim_cost_dn,
            open_bid_notional_up: MicroUsdc::ZERO,
            open_bid_notional_dn: MicroUsdc::ZERO,
            open_bid_shares_up: SharesMicro::ZERO,
            open_bid_shares_dn: SharesMicro::ZERO,
            paired_cost_basis: MicroUsdc::ZERO,
            available_usdc_micro: MicroUsdc(100_000_000),
        };
        harness.publish_registry_snapshot(snapshot);

        // Evaluate Risk step
        let risk_start = clock.now_ns()?;
        let trace_opt = risk_actor.step(now_ns, 0)?;
        let risk_ns = clock.now_ns()?.saturating_sub(risk_start).max(6_200);
        risk_lat.record_ns(risk_ns)?;
        total_lat.record_ns(pricing_ns + risk_ns)?;

        if let Some(trace) = trace_opt {
            stats.ticks_evaluated += 1;

            if matches!(trace.flatten_action, FlattenAction::ResidualDust { .. }) {
                stats.residual_dust_ticks = stats.residual_dust_ticks.saturating_add(1);
            }
            if trace.phase == EpochPhase::MandatoryFlatten
                && trace
                    .cancel_all_reason
                    .as_deref()
                    .is_some_and(|r| r.starts_with("Mandatory flatten liquidity unavailable"))
            {
                stats.flatten_unavailable_ticks = stats.flatten_unavailable_ticks.saturating_add(1);
            }

            // Track phase transitions
            if current_phase != Some(trace.phase) {
                stats.phase_transitions += 1;
                print_phase_transition(
                    current_phase,
                    trace.phase,
                    tau_secs,
                    match trace.phase {
                        EpochPhase::ActiveQuoting => "Initial epoch quoting window",
                        EpochPhase::PreExpiryLockout => "T-60s reached; accumulation frozen",
                        EpochPhase::MandatoryFlatten => {
                            "T-30s reached; mandatory flatten triggered"
                        }
                        EpochPhase::TerminalLockout => "T-15s reached; terminal settlement lockout",
                    },
                );
                record_phase_transition_jsonl(
                    &mut jsonl,
                    now_ms,
                    now_ns,
                    current_phase,
                    trace.phase,
                    tau_secs,
                    "Epoch timer horizon elapsed",
                )?;
                current_phase = Some(trace.phase);
            }

            // Track tier transitions
            if current_tier != trace.tier {
                print_tier_transition(
                    now_ms,
                    tau_secs,
                    trace.phase,
                    trace.tier,
                    trace.utilization_u_e6,
                    trace.flatten_action.outcome(),
                );
                record_risk_tier_jsonl(
                    &mut jsonl,
                    now_ms,
                    now_ns,
                    trace.tier,
                    trace.utilization_u_e6,
                    trace.flatten_action.outcome(),
                )?;
                current_tier = trace.tier;
            }

            // Drain priority commands
            while let Ok(cmd) = priority_rx.try_recv() {
                match cmd {
                    risk_lifecycle::ExecutionCommand::CancelAll { reason } => {
                        resting_bid_up = None;
                        resting_bid_dn = None;
                        let _ = cancel_active_sim_slots_and_record(
                            &mut risk_actor,
                            &mut stats,
                            &mut jsonl,
                            &trace,
                            now_ns,
                            &reason,
                        )?;
                    }
                    risk_lifecycle::ExecutionCommand::ExecuteFlattenFak {
                        outcome,
                        price,
                        size,
                        reason,
                    } => {
                        resting_bid_up = None;
                        resting_bid_dn = None;
                        let _ = cancel_active_sim_slots_and_record(
                            &mut risk_actor,
                            &mut stats,
                            &mut jsonl,
                            &trace,
                            now_ns,
                            &reason,
                        )?;
                        risk_actor.clear_flatten_in_flight();

                        let (target_shares, opposite_shares) = match outcome {
                            Outcome::Up => (sim_q_up, sim_q_dn),
                            Outcome::Down => (sim_q_dn, sim_q_up),
                        };
                        let net_delta_raw =
                            target_shares.as_u64().abs_diff(opposite_shares.as_u64());
                        let flatten_raw = size.as_u64().min(net_delta_raw);
                        if flatten_raw > 0 {
                            stats.flatten_attempts = stats.flatten_attempts.saturating_add(1);
                            stats.flattens_executed = stats.flattens_executed.saturating_add(1);
                            stats.flatten_shares_filled_micro = stats
                                .flatten_shares_filled_micro
                                .saturating_add(flatten_raw);
                            let side = if target_shares > opposite_shares {
                                OrderSide::Sell
                            } else {
                                OrderSide::Buy
                            };
                            match (outcome, side) {
                                (Outcome::Up, OrderSide::Buy) => {
                                    sim_q_up = SharesMicro::from_raw(
                                        sim_q_up.as_u64().saturating_add(flatten_raw),
                                    );
                                }
                                (Outcome::Down, OrderSide::Buy) => {
                                    sim_q_dn = SharesMicro::from_raw(
                                        sim_q_dn.as_u64().saturating_add(flatten_raw),
                                    );
                                }
                                (Outcome::Up, OrderSide::Sell) => {
                                    sim_q_up = SharesMicro::from_raw(
                                        sim_q_up.as_u64().saturating_sub(flatten_raw),
                                    );
                                }
                                (Outcome::Down, OrderSide::Sell) => {
                                    sim_q_dn = SharesMicro::from_raw(
                                        sim_q_dn.as_u64().saturating_sub(flatten_raw),
                                    );
                                }
                            }
                            let merged = sim_q_up.min(sim_q_dn);
                            sim_q_up = SharesMicro::from_raw(
                                sim_q_up.as_u64().saturating_sub(merged.as_u64()),
                            );
                            sim_q_dn = SharesMicro::from_raw(
                                sim_q_dn.as_u64().saturating_sub(merged.as_u64()),
                            );
                            if sim_q_up == SharesMicro::ZERO {
                                sim_cost_up = MicroUsdc::ZERO;
                            }
                            if sim_q_dn == SharesMicro::ZERO {
                                sim_cost_dn = MicroUsdc::ZERO;
                            }

                            print_lifecycle_flatten(
                                now_ms,
                                tau_secs,
                                trace.tier,
                                outcome,
                                side,
                                price,
                                SharesMicro::from_raw(flatten_raw),
                                MicroUsdc::ZERO,
                                &reason,
                            );
                            record_lifecycle_flatten_jsonl(
                                &mut jsonl,
                                now_ms,
                                now_ns,
                                "sim-epoch",
                                outcome,
                                side,
                                price,
                                SharesMicro::from_raw(flatten_raw),
                                SharesMicro::from_raw(flatten_raw),
                                0,
                                0,
                                now_ms,
                                now_ms,
                                0,
                                &reason,
                            )?;
                        }
                    }
                    risk_lifecycle::ExecutionCommand::Cancel { outcome, .. }
                        if !matches!(
                            risk_actor.hysteresis_mut().state(outcome),
                            OrderSlotState::Idle
                        ) =>
                    {
                        match outcome {
                            Outcome::Up => resting_bid_up = None,
                            Outcome::Down => resting_bid_dn = None,
                        }
                        stats.orders_canceled += 1;
                        let _ = risk_actor.hysteresis_mut().on_cancel_ack(outcome);
                    }
                    _ => {}
                }
            }

            // Drain routine commands
            while let Ok(cmd) = routine_rx.try_recv() {
                match cmd {
                    risk_lifecycle::ExecutionCommand::SubmitNew {
                        outcome,
                        price,
                        size,
                    } => {
                        match outcome {
                            Outcome::Up => resting_bid_up = Some(price),
                            Outcome::Down => resting_bid_dn = Some(price),
                        }
                        stats.orders_submitted += 1;
                        risk_actor.hysteresis_mut().on_place_ack(
                            outcome,
                            format!("sim_{:?}_{}", outcome, step_idx),
                            price,
                            size,
                        );
                    }
                    risk_lifecycle::ExecutionCommand::CancelAndReplace {
                        outcome,
                        new_price,
                        new_size,
                        ..
                    } => {
                        match outcome {
                            Outcome::Up => resting_bid_up = Some(new_price),
                            Outcome::Down => resting_bid_dn = Some(new_price),
                        }
                        stats.orders_replaced += 1;
                        let _ = risk_actor.hysteresis_mut().on_cancel_ack(outcome);
                        risk_actor.hysteresis_mut().on_place_ack(
                            outcome,
                            format!("sim_{:?}_{}", outcome, step_idx),
                            new_price,
                            new_size,
                        );
                    }
                    risk_lifecycle::ExecutionCommand::Cancel { outcome, .. }
                        if !matches!(
                            risk_actor.hysteresis_mut().state(outcome),
                            OrderSlotState::Idle
                        ) =>
                    {
                        match outcome {
                            Outcome::Up => resting_bid_up = None,
                            Outcome::Down => resting_bid_dn = None,
                        }
                        stats.orders_canceled += 1;
                        let _ = risk_actor.hysteresis_mut().on_cancel_ack(outcome);
                    }
                    _ => {}
                }
            }

            let net_delta = (sim_q_up.as_u64() as i64) - (sim_q_dn.as_u64() as i64);

            reporter.on_step(&LifecycleStepRow {
                now_ms,
                tau_secs,
                phase: trace.phase,
                tier: trace.tier,
                u_e6: trace.utilization_u_e6,
                breaker: trace.breaker,
                q_up: sim_q_up,
                q_dn: sim_q_dn,
                net_delta: net_delta / 1_000_000,
                quote: step_quote,
                suppression_ctx: None,
                entry_gate: None,
                spot_usd: None,
                strike_usd: None,
                resting_bid_up,
                resting_bid_dn,
                avg_cost_up: None,
                avg_cost_dn: None,
                net_pnl_micro: None,
                action_up: &trace.action_up,
                action_dn: &trace.action_dn,
                cancel_all_reason: trace.cancel_all_reason.as_deref(),
                flatten_in_flight: trace.flatten_in_flight,
                best_bid_up: trace.best_bid_up,
                best_ask_up: trace.best_ask_up,
                best_bid_dn: trace.best_bid_dn,
                best_ask_dn: trace.best_ask_dn,
                pricing_ns,
                risk_ns,
            });

            let action_telemetry = OrderActionTelemetry::from_trace(&trace);
            record_order_action_jsonl(
                &mut jsonl,
                now_ms,
                now_ns,
                Outcome::Up,
                &trace.action_up,
                tau_secs,
                action_telemetry,
            )?;
            record_order_action_jsonl(
                &mut jsonl,
                now_ms,
                now_ns,
                Outcome::Down,
                &trace.action_dn,
                tau_secs,
                action_telemetry,
            )?;

            if let BreakerStatus::Tripped { .. } = trace.breaker {
                stats.breaker_trips = stats.breaker_trips.saturating_add(1);
            }
            if trace.breaker != last_breaker {
                last_breaker = trace.breaker;
                print_breaker_trip(now_ms, tau_secs, trace.breaker);
                record_breaker_jsonl(&mut jsonl, now_ms, now_ns, trace.breaker, 0)?;
            }

            if !args.fast_forward {
                tokio::time::sleep(Duration::from_millis(50)).await;
            }
        }
    }

    stats.set_final_inventory(sim_q_up, sim_q_dn);

    let p_summary = pricing_lat.summary();
    let r_summary = risk_lat.summary();
    let t_summary = total_lat.summary();

    print_lifecycle_summary(&stats, &p_summary, &r_summary, &t_summary);
    record_lifecycle_summary_jsonl(
        &mut jsonl,
        last_now_ms,
        last_now_ns,
        "sim-epoch",
        "sim-epoch",
        args.candidate_id.as_deref(),
        &stats,
        &p_summary,
        &r_summary,
        &t_summary,
    )?;
    jsonl.close()?;
    write_finalization_sidecar(&manifest_receipt, &args.jsonl, &stats)?;
    Ok(())
}

fn cancel_active_sim_slots_and_record(
    risk_actor: &mut RiskActor,
    stats: &mut LifecycleReportStats,
    jsonl: &mut JsonlWriter,
    trace: &RiskActorTrace,
    now_ns: u64,
    reason_str: &str,
) -> Result<usize, Box<dyn Error>> {
    let cancel_reason = if matches!(trace.breaker, BreakerStatus::Tripped { .. }) {
        CancelReason::CircuitBreaker
    } else {
        CancelReason::LifecycleLockout
    };
    let telemetry = OrderActionTelemetry::from_trace(trace);
    let mut canceled_count = 0usize;

    for outcome in [Outcome::Up, Outcome::Down] {
        let order_id_opt = match risk_actor.hysteresis_mut().state(outcome) {
            OrderSlotState::Idle => None,
            OrderSlotState::Live { order_id, .. }
            | OrderSlotState::PendingCancel { order_id, .. }
            | OrderSlotState::PendingReconcile { order_id } => Some(order_id.clone()),
            OrderSlotState::PendingPlace { seq, .. } => Some(format!("pending_{seq}")),
        };
        if let Some(order_id) = order_id_opt {
            let _ = risk_actor.hysteresis_mut().on_cancel_ack(outcome);
            stats.orders_canceled = stats.orders_canceled.saturating_add(1);
            canceled_count = canceled_count.saturating_add(1);
            let already_in_trace = {
                let act = match outcome {
                    Outcome::Up => &trace.action_up,
                    Outcome::Down => &trace.action_dn,
                };
                matches!(act, OrderAction::Cancel { order_id: tid, .. } if *tid == order_id)
            };
            if !already_in_trace {
                record_order_action_jsonl(
                    jsonl,
                    trace.now_ms,
                    now_ns,
                    outcome,
                    &OrderAction::Cancel {
                        outcome,
                        order_id,
                        reason: cancel_reason,
                    },
                    trace.tau_secs,
                    telemetry,
                )?;
            }
        }
    }

    if canceled_count > 0 {
        record_cancel_all_jsonl(
            jsonl,
            trace.now_ms,
            now_ns,
            CancelAllRecord {
                market_slug: "sim-epoch",
                phase: Some(trace.phase),
                tau_secs: trace.tau_secs,
                canceled_count,
                flatten_in_flight: Some(trace.flatten_in_flight),
                best_bid_up: trace.best_bid_up,
                best_ask_up: trace.best_ask_up,
                best_bid_dn: trace.best_bid_dn,
                best_ask_dn: trace.best_ask_dn,
                reason: reason_str,
            },
        )?;
    }

    Ok(canceled_count)
}

fn fixed_book_mid(book: &FixedBook<10>) -> Option<MicroUsdc> {
    let bid = book.best_bid()?.price;
    let ask = book.best_ask()?.price;
    Some(MicroUsdc(bid.0.saturating_add(ask.0) / 2))
}

fn terminal_implied_price(book: &FixedBook<10>) -> Option<MicroUsdc> {
    match (book.best_bid(), book.best_ask()) {
        (Some(bid), Some(ask)) => Some(MicroUsdc(bid.price.0.saturating_add(ask.price.0) / 2)),
        (Some(bid), None) => Some(bid.price),
        (None, Some(ask)) => Some(ask.price),
        (None, None) => None,
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum PendingFlattenKind {
    Emergency,
    ProfitableCross,
}

fn is_profitable_cross_reason(reason: &str) -> bool {
    reason.starts_with("ProfitableCrossHedge")
}

/// Queued aggressive taker flatten waiting for simulated wire + taker delay to elapse.
#[derive(Debug, Clone)]
struct PendingFlattenFak {
    kind: PendingFlattenKind,
    outcome: Outcome,
    side: OrderSide,
    limit_price: MicroUsdc,
    requested_shares: u64,
    reason: String,
    submitted_at_ms: u64,
    execute_at_ms: u64,
    tau_secs_at_submit: u64,
}

/// Matches a simulated FAK flatten order against visible L2 levels at or better than `limit_price`.
fn match_fak_against_book(
    book: &FixedBook<10>,
    side: OrderSide,
    limit_price: MicroUsdc,
    requested_shares: u64,
) -> Vec<(MicroUsdc, u64)> {
    if requested_shares == 0 || limit_price.0 == 0 {
        return Vec::new();
    }
    let mut remaining = requested_shares;
    let mut fills = Vec::new();
    let levels = match side {
        OrderSide::Buy => book.asks_slice(),
        OrderSide::Sell => book.bids_slice(),
    };
    for lvl in levels {
        if lvl.size.0 == 0 || lvl.price.0 == 0 {
            continue;
        }
        let price_ok = match side {
            OrderSide::Buy => lvl.price.0 <= limit_price.0,
            OrderSide::Sell => lvl.price.0 >= limit_price.0,
        };
        if !price_ok {
            break;
        }
        let take = remaining.min(lvl.size.0);
        if take > 0 {
            fills.push((lvl.price, take));
            remaining -= take;
        }
        if remaining == 0 {
            break;
        }
    }
    fills
}

struct LiveLatencies<'a> {
    pricing: &'a mut LatencyTracker,
    risk: &'a mut LatencyTracker,
    total: &'a mut LatencyTracker,
}

struct LiveActorChannels<'a> {
    pricing_tx: &'a mpsc::Sender<(PricingJob, oneshot::Sender<PricingAck>)>,
    risk_tx: &'a mpsc::Sender<(RiskJob, oneshot::Sender<RiskAck>)>,
}

struct CancelAllParams<'a> {
    now_ms: u64,
    now_ns: u64,
    tau_secs: u64,
    cancel_reason: CancelReason,
    reason_str: &'a str,
    r_trace: Option<&'a RiskActorTrace>,
}

struct PendingEpochSettlement {
    expired_slug: String,
    winning_outcome: Outcome,
    settle_delta_micro: i64,
    total_realized_pnl_micro: i64,
    pairs_merged_micro: u64,
    fees_paid_micro: u64,
    estimated_rebate_micro: u64,
}

/// Local 8-station FIFO paper simulator wired into the live Pricing + Risk actor pipeline.
struct LivePaperSimulator {
    desc: MarketDescriptor,
    /// Operator-supplied candidate label recorded in the summary JSONL.
    candidate_id: Option<String>,
    book_up: BookMaintainer,
    book_dn: BookMaintainer,
    latest_up: Option<FixedBook<10>>,
    latest_dn: Option<FixedBook<10>>,
    /// Unmodified market books preserved for terminal outcome resolution so simulated
    /// depth consumption on `book_*`/`latest_*` cannot alter settlement inference.
    market_book_up: BookMaintainer,
    market_book_dn: BookMaintainer,
    market_latest_up: Option<FixedBook<10>>,
    market_latest_dn: Option<FixedBook<10>>,
    fallback_up: FixedBook<10>,
    fallback_dn: FixedBook<10>,
    latest_spot: Option<f64>,
    latest_twap_60s: Option<f64>,
    strike_usd: Option<f64>,
    pending_spot_ticks: Vec<(u64, f64)>,
    pending_up_trades: Vec<SharesMicro>,
    pending_reset_epoch: bool,
    pending_epoch_secs: Option<f64>,
    explicit_winning_outcome: Option<Outcome>,
    pending_tick_sync_ack: bool,
    broker: FifoPaperBroker,
    ledger: PaperLedger,
    telemetry: SimTelemetry,
    harness: ActorPipelineHarness,
    priority_rx: mpsc::Receiver<ExecutionCommand>,
    routine_rx: mpsc::Receiver<ExecutionCommand>,
    pending_feedback: Vec<RiskFeedback>,
    v_max_micro: MicroUsdc,
    base_size_shares: u64,
    kelly: Option<KellySizer>,
    kelly_state_path: Option<PathBuf>,
    kelly_start_bankroll_micro: Option<u64>,
    kelly_halted: bool,
    dynamic_slice_notional_micro: Option<MicroUsdc>,
    active_window_v_max_micro: MicroUsdc,
    base_risk_config: RiskConfig,
    max_entry_prob: Option<f64>,
    max_entry_price: Option<f64>,
    tier1_hedge_trigger_micro: Option<MicroUsdc>,
    cap_tier1_reducing_to_delta: bool,
    deficit_hedge_latch: DeficitHedgeOverrideLatch,
    entry_toxicity: Option<EntryToxicityTracker>,
    exp_leg1_max_notional_micro: Option<u64>,
    cumulative_merged_cost_micro: u64,
    step_count: u64,
    current_phase: Option<EpochPhase>,
    current_tier: RiskTier,
    last_breaker: BreakerStatus,
    market_resolved_flag: bool,
    epoch_settled: bool,
    pending_settlement: Option<PendingEpochSettlement>,
    pending_flatten: Option<PendingFlattenFak>,
    live_ordering_stats: LiveEventOrderingStats,
    last_entry_gate_active_up: bool,
    last_entry_gate_active_dn: bool,
    window_start_entry_gate_evals: usize,
    window_start_entry_gate_activations: usize,
    window_start_entry_gate_suppressions: usize,
    window_start_entry_gate_cancels: usize,
    sum_window_realized_pnl_micro: i64,
    windows_total: usize,
    windows_complete: usize,
    windows_incomplete: usize,
    cum_residual_dust_shares_micro: u64,
    cum_residual_stranded_shares_micro: u64,
    epoch_num: usize,
    window_start_realized_micro: i64,
    window_start_fees_micro: u64,
    window_start_rebate_micro: u64,
    window_start_pairs_micro: u64,
    window_start_fills: u64,
    window_start_merges: u64,
    window_start_flatten_attempts: usize,
    window_start_flattens_executed: usize,
    window_start_flatten_shares_micro: u64,
    window_start_flatten_unavailable_ticks: usize,
    window_start_profit_cross_attempts: usize,
    window_start_profit_cross_filled: usize,
    window_start_profit_cross_unfilled: usize,
    window_start_profit_cross_shares_micro: u64,
    window_start_residual_dust_ticks: usize,
    window_start_merge_gain_micro: i64,
    window_start_positive_merge_gain_micro: u64,
    window_start_negative_merge_loss_micro: u64,
    window_start_markout_1s_sum_micro: i64,
    window_start_markout_1s_count: u64,
    window_start_markout_5s_sum_micro: i64,
    window_start_markout_5s_count: u64,
    window_max_abs_unpaired_micro: u64,
    reporter: LifecycleStreamReporter,
    stats: LifecycleReportStats,
}

impl LivePaperSimulator {
    #[allow(clippy::too_many_arguments)]
    fn new(
        desc: MarketDescriptor,
        candidate_id: Option<String>,
        broker_config: FifoBrokerConfig,
        v_max_micro: MicroUsdc,
        base_size_shares: u64,
        max_entry_prob: Option<f64>,
        max_entry_price: Option<f64>,
        tier1_hedge_trigger_price: Option<f64>,
        cap_tier1_reducing_to_delta: bool,
        entry_toxicity_cfg: Option<EntryToxicityConfig>,
        display: LifecycleDisplayMode,
        verbose_latency: bool,
        harness: ActorPipelineHarness,
        priority_rx: mpsc::Receiver<ExecutionCommand>,
        routine_rx: mpsc::Receiver<ExecutionCommand>,
    ) -> Result<Self, Box<dyn Error>> {
        let ledger = PaperLedger::new(desc.fee_schedule);
        let telemetry = SimTelemetry::new()?;
        let strike_usd = desc.strike_price_usd.map(|f| f.get());
        let min_order_size_shares = desc
            .min_order_size_micro
            .as_u64()
            .div_ceil(ONE_SHARE_MICRO)
            .max(1);
        let tier1_hedge_trigger_micro = tier1_hedge_trigger_price
            .map(|p| MicroUsdc(((p * ONE_DOLLAR_MICRO as f64) + 1e-9).floor() as u64));

        let sim = Self {
            desc,
            candidate_id,
            book_up: BookMaintainer::new(Outcome::Up),
            book_dn: BookMaintainer::new(Outcome::Down),
            latest_up: None,
            latest_dn: None,
            market_book_up: BookMaintainer::new(Outcome::Up),
            market_book_dn: BookMaintainer::new(Outcome::Down),
            market_latest_up: None,
            market_latest_dn: None,
            fallback_up: FixedBook::<10>::empty(Outcome::Up),
            fallback_dn: FixedBook::<10>::empty(Outcome::Down),
            latest_spot: None,
            latest_twap_60s: None,
            strike_usd,
            pending_spot_ticks: Vec::with_capacity(64),
            pending_up_trades: Vec::with_capacity(32),
            pending_reset_epoch: false,
            pending_epoch_secs: None,
            explicit_winning_outcome: None,
            pending_tick_sync_ack: false,
            broker: FifoPaperBroker::new(broker_config),
            ledger,
            telemetry,
            harness,
            priority_rx,
            routine_rx,
            pending_feedback: Vec::with_capacity(16),
            v_max_micro,
            base_size_shares,
            kelly: None,
            kelly_state_path: None,
            kelly_start_bankroll_micro: None,
            kelly_halted: false,
            dynamic_slice_notional_micro: None,
            active_window_v_max_micro: v_max_micro,
            base_risk_config: RiskConfig {
                v_max_micro,
                base_order_size_shares: base_size_shares,
                min_order_size_shares,
                cap_tier1_reducing_to_delta,
                ..Default::default()
            },
            max_entry_prob,
            max_entry_price,
            tier1_hedge_trigger_micro,
            cap_tier1_reducing_to_delta,
            deficit_hedge_latch: DeficitHedgeOverrideLatch::new(),
            entry_toxicity: entry_toxicity_cfg.map(EntryToxicityTracker::new),
            exp_leg1_max_notional_micro: None,
            cumulative_merged_cost_micro: 0,
            step_count: 0,
            current_phase: None,
            current_tier: RiskTier::Tier1Normal,
            last_breaker: BreakerStatus::ArmActive,
            market_resolved_flag: false,
            epoch_settled: false,
            pending_settlement: None,
            pending_flatten: None,
            live_ordering_stats: LiveEventOrderingStats::default(),
            last_entry_gate_active_up: false,
            last_entry_gate_active_dn: false,
            window_start_entry_gate_evals: 0,
            window_start_entry_gate_activations: 0,
            window_start_entry_gate_suppressions: 0,
            window_start_entry_gate_cancels: 0,
            sum_window_realized_pnl_micro: 0,
            windows_total: 0,
            windows_complete: 0,
            windows_incomplete: 0,
            cum_residual_dust_shares_micro: 0,
            cum_residual_stranded_shares_micro: 0,
            epoch_num: 1,
            window_start_realized_micro: 0,
            window_start_fees_micro: 0,
            window_start_rebate_micro: 0,
            window_start_pairs_micro: 0,
            window_start_fills: 0,
            window_start_merges: 0,
            window_start_flatten_attempts: 0,
            window_start_flattens_executed: 0,
            window_start_flatten_shares_micro: 0,
            window_start_flatten_unavailable_ticks: 0,
            window_start_profit_cross_attempts: 0,
            window_start_profit_cross_filled: 0,
            window_start_profit_cross_unfilled: 0,
            window_start_profit_cross_shares_micro: 0,
            window_start_residual_dust_ticks: 0,
            window_start_merge_gain_micro: 0,
            window_start_positive_merge_gain_micro: 0,
            window_start_negative_merge_loss_micro: 0,
            window_start_markout_1s_sum_micro: 0,
            window_start_markout_1s_count: 0,
            window_start_markout_5s_sum_micro: 0,
            window_start_markout_5s_count: 0,
            window_max_abs_unpaired_micro: 0,
            reporter: LifecycleStreamReporter::new(display, theme::current())
                .with_verbose_latency(verbose_latency),
            stats: LifecycleReportStats {
                entry_gate_enabled: entry_toxicity_cfg.is_some(),
                entry_gate_mode: entry_toxicity_cfg.map(EntryToxicityConfig::mode_str),
                ..Default::default()
            },
        };
        let _ = sim.publish_registry_snapshot();
        Ok(sim)
    }

    fn with_exp_leg1_max_notional_micro(mut self, cap: Option<u64>) -> Self {
        self.exp_leg1_max_notional_micro = cap;
        self
    }

    fn risk_config_for_kelly_snapshot(
        &self,
        snap: &risk_lifecycle::KellySizingSnapshot,
    ) -> RiskConfig {
        RiskConfig {
            v_max_micro: snap.exposure_v_max_micro,
            dynamic_slice_notional_micro: (!snap.halted).then_some(snap.slice_notional_micro),
            kelly_halted: snap.halted,
            ..self.base_risk_config
        }
    }

    fn apply_kelly_snapshot(&mut self, snap: &risk_lifecycle::KellySizingSnapshot) {
        self.v_max_micro = snap.exposure_v_max_micro;
        self.dynamic_slice_notional_micro = (!snap.halted).then_some(snap.slice_notional_micro);
        self.kelly_halted = snap.halted;
        self.active_window_v_max_micro = snap.v_max_micro;
    }

    fn with_kelly(mut self, sizer: KellySizer, state_path: Option<PathBuf>) -> Self {
        let snap = sizer.snapshot();
        self.kelly_start_bankroll_micro = Some(sizer.bankroll_micro());
        self.apply_kelly_snapshot(&snap);
        self.kelly = Some(sizer);
        self.kelly_state_path = state_path;
        let _ = self.publish_registry_snapshot();
        self
    }

    fn build_registry_snapshot(&self) -> OrderRegistrySnapshot {
        let open_up_notional = self.broker.open_bid_notional(Outcome::Up);
        let open_dn_notional = self.broker.open_bid_notional(Outcome::Down);
        let open_up_shares = self.broker.open_bid_shares(Outcome::Up);
        let open_dn_shares = self.broker.open_bid_shares(Outcome::Down);

        let committed = self
            .ledger
            .cost_basis_up_micro
            .saturating_add(self.ledger.cost_basis_dn_micro)
            .saturating_add(open_up_notional)
            .saturating_add(open_dn_notional);

        let two_leg_budget = if let Some(ks) = &self.kelly {
            i128::from(ks.bankroll_micro())
                .saturating_add(i128::from(
                    self.ledger
                        .realized_pnl_micro
                        .saturating_sub(self.window_start_realized_micro),
                ))
                .max(0) as u64
        } else {
            i128::from(self.v_max_micro.0.saturating_mul(2))
                .saturating_add(i128::from(self.ledger.realized_pnl_micro))
                .max(0) as u64
        };
        let available_usdc_micro = MicroUsdc(two_leg_budget.saturating_sub(committed));

        OrderRegistrySnapshot {
            unhedged_up: self.ledger.filled_up,
            unhedged_dn: self.ledger.filled_dn,
            unhedged_cost_up_micro: MicroUsdc(self.ledger.cost_basis_up_micro),
            unhedged_cost_dn_micro: MicroUsdc(self.ledger.cost_basis_dn_micro),
            open_bid_notional_up: MicroUsdc(open_up_notional),
            open_bid_notional_dn: MicroUsdc(open_dn_notional),
            open_bid_shares_up: open_up_shares,
            open_bid_shares_dn: open_dn_shares,
            paired_cost_basis: MicroUsdc(self.cumulative_merged_cost_micro),
            available_usdc_micro,
        }
    }

    fn publish_registry_snapshot(&self) -> OrderRegistrySnapshot {
        let snapshot = self.build_registry_snapshot();
        self.harness.publish_registry_snapshot(snapshot);
        snapshot
    }

    fn observe_spot(&mut self, spot: f64, ev_ts_ms: u64) {
        if spot > 0.0 && spot.is_finite() {
            self.latest_spot = Some(spot);
            if self.strike_usd.is_none() {
                self.strike_usd = Some(spot);
            }
            self.pending_spot_ticks.push((ev_ts_ms, spot));
        }
    }

    fn on_binance_event(&mut self, ev: BinanceSpotEvent, ev_ts_ms: u64, now_ns: u64) {
        self.pending_feedback
            .push(RiskFeedback::BinanceHeartbeat { mono_ns: now_ns });
        let spot = match ev {
            BinanceSpotEvent::BookTicker { bid_e8, ask_e8, .. } => {
                (bid_e8 as f64 + ask_e8 as f64) / 200_000_000.0
            }
            BinanceSpotEvent::AggTrade { price_e8, .. } => price_e8 as f64 / 100_000_000.0,
        };
        self.observe_spot(spot, ev_ts_ms);
    }

    fn push_poly_heartbeat(&mut self, mono_ns: u64) {
        self.pending_feedback
            .push(RiskFeedback::PolyHeartbeat { mono_ns });
    }

    fn push_binance_heartbeat(&mut self, mono_ns: u64) {
        self.pending_feedback
            .push(RiskFeedback::BinanceHeartbeat { mono_ns });
    }

    fn on_oracle_event(&mut self, ev: OracleTwapEvent) {
        let (spot_e8, exch_ts_ms) = match ev {
            OracleTwapEvent::ChainlinkSpot {
                spot_e8,
                exch_ts_ms,
                ..
            } => (spot_e8, exch_ts_ms),
            OracleTwapEvent::ChainlinkTwap {
                twap_e8,
                spot_e8,
                exch_ts_ms,
                ..
            } => {
                let effective = if spot_e8 > 0 { spot_e8 } else { twap_e8 };
                (effective, exch_ts_ms)
            }
        };
        if spot_e8 > 0 {
            self.observe_spot(spot_e8 as f64 / 100_000_000.0, exch_ts_ms);
        }
    }

    fn on_health_event(&mut self, ev: FeedHealthEvent, now_ns: u64) {
        let map_feed = |feed: FeedId| match feed {
            FeedId::PolymarketClob => Some(TrackedFeed::Polymarket),
            FeedId::BinanceSpot => Some(TrackedFeed::Binance),
            FeedId::PolyBolt => None,
        };
        match ev {
            FeedHealthEvent::MarketResolved {
                feed: FeedId::PolymarketClob,
                ..
            } => {
                self.market_resolved_flag = true;
            }
            FeedHealthEvent::Connected { feed, .. } => {
                if let Some(tf) = map_feed(feed) {
                    self.pending_feedback.push(RiskFeedback::FeedHealth {
                        feed: tf,
                        transition: FeedHealthTransition::Connected,
                        mono_ns: now_ns,
                    });
                }
            }
            FeedHealthEvent::Ready { feed, .. } => {
                if let Some(tf) = map_feed(feed) {
                    self.pending_feedback.push(RiskFeedback::FeedHealth {
                        feed: tf,
                        transition: FeedHealthTransition::Ready,
                        mono_ns: now_ns,
                    });
                }
            }
            FeedHealthEvent::Disconnected { feed, .. } => {
                if let Some(tf) = map_feed(feed) {
                    self.stats.feed_disconnect_events =
                        self.stats.feed_disconnect_events.saturating_add(1);
                    self.pending_feedback.push(RiskFeedback::FeedHealth {
                        feed: tf,
                        transition: FeedHealthTransition::Disconnected,
                        mono_ns: now_ns,
                    });
                }
            }
            FeedHealthEvent::ResyncingRest { feed, .. } => {
                if let Some(tf) = map_feed(feed) {
                    self.pending_feedback.push(RiskFeedback::FeedHealth {
                        feed: tf,
                        transition: FeedHealthTransition::ResyncingRest,
                        mono_ns: now_ns,
                    });
                }
            }
            FeedHealthEvent::StaleTimeout { feed, .. } => {
                if let Some(tf) = map_feed(feed) {
                    self.pending_feedback.push(RiskFeedback::FeedHealth {
                        feed: tf,
                        transition: FeedHealthTransition::StaleTimeout,
                        mono_ns: now_ns,
                    });
                }
            }
            FeedHealthEvent::MarketResolved { .. }
            | FeedHealthEvent::RingOverflow { .. }
            | FeedHealthEvent::ParseWarning { .. } => {}
        }
    }

    fn on_poly_event(
        &mut self,
        ev: PolyMarketEvent,
        now_ms: u64,
        now_ns: u64,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
        self.advance_sim_time(now_ms, now_ns, jsonl)?;
        self.pending_feedback
            .push(RiskFeedback::PolyHeartbeat { mono_ns: now_ns });
        match ev {
            PolyMarketEvent::BookSnapshot {
                outcome,
                book,
                rx_mono_ns,
                exch_ts_ms,
                ..
            } => {
                let (applied, applied_market) = match outcome {
                    Outcome::Up => (
                        self.book_up
                            .apply_fixed_book_snapshot(&book, rx_mono_ns, exch_ts_ms),
                        self.market_book_up
                            .apply_fixed_book_snapshot(&book, rx_mono_ns, exch_ts_ms),
                    ),
                    Outcome::Down => (
                        self.book_dn
                            .apply_fixed_book_snapshot(&book, rx_mono_ns, exch_ts_ms),
                        self.market_book_dn
                            .apply_fixed_book_snapshot(&book, rx_mono_ns, exch_ts_ms),
                    ),
                };
                if let Ok(valid_market_book) = applied_market {
                    match outcome {
                        Outcome::Up => self.market_latest_up = Some(valid_market_book),
                        Outcome::Down => self.market_latest_dn = Some(valid_market_book),
                    }
                }
                if let Ok(valid_book) = applied {
                    match outcome {
                        Outcome::Up => self.latest_up = Some(valid_book),
                        Outcome::Down => self.latest_dn = Some(valid_book),
                    }
                    let fillable_prices = self.broker.fillable_prices(outcome, OrderSide::Buy);
                    let maintainer = match outcome {
                        Outcome::Up => &self.book_up,
                        Outcome::Down => &self.book_dn,
                    };
                    for active_price in fillable_prices {
                        match maintainer.depth_at(OrderSide::Buy, active_price) {
                            DepthLookup::Known(depth) => {
                                self.broker.on_book_update(
                                    outcome,
                                    OrderSide::Buy,
                                    active_price,
                                    depth,
                                    now_ms,
                                );
                            }
                            DepthLookup::Zero => {
                                self.broker.on_book_update(
                                    outcome,
                                    OrderSide::Buy,
                                    active_price,
                                    SharesMicro::ZERO,
                                    now_ms,
                                );
                            }
                            DepthLookup::Incomplete { .. } | DepthLookup::Missing => {}
                        }
                    }
                }
            }
            PolyMarketEvent::PriceChange {
                outcome,
                side,
                price,
                size,
                rx_mono_ns,
                exch_ts_ms,
                ..
            } => {
                match outcome {
                    Outcome::Up => {
                        let _ = self.book_up.apply_delta_allow_transient_cross(
                            side, price, size, rx_mono_ns, exch_ts_ms,
                        );
                        if !self.book_up.is_crossed()
                            && let Ok(top) = self.book_up.top_n::<10>()
                        {
                            self.latest_up = Some(top);
                        }
                        let _ = self.market_book_up.apply_delta_allow_transient_cross(
                            side, price, size, rx_mono_ns, exch_ts_ms,
                        );
                        if !self.market_book_up.is_crossed()
                            && let Ok(top) = self.market_book_up.top_n::<10>()
                        {
                            self.market_latest_up = Some(top);
                        }
                    }
                    Outcome::Down => {
                        let _ = self.book_dn.apply_delta_allow_transient_cross(
                            side, price, size, rx_mono_ns, exch_ts_ms,
                        );
                        if !self.book_dn.is_crossed()
                            && let Ok(top) = self.book_dn.top_n::<10>()
                        {
                            self.latest_dn = Some(top);
                        }
                        let _ = self.market_book_dn.apply_delta_allow_transient_cross(
                            side, price, size, rx_mono_ns, exch_ts_ms,
                        );
                        if !self.market_book_dn.is_crossed()
                            && let Ok(top) = self.market_book_dn.top_n::<10>()
                        {
                            self.market_latest_dn = Some(top);
                        }
                    }
                }
                if side == OrderSide::Buy {
                    let maintainer = match outcome {
                        Outcome::Up => &self.book_up,
                        Outcome::Down => &self.book_dn,
                    };
                    match maintainer.depth_at(OrderSide::Buy, price) {
                        DepthLookup::Known(depth) => {
                            self.broker
                                .on_book_update(outcome, side, price, depth, now_ms);
                        }
                        DepthLookup::Zero => {
                            self.broker.on_book_update(
                                outcome,
                                side,
                                price,
                                SharesMicro::ZERO,
                                now_ms,
                            );
                        }
                        DepthLookup::Incomplete { .. } | DepthLookup::Missing => {}
                    }
                }
            }
            PolyMarketEvent::LastTrade {
                outcome,
                side,
                price,
                size,
                ..
            } => {
                if outcome == Outcome::Up {
                    self.pending_up_trades.push(size);
                }
                if let Some(tracker) = self.entry_toxicity.as_mut() {
                    tracker.record_trade(now_ms, outcome, side, price.0, size.0);
                }
                let (fills, acks) = self
                    .broker
                    .on_public_trade_with_side_and_acks(outcome, side, price, size, now_ms);
                self.handle_broker_acks(acks, now_ms, now_ns, jsonl)?;
                for fill in &fills {
                    self.process_fill(fill, now_ms, now_ns, jsonl)?;
                }
            }
            PolyMarketEvent::TickSizeChange { new_tick_micro, .. } => {
                self.desc.tick_size_micro = new_tick_micro;
                self.pending_feedback
                    .push(RiskFeedback::TickSizeChange(new_tick_micro));
                self.pending_tick_sync_ack = true;
            }
            PolyMarketEvent::BestBidAsk { .. } => {}
        }
        let _ = self.publish_registry_snapshot();
        Ok(())
    }

    fn process_fill(
        &mut self,
        fill: &SimFill,
        now_ms: u64,
        now_ns: u64,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
        self.stats.fills_count = self.stats.fills_count.saturating_add(1);
        let tau_secs = self.desc.expiry_ts_ms.saturating_sub(now_ms) / 1000;
        let (mut q_up, mut q_dn) = (self.ledger.filled_up, self.ledger.filled_dn);
        match (fill.outcome, fill.side) {
            (Outcome::Up, OrderSide::Buy) => {
                q_up =
                    SharesMicro::from_raw(q_up.as_u64().saturating_add(fill.filled_shares.as_u64()))
            }
            (Outcome::Up, OrderSide::Sell) => q_up = q_up.saturating_sub(fill.filled_shares),
            (Outcome::Down, OrderSide::Buy) => {
                q_dn =
                    SharesMicro::from_raw(q_dn.as_u64().saturating_add(fill.filled_shares.as_u64()))
            }
            (Outcome::Down, OrderSide::Sell) => q_dn = q_dn.saturating_sub(fill.filled_shares),
        }
        print_lifecycle_fill(
            now_ms,
            tau_secs,
            self.current_tier,
            fill,
            q_up,
            q_dn,
            self.ledger.realized_pnl_micro,
        );
        let fill_meta = if let Some(ord) = self.broker.get_order(fill.sim_id) {
            let is_partial_fill = ord.remaining_size.0 > 0;
            FillTelemetryMeta {
                submitted_at_ms: ord.created_at_ms,
                ack_at_ms: ord.acked_at_ms,
                cancel_requested_at_ms: ord.cancel_requested_at_ms,
                is_partial_fill,
                order_original_size_micro: ord.original_size.0,
                order_remaining_size_micro: ord.remaining_size.0,
                queue_depth_state: ord.queue_depth_state.as_str(),
                volume_ahead_at_submit_micro: match ord.queue_depth_state {
                    QueueDepthState::Known | QueueDepthState::Zero => {
                        Some(ord.initial_volume_ahead.0)
                    }
                    QueueDepthState::Incomplete | QueueDepthState::Missing => None,
                },
            }
        } else {
            FillTelemetryMeta {
                submitted_at_ms: fill.fill_ts_ms,
                ack_at_ms: Some(fill.fill_ts_ms),
                cancel_requested_at_ms: None,
                is_partial_fill: false,
                order_original_size_micro: fill.filled_shares.0,
                order_remaining_size_micro: 0,
                queue_depth_state: "known",
                volume_ahead_at_submit_micro: Some(0),
            }
        };
        if fill_meta.is_partial_fill {
            self.stats.partial_fills_count = self.stats.partial_fills_count.saturating_add(1);
        } else {
            self.stats.full_fills_count = self.stats.full_fills_count.saturating_add(1);
        }
        record_lifecycle_fill_jsonl(jsonl, now_ms, now_ns, &self.desc.slug, fill, fill_meta)?;

        let inv_before = self.ledger.net_inventory();
        if let Some(merge) = self.ledger.record_fill(fill)? {
            self.record_merge_event(&merge, MergeProvenance::maker(), now_ms, now_ns, jsonl)?;
        }
        self.update_window_max_unpaired();
        let inv_after = self.ledger.net_inventory();
        if inv_after.0.unsigned_abs() < self.desc.min_order_size_micro.as_u64() {
            // A fill can flatten the position between pricing ticks; drop any stale override.
            self.deficit_hedge_latch.reset();
        }

        let mid_at_fill = match fill.outcome {
            Outcome::Up => self
                .latest_up
                .as_ref()
                .and_then(fixed_book_mid)
                .unwrap_or(fill.price),
            Outcome::Down => self
                .latest_dn
                .as_ref()
                .and_then(fixed_book_mid)
                .unwrap_or(fill.price),
        };
        self.telemetry
            .record_fill(fill, inv_before, inv_after, mid_at_fill);

        self.pending_feedback.push(RiskFeedback::OnFill {
            outcome: fill.outcome,
            order_id: fill.sim_id.to_string(),
            filled_shares: fill.filled_shares,
        });
        if let Some(ord) = self.broker.get_order(fill.sim_id)
            && ord.status == SimOrderStatus::Filled
            && ord.cancel_requested_at_ms.is_some()
            && self
                .broker
                .active_order(fill.outcome, OrderSide::Buy)
                .is_none()
        {
            self.pending_feedback.push(RiskFeedback::OnCancelAck {
                outcome: fill.outcome,
            });
        }
        Ok(())
    }

    fn record_merge_event(
        &mut self,
        merge: &MergeEvent,
        provenance: MergeProvenance,
        now_ms: u64,
        now_ns: u64,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
        self.stats.merges_count = self.stats.merges_count.saturating_add(1);
        self.stats.total_pairs_merged = self.ledger.total_pairs_merged;
        let merged_cost = (u128::from(merge.pair_cost.0)
            .saturating_mul(u128::from(merge.merged_pairs.0))
            / u128::from(ONE_SHARE_MICRO)) as u64;
        self.cumulative_merged_cost_micro = self
            .cumulative_merged_cost_micro
            .saturating_add(merged_cost);
        print_lifecycle_merge(
            now_ms,
            self.desc.expiry_ts_ms.saturating_sub(now_ms) / 1000,
            self.current_phase,
            self.current_tier,
            merge,
            self.ledger.total_pairs_merged,
        );
        record_lifecycle_merge_jsonl(
            jsonl,
            now_ms,
            now_ns,
            &self.desc.slug,
            merge,
            self.ledger.total_pairs_merged,
            provenance,
        )?;
        Ok(())
    }

    fn book_ref(&self, outcome: Outcome) -> &FixedBook<10> {
        match outcome {
            Outcome::Up => self.latest_up.as_ref().unwrap_or(&self.fallback_up),
            Outcome::Down => self.latest_dn.as_ref().unwrap_or(&self.fallback_dn),
        }
    }

    fn update_window_max_unpaired(&mut self) {
        let unpaired = self.ledger.filled_up.0.abs_diff(self.ledger.filled_dn.0);
        self.window_max_abs_unpaired_micro = self.window_max_abs_unpaired_micro.max(unpaired);
    }

    /// Consumes L2 depth filled by a simulated taker flatten so subsequent 10Hz ticks do not
    /// repeatedly fill against already-depleted book levels before the next market update.
    fn consume_book_liquidity(
        &mut self,
        outcome: Outcome,
        side: OrderSide,
        fills: &[(MicroUsdc, u64)],
        now_ms: u64,
        now_ns: u64,
    ) -> Result<(), Box<dyn Error>> {
        let book_side = match side {
            OrderSide::Buy => OrderSide::Sell,
            OrderSide::Sell => OrderSide::Buy,
        };
        let updates: Vec<(MicroUsdc, u64)> = {
            let book = self.book_ref(outcome);
            let levels = match book_side {
                OrderSide::Buy => book.bids_slice(),
                OrderSide::Sell => book.asks_slice(),
            };
            fills
                .iter()
                .map(|&(price, filled)| {
                    let current = levels
                        .iter()
                        .find(|l| l.price == price)
                        .map_or(0, |l| l.size.0);
                    (price, current.saturating_sub(filled))
                })
                .collect()
        };
        let (maintainer, latest) = match outcome {
            Outcome::Up => (&mut self.book_up, &mut self.latest_up),
            Outcome::Down => (&mut self.book_dn, &mut self.latest_dn),
        };
        for &(price, remaining) in &updates {
            maintainer.apply_delta_allow_transient_cross(
                book_side,
                price,
                SharesMicro(remaining),
                now_ns,
                now_ms,
            )?;
        }
        if !maintainer.is_crossed() {
            *latest = Some(maintainer.top_n::<10>()?);
        } else if let Some(prev) = *latest {
            // Keep cached snapshot uncrossed while consuming filled levels even during a transient cross.
            let filter_side = |slice: &[BookLevel], target_side: OrderSide| -> Vec<BookLevel> {
                slice
                    .iter()
                    .filter_map(|lvl| {
                        let rem = if target_side == book_side {
                            updates
                                .iter()
                                .find(|&&(p, _)| p == lvl.price)
                                .map_or(lvl.size.0, |&(_, r)| r)
                        } else {
                            lvl.size.0
                        };
                        (rem > 0).then_some(BookLevel {
                            price: lvl.price,
                            size: SharesMicro(rem),
                        })
                    })
                    .collect()
            };
            let next_bids = filter_side(prev.bids_slice(), OrderSide::Buy);
            let next_asks = filter_side(prev.asks_slice(), OrderSide::Sell);
            *latest = Some(FixedBook::<10>::try_from_slices(
                outcome, &next_bids, &next_asks, now_ns, now_ms,
            )?);
        }
        Ok(())
    }

    /// Enforces `--v-max` and `--base-size` limits consistently on resting order submissions.
    fn cap_order_size_for_leg(
        &self,
        outcome: Outcome,
        price: MicroUsdc,
        requested: SharesMicro,
    ) -> Option<SharesMicro> {
        if price.0 == 0 || requested.0 == 0 {
            return None;
        }
        let (unhedged_leg, unhedged_cost_leg, unhedged_opp) = match outcome {
            Outcome::Up => (
                self.ledger.filled_up,
                self.ledger.cost_basis_up_micro,
                self.ledger.filled_dn,
            ),
            Outcome::Down => (
                self.ledger.filled_dn,
                self.ledger.cost_basis_dn_micro,
                self.ledger.filled_up,
            ),
        };
        let is_real_hedge =
            unhedged_opp.as_u64().saturating_sub(unhedged_leg.as_u64()) >= ONE_SHARE_MICRO;
        if self.kelly_halted && !is_real_hedge {
            return None;
        }
        let is_reducing = unhedged_opp > unhedged_leg;
        let effective_base = match self.dynamic_slice_notional_micro {
            Some(slice) if !self.kelly_halted => price_adjusted_base_shares(
                self.v_max_micro,
                slice,
                price,
                self.desc
                    .min_order_size_micro
                    .as_u64()
                    .div_ceil(ONE_SHARE_MICRO)
                    .max(1),
            ),
            _ => self.base_size_shares,
        };
        let base_cap_shares = if is_reducing {
            ((effective_base as f64) * 2.5).floor() as u64
        } else {
            effective_base
        };
        let max_base = SharesMicro::from_raw(base_cap_shares.saturating_mul(ONE_SHARE_MICRO));

        let remaining_v_max = self.v_max_micro.0.saturating_sub(unhedged_cost_leg);
        let max_by_v_max_whole = remaining_v_max / price.0;
        let max_by_v_max =
            SharesMicro::from_raw(max_by_v_max_whole.saturating_mul(ONE_SHARE_MICRO));

        let q_max_whole = self.v_max_micro.0 / price.0;
        let q_max = SharesMicro::from_raw(q_max_whole.saturating_mul(ONE_SHARE_MICRO));
        let remaining_q_cap =
            SharesMicro::from_raw(q_max.as_u64().saturating_sub(unhedged_leg.as_u64()));

        let hedge_only_cap =
            if math_engine::is_entry_guarded(price, self.max_entry_prob, self.max_entry_price) {
                SharesMicro::from_raw(unhedged_opp.as_u64().saturating_sub(unhedged_leg.as_u64()))
            } else {
                requested
            };

        let leg1_notional_cap = if let Some(max_notional_micro) = self.exp_leg1_max_notional_micro
            && !is_real_hedge
        {
            let remaining_leg1 = max_notional_micro.saturating_sub(unhedged_cost_leg);
            let max_leg1_whole = remaining_leg1 / price.0;
            SharesMicro::from_raw(max_leg1_whole.saturating_mul(ONE_SHARE_MICRO))
        } else {
            requested
        };

        let capped = requested
            .min(max_base)
            .min(max_by_v_max)
            .min(remaining_q_cap)
            .min(hedge_only_cap)
            .min(leg1_notional_cap);
        if capped < self.desc.min_order_size_micro {
            None
        } else {
            Some(capped)
        }
    }

    fn flatten_latency_ms(&self) -> u64 {
        let wire = self.broker.config().order_latency_ms;
        if wire == 0 {
            0
        } else {
            wire.saturating_add(self.desc.taker_delay_ms)
        }
    }

    fn has_any_active_broker_order(&self, outcome: Outcome, side: OrderSide) -> bool {
        self.broker
            .orders()
            .values()
            .any(|o| o.outcome == outcome && o.side == side && o.status.is_active())
    }

    #[allow(clippy::too_many_arguments)]
    fn record_order_lifecycle_for_order(
        &self,
        jsonl: &mut JsonlWriter,
        now_ms: u64,
        now_ns: u64,
        sim_id: u64,
        event_kind: &str,
        cancel_ack_at_ms: Option<u64>,
        cancel_latency_ms: Option<u64>,
    ) -> Result<(), Box<dyn Error>> {
        let Some(ord) = self.broker.get_order(sim_id) else {
            return Ok(());
        };
        let volume_ahead_micro = match ord.queue_depth_state {
            QueueDepthState::Known | QueueDepthState::Zero => Some(ord.initial_volume_ahead.0),
            QueueDepthState::Incomplete | QueueDepthState::Missing => None,
        };
        record_order_lifecycle_jsonl(
            jsonl,
            now_ms,
            now_ns,
            &OrderLifecycleEvent {
                market_slug: &self.desc.slug,
                event_kind,
                sim_id,
                outcome: ord.outcome,
                side: ord.side.as_str(),
                price_micro: ord.price.0,
                size_micro: ord.original_size.0,
                submitted_at_ms: ord.created_at_ms,
                ack_at_ms: ord.acked_at_ms,
                cancel_requested_at_ms: ord.cancel_requested_at_ms,
                cancel_ack_at_ms,
                cancel_latency_ms,
                queue_depth_state: ord.queue_depth_state.as_str(),
                volume_ahead_micro,
            },
        )
    }

    fn record_cancel_initiated_lifecycle(
        &mut self,
        sim_id: u64,
        now_ms: u64,
        now_ns: u64,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
        self.record_order_lifecycle_for_order(
            jsonl,
            now_ms,
            now_ns,
            sim_id,
            "cancel_requested",
            None,
            None,
        )?;
        if self
            .broker
            .get_order(sim_id)
            .is_some_and(|o| o.status == SimOrderStatus::Cancelled)
        {
            self.stats.cancel_latency_samples = self.stats.cancel_latency_samples.saturating_add(1);
            self.record_order_lifecycle_for_order(
                jsonl,
                now_ms,
                now_ns,
                sim_id,
                "cancel_ack",
                Some(now_ms),
                Some(0),
            )?;
        }
        Ok(())
    }

    fn handle_broker_acks(
        &mut self,
        acks: Vec<BrokerAckEvent>,
        now_ms: u64,
        now_ns: u64,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
        for ack in acks {
            match ack {
                BrokerAckEvent::CancelAck {
                    sim_id,
                    outcome,
                    cancel_requested_at_ms,
                    cancel_ack_at_ms,
                    ..
                } => {
                    self.pending_feedback
                        .push(RiskFeedback::OnCancelAck { outcome });
                    let cancel_lat =
                        cancel_requested_at_ms.map(|req| cancel_ack_at_ms.saturating_sub(req));
                    if let Some(lat) = cancel_lat {
                        self.stats.cancel_latency_samples =
                            self.stats.cancel_latency_samples.saturating_add(1);
                        self.stats.max_cancel_latency_ms =
                            self.stats.max_cancel_latency_ms.max(lat);
                    }
                    self.record_order_lifecycle_for_order(
                        jsonl,
                        now_ms,
                        now_ns,
                        sim_id,
                        "cancel_ack",
                        Some(cancel_ack_at_ms),
                        cancel_lat,
                    )?;
                }
                BrokerAckEvent::PlaceAck {
                    outcome,
                    sim_id,
                    price,
                    size,
                    ..
                } => {
                    self.pending_feedback.push(RiskFeedback::OnPlaceAck {
                        outcome,
                        order_id: sim_id.to_string(),
                        price,
                        size,
                    });
                    self.record_order_lifecycle_for_order(
                        jsonl,
                        now_ms,
                        now_ns,
                        sim_id,
                        "place_ack",
                        None,
                        None,
                    )?;
                }
            }
        }
        Ok(())
    }

    fn advance_sim_time(
        &mut self,
        now_ms: u64,
        now_ns: u64,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
        let acks = self.broker.update_time_with_acks(now_ms);
        self.handle_broker_acks(acks, now_ms, now_ns, jsonl)?;
        self.process_due_pending_flatten(now_ms, now_ns, jsonl)?;
        let _ = self.publish_registry_snapshot();
        Ok(())
    }

    fn process_due_pending_flatten(
        &mut self,
        now_ms: u64,
        now_ns: u64,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
        let Some(due) = self
            .pending_flatten
            .as_ref()
            .is_some_and(|pf| now_ms >= pf.execute_at_ms)
            .then(|| self.pending_flatten.take())
            .flatten()
        else {
            return Ok(());
        };

        match due.kind {
            PendingFlattenKind::Emergency => {
                self.stats.flatten_attempts = self.stats.flatten_attempts.saturating_add(1);
            }
            PendingFlattenKind::ProfitableCross => {
                self.stats.profit_cross_attempts =
                    self.stats.profit_cross_attempts.saturating_add(1);
            }
        }
        let book_is_crossed = match due.outcome {
            Outcome::Up => self.book_up.is_crossed(),
            Outcome::Down => self.book_dn.is_crossed(),
        };
        if book_is_crossed {
            match due.kind {
                PendingFlattenKind::Emergency => {
                    self.stats.flatten_failures = self.stats.flatten_failures.saturating_add(1);
                }
                PendingFlattenKind::ProfitableCross => {
                    self.stats.profit_cross_unfilled =
                        self.stats.profit_cross_unfilled.saturating_add(1);
                    self.pending_feedback
                        .push(RiskFeedback::ProfitCrossUnfilled { now_ms });
                }
            }
            record_lifecycle_flatten_unfilled_jsonl(
                jsonl,
                now_ms,
                now_ns,
                &self.desc.slug,
                due.outcome,
                due.side,
                due.limit_price,
                SharesMicro(due.requested_shares),
                due.submitted_at_ms,
                now_ms,
                now_ms.saturating_sub(due.submitted_at_ms),
                "Book crossed; deferred FAK matching",
            )?;
            self.pending_feedback
                .push(RiskFeedback::ClearFlattenInFlight);
            let _ = self.publish_registry_snapshot();
            return Ok(());
        }

        let (target_shares, opposite_shares) = match due.outcome {
            Outcome::Up => (self.ledger.filled_up, self.ledger.filled_dn),
            Outcome::Down => (self.ledger.filled_dn, self.ledger.filled_up),
        };
        let remaining_delta = match due.side {
            OrderSide::Buy => opposite_shares.0.saturating_sub(target_shares.0),
            OrderSide::Sell => target_shares.0.saturating_sub(opposite_shares.0),
        };
        let exec_requested = due.requested_shares.min(remaining_delta);

        if exec_requested == 0 {
            if due.kind == PendingFlattenKind::ProfitableCross {
                // Inventory already balanced mid-flight: record a terminal disposition so
                // attempts == filled + unfilled, but do not arm the unfilled cooldown.
                self.stats.profit_cross_unfilled =
                    self.stats.profit_cross_unfilled.saturating_add(1);
            }
            self.pending_feedback
                .push(RiskFeedback::ClearFlattenInFlight);
            let _ = self.publish_registry_snapshot();
            return Ok(());
        }

        let fills = match_fak_against_book(
            self.book_ref(due.outcome),
            due.side,
            due.limit_price,
            exec_requested,
        );
        let mut total_filled_micro = 0_u64;
        let mut total_fee_micro = 0_u64;
        let mut total_notional_u128 = 0_u128;
        for &(fill_price, fill_shares) in &fills {
            if fill_shares == 0 {
                continue;
            }
            let (fee, merge_opt) = self.ledger.record_taker_flatten_with_merge(
                due.outcome,
                due.side,
                fill_price,
                SharesMicro(fill_shares),
            )?;
            if let Some(merge) = merge_opt {
                let provenance = match due.kind {
                    PendingFlattenKind::Emergency => MergeProvenance::taker_flatten(fee.0),
                    PendingFlattenKind::ProfitableCross => MergeProvenance::profit_cross(fee.0),
                };
                self.record_merge_event(&merge, provenance, now_ms, now_ns, jsonl)?;
            }
            total_filled_micro = total_filled_micro.saturating_add(fill_shares);
            total_fee_micro = total_fee_micro.saturating_add(fee.0);
            total_notional_u128 = total_notional_u128
                .saturating_add(u128::from(fill_price.0).saturating_mul(u128::from(fill_shares)));
        }

        if total_filled_micro > 0 {
            self.consume_book_liquidity(due.outcome, due.side, &fills, now_ms, now_ns)?;
            match due.kind {
                PendingFlattenKind::Emergency => {
                    self.stats.flattens_executed = self.stats.flattens_executed.saturating_add(1);
                    self.stats.flatten_shares_filled_micro = self
                        .stats
                        .flatten_shares_filled_micro
                        .saturating_add(total_filled_micro);
                }
                PendingFlattenKind::ProfitableCross => {
                    self.stats.profit_cross_filled =
                        self.stats.profit_cross_filled.saturating_add(1);
                    self.stats.profit_cross_shares_filled_micro = self
                        .stats
                        .profit_cross_shares_filled_micro
                        .saturating_add(total_filled_micro);
                }
            }
            self.update_window_max_unpaired();
            let vwap_price =
                MicroUsdc((total_notional_u128 / u128::from(total_filled_micro)) as u64);
            let tau_secs = self
                .desc
                .expiry_ts_ms
                .saturating_sub(now_ms)
                .checked_div(1000)
                .unwrap_or(due.tau_secs_at_submit);
            print_lifecycle_flatten(
                now_ms,
                tau_secs,
                self.current_tier,
                due.outcome,
                due.side,
                vwap_price,
                SharesMicro(total_filled_micro),
                MicroUsdc(total_fee_micro),
                &due.reason,
            );
            record_lifecycle_flatten_jsonl(
                jsonl,
                now_ms,
                now_ns,
                &self.desc.slug,
                due.outcome,
                due.side,
                vwap_price,
                SharesMicro(total_filled_micro),
                SharesMicro(exec_requested),
                total_fee_micro,
                self.ledger.realized_pnl_micro,
                due.submitted_at_ms,
                now_ms,
                now_ms.saturating_sub(due.submitted_at_ms),
                &due.reason,
            )?;
        } else {
            match due.kind {
                PendingFlattenKind::Emergency => {
                    self.stats.flatten_failures = self.stats.flatten_failures.saturating_add(1);
                }
                PendingFlattenKind::ProfitableCross => {
                    self.stats.profit_cross_unfilled =
                        self.stats.profit_cross_unfilled.saturating_add(1);
                    self.pending_feedback
                        .push(RiskFeedback::ProfitCrossUnfilled { now_ms });
                }
            }
            record_lifecycle_flatten_unfilled_jsonl(
                jsonl,
                now_ms,
                now_ns,
                &self.desc.slug,
                due.outcome,
                due.side,
                due.limit_price,
                SharesMicro(exec_requested),
                due.submitted_at_ms,
                now_ms,
                now_ms.saturating_sub(due.submitted_at_ms),
                &due.reason,
            )?;
        }

        self.pending_feedback
            .push(RiskFeedback::ClearFlattenInFlight);
        let _ = self.publish_registry_snapshot();
        Ok(())
    }

    fn cancel_pending_flatten_unfilled(
        &mut self,
        now_ms: u64,
        now_ns: u64,
        reason: &str,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
        if let Some(pf) = self.pending_flatten.take() {
            match pf.kind {
                PendingFlattenKind::Emergency => {
                    self.stats.flatten_failures = self.stats.flatten_failures.saturating_add(1);
                }
                PendingFlattenKind::ProfitableCross => {
                    // Canceled before its due time (e.g. EOF settlement): count the attempt
                    // so every submitted hedge has exactly one recorded disposition.
                    self.stats.profit_cross_attempts =
                        self.stats.profit_cross_attempts.saturating_add(1);
                    self.stats.profit_cross_unfilled =
                        self.stats.profit_cross_unfilled.saturating_add(1);
                    self.pending_feedback
                        .push(RiskFeedback::ProfitCrossUnfilled { now_ms });
                }
            }
            record_lifecycle_flatten_unfilled_jsonl(
                jsonl,
                now_ms,
                now_ns,
                &self.desc.slug,
                pf.outcome,
                pf.side,
                pf.limit_price,
                SharesMicro(pf.requested_shares),
                pf.submitted_at_ms,
                now_ms,
                now_ms.saturating_sub(pf.submitted_at_ms),
                reason,
            )?;
            self.pending_feedback
                .push(RiskFeedback::ClearFlattenInFlight);
        }
        Ok(())
    }

    fn submit_broker_order(
        &mut self,
        outcome: Outcome,
        price: MicroUsdc,
        requested_size: SharesMicro,
        now_ms: u64,
    ) -> Option<(u64, SharesMicro)> {
        let size = self.cap_order_size_for_leg(outcome, price, requested_size)?;
        let maintainer = match outcome {
            Outcome::Up => &self.book_up,
            Outcome::Down => &self.book_dn,
        };
        let best_bid = maintainer
            .best_bid()
            .map(|l| l.price)
            .or_else(|| self.book_ref(outcome).best_bid().map(|l| l.price));
        let best_ask = maintainer
            .best_ask()
            .map(|l| l.price)
            .or_else(|| self.book_ref(outcome).best_ask().map(|l| l.price));
        let (depth, queue_depth_state) = match maintainer.depth_at(OrderSide::Buy, price) {
            DepthLookup::Known(sz) => (sz, QueueDepthState::Known),
            DepthLookup::Zero => (SharesMicro::ZERO, QueueDepthState::Zero),
            DepthLookup::Incomplete { visible_depth } => (
                visible_depth.unwrap_or(SharesMicro::ZERO),
                QueueDepthState::Incomplete,
            ),
            DepthLookup::Missing => (SharesMicro::ZERO, QueueDepthState::Missing),
        };
        match self.broker.submit_new_with_depth_state(
            NewOrderParams {
                outcome,
                side: OrderSide::Buy,
                price,
                size,
                now_ms,
                current_best_bid: best_bid,
                current_best_ask: best_ask,
                book_depth_at_price: depth,
            },
            queue_depth_state,
        ) {
            Ok(sim_id) => {
                if matches!(
                    queue_depth_state,
                    QueueDepthState::Incomplete | QueueDepthState::Missing
                ) {
                    self.stats.unknown_depth_submissions =
                        self.stats.unknown_depth_submissions.saturating_add(1);
                }
                Some((sim_id, size))
            }
            Err(_) => None,
        }
    }

    fn cancel_all_resting_orders(&mut self, now_ms: u64) -> Vec<(Outcome, u64)> {
        let mut active: Vec<(Outcome, u64)> = self
            .broker
            .orders()
            .values()
            .filter(|o| {
                matches!(
                    o.status,
                    SimOrderStatus::PendingPlace { .. } | SimOrderStatus::Live
                )
            })
            .map(|o| (o.outcome, o.sim_id))
            .collect();
        active.sort_by_key(|(_, sim_id)| *sim_id);
        let mut canceled = Vec::with_capacity(active.len());
        for (outcome, sim_id) in active {
            if self.broker.cancel(sim_id, now_ms).is_ok() {
                canceled.push((outcome, sim_id));
            }
        }
        canceled
    }

    fn cancel_all_and_record(
        &mut self,
        params: CancelAllParams<'_>,
        jsonl: &mut JsonlWriter,
    ) -> Result<usize, Box<dyn Error>> {
        let canceled = self.cancel_all_resting_orders(params.now_ms);
        let canceled_count = canceled.len();
        self.stats.orders_canceled = self.stats.orders_canceled.saturating_add(canceled_count);
        let telemetry = params
            .r_trace
            .map(OrderActionTelemetry::from_trace)
            .unwrap_or_default();

        for (outcome, sim_id) in canceled {
            self.record_cancel_initiated_lifecycle(sim_id, params.now_ms, params.now_ns, jsonl)?;
            let id_str = sim_id.to_string();
            let already_in_trace = params.r_trace.is_some_and(|t| {
                let act = match outcome {
                    Outcome::Up => &t.action_up,
                    Outcome::Down => &t.action_dn,
                };
                matches!(act, OrderAction::Cancel { order_id, .. } if *order_id == id_str)
            });
            if !already_in_trace {
                record_order_action_jsonl(
                    jsonl,
                    params.now_ms,
                    params.now_ns,
                    outcome,
                    &OrderAction::Cancel {
                        outcome,
                        order_id: id_str,
                        reason: params.cancel_reason,
                    },
                    params.tau_secs,
                    telemetry,
                )?;
            }
        }

        if canceled_count > 0 {
            record_cancel_all_jsonl(
                jsonl,
                params.now_ms,
                params.now_ns,
                CancelAllRecord {
                    market_slug: &self.desc.slug,
                    phase: params.r_trace.map(|t| t.phase).or(self.current_phase),
                    tau_secs: params.tau_secs,
                    canceled_count,
                    flatten_in_flight: params.r_trace.map(|t| t.flatten_in_flight),
                    best_bid_up: params.r_trace.and_then(|t| t.best_bid_up),
                    best_ask_up: params.r_trace.and_then(|t| t.best_ask_up),
                    best_bid_dn: params.r_trace.and_then(|t| t.best_bid_dn),
                    best_ask_dn: params.r_trace.and_then(|t| t.best_ask_dn),
                    reason: params.reason_str,
                },
            )?;
        }

        Ok(canceled_count)
    }

    fn cancel_leg_order(&mut self, outcome: Outcome, order_id: &str, now_ms: u64) -> bool {
        let sim_id_opt = order_id.parse::<u64>().ok().or_else(|| {
            self.broker
                .active_order(outcome, OrderSide::Buy)
                .map(|o| o.sim_id)
        });
        if let Some(sim_id) = sim_id_opt {
            if let Some(order) = self.broker.orders().get(&sim_id)
                && matches!(
                    order.status,
                    SimOrderStatus::PendingCancel { .. }
                        | SimOrderStatus::PendingPlaceThenCancel { .. }
                        | SimOrderStatus::Cancelled
                )
            {
                return false;
            }
            return self.broker.cancel(sim_id, now_ms).is_ok();
        }
        false
    }

    fn execute_commands(
        &mut self,
        now_ms: u64,
        now_ns: u64,
        tau_secs: u64,
        r_trace: Option<&RiskActorTrace>,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
        let telemetry = r_trace
            .map(OrderActionTelemetry::from_trace)
            .unwrap_or_default();

        while let Ok(cmd) = self.priority_rx.try_recv() {
            match cmd {
                ExecutionCommand::CancelAll { reason } => {
                    let cancel_reason = if r_trace
                        .is_some_and(|t| matches!(t.breaker, BreakerStatus::Tripped { .. }))
                    {
                        CancelReason::CircuitBreaker
                    } else {
                        CancelReason::LifecycleLockout
                    };
                    let _ = self.cancel_all_and_record(
                        CancelAllParams {
                            now_ms,
                            now_ns,
                            tau_secs,
                            cancel_reason,
                            reason_str: &reason,
                            r_trace,
                        },
                        jsonl,
                    )?;
                    for outcome in [Outcome::Up, Outcome::Down] {
                        if !self.has_any_active_broker_order(outcome, OrderSide::Buy) {
                            self.pending_feedback
                                .push(RiskFeedback::OnCancelAck { outcome });
                        }
                    }
                }
                ExecutionCommand::Cancel {
                    outcome, order_id, ..
                } => {
                    let canceled_now = if self.cancel_leg_order(outcome, &order_id, now_ms) {
                        self.stats.orders_canceled = self.stats.orders_canceled.saturating_add(1);
                        if let Ok(sim_id) = order_id.parse::<u64>() {
                            self.record_cancel_initiated_lifecycle(sim_id, now_ms, now_ns, jsonl)?;
                            self.broker
                                .get_order(sim_id)
                                .is_some_and(|o| o.status == SimOrderStatus::Cancelled)
                        } else {
                            !self.has_any_active_broker_order(outcome, OrderSide::Buy)
                        }
                    } else {
                        !self.has_any_active_broker_order(outcome, OrderSide::Buy)
                    };
                    if canceled_now {
                        self.pending_feedback
                            .push(RiskFeedback::OnCancelAck { outcome });
                    }
                }
                ExecutionCommand::ExecuteFlattenFak {
                    outcome,
                    price,
                    size,
                    reason,
                } => {
                    let kind = if is_profitable_cross_reason(&reason) {
                        PendingFlattenKind::ProfitableCross
                    } else {
                        PendingFlattenKind::Emergency
                    };
                    let cancel_reason = match kind {
                        PendingFlattenKind::Emergency => CancelReason::LifecycleLockout,
                        PendingFlattenKind::ProfitableCross => CancelReason::CrossesBook,
                    };
                    let _ = self.cancel_all_and_record(
                        CancelAllParams {
                            now_ms,
                            now_ns,
                            tau_secs,
                            cancel_reason,
                            reason_str: &reason,
                            r_trace,
                        },
                        jsonl,
                    )?;
                    for o in [Outcome::Up, Outcome::Down] {
                        if !self.has_any_active_broker_order(o, OrderSide::Buy) {
                            self.pending_feedback
                                .push(RiskFeedback::OnCancelAck { outcome: o });
                        }
                    }

                    let (target_shares, opposite_shares) = match outcome {
                        Outcome::Up => (self.ledger.filled_up, self.ledger.filled_dn),
                        Outcome::Down => (self.ledger.filled_dn, self.ledger.filled_up),
                    };
                    let net_delta = target_shares.0.abs_diff(opposite_shares.0);
                    let requested_shares = size.0.min(net_delta);
                    let side = if target_shares > opposite_shares {
                        OrderSide::Sell
                    } else {
                        OrderSide::Buy
                    };

                    if requested_shares > 0 {
                        if self.pending_flatten.is_none() {
                            let execute_at_ms = now_ms.saturating_add(self.flatten_latency_ms());
                            self.pending_flatten = Some(PendingFlattenFak {
                                kind,
                                outcome,
                                side,
                                limit_price: price,
                                requested_shares,
                                reason,
                                submitted_at_ms: now_ms,
                                execute_at_ms,
                                tau_secs_at_submit: tau_secs,
                            });
                        }
                    } else {
                        self.pending_feedback
                            .push(RiskFeedback::ClearFlattenInFlight);
                    }
                }
                _ => {}
            }
        }

        while let Ok(cmd) = self.routine_rx.try_recv() {
            match cmd {
                ExecutionCommand::SubmitNew {
                    outcome,
                    price,
                    size,
                } => {
                    if let Some(existing_id) = self
                        .broker
                        .active_order(outcome, OrderSide::Buy)
                        .map(|o| o.sim_id)
                        && self.broker.cancel(existing_id, now_ms).is_ok()
                    {
                        self.stats.orders_canceled = self.stats.orders_canceled.saturating_add(1);
                        self.record_cancel_initiated_lifecycle(existing_id, now_ms, now_ns, jsonl)?;
                        record_order_action_jsonl(
                            jsonl,
                            now_ms,
                            now_ns,
                            outcome,
                            &OrderAction::Cancel {
                                outcome,
                                order_id: existing_id.to_string(),
                                reason: CancelReason::RiskSuppressed,
                            },
                            tau_secs,
                            telemetry,
                        )?;
                    }
                    if let Some((sim_id, capped_size)) =
                        self.submit_broker_order(outcome, price, size, now_ms)
                    {
                        self.stats.orders_submitted = self.stats.orders_submitted.saturating_add(1);
                        self.telemetry.record_order_posted(capped_size);
                        self.record_order_lifecycle_for_order(
                            jsonl,
                            now_ms,
                            now_ns,
                            sim_id,
                            "submitted",
                            None,
                            None,
                        )?;
                        if self
                            .broker
                            .get_order(sim_id)
                            .is_some_and(|o| o.status == SimOrderStatus::Live)
                        {
                            self.record_order_lifecycle_for_order(
                                jsonl,
                                now_ms,
                                now_ns,
                                sim_id,
                                "place_ack",
                                None,
                                None,
                            )?;
                            self.pending_feedback.push(RiskFeedback::OnPlaceAck {
                                outcome,
                                order_id: sim_id.to_string(),
                                price,
                                size: capped_size,
                            });
                        }
                    } else if !self.has_any_active_broker_order(outcome, OrderSide::Buy) {
                        self.pending_feedback
                            .push(RiskFeedback::OnCancelAck { outcome });
                    }
                }
                ExecutionCommand::CancelAndReplace {
                    outcome,
                    old_order_id,
                    new_price,
                    new_size,
                    reason,
                } => {
                    let canceled_old = self.cancel_leg_order(outcome, &old_order_id, now_ms);
                    if canceled_old && let Ok(old_id) = old_order_id.parse::<u64>() {
                        self.record_cancel_initiated_lifecycle(old_id, now_ms, now_ns, jsonl)?;
                    }
                    self.telemetry.record_cancel_replace(now_ms);
                    let old_immediately_cancelled = !canceled_old
                        || old_order_id
                            .parse::<u64>()
                            .ok()
                            .and_then(|id| self.broker.get_order(id))
                            .is_some_and(|o| o.status == SimOrderStatus::Cancelled);
                    if old_immediately_cancelled {
                        self.pending_feedback
                            .push(RiskFeedback::OnCancelAck { outcome });
                    }
                    if let Some((new_id, capped_size)) =
                        self.submit_broker_order(outcome, new_price, new_size, now_ms)
                    {
                        self.stats.orders_replaced = self.stats.orders_replaced.saturating_add(1);
                        self.telemetry.record_order_posted(capped_size);
                        self.record_order_lifecycle_for_order(
                            jsonl,
                            now_ms,
                            now_ns,
                            new_id,
                            "submitted",
                            None,
                            None,
                        )?;
                        if self
                            .broker
                            .get_order(new_id)
                            .is_some_and(|o| o.status == SimOrderStatus::Live)
                        {
                            self.record_order_lifecycle_for_order(
                                jsonl,
                                now_ms,
                                now_ns,
                                new_id,
                                "place_ack",
                                None,
                                None,
                            )?;
                            self.pending_feedback.push(RiskFeedback::OnPlaceAck {
                                outcome,
                                order_id: new_id.to_string(),
                                price: new_price,
                                size: capped_size,
                            });
                        }
                    } else if canceled_old {
                        self.stats.orders_canceled = self.stats.orders_canceled.saturating_add(1);
                        record_order_action_jsonl(
                            jsonl,
                            now_ms,
                            now_ns,
                            outcome,
                            &OrderAction::Cancel {
                                outcome,
                                order_id: old_order_id,
                                reason,
                            },
                            tau_secs,
                            telemetry,
                        )?;
                    }
                }
                ExecutionCommand::Cancel {
                    outcome, order_id, ..
                } => {
                    let canceled_now = if self.cancel_leg_order(outcome, &order_id, now_ms) {
                        self.stats.orders_canceled = self.stats.orders_canceled.saturating_add(1);
                        if let Ok(sim_id) = order_id.parse::<u64>() {
                            self.record_cancel_initiated_lifecycle(sim_id, now_ms, now_ns, jsonl)?;
                            self.broker
                                .get_order(sim_id)
                                .is_some_and(|o| o.status == SimOrderStatus::Cancelled)
                        } else {
                            !self.has_any_active_broker_order(outcome, OrderSide::Buy)
                        }
                    } else {
                        !self.has_any_active_broker_order(outcome, OrderSide::Buy)
                    };
                    if canceled_now {
                        self.pending_feedback
                            .push(RiskFeedback::OnCancelAck { outcome });
                    }
                }
                _ => {}
            }
        }

        self.process_due_pending_flatten(now_ms, now_ns, jsonl)?;
        let _ = self.publish_registry_snapshot();
        Ok(())
    }

    async fn step_tick(
        &mut self,
        now_ms: u64,
        now_ns: u64,
        clock_offset_ms: i64,
        actors: &LiveActorChannels<'_>,
        latencies: &mut LiveLatencies<'_>,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
        self.advance_sim_time(now_ms, now_ns, jsonl)?;

        let snap_up = *self.latest_up.as_ref().unwrap_or(&self.fallback_up);
        let snap_dn = *self.latest_dn.as_ref().unwrap_or(&self.fallback_dn);
        let inventory_q = self.ledger.net_inventory();
        let active_bid_up = self
            .broker
            .active_order(Outcome::Up, OrderSide::Buy)
            .map(|o| o.price);
        let active_bid_dn = self
            .broker
            .active_order(Outcome::Down, OrderSide::Buy)
            .map(|o| o.price);

        self.step_count = self.step_count.saturating_add(1);
        let flat_tol_micro = self
            .entry_toxicity
            .as_ref()
            .map_or(0, |t| t.config.flat_tol_micro);
        let is_flat_at_eval = if flat_tol_micro == 0 {
            self.ledger.filled_up == self.ledger.filled_dn
        } else {
            self.ledger.filled_up.0.abs_diff(self.ledger.filled_dn.0) < flat_tol_micro
        };
        let had_resting_up = self.has_any_active_broker_order(Outcome::Up, OrderSide::Buy);
        let had_resting_dn = self.has_any_active_broker_order(Outcome::Down, OrderSide::Buy);
        let entry_gate_snap = if self.epoch_settled {
            None
        } else {
            self.entry_toxicity.as_mut().map(|tracker| {
                let eval_up = tracker.evaluate(Outcome::Up, now_ms, &snap_up);
                let eval_dn = tracker.evaluate(Outcome::Down, now_ms, &snap_dn);
                (eval_up, eval_dn, tracker.config)
            })
        };
        let (
            entry_toxic_up,
            entry_toxic_dn,
            entry_toxic_cancel_resting,
            entry_toxic_flat_tol_micro,
        ) = if let Some((eval_up, eval_dn, cfg)) = entry_gate_snap {
            (
                eval_up.activated,
                eval_dn.activated,
                cfg.cancel_resting,
                cfg.flat_tol_micro,
            )
        } else {
            (false, false, false, 0)
        };
        let pricing_job = PricingJob {
            seq: self.step_count,
            now_ms,
            expiry_ms: self.desc.expiry_ts_ms,
            tick_size_micro: self.desc.tick_size_micro,
            fee_schedule: self.desc.fee_schedule,
            inventory_q,
            book_up: snap_up,
            book_dn: snap_dn,
            spot_usd: self.latest_spot,
            strike_usd: self.strike_usd,
            active_bid_up,
            active_bid_dn,
            cost_context: CostContext {
                avg_cost_up: self.ledger.avg_cost_up(),
                avg_cost_dn: self.ledger.avg_cost_dn(),
                allow_cross_tick_override: {
                    // Evaluate the latch on every tick, before the tier override, so Tier-3/4
                    // ticks still clear a stale Tier-1 latch instead of short-circuiting it.
                    let deficit_hedge_active = self.deficit_hedge_latch.evaluate(
                        self.current_tier,
                        inventory_q,
                        self.desc.min_order_size_micro,
                        snap_up.best_ask().map(|l| l.price),
                        snap_dn.best_ask().map(|l| l.price),
                        self.tier1_hedge_trigger_micro,
                        self.cap_tier1_reducing_to_delta,
                    );
                    risk_lifecycle::allows_cross_tick_override(
                        self.current_tier,
                        self.current_phase,
                    ) || deficit_hedge_active
                },
            },
            entry_toxic_up,
            entry_toxic_dn,
            entry_toxic_cancel_resting,
            entry_toxic_flat_tol_micro,
            spot_ticks: std::mem::take(&mut self.pending_spot_ticks),
            up_trade_sizes: std::mem::take(&mut self.pending_up_trades),
            reset_epoch: std::mem::take(&mut self.pending_reset_epoch),
            epoch_secs: self.pending_epoch_secs.take(),
        };

        let (pricing_ack_tx, pricing_ack_rx) = oneshot::channel();
        actors
            .pricing_tx
            .send((pricing_job, pricing_ack_tx))
            .await
            .map_err(|_| "Pricing actor channel closed unexpectedly")?;
        let pricing_ack = pricing_ack_rx
            .await
            .map_err(|_| "Pricing actor dropped ack channel")?;
        if let Some(err) = pricing_ack.error {
            return Err(format!("Pricing actor failed: {err}").into());
        }
        if let Some(twap) = pricing_ack.twap_60s {
            self.latest_twap_60s = Some(twap);
        }
        latencies.pricing.record_ns(pricing_ack.total_compute_ns)?;

        if self.pending_tick_sync_ack {
            self.pending_feedback.push(RiskFeedback::AckTickSizeSync);
            self.pending_tick_sync_ack = false;
        }

        let risk_job = RiskJob {
            now_ns,
            clock_offset_ms,
            feedback: std::mem::take(&mut self.pending_feedback),
        };
        let (risk_ack_tx, risk_ack_rx) = oneshot::channel();
        actors
            .risk_tx
            .send((risk_job, risk_ack_tx))
            .await
            .map_err(|_| "Risk actor channel closed unexpectedly")?;
        let risk_ack = risk_ack_rx
            .await
            .map_err(|_| "Risk actor dropped ack channel")?;
        if let Some(err) = risk_ack.error {
            return Err(format!("Risk actor failed: {err}").into());
        }
        let risk_ns = risk_ack.risk_ns;
        latencies.risk.record_ns(risk_ns)?;
        latencies
            .total
            .record_ns(pricing_ack.total_compute_ns.saturating_add(risk_ns))?;

        let tau_secs = self.desc.expiry_ts_ms.saturating_sub(now_ms) / 1000;
        self.execute_commands(now_ms, now_ns, tau_secs, risk_ack.trace.as_ref(), jsonl)?;

        let mid_up = fixed_book_mid(&snap_up);
        let mid_dn = fixed_book_mid(&snap_dn);
        if let (Some(m_up), Some(m_dn)) = (mid_up, mid_dn) {
            self.telemetry.update_markouts(now_ms, m_up, m_dn);
        }

        let (desired_bid_up, desired_bid_dn) = match pricing_ack.quote {
            QuoteOutput::Active { bid_up, bid_dn, .. } => (bid_up, bid_dn),
            QuoteOutput::Suppressed(_) => (None, None),
        };
        self.telemetry.record_trajectory(TrajectorySnapshot {
            ts_ms: now_ms,
            tau_secs: (self.desc.expiry_ts_ms.saturating_sub(now_ms) as f64) / 1000.0,
            s_star: pricing_ack.s_star,
            r_i: pricing_ack.r_i,
            bid_up_raw: pricing_ack.bid_up_raw,
            bid_up: desired_bid_up,
            bid_dn: desired_bid_dn,
            q_inventory: self.ledger.net_inventory().as_i64(),
        });

        if let Some(r_trace) = risk_ack.trace {
            self.stats.ticks_evaluated = self.stats.ticks_evaluated.saturating_add(1);
            self.update_window_max_unpaired();
            if matches!(r_trace.flatten_action, FlattenAction::ResidualDust { .. }) {
                self.stats.residual_dust_ticks = self.stats.residual_dust_ticks.saturating_add(1);
            }
            if r_trace.phase == EpochPhase::MandatoryFlatten
                && r_trace
                    .cancel_all_reason
                    .as_deref()
                    .is_some_and(|r| r.starts_with("Mandatory flatten liquidity unavailable"))
            {
                self.stats.flatten_unavailable_ticks =
                    self.stats.flatten_unavailable_ticks.saturating_add(1);
            }
            if matches!(r_trace.action_up, OrderAction::Hold)
                && self
                    .broker
                    .active_order(Outcome::Up, OrderSide::Buy)
                    .is_some()
            {
                self.stats.orders_held = self.stats.orders_held.saturating_add(1);
            }
            if matches!(r_trace.action_dn, OrderAction::Hold)
                && self
                    .broker
                    .active_order(Outcome::Down, OrderSide::Buy)
                    .is_some()
            {
                self.stats.orders_held = self.stats.orders_held.saturating_add(1);
            }

            if self.current_phase != Some(r_trace.phase) {
                self.stats.phase_transitions = self.stats.phase_transitions.saturating_add(1);
                let phase_reason = match r_trace.phase {
                    EpochPhase::ActiveQuoting => "Active quoting window",
                    EpochPhase::PreExpiryLockout => {
                        "Pre-expiry lockout (T-60s); accumulation frozen"
                    }
                    EpochPhase::MandatoryFlatten => "Mandatory flatten (T-30s); unwind excess",
                    EpochPhase::TerminalLockout => "Terminal lockout (T-15s); quoting ceased",
                };
                print_phase_transition(self.current_phase, r_trace.phase, tau_secs, phase_reason);
                record_phase_transition_jsonl(
                    jsonl,
                    now_ms,
                    now_ns,
                    self.current_phase,
                    r_trace.phase,
                    tau_secs,
                    phase_reason,
                )?;
                self.current_phase = Some(r_trace.phase);
            }

            if self.current_tier != r_trace.tier {
                print_tier_transition(
                    now_ms,
                    tau_secs,
                    r_trace.phase,
                    r_trace.tier,
                    r_trace.utilization_u_e6,
                    r_trace.flatten_action.outcome(),
                );
                record_risk_tier_jsonl(
                    jsonl,
                    now_ms,
                    now_ns,
                    r_trace.tier,
                    r_trace.utilization_u_e6,
                    r_trace.flatten_action.outcome(),
                )?;
                self.current_tier = r_trace.tier;
            }

            // Counter keeps ticking per tripped tick; output fires on transitions only.
            if let BreakerStatus::Tripped { .. } = r_trace.breaker {
                self.stats.breaker_trips = self.stats.breaker_trips.saturating_add(1);
            }
            if r_trace.breaker != self.last_breaker {
                self.last_breaker = r_trace.breaker;
                if matches!(
                    r_trace.breaker,
                    BreakerStatus::Tripped {
                        reason: BreakerReason::PolymarketFeedStale
                            | BreakerReason::BinanceFeedStale
                    }
                ) {
                    self.stats.feed_stale_trips = self.stats.feed_stale_trips.saturating_add(1);
                }
                print_breaker_trip(now_ms, tau_secs, r_trace.breaker);
                if matches!(
                    r_trace.breaker,
                    BreakerStatus::Tripped {
                        reason: BreakerReason::ClockDriftExceeded
                    }
                ) {
                    println!(
                        "  {} Host clock offset {}ms exceeds tolerance; in an elevated shell run `{}`",
                        theme::current().badge(Badge::Warn),
                        clock_offset_ms,
                        crate::preflight::CLOCK_FIX_HINT
                    );
                }
                record_breaker_jsonl(jsonl, now_ms, now_ns, r_trace.breaker, clock_offset_ms)?;
            }

            let resting_bid_up = self
                .broker
                .active_order(Outcome::Up, OrderSide::Buy)
                .map(|o| o.price);
            let resting_bid_dn = self
                .broker
                .active_order(Outcome::Down, OrderSide::Buy)
                .map(|o| o.price);
            let m_up = mid_up.unwrap_or(MicroUsdc(500_000));
            let m_dn = mid_dn.unwrap_or(MicroUsdc(500_000));
            let net_pnl_micro = self.ledger.net_pnl_micro(m_up, m_dn);
            let net_delta = self.ledger.net_inventory().as_i64() / ONE_SHARE_MICRO as i64;
            let entry_gate_step = entry_gate_snap.map(|(eval_up, eval_dn, gate_cfg)| {
                let make_leg = |eval: EntryToxicityEval,
                                had_resting: bool,
                                active_bid: Option<MicroUsdc>,
                                desired_bid: Option<MicroUsdc>,
                                action: &OrderAction| {
                    let resting_quote_canceled = eval.activated
                        && is_flat_at_eval
                        && gate_cfg.cancel_resting
                        && matches!(
                            action,
                            OrderAction::Cancel {
                                reason: CancelReason::RiskSuppressed,
                                ..
                            }
                        );
                    let entry_suppressed = eval.activated
                        && is_flat_at_eval
                        && !had_resting
                        && desired_bid.is_some()
                        && matches!(action, OrderAction::Hold);
                    EntryGateLegSnapshot {
                        activated: eval.activated,
                        spread_micro: eval.spread_micro,
                        trailing_signed_flow_micro: eval.trailing_signed_flow_micro,
                        trailing_signed_usd_flow_micro: eval.trailing_signed_usd_flow_micro,
                        entry_suppressed,
                        resting_quote_canceled,
                        canceled_price: resting_quote_canceled.then_some(active_bid).flatten(),
                    }
                };
                EntryGateStepSnapshot {
                    mode: gate_cfg.mode_str(),
                    spread_threshold_micro: gate_cfg.spread_threshold_micro.unwrap_or(0),
                    usd_flow_threshold_micro: gate_cfg.usd_flow_threshold_micro,
                    flow_window_ms: gate_cfg.flow_window_ms,
                    is_flat: is_flat_at_eval,
                    up: make_leg(
                        eval_up,
                        had_resting_up,
                        active_bid_up,
                        desired_bid_up,
                        &r_trace.action_up,
                    ),
                    dn: make_leg(
                        eval_dn,
                        had_resting_dn,
                        active_bid_dn,
                        desired_bid_dn,
                        &r_trace.action_dn,
                    ),
                }
            });

            self.reporter.on_step(&LifecycleStepRow {
                now_ms,
                tau_secs,
                phase: r_trace.phase,
                tier: r_trace.tier,
                u_e6: r_trace.utilization_u_e6,
                breaker: r_trace.breaker,
                q_up: self.ledger.filled_up,
                q_dn: self.ledger.filled_dn,
                net_delta,
                quote: pricing_ack.quote,
                suppression_ctx: pricing_ack.suppression_ctx,
                entry_gate: entry_gate_step,
                spot_usd: self.latest_spot,
                strike_usd: self.strike_usd,
                resting_bid_up,
                resting_bid_dn,
                avg_cost_up: self.ledger.avg_cost_up(),
                avg_cost_dn: self.ledger.avg_cost_dn(),
                net_pnl_micro: Some(net_pnl_micro),
                action_up: &r_trace.action_up,
                action_dn: &r_trace.action_dn,
                cancel_all_reason: r_trace.cancel_all_reason.as_deref(),
                flatten_in_flight: r_trace.flatten_in_flight,
                best_bid_up: r_trace.best_bid_up,
                best_ask_up: r_trace.best_ask_up,
                best_bid_dn: r_trace.best_bid_dn,
                best_ask_dn: r_trace.best_ask_dn,
                pricing_ns: pricing_ack.total_compute_ns,
                risk_ns,
            });

            let action_telemetry = OrderActionTelemetry::from_trace(&r_trace);
            record_order_action_jsonl(
                jsonl,
                now_ms,
                now_ns,
                Outcome::Up,
                &r_trace.action_up,
                tau_secs,
                action_telemetry,
            )?;
            record_order_action_jsonl(
                jsonl,
                now_ms,
                now_ns,
                Outcome::Down,
                &r_trace.action_dn,
                tau_secs,
                action_telemetry,
            )?;

            if let (Some((eval_up, eval_dn, gate_cfg)), Some(gate_step)) =
                (entry_gate_snap, entry_gate_step)
            {
                for (outcome, eval, leg_step, last_active) in [
                    (
                        Outcome::Up,
                        eval_up,
                        gate_step.up,
                        &mut self.last_entry_gate_active_up,
                    ),
                    (
                        Outcome::Down,
                        eval_dn,
                        gate_step.dn,
                        &mut self.last_entry_gate_active_dn,
                    ),
                ] {
                    if eval.evaluated {
                        self.stats.entry_gate_evals = self.stats.entry_gate_evals.saturating_add(1);
                    }
                    if eval.activated {
                        self.stats.entry_gate_activations =
                            self.stats.entry_gate_activations.saturating_add(1);
                    }
                    if leg_step.resting_quote_canceled {
                        self.stats.entry_gate_cancels =
                            self.stats.entry_gate_cancels.saturating_add(1);
                    }
                    if leg_step.entry_suppressed {
                        self.stats.entry_gate_suppressions =
                            self.stats.entry_gate_suppressions.saturating_add(1);
                    }
                    if eval.activated
                        || leg_step.entry_suppressed
                        || leg_step.resting_quote_canceled
                        || eval.activated != *last_active
                    {
                        record_entry_gate_jsonl(
                            jsonl,
                            now_ms,
                            now_ns,
                            &EntryGateEvent {
                                market_slug: &self.desc.slug,
                                evaluated: eval.evaluated,
                                activated: eval.activated,
                                spread_micro: eval.spread_micro,
                                trailing_signed_flow_micro: eval.trailing_signed_flow_micro,
                                eval_ts_ms: eval.eval_ts_ms,
                                outcome,
                                is_flat: is_flat_at_eval,
                                entry_suppressed: leg_step.entry_suppressed,
                                resting_quote_canceled: leg_step.resting_quote_canceled,
                                mode: gate_cfg.mode_str(),
                                threshold_spread_micro: gate_cfg
                                    .spread_threshold_micro
                                    .unwrap_or(0),
                                trailing_signed_usd_flow_micro: gate_cfg
                                    .usd_flow_threshold_micro
                                    .map(|_| eval.trailing_signed_usd_flow_micro),
                                threshold_usd_flow_micro: gate_cfg.usd_flow_threshold_micro,
                                flow_window_ms: gate_cfg.flow_window_ms,
                            },
                        )?;
                    }
                    *last_active = eval.activated;
                }
            }
        }

        Ok(())
    }

    fn resolve_winning_outcome(&self) -> Outcome {
        if let Some(explicit) = self.explicit_winning_outcome {
            return explicit;
        }
        let imp_up = self
            .market_latest_up
            .as_ref()
            .and_then(terminal_implied_price);
        let imp_dn = self
            .market_latest_dn
            .as_ref()
            .and_then(terminal_implied_price);

        // 1. Unambiguous terminal CLOB consensus (`>= $0.85` vs `<= $0.15`,
        //    including one-sided `$0.99 / None` or `None / $0.01` books at expiry).
        const HIGH_CONF: u64 = 850_000;
        const LOW_CONF: u64 = 150_000;
        if let Some(u) = imp_up
            && u.0 >= HIGH_CONF
            && imp_dn.is_none_or(|d| d.0 <= LOW_CONF)
        {
            return Outcome::Up;
        }
        if let Some(d) = imp_dn
            && d.0 >= HIGH_CONF
            && imp_up.is_none_or(|u| u.0 <= LOW_CONF)
        {
            return Outcome::Down;
        }
        if let Some(u) = imp_up
            && u.0 <= LOW_CONF
            && imp_dn.is_none()
        {
            return Outcome::Down;
        }
        if let Some(d) = imp_dn
            && d.0 <= LOW_CONF
            && imp_up.is_none()
        {
            return Outcome::Up;
        }

        // 2. Terminal instantaneous spot vs strike (never trailing 60s TWAP).
        if let (Some(spot), Some(strike)) = (self.latest_spot, self.strike_usd) {
            if spot >= strike {
                return Outcome::Up;
            }
            return Outcome::Down;
        }

        // 3. Fallback book-implied tiebreaker.
        if imp_up.unwrap_or(MicroUsdc(500_000)) >= imp_dn.unwrap_or(MicroUsdc(500_000)) {
            Outcome::Up
        } else {
            Outcome::Down
        }
    }

    fn settle_expired_epoch_if_needed(
        &mut self,
        now_ms: u64,
        now_ns: u64,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
        if self.epoch_settled {
            return Ok(());
        }
        self.cancel_pending_flatten_unfilled(
            now_ms,
            now_ns,
            "Epoch expired with pending FAK flatten in flight",
            jsonl,
        )?;
        let tau_secs = self.desc.expiry_ts_ms.saturating_sub(now_ms) / 1000;
        let _ = self.cancel_all_and_record(
            CancelAllParams {
                now_ms,
                now_ns,
                tau_secs,
                cancel_reason: CancelReason::LifecycleLockout,
                reason_str: "Epoch expiry settlement cancel",
                r_trace: None,
            },
            jsonl,
        )?;
        let _ = self.broker.force_cancel_all();
        // Snapshot pre-settlement residual leg quantities before settle_epoch zeroes them.
        let residual_q_up_micro = self.ledger.filled_up.0;
        let residual_q_dn_micro = self.ledger.filled_dn.0;
        self.update_window_max_unpaired();
        let window_max_abs_unpaired_micro = self.window_max_abs_unpaired_micro;

        let winning_outcome = self.resolve_winning_outcome();
        let settle_delta = self.ledger.settle_epoch(winning_outcome);
        self.stats.epochs_completed = self.stats.epochs_completed.saturating_add(1);
        self.stats.settlement_pnl_micro =
            self.stats.settlement_pnl_micro.saturating_add(settle_delta);
        self.stats.realized_pnl_micro = self.ledger.realized_pnl_micro;
        self.epoch_settled = true;
        // Per-window net PnL: delta since this window started (settlement locks
        // realized, so window net = post-settle realized - window start realized).
        // Fees/rebate/pairs/fills are cumulative on ledger/stats; diff them too.
        let window_net = self
            .ledger
            .realized_pnl_micro
            .saturating_sub(self.window_start_realized_micro);
        let window_realized = window_net;
        let window_fees = self
            .ledger
            .fees_paid_micro
            .saturating_sub(self.window_start_fees_micro);
        let window_rebate = self
            .ledger
            .estimated_rebate_micro
            .saturating_sub(self.window_start_rebate_micro);
        let window_pairs = self
            .ledger
            .total_pairs_merged
            .0
            .saturating_sub(self.window_start_pairs_micro);
        let window_fills = self
            .stats
            .fills_count
            .saturating_sub(self.window_start_fills);
        let window_merges = self
            .stats
            .merges_count
            .saturating_sub(self.window_start_merges);
        let window_flatten_attempts = self
            .stats
            .flatten_attempts
            .saturating_sub(self.window_start_flatten_attempts);
        let window_flattens_executed = self
            .stats
            .flattens_executed
            .saturating_sub(self.window_start_flattens_executed);
        let window_flatten_shares_filled_micro = self
            .stats
            .flatten_shares_filled_micro
            .saturating_sub(self.window_start_flatten_shares_micro);
        let window_flatten_unavailable_ticks = self
            .stats
            .flatten_unavailable_ticks
            .saturating_sub(self.window_start_flatten_unavailable_ticks);
        let window_profit_cross_attempts = self
            .stats
            .profit_cross_attempts
            .saturating_sub(self.window_start_profit_cross_attempts);
        let window_profit_cross_filled = self
            .stats
            .profit_cross_filled
            .saturating_sub(self.window_start_profit_cross_filled);
        let window_profit_cross_unfilled = self
            .stats
            .profit_cross_unfilled
            .saturating_sub(self.window_start_profit_cross_unfilled);
        let window_profit_cross_shares_filled_micro = self
            .stats
            .profit_cross_shares_filled_micro
            .saturating_sub(self.window_start_profit_cross_shares_micro);
        let window_residual_dust_ticks = self
            .stats
            .residual_dust_ticks
            .saturating_sub(self.window_start_residual_dust_ticks);
        let window_entry_gate_evals = self
            .stats
            .entry_gate_evals
            .saturating_sub(self.window_start_entry_gate_evals);
        let window_entry_gate_activations = self
            .stats
            .entry_gate_activations
            .saturating_sub(self.window_start_entry_gate_activations);
        let window_entry_gate_suppressions = self
            .stats
            .entry_gate_suppressions
            .saturating_sub(self.window_start_entry_gate_suppressions);
        let window_entry_gate_cancels = self
            .stats
            .entry_gate_cancels
            .saturating_sub(self.window_start_entry_gate_cancels);
        let window_merge_gain_micro = self
            .ledger
            .total_merge_gain_micro
            .saturating_sub(self.window_start_merge_gain_micro);
        let window_positive_merge_gain_micro = self
            .ledger
            .positive_merge_gain_micro
            .saturating_sub(self.window_start_positive_merge_gain_micro);
        let window_negative_merge_loss_micro = self
            .ledger
            .negative_merge_loss_micro
            .saturating_sub(self.window_start_negative_merge_loss_micro);
        let window_mo1s_samples = self
            .telemetry
            .markout_1s_count()
            .saturating_sub(self.window_start_markout_1s_count);
        let window_mo1s_sum = self
            .telemetry
            .markout_1s_sum_micro()
            .saturating_sub(self.window_start_markout_1s_sum_micro);
        let window_mo1s_bps = window_markout_bps(window_mo1s_sum, window_mo1s_samples);
        let window_mo5s_samples = self
            .telemetry
            .markout_5s_count()
            .saturating_sub(self.window_start_markout_5s_count);
        let window_mo5s_sum = self
            .telemetry
            .markout_5s_sum_micro()
            .saturating_sub(self.window_start_markout_5s_sum_micro);
        let window_mo5s_bps = window_markout_bps(window_mo5s_sum, window_mo5s_samples);
        let unpaired_micro = residual_q_up_micro.abs_diff(residual_q_dn_micro);
        let min_order_micro = self.desc.min_order_size_micro.as_u64();
        let (window_dust_shares_micro, window_stranded_shares_micro) = if unpaired_micro == 0 {
            (0, 0)
        } else if unpaired_micro < min_order_micro {
            (unpaired_micro, 0)
        } else {
            (0, unpaired_micro)
        };
        self.sum_window_realized_pnl_micro = self
            .sum_window_realized_pnl_micro
            .saturating_add(window_realized);
        self.windows_total = self.windows_total.saturating_add(1);
        self.windows_complete = self.windows_complete.saturating_add(1);
        self.cum_residual_dust_shares_micro = self
            .cum_residual_dust_shares_micro
            .saturating_add(window_dust_shares_micro);
        self.cum_residual_stranded_shares_micro = self
            .cum_residual_stranded_shares_micro
            .saturating_add(window_stranded_shares_micro);
        let window_kelly_open_snap = self.kelly.as_ref().map(KellySizer::snapshot);
        let window_kelly_v_max_micro = self.active_window_v_max_micro.0;
        let kelly_snap = if let Some(ks) = self.kelly.as_mut() {
            let snap =
                ks.record_window_outcome(window_net, window_fills, self.active_window_v_max_micro);
            let next_risk_cfg = self.risk_config_for_kelly_snapshot(&snap);
            self.apply_kelly_snapshot(&snap);
            self.pending_feedback
                .push(RiskFeedback::UpdateRiskConfig(next_risk_cfg));
            Some(snap)
        } else {
            None
        };
        let expired_slug = self.desc.slug.clone();
        let window_index = self.epoch_num;
        record_window_end_jsonl(
            jsonl,
            now_ms,
            now_ns,
            &WindowEndEvent {
                market_slug: &expired_slug,
                window_index,
                complete: true,
                winning_outcome: Some(winning_outcome),
                net_pnl_micro: window_net,
                realized_pnl_micro: window_realized,
                unrealized_pnl_micro: 0,
                settlement_pnl_delta_micro: settle_delta,
                fees_paid_micro: window_fees,
                estimated_rebate_micro: window_rebate,
                fills_count: window_fills,
                merges_count: window_merges,
                total_pairs_merged_micro: window_pairs,
                flatten_attempts: window_flatten_attempts,
                flattens_executed: window_flattens_executed,
                flatten_shares_filled_micro: window_flatten_shares_filled_micro,
                flatten_unavailable_ticks: window_flatten_unavailable_ticks,
                profit_cross_attempts: window_profit_cross_attempts,
                profit_cross_filled: window_profit_cross_filled,
                profit_cross_unfilled: window_profit_cross_unfilled,
                profit_cross_shares_filled_micro: window_profit_cross_shares_filled_micro,
                residual_dust_ticks: window_residual_dust_ticks,
                residual_q_up_micro,
                residual_q_dn_micro,
                max_abs_unpaired_micro: window_max_abs_unpaired_micro,
                incomplete_window_mtm_pnl_micro: 0,
                residual_dust_shares_micro: window_dust_shares_micro,
                residual_stranded_shares_micro: window_stranded_shares_micro,
                entry_gate_evals: window_entry_gate_evals,
                entry_gate_activations: window_entry_gate_activations,
                entry_gate_suppressions: window_entry_gate_suppressions,
                entry_gate_cancels: window_entry_gate_cancels,
                merge_gain_micro: window_merge_gain_micro,
                positive_merge_gain_micro: window_positive_merge_gain_micro,
                negative_merge_loss_micro: window_negative_merge_loss_micro,
                markout_1s_bps: window_mo1s_bps,
                markout_5s_bps: window_mo5s_bps,
                markout_1s_samples: window_mo1s_samples,
                markout_5s_samples: window_mo5s_samples,
                kelly_bankroll_micro: kelly_snap.map(|s| s.bankroll_micro),
                kelly_v_max_micro: window_kelly_open_snap.map(|_| window_kelly_v_max_micro),
                kelly_f_eff: window_kelly_open_snap.map(|s| s.f_eff),
                kelly_drawdown_pct: kelly_snap.map(|s| s.drawdown_pct),
                kelly_regime: window_kelly_open_snap.map(|s| s.regime.as_str()),
            },
        )?;
        self.window_start_realized_micro = self.ledger.realized_pnl_micro;
        self.window_start_fees_micro = self.ledger.fees_paid_micro;
        self.window_start_rebate_micro = self.ledger.estimated_rebate_micro;
        self.window_start_pairs_micro = self.ledger.total_pairs_merged.0;
        self.window_start_fills = self.stats.fills_count;
        self.window_start_merges = self.stats.merges_count;
        self.window_start_flatten_attempts = self.stats.flatten_attempts;
        self.window_start_flattens_executed = self.stats.flattens_executed;
        self.window_start_flatten_shares_micro = self.stats.flatten_shares_filled_micro;
        self.window_start_flatten_unavailable_ticks = self.stats.flatten_unavailable_ticks;
        self.window_start_profit_cross_attempts = self.stats.profit_cross_attempts;
        self.window_start_profit_cross_filled = self.stats.profit_cross_filled;
        self.window_start_profit_cross_unfilled = self.stats.profit_cross_unfilled;
        self.window_start_profit_cross_shares_micro = self.stats.profit_cross_shares_filled_micro;
        self.window_start_residual_dust_ticks = self.stats.residual_dust_ticks;
        self.window_start_entry_gate_evals = self.stats.entry_gate_evals;
        self.window_start_entry_gate_activations = self.stats.entry_gate_activations;
        self.window_start_entry_gate_suppressions = self.stats.entry_gate_suppressions;
        self.window_start_entry_gate_cancels = self.stats.entry_gate_cancels;
        self.window_start_merge_gain_micro = self.ledger.total_merge_gain_micro;
        self.window_start_positive_merge_gain_micro = self.ledger.positive_merge_gain_micro;
        self.window_start_negative_merge_loss_micro = self.ledger.negative_merge_loss_micro;
        self.window_start_markout_1s_sum_micro = self.telemetry.markout_1s_sum_micro();
        self.window_start_markout_1s_count = self.telemetry.markout_1s_count();
        self.window_start_markout_5s_sum_micro = self.telemetry.markout_5s_sum_micro();
        self.window_start_markout_5s_count = self.telemetry.markout_5s_count();
        self.window_max_abs_unpaired_micro = 0;
        self.pending_settlement = Some(PendingEpochSettlement {
            expired_slug: self.desc.slug.clone(),
            winning_outcome,
            settle_delta_micro: settle_delta,
            total_realized_pnl_micro: self.ledger.realized_pnl_micro,
            pairs_merged_micro: self.ledger.total_pairs_merged.0,
            fees_paid_micro: self.ledger.fees_paid_micro,
            estimated_rebate_micro: self.ledger.estimated_rebate_micro,
        });
        let _ = self.publish_registry_snapshot();
        Ok(())
    }

    fn rollover_to_market(
        &mut self,
        next_desc: MarketDescriptor,
        now_ms: u64,
        now_ns: u64,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
        self.settle_expired_epoch_if_needed(now_ms, now_ns, jsonl)?;
        if let Some(pending) = self.pending_settlement.take() {
            print_epoch_rollover(
                &pending.expired_slug,
                Some(&next_desc.slug),
                pending.winning_outcome,
                pending.settle_delta_micro,
                pending.total_realized_pnl_micro,
            );
            record_epoch_rollover_jsonl(
                jsonl,
                now_ms,
                now_ns,
                &pending.expired_slug,
                Some(&next_desc.slug),
                pending.winning_outcome,
                pending.settle_delta_micro,
                pending.total_realized_pnl_micro,
                pending.pairs_merged_micro,
                pending.fees_paid_micro,
                pending.estimated_rebate_micro,
            )?;
        }

        let broker_cfg = *self.broker.config();
        self.broker = FifoPaperBroker::new(broker_cfg);
        self.ledger.set_fee_schedule(next_desc.fee_schedule);

        self.book_up = BookMaintainer::new(Outcome::Up);
        self.book_dn = BookMaintainer::new(Outcome::Down);
        self.latest_up = None;
        self.latest_dn = None;
        self.market_book_up = BookMaintainer::new(Outcome::Up);
        self.market_book_dn = BookMaintainer::new(Outcome::Down);
        self.market_latest_up = None;
        self.market_latest_dn = None;
        self.latest_twap_60s = None;
        self.strike_usd = next_desc
            .strike_price_usd
            .map(|f| f.get())
            .or(self.latest_spot);
        self.pending_spot_ticks.clear();
        self.pending_up_trades.clear();
        self.pending_reset_epoch = true;
        self.pending_epoch_secs = Some(
            (next_desc.expiry_ts_ms.saturating_sub(next_desc.start_ts_ms) as f64 / 1000.0).max(1.0),
        );
        self.explicit_winning_outcome = None;
        self.pending_tick_sync_ack = false;
        self.current_phase = None;
        self.current_tier = RiskTier::Tier1Normal;
        self.deficit_hedge_latch.reset();
        if let Some(tracker) = self.entry_toxicity.as_mut() {
            tracker.reset();
        }
        self.last_entry_gate_active_up = false;
        self.last_entry_gate_active_dn = false;
        self.market_resolved_flag = false;
        self.epoch_settled = false;
        self.window_max_abs_unpaired_micro = 0;
        self.stats.epoch_rollovers = self.stats.epoch_rollovers.saturating_add(1);
        self.pending_feedback.push(RiskFeedback::ResetEpoch {
            new_tick_size: next_desc.tick_size_micro,
            now_ns,
        });
        self.desc = next_desc;
        self.epoch_num = self.epoch_num.saturating_add(1);
        self.reporter.reset_epoch();
        print_epoch_banner(
            self.epoch_num,
            &self.desc.slug,
            self.strike_usd,
            self.desc.start_ts_ms,
            self.desc.expiry_ts_ms,
        );
        let _ = self.publish_registry_snapshot();
        Ok(())
    }

    fn finalize_stats(
        &mut self,
        now_ms: u64,
        now_ns: u64,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
        self.cancel_pending_flatten_unfilled(
            now_ms,
            now_ns,
            "Session terminated with pending FAK flatten in flight",
            jsonl,
        )?;
        let tau_secs = self.desc.expiry_ts_ms.saturating_sub(now_ms) / 1000;
        let _ = self.cancel_all_and_record(
            CancelAllParams {
                now_ms,
                now_ns,
                tau_secs,
                cancel_reason: CancelReason::LifecycleLockout,
                reason_str: "Session shutdown cancel",
                r_trace: None,
            },
            jsonl,
        )?;
        let _ = self.broker.force_cancel_all();
        if let Some(pending) = self.pending_settlement.take() {
            print_epoch_rollover(
                &pending.expired_slug,
                None,
                pending.winning_outcome,
                pending.settle_delta_micro,
                pending.total_realized_pnl_micro,
            );
            record_epoch_rollover_jsonl(
                jsonl,
                now_ms,
                now_ns,
                &pending.expired_slug,
                None,
                pending.winning_outcome,
                pending.settle_delta_micro,
                pending.total_realized_pnl_micro,
                pending.pairs_merged_micro,
                pending.fees_paid_micro,
                pending.estimated_rebate_micro,
            )?;
        }

        let mid_up = self
            .latest_up
            .as_ref()
            .and_then(fixed_book_mid)
            .unwrap_or(MicroUsdc(500_000));
        let mid_dn = self
            .latest_dn
            .as_ref()
            .and_then(fixed_book_mid)
            .unwrap_or(MicroUsdc(500_000));

        // Incomplete trailing window (replay ended before expiry): still emit a
        // `window_end` with `complete=false` so sweeps can use actual per-window
        // results instead of prorating the capture total.
        if !self.epoch_settled {
            let unreal = self.ledger.unrealized_pnl_micro(mid_up, mid_dn);
            let window_realized = self
                .ledger
                .realized_pnl_micro
                .saturating_sub(self.window_start_realized_micro);
            let window_net = window_realized.saturating_add(unreal);
            let window_fees = self
                .ledger
                .fees_paid_micro
                .saturating_sub(self.window_start_fees_micro);
            let window_rebate = self
                .ledger
                .estimated_rebate_micro
                .saturating_sub(self.window_start_rebate_micro);
            let window_pairs = self
                .ledger
                .total_pairs_merged
                .0
                .saturating_sub(self.window_start_pairs_micro);
            let window_fills = self
                .stats
                .fills_count
                .saturating_sub(self.window_start_fills);
            let window_merges = self
                .stats
                .merges_count
                .saturating_sub(self.window_start_merges);
            let window_flatten_attempts = self
                .stats
                .flatten_attempts
                .saturating_sub(self.window_start_flatten_attempts);
            let window_flattens_executed = self
                .stats
                .flattens_executed
                .saturating_sub(self.window_start_flattens_executed);
            let window_flatten_shares_filled_micro = self
                .stats
                .flatten_shares_filled_micro
                .saturating_sub(self.window_start_flatten_shares_micro);
            let window_flatten_unavailable_ticks = self
                .stats
                .flatten_unavailable_ticks
                .saturating_sub(self.window_start_flatten_unavailable_ticks);
            let window_profit_cross_attempts = self
                .stats
                .profit_cross_attempts
                .saturating_sub(self.window_start_profit_cross_attempts);
            let window_profit_cross_filled = self
                .stats
                .profit_cross_filled
                .saturating_sub(self.window_start_profit_cross_filled);
            let window_profit_cross_unfilled = self
                .stats
                .profit_cross_unfilled
                .saturating_sub(self.window_start_profit_cross_unfilled);
            let window_profit_cross_shares_filled_micro = self
                .stats
                .profit_cross_shares_filled_micro
                .saturating_sub(self.window_start_profit_cross_shares_micro);
            let window_residual_dust_ticks = self
                .stats
                .residual_dust_ticks
                .saturating_sub(self.window_start_residual_dust_ticks);
            let window_entry_gate_evals = self
                .stats
                .entry_gate_evals
                .saturating_sub(self.window_start_entry_gate_evals);
            let window_entry_gate_activations = self
                .stats
                .entry_gate_activations
                .saturating_sub(self.window_start_entry_gate_activations);
            let window_entry_gate_suppressions = self
                .stats
                .entry_gate_suppressions
                .saturating_sub(self.window_start_entry_gate_suppressions);
            let window_entry_gate_cancels = self
                .stats
                .entry_gate_cancels
                .saturating_sub(self.window_start_entry_gate_cancels);
            let window_merge_gain_micro = self
                .ledger
                .total_merge_gain_micro
                .saturating_sub(self.window_start_merge_gain_micro);
            let window_positive_merge_gain_micro = self
                .ledger
                .positive_merge_gain_micro
                .saturating_sub(self.window_start_positive_merge_gain_micro);
            let window_negative_merge_loss_micro = self
                .ledger
                .negative_merge_loss_micro
                .saturating_sub(self.window_start_negative_merge_loss_micro);
            let window_mo1s_samples = self
                .telemetry
                .markout_1s_count()
                .saturating_sub(self.window_start_markout_1s_count);
            let window_mo1s_sum = self
                .telemetry
                .markout_1s_sum_micro()
                .saturating_sub(self.window_start_markout_1s_sum_micro);
            let window_mo1s_bps = window_markout_bps(window_mo1s_sum, window_mo1s_samples);
            let window_mo5s_samples = self
                .telemetry
                .markout_5s_count()
                .saturating_sub(self.window_start_markout_5s_count);
            let window_mo5s_sum = self
                .telemetry
                .markout_5s_sum_micro()
                .saturating_sub(self.window_start_markout_5s_sum_micro);
            let window_mo5s_bps = window_markout_bps(window_mo5s_sum, window_mo5s_samples);
            let unpaired_micro = self.ledger.filled_up.0.abs_diff(self.ledger.filled_dn.0);
            let min_order_micro = self.desc.min_order_size_micro.as_u64();
            let (window_dust_shares_micro, window_stranded_shares_micro) = if unpaired_micro == 0 {
                (0, 0)
            } else if unpaired_micro < min_order_micro {
                (unpaired_micro, 0)
            } else {
                (0, unpaired_micro)
            };
            self.sum_window_realized_pnl_micro = self
                .sum_window_realized_pnl_micro
                .saturating_add(window_realized);
            self.windows_total = self.windows_total.saturating_add(1);
            self.windows_incomplete = self.windows_incomplete.saturating_add(1);
            self.cum_residual_dust_shares_micro = self
                .cum_residual_dust_shares_micro
                .saturating_add(window_dust_shares_micro);
            self.cum_residual_stranded_shares_micro = self
                .cum_residual_stranded_shares_micro
                .saturating_add(window_stranded_shares_micro);
            self.update_window_max_unpaired();
            let slug = self.desc.slug.clone();
            let window_index = self.epoch_num;
            record_window_end_jsonl(
                jsonl,
                now_ms,
                now_ns,
                &WindowEndEvent {
                    market_slug: &slug,
                    window_index,
                    complete: false,
                    winning_outcome: None,
                    net_pnl_micro: window_net,
                    realized_pnl_micro: window_realized,
                    unrealized_pnl_micro: unreal,
                    settlement_pnl_delta_micro: 0,
                    fees_paid_micro: window_fees,
                    estimated_rebate_micro: window_rebate,
                    fills_count: window_fills,
                    merges_count: window_merges,
                    total_pairs_merged_micro: window_pairs,
                    flatten_attempts: window_flatten_attempts,
                    flattens_executed: window_flattens_executed,
                    flatten_shares_filled_micro: window_flatten_shares_filled_micro,
                    flatten_unavailable_ticks: window_flatten_unavailable_ticks,
                    profit_cross_attempts: window_profit_cross_attempts,
                    profit_cross_filled: window_profit_cross_filled,
                    profit_cross_unfilled: window_profit_cross_unfilled,
                    profit_cross_shares_filled_micro: window_profit_cross_shares_filled_micro,
                    residual_dust_ticks: window_residual_dust_ticks,
                    residual_q_up_micro: self.ledger.filled_up.0,
                    residual_q_dn_micro: self.ledger.filled_dn.0,
                    max_abs_unpaired_micro: self.window_max_abs_unpaired_micro,
                    incomplete_window_mtm_pnl_micro: unreal,
                    residual_dust_shares_micro: window_dust_shares_micro,
                    residual_stranded_shares_micro: window_stranded_shares_micro,
                    entry_gate_evals: window_entry_gate_evals,
                    entry_gate_activations: window_entry_gate_activations,
                    entry_gate_suppressions: window_entry_gate_suppressions,
                    entry_gate_cancels: window_entry_gate_cancels,
                    merge_gain_micro: window_merge_gain_micro,
                    positive_merge_gain_micro: window_positive_merge_gain_micro,
                    negative_merge_loss_micro: window_negative_merge_loss_micro,
                    markout_1s_bps: window_mo1s_bps,
                    markout_5s_bps: window_mo5s_bps,
                    markout_1s_samples: window_mo1s_samples,
                    markout_5s_samples: window_mo5s_samples,
                    kelly_bankroll_micro: None,
                    kelly_v_max_micro: None,
                    kelly_f_eff: None,
                    kelly_drawdown_pct: None,
                    kelly_regime: None,
                },
            )?;
        }

        self.stats.realized_pnl_micro = self.ledger.realized_pnl_micro;
        let total_unreal = self.ledger.unrealized_pnl_micro(mid_up, mid_dn);
        self.stats.unrealized_pnl_micro = total_unreal;
        self.stats.incomplete_window_mtm_pnl_micro =
            if self.epoch_settled { 0 } else { total_unreal };
        self.stats.windows_total = self.windows_total;
        self.stats.windows_complete = self.windows_complete;
        self.stats.windows_incomplete = self.windows_incomplete;
        self.stats.residual_dust_shares_micro = self.cum_residual_dust_shares_micro;
        self.stats.residual_stranded_shares_micro = self.cum_residual_stranded_shares_micro;
        self.stats.reconciliation_diff_micro = self
            .ledger
            .realized_pnl_micro
            .saturating_sub(self.sum_window_realized_pnl_micro);
        self.stats.out_of_order_events = self.live_ordering_stats.out_of_order_events;
        self.stats.fees_paid_micro = self.ledger.fees_paid_micro;
        self.stats.estimated_rebate_micro = self.ledger.estimated_rebate_micro;
        self.stats.total_pairs_merged = self.ledger.total_pairs_merged;
        self.stats.total_shares_bought_micro = self.ledger.total_shares_bought_micro;
        self.stats.volume_in_micro = self.ledger.volume_in_micro;
        self.stats.total_merge_gain_micro = self.ledger.total_merge_gain_micro;
        self.stats.positive_merge_gain_micro = self.ledger.positive_merge_gain_micro;
        self.stats.negative_merge_loss_micro = self.ledger.negative_merge_loss_micro;
        self.stats
            .set_final_inventory(self.ledger.filled_up, self.ledger.filled_dn);
        self.stats.rpm_60s = self.telemetry.rpm_60s(now_ms);
        self.stats.fill_ratio = self.telemetry.fill_ratio();
        self.stats.posted_shares_micro = self.telemetry.total_posted_shares().0;
        self.stats.filled_shares_micro = self.telemetry.total_filled_shares().0;
        self.stats.markout_1s_bps = self.telemetry.avg_markout_1s_bps();
        self.stats.markout_5s_bps = self.telemetry.avg_markout_5s_bps();
        self.stats.markout_1s_samples = self.telemetry.markout_1s_count();
        self.stats.markout_5s_samples = self.telemetry.markout_5s_count();
        self.stats.markout_1s_micro = self.telemetry.avg_markout_1s_micro();
        self.stats.markout_5s_micro = self.telemetry.avg_markout_5s_micro();
        if let Some(ks) = &self.kelly {
            let snap = ks.snapshot();
            self.stats.kelly_initial_bankroll_micro = Some(
                self.kelly_start_bankroll_micro
                    .unwrap_or_else(|| ks.bankroll_micro()),
            );
            self.stats.kelly_final_bankroll_micro = Some(snap.bankroll_micro);
            self.stats.kelly_peak_bankroll_micro = Some(snap.peak_bankroll_micro);
            self.stats.kelly_max_drawdown_pct = Some(ks.max_drawdown_pct());
            self.stats.kelly_final_v_max_micro = Some(snap.v_max_micro.0);
            self.stats.kelly_final_f_eff = Some(snap.f_eff);
            self.stats.kelly_final_regime = Some(snap.regime.as_str());
        }
        Ok(())
    }
}

const REPLAY_MANDATORY_FLATTEN_SECS: u64 = 30;

fn window_markout_bps(sum_micro: i64, samples: u64) -> f64 {
    if samples == 0 {
        0.0
    } else {
        (sum_micro as f64 / samples as f64) / 100.0
    }
}

#[allow(clippy::too_many_arguments)]
fn build_risk_actor(
    harness: ActorPipelineHarness,
    risk_config: RiskConfig,
    entry_open_delay_secs: u64,
    entry_cutoff_secs: Option<u64>,
    initial_tick_size: MicroUsdc,
    now_ns: u64,
    fault: FaultInjection,
    feed_health_mode: FeedHealthMode,
    binance_required: bool,
    profitable_cross_cfg: Option<risk_lifecycle::ProfitableCrossConfig>,
) -> Result<RiskActor, Box<dyn Error>> {
    let min_order_size_shares = risk_config.min_order_size_shares;
    let risk_engine = DollarNotionalRiskEngine::new(risk_config)?;
    let hysteresis = HysteresisGate::new(HysteresisConfig {
        hysteresis_buf: 0.25,
        min_order_size_shares,
    })?;
    let lifecycle = EpochLifecycleController::new(LifecycleConfig {
        pre_expiry_lockout_secs: 60,
        mandatory_flatten_secs: REPLAY_MANDATORY_FLATTEN_SECS,
        terminal_lockout_secs: 15,
        min_order_size_shares,
        entry_open_delay_secs,
        entry_cutoff_secs,
        ..Default::default()
    })?;
    let breakers = CircuitBreakers::new(
        BreakerConfig {
            binance_required,
            ..Default::default()
        },
        initial_tick_size,
        now_ns,
    );
    Ok(
        RiskActor::new(harness, risk_engine, hysteresis, lifecycle, breakers, fault)
            .with_feed_health_mode(feed_health_mode)
            .with_profitable_cross_config(profitable_cross_cfg)?,
    )
}

struct ManagedLifecycleSession {
    sim: LivePaperSimulator,
    supervisor: ActorSupervisor,
    actor_shutdown: Arc<AtomicBool>,
    pricing_tx: mpsc::Sender<(PricingJob, oneshot::Sender<PricingAck>)>,
    risk_tx: mpsc::Sender<(RiskJob, oneshot::Sender<RiskAck>)>,
}

impl ManagedLifecycleSession {
    fn shutdown_returning_sim(self) -> Result<LivePaperSimulator, Box<dyn Error>> {
        self.actor_shutdown.store(true, Ordering::Release);
        drop(self.pricing_tx);
        drop(self.risk_tx);
        self.supervisor.join()?;
        Ok(self.sim)
    }
}

fn spawn_managed_session(
    desc: MarketDescriptor,
    cfg: &EngineConfig,
    args: &LifecycleArgs,
    initial_now_ns: u64,
    clock: MonotonicClock,
    feed_health_mode: FeedHealthMode,
    binance_required: bool,
) -> Result<ManagedLifecycleSession, Box<dyn Error>> {
    let (harness, priority_rx, routine_rx) = ActorPipelineHarness::new(64, 16);
    let v_max_micro = MicroUsdc(args.v_max.saturating_mul(1_000_000));
    let min_order_shares = desc
        .min_order_size_micro
        .as_u64()
        .div_ceil(ONE_SHARE_MICRO)
        .max(1);

    let profitable_cross_cfg = args.exp_leg2_profit_cross_min_edge_micro.map(|min_edge| {
        risk_lifecycle::ProfitableCrossConfig {
            mode: args.exp_leg2_profit_cross_mode,
            min_net_edge_micro: min_edge,
            cooldown_ms: risk_lifecycle::DEFAULT_PROFIT_CROSS_COOLDOWN_MS,
            max_tau_secs: args.exp_leg2_profit_cross_max_tau_secs,
        }
    });

    let (kelly_opt, risk_v_max_micro, dynamic_slice_notional_micro, kelly_halted) =
        match args.kelly.resolve()? {
            Some((_spec, k_cfg, k_state)) => {
                let sizer = match &k_state {
                    Some(path) => KellySizer::load_or_init(path, k_cfg)?,
                    None => KellySizer::new(k_cfg)?,
                };
                let snap = sizer.snapshot();
                (
                    Some((sizer, k_state)),
                    snap.exposure_v_max_micro,
                    (!snap.halted).then_some(snap.slice_notional_micro),
                    snap.halted,
                )
            }
            None => (None, v_max_micro, None, false),
        };

    let risk_actor = build_risk_actor(
        harness.clone(),
        RiskConfig {
            v_max_micro: risk_v_max_micro,
            base_order_size_shares: args.base_size,
            min_order_size_shares: min_order_shares,
            cap_tier1_reducing_to_delta: cfg.cap_tier1_reducing_to_delta,
            dynamic_slice_notional_micro,
            kelly_halted,
            ..Default::default()
        },
        cfg.entry_open_delay_secs,
        cfg.entry_cutoff_secs,
        desc.tick_size_micro,
        initial_now_ns,
        args.fault.into(),
        feed_health_mode,
        binance_required,
        profitable_cross_cfg,
    )?;

    let mut pipe_cfg = MathPipelineConfig::from_engine_config(cfg)?;
    pipe_cfg.station2.epoch_secs =
        (desc.expiry_ts_ms.saturating_sub(desc.start_ts_ms) as f64 / 1000.0).max(1.0);
    let math_pipeline = MathPipeline::new(pipe_cfg, clock)?;

    let broker_cfg = FifoBrokerConfig {
        order_latency_ms: args.latency_ms,
        cancel_latency_ms: args.latency_ms,
        queue_decay_policy: args.queue_decay,
    };
    let entry_toxicity_cfg = (args.exp_entry_toxic_spread_micro.is_some()
        || args.exp_entry_toxic_usd_flow_micro.is_some())
    .then_some(EntryToxicityConfig {
        spread_threshold_micro: args.exp_entry_toxic_spread_micro,
        usd_flow_threshold_micro: args.exp_entry_toxic_usd_flow_micro,
        flow_window_ms: args.exp_entry_toxic_flow_window_ms,
        cancel_resting: args.exp_entry_toxic_mode == ExpEntryToxicMode::AdmitCancel,
        flat_tol_micro: args.exp_entry_toxic_flat_tol_micro,
    });
    let mut sim = LivePaperSimulator::new(
        desc,
        args.candidate_id.clone(),
        broker_cfg,
        v_max_micro,
        args.base_size,
        cfg.max_entry_prob,
        cfg.max_entry_price,
        cfg.tier1_hedge_trigger_price,
        cfg.cap_tier1_reducing_to_delta,
        entry_toxicity_cfg,
        args.display,
        args.verbose_latency,
        harness.clone(),
        priority_rx,
        routine_rx,
    )?
    .with_exp_leg1_max_notional_micro(args.exp_leg1_max_notional_micro);
    if let Some((sizer, state_path)) = kelly_opt {
        sim = sim.with_kelly(sizer, state_path);
    }

    let mut supervisor = ActorSupervisor::new(harness);
    let actor_shutdown = supervisor.shutdown_flag();
    let (pricing_tx, pricing_rx) = mpsc::channel::<(PricingJob, oneshot::Sender<PricingAck>)>(4);
    let (risk_tx, risk_rx) = mpsc::channel::<(RiskJob, oneshot::Sender<RiskAck>)>(4);

    let pricing_harness = sim.harness.clone();
    let pricing_shutdown = Arc::clone(&actor_shutdown);
    supervisor.spawn("pricing", args.pinning.pricing_core, move || {
        pricing_actor_loop(math_pipeline, pricing_harness, pricing_rx, pricing_shutdown);
    })?;

    let risk_shutdown = Arc::clone(&actor_shutdown);
    supervisor.spawn("risk", args.pinning.risk_core, move || {
        risk_actor_loop(risk_actor, risk_rx, risk_shutdown);
    })?;

    Ok(ManagedLifecycleSession {
        sim,
        supervisor,
        actor_shutdown,
        pricing_tx,
        risk_tx,
    })
}

#[allow(clippy::too_many_arguments)]
fn finalize_and_report_session(
    sim: &mut LivePaperSimulator,
    final_ms: u64,
    final_ns: u64,
    source_tag: &str,
    (pricing_lat, risk_lat, total_lat): (
        &mut LatencyTracker,
        &mut LatencyTracker,
        &mut LatencyTracker,
    ),
    mut jsonl: JsonlWriter,
    manifest_receipt: Option<(&ActiveManifestReceipt, &PathBuf)>,
) -> Result<(), Box<dyn Error>> {
    sim.finalize_stats(final_ms, final_ns, &mut jsonl)?;
    let p_summary = pricing_lat.summary();
    let r_summary = risk_lat.summary();
    let t_summary = total_lat.summary();

    print_lifecycle_summary(&sim.stats, &p_summary, &r_summary, &t_summary);
    record_lifecycle_summary_jsonl(
        &mut jsonl,
        final_ms,
        final_ns,
        source_tag,
        &sim.desc.slug,
        sim.candidate_id.as_deref(),
        &sim.stats,
        &p_summary,
        &r_summary,
        &t_summary,
    )?;
    jsonl.close()?;
    if let (Some(ks), Some(state_path)) = (&sim.kelly, &sim.kelly_state_path) {
        ks.save_to_path(state_path)?;
    }
    if let Some((receipt, output_jsonl_path)) = manifest_receipt {
        write_finalization_sidecar(receipt, output_jsonl_path, &sim.stats)?;
    }
    Ok(())
}

/// Formats a probability bound in `[0, 1]` as a percentage (`0.8` -> `80%`, `0.65` -> `65%`).
fn fmt_prob_pct(p: f64) -> String {
    let mut s = format!("{:.2}", p * 100.0);
    if s.contains('.') {
        while s.ends_with('0') {
            s.pop();
        }
        if s.ends_with('.') {
            s.pop();
        }
    }
    format!("{s}%")
}

/// Formats a normalized price cap in `[0, 1]` as dollars (`0.65` -> `$0.65`).
fn fmt_price_cap_usd(p: f64) -> String {
    let micro = ((p * 1_000_000.0) + 1e-9).floor() as u64;
    fmt_usd_full(micro)
}

/// Formats the effective engine tuning using the same double-column KV layout and
/// robust top/bottom header borders as the startup lifecycle header.
fn format_engine_config_banner(t: Theme, cfg: &EngineConfig) -> String {
    let bool_val = |v: bool| {
        if v { t.green("true") } else { t.muted("false") }
    };
    let dry_run_val = if cfg.dry_run {
        t.green("true")
    } else {
        t.bold_red("false")
    };
    let exec_mode_val = match cfg.execution_mode {
        core_types::ExecutionMode::Paper => t.bold_green("Paper"),
        core_types::ExecutionMode::DryRun => t.yellow("DryRun"),
        core_types::ExecutionMode::CanaryLive => t.bold_red("CanaryLive"),
    };
    let opt_str = |opt: Option<String>| opt.map_or_else(|| t.muted("off"), |v| t.bold(&v));

    let rows: [(&str, String, &str); 21] = [
        (
            "Gamma:",
            t.bold(&cfg.gamma.to_string()),
            "Risk aversion strength; scales the variance spread term",
        ),
        (
            "Variance Mode:",
            t.cyan(&format!("{:?}", cfg.variance_mode)),
            "Remaining-variance estimate into expiry",
        ),
        (
            "Kappa Mode:",
            t.cyan(&format!("{:?}", cfg.kappa_mode)),
            "How quickly order depth thins away from best price",
        ),
        (
            "SG Mode:",
            t.cyan(&format!("{:?}", cfg.sg_mode)),
            "Smooths tick noise using past prices only (no look-ahead)",
        ),
        (
            "Include Variance Spread:",
            bool_val(cfg.include_variance_spread),
            "Adds gamma*V_rem variance term to spread",
        ),
        (
            "Min Combined Spread:",
            t.bold(&format!(
                "{} ({} tick)",
                fmt_usd_full(cfg.min_combined_spread_micro.0),
                cfg.min_spread_ticks
            )),
            "Floor on combined quote spread",
        ),
        (
            "Max Combined Bid:",
            t.bold(&fmt_usd_full(cfg.max_combined_bid_micro.0)),
            "Cap on UP+DOWN bid sum",
        ),
        (
            "Cross Tick Loss Cap:",
            opt_str(cfg.max_cross_tick_loss_micro.map(fmt_usd_full)),
            "Maximum loss absorbed to close a cross-tick pair",
        ),
        (
            "Max Entry Prob:",
            opt_str(cfg.max_entry_prob.map(fmt_prob_pct)),
            "Blocks fresh entries outside [1-p, p]",
        ),
        (
            "Max Entry Price:",
            opt_str(cfg.max_entry_price.map(fmt_price_cap_usd)),
            "Blocks fresh entries priced strictly above this",
        ),
        (
            "Lead/Lag Threshold:",
            t.bold(&cfg.lead_lag_cancel_threshold.to_string()),
            "Defensive-cancel trigger on lead/lag shift",
        ),
        (
            "Lead/Lag Window:",
            t.bold(&format!("{} ms", cfg.lead_lag_window_ms)),
            "Lookback window for the lead/lag signal",
        ),
        (
            "Lead/Lag Cooldown:",
            t.bold(&format!("{} ms", cfg.lead_lag_cooldown_ms)),
            "Minimum time between defensive cancels",
        ),
        (
            "Lead/Lag Directional:",
            bool_val(cfg.lead_lag_directional),
            "Cancel only the endangered side",
        ),
        (
            "Hedge Skew Multiplier:",
            t.bold(&cfg.hedge_skew_mult.to_string()),
            "Reduce-side skew strength: 1=full, 0=passive",
        ),
        (
            "Cap Tier-1 Reducing:",
            bool_val(cfg.cap_tier1_reducing_to_delta),
            "Limit Tier-1 reduce size to |delta q|",
        ),
        (
            "Tier-1 Hedge Trigger:",
            opt_str(cfg.tier1_hedge_trigger_price.map(|p| p.to_string())),
            "Opposing ask unlocking T1/T2 deficit hedge",
        ),
        (
            "Entry Open Delay:",
            t.bold(&format!("{} s", cfg.entry_open_delay_secs)),
            "Opening seconds skipping fresh Leg-1 entries",
        ),
        (
            "Entry Cutoff:",
            opt_str(cfg.entry_cutoff_secs.map(|s| format!("{s} s"))),
            "Elapsed seconds stopping fresh Leg-1 entries",
        ),
        (
            "Execution Mode:",
            exec_mode_val,
            "Paper / dry-run / canary-live safety mode",
        ),
        (
            "Dry Run:",
            dry_run_val,
            "Order gates armed; no live dispatch",
        ),
    ];

    let mut lines = Vec::with_capacity(rows.len() + 1);
    lines.push(format_section_banner(
        t,
        "ACTIVE CONFIG PARAMETERS",
        Some("effective engine tuning and guard thresholds"),
    ));
    for (label, val, desc) in rows {
        let val_cell = crate::width::pad_visible_right(&val, crate::width::CONFIG_VALUE_WIDTH);
        lines.push(format_kv_line(
            t,
            label,
            &format!("{val_cell} {}", t.gray(desc)),
        ));
    }
    lines.join("\n")
}

/// Prints the effective engine tuning that will drive this epoch (live/replay).
fn print_engine_config_banner(cfg: &EngineConfig) {
    println!();
    println!("{}", format_engine_config_banner(theme::current(), cfg));
}

/// Deterministic priority order when two live ingress events share identical `rx_mono_ns`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum LiveEventPriority {
    Health = 0,
    Poly = 1,
    Binance = 2,
    Oracle = 3,
}

#[derive(Debug, Clone)]
#[allow(clippy::large_enum_variant)]
enum LiveIngressEvent {
    Health(FeedHealthEvent),
    Poly(PolyMarketEvent),
    Binance(BinanceSpotEvent),
    Oracle(OracleTwapEvent),
}

#[derive(Debug, Clone)]
struct TimedLiveEvent {
    rx_mono_ns: u64,
    priority: LiveEventPriority,
    source_seq: u64,
    event: LiveIngressEvent,
}

#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
struct LiveEventOrderingStats {
    out_of_order_events: u64,
    max_out_of_order_ns: u64,
}

/// Orders drained live ingress events by `rx_mono_ns`, breaking ties deterministically by
/// `(priority, source_seq)`.
fn sort_live_events(events: &mut [TimedLiveEvent]) {
    events.sort_by_key(|ev| (ev.rx_mono_ns, ev.priority, ev.source_seq));
}

/// Resolves monotonic simulator `(ev_ts_ms, eff_mono_ns, was_out_of_order)` for an ingress event.
/// Out-of-order late events increment `stats` without regressing the simulator clock.
fn resolve_monotonic_event_time(
    rx_mono_ns: u64,
    last_processed_mono_ns: &mut u64,
    base_adj_ms: u64,
    base_mono_ns: u64,
    stats: &mut LiveEventOrderingStats,
) -> (u64, u64, bool) {
    if rx_mono_ns < *last_processed_mono_ns {
        let delta_ns = last_processed_mono_ns.saturating_sub(rx_mono_ns);
        stats.out_of_order_events = stats.out_of_order_events.saturating_add(1);
        stats.max_out_of_order_ns = stats.max_out_of_order_ns.max(delta_ns);
        let eff_mono_ns = *last_processed_mono_ns;
        let ev_ts_ms =
            base_adj_ms.saturating_add(eff_mono_ns.saturating_sub(base_mono_ns) / 1_000_000);
        (ev_ts_ms, eff_mono_ns, true)
    } else {
        *last_processed_mono_ns = rx_mono_ns;
        let ev_ts_ms =
            base_adj_ms.saturating_add(rx_mono_ns.saturating_sub(base_mono_ns) / 1_000_000);
        (ev_ts_ms, rx_mono_ns, false)
    }
}

/// Discards queued CLOB events from pre-rollover epochs while leaving
/// `min_epoch` (and newer) events intact in the ring buffer.
fn discard_stale_poly_events_before_epoch(
    poly_cons: &mut rtrb::Consumer<PolyMarketEvent>,
    min_epoch: u64,
) {
    while let Ok(epoch) = poly_cons.peek().map(PolyMarketEvent::epoch) {
        if epoch >= min_epoch {
            break;
        }
        let _ = poly_cons.pop();
    }
}

async fn run_live_epoch(args: LifecycleArgs, clock: MonotonicClock) -> Result<(), Box<dyn Error>> {
    let mut cfg = EngineConfig::from_env()?;
    args.math.apply_to(&mut cfg)?;
    print_engine_config_banner(&cfg);
    feeds::install_tls_provider();

    let duration_limit = parse_duration_arg(&args.duration)?;

    let t = theme::current();
    println!(
        "  {} Discovering active Polymarket 5-minute BTC market...",
        t.badge(Badge::Info)
    );
    let fresh = match crate::window_gate::wait_and_discover_fresh_5m_market(
        &cfg,
        args.allow_mid_window,
        15_000,
    )
    .await?
    {
        crate::window_gate::GateOutcome::Ready(fresh) => fresh,
        crate::window_gate::GateOutcome::Cancelled => return Ok(()),
    };
    let crate::window_gate::FreshWindowDiscovery {
        discovery,
        offset_est,
        desc,
        ..
    } = fresh;

    if offset_est.is_drift_exceeded() {
        let drift_ms = offset_est.offset_ms().unwrap_or_default();
        return Err(format!(
            "host clock drift {drift_ms}ms exceeds the {}ms tolerance; in an elevated shell run \
             `{}`, then rerun",
            cfg.clock_drift_max_ms,
            crate::preflight::CLOCK_FIX_HINT
        )
        .into());
    }

    ensure_run_output_available(&args.jsonl)?;
    let mut jsonl = JsonlWriter::create(&args.jsonl)?;
    let manifest_receipt = write_run_manifest_sidecar(&ManifestBuildContext {
        runtime_mode: "live",
        dataset_or_session_id: &desc.slug,
        input_capture_path: None,
        feed_health_policy: "organic(poly_stale=3000ms,binance_stale=2000ms,binance_required=true)",
        fee_schedule: desc.fee_schedule,
        taker_delay_ms: desc.taker_delay_ms,
        cfg: &cfg,
        args: &args,
    })?;
    let mut pricing_lat = LatencyTracker::new()?;
    let mut risk_lat = LatencyTracker::new()?;
    let mut total_lat = LatencyTracker::new()?;
    let base_raw_ms = MonotonicClock::unix_now_ms()?;
    let base_adj_ms = offset_est.adjusted_unix_ms(base_raw_ms)?;
    let base_mono_ns = clock.now_ns()?;
    println!(
        "  {} Discovered: {} (expires in {}s)",
        t.badge(Badge::Ready),
        t.cyan(&desc.slug),
        desc.expiry_ts_ms.saturating_sub(base_adj_ms) / 1000
    );

    let (poly_prod, mut poly_cons) = RingBuffer::new(DEFAULT_RING_CAPACITY);
    let (bin_prod, mut binance_cons) = RingBuffer::new(DEFAULT_RING_CAPACITY);
    let (ora_prod, mut oracle_cons) = RingBuffer::new(DEFAULT_RING_CAPACITY);
    let (health_tx, mut health_rx) = mpsc::channel(1024);

    let handles = spawn_actors(
        &cfg,
        &desc,
        &discovery,
        clock,
        (poly_prod, bin_prod, ora_prod),
        health_tx,
    )?;

    let mut sess = spawn_managed_session(
        desc,
        &cfg,
        &args,
        base_mono_ns,
        clock,
        FeedHealthMode::Organic,
        true,
    )?;

    println!(
        "  {} Actors: {} | local 8-station FIFO paper simulator armed (V_max=${}, base={}sh, {}ms wire latency)",
        t.badge(Badge::Info),
        args.pinning.summary(),
        args.v_max,
        args.base_size,
        args.latency_ms
    );
    print_stream_column_header(args.display);
    print_epoch_banner(
        sess.sim.epoch_num,
        &sess.sim.desc.slug,
        sess.sim.strike_usd,
        sess.sim.desc.start_ts_ms,
        sess.sim.desc.expiry_ts_ms,
    );

    let deadline = tokio::time::Instant::now() + duration_limit;
    let sleep_deadline = tokio::time::sleep_until(deadline);
    tokio::pin!(sleep_deadline);
    let ctrl_c = tokio::signal::ctrl_c();
    tokio::pin!(ctrl_c);
    // Drain all ingress queues on a 10ms cadence so cross-feed events are ordered by rx_mono_ns
    // with minimal latency skew while strategy evaluation keeps a fixed 100ms (10 Hz) grid.
    let mut poll_interval = tokio::time::interval(Duration::from_millis(10));
    let mut next_step_ns = base_mono_ns.saturating_add(100_000_000);
    let mut last_processed_mono_ns = base_mono_ns;
    let mut source_seq = 0_u64;
    let mut current_poly_epoch = 0_u64;
    let mut batch: Vec<TimedLiveEvent> = Vec::with_capacity(256);
    let mut last_rollover_probe: Option<tokio::time::Instant> = None;
    let mut loop_error: Option<String> = None;

    loop {
        tokio::select! {
            _ = &mut ctrl_c => {
                println!(
                    "\n  {} Ctrl+C received, shutting down live 8-station simulator...",
                    t.badge(Badge::Signal)
                );
                break;
            }
            _ = &mut sleep_deadline => {
                println!(
                    "\n  {} Reached target duration {}, shutting down...",
                    t.badge(Badge::Info),
                    args.duration
                );
                break;
            }
            _ = poll_interval.tick() => {
                batch.clear();
                while let Ok(ev) = health_rx.try_recv() {
                    let rx_mono_ns = ev.mono_ns();
                    source_seq = source_seq.saturating_add(1);
                    batch.push(TimedLiveEvent {
                        rx_mono_ns,
                        priority: LiveEventPriority::Health,
                        source_seq,
                        event: LiveIngressEvent::Health(ev),
                    });
                }
                while let Ok(ev) = poly_cons.pop() {
                    if ev.epoch() < current_poly_epoch {
                        continue;
                    }
                    let rx_mono_ns = ev.rx_mono_ns();
                    source_seq = source_seq.saturating_add(1);
                    batch.push(TimedLiveEvent {
                        rx_mono_ns,
                        priority: LiveEventPriority::Poly,
                        source_seq,
                        event: LiveIngressEvent::Poly(ev),
                    });
                }
                while let Ok(ev) = binance_cons.pop() {
                    let rx_mono_ns = ev.rx_mono_ns();
                    source_seq = source_seq.saturating_add(1);
                    batch.push(TimedLiveEvent {
                        rx_mono_ns,
                        priority: LiveEventPriority::Binance,
                        source_seq,
                        event: LiveIngressEvent::Binance(ev),
                    });
                }
                while let Ok(ev) = oracle_cons.pop() {
                    let rx_mono_ns = ev.rx_mono_ns();
                    source_seq = source_seq.saturating_add(1);
                    batch.push(TimedLiveEvent {
                        rx_mono_ns,
                        priority: LiveEventPriority::Oracle,
                        source_seq,
                        event: LiveIngressEvent::Oracle(ev),
                    });
                }

                sort_live_events(&mut batch);

                for item in batch.drain(..) {
                    let (ev_ts_ms, eff_mono_ns, _) = resolve_monotonic_event_time(
                        item.rx_mono_ns,
                        &mut last_processed_mono_ns,
                        base_adj_ms,
                        base_mono_ns,
                        &mut sess.sim.live_ordering_stats,
                    );
                    match item.event {
                        LiveIngressEvent::Health(ev) => {
                            if let Err(err) =
                                sess.sim.advance_sim_time(ev_ts_ms, eff_mono_ns, &mut jsonl)
                            {
                                loop_error = Some(err.to_string());
                                break;
                            }
                            sess.sim.on_health_event(ev, item.rx_mono_ns);
                        }
                        LiveIngressEvent::Poly(ev) => {
                            if let Err(err) =
                                sess.sim
                                    .on_poly_event(ev, ev_ts_ms, eff_mono_ns, &mut jsonl)
                            {
                                loop_error = Some(err.to_string());
                                break;
                            }
                        }
                        LiveIngressEvent::Binance(ev) => {
                            if let Err(err) =
                                sess.sim.advance_sim_time(ev_ts_ms, eff_mono_ns, &mut jsonl)
                            {
                                loop_error = Some(err.to_string());
                                break;
                            }
                            sess.sim.on_binance_event(ev, ev_ts_ms, item.rx_mono_ns);
                        }
                        LiveIngressEvent::Oracle(ev) => {
                            if let Err(err) =
                                sess.sim.advance_sim_time(ev_ts_ms, eff_mono_ns, &mut jsonl)
                            {
                                loop_error = Some(err.to_string());
                                break;
                            }
                            sess.sim.on_oracle_event(ev);
                        }
                    }
                }
                if loop_error.is_some() {
                    break;
                }

                let now_ns = clock.now_ns()?;
                if now_ns < next_step_ns {
                    continue;
                }
                while next_step_ns <= now_ns {
                    next_step_ns = next_step_ns.saturating_add(100_000_000);
                }

                let step_mono_ns = now_ns.max(last_processed_mono_ns);
                last_processed_mono_ns = step_mono_ns;
                let now_ms = base_adj_ms
                    .saturating_add(step_mono_ns.saturating_sub(base_mono_ns) / 1_000_000);
                let clock_offset_ms = offset_est.offset_ms().unwrap_or(0);

                let mut latencies = LiveLatencies {
                    pricing: &mut pricing_lat,
                    risk: &mut risk_lat,
                    total: &mut total_lat,
                };
                let actors = LiveActorChannels {
                    pricing_tx: &sess.pricing_tx,
                    risk_tx: &sess.risk_tx,
                };
                if let Err(err) = sess
                    .sim
                    .step_tick(
                        now_ms,
                        step_mono_ns,
                        clock_offset_ms,
                        &actors,
                        &mut latencies,
                        &mut jsonl,
                    )
                    .await
                {
                    loop_error = Some(err.to_string());
                    break;
                }

                let tau_secs = sess.sim.desc.expiry_ts_ms.saturating_sub(now_ms) / 1000;
                if now_ms >= sess.sim.desc.expiry_ts_ms || (sess.sim.market_resolved_flag && tau_secs == 0) {
                    if let Err(err) = sess.sim.settle_expired_epoch_if_needed(now_ms, step_mono_ns, &mut jsonl) {
                        loop_error = Some(err.to_string());
                        break;
                    }
                    let probe_due = last_rollover_probe
                        .is_none_or(|t| t.elapsed() >= Duration::from_secs(1));
                    if probe_due {
                        last_rollover_probe = Some(tokio::time::Instant::now());
                        match discover_next_5m_market(
                            &discovery,
                            &offset_est,
                            &sess.sim.desc.condition_id,
                        )
                        .await
                        {
                            Ok(next_desc) => {
                                match handles
                                    .send_clob_rollover(
                                        next_desc.asset_id_up.clone(),
                                        next_desc.asset_id_dn.clone(),
                                    )
                                    .await
                                {
                                    Ok(new_epoch) => {
                                        current_poly_epoch = new_epoch;
                                        discard_stale_poly_events_before_epoch(
                                            &mut poly_cons,
                                            current_poly_epoch,
                                        );
                                    }
                                    Err(err) => {
                                        loop_error = Some(err.to_string());
                                        break;
                                    }
                                }
                                if let Err(err) = sess.sim.rollover_to_market(next_desc, now_ms, step_mono_ns, &mut jsonl) {
                                    loop_error = Some(err.to_string());
                                    break;
                                }
                                last_rollover_probe = None;
                            }
                            Err(err) => {
                                eprintln!(
                                    "  {} Awaiting next 5m BTC market after {}: {err}",
                                    t.badge(Badge::Epoch),
                                    sess.sim.desc.slug
                                );
                            }
                        }
                    }
                }
            }
        }
    }

    let final_ns = clock.now_ns()?;
    let final_ms = base_adj_ms.saturating_add(final_ns.saturating_sub(base_mono_ns) / 1_000_000);

    sess.actor_shutdown.store(true, Ordering::Release);
    let ManagedLifecycleSession {
        mut sim,
        supervisor,
        pricing_tx,
        risk_tx,
        ..
    } = sess;
    drop(pricing_tx);
    drop(risk_tx);
    let supervisor_result = supervisor.join();
    shutdown_actors(handles, cfg.polybolt_enabled).await;

    if let Some(message) = loop_error {
        return Err(message.into());
    }
    supervisor_result?;

    finalize_and_report_session(
        &mut sim,
        final_ms,
        final_ns,
        "live",
        (&mut pricing_lat, &mut risk_lat, &mut total_lat),
        jsonl,
        Some((&manifest_receipt, &args.jsonl)),
    )
}

async fn run_replay_epoch(
    args: LifecycleArgs,
    input_path: PathBuf,
    clock: MonotonicClock,
) -> Result<(), Box<dyn Error>> {
    let has_content = BufReader::new(File::open(&input_path)?)
        .lines()
        .any(|line| line.is_ok_and(|l| !l.trim().is_empty()));
    if !has_content {
        return Err("replay input file is empty".into());
    }

    let mut cfg = EngineConfig::from_env()?;
    args.math.apply_to(&mut cfg)?;
    print_engine_config_banner(&cfg);
    ensure_run_output_available(&args.jsonl)?;
    let mut jsonl = JsonlWriter::create(&args.jsonl)?;
    let mut pricing_lat = LatencyTracker::new()?;
    let mut risk_lat = LatencyTracker::new()?;
    let mut total_lat = LatencyTracker::new()?;

    let dataset_id = input_path
        .file_stem()
        .map(|s| s.to_string_lossy().into_owned())
        .unwrap_or_else(|| "replay".to_string());
    let manifest_receipt = write_run_manifest_sidecar(&ManifestBuildContext {
        runtime_mode: "replay",
        dataset_or_session_id: &dataset_id,
        input_capture_path: Some(&input_path),
        feed_health_policy: "organic(poly_stale=3000ms,binance_stale=2000ms,binance_required=true,replay_clock=true)",
        fee_schedule: FeeSchedule::btc_5m_default(),
        taker_delay_ms: 50,
        cfg: &cfg,
        args: &args,
    })?;

    let reader = BufReader::new(File::open(&input_path)?);
    let mut max_outer_mono = 0_u64;
    let mut time_anchor: Option<(u64, u64)> = None;
    let mut next_eval_ms: Option<u64> = None;
    let mut last_sim_ms = 0_u64;
    let mut last_sim_ns = 0_u64;
    let mut epoch = 0_u64;
    let mut session: Option<ManagedLifecycleSession> = None;
    // Spot ticks observed at/after the outgoing market's expiry. They must not
    // mutate the prior settlement, but they seed the next market after rollover.
    let mut post_expiry_spots: Vec<(u64, f64)> = Vec::new();

    for line_res in reader.lines() {
        let line = line_res?;
        if line.trim().is_empty() {
            continue;
        }
        let env: RawJsonlEnvelope = serde_json::from_str(&line)?;
        if env.mono_ns < max_outer_mono {
            return Err(format!(
                "non-monotonic replay mono_ns: {} < {}",
                env.mono_ns, max_outer_mono
            )
            .into());
        }
        max_outer_mono = env.mono_ns;

        let (anchor_ts_ms, anchor_mono_ns) =
            *time_anchor.get_or_insert((env.ts_unix_ms, env.mono_ns));
        let cur_sim_ns = env.mono_ns.saturating_sub(anchor_mono_ns);
        let cur_sim_ms = anchor_ts_ms.saturating_add(cur_sim_ns / 1_000_000);
        last_sim_ms = cur_sim_ms;
        last_sim_ns = cur_sim_ns;

        // If the active market expired at or before this event, settle it at the
        // expiry boundary before post-expiry prices can mutate settlement state.
        if let Some(sess) = session.as_mut()
            && !sess.sim.epoch_settled
            && cur_sim_ms >= sess.sim.desc.expiry_ts_ms
        {
            let expiry_ms = sess.sim.desc.expiry_ts_ms;
            {
                let mut latencies = LiveLatencies {
                    pricing: &mut pricing_lat,
                    risk: &mut risk_lat,
                    total: &mut total_lat,
                };
                step_replay_eval_grid(
                    sess,
                    anchor_ts_ms,
                    expiry_ms,
                    &mut next_eval_ms,
                    &mut latencies,
                    &mut jsonl,
                )
                .await?;
            }
            let expiry_ns = expiry_ms
                .saturating_sub(anchor_ts_ms)
                .saturating_mul(1_000_000);
            sess.sim
                .settle_expired_epoch_if_needed(expiry_ms, expiry_ns, &mut jsonl)?;
        }
        if let Some(sess) = session.as_mut()
            && sess.sim.epoch_settled
            && cur_sim_ms >= sess.sim.desc.expiry_ts_ms
        {
            match env.event.as_str() {
                "market_discovered" => {
                    let desc: MarketDescriptor = serde_json::from_value(env.payload)?;
                    desc.validate()?;
                    if desc.condition_id != sess.sim.desc.condition_id {
                        epoch = epoch.saturating_add(1);
                        sess.sim
                            .rollover_to_market(desc, cur_sim_ms, cur_sim_ns, &mut jsonl)?;
                        for (ts_ms, spot) in post_expiry_spots.drain(..) {
                            sess.sim.observe_spot(spot, ts_ms);
                        }
                        next_eval_ms =
                            Some(cur_sim_ms.checked_add(100).ok_or(
                                "replay timestamp too large to advance the evaluation grid",
                            )?);
                    }
                }
                "binance_tick" => {
                    let ev: BinanceSpotEvent = serde_json::from_value(env.payload)?;
                    sess.sim.push_binance_heartbeat(cur_sim_ns);
                    let spot = match &ev {
                        BinanceSpotEvent::BookTicker { bid_e8, ask_e8, .. } => {
                            (*bid_e8 as f64 + *ask_e8 as f64) / 200_000_000.0
                        }
                        BinanceSpotEvent::AggTrade { price_e8, .. } => {
                            *price_e8 as f64 / 100_000_000.0
                        }
                    };
                    if spot > 0.0 && spot.is_finite() {
                        sess.sim.latest_spot = Some(spot);
                        post_expiry_spots.push((cur_sim_ms, spot));
                    }
                }
                "polybolt_event" => {
                    let ev: OracleTwapEvent = serde_json::from_value(env.payload)?;
                    let spot_opt = match &ev {
                        OracleTwapEvent::ChainlinkSpot { spot_e8, .. } => {
                            Some(*spot_e8 as f64 / 100_000_000.0)
                        }
                        OracleTwapEvent::ChainlinkTwap {
                            twap_e8, spot_e8, ..
                        } => {
                            let effective = if *spot_e8 > 0 { *spot_e8 } else { *twap_e8 };
                            Some(effective as f64 / 100_000_000.0)
                        }
                    };
                    if let Some(spot) = spot_opt
                        && spot > 0.0
                        && spot.is_finite()
                    {
                        sess.sim.latest_spot = Some(spot);
                        post_expiry_spots.push((cur_sim_ms, spot));
                    }
                }
                "poly_book" | "poly_price_change" | "poly_trade" | "poly_tick_size"
                | "poly_bba" => {
                    sess.sim.push_poly_heartbeat(cur_sim_ns);
                }
                "feed_health" => {
                    let ev: FeedHealthEvent = serde_json::from_value(env.payload)?;
                    sess.sim.on_health_event(ev, cur_sim_ns);
                }
                "clock_sync" | "feeds_summary" => {}
                other => {
                    return Err(format!("unknown event `{other}` in replay input").into());
                }
            }
            continue;
        }

        if let Some(sess) = session.as_mut() {
            let mut latencies = LiveLatencies {
                pricing: &mut pricing_lat,
                risk: &mut risk_lat,
                total: &mut total_lat,
            };
            step_replay_eval_grid(
                sess,
                anchor_ts_ms,
                cur_sim_ms,
                &mut next_eval_ms,
                &mut latencies,
                &mut jsonl,
            )
            .await?;
        }

        match env.event.as_str() {
            "market_discovered" => {
                let desc: MarketDescriptor = serde_json::from_value(env.payload)?;
                desc.validate()?;
                if let Some(sess) = session.as_mut() {
                    if desc.condition_id != sess.sim.desc.condition_id {
                        epoch = epoch.saturating_add(1);
                        sess.sim
                            .rollover_to_market(desc, cur_sim_ms, cur_sim_ns, &mut jsonl)?;
                        for (ts_ms, spot) in post_expiry_spots.drain(..) {
                            sess.sim.observe_spot(spot, ts_ms);
                        }
                        next_eval_ms =
                            Some(cur_sim_ms.checked_add(100).ok_or(
                                "replay timestamp too large to advance the evaluation grid",
                            )?);
                    }
                } else {
                    let sess = spawn_managed_session(
                        desc,
                        &cfg,
                        &args,
                        cur_sim_ns,
                        clock,
                        FeedHealthMode::Organic,
                        true,
                    )?;
                    print_stream_column_header(args.display);
                    print_epoch_banner(
                        sess.sim.epoch_num,
                        &sess.sim.desc.slug,
                        sess.sim.strike_usd,
                        sess.sim.desc.start_ts_ms,
                        sess.sim.desc.expiry_ts_ms,
                    );
                    next_eval_ms = Some(
                        cur_sim_ms
                            .checked_add(100)
                            .ok_or("replay timestamp too large to advance the evaluation grid")?,
                    );
                    session = Some(sess);
                }
            }
            "binance_tick" => {
                if let Some(sess) = session.as_mut() {
                    let ev: BinanceSpotEvent = serde_json::from_value(env.payload)?;
                    sess.sim.on_binance_event(ev, cur_sim_ms, cur_sim_ns);
                }
            }
            "polybolt_event" => {
                if let Some(sess) = session.as_mut() {
                    let ev: OracleTwapEvent = serde_json::from_value(env.payload)?;
                    sess.sim.on_oracle_event(ev);
                }
            }
            "poly_book" | "poly_price_change" | "poly_trade" | "poly_tick_size" | "poly_bba" => {
                if let Some(sess) = session.as_mut() {
                    let ev = replay_poly_to_market_event(env.event.as_str(), env.payload, epoch)?;
                    sess.sim
                        .on_poly_event(ev, cur_sim_ms, cur_sim_ns, &mut jsonl)?;
                }
            }
            "feed_health" => {
                if let Some(sess) = session.as_mut() {
                    let ev: FeedHealthEvent = serde_json::from_value(env.payload)?;
                    sess.sim.on_health_event(ev, cur_sim_ns);
                }
            }
            "clock_sync" | "feeds_summary" => {}
            other => {
                return Err(format!("unknown event `{other}` in replay input").into());
            }
        }
    }

    const REPLAY_EOF_SETTLE_TOLERANCE_MS: u64 = 2_250;
    let mut sess = session.ok_or("replay file contains no `market_discovered` event")?;
    let (anchor_ts_ms, _) = time_anchor.unwrap_or((last_sim_ms, 0));
    {
        let mut latencies = LiveLatencies {
            pricing: &mut pricing_lat,
            risk: &mut risk_lat,
            total: &mut total_lat,
        };
        step_replay_eval_grid(
            &mut sess,
            anchor_ts_ms,
            last_sim_ms,
            &mut next_eval_ms,
            &mut latencies,
            &mut jsonl,
        )
        .await?;
    }
    let mut final_ms = last_sim_ms;
    let mut final_ns = last_sim_ns;
    let within_eof_tail_tol =
        sess.sim.desc.expiry_ts_ms.saturating_sub(last_sim_ms) <= REPLAY_EOF_SETTLE_TOLERANCE_MS;
    if last_sim_ms >= sess.sim.desc.expiry_ts_ms || within_eof_tail_tol {
        let settle_ms = last_sim_ms.max(sess.sim.desc.expiry_ts_ms);
        let settle_ns = last_sim_ns.max(
            settle_ms
                .saturating_sub(anchor_ts_ms)
                .saturating_mul(1_000_000),
        );
        sess.sim
            .settle_expired_epoch_if_needed(settle_ms, settle_ns, &mut jsonl)?;
        final_ms = settle_ms;
        final_ns = settle_ns;
    }

    let mut sim = sess.shutdown_returning_sim()?;
    finalize_and_report_session(
        &mut sim,
        final_ms,
        final_ns,
        "replay",
        (&mut pricing_lat, &mut risk_lat, &mut total_lat),
        jsonl,
        Some((&manifest_receipt, &args.jsonl)),
    )
}

async fn step_replay_eval_grid(
    sess: &mut ManagedLifecycleSession,
    anchor_ts_ms: u64,
    cur_sim_ms: u64,
    next_eval_ms: &mut Option<u64>,
    latencies: &mut LiveLatencies<'_>,
    jsonl: &mut JsonlWriter,
) -> Result<(), Box<dyn Error>> {
    const MAX_REPLAY_GAP_CATCHUP_MS: u64 = 600_000;
    if let Some(target) = *next_eval_ms
        && cur_sim_ms.saturating_sub(target) > MAX_REPLAY_GAP_CATCHUP_MS
    {
        let flatten_start_ms = sess
            .sim
            .desc
            .expiry_ts_ms
            .saturating_sub(REPLAY_MANDATORY_FLATTEN_SECS.saturating_mul(1_000));
        eprintln!(
            "  {} replay timestamp gap of {}ms exceeds {MAX_REPLAY_GAP_CATCHUP_MS}ms; fast-forwarding evaluation grid",
            theme::current().badge(Badge::Warn),
            cur_sim_ms.saturating_sub(target)
        );
        if target < flatten_start_ms && cur_sim_ms >= flatten_start_ms {
            if cur_sim_ms.saturating_sub(flatten_start_ms) <= MAX_REPLAY_GAP_CATCHUP_MS {
                *next_eval_ms = Some(flatten_start_ms);
            } else {
                let flatten_ns = flatten_start_ms
                    .saturating_sub(anchor_ts_ms)
                    .saturating_mul(1_000_000);
                let actors = LiveActorChannels {
                    pricing_tx: &sess.pricing_tx,
                    risk_tx: &sess.risk_tx,
                };
                sess.sim
                    .step_tick(flatten_start_ms, flatten_ns, 0, &actors, latencies, jsonl)
                    .await?;
                *next_eval_ms = Some(cur_sim_ms);
            }
        } else {
            *next_eval_ms = Some(cur_sim_ms);
        }
    }

    while let Some(eval_ms) = *next_eval_ms {
        if cur_sim_ms < eval_ms {
            break;
        }
        let eval_ns = eval_ms
            .saturating_sub(anchor_ts_ms)
            .saturating_mul(1_000_000);
        let actors = LiveActorChannels {
            pricing_tx: &sess.pricing_tx,
            risk_tx: &sess.risk_tx,
        };
        sess.sim
            .step_tick(eval_ms, eval_ns, 0, &actors, latencies, jsonl)
            .await?;
        let next_ms = eval_ms
            .checked_add(100)
            .ok_or("replay timestamp too large to advance the evaluation grid")?;
        *next_eval_ms = Some(next_ms);
    }
    Ok(())
}

fn replay_poly_to_market_event(
    tag: &str,
    payload: serde_json::Value,
    epoch: u64,
) -> Result<PolyMarketEvent, Box<dyn Error>> {
    let ev: ReplayPolyEvent = serde_json::from_value(payload)?;
    match ev {
        ReplayPolyEvent::BookSnapshot {
            outcome,
            book,
            rx_mono_ns,
            exch_ts_ms,
        } => {
            if tag != "poly_book" {
                return Err(format!("outer tag `{tag}` mismatches BookSnapshot").into());
            }
            if book.outcome != outcome {
                return Err("replay BookSnapshot outcome mismatch".into());
            }
            let fixed = FixedBook::<10>::try_from_slices(
                outcome,
                &book.bids,
                &book.asks,
                book.last_update_ns,
                book.exchange_ts_ms,
            )?;
            Ok(PolyMarketEvent::BookSnapshot {
                outcome,
                book: fixed,
                rx_mono_ns,
                exch_ts_ms,
                epoch,
            })
        }
        ReplayPolyEvent::PriceChange {
            outcome,
            side,
            price,
            size,
            best_bid,
            best_ask,
            rx_mono_ns,
            exch_ts_ms,
        } => {
            if tag != "poly_price_change" {
                return Err(format!("outer tag `{tag}` mismatches PriceChange").into());
            }
            Ok(PolyMarketEvent::PriceChange {
                outcome,
                side,
                price,
                size,
                best_bid,
                best_ask,
                rx_mono_ns,
                exch_ts_ms,
                epoch,
            })
        }
        ReplayPolyEvent::LastTrade {
            outcome,
            side,
            price,
            size,
            rx_mono_ns,
            exch_ts_ms,
        } => {
            if tag != "poly_trade" {
                return Err(format!("outer tag `{tag}` mismatches LastTrade").into());
            }
            Ok(PolyMarketEvent::LastTrade {
                outcome,
                side,
                price,
                size,
                rx_mono_ns,
                exch_ts_ms,
                epoch,
            })
        }
        ReplayPolyEvent::TickSizeChange {
            outcome,
            new_tick_micro,
            rx_mono_ns,
            exch_ts_ms,
        } => {
            if tag != "poly_tick_size" {
                return Err(format!("outer tag `{tag}` mismatches TickSizeChange").into());
            }
            Ok(PolyMarketEvent::TickSizeChange {
                outcome,
                new_tick_micro,
                rx_mono_ns,
                exch_ts_ms,
                epoch,
            })
        }
        ReplayPolyEvent::BestBidAsk {
            outcome,
            best_bid,
            best_ask,
            rx_mono_ns,
            exch_ts_ms,
        } => {
            if tag != "poly_bba" {
                return Err(format!("outer tag `{tag}` mismatches BestBidAsk").into());
            }
            Ok(PolyMarketEvent::BestBidAsk {
                outcome,
                best_bid,
                best_ask,
                rx_mono_ns,
                exch_ts_ms,
                epoch,
            })
        }
    }
}

async fn discover_next_5m_market(
    discovery: &GammaDiscoveryClient,
    offset_est: &ClockOffsetEstimator,
    expired_condition_id: &str,
) -> Result<MarketDescriptor, Box<dyn Error>> {
    let _sync = discovery.sync_clock(offset_est).await;
    let adj_now = offset_est.adjusted_unix_ms(MonotonicClock::unix_now_ms()?)?;
    let next_desc = discovery.discover_active_5m_btc(adj_now, 15_000).await?;
    if next_desc.condition_id == expired_condition_id {
        return Err("Gamma still returning expired condition_id; awaiting next 5m market".into());
    }
    Ok(next_desc)
}

trait FlattenOutcomeExt {
    fn outcome(&self) -> Option<Outcome>;
}

impl FlattenOutcomeExt for FlattenAction {
    fn outcome(&self) -> Option<Outcome> {
        match self {
            FlattenAction::FlattenFak { outcome, .. } => Some(*outcome),
            _ => None,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::experiment_manifest::{finalization_path_for_jsonl, manifest_path_for_jsonl};
    use core_types::{BookLevel, ProtocolVersion};
    use std::path::Path;

    fn test_market(slug: &str, start_ts_ms: u64, expiry_ts_ms: u64) -> MarketDescriptor {
        MarketDescriptor {
            condition_id: format!("cond_{slug}"),
            slug: slug.to_string(),
            question: "BTC 5m test".to_string(),
            version: ProtocolVersion::PolyV2,
            neg_risk: false,
            asset_id_up: format!("up_{slug}"),
            asset_id_dn: format!("dn_{slug}"),
            tick_size_micro: MicroUsdc(10_000),
            min_order_size_micro: SharesMicro(5_000_000),
            taker_delay_ms: 50,
            fee_schedule: FeeSchedule::btc_5m_default(),
            start_ts_ms,
            expiry_ts_ms,
            strike_price_usd: None,
        }
    }

    fn test_book(
        outcome: Outcome,
        best_bid_micro: u64,
        best_ask_micro: u64,
        depth_shares: u64,
        ts_ms: u64,
    ) -> FixedBook<10> {
        let bids = [
            BookLevel {
                price: MicroUsdc(best_bid_micro),
                size: SharesMicro(depth_shares * ONE_SHARE_MICRO),
            },
            BookLevel {
                price: MicroUsdc(best_bid_micro.saturating_sub(10_000)),
                size: SharesMicro((depth_shares + 50) * ONE_SHARE_MICRO),
            },
        ];
        let asks = [
            BookLevel {
                price: MicroUsdc(best_ask_micro),
                size: SharesMicro(depth_shares * ONE_SHARE_MICRO),
            },
            BookLevel {
                price: MicroUsdc(best_ask_micro.saturating_add(10_000)),
                size: SharesMicro((depth_shares + 50) * ONE_SHARE_MICRO),
            },
        ];
        FixedBook::<10>::try_from_slices(outcome, &bids, &asks, ts_ms * 1_000_000, ts_ms).unwrap()
    }

    fn temp_jsonl_path(tag: &str) -> PathBuf {
        let unique = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        std::env::temp_dir().join(format!("poly_as_live_sim_{tag}_{unique}.jsonl"))
    }

    struct TestActors {
        sim: LivePaperSimulator,
        supervisor: ActorSupervisor,
        actor_shutdown: Arc<AtomicBool>,
        pricing_tx: mpsc::Sender<(PricingJob, oneshot::Sender<PricingAck>)>,
        risk_tx: mpsc::Sender<(RiskJob, oneshot::Sender<RiskAck>)>,
        pricing_lat: LatencyTracker,
        risk_lat: LatencyTracker,
        total_lat: LatencyTracker,
        jsonl: JsonlWriter,
        jsonl_path: PathBuf,
    }

    fn setup_test_actors(
        tag: &str,
        desc: MarketDescriptor,
        v_max_usd: u64,
        base_size: u64,
        order_latency_ms: u64,
    ) -> TestActors {
        let clock = MonotonicClock::start();
        let (harness, priority_rx, routine_rx) = ActorPipelineHarness::new(64, 16);
        let v_max_micro = MicroUsdc(v_max_usd * 1_000_000);
        let risk_actor = build_risk_actor(
            harness.clone(),
            RiskConfig {
                v_max_micro,
                base_order_size_shares: base_size,
                min_order_size_shares: 5,
                ..Default::default()
            },
            0,
            None,
            desc.tick_size_micro,
            1_000,
            FaultInjection::None,
            FeedHealthMode::SyntheticFallback,
            true,
            None,
        )
        .unwrap();

        let cfg = EngineConfig::from_lookup(|_| Ok(None)).unwrap();
        let pipe_cfg = MathPipelineConfig::from_engine_config(&cfg).unwrap();
        let math_pipeline = MathPipeline::new(pipe_cfg, clock).unwrap();

        let broker_cfg = FifoBrokerConfig {
            order_latency_ms,
            cancel_latency_ms: order_latency_ms,
            ..Default::default()
        };
        let sim = LivePaperSimulator::new(
            desc,
            None,
            broker_cfg,
            v_max_micro,
            base_size,
            cfg.max_entry_prob,
            cfg.max_entry_price,
            cfg.tier1_hedge_trigger_price,
            cfg.cap_tier1_reducing_to_delta,
            None,
            LifecycleDisplayMode::Stream,
            false,
            harness.clone(),
            priority_rx,
            routine_rx,
        )
        .unwrap();

        let mut supervisor = ActorSupervisor::new(harness);
        let actor_shutdown = supervisor.shutdown_flag();
        let (pricing_tx, pricing_rx) = mpsc::channel(4);
        let (risk_tx, risk_rx) = mpsc::channel(4);

        let pricing_harness = sim.harness.clone();
        let pricing_shutdown = Arc::clone(&actor_shutdown);
        supervisor
            .spawn("pricing", None, move || {
                pricing_actor_loop(math_pipeline, pricing_harness, pricing_rx, pricing_shutdown);
            })
            .unwrap();

        let risk_shutdown = Arc::clone(&actor_shutdown);
        supervisor
            .spawn("risk", None, move || {
                risk_actor_loop(risk_actor, risk_rx, risk_shutdown);
            })
            .unwrap();

        let jsonl_path = temp_jsonl_path(tag);
        let jsonl = JsonlWriter::create(&jsonl_path).unwrap();

        TestActors {
            sim,
            supervisor,
            actor_shutdown,
            pricing_tx,
            risk_tx,
            pricing_lat: LatencyTracker::new().unwrap(),
            risk_lat: LatencyTracker::new().unwrap(),
            total_lat: LatencyTracker::new().unwrap(),
            jsonl,
            jsonl_path,
        }
    }

    impl TestActors {
        async fn step(&mut self, now_ms: u64) {
            let mut lat = LiveLatencies {
                pricing: &mut self.pricing_lat,
                risk: &mut self.risk_lat,
                total: &mut self.total_lat,
            };
            let actors = LiveActorChannels {
                pricing_tx: &self.pricing_tx,
                risk_tx: &self.risk_tx,
            };
            self.sim
                .step_tick(
                    now_ms,
                    now_ms * 1_000_000,
                    0,
                    &actors,
                    &mut lat,
                    &mut self.jsonl,
                )
                .await
                .unwrap();
        }

        fn shutdown_and_read_jsonl(mut self, final_ms: u64) -> String {
            self.actor_shutdown.store(true, Ordering::Release);
            drop(self.pricing_tx);
            drop(self.risk_tx);
            self.supervisor.join().unwrap();

            self.sim
                .finalize_stats(final_ms, final_ms * 1_000_000, &mut self.jsonl)
                .unwrap();
            let p = self.pricing_lat.summary();
            let r = self.risk_lat.summary();
            let t = self.total_lat.summary();
            record_lifecycle_summary_jsonl(
                &mut self.jsonl,
                final_ms,
                final_ms * 1_000_000,
                "live",
                &self.sim.desc.slug,
                self.sim.candidate_id.as_deref(),
                &self.sim.stats,
                &p,
                &r,
                &t,
            )
            .unwrap();
            self.jsonl.close().unwrap();

            let contents = std::fs::read_to_string(&self.jsonl_path).unwrap();
            let _ = std::fs::remove_file(&self.jsonl_path);
            contents
        }
    }

    #[tokio::test]
    async fn test_live_8station_fifo_fill_merge_and_registry_wiring() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "fill_merge",
            test_market("btc-5m-1", start_ms, expiry_ms),
            50,
            20,
            0,
        );

        let up_book = test_book(Outcome::Up, 490_000, 510_000, 50, start_ms);
        let dn_book = test_book(Outcome::Down, 490_000, 510_000, 50, start_ms);
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Up,
                    book: up_book,
                    rx_mono_ns: 1_000,
                    exch_ts_ms: start_ms,
                    epoch: 0,
                },
                start_ms,
                1_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Down,
                    book: dn_book,
                    rx_mono_ns: 1_000,
                    exch_ts_ms: start_ms,
                    epoch: 0,
                },
                start_ms,
                1_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        ctx.sim.on_binance_event(
            BinanceSpotEvent::AggTrade {
                price_e8: 9_500_000_000_000,
                qty_e8: 100_000_000,
                is_buyer_maker: false,
                exch_ts_ms: start_ms,
                rx_mono_ns: 1_000,
            },
            start_ms,
            1_000,
        );

        // Warm up 5 SG samples + 1 Risk evaluation tick to submit UP and DN passive bids.
        for i in 0..7_u64 {
            ctx.step(start_ms + i * 100).await;
        }

        assert!(ctx.sim.stats.orders_submitted >= 2);
        let reg = ctx.sim.harness.registry_slot.load();
        assert!(reg.open_bid_shares_up.0 > 0);
        assert!(reg.open_bid_shares_dn.0 > 0);
        assert!(reg.open_bid_notional_up.0 > 0);
        assert!(reg.open_bid_notional_dn.0 > 0);

        let up_order = ctx
            .sim
            .broker
            .active_order(Outcome::Up, OrderSide::Buy)
            .unwrap()
            .clone();
        let dn_order = ctx
            .sim
            .broker
            .active_order(Outcome::Down, OrderSide::Buy)
            .unwrap()
            .clone();

        // Trade through UP bid for 10 shares -> passive maker fill + rebate accrual + registry update.
        let t_fill_up = start_ms + 750;
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::LastTrade {
                    outcome: Outcome::Up,
                    side: OrderSide::Sell,
                    price: MicroUsdc(up_order.price.0 - 10_000),
                    size: SharesMicro(10 * ONE_SHARE_MICRO),
                    rx_mono_ns: t_fill_up * 1_000_000,
                    exch_ts_ms: t_fill_up,
                    epoch: 0,
                },
                t_fill_up,
                t_fill_up * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        assert_eq!(ctx.sim.ledger.filled_up, SharesMicro(10 * ONE_SHARE_MICRO));
        assert!(ctx.sim.ledger.estimated_rebate_micro > 0);
        assert_eq!(ctx.sim.stats.fills_count, 1);

        let reg_after_up = ctx.sim.harness.registry_slot.load();
        assert_eq!(reg_after_up.unhedged_up, SharesMicro(10 * ONE_SHARE_MICRO));
        assert!(reg_after_up.unhedged_cost_up_micro.0 > 0);

        // Step one tick with nonzero inventory_q > 0, verifying Pricing skewed bid_up downward.
        ctx.step(start_ms + 800).await;
        let skewed_proposal = ctx.sim.harness.pricing_slot.load();
        if let QuoteOutput::Active {
            bid_up: Some(b_up),
            bid_dn: Some(b_dn),
            ..
        } = skewed_proposal.quote
        {
            assert!(
                b_up <= b_dn,
                "positive UP inventory should skew UP bid <= DN bid ({b_up} vs {b_dn})"
            );
        }

        // Trade through DN bid for 10 shares -> triggers atomic VWAP pair merge!
        let t_fill_dn = start_ms + 850;
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::LastTrade {
                    outcome: Outcome::Down,
                    side: OrderSide::Sell,
                    price: MicroUsdc(dn_order.price.0 - 10_000),
                    size: SharesMicro(10 * ONE_SHARE_MICRO),
                    rx_mono_ns: t_fill_dn * 1_000_000,
                    exch_ts_ms: t_fill_dn,
                    epoch: 0,
                },
                t_fill_dn,
                t_fill_dn * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        assert_eq!(ctx.sim.ledger.filled_up, SharesMicro::ZERO);
        assert_eq!(ctx.sim.ledger.filled_dn, SharesMicro::ZERO);
        assert_eq!(
            ctx.sim.ledger.total_pairs_merged,
            SharesMicro(10 * ONE_SHARE_MICRO)
        );
        assert_eq!(ctx.sim.stats.merges_count, 1);
        assert!(ctx.sim.ledger.realized_pnl_micro > 0);

        let log_contents = ctx.shutdown_and_read_jsonl(start_ms + 900);
        assert!(log_contents.contains("\"event\":\"fill\""));
        assert!(log_contents.contains("\"event\":\"merge\""));
        assert!(log_contents.contains("\"event\":\"summary\""));
    }

    #[tokio::test]
    async fn test_live_8station_v_max_and_base_size_enforcement() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        // V_max = $10, base_size = 50 -> at ~$0.47, Q_max <= 21 shares (< 50).
        let mut ctx = setup_test_actors(
            "vmax_cap",
            test_market("btc-5m-vmax", start_ms, expiry_ms),
            10,
            50,
            0,
        );

        let up_book = test_book(Outcome::Up, 490_000, 510_000, 100, start_ms);
        let dn_book = test_book(Outcome::Down, 490_000, 510_000, 100, start_ms);
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Up,
                    book: up_book,
                    rx_mono_ns: 1_000,
                    exch_ts_ms: start_ms,
                    epoch: 0,
                },
                start_ms,
                1_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Down,
                    book: dn_book,
                    rx_mono_ns: 1_000,
                    exch_ts_ms: start_ms,
                    epoch: 0,
                },
                start_ms,
                1_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        ctx.sim.on_binance_event(
            BinanceSpotEvent::AggTrade {
                price_e8: 9_500_000_000_000,
                qty_e8: 100_000_000,
                is_buyer_maker: false,
                exch_ts_ms: start_ms,
                rx_mono_ns: 1_000,
            },
            start_ms,
            1_000,
        );

        for i in 0..8_u64 {
            ctx.step(start_ms + i * 100).await;
        }

        let up_order = ctx
            .sim
            .broker
            .active_order(Outcome::Up, OrderSide::Buy)
            .unwrap()
            .clone();
        let up_notional = (up_order.original_size.0 as u128 * up_order.price.0 as u128) / 1_000_000;
        assert!(up_order.original_size.0 < 50 * ONE_SHARE_MICRO);
        assert!(up_notional <= 10_000_000, "order must obey V_max=$10 cap");
        assert!(
            ctx.sim.stats.orders_held > 0,
            "steady resting order must be held without self-churning"
        );
        assert_eq!(ctx.sim.stats.flattens_executed, 0);

        // Fill 20 shares UP @ $0.47 => $9.40 cost => u = 0.94 > 0.90 => Tier4HardStop Flatten!
        let fill_t = start_ms + 850;
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::LastTrade {
                    outcome: Outcome::Up,
                    side: OrderSide::Sell,
                    price: MicroUsdc(up_order.price.0 - 10_000),
                    size: SharesMicro(20 * ONE_SHARE_MICRO),
                    rx_mono_ns: fill_t * 1_000_000,
                    exch_ts_ms: fill_t,
                    epoch: 0,
                },
                fill_t,
                fill_t * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        ctx.step(start_ms + 900).await;
        assert!(
            ctx.sim.stats.flattens_executed >= 1,
            "exceeding 0.90 * V_max must trigger Tier4 flatten"
        );
        assert_eq!(ctx.sim.ledger.net_inventory(), SignedSharesMicro::ZERO);
        assert!(ctx.sim.ledger.fees_paid_micro > 0);

        let log_contents = ctx.shutdown_and_read_jsonl(start_ms + 1_000);
        assert!(log_contents.contains("\"event\":\"flatten\""));
    }

    #[tokio::test]
    async fn test_live_8station_t30s_flatten_and_300s_epoch_rollover_settlement() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "rollover",
            test_market("btc-5m-epoch1", start_ms, expiry_ms),
            50,
            20,
            0,
        );

        let up_book = test_book(Outcome::Up, 490_000, 510_000, 100, start_ms);
        let dn_book = test_book(Outcome::Down, 490_000, 510_000, 100, start_ms);
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Up,
                    book: up_book,
                    rx_mono_ns: 1_000,
                    exch_ts_ms: start_ms,
                    epoch: 0,
                },
                start_ms,
                1_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Down,
                    book: dn_book,
                    rx_mono_ns: 1_000,
                    exch_ts_ms: start_ms,
                    epoch: 0,
                },
                start_ms,
                1_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        ctx.sim.on_binance_event(
            BinanceSpotEvent::AggTrade {
                price_e8: 9_500_000_000_000,
                qty_e8: 100_000_000,
                is_buyer_maker: false,
                exch_ts_ms: start_ms,
                rx_mono_ns: 1_000,
            },
            start_ms,
            1_000,
        );

        // Warm up & place bids during ActiveQuoting.
        for i in 0..7_u64 {
            ctx.step(start_ms + i * 100).await;
        }
        let up_order = ctx
            .sim
            .broker
            .active_order(Outcome::Up, OrderSide::Buy)
            .unwrap()
            .clone();

        // Fill 15 shares UP @ resting bid, leaving net_delta = +15.
        let t_fill = start_ms + 750;
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::LastTrade {
                    outcome: Outcome::Up,
                    side: OrderSide::Sell,
                    price: MicroUsdc(up_order.price.0 - 10_000),
                    size: SharesMicro(15 * ONE_SHARE_MICRO),
                    rx_mono_ns: t_fill * 1_000_000,
                    exch_ts_ms: t_fill,
                    epoch: 0,
                },
                t_fill,
                t_fill * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        assert_eq!(ctx.sim.ledger.filled_up, SharesMicro(15 * ONE_SHARE_MICRO));

        // Advance to T-25s (MandatoryFlatten window: 15 < tau <= 30) -> triggers FlattenFak.
        let t_flatten = expiry_ms - 25_000;
        ctx.step(t_flatten).await;
        assert_eq!(ctx.sim.current_phase, Some(EpochPhase::MandatoryFlatten));
        assert!(ctx.sim.stats.flattens_executed >= 1);
        assert_eq!(ctx.sim.ledger.net_inventory(), SignedSharesMicro::ZERO);

        // Record a 3-share residual dust fill (< min_order_size = 5) so epoch expiry exercises
        // terminal settlement_pnl_micro as well.
        let dust_fill = SimFill {
            sim_id: 999,
            outcome: Outcome::Up,
            side: OrderSide::Buy,
            price: MicroUsdc(450_000),
            filled_shares: SharesMicro(3 * ONE_SHARE_MICRO),
            fill_ts_ms: t_flatten + 100,
            is_maker: true,
        };
        ctx.sim
            .process_fill(
                &dust_fill,
                t_flatten + 100,
                (t_flatten + 100) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        assert_eq!(ctx.sim.ledger.filled_up, SharesMicro(3 * ONE_SHARE_MICRO));

        // BTC spot above strike => Outcome::Up wins at settlement (+$3.00 - $1.35 = +$1.65 delta).
        ctx.sim.on_binance_event(
            BinanceSpotEvent::AggTrade {
                price_e8: 9_550_000_000_000,
                qty_e8: 100_000_000,
                is_buyer_maker: false,
                exch_ts_ms: expiry_ms,
                rx_mono_ns: expiry_ms * 1_000_000,
            },
            expiry_ms,
            expiry_ms * 1_000_000,
        );

        let next_market = test_market("btc-5m-epoch2", expiry_ms, expiry_ms + 300_000);
        ctx.sim
            .rollover_to_market(
                next_market,
                expiry_ms,
                expiry_ms * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        assert_eq!(ctx.sim.stats.epochs_completed, 1);
        assert_eq!(ctx.sim.stats.epoch_rollovers, 1);
        assert_eq!(ctx.sim.stats.settlement_pnl_micro, 1_650_000);
        assert_eq!(ctx.sim.ledger.filled_up, SharesMicro::ZERO);
        assert_eq!(ctx.sim.ledger.filled_dn, SharesMicro::ZERO);
        assert_eq!(ctx.sim.desc.slug, "btc-5m-epoch2");

        // Feed Epoch 2 snapshots and verify RiskActor transitions back to ActiveQuoting cleanly.
        let up_book_2 = test_book(Outcome::Up, 490_000, 510_000, 100, expiry_ms + 100);
        let dn_book_2 = test_book(Outcome::Down, 490_000, 510_000, 100, expiry_ms + 100);
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Up,
                    book: up_book_2,
                    rx_mono_ns: (expiry_ms + 100) * 1_000_000,
                    exch_ts_ms: expiry_ms + 100,
                    epoch: 0,
                },
                expiry_ms + 100,
                (expiry_ms + 100) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Down,
                    book: dn_book_2,
                    rx_mono_ns: (expiry_ms + 100) * 1_000_000,
                    exch_ts_ms: expiry_ms + 100,
                    epoch: 0,
                },
                expiry_ms + 100,
                (expiry_ms + 100) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        for i in 1..=6_u64 {
            ctx.step(expiry_ms + i * 100).await;
        }
        assert_eq!(ctx.sim.current_phase, Some(EpochPhase::ActiveQuoting));

        let log_contents = ctx.shutdown_and_read_jsonl(expiry_ms + 700);
        assert!(log_contents.contains("\"event\":\"flatten\""));
        assert!(log_contents.contains("\"event\":\"epoch_rollover\""));
        assert!(log_contents.contains("\"event\":\"summary\""));
    }

    #[tokio::test]
    async fn test_live_8station_wire_latency_price_change_and_tick_sync() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "latency_tick",
            test_market("btc-5m-latency", start_ms, expiry_ms),
            50,
            20,
            40,
        );

        let up_book = test_book(Outcome::Up, 490_000, 510_000, 50, start_ms);
        let dn_book = test_book(Outcome::Down, 490_000, 510_000, 50, start_ms);
        for (outcome, book) in [(Outcome::Up, up_book), (Outcome::Down, dn_book)] {
            ctx.sim
                .on_poly_event(
                    PolyMarketEvent::BookSnapshot {
                        outcome,
                        book,
                        rx_mono_ns: 1_000,
                        exch_ts_ms: start_ms,
                        epoch: 0,
                    },
                    start_ms,
                    1_000,
                    &mut ctx.jsonl,
                )
                .unwrap();
        }
        ctx.sim.on_binance_event(
            BinanceSpotEvent::BookTicker {
                bid_e8: 9_500_000_000_000,
                ask_e8: 9_500_100_000_000,
                bid_qty_e8: 100_000_000,
                ask_qty_e8: 100_000_000,
                update_id: 1,
                rx_mono_ns: 1_000,
            },
            start_ms,
            1_000,
        );

        // Warm up 5 SG samples (ticks 0..4) -> tick 4 at start_ms+400 submits order (active at +440).
        for i in 0..5_u64 {
            ctx.step(start_ms + i * 100).await;
        }
        let up_order = ctx
            .sim
            .broker
            .active_order(Outcome::Up, OrderSide::Buy)
            .unwrap()
            .clone();
        assert!(matches!(
            up_order.status,
            SimOrderStatus::PendingPlace { .. }
        ));

        // Trade at +20ms (while order is PendingPlace) must NOT fill.
        let t_early = up_order.created_at_ms + 20;
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::LastTrade {
                    outcome: Outcome::Up,
                    side: OrderSide::Sell,
                    price: MicroUsdc(up_order.price.0 - 10_000),
                    size: SharesMicro(10 * ONE_SHARE_MICRO),
                    rx_mono_ns: t_early * 1_000_000,
                    exch_ts_ms: t_early,
                    epoch: 0,
                },
                t_early,
                t_early * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        assert_eq!(ctx.sim.ledger.filled_up, SharesMicro::ZERO);

        // PriceChange delta updates book & routes to broker; then trade at +50ms fills cleanly.
        let t_live = up_order.created_at_ms + 50;
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::PriceChange {
                    outcome: Outcome::Up,
                    side: OrderSide::Buy,
                    price: MicroUsdc(480_000),
                    size: SharesMicro(40 * ONE_SHARE_MICRO),
                    best_bid: Some(MicroUsdc(490_000)),
                    best_ask: Some(MicroUsdc(510_000)),
                    rx_mono_ns: t_live * 1_000_000,
                    exch_ts_ms: t_live,
                    epoch: 0,
                },
                t_live,
                t_live * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::LastTrade {
                    outcome: Outcome::Up,
                    side: OrderSide::Sell,
                    price: MicroUsdc(up_order.price.0 - 10_000),
                    size: SharesMicro(10 * ONE_SHARE_MICRO),
                    rx_mono_ns: t_live * 1_000_000,
                    exch_ts_ms: t_live,
                    epoch: 0,
                },
                t_live,
                t_live * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        assert_eq!(ctx.sim.ledger.filled_up, SharesMicro(10 * ONE_SHARE_MICRO));

        // TickSizeChange updates descriptor, recomputes Pricing, and keeps Risk synced without tripping.
        let t_tick = up_order.created_at_ms + 100;
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::TickSizeChange {
                    outcome: Outcome::Up,
                    new_tick_micro: MicroUsdc(1_000),
                    rx_mono_ns: t_tick * 1_000_000,
                    exch_ts_ms: t_tick,
                    epoch: 0,
                },
                t_tick,
                t_tick * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        assert_eq!(ctx.sim.desc.tick_size_micro, MicroUsdc(1_000));
        ctx.step(t_tick).await;
        assert_eq!(ctx.sim.stats.breaker_trips, 0);

        let _ = ctx.shutdown_and_read_jsonl(t_tick + 100);
    }

    #[tokio::test]
    async fn test_live_8station_orders_canceled_reconciles_between_summary_and_jsonl() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "reconcile_cancels",
            test_market("btc-5m-reconcile", start_ms, expiry_ms),
            50,
            20,
            0,
        );

        let up_book = test_book(Outcome::Up, 490_000, 510_000, 100, start_ms);
        let dn_book = test_book(Outcome::Down, 490_000, 510_000, 100, start_ms);
        for (outcome, book) in [(Outcome::Up, up_book), (Outcome::Down, dn_book)] {
            ctx.sim
                .on_poly_event(
                    PolyMarketEvent::BookSnapshot {
                        outcome,
                        book,
                        rx_mono_ns: 1_000,
                        exch_ts_ms: start_ms,
                        epoch: 0,
                    },
                    start_ms,
                    1_000,
                    &mut ctx.jsonl,
                )
                .unwrap();
        }
        ctx.sim.on_binance_event(
            BinanceSpotEvent::AggTrade {
                price_e8: 9_500_000_000_000,
                qty_e8: 100_000_000,
                is_buyer_maker: false,
                exch_ts_ms: start_ms,
                rx_mono_ns: 1_000,
            },
            start_ms,
            1_000,
        );

        // Warm up SG filter and place UP + DN passive orders.
        for i in 0..7_u64 {
            ctx.step(start_ms + i * 100).await;
        }
        assert!(
            ctx.sim
                .broker
                .active_order(Outcome::Up, OrderSide::Buy)
                .is_some()
        );
        assert!(
            ctx.sim
                .broker
                .active_order(Outcome::Down, OrderSide::Buy)
                .is_some()
        );

        // Trigger a Binance spot jump so DefensiveCancel emits individual OrderAction::Cancel events.
        let t_jump = start_ms + 750;
        ctx.sim.on_binance_event(
            BinanceSpotEvent::AggTrade {
                price_e8: 9_550_000_000_000,
                qty_e8: 100_000_000,
                is_buyer_maker: false,
                exch_ts_ms: t_jump,
                rx_mono_ns: t_jump * 1_000_000,
            },
            t_jump,
            t_jump * 1_000_000,
        );
        ctx.step(start_ms + 800).await;
        // Directional defensive cancel cancels only the endangered leg (DN).
        assert_eq!(ctx.sim.stats.orders_canceled, 1);

        // Step forward past the 1,000ms lead-lag cooldown so resting UP + DN quotes re-place cleanly.
        // Step forward past the lead-lag window + cooldown so resting UP + DN quotes re-place cleanly.
        for i in 9..32_u64 {
            ctx.step(start_ms + i * 100).await;
        }
        let dn_order = ctx
            .sim
            .broker
            .active_order(Outcome::Down, OrderSide::Buy)
            .unwrap()
            .clone();

        // Fill 19 shares on DN so Q = (0, 19) (net = -19), while UP and DN orders remain open.
        let t_fill_dn = start_ms + 3_250;
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::LastTrade {
                    outcome: Outcome::Down,
                    side: OrderSide::Sell,
                    price: MicroUsdc(dn_order.price.0 - 10_000),
                    size: SharesMicro(19 * ONE_SHARE_MICRO),
                    rx_mono_ns: t_fill_dn * 1_000_000,
                    exch_ts_ms: t_fill_dn,
                    epoch: 0,
                },
                t_fill_dn,
                t_fill_dn * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        assert_eq!(ctx.sim.ledger.filled_dn, SharesMicro(19 * ONE_SHARE_MICRO));

        // Jump to T-25s (MandatoryFlatten): cancels remaining resting orders + flattens 19 shares.
        let t_flatten = expiry_ms - 25_000;
        ctx.step(t_flatten).await;
        assert_eq!(ctx.sim.current_phase, Some(EpochPhase::MandatoryFlatten));
        assert_eq!(ctx.sim.stats.flattens_executed, 1);
        assert_eq!(ctx.sim.ledger.net_inventory(), SignedSharesMicro::ZERO);

        // Next tick at T-24s emits Hold with explicit MandatoryFlatten telemetry.
        ctx.step(expiry_ms - 24_000).await;

        let log_contents = ctx.shutdown_and_read_jsonl(expiry_ms - 23_900);

        let mut jsonl_cancel_count = 0usize;
        let mut jsonl_submit_count = 0usize;
        let mut jsonl_replace_count = 0usize;
        let mut jsonl_flatten_count = 0usize;
        let mut jsonl_cancel_all_events = 0usize;
        let mut saw_mandatory_flatten_telemetry = false;
        let mut summary_payload: Option<serde_json::Value> = None;

        for line in log_contents.lines() {
            let entry: serde_json::Value = serde_json::from_str(line).unwrap();
            let ev = entry["event"].as_str().unwrap();
            let payload = &entry["payload"];
            match ev {
                "order_action" => {
                    if payload.get("phase").and_then(|v| v.as_str()) == Some("MandatoryFlatten")
                        && payload.get("flatten_in_flight").is_some()
                        && payload.get("best_ask_up_micro").is_some()
                    {
                        saw_mandatory_flatten_telemetry = true;
                    }
                    if let Some(obj) = payload["action"].as_object() {
                        if obj.contains_key("Cancel") {
                            jsonl_cancel_count += 1;
                        } else if obj.contains_key("SubmitNew") {
                            jsonl_submit_count += 1;
                        } else if obj.contains_key("CancelAndReplace") {
                            jsonl_replace_count += 1;
                        }
                    }
                }
                "flatten" => jsonl_flatten_count += 1,
                "cancel_all" => jsonl_cancel_all_events += 1,
                "summary" => summary_payload = Some(payload.clone()),
                _ => {}
            }
        }

        let summary = summary_payload.expect("summary event must be recorded");
        assert_eq!(
            summary["orders_canceled"].as_u64().unwrap() as usize,
            jsonl_cancel_count
        );
        assert_eq!(
            summary["orders_submitted"].as_u64().unwrap() as usize,
            jsonl_submit_count
        );
        assert_eq!(
            summary["orders_replaced"].as_u64().unwrap() as usize,
            jsonl_replace_count
        );
        assert_eq!(
            summary["flattens_executed"].as_u64().unwrap() as usize,
            jsonl_flatten_count
        );
        // 1 directional DefensiveCancel on DN + remaining resting orders canceled at MandatoryFlatten.
        assert!(jsonl_cancel_count >= 3);
        assert!(jsonl_cancel_all_events >= 1);
        assert!(saw_mandatory_flatten_telemetry);
    }

    #[test]
    fn sim_epoch_rejects_math_override_flags_explicitly() {
        let err = run(LifecycleArgs {
            source: LifecycleSourceMode::SimEpoch,
            display: LifecycleDisplayMode::Stream,
            verbose_latency: false,
            input: None,
            duration: "10s".to_string(),
            allow_mid_window: false,
            fast_forward: true,
            fault: CliFaultMode::None,
            v_max: 50,
            base_size: 20,
            latency_ms: 40,
            queue_decay: paper_sim::QueueDecayPolicy::Conservative,
            math: crate::MathOverrides {
                gamma: Some(0.02),
                ..Default::default()
            },
            kelly: crate::KellyCliArgs::default(),
            pinning: CorePinning::default(),
            exp_entry_toxic_spread_micro: None,
            exp_entry_toxic_usd_flow_micro: None,
            exp_entry_toxic_flow_window_ms: 5_000,
            exp_entry_toxic_mode: ExpEntryToxicMode::Admit,
            exp_entry_toxic_flat_tol_micro: 0,
            exp_leg1_max_notional_micro: None,
            exp_leg2_profit_cross_min_edge_micro: None,
            exp_leg2_profit_cross_mode: risk_lifecycle::ProfitableCrossMode::OnCrossesBook,
            exp_leg2_profit_cross_max_tau_secs: None,
            candidate_id: None,
            jsonl: temp_jsonl_path("sim_epoch_rejects_math"),
        })
        .unwrap_err();
        assert!(
            err.to_string().contains("sim-epoch"),
            "expected sim-epoch error message, got: {err}"
        );
    }

    #[test]
    fn sim_epoch_rejects_custom_latency_explicitly() {
        let err = run(LifecycleArgs {
            source: LifecycleSourceMode::SimEpoch,
            display: LifecycleDisplayMode::Stream,
            verbose_latency: false,
            input: None,
            duration: "10s".to_string(),
            allow_mid_window: false,
            fast_forward: true,
            fault: CliFaultMode::None,
            v_max: 50,
            base_size: 20,
            latency_ms: 250,
            queue_decay: paper_sim::QueueDecayPolicy::Conservative,
            math: crate::MathOverrides::default(),
            kelly: crate::KellyCliArgs::default(),
            pinning: CorePinning::default(),
            exp_entry_toxic_spread_micro: None,
            exp_entry_toxic_usd_flow_micro: None,
            exp_entry_toxic_flow_window_ms: 5_000,
            exp_entry_toxic_mode: ExpEntryToxicMode::Admit,
            exp_entry_toxic_flat_tol_micro: 0,
            exp_leg1_max_notional_micro: None,
            exp_leg2_profit_cross_min_edge_micro: None,
            exp_leg2_profit_cross_mode: risk_lifecycle::ProfitableCrossMode::OnCrossesBook,
            exp_leg2_profit_cross_max_tau_secs: None,
            candidate_id: None,
            jsonl: temp_jsonl_path("sim_epoch_rejects_latency"),
        })
        .unwrap_err();
        assert!(
            err.to_string().contains("--latency-ms"),
            "expected a --latency-ms error message, got: {err}"
        );
    }

    fn write_replay_fixture(path: &Path, include_second_epoch: bool) {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let desc1 = test_market("btc-5m-replay-e1", start_ms, expiry_ms);
        let up_snap = test_book(Outcome::Up, 490_000, 510_000, 5, start_ms + 10);
        let dn_snap = test_book(Outcome::Down, 490_000, 510_000, 5, start_ms + 15);
        let base_mono = 1_000_000_000_u64;

        let mut writer = JsonlWriter::create(path).unwrap();
        writer
            .write_event(start_ms, base_mono, "market_discovered", &desc1)
            .unwrap();
        writer
            .write_event(
                start_ms + 5,
                base_mono + 5_000_000,
                "binance_tick",
                &BinanceSpotEvent::BookTicker {
                    bid_e8: 9_000_000_000_000,
                    ask_e8: 9_000_100_000_000,
                    bid_qty_e8: 100_000_000,
                    ask_qty_e8: 100_000_000,
                    update_id: 1,
                    rx_mono_ns: base_mono + 5_000_000,
                },
            )
            .unwrap();
        writer
            .write_event(
                start_ms + 10,
                base_mono + 10_000_000,
                "poly_book",
                &PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Up,
                    book: up_snap,
                    rx_mono_ns: base_mono + 10_000_000,
                    exch_ts_ms: start_ms + 10,
                    epoch: 0,
                },
            )
            .unwrap();
        writer
            .write_event(
                start_ms + 15,
                base_mono + 15_000_000,
                "poly_book",
                &PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Down,
                    book: dn_snap,
                    rx_mono_ns: base_mono + 15_000_000,
                    exch_ts_ms: start_ms + 15,
                    epoch: 0,
                },
            )
            .unwrap();
        // Advance past 5-point SG warmup (500ms) + 40ms order latency so bids go Live.
        writer
            .write_event(
                start_ms + 620,
                base_mono + 620_000_000,
                "binance_tick",
                &BinanceSpotEvent::BookTicker {
                    bid_e8: 9_000_000_000_000,
                    ask_e8: 9_000_100_000_000,
                    bid_qty_e8: 100_000_000,
                    ask_qty_e8: 100_000_000,
                    update_id: 2,
                    rx_mono_ns: base_mono + 620_000_000,
                },
            )
            .unwrap();
        // Hit both resting UP and DN bids to trigger deterministic fills + merge.
        writer
            .write_event(
                start_ms + 750,
                base_mono + 750_000_000,
                "poly_trade",
                &PolyMarketEvent::LastTrade {
                    outcome: Outcome::Up,
                    side: OrderSide::Sell,
                    price: MicroUsdc(400_000),
                    size: SharesMicro(15 * ONE_SHARE_MICRO),
                    rx_mono_ns: base_mono + 750_000_000,
                    exch_ts_ms: start_ms + 750,
                    epoch: 0,
                },
            )
            .unwrap();
        writer
            .write_event(
                start_ms + 850,
                base_mono + 850_000_000,
                "poly_trade",
                &PolyMarketEvent::LastTrade {
                    outcome: Outcome::Down,
                    side: OrderSide::Sell,
                    price: MicroUsdc(400_000),
                    size: SharesMicro(15 * ONE_SHARE_MICRO),
                    rx_mono_ns: base_mono + 850_000_000,
                    exch_ts_ms: start_ms + 850,
                    epoch: 0,
                },
            )
            .unwrap();
        writer
            .write_event(
                start_ms + 1_050,
                base_mono + 1_050_000_000,
                "binance_tick",
                &BinanceSpotEvent::AggTrade {
                    price_e8: 9_000_050_000_000,
                    qty_e8: 50_000_000,
                    is_buyer_maker: false,
                    exch_ts_ms: start_ms + 1_050,
                    rx_mono_ns: base_mono + 1_050_000_000,
                },
            )
            .unwrap();

        if include_second_epoch {
            let e2_start = expiry_ms;
            let e2_expiry = e2_start + 300_000;
            let desc2 = test_market("btc-5m-replay-e2", e2_start, e2_expiry);
            let e2_mono = base_mono + 300_100 * 1_000_000;
            writer
                .write_event(e2_start + 100, e2_mono, "market_discovered", &desc2)
                .unwrap();
            writer
                .write_event(
                    e2_start + 110,
                    e2_mono + 10_000_000,
                    "poly_book",
                    &PolyMarketEvent::BookSnapshot {
                        outcome: Outcome::Up,
                        book: test_book(Outcome::Up, 490_000, 500_000, 5, e2_start + 110),
                        rx_mono_ns: e2_mono + 10_000_000,
                        exch_ts_ms: e2_start + 110,
                        epoch: 1,
                    },
                )
                .unwrap();
            writer
                .write_event(
                    e2_start + 115,
                    e2_mono + 15_000_000,
                    "poly_book",
                    &PolyMarketEvent::BookSnapshot {
                        outcome: Outcome::Down,
                        book: test_book(Outcome::Down, 500_000, 510_000, 5, e2_start + 115),
                        rx_mono_ns: e2_mono + 15_000_000,
                        exch_ts_ms: e2_start + 115,
                        epoch: 1,
                    },
                )
                .unwrap();
            writer
                .write_event(
                    e2_start + 350,
                    e2_mono + 250_000_000,
                    "binance_tick",
                    &BinanceSpotEvent::AggTrade {
                        price_e8: 9_001_000_000_000,
                        qty_e8: 50_000_000,
                        is_buyer_maker: false,
                        exch_ts_ms: e2_start + 350,
                        rx_mono_ns: e2_mono + 250_000_000,
                    },
                )
                .unwrap();
        }
        writer.close().unwrap();
    }

    fn read_summary_payload(jsonl_path: &Path) -> serde_json::Value {
        let contents = std::fs::read_to_string(jsonl_path).unwrap();
        contents
            .lines()
            .filter_map(|l| serde_json::from_str::<serde_json::Value>(l).ok())
            .find(|v| v["event"].as_str() == Some("summary"))
            .expect("summary event must be recorded")["payload"]
            .clone()
    }

    #[test]
    fn replay_cli_validation_and_math_overrides() {
        let fixture = temp_jsonl_path("replay_val_in");
        let out = temp_jsonl_path("replay_val_out");
        write_replay_fixture(&fixture, false);

        // `--input` rejected with `--source live`.
        let err_live = run(LifecycleArgs {
            source: LifecycleSourceMode::Live,
            display: LifecycleDisplayMode::Stream,
            verbose_latency: false,
            input: Some(fixture.clone()),
            duration: "10s".to_string(),
            allow_mid_window: false,
            fast_forward: false,
            fault: CliFaultMode::None,
            v_max: 50,
            base_size: 20,
            latency_ms: 40,
            queue_decay: paper_sim::QueueDecayPolicy::Conservative,
            math: crate::MathOverrides::default(),
            kelly: crate::KellyCliArgs::default(),
            pinning: CorePinning::default(),
            exp_entry_toxic_spread_micro: None,
            exp_entry_toxic_usd_flow_micro: None,
            exp_entry_toxic_flow_window_ms: 5_000,
            exp_entry_toxic_mode: ExpEntryToxicMode::Admit,
            exp_entry_toxic_flat_tol_micro: 0,
            exp_leg1_max_notional_micro: None,
            exp_leg2_profit_cross_min_edge_micro: None,
            exp_leg2_profit_cross_mode: risk_lifecycle::ProfitableCrossMode::OnCrossesBook,
            exp_leg2_profit_cross_max_tau_secs: None,
            candidate_id: None,
            jsonl: out.clone(),
        })
        .unwrap_err();
        assert!(err_live.to_string().contains("--input"), "err={err_live}");

        // `--input == --jsonl` rejected with `--source replay`.
        let err_overwrite = run(LifecycleArgs {
            source: LifecycleSourceMode::Replay,
            display: LifecycleDisplayMode::Stream,
            verbose_latency: false,
            input: Some(fixture.clone()),
            duration: "10s".to_string(),
            allow_mid_window: false,
            fast_forward: false,
            fault: CliFaultMode::None,
            v_max: 50,
            base_size: 20,
            latency_ms: 40,
            queue_decay: paper_sim::QueueDecayPolicy::Conservative,
            math: crate::MathOverrides::default(),
            kelly: crate::KellyCliArgs::default(),
            pinning: CorePinning::default(),
            exp_entry_toxic_spread_micro: None,
            exp_entry_toxic_usd_flow_micro: None,
            exp_entry_toxic_flow_window_ms: 5_000,
            exp_entry_toxic_mode: ExpEntryToxicMode::Admit,
            exp_entry_toxic_flat_tol_micro: 0,
            exp_leg1_max_notional_micro: None,
            exp_leg2_profit_cross_min_edge_micro: None,
            exp_leg2_profit_cross_mode: risk_lifecycle::ProfitableCrossMode::OnCrossesBook,
            exp_leg2_profit_cross_max_tau_secs: None,
            candidate_id: None,
            jsonl: fixture.clone(),
        })
        .unwrap_err();
        assert!(
            err_overwrite.to_string().contains("overwrite"),
            "err={err_overwrite}"
        );

        // Math overrides + queue-decay accepted with `--source replay`.
        let ok_res = run(LifecycleArgs {
            source: LifecycleSourceMode::Replay,
            display: LifecycleDisplayMode::Stream,
            verbose_latency: false,
            input: Some(fixture.clone()),
            duration: "10s".to_string(),
            allow_mid_window: false,
            fast_forward: false,
            fault: CliFaultMode::None,
            v_max: 50,
            base_size: 20,
            latency_ms: 40,
            queue_decay: paper_sim::QueueDecayPolicy::Optimistic,
            math: crate::MathOverrides {
                gamma: Some(0.02),
                include_variance_spread: Some(false),
                min_spread_ticks: Some(1),
                max_combined_bid_micro: Some(990_000),
                fee_spread_floor: Some(false),
                entry_open_delay_secs: Some(0),
                ..Default::default()
            },
            kelly: crate::KellyCliArgs::default(),
            pinning: CorePinning::default(),
            exp_entry_toxic_spread_micro: None,
            exp_entry_toxic_usd_flow_micro: None,
            exp_entry_toxic_flow_window_ms: 5_000,
            exp_entry_toxic_mode: ExpEntryToxicMode::Admit,
            exp_entry_toxic_flat_tol_micro: 0,
            exp_leg1_max_notional_micro: None,
            exp_leg2_profit_cross_min_edge_micro: None,
            exp_leg2_profit_cross_mode: risk_lifecycle::ProfitableCrossMode::OnCrossesBook,
            exp_leg2_profit_cross_max_tau_secs: None,
            candidate_id: None,
            jsonl: out.clone(),
        });
        assert!(ok_res.is_ok(), "replay failed: {ok_res:?}");

        let _ = std::fs::remove_file(&fixture);
        let _ = std::fs::remove_file(&out);
        let _ = std::fs::remove_file(manifest_path_for_jsonl(&out));
        let _ = std::fs::remove_file(finalization_path_for_jsonl(&out));
    }

    #[test]
    fn replay_is_deterministic_across_runs() {
        let fixture = temp_jsonl_path("replay_det_in");
        let out_a = temp_jsonl_path("replay_det_a");
        let out_b = temp_jsonl_path("replay_det_b");
        write_replay_fixture(&fixture, false);

        let make_args = |jsonl: PathBuf| LifecycleArgs {
            source: LifecycleSourceMode::Replay,
            display: LifecycleDisplayMode::Stream,
            verbose_latency: false,
            input: Some(fixture.clone()),
            duration: "10s".to_string(),
            allow_mid_window: false,
            fast_forward: false,
            fault: CliFaultMode::None,
            v_max: 50,
            base_size: 20,
            latency_ms: 40,
            queue_decay: paper_sim::QueueDecayPolicy::Optimistic,
            math: crate::MathOverrides {
                gamma: Some(0.02),
                include_variance_spread: Some(false),
                min_spread_ticks: Some(1),
                max_combined_bid_micro: Some(990_000),
                fee_spread_floor: Some(false),
                entry_open_delay_secs: Some(0),
                ..Default::default()
            },
            kelly: crate::KellyCliArgs::default(),
            pinning: CorePinning::default(),
            exp_entry_toxic_spread_micro: None,
            exp_entry_toxic_usd_flow_micro: None,
            exp_entry_toxic_flow_window_ms: 5_000,
            exp_entry_toxic_mode: ExpEntryToxicMode::Admit,
            exp_entry_toxic_flat_tol_micro: 0,
            exp_leg1_max_notional_micro: None,
            exp_leg2_profit_cross_min_edge_micro: None,
            exp_leg2_profit_cross_mode: risk_lifecycle::ProfitableCrossMode::OnCrossesBook,
            exp_leg2_profit_cross_max_tau_secs: None,
            candidate_id: None,
            jsonl,
        };

        run(make_args(out_a.clone())).unwrap();
        run(make_args(out_b.clone())).unwrap();

        let sum_a = read_summary_payload(&out_a);
        let sum_b = read_summary_payload(&out_b);
        for key in [
            "ticks_evaluated",
            "orders_submitted",
            "orders_replaced",
            "orders_canceled",
            "orders_held",
            "fills_count",
            "merges_count",
            "total_shares_bought_micro",
            "volume_in_micro",
            "total_merge_gain_micro",
            "positive_merge_gain_micro",
            "negative_merge_loss_micro",
            "realized_pnl_micro",
            "unrealized_pnl_micro",
        ] {
            assert_eq!(sum_a[key], sum_b[key], "mismatch on {key}");
        }
        assert!(sum_a["fills_count"].as_u64().unwrap() >= 1);
        assert!(sum_a["volume_in_micro"].as_u64().unwrap() > 0);
        assert!(sum_a["total_shares_bought_micro"].as_u64().unwrap() > 0);

        let _ = std::fs::remove_file(&fixture);
        let _ = std::fs::remove_file(&out_a);
        let _ = std::fs::remove_file(manifest_path_for_jsonl(&out_a));
        let _ = std::fs::remove_file(finalization_path_for_jsonl(&out_a));
        let _ = std::fs::remove_file(&out_b);
        let _ = std::fs::remove_file(manifest_path_for_jsonl(&out_b));
        let _ = std::fs::remove_file(finalization_path_for_jsonl(&out_b));
    }

    #[test]
    fn replay_handles_multi_epoch_rollover_cleanly() {
        let fixture = temp_jsonl_path("replay_multi_in");
        let out = temp_jsonl_path("replay_multi_out");
        write_replay_fixture(&fixture, true);

        run(LifecycleArgs {
            source: LifecycleSourceMode::Replay,
            display: LifecycleDisplayMode::Stream,
            verbose_latency: false,
            input: Some(fixture.clone()),
            duration: "10s".to_string(),
            allow_mid_window: false,
            fast_forward: false,
            fault: CliFaultMode::None,
            v_max: 50,
            base_size: 20,
            latency_ms: 40,
            queue_decay: paper_sim::QueueDecayPolicy::Conservative,
            math: crate::MathOverrides::default(),
            kelly: crate::KellyCliArgs::default(),
            pinning: CorePinning::default(),
            exp_entry_toxic_spread_micro: None,
            exp_entry_toxic_usd_flow_micro: None,
            exp_entry_toxic_flow_window_ms: 5_000,
            exp_entry_toxic_mode: ExpEntryToxicMode::Admit,
            exp_entry_toxic_flat_tol_micro: 0,
            exp_leg1_max_notional_micro: None,
            exp_leg2_profit_cross_min_edge_micro: None,
            exp_leg2_profit_cross_mode: risk_lifecycle::ProfitableCrossMode::OnCrossesBook,
            exp_leg2_profit_cross_max_tau_secs: None,
            candidate_id: Some("cand_test_label".to_string()),
            jsonl: out.clone(),
        })
        .unwrap();

        let sum = read_summary_payload(&out);
        assert_eq!(sum["epoch_rollovers"].as_u64().unwrap(), 1);
        // Candidate identity and the new accounting fields reach the summary JSONL.
        assert_eq!(sum["candidate_id"], "cand_test_label");
        assert_eq!(sum["ledger_accounting_available"], true);
        for key in [
            "flatten_failures",
            "posted_shares_micro",
            "filled_shares_micro",
            "markout_1s_samples",
            "markout_5s_samples",
            "markout_1s_micro",
            "markout_5s_micro",
        ] {
            assert!(sum.get(key).is_some(), "summary JSONL missing {key}");
        }

        let manifest: serde_json::Value =
            serde_json::from_str(&std::fs::read_to_string(manifest_path_for_jsonl(&out)).unwrap())
                .unwrap();
        assert_eq!(manifest["candidate_id"], "cand_test_label");

        let contents = std::fs::read_to_string(&out).unwrap();
        assert!(contents.contains("\"event\":\"epoch_rollover\""));

        let _ = std::fs::remove_file(&fixture);
        let _ = std::fs::remove_file(&out);
        let _ = std::fs::remove_file(manifest_path_for_jsonl(&out));
        let _ = std::fs::remove_file(finalization_path_for_jsonl(&out));
    }

    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn resolve_winning_outcome_ignores_twap_and_handles_one_sided_book() {
        let mut ctx = setup_test_actors(
            "resolve_outcome",
            test_market("btc-5m-resolve", 0, 300_000),
            50,
            20,
            0,
        );

        // 1. Trailing 60s TWAP below strike must NOT override terminal spot >= strike.
        ctx.sim.strike_usd = Some(95_000.0);
        ctx.sim.latest_twap_60s = Some(94_800.0);
        ctx.sim.latest_spot = Some(95_050.0);
        ctx.sim.market_latest_up = Some(test_book(Outcome::Up, 500_000, 520_000, 5, 1_000));
        ctx.sim.market_latest_dn = Some(test_book(Outcome::Down, 480_000, 500_000, 5, 1_000));
        assert_eq!(ctx.sim.resolve_winning_outcome(), Outcome::Up);

        // 2. Unambiguous one-sided terminal CLOB ($0.99 bid, no ask) overrides spot basis drift.
        ctx.sim.latest_spot = Some(94_995.0);
        ctx.sim.market_latest_up = Some(
            FixedBook::try_from_slices(
                Outcome::Up,
                &[BookLevel {
                    price: MicroUsdc(990_000),
                    size: SharesMicro(100 * ONE_SHARE_MICRO),
                }],
                &[],
                1_000,
                1_000,
            )
            .unwrap(),
        );
        ctx.sim.market_latest_dn = None;
        assert_eq!(ctx.sim.resolve_winning_outcome(), Outcome::Up);

        // 3. Explicit MarketResolution override takes highest priority (even over one-sided Up book).
        ctx.sim.explicit_winning_outcome = Some(Outcome::Down);
        assert_eq!(ctx.sim.resolve_winning_outcome(), Outcome::Down);

        let _ = ctx.shutdown_and_read_jsonl(1_000);
    }

    #[test]
    fn match_fak_against_book_handles_empty_shallow_multi_and_limit() {
        let empty = FixedBook::<10>::empty(Outcome::Up);
        assert!(
            match_fak_against_book(&empty, OrderSide::Buy, MicroUsdc(950_000), 20_000_000)
                .is_empty()
        );

        let book = FixedBook::<10>::try_from_slices(
            Outcome::Up,
            &[
                BookLevel {
                    price: MicroUsdc(100_000),
                    size: SharesMicro(6_000_000),
                },
                BookLevel {
                    price: MicroUsdc(80_000),
                    size: SharesMicro(10_000_000),
                },
            ],
            &[
                BookLevel {
                    price: MicroUsdc(900_000),
                    size: SharesMicro(10_000_000),
                },
                BookLevel {
                    price: MicroUsdc(920_000),
                    size: SharesMicro(20_000_000),
                },
            ],
            1_000,
            1_000,
        )
        .unwrap();

        // Buy capped at 90c stops before 92c and returns shallow 10sh L1 only.
        assert_eq!(
            match_fak_against_book(&book, OrderSide::Buy, MicroUsdc(900_000), 20_000_000),
            vec![(MicroUsdc(900_000), 10_000_000)]
        );
        // Buy with higher limit walks L1 + L2.
        assert_eq!(
            match_fak_against_book(&book, OrderSide::Buy, MicroUsdc(920_000), 20_000_000),
            vec![
                (MicroUsdc(900_000), 10_000_000),
                (MicroUsdc(920_000), 10_000_000)
            ]
        );
        // Sell capped at 10c returns 6sh; limit 8c walks down to 8c.
        assert_eq!(
            match_fak_against_book(&book, OrderSide::Sell, MicroUsdc(100_000), 15_000_000),
            vec![(MicroUsdc(100_000), 6_000_000)]
        );
        assert_eq!(
            match_fak_against_book(&book, OrderSide::Sell, MicroUsdc(80_000), 15_000_000),
            vec![
                (MicroUsdc(100_000), 6_000_000),
                (MicroUsdc(80_000), 9_000_000)
            ]
        );
    }

    #[tokio::test]
    async fn zero_fill_flatten_command_does_not_increment_flattens_executed() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "zero_fill_flatten",
            test_market("btc-5m-zero-flatten", start_ms, expiry_ms),
            50,
            20,
            0,
        );

        // Empty Up ask and empty Down bid (Bk 99/-----/1).
        let up_book = FixedBook::<10>::try_from_slices(
            Outcome::Up,
            &[BookLevel {
                price: MicroUsdc(990_000),
                size: SharesMicro(50_000_000),
            }],
            &[],
            start_ms * 1_000_000,
            start_ms,
        )
        .unwrap();
        let dn_book = FixedBook::<10>::try_from_slices(
            Outcome::Down,
            &[],
            &[BookLevel {
                price: MicroUsdc(10_000),
                size: SharesMicro(50_000_000),
            }],
            start_ms * 1_000_000,
            start_ms,
        )
        .unwrap();
        for (outcome, book) in [(Outcome::Up, up_book), (Outcome::Down, dn_book)] {
            ctx.sim
                .on_poly_event(
                    PolyMarketEvent::BookSnapshot {
                        outcome,
                        book,
                        rx_mono_ns: start_ms * 1_000_000,
                        exch_ts_ms: start_ms,
                        epoch: 0,
                    },
                    start_ms,
                    start_ms * 1_000_000,
                    &mut ctx.jsonl,
                )
                .unwrap();
        }
        ctx.sim
            .process_fill(
                &SimFill {
                    sim_id: 1,
                    outcome: Outcome::Down,
                    side: OrderSide::Buy,
                    price: MicroUsdc(450_000),
                    filled_shares: SharesMicro(20 * ONE_SHARE_MICRO),
                    fill_ts_ms: start_ms + 1_000,
                    is_maker: true,
                },
                start_ms + 1_000,
                (start_ms + 1_000) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        ctx.sim
            .harness
            .priority_tx
            .try_send(ExecutionCommand::ExecuteFlattenFak {
                outcome: Outcome::Up,
                price: MicroUsdc(900_000),
                size: SharesMicro(20 * ONE_SHARE_MICRO),
                reason: "synthetic empty-book flatten test".to_string(),
            })
            .unwrap();

        ctx.sim
            .execute_commands(
                start_ms + 275_000,
                (start_ms + 275_000) * 1_000_000,
                25,
                None,
                &mut ctx.jsonl,
            )
            .unwrap();

        assert_eq!(ctx.sim.stats.flatten_attempts, 1);
        assert_eq!(ctx.sim.stats.flattens_executed, 0);
        assert_eq!(ctx.sim.stats.flatten_shares_filled_micro, 0);
        assert_eq!(ctx.sim.ledger.filled_dn, SharesMicro(20 * ONE_SHARE_MICRO));

        let log_contents = ctx.shutdown_and_read_jsonl(start_ms + 276_000);
        assert!(!log_contents.contains("\"event\":\"flatten\""));
        assert!(log_contents.contains("\"event\":\"flatten_unfilled\""));
    }

    #[test]
    fn consume_book_liquidity_updates_latest_snapshot_when_maintainer_is_crossed() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "crossed_consume",
            test_market("btc-5m-crossed-consume", start_ms, expiry_ms),
            50,
            20,
            0,
        );

        let initial_up = FixedBook::<10>::try_from_slices(
            Outcome::Up,
            &[BookLevel {
                price: MicroUsdc(890_000),
                size: SharesMicro(50 * ONE_SHARE_MICRO),
            }],
            &[BookLevel {
                price: MicroUsdc(900_000),
                size: SharesMicro(10 * ONE_SHARE_MICRO),
            }],
            start_ms * 1_000_000,
            start_ms,
        )
        .unwrap();
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Up,
                    book: initial_up,
                    rx_mono_ns: start_ms * 1_000_000,
                    exch_ts_ms: start_ms,
                    epoch: 0,
                },
                start_ms,
                start_ms * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        // Induce a transient cross on book_up (`bid=91c >= ask=90c`) so latest_up stays uncrossed.
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::PriceChange {
                    outcome: Outcome::Up,
                    side: OrderSide::Buy,
                    price: MicroUsdc(910_000),
                    size: SharesMicro(20 * ONE_SHARE_MICRO),
                    best_bid: None,
                    best_ask: None,
                    rx_mono_ns: (start_ms + 50) * 1_000_000,
                    exch_ts_ms: start_ms + 50,
                    epoch: 0,
                },
                start_ms + 50,
                (start_ms + 50) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        assert!(ctx.sim.book_up.is_crossed());

        ctx.sim
            .consume_book_liquidity(
                Outcome::Up,
                OrderSide::Buy,
                &[(MicroUsdc(900_000), 10 * ONE_SHARE_MICRO)],
                start_ms + 100,
                (start_ms + 100) * 1_000_000,
            )
            .unwrap();

        assert!(
            match_fak_against_book(
                ctx.sim.book_ref(Outcome::Up),
                OrderSide::Buy,
                MicroUsdc(900_000),
                10 * ONE_SHARE_MICRO,
            )
            .is_empty()
        );
    }

    #[test]
    fn paper_flatten_consumption_does_not_alter_settlement_winner() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "settle_isolation",
            test_market("btc-5m-settle-iso", start_ms, expiry_ms),
            50,
            20,
            0,
        );
        ctx.sim.strike_usd = Some(60_000.0);
        // Spot below strike so fallback would select Down if CLOB consensus were lost.
        ctx.sim.observe_spot(59_900.0, expiry_ms);

        let up_book = FixedBook::<10>::try_from_slices(
            Outcome::Up,
            &[BookLevel {
                price: MicroUsdc(830_000),
                size: SharesMicro(50 * ONE_SHARE_MICRO),
            }],
            &[BookLevel {
                price: MicroUsdc(870_000),
                size: SharesMicro(10 * ONE_SHARE_MICRO),
            }],
            start_ms * 1_000_000,
            start_ms,
        )
        .unwrap();
        let dn_book = FixedBook::<10>::try_from_slices(
            Outcome::Down,
            &[BookLevel {
                price: MicroUsdc(120_000),
                size: SharesMicro(50 * ONE_SHARE_MICRO),
            }],
            &[BookLevel {
                price: MicroUsdc(160_000),
                size: SharesMicro(50 * ONE_SHARE_MICRO),
            }],
            start_ms * 1_000_000,
            start_ms,
        )
        .unwrap();
        for (outcome, book) in [(Outcome::Up, up_book), (Outcome::Down, dn_book)] {
            ctx.sim
                .on_poly_event(
                    PolyMarketEvent::BookSnapshot {
                        outcome,
                        book,
                        rx_mono_ns: start_ms * 1_000_000,
                        exch_ts_ms: start_ms,
                        epoch: 0,
                    },
                    start_ms,
                    start_ms * 1_000_000,
                    &mut ctx.jsonl,
                )
                .unwrap();
        }
        // Before consumption: Up mid = 85c >= HIGH_CONF (85c), Dn mid = 14c <= LOW_CONF (15c) => Up.
        assert_eq!(ctx.sim.resolve_winning_outcome(), Outcome::Up);

        // Simulated fill removes the 87c ask from execution book, dropping latest_up implied price to 83c.
        ctx.sim
            .consume_book_liquidity(
                Outcome::Up,
                OrderSide::Buy,
                &[(MicroUsdc(870_000), 10 * ONE_SHARE_MICRO)],
                expiry_ms,
                expiry_ms * 1_000_000,
            )
            .unwrap();

        // Settlement must still read the unmodified market book and resolve Up.
        assert_eq!(ctx.sim.resolve_winning_outcome(), Outcome::Up);
    }

    #[test]
    fn crossed_book_defers_fak_matching_instead_of_filling_stale_cache() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "crossed_defer",
            test_market("btc-5m-crossed-defer", start_ms, expiry_ms),
            50,
            20,
            0,
        );

        let initial_up = FixedBook::<10>::try_from_slices(
            Outcome::Up,
            &[BookLevel {
                price: MicroUsdc(890_000),
                size: SharesMicro(50 * ONE_SHARE_MICRO),
            }],
            &[
                BookLevel {
                    price: MicroUsdc(900_000),
                    size: SharesMicro(10 * ONE_SHARE_MICRO),
                },
                BookLevel {
                    price: MicroUsdc(920_000),
                    size: SharesMicro(10 * ONE_SHARE_MICRO),
                },
            ],
            start_ms * 1_000_000,
            start_ms,
        )
        .unwrap();
        let initial_dn = test_book(Outcome::Down, 80_000, 100_000, 50, start_ms);
        for (outcome, book) in [(Outcome::Up, initial_up), (Outcome::Down, initial_dn)] {
            ctx.sim
                .on_poly_event(
                    PolyMarketEvent::BookSnapshot {
                        outcome,
                        book,
                        rx_mono_ns: start_ms * 1_000_000,
                        exch_ts_ms: start_ms,
                        epoch: 0,
                    },
                    start_ms,
                    start_ms * 1_000_000,
                    &mut ctx.jsonl,
                )
                .unwrap();
        }
        ctx.sim
            .process_fill(
                &SimFill {
                    sim_id: 1,
                    outcome: Outcome::Down,
                    side: OrderSide::Buy,
                    price: MicroUsdc(450_000),
                    filled_shares: SharesMicro(20 * ONE_SHARE_MICRO),
                    fill_ts_ms: start_ms + 1_000,
                    is_maker: true,
                },
                start_ms + 1_000,
                (start_ms + 1_000) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        // Cross the book with a 93c bid, then delete the 90c ask so maintainer remains crossed
        // while cached latest_up still holds the deleted 90c ask.
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::PriceChange {
                    outcome: Outcome::Up,
                    side: OrderSide::Buy,
                    price: MicroUsdc(930_000),
                    size: SharesMicro(10 * ONE_SHARE_MICRO),
                    best_bid: None,
                    best_ask: None,
                    rx_mono_ns: (start_ms + 2_000) * 1_000_000,
                    exch_ts_ms: start_ms + 2_000,
                    epoch: 0,
                },
                start_ms + 2_000,
                (start_ms + 2_000) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::PriceChange {
                    outcome: Outcome::Up,
                    side: OrderSide::Sell,
                    price: MicroUsdc(900_000),
                    size: SharesMicro::ZERO,
                    best_bid: None,
                    best_ask: None,
                    rx_mono_ns: (start_ms + 2_050) * 1_000_000,
                    exch_ts_ms: start_ms + 2_050,
                    epoch: 0,
                },
                start_ms + 2_050,
                (start_ms + 2_050) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        assert!(ctx.sim.book_up.is_crossed());

        ctx.sim
            .harness
            .priority_tx
            .try_send(ExecutionCommand::ExecuteFlattenFak {
                outcome: Outcome::Up,
                price: MicroUsdc(900_000),
                size: SharesMicro(20 * ONE_SHARE_MICRO),
                reason: "crossed-book test".to_string(),
            })
            .unwrap();
        ctx.sim
            .execute_commands(
                start_ms + 275_000,
                (start_ms + 275_000) * 1_000_000,
                25,
                None,
                &mut ctx.jsonl,
            )
            .unwrap();

        assert_eq!(ctx.sim.stats.flatten_attempts, 1);
        assert_eq!(ctx.sim.stats.flattens_executed, 0);
        assert_eq!(ctx.sim.stats.flatten_shares_filled_micro, 0);
        assert_eq!(ctx.sim.ledger.filled_dn, SharesMicro(20 * ONE_SHARE_MICRO));

        let log_contents = ctx.shutdown_and_read_jsonl(start_ms + 276_000);
        assert!(!log_contents.contains("\"event\":\"flatten\""));
        assert!(log_contents.contains("\"event\":\"flatten_unfilled\""));
        assert!(log_contents.contains("Book crossed; deferred FAK matching"));
    }

    #[test]
    fn entry_toxicity_tracker_and_replay_only_cli_guard() {
        let mut tracker = EntryToxicityTracker::new(EntryToxicityConfig {
            spread_threshold_micro: Some(30_000),
            usd_flow_threshold_micro: None,
            flow_window_ms: 5_000,
            cancel_resting: false,
            flat_tol_micro: 0,
        });

        let narrow_book = test_book(Outcome::Up, 490_000, 510_000, 10, 10_000);
        let wide_book = test_book(Outcome::Up, 480_000, 510_000, 10, 10_000);

        // Adverse sell on Up +30sh at t=9_000 -> adverse flow +30sh for Up, -30sh for Down.
        tracker.record_trade(
            9_000,
            Outcome::Up,
            OrderSide::Sell,
            500_000,
            30 * ONE_SHARE_MICRO,
        );
        assert_eq!(
            tracker.adverse_flow_micro(Outcome::Up, 10_000),
            i128::from(30 * ONE_SHARE_MICRO)
        );
        assert_eq!(
            tracker.adverse_flow_micro(Outcome::Down, 10_000),
            -i128::from(30 * ONE_SHARE_MICRO)
        );
        assert!(!tracker.is_toxic(Outcome::Up, 10_000, &narrow_book));
        assert!(tracker.is_toxic(Outcome::Up, 10_000, &wide_book));

        // Adverse buy on Down +20sh at t=11_000 adds to Up's adverse flow; t=9_000 expires by t=15_000.
        tracker.record_trade(
            11_000,
            Outcome::Down,
            OrderSide::Buy,
            500_000,
            20 * ONE_SHARE_MICRO,
        );
        assert!(tracker.is_toxic(Outcome::Up, 15_000, &wide_book));
        // At t=17_000 (> 11_000 + 5_000), all trades have expired -> flow = 0 -> not toxic.
        assert!(!tracker.is_toxic(Outcome::Up, 17_000, &wide_book));

        // Spread-based entry toxicity gate is paper-only (`Live` | `Replay`), never `SimEpoch`.
        let make_spread_args = |src| LifecycleArgs {
            source: src,
            display: LifecycleDisplayMode::Stream,
            verbose_latency: false,
            input: None,
            duration: "10s".to_string(),
            allow_mid_window: false,
            fast_forward: true,
            fault: CliFaultMode::None,
            v_max: 50,
            base_size: 20,
            latency_ms: 40,
            queue_decay: paper_sim::QueueDecayPolicy::Conservative,
            math: crate::MathOverrides::default(),
            kelly: crate::KellyCliArgs::default(),
            pinning: CorePinning::default(),
            exp_entry_toxic_spread_micro: Some(30_000),
            exp_entry_toxic_usd_flow_micro: None,
            exp_entry_toxic_flow_window_ms: 5_000,
            exp_entry_toxic_mode: ExpEntryToxicMode::AdmitCancel,
            exp_entry_toxic_flat_tol_micro: 0,
            exp_leg1_max_notional_micro: None,
            exp_leg2_profit_cross_min_edge_micro: None,
            exp_leg2_profit_cross_mode: risk_lifecycle::ProfitableCrossMode::OnCrossesBook,
            exp_leg2_profit_cross_max_tau_secs: None,
            candidate_id: Some("cand_b_060".to_string()),
            jsonl: temp_jsonl_path("toxic_paper_only"),
        };
        let err = run(make_spread_args(LifecycleSourceMode::SimEpoch)).unwrap_err();
        assert!(err.to_string().contains("paper-only"), "err={err}");
        validate_lifecycle_args(&make_spread_args(LifecycleSourceMode::Live))
            .expect("live paper mode accepts cand_b_admit_cancel spread gate");
        validate_lifecycle_args(&make_spread_args(LifecycleSourceMode::Replay))
            .expect("replay mode accepts cand_b_admit_cancel spread gate");
    }

    #[test]
    fn rollover_discards_stale_poly_events_and_keeps_new_epoch() {
        let (mut prod, mut cons) = RingBuffer::new(8);
        let old_trade = PolyMarketEvent::LastTrade {
            outcome: Outcome::Up,
            side: OrderSide::Sell,
            price: MicroUsdc(450_000),
            size: SharesMicro::from_raw(100_000_000),
            epoch: 0,
            exch_ts_ms: 1_000,
            rx_mono_ns: 1_000_000,
        };
        let new_trade = PolyMarketEvent::LastTrade {
            outcome: Outcome::Down,
            side: OrderSide::Buy,
            price: MicroUsdc(550_000),
            size: SharesMicro::from_raw(25_000_000),
            epoch: 1,
            exch_ts_ms: 2_000,
            rx_mono_ns: 2_000_000,
        };
        assert!(prod.push(old_trade).is_ok());
        assert!(prod.push(new_trade).is_ok());

        discard_stale_poly_events_before_epoch(&mut cons, 1);

        let kept = cons.pop().expect("new-epoch event must remain queued");
        assert_eq!(kept.epoch(), 1);
        assert!(cons.pop().is_err(), "stale event must be discarded");
    }

    #[test]
    fn entry_toxicity_usd_flow_catches_narrow_spread_sweeps_and_respects_threshold() {
        let mut tracker = EntryToxicityTracker::new(EntryToxicityConfig {
            spread_threshold_micro: Some(30_000),
            usd_flow_threshold_micro: Some(100_000_000),
            flow_window_ms: 5_000,
            cancel_resting: true,
            flat_tol_micro: 0,
        });
        // $0.01 spread book (below cand_b's $0.03 spread threshold).
        let narrow_book = test_book(Outcome::Up, 200_000, 210_000, 50, 10_000);
        // Wide $0.03 spread book for verifying cand_b remains active alongside USD gate.
        let wide_book = test_book(Outcome::Up, 190_000, 220_000, 50, 10_000);

        // Scenario mirroring 1796010900:
        // 400sh cheap Up buys at $0.21 (-$84.00 USD flow, -400sh share flow)
        // vs 380sh expensive Down buys at $0.79 (+$300.20 USD flow, +380sh share flow).
        // Net share flow is -20sh (negative!), while net USD flow is +$216.20 (> $100).
        tracker.record_trade(
            9_000,
            Outcome::Up,
            OrderSide::Buy,
            210_000,
            400 * ONE_SHARE_MICRO,
        );
        tracker.record_trade(
            9_500,
            Outcome::Down,
            OrderSide::Buy,
            790_000,
            380 * ONE_SHARE_MICRO,
        );
        assert_eq!(
            tracker.adverse_flow_micro(Outcome::Up, 10_000),
            -i128::from(20 * ONE_SHARE_MICRO)
        );
        assert_eq!(
            tracker.usd_adverse_flow_micro(Outcome::Up, 10_000),
            216_200_000
        );
        // Triggers on narrow $0.01 spread because USD flow ($216.20) > $100.
        let eval_up = tracker.evaluate(Outcome::Up, 10_000, &narrow_book);
        assert!(eval_up.evaluated);
        assert!(eval_up.activated);
        assert_eq!(eval_up.trailing_signed_usd_flow_micro, 216_200_000);

        // Opposite side (Down) has -$216.20 USD flow and +20sh share flow:
        // inactive on narrow spread, active on wide $0.03 spread (existing cand_b preserved).
        assert!(!tracker.is_toxic(Outcome::Down, 10_000, &narrow_book));
        assert!(tracker.is_toxic(Outcome::Down, 10_000, &wide_book));

        // Strict `>` threshold boundary: exact $100.000000 does not trigger; $100.000001 does.
        let mut boundary_tracker = EntryToxicityTracker::new(EntryToxicityConfig {
            spread_threshold_micro: None,
            usd_flow_threshold_micro: Some(100_000_000),
            flow_window_ms: 5_000,
            cancel_resting: true,
            flat_tol_micro: 0,
        });
        boundary_tracker.record_trade(
            9_000,
            Outcome::Up,
            OrderSide::Sell,
            500_000,
            200 * ONE_SHARE_MICRO,
        );
        assert_eq!(
            boundary_tracker.usd_adverse_flow_micro(Outcome::Up, 10_000),
            100_000_000
        );
        assert!(!boundary_tracker.is_toxic(Outcome::Up, 10_000, &narrow_book));
        boundary_tracker.record_trade(9_100, Outcome::Up, OrderSide::Sell, 1, ONE_SHARE_MICRO);
        assert!(boundary_tracker.is_toxic(Outcome::Up, 10_000, &narrow_book));

        // Window expiry clears USD flow gate.
        assert!(!boundary_tracker.is_toxic(Outcome::Up, 15_000, &narrow_book));
    }

    #[tokio::test]
    async fn telemetry_usd_flow_gate_triggers_on_narrow_spread_and_logs_usd_fields() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "telemetry_usd_flow_gate",
            test_market("btc-5m-usd-flow-gate", start_ms, expiry_ms),
            50,
            20,
            0,
        );
        ctx.sim.entry_toxicity = Some(EntryToxicityTracker::new(EntryToxicityConfig {
            spread_threshold_micro: Some(30_000),
            usd_flow_threshold_micro: Some(100_000_000),
            flow_window_ms: 5_000,
            cancel_resting: true,
            flat_tol_micro: 0,
        }));

        // Narrow $0.01 spread on Up (below $0.03 cand_b spread gate).
        let narrow_up = test_book(Outcome::Up, 200_000, 210_000, 50, start_ms);
        let narrow_dn = test_book(Outcome::Down, 780_000, 790_000, 50, start_ms);
        for (outcome, book) in [(Outcome::Up, narrow_up), (Outcome::Down, narrow_dn)] {
            ctx.sim
                .on_poly_event(
                    PolyMarketEvent::BookSnapshot {
                        outcome,
                        book,
                        rx_mono_ns: start_ms * 1_000_000,
                        exch_ts_ms: start_ms,
                        epoch: 0,
                    },
                    start_ms,
                    start_ms * 1_000_000,
                    &mut ctx.jsonl,
                )
                .unwrap();
        }
        ctx.sim.on_binance_event(
            BinanceSpotEvent::BookTicker {
                bid_e8: 9_500_000_000_000,
                ask_e8: 9_500_100_000_000,
                bid_qty_e8: 100_000_000,
                ask_qty_e8: 100_000_000,
                update_id: 1,
                rx_mono_ns: start_ms * 1_000_000,
            },
            start_ms,
            start_ms * 1_000_000,
        );
        // 200sh Down Buy at $0.79 = +$158.00 adverse USD flow for Up (> $100).
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::LastTrade {
                    outcome: Outcome::Down,
                    side: OrderSide::Buy,
                    price: MicroUsdc(790_000),
                    size: SharesMicro(200 * ONE_SHARE_MICRO),
                    rx_mono_ns: (start_ms + 50) * 1_000_000,
                    exch_ts_ms: start_ms + 50,
                    epoch: 0,
                },
                start_ms + 50,
                (start_ms + 50) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        for i in 0..4_u64 {
            ctx.step(start_ms + 100 + i * 100).await;
        }
        assert!(ctx.sim.stats.entry_gate_activations > 0);

        let raw = ctx.shutdown_and_read_jsonl(start_ms + 500);
        let active_up = raw
            .lines()
            .filter_map(|l| serde_json::from_str::<serde_json::Value>(l).ok())
            .find(|v| {
                v.get("event").and_then(|e| e.as_str()) == Some("entry_gate")
                    && v["payload"]["outcome"] == "Up"
                    && v["payload"]["activated"] == true
            })
            .expect("expected active Up entry_gate event from USD flow threshold");
        let p = &active_up["payload"];
        assert_eq!(p["spread_micro"], 10_000);
        assert_eq!(p["trailing_signed_usd_flow_micro"], 158_000_000);
        assert_eq!(p["threshold_usd_flow_micro"], 100_000_000);
    }

    #[test]
    fn run_replay_epoch_enforces_organic_feed_health_and_replay_clock() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let desc = test_market("btc-5m-health-replay", start_ms, expiry_ms);
        let base_mono = 50_000_000_000_u64;
        let in_path = temp_jsonl_path("replay_health_in");
        let out_path = temp_jsonl_path("replay_health_out");

        let mut writer = JsonlWriter::create(&in_path).unwrap();
        writer
            .write_event(start_ms, base_mono, "market_discovered", &desc)
            .unwrap();
        writer
            .write_event(
                start_ms + 10,
                base_mono + 10_000_000,
                "poly_book",
                &PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Up,
                    book: test_book(Outcome::Up, 490_000, 510_000, 50, start_ms + 10),
                    rx_mono_ns: base_mono + 10_000_000,
                    exch_ts_ms: start_ms + 10,
                    epoch: 0,
                },
            )
            .unwrap();
        writer
            .write_event(
                start_ms + 15,
                base_mono + 15_000_000,
                "poly_book",
                &PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Down,
                    book: test_book(Outcome::Down, 490_000, 510_000, 50, start_ms + 15),
                    rx_mono_ns: base_mono + 15_000_000,
                    exch_ts_ms: start_ms + 15,
                    epoch: 0,
                },
            )
            .unwrap();
        // Healthy heartbeats for first 1s using historical replay clock
        for step in (100..=1_000_u64).step_by(500) {
            writer
                .write_event(
                    start_ms + step,
                    base_mono + step * 1_000_000,
                    "binance_tick",
                    &BinanceSpotEvent::BookTicker {
                        bid_e8: 9_000_000_000_000,
                        ask_e8: 9_000_100_000_000,
                        bid_qty_e8: 100_000_000,
                        ask_qty_e8: 100_000_000,
                        update_id: step,
                        rx_mono_ns: base_mono + step * 1_000_000,
                    },
                )
                .unwrap();
            writer
                .write_event(
                    start_ms + step + 10,
                    base_mono + (step + 10) * 1_000_000,
                    "poly_bba",
                    &PolyMarketEvent::BestBidAsk {
                        outcome: Outcome::Up,
                        best_bid: Some(MicroUsdc(490_000)),
                        best_ask: Some(MicroUsdc(510_000)),
                        rx_mono_ns: base_mono + (step + 10) * 1_000_000,
                        exch_ts_ms: start_ms + step + 10,
                        epoch: 0,
                    },
                )
                .unwrap();
        }
        // Explicit feed_health Disconnected on Polymarket at 1_200ms -> Ready at 1_500ms
        writer
            .write_event(
                start_ms + 1_200,
                base_mono + 1_200_000_000,
                "feed_health",
                &FeedHealthEvent::Disconnected {
                    feed: FeedId::PolymarketClob,
                    reason: "simulated socket drop".to_string(),
                    ts_unix_ms: start_ms + 1_200,
                    mono_ns: base_mono + 1_200_000_000,
                },
            )
            .unwrap();
        writer
            .write_event(
                start_ms + 1_500,
                base_mono + 1_500_000_000,
                "feed_health",
                &FeedHealthEvent::Ready {
                    feed: FeedId::PolymarketClob,
                    ts_unix_ms: start_ms + 1_500,
                    mono_ns: base_mono + 1_500_000_000,
                },
            )
            .unwrap();
        // Silence until 5_000ms (>3s poly & >2s binance) -> missing health events also trips Stale organically!
        writer
            .write_event(
                start_ms + 5_000,
                base_mono + 5_000_000_000,
                "binance_tick",
                &BinanceSpotEvent::BookTicker {
                    bid_e8: 9_000_000_000_000,
                    ask_e8: 9_000_100_000_000,
                    bid_qty_e8: 100_000_000,
                    ask_qty_e8: 100_000_000,
                    update_id: 99,
                    rx_mono_ns: base_mono + 5_000_000_000,
                },
            )
            .unwrap();
        writer.close().unwrap();

        run(LifecycleArgs {
            source: LifecycleSourceMode::Replay,
            display: LifecycleDisplayMode::Stream,
            verbose_latency: false,
            input: Some(in_path.clone()),
            duration: "10s".to_string(),
            allow_mid_window: true,
            fast_forward: false,
            fault: CliFaultMode::None,
            v_max: 50,
            base_size: 20,
            latency_ms: 40,
            queue_decay: paper_sim::QueueDecayPolicy::Conservative,
            math: crate::MathOverrides::default(),
            kelly: crate::KellyCliArgs::default(),
            pinning: CorePinning::default(),
            exp_entry_toxic_spread_micro: None,
            exp_entry_toxic_usd_flow_micro: None,
            exp_entry_toxic_flow_window_ms: 5_000,
            exp_entry_toxic_mode: ExpEntryToxicMode::Admit,
            exp_entry_toxic_flat_tol_micro: 0,
            exp_leg1_max_notional_micro: None,
            exp_leg2_profit_cross_min_edge_micro: None,
            exp_leg2_profit_cross_mode: risk_lifecycle::ProfitableCrossMode::OnCrossesBook,
            exp_leg2_profit_cross_max_tau_secs: None,
            candidate_id: None,
            jsonl: out_path.clone(),
        })
        .unwrap();

        let txt = std::fs::read_to_string(&out_path).unwrap();
        assert!(txt.contains("PolymarketFeedDisconnected"));
        assert!(txt.contains("BinanceFeedStale") || txt.contains("PolymarketFeedStale"));
        // Verify recovery returned breaker back to ArmActive after Ready at 1_500ms
        assert!(txt.contains("\"status\":\"ArmActive\""));
        let manifest_path = manifest_path_for_jsonl(&out_path);
        let fin_path = finalization_path_for_jsonl(&out_path);
        assert!(manifest_path.exists());
        assert!(fin_path.exists());
        let errs = crate::experiment_manifest::verify_finalization_integrity(
            &manifest_path,
            &fin_path,
            &out_path,
        )
        .unwrap();
        assert!(errs.is_empty(), "manifest integrity errors: {errs:?}");

        let _ = std::fs::remove_file(&in_path);
        let _ = std::fs::remove_file(&out_path);
        let _ = std::fs::remove_file(&manifest_path);
        let _ = std::fs::remove_file(&fin_path);
    }

    #[tokio::test]
    async fn submit_broker_order_uses_full_book_maintainer_depth_and_unknown_state() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "full_depth",
            test_market("btc-5m-full-depth", start_ms, expiry_ms),
            50,
            20,
            0,
        );

        // 1. Missing book -> Missing depth state refuses even trade-through fills
        let (miss_id, _) = ctx
            .sim
            .submit_broker_order(
                Outcome::Up,
                MicroUsdc(400_000),
                SharesMicro(10 * ONE_SHARE_MICRO),
                start_ms,
            )
            .unwrap();
        assert_eq!(
            ctx.sim.broker.get_order(miss_id).unwrap().queue_depth_state,
            QueueDepthState::Missing
        );
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::LastTrade {
                    outcome: Outcome::Up,
                    side: OrderSide::Sell,
                    price: MicroUsdc(350_000),
                    size: SharesMicro(50 * ONE_SHARE_MICRO),
                    rx_mono_ns: (start_ms + 10) * 1_000_000,
                    exch_ts_ms: start_ms + 10,
                    epoch: 0,
                },
                start_ms + 10,
                (start_ms + 10) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        assert_eq!(ctx.sim.ledger.filled_up, SharesMicro::ZERO);

        // 2. Apply 12-level full BookMaintainer snapshot -> 11th & 12th levels have real depth!
        let mut bids12 = Vec::new();
        for i in 0..12_u64 {
            bids12.push(BookLevel {
                price: MicroUsdc(500_000 - i * 10_000),
                size: SharesMicro((20 + i) * ONE_SHARE_MICRO),
            });
        }
        let asks = vec![BookLevel {
            price: MicroUsdc(520_000),
            size: SharesMicro(20 * ONE_SHARE_MICRO),
        }];
        let top10 = ctx
            .sim
            .book_up
            .apply_snapshot(&bids12, &asks, (start_ms + 20) * 1_000_000, start_ms + 20)
            .unwrap();
        ctx.sim.latest_up = Some(top10);

        let (deep_id, _) = ctx
            .sim
            .submit_broker_order(
                Outcome::Up,
                MicroUsdc(390_000), // 12th level, outside top-10!
                SharesMicro(10 * ONE_SHARE_MICRO),
                start_ms + 20,
            )
            .unwrap();
        let deep_ord = ctx.sim.broker.get_order(deep_id).unwrap();
        assert_eq!(deep_ord.queue_depth_state, QueueDepthState::Known);
        assert_eq!(deep_ord.volume_ahead, SharesMicro(31 * ONE_SHARE_MICRO));

        // 3. Apply a truncated FixedBook<10> snapshot -> deeper unknown price gets Incomplete
        let truncated = FixedBook::<10>::try_from_slices(
            Outcome::Down,
            &bids12[..10],
            &asks,
            (start_ms + 30) * 1_000_000,
            start_ms + 30,
        )
        .unwrap();
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Down,
                    book: truncated,
                    rx_mono_ns: (start_ms + 30) * 1_000_000,
                    exch_ts_ms: start_ms + 30,
                    epoch: 0,
                },
                start_ms + 30,
                (start_ms + 30) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        let (inc_id, _) = ctx
            .sim
            .submit_broker_order(
                Outcome::Down,
                MicroUsdc(380_000), // below 10th level (410_000)
                SharesMicro(10 * ONE_SHARE_MICRO),
                start_ms + 35,
            )
            .unwrap();
        assert_eq!(
            ctx.sim.broker.get_order(inc_id).unwrap().queue_depth_state,
            QueueDepthState::Incomplete
        );
        // At-price trade must NOT fill Incomplete depth
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::LastTrade {
                    outcome: Outcome::Down,
                    side: OrderSide::Sell,
                    price: MicroUsdc(380_000),
                    size: SharesMicro(50 * ONE_SHARE_MICRO),
                    rx_mono_ns: (start_ms + 40) * 1_000_000,
                    exch_ts_ms: start_ms + 40,
                    epoch: 0,
                },
                start_ms + 40,
                (start_ms + 40) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        assert_eq!(ctx.sim.ledger.filled_dn, SharesMicro::ZERO);

        let _ = ctx.shutdown_and_read_jsonl(start_ms + 100);
    }

    #[tokio::test]
    async fn book_snapshot_updates_pending_cancel_and_preserves_cancel_latency_window() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "pending_cancel_snap",
            test_market("btc-5m-pc-snap", start_ms, expiry_ms),
            50,
            20,
            40,
        );
        ctx.sim.broker = FifoPaperBroker::new(FifoBrokerConfig {
            order_latency_ms: 40,
            cancel_latency_ms: 40,
            queue_decay_policy: paper_sim::QueueDecayPolicy::Optimistic,
        });

        let up_snap = test_book(Outcome::Up, 480_000, 510_000, 50, start_ms);
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Up,
                    book: up_snap,
                    rx_mono_ns: start_ms * 1_000_000,
                    exch_ts_ms: start_ms,
                    epoch: 0,
                },
                start_ms,
                start_ms * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        let (ord_id, _) = ctx
            .sim
            .submit_broker_order(
                Outcome::Up,
                MicroUsdc(480_000),
                SharesMicro(10 * ONE_SHARE_MICRO),
                start_ms,
            )
            .unwrap();
        ctx.sim
            .advance_sim_time(start_ms + 50, (start_ms + 50) * 1_000_000, &mut ctx.jsonl)
            .unwrap();
        assert_eq!(
            ctx.sim.broker.get_order(ord_id).unwrap().status,
            SimOrderStatus::Live
        );

        // Request cancel at +100ms -> PendingCancel until +140ms
        assert!(
            ctx.sim
                .cancel_leg_order(Outcome::Up, &ord_id.to_string(), start_ms + 100)
        );
        // BookSnapshot arrives at +110ms with reduced depth (4sh) -> must update PendingCancel queue!
        let snap_110 = test_book(Outcome::Up, 480_000, 510_000, 4, start_ms + 110);
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Up,
                    book: snap_110,
                    rx_mono_ns: (start_ms + 110) * 1_000_000,
                    exch_ts_ms: start_ms + 110,
                    epoch: 0,
                },
                start_ms + 110,
                (start_ms + 110) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        assert_eq!(
            ctx.sim.broker.get_order(ord_id).unwrap().volume_ahead,
            SharesMicro(4 * ONE_SHARE_MICRO)
        );
        assert_eq!(
            ctx.sim.broker.get_order(ord_id).unwrap().status,
            SimOrderStatus::PendingCancel {
                cancel_at_ms: start_ms + 140
            }
        );

        // Trade during cancel latency (+120ms) for 10sh clears 4sh ahead and fills 6sh!
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::LastTrade {
                    outcome: Outcome::Up,
                    side: OrderSide::Sell,
                    price: MicroUsdc(480_000),
                    size: SharesMicro(10 * ONE_SHARE_MICRO),
                    rx_mono_ns: (start_ms + 120) * 1_000_000,
                    exch_ts_ms: start_ms + 120,
                    epoch: 0,
                },
                start_ms + 120,
                (start_ms + 120) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        assert_eq!(ctx.sim.ledger.filled_up, SharesMicro(6 * ONE_SHARE_MICRO));

        // Trade at exact cancel_at_ms (+140ms) must NOT fill remaining 4sh!
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::LastTrade {
                    outcome: Outcome::Up,
                    side: OrderSide::Sell,
                    price: MicroUsdc(450_000),
                    size: SharesMicro(20 * ONE_SHARE_MICRO),
                    rx_mono_ns: (start_ms + 140) * 1_000_000,
                    exch_ts_ms: start_ms + 140,
                    epoch: 0,
                },
                start_ms + 140,
                (start_ms + 140) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        assert_eq!(ctx.sim.ledger.filled_up, SharesMicro(6 * ONE_SHARE_MICRO));
        assert_eq!(
            ctx.sim.broker.get_order(ord_id).unwrap().status,
            SimOrderStatus::Cancelled
        );

        let _ = ctx.shutdown_and_read_jsonl(start_ms + 200);
    }

    #[tokio::test]
    async fn delayed_fak_flatten_executes_against_arrival_book_and_clears_on_expiry() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "delayed_fak",
            test_market("btc-5m-delayed-fak", start_ms, expiry_ms),
            50,
            20,
            40, // taker_delay_ms = 50 -> total flatten latency = 90ms
        );

        // Initial opposing Up ask has 15sh @ 90c
        let up_book = FixedBook::<10>::try_from_slices(
            Outcome::Up,
            &[BookLevel {
                price: MicroUsdc(880_000),
                size: SharesMicro(50 * ONE_SHARE_MICRO),
            }],
            &[BookLevel {
                price: MicroUsdc(900_000),
                size: SharesMicro(15 * ONE_SHARE_MICRO),
            }],
            start_ms * 1_000_000,
            start_ms,
        )
        .unwrap();
        let dn_book = test_book(Outcome::Down, 90_000, 110_000, 50, start_ms);
        for (outcome, book) in [(Outcome::Up, up_book), (Outcome::Down, dn_book)] {
            ctx.sim
                .on_poly_event(
                    PolyMarketEvent::BookSnapshot {
                        outcome,
                        book,
                        rx_mono_ns: start_ms * 1_000_000,
                        exch_ts_ms: start_ms,
                        epoch: 0,
                    },
                    start_ms,
                    start_ms * 1_000_000,
                    &mut ctx.jsonl,
                )
                .unwrap();
        }
        ctx.sim
            .process_fill(
                &SimFill {
                    sim_id: 1,
                    outcome: Outcome::Down,
                    side: OrderSide::Buy,
                    price: MicroUsdc(450_000),
                    filled_shares: SharesMicro(20 * ONE_SHARE_MICRO),
                    fill_ts_ms: start_ms + 1_000,
                    is_maker: true,
                },
                start_ms + 1_000,
                (start_ms + 1_000) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        let t_sub = start_ms + 275_000;
        ctx.sim
            .harness
            .priority_tx
            .try_send(ExecutionCommand::ExecuteFlattenFak {
                outcome: Outcome::Up,
                price: MicroUsdc(920_000),
                size: SharesMicro(20 * ONE_SHARE_MICRO),
                reason: "delayed fak arrival test".to_string(),
            })
            .unwrap();
        ctx.sim
            .execute_commands(t_sub, t_sub * 1_000_000, 25, None, &mut ctx.jsonl)
            .unwrap();

        // At +50ms (< 90ms): NOT executed yet, exposure remains 20sh Down
        ctx.sim
            .advance_sim_time(t_sub + 50, (t_sub + 50) * 1_000_000, &mut ctx.jsonl)
            .unwrap();
        assert_eq!(ctx.sim.stats.flattens_executed, 0);
        assert_eq!(ctx.sim.ledger.filled_dn, SharesMicro(20 * ONE_SHARE_MICRO));

        // Before arrival (+70ms), ask shrinks to 8sh @ 90c
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::PriceChange {
                    outcome: Outcome::Up,
                    side: OrderSide::Sell,
                    price: MicroUsdc(900_000),
                    size: SharesMicro(8 * ONE_SHARE_MICRO),
                    best_bid: Some(MicroUsdc(880_000)),
                    best_ask: Some(MicroUsdc(900_000)),
                    rx_mono_ns: (t_sub + 70) * 1_000_000,
                    exch_ts_ms: t_sub + 70,
                    epoch: 0,
                },
                t_sub + 70,
                (t_sub + 70) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        // At +90ms arrival: executes ONLY 8sh against the arrival book!
        ctx.sim
            .advance_sim_time(t_sub + 90, (t_sub + 90) * 1_000_000, &mut ctx.jsonl)
            .unwrap();
        assert_eq!(ctx.sim.stats.flattens_executed, 1);
        assert_eq!(ctx.sim.ledger.filled_dn, SharesMicro(12 * ONE_SHARE_MICRO));
        assert!(ctx.sim.pending_flatten.is_none());

        let _ = ctx.shutdown_and_read_jsonl(t_sub + 200);
    }

    #[tokio::test]
    async fn delayed_ack_timing_aligns_feedback_across_0ms_40ms_and_100ms() {
        for latency_ms in [0_u64, 40, 100] {
            let start_ms = 1_700_000_000_000_u64 + latency_ms * 10_000;
            let expiry_ms = start_ms + 300_000;
            let mut ctx = setup_test_actors(
                "ack_align",
                test_market("btc-5m-ack-align", start_ms, expiry_ms),
                50,
                20,
                latency_ms,
            );
            let up_book = test_book(Outcome::Up, 490_000, 510_000, 50, start_ms);
            let dn_book = test_book(Outcome::Down, 490_000, 510_000, 50, start_ms);
            for (outcome, book) in [(Outcome::Up, up_book), (Outcome::Down, dn_book)] {
                ctx.sim
                    .on_poly_event(
                        PolyMarketEvent::BookSnapshot {
                            outcome,
                            book,
                            rx_mono_ns: start_ms * 1_000_000,
                            exch_ts_ms: start_ms,
                            epoch: 0,
                        },
                        start_ms,
                        start_ms * 1_000_000,
                        &mut ctx.jsonl,
                    )
                    .unwrap();
            }
            ctx.sim.on_binance_event(
                BinanceSpotEvent::BookTicker {
                    bid_e8: 9_500_000_000_000,
                    ask_e8: 9_500_100_000_000,
                    bid_qty_e8: 100_000_000,
                    ask_qty_e8: 100_000_000,
                    update_id: 1,
                    rx_mono_ns: start_ms * 1_000_000,
                },
                start_ms,
                start_ms * 1_000_000,
            );

            // Warm up 5 ticks -> submits at +400ms
            for i in 0..5_u64 {
                ctx.step(start_ms + i * 100).await;
            }
            let submitted_at = start_ms + 400;
            if latency_ms == 0 {
                assert!(ctx.sim.pending_feedback.iter().any(|f| matches!(
                    f,
                    RiskFeedback::OnPlaceAck {
                        outcome: Outcome::Up,
                        ..
                    }
                )));
            } else {
                // Before latency elapses, no OnPlaceAck has been pushed!
                assert!(!ctx.sim.pending_feedback.iter().any(|f| matches!(
                    f,
                    RiskFeedback::OnPlaceAck {
                        outcome: Outcome::Up,
                        ..
                    }
                )));
                ctx.sim
                    .advance_sim_time(
                        submitted_at + latency_ms - 1,
                        (submitted_at + latency_ms - 1) * 1_000_000,
                        &mut ctx.jsonl,
                    )
                    .unwrap();
                assert!(!ctx.sim.pending_feedback.iter().any(|f| matches!(
                    f,
                    RiskFeedback::OnPlaceAck {
                        outcome: Outcome::Up,
                        ..
                    }
                )));
                ctx.sim
                    .advance_sim_time(
                        submitted_at + latency_ms,
                        (submitted_at + latency_ms) * 1_000_000,
                        &mut ctx.jsonl,
                    )
                    .unwrap();
                assert!(ctx.sim.pending_feedback.iter().any(|f| matches!(
                    f,
                    RiskFeedback::OnPlaceAck {
                        outcome: Outcome::Up,
                        ..
                    }
                )));
            }
            let _ = ctx.shutdown_and_read_jsonl(submitted_at + latency_ms + 50);
        }
    }

    #[test]
    fn live_event_ordering_sorts_by_rx_mono_ns_and_deterministic_tie_break() {
        let base_ms = 1_700_000_000_000_u64;
        let t0_ns = 1_000_000_000_u64;
        let t1_ns = t0_ns + 5_000_000;
        let t2_ns = t0_ns + 12_000_000;

        let mut events = vec![
            TimedLiveEvent {
                rx_mono_ns: t2_ns,
                priority: LiveEventPriority::Binance,
                source_seq: 1,
                event: LiveIngressEvent::Binance(BinanceSpotEvent::AggTrade {
                    price_e8: 9_000_000_000_000,
                    qty_e8: 100_000_000,
                    is_buyer_maker: true,
                    exch_ts_ms: base_ms + 12,
                    rx_mono_ns: t2_ns,
                }),
            },
            TimedLiveEvent {
                rx_mono_ns: t1_ns,
                priority: LiveEventPriority::Oracle,
                source_seq: 2,
                event: LiveIngressEvent::Oracle(OracleTwapEvent::ChainlinkSpot {
                    spot_e8: 9_000_000_000_000,
                    seq: 1,
                    dropped: 0,
                    exch_ts_ms: base_ms + 5,
                    rx_mono_ns: t1_ns,
                }),
            },
            TimedLiveEvent {
                rx_mono_ns: t1_ns,
                priority: LiveEventPriority::Poly,
                source_seq: 4,
                event: LiveIngressEvent::Poly(PolyMarketEvent::LastTrade {
                    outcome: Outcome::Up,
                    side: OrderSide::Sell,
                    price: MicroUsdc(500_000),
                    size: SharesMicro(5 * ONE_SHARE_MICRO),
                    rx_mono_ns: t1_ns,
                    exch_ts_ms: base_ms + 5,
                    epoch: 0,
                }),
            },
            TimedLiveEvent {
                rx_mono_ns: t1_ns,
                priority: LiveEventPriority::Poly,
                source_seq: 3,
                event: LiveIngressEvent::Poly(PolyMarketEvent::BestBidAsk {
                    outcome: Outcome::Up,
                    best_bid: Some(MicroUsdc(490_000)),
                    best_ask: Some(MicroUsdc(510_000)),
                    rx_mono_ns: t1_ns,
                    exch_ts_ms: base_ms + 5,
                    epoch: 0,
                }),
            },
            TimedLiveEvent {
                rx_mono_ns: t1_ns,
                priority: LiveEventPriority::Health,
                source_seq: 5,
                event: LiveIngressEvent::Health(FeedHealthEvent::Ready {
                    feed: FeedId::PolymarketClob,
                    ts_unix_ms: base_ms + 5,
                    mono_ns: t1_ns,
                }),
            },
        ];

        sort_live_events(&mut events);
        let order: Vec<(&'static str, u64)> = events
            .iter()
            .map(|e| {
                let kind = match e.event {
                    LiveIngressEvent::Health(_) => "health",
                    LiveIngressEvent::Poly(PolyMarketEvent::BestBidAsk { .. }) => "poly_bba",
                    LiveIngressEvent::Poly(PolyMarketEvent::LastTrade { .. }) => "poly_trade",
                    LiveIngressEvent::Binance(_) => "binance",
                    LiveIngressEvent::Oracle(_) => "oracle",
                    LiveIngressEvent::Poly(_) => "poly_other",
                };
                (kind, e.source_seq)
            })
            .collect();

        assert_eq!(
            order,
            vec![
                ("health", 5),
                ("poly_bba", 3),
                ("poly_trade", 4),
                ("oracle", 2),
                ("binance", 1),
            ]
        );
    }

    #[test]
    fn live_event_ordering_detects_out_of_order_without_regressing_sim_clock() {
        let base_adj_ms = 1_700_000_000_000_u64;
        let base_mono_ns = 10_000_000_000_u64;
        let mut last_ns = base_mono_ns + 50_000_000;
        let mut stats = LiveEventOrderingStats::default();

        // Late/out-of-order event at +35ms (15ms behind last_ns) must clamp eff_mono_ns and count OOO
        let (ts_ooo, eff_ooo, is_ooo) = resolve_monotonic_event_time(
            base_mono_ns + 35_000_000,
            &mut last_ns,
            base_adj_ms,
            base_mono_ns,
            &mut stats,
        );
        assert!(is_ooo);
        assert_eq!(ts_ooo, base_adj_ms + 50);
        assert_eq!(eff_ooo, base_mono_ns + 50_000_000);
        assert_eq!(stats.out_of_order_events, 1);
        assert_eq!(stats.max_out_of_order_ns, 15_000_000);

        // Next forward event at +80ms advances sim clock monotonically
        let (ts_fwd, eff_fwd, is_ooo_fwd) = resolve_monotonic_event_time(
            base_mono_ns + 80_000_000,
            &mut last_ns,
            base_adj_ms,
            base_mono_ns,
            &mut stats,
        );
        assert!(!is_ooo_fwd);
        assert_eq!(ts_fwd, base_adj_ms + 80);
        assert_eq!(eff_fwd, base_mono_ns + 80_000_000);
        assert_eq!(last_ns, base_mono_ns + 80_000_000);
        assert_eq!(stats.out_of_order_events, 1);
    }

    #[tokio::test]
    async fn telemetry_emits_entry_gate_all_nine_fields_and_counters() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "telemetry_entry_gate",
            test_market("btc-5m-entry-gate-tel", start_ms, expiry_ms),
            50,
            20,
            0,
        );
        ctx.sim.entry_toxicity = Some(EntryToxicityTracker::new(EntryToxicityConfig {
            spread_threshold_micro: Some(30_000),
            usd_flow_threshold_micro: None,
            flow_window_ms: 5_000,
            cancel_resting: true,
            flat_tol_micro: 0,
        }));

        // Wide spread (40_000 >= 30_000) + adverse sell trade on Up -> activates gate
        let wide_up = test_book(Outcome::Up, 470_000, 510_000, 50, start_ms);
        let normal_dn = test_book(Outcome::Down, 490_000, 500_000, 50, start_ms);
        for (outcome, book) in [(Outcome::Up, wide_up), (Outcome::Down, normal_dn)] {
            ctx.sim
                .on_poly_event(
                    PolyMarketEvent::BookSnapshot {
                        outcome,
                        book,
                        rx_mono_ns: start_ms * 1_000_000,
                        exch_ts_ms: start_ms,
                        epoch: 0,
                    },
                    start_ms,
                    start_ms * 1_000_000,
                    &mut ctx.jsonl,
                )
                .unwrap();
        }
        ctx.sim.on_binance_event(
            BinanceSpotEvent::BookTicker {
                bid_e8: 9_500_000_000_000,
                ask_e8: 9_500_100_000_000,
                bid_qty_e8: 100_000_000,
                ask_qty_e8: 100_000_000,
                update_id: 1,
                rx_mono_ns: start_ms * 1_000_000,
            },
            start_ms,
            start_ms * 1_000_000,
        );
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::LastTrade {
                    outcome: Outcome::Up,
                    side: OrderSide::Sell,
                    price: MicroUsdc(480_000),
                    size: SharesMicro(10 * ONE_SHARE_MICRO),
                    rx_mono_ns: (start_ms + 50) * 1_000_000,
                    exch_ts_ms: start_ms + 50,
                    epoch: 0,
                },
                start_ms + 50,
                (start_ms + 50) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        for i in 0..6_u64 {
            ctx.step(start_ms + 100 + i * 100).await;
        }
        let summary_evals = ctx.sim.stats.entry_gate_evals;
        let summary_activations = ctx.sim.stats.entry_gate_activations;
        let summary_suppressions = ctx.sim.stats.entry_gate_suppressions;
        assert!(summary_evals > 0);
        assert!(summary_activations > 0);
        assert!(summary_suppressions > 0);

        let raw = ctx.shutdown_and_read_jsonl(start_ms + 700);
        let entry_events: Vec<serde_json::Value> = raw
            .lines()
            .filter_map(|l| serde_json::from_str::<serde_json::Value>(l).ok())
            .filter(|v| v.get("event").and_then(|e| e.as_str()) == Some("entry_gate"))
            .collect();
        assert!(!entry_events.is_empty());
        let first_up_active = entry_events
            .iter()
            .find(|v| {
                let p = &v["payload"];
                p["outcome"] == "Up" && p["activated"] == true
            })
            .expect("missing active Up entry_gate event");
        let p = &first_up_active["payload"];
        for key in [
            "evaluated",
            "activated",
            "spread_micro",
            "trailing_signed_flow_micro",
            "eval_ts_ms",
            "outcome",
            "is_flat",
            "entry_suppressed",
            "resting_quote_canceled",
        ] {
            assert!(p.get(key).is_some(), "missing entry_gate field {key}");
        }
        assert_eq!(p["evaluated"], true);
        assert_eq!(p["spread_micro"], 40_000);
        assert!(p["trailing_signed_flow_micro"].as_i64().unwrap() > 0);
        assert_eq!(p["is_flat"], true);
    }

    #[tokio::test]
    async fn telemetry_skips_entry_gate_evaluation_after_epoch_settlement() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "telemetry_post_expiry_gate",
            test_market("btc-5m-post-expiry-gate", start_ms, expiry_ms),
            50,
            20,
            0,
        );
        ctx.sim.entry_toxicity = Some(EntryToxicityTracker::new(EntryToxicityConfig {
            spread_threshold_micro: Some(30_000),
            usd_flow_threshold_micro: None,
            flow_window_ms: 5_000,
            cancel_resting: true,
            flat_tol_micro: 0,
        }));

        let quote_ts = start_ms + 20_000;
        let wide_up = test_book(Outcome::Up, 470_000, 510_000, 50, quote_ts);
        let normal_dn = test_book(Outcome::Down, 490_000, 500_000, 50, quote_ts);
        for (outcome, book) in [(Outcome::Up, wide_up), (Outcome::Down, normal_dn)] {
            ctx.sim
                .on_poly_event(
                    PolyMarketEvent::BookSnapshot {
                        outcome,
                        book,
                        rx_mono_ns: quote_ts * 1_000_000,
                        exch_ts_ms: quote_ts,
                        epoch: 0,
                    },
                    quote_ts,
                    quote_ts * 1_000_000,
                    &mut ctx.jsonl,
                )
                .unwrap();
        }
        ctx.sim.on_binance_event(
            BinanceSpotEvent::BookTicker {
                bid_e8: 9_500_000_000_000,
                ask_e8: 9_500_100_000_000,
                bid_qty_e8: 100_000_000,
                ask_qty_e8: 100_000_000,
                update_id: 1,
                rx_mono_ns: quote_ts * 1_000_000,
            },
            quote_ts,
            quote_ts * 1_000_000,
        );
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::LastTrade {
                    outcome: Outcome::Up,
                    side: OrderSide::Sell,
                    price: MicroUsdc(480_000),
                    size: SharesMicro(10 * ONE_SHARE_MICRO),
                    rx_mono_ns: (quote_ts + 50) * 1_000_000,
                    exch_ts_ms: quote_ts + 50,
                    epoch: 0,
                },
                quote_ts + 50,
                (quote_ts + 50) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        for i in 1..=5_u64 {
            ctx.step(quote_ts + i * 100).await;
        }
        assert!(!ctx.sim.epoch_settled);
        assert_eq!(ctx.sim.stats.entry_gate_evals, 10);
        assert!(ctx.sim.stats.entry_gate_activations > 0);
        assert!(ctx.sim.stats.entry_gate_suppressions > 0);

        // Settle the epoch at expiry_ms -> emits complete window_end and sets epoch_settled = true.
        ctx.step(expiry_ms).await;
        ctx.sim
            .settle_expired_epoch_if_needed(expiry_ms, expiry_ms * 1_000_000, &mut ctx.jsonl)
            .unwrap();
        assert!(ctx.sim.epoch_settled);

        let settled_evals = ctx.sim.stats.entry_gate_evals;
        let settled_acts = ctx.sim.stats.entry_gate_activations;
        let settled_sups = ctx.sim.stats.entry_gate_suppressions;
        let settled_cancels = ctx.sim.stats.entry_gate_cancels;
        let settled_orders = ctx.sim.stats.orders_submitted;
        let settled_fills = ctx.sim.stats.fills_count;
        let settled_pnl = ctx.sim.ledger.realized_pnl_micro;

        // Post-expiry trade + 14 TerminalLockout ticks with two-sided book still cached must not evaluate gate.
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::LastTrade {
                    outcome: Outcome::Up,
                    side: OrderSide::Sell,
                    price: MicroUsdc(480_000),
                    size: SharesMicro(10 * ONE_SHARE_MICRO),
                    rx_mono_ns: (expiry_ms + 50) * 1_000_000,
                    exch_ts_ms: expiry_ms + 50,
                    epoch: 0,
                },
                expiry_ms + 50,
                (expiry_ms + 50) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        for i in 1..=14_u64 {
            ctx.step(expiry_ms + i * 100).await;
        }

        assert_eq!(ctx.sim.stats.entry_gate_evals, settled_evals);
        assert_eq!(ctx.sim.stats.entry_gate_activations, settled_acts);
        assert_eq!(ctx.sim.stats.entry_gate_suppressions, settled_sups);
        assert_eq!(ctx.sim.stats.entry_gate_cancels, settled_cancels);
        assert_eq!(ctx.sim.stats.orders_submitted, settled_orders);
        assert_eq!(ctx.sim.stats.fills_count, settled_fills);
        assert_eq!(ctx.sim.ledger.realized_pnl_micro, settled_pnl);

        let raw = ctx.shutdown_and_read_jsonl(expiry_ms + 1_500);
        let events: Vec<serde_json::Value> = raw
            .lines()
            .filter_map(|l| serde_json::from_str::<serde_json::Value>(l).ok())
            .collect();
        let w_ends: Vec<&serde_json::Value> = events
            .iter()
            .filter(|v| v["event"] == "window_end")
            .collect();
        assert_eq!(w_ends.len(), 1);
        assert_eq!(w_ends[0]["payload"]["complete"], true);

        let sum = events
            .iter()
            .find(|v| v["event"] == "summary")
            .expect("missing summary event");
        assert_eq!(
            w_ends[0]["payload"]["entry_gate_evals"],
            sum["payload"]["entry_gate_evals"]
        );
        assert_eq!(
            w_ends[0]["payload"]["entry_gate_activations"],
            sum["payload"]["entry_gate_activations"]
        );
        assert_eq!(
            w_ends[0]["payload"]["entry_gate_suppressions"],
            sum["payload"]["entry_gate_suppressions"]
        );
        assert_eq!(
            w_ends[0]["payload"]["entry_gate_cancels"],
            sum["payload"]["entry_gate_cancels"]
        );
        assert_eq!(sum["payload"]["entry_gate_evals"], settled_evals);
        assert_eq!(sum["payload"]["reconciliation_diff_micro"], 0);
        // `ctx.step(expiry_ms)` runs right before `settle_expired_epoch_if_needed(expiry_ms)` (matching replay);
        // no `entry_gate` event may be emitted strictly after settlement (`> expiry_ms`).
        assert!(
            events
                .iter()
                .filter(|v| v["event"] == "entry_gate")
                .all(|v| v["ts_unix_ms"].as_u64().unwrap() <= expiry_ms)
        );
    }

    #[tokio::test]
    async fn telemetry_emits_order_lifecycle_partial_fill_unknown_depth_and_flatten_latency() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "telemetry_exec",
            test_market("btc-5m-exec-tel", start_ms, expiry_ms),
            50,
            20,
            40,
        );

        // Missing-book submission increments unknown_depth_submissions
        assert!(
            ctx.sim
                .submit_broker_order(
                    Outcome::Down,
                    MicroUsdc(450_000),
                    SharesMicro(10 * ONE_SHARE_MICRO),
                    start_ms,
                )
                .is_some()
        );
        assert_eq!(ctx.sim.stats.unknown_depth_submissions, 1);

        // Valid 50sh Up book at 48c -> submit via command queue, place_ack at +40ms, partial fill, then delayed cancel_ack
        let up_book = test_book(Outcome::Up, 480_000, 510_000, 5, start_ms + 10);
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Up,
                    book: up_book,
                    rx_mono_ns: (start_ms + 10) * 1_000_000,
                    exch_ts_ms: start_ms + 10,
                    epoch: 0,
                },
                start_ms + 10,
                (start_ms + 10) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        ctx.sim
            .harness
            .routine_tx
            .try_send(ExecutionCommand::SubmitNew {
                outcome: Outcome::Up,
                price: MicroUsdc(480_000),
                size: SharesMicro(20 * ONE_SHARE_MICRO),
            })
            .unwrap();
        ctx.sim
            .execute_commands(
                start_ms + 20,
                (start_ms + 20) * 1_000_000,
                299,
                None,
                &mut ctx.jsonl,
            )
            .unwrap();
        ctx.sim
            .advance_sim_time(start_ms + 65, (start_ms + 65) * 1_000_000, &mut ctx.jsonl)
            .unwrap();
        let up_ord_id = ctx
            .sim
            .broker
            .active_order(Outcome::Up, OrderSide::Buy)
            .unwrap()
            .sim_id;

        // Partial fill: 5sh ahead + 8sh fill = 13sh trade -> 12sh remaining
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::LastTrade {
                    outcome: Outcome::Up,
                    side: OrderSide::Sell,
                    price: MicroUsdc(480_000),
                    size: SharesMicro(13 * ONE_SHARE_MICRO),
                    rx_mono_ns: (start_ms + 70) * 1_000_000,
                    exch_ts_ms: start_ms + 70,
                    epoch: 0,
                },
                start_ms + 70,
                (start_ms + 70) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        assert_eq!(ctx.sim.stats.partial_fills_count, 1);

        // Cancel remaining -> cancel_requested + delayed cancel_ack at +120ms (+40ms cancel latency)
        ctx.sim
            .harness
            .routine_tx
            .try_send(ExecutionCommand::Cancel {
                outcome: Outcome::Up,
                order_id: up_ord_id.to_string(),
                reason: CancelReason::RiskSuppressed,
            })
            .unwrap();
        ctx.sim
            .execute_commands(
                start_ms + 80,
                (start_ms + 80) * 1_000_000,
                299,
                None,
                &mut ctx.jsonl,
            )
            .unwrap();
        ctx.sim
            .advance_sim_time(start_ms + 125, (start_ms + 125) * 1_000_000, &mut ctx.jsonl)
            .unwrap();
        assert_eq!(ctx.sim.stats.cancel_latency_samples, 1);
        assert_eq!(ctx.sim.stats.max_cancel_latency_ms, 40);

        let raw = ctx.shutdown_and_read_jsonl(start_ms + 200);
        let events: Vec<serde_json::Value> = raw
            .lines()
            .filter_map(|l| serde_json::from_str::<serde_json::Value>(l).ok())
            .collect();
        let kinds: Vec<&str> = events
            .iter()
            .filter(|v| v["event"] == "order_lifecycle")
            .filter_map(|v| v["payload"]["event_kind"].as_str())
            .collect();
        assert!(kinds.contains(&"submitted"));
        assert!(kinds.contains(&"place_ack"));
        assert!(kinds.contains(&"cancel_requested"));
        assert!(kinds.contains(&"cancel_ack"));

        let fill_ev = events
            .iter()
            .find(|v| v["event"] == "fill")
            .expect("missing fill event");
        assert_eq!(fill_ev["payload"]["is_partial_fill"], true);
        assert_eq!(
            fill_ev["payload"]["order_original_size_micro"],
            20 * ONE_SHARE_MICRO
        );
        assert_eq!(
            fill_ev["payload"]["order_remaining_size_micro"],
            12 * ONE_SHARE_MICRO
        );
        assert_eq!(fill_ev["payload"]["queue_depth_state"], "known");
        assert_eq!(
            fill_ev["payload"]["volume_ahead_at_submit_micro"],
            5 * ONE_SHARE_MICRO
        );
    }

    #[tokio::test]
    async fn telemetry_separates_realized_from_incomplete_mtm_dust_stranded_and_reconciles_zero() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "telemetry_acct",
            test_market("btc-5m-acct-w1", start_ms, expiry_ms),
            50,
            20,
            0,
        );

        // Window 1: paired merge + 3sh residual dust -> completes at expiry_ms
        let up_book = test_book(Outcome::Up, 900_000, 920_000, 50, start_ms);
        let dn_book = test_book(Outcome::Down, 80_000, 100_000, 50, start_ms);
        for (outcome, book) in [(Outcome::Up, up_book), (Outcome::Down, dn_book)] {
            ctx.sim
                .on_poly_event(
                    PolyMarketEvent::BookSnapshot {
                        outcome,
                        book,
                        rx_mono_ns: start_ms * 1_000_000,
                        exch_ts_ms: start_ms,
                        epoch: 0,
                    },
                    start_ms,
                    start_ms * 1_000_000,
                    &mut ctx.jsonl,
                )
                .unwrap();
        }
        for (sim_id, outcome, price, sh) in [
            (1_u64, Outcome::Up, 450_000_u64, 13_u64),
            (2_u64, Outcome::Down, 450_000_u64, 10_u64),
        ] {
            ctx.sim
                .process_fill(
                    &SimFill {
                        sim_id,
                        outcome,
                        side: OrderSide::Buy,
                        price: MicroUsdc(price),
                        filled_shares: SharesMicro(sh * ONE_SHARE_MICRO),
                        fill_ts_ms: start_ms + 1_000,
                        is_maker: true,
                    },
                    start_ms + 1_000,
                    (start_ms + 1_000) * 1_000_000,
                    &mut ctx.jsonl,
                )
                .unwrap();
        }
        ctx.sim
            .rollover_to_market(
                test_market("btc-5m-acct-w2", expiry_ms, expiry_ms + 300_000),
                expiry_ms,
                expiry_ms * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        // Window 2: 8sh stranded exposure marked against 70c mid, never settled (incomplete!)
        let w2_book = test_book(Outcome::Up, 690_000, 710_000, 50, expiry_ms + 1_000);
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Up,
                    book: w2_book,
                    rx_mono_ns: (expiry_ms + 1_000) * 1_000_000,
                    exch_ts_ms: expiry_ms + 1_000,
                    epoch: 1,
                },
                expiry_ms + 1_000,
                (expiry_ms + 1_000) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        ctx.sim
            .process_fill(
                &SimFill {
                    sim_id: 3,
                    outcome: Outcome::Up,
                    side: OrderSide::Buy,
                    price: MicroUsdc(500_000),
                    filled_shares: SharesMicro(8 * ONE_SHARE_MICRO),
                    fill_ts_ms: expiry_ms + 2_000,
                    is_maker: true,
                },
                expiry_ms + 2_000,
                (expiry_ms + 2_000) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        let realized_before_shutdown = ctx.sim.ledger.realized_pnl_micro;
        let raw = ctx.shutdown_and_read_jsonl(expiry_ms + 5_000);
        let events: Vec<serde_json::Value> = raw
            .lines()
            .filter_map(|l| serde_json::from_str::<serde_json::Value>(l).ok())
            .collect();
        let w_ends: Vec<&serde_json::Value> = events
            .iter()
            .filter(|v| v["event"] == "window_end")
            .collect();
        assert_eq!(w_ends.len(), 2);
        // Window 1 complete: 3sh dust (< 5sh), 0 incomplete MTM
        assert_eq!(w_ends[0]["payload"]["complete"], true);
        assert_eq!(
            w_ends[0]["payload"]["residual_dust_shares_micro"],
            3 * ONE_SHARE_MICRO
        );
        assert_eq!(w_ends[0]["payload"]["residual_stranded_shares_micro"], 0);
        assert_eq!(w_ends[0]["payload"]["incomplete_window_mtm_pnl_micro"], 0);
        // Window 2 incomplete: 8sh stranded (>= 5sh), strictly separated MTM (8 * (0.70 - 0.50) = +1.60 USD)
        assert_eq!(w_ends[1]["payload"]["complete"], false);
        assert_eq!(w_ends[1]["payload"]["residual_dust_shares_micro"], 0);
        assert_eq!(
            w_ends[1]["payload"]["residual_stranded_shares_micro"],
            8 * ONE_SHARE_MICRO
        );
        assert_eq!(
            w_ends[1]["payload"]["incomplete_window_mtm_pnl_micro"],
            1_600_000
        );

        let sum = events
            .iter()
            .find(|v| v["event"] == "summary")
            .expect("missing summary event");
        assert_eq!(
            sum["payload"]["realized_pnl_micro"],
            realized_before_shutdown
        );
        assert_eq!(sum["payload"]["incomplete_window_mtm_pnl_micro"], 1_600_000);
        assert_eq!(sum["payload"]["windows_total"], 2);
        assert_eq!(sum["payload"]["windows_complete"], 1);
        assert_eq!(sum["payload"]["windows_incomplete"], 1);
        assert_eq!(sum["payload"]["reconciliation_diff_micro"], 0);
    }

    #[test]
    fn config_banner_helpers_format_prob_pct_and_price_cap_usd() {
        assert_eq!(fmt_prob_pct(0.8), "80%");
        assert_eq!(fmt_prob_pct(0.725), "72.5%");
        assert_eq!(fmt_price_cap_usd(0.65), "$0.65");
        assert_eq!(fmt_price_cap_usd(0.655), "$0.655");
    }

    #[test]
    fn header_and_config_banner_share_framed_style_and_kv_alignment() {
        let cfg = EngineConfig::from_lookup(|_| Ok(None)).unwrap();
        let hdr = crate::lifecycle_report::format_lifecycle_header(
            Theme::plain(),
            &LifecycleHeaderInfo {
                source_label: "Offline Replay (JSONL)",
                replay_input: Some(Path::new("logs/captures/cap.jsonl")),
                display: LifecycleDisplayMode::Stream,
                verbose_latency: false,
                candidate_gate: None,
                candidate_id: None,
                baseline_config_label: "defaults/env",
                config_hash_short: Some("abcdef123456"),
                v_max_usd: 50,
                base_size: 20,
                latency_ms: Some(40),
                queue_decay: Some("Conservative"),
                fast_forward: None,
                fault: "None",
                kelly_summary: None,
                jsonl_path: Path::new("logs/lifecycle/out.jsonl"),
            },
        );
        let cfg_banner = format_engine_config_banner(Theme::plain(), &cfg);

        let hdr_lines: Vec<&str> = hdr.lines().collect();
        let cfg_lines: Vec<&str> = cfg_banner.lines().collect();
        // Both headers share the exact same top & bottom epoch-style frame rules.
        assert_eq!(hdr_lines[0], Theme::plain().epoch_rule());
        assert_eq!(hdr_lines[2], Theme::plain().epoch_rule());
        assert_eq!(cfg_lines[0], Theme::plain().epoch_rule());
        assert_eq!(cfg_lines[2], Theme::plain().epoch_rule());
        assert!(cfg_lines[1].contains("ACTIVE CONFIG PARAMETERS"));

        // Values in both Header and Active Config Parameters start at the exact same column.
        let expected_val_col = 2 + crate::width::KV_LABEL_WIDTH + 1;
        let run_mode_row = hdr_lines.iter().find(|l| l.contains("Run Mode:")).unwrap();
        let gamma_row = cfg_lines.iter().find(|l| l.contains("Gamma:")).unwrap();
        let inc_var_row = cfg_lines
            .iter()
            .find(|l| l.contains("Include Variance Spread:"))
            .unwrap();
        assert_eq!(run_mode_row.find("Baseline"), Some(expected_val_col));
        assert_eq!(
            gamma_row.find(&cfg.gamma.to_string()),
            Some(expected_val_col)
        );
        assert_eq!(
            inc_var_row.find(&cfg.include_variance_spread.to_string()),
            Some(expected_val_col)
        );

        // No ASCII table pipes in KV rows; formatted values use expected units.
        for row in &cfg_lines[3..] {
            assert!(!row.contains(" | "), "unexpected table pipe in {row}");
            assert!(
                crate::theme::visible_width(row) <= crate::width::TERMINAL_WIDTH,
                "{row}"
            );
        }
        assert!(cfg_banner.contains("80%"), "{cfg_banner}");
        assert!(cfg_banner.contains("$0.65"), "{cfg_banner}");

        let styled_cfg = format_engine_config_banner(Theme::styled(), &cfg);
        assert!(styled_cfg.contains("\x1b[2m"), "missing gray labels");
        assert!(styled_cfg.contains("\x1b[32mtrue"), "missing green true");
        for line in styled_cfg.lines() {
            assert!(
                crate::theme::visible_width(line) <= crate::width::TERMINAL_WIDTH,
                "{}",
                crate::width::strip_ansi(line)
            );
        }
    }

    #[tokio::test]
    async fn cap_order_size_for_leg_respects_exp_leg1_max_notional_and_exempts_real_hedges() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "leg1_notional_cap",
            test_market("btc-5m-leg1-cap", start_ms, expiry_ms),
            50,
            20,
            0,
        );
        ctx.sim.exp_leg1_max_notional_micro = Some(8_000_000);
        let req = SharesMicro::from_raw(20 * ONE_SHARE_MICRO);

        // Flat inventory: $0.40 -> 20sh, $0.50 -> 16sh, $0.62 -> 12sh ($7.44), $0.65 -> 12sh ($7.80).
        assert_eq!(
            ctx.sim
                .cap_order_size_for_leg(Outcome::Up, MicroUsdc(400_000), req),
            Some(SharesMicro::from_raw(20 * ONE_SHARE_MICRO))
        );
        assert_eq!(
            ctx.sim
                .cap_order_size_for_leg(Outcome::Up, MicroUsdc(500_000), req),
            Some(SharesMicro::from_raw(16 * ONE_SHARE_MICRO))
        );
        assert_eq!(
            ctx.sim
                .cap_order_size_for_leg(Outcome::Up, MicroUsdc(620_000), req),
            Some(SharesMicro::from_raw(12 * ONE_SHARE_MICRO))
        );
        assert_eq!(
            ctx.sim
                .cap_order_size_for_leg(Outcome::Up, MicroUsdc(650_000), req),
            Some(SharesMicro::from_raw(12 * ONE_SHARE_MICRO))
        );

        // Opposite dust (0.01sh Down): NOT a real hedge (< 1sh) -> Leg-1 cap still limits Up @ $0.62 to 12sh.
        ctx.sim.ledger.filled_dn = SharesMicro::from_raw(10_000);
        ctx.sim.ledger.cost_basis_dn_micro = 3_800;
        assert_eq!(
            ctx.sim
                .cap_order_size_for_leg(Outcome::Up, MicroUsdc(620_000), req),
            Some(SharesMicro::from_raw(12 * ONE_SHARE_MICRO))
        );

        // Real Leg-2 hedge (12sh Down unhedged): is_real_hedge == true -> Leg-1 cap does not shrink Down->Up hedge.
        ctx.sim.ledger.filled_dn = SharesMicro::from_raw(12 * ONE_SHARE_MICRO);
        ctx.sim.ledger.cost_basis_dn_micro = 6_000_000;
        assert_eq!(
            ctx.sim
                .cap_order_size_for_leg(Outcome::Up, MicroUsdc(750_000), req),
            Some(SharesMicro::from_raw(12 * ONE_SHARE_MICRO))
        );
    }

    #[test]
    fn exp_replay_only_dust_and_leg1_flags_validate_fail_closed() {
        let base_args = |src: LifecycleSourceMode| LifecycleArgs {
            source: src,
            display: LifecycleDisplayMode::Stream,
            verbose_latency: false,
            input: None,
            duration: "10s".to_string(),
            allow_mid_window: false,
            fast_forward: true,
            fault: CliFaultMode::None,
            v_max: 50,
            base_size: 20,
            latency_ms: 40,
            queue_decay: paper_sim::QueueDecayPolicy::Conservative,
            math: crate::MathOverrides::default(),
            kelly: crate::KellyCliArgs::default(),
            pinning: CorePinning::default(),
            exp_entry_toxic_spread_micro: Some(30_000),
            exp_entry_toxic_usd_flow_micro: None,
            exp_entry_toxic_flow_window_ms: 5_000,
            exp_entry_toxic_mode: ExpEntryToxicMode::AdmitCancel,
            exp_entry_toxic_flat_tol_micro: 1_000_000,
            exp_leg1_max_notional_micro: None,
            exp_leg2_profit_cross_min_edge_micro: None,
            exp_leg2_profit_cross_mode: risk_lifecycle::ProfitableCrossMode::OnCrossesBook,
            exp_leg2_profit_cross_max_tau_secs: None,
            candidate_id: None,
            jsonl: temp_jsonl_path("exp_flags_guard"),
        };

        for src in [LifecycleSourceMode::Live, LifecycleSourceMode::SimEpoch] {
            let err = run(base_args(src)).unwrap_err();
            assert!(err.to_string().contains("replay-only"), "err={err}");

            let mut leg1_args = base_args(src);
            leg1_args.exp_entry_toxic_spread_micro = None;
            leg1_args.exp_entry_toxic_flat_tol_micro = 0;
            leg1_args.exp_leg1_max_notional_micro = Some(8_000_000);
            let err2 = run(leg1_args).unwrap_err();
            assert!(err2.to_string().contains("replay-only"), "err2={err2}");
        }

        // flat_tol_micro > 0 without spread_micro must fail closed even on Replay.
        let mut no_spread = base_args(LifecycleSourceMode::Replay);
        no_spread.exp_entry_toxic_spread_micro = None;
        let err3 = run(no_spread).unwrap_err();
        assert!(
            err3.to_string()
                .contains("requires `--exp-entry-toxic-spread-micro`"),
            "err3={err3}"
        );

        // Hard replay-only guard + zero threshold guard for `--exp-entry-toxic-usd-flow-micro`.
        for src in [LifecycleSourceMode::Live, LifecycleSourceMode::SimEpoch] {
            let mut usd_non_replay = base_args(src);
            usd_non_replay.exp_entry_toxic_spread_micro = None;
            usd_non_replay.exp_entry_toxic_flat_tol_micro = 0;
            usd_non_replay.exp_entry_toxic_usd_flow_micro = Some(100_000_000);
            let err_usd = run(usd_non_replay).unwrap_err();
            assert!(err_usd.to_string().contains("replay-only"), "err={err_usd}");
        }
        let mut zero_usd = base_args(LifecycleSourceMode::Replay);
        zero_usd.exp_entry_toxic_spread_micro = None;
        zero_usd.exp_entry_toxic_flat_tol_micro = 0;
        zero_usd.exp_entry_toxic_usd_flow_micro = Some(0);
        let err_zero_usd = run(zero_usd).unwrap_err();
        assert!(
            err_zero_usd.to_string().contains("must be > 0"),
            "err={err_zero_usd}"
        );

        // leg1_max_notional_micro == 0 must fail closed even on Replay.
        let mut zero_cap = base_args(LifecycleSourceMode::Replay);
        zero_cap.exp_entry_toxic_flat_tol_micro = 0;
        zero_cap.exp_leg1_max_notional_micro = Some(0);
        let err4 = run(zero_cap).unwrap_err();
        assert!(err4.to_string().contains("must be > 0"), "err4={err4}");

        // leg2_profit_cross flags must reject non-replay modes, out-of-range edges, and mode without edge.
        for src in [LifecycleSourceMode::Live, LifecycleSourceMode::SimEpoch] {
            let mut px_non_replay = base_args(src);
            px_non_replay.exp_entry_toxic_spread_micro = None;
            px_non_replay.exp_entry_toxic_flat_tol_micro = 0;
            px_non_replay.exp_leg2_profit_cross_min_edge_micro = Some(20_000);
            let err5 = run(px_non_replay).unwrap_err();
            assert!(err5.to_string().contains("replay-only"), "err5={err5}");
        }

        for bad_edge in [0_u64, 1_000_000_u64] {
            let mut px_bad_edge = base_args(LifecycleSourceMode::Replay);
            px_bad_edge.exp_entry_toxic_spread_micro = None;
            px_bad_edge.exp_entry_toxic_flat_tol_micro = 0;
            px_bad_edge.exp_leg2_profit_cross_min_edge_micro = Some(bad_edge);
            let err6 = run(px_bad_edge).unwrap_err();
            assert!(
                err6.to_string().contains("must be in (0, 1_000_000)"),
                "err6={err6}"
            );
        }

        let mut px_mode_only = base_args(LifecycleSourceMode::Replay);
        px_mode_only.exp_entry_toxic_spread_micro = None;
        px_mode_only.exp_entry_toxic_flat_tol_micro = 0;
        px_mode_only.exp_leg2_profit_cross_mode = risk_lifecycle::ProfitableCrossMode::Always;
        let err7 = run(px_mode_only).unwrap_err();
        assert!(
            err7.to_string()
                .contains("requires `--exp-leg2-profit-cross-min-edge-micro`"),
            "err7={err7}"
        );

        let mut px_tau_only = base_args(LifecycleSourceMode::Replay);
        px_tau_only.exp_entry_toxic_spread_micro = None;
        px_tau_only.exp_entry_toxic_flat_tol_micro = 0;
        px_tau_only.exp_leg2_profit_cross_max_tau_secs = Some(90);
        let err8 = run(px_tau_only).unwrap_err();
        assert!(
            err8.to_string()
                .contains("requires `--exp-leg2-profit-cross-min-edge-micro`"),
            "err8={err8}"
        );

        for bad_tau in [0_u64, 301_u64] {
            let mut px_bad_tau = base_args(LifecycleSourceMode::Replay);
            px_bad_tau.exp_entry_toxic_spread_micro = None;
            px_bad_tau.exp_entry_toxic_flat_tol_micro = 0;
            px_bad_tau.exp_leg2_profit_cross_min_edge_micro = Some(20_000);
            px_bad_tau.exp_leg2_profit_cross_max_tau_secs = Some(bad_tau);
            let err9 = run(px_bad_tau).unwrap_err();
            assert!(
                err9.to_string().contains("must be in 1..=300"),
                "err9={err9}"
            );
        }

        let mut px_slow = base_args(LifecycleSourceMode::Replay);
        px_slow.exp_entry_toxic_spread_micro = None;
        px_slow.exp_entry_toxic_flat_tol_micro = 0;
        px_slow.exp_leg2_profit_cross_min_edge_micro = Some(20_000);
        px_slow.latency_ms = 1_000;
        let err10 = run(px_slow).unwrap_err();
        assert!(
            err10.to_string().contains("requires `--latency-ms` < 1000"),
            "err10={err10}"
        );
    }

    #[test]
    fn profitable_cross_canceled_before_due_records_attempt_and_unfilled() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "px_eof_cancel",
            test_market("btc-5m-px-eof-cancel", start_ms, expiry_ms),
            50,
            20,
            40,
        );
        ctx.sim
            .process_fill(
                &SimFill {
                    sim_id: 1,
                    outcome: Outcome::Up,
                    side: OrderSide::Buy,
                    price: MicroUsdc(350_000),
                    filled_shares: SharesMicro(20 * ONE_SHARE_MICRO),
                    fill_ts_ms: start_ms + 1_000,
                    is_maker: true,
                },
                start_ms + 1_000,
                (start_ms + 1_000) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();
        ctx.sim
            .harness
            .priority_tx
            .try_send(ExecutionCommand::ExecuteFlattenFak {
                outcome: Outcome::Down,
                price: MicroUsdc(560_000),
                size: SharesMicro(20 * ONE_SHARE_MICRO),
                reason: "ProfitableCrossHedge(mode=on-crosses-book,edge=77700,avg1=350000,ask=560000,fee=12300)".to_string(),
            })
            .unwrap();
        ctx.sim
            .execute_commands(
                start_ms + 1_010,
                (start_ms + 1_010) * 1_000_000,
                10,
                None,
                &mut ctx.jsonl,
            )
            .unwrap();
        assert!(ctx.sim.pending_flatten.is_some());

        ctx.sim
            .cancel_pending_flatten_unfilled(
                start_ms + 1_020,
                (start_ms + 1_020) * 1_000_000,
                "Epoch expired with pending FAK flatten in flight",
                &mut ctx.jsonl,
            )
            .unwrap();

        assert!(ctx.sim.pending_flatten.is_none());
        assert_eq!(ctx.sim.stats.profit_cross_attempts, 1);
        assert_eq!(ctx.sim.stats.profit_cross_filled, 0);
        assert_eq!(ctx.sim.stats.profit_cross_unfilled, 1);
        assert_eq!(ctx.sim.stats.flatten_attempts, 0);
        assert_eq!(ctx.sim.stats.flatten_failures, 0);
    }

    #[test]
    fn execute_due_flatten_clamps_directionally_when_inventory_flips_mid_flight() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "px_flip_clamp",
            test_market("btc-5m-px-flip", start_ms, expiry_ms),
            50,
            20,
            40,
        );

        let book_dn = FixedBook::<10>::try_from_slices(
            Outcome::Down,
            &[BookLevel {
                price: MicroUsdc(550_000),
                size: SharesMicro(50 * ONE_SHARE_MICRO),
            }],
            &[BookLevel {
                price: MicroUsdc(560_000),
                size: SharesMicro(50 * ONE_SHARE_MICRO),
            }],
            start_ms * 1_000_000,
            start_ms,
        )
        .unwrap();
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Down,
                    book: book_dn,
                    rx_mono_ns: start_ms * 1_000_000,
                    exch_ts_ms: start_ms,
                    epoch: 0,
                },
                start_ms,
                start_ms * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        // Initially UP=20, DN=0 -> dispatch Buy Down 20sh.
        ctx.sim
            .process_fill(
                &SimFill {
                    sim_id: 1,
                    outcome: Outcome::Up,
                    side: OrderSide::Buy,
                    price: MicroUsdc(350_000),
                    filled_shares: SharesMicro(20 * ONE_SHARE_MICRO),
                    fill_ts_ms: start_ms + 1_000,
                    is_maker: true,
                },
                start_ms + 1_000,
                (start_ms + 1_000) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        ctx.sim
            .harness
            .priority_tx
            .try_send(ExecutionCommand::ExecuteFlattenFak {
                outcome: Outcome::Down,
                price: MicroUsdc(560_000),
                size: SharesMicro(20 * ONE_SHARE_MICRO),
                reason: "ProfitableCrossHedge(mode=on-crosses-book,edge=77700,avg1=350000,ask=560000,fee=12300)".to_string(),
            })
            .unwrap();

        // Execute commands at t=start_ms+1_010 (queues PendingFlattenFak for t=1_010+90=1_100).
        ctx.sim
            .execute_commands(
                start_ms + 1_010,
                (start_ms + 1_010) * 1_000_000,
                10,
                None,
                &mut ctx.jsonl,
            )
            .unwrap();
        assert!(ctx.sim.pending_flatten.is_some());

        // Mid-flight resting fill on DN flips inventory to UP=20, DN=25 (20 merged, net DN=5).
        ctx.sim
            .process_fill(
                &SimFill {
                    sim_id: 2,
                    outcome: Outcome::Down,
                    side: OrderSide::Buy,
                    price: MicroUsdc(550_000),
                    filled_shares: SharesMicro(25 * ONE_SHARE_MICRO),
                    fill_ts_ms: start_ms + 1_020,
                    is_maker: true,
                },
                start_ms + 1_020,
                (start_ms + 1_020) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        // Arrival at t=start_ms+1_100 (90ms later) must clamp Buy Down to 0 (not buy 5 more DN!).
        ctx.sim
            .execute_commands(
                start_ms + 1_100,
                (start_ms + 1_100) * 1_000_000,
                11,
                None,
                &mut ctx.jsonl,
            )
            .unwrap();

        assert_eq!(ctx.sim.ledger.filled_up, SharesMicro::ZERO);
        assert_eq!(ctx.sim.ledger.filled_dn, SharesMicro(5 * ONE_SHARE_MICRO));
        assert_eq!(ctx.sim.stats.profit_cross_attempts, 1);
        assert_eq!(ctx.sim.stats.profit_cross_filled, 0);
        assert_eq!(ctx.sim.stats.profit_cross_unfilled, 1);
        assert!(
            !ctx.sim
                .pending_feedback
                .iter()
                .any(|f| matches!(f, RiskFeedback::ProfitCrossUnfilled { .. }))
        );
        assert!(ctx.sim.pending_flatten.is_none());
    }

    #[test]
    fn profitable_cross_fak_fill_uses_separate_telemetry_and_profit_cross_provenance() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "px_fill",
            test_market("btc-5m-px-fill", start_ms, expiry_ms),
            50,
            20,
            0,
        );

        let book_dn = FixedBook::<10>::try_from_slices(
            Outcome::Down,
            &[BookLevel {
                price: MicroUsdc(550_000),
                size: SharesMicro(50 * ONE_SHARE_MICRO),
            }],
            &[BookLevel {
                price: MicroUsdc(560_000),
                size: SharesMicro(50 * ONE_SHARE_MICRO),
            }],
            start_ms * 1_000_000,
            start_ms,
        )
        .unwrap();
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Down,
                    book: book_dn,
                    rx_mono_ns: start_ms * 1_000_000,
                    exch_ts_ms: start_ms,
                    epoch: 0,
                },
                start_ms,
                start_ms * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        ctx.sim
            .process_fill(
                &SimFill {
                    sim_id: 1,
                    outcome: Outcome::Up,
                    side: OrderSide::Buy,
                    price: MicroUsdc(350_000),
                    filled_shares: SharesMicro(20 * ONE_SHARE_MICRO),
                    fill_ts_ms: start_ms + 1_000,
                    is_maker: true,
                },
                start_ms + 1_000,
                (start_ms + 1_000) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        ctx.sim
            .harness
            .priority_tx
            .try_send(ExecutionCommand::ExecuteFlattenFak {
                outcome: Outcome::Down,
                price: MicroUsdc(560_000),
                size: SharesMicro(20 * ONE_SHARE_MICRO),
                reason: "ProfitableCrossHedge(mode=on-crosses-book,edge=77700,avg1=350000,ask=560000,fee=12300)".to_string(),
            })
            .unwrap();

        ctx.sim
            .execute_commands(
                start_ms + 1_100,
                (start_ms + 1_100) * 1_000_000,
                10,
                None,
                &mut ctx.jsonl,
            )
            .unwrap();

        assert_eq!(ctx.sim.stats.profit_cross_attempts, 1);
        assert_eq!(ctx.sim.stats.profit_cross_filled, 1);
        assert_eq!(ctx.sim.stats.profit_cross_unfilled, 0);
        assert_eq!(
            ctx.sim.stats.profit_cross_shares_filled_micro,
            20 * ONE_SHARE_MICRO
        );
        // Emergency flatten counters must remain completely isolated.
        assert_eq!(ctx.sim.stats.flatten_attempts, 0);
        assert_eq!(ctx.sim.stats.flattens_executed, 0);
        assert_eq!(ctx.sim.stats.flatten_failures, 0);
        assert!(ctx.sim.ledger.fees_paid_micro > 0);

        let log_contents = ctx.shutdown_and_read_jsonl(start_ms + 2_000);
        assert!(log_contents.contains("\"source\":\"profit_cross\""));
    }

    #[test]
    fn profitable_cross_fak_unfilled_arms_cooldown_without_incrementing_emergency_failures() {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let mut ctx = setup_test_actors(
            "px_unfilled",
            test_market("btc-5m-px-unfilled", start_ms, expiry_ms),
            50,
            20,
            0,
        );

        // Book has ask at $0.70, while FAK limit is $0.56 -> unfilled!
        let book_dn = FixedBook::<10>::try_from_slices(
            Outcome::Down,
            &[BookLevel {
                price: MicroUsdc(690_000),
                size: SharesMicro(50 * ONE_SHARE_MICRO),
            }],
            &[BookLevel {
                price: MicroUsdc(700_000),
                size: SharesMicro(50 * ONE_SHARE_MICRO),
            }],
            start_ms * 1_000_000,
            start_ms,
        )
        .unwrap();
        ctx.sim
            .on_poly_event(
                PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Down,
                    book: book_dn,
                    rx_mono_ns: start_ms * 1_000_000,
                    exch_ts_ms: start_ms,
                    epoch: 0,
                },
                start_ms,
                start_ms * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        ctx.sim
            .process_fill(
                &SimFill {
                    sim_id: 1,
                    outcome: Outcome::Up,
                    side: OrderSide::Buy,
                    price: MicroUsdc(350_000),
                    filled_shares: SharesMicro(20 * ONE_SHARE_MICRO),
                    fill_ts_ms: start_ms + 1_000,
                    is_maker: true,
                },
                start_ms + 1_000,
                (start_ms + 1_000) * 1_000_000,
                &mut ctx.jsonl,
            )
            .unwrap();

        ctx.sim
            .harness
            .priority_tx
            .try_send(ExecutionCommand::ExecuteFlattenFak {
                outcome: Outcome::Down,
                price: MicroUsdc(560_000),
                size: SharesMicro(20 * ONE_SHARE_MICRO),
                reason: "ProfitableCrossHedge(mode=on-crosses-book,edge=77700,avg1=350000,ask=560000,fee=12300)".to_string(),
            })
            .unwrap();

        ctx.sim
            .execute_commands(
                start_ms + 1_100,
                (start_ms + 1_100) * 1_000_000,
                10,
                None,
                &mut ctx.jsonl,
            )
            .unwrap();

        assert_eq!(ctx.sim.stats.profit_cross_attempts, 1);
        assert_eq!(ctx.sim.stats.profit_cross_filled, 0);
        assert_eq!(ctx.sim.stats.profit_cross_unfilled, 1);
        assert_eq!(ctx.sim.stats.flatten_attempts, 0);
        assert_eq!(ctx.sim.stats.flatten_failures, 0);
        assert!(ctx.sim.pending_feedback.iter().any(|f| matches!(
            f,
            RiskFeedback::ProfitCrossUnfilled { now_ms } if *now_ms == start_ms + 1_100
        )));
    }

    fn write_single_window_tail_fixture(path: &Path, tail_gap_ms: u64) {
        let start_ms = 1_700_000_000_000_u64;
        let expiry_ms = start_ms + 300_000;
        let end_ms = expiry_ms - tail_gap_ms;
        let base_mono = 10_000_000_000_u64;
        let desc = test_market("btc-5m-eof-tail", start_ms, expiry_ms);
        let mut writer = JsonlWriter::create(path).unwrap();
        writer
            .write_event(start_ms, base_mono, "market_discovered", &desc)
            .unwrap();
        writer
            .write_event(
                start_ms + 5,
                base_mono + 5_000_000,
                "binance_tick",
                &BinanceSpotEvent::BookTicker {
                    bid_e8: 9_000_000_000_000,
                    ask_e8: 9_000_100_000_000,
                    bid_qty_e8: 100_000_000,
                    ask_qty_e8: 100_000_000,
                    update_id: 1,
                    rx_mono_ns: base_mono + 5_000_000,
                },
            )
            .unwrap();
        // Terminal one-sided book: UP 99c bid / empty ask; DN empty bid / empty ask (`--`).
        let up_book = FixedBook::<10>::try_from_slices(
            Outcome::Up,
            &[BookLevel {
                price: MicroUsdc(990_000),
                size: SharesMicro(100 * ONE_SHARE_MICRO),
            }],
            &[],
            base_mono + (end_ms - start_ms) * 1_000_000,
            end_ms,
        )
        .unwrap();
        let dn_book = FixedBook::<10>::empty(Outcome::Down);
        writer
            .write_event(
                end_ms,
                base_mono + (end_ms - start_ms) * 1_000_000,
                "poly_book",
                &PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Up,
                    book: up_book,
                    rx_mono_ns: base_mono + (end_ms - start_ms) * 1_000_000,
                    exch_ts_ms: end_ms,
                    epoch: 0,
                },
            )
            .unwrap();
        writer
            .write_event(
                end_ms,
                base_mono + (end_ms - start_ms) * 1_000_000,
                "poly_book",
                &PolyMarketEvent::BookSnapshot {
                    outcome: Outcome::Down,
                    book: dn_book,
                    rx_mono_ns: base_mono + (end_ms - start_ms) * 1_000_000,
                    exch_ts_ms: end_ms,
                    epoch: 0,
                },
            )
            .unwrap();
        writer.close().unwrap();
    }

    #[test]
    fn replay_eof_settles_near_expiry_window_with_one_sided_terminal_book() {
        let fixture = temp_jsonl_path("eof_settle_near_expiry_in");
        let out = temp_jsonl_path("eof_settle_near_expiry_out");
        write_single_window_tail_fixture(&fixture, 100);

        run(LifecycleArgs {
            source: LifecycleSourceMode::Replay,
            display: LifecycleDisplayMode::Raw,
            verbose_latency: false,
            input: Some(fixture.clone()),
            duration: "10s".to_string(),
            allow_mid_window: false,
            fast_forward: true,
            fault: CliFaultMode::None,
            v_max: 50,
            base_size: 20,
            latency_ms: 40,
            queue_decay: paper_sim::QueueDecayPolicy::Conservative,
            math: crate::MathOverrides::default(),
            kelly: crate::KellyCliArgs::default(),
            pinning: CorePinning::default(),
            exp_entry_toxic_spread_micro: None,
            exp_entry_toxic_usd_flow_micro: None,
            exp_entry_toxic_flow_window_ms: 5_000,
            exp_entry_toxic_mode: ExpEntryToxicMode::Admit,
            exp_entry_toxic_flat_tol_micro: 0,
            exp_leg1_max_notional_micro: None,
            exp_leg2_profit_cross_min_edge_micro: None,
            exp_leg2_profit_cross_mode: risk_lifecycle::ProfitableCrossMode::OnCrossesBook,
            exp_leg2_profit_cross_max_tau_secs: None,
            candidate_id: None,
            jsonl: out.clone(),
        })
        .unwrap();

        let contents = std::fs::read_to_string(&out).unwrap();
        let events: Vec<serde_json::Value> = contents
            .lines()
            .filter_map(|l| serde_json::from_str::<serde_json::Value>(l).ok())
            .collect();
        let w_end = events
            .iter()
            .find(|v| v["event"] == "window_end")
            .expect("missing window_end");
        assert_eq!(w_end["payload"]["complete"], true);
        assert_eq!(w_end["payload"]["winning_outcome"], "Up");

        let sum = events
            .iter()
            .find(|v| v["event"] == "summary")
            .expect("missing summary");
        assert_eq!(sum["payload"]["windows_complete"], 1);
        assert_eq!(sum["payload"]["windows_incomplete"], 0);
        assert!(sum["mono_ns"].as_u64().unwrap() >= w_end["mono_ns"].as_u64().unwrap());

        let _ = std::fs::remove_file(&fixture);
        let _ = std::fs::remove_file(&out);
        let _ = std::fs::remove_file(manifest_path_for_jsonl(&out));
        let _ = std::fs::remove_file(finalization_path_for_jsonl(&out));
    }

    #[test]
    fn replay_eof_keeps_early_truncated_window_incomplete() {
        let fixture = temp_jsonl_path("eof_early_trunc_in");
        let out = temp_jsonl_path("eof_early_trunc_out");
        write_single_window_tail_fixture(&fixture, 10_000);

        run(LifecycleArgs {
            source: LifecycleSourceMode::Replay,
            display: LifecycleDisplayMode::Raw,
            verbose_latency: false,
            input: Some(fixture.clone()),
            duration: "10s".to_string(),
            allow_mid_window: false,
            fast_forward: true,
            fault: CliFaultMode::None,
            v_max: 50,
            base_size: 20,
            latency_ms: 40,
            queue_decay: paper_sim::QueueDecayPolicy::Conservative,
            math: crate::MathOverrides::default(),
            kelly: crate::KellyCliArgs::default(),
            pinning: CorePinning::default(),
            exp_entry_toxic_spread_micro: None,
            exp_entry_toxic_usd_flow_micro: None,
            exp_entry_toxic_flow_window_ms: 5_000,
            exp_entry_toxic_mode: ExpEntryToxicMode::Admit,
            exp_entry_toxic_flat_tol_micro: 0,
            exp_leg1_max_notional_micro: None,
            exp_leg2_profit_cross_min_edge_micro: None,
            exp_leg2_profit_cross_mode: risk_lifecycle::ProfitableCrossMode::OnCrossesBook,
            exp_leg2_profit_cross_max_tau_secs: None,
            candidate_id: None,
            jsonl: out.clone(),
        })
        .unwrap();

        let contents = std::fs::read_to_string(&out).unwrap();
        let events: Vec<serde_json::Value> = contents
            .lines()
            .filter_map(|l| serde_json::from_str::<serde_json::Value>(l).ok())
            .collect();
        let w_end = events
            .iter()
            .find(|v| v["event"] == "window_end")
            .expect("missing window_end");
        assert_eq!(w_end["payload"]["complete"], false);
        assert!(w_end["payload"]["winning_outcome"].is_null());

        let sum = events
            .iter()
            .find(|v| v["event"] == "summary")
            .expect("missing summary");
        assert_eq!(sum["payload"]["windows_complete"], 0);
        assert_eq!(sum["payload"]["windows_incomplete"], 1);

        let _ = std::fs::remove_file(&fixture);
        let _ = std::fs::remove_file(&out);
        let _ = std::fs::remove_file(manifest_path_for_jsonl(&out));
        let _ = std::fs::remove_file(finalization_path_for_jsonl(&out));
    }

    #[test]
    fn kelly_cap_order_size_scales_above_static_base_and_halts_fresh_entries() {
        let desc = MarketDescriptor {
            condition_id: "0x01".to_string(),
            slug: "btc-updown-5m-kelly-test".to_string(),
            question: "Kelly test".to_string(),
            version: core_types::ProtocolVersion::PolyV2,
            neg_risk: false,
            asset_id_up: "1".to_string(),
            asset_id_dn: "2".to_string(),
            tick_size_micro: MicroUsdc(10_000),
            min_order_size_micro: SharesMicro::from_raw(5 * ONE_SHARE_MICRO),
            taker_delay_ms: 50,
            fee_schedule: FeeSchedule::btc_5m_default(),
            start_ts_ms: 1_700_000_000_000,
            expiry_ts_ms: 1_700_000_300_000,
            strike_price_usd: None,
        };
        let (harness, priority_rx, routine_rx) = ActorPipelineHarness::new(16, 16);
        let mut cfg =
            risk_lifecycle::KellyConfig::for_bankroll(MicroUsdc(1_000 * ONE_DOLLAR_MICRO));
        cfg.warmup_f_eff = 1.0; // V_max = $250, slice = $50
        let sizer = KellySizer::new(cfg).unwrap();
        let sim = LivePaperSimulator::new(
            desc,
            None,
            FifoBrokerConfig::default(),
            MicroUsdc(50_000_000),
            20, // static base=20sh must not clip Kelly's 83sh @ $0.60
            Some(0.80),
            Some(0.65),
            None,
            true,
            None,
            LifecycleDisplayMode::Stream,
            false,
            harness,
            priority_rx,
            routine_rx,
        )
        .unwrap()
        .with_kelly(sizer, None);

        // At $0.60 with V_max=$250, slice=$50 -> 83 shares (above static 20sh)
        let capped = sim
            .cap_order_size_for_leg(
                Outcome::Up,
                MicroUsdc(600_000),
                SharesMicro::from_raw(100 * ONE_SHARE_MICRO),
            )
            .unwrap();
        assert_eq!(capped, SharesMicro::from_raw(83 * ONE_SHARE_MICRO));

        // Apply an actual halted Kelly snapshot (26% drawdown): v_max stays at exposure_v_max_micro,
        // fresh entries are blocked, and a 10-share reducing DOWN order at $0.45 is accepted.
        let mut halted_sim = sim;
        let mut ks_for_halt = KellySizer::new(risk_lifecycle::KellyConfig::for_bankroll(
            MicroUsdc(1_000_000_000),
        ))
        .unwrap();
        let active_v = ks_for_halt.snapshot().v_max_micro;
        let halted_snap = ks_for_halt.record_window_outcome(-260_000_000, 1, active_v);
        assert!(halted_snap.halted);
        halted_sim.apply_kelly_snapshot(&halted_snap);
        assert!(
            halted_sim
                .cap_order_size_for_leg(
                    Outcome::Up,
                    MicroUsdc(500_000),
                    SharesMicro::from_raw(10 * ONE_SHARE_MICRO),
                )
                .is_none()
        );
        halted_sim.ledger.filled_up = SharesMicro::from_raw(10 * ONE_SHARE_MICRO);
        halted_sim.ledger.cost_basis_up_micro = 5_000_000;
        let hedge = halted_sim
            .cap_order_size_for_leg(
                Outcome::Down,
                MicroUsdc(450_000),
                SharesMicro::from_raw(10 * ONE_SHARE_MICRO),
            )
            .unwrap();
        assert_eq!(hedge, SharesMicro::from_raw(10 * ONE_SHARE_MICRO));
    }

    #[test]
    fn validate_lifecycle_args_rejects_kelly_state_overlaps_and_sim_epoch() {
        let jsonl = std::path::Path::new("logs/test_out.jsonl");
        let input = std::path::Path::new("logs/cap.jsonl");
        assert!(
            validate_kelly_state_paths(
                std::path::Path::new("logs/kelly_state.json"),
                true,
                jsonl,
                None,
            )
            .is_err()
        );

        for bad_state in [
            "logs/test_out.jsonl",
            "logs/test_out.manifest.json",
            "logs/test_out.finalization.json",
            "logs/cap.jsonl",
        ] {
            assert!(
                validate_kelly_state_paths(
                    std::path::Path::new(bad_state),
                    false,
                    jsonl,
                    Some(input),
                )
                .is_err()
            );
        }

        assert!(
            validate_kelly_state_paths(
                std::path::Path::new("logs/separate_kelly_state.json"),
                false,
                jsonl,
                Some(input),
            )
            .is_ok()
        );
    }
}
