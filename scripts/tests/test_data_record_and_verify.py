#!/usr/bin/env python3
"""Unit tests for scripts/data_record_raw.py and scripts/data_verify_raw.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import data_record_raw as recorder
import data_verify_raw as verifier
from test_data_export_pristine import _make_multi_window_capture


def test_build_safe_env_strips_sensitive_prefixes() -> None:
    env = {
        "PATH": "/usr/bin",
        "PMDATA_KEY": "secret",
        "POLY_PRIVATE_KEY": "0xdeadbeef",
        "CARGO_HOME": "C:/cargo",
    }
    safe = verifier.build_safe_env(env)
    assert "PATH" in safe
    assert "CARGO_HOME" in safe
    assert "PMDATA_KEY" not in safe
    assert "POLY_PRIVATE_KEY" not in safe


def _ok_run(*_args: object, **_kwargs: object) -> mock.MagicMock:
    res = mock.MagicMock()
    res.returncode = 0
    res.stdout = ""
    res.stderr = ""
    return res


def _fake_binary(tmp_path: Path) -> Path:
    fake_bin = tmp_path / "poly-as.exe"
    fake_bin.write_text("", encoding="utf-8")
    return fake_bin


def test_verify_raw_writes_sidecar_and_quarantines_invalid(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    quarantine_dir = tmp_path / "quarantine"

    good = raw_dir / "01-12_01-00-00Z_10m_2w.jsonl"
    _make_multi_window_capture(good, num_windows=2)

    bad = raw_dir / "01-12_02-00-00Z_10m_1w.jsonl"
    bad.write_text("{corrupt_json\n", encoding="utf-8")

    with mock.patch("subprocess.run", side_effect=_ok_run):
        rc = verifier.main(
            [
                "--raw-dir",
                str(raw_dir),
                "--quarantine-dir",
                str(quarantine_dir),
                "--binary",
                str(_fake_binary(tmp_path)),
            ]
        )
    assert rc == 1
    assert good.with_suffix(".metadata.json").is_file()
    assert not bad.exists()
    assert (quarantine_dir / bad.name).is_file()
    assert (quarantine_dir / bad.name).with_suffix(".metadata.json").is_file()


def test_verify_raw_fails_closed_without_binary(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    _make_multi_window_capture(raw_dir / "01-12_01-00-00Z_10m_2w.jsonl", num_windows=2)
    rc = verifier.main(
        [
            "--raw-dir",
            str(raw_dir),
            "--binary",
            str(tmp_path / "missing-poly-as.exe"),
            "--quarantine-dir",
            str(tmp_path / "quarantine"),
        ]
    )
    assert rc == 1
    assert not list(raw_dir.glob("*.metadata.json"))


def test_verify_capture_flags_clock_drift_and_missing_ready(tmp_path: Path) -> None:
    drift = tmp_path / "drift.jsonl"
    _make_multi_window_capture(drift, num_windows=1)
    drift_lines = []
    for line in drift.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec["event"] == "clock_sync":
            rec["payload"]["drift_exceeded"] = True
        drift_lines.append(json.dumps(rec, separators=(",", ":")))
    drift.write_text("\n".join(drift_lines) + "\n", encoding="utf-8")

    no_ready = tmp_path / "no_ready.jsonl"
    _make_multi_window_capture(no_ready, num_windows=1)
    kept = [
        line
        for line in no_ready.read_text(encoding="utf-8").splitlines()
        if json.loads(line)["event"] != "feed_health"
    ]
    no_ready.write_text("\n".join(kept) + "\n", encoding="utf-8")

    fake_bin = _fake_binary(tmp_path)
    with mock.patch("subprocess.run", side_effect=_ok_run):
        drift_meta = verifier.verify_capture_file(drift, binary=fake_bin)
        ready_meta = verifier.verify_capture_file(no_ready, binary=fake_bin)

    assert drift_meta["integrity_ok"] is False
    assert "clock_drift_exceeded" in drift_meta["issues"]
    assert ready_meta["integrity_ok"] is False
    assert any(issue.startswith("feed_ready_missing") for issue in ready_meta["issues"])


def test_record_raw_rejects_holdout_output_dir(tmp_path: Path) -> None:
    rc = recorder.main(
        [
            "--out-dir",
            str(tmp_path / "holdout-sealed" / "raw"),
            "--binary",
            str(_fake_binary(tmp_path)),
        ]
    )
    assert rc == 1
    assert not (tmp_path / "holdout-sealed").exists()


def test_verify_capture_handles_invalid_utf8_and_malformed_summary(tmp_path: Path) -> None:
    bad_utf8 = tmp_path / "bad_utf8.jsonl"
    bad_utf8.write_bytes(b"\xff\xfe\xfd\n")

    bad_summary = tmp_path / "bad_summary.jsonl"
    _make_multi_window_capture(bad_summary, num_windows=1)
    lines = bad_summary.read_text(encoding="utf-8").splitlines()
    last = json.loads(lines[-1])
    last["payload"] = ["not-a-dict"]
    lines[-1] = json.dumps(last, separators=(",", ":"))
    bad_summary.write_text("\n".join(lines) + "\n", encoding="utf-8")

    fake_bin = _fake_binary(tmp_path)
    with mock.patch("subprocess.run", side_effect=_ok_run):
        utf8_meta = verifier.verify_capture_file(bad_utf8, binary=fake_bin)
        sum_meta = verifier.verify_capture_file(bad_summary, binary=fake_bin)

    assert utf8_meta["integrity_ok"] is False
    assert utf8_meta["invalid_lines"] == 1
    assert sum_meta["integrity_ok"] is False
    assert "malformed_feeds_summary" in sum_meta["issues"]


def test_verify_raw_quarantine_collision_and_resolved_input_path(
    tmp_path: Path, monkeypatch: object
) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    quarantine_dir = tmp_path / "quarantine"
    quarantine_dir.mkdir()
    existing_q = quarantine_dir / "dup.jsonl"
    existing_q.write_text("existing\n", encoding="utf-8")

    dup_raw = raw_dir / "dup.jsonl"
    dup_raw.write_text("{corrupt\n", encoding="utf-8")

    seen_cmds: list[list[str]] = []

    def _capture_run(cmd: list[str], **_kwargs: object) -> mock.MagicMock:
        seen_cmds.append(cmd)
        return _ok_run()

    monkeypatch.chdir(tmp_path)  # type: ignore[attr-defined]
    fake_bin = _fake_binary(tmp_path)
    with mock.patch("subprocess.run", side_effect=_capture_run):
        rc = verifier.main(
            [
                "--input",
                "raw/dup.jsonl",
                "--quarantine-dir",
                "quarantine",
                "--binary",
                str(fake_bin),
            ]
        )
    assert rc == 1
    assert existing_q.read_text(encoding="utf-8") == "existing\n"
    assert (quarantine_dir / "dup-2.jsonl").is_file()
    assert (quarantine_dir / "dup-2.metadata.json").is_file()
    assert Path(seen_cmds[0][seen_cmds[0].index("--replay") + 1]).is_absolute()


def test_record_raw_chains_export_pristine_with_mock_subprocess(tmp_path: Path) -> None:
    out_dir = tmp_path / "raw"
    quarantine_dir = tmp_path / "quarantine"
    pristine_dir = tmp_path / "pristine"
    fake_bin = tmp_path / "poly-as.exe"
    fake_bin.write_text("", encoding="utf-8")

    def _fake_run(cmd: list[str], **_kwargs: object) -> mock.MagicMock:
        if "feeds" in cmd and "--discover" in cmd:
            jsonl_idx = cmd.index("--jsonl") + 1
            target = Path(cmd[jsonl_idx])
            _make_multi_window_capture(target, num_windows=1)
        res = mock.MagicMock()
        res.returncode = 0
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
                "--pristine-dir",
                str(pristine_dir),
                "--binary",
                str(fake_bin),
                "--export-pristine",
                "--no-seal",
                "--source-origin",
                "mock-record",
            ]
        )
    assert rc == 0
    assert (pristine_dir / "manifest.json").is_file()
    manifest = json.loads((pristine_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["window_count"] == 1


def test_record_raw_15m_defaults_and_forwards_interval(
    tmp_path: Path, monkeypatch: object
) -> None:
    fake_bin = tmp_path / "poly-as.exe"
    fake_bin.write_text("", encoding="utf-8")
    seen_cmds: list[list[str]] = []

    def _fake_run(cmd: list[str], **_kwargs: object) -> mock.MagicMock:
        seen_cmds.append(cmd)
        if "feeds" in cmd and "--discover" in cmd:
            target = Path(cmd[cmd.index("--jsonl") + 1])
            _make_multi_window_capture(target, num_windows=1, interval="15m")
        res = mock.MagicMock()
        res.returncode = 0
        return res

    monkeypatch.chdir(tmp_path)  # type: ignore[attr-defined]
    with mock.patch("subprocess.run", side_effect=_fake_run):
        rc = recorder.main(
            [
                "--interval",
                "15m",
                "--sessions",
                "1",
                "--binary",
                str(fake_bin),
                "--export-pristine",
                "--no-seal",
                "--color",
                "never",
            ]
        )
    assert rc == 0
    discover_cmd = next(c for c in seen_cmds if "feeds" in c and "--discover" in c)
    assert "--interval" in discover_cmd
    assert discover_cmd[discover_cmd.index("--interval") + 1] == "15m"
    assert discover_cmd[discover_cmd.index("--windows") + 1] == "4"
    assert (tmp_path / "data" / "raw-15m").is_dir()
    assert (tmp_path / "data" / "pristine-15m" / "manifest.json").is_file()
    manifest = json.loads(
        (tmp_path / "data" / "pristine-15m" / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["window_span_ms"] == 900_000
    assert manifest["window_count"] == 1


def test_record_raw_releases_or_skips_lock_on_interval_mismatch(tmp_path: Path) -> None:
    out_dir = tmp_path / "raw-15m"
    pristine_5m = tmp_path / "pristine-5m"
    pristine_5m.mkdir(parents=True)
    (pristine_5m / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_utc": "2026-12-03T00:00:00Z",
                "window_count": 0,
                "windows_by_slug": {},
                "window_span_ms": 300_000,
            }
        ),
        encoding="utf-8",
    )
    fake_bin = tmp_path / "poly-as.exe"
    fake_bin.write_text("", encoding="utf-8")

    rc = recorder.main(
        [
            "--interval",
            "15m",
            "--out-dir",
            str(out_dir),
            "--pristine-dir",
            str(pristine_5m),
            "--binary",
            str(fake_bin),
            "--export-pristine",
        ]
    )
    assert rc == 1
    assert not (out_dir / ".record.lock").exists()


def test_record_raw_export_pristine_auto_cleans_raw_by_default(tmp_path: Path) -> None:
    out_dir = tmp_path / "raw"
    quarantine_dir = tmp_path / "quarantine"
    pristine_dir = tmp_path / "pristine"
    fake_bin = _fake_binary(tmp_path)

    def _fake_run(cmd: list[str], **_kwargs: object) -> mock.MagicMock:
        if "feeds" in cmd and "--discover" in cmd:
            target = Path(cmd[cmd.index("--jsonl") + 1])
            _make_multi_window_capture(target, num_windows=1)
        return _ok_run()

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
                "--pristine-dir",
                str(pristine_dir),
                "--binary",
                str(fake_bin),
                "--export-pristine",
                "--no-seal",
                "--color",
                "never",
            ]
        )
    assert rc == 0
    assert list(out_dir.glob("*.jsonl")) == []
    assert list(out_dir.glob("*.metadata.json")) == []
    manifest = json.loads((pristine_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["window_count"] == 1


def test_record_raw_export_pristine_keep_raw_preserves_source(tmp_path: Path) -> None:
    out_dir = tmp_path / "raw"
    quarantine_dir = tmp_path / "quarantine"
    pristine_dir = tmp_path / "pristine"
    fake_bin = _fake_binary(tmp_path)

    def _fake_run(cmd: list[str], **_kwargs: object) -> mock.MagicMock:
        if "feeds" in cmd and "--discover" in cmd:
            target = Path(cmd[cmd.index("--jsonl") + 1])
            _make_multi_window_capture(target, num_windows=1)
        return _ok_run()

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
                "--pristine-dir",
                str(pristine_dir),
                "--binary",
                str(fake_bin),
                "--export-pristine",
                "--keep-raw",
                "--no-seal",
                "--color",
                "never",
            ]
        )
    assert rc == 0
    assert len(list(out_dir.glob("*.jsonl"))) == 1
    assert len(list(out_dir.glob("*.metadata.json"))) == 1
    manifest = json.loads((pristine_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["window_count"] == 1


def test_record_raw_export_pristine_keeps_raw_when_zero_windows_exported(
    tmp_path: Path,
) -> None:
    out_dir = tmp_path / "raw"
    quarantine_dir = tmp_path / "quarantine"
    pristine_dir = tmp_path / "pristine"
    fake_bin = _fake_binary(tmp_path)

    def _fake_run(cmd: list[str], **_kwargs: object) -> mock.MagicMock:
        if "feeds" in cmd and "--discover" in cmd:
            target = Path(cmd[cmd.index("--jsonl") + 1])
            _make_multi_window_capture(target, num_windows=1)
            # Remove clock_sync? No, flip drift_exceeded so clean gate rejects export
            # while raw verify stays unaware? Wait: raw verify flags drift_exceeded!
            # Instead, drop first 10s of book events so raw verify passes but clean gate rejects.
            lines = target.read_text(encoding="utf-8").splitlines()
            start_ts = next(
                json.loads(ln)["payload"]["start_ts_ms"]
                for ln in lines
                if json.loads(ln)["event"] == "market_discovered"
            )
            kept = [
                ln
                for ln in lines
                if not (
                    json.loads(ln)["event"]
                    in ("poly_book", "poly_price_change", "poly_bba", "poly_tick_size")
                    and start_ts < json.loads(ln)["ts_unix_ms"] < start_ts + 10_000
                )
            ]
            target.write_text("\n".join(kept) + "\n", encoding="utf-8")
        return _ok_run()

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
                "--pristine-dir",
                str(pristine_dir),
                "--binary",
                str(fake_bin),
                "--export-pristine",
                "--no-seal",
                "--color",
                "never",
            ]
        )
    assert rc == 0
    assert len(list(out_dir.glob("*.jsonl"))) == 1
    assert len(list(out_dir.glob("*.metadata.json"))) == 1
