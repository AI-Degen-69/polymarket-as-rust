#!/usr/bin/env python3
"""Fail-closed Development dataset validation boundary.

Prevents Holdout Capture #22, active .inprogress captures, unknown stems,
or out-of-directory paths from entering offline analysis or replay scripts.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any, Sequence

DEFAULT_MANIFEST_PATH = Path(__file__).resolve().with_name("dev_captures_manifest.json")
EXPECTED_DEV_COUNT = 21
HOLDOUT_FORBIDDEN_STEMS = frozenset({"26-11_07-40-00Z_1h15m_15w"})
HOLDOUT_FORBIDDEN_MARKERS = ("07-40-00Z",)


class DatasetGuardError(ValueError):
    """Raised when dataset boundary validation fails."""


def resolve_logs_path(subdir: str, *, anchor_file: str | Path | None = None) -> Path:
    """Resolve <repo-root>/<subdir>, falling back to the main checkout of a worktree."""
    here = (
        Path(anchor_file).resolve().parent
        if anchor_file is not None
        else Path(__file__).resolve().parent
    )
    repo_local = here.parent
    local = repo_local / subdir
    if local.is_dir():
        return local
    try:
        common = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=str(here),
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return local
    if not common:
        return local
    return Path(common).resolve().parent / subdir


def ensure_within_dir(base_dir: Path, target: Path, *, must_exist: bool = False) -> Path:
    """Verify that `target` resolves strictly inside `base_dir`."""
    resolved_base = base_dir.resolve(strict=False)
    resolved_target = target.resolve(strict=must_exist)
    try:
        rel = resolved_target.relative_to(resolved_base)
    except ValueError as exc:
        raise DatasetGuardError(
            f"Path {target} (resolved: {resolved_target}) escapes base directory {resolved_base}"
        ) from exc
    if str(rel) in ("", "."):
        raise DatasetGuardError(
            f"Path {target} resolves to the base directory itself: {resolved_base}"
        )
    return resolved_target


def _check_stem_syntax_and_holdout(stem: Any, forbidden_stems: set[str], forbidden_markers: tuple[str, ...]) -> str:
    if not isinstance(stem, str) or not stem:
        raise DatasetGuardError(f"Invalid capture stem: {stem!r}")
    if "/" in stem or "\\" in stem or ".." in stem or Path(stem).name != stem:
        raise DatasetGuardError(f"Path traversal or separator in capture stem: {stem!r}")
    lowered = stem.lower()
    if ".inprogress" in lowered or "inprogress" in lowered:
        raise DatasetGuardError(f"In-progress capture stem rejected: {stem!r}")
    if stem in forbidden_stems:
        raise DatasetGuardError(f"Holdout capture stem explicitly rejected: {stem!r}")
    for marker in forbidden_markers:
        if marker in stem:
            raise DatasetGuardError(
                f"Holdout marker {marker!r} found in capture stem: {stem!r}"
            )
    return stem


def load_dev_manifest(manifest_path: Path = DEFAULT_MANIFEST_PATH) -> dict[str, Any]:
    """Load and self-validate the tracked 21-capture Development manifest."""
    if not manifest_path.is_file():
        raise DatasetGuardError(f"Development manifest missing: {manifest_path}")
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DatasetGuardError(f"Failed to read Development manifest {manifest_path}: {exc}") from exc

    if not isinstance(data, dict):
        raise DatasetGuardError("Development manifest root must be a JSON object")

    captures = data.get("captures")
    if not isinstance(captures, list) or len(captures) != EXPECTED_DEV_COUNT:
        raise DatasetGuardError(
            f"Development manifest must contain exactly {EXPECTED_DEV_COUNT} captures, "
            f"found {len(captures) if isinstance(captures, list) else type(captures).__name__}"
        )

    forbidden_stems = set(HOLDOUT_FORBIDDEN_STEMS) | set(data.get("holdout_forbidden_stems", []))
    forbidden_markers = tuple(
        dict.fromkeys(list(HOLDOUT_FORBIDDEN_MARKERS) + list(data.get("holdout_forbidden_markers", [])))
    )

    seen_stems: set[str] = set()
    by_stem: dict[str, dict[str, Any]] = {}
    for entry in captures:
        if not isinstance(entry, dict):
            raise DatasetGuardError(f"Manifest entry must be a dict, got {type(entry).__name__}")
        stem = _check_stem_syntax_and_holdout(
            entry.get("stem"), forbidden_stems, forbidden_markers
        )
        if stem in seen_stems:
            raise DatasetGuardError(f"Duplicate stem in Development manifest: {stem}")
        seen_stems.add(stem)

        expected_filename = f"{stem}.jsonl"
        if entry.get("filename") != expected_filename:
            raise DatasetGuardError(
                f"Manifest filename mismatch for {stem}: {entry.get('filename')!r} != {expected_filename!r}"
            )
        byte_size = entry.get("byte_size")
        if not isinstance(byte_size, int) or byte_size <= 0:
            raise DatasetGuardError(f"Invalid byte_size for {stem}: {byte_size!r}")
        sha256 = entry.get("sha256")
        if (
            not isinstance(sha256, str)
            or len(sha256) != 64
            or any(c not in "0123456789abcdef" for c in sha256.lower())
        ):
            raise DatasetGuardError(f"Invalid sha256 hex digest for {stem}: {sha256!r}")

        by_stem[stem] = {
            "index": entry.get("index"),
            "stem": stem,
            "filename": expected_filename,
            "byte_size": byte_size,
            "sha256": sha256.lower(),
        }

    return {
        "dataset": data.get("dataset"),
        "forbidden_stems": forbidden_stems,
        "forbidden_markers": forbidden_markers,
        "stems": [c["stem"] for c in captures],
        "by_stem": by_stem,
    }


def validate_stem_list(
    stems: Sequence[str],
    *,
    manifest: dict[str, Any] | None = None,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    require_complete_set: bool = False,
) -> list[str]:
    """Fail-closed validation of a requested list of capture stems."""
    if manifest is None:
        manifest = load_dev_manifest(manifest_path)

    if not isinstance(stems, (list, tuple)) or len(stems) == 0:
        raise DatasetGuardError("Capture stem list must be a non-empty sequence")

    forbidden_stems: set[str] = manifest["forbidden_stems"]
    forbidden_markers: tuple[str, ...] = manifest["forbidden_markers"]
    allowed_stems: dict[str, dict[str, Any]] = manifest["by_stem"]

    validated: list[str] = []
    seen: set[str] = set()
    for raw_stem in stems:
        stem = _check_stem_syntax_and_holdout(raw_stem, forbidden_stems, forbidden_markers)
        if stem in seen:
            raise DatasetGuardError(f"Duplicate capture stem in input list: {stem}")
        if stem not in allowed_stems:
            raise DatasetGuardError(
                f"Unknown capture stem not in trusted 21-capture Development manifest: {stem}"
            )
        seen.add(stem)
        validated.append(stem)

    if require_complete_set:
        expected = set(allowed_stems.keys())
        if seen != expected:
            missing = sorted(expected - seen)
            extra = sorted(seen - expected)
            raise DatasetGuardError(
                f"Incomplete Development capture set (missing={missing}, extra={extra})"
            )

    return validated


def validate_sweep_inputs(
    sweep_dir: Path | str,
    *,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    require_complete_set: bool = True,
) -> tuple[list[str], dict[str, Path]]:
    """Validate sweep-manifest.json and per-capture replay JSONL files before opening logs."""
    sweep_root = Path(sweep_dir)
    if not sweep_root.is_dir():
        raise DatasetGuardError(f"Sweep directory does not exist: {sweep_root}")
    resolved_sweep = sweep_root.resolve(strict=True)

    manifest = load_dev_manifest(manifest_path)
    sweep_manifest_path = ensure_within_dir(
        resolved_sweep, resolved_sweep / "sweep-manifest.json", must_exist=True
    )
    if not sweep_manifest_path.is_file():
        raise DatasetGuardError(f"Missing sweep-manifest.json in {resolved_sweep}")

    try:
        sweep_manifest = json.loads(sweep_manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DatasetGuardError(f"Failed to read {sweep_manifest_path}: {exc}") from exc

    raw_stems = sweep_manifest.get("capture_stems")
    stems = validate_stem_list(
        raw_stems, manifest=manifest, require_complete_set=require_complete_set
    )

    forbidden_markers: tuple[str, ...] = manifest["forbidden_markers"]
    replay_paths: dict[str, Path] = {}

    for stem in stems:
        cap_dir = ensure_within_dir(resolved_sweep, resolved_sweep / stem, must_exist=True)
        if not cap_dir.is_dir():
            raise DatasetGuardError(f"Capture sweep directory missing: {cap_dir}")

        entries = sorted(os.scandir(cap_dir), key=lambda e: e.name)
        for entry in entries:
            lowered = entry.name.lower()
            if ".inprogress" in lowered:
                raise DatasetGuardError(
                    f"In-progress artifact present inside sweep dir {cap_dir}: {entry.name}"
                )
            for marker in forbidden_markers:
                if marker in entry.name:
                    raise DatasetGuardError(
                        f"Holdout marker {marker!r} present inside sweep dir {cap_dir}: {entry.name}"
                    )

        jsonl_entries = [e for e in entries if e.name.endswith(".jsonl")]
        if len(jsonl_entries) != 1:
            raise DatasetGuardError(
                f"Expected exactly 1 replay JSONL in {cap_dir}, found {[e.name for e in jsonl_entries]}"
            )

        target_path = ensure_within_dir(
            cap_dir, Path(jsonl_entries[0].path), must_exist=True
        )
        ensure_within_dir(resolved_sweep, target_path, must_exist=True)
        if not target_path.is_file():
            raise DatasetGuardError(f"Replay path is not a regular file: {target_path}")
        replay_paths[stem] = target_path

    return stems, replay_paths


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def validate_raw_captures(
    captures_dir: Path | str,
    stems: Sequence[str],
    *,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    verify_hashes: bool = True,
    require_complete_set: bool = False,
) -> dict[str, Path]:
    """Validate requested raw capture paths against the 21-capture Development manifest.

    Never opens, reads, or hashes any file outside the validated allowlist.
    """
    cap_root = Path(captures_dir)
    if not cap_root.is_dir():
        raise DatasetGuardError(f"Captures directory does not exist: {cap_root}")
    resolved_cap_root = cap_root.resolve(strict=True)

    manifest = load_dev_manifest(manifest_path)
    validated_stems = validate_stem_list(
        stems, manifest=manifest, require_complete_set=require_complete_set
    )

    dir_names = sorted(os.listdir(resolved_cap_root))
    by_stem_meta = manifest["by_stem"]
    validated_paths: dict[str, Path] = {}

    for stem in validated_stems:
        expected_name = f"{stem}.jsonl"
        # Filename-only collision check for this stem (never opens non-allowlisted files).
        stem_matches = [
            name
            for name in dir_names
            if name == expected_name
            or name.startswith(f"{stem}.")
            or (name.startswith(stem) and name.endswith(".jsonl"))
        ]
        for name in stem_matches:
            if ".inprogress" in name.lower():
                raise DatasetGuardError(
                    f"In-progress match found for stem {stem} in {resolved_cap_root}: {name}"
                )
        if stem_matches != [expected_name]:
            raise DatasetGuardError(
                f"Expected unique capture file {expected_name!r} for stem {stem}, found {stem_matches}"
            )

        cap_path = ensure_within_dir(
            resolved_cap_root, resolved_cap_root / expected_name, must_exist=True
        )
        if not cap_path.is_file():
            raise DatasetGuardError(f"Capture path is not a regular file: {cap_path}")

        if verify_hashes:
            meta = by_stem_meta[stem]
            actual_size = cap_path.stat().st_size
            if actual_size != meta["byte_size"]:
                raise DatasetGuardError(
                    f"Byte size mismatch for {stem}: actual={actual_size} != manifest={meta['byte_size']}"
                )
            actual_sha = _sha256_file(cap_path)
            if actual_sha != meta["sha256"]:
                raise DatasetGuardError(
                    f"SHA-256 mismatch for {stem}: actual={actual_sha} != manifest={meta['sha256']}"
                )

        validated_paths[stem] = cap_path

    return validated_paths
