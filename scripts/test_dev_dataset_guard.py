#!/usr/bin/env python3
"""Unit tests for the fail-closed Development dataset validation boundary.

Uses synthetic temporary files exclusively for all rejection scenarios; never
touches real Capture #22 or .inprogress captures on disk.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dev_dataset_guard as guard  # noqa: E402


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _build_synthetic_env(tmp_path: Path) -> tuple[Path, Path, Path, list[str]]:
    """Create a valid synthetic 21-capture manifest, sweep dir, and raw captures dir."""
    manifest_path = tmp_path / "dev_captures_manifest.json"
    sweep_dir = tmp_path / "sweep"
    captures_dir = tmp_path / "captures"
    sweep_dir.mkdir()
    captures_dir.mkdir()

    stems = [f"22-11_10-{i:02d}-00Z_30m_6w" for i in range(1, 22)]
    manifest_entries = []
    for idx, stem in enumerate(stems, 1):
        raw_bytes = (json.dumps({"stem": stem, "event": "market_discovered"}) + "\n").encode("utf-8")
        raw_file = captures_dir / f"{stem}.jsonl"
        raw_file.write_bytes(raw_bytes)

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


def test_unknown_capture_rejected(tmp_path: Path) -> None:
    manifest_path, sweep_dir, captures_dir, stems = _build_synthetic_env(tmp_path)
    unknown = "26-11_19-25-00Z_1h14m59s_15w"
    (captures_dir / f"{unknown}.jsonl").write_text("{}\n", encoding="utf-8")

    with pytest.raises(guard.DatasetGuardError, match="Unknown capture stem"):
        guard.validate_raw_captures(
            captures_dir, [unknown], manifest_path=manifest_path, verify_hashes=True
        )

    (sweep_dir / "sweep-manifest.json").write_text(
        json.dumps({"capture_stems": stems[:-1] + [unknown]}), encoding="utf-8"
    )
    with pytest.raises(guard.DatasetGuardError, match="Unknown capture stem"):
        guard.validate_sweep_inputs(sweep_dir, manifest_path=manifest_path)


def test_capture_22_rejected(tmp_path: Path) -> None:
    manifest_path, sweep_dir, captures_dir, stems = _build_synthetic_env(tmp_path)
    cap22_stem = "26-11_07-40-00Z_1h15m_15w"
    (captures_dir / f"{cap22_stem}.jsonl").write_text("{}\n", encoding="utf-8")

    with pytest.raises(guard.DatasetGuardError, match="Holdout"):
        guard.validate_raw_captures(
            captures_dir, [cap22_stem], manifest_path=manifest_path, verify_hashes=True
        )

    with pytest.raises(guard.DatasetGuardError, match="Holdout"):
        guard.validate_raw_captures(
            captures_dir, ["26-11_07-40-00Z_other"], manifest_path=manifest_path, verify_hashes=False
        )

    (sweep_dir / "sweep-manifest.json").write_text(
        json.dumps({"capture_stems": stems[:-1] + [cap22_stem]}), encoding="utf-8"
    )
    with pytest.raises(guard.DatasetGuardError, match="Holdout"):
        guard.validate_sweep_inputs(sweep_dir, manifest_path=manifest_path)


def test_inprogress_file_rejected(tmp_path: Path) -> None:
    manifest_path, sweep_dir, captures_dir, stems = _build_synthetic_env(tmp_path)

    with pytest.raises(guard.DatasetGuardError, match="In-progress"):
        guard.validate_raw_captures(
            captures_dir,
            ["26-11_14-45-01Z_1h15m.inprogress"],
            manifest_path=manifest_path,
            verify_hashes=False,
        )

    # Even if an .inprogress sibling exists next to a valid capture stem, reject.
    (captures_dir / f"{stems[0]}.inprogress.jsonl").write_text("{}\n", encoding="utf-8")
    with pytest.raises(guard.DatasetGuardError, match="In-progress"):
        guard.validate_raw_captures(
            captures_dir, [stems[0]], manifest_path=manifest_path, verify_hashes=True
        )

    # An .inprogress file inside a sweep capture folder must reject.
    (sweep_dir / stems[0] / "partial.inprogress.jsonl").write_text("{}\n", encoding="utf-8")
    with pytest.raises(guard.DatasetGuardError, match="In-progress"):
        guard.validate_sweep_inputs(sweep_dir, manifest_path=manifest_path)


def test_unexpected_manifest_and_multiple_matches_rejected(tmp_path: Path) -> None:
    manifest_path, sweep_dir, captures_dir, stems = _build_synthetic_env(tmp_path)

    # Duplicate stem in sweep manifest
    (sweep_dir / "sweep-manifest.json").write_text(
        json.dumps({"capture_stems": stems[:-1] + [stems[0]]}), encoding="utf-8"
    )
    with pytest.raises(guard.DatasetGuardError, match="Duplicate"):
        guard.validate_sweep_inputs(sweep_dir, manifest_path=manifest_path)

    # Restore valid sweep manifest, add duplicate JSONL inside one capture sweep dir
    (sweep_dir / "sweep-manifest.json").write_text(
        json.dumps({"capture_stems": stems}), encoding="utf-8"
    )
    (sweep_dir / stems[0] / "replay_extra.jsonl").write_text("{}\n", encoding="utf-8")
    with pytest.raises(guard.DatasetGuardError, match="Expected exactly 1 replay JSONL"):
        guard.validate_sweep_inputs(sweep_dir, manifest_path=manifest_path)

    # Corrupt tracked dev manifest length (20 instead of 21)
    bad_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    bad_manifest["captures"].pop()
    manifest_path.write_text(json.dumps(bad_manifest), encoding="utf-8")
    with pytest.raises(guard.DatasetGuardError, match="exactly 21 captures"):
        guard.load_dev_manifest(manifest_path)


def test_outside_path_and_traversal_rejected(tmp_path: Path) -> None:
    manifest_path, sweep_dir, captures_dir, stems = _build_synthetic_env(tmp_path)
    outside = tmp_path / "outside.jsonl"
    outside.write_text("{}\n", encoding="utf-8")

    with pytest.raises(guard.DatasetGuardError, match="escapes base directory"):
        guard.ensure_within_dir(captures_dir, outside, must_exist=True)

    with pytest.raises(guard.DatasetGuardError, match="Path traversal"):
        guard.validate_raw_captures(
            captures_dir, ["../outside"], manifest_path=manifest_path, verify_hashes=False
        )


def test_hash_mismatch_rejected(tmp_path: Path) -> None:
    manifest_path, _, captures_dir, stems = _build_synthetic_env(tmp_path)
    (captures_dir / f"{stems[0]}.jsonl").write_text('{"tampered": true}\n', encoding="utf-8")

    with pytest.raises(guard.DatasetGuardError, match="(Byte size|SHA-256) mismatch"):
        guard.validate_raw_captures(
            captures_dir, [stems[0]], manifest_path=manifest_path, verify_hashes=True
        )


def test_valid_synthetic_and_real_development_captures(tmp_path: Path) -> None:
    manifest_path, sweep_dir, captures_dir, stems = _build_synthetic_env(tmp_path)
    v_stems, replay_paths = guard.validate_sweep_inputs(sweep_dir, manifest_path=manifest_path)
    assert v_stems == stems
    assert len(replay_paths) == 21
    raw_paths = guard.validate_raw_captures(
        captures_dir, stems, manifest_path=manifest_path, verify_hashes=True
    )
    assert len(raw_paths) == 21

    # Also verify the real 21 Development captures and sweep logs when present on disk.
    real_sweep = guard.resolve_logs_path("logs/sweeps/26-11_07-55-07Z_1runs_21caps-241w")
    real_caps = guard.resolve_logs_path("logs/captures")
    if guard.DEFAULT_MANIFEST_PATH.is_file() and real_sweep.is_dir() and real_caps.is_dir():
        real_stems, real_replays = guard.validate_sweep_inputs(real_sweep)
        assert len(real_stems) == 21
        assert len(real_replays) == 21
        real_raw = guard.validate_raw_captures(
            real_caps, real_stems, verify_hashes=True, require_complete_set=True
        )
        assert len(real_raw) == 21
