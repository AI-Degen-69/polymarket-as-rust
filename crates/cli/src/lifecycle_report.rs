use std::path::Path;

use core_types::{
    JsonlWriter, LatencySummary, MICRO_SCALE, MicroUsdc, OrderSide, Outcome, SharesMicro,
};
use math_engine::{QuoteOutput, SuppressionReason};
use paper_sim::{MergeEvent, SimFill};
use risk_lifecycle::{
    BreakerReason, BreakerStatus, CancelReason, EpochPhase, OrderAction, RiskActorTrace, RiskTier,
};
use serde::Serialize;

use crate::theme::{self, Badge, Theme};
use crate::width::{
    EPOCH_LABEL_WIDTH, EVENT_BADGE_WIDTH, KV_LABEL_WIDTH, LATENCY_VALUE_WIDTH, LEG_WIDTH,
    PHASE_BADGE_WIDTH, STATUS_WIDTH, SUMMARY_LABEL_WIDTH, SUMMARY_VALUE_WIDTH, TERMINAL_WIDTH,
    TIER_BADGE_WIDTH,
};
use crate::window_gate::format_utc_hms;

pub(crate) const PRICING_BUDGET_US: u64 = 25;
pub(crate) const RISK_BUDGET_US: u64 = 10;
pub(crate) const TOTAL_BUDGET_US: u64 = 100;
pub(crate) const DEFAULT_HEARTBEAT_SECS: u64 = 15;
pub(crate) const DEFAULT_HEARTBEAT_MS: u64 = DEFAULT_HEARTBEAT_SECS * 1_000;

/// Nominal latency rows are reported as a health check at most this often.
const LATENCY_PERIOD_MS: u64 = 10_000;
/// Minor latency breaches (`<= 2x` budget) share a cooldown so Windows timer jitter does not spam.
const LATENCY_MINOR_BREACH_COOLDOWN_MS: u64 = 5_000;

/// Content of the middle badge column: epoch phase, or any other badge such as `[MAKER]`.
#[derive(Debug, Clone, Copy)]
enum MidColumn {
    Phase(EpochPhase),
    Badge(Badge),
}

/// Builds the canonical prefix shared by every stream row: `HH:MM:SSZ T-NNNs [EVENT] [MID] [TIER] `.
/// Missing badges leave their column blank so positions never shift.
fn row_prefix(
    t: Theme,
    utc: &str,
    tau_secs: u64,
    event: Option<Badge>,
    mid: Option<MidColumn>,
    tier: Option<RiskTier>,
) -> String {
    let event = event.map_or_else(
        || " ".repeat(EVENT_BADGE_WIDTH),
        |kind| theme::pad_visible_right(&t.badge(kind), EVENT_BADGE_WIDTH),
    );
    let mid = mid.map_or_else(
        || " ".repeat(PHASE_BADGE_WIDTH),
        |mid| match mid {
            MidColumn::Phase(phase) => t.phase_badge(phase),
            MidColumn::Badge(kind) => theme::pad_visible_right(&t.badge(kind), PHASE_BADGE_WIDTH),
        },
    );
    let tier = tier.map_or_else(|| " ".repeat(TIER_BADGE_WIDTH), |tier| t.tier_badge(tier));
    format!("{} T-{:03}s {event}{mid} {tier} ", t.muted(utc), tau_secs)
}

/// Terminal output mode for `poly-as lifecycle`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum LifecycleDisplayMode {
    Stream,
    Raw,
}

/// Statistics gathered during the lifecycle evaluation run.
#[derive(Debug)]
pub(crate) struct LifecycleReportStats {
    pub(crate) ticks_evaluated: usize,
    pub(crate) orders_submitted: usize,
    pub(crate) orders_canceled: usize,
    pub(crate) orders_replaced: usize,
    pub(crate) orders_held: usize,
    pub(crate) flattens_executed: usize,
    pub(crate) flatten_attempts: usize,
    pub(crate) flatten_failures: usize,
    pub(crate) flatten_shares_filled_micro: u64,
    pub(crate) flatten_unavailable_ticks: usize,
    pub(crate) profit_cross_attempts: usize,
    pub(crate) profit_cross_filled: usize,
    pub(crate) profit_cross_unfilled: usize,
    pub(crate) profit_cross_shares_filled_micro: u64,
    pub(crate) residual_dust_ticks: usize,
    pub(crate) phase_transitions: usize,
    pub(crate) breaker_trips: usize,
    pub(crate) fills_count: u64,
    pub(crate) merges_count: u64,
    pub(crate) total_pairs_merged: SharesMicro,
    pub(crate) total_shares_bought_micro: u64,
    pub(crate) volume_in_micro: u64,
    pub(crate) total_merge_gain_micro: i64,
    pub(crate) positive_merge_gain_micro: u64,
    pub(crate) negative_merge_loss_micro: u64,
    pnl_realized_micro: i64,
    pnl_unrealized_micro: i64,
    pub(crate) settlement_pnl_micro: i64,
    pub(crate) fees_paid_micro: u64,
    pub(crate) estimated_rebate_micro: u64,
    pub(crate) epochs_completed: usize,
    pub(crate) epoch_rollovers: usize,
    pub(crate) final_q_up: SharesMicro,
    pub(crate) final_q_dn: SharesMicro,
    pub(crate) final_net_delta_micro: i64,
    pub(crate) rpm_60s: usize,
    pub(crate) fill_ratio: f64,
    pub(crate) posted_shares_micro: u64,
    pub(crate) filled_shares_micro: u64,
    pub(crate) markout_1s_bps: f64,
    pub(crate) markout_5s_bps: f64,
    pub(crate) markout_1s_samples: u64,
    pub(crate) markout_5s_samples: u64,
    pub(crate) markout_1s_micro: Option<f64>,
    pub(crate) markout_5s_micro: Option<f64>,
    pub(crate) ledger_accounting_available: bool,
    pub(crate) entry_gate_enabled: bool,
    pub(crate) entry_gate_mode: Option<&'static str>,
    pub(crate) entry_gate_evals: usize,
    pub(crate) entry_gate_activations: usize,
    pub(crate) entry_gate_suppressions: usize,
    pub(crate) entry_gate_cancels: usize,
    pub(crate) partial_fills_count: u64,
    pub(crate) full_fills_count: u64,
    pub(crate) unknown_depth_submissions: usize,
    pub(crate) cancel_latency_samples: usize,
    pub(crate) max_cancel_latency_ms: u64,
    pub(crate) feed_stale_trips: usize,
    pub(crate) feed_disconnect_events: usize,
    pub(crate) out_of_order_events: u64,
    pub(crate) incomplete_window_mtm_pnl_micro: i64,
    pub(crate) windows_total: usize,
    pub(crate) windows_complete: usize,
    pub(crate) windows_incomplete: usize,
    pub(crate) residual_dust_shares_micro: u64,
    pub(crate) residual_stranded_shares_micro: u64,
    pub(crate) reconciliation_diff_micro: i64,
    pub(crate) kelly_initial_bankroll_micro: Option<u64>,
    pub(crate) kelly_final_bankroll_micro: Option<u64>,
    pub(crate) kelly_peak_bankroll_micro: Option<u64>,
    pub(crate) kelly_max_drawdown_pct: Option<f64>,
    pub(crate) kelly_final_v_max_micro: Option<u64>,
    pub(crate) kelly_final_f_eff: Option<f64>,
    pub(crate) kelly_final_regime: Option<&'static str>,
}

impl LifecycleReportStats {
    /// Sole writer for the realized/unrealized pair. Called once at finalize,
    /// from the ledger snapshot, so the report can never drift from it.
    pub(crate) fn set_pnl(&mut self, realized_micro: i64, unrealized_micro: i64) {
        self.pnl_realized_micro = realized_micro;
        self.pnl_unrealized_micro = unrealized_micro;
    }

    pub(crate) fn realized_pnl_micro(&self) -> i64 {
        self.pnl_realized_micro
    }

    pub(crate) fn unrealized_pnl_micro(&self) -> i64 {
        self.pnl_unrealized_micro
    }

    pub(crate) fn net_pnl_micro(&self) -> i64 {
        self.pnl_realized_micro
            .saturating_add(self.pnl_unrealized_micro)
    }

    pub(crate) fn set_final_inventory(&mut self, q_up: SharesMicro, q_dn: SharesMicro) {
        self.final_q_up = q_up;
        self.final_q_dn = q_dn;
        self.final_net_delta_micro = (q_up.as_u64() as i64) - (q_dn.as_u64() as i64);
    }

    fn resolved_net_delta_micro(&self) -> i64 {
        if self.final_net_delta_micro != 0 || self.final_q_up == self.final_q_dn {
            self.final_net_delta_micro
        } else {
            (self.final_q_up.as_u64() as i64) - (self.final_q_dn.as_u64() as i64)
        }
    }
}

impl Default for LifecycleReportStats {
    fn default() -> Self {
        Self {
            ticks_evaluated: 0,
            orders_submitted: 0,
            orders_canceled: 0,
            orders_replaced: 0,
            orders_held: 0,
            flattens_executed: 0,
            flatten_attempts: 0,
            flatten_failures: 0,
            flatten_shares_filled_micro: 0,
            flatten_unavailable_ticks: 0,
            profit_cross_attempts: 0,
            profit_cross_filled: 0,
            profit_cross_unfilled: 0,
            profit_cross_shares_filled_micro: 0,
            residual_dust_ticks: 0,
            phase_transitions: 0,
            breaker_trips: 0,
            fills_count: 0,
            merges_count: 0,
            total_pairs_merged: SharesMicro::ZERO,
            total_shares_bought_micro: 0,
            volume_in_micro: 0,
            total_merge_gain_micro: 0,
            positive_merge_gain_micro: 0,
            negative_merge_loss_micro: 0,
            pnl_realized_micro: 0,
            pnl_unrealized_micro: 0,
            settlement_pnl_micro: 0,
            fees_paid_micro: 0,
            estimated_rebate_micro: 0,
            epochs_completed: 0,
            epoch_rollovers: 0,
            final_q_up: SharesMicro::ZERO,
            final_q_dn: SharesMicro::ZERO,
            final_net_delta_micro: 0,
            rpm_60s: 0,
            fill_ratio: 0.0,
            posted_shares_micro: 0,
            filled_shares_micro: 0,
            markout_1s_bps: 0.0,
            markout_5s_bps: 0.0,
            markout_1s_samples: 0,
            markout_5s_samples: 0,
            markout_1s_micro: None,
            markout_5s_micro: None,
            ledger_accounting_available: true,
            entry_gate_enabled: false,
            entry_gate_mode: None,
            entry_gate_evals: 0,
            entry_gate_activations: 0,
            entry_gate_suppressions: 0,
            entry_gate_cancels: 0,
            partial_fills_count: 0,
            full_fills_count: 0,
            unknown_depth_submissions: 0,
            cancel_latency_samples: 0,
            max_cancel_latency_ms: 0,
            feed_stale_trips: 0,
            feed_disconnect_events: 0,
            out_of_order_events: 0,
            incomplete_window_mtm_pnl_micro: 0,
            windows_total: 0,
            windows_complete: 0,
            windows_incomplete: 0,
            residual_dust_shares_micro: 0,
            residual_stranded_shares_micro: 0,
            reconciliation_diff_micro: 0,
            kelly_initial_bankroll_micro: None,
            kelly_final_bankroll_micro: None,
            kelly_peak_bankroll_micro: None,
            kelly_max_drawdown_pct: None,
            kelly_final_v_max_micro: None,
            kelly_final_f_eff: None,
            kelly_final_regime: None,
        }
    }
}

#[derive(Serialize)]
struct PhaseTransitionEvent {
    from_phase: Option<EpochPhase>,
    to_phase: EpochPhase,
    tau_secs: u64,
    reason: String,
}

#[derive(Serialize)]
struct RiskTierEvent {
    tier: RiskTier,
    utilization_u_e6: u64,
    heavy_leg: Option<Outcome>,
}

#[derive(Debug, Default, Clone, Copy)]
pub(crate) struct OrderActionTelemetry<'a> {
    pub(crate) phase: Option<EpochPhase>,
    pub(crate) cancel_all_reason: Option<&'a str>,
    pub(crate) flatten_in_flight: Option<bool>,
    pub(crate) best_bid_up: Option<MicroUsdc>,
    pub(crate) best_ask_up: Option<MicroUsdc>,
    pub(crate) best_bid_dn: Option<MicroUsdc>,
    pub(crate) best_ask_dn: Option<MicroUsdc>,
}

impl<'a> OrderActionTelemetry<'a> {
    pub(crate) fn from_trace(trace: &'a RiskActorTrace) -> Self {
        if trace.phase == EpochPhase::MandatoryFlatten || trace.cancel_all_reason.is_some() {
            Self {
                phase: Some(trace.phase),
                cancel_all_reason: trace.cancel_all_reason.as_deref(),
                flatten_in_flight: Some(trace.flatten_in_flight),
                best_bid_up: trace.best_bid_up,
                best_ask_up: trace.best_ask_up,
                best_bid_dn: trace.best_bid_dn,
                best_ask_dn: trace.best_ask_dn,
            }
        } else {
            Self::default()
        }
    }
}

#[derive(Serialize)]
struct OrderActionEvent<'a> {
    outcome: Outcome,
    action: OrderAction,
    tau_secs: u64,
    #[serde(skip_serializing_if = "Option::is_none")]
    phase: Option<EpochPhase>,
    #[serde(skip_serializing_if = "Option::is_none")]
    cancel_all_reason: Option<&'a str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    flatten_in_flight: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    best_bid_up_micro: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    best_ask_up_micro: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    best_bid_dn_micro: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    best_ask_dn_micro: Option<u64>,
}

pub(crate) struct CancelAllRecord<'a> {
    pub(crate) market_slug: &'a str,
    pub(crate) phase: Option<EpochPhase>,
    pub(crate) tau_secs: u64,
    pub(crate) canceled_count: usize,
    pub(crate) flatten_in_flight: Option<bool>,
    pub(crate) best_bid_up: Option<MicroUsdc>,
    pub(crate) best_ask_up: Option<MicroUsdc>,
    pub(crate) best_bid_dn: Option<MicroUsdc>,
    pub(crate) best_ask_dn: Option<MicroUsdc>,
    pub(crate) reason: &'a str,
}

#[derive(Serialize)]
struct CancelAllEvent<'a> {
    market_slug: &'a str,
    phase: Option<EpochPhase>,
    tau_secs: u64,
    canceled_count: usize,
    flatten_in_flight: Option<bool>,
    best_bid_up_micro: Option<u64>,
    best_ask_up_micro: Option<u64>,
    best_bid_dn_micro: Option<u64>,
    best_ask_dn_micro: Option<u64>,
    reason: &'a str,
}

#[derive(Serialize)]
struct BreakerEvent {
    status: BreakerStatus,
    clock_offset_ms: i64,
}

#[derive(Debug, Clone, Copy, Default)]
pub(crate) struct FillTelemetryMeta {
    pub(crate) submitted_at_ms: u64,
    pub(crate) ack_at_ms: Option<u64>,
    pub(crate) cancel_requested_at_ms: Option<u64>,
    pub(crate) is_partial_fill: bool,
    pub(crate) order_original_size_micro: u64,
    pub(crate) order_remaining_size_micro: u64,
    pub(crate) queue_depth_state: &'static str,
    pub(crate) volume_ahead_at_submit_micro: Option<u64>,
}

#[derive(Serialize)]
struct LifecycleFillEvent<'a> {
    market_slug: &'a str,
    sim_id: u64,
    outcome: Outcome,
    side: &'a str,
    price_micro: u64,
    filled_shares_micro: u64,
    fill_ts_ms: u64,
    is_maker: bool,
    submitted_at_ms: u64,
    ack_at_ms: Option<u64>,
    cancel_requested_at_ms: Option<u64>,
    is_partial_fill: bool,
    order_original_size_micro: u64,
    order_remaining_size_micro: u64,
    queue_depth_state: &'a str,
    volume_ahead_at_submit_micro: Option<u64>,
}

#[derive(Serialize)]
pub(crate) struct EntryGateEvent<'a> {
    pub(crate) market_slug: &'a str,
    pub(crate) evaluated: bool,
    pub(crate) activated: bool,
    pub(crate) spread_micro: Option<u64>,
    pub(crate) trailing_signed_flow_micro: i64,
    pub(crate) eval_ts_ms: u64,
    pub(crate) outcome: Outcome,
    pub(crate) is_flat: bool,
    pub(crate) entry_suppressed: bool,
    pub(crate) resting_quote_canceled: bool,
    pub(crate) mode: &'a str,
    pub(crate) threshold_spread_micro: u64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) trailing_signed_usd_flow_micro: Option<i64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) threshold_usd_flow_micro: Option<u64>,
    pub(crate) flow_window_ms: u64,
}

#[derive(Serialize)]
pub(crate) struct OrderLifecycleEvent<'a> {
    pub(crate) market_slug: &'a str,
    pub(crate) event_kind: &'a str,
    pub(crate) sim_id: u64,
    pub(crate) outcome: Outcome,
    pub(crate) side: &'a str,
    pub(crate) price_micro: u64,
    pub(crate) size_micro: u64,
    pub(crate) submitted_at_ms: u64,
    pub(crate) ack_at_ms: Option<u64>,
    pub(crate) cancel_requested_at_ms: Option<u64>,
    pub(crate) cancel_ack_at_ms: Option<u64>,
    pub(crate) cancel_latency_ms: Option<u64>,
    pub(crate) queue_depth_state: &'a str,
    pub(crate) volume_ahead_micro: Option<u64>,
}

#[derive(Debug, Clone, Copy)]
pub(crate) struct MergeProvenance {
    pub(crate) source: &'static str,
    pub(crate) is_maker: bool,
    pub(crate) flatten_fee_micro: u64,
}

impl MergeProvenance {
    pub(crate) const fn maker() -> Self {
        Self {
            source: "maker",
            is_maker: true,
            flatten_fee_micro: 0,
        }
    }

    pub(crate) const fn taker_flatten(flatten_fee_micro: u64) -> Self {
        Self {
            source: "taker_flatten",
            is_maker: false,
            flatten_fee_micro,
        }
    }

    pub(crate) const fn profit_cross(flatten_fee_micro: u64) -> Self {
        Self {
            source: "profit_cross",
            is_maker: false,
            flatten_fee_micro,
        }
    }
}

#[derive(Serialize)]
struct LifecycleMergeEvent<'a> {
    market_slug: &'a str,
    merged_pairs_micro: u64,
    avg_cost_up_micro: u64,
    avg_cost_dn_micro: u64,
    pair_cost_micro: u64,
    realized_gain_micro: i64,
    total_merged_micro: u64,
    source: &'a str,
    is_maker: bool,
    flatten_fee_micro: u64,
}

#[derive(Serialize)]
struct LifecycleFlattenEvent<'a> {
    market_slug: &'a str,
    outcome: Outcome,
    side: &'a str,
    price_micro: u64,
    size_micro: u64,
    requested_size_micro: u64,
    fee_micro: u64,
    realized_pnl_micro: i64,
    submitted_at_ms: u64,
    executed_at_ms: u64,
    latency_ms: u64,
    reason: &'a str,
}

#[derive(Serialize)]
struct LifecycleFlattenUnfilledEvent<'a> {
    market_slug: &'a str,
    outcome: Outcome,
    side: &'a str,
    limit_price_micro: u64,
    requested_size_micro: u64,
    submitted_at_ms: u64,
    executed_at_ms: u64,
    latency_ms: u64,
    reason: &'a str,
}

#[derive(Serialize)]
struct EpochRolloverEvent<'a> {
    expired_slug: &'a str,
    next_slug: Option<&'a str>,
    winning_outcome: Outcome,
    settlement_pnl_delta_micro: i64,
    total_realized_pnl_micro: i64,
    pairs_merged_micro: u64,
    fees_paid_micro: u64,
    estimated_rebate_micro: u64,
}

#[derive(Serialize)]
pub(crate) struct WindowEndEvent<'a> {
    pub(crate) market_slug: &'a str,
    pub(crate) window_index: usize,
    pub(crate) complete: bool,
    pub(crate) winning_outcome: Option<Outcome>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) resolution_source: Option<&'a str>,
    pub(crate) net_pnl_micro: i64,
    pub(crate) realized_pnl_micro: i64,
    pub(crate) unrealized_pnl_micro: i64,
    pub(crate) settlement_pnl_delta_micro: i64,
    pub(crate) fees_paid_micro: u64,
    pub(crate) estimated_rebate_micro: u64,
    pub(crate) fills_count: u64,
    pub(crate) merges_count: u64,
    pub(crate) total_pairs_merged_micro: u64,
    pub(crate) flatten_attempts: usize,
    pub(crate) flattens_executed: usize,
    pub(crate) flatten_shares_filled_micro: u64,
    pub(crate) flatten_unavailable_ticks: usize,
    pub(crate) profit_cross_attempts: usize,
    pub(crate) profit_cross_filled: usize,
    pub(crate) profit_cross_unfilled: usize,
    pub(crate) profit_cross_shares_filled_micro: u64,
    pub(crate) residual_dust_ticks: usize,
    pub(crate) residual_q_up_micro: u64,
    pub(crate) residual_q_dn_micro: u64,
    pub(crate) max_abs_unpaired_micro: u64,
    pub(crate) incomplete_window_mtm_pnl_micro: i64,
    pub(crate) residual_dust_shares_micro: u64,
    pub(crate) residual_stranded_shares_micro: u64,
    pub(crate) entry_gate_evals: usize,
    pub(crate) entry_gate_activations: usize,
    pub(crate) entry_gate_suppressions: usize,
    pub(crate) entry_gate_cancels: usize,
    pub(crate) merge_gain_micro: i64,
    pub(crate) positive_merge_gain_micro: u64,
    pub(crate) negative_merge_loss_micro: u64,
    pub(crate) markout_1s_bps: f64,
    pub(crate) markout_5s_bps: f64,
    pub(crate) markout_1s_samples: u64,
    pub(crate) markout_5s_samples: u64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) kelly_bankroll_micro: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) kelly_v_max_micro: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) kelly_f_eff: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) kelly_drawdown_pct: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) kelly_regime: Option<&'a str>,
}

#[derive(Serialize)]
struct LifecycleSummaryEvent<'a> {
    source: &'a str,
    market_slug: &'a str,
    candidate_id: Option<&'a str>,
    ticks_evaluated: usize,
    phase_transitions: usize,
    orders_submitted: usize,
    orders_replaced: usize,
    orders_canceled: usize,
    orders_held: usize,
    flattens_executed: usize,
    flatten_attempts: usize,
    flatten_failures: usize,
    flatten_shares_filled_micro: u64,
    flatten_unavailable_ticks: usize,
    profit_cross_attempts: usize,
    profit_cross_filled: usize,
    profit_cross_unfilled: usize,
    profit_cross_shares_filled_micro: u64,
    residual_dust_ticks: usize,
    breaker_trips: usize,
    fills_count: u64,
    merges_count: u64,
    total_pairs_merged_micro: u64,
    total_shares_bought_micro: u64,
    volume_in_micro: u64,
    total_merge_gain_micro: i64,
    positive_merge_gain_micro: u64,
    negative_merge_loss_micro: u64,
    q_up_micro: u64,
    q_dn_micro: u64,
    net_delta_micro: i64,
    realized_pnl_micro: i64,
    unrealized_pnl_micro: i64,
    net_pnl_micro: i64,
    settlement_pnl_micro: i64,
    fees_paid_micro: u64,
    estimated_rebate_micro: u64,
    epochs_completed: usize,
    epoch_rollovers: usize,
    rpm_60s: usize,
    fill_ratio: f64,
    posted_shares_micro: u64,
    filled_shares_micro: u64,
    markout_1s_bps: f64,
    markout_5s_bps: f64,
    markout_1s_samples: u64,
    markout_5s_samples: u64,
    markout_1s_micro: Option<f64>,
    markout_5s_micro: Option<f64>,
    ledger_accounting_available: bool,
    entry_gate_evals: usize,
    entry_gate_activations: usize,
    entry_gate_suppressions: usize,
    entry_gate_cancels: usize,
    partial_fills_count: u64,
    full_fills_count: u64,
    unknown_depth_submissions: usize,
    cancel_latency_samples: usize,
    max_cancel_latency_ms: u64,
    feed_stale_trips: usize,
    feed_disconnect_events: usize,
    out_of_order_events: u64,
    incomplete_window_mtm_pnl_micro: i64,
    windows_total: usize,
    windows_complete: usize,
    windows_incomplete: usize,
    residual_dust_shares_micro: u64,
    residual_stranded_shares_micro: u64,
    reconciliation_diff_micro: i64,
    pricing_latency: LatencySummary,
    risk_latency: LatencySummary,
    total_latency: LatencySummary,
    #[serde(skip_serializing_if = "Option::is_none")]
    kelly_initial_bankroll_micro: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    kelly_final_bankroll_micro: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    kelly_peak_bankroll_micro: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    kelly_max_drawdown_pct: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    kelly_final_v_max_micro: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    kelly_final_f_eff: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    kelly_final_regime: Option<&'a str>,
}

/// Formats a micro-USDC amount as dollars, keeping at least 2 decimals but showing
/// sub-cent precision when present (e.g. `$0.98`, `$0.981`, `$0.015`).
pub(crate) fn fmt_usd_full(micro: u64) -> String {
    let dollars = micro / 1_000_000;
    let mut frac = format!("{:06}", micro % 1_000_000);
    while frac.len() > 2 && frac.ends_with('0') {
        frac.pop();
    }
    format!("${dollars}.{frac}")
}

fn fmt_signed_usd_full(micro: i64) -> String {
    let sign = if micro > 0 {
        "+"
    } else if micro < 0 {
        "-"
    } else {
        ""
    };
    format!("{sign}{}", fmt_usd_full(micro.unsigned_abs()))
}

/// Candidate entry-toxicity gate parameters shown in the run header when enabled.
#[derive(Debug, Clone, Copy)]
pub(crate) struct CandidateGateHeaderConfig {
    pub(crate) mode: &'static str,
    pub(crate) spread_threshold_micro: u64,
    pub(crate) usd_flow_threshold_micro: Option<u64>,
    pub(crate) flow_window_ms: u64,
}

/// Explicit run identity and runtime metadata printed in the lifecycle startup banner.
pub(crate) struct LifecycleHeaderInfo<'a> {
    pub(crate) source_label: &'a str,
    pub(crate) replay_input: Option<&'a Path>,
    pub(crate) display: LifecycleDisplayMode,
    pub(crate) heartbeat_secs: u64,
    pub(crate) verbose_latency: bool,
    pub(crate) candidate_gate: Option<CandidateGateHeaderConfig>,
    pub(crate) candidate_id: Option<&'a str>,
    pub(crate) baseline_config_label: &'a str,
    pub(crate) config_hash_short: Option<&'a str>,
    pub(crate) v_max_usd: u64,
    pub(crate) base_size: u64,
    pub(crate) latency_ms: Option<u64>,
    pub(crate) queue_decay: Option<&'a str>,
    pub(crate) fast_forward: Option<bool>,
    pub(crate) fault: &'a str,
    pub(crate) kelly_summary: Option<String>,
    pub(crate) jsonl_path: &'a Path,
}

fn fmt_window_duration(ms: u64) -> String {
    if ms.is_multiple_of(1_000) && ms >= 1_000 {
        format!("{}s", ms / 1_000)
    } else {
        format!("{ms}ms")
    }
}

/// Renders a robust upper/lower-bordered section banner matching the Epoch frame style.
pub(crate) fn format_section_banner(t: Theme, title: &str, subtitle: Option<&str>) -> String {
    let rule = t.epoch_rule();
    let bar = t.bar();
    let head = match subtitle {
        Some(sub) => format!("  {} {bar} {}", t.bold_cyan(title), t.muted(sub)),
        None => format!("  {}", t.bold_cyan(title)),
    };
    format!("{rule}\n{head}\n{rule}")
}

/// Renders an aligned double-column key-value row with muted gray labels shared by the
/// lifecycle startup header and the active config parameters view.
pub(crate) fn format_kv_line(t: Theme, label: &str, value: &str) -> String {
    let padded = format!("{label:<width$}", width = KV_LABEL_WIDTH);
    format!("  {} {}", t.muted(&padded), value)
}

pub(crate) fn format_lifecycle_header(t: Theme, info: &LifecycleHeaderInfo<'_>) -> String {
    let display_label = match (info.display, info.verbose_latency) {
        (LifecycleDisplayMode::Stream, true) => {
            format!(
                "stream (events + {}s heartbeat, verbose-latency)",
                info.heartbeat_secs
            )
        }
        (LifecycleDisplayMode::Stream, false) => {
            format!("stream (events + {}s heartbeat)", info.heartbeat_secs)
        }
        (LifecycleDisplayMode::Raw, _) => "raw (every 10 Hz tick)".to_string(),
    };
    let run_mode = match (info.candidate_id, info.candidate_gate) {
        (Some(_), _) => format!(
            "{}{}",
            t.bold_magenta("Candidate"),
            t.muted(" (explicit --candidate-id)")
        ),
        (None, Some(_)) => format!(
            "{}{}",
            t.bold_magenta("Candidate"),
            t.yellow(" (inferred from gate flags; no --candidate-id)")
        ),
        (None, None) => format!(
            "{}{}",
            t.bold_green("Baseline"),
            t.muted(" (no candidate ID, gate disabled)")
        ),
    };
    let candidate_id = info
        .candidate_id
        .map_or_else(|| t.muted("not supplied"), |id| t.bold(id));
    let baseline_cfg = match info.config_hash_short {
        Some(hash) => format!("{} (sha256: {hash})", info.baseline_config_label),
        None => info.baseline_config_label.to_string(),
    };
    // Fixed predicate conditions reflect EntryToxicityTracker::evaluate (adverse flow > 0 sh)
    // and risk-lifecycle/src/runtime.rs (`is_flat = unhedged_up == unhedged_dn`, merged to 0/0).
    let dot = t.dot();
    let gate_summary = match info.candidate_gate {
        Some(g) => {
            let mut clauses = Vec::new();
            if g.spread_threshold_micro > 0 {
                clauses.push(format!(
                    "spread >= {} {dot} Poly S-B flow > 0 sh over {}",
                    fmt_usd_full(g.spread_threshold_micro),
                    fmt_window_duration(g.flow_window_ms),
                ));
            }
            if let Some(usd_thr) = g.usd_flow_threshold_micro {
                clauses.push(format!(
                    "USD adv flow > {} over {}",
                    fmt_usd_full(usd_thr),
                    fmt_window_duration(g.flow_window_ms),
                ));
            }
            let cond = clauses.join(" OR ");
            t.bold_magenta(&format!(
                "enabled {dot} {cond} {dot} flat only (UP = DN = 0) {dot} mode {}",
                g.mode,
            ))
        }
        None => t.muted("disabled"),
    };
    let mut sizing = format!("V_max ${}.00 | Base {} sh", info.v_max_usd, info.base_size);
    if let Some(lat) = info.latency_ms {
        sizing.push_str(&format!(" | Wire {lat}ms"));
    }
    if let Some(qd) = info.queue_decay {
        sizing.push_str(&format!(" | Queue {qd}"));
    }

    let bar = t.bar();
    let mut lines = vec![
        format_section_banner(
            t,
            "POLY-AS RISK & LIFECYCLE",
            Some(&format!(
                "300s Epoch Engine {bar} {} {bar} {display_label}",
                info.source_label
            )),
        ),
        format_kv_line(t, "Run Mode:", &run_mode),
        format_kv_line(t, "Candidate ID:", &candidate_id),
        format_kv_line(t, "Baseline Config:", &baseline_cfg),
        format_kv_line(t, "Candidate Gate:", &gate_summary),
        format_kv_line(t, "Source:", info.source_label),
    ];
    if let Some(input_path) = info.replay_input {
        lines.push(format_kv_line(
            t,
            "Replay Input:",
            &input_path.display().to_string(),
        ));
    }
    lines.push(format_kv_line(t, "Display Mode:", &display_label));
    lines.push(format_kv_line(t, "Capital / Sizing:", &sizing));
    if let Some(kelly_summary) = &info.kelly_summary {
        lines.push(format_kv_line(t, "Kelly Sizing:", kelly_summary));
    }
    if let Some(ff) = info.fast_forward {
        lines.push(format_kv_line(t, "Fast-Forward:", &ff.to_string()));
    }
    lines.push(format_kv_line(t, "Fault Injection:", info.fault));
    lines.push(format_kv_line(
        t,
        "JSONL Telemetry:",
        &info.jsonl_path.display().to_string(),
    ));
    lines.push(format_kv_line(
        t,
        "Actor Topology:",
        "Lock-free ArcSwap (Pricing -> Risk) + Priority Bounded Channels",
    ));
    lines.push(format_kv_line(
        t,
        "Core Pinning:",
        "Pricing OS-Thread, Risk OS-Thread, Execution Tokio Task",
    ));
    lines.push(format_kv_line(
        t,
        "High-Res Timer:",
        "Active (timeBeginPeriod 1ms / QPC)",
    ));
    lines.join("\n")
}

pub(crate) fn print_lifecycle_header(info: &LifecycleHeaderInfo<'_>) {
    let t = theme::current();
    println!();
    println!("{}", format_lifecycle_header(t, info));
}

pub(crate) fn print_stream_column_header(display: LifecycleDisplayMode) {
    if display != LifecycleDisplayMode::Raw {
        return;
    }
    let t = theme::current();
    let bar = t.bar();
    let col0 = "UTC       Tau    Phase      Tier  Util       Holding (UP/DN,Δ)";
    let h_col0 = format!("{col0:<66}");
    let h_col1 = format!("{:<26}", "UP Action");
    let h_col2 = format!("{:<26}", "DN Action");
    let h_col3 = format!("{:<12}", "Risk Lat");
    let h_col4 = format!("{:<13}", "Total Lat");
    println!("{}", t.terminal_rule());
    println!(
        "{}",
        t.muted(&format!(
            "{h_col0} {bar} {h_col1} {bar} {h_col2} {bar} {h_col3} {bar} {h_col4} {bar} Note"
        ))
    );
    println!("{}", t.terminal_rule());
}

#[cfg(test)]
fn format_stream_header(t: Theme) -> String {
    let bar = t.bar();
    t.muted(&format!(
        "UTC       Tau    Event    Phase      Tier BTC               {bar} Bk (UP·DN)     {bar} Q (ours)     {bar} Inv (Δ)        {bar} PnL      {bar} Gate / Feed / Suppr"
    ))
}

/// Prints a framed banner anchoring a new epoch in the scrollback.
pub(crate) fn print_epoch_banner(
    epoch_num: usize,
    slug: &str,
    strike_usd: Option<f64>,
    start_ts_ms: u64,
    expiry_ts_ms: u64,
) {
    println!();
    println!(
        "{}",
        format_epoch_banner(
            theme::current(),
            epoch_num,
            slug,
            strike_usd,
            start_ts_ms,
            expiry_ts_ms,
        )
    );
}

fn format_epoch_banner(
    t: Theme,
    epoch_num: usize,
    slug: &str,
    strike_usd: Option<f64>,
    start_ts_ms: u64,
    expiry_ts_ms: u64,
) -> String {
    let strike_str = strike_usd.map_or_else(
        || "pending".to_string(),
        |s| format!("${}", fmt_usd_grouped(s)),
    );
    let start_utc = format_utc_hms(start_ts_ms);
    let end_utc = format_utc_hms(expiry_ts_ms);
    let span_secs = expiry_ts_ms.saturating_sub(start_ts_ms) / 1_000;
    let label = epoch_label(t, &format!("EPOCH #{epoch_num}"));
    let bar = t.bar();
    let rule = t.epoch_rule();
    format!(
        "{rule}\n{label}{bar} {} {bar} {} {} {bar} {} {} {} {} ({span_secs}s)\n{rule}",
        t.cyan(slug),
        t.muted("Strike:"),
        t.bold(&strike_str),
        t.muted("Window:"),
        t.cyan(&start_utc),
        t.arrow(),
        t.cyan(&end_utc),
    )
}

/// Groups the integer part of a USD amount with thousands separators (`$61,295.92`).
fn fmt_usd_grouped(value: f64) -> String {
    let raw = format!("{value:.2}");
    let (whole, cents) = raw.split_once('.').unwrap_or((raw.as_str(), "00"));
    format!("{}.{cents}", group_thousands(whole))
}

/// Padded, colored label that anchors the framed epoch blocks.
fn epoch_label(t: Theme, title: &str) -> String {
    let raw = format!("  {title}");
    let padded = format!(
        "{raw}{}",
        " ".repeat(EPOCH_LABEL_WIDTH.saturating_sub(raw.chars().count()))
    );
    t.bold_cyan(&padded)
}

/// `UP` / `DOWN` label for epoch winners.
fn outcome_label(outcome: Outcome) -> &'static str {
    match outcome {
        Outcome::Up => "UP",
        Outcome::Down => "DOWN",
    }
}

fn short_epoch_transition(t: Theme, expired: &str, next: &str) -> String {
    match (expired.rsplit_once('-'), next.rsplit_once('-')) {
        (Some((expired_prefix, _)), Some((next_prefix, next_tail)))
            if expired_prefix == next_prefix =>
        {
            format!("{} {} {}", t.cyan(expired), t.arrow(), t.cyan(next_tail))
        }
        _ => format!("{} {} {}", t.cyan(expired), t.arrow(), t.cyan(next)),
    }
}

/// Human text for a breaker trip reason (never Rust enum debug output).
fn breaker_reason_text(reason: BreakerReason) -> &'static str {
    match reason {
        BreakerReason::ConsecutiveApiErrors => "consecutive API errors exceeded the limit",
        BreakerReason::PolymarketFeedStale => "Polymarket feed stale (>3s without a message)",
        BreakerReason::PolymarketFeedDisconnected => {
            "Polymarket WebSocket disconnected or resyncing"
        }
        BreakerReason::BinanceFeedStale => "Binance BTC feed stale (>2s without a message)",
        BreakerReason::BinanceFeedDisconnected => "Binance WebSocket disconnected or resyncing",
        BreakerReason::ClockDriftExceeded => "clock drift beyond the 1s tolerance",
        BreakerReason::TickSizeChangeFreeze => "tick size changed; awaiting pricing sync",
        BreakerReason::SupervisorKillSwitch => "supervisor kill-switch engaged",
    }
}

/// Station 6 per-leg suppression flags and entry-guard bounds for explaining paused quotes.
#[derive(Debug, Clone, Copy, Default)]
pub(crate) struct SuppressionContext {
    pub(crate) bid_up_floored: Option<MicroUsdc>,
    pub(crate) bid_dn_floored: Option<MicroUsdc>,
    pub(crate) entry_guard_suppressed_up: bool,
    pub(crate) entry_guard_suppressed_dn: bool,
    pub(crate) post_only_clamped_up: bool,
    pub(crate) post_only_clamped_dn: bool,
    pub(crate) post_only_suppressed_up: bool,
    pub(crate) post_only_suppressed_dn: bool,
    pub(crate) cross_tick_clamped_up: bool,
    pub(crate) cross_tick_clamped_dn: bool,
    pub(crate) max_entry_prob: Option<f64>,
    pub(crate) max_entry_price: Option<f64>,
}

/// Per-leg candidate entry-toxicity gate state captured for stream/raw reporting.
#[derive(Debug, Clone, Copy, Default)]
pub(crate) struct EntryGateLegSnapshot {
    pub(crate) activated: bool,
    pub(crate) spread_micro: Option<u64>,
    pub(crate) trailing_signed_flow_micro: i64,
    pub(crate) trailing_signed_usd_flow_micro: i64,
    pub(crate) entry_suppressed: bool,
    pub(crate) resting_quote_canceled: bool,
    pub(crate) canceled_price: Option<MicroUsdc>,
}

/// Per-tick candidate entry-toxicity gate state passed into [`LifecycleStepRow`].
#[derive(Debug, Clone, Copy)]
pub(crate) struct EntryGateStepSnapshot {
    pub(crate) mode: &'static str,
    pub(crate) spread_threshold_micro: u64,
    pub(crate) usd_flow_threshold_micro: Option<u64>,
    pub(crate) flow_window_ms: u64,
    pub(crate) is_flat: bool,
    pub(crate) up: EntryGateLegSnapshot,
    pub(crate) dn: EntryGateLegSnapshot,
}

/// Data for a single lifecycle terminal evaluation tick.
pub(crate) struct LifecycleStepRow<'a> {
    pub(crate) now_ms: u64,
    pub(crate) tau_secs: u64,
    pub(crate) phase: EpochPhase,
    pub(crate) tier: RiskTier,
    pub(crate) u_e6: u64,
    pub(crate) breaker: BreakerStatus,
    pub(crate) q_up: SharesMicro,
    pub(crate) q_dn: SharesMicro,
    pub(crate) net_delta: i64,
    pub(crate) quote: QuoteOutput,
    pub(crate) suppression_ctx: Option<SuppressionContext>,
    pub(crate) entry_gate: Option<EntryGateStepSnapshot>,
    pub(crate) spot_usd: Option<f64>,
    pub(crate) strike_usd: Option<f64>,
    pub(crate) resting_bid_up: Option<MicroUsdc>,
    pub(crate) resting_bid_dn: Option<MicroUsdc>,
    pub(crate) avg_cost_up: Option<MicroUsdc>,
    pub(crate) avg_cost_dn: Option<MicroUsdc>,
    pub(crate) net_pnl_micro: Option<i64>,
    pub(crate) action_up: &'a OrderAction,
    pub(crate) action_dn: &'a OrderAction,
    pub(crate) cancel_all_reason: Option<&'a str>,
    pub(crate) flatten_in_flight: bool,
    pub(crate) best_bid_up: Option<MicroUsdc>,
    pub(crate) best_ask_up: Option<MicroUsdc>,
    pub(crate) best_bid_dn: Option<MicroUsdc>,
    pub(crate) best_ask_dn: Option<MicroUsdc>,
    pub(crate) pricing_ns: u64,
    pub(crate) risk_ns: u64,
}

/// Stateful CLI-side formatter separating high-signal events from periodic idle heartbeats.
pub(crate) struct LifecycleStreamReporter {
    display: LifecycleDisplayMode,
    theme: Theme,
    heartbeat_ms: u64,
    last_heartbeat_ms: Option<u64>,
    last_suppression: Option<SuppressionReason>,
    last_cancel_all_reason: Option<String>,
    last_quoted_up: Option<MicroUsdc>,
    last_quoted_dn: Option<MicroUsdc>,
    last_gate_active_up: bool,
    last_gate_active_dn: bool,
    last_gate_suppressed_up: bool,
    last_gate_suppressed_dn: bool,
    last_latency_ms: Option<u64>,
    last_minor_breach_ms: Option<u64>,
    last_minor_breach_kind: Option<(bool, bool)>,
    suppressed_minor_breaches: u32,
    verbose_latency: bool,
}

impl LifecycleStreamReporter {
    pub(crate) fn new(display: LifecycleDisplayMode, theme: Theme) -> Self {
        Self {
            display,
            theme,
            heartbeat_ms: DEFAULT_HEARTBEAT_MS,
            last_heartbeat_ms: None,
            last_suppression: None,
            last_cancel_all_reason: None,
            last_quoted_up: None,
            last_quoted_dn: None,
            last_gate_active_up: false,
            last_gate_active_dn: false,
            last_gate_suppressed_up: false,
            last_gate_suppressed_dn: false,
            last_latency_ms: None,
            last_minor_breach_ms: None,
            last_minor_breach_kind: None,
            suppressed_minor_breaches: 0,
            verbose_latency: false,
        }
    }

    /// Sets the periodic heartbeat cadence in seconds (`>= 1`, default `15s`).
    pub(crate) fn with_heartbeat_secs(mut self, secs: u64) -> Self {
        self.heartbeat_ms = secs.max(1).saturating_mul(1_000);
        self
    }

    /// Enables `--verbose-latency`: every tick prints its latency row, bypassing throttling.
    pub(crate) fn with_verbose_latency(mut self, enabled: bool) -> Self {
        self.verbose_latency = enabled;
        self
    }

    pub(crate) fn reset_epoch(&mut self) {
        self.last_heartbeat_ms = None;
        self.last_suppression = None;
        self.last_cancel_all_reason = None;
        self.last_quoted_up = None;
        self.last_quoted_dn = None;
        self.last_gate_active_up = false;
        self.last_gate_active_dn = false;
        self.last_gate_suppressed_up = false;
        self.last_gate_suppressed_dn = false;
        self.last_latency_ms = None;
        self.last_minor_breach_ms = None;
        self.last_minor_breach_kind = None;
        self.suppressed_minor_breaches = 0;
    }

    pub(crate) fn on_step(&mut self, row: &LifecycleStepRow<'_>) {
        for line in self.format_step(row) {
            println!("{line}");
        }
    }

    pub(crate) fn format_step(&mut self, row: &LifecycleStepRow<'_>) -> Vec<String> {
        match self.display {
            LifecycleDisplayMode::Raw => vec![self.format_raw_line(row)],
            LifecycleDisplayMode::Stream => self.format_stream_lines(row),
        }
    }

    fn format_raw_line(&self, row: &LifecycleStepRow<'_>) -> String {
        let t = self.theme;
        let utc = format_utc_hms(row.now_ms);
        let u_pct = (row.u_e6 as f64) / 10_000.0;
        let up_str = format_action_styled(
            t,
            Outcome::Up,
            row.action_up,
            None,
            row.resting_bid_up,
            true,
        );
        let dn_str = format_action_styled(
            t,
            Outcome::Down,
            row.action_dn,
            None,
            row.resting_bid_dn,
            true,
        );
        let total_ns = row.pricing_ns.saturating_add(row.risk_ns);
        let bar = t.bar();
        let dot = if t.box_drawing() { "·" } else { "-" };
        let suppr_note = match row.quote {
            QuoteOutput::Suppressed(SuppressionReason::BothLegsSuppressed) => {
                let text = if let Some(ctx) = row.suppression_ctx {
                    let up = format_leg_suppression(Outcome::Up, ctx, row.best_ask_up);
                    let dn = format_leg_suppression(Outcome::Down, ctx, row.best_ask_dn);
                    format!("Suppressing: {up} {dot} {dn}")
                } else {
                    format!(
                        "Suppressing: {}",
                        suppression_detail(SuppressionReason::BothLegsSuppressed)
                    )
                };
                Some(t.yellow(&text))
            }
            QuoteOutput::Suppressed(reason) => {
                Some(t.yellow(&format!("Suppressing: {}", suppression_detail(reason))))
            }
            QuoteOutput::Active { .. } => None,
        };

        let gate_note = row.entry_gate.and_then(|gate| {
            let parts: Vec<String> = [("UP", gate.up), ("DN", gate.dn)]
                .into_iter()
                .filter(|(_, leg)| {
                    leg.activated || leg.entry_suppressed || leg.resting_quote_canceled
                })
                .map(|(tag, leg)| {
                    if leg.resting_quote_canceled {
                        format!("{tag}:cancel")
                    } else if leg.entry_suppressed {
                        format!("{tag}:suppr")
                    } else {
                        format!("{tag}:ON")
                    }
                })
                .collect();
            if parts.is_empty() {
                None
            } else {
                Some(t.bold_magenta(&format!("GATE {}", parts.join(","))))
            }
        });

        let flat_note =
            if row.phase == EpochPhase::MandatoryFlatten || row.cancel_all_reason.is_some() {
                let reason = row.cancel_all_reason.map_or_else(
                    || phase_flat_reason(row.phase).unwrap_or_else(|| "none".to_string()),
                    humanize_reason,
                );
                let in_flight = if row.flatten_in_flight {
                    format!("{} ", t.bold_yellow("[In-Flight]"))
                } else {
                    String::new()
                };
                Some(format!("{in_flight}{}", t.gray(&reason)))
            } else {
                None
            };

        let mut notes = Vec::new();
        if let Some(s) = suppr_note {
            notes.push(s);
        }
        if let Some(g) = gate_note {
            notes.push(g);
        }
        if let Some(f) = flat_note {
            notes.push(f);
        }
        let note_suffix = if notes.is_empty() {
            String::new()
        } else {
            format!(" {bar} {}", notes.join(&format!(" {bar} ")))
        };

        let d_str = if row.net_delta > 0 {
            format!("+{}", row.net_delta)
        } else {
            row.net_delta.to_string()
        };
        let q_up_str = fmt_shares_2dp(row.q_up.0);
        let q_dn_str = fmt_shares_2dp(row.q_dn.0);
        let holding_str = format!(
            "{} {}/{} (Δ{})",
            t.muted("Holding:"),
            q_up_str,
            q_dn_str,
            d_str
        );
        let holding_padded = theme::pad_visible_right(&holding_str, 21);

        let util_str = format!("Util {:>5.1}%", u_pct);
        let col0_raw = format!(
            "{} T-{:03}s {} {} {} {}",
            t.muted(&utc),
            row.tau_secs,
            t.phase_badge(row.phase),
            t.tier_badge(row.tier),
            util_str,
            holding_padded,
        );
        let col0 = theme::pad_visible_right(&col0_raw, 66);
        let up_padded = theme::pad_visible_right(&up_str, 26);
        let dn_padded = theme::pad_visible_right(&dn_str, 26);
        let risk_raw = format!(
            "Risk {}",
            t.fmt_latency_us_width(row.risk_ns, RISK_BUDGET_US, 6)
        );
        let risk_padded = theme::pad_visible_right(&risk_raw, 12);
        let total_raw = format!(
            "Total {}",
            t.fmt_latency_us_width(total_ns, TOTAL_BUDGET_US, 6)
        );
        let total_padded = theme::pad_visible_right(&total_raw, 13);

        let line = format!(
            "{col0} {bar} {up_padded} {bar} {dn_padded} {bar} {risk_padded} {bar} {total_padded}{note_suffix}"
        );
        truncate_to_width(t, &line, TERMINAL_WIDTH)
    }

    fn format_stream_lines(&mut self, row: &LifecycleStepRow<'_>) -> Vec<String> {
        let t = self.theme;
        let utc = format_utc_hms(row.now_ms);
        let mut lines = Vec::new();

        // 1. Suppression state start / change / resume
        match row.quote {
            QuoteOutput::Suppressed(reason) => {
                if self.last_suppression != Some(reason) {
                    let prefix = status_prefix(t, &utc, row.tau_secs, row.phase, Badge::Pause);
                    let line = if reason == SuppressionReason::BothLegsSuppressed
                        && let Some(ctx) = row.suppression_ctx
                    {
                        let up_cell = format_leg_suppression(Outcome::Up, ctx, row.best_ask_up);
                        let dn_cell = format_leg_suppression(Outcome::Down, ctx, row.best_ask_dn);
                        format!(
                            "{prefix}{} {} {}",
                            theme::pad_visible_right(&t.yellow(&up_cell), LEG_WIDTH),
                            t.bar(),
                            t.yellow(&dn_cell),
                        )
                    } else {
                        let detail = match self.last_suppression {
                            Some(prev) => format!(
                                "{} {} {}",
                                suppression_label(prev),
                                t.arrow(),
                                suppression_label(reason)
                            ),
                            None => suppression_detail(reason).to_string(),
                        };
                        format!("{prefix}{}", t.yellow(&detail))
                    };
                    lines.push(line);
                    self.last_suppression = Some(reason);
                }
            }
            QuoteOutput::Active { bid_up, bid_dn, .. } => {
                if self.last_suppression.take().is_some() {
                    let resume_detail = match (bid_up, bid_dn) {
                        (Some(_), Some(_)) => "UP & DN active",
                        (Some(_), None) => "UP active (DN suppressed)",
                        (None, Some(_)) => "DN active (UP suppressed)",
                        (None, None) => "Quoting active",
                    };
                    lines.push(format!(
                        "{}{}",
                        status_prefix(t, &utc, row.tau_secs, row.phase, Badge::Resume),
                        t.gray(resume_detail),
                    ));
                }
            }
        }

        // 1b. Candidate Entry Gate transitions and actions (`[GATE]`)
        if let Some(gate) = row.entry_gate {
            for (leg_tag, leg, prev_active, prev_suppr) in [
                (
                    "UP",
                    gate.up,
                    &mut self.last_gate_active_up,
                    &mut self.last_gate_suppressed_up,
                ),
                (
                    "DN",
                    gate.dn,
                    &mut self.last_gate_active_dn,
                    &mut self.last_gate_suppressed_dn,
                ),
            ] {
                if let Some(line) = format_candidate_gate_transition(
                    t,
                    &utc,
                    row.tau_secs,
                    row.phase,
                    row.tier,
                    gate,
                    leg_tag,
                    leg,
                    *prev_active,
                    *prev_suppr,
                ) {
                    lines.push(line);
                }
                *prev_active = leg.activated;
                *prev_suppr = leg.activated && leg.entry_suppressed;
            }
        } else {
            self.last_gate_active_up = false;
            self.last_gate_active_dn = false;
            self.last_gate_suppressed_up = false;
            self.last_gate_suppressed_dn = false;
        }

        // 2. Order actions or cancel-all transitions
        let has_up_action = !matches!(row.action_up, OrderAction::Hold);
        let has_dn_action = !matches!(row.action_dn, OrderAction::Hold);
        let prev_cancel_all = self.last_cancel_all_reason.take();
        let (cancel_all_changed, cleared_cancel_all) =
            match (row.cancel_all_reason, prev_cancel_all.as_deref()) {
                (Some(cur), Some(prev)) => (cur != prev, None),
                (Some(_), None) => (true, None),
                (None, Some(prev)) => (false, Some(prev.to_string())),
                (None, None) => (false, None),
            };
        self.last_cancel_all_reason = row.cancel_all_reason.map(str::to_string);

        if let Some(prev) = cleared_cancel_all {
            lines.push(format!(
                "{}{}",
                status_prefix(t, &utc, row.tau_secs, row.phase, Badge::Resume),
                t.gray(&format!(
                    "Cancel-all cleared (was {})",
                    humanize_reason(&prev)
                )),
            ));
        }

        if has_up_action || has_dn_action || cancel_all_changed {
            let (order_mid, include_leg_verb) = if row.phase != EpochPhase::ActiveQuoting {
                (MidColumn::Phase(row.phase), true)
            } else {
                match (row.action_up, row.action_dn) {
                    (OrderAction::SubmitNew { .. }, OrderAction::SubmitNew { .. })
                    | (OrderAction::SubmitNew { .. }, OrderAction::Hold)
                    | (OrderAction::Hold, OrderAction::SubmitNew { .. }) => {
                        (MidColumn::Badge(Badge::Submit), false)
                    }
                    (
                        OrderAction::CancelAndReplace { .. },
                        OrderAction::CancelAndReplace { .. },
                    )
                    | (OrderAction::CancelAndReplace { .. }, OrderAction::Hold)
                    | (OrderAction::Hold, OrderAction::CancelAndReplace { .. }) => {
                        (MidColumn::Badge(Badge::Replace), false)
                    }
                    (OrderAction::Cancel { .. }, OrderAction::Cancel { .. })
                    | (OrderAction::Cancel { .. }, OrderAction::Hold)
                    | (OrderAction::Hold, OrderAction::Cancel { .. })
                    | (OrderAction::Hold, OrderAction::Hold) => {
                        (MidColumn::Badge(Badge::Cancel), false)
                    }
                    _ => (MidColumn::Badge(Badge::Mixed), true),
                }
            };
            let prev_price_for =
                |cached: Option<MicroUsdc>, resting: Option<MicroUsdc>, action: &OrderAction| {
                    match action {
                        OrderAction::CancelAndReplace { new_price, .. } => {
                            cached.or(resting).filter(|&p| p != *new_price)
                        }
                        _ => cached,
                    }
                };
            let prev_up = prev_price_for(self.last_quoted_up, row.resting_bid_up, row.action_up);
            let prev_dn = prev_price_for(self.last_quoted_dn, row.resting_bid_dn, row.action_dn);
            let up_leg = format_action_styled(
                t,
                Outcome::Up,
                row.action_up,
                prev_up,
                row.resting_bid_up,
                include_leg_verb,
            );
            let dn_leg = format_action_styled(
                t,
                Outcome::Down,
                row.action_dn,
                prev_dn,
                row.resting_bid_dn,
                include_leg_verb,
            );
            // Widen both leg cells together so `DN` never drifts on a long requote price.
            let leg_width = LEG_WIDTH
                .max(theme::visible_width(&up_leg))
                .max(theme::visible_width(&dn_leg));
            let bar = t.bar();
            let mut action_line = format!(
                "{}{} {bar} {}",
                row_prefix(
                    t,
                    &utc,
                    row.tau_secs,
                    Some(Badge::Order),
                    Some(order_mid),
                    Some(row.tier)
                ),
                theme::pad_visible_right(&up_leg, leg_width),
                theme::pad_visible_right(&dn_leg, leg_width),
            );
            let replace_reason = |action: &OrderAction| match action {
                OrderAction::CancelAndReplace { reason, .. }
                | OrderAction::Cancel { reason, .. } => Some(*reason),
                _ => None,
            };
            let up_gate_cancel = row.entry_gate.is_some_and(|g| g.up.resting_quote_canceled);
            let dn_gate_cancel = row.entry_gate.is_some_and(|g| g.dn.resting_quote_canceled);
            let r_up_label =
                replace_reason(row.action_up).map(|r| cancel_reason_label(r, up_gate_cancel));
            let r_dn_label =
                replace_reason(row.action_dn).map(|r| cancel_reason_label(r, dn_gate_cancel));
            let explicit = match (r_up_label, r_dn_label) {
                (Some(l_up), Some(l_dn)) if l_up == l_dn => Some(l_up.to_string()),
                (Some(l_up), Some(l_dn)) => Some(format!("UP {l_up} {} DN {l_dn}", t.dot())),
                (Some(l), None) | (None, Some(l)) => Some(l.to_string()),
                (None, None) => None,
            };
            let mut notes = Vec::new();
            let in_flight = row.cancel_all_reason.is_some() && row.flatten_in_flight;
            if in_flight {
                notes.push(t.bold_yellow("[In-Flight]"));
            }
            if let Some(detail) = explicit.or_else(|| {
                row.cancel_all_reason
                    .map(humanize_reason)
                    .or_else(|| phase_flat_reason(row.phase))
            }) {
                let reserved = theme::visible_width(&action_line)
                    + 3
                    + if in_flight {
                        theme::visible_width(&t.bold_yellow("[In-Flight]")) + 3
                    } else {
                        0
                    };
                let room = TERMINAL_WIDTH.saturating_sub(reserved).max(8);
                notes.push(t.gray(&truncate_to_width(t, &detail, room)));
            }
            if !notes.is_empty() {
                action_line.push_str(&format!(" {bar} {}", notes.join(&format!(" {bar} "))));
            }
            lines.push(action_line.trim_end().to_string());
        }

        let next_quoted = |action: &OrderAction, resting: Option<MicroUsdc>| match action {
            OrderAction::SubmitNew { price, .. } => Some(*price),
            OrderAction::CancelAndReplace { new_price, .. } => Some(*new_price),
            OrderAction::Cancel { .. } => None,
            OrderAction::Hold => resting,
        };
        self.last_quoted_up = next_quoted(row.action_up, row.resting_bid_up);
        self.last_quoted_dn = next_quoted(row.action_dn, row.resting_bid_dn);

        // 3. Latency: severe breaches print immediately; minor breaches (<= 2x budget) cooldown for 5s; nominal ticks every 10s
        let total_ns = row.pricing_ns.saturating_add(row.risk_ns);
        let pricing_breach = row.pricing_ns > PRICING_BUDGET_US.saturating_mul(1_000);
        let risk_breach = row.risk_ns > RISK_BUDGET_US.saturating_mul(1_000);
        let total_breach = total_ns > TOTAL_BUDGET_US.saturating_mul(1_000);
        let breach = pricing_breach || risk_breach || total_breach;
        let severe_breach = row.pricing_ns > PRICING_BUDGET_US.saturating_mul(2_000)
            || row.risk_ns > RISK_BUDGET_US.saturating_mul(2_000)
            || total_breach;
        let minor_breach = breach && !severe_breach;
        let breach_kind = (pricing_breach, risk_breach);
        let minor_due = minor_breach
            && (self.last_minor_breach_kind != Some(breach_kind)
                || self.last_minor_breach_ms.is_none_or(|last| {
                    row.now_ms.saturating_sub(last) >= LATENCY_MINOR_BREACH_COOLDOWN_MS
                }));
        // First tick only seeds the throttle window; nominal rows report every 10s after that.
        let previous_latency = self.last_latency_ms.get_or_insert(row.now_ms);
        let periodic = row.now_ms.saturating_sub(*previous_latency) >= LATENCY_PERIOD_MS;
        if self.verbose_latency || severe_breach || minor_due || periodic {
            self.last_latency_ms = Some(row.now_ms);
            if minor_breach {
                self.last_minor_breach_ms = Some(row.now_ms);
                self.last_minor_breach_kind = Some(breach_kind);
            }
            let pricing =
                t.fmt_latency_us_width(row.pricing_ns, PRICING_BUDGET_US, LATENCY_VALUE_WIDTH);
            let risk = t.fmt_latency_us_width(row.risk_ns, RISK_BUDGET_US, LATENCY_VALUE_WIDTH);
            let total = t.fmt_latency_us_width(total_ns, TOTAL_BUDGET_US, LATENCY_VALUE_WIDTH);
            let bar = t.bar();
            let mut line = format!(
                "{}Pricing {pricing} {bar} Risk {risk} {bar} Total {total}",
                row_prefix(t, &utc, row.tau_secs, Some(Badge::Latency), None, None),
            );
            let suppressed = std::mem::take(&mut self.suppressed_minor_breaches);
            if breach {
                let mut breaches = Vec::new();
                if pricing_breach {
                    breaches.push(format!("Pricing >{PRICING_BUDGET_US}us"));
                }
                if risk_breach {
                    breaches.push(format!("Risk >{RISK_BUDGET_US}us"));
                }
                if total_breach {
                    breaches.push(format!("Total >{TOTAL_BUDGET_US}us"));
                }
                line.push_str(&format!(" {bar} {}", t.bold_yellow(&breaches.join(", "))));
                if suppressed > 0 {
                    line.push_str(&t.gray(&format!(" (+{suppressed} minor)")));
                }
            } else if suppressed > 0 {
                line.push_str(&format!(
                    " {bar} {}",
                    t.gray(&format!("+{suppressed} minor"))
                ));
            }
            lines.push(line);
        } else if minor_breach {
            self.suppressed_minor_breaches = self.suppressed_minor_breaches.saturating_add(1);
        }

        // 4. Periodic 1-line heartbeat at configured cadence (default 15s across all phases)
        if self
            .last_heartbeat_ms
            .is_none_or(|last| row.now_ms.saturating_sub(last) >= self.heartbeat_ms)
        {
            self.last_heartbeat_ms = Some(row.now_ms);
            lines.push(self.format_heartbeat_line(row, &utc));
        }

        lines
    }

    /// Renders the one fixed heartbeat shape so every beat scans the same way.
    fn format_heartbeat_line(&self, row: &LifecycleStepRow<'_>, utc: &str) -> String {
        let t = self.theme;
        let prefix = row_prefix(
            t,
            utc,
            row.tau_secs,
            Some(Badge::Heartbeat),
            Some(MidColumn::Phase(row.phase)),
            Some(row.tier),
        );
        let btc = t.fmt_spot_vs_strike(row.spot_usd, row.strike_usd);
        let btc_cell = format!("{} {btc}", t.muted("BTC:"));
        let book = compact_book(t, row);
        let quote_with_pair = compact_quote(t, row, true);
        let quote_plain = compact_quote(t, row, false);
        let net_delta_micro = i128::from(row.q_up.as_u64()) - i128::from(row.q_dn.as_u64());
        let inv_with_cost = format_heartbeat_inventory(
            t,
            row.q_up.as_u64(),
            row.q_dn.as_u64(),
            net_delta_micro,
            row.avg_cost_up,
            row.avg_cost_dn,
            true,
        );
        let inv_plain = format_heartbeat_inventory(
            t,
            row.q_up.as_u64(),
            row.q_dn.as_u64(),
            net_delta_micro,
            row.avg_cost_up,
            row.avg_cost_dn,
            false,
        );
        let pnl = format!(
            "{} {}",
            t.muted("P&L:"),
            row.net_pnl_micro
                .map_or_else(|| t.muted("n/a"), |v| t.fmt_pnl(v))
        );
        let status = format_heartbeat_status(t, row, false);
        let compact_status = format_heartbeat_status(t, row, true);
        let bar = t.bar();

        const BEAT_BTC_WIDTH: usize = 18;
        const BEAT_BOOK_WIDTH: usize = 17;
        const BEAT_QUOTE_WIDTH: usize = 17;
        const BEAT_HOLDING_WIDTH: usize = 20;
        const BEAT_PNL_WIDTH: usize = 11;

        let assemble = |q_cell: &str, inv_cell: &str, status_cell: &str| {
            format!(
                "{prefix}{} {bar} {} {bar} {} {bar} {} {bar} {} {bar} {status_cell}",
                theme::pad_visible_right(&btc_cell, BEAT_BTC_WIDTH),
                theme::pad_visible_right(&book, BEAT_BOOK_WIDTH),
                theme::pad_visible_right(q_cell, BEAT_QUOTE_WIDTH),
                theme::pad_visible_right(inv_cell, BEAT_HOLDING_WIDTH),
                theme::pad_visible_right(&pnl, BEAT_PNL_WIDTH),
            )
        };

        let candidate = assemble(&quote_with_pair, &inv_with_cost, &status);
        if theme::visible_width(&candidate) <= TERMINAL_WIDTH {
            return candidate;
        }
        let no_cost = assemble(&quote_with_pair, &inv_plain, &status);
        if theme::visible_width(&no_cost) <= TERMINAL_WIDTH {
            return no_cost;
        }
        let compact_q = assemble(&quote_plain, &inv_plain, &status);
        if theme::visible_width(&compact_q) <= TERMINAL_WIDTH {
            return compact_q;
        }
        let compact_s = assemble(&quote_plain, &inv_plain, &compact_status);
        if theme::visible_width(&compact_s) <= TERMINAL_WIDTH {
            return compact_s;
        }
        let base_without_status = assemble(&quote_plain, &inv_plain, "");
        let room = TERMINAL_WIDTH
            .saturating_sub(theme::visible_width(&base_without_status))
            .max(8);
        let plain_status = crate::width::strip_ansi(&compact_status);
        let clamped_status = t.muted(&truncate_to_width(t, &plain_status, room));
        assemble(&quote_plain, &inv_plain, &clamped_status)
    }
}

#[allow(clippy::too_many_arguments)]
fn format_candidate_gate_transition(
    t: Theme,
    utc: &str,
    tau_secs: u64,
    phase: EpochPhase,
    tier: RiskTier,
    gate: EntryGateStepSnapshot,
    leg_tag: &str,
    leg: EntryGateLegSnapshot,
    prev_active: bool,
    prev_suppressed: bool,
) -> Option<String> {
    let action_label = if !prev_active && leg.activated {
        if leg.resting_quote_canceled {
            match leg.canceled_price {
                Some(px) => format!("{leg_tag} Gate ON -> cancel {}", Theme::fmt_cents(Some(px))),
                None => format!("{leg_tag} Gate ON -> cancel resting"),
            }
        } else if leg.entry_suppressed {
            format!("{leg_tag} Gate ON -> entry suppr")
        } else if !gate.is_flat {
            format!("{leg_tag} Gate ON (non-flat)")
        } else {
            format!("{leg_tag} Gate ON (no quote)")
        }
    } else if prev_active && leg.activated {
        if leg.resting_quote_canceled {
            match leg.canceled_price {
                Some(px) => format!("{leg_tag} Cancel resting {}", Theme::fmt_cents(Some(px))),
                None => format!("{leg_tag} Cancel resting"),
            }
        } else if leg.entry_suppressed && !prev_suppressed {
            format!("{leg_tag} Entry suppressed")
        } else {
            return None;
        }
    } else if prev_active && !leg.activated {
        format!("{leg_tag} Gate OFF (cleared)")
    } else {
        return None;
    };

    let styled_action = if leg.resting_quote_canceled {
        t.bold_yellow(&action_label)
    } else if leg.activated {
        t.bold_magenta(&action_label)
    } else {
        t.green(&action_label)
    };

    const GATE_ACTION_WIDTH: usize = 25;
    const GATE_SPREAD_WIDTH: usize = 25;
    const GATE_FLOW_WIDTH: usize = 15;
    let bar = t.bar();
    let dot = t.dot();
    let usd_only = gate.spread_threshold_micro == 0 && gate.usd_flow_threshold_micro.is_some();
    let usd_triggered = gate
        .usd_flow_threshold_micro
        .is_some_and(|thr| i128::from(leg.trailing_signed_usd_flow_micro) > i128::from(thr));
    let spread_triggered = gate.spread_threshold_micro > 0
        && leg
            .spread_micro
            .is_some_and(|s| s >= gate.spread_threshold_micro)
        && leg.trailing_signed_flow_micro > 0;
    let show_usd = usd_only || (usd_triggered && !spread_triggered);

    let thr_usd = fmt_usd_full(gate.spread_threshold_micro);
    let spread_text = if show_usd {
        match leg.spread_micro {
            Some(spread) if gate.spread_threshold_micro > 0 => {
                format!("spread {} (thr {thr_usd})", fmt_usd_full(spread))
            }
            Some(spread) => format!("spread {}", fmt_usd_full(spread)),
            None => "spread n/a".to_string(),
        }
    } else {
        match leg.spread_micro {
            Some(spread) if leg.activated => {
                format!("spread {} (>={thr_usd})", fmt_usd_full(spread))
            }
            Some(spread) => format!("spread {} (thr {thr_usd})", fmt_usd_full(spread)),
            None => format!("spread n/a (thr {thr_usd})"),
        }
    };
    let win = fmt_window_duration(gate.flow_window_ms);
    let flow_text = match gate.usd_flow_threshold_micro {
        Some(usd_thr) if show_usd => {
            let usd_flow = fmt_signed_usd_full(leg.trailing_signed_usd_flow_micro);
            let cmp = if usd_triggered { ">" } else { "thr " };
            format!("USD {usd_flow}/{win} ({cmp}{})", fmt_usd_full(usd_thr))
        }
        _ => {
            let flow_sh = fmt_signed_shares_2dp(i128::from(leg.trailing_signed_flow_micro));
            format!("S-B {flow_sh}sh/{win}")
        }
    };
    let context = format!(
        "{} {dot} {}",
        theme::pad_visible_right(&spread_text, GATE_SPREAD_WIDTH),
        theme::pad_visible_right(&flow_text, GATE_FLOW_WIDTH),
    );
    let head = format!(
        "{}{} {bar} ",
        row_prefix(
            t,
            utc,
            tau_secs,
            Some(Badge::Gate),
            Some(MidColumn::Phase(phase)),
            Some(tier),
        ),
        theme::pad_visible_right(&styled_action, GATE_ACTION_WIDTH),
    );
    let mode_tail = format!(" {bar} {}", t.muted(gate.mode));
    let room = TERMINAL_WIDTH
        .saturating_sub(theme::visible_width(&head) + theme::visible_width(&mode_tail))
        .max(12);
    Some(format!(
        "{head}{}{mode_tail}",
        truncate_to_width(t, &context, room)
    ))
}

fn format_heartbeat_inventory(
    t: Theme,
    q_up_micro: u64,
    q_dn_micro: u64,
    net_delta_micro: i128,
    avg_cost_up: Option<MicroUsdc>,
    avg_cost_dn: Option<MicroUsdc>,
    include_avg_cost: bool,
) -> String {
    let up_inv = if include_avg_cost
        && net_delta_micro > 0
        && let Some(cost) = avg_cost_up
    {
        format!(
            "{}@{}",
            fmt_shares_2dp(q_up_micro),
            Theme::fmt_cents(Some(cost))
        )
    } else {
        fmt_shares_2dp(q_up_micro)
    };
    let dn_inv = if include_avg_cost
        && net_delta_micro < 0
        && let Some(cost) = avg_cost_dn
    {
        format!(
            "{}@{}",
            fmt_shares_2dp(q_dn_micro),
            Theme::fmt_cents(Some(cost))
        )
    } else {
        fmt_shares_2dp(q_dn_micro)
    };
    format!(
        "{} {up_inv}/{dn_inv} (Δ{})",
        t.muted("Holding:"),
        fmt_signed_shares_2dp(net_delta_micro)
    )
}

fn format_heartbeat_status(t: Theme, row: &LifecycleStepRow<'_>, compact: bool) -> String {
    let gate_prefix = if compact { "G:" } else { "Gate:" };
    let gate_status = match row.entry_gate {
        None => t.muted(&format!("{gate_prefix}--")),
        Some(gate) => match (gate.up.activated, gate.dn.activated) {
            (true, true) => t.bold_magenta(&format!("{gate_prefix}ON(UD)")),
            (true, false) => t.bold_magenta(&format!("{gate_prefix}ON(U)")),
            (false, true) => t.bold_magenta(&format!("{gate_prefix}ON(D)")),
            (false, false) => t.muted(&format!("{gate_prefix}OFF")),
        },
    };
    let gate_cell = if compact {
        theme::pad_visible_right(&gate_status, 7)
    } else {
        theme::pad_visible_right(&gate_status, 11)
    };
    let feed_prefix = if compact { "F:" } else { "Feed:" };
    let feed_status = match row.breaker {
        BreakerStatus::ArmActive => t.green(&format!("{feed_prefix}OK")),
        BreakerStatus::Tripped { reason } => t.bold_red(&format!(
            "{feed_prefix}{}",
            match reason {
                BreakerReason::PolymarketFeedStale => "POLY-STALE",
                BreakerReason::PolymarketFeedDisconnected => "POLY-DISC",
                BreakerReason::BinanceFeedStale => "BIN-STALE",
                BreakerReason::BinanceFeedDisconnected => "BIN-DISC",
                BreakerReason::ClockDriftExceeded => "CLK-DRIFT",
                BreakerReason::TickSizeChangeFreeze => "TICK-SYNC",
                BreakerReason::ConsecutiveApiErrors => "API-ERR",
                BreakerReason::SupervisorKillSwitch => "KILL",
            }
        )),
    };
    let feed_cell = if compact {
        feed_status
    } else {
        theme::pad_visible_right(&feed_status, 15)
    };
    let suppr_prefix = if compact { "S:" } else { "Suppr:" };
    let suppr_tag = heartbeat_suppression_tag(row);
    match suppr_tag {
        Some(tag) => format!(
            "{gate_cell} {feed_cell} {}",
            t.yellow(&format!("{suppr_prefix}{tag}"))
        ),
        None => format!("{gate_cell} {feed_cell}"),
    }
}

fn heartbeat_suppression_tag(row: &LifecycleStepRow<'_>) -> Option<String> {
    if matches!(row.breaker, BreakerStatus::Tripped { .. }) {
        return None;
    }
    if let QuoteOutput::Suppressed(reason) = row.quote {
        let tag = match reason {
            SuppressionReason::WarmingUp => "Warmup",
            SuppressionReason::EmptyOrderBook => "EmptyBk",
            SuppressionReason::CrossedOrderBook => "CrossedBk",
            SuppressionReason::PairMarginViolation => "PairMargin",
            SuppressionReason::BothLegsSuppressed => {
                if let Some(ctx) = row.suppression_ctx {
                    if ctx.entry_guard_suppressed_up && ctx.entry_guard_suppressed_dn {
                        "EntryGuard"
                    } else if ctx.post_only_suppressed_up && ctx.post_only_suppressed_dn {
                        "PostOnly"
                    } else if ctx.cross_tick_clamped_up && ctx.cross_tick_clamped_dn {
                        "CrossTick"
                    } else {
                        "BothLegs"
                    }
                } else {
                    "BothLegs"
                }
            }
        };
        return Some(tag.to_string());
    }
    if let Some(gate) = row.entry_gate {
        let up_s = gate.up.entry_suppressed || gate.up.resting_quote_canceled;
        let dn_s = gate.dn.entry_suppressed || gate.dn.resting_quote_canceled;
        match (up_s, dn_s) {
            (true, true) => return Some("Gate(UD)".to_string()),
            (true, false) => return Some("Gate(U)".to_string()),
            (false, true) => return Some("Gate(D)".to_string()),
            (false, false) => {}
        }
    }
    if row.cancel_all_reason.is_some() {
        let tag = match row.phase {
            EpochPhase::PreExpiryLockout => "Lockout",
            EpochPhase::MandatoryFlatten => "Flatten",
            EpochPhase::TerminalLockout => "Terminal",
            EpochPhase::ActiveQuoting => "CancelAll",
        };
        return Some(tag.to_string());
    }
    None
}

/// Compact book cell: whole-cent prices without the currency glyph (`Book: 47/50·47/50`).
fn compact_book(t: Theme, row: &LifecycleStepRow<'_>) -> String {
    format!(
        "{} {}/{}{}{}/{}",
        t.muted("Book:"),
        fmt_cents_plain(row.best_bid_up),
        fmt_cents_plain(row.best_ask_up),
        t.dot(),
        fmt_cents_plain(row.best_bid_dn),
        fmt_cents_plain(row.best_ask_dn),
    )
}

/// Compact quote cell: our resting pair in whole cents, optionally with pair cost (`Quote: 50/47(97¢)`).
fn compact_quote(t: Theme, row: &LifecycleStepRow<'_>, with_pair_cost: bool) -> String {
    let q_label = t.muted("Quote:");
    match (row.resting_bid_up, row.resting_bid_dn) {
        (Some(up), Some(dn)) if with_pair_cost => format!(
            "{q_label} {}/{}({})",
            fmt_cents_plain(Some(up)),
            fmt_cents_plain(Some(dn)),
            Theme::fmt_cents(Some(MicroUsdc(up.0.saturating_add(dn.0))))
        ),
        _ => format!(
            "{q_label} {}/{}",
            fmt_cents_plain(row.resting_bid_up),
            fmt_cents_plain(row.resting_bid_dn),
        ),
    }
}

/// Builds the shared prefix for status notices (`[PAUSE]` / `[RESUME]`), ending directly
/// at the start of the leg/message column so reason text aligns cleanly with `[ORDER]` and `[GATE]`.
fn status_prefix(t: Theme, utc: &str, tau_secs: u64, phase: EpochPhase, badge: Badge) -> String {
    row_prefix(
        t,
        utc,
        tau_secs,
        Some(badge),
        Some(MidColumn::Phase(phase)),
        None,
    )
}

/// Human-readable suppression label used inside status notices.
fn suppression_label(reason: SuppressionReason) -> &'static str {
    match reason {
        SuppressionReason::WarmingUp => "Warming up",
        SuppressionReason::EmptyOrderBook => "Empty order book",
        SuppressionReason::CrossedOrderBook => "Crossed order book",
        SuppressionReason::PairMarginViolation => "Pair margin violation",
        SuppressionReason::BothLegsSuppressed => "Both legs suppressed",
    }
}

/// Full suppression detail for the first paused notice.
fn suppression_detail(reason: SuppressionReason) -> &'static str {
    match reason {
        SuppressionReason::BothLegsSuppressed => "Both legs suppressed",
        other => suppression_label(other),
    }
}

fn format_prob_cents(prob: f64) -> String {
    let micro = ((prob * 1_000_000.0) + 1e-9).floor() as u64;
    Theme::fmt_cents(Some(MicroUsdc(micro)))
}

/// Formats the exact Station 6 gate and triggering price for one suppressed leg (`<= LEG_WIDTH` chars).
fn format_leg_suppression(
    outcome: Outcome,
    ctx: SuppressionContext,
    best_ask: Option<MicroUsdc>,
) -> String {
    let (leg, bid_floored, entry_guarded, post_only_clamped, post_only_suppressed, cross_tick) =
        match outcome {
            Outcome::Up => (
                "UP",
                ctx.bid_up_floored,
                ctx.entry_guard_suppressed_up,
                ctx.post_only_clamped_up,
                ctx.post_only_suppressed_up,
                ctx.cross_tick_clamped_up,
            ),
            Outcome::Down => (
                "DN",
                ctx.bid_dn_floored,
                ctx.entry_guard_suppressed_dn,
                ctx.post_only_clamped_dn,
                ctx.post_only_suppressed_dn,
                ctx.cross_tick_clamped_dn,
            ),
        };

    if entry_guarded {
        let px = if post_only_clamped
            && let Some(p) = bid_floored
            && !math_engine::is_entry_guarded(p, ctx.max_entry_prob, ctx.max_entry_price)
            && let Some(ask) = best_ask
        {
            Some(p.min(MicroUsdc(ask.0.saturating_sub(10_000))))
        } else {
            bid_floored
        };
        if let Some(p) = px {
            if let Some(cap) = ctx.max_entry_price
                && math_engine::exceeds_entry_price_cap(p, cap)
            {
                return format!(
                    "{leg}: {} > {} cap",
                    Theme::fmt_cents(Some(p)),
                    format_prob_cents(cap)
                );
            }
            if let Some(p_max) = ctx.max_entry_prob {
                let max_micro = ((p_max * 1_000_000.0) + 1e-9).floor() as u64;
                let min_micro = 1_000_000u64.saturating_sub(max_micro);
                if p.0 < min_micro {
                    return format!(
                        "{leg}: {} < {} floor",
                        Theme::fmt_cents(Some(p)),
                        Theme::fmt_cents(Some(MicroUsdc(min_micro)))
                    );
                }
                if p.0 > max_micro {
                    return format!(
                        "{leg}: {} > {} ceil",
                        Theme::fmt_cents(Some(p)),
                        Theme::fmt_cents(Some(MicroUsdc(max_micro)))
                    );
                }
            }
        }
        return format!("{leg}: entry guard");
    }

    if post_only_suppressed {
        return match bid_floored {
            Some(p) => format!("{leg}: {} post-only", Theme::fmt_cents(Some(p))),
            None => format!("{leg}: post-only"),
        };
    }

    if cross_tick {
        return match bid_floored {
            Some(p) => format!("{leg}: {} cross-tick", Theme::fmt_cents(Some(p))),
            None => format!("{leg}: cross-tick cap"),
        };
    }

    format!("{leg}: <1¢ min tick")
}

/// Human-readable label for a discrete order cancellation or replacement reason.
fn cancel_reason_label(reason: CancelReason, gate_canceled: bool) -> &'static str {
    if gate_canceled && reason == CancelReason::RiskSuppressed {
        return "Candidate gate cancel";
    }
    match reason {
        CancelReason::DefensiveCancel => "Lead/lag defensive cancel",
        CancelReason::CrossesBook => "Bid crosses ask",
        CancelReason::RiskSuppressed => "Risk suppressed",
        CancelReason::ExcessiveSize => "Size exceeds risk cap",
        CancelReason::LifecycleLockout => "Lifecycle lockout",
        CancelReason::CircuitBreaker => "Circuit breaker",
        CancelReason::StubRefresh => "Partial-fill stub refresh",
        CancelReason::DeadbandDrift => "Price drift (>deadband)",
    }
}

/// Turns raw cancel/breaker reason strings (`stale_feed`, `Circuit breaker tripped: PolymarketFeedStale`)
/// into readable plain-language labels.
fn humanize_reason(raw: &str) -> String {
    if let Some(variant) = raw.strip_prefix("Circuit breaker tripped: ") {
        let mapped = match variant.trim() {
            "ConsecutiveApiErrors" => breaker_reason_text(BreakerReason::ConsecutiveApiErrors),
            "PolymarketFeedStale" => breaker_reason_text(BreakerReason::PolymarketFeedStale),
            "PolymarketFeedDisconnected" => {
                breaker_reason_text(BreakerReason::PolymarketFeedDisconnected)
            }
            "BinanceFeedStale" => breaker_reason_text(BreakerReason::BinanceFeedStale),
            "BinanceFeedDisconnected" => {
                breaker_reason_text(BreakerReason::BinanceFeedDisconnected)
            }
            "ClockDriftExceeded" => breaker_reason_text(BreakerReason::ClockDriftExceeded),
            "TickSizeChangeFreeze" => breaker_reason_text(BreakerReason::TickSizeChangeFreeze),
            "SupervisorKillSwitch" => breaker_reason_text(BreakerReason::SupervisorKillSwitch),
            _ => variant,
        };
        return format!("Circuit breaker: {mapped}");
    }
    raw.replace('_', " ")
}

/// Explains the current lockout/flatten phase when no explicit reason string is present.
fn phase_flat_reason(phase: EpochPhase) -> Option<String> {
    match phase {
        EpochPhase::ActiveQuoting => None,
        EpochPhase::PreExpiryLockout => {
            Some("Flat position in PreExpiryLockout (τ ≤ 60s)".to_string())
        }
        EpochPhase::MandatoryFlatten => Some("Flattening inventory before expiry".to_string()),
        EpochPhase::TerminalLockout => Some("Terminal lockout — settlement imminent".to_string()),
    }
}

fn format_action_styled(
    t: Theme,
    outcome: Outcome,
    action: &OrderAction,
    prev_price: Option<MicroUsdc>,
    resting_price: Option<MicroUsdc>,
    include_verb: bool,
) -> String {
    let leg = match outcome {
        Outcome::Up => t.bold_green("UP"),
        Outcome::Down => t.bold_red("DN"),
    };
    let arrow = t.arrow();
    match action {
        OrderAction::Hold => match resting_price {
            Some(px) => format!(
                "{leg}: {}",
                t.muted(&format!("Hold @ {}", Theme::fmt_cents(Some(px))))
            ),
            None => format!("{leg}: {}", t.muted("Idle")),
        },
        OrderAction::SubmitNew { price, size, .. } => {
            let body = format!(
                "{} @ {}",
                fmt_shares_3dp(*size),
                Theme::fmt_cents(Some(*price))
            );
            if include_verb {
                format!("{leg}: {} {body}", t.green("Submit"))
            } else {
                format!("{leg}: {}", t.green(&body))
            }
        }
        OrderAction::Cancel { .. } => match resting_price.or(prev_price) {
            Some(px) => {
                let px_str = Theme::fmt_cents(Some(px));
                if include_verb {
                    format!("{leg}: {}", t.yellow(&format!("Cancel ({px_str})")))
                } else {
                    format!("{leg}: {}", t.yellow(&px_str))
                }
            }
            None => format!("{leg}: {}", t.yellow("Cancel")),
        },
        OrderAction::CancelAndReplace {
            new_price,
            new_size,
            ..
        } => {
            let prefix = if include_verb {
                format!("{} ", t.cyan("Replace"))
            } else {
                String::new()
            };
            match prev_price {
                Some(old) => format!(
                    "{leg}: {prefix}{} @ {} {arrow} {}",
                    t.cyan(&fmt_shares_3dp(*new_size)),
                    t.strikethrough(&Theme::fmt_cents(Some(old))),
                    t.cyan(&Theme::fmt_cents(Some(*new_price))),
                ),
                None => format!(
                    "{leg}: {prefix}{}",
                    t.cyan(&format!(
                        "{} @ {}",
                        fmt_shares_3dp(*new_size),
                        Theme::fmt_cents(Some(*new_price))
                    )),
                ),
            }
        }
    }
}

/// Formats micro-shares with up to 3 decimals, trimming trailing zeros (`5`, `0.01`, `2.5`).
fn fmt_shares_3dp(shares: SharesMicro) -> String {
    let raw = shares.as_u64();
    let whole = raw / 1_000_000;
    let mut digits = format!("{:06}", raw % 1_000_000);
    digits.truncate(3);
    while digits.ends_with('0') {
        digits.pop();
    }
    if digits.is_empty() {
        whole.to_string()
    } else {
        format!("{whole}.{digits}")
    }
}

/// Formats micro-shares rounded to 2 decimal places, trimming trailing zeros (`0`, `1.5`, `20`).
fn fmt_shares_2dp(raw_micro: u64) -> String {
    let hundredths = raw_micro.saturating_add(5_000) / 10_000;
    let whole = hundredths / 100;
    let rem = hundredths % 100;
    if rem == 0 {
        whole.to_string()
    } else if rem.is_multiple_of(10) {
        format!("{whole}.{}", rem / 10)
    } else {
        format!("{whole}.{rem:02}")
    }
}

/// Clamps plain text to `max_chars`, appending the theme's ellipsis when it is shortened.
fn truncate_to_width(t: Theme, text: &str, max_chars: usize) -> String {
    let width = text.chars().count();
    if width <= max_chars {
        return text.to_string();
    }
    let marker = t.ellipsis();
    let keep = max_chars.saturating_sub(marker.chars().count());
    let mut out: String = text.chars().take(keep).collect();
    out.push_str(marker);
    out
}

/// Rounds micro-USDC to whole cents without a currency glyph (`47`, `--`).
fn fmt_cents_plain(px: Option<MicroUsdc>) -> String {
    match px {
        None => "--".to_string(),
        Some(MicroUsdc(micro)) => format!("{}", micro.saturating_add(5_000) / 10_000),
    }
}

/// Formats signed micro-share inventory delta up to 2 decimal places (`0`, `+20`, `-1.5`).
fn fmt_signed_shares_2dp(delta_micro: i128) -> String {
    let mag_micro = u64::try_from(delta_micro.unsigned_abs()).unwrap_or(u64::MAX);
    let mag = fmt_shares_2dp(mag_micro);
    if mag == "0" {
        mag
    } else if delta_micro < 0 {
        format!("-{mag}")
    } else {
        format!("+{mag}")
    }
}

pub(crate) fn print_phase_transition(
    from: Option<EpochPhase>,
    to: EpochPhase,
    tau_secs: u64,
    reason: &str,
) {
    let t = theme::current();
    let from_label = from.map_or_else(|| "INIT", Theme::phase_tag);
    let meaning = match to {
        EpochPhase::ActiveQuoting => "quoting active; normal entry",
        EpochPhase::PreExpiryLockout => "no new entries; reduce risk",
        EpochPhase::MandatoryFlatten => "unwind inventory before expiry",
        EpochPhase::TerminalLockout => "settlement imminent; all quoting ceased",
    };
    let rule = t.phase_rule();
    let head = format!(
        "  {} :: {} {} {} (T-{tau_secs:03}s) {} ",
        t.bold("PHASE"),
        t.muted(from_label),
        t.arrow(),
        t.phase_tag_styled(to),
        t.bar(),
    );
    let used = theme::visible_width(&head);
    let budget = TERMINAL_WIDTH.saturating_sub(used + 3);
    let reason_text = truncate_to_width(t, reason, budget.saturating_sub(20).max(12));
    let meaning_max = budget.saturating_sub(theme::visible_width(&reason_text));
    let meaning_text = truncate_to_width(t, meaning, meaning_max);
    println!();
    println!("{rule}");
    println!("{head}{reason_text} — {}", t.muted(&meaning_text));
    println!("{rule}");
}

pub(crate) fn print_tier_transition(
    now_ms: u64,
    tau_secs: u64,
    phase: EpochPhase,
    to: RiskTier,
    u_e6: u64,
    heavy: Option<Outcome>,
) {
    let t = theme::current();
    let utc = format_utc_hms(now_ms);
    let heavy_label = match heavy {
        Some(Outcome::Up) => "UP",
        Some(Outcome::Down) => "DN",
        None => "none",
    };
    let util_cell =
        theme::pad_visible_right(&format!("Util {:.1}%", (u_e6 as f64) / 10_000.0), LEG_WIDTH);
    println!(
        "{}{} {} Heavy: {heavy_label}",
        row_prefix(
            t,
            &utc,
            tau_secs,
            Some(Badge::Tier),
            Some(MidColumn::Phase(phase)),
            Some(to)
        ),
        util_cell,
        t.bar(),
    );
}

pub(crate) fn print_breaker_trip(now_ms: u64, tau_secs: u64, status: BreakerStatus) {
    println!(
        "{}",
        format_breaker_line(theme::current(), now_ms, tau_secs, status)
    );
}

fn breaker_trip_columns(reason: BreakerReason) -> (&'static str, &'static str) {
    match reason {
        BreakerReason::ConsecutiveApiErrors => {
            ("API error limit", "consecutive API errors exceeded limit")
        }
        BreakerReason::PolymarketFeedStale => ("Poly feed stale", ">3s without a message"),
        BreakerReason::PolymarketFeedDisconnected => ("Poly WS down", "disconnected or resyncing"),
        BreakerReason::BinanceFeedStale => ("Binance feed stale", ">2s without a message"),
        BreakerReason::BinanceFeedDisconnected => ("Binance WS down", "disconnected or resyncing"),
        BreakerReason::ClockDriftExceeded => {
            ("Clock drift >1s", "host clock offset beyond 1s tolerance")
        }
        BreakerReason::TickSizeChangeFreeze => (
            "Tick size freeze",
            "tick size changed; awaiting pricing sync",
        ),
        BreakerReason::SupervisorKillSwitch => {
            ("Kill-switch engaged", "supervisor kill-switch tripped")
        }
    }
}

fn format_breaker_line(t: Theme, now_ms: u64, tau_secs: u64, status: BreakerStatus) -> String {
    let utc = format_utc_hms(now_ms);
    let (state_styled, reason) = match status {
        BreakerStatus::ArmActive => (t.green("Armed"), "all risk gates healthy"),
        BreakerStatus::Tripped { reason } => {
            let (tag, detail) = breaker_trip_columns(reason);
            (t.bold_red(tag), detail)
        }
    };
    format!(
        "{}{} {} {}",
        row_prefix(t, &utc, tau_secs, Some(Badge::Breaker), None, None),
        theme::pad_visible_right(&state_styled, STATUS_WIDTH),
        t.bar(),
        t.gray(reason),
    )
}

pub(crate) fn print_lifecycle_fill(
    now_ms: u64,
    tau_secs: u64,
    tier: RiskTier,
    fill: &SimFill,
    q_up: SharesMicro,
    q_dn: SharesMicro,
    realized_pnl_micro: i64,
) {
    println!(
        "{}",
        format_fill_line(
            theme::current(),
            now_ms,
            tau_secs,
            tier,
            FillImpact {
                fill,
                q_up,
                q_dn,
                realized_pnl_micro,
            },
        )
    );
}

/// Post-fill context rendered after the fill itself.
struct FillImpact<'a> {
    fill: &'a SimFill,
    q_up: SharesMicro,
    q_dn: SharesMicro,
    realized_pnl_micro: i64,
}

fn format_fill_line(
    t: Theme,
    now_ms: u64,
    tau_secs: u64,
    tier: RiskTier,
    impact: FillImpact<'_>,
) -> String {
    let FillImpact {
        fill,
        q_up,
        q_dn,
        realized_pnl_micro,
    } = impact;
    let utc = format_utc_hms(now_ms);
    let leg = match fill.outcome {
        Outcome::Up => t.bold_green("UP"),
        Outcome::Down => t.bold_red("DN"),
    };
    let side = match fill.side {
        OrderSide::Buy => t.bold_green("BUY"),
        OrderSide::Sell => t.bold_red("SELL"),
    };
    let liquidity = if fill.is_maker {
        Badge::Maker
    } else {
        Badge::Taker
    };
    let notional_micro =
        (u128::from(fill.price.0) * u128::from(fill.filled_shares.0)) / u128::from(1_000_000u64);
    let notional = format!("${}", fmt_usd_grouped(notional_micro as f64 / 1_000_000.0));
    let net_delta = i128::from(q_up.0) - i128::from(q_dn.0);
    let bar = t.bar();
    let action_cell = format!(
        "#{} {side} {leg} {} @ {}",
        fill.sim_id,
        fmt_shares_3dp(fill.filled_shares),
        Theme::fmt_cents(Some(fill.price)),
    );
    let notional_cell = format!("{} {}", t.muted("Notional:"), t.bold(&notional));
    let holding_cell = format!(
        "{} {}/{} (Δ{})",
        t.muted("Holding:"),
        fmt_shares_2dp(q_up.0),
        fmt_shares_2dp(q_dn.0),
        fmt_signed_shares_2dp(net_delta),
    );
    let pnl_cell = format!("{} {}", t.muted("P&L:"), t.fmt_pnl(realized_pnl_micro));
    const EXEC_COL1_WIDTH: usize = 26;
    const EXEC_COL2_WIDTH: usize = 25;
    const FILL_HOLDING_WIDTH: usize = 24;
    format!(
        "{}{} {bar} {} {bar} {} {bar} {pnl_cell}",
        row_prefix(
            t,
            &utc,
            tau_secs,
            Some(Badge::Fill),
            Some(MidColumn::Badge(liquidity)),
            Some(tier)
        ),
        theme::pad_visible_right(&action_cell, EXEC_COL1_WIDTH),
        theme::pad_visible_right(&notional_cell, EXEC_COL2_WIDTH),
        theme::pad_visible_right(&holding_cell, FILL_HOLDING_WIDTH),
    )
}

pub(crate) fn print_lifecycle_merge(
    now_ms: u64,
    tau_secs: u64,
    phase: Option<EpochPhase>,
    tier: RiskTier,
    merge: &MergeEvent,
    total_merged: SharesMicro,
) {
    println!(
        "{}",
        format_merge_line(
            theme::current(),
            now_ms,
            tau_secs,
            phase,
            tier,
            merge,
            total_merged,
        )
    );
}

fn format_merge_line(
    t: Theme,
    now_ms: u64,
    tau_secs: u64,
    phase: Option<EpochPhase>,
    tier: RiskTier,
    merge: &MergeEvent,
    total_merged: SharesMicro,
) -> String {
    let utc = format_utc_hms(now_ms);
    let bar = t.bar();
    let pairs_cell = format!("{} Pairs", fmt_shares_2dp(merge.merged_pairs.0));
    let legs_cell = format!(
        "{} @ {} + {} @ {}",
        t.bold_green("UP"),
        Theme::fmt_cents(Some(merge.avg_cost_up)),
        t.bold_red("DN"),
        Theme::fmt_cents(Some(merge.avg_cost_dn)),
    );
    let cost_cell = format!(
        "{} {}",
        t.muted("Cost:"),
        Theme::fmt_cents(Some(merge.pair_cost))
    );
    let total_cell = format!("{} {}", t.muted("Total:"), fmt_shares_2dp(total_merged.0));
    let pnl_cell = format!(
        "{} {}",
        t.muted("P&L:"),
        t.fmt_pnl(merge.realized_gain_micro)
    );
    const EXEC_COL1_WIDTH: usize = 26;
    const EXEC_COL2_WIDTH: usize = 25;
    const MERGE_COST_WIDTH: usize = 11;
    const MERGE_TOTAL_WIDTH: usize = 10;
    format!(
        "{}{} {bar} {} {bar} {} {bar} {} {bar} {pnl_cell}",
        row_prefix(
            t,
            &utc,
            tau_secs,
            Some(Badge::Merge),
            phase.map(MidColumn::Phase),
            Some(tier),
        ),
        theme::pad_visible_right(&pairs_cell, EXEC_COL1_WIDTH),
        theme::pad_visible_right(&legs_cell, EXEC_COL2_WIDTH),
        theme::pad_visible_right(&cost_cell, MERGE_COST_WIDTH),
        theme::pad_visible_right(&total_cell, MERGE_TOTAL_WIDTH),
    )
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn print_lifecycle_flatten(
    now_ms: u64,
    tau_secs: u64,
    tier: RiskTier,
    outcome: Outcome,
    side: OrderSide,
    price: MicroUsdc,
    size: SharesMicro,
    fee: MicroUsdc,
    reason: &str,
) {
    println!(
        "{}",
        format_flatten_line(
            theme::current(),
            now_ms,
            tau_secs,
            tier,
            outcome,
            side,
            price,
            size,
            fee,
            reason,
        )
    );
}

#[allow(clippy::too_many_arguments)]
fn format_flatten_line(
    t: Theme,
    now_ms: u64,
    tau_secs: u64,
    tier: RiskTier,
    outcome: Outcome,
    side: OrderSide,
    price: MicroUsdc,
    size: SharesMicro,
    fee: MicroUsdc,
    reason: &str,
) -> String {
    let utc = format_utc_hms(now_ms);
    let leg = match outcome {
        Outcome::Up => t.bold_green("UP"),
        Outcome::Down => t.bold_red("DN"),
    };
    let side_styled = match side {
        OrderSide::Buy => t.bold_green(side.as_str()),
        OrderSide::Sell => t.bold_red(side.as_str()),
    };
    let leg_action = format!(
        "{side_styled} {leg} {} @ {}",
        fmt_shares_3dp(size),
        Theme::fmt_cents(Some(price))
    );
    let fee_cell = format!(
        "{} {}",
        t.muted("Fee:"),
        t.bold(&format!("${:.2}", fee.0 as f64 / MICRO_SCALE as f64))
    );
    let bar = t.bar();
    const EXEC_COL1_WIDTH: usize = 26;
    const EXEC_COL2_WIDTH: usize = 25;
    let head = format!(
        "{}{} {bar} {} {bar} ",
        row_prefix(t, &utc, tau_secs, Some(Badge::Flatten), None, Some(tier)),
        theme::pad_visible_right(&leg_action, EXEC_COL1_WIDTH),
        theme::pad_visible_right(&fee_cell, EXEC_COL2_WIDTH),
    );
    let room = TERMINAL_WIDTH.saturating_sub(theme::visible_width(&head));
    let reason_clamped = truncate_to_width(t, reason, room);
    format!("{head}{}", t.gray(&reason_clamped))
}

pub(crate) fn print_epoch_rollover(
    expired_slug: &str,
    next_slug: Option<&str>,
    winning_outcome: Outcome,
    settlement_pnl_delta_micro: i64,
    total_realized_pnl_micro: i64,
) {
    println!();
    println!(
        "{}",
        format_epoch_rollover_block(
            theme::current(),
            expired_slug,
            next_slug,
            winning_outcome,
            settlement_pnl_delta_micro,
            total_realized_pnl_micro,
        )
    );
}

fn format_epoch_rollover_block(
    t: Theme,
    expired_slug: &str,
    next_slug: Option<&str>,
    winning_outcome: Outcome,
    settlement_pnl_delta_micro: i64,
    total_realized_pnl_micro: i64,
) -> String {
    let bar = t.bar();
    let label = epoch_label(t, "EPOCH ROLLOVER");
    let next = match next_slug {
        Some(next) => short_epoch_transition(t, expired_slug, next),
        None => format!(
            "{} {} {}",
            t.cyan(expired_slug),
            t.arrow(),
            t.muted("awaiting-next")
        ),
    };
    let rule = t.epoch_rule();
    format!(
        "{rule}\n{label}{bar} {next} {bar} {} {} {bar} {} {} {bar} {} {}\n{rule}",
        t.muted("Winner:"),
        t.bold(outcome_label(winning_outcome)),
        t.muted("Settle:"),
        t.fmt_pnl(settlement_pnl_delta_micro),
        t.muted("CumPnL:"),
        t.fmt_pnl(total_realized_pnl_micro),
    )
}

pub(crate) fn print_lifecycle_summary(
    stats: &LifecycleReportStats,
    pricing_lat: &LatencySummary,
    risk_lat: &LatencySummary,
    total_lat: &LatencySummary,
) {
    println!();
    println!(
        "{}",
        format_lifecycle_summary(theme::current(), stats, pricing_lat, risk_lat, total_lat)
    );
}

/// Groups a digit string in threes (`6295` -> `6,295`).
fn group_thousands(raw: &str) -> String {
    let mut out = String::new();
    for (idx, ch) in raw.chars().enumerate() {
        if idx > 0 && (raw.len() - idx).is_multiple_of(3) {
            out.push(',');
        }
        out.push(ch);
    }
    out
}

fn fmt_count(n: u64) -> String {
    group_thousands(&n.to_string())
}

/// One `label value` cell with a fixed-width right-aligned number.
fn summary_cell(t: Theme, label: &str, value: &str) -> String {
    format!(
        "{} {}",
        t.muted(&format!("{label:<width$}", width = SUMMARY_LABEL_WIDTH)),
        theme::pad_visible_left(value, SUMMARY_VALUE_WIDTH)
    )
}

fn push_summary_section(out: &mut String, t: Theme, title: &str) {
    out.push_str(&format!("\n  {}", t.bold_cyan(title)));
}

fn push_summary_row(out: &mut String, t: Theme, cells: &[(&str, &str)]) {
    out.push('\n');
    out.push_str(&summary_row(t, cells));
}

fn summary_row(t: Theme, cells: &[(&str, &str)]) -> String {
    let bar = t.bar();
    let body = cells
        .iter()
        .map(|(label, value)| summary_cell(t, label, value))
        .collect::<Vec<_>>()
        .join(&format!(" {bar} "));
    format!("    {body}")
}

fn fmt_markout_usd(t: Theme, samples: u64, avg_micro: Option<f64>) -> String {
    let (Some(avg), true) = (avg_micro, samples > 0) else {
        return t.muted("n/a");
    };
    let usd = avg / MICRO_SCALE as f64;
    let sign = if usd < 0.0 { "-" } else { "+" };
    let abs_usd = usd.abs();
    let raw = format!("{sign}${abs_usd:.4}/sh");
    if usd > 0.0 {
        t.green(&raw)
    } else if usd < 0.0 {
        t.red(&raw)
    } else {
        t.muted(&raw)
    }
}

fn fmt_fill_ratio_cell(t: Theme, stats: &LifecycleReportStats) -> String {
    if stats.posted_shares_micro > 0 {
        let pct = (stats.filled_shares_micro as f64 / stats.posted_shares_micro as f64) * 100.0;
        format!(
            "{pct:.1}% ({}/{}sh)",
            fmt_shares_2dp(stats.filled_shares_micro),
            fmt_shares_2dp(stats.posted_shares_micro)
        )
    } else if stats.fill_ratio > 0.0 {
        format!("{:.1}%", stats.fill_ratio * 100.0)
    } else {
        t.muted("n/a")
    }
}

fn format_lifecycle_summary(
    t: Theme,
    stats: &LifecycleReportStats,
    pricing_lat: &LatencySummary,
    risk_lat: &LatencySummary,
    total_lat: &LatencySummary,
) -> String {
    let net_pnl_micro = stats.net_pnl_micro();
    let mut out = format_section_banner(
        t,
        "LIFECYCLE SUMMARY",
        Some("execution, P&L, inventory/risk, candidate gate and latency totals"),
    );

    // 1. EXECUTION
    let submitted = fmt_count(stats.orders_submitted as u64);
    let replaced = fmt_count(stats.orders_replaced as u64);
    let canceled = fmt_count(stats.orders_canceled as u64);
    let fills = fmt_count(stats.fills_count);
    let merges = fmt_count(stats.merges_count);
    let pairs = format!("{}sh", fmt_shares_2dp(stats.total_pairs_merged.0));
    let fill_ratio = fmt_fill_ratio_cell(t, stats);
    let held = fmt_count(stats.orders_held as u64);
    let rpm = fmt_count(stats.rpm_60s as u64);
    let ticks = fmt_count(stats.ticks_evaluated as u64);
    let phases = fmt_count(stats.phase_transitions as u64);
    let epochs_roll = format!(
        "{} / {}",
        fmt_count(stats.epochs_completed as u64),
        fmt_count(stats.epoch_rollovers as u64)
    );
    push_summary_section(&mut out, t, "EXECUTION");
    push_summary_row(
        &mut out,
        t,
        &[
            ("New orders", &submitted),
            ("Replaced", &replaced),
            ("Canceled", &canceled),
        ],
    );
    push_summary_row(
        &mut out,
        t,
        &[
            ("Fills", &fills),
            ("Merges", &merges),
            ("Pairs merged", &pairs),
        ],
    );
    push_summary_row(
        &mut out,
        t,
        &[
            ("Fill ratio (F/P)", &fill_ratio),
            ("Hold leg-ticks", &held),
            ("Requotes last 60s", &rpm),
        ],
    );
    push_summary_row(
        &mut out,
        t,
        &[
            ("Ticks", &ticks),
            ("Phase shifts", &phases),
            ("Epochs / Roll", &epochs_roll),
        ],
    );
    out.push('\n');
    out.push_str(&format!(
        "    {}",
        t.gray("Hold leg-ticks = per-leg 100ms ticks a resting bid was kept unchanged. Requotes last 60s = cancel/replace count in final 60s.")
    ));

    // 2. PNL
    let na = t.muted("n/a");
    let merge_pnl = if stats.ledger_accounting_available {
        t.fmt_pnl(stats.total_merge_gain_micro)
    } else {
        na.clone()
    };
    let settlement = if stats.ledger_accounting_available {
        t.fmt_pnl(stats.settlement_pnl_micro)
    } else {
        na.clone()
    };
    let realized = if stats.ledger_accounting_available {
        t.fmt_pnl(stats.realized_pnl_micro())
    } else {
        na.clone()
    };
    let unrealized = if stats.ledger_accounting_available {
        t.fmt_pnl(stats.unrealized_pnl_micro())
    } else {
        na.clone()
    };
    let net_pnl = if stats.ledger_accounting_available {
        t.fmt_pnl(net_pnl_micro)
    } else {
        na.clone()
    };
    let net_pnl_3pct = if stats.ledger_accounting_available {
        t.fmt_pnl(net_pnl_micro.saturating_add(stats.estimated_rebate_micro as i64))
    } else {
        na.clone()
    };
    let fees = if stats.ledger_accounting_available {
        fmt_usd_full(stats.fees_paid_micro)
    } else {
        na.clone()
    };
    let rebate = if stats.ledger_accounting_available {
        fmt_usd_full(stats.estimated_rebate_micro)
    } else {
        na.clone()
    };
    let markout_1s = if stats.ledger_accounting_available {
        fmt_markout_usd(t, stats.markout_1s_samples, stats.markout_1s_micro)
    } else {
        na.clone()
    };
    let markout_5s = if stats.ledger_accounting_available {
        fmt_markout_usd(t, stats.markout_5s_samples, stats.markout_5s_micro)
    } else {
        na.clone()
    };
    push_summary_section(&mut out, t, "P&L");
    push_summary_row(
        &mut out,
        t,
        &[
            ("Merge P&L", &merge_pnl),
            ("Settlement P&L", &settlement),
            ("Realized P&L", &realized),
        ],
    );
    push_summary_row(
        &mut out,
        t,
        &[
            ("Unrealized (MTM)", &unrealized),
            ("Net P&L (no reb)", &net_pnl),
            ("Net + est rebate", &net_pnl_3pct),
        ],
    );
    push_summary_row(
        &mut out,
        t,
        &[
            ("Taker fees", &fees),
            ("Maker rebate est", &rebate),
            ("Markout 1s", &markout_1s),
        ],
    );
    push_summary_row(&mut out, t, &[("Markout 5s", &markout_5s)]);
    if let (Some(init_b), Some(end_b), Some(vmax), Some(feff), Some(regime)) = (
        stats.kelly_initial_bankroll_micro,
        stats.kelly_final_bankroll_micro,
        stats.kelly_final_v_max_micro,
        stats.kelly_final_f_eff,
        stats.kelly_final_regime,
    ) {
        let bankroll_str = format!("{} -> {}", fmt_usd_full(init_b), fmt_usd_full(end_b));
        let vmax_str = format!("{} (f={feff:.2})", fmt_usd_full(vmax));
        let dd_str = format!(
            "{:.2}% ({regime})",
            stats.kelly_max_drawdown_pct.unwrap_or(0.0) * 100.0
        );
        push_summary_row(
            &mut out,
            t,
            &[
                ("Kelly Bankroll", &bankroll_str),
                ("Kelly V_max", &vmax_str),
                ("Kelly MaxDD", &dd_str),
            ],
        );
    }
    if stats.ledger_accounting_available {
        out.push('\n');
        out.push_str(&format!(
            "    {}\n    {}\n    {}",
            t.gray("Realized = merge + settlement + flatten-sell close P&L - taker fees. Merge and settlement P&L exclude fees."),
            t.gray("Net (no reb) = realized + unrealized (MTM at book mid). Maker fills pay $0 fee. Taker fees come only from FAK flattens."),
            t.gray("Maker rebate est = 3% Tier-1 rebate share x fee rate x maker wV (sh*p*(1-p)). Not booked in realized or net."),
        ));
    }

    // 3. INVENTORY & RISK
    let q_up = format!("{}sh", fmt_shares_2dp(stats.final_q_up.0));
    let q_dn = format!("{}sh", fmt_shares_2dp(stats.final_q_dn.0));
    let net_delta = format!(
        "{}sh",
        fmt_signed_shares_2dp(i128::from(stats.resolved_net_delta_micro()))
    );
    let stranded_sh = if stats.ledger_accounting_available {
        format!("{}sh", fmt_shares_2dp(stats.residual_stranded_shares_micro))
    } else {
        na.clone()
    };
    let dust_sh = if stats.ledger_accounting_available {
        format!("{}sh", fmt_shares_2dp(stats.residual_dust_shares_micro))
    } else {
        na.clone()
    };
    let residual_dust = fmt_count(stats.residual_dust_ticks as u64);
    let flatten_attempts = fmt_count(stats.flatten_attempts as u64);
    let flattens_raw = fmt_count(stats.flattens_executed as u64);
    let flattens = if stats.flattens_executed > 0 {
        t.yellow(&flattens_raw)
    } else {
        t.muted(&flattens_raw)
    };
    let flatten_failures_raw = fmt_count(stats.flatten_failures as u64);
    let flatten_failures = if stats.flatten_failures > 0 {
        t.bold_red(&flatten_failures_raw)
    } else {
        t.muted(&flatten_failures_raw)
    };
    let flatten_unavail = fmt_count(stats.flatten_unavailable_ticks as u64);
    let breakers_raw = fmt_count(stats.breaker_trips as u64);
    let breakers = if stats.breaker_trips > 0 {
        t.bold_red(&breakers_raw)
    } else {
        t.muted(&breakers_raw)
    };
    let feed_stale = fmt_count(stats.feed_stale_trips as u64);
    let disconnects = fmt_count(stats.feed_disconnect_events as u64);
    let out_of_order = fmt_count(stats.out_of_order_events);
    let windows = if stats.windows_total > 0 {
        format!(
            "{}/{}",
            fmt_count(stats.windows_complete as u64),
            fmt_count(stats.windows_total as u64)
        )
    } else {
        na.clone()
    };
    push_summary_section(&mut out, t, "INVENTORY & RISK");
    push_summary_row(
        &mut out,
        t,
        &[
            ("Inventory UP", &q_up),
            ("Inventory DN", &q_dn),
            ("Net delta", &net_delta),
        ],
    );
    push_summary_row(
        &mut out,
        t,
        &[
            ("Stranded sh", &stranded_sh),
            ("Dust sh", &dust_sh),
            ("Dust ticks", &residual_dust),
        ],
    );
    push_summary_row(
        &mut out,
        t,
        &[
            ("Flatten attempts", &flatten_attempts),
            ("Flattens filled", &flattens),
            ("Flatten failures", &flatten_failures),
        ],
    );
    push_summary_row(
        &mut out,
        t,
        &[
            ("Flatten unavail", &flatten_unavail),
            ("Breaker ticks", &breakers),
            ("Feed stale", &feed_stale),
        ],
    );
    push_summary_row(
        &mut out,
        t,
        &[
            ("Disconnects", &disconnects),
            ("Out-of-order", &out_of_order),
            ("Windows cmpl/all", &windows),
        ],
    );

    // 4. CANDIDATE GATE
    let gate_title = match (stats.entry_gate_enabled, stats.entry_gate_mode) {
        (true, Some(mode)) => format!("CANDIDATE GATE ({mode})"),
        (true, None) => "CANDIDATE GATE".to_string(),
        (false, _) => "CANDIDATE GATE (disabled)".to_string(),
    };
    push_summary_section(&mut out, t, &gate_title);
    if stats.entry_gate_enabled {
        let evals = fmt_count(stats.entry_gate_evals as u64);
        let acts = fmt_count(stats.entry_gate_activations as u64);
        let supprs = fmt_count(stats.entry_gate_suppressions as u64);
        let cancels = fmt_count(stats.entry_gate_cancels as u64);
        push_summary_row(
            &mut out,
            t,
            &[
                ("Evaluations", &evals),
                ("Activations", &acts),
                ("Entry suppr", &supprs),
            ],
        );
        push_summary_row(&mut out, t, &[("Resting cancels", &cancels)]);
    } else {
        push_summary_row(
            &mut out,
            t,
            &[
                ("Evaluations", &na),
                ("Activations", &na),
                ("Entry suppr", &na),
            ],
        );
        push_summary_row(&mut out, t, &[("Resting cancels", &na)]);
    }

    // 5. LATENCY
    let unit = if t.box_drawing() { "µs" } else { "us" };
    out.push_str("\n\n");
    out.push_str(&format!(
        "  {} {}\n",
        t.bold_cyan("LATENCY"),
        t.gray(&format!("(all values in {unit}; P99 colored vs target)"))
    ));
    out.push_str(&format_latency_table(
        t,
        &[
            ("Pricing", pricing_lat, PRICING_BUDGET_US),
            ("Risk", risk_lat, RISK_BUDGET_US),
            ("Total", total_lat, TOTAL_BUDGET_US),
        ],
    ));
    out
}

fn format_latency_table(t: Theme, rows: &[(&str, &LatencySummary, u64)]) -> String {
    const STAGE_W: usize = 18;
    const NUM_W: usize = 8;
    const TARGET_W: usize = 9;
    const COLS: [usize; 6] = [STAGE_W, NUM_W, NUM_W, NUM_W, NUM_W, TARGET_W];
    let (h, v, cross, corners) = if t.box_drawing() {
        ("─", "│", "┼", ("┌", "┐", "├", "┤", "└", "┘"))
    } else {
        ("-", "|", "+", ("+", "+", "+", "+", "+", "+"))
    };

    let border = |left: &str, mid: &str, right: &str| {
        let mut line = String::from("    ");
        line.push_str(left);
        for (idx, width) in COLS.iter().enumerate() {
            line.push_str(&h.repeat(width + 2));
            line.push_str(if idx + 1 == COLS.len() { right } else { mid });
        }
        line
    };
    let row = |cells: [String; 6]| {
        let mut line = String::from("    ");
        line.push_str(v);
        for (idx, (text, width)) in cells.iter().zip(COLS).enumerate() {
            line.push(' ');
            if idx == 0 {
                line.push_str(&theme::pad_visible_right(text, width));
            } else {
                line.push_str(&theme::pad_visible_left(text, width));
            }
            line.push(' ');
            line.push_str(v);
        }
        line
    };

    let (top_left, top_right, mid_left, mid_right, bot_left, bot_right) = corners;
    let mut lines = vec![
        border(top_left, cross, top_right),
        row([
            t.muted("Stage"),
            t.muted("P50"),
            t.muted("P95"),
            t.muted("P99"),
            t.muted("MAX"),
            t.muted("Target"),
        ]),
        border(mid_left, cross, mid_right),
    ];
    for (name, lat, budget) in rows {
        if lat.count == 0 {
            lines.push(row([
                (*name).to_string(),
                t.muted("n/a"),
                t.muted("n/a"),
                t.muted("n/a"),
                t.muted("n/a"),
                format!("<{budget}"),
            ]));
        } else {
            let p99_us = format!("{}", lat.p99_ns / 1_000);
            let p99_styled = if lat.p99_ns > (*budget).saturating_mul(1_000) {
                t.bold_red(&p99_us)
            } else {
                t.green(&p99_us)
            };
            lines.push(row([
                (*name).to_string(),
                format!("{}", lat.p50_ns / 1_000),
                format!("{}", lat.p95_ns / 1_000),
                p99_styled,
                format!("{}", lat.max_ns / 1_000),
                format!("<{budget}"),
            ]));
        }
    }
    lines.push(border(bot_left, cross, bot_right));
    lines.join("\n")
}

pub(crate) fn record_phase_transition_jsonl(
    jsonl: &mut JsonlWriter,
    now_ms: u64,
    mono_ns: u64,
    from_phase: Option<EpochPhase>,
    to_phase: EpochPhase,
    tau_secs: u64,
    reason: &str,
) -> Result<(), Box<dyn std::error::Error>> {
    jsonl.write_event(
        now_ms,
        mono_ns,
        "phase_transition",
        &PhaseTransitionEvent {
            from_phase,
            to_phase,
            tau_secs,
            reason: reason.to_string(),
        },
    )?;
    Ok(())
}

pub(crate) fn record_risk_tier_jsonl(
    jsonl: &mut JsonlWriter,
    now_ms: u64,
    mono_ns: u64,
    tier: RiskTier,
    utilization_u_e6: u64,
    heavy_leg: Option<Outcome>,
) -> Result<(), Box<dyn std::error::Error>> {
    jsonl.write_event(
        now_ms,
        mono_ns,
        "risk_tier",
        &RiskTierEvent {
            tier,
            utilization_u_e6,
            heavy_leg,
        },
    )?;
    Ok(())
}

pub(crate) fn record_order_action_jsonl(
    jsonl: &mut JsonlWriter,
    now_ms: u64,
    mono_ns: u64,
    outcome: Outcome,
    action: &OrderAction,
    tau_secs: u64,
    telemetry: OrderActionTelemetry<'_>,
) -> Result<(), Box<dyn std::error::Error>> {
    jsonl.write_event(
        now_ms,
        mono_ns,
        "order_action",
        &OrderActionEvent {
            outcome,
            action: action.clone(),
            tau_secs,
            phase: telemetry.phase,
            cancel_all_reason: telemetry.cancel_all_reason,
            flatten_in_flight: telemetry.flatten_in_flight,
            best_bid_up_micro: telemetry.best_bid_up.map(|p| p.0),
            best_ask_up_micro: telemetry.best_ask_up.map(|p| p.0),
            best_bid_dn_micro: telemetry.best_bid_dn.map(|p| p.0),
            best_ask_dn_micro: telemetry.best_ask_dn.map(|p| p.0),
        },
    )?;
    Ok(())
}

pub(crate) fn record_cancel_all_jsonl(
    jsonl: &mut JsonlWriter,
    now_ms: u64,
    mono_ns: u64,
    record: CancelAllRecord<'_>,
) -> Result<(), Box<dyn std::error::Error>> {
    jsonl.write_event(
        now_ms,
        mono_ns,
        "cancel_all",
        &CancelAllEvent {
            market_slug: record.market_slug,
            phase: record.phase,
            tau_secs: record.tau_secs,
            canceled_count: record.canceled_count,
            flatten_in_flight: record.flatten_in_flight,
            best_bid_up_micro: record.best_bid_up.map(|p| p.0),
            best_ask_up_micro: record.best_ask_up.map(|p| p.0),
            best_bid_dn_micro: record.best_bid_dn.map(|p| p.0),
            best_ask_dn_micro: record.best_ask_dn.map(|p| p.0),
            reason: record.reason,
        },
    )?;
    Ok(())
}

pub(crate) fn record_breaker_jsonl(
    jsonl: &mut JsonlWriter,
    now_ms: u64,
    mono_ns: u64,
    status: BreakerStatus,
    clock_offset_ms: i64,
) -> Result<(), Box<dyn std::error::Error>> {
    jsonl.write_event(
        now_ms,
        mono_ns,
        "breaker",
        &BreakerEvent {
            status,
            clock_offset_ms,
        },
    )?;
    Ok(())
}

pub(crate) fn record_entry_gate_jsonl(
    jsonl: &mut JsonlWriter,
    now_ms: u64,
    mono_ns: u64,
    event: &EntryGateEvent<'_>,
) -> Result<(), Box<dyn std::error::Error>> {
    jsonl.write_event(now_ms, mono_ns, "entry_gate", event)?;
    Ok(())
}

pub(crate) fn record_order_lifecycle_jsonl(
    jsonl: &mut JsonlWriter,
    now_ms: u64,
    mono_ns: u64,
    event: &OrderLifecycleEvent<'_>,
) -> Result<(), Box<dyn std::error::Error>> {
    jsonl.write_event(now_ms, mono_ns, "order_lifecycle", event)?;
    Ok(())
}

pub(crate) fn record_lifecycle_fill_jsonl(
    jsonl: &mut JsonlWriter,
    now_ms: u64,
    mono_ns: u64,
    market_slug: &str,
    fill: &SimFill,
    meta: FillTelemetryMeta,
) -> Result<(), Box<dyn std::error::Error>> {
    jsonl.write_event(
        now_ms,
        mono_ns,
        "fill",
        &LifecycleFillEvent {
            market_slug,
            sim_id: fill.sim_id,
            outcome: fill.outcome,
            side: fill.side.as_str(),
            price_micro: fill.price.0,
            filled_shares_micro: fill.filled_shares.0,
            fill_ts_ms: fill.fill_ts_ms,
            is_maker: fill.is_maker,
            submitted_at_ms: meta.submitted_at_ms,
            ack_at_ms: meta.ack_at_ms,
            cancel_requested_at_ms: meta.cancel_requested_at_ms,
            is_partial_fill: meta.is_partial_fill,
            order_original_size_micro: meta.order_original_size_micro,
            order_remaining_size_micro: meta.order_remaining_size_micro,
            queue_depth_state: meta.queue_depth_state,
            volume_ahead_at_submit_micro: meta.volume_ahead_at_submit_micro,
        },
    )?;
    Ok(())
}

pub(crate) fn record_lifecycle_merge_jsonl(
    jsonl: &mut JsonlWriter,
    now_ms: u64,
    mono_ns: u64,
    market_slug: &str,
    merge: &MergeEvent,
    total_merged: SharesMicro,
    provenance: MergeProvenance,
) -> Result<(), Box<dyn std::error::Error>> {
    jsonl.write_event(
        now_ms,
        mono_ns,
        "merge",
        &LifecycleMergeEvent {
            market_slug,
            merged_pairs_micro: merge.merged_pairs.0,
            avg_cost_up_micro: merge.avg_cost_up.0,
            avg_cost_dn_micro: merge.avg_cost_dn.0,
            pair_cost_micro: merge.pair_cost.0,
            realized_gain_micro: merge.realized_gain_micro,
            total_merged_micro: total_merged.0,
            source: provenance.source,
            is_maker: provenance.is_maker,
            flatten_fee_micro: provenance.flatten_fee_micro,
        },
    )?;
    Ok(())
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn record_lifecycle_flatten_jsonl(
    jsonl: &mut JsonlWriter,
    now_ms: u64,
    mono_ns: u64,
    market_slug: &str,
    outcome: Outcome,
    side: OrderSide,
    price: MicroUsdc,
    size: SharesMicro,
    requested_size: SharesMicro,
    fee_micro: u64,
    realized_pnl_micro: i64,
    submitted_at_ms: u64,
    executed_at_ms: u64,
    latency_ms: u64,
    reason: &str,
) -> Result<(), Box<dyn std::error::Error>> {
    jsonl.write_event(
        now_ms,
        mono_ns,
        "flatten",
        &LifecycleFlattenEvent {
            market_slug,
            outcome,
            side: side.as_str(),
            price_micro: price.0,
            size_micro: size.0,
            requested_size_micro: requested_size.0,
            fee_micro,
            realized_pnl_micro,
            submitted_at_ms,
            executed_at_ms,
            latency_ms,
            reason,
        },
    )?;
    Ok(())
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn record_lifecycle_flatten_unfilled_jsonl(
    jsonl: &mut JsonlWriter,
    now_ms: u64,
    mono_ns: u64,
    market_slug: &str,
    outcome: Outcome,
    side: OrderSide,
    limit_price: MicroUsdc,
    requested_size: SharesMicro,
    submitted_at_ms: u64,
    executed_at_ms: u64,
    latency_ms: u64,
    reason: &str,
) -> Result<(), Box<dyn std::error::Error>> {
    jsonl.write_event(
        now_ms,
        mono_ns,
        "flatten_unfilled",
        &LifecycleFlattenUnfilledEvent {
            market_slug,
            outcome,
            side: side.as_str(),
            limit_price_micro: limit_price.0,
            requested_size_micro: requested_size.0,
            submitted_at_ms,
            executed_at_ms,
            latency_ms,
            reason,
        },
    )?;
    Ok(())
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn record_epoch_rollover_jsonl(
    jsonl: &mut JsonlWriter,
    now_ms: u64,
    mono_ns: u64,
    expired_slug: &str,
    next_slug: Option<&str>,
    winning_outcome: Outcome,
    settlement_pnl_delta_micro: i64,
    total_realized_pnl_micro: i64,
    pairs_merged_micro: u64,
    fees_paid_micro: u64,
    estimated_rebate_micro: u64,
) -> Result<(), Box<dyn std::error::Error>> {
    jsonl.write_event(
        now_ms,
        mono_ns,
        "epoch_rollover",
        &EpochRolloverEvent {
            expired_slug,
            next_slug,
            winning_outcome,
            settlement_pnl_delta_micro,
            total_realized_pnl_micro,
            pairs_merged_micro,
            fees_paid_micro,
            estimated_rebate_micro,
        },
    )?;
    Ok(())
}

pub(crate) fn record_window_end_jsonl(
    jsonl: &mut JsonlWriter,
    now_ms: u64,
    mono_ns: u64,
    event: &WindowEndEvent<'_>,
) -> Result<(), Box<dyn std::error::Error>> {
    jsonl.write_event(now_ms, mono_ns, "window_end", event)?;
    Ok(())
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn record_lifecycle_summary_jsonl(
    jsonl: &mut JsonlWriter,
    now_ms: u64,
    mono_ns: u64,
    source: &str,
    market_slug: &str,
    candidate_id: Option<&str>,
    stats: &LifecycleReportStats,
    pricing_lat: &LatencySummary,
    risk_lat: &LatencySummary,
    total_lat: &LatencySummary,
) -> Result<(), Box<dyn std::error::Error>> {
    let net_pnl_micro = stats.net_pnl_micro();
    jsonl.write_event(
        now_ms,
        mono_ns,
        "summary",
        &LifecycleSummaryEvent {
            source,
            market_slug,
            candidate_id,
            ticks_evaluated: stats.ticks_evaluated,
            phase_transitions: stats.phase_transitions,
            orders_submitted: stats.orders_submitted,
            orders_replaced: stats.orders_replaced,
            orders_canceled: stats.orders_canceled,
            orders_held: stats.orders_held,
            flattens_executed: stats.flattens_executed,
            flatten_attempts: stats.flatten_attempts,
            flatten_failures: stats.flatten_failures,
            flatten_shares_filled_micro: stats.flatten_shares_filled_micro,
            flatten_unavailable_ticks: stats.flatten_unavailable_ticks,
            profit_cross_attempts: stats.profit_cross_attempts,
            profit_cross_filled: stats.profit_cross_filled,
            profit_cross_unfilled: stats.profit_cross_unfilled,
            profit_cross_shares_filled_micro: stats.profit_cross_shares_filled_micro,
            residual_dust_ticks: stats.residual_dust_ticks,
            breaker_trips: stats.breaker_trips,
            fills_count: stats.fills_count,
            merges_count: stats.merges_count,
            total_pairs_merged_micro: stats.total_pairs_merged.0,
            total_shares_bought_micro: stats.total_shares_bought_micro,
            volume_in_micro: stats.volume_in_micro,
            total_merge_gain_micro: stats.total_merge_gain_micro,
            positive_merge_gain_micro: stats.positive_merge_gain_micro,
            negative_merge_loss_micro: stats.negative_merge_loss_micro,
            q_up_micro: stats.final_q_up.0,
            q_dn_micro: stats.final_q_dn.0,
            net_delta_micro: stats.resolved_net_delta_micro(),
            realized_pnl_micro: stats.realized_pnl_micro(),
            unrealized_pnl_micro: stats.unrealized_pnl_micro(),
            net_pnl_micro,
            settlement_pnl_micro: stats.settlement_pnl_micro,
            fees_paid_micro: stats.fees_paid_micro,
            estimated_rebate_micro: stats.estimated_rebate_micro,
            epochs_completed: stats.epochs_completed,
            epoch_rollovers: stats.epoch_rollovers,
            rpm_60s: stats.rpm_60s,
            fill_ratio: stats.fill_ratio,
            posted_shares_micro: stats.posted_shares_micro,
            filled_shares_micro: stats.filled_shares_micro,
            markout_1s_bps: stats.markout_1s_bps,
            markout_5s_bps: stats.markout_5s_bps,
            markout_1s_samples: stats.markout_1s_samples,
            markout_5s_samples: stats.markout_5s_samples,
            markout_1s_micro: stats.markout_1s_micro,
            markout_5s_micro: stats.markout_5s_micro,
            ledger_accounting_available: stats.ledger_accounting_available,
            entry_gate_evals: stats.entry_gate_evals,
            entry_gate_activations: stats.entry_gate_activations,
            entry_gate_suppressions: stats.entry_gate_suppressions,
            entry_gate_cancels: stats.entry_gate_cancels,
            partial_fills_count: stats.partial_fills_count,
            full_fills_count: stats.full_fills_count,
            unknown_depth_submissions: stats.unknown_depth_submissions,
            cancel_latency_samples: stats.cancel_latency_samples,
            max_cancel_latency_ms: stats.max_cancel_latency_ms,
            feed_stale_trips: stats.feed_stale_trips,
            feed_disconnect_events: stats.feed_disconnect_events,
            out_of_order_events: stats.out_of_order_events,
            incomplete_window_mtm_pnl_micro: stats.incomplete_window_mtm_pnl_micro,
            windows_total: stats.windows_total,
            windows_complete: stats.windows_complete,
            windows_incomplete: stats.windows_incomplete,
            residual_dust_shares_micro: stats.residual_dust_shares_micro,
            residual_stranded_shares_micro: stats.residual_stranded_shares_micro,
            reconciliation_diff_micro: stats.reconciliation_diff_micro,
            pricing_latency: *pricing_lat,
            risk_latency: *risk_lat,
            total_latency: *total_lat,
            kelly_initial_bankroll_micro: stats.kelly_initial_bankroll_micro,
            kelly_final_bankroll_micro: stats.kelly_final_bankroll_micro,
            kelly_peak_bankroll_micro: stats.kelly_peak_bankroll_micro,
            kelly_max_drawdown_pct: stats.kelly_max_drawdown_pct,
            kelly_final_v_max_micro: stats.kelly_final_v_max_micro,
            kelly_final_f_eff: stats.kelly_final_f_eff,
            kelly_final_regime: stats.kelly_final_regime,
        },
    )?;
    jsonl.flush()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use risk_lifecycle::CancelReason;

    fn sample_row<'a>(
        now_ms: u64,
        tau_secs: u64,
        action_up: &'a OrderAction,
        action_dn: &'a OrderAction,
    ) -> LifecycleStepRow<'a> {
        LifecycleStepRow {
            now_ms,
            tau_secs,
            phase: EpochPhase::ActiveQuoting,
            tier: RiskTier::Tier1Normal,
            u_e6: 120_000,
            breaker: BreakerStatus::ArmActive,
            q_up: SharesMicro::from_raw(20 * 1_000_000),
            q_dn: SharesMicro::ZERO,
            net_delta: 20,
            quote: QuoteOutput::Active {
                bid_up: Some(MicroUsdc(500_000)),
                bid_dn: Some(MicroUsdc(470_000)),
                pair_cost_micro: Some(MicroUsdc(970_000)),
                gross_margin_bps: Some(300),
            },
            suppression_ctx: None,
            entry_gate: None,
            spot_usd: Some(90_014.0),
            strike_usd: Some(90_000.0),
            resting_bid_up: Some(MicroUsdc(500_000)),
            resting_bid_dn: Some(MicroUsdc(470_000)),
            avg_cost_up: None,
            avg_cost_dn: None,
            net_pnl_micro: Some(200_000),
            action_up,
            action_dn,
            cancel_all_reason: None,
            flatten_in_flight: false,
            best_bid_up: Some(MicroUsdc(510_000)),
            best_ask_up: Some(MicroUsdc(520_000)),
            best_bid_dn: Some(MicroUsdc(480_000)),
            best_ask_dn: Some(MicroUsdc(490_000)),
            pricing_ns: 12_000,
            risk_ns: 4_000,
        }
    }

    #[test]
    fn stream_helpers_format_sizes_and_cents() {
        assert_eq!(fmt_shares_3dp(SharesMicro::from_raw(5_000_000)), "5");
        assert_eq!(fmt_shares_3dp(SharesMicro::from_raw(10_000)), "0.01");
        assert_eq!(fmt_shares_3dp(SharesMicro::from_raw(2_500_000)), "2.5");
        assert_eq!(fmt_shares_3dp(SharesMicro::from_raw(1_234_560)), "1.234");
        assert_eq!(fmt_shares_2dp(0), "0");
        assert_eq!(fmt_shares_2dp(1_500_000), "1.5");
        assert_eq!(fmt_shares_2dp(20_000_000), "20");
        assert_eq!(fmt_shares_2dp(1_250_000), "1.25");
        assert_eq!(fmt_signed_shares_2dp(0), "0");
        assert_eq!(fmt_signed_shares_2dp(20_000_000), "+20");
        assert_eq!(fmt_signed_shares_2dp(-1_500_000), "-1.5");
        assert_eq!(Theme::fmt_cents(Some(MicroUsdc(500_000))), "50¢");
        assert_eq!(Theme::fmt_cents(Some(MicroUsdc(550_000))), "55¢");
        assert_eq!(Theme::fmt_cents(Some(MicroUsdc(555_000))), "55.5¢");
    }

    #[test]
    fn stream_rows_share_canonical_badge_columns() {
        let t = Theme::plain();
        let order = row_prefix(
            t,
            "00:00:00Z",
            300,
            Some(Badge::Order),
            Some(MidColumn::Phase(EpochPhase::ActiveQuoting)),
            Some(RiskTier::Tier1Normal),
        );
        let latency = row_prefix(t, "00:00:00Z", 300, Some(Badge::Latency), None, None);
        let heartbeat = row_prefix(
            t,
            "00:00:00Z",
            300,
            Some(Badge::Heartbeat),
            Some(MidColumn::Phase(EpochPhase::ActiveQuoting)),
            Some(RiskTier::Tier1Normal),
        );
        assert_eq!(order.chars().count(), latency.chars().count());
        assert_eq!(order.chars().count(), heartbeat.chars().count());
        assert_eq!(
            visible_col(&heartbeat, "[QUOTE]"),
            visible_col(&order, "[QUOTE]")
        );
        assert_eq!(visible_col(&heartbeat, "[T1]"), visible_col(&order, "[T1]"));
    }

    /// Visible character offset of `needle` in `line`, ignoring ANSI styling.
    fn visible_col(line: &str, needle: &str) -> usize {
        let plain = crate::width::strip_ansi(line);
        let byte = plain.find(needle).expect("column marker present");
        plain[..byte].chars().count()
    }

    /// Picks the row carrying `badge` out of a reporter tick.
    fn row_with(lines: Vec<String>, badge: &str) -> String {
        lines
            .into_iter()
            .find(|line| crate::width::strip_ansi(line).contains(badge))
            .expect("row kind emitted")
    }

    /// Rendered column positions of the body separators (`|` / `│`), ANSI-free.
    fn bar_cols(line: &str) -> Vec<usize> {
        crate::width::strip_ansi(line)
            .chars()
            .enumerate()
            .filter_map(|(idx, ch)| matches!(ch, '|' | '│').then_some(idx))
            .collect()
    }

    #[test]
    fn every_stream_row_kind_shares_one_column_contract() {
        let hold = OrderAction::Hold;
        let base_ms = 1_795_345_200_000_u64;
        let submit_up = OrderAction::SubmitNew {
            outcome: Outcome::Up,
            price: MicroUsdc(200_000),
            size: SharesMicro::from_raw(20 * 1_000_000),
        };

        let mut rep = LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, Theme::plain());
        let heartbeat = row_with(
            rep.format_step(&sample_row(base_ms, 300, &hold, &hold)),
            "[BEAT]",
        );
        let order = row_with(
            rep.format_step(&sample_row(base_ms + 100, 299, &submit_up, &hold)),
            "[ORDER]",
        );

        let mut breach = sample_row(base_ms + 200, 298, &hold, &hold);
        breach.risk_ns = RISK_BUDGET_US * 1_000 + 1;
        let latency = row_with(rep.format_step(&breach), "[LATENCY]");

        let mut paused = sample_row(base_ms + 300, 297, &hold, &hold);
        paused.quote = QuoteOutput::Suppressed(SuppressionReason::WarmingUp);
        let suppression = row_with(rep.format_step(&paused), "[PAUSE]");
        let resume = row_with(
            rep.format_step(&sample_row(base_ms + 400, 296, &hold, &hold)),
            "[RESUME]",
        );

        let fill = SimFill {
            sim_id: 12,
            outcome: Outcome::Up,
            side: OrderSide::Buy,
            price: MicroUsdc(480_000),
            filled_shares: SharesMicro::from_raw(20_000_000),
            fill_ts_ms: base_ms,
            is_maker: true,
        };
        let fill_row = format_fill_line(
            Theme::plain(),
            base_ms,
            300,
            RiskTier::Tier1Normal,
            FillImpact {
                fill: &fill,
                q_up: SharesMicro::from_raw(20_000_000),
                q_dn: SharesMicro::ZERO,
                realized_pnl_micro: 0,
            },
        );
        let breaker = format_breaker_line(Theme::plain(), base_ms, 300, BreakerStatus::ArmActive);

        let rows = [
            ("heartbeat", heartbeat.as_str(), "[BEAT]"),
            ("order", order.as_str(), "[ORDER]"),
            ("latency", latency.as_str(), "[LATENCY]"),
            ("suppression", suppression.as_str(), "[PAUSE]"),
            ("resume", resume.as_str(), "[RESUME]"),
            ("fill", fill_row.as_str(), "[FILL]"),
            ("breaker", breaker.as_str(), "[BREAKER]"),
        ];

        let badge_col = visible_col(heartbeat.as_str(), "[BEAT]");
        for (kind, line, badge) in rows {
            assert_eq!(
                visible_col(line, badge),
                badge_col,
                "{kind} badge column drifted"
            );
            assert!(
                crate::width::visible_width(line) <= TERMINAL_WIDTH,
                "{kind} row exceeds {TERMINAL_WIDTH} visible chars"
            );
        }

        // Tier/mid-badge cells start in one shared column across heartbeat, order, pause, resume, and fill rows.
        let tier_col = visible_col(heartbeat.as_str(), "[T1]");
        assert_eq!(visible_col(order.as_str(), "[T1]"), tier_col);
        assert_eq!(visible_col(fill_row.as_str(), "[T1]"), tier_col);

        // Both-leg pause rows and breaker rows keep the first separator column aligned with `[ORDER]`.
        let order_bars = bar_cols(order.as_str());
        assert!(
            !order_bars.is_empty(),
            "order row lost its separator: {order}"
        );
        assert_eq!(
            bar_cols(breaker.as_str())[0],
            order_bars[0],
            "breaker column drifted"
        );
        // Pause/Resume reason text begins cleanly at the same column as `[ORDER]` UP leg (`order_start`).
        let order_leg_start = visible_col(order.as_str(), "UP:");
        assert_eq!(
            visible_col(suppression.as_str(), "Warming up"),
            order_leg_start
        );
        assert_eq!(
            visible_col(resume.as_str(), "UP & DN active"),
            order_leg_start
        );
    }

    #[test]
    fn stream_mode_suppresses_10hz_hold_noise_and_respects_heartbeat_cadence() {
        let mut rep = LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, Theme::plain());
        let hold = OrderAction::Hold;
        let base_ms = 1_795_345_200_000_u64;

        // Tick 0: initial heartbeat emitted.
        let l0 = rep.format_step(&sample_row(base_ms, 300, &hold, &hold));
        assert_eq!(l0.len(), 1);
        assert!(l0[0].contains("[QUOTE]"));
        assert!(l0[0].contains("[BEAT]"));
        assert!(l0[0].contains("BTC: +$14 (+0.02%)"));
        assert!(l0[0].contains("Book: 51/52-48/49"));
        assert!(l0[0].contains("Quote: 50/47"));
        assert!(l0[0].contains("Holding: 20/0 (Δ+20)"));
        assert!(l0[0].contains("P&L: +$0.20"));
        assert!(l0[0].contains("Gate:--"));
        assert!(l0[0].contains("Feed:OK"));
        assert!(!l0[0].contains("bp"));
        assert!(
            l0[0].chars().count() <= TERMINAL_WIDTH,
            "heartbeat must not wrap: {} -> {}",
            l0[0].chars().count(),
            l0[0]
        );

        // 100ms..14900ms idle Hold ticks emit no heartbeats (10s latency check excluded).
        for offset in (100..DEFAULT_HEARTBEAT_MS).step_by(100) {
            let lines = rep.format_step(&sample_row(base_ms + offset, 299, &hold, &hold));
            assert!(
                lines.iter().all(|l| !l.contains("[BEAT]")),
                "unexpected heartbeat at +{offset}ms: {lines:?}"
            );
        }

        // At +15000ms: next heartbeat fires.
        let l15 = rep.format_step(&sample_row(
            base_ms + DEFAULT_HEARTBEAT_MS,
            285,
            &hold,
            &hold,
        ));
        assert!(l15.iter().any(|l| l.contains("[BEAT]")));

        // MandatoryFlatten keeps the same 15s cadence (no 1s spam).
        let mut flatten_row = sample_row(base_ms + DEFAULT_HEARTBEAT_MS + 1_000, 28, &hold, &hold);
        flatten_row.phase = EpochPhase::MandatoryFlatten;
        assert!(
            rep.format_step(&flatten_row)
                .iter()
                .all(|l| !l.contains("[BEAT]"))
        );

        flatten_row.now_ms = base_ms + DEFAULT_HEARTBEAT_MS * 2;
        let lf = rep.format_step(&flatten_row);
        assert!(
            lf.iter()
                .any(|l| l.contains("[BEAT]") && l.contains("[FLATTEN]"))
        );

        // Custom override `--heartbeat-secs 5` fires at +5s.
        let mut custom = LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, Theme::plain())
            .with_heartbeat_secs(5);
        assert_eq!(
            custom
                .format_step(&sample_row(base_ms, 300, &hold, &hold))
                .len(),
            1
        );
        assert!(
            custom
                .format_step(&sample_row(base_ms + 4_900, 295, &hold, &hold))
                .is_empty()
        );
        assert_eq!(
            custom
                .format_step(&sample_row(base_ms + 5_000, 295, &hold, &hold))
                .len(),
            1
        );
    }

    #[test]
    fn stream_mode_emits_immediately_on_actions_suppressions_and_latency_breaches() {
        let mut rep = LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, Theme::plain());
        let hold = OrderAction::Hold;
        let base_ms = 1_795_345_200_000_u64;

        // Seed initial heartbeat.
        assert_eq!(
            rep.format_step(&sample_row(base_ms, 300, &hold, &hold))
                .len(),
            1
        );

        // Suppression start emits immediately; repeat is deduplicated; change emits; resume emits.
        let mut suppr_row = sample_row(base_ms + 200, 300, &hold, &hold);
        suppr_row.quote = QuoteOutput::Suppressed(SuppressionReason::WarmingUp);
        let s1 = rep.format_step(&suppr_row);
        assert_eq!(s1.len(), 1);
        assert!(s1[0].contains("[PAUSE]"));
        assert!(!s1[0].contains("Quoting paused"));
        assert!(s1[0].contains("Warming up"));

        suppr_row.now_ms = base_ms + 300;
        assert!(rep.format_step(&suppr_row).is_empty());

        suppr_row.now_ms = base_ms + 400;
        suppr_row.quote = QuoteOutput::Suppressed(SuppressionReason::CrossedOrderBook);
        let s2 = rep.format_step(&suppr_row);
        assert_eq!(s2.len(), 1);
        assert!(s2[0].contains("Warming up"));
        assert!(s2[0].contains("Crossed order book"));

        let resume_row = sample_row(base_ms + 500, 299, &hold, &hold);
        let r1 = rep.format_step(&resume_row);
        assert_eq!(r1.len(), 1);
        assert!(r1[0].contains("[RESUME]"));
        assert!(!r1[0].contains("Quoting resumed"));
        assert!(r1[0].contains("UP & DN active"));

        // Order action emits immediately between heartbeats.
        let submit = OrderAction::SubmitNew {
            outcome: Outcome::Up,
            price: MicroUsdc(500_000),
            size: SharesMicro::from_raw(20 * 1_000_000),
        };
        let cancel = OrderAction::Cancel {
            outcome: Outcome::Down,
            order_id: "ord-1".to_string(),
            reason: CancelReason::RiskSuppressed,
        };
        let act_lines = rep.format_step(&sample_row(base_ms + 600, 299, &submit, &cancel));
        assert_eq!(act_lines.len(), 1);
        assert!(act_lines[0].contains("[ORDER]"));
        assert!(act_lines[0].contains("[MIXED]"));
        assert!(act_lines[0].contains("UP: Submit 20 @ 50¢"));
        assert!(act_lines[0].contains("DN: Cancel"));
        assert!(act_lines[0].contains("Risk suppressed"));

        let replace = OrderAction::CancelAndReplace {
            outcome: Outcome::Down,
            old_order_id: "ord-2".to_string(),
            new_price: MicroUsdc(370_000),
            new_size: SharesMicro::from_raw(20 * 1_000_000),
            reason: CancelReason::DeadbandDrift,
        };
        let rep_lines = rep.format_step(&sample_row(base_ms + 650, 299, &hold, &replace));
        assert_eq!(rep_lines.len(), 1);
        assert!(rep_lines[0].contains("[ORDER]"));
        assert!(rep_lines[0].contains("[REPLACE]"));
        assert!(rep_lines[0].contains("UP: Hold @ 50¢"));
        assert!(rep_lines[0].contains("DN: 20 @ ~47¢~"));
        assert!(rep_lines[0].contains("37¢"));
        assert!(rep_lines[0].contains("Price drift (>deadband)"));

        // Paired requote tracks prior SubmitNew prices in both plain and styled modes.
        for (mode_idx, theme) in [Theme::plain(), Theme::styled()].into_iter().enumerate() {
            let mut paired_rep = LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, theme);
            let sub_up = OrderAction::SubmitNew {
                outcome: Outcome::Up,
                price: MicroUsdc(500_000),
                size: SharesMicro::from_raw(20 * 1_000_000),
            };
            let sub_dn = OrderAction::SubmitNew {
                outcome: Outcome::Down,
                price: MicroUsdc(480_000),
                size: SharesMicro::from_raw(20 * 1_000_000),
            };
            let sub_lines = paired_rep.format_step(&sample_row(base_ms, 300, &sub_up, &sub_dn));
            assert!(crate::width::strip_ansi(&sub_lines[0]).contains("[SUBMIT]"));

            let req_up = OrderAction::CancelAndReplace {
                outcome: Outcome::Up,
                old_order_id: "ord-u".to_string(),
                new_price: MicroUsdc(494_800),
                new_size: SharesMicro::from_raw(20 * 1_000_000),
                reason: CancelReason::DeadbandDrift,
            };
            let req_dn = OrderAction::CancelAndReplace {
                outcome: Outcome::Down,
                old_order_id: "ord-d".to_string(),
                new_price: MicroUsdc(465_200),
                new_size: SharesMicro::from_raw(20 * 1_000_000),
                reason: CancelReason::DeadbandDrift,
            };
            let lines = paired_rep.format_step(&sample_row(base_ms + 100, 299, &req_up, &req_dn));
            assert_eq!(lines.len(), 1);
            if mode_idx == 0 {
                assert!(lines[0].contains("[REPLACE]"));
                assert!(lines[0].contains("UP: 20 @ ~50¢~"));
                assert!(lines[0].contains("49.48¢"));
                assert!(lines[0].contains("DN: 20 @ ~48¢~"));
                assert!(lines[0].contains("46.52¢"));
                assert!(lines[0].contains("Price drift (>deadband)"));
            } else {
                assert!(lines[0].contains("\x1b[2;9m50¢\x1b[0m"));
                assert!(lines[0].contains("\x1b[2;9m48¢\x1b[0m"));
                assert!(lines[0].contains("\x1b[90mPrice drift (>deadband)\x1b[0m"));
            }
        }

        // Same-price CancelAndReplace (e.g. size-only ExcessiveSize) omits redundant strikethrough.
        let mut size_only_rep =
            LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, Theme::plain());
        let sub_same = OrderAction::SubmitNew {
            outcome: Outcome::Up,
            price: MicroUsdc(500_000),
            size: SharesMicro::from_raw(20 * 1_000_000),
        };
        size_only_rep.format_step(&sample_row(base_ms, 300, &sub_same, &hold));
        let resize_up = OrderAction::CancelAndReplace {
            outcome: Outcome::Up,
            old_order_id: "ord-u".to_string(),
            new_price: MicroUsdc(500_000),
            new_size: SharesMicro::from_raw(10 * 1_000_000),
            reason: CancelReason::ExcessiveSize,
        };
        let resize_lines =
            size_only_rep.format_step(&sample_row(base_ms + 100, 299, &resize_up, &hold));
        assert_eq!(resize_lines.len(), 1);
        assert!(resize_lines[0].contains("[REPLACE]"));
        assert!(resize_lines[0].contains("UP: 10 @ 50¢"));
        assert!(resize_lines[0].contains("DN: Hold @ 47¢"));
        assert!(resize_lines[0].contains("Size exceeds risk cap"));
        assert!(!resize_lines[0].contains("~50¢~"));

        // Epoch rollover reset clears cached prior quote prices so stale prices do not leak.
        size_only_rep.reset_epoch();
        let post_reset_req = OrderAction::CancelAndReplace {
            outcome: Outcome::Up,
            old_order_id: "ord-u2".to_string(),
            new_price: MicroUsdc(480_000),
            new_size: SharesMicro::from_raw(10 * 1_000_000),
            reason: CancelReason::ExcessiveSize,
        };
        let mut next_epoch_row = sample_row(base_ms + 200, 300, &post_reset_req, &hold);
        next_epoch_row.resting_bid_up = None;
        let post_reset = size_only_rep.format_step(&next_epoch_row);
        assert_eq!(post_reset.len(), 2);
        assert!(post_reset[0].contains("UP: 10 @ 48¢"));
        assert!(post_reset[0].contains("DN: Hold @ 47¢"));
        assert!(post_reset[0].contains("Size exceeds risk cap"));
        assert!(!post_reset[0].contains("~"));

        // Latency breach emits immediately.
        let mut lat_row = sample_row(base_ms + 700, 299, &hold, &hold);
        lat_row.pricing_ns = 31_000;
        let lat_lines = rep.format_step(&lat_row);
        assert_eq!(lat_lines.len(), 1);
        assert!(lat_lines[0].contains("[LATENCY]"));
        assert!(lat_lines[0].contains("31us"));
        assert!(lat_lines[0].contains("Pricing"));
    }

    #[test]
    fn raw_mode_prints_every_tick_and_theme_toggles_ansi() {
        let hold = OrderAction::Hold;
        let row = sample_row(1_795_345_200_000, 300, &hold, &hold);

        let mut plain_raw = LifecycleStreamReporter::new(LifecycleDisplayMode::Raw, Theme::plain());
        let p1 = plain_raw.format_step(&row);
        let p2 = plain_raw.format_step(&row);
        assert_eq!(p1.len(), 1);
        assert_eq!(p2.len(), 1);
        assert!(!p1[0].contains('\x1b'));
        assert!(p1[0].contains("Hold"));

        let mut styled_raw =
            LifecycleStreamReporter::new(LifecycleDisplayMode::Raw, Theme::styled());
        let s1 = styled_raw.format_step(&row);
        assert_eq!(s1.len(), 1);
        assert!(s1[0].contains('\x1b'));
    }

    #[test]
    fn stream_mode_emits_cancel_all_clear_notice_and_deduplicates_repeats() {
        let mut rep = LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, Theme::plain());
        let hold = OrderAction::Hold;
        let base_ms = 1_795_345_200_000_u64;

        // Seed initial heartbeat with cancel_all_reason = None.
        assert_eq!(
            rep.format_step(&sample_row(base_ms, 300, &hold, &hold))
                .len(),
            1
        );

        // Transition None -> Some("circuit_breaker"): emits [ORDER] with reason.
        let mut active_row = sample_row(base_ms + 100, 300, &hold, &hold);
        active_row.cancel_all_reason = Some("circuit_breaker");
        let l1 = rep.format_step(&active_row);
        assert_eq!(l1.len(), 1);
        assert!(l1[0].contains("[ORDER]"));
        assert!(l1[0].contains("circuit breaker"));

        // Repeated Some("circuit_breaker") stays silent.
        active_row.now_ms = base_ms + 200;
        assert!(rep.format_step(&active_row).is_empty());

        // Transition Some("circuit_breaker") -> Some("stale_feed"): emits [ORDER] with new reason.
        active_row.now_ms = base_ms + 300;
        active_row.cancel_all_reason = Some("stale_feed");
        let l2 = rep.format_step(&active_row);
        assert_eq!(l2.len(), 1);
        assert!(l2[0].contains("stale feed"));

        // Transition Some("stale_feed") -> None: emits recovery/clear notice.
        let cleared_row = sample_row(base_ms + 400, 299, &hold, &hold);
        let l3 = rep.format_step(&cleared_row);
        assert_eq!(l3.len(), 1);
        assert!(l3[0].contains("[RESUME]"));
        assert!(l3[0].contains("Cancel-all cleared (was stale feed)"));

        // Repeated None stays silent.
        assert!(
            rep.format_step(&sample_row(base_ms + 500, 299, &hold, &hold))
                .is_empty()
        );
    }

    #[test]
    fn stream_mode_detects_sub_microsecond_latency_breaches() {
        let mut rep = LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, Theme::plain());
        let hold = OrderAction::Hold;
        let base_ms = 1_795_345_200_000_u64;

        // Seed initial heartbeat.
        assert_eq!(
            rep.format_step(&sample_row(base_ms, 300, &hold, &hold))
                .len(),
            1
        );

        // Exact pricing (25us) and risk (10us) budgets stay silent.
        let mut exact_row = sample_row(base_ms + 100, 300, &hold, &hold);
        exact_row.pricing_ns = PRICING_BUDGET_US * 1_000;
        exact_row.risk_ns = RISK_BUDGET_US * 1_000;
        assert!(rep.format_step(&exact_row).is_empty());

        // Pricing +1ns over budget (25_001ns) triggers [LATENCY] event.
        let mut pricing_over = sample_row(base_ms + 200, 300, &hold, &hold);
        pricing_over.pricing_ns = PRICING_BUDGET_US * 1_000 + 1;
        pricing_over.risk_ns = 4_000;
        let p_lines = rep.format_step(&pricing_over);
        assert_eq!(p_lines.len(), 1);
        assert!(p_lines[0].contains("[LATENCY]"));
        assert!(p_lines[0].contains("25.001us"));
        assert!(p_lines[0].contains("Pricing"));

        // Risk +1ns over budget (10_001ns) triggers [LATENCY] event.
        let mut risk_over = sample_row(base_ms + 300, 300, &hold, &hold);
        risk_over.pricing_ns = 10_000;
        risk_over.risk_ns = RISK_BUDGET_US * 1_000 + 1;
        let r_lines = rep.format_step(&risk_over);
        assert_eq!(r_lines.len(), 1);
        assert!(r_lines[0].contains("[LATENCY]"));
        assert!(r_lines[0].contains("10.001us"));
        assert!(r_lines[0].contains("Risk"));
    }

    #[test]
    fn heartbeat_pipe_columns_align_across_varying_rows_plain_and_styled() {
        let hold = OrderAction::Hold;
        let base_ms = 1_795_345_200_000_u64;

        let mut row1 = sample_row(base_ms, 178, &hold, &hold);
        row1.u_e6 = 20_000;
        row1.best_bid_up = Some(MicroUsdc(210_000));
        row1.best_ask_up = Some(MicroUsdc(220_000));
        row1.best_bid_dn = Some(MicroUsdc(780_000));
        row1.best_ask_dn = Some(MicroUsdc(790_000));
        row1.resting_bid_up = Some(MicroUsdc(210_000));
        row1.resting_bid_dn = Some(MicroUsdc(740_000));
        row1.net_pnl_micro = Some(157_800);

        let mut row2 = sample_row(base_ms + DEFAULT_HEARTBEAT_MS, 173, &hold, &hold);
        row2.phase = EpochPhase::PreExpiryLockout;
        row2.tier = RiskTier::Tier2ModerateSkew;
        row2.u_e6 = 455_000;
        row2.spot_usd = Some(89_971.0);
        row2.best_bid_up = None;
        row2.best_ask_up = Some(MicroUsdc(10_000));
        row2.best_bid_dn = Some(MicroUsdc(990_000));
        row2.best_ask_dn = None;
        row2.resting_bid_up = None;
        row2.resting_bid_dn = Some(MicroUsdc(780_000));
        row2.q_up = SharesMicro::ZERO;
        row2.q_dn = SharesMicro::from_raw(1_500_000);
        row2.net_delta = -1;
        row2.net_pnl_micro = Some(-202_800);

        let mut row3 = sample_row(base_ms + DEFAULT_HEARTBEAT_MS * 2, 28, &hold, &hold);
        row3.phase = EpochPhase::MandatoryFlatten;
        row3.tier = RiskTier::Tier3OneSided;
        row3.u_e6 = 800_000;
        row3.spot_usd = None;
        row3.best_bid_up = None;
        row3.best_ask_up = None;
        row3.best_bid_dn = Some(MicroUsdc(500_000));
        row3.best_ask_dn = Some(MicroUsdc(510_000));
        row3.resting_bid_up = Some(MicroUsdc(500_000));
        row3.resting_bid_dn = None;
        row3.q_up = SharesMicro::from_raw(20_250_000);
        row3.q_dn = SharesMicro::from_raw(10_500_000);
        row3.net_delta = 9;
        row3.net_pnl_micro = Some(0);

        let mut row4 = sample_row(base_ms + DEFAULT_HEARTBEAT_MS * 3, 5, &hold, &hold);
        row4.phase = EpochPhase::TerminalLockout;
        row4.tier = RiskTier::Tier4HardStop;
        row4.u_e6 = 1_000_000;
        row4.spot_usd = Some(88_766.0);
        row4.resting_bid_up = Some(MicroUsdc(500_000));
        row4.resting_bid_dn = Some(MicroUsdc(500_000));
        row4.q_up = SharesMicro::ZERO;
        row4.q_dn = SharesMicro::ZERO;
        row4.net_delta = 0;
        row4.net_pnl_micro = Some(1_234_567);

        let mut row5 = sample_row(base_ms + DEFAULT_HEARTBEAT_MS * 4, 140, &hold, &hold);
        row5.u_e6 = 200_000;
        row5.spot_usd = None;
        row5.best_bid_up = Some(MicroUsdc(473_318));
        row5.best_ask_up = Some(MicroUsdc(503_318));
        row5.best_bid_dn = Some(MicroUsdc(466_682));
        row5.best_ask_dn = Some(MicroUsdc(496_682));
        row5.resting_bid_up = Some(MicroUsdc(499_439));
        row5.resting_bid_dn = Some(MicroUsdc(465_196));
        row5.q_up = SharesMicro::from_raw(1_000_250_000);
        row5.q_dn = SharesMicro::ZERO;
        row5.net_delta = 1_000;
        row5.net_pnl_micro = Some(0);

        let pipe_cols = |line: &str| -> Vec<usize> {
            crate::width::strip_ansi(line)
                .chars()
                .enumerate()
                .filter_map(|(idx, ch)| matches!(ch, '|' | '│').then_some(idx))
                .collect()
        };

        for theme in [Theme::plain(), Theme::styled()] {
            let mut rep = LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, theme);
            let header = format_stream_header(theme);
            let expected_pipes = pipe_cols(&header);
            assert_eq!(expected_pipes.len(), 5, "header must contain 5 separators");

            let lines: Vec<String> = [&row1, &row2, &row3, &row4, &row5]
                .into_iter()
                .map(|row| {
                    let emitted = rep.format_step(row);
                    assert!(!emitted.is_empty());
                    // Heartbeats are always emitted last; a periodic latency row may precede them.
                    emitted.into_iter().last().expect("heartbeat emitted")
                })
                .collect();

            let stripped_r2 = crate::width::strip_ansi(&lines[1]);
            assert!(stripped_r2.contains("Holding: 0/1.5"));
            assert!(stripped_r2.contains("Book: --/1"));
            assert!(stripped_r2.contains("99/--"));
            assert!(stripped_r2.contains("Quote: --/78"));

            let stripped_r3 = crate::width::strip_ansi(&lines[2]);
            assert!(stripped_r3.contains("Holding: 20.25/10.5"));

            let stripped_r4 = crate::width::strip_ansi(&lines[3]);
            assert!(stripped_r4.contains("Holding: 0/0"));
            assert!(stripped_r4.contains("Quote: 50/50"));

            let stripped_r5 = crate::width::strip_ansi(&lines[4]);
            assert!(stripped_r5.contains("Book: 47/50"));
            assert!(stripped_r5.contains("47/50"));
            assert!(stripped_r5.contains("Quote: 50/47"));
            assert!(stripped_r5.contains("Holding: 1000.25/0"));

            let beat_col = lines[0]
                .find("[BEAT]")
                .map(|i| lines[0][..i].chars().count());
            for (idx, line) in lines.iter().enumerate() {
                let plain = crate::width::strip_ansi(line);
                assert_eq!(
                    plain.matches(['|', '│']).count(),
                    expected_pipes.len(),
                    "row {idx} separator count drifted: {plain}"
                );
                assert!(
                    plain.chars().count() <= TERMINAL_WIDTH,
                    "row {idx} wraps ({} chars): {plain}",
                    plain.chars().count()
                );
                assert_eq!(
                    line.find("[BEAT]").map(|i| line[..i].chars().count()),
                    beat_col,
                    "row {idx} event column drifted: {plain}"
                );
            }
        }
    }
    #[test]
    fn latency_rows_are_throttled_and_breaches_print_immediately() {
        let hold = OrderAction::Hold;
        let base_ms = 1_795_345_200_000_u64;
        let mut rep = LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, Theme::plain());

        // Tick 0: heartbeat only; the throttle window is seeded here.
        let first = rep.format_step(&sample_row(base_ms, 300, &hold, &hold));
        assert_eq!(first.len(), 1);
        assert!(first[0].contains("[BEAT]"));

        // +5s: both heartbeat (15s) and nominal latency (10s) stay quiet.
        let mid = rep.format_step(&sample_row(base_ms + 5_000, 295, &hold, &hold));
        assert!(mid.is_empty());

        // +10s: periodic latency health check returns (no heartbeat yet at 10s).
        let periodic = rep.format_step(&sample_row(base_ms + 10_000, 290, &hold, &hold));
        assert_eq!(periodic.len(), 1);
        assert!(periodic[0].contains("[LATENCY]"));
        assert!(!periodic[0].contains(">"));

        // A breach is never throttled when severe (>2x budget).
        let mut breach = sample_row(base_ms + 10_100, 289, &hold, &hold);
        breach.risk_ns = RISK_BUDGET_US * 1_000 + 1;
        let breach_lines = rep.format_step(&breach);
        assert_eq!(breach_lines.len(), 1);
        assert!(breach_lines[0].contains("Risk >10us"));

        // `--verbose-latency` restores per-tick rows.
        let mut verbose =
            LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, Theme::plain())
                .with_verbose_latency(true);
        assert_eq!(
            verbose
                .format_step(&sample_row(base_ms, 300, &hold, &hold))
                .len(),
            2
        );
        assert_eq!(
            verbose
                .format_step(&sample_row(base_ms + 100, 299, &hold, &hold))
                .len(),
            1
        );
    }

    #[test]
    fn stream_rows_stay_within_a_standard_terminal_width_in_plain_and_styled_modes() {
        let hold = OrderAction::Hold;
        let replace = OrderAction::CancelAndReplace {
            outcome: Outcome::Down,
            old_order_id: "ord-2".to_string(),
            new_price: MicroUsdc(320_000),
            new_size: SharesMicro::from_raw(20 * 1_000_000),
            reason: CancelReason::DeadbandDrift,
        };
        let base_ms = 1_795_345_200_000_u64;

        for theme in [Theme::plain(), Theme::styled()] {
            let mut rep = LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, theme);
            for (idx, line) in rep
                .format_step(&sample_row(base_ms, 101, &hold, &replace))
                .iter()
                .enumerate()
            {
                assert!(
                    theme::visible_width(line) <= TERMINAL_WIDTH,
                    "styled line {idx} exceeds {TERMINAL_WIDTH} visible chars: {}",
                    theme::visible_width(line)
                );
            }
            let suppr_lines = {
                let mut rep = LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, theme);
                let mut row = sample_row(base_ms, 240, &hold, &hold);
                row.quote = QuoteOutput::Suppressed(SuppressionReason::BothLegsSuppressed);
                rep.format_step(&row)
            };
            for line in &suppr_lines {
                assert!(
                    theme::visible_width(line) <= TERMINAL_WIDTH,
                    "suppression wraps: {line}"
                );
            }
            assert!(crate::width::strip_ansi(&suppr_lines[0]).contains("[PAUSE]"));
            assert!(!crate::width::strip_ansi(&suppr_lines[0]).contains("Quoting paused"));
            assert_eq!(
                theme::visible_width(&theme.phase_rule()),
                crate::width::PHASE_RULE_WIDTH
            );
        }
    }

    #[test]
    fn suppression_and_resume_report_gate_price_and_align_with_order_columns() {
        let hold = OrderAction::Hold;
        let base_ms = 1_795_345_200_000_u64;
        let submit_up = OrderAction::SubmitNew {
            outcome: Outcome::Up,
            price: MicroUsdc(200_000),
            size: SharesMicro::from_raw(20 * 1_000_000),
        };
        let cancel_up = OrderAction::Cancel {
            outcome: Outcome::Up,
            order_id: "ord-up".to_string(),
            reason: CancelReason::RiskSuppressed,
        };

        let ctx = SuppressionContext {
            bid_up_floored: Some(MicroUsdc(190_000)),
            bid_dn_floored: Some(MicroUsdc(750_000)),
            entry_guard_suppressed_up: true,
            entry_guard_suppressed_dn: true,
            max_entry_prob: Some(0.80),
            max_entry_price: Some(0.60),
            ..Default::default()
        };

        let bar_positions = |line: &str| -> Vec<usize> {
            line.chars()
                .enumerate()
                .filter_map(|(idx, ch)| (ch == '|').then_some(idx))
                .collect()
        };

        let mut rep = LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, Theme::plain());
        let mut order_row = sample_row(base_ms, 213, &cancel_up, &hold);
        order_row.quote = QuoteOutput::Active {
            bid_up: Some(MicroUsdc(200_000)),
            bid_dn: None,
            pair_cost_micro: None,
            gross_margin_bps: None,
        };
        let order_lines = rep.format_step(&order_row);
        let order_line = order_lines
            .iter()
            .find(|l| l.contains("[ORDER]"))
            .expect("expected order line");
        let order_bars = bar_positions(order_line);
        assert!(order_bars.len() >= 2);
        let order_leg_start = visible_col(order_line, "UP:");

        let mut suppr_row = sample_row(base_ms + 1_000, 212, &cancel_up, &hold);
        suppr_row.quote = QuoteOutput::Suppressed(SuppressionReason::BothLegsSuppressed);
        suppr_row.suppression_ctx = Some(ctx);
        let suppr_lines = rep.format_step(&suppr_row);
        let suppr_line = &suppr_lines[0];
        assert!(suppr_line.contains("[PAUSE]"));
        assert!(!suppr_line.contains("Quoting paused"));
        assert!(suppr_line.contains("UP: 19¢ < 20¢ floor"));
        assert!(suppr_line.contains("DN: 75¢ > 60¢ cap"));
        assert_eq!(visible_col(suppr_line, "UP:"), order_leg_start);
        let suppr_bars = bar_positions(suppr_line);
        assert_eq!(suppr_bars.len(), 1);
        assert_eq!(suppr_bars[0], order_bars[0]);

        let mut resume_row = sample_row(base_ms + 2_000, 211, &submit_up, &hold);
        resume_row.quote = QuoteOutput::Active {
            bid_up: Some(MicroUsdc(200_000)),
            bid_dn: None,
            pair_cost_micro: None,
            gross_margin_bps: None,
        };
        let resume_lines = rep.format_step(&resume_row);
        let resume_line = &resume_lines[0];
        assert!(resume_line.contains("[RESUME]"));
        assert!(!resume_line.contains("Quoting resumed"));
        assert!(resume_line.contains("UP active (DN suppressed)"));
        assert_eq!(
            visible_col(resume_line, "UP active (DN suppressed)"),
            order_leg_start
        );

        for theme in [Theme::plain(), Theme::styled()] {
            let mut r = LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, theme);
            let mut s = sample_row(base_ms, 212, &hold, &hold);
            s.quote = QuoteOutput::Suppressed(SuppressionReason::BothLegsSuppressed);
            s.suppression_ctx = Some(ctx);
            for line in r.format_step(&s) {
                assert!(theme::visible_width(&line) <= TERMINAL_WIDTH, "{line}");
            }
        }

        let mixed_ctx = SuppressionContext {
            bid_up_floored: Some(MicroUsdc(500_000)),
            post_only_suppressed_up: true,
            ..Default::default()
        };
        assert_eq!(
            format_leg_suppression(Outcome::Up, mixed_ctx, Some(MicroUsdc(500_000))),
            "UP: 50¢ post-only"
        );
        assert_eq!(
            format_leg_suppression(Outcome::Down, mixed_ctx, None),
            "DN: <1¢ min tick"
        );
    }

    #[test]
    fn order_idle_cancel_price_suppression_transition_latency_cooldown_and_heartbeat_enrichment() {
        let hold = OrderAction::Hold;
        let base_ms = 1_795_345_200_000_u64;

        // 1. [ORDER] idle vs hold @ px and Cancel (px)
        let mut rep = LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, Theme::plain());
        let _ = rep.format_step(&sample_row(base_ms, 300, &hold, &hold));

        let cancel_up = OrderAction::Cancel {
            outcome: Outcome::Up,
            order_id: "ord-u".to_string(),
            reason: CancelReason::RiskSuppressed,
        };
        let mut row_cancel = sample_row(base_ms + 100, 299, &cancel_up, &hold);
        row_cancel.resting_bid_up = Some(MicroUsdc(200_000));
        row_cancel.resting_bid_dn = None;
        let lines = rep.format_step(&row_cancel);
        assert_eq!(lines.len(), 1);
        assert!(lines[0].contains("[ORDER]"), "{}", lines[0]);
        assert!(lines[0].contains("[CANCEL]"), "{}", lines[0]);
        assert!(lines[0].contains("UP: 20¢"), "{}", lines[0]);
        assert!(lines[0].contains("DN: Idle"), "{}", lines[0]);

        // 2. [SUPPR] WarmingUp -> BothLegsSuppressed preserves gate + price columns
        let mut suppr_rep =
            LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, Theme::plain());
        let mut warm_row = sample_row(base_ms, 300, &hold, &hold);
        warm_row.quote = QuoteOutput::Suppressed(SuppressionReason::WarmingUp);
        let w = suppr_rep.format_step(&warm_row);
        assert!(w[0].contains("Warming up"), "{}", w[0]);

        let mut both_row = sample_row(base_ms + 100, 299, &hold, &hold);
        both_row.quote = QuoteOutput::Suppressed(SuppressionReason::BothLegsSuppressed);
        both_row.suppression_ctx = Some(SuppressionContext {
            bid_up_floored: Some(MicroUsdc(190_000)),
            bid_dn_floored: Some(MicroUsdc(750_000)),
            entry_guard_suppressed_up: true,
            entry_guard_suppressed_dn: true,
            max_entry_prob: Some(0.80),
            max_entry_price: Some(0.60),
            ..Default::default()
        });
        let b = suppr_rep.format_step(&both_row);
        assert!(b[0].contains("UP: 19¢ < 20¢ floor"), "{}", b[0]);
        assert!(b[0].contains("DN: 75¢ > 60¢ cap"), "{}", b[0]);

        // 3. [LATENCY] minor breach cooldown + severe breach bypass + (+N minor) rollup
        let mut lat_rep =
            LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, Theme::plain());
        let _ = lat_rep.format_step(&sample_row(base_ms, 300, &hold, &hold));

        let mut minor1 = sample_row(base_ms + 500, 299, &hold, &hold);
        minor1.risk_ns = 14_000;
        let m1 = lat_rep.format_step(&minor1);
        assert_eq!(m1.len(), 1);
        assert!(m1[0].contains("Risk >10us"), "{}", m1[0]);

        let mut minor2 = sample_row(base_ms + 1_500, 298, &hold, &hold);
        minor2.risk_ns = 15_000;
        assert!(lat_rep.format_step(&minor2).is_empty());

        let mut severe = sample_row(base_ms + 2_000, 297, &hold, &hold);
        severe.risk_ns = 25_000;
        let sev = lat_rep.format_step(&severe);
        assert_eq!(sev.len(), 1);
        assert!(sev[0].contains("Risk >10us (+1 minor)"), "{}", sev[0]);

        // 4. [♥ BEAT] pair cost on Q and unhedged avg cost on Inv
        let mut hb_rep = LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, Theme::plain());
        let mut hb_row = sample_row(base_ms, 300, &hold, &hold);
        hb_row.avg_cost_up = Some(MicroUsdc(480_000));
        let hb = hb_rep.format_step(&hb_row);
        assert!(hb[0].contains("Quote: 50/47(97¢)"), "{}", hb[0]);
        assert!(hb[0].contains("Holding: 20/0 (Δ+20)"), "{}", hb[0]);
        assert!(hb[0].contains("Gate:--"), "{}", hb[0]);
        assert!(hb[0].contains("Feed:OK"), "{}", hb[0]);
    }

    #[test]
    fn candidate_gate_events_emit_transitions_and_disambiguate_from_risk_cancels() {
        let hold = OrderAction::Hold;
        let base_ms = 1_795_345_200_000_u64;
        let mut rep = LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, Theme::plain());

        // Seed initial heartbeat with gate enabled & inactive.
        let mut init_row = sample_row(base_ms, 300, &hold, &hold);
        init_row.entry_gate = Some(EntryGateStepSnapshot {
            mode: "admit-cancel",
            spread_threshold_micro: 30_000,
            usd_flow_threshold_micro: None,
            flow_window_ms: 5_000,
            is_flat: true,
            up: EntryGateLegSnapshot::default(),
            dn: EntryGateLegSnapshot::default(),
        });
        let l0 = rep.format_step(&init_row);
        assert_eq!(l0.len(), 1);
        assert!(l0[0].contains("Gate:OFF"), "{}", l0[0]);
        assert!(l0[0].contains("Feed:OK"), "{}", l0[0]);

        // Tick 1: UP gate activates with entry suppression.
        let mut act_row = sample_row(base_ms + 100, 299, &hold, &hold);
        act_row.entry_gate = Some(EntryGateStepSnapshot {
            mode: "admit-cancel",
            spread_threshold_micro: 30_000,
            usd_flow_threshold_micro: None,
            flow_window_ms: 5_000,
            is_flat: true,
            up: EntryGateLegSnapshot {
                activated: true,
                spread_micro: Some(30_000),
                trailing_signed_flow_micro: 18_000_000,
                trailing_signed_usd_flow_micro: 0,
                entry_suppressed: true,
                resting_quote_canceled: false,
                canceled_price: None,
            },
            dn: EntryGateLegSnapshot::default(),
        });
        let l1 = rep.format_step(&act_row);
        assert_eq!(l1.len(), 1);
        assert!(l1[0].contains("[GATE]"), "{}", l1[0]);
        assert!(l1[0].contains("UP Gate ON -> entry suppr"), "{}", l1[0]);
        assert!(l1[0].contains("spread $0.03 (>=$0.03)"), "{}", l1[0]);
        assert!(l1[0].contains("S-B +18sh/5s"), "{}", l1[0]);
        assert!(l1[0].contains("admit-cancel"), "{}", l1[0]);
        assert!(l1[0].chars().count() <= TERMINAL_WIDTH);

        // Tick 2: Repeated unchanged active suppression stays silent.
        act_row.now_ms = base_ms + 200;
        assert!(rep.format_step(&act_row).is_empty());

        // Tick 3: DN gate activates and cancels resting 49c quote; [ORDER] labels it Candidate gate cancel.
        let cancel_dn = OrderAction::Cancel {
            outcome: Outcome::Down,
            order_id: "ord-dn".to_string(),
            reason: CancelReason::RiskSuppressed,
        };
        let mut cancel_row = sample_row(base_ms + 300, 298, &hold, &cancel_dn);
        cancel_row.resting_bid_dn = Some(MicroUsdc(490_000));
        cancel_row.entry_gate = Some(EntryGateStepSnapshot {
            mode: "admit-cancel",
            spread_threshold_micro: 30_000,
            usd_flow_threshold_micro: None,
            flow_window_ms: 5_000,
            is_flat: true,
            up: EntryGateLegSnapshot {
                activated: true,
                spread_micro: Some(30_000),
                trailing_signed_flow_micro: 18_000_000,
                trailing_signed_usd_flow_micro: 0,
                entry_suppressed: true,
                resting_quote_canceled: false,
                canceled_price: None,
            },
            dn: EntryGateLegSnapshot {
                activated: true,
                spread_micro: Some(40_000),
                trailing_signed_flow_micro: 25_000_000,
                trailing_signed_usd_flow_micro: 0,
                entry_suppressed: false,
                resting_quote_canceled: true,
                canceled_price: Some(MicroUsdc(490_000)),
            },
        });
        let l3 = rep.format_step(&cancel_row);
        assert_eq!(l3.len(), 2);
        assert!(l3[0].contains("[GATE]"), "{}", l3[0]);
        assert!(l3[0].contains("DN Gate ON -> cancel 49¢"), "{}", l3[0]);
        assert!(l3[0].contains("spread $0.04 (>=$0.03)"), "{}", l3[0]);
        assert!(l3[0].contains("S-B +25sh/5s"), "{}", l3[0]);
        assert!(l3[1].contains("[ORDER]"), "{}", l3[1]);
        assert!(l3[1].contains("Candidate gate cancel"), "{}", l3[1]);

        // Tick 4: Both legs deactivate -> emits Gate OFF (cleared) for UP and DN.
        let mut off_row = sample_row(base_ms + 400, 297, &hold, &hold);
        off_row.entry_gate = Some(EntryGateStepSnapshot {
            mode: "admit-cancel",
            spread_threshold_micro: 30_000,
            usd_flow_threshold_micro: None,
            flow_window_ms: 5_000,
            is_flat: true,
            up: EntryGateLegSnapshot {
                activated: false,
                spread_micro: Some(20_000),
                trailing_signed_flow_micro: -6_000_000,
                trailing_signed_usd_flow_micro: 0,
                entry_suppressed: false,
                resting_quote_canceled: false,
                canceled_price: None,
            },
            dn: EntryGateLegSnapshot {
                activated: false,
                spread_micro: Some(20_000),
                trailing_signed_flow_micro: -2_000_000,
                trailing_signed_usd_flow_micro: 0,
                entry_suppressed: false,
                resting_quote_canceled: false,
                canceled_price: None,
            },
        });
        let l4 = rep.format_step(&off_row);
        assert_eq!(l4.len(), 2);
        assert!(l4[0].contains("UP Gate OFF (cleared)"), "{}", l4[0]);
        assert!(l4[0].contains("spread $0.02 (thr $0.03)"), "{}", l4[0]);
        assert!(l4[0].contains("S-B -6sh/5s"), "{}", l4[0]);
        assert!(l4[1].contains("DN Gate OFF (cleared)"), "{}", l4[1]);

        // Epoch reset clears gate transition history.
        rep.reset_epoch();
        let l5 = rep.format_step(&act_row);
        assert!(l5.iter().any(|l| l.contains("UP Gate ON -> entry suppr")));

        // Narrow-spread USD activation displays USD flow condition without false >=$0.03 spread.
        let mut usd_rep =
            LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, Theme::plain());
        let mut usd_row = sample_row(base_ms + 500, 296, &hold, &hold);
        usd_row.entry_gate = Some(EntryGateStepSnapshot {
            mode: "admit-cancel",
            spread_threshold_micro: 30_000,
            usd_flow_threshold_micro: Some(100_000_000),
            flow_window_ms: 5_000,
            is_flat: true,
            up: EntryGateLegSnapshot {
                activated: true,
                spread_micro: Some(10_000),
                trailing_signed_flow_micro: -15_000_000,
                trailing_signed_usd_flow_micro: 158_000_000,
                entry_suppressed: true,
                ..Default::default()
            },
            dn: EntryGateLegSnapshot::default(),
        });
        let lu = row_with(usd_rep.format_step(&usd_row), "[GATE]");
        assert!(lu.contains("spread $0.01 (thr $0.03)"), "{lu}");
        assert!(!lu.contains(">=$0.03"), "{lu}");
        assert!(lu.contains("USD +$158.00/5s (>$100.00)"), "{lu}");

        // USD-only gate avoids printing bogus $0.00 spread threshold.
        let mut usd_only_rep =
            LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, Theme::plain());
        let mut usd_only_row = sample_row(base_ms + 600, 295, &hold, &hold);
        usd_only_row.entry_gate = Some(EntryGateStepSnapshot {
            mode: "admit-cancel",
            spread_threshold_micro: 0,
            usd_flow_threshold_micro: Some(100_000_000),
            flow_window_ms: 5_000,
            is_flat: true,
            up: EntryGateLegSnapshot {
                activated: true,
                spread_micro: Some(10_000),
                trailing_signed_flow_micro: -15_000_000,
                trailing_signed_usd_flow_micro: 158_000_000,
                entry_suppressed: true,
                ..Default::default()
            },
            dn: EntryGateLegSnapshot::default(),
        });
        let lu_only = row_with(usd_only_rep.format_step(&usd_only_row), "[GATE]");
        assert!(lu_only.contains("spread $0.01"), "{lu_only}");
        assert!(!lu_only.contains("$0.00"), "{lu_only}");
        assert!(lu_only.contains("USD +$158.00/5s (>$100.00)"), "{lu_only}");
    }

    #[test]
    fn heartbeat_includes_gate_feed_and_active_suppression_within_terminal_width() {
        let hold = OrderAction::Hold;
        let base_ms = 1_795_345_200_000_u64;

        for theme in [Theme::plain(), Theme::styled()] {
            let mut rep = LifecycleStreamReporter::new(LifecycleDisplayMode::Stream, theme);
            let mut row = sample_row(base_ms, 240, &hold, &hold);
            row.resting_bid_up = None;
            row.avg_cost_up = Some(MicroUsdc(480_000));
            row.entry_gate = Some(EntryGateStepSnapshot {
                mode: "admit-cancel",
                spread_threshold_micro: 30_000,
                usd_flow_threshold_micro: None,
                flow_window_ms: 5_000,
                is_flat: true,
                up: EntryGateLegSnapshot {
                    activated: true,
                    spread_micro: Some(30_000),
                    trailing_signed_flow_micro: 15_000_000,
                    trailing_signed_usd_flow_micro: 0,
                    entry_suppressed: true,
                    resting_quote_canceled: false,
                    canceled_price: None,
                },
                dn: EntryGateLegSnapshot::default(),
            });
            let lines = rep.format_step(&row);
            let beat = row_with(lines, "[BEAT]");
            let plain = crate::width::strip_ansi(&beat);
            assert!(
                plain.contains("Gate:ON(U)") || plain.contains("G:ON(U)"),
                "{plain}"
            );
            assert!(
                plain.contains("Feed:OK") || plain.contains("F:OK"),
                "{plain}"
            );
            assert!(
                plain.contains("Suppr:Gate(U)") || plain.contains("S:Gate(U)"),
                "{plain}"
            );
            assert!(!plain.contains("bp"), "{plain}");
            assert!(theme::visible_width(&beat) <= TERMINAL_WIDTH, "{plain}");

            // Tripped breaker + None PnL + huge inventory stays bounded <= TERMINAL_WIDTH.
            let mut tripped = sample_row(base_ms + DEFAULT_HEARTBEAT_MS, 120, &hold, &hold);
            tripped.breaker = BreakerStatus::Tripped {
                reason: BreakerReason::PolymarketFeedStale,
            };
            tripped.net_pnl_micro = None;
            tripped.q_up = SharesMicro::from_raw(1_000_250_000);
            tripped.avg_cost_up = Some(MicroUsdc(480_000));
            let beat2 = row_with(rep.format_step(&tripped), "[BEAT]");
            let plain2 = crate::width::strip_ansi(&beat2);
            assert!(
                plain2.contains("Feed:POLY-STALE") || plain2.contains("F:POLY-STALE"),
                "{plain2}"
            );
            assert!(plain2.contains("n/a"), "{plain2}");
            assert!(theme::visible_width(&beat2) <= TERMINAL_WIDTH, "{plain2}");
        }
    }

    #[test]
    fn header_displays_baseline_vs_candidate_identity_and_explicit_params() {
        let base_hdr = format_lifecycle_header(
            Theme::plain(),
            &LifecycleHeaderInfo {
                source_label: "Offline Replay (JSONL)",
                replay_input: Some(Path::new("logs/captures/cap.jsonl")),
                display: LifecycleDisplayMode::Stream,
                heartbeat_secs: DEFAULT_HEARTBEAT_SECS,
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
        assert!(
            base_hdr.contains("Run Mode:")
                && base_hdr.contains("Baseline (no candidate ID, gate disabled)")
        );
        let base_lines: Vec<&str> = base_hdr.lines().collect();
        assert_eq!(base_lines[0], Theme::plain().epoch_rule());
        assert_eq!(base_lines[2], Theme::plain().epoch_rule());
        assert!(base_lines[1].contains("POLY-AS RISK & LIFECYCLE"));
        let run_mode_row = base_lines
            .iter()
            .find(|l| l.contains("Run Mode:"))
            .expect("Run Mode row");
        assert_eq!(run_mode_row.find("Baseline"), Some(2 + KV_LABEL_WIDTH + 1));
        assert!(base_hdr.contains("Candidate ID:") && base_hdr.contains("not supplied"));
        assert!(base_hdr.contains("defaults/env (sha256: abcdef123456)"));
        assert!(base_hdr.contains("Candidate Gate:") && base_hdr.contains("disabled"));
        assert!(base_hdr.contains("Replay Input:") && base_hdr.contains("cap.jsonl"));
        assert!(!base_hdr.contains("cand_b_admit_cancel"));

        let cand_inferred = format_lifecycle_header(
            Theme::plain(),
            &LifecycleHeaderInfo {
                source_label: "Offline Replay (JSONL)",
                replay_input: Some(Path::new("logs/captures/cap.jsonl")),
                display: LifecycleDisplayMode::Stream,
                heartbeat_secs: DEFAULT_HEARTBEAT_SECS,
                verbose_latency: false,
                candidate_gate: Some(CandidateGateHeaderConfig {
                    mode: "admit-cancel",
                    spread_threshold_micro: 30_000,
                    usd_flow_threshold_micro: None,
                    flow_window_ms: 5_000,
                }),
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
        assert!(
            cand_inferred.contains("Candidate (inferred from gate flags; no --candidate-id)"),
            "{cand_inferred}"
        );
        assert!(cand_inferred.contains("Candidate ID:") && cand_inferred.contains("not supplied"));
        assert!(
            cand_inferred.contains(
                "enabled - spread >= $0.03 - Poly S-B flow > 0 sh over 5s - flat only (UP = DN = 0) - mode admit-cancel"
            ),
            "{cand_inferred}"
        );
        assert!(!cand_inferred.contains("cand_b_admit_cancel"));

        let cand_explicit = format_lifecycle_header(
            Theme::styled(),
            &LifecycleHeaderInfo {
                source_label: "Offline Replay (JSONL)",
                replay_input: Some(Path::new("logs/captures/cap.jsonl")),
                display: LifecycleDisplayMode::Stream,
                heartbeat_secs: DEFAULT_HEARTBEAT_SECS,
                verbose_latency: false,
                candidate_gate: Some(CandidateGateHeaderConfig {
                    mode: "admit-cancel",
                    spread_threshold_micro: 30_000,
                    usd_flow_threshold_micro: None,
                    flow_window_ms: 5_000,
                }),
                candidate_id: Some("cand_b_admit_cancel"),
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
        let cand_explicit_plain = crate::width::strip_ansi(&cand_explicit);
        assert!(
            cand_explicit_plain.contains("Candidate (explicit --candidate-id)"),
            "{cand_explicit_plain}"
        );
        assert!(cand_explicit_plain.contains("cand_b_admit_cancel"));
        assert!(
            cand_explicit_plain.contains(
                "enabled · spread >= $0.03 · Poly S-B flow > 0 sh over 5s · flat only (UP = DN = 0) · mode admit-cancel"
            ),
            "{cand_explicit_plain}"
        );
        for line in cand_explicit.lines() {
            assert!(
                theme::visible_width(line) <= TERMINAL_WIDTH,
                "{}",
                crate::width::strip_ansi(line)
            );
        }
    }
}

#[cfg(test)]
mod row_grammar_tests {
    use super::*;
    use core_types::MicroUsdc;

    fn sample_fill(maker: bool, outcome: Outcome, side: OrderSide) -> SimFill {
        SimFill {
            sim_id: 12,
            outcome,
            side,
            price: MicroUsdc(480_000),
            filled_shares: SharesMicro::from_raw(20_000_000),
            fill_ts_ms: 0,
            is_maker: maker,
        }
    }

    #[test]
    fn fill_row_reads_as_columns_without_key_values() {
        let fill = sample_fill(true, Outcome::Up, OrderSide::Buy);
        let row = format_fill_line(
            Theme::plain(),
            0,
            300,
            RiskTier::Tier1Normal,
            FillImpact {
                fill: &fill,
                q_up: SharesMicro::from_raw(20_000_000),
                q_dn: SharesMicro::ZERO,
                realized_pnl_micro: 0,
            },
        );
        assert!(row.contains("[FILL]"));
        assert!(row.contains("[MAKER]"));
        assert!(row.contains("BUY UP 20 @ 48¢"));
        assert!(row.contains("| Notional: $9.60"));
        assert!(row.contains("| Holding: 20/0 (Δ+20)"));
        assert!(row.contains("| P&L: +$0.00"));
        assert!(!row.contains('='));
        assert!(theme::visible_width(&row) <= TERMINAL_WIDTH, "{row}");
    }

    #[test]
    fn taker_fill_shows_taker_badge_and_down_leg() {
        let fill = sample_fill(false, Outcome::Down, OrderSide::Sell);
        let row = format_fill_line(
            Theme::plain(),
            0,
            120,
            RiskTier::Tier2ModerateSkew,
            FillImpact {
                fill: &fill,
                q_up: SharesMicro::ZERO,
                q_dn: SharesMicro::from_raw(1_500_000),
                realized_pnl_micro: -250_000,
            },
        );
        assert!(row.contains("[TAKER]"));
        assert!(row.contains("SELL DN 20 @ 48¢"));
        assert!(row.contains("Holding: 0/1.5 (Δ-1.5)"));
        assert!(row.contains("P&L: -$0.25"));
        assert!(theme::visible_width(&row) <= TERMINAL_WIDTH, "{row}");
    }

    #[test]
    fn fill_merge_and_flatten_rows_align_pipe_columns() {
        let bar_cols = |line: &str| -> Vec<usize> {
            line.chars()
                .enumerate()
                .filter_map(|(i, c)| (c == '|').then_some(i))
                .collect()
        };
        let f1 = format_fill_line(
            Theme::plain(),
            0,
            276,
            RiskTier::Tier1Normal,
            FillImpact {
                fill: &SimFill {
                    sim_id: 14,
                    outcome: Outcome::Up,
                    side: OrderSide::Buy,
                    price: MicroUsdc(480_000),
                    filled_shares: SharesMicro::from_raw(20_000_000),
                    fill_ts_ms: 0,
                    is_maker: true,
                },
                q_up: SharesMicro::from_raw(20_000_000),
                q_dn: SharesMicro::ZERO,
                realized_pnl_micro: 0,
            },
        );
        let f2 = format_fill_line(
            Theme::plain(),
            0,
            29,
            RiskTier::Tier3OneSided,
            FillImpact {
                fill: &SimFill {
                    sim_id: 18,
                    outcome: Outcome::Up,
                    side: OrderSide::Sell,
                    price: MicroUsdc(440_000),
                    filled_shares: SharesMicro::from_raw(10_000_000),
                    fill_ts_ms: 0,
                    is_maker: false,
                },
                q_up: SharesMicro::ZERO,
                q_dn: SharesMicro::ZERO,
                realized_pnl_micro: 180_000,
            },
        );
        assert_eq!(bar_cols(&f1), bar_cols(&f2));

        let m1 = format_merge_line(
            Theme::plain(),
            0,
            269,
            Some(EpochPhase::ActiveQuoting),
            RiskTier::Tier2ModerateSkew,
            &MergeEvent {
                merged_pairs: SharesMicro::from_raw(20_000_000),
                avg_cost_up: MicroUsdc(480_000),
                avg_cost_dn: MicroUsdc(490_000),
                pair_cost: MicroUsdc(970_000),
                realized_gain_micro: 600_000,
            },
            SharesMicro::from_raw(20_000_000),
        );
        let m2 = format_merge_line(
            Theme::plain(),
            0,
            162,
            Some(EpochPhase::ActiveQuoting),
            RiskTier::Tier1Normal,
            &MergeEvent {
                merged_pairs: SharesMicro::from_raw(10_000_000),
                avg_cost_up: MicroUsdc(530_000),
                avg_cost_dn: MicroUsdc(510_000),
                pair_cost: MicroUsdc(1_040_000),
                realized_gain_micro: -400_000,
            },
            SharesMicro::from_raw(30_000_000),
        );
        assert!(m1.contains("20 Pairs"));
        assert!(m1.contains("UP @ 48¢ + DN @ 49¢"));
        assert!(m1.contains("Cost: 97¢"));
        assert!(m1.contains("Total: 20"));
        assert!(m1.contains("P&L: +$0.60"));
        assert_eq!(bar_cols(&m1), bar_cols(&m2));

        let fl1 = format_flatten_line(
            Theme::plain(),
            0,
            29,
            RiskTier::Tier3OneSided,
            Outcome::Up,
            OrderSide::Sell,
            MicroUsdc(440_000),
            SharesMicro::from_raw(10_000_000),
            MicroUsdc(21_560),
            "Mandatory flatten tau <= 30s (SELL excess UP)",
        );
        let fl2 = format_flatten_line(
            Theme::plain(),
            0,
            27,
            RiskTier::Tier3OneSided,
            Outcome::Down,
            OrderSide::Buy,
            MicroUsdc(550_000),
            SharesMicro::from_raw(5_000_000),
            MicroUsdc(13_750),
            "Mandatory flatten pair-close (BUY deficit DN)",
        );
        assert!(fl1.contains("SELL UP 10 @ 44¢"));
        assert!(fl1.contains("Fee: $0.02"));
        assert!(fl2.contains("BUY DN 5 @ 55¢"));
        assert_eq!(bar_cols(&fl1), bar_cols(&fl2));
        // Cross-row alignment across [FILL], [MERGE], and [FLATTEN]:
        assert_eq!(bar_cols(&f1)[0], bar_cols(&m1)[0]);
        assert_eq!(bar_cols(&f1)[0], bar_cols(&fl1)[0]);
        assert_eq!(bar_cols(&f1)[1], bar_cols(&m1)[1]);
        assert_eq!(bar_cols(&f1)[1], bar_cols(&fl1)[1]);
        assert_eq!(bar_cols(&f1)[2], bar_cols(&m1)[3]);
        assert!(theme::visible_width(&f1) <= TERMINAL_WIDTH);
        assert!(theme::visible_width(&m1) <= TERMINAL_WIDTH);
        assert!(theme::visible_width(&fl1) <= TERMINAL_WIDTH);
    }

    #[test]
    fn breaker_rows_use_human_reason_and_state() {
        let tripped = format_breaker_line(
            Theme::plain(),
            0,
            300,
            BreakerStatus::Tripped {
                reason: BreakerReason::PolymarketFeedStale,
            },
        );
        assert!(tripped.contains("00:00:00Z T-300s [BREAKER]"));
        assert!(tripped.contains("Poly feed stale"));
        assert!(tripped.contains(">3s without a message"));
        assert!(!tripped.contains("Quoting halted"), "{tripped}");
        assert!(!tripped.contains('{'), "{tripped}");
        assert!(
            theme::visible_width(&tripped) <= TERMINAL_WIDTH,
            "{tripped}"
        );

        let armed = format_breaker_line(Theme::plain(), 0, 300, BreakerStatus::ArmActive);
        assert!(armed.contains("Armed"));
        assert!(armed.contains("all risk gates healthy"));
    }

    #[test]
    fn epoch_blocks_are_double_ruled_and_free_of_debug_dumps() {
        let rollover = format_epoch_rollover_block(
            Theme::plain(),
            "btc-updown-5m-1795405200",
            Some("btc-updown-5m-1795405500"),
            Outcome::Down,
            0,
            0,
        );
        let lines: Vec<&str> = rollover.lines().collect();
        assert_eq!(lines.len(), 3);
        assert!(lines[0].chars().all(|c| c == '='));
        assert!(lines[2].chars().all(|c| c == '='));
        assert!(lines[1].contains("EPOCH ROLLOVER"));
        assert!(!lines[1].contains('*'));
        assert!(lines[1].contains("btc-updown-5m-1795405200 -> 1795405500"));
        assert!(lines[1].contains("Winner: DOWN"));
        assert!(lines[1].contains("Settle: +$0.00"));
        assert!(lines[1].contains("CumPnL: +$0.00"));
        assert!(!lines[1].contains("winner="), "{}", lines[1]);

        let banner = format_epoch_banner(
            Theme::plain(),
            2,
            "btc-updown-5m-1795405200",
            Some(61_295.92),
            0,
            300_000,
        );
        let blines: Vec<&str> = banner.lines().collect();
        assert_eq!(blines.len(), 3);
        assert!(blines[0].chars().all(|c| c == '='));
        assert!(blines[2].chars().all(|c| c == '='));
        assert!(blines[1].contains("EPOCH #2"));
        assert!(blines[1].contains("Strike: $61,295.92"));
        assert!(blines[1].contains("(300s)"));
        for line in blines.iter().chain(lines.iter()) {
            assert!(theme::visible_width(line) <= TERMINAL_WIDTH, "{line}");
        }
    }
}

#[cfg(test)]
mod summary_tests {
    use super::*;

    fn lat(p99_ns: u64) -> LatencySummary {
        LatencySummary {
            count: 10,
            zero_ns_samples: 0,
            min_ns: 1_000,
            p50_ns: 12_000,
            p95_ns: 20_000,
            p99_ns,
            p999_ns: 30_000,
            max_ns: 30_000,
        }
    }

    fn sample_stats() -> LifecycleReportStats {
        LifecycleReportStats {
            ticks_evaluated: 1_234,
            orders_submitted: 340,
            orders_replaced: 88,
            orders_canceled: 41,
            orders_held: 12,
            flattens_executed: 1,
            flatten_attempts: 2,
            flatten_failures: 1,
            phase_transitions: 3,
            breaker_trips: 2,
            fills_count: 120,
            merges_count: 58,
            total_pairs_merged: SharesMicro::from_raw(58_000_000),
            total_merge_gain_micro: 150_000,
            pnl_realized_micro: 120_000,
            pnl_unrealized_micro: -20_000,
            settlement_pnl_micro: 50_000,
            fees_paid_micro: 10_000,
            estimated_rebate_micro: 2_500,
            epochs_completed: 1,
            epoch_rollovers: 0,
            final_q_up: SharesMicro::from_raw(20_000_000),
            final_q_dn: SharesMicro::from_raw(18_000_000),
            rpm_60s: 4,
            fill_ratio: 0.42,
            posted_shares_micro: 200_000_000,
            filled_shares_micro: 84_000_000,
            markout_1s_bps: 1.2,
            markout_5s_bps: -0.4,
            markout_1s_samples: 10,
            markout_5s_samples: 10,
            markout_1s_micro: Some(1_200.0),
            markout_5s_micro: Some(-400.0),
            ledger_accounting_available: true,
            entry_gate_enabled: true,
            entry_gate_mode: Some("admit-cancel"),
            entry_gate_evals: 500,
            entry_gate_activations: 40,
            entry_gate_suppressions: 22,
            entry_gate_cancels: 5,
            windows_total: 2,
            windows_complete: 1,
            ..Default::default()
        }
    }

    #[test]
    fn summary_is_framed_grouped_and_free_of_key_values() {
        let stats = sample_stats();
        let block = format_lifecycle_summary(
            Theme::plain(),
            &stats,
            &lat(12_000),
            &lat(9_000),
            &lat(24_000),
        );
        assert!(block.contains("LIFECYCLE SUMMARY"));
        assert!(!block.contains("■"));
        assert!(block.contains("EXECUTION"));
        assert!(block.contains("P&L"));
        assert!(block.contains("INVENTORY & RISK"));
        assert!(block.contains("CANDIDATE GATE (admit-cancel)"));
        assert!(block.contains("LATENCY"));
        assert!(block.contains("(all values in us; P99 colored vs target)"));
        assert!(block.contains("New orders"));
        assert!(!block.contains("Held (FIFO)"));
        assert!(block.contains("Hold leg-ticks"));
        assert!(block.contains("Requotes last 60s"));
        assert!(block.contains("42.0% (84/200sh)"));
        assert!(block.contains("Merge P&L"));
        assert!(block.contains("Unrealized (MTM)"));
        assert!(block.contains("Net P&L (no reb)"));
        assert!(block.contains("Net + est rebate"));
        assert!(block.contains("Taker fees"));
        assert!(block.contains("Maker rebate est"));
        assert!(block.contains("$0.0025"));
        assert!(block.contains("Windows cmpl/all"));
        assert!(
            block.contains("Realized = merge + settlement + flatten-sell close P&L - taker fees.")
        );
        assert!(block.contains("Net (no reb) = realized + unrealized (MTM at book mid)."));
        assert!(block.contains("Maker rebate est = 3% Tier-1 rebate share x fee rate x maker wV"));
        assert!(block.contains("+$0.0012/sh"));
        assert!(block.contains("-$0.0004/sh"));
        assert!(!block.contains("bp"));
        assert!(block.contains('+') && block.contains('|'));
        assert!(!block.contains("key="));
        for line in block.lines() {
            assert!(line.chars().count() <= TERMINAL_WIDTH, "{line}");
        }

        // Latency table P50..MAX cells are plain integers without us/µs suffixes.
        let latency_section = block.split("LATENCY").nth(1).expect("LATENCY section");
        for row_line in latency_section
            .lines()
            .filter(|l| l.contains("Pricing") || l.contains("Risk") || l.contains("Total"))
        {
            assert!(
                !row_line.contains("us") && !row_line.contains("µs"),
                "{row_line}"
            );
        }

        let styled_block = format_lifecycle_summary(
            Theme::styled(),
            &stats,
            &lat(12_000),
            &lat(9_000),
            &lat(24_000),
        );
        let styled_plain = crate::width::strip_ansi(&styled_block);
        assert!(styled_plain.contains("(all values in µs; P99 colored vs target)"));
        for line in styled_block.lines() {
            assert!(
                theme::visible_width(line) <= TERMINAL_WIDTH,
                "{}",
                crate::width::strip_ansi(line)
            );
        }
    }

    #[test]
    fn summary_marks_unavailable_fields_with_na_when_disabled_or_unmeasured() {
        let mut stats = LifecycleReportStats {
            ticks_evaluated: 100,
            orders_submitted: 5,
            ledger_accounting_available: false,
            entry_gate_enabled: false,
            ..Default::default()
        };
        let empty_lat = LatencySummary {
            count: 0,
            zero_ns_samples: 0,
            min_ns: 0,
            p50_ns: 0,
            p95_ns: 0,
            p99_ns: 0,
            p999_ns: 0,
            max_ns: 0,
        };
        let sim_block =
            format_lifecycle_summary(Theme::plain(), &stats, &empty_lat, &empty_lat, &empty_lat);
        assert!(sim_block.contains("CANDIDATE GATE (disabled)"));
        assert!(sim_block.contains("Fill ratio (F/P)                 n/a"));
        assert!(sim_block.contains("Merge P&L                        n/a"));
        assert!(sim_block.contains("Evaluations                      n/a"));
        assert!(sim_block.contains("Pricing            |      n/a"));
        assert!(!sim_block.contains("Realized = merge + settlement"));

        // With ledger accounting active but zero markout samples, markouts still report n/a.
        stats.ledger_accounting_available = true;
        let replay_zero_markout = format_lifecycle_summary(
            Theme::plain(),
            &stats,
            &lat(12_000),
            &lat(9_000),
            &lat(24_000),
        );
        assert!(replay_zero_markout.contains("Realized = merge + settlement"));
        assert!(replay_zero_markout.contains("Markout 1s                       n/a"));
        assert!(replay_zero_markout.contains("Markout 5s                       n/a"));
        assert!(!replay_zero_markout.contains("bp"));
    }

    #[test]
    fn summary_marks_breaker_counts_and_latency_breaches() {
        let stats = sample_stats();
        let block = format_lifecycle_summary(
            Theme::plain(),
            &stats,
            &lat(12_000),
            &lat(9_000),
            &lat(24_000),
        );
        assert!(block.contains("Breaker ticks"));
        assert!(block.contains("2"));

        let styled = format_lifecycle_summary(
            Theme::styled(),
            &stats,
            &lat(30_000),
            &lat(9_000),
            &lat(120_000),
        );
        // Breaker count and the two breached P99 cells all render in alarm colors.
        assert!(
            styled.contains("\x1b[1;31m"),
            "no breach highlight in summary"
        );
        assert!(styled.contains("\x1b[33m"), "breaker count not highlighted");
    }

    #[test]
    fn pnl_accessors_derive_net_from_the_single_pair() {
        let mut stats = LifecycleReportStats::default();
        assert_eq!(stats.net_pnl_micro(), 0);

        stats.set_pnl(120_000, -20_000);
        assert_eq!(stats.realized_pnl_micro(), 120_000);
        assert_eq!(stats.unrealized_pnl_micro(), -20_000);
        assert_eq!(stats.net_pnl_micro(), 100_000);

        // Saturating add: extremes of each leg must not overflow the sum.
        stats.set_pnl(i64::MAX, 1);
        assert_eq!(stats.net_pnl_micro(), i64::MAX);
        stats.set_pnl(i64::MIN, -1);
        assert_eq!(stats.net_pnl_micro(), i64::MIN);
    }

    #[test]
    fn merge_and_window_end_jsonl_include_provenance_and_breakdowns() {
        let mut path = std::env::temp_dir();
        path.push(format!(
            "poly_as_merge_window_test_{}.jsonl",
            std::process::id()
        ));
        let mut jsonl = JsonlWriter::create(&path).expect("open temp jsonl");
        let merge = MergeEvent {
            merged_pairs: SharesMicro(5_000_000),
            avg_cost_up: MicroUsdc(450_000),
            avg_cost_dn: MicroUsdc(510_000),
            pair_cost: MicroUsdc(960_000),
            realized_gain_micro: 200_000,
        };
        record_lifecycle_merge_jsonl(
            &mut jsonl,
            1_000,
            2_000,
            "btc-updown-5m-1",
            &merge,
            SharesMicro(5_000_000),
            MergeProvenance::maker(),
        )
        .expect("write maker merge");
        record_lifecycle_merge_jsonl(
            &mut jsonl,
            1_500,
            2_500,
            "btc-updown-5m-1",
            &merge,
            SharesMicro(10_000_000),
            MergeProvenance::taker_flatten(12_340),
        )
        .expect("write taker flatten merge");
        record_window_end_jsonl(
            &mut jsonl,
            2_000,
            3_000,
            &WindowEndEvent {
                market_slug: "btc-updown-5m-1",
                window_index: 1,
                complete: true,
                winning_outcome: Some(Outcome::Up),
                resolution_source: Some("clob_consensus"),
                net_pnl_micro: 200_000,
                realized_pnl_micro: 200_000,
                unrealized_pnl_micro: 0,
                settlement_pnl_delta_micro: 0,
                fees_paid_micro: 12_340,
                estimated_rebate_micro: 0,
                fills_count: 2,
                merges_count: 2,
                total_pairs_merged_micro: 10_000_000,
                flatten_attempts: 1,
                flattens_executed: 1,
                flatten_shares_filled_micro: 5_000_000,
                flatten_unavailable_ticks: 0,
                profit_cross_attempts: 0,
                profit_cross_filled: 0,
                profit_cross_unfilled: 0,
                profit_cross_shares_filled_micro: 0,
                residual_dust_ticks: 0,
                residual_q_up_micro: 0,
                residual_q_dn_micro: 0,
                max_abs_unpaired_micro: 5_000_000,
                incomplete_window_mtm_pnl_micro: 0,
                residual_dust_shares_micro: 0,
                residual_stranded_shares_micro: 0,
                entry_gate_evals: 0,
                entry_gate_activations: 0,
                entry_gate_suppressions: 0,
                entry_gate_cancels: 0,
                merge_gain_micro: 400_000,
                positive_merge_gain_micro: 500_000,
                negative_merge_loss_micro: 100_000,
                markout_1s_bps: -25.0,
                markout_5s_bps: 40.0,
                markout_1s_samples: 2,
                markout_5s_samples: 2,
                kelly_bankroll_micro: None,
                kelly_v_max_micro: None,
                kelly_f_eff: None,
                kelly_drawdown_pct: None,
                kelly_regime: None,
            },
        )
        .expect("write window_end");
        drop(jsonl);

        let contents = std::fs::read_to_string(&path).expect("read temp jsonl");
        let _ = std::fs::remove_file(&path);
        let lines: Vec<&str> = contents.lines().collect();
        assert_eq!(lines.len(), 3);
        let m0: serde_json::Value = serde_json::from_str(lines[0]).expect("parse maker merge");
        assert_eq!(m0["payload"]["source"], "maker");
        assert_eq!(m0["payload"]["is_maker"], true);
        assert_eq!(m0["payload"]["flatten_fee_micro"], 0);
        let m1: serde_json::Value = serde_json::from_str(lines[1]).expect("parse flatten merge");
        assert_eq!(m1["payload"]["source"], "taker_flatten");
        assert_eq!(m1["payload"]["is_maker"], false);
        assert_eq!(m1["payload"]["flatten_fee_micro"], 12_340);
        let w0: serde_json::Value = serde_json::from_str(lines[2]).expect("parse window_end");
        assert_eq!(w0["payload"]["merge_gain_micro"], 400_000);
        assert_eq!(w0["payload"]["positive_merge_gain_micro"], 500_000);
        assert_eq!(w0["payload"]["negative_merge_loss_micro"], 100_000);
        assert_eq!(w0["payload"]["markout_1s_bps"], -25.0);
        assert_eq!(w0["payload"]["markout_5s_bps"], 40.0);
        assert_eq!(w0["payload"]["markout_1s_samples"], 2);
        assert_eq!(w0["payload"]["markout_5s_samples"], 2);
        assert_eq!(w0["payload"]["resolution_source"], "clob_consensus");
    }

    #[test]
    fn window_end_omits_none_resolution_source() {
        let path = std::env::temp_dir().join(format!(
            "poly-as-window-end-omit-test-{}.jsonl",
            std::process::id()
        ));
        let _ = std::fs::remove_file(&path);
        let mut jsonl = JsonlWriter::create(&path).expect("create temp jsonl");
        record_window_end_jsonl(
            &mut jsonl,
            1_000,
            2_000,
            &WindowEndEvent {
                market_slug: "btc-updown-5m-1",
                window_index: 1,
                complete: false,
                winning_outcome: None,
                resolution_source: None,
                net_pnl_micro: 0,
                realized_pnl_micro: 0,
                unrealized_pnl_micro: 0,
                settlement_pnl_delta_micro: 0,
                fees_paid_micro: 0,
                estimated_rebate_micro: 0,
                fills_count: 0,
                merges_count: 0,
                total_pairs_merged_micro: 0,
                flatten_attempts: 0,
                flattens_executed: 0,
                flatten_shares_filled_micro: 0,
                flatten_unavailable_ticks: 0,
                profit_cross_attempts: 0,
                profit_cross_filled: 0,
                profit_cross_unfilled: 0,
                profit_cross_shares_filled_micro: 0,
                residual_dust_ticks: 0,
                residual_q_up_micro: 0,
                residual_q_dn_micro: 0,
                max_abs_unpaired_micro: 0,
                incomplete_window_mtm_pnl_micro: 0,
                residual_dust_shares_micro: 0,
                residual_stranded_shares_micro: 0,
                entry_gate_evals: 0,
                entry_gate_activations: 0,
                entry_gate_suppressions: 0,
                entry_gate_cancels: 0,
                merge_gain_micro: 0,
                positive_merge_gain_micro: 0,
                negative_merge_loss_micro: 0,
                markout_1s_bps: 0.0,
                markout_5s_bps: 0.0,
                markout_1s_samples: 0,
                markout_5s_samples: 0,
                kelly_bankroll_micro: None,
                kelly_v_max_micro: None,
                kelly_f_eff: None,
                kelly_drawdown_pct: None,
                kelly_regime: None,
            },
        )
        .expect("write incomplete window_end");
        drop(jsonl);

        let contents = std::fs::read_to_string(&path).expect("read temp jsonl");
        let _ = std::fs::remove_file(&path);
        let w0: serde_json::Value =
            serde_json::from_str(contents.trim()).expect("parse window_end");
        assert_eq!(w0["payload"]["complete"], false);
        assert!(w0["payload"].get("resolution_source").is_none());
    }
}
