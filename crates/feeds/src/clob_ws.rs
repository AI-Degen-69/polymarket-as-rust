use std::borrow::Cow;
use std::collections::VecDeque;
use std::time::{Duration, Instant};

use core_types::{BookLevel, LatencyTracker, MicroUsdc, MonotonicClock, Outcome, SharesMicro};
use futures_util::stream::{SplitSink, SplitStream};
use futures_util::{SinkExt, StreamExt};
use serde::{Deserialize, Serialize};
use tokio::net::TcpStream;
use tokio::sync::{mpsc, oneshot};
use tokio_tungstenite::tungstenite::Message;
use tokio_tungstenite::{MaybeTlsStream, WebSocketStream, connect_async_with_config};

use crate::book_maintainer::BookMaintainer;
use crate::clob_handover::{
    ACTIVE_MAX_CONN_AGE, ACTIVE_PREWARM_AGE, ACTIVE_PREWARM_FRAMES, ACTIVE_ROTATE_BYTES,
    ACTIVE_ROTATE_FRAMES, BoundaryUnseqLog, BufferedStandbyFrame, DEGRADED_SNAPSHOT_AHEAD_SEQS,
    DEGRADED_SNAPSHOT_SUSTAIN, HANDOVER_COOLDOWN, MAX_OVERLAP_WAIT, MAX_STANDBY_BUFFER_FRAMES,
    QueueLagTracker, STANDBY_AHEAD_SEQS, STANDBY_BEHIND_SEQS, STANDBY_BEHIND_SUSTAIN,
    STANDBY_MAX_AGE, STANDBY_ROTATE_AGE, STANDBY_SPAWN_FRAMES, SeqCursor,
    current_snapshot_pair_start, extract_frame_meta,
};
use crate::discovery::GammaDiscoveryClient;
use crate::error::FeedError;
use crate::events::{FeedHealthEvent, FeedId, FeedStats, PolyMarketEvent};
use crate::parse::{
    de_opt_lenient_epoch, de_opt_lenient_u64, de_opt_string_or_u64, parse_decimal_micro_flexible,
    parse_order_side,
};
use crate::ws_common::{
    ConnectStep, HealthThrottle, check_stale_watchdog, close_ws_bounded, connect_ws_bounded,
    emit_disconnect, emit_health_transition, empty_stats, finalize_stats, now_pair,
    push_ring_event, record_parse_warning,
};

/// Default Polymarket CLOB market WebSocket endpoint.
pub const DEFAULT_CLOB_WS_URL: &str = "wss://ws-subscriptions-clob.polymarket.com/ws/market";

const SUSTAINED_CROSS_RESYNC_MS: u64 = 500;

type WsWriter = SplitSink<WebSocketStream<MaybeTlsStream<TcpStream>>, Message>;
type WsReader = SplitStream<WebSocketStream<MaybeTlsStream<TcpStream>>>;

/// Configuration for `ClobMarketWsActor`.
#[derive(Debug, Clone)]
pub struct ClobWsConfig {
    /// WebSocket URL (`wss://ws-subscriptions-clob.polymarket.com/ws/market` default).
    pub ws_url: String,
    /// Initial UP outcome asset ID.
    pub asset_id_up: String,
    /// Initial DOWN outcome asset ID.
    pub asset_id_dn: String,
    /// Bounded TCP/TLS/WebSocket connect timeout (`5s` default).
    pub connect_timeout: Duration,
    /// Client application-level `"PING"` cadence (`10s` default per Polymarket docs).
    pub ping_interval: Duration,
    /// Maximum wait for server `"PONG"` after sending `"PING"` (`15s` default).
    pub pong_timeout: Duration,
    /// Inactivity watchdog threshold triggering `StaleTimeout` + reconnect (`3,000ms` default).
    pub stale_timeout: Duration,
    /// Base delay before reconnect; doubles per consecutive failed session up to 30s
    /// (`500ms` default). Resets after a session reaches `Ready`.
    pub reconnect_backoff: Duration,
    /// Relative queue-lag threshold on the active CLOB WS stream that spawns a standby
    /// connection for seamless `(epoch, seq)` handover (`200ms` default; `0` disables).
    pub handover_lag_threshold: Duration,
    /// Minimum duration queue lag must remain at or above `handover_lag_threshold` before
    /// spawning a standby connection (`150ms` default).
    pub handover_lag_sustain: Duration,
}

impl ClobWsConfig {
    /// Builds default configuration for `asset_id_up` and `asset_id_dn`.
    #[must_use]
    pub fn new(asset_id_up: impl Into<String>, asset_id_dn: impl Into<String>) -> Self {
        Self {
            ws_url: DEFAULT_CLOB_WS_URL.to_string(),
            asset_id_up: asset_id_up.into(),
            asset_id_dn: asset_id_dn.into(),
            connect_timeout: Duration::from_secs(5),
            ping_interval: Duration::from_secs(10),
            pong_timeout: Duration::from_secs(15),
            stale_timeout: Duration::from_millis(3_000),
            reconnect_backoff: Duration::from_millis(500),
            handover_lag_threshold: Duration::from_millis(200),
            handover_lag_sustain: Duration::from_millis(150),
        }
    }
}

/// Control commands sent to `ClobMarketWsActor`.
#[derive(Debug)]
pub enum ClobWsCommand {
    /// Zero-reconnect epoch rollover (`unsubscribe` old pair, `subscribe` new pair).
    Rollover {
        /// Next epoch UP asset ID.
        new_asset_id_up: String,
        /// Next epoch DOWN asset ID.
        new_asset_id_dn: String,
        /// Optional acknowledgment channel notified with the new actor epoch after switching.
        ack: Option<oneshot::Sender<u64>>,
    },
    /// Force a real socket drop and reconnect (exercises backoff + REST resync + snapshot rebuild).
    ForceReconnect,
    /// Graceful shutdown request.
    Shutdown,
}

/// Polymarket CLOB WebSocket market stream actor maintaining sorted `Up`/`Down` L2 books.
#[derive(Debug)]
pub struct ClobMarketWsActor {
    config: ClobWsConfig,
    discovery: GammaDiscoveryClient,
    active_up: String,
    active_dn: String,
    epoch: u64,
    book_up: BookMaintainer,
    book_dn: BookMaintainer,
    up_synced: bool,
    dn_synced: bool,
    ready_emitted: bool,
    crossed_since: Option<Instant>,
    reconnect_attempts: u32,
    stats: FeedStats,
    tracker: LatencyTracker,
    clock: MonotonicClock,
    throttle: HealthThrottle,
    scratch: ClobParseScratch,
    seq_cursor: Option<SeqCursor>,
    post_cutover_filter: Option<SeqCursor>,
    boundary_unseq: BoundaryUnseqLog,
    lag_tracker: QueueLagTracker,
    last_active_rx_mono_ns: u64,
    last_active_exch_ts_ms: Option<u64>,
    latest_active_exch_ts_ms: Option<u64>,
}

#[derive(Debug, Default)]
struct ClobParseScratch {
    batch: ClobParseBatch,
    bids: Vec<BookLevel>,
    asks: Vec<BookLevel>,
}

impl ClobMarketWsActor {
    fn select_failover(
        &self,
        standby: &StandbySlot,
        next_standby: &StandbySlot,
    ) -> Option<FailoverChoice> {
        let primary = standby.live.as_ref();
        let next = next_standby.live.as_ref();
        let primary_aligned = self
            .seq_cursor
            .as_ref()
            .is_some_and(|act| primary.is_some_and(|sb| sb.is_overlapped_for(&act.epoch)));
        let next_aligned = self
            .seq_cursor
            .as_ref()
            .is_some_and(|act| next.is_some_and(|sb| sb.is_overlapped_for(&act.epoch)));
        let active_ts = self.latest_active_exch_ts_ms;
        let primary_snapshot = primary.and_then(|sb| sb.snapshot_replay_start(active_ts));
        let next_snapshot = next.and_then(|sb| sb.snapshot_replay_start(active_ts));
        choose_failover(
            primary_aligned,
            next_aligned,
            primary_snapshot,
            next_snapshot,
        )
    }

    /// Creates a new actor bound to `config` and `discovery` for REST resyncs.
    pub fn new(config: ClobWsConfig, discovery: GammaDiscoveryClient) -> Result<Self, FeedError> {
        let active_up = config.asset_id_up.clone();
        let active_dn = config.asset_id_dn.clone();
        Ok(Self {
            config,
            discovery,
            active_up,
            active_dn,
            epoch: 0,
            book_up: BookMaintainer::new(Outcome::Up),
            book_dn: BookMaintainer::new(Outcome::Down),
            up_synced: false,
            dn_synced: false,
            ready_emitted: false,
            crossed_since: None,
            reconnect_attempts: 0,
            stats: empty_stats(FeedId::PolymarketClob),
            tracker: LatencyTracker::new()?,
            clock: MonotonicClock::start(),
            throttle: HealthThrottle::default(),
            scratch: ClobParseScratch::default(),
            seq_cursor: None,
            post_cutover_filter: None,
            boundary_unseq: BoundaryUnseqLog::default(),
            lag_tracker: QueueLagTracker::default(),
            last_active_rx_mono_ns: 0,
            last_active_exch_ts_ms: None,
            latest_active_exch_ts_ms: None,
        })
    }

    /// Overrides the monotonic clock so all actors share one process-wide `t=0` origin.
    #[must_use]
    pub const fn with_clock(mut self, clock: MonotonicClock) -> Self {
        self.clock = clock;
        self
    }

    /// Runs WebSocket ingestion, heartbeat, stale watchdog, and REST-resync loop until `Shutdown`.
    pub async fn run(
        mut self,
        mut producer: rtrb::Producer<PolyMarketEvent>,
        health_tx: mpsc::Sender<FeedHealthEvent>,
        mut cmd_rx: mpsc::Receiver<ClobWsCommand>,
    ) -> Result<FeedStats, FeedError> {
        crate::install_tls_provider();
        loop {
            let outcome = self
                .run_one_session(&mut producer, &health_tx, &mut cmd_rx)
                .await?;
            match outcome {
                SessionExit::Shutdown => break,
                SessionExit::ImmediateReconnect => {
                    self.stats.reconnects = self.stats.reconnects.saturating_add(1);
                }
                SessionExit::Reconnect => {
                    self.stats.reconnects = self.stats.reconnects.saturating_add(1);
                    if self.wait_reconnect_cmd(&mut cmd_rx).await {
                        break;
                    }
                }
            }
        }
        Ok(finalize_stats(self.stats, &self.tracker))
    }

    async fn run_one_session(
        &mut self,
        producer: &mut rtrb::Producer<PolyMarketEvent>,
        health_tx: &mpsc::Sender<FeedHealthEvent>,
        cmd_rx: &mut mpsc::Receiver<ClobWsCommand>,
    ) -> Result<SessionExit, FeedError> {
        self.reset_sync_state();
        let ws_stream = match self.connect_session(health_tx, cmd_rx).await? {
            Ok(ws) => ws,
            Err(exit) => return Ok(exit),
        };
        let (mut writer, reader) = ws_stream.split();
        if let Err(reason) = send_subscribe(&mut writer, &self.active_up, &self.active_dn).await {
            self.emit_disconnect(health_tx, reason).await?;
            return Ok(SessionExit::Reconnect);
        }
        self.emit_transition(health_tx, true).await?;
        if self.stats.reconnects > 0
            && let Some(exit) = self
                .resync_rest_books(producer, health_tx, cmd_rx, false)
                .await?
        {
            return Ok(exit);
        }
        self.pump_session_frames(writer, reader, producer, health_tx, cmd_rx)
            .await
    }

    async fn connect_session(
        &mut self,
        health_tx: &mpsc::Sender<FeedHealthEvent>,
        cmd_rx: &mut mpsc::Receiver<ClobWsCommand>,
    ) -> Result<Result<WebSocketStream<MaybeTlsStream<TcpStream>>, SessionExit>, FeedError> {
        match connect_ws_bounded(&self.config.ws_url, self.config.connect_timeout, cmd_rx).await {
            ConnectStep::Connected(ws) => Ok(Ok(*ws)),
            ConnectStep::Failed(reason) => {
                self.emit_disconnect(health_tx, reason).await?;
                Ok(Err(SessionExit::Reconnect))
            }
            ConnectStep::Command(None | Some(ClobWsCommand::Shutdown)) => {
                Ok(Err(SessionExit::Shutdown))
            }
            ConnectStep::Command(Some(ClobWsCommand::ForceReconnect)) => {
                Ok(Err(SessionExit::ImmediateReconnect))
            }
            ConnectStep::Command(Some(ClobWsCommand::Rollover {
                new_asset_id_up,
                new_asset_id_dn,
                ack,
            })) => {
                let epoch = self.commit_rollover(new_asset_id_up, new_asset_id_dn);
                if let Some(tx) = ack {
                    let _ = tx.send(epoch);
                }
                Ok(Err(SessionExit::ImmediateReconnect))
            }
        }
    }

    fn reset_sync_state(&mut self) {
        self.up_synced = false;
        self.dn_synced = false;
        self.ready_emitted = false;
        self.crossed_since = None;
        self.seq_cursor = None;
        self.post_cutover_filter = None;
        self.boundary_unseq.clear();
        self.lag_tracker.reset();
        self.last_active_rx_mono_ns = 0;
        self.last_active_exch_ts_ms = None;
        self.latest_active_exch_ts_ms = None;
    }

    fn commit_rollover(&mut self, new_up: String, new_dn: String) -> u64 {
        self.active_up = new_up;
        self.active_dn = new_dn;
        self.epoch = self.epoch.saturating_add(1);
        self.book_up = BookMaintainer::new(Outcome::Up);
        self.book_dn = BookMaintainer::new(Outcome::Down);
        self.reset_sync_state();
        self.epoch
    }

    async fn emit_transition(
        &mut self,
        health_tx: &mpsc::Sender<FeedHealthEvent>,
        connected_only: bool,
    ) -> Result<(), FeedError> {
        let (ts_unix_ms, mono_ns) = now_pair(&self.clock)?;
        let ev = if connected_only {
            FeedHealthEvent::Connected {
                feed: FeedId::PolymarketClob,
                ts_unix_ms,
                mono_ns,
            }
        } else {
            FeedHealthEvent::Ready {
                feed: FeedId::PolymarketClob,
                ts_unix_ms,
                mono_ns,
            }
        };
        emit_health_transition(health_tx, &mut self.stats, ev).await;
        Ok(())
    }

    async fn maybe_emit_ready(
        &mut self,
        health_tx: &mpsc::Sender<FeedHealthEvent>,
    ) -> Result<(), FeedError> {
        if self.up_synced && self.dn_synced && !self.ready_emitted {
            self.ready_emitted = true;
            self.reconnect_attempts = 0;
            self.emit_transition(health_tx, false).await?;
        }
        Ok(())
    }

    /// Refreshes both books from REST. A failure path announces `ResyncingRest`;
    /// a planned rollover keeps the live socket Ready and only refreshes snapshots.
    async fn resync_rest_books(
        &mut self,
        producer: &mut rtrb::Producer<PolyMarketEvent>,
        health_tx: &mpsc::Sender<FeedHealthEvent>,
        cmd_rx: &mut mpsc::Receiver<ClobWsCommand>,
        planned_rollover: bool,
    ) -> Result<Option<SessionExit>, FeedError> {
        if !planned_rollover {
            let (ts_unix_ms, mono_ns) = now_pair(&self.clock)?;
            let resync_ev = FeedHealthEvent::ResyncingRest {
                feed: FeedId::PolymarketClob,
                ts_unix_ms,
                mono_ns,
            };
            emit_health_transition(health_tx, &mut self.stats, resync_ev).await;
        }
        self.up_synced = false;
        self.dn_synced = false;
        if !planned_rollover {
            self.ready_emitted = false;
        }
        let fetched = tokio::select! {
            biased;
            cmd = cmd_rx.recv() => return Ok(Some(self.handle_pending_cmd(cmd))),
            res = self.fetch_both_rest_books() => res,
        };
        self.apply_rest_resync_pair(fetched, producer, health_tx)
            .await
    }

    async fn fetch_both_rest_books(&self) -> (RestBookResult, RestBookResult) {
        tokio::join!(
            self.discovery.fetch_rest_book(&self.active_up),
            self.discovery.fetch_rest_book(&self.active_dn),
        )
    }

    async fn apply_rest_resync_pair(
        &mut self,
        fetched: (RestBookResult, RestBookResult),
        producer: &mut rtrb::Producer<PolyMarketEvent>,
        health_tx: &mpsc::Sender<FeedHealthEvent>,
    ) -> Result<Option<SessionExit>, FeedError> {
        for (outcome, res) in [(Outcome::Up, fetched.0), (Outcome::Down, fetched.1)] {
            if !self
                .push_rest_book_snapshot(outcome, res, producer, health_tx)
                .await?
            {
                return Ok(Some(SessionExit::Reconnect));
            }
        }
        self.crossed_since = None;
        self.post_cutover_filter = None;
        self.boundary_unseq.clear();
        self.lag_tracker.reset();
        self.last_active_exch_ts_ms = None;
        self.maybe_emit_ready(health_tx).await?;
        Ok(None)
    }

    async fn push_rest_book_snapshot(
        &mut self,
        outcome: Outcome,
        res: RestBookResult,
        producer: &mut rtrb::Producer<PolyMarketEvent>,
        health_tx: &mpsc::Sender<FeedHealthEvent>,
    ) -> Result<bool, FeedError> {
        let (bids, asks, exch_ts_ms) = match res {
            Ok(data) => data,
            Err(err) => {
                self.emit_disconnect(health_tx, format!("REST resync {outcome:?} failed: {err}"))
                    .await?;
                return Ok(false);
            }
        };
        let rx_ns = self.clock.now_ns()?;
        let latest = self
            .latest_active_exch_ts_ms
            .map_or(exch_ts_ms, |cur| cur.max(exch_ts_ms));
        self.latest_active_exch_ts_ms = Some(latest);
        let book_res = match outcome {
            Outcome::Up => self.book_up.apply_snapshot(&bids, &asks, rx_ns, exch_ts_ms),
            Outcome::Down => self.book_dn.apply_snapshot(&bids, &asks, rx_ns, exch_ts_ms),
        };
        let book = match book_res {
            Ok(b) => b,
            Err(err) => {
                self.emit_disconnect(health_tx, format!("REST resync {outcome:?} invalid: {err}"))
                    .await?;
                return Ok(false);
            }
        };
        self.push_resync_event_strict(outcome, book, rx_ns, exch_ts_ms, producer, health_tx)
            .await
    }

    async fn push_resync_event_strict(
        &mut self,
        outcome: Outcome,
        book: core_types::FixedBook<10>,
        rx_mono_ns: u64,
        exch_ts_ms: u64,
        producer: &mut rtrb::Producer<PolyMarketEvent>,
        health_tx: &mpsc::Sender<FeedHealthEvent>,
    ) -> Result<bool, FeedError> {
        let ev = PolyMarketEvent::BookSnapshot {
            outcome,
            book,
            rx_mono_ns,
            exch_ts_ms,
            epoch: self.epoch,
        };
        if producer.push(ev).is_err() {
            self.stats.ring_overflows = self.stats.ring_overflows.saturating_add(1);
            self.emit_disconnect(
                health_tx,
                format!("rtrb full during REST resync snapshot ({outcome:?}); retrying"),
            )
            .await?;
            return Ok(false);
        }
        self.stats.events_pushed = self.stats.events_pushed.saturating_add(1);
        self.mark_outcome_synced(outcome);
        Ok(true)
    }

    fn mark_outcome_synced(&mut self, outcome: Outcome) {
        match outcome {
            Outcome::Up => self.up_synced = true,
            Outcome::Down => self.dn_synced = true,
        }
    }

    async fn pump_session_frames(
        &mut self,
        mut writer: WsWriter,
        mut reader: WsReader,
        producer: &mut rtrb::Producer<PolyMarketEvent>,
        health_tx: &mpsc::Sender<FeedHealthEvent>,
        cmd_rx: &mut mpsc::Receiver<ClobWsCommand>,
    ) -> Result<SessionExit, FeedError> {
        let watchdog_step = (self.config.stale_timeout / 10)
            .clamp(Duration::from_millis(50), Duration::from_millis(250));
        let mut ping_tick = tokio::time::interval(self.config.ping_interval);
        ping_tick.tick().await;
        let mut watchdog_tick = tokio::time::interval(watchdog_step);
        watchdog_tick.tick().await;
        let mut io = ClobSessionIo {
            writer: &mut writer,
            producer,
            health_tx,
            cmd_rx,
            last_msg_at: Instant::now(),
            awaiting_pong: None,
            pending_disconnect_reason: None,
            active_bytes_on_conn: 0,
        };
        let mut standby = StandbySlot::default();
        let mut next_standby = StandbySlot::default();
        let session_started_at = Instant::now();
        let mut active_conn_started_at = session_started_at;
        let mut active_frames_on_conn: u64 = 0;
        loop {
            enum SelectStep {
                Main(Option<SessionExit>),
                StandbyConnected(Instant, Result<(WsWriter, WsReader), String>),
                StandbyFrame(Option<Result<Message, tokio_tungstenite::tungstenite::Error>>),
                NextStandbyConnected(Instant, Result<(WsWriter, WsReader), String>),
                NextStandbyFrame(Option<Result<Message, tokio_tungstenite::tungstenite::Error>>),
            }
            let before_frames = self.stats.frames_received;
            let step = tokio::select! {
                cmd = io.cmd_rx.recv() => {
                    standby.abort();
                    next_standby.abort();
                                        SelectStep::Main(self.on_command(cmd, &mut io, &mut standby).await?)
                }
                _ = ping_tick.tick() => SelectStep::Main(self.send_app_ping(&mut io).await?),
                _ = watchdog_tick.tick() => {
                    let has_failover_standby = self.select_failover(&standby, &next_standby).is_some();
                    SelectStep::Main(self.on_watchdog(&mut io, has_failover_standby).await?)
                }
                (started_at, res) = poll_standby_connect(&mut standby.conn), if standby.conn.is_some() => {
                    SelectStep::StandbyConnected(started_at, res)
                }
                sb_frame = poll_standby_frame(&mut standby.live), if standby.live.is_some() => {
                    SelectStep::StandbyFrame(sb_frame)
                }
                (started_at, res) = poll_standby_connect(&mut next_standby.conn), if next_standby.conn.is_some() => {
                    SelectStep::NextStandbyConnected(started_at, res)
                }
                sb_frame = poll_standby_frame(&mut next_standby.live), if next_standby.live.is_some() => {
                    SelectStep::NextStandbyFrame(sb_frame)
                }
                frame = reader.next() => SelectStep::Main(self.on_ws_frame(frame, &mut io).await?),
            };
            active_frames_on_conn = active_frames_on_conn
                .saturating_add(self.stats.frames_received.saturating_sub(before_frames));
            match step {
                SelectStep::Main(Some(SessionExit::Reconnect)) => {
                    if let Some(reason) = io.pending_disconnect_reason.take() {
                        let choice = self.select_failover(&standby, &next_standby);
                        if let Some(choice) = choice {
                            if matches!(
                                choice,
                                FailoverChoice::SeqNext | FailoverChoice::SnapshotNext(_)
                            ) {
                                standby.replace_from(&mut next_standby);
                            }
                            let cutover = match choice {
                                FailoverChoice::SeqPrimary | FailoverChoice::SeqNext => {
                                    self.cutover_and_promote_next(
                                        &mut standby,
                                        &mut next_standby,
                                        &mut reader,
                                        &mut io,
                                        &mut ping_tick,
                                        &mut active_frames_on_conn,
                                        &mut active_conn_started_at,
                                    )
                                    .await?
                                }
                                FailoverChoice::SnapshotPrimary(start_idx)
                                | FailoverChoice::SnapshotNext(start_idx) => {
                                    self.cutover_snapshot_resync(
                                        start_idx,
                                        &mut standby,
                                        &mut next_standby,
                                        &mut reader,
                                        &mut io,
                                        &mut ping_tick,
                                        &mut active_frames_on_conn,
                                        &mut active_conn_started_at,
                                    )
                                    .await?
                                }
                            };
                            if let Some(exit) = cutover {
                                return Ok(exit);
                            }
                            continue;
                        }
                        standby.abort();
                        next_standby.abort();
                        self.emit_disconnect(io.health_tx, reason).await?;
                    } else {
                        standby.abort();
                        next_standby.abort();
                    }
                    return Ok(SessionExit::Reconnect);
                }
                SelectStep::Main(Some(exit)) => {
                    standby.abort();
                    next_standby.abort();
                    return Ok(exit);
                }
                SelectStep::Main(None) => {
                    let now = Instant::now();
                    let active_lag_tripped =
                        self.last_active_exch_ts_ms
                            .take()
                            .is_some_and(|exch_ts_ms| {
                                self.lag_tracker.observe(
                                    self.last_active_rx_mono_ns,
                                    exch_ts_ms,
                                    now,
                                    self.config.handover_lag_threshold,
                                    self.config.handover_lag_sustain,
                                )
                            });
                    if let Some(act) = &self.seq_cursor {
                        if let Some(sb) = standby.live.as_mut() {
                            sb.update_overlap_and_evict(act);
                        }
                        if let Some(nsb) = next_standby.live.as_mut() {
                            nsb.update_overlap_and_evict(act);
                        }
                    }
                    match self
                        .maybe_execute_standby_takeover(
                            &mut standby,
                            &mut next_standby,
                            &mut reader,
                            &mut io,
                            &mut ping_tick,
                            &mut active_frames_on_conn,
                            &mut active_conn_started_at,
                            active_lag_tripped,
                            now,
                        )
                        .await?
                    {
                        TakeoverResult::Exit(exit) => return Ok(exit),
                        TakeoverResult::Promoted => continue,
                        TakeoverResult::None => {}
                    }
                    if let (Some(act), Some(sb)) = (&self.seq_cursor, standby.live.as_mut()) {
                        if sb.should_recycle(Some(act), now) {
                            standby.replace_from(&mut next_standby);
                        }
                    } else if let Some((started_at, _)) = &standby.conn
                        && started_at.elapsed() >= MAX_OVERLAP_WAIT
                    {
                        standby.replace_from(&mut next_standby);
                    }
                    if let (Some(act), Some(nsb)) = (&self.seq_cursor, next_standby.live.as_mut()) {
                        nsb.update_overlap_and_evict(act);
                        if nsb.should_recycle(Some(act), now) {
                            next_standby.abort();
                            next_standby.retry_after = None;
                        }
                    } else if let Some((started_at, _)) = &next_standby.conn
                        && started_at.elapsed() >= MAX_OVERLAP_WAIT
                    {
                        next_standby.abort();
                        next_standby.retry_after = None;
                    }
                    self.maybe_spawn_standbys(
                        &mut standby,
                        &mut next_standby,
                        active_frames_on_conn,
                        active_conn_started_at,
                        session_started_at,
                        now,
                    );
                }
                SelectStep::StandbyConnected(started_at, res) => {
                    let _ = standby.on_connected(started_at, res, Instant::now());
                }
                SelectStep::NextStandbyConnected(started_at, res) => {
                    let _ = next_standby.on_connected(started_at, res, Instant::now());
                }
                SelectStep::StandbyFrame(sb_frame) => {
                    let drop_standby = self.handle_standby_frame(sb_frame, &mut standby.live).await;
                    if drop_standby {
                        standby.replace_from(&mut next_standby);
                    } else {
                        if let (Some(act), Some(sb)) = (&self.seq_cursor, standby.live.as_mut()) {
                            sb.update_overlap_and_evict(act);
                        }
                        match self
                            .maybe_execute_standby_takeover(
                                &mut standby,
                                &mut next_standby,
                                &mut reader,
                                &mut io,
                                &mut ping_tick,
                                &mut active_frames_on_conn,
                                &mut active_conn_started_at,
                                false,
                                Instant::now(),
                            )
                            .await?
                        {
                            TakeoverResult::Exit(exit) => return Ok(exit),
                            TakeoverResult::Promoted | TakeoverResult::None => {}
                        }
                    }
                }
                SelectStep::NextStandbyFrame(sb_frame) => {
                    let drop_next = self
                        .handle_standby_frame(sb_frame, &mut next_standby.live)
                        .await;
                    if drop_next {
                        next_standby.abort();
                        next_standby.retry_after = None;
                    } else {
                        if let (Some(act), Some(nsb)) =
                            (&self.seq_cursor, next_standby.live.as_mut())
                        {
                            nsb.update_overlap_and_evict(act);
                        }
                        match self
                            .maybe_execute_standby_takeover(
                                &mut standby,
                                &mut next_standby,
                                &mut reader,
                                &mut io,
                                &mut ping_tick,
                                &mut active_frames_on_conn,
                                &mut active_conn_started_at,
                                false,
                                Instant::now(),
                            )
                            .await?
                        {
                            TakeoverResult::Exit(exit) => return Ok(exit),
                            TakeoverResult::Promoted | TakeoverResult::None => {}
                        }
                    }
                }
            }
        }
    }

    fn spawn_standby_task(&self, now: Instant) -> StandbyConnectTask {
        let ws_url = self.config.ws_url.clone();
        let timeout = self.config.connect_timeout;
        let up = self.active_up.clone();
        let dn = self.active_dn.clone();
        let handle = tokio::spawn(async move { connect_standby(&ws_url, timeout, &up, &dn).await });
        (now, handle)
    }

    fn maybe_spawn_standbys(
        &self,
        standby: &mut StandbySlot,
        next_standby: &mut StandbySlot,
        active_frames_on_conn: u64,
        active_conn_started_at: Instant,
        session_started_at: Instant,
        now: Instant,
    ) {
        if self.seq_cursor.is_none() || self.config.handover_lag_threshold.is_zero() {
            return;
        }
        if standby.conn.is_none()
            && standby.live.is_none()
            && standby.retry_after.is_none_or(|t| now >= t)
            && (active_frames_on_conn >= STANDBY_SPAWN_FRAMES
                || session_started_at.elapsed() >= HANDOVER_COOLDOWN)
        {
            standby.conn = Some(self.spawn_standby_task(now));
        }
        let primary_overlapped = self.seq_cursor.as_ref().is_some_and(|act| {
            standby
                .live
                .as_ref()
                .is_some_and(|sb| sb.is_overlapped_for(&act.epoch))
        });
        let wants_prewarm = active_frames_on_conn >= ACTIVE_PREWARM_FRAMES
            || active_conn_started_at.elapsed() >= ACTIVE_PREWARM_AGE;
        if primary_overlapped
            && wants_prewarm
            && next_standby.conn.is_none()
            && next_standby.live.is_none()
            && next_standby.retry_after.is_none_or(|t| now >= t)
        {
            next_standby.conn = Some(self.spawn_standby_task(now));
        }
    }

    async fn handle_standby_frame(
        &self,
        frame: Option<Result<Message, tokio_tungstenite::tungstenite::Error>>,
        standby_live: &mut Option<LiveStandby>,
    ) -> bool {
        let Some(sb) = standby_live.as_mut() else {
            return false;
        };
        let msg = match frame {
            None | Some(Err(_)) => return true,
            Some(Ok(m)) => m,
        };
        match msg {
            Message::Text(txt) => {
                sb.frames_received = sb.frames_received.saturating_add(1);
                sb.bytes_received = sb.bytes_received.saturating_add(txt.len() as u64);
                let meta = extract_frame_meta(&txt, &self.active_up, &self.active_dn);
                if let Some(s) = meta.span.as_ref() {
                    let epoch_changed = sb
                        .latest_seq
                        .as_ref()
                        .is_some_and(|cur| cur.epoch != s.epoch);
                    if epoch_changed {
                        sb.overlap_epoch = None;
                        sb.first_seq = s.is_price_change.then(|| SeqCursor {
                            epoch: s.epoch.clone(),
                            seq: s.min_seq,
                        });
                    } else if sb.first_seq.is_none() && s.is_price_change {
                        sb.first_seq = Some(SeqCursor {
                            epoch: s.epoch.clone(),
                            seq: s.min_seq,
                        });
                    }
                    if let Some(cur) = sb.latest_seq.as_mut() {
                        cur.observe(&s.epoch, s.max_seq);
                    } else {
                        sb.latest_seq = Some(SeqCursor {
                            epoch: s.epoch.clone(),
                            seq: s.max_seq,
                        });
                    }
                }
                let buffered_frame = if let Some(s) = meta.span {
                    BufferedStandbyFrame {
                        text: txt.to_string(),
                        epoch: Some(s.epoch),
                        max_seq: Some(s.max_seq),
                        unseq_floor: None,
                        has_up_book: meta.has_up_book,
                        has_dn_book: meta.has_dn_book,
                        up_book_ts_ms: meta.up_book_ts_ms,
                        dn_book_ts_ms: meta.dn_book_ts_ms,
                    }
                } else {
                    BufferedStandbyFrame {
                        text: txt.to_string(),
                        epoch: sb.latest_seq.as_ref().map(|c| c.epoch.clone()),
                        max_seq: None,
                        unseq_floor: sb.latest_seq.as_ref().map(|c| c.seq),
                        has_up_book: meta.has_up_book,
                        has_dn_book: meta.has_dn_book,
                        up_book_ts_ms: meta.up_book_ts_ms,
                        dn_book_ts_ms: meta.dn_book_ts_ms,
                    }
                };
                if let Some(act) = &self.seq_cursor {
                    if !sb.is_overlapped_for(&act.epoch)
                        && sb
                            .first_seq
                            .as_ref()
                            .is_some_and(|f| act.reaches_standby_start(f))
                    {
                        sb.overlap_epoch = Some(act.epoch.clone());
                    }
                    if buffered_frame.is_obsolete(act, sb.is_overlapped_for(&act.epoch)) {
                        return false;
                    }
                }
                if sb.buffered.len() >= MAX_STANDBY_BUFFER_FRAMES {
                    return true;
                }
                sb.buffered.push_back(buffered_frame);
                false
            }
            Message::Ping(data) => sb.writer.send(Message::Pong(data)).await.is_err(),
            Message::Close(_) => true,
            Message::Pong(_) | Message::Binary(_) | Message::Frame(_) => false,
        }
    }

    #[allow(clippy::too_many_arguments)]
    async fn maybe_execute_standby_takeover(
        &mut self,
        standby: &mut StandbySlot,
        next_standby: &mut StandbySlot,
        reader: &mut WsReader,
        io: &mut ClobSessionIo<'_>,
        ping_tick: &mut tokio::time::Interval,
        active_frames_on_conn: &mut u64,
        active_conn_started_at: &mut Instant,
        active_lag_tripped: bool,
        now: Instant,
    ) -> Result<TakeoverResult, FeedError> {
        let Some(act) = self.seq_cursor.as_ref() else {
            return Ok(TakeoverResult::None);
        };
        let Some(sb) = standby.live.as_mut() else {
            return Ok(TakeoverResult::None);
        };
        if sb.is_ready_to_takeover(
            act,
            *active_frames_on_conn,
            io.active_bytes_on_conn,
            *active_conn_started_at,
            active_lag_tripped,
            self.config.handover_lag_sustain,
            now,
        ) {
            return Ok(
                match self
                    .cutover_and_promote_next(
                        standby,
                        next_standby,
                        reader,
                        io,
                        ping_tick,
                        active_frames_on_conn,
                        active_conn_started_at,
                    )
                    .await?
                {
                    Some(exit) => TakeoverResult::Exit(exit),
                    None => TakeoverResult::Promoted,
                },
            );
        }
        if let Some(start_idx) =
            sb.is_degraded_snapshot_takeover_ready(act, self.latest_active_exch_ts_ms, now)
        {
            return Ok(
                match self
                    .cutover_snapshot_resync(
                        start_idx,
                        standby,
                        next_standby,
                        reader,
                        io,
                        ping_tick,
                        active_frames_on_conn,
                        active_conn_started_at,
                    )
                    .await?
                {
                    Some(exit) => TakeoverResult::Exit(exit),
                    None => TakeoverResult::Promoted,
                },
            );
        }
        Ok(TakeoverResult::None)
    }

    #[allow(clippy::too_many_arguments)]
    async fn cutover_and_promote_next(
        &mut self,
        standby: &mut StandbySlot,
        next_standby: &mut StandbySlot,
        reader: &mut WsReader,
        io: &mut ClobSessionIo<'_>,
        ping_tick: &mut tokio::time::Interval,
        active_frames_on_conn: &mut u64,
        active_conn_started_at: &mut Instant,
    ) -> Result<Option<SessionExit>, FeedError> {
        let Some(mut sb) = standby.live.take() else {
            return Ok(None);
        };
        let Some(active_cur) = self.seq_cursor.clone() else {
            return Ok(None);
        };
        sb.update_overlap_and_evict(&active_cur);
        let mut old_writer = std::mem::replace(io.writer, sb.writer);
        *reader = sb.reader;
        tokio::spawn(async move {
            close_ws_bounded(&mut old_writer).await;
        });
        io.awaiting_pong = None;
        ping_tick.reset();
        self.lag_tracker.reset();
        self.last_active_exch_ts_ms = None;
        io.last_msg_at = Instant::now();
        *active_frames_on_conn = sb.frames_received;
        io.active_bytes_on_conn = sb.bytes_received;
        *active_conn_started_at = sb.started_at;
        let res = self
            .replay_standby_buffer(sb.buffered, &active_cur, io)
            .await;
        match res {
            Ok(None) => {
                self.stats.seamless_handovers = self.stats.seamless_handovers.saturating_add(1);
                standby.replace_from(next_standby);
                if let (Some(act), Some(promoted_sb)) = (&self.seq_cursor, standby.live.as_mut()) {
                    promoted_sb.update_overlap_and_evict(act);
                }
                Ok(None)
            }
            Ok(Some(exit)) => {
                standby.abort();
                next_standby.abort();
                Ok(Some(exit))
            }
            Err(err) => {
                standby.abort();
                next_standby.abort();
                Err(err)
            }
        }
    }

    #[allow(clippy::too_many_arguments)]
    async fn cutover_snapshot_resync(
        &mut self,
        start_idx: usize,
        standby: &mut StandbySlot,
        next_standby: &mut StandbySlot,
        reader: &mut WsReader,
        io: &mut ClobSessionIo<'_>,
        ping_tick: &mut tokio::time::Interval,
        active_frames_on_conn: &mut u64,
        active_conn_started_at: &mut Instant,
    ) -> Result<Option<SessionExit>, FeedError> {
        let Some(sb) = standby.live.take() else {
            return Ok(None);
        };
        let mut old_writer = std::mem::replace(io.writer, sb.writer);
        *reader = sb.reader;
        tokio::spawn(async move {
            close_ws_bounded(&mut old_writer).await;
        });
        io.awaiting_pong = None;
        ping_tick.reset();
        io.last_msg_at = Instant::now();
        *active_frames_on_conn = sb.frames_received;
        io.active_bytes_on_conn = sb.bytes_received;
        *active_conn_started_at = sb.started_at;
        self.book_up = BookMaintainer::new(Outcome::Up);
        self.book_dn = BookMaintainer::new(Outcome::Down);
        let was_ready = self.ready_emitted;
        self.reset_sync_state();
        // Snapshot handover keeps the stream Ready and re-emits both book snapshots;
        // it is not a REST resync, so no ResyncingRest or duplicate Ready transition.
        self.ready_emitted = was_ready;
        let res = self
            .replay_standby_snapshot_buffer(sb.buffered, start_idx, io)
            .await;
        match res {
            Ok(None) => {
                standby.replace_from(next_standby);
                if let (Some(act), Some(promoted_sb)) = (&self.seq_cursor, standby.live.as_mut()) {
                    promoted_sb.update_overlap_and_evict(act);
                }
                Ok(None)
            }
            Ok(Some(exit)) => {
                standby.abort();
                next_standby.abort();
                Ok(Some(exit))
            }
            Err(err) => {
                standby.abort();
                next_standby.abort();
                Err(err)
            }
        }
    }

    async fn replay_standby_snapshot_buffer(
        &mut self,
        buffered: VecDeque<BufferedStandbyFrame>,
        start_idx: usize,
        io: &mut ClobSessionIo<'_>,
    ) -> Result<Option<SessionExit>, FeedError> {
        for frame in buffered.into_iter().skip(start_idx) {
            let rx_ns = self.clock.now_ns()?;
            let t0 = self.clock.now_ns()?;
            let parsed = parse_clob_ws_text_with_scratch(
                &frame.text,
                &self.active_up,
                &self.active_dn,
                &mut self.book_up,
                &mut self.book_dn,
                rx_ns,
                &mut self.scratch,
                None,
            );
            let dt_ns = self.clock.now_ns()?.saturating_sub(t0);
            self.tracker.record_ns(dt_ns)?;
            if let Err(err) = parsed {
                self.warn(err.to_string(), io.health_tx)?;
                continue;
            }
            let mut up_ready = self.up_synced;
            let mut dn_ready = self.dn_synced;
            self.scratch.batch.events.retain(|ev| match ev {
                PolyMarketEvent::BookSnapshot { outcome, .. } => {
                    match outcome {
                        Outcome::Up => up_ready = true,
                        Outcome::Down => dn_ready = true,
                    }
                    true
                }
                PolyMarketEvent::PriceChange { outcome, .. }
                | PolyMarketEvent::LastTrade { outcome, .. }
                | PolyMarketEvent::TickSizeChange { outcome, .. }
                | PolyMarketEvent::BestBidAsk { outcome, .. } => match outcome {
                    Outcome::Up => up_ready,
                    Outcome::Down => dn_ready,
                },
            });
            let needed = self.scratch.batch.events.len();
            // Wait for ring slots so replay never drops events (`RingOverflow`).
            while io.producer.slots() < needed {
                tokio::time::sleep(Duration::from_millis(1)).await;
            }
            match self
                .flush_scratch_batch(io.producer, io.health_tx, io.cmd_rx, true, rx_ns)
                .await?
            {
                FlushResult::Continue => {}
                FlushResult::Resynced => return Ok(None),
                FlushResult::Exit(exit) => return Ok(Some(exit)),
            }
        }
        if !self.up_synced || !self.dn_synced {
            return self
                .resync_rest_books(io.producer, io.health_tx, io.cmd_rx, false)
                .await;
        }
        Ok(None)
    }

    async fn replay_standby_buffer(
        &mut self,
        buffered: VecDeque<BufferedStandbyFrame>,
        active_cur: &SeqCursor,
        io: &mut ClobSessionIo<'_>,
    ) -> Result<Option<SessionExit>, FeedError> {
        let mut cutover_seq = active_cur.seq;
        let mut cutover_passed = true;
        for frame in buffered {
            let rx_ns = self.clock.now_ns()?;
            let mut filter = StandbyReplayFilter {
                cutover_epoch: &active_cur.epoch,
                cutover_seq: &mut cutover_seq,
                cutover_passed: &mut cutover_passed,
            };
            let t0 = self.clock.now_ns()?;
            let parsed = parse_clob_ws_text_with_scratch(
                &frame.text,
                &self.active_up,
                &self.active_dn,
                &mut self.book_up,
                &mut self.book_dn,
                rx_ns,
                &mut self.scratch,
                Some(&mut filter),
            );
            let dt_ns = self.clock.now_ns()?.saturating_sub(t0);
            self.tracker.record_ns(dt_ns)?;
            if let Err(err) = parsed {
                self.warn(err.to_string(), io.health_tx)?;
                continue;
            }
            if cutover_seq <= active_cur.seq {
                self.scratch
                    .batch
                    .events
                    .retain(|ev| !self.boundary_unseq.consume_if_seen(ev));
            } else {
                self.boundary_unseq.clear();
            }
            let needed = self.scratch.batch.events.len();
            // Wait for ring slots so replay never drops events (`RingOverflow`).
            while io.producer.slots() < needed {
                tokio::time::sleep(Duration::from_millis(1)).await;
            }
            match self
                .flush_scratch_batch(io.producer, io.health_tx, io.cmd_rx, false, rx_ns)
                .await?
            {
                FlushResult::Continue => {}
                FlushResult::Resynced => return Ok(None),
                FlushResult::Exit(exit) => return Ok(Some(exit)),
            }
        }
        if cutover_seq > active_cur.seq {
            self.post_cutover_filter = None;
            self.boundary_unseq.clear();
            if let Some(cur) = self.seq_cursor.as_mut() {
                cur.observe(&active_cur.epoch, cutover_seq);
            } else {
                self.seq_cursor = Some(SeqCursor {
                    epoch: active_cur.epoch.clone(),
                    seq: cutover_seq,
                });
            }
        } else {
            // Emergency promotion took an overlapped standby whose latest seq has not yet passed
            // `active_cur.seq`: keep filtering live frames on the promoted socket until it passes.
            self.post_cutover_filter = Some(active_cur.clone());
        }
        Ok(None)
    }

    async fn on_command(
        &mut self,
        cmd: Option<ClobWsCommand>,
        io: &mut ClobSessionIo<'_>,
        standby: &mut StandbySlot,
    ) -> Result<Option<SessionExit>, FeedError> {
        match cmd {
            None | Some(ClobWsCommand::Shutdown) => {
                close_ws_bounded(io.writer).await;
                Ok(Some(SessionExit::Shutdown))
            }
            Some(ClobWsCommand::ForceReconnect) => {
                close_ws_bounded(io.writer).await;
                Ok(Some(SessionExit::Reconnect))
            }
            Some(ClobWsCommand::Rollover {
                new_asset_id_up,
                new_asset_id_dn,
                ack,
            }) => {
                let was_ready = self.ready_emitted;
                let apply_res = self
                    .apply_rollover(io.writer, new_asset_id_up, new_asset_id_dn)
                    .await;
                if let Some(tx) = ack {
                    let _ = tx.send(self.epoch);
                }
                if let Err(reason) = apply_res {
                    self.emit_disconnect(io.health_tx, reason).await?;
                    return Ok(Some(SessionExit::Reconnect));
                }
                self.ready_emitted = was_ready;
                if !self.config.handover_lag_threshold.is_zero() {
                    standby.retry_after = None;
                    standby.conn = Some(self.spawn_standby_task(Instant::now()));
                }
                let res = self
                    .resync_rest_books(io.producer, io.health_tx, io.cmd_rx, true)
                    .await?;
                io.last_msg_at = Instant::now();
                Ok(res)
            }
        }
    }

    async fn send_app_ping(
        &mut self,
        io: &mut ClobSessionIo<'_>,
    ) -> Result<Option<SessionExit>, FeedError> {
        if let Err(err) = io.writer.send(Message::Text("PING".into())).await {
            io.pending_disconnect_reason = Some(format!("PING send failed: {err}"));
            return Ok(Some(SessionExit::Reconnect));
        }
        io.awaiting_pong.get_or_insert_with(Instant::now);
        Ok(None)
    }

    async fn on_watchdog(
        &mut self,
        io: &mut ClobSessionIo<'_>,
        has_aligned_standby: bool,
    ) -> Result<Option<SessionExit>, FeedError> {
        if let Some(sent_at) = io.awaiting_pong
            && sent_at.elapsed() >= self.config.pong_timeout
        {
            close_ws_bounded(io.writer).await;
            io.pending_disconnect_reason = Some(format!(
                "PONG timeout after {}ms",
                sent_at.elapsed().as_millis()
            ));
            return Ok(Some(SessionExit::Reconnect));
        }
        if self.check_sustained_cross(io.health_tx)? {
            let res = self
                .resync_rest_books(io.producer, io.health_tx, io.cmd_rx, false)
                .await?;
            io.last_msg_at = Instant::now();
            return Ok(res);
        }
        if has_aligned_standby && io.last_msg_at.elapsed() >= self.config.stale_timeout {
            close_ws_bounded(io.writer).await;
            io.pending_disconnect_reason = Some(format!(
                "stale feed silent for {}ms",
                io.last_msg_at.elapsed().as_millis()
            ));
            return Ok(Some(SessionExit::Reconnect));
        }
        let stale = check_stale_watchdog(
            FeedId::PolymarketClob,
            self.config.stale_timeout,
            &io.last_msg_at,
            &self.clock,
            &mut self.stats,
            io.health_tx,
            io.writer,
        )
        .await?;
        Ok(stale.then_some(SessionExit::Reconnect))
    }

    async fn on_ws_frame(
        &mut self,
        frame: Option<Result<Message, tokio_tungstenite::tungstenite::Error>>,
        io: &mut ClobSessionIo<'_>,
    ) -> Result<Option<SessionExit>, FeedError> {
        let msg = match frame {
            None => {
                io.pending_disconnect_reason = Some("stream EOF".to_string());
                return Ok(Some(SessionExit::Reconnect));
            }
            Some(Err(err)) => {
                io.pending_disconnect_reason = Some(format!("WS read error: {err}"));
                return Ok(Some(SessionExit::Reconnect));
            }
            Some(Ok(msg)) => msg,
        };
        io.last_msg_at = Instant::now();
        self.stats.frames_received = self.stats.frames_received.saturating_add(1);
        if let Message::Text(txt) = &msg {
            io.active_bytes_on_conn = io.active_bytes_on_conn.saturating_add(txt.len() as u64);
        }
        let res = self.dispatch_ws_message(msg, io).await?;
        io.last_msg_at = Instant::now();
        Ok(res)
    }

    async fn dispatch_ws_message(
        &mut self,
        msg: Message,
        io: &mut ClobSessionIo<'_>,
    ) -> Result<Option<SessionExit>, FeedError> {
        match msg {
            Message::Text(txt) => return self.handle_text_message(&txt, io).await,
            Message::Ping(data) => {
                self.stats.pings_replied = self.stats.pings_replied.saturating_add(1);
                if let Err(err) = io.writer.send(Message::Pong(data)).await {
                    io.pending_disconnect_reason = Some(format!("RFC6455 Pong failed: {err}"));
                    return Ok(Some(SessionExit::Reconnect));
                }
            }
            Message::Pong(_) => {
                io.awaiting_pong = None;
                self.stats.pongs_received = self.stats.pongs_received.saturating_add(1);
            }
            Message::Close(c) => {
                io.pending_disconnect_reason = Some(format!("server close: {c:?}"));
                return Ok(Some(SessionExit::Reconnect));
            }
            Message::Binary(bin) => {
                self.warn(
                    format!("unexpected binary WS frame ({} bytes)", bin.len()),
                    io.health_tx,
                )?;
            }
            Message::Frame(_) => {}
        }
        Ok(None)
    }

    async fn handle_text_message(
        &mut self,
        text: &str,
        io: &mut ClobSessionIo<'_>,
    ) -> Result<Option<SessionExit>, FeedError> {
        let trimmed = text.trim();
        if trimmed == "PONG" {
            io.awaiting_pong = None;
            self.stats.pongs_received = self.stats.pongs_received.saturating_add(1);
            return Ok(None);
        }
        if trimmed == "PING" {
            self.stats.pings_replied = self.stats.pings_replied.saturating_add(1);
            if let Err(err) = io.writer.send(Message::Text("PONG".into())).await {
                io.pending_disconnect_reason = Some(format!("app PONG send failed: {err}"));
                return Ok(Some(SessionExit::Reconnect));
            }
            return Ok(None);
        }
        self.parse_and_emit(trimmed, io.producer, io.health_tx, io.cmd_rx)
            .await
    }

    async fn parse_and_emit(
        &mut self,
        trimmed: &str,
        producer: &mut rtrb::Producer<PolyMarketEvent>,
        health_tx: &mpsc::Sender<FeedHealthEvent>,
        cmd_rx: &mut mpsc::Receiver<ClobWsCommand>,
    ) -> Result<Option<SessionExit>, FeedError> {
        let t0 = self.clock.now_ns()?;
        let filter_snapshot = self.post_cutover_filter.clone();
        let mut cutover_seq = filter_snapshot.as_ref().map_or(0, |c| c.seq);
        let mut cutover_passed = true;
        let parsed = {
            let mut filter = filter_snapshot.as_ref().map(|c| StandbyReplayFilter {
                cutover_epoch: &c.epoch,
                cutover_seq: &mut cutover_seq,
                cutover_passed: &mut cutover_passed,
            });
            parse_clob_ws_text_with_scratch(
                trimmed,
                &self.active_up,
                &self.active_dn,
                &mut self.book_up,
                &mut self.book_dn,
                t0,
                &mut self.scratch,
                filter.as_mut(),
            )
        };
        let dt_ns = self.clock.now_ns()?.saturating_sub(t0);
        self.tracker.record_ns(dt_ns)?;
        if let Err(err) = parsed {
            self.warn(err.to_string(), health_tx)?;
            return Ok(None);
        }
        if let Some(c) = &filter_snapshot {
            if cutover_seq <= c.seq {
                self.scratch
                    .batch
                    .events
                    .retain(|ev| !self.boundary_unseq.consume_if_seen(ev));
            } else {
                self.post_cutover_filter = None;
                self.boundary_unseq.clear();
            }
        }
        match self
            .flush_scratch_batch(producer, health_tx, cmd_rx, true, t0)
            .await?
        {
            FlushResult::Exit(exit) => Ok(Some(exit)),
            FlushResult::Continue | FlushResult::Resynced => Ok(None),
        }
    }

    async fn flush_scratch_batch(
        &mut self,
        producer: &mut rtrb::Producer<PolyMarketEvent>,
        health_tx: &mpsc::Sender<FeedHealthEvent>,
        cmd_rx: &mut mpsc::Receiver<ClobWsCommand>,
        track_active_lag: bool,
        rx_mono_ns: u64,
    ) -> Result<FlushResult, FeedError> {
        let mut scratch = std::mem::take(&mut self.scratch);
        for ev in &mut scratch.batch.events {
            ev.set_epoch(self.epoch);
        }
        self.emit_scratch_events(&scratch.batch.events, producer, health_tx)?;
        for warn in scratch.batch.warnings.drain(..) {
            self.warn(warn, health_tx)?;
        }
        if scratch.batch.market_resolved {
            let (ts_unix_ms, mono_ns) = now_pair(&self.clock)?;
            let resolved_ev = FeedHealthEvent::MarketResolved {
                feed: FeedId::PolymarketClob,
                ts_unix_ms,
                mono_ns,
            };
            emit_health_transition(health_tx, &mut self.stats, resolved_ev).await;
        }
        let mut seq_advanced = false;
        if let Some(seq) = scratch.batch.latest_seq.take() {
            if let Some(cur) = self.seq_cursor.as_mut() {
                let prev_ep = cur.epoch.clone();
                let prev_seq = cur.seq;
                cur.observe(&seq.epoch, seq.seq);
                seq_advanced = cur.epoch != prev_ep || cur.seq > prev_seq;
            } else {
                self.seq_cursor = Some(seq);
                seq_advanced = true;
            }
        }
        if let Some(exch_ts_ms) = scratch.batch.latest_exch_ts_ms {
            let latest = self
                .latest_active_exch_ts_ms
                .map_or(exch_ts_ms, |cur| cur.max(exch_ts_ms));
            self.latest_active_exch_ts_ms = Some(latest);
        }
        if track_active_lag {
            if seq_advanced {
                self.boundary_unseq.clear();
            }
            for ev in &scratch.batch.events {
                self.boundary_unseq.record(ev);
            }
            if let Some(exch_ts_ms) = scratch.batch.latest_exch_ts_ms.take() {
                self.last_active_rx_mono_ns = rx_mono_ns;
                self.last_active_exch_ts_ms = Some(exch_ts_ms);
            }
        }
        let needs_resync = scratch.batch.needs_resync || self.check_sustained_cross(health_tx)?;
        scratch.batch.clear();
        self.scratch = scratch;
        self.maybe_emit_ready(health_tx).await?;
        if needs_resync {
            return match self
                .resync_rest_books(producer, health_tx, cmd_rx, false)
                .await?
            {
                Some(exit) => Ok(FlushResult::Exit(exit)),
                None => Ok(FlushResult::Resynced),
            };
        }
        Ok(FlushResult::Continue)
    }

    fn emit_scratch_events(
        &mut self,
        events: &[PolyMarketEvent],
        producer: &mut rtrb::Producer<PolyMarketEvent>,
        health_tx: &mpsc::Sender<FeedHealthEvent>,
    ) -> Result<(), FeedError> {
        for &ev in events {
            let before = self.stats.events_pushed;
            push_ring_event(
                producer,
                ev,
                FeedId::PolymarketClob,
                &mut self.stats,
                &mut self.throttle,
                health_tx,
                &self.clock,
            )?;
            if self.stats.events_pushed > before
                && let PolyMarketEvent::BookSnapshot { outcome, .. } = ev
            {
                self.mark_outcome_synced(outcome);
            }
        }
        Ok(())
    }

    fn check_sustained_cross(
        &mut self,
        health_tx: &mpsc::Sender<FeedHealthEvent>,
    ) -> Result<bool, FeedError> {
        if self.book_up.is_crossed() || self.book_dn.is_crossed() {
            let started = *self.crossed_since.get_or_insert_with(Instant::now);
            if started.elapsed() >= Duration::from_millis(SUSTAINED_CROSS_RESYNC_MS) {
                self.warn(
                    format!(
                        "CLOB book remained crossed >= {}ms; triggering REST resync",
                        started.elapsed().as_millis()
                    ),
                    health_tx,
                )?;
                return Ok(true);
            }
        } else {
            self.crossed_since = None;
        }
        Ok(false)
    }

    fn warn(
        &mut self,
        reason: String,
        health_tx: &mpsc::Sender<FeedHealthEvent>,
    ) -> Result<(), FeedError> {
        record_parse_warning(
            FeedId::PolymarketClob,
            reason,
            &mut self.stats,
            &mut self.throttle,
            health_tx,
            &self.clock,
        )
    }

    async fn apply_rollover(
        &mut self,
        writer: &mut WsWriter,
        new_up: String,
        new_dn: String,
    ) -> Result<(), String> {
        let old_up = std::mem::replace(&mut self.active_up, new_up);
        let old_dn = std::mem::replace(&mut self.active_dn, new_dn);
        self.epoch = self.epoch.saturating_add(1);
        self.book_up = BookMaintainer::new(Outcome::Up);
        self.book_dn = BookMaintainer::new(Outcome::Down);
        self.reset_sync_state();

        let unsub = serde_json::json!({
            "assets_ids": [&old_up, &old_dn],
            "operation": "unsubscribe",
        });
        writer
            .send(Message::Text(unsub.to_string().into()))
            .await
            .map_err(|e| format!("rollover unsubscribe failed: {e}"))?;

        let sub = serde_json::json!({
            "assets_ids": [&self.active_up, &self.active_dn],
            "operation": "subscribe",
        });
        writer
            .send(Message::Text(sub.to_string().into()))
            .await
            .map_err(|e| format!("rollover subscribe failed: {e}"))?;
        Ok(())
    }

    /// Exponential backoff from the configured base, capped at 30s. Resets once a
    /// session reaches `Ready` so a long-lived feed does not inherit old failures.
    fn next_reconnect_delay(&mut self) -> Duration {
        let shift = self.reconnect_attempts.min(6);
        self.reconnect_attempts = self.reconnect_attempts.saturating_add(1);
        self.config
            .reconnect_backoff
            .saturating_mul(1_u32 << shift)
            .min(Duration::from_secs(30))
    }

    async fn wait_reconnect_cmd(&mut self, cmd_rx: &mut mpsc::Receiver<ClobWsCommand>) -> bool {
        let delay = self.next_reconnect_delay();
        tokio::select! {
            biased;
            cmd = cmd_rx.recv() => self.handle_pending_cmd(cmd) == SessionExit::Shutdown,
            _ = tokio::time::sleep(delay) => false,
        }
    }

    fn handle_pending_cmd(&mut self, cmd: Option<ClobWsCommand>) -> SessionExit {
        match cmd {
            None | Some(ClobWsCommand::Shutdown) => SessionExit::Shutdown,
            Some(ClobWsCommand::ForceReconnect) => SessionExit::Reconnect,
            Some(ClobWsCommand::Rollover {
                new_asset_id_up,
                new_asset_id_dn,
                ack,
            }) => {
                let epoch = self.commit_rollover(new_asset_id_up, new_asset_id_dn);
                if let Some(tx) = ack {
                    let _ = tx.send(epoch);
                }
                SessionExit::ImmediateReconnect
            }
        }
    }

    async fn emit_disconnect(
        &mut self,
        health_tx: &mpsc::Sender<FeedHealthEvent>,
        reason: String,
    ) -> Result<(), FeedError> {
        emit_disconnect(
            FeedId::PolymarketClob,
            &self.clock,
            &mut self.stats,
            health_tx,
            reason,
        )
        .await
    }
}

type RestBookResult = Result<(Vec<BookLevel>, Vec<BookLevel>, u64), FeedError>;

/// Output of parsing one CLOB WebSocket JSON text frame or snapshot batch.
#[derive(Debug, Default)]
pub struct ClobParseBatch {
    /// Successfully decoded `Copy` market events ready for `rtrb`.
    pub events: Vec<PolyMarketEvent>,
    /// Non-fatal per-item warnings (unknown `asset_id`, invalid level, missing timestamp).
    pub warnings: Vec<String>,
    /// `true` if a full `book` frame was invalid/crossed and requires REST resync.
    pub needs_resync: bool,
    /// `true` if the WS feed delivered a `market_resolved` frame.
    pub market_resolved: bool,
    pub(crate) latest_seq: Option<SeqCursor>,
    pub(crate) latest_exch_ts_ms: Option<u64>,
}

impl ClobParseBatch {
    fn clear(&mut self) {
        self.events.clear();
        self.warnings.clear();
        self.needs_resync = false;
        self.market_resolved = false;
        self.latest_seq = None;
        self.latest_exch_ts_ms = None;
    }

    fn record_seq(&mut self, epoch: Option<&str>, seq: Option<u64>) {
        if let (Some(ep), Some(s)) = (epoch, seq) {
            let trimmed = ep.trim();
            if !trimmed.is_empty() {
                if let Some(cur) = self.latest_seq.as_mut() {
                    cur.observe(trimmed, s);
                } else {
                    self.latest_seq = Some(SeqCursor {
                        epoch: trimmed.to_string(),
                        seq: s,
                    });
                }
            }
        }
    }

    fn record_exch_ts(&mut self, ts_ms: u64) {
        if ts_ms > 0 {
            self.latest_exch_ts_ms = Some(self.latest_exch_ts_ms.map_or(ts_ms, |m| m.max(ts_ms)));
        }
    }
}

struct StandbyReplayFilter<'a> {
    cutover_epoch: &'a str,
    cutover_seq: &'a mut u64,
    cutover_passed: &'a mut bool,
}

/// Pure testable parser for Polymarket CLOB WebSocket JSON frames (`book`, `price_change`, `last_trade_price`, `tick_size_change`, `best_bid_ask`).
pub fn parse_clob_ws_text(
    text: &str,
    asset_id_up: &str,
    asset_id_dn: &str,
    book_up: &mut BookMaintainer,
    book_dn: &mut BookMaintainer,
    rx_mono_ns: u64,
) -> Result<ClobParseBatch, FeedError> {
    let mut scratch = ClobParseScratch::default();
    parse_clob_ws_text_with_scratch(
        text,
        asset_id_up,
        asset_id_dn,
        book_up,
        book_dn,
        rx_mono_ns,
        &mut scratch,
        None,
    )?;
    Ok(scratch.batch)
}

#[allow(clippy::too_many_arguments)]
fn parse_clob_ws_text_with_scratch(
    text: &str,
    up_id: &str,
    dn_id: &str,
    book_up: &mut BookMaintainer,
    book_dn: &mut BookMaintainer,
    rx_mono_ns: u64,
    scratch: &mut ClobParseScratch,
    mut filter: Option<&mut StandbyReplayFilter<'_>>,
) -> Result<(), FeedError> {
    scratch.batch.clear();
    let trimmed = text.trim();
    if trimmed.is_empty() || trimmed == "PONG" || trimmed == "PING" {
        return Ok(());
    }
    if trimmed.starts_with('[') {
        let frames: Vec<ClobWsFrame<'_>> = decode_json_value(trimmed, "clob_ws_array")?;
        for frame in frames {
            process_clob_frame(
                frame,
                up_id,
                dn_id,
                book_up,
                book_dn,
                rx_mono_ns,
                scratch,
                filter.as_deref_mut(),
            );
        }
        return Ok(());
    }
    if trimmed.starts_with('{') {
        let frame: ClobWsFrame<'_> = decode_json_value(trimmed, "clob_ws_object")?;
        process_clob_frame(
            frame, up_id, dn_id, book_up, book_dn, rx_mono_ns, scratch, filter,
        );
        return Ok(());
    }
    Err(FeedError::WebSocket {
        feed: "polymarket_clob",
        detail: format!("unexpected non-JSON WS frame: {trimmed}"),
    })
}

fn decode_json_value<'a, T: Deserialize<'a>>(
    trimmed: &'a str,
    context: &'static str,
) -> Result<T, FeedError> {
    serde_json::from_str(trimmed).map_err(|source| FeedError::Json { context, source })
}

#[allow(clippy::too_many_arguments)]
fn process_clob_frame(
    frame: ClobWsFrame<'_>,
    up_id: &str,
    dn_id: &str,
    book_up: &mut BookMaintainer,
    book_dn: &mut BookMaintainer,
    rx_mono_ns: u64,
    scratch: &mut ClobParseScratch,
    filter: Option<&mut StandbyReplayFilter<'_>>,
) {
    match frame {
        ClobWsFrame::Book(f) => {
            decode_book_frame(
                f, up_id, dn_id, book_up, book_dn, rx_mono_ns, scratch, filter,
            );
        }
        ClobWsFrame::PriceChange(f) => {
            decode_price_change_frame(
                f,
                up_id,
                dn_id,
                book_up,
                book_dn,
                rx_mono_ns,
                &mut scratch.batch,
                filter,
            );
        }
        ClobWsFrame::LastTradePrice(f) => {
            if filter.is_some_and(|flt| !*flt.cutover_passed) {
                return;
            }
            decode_last_trade_frame(f, up_id, dn_id, rx_mono_ns, &mut scratch.batch);
        }
        ClobWsFrame::TickSizeChange(f) => {
            if filter.is_some_and(|flt| !*flt.cutover_passed) {
                return;
            }
            decode_tick_size_frame(f, up_id, dn_id, rx_mono_ns, &mut scratch.batch);
        }
        ClobWsFrame::BestBidAsk(f) => {
            if filter.is_some_and(|flt| !*flt.cutover_passed) {
                return;
            }
            decode_bba_frame(f, up_id, dn_id, rx_mono_ns, &mut scratch.batch);
        }
        ClobWsFrame::MarketResolved => {
            if filter.is_some_and(|flt| !*flt.cutover_passed) {
                return;
            }
            scratch.batch.market_resolved = true;
        }
        ClobWsFrame::NewMarket => {}
        ClobWsFrame::Unknown => scratch
            .batch
            .warnings
            .push("unrecognized CLOB WS event_type".to_string()),
    }
}

fn map_outcome(asset_id: &str, up_id: &str, dn_id: &str) -> Result<Outcome, String> {
    let trimmed = asset_id.trim();
    if trimmed == up_id {
        Ok(Outcome::Up)
    } else if trimmed == dn_id {
        Ok(Outcome::Down)
    } else {
        Err(format!("unknown asset_id `{trimmed}`"))
    }
}

fn extract_timestamp_warn(ts: Option<u64>, label: &'static str, out: &mut ClobParseBatch) -> u64 {
    match ts {
        Some(v) => v,
        None => {
            out.warnings
                .push(format!("CLOB `{label}` frame omitted exchange timestamp"));
            0
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn decode_book_frame(
    f: WsBookFrame<'_>,
    up_id: &str,
    dn_id: &str,
    book_up: &mut BookMaintainer,
    book_dn: &mut BookMaintainer,
    rx_mono_ns: u64,
    scratch: &mut ClobParseScratch,
    filter: Option<&mut StandbyReplayFilter<'_>>,
) {
    let outcome = match map_outcome(&f.asset_id, up_id, dn_id) {
        Ok(o) => o,
        Err(w) => {
            scratch.batch.warnings.push(w);
            return;
        }
    };
    let book_ep = f.epoch.as_deref().map(str::trim);
    let book_seq = f.seq;
    if let Some(flt) = filter {
        let Some(s) = book_seq else {
            return;
        };
        if book_ep == Some(flt.cutover_epoch) && s <= *flt.cutover_seq {
            return;
        }
        if book_ep == Some(flt.cutover_epoch) && s > *flt.cutover_seq {
            *flt.cutover_seq = s;
            *flt.cutover_passed = true;
        }
    }
    scratch.batch.record_seq(book_ep, book_seq);
    let Some(ts_ms) = f.timestamp else {
        scratch
            .batch
            .warnings
            .push("CLOB `book` frame missing timestamp".to_string());
        scratch.batch.needs_resync = true;
        return;
    };
    scratch.batch.record_exch_ts(ts_ms);
    if let Err(err) = parse_ws_levels_into(&f.bids, &f.asks, &mut scratch.bids, &mut scratch.asks) {
        scratch.batch.warnings.push(err.to_string());
        scratch.batch.needs_resync = true;
        return;
    }
    let maintainer = match outcome {
        Outcome::Up => book_up,
        Outcome::Down => book_dn,
    };
    match maintainer.apply_snapshot(&scratch.bids, &scratch.asks, rx_mono_ns, ts_ms) {
        Ok(book) => scratch.batch.events.push(PolyMarketEvent::BookSnapshot {
            outcome,
            book,
            rx_mono_ns,
            exch_ts_ms: ts_ms,
            epoch: 0,
        }),
        Err(err) => {
            scratch.batch.warnings.push(err.to_string());
            scratch.batch.needs_resync = true;
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn decode_price_change_frame(
    f: WsPriceChangeFrame<'_>,
    up_id: &str,
    dn_id: &str,
    book_up: &mut BookMaintainer,
    book_dn: &mut BookMaintainer,
    rx_mono_ns: u64,
    out: &mut ClobParseBatch,
    filter: Option<&mut StandbyReplayFilter<'_>>,
) {
    let ts_ms = extract_timestamp_warn(f.timestamp, "price_change", out);
    let pre_frame_seq = filter.as_ref().map(|flt| *flt.cutover_seq);
    let cutover_epoch = filter.as_ref().map(|flt| flt.cutover_epoch);
    let mut frame_max_seq: Option<u64> = None;
    let mut any_matching_asset = false;
    for item in f.price_changes {
        let trimmed_asset = item.asset_id.trim();
        if trimmed_asset != up_id && trimmed_asset != dn_id {
            out.warnings
                .push(format!("unknown asset_id `{trimmed_asset}`"));
            continue;
        }
        any_matching_asset = true;
        let item_ep = item.epoch.as_deref().map(str::trim);
        let item_seq = item.seq;
        if let (Some(ep), Some(s)) = (item_ep, item_seq)
            && !ep.is_empty()
        {
            out.record_seq(Some(ep), Some(s));
            if cutover_epoch == Some(ep) {
                frame_max_seq = Some(frame_max_seq.map_or(s, |m| m.max(s)));
            }
        }
        if let (Some(ce), Some(pre_s)) = (cutover_epoch, pre_frame_seq)
            && item_ep == Some(ce)
            && item_seq.is_some_and(|s| s <= pre_s)
        {
            continue;
        }
        decode_price_change_item(
            item,
            (up_id, dn_id),
            (book_up, book_dn),
            (rx_mono_ns, ts_ms),
            out,
        );
    }
    if any_matching_asset {
        out.record_exch_ts(ts_ms);
    }
    if let (Some(flt), Some(max_s)) = (filter, frame_max_seq)
        && max_s > *flt.cutover_seq
    {
        *flt.cutover_seq = max_s;
        *flt.cutover_passed = true;
    }
}

fn decode_price_change_item(
    item: WsPriceChangeItemDto<'_>,
    (up_id, dn_id): (&str, &str),
    (book_up, book_dn): (&mut BookMaintainer, &mut BookMaintainer),
    (rx_mono_ns, ts_ms): (u64, u64),
    out: &mut ClobParseBatch,
) {
    let Ok(outcome) = map_outcome(&item.asset_id, up_id, dn_id).map_err(|w| out.warnings.push(w))
    else {
        return;
    };
    let Some(side) = parse_order_side(&item.side) else {
        out.warnings.push(format!("invalid side `{}`", item.side));
        return;
    };
    let (Ok(price), Ok(size)) = (
        parse_decimal_micro_flexible(item.price.trim().as_bytes()).map(MicroUsdc),
        parse_decimal_micro_flexible(item.size.trim().as_bytes()).map(SharesMicro),
    ) else {
        out.warnings
            .push("invalid decimal in price_change item".to_string());
        return;
    };
    let best_bid = parse_opt_warn(item.best_bid.as_deref(), out);
    let best_ask = parse_opt_warn(item.best_ask.as_deref(), out);
    let maintainer = match outcome {
        Outcome::Up => book_up,
        Outcome::Down => book_dn,
    };
    if let Err(err) =
        maintainer.apply_delta_allow_transient_cross(side, price, size, rx_mono_ns, ts_ms)
    {
        out.warnings.push(err.to_string());
        return;
    }
    out.events.push(PolyMarketEvent::PriceChange {
        outcome,
        side,
        price,
        size,
        best_bid,
        best_ask,
        rx_mono_ns,
        exch_ts_ms: ts_ms,
        epoch: 0,
    });
}

fn parse_opt_warn(raw: Option<&str>, out: &mut ClobParseBatch) -> Option<MicroUsdc> {
    match parse_opt_micro(raw) {
        Ok(v) => v,
        Err(w) => {
            out.warnings.push(w);
            None
        }
    }
}

fn decode_last_trade_frame(
    f: WsLastTradeFrame<'_>,
    up_id: &str,
    dn_id: &str,
    rx_mono_ns: u64,
    out: &mut ClobParseBatch,
) {
    let outcome = match map_outcome(&f.asset_id, up_id, dn_id) {
        Ok(o) => o,
        Err(w) => {
            out.warnings.push(w);
            return;
        }
    };
    let Some(side) = parse_order_side(&f.side) else {
        out.warnings
            .push(format!("invalid trade side `{}`", f.side));
        return;
    };
    let (Ok(price), Ok(size)) = (
        parse_decimal_micro_flexible(f.price.trim().as_bytes()).map(MicroUsdc),
        parse_decimal_micro_flexible(f.size.trim().as_bytes()).map(SharesMicro),
    ) else {
        out.warnings
            .push("invalid trade decimal in last_trade_price".to_string());
        return;
    };
    let exch_ts_ms = extract_timestamp_warn(f.timestamp, "last_trade_price", out);
    out.record_exch_ts(exch_ts_ms);
    out.events.push(PolyMarketEvent::LastTrade {
        outcome,
        side,
        price,
        size,
        rx_mono_ns,
        exch_ts_ms,
        epoch: 0,
    });
}

fn decode_tick_size_frame(
    f: WsTickSizeFrame<'_>,
    up_id: &str,
    dn_id: &str,
    rx_mono_ns: u64,
    out: &mut ClobParseBatch,
) {
    let outcome = match map_outcome(&f.asset_id, up_id, dn_id) {
        Ok(o) => o,
        Err(w) => {
            out.warnings.push(w);
            return;
        }
    };
    let Ok(new_tick_micro) =
        parse_decimal_micro_flexible(f.new_tick_size.trim().as_bytes()).map(MicroUsdc)
    else {
        out.warnings
            .push(format!("invalid new_tick_size `{}`", f.new_tick_size));
        return;
    };
    let exch_ts_ms = extract_timestamp_warn(f.timestamp, "tick_size_change", out);
    out.record_exch_ts(exch_ts_ms);
    out.events.push(PolyMarketEvent::TickSizeChange {
        outcome,
        new_tick_micro,
        rx_mono_ns,
        exch_ts_ms,
        epoch: 0,
    });
}

fn decode_bba_frame(
    f: WsBestBidAskFrame<'_>,
    up_id: &str,
    dn_id: &str,
    rx_mono_ns: u64,
    out: &mut ClobParseBatch,
) {
    let outcome = match map_outcome(&f.asset_id, up_id, dn_id) {
        Ok(o) => o,
        Err(w) => {
            out.warnings.push(w);
            return;
        }
    };
    let Ok(best_bid) = parse_opt_micro(f.best_bid.as_deref()) else {
        out.warnings
            .push("invalid best_bid in best_bid_ask".to_string());
        return;
    };
    let Ok(best_ask) = parse_opt_micro(f.best_ask.as_deref()) else {
        out.warnings
            .push("invalid best_ask in best_bid_ask".to_string());
        return;
    };
    let exch_ts_ms = extract_timestamp_warn(f.timestamp, "best_bid_ask", out);
    out.record_exch_ts(exch_ts_ms);
    out.events.push(PolyMarketEvent::BestBidAsk {
        outcome,
        best_bid,
        best_ask,
        rx_mono_ns,
        exch_ts_ms,
        epoch: 0,
    });
}

fn parse_ws_levels_into(
    bids_raw: &[WsLevelDto<'_>],
    asks_raw: &[WsLevelDto<'_>],
    bids: &mut Vec<BookLevel>,
    asks: &mut Vec<BookLevel>,
) -> Result<(), FeedError> {
    parse_side_levels_into(bids_raw, bids, "ws_bid.price", "ws_bid.size")?;
    parse_side_levels_into(asks_raw, asks, "ws_ask.price", "ws_ask.size")
}

fn parse_side_levels_into(
    raw: &[WsLevelDto<'_>],
    dst: &mut Vec<BookLevel>,
    price_field: &'static str,
    size_field: &'static str,
) -> Result<(), FeedError> {
    dst.clear();
    dst.reserve(raw.len());
    for l in raw {
        let price = MicroUsdc(
            parse_decimal_micro_flexible(l.price.trim().as_bytes()).map_err(|source| {
                FeedError::ParseDecimal {
                    field: price_field,
                    source,
                }
            })?,
        );
        let size = SharesMicro(
            parse_decimal_micro_flexible(l.size.trim().as_bytes()).map_err(|source| {
                FeedError::ParseDecimal {
                    field: size_field,
                    source,
                }
            })?,
        );
        dst.push(BookLevel { price, size });
    }
    Ok(())
}

fn parse_opt_micro(raw: Option<&str>) -> Result<Option<MicroUsdc>, String> {
    let Some(val) = raw else {
        return Ok(None);
    };
    let s = val.trim();
    if s.is_empty() {
        Ok(None)
    } else {
        parse_decimal_micro_flexible(s.as_bytes())
            .map(|v| Some(MicroUsdc(v)))
            .map_err(|e| format!("invalid decimal `{s}`: {e}"))
    }
}

async fn send_subscribe(
    writer: &mut WsWriter,
    asset_up: &str,
    asset_dn: &str,
) -> Result<(), String> {
    #[derive(Serialize)]
    struct SubscribeMsg<'a> {
        assets_ids: [&'a str; 2],
        #[serde(rename = "type")]
        kind: &'static str,
        custom_feature_enabled: bool,
    }
    let payload = serde_json::to_string(&SubscribeMsg {
        assets_ids: [asset_up, asset_dn],
        kind: "market",
        custom_feature_enabled: true,
    })
    .map_err(|e| format!("subscribe serialize failed: {e}"))?;
    writer
        .send(Message::Text(payload.into()))
        .await
        .map_err(|e| format!("subscribe send failed: {e}"))
}

type StandbyConnectTask = (
    Instant,
    tokio::task::JoinHandle<Result<(WsWriter, WsReader), String>>,
);

enum TakeoverResult {
    None,
    Promoted,
    Exit(SessionExit),
}

enum FlushResult {
    Continue,
    Resynced,
    Exit(SessionExit),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum FailoverChoice {
    SeqPrimary,
    SeqNext,
    SnapshotPrimary(usize),
    SnapshotNext(usize),
}

fn choose_failover(
    primary_aligned: bool,
    next_aligned: bool,
    primary_snapshot: Option<usize>,
    next_snapshot: Option<usize>,
) -> Option<FailoverChoice> {
    if primary_aligned {
        return Some(FailoverChoice::SeqPrimary);
    }
    if next_aligned {
        return Some(FailoverChoice::SeqNext);
    }
    if let Some(start) = primary_snapshot {
        return Some(FailoverChoice::SnapshotPrimary(start));
    }
    next_snapshot.map(FailoverChoice::SnapshotNext)
}

#[derive(Default)]
struct StandbySlot {
    conn: Option<StandbyConnectTask>,
    live: Option<LiveStandby>,
    retry_after: Option<Instant>,
}

impl StandbySlot {
    fn abort(&mut self) {
        if let Some((_, handle)) = self.conn.take() {
            handle.abort();
        }
        if let Some(mut sb) = self.live.take() {
            tokio::spawn(async move {
                close_ws_bounded(&mut sb.writer).await;
            });
        }
    }

    fn replace_from(&mut self, next: &mut Self) {
        self.abort();
        self.conn = next.conn.take();
        self.live = next.live.take();
        self.retry_after = None;
        next.retry_after = None;
    }

    fn on_connected(
        &mut self,
        started_at: Instant,
        res: Result<(WsWriter, WsReader), String>,
        now: Instant,
    ) -> Result<(), String> {
        self.conn = None;
        match res {
            Ok((sw, sr)) => {
                self.live = Some(LiveStandby {
                    started_at,
                    writer: sw,
                    reader: sr,
                    frames_received: 0,
                    bytes_received: 0,
                    first_seq: None,
                    latest_seq: None,
                    overlap_epoch: None,
                    ahead_since: None,
                    behind_since: None,
                    degraded_active_since: None,
                    buffered: VecDeque::new(),
                });
                Ok(())
            }
            Err(err) => {
                self.retry_after = Some(now + HANDOVER_COOLDOWN);
                Err(err)
            }
        }
    }
}

struct LiveStandby {
    started_at: Instant,
    writer: WsWriter,
    reader: WsReader,
    frames_received: u64,
    bytes_received: u64,
    first_seq: Option<SeqCursor>,
    latest_seq: Option<SeqCursor>,
    overlap_epoch: Option<String>,
    ahead_since: Option<Instant>,
    behind_since: Option<Instant>,
    degraded_active_since: Option<Instant>,
    buffered: VecDeque<BufferedStandbyFrame>,
}

impl LiveStandby {
    fn is_overlapped_for(&self, epoch: &str) -> bool {
        self.overlap_epoch.as_deref() == Some(epoch)
    }

    fn snapshot_replay_start(&self, active_last_exch_ts_ms: Option<u64>) -> Option<usize> {
        current_snapshot_pair_start(&self.buffered, active_last_exch_ts_ms)
    }

    fn is_degraded_snapshot_takeover_ready(
        &mut self,
        active: &SeqCursor,
        active_last_exch_ts_ms: Option<u64>,
        now: Instant,
    ) -> Option<usize> {
        if self.is_overlapped_for(&active.epoch) {
            self.degraded_active_since = None;
            return None;
        }
        let start_idx = self.snapshot_replay_start(active_last_exch_ts_ms)?;
        let sb_latest = self.latest_seq.as_ref()?;
        let unreachable_overlap = self
            .first_seq
            .as_ref()
            .is_some_and(|f| f.epoch == active.epoch && f.seq > active.seq.saturating_add(1));
        if sb_latest.epoch == active.epoch
            && unreachable_overlap
            && sb_latest.seq >= active.seq.saturating_add(DEGRADED_SNAPSHOT_AHEAD_SEQS)
        {
            let since = *self.degraded_active_since.get_or_insert(now);
            if now.saturating_duration_since(since) >= DEGRADED_SNAPSHOT_SUSTAIN {
                return Some(start_idx);
            }
        } else {
            self.degraded_active_since = None;
        }
        None
    }

    fn update_overlap_and_evict(&mut self, active: &SeqCursor) {
        if !self.is_overlapped_for(&active.epoch)
            && self
                .first_seq
                .as_ref()
                .is_some_and(|f| active.reaches_standby_start(f))
        {
            self.overlap_epoch = Some(active.epoch.clone());
        }
        let overlapped = self.is_overlapped_for(&active.epoch);
        while self
            .buffered
            .front()
            .is_some_and(|f| f.is_obsolete(active, overlapped))
        {
            self.buffered.pop_front();
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn is_ready_to_takeover(
        &mut self,
        active: &SeqCursor,
        active_frames_on_conn: u64,
        active_bytes_on_conn: u64,
        active_conn_started_at: Instant,
        active_lag_tripped: bool,
        sustain: Duration,
        now: Instant,
    ) -> bool {
        if !self.is_overlapped_for(&active.epoch) {
            return false;
        }
        let Some(sb_latest) = self.latest_seq.as_ref() else {
            return false;
        };
        if sb_latest.epoch != active.epoch {
            return false;
        }
        if active_lag_tripped && sb_latest.seq >= active.seq {
            return true;
        }
        if sb_latest.seq >= active.seq.saturating_add(STANDBY_AHEAD_SEQS) {
            let since = *self.ahead_since.get_or_insert(now);
            if now.saturating_duration_since(since) >= sustain {
                return true;
            }
        } else {
            self.ahead_since = None;
        }
        (active_frames_on_conn >= ACTIVE_ROTATE_FRAMES
            || active_bytes_on_conn >= ACTIVE_ROTATE_BYTES
            || now.saturating_duration_since(active_conn_started_at) >= ACTIVE_MAX_CONN_AGE
            || now.saturating_duration_since(self.started_at) >= STANDBY_ROTATE_AGE)
            && sb_latest.seq >= active.seq
    }

    fn should_recycle(&mut self, active: Option<&SeqCursor>, now: Instant) -> bool {
        let overlapped = active.is_some_and(|act| self.is_overlapped_for(&act.epoch));
        if !overlapped && self.started_at.elapsed() >= MAX_OVERLAP_WAIT {
            return true;
        }
        if overlapped && self.started_at.elapsed() >= STANDBY_MAX_AGE {
            return true;
        }
        if let (Some(act), Some(sb_lat)) = (active, &self.latest_seq)
            && sb_lat.epoch == act.epoch
            && act.seq >= sb_lat.seq.saturating_add(STANDBY_BEHIND_SEQS)
        {
            let since = *self.behind_since.get_or_insert(now);
            return now.saturating_duration_since(since) >= STANDBY_BEHIND_SUSTAIN;
        }
        self.behind_since = None;
        false
    }
}

#[cfg(test)]
mod failover_choice_tests {
    use super::*;

    #[test]
    fn chooses_aligned_next_over_primary_snapshot() {
        assert_eq!(
            choose_failover(false, true, Some(3), Some(5)),
            Some(FailoverChoice::SeqNext)
        );
        assert_eq!(
            choose_failover(true, true, Some(3), Some(5)),
            Some(FailoverChoice::SeqPrimary)
        );
        assert_eq!(
            choose_failover(false, false, Some(3), Some(5)),
            Some(FailoverChoice::SnapshotPrimary(3))
        );
        assert_eq!(
            choose_failover(false, false, None, Some(5)),
            Some(FailoverChoice::SnapshotNext(5))
        );
        assert_eq!(choose_failover(false, false, None, None), None);
    }
}

async fn connect_standby(
    ws_url: &str,
    connect_timeout: Duration,
    asset_up: &str,
    asset_dn: &str,
) -> Result<(WsWriter, WsReader), String> {
    let ws = match tokio::time::timeout(
        connect_timeout,
        connect_async_with_config(ws_url, None, true),
    )
    .await
    {
        Ok(Ok((ws, _))) => ws,
        Ok(Err(err)) => return Err(format!("standby connect failed: {err}")),
        Err(_) => return Err("standby connect timeout".to_string()),
    };
    let (mut writer, reader) = ws.split();
    send_subscribe(&mut writer, asset_up, asset_dn).await?;
    Ok((writer, reader))
}

async fn poll_standby_connect(
    slot: &mut Option<StandbyConnectTask>,
) -> (Instant, Result<(WsWriter, WsReader), String>) {
    let Some((started_at, handle)) = slot.as_mut() else {
        return std::future::pending().await;
    };
    let started = *started_at;
    let res = match handle.await {
        Ok(r) => r,
        Err(e) => Err(format!("standby connect task failed: {e}")),
    };
    (started, res)
}

async fn poll_standby_frame(
    slot: &mut Option<LiveStandby>,
) -> Option<Result<Message, tokio_tungstenite::tungstenite::Error>> {
    let Some(sb) = slot.as_mut() else {
        return std::future::pending().await;
    };
    sb.reader.next().await
}

struct ClobSessionIo<'a> {
    writer: &'a mut WsWriter,
    producer: &'a mut rtrb::Producer<PolyMarketEvent>,
    health_tx: &'a mpsc::Sender<FeedHealthEvent>,
    cmd_rx: &'a mut mpsc::Receiver<ClobWsCommand>,
    last_msg_at: Instant,
    awaiting_pong: Option<Instant>,
    pending_disconnect_reason: Option<String>,
    active_bytes_on_conn: u64,
}

#[derive(PartialEq, Eq)]
enum SessionExit {
    Reconnect,
    ImmediateReconnect,
    Shutdown,
}

#[derive(Deserialize)]
#[serde(tag = "event_type")]
enum ClobWsFrame<'a> {
    #[serde(rename = "book", borrow)]
    Book(WsBookFrame<'a>),
    #[serde(rename = "price_change", borrow)]
    PriceChange(WsPriceChangeFrame<'a>),
    #[serde(rename = "last_trade_price", borrow)]
    LastTradePrice(WsLastTradeFrame<'a>),
    #[serde(rename = "tick_size_change", borrow)]
    TickSizeChange(WsTickSizeFrame<'a>),
    #[serde(rename = "best_bid_ask", borrow)]
    BestBidAsk(WsBestBidAskFrame<'a>),
    #[serde(rename = "new_market")]
    NewMarket,
    #[serde(rename = "market_resolved")]
    MarketResolved,
    #[serde(other)]
    Unknown,
}

#[derive(Deserialize)]
struct WsLevelDto<'a> {
    #[serde(borrow)]
    price: Cow<'a, str>,
    #[serde(borrow)]
    size: Cow<'a, str>,
}

#[derive(Deserialize)]
struct WsBookFrame<'a> {
    #[serde(borrow)]
    asset_id: Cow<'a, str>,
    #[serde(default, deserialize_with = "de_opt_string_or_u64")]
    timestamp: Option<u64>,
    #[serde(default, borrow)]
    bids: Vec<WsLevelDto<'a>>,
    #[serde(default, borrow)]
    asks: Vec<WsLevelDto<'a>>,
    #[serde(default, borrow, deserialize_with = "de_opt_lenient_epoch")]
    epoch: Option<Cow<'a, str>>,
    #[serde(default, deserialize_with = "de_opt_lenient_u64")]
    seq: Option<u64>,
}

#[derive(Deserialize)]
struct WsPriceChangeFrame<'a> {
    #[serde(default, deserialize_with = "de_opt_string_or_u64")]
    timestamp: Option<u64>,
    #[serde(default, borrow)]
    price_changes: Vec<WsPriceChangeItemDto<'a>>,
}

#[derive(Deserialize)]
struct WsPriceChangeItemDto<'a> {
    #[serde(borrow)]
    asset_id: Cow<'a, str>,
    #[serde(borrow)]
    price: Cow<'a, str>,
    #[serde(borrow)]
    size: Cow<'a, str>,
    #[serde(borrow)]
    side: Cow<'a, str>,
    #[serde(default, borrow)]
    best_bid: Option<Cow<'a, str>>,
    #[serde(default, borrow)]
    best_ask: Option<Cow<'a, str>>,
    #[serde(default, borrow, deserialize_with = "de_opt_lenient_epoch")]
    epoch: Option<Cow<'a, str>>,
    #[serde(default, deserialize_with = "de_opt_lenient_u64")]
    seq: Option<u64>,
}

#[derive(Deserialize)]
struct WsLastTradeFrame<'a> {
    #[serde(borrow)]
    asset_id: Cow<'a, str>,
    #[serde(borrow)]
    price: Cow<'a, str>,
    #[serde(borrow)]
    size: Cow<'a, str>,
    #[serde(borrow)]
    side: Cow<'a, str>,
    #[serde(default, deserialize_with = "de_opt_string_or_u64")]
    timestamp: Option<u64>,
}

#[derive(Deserialize)]
struct WsTickSizeFrame<'a> {
    #[serde(borrow)]
    asset_id: Cow<'a, str>,
    #[serde(borrow)]
    new_tick_size: Cow<'a, str>,
    #[serde(default, deserialize_with = "de_opt_string_or_u64")]
    timestamp: Option<u64>,
}

#[derive(Deserialize)]
struct WsBestBidAskFrame<'a> {
    #[serde(borrow)]
    asset_id: Cow<'a, str>,
    #[serde(default, borrow)]
    best_bid: Option<Cow<'a, str>>,
    #[serde(default, borrow)]
    best_ask: Option<Cow<'a, str>>,
    #[serde(default, deserialize_with = "de_opt_string_or_u64")]
    timestamp: Option<u64>,
}
