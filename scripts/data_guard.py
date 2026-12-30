#!/usr/bin/env python3
"""Fail-closed dataset validation boundary for raw, pristine, and legacy dev pools.

Prevents sealed Holdout captures (#22, #24-#26, holdout-sealed/), active
.inprogress captures, unknown stems, or out-of-directory paths from entering
offline analysis or replay scripts. Exact captures listed as `unlocked` in
`holdout_unlock_manifest.json` are retired from Holdout and accepted.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

DEFAULT_MANIFEST_PATH = Path(__file__).resolve().with_name("dev_captures_manifest.json")
HOLDOUT_UNLOCK_MANIFEST_PATH = Path(__file__).resolve().with_name("holdout_unlock_manifest.json")
EXPECTED_DEV_COUNT = 21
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
    "26-11_19-25-00Z",
    "26-11_21-05-00Z",
    "26-11_22-45-00Z",
    "holdout-sealed",
)
PRISTINE_SCHEMA_VERSION = 1
WINDOW_SPAN_MS = 300_000
SUPPORTED_WINDOW_SPANS_MS: dict[str, int] = {"5m": 300_000, "15m": 900_000}
VALID_SPAN_MS_VALUES = frozenset(SUPPORTED_WINDOW_SPANS_MS.values())
MAX_EDGE_MS = 2250
MAX_LINE_GAP_MS = 2250
_UTC_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def interval_window_ms(interval: str) -> int:
    """Return expected window span in ms for a supported interval (`5m` or `15m`)."""
    if interval not in SUPPORTED_WINDOW_SPANS_MS:
        supported = ", ".join(sorted(SUPPORTED_WINDOW_SPANS_MS))
        raise DatasetGuardError(f"Unsupported market interval {interval!r} (expected: {supported})")
    return SUPPORTED_WINDOW_SPANS_MS[interval]


def default_pool_dirs(interval: str) -> tuple[Path, Path, Path]:
    """Return `(raw_dir, quarantine_dir, pristine_dir)` relative to repo root for `interval`."""
    interval_window_ms(interval)
    if interval == "15m":
        return Path("data/raw-15m"), Path("data/quarantine-15m"), Path("data/pristine-15m")
    return Path("data/raw"), Path("data/quarantine"), Path("data/pristine")


class DatasetGuardError(ValueError):
    """Raised when dataset boundary validation fails."""


def resolve_data_path(subdir: str, *, anchor_file: str | Path | None = None) -> Path:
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


resolve_logs_path = resolve_data_path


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


@lru_cache(maxsize=1)
def _unlocked_holdout_tokens() -> tuple[frozenset[str], frozenset[str]]:
    """Return lowercased `(stems, filenames)` retired from Holdout by explicit unlock."""
    path = HOLDOUT_UNLOCK_MANIFEST_PATH
    if not path.is_file():
        return frozenset(), frozenset()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DatasetGuardError(f"Failed to read Holdout unlock manifest {path}: {exc}") from exc
    captures = data.get("captures") if isinstance(data, dict) else None
    if not isinstance(captures, list):
        raise DatasetGuardError(f"Holdout unlock manifest missing captures list: {path}")
    stems: set[str] = set()
    filenames: set[str] = set()
    for entry in captures:
        if isinstance(entry, dict) and entry.get("status") == "unlocked":
            stem = entry.get("stem")
            filename = entry.get("filename")
            if isinstance(stem, str) and stem:
                stems.add(stem.lower())
            if isinstance(filename, str) and filename:
                filenames.add(filename.lower())
    return frozenset(stems), frozenset(filenames)


def assert_not_holdout(path: Path | str) -> Path:
    """Fail closed if `path` references any sealed Holdout directory, stem, or marker."""
    p = Path(path)
    unlocked_stems, unlocked_filenames = _unlocked_holdout_tokens()
    name_lc = p.name.lower()
    stem_lc = name_lc.removesuffix(".jsonl")
    if name_lc in unlocked_filenames or stem_lc in unlocked_stems:
        return p
    raw_str = str(path)
    resolved_str = str(p.resolve(strict=False))
    haystacks = (raw_str.lower(), resolved_str.lower())
    lowered_parts = [part.lower() for part in p.parts]
    if "holdout-sealed" in lowered_parts or any("holdout-sealed" in h for h in haystacks):
        raise DatasetGuardError(f"Holdout directory explicitly rejected: {path}")
    for marker in HOLDOUT_FORBIDDEN_MARKERS:
        marker_lc = marker.lower()
        if any(marker_lc in h for h in haystacks):
            raise DatasetGuardError(f"Holdout marker {marker!r} found in path: {path}")
    forbidden_lc = {s.lower() for s in HOLDOUT_FORBIDDEN_STEMS}
    stem = p.name.removesuffix(".jsonl")
    if stem.lower() in forbidden_lc or p.stem.lower() in forbidden_lc:
        raise DatasetGuardError(f"Holdout capture stem explicitly rejected: {path}")
    return p


def _check_stem_syntax_and_holdout(
    stem: Any, forbidden_stems: set[str], forbidden_markers: tuple[str, ...]
) -> str:
    if not isinstance(stem, str) or not stem:
        raise DatasetGuardError(f"Invalid capture stem: {stem!r}")
    if "/" in stem or "\\" in stem or ".." in stem or Path(stem).name != stem:
        raise DatasetGuardError(f"Path traversal or separator in capture stem: {stem!r}")
    lowered = stem.lower()
    if ".inprogress" in lowered or "inprogress" in lowered:
        raise DatasetGuardError(f"In-progress capture stem rejected: {stem!r}")
    if lowered in {s.lower() for s in forbidden_stems}:
        raise DatasetGuardError(f"Holdout capture stem explicitly rejected: {stem!r}")
    for marker in forbidden_markers:
        if marker.lower() in lowered:
            raise DatasetGuardError(
                f"Holdout marker {marker!r} found in capture stem: {stem!r}"
            )
    return stem


def _is_valid_sha256(val: Any) -> bool:
    return (
        isinstance(val, str)
        and len(val) == 64
        and all(c in "0123456789abcdef" for c in val.lower())
    )


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


_RESERVED_SYSTEM_USERS = frozenset({"system", "local service", "network service"})


def _windows_account_exists(account_name: str) -> bool:
    """Return True if a local or domain Windows account/group resolves via `LookupAccountNameW`."""
    if os.name != "nt":
        return False
    try:
        from ctypes import wintypes

        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        lookup = advapi32.LookupAccountNameW
        lookup.argtypes = [
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.LPVOID,
            ctypes.POINTER(wintypes.DWORD),
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
            ctypes.POINTER(wintypes.DWORD),
        ]
        lookup.restype = wintypes.BOOL
        cb_sid = wintypes.DWORD(0)
        cch_domain = wintypes.DWORD(0)
        pe_use = wintypes.DWORD(0)
        ctypes.set_last_error(0)
        ok = lookup(
            None,
            account_name,
            None,
            ctypes.byref(cb_sid),
            None,
            ctypes.byref(cch_domain),
            ctypes.byref(pe_use),
        )
        # ERROR_INSUFFICIENT_BUFFER (122) confirms the account exists.
        return bool(ok) or ctypes.get_last_error() == 122
    except (OSError, AttributeError):
        return False


@lru_cache(maxsize=1)
def _windows_deny_principals() -> tuple[str, ...]:
    """Return Windows principals denied delete/write on sealed pristine pools.

    Never includes `Everyone`, `NT AUTHORITY\\SYSTEM`, service accounts, or
    `BUILTIN\\Administrators`.
    """
    principals: list[str] = ["*S-1-5-32-545"]
    username = os.environ.get("USERNAME", "").strip()
    userdomain = os.environ.get("USERDOMAIN", "").strip()
    if username and username.lower() not in _RESERVED_SYSTEM_USERS:
        principals.append(f"{userdomain}\\{username}" if userdomain else username)
    if _windows_account_exists("CodexSandboxUsers"):
        principals.append("CodexSandboxUsers")
    return tuple(dict.fromkeys(principals))


def seal_pristine_dir(pristine_dir: Path) -> None:
    """Seal a pristine directory against deleting child files while keeping temp files writable.

    Uses `(CI)(DE,DC)` only (no `(OI)`), so `.tmp`, `.manifest.lock`, and `manifest.json`
    can still be created and atomically replaced, while sealed `*_1w.jsonl` files cannot
    be unlinked via parent `FILE_DELETE_CHILD` rights.

    Note: Directory delete-protection is enforced on Windows NTFS only; POSIX
    is a no-op here (`seal_pristine_file` still applies `chmod 0o444`).
    """
    pristine_dir.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        return
    cmd = ["icacls", str(pristine_dir)]
    for principal in _windows_deny_principals():
        cmd.extend(["/deny", f"{principal}:(CI)(DE,DC)"])
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise DatasetGuardError(f"Failed to seal pristine dir {pristine_dir}: {detail}")


def seal_pristine_file(file_path: Path) -> None:
    """Seal a single pristine capture file as read-only and non-deletable (idempotent).

    On Windows NTFS, blocks delete and write rights (`DE,WD,AD,WEA,WA`) while
    preserving Read and Synchronize. On POSIX, sets mode `0o444`.
    """
    if not file_path.is_file():
        raise DatasetGuardError(f"Cannot seal missing pristine file: {file_path}")
    if (file_path.stat().st_mode & stat.S_IWRITE) != 0:
        os.chmod(file_path, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
    if os.name != "nt":
        return
    cmd = ["icacls", str(file_path)]
    for principal in _windows_deny_principals():
        cmd.extend(["/deny", f"{principal}:(DE,WD,AD,WEA,WA)"])
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise DatasetGuardError(f"Failed to seal pristine file {file_path}: {detail}")


def unseal_pristine_path(path: Path) -> None:
    """Remove pristine immutability protections for explicit operator unlock or test cleanup."""
    if os.name == "nt" and path.exists():
        cmd = ["icacls", str(path)]
        for principal in _windows_deny_principals():
            cmd.extend(["/remove:d", principal])
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            raise DatasetGuardError(f"Failed to unseal pristine path {path}: {detail}")
    if path.is_file():
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR | stat.S_IRGRP | stat.S_IROTH)


_REQUIRED_FILE_DENY_RIGHTS = frozenset({"DE", "WD", "AD", "WEA", "WA"})


def _icacls_ace_lines(target: Path, stdout: str) -> list[tuple[str, str]]:
    """Parse `(principal, perms)` tuples from `icacls <target>` stdout."""
    target_str = str(target)
    aces: list[tuple[str, str]] = []
    for idx, raw_line in enumerate(stdout.splitlines()):
        line = raw_line.rstrip()
        if not line or line.lower().startswith("successfully processed"):
            continue
        if idx == 0 and line.lower().startswith(target_str.lower() + " "):
            line = line[len(target_str) + 1 :]
        line = line.strip()
        if ":" not in line:
            continue
        principal, perms = line.rsplit(":", 1)
        aces.append((principal.strip(), perms.strip()))
    return aces


def _matches_any_deny_principal(principal: str) -> bool:
    p_lc = principal.lower()
    accepted = {"builtin\\users", "s-1-5-32-545", "*s-1-5-32-545"}
    for configured in _windows_deny_principals():
        c_lc = configured.lower()
        accepted.add(c_lc)
        if "\\" in c_lc:
            accepted.add(c_lc.split("\\", 1)[1])
    return p_lc in accepted or ("\\" in p_lc and p_lc.split("\\", 1)[1] in accepted)


def is_pristine_file_sealed(file_path: Path) -> bool:
    """Return True if `file_path` is read-only and (on Windows) carries Deny `DE,WD,AD,WEA,WA`."""
    if not file_path.is_file():
        return False
    if (file_path.stat().st_mode & stat.S_IWRITE) != 0:
        return False
    if os.name != "nt":
        return True
    proc = subprocess.run(
        ["icacls", str(file_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return False
    for principal, perms in _icacls_ace_lines(file_path, proc.stdout):
        if not _matches_any_deny_principal(principal):
            continue
        tokens = [t.upper() for t in re.findall(r"\(([^)]+)\)", perms)]
        if "DENY" not in tokens:
            continue
        rights: set[str] = set()
        for tok in tokens:
            if tok != "DENY":
                rights.update(part.strip() for part in tok.split(","))
        if _REQUIRED_FILE_DENY_RIGHTS.issubset(rights):
            return True
    return False


def load_pristine_manifest(
    manifest_path: Path | None = None,
    *,
    expected_span_ms: int | None = None,
) -> dict[str, Any]:
    """Load and validate a pristine `manifest.json`."""
    if expected_span_ms is not None and (
        isinstance(expected_span_ms, bool) or expected_span_ms not in VALID_SPAN_MS_VALUES
    ):
        raise DatasetGuardError(f"Unsupported expected_span_ms: {expected_span_ms!r}")
    if manifest_path is None:
        manifest_path = resolve_data_path("data/pristine") / "manifest.json"
    assert_not_holdout(manifest_path)
    if not manifest_path.is_file():
        raise DatasetGuardError(f"Pristine manifest missing: {manifest_path}")
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DatasetGuardError(f"Failed to read pristine manifest {manifest_path}: {exc}") from exc

    if not isinstance(data, dict):
        raise DatasetGuardError("Pristine manifest root must be a JSON object")
    if data.get("schema_version") != PRISTINE_SCHEMA_VERSION:
        raise DatasetGuardError(
            f"Unsupported pristine manifest schema_version: {data.get('schema_version')!r}"
        )
    if not isinstance(data.get("updated_utc"), str) or not data["updated_utc"]:
        raise DatasetGuardError("Pristine manifest missing updated_utc")

    manifest_span_ms = data.get("window_span_ms")
    if manifest_span_ms is not None and (
        isinstance(manifest_span_ms, bool)
        or not isinstance(manifest_span_ms, int)
        or manifest_span_ms not in VALID_SPAN_MS_VALUES
    ):
        raise DatasetGuardError(
            f"Unsupported pristine manifest window_span_ms: {manifest_span_ms!r}"
        )
    if expected_span_ms is not None:
        if manifest_span_ms is not None and manifest_span_ms != expected_span_ms:
            raise DatasetGuardError(
                f"Pristine manifest window_span_ms {manifest_span_ms} != expected {expected_span_ms}"
            )
        target_span_ms = expected_span_ms
    elif manifest_span_ms is not None:
        target_span_ms = manifest_span_ms
    else:
        target_span_ms = WINDOW_SPAN_MS

    windows_by_slug = data.get("windows_by_slug")
    if not isinstance(windows_by_slug, dict):
        raise DatasetGuardError("Pristine manifest windows_by_slug must be a JSON object")

    window_count = data.get("window_count")
    if not isinstance(window_count, int) or window_count != len(windows_by_slug):
        raise DatasetGuardError(
            f"Pristine manifest window_count mismatch: {window_count!r} != {len(windows_by_slug)}"
        )

    forbidden_stems = set(HOLDOUT_FORBIDDEN_STEMS)
    for key, entry in windows_by_slug.items():
        if not isinstance(entry, dict):
            raise DatasetGuardError(f"Pristine entry for {key!r} must be an object")
        slug = _check_stem_syntax_and_holdout(
            entry.get("slug"), forbidden_stems, HOLDOUT_FORBIDDEN_MARKERS
        )
        if slug != key:
            raise DatasetGuardError(f"Pristine entry key {key!r} != slug {slug!r}")

        utc_date = entry.get("utc_date")
        if not isinstance(utc_date, str) or not _UTC_DATE_RE.match(utc_date):
            raise DatasetGuardError(f"Invalid utc_date for {slug}: {utc_date!r}")

        expected_filename = f"{utc_date}_{slug}_1w.jsonl"
        filename = entry.get("filename")
        if filename != expected_filename:
            raise DatasetGuardError(
                f"Filename mismatch for {slug}: {filename!r} != {expected_filename!r}"
            )
        assert_not_holdout(filename)

        start_ts = entry.get("start_ts_ms")
        expiry_ts = entry.get("expiry_ts_ms")
        if (
            not isinstance(start_ts, int)
            or not isinstance(expiry_ts, int)
            or expiry_ts - start_ts != target_span_ms
        ):
            raise DatasetGuardError(
                f"Invalid window span timestamps for {slug}: {start_ts!r}..{expiry_ts!r}"
            )

        byte_size = entry.get("byte_size")
        if not isinstance(byte_size, int) or byte_size <= 0:
            raise DatasetGuardError(f"Invalid byte_size for {slug}: {byte_size!r}")

        sha256 = entry.get("sha256")
        if not _is_valid_sha256(sha256):
            raise DatasetGuardError(f"Invalid sha256 for {slug}: {sha256!r}")

        src_cap = entry.get("source_capture_id")
        if not isinstance(src_cap, str) or not src_cap:
            raise DatasetGuardError(f"Missing source_capture_id for {slug}")
        assert_not_holdout(src_cap)

        src_wi = entry.get("source_window_index")
        if not isinstance(src_wi, int) or src_wi < 1:
            raise DatasetGuardError(f"Invalid source_window_index for {slug}: {src_wi!r}")

        if not isinstance(entry.get("source_origin"), str) or not entry["source_origin"]:
            raise DatasetGuardError(f"Missing source_origin for {slug}")
        if not isinstance(entry.get("exported_utc"), str) or not entry["exported_utc"]:
            raise DatasetGuardError(f"Missing exported_utc for {slug}")

        gate = entry.get("gate")
        if not isinstance(gate, dict):
            raise DatasetGuardError(f"Missing gate summary for {slug}")
        if gate.get("span_ms") != target_span_ms:
            raise DatasetGuardError(f"Invalid gate span_ms for {slug}: {gate.get('span_ms')!r}")
        if gate.get("out_of_order") != 0 or gate.get("partial_lines") != 0:
            raise DatasetGuardError(
                f"Pristine gate requires out_of_order==0 and partial_lines==0 for {slug}"
            )
        for edge_key in ("head_ms", "tail_ms"):
            edge_val = gate.get(edge_key)
            if not isinstance(edge_val, int) or edge_val < 0 or edge_val > MAX_EDGE_MS:
                raise DatasetGuardError(f"Invalid gate {edge_key} for {slug}: {edge_val!r}")
        line_gap = gate.get("max_line_gap_ms")
        if not isinstance(line_gap, int) or line_gap < 0 or line_gap > MAX_LINE_GAP_MS:
            raise DatasetGuardError(f"Invalid gate max_line_gap_ms for {slug}: {line_gap!r}")
        silence = gate.get("max_book_silence_ms")
        if not isinstance(silence, int) or silence < 0:
            raise DatasetGuardError(
                f"Invalid gate max_book_silence_ms for {slug}: {silence!r}"
            )
        if not isinstance(gate.get("warn"), list):
            raise DatasetGuardError(f"Invalid gate warn list for {slug}")

    return data


def validate_pristine_pool(
    pristine_dir: Path | str | None = None,
    *,
    verify_hashes: bool = True,
    expected_span_ms: int | None = None,
) -> dict[str, Path]:
    """Validate every file in a pristine pool against `manifest.json`."""
    root = (
        Path(pristine_dir)
        if pristine_dir is not None
        else resolve_data_path("data/pristine")
    )
    assert_not_holdout(root)
    if not root.is_dir():
        raise DatasetGuardError(f"Pristine directory does not exist: {root}")
    resolved_root = root.resolve(strict=True)

    manifest = load_pristine_manifest(
        resolved_root / "manifest.json",
        expected_span_ms=expected_span_ms,
    )
    windows_by_slug: dict[str, dict[str, Any]] = manifest["windows_by_slug"]
    expected_filenames = {entry["filename"]: slug for slug, entry in windows_by_slug.items()}

    for entry in sorted(os.scandir(resolved_root), key=lambda e: e.name):
        assert_not_holdout(entry.name)
        lowered = entry.name.lower()
        if ".inprogress" in lowered:
            raise DatasetGuardError(
                f"In-progress artifact present in pristine dir {resolved_root}: {entry.name}"
            )
        if entry.name.endswith(".jsonl") and entry.name not in expected_filenames:
            raise DatasetGuardError(
                f"Unregistered JSONL file in pristine dir {resolved_root}: {entry.name}"
            )

    validated: dict[str, Path] = {}
    for slug in sorted(windows_by_slug):
        meta = windows_by_slug[slug]
        candidate = resolved_root / meta["filename"]
        if not candidate.is_file():
            raise DatasetGuardError(f"Pristine window missing or not a regular file: {candidate}")
        path = ensure_within_dir(resolved_root, candidate, must_exist=True)
        if not path.is_file():
            raise DatasetGuardError(f"Pristine window is not a regular file: {path}")
        if verify_hashes:
            actual_size = path.stat().st_size
            if actual_size != meta["byte_size"]:
                raise DatasetGuardError(
                    f"Byte size mismatch for {slug}: actual={actual_size} != manifest={meta['byte_size']}"
                )
            actual_sha = _sha256_file(path)
            if actual_sha != meta["sha256"].lower():
                raise DatasetGuardError(
                    f"SHA-256 mismatch for {slug}: actual={actual_sha} != manifest={meta['sha256']}"
                )
        validated[slug] = path

    return validated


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
        if not _is_valid_sha256(sha256):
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


def validate_raw_captures(
    captures_dir: Path | str,
    stems: Sequence[str],
    *,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    verify_hashes: bool = True,
    require_complete_set: bool = False,
) -> dict[str, Path]:
    """Validate requested raw capture paths against the 21-capture Development manifest."""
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


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Validate pristine and dev dataset boundaries.")
    ap.add_argument("--verify-pristine", action="store_true", help="Verify pristine pool against manifest.json.")
    ap.add_argument("--pristine-dir", type=Path, default=None, help="Override pristine directory.")
    ap.add_argument(
        "--interval",
        choices=tuple(SUPPORTED_WINDOW_SPANS_MS),
        default=None,
        help="Expected market interval (`5m` or `15m`) when verifying a pristine pool.",
    )
    ap.add_argument("--no-verify-hashes", action="store_true", help="Skip SHA-256 verification.")
    ap.add_argument("--check-path", type=str, default=None, help="Verify a path is not sealed Holdout or .inprogress.")
    args = ap.parse_args(argv)

    if not args.verify_pristine and not args.check_path:
        ap.error("Specify --verify-pristine or --check-path")

    try:
        if args.check_path:
            p = assert_not_holdout(args.check_path)
            if ".inprogress" in p.name.lower():
                raise DatasetGuardError(f"In-progress path rejected: {args.check_path}")
            print(f"[guard] OK: {args.check_path}")
        if args.verify_pristine:
            expected_span_ms = (
                interval_window_ms(args.interval) if args.interval is not None else None
            )
            pristine_dir = args.pristine_dir
            if pristine_dir is None and args.interval is not None:
                _, _, default_pristine = default_pool_dirs(args.interval)
                pristine_dir = resolve_data_path(default_pristine.as_posix())
            validated = validate_pristine_pool(
                pristine_dir,
                verify_hashes=not args.no_verify_hashes,
                expected_span_ms=expected_span_ms,
            )
            print(f"[guard] pristine pool OK: {len(validated)} windows verified")
            print(
                "[guard] deeper check: python scripts/data_verify_gates.py "
                "recomputes the six gate values from the tapes"
            )
    except DatasetGuardError as exc:
        print(f"[guard] ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
