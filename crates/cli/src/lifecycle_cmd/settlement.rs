//! Epoch settlement and rollover: winning-outcome resolution,
//! window-end accounting, and market rollover.

use super::*;

/// Which resolution branch in [`resolve_winning_outcome_from`] decided the epoch winner.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) enum ResolutionSource {
    Explicit,
    ClobConsensus,
    TwapVsStrike,
    SpotVsStrike,
    BookTiebreak,
}

impl ResolutionSource {
    pub(super) const fn as_str(self) -> &'static str {
        match self {
            Self::Explicit => "explicit",
            Self::ClobConsensus => "clob_consensus",
            Self::TwapVsStrike => "twap_vs_strike",
            Self::SpotVsStrike => "spot_vs_strike",
            Self::BookTiebreak => "book_tiebreak",
        }
    }
}

impl LivePaperSimulator {
    pub(super) fn resolve_winning_outcome_with_source(&self) -> (Outcome, ResolutionSource) {
        let imp_up = self
            .market_latest_up
            .as_ref()
            .and_then(terminal_implied_price);
        let imp_dn = self
            .market_latest_dn
            .as_ref()
            .and_then(terminal_implied_price);
        resolve_winning_outcome_from(
            self.explicit_winning_outcome,
            imp_up,
            imp_dn,
            self.latest_twap_60s,
            self.latest_spot,
            self.strike_usd,
        )
    }

    #[cfg(test)]
    pub(super) fn resolve_winning_outcome(&self) -> Outcome {
        self.resolve_winning_outcome_with_source().0
    }

    pub(super) fn settle_expired_epoch_if_needed(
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
        self.clear_pending_replace(Outcome::Up);
        self.clear_pending_replace(Outcome::Down);
        // Snapshot pre-settlement residual leg quantities before settle_epoch zeroes them.
        let residual_q_up_micro = self.ledger.filled_up.0;
        let residual_q_dn_micro = self.ledger.filled_dn.0;
        self.update_window_max_unpaired();
        let window_max_abs_unpaired_micro = self.window_max_abs_unpaired_micro;

        let (winning_outcome, resolution_source) = self.resolve_winning_outcome_with_source();
        let settle_delta = self.ledger.settle_epoch(winning_outcome);
        self.stats.epochs_completed = self.stats.epochs_completed.saturating_add(1);
        self.stats.settlement_pnl_micro =
            self.stats.settlement_pnl_micro.saturating_add(settle_delta);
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
        let (window_dust_shares_micro, window_stranded_shares_micro) =
            self.close_window_counters(unpaired_micro, true, window_realized);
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
                resolution_source: Some(resolution_source.as_str()),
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

    pub(super) fn rollover_to_market(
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
        let prev_twap_60s = self.latest_twap_60s.take();
        // Polymarket 5m BTC markets lock inception strike K = TWAP60(start).
        // On a contiguous rollover (next start == previous expiry), the expired
        // window's terminal 60s TWAP is that exact opening TWAP.
        self.strike_usd = if next_desc.start_ts_ms == self.desc.expiry_ts_ms {
            prev_twap_60s.or(self.latest_spot)
        } else {
            self.latest_spot
        };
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

    pub(super) fn finalize_stats(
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
        self.clear_pending_replace(Outcome::Up);
        self.clear_pending_replace(Outcome::Down);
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
            let (window_dust_shares_micro, window_stranded_shares_micro) =
                self.close_window_counters(unpaired_micro, false, window_realized);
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
                    resolution_source: None,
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

        let total_unreal = self.ledger.unrealized_pnl_micro(mid_up, mid_dn);
        self.stats
            .set_pnl(self.ledger.realized_pnl_micro, total_unreal);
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

/// Terminal winner resolution from an explicit override, book-implied
/// prices, 60-second TWAP vs strike, and instantaneous spot fallback.
/// Pure: the inputs mirror the simulator fields the old method read directly.
pub(super) fn resolve_winning_outcome_from(
    explicit: Option<Outcome>,
    imp_up: Option<MicroUsdc>,
    imp_dn: Option<MicroUsdc>,
    latest_twap_60s: Option<f64>,
    latest_spot: Option<f64>,
    strike_usd: Option<f64>,
) -> (Outcome, ResolutionSource) {
    if let Some(explicit) = explicit {
        return (explicit, ResolutionSource::Explicit);
    }

    // 1. Unambiguous terminal CLOB consensus (`>= $0.85` vs `<= $0.15`,
    //    including one-sided `$0.99 / None` or `None / $0.01` books at expiry).
    const HIGH_CONF: u64 = 850_000;
    const LOW_CONF: u64 = 150_000;
    if let Some(u) = imp_up
        && u.0 >= HIGH_CONF
        && imp_dn.is_none_or(|d| d.0 <= LOW_CONF)
    {
        return (Outcome::Up, ResolutionSource::ClobConsensus);
    }
    if let Some(d) = imp_dn
        && d.0 >= HIGH_CONF
        && imp_up.is_none_or(|u| u.0 <= LOW_CONF)
    {
        return (Outcome::Down, ResolutionSource::ClobConsensus);
    }
    if let Some(u) = imp_up
        && u.0 <= LOW_CONF
        && imp_dn.is_none()
    {
        return (Outcome::Down, ResolutionSource::ClobConsensus);
    }
    if let Some(d) = imp_dn
        && d.0 <= LOW_CONF
        && imp_up.is_none()
    {
        return (Outcome::Up, ResolutionSource::ClobConsensus);
    }

    // 2. Terminal 60-second TWAP vs strike (Polymarket resolves on TWAP60(T) >= TWAP60(s0)).
    if let (Some(twap), Some(strike)) = (latest_twap_60s, strike_usd) {
        if twap >= strike {
            return (Outcome::Up, ResolutionSource::TwapVsStrike);
        }
        return (Outcome::Down, ResolutionSource::TwapVsStrike);
    }

    // 3. Instantaneous spot vs strike fallback when 60s TWAP is unavailable.
    if let (Some(spot), Some(strike)) = (latest_spot, strike_usd) {
        if spot >= strike {
            return (Outcome::Up, ResolutionSource::SpotVsStrike);
        }
        return (Outcome::Down, ResolutionSource::SpotVsStrike);
    }

    // 4. Fallback book-implied tiebreaker.
    if imp_up.unwrap_or(MicroUsdc(500_000)) >= imp_dn.unwrap_or(MicroUsdc(500_000)) {
        (Outcome::Up, ResolutionSource::BookTiebreak)
    } else {
        (Outcome::Down, ResolutionSource::BookTiebreak)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn px(v: u64) -> Option<MicroUsdc> {
        Some(MicroUsdc(v))
    }

    #[test]
    fn explicit_outcome_wins_over_books_and_spot() {
        assert_eq!(
            resolve_winning_outcome_from(
                Some(Outcome::Down),
                px(990_000),
                px(10_000),
                Some(200.0),
                Some(200.0),
                Some(100.0),
            ),
            (Outcome::Down, ResolutionSource::Explicit)
        );
    }

    #[test]
    fn terminal_consensus_decides_without_spot() {
        assert_eq!(
            resolve_winning_outcome_from(None, px(900_000), px(100_000), None, None, None),
            (Outcome::Up, ResolutionSource::ClobConsensus)
        );
        assert_eq!(
            resolve_winning_outcome_from(None, px(100_000), px(900_000), None, None, None),
            (Outcome::Down, ResolutionSource::ClobConsensus)
        );
        // One-sided books at expiry.
        assert_eq!(
            resolve_winning_outcome_from(None, px(990_000), None, None, None, None),
            (Outcome::Up, ResolutionSource::ClobConsensus)
        );
        assert_eq!(
            resolve_winning_outcome_from(None, px(10_000), None, None, None, None),
            (Outcome::Down, ResolutionSource::ClobConsensus)
        );
        assert_eq!(
            resolve_winning_outcome_from(None, None, px(10_000), None, None, None),
            (Outcome::Up, ResolutionSource::ClobConsensus)
        );
    }

    #[test]
    fn ambiguous_books_prefer_twap_vs_strike_over_spot() {
        assert_eq!(
            resolve_winning_outcome_from(
                None,
                px(500_000),
                px(500_000),
                Some(101.0),
                Some(99.0),
                Some(100.0),
            ),
            (Outcome::Up, ResolutionSource::TwapVsStrike)
        );
        assert_eq!(
            resolve_winning_outcome_from(
                None,
                px(500_000),
                px(500_000),
                Some(100.0),
                Some(99.0),
                Some(100.0),
            ),
            (Outcome::Up, ResolutionSource::TwapVsStrike)
        );
        assert_eq!(
            resolve_winning_outcome_from(
                None,
                px(500_000),
                px(500_000),
                Some(99.0),
                Some(101.0),
                Some(100.0),
            ),
            (Outcome::Down, ResolutionSource::TwapVsStrike)
        );
    }

    #[test]
    fn ambiguous_books_fall_through_to_spot_vs_strike_when_twap_missing() {
        assert_eq!(
            resolve_winning_outcome_from(
                None,
                px(500_000),
                px(500_000),
                None,
                Some(101.0),
                Some(100.0),
            ),
            (Outcome::Up, ResolutionSource::SpotVsStrike)
        );
        assert_eq!(
            resolve_winning_outcome_from(
                None,
                px(500_000),
                px(500_000),
                None,
                Some(100.0),
                Some(100.0),
            ),
            (Outcome::Up, ResolutionSource::SpotVsStrike)
        );
        assert_eq!(
            resolve_winning_outcome_from(
                None,
                px(500_000),
                px(500_000),
                None,
                Some(99.0),
                Some(100.0),
            ),
            (Outcome::Down, ResolutionSource::SpotVsStrike)
        );
    }

    #[test]
    fn fallback_compares_implied_prices() {
        assert_eq!(
            resolve_winning_outcome_from(None, px(600_000), px(400_000), None, None, None),
            (Outcome::Up, ResolutionSource::BookTiebreak)
        );
        assert_eq!(
            resolve_winning_outcome_from(None, px(400_000), px(600_000), None, None, None),
            (Outcome::Down, ResolutionSource::BookTiebreak)
        );
        assert_eq!(
            resolve_winning_outcome_from(None, None, None, None, None, None),
            (Outcome::Up, ResolutionSource::BookTiebreak)
        );
    }
}
