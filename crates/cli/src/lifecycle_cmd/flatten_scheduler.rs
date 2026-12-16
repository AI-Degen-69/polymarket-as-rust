//! Pending FAK flatten scheduling: arming, executing due flattens
//! against the book, and cancelling unfilled pending flattens.

use super::*;

impl LivePaperSimulator {
    pub(super) fn flatten_latency_ms(&self) -> u64 {
        let wire = self.broker.config().order_latency_ms;
        if wire == 0 {
            0
        } else {
            wire.saturating_add(self.desc.taker_delay_ms)
        }
    }

    pub(super) fn process_due_pending_flatten(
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

    pub(super) fn cancel_pending_flatten_unfilled(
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
}
