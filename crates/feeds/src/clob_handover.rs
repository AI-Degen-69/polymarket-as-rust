use std::borrow::Cow;
use std::collections::VecDeque;
use std::time::{Duration, Instant};

use core_types::{MicroUsdc, OrderSide, Outcome, SharesMicro};
use serde::Deserialize;

use crate::events::PolyMarketEvent;
use crate::parse::{de_opt_lenient_epoch, de_opt_lenient_u64};

pub(crate) const MAX_STANDBY_BUFFER_FRAMES: usize = 32_768;
pub(crate) const MAX_OVERLAP_WAIT: Duration = Duration::from_secs(6);
pub(crate) const STANDBY_MAX_AGE: Duration = Duration::from_secs(25);
pub(crate) const STANDBY_ROTATE_AGE: Duration = Duration::from_secs(15);
pub(crate) const ACTIVE_PREWARM_AGE: Duration = Duration::from_secs(5);
pub(crate) const ACTIVE_MAX_CONN_AGE: Duration = Duration::from_secs(12);
pub(crate) const HANDOVER_COOLDOWN: Duration = Duration::from_millis(500);
pub(crate) const STANDBY_SPAWN_FRAMES: u64 = 1;
pub(crate) const ACTIVE_PREWARM_FRAMES: u64 = 800;
pub(crate) const ACTIVE_ROTATE_FRAMES: u64 = 2_400;
pub(crate) const ACTIVE_ROTATE_BYTES: u64 = 1_800_000;
pub(crate) const STANDBY_AHEAD_SEQS: u64 = 25;
pub(crate) const STANDBY_BEHIND_SEQS: u64 = 2_000;
pub(crate) const STANDBY_BEHIND_SUSTAIN: Duration = Duration::from_millis(1_000);
pub(crate) const DEGRADED_SNAPSHOT_AHEAD_SEQS: u64 = 1_500;
pub(crate) const DEGRADED_SNAPSHOT_SUSTAIN: Duration = Duration::from_millis(1_200);

/// Monotonic `(epoch, seq)` cursor for a sequenced Polymarket CLOB market stream.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct SeqCursor {
    pub epoch: String,
    pub seq: u64,
}

impl SeqCursor {
    /// Advances the cursor when `epoch` changes or `seq` increases monotonically.
    pub(crate) fn observe(&mut self, epoch: &str, seq: u64) {
        if self.epoch != epoch {
            self.epoch.clear();
            self.epoch.push_str(epoch);
            self.seq = seq;
        } else if seq > self.seq {
            self.seq = seq;
        }
    }

    /// Returns `true` once the active stream has reached or passed `standby_first`
    /// (contiguous overlap: `active.seq + 1 >= standby_first.seq` within the same `epoch`).
    pub(crate) fn reaches_standby_start(&self, standby_first: &Self) -> bool {
        self.epoch == standby_first.epoch && self.seq.saturating_add(1) >= standby_first.seq
    }
}

/// Clock-skew-immune monotonic queue-lag detector.
///
/// Tracks the minimum observed `(local_rx_ms - exch_ts_ms)` baseline for the active
/// connection and triggers when relative queue lag stays at or above `threshold` for `sustain`.
#[derive(Debug, Default)]
pub(crate) struct QueueLagTracker {
    min_delta_ms: Option<i64>,
    over_since: Option<Instant>,
}

impl QueueLagTracker {
    /// Resets baseline and sustain state (called on connect, reconnect, rollover, and handover).
    pub(crate) fn reset(&mut self) {
        self.min_delta_ms = None;
        self.over_since = None;
    }

    /// Records one `(rx_mono_ns, exch_ts_ms)` observation and returns `true` when sustained lag trips.
    pub(crate) fn observe(
        &mut self,
        rx_mono_ns: u64,
        exch_ts_ms: u64,
        now: Instant,
        threshold: Duration,
        sustain: Duration,
    ) -> bool {
        if exch_ts_ms == 0 || threshold.is_zero() {
            return false;
        }
        let local_ms = i64::try_from(rx_mono_ns / 1_000_000).unwrap_or(i64::MAX);
        let exch_ms = i64::try_from(exch_ts_ms).unwrap_or(i64::MAX);
        let delta = local_ms.saturating_sub(exch_ms);
        let min_d = self.min_delta_ms.map_or(delta, |m| m.min(delta));
        self.min_delta_ms = Some(min_d);
        let lag_ms = u64::try_from(delta.saturating_sub(min_d)).unwrap_or(0);
        let thresh_ms = u64::try_from(threshold.as_millis()).unwrap_or(u64::MAX);
        if lag_ms >= thresh_ms {
            let since = *self.over_since.get_or_insert(now);
            now.saturating_duration_since(since) >= sustain
        } else {
            self.over_since = None;
            false
        }
    }
}

/// Raw JSON text frame buffered from a standby WebSocket prior to cutover.
#[derive(Debug, Clone)]
pub(crate) struct BufferedStandbyFrame {
    pub text: String,
    /// Publisher epoch of this frame (or of the standby cursor when an unsequenced frame arrived).
    pub epoch: Option<String>,
    /// Highest `seq` in this frame if sequenced (`price_change` or sequenced `book`).
    pub max_seq: Option<u64>,
    /// Standby's `latest_seq.seq` at the moment an unsequenced frame arrived (`None` before any sequenced frame).
    pub unseq_floor: Option<u64>,
    /// Whether this frame contains an initial/periodic `book` snapshot for `Up`.
    pub has_up_book: bool,
    /// Whether this frame contains an initial/periodic `book` snapshot for `Down`.
    pub has_dn_book: bool,
    /// Exchange timestamp of the `Up` book snapshot in this frame, if present.
    pub up_book_ts_ms: Option<u64>,
    /// Exchange timestamp of the `Down` book snapshot in this frame, if present.
    pub dn_book_ts_ms: Option<u64>,
}

impl BufferedStandbyFrame {
    /// Returns `true` when this frame is already covered by `active` and can be evicted safely.
    pub(crate) fn is_obsolete(&self, active: &SeqCursor, overlapped: bool) -> bool {
        if let (Some(ep), Some(max_s)) = (&self.epoch, self.max_seq) {
            return ep == &active.epoch && max_s <= active.seq;
        }
        if !overlapped {
            return false;
        }
        let Some(floor) = self.unseq_floor else {
            // Arrived before any sequenced frame on standby (e.g. initial subscribe `book`).
            return true;
        };
        match &self.epoch {
            Some(ep) => ep == &active.epoch && floor < active.seq,
            None => false,
        }
    }
}

/// Returns the start index of the shortest suffix that holds a complete `(Up, Down)` book pair.
///
/// The suffix starts at `min(latest_up_idx, latest_dn_idx)` so replay restores both books from
/// their newest snapshots and applies only the deltas that follow them.
pub(crate) fn latest_snapshot_pair_start(
    buffered: &VecDeque<BufferedStandbyFrame>,
) -> Option<usize> {
    let up_idx = buffered.iter().rposition(|f| f.has_up_book)?;
    let dn_idx = buffered.iter().rposition(|f| f.has_dn_book)?;
    Some(up_idx.min(dn_idx))
}

/// Returns the newest complete `(Up, Down)` snapshot pair start only when both snapshots
/// carry exchange timestamps at least as new as `active_last_exch_ts_ms`.
///
/// Without that freshness evidence, replay could replace newer active books with older
/// standby snapshots while the feed remains `Ready`.
pub(crate) fn current_snapshot_pair_start(
    buffered: &VecDeque<BufferedStandbyFrame>,
    active_last_exch_ts_ms: Option<u64>,
) -> Option<usize> {
    let start_idx = latest_snapshot_pair_start(buffered)?;
    if let Some(active_ts) = active_last_exch_ts_ms {
        let up_idx = buffered.iter().rposition(|f| f.has_up_book)?;
        let dn_idx = buffered.iter().rposition(|f| f.has_dn_book)?;
        let up_ts = buffered.get(up_idx)?.up_book_ts_ms?;
        let dn_ts = buffered.get(dn_idx)?.dn_book_ts_ms?;
        if up_ts < active_ts || dn_ts < active_ts {
            return None;
        }
    }
    Some(start_idx)
}

/// Sequenced `(epoch, min_seq..=max_seq)` span extracted from a standby WS text frame.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct FrameSeqSpan {
    pub epoch: String,
    pub min_seq: u64,
    pub max_seq: u64,
    pub is_price_change: bool,
}

/// Sequence span and snapshot-book flags extracted from a standby WS text frame.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub(crate) struct StandbyFrameMeta {
    pub span: Option<FrameSeqSpan>,
    pub has_up_book: bool,
    pub has_dn_book: bool,
    pub up_book_ts_ms: Option<u64>,
    pub dn_book_ts_ms: Option<u64>,
}

#[derive(Deserialize)]
#[serde(tag = "event_type")]
enum StandbySeqProbe<'a> {
    #[serde(rename = "price_change")]
    PriceChange {
        #[serde(default, borrow)]
        price_changes: Vec<StandbySeqItem<'a>>,
    },
    #[serde(rename = "book")]
    Book {
        #[serde(default, borrow, deserialize_with = "de_opt_lenient_epoch")]
        asset_id: Option<Cow<'a, str>>,
        #[serde(default, deserialize_with = "de_opt_lenient_u64")]
        timestamp: Option<u64>,
        #[serde(default, borrow, deserialize_with = "de_opt_lenient_epoch")]
        epoch: Option<Cow<'a, str>>,
        #[serde(default, deserialize_with = "de_opt_lenient_u64")]
        seq: Option<u64>,
    },
    #[serde(other)]
    Other,
}

#[derive(Deserialize)]
struct StandbySeqItem<'a> {
    #[serde(default, borrow, deserialize_with = "de_opt_lenient_epoch")]
    asset_id: Option<Cow<'a, str>>,
    #[serde(default, borrow, deserialize_with = "de_opt_lenient_epoch")]
    epoch: Option<Cow<'a, str>>,
    #[serde(default, deserialize_with = "de_opt_lenient_u64")]
    seq: Option<u64>,
}

fn probe_asset_matches(asset_id: Option<&str>, up_id: &str, dn_id: &str) -> bool {
    if up_id.is_empty() && dn_id.is_empty() {
        return true;
    }
    let Some(id) = asset_id.map(str::trim) else {
        return false;
    };
    !id.is_empty() && (id == up_id || id == dn_id)
}

fn probe_snapshot_outcome(asset_id: Option<&str>, up_id: &str, dn_id: &str) -> Option<Outcome> {
    let id = asset_id?.trim();
    if !up_id.is_empty() && id == up_id {
        Some(Outcome::Up)
    } else if !dn_id.is_empty() && id == dn_id {
        Some(Outcome::Down)
    } else {
        None
    }
}

fn merge_seq_span(
    acc: &mut Option<FrameSeqSpan>,
    epoch: Option<&str>,
    seq: Option<u64>,
    is_price_change: bool,
) {
    let (Some(ep), Some(s)) = (epoch, seq) else {
        return;
    };
    let trimmed = ep.trim();
    if trimmed.is_empty() {
        return;
    }
    match acc {
        Some(cur) if cur.epoch == trimmed => {
            cur.min_seq = cur.min_seq.min(s);
            cur.max_seq = cur.max_seq.max(s);
            cur.is_price_change |= is_price_change;
        }
        _ => {
            *acc = Some(FrameSeqSpan {
                epoch: trimmed.to_string(),
                min_seq: s,
                max_seq: s,
                is_price_change,
            });
        }
    }
}

fn inspect_probe_meta(
    probe: &StandbySeqProbe<'_>,
    up_id: &str,
    dn_id: &str,
    meta: &mut StandbyFrameMeta,
) {
    match probe {
        StandbySeqProbe::PriceChange { price_changes } => {
            for item in price_changes {
                if !probe_asset_matches(item.asset_id.as_deref(), up_id, dn_id) {
                    continue;
                }
                merge_seq_span(&mut meta.span, item.epoch.as_deref(), item.seq, true);
            }
        }
        StandbySeqProbe::Book {
            asset_id,
            timestamp,
            epoch,
            seq,
        } => {
            if !probe_asset_matches(asset_id.as_deref(), up_id, dn_id) {
                return;
            }
            merge_seq_span(&mut meta.span, epoch.as_deref(), *seq, false);
            match probe_snapshot_outcome(asset_id.as_deref(), up_id, dn_id) {
                Some(Outcome::Up) => {
                    meta.has_up_book = true;
                    if timestamp.is_some() {
                        meta.up_book_ts_ms = *timestamp;
                    }
                }
                Some(Outcome::Down) => {
                    meta.has_dn_book = true;
                    if timestamp.is_some() {
                        meta.dn_book_ts_ms = *timestamp;
                    }
                }
                None => {}
            }
        }
        StandbySeqProbe::Other => {}
    }
}

/// Extracts `(span, has_up_book, has_dn_book)` from a standby WS text frame in one pass.
pub(crate) fn extract_frame_meta(text: &str, up_id: &str, dn_id: &str) -> StandbyFrameMeta {
    let trimmed = text.trim();
    let mut meta = StandbyFrameMeta::default();
    if trimmed.starts_with('{') {
        if let Ok(probe) = serde_json::from_str::<StandbySeqProbe<'_>>(trimmed) {
            inspect_probe_meta(&probe, up_id, dn_id, &mut meta);
        }
        return meta;
    }
    if trimmed.starts_with('[')
        && let Ok(probes) = serde_json::from_str::<Vec<StandbySeqProbe<'_>>>(trimmed)
    {
        for probe in &probes {
            inspect_probe_meta(probe, up_id, dn_id, &mut meta);
        }
    }
    meta
}

/// Extracts the sequenced `(epoch, min_seq, max_seq)` span from a standby WS text frame.
///
/// Handles both `{...}` objects and `[...]` arrays, inspecting `price_change` and sequenced `book` frames.
#[cfg_attr(not(test), allow(dead_code))]
pub(crate) fn extract_frame_seq_span(text: &str) -> Option<FrameSeqSpan> {
    extract_frame_meta(text, "", "").span
}

const MAX_BOUNDARY_UNSEQ: usize = 64;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum BoundaryUnseqKey {
    LastTrade {
        outcome: Outcome,
        side: OrderSide,
        price: MicroUsdc,
        size: SharesMicro,
        exch_ts_ms: u64,
    },
    TickSizeChange {
        outcome: Outcome,
        new_tick_micro: MicroUsdc,
        exch_ts_ms: u64,
    },
    BestBidAsk {
        outcome: Outcome,
        best_bid: Option<MicroUsdc>,
        best_ask: Option<MicroUsdc>,
        exch_ts_ms: u64,
    },
}

impl BoundaryUnseqKey {
    pub(crate) fn from_event(ev: &PolyMarketEvent) -> Option<Self> {
        match *ev {
            PolyMarketEvent::LastTrade {
                outcome,
                side,
                price,
                size,
                exch_ts_ms,
                ..
            } => Some(Self::LastTrade {
                outcome,
                side,
                price,
                size,
                exch_ts_ms,
            }),
            PolyMarketEvent::TickSizeChange {
                outcome,
                new_tick_micro,
                exch_ts_ms,
                ..
            } => Some(Self::TickSizeChange {
                outcome,
                new_tick_micro,
                exch_ts_ms,
            }),
            PolyMarketEvent::BestBidAsk {
                outcome,
                best_bid,
                best_ask,
                exch_ts_ms,
                ..
            } => Some(Self::BestBidAsk {
                outcome,
                best_bid,
                best_ask,
                exch_ts_ms,
            }),
            PolyMarketEvent::BookSnapshot { .. } | PolyMarketEvent::PriceChange { .. } => None,
        }
    }
}

/// Bounded log of unsequenced events emitted on the active stream since the last `seq` advance.
///
/// Used during handover replay to suppress duplicate boundary trades/BBAs already emitted by
/// the active socket while preserving any unsequenced event that only the standby socket saw.
#[derive(Debug, Default)]
pub(crate) struct BoundaryUnseqLog {
    entries: Vec<BoundaryUnseqKey>,
}

impl BoundaryUnseqLog {
    pub(crate) fn clear(&mut self) {
        self.entries.clear();
    }

    pub(crate) fn record(&mut self, ev: &PolyMarketEvent) {
        if let Some(key) = BoundaryUnseqKey::from_event(ev) {
            if self.entries.len() >= MAX_BOUNDARY_UNSEQ {
                self.entries.remove(0);
            }
            self.entries.push(key);
        }
    }

    pub(crate) fn consume_if_seen(&mut self, ev: &PolyMarketEvent) -> bool {
        let Some(key) = BoundaryUnseqKey::from_event(ev) else {
            return false;
        };
        if let Some(pos) = self.entries.iter().position(|e| *e == key) {
            self.entries.remove(pos);
            true
        } else {
            false
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn queue_lag_tracker_ignores_constant_clock_skew_and_trips_after_sustain() {
        let mut tracker = QueueLagTracker::default();
        let t0 = Instant::now();
        let thresh = Duration::from_millis(200);
        let sustain = Duration::from_millis(150);

        // Constant -5_000ms clock skew between local mono_ms and exch_ts_ms -> 0 lag.
        assert!(!tracker.observe(100_000_000_000, 105_000, t0, thresh, sustain));
        assert!(!tracker.observe(100_100_000_000, 105_100, t0, thresh, sustain));

        // Lag jumps by +250ms relative to baseline, but sustain (150ms) has not elapsed yet.
        assert!(!tracker.observe(
            100_350_000_000,
            105_100,
            t0 + Duration::from_millis(50),
            thresh,
            sustain
        ));
        // Still below sustain at +199ms.
        assert!(!tracker.observe(
            100_400_000_000,
            105_100,
            t0 + Duration::from_millis(199),
            thresh,
            sustain
        ));
        // Trips at +200ms (150ms after first breach at +50ms).
        assert!(tracker.observe(
            100_450_000_000,
            105_100,
            t0 + Duration::from_millis(200),
            thresh,
            sustain
        ));

        // Reset clears baseline and over_since.
        tracker.reset();
        assert!(!tracker.observe(
            100_500_000_000,
            105_500,
            t0 + Duration::from_millis(250),
            thresh,
            sustain
        ));
    }

    #[test]
    fn seq_cursor_advances_and_checks_standby_overlap() {
        let mut cur = SeqCursor {
            epoch: "ep1".to_string(),
            seq: 10,
        };
        cur.observe("ep1", 9);
        assert_eq!(cur.seq, 10);
        cur.observe("ep1", 12);
        assert_eq!(cur.seq, 12);

        let sb_future = SeqCursor {
            epoch: "ep1".to_string(),
            seq: 14,
        };
        assert!(!cur.reaches_standby_start(&sb_future));

        let sb_contiguous = SeqCursor {
            epoch: "ep1".to_string(),
            seq: 13,
        };
        assert!(cur.reaches_standby_start(&sb_contiguous));

        let sb_other_epoch = SeqCursor {
            epoch: "ep2".to_string(),
            seq: 1,
        };
        assert!(!cur.reaches_standby_start(&sb_other_epoch));

        cur.observe("ep2", 1);
        assert_eq!(cur.epoch, "ep2");
        assert_eq!(cur.seq, 1);
    }

    #[test]
    fn extract_frame_seq_span_handles_variants() {
        assert!(extract_frame_seq_span("PONG").is_none());
        assert!(extract_frame_seq_span(r#"{"event_type":"book"}"#).is_none());
        assert_eq!(
            extract_frame_seq_span(r#"{"event_type":"book","epoch":"e1","seq":10}"#),
            Some(FrameSeqSpan {
                epoch: "e1".to_string(),
                min_seq: 10,
                max_seq: 10,
                is_price_change: false,
            })
        );

        let pc_num = r#"{"event_type":"price_change","timestamp":"1000","price_changes":[{"asset_id":"A","price":"0.5","size":"1","side":"BUY","epoch":"ep-1","seq":42},{"asset_id":"B","price":"0.5","size":"1","side":"SELL","epoch":"ep-1","seq":43}]}"#;
        assert_eq!(
            extract_frame_seq_span(pc_num),
            Some(FrameSeqSpan {
                epoch: "ep-1".to_string(),
                min_seq: 42,
                max_seq: 43,
                is_price_change: true,
            })
        );

        let pc_str_arr = r#"[{"event_type":"book"},{"event_type":"price_change","price_changes":[{"epoch":"ep-2","seq":"99"}]}]"#;
        assert_eq!(
            extract_frame_seq_span(pc_str_arr),
            Some(FrameSeqSpan {
                epoch: "ep-2".to_string(),
                min_seq: 99,
                max_seq: 99,
                is_price_change: true,
            })
        );
    }

    #[test]
    fn extract_frame_meta_filters_assets_and_captures_snapshot_timestamps() {
        let pc = r#"{"event_type":"price_change","price_changes":[{"asset_id":" UP1 ","epoch":"ep1","seq":5},{"asset_id":"OTHER","epoch":"ep1","seq":2000}]}"#;
        let meta = extract_frame_meta(pc, "UP1", "DN1");
        assert_eq!(meta.span.as_ref().map(|s| s.max_seq), Some(5));

        let book_dn = r#"{"event_type":"book","asset_id":" DN1 ","timestamp":"1782753350020","epoch":"ep1","seq":7}"#;
        let meta = extract_frame_meta(book_dn, "UP1", "DN1");
        assert!(meta.has_dn_book);
        assert!(!meta.has_up_book);
        assert_eq!(meta.dn_book_ts_ms, Some(1_782_753_350_020));
        assert_eq!(meta.span.as_ref().map(|s| s.max_seq), Some(7));

        let unrelated = r#"{"event_type":"book","asset_id":"OTHER","timestamp":"1782753350020","epoch":"ep1","seq":2000}"#;
        let meta = extract_frame_meta(unrelated, "UP1", "DN1");
        assert!(meta.span.is_none());
        assert!(!meta.has_up_book);
        assert!(!meta.has_dn_book);
    }

    #[test]
    fn buffered_standby_frame_eviction_preserves_boundary_unsequenced_events() {
        let active = SeqCursor {
            epoch: "ep1".to_string(),
            seq: 100,
        };

        let pre_seq_book = BufferedStandbyFrame {
            text: "{}".to_string(),
            epoch: None,
            max_seq: None,
            unseq_floor: None,
            has_up_book: false,
            has_dn_book: false,
            up_book_ts_ms: None,
            dn_book_ts_ms: None,
        };
        assert!(!pre_seq_book.is_obsolete(&active, false));
        assert!(pre_seq_book.is_obsolete(&active, true));

        let old_trade = BufferedStandbyFrame {
            text: "{}".to_string(),
            epoch: Some("ep1".to_string()),
            max_seq: None,
            unseq_floor: Some(99),
            has_up_book: false,
            has_dn_book: false,
            up_book_ts_ms: None,
            dn_book_ts_ms: None,
        };
        assert!(old_trade.is_obsolete(&active, true));

        // Trade arriving right after seq=100 on standby has unseq_floor == active.seq -> MUST NOT be evicted!
        let boundary_trade = BufferedStandbyFrame {
            text: "{}".to_string(),
            epoch: Some("ep1".to_string()),
            max_seq: None,
            unseq_floor: Some(100),
            has_up_book: false,
            has_dn_book: false,
            up_book_ts_ms: None,
            dn_book_ts_ms: None,
        };
        assert!(!boundary_trade.is_obsolete(&active, true));

        let old_pc = BufferedStandbyFrame {
            text: "{}".to_string(),
            epoch: Some("ep1".to_string()),
            max_seq: Some(100),
            unseq_floor: None,
            has_up_book: false,
            has_dn_book: false,
            up_book_ts_ms: None,
            dn_book_ts_ms: None,
        };
        assert!(old_pc.is_obsolete(&active, false));

        let spanning_pc = BufferedStandbyFrame {
            text: "{}".to_string(),
            epoch: Some("ep1".to_string()),
            max_seq: Some(101),
            unseq_floor: None,
            has_up_book: false,
            has_dn_book: false,
            up_book_ts_ms: None,
            dn_book_ts_ms: None,
        };
        assert!(!spanning_pc.is_obsolete(&active, true));
    }
}
