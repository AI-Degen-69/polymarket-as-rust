//! Market discovery (`GammaDiscoveryClient`), L2 book maintenance (`BookMaintainer`),
//! and lock-free multi-feed WebSocket ingestion actors (`ClobMarketWsActor`, `BinanceSpotWsActor`)
//! pushing `Copy` events onto dedicated `rtrb` SPSC rings.

#![forbid(unsafe_code)]
#![cfg_attr(
    test,
    allow(
        clippy::unwrap_used,
        clippy::expect_used,
        clippy::panic,
        clippy::indexing_slicing
    )
)]

/// Binance Spot combined `@bookTicker` and `@aggTrade` WebSocket actor.
pub mod binance_ws;
/// Sorted L2 orderbook maintainer producing stack-allocated `FixedBook<N>`.
pub mod book_maintainer;
mod clob_handover;
/// Polymarket CLOB market WebSocket actor with `"PING"`/`"PONG"`, stale watchdog, and REST resync.
pub mod clob_ws;
/// Gamma V1/V2 market discovery, CLOB `/book` / `/clob-markets` hydration, and REST clock sync.
pub mod discovery;
/// Typed feed discovery, parsing, orderbook, and WebSocket error enums.
pub mod error;
/// Zero-allocation `Copy` ringbuffer event enums and lossless health telemetry types.
pub mod events;
/// Zero-allocation ASCII `10^8` / `10^6` parsers and flexible Polymarket JSON decoders.
pub mod parse;
mod ws_common;

use std::sync::Once;

pub use binance_ws::{
    BinanceSpotWsActor, BinanceWsCommand, BinanceWsConfig, DEFAULT_BINANCE_WS_URL,
    parse_binance_ws_text,
};
pub use book_maintainer::{BookMaintainer, DepthLookup};
pub use clob_ws::{
    ClobMarketWsActor, ClobParseBatch, ClobWsCommand, ClobWsConfig, DEFAULT_CLOB_WS_URL,
    parse_clob_ws_text,
};
pub use discovery::{
    ClockSyncReport, DEFAULT_BINANCE_REST_URL, DEFAULT_CLOB_URL, DEFAULT_GAMMA_URL,
    DEFAULT_TAKER_DELAY_MS, GammaDiscoveryClient, MarketInterval, parse_gamma_market_tokens,
};
pub use error::FeedError;
pub use events::{
    BinanceSpotEvent, DEFAULT_RING_CAPACITY, FeedHealthEvent, FeedId, FeedStats, PolyMarketEvent,
};
pub use parse::{
    E6_SCALE, E8_SCALE, parse_decimal_e8, parse_decimal_micro_flexible, parse_order_side,
    parse_outcome_label, parse_rfc3339_ms,
};

/// Installs the `rustls` `ring` `CryptoProvider` once per process before opening TLS sockets.
pub fn install_tls_provider() {
    static INIT: Once = Once::new();
    INIT.call_once(|| {
        let _ = rustls::crypto::ring::default_provider().install_default();
    });
}

#[cfg(test)]
mod tests {
    use std::sync::Arc;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::time::{Duration, Instant};

    use core_types::{
        BookLevel, ClockOffsetEstimator, MicroUsdc, OrderSide, Outcome, ProtocolVersion,
        SharesMicro,
    };
    use futures_util::{SinkExt, StreamExt};
    use rtrb::RingBuffer;
    use tokio::io::{AsyncReadExt, AsyncWriteExt};
    use tokio::net::TcpListener;
    use tokio::sync::mpsc;
    use tokio_tungstenite::accept_async;
    use tokio_tungstenite::tungstenite::Message;

    use super::*;

    #[test]
    fn clob_latest_snapshot_pair_start_picks_newest_complete_pair() {
        use std::collections::VecDeque;

        use crate::clob_handover::{
            BufferedStandbyFrame, current_snapshot_pair_start, latest_snapshot_pair_start,
        };

        let frame = |up: bool, dn: bool| BufferedStandbyFrame {
            text: "{}".to_string(),
            epoch: None,
            max_seq: None,
            unseq_floor: None,
            has_up_book: up,
            has_dn_book: dn,
            up_book_ts_ms: None,
            dn_book_ts_ms: None,
        };

        let mut buf = VecDeque::new();
        buf.push_back(frame(true, false));
        buf.push_back(frame(false, true));
        buf.push_back(frame(false, false));
        buf.push_back(frame(true, false));
        buf.push_back(frame(false, false));
        buf.push_back(frame(false, true));
        buf.push_back(frame(false, false));
        assert_eq!(latest_snapshot_pair_start(&buf), Some(3));

        let mut same_frame = VecDeque::new();
        same_frame.push_back(frame(true, true));
        same_frame.push_back(frame(false, false));
        assert_eq!(latest_snapshot_pair_start(&same_frame), Some(0));

        let mut missing_side = VecDeque::new();
        missing_side.push_back(frame(true, false));
        missing_side.push_back(frame(false, false));
        assert_eq!(latest_snapshot_pair_start(&missing_side), None);

        let timestamped = |up: bool, dn: bool, up_ts: Option<u64>, dn_ts: Option<u64>| {
            let mut f = frame(up, dn);
            f.up_book_ts_ms = up_ts;
            f.dn_book_ts_ms = dn_ts;
            f
        };
        let mut pair = VecDeque::new();
        pair.push_back(timestamped(true, false, Some(900), None));
        pair.push_back(timestamped(false, true, None, Some(950)));
        assert_eq!(current_snapshot_pair_start(&pair, Some(1_000)), None);
        assert_eq!(current_snapshot_pair_start(&pair, Some(950)), None);
        assert_eq!(current_snapshot_pair_start(&pair, Some(900)), Some(0));
        assert_eq!(current_snapshot_pair_start(&pair, None), Some(0));
        let mut no_ts = VecDeque::new();
        no_ts.push_back(frame(true, true));
        assert_eq!(current_snapshot_pair_start(&no_ts, Some(1)), None);
    }

    #[test]
    fn numeric_parse_e8_and_flexible_micro_vectors() {
        assert_eq!(parse_decimal_e8(b"91250.12345678"), Ok(9_125_012_345_678));
        assert_eq!(parse_decimal_e8(b"12.450"), Ok(1_245_000_000));
        assert_eq!(parse_decimal_micro_flexible(b"0.52000000"), Ok(520_000));
        assert!(parse_decimal_micro_flexible(b"0.5200001").is_err());
        assert_eq!(
            parse_rfc3339_ms("2026-11-19T02:00:00Z").unwrap(),
            1_795_053_600_000
        );
    }

    #[test]
    fn numeric_gamma_v1_and_v2_token_mapping() {
        let (up_v1, dn_v1) = parse_gamma_market_tokens(
            Some("v1"),
            &["Down".to_string(), "Up".to_string()],
            &["dn_111".to_string(), "up_222".to_string()],
            &[],
        )
        .unwrap();
        assert_eq!(up_v1, "up_222");
        assert_eq!(dn_v1, "dn_111");

        let (up_v2, dn_v2) = parse_gamma_market_tokens(
            Some("v2"),
            &["Up".to_string(), "Down".to_string()],
            &[],
            &["pos_up_1".to_string(), "pos_dn_2".to_string()],
        )
        .unwrap();
        assert_eq!(up_v2, "pos_up_1");
        assert_eq!(dn_v2, "pos_dn_2");
    }

    #[test]
    fn numeric_book_maintainer_sorts_deletes_and_detects_crossed() {
        let mut bm = BookMaintainer::new(Outcome::Up);
        // Polymarket emits bids ascending and asks descending; BookMaintainer must normalize.
        let book = bm
            .apply_snapshot(
                &[
                    BookLevel {
                        price: MicroUsdc(460_000),
                        size: SharesMicro(50_000_000),
                    },
                    BookLevel {
                        price: MicroUsdc(480_000),
                        size: SharesMicro(10_000_000),
                    },
                    BookLevel {
                        price: MicroUsdc(490_000),
                        size: SharesMicro(20_000_000),
                    },
                ],
                &[
                    BookLevel {
                        price: MicroUsdc(550_000),
                        size: SharesMicro(40_000_000),
                    },
                    BookLevel {
                        price: MicroUsdc(510_000),
                        size: SharesMicro(15_000_000),
                    },
                ],
                1_000,
                2_000,
            )
            .unwrap();
        assert_eq!(book.best_bid().unwrap().price, MicroUsdc(490_000));
        assert_eq!(book.best_ask().unwrap().price, MicroUsdc(510_000));
        assert_eq!(book.bids_slice()[1].price, MicroUsdc(480_000));
        assert_eq!(book.asks_slice()[1].price, MicroUsdc(550_000));

        // Zero-size price_change removes top bid `0.49`, exposing `0.48`.
        let updated = bm
            .apply_price_change(
                OrderSide::Buy,
                MicroUsdc(490_000),
                SharesMicro::ZERO,
                1_100,
                2_100,
            )
            .unwrap();
        assert_eq!(updated.best_bid().unwrap().price, MicroUsdc(480_000));

        // Strict `apply_price_change` must reject crossing deltas atomically without poisoning book state.
        let err = bm
            .apply_price_change(
                OrderSide::Buy,
                MicroUsdc(510_000),
                SharesMicro(5_000_000),
                1_200,
                2_200,
            )
            .unwrap_err();
        assert!(matches!(err, FeedError::BookCrossed { .. }));
        assert!(!bm.is_crossed());
        assert_eq!(bm.best_bid().unwrap().price, MicroUsdc(480_000));

        // Atomic `apply_snapshot` also rejects crossed snapshots without clobbering existing book.
        let crossed_snap = bm.apply_snapshot(
            &[BookLevel {
                price: MicroUsdc(550_000),
                size: SharesMicro(1_000_000),
            }],
            &[BookLevel {
                price: MicroUsdc(540_000),
                size: SharesMicro(1_000_000),
            }],
            1_250,
            2_250,
        );
        assert!(matches!(crossed_snap, Err(FeedError::BookCrossed { .. })));
        assert_eq!(bm.best_bid().unwrap().price, MicroUsdc(480_000));
        assert_eq!(bm.best_ask().unwrap().price, MicroUsdc(510_000));

        // Transient sweep delta helper allows crossed state until opposing level clears.
        bm.apply_delta_allow_transient_cross(
            OrderSide::Buy,
            MicroUsdc(510_000),
            SharesMicro(5_000_000),
            1_300,
            2_300,
        )
        .unwrap();
        assert!(bm.is_crossed());
        bm.apply_delta_allow_transient_cross(
            OrderSide::Sell,
            MicroUsdc(510_000),
            SharesMicro::ZERO,
            1_301,
            2_301,
        )
        .unwrap();
        assert!(bm.check_uncrossed().is_ok());
    }

    #[test]
    fn book_maintainer_depth_at_distinguishes_missing_incomplete_zero_and_known() {
        let mut bm = BookMaintainer::new(Outcome::Up);
        assert_eq!(
            bm.depth_at(OrderSide::Buy, MicroUsdc(480_000)),
            DepthLookup::Missing
        );

        // Pre-snapshot delta-only book is Incomplete
        bm.apply_delta_allow_transient_cross(
            OrderSide::Buy,
            MicroUsdc(480_000),
            SharesMicro(12_000_000),
            100,
            100,
        )
        .unwrap();
        assert_eq!(
            bm.depth_at(OrderSide::Buy, MicroUsdc(480_000)),
            DepthLookup::Incomplete {
                visible_depth: Some(SharesMicro(12_000_000))
            }
        );

        // 10-level FixedBook snapshot marks deeper levels (< 10th bid) Incomplete
        let bids10: Vec<BookLevel> = (0..10_u64)
            .map(|i| BookLevel {
                price: MicroUsdc(500_000 - i * 10_000),
                size: SharesMicro(20_000_000),
            })
            .collect();
        let asks = vec![BookLevel {
            price: MicroUsdc(520_000),
            size: SharesMicro(20_000_000),
        }];
        let fb =
            core_types::FixedBook::<10>::try_from_slices(Outcome::Up, &bids10, &asks, 200, 200)
                .unwrap();
        bm.apply_fixed_book_snapshot(&fb, 200, 200).unwrap();

        assert_eq!(
            bm.depth_at(OrderSide::Buy, MicroUsdc(500_000)),
            DepthLookup::Known(SharesMicro(20_000_000))
        );
        // Inside top-10 gap (no level at 495_000) -> verified Zero
        assert_eq!(
            bm.depth_at(OrderSide::Buy, MicroUsdc(495_000)),
            DepthLookup::Zero
        );
        // Strictly deeper than 10th bid (410_000): 400_000 is truncated -> Incomplete
        assert_eq!(
            bm.depth_at(OrderSide::Buy, MicroUsdc(400_000)),
            DepthLookup::Incomplete {
                visible_depth: None
            }
        );

        // Explicit delta at 400_000 makes it Known, and delta size=0 makes it verified Zero
        bm.apply_price_change_delta(
            OrderSide::Buy,
            MicroUsdc(400_000),
            SharesMicro(15_000_000),
            300,
            300,
        )
        .unwrap();
        assert_eq!(
            bm.depth_at(OrderSide::Buy, MicroUsdc(400_000)),
            DepthLookup::Known(SharesMicro(15_000_000))
        );
        bm.apply_price_change_delta(
            OrderSide::Buy,
            MicroUsdc(400_000),
            SharesMicro::ZERO,
            310,
            310,
        )
        .unwrap();
        assert_eq!(
            bm.depth_at(OrderSide::Buy, MicroUsdc(400_000)),
            DepthLookup::Zero
        );

        // Crossed book returns Incomplete
        bm.apply_delta_allow_transient_cross(
            OrderSide::Buy,
            MicroUsdc(520_000),
            SharesMicro(5_000_000),
            400,
            400,
        )
        .unwrap();
        assert_eq!(
            bm.depth_at(OrderSide::Buy, MicroUsdc(500_000)),
            DepthLookup::Incomplete {
                visible_depth: Some(SharesMicro(20_000_000))
            }
        );
    }

    #[test]
    fn numeric_clob_and_binance_ws_payload_vectors() {
        let mut up = BookMaintainer::new(Outcome::Up);
        let mut dn = BookMaintainer::new(Outcome::Down);

        let book_arr = r#"[{"event_type":"book","asset_id":"UP1","timestamp":"1782753357257","bids":[{"price":"0.47","size":"10"},{"price":"0.49","size":"25"}],"asks":[{"price":"0.54","size":"30"},{"price":"0.51","size":"12"}]}]"#;
        let b1 = parse_clob_ws_text(book_arr, "UP1", "DN1", &mut up, &mut dn, 100).unwrap();
        assert!(b1.warnings.is_empty());
        assert_eq!(b1.events.len(), 1);
        match b1.events[0] {
            PolyMarketEvent::BookSnapshot { outcome, book, .. } => {
                assert_eq!(outcome, Outcome::Up);
                assert_eq!(book.best_bid().unwrap().price, MicroUsdc(490_000));
                assert_eq!(book.best_ask().unwrap().price, MicroUsdc(510_000));
            }
            _ => panic!("expected BookSnapshot"),
        }

        let pc = r#"{"event_type":"price_change","timestamp":"1782753358000","price_changes":[{"asset_id":"UP1","price":"0.50","size":"18","side":"BUY","best_bid":"0.50","best_ask":"0.51"},{"asset_id":"DN1","price":"0.49","size":"22","side":"BUY","best_bid":"0.49","best_ask":"0.50"}]}"#;
        let b2 = parse_clob_ws_text(pc, "UP1", "DN1", &mut up, &mut dn, 200).unwrap();
        assert_eq!(b2.events.len(), 2);

        let lt = r#"{"event_type":"last_trade_price","asset_id":"UP1","price":"0.50","size":"12.5","side":"BUY","timestamp":"1782753358100"}"#;
        assert!(matches!(
            parse_clob_ws_text(lt, "UP1", "DN1", &mut up, &mut dn, 300)
                .unwrap()
                .events[0],
            PolyMarketEvent::LastTrade {
                outcome: Outcome::Up,
                ..
            }
        ));

        let ts = r#"{"event_type":"tick_size_change","asset_id":"DN1","old_tick_size":"0.01","new_tick_size":"0.001","timestamp":"1782753358200"}"#;
        assert!(matches!(
            parse_clob_ws_text(ts, "UP1", "DN1", &mut up, &mut dn, 400)
                .unwrap()
                .events[0],
            PolyMarketEvent::TickSizeChange {
                outcome: Outcome::Down,
                new_tick_micro: MicroUsdc(1_000),
                ..
            }
        ));

        let bt = r#"{"stream":"btcusdt@bookTicker","data":{"u":400900217,"s":"BTCUSDT","b":"91250.00","B":"12.45","a":"91250.10","A":"8.12"}}"#;
        assert!(matches!(
            parse_binance_ws_text(bt, 500).unwrap().unwrap(),
            BinanceSpotEvent::BookTicker {
                bid_e8: 9_125_000_000_000,
                ask_e8: 9_125_010_000_000,
                update_id: 400_900_217,
                ..
            }
        ));

        // Live Binance `@aggTrade` uses `"a"` as integer aggTrade ID while `@bookTicker` uses `"a"` as string price.
        let at = r#"{"stream":"btcusdt@aggTrade","data":{"e":"aggTrade","E":1782753358301,"s":"BTCUSDT","a":4122876520,"p":"91250.55","q":"0.25","f":100,"l":101,"T":1782753358300,"m":true,"M":true}}"#;
        assert!(matches!(
            parse_binance_ws_text(at, 600).unwrap().unwrap(),
            BinanceSpotEvent::AggTrade {
                price_e8: 9_125_055_000_000,
                qty_e8: 25_000_000,
                is_buyer_maker: true,
                ..
            }
        ));
        let raw_at = r#"{"e":"aggTrade","E":1782753358301,"s":"BTCUSDT","a":4122876521,"p":"91251.00","q":"0.50","T":1782753358305,"m":false}"#;
        assert!(matches!(
            parse_binance_ws_text(raw_at, 601).unwrap().unwrap(),
            BinanceSpotEvent::AggTrade {
                price_e8: 9_125_100_000_000,
                qty_e8: 50_000_000,
                is_buyer_maker: false,
                ..
            }
        ));
    }

    #[tokio::test]
    async fn numeric_discovery_v2_and_clock_sync_against_mock_http() {
        let now_ms = 1_795_053_500_000_u64;
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        let srv = tokio::spawn(async move {
            for _ in 0..8_usize {
                let Ok((mut sock, _)) = listener.accept().await else {
                    break;
                };
                tokio::spawn(async move {
                    let mut buf = [0_u8; 4096];
                    let n = sock.read(&mut buf).await.unwrap_or(0);
                    let req = String::from_utf8_lossy(&buf[..n]);
                    let path = req
                        .lines()
                        .next()
                        .unwrap_or("")
                        .split_whitespace()
                        .nth(1)
                        .unwrap_or("/");
                    let body = if path.starts_with("/api/v3/time") {
                        r#"{"serverTime":1795053500120}"#.to_string()
                    } else if path.starts_with("/time") {
                        "1795053500".to_string()
                    } else if path.contains("offset=0") && path.contains("tag_slug=5m") {
                        r#"[{"markets":[{"slug":"btc-updown-5m-1795053300","question":"Bitcoin Up or Down","conditionId":"0xcondv2","version":"v2","negRisk":false,"positionIds":["v2_up","v2_dn"],"outcomes":["Up","Down"],"endDate":"2026-11-19T02:00:00Z","eventStartTime":"2026-11-19T01:55:00Z","active":true,"closed":false,"enableOrderBook":true}]}]"#.to_string()
                    } else if path.starts_with("/events") {
                        "[]".to_string()
                    } else if path.starts_with("/book") {
                        r#"{"timestamp":"1795053500100","tick_size":"0.01","min_order_size":"5","neg_risk":false,"version":"v2","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]}"#.to_string()
                    } else if path.starts_with("/clob-markets/") {
                        r#"{"mos":5,"mts":0.01,"itode":true,"fd":{"r":0.05,"e":1,"to":true},"v":"v2"}"#.to_string()
                    } else {
                        "[]".to_string()
                    };
                    let resp = format!(
                        "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                        body.len(),
                        body
                    );
                    let _ = sock.write_all(resp.as_bytes()).await;
                });
            }
        });

        let base = format!("http://{addr}");
        let client = GammaDiscoveryClient::with_base_urls(&base, &base, &base).unwrap();
        let est = ClockOffsetEstimator::new(1_000);
        let sync = client.sync_clock(&est).await.unwrap();
        assert_eq!(sync.source, "binance_rest_ms");
        assert!(est.has_sample());

        let desc = client.discover_active_5m_btc(now_ms, 30_000).await.unwrap();
        assert_eq!(desc.version, ProtocolVersion::PolyV2);
        assert_eq!(desc.asset_id_up, "v2_up");
        assert_eq!(desc.asset_id_dn, "v2_dn");
        assert_eq!(desc.taker_delay_ms, DEFAULT_TAKER_DELAY_MS);
        assert_eq!(desc.fee_schedule.fee_rate_e6, 50_000);
        srv.abort();
    }

    #[tokio::test]
    async fn discovery_15m_btc_supports_slug_and_paginated_fallback() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();
        let now_ms = 1_795_053_500_100_u64;

        let srv = tokio::spawn(async move {
            loop {
                let Ok((mut sock, _)) = listener.accept().await else {
                    break;
                };
                tokio::spawn(async move {
                    let mut buf = [0_u8; 4096];
                    let n = sock.read(&mut buf).await.unwrap_or(0);
                    let req = String::from_utf8_lossy(&buf[..n]);
                    let path = req
                        .lines()
                        .next()
                        .unwrap_or("")
                        .split_whitespace()
                        .nth(1)
                        .unwrap_or("/");
                    let body = if path.contains("offset=0") && path.contains("tag_slug=15m") {
                        r#"[{"markets":[{"slug":"btc-updown-15m-1795052700","question":"Bitcoin Up or Down","conditionId":"0xcond15m","version":"v2","negRisk":false,"positionIds":["v2_15m_up","v2_15m_dn"],"outcomes":["Up","Down"],"endDate":"2026-11-19T02:00:00Z","eventStartTime":"2026-11-19T01:45:00Z","active":true,"closed":false,"enableOrderBook":true}]}]"#.to_string()
                    } else if path.starts_with("/events") {
                        "[]".to_string()
                    } else if path.starts_with("/book") {
                        r#"{"timestamp":"1795053500100","tick_size":"0.01","min_order_size":"5","neg_risk":false,"version":"v2","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]}"#.to_string()
                    } else if path.starts_with("/clob-markets/") {
                        r#"{"mos":5,"mts":0.01,"itode":true,"fd":{"r":0.05,"e":1,"to":true},"v":"v2"}"#.to_string()
                    } else {
                        "[]".to_string()
                    };
                    let resp = format!(
                        "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                        body.len(),
                        body
                    );
                    let _ = sock.write_all(resp.as_bytes()).await;
                });
            }
        });

        let base = format!("http://{addr}");
        let client = GammaDiscoveryClient::with_base_urls(&base, &base, &base).unwrap();

        let desc = client
            .discover_active_btc(MarketInterval::FifteenMin, now_ms, 30_000)
            .await
            .unwrap();
        assert_eq!(desc.slug, "btc-updown-15m-1795052700");
        assert_eq!(desc.asset_id_up, "v2_15m_up");
        assert_eq!(desc.asset_id_dn, "v2_15m_dn");
        assert_eq!(desc.expiry_ts_ms - desc.start_ts_ms, 900_000);
        srv.abort();
    }

    #[tokio::test]
    async fn discovery_taker_delay_fallback_explicit_and_disabled() {
        for (clob_market_body, expected_delay_ms) in [
            (
                r#"{"mos":5,"mts":0.01,"itode":true,"fd":{"r":0.05,"e":1,"to":true},"v":"v2"}"#,
                DEFAULT_TAKER_DELAY_MS,
            ),
            (
                r#"{"mos":5,"mts":0.01,"itode":true,"takerDelayMs":150,"fd":{"r":0.05,"e":1,"to":true},"v":"v2"}"#,
                150_u64,
            ),
            (
                r#"{"mos":5,"mts":0.01,"itode":false,"fd":{"r":0.05,"e":1,"to":true},"v":"v2"}"#,
                0_u64,
            ),
        ] {
            let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
            let addr = listener.local_addr().unwrap();
            let now_ms = 1_795_053_500_100_u64;
            let cm_body = clob_market_body.to_string();

            let srv = tokio::spawn(async move {
                loop {
                    let Ok((mut sock, _)) = listener.accept().await else {
                        break;
                    };
                    let cm_body = cm_body.clone();
                    tokio::spawn(async move {
                        let mut buf = [0_u8; 4096];
                        let n = sock.read(&mut buf).await.unwrap_or(0);
                        let req = String::from_utf8_lossy(&buf[..n]);
                        let path = req
                            .lines()
                            .next()
                            .unwrap_or("")
                            .split_whitespace()
                            .nth(1)
                            .unwrap_or("/");
                        let body = if path.contains("offset=0") && path.contains("tag_slug=5m") {
                            r#"[{"markets":[{"slug":"btc-updown-5m-1795053300","question":"Bitcoin Up or Down","conditionId":"0xcondv2","version":"v2","negRisk":false,"positionIds":["v2_up","v2_dn"],"outcomes":["Up","Down"],"endDate":"2026-11-19T02:00:00Z","eventStartTime":"2026-11-19T01:55:00Z","active":true,"closed":false,"enableOrderBook":true}]}]"#.to_string()
                        } else if path.starts_with("/book") {
                            r#"{"timestamp":"1795053500100","tick_size":"0.01","min_order_size":"5","neg_risk":false,"version":"v2","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]}"#.to_string()
                        } else if path.starts_with("/clob-markets/") {
                            cm_body
                        } else {
                            "[]".to_string()
                        };
                        let resp = format!(
                            "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                            body.len(),
                            body
                        );
                        let _ = sock.write_all(resp.as_bytes()).await;
                    });
                }
            });

            let base = format!("http://{addr}");
            let client = GammaDiscoveryClient::with_base_urls(&base, &base, &base).unwrap();
            let desc = client.discover_active_5m_btc(now_ms, 30_000).await.unwrap();
            assert_eq!(desc.taker_delay_ms, expected_delay_ms);
            srv.abort();
        }
    }

    #[test]
    fn interval_market_filter_rejects_cross_interval_slugs() {
        let m5 = discovery::GammaMarketDto {
            slug: "btc-updown-5m-1795053300".to_string(),
            question: "Bitcoin Up or Down".to_string(),
            condition_id: "0x5".to_string(),
            version: None,
            neg_risk: None,
            clob_token_ids: vec![],
            position_ids: vec![],
            outcomes: vec![],
            end_date: Some("2026-11-19T02:00:00Z".to_string()),
            event_start_time: Some("2026-11-19T01:55:00Z".to_string()),
            order_price_min_tick_size: None,
            order_min_size: None,
            fee_schedule: None,
            active: Some(true),
            closed: Some(false),
            enable_order_book: Some(true),
        };
        let m15 = discovery::GammaMarketDto {
            slug: "btc-updown-15m-1795052700".to_string(),
            event_start_time: Some("2026-11-19T01:45:00Z".to_string()),
            ..m5.clone()
        };

        assert!(discovery::is_active_btc_market(
            &m5,
            MarketInterval::FiveMin
        ));
        assert!(!discovery::is_active_btc_market(
            &m5,
            MarketInterval::FifteenMin
        ));
        assert!(discovery::is_active_btc_market(
            &m15,
            MarketInterval::FifteenMin
        ));
        assert!(!discovery::is_active_btc_market(
            &m15,
            MarketInterval::FiveMin
        ));
    }

    #[tokio::test]
    async fn adversarial_stale_feed_watchdog_fires_within_3500ms() {
        let ws_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let ws_addr = ws_listener.local_addr().unwrap();
        let srv = tokio::spawn(async move {
            let (sock, _) = ws_listener.accept().await.unwrap();
            let mut ws = accept_async(sock).await.unwrap();
            let _ = ws.next().await; // read subscribe and stay completely silent
            tokio::time::sleep(Duration::from_secs(6)).await;
        });

        let disc = GammaDiscoveryClient::new().unwrap();
        let mut cfg = ClobWsConfig::new("UP1", "DN1");
        cfg.ws_url = format!("ws://{ws_addr}");
        cfg.stale_timeout = Duration::from_millis(3_100);
        cfg.ping_interval = Duration::from_secs(30);

        let (prod, _cons) = RingBuffer::new(64);
        let (htx, mut hrx) = mpsc::channel(32);
        let (ctx, crx) = mpsc::channel(8);
        let actor = ClobMarketWsActor::new(cfg, disc).unwrap();
        let handle = tokio::spawn(actor.run(prod, htx, crx));

        let t0 = Instant::now();
        let mut stale_fired = false;
        while t0.elapsed() < Duration::from_millis(3_500) {
            if let Ok(Some(ev)) = tokio::time::timeout(Duration::from_millis(200), hrx.recv()).await
                && matches!(ev, FeedHealthEvent::StaleTimeout { silent_ms, .. } if silent_ms >= 3_050)
            {
                stale_fired = true;
                break;
            }
        }
        let _ = ctx.send(ClobWsCommand::Shutdown).await;
        let _ = handle.await;
        srv.abort();
        assert!(stale_fired, "expected StaleTimeout within 3500ms");
    }

    #[tokio::test]
    async fn adversarial_reconnect_rest_resync_blocks_ready_until_books_loaded() {
        let http_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let http_addr = http_listener.local_addr().unwrap();
        let ws_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let ws_addr = ws_listener.local_addr().unwrap();
        let rest_hits = Arc::new(AtomicUsize::new(0));
        let rest_hits_srv = Arc::clone(&rest_hits);

        let http_srv = tokio::spawn(async move {
            loop {
                let Ok((mut sock, _)) = http_listener.accept().await else {
                    break;
                };
                let hits = Arc::clone(&rest_hits_srv);
                tokio::spawn(async move {
                    let mut buf = [0_u8; 2048];
                    let _ = sock.read(&mut buf).await;
                    tokio::time::sleep(Duration::from_millis(120)).await;
                    hits.fetch_add(1, Ordering::SeqCst);
                    let body = r#"{"timestamp":"1782753360000","bids":[{"price":"0.48","size":"15"}],"asks":[{"price":"0.52","size":"15"}]}"#;
                    let resp = format!(
                        "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                        body.len(),
                        body
                    );
                    let _ = sock.write_all(resp.as_bytes()).await;
                });
            }
        });

        let ws_srv = tokio::spawn(async move {
            // Connection 1: accept, read subscribe, then drop immediately.
            let (sock1, _) = ws_listener.accept().await.unwrap();
            let mut ws1 = accept_async(sock1).await.unwrap();
            let _ = ws1.next().await;
            let _ = ws1.close(None).await;

            // Connection 2: accept, keep open cleanly.
            let (sock2, _) = ws_listener.accept().await.unwrap();
            let mut ws2 = accept_async(sock2).await.unwrap();
            let _ = ws2.next().await;
            tokio::time::sleep(Duration::from_secs(2)).await;
        });

        let http_base = format!("http://{http_addr}");
        let disc =
            GammaDiscoveryClient::with_base_urls(&http_base, &http_base, &http_base).unwrap();
        let mut cfg = ClobWsConfig::new("UP1", "DN1");
        cfg.ws_url = format!("ws://{ws_addr}");
        cfg.reconnect_backoff = Duration::from_millis(50);

        let (prod, cons) = RingBuffer::new(64);
        let (htx, mut hrx) = mpsc::channel(32);
        let (ctx, crx) = mpsc::channel(8);
        let handle = tokio::spawn(
            ClobMarketWsActor::new(cfg, disc)
                .unwrap()
                .run(prod, htx, crx),
        );

        let mut states: Vec<&'static str> = Vec::new();
        let deadline = Instant::now() + Duration::from_secs(3);
        while Instant::now() < deadline {
            if let Ok(Some(ev)) = tokio::time::timeout(Duration::from_millis(100), hrx.recv()).await
            {
                let tag = match ev {
                    FeedHealthEvent::Connected { .. } => "connected",
                    FeedHealthEvent::Ready { .. } => "ready",
                    FeedHealthEvent::Disconnected { .. } => "disconnected",
                    FeedHealthEvent::ResyncingRest { .. } => "resyncing_rest",
                    _ => continue,
                };
                states.push(tag);
                if tag == "ready" {
                    break;
                }
            }
        }
        let _ = ctx.send(ClobWsCommand::Shutdown).await;
        let _ = handle.await;
        ws_srv.abort();
        http_srv.abort();

        assert_eq!(rest_hits.load(Ordering::SeqCst), 2);
        // Connection #1 closed without snapshots so Ready must appear ONLY after Connection #2 REST resync.
        assert_eq!(states.iter().filter(|s| **s == "ready").count(), 1);
        let pos_resync = states.iter().position(|s| *s == "resyncing_rest").unwrap();
        let pos_ready = states.iter().position(|s| *s == "ready").unwrap();
        assert!(pos_resync < pos_ready);
        assert!(
            cons.slots() >= 2,
            "expected both UP and DOWN REST snapshots pushed"
        );
    }

    #[test]
    fn adversarial_malformed_json_and_unknown_asset_id_never_panic() {
        let mut up = BookMaintainer::new(Outcome::Up);
        let mut dn = BookMaintainer::new(Outcome::Down);

        assert!(parse_clob_ws_text("{bad json", "UP1", "DN1", &mut up, &mut dn, 1).is_err());

        let unknown_type = r#"{"event_type":"unexpected_event","asset_id":"UP1"}"#;
        let r1 = parse_clob_ws_text(unknown_type, "UP1", "DN1", &mut up, &mut dn, 2).unwrap();
        assert_eq!(r1.warnings.len(), 1);
        assert!(r1.events.is_empty());

        let unknown_asset = r#"{"event_type":"price_change","timestamp":"1782753358000","price_changes":[{"asset_id":"999999","price":"0.50","size":"10","side":"BUY"}]}"#;
        let r2 = parse_clob_ws_text(unknown_asset, "UP1", "DN1", &mut up, &mut dn, 3).unwrap();
        assert_eq!(r2.warnings.len(), 1);
        assert!(r2.events.is_empty());

        let binance_bad = "{broken";
        assert!(parse_binance_ws_text(binance_bad, 4).is_err());
    }

    #[tokio::test]
    async fn adversarial_ringbuffer_full_does_not_block_ws_ping_pong() {
        let ws_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let ws_addr = ws_listener.local_addr().unwrap();

        let srv = tokio::spawn(async move {
            let (sock, _) = ws_listener.accept().await.unwrap();
            let mut ws = accept_async(sock).await.unwrap();
            let _ = ws.next().await; // consume subscribe
            for i in 0..16_u64 {
                let ts = 1_782_753_358_000 + i;
                let msg = format!(
                    r#"{{"event_type":"last_trade_price","asset_id":"UP1","price":"0.50","size":"5","side":"BUY","timestamp":"{ts}"}}"#
                );
                let _ = ws.send(Message::Text(msg.into())).await;
            }
            // Wait for client PING and reply PONG to verify event loop never blocked on full ring!
            while let Some(Ok(frame)) = ws.next().await {
                if matches!(frame, Message::Text(ref t) if t.as_str() == "PING") {
                    let _ = ws.send(Message::Text("PONG".into())).await;
                    break;
                }
            }
            tokio::time::sleep(Duration::from_millis(200)).await;
        });

        let disc = GammaDiscoveryClient::new().unwrap();
        let mut cfg = ClobWsConfig::new("UP1", "DN1");
        cfg.ws_url = format!("ws://{ws_addr}");
        cfg.ping_interval = Duration::from_millis(80);
        cfg.stale_timeout = Duration::from_secs(5);

        let (prod, _cons) = RingBuffer::new(4); // intentionally never drained!
        let (htx, mut hrx) = mpsc::channel(64);
        let (ctx, crx) = mpsc::channel(4);
        let handle = tokio::spawn(
            ClobMarketWsActor::new(cfg, disc)
                .unwrap()
                .run(prod, htx, crx),
        );

        let mut saw_overflow = false;
        let deadline = Instant::now() + Duration::from_secs(2);
        while Instant::now() < deadline {
            if let Ok(Some(FeedHealthEvent::RingOverflow { .. })) =
                tokio::time::timeout(Duration::from_millis(100), hrx.recv()).await
            {
                saw_overflow = true;
                break;
            }
        }
        tokio::time::sleep(Duration::from_millis(200)).await;
        let _ = ctx.send(ClobWsCommand::Shutdown).await;
        let stats = handle.await.unwrap().unwrap();
        srv.abort();

        assert!(saw_overflow);
        assert!(stats.ring_overflows >= 12);
        assert!(
            stats.pongs_received >= 1,
            "WS ping/pong must stay responsive under full ring"
        );
    }

    #[test]
    fn adversarial_gamma_v1_v2_strict_and_clob_sweep_no_drop() {
        // Explicit "v2" missing positionIds must NOT fall back silently to clobTokenIds.
        let bad_v2 = parse_gamma_market_tokens(
            Some("v2"),
            &["Up".to_string(), "Down".to_string()],
            &["v1_a".to_string(), "v1_b".to_string()],
            &[],
        );
        assert!(matches!(bad_v2, Err(FeedError::InvalidMarket { .. })));

        // Unsupported version strings must fail closed rather than defaulting to CtfV1.
        let bad_v3 = parse_gamma_market_tokens(
            Some("v3"),
            &["Up".to_string(), "Down".to_string()],
            &["a".to_string(), "b".to_string()],
            &[],
        );
        assert!(matches!(bad_v3, Err(FeedError::InvalidMarket { .. })));

        // CLOB sweep: bid=0.52 crosses ask=0.50 in item 0, ask=0.50 size=0 uncrosses in item 1 -> ZERO dropped events!
        let mut up = BookMaintainer::new(Outcome::Up);
        let mut dn = BookMaintainer::new(Outcome::Down);
        let snap = r#"{"event_type":"book","asset_id":"UP1","timestamp":"1782753357000","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.50","size":"10"}]}"#;
        parse_clob_ws_text(snap, "UP1", "DN1", &mut up, &mut dn, 100).unwrap();

        let sweep = r#"{"event_type":"price_change","timestamp":"1782753358000","price_changes":[{"asset_id":"UP1","price":"0.52","size":"15","side":"BUY"},{"asset_id":"UP1","price":"0.50","size":"0","side":"SELL"}]}"#;
        let out = parse_clob_ws_text(sweep, "UP1", "DN1", &mut up, &mut dn, 200).unwrap();
        assert_eq!(out.events.len(), 2);
        assert!(out.warnings.is_empty());
        assert!(!up.is_crossed());
        assert_eq!(up.best_bid().unwrap().price, MicroUsdc(520_000));
    }

    #[tokio::test]
    async fn clob_rollover_acknowledges_and_stamps_new_epoch_events() {
        let http_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let http_addr = http_listener.local_addr().unwrap();
        let ws_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let ws_addr = ws_listener.local_addr().unwrap();

        let http_srv = tokio::spawn(async move {
            loop {
                let Ok((mut sock, _)) = http_listener.accept().await else {
                    break;
                };
                tokio::spawn(async move {
                    let mut buf = [0_u8; 2048];
                    let _ = sock.read(&mut buf).await;
                    let body = r#"{"timestamp":"1782753360000","bids":[{"price":"0.48","size":"15"}],"asks":[{"price":"0.52","size":"15"}]}"#;
                    let resp = format!(
                        "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                        body.len(),
                        body
                    );
                    let _ = sock.write_all(resp.as_bytes()).await;
                });
            }
        });

        let ws_srv = tokio::spawn(async move {
            let (sock, _) = ws_listener.accept().await.unwrap();
            let mut ws = accept_async(sock).await.unwrap();
            let _ = ws.next().await; // initial subscribe UP1/DN1
            let _ = ws
                .send(Message::Text(
                    r#"{"event_type":"book","asset_id":"UP1","timestamp":"1782753357000","bids":[{"price":"0.40","size":"10"}],"asks":[{"price":"0.42","size":"10"}]}"#.into(),
                ))
                .await;
            let _ = ws
                .send(Message::Text(
                    r#"{"event_type":"book","asset_id":"DN1","timestamp":"1782753357000","bids":[{"price":"0.58","size":"10"}],"asks":[{"price":"0.60","size":"10"}]}"#.into(),
                ))
                .await;
            let _ = ws.next().await; // rollover unsubscribe UP1/DN1
            let _ = ws.next().await; // rollover subscribe UP2/DN2
            let _ = ws
                .send(Message::Text(
                    r#"{"event_type":"book","asset_id":"UP2","timestamp":"1782753361000","bids":[{"price":"0.49","size":"10"}],"asks":[{"price":"0.51","size":"10"}]}"#.into(),
                ))
                .await;
            tokio::time::sleep(Duration::from_secs(2)).await;
        });

        let http_base = format!("http://{http_addr}");
        let disc =
            GammaDiscoveryClient::with_base_urls(&http_base, &http_base, &http_base).unwrap();
        let mut cfg = ClobWsConfig::new("UP1", "DN1");
        cfg.ws_url = format!("ws://{ws_addr}");
        cfg.ping_interval = Duration::from_secs(30);
        cfg.stale_timeout = Duration::from_secs(10);

        let (prod, mut cons) = RingBuffer::new(64);
        let (htx, mut hrx) = mpsc::channel(32);
        let (ctx, crx) = mpsc::channel(8);
        let actor = ClobMarketWsActor::new(cfg, disc).unwrap();
        let handle = tokio::spawn(actor.run(prod, htx, crx));

        let mut health: Vec<&'static str> = Vec::new();
        let mut saw_initial_ready = false;
        let th = Instant::now();
        while th.elapsed() < Duration::from_secs(2) {
            if let Ok(Some(ev)) = tokio::time::timeout(Duration::from_millis(100), hrx.recv()).await
            {
                let tag = match ev {
                    FeedHealthEvent::Connected { .. } => "connected",
                    FeedHealthEvent::Ready { .. } => "ready",
                    FeedHealthEvent::Disconnected { .. } => "disconnected",
                    FeedHealthEvent::ResyncingRest { .. } => "resyncing_rest",
                    _ => continue,
                };
                health.push(tag);
                if tag == "ready" {
                    saw_initial_ready = true;
                    break;
                }
            }
        }
        assert!(saw_initial_ready, "expected initial Ready before rollover");

        // Wait for epoch-0 event from UP1.
        let mut saw_epoch0 = false;
        let t0 = Instant::now();
        while t0.elapsed() < Duration::from_secs(2) {
            if let Ok(ev) = cons.pop() {
                assert_eq!(ev.epoch(), 0);
                saw_epoch0 = true;
                break;
            }
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
        assert!(saw_epoch0, "expected epoch 0 snapshot before rollover");

        // Trigger Rollover and await ack with new epoch = 1.
        let (ack_tx, ack_rx) = tokio::sync::oneshot::channel();
        ctx.send(ClobWsCommand::Rollover {
            new_asset_id_up: "UP2".to_string(),
            new_asset_id_dn: "DN2".to_string(),
            ack: Some(ack_tx),
        })
        .await
        .unwrap();
        let new_epoch = tokio::time::timeout(Duration::from_secs(2), ack_rx)
            .await
            .unwrap()
            .unwrap();
        assert_eq!(new_epoch, 1);

        // Wait for epoch-1 events from UP2/DN2 (REST resync + WS frame).
        let mut saw_epoch1 = false;
        let t1 = Instant::now();
        while t1.elapsed() < Duration::from_secs(2) {
            while let Ok(ev) = cons.pop() {
                if ev.epoch() == 1 {
                    saw_epoch1 = true;
                }
            }
            if saw_epoch1 {
                break;
            }
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
        assert!(saw_epoch1, "expected epoch 1 event after rollover");

        // Planned rollover keeps the live stream Ready: no fault transition and no duplicate Ready.
        tokio::time::sleep(Duration::from_millis(200)).await;
        while let Ok(ev) = hrx.try_recv() {
            let tag = match ev {
                FeedHealthEvent::Connected { .. } => "connected",
                FeedHealthEvent::Ready { .. } => "ready",
                FeedHealthEvent::Disconnected { .. } => "disconnected",
                FeedHealthEvent::ResyncingRest { .. } => "resyncing_rest",
                _ => continue,
            };
            health.push(tag);
        }
        assert!(
            !health.contains(&"resyncing_rest"),
            "planned rollover must not announce a REST fault: {health:?}"
        );
        assert!(
            !health.contains(&"disconnected"),
            "planned rollover must not disconnect: {health:?}"
        );
        assert_eq!(
            health.iter().filter(|tag| **tag == "ready").count(),
            1,
            "planned rollover must not emit a duplicate Ready: {health:?}"
        );

        let _ = ctx.send(ClobWsCommand::Shutdown).await;
        let _ = handle.await;
        ws_srv.abort();
        http_srv.abort();
    }

    #[tokio::test]
    async fn clob_seamless_handover_zero_seq_gap_and_zero_disconnects() {
        let ws_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let ws_addr = ws_listener.local_addr().unwrap();
        let conn2_ready = Arc::new(tokio::sync::Notify::new());
        let conn2_ready_srv = Arc::clone(&conn2_ready);

        let srv = tokio::spawn(async move {
            // Connection 1 (active)
            let (sock1, _) = ws_listener.accept().await.unwrap();
            let mut ws1 = accept_async(sock1).await.unwrap();
            let _ = ws1.next().await; // consume subscribe
            let seq_frame = |seq: u64, exch_ts: u64, mirrored: bool| {
                let price = format!("0.{:02}", 10 + seq);
                if mirrored {
                    format!(
                        r#"{{"event_type":"price_change","timestamp":"{exch_ts}","price_changes":[{{"asset_id":"UP1","price":"{price}","size":"10","side":"BUY","epoch":"ep1","seq":{seq}}},{{"asset_id":"DN1","price":"{price}","size":"10","side":"BUY","epoch":"ep1","seq":{seq}}}]}}"#
                    )
                } else {
                    format!(
                        r#"{{"event_type":"price_change","timestamp":"{exch_ts}","price_changes":[{{"asset_id":"UP1","price":"{price}","size":"10","side":"BUY","epoch":"ep1","seq":{seq}}}]}}"#
                    )
                }
            };
            let _ = ws1
                .send(Message::Text(
                    r#"{"event_type":"book","asset_id":"UP1","timestamp":"1782753350000","bids":[{"price":"0.10","size":"10"}],"asks":[{"price":"0.90","size":"10"}]}"#.into(),
                ))
                .await;
            let _ = ws1
                .send(Message::Text(
                    r#"{"event_type":"book","asset_id":"DN1","timestamp":"1782753350000","bids":[{"price":"0.10","size":"10"}],"asks":[{"price":"0.90","size":"10"}]}"#.into(),
                ))
                .await;
            for s in 1..=5_u64 {
                let _ = ws1
                    .send(Message::Text(
                        seq_frame(s, 1_782_753_350_000 + s * 20, false).into(),
                    ))
                    .await;
            }
            // Wait past HANDOVER_COOLDOWN (500ms) so hot standby connects, and introduce >150ms queue lag.
            tokio::time::sleep(Duration::from_millis(550)).await;
            let _ = ws1
                .send(Message::Text(seq_frame(6, 1_782_753_350_120, false).into()))
                .await;
            tokio::time::sleep(Duration::from_millis(130)).await;
            let _ = ws1
                .send(Message::Text(seq_frame(7, 1_782_753_350_140, false).into()))
                .await;

            // Accept Connection 2 (standby)
            let (sock2, _) = ws_listener.accept().await.unwrap();
            let mut ws2 = accept_async(sock2).await.unwrap();
            let _ = ws2.next().await; // consume subscribe
            conn2_ready_srv.notify_one();

            // Standby sends unsequenced book + pre-cutover trade (both must be skipped), then seq 8..=15.
            let _ = ws2
                .send(Message::Text(
                    r#"{"event_type":"book","asset_id":"UP1","timestamp":"1782753351000","bids":[{"price":"0.10","size":"10"}],"asks":[{"price":"0.90","size":"10"}]}"#.into(),
                ))
                .await;
            let _ = ws2
                .send(Message::Text(
                    r#"{"event_type":"last_trade_price","asset_id":"UP1","price":"0.55","size":"5","side":"BUY","timestamp":"1782753350515"}"#.into(),
                ))
                .await;
            let _ = ws2
                .send(Message::Text(seq_frame(8, 1_782_753_350_500, false).into()))
                .await;
            let _ = ws2
                .send(Message::Text(seq_frame(9, 1_782_753_350_510, false).into()))
                .await;
            let _ = ws2
                .send(Message::Text(seq_frame(10, 1_782_753_350_520, true).into()))
                .await;
            let _ = ws2
                .send(Message::Text(seq_frame(11, 1_782_753_350_530, true).into()))
                .await;
            // Post-cutover trade on standby (must be emitted).
            let _ = ws2
                .send(Message::Text(
                    r#"{"event_type":"last_trade_price","asset_id":"UP1","price":"0.66","size":"5","side":"BUY","timestamp":"1782753350535"}"#.into(),
                ))
                .await;
            for s in 12..=15_u64 {
                let _ = ws2
                    .send(Message::Text(
                        seq_frame(s, 1_782_753_350_530 + s * 10, false).into(),
                    ))
                    .await;
            }

            // Active sends overlapping seq 8..=10 (with mirrored UP1+DN1 on 10).
            tokio::time::sleep(Duration::from_millis(40)).await;
            let _ = ws1
                .send(Message::Text(seq_frame(8, 1_782_753_350_160, false).into()))
                .await;
            let _ = ws1
                .send(Message::Text(seq_frame(9, 1_782_753_350_180, false).into()))
                .await;
            let _ = ws1
                .send(Message::Text(seq_frame(10, 1_782_753_350_200, true).into()))
                .await;

            tokio::time::sleep(Duration::from_secs(2)).await;
        });

        let disc = GammaDiscoveryClient::new().unwrap();
        let mut cfg = ClobWsConfig::new("UP1", "DN1");
        cfg.ws_url = format!("ws://{ws_addr}");
        cfg.handover_lag_threshold = Duration::from_millis(150);
        cfg.handover_lag_sustain = Duration::from_millis(100);
        cfg.ping_interval = Duration::from_secs(30);
        cfg.stale_timeout = Duration::from_secs(10);

        let (prod, mut cons) = RingBuffer::new(256);
        let (htx, mut hrx) = mpsc::channel(64);
        let (ctx, crx) = mpsc::channel(8);
        let handle = tokio::spawn(
            ClobMarketWsActor::new(cfg, disc)
                .unwrap()
                .run(prod, htx, crx),
        );

        tokio::time::timeout(Duration::from_secs(3), conn2_ready.notified())
            .await
            .expect("standby connection should be spawned");

        let mut price_changes: Vec<(Outcome, core_types::MicroUsdc)> = Vec::new();
        let mut trades: Vec<core_types::MicroUsdc> = Vec::new();
        let mut last_rx_ns = 0_u64;
        let deadline = Instant::now() + Duration::from_secs(3);
        while Instant::now() < deadline {
            while let Ok(ev) = cons.pop() {
                assert!(
                    ev.rx_mono_ns() >= last_rx_ns,
                    "rx_mono_ns must be monotonic"
                );
                last_rx_ns = ev.rx_mono_ns();
                match ev {
                    PolyMarketEvent::PriceChange { outcome, price, .. } => {
                        price_changes.push((outcome, price));
                    }
                    PolyMarketEvent::LastTrade { price, .. } => {
                        trades.push(price);
                    }
                    _ => {}
                }
            }
            if price_changes.len() >= 17 && !trades.is_empty() {
                break;
            }
            tokio::time::sleep(Duration::from_millis(10)).await;
        }

        let _ = ctx.send(ClobWsCommand::Shutdown).await;
        let stats = handle.await.unwrap().unwrap();
        srv.abort();

        let mut disconnects = 0_usize;
        while let Ok(ev) = hrx.try_recv() {
            if matches!(ev, FeedHealthEvent::Disconnected { .. }) {
                disconnects += 1;
            }
        }

        assert_eq!(
            disconnects, 0,
            "seamless handover must emit zero Disconnected events"
        );
        assert_eq!(stats.seamless_handovers, 1);
        assert_eq!(stats.reconnects, 0);
        assert_eq!(stats.ring_overflows, 0);

        let mut expected = Vec::new();
        for s in 1..=15_u64 {
            let p = core_types::MicroUsdc((10 + s) * 10_000);
            expected.push((Outcome::Up, p));
            if s == 10 || s == 11 {
                expected.push((Outcome::Down, p));
            }
        }
        assert_eq!(price_changes, expected);
        assert_eq!(trades, vec![core_types::MicroUsdc(660_000)]);
    }

    #[tokio::test]
    async fn clob_sudden_active_drop_fails_over_seamlessly_when_hot_standby_overlapped() {
        let ws_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let ws_addr = ws_listener.local_addr().unwrap();
        let conn2_ready = Arc::new(tokio::sync::Notify::new());
        let conn2_ready_srv = Arc::clone(&conn2_ready);

        let srv = tokio::spawn(async move {
            let seq_frame = |seq: u64, exch_ts: u64| {
                let price = format!("0.{:02}", 10 + seq);
                format!(
                    r#"{{"event_type":"price_change","timestamp":"{exch_ts}","price_changes":[{{"asset_id":"UP1","price":"{price}","size":"10","side":"BUY","epoch":"ep1","seq":{seq}}}]}}"#
                )
            };

            let (sock1, _) = ws_listener.accept().await.unwrap();
            let mut ws1 = accept_async(sock1).await.unwrap();
            let _ = ws1.next().await;
            for s in 1..=5_u64 {
                let _ = ws1
                    .send(Message::Text(
                        seq_frame(s, 1_782_753_350_000 + s * 20).into(),
                    ))
                    .await;
            }
            tokio::time::sleep(Duration::from_millis(550)).await;
            let _ = ws1
                .send(Message::Text(seq_frame(6, 1_782_753_350_600).into()))
                .await;

            // Hot standby connects with zero lag.
            let (sock2, _) = ws_listener.accept().await.unwrap();
            let mut ws2 = accept_async(sock2).await.unwrap();
            let _ = ws2.next().await;
            conn2_ready_srv.notify_one();

            // Active advances to seq=10; standby overlaps at seq=8..=15.
            for s in 7..=10_u64 {
                let _ = ws1
                    .send(Message::Text(
                        seq_frame(s, 1_782_753_350_600 + s * 10).into(),
                    ))
                    .await;
            }
            for s in 8..=15_u64 {
                let _ = ws2
                    .send(Message::Text(
                        seq_frame(s, 1_782_753_350_600 + s * 10).into(),
                    ))
                    .await;
            }
            tokio::time::sleep(Duration::from_millis(50)).await;

            // Sudden active drop with zero warning!
            let _ = ws1.close(None).await;
            drop(ws1);

            tokio::time::sleep(Duration::from_secs(2)).await;
        });

        let disc = GammaDiscoveryClient::new().unwrap();
        let mut cfg = ClobWsConfig::new("UP1", "DN1");
        cfg.ws_url = format!("ws://{ws_addr}");
        cfg.handover_lag_threshold = Duration::from_millis(5_000);
        cfg.handover_lag_sustain = Duration::from_millis(5_000);
        cfg.ping_interval = Duration::from_secs(30);
        cfg.stale_timeout = Duration::from_secs(10);

        let (prod, mut cons) = RingBuffer::new(256);
        let (htx, mut hrx) = mpsc::channel(64);
        let (ctx, crx) = mpsc::channel(8);
        let handle = tokio::spawn(
            ClobMarketWsActor::new(cfg, disc)
                .unwrap()
                .run(prod, htx, crx),
        );

        tokio::time::timeout(Duration::from_secs(3), conn2_ready.notified())
            .await
            .expect("hot standby should connect");

        let mut prices = Vec::new();
        let deadline = Instant::now() + Duration::from_secs(3);
        while Instant::now() < deadline {
            while let Ok(ev) = cons.pop() {
                if let PolyMarketEvent::PriceChange { price, .. } = ev {
                    prices.push(price);
                }
            }
            if prices.len() >= 15 {
                break;
            }
            tokio::time::sleep(Duration::from_millis(10)).await;
        }

        let _ = ctx.send(ClobWsCommand::Shutdown).await;
        let stats = handle.await.unwrap().unwrap();
        srv.abort();

        let mut disconnects = 0_usize;
        while let Ok(ev) = hrx.try_recv() {
            if matches!(ev, FeedHealthEvent::Disconnected { .. }) {
                disconnects += 1;
            }
        }
        assert_eq!(disconnects, 0);
        assert_eq!(stats.seamless_handovers, 1);
        assert_eq!(stats.reconnects, 0);
        let expected: Vec<_> = (1..=15_u64)
            .map(|s| core_types::MicroUsdc((10 + s) * 10_000))
            .collect();
        assert_eq!(prices, expected);
    }

    #[tokio::test]
    async fn clob_active_disconnect_before_standby_overlap_still_emits_disconnected() {
        let ws_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let ws_addr = ws_listener.local_addr().unwrap();

        let srv = tokio::spawn(async move {
            let (sock1, _) = ws_listener.accept().await.unwrap();
            let mut ws1 = accept_async(sock1).await.unwrap();
            let _ = ws1.next().await;
            let _ = ws1
                .send(Message::Text(
                    r#"{"event_type":"price_change","timestamp":"1782753350000","price_changes":[{"asset_id":"UP1","price":"0.11","size":"10","side":"BUY","epoch":"ep1","seq":1}]}"#.into(),
                ))
                .await;
            tokio::time::sleep(Duration::from_millis(260)).await;
            let _ = ws1
                .send(Message::Text(
                    r#"{"event_type":"price_change","timestamp":"1782753350020","price_changes":[{"asset_id":"UP1","price":"0.12","size":"10","side":"BUY","epoch":"ep1","seq":2}]}"#.into(),
                ))
                .await;
            tokio::time::sleep(Duration::from_millis(130)).await;
            let _ = ws1
                .send(Message::Text(
                    r#"{"event_type":"price_change","timestamp":"1782753350040","price_changes":[{"asset_id":"UP1","price":"0.13","size":"10","side":"BUY","epoch":"ep1","seq":3}]}"#.into(),
                ))
                .await;

            // Accept standby at seq=20 (cannot overlap with active seq=3), then drop active!
            let (sock2, _) = ws_listener.accept().await.unwrap();
            let mut ws2 = accept_async(sock2).await.unwrap();
            let _ = ws2.next().await;
            let _ = ws2
                .send(Message::Text(
                    r#"{"event_type":"price_change","timestamp":"1782753350500","price_changes":[{"asset_id":"UP1","price":"0.30","size":"10","side":"BUY","epoch":"ep1","seq":20}]}"#.into(),
                ))
                .await;
            tokio::time::sleep(Duration::from_millis(30)).await;
            let _ = ws1.close(None).await;
            drop(ws1);

            tokio::time::sleep(Duration::from_secs(2)).await;
        });

        let disc = GammaDiscoveryClient::new().unwrap();
        let mut cfg = ClobWsConfig::new("UP1", "DN1");
        cfg.ws_url = format!("ws://{ws_addr}");
        cfg.handover_lag_threshold = Duration::from_millis(150);
        cfg.handover_lag_sustain = Duration::from_millis(100);
        cfg.reconnect_backoff = Duration::from_secs(5);
        cfg.ping_interval = Duration::from_secs(30);

        let (prod, _cons) = RingBuffer::new(64);
        let (htx, mut hrx) = mpsc::channel(64);
        let (ctx, crx) = mpsc::channel(8);
        let handle = tokio::spawn(
            ClobMarketWsActor::new(cfg, disc)
                .unwrap()
                .run(prod, htx, crx),
        );

        let mut saw_disconnected = false;
        let deadline = Instant::now() + Duration::from_secs(3);
        while Instant::now() < deadline {
            if let Ok(Some(ev)) = tokio::time::timeout(Duration::from_millis(100), hrx.recv()).await
                && matches!(ev, FeedHealthEvent::Disconnected { .. })
            {
                saw_disconnected = true;
                break;
            }
        }
        let _ = ctx.send(ClobWsCommand::Shutdown).await;
        let stats = handle.await.unwrap().unwrap();
        srv.abort();

        assert!(
            saw_disconnected,
            "must emit Disconnected when active drops before overlap"
        );
        assert_eq!(stats.seamless_handovers, 0);
    }

    #[tokio::test]
    async fn clob_standby_connect_failure_does_not_disrupt_active_stream() {
        let ws_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let ws_addr = ws_listener.local_addr().unwrap();

        let srv = tokio::spawn(async move {
            let (sock1, _) = ws_listener.accept().await.unwrap();
            let mut ws1 = accept_async(sock1).await.unwrap();
            let _ = ws1.next().await;
            let _ = ws1
                .send(Message::Text(
                    r#"{"event_type":"price_change","timestamp":"1782753350000","price_changes":[{"asset_id":"UP1","price":"0.11","size":"10","side":"BUY","epoch":"ep1","seq":1}]}"#.into(),
                ))
                .await;
            tokio::time::sleep(Duration::from_millis(550)).await;
            let _ = ws1
                .send(Message::Text(
                    r#"{"event_type":"price_change","timestamp":"1782753350020","price_changes":[{"asset_id":"UP1","price":"0.12","size":"10","side":"BUY","epoch":"ep1","seq":2}]}"#.into(),
                ))
                .await;
            tokio::time::sleep(Duration::from_millis(130)).await;
            let _ = ws1
                .send(Message::Text(
                    r#"{"event_type":"price_change","timestamp":"1782753350040","price_changes":[{"asset_id":"UP1","price":"0.13","size":"10","side":"BUY","epoch":"ep1","seq":3}]}"#.into(),
                ))
                .await;

            // Accept standby socket and immediately drop it before WS handshake.
            let (sock2, _) = ws_listener.accept().await.unwrap();
            drop(sock2);

            // Active continues streaming cleanly.
            tokio::time::sleep(Duration::from_millis(50)).await;
            let _ = ws1
                .send(Message::Text(
                    r#"{"event_type":"price_change","timestamp":"1782753350300","price_changes":[{"asset_id":"UP1","price":"0.14","size":"10","side":"BUY","epoch":"ep1","seq":4}]}"#.into(),
                ))
                .await;
            tokio::time::sleep(Duration::from_secs(2)).await;
        });

        let disc = GammaDiscoveryClient::new().unwrap();
        let mut cfg = ClobWsConfig::new("UP1", "DN1");
        cfg.ws_url = format!("ws://{ws_addr}");
        cfg.handover_lag_threshold = Duration::from_millis(150);
        cfg.handover_lag_sustain = Duration::from_millis(100);
        cfg.ping_interval = Duration::from_secs(30);

        let (prod, mut cons) = RingBuffer::new(64);
        let (htx, mut hrx) = mpsc::channel(64);
        let (ctx, crx) = mpsc::channel(8);
        let handle = tokio::spawn(
            ClobMarketWsActor::new(cfg, disc)
                .unwrap()
                .run(prod, htx, crx),
        );

        let mut count = 0_usize;
        let deadline = Instant::now() + Duration::from_secs(2);
        while Instant::now() < deadline {
            while cons.pop().is_ok() {
                count += 1;
            }
            if count >= 4 {
                break;
            }
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
        let _ = ctx.send(ClobWsCommand::Shutdown).await;
        let stats = handle.await.unwrap().unwrap();
        srv.abort();

        let mut disconnects = 0_usize;
        while let Ok(ev) = hrx.try_recv() {
            if matches!(ev, FeedHealthEvent::Disconnected { .. }) {
                disconnects += 1;
            }
        }
        assert_eq!(count, 4);
        assert_eq!(disconnects, 0);
        assert_eq!(stats.seamless_handovers, 0);
        assert_eq!(stats.reconnects, 0);
    }

    #[tokio::test]
    async fn clob_pre_cliff_frame_budget_rotates_with_zero_lag() {
        let ws_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let ws_addr = ws_listener.local_addr().unwrap();
        let conn2_ready = Arc::new(tokio::sync::Notify::new());
        let conn2_ready_srv = Arc::clone(&conn2_ready);

        let srv = tokio::spawn(async move {
            let seq_frame = |seq: u64| {
                format!(
                    r#"{{"event_type":"price_change","timestamp":"1782753350000","price_changes":[{{"asset_id":"UP1","price":"0.50","size":"10","side":"BUY","epoch":"ep1","seq":{seq}}}]}}"#
                )
            };

            let (sock1, _) = ws_listener.accept().await.unwrap();
            let mut ws1 = accept_async(sock1).await.unwrap();
            let _ = ws1.next().await;

            // Send initial frames (>= STANDBY_SPAWN_FRAMES=1) with constant timestamp (0 lag).
            for s in 1..=700_u64 {
                let _ = ws1.send(Message::Text(seq_frame(s).into())).await;
            }

            // Standby connects right away.
            let (sock2, _) = ws_listener.accept().await.unwrap();
            let mut ws2 = accept_async(sock2).await.unwrap();
            let _ = ws2.next().await;
            conn2_ready_srv.notify_one();

            // Active continues up to seq=ACTIVE_ROTATE_FRAMES+50; standby overlaps at seq=1_500..=ACTIVE_ROTATE_FRAMES+100.
            let rotate_at = crate::clob_handover::ACTIVE_ROTATE_FRAMES;
            let active_end = rotate_at + 50;
            let standby_end = rotate_at + 100;
            for s in 701..=active_end {
                let _ = ws1.send(Message::Text(seq_frame(s).into())).await;
            }
            for s in 1_500..=standby_end {
                let _ = ws2.send(Message::Text(seq_frame(s).into())).await;
            }
            tokio::time::sleep(Duration::from_secs(2)).await;
        });

        let disc = GammaDiscoveryClient::new().unwrap();
        let mut cfg = ClobWsConfig::new("UP1", "DN1");
        cfg.ws_url = format!("ws://{ws_addr}");
        // Huge lag threshold so ONLY the pre-cliff frame budget can trigger rotation.
        cfg.handover_lag_threshold = Duration::from_secs(60);
        cfg.handover_lag_sustain = Duration::from_secs(60);
        cfg.ping_interval = Duration::from_secs(30);

        let (prod, mut cons) = RingBuffer::new(8192);
        let (htx, mut hrx) = mpsc::channel(64);
        let (ctx, crx) = mpsc::channel(8);
        let handle = tokio::spawn(
            ClobMarketWsActor::new(cfg, disc)
                .unwrap()
                .run(prod, htx, crx),
        );

        tokio::time::timeout(Duration::from_secs(3), conn2_ready.notified())
            .await
            .expect("standby should spawn via STANDBY_SPAWN_FRAMES");

        let expected_total =
            usize::try_from(crate::clob_handover::ACTIVE_ROTATE_FRAMES + 100).unwrap();
        let mut count = 0_usize;
        let deadline = Instant::now() + Duration::from_secs(5);
        while Instant::now() < deadline {
            while cons.pop().is_ok() {
                count += 1;
            }
            if count >= expected_total {
                break;
            }
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
        let _ = ctx.send(ClobWsCommand::Shutdown).await;
        let stats = handle.await.unwrap().unwrap();
        srv.abort();

        let mut disconnects = 0_usize;
        while let Ok(ev) = hrx.try_recv() {
            if matches!(ev, FeedHealthEvent::Disconnected { .. }) {
                disconnects += 1;
            }
        }
        assert_eq!(count, expected_total);
        assert_eq!(disconnects, 0);
        assert_eq!(stats.seamless_handovers, 1);
        assert_eq!(stats.reconnects, 0);
    }

    #[test]
    fn clob_malformed_seq_metadata_preserves_valid_book_and_price_change_events() {
        let mut up = BookMaintainer::new(Outcome::Up);
        let mut dn = BookMaintainer::new(Outcome::Down);
        let arr = r#"[
            {"event_type":"book","asset_id":"UP1","timestamp":"1782753350000","epoch":123,"seq":"n/a","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]},
            {"event_type":"price_change","timestamp":"1782753350010","price_changes":[{"asset_id":"UP1","price":"0.49","size":"15","side":"BUY","epoch":{"bad":true},"seq":"bad"}]}
        ]"#;
        let out = parse_clob_ws_text(arr, "UP1", "DN1", &mut up, &mut dn, 100).unwrap();
        assert_eq!(out.events.len(), 2);
        assert!(out.warnings.is_empty());
        assert!(crate::clob_handover::extract_frame_seq_span(arr).is_none());
    }

    #[tokio::test]
    async fn clob_boundary_trade_dedup_suppresses_active_duplicate_and_keeps_unseen() {
        let ws_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let ws_addr = ws_listener.local_addr().unwrap();
        let conn2_ready = Arc::new(tokio::sync::Notify::new());
        let conn2_ready_srv = Arc::clone(&conn2_ready);

        let srv = tokio::spawn(async move {
            let seq_frame = |seq: u64, exch_ts: u64| {
                format!(
                    r#"{{"event_type":"price_change","timestamp":"{exch_ts}","price_changes":[{{"asset_id":"UP1","price":"0.50","size":"10","side":"BUY","epoch":"ep1","seq":{seq}}}]}}"#
                )
            };
            let (sock1, _) = ws_listener.accept().await.unwrap();
            let mut ws1 = accept_async(sock1).await.unwrap();
            let _ = ws1.next().await;
            for s in 1..=5_u64 {
                let _ = ws1
                    .send(Message::Text(
                        seq_frame(s, 1_782_753_350_000 + s * 10).into(),
                    ))
                    .await;
            }
            tokio::time::sleep(Duration::from_millis(550)).await;
            let _ = ws1
                .send(Message::Text(seq_frame(6, 1_782_753_350_600).into()))
                .await;

            let (sock2, _) = ws_listener.accept().await.unwrap();
            let mut ws2 = accept_async(sock2).await.unwrap();
            let _ = ws2.next().await;
            conn2_ready_srv.notify_one();

            // Active delivers seq=10, then trade1 (0.51), then closes.
            for s in 7..=10_u64 {
                let _ = ws1
                    .send(Message::Text(
                        seq_frame(s, 1_782_753_350_600 + s * 10).into(),
                    ))
                    .await;
            }
            let _ = ws1
                .send(Message::Text(
                    r#"{"event_type":"last_trade_price","asset_id":"UP1","price":"0.51","size":"5","side":"BUY","timestamp":"1782753350705"}"#.into(),
                ))
                .await;

            // Standby overlaps at seq=8..=10, has BOTH trade1 (0.51 duplicate) AND trade2 (0.52 unseen by active), then seq=11.
            for s in 8..=10_u64 {
                let _ = ws2
                    .send(Message::Text(
                        seq_frame(s, 1_782_753_350_600 + s * 10).into(),
                    ))
                    .await;
            }
            let _ = ws2
                .send(Message::Text(
                    r#"{"event_type":"last_trade_price","asset_id":"UP1","price":"0.51","size":"5","side":"BUY","timestamp":"1782753350705"}"#.into(),
                ))
                .await;
            let _ = ws2
                .send(Message::Text(
                    r#"{"event_type":"last_trade_price","asset_id":"UP1","price":"0.52","size":"5","side":"BUY","timestamp":"1782753350706"}"#.into(),
                ))
                .await;
            tokio::time::sleep(Duration::from_millis(40)).await;
            let _ = ws1.close(None).await;
            drop(ws1);

            tokio::time::sleep(Duration::from_millis(40)).await;
            let _ = ws2
                .send(Message::Text(seq_frame(11, 1_782_753_350_710).into()))
                .await;
            tokio::time::sleep(Duration::from_secs(2)).await;
        });

        let disc = GammaDiscoveryClient::new().unwrap();
        let mut cfg = ClobWsConfig::new("UP1", "DN1");
        cfg.ws_url = format!("ws://{ws_addr}");
        cfg.handover_lag_threshold = Duration::from_secs(60);
        cfg.handover_lag_sustain = Duration::from_secs(60);
        cfg.ping_interval = Duration::from_secs(30);

        let (prod, mut cons) = RingBuffer::new(256);
        let (htx, _hrx) = mpsc::channel(64);
        let (ctx, crx) = mpsc::channel(8);
        let handle = tokio::spawn(
            ClobMarketWsActor::new(cfg, disc)
                .unwrap()
                .run(prod, htx, crx),
        );

        tokio::time::timeout(Duration::from_secs(3), conn2_ready.notified())
            .await
            .expect("hot standby should connect");

        let mut trades = Vec::new();
        let mut pcs = 0_usize;
        let deadline = Instant::now() + Duration::from_secs(3);
        while Instant::now() < deadline {
            while let Ok(ev) = cons.pop() {
                match ev {
                    PolyMarketEvent::LastTrade { price, .. } => trades.push(price),
                    PolyMarketEvent::PriceChange { .. } => pcs += 1,
                    _ => {}
                }
            }
            if pcs >= 11 && trades.len() >= 2 {
                break;
            }
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
        let _ = ctx.send(ClobWsCommand::Shutdown).await;
        let stats = handle.await.unwrap().unwrap();
        srv.abort();

        assert_eq!(stats.seamless_handovers, 1);
        assert_eq!(
            trades,
            vec![
                core_types::MicroUsdc(510_000),
                core_types::MicroUsdc(520_000)
            ]
        );
    }

    #[tokio::test]
    async fn clob_stale_active_promotes_aligned_standby_without_disconnect() {
        let ws_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let ws_addr = ws_listener.local_addr().unwrap();
        let conn2_ready = Arc::new(tokio::sync::Notify::new());
        let conn2_ready_srv = Arc::clone(&conn2_ready);

        let srv = tokio::spawn(async move {
            let seq_frame = |seq: u64| {
                format!(
                    r#"{{"event_type":"price_change","timestamp":"1782753350000","price_changes":[{{"asset_id":"UP1","price":"0.50","size":"10","side":"BUY","epoch":"ep1","seq":{seq}}}]}}"#
                )
            };
            let (sock1, _) = ws_listener.accept().await.unwrap();
            let mut ws1 = accept_async(sock1).await.unwrap();
            let _ = ws1.next().await;
            for s in 1..=5_u64 {
                let _ = ws1.send(Message::Text(seq_frame(s).into())).await;
            }
            tokio::time::sleep(Duration::from_millis(550)).await;
            let _ = ws1.send(Message::Text(seq_frame(6).into())).await;

            let (sock2, _) = ws_listener.accept().await.unwrap();
            let mut ws2 = accept_async(sock2).await.unwrap();
            let _ = ws2.next().await;
            conn2_ready_srv.notify_one();

            // Standby overlaps at seq=6..=7 (under STANDBY_AHEAD_SEQS=25) while active goes completely silent.
            let _ = ws2.send(Message::Text(seq_frame(6).into())).await;
            let _ = ws2.send(Message::Text(seq_frame(7).into())).await;
            tokio::time::sleep(Duration::from_secs(3)).await;
        });

        let disc = GammaDiscoveryClient::new().unwrap();
        let mut cfg = ClobWsConfig::new("UP1", "DN1");
        cfg.ws_url = format!("ws://{ws_addr}");
        cfg.stale_timeout = Duration::from_millis(700);
        cfg.handover_lag_threshold = Duration::from_secs(60);
        cfg.handover_lag_sustain = Duration::from_secs(60);
        cfg.ping_interval = Duration::from_secs(30);

        let (prod, mut cons) = RingBuffer::new(128);
        let (htx, mut hrx) = mpsc::channel(64);
        let (ctx, crx) = mpsc::channel(8);
        let handle = tokio::spawn(
            ClobMarketWsActor::new(cfg, disc)
                .unwrap()
                .run(prod, htx, crx),
        );

        tokio::time::timeout(Duration::from_secs(3), conn2_ready.notified())
            .await
            .expect("hot standby should connect");

        let mut pcs = 0_usize;
        let deadline = Instant::now() + Duration::from_secs(3);
        while Instant::now() < deadline {
            while let Ok(ev) = cons.pop() {
                if matches!(ev, PolyMarketEvent::PriceChange { .. }) {
                    pcs += 1;
                }
            }
            if pcs >= 7 {
                break;
            }
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
        let _ = ctx.send(ClobWsCommand::Shutdown).await;
        let stats = handle.await.unwrap().unwrap();
        srv.abort();

        let mut disconnects = 0_usize;
        let mut stales = 0_usize;
        while let Ok(ev) = hrx.try_recv() {
            match ev {
                FeedHealthEvent::Disconnected { .. } => disconnects += 1,
                FeedHealthEvent::StaleTimeout { .. } => stales += 1,
                _ => {}
            }
        }
        assert_eq!(pcs, 7);
        assert_eq!(disconnects, 0);
        assert_eq!(stales, 0);
        assert_eq!(stats.seamless_handovers, 1);
    }

    #[tokio::test]
    async fn clob_epoch_change_requires_new_overlap_proof() {
        let ws_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let ws_addr = ws_listener.local_addr().unwrap();
        let conn2_ready = Arc::new(tokio::sync::Notify::new());
        let conn2_ready_srv = Arc::clone(&conn2_ready);

        let srv = tokio::spawn(async move {
            let seq_frame = |ep: &str, seq: u64| {
                format!(
                    r#"{{"event_type":"price_change","timestamp":"1782753350000","price_changes":[{{"asset_id":"UP1","price":"0.50","size":"10","side":"BUY","epoch":"{ep}","seq":{seq}}}]}}"#
                )
            };
            let (sock1, _) = ws_listener.accept().await.unwrap();
            let mut ws1 = accept_async(sock1).await.unwrap();
            let _ = ws1.next().await;
            for s in 1..=5_u64 {
                let _ = ws1.send(Message::Text(seq_frame("epA", s).into())).await;
            }
            tokio::time::sleep(Duration::from_millis(550)).await;
            let _ = ws1.send(Message::Text(seq_frame("epA", 6).into())).await;

            let (sock2, _) = ws_listener.accept().await.unwrap();
            let mut ws2 = accept_async(sock2).await.unwrap();
            let _ = ws2.next().await;
            conn2_ready_srv.notify_one();

            // Standby overlaps in epA at seq=6, then publisher restarts into epB!
            // Active reaches epB/10 while standby starts epB at seq=40 (gap 11..39 in epB).
            let _ = ws2.send(Message::Text(seq_frame("epA", 6).into())).await;
            let _ = ws1.send(Message::Text(seq_frame("epB", 10).into())).await;
            let _ = ws2.send(Message::Text(seq_frame("epB", 40).into())).await;
            tokio::time::sleep(Duration::from_millis(40)).await;
            let _ = ws1.close(None).await;
            drop(ws1);

            tokio::time::sleep(Duration::from_secs(2)).await;
        });

        let disc = GammaDiscoveryClient::new().unwrap();
        let mut cfg = ClobWsConfig::new("UP1", "DN1");
        cfg.ws_url = format!("ws://{ws_addr}");
        cfg.reconnect_backoff = Duration::from_secs(5);
        cfg.ping_interval = Duration::from_secs(30);

        let (prod, _cons) = RingBuffer::new(128);
        let (htx, mut hrx) = mpsc::channel(64);
        let (ctx, crx) = mpsc::channel(8);
        let handle = tokio::spawn(
            ClobMarketWsActor::new(cfg, disc)
                .unwrap()
                .run(prod, htx, crx),
        );

        tokio::time::timeout(Duration::from_secs(3), conn2_ready.notified())
            .await
            .expect("hot standby should connect");

        let mut saw_disconnected = false;
        let deadline = Instant::now() + Duration::from_secs(3);
        while Instant::now() < deadline {
            if let Ok(Some(FeedHealthEvent::Disconnected { .. })) =
                tokio::time::timeout(Duration::from_millis(100), hrx.recv()).await
            {
                saw_disconnected = true;
                break;
            }
        }
        let _ = ctx.send(ClobWsCommand::Shutdown).await;
        let stats = handle.await.unwrap().unwrap();
        srv.abort();

        assert!(
            saw_disconnected,
            "must emit Disconnected when epoch changes without overlap proof in new epoch"
        );
        assert_eq!(stats.seamless_handovers, 0);
    }

    #[tokio::test]
    async fn clob_disconnect_before_overlap_recovers_via_standby_snapshots_without_disconnect() {
        let ws_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let ws_addr = ws_listener.local_addr().unwrap();
        let conn2_ready = Arc::new(tokio::sync::Notify::new());
        let conn2_ready_srv = Arc::clone(&conn2_ready);

        let srv = tokio::spawn(async move {
            let book_pair = r#"[
                {"event_type":"book","asset_id":"UP1","timestamp":"1782753350000","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]},
                {"event_type":"book","asset_id":"DN1","timestamp":"1782753350000","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]}
            ]"#;
            let standby_book_pair = r#"[
                {"event_type":"book","asset_id":"UP1","timestamp":"1782753350020","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]},
                {"event_type":"book","asset_id":"DN1","timestamp":"1782753350020","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]}
            ]"#;
            let seq_frame = |seq: u64| {
                format!(
                    r#"{{"event_type":"price_change","timestamp":"1782753350010","price_changes":[{{"asset_id":"UP1","price":"0.49","size":"10","side":"BUY","epoch":"ep1","seq":{seq}}}]}}"#
                )
            };

            let (sock1, _) = ws_listener.accept().await.unwrap();
            let mut ws1 = accept_async(sock1).await.unwrap();
            let _ = ws1.next().await;
            let _ = ws1.send(Message::Text(book_pair.into())).await;
            for s in 1..=3_u64 {
                let _ = ws1.send(Message::Text(seq_frame(s).into())).await;
            }

            // Standby connects at seq=100 (un-overlapped!) with both initial Up/Down book snapshots.
            let (sock2, _) = ws_listener.accept().await.unwrap();
            let mut ws2 = accept_async(sock2).await.unwrap();
            let _ = ws2.next().await;
            conn2_ready_srv.notify_one();
            let _ = ws2.send(Message::Text(standby_book_pair.into())).await;
            let _ = ws2.send(Message::Text(seq_frame(100).into())).await;
            let _ = ws2.send(Message::Text(seq_frame(101).into())).await;

            // Active drops immediately before overlap.
            tokio::time::sleep(Duration::from_millis(50)).await;
            let _ = ws1.close(None).await;
            drop(ws1);

            tokio::time::sleep(Duration::from_millis(40)).await;
            let _ = ws2.send(Message::Text(seq_frame(102).into())).await;
            tokio::time::sleep(Duration::from_secs(2)).await;
        });

        let disc = GammaDiscoveryClient::new().unwrap();
        let mut cfg = ClobWsConfig::new("UP1", "DN1");
        cfg.ws_url = format!("ws://{ws_addr}");
        cfg.ping_interval = Duration::from_secs(30);

        let (prod, mut cons) = RingBuffer::new(256);
        let (htx, mut hrx) = mpsc::channel(64);
        let (ctx, crx) = mpsc::channel(8);
        let handle = tokio::spawn(
            ClobMarketWsActor::new(cfg, disc)
                .unwrap()
                .run(prod, htx, crx),
        );

        tokio::time::timeout(Duration::from_secs(3), conn2_ready.notified())
            .await
            .expect("standby should connect");

        let mut books = 0_usize;
        let mut pcs = 0_usize;
        let deadline = Instant::now() + Duration::from_secs(3);
        while Instant::now() < deadline {
            while let Ok(ev) = cons.pop() {
                match ev {
                    PolyMarketEvent::BookSnapshot { .. } => books += 1,
                    PolyMarketEvent::PriceChange { .. } => pcs += 1,
                    _ => {}
                }
            }
            if books >= 4 && pcs >= 6 {
                break;
            }
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
        let _ = ctx.send(ClobWsCommand::Shutdown).await;
        let stats = handle.await.unwrap().unwrap();
        srv.abort();

        let mut disconnects = 0_usize;
        let mut resyncs = 0_usize;
        while let Ok(ev) = hrx.try_recv() {
            match ev {
                FeedHealthEvent::Disconnected { .. } => disconnects += 1,
                FeedHealthEvent::ResyncingRest { .. } => resyncs += 1,
                _ => {}
            }
        }
        assert_eq!(books, 4);
        assert_eq!(pcs, 6);
        assert_eq!(disconnects, 0);
        assert_eq!(resyncs, 0);
        assert_eq!(stats.reconnects, 0);
        assert_eq!(stats.seamless_handovers, 0);
    }

    #[tokio::test]
    async fn clob_degraded_active_behind_standby_promotes_via_snapshots_without_disconnect() {
        let ws_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let ws_addr = ws_listener.local_addr().unwrap();
        let conn2_ready = Arc::new(tokio::sync::Notify::new());
        let conn2_ready_srv = Arc::clone(&conn2_ready);

        let srv = tokio::spawn(async move {
            let book_pair = r#"[
                {"event_type":"book","asset_id":"UP1","timestamp":"1782753350000","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]},
                {"event_type":"book","asset_id":"DN1","timestamp":"1782753350000","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]}
            ]"#;
            let standby_book_pair = r#"[
                {"event_type":"book","asset_id":"UP1","timestamp":"1782753350020","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]},
                {"event_type":"book","asset_id":"DN1","timestamp":"1782753350020","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]}
            ]"#;
            let seq_frame = |seq: u64| {
                format!(
                    r#"{{"event_type":"price_change","timestamp":"1782753350010","price_changes":[{{"asset_id":"UP1","price":"0.49","size":"10","side":"BUY","epoch":"ep1","seq":{seq}}}]}}"#
                )
            };

            let (sock1, _) = ws_listener.accept().await.unwrap();
            let mut ws1 = accept_async(sock1).await.unwrap();
            let _ = ws1.next().await;
            let _ = ws1.send(Message::Text(book_pair.into())).await;
            for s in 1..=5_u64 {
                let _ = ws1.send(Message::Text(seq_frame(s).into())).await;
            }

            // Standby starts far ahead (seq 2000..) with initial Up/Down snapshots and advances >1500 seqs ahead for >1.2s.
            let (sock2, _) = ws_listener.accept().await.unwrap();
            let mut ws2 = accept_async(sock2).await.unwrap();
            let _ = ws2.next().await;
            conn2_ready_srv.notify_one();
            let _ = ws2.send(Message::Text(standby_book_pair.into())).await;
            let _ = ws2.send(Message::Text(seq_frame(2000).into())).await;
            let _ = ws2.send(Message::Text(seq_frame(2001).into())).await;

            // Keep active socket open and alive (no disconnect) while standby sustains lead past 1.2s.
            tokio::time::sleep(Duration::from_millis(1350)).await;
            let _ = ws2.send(Message::Text(seq_frame(2002).into())).await;
            tokio::time::sleep(Duration::from_secs(5)).await;
        });

        let disc = GammaDiscoveryClient::new().unwrap();
        let mut cfg = ClobWsConfig::new("UP1", "DN1");
        cfg.ws_url = format!("ws://{ws_addr}");
        cfg.stale_timeout = Duration::from_secs(30);
        cfg.handover_lag_threshold = Duration::from_secs(60);
        cfg.handover_lag_sustain = Duration::from_secs(60);
        cfg.ping_interval = Duration::from_secs(30);

        let (prod, mut cons) = RingBuffer::new(256);
        let (htx, mut hrx) = mpsc::channel(64);
        let (ctx, crx) = mpsc::channel(8);
        let handle = tokio::spawn(
            ClobMarketWsActor::new(cfg, disc)
                .unwrap()
                .run(prod, htx, crx),
        );

        tokio::time::timeout(Duration::from_secs(3), conn2_ready.notified())
            .await
            .expect("standby should connect");

        let mut books = 0_usize;
        let mut pcs = 0_usize;
        let deadline = Instant::now() + Duration::from_secs(4);
        while Instant::now() < deadline {
            while let Ok(ev) = cons.pop() {
                match ev {
                    PolyMarketEvent::BookSnapshot { .. } => books += 1,
                    PolyMarketEvent::PriceChange { .. } => pcs += 1,
                    _ => {}
                }
            }
            if books >= 4 && pcs >= 8 {
                break;
            }
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
        let _ = ctx.send(ClobWsCommand::Shutdown).await;
        let stats = handle.await.unwrap().unwrap();
        srv.abort();

        let mut disconnects = 0_usize;
        let mut resyncs = 0_usize;
        while let Ok(ev) = hrx.try_recv() {
            match ev {
                FeedHealthEvent::Disconnected { .. } => disconnects += 1,
                FeedHealthEvent::ResyncingRest { .. } => resyncs += 1,
                _ => {}
            }
        }
        assert_eq!(books, 4);
        assert_eq!(pcs, 8);
        assert_eq!(disconnects, 0);
        assert_eq!(resyncs, 0);
        assert_eq!(stats.reconnects, 0);
        assert_eq!(stats.seamless_handovers, 0);
        assert_eq!(stats.stale_timeouts, 0);
    }

    #[tokio::test]
    async fn clob_snapshot_replay_uses_latest_book_pair_without_ring_overflow() {
        let ws_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let ws_addr = ws_listener.local_addr().unwrap();
        let conn2_ready = Arc::new(tokio::sync::Notify::new());
        let conn2_ready_srv = Arc::clone(&conn2_ready);

        let srv = tokio::spawn(async move {
            let book_pair = r#"[
                {"event_type":"book","asset_id":"UP1","timestamp":"1782753350000","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]},
                {"event_type":"book","asset_id":"DN1","timestamp":"1782753350000","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]}
            ]"#;
            let seq_frame = |seq: u64| {
                format!(
                    r#"{{"event_type":"price_change","timestamp":"1782753350010","price_changes":[{{"asset_id":"UP1","price":"0.49","size":"10","side":"BUY","epoch":"ep1","seq":{seq}}}]}}"#
                )
            };

            let (sock1, _) = ws_listener.accept().await.unwrap();
            let mut ws1 = accept_async(sock1).await.unwrap();
            let _ = ws1.next().await;
            let _ = ws1.send(Message::Text(book_pair.into())).await;
            for s in 1..=3_u64 {
                let _ = ws1.send(Message::Text(seq_frame(s).into())).await;
            }

            let (sock2, _) = ws_listener.accept().await.unwrap();
            let mut ws2 = accept_async(sock2).await.unwrap();
            let _ = ws2.next().await;
            conn2_ready_srv.notify_one();
            // Old snapshot pair at the head, ahead-of-active deltas, then a fresh pair and 40 deltas.
            let old_book_pair = book_pair.replace("1782753350000", "1782753340000");
            let fresh_book_pair = book_pair.replace("1782753350000", "1782753350020");
            let _ = ws2.send(Message::Text(old_book_pair.into())).await;
            for s in 100..=109_u64 {
                let _ = ws2.send(Message::Text(seq_frame(s).into())).await;
            }
            let _ = ws2.send(Message::Text(fresh_book_pair.into())).await;
            for s in 110..=149_u64 {
                let _ = ws2.send(Message::Text(seq_frame(s).into())).await;
            }

            tokio::time::sleep(Duration::from_millis(30)).await;
            let _ = ws1.close(None).await;
            drop(ws1);
            tokio::time::sleep(Duration::from_secs(2)).await;
        });

        let disc = GammaDiscoveryClient::new().unwrap();
        let mut cfg = ClobWsConfig::new("UP1", "DN1");
        cfg.ws_url = format!("ws://{ws_addr}");
        cfg.handover_lag_threshold = Duration::from_secs(60);
        cfg.handover_lag_sustain = Duration::from_secs(60);
        cfg.ping_interval = Duration::from_secs(30);

        let (prod, mut cons) = RingBuffer::new(16);
        let (htx, mut hrx) = mpsc::channel(64);
        let (ctx, crx) = mpsc::channel(8);
        let handle = tokio::spawn(
            ClobMarketWsActor::new(cfg, disc)
                .unwrap()
                .run(prod, htx, crx),
        );

        tokio::time::timeout(Duration::from_secs(3), conn2_ready.notified())
            .await
            .expect("standby should connect");

        let mut books = 0_usize;
        let mut pcs = 0_usize;
        let deadline = Instant::now() + Duration::from_secs(5);
        while Instant::now() < deadline {
            while let Ok(ev) = cons.pop() {
                match ev {
                    PolyMarketEvent::BookSnapshot { .. } => books += 1,
                    PolyMarketEvent::PriceChange { .. } => pcs += 1,
                    _ => {}
                }
            }
            if books >= 4 && pcs >= 43 {
                break;
            }
            tokio::time::sleep(Duration::from_millis(1)).await;
        }
        let _ = ctx.send(ClobWsCommand::Shutdown).await;
        let stats = handle.await.unwrap().unwrap();
        srv.abort();

        let mut disconnects = 0_usize;
        let mut resyncs = 0_usize;
        while let Ok(ev) = hrx.try_recv() {
            match ev {
                FeedHealthEvent::Disconnected { .. } => disconnects += 1,
                FeedHealthEvent::ResyncingRest { .. } => resyncs += 1,
                _ => {}
            }
        }
        assert_eq!(books, 4, "replay must start at the latest snapshot pair");
        assert_eq!(
            pcs, 43,
            "replay must emit only deltas after the latest pair"
        );
        assert_eq!(disconnects, 0);
        assert_eq!(resyncs, 0);
        assert_eq!(stats.ring_overflows, 0);
        assert_eq!(stats.seamless_handovers, 0);
    }

    #[tokio::test]
    async fn clob_stale_standby_snapshot_not_replayed_after_active_disconnect() {
        let ws_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let ws_addr = ws_listener.local_addr().unwrap();
        let conn2_ready = Arc::new(tokio::sync::Notify::new());
        let conn2_ready_srv = Arc::clone(&conn2_ready);

        let srv = tokio::spawn(async move {
            let active_book_pair = r#"[
                {"event_type":"book","asset_id":"UP1","timestamp":"1782753351000","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]},
                {"event_type":"book","asset_id":"DN1","timestamp":"1782753351000","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]}
            ]"#;
            let stale_standby_book_pair = r#"[
                {"event_type":"book","asset_id":"UP1","timestamp":"1782753350000","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]},
                {"event_type":"book","asset_id":"DN1","timestamp":"1782753350000","bids":[{"price":"0.48","size":"10"}],"asks":[{"price":"0.52","size":"10"}]}
            ]"#;
            let seq_frame = |seq: u64| {
                format!(
                    r#"{{"event_type":"price_change","timestamp":"1782753351010","price_changes":[{{"asset_id":"UP1","price":"0.49","size":"10","side":"BUY","epoch":"ep1","seq":{seq}}}]}}"#
                )
            };
            let (sock1, _) = ws_listener.accept().await.unwrap();
            let mut ws1 = accept_async(sock1).await.unwrap();
            let _ = ws1.next().await;
            let _ = ws1.send(Message::Text(active_book_pair.into())).await;
            for s in 1..=3_u64 {
                let _ = ws1.send(Message::Text(seq_frame(s).into())).await;
            }

            let (sock2, _) = ws_listener.accept().await.unwrap();
            let mut ws2 = accept_async(sock2).await.unwrap();
            let _ = ws2.next().await;
            conn2_ready_srv.notify_one();
            let _ = ws2
                .send(Message::Text(stale_standby_book_pair.into()))
                .await;
            tokio::time::sleep(Duration::from_millis(50)).await;
            let _ = ws1.close(None).await;
            drop(ws1);
            tokio::time::sleep(Duration::from_secs(2)).await;
        });

        let disc = GammaDiscoveryClient::new().unwrap();
        let mut cfg = ClobWsConfig::new("UP1", "DN1");
        cfg.ws_url = format!("ws://{ws_addr}");
        cfg.reconnect_backoff = Duration::from_secs(5);
        cfg.handover_lag_threshold = Duration::from_secs(60);
        cfg.handover_lag_sustain = Duration::from_secs(60);
        cfg.ping_interval = Duration::from_secs(30);
        cfg.stale_timeout = Duration::from_secs(30);

        let (prod, mut cons) = RingBuffer::new(128);
        let (htx, mut hrx) = mpsc::channel(64);
        let (ctx, crx) = mpsc::channel(8);
        let handle = tokio::spawn(
            ClobMarketWsActor::new(cfg, disc)
                .unwrap()
                .run(prod, htx, crx),
        );

        tokio::time::timeout(Duration::from_secs(3), conn2_ready.notified())
            .await
            .expect("standby should connect");

        let mut saw_disconnected = false;
        let deadline = Instant::now() + Duration::from_secs(3);
        while Instant::now() < deadline {
            if let Ok(Some(FeedHealthEvent::Disconnected { .. })) =
                tokio::time::timeout(Duration::from_millis(100), hrx.recv()).await
            {
                saw_disconnected = true;
                break;
            }
        }
        let _ = ctx.send(ClobWsCommand::Shutdown).await;
        let stats = handle.await.unwrap().unwrap();
        srv.abort();

        let mut books = 0_usize;
        while let Ok(ev) = cons.pop() {
            if matches!(ev, PolyMarketEvent::BookSnapshot { .. }) {
                books += 1;
            }
        }
        assert!(
            saw_disconnected,
            "stale standby snapshot must fall back to reconnect"
        );
        assert_eq!(
            books, 2,
            "stale standby snapshots must not replace active books"
        );
        assert_eq!(stats.reconnects, 1);
    }
}
