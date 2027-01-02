//! Fill accounting: applying broker fills and merges to the ledger,
//! plus the shared window-close counters.

use super::*;

impl LivePaperSimulator {
    pub(super) fn process_fill(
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
        self.clear_pending_replace_for_order(fill.outcome, fill.sim_id);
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

    pub(super) fn record_merge_event(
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

    pub(super) fn update_window_max_unpaired(&mut self) {
        let unpaired = self.ledger.filled_up.0.abs_diff(self.ledger.filled_dn.0);
        self.window_max_abs_unpaired_micro = self.window_max_abs_unpaired_micro.max(unpaired);
    }

    /// Shared window-close accounting for the settled and incomplete paths:
    /// classify the residual unpaired queue into dust vs stranded, then fold
    /// the window into the cumulative counters. Returns the (dust, stranded)
    /// split for the window_end event.
    pub(super) fn close_window_counters(
        &mut self,
        unpaired_micro: u64,
        complete: bool,
        window_realized: i64,
    ) -> (u64, u64) {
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
        if complete {
            self.windows_complete = self.windows_complete.saturating_add(1);
        } else {
            self.windows_incomplete = self.windows_incomplete.saturating_add(1);
        }
        self.cum_residual_dust_shares_micro = self
            .cum_residual_dust_shares_micro
            .saturating_add(window_dust_shares_micro);
        self.cum_residual_stranded_shares_micro = self
            .cum_residual_stranded_shares_micro
            .saturating_add(window_stranded_shares_micro);
        (window_dust_shares_micro, window_stranded_shares_micro)
    }
}
