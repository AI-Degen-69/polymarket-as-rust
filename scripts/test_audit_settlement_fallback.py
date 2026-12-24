from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Self
from unittest.mock import patch

import pytest
from audit_settlement_fallback import (
    AuditRecord,
    build_summary,
    compute_flip_pnl_delta_micro,
    detect_engine_env_overrides,
    fetch_official_outcome,
    load_input_pool,
    parse_clob_market_response,
    parse_window_end_jsonl,
    render_markdown_report,
)


def _write_tape(path: Path, slug: str, condition_id: str) -> None:
    line = json.dumps(
        {
            "ts_unix_ms": 1795839900473,
            "mono_ns": 100,
            "event": "market_discovered",
            "payload": {"slug": slug, "condition_id": condition_id},
        }
    )
    path.write_text(line + "\n", encoding="utf-8")


def test_load_input_pool_parses_entries_and_rejects_holdout(tmp_path: Path) -> None:
    pristine_dir = tmp_path / "pristine"
    pristine_dir.mkdir()
    _write_tape(
        pristine_dir / "2026-11-28_btc-updown-5m-100_1w.jsonl",
        "btc-updown-5m-100",
        "0xabc",
    )
    input_list = tmp_path / "pool.txt"
    input_list.write_text(
        "# comment\n2026-11-28 btc-updown-5m-100 fwd\n", encoding="utf-8"
    )
    entries, virgin_count = load_input_pool(input_list, pristine_dir)
    assert len(entries) == 1
    assert virgin_count == 0
    assert entries[0].slug == "btc-updown-5m-100"
    assert entries[0].condition_id == "0xabc"

    holdout_list = tmp_path / "holdout.txt"
    holdout_list.write_text("2026-11-26 btc-updown-5m-99 holdout\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Holdout"):
        load_input_pool(holdout_list, pristine_dir)


def test_load_input_pool_rejects_duplicates_and_slug_mismatch(tmp_path: Path) -> None:
    pristine_dir = tmp_path / "pristine"
    pristine_dir.mkdir()
    _write_tape(
        pristine_dir / "2026-11-28_btc-updown-5m-100_1w.jsonl",
        "btc-updown-5m-100",
        "0xabc",
    )
    dup_list = tmp_path / "dup.txt"
    dup_list.write_text(
        "2026-11-28 btc-updown-5m-100 a\n2026-11-28 btc-updown-5m-100 b\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Duplicate slug"):
        load_input_pool(dup_list, pristine_dir)

    _write_tape(
        pristine_dir / "2026-11-28_btc-updown-5m-200_1w.jsonl",
        "btc-updown-5m-WRONG",
        "0xdef",
    )
    bad_list = tmp_path / "bad.txt"
    bad_list.write_text("2026-11-28 btc-updown-5m-200 a\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Slug mismatch"):
        load_input_pool(bad_list, pristine_dir)


def test_parse_clob_market_response_validation() -> None:
    valid = {
        "market_slug": "btc-updown-5m-100",
        "closed": True,
        "tokens": [
            {"outcome": "Up", "winner": False},
            {"outcome": "Down", "winner": True},
        ],
    }
    assert parse_clob_market_response(valid, "btc-updown-5m-100") == "Down"

    with pytest.raises(ValueError, match="not closed"):
        parse_clob_market_response({**valid, "closed": False}, "btc-updown-5m-100")

    with pytest.raises(ValueError, match="slug mismatch"):
        parse_clob_market_response(valid, "btc-updown-5m-other")

    with pytest.raises(ValueError, match="exactly 1 winning token"):
        parse_clob_market_response(
            {
                **valid,
                "tokens": [
                    {"outcome": "Up", "winner": False},
                    {"outcome": "Down", "winner": False},
                ],
            },
            "btc-updown-5m-100",
        )


def test_parse_window_end_jsonl_and_flip_math(tmp_path: Path) -> None:
    jsonl = tmp_path / "out.jsonl"
    jsonl.write_text(
        json.dumps(
            {
                "event": "window_end",
                "payload": {
                    "market_slug": "btc-updown-5m-100",
                    "complete": True,
                    "winning_outcome": "Up",
                    "resolution_source": "spot_vs_strike",
                    "residual_q_up_micro": 5_000_000,
                    "residual_q_dn_micro": 0,
                    "settlement_pnl_delta_micro": 5_000_000,
                    "net_pnl_micro": 2_000_000,
                    "fills_count": 3,
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    rep = parse_window_end_jsonl(jsonl)
    assert rep.winning_outcome == "Up"
    assert rep.resolution_source == "spot_vs_strike"
    assert rep.residual_q_up_micro == 5_000_000

    assert compute_flip_pnl_delta_micro("Up", "Up", 5_000_000, 0) == 0
    assert compute_flip_pnl_delta_micro("Up", "Down", 5_000_000, 0) == -5_000_000
    assert compute_flip_pnl_delta_micro("Down", "Up", 0, 3_000_000) == -3_000_000
    assert compute_flip_pnl_delta_micro("Down", "Up", 0, 0) == 0

    twap_jsonl = tmp_path / "twap_out.jsonl"
    twap_jsonl.write_text(
        json.dumps(
            {
                "event": "window_end",
                "payload": {
                    "market_slug": "btc-updown-5m-101",
                    "complete": True,
                    "winning_outcome": "Down",
                    "resolution_source": "twap_vs_strike",
                    "residual_q_up_micro": 0,
                    "residual_q_dn_micro": 0,
                    "settlement_pnl_delta_micro": 0,
                    "net_pnl_micro": 0,
                    "fills_count": 0,
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    twap_rep = parse_window_end_jsonl(twap_jsonl)
    assert twap_rep.winning_outcome == "Down"
    assert twap_rep.resolution_source == "twap_vs_strike"


def test_build_summary_and_render_markdown_report(tmp_path: Path) -> None:
    records = [
        AuditRecord(
            date="2026-11-28",
            slug="btc-updown-5m-100",
            origin="fwd",
            condition_id="0x1",
            sim_winner="Up",
            resolution_source="clob_consensus",
            official_winner="Up",
            matched=True,
            residual_q_up_micro=0,
            residual_q_dn_micro=0,
            settlement_pnl_delta_micro=0,
            flip_pnl_delta_micro=0,
            net_pnl_micro=100_000,
            fills_count=2,
        ),
        AuditRecord(
            date="2026-11-29",
            slug="btc-updown-5m-200",
            origin="fwd",
            condition_id="0x2",
            sim_winner="Up",
            resolution_source="spot_vs_strike",
            official_winner="Down",
            matched=False,
            residual_q_up_micro=4_000_000,
            residual_q_dn_micro=0,
            settlement_pnl_delta_micro=4_000_000,
            flip_pnl_delta_micro=-4_000_000,
            net_pnl_micro=1_000_000,
            fills_count=1,
        ),
    ]
    summary = build_summary(
        records, tmp_path / "pool.txt", tmp_path / "pristine", tmp_path / "poly-as.exe", False
    )
    assert summary["windows_audited"] == 2
    assert summary["official_matches"] == 1
    assert summary["official_mismatches"] == 1
    assert summary["total_flip_pnl_delta_usd"] == -4.0

    md = render_markdown_report(summary)
    assert "`clob_consensus` | 1 | 50.00%" in md
    assert "`spot_vs_strike` | 1 | 50.00% | 1 | 0 | 1 | 100.00% | 1 | `$-4.0000`" in md
    assert "btc-updown-5m-200" in md


def test_parse_window_end_jsonl_rejects_multiple_window_end(tmp_path: Path) -> None:
    jsonl = tmp_path / "dup.jsonl"
    row = json.dumps(
        {
            "event": "window_end",
            "payload": {
                "market_slug": "btc-updown-5m-100",
                "complete": True,
                "winning_outcome": "Up",
                "resolution_source": "clob_consensus",
                "residual_q_up_micro": 0,
                "residual_q_dn_micro": 0,
                "settlement_pnl_delta_micro": 0,
                "net_pnl_micro": 0,
                "fills_count": 0,
            },
        }
    )
    jsonl.write_text(row + "\n" + row + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Multiple window_end"):
        parse_window_end_jsonl(jsonl)


def test_load_input_pool_rejects_holdout_parent_dir(tmp_path: Path) -> None:
    holdout_dir = tmp_path / "holdout-sealed"
    holdout_dir.mkdir()
    _write_tape(
        holdout_dir / "2026-11-28_btc-updown-5m-100_1w.jsonl",
        "btc-updown-5m-100",
        "0xabc",
    )
    pool_list = tmp_path / "pool.txt"
    pool_list.write_text("2026-11-28 btc-updown-5m-100 fwd\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Holdout"):
        load_input_pool(pool_list, holdout_dir)


def test_fetch_official_outcome_url_encodes_condition_id() -> None:
    body = json.dumps(
        {
            "market_slug": "btc-updown-5m-100",
            "closed": True,
            "tokens": [
                {"outcome": "Up", "winner": True},
                {"outcome": "Down", "winner": False},
            ],
        }
    ).encode("utf-8")

    class _FakeResp(io.BytesIO):
        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            self.close()

    captured_urls: list[str] = []

    def _fake_urlopen(req: object, timeout: float = 0.0) -> _FakeResp:
        captured_urls.append(req.full_url)  # type: ignore[attr-defined]
        return _FakeResp(body)

    with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        winner = fetch_official_outcome("0xabc/123?x=1", "btc-updown-5m-100")

    assert winner == "Up"
    assert captured_urls == ["https://clob.polymarket.com/markets/0xabc%2F123%3Fx%3D1"]


def test_load_input_pool_checks_consumed_pool_and_holdout_before_open(tmp_path: Path) -> None:
    holdout_dir = tmp_path / "holdout-sealed"
    holdout_dir.mkdir()
    # Invalid JSON proves the file is never opened before Holdout rejection.
    (holdout_dir / "2026-11-28_btc-updown-5m-100_1w.jsonl").write_text(
        "{NOT_JSON", encoding="utf-8"
    )
    pool_list = tmp_path / "pool.txt"
    pool_list.write_text("2026-11-28 btc-updown-5m-100 fwd\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Holdout"):
        load_input_pool(pool_list, holdout_dir)

    pristine_dir = tmp_path / "pristine"
    pristine_dir.mkdir()
    _write_tape(
        pristine_dir / "2026-12-10_btc-updown-5m-999_1w.jsonl",
        "btc-updown-5m-999",
        "0x999",
    )
    consumed_list = tmp_path / "consumed.txt"
    consumed_list.write_text("2026-11-28 btc-updown-5m-100 fwd\n", encoding="utf-8")
    virgin_list = tmp_path / "virgin.txt"
    virgin_list.write_text("2026-12-10 btc-updown-5m-999 live\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Virgin window"):
        load_input_pool(virgin_list, pristine_dir, consumed_pool_path=consumed_list)

    entries, virgin_count = load_input_pool(
        virgin_list, pristine_dir, consumed_pool_path=consumed_list, allow_virgin=True
    )
    assert len(entries) == 1
    assert virgin_count == 1


def test_detect_engine_env_overrides_and_report_rendering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("API_KEY=secret\nENGINE_GAMMA=0.5\n", encoding="utf-8")
    monkeypatch.setenv("ENGINE_TAU_MS", "1000")
    overrides = detect_engine_env_overrides(dotenv)
    assert overrides == ["ENGINE_GAMMA", "ENGINE_TAU_MS"]

    summary = build_summary(
        [],
        tmp_path / "pool.txt",
        tmp_path / "pristine",
        tmp_path / "poly-as.exe",
        True,
        virgin_windows_touched=2,
        engine_env_overrides=overrides,
    )
    md = render_markdown_report(summary)
    assert "`2` virgin Stage 6 windows touched" in md
    assert "ENGINE_* overrides: ENGINE_GAMMA, ENGINE_TAU_MS" in md
