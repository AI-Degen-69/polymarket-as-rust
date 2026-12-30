#!/usr/bin/env python3
"""Record live multi-window captures into data/raw/ and optionally export to data/pristine/."""

from __future__ import annotations

import argparse
import datetime as dt
import os
import subprocess
import sys
import time
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import data_export_pristine as exporter
import data_guard as guard
import data_theme
import data_verify_raw as verifier


def _utc_stamp() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%d-%m_%H-%M-%SZ")


def _format_duration_compact(seconds: float) -> str:
    total = max(1, round(seconds))
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    out = ""
    if h:
        out += f"{h}h"
    if m:
        out += f"{m}m"
    if s or not out:
        out += f"{s}s"
    return out


def _reserve_unique(directory: Path, stem: str, suffix: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for idx in range(1, 1000):
        name = f"{stem}{suffix}" if idx == 1 else f"{stem}-{idx}{suffix}"
        cand = directory / name
        if not cand.exists():
            return cand
    raise RuntimeError(f"Exhausted unique filename suffixes for {stem}{suffix}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Record live captures into data/raw/ or data/raw-15m/.")
    ap.add_argument(
        "--interval",
        choices=tuple(guard.SUPPORTED_WINDOW_SPANS_MS),
        default="5m",
        help="Market epoch interval (`5m` or `15m`).",
    )
    ap.add_argument("--windows", type=int, default=None)
    ap.add_argument("--sessions", type=int, default=1)
    ap.add_argument("--gap-secs", type=int, default=0)
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--quarantine-dir", type=Path, default=None)
    ap.add_argument("--pristine-dir", type=Path, default=None)
    ap.add_argument("--binary", type=Path, default=None)
    ap.add_argument("--export-pristine", action="store_true")
    ap.add_argument(
        "--keep-raw",
        action="store_true",
        help="Keep raw capture files in --out-dir after --export-pristine completes.",
    )
    ap.add_argument("--source-origin", default="live-record-raw")
    ap.add_argument(
        "--no-seal",
        action="store_true",
        help="Skip NTFS/read-only immutability sealing on exported pristine files (for tests).",
    )
    ap.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default="auto",
        help="Color and Unicode output mode.",
    )
    args = ap.parse_args(argv)
    window_ms = guard.interval_window_ms(args.interval)
    default_raw, default_quarantine, default_pristine = guard.default_pool_dirs(args.interval)
    if args.windows is None:
        args.windows = 4 if args.interval == "15m" else 12
    if args.out_dir is None:
        args.out_dir = default_raw
    if args.quarantine_dir is None:
        args.quarantine_dir = default_quarantine
    if args.pristine_dir is None:
        args.pristine_dir = default_pristine
    args.out_dir = args.out_dir.resolve()
    args.quarantine_dir = args.quarantine_dir.resolve()
    args.pristine_dir = args.pristine_dir.resolve()
    if args.binary is not None and (len(args.binary.parts) > 1 or args.binary.exists()):
        args.binary = args.binary.resolve()

    if args.windows < 1 or args.sessions < 1:
        ap.error("--windows and --sessions must be >= 1")

    theme = data_theme.Theme.from_choice(args.color)
    emitter = data_theme.StreamEmitter(theme)

    try:
        guard.assert_not_holdout(args.out_dir)
        guard.assert_not_holdout(args.pristine_dir)
    except guard.DatasetGuardError as exc:
        print(f"[record-raw] ERROR: {exc}", file=sys.stderr)
        return 1

    binary = verifier.resolve_binary(args.binary)
    if binary is None:
        print("[record-raw] ERROR: poly-as binary not found", file=sys.stderr)
        return 1

    total_stages = 4 if args.export_pristine else 2
    manifest_path = args.pristine_dir / "manifest.json"
    try:
        starting_pristine = (
            len(
                exporter.load_or_init_manifest(manifest_path, window_ms=window_ms)[
                    "windows_by_slug"
                ]
            )
            if args.export_pristine and manifest_path.is_file()
            else 0
        )
    except guard.DatasetGuardError as exc:
        print(f"[record-raw] ERROR: {exc}", file=sys.stderr)
        return 1

    args.out_dir.mkdir(parents=True, exist_ok=True)
    lock_path = args.out_dir / ".record.lock"
    try:
        with lock_path.open("x", encoding="utf-8") as lf:
            lf.write(str(os.getpid()))
    except FileExistsError:
        print(f"[record-raw] ERROR: lock file exists: {lock_path}", file=sys.stderr)
        return 1
    stages_desc = (
        "1. Live Capture -> 2. Raw Verify -> 3. Clean Gate -> 4. Pristine Export"
        if args.export_pristine
        else "1. Live Capture -> 2. Raw Verify"
    )
    emitter.line(
        theme.banner(
            "POLY-AS DATA PIPELINE :: LIVE RECORD & EXPORT",
            f"Interval: {args.interval} | Sessions: {args.sessions} x {args.windows}w | Origin: {args.source_origin}",
        )
    )
    emitter.line(theme.kv("Interval", f"{args.interval} ({window_ms // 1000}s)"))
    emitter.line(theme.kv("Sessions", f"{args.sessions} x {args.windows} windows ({args.sessions * args.windows} total)"))
    emitter.line(theme.kv("Gap Between Sessions", f"{args.gap_secs}s"))
    emitter.line(theme.kv("Source Origin", args.source_origin))
    emitter.line(theme.kv("Binary", str(binary)))
    emitter.line(theme.kv("Raw Output", str(args.out_dir)))
    auto_cleanup_raw = args.export_pristine and not args.keep_raw
    if args.export_pristine:
        emitter.line(theme.kv("Pristine Pool", f"{args.pristine_dir} ({starting_pristine} windows)"))
        emitter.line(
            theme.kv(
                "Raw Cleanup",
                "auto-delete after verified export" if auto_cleanup_raw else "keep (--keep-raw)",
            )
        )
    emitter.line(theme.kv("Pipeline Stages", stages_desc))

    safe_env = verifier.build_safe_env()
    run_t0 = time.monotonic()
    sessions_completed = 0
    raw_finalized = 0
    raw_cleaned = 0
    total_freed_bytes = 0
    total_observed = 0
    total_exported = 0
    total_skipped = 0
    all_quarantined: list[dict[str, object]] = []
    current_pristine = starting_pristine
    run_status = "PASS"
    run_error = ""

    def _emit_summary() -> None:
        emitter.line()
        emitter.line(theme.section("PIPELINE RUN SUMMARY"))
        badge = "PASS" if run_status == "PASS" else "FAIL"
        emitter.line(theme.kv("Status", f"{theme.badge(badge)} {run_error}".rstrip()))
        emitter.line(theme.kv("Total Elapsed", data_theme.format_duration(time.monotonic() - run_t0)))
        emitter.line(theme.kv("Sessions Completed", f"{sessions_completed}/{args.sessions}"))
        emitter.line(theme.kv("Raw Finalized", f"{raw_finalized} file(s) ({total_observed} observed windows)"))
        if args.export_pristine:
            emitter.line(
                theme.kv(
                    "Pristine Delta",
                    f"exported={total_exported} skipped={total_skipped} quarantined={len(all_quarantined)}",
                )
            )
            emitter.line(theme.kv("Pristine Pool Total", f"{current_pristine} windows"))
            emitter.line(
                theme.kv(
                    "Raw Cleaned",
                    (
                        f"{raw_cleaned} file(s) ({data_theme.format_bytes(total_freed_bytes)} freed)"
                        if auto_cleanup_raw
                        else "kept (--keep-raw)"
                    ),
                )
            )
        for q in all_quarantined:
            emitter.event(
                "WARN",
                f"  excluded {q.get('capture', '')} w{int(q.get('window_index') or 0):02d} "
                f"({q.get('slug', '')}): {q.get('reasons', [])}",
            )

    try:
        for session_idx in range(1, args.sessions + 1):
            stamp = _utc_stamp()
            inprogress = _reserve_unique(args.out_dir, f"{stamp}_{args.windows}w", ".inprogress.jsonl")
            color_args = ["--color", args.color] if args.color != "auto" else []
            interval_args = ["--interval", args.interval] if args.interval != "5m" else []
            cmd = [
                str(binary),
                *color_args,
                "feeds",
                "--discover",
                *interval_args,
                "--windows",
                str(args.windows),
                "--jsonl",
                str(inprogress),
            ]
            emitter.line()
            emitter.line(theme.divider())
            emitter.line(
                theme.bold_cyan(
                    f"  SESSION {session_idx}/{args.sessions} :: {stamp} ({args.windows} windows)"
                )
            )
            emitter.line(theme.section(f"STAGE 1/{total_stages} :: LIVE CAPTURE"))
            emitter.event("LIVE", f"Recording into {inprogress}")

            t0 = time.monotonic()
            proc = subprocess.run(cmd, cwd=SCRIPTS_DIR.parent, env=safe_env, check=False)
            elapsed = time.monotonic() - t0
            if not inprogress.is_file() or inprogress.stat().st_size == 0:
                if inprogress.exists():
                    inprogress.unlink()
                emitter.event(
                    "FAIL",
                    f"Empty capture (rc={proc.returncode}, elapsed={data_theme.format_duration(elapsed)})",
                )
                print(f"[record-raw] ERROR: empty capture (rc={proc.returncode})", file=sys.stderr)
                run_status = "FAIL"
                run_error = f"session {session_idx} empty capture (rc={proc.returncode})"
                _emit_summary()
                return 1

            cap_bytes = inprogress.stat().st_size
            cap_badge = "PASS" if proc.returncode == 0 else "WARN"
            emitter.event(
                cap_badge,
                f"Capture finished rc={proc.returncode} "
                f"({data_theme.format_duration(elapsed)}, {data_theme.format_bytes(cap_bytes)})",
            )

            emitter.line()
            emitter.line(theme.section(f"STAGE 2/{total_stages} :: RAW VERIFICATION"))
            meta = verifier.verify_capture_file(
                inprogress,
                binary=binary,
                cwd=SCRIPTS_DIR.parent,
                progress_cb=verifier.make_verify_progress_handler(emitter),
            )
            obs_w = max(1, int(meta["observed_windows"]))
            total_observed += int(meta["observed_windows"])
            dur_label = _format_duration_compact(elapsed)
            clean_final = proc.returncode == 0 and meta["integrity_ok"]
            if clean_final:
                final_path = _reserve_unique(args.out_dir, f"{stamp}_{dur_label}_{obs_w}w", ".jsonl")
                os.replace(inprogress, final_path)
                meta["capture_id"] = final_path.stem
                meta["filename"] = final_path.name
                verifier.write_sidecar_atomic(final_path.with_suffix(".metadata.json"), meta)
                raw_finalized += 1
                emitter.event(
                    "PASS",
                    f"Finalized {final_path.name} "
                    f"(windows={obs_w}, size={data_theme.format_bytes(int(meta['byte_size']))})",
                )
                if args.export_pristine:
                    args.pristine_dir.mkdir(parents=True, exist_ok=True)
                    manifest = exporter.load_or_init_manifest(manifest_path, window_ms=window_ms)
                    res = exporter.export_capture(
                        final_path.stem,
                        final_path,
                        meta["windows"],
                        source_origin=args.source_origin,
                        pristine_dir=args.pristine_dir,
                        quarantine_dir=args.quarantine_dir,
                        manifest=manifest,
                        binary=binary,
                        window_ms=window_ms,
                        seal_files=not args.no_seal,
                        progress_cb=exporter.make_export_progress_handler(
                            emitter,
                            stage_prefix_gate=f"STAGE 3/{total_stages} :: CLEAN GATE",
                            stage_prefix_export=f"STAGE 4/{total_stages} :: PRISTINE EXPORT",
                        ),
                    )
                    total_exported += res["exported"]
                    total_skipped += res["skipped_existing"]
                    all_quarantined.extend(res["quarantined"])
                    if res["exported"] > 0:
                        exporter.write_manifest_atomic(manifest_path, manifest)
                        current_pristine = len(manifest["windows_by_slug"])
                        emitter.event(
                            "DONE",
                            f"Manifest updated: {manifest_path} (total_pristine={current_pristine})",
                        )
                        if auto_cleanup_raw:
                            clean_res = exporter.cleanup_exported_raw(
                                final_path,
                                exported_slugs=res["exported_slugs"],
                                skipped_slugs=res["skipped_slugs"],
                                pristine_dir=args.pristine_dir,
                                manifest_path=manifest_path,
                                window_ms=window_ms,
                            )
                            if clean_res["deleted"]:
                                raw_cleaned += 1
                                total_freed_bytes += int(clean_res["freed_bytes"])
                                emitter.event(
                                    "DONE",
                                    f"Deleted raw capture {final_path.name} "
                                    f"({data_theme.format_bytes(int(clean_res['freed_bytes']))} freed)",
                                )
                            else:
                                emitter.event(
                                    "WARN",
                                    f"Kept raw capture {final_path.name}: {clean_res['reason']}",
                                )
                    else:
                        current_pristine = len(manifest["windows_by_slug"])
            else:
                args.quarantine_dir.mkdir(parents=True, exist_ok=True)
                q_path = _reserve_unique(
                    args.quarantine_dir, f"{stamp}_{dur_label}_{obs_w}w", ".incomplete.jsonl"
                )
                os.replace(inprogress, q_path)
                meta["capture_id"] = q_path.stem
                meta["filename"] = q_path.name
                verifier.write_sidecar_atomic(q_path.with_suffix(".metadata.json"), meta)
                emitter.event("FAIL", f"Quarantined {q_path.name}: {meta['issues']}")
                run_status = "FAIL"
                run_error = f"session {session_idx} quarantined ({q_path.name})"
                _emit_summary()
                return 1

            sessions_completed += 1
            if session_idx < args.sessions and args.gap_secs > 0:
                emitter.event(
                    "WAIT",
                    f"Cooldown before session {session_idx + 1}/{args.sessions}: {args.gap_secs}s",
                )
                time.sleep(args.gap_secs)
    finally:
        lock_path.unlink(missing_ok=True)

    _emit_summary()
    return 0


if __name__ == "__main__":
    sys.exit(main())
