#!/usr/bin/env python3
"""Pre-registration copy contract.

A frozen pre-registration quotes an arm's flag string by hand. This module owns
the mapping from document to arm, so the drift guard is one declared table and a
new pre-registration costs one row instead of a new test body.

The runner's arms stay the source of truth. Nothing here writes a document.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_EXPERIMENTS = REPO_ROOT / "docs" / "experiments"

_SELECTED_SURVIVOR_ARM = re.compile(r"Selected Survivor \(`([A-Za-z0-9_.-]+)`\)")
_FLAG_CHUNK = re.compile(r"`(--[^`]*)`")


@dataclass(frozen=True)
class PreregCopy:
    """One hand-copied flag string in a frozen pre-registration.

    `marker` is the text that identifies the line. `arm=None` reads the arm name
    from that line. Otherwise `arm` labels the copy and `extras` are the flags
    the document appends to the control string on that line.
    """

    document: str
    marker: str
    arm: str | None = None
    extras: tuple[str, ...] = ()


COPIES: tuple[PreregCopy, ...] = (
    PreregCopy("track1-dec07-oos-prereg.md", "Selected Survivor"),
    PreregCopy("dust-tolerance-and-leg1-cap-ablation.md", "**Baseline:**", "arm0_control"),
    PreregCopy("dust-tolerance-and-leg1-cap-ablation.md", "Extra CLI Flags", "arm0_control"),
    PreregCopy("leg1-constant-notional-sizing-prereg.md", "**Baseline:**", "arm0_control"),
    PreregCopy("mep045-track1-oos-prereg.md", "**Control Benchmark", "arm0_control"),
    PreregCopy(
        "mep045-track1-oos-prereg.md",
        "**Frozen Candidate",
        "mep_045",
        ("--max-entry-price", "0.45"),
    ),
)


def flag_tokens(line: str) -> tuple[str, ...]:
    """Flatten every backticked command-line flag chunk on one document line."""
    tokens: list[str] = []
    for chunk in _FLAG_CHUNK.findall(line):
        tokens.extend(chunk.split())
    return tuple(tokens)


def flag_pairs(tokens: Sequence[str]) -> dict[str, str]:
    """Pair flag names with their values. Order does not matter, values do."""
    if len(tokens) % 2:
        raise ValueError(f"unpaired flag/value tokens: {tokens}")
    return dict(zip(tokens[0::2], tokens[1::2]))


def find_line(copy: PreregCopy, base: Path = DOCS_EXPERIMENTS) -> str | None:
    """Return the first line of `copy.document` that carries `copy.marker`."""
    path = base / copy.document
    for line in path.read_text(encoding="utf-8").splitlines():
        if copy.marker in line:
            return line
    return None


def audit_copy(
    copy: PreregCopy,
    arms: Mapping[str, Sequence[str]],
    control_flags: Sequence[str],
    base: Path = DOCS_EXPERIMENTS,
) -> list[str]:
    """Return every way one copied flag string disagrees with its arm."""
    line = find_line(copy, base)
    if line is None:
        return [f"no {copy.marker!r} line in docs/experiments/{copy.document}"]

    problems: list[str] = []
    arm = copy.arm
    if arm is None:
        match = _SELECTED_SURVIVOR_ARM.search(line)
        if match is None:
            return [f"no arm name in {copy.marker!r} line of {copy.document}: {line!r}"]
        arm = match.group(1)
        if arm not in arms:
            return [f"{copy.document} names unknown arm {arm!r}"]
        expected = tuple(arms[arm])
        if expected != tuple(control_flags):
            problems.append(f"ARMS[{arm!r}] no longer equals CONTROL_FLAGS")
    else:
        expected = tuple(control_flags) + copy.extras
        if arm in arms and tuple(arms[arm]) != expected:
            problems.append(f"ARMS[{arm!r}] no longer equals CONTROL_FLAGS + {copy.extras}")

    tokens = flag_tokens(line)
    try:
        got = flag_pairs(tokens)
        want = flag_pairs(expected)
    except ValueError as exc:
        return [f"docs/experiments/{copy.document}: {exc}"]

    if got != want:
        problems.append(
            f"docs/experiments/{copy.document} drifted from {arm}: doc={got} expected={want}"
        )
    elif len(tokens) != len(expected):
        problems.append(
            f"duplicate or missing flag tokens in docs/experiments/{copy.document}: "
            f"doc={tokens} expected={expected}"
        )
    return problems
