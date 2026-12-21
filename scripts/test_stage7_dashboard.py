from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "tournament" / "stage-7" / "dashboard"
sys.path.insert(0, str(ROOT / "tournament"))
sys.path.insert(0, str(BASE))
import dashboard_page

def _load_builder():
    spec = importlib.util.spec_from_file_location("stage7_build_dashboard", BASE / "build_dashboard.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


build_dashboard = _load_builder()


def test_invalid_payload_has_no_invented_results() -> None:
    payload = build_dashboard.build_payload()
    meta, rows = payload["meta"], payload["rows"]

    assert meta["status"] == "INVALID"
    assert meta["decisionOutcome"] == "INVALID"
    assert meta["scored"] == 0
    assert meta["windows"] is None
    assert meta["liveWindows"] == 0
    assert len(rows) == 4

    gs = meta["gateStatus"]
    assert [k for k, v in gs.items() if v is True] == [
        "S7_EXEC_DRY_RUN", "S7_WIRE_LATENCY", "S7_RELAYER_SIGNED",
    ]
    assert gs["S7_LIVE_SESSION"] is False
    assert gs["S7_POOLED_CONFIRM"] is None
    assert gs["S7_FILL_AUDIT"] is None

    pool = {p["source"]: p for p in meta["poolRows"]}
    assert any(p["windows"] == 0 and "נפסל" in p["status"] for s, p in pool.items() if "ניסיון 3" in s)
    assert "ריק" in pool["מאגר מאוחד"]["status"]

    lead = next(r for r in rows if r["role"] == "lead")
    assert lead["cand"] == "46-b"
    assert lead["params"]["Cap"] == "$100"
    assert lead["params"]["Lat"] == "20"
    assert lead["params"]["QueueDecay"] == "conservative"
    assert lead["params"]["Duration"] == "345600s"
    assert lead["measured"] is True
    assert lead["net0"] == -11.66
    assert lead["maxdd"] == 6.52
    assert lead["fills"] == 352
    assert lead["logN"] == 425
    assert lead["winPct"] == 44.2
    assert lead["gates"]["S7_LIVE_SESSION"] is False
    assert lead["gates"]["S7_EXEC_DRY_RUN"] is True
    assert lead["gates"]["S7_POOLED_CONFIRM"] is None

    diag = [r for r in rows if r["role"] == "diagnostic"]
    assert {r["cand"] for r in diag} == {"46-b-toxoff", "46-b-ep08", "46-b-optimistic"}
    assert all(r["runType"] == "diagnostic" for r in diag)

    for row in diag:
        assert row["measured"] is False
        assert row["net0"] is None
        assert row["fills"] is None
        assert row["logN"] is None
        assert row["gate"] is None
        assert row["gates"] is None

    assert not any(str(r.get("canonBlock", "")).startswith(("90-", "91-")) for r in rows)


def test_six_blocking_gates_and_no_diagnostic_in_pool() -> None:
    payload = build_dashboard.build_payload()
    gates = payload["meta"]["gates"]["blocking"]
    assert gates == [
        "S7_EXEC_DRY_RUN",
        "S7_WIRE_LATENCY",
        "S7_LIVE_SESSION",
        "S7_POOLED_CONFIRM",
        "S7_RELAYER_SIGNED",
        "S7_FILL_AUDIT",
    ]
    pool_text = json.dumps(payload["meta"]["poolRows"], ensure_ascii=False)
    assert "toxoff" not in pool_text
    assert "ep08" not in pool_text
    assert "optimistic" not in pool_text


def test_page_has_one_section_02_row_per_gate() -> None:
    text = (BASE / "page.html").read_text(encoding="utf-8")
    for gate in build_dashboard.GATES["blocking"]:
        assert text.count(f'<span class="crit-var">{gate}</span>') == 1
    assert text.count('class="crit-row"') == 6
    assert "מועמדים והגדרות שנבחנו" in text
    assert "canary-live" in text


def test_rendered_page_has_no_leftover_tokens() -> None:
    fresh_js = json.dumps(build_dashboard.build_payload(), ensure_ascii=False, separators=(",", ":"))
    fresh = dashboard_page.render_page(BASE, fresh_js)
    built = (BASE / "stage-7-dashboard.html").read_text(encoding="utf-8")
    for html in (fresh, built):
        assert not [t for t in dashboard_page._TOKENS if t in html]
        assert re.search(r"__S7_[A-Z0-9_]+__", html) is None
        assert '"status":"INVALID"' in html
        assert "S7_EXEC_DRY_RUN" in html
        assert "canary-live" in html
        assert "46-b" in html


def test_hub_stage7_accordion_matches_dashboard_section02() -> None:
    page = (BASE / "page.html").read_text(encoding="utf-8")
    hub = (ROOT / "tournament" / "tournament-hub.html").read_text(encoding="utf-8")
    start = hub.index("<!-- שלב 7 -->")
    acc = hub[start:hub.index("</details>", start)]
    for gate in build_dashboard.GATES["blocking"]:
        m1 = re.search(
            rf'<span class="crit-var">{gate}</span><span class="crit-val">(.*?)</span>'
            rf'<span class="crit-note">(.*?)</span>',
            page,
        )
        m2 = re.search(
            rf'<div class="crit-var">{gate}</div>\s*'
            rf'<div class="crit-val">(.*?)</div>\s*'
            rf'<div class="crit-note">(.*?)</div>',
            acc,
            re.S,
        )
        assert m1 and m2, gate
        assert m1.group(1) == m2.group(1), gate
        assert m1.group(2) == m2.group(2), gate
    assert 'data-tab="stage-7"' in hub
    assert 'id="stage7Frame"' in hub
    assert "'stage-7'" in hub

