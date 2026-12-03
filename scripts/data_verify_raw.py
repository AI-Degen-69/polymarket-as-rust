#!/usr/bin/env python3
"""Verify raw multi-window captures in data/raw/ and write sidecar metadata.

Runs `poly-as feeds --replay`, checks JSONL line integrity and outer monotonic
clocks, writes `<stem>.metadata.json` on success, or quarantines failures.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import data_guard as guard

SENSITIVE_ENV_PREFIXES = (
    "POLY_",
    "POLYMARKET_",
    "SIGNER_",
    "CLOB_",
    "RELAYER_",
    "CHAINLINK_",
    "NEX_",
    "GAMMA_",
    "AMOY_",
    "PMDATA_",
)


def build_safe_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Return a copy of the environment stripped of sensitive credential prefixes."""
    src = os.environ if base_env is None else base_env
    return {
        k: v
        for k, v in src.items()
        if not any(k.upper().startswith(prefix) for prefix in SENSITIVE_ENV_PREFIXES)
    }


def resolve_binary(explicit: Path | None = None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.is_file() else None
    repo_root = SCRIPTS_DIR.parent
    for rel in (
        "target/release/poly-as.exe",
        "target/debug/poly-as.exe",
        "target/release/poly-as",
        "target/debug/poly-as",
    ):
        cand = repo_root / rel
        if cand.is_file():
            return cand
    found = shutil.which("poly-as")
    return Path(found) if found else None


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def verify_capture_file(
    capture_path: Path,
    *,
    binary: Path | None,
    feeds_replay_out: Path | None = None,
    cwd: Path | None = None,
) -> dict[str, Any]:
    """Verify a raw capture file and return structured metadata."""
    guard.assert_not_holdout(capture_path)
    if not capture_path.is_file():
        raise FileNotFoundError(f"Capture file does not exist: {capture_path}")

    work_dir = cwd or SCRIPTS_DIR.parent
    safe_env = build_safe_env()

    feeds_replay_ok = True
    feeds_replay_exit = 0
    if binary is None:
        feeds_replay_ok = False
        feeds_replay_exit = -1
    else:
        resolved_capture = capture_path.resolve()
        cmd = [str(binary), "feeds", "--replay", str(resolved_capture)]
        if feeds_replay_out is not None:
            resolved_out = feeds_replay_out.resolve()
            resolved_out.parent.mkdir(parents=True, exist_ok=True)
            cmd.extend(["--replay-out", str(resolved_out)])
        proc = subprocess.run(
            cmd,
            cwd=work_dir,
            env=safe_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        feeds_replay_exit = proc.returncode
        feeds_replay_ok = proc.returncode == 0

    event_counts: Counter[str] = Counter()
    feeds_summary: dict[str, Any] | None = None
    first_ts_ms: int | None = None
    last_ts_ms: int | None = None
    prev_mono_ns: int | None = None
    outer_non_monotonic = 0
    invalid_lines = 0
    clock_drift_exceeded = False
    has_poly_ready = False
    has_bin_ready = False
    ring_overflow_events = 0
    malformed_summary = False

    with capture_path.open("rb") as fh:
        for raw_line in fh:
            try:
                line = raw_line.decode("utf-8").strip()
            except UnicodeDecodeError:
                invalid_lines += 1
                continue
            if not line:
                continue
            try:
                rec = json.loads(line)
                ts_ms = int(rec["ts_unix_ms"])
                mono_ns = int(rec["mono_ns"])
                ev = str(rec["event"])
            except (ValueError, KeyError, TypeError):
                invalid_lines += 1
                continue
            event_counts[ev] += 1
            if first_ts_ms is None:
                first_ts_ms = ts_ms
            last_ts_ms = ts_ms
            if prev_mono_ns is not None and mono_ns < prev_mono_ns:
                outer_non_monotonic += 1
            prev_mono_ns = mono_ns
            if ev == "feeds_summary":
                payload = rec.get("payload")
                if isinstance(payload, dict):
                    feeds_summary = payload
                else:
                    malformed_summary = True
            elif ev == "clock_sync":
                payload = rec.get("payload") or {}
                if isinstance(payload, dict) and bool(payload.get("drift_exceeded", False)):
                    clock_drift_exceeded = True
            elif ev == "feed_health":
                payload = rec.get("payload") or {}
                if isinstance(payload, dict):
                    ready = payload.get("Ready")
                    if isinstance(ready, dict):
                        if ready.get("feed") == "PolymarketClob":
                            has_poly_ready = True
                        elif ready.get("feed") == "BinanceSpot":
                            has_bin_ready = True
                    if "RingOverflow" in payload:
                        ring_overflow_events += 1

    windows: list[dict[str, Any]] = []
    observed_windows = 0
    completed_windows = 0
    incomplete_windows = 0
    ring_overflows_summary = 0
    if feeds_summary is not None:
        raw_windows = feeds_summary.get("windows")
        if raw_windows is not None and (
            not isinstance(raw_windows, list)
            or not all(isinstance(w, dict) for w in raw_windows)
        ):
            malformed_summary = True
        else:
            windows = list(raw_windows or [])
        raw_health = feeds_summary.get("health")
        if raw_health is not None and not isinstance(raw_health, dict):
            malformed_summary = True
            health_summary: dict[str, Any] = {}
        else:
            health_summary = raw_health or {}
        try:
            obs_raw = feeds_summary.get("observed_windows")
            observed_windows = len(windows) if obs_raw is None else int(obs_raw)
            completed_windows = int(feeds_summary.get("completed_windows") or 0)
            incomplete_windows = int(feeds_summary.get("incomplete_windows") or 0)
            ring_overflows_summary = int(health_summary.get("ring_overflows") or 0)
        except (ValueError, TypeError):
            malformed_summary = True

    issues: list[str] = []
    if binary is None:
        issues.append("missing_poly_as_binary")
    elif not feeds_replay_ok:
        issues.append(f"feeds_replay_exit_{feeds_replay_exit}")
    if invalid_lines > 0:
        issues.append(f"invalid_lines_{invalid_lines}")
    if outer_non_monotonic > 0:
        issues.append(f"outer_non_monotonic_{outer_non_monotonic}")
    if malformed_summary:
        issues.append("malformed_feeds_summary")
    elif feeds_summary is None:
        issues.append("missing_feeds_summary")
    if observed_windows == 0:
        issues.append("zero_observed_windows")
    if clock_drift_exceeded:
        issues.append("clock_drift_exceeded")
    if not has_poly_ready or not has_bin_ready:
        issues.append(f"feed_ready_missing(poly={has_poly_ready},binance={has_bin_ready})")
    if ring_overflows_summary > ring_overflow_events:
        issues.append(
            f"ring_overflows_unattributed(summary={ring_overflows_summary},"
            f"attributed={ring_overflow_events})"
        )

    integrity_ok = len(issues) == 0
    return {
        "capture_id": capture_path.stem,
        "filename": capture_path.name,
        "byte_size": capture_path.stat().st_size,
        "sha256": _sha256_file(capture_path),
        "integrity_ok": integrity_ok,
        "feeds_replay_ok": feeds_replay_ok,
        "invalid_lines": invalid_lines,
        "outer_non_monotonic": outer_non_monotonic,
        "clock_drift_exceeded": clock_drift_exceeded,
        "has_poly_ready": has_poly_ready,
        "has_bin_ready": has_bin_ready,
        "ring_overflows": ring_overflows_summary,
        "first_ts_ms": first_ts_ms,
        "last_ts_ms": last_ts_ms,
        "observed_windows": observed_windows,
        "completed_windows": completed_windows,
        "incomplete_windows": incomplete_windows,
        "windows": windows,
        "event_counts": dict(event_counts),
        "issues": issues,
    }


def write_sidecar_atomic(meta_path: Path, metadata: dict[str, Any]) -> None:
    tmp_path = meta_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, meta_path)


def _reserve_unique_quarantine(quarantine_dir: Path, filename: str) -> Path:
    stem = filename[:-6] if filename.endswith(".jsonl") else Path(filename).stem
    suffix = ".jsonl" if filename.endswith(".jsonl") else Path(filename).suffix
    for idx in range(1, 1000):
        name = f"{stem}{suffix}" if idx == 1 else f"{stem}-{idx}{suffix}"
        cand = quarantine_dir / name
        if not cand.exists() and not cand.with_suffix(".metadata.json").exists():
            return cand
    raise RuntimeError(f"Exhausted quarantine suffixes for {filename}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verify raw captures in data/raw/.")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--input", type=Path, help="Single raw capture .jsonl to verify.")
    group.add_argument("--raw-dir", type=Path, default=Path("data/raw"), help="Directory of raw captures.")
    ap.add_argument("--binary", type=Path, default=None, help="Path to poly-as binary.")
    ap.add_argument("--quarantine-dir", type=Path, default=Path("data/quarantine"))
    args = ap.parse_args(argv)
    if args.input is not None:
        args.input = args.input.resolve()
    args.raw_dir = args.raw_dir.resolve()
    args.quarantine_dir = args.quarantine_dir.resolve()
    if args.binary is not None and (len(args.binary.parts) > 1 or args.binary.exists()):
        args.binary = args.binary.resolve()

    binary = resolve_binary(args.binary)
    if binary is None:
        print("[verify-raw] ERROR: poly-as binary not found", file=sys.stderr)
        return 1
    if args.input:
        guard.assert_not_holdout(args.input)
        targets = [args.input]
    else:
        if not args.raw_dir.is_dir():
            print(f"[verify-raw] directory not found: {args.raw_dir}")
            return 0
        targets = sorted(
            p
            for p in args.raw_dir.glob("*.jsonl")
            if not p.name.endswith(".inprogress.jsonl")
        )

    failures = 0
    for cap_path in targets:
        guard.assert_not_holdout(cap_path)
        meta = verify_capture_file(cap_path, binary=binary)
        if meta["integrity_ok"]:
            write_sidecar_atomic(cap_path.with_suffix(".metadata.json"), meta)
            print(
                f"[verify-raw] OK {cap_path.name} "
                f"(windows={meta['observed_windows']}, complete={meta['completed_windows']})"
            )
        else:
            failures += 1
            args.quarantine_dir.mkdir(parents=True, exist_ok=True)
            q_file = _reserve_unique_quarantine(args.quarantine_dir, cap_path.name)
            os.replace(cap_path, q_file)
            write_sidecar_atomic(q_file.with_suffix(".metadata.json"), meta)
            print(f"[verify-raw] QUARANTINED {cap_path.name}: {meta['issues']}")

    return 1 if failures > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
