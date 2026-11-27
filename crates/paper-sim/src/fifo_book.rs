use std::collections::BTreeMap;

use core_types::{MicroUsdc, ONE_DOLLAR_MICRO, OrderSide, Outcome, SharesMicro};
use serde::{Deserialize, Serialize};

use crate::error::PaperSimError;

/// Provenance state of the book depth observed when an order entered the simulated FIFO queue.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
pub enum QueueDepthState {
    /// Book snapshot was valid and reported explicit positive depth at the limit price.
    #[default]
    Known,
    /// Book snapshot was valid and verified zero resting depth ahead at the limit price.
    Zero,
    /// Depth at the limit price was incomplete (e.g., crossed book, delta-only, or beyond top-10).
    /// Conservative rule: refuses at-price queue fills; allows strict trade-through only.
    Incomplete,
    /// No valid book snapshot had arrived yet at submission.
    /// Conservative rule: refuses all passive fills.
    Missing,
}

impl QueueDepthState {
    /// String label for telemetry logs.
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Known => "known",
            Self::Zero => "zero",
            Self::Incomplete => "incomplete",
            Self::Missing => "missing",
        }
    }
}

/// Exchange acknowledgement event emitted by `FifoPaperBroker` when simulated wire latency elapses.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum BrokerAckEvent {
    /// Order placement arrived at the exchange (`PendingPlace -> Live`).
    PlaceAck {
        sim_id: u64,
        outcome: Outcome,
        price: MicroUsdc,
        size: SharesMicro,
        submitted_at_ms: u64,
        ack_at_ms: u64,
    },
    /// Cancellation completed on the exchange (`PendingCancel`/`PendingPlaceThenCancel -> Cancelled`).
    CancelAck {
        sim_id: u64,
        outcome: Outcome,
        was_pending_place: bool,
        submitted_at_ms: u64,
        acked_at_ms: Option<u64>,
        cancel_requested_at_ms: Option<u64>,
        cancel_ack_at_ms: u64,
    },
}

/// Queue decay policy for book updates ahead of resting orders.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
pub enum QueueDecayPolicy {
    /// Only public trade prints deplete volume ahead in the queue (default conservative).
    #[default]
    Conservative,
    /// Book depth drops immediately reduce `volume_ahead = min(volume_ahead, new_depth)`.
    Optimistic,
}

/// Configuration parameters for simulated wire latency and queue behavior.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct FifoBrokerConfig {
    /// One-way wire placement latency in milliseconds (default `40ms`).
    pub order_latency_ms: u64,
    /// Cancel in-flight wire latency in milliseconds (default `40ms`).
    pub cancel_latency_ms: u64,
    /// Policy governing queue depletion on book depth drops.
    pub queue_decay_policy: QueueDecayPolicy,
}

impl Default for FifoBrokerConfig {
    fn default() -> Self {
        Self {
            order_latency_ms: 40,
            cancel_latency_ms: 40,
            queue_decay_policy: QueueDecayPolicy::Conservative,
        }
    }
}

/// Lifecycle state machine of a simulated resting order.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum SimOrderStatus {
    /// In flight to exchange; cannot be filled until `active_at_ms`.
    PendingPlace { active_at_ms: u64 },
    /// Cancel arrived while placement was still in flight; activates at `active_at_ms`
    /// and transitions to `PendingCancel { cancel_at_ms }` until `cancel_at_ms`.
    PendingPlaceThenCancel {
        active_at_ms: u64,
        cancel_at_ms: u64,
    },
    /// Resting on the exchange orderbook with queue priority.
    Live,
    /// Cancel request in flight; STILL subject to fills until `cancel_at_ms`!
    PendingCancel { cancel_at_ms: u64 },
    /// Completely filled.
    Filled,
    /// Cancel confirmed and removed from the active book.
    Cancelled,
}

impl SimOrderStatus {
    /// Returns true if the order is live or in-flight cancelling (and thus fillable).
    #[must_use]
    pub const fn is_fillable(self) -> bool {
        matches!(self, Self::Live | Self::PendingCancel { .. })
    }

    /// Returns true if the order is actively resting or in-flight (not final).
    #[must_use]
    pub const fn is_active(self) -> bool {
        matches!(
            self,
            Self::PendingPlace { .. }
                | Self::PendingPlaceThenCancel { .. }
                | Self::Live
                | Self::PendingCancel { .. }
        )
    }

    /// String representation for logging.
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::PendingPlace { .. } => "PendingPlace",
            Self::PendingPlaceThenCancel { .. } => "PendingPlaceThenCancel",
            Self::Live => "Live",
            Self::PendingCancel { .. } => "PendingCancel",
            Self::Filled => "Filled",
            Self::Cancelled => "Cancelled",
        }
    }
}

/// Simulated resting order tracked in the FIFO matching engine.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SimOrder {
    /// Monotonic unique order sequence ID.
    pub sim_id: u64,
    /// Market outcome (`Up` or `Down`).
    pub outcome: Outcome,
    /// Order side (`Buy` or `Sell`).
    pub side: OrderSide,
    /// Limit price in micro-USDC.
    pub price: MicroUsdc,
    /// Initial order size in micro-shares.
    pub original_size: SharesMicro,
    /// Unfilled order size in micro-shares.
    pub remaining_size: SharesMicro,
    /// Volume ahead of this order in the FIFO queue at this price level.
    pub volume_ahead: SharesMicro,
    /// Volume ahead observed when the order was initially submitted (`None` semantics tracked via `queue_depth_state`).
    pub initial_volume_ahead: SharesMicro,
    /// Depth knowledge state at submission (`Known`, `Zero`, `Incomplete`, `Missing`).
    pub queue_depth_state: QueueDepthState,
    /// Current lifecycle status.
    pub status: SimOrderStatus,
    /// Creation timestamp in Unix milliseconds.
    pub created_at_ms: u64,
    /// Timestamp when the order reached `Live` (`None` while still `PendingPlace` or canceled before activation).
    pub acked_at_ms: Option<u64>,
    /// Timestamp when cancellation was requested (`None` if not canceled).
    pub cancel_requested_at_ms: Option<u64>,
    /// Post-only flag (always true for passive maker quotes).
    pub is_post_only: bool,
}

/// Execution fill event emitted when a resting order matches a public trade.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct SimFill {
    /// ID of the simulated order that filled.
    pub sim_id: u64,
    /// Market outcome (`Up` or `Down`).
    pub outcome: Outcome,
    /// Order side (`Buy` or `Sell`).
    pub side: OrderSide,
    /// Execution price in micro-USDC.
    pub price: MicroUsdc,
    /// Executed fill quantity in micro-shares.
    pub filled_shares: SharesMicro,
    /// Execution timestamp in Unix milliseconds.
    pub fill_ts_ms: u64,
    /// True if executed as a passive maker fill (0 platform fee).
    pub is_maker: bool,
}

/// Top-of-book and L2 FIFO queue-aware paper broker matching engine.
#[derive(Debug, Clone)]
pub struct FifoPaperBroker {
    config: FifoBrokerConfig,
    next_seq: u64,
    orders: BTreeMap<u64, SimOrder>,
}

/// Parameters for submitting a new simulated maker order.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct NewOrderParams {
    /// Market outcome (`Up` or `Down`).
    pub outcome: Outcome,
    /// Order side (`Buy` or `Sell`).
    pub side: OrderSide,
    /// Limit price in micro-USDC.
    pub price: MicroUsdc,
    /// Initial order size in micro-shares.
    pub size: SharesMicro,
    /// Submission timestamp in Unix milliseconds.
    pub now_ms: u64,
    /// Current best bid price (if available) for post-only crossing validation.
    pub current_best_bid: Option<MicroUsdc>,
    /// Current best ask price (if available) for post-only crossing validation.
    pub current_best_ask: Option<MicroUsdc>,
    /// Book depth resting at this price level ahead in queue.
    pub book_depth_at_price: SharesMicro,
}

impl FifoPaperBroker {
    /// Constructs a new FIFO paper broker with the given latency configuration.
    #[must_use]
    pub const fn new(config: FifoBrokerConfig) -> Self {
        Self {
            config,
            next_seq: 0,
            orders: BTreeMap::new(),
        }
    }

    /// Returns the configuration.
    #[must_use]
    pub const fn config(&self) -> &FifoBrokerConfig {
        &self.config
    }

    /// Advances the broker clock, emitting ordered `BrokerAckEvent`s
    /// (`CancelAck` before `PlaceAck` when both land on the same millisecond).
    pub fn update_time_with_acks(&mut self, now_ms: u64) -> Vec<BrokerAckEvent> {
        let mut cancel_acks = Vec::new();
        let mut place_acks = Vec::new();
        for order in self.orders.values_mut() {
            match order.status {
                SimOrderStatus::PendingPlace { active_at_ms } if now_ms >= active_at_ms => {
                    order.status = SimOrderStatus::Live;
                    order.acked_at_ms = Some(active_at_ms);
                    place_acks.push(BrokerAckEvent::PlaceAck {
                        sim_id: order.sim_id,
                        outcome: order.outcome,
                        price: order.price,
                        size: order.original_size,
                        submitted_at_ms: order.created_at_ms,
                        ack_at_ms: active_at_ms,
                    });
                }
                SimOrderStatus::PendingPlaceThenCancel {
                    active_at_ms: _,
                    cancel_at_ms,
                } if now_ms >= cancel_at_ms => {
                    order.status = SimOrderStatus::Cancelled;
                    cancel_acks.push(BrokerAckEvent::CancelAck {
                        sim_id: order.sim_id,
                        outcome: order.outcome,
                        was_pending_place: true,
                        submitted_at_ms: order.created_at_ms,
                        acked_at_ms: order.acked_at_ms,
                        cancel_requested_at_ms: order.cancel_requested_at_ms,
                        cancel_ack_at_ms: cancel_at_ms,
                    });
                }
                SimOrderStatus::PendingPlaceThenCancel {
                    active_at_ms,
                    cancel_at_ms,
                } if now_ms >= active_at_ms => {
                    order.status = SimOrderStatus::PendingCancel { cancel_at_ms };
                    order.acked_at_ms = Some(active_at_ms);
                    place_acks.push(BrokerAckEvent::PlaceAck {
                        sim_id: order.sim_id,
                        outcome: order.outcome,
                        price: order.price,
                        size: order.original_size,
                        submitted_at_ms: order.created_at_ms,
                        ack_at_ms: active_at_ms,
                    });
                }
                SimOrderStatus::PendingCancel { cancel_at_ms } if now_ms >= cancel_at_ms => {
                    order.status = SimOrderStatus::Cancelled;
                    cancel_acks.push(BrokerAckEvent::CancelAck {
                        sim_id: order.sim_id,
                        outcome: order.outcome,
                        was_pending_place: false,
                        submitted_at_ms: order.created_at_ms,
                        acked_at_ms: order.acked_at_ms,
                        cancel_requested_at_ms: order.cancel_requested_at_ms,
                        cancel_ack_at_ms: cancel_at_ms,
                    });
                }
                _ => {}
            }
        }
        cancel_acks.extend(place_acks);
        cancel_acks
    }

    /// Advances the broker clock, promoting pending placements to live
    /// and finalizing pending cancels that reached their flight deadline.
    pub fn update_time(&mut self, now_ms: u64) {
        let _ = self.update_time_with_acks(now_ms);
    }

    /// Submits a new maker limit order with strict Post-Only crossing validation,
    /// FIFO queue initialization, and simulated wire placement latency.
    pub fn submit_new(&mut self, params: NewOrderParams) -> Result<u64, PaperSimError> {
        let depth_state = if params.book_depth_at_price.0 > 0 {
            QueueDepthState::Known
        } else {
            QueueDepthState::Zero
        };
        self.submit_new_with_depth_state(params, depth_state)
    }

    /// Submits a new maker limit order with explicit queue-depth provenance state.
    pub fn submit_new_with_depth_state(
        &mut self,
        params: NewOrderParams,
        queue_depth_state: QueueDepthState,
    ) -> Result<u64, PaperSimError> {
        if params.price.0 == 0 || params.price.0 >= ONE_DOLLAR_MICRO {
            return Err(PaperSimError::InvalidOrderPrice {
                price: params.price,
            });
        }
        if params.size.0 == 0 {
            return Err(PaperSimError::InvalidOrderSize {
                shares: params.size,
            });
        }

        // Post-Only crossing rejection check
        match params.side {
            OrderSide::Buy => {
                if let Some(best_ask) = params.current_best_ask
                    && params.price.0 >= best_ask.0
                {
                    return Err(PaperSimError::PostOnlyCrossed {
                        price: params.price,
                        best_ask,
                    });
                }
            }
            OrderSide::Sell => {
                if let Some(best_bid) = params.current_best_bid
                    && params.price.0 <= best_bid.0
                {
                    return Err(PaperSimError::PostOnlyCrossedSell {
                        price: params.price,
                        best_bid,
                    });
                }
            }
        }

        // Advance time first to ensure accurate state
        self.update_time(params.now_ms);

        self.next_seq = self
            .next_seq
            .checked_add(1)
            .ok_or(PaperSimError::ArithmeticOverflow)?;
        let sim_id = self.next_seq;

        let (status, acked_at_ms) = if self.config.order_latency_ms == 0 {
            (SimOrderStatus::Live, Some(params.now_ms))
        } else {
            (
                SimOrderStatus::PendingPlace {
                    active_at_ms: params.now_ms.saturating_add(self.config.order_latency_ms),
                },
                None,
            )
        };

        let order = SimOrder {
            sim_id,
            outcome: params.outcome,
            side: params.side,
            price: params.price,
            original_size: params.size,
            remaining_size: params.size,
            volume_ahead: params.book_depth_at_price,
            initial_volume_ahead: params.book_depth_at_price,
            queue_depth_state,
            status,
            created_at_ms: params.now_ms,
            acked_at_ms,
            cancel_requested_at_ms: None,
            is_post_only: true,
        };

        self.orders.insert(sim_id, order);
        Ok(sim_id)
    }

    /// Requests cancellation of a resting order, modeling wire flight latency.
    ///
    /// The order remains fillable until `now_ms >= cancel_at_ms`.
    pub fn cancel(&mut self, sim_id: u64, now_ms: u64) -> Result<(), PaperSimError> {
        self.update_time(now_ms);
        let order = self
            .orders
            .get_mut(&sim_id)
            .ok_or(PaperSimError::OrderNotFound { sim_id })?;

        match order.status {
            SimOrderStatus::Live => {
                order.cancel_requested_at_ms = Some(now_ms);
                if self.config.cancel_latency_ms == 0 {
                    order.status = SimOrderStatus::Cancelled;
                } else {
                    order.status = SimOrderStatus::PendingCancel {
                        cancel_at_ms: now_ms.saturating_add(self.config.cancel_latency_ms),
                    };
                }
                Ok(())
            }
            SimOrderStatus::PendingPlace { active_at_ms } => {
                order.cancel_requested_at_ms = Some(now_ms);
                // Cancel was fired while placement was still in flight.
                // The cancel arrives at now_ms + cancel_latency_ms.
                let cancel_at_ms = now_ms.saturating_add(self.config.cancel_latency_ms);
                if cancel_at_ms <= active_at_ms {
                    // Cancel catches up or arrives before/with placement -> never goes live
                    order.status = SimOrderStatus::Cancelled;
                } else {
                    // Remains unfillable until active_at_ms, then fillable until cancel_at_ms.
                    order.status = SimOrderStatus::PendingPlaceThenCancel {
                        active_at_ms,
                        cancel_at_ms,
                    };
                }
                Ok(())
            }
            SimOrderStatus::PendingCancel { .. }
            | SimOrderStatus::PendingPlaceThenCancel { .. } => Ok(()),
            SimOrderStatus::Filled => Err(PaperSimError::InvalidCancelState {
                sim_id,
                status: "Filled",
            }),
            SimOrderStatus::Cancelled => Err(PaperSimError::InvalidCancelState {
                sim_id,
                status: "Cancelled",
            }),
        }
    }

    /// Immediately cancels every active or pending-cancel order (used at epoch settlement
    /// so expired-epoch orders cannot receive post-settlement fills).
    pub fn force_cancel_all(&mut self) -> usize {
        let mut cancelled = 0_usize;
        for order in self.orders.values_mut() {
            if order.status.is_active() {
                order.status = SimOrderStatus::Cancelled;
                cancelled = cancelled.saturating_add(1);
            }
        }
        cancelled
    }

    /// Evaluates a public trade event against fillable resting orders on the book.
    ///
    /// Follows strict FIFO queue priority:
    /// - Trade through (`trade_price < order.price` for Buy): fills `min(remaining, trade_size)`.
    /// - At limit (`trade_price == order.price`): decrements `volume_ahead`; fills `min(remaining, trade_size - prev_vol)`.
    /// - Out of range: no fill.
    pub fn on_public_trade(
        &mut self,
        outcome: Outcome,
        trade_price: MicroUsdc,
        trade_size: SharesMicro,
        now_ms: u64,
    ) -> Vec<SimFill> {
        self.on_public_trade_inner(outcome, None, trade_price, trade_size, now_ms)
            .0
    }

    /// Evaluates a directional public trade event against fillable resting orders on the book.
    ///
    /// Only sell-aggressor trades (`OrderSide::Sell`) can consume resting buy orders,
    /// and only buy-aggressor trades (`OrderSide::Buy`) can consume resting sell orders.
    pub fn on_public_trade_with_side(
        &mut self,
        outcome: Outcome,
        trade_side: OrderSide,
        trade_price: MicroUsdc,
        trade_size: SharesMicro,
        now_ms: u64,
    ) -> Vec<SimFill> {
        self.on_public_trade_inner(outcome, Some(trade_side), trade_price, trade_size, now_ms)
            .0
    }

    /// Evaluates a directional public trade event and also returns all ordered `BrokerAckEvent`s
    /// triggered by advancing the broker clock to `now_ms`.
    pub fn on_public_trade_with_side_and_acks(
        &mut self,
        outcome: Outcome,
        trade_side: OrderSide,
        trade_price: MicroUsdc,
        trade_size: SharesMicro,
        now_ms: u64,
    ) -> (Vec<SimFill>, Vec<BrokerAckEvent>) {
        self.on_public_trade_inner(outcome, Some(trade_side), trade_price, trade_size, now_ms)
    }

    fn on_public_trade_inner(
        &mut self,
        outcome: Outcome,
        trade_side: Option<OrderSide>,
        trade_price: MicroUsdc,
        trade_size: SharesMicro,
        now_ms: u64,
    ) -> (Vec<SimFill>, Vec<BrokerAckEvent>) {
        let acks = self.update_time_with_acks(now_ms);

        let mut fills = Vec::new();
        let mut trade_avail = trade_size.0;

        for order in self.orders.values_mut() {
            if order.outcome != outcome
                || !order.status.is_fillable()
                || order.remaining_size.0 == 0
                || order.queue_depth_state == QueueDepthState::Missing
            {
                continue;
            }

            let allow_at_price = matches!(
                order.queue_depth_state,
                QueueDepthState::Known | QueueDepthState::Zero
            );

            match order.side {
                OrderSide::Buy => {
                    if matches!(trade_side, Some(OrderSide::Buy)) {
                        continue;
                    }
                    if trade_price.0 < order.price.0 {
                        // Traded strictly through our bid
                        let fill_qty = order.remaining_size.0.min(trade_avail);
                        if fill_qty > 0 {
                            order.remaining_size.0 =
                                order.remaining_size.0.saturating_sub(fill_qty);
                            order.volume_ahead = SharesMicro::ZERO;
                            trade_avail = trade_avail.saturating_sub(fill_qty);
                            fills.push(SimFill {
                                sim_id: order.sim_id,
                                outcome,
                                side: order.side,
                                price: order.price,
                                filled_shares: SharesMicro(fill_qty),
                                fill_ts_ms: now_ms,
                                is_maker: true,
                            });
                        }
                    } else if trade_price.0 == order.price.0 && allow_at_price {
                        // Traded at our bid price: queue depletion
                        let prev_vol = order.volume_ahead.0;
                        order.volume_ahead.0 = order.volume_ahead.0.saturating_sub(trade_avail);
                        let reachable = trade_avail.saturating_sub(prev_vol);
                        let fill_qty = order.remaining_size.0.min(reachable);
                        if fill_qty > 0 {
                            order.remaining_size.0 =
                                order.remaining_size.0.saturating_sub(fill_qty);
                            trade_avail = trade_avail.saturating_sub(fill_qty);
                            fills.push(SimFill {
                                sim_id: order.sim_id,
                                outcome,
                                side: order.side,
                                price: order.price,
                                filled_shares: SharesMicro(fill_qty),
                                fill_ts_ms: now_ms,
                                is_maker: true,
                            });
                        }
                    }
                }
                OrderSide::Sell => {
                    if matches!(trade_side, Some(OrderSide::Sell)) {
                        continue;
                    }
                    if trade_price.0 > order.price.0 {
                        // Traded strictly through our ask
                        let fill_qty = order.remaining_size.0.min(trade_avail);
                        if fill_qty > 0 {
                            order.remaining_size.0 =
                                order.remaining_size.0.saturating_sub(fill_qty);
                            order.volume_ahead = SharesMicro::ZERO;
                            trade_avail = trade_avail.saturating_sub(fill_qty);
                            fills.push(SimFill {
                                sim_id: order.sim_id,
                                outcome,
                                side: order.side,
                                price: order.price,
                                filled_shares: SharesMicro(fill_qty),
                                fill_ts_ms: now_ms,
                                is_maker: true,
                            });
                        }
                    } else if trade_price.0 == order.price.0 && allow_at_price {
                        // Traded at our ask price: queue depletion
                        let prev_vol = order.volume_ahead.0;
                        order.volume_ahead.0 = order.volume_ahead.0.saturating_sub(trade_avail);
                        let reachable = trade_avail.saturating_sub(prev_vol);
                        let fill_qty = order.remaining_size.0.min(reachable);
                        if fill_qty > 0 {
                            order.remaining_size.0 =
                                order.remaining_size.0.saturating_sub(fill_qty);
                            trade_avail = trade_avail.saturating_sub(fill_qty);
                            fills.push(SimFill {
                                sim_id: order.sim_id,
                                outcome,
                                side: order.side,
                                price: order.price,
                                filled_shares: SharesMicro(fill_qty),
                                fill_ts_ms: now_ms,
                                is_maker: true,
                            });
                        }
                    }
                }
            }

            if order.remaining_size.0 == 0 {
                order.status = SimOrderStatus::Filled;
            }
        }

        (fills, acks)
    }

    /// Handles book depth drop at `price` on `side`, optionally reducing `volume_ahead` under `Optimistic` decay
    /// for orders with known/verified depth across both `Live` and `PendingCancel` states.
    pub fn on_book_update(
        &mut self,
        outcome: Outcome,
        side: OrderSide,
        price: MicroUsdc,
        new_depth: SharesMicro,
        now_ms: u64,
    ) {
        self.update_time(now_ms);
        if self.config.queue_decay_policy == QueueDecayPolicy::Optimistic {
            for order in self.orders.values_mut() {
                if order.outcome == outcome
                    && order.side == side
                    && order.price == price
                    && order.status.is_fillable()
                    && matches!(
                        order.queue_depth_state,
                        QueueDepthState::Known | QueueDepthState::Zero
                    )
                {
                    order.volume_ahead.0 = order.volume_ahead.0.min(new_depth.0);
                }
            }
        }
    }

    /// Returns distinct prices for all fillable (`Live` or `PendingCancel`) orders matching `(outcome, side)`.
    #[must_use]
    pub fn fillable_prices(&self, outcome: Outcome, side: OrderSide) -> Vec<MicroUsdc> {
        let mut prices = Vec::new();
        for order in self.orders.values() {
            if order.outcome == outcome
                && order.side == side
                && order.status.is_fillable()
                && !prices.contains(&order.price)
            {
                prices.push(order.price);
            }
        }
        prices
    }

    /// Retrieves an order by its unique sequence ID.
    #[must_use]
    pub fn get_order(&self, sim_id: u64) -> Option<&SimOrder> {
        self.orders.get(&sim_id)
    }

    /// Returns all orders currently tracked.
    #[must_use]
    pub const fn orders(&self) -> &BTreeMap<u64, SimOrder> {
        &self.orders
    }

    /// Returns active resting order for an outcome and side (if any).
    #[must_use]
    pub fn active_order(&self, outcome: Outcome, side: OrderSide) -> Option<&SimOrder> {
        self.orders.values().rev().find(|o| {
            o.outcome == outcome
                && o.side == side
                && matches!(
                    o.status,
                    SimOrderStatus::PendingPlace { .. } | SimOrderStatus::Live
                )
        })
    }

    /// Returns total active unhedged open bid notional in micro-USDC for an outcome.
    #[must_use]
    pub fn open_bid_notional(&self, outcome: Outcome) -> u64 {
        let mut notional = 0_u64;
        for order in self.orders.values() {
            if order.outcome == outcome && order.side == OrderSide::Buy && order.status.is_active()
            {
                let cost = (order.remaining_size.0 as u128 * order.price.0 as u128
                    / core_types::MICRO_SCALE as u128) as u64;
                notional = notional.saturating_add(cost);
            }
        }
        notional
    }

    /// Returns total active open bid shares for an outcome.
    #[must_use]
    pub fn open_bid_shares(&self, outcome: Outcome) -> SharesMicro {
        let mut total = 0_u64;
        for order in self.orders.values() {
            if order.outcome == outcome && order.side == OrderSide::Buy && order.status.is_active()
            {
                total = total.saturating_add(order.remaining_size.0);
            }
        }
        SharesMicro(total)
    }
}

#[cfg(test)]
mod tests {
    use core_types::ONE_SHARE_MICRO;

    use super::*;

    #[test]
    fn optimistic_book_update_ignores_opposite_side_depth_drop() {
        let mut broker = FifoPaperBroker::new(FifoBrokerConfig {
            order_latency_ms: 0,
            cancel_latency_ms: 0,
            queue_decay_policy: QueueDecayPolicy::Optimistic,
        });
        let price = MicroUsdc(450_000);
        let id = broker
            .submit_new(NewOrderParams {
                outcome: Outcome::Up,
                side: OrderSide::Buy,
                price,
                size: SharesMicro(20 * ONE_SHARE_MICRO),
                now_ms: 100,
                current_best_bid: Some(price),
                current_best_ask: Some(MicroUsdc(460_000)),
                book_depth_at_price: SharesMicro(100 * ONE_SHARE_MICRO),
            })
            .unwrap();

        // Sell-side book delta at the same price must not shrink a resting Buy order's queue.
        broker.on_book_update(
            Outcome::Up,
            OrderSide::Sell,
            price,
            SharesMicro(10 * ONE_SHARE_MICRO),
            110,
        );
        assert_eq!(
            broker.get_order(id).unwrap().volume_ahead,
            SharesMicro(100 * ONE_SHARE_MICRO)
        );

        // Matching Buy-side book depth drop reduces volume_ahead.
        broker.on_book_update(
            Outcome::Up,
            OrderSide::Buy,
            price,
            SharesMicro(10 * ONE_SHARE_MICRO),
            120,
        );
        assert_eq!(
            broker.get_order(id).unwrap().volume_ahead,
            SharesMicro(10 * ONE_SHARE_MICRO)
        );
    }

    #[test]
    fn cancel_during_pending_place_waits_for_activation_before_becoming_fillable() {
        let mut broker = FifoPaperBroker::new(FifoBrokerConfig {
            order_latency_ms: 40,
            cancel_latency_ms: 50,
            queue_decay_policy: QueueDecayPolicy::Conservative,
        });
        let price = MicroUsdc(450_000);
        let size = SharesMicro(20 * ONE_SHARE_MICRO);

        // Order 1: placed at t=100 (active_at_ms=140), cancelled at t=110 (cancel_at_ms=160).
        let id1 = broker
            .submit_new(NewOrderParams {
                outcome: Outcome::Up,
                side: OrderSide::Buy,
                price,
                size,
                now_ms: 100,
                current_best_bid: Some(price),
                current_best_ask: Some(MicroUsdc(460_000)),
                book_depth_at_price: SharesMicro::ZERO,
            })
            .unwrap();
        broker.cancel(id1, 110).unwrap();
        assert_eq!(
            broker.get_order(id1).unwrap().status,
            SimOrderStatus::PendingPlaceThenCancel {
                active_at_ms: 140,
                cancel_at_ms: 160,
            }
        );

        // Trade-through at t=130 (< active_at_ms=140) must produce 0 fills.
        let fills_early = broker.on_public_trade_with_side(
            Outcome::Up,
            OrderSide::Sell,
            MicroUsdc(440_000),
            SharesMicro(10 * ONE_SHARE_MICRO),
            130,
        );
        assert!(fills_early.is_empty());

        // Trade-through at t=150 (in [140, 160)) transitions to PendingCancel and fills.
        let fills_window = broker.on_public_trade_with_side(
            Outcome::Up,
            OrderSide::Sell,
            MicroUsdc(440_000),
            SharesMicro(10 * ONE_SHARE_MICRO),
            150,
        );
        assert_eq!(fills_window.len(), 1);
        assert_eq!(
            broker.get_order(id1).unwrap().status,
            SimOrderStatus::PendingCancel { cancel_at_ms: 160 }
        );

        // Order 2: identical window without trade before t=160 cancels cleanly at cancel_at_ms.
        let id2 = broker
            .submit_new(NewOrderParams {
                outcome: Outcome::Up,
                side: OrderSide::Buy,
                price,
                size,
                now_ms: 200,
                current_best_bid: Some(price),
                current_best_ask: Some(MicroUsdc(460_000)),
                book_depth_at_price: SharesMicro::ZERO,
            })
            .unwrap();
        broker.cancel(id2, 210).unwrap();
        let fills_at_cancel = broker.on_public_trade_with_side(
            Outcome::Up,
            OrderSide::Sell,
            MicroUsdc(440_000),
            SharesMicro(10 * ONE_SHARE_MICRO),
            260,
        );
        assert!(fills_at_cancel.is_empty());
        assert_eq!(
            broker.get_order(id2).unwrap().status,
            SimOrderStatus::Cancelled
        );
    }

    #[test]
    fn conservative_queue_depth_states_prevent_unrealistic_fills() {
        let mut broker = FifoPaperBroker::new(FifoBrokerConfig {
            order_latency_ms: 0,
            cancel_latency_ms: 0,
            queue_decay_policy: QueueDecayPolicy::Optimistic,
        });

        let p_inc = broker
            .submit_new_with_depth_state(
                NewOrderParams {
                    outcome: Outcome::Up,
                    side: OrderSide::Buy,
                    price: MicroUsdc(450_000),
                    size: SharesMicro(10 * ONE_SHARE_MICRO),
                    now_ms: 100,
                    current_best_bid: Some(MicroUsdc(490_000)),
                    current_best_ask: Some(MicroUsdc(510_000)),
                    book_depth_at_price: SharesMicro::ZERO,
                },
                QueueDepthState::Incomplete,
            )
            .unwrap();
        let p_miss = broker
            .submit_new_with_depth_state(
                NewOrderParams {
                    outcome: Outcome::Down,
                    side: OrderSide::Buy,
                    price: MicroUsdc(450_000),
                    size: SharesMicro(10 * ONE_SHARE_MICRO),
                    now_ms: 100,
                    current_best_bid: None,
                    current_best_ask: None,
                    book_depth_at_price: SharesMicro::ZERO,
                },
                QueueDepthState::Missing,
            )
            .unwrap();

        // At-price trade must NOT fill Incomplete or Missing
        let at_px_up = broker.on_public_trade_with_side(
            Outcome::Up,
            OrderSide::Sell,
            MicroUsdc(450_000),
            SharesMicro(50 * ONE_SHARE_MICRO),
            110,
        );
        assert!(at_px_up.is_empty());

        // Trade-through on Missing still refuses to fill; Incomplete allows strict trade-through
        let through_dn = broker.on_public_trade_with_side(
            Outcome::Down,
            OrderSide::Sell,
            MicroUsdc(400_000),
            SharesMicro(50 * ONE_SHARE_MICRO),
            120,
        );
        assert!(through_dn.is_empty());
        assert_eq!(
            broker.get_order(p_miss).unwrap().status,
            SimOrderStatus::Live
        );

        let through_up = broker.on_public_trade_with_side(
            Outcome::Up,
            OrderSide::Sell,
            MicroUsdc(440_000),
            SharesMicro(10 * ONE_SHARE_MICRO),
            125,
        );
        assert_eq!(through_up.len(), 1);
        assert_eq!(
            broker.get_order(p_inc).unwrap().status,
            SimOrderStatus::Filled
        );
    }

    #[test]
    fn pending_cancel_updates_queue_before_during_and_stops_at_cancel_ack() {
        let mut broker = FifoPaperBroker::new(FifoBrokerConfig {
            order_latency_ms: 40,
            cancel_latency_ms: 40,
            queue_decay_policy: QueueDecayPolicy::Optimistic,
        });
        let id = broker
            .submit_new_with_depth_state(
                NewOrderParams {
                    outcome: Outcome::Up,
                    side: OrderSide::Buy,
                    price: MicroUsdc(480_000),
                    size: SharesMicro(20 * ONE_SHARE_MICRO),
                    now_ms: 100,
                    current_best_bid: Some(MicroUsdc(480_000)),
                    current_best_ask: Some(MicroUsdc(500_000)),
                    book_depth_at_price: SharesMicro(50 * ONE_SHARE_MICRO),
                },
                QueueDepthState::Known,
            )
            .unwrap();

        // Advance to t=140 -> PlaceAck emitted, order is Live
        let acks_140 = broker.update_time_with_acks(140);
        assert_eq!(acks_140.len(), 1);
        assert!(
            matches!(acks_140[0], BrokerAckEvent::PlaceAck { sim_id, ack_at_ms: 140, .. } if sim_id == id)
        );

        // Partial fill before cancel request (after dropping queue via book update to 5sh)
        broker.on_book_update(
            Outcome::Up,
            OrderSide::Buy,
            MicroUsdc(480_000),
            SharesMicro(5 * ONE_SHARE_MICRO),
            150,
        );
        let fills_pre = broker.on_public_trade_with_side(
            Outcome::Up,
            OrderSide::Sell,
            MicroUsdc(480_000),
            SharesMicro(10 * ONE_SHARE_MICRO),
            160,
        );
        assert_eq!(fills_pre.len(), 1);
        assert_eq!(fills_pre[0].filled_shares, SharesMicro(5 * ONE_SHARE_MICRO));

        // Cancel requested at t=200 (cancel_at_ms=240)
        broker.cancel(id, 200).unwrap();
        assert_eq!(
            broker.fillable_prices(Outcome::Up, OrderSide::Buy),
            vec![MicroUsdc(480_000)]
        );
        // Simulate remaining depth=20 ahead, snapshot drop during PendingCancel to 3sh
        broker.on_book_update(
            Outcome::Up,
            OrderSide::Buy,
            MicroUsdc(480_000),
            SharesMicro(3 * ONE_SHARE_MICRO),
            210,
        );
        // Fill during cancel latency at t=220 (still PendingCancel!)
        let fills_during = broker.on_public_trade_with_side(
            Outcome::Up,
            OrderSide::Sell,
            MicroUsdc(480_000),
            SharesMicro(8 * ONE_SHARE_MICRO),
            220,
        );
        assert_eq!(fills_during.len(), 1);
        assert_eq!(
            fills_during[0].filled_shares,
            SharesMicro(8 * ONE_SHARE_MICRO)
        );
        assert_eq!(
            broker.get_order(id).unwrap().status,
            SimOrderStatus::PendingCancel { cancel_at_ms: 240 }
        );

        // At exact cancel_at_ms=240, CancelAck runs BEFORE matching -> must NOT fill!
        let (fills_at_ack, acks_240) = broker.on_public_trade_with_side_and_acks(
            Outcome::Up,
            OrderSide::Sell,
            MicroUsdc(470_000),
            SharesMicro(20 * ONE_SHARE_MICRO),
            240,
        );
        assert!(fills_at_ack.is_empty());
        assert_eq!(acks_240.len(), 1);
        assert!(matches!(
            acks_240[0],
            BrokerAckEvent::CancelAck {
                sim_id,
                cancel_ack_at_ms: 240,
                ..
            } if sim_id == id
        ));
        assert_eq!(
            broker.get_order(id).unwrap().status,
            SimOrderStatus::Cancelled
        );
    }

    #[test]
    fn same_timestamp_orders_cancel_ack_before_place_ack() {
        let mut broker = FifoPaperBroker::new(FifoBrokerConfig {
            order_latency_ms: 40,
            cancel_latency_ms: 40,
            queue_decay_policy: QueueDecayPolicy::Conservative,
        });
        let old_id = broker
            .submit_new(NewOrderParams {
                outcome: Outcome::Up,
                side: OrderSide::Buy,
                price: MicroUsdc(480_000),
                size: SharesMicro(10 * ONE_SHARE_MICRO),
                now_ms: 0,
                current_best_bid: Some(MicroUsdc(480_000)),
                current_best_ask: Some(MicroUsdc(500_000)),
                book_depth_at_price: SharesMicro::ZERO,
            })
            .unwrap();
        broker.update_time(50);

        // CancelAndReplace at t=100: both cancel_at_ms and new active_at_ms == 140
        broker.cancel(old_id, 100).unwrap();
        let new_id = broker
            .submit_new(NewOrderParams {
                outcome: Outcome::Up,
                side: OrderSide::Buy,
                price: MicroUsdc(490_000),
                size: SharesMicro(10 * ONE_SHARE_MICRO),
                now_ms: 100,
                current_best_bid: Some(MicroUsdc(480_000)),
                current_best_ask: Some(MicroUsdc(500_000)),
                book_depth_at_price: SharesMicro::ZERO,
            })
            .unwrap();

        let acks = broker.update_time_with_acks(140);
        assert_eq!(acks.len(), 2);
        assert!(matches!(acks[0], BrokerAckEvent::CancelAck { sim_id, .. } if sim_id == old_id));
        assert!(matches!(acks[1], BrokerAckEvent::PlaceAck { sim_id, .. } if sim_id == new_id));
    }
}
