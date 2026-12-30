#!/usr/bin/env python3
"""Export gate-verified standalone 300s 1-window JSONL files into data/pristine/.

Slices each passing window from a raw or campaign capture into
`<YYYY-MM-DD>_<slug>_1w.jsonl`, verifies it with `poly-as feeds --replay` and
`data_clean_gate.py`, and atomically promotes both the file and `manifest.json`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import data_clean_gate as gate
import data_guard as guard
import data_theme

WINDOW_SPAN_MS = 300_000
BOOK_OR_DISCOVERY = {
    "market_discovered",
    "poly_book",
    "poly_price_change",
    "poly_trade",
    "poly_tick_size",
    "poly_bba",
    "feed_health",
    "clock_sync",
    "feeds_summary",
}


def _utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _utc_date_from_ms(ts_ms: int) -> str:
    return dt.datetime.fromtimestamp(ts_ms / 1000.0, tz=dt.timezone.utc).strftime("%Y-%m-%d")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _dumps_compact(obj: dict[str, Any]) -> bytes:
    return json.dumps(obj, separators=(",", ":")).encode("utf-8") + b"\n"


def resolve_poly_as_binary(explicit: Path | None = None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.is_file() else None
    repo_root = SCRIPTS_DIR.parent
    for rel in ("target/release/poly-as.exe", "target/debug/poly-as.exe", "target/release/poly-as", "target/debug/poly-as"):
        cand = repo_root / rel
        if cand.is_file():
            return cand
    found = shutil.which("poly-as")
    return Path(found) if found else None


def load_or_init_manifest(
    manifest_path: Path,
    *,
    window_ms: int = guard.WINDOW_SPAN_MS,
) -> dict[str, Any]:
    if manifest_path.is_file():
        manifest = guard.load_pristine_manifest(manifest_path, expected_span_ms=window_ms)
        if (
            window_ms != guard.WINDOW_SPAN_MS
            and manifest.get("window_count", 0) == 0
            and "window_span_ms" not in manifest
        ):
            manifest["window_span_ms"] = window_ms
        return manifest
    manifest: dict[str, Any] = {
        "schema_version": guard.PRISTINE_SCHEMA_VERSION,
        "updated_utc": _utc_now_iso(),
        "window_count": 0,
        "windows_by_slug": {},
    }
    if window_ms != guard.WINDOW_SPAN_MS:
        manifest["window_span_ms"] = window_ms
    return manifest


@contextmanager
def _manifest_lock(
    manifest_path: Path, timeout_s: float = 30.0, stale_s: float = 300.0
) -> Iterator[None]:
    lock_path = manifest_path.with_name(".manifest.lock")
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            with lock_path.open("x", encoding="utf-8") as lf:
                lf.write(str(os.getpid()))
            break
        except FileExistsError:
            try:
                if time.time() - lock_path.stat().st_mtime > stale_s:
                    lock_path.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Timed out waiting for manifest lock: {lock_path}")
            time.sleep(0.05)
    try:
        yield
    finally:
        lock_path.unlink(missing_ok=True)


def write_manifest_atomic(manifest_path: Path, manifest: dict[str, Any]) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with _manifest_lock(manifest_path):
        if manifest_path.is_file():
            expected_span_ms = manifest.get("window_span_ms", guard.WINDOW_SPAN_MS)
            disk = guard.load_pristine_manifest(
                manifest_path,
                expected_span_ms=expected_span_ms,
            )
            merged = dict(disk["windows_by_slug"])
            for slug, new_entry in manifest["windows_by_slug"].items():
                existing = merged.get(slug)
                if existing is not None and existing != new_entry:
                    raise guard.DatasetGuardError(
                        f"Refusing to overwrite existing manifest entry for {slug} in {manifest_path}"
                    )
                merged[slug] = new_entry
            manifest["windows_by_slug"] = merged
        manifest["window_count"] = len(manifest["windows_by_slug"])
        manifest["updated_utc"] = _utc_now_iso()
        tmp_path = manifest_path.with_name(f".{manifest_path.name}.{os.getpid()}.tmp")
        tmp_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp_path, manifest_path)


def _stamp_ready_health(feed: str, ts_ms: int, mono_ns: int) -> bytes:
    return _dumps_compact(
        {
            "ts_unix_ms": ts_ms,
            "mono_ns": mono_ns,
            "event": "feed_health",
            "payload": {"Ready": {"feed": feed, "ts_unix_ms": ts_ms, "mono_ns": mono_ns}},
        }
    )


def _stamp_clock_sync(clock_sync_env: dict[str, Any] | None, ts_ms: int, mono_ns: int) -> bytes:
    payload = (
        clock_sync_env.get("payload")
        if clock_sync_env
        else {
            "source": "binance_rest_ms",
            "local_unix_ms": ts_ms,
            "exchange_unix_ms": ts_ms,
            "offset_ms": 0,
            "clob_offset_ms": 0,
            "binance_offset_ms": 0,
            "binance_error": None,
            "clob_error": None,
            "drift_exceeded": False,
        }
    )
    return _dumps_compact(
        {
            "ts_unix_ms": ts_ms,
            "mono_ns": mono_ns,
            "event": "clock_sync",
            "payload": payload,
        }
    )


def _build_1w_summary(
    source_summary: dict[str, Any] | None,
    window_meta: dict[str, Any],
    *,
    last_ts_ms: int,
    last_mono_ns: int,
    source_capture_id: str,
    exported_utc: str,
    counts: dict[str, int],
) -> bytes:
    src = dict(source_summary or {})
    win_copy = dict(window_meta)
    win_copy["window_index"] = 1
    win_copy["events_count"] = counts["events_count"]
    def _zero_stats(feed: str) -> dict[str, Any]:
        return {
            "feed": feed,
            "frames_received": 0,
            "events_pushed": 0,
            "ring_overflows": 0,
            "parse_warnings": 0,
            "reconnects": 0,
            "stale_timeouts": 0,
            "pongs_received": 0,
            "pings_replied": 0,
            "health_events_dropped": 0,
            "latency": None,
        }
    payload = {
        "market_slug": window_meta["slug"],
        "poly_books": counts["poly_book"],
        "poly_price_changes": counts["poly_price_change"],
        "poly_trades": counts["poly_trade"],
        "poly_tick_changes": counts["poly_tick_size"],
        "poly_bba": counts["poly_bba"],
        "binance_tickers": counts["binance_tickers"],
        "binance_trades": counts["binance_trades"],
        "peak_poly_slots": src.get("peak_poly_slots", 0),
        "peak_binance_slots": src.get("peak_binance_slots", 0),
        "ring_capacity": src.get("ring_capacity", 65536),
        "health": src.get(
            "health",
            {
                "clob_state": "Ready",
                "binance_state": "Ready",
                "ring_overflows": 0,
                "stale_timeouts": 0,
                "parse_warnings": 0,
                "disconnects": 0,
                "market_resolved": False,
            },
        ),
        "clob_stats": src.get("clob_stats", _zero_stats("PolymarketClob")),
        "binance_stats": src.get("binance_stats", _zero_stats("BinanceSpot")),
        "requested_windows": 1,
        "observed_windows": 1,
        "completed_windows": 1,
        "incomplete_windows": 0,
        "shutdown_reason": "completed_requested_windows",
        "windows": [win_copy],
        "provenance": {
            "source_capture_id": source_capture_id,
            "source_window_index": window_meta["window_index"],
            "exported_utc": exported_utc,
        },
    }
    return _dumps_compact(
        {
            "ts_unix_ms": last_ts_ms,
            "mono_ns": last_mono_ns + 1,
            "event": "feeds_summary",
            "payload": payload,
        }
    )


def _discover_capture_files(source_dir: Path) -> list[tuple[str, Path, list[dict[str, Any]]]]:
    raw_sub = source_dir / "raw"
    meta_sub = source_dir / "metadata"
    results: list[tuple[str, Path, list[dict[str, Any]]]] = []
    if raw_sub.is_dir() and meta_sub.is_dir():
        for meta_path in sorted(meta_sub.glob("*.metadata.json")):
            if meta_path.name.endswith(".incomplete.metadata.json"):
                continue
            cap_id = meta_path.name.removesuffix(".metadata.json")
            raw_path = raw_sub / f"{cap_id}.jsonl"
            guard.assert_not_holdout(raw_path)
            if not raw_path.is_file():
                continue
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            windows = sorted(meta.get("windows") or [], key=lambda w: w["start_ts_ms"])
            results.append((cap_id, raw_path, windows))
        return results

    for raw_path in sorted(source_dir.glob("*.jsonl")):
        if raw_path.name.endswith(".inprogress.jsonl"):
            continue
        guard.assert_not_holdout(raw_path)
        _, windows = gate.load_windows_from_jsonl(raw_path)
        results.append((raw_path.stem, raw_path, windows))
    return results


def _verify_exported_file(
    tmp_path: Path,
    window_meta: dict[str, Any],
    binary: Path | None,
    *,
    window_ms: int = guard.WINDOW_SPAN_MS,
) -> tuple[bool, list[str], dict[str, Any] | None]:
    w_copy = dict(window_meta)
    w_copy["window_index"] = 1
    rows = gate.scan(tmp_path, [w_copy], window_ms=window_ms)
    if not rows or not rows[0]["pass"]:
        reasons = rows[0]["reasons"] if rows else ["gate_scan_empty"]
        return False, reasons, rows[0] if rows else None

    if binary is not None:
        proc = subprocess.run(
            [str(binary), "feeds", "--replay", str(tmp_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()
            msg = detail[-1][:160] if detail else ""
            return False, [f"feeds_replay_exit_{proc.returncode}:{msg}"], rows[0]

    return True, [], rows[0]


def export_capture(
    capture_id: str,
    capture_path: Path,
    windows: list[dict[str, Any]],
    *,
    source_origin: str,
    pristine_dir: Path,
    quarantine_dir: Path,
    manifest: dict[str, Any],
    binary: Path | None,
    window_ms: int = guard.WINDOW_SPAN_MS,
    dry_run: bool = False,
    seal_files: bool = True,
    progress_cb: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    guard.assert_not_holdout(capture_path)
    total_bytes = capture_path.stat().st_size if capture_path.is_file() else 0
    t_gate = time.monotonic()
    if progress_cb is not None:
        progress_cb(
            {
                "stage": "clean_gate",
                "status": "start",
                "capture": capture_id,
                "window_count": len(windows),
                "total_bytes": total_bytes,
            }
        )
    scan_rows = gate.scan(
        capture_path,
        windows,
        window_ms=window_ms,
        progress_cb=(
            (
                lambda b, t, n: progress_cb(
                    {
                        "stage": "clean_gate",
                        "status": "progress",
                        "bytes_read": b,
                        "total_bytes": t,
                        "lines": n,
                    }
                )
            )
            if progress_cb is not None
            else None
        ),
    )
    gate_rows = {r["window"]: r for r in scan_rows}

    target_windows: dict[str, dict[str, Any]] = {}
    skipped_existing: list[str] = []
    quarantined: list[dict[str, Any]] = []

    for w in windows:
        wi = w["window_index"]
        slug = w["slug"]
        gr = gate_rows.get(wi)
        if gr is None or not gr["pass"]:
            quarantined.append(
                {
                    "capture": capture_id,
                    "window_index": wi,
                    "slug": slug,
                    "reasons": gr["reasons"] if gr else ["missing_gate_row"],
                }
            )
            continue
        if slug in manifest["windows_by_slug"]:
            skipped_existing.append(slug)
            continue
        target_windows[slug] = w

    if progress_cb is not None:
        progress_cb(
            {
                "stage": "clean_gate",
                "status": "done",
                "rows": scan_rows,
                "passed": len(target_windows),
                "skipped_existing": list(skipped_existing),
                "excluded": list(quarantined),
                "elapsed_s": time.monotonic() - t_gate,
            }
        )

    if not target_windows:
        return {
            "capture": capture_id,
            "exported": 0,
            "skipped_existing": len(skipped_existing),
            "exported_slugs": [],
            "skipped_slugs": list(skipped_existing),
            "quarantined": quarantined,
        }

    if dry_run:
        return {
            "capture": capture_id,
            "exported": len(target_windows),
            "skipped_existing": len(skipped_existing),
            "exported_slugs": [],
            "skipped_slugs": list(skipped_existing),
            "quarantined": quarantined,
        }

    # Single streaming pass over capture_path to slice all target windows.
    pristine_dir.mkdir(parents=True, exist_ok=True)
    if seal_files:
        guard.seal_pristine_dir(pristine_dir)
    by_slug_state: dict[str, dict[str, Any]] = {}
    ordered_windows = sorted(target_windows.values(), key=lambda w: w["start_ts_ms"])
    for w in ordered_windows:
        slug = w["slug"]
        utc_date = _utc_date_from_ms(w["start_ts_ms"])
        final_name = f"{utc_date}_{slug}_1w.jsonl"
        tmp_path = pristine_dir / f"{final_name}.tmp"
        by_slug_state[slug] = {
            "window": w,
            "utc_date": utc_date,
            "final_path": pristine_dir / final_name,
            "tmp_path": tmp_path,
            "fh": None,
            "anchored": False,
            "anchor_ts": w["start_ts_ms"],
            "anchor_mono": 0,
            "has_ready_bin": False,
            "has_ready_poly": False,
            "settlement_written": False,
            "last_ts": w["start_ts_ms"],
            "last_mono": 0,
            "counts": {
                "events_count": 0,
                "poly_book": 0,
                "poly_price_change": 0,
                "poly_trade": 0,
                "poly_tick_size": 0,
                "poly_bba": 0,
                "binance_tickers": 0,
                "binance_trades": 0,
            },
        }

    clock_sync_env: dict[str, Any] | None = None
    source_summary: dict[str, Any] | None = None
    active_idx = 0
    n_win = len(ordered_windows)
    pending_settlement: list[dict[str, Any]] = []
    exported_utc = _utc_now_iso()
    source_clock_drift_exceeded = False
    source_has_poly_ready = False
    source_has_bin_ready = False

    def _close_all() -> None:
        for state in by_slug_state.values():
            handle = state["fh"]
            if handle is not None and not handle.closed:
                handle.close()

    t_slice = time.monotonic()
    bytes_read = 0
    lines_seen = 0
    if progress_cb is not None:
        progress_cb(
            {
                "stage": "slice",
                "status": "start",
                "window_count": n_win,
                "total_bytes": total_bytes,
            }
        )

    try:
        for st in by_slug_state.values():
            st["fh"] = st["tmp_path"].open("wb")
        with capture_path.open("rb") as src_fh:
            for raw_line in src_fh:
                if progress_cb is not None:
                    bytes_read += len(raw_line)
                    lines_seen += 1
                    if lines_seen % 4096 == 0:
                        progress_cb(
                            {
                                "stage": "slice",
                                "status": "progress",
                                "bytes_read": bytes_read,
                                "total_bytes": total_bytes,
                                "lines": lines_seen,
                                "windows_anchored": sum(
                                    1 for st in by_slug_state.values() if st["anchored"]
                                ),
                                "window_count": n_win,
                            }
                        )
                if not raw_line.strip():
                    continue
                env = json.loads(raw_line)
                ev = env.get("event")
                ts = env.get("ts_unix_ms", 0)
                mono = env.get("mono_ns", 0)

                if ev == "clock_sync":
                    clock_sync_env = env
                    payload = env.get("payload") or {}
                    if isinstance(payload, dict) and bool(payload.get("drift_exceeded", False)):
                        source_clock_drift_exceeded = True
                    continue
                if ev == "feeds_summary":
                    source_summary = env.get("payload")
                    continue
                if ev == "feed_health":
                    payload = env.get("payload") or {}
                    ready = payload.get("Ready") if isinstance(payload, dict) else None
                    if isinstance(ready, dict):
                        if ready.get("feed") == "PolymarketClob":
                            source_has_poly_ready = True
                        elif ready.get("feed") == "BinanceSpot":
                            source_has_bin_ready = True

                if ev == "market_discovered":
                    slug = (env.get("payload") or {}).get("slug")
                    if slug in by_slug_state:
                        st = by_slug_state[slug]
                        if not st["anchored"]:
                            st["anchored"] = True
                            st["anchor_ts"] = ts
                            st["anchor_mono"] = mono
                            st["last_ts"] = ts
                            st["last_mono"] = mono
                            st["fh"].write(raw_line)
                            st["fh"].write(_stamp_clock_sync(clock_sync_env, ts, mono))
                            st["fh"].write(_stamp_ready_health("BinanceSpot", ts, mono))
                            st["fh"].write(_stamp_ready_health("PolymarketClob", ts, mono))
                            st["has_ready_bin"] = True
                            st["has_ready_poly"] = True
                            st["counts"]["events_count"] += 1
                    continue

                while active_idx < n_win and ts >= ordered_windows[active_idx]["expiry_ts_ms"]:
                    st_done = by_slug_state[ordered_windows[active_idx]["slug"]]
                    if st_done["anchored"] and not st_done["settlement_written"]:
                        pending_settlement.append(st_done)
                    active_idx += 1

                if pending_settlement and ev not in BOOK_OR_DISCOVERY:
                    for st_done in list(pending_settlement):
                        if (
                            ts >= st_done["window"]["expiry_ts_ms"]
                            and mono >= st_done["last_mono"]
                        ):
                            st_done["fh"].write(raw_line)
                            st_done["last_ts"] = ts
                            st_done["last_mono"] = mono
                            st_done["settlement_written"] = True
                            pending_settlement.remove(st_done)

                if active_idx >= n_win:
                    continue

                cur_w = ordered_windows[active_idx]
                if ts < cur_w["start_ts_ms"]:
                    continue

                st = by_slug_state[cur_w["slug"]]
                if not st["anchored"]:
                    continue
                if ev == "feed_health":
                    payload = env.get("payload") or {}
                    ready = payload.get("Ready")
                    if ready and ready.get("feed") in ("BinanceSpot", "PolymarketClob") and mono <= st["anchor_mono"]:
                        continue
                st["fh"].write(raw_line)
                st["last_ts"] = ts
                st["last_mono"] = mono
                st["counts"]["events_count"] += 1
                if ev in st["counts"]:
                    st["counts"][ev] += 1
                elif ev == "binance_tick":
                    payload = env.get("payload") or {}
                    if "BookTicker" in payload:
                        st["counts"]["binance_tickers"] += 1
                    else:
                        st["counts"]["binance_trades"] += 1
        for st in by_slug_state.values():
            if st["anchored"]:
                st["fh"].write(
                    _build_1w_summary(
                        source_summary,
                        st["window"],
                        last_ts_ms=st["last_ts"],
                        last_mono_ns=st["last_mono"],
                        source_capture_id=capture_id,
                        exported_utc=exported_utc,
                        counts=st["counts"],
                    )
                )
    except BaseException:
        _close_all()
        for st in by_slug_state.values():
            st["tmp_path"].unlink(missing_ok=True)
        raise
    finally:
        _close_all()

    if progress_cb is not None:
        progress_cb(
            {
                "stage": "slice",
                "status": "done",
                "window_count": n_win,
                "elapsed_s": time.monotonic() - t_slice,
            }
        )

    source_failures: list[str] = []
    if source_clock_drift_exceeded:
        source_failures.append("source_clock_drift_exceeded")
    if not source_has_poly_ready or not source_has_bin_ready:
        source_failures.append(
            f"source_feed_ready_missing(poly={source_has_poly_ready},binance={source_has_bin_ready})"
        )
    if source_failures:
        for st in by_slug_state.values():
            st["tmp_path"].unlink(missing_ok=True)
        for w in ordered_windows:
            quarantined.append(
                {
                    "capture": capture_id,
                    "window_index": w["window_index"],
                    "slug": w["slug"],
                    "reasons": list(source_failures),
                }
            )
        return {
            "capture": capture_id,
            "exported": 0,
            "skipped_existing": len(skipped_existing),
            "exported_slugs": [],
            "skipped_slugs": list(skipped_existing),
            "quarantined": quarantined,
        }

    exported_count = 0
    exported_slugs: list[str] = []
    for idx, w in enumerate(ordered_windows, 1):
        slug = w["slug"]
        st = by_slug_state[slug]
        tmp_path = st["tmp_path"]
        final_path = st["final_path"]
        t_win = time.monotonic()
        if progress_cb is not None:
            progress_cb(
                {
                    "stage": "verify_window",
                    "status": "start",
                    "index": idx,
                    "total": n_win,
                    "window_index": w["window_index"],
                    "slug": slug,
                }
            )
        if not st["anchored"]:
            tmp_path.unlink(missing_ok=True)
            reasons = ["missing_market_discovered"]
            quarantined.append(
                {
                    "capture": capture_id,
                    "window_index": w["window_index"],
                    "slug": slug,
                    "reasons": reasons,
                }
            )
            if progress_cb is not None:
                progress_cb(
                    {
                        "stage": "verify_window",
                        "status": "done",
                        "index": idx,
                        "total": n_win,
                        "window_index": w["window_index"],
                        "slug": slug,
                        "filename": final_path.name,
                        "ok": False,
                        "reasons": reasons,
                        "byte_size": 0,
                        "sha256": "",
                        "elapsed_s": time.monotonic() - t_win,
                    }
                )
            continue

        ok, reasons, gate_row = _verify_exported_file(tmp_path, w, binary, window_ms=window_ms)
        if not ok:
            quarantine_dir.mkdir(parents=True, exist_ok=True)
            q_path = quarantine_dir / f"{final_path.stem}.failed.jsonl"
            os.replace(tmp_path, q_path)
            quarantined.append(
                {
                    "capture": capture_id,
                    "window_index": w["window_index"],
                    "slug": slug,
                    "reasons": reasons,
                }
            )
            if progress_cb is not None:
                progress_cb(
                    {
                        "stage": "verify_window",
                        "status": "done",
                        "index": idx,
                        "total": n_win,
                        "window_index": w["window_index"],
                        "slug": slug,
                        "filename": q_path.name,
                        "ok": False,
                        "reasons": reasons,
                        "byte_size": q_path.stat().st_size if q_path.is_file() else 0,
                        "sha256": "",
                        "elapsed_s": time.monotonic() - t_win,
                    }
                )
            continue

        if final_path.exists():
            for pending in by_slug_state.values():
                pending["tmp_path"].unlink(missing_ok=True)
            raise guard.DatasetGuardError(
                f"Refusing to overwrite existing pristine file: {final_path}"
            )
        os.replace(tmp_path, final_path)
        if seal_files:
            try:
                guard.seal_pristine_file(final_path)
            except BaseException as exc:
                raise guard.DatasetGuardError(
                    f"Promoted {final_path} but failed to seal it (file is unregistered and unsealed): {exc}"
                ) from exc
        byte_size = final_path.stat().st_size
        sha256_hex = _sha256_file(final_path)
        manifest["windows_by_slug"][slug] = {
            "slug": slug,
            "filename": final_path.name,
            "utc_date": st["utc_date"],
            "start_ts_ms": w["start_ts_ms"],
            "expiry_ts_ms": w["expiry_ts_ms"],
            "byte_size": byte_size,
            "sha256": sha256_hex,
            "source_capture_id": capture_id,
            "source_window_index": w["window_index"],
            "source_origin": source_origin,
            "gate": {
                "span_ms": gate_row["span_ms"],
                "head_ms": gate_row["head_ms"],
                "tail_ms": gate_row["tail_ms"],
                "max_book_silence_ms": gate_row["max_book_silence_ms"],
                "max_line_gap_ms": gate_row["line_gap_ms"],
                "out_of_order": gate_row["out_of_order"],
                "partial_lines": gate_row["partial_lines"],
                "warn": gate_row["warn"],
            },
            "exported_utc": exported_utc,
        }
        exported_count += 1
        exported_slugs.append(slug)
        if progress_cb is not None:
            progress_cb(
                {
                    "stage": "verify_window",
                    "status": "done",
                    "index": idx,
                    "total": n_win,
                    "window_index": w["window_index"],
                    "slug": slug,
                    "filename": final_path.name,
                    "ok": True,
                    "reasons": [],
                    "byte_size": byte_size,
                    "sha256": sha256_hex,
                    "elapsed_s": time.monotonic() - t_win,
                }
            )

    return {
        "capture": capture_id,
        "exported": exported_count,
        "skipped_existing": len(skipped_existing),
        "exported_slugs": exported_slugs,
        "skipped_slugs": list(skipped_existing),
        "quarantined": quarantined,
    }


def cleanup_exported_raw(
    capture_path: Path,
    *,
    exported_slugs: list[str],
    skipped_slugs: list[str],
    pristine_dir: Path,
    manifest_path: Path,
    window_ms: int = guard.WINDOW_SPAN_MS,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Delete a raw capture and sibling `.metadata.json` after verifying pristine promotion."""
    guard.assert_not_holdout(capture_path)
    if dry_run:
        return {"deleted": False, "deleted_paths": [], "freed_bytes": 0, "reason": "dry_run"}
    if not capture_path.is_file():
        return {"deleted": False, "deleted_paths": [], "freed_bytes": 0, "reason": "missing_source"}

    capture_resolved = capture_path.resolve()
    pristine_resolved = pristine_dir.resolve()
    if capture_resolved.is_relative_to(pristine_resolved):
        return {
            "deleted": False,
            "deleted_paths": [],
            "freed_bytes": 0,
            "reason": "inside_pristine_dir",
        }

    verified_slugs = list(dict.fromkeys([*exported_slugs, *skipped_slugs]))
    if not verified_slugs:
        return {
            "deleted": False,
            "deleted_paths": [],
            "freed_bytes": 0,
            "reason": "no_exported_windows",
        }
    if not manifest_path.is_file():
        return {
            "deleted": False,
            "deleted_paths": [],
            "freed_bytes": 0,
            "reason": "missing_manifest",
        }

    disk_manifest = guard.load_pristine_manifest(manifest_path, expected_span_ms=window_ms)
    windows_by_slug = disk_manifest.get("windows_by_slug", {})
    for slug in verified_slugs:
        entry = windows_by_slug.get(slug)
        if not isinstance(entry, dict):
            return {
                "deleted": False,
                "deleted_paths": [],
                "freed_bytes": 0,
                "reason": f"unverified_pristine_window:{slug}",
            }
        expected_size = int(entry.get("byte_size") or 0)
        filename = entry.get("filename")
        if expected_size <= 0 or not isinstance(filename, str) or not filename:
            return {
                "deleted": False,
                "deleted_paths": [],
                "freed_bytes": 0,
                "reason": f"unverified_pristine_window:{slug}",
            }
        target_path = (pristine_resolved / filename).resolve()
        if (
            target_path == capture_resolved
            or not target_path.is_file()
            or target_path.stat().st_size != expected_size
        ):
            return {
                "deleted": False,
                "deleted_paths": [],
                "freed_bytes": 0,
                "reason": f"unverified_pristine_window:{slug}",
            }

    deleted_paths: list[str] = []
    freed_bytes = capture_path.stat().st_size
    capture_path.unlink()
    deleted_paths.append(str(capture_path))

    sidecar = capture_path.with_suffix(".metadata.json")
    if sidecar.is_file() and sidecar.resolve().parent == capture_resolved.parent:
        freed_bytes += sidecar.stat().st_size
        sidecar.unlink()
        deleted_paths.append(str(sidecar))

    return {
        "deleted": True,
        "deleted_paths": deleted_paths,
        "freed_bytes": freed_bytes,
        "reason": "ok",
    }


def make_export_progress_handler(
    emitter: data_theme.StreamEmitter,
    *,
    stage_prefix_gate: str = "STAGE 1/2 :: CLEAN GATE",
    stage_prefix_export: str = "STAGE 2/2 :: PRISTINE EXPORT",
) -> Callable[[dict[str, Any]], None]:
    """Build a themed progress callback for `export_capture`."""
    trackers: dict[str, data_theme.ByteProgressTracker] = {}

    def _on_progress(ev: dict[str, Any]) -> None:
        stage = ev.get("stage")
        status = ev.get("status")
        if stage == "clean_gate":
            total = int(ev.get("total_bytes") or 0)
            if status == "start":
                emitter.line()
                emitter.line(emitter.theme.section(stage_prefix_gate))
                trackers["clean_gate"] = data_theme.ByteProgressTracker(total)
                emitter.event(
                    "GATE",
                    f"Scanning {ev.get('window_count', 0)} windows in "
                    f"{ev.get('capture', '')} ({data_theme.format_bytes(total)})",
                )
            elif status == "progress":
                tracker = trackers.setdefault("clean_gate", data_theme.ByteProgressTracker(total))
                bytes_read = int(ev.get("bytes_read") or 0)
                if tracker.should_emit(bytes_read):
                    emitter.progress_line(
                        "GateScan",
                        bytes_read,
                        total,
                        detail=f"{data_theme.format_bytes(bytes_read)} / "
                        f"{data_theme.format_bytes(total)} "
                        f"({int(ev.get('lines') or 0):,} lines)",
                        elapsed_s=tracker.elapsed(),
                    )
            elif status == "done":
                rows = list(ev.get("rows") or [])
                skipped = set(ev.get("skipped_existing") or [])
                data_theme.render_clean_gate_rows(emitter, rows, skipped_slugs=skipped)
                elapsed = data_theme.format_duration(float(ev.get("elapsed_s") or 0.0))
                excluded = list(ev.get("excluded") or [])
                badge = "PASS" if not excluded else "WARN"
                emitter.event(
                    badge,
                    f"Clean gate: eligible={ev.get('passed', 0)} "
                    f"skipped={len(skipped)} excluded={len(excluded)} ({elapsed})",
                )
        elif stage == "slice":
            total = int(ev.get("total_bytes") or 0)
            if status == "start":
                emitter.line()
                emitter.line(emitter.theme.section(stage_prefix_export))
                trackers["slice"] = data_theme.ByteProgressTracker(total)
                emitter.event(
                    "INFO",
                    f"Step 1/2: Slicing {ev.get('window_count', 0)} window(s) "
                    f"from {data_theme.format_bytes(total)}",
                )
            elif status == "progress":
                tracker = trackers.setdefault("slice", data_theme.ByteProgressTracker(total))
                bytes_read = int(ev.get("bytes_read") or 0)
                if tracker.should_emit(bytes_read):
                    emitter.progress_line(
                        "Slice",
                        bytes_read,
                        total,
                        detail=f"anchored={ev.get('windows_anchored', 0)}/{ev.get('window_count', 0)} "
                        f"| {data_theme.format_bytes(bytes_read)} / {data_theme.format_bytes(total)}",
                        elapsed_s=tracker.elapsed(),
                    )
            elif status == "done":
                elapsed = data_theme.format_duration(float(ev.get("elapsed_s") or 0.0))
                emitter.event(
                    "PASS",
                    f"Sliced {ev.get('window_count', 0)} candidate window(s) ({elapsed})",
                )
                emitter.event("INFO", "Step 2/2: Verifying & promoting 1w pristine files")
        elif stage == "verify_window":
            if status == "done":
                idx = int(ev.get("index") or 0)
                total = int(ev.get("total") or 0)
                wi = int(ev.get("window_index") or 0)
                filename = str(ev.get("filename") or "")
                elapsed = data_theme.format_duration(float(ev.get("elapsed_s") or 0.0))
                if ev.get("ok"):
                    size_txt = data_theme.format_bytes(int(ev.get("byte_size") or 0))
                    sha_short = str(ev.get("sha256") or "")[:12]
                    emitter.event(
                        "PASS",
                        f"[{idx}/{total}] w{wi:02d} -> {filename} "
                        f"({size_txt}, sha256={sha_short}..., {elapsed})",
                    )
                else:
                    reasons = ", ".join(ev.get("reasons") or [])
                    emitter.event(
                        "FAIL",
                        f"[{idx}/{total}] w{wi:02d} ({ev.get('slug', '')}) "
                        f"quarantined: {reasons} ({elapsed})",
                    )

    return _on_progress


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Export verified 1-window files to data/pristine/.")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--source-dir", type=Path, help="Raw capture dir or campaign dir.")
    group.add_argument("--capture", type=Path, help="Single multi-window capture .jsonl.")
    ap.add_argument("--source-origin", default="manual-export", help="Origin label recorded in manifest.")
    ap.add_argument(
        "--interval",
        choices=tuple(guard.SUPPORTED_WINDOW_SPANS_MS),
        default="5m",
        help="Market interval (`5m` or `15m`) for clean gate and default output dirs.",
    )
    ap.add_argument("--pristine-dir", type=Path, default=None)
    ap.add_argument("--quarantine-dir", type=Path, default=None)
    ap.add_argument("--binary", type=Path, default=None, help="Path to poly-as binary.")
    ap.add_argument("--workers", type=int, default=1, help="Reserved worker count.")
    ap.add_argument("--dry-run", action="store_true", help="Scan without writing files.")
    ap.add_argument(
        "--delete-raw",
        action="store_true",
        help="Delete each raw capture and sibling .metadata.json after verified pristine export.",
    )
    ap.add_argument(
        "--no-seal",
        action="store_true",
        help="Skip NTFS/read-only immutability sealing on exported files (for tests).",
    )
    ap.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default="auto",
        help="Color and Unicode output mode.",
    )
    args = ap.parse_args(argv)
    window_ms = guard.interval_window_ms(args.interval)
    _, default_quarantine, default_pristine = guard.default_pool_dirs(args.interval)
    if args.pristine_dir is None:
        args.pristine_dir = default_pristine
    if args.quarantine_dir is None:
        args.quarantine_dir = default_quarantine

    theme = data_theme.Theme.from_choice(args.color)
    emitter = data_theme.StreamEmitter(theme)

    binary = resolve_poly_as_binary(args.binary)
    if args.binary is not None and binary is None:
        emitter.event("ERROR", f"poly-as binary not found: {args.binary}")
        return 1
    if not args.dry_run and binary is None:
        emitter.event(
            "ERROR",
            "poly-as binary not found; cannot verify exported files with feeds --replay",
        )
        return 1
    if not args.dry_run:
        args.pristine_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = args.pristine_dir / "manifest.json"
    manifest = load_or_init_manifest(manifest_path, window_ms=window_ms)

    if args.capture:
        guard.assert_not_holdout(args.capture)
        _, windows = gate.load_windows_from_jsonl(args.capture)
        captures = [(args.capture.stem, args.capture, windows)]
    else:
        captures = _discover_capture_files(args.source_dir)

    mode_label = "DRY-RUN" if args.dry_run else "EXPORT"
    emitter.line(
        theme.banner(
            f"POLY-AS PRISTINE {mode_label}",
            f"Origin: {args.source_origin} | Captures: {len(captures)} | Pristine: {args.pristine_dir}",
        )
    )

    total_exported = 0
    total_skipped = 0
    total_cleaned = 0
    total_freed_bytes = 0
    all_quarantined: list[dict[str, Any]] = []
    progress_cb = make_export_progress_handler(emitter)

    for cap_id, cap_path, windows in captures:
        res = export_capture(
            cap_id,
            cap_path,
            windows,
            source_origin=args.source_origin,
            pristine_dir=args.pristine_dir,
            quarantine_dir=args.quarantine_dir,
            manifest=manifest,
            binary=binary,
            window_ms=window_ms,
            dry_run=args.dry_run,
            seal_files=not args.no_seal,
            progress_cb=progress_cb,
        )
        total_exported += res["exported"]
        total_skipped += res["skipped_existing"]
        all_quarantined.extend(res["quarantined"])
        if not args.dry_run and res["exported"] > 0:
            write_manifest_atomic(manifest_path, manifest)
            emitter.event(
                "DONE",
                f"Manifest updated: {manifest_path} (total_pristine={len(manifest['windows_by_slug'])})",
            )
            if args.delete_raw:
                clean_res = cleanup_exported_raw(
                    cap_path,
                    exported_slugs=res["exported_slugs"],
                    skipped_slugs=res["skipped_slugs"],
                    pristine_dir=args.pristine_dir,
                    manifest_path=manifest_path,
                    window_ms=window_ms,
                    dry_run=args.dry_run,
                )
                if clean_res["deleted"]:
                    total_cleaned += 1
                    total_freed_bytes += int(clean_res["freed_bytes"])
                    emitter.event(
                        "DONE",
                        f"Deleted raw capture {cap_path.name} "
                        f"({data_theme.format_bytes(int(clean_res['freed_bytes']))} freed)",
                    )
                else:
                    emitter.event(
                        "WARN",
                        f"Kept raw capture {cap_path.name}: {clean_res['reason']}",
                    )
        emitter.event(
            "INFO",
            f"[export] {cap_id}: exported={res['exported']} "
            f"skipped={res['skipped_existing']} quarantined={len(res['quarantined'])}",
        )
        for q in res["quarantined"]:
            emitter.event(
                "WARN",
                f"  excluded w{q['window_index']:02d} ({q['slug']}): {q['reasons']}",
            )

    emitter.line()
    emitter.line(theme.section("EXPORT SUMMARY"))
    emitter.line(
        theme.kv(
            "Result",
            f"exported={total_exported} skipped={total_skipped} "
            f"quarantined={len(all_quarantined)} total_pristine={len(manifest['windows_by_slug'])}",
        )
    )
    if args.delete_raw:
        emitter.line(
            theme.kv(
                "Raw Cleaned",
                f"{total_cleaned} file(s) ({data_theme.format_bytes(total_freed_bytes)} freed)",
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
