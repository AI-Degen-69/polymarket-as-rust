#!/usr/bin/env python3
"""Unit tests for capture-id parsing in scripts/exp_deep_dive.py."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import exp_deep_dive as dive


def test_capture_parts_and_date_legacy_capture_id() -> None:
    assert dive.capture_parts("01-12_01-04-08Z_1h53s_12w") == (0, 12, 1, 1, 4, 8)
    assert dive.capture_date("01-12_01-04-08Z_1h53s_12w") == "12-01"


def test_capture_parts_and_date_standalone_1w_id() -> None:
    # 1796087100 = 2026-12-01T01:05:00Z
    capture = "2026-12-01_btc-updown-5m-1796087100_1w"
    assert dive.capture_parts(capture) == (2026, 12, 1, 1, 5, 0)
    assert dive.capture_date(capture) == "12-01"


def test_capture_parts_standalone_1w_orders_chronologically() -> None:
    dec_2026 = "2026-12-31_btc-updown-5m-1798761300_1w"
    jan_2027 = "2027-01-01_btc-updown-5m-1798761600_1w"
    assert dive.capture_parts(dec_2026) < dive.capture_parts(jan_2027)


def test_capture_parts_standalone_1w_falls_back_without_timestamp() -> None:
    assert dive.capture_parts("2026-12-01_weird-slug_1w") == (2026, 12, 1, 0, 0, 0)


def test_template_table_highlights_and_zero_aligned_axes(tmp_path: Path) -> None:
    rows = [
        {
            "capture": "2026-12-01_btc-updown-5m-1796087100_1w",
            "market_slug": "btc-updown-5m-1796087100",
            "window_index": 1,
            "base_complete": True,
            "cand_complete": True,
            "base_realized_pnl_micro": -5_000_000,
            "cand_realized_pnl_micro": 8_000_000,
            "paired_realized_diff_micro": 13_000_000,
            "paired_settlement_diff_micro": 13_000_000,
            "base_winning_outcome": "Up",
            "base_fills_count": 2,
            "cand_fills_count": 2,
            "paired_fills_diff": 0,
            "base_merges_count": 1,
            "cand_merges_count": 1,
            "base_total_pairs_merged_micro": 10_000_000,
            "cand_total_pairs_merged_micro": 10_000_000,
            "base_estimated_rebate_micro": 50_000,
            "cand_estimated_rebate_micro": 60_000,
            "base_fees_paid_micro": 0,
            "cand_fees_paid_micro": 0,
            "base_residual_stranded_shares_micro": 10_000_000,
            "cand_residual_stranded_shares_micro": 0,
            "base_residual_dust_ticks": 100,
            "cand_residual_dust_ticks": 50,
            "base_flatten_attempts": 0,
            "cand_flatten_attempts": 0,
            "cand_entry_gate_evals": 100,
            "cand_entry_gate_activations": 10,
            "cand_entry_gate_suppressions": 2,
            "cand_entry_gate_cancels": 1,
        },
        {
            "capture": "2026-12-02_btc-updown-5m-1796173500_1w",
            "market_slug": "btc-updown-5m-1796173500",
            "window_index": 1,
            "base_complete": True,
            "cand_complete": True,
            "base_realized_pnl_micro": 6_000_000,
            "cand_realized_pnl_micro": 2_000_000,
            "paired_realized_diff_micro": -4_000_000,
            "paired_settlement_diff_micro": -4_000_000,
            "base_winning_outcome": "Down",
            "base_fills_count": 4,
            "cand_fills_count": 2,
            "paired_fills_diff": -2,
            "base_merges_count": 2,
            "cand_merges_count": 1,
            "base_total_pairs_merged_micro": 20_000_000,
            "cand_total_pairs_merged_micro": 10_000_000,
            "base_estimated_rebate_micro": 40_000,
            "cand_estimated_rebate_micro": 40_000,
            "base_fees_paid_micro": 0,
            "cand_fees_paid_micro": 0,
            "base_residual_stranded_shares_micro": 0,
            "cand_residual_stranded_shares_micro": 0,
            "base_residual_dust_ticks": 0,
            "cand_residual_dust_ticks": 0,
            "base_flatten_attempts": 0,
            "cand_flatten_attempts": 0,
            "cand_entry_gate_evals": 100,
            "cand_entry_gate_activations": 5,
            "cand_entry_gate_suppressions": 1,
            "cand_entry_gate_cancels": 0,
        },
        {
            "capture": "2026-12-02_btc-updown-5m-1796173800_1w",
            "market_slug": "btc-updown-5m-1796173800",
            "window_index": 1,
            "base_complete": True,
            "cand_complete": True,
            "base_realized_pnl_micro": 1_000_000,
            "cand_realized_pnl_micro": 3_000_000,
            "paired_realized_diff_micro": 2_000_000,
            "paired_settlement_diff_micro": 2_000_000,
            "base_winning_outcome": "Up",
            "base_fills_count": 1,
            "cand_fills_count": 1,
            "paired_fills_diff": 0,
            "base_merges_count": 0,
            "cand_merges_count": 0,
            "base_total_pairs_merged_micro": 0,
            "cand_total_pairs_merged_micro": 0,
            "base_estimated_rebate_micro": 10_000,
            "cand_estimated_rebate_micro": 20_000,
            "base_fees_paid_micro": 0,
            "cand_fees_paid_micro": 0,
            "base_residual_stranded_shares_micro": 0,
            "cand_residual_stranded_shares_micro": 0,
            "base_residual_dust_ticks": 0,
            "cand_residual_dust_ticks": 0,
            "base_flatten_attempts": 0,
            "cand_flatten_attempts": 0,
            "cand_entry_gate_evals": 80,
            "cand_entry_gate_activations": 2,
            "cand_entry_gate_suppressions": 0,
            "cand_entry_gate_cancels": 0,
        },
        {
            "capture": "2026-12-03_btc-updown-5m-1796259900_1w",
            "market_slug": "btc-updown-5m-1796259900",
            "window_index": 1,
            "base_complete": True,
            "cand_complete": True,
            "base_realized_pnl_micro": 2_000_000,
            "cand_realized_pnl_micro": 5_000_000,
            "paired_realized_diff_micro": 3_000_000,
            "paired_settlement_diff_micro": 3_000_000,
            "base_winning_outcome": "Down",
            "base_fills_count": 3,
            "cand_fills_count": 3,
            "paired_fills_diff": 0,
            "base_merges_count": 1,
            "cand_merges_count": 1,
            "base_total_pairs_merged_micro": 5_000_000,
            "cand_total_pairs_merged_micro": 5_000_000,
            "base_estimated_rebate_micro": 15_000,
            "cand_estimated_rebate_micro": 15_000,
            "base_fees_paid_micro": 0,
            "cand_fees_paid_micro": 0,
            "base_residual_stranded_shares_micro": 0,
            "cand_residual_stranded_shares_micro": 0,
            "base_residual_dust_ticks": 0,
            "cand_residual_dust_ticks": 0,
            "base_flatten_attempts": 0,
            "cand_flatten_attempts": 0,
            "cand_entry_gate_evals": 90,
            "cand_entry_gate_activations": 4,
            "cand_entry_gate_suppressions": 1,
            "cand_entry_gate_cancels": 0,
        },
        {
            "capture": "2026-12-03_btc-updown-5m-1796260200_1w",
            "market_slug": "btc-updown-5m-1796260200",
            "window_index": 1,
            "base_complete": True,
            "cand_complete": True,
            "base_realized_pnl_micro": -1_000_000,
            "cand_realized_pnl_micro": -2_000_000,
            "paired_realized_diff_micro": -1_000_000,
            "paired_settlement_diff_micro": -1_000_000,
            "base_winning_outcome": "Up",
            "base_fills_count": 6,
            "cand_fills_count": 6,
            "paired_fills_diff": 0,
            "base_merges_count": 2,
            "cand_merges_count": 2,
            "base_total_pairs_merged_micro": 8_000_000,
            "cand_total_pairs_merged_micro": 8_000_000,
            "base_estimated_rebate_micro": 20_000,
            "cand_estimated_rebate_micro": 20_000,
            "base_fees_paid_micro": 0,
            "cand_fees_paid_micro": 0,
            "base_residual_stranded_shares_micro": 0,
            "cand_residual_stranded_shares_micro": 0,
            "base_residual_dust_ticks": 0,
            "cand_residual_dust_ticks": 0,
            "base_flatten_attempts": 0,
            "cand_flatten_attempts": 0,
            "cand_entry_gate_evals": 90,
            "cand_entry_gate_activations": 3,
            "cand_entry_gate_suppressions": 0,
            "cand_entry_gate_cancels": 0,
        },
        {
            "capture": "2026-12-03_btc-updown-5m-1796260500_1w",
            "market_slug": "btc-updown-5m-1796260500",
            "window_index": 1,
            "base_complete": True,
            "cand_complete": True,
            "base_realized_pnl_micro": 0,
            "cand_realized_pnl_micro": 0,
            "paired_realized_diff_micro": 0,
            "paired_settlement_diff_micro": 0,
            "base_winning_outcome": "Down",
            "base_fills_count": 0,
            "cand_fills_count": 0,
            "paired_fills_diff": 0,
            "base_merges_count": 0,
            "cand_merges_count": 0,
            "base_total_pairs_merged_micro": 0,
            "cand_total_pairs_merged_micro": 0,
            "base_estimated_rebate_micro": 0,
            "cand_estimated_rebate_micro": 0,
            "base_fees_paid_micro": 0,
            "cand_fees_paid_micro": 0,
            "base_residual_stranded_shares_micro": 0,
            "cand_residual_stranded_shares_micro": 0,
            "base_residual_dust_ticks": 0,
            "cand_residual_dust_ticks": 0,
            "base_flatten_attempts": 0,
            "cand_flatten_attempts": 0,
            "cand_entry_gate_evals": 50,
            "cand_entry_gate_activations": 0,
            "cand_entry_gate_suppressions": 0,
            "cand_entry_gate_cancels": 0,
        },
    ]
    fills = [
        {
            "run": "baseline_run1",
            "capture": r["capture"],
            "market_slug": r["market_slug"],
            "price_micro": 500_000,
            "filled_shares_micro": 20_000_000,
            "is_partial_fill": False,
        }
        for r in rows
    ]
    win_path = tmp_path / "windows_paired.json"
    win_path.write_text(json.dumps(rows), encoding="utf-8")
    stats = dive.build_stats(rows, fills, "test-exp", win_path)
    html_path = tmp_path / "deep_dive.html"
    tpl_path = Path(__file__).resolve().parents[1] / "exp_deep_dive_template.html"
    dive.render_html(stats, tpl_path, html_path)

    node = shutil.which("node")
    if node is None:
        pytest.skip("node executable not found on PATH")

    html = html_path.read_text(encoding="utf-8")
    scripts = re.findall(r"<script(?:\s+[^>]*)?>(.*?)</script>", html, re.DOTALL)
    js_path = tmp_path / "check.js"
    js_path.write_text(scripts[-1], encoding="utf-8")
    assert subprocess.run([node, "--check", str(js_path)], check=False).returncode == 0

    zero_rows = [
        {
            **r,
            "base_realized_pnl_micro": 0,
            "cand_realized_pnl_micro": 0,
            "paired_realized_diff_micro": 0,
            "paired_settlement_diff_micro": 0,
            "base_fills_count": 0,
            "cand_fills_count": 0,
            "paired_fills_diff": 0,
            "base_merges_count": 0,
            "cand_merges_count": 0,
            "base_total_pairs_merged_micro": 0,
            "cand_total_pairs_merged_micro": 0,
            "base_estimated_rebate_micro": 0,
            "cand_estimated_rebate_micro": 0,
            "base_fees_paid_micro": 0,
            "cand_fees_paid_micro": 0,
            "base_residual_stranded_shares_micro": 0,
            "cand_residual_stranded_shares_micro": 0,
            "base_residual_dust_ticks": 0,
            "cand_residual_dust_ticks": 0,
            "base_flatten_attempts": 0,
            "cand_flatten_attempts": 0,
        }
        for r in rows
    ]
    zero_stats = dive.build_stats(zero_rows, fills, "test-exp-zero", win_path)
    zero_html_path = tmp_path / "deep_dive_zero.html"
    dive.render_html(zero_stats, tpl_path, zero_html_path)
    zero_scripts = re.findall(
        r"<script(?:\s+[^>]*)?>(.*?)</script>",
        zero_html_path.read_text(encoding="utf-8"),
        re.DOTALL,
    )
    zero_js_path = tmp_path / "check_zero.js"
    zero_js_path.write_text(zero_scripts[-1], encoding="utf-8")

    stats_json = json.dumps(stats)
    zero_stats_json = json.dumps(zero_stats)
    runner = tmp_path / "run_dom.js"
    runner.write_text(
        f"""
function runCase(caseStats, scriptPath) {{
  const els = {{}};
  const mk = id => (els[id] = els[id] || {{ id, innerHTML: "", textContent: "", style: {{}}, children: [], appendChild(c){{this.children.push(c)}}, setAttribute(){{}} }});
  global.document = {{
    title: "",
    getElementById: id => id === "stats" ? {{ textContent: JSON.stringify(caseStats) }} : mk(id),
    createElementNS: (ns, tag) => ({{ tag, attrs:{{}}, children:[], setAttribute(k,v){{this.attrs[k]=v}}, appendChild(c){{this.children.push(c)}}, textContent:"" }}),
    querySelectorAll: () => [],
  }};
  global.window = {{ matchMedia: () => ({{ matches: false }}) }};
  delete require.cache[require.resolve(scriptPath)];
  require(scriptPath);
  return els;
}}

function assertChartZeroAligned(els, cid) {{
  const children = els[cid].children[0].children;
  const numAttrs = ["x", "y", "x1", "y1", "x2", "y2", "width", "height"];
  for (const c of children) {{
    for (const a of numAttrs) {{
      if (a in c.attrs && !Number.isFinite(Number(c.attrs[a]))) {{
        throw new Error(`${{cid}} non-finite attr ${{a}}=${{c.attrs[a]}}`);
      }}
    }}
  }}
  const zeroText = children.find(
    c => c.tag === "text" && c.attrs["text-anchor"] === "end" && /^(?:\\$0(?:\\.0+)?|0(?:\\.0+)?%)$/.test(c.textContent)
  );
  if (!zeroText) {{
    const yTicks = children.filter(c => c.tag === "text" && c.attrs["text-anchor"] === "end").map(c => c.textContent);
    throw new Error(`${{cid}} missing exact zero tick: ${{JSON.stringify(yTicks)}}`);
  }}
  const zeroTickLine = children.find(
    c => c.tag === "line" && c.attrs["stroke-width"] === 1.2 && Math.abs((c.attrs.y1 + 3.2) - zeroText.attrs.y) < 1e-6
  );
  const boldZero = children.find(c => c.tag === "line" && c.attrs["stroke-width"] === 1.4);
  if (!zeroTickLine || !boldZero || Math.abs(boldZero.attrs.y1 - zeroTickLine.attrs.y1) > 1e-6) {{
    throw new Error(`${{cid}} bold zero baseline misaligned with zero tick`);
  }}
}}

const els = runCase({stats_json}, {json.dumps(str(js_path))});
for (const tid of ["dates-table", "top-table", "removal-table", "levels-table", "segment-table", "loo-table"]) {{
  const h = els[tid].innerHTML;
  if (!h.includes("better")) throw new Error(tid + " missing better mark");
}}
for (const tid of ["top-table", "removal-table", "levels-table", "segment-table", "loo-table"]) {{
  const h = els[tid].innerHTML;
  if (!h.includes("bad")) throw new Error(tid + " missing bad mark");
}}
const levelRows = [...els["levels-table"].innerHTML.matchAll(/<tr>(.*?)<\\/tr>/g)].map(m => m[1]);
const rowFor = label => levelRows.find(r => r.includes(`<td>${{label}}</td>`));
const pnlRow = rowFor("Realized PnL Total");
if (!pnlRow || !/class="num bad"[^>]*>[^<]*<span class="sr-only"> worse<\\/span>.*class="num better"[^>]*>[^<]*<span class="sr-only"> better<\\/span>/.test(pnlRow)) {{
  throw new Error("levels-table higher-is-better row marks incorrect: " + pnlRow);
}}
const strandedRow = rowFor("Stranded Shares");
if (!strandedRow || !/class="num bad"[^>]*>[^<]*<span class="sr-only"> worse<\\/span>.*class="num better"[^>]*>[^<]*<span class="sr-only"> better<\\/span>/.test(strandedRow)) {{
  throw new Error("levels-table lower-is-better row marks incorrect: " + strandedRow);
}}
const flattenRow = rowFor("Flatten Attempts");
if (!flattenRow || /better|bad|sr-only/.test(flattenRow)) {{
  throw new Error("levels-table tied row should be unmarked: " + flattenRow);
}}
for (const cid of ["chart-buckets", "chart-levels", "chart-date"]) {{
  assertChartZeroAligned(els, cid);
}}

const zeroEls = runCase({zero_stats_json}, {json.dumps(str(zero_js_path))});
for (const cid of ["chart-buckets", "chart-levels", "chart-date"]) {{
  assertChartZeroAligned(zeroEls, cid);
}}
""",
        encoding="utf-8",
    )
    proc = subprocess.run([node, str(runner)], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
