#!/usr/bin/env python3
"""Hardened forward-testing capture, verification, paired-replay, and reporting pipeline.

Implements Option B (record once with `poly-as feeds --discover`, replay twice with
`poly-as lifecycle --source replay`) inside an isolated `logs/forward-testing/<experiment_id>/`
directory tree while keeping Development captures (`logs/captures/`) and locked Holdout
captures (#22, #24-#26) strictly untouched.
"""

from __future__ import annotations

import argparse
from collections import Counter
import ctypes
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
from typing import Any


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT_ROOT = REPO_ROOT / "logs" / "forward-testing"
DEFAULT_DEBUG_BINARY = REPO_ROOT / "target" / "debug" / (
    "poly-as.exe" if sys.platform == "win32" else "poly-as"
)
DEV_CAPTURES_DIR = REPO_ROOT / "logs" / "captures"

HOLDOUT_FORBIDDEN_STEMS = frozenset(
    {
        "26-11_07-40-00Z_1h15m_15w",
        "26-11_19-25-00Z_1h14m59s_15w",
        "26-11_21-05-00Z_1h14m59s_15w",
        "26-11_22-45-00Z_1h14m59s_15w",
    }
)
HOLDOUT_FORBIDDEN_MARKERS = (
    "07-40-00Z",
    "19-25-00Z",
    "21-05-00Z",
    "22-45-00Z",
)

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

ENGINE_OVERRIDE_ENV_KEYS = frozenset(
    {
        "EXECUTION_MODE",
        "DRY_RUN",
        "GASLESS_RELAYER_ENABLED",
        "POLYBOLT_ENABLED",
        "ENGINE_GAMMA",
        "MAX_NOTIONAL_PER_LEG_USD",
        "BASE_ORDER_SIZE_SHARES",
        "MIN_COMBINED_SPREAD_USD",
        "MIN_SPREAD_TICKS",
        "MAX_COMBINED_BID_USD",
        "HYSTERESIS_TICK_BUFFER",
        "VARIANCE_MODE",
        "KAPPA_MODE",
        "SG_MODE",
        "INCLUDE_VARIANCE_SPREAD",
        "ENFORCE_FEE_FLOOR",
        "MAX_CROSS_TICK_LOSS_MICRO",
        "MAX_ENTRY_PROB",
        "MAX_ENTRY_PRICE",
        "LEAD_LAG_CANCEL_THRESHOLD",
        "LEAD_LAG_WINDOW_MS",
        "LEAD_LAG_COOLDOWN_MS",
        "LEAD_LAG_DIRECTIONAL",
        "HEDGE_SKEW_MULT",
        "CAP_TIER1_REDUCING_TO_DELTA",
        "TIER1_HEDGE_TRIGGER_PRICE",
        "ENTRY_OPEN_DELAY_SECS",
        "ENTRY_CUTOFF_SECS",
        "CLOCK_DRIFT_MAX_MS",
    }
)

FORBIDDEN_ARTIFACT_KEYS = (
    "proxy_address",
    "signer_address",
    "relayer_address",
    "signer_secret_key",
    "clob_api_key",
    "clob_api_secret",
    "clob_api_passphrase",
    "relayer_api_key",
    "chainlink_api_key",
    "polymarket_private_key",
)

# Experiment identity labels. These are the single source of truth for the labels the
# performance report prints; `experiment_identity.json` overrides them once a run exists,
# so renaming the candidate or baseline updates the report instead of drifting from it.
BASELINE_CONFIG_LABEL = "Config #6 (DEFAULTS.json)"
CANDIDATE_ID = "cand_b_admit_cancel"
CANDIDATE_CONFIG_LABEL = f"{CANDIDATE_ID} (frozen)"

FROZEN_CANDIDATE_SETTINGS = {
    "enabled": True,
    "mode": "admit-cancel",
    "spread_threshold_micro": 30_000,
    "flow_window_ms": 5_000,
}

FROZEN_BASELINE_SETTINGS = {
    "enabled": False,
    "mode": None,
    "spread_threshold_micro": None,
    "flow_window_ms": 5_000,
}

REQUIRED_ENTRY_GATE_FIELDS = (
    "market_slug",
    "evaluated",
    "activated",
    "spread_micro",
    "trailing_signed_flow_micro",
    "eval_ts_ms",
    "outcome",
    "is_flat",
    "entry_suppressed",
    "resting_quote_canceled",
    "mode",
    "threshold_spread_micro",
    "flow_window_ms",
)

REQUIRED_ORDER_LIFECYCLE_FIELDS = (
    "market_slug",
    "event_kind",
    "sim_id",
    "outcome",
    "side",
    "price_micro",
    "size_micro",
    "submitted_at_ms",
    "ack_at_ms",
    "cancel_requested_at_ms",
    "cancel_ack_at_ms",
    "cancel_latency_ms",
    "queue_depth_state",
    "volume_ahead_micro",
)

REQUIRED_FILL_TELEMETRY_FIELDS = (
    "is_partial_fill",
    "order_original_size_micro",
    "order_remaining_size_micro",
    "queue_depth_state",
    "volume_ahead_at_submit_micro",
)

PROFILING_LATENCY_FIELDS = frozenset({"pricing_latency", "risk_latency", "total_latency"})

ALLOWED_TOOLING_MAINTENANCE_PATHS = frozenset(
    {
        "scripts/forward_test_pipeline.py",
        "scripts/test_forward_test_pipeline.py",
        "docs/forward-testing-smoke-test-and-collection-protocol.md",
    }
)

EXPERIMENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")
FIVE_SHARES_MICRO = 5_000_000
MICRO_PER_USD = 1_000_000


class PipelineError(RuntimeError):
    """Fail-closed operational or validation error in the forward-testing pipeline."""


@dataclass(frozen=True)
class ExperimentDirs:
    root: Path
    raw: Path
    metadata: Path
    manifests: Path
    reports: Path


def validate_experiment_id(experiment_id: str) -> str:
    if not EXPERIMENT_ID_RE.match(experiment_id):
        raise PipelineError(
            f"Invalid experiment_id {experiment_id!r}: expected 2-64 chars of [A-Za-z0-9._-]"
        )
    if ".." in experiment_id:
        raise PipelineError(f"Path traversal in experiment_id: {experiment_id!r}")
    return experiment_id


def is_within_dir(base_dir: Path, target: Path) -> bool:
    try:
        target.resolve(strict=False).relative_to(base_dir.resolve(strict=False))
        return True
    except ValueError:
        return False


def assert_not_holdout_or_dev_path(path: Path, *, allow_inprogress: bool = False) -> Path:
    resolved = path.resolve(strict=False)
    name = resolved.name
    stem = resolved.stem
    lowered = name.lower()

    if is_within_dir(DEV_CAPTURES_DIR, resolved):
        raise PipelineError(
            f"Refusing path inside Development/Holdout captures directory {DEV_CAPTURES_DIR}: {resolved}"
        )
    if not allow_inprogress and (".inprogress" in lowered or ".incomplete" in lowered):
        raise PipelineError(f"Refusing in-progress/incomplete capture for replay: {resolved}")
    for forbidden in HOLDOUT_FORBIDDEN_STEMS:
        if forbidden in name or forbidden == stem:
            raise PipelineError(f"Holdout capture explicitly forbidden: {resolved}")
    for marker in HOLDOUT_FORBIDDEN_MARKERS:
        if marker in name:
            raise PipelineError(f"Holdout marker {marker!r} forbidden in path: {resolved}")
    return resolved


def prepare_experiment_dirs(out_root: Path, experiment_id: str) -> ExperimentDirs:
    validate_experiment_id(experiment_id)
    resolved_root = out_root.resolve(strict=False)
    if is_within_dir(DEV_CAPTURES_DIR, resolved_root):
        raise PipelineError(f"Output root cannot be inside {DEV_CAPTURES_DIR}")
    exp_root = resolved_root / experiment_id
    dirs = ExperimentDirs(
        root=exp_root,
        raw=exp_root / "raw",
        metadata=exp_root / "metadata",
        manifests=exp_root / "manifests",
        reports=exp_root / "reports",
    )
    for d in (dirs.raw, dirs.metadata, dirs.manifests, dirs.reports):
        d.mkdir(parents=True, exist_ok=True)
    return dirs


def assert_no_dotenv(cwd: Path = REPO_ROOT) -> None:
    dotenv_path = cwd / ".env"
    if dotenv_path.exists():
        raise PipelineError(
            f"Refusing to run with {dotenv_path} present: EngineConfig::from_env() reads .env "
            "automatically. Move or clear .env before running controlled experiments."
        )


def build_safe_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    src = os.environ if base_env is None else base_env
    cleaned: dict[str, str] = {}
    for k, v in src.items():
        upper = k.upper()
        if any(upper.startswith(prefix) for prefix in SENSITIVE_ENV_PREFIXES):
            continue
        if upper in ENGINE_OVERRIDE_ENV_KEYS:
            continue
        cleaned[k] = v
    cleaned["EXECUTION_MODE"] = "paper"
    cleaned["DRY_RUN"] = "true"
    cleaned["POLYBOLT_ENABLED"] = "false"
    return cleaned


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(64 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def write_immutable_json(path: Path, payload: Any) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, indent=2).encode("utf-8") + b"\n"
    try:
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError as exc:
        raise PipelineError(f"Refusing to overwrite immutable artifact: {path}") from exc
    with os.fdopen(fd, "wb") as fh:
        fh.write(raw)
        fh.flush()
    return sha256_bytes(raw)


def resolve_git_state(cwd: Path = REPO_ROOT) -> tuple[str, bool]:
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    dirty = bool(
        subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    )
    return sha, dirty


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_now_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%d-%m_%H-%M-%SZ")


def format_duration_compact(seconds: float) -> str:
    total = max(1, int(round(seconds)))
    hours = total // 3600
    mins = (total % 3600) // 60
    secs = total % 60
    out = []
    if hours > 0:
        out.append(f"{hours}h")
    if mins > 0:
        out.append(f"{mins}m")
    if secs > 0 or (not hours and not mins):
        out.append(f"{secs}s")
    return "".join(out)


def reserve_unique_path(directory: Path, base_name: str, ext: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for idx in range(1, 10_000):
        suffix = "" if idx == 1 else f"-{idx}"
        candidate = directory / f"{base_name}{suffix}{ext}"
        try:
            fd = os.open(str(candidate), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            os.close(fd)
            return candidate
        except FileExistsError:
            continue
    raise PipelineError(f"Exhausted unique filename suffixes for {base_name}{ext} in {directory}")


def promote_capture_file(src_path: Path, directory: Path, base_name: str, ext: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for idx in range(1, 10_000):
        suffix = "" if idx == 1 else f"-{idx}"
        dst = directory / f"{base_name}{suffix}{ext}"
        try:
            os.link(str(src_path), str(dst))
            src_path.unlink()
            return dst
        except FileExistsError:
            continue
        except OSError:
            if dst.exists():
                continue
            src_path.replace(dst)
            return dst
    raise PipelineError(f"Exhausted unique capture filename suffixes for {base_name}{ext}")


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        process_query_limited_info = 0x1000
        still_active = 259
        error_access_denied = 5
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(process_query_limited_info, False, int(pid))
        if not handle:
            return kernel32.GetLastError() == error_access_denied
        try:
            exit_code = ctypes.c_ulong(0)
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == still_active
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def acquire_record_lock(dirs: ExperimentDirs, experiment_id: str) -> Path:
    lock_path = dirs.root / ".record.lock"
    payload = (
        json.dumps(
            {
                "pid": os.getpid(),
                "started_utc": utc_now_iso(),
                "experiment_id": experiment_id,
            },
            indent=2,
        ).encode("utf-8")
        + b"\n"
    )
    for attempt in range(2):
        try:
            fd = os.open(str(lock_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            existing_pid: int | None = None
            try:
                existing = json.loads(lock_path.read_text(encoding="utf-8"))
                raw_pid = existing.get("pid")
                if isinstance(raw_pid, int):
                    existing_pid = raw_pid
            except (OSError, json.JSONDecodeError, ValueError):
                existing_pid = None

            if existing_pid is not None and not _is_pid_alive(existing_pid) and attempt == 0:
                try:
                    lock_path.unlink()
                    continue
                except OSError as exc:
                    raise PipelineError(
                        f"Failed to clear stale record lock {lock_path} (dead pid={existing_pid}): {exc}"
                    ) from exc

            pid_desc = f"pid={existing_pid}" if existing_pid is not None else "unknown pid"
            raise PipelineError(
                f"Another record session ({pid_desc}) holds lock {lock_path}; "
                f"refusing concurrent recording for experiment_id={experiment_id}"
            )
        with os.fdopen(fd, "wb") as fh:
            fh.write(payload)
            fh.flush()
        return lock_path

    raise PipelineError(f"Unable to acquire record lock {lock_path}")


def release_record_lock(lock_path: Path) -> None:
    try:
        if not lock_path.is_file():
            return
        data = json.loads(lock_path.read_text(encoding="utf-8"))
        if data.get("pid") == os.getpid():
            lock_path.unlink()
    except (OSError, json.JSONDecodeError):
        pass


def _is_allowed_tooling_maintenance_drift(base_sha: str, head_sha: str, cwd: Path) -> bool:
    if not base_sha or not head_sha or base_sha == head_sha:
        return False
    anc = subprocess.run(
        ["git", "merge-base", "--is-ancestor", base_sha, head_sha],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if anc.returncode != 0:
        return False
    diff = subprocess.run(
        ["git", "diff", "--name-only", f"{base_sha}..{head_sha}"],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if diff.returncode != 0:
        return False
    changed = [line.strip().replace("\\", "/") for line in diff.stdout.splitlines() if line.strip()]
    if not changed:
        return False
    return all(path in ALLOWED_TOOLING_MAINTENANCE_PATHS for path in changed)


def ensure_or_verify_experiment_identity(
    dirs: ExperimentDirs,
    experiment_id: str,
    binary: Path,
    *,
    cwd: Path = REPO_ROOT,
) -> dict[str, Any]:
    if not binary.is_file():
        raise PipelineError(f"Binary not found: {binary}")
    git_sha, git_dirty = resolve_git_state(cwd)
    if git_dirty:
        raise PipelineError(
            "Working tree has uncommitted changes (`git status --porcelain` is non-empty). "
            "Commit or clean before running a formal or smoke experiment."
        )
    binary_sha = sha256_file(binary)
    identity_path = dirs.metadata / "experiment_identity.json"
    if identity_path.exists():
        existing = json.loads(identity_path.read_text(encoding="utf-8"))
        mismatches = []
        if existing.get("experiment_id") != experiment_id:
            mismatches.append(f"experiment_id: {existing.get('experiment_id')} != {experiment_id}")
        if existing.get("binary_sha256") != binary_sha:
            mismatches.append(f"binary_sha256: {existing.get('binary_sha256')} != {binary_sha}")
        existing_sha = str(existing.get("git_commit_sha", ""))
        if existing_sha != git_sha:
            if not (
                existing.get("binary_sha256") == binary_sha
                and _is_allowed_tooling_maintenance_drift(existing_sha, git_sha, cwd)
            ):
                mismatches.append(f"git_commit_sha: {existing_sha} != {git_sha}")
        if mismatches:
            raise PipelineError(
                f"Experiment identity mismatch for `{experiment_id}` (refusing to mix versions): "
                + "; ".join(mismatches)
            )
        return existing

    identity = {
        "schema_version": 1,
        "experiment_id": experiment_id,
        "created_utc": utc_now_iso(),
        "git_commit_sha": git_sha,
        "git_dirty": False,
        "binary_path": str(binary),
        "binary_sha256": binary_sha,
        "runtime_mode": "option_b_feeds_discover_paired_replay",
        "market_data_source": "polymarket_clob_ws+binance_spot_ws+gamma_discovery",
        "feed_health_policy": (
            "organic(poly_stale=3000ms,binance_stale=2000ms,binance_required=true,replay_clock=true)"
        ),
        "simulator_version": "fifo-v2-full-depth-conservative-unknown",
        "baseline_config": BASELINE_CONFIG_LABEL,
        "candidate_config": CANDIDATE_CONFIG_LABEL,
        "candidate_settings": FROZEN_CANDIDATE_SETTINGS,
    }
    write_immutable_json(identity_path, identity)
    return identity


def build_baseline_cli_args(input_path: Path, jsonl_path: Path) -> list[str]:
    return [
        "lifecycle",
        "--source",
        "replay",
        "--input",
        str(input_path),
        "--jsonl",
        str(jsonl_path),
        "--display",
        "stream",
        "--v-max",
        "50",
        "--base-size",
        "20",
        "--latency-ms",
        "40",
        "--queue-decay",
        "conservative",
        "--gamma",
        "0.12",
        "--include-variance-spread",
        "true",
        "--min-spread-ticks",
        "1",
        "--max-combined-bid-micro",
        "980000",
        "--max-cross-tick-loss-micro",
        "80000",
        "--max-entry-prob",
        "0.8",
        "--max-entry-price",
        "0.65",
        "--lead-lag-threshold",
        "0.015",
        "--lead-lag-window-ms",
        "1000",
        "--lead-lag-cooldown-ms",
        "1000",
        "--lead-lag-directional",
        "true",
        "--hedge-skew-mult",
        "1",
        "--cap-tier1-hedge",
        "true",
        "--tier1-hedge-trigger-price",
        "off",
        "--entry-open-delay-secs",
        "15",
        "--entry-cutoff-secs",
        "120",
        "--source-filter",
        "all",
        "--min-book-quality",
        "any",
    ]


def build_candidate_cli_args(input_path: Path, jsonl_path: Path) -> list[str]:
    return [
        *build_baseline_cli_args(input_path, jsonl_path),
        "--exp-entry-toxic-spread-micro",
        str(FROZEN_CANDIDATE_SETTINGS["spread_threshold_micro"]),
        "--exp-entry-toxic-flow-window-ms",
        str(FROZEN_CANDIDATE_SETTINGS["flow_window_ms"]),
        "--exp-entry-toxic-mode",
        str(FROZEN_CANDIDATE_SETTINGS["mode"]),
        "--candidate-id",
        CANDIDATE_ID,
    ]


def scan_object_for_secrets(obj: Any, source_label: str) -> list[str]:
    findings: list[str] = []

    def _walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                key_lower = str(k).lower()
                if any(bad in key_lower for bad in FORBIDDEN_ARTIFACT_KEYS):
                    if v is not None and v != "":
                        findings.append(f"{source_label}:{path}.{k} contains sensitive key")
                _walk(v, f"{path}.{k}")
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                _walk(item, f"{path}[{idx}]")

    _walk(obj, "$")
    return findings


def load_existing_metadata(dirs: ExperimentDirs) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    if not dirs.metadata.is_dir():
        return records
    for path in sorted(dirs.metadata.glob("*.metadata.json")):
        records.append(json.loads(path.read_text(encoding="utf-8")))
    return records


_TRUNCATION_HEALTH_KEYS: tuple[tuple[str, str], ...] = (
    ("Disconnected", "disconnects"),
    ("StaleTimeout", "stale_timeouts"),
    ("RingOverflow", "ring_overflows"),
    ("ParseWarning", "parse_warnings"),
)


def _marks_by_window(
    summary_windows: list[dict[str, Any]], marks: list[tuple[str, int]]
) -> dict[str, dict[int, int]]:
    """Count `(kind, ts_ms)` marks inside each window's `[start, expiry)` span."""
    ordered = sorted(
        (w for w in summary_windows if isinstance(w, dict)),
        key=lambda w: int(w.get("window_index") or 0),
    )
    hits: dict[str, dict[int, int]] = {}
    for kind, ts_ms in marks:
        for window in ordered:
            start = window.get("start_ts_ms")
            expiry = window.get("expiry_ts_ms")
            if start is None or expiry is None:
                continue
            if int(start) <= ts_ms < int(expiry):
                window_idx = int(window.get("window_index") or 0)
                bucket = hits.setdefault(kind, {})
                bucket[window_idx] = bucket.get(window_idx, 0) + 1
                break
    return hits


def truncate_capture_to_retained_windows(
    src_path: Path,
    dest_path: Path,
    retained_records: list[dict[str, Any]],
    original_summary: dict[str, Any],
    excluded_reasons: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Copy a capture keeping only the retained windows, then rewrite its summary.

    Retained windows need not be contiguous. Each kept window owns the span from its
    start to the next window's start, so post-expiry events survive. The rewritten
    `feeds_summary` reports the retained count and renumbers windows from 1.

    Two rows outside those spans survive on purpose: the first `Ready` per feed
    (session-level readiness evidence, no market data) and one post-expiry record
    when the last retained window is followed by excluded ones, so replay can settle
    that window at its expiry.

    Per-feed `clob_stats`/`binance_stats` counters stay session-wide because they
    cannot be recomputed from the raw JSONL.

    The rewritten summary carries a `truncation` block with the excluded window
    reasons, the source window counts, and the source session's feed-health
    counters. Without it a promoted partial capture reads as a pristine capture,
    because health rows inside excluded spans are gone. `verify_capture_file`
    surfaces that block as top-level metadata.
    """
    if not retained_records:
        raise PipelineError("Refusing to truncate a capture with zero retained windows")
    retained_count = len(retained_records)
    ordered = sorted(
        (w for w in (original_summary.get("windows") or []) if isinstance(w, dict)),
        key=lambda w: int(w.get("window_index") or 0),
    )
    retained_indices = {int(w.get("window_index") or 0) for w in retained_records}
    ranges: list[tuple[int, int]] = []
    last_retained_pos: int | None = None
    for pos, window in enumerate(ordered):
        if int(window.get("window_index") or 0) not in retained_indices:
            continue
        last_retained_pos = pos
        begin = int(window.get("start_ts_ms") or 0)
        if pos + 1 < len(ordered) and ordered[pos + 1].get("start_ts_ms") is not None:
            end = int(ordered[pos + 1]["start_ts_ms"])
        else:
            end = 1 << 62
        ranges.append((begin, end))

    # Replay settles a window only when an event reaches its expiry. A retained window
    # followed only by excluded windows needs one post-expiry record for that, or replay
    # reports it incomplete and drops its realized PnL from the paired comparison.
    marker_after_ts: int | None = None
    if last_retained_pos is not None and last_retained_pos + 1 < len(ordered):
        last_expiry = ordered[last_retained_pos].get("expiry_ts_ms")
        if last_expiry is not None:
            marker_after_ts = int(last_expiry)

    excluded = [w for w in ordered if int(w.get("window_index") or 0) not in retained_indices]
    excluded_slugs = [str(w.get("slug", "")) for w in excluded]

    dropped_events = 0
    dropped_health = {
        "disconnects": 0,
        "stale_timeouts": 0,
        "ring_overflows": 0,
        "parse_warnings": 0,
    }
    kept_ready_feeds: set[str] = set()
    marker_kept = False
    last_kept: dict[str, Any] | None = None
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(dest_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
            with src_path.open("r", encoding="utf-8") as fh:
                for raw_line in fh:
                    line = raw_line.strip()
                    if not line:
                        continue
                    rec = json.loads(line)
                    event = str(rec.get("event"))
                    if event == "feeds_summary":
                        continue
                    ts_ms = int(rec["ts_unix_ms"])
                    payload = rec.get("payload") or {}
                    ready_feed: str | None = None
                    if isinstance(payload, dict) and "Ready" in payload:
                        raw_feed = (payload["Ready"] or {}).get("feed")
                        ready_feed = str(raw_feed) if raw_feed else None
                    keep = any(begin <= ts_ms < end for begin, end in ranges)
                    if not keep and ready_feed and ready_feed not in kept_ready_feeds:
                        # Session-level readiness evidence survives an excluded window.
                        # Health rows carry no market data, so this weakens no integrity check.
                        keep = True
                    if (
                        not keep
                        and marker_after_ts is not None
                        and not marker_kept
                        and ts_ms >= marker_after_ts
                        and event not in ("feed_health", "market_discovered")
                    ):
                        keep = True
                        marker_kept = True
                    if keep:
                        out.write(line + "\n")
                        last_kept = rec
                        if ready_feed:
                            kept_ready_feeds.add(ready_feed)
                        continue
                    dropped_events += 1
                    if isinstance(payload, dict):
                        for variant, key in _TRUNCATION_HEALTH_KEYS:
                            if variant in payload:
                                dropped_health[key] += 1

            health = dict(original_summary.get("health") or {})
            for _variant, key in _TRUNCATION_HEALTH_KEYS:
                if key in health:
                    health[key] = max(0, int(health.get(key, 0)) - int(dropped_health.get(key, 0)))

            renumbered: list[dict[str, Any]] = []
            for pos, window in enumerate(
                sorted(retained_records, key=lambda w: int(w.get("window_index") or 0))
            ):
                copy = dict(window)
                copy["window_index"] = pos + 1
                renumbered.append(copy)

            stats: dict[str, Any] = {
                "accepted_windows": retained_count,
                "excluded_windows": len(excluded),
                "excluded_window_slugs": excluded_slugs,
                "excluded_window_reasons": dict(excluded_reasons or {}),
                "retained_ranges": ranges,
                "dropped_events": dropped_events,
                "dropped_health_counts": dropped_health,
                "kept_ready_feeds": sorted(kept_ready_feeds),
                "settlement_marker_kept": marker_kept,
                "source_requested_windows": original_summary.get("requested_windows"),
                "source_observed_windows": original_summary.get("observed_windows"),
                "source_completed_windows": original_summary.get("completed_windows"),
                "source_incomplete_windows": original_summary.get("incomplete_windows"),
                "source_shutdown_reason": original_summary.get("shutdown_reason"),
                "source_feed_health": dict(original_summary.get("health") or {}),
                "stats_note": "clob_stats/binance_stats counters remain session-wide; not recomputed",
            }

            new_summary = dict(original_summary)
            new_summary["requested_windows"] = retained_count
            new_summary["observed_windows"] = retained_count
            new_summary["completed_windows"] = retained_count
            new_summary["incomplete_windows"] = 0
            new_summary["shutdown_reason"] = "completed_requested_windows"
            new_summary["windows"] = renumbered
            new_summary["health"] = health
            new_summary["truncation"] = stats

            tail_ts_ms = int(last_kept["ts_unix_ms"]) if last_kept else 0
            tail_mono_ns = (int(last_kept["mono_ns"]) if last_kept else 0) + 1
            out.write(
                json.dumps(
                    {
                        "ts_unix_ms": tail_ts_ms,
                        "mono_ns": tail_mono_ns,
                        "event": "feeds_summary",
                        "payload": new_summary,
                    }
                )
                + "\n"
            )
    except BaseException:
        dest_path.unlink(missing_ok=True)
        raise

    return stats


def verify_capture_file(
    capture_path: Path,
    *,
    binary: Path,
    feeds_replay_out: Path | None = None,
    existing_metadata: list[dict[str, Any]] | None = None,
    cwd: Path = REPO_ROOT,
) -> dict[str, Any]:
    resolved = assert_not_holdout_or_dev_path(capture_path, allow_inprogress=True)
    if not resolved.is_file():
        raise PipelineError(f"Capture file does not exist: {resolved}")

    assert_no_dotenv(cwd)
    safe_env = build_safe_env()

    if feeds_replay_out is not None:
        if feeds_replay_out.exists() and feeds_replay_out.stat().st_size > 0:
            raise PipelineError(f"Refusing to overwrite existing feeds replay report: {feeds_replay_out}")
        feeds_replay_out.parent.mkdir(parents=True, exist_ok=True)
        cmd = [str(binary), "feeds", "--replay", str(resolved), "--replay-out", str(feeds_replay_out)]
    else:
        cmd = [str(binary), "feeds", "--replay", str(resolved)]

    proc = subprocess.run(
        cmd,
        cwd=cwd,
        env=safe_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    feeds_replay_ok = proc.returncode == 0
    feeds_replay_report: dict[str, Any] | None = None
    if feeds_replay_out is not None and feeds_replay_out.is_file():
        for line in feeds_replay_out.read_text(encoding="utf-8").splitlines():
            if line.strip():
                feeds_replay_report = json.loads(line).get("payload")

    event_counts: Counter[str] = Counter()
    discovered_markets: list[dict[str, Any]] = []
    clock_syncs: list[dict[str, Any]] = []
    feed_health_events: list[dict[str, Any]] = []
    window_marks: list[tuple[str, int]] = []
    feeds_summary: dict[str, Any] | None = None
    first_ts_ms: int | None = None
    last_ts_ms: int | None = None
    prev_mono_ns: int | None = None
    outer_non_monotonic = 0
    invalid_lines = 0

    with resolved.open("r", encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                invalid_lines += 1
                continue
            ts_ms = int(rec["ts_unix_ms"])
            mono_ns = int(rec["mono_ns"])
            ev = str(rec["event"])
            payload = rec.get("payload") or {}
            event_counts[ev] += 1
            if first_ts_ms is None:
                first_ts_ms = ts_ms
            last_ts_ms = ts_ms
            if prev_mono_ns is not None and mono_ns < prev_mono_ns:
                outer_non_monotonic += 1
            prev_mono_ns = mono_ns

            if ev == "market_discovered":
                discovered_markets.append(payload)
            elif ev == "clock_sync":
                clock_syncs.append(payload)
            elif ev == "feed_health":
                feed_health_events.append(payload)
                if isinstance(payload, dict):
                    if "RingOverflow" in payload:
                        window_marks.append(("overflow", ts_ms))
                    elif "Disconnected" in payload:
                        window_marks.append(("disconnects", ts_ms))
                    elif "StaleTimeout" in payload:
                        window_marks.append(("stale_timeouts", ts_ms))
                    elif (
                        "Ready" in payload
                        and (payload["Ready"] or {}).get("feed") == "PolymarketClob"
                    ):
                        window_marks.append(("clob_ready", ts_ms))
            elif ev == "feeds_summary":
                feeds_summary = payload

    capture_sha256 = sha256_file(resolved)
    byte_size = resolved.stat().st_size

    window_slugs = [str(m.get("slug", "")) for m in discovered_markets]
    utc_days = sorted(
        {
            datetime.fromtimestamp(int(m["start_ts_ms"]) / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
            for m in discovered_markets
            if m.get("start_ts_ms") is not None
        }
    )

    requested_windows = (feeds_summary or {}).get("requested_windows")
    summary_windows = list((feeds_summary or {}).get("windows") or [])
    observed_windows = int((feeds_summary or {}).get("observed_windows", len(discovered_markets)))
    completed_windows = int((feeds_summary or {}).get("completed_windows", 0))
    incomplete_windows = int((feeds_summary or {}).get("incomplete_windows", observed_windows))
    shutdown_reason = str((feeds_summary or {}).get("shutdown_reason", "missing_feeds_summary"))

    clock_drift_exceeded = any(bool(cs.get("drift_exceeded", False)) for cs in clock_syncs)
    health_summary = (feeds_summary or {}).get("health") or {}
    clob_stats = (feeds_summary or {}).get("clob_stats") or {}
    binance_stats = (feeds_summary or {}).get("binance_stats") or {}
    ring_overflows = int(health_summary.get("ring_overflows", 0))
    stale_timeouts = int(health_summary.get("stale_timeouts", 0))
    disconnects = int(health_summary.get("disconnects", 0))

    duplicate_of: list[str] = []
    overlaps_with: list[dict[str, Any]] = []
    if existing_metadata:
        cur_slug_set = set(window_slugs)
        for prior in existing_metadata:
            prior_id = str(prior.get("capture_id", ""))
            if prior.get("capture_sha256") == capture_sha256:
                duplicate_of.append(prior_id)
            prior_slugs = set(prior.get("window_slugs") or [])
            shared_slugs = sorted(cur_slug_set & prior_slugs)
            if shared_slugs:
                overlaps_with.append({"capture_id": prior_id, "shared_slugs": shared_slugs})

    has_poly_ready = any(
        isinstance(h, dict) and "Ready" in h and (h["Ready"] or {}).get("feed") == "PolymarketClob"
        for h in feed_health_events
    )
    has_bin_ready = any(
        isinstance(h, dict) and "Ready" in h and (h["Ready"] or {}).get("feed") == "BinanceSpot"
        for h in feed_health_events
    )

    hard_issues: list[str] = []
    truncation_issues: list[str] = []
    if invalid_lines > 0:
        hard_issues.append(f"invalid_json_lines={invalid_lines}")
    if not feeds_replay_ok:
        hard_issues.append(f"feeds_replay_failed(rc={proc.returncode})")
    if feeds_summary is None:
        hard_issues.append("missing_feeds_summary")
    else:
        if incomplete_windows > 0:
            truncation_issues.append(f"incomplete_windows={incomplete_windows}")
        if requested_windows is not None and completed_windows < int(requested_windows):
            truncation_issues.append(
                f"completed_lt_requested({completed_windows}<{requested_windows})"
            )
        if requested_windows is not None and shutdown_reason != "completed_requested_windows":
            truncation_issues.append(f"unexpected_shutdown_reason={shutdown_reason}")
    if outer_non_monotonic > 0:
        hard_issues.append(f"outer_non_monotonic={outer_non_monotonic}")
    if clock_drift_exceeded:
        hard_issues.append("clock_drift_exceeded")
    if not discovered_markets:
        hard_issues.append("zero_markets_discovered")
    if not has_poly_ready or not has_bin_ready:
        hard_issues.append(f"feed_ready_missing(poly={has_poly_ready},binance={has_bin_ready})")
    mark_hits = _marks_by_window(summary_windows, window_marks)
    attributed_overflows = sum(mark_hits.get("overflow", {}).values())
    if ring_overflows > attributed_overflows:
        hard_issues.append(
            f"ring_overflows_unattributed(summary={ring_overflows},"
            f"attributed={attributed_overflows})"
        )
    if duplicate_of:
        hard_issues.append(f"duplicate_sha256_of={duplicate_of}")
    if overlaps_with:
        hard_issues.append(f"overlapping_windows={overlaps_with}")

    excluded_window_reasons: dict[str, str] = {}
    accepted_window_records = []
    for window in sorted(
        (w for w in summary_windows if isinstance(w, dict)),
        key=lambda w: int(w.get("window_index") or 0),
    ):
        window_idx = int(window.get("window_index") or 0)
        hits = {
            kind: mark_hits.get(kind, {}).get(window_idx, 0)
            for kind in ("overflow", "disconnects", "stale_timeouts", "clob_ready")
        }
        reasons: list[str] = []
        if not window.get("complete"):
            reasons.append("incomplete_window")
        if not hits["clob_ready"]:
            reasons.append("clob_ready_missing")
        if hits["overflow"]:
            reasons.append(f"ring_overflow_events={hits['overflow']}")
        gaps = {
            kind: hits[kind] for kind in ("disconnects", "stale_timeouts") if hits[kind]
        }
        if gaps:
            reasons.append(
                "feed_gap_events("
                + ",".join(f"{kind}={count}" for kind, count in sorted(gaps.items()))
                + ")"
            )
        if reasons:
            excluded_window_reasons[str(window.get("slug", ""))] = "; ".join(reasons)
            continue
        accepted_window_records.append(window)
    accepted_windows = len(accepted_window_records)
    if accepted_windows < 1:
        hard_issues.append("no_complete_windows_retained")
    integrity_ok = not hard_issues
    issues = hard_issues + truncation_issues

    truncation_provenance: dict[str, Any] | None = None
    if isinstance(feeds_summary, dict):
        block = feeds_summary.get("truncation")
        if isinstance(block, dict):
            truncation_provenance = dict(block)

    metadata: dict[str, Any] = {
        "schema_version": 1,
        "capture_id": resolved.stem,
        "capture_path": str(resolved),
        "capture_sha256": capture_sha256,
        "byte_size": byte_size,
        "verified_utc": utc_now_iso(),
        "start_ts_ms": first_ts_ms,
        "end_ts_ms": last_ts_ms,
        "start_utc": (
            datetime.fromtimestamp(first_ts_ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            if first_ts_ms is not None
            else None
        ),
        "end_utc": (
            datetime.fromtimestamp(last_ts_ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            if last_ts_ms is not None
            else None
        ),
        "utc_days": utc_days,
        "window_slugs": window_slugs,
        "requested_windows": (feeds_summary or {}).get("requested_windows"),
        "observed_windows": observed_windows,
        "completed_windows": completed_windows,
        "incomplete_windows": incomplete_windows,
        "shutdown_reason": shutdown_reason,
        "windows": summary_windows,
        "event_counts": dict(sorted(event_counts.items())),
        "total_lines": sum(event_counts.values()),
        "invalid_lines": invalid_lines,
        "outer_non_monotonic": outer_non_monotonic,
        "feeds_replay_ok": feeds_replay_ok,
        "feeds_replay_report": feeds_replay_report,
        "feeds_replay_stderr_tail": proc.stderr[-800:] if not feeds_replay_ok else "",
        "clock_syncs": clock_syncs,
        "clock_drift_exceeded": clock_drift_exceeded,
        "feed_health_events_count": len(feed_health_events),
        "feed_health_ready": {"polymarket_clob": has_poly_ready, "binance_spot": has_bin_ready},
        "health_summary": health_summary,
        "clob_stats": clob_stats,
        "binance_stats": binance_stats,
        "ring_overflows": ring_overflows,
        "stale_timeouts": stale_timeouts,
        "disconnects": disconnects,
        "duplicate_of": duplicate_of,
        "overlaps_with": overlaps_with,
        "accepted_windows": accepted_windows,
        "retained_window_records": accepted_window_records,
        "excluded_window_reasons": excluded_window_reasons,

        "summary_payload": feeds_summary or {},
        "hard_issues": hard_issues,
        "truncation_issues": truncation_issues,
        "integrity_ok": integrity_ok,
        "issues": issues,
    }
    if truncation_provenance is not None:
        metadata["truncation"] = truncation_provenance
        if not metadata["excluded_window_reasons"]:
            metadata["excluded_window_reasons"] = {
                str(slug): str(reason)
                for slug, reason in (
                    truncation_provenance.get("excluded_window_reasons") or {}
                ).items()
            }
        source_health = truncation_provenance.get("source_feed_health")
        if isinstance(source_health, dict):
            metadata["source_feed_health"] = dict(source_health)
    return metadata


def compare_paired_manifests(baseline: dict[str, Any], candidate: dict[str, Any]) -> list[str]:
    """Mirror `experiment_manifest.rs::compare_paired_manifests` plus strict candidate checks."""
    mismatches: list[str] = []
    if baseline.get("git_commit_sha") != candidate.get("git_commit_sha"):
        mismatches.append(
            f"git_commit_sha mismatch: {baseline.get('git_commit_sha')} != {candidate.get('git_commit_sha')}"
        )
    if baseline.get("git_dirty") or candidate.get("git_dirty"):
        mismatches.append(
            f"git_dirty flagged: baseline={baseline.get('git_dirty')}, candidate={candidate.get('git_dirty')}"
        )
    if baseline.get("binary_sha256") != candidate.get("binary_sha256"):
        mismatches.append("binary_sha256 mismatch")
    if baseline.get("runtime_mode") != candidate.get("runtime_mode"):
        mismatches.append(
            f"runtime_mode mismatch: {baseline.get('runtime_mode')} != {candidate.get('runtime_mode')}"
        )
    if baseline.get("dataset_or_session_id") != candidate.get("dataset_or_session_id"):
        mismatches.append("dataset_or_session_id mismatch")
    if baseline.get("input_capture_sha256") != candidate.get("input_capture_sha256"):
        mismatches.append("input_capture_sha256 mismatch")
    if baseline.get("simulator_config_sha256") != candidate.get("simulator_config_sha256"):
        mismatches.append("simulator_config_sha256 mismatch")
    if baseline.get("strategy_config_sha256") != candidate.get("strategy_config_sha256"):
        mismatches.append("strategy_config_sha256 mismatch")
    if baseline.get("feed_health_policy") != candidate.get("feed_health_policy"):
        mismatches.append("feed_health_policy mismatch")
    if baseline.get("queue_model_version") != candidate.get("queue_model_version"):
        mismatches.append("queue_model_version mismatch")
    if baseline.get("latency_model") != candidate.get("latency_model"):
        mismatches.append("latency_model mismatch")
    if baseline.get("fee_config") != candidate.get("fee_config"):
        mismatches.append("fee_config mismatch")

    if baseline.get("candidate_settings") != FROZEN_BASELINE_SETTINGS:
        mismatches.append(
            f"baseline candidate_settings unexpected: {baseline.get('candidate_settings')}"
        )
    if candidate.get("candidate_settings") != FROZEN_CANDIDATE_SETTINGS:
        mismatches.append(
            f"candidate candidate_settings mismatch: {candidate.get('candidate_settings')} != {FROZEN_CANDIDATE_SETTINGS}"
        )
    return mismatches


def verify_finalization_integrity(
    manifest_path: Path,
    finalization_path: Path,
    output_jsonl_path: Path,
) -> tuple[list[str], dict[str, Any], dict[str, Any]]:
    """Mirror `experiment_manifest.rs::verify_finalization_integrity`."""
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    actual_manifest_sha = sha256_bytes(manifest_bytes)

    fin_bytes = finalization_path.read_bytes()
    fin = json.loads(fin_bytes.decode("utf-8"))

    actual_output_sha = sha256_file(output_jsonl_path)
    errors: list[str] = []
    if fin.get("experiment_id") != manifest.get("experiment_id"):
        errors.append(
            f"experiment_id mismatch: {manifest.get('experiment_id')} != {fin.get('experiment_id')}"
        )
    if fin.get("manifest_sha256") != actual_manifest_sha:
        errors.append("manifest_sha256 mismatch")
    if fin.get("output_jsonl_sha256") != actual_output_sha:
        errors.append("output_jsonl_sha256 mismatch")
    if not fin.get("reconciliation_ok") or fin.get("reconciliation_diff_micro") != 0:
        errors.append(
            f"reconciliation failed: ok={fin.get('reconciliation_ok')}, diff={fin.get('reconciliation_diff_micro')}"
        )
    if not fin.get("session_valid") or fin.get("invalidation_reasons"):
        errors.append(
            f"session invalid: valid={fin.get('session_valid')}, reasons={fin.get('invalidation_reasons')}"
        )
    return errors, manifest, fin


def parse_and_reconcile_lifecycle_jsonl(jsonl_path: Path, label: str) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    event_counts: Counter[str] = Counter()
    windows: list[dict[str, Any]] = []
    merges: list[dict[str, Any]] = []
    fills: list[dict[str, Any]] = []
    entry_gates: list[dict[str, Any]] = []
    order_lifecycles: list[dict[str, Any]] = []
    flattens: list[dict[str, Any]] = []
    flattens_unfilled: list[dict[str, Any]] = []
    order_actions: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []

    with jsonl_path.open("r", encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, 1):
            stripped = raw.strip()
            if not stripped:
                continue
            try:
                rec = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise PipelineError(f"[{label}] invalid JSON on line {line_no}: {exc}") from exc
            rows.append(rec)
            ev = str(rec.get("event"))
            payload = rec.get("payload") or {}
            event_counts[ev] += 1
            if ev == "window_end":
                windows.append(payload)
            elif ev == "merge":
                merges.append(payload)
            elif ev == "fill":
                fills.append(payload)
            elif ev == "entry_gate":
                entry_gates.append(payload)
            elif ev == "order_lifecycle":
                order_lifecycles.append(payload)
            elif ev == "flatten":
                flattens.append(payload)
            elif ev == "flatten_unfilled":
                flattens_unfilled.append(payload)
            elif ev == "order_action":
                order_actions.append(payload)
            elif ev == "summary":
                summaries.append(payload)

    if len(summaries) != 1:
        raise PipelineError(f"[{label}] expected 1 summary event, got {len(summaries)}")
    if not windows:
        raise PipelineError(f"[{label}] expected >=1 window_end event, got 0")

    summary = summaries[0]
    win_net = sum(int(w["net_pnl_micro"]) for w in windows)
    win_real = sum(int(w["realized_pnl_micro"]) for w in windows)
    win_unreal = sum(int(w["unrealized_pnl_micro"]) for w in windows)
    win_incomplete_mtm = sum(int(w["incomplete_window_mtm_pnl_micro"]) for w in windows)
    win_settle = sum(int(w["settlement_pnl_delta_micro"]) for w in windows)
    win_fills = sum(int(w["fills_count"]) for w in windows)
    win_merges = sum(int(w["merges_count"]) for w in windows)
    win_flattens = sum(int(w["flattens_executed"]) for w in windows)
    win_fees = sum(int(w["fees_paid_micro"]) for w in windows)
    win_rebate = sum(int(w["estimated_rebate_micro"]) for w in windows)
    win_gate_evals = sum(int(w["entry_gate_evals"]) for w in windows)
    win_gate_acts = sum(int(w["entry_gate_activations"]) for w in windows)
    win_gate_sups = sum(int(w["entry_gate_suppressions"]) for w in windows)
    win_gate_cancels = sum(int(w["entry_gate_cancels"]) for w in windows)
    win_complete_count = sum(1 for w in windows if w.get("complete"))
    win_incomplete_count = sum(1 for w in windows if not w.get("complete"))
    win_dust_sum = sum(int(w["residual_dust_shares_micro"]) for w in windows)
    win_stranded_sum = sum(int(w["residual_stranded_shares_micro"]) for w in windows)

    merge_gain_sum = sum(int(m["realized_gain_micro"]) for m in merges)
    pos_merge = sum(int(m["realized_gain_micro"]) for m in merges if int(m["realized_gain_micro"]) > 0)
    neg_merge = sum(int(m["realized_gain_micro"]) for m in merges if int(m["realized_gain_micro"]) < 0)

    checks = [
        ("net_pnl_micro", win_net, int(summary["net_pnl_micro"])),
        ("realized_pnl_micro", win_real, int(summary["realized_pnl_micro"])),
        ("unrealized_pnl_micro", win_unreal, int(summary["unrealized_pnl_micro"])),
        (
            "realized_plus_unrealized_vs_net",
            int(summary["realized_pnl_micro"]) + int(summary["unrealized_pnl_micro"]),
            int(summary["net_pnl_micro"]),
        ),
        (
            "incomplete_window_mtm_pnl_micro",
            win_incomplete_mtm,
            int(summary["incomplete_window_mtm_pnl_micro"]),
        ),
        ("settlement_pnl_micro", win_settle, int(summary["settlement_pnl_micro"])),
        ("fills_count_win", win_fills, int(summary["fills_count"])),
        ("fills_count_events", len(fills), int(summary["fills_count"])),
        (
            "partial_plus_full_fills",
            int(summary["partial_fills_count"]) + int(summary["full_fills_count"]),
            int(summary["fills_count"]),
        ),
        ("merges_count_win", win_merges, int(summary["merges_count"])),
        ("merges_count_events", len(merges), int(summary["merges_count"])),
        ("total_merge_gain_micro", merge_gain_sum, int(summary["total_merge_gain_micro"])),
        ("positive_merge_gain_micro", pos_merge, int(summary["positive_merge_gain_micro"])),
        ("negative_merge_loss_micro", abs(neg_merge), int(summary["negative_merge_loss_micro"])),
        ("flattens_executed", win_flattens, int(summary["flattens_executed"])),
        ("fees_paid_micro", win_fees, int(summary["fees_paid_micro"])),
        ("estimated_rebate_micro", win_rebate, int(summary["estimated_rebate_micro"])),
        ("windows_total", len(windows), int(summary["windows_total"])),
        ("windows_complete", win_complete_count, int(summary["windows_complete"])),
        ("windows_incomplete", win_incomplete_count, int(summary["windows_incomplete"])),
        ("residual_dust_shares_micro", win_dust_sum, int(summary["residual_dust_shares_micro"])),
        (
            "residual_stranded_shares_micro",
            win_stranded_sum,
            int(summary["residual_stranded_shares_micro"]),
        ),
        ("entry_gate_evals", win_gate_evals, int(summary["entry_gate_evals"])),
        ("entry_gate_activations", win_gate_acts, int(summary["entry_gate_activations"])),
        ("entry_gate_suppressions", win_gate_sups, int(summary["entry_gate_suppressions"])),
        ("entry_gate_cancels", win_gate_cancels, int(summary["entry_gate_cancels"])),
        ("reconciliation_diff_micro", int(summary["reconciliation_diff_micro"]), 0),
        ("out_of_order_events", int(summary["out_of_order_events"]), 0),
    ]
    reconciliation_errors = [f"{name}: {lhs} != {rhs}" for name, lhs, rhs in checks if lhs != rhs]

    # Verify strict realized vs incomplete-window MTM separation
    for w in windows:
        if w.get("complete") and int(w["incomplete_window_mtm_pnl_micro"]) != 0:
            reconciliation_errors.append(
                f"complete window {w.get('market_slug')} has nonzero incomplete_window_mtm_pnl_micro"
            )
        if not w.get("complete") and int(w["incomplete_window_mtm_pnl_micro"]) != int(
            w["unrealized_pnl_micro"]
        ):
            reconciliation_errors.append(
                f"incomplete window {w.get('market_slug')} incomplete_window_mtm_pnl_micro != unrealized_pnl_micro"
            )

    if win_incomplete_count == 0 and int(summary["incomplete_window_mtm_pnl_micro"]) != 0:
        reconciliation_errors.append(
            f"zero incomplete windows yet incomplete_window_mtm_pnl_micro={summary['incomplete_window_mtm_pnl_micro']}"
        )

    # Verify fill telemetry fields
    fill_telemetry_errors: list[str] = []
    partial_from_events = 0
    for idx, f in enumerate(fills):
        missing = [k for k in REQUIRED_FILL_TELEMETRY_FIELDS if k not in f]
        if missing:
            fill_telemetry_errors.append(f"fill[{idx}] missing {missing}")
        elif f.get("is_partial_fill"):
            partial_from_events += 1
    if partial_from_events != int(summary["partial_fills_count"]):
        fill_telemetry_errors.append(
            f"partial_fills_count mismatch: events={partial_from_events} != summary={summary['partial_fills_count']}"
        )

    # Verify order_lifecycle telemetry fields
    lifecycle_errors: list[str] = []
    lifecycle_kinds: Counter[str] = Counter()
    cancel_latencies: list[int] = []
    for idx, ol in enumerate(order_lifecycles):
        missing = [k for k in REQUIRED_ORDER_LIFECYCLE_FIELDS if k not in ol]
        if missing:
            lifecycle_errors.append(f"order_lifecycle[{idx}] missing {missing}")
        kind = str(ol.get("event_kind", ""))
        lifecycle_kinds[kind] += 1
        if kind == "cancel_ack" and ol.get("cancel_latency_ms") is not None:
            cancel_latencies.append(int(ol["cancel_latency_ms"]))

    if int(summary["orders_submitted"]) + int(summary["orders_replaced"]) > 0 and lifecycle_kinds["submitted"] == 0:
        lifecycle_errors.append("orders submitted/replaced > 0 but zero order_lifecycle submitted events")
    if int(summary["cancel_latency_samples"]) != len(cancel_latencies):
        lifecycle_errors.append(
            f"cancel_latency_samples mismatch: summary={summary['cancel_latency_samples']} != events={len(cancel_latencies)}"
        )

    return {
        "label": label,
        "rows": rows,
        "event_counts": dict(sorted(event_counts.items())),
        "summary": summary,
        "windows": windows,
        "merges": merges,
        "fills": fills,
        "entry_gates": entry_gates,
        "order_lifecycles": order_lifecycles,
        "lifecycle_kinds": dict(sorted(lifecycle_kinds.items())),
        "flattens": flattens,
        "flattens_unfilled": flattens_unfilled,
        "order_actions": order_actions,
        "reconciliation_errors": reconciliation_errors,
        "fill_telemetry_errors": fill_telemetry_errors,
        "lifecycle_errors": lifecycle_errors,
    }


def _strip_profiling_latencies(record: dict[str, Any]) -> dict[str, Any]:
    if record.get("event") != "summary":
        return record
    cloned = dict(record)
    payload = dict(record.get("payload") or {})
    for field in PROFILING_LATENCY_FIELDS:
        payload.pop(field, None)
    cloned["payload"] = payload
    return cloned


def verify_deterministic_repeat(run1_rows: list[dict[str, Any]], run2_rows: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    if len(run1_rows) != len(run2_rows):
        errors.append(f"line count mismatch: run1={len(run1_rows)} vs run2={len(run2_rows)}")
        return errors
    for idx, (r1, r2) in enumerate(zip(run1_rows, run2_rows), 1):
        c1 = _strip_profiling_latencies(r1)
        c2 = _strip_profiling_latencies(r2)
        if c1 != c2:
            errors.append(f"line {idx} ({r1.get('event')}) differs between baseline runs")
            if len(errors) >= 10:
                break
    return errors


def inspect_candidate_telemetry(parsed: dict[str, Any]) -> dict[str, Any]:
    summary = parsed["summary"]
    gates = parsed["entry_gates"]
    errors: list[str] = []

    for idx, g in enumerate(gates):
        missing = [k for k in REQUIRED_ENTRY_GATE_FIELDS if k not in g]
        if missing:
            errors.append(f"entry_gate[{idx}] missing {missing}")
        if g.get("mode") != FROZEN_CANDIDATE_SETTINGS["mode"]:
            errors.append(f"entry_gate[{idx}] unexpected mode={g.get('mode')}")
        if g.get("threshold_spread_micro") != FROZEN_CANDIDATE_SETTINGS["spread_threshold_micro"]:
            errors.append(f"entry_gate[{idx}] unexpected threshold={g.get('threshold_spread_micro')}")
        if g.get("flow_window_ms") != FROZEN_CANDIDATE_SETTINGS["flow_window_ms"]:
            errors.append(f"entry_gate[{idx}] unexpected flow_window_ms={g.get('flow_window_ms')}")

    spreads = [int(g["spread_micro"]) for g in gates if g.get("spread_micro") is not None]
    flows = [int(g["trailing_signed_flow_micro"]) for g in gates if g.get("trailing_signed_flow_micro") is not None]
    wide_spreads = sum(1 for s in spreads if s >= FROZEN_CANDIDATE_SETTINGS["spread_threshold_micro"])
    positive_flows = sum(1 for f in flows if f > 0)
    both_while_flat = sum(
        1
        for g in gates
        if g.get("is_flat")
        and g.get("spread_micro") is not None
        and int(g["spread_micro"]) >= FROZEN_CANDIDATE_SETTINGS["spread_threshold_micro"]
        and int(g.get("trailing_signed_flow_micro", 0)) > 0
    )

    evals = int(summary["entry_gate_evals"])
    acts = int(summary["entry_gate_activations"])
    sups = int(summary["entry_gate_suppressions"])
    cancels = int(summary["entry_gate_cancels"])
    if evals == 0:
        errors.append("entry_gate_evals == 0 in candidate summary")

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "entry_gate_events_emitted": len(gates),
        "entry_gate_evals": evals,
        "entry_gate_activations": acts,
        "entry_gate_suppressions": sups,
        "entry_gate_cancels": cancels,
        "spread_samples": len(spreads),
        "spread_min_micro": min(spreads) if spreads else None,
        "spread_max_micro": max(spreads) if spreads else None,
        "spread_ge_30000_events": wide_spreads,
        "positive_adverse_flow_events": positive_flows,
        "flat_and_both_conditions_events": both_while_flat,
        "zero_activation_explanation": (
            "Candidate gate evaluated every eligible tick; zero activations occurred because "
            "spread >= $0.03 and positive adverse trailing flow (Sell - Buy > 0) while flat did not "
            "co-occur during this short market sample."
            if acts == 0 and len(errors) == 0
            else None
        ),
    }


def _sidecar_paths(jsonl_path: Path) -> tuple[Path, Path]:
    return jsonl_path.with_suffix(".manifest.json"), jsonl_path.with_suffix(".finalization.json")


def run_replay_variant(
    *,
    binary: Path,
    capture_path: Path,
    out_jsonl: Path,
    variant: str,
    stream_output: bool = False,
    cwd: Path = REPO_ROOT,
) -> dict[str, Any]:
    manifest_path, fin_path = _sidecar_paths(out_jsonl)
    for p in (out_jsonl, manifest_path, fin_path):
        if p.exists():
            raise PipelineError(f"Refusing to overwrite existing replay artifact: {p}")

    assert_no_dotenv(cwd)
    safe_env = build_safe_env()
    if variant == "baseline":
        cli_args = build_baseline_cli_args(capture_path, out_jsonl)
    elif variant == "candidate":
        cli_args = build_candidate_cli_args(capture_path, out_jsonl)
    else:
        raise PipelineError(f"Unknown variant: {variant}")

    t0 = time.perf_counter()
    if stream_output:
        proc = subprocess.run(
            [str(binary), *cli_args],
            cwd=cwd,
            env=safe_env,
        )
    else:
        proc = subprocess.run(
            [str(binary), *cli_args],
            cwd=cwd,
            env=safe_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    elapsed_s = round(time.perf_counter() - t0, 3)
    if proc.returncode != 0:
        if stream_output:
            raise PipelineError(
                f"{variant} replay failed (rc={proc.returncode}); see streamed terminal output above."
            )
        raise PipelineError(
            f"{variant} replay failed (rc={proc.returncode}):\n"
            f"STDOUT tail:\n{proc.stdout[-1500:]}\nSTDERR tail:\n{proc.stderr[-1500:]}"
        )

    fin_errors, manifest, fin = verify_finalization_integrity(manifest_path, fin_path, out_jsonl)
    parsed = parse_and_reconcile_lifecycle_jsonl(out_jsonl, variant)
    return {
        "variant": variant,
        "elapsed_secs": elapsed_s,
        "jsonl_path": str(out_jsonl),
        "manifest_path": str(manifest_path),
        "finalization_path": str(fin_path),
        "manifest": manifest,
        "finalization": fin,
        "finalization_errors": fin_errors,
        "parsed": parsed,
    }


def verify_paired_replay_bundle(
    *,
    capture_path: Path,
    baseline1: dict[str, Any],
    candidate: dict[str, Any],
    baseline2: dict[str, Any] | None = None,
) -> dict[str, Any]:
    capture_sha = sha256_file(capture_path)
    runs = [("baseline_run1", baseline1), ("candidate_run1", candidate)]
    if baseline2 is not None:
        runs.append(("baseline_run2", baseline2))

    errors: list[str] = []
    manifest_checks: dict[str, Any] = {}

    for name, run in runs:
        if run["finalization_errors"]:
            errors.extend(f"{name}.finalization: {e}" for e in run["finalization_errors"])
        parsed = run["parsed"]
        if parsed["reconciliation_errors"]:
            errors.extend(f"{name}.reconciliation: {e}" for e in parsed["reconciliation_errors"])
        if parsed["fill_telemetry_errors"]:
            errors.extend(f"{name}.fill_telemetry: {e}" for e in parsed["fill_telemetry_errors"])
        if parsed["lifecycle_errors"]:
            errors.extend(f"{name}.order_lifecycle: {e}" for e in parsed["lifecycle_errors"])
        if run["manifest"].get("input_capture_sha256") != capture_sha:
            errors.append(
                f"{name}.input_capture_sha256 != raw capture sha256 ({run['manifest'].get('input_capture_sha256')} != {capture_sha})"
            )
        errors.extend(scan_object_for_secrets(run["manifest"], f"{name}.manifest"))
        errors.extend(scan_object_for_secrets(run["finalization"], f"{name}.finalization"))

    paired_mismatches = compare_paired_manifests(baseline1["manifest"], candidate["manifest"])
    errors.extend(f"paired_manifest: {m}" for m in paired_mismatches)
    manifest_checks["baseline_vs_candidate_mismatches"] = paired_mismatches

    if baseline2 is not None:
        repeat_manifest_mismatches = [
            m
            for m in compare_paired_manifests(
                baseline1["manifest"],
                {**baseline2["manifest"], "candidate_settings": FROZEN_CANDIDATE_SETTINGS},
            )
            if "candidate_settings" not in m
        ]
        if baseline1["manifest"].get("candidate_settings") != baseline2["manifest"].get(
            "candidate_settings"
        ):
            repeat_manifest_mismatches.append("baseline1 vs baseline2 candidate_settings mismatch")
        errors.extend(f"repeat_manifest: {m}" for m in repeat_manifest_mismatches)
        manifest_checks["baseline1_vs_baseline2_mismatches"] = repeat_manifest_mismatches

        repeat_diffs = verify_deterministic_repeat(
            baseline1["parsed"]["rows"], baseline2["parsed"]["rows"]
        )
        errors.extend(f"baseline_repeat: {d}" for d in repeat_diffs)
    else:
        repeat_diffs = []

    base_ticks = int(baseline1["parsed"]["summary"]["ticks_evaluated"])
    cand_ticks = int(candidate["parsed"]["summary"]["ticks_evaluated"])
    base_slugs = [w.get("market_slug") for w in baseline1["parsed"]["windows"]]
    cand_slugs = [w.get("market_slug") for w in candidate["parsed"]["windows"]]
    if base_ticks != cand_ticks:
        errors.append(f"ticks_evaluated mismatch: baseline={base_ticks} != candidate={cand_ticks}")
    if base_slugs != cand_slugs:
        errors.append(f"window slug sequence mismatch: baseline={base_slugs} != candidate={cand_slugs}")
    for run_label, slug_seq in (("baseline", base_slugs), ("candidate", cand_slugs)):
        duplicates = _duplicate_window_slugs([str(s) for s in slug_seq])
        if duplicates:
            errors.append(
                f"duplicate window slugs in {run_label} run: {duplicates} "
                "(window identity must be unique for paired evaluation)"
            )

    cand_telemetry = inspect_candidate_telemetry(candidate["parsed"])
    if not cand_telemetry["ok"]:
        errors.extend(f"candidate_telemetry: {e}" for e in cand_telemetry["errors"])

    return {
        "schema_version": 1,
        "verified_utc": utc_now_iso(),
        "capture_id": capture_path.stem,
        "capture_path": str(capture_path),
        "capture_sha256": capture_sha,
        "all_passed": len(errors) == 0,
        "errors": errors,
        "paired_input_and_ordering": {
            "capture_sha256_all_match": all(
                r["manifest"].get("input_capture_sha256") == capture_sha for _, r in runs
            ),
            "ticks_evaluated_baseline": base_ticks,
            "ticks_evaluated_candidate": cand_ticks,
            "window_slugs_baseline": base_slugs,
            "window_slugs_candidate": cand_slugs,
            "out_of_order_events": {
                name: int(r["parsed"]["summary"]["out_of_order_events"]) for name, r in runs
            },
        },
        "manifest_checks": manifest_checks,
        "deterministic_baseline_repeat": {
            "executed": baseline2 is not None,
            "identical": len(repeat_diffs) == 0 if baseline2 is not None else None,
            "compared_events": len(baseline1["parsed"]["rows"]),
            "diffs": repeat_diffs,
        },
        "candidate_telemetry": cand_telemetry,
        "runs": {
            name: {
                "experiment_id": r["manifest"]["experiment_id"],
                "elapsed_secs": r["elapsed_secs"],
                "jsonl_path": r["jsonl_path"],
                "manifest_path": r["manifest_path"],
                "finalization_path": r["finalization_path"],
                "manifest": r["manifest"],
                "finalization": r["finalization"],
                "event_counts": r["parsed"]["event_counts"],
                "lifecycle_kinds": r["parsed"]["lifecycle_kinds"],
                "summary": r["parsed"]["summary"],
            }
            for name, r in runs
        },
    }


def _compute_clustered_se(values: list[float]) -> float | None:
    n = len(values)
    if n < 2:
        return None
    mean = sum(values) / n
    var = sum((x - mean) ** 2 for x in values) / (n - 1)
    return math.sqrt(var / n)


def _fmt_usd_signed(micro: int | float) -> str:
    sign = "+" if micro > 0 else ("-" if micro < 0 else "")
    return f"{sign}${abs(micro) / MICRO_PER_USD:.4f}"


def _fmt_usd_unsigned(micro: int) -> str:
    return f"${micro / MICRO_PER_USD:.4f}"


def _fmt_shares(micro: int) -> str:
    return f"{micro / MICRO_PER_USD:.2f} sh"


def _fmt_signed_shares(micro: int) -> str:
    sign = "+" if micro > 0 else ("-" if micro < 0 else "")
    return f"{sign}{abs(micro) / MICRO_PER_USD:.2f} sh"


def _fmt_pct(value: float | None, *, signed: bool = False, decimals: int = 2) -> str:
    if value is None:
        return "N/A"
    if signed:
        return f"{value:+.{decimals}f}%"
    return f"{value:.{decimals}f}%"


def _fmt_signed_int(val: int) -> str:
    return f"{val:+d}" if val != 0 else "0"


def _identity_label(raw: Any, fallback: str) -> str:
    """Short label from an identity string (`Config #6 (DEFAULTS.json)` -> `Config #6`)."""
    text = str(raw or "").strip()
    if not text:
        return fallback
    return text.split(" (", 1)[0].strip() or fallback


def _linear_quantile(sorted_vals: list[int], q: float) -> float:
    if not sorted_vals:
        raise ValueError("Cannot compute quantile of empty sequence")
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = (len(sorted_vals) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _extract_slug_epoch(slug: str) -> int | None:
    tail = slug.rsplit("-", 1)[-1]
    if tail.isdigit():
        val = int(tail)
        if val >= 1_000_000_000:
            return val
    return None


def _duplicate_window_slugs(slugs: list[str]) -> list[str]:
    counts = Counter(str(s) for s in slugs)
    return sorted(slug for slug, cnt in counts.items() if cnt > 1)


def _resolve_session_utc_days(
    paired_windows: list[tuple[str, int, int]],
    capture_meta: dict[str, Any],
) -> set[str]:
    """Distinct UTC days for one session, independent of session iteration order.

    Epoch-bearing slugs win. The capture metadata is a per-session fallback, so a
    session without epochs still contributes its days when other sessions have them.
    """
    days: set[str] = set()
    for slug, _base_real, _cand_real in paired_windows:
        epoch = _extract_slug_epoch(slug)
        if epoch is not None:
            days.add(datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%d"))
    if not days:
        days.update(str(day) for day in capture_meta.get("utc_days") or [])
    return days


def _aggregate_run_complete_windows(
    parsed: dict[str, Any],
    complete_slugs: list[str],
) -> dict[str, Any]:
    complete_slug_set = set(complete_slugs)
    duplicate_slugs = set(_duplicate_window_slugs(complete_slugs)) | set(
        _duplicate_window_slugs(
            [
                str(w.get("market_slug", ""))
                for w in parsed["windows"]
                if str(w.get("market_slug", "")) in complete_slug_set
            ]
        )
    )
    if duplicate_slugs:
        raise PipelineError(
            f"[{parsed.get('label')}] ambiguous duplicate window identities: "
            f"{sorted(duplicate_slugs)}"
        )
    win_by_slug = {
        str(w["market_slug"]): w
        for w in parsed["windows"]
        if str(w.get("market_slug", "")) in complete_slug_set
    }

    inv_by_slug: dict[str, list[int]] = {slug: [0, 0] for slug in complete_slugs}
    buy_notional_micro = 0
    entry_flat_fills = 0
    entry_addon_fills = 0
    hedge_fills = 0
    other_fills = 0
    partial_fills_count = 0
    full_fills_count = 0
    merge_pnl_micro = 0
    positive_merge_gain_micro = 0
    negative_merge_loss_micro = 0

    for rec in parsed["rows"]:
        ev = rec.get("event")
        payload = rec.get("payload") or {}
        slug = str(payload.get("market_slug", ""))
        if slug not in complete_slug_set:
            continue

        q_pair = inv_by_slug[slug]
        if ev == "fill":
            outcome = str(payload.get("outcome", ""))
            side = str(payload.get("side", ""))
            shares = int(payload["filled_shares_micro"])
            price = int(payload["price_micro"])
            if side == "Buy":
                buy_notional_micro += (shares * price) // MICRO_PER_USD
                q_up, q_dn = q_pair[0], q_pair[1]
                if q_up == 0 and q_dn == 0:
                    entry_flat_fills += 1
                elif (outcome == "Up" and q_dn > 0) or (outcome == "Down" and q_up > 0):
                    hedge_fills += 1
                else:
                    entry_addon_fills += 1
                if outcome == "Up":
                    q_pair[0] += shares
                elif outcome == "Down":
                    q_pair[1] += shares
            else:
                other_fills += 1
                if outcome == "Up":
                    q_pair[0] -= shares
                elif outcome == "Down":
                    q_pair[1] -= shares

            if payload.get("is_partial_fill"):
                partial_fills_count += 1
            else:
                full_fills_count += 1

        elif ev == "merge":
            pairs = int(payload["merged_pairs_micro"])
            gain = int(payload["realized_gain_micro"])
            merge_pnl_micro += gain
            if gain >= 0:
                positive_merge_gain_micro += gain
            else:
                negative_merge_loss_micro += gain
            q_pair[0] -= pairs
            q_pair[1] -= pairs

        elif ev == "flatten":
            outcome = str(payload.get("outcome", ""))
            side = str(payload.get("side", ""))
            shares = int(payload["size_micro"])
            price = int(payload["price_micro"])
            if side == "Buy":
                buy_notional_micro += (shares * price) // MICRO_PER_USD
                if outcome == "Up":
                    q_pair[0] += shares
                elif outcome == "Down":
                    q_pair[1] += shares
            elif side == "Sell":
                if outcome == "Up":
                    q_pair[0] -= shares
                elif outcome == "Down":
                    q_pair[1] -= shares

    complete_wins = [win_by_slug[slug] for slug in complete_slugs]
    fills_count = sum(int(w["fills_count"]) for w in complete_wins)

    inv_matches = all(
        inv_by_slug[slug][0] == int(win_by_slug[slug]["residual_q_up_micro"])
        and inv_by_slug[slug][1] == int(win_by_slug[slug]["residual_q_dn_micro"])
        for slug in complete_slugs
    )
    fill_sum_matches = (entry_flat_fills + entry_addon_fills + hedge_fills + other_fills) == fills_count
    fill_classification_verified = inv_matches and fill_sum_matches

    realized_net_pnl_micro = sum(int(w["realized_pnl_micro"]) for w in complete_wins)
    settlement_pnl_micro = sum(int(w["settlement_pnl_delta_micro"]) for w in complete_wins)
    fees_paid_micro = sum(int(w["fees_paid_micro"]) for w in complete_wins)
    flatten_trade_pnl_micro = (
        realized_net_pnl_micro - merge_pnl_micro - settlement_pnl_micro + fees_paid_micro
    )
    estimated_rebate_micro = sum(int(w["estimated_rebate_micro"]) for w in complete_wins)

    material_stranded_shares_micro = sum(
        int(w["residual_stranded_shares_micro"]) for w in complete_wins
    )
    residual_dust_shares_micro = sum(int(w["residual_dust_shares_micro"]) for w in complete_wins)
    material_stranded_windows = sum(
        1 for w in complete_wins if int(w["residual_stranded_shares_micro"]) > 0
    )
    dust_residual_windows = sum(
        1 for w in complete_wins if int(w["residual_dust_shares_micro"]) > 0
    )
    settlement_exposed_windows = sum(
        1
        for w in complete_wins
        if int(w["residual_q_up_micro"]) > 0 or int(w["residual_q_dn_micro"]) > 0
    )
    peak_unpaired_shares_micro = max(
        (int(w["max_abs_unpaired_micro"]) for w in complete_wins), default=0
    )
    losing_windows = sum(1 for w in complete_wins if int(w["realized_pnl_micro"]) < 0)
    worst_window_pnl_micro = min(
        (int(w["realized_pnl_micro"]) for w in complete_wins), default=0
    )
    return_on_buy_volume_pct = (
        (100.0 * realized_net_pnl_micro / buy_notional_micro) if buy_notional_micro > 0 else None
    )

    return {
        "complete_windows": len(complete_wins),
        "incomplete_windows": sum(1 for w in parsed["windows"] if not w.get("complete")),
        "realized_net_pnl_micro": realized_net_pnl_micro,
        "merge_pnl_micro": merge_pnl_micro,
        "positive_merge_gain_micro": positive_merge_gain_micro,
        "negative_merge_loss_micro": negative_merge_loss_micro,
        "settlement_pnl_micro": settlement_pnl_micro,
        "flatten_trade_pnl_micro": flatten_trade_pnl_micro,
        "fees_paid_micro": fees_paid_micro,
        "buy_notional_micro": buy_notional_micro,
        "return_on_buy_volume_pct": return_on_buy_volume_pct,
        "estimated_rebate_micro": estimated_rebate_micro,
        "incomplete_window_mtm_pnl_micro": int(parsed["summary"]["incomplete_window_mtm_pnl_micro"]),
        "fills_count": fills_count,
        "partial_fills_count": partial_fills_count,
        "full_fills_count": full_fills_count,
        "fill_classification_verified": fill_classification_verified,
        "entry_flat_fills": entry_flat_fills if fill_classification_verified else None,
        "entry_addon_fills": entry_addon_fills if fill_classification_verified else None,
        "hedge_fills": hedge_fills if fill_classification_verified else None,
        "merges_count": sum(int(w["merges_count"]) for w in complete_wins),
        "pairs_merged_micro": sum(int(w["total_pairs_merged_micro"]) for w in complete_wins),
        "flatten_attempts": sum(int(w["flatten_attempts"]) for w in complete_wins),
        "flattens_executed": sum(int(w["flattens_executed"]) for w in complete_wins),
        "flatten_shares_filled_micro": sum(
            int(w["flatten_shares_filled_micro"]) for w in complete_wins
        ),
        "entry_gate_evals": sum(int(w["entry_gate_evals"]) for w in complete_wins),
        "entry_gate_activations": sum(int(w["entry_gate_activations"]) for w in complete_wins),
        "entry_gate_suppressions": sum(int(w["entry_gate_suppressions"]) for w in complete_wins),
        "entry_gate_cancels": sum(int(w["entry_gate_cancels"]) for w in complete_wins),
        "settlement_exposed_windows": settlement_exposed_windows,
        "material_stranded_windows": material_stranded_windows,
        "dust_residual_windows": dust_residual_windows,
        "material_stranded_shares_micro": material_stranded_shares_micro,
        "residual_dust_shares_micro": residual_dust_shares_micro,
        "total_residual_unpaired_shares_micro": (
            material_stranded_shares_micro + residual_dust_shares_micro
        ),
        "peak_unpaired_shares_micro": peak_unpaired_shares_micro,
        "losing_windows": losing_windows,
        "worst_window_pnl_micro": worst_window_pnl_micro,
    }


def _combine_run_aggregates(runs: list[dict[str, Any]], max_drawdown_micro: int) -> dict[str, Any]:
    sum_keys = (
        "complete_windows",
        "incomplete_windows",
        "realized_net_pnl_micro",
        "merge_pnl_micro",
        "positive_merge_gain_micro",
        "negative_merge_loss_micro",
        "settlement_pnl_micro",
        "flatten_trade_pnl_micro",
        "fees_paid_micro",
        "buy_notional_micro",
        "estimated_rebate_micro",
        "incomplete_window_mtm_pnl_micro",
        "fills_count",
        "partial_fills_count",
        "full_fills_count",
        "merges_count",
        "pairs_merged_micro",
        "flatten_attempts",
        "flattens_executed",
        "flatten_shares_filled_micro",
        "entry_gate_evals",
        "entry_gate_activations",
        "entry_gate_suppressions",
        "entry_gate_cancels",
        "settlement_exposed_windows",
        "material_stranded_windows",
        "dust_residual_windows",
        "material_stranded_shares_micro",
        "residual_dust_shares_micro",
        "total_residual_unpaired_shares_micro",
        "losing_windows",
    )
    out: dict[str, Any] = {k: sum(int(r[k]) for r in runs) for k in sum_keys}
    verified_all = all(bool(r["fill_classification_verified"]) for r in runs)
    out["fill_classification_verified"] = verified_all
    if verified_all:
        out["entry_flat_fills"] = sum(int(r["entry_flat_fills"]) for r in runs)
        out["entry_addon_fills"] = sum(int(r["entry_addon_fills"]) for r in runs)
        out["hedge_fills"] = sum(int(r["hedge_fills"]) for r in runs)
    else:
        out["entry_flat_fills"] = None
        out["entry_addon_fills"] = None
        out["hedge_fills"] = None
    out["peak_unpaired_shares_micro"] = max(
        (int(r["peak_unpaired_shares_micro"]) for r in runs), default=0
    )
    out["worst_window_pnl_micro"] = min(
        (int(r["worst_window_pnl_micro"]) for r in runs), default=0
    )
    out["max_drawdown_micro"] = max_drawdown_micro
    out["return_on_buy_volume_pct"] = (
        (100.0 * out["realized_net_pnl_micro"] / out["buy_notional_micro"])
        if out["buy_notional_micro"] > 0
        else None
    )
    return out


def _compute_paired_delta(base: dict[str, Any], cand: dict[str, Any]) -> dict[str, Any]:
    diff_keys = (
        "realized_net_pnl_micro",
        "merge_pnl_micro",
        "positive_merge_gain_micro",
        "negative_merge_loss_micro",
        "settlement_pnl_micro",
        "flatten_trade_pnl_micro",
        "fees_paid_micro",
        "buy_notional_micro",
        "estimated_rebate_micro",
        "incomplete_window_mtm_pnl_micro",
        "fills_count",
        "partial_fills_count",
        "full_fills_count",
        "merges_count",
        "pairs_merged_micro",
        "flatten_attempts",
        "flattens_executed",
        "flatten_shares_filled_micro",
        "settlement_exposed_windows",
        "material_stranded_windows",
        "dust_residual_windows",
        "material_stranded_shares_micro",
        "residual_dust_shares_micro",
        "total_residual_unpaired_shares_micro",
        "peak_unpaired_shares_micro",
        "losing_windows",
        "worst_window_pnl_micro",
        "max_drawdown_micro",
    )
    delta: dict[str, Any] = {k: int(cand[k]) - int(base[k]) for k in diff_keys}
    if base["fill_classification_verified"] and cand["fill_classification_verified"]:
        delta["entry_flat_fills"] = int(cand["entry_flat_fills"]) - int(base["entry_flat_fills"])
        delta["entry_addon_fills"] = int(cand["entry_addon_fills"]) - int(base["entry_addon_fills"])
        delta["hedge_fills"] = int(cand["hedge_fills"]) - int(base["hedge_fills"])
    else:
        delta["entry_flat_fills"] = None
        delta["entry_addon_fills"] = None
        delta["hedge_fills"] = None

    b_ret = base["return_on_buy_volume_pct"]
    c_ret = cand["return_on_buy_volume_pct"]
    delta["return_on_buy_volume_pct"] = (
        (c_ret - b_ret) if (b_ret is not None and c_ret is not None) else None
    )
    return delta


def build_progress_report(
    dirs: ExperimentDirs,
    *,
    include_performance: bool = False,
) -> dict[str, Any]:
    identity_path = dirs.metadata / "experiment_identity.json"
    identity = json.loads(identity_path.read_text(encoding="utf-8")) if identity_path.is_file() else None
    captures = load_existing_metadata(dirs)

    sha_counts: Counter[str] = Counter(str(c.get("capture_sha256", "")) for c in captures)
    slug_to_caps: dict[str, list[str]] = {}
    cap_meta_by_id: dict[str, dict[str, Any]] = {}
    distinct_days: set[str] = set()
    seen_valid_shas: set[str] = set()
    complete_windows = 0
    raw_complete_windows = 0
    incomplete_windows = 0
    feed_interruptions = 0
    data_quality_failures = 0
    truncated_captures = 0
    truncated_windows_dropped = 0

    for cap in captures:
        cid = str(cap.get("capture_id", ""))
        if cid:
            cap_meta_by_id[cid] = cap
        cap_sha = str(cap.get("capture_sha256", ""))
        cap_accepted = cap.get("accepted_windows")
        cap_complete = int(
            cap_accepted if cap_accepted is not None else cap.get("completed_windows", 0)
        )
        raw_complete_windows += cap_complete
        for slug in cap.get("window_slugs") or []:
            slug_to_caps.setdefault(str(slug), []).append(cid)
        incomplete_windows += int(cap.get("incomplete_windows", 0))
        feed_interruptions += int(cap.get("stale_timeouts", 0)) + int(cap.get("disconnects", 0))
        is_valid_unique = bool(cap.get("integrity_ok")) and (not cap_sha or cap_sha not in seen_valid_shas)
        if not cap.get("integrity_ok"):
            data_quality_failures += 1
        truncation_info = cap.get("truncation")
        if isinstance(truncation_info, dict) and bool(cap.get("integrity_ok")):
            excluded_count = int(truncation_info.get("excluded_windows") or 0)
            if excluded_count > 0:
                truncated_captures += 1
                truncated_windows_dropped += excluded_count
        if is_valid_unique:
            if cap_sha:
                seen_valid_shas.add(cap_sha)
            complete_windows += cap_complete
            for day in cap.get("utc_days") or []:
                distinct_days.add(str(day))

    duplicate_shas = {sha: cnt for sha, cnt in sha_counts.items() if sha and cnt > 1}
    overlapping_slugs = {slug: cids for slug, cids in slug_to_caps.items() if len(cids) > 1}

    verifications: list[dict[str, Any]] = []
    gate_evals_total = 0
    gate_activations_total = 0
    gate_suppressions_total = 0
    gate_cancels_total = 0
    paired_passed = 0

    for vpath in sorted(dirs.reports.glob("*.paired_verification.json")):
        vdata = json.loads(vpath.read_text(encoding="utf-8"))
        verifications.append(vdata)
        if vdata.get("all_passed"):
            paired_passed += 1
        ct = vdata.get("candidate_telemetry") or {}
        gate_evals_total += int(ct.get("entry_gate_evals", 0))
        gate_activations_total += int(ct.get("entry_gate_activations", 0))
        gate_suppressions_total += int(ct.get("entry_gate_suppressions", 0))
        gate_cancels_total += int(ct.get("entry_gate_cancels", 0))

    performance_summary: dict[str, Any] | None = None
    if include_performance:
        verified_only = [v for v in verifications if v.get("all_passed")]
        if not verified_only:
            raise PipelineError(
                "Refusing --include-performance: zero sessions have passed paired verification."
            )

        session_records: list[dict[str, Any]] = []
        for v in verified_only:
            base_path = Path(v["runs"]["baseline_run1"]["jsonl_path"])
            cand_path = Path(v["runs"]["candidate_run1"]["jsonl_path"])
            base_parsed = parse_and_reconcile_lifecycle_jsonl(base_path, "baseline")
            cand_parsed = parse_and_reconcile_lifecycle_jsonl(cand_path, "candidate")

            paired_complete_slugs: list[str] = []
            paired_windows: list[tuple[str, int, int]] = []
            for bw, cw in zip(base_parsed["windows"], cand_parsed["windows"]):
                if bw.get("complete") and cw.get("complete"):
                    b_slug = str(bw.get("market_slug", ""))
                    c_slug = str(cw.get("market_slug", ""))
                    if b_slug != c_slug:
                        raise PipelineError(
                            f"[{v.get('capture_id')}] paired window slug mismatch: {b_slug} != {c_slug}"
                        )
                    paired_complete_slugs.append(b_slug)
                    paired_windows.append(
                        (b_slug, int(bw["realized_pnl_micro"]), int(cw["realized_pnl_micro"]))
                    )

            first_epoch = None
            if paired_complete_slugs:
                first_epoch = _extract_slug_epoch(paired_complete_slugs[0])
            session_records.append(
                {
                    "capture_id": str(v["capture_id"]),
                    "sort_key": (first_epoch if first_epoch is not None else float("inf"), str(v["capture_id"])),
                    "base_parsed": base_parsed,
                    "cand_parsed": cand_parsed,
                    "complete_slugs": paired_complete_slugs,
                    "paired_windows": paired_windows,
                    "base_agg": _aggregate_run_complete_windows(base_parsed, paired_complete_slugs),
                    "cand_agg": _aggregate_run_complete_windows(cand_parsed, paired_complete_slugs),
                }
            )

        session_records.sort(key=lambda s: s["sort_key"])

        per_capture_rows: list[dict[str, Any]] = []
        complete_window_deltas: list[tuple[str, int]] = []
        cum_base_realized = 0
        cum_cand_realized = 0
        peak_base = 0
        max_dd_base = 0
        peak_cand = 0
        max_dd_cand = 0
        eval_utc_days: set[str] = set()

        for s in session_records:
            b_agg = s["base_agg"]
            c_agg = s["cand_agg"]
            for slug, b_w_real, c_w_real in s["paired_windows"]:
                complete_window_deltas.append((slug, c_w_real - b_w_real))
                cum_base_realized += b_w_real
                cum_cand_realized += c_w_real
                peak_base = max(peak_base, cum_base_realized)
                max_dd_base = max(max_dd_base, peak_base - cum_base_realized)
                peak_cand = max(peak_cand, cum_cand_realized)
                max_dd_cand = max(max_dd_cand, peak_cand - cum_cand_realized)
            eval_utc_days |= _resolve_session_utc_days(
                s["paired_windows"], cap_meta_by_id.get(s["capture_id"]) or {}
            )

            b_real = int(b_agg["realized_net_pnl_micro"])
            c_real = int(c_agg["realized_net_pnl_micro"])
            per_capture_rows.append(
                {
                    "capture_id": s["capture_id"],
                    "complete_windows": int(c_agg["complete_windows"]),
                    "baseline_realized_micro": b_real,
                    "candidate_realized_micro": c_real,
                    "paired_realized_diff_micro": c_real - b_real,
                    "baseline_merge_gain_micro": int(b_agg["merge_pnl_micro"]),
                    "candidate_merge_gain_micro": int(c_agg["merge_pnl_micro"]),
                    "baseline_settlement_micro": int(b_agg["settlement_pnl_micro"]),
                    "candidate_settlement_micro": int(c_agg["settlement_pnl_micro"]),
                    "baseline_fills": int(b_agg["fills_count"]),
                    "candidate_fills": int(c_agg["fills_count"]),
                    "candidate_partial_fills": int(c_agg["partial_fills_count"]),
                    "baseline_stranded_windows": int(b_agg["material_stranded_windows"]),
                    "candidate_stranded_windows": int(c_agg["material_stranded_windows"]),
                    "candidate_stranded_shares_micro": int(c_agg["material_stranded_shares_micro"]),
                    "candidate_dust_shares_micro": int(c_agg["residual_dust_shares_micro"]),
                    "candidate_gate_activations": int(c_agg["entry_gate_activations"]),
                    "candidate_gate_cancels": int(c_agg["entry_gate_cancels"]),
                }
            )

        base_totals = _combine_run_aggregates([s["base_agg"] for s in session_records], max_dd_base)
        cand_totals = _combine_run_aggregates([s["cand_agg"] for s in session_records], max_dd_cand)
        delta_totals = _compute_paired_delta(base_totals, cand_totals)

        raw_deltas = [d for _, d in complete_window_deltas]
        sorted_all = sorted(raw_deltas)
        changed_deltas = sorted(d for d in raw_deltas if d != 0)
        improved_windows = sum(1 for d in raw_deltas if d > 0)
        worsened_windows = sum(1 for d in raw_deltas if d < 0)
        unchanged_windows = sum(1 for d in raw_deltas if d == 0)
        gross_gains_micro = sum(d for d in raw_deltas if d > 0)
        gross_losses_micro = sum(d for d in raw_deltas if d < 0)
        total_delta_micro = sum(raw_deltas)

        best_slug, best_delta = (
            max(complete_window_deltas, key=lambda item: item[1])
            if complete_window_deltas
            else (None, 0)
        )
        worst_slug, worst_delta = (
            min(complete_window_deltas, key=lambda item: item[1])
            if complete_window_deltas
            else (None, 0)
        )

        positive_desc = sorted((d for d in raw_deltas if d > 0), reverse=True)
        top1_gain = positive_desc[0] if positive_desc else 0
        top3_gain = sum(positive_desc[:3])
        net_delta_excl_top1_micro = total_delta_micro - top1_gain
        net_delta_excl_top3_micro = total_delta_micro - top3_gain

        changed_quantiles = (
            {
                "min": changed_deltas[0],
                "p25": _linear_quantile(changed_deltas, 0.25),
                "median": _linear_quantile(changed_deltas, 0.5),
                "p75": _linear_quantile(changed_deltas, 0.75),
                "max": changed_deltas[-1],
            }
            if changed_deltas
            else None
        )

        merge_retention_pct = (
            (100.0 * cand_totals["merge_pnl_micro"] / base_totals["merge_pnl_micro"])
            if base_totals["merge_pnl_micro"] > 0
            else None
        )

        cap_diffs_usd = [r["paired_realized_diff_micro"] / MICRO_PER_USD for r in per_capture_rows]
        per_capture_mean_diff_usd = sum(cap_diffs_usd) / len(cap_diffs_usd)
        per_capture_clustered_se_usd = _compute_clustered_se(cap_diffs_usd)

        comparison = {
            "evaluated_complete_windows": len(complete_window_deltas),
            "excluded_incomplete_windows": int(cand_totals["incomplete_windows"]),
            "verified_sessions": len(session_records),
            "distinct_utc_days": len(eval_utc_days),
            "improved_windows": improved_windows,
            "worsened_windows": worsened_windows,
            "unchanged_windows": unchanged_windows,
            "changed_windows": len(changed_deltas),
            "gross_gains_micro": gross_gains_micro,
            "gross_losses_micro": gross_losses_micro,
            "mean_delta_per_window_micro": (
                total_delta_micro / len(complete_window_deltas) if complete_window_deltas else 0.0
            ),
            "median_delta_all_micro": (
                _linear_quantile(sorted_all, 0.5) if sorted_all else 0.0
            ),
            "changed_window_quantiles_micro": changed_quantiles,
            "best_window_delta_micro": best_delta,
            "best_window_slug": best_slug,
            "worst_window_delta_micro": worst_delta,
            "worst_window_slug": worst_slug,
            "net_delta_excl_top1_micro": net_delta_excl_top1_micro,
            "net_delta_excl_top3_micro": net_delta_excl_top3_micro,
            "top1_share_of_gross_gains_pct": (
                (100.0 * top1_gain / gross_gains_micro) if gross_gains_micro > 0 else None
            ),
            "top3_share_of_gross_gains_pct": (
                (100.0 * top3_gain / gross_gains_micro) if gross_gains_micro > 0 else None
            ),
            "merge_pnl_retention_pct": merge_retention_pct,
            "sessions_improved": sum(
                1 for r in per_capture_rows if r["paired_realized_diff_micro"] > 0
            ),
            "sessions_worsened": sum(
                1 for r in per_capture_rows if r["paired_realized_diff_micro"] < 0
            ),
            "sessions_unchanged": sum(
                1 for r in per_capture_rows if r["paired_realized_diff_micro"] == 0
            ),
            "per_capture_mean_diff_usd": per_capture_mean_diff_usd,
            "per_capture_clustered_se_usd": per_capture_clustered_se_usd,
        }

        performance_summary = {
            "baseline_label": _identity_label(
                (identity or {}).get("baseline_config") or BASELINE_CONFIG_LABEL, "baseline"
            ),
            "candidate_label": _identity_label(
                (identity or {}).get("candidate_config") or CANDIDATE_CONFIG_LABEL, "candidate"
            ),
            "verified_sessions_included": len(session_records),
            "paired_realized_diff_micro": total_delta_micro,
            "incomplete_window_mtm_baseline_micro": int(
                base_totals["incomplete_window_mtm_pnl_micro"]
            ),
            "incomplete_window_mtm_candidate_micro": int(
                cand_totals["incomplete_window_mtm_pnl_micro"]
            ),
            "worst_complete_window_delta_micro": worst_delta,
            "candidate_max_drawdown_micro": max_dd_cand,
            "baseline_max_drawdown_micro": max_dd_base,
            "per_capture_mean_diff_usd": per_capture_mean_diff_usd,
            "per_capture_clustered_se_usd": per_capture_clustered_se_usd,
            "baseline": base_totals,
            "candidate": cand_totals,
            "delta": delta_totals,
            "comparison": comparison,
            "per_capture": per_capture_rows,
        }

    return {
        "schema_version": 1,
        "generated_utc": utc_now_iso(),
        "experiment_id": dirs.root.name,
        "identity": identity,
        "totals": {
            "total_recordings": len(captures),
            "distinct_captures": len({c.get("capture_sha256") for c in captures if c.get("capture_sha256")}),
            "complete_5m_windows": complete_windows,
            "raw_complete_5m_windows_all_recordings": raw_complete_windows,
            "incomplete_5m_windows": incomplete_windows,
            "truncated_captures": truncated_captures,
            "truncated_windows_dropped": truncated_windows_dropped,
            "distinct_utc_days": len(distinct_days),
            "utc_days_list": sorted(distinct_days),
            "duplicate_captures": len(duplicate_shas),
            "overlapping_window_slugs": len(overlapping_slugs),
            "feed_health_interruptions": feed_interruptions,
            "data_quality_failures": data_quality_failures,
            "paired_verifications_total": len(verifications),
            "paired_verifications_passed": paired_passed,
            "candidate_gate_evals": gate_evals_total,
            "candidate_gate_activations": gate_activations_total,
            "candidate_gate_suppressions": gate_suppressions_total,
            "candidate_gate_cancels": gate_cancels_total,
        },
        "targets": {
            "mechanism_confirmation_min_windows": 400,
            "mechanism_confirmation_max_windows": 500,
            "mechanism_confirmation_min_utc_days": 3,
            "full_power_windows_estimate": "1500-3000 (not proven at 400-500)",
        },
        "duplicate_shas": duplicate_shas,
        "overlapping_slugs": overlapping_slugs,
        "performance": performance_summary,
    }


def _fmt_count_pct(count: int, denom: int) -> str:
    if denom <= 0:
        return f"{count} (0.0%)"
    return f"{count} ({100.0 * count / denom:.1f}%)"


def render_performance_markdown(report: dict[str, Any]) -> str:
    perf = report.get("performance")
    if not perf:
        return ""

    b = perf["baseline"]
    c = perf["candidate"]
    d = perf["delta"]
    cmp = perf["comparison"]
    n_win = int(cmp["evaluated_complete_windows"])

    baseline_label = str(
        perf.get("baseline_label") or _identity_label(BASELINE_CONFIG_LABEL, "baseline")
    )
    candidate_label = str(
        perf.get("candidate_label") or _identity_label(CANDIDATE_CONFIG_LABEL, "candidate")
    )
    table_header = (
        f"| Metric | Baseline ({baseline_label}) | Candidate ({candidate_label}) | "
        f"Delta (Cand − Base) | Notes |"
    )

    lines: list[str] = [
        "---",
        "",
        f"## Strategy Evaluation — `{candidate_label}` vs Baseline {baseline_label}",
        "",
        (
            f"Evaluated on **{n_win}** paired complete 5m windows across "
            f"**{cmp['verified_sessions']}** verified session(s) and "
            f"**{cmp['distinct_utc_days']}** UTC day(s) "
            f"(excluded incomplete windows: **{cmp['excluded_incomplete_windows']}**)."
        ),
        "",
        "### 1. Performance (Complete Windows — Realized at 0% Rebate Floor)",
        "",
        table_header,
        "|---|---:|---:|---:|---|",
        (
            f"| Realized Net PnL ($) | {_fmt_usd_signed(b['realized_net_pnl_micro'])} | "
            f"{_fmt_usd_signed(c['realized_net_pnl_micro'])} | "
            f"{_fmt_usd_signed(d['realized_net_pnl_micro'])} | "
            f"Merge + Settle + Flatten − Fees |"
        ),
        (
            f"| Pair-Merge PnL ($) | {_fmt_usd_signed(b['merge_pnl_micro'])} | "
            f"{_fmt_usd_signed(c['merge_pnl_micro'])} | "
            f"{_fmt_usd_signed(d['merge_pnl_micro'])} | "
            f"Merge retention: {_fmt_pct(cmp['merge_pnl_retention_pct'], decimals=1)} |"
        ),
        (
            f"| Gross Merge Gain ($) | {_fmt_usd_signed(b['positive_merge_gain_micro'])} | "
            f"{_fmt_usd_signed(c['positive_merge_gain_micro'])} | "
            f"{_fmt_usd_signed(d['positive_merge_gain_micro'])} | "
            f"Profitable atomic pair merges |"
        ),
        (
            f"| Cross-Tick Merge Loss ($) | {_fmt_usd_signed(b['negative_merge_loss_micro'])} | "
            f"{_fmt_usd_signed(c['negative_merge_loss_micro'])} | "
            f"{_fmt_usd_signed(d['negative_merge_loss_micro'])} | "
            f"Negative pair-cost merges |"
        ),
        (
            f"| Settlement PnL ($) | {_fmt_usd_signed(b['settlement_pnl_micro'])} | "
            f"{_fmt_usd_signed(c['settlement_pnl_micro'])} | "
            f"{_fmt_usd_signed(d['settlement_pnl_micro'])} | "
            f"Residual binary resolution at expiry |"
        ),
        (
            f"| Flatten Trade PnL, ex-fees ($) | {_fmt_usd_signed(b['flatten_trade_pnl_micro'])} | "
            f"{_fmt_usd_signed(c['flatten_trade_pnl_micro'])} | "
            f"{_fmt_usd_signed(d['flatten_trade_pnl_micro'])} | "
            f"Realized sell-flatten price vs cost |"
        ),
        (
            f"| Taker Fees Paid ($) | {_fmt_usd_unsigned(b['fees_paid_micro'])} | "
            f"{_fmt_usd_unsigned(c['fees_paid_micro'])} | "
            f"{_fmt_usd_signed(d['fees_paid_micro'])} | "
            f"Deducted from Realized Net PnL |"
        ),
        (
            f"| Buy Volume Deployed ($) | {_fmt_usd_unsigned(b['buy_notional_micro'])} | "
            f"{_fmt_usd_unsigned(c['buy_notional_micro'])} | "
            f"{_fmt_usd_signed(d['buy_notional_micro'])} | "
            f"Gross filled buy notional |"
        ),
        (
            f"| Realized Return on Buy Volume (%) | {_fmt_pct(b['return_on_buy_volume_pct'], signed=True)} | "
            f"{_fmt_pct(c['return_on_buy_volume_pct'], signed=True)} | "
            f"{_fmt_pct(d['return_on_buy_volume_pct'], signed=True)} | "
            f"Realized Net PnL / Buy Volume |"
        ),
        (
            f"| Est. Maker Rebate — 3% Tier-1 ($) | {_fmt_usd_unsigned(b['estimated_rebate_micro'])} | "
            f"{_fmt_usd_unsigned(c['estimated_rebate_micro'])} | "
            f"{_fmt_usd_signed(d['estimated_rebate_micro'])} | "
            f"Informational only; excluded from Realized Net PnL |"
        ),
        (
            f"| Incomplete-Window MTM PnL ($) | {_fmt_usd_signed(b['incomplete_window_mtm_pnl_micro'])} | "
            f"{_fmt_usd_signed(c['incomplete_window_mtm_pnl_micro'])} | "
            f"{_fmt_usd_signed(d['incomplete_window_mtm_pnl_micro'])} | "
            f"Non-realized MTM; {cmp['excluded_incomplete_windows']} incomplete window(s) excluded above |"
        ),
        "",
        "### 2. Trading Activity (Complete Windows)",
        "",
        table_header,
        "|---|---:|---:|---:|---|",
        (
            f"| Total Fills | {b['fills_count']} | {c['fills_count']} | "
            f"{_fmt_signed_int(d['fills_count'])} | Maker + taker fills |"
        ),
        (
            f"| Partial Fills | {_fmt_count_pct(b['partial_fills_count'], b['fills_count'])} | "
            f"{_fmt_count_pct(c['partial_fills_count'], c['fills_count'])} | "
            f"{_fmt_signed_int(d['partial_fills_count'])} | Share of total fills |"
        ),
    ]

    if b["fill_classification_verified"] and c["fill_classification_verified"]:
        lines.extend(
            [
                (
                    f"| Flat Entry Fills (Leg-1) | {b['entry_flat_fills']} | {c['entry_flat_fills']} | "
                    f"{_fmt_signed_int(d['entry_flat_fills'])} | Buy fill when inventory = 0/0 |"
                ),
                (
                    f"| Add-On Entry Fills (Stacking) | {b['entry_addon_fills']} | {c['entry_addon_fills']} | "
                    f"{_fmt_signed_int(d['entry_addon_fills'])} | Buy fill adding to heavy/same leg |"
                ),
                (
                    f"| Hedge Fills (Leg-2 / Reducing) | {b['hedge_fills']} | {c['hedge_fills']} | "
                    f"{_fmt_signed_int(d['hedge_fills'])} | Buy fill against opposing inventory |"
                ),
            ]
        )
    else:
        lines.extend(
            [
                "| Flat Entry Fills (Leg-1) | Unavailable | Unavailable | Unavailable | Inventory replay check failed |",
                "| Add-On Entry Fills (Stacking) | Unavailable | Unavailable | Unavailable | Inventory replay check failed |",
                "| Hedge Fills (Leg-2 / Reducing) | Unavailable | Unavailable | Unavailable | Inventory replay check failed |",
            ]
        )

    gate_evals = int(c["entry_gate_evals"])
    gate_acts = int(c["entry_gate_activations"])
    gate_sups = int(c["entry_gate_suppressions"])
    gate_cancels = int(c["entry_gate_cancels"])

    # Baseline gate columns come from the baseline run's own counters; only a baseline that
    # recorded no gate activity at all is reported as disabled.
    base_gate_evals = int(b["entry_gate_evals"])
    base_gate_acts = int(b["entry_gate_activations"])
    base_gate_sups = int(b["entry_gate_suppressions"])
    base_gate_cancels = int(b["entry_gate_cancels"])
    baseline_gate_enabled = any(
        (base_gate_evals, base_gate_acts, base_gate_sups, base_gate_cancels)
    )
    disabled_cell = "N/A (disabled)"
    gate_note = "" if baseline_gate_enabled else " (baseline gate disabled)"

    lines.extend(
        [
            (
                f"| Pair Merges | {b['merges_count']} | {c['merges_count']} | "
                f"{_fmt_signed_int(d['merges_count'])} | Atomic UP+DOWN merge events |"
            ),
            (
                f"| Pairs Merged | {_fmt_shares(b['pairs_merged_micro'])} | "
                f"{_fmt_shares(c['pairs_merged_micro'])} | "
                f"{_fmt_signed_shares(d['pairs_merged_micro'])} | Matched shares redeemed |"
            ),
            (
                f"| Flattens Executed / Attempts | {b['flattens_executed']} / {b['flatten_attempts']} | "
                f"{c['flattens_executed']} / {c['flatten_attempts']} | "
                f"{_fmt_signed_int(d['flattens_executed'])} / {_fmt_signed_int(d['flatten_attempts'])} | "
                f"Mandatory-flatten FAK orders |"
            ),
            (
                f"| Entry Gate Evals | "
                f"{base_gate_evals if baseline_gate_enabled else disabled_cell} | {gate_evals} | "
                f"{_fmt_signed_int(gate_evals - base_gate_evals) if baseline_gate_enabled else 'N/A'} | "
                f"Flat-book evaluations{gate_note} |"
            ),
            (
                f"| Entry Gate Activations | "
                f"{_fmt_count_pct(base_gate_acts, base_gate_evals) if baseline_gate_enabled else disabled_cell} | "
                f"{_fmt_count_pct(gate_acts, gate_evals)} | "
                f"{_fmt_signed_int(gate_acts - base_gate_acts) if baseline_gate_enabled else 'N/A'} | "
                f"Spread >= $0.03 & adverse flow > 0 |"
            ),
            (
                f"| Blocked Entries — Gate Suppressions | "
                f"{base_gate_sups if baseline_gate_enabled else disabled_cell} | {gate_sups} | "
                f"{_fmt_signed_int(gate_sups - base_gate_sups) if baseline_gate_enabled else 'N/A'} | "
                f"Flat quotes withheld before placement |"
            ),
            (
                f"| Resting Quote Cancellations — Gate | "
                f"{base_gate_cancels if baseline_gate_enabled else disabled_cell} | {gate_cancels} | "
                f"{_fmt_signed_int(gate_cancels - base_gate_cancels) if baseline_gate_enabled else 'N/A'} | "
                f"Active flat Leg-1 quotes pulled |"
            ),
            "",
            "### 3. Risk & Inventory (Complete Windows)",
            "",
            table_header,
            "|---|---:|---:|---:|---|",
            (
                f"| Settlement-Exposed Windows | {_fmt_count_pct(b['settlement_exposed_windows'], n_win)} | "
                f"{_fmt_count_pct(c['settlement_exposed_windows'], n_win)} | "
                f"{_fmt_signed_int(d['settlement_exposed_windows'])} | Ended with >0 sh unpaired |"
            ),
            (
                f"| Material Stranded Windows (>= 5 sh) | {_fmt_count_pct(b['material_stranded_windows'], n_win)} | "
                f"{_fmt_count_pct(c['material_stranded_windows'], n_win)} | "
                f"{_fmt_signed_int(d['material_stranded_windows'])} | Ended with >= 5.00 sh unpaired |"
            ),
            (
                f"| Material Stranded Shares (>= 5 sh) | {_fmt_shares(b['material_stranded_shares_micro'])} | "
                f"{_fmt_shares(c['material_stranded_shares_micro'])} | "
                f"{_fmt_signed_shares(d['material_stranded_shares_micro'])} | Sum across stranded windows |"
            ),
            (
                f"| Residual Dust Shares (< 5 sh) | {_fmt_shares(b['residual_dust_shares_micro'])} | "
                f"{_fmt_shares(c['residual_dust_shares_micro'])} | "
                f"{_fmt_signed_shares(d['residual_dust_shares_micro'])} | Sub-minimum unmerged remainder |"
            ),
            (
                f"| Total Residual Unpaired Shares | {_fmt_shares(b['total_residual_unpaired_shares_micro'])} | "
                f"{_fmt_shares(c['total_residual_unpaired_shares_micro'])} | "
                f"{_fmt_signed_shares(d['total_residual_unpaired_shares_micro'])} | Stranded + dust held into expiry |"
            ),
            (
                f"| Peak Intra-Window Unpaired Shares | {_fmt_shares(b['peak_unpaired_shares_micro'])} | "
                f"{_fmt_shares(c['peak_unpaired_shares_micro'])} | "
                f"{_fmt_signed_shares(d['peak_unpaired_shares_micro'])} | Max abs(q_UP − q_DN) across windows |"
            ),
            (
                f"| Losing Windows (Realized < $0) | {_fmt_count_pct(b['losing_windows'], n_win)} | "
                f"{_fmt_count_pct(c['losing_windows'], n_win)} | "
                f"{_fmt_signed_int(d['losing_windows'])} | Share of complete windows |"
            ),
            (
                f"| Worst Single-Window Realized PnL ($) | {_fmt_usd_signed(b['worst_window_pnl_micro'])} | "
                f"{_fmt_usd_signed(c['worst_window_pnl_micro'])} | "
                f"{_fmt_usd_signed(d['worst_window_pnl_micro'])} | Single-window tail loss |"
            ),
            (
                f"| Max Drawdown — Cumulative Complete ($) | {_fmt_usd_unsigned(b['max_drawdown_micro'])} | "
                f"{_fmt_usd_unsigned(c['max_drawdown_micro'])} | "
                f"{_fmt_usd_signed(d['max_drawdown_micro'])} | Peak-to-trough on chronological realized PnL |"
            ),
            "",
            "### 4. Comparison Quality & Outlier Concentration (Complete Paired Windows)",
            "",
            "| Metric | Value | Notes |",
            "|---|---:|---|",
            (
                f"| Evaluated Complete Windows | {n_win} | "
                f"{cmp['verified_sessions']} session(s), {cmp['distinct_utc_days']} UTC day(s); "
                f"{cmp['excluded_incomplete_windows']} incomplete excluded |"
            ),
            (
                f"| Improved Windows (Cand > Base) | {_fmt_count_pct(cmp['improved_windows'], n_win)} | "
                f"Gross gain: {_fmt_usd_signed(cmp['gross_gains_micro'])} |"
            ),
            (
                f"| Worsened Windows (Cand < Base) | {_fmt_count_pct(cmp['worsened_windows'], n_win)} | "
                f"Gross loss: {_fmt_usd_signed(cmp['gross_losses_micro'])} |"
            ),
            (
                f"| Unchanged Windows (Cand == Base) | {_fmt_count_pct(cmp['unchanged_windows'], n_win)} | "
                f"Zero realized PnL difference |"
            ),
            (
                f"| Mean Paired Delta / Window ($) | {_fmt_usd_signed(cmp['mean_delta_per_window_micro'])} | "
                f"Across all {n_win} complete windows |"
            ),
            (
                f"| Median Paired Delta — All Windows ($) | {_fmt_usd_signed(cmp['median_delta_all_micro'])} | "
                f"50th percentile across all complete windows |"
            ),
        ]
    )

    q = cmp["changed_window_quantiles_micro"]
    if q is not None:
        lines.append(
            f"| Median Paired Delta — Changed Windows ($) | {_fmt_usd_signed(q['median'])} | "
            f"n={cmp['changed_windows']}; IQR {_fmt_usd_signed(q['p25'])} .. {_fmt_usd_signed(q['p75'])}; "
            f"range {_fmt_usd_signed(q['min'])} .. {_fmt_usd_signed(q['max'])} |"
        )
    else:
        lines.append(
            "| Median Paired Delta — Changed Windows ($) | N/A | 0 windows changed between Baseline and Candidate |"
        )

    best_note = cmp["best_window_slug"] or "N/A"
    worst_note = cmp["worst_window_slug"] or "N/A"
    se_usd = cmp["per_capture_clustered_se_usd"]
    mean_cap_str = _fmt_usd_signed(cmp["per_capture_mean_diff_usd"] * MICRO_PER_USD)
    clustered_str = (
        f"{mean_cap_str} ± {_fmt_usd_unsigned(int(round(se_usd * MICRO_PER_USD)))}"
        if se_usd is not None
        else f"{mean_cap_str} (SE N/A; need >= 2 sessions)"
    )

    lines.extend(
        [
            (
                f"| Best Single-Window Delta ($) | {_fmt_usd_signed(cmp['best_window_delta_micro'])} | "
                f"{best_note} ({_fmt_pct(cmp['top1_share_of_gross_gains_pct'], decimals=1)} of gross gains) |"
            ),
            (
                f"| Worst Single-Window Delta ($) | {_fmt_usd_signed(cmp['worst_window_delta_micro'])} | "
                f"{worst_note} |"
            ),
            (
                f"| Net Delta Excl. Top-1 Window ($) | {_fmt_usd_signed(cmp['net_delta_excl_top1_micro'])} | "
                f"Top-1 share of gross gains: {_fmt_pct(cmp['top1_share_of_gross_gains_pct'], decimals=1)} |"
            ),
            (
                f"| Net Delta Excl. Top-3 Windows ($) | {_fmt_usd_signed(cmp['net_delta_excl_top3_micro'])} | "
                f"Top-3 share of gross gains: {_fmt_pct(cmp['top3_share_of_gross_gains_pct'], decimals=1)} |"
            ),
            (
                f"| Session-Level Outcomes | "
                f"{cmp['sessions_improved']} imp / {cmp['sessions_worsened']} wor / {cmp['sessions_unchanged']} unch | "
                f"Verified sessions ({cmp['verified_sessions']} total) |"
            ),
            (
                f"| Per-Capture Mean Delta ± Clustered SE ($) | {clustered_str} | "
                f"Session-clustered across {cmp['verified_sessions']} session(s) |"
            ),
            "",
            "### 5. Per-Session Breakdown (Verified Captures)",
            "",
            "| Capture ID | Win (C) | Base Realized ($) | Cand Realized ($) | Delta ($) | Fills (B / C) | Stranded >=5sh Win (B / C) | Gate Acts / Cancels |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )

    for row in perf["per_capture"]:
        lines.append(
            f"| `{row['capture_id']}` | {row['complete_windows']} | "
            f"{_fmt_usd_signed(row['baseline_realized_micro'])} | "
            f"{_fmt_usd_signed(row['candidate_realized_micro'])} | "
            f"{_fmt_usd_signed(row['paired_realized_diff_micro'])} | "
            f"{row['baseline_fills']} / {row['candidate_fills']} | "
            f"{row['baseline_stranded_windows']} / {row['candidate_stranded_windows']} | "
            f"{row['candidate_gate_activations']} / {row['candidate_gate_cancels']} |"
        )

    lines.append("")
    return "\n".join(lines)


def render_progress_markdown(report: dict[str, Any]) -> str:
    t = report["totals"]
    lines = [
        f"# Forward-Testing Collection Progress — `{report['experiment_id']}`",
        "",
        f"Generated UTC: `{report['generated_utc']}`",
        "",
        "| Metric | Value | Target / Notes |",
        "|---|---|---|",
        f"| Total recordings | {t['total_recordings']} | Distinct captures: {t['distinct_captures']} |",
        f"| Complete 5m windows | {t['complete_5m_windows']} | Valid unique captures (raw all: {t['raw_complete_5m_windows_all_recordings']}); bar: 400–500 (80% power: 1,500–3,000) |",
        f"| Incomplete windows | {t['incomplete_5m_windows']} | Excluded from realized PnL |",
        f"| Truncated captures | {t['truncated_captures']} | Retained windows from partial sessions, {t['truncated_windows_dropped']} dropped |",
        f"| Distinct UTC days | {t['distinct_utc_days']} | Target: 3 UTC days (Amendment 5) |",
        f"| Duplicate captures | {t['duplicate_captures']} | Must be 0 |",
        f"| Overlapping window slugs | {t['overlapping_window_slugs']} | Must be 0 |",
        f"| Feed-health interruptions | {t['feed_health_interruptions']} | Stale + disconnect events |",
        f"| Data-quality failures | {t['data_quality_failures']} | Must be 0 for inclusion |",
        f"| Paired verifications passed | {t['paired_verifications_passed']}/{t['paired_verifications_total']} | Manifest + accounting + repeat |",
        f"| Candidate gate activations | {t['candidate_gate_activations']} | Evals: {t['candidate_gate_evals']}, Cancels: {t['candidate_gate_cancels']} |",
        "",
    ]
    perf_md = render_performance_markdown(report)
    if perf_md:
        lines.append(perf_md)
    return "\n".join(lines)


def _atomic_write_text(path: Path, text: str) -> None:
    tmp_path = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)


def write_or_refresh_progress_reports(
    dirs: ExperimentDirs,
    *,
    include_performance: bool = False,
) -> dict[str, Any]:
    report = build_progress_report(dirs, include_performance=include_performance)
    _atomic_write_text(
        dirs.reports / "collection_progress.json",
        json.dumps(report, indent=2) + "\n",
    )
    _atomic_write_text(
        dirs.reports / "collection_progress.md",
        render_progress_markdown(report),
    )
    return report


def _wait_for_interrupted_child(proc: subprocess.Popen[Any], grace_secs: float = 15.0) -> int:
    if sys.platform != "win32":
        try:
            proc.send_signal(signal.SIGINT)
        except OSError:
            pass
    deadline = time.monotonic() + grace_secs
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            return proc.wait(timeout=remaining)
        except KeyboardInterrupt:
            continue
        except subprocess.TimeoutExpired:
            break
    proc.terminate()
    try:
        return proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        return proc.wait(timeout=5)


def cmd_record(args: argparse.Namespace) -> int:
    if args.windows < 1:
        raise PipelineError("--windows must be >= 1")
    if args.sessions < 1:
        raise PipelineError("--sessions must be >= 1")

    dirs = prepare_experiment_dirs(args.out_root, args.experiment_id)
    assert_no_dotenv(REPO_ROOT)
    identity = ensure_or_verify_experiment_identity(dirs, args.experiment_id, args.binary, cwd=REPO_ROOT)
    tooling_git_sha, _ = resolve_git_state(REPO_ROOT)
    safe_env = build_safe_env()
    lock_path = acquire_record_lock(dirs, args.experiment_id)

    try:
        for session_idx in range(1, args.sessions + 1):
            stamp = utc_now_stamp()
            base_stem = f"{stamp}_{args.windows}w"
            inprogress_path = reserve_unique_path(dirs.raw, base_stem, ".inprogress.jsonl")

            cmd = [
                str(args.binary),
                "feeds",
                "--discover",
                "--windows",
                str(args.windows),
                "--jsonl",
                str(inprogress_path),
            ]
            print(
                f"[record] Session {session_idx}/{args.sessions}: writing to {inprogress_path}",
                flush=True,
            )
            t0 = time.monotonic()
            proc = subprocess.Popen(cmd, cwd=REPO_ROOT, env=safe_env)
            interrupted = False
            try:
                rc = proc.wait()
            except KeyboardInterrupt:
                interrupted = True
                print(
                    "\n[record] Interrupt received; waiting for poly-as clean flush...",
                    flush=True,
                )
                rc = _wait_for_interrupted_child(proc, grace_secs=15.0)

            elapsed_s = time.monotonic() - t0
            if not inprogress_path.exists() or inprogress_path.stat().st_size == 0:
                if inprogress_path.exists():
                    inprogress_path.unlink()
                reason = "interrupted before first event" if interrupted else f"exited with rc={rc}"
                raise PipelineError(
                    f"Capture produced no events ({reason}): {inprogress_path}"
                )

            existing_meta = load_existing_metadata(dirs)
            probe = verify_capture_file(
                inprogress_path,
                binary=args.binary,
                feeds_replay_out=None,
                existing_metadata=existing_meta,
                cwd=REPO_ROOT,
            )
            obs_w = max(1, int(probe["observed_windows"]))
            original_obs_w = obs_w
            dur_label = format_duration_compact(elapsed_s)
            clean_final = rc == 0 and not interrupted and probe["integrity_ok"]
            truncation: dict[str, Any] | None = None
            if clean_final and int(probe.get("accepted_windows") or 0) < obs_w:
                trunc_temp = inprogress_path.with_name(f"{inprogress_path.stem}.trunc.jsonl")
                truncation = truncate_capture_to_retained_windows(
                    inprogress_path,
                    trunc_temp,
                    list(probe.get("retained_window_records") or []),
                    dict(probe.get("summary_payload") or {}),
                    dict(probe.get("excluded_window_reasons") or {}),
                )
                trunc_probe = verify_capture_file(
                    trunc_temp,
                    binary=args.binary,
                    feeds_replay_out=None,
                    existing_metadata=existing_meta,
                    cwd=REPO_ROOT,
                )
                retained_ok = bool(trunc_probe["integrity_ok"]) and int(
                    trunc_probe["accepted_windows"]
                ) >= 1
                print(
                    f"[record] Partial capture: retained {truncation['accepted_windows']} "
                    f"complete windows, excluded {truncation['excluded_windows']} "
                    f"({truncation['excluded_window_slugs']}) | retained_ok={retained_ok}",
                    flush=True,
                )
                if retained_ok:
                    inprogress_path.unlink()
                    inprogress_path = trunc_temp
                    probe = trunc_probe
                    obs_w = max(1, int(probe["accepted_windows"]))
                else:
                    trunc_temp.unlink()
                    clean_final = False
                    truncation["retained_issues"] = trunc_probe["issues"]
            final_stem = f"{stamp}_{dur_label}_{obs_w}w"
            ext = ".jsonl" if clean_final else ".incomplete.jsonl"
            final_path = promote_capture_file(inprogress_path, dirs.raw, final_stem, ext)

            replay_out = reserve_unique_path(dirs.metadata, final_path.stem, ".feeds_replay.jsonl")
            metadata = verify_capture_file(
                final_path,
                binary=args.binary,
                feeds_replay_out=replay_out,
                existing_metadata=existing_meta,
                cwd=REPO_ROOT,
            )
            if truncation is not None:
                metadata["truncation"] = {
                    **truncation,
                    "observed_windows_before_truncation": original_obs_w,
                }
            if not clean_final:
                # A capture that did not finalize cleanly stays out of valid-only totals,
                # even though truncation notes no longer fail verification on their own.
                metadata["integrity_ok"] = False
                metadata.setdefault("issues", []).append(
                    f"not_finalized_cleanly(rc={rc},interrupted={interrupted})"
                )
            metadata["session_index"] = session_idx
            metadata["record_exit_code"] = rc
            metadata["interrupted"] = interrupted
            metadata["experiment_git_commit_sha"] = identity.get("git_commit_sha")
            metadata["tooling_git_commit_sha"] = tooling_git_sha
            metadata["binary_sha256"] = identity.get("binary_sha256")
            metadata_path = dirs.metadata / f"{final_path.stem}.metadata.json"
            write_immutable_json(metadata_path, metadata)
            write_or_refresh_progress_reports(dirs, include_performance=False)

            print(
                f"[record] Finalized {final_path.name} | observed={metadata['observed_windows']} "
                f"complete={metadata['completed_windows']} incomplete={metadata['incomplete_windows']} "
                f"integrity_ok={metadata['integrity_ok']}",
                flush=True,
            )
            if not clean_final:
                raise PipelineError(
                    f"Capture did not finalize cleanly (rc={rc}, interrupted={interrupted}, issues={metadata['issues']})"
                )

            if session_idx < args.sessions and args.gap_secs > 0:
                print(f"[record] Sleeping {args.gap_secs}s before next session...", flush=True)
                time.sleep(args.gap_secs)
    finally:
        release_record_lock(lock_path)

    return 0


def cmd_verify_capture(args: argparse.Namespace) -> int:
    dirs = prepare_experiment_dirs(args.out_root, args.experiment_id)
    capture_path = assert_not_holdout_or_dev_path(args.input, allow_inprogress=True)
    identity = ensure_or_verify_experiment_identity(dirs, args.experiment_id, args.binary, cwd=REPO_ROOT)
    tooling_git_sha, _ = resolve_git_state(REPO_ROOT)

    existing_meta = [
        m for m in load_existing_metadata(dirs) if m.get("capture_id") != capture_path.stem
    ]
    replay_out = reserve_unique_path(dirs.metadata, capture_path.stem, ".feeds_replay.jsonl")
    metadata = verify_capture_file(
        capture_path,
        binary=args.binary,
        feeds_replay_out=replay_out,
        existing_metadata=existing_meta,
        cwd=REPO_ROOT,
    )
    metadata["experiment_git_commit_sha"] = identity.get("git_commit_sha")
    metadata["tooling_git_commit_sha"] = tooling_git_sha
    metadata["binary_sha256"] = identity.get("binary_sha256")
    accepted = int(metadata.get("accepted_windows") or 0)
    completed = int(metadata.get("completed_windows") or 0)
    if accepted < completed:
        # verify-capture never rewrites the input, so excluded windows are still in the
        # file. Refuse to bless it: retention belongs to `record`, not this command.
        metadata["integrity_ok"] = False
        metadata.setdefault("issues", []).append(
            f"excluded_windows_require_retention(accepted={accepted}<completed={completed})"
        )
    meta_path = dirs.metadata / f"{capture_path.stem}.metadata.json"
    if not meta_path.exists():
        write_immutable_json(meta_path, metadata)
    write_or_refresh_progress_reports(dirs, include_performance=False)
    print(json.dumps(metadata, indent=2))
    return 0 if metadata["integrity_ok"] else 1


def _print_replay_stage_done(capture_id: str, stage: str, run: dict[str, Any]) -> None:
    summary = run["parsed"]["summary"]
    gate_part = (
        f" gate_acts={summary['entry_gate_activations']}"
        if stage == "candidate_run1"
        else ""
    )
    print(
        f"[paired-replay] {capture_id} | stage={stage} | done in {run['elapsed_secs']:.1f}s | "
        f"ticks={summary['ticks_evaluated']} fills={summary['fills_count']} "
        f"merges={summary['merges_count']} realized={_fmt_usd_signed(int(summary['realized_pnl_micro']))}"
        f"{gate_part} recon_diff={summary['reconciliation_diff_micro']}",
        flush=True,
    )


def cmd_paired_replay(args: argparse.Namespace) -> int:
    dirs = prepare_experiment_dirs(args.out_root, args.experiment_id)
    capture_path = assert_not_holdout_or_dev_path(args.capture, allow_inprogress=False)
    if not capture_path.is_file():
        raise PipelineError(f"Capture file not found: {capture_path}")
    ensure_or_verify_experiment_identity(dirs, args.experiment_id, args.binary, cwd=REPO_ROOT)

    cap_dir = dirs.manifests / capture_path.stem
    cap_dir.mkdir(parents=True, exist_ok=True)
    capture_id = capture_path.stem
    stream_output = bool(getattr(args, "stream_output", False))

    print(
        f"[paired-replay] {capture_id} | stage=baseline_run1 | starting (stream_output={stream_output})...",
        flush=True,
    )
    baseline1 = run_replay_variant(
        binary=args.binary,
        capture_path=capture_path,
        out_jsonl=cap_dir / "baseline_run1.jsonl",
        variant="baseline",
        stream_output=stream_output,
        cwd=REPO_ROOT,
    )
    _print_replay_stage_done(capture_id, "baseline_run1", baseline1)

    print(
        f"[paired-replay] {capture_id} | stage=candidate_run1 | starting (stream_output={stream_output})...",
        flush=True,
    )
    candidate = run_replay_variant(
        binary=args.binary,
        capture_path=capture_path,
        out_jsonl=cap_dir / "candidate_run1.jsonl",
        variant="candidate",
        stream_output=stream_output,
        cwd=REPO_ROOT,
    )
    _print_replay_stage_done(capture_id, "candidate_run1", candidate)

    if args.repeat_baseline:
        print(
            f"[paired-replay] {capture_id} | stage=baseline_run2 | starting (stream_output={stream_output})...",
            flush=True,
        )
        baseline2 = run_replay_variant(
            binary=args.binary,
            capture_path=capture_path,
            out_jsonl=cap_dir / "baseline_run2.jsonl",
            variant="baseline",
            stream_output=stream_output,
            cwd=REPO_ROOT,
        )
        _print_replay_stage_done(capture_id, "baseline_run2", baseline2)
    else:
        baseline2 = None

    print(f"[paired-replay] {capture_id} | stage=verify_bundle | starting...", flush=True)
    verification = verify_paired_replay_bundle(
        capture_path=capture_path,
        baseline1=baseline1,
        candidate=candidate,
        baseline2=baseline2,
    )
    print(
        f"[paired-replay] {capture_id} | stage=verify_bundle | done | "
        f"all_passed={verification['all_passed']} errors={len(verification['errors'])}",
        flush=True,
    )
    report_path = dirs.reports / f"{capture_path.stem}.paired_verification.json"
    write_immutable_json(report_path, verification)
    write_or_refresh_progress_reports(dirs, include_performance=False)

    print(
        f"[paired-replay] {capture_path.stem} | all_passed={verification['all_passed']} | "
        f"report={report_path}",
        flush=True,
    )
    if not verification["all_passed"]:
        print("ERRORS:", json.dumps(verification["errors"], indent=2), file=sys.stderr)
        return 1
    return 0


def cmd_progress_report(args: argparse.Namespace) -> int:
    dirs = prepare_experiment_dirs(args.out_root, args.experiment_id)
    report = write_or_refresh_progress_reports(
        dirs, include_performance=args.include_performance
    )
    if getattr(args, "format", "json") == "json":
        print(json.dumps(report, indent=2))
    else:
        print(render_progress_markdown(report))
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_rec = sub.add_parser("record", help="Record controlled live captures via `feeds --discover`.")
    p_rec.add_argument("--experiment-id", required=True, help="Immutable experiment identifier.")
    p_rec.add_argument("--windows", type=int, default=15, help="Complete 5m windows per session.")
    p_rec.add_argument("--sessions", type=int, default=1, help="Number of capture sessions.")
    p_rec.add_argument("--gap-secs", type=int, default=0, help="Pause between sessions.")
    p_rec.add_argument("--binary", type=Path, default=DEFAULT_DEBUG_BINARY)
    p_rec.add_argument("--out-root", type=Path, default=DEFAULT_OUT_ROOT)

    p_ver = sub.add_parser("verify-capture", help="Verify a recorded capture file.")
    p_ver.add_argument("--experiment-id", required=True)
    p_ver.add_argument("--input", type=Path, required=True)
    p_ver.add_argument("--binary", type=Path, default=DEFAULT_DEBUG_BINARY)
    p_ver.add_argument("--out-root", type=Path, default=DEFAULT_OUT_ROOT)

    p_rep = sub.add_parser("paired-replay", help="Run paired Baseline vs Candidate replay.")
    p_rep.add_argument("--experiment-id", required=True)
    p_rep.add_argument("--capture", type=Path, required=True)
    p_rep.add_argument("--repeat-baseline", action="store_true")
    p_rep.add_argument(
        "--stream-output",
        action="store_true",
        help="Stream child poly-as lifecycle stdout/stderr directly to the terminal.",
    )
    p_rep.add_argument("--binary", type=Path, default=DEFAULT_DEBUG_BINARY)
    p_rep.add_argument("--out-root", type=Path, default=DEFAULT_OUT_ROOT)

    p_prg = sub.add_parser("progress-report", help="Generate collection progress report.")
    p_prg.add_argument("--experiment-id", required=True)
    p_prg.add_argument("--include-performance", action="store_true")
    p_prg.add_argument(
        "--format",
        choices=("json", "markdown"),
        default="json",
        help=(
            "Stdout output format (default: json, matching the pre-redesign CLI contract). "
            "Both JSON and Markdown files are always written to reports/."
        ),
    )
    p_prg.add_argument("--out-root", type=Path, default=DEFAULT_OUT_ROOT)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "record":
            return cmd_record(args)
        if args.command == "verify-capture":
            return cmd_verify_capture(args)
        if args.command == "paired-replay":
            return cmd_paired_replay(args)
        if args.command == "progress-report":
            return cmd_progress_report(args)
        raise PipelineError(f"Unsupported command: {args.command}")
    except PipelineError as exc:
        print(f"PIPELINE ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
