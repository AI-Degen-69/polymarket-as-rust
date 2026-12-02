use core_types::MicroUsdc;
use serde::{Deserialize, Serialize};

/// State of an individual circuit breaker or overall risk gate.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum BreakerStatus {
    /// Normal operation; all checks green.
    ArmActive,
    /// Breaker tripped; quoting halted.
    Tripped {
        /// Reason for trip.
        reason: BreakerReason,
    },
}

/// Explicit reason why a circuit breaker was tripped.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum BreakerReason {
    /// Consecutive HTTP/WS API errors (e.g. >= 5 within 10s).
    ConsecutiveApiErrors,
    /// Polymarket CLOB WebSocket silent for > 3,000ms.
    PolymarketFeedStale,
    /// Polymarket CLOB WebSocket explicitly disconnected or resyncing.
    PolymarketFeedDisconnected,
    /// Binance BTC WebSocket silent for > 2,000ms.
    BinanceFeedStale,
    /// Binance BTC WebSocket explicitly disconnected or resyncing.
    BinanceFeedDisconnected,
    /// System clock drifted > 1,000ms from exchange server time.
    ClockDriftExceeded,
    /// Dynamic tick size changed; waiting for pricing pipeline sync.
    TickSizeChangeFreeze,
    /// Actor thread panic or supervisor emergency kill-switch.
    SupervisorKillSwitch,
}

/// Identified market-data feed tracked by organic liveness supervision.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum TrackedFeed {
    /// Polymarket CLOB market WebSocket.
    Polymarket,
    /// Binance BTC/USDT spot WebSocket.
    Binance,
}

/// Discrete organic feed-health state derived from event arrivals and health transitions.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum FeedLivenessState {
    /// Valid market data arrived within the healthy window (`dt <= delayed_ms`).
    Healthy,
    /// Silence exceeded delayed threshold (`delayed_ms < dt <= stale_ms`), not yet stale.
    Delayed,
    /// Silence exceeded stale threshold (`dt > stale_ms`) or explicit `StaleTimeout` arrived.
    Stale,
    /// Explicit disconnect or REST resync in progress without subsequent recovery.
    Disconnected,
    /// Recovered from a prior stale, resync, or disconnected state on newer valid data/`Ready`.
    Recovered,
}

/// Point-in-time liveness snapshot across Polymarket and Binance feeds.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct FeedHealthSnapshot {
    /// Polymarket feed liveness state at `now_ns`.
    pub poly: FeedLivenessState,
    /// Binance feed liveness state at `now_ns`.
    pub binance: FeedLivenessState,
    /// Latest accepted Polymarket market-data timestamp (`mono_ns` or replay ns).
    pub last_poly_msg_ns: u64,
    /// Latest accepted Binance market-data timestamp (`mono_ns` or replay ns).
    pub last_binance_msg_ns: u64,
}

/// Configuration thresholds for circuit breakers.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct BreakerConfig {
    /// Max consecutive errors allowed before tripping (default 5).
    pub max_consecutive_errors: u32,
    /// Time window for error tracking in milliseconds (default 10,000ms).
    pub error_window_ms: u64,
    /// Polymarket delayed-warning threshold in milliseconds (default 1,500ms).
    pub poly_delayed_ms: u64,
    /// Polymarket staleness timeout in milliseconds (default 3,000ms).
    pub poly_stale_ms: u64,
    /// Binance delayed-warning threshold in milliseconds (default 1,000ms).
    pub binance_delayed_ms: u64,
    /// Binance staleness timeout in milliseconds (default 2,000ms).
    pub binance_stale_ms: u64,
    /// Whether Binance feed liveness is enforced by the breaker suite (false for `sim-epoch`, which has no feeds).
    pub binance_required: bool,
    /// Maximum clock drift in milliseconds (default 1,000ms).
    pub max_clock_drift_ms: i64,
}

impl Default for BreakerConfig {
    fn default() -> Self {
        Self {
            max_consecutive_errors: 5,
            error_window_ms: 10_000,
            poly_delayed_ms: 1_500,
            poly_stale_ms: 3_000,
            binance_delayed_ms: 1_000,
            binance_stale_ms: 2_000,
            binance_required: true,
            max_clock_drift_ms: 1_000,
        }
    }
}

#[derive(Debug, Clone)]
struct FeedTrackState {
    last_msg_ns: u64,
    last_health_ts_ns: u64,
    disconnected_at_ns: Option<u64>,
    explicit_stale_at_ns: Option<u64>,
    recovered_at_ns: Option<u64>,
    resyncing: bool,
}

impl FeedTrackState {
    fn new(now_ns: u64) -> Self {
        Self {
            last_msg_ns: now_ns,
            last_health_ts_ns: now_ns,
            disconnected_at_ns: None,
            explicit_stale_at_ns: None,
            recovered_at_ns: None,
            resyncing: false,
        }
    }

    fn record_heartbeat(&mut self, now_ns: u64, stale_ms: u64) {
        if now_ns < self.last_msg_ns {
            return;
        }
        if let Some(disc_ns) = self.disconnected_at_ns {
            if now_ns <= disc_ns {
                return;
            }
            self.disconnected_at_ns = None;
            self.resyncing = false;
            self.explicit_stale_at_ns = None;
            self.recovered_at_ns = Some(now_ns);
            self.last_msg_ns = now_ns;
            return;
        }
        if self.resyncing {
            // A heartbeat stamped before the resync started cannot prove the feed recovered.
            if now_ns <= self.last_health_ts_ns {
                return;
            }
            self.resyncing = false;
            self.explicit_stale_at_ns = None;
            self.recovered_at_ns = Some(now_ns);
            self.last_msg_ns = now_ns;
            return;
        }
        if let Some(stale_ns) = self.explicit_stale_at_ns {
            if now_ns <= stale_ns {
                return;
            }
            self.explicit_stale_at_ns = None;
            self.recovered_at_ns = Some(now_ns);
            self.last_msg_ns = now_ns;
            return;
        }

        let stale_limit_ns = stale_ms.saturating_mul(1_000_000);
        if now_ns.saturating_sub(self.last_msg_ns) > stale_limit_ns {
            self.recovered_at_ns = Some(now_ns);
        } else {
            self.recovered_at_ns = None;
        }
        self.last_msg_ns = now_ns;
    }

    fn on_disconnected(&mut self, now_ns: u64) {
        if now_ns < self.last_health_ts_ns {
            return;
        }
        self.last_health_ts_ns = now_ns;
        self.disconnected_at_ns = Some(now_ns);
        self.recovered_at_ns = None;
    }

    fn on_resyncing(&mut self, now_ns: u64) {
        if now_ns < self.last_health_ts_ns {
            return;
        }
        self.last_health_ts_ns = now_ns;
        self.resyncing = true;
        self.recovered_at_ns = None;
    }

    fn on_stale_timeout(&mut self, now_ns: u64) {
        if now_ns < self.last_health_ts_ns {
            return;
        }
        self.last_health_ts_ns = now_ns;
        self.explicit_stale_at_ns = Some(now_ns);
        self.recovered_at_ns = None;
    }

    fn on_ready(&mut self, now_ns: u64, stale_ms: u64) {
        if now_ns < self.last_health_ts_ns {
            return;
        }
        self.last_health_ts_ns = now_ns;
        let timed_out =
            now_ns.saturating_sub(self.last_msg_ns) > stale_ms.saturating_mul(1_000_000);
        let was_faulted = self.disconnected_at_ns.is_some()
            || self.resyncing
            || self.explicit_stale_at_ns.is_some()
            || timed_out;
        self.disconnected_at_ns = None;
        self.resyncing = false;
        self.explicit_stale_at_ns = None;
        self.last_msg_ns = self.last_msg_ns.max(now_ns);
        if was_faulted {
            self.recovered_at_ns = Some(now_ns);
        } else {
            self.recovered_at_ns = None;
        }
    }

    fn liveness(&self, now_ns: u64, delayed_ms: u64, stale_ms: u64) -> FeedLivenessState {
        if self.disconnected_at_ns.is_some() || self.resyncing {
            return FeedLivenessState::Disconnected;
        }
        let age_ns = now_ns.saturating_sub(self.last_msg_ns);
        let stale_ns = stale_ms.saturating_mul(1_000_000);
        if self.explicit_stale_at_ns.is_some() || age_ns > stale_ns {
            return FeedLivenessState::Stale;
        }
        if self.recovered_at_ns.is_some() {
            return FeedLivenessState::Recovered;
        }
        let delayed_ns = delayed_ms.saturating_mul(1_000_000);
        if age_ns > delayed_ns {
            return FeedLivenessState::Delayed;
        }
        FeedLivenessState::Healthy
    }
}

/// Unified circuit breaker suite monitoring feeds, errors, clock drift, and tick changes.
#[derive(Debug, Clone)]
pub struct CircuitBreakers {
    config: BreakerConfig,
    consecutive_errors: u32,
    first_error_ts_ms: u64,
    poly: FeedTrackState,
    binance: FeedTrackState,
    active_tick_size: MicroUsdc,
    frozen_for_tick_change: bool,
    kill_switch_tripped: bool,
}

impl CircuitBreakers {
    /// Initializes circuit breakers with default or custom configuration.
    #[must_use]
    pub fn new(config: BreakerConfig, initial_tick_size: MicroUsdc, now_ns: u64) -> Self {
        Self {
            config,
            consecutive_errors: 0,
            first_error_ts_ms: 0,
            poly: FeedTrackState::new(now_ns),
            binance: FeedTrackState::new(now_ns),
            active_tick_size: initial_tick_size,
            frozen_for_tick_change: false,
            kill_switch_tripped: false,
        }
    }

    /// Creates a fresh-epoch `CircuitBreakers` preserving config and active disconnect faults.
    #[must_use]
    pub fn next_epoch(&self, new_tick_size: MicroUsdc, now_ns: u64) -> Self {
        let mut next = Self::new(self.config, new_tick_size, now_ns);
        if self.poly.disconnected_at_ns.is_some() || self.poly.resyncing {
            next.poly.disconnected_at_ns = self.poly.disconnected_at_ns.or(Some(now_ns));
            next.poly.resyncing = self.poly.resyncing;
            next.poly.last_msg_ns = self.poly.last_msg_ns;
        }
        if self.binance.disconnected_at_ns.is_some() || self.binance.resyncing {
            next.binance.disconnected_at_ns = self.binance.disconnected_at_ns.or(Some(now_ns));
            next.binance.resyncing = self.binance.resyncing;
            next.binance.last_msg_ns = self.binance.last_msg_ns;
        }
        next
    }

    /// Returns the active breaker threshold configuration.
    #[must_use]
    pub const fn config(&self) -> BreakerConfig {
        self.config
    }

    fn feed_mut(&mut self, feed: TrackedFeed) -> &mut FeedTrackState {
        match feed {
            TrackedFeed::Polymarket => &mut self.poly,
            TrackedFeed::Binance => &mut self.binance,
        }
    }

    /// Records receipt of a message from the Polymarket CLOB feed.
    pub fn record_poly_heartbeat(&mut self, now_ns: u64) {
        self.poly
            .record_heartbeat(now_ns, self.config.poly_stale_ms);
    }

    /// Records receipt of a message from the Binance spot feed.
    pub fn record_binance_heartbeat(&mut self, now_ns: u64) {
        self.binance
            .record_heartbeat(now_ns, self.config.binance_stale_ms);
    }

    /// Records an explicit WebSocket disconnection for `feed`.
    pub fn on_feed_disconnected(&mut self, feed: TrackedFeed, now_ns: u64) {
        self.feed_mut(feed).on_disconnected(now_ns);
    }

    /// Records an explicit REST resync transition for `feed`.
    pub fn on_feed_resyncing(&mut self, feed: TrackedFeed, now_ns: u64) {
        self.feed_mut(feed).on_resyncing(now_ns);
    }

    /// Records an explicit `StaleTimeout` event emitted by a feed actor.
    pub fn on_feed_stale_timeout(&mut self, feed: TrackedFeed, now_ns: u64) {
        self.feed_mut(feed).on_stale_timeout(now_ns);
    }

    /// Records a `Ready` recovery event for `feed`.
    pub fn on_feed_ready(&mut self, feed: TrackedFeed, now_ns: u64) {
        let stale_ms = match feed {
            TrackedFeed::Polymarket => self.config.poly_stale_ms,
            TrackedFeed::Binance => self.config.binance_stale_ms,
        };
        self.feed_mut(feed).on_ready(now_ns, stale_ms);
    }

    /// Computes organic liveness state for `feed` at `now_ns`.
    #[must_use]
    pub fn feed_liveness(&self, feed: TrackedFeed, now_ns: u64) -> FeedLivenessState {
        match feed {
            TrackedFeed::Polymarket => self.poly.liveness(
                now_ns,
                self.config.poly_delayed_ms,
                self.config.poly_stale_ms,
            ),
            TrackedFeed::Binance => self.binance.liveness(
                now_ns,
                self.config.binance_delayed_ms,
                self.config.binance_stale_ms,
            ),
        }
    }

    /// Returns a point-in-time feed-health snapshot across both tracked feeds.
    #[must_use]
    pub fn health_snapshot(&self, now_ns: u64) -> FeedHealthSnapshot {
        FeedHealthSnapshot {
            poly: self.feed_liveness(TrackedFeed::Polymarket, now_ns),
            binance: self.feed_liveness(TrackedFeed::Binance, now_ns),
            last_poly_msg_ns: self.poly.last_msg_ns,
            last_binance_msg_ns: self.binance.last_msg_ns,
        }
    }

    /// Records an execution API error (e.g. 400, 401, 503).
    pub fn record_api_error(&mut self, now_ms: u64) {
        if self.consecutive_errors == 0
            || now_ms.saturating_sub(self.first_error_ts_ms) > self.config.error_window_ms
        {
            self.first_error_ts_ms = now_ms;
            self.consecutive_errors = 1;
        } else {
            self.consecutive_errors = self.consecutive_errors.saturating_add(1);
        }
    }

    /// Records a successful API response, resetting the consecutive error counter.
    pub fn record_api_success(&mut self) {
        self.consecutive_errors = 0;
        self.first_error_ts_ms = 0;
    }

    /// Signals a market tick size change event.
    pub fn on_tick_size_change(&mut self, new_tick_size: MicroUsdc) {
        if new_tick_size != self.active_tick_size {
            self.active_tick_size = new_tick_size;
            self.frozen_for_tick_change = true;
        }
    }

    /// Acknowledges that pricing pipeline has recomputed with the new tick size.
    pub fn acknowledge_tick_size_sync(&mut self) {
        self.frozen_for_tick_change = false;
    }

    /// Manually trips emergency supervisor kill-switch.
    pub fn trip_kill_switch(&mut self) {
        self.kill_switch_tripped = true;
    }

    /// Evaluates all circuit breakers against current timestamps and clock offset.
    #[must_use]
    pub fn check_status(&self, now_ns: u64, clock_offset_ms: i64) -> BreakerStatus {
        if self.kill_switch_tripped {
            return BreakerStatus::Tripped {
                reason: BreakerReason::SupervisorKillSwitch,
            };
        }

        // 1. Check consecutive API errors breaker
        if self.consecutive_errors >= self.config.max_consecutive_errors {
            return BreakerStatus::Tripped {
                reason: BreakerReason::ConsecutiveApiErrors,
            };
        }

        // 2. Check Polymarket feed disconnect / staleness breaker
        match self.feed_liveness(TrackedFeed::Polymarket, now_ns) {
            FeedLivenessState::Disconnected => {
                return BreakerStatus::Tripped {
                    reason: BreakerReason::PolymarketFeedDisconnected,
                };
            }
            FeedLivenessState::Stale => {
                return BreakerStatus::Tripped {
                    reason: BreakerReason::PolymarketFeedStale,
                };
            }
            FeedLivenessState::Healthy
            | FeedLivenessState::Delayed
            | FeedLivenessState::Recovered => {}
        }

        // 3. Check Binance feed disconnect / staleness breaker (when Binance is configured/required)
        if self.config.binance_required {
            match self.feed_liveness(TrackedFeed::Binance, now_ns) {
                FeedLivenessState::Disconnected => {
                    return BreakerStatus::Tripped {
                        reason: BreakerReason::BinanceFeedDisconnected,
                    };
                }
                FeedLivenessState::Stale => {
                    return BreakerStatus::Tripped {
                        reason: BreakerReason::BinanceFeedStale,
                    };
                }
                FeedLivenessState::Healthy
                | FeedLivenessState::Delayed
                | FeedLivenessState::Recovered => {}
            }
        }

        // 4. Check Clock Drift breaker
        if clock_offset_ms.abs() > self.config.max_clock_drift_ms {
            return BreakerStatus::Tripped {
                reason: BreakerReason::ClockDriftExceeded,
            };
        }

        // 5. Check Tick Size Change freeze
        if self.frozen_for_tick_change {
            return BreakerStatus::Tripped {
                reason: BreakerReason::TickSizeChangeFreeze,
            };
        }

        BreakerStatus::ArmActive
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_feed_staleness_and_consecutive_errors() {
        let config = BreakerConfig {
            max_consecutive_errors: 5,
            error_window_ms: 10_000,
            poly_stale_ms: 3_000,
            binance_stale_ms: 2_000,
            max_clock_drift_ms: 1_000,
            ..Default::default()
        };
        let mut breakers = CircuitBreakers::new(config, MicroUsdc(10_000), 0);

        // Initially active at now_ns = 0
        assert_eq!(breakers.check_status(0, 0), BreakerStatus::ArmActive);

        // Advance 2.5s -> Binance feed is 2,500ms old (> 2,000ms stale threshold)
        assert_eq!(
            breakers.check_status(2_500_000_000, 0),
            BreakerStatus::Tripped {
                reason: BreakerReason::BinanceFeedStale,
            }
        );

        // Refresh Binance heartbeat -> active again (state Recovered until next healthy beat)
        breakers.record_binance_heartbeat(2_500_000_000);
        assert_eq!(
            breakers.feed_liveness(TrackedFeed::Binance, 2_500_000_000),
            FeedLivenessState::Recovered
        );
        assert_eq!(
            breakers.check_status(2_500_000_000, 0),
            BreakerStatus::ArmActive
        );

        // Next timely heartbeat clears Recovered -> Healthy
        breakers.record_binance_heartbeat(2_600_000_000);
        assert_eq!(
            breakers.feed_liveness(TrackedFeed::Binance, 2_600_000_000),
            FeedLivenessState::Healthy
        );

        // Test 5 consecutive errors within 10s
        for _ in 0..4 {
            breakers.record_api_error(1_000);
            assert_eq!(
                breakers.check_status(2_500_000_000, 0),
                BreakerStatus::ArmActive
            );
        }
        breakers.record_api_error(1_500); // 5th error
        assert_eq!(
            breakers.check_status(2_500_000_000, 0),
            BreakerStatus::Tripped {
                reason: BreakerReason::ConsecutiveApiErrors,
            }
        );

        // Success resets counter
        breakers.record_api_success();
        assert_eq!(
            breakers.check_status(2_500_000_000, 0),
            BreakerStatus::ArmActive
        );
    }

    #[test]
    fn test_feed_liveness_thresholds_boundaries_disconnect_recovery_and_ooo() {
        let config = BreakerConfig::default();
        let t0 = 10_000_000_000_u64;
        let mut b = CircuitBreakers::new(config, MicroUsdc(10_000), t0);

        // Exact boundaries for Polymarket (delayed = 1,500ms, stale = 3,000ms)
        b.record_binance_heartbeat(t0 + 4_000_000_000);
        assert_eq!(
            b.feed_liveness(TrackedFeed::Polymarket, t0 + 1_500_000_000),
            FeedLivenessState::Healthy
        );
        assert_eq!(
            b.feed_liveness(TrackedFeed::Polymarket, t0 + 1_500_000_001),
            FeedLivenessState::Delayed
        );
        assert_eq!(
            b.check_status(t0 + 1_500_000_001, 0),
            BreakerStatus::ArmActive
        );

        assert_eq!(
            b.feed_liveness(TrackedFeed::Polymarket, t0 + 3_000_000_000),
            FeedLivenessState::Delayed
        );
        assert_eq!(
            b.check_status(t0 + 3_000_000_000, 0),
            BreakerStatus::ArmActive
        );

        assert_eq!(
            b.feed_liveness(TrackedFeed::Polymarket, t0 + 3_000_000_001),
            FeedLivenessState::Stale
        );
        assert_eq!(
            b.check_status(t0 + 3_000_000_001, 0),
            BreakerStatus::Tripped {
                reason: BreakerReason::PolymarketFeedStale,
            }
        );

        // Recovery via Ready event -> Recovered, clears breaker
        b.on_feed_ready(TrackedFeed::Polymarket, t0 + 3_200_000_000);
        b.record_binance_heartbeat(t0 + 3_200_000_000);
        assert_eq!(
            b.feed_liveness(TrackedFeed::Polymarket, t0 + 3_200_000_000),
            FeedLivenessState::Recovered
        );
        assert_eq!(
            b.check_status(t0 + 3_200_000_000, 0),
            BreakerStatus::ArmActive
        );

        // Out-of-order older market-data timestamp must NOT overwrite latest valid msg ns
        b.record_poly_heartbeat(t0 + 3_500_000_000);
        b.record_poly_heartbeat(t0 + 100_000_000); // older OOO packet
        assert_eq!(
            b.health_snapshot(t0 + 3_500_000_000).last_poly_msg_ns,
            t0 + 3_500_000_000
        );

        // Explicit disconnect trips immediately even if last msg was 1ms ago
        b.on_feed_disconnected(TrackedFeed::Binance, t0 + 3_600_000_000);
        assert_eq!(
            b.feed_liveness(TrackedFeed::Binance, t0 + 3_600_000_000),
            FeedLivenessState::Disconnected
        );
        assert_eq!(
            b.check_status(t0 + 3_600_000_000, 0),
            BreakerStatus::Tripped {
                reason: BreakerReason::BinanceFeedDisconnected,
            }
        );

        // Pre-disconnect heartbeat (ts <= disconnect_ts) cannot falsely recover disconnect
        b.record_binance_heartbeat(t0 + 3_600_000_000);
        assert_eq!(
            b.feed_liveness(TrackedFeed::Binance, t0 + 3_600_000_000),
            FeedLivenessState::Disconnected
        );

        // Newer Ready recovers disconnect
        b.on_feed_ready(TrackedFeed::Binance, t0 + 3_700_000_000);
        assert_eq!(
            b.feed_liveness(TrackedFeed::Binance, t0 + 3_700_000_000),
            FeedLivenessState::Recovered
        );
        assert_eq!(
            b.check_status(t0 + 3_700_000_000, 0),
            BreakerStatus::ArmActive
        );
    }

    #[test]
    fn test_clock_drift_and_tick_change_freeze() {
        let config = BreakerConfig::default();
        let mut breakers = CircuitBreakers::new(config, MicroUsdc(10_000), 10_000_000_000);

        // Drift = 1,200ms (> 1,000ms threshold)
        assert_eq!(
            breakers.check_status(10_000_000_000, 1_200),
            BreakerStatus::Tripped {
                reason: BreakerReason::ClockDriftExceeded,
            }
        );

        // Normal drift = 50ms -> Active
        assert_eq!(
            breakers.check_status(10_000_000_000, 50),
            BreakerStatus::ArmActive
        );

        // Tick size change from 0.01 to 0.001
        breakers.on_tick_size_change(MicroUsdc(1_000));
        assert_eq!(
            breakers.check_status(10_000_000_000, 0),
            BreakerStatus::Tripped {
                reason: BreakerReason::TickSizeChangeFreeze,
            }
        );

        // Acknowledge sync -> Active again
        breakers.acknowledge_tick_size_sync();
        assert_eq!(
            breakers.check_status(10_000_000_000, 0),
            BreakerStatus::ArmActive
        );
    }

    #[test]
    fn test_heartbeat_before_resync_does_not_clear_resync_fault() {
        let t0 = 0;
        let mut b = CircuitBreakers::new(BreakerConfig::default(), MicroUsdc(10_000), t0);
        let last_msg = t0 + 1_000_000_000;
        b.record_poly_heartbeat(last_msg);
        let resync = last_msg + 1_000_000_000;
        b.on_feed_resyncing(TrackedFeed::Polymarket, resync);
        assert_eq!(
            b.feed_liveness(TrackedFeed::Polymarket, resync),
            FeedLivenessState::Disconnected
        );

        // A delayed heartbeat stamped between the last message and the resync start proves nothing.
        b.record_poly_heartbeat(last_msg + 500_000_000);
        assert_eq!(
            b.feed_liveness(TrackedFeed::Polymarket, resync),
            FeedLivenessState::Disconnected
        );
        assert_eq!(
            b.check_status(resync, 0),
            BreakerStatus::Tripped {
                reason: BreakerReason::PolymarketFeedDisconnected,
            }
        );

        // Only data newer than the resync start clears the fault.
        b.record_poly_heartbeat(resync + 1);
        assert_eq!(
            b.feed_liveness(TrackedFeed::Polymarket, resync + 1),
            FeedLivenessState::Recovered
        );
    }
}
