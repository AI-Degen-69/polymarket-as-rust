#!/usr/bin/env python3
"""Unit tests for the fail-closed data_guard module.

Uses synthetic temporary files exclusively for all scenarios; never opens or
hashes real sealed Holdout captures on disk.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import data_guard as guard


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _build_synthetic_pristine_pool(
    tmp_path: Path,
    count: int = 2,
    *,
    interval: str = "5m",
) -> tuple[Path, dict]:
    span_ms = guard.interval_window_ms(interval)
    pristine_dir = tmp_path / ("pristine-15m" if interval == "15m" else "pristine")
    pristine_dir.mkdir(exist_ok=True)
    windows_by_slug: dict[str, dict] = {}
    base_ts = 1796087100000
    for i in range(count):
        start_ts = base_ts + i * span_ms
        expiry_ts = start_ts + span_ms
        slug = f"btc-updown-{interval}-{start_ts // 1000}"
        utc_date = "2026-12-01"
        filename = f"{utc_date}_{slug}_1w.jsonl"
        payload = (json.dumps({"ts_unix_ms": start_ts, "event": "market_discovered"}) + "\n").encode(
            "utf-8"
        )
        (pristine_dir / filename).write_bytes(payload)
        windows_by_slug[slug] = {
            "slug": slug,
            "filename": filename,
            "utc_date": utc_date,
            "start_ts_ms": start_ts,
            "expiry_ts_ms": expiry_ts,
            "byte_size": len(payload),
            "sha256": _sha256_bytes(payload),
            "source_capture_id": "01-12_01-04-08Z_1h53s_12w",
            "source_window_index": i + 1,
            "source_origin": "synthetic-test",
            "gate": {
                "span_ms": span_ms,
                "head_ms": 100,
                "tail_ms": 100,
                "max_book_silence_ms": 500,
                "max_line_gap_ms": 200,
                "out_of_order": 0,
                "partial_lines": 0,
                "warn": [],
            },
            "exported_utc": "2026-12-03T00:00:00Z",
        }
    manifest: dict = {
        "schema_version": 1,
        "updated_utc": "2026-12-03T00:00:00Z",
        "window_count": len(windows_by_slug),
        "windows_by_slug": windows_by_slug,
    }
    if span_ms != guard.WINDOW_SPAN_MS:
        manifest["window_span_ms"] = span_ms
    (pristine_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return pristine_dir, manifest


def test_pristine_pool_validates_cleanly(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pristine_dir, _ = _build_synthetic_pristine_pool(tmp_path, count=3)
    validated = guard.validate_pristine_pool(pristine_dir, verify_hashes=True)
    assert len(validated) == 3
    assert guard.main(["--verify-pristine", "--pristine-dir", str(pristine_dir)]) == 0
    captured = capsys.readouterr().out
    assert "pristine pool OK: 3 windows verified" in captured
    assert "data_verify_gates.py" in captured


def test_pristine_pool_rejects_unregistered_and_tampered_files(tmp_path: Path) -> None:
    pristine_dir, manifest = _build_synthetic_pristine_pool(tmp_path, count=1)
    (pristine_dir / "2026-12-01_rogue_1w.jsonl").write_text("{}\n", encoding="utf-8")
    with pytest.raises(guard.DatasetGuardError, match="Unregistered JSONL"):
        guard.validate_pristine_pool(pristine_dir)
    (pristine_dir / "2026-12-01_rogue_1w.jsonl").unlink()

    slug, meta = next(iter(manifest["windows_by_slug"].items()))
    (pristine_dir / meta["filename"]).write_text('{"tampered":true}\n', encoding="utf-8")
    with pytest.raises(guard.DatasetGuardError, match="(Byte size|SHA-256) mismatch"):
        guard.validate_pristine_pool(pristine_dir, verify_hashes=True)
    assert slug in manifest["windows_by_slug"]


def test_holdout_paths_and_stems_rejected() -> None:
    for bad in (
        "data/holdout-sealed/26-11_23-30-00Z_1h15m_15w.jsonl",
        "logs/captures/26-11_19-25-00Z_extra_15w.jsonl",
        "logs/captures/26-11_21-05-00Z_extra_15w.jsonl",
        "logs/captures/26-11_22-45-00Z_extra_15w.jsonl",
    ):
        with pytest.raises(guard.DatasetGuardError, match="Holdout"):
            guard.assert_not_holdout(bad)
        assert guard.main(["--check-path", bad]) == 1

    assert guard.main(["--check-path", "data/pristine/2026-12-01_btc-updown-5m-1_1w.jsonl"]) == 0


def test_explicitly_unlocked_holdout_capture_allowed() -> None:
    assert guard.assert_not_holdout("data/holdout-sealed/26-11_07-40-00Z_1h15m_15w.jsonl")
    assert guard.assert_not_holdout("26-11_07-40-00Z_1h15m_15w")
    with pytest.raises(guard.DatasetGuardError, match="Holdout"):
        guard.assert_not_holdout("data/holdout-sealed/26-11_07-40-00Z_other.jsonl")


def test_malformed_holdout_unlock_manifest_fails_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bad = tmp_path / "holdout_unlock_manifest.json"
    bad.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(guard, "HOLDOUT_UNLOCK_MANIFEST_PATH", bad)
    guard._unlocked_holdout_tokens.cache_clear()
    try:
        with pytest.raises(guard.DatasetGuardError, match="Holdout unlock manifest"):
            guard.assert_not_holdout("data/holdout-sealed/26-11_07-40-00Z_1h15m_15w.jsonl")
    finally:
        guard._unlocked_holdout_tokens.cache_clear()


def test_holdout_match_is_case_insensitive() -> None:
    for bad in (
        "DATA/HOLDOUT-SEALED/foo.jsonl",
        "logs/captures/26-11_19-25-00z_extra_15w.jsonl",
        "logs/captures/07-40-00z_extra.jsonl",
    ):
        with pytest.raises(guard.DatasetGuardError, match="Holdout"):
            guard.assert_not_holdout(bad)


def test_pristine_pool_missing_file_raises_dataset_guard_error(tmp_path: Path) -> None:
    pristine_dir, manifest = _build_synthetic_pristine_pool(tmp_path, count=1)
    slug = next(iter(manifest["windows_by_slug"]))
    (pristine_dir / manifest["windows_by_slug"][slug]["filename"]).unlink()
    with pytest.raises(guard.DatasetGuardError, match="missing or not a regular file"):
        guard.validate_pristine_pool(pristine_dir)
    assert guard.main(["--verify-pristine", "--pristine-dir", str(pristine_dir)]) == 1


def test_pristine_manifest_rejects_nonzero_out_of_order_or_partial(tmp_path: Path) -> None:
    pristine_dir, manifest = _build_synthetic_pristine_pool(tmp_path, count=1)
    slug = next(iter(manifest["windows_by_slug"]))
    manifest["windows_by_slug"][slug]["gate"]["out_of_order"] = 1
    (pristine_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(guard.DatasetGuardError, match="out_of_order==0"):
        guard.validate_pristine_pool(pristine_dir)


def _build_synthetic_dev_env(tmp_path: Path) -> tuple[Path, Path, Path, list[str]]:
    manifest_path = tmp_path / "dev_captures_manifest.json"
    sweep_dir = tmp_path / "sweep"
    captures_dir = tmp_path / "captures"
    sweep_dir.mkdir()
    captures_dir.mkdir()

    stems = [f"22-11_10-{i:02d}-00Z_30m_6w" for i in range(1, 22)]
    manifest_entries = []
    for idx, stem in enumerate(stems, 1):
        raw_bytes = (json.dumps({"stem": stem, "event": "market_discovered"}) + "\n").encode("utf-8")
        (captures_dir / f"{stem}.jsonl").write_bytes(raw_bytes)
        cap_sweep_dir = sweep_dir / stem
        cap_sweep_dir.mkdir()
        (cap_sweep_dir / "replay.jsonl").write_text(
            json.dumps({"event": "summary"}) + "\n", encoding="utf-8"
        )
        manifest_entries.append(
            {
                "index": idx,
                "stem": stem,
                "filename": f"{stem}.jsonl",
                "byte_size": len(raw_bytes),
                "sha256": _sha256_bytes(raw_bytes),
            }
        )
    manifest_path.write_text(
        json.dumps(
            {
                "dataset": "synthetic-dev-21",
                "holdout_forbidden_stems": ["26-11_07-40-00Z_1h15m_15w"],
                "holdout_forbidden_markers": ["07-40-00Z"],
                "captures": manifest_entries,
            }
        ),
        encoding="utf-8",
    )
    (sweep_dir / "sweep-manifest.json").write_text(
        json.dumps({"capture_stems": stems}), encoding="utf-8"
    )
    return manifest_path, sweep_dir, captures_dir, stems


def test_legacy_dev_manifest_validation_synthetic(tmp_path: Path) -> None:
    manifest_path, sweep_dir, captures_dir, stems = _build_synthetic_dev_env(tmp_path)
    v_stems, replay_paths = guard.validate_sweep_inputs(sweep_dir, manifest_path=manifest_path)
    assert v_stems == stems
    assert len(replay_paths) == 21
    raw_paths = guard.validate_raw_captures(
        captures_dir, stems, manifest_path=manifest_path, verify_hashes=True
    )
    assert len(raw_paths) == 21


def test_pristine_pool_15m_validates_and_rejects_mixed_or_mismatched_interval(
    tmp_path: Path,
) -> None:
    p15, manifest_15 = _build_synthetic_pristine_pool(tmp_path, count=2, interval="15m")
    validated = guard.validate_pristine_pool(p15, verify_hashes=True, expected_span_ms=900_000)
    assert len(validated) == 2
    assert (
        guard.main(["--verify-pristine", "--interval", "15m", "--pristine-dir", str(p15)]) == 0
    )
    assert (
        guard.main(["--verify-pristine", "--interval", "5m", "--pristine-dir", str(p15)]) == 1
    )

    # Corrupting one entry to 300s span inside a 15m manifest must fail closed.
    slug = next(iter(manifest_15["windows_by_slug"]))
    manifest_15["windows_by_slug"][slug]["expiry_ts_ms"] = (
        manifest_15["windows_by_slug"][slug]["start_ts_ms"] + 300_000
    )
    (p15 / "manifest.json").write_text(json.dumps(manifest_15), encoding="utf-8")
    with pytest.raises(guard.DatasetGuardError, match="Invalid window span"):
        guard.validate_pristine_pool(p15, verify_hashes=True, expected_span_ms=900_000)


def test_seal_and_unseal_pristine_blocks_delete_and_write_allows_read(tmp_path: Path) -> None:
    pool = tmp_path / "pristine"
    pool.mkdir()
    sealed_file = pool / "2026-12-29_btc-updown-5m-1798532100_1w.jsonl"
    payload = b'{"event":"market_discovered"}\n'
    sealed_file.write_bytes(payload)

    try:
        guard.seal_pristine_dir(pool)
        guard.seal_pristine_file(sealed_file)
        # Re-sealing must be idempotent without failing on FILE_WRITE_ATTRIBUTES.
        guard.seal_pristine_dir(pool)
        guard.seal_pristine_file(sealed_file)

        assert guard.is_pristine_file_sealed(sealed_file) is True
        assert sealed_file.read_bytes() == payload

        with pytest.raises(PermissionError):
            sealed_file.open("wb")

        if os.name == "nt":
            with pytest.raises(PermissionError):
                sealed_file.unlink()
            with pytest.raises(PermissionError):
                shutil.rmtree(pool)
            assert sealed_file.is_file()

        # Sibling temp/lock/manifest files must remain writable and replaceable.
        scratch = pool / "scratch.tmp"
        scratch.write_text("ok\n", encoding="utf-8")
        scratch_target = pool / "manifest.json"
        os.replace(scratch, scratch_target)
        assert scratch_target.read_text(encoding="utf-8") == "ok\n"
    finally:
        guard.unseal_pristine_path(sealed_file)
        guard.unseal_pristine_path(pool)

    assert guard.is_pristine_file_sealed(sealed_file) is False
    sealed_file.unlink()


def test_windows_deny_principals_does_not_call_subprocess_or_invent_missing_group() -> None:
    guard._windows_deny_principals.cache_clear()
    try:
        with mock.patch("subprocess.run", side_effect=AssertionError("unexpected subprocess.run")):
            principals = guard._windows_deny_principals()
        assert "*S-1-5-32-545" in principals
        if os.name == "nt":
            username = os.environ.get("USERNAME", "").strip()
            if username:
                assert guard._windows_account_exists(username) is True
            assert guard._windows_account_exists("NonExistentGroup_9f8e7d6c") is False
    finally:
        guard._windows_deny_principals.cache_clear()
