//! Shared fresh 5-minute window alignment gate for live capture and trading commands.

use std::error::Error;
use std::io::{IsTerminal, Write};
use std::time::Duration;

use chrono::{DateTime, Local, Utc};
use core_types::{ClockOffsetEstimator, EngineConfig, MarketDescriptor, MonotonicClock};
use feeds::{ClockSyncReport, GammaDiscoveryClient, MarketInterval};

use crate::theme::{self, Badge, Theme};

/// Duration of one Polymarket 5-minute BTC epoch in milliseconds.
#[cfg(test)]
pub(crate) const WINDOW_MS: u64 = MarketInterval::FiveMin.ms();

/// Grace period after a 5-minute UTC boundary where a session is still considered fresh (`<= 1s`).
pub(crate) const FRESH_WINDOW_GRACE_MS: u64 = 1_000;

/// Maximum Gamma discovery retries right after a fresh boundary (20 x 500ms = 10s).
const GAMMA_BOUNDARY_RETRY_ATTEMPTS: usize = 20;
const GAMMA_BOUNDARY_RETRY_INTERVAL: Duration = Duration::from_millis(500);

/// Decision computed from `adjusted_now_ms` and `--allow-mid-window`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum WindowGatePlan {
    ProceedImmediately {
        current_window_start_ms: u64,
    },
    WaitUntil {
        elapsed_in_window_ms: u64,
        wait_ms: u64,
        next_window_start_ms: u64,
    },
}

/// Outcome of waiting for and discovering a fresh 5-minute market.
pub(crate) enum GateOutcome<T> {
    Ready(T),
    Cancelled,
}

/// Discovery artifacts returned once the fresh window opens and Gamma serves its market.
pub(crate) struct FreshWindowDiscovery {
    pub(crate) discovery: GammaDiscoveryClient,
    pub(crate) offset_est: ClockOffsetEstimator,
    pub(crate) sync_report: ClockSyncReport,
    pub(crate) desc: MarketDescriptor,
}

/// Computes whether the caller should start immediately or wait until the next interval UTC boundary.
pub(crate) fn plan_fresh_window_gate_for(
    adjusted_now_ms: u64,
    allow_mid_window: bool,
    interval: MarketInterval,
) -> WindowGatePlan {
    let window_ms = interval.ms();
    let current_window_start_ms = (adjusted_now_ms / window_ms).saturating_mul(window_ms);
    let elapsed_in_window_ms = adjusted_now_ms % window_ms;
    if allow_mid_window || elapsed_in_window_ms <= FRESH_WINDOW_GRACE_MS {
        return WindowGatePlan::ProceedImmediately {
            current_window_start_ms,
        };
    }
    let next_window_start_ms = ((adjusted_now_ms / window_ms) + 1).saturating_mul(window_ms);
    let wait_ms = next_window_start_ms.saturating_sub(adjusted_now_ms);
    WindowGatePlan::WaitUntil {
        elapsed_in_window_ms,
        wait_ms,
        next_window_start_ms,
    }
}

/// Computes whether the caller should start immediately or wait until the next 300s UTC boundary.
#[cfg(test)]
pub(crate) fn plan_fresh_window_gate(
    adjusted_now_ms: u64,
    allow_mid_window: bool,
) -> WindowGatePlan {
    plan_fresh_window_gate_for(adjusted_now_ms, allow_mid_window, MarketInterval::FiveMin)
}

/// Returns `true` when `desc` belongs to the target window (`start_ts_ms >= min_window_start_ms`).
pub(crate) fn descriptor_matches_window(desc: &MarketDescriptor, min_window_start_ms: u64) -> bool {
    desc.start_ts_ms >= min_window_start_ms
}

/// Formats a Unix millisecond timestamp as `HH:MM:SSZ` UTC for status messages.
pub(crate) fn format_utc_hms(unix_ms: u64) -> String {
    i64::try_from(unix_ms)
        .ok()
        .and_then(DateTime::<Utc>::from_timestamp_millis)
        .map_or_else(
            || format!("{unix_ms}ms"),
            |dt| dt.format("%H:%M:%SZ").to_string(),
        )
}

/// Formats a Unix millisecond timestamp as `HH:MM:SS` in local time.
pub(crate) fn format_local_hms(unix_ms: u64) -> String {
    i64::try_from(unix_ms)
        .ok()
        .and_then(DateTime::<Utc>::from_timestamp_millis)
        .map_or_else(
            || format!("{unix_ms}ms"),
            |dt| {
                let local = dt.with_timezone(&Local);
                local.format("%H:%M:%S").to_string()
            },
        )
}

/// Formats a Unix millisecond timestamp as `YYYY-MM-DD HH:MM:SS (HH:MM:SSZ UTC)` in local time.
pub(crate) fn format_local_datetime(unix_ms: u64) -> String {
    i64::try_from(unix_ms)
        .ok()
        .and_then(DateTime::<Utc>::from_timestamp_millis)
        .map_or_else(
            || format!("{unix_ms}ms"),
            |dt| {
                let local = dt.with_timezone(&Local);
                let utc_hms = dt.format("%H:%M:%SZ").to_string();
                format!("{} ({utc_hms} UTC)", local.format("%Y-%m-%d %H:%M:%S"))
            },
        )
}

/// Formats the single-line mid-window wait status string.
pub(crate) fn format_countdown_line(
    t: Theme,
    elapsed_s: f64,
    remaining_s: f64,
    target_utc: &str,
) -> String {
    format!(
        "  {} Mid-window ({:.1}s in) | next {} UTC in {:>5.1}s {}",
        t.badge(Badge::Wait),
        elapsed_s,
        t.cyan(target_utc),
        remaining_s,
        t.muted("(Ctrl+C)")
    )
}

/// Synchronizes exchange clock offset, waits idle until the next fresh interval boundary when
/// mid-window (unless `allow_mid_window`), and discovers the matching active BTC market.
pub(crate) async fn wait_and_discover_fresh_market(
    cfg: &EngineConfig,
    interval: MarketInterval,
    allow_mid_window: bool,
    min_remaining_ms: u64,
) -> Result<GateOutcome<FreshWindowDiscovery>, Box<dyn Error>> {
    let t = theme::current();
    let tag = interval.slug_tag();
    let window_ms = interval.ms();
    let discovery = GammaDiscoveryClient::new()?;
    let offset_est = ClockOffsetEstimator::new(cfg.clock_drift_max_ms);
    let mut sync_report = discovery.sync_clock(&offset_est).await?;
    let adjusted_now_ms = offset_est.adjusted_unix_ms(MonotonicClock::unix_now_ms()?)?;

    match plan_fresh_window_gate_for(adjusted_now_ms, allow_mid_window, interval) {
        WindowGatePlan::ProceedImmediately {
            current_window_start_ms,
        } => {
            if !allow_mid_window {
                println!(
                    "  {} Fresh {tag} window active ({} UTC); proceeding immediately...",
                    t.badge(Badge::Ready),
                    t.cyan(&format_utc_hms(current_window_start_ms))
                );
            }
            let desc = discovery
                .discover_active_btc(interval, adjusted_now_ms, min_remaining_ms)
                .await?;
            Ok(GateOutcome::Ready(FreshWindowDiscovery {
                discovery,
                offset_est,
                sync_report,
                desc,
            }))
        }
        WindowGatePlan::WaitUntil {
            elapsed_in_window_ms,
            wait_ms,
            next_window_start_ms,
        } => {
            let elapsed_s = elapsed_in_window_ms as f64 / 1_000.0;
            let wait_s = wait_ms as f64 / 1_000.0;
            let target_utc = format_utc_hms(next_window_start_ms);
            let is_tty = std::io::stdout().is_terminal();

            if !is_tty {
                println!(
                    "{}",
                    format_countdown_line(t, elapsed_s, wait_s, &target_utc)
                );
            }

            let ctrl_c = tokio::signal::ctrl_c();
            tokio::pin!(ctrl_c);

            loop {
                let current_adj = offset_est.adjusted_unix_ms(MonotonicClock::unix_now_ms()?)?;
                if current_adj >= next_window_start_ms {
                    break;
                }
                let remaining_ms = next_window_start_ms.saturating_sub(current_adj);
                if is_tty {
                    let current_elapsed_s = (current_adj % window_ms) as f64 / 1_000.0;
                    let remaining_s = remaining_ms as f64 / 1_000.0;
                    print!(
                        "\r{}   ",
                        format_countdown_line(t, current_elapsed_s, remaining_s, &target_utc)
                    );
                    let _ = std::io::stdout().flush();
                }
                let sleep_ms = if is_tty {
                    remaining_ms.min(250)
                } else {
                    remaining_ms
                };
                tokio::select! {
                    _ = &mut ctrl_c => {
                        if is_tty {
                            println!();
                        }
                        println!(
                            "  {} Ctrl+C received; cancelled before window open.",
                            t.badge(Badge::Signal)
                        );
                        return Ok(GateOutcome::Cancelled);
                    }
                    _ = tokio::time::sleep(Duration::from_millis(sleep_ms)) => {}
                }
            }

            if is_tty {
                println!();
            }
            println!(
                "  {} Fresh {tag} window boundary reached ({} UTC); discovering market...",
                t.badge(Badge::Ready),
                t.cyan(&target_utc)
            );

            if let Ok(refreshed) = discovery.sync_clock(&offset_est).await {
                sync_report = refreshed;
            }

            let mut last_reason = format!("no active {tag} BTC market returned");
            let mut printed_stale_notice = false;

            for attempt in 0..GAMMA_BOUNDARY_RETRY_ATTEMPTS {
                let now_ms = offset_est.adjusted_unix_ms(MonotonicClock::unix_now_ms()?)?;
                let discover_res = tokio::select! {
                    _ = &mut ctrl_c => {
                        println!(
                            "  {} Ctrl+C received; cancelled during boundary discovery.",
                            t.badge(Badge::Signal)
                        );
                        return Ok(GateOutcome::Cancelled);
                    }
                    res = discovery.discover_active_btc(interval, now_ms, min_remaining_ms) => res,
                };

                match discover_res {
                    Ok(desc) if descriptor_matches_window(&desc, next_window_start_ms) => {
                        return Ok(GateOutcome::Ready(FreshWindowDiscovery {
                            discovery,
                            offset_est,
                            sync_report,
                            desc,
                        }));
                    }
                    Ok(stale) => {
                        if !printed_stale_notice {
                            println!(
                                "  {} Gamma still serving prior window ({}); retrying for {} UTC...",
                                t.badge(Badge::Wait),
                                t.muted(&stale.slug),
                                target_utc
                            );
                            printed_stale_notice = true;
                        }
                        last_reason = format!(
                            "Gamma still serving prior window {} (start={})",
                            stale.slug,
                            format_utc_hms(stale.start_ts_ms)
                        );
                    }
                    Err(err) => {
                        last_reason = err.to_string();
                    }
                }

                if attempt + 1 < GAMMA_BOUNDARY_RETRY_ATTEMPTS {
                    tokio::select! {
                        _ = &mut ctrl_c => {
                            println!(
                                "  {} Ctrl+C received; cancelled during boundary retry.",
                                t.badge(Badge::Signal)
                            );
                            return Ok(GateOutcome::Cancelled);
                        }
                        _ = tokio::time::sleep(GAMMA_BOUNDARY_RETRY_INTERVAL) => {}
                    }
                }
            }

            Err(format!(
                "timed out waiting for fresh {tag} BTC market at {target_utc} UTC: {last_reason}"
            )
            .into())
        }
    }
}

/// Synchronizes exchange clock offset, waits idle until the next fresh 5-minute boundary when
/// mid-window (unless `allow_mid_window`), and discovers the matching active 5-minute BTC market.
pub(crate) async fn wait_and_discover_fresh_5m_market(
    cfg: &EngineConfig,
    allow_mid_window: bool,
    min_remaining_ms: u64,
) -> Result<GateOutcome<FreshWindowDiscovery>, Box<dyn Error>> {
    wait_and_discover_fresh_market(
        cfg,
        MarketInterval::FiveMin,
        allow_mid_window,
        min_remaining_ms,
    )
    .await
}

#[cfg(test)]
mod tests {
    use super::*;
    use core_types::{FeeSchedule, MicroUsdc, ProtocolVersion, SharesMicro};

    fn test_descriptor(start_ts_ms: u64, expiry_ts_ms: u64) -> MarketDescriptor {
        MarketDescriptor {
            condition_id: "cond_test".to_string(),
            slug: format!("btc-updown-5m-{}", start_ts_ms / 1_000),
            question: "Bitcoin Up or Down - 5m".to_string(),
            version: ProtocolVersion::PolyV2,
            neg_risk: false,
            asset_id_up: "111".to_string(),
            asset_id_dn: "222".to_string(),
            tick_size_micro: MicroUsdc(10_000),
            min_order_size_micro: SharesMicro(5_000_000),
            taker_delay_ms: 50,
            fee_schedule: FeeSchedule::btc_5m_default(),
            start_ts_ms,
            expiry_ts_ms,
            strike_price_usd: None,
        }
    }

    #[test]
    fn fresh_window_gate_boundary_calculations() {
        // Aligned 2026-11-22T11:00:00Z = 1_795_345_200_000 ms (divisible by 300_000).
        let boundary = 1_795_345_200_000_u64;
        assert_eq!(boundary % WINDOW_MS, 0);

        // t = 0ms -> proceed immediately
        assert_eq!(
            plan_fresh_window_gate(boundary, false),
            WindowGatePlan::ProceedImmediately {
                current_window_start_ms: boundary,
            }
        );

        // t = 500ms -> within 1_000ms grace period -> proceed immediately
        assert_eq!(
            plan_fresh_window_gate(boundary + 500, false),
            WindowGatePlan::ProceedImmediately {
                current_window_start_ms: boundary,
            }
        );

        // t = 1_000ms -> inclusive grace boundary -> proceed immediately
        assert_eq!(
            plan_fresh_window_gate(boundary + 1_000, false),
            WindowGatePlan::ProceedImmediately {
                current_window_start_ms: boundary,
            }
        );

        // t = 1_500ms -> mid-window -> wait 298_500ms for next boundary
        assert_eq!(
            plan_fresh_window_gate(boundary + 1_500, false),
            WindowGatePlan::WaitUntil {
                elapsed_in_window_ms: 1_500,
                wait_ms: 298_500,
                next_window_start_ms: boundary + WINDOW_MS,
            }
        );

        // t = 299_500ms -> mid-window -> wait 500ms for next boundary
        assert_eq!(
            plan_fresh_window_gate(boundary + 299_500, false),
            WindowGatePlan::WaitUntil {
                elapsed_in_window_ms: 299_500,
                wait_ms: 500,
                next_window_start_ms: boundary + WINDOW_MS,
            }
        );

        // allow_mid_window = true bypasses wait even in the middle of an epoch
        assert_eq!(
            plan_fresh_window_gate(boundary + 150_000, true),
            WindowGatePlan::ProceedImmediately {
                current_window_start_ms: boundary,
            }
        );
    }

    #[test]
    fn descriptor_window_verification_checks_start_ts() {
        let target_start = 1_795_345_500_000_u64;
        let prior = test_descriptor(target_start - WINDOW_MS, target_start);
        let exact = test_descriptor(target_start, target_start + WINDOW_MS);
        let later = test_descriptor(target_start + WINDOW_MS, target_start + 2 * WINDOW_MS);

        assert!(!descriptor_matches_window(&prior, target_start));
        assert!(descriptor_matches_window(&exact, target_start));
        assert!(descriptor_matches_window(&later, target_start));
    }

    #[test]
    fn format_utc_hms_formats_known_timestamp() {
        assert_eq!(format_utc_hms(1_795_345_200_000), "11:00:00Z");
        assert_eq!(format_utc_hms(1_795_345_500_000), "11:05:00Z");
    }

    #[test]
    fn format_local_hms_and_datetime_format_valid_strings() {
        let hms = format_local_hms(1_795_345_200_000);
        assert_eq!(hms.len(), 8);
        assert_eq!(&hms[2..3], ":");
        assert_eq!(&hms[5..6], ":");

        let dt = format_local_datetime(1_795_345_200_000);
        let expected_date = DateTime::<Utc>::from_timestamp_millis(1_795_345_200_000).map_or_else(
            || "2026-11-22".to_string(),
            |utc| utc.with_timezone(&Local).format("%Y-%m-%d").to_string(),
        );
        assert!(dt.contains("11:00:00Z UTC"));
        assert!(dt.contains(&expected_date));
    }

    #[test]
    fn format_countdown_line_contains_wait_badge_and_target() {
        let plain = format_countdown_line(Theme::plain(), 42.3, 257.7, "11:05:00Z");
        assert!(!plain.contains('\x1b'));
        assert!(plain.contains("[WAIT]"));
        assert!(plain.contains("42.3s in"));
        assert!(plain.contains("257.7s"));
        assert!(plain.contains("11:05:00Z UTC"));
    }

    fn visible_char_len(s: &str) -> usize {
        let mut count = 0usize;
        let mut in_escape = false;
        for ch in s.chars() {
            if in_escape {
                if ch == 'm' {
                    in_escape = false;
                }
            } else if ch == '\x1b' {
                in_escape = true;
            } else {
                count += 1;
            }
        }
        count
    }

    #[test]
    fn tty_countdown_line_with_padding_fits_under_80_columns() {
        // Worst-case 3-digit elapsed/remaining seconds in a 300s window + 3 trailing padding spaces.
        let plain = format_countdown_line(Theme::plain(), 299.9, 299.9, "23:55:00Z");
        assert!(
            plain.chars().count() + 3 < 80,
            "plain countdown ({} + 3 padding) exceeded 79 cols: {plain:?}",
            plain.chars().count()
        );

        let styled = format_countdown_line(Theme::styled(), 299.9, 299.9, "23:55:00Z");
        let visible = visible_char_len(&styled);
        assert!(
            visible + 3 < 80,
            "styled visible countdown ({visible} + 3 padding) exceeded 79 cols: {styled:?}"
        );
    }

    #[test]
    fn fifteen_min_window_gate_boundary_and_countdown_width() {
        // Aligned 2026-11-22T11:00:00Z = 1_795_345_200_000 ms (divisible by 900_000).
        let boundary = 1_795_345_200_000_u64;
        let span = MarketInterval::FifteenMin.ms();
        assert_eq!(span, 900_000);
        assert_eq!(boundary % span, 0);

        assert_eq!(
            plan_fresh_window_gate_for(boundary + 500, false, MarketInterval::FifteenMin),
            WindowGatePlan::ProceedImmediately {
                current_window_start_ms: boundary,
            }
        );
        assert_eq!(
            plan_fresh_window_gate_for(boundary + 2_000, false, MarketInterval::FifteenMin),
            WindowGatePlan::WaitUntil {
                elapsed_in_window_ms: 2_000,
                wait_ms: 898_000,
                next_window_start_ms: boundary + span,
            }
        );

        let plain_15m = format_countdown_line(Theme::plain(), 899.9, 899.9, "23:45:00Z");
        assert!(plain_15m.chars().count() + 3 < 80);
    }
}
