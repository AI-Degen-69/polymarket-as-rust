#!/usr/bin/env python3
"""Unit tests for scripts/data_record_raw.py and scripts/data_verify_raw.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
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


def test_verify_raw_writes_sidecar_and_quarantines_invalid(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    quarantine_dir = tmp_path / "quarantine"

    good = raw_dir / "01-12_01-00-00Z_10m_2w.jsonl"
    _make_multi_window_capture(good, num_windows=2)

    bad = raw_dir / "01-12_02-00-00Z_10m_1w.jsonl"
    bad.write_text("{corrupt_json\n", encoding="utf-8")

    rc = verifier.main(
        [
            "--raw-dir",
            str(raw_dir),
            "--quarantine-dir",
            str(quarantine_dir),
            "--binary",
            str(tmp_path / "nonexistent_bin"),
        ]
    )
    assert rc == 1
    assert good.with_suffix(".metadata.json").is_file()
    assert not bad.exists()
    assert (quarantine_dir / bad.name).is_file()
    assert (quarantine_dir / bad.name).with_suffix(".metadata.json").is_file()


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
                "--source-origin",
                "mock-record",
            ]
        )
    assert rc == 0
    assert (pristine_dir / "manifest.json").is_file()
    manifest = json.loads((pristine_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["window_count"] == 1
