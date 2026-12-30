#!/usr/bin/env python3
"""Unit tests for themed streaming progress across the Python data pipeline."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import data_export_pristine as exporter
import data_record_raw as recorder
import data_theme
from test_data_export_pristine import _make_multi_window_capture


def _make_mixed_2w_capture(path: Path) -> None:
    """Create a 2-window capture where window 1 passes and window 2 has a late start / early stop."""
    _make_multi_window_capture(path, num_windows=2)
    lines = path.read_text(encoding="utf-8").splitlines()
    # Find window 2 start_ts_ms from the 2nd market_discovered event
    win2_start = None
    for line in lines:
        rec = json.loads(line)
        if rec["event"] == "market_discovered" and rec["payload"]["slug"].endswith(
            str((1796087100000 + 300_000) // 1000)
        ):
            win2_start = rec["payload"]["start_ts_ms"]
            break
    assert win2_start is not None
    # Drop the first 10s of book events inside window 2 so it fails clean gate with late_start.
    filtered: list[str] = []
    for line in lines:
        rec = json.loads(line)
        if (
            rec["event"] in ("poly_book", "poly_price_change", "poly_bba", "poly_tick_size")
            and win2_start < rec["ts_unix_ms"] < win2_start + 10_000
        ):
            continue
        filtered.append(line)
    path.write_text("\n".join(filtered) + "\n", encoding="utf-8")


def test_theme_modes_and_primitives(monkeypatch: object) -> None:
    buf = io.StringIO()
    never = data_theme.Theme.from_choice("never", stream=buf)
    assert never.color is False
    assert never.unicode is False
    assert "\x1b[" not in never.banner("TITLE", "sub")
    assert "\x1b[" not in never.section("SEC")
    assert never.progress_bar(50, 100, width=10) == "[#####.....]"

    always = data_theme.Theme.from_choice("always", stream=buf)
    assert always.color is True
    assert always.unicode is True
    assert "\x1b[" in always.banner("TITLE", "sub")
    assert "█" in always.progress_bar(50, 100, width=10)
    assert data_theme.visible_width(always.badge("PASS")) == 6

    monkeypatch.setenv("NO_COLOR", "1")  # type: ignore[attr-defined]
    auto_no_color = data_theme.Theme.from_choice("auto", stream=buf)
    assert auto_no_color.color is False

    assert data_theme.format_bytes(512) == "512 B"
    assert data_theme.format_bytes(2048) == "2.0 KB"
    assert data_theme.format_bytes(5 * 1024 * 1024) == "5.00 MB"
    assert data_theme.format_duration(0.4) == "0.4s"
    assert data_theme.format_duration(125.0) == "2m5s"
    assert data_theme.format_duration(3665.0) == "1h1m5s"


def test_byte_progress_tracker_throttling() -> None:
    tracker = data_theme.ByteProgressTracker(1000, pct_step=10, min_interval_s=9999.0)
    assert tracker.should_emit(100) is True  # 10% bucket
    assert tracker.should_emit(150) is False  # same 10% bucket
    assert tracker.should_emit(200) is True  # 20% bucket
    assert tracker.should_emit(1000) is True  # 100% EOF
    assert tracker.should_emit(1000) is False  # no duplicate 100% emit


def test_record_raw_streams_all_stages_and_exclusion_reasons(
    tmp_path: Path, capsys: object
) -> None:
    out_dir = tmp_path / "raw"
    quarantine_dir = tmp_path / "quarantine"
    pristine_dir = tmp_path / "pristine"
    fake_bin = tmp_path / "poly-as.exe"
    fake_bin.write_text("", encoding="utf-8")

    def _fake_run(cmd: list[str], **_kwargs: object) -> mock.MagicMock:
        if "feeds" in cmd and "--discover" in cmd:
            target = Path(cmd[cmd.index("--jsonl") + 1])
            _make_mixed_2w_capture(target)
        res = mock.MagicMock()
        res.returncode = 0
        res.stdout = ""
        res.stderr = ""
        return res

    with mock.patch("subprocess.run", side_effect=_fake_run):
        rc = recorder.main(
            [
                "--windows",
                "2",
                "--sessions",
                "1",
                "--out-dir",
                str(out_dir),
                "--quarantine-dir",
                str(quarantine_dir),
                "--pristine-dir",
                str(pristine_dir),
                "--binary",
                str(fake_bin),
                "--export-pristine",
                "--no-seal",
                "--source-origin",
                "mock-stream",
                "--color",
                "never",
            ]
        )
    assert rc == 0
    out = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "\x1b[" not in out
    assert "POLY-AS DATA PIPELINE :: LIVE RECORD & EXPORT" in out
    assert "STAGE 1/4 :: LIVE CAPTURE" in out
    assert "STAGE 2/4 :: RAW VERIFICATION" in out
    assert "STAGE 3/4 :: CLEAN GATE" in out
    assert "STAGE 4/4 :: PRISTINE EXPORT" in out
    assert "[PASS]" in out
    assert "[FAIL]" in out
    assert "late_start_" in out
    assert "_1w.jsonl" in out
    assert "PIPELINE RUN SUMMARY" in out
    assert "exported=1 skipped=0 quarantined=1" in out


def test_record_raw_forwards_color_always_to_poly_as(tmp_path: Path) -> None:
    out_dir = tmp_path / "raw"
    quarantine_dir = tmp_path / "quarantine"
    fake_bin = tmp_path / "poly-as.exe"
    fake_bin.write_text("", encoding="utf-8")
    seen_cmds: list[list[str]] = []

    def _fake_run(cmd: list[str], **_kwargs: object) -> mock.MagicMock:
        seen_cmds.append(cmd)
        if "feeds" in cmd and "--discover" in cmd:
            target = Path(cmd[cmd.index("--jsonl") + 1])
            _make_multi_window_capture(target, num_windows=1)
        res = mock.MagicMock()
        res.returncode = 0
        res.stdout = ""
        res.stderr = ""
        return res

    with mock.patch("subprocess.run", side_effect=_fake_run):
        rc = recorder.main(
            [
                "--windows",
                "1",
                "--sessions",
                "1",
                "--out-dir",
                str(out_dir),
                "--quarantine-dir",
                str(quarantine_dir),
                "--binary",
                str(fake_bin),
                "--color",
                "always",
            ]
        )
    assert rc == 0
    discover_cmd = next(c for c in seen_cmds if "--discover" in c)
    assert discover_cmd[1:3] == ["--color", "always"]


def test_export_pristine_dry_run_streams_gate_and_exclusions(
    tmp_path: Path, capsys: object
) -> None:
    cap = tmp_path / "mixed_2w.jsonl"
    _make_mixed_2w_capture(cap)
    pristine_dir = tmp_path / "pristine"
    rc = exporter.main(
        [
            "--capture",
            str(cap),
            "--pristine-dir",
            str(pristine_dir),
            "--dry-run",
            "--color",
            "never",
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "\x1b[" not in out
    assert "POLY-AS PRISTINE DRY-RUN" in out
    assert "STAGE 1/2 :: CLEAN GATE" in out
    assert "late_start_" in out
    assert "EXPORT SUMMARY" in out
    assert "exported=1 skipped=0 quarantined=1" in out
