use std::error::Error;
use std::io::{IsTerminal, Write};
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant, SystemTime};

use core_types::{
    ClockOffsetEstimator, EngineConfig, HighResTimerGuard, JsonlWriter, MarketDescriptor,
    MonotonicClock, Outcome,
};
use feeds::{
    BinanceSpotEvent, BinanceSpotWsActor, BinanceWsCommand, BinanceWsConfig, BookMaintainer,
    ClobMarketWsActor, ClobWsCommand, ClobWsConfig, DEFAULT_RING_CAPACITY, FeedHealthEvent, FeedId,
    FeedStats, GammaDiscoveryClient, MarketInterval, OracleTwapEvent, PolyBoltTwapWsActor,
    PolyBoltWsCommand, PolyBoltWsConfig, PolyMarketEvent,
};
use rtrb::RingBuffer;
use tokio::sync::mpsc;
use tokio::task::JoinHandle;

use crate::feeds_report::{
    CaptureCompletenessSummary, CaptureReportData, CaptureShutdownReason, CapturedWindowStatus,
    apply_health_event, format_binance_sample, format_feeds_progress_line, format_oracle_sample,
    format_poly_sample, print_header_and_market, print_sections_b_to_e, push_sample, run_replay,
    write_summary_event,
};
use crate::log_paths;
use crate::window_gate::{self, FreshWindowDiscovery, GateOutcome, format_local_hms};

pub(crate) struct FeedsArgs {
    pub(crate) discover: bool,
    pub(crate) interval: MarketInterval,
    pub(crate) duration: Option<String>,
    pub(crate) windows: Option<u32>,
    pub(crate) allow_mid_window: bool,
    pub(crate) replay: Option<PathBuf>,
    pub(crate) replay_out: Option<PathBuf>,
    pub(crate) jsonl: Option<PathBuf>,
}

enum CaptureTarget {
    Explicit(PathBuf),
    Auto {
        inprogress_path: PathBuf,
        start_stamp: String,
    },
}

impl CaptureTarget {
    fn write_path(&self) -> &Path {
        match self {
            Self::Explicit(p)
            | Self::Auto {
                inprogress_path: p, ..
            } => p,
        }
    }
}

pub(crate) struct ActorHandles {
    clob_cmd: mpsc::Sender<ClobWsCommand>,
    binance_cmd: mpsc::Sender<BinanceWsCommand>,
    polybolt_cmd: mpsc::Sender<PolyBoltWsCommand>,
    clob_task: JoinHandle<Result<FeedStats, feeds::FeedError>>,
    binance_task: JoinHandle<Result<FeedStats, feeds::FeedError>>,
    polybolt_task: JoinHandle<Result<FeedStats, feeds::FeedError>>,
}

impl ActorHandles {
    /// Commands `ClobMarketWsActor` to unsubscribe from the expired token pair and
    /// subscribe to the newly discovered 5m market tokens without tearing down the socket,
    /// returning the new actor epoch once subscriptions have switched.
    pub(crate) async fn send_clob_rollover(
        &self,
        new_asset_id_up: String,
        new_asset_id_dn: String,
    ) -> Result<u64, Box<dyn Error>> {
        let (ack_tx, ack_rx) = tokio::sync::oneshot::channel();
        self.clob_cmd
            .send(ClobWsCommand::Rollover {
                new_asset_id_up,
                new_asset_id_dn,
                ack: Some(ack_tx),
            })
            .await
            .map_err(|e| format!("failed to send CLOB rollover command: {e}"))?;
        ack_rx
            .await
            .map_err(|e| format!("CLOB actor exited before acknowledging rollover: {e}").into())
    }
}

struct Rings<'a> {
    poly_cons: &'a mut rtrb::Consumer<PolyMarketEvent>,
    binance_cons: &'a mut rtrb::Consumer<BinanceSpotEvent>,
    oracle_cons: &'a mut rtrb::Consumer<OracleTwapEvent>,
    health_rx: &'a mut mpsc::Receiver<FeedHealthEvent>,
}

pub(crate) fn run(args: FeedsArgs) -> Result<(), Box<dyn Error>> {
    if let Some(replay_path) = &args.replay {
        if args.discover {
            return Err("cannot pass both --discover and --replay together".into());
        }
        if args.windows.is_some() {
            return Err("`--windows` is only valid with `--discover`".into());
        }
        return run_replay(replay_path, args.replay_out.as_deref());
    }
    if !args.discover {
        return Err(
            "specify `--discover` for live feeds or `--replay <file>` for offline replay".into(),
        );
    }
    let duration = resolve_capture_duration(args.duration.as_deref(), args.windows, args.interval)?;
    let rt = tokio::runtime::Builder::new_multi_thread()
        .enable_all()
        .build()?;
    rt.block_on(run_discover(
        duration,
        args.interval,
        args.windows,
        args.allow_mid_window,
        args.jsonl.as_deref(),
    ))
}

async fn run_discover(
    duration: Duration,
    interval: MarketInterval,
    target_windows: Option<u32>,
    allow_mid_window: bool,
    jsonl_arg: Option<&Path>,
) -> Result<(), Box<dyn Error>> {
    let clock = MonotonicClock::start();
    let _timer_guard = HighResTimerGuard::acquire_1ms()?;
    let cfg = EngineConfig::from_env()?;
    feeds::install_tls_provider();

    // Wait for a fresh interval boundary BEFORE reserving `.inprogress.jsonl` or starting timers.
    let fresh =
        match window_gate::wait_and_discover_fresh_market(&cfg, interval, allow_mid_window, 10_000)
            .await?
        {
            GateOutcome::Ready(fresh) => fresh,
            GateOutcome::Cancelled => return Ok(()),
        };
    let FreshWindowDiscovery {
        discovery,
        offset_est,
        sync_report,
        mut desc,
    } = fresh;

    let target = match jsonl_arg {
        Some(path) => CaptureTarget::Explicit(path.to_path_buf()),
        None => {
            let start_stamp = log_paths::format_utc_stamp(SystemTime::now());
            let inprogress_path = log_paths::reserve_capture_inprogress_path(
                Path::new(log_paths::raw_data_dir_for_interval(interval)),
                &start_stamp,
                duration,
            )?;
            CaptureTarget::Auto {
                inprogress_path,
                start_stamp,
            }
        }
    };

    let raw_now_ms = MonotonicClock::unix_now_ms()?;
    let adj_now_ms = offset_est.adjusted_unix_ms(raw_now_ms)?;
    print_header_and_market(&desc, &sync_report, cfg.polybolt_enabled, raw_now_ms);
    let mut jsonl = JsonlWriter::create(target.write_path())?;
    jsonl.write_event(raw_now_ms, clock.now_ns()?, "market_discovered", &desc)?;
    jsonl.write_event(raw_now_ms, clock.now_ns()?, "clock_sync", &sync_report)?;

    let (poly_prod, mut poly_cons) = RingBuffer::new(DEFAULT_RING_CAPACITY);
    let (bin_prod, mut bin_cons) = RingBuffer::new(DEFAULT_RING_CAPACITY);
    let (ora_prod, mut ora_cons) = RingBuffer::new(DEFAULT_RING_CAPACITY);
    let (health_tx, mut health_rx) = mpsc::channel(1024);

    let handles = spawn_actors(
        &cfg,
        &desc,
        &discovery,
        clock,
        (poly_prod, bin_prod, ora_prod),
        health_tx,
    )?;
    let mut data = init_capture_data(cfg.polybolt_enabled);
    let mut rings = Rings {
        poly_cons: &mut poly_cons,
        binance_cons: &mut bin_cons,
        oracle_cons: &mut ora_cons,
        health_rx: &mut health_rx,
    };
    let requested_windows = target_windows.map(u64::from);
    let mut tracker = WindowCaptureTracker::new(requested_windows, TRAILING_WINDOW_EXPIRY_GRACE_MS);
    tracker.on_window_started(&desc);

    let max_rollovers =
        target_windows.map(|n| usize::try_from(n.saturating_sub(1)).unwrap_or(usize::MAX));
    let mut rollover_ctx = CaptureRolloverCtx {
        discovery: &discovery,
        interval,
        offset_est: &offset_est,
        handles: &handles,
        current_desc: &mut desc,
        epoch: 0,
        rollovers: 0,
        max_rollovers,
        last_rollover_attempt: None,
    };
    let effective_duration = match target_windows {
        Some(n) => window_capture_duration(
            rollover_ctx.current_desc.start_ts_ms,
            rollover_ctx.current_desc.expiry_ts_ms,
            adj_now_ms,
            n,
            interval,
        ),
        None => duration,
    };
    let capture_start = Instant::now();
    let capture_res = capture_until_deadline(
        effective_duration,
        &clock,
        &mut rings,
        &mut data,
        &mut jsonl,
        &mut rollover_ctx,
        &mut tracker,
    )
    .await;
    let actual_dur = capture_start.elapsed();
    let windows_touched = 1 + rollover_ctx.rollovers;
    let (capture_err, shutdown_reason) = match capture_res {
        Ok(reason) => (Ok(()), reason),
        Err(err) => (Err(err), CaptureShutdownReason::Interrupted),
    };
    let final_raw_ms = MonotonicClock::unix_now_ms().unwrap_or(raw_now_ms);
    let final_adj_ms = offset_est
        .adjusted_unix_ms(final_raw_ms)
        .unwrap_or(final_raw_ms);
    finish_discover_report(
        handles,
        capture_err,
        (
            &cfg,
            &desc.slug,
            target,
            actual_dur,
            windows_touched,
            &clock,
            shutdown_reason,
            final_adj_ms,
        ),
        (&mut rings, &mut data, &mut tracker),
        jsonl,
    )
    .await
}

#[allow(clippy::type_complexity)]
async fn finish_discover_report(
    handles: ActorHandles,
    capture_res: Result<(), Box<dyn Error>>,
    (cfg, slug, target, actual_dur, windows_touched, clock, shutdown_reason, final_adj_ms): (
        &EngineConfig,
        &str,
        CaptureTarget,
        Duration,
        usize,
        &MonotonicClock,
        CaptureShutdownReason,
        u64,
    ),
    (rings, data, tracker): (
        &mut Rings<'_>,
        &mut CaptureReportData,
        &mut WindowCaptureTracker,
    ),
    mut jsonl: JsonlWriter,
) -> Result<(), Box<dyn Error>> {
    let ((clob_stats, binance_stats, polybolt_stats), shutdown_err) =
        shutdown_actors(handles, cfg.polybolt_enabled).await;
    drain_all(clock, rings, data, &mut jsonl, tracker)?;
    let post_shutdown_ms = MonotonicClock::unix_now_ms().unwrap_or(final_adj_ms);
    let complete_ms = final_adj_ms.max(post_shutdown_ms);
    data.completeness = Some(tracker.finalize(complete_ms, shutdown_reason));
    write_summary_event(
        &mut jsonl,
        clock,
        slug,
        data,
        &clob_stats,
        &binance_stats,
        &polybolt_stats,
    )?;
    jsonl.close()?;
    let final_path = match target {
        CaptureTarget::Explicit(p) => p,
        CaptureTarget::Auto {
            inprogress_path,
            start_stamp,
        } => log_paths::finalize_capture_file(
            &inprogress_path,
            &start_stamp,
            actual_dur,
            windows_touched,
        )?,
    };
    print_sections_b_to_e(
        data,
        &clob_stats,
        &binance_stats,
        &polybolt_stats,
        cfg.polybolt_enabled,
        &final_path,
    );
    capture_res?;
    if let Some(err) = shutdown_err {
        return Err(err.into());
    }
    Ok(())
}

fn init_capture_data(polybolt_enabled: bool) -> CaptureReportData {
    let pb_state = if polybolt_enabled {
        "Connecting".to_string()
    } else {
        "Disabled (local Binance TWAP canonical)".to_string()
    };
    CaptureReportData::new(pb_state)
}

pub(crate) fn spawn_actors(
    cfg: &EngineConfig,
    desc: &MarketDescriptor,
    discovery: &GammaDiscoveryClient,
    clock: MonotonicClock,
    producers: (
        rtrb::Producer<PolyMarketEvent>,
        rtrb::Producer<BinanceSpotEvent>,
        rtrb::Producer<OracleTwapEvent>,
    ),
    health_tx: mpsc::Sender<FeedHealthEvent>,
) -> Result<ActorHandles, Box<dyn Error>> {
    let (clob_cmd, clob_rx) = mpsc::channel(8);
    let (binance_cmd, binance_rx) = mpsc::channel(8);
    let (polybolt_cmd, polybolt_rx) = mpsc::channel(8);

    let clob_actor = ClobMarketWsActor::new(
        ClobWsConfig::new(desc.asset_id_up.clone(), desc.asset_id_dn.clone()),
        discovery.clone(),
    )?
    .with_clock(clock);
    let binance_actor = BinanceSpotWsActor::new(BinanceWsConfig::default())?.with_clock(clock);
    let polybolt_actor =
        PolyBoltTwapWsActor::new(PolyBoltWsConfig::from_engine_config(cfg))?.with_clock(clock);

    let clob_task = tokio::spawn(clob_actor.run(producers.0, health_tx.clone(), clob_rx));
    let binance_task = tokio::spawn(binance_actor.run(producers.1, health_tx.clone(), binance_rx));
    let polybolt_task = tokio::spawn(polybolt_actor.run(producers.2, health_tx, polybolt_rx));

    Ok(ActorHandles {
        clob_cmd,
        binance_cmd,
        polybolt_cmd,
        clob_task,
        binance_task,
        polybolt_task,
    })
}

struct CaptureRolloverCtx<'a> {
    discovery: &'a GammaDiscoveryClient,
    interval: MarketInterval,
    offset_est: &'a ClockOffsetEstimator,
    handles: &'a ActorHandles,
    current_desc: &'a mut MarketDescriptor,
    epoch: u64,
    rollovers: usize,
    max_rollovers: Option<usize>,
    last_rollover_attempt: Option<tokio::time::Instant>,
}

/// Post-expiry grace window allowing delayed trailing frames and market resolution events
/// to drain before stopping `--windows <N>` captures.
pub(crate) const TRAILING_WINDOW_EXPIRY_GRACE_MS: u64 = 1_500;

/// Maximum extra wait after duration expiry when `--windows <N>` awaits exact trailing-window
/// `expiry_ts_ms + grace_ms` (guards against infinite hang if clock offset or discovery stalled).
const TRAILING_WINDOW_MAX_EXTRA_WAIT_MS: u64 = 5_000;

/// Tracks window lifecycle, trailing boundaries, delayed events, and completeness metadata.
#[derive(Debug, Clone)]
pub(crate) struct WindowCaptureTracker {
    requested_windows: Option<u64>,
    grace_ms: u64,
    windows: Vec<CapturedWindowStatus>,
}

impl WindowCaptureTracker {
    pub(crate) fn new(requested_windows: Option<u64>, grace_ms: u64) -> Self {
        Self {
            requested_windows,
            grace_ms,
            windows: Vec::new(),
        }
    }

    pub(crate) fn on_window_started(&mut self, desc: &MarketDescriptor) {
        if let Some(prev) = self.windows.last_mut() {
            let reached_expiry = desc.start_ts_ms >= prev.expiry_ts_ms;
            prev.reached_expiry = reached_expiry;
            prev.complete = reached_expiry;
            if !reached_expiry {
                prev.truncation_reason = Some("rolled_over_before_expiry".to_string());
            }
        }
        let idx = self.windows.len().saturating_add(1);
        self.windows.push(CapturedWindowStatus {
            window_index: idx,
            slug: desc.slug.clone(),
            condition_id: desc.condition_id.clone(),
            start_ts_ms: desc.start_ts_ms,
            expiry_ts_ms: desc.expiry_ts_ms,
            first_event_ts_ms: None,
            last_event_ts_ms: None,
            events_count: 0,
            post_expiry_events: 0,
            market_resolved_seen: false,
            reached_expiry: false,
            complete: false,
            truncation_reason: None,
        });
    }

    /// Counts one real market-data message (Polymarket CLOB or Binance spot) toward the active
    /// window. Oracle updates and feed-health transitions must never be routed here.
    pub(crate) fn on_event(&mut self, ts_ms: u64) {
        let Some(active) = self.windows.last_mut() else {
            return;
        };
        if active.first_event_ts_ms.is_none() {
            active.first_event_ts_ms = Some(ts_ms);
        }
        active.last_event_ts_ms = Some(active.last_event_ts_ms.map_or(ts_ms, |m| m.max(ts_ms)));
        active.events_count = active.events_count.saturating_add(1);
        if ts_ms >= active.expiry_ts_ms {
            active.post_expiry_events = active.post_expiry_events.saturating_add(1);
        }
    }

    /// Marks that the active window's market resolved. This is a completeness signal derived
    /// from a feed-health transition, so it is deliberately not counted as a market-data event.
    pub(crate) fn mark_market_resolved(&mut self) {
        if let Some(active) = self.windows.last_mut() {
            active.market_resolved_seen = true;
        }
    }

    pub(crate) fn can_rollover(&self, adj_now_ms: u64) -> bool {
        let Some(active) = self.windows.last() else {
            return false;
        };
        if adj_now_ms < active.expiry_ts_ms {
            return false;
        }
        self.requested_windows
            .is_none_or(|limit| (self.windows.len() as u64) < limit)
    }

    pub(crate) fn should_stop_on_windows_target(&self, adj_now_ms: u64) -> bool {
        let Some(target) = self.requested_windows else {
            return false;
        };
        if (self.windows.len() as u64) < target {
            return false;
        }
        let Some(active) = self.windows.last() else {
            return false;
        };
        let deadline_with_grace = active.expiry_ts_ms.saturating_add(self.grace_ms);
        adj_now_ms >= deadline_with_grace
            || (active.market_resolved_seen && adj_now_ms >= active.expiry_ts_ms)
    }

    pub(crate) fn finalize(
        &self,
        adj_now_ms: u64,
        reason: CaptureShutdownReason,
    ) -> CaptureCompletenessSummary {
        let mut windows = self.windows.clone();
        if let Some(active) = windows.last_mut() {
            let max_seen = active.last_event_ts_ms.unwrap_or(0);
            let effective_now_ms = adj_now_ms.max(max_seen);
            let reached_expiry = effective_now_ms >= active.expiry_ts_ms;
            active.reached_expiry = reached_expiry;
            if !reached_expiry {
                active.complete = false;
                active.truncation_reason = Some(
                    match reason {
                        CaptureShutdownReason::Interrupted => "interrupted_before_expiry",
                        CaptureShutdownReason::GracefulShutdown => {
                            "graceful_shutdown_before_expiry"
                        }
                        CaptureShutdownReason::DurationElapsed => "duration_limit_before_expiry",
                        CaptureShutdownReason::CompletedRequestedWindows => "ended_before_expiry",
                    }
                    .to_string(),
                );
            } else if matches!(reason, CaptureShutdownReason::Interrupted)
                && !active.market_resolved_seen
                && effective_now_ms < active.expiry_ts_ms.saturating_add(self.grace_ms)
            {
                active.complete = false;
                active.truncation_reason = Some("interrupted_during_expiry_grace".to_string());
            } else {
                active.complete = true;
                active.truncation_reason = None;
            }
        }
        let observed_windows = windows.len();
        let completed_windows = windows.iter().filter(|w| w.complete).count();
        let incomplete_windows = observed_windows.saturating_sub(completed_windows);
        CaptureCompletenessSummary {
            requested_windows: self.requested_windows,
            observed_windows,
            completed_windows,
            incomplete_windows,
            shutdown_reason: reason.as_str().to_string(),
            windows,
        }
    }
}

async fn capture_until_deadline(
    duration: Duration,
    clock: &MonotonicClock,
    rings: &mut Rings<'_>,
    data: &mut CaptureReportData,
    jsonl: &mut JsonlWriter,
    rollover: &mut CaptureRolloverCtx<'_>,
    tracker: &mut WindowCaptureTracker,
) -> Result<CaptureShutdownReason, Box<dyn Error>> {
    let deadline = tokio::time::sleep(duration);
    tokio::pin!(deadline);
    let mut deadline_elapsed = false;
    let mut deadline_elapsed_at: Option<Instant> = None;
    let mut poll_tick = tokio::time::interval(Duration::from_millis(5));
    let mut progress_tick = tokio::time::interval(Duration::from_millis(1000));
    let ctrl_c = tokio::signal::ctrl_c();
    tokio::pin!(ctrl_c);
    let is_tty = std::io::stdout().is_terminal();
    let mut non_tty_ticks: u32 = 0;

    loop {
        tokio::select! {
            _ = &mut deadline, if !deadline_elapsed => {
                deadline_elapsed = true;
                deadline_elapsed_at = Some(Instant::now());
                drain_all(clock, rings, data, jsonl, tracker)?;
                let raw_now_ms = MonotonicClock::unix_now_ms().unwrap_or(0);
                let adj_now_ms = rollover
                    .offset_est
                    .adjusted_unix_ms(raw_now_ms)
                    .unwrap_or(raw_now_ms);
                if rollover.max_rollovers.is_none() {
                    if is_tty {
                        println!();
                    }
                    return Ok(CaptureShutdownReason::DurationElapsed);
                }
                if tracker.should_stop_on_windows_target(adj_now_ms) {
                    if is_tty {
                        println!();
                    }
                    return Ok(CaptureShutdownReason::CompletedRequestedWindows);
                }
            }
            _ = &mut ctrl_c => {
                if is_tty {
                    println!();
                }
                println!(
                    "  {} Ctrl-C received, shutting down feeds cleanly...",
                    crate::theme::current().badge(crate::theme::Badge::Signal)
                );
                drain_all(clock, rings, data, jsonl, tracker)?;
                return Ok(CaptureShutdownReason::Interrupted);
            }
            _ = progress_tick.tick() => {
                let raw_now_ms = MonotonicClock::unix_now_ms().unwrap_or(0);
                let adj_now_ms = rollover
                    .offset_est
                    .adjusted_unix_ms(raw_now_ms)
                    .unwrap_or(raw_now_ms);
                let line = format_feeds_progress_line(
                    crate::theme::current(),
                    adj_now_ms,
                    rollover.current_desc,
                    rollover.rollovers + 1,
                    rollover.max_rollovers.map(|m| m + 1),
                    data,
                );
                if is_tty {
                    print!("\r\x1b[2K{line}");
                    let _ = std::io::stdout().flush();
                } else {
                    non_tty_ticks = non_tty_ticks.saturating_add(1);
                    if non_tty_ticks % 10 == 1 {
                        println!("{line}");
                    }
                }
            }
            _ = poll_tick.tick() => {
                drain_all(clock, rings, data, jsonl, tracker)?;
                maybe_rollover_capture(clock, rings, data, jsonl, rollover, tracker).await?;
                if rollover.max_rollovers.is_some() {
                    let raw_now_ms = MonotonicClock::unix_now_ms().unwrap_or(0);
                    let adj_now_ms = rollover
                        .offset_est
                        .adjusted_unix_ms(raw_now_ms)
                        .unwrap_or(raw_now_ms);
                    if tracker.should_stop_on_windows_target(adj_now_ms) {
                        if is_tty {
                            println!();
                        }
                        return Ok(CaptureShutdownReason::CompletedRequestedWindows);
                    }
                    if deadline_elapsed
                        && deadline_elapsed_at.is_some_and(|t| {
                            t.elapsed() >= Duration::from_millis(TRAILING_WINDOW_MAX_EXTRA_WAIT_MS)
                        })
                    {
                        if is_tty {
                            println!();
                        }
                        return Ok(CaptureShutdownReason::DurationElapsed);
                    }
                }
            }
        }
    }
}

async fn maybe_rollover_capture(
    clock: &MonotonicClock,
    rings: &mut Rings<'_>,
    data: &mut CaptureReportData,
    jsonl: &mut JsonlWriter,
    rollover: &mut CaptureRolloverCtx<'_>,
    tracker: &mut WindowCaptureTracker,
) -> Result<(), Box<dyn Error>> {
    let raw_now_ms = MonotonicClock::unix_now_ms()?;
    let adjusted_now_ms = rollover.offset_est.adjusted_unix_ms(raw_now_ms)?;
    if !tracker.can_rollover(adjusted_now_ms) {
        return Ok(());
    }
    if rollover
        .max_rollovers
        .is_some_and(|limit| rollover.rollovers >= limit)
    {
        return Ok(());
    }
    let probe_due = rollover
        .last_rollover_attempt
        .is_none_or(|t| t.elapsed() >= Duration::from_secs(2));
    if !probe_due {
        return Ok(());
    }
    rollover.last_rollover_attempt = Some(tokio::time::Instant::now());

    let next_desc = match rollover
        .discovery
        .discover_active_btc(rollover.interval, adjusted_now_ms, 10_000)
        .await
    {
        Ok(desc) => desc,
        Err(err) => {
            eprintln!(
                "  {} rollover market discovery failed after {}: {err}",
                crate::theme::current().badge(crate::theme::Badge::Warn),
                rollover.current_desc.slug
            );
            return Ok(());
        }
    };
    if next_desc.condition_id == rollover.current_desc.condition_id {
        return Ok(());
    }

    let new_epoch = rollover
        .handles
        .send_clob_rollover(next_desc.asset_id_up.clone(), next_desc.asset_id_dn.clone())
        .await?;

    // Drain only pre-rollover CLOB events before switching the report maintainers and logging
    // the new `market_discovered` record so JSONL consumers never mix epochs.
    drain_poly_before_epoch(clock, rings, data, jsonl, Some(new_epoch), tracker)?;
    drain_non_poly(clock, rings, data, jsonl, tracker)?;

    data.maintainer_up = BookMaintainer::new(Outcome::Up);
    data.maintainer_dn = BookMaintainer::new(Outcome::Down);
    data.latest_up_book = None;
    data.latest_dn_book = None;
    rollover.epoch = new_epoch;
    rollover.rollovers += 1;
    let post_rollover_ms = MonotonicClock::unix_now_ms()?;
    tracker.on_window_started(&next_desc);
    jsonl.write_event(
        post_rollover_ms,
        clock.now_ns()?,
        "market_discovered",
        &next_desc,
    )?;
    let now_local = format_local_hms(post_rollover_ms);
    let old_w = format!(
        "{}-{}",
        format_local_hms(rollover.current_desc.start_ts_ms),
        format_local_hms(rollover.current_desc.expiry_ts_ms)
    );
    let new_w = format!(
        "{}-{}",
        format_local_hms(next_desc.start_ts_ms),
        format_local_hms(next_desc.expiry_ts_ms)
    );
    let win_num = rollover.rollovers + 1;
    if std::io::stdout().is_terminal() {
        println!();
    }
    println!(
        "\n  [{}] {} Window {} -> Window {} {} {} -> {} (window #{win_num})\n",
        crate::theme::current().muted(&now_local),
        crate::theme::current().badge(crate::theme::Badge::Window),
        rollover.rollovers,
        win_num,
        crate::theme::current().bar(),
        crate::theme::current().muted(&old_w),
        crate::theme::current().cyan(&new_w)
    );
    *rollover.current_desc = next_desc;
    rollover.last_rollover_attempt = None;
    Ok(())
}

pub(crate) async fn shutdown_actors(
    handles: ActorHandles,
    polybolt_enabled: bool,
) -> ((FeedStats, FeedStats, FeedStats), Option<String>) {
    if handles
        .clob_cmd
        .send(ClobWsCommand::Shutdown)
        .await
        .is_err()
    {
        eprintln!("WARN: clob_ws command channel already closed before Shutdown");
    }
    if handles
        .binance_cmd
        .send(BinanceWsCommand::Shutdown)
        .await
        .is_err()
    {
        eprintln!("WARN: binance_ws command channel already closed before Shutdown");
    }
    if handles
        .polybolt_cmd
        .send(PolyBoltWsCommand::Shutdown)
        .await
        .is_err()
        && polybolt_enabled
    {
        eprintln!("WARN: polybolt_ws command channel already closed before Shutdown");
    }

    let (clob_res, binance_res, polybolt_res) = tokio::join!(
        await_actor_stats("clob_ws", handles.clob_task, FeedId::PolymarketClob),
        await_actor_stats("binance_ws", handles.binance_task, FeedId::BinanceSpot),
        await_actor_stats("polybolt_ws", handles.polybolt_task, FeedId::PolyBolt),
    );
    let mut errors = Vec::new();
    let clob = collect_actor_result(clob_res, FeedId::PolymarketClob, &mut errors);
    let binance = collect_actor_result(binance_res, FeedId::BinanceSpot, &mut errors);
    let polybolt = collect_actor_result(polybolt_res, FeedId::PolyBolt, &mut errors);
    let combined_err = (!errors.is_empty()).then(|| errors.join("; "));
    ((clob, binance, polybolt), combined_err)
}

fn collect_actor_result(
    res: Result<FeedStats, String>,
    feed: FeedId,
    errors: &mut Vec<String>,
) -> FeedStats {
    match res {
        Ok(stats) => stats,
        Err(err) => {
            errors.push(err);
            zero_feed_stats(feed)
        }
    }
}

const fn zero_feed_stats(feed: FeedId) -> FeedStats {
    FeedStats {
        feed,
        frames_received: 0,
        events_pushed: 0,
        ring_overflows: 0,
        parse_warnings: 0,
        reconnects: 0,
        stale_timeouts: 0,
        pongs_received: 0,
        pings_replied: 0,
        health_events_dropped: 0,
        latency: None,
    }
}

async fn await_actor_stats(
    name: &str,
    handle: JoinHandle<Result<FeedStats, feeds::FeedError>>,
    _feed: FeedId,
) -> Result<FeedStats, String> {
    let joined = tokio::time::timeout(Duration::from_secs(3), handle)
        .await
        .map_err(|_| format!("{name} actor timed out during shutdown"))?
        .map_err(|e| format!("{name} actor panicked/cancelled: {e}"))?;
    joined.map_err(|e| format!("{name} exited with error: {e}"))
}

fn drain_all(
    clock: &MonotonicClock,
    rings: &mut Rings<'_>,
    data: &mut CaptureReportData,
    jsonl: &mut JsonlWriter,
    tracker: &mut WindowCaptureTracker,
) -> Result<(), Box<dyn Error>> {
    drain_poly_before_epoch(clock, rings, data, jsonl, None, tracker)?;
    drain_non_poly(clock, rings, data, jsonl, tracker)?;
    Ok(())
}

fn drain_poly_before_epoch(
    clock: &MonotonicClock,
    rings: &mut Rings<'_>,
    data: &mut CaptureReportData,
    jsonl: &mut JsonlWriter,
    before_epoch: Option<u64>,
    tracker: &mut WindowCaptureTracker,
) -> Result<(), Box<dyn Error>> {
    data.peak_poly_slots = data.peak_poly_slots.max(rings.poly_cons.slots());
    while let Ok(epoch) = rings.poly_cons.peek().map(PolyMarketEvent::epoch) {
        if before_epoch.is_some_and(|limit| epoch >= limit) {
            break;
        }
        if let Ok(ev) = rings.poly_cons.pop() {
            record_poly_event(clock, ev, data, jsonl, tracker)?;
        }
    }
    Ok(())
}

fn drain_non_poly(
    clock: &MonotonicClock,
    rings: &mut Rings<'_>,
    data: &mut CaptureReportData,
    jsonl: &mut JsonlWriter,
    tracker: &mut WindowCaptureTracker,
) -> Result<(), Box<dyn Error>> {
    data.peak_binance_slots = data.peak_binance_slots.max(rings.binance_cons.slots());
    data.peak_oracle_slots = data.peak_oracle_slots.max(rings.oracle_cons.slots());

    while let Ok(ev) = rings.binance_cons.pop() {
        record_binance_event(clock, ev, data, jsonl, tracker)?;
    }
    while let Ok(ev) = rings.oracle_cons.pop() {
        let now_ms = MonotonicClock::unix_now_ms()?;
        // PolyBolt oracle updates are captured in the JSONL but are not window market data.
        data.polybolt_events = data.polybolt_events.saturating_add(1);
        push_sample(&mut data.samples_poly, format_oracle_sample(ev));
        jsonl.write_event(now_ms, clock.now_ns()?, "polybolt_event", &ev)?;
    }
    while let Ok(ev) = rings.health_rx.try_recv() {
        let now_ms = MonotonicClock::unix_now_ms()?;
        apply_health_event(&mut data.health_counts, &ev);
        if matches!(
            ev,
            FeedHealthEvent::MarketResolved {
                feed: FeedId::PolymarketClob,
                ..
            }
        ) {
            // Feed-health transitions are not market data: only flag resolution, never count it.
            tracker.mark_market_resolved();
        }
        jsonl.write_event(now_ms, clock.now_ns()?, "feed_health", &ev)?;
    }
    Ok(())
}

fn record_poly_event(
    clock: &MonotonicClock,
    ev: PolyMarketEvent,
    data: &mut CaptureReportData,
    jsonl: &mut JsonlWriter,
    tracker: &mut WindowCaptureTracker,
) -> Result<(), Box<dyn Error>> {
    let tag = match ev {
        PolyMarketEvent::BookSnapshot {
            outcome,
            book,
            rx_mono_ns,
            exch_ts_ms,
            ..
        } => {
            data.poly_books = data.poly_books.saturating_add(1);
            sync_report_snapshot(outcome, book, rx_mono_ns, exch_ts_ms, data);
            "poly_book"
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
            data.poly_price_changes = data.poly_price_changes.saturating_add(1);
            apply_report_delta(outcome, side, price, size, rx_mono_ns, exch_ts_ms, data);
            "poly_price_change"
        }
        PolyMarketEvent::LastTrade { .. } => {
            data.poly_trades = data.poly_trades.saturating_add(1);
            "poly_trade"
        }
        PolyMarketEvent::TickSizeChange { .. } => {
            data.poly_tick_changes = data.poly_tick_changes.saturating_add(1);
            "poly_tick_size"
        }
        PolyMarketEvent::BestBidAsk { .. } => {
            data.poly_bba = data.poly_bba.saturating_add(1);
            "poly_bba"
        }
    };
    push_sample(&mut data.samples_poly, format_poly_sample(ev));
    let now_ms = MonotonicClock::unix_now_ms()?;
    tracker.on_event(now_ms);
    jsonl.write_event(now_ms, clock.now_ns()?, tag, &ev)?;
    Ok(())
}

fn sync_report_snapshot(
    outcome: Outcome,
    book: core_types::FixedBook<10>,
    rx_mono_ns: u64,
    exch_ts_ms: u64,
    data: &mut CaptureReportData,
) {
    let target = match outcome {
        Outcome::Up => (&mut data.maintainer_up, &mut data.latest_up_book),
        Outcome::Down => (&mut data.maintainer_dn, &mut data.latest_dn_book),
    };
    match target
        .0
        .apply_snapshot(book.bids_slice(), book.asks_slice(), rx_mono_ns, exch_ts_ms)
    {
        Ok(valid_book) => *target.1 = Some(valid_book),
        Err(err) => {
            eprintln!("WARN: local report snapshot sync failed for {outcome:?}: {err}");
        }
    }
}

fn apply_report_delta(
    outcome: Outcome,
    side: core_types::OrderSide,
    price: core_types::MicroUsdc,
    size: core_types::SharesMicro,
    rx_mono_ns: u64,
    exch_ts_ms: u64,
    data: &mut CaptureReportData,
) {
    let target = match outcome {
        Outcome::Up => (&mut data.maintainer_up, &mut data.latest_up_book),
        Outcome::Down => (&mut data.maintainer_dn, &mut data.latest_dn_book),
    };
    if let Err(err) = target
        .0
        .apply_delta_allow_transient_cross(side, price, size, rx_mono_ns, exch_ts_ms)
    {
        eprintln!("WARN: local report delta invalid for {outcome:?}: {err}");
        return;
    }
    if !target.0.is_crossed() {
        match target.0.top_n::<10>() {
            Ok(top) => *target.1 = Some(top),
            Err(err) => {
                eprintln!("WARN: local report top_n failed for {outcome:?}: {err}");
            }
        }
    }
}

fn record_binance_event(
    clock: &MonotonicClock,
    ev: BinanceSpotEvent,
    data: &mut CaptureReportData,
    jsonl: &mut JsonlWriter,
    tracker: &mut WindowCaptureTracker,
) -> Result<(), Box<dyn Error>> {
    match ev {
        BinanceSpotEvent::BookTicker { bid_e8, ask_e8, .. } => {
            data.binance_tickers = data.binance_tickers.saturating_add(1);
            data.latest_binance_px_e8 = Some((bid_e8.saturating_add(ask_e8)) / 2);
        }
        BinanceSpotEvent::AggTrade { price_e8, .. } => {
            data.binance_trades = data.binance_trades.saturating_add(1);
            data.latest_binance_px_e8 = Some(price_e8);
        }
    }
    push_sample(&mut data.samples_binance, format_binance_sample(ev));
    let now_ms = MonotonicClock::unix_now_ms()?;
    tracker.on_event(now_ms);
    jsonl.write_event(now_ms, clock.now_ns()?, "binance_tick", &ev)?;
    Ok(())
}

/// Resolves either `--windows <N>` (`N * interval.secs()`, `N >= 1`) or `--duration` (default `20s`).
pub(crate) fn resolve_capture_duration(
    duration: Option<&str>,
    windows: Option<u32>,
    interval: MarketInterval,
) -> Result<Duration, Box<dyn Error>> {
    if duration.is_some() && windows.is_some() {
        return Err("cannot pass both --duration and --windows together".into());
    }
    if let Some(count) = windows {
        if count == 0 {
            return Err("`--windows` must be >= 1".into());
        }
        let secs = u64::from(count)
            .checked_mul(interval.secs())
            .ok_or("`--windows` duration overflow")?;
        return Ok(Duration::from_secs(secs));
    }
    parse_duration_arg(duration.unwrap_or("20s"))
}

/// Computes remaining capture duration to align stop time past the final window's expiry boundary.
pub(crate) fn window_capture_duration(
    desc_start_ts_ms: u64,
    desc_expiry_ts_ms: u64,
    adj_now_ms: u64,
    target_windows: u32,
    interval: MarketInterval,
) -> Duration {
    let first_end_ms = desc_expiry_ts_ms.max(desc_start_ts_ms.saturating_add(interval.ms()));
    let trailing_ms = u64::from(target_windows.saturating_sub(1)).saturating_mul(interval.ms());
    let target_end_ms = first_end_ms
        .saturating_add(trailing_ms)
        .saturating_add(TRAILING_WINDOW_EXPIRY_GRACE_MS);
    Duration::from_millis(target_end_ms.saturating_sub(adj_now_ms))
}

/// Parses human duration suffixes (`20s`, `500ms`, `1m`) into `std::time::Duration`.
pub(crate) fn parse_duration_arg(raw: &str) -> Result<Duration, Box<dyn Error>> {
    let trimmed = raw.trim();
    let dur = if let Some(ms) = trimmed.strip_suffix("ms") {
        Duration::from_millis(ms.trim().parse::<u64>()?)
    } else if let Some(s) = trimmed.strip_suffix('s') {
        Duration::from_secs(s.trim().parse::<u64>()?)
    } else if let Some(m) = trimmed.strip_suffix('m') {
        Duration::from_secs(
            m.trim()
                .parse::<u64>()?
                .checked_mul(60)
                .ok_or("duration overflow")?,
        )
    } else {
        return Err(format!("expected duration like `20s`, `500ms`, or `1m`, got `{raw}`").into());
    };
    if dur.is_zero() {
        return Err("duration must be > 0".into());
    }
    Ok(dur)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn duration_arg_parses_valid_and_rejects_invalid() {
        assert_eq!(parse_duration_arg("20s").unwrap(), Duration::from_secs(20));
        assert_eq!(
            parse_duration_arg("500ms").unwrap(),
            Duration::from_millis(500)
        );
        assert_eq!(parse_duration_arg("2m").unwrap(), Duration::from_secs(120));
        assert!(parse_duration_arg("0s").is_err());
        assert!(parse_duration_arg("20h").is_err());
    }

    #[test]
    fn resolve_capture_duration_handles_windows_and_conflicts() {
        assert_eq!(
            resolve_capture_duration(None, None, MarketInterval::FiveMin).unwrap(),
            Duration::from_secs(20)
        );
        assert_eq!(
            resolve_capture_duration(Some("45s"), None, MarketInterval::FiveMin).unwrap(),
            Duration::from_secs(45)
        );
        assert_eq!(
            resolve_capture_duration(None, Some(1), MarketInterval::FiveMin).unwrap(),
            Duration::from_secs(300)
        );
        assert_eq!(
            resolve_capture_duration(None, Some(3), MarketInterval::FiveMin).unwrap(),
            Duration::from_secs(900)
        );
        assert_eq!(
            resolve_capture_duration(None, Some(1), MarketInterval::FifteenMin).unwrap(),
            Duration::from_secs(900)
        );
        assert_eq!(
            resolve_capture_duration(None, Some(4), MarketInterval::FifteenMin).unwrap(),
            Duration::from_secs(3600)
        );
        assert!(resolve_capture_duration(None, Some(0), MarketInterval::FiveMin).is_err());
        assert!(resolve_capture_duration(Some("20s"), Some(1), MarketInterval::FiveMin).is_err());
        assert!(resolve_capture_duration(None, Some(u32::MAX), MarketInterval::FiveMin).is_ok());
        assert!(resolve_capture_duration(None, Some(u32::MAX), MarketInterval::FifteenMin).is_ok());
    }

    #[test]
    fn window_capture_duration_aligns_stop_to_window_end() {
        let start_ms = 1_795_345_200_000_u64;
        assert_eq!(
            window_capture_duration(
                start_ms,
                start_ms + 300_000,
                start_ms + 500,
                1,
                MarketInterval::FiveMin
            ),
            Duration::from_millis(299_500 + TRAILING_WINDOW_EXPIRY_GRACE_MS)
        );
        assert_eq!(
            window_capture_duration(
                start_ms,
                start_ms + 300_000,
                start_ms + 1_200,
                2,
                MarketInterval::FiveMin
            ),
            Duration::from_millis(598_800 + TRAILING_WINDOW_EXPIRY_GRACE_MS)
        );
        assert_eq!(
            window_capture_duration(
                start_ms,
                start_ms + 900_000,
                start_ms + 1_500,
                2,
                MarketInterval::FifteenMin
            ),
            Duration::from_millis(1_798_500 + TRAILING_WINDOW_EXPIRY_GRACE_MS)
        );
        // If a 15m descriptor has a 960_000ms span, deadline must not stop before actual expiry.
        assert_eq!(
            window_capture_duration(
                start_ms,
                start_ms + 960_000,
                start_ms + 1_000,
                1,
                MarketInterval::FifteenMin
            ),
            Duration::from_millis(959_000 + TRAILING_WINDOW_EXPIRY_GRACE_MS)
        );
    }

    #[test]
    fn drain_non_poly_excludes_oracle_and_health_events_from_window_status() {
        let now_ms = MonotonicClock::unix_now_ms().unwrap();
        let desc = mk_desc(1, now_ms - 60_000);
        let grace = TRAILING_WINDOW_EXPIRY_GRACE_MS;

        let clock = MonotonicClock::start();
        let out = std::env::temp_dir().join(format!(
            "poly_as_feeds_non_poly_{}_{}.jsonl",
            std::process::id(),
            now_ms
        ));
        let mut jsonl = JsonlWriter::create(&out).unwrap();
        let mut data = CaptureReportData::new("disabled".to_string());

        let (_poly_prod, mut poly_cons) = RingBuffer::<PolyMarketEvent>::new(16);
        let (mut binance_prod, mut binance_cons) = RingBuffer::<BinanceSpotEvent>::new(16);
        let (mut oracle_prod, mut oracle_cons) = RingBuffer::<OracleTwapEvent>::new(16);
        let (health_tx, mut health_rx) = mpsc::channel::<FeedHealthEvent>(8);

        let oracle = OracleTwapEvent::ChainlinkSpot {
            spot_e8: 9_000_000_000_000,
            seq: 1,
            dropped: 0,
            exch_ts_ms: now_ms,
            rx_mono_ns: 0,
        };
        oracle_prod.push(oracle).unwrap();
        oracle_prod.push(oracle).unwrap();
        health_tx
            .try_send(FeedHealthEvent::Connected {
                feed: FeedId::PolymarketClob,
                ts_unix_ms: now_ms,
                mono_ns: 0,
            })
            .unwrap();
        health_tx
            .try_send(FeedHealthEvent::MarketResolved {
                feed: FeedId::PolymarketClob,
                ts_unix_ms: now_ms,
                mono_ns: 0,
            })
            .unwrap();
        // One real market-data message (Binance spot tick) does belong to the window.
        binance_prod
            .push(BinanceSpotEvent::BookTicker {
                bid_e8: 9_000_000_000_000,
                ask_e8: 9_000_000_100_000,
                bid_qty_e8: 1,
                ask_qty_e8: 1,
                update_id: 1,
                rx_mono_ns: 0,
            })
            .unwrap();

        let mut tracker = WindowCaptureTracker::new(Some(1), grace);
        tracker.on_window_started(&desc);
        {
            let mut rings = Rings {
                poly_cons: &mut poly_cons,
                binance_cons: &mut binance_cons,
                oracle_cons: &mut oracle_cons,
                health_rx: &mut health_rx,
            };
            drain_non_poly(&clock, &mut rings, &mut data, &mut jsonl, &mut tracker).unwrap();
        }

        assert_eq!(data.polybolt_events, 2);
        assert_eq!(data.binance_tickers, 1);
        let window = tracker.windows.last().unwrap();
        assert_eq!(
            window.events_count, 1,
            "oracle updates and feed-health transitions must not inflate window event counts"
        );
        assert_eq!(window.post_expiry_events, 0);
        assert!(window.market_resolved_seen);
        assert!(
            window.last_event_ts_ms.is_some_and(|ts| ts >= now_ms),
            "last event timestamp must come from the Binance tick, not the oracle/health stream"
        );

        // Polymarket market data is still counted, and still advances the timestamp.
        record_poly_event(
            &clock,
            PolyMarketEvent::LastTrade {
                outcome: Outcome::Up,
                side: core_types::OrderSide::Sell,
                price: core_types::MicroUsdc(480_000),
                size: core_types::SharesMicro(5_000_000),
                rx_mono_ns: 0,
                exch_ts_ms: now_ms,
                epoch: 1,
            },
            &mut data,
            &mut jsonl,
            &mut tracker,
        )
        .unwrap();
        assert_eq!(data.poly_trades, 1);
        assert_eq!(tracker.windows.last().unwrap().events_count, 2);

        let _ = std::fs::remove_file(&out);
    }

    fn mk_desc(idx: u64, start_ms: u64) -> MarketDescriptor {
        MarketDescriptor {
            condition_id: format!("cond_{idx}"),
            slug: format!("btc-updown-5m-{start_ms}"),
            question: format!("BTC 5m #{idx}"),
            version: core_types::ProtocolVersion::PolyV2,
            neg_risk: false,
            asset_id_up: format!("up_{idx}"),
            asset_id_dn: format!("dn_{idx}"),
            tick_size_micro: core_types::MicroUsdc(10_000),
            min_order_size_micro: core_types::SharesMicro(5_000_000),
            taker_delay_ms: 50,
            fee_schedule: core_types::FeeSchedule::btc_5m_default(),
            start_ts_ms: start_ms,
            expiry_ts_ms: start_ms + 300_000,
            strike_price_usd: None,
        }
    }

    #[test]
    fn window_capture_tracker_covers_complete_delayed_missing_multi_shutdown_interrupt_and_boundary()
     {
        let t0 = 1_795_345_200_000_u64;
        let grace = 1_500_u64;

        // 1. Normal complete window + delayed final events inside grace
        let d1 = mk_desc(1, t0);
        let mut tr = WindowCaptureTracker::new(Some(1), grace);
        tr.on_window_started(&d1);
        tr.on_event(t0 + 100);
        tr.on_event(d1.expiry_ts_ms + 400);
        let summary_ok = tr.finalize(
            d1.expiry_ts_ms + grace,
            CaptureShutdownReason::CompletedRequestedWindows,
        );
        assert_eq!(summary_ok.requested_windows, Some(1));
        assert_eq!(summary_ok.completed_windows, 1);
        assert_eq!(summary_ok.incomplete_windows, 0);
        assert!(summary_ok.windows[0].complete);
        assert!(summary_ok.windows[0].reached_expiry);
        assert_eq!(summary_ok.windows[0].post_expiry_events, 1);

        // 2. Exact expiry boundary (expiry - 1 vs expiry vs expiry + grace)
        let mut boundary = WindowCaptureTracker::new(Some(1), grace);
        boundary.on_window_started(&d1);
        assert!(!boundary.should_stop_on_windows_target(d1.expiry_ts_ms - 1));
        assert!(!boundary.should_stop_on_windows_target(d1.expiry_ts_ms));
        let pre_expiry =
            boundary.finalize(d1.expiry_ts_ms - 1, CaptureShutdownReason::DurationElapsed);
        assert!(!pre_expiry.windows[0].reached_expiry);
        assert!(!pre_expiry.windows[0].complete);
        assert!(boundary.should_stop_on_windows_target(d1.expiry_ts_ms + grace));

        // 3. Missing events near expiry: last event 10s early, still completes past expiry + grace
        let mut missing = WindowCaptureTracker::new(Some(1), grace);
        missing.on_window_started(&d1);
        missing.on_event(d1.expiry_ts_ms - 10_000);
        let missing_sum = missing.finalize(
            d1.expiry_ts_ms + grace,
            CaptureShutdownReason::CompletedRequestedWindows,
        );
        assert!(missing_sum.windows[0].complete);
        assert_eq!(
            missing_sum.windows[0].last_event_ts_ms,
            Some(d1.expiry_ts_ms - 10_000)
        );
        assert_eq!(missing_sum.windows[0].post_expiry_events, 0);

        // 4. Multiple trailing windows (--windows 3)
        let d2 = mk_desc(2, t0 + 300_000);
        let d3 = mk_desc(3, t0 + 600_000);
        let mut multi = WindowCaptureTracker::new(Some(3), grace);
        multi.on_window_started(&d1);
        assert!(multi.can_rollover(d1.expiry_ts_ms));
        multi.on_window_started(&d2);
        assert!(multi.can_rollover(d2.expiry_ts_ms));
        multi.on_window_started(&d3);
        assert!(!multi.can_rollover(d3.expiry_ts_ms));
        assert!(!multi.should_stop_on_windows_target(d3.expiry_ts_ms - 10));
        assert!(multi.should_stop_on_windows_target(d3.expiry_ts_ms + grace));
        let multi_sum = multi.finalize(
            d3.expiry_ts_ms + grace,
            CaptureShutdownReason::CompletedRequestedWindows,
        );
        assert_eq!(multi_sum.requested_windows, Some(3));
        assert_eq!(multi_sum.observed_windows, 3);
        assert_eq!(multi_sum.completed_windows, 3);
        assert_eq!(multi_sum.incomplete_windows, 0);

        // 5. Graceful shutdown before expiry vs interrupted capture mid-window
        let mut shut = WindowCaptureTracker::new(Some(2), grace);
        shut.on_window_started(&d1);
        shut.on_window_started(&d2);
        let shut_sum = shut.finalize(
            d2.start_ts_ms + 10_000,
            CaptureShutdownReason::GracefulShutdown,
        );
        assert_eq!(shut_sum.completed_windows, 1);
        assert_eq!(shut_sum.incomplete_windows, 1);
        assert_eq!(
            shut_sum.windows[1].truncation_reason.as_deref(),
            Some("graceful_shutdown_before_expiry")
        );

        let intr_sum = shut.finalize(d2.start_ts_ms + 10_000, CaptureShutdownReason::Interrupted);
        assert_eq!(intr_sum.completed_windows, 1);
        assert_eq!(intr_sum.incomplete_windows, 1);
        assert_eq!(
            intr_sum.windows[1].truncation_reason.as_deref(),
            Some("interrupted_before_expiry")
        );
    }
}
