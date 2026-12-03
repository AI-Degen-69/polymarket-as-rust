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
    ap = argparse.ArgumentParser(description="Record live captures into data/raw/.")
    ap.add_argument("--windows", type=int, default=12)
    ap.add_argument("--sessions", type=int, default=1)
    ap.add_argument("--gap-secs", type=int, default=0)
    ap.add_argument("--out-dir", type=Path, default=Path("data/raw"))
    ap.add_argument("--quarantine-dir", type=Path, default=Path("data/quarantine"))
    ap.add_argument("--pristine-dir", type=Path, default=Path("data/pristine"))
    ap.add_argument("--binary", type=Path, default=None)
    ap.add_argument("--export-pristine", action="store_true")
    ap.add_argument("--source-origin", default="live-record-raw")
    args = ap.parse_args(argv)
    args.out_dir = args.out_dir.resolve()
    args.quarantine_dir = args.quarantine_dir.resolve()
    args.pristine_dir = args.pristine_dir.resolve()
    if args.binary is not None and (len(args.binary.parts) > 1 or args.binary.exists()):
        args.binary = args.binary.resolve()

    if args.windows < 1 or args.sessions < 1:
        ap.error("--windows and --sessions must be >= 1")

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

    args.out_dir.mkdir(parents=True, exist_ok=True)
    lock_path = args.out_dir / ".record.lock"
    try:
        with lock_path.open("x", encoding="utf-8") as lf:
            lf.write(str(os.getpid()))
    except FileExistsError:
        print(f"[record-raw] ERROR: lock file exists: {lock_path}", file=sys.stderr)
        return 1

    safe_env = verifier.build_safe_env()
    try:
        for session_idx in range(1, args.sessions + 1):
            stamp = _utc_stamp()
            inprogress = _reserve_unique(args.out_dir, f"{stamp}_{args.windows}w", ".inprogress.jsonl")
            cmd = [
                str(binary),
                "feeds",
                "--discover",
                "--windows",
                str(args.windows),
                "--jsonl",
                str(inprogress),
            ]
            print(f"[record-raw] session {session_idx}/{args.sessions}: {inprogress}")
            t0 = time.monotonic()
            proc = subprocess.run(cmd, cwd=SCRIPTS_DIR.parent, env=safe_env, check=False)
            elapsed = time.monotonic() - t0
            if not inprogress.is_file() or inprogress.stat().st_size == 0:
                if inprogress.exists():
                    inprogress.unlink()
                print(f"[record-raw] ERROR: empty capture (rc={proc.returncode})", file=sys.stderr)
                return 1

            meta = verifier.verify_capture_file(inprogress, binary=binary, cwd=SCRIPTS_DIR.parent)
            obs_w = max(1, int(meta["observed_windows"]))
            dur_label = _format_duration_compact(elapsed)
            clean_final = proc.returncode == 0 and meta["integrity_ok"]
            if clean_final:
                final_path = _reserve_unique(args.out_dir, f"{stamp}_{dur_label}_{obs_w}w", ".jsonl")
                os.replace(inprogress, final_path)
                meta["capture_id"] = final_path.stem
                meta["filename"] = final_path.name
                verifier.write_sidecar_atomic(final_path.with_suffix(".metadata.json"), meta)
                print(f"[record-raw] finalized {final_path.name} (windows={obs_w})")
                if args.export_pristine:
                    args.pristine_dir.mkdir(parents=True, exist_ok=True)
                    manifest_path = args.pristine_dir / "manifest.json"
                    manifest = exporter.load_or_init_manifest(manifest_path)
                    res = exporter.export_capture(
                        final_path.stem,
                        final_path,
                        meta["windows"],
                        source_origin=args.source_origin,
                        pristine_dir=args.pristine_dir,
                        quarantine_dir=args.quarantine_dir,
                        manifest=manifest,
                        binary=binary,
                    )
                    if res["exported"] > 0:
                        exporter.write_manifest_atomic(manifest_path, manifest)
                    print(f"[record-raw] exported to pristine: {res['exported']}")
            else:
                args.quarantine_dir.mkdir(parents=True, exist_ok=True)
                q_path = _reserve_unique(
                    args.quarantine_dir, f"{stamp}_{dur_label}_{obs_w}w", ".incomplete.jsonl"
                )
                os.replace(inprogress, q_path)
                meta["capture_id"] = q_path.stem
                meta["filename"] = q_path.name
                verifier.write_sidecar_atomic(q_path.with_suffix(".metadata.json"), meta)
                print(f"[record-raw] quarantined {q_path.name}: {meta['issues']}")
                return 1

            if session_idx < args.sessions and args.gap_secs > 0:
                time.sleep(args.gap_secs)
    finally:
        lock_path.unlink(missing_ok=True)

    return 0


if __name__ == "__main__":
    sys.exit(main())
