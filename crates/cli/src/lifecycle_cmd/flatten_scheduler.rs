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

        let exec_requested = flatten_exec_requested(
            due.outcome,
            due.side,
            due.requested_shares,
            self.ledger.filled_up,
            self.ledger.filled_dn,
        );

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
    #[allow(clippy::too_many_arguments)]
    pub(super) fn schedule_flatten_from_command(
        &mut self,
        outcome: Outcome,
        price: MicroUsdc,
        size: SharesMicro,
        reason: String,
        now_ms: u64,
        now_ns: u64,
        tau_secs: u64,
        r_trace: Option<&RiskActorTrace>,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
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
            // A flatten supersedes any replacement held behind a pending cancel;
            // flushing it afterwards would rest a fresh quote during the flatten.
            self.clear_pending_replace(o);
            if !self.has_any_active_broker_order(o, OrderSide::Buy) {
                self.pending_feedback
                    .push(RiskFeedback::OnCancelAck { outcome: o });
            }
        }

        let (requested_shares, side) =
            flatten_request(outcome, size, self.ledger.filled_up, self.ledger.filled_dn);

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
        Ok(())
    }
}

/// Shares a flatten command asks for, and the side that reduces inventory:
/// the net delta between the legs, capped at the command size. The side is
/// Sell when the flatten outcome leg holds more shares, else Buy.
pub(super) fn flatten_request(
    outcome: Outcome,
    size: SharesMicro,
    filled_up: SharesMicro,
    filled_dn: SharesMicro,
) -> (u64, OrderSide) {
    let (target_shares, opposite_shares) = match outcome {
        Outcome::Up => (filled_up, filled_dn),
        Outcome::Down => (filled_dn, filled_up),
    };
    let net_delta = target_shares.0.abs_diff(opposite_shares.0);
    let requested_shares = size.0.min(net_delta);
    let side = if target_shares > opposite_shares {
        OrderSide::Sell
    } else {
        OrderSide::Buy
    };
    (requested_shares, side)
}

/// Shares of a due pending flatten that still reduce inventory, capped at
/// the requested size. Zero when inventory already moved past the delta.
pub(super) fn flatten_exec_requested(
    outcome: Outcome,
    side: OrderSide,
    requested_shares: u64,
    filled_up: SharesMicro,
    filled_dn: SharesMicro,
) -> u64 {
    let (target_shares, opposite_shares) = match outcome {
        Outcome::Up => (filled_up, filled_dn),
        Outcome::Down => (filled_dn, filled_up),
    };
    let remaining_delta = match side {
        OrderSide::Buy => opposite_shares.0.saturating_sub(target_shares.0),
        OrderSide::Sell => target_shares.0.saturating_sub(opposite_shares.0),
    };
    requested_shares.min(remaining_delta)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn shares(v: u64) -> SharesMicro {
        SharesMicro(v)
    }

    #[test]
    fn flatten_request_caps_at_net_delta_and_picks_reducing_side() {
        // Up leg long 100, down leg 30: net delta 70.
        let (req, side) = flatten_request(Outcome::Up, shares(50), shares(100), shares(30));
        assert_eq!(req, 50);
        assert_eq!(side, OrderSide::Sell);
        let (req, side) = flatten_request(Outcome::Up, shares(90), shares(100), shares(30));
        assert_eq!(req, 70);
        assert_eq!(side, OrderSide::Sell);
        // Down leg is the short side here: buying down reduces it.
        let (req, side) = flatten_request(Outcome::Down, shares(90), shares(100), shares(30));
        assert_eq!(req, 70);
        assert_eq!(side, OrderSide::Buy);
        // Balanced inventory: nothing to flatten, side defaults to Buy.
        let (req, side) = flatten_request(Outcome::Up, shares(10), shares(40), shares(40));
        assert_eq!(req, 0);
        assert_eq!(side, OrderSide::Buy);
    }

    #[test]
    fn flatten_exec_requested_counts_only_delta_in_flatten_direction() {
        // Sell up: long 100 vs 30 leaves 70 reducible, capped by the request.
        assert_eq!(
            flatten_exec_requested(Outcome::Up, OrderSide::Sell, 80, shares(100), shares(30)),
            70
        );
        assert_eq!(
            flatten_exec_requested(Outcome::Up, OrderSide::Sell, 40, shares(100), shares(30)),
            40
        );
        // Buy up reduces a short up position: opposite 100 - target 30 = 70.
        assert_eq!(
            flatten_exec_requested(Outcome::Up, OrderSide::Buy, 80, shares(30), shares(100)),
            70
        );
        // Inventory already past the delta in the flatten direction: zero.
        assert_eq!(
            flatten_exec_requested(Outcome::Up, OrderSide::Sell, 80, shares(30), shares(100)),
            0
        );
        assert_eq!(
            flatten_exec_requested(Outcome::Down, OrderSide::Buy, 80, shares(30), shares(100)),
            0
        );
    }
}
