//! Order lifecycle: submit/cancel against the paper broker, order
//! action telemetry, and ExecutionCommand dispatch.

use super::*;

impl LivePaperSimulator {
    /// Consumes L2 depth filled by a simulated taker flatten so subsequent 10Hz ticks do not
    /// repeatedly fill against already-depleted book levels before the next market update.
    pub(super) fn consume_book_liquidity(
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
    pub(super) fn cap_order_size_for_leg(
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

    pub(super) fn has_any_active_broker_order(&self, outcome: Outcome, side: OrderSide) -> bool {
        self.broker
            .orders()
            .values()
            .any(|o| o.outcome == outcome && o.side == side && o.status.is_active())
    }

    #[allow(clippy::too_many_arguments)]
    pub(super) fn record_order_lifecycle_for_order(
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

    pub(super) fn record_cancel_initiated_lifecycle(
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

    pub(super) fn handle_broker_acks(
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
                    // Flush a held replacement before the risk actor sees the ack:
                    // its PlaceAck then moves the FSM PendingCancel -> Live, and
                    // suppressing OnCancelAck here prevents the actor from going
                    // Idle and emitting a duplicate SubmitNew for the same quote.
                    let submitted = self.flush_pending_replace(outcome, now_ms, now_ns, jsonl)?;
                    if submitted != Some(true) {
                        self.pending_feedback
                            .push(RiskFeedback::OnCancelAck { outcome });
                    }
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

    pub(super) fn submit_broker_order(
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

    pub(super) fn cancel_all_resting_orders(&mut self, now_ms: u64) -> Vec<(Outcome, u64)> {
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

    pub(super) fn cancel_all_and_record(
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

    pub(super) fn cancel_leg_order(
        &mut self,
        outcome: Outcome,
        order_id: &str,
        now_ms: u64,
    ) -> bool {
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

    pub(super) fn execute_commands(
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
                    self.handle_cancel_all_command(
                        reason, now_ms, now_ns, tau_secs, r_trace, jsonl,
                    )?;
                }
                ExecutionCommand::Cancel {
                    outcome, order_id, ..
                } => {
                    self.handle_cancel_command(outcome, &order_id, now_ms, now_ns, jsonl)?;
                }
                ExecutionCommand::ExecuteFlattenFak {
                    outcome,
                    price,
                    size,
                    reason,
                } => {
                    self.schedule_flatten_from_command(
                        outcome, price, size, reason, now_ms, now_ns, tau_secs, r_trace, jsonl,
                    )?;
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
                    self.handle_submit_new_command(
                        outcome, price, size, now_ms, now_ns, tau_secs, telemetry, jsonl,
                    )?;
                }
                ExecutionCommand::CancelAndReplace {
                    outcome,
                    old_order_id,
                    new_price,
                    new_size,
                    reason,
                } => {
                    self.handle_cancel_and_replace_command(
                        outcome,
                        old_order_id,
                        new_price,
                        new_size,
                        reason,
                        now_ms,
                        now_ns,
                        tau_secs,
                        telemetry,
                        jsonl,
                    )?;
                }
                ExecutionCommand::Cancel {
                    outcome, order_id, ..
                } => {
                    self.handle_cancel_command(outcome, &order_id, now_ms, now_ns, jsonl)?;
                }
                _ => {}
            }
        }

        // Flush after priority/routine drains so a same-tick Cancel, CancelAll,
        // or flatten command clears the held replacement instead of racing it.
        // Also recovers legs whose CancelAck event was discarded upstream.
        for outcome in [Outcome::Up, Outcome::Down] {
            if self.flush_pending_replace(outcome, now_ms, now_ns, jsonl)? == Some(false) {
                // Ack event never reached handle_broker_acks, so the risk leg
                // is still PendingCancel; signal it so the actor can retry.
                self.pending_feedback
                    .push(RiskFeedback::OnCancelAck { outcome });
            }
        }

        self.process_due_pending_flatten(now_ms, now_ns, jsonl)?;
        let _ = self.publish_registry_snapshot();
        Ok(())
    }

    fn handle_cancel_all_command(
        &mut self,
        reason: String,
        now_ms: u64,
        now_ns: u64,
        tau_secs: u64,
        r_trace: Option<&RiskActorTrace>,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
        let cancel_reason =
            if r_trace.is_some_and(|t| matches!(t.breaker, BreakerStatus::Tripped { .. })) {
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
            self.clear_pending_replace(outcome);
            if !self.has_any_active_broker_order(outcome, OrderSide::Buy) {
                self.pending_feedback
                    .push(RiskFeedback::OnCancelAck { outcome });
            }
        }
        Ok(())
    }

    fn handle_cancel_command(
        &mut self,
        outcome: Outcome,
        order_id: &str,
        now_ms: u64,
        now_ns: u64,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
        // A plain cancel supersedes any replacement queued behind a prior cancel.
        self.clear_pending_replace(outcome);
        let canceled_now = if self.cancel_leg_order(outcome, order_id, now_ms) {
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
        Ok(())
    }

    fn pending_replace_slot(&mut self, outcome: Outcome) -> &mut Option<PendingReplace> {
        match outcome {
            Outcome::Up => &mut self.pending_replace_up,
            Outcome::Down => &mut self.pending_replace_dn,
        }
    }

    pub(super) fn clear_pending_replace(&mut self, outcome: Outcome) {
        *self.pending_replace_slot(outcome) = None;
    }

    /// Drops a held replacement whose superseded order filled. The held quote
    /// predates the fill; the risk actor must re-decide from Idle instead of
    /// the simulator flushing a stale price/size onto a clear leg.
    pub(super) fn clear_pending_replace_for_order(&mut self, outcome: Outcome, sim_id: u64) {
        let slot = self.pending_replace_slot(outcome);
        if slot
            .as_ref()
            .is_some_and(|p| p.old_order_id.parse::<u64>() == Ok(sim_id))
        {
            *slot = None;
        }
    }

    /// True when `order_id` no longer keeps the leg occupied: cancelled, filled,
    /// or unknown with no other active buy order on the leg.
    fn broker_order_gone(&self, outcome: Outcome, order_id: &str) -> bool {
        match order_id.parse::<u64>() {
            Ok(sim_id) => match self.broker.get_order(sim_id) {
                Some(order) => matches!(
                    order.status,
                    SimOrderStatus::Cancelled | SimOrderStatus::Filled
                ),
                None => !self.has_any_active_broker_order(outcome, OrderSide::Buy),
            },
            Err(_) => !self.has_any_active_broker_order(outcome, OrderSide::Buy),
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn submit_and_record(
        &mut self,
        outcome: Outcome,
        price: MicroUsdc,
        size: SharesMicro,
        now_ms: u64,
        now_ns: u64,
        is_replace: bool,
        jsonl: &mut JsonlWriter,
    ) -> Result<bool, Box<dyn Error>> {
        let Some((new_id, capped_size)) = self.submit_broker_order(outcome, price, size, now_ms)
        else {
            return Ok(false);
        };
        if is_replace {
            self.stats.orders_replaced = self.stats.orders_replaced.saturating_add(1);
        } else {
            self.stats.orders_submitted = self.stats.orders_submitted.saturating_add(1);
        }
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
                price,
                size: capped_size,
            });
        }
        Ok(true)
    }

    /// Submits a held replacement once no buy order remains active on the leg.
    /// Returns `None` when nothing was attempted (no held quote or leg still
    /// occupied), `Some(true)` on submit, `Some(false)` on failure. On failure
    /// the held quote is dropped; the superseded cancel is counted/recorded
    /// only when the queueing path had not already done so.
    fn flush_pending_replace(
        &mut self,
        outcome: Outcome,
        now_ms: u64,
        now_ns: u64,
        jsonl: &mut JsonlWriter,
    ) -> Result<Option<bool>, Box<dyn Error>> {
        if self.has_any_active_broker_order(outcome, OrderSide::Buy) {
            return Ok(None);
        }
        let Some(pending) = self.pending_replace_slot(outcome).take() else {
            return Ok(None);
        };
        let submitted = self.submit_and_record(
            outcome,
            pending.price,
            pending.size,
            now_ms,
            now_ns,
            pending.from_cancel_and_replace,
            jsonl,
        )?;
        if !submitted && !pending.cancel_already_recorded && !pending.old_order_id.is_empty() {
            self.stats.orders_canceled = self.stats.orders_canceled.saturating_add(1);
            record_order_action_jsonl(
                jsonl,
                now_ms,
                now_ns,
                outcome,
                &OrderAction::Cancel {
                    outcome,
                    order_id: pending.old_order_id,
                    reason: pending.reason,
                },
                pending.tau_secs,
                OrderActionTelemetry::default(),
            )?;
        }
        Ok(Some(submitted))
    }

    #[allow(clippy::too_many_arguments)]
    fn handle_submit_new_command(
        &mut self,
        outcome: Outcome,
        price: MicroUsdc,
        size: SharesMicro,
        now_ms: u64,
        now_ns: u64,
        tau_secs: u64,
        telemetry: OrderActionTelemetry,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
        if self.has_any_active_broker_order(outcome, OrderSide::Buy) {
            let existing_id = self
                .broker
                .active_order(outcome, OrderSide::Buy)
                .map(|o| o.sim_id);
            let mut cancel_recorded = false;
            if let Some(existing_id) = existing_id
                && self.broker.cancel(existing_id, now_ms).is_ok()
            {
                cancel_recorded = true;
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
            if self.has_any_active_broker_order(outcome, OrderSide::Buy) {
                // Old order stays fillable until its cancel confirms; hold the
                // new quote instead of leaving two live orders on one leg.
                // (active_order excludes PendingCancel, so gate on any-active.)
                *self.pending_replace_slot(outcome) = Some(PendingReplace {
                    price,
                    size,
                    from_cancel_and_replace: false,
                    old_order_id: existing_id.map_or_else(String::new, |id| id.to_string()),
                    reason: CancelReason::RiskSuppressed,
                    tau_secs,
                    cancel_already_recorded: cancel_recorded,
                });
                return Ok(());
            }
        }
        self.clear_pending_replace(outcome);
        if !self.submit_and_record(outcome, price, size, now_ms, now_ns, false, jsonl)?
            && !self.has_any_active_broker_order(outcome, OrderSide::Buy)
        {
            self.pending_feedback
                .push(RiskFeedback::OnCancelAck { outcome });
        }
        Ok(())
    }

    #[allow(clippy::too_many_arguments)]
    fn handle_cancel_and_replace_command(
        &mut self,
        outcome: Outcome,
        old_order_id: String,
        new_price: MicroUsdc,
        new_size: SharesMicro,
        reason: CancelReason,
        now_ms: u64,
        now_ns: u64,
        tau_secs: u64,
        telemetry: OrderActionTelemetry,
        jsonl: &mut JsonlWriter,
    ) -> Result<(), Box<dyn Error>> {
        let canceled_old = self.cancel_leg_order(outcome, &old_order_id, now_ms);
        if canceled_old && let Ok(old_id) = old_order_id.parse::<u64>() {
            self.record_cancel_initiated_lifecycle(old_id, now_ms, now_ns, jsonl)?;
        }
        self.telemetry.record_cancel_replace(now_ms);
        let leg_clear = !self.has_any_active_broker_order(outcome, OrderSide::Buy);
        if !self.broker_order_gone(outcome, &old_order_id) || !leg_clear {
            // Cancel not yet confirmed (or another order still occupies the leg):
            // queue the replacement behind the cancel ack. It flushes in
            // handle_broker_acks on CancelAck, or after the command drains in
            // execute_commands once the leg is clear.
            *self.pending_replace_slot(outcome) = Some(PendingReplace {
                price: new_price,
                size: new_size,
                from_cancel_and_replace: true,
                old_order_id,
                reason,
                tau_secs,
                cancel_already_recorded: false,
            });
            return Ok(());
        }
        self.clear_pending_replace(outcome);
        self.pending_feedback
            .push(RiskFeedback::OnCancelAck { outcome });
        let submitted =
            self.submit_and_record(outcome, new_price, new_size, now_ms, now_ns, true, jsonl)?;
        if !submitted && canceled_old {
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
        Ok(())
    }
}
