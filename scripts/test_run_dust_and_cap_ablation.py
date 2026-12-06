#!/usr/bin/env python3
"""Unit tests for scripts/run_dust_and_cap_ablation.py."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import run_dust_and_cap_ablation as mod

DOCS_EXPERIMENTS = mod.REPO_ROOT / "docs" / "experiments"
TRACK1_PREREG_DOC = DOCS_EXPERIMENTS / "track1-dec07-oos-prereg.md"


def _flag_tokens_in_line(line: str) -> tuple[str, ...]:
    """Flatten every backticked command-line flag chunk on one document line."""
    tokens: list[str] = []
    for chunk in re.findall(r"`(--[^`]*)`", line):
        tokens.extend(chunk.split())
    return tuple(tokens)


def _prereg_arm_and_flag_tokens() -> tuple[str, tuple[str, ...]]:
    """Read the arm name and copied flag string from the Track 1 pre-registration."""
    text = TRACK1_PREREG_DOC.read_text(encoding="utf-8")
    line = next((ln for ln in text.splitlines() if "Selected Survivor" in ln), None)
    assert line is not None, f"no 'Selected Survivor' line in {TRACK1_PREREG_DOC.name}"
    arm_match = re.search(r"Selected Survivor \(`([A-Za-z0-9_.-]+)`\)", line)
    assert arm_match is not None, f"no arm name in pre-registration line: {line!r}"
    return arm_match.group(1), _flag_tokens_in_line(line)


def _flag_pairs(tokens: tuple[str, ...]) -> dict[str, str]:
    assert len(tokens) % 2 == 0, f"unpaired flag/value tokens: {tokens}"
    return dict(zip(tokens[0::2], tokens[1::2]))


def _win(
    slug: str,
    net: int,
    merge: int = 200_000,
    stranded: int = 0,
    dust: int = 100_000,
    fees: int = 0,
    mo1s: float = -1.0,
) -> mod.WindowRecord:
    return mod.WindowRecord(
        market_slug=slug,
        net_pnl_micro=net,
        realized_pnl_micro=net,
        settled_net_pnl_micro=net,
        merge_gain_micro=merge,
        fees_paid_micro=fees,
        residual_dust_shares_micro=dust,
        residual_stranded_shares_micro=stranded,
        expiry_drag_micro=max(0, merge - net),
        markout_1s_bps=mo1s,
        markout_1s_samples=10,
        complete=True,
    )


def test_build_replay_command_arm_flags(tmp_path: Path) -> None:
    cmd = mod.build_replay_command(
        Path("poly-as.exe"),
        Path("cap.jsonl"),
        tmp_path / "out.jsonl",
        "arm_ab_combined",
    )
    assert "--exp-entry-toxic-flat-tol-micro" in cmd
    assert "1000000" in cmd
    assert "--exp-leg1-max-notional-micro" in cmd
    assert "8000000" in cmd


def test_track1_prereg_flags_match_control_arm() -> None:
    arm, doc_tokens = _prereg_arm_and_flag_tokens()
    assert arm in mod.ARMS, f"pre-registration names unknown arm {arm!r}"
    arm_tokens = mod.ARMS[arm]
    assert _flag_pairs(doc_tokens) == _flag_pairs(arm_tokens), (
        "docs/experiments/track1-dec07-oos-prereg.md drifted from "
        f"ARMS[{arm!r}]: doc={_flag_pairs(doc_tokens)} script={_flag_pairs(arm_tokens)}"
    )
    assert len(doc_tokens) == len(arm_tokens), (
        f"duplicate or missing flag tokens: doc={doc_tokens} script={arm_tokens}"
    )
    assert arm_tokens == mod.CONTROL_FLAGS, (
        f"ARMS[{arm!r}] no longer equals CONTROL_FLAGS"
    )


# Every hand-copied copy of the control flag string in a frozen pre-registration.
# Each entry: (document, line marker, flags appended to CONTROL_FLAGS on that line).
_CONTROL_FLAG_COPIES = (
    ("dust-tolerance-and-leg1-cap-ablation.md", "**Baseline:**", ()),
    ("dust-tolerance-and-leg1-cap-ablation.md", "Extra CLI Flags", ()),
    ("leg1-constant-notional-sizing-prereg.md", "**Baseline:**", ()),
    ("mep045-track1-oos-prereg.md", "**Control Benchmark", ()),
    (
        "mep045-track1-oos-prereg.md",
        "**Frozen Candidate",
        ("--max-entry-price", "0.45"),
    ),
)


@pytest.mark.parametrize(("doc_name", "marker", "extras"), _CONTROL_FLAG_COPIES)
def test_prereg_control_flag_copies_match_control_flags(
    doc_name: str, marker: str, extras: tuple[str, ...]
) -> None:
    doc = DOCS_EXPERIMENTS / doc_name
    line = next(
        (ln for ln in doc.read_text(encoding="utf-8").splitlines() if marker in ln), None
    )
    assert line is not None, f"no {marker!r} line in docs/experiments/{doc_name}"
    doc_tokens = _flag_tokens_in_line(line)
    expected = mod.CONTROL_FLAGS + tuple(extras)
    assert _flag_pairs(doc_tokens) == _flag_pairs(expected), (
        f"docs/experiments/{doc_name} drifted from CONTROL_FLAGS: "
        f"doc={_flag_pairs(doc_tokens)} script={_flag_pairs(expected)}"
    )
    assert len(doc_tokens) == len(expected), (
        f"duplicate or missing flag tokens in docs/experiments/{doc_name}: "
        f"doc={doc_tokens} script={expected}"
    )


def test_notional_cap_arms_and_stage_lists_are_isolated() -> None:
    for arm, cap_micro in (
        ("arm_a_cap_10usd", "10000000"),
        ("arm_b_cap_12usd", "12000000"),
    ):
        assert mod.ARMS[arm][: len(mod.CONTROL_FLAGS)] == mod.CONTROL_FLAGS
        assert mod.ARMS[arm][-1] == cap_micro
        assert arm in mod.STAGE1_NOTIONAL_CAP_ARMS
        # stage1-all must not pick up the new arms.
        assert arm not in mod.STAGE1_ALL_ARMS

    assert mod.STAGE1_NOTIONAL_CAP_ARMS[0] == "arm0_control"
    assert mod.STAGE1_ALL_ARMS == (
        "arm0_control",
        "arm_a_dust_1sh",
        "arm_b_cap_8usd",
        "arm_ab_combined",
    )


def test_stage1_notional_cap_dry_run_is_offline(tmp_path: Path, monkeypatch, capsys) -> None:
    seen: dict[str, object] = {}

    def fake_nov(allowed_dates):
        seen["nov_dates"] = allowed_dates
        return [
            mod.ReplayTarget("n1", "2026-11-30", Path("n1.jsonl")),
            mod.ReplayTarget("n2", "2026-11-29", Path("n2.jsonl")),
        ]

    def fake_dev():
        return [mod.ReplayTarget("d1", "dev21", Path("d1.jsonl"))]

    monkeypatch.setattr(mod, "load_pristine_targets", fake_nov)
    monkeypatch.setattr(mod, "load_dev21_targets", fake_dev)

    rc = mod.main(["--stage", "stage1-notional-cap", "--dry-run", "--out-root", str(tmp_path)])
    assert rc == 0
    assert seen["nov_dates"] == mod.NOV_DATES
    out = capsys.readouterr().out
    assert "stage1-notional-cap nov28-30=2w dev21=1 captures" in out
    assert "dec01_02_loaded=0" in out
    assert not (tmp_path / "stage1_summary.json").exists()


def test_firewall_rejects_sealed_and_holdout_and_boundary_leak(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="holdout"):
        mod.assert_path_allowed(Path("data/holdout-sealed/cap.jsonl"))
    with pytest.raises(ValueError, match="2026-12-03"):
        mod.assert_path_allowed(Path("data/pristine/a.jsonl"), "2026-12-03")

    manifest_path = tmp_path / "manifest.json"
    def _entry(slug: str, utc_date: str) -> dict[str, object]:
        return {
            "slug": slug,
            "filename": f"{utc_date}_{slug}_1w.jsonl",
            "utc_date": utc_date,
            "start_ts_ms": 1_796_000_000_000,
            "expiry_ts_ms": 1_796_000_300_000,
            "byte_size": 1024,
            "sha256": "a" * 64,
            "source_capture_id": "28-11_04-22-10Z_1h17m51s_15w",
            "source_window_index": 1,
            "source_origin": "forward-campaign-fwd-20261128-cand_b_v1",
            "exported_utc": "2026-12-03T00:00:00Z",
            "gate": {
                "span_ms": 300_000,
                "head_ms": 200,
                "tail_ms": 100,
                "max_line_gap_ms": 400,
                "max_book_silence_ms": 2000,
                "out_of_order": 0,
                "partial_lines": 0,
                "warn": [],
            },
        }

    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_utc": "2026-12-03T00:00:00Z",
                "window_count": 3,
                "windows_by_slug": {
                    "btc-updown-5m-1796000000": _entry("btc-updown-5m-1796000000", "2026-11-30"),
                    "btc-updown-5m-1796000300": _entry("btc-updown-5m-1796000300", "2026-12-01"),
                    "btc-updown-5m-1796000600": _entry("btc-updown-5m-1796000600", "2026-12-03"),
                },
            }
        ),
        encoding="utf-8",
    )
    csv_path = tmp_path / "windows_paired.csv"
    csv_path.write_text(
        "market_slug,utc_date,used_in_verdict\n"
        "btc-updown-5m-1796000000,2026-11-30,true\n"
        "btc-updown-5m-1796000300,2026-11-30,true\n",
        encoding="utf-8",
    )
    targets = mod.load_pristine_targets(mod.NOV_DATES, manifest_path, csv_path)
    assert [t.slug for t in targets] == ["btc-updown-5m-1796000000"]

    with pytest.raises(SystemExit):
        mod.main(["--stage", "stage2-dec01-02", "--arm", "arm_b_cap_8usd"])


def test_evaluate_stage1_arm_gates() -> None:
    nov_ctrl = [
        _win("w1", -12_000_000, stranded=20_000_000),
        _win("w2", -5_000_000, stranded=15_000_000),
        _win("w3", 3_000_000),
        _win("w4", 3_000_000),
    ]
    nov_good = [
        _win("w1", -7_000_000, stranded=12_000_000),
        _win("w2", -2_000_000, stranded=0),
        _win("w3", 3_500_000),
        _win("w4", 3_500_000),
    ]
    dev_ctrl = [_win("d1", 1_000_000), _win("d2", 1_000_000)]
    dev_good = [_win("d1", 1_200_000), _win("d2", 1_000_000)]

    res_pass = mod.evaluate_stage1_arm(nov_ctrl, nov_good, dev_ctrl, dev_good)
    assert res_pass["decision"] == "ADVANCE_TO_OOS"
    assert all(res_pass["gates"].values())

    # Merge drop below 90% must fail gate 3.
    nov_low_merge = [
        _win("w1", -7_000_000, merge=100_000, stranded=12_000_000),
        _win("w2", -2_000_000, merge=100_000, stranded=0),
        _win("w3", 3_500_000, merge=100_000),
        _win("w4", 3_500_000, merge=100_000),
    ]
    res_fail_merge = mod.evaluate_stage1_arm(nov_ctrl, nov_low_merge, dev_ctrl, dev_good)
    assert res_fail_merge["decision"] == "NO_GO"
    assert not res_fail_merge["gates"]["gate3_merge_retention_ge_90pct"]

    # Dev regression must fail gate 1.
    res_fail_dev = mod.evaluate_stage1_arm(
        nov_ctrl, nov_good, dev_ctrl, [_win("d1", 500_000), _win("d2", 500_000)]
    )
    assert res_fail_dev["decision"] == "NO_GO"
    assert not res_fail_dev["gates"]["gate1_net_improvement"]


def test_evaluate_stage2_verdict() -> None:
    ctrl = [_win("o1", -6_000_000), _win("o2", 4_000_000), _win("o3", 3_000_000)]
    go_arm = [_win("o1", -3_000_000), _win("o2", 4_500_000), _win("o3", 3_500_000)]
    nogo_arm = [_win("o1", -8_000_000), _win("o2", 4_000_000), _win("o3", 3_000_000)]

    assert mod.evaluate_stage2_verdict(ctrl, go_arm)["verdict"] == "GO"
    assert mod.evaluate_stage2_verdict(ctrl, nogo_arm)["verdict"] == "NO_GO"
    # Small positive dNet without t-stat improvement or >=10% SD reduction -> NO_GO.
    flat_arm = [_win("o1", -6_000_000), _win("o2", 4_000_000), _win("o3", 3_000_000)]
    assert mod.evaluate_stage2_verdict(ctrl, flat_arm)["verdict"] == "NO_GO"
    # dNet >= 0 with >=10% SD reduction and lower t-stat -> HOLD.
    hold_ctrl = [_win("o1", -10_000_000), _win("o2", 10_000_000), _win("o3", 3_000_000)]
    hold_arm = [_win("o1", -4_000_000), _win("o2", 4_000_000), _win("o3", 3_000_000)]
    assert mod.evaluate_stage2_verdict(hold_ctrl, hold_arm)["verdict"] == "HOLD"


def test_missing_verdict_csv_and_tie_winner_fail_closed(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"schema_version": 1, "updated_utc": "2026-12-03T00:00:00Z", "window_count": 0, "windows_by_slug": {}}),
        encoding="utf-8",
    )
    with pytest.raises(FileNotFoundError, match="Verdict CSV not found"):
        mod.load_pristine_targets(mod.NOV_DATES, manifest, tmp_path / "missing.csv")

    tie_cap = tmp_path / "tie.jsonl"
    tie_cap.write_text(
        json.dumps({"event": "poly_bba", "payload": {"outcome": "Up", "best_bid": 490_000, "best_ask": 510_000}}) + "\n"
        + json.dumps({"event": "poly_bba", "payload": {"outcome": "Down", "best_bid": 490_000, "best_ask": 510_000}}) + "\n",
        encoding="utf-8",
    )
    assert mod.infer_terminal_winner_from_capture(tie_cap) is None


def test_parse_replay_windows_incomplete_deducts_cost_basis(tmp_path: Path) -> None:
    jsonl = tmp_path / "incomplete.jsonl"
    # Window 1: 10sh Up @ $0.40 ($4.00) + 10sh Dn @ $0.55 ($5.50) -> 10sh merged ($10, +$0.50),
    # plus 5sh Up @ $0.60 ($3.00) unmerged, Up loses (Down wins) -> net = +$0.50 - $3.00 = -$2.50.
    # Window 2: 5sh Dn @ $0.40 ($2.00) unmerged, Dn wins ($5.00 payout) -> net = +$3.00.
    events = [
        {"event": "fill", "payload": {"side": "BUY", "filled_shares_micro": 10_000_000, "price_micro": 400_000}},
        {"event": "fill", "payload": {"side": "BUY", "filled_shares_micro": 10_000_000, "price_micro": 550_000}},
        {"event": "fill", "payload": {"side": "BUY", "filled_shares_micro": 5_000_000, "price_micro": 600_000}},
        {
            "event": "window_end",
            "payload": {
                "market_slug": "w_loss",
                "complete": False,
                "realized_pnl_micro": 500_000,
                "net_pnl_micro": 1_000_000,
                "total_pairs_merged_micro": 10_000_000,
                "residual_q_up_micro": 5_000_000,
                "residual_q_dn_micro": 0,
                "merge_gain_micro": 500_000,
                "fees_paid_micro": 0,
                "residual_dust_shares_micro": 0,
                "residual_stranded_shares_micro": 5_000_000,
            },
        },
        {"event": "fill", "payload": {"side": "BUY", "filled_shares_micro": 5_000_000, "price_micro": 400_000}},
        {
            "event": "window_end",
            "payload": {
                "market_slug": "w_win",
                "complete": False,
                "realized_pnl_micro": 0,
                "net_pnl_micro": 500_000,
                "total_pairs_merged_micro": 0,
                "residual_q_up_micro": 0,
                "residual_q_dn_micro": 5_000_000,
                "merge_gain_micro": 0,
                "fees_paid_micro": 0,
                "residual_dust_shares_micro": 0,
                "residual_stranded_shares_micro": 5_000_000,
            },
        },
    ]
    jsonl.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    recs = mod.parse_replay_windows(jsonl, terminal_winner="Down")
    assert len(recs) == 2
    assert recs[0].settled_net_pnl_micro == -2_500_000
    assert recs[1].settled_net_pnl_micro == 3_000_000
