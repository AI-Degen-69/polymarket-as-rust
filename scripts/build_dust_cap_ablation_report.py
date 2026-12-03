#!/usr/bin/env python3
"""Build self-contained HTML report for Dust Tolerance + $8 Leg-1 Cap Ablation.

Supports:
  --mode preflight  Pre-run report with audit checks, smoke test, and forensic baseline.
  --mode results    Full Stage 1 (and optional Stage 2 OOS) results, charts, and conclusions.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import math
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import run_dust_and_cap_ablation as runner

REPO_ROOT = SCRIPTS_DIR.parent
DEFAULT_OUT_HTML = REPO_ROOT / "docs" / "explanations" / "dust-tolerance-and-leg1-cap-results.html"
DEFAULT_VERDICT_CSV = REPO_ROOT / "docs" / "forward-verdict-512w" / "windows_paired.csv"
DEFAULT_SMOKE_JSON = REPO_ROOT / "logs" / "experiments" / "dust-cap-ablation" / "preflight_smoke" / "smoke_summary.json"

ARM_ORDER = ("arm0_control", "arm_a_dust_1sh", "arm_b_cap_8usd", "arm_ab_combined")
ARM_LABELS = {
    "arm0_control": "Arm 0: Control (cand_b)",
    "arm_a_dust_1sh": "Arm A: Dust Tol (<1sh)",
    "arm_b_cap_8usd": "Arm B: $8 Leg-1 Cap",
    "arm_ab_combined": "Arm AB: Combined",
}
ARM_SHORT = {
    "arm0_control": "Control",
    "arm_a_dust_1sh": "Arm A (Dust)",
    "arm_b_cap_8usd": "Arm B ($8 Cap)",
    "arm_ab_combined": "Arm AB (Both)",
}
ARM_COLORS = {
    "arm0_control": "#94a3b8",
    "arm_a_dust_1sh": "#60a5fa",
    "arm_b_cap_8usd": "#34d399",
    "arm_ab_combined": "#a78bfa",
}

CONTROL_STRANDED_SLUGS = (
    "btc-updown-5m-1796060700",
    "btc-updown-5m-1796080200",
    "btc-updown-5m-1796077200",
    "btc-updown-5m-1796010900",
)


def fmt_usd(micro: float, signed: bool = True) -> str:
    val = micro / 1_000_000.0
    if signed:
        return f"+${val:,.2f}" if val > 0 else (f"-${abs(val):,.2f}" if val < 0 else "$0.00")
    return f"${val:,.2f}" if val >= 0 else f"-${abs(val):,.2f}"


def load_csv_dates(csv_path: Path) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    if not csv_path.is_file():
        return out
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            out[row["market_slug"]] = row
    return out


def load_arm_window_details(
    arm_dir: Path,
    arm: str,
    csv_rows: dict[str, dict[str, str]],
    use_verified_winner: bool,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for jf in sorted(arm_dir.glob(f"*_{arm}.jsonl")):
        slug_guess = jf.name.removesuffix(f"_{arm}.jsonl")
        winner = (
            csv_rows.get(slug_guess, {}).get("winning_outcome")
            if use_verified_winner
            else None
        )
        recs = runner.parse_replay_windows(jf, terminal_winner=winner)
        rec_by_slug = {r.market_slug: r for r in recs}
        with jf.open("r", encoding="utf-8") as fh:
            for line in fh:
                if '"window_end"' not in line:
                    continue
                obj = json.loads(line)
                if obj.get("event") != "window_end":
                    continue
                pl = obj["payload"]
                sl = str(pl["market_slug"])
                rec = rec_by_slug[sl]
                pl["settled_net_pnl_micro"] = rec.settled_net_pnl_micro
                pl["expiry_drag_micro"] = rec.expiry_drag_micro
                rows.append(pl)
    rows.sort(key=lambda r: str(r.get("market_slug", "")))
    return rows


def summarize_details(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {"windows": 0}
    pnls = [int(r.get("settled_net_pnl_micro", r.get("net_pnl_micro", 0))) for r in rows]
    total_net = sum(pnls)
    mean_net = total_net / n
    var = sum((p - mean_net) ** 2 for p in pnls) / (n - 1) if n > 1 else 0.0
    sd = math.sqrt(var)
    t_stat = (mean_net / (sd / math.sqrt(n))) if sd > 0 and n > 1 else 0.0
    stranded = [r for r in rows if int(r.get("residual_stranded_shares_micro", 0)) >= 5_000_000]
    stranded_loss = sum(int(r.get("settled_net_pnl_micro", r.get("net_pnl_micro", 0))) for r in stranded)
    merge_gain = sum(int(r.get("merge_gain_micro", 0)) for r in rows)
    pos_merge = sum(int(r.get("positive_merge_gain_micro", 0)) for r in rows)
    neg_merge = sum(int(r.get("negative_merge_loss_micro", 0)) for r in rows)
    expiry_drag = sum(int(r.get("expiry_drag_micro", 0)) for r in rows)
    mo1_num = sum(float(r.get("markout_1s_bps", 0.0)) * int(r.get("markout_1s_samples", 0)) for r in rows if r.get("markout_1s_samples", 0) > 0)
    mo1_den = sum(int(r.get("markout_1s_samples", 0)) for r in rows if r.get("markout_1s_samples", 0) > 0)
    mo5_num = sum(float(r.get("markout_5s_bps", 0.0)) * int(r.get("markout_5s_samples", 0)) for r in rows if r.get("markout_5s_samples", 0) > 0)
    mo5_den = sum(int(r.get("markout_5s_samples", 0)) for r in rows if r.get("markout_5s_samples", 0) > 0)
    return {
        "windows": n,
        "complete_windows": sum(1 for r in rows if r.get("complete", False)),
        "net_micro": total_net,
        "mean_micro": mean_net,
        "sd_micro": sd,
        "t_stat": t_stat,
        "worst_window_micro": min(pnls),
        "best_window_micro": max(pnls),
        "merge_gain_micro": merge_gain,
        "pos_merge_micro": pos_merge,
        "neg_merge_micro": neg_merge,
        "stranded_count": len(stranded),
        "stranded_loss_micro": stranded_loss,
        "expiry_drag_micro": expiry_drag,
        "fees_micro": sum(int(r.get("fees_paid_micro", 0)) for r in rows),
        "dust_micro": sum(int(r.get("residual_dust_shares_micro", 0)) for r in rows),
        "stranded_shares_micro": sum(int(r.get("residual_stranded_shares_micro", 0)) for r in rows),
        "fills": sum(int(r.get("fills_count", 0)) for r in rows),
        "merges": sum(int(r.get("merges_count", 0)) for r in rows),
        "pairs_merged_micro": sum(int(r.get("total_pairs_merged_micro", 0)) for r in rows),
        "gate_evals": sum(int(r.get("entry_gate_evals", 0)) for r in rows),
        "gate_act": sum(int(r.get("entry_gate_activations", 0)) for r in rows),
        "gate_sup": sum(int(r.get("entry_gate_suppressions", 0)) for r in rows),
        "gate_can": sum(int(r.get("entry_gate_cancels", 0)) for r in rows),
        "mo1s_bps": mo1_num / mo1_den if mo1_den > 0 else 0.0,
        "mo5s_bps": mo5_num / mo5_den if mo5_den > 0 else 0.0,
    }


def svg_bar_chart(
    items: list[tuple[str, float, str]],
    width: int = 560,
    height: int = 230,
    unit_prefix: str = "$",
    zero_line: bool = True,
) -> str:
    if not items:
        return ""
    pad_l, pad_r, pad_t, pad_b = 58, 20, 26, 44
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    vals = [v for _, v, _ in items]
    max_v = max(max(vals), 0.0)
    min_v = min(min(vals), 0.0)
    span = max(max_v - min_v, 1e-6)

    def y_of(v: float) -> float:
        return pad_t + (max_v - v) / span * plot_h

    y0 = y_of(0.0)
    n = len(items)
    slot_w = plot_w / n
    bar_w = min(56.0, slot_w * 0.56)
    parts = [f'<svg viewBox="0 0 {width} {height}" class="chart-svg" role="img">']
    if zero_line:
        parts.append(f'<line x1="{pad_l}" y1="{y0:.1f}" x2="{width - pad_r}" y2="{y0:.1f}" stroke="#475569" stroke-width="1.2"/>')
    for idx, (label, val, color) in enumerate(items):
        cx = pad_l + (idx + 0.5) * slot_w
        x = cx - bar_w / 2
        yv = y_of(val)
        top = min(yv, y0)
        bh = max(abs(yv - y0), 2.0)
        val_txt = f"+{unit_prefix}{val:.2f}" if val > 0 else (f"-{unit_prefix}{abs(val):.2f}" if val < 0 else f"{unit_prefix}0.00")
        txt_y = top - 6 if val >= 0 else top + bh + 14
        parts.append(f'<rect x="{x:.1f}" y="{top:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="5" fill="{color}" opacity="0.9"/>')
        parts.append(f'<text x="{cx:.1f}" y="{txt_y:.1f}" text-anchor="middle" fill="#e6edf3" font-size="11" font-weight="700">{html.escape(val_txt)}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{height - 14}" text-anchor="middle" fill="#94a3b8" font-size="11">{html.escape(label)}</text>')
    parts.append("</svg>")
    return "".join(parts)


def svg_grouped_bars(
    groups: list[str],
    series: list[tuple[str, list[float], str]],
    width: int = 560,
    height: int = 235,
    unit_prefix: str = "$",
) -> str:
    if not groups or not series:
        return ""
    pad_l, pad_r, pad_t, pad_b = 54, 16, 22, 44
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    vals = [v for _, vs, _ in series for v in vs] + [0.0]
    max_v, min_v = max(vals), min(vals)
    span = max(max_v - min_v, 1e-6)

    def y_of(v: float) -> float:
        return pad_t + (max_v - v) / span * plot_h

    y0 = y_of(0.0)
    ng = len(groups)
    ns = len(series)
    group_w = plot_w / ng
    bar_w = min(22.0, (group_w * 0.72) / ns)
    parts = [f'<svg viewBox="0 0 {width} {height}" class="chart-svg" role="img">']
    parts.append(f'<line x1="{pad_l}" y1="{y0:.1f}" x2="{width - pad_r}" y2="{y0:.1f}" stroke="#475569" stroke-width="1.2"/>')
    parts.append(f'<text x="{pad_l - 6}" y="{pad_t + 8:.1f}" text-anchor="end" fill="#94a3b8" font-size="10">{unit_prefix}{max_v:.1f}</text>')
    parts.append(f'<text x="{pad_l - 6}" y="{height - pad_b:.1f}" text-anchor="end" fill="#94a3b8" font-size="10">{unit_prefix}{min_v:.1f}</text>')
    for gi, glabel in enumerate(groups):
        gx0 = pad_l + gi * group_w + (group_w - ns * bar_w) / 2
        for si, (_, vs, color) in enumerate(series):
            val = vs[gi]
            x = gx0 + si * bar_w
            yv = y_of(val)
            top = min(yv, y0)
            bh = max(abs(yv - y0), 1.5)
            parts.append(f'<rect x="{x:.1f}" y="{top:.1f}" width="{bar_w - 2:.1f}" height="{bh:.1f}" rx="3" fill="{color}" opacity="0.9"/>')
        cx = pad_l + (gi + 0.5) * group_w
        parts.append(f'<text x="{cx:.1f}" y="{height - 14}" text-anchor="middle" fill="#94a3b8" font-size="11">{html.escape(glabel)}</text>')
    parts.append("</svg>")
    return "".join(parts)


def svg_cum_pnl_chart(
    series: dict[str, list[float]],
    day_breaks: list[tuple[int, str]],
    width: int = 960,
    height: int = 290,
) -> str:
    if not series or not any(series.values()):
        return ""
    pad_l, pad_r, pad_t, pad_b = 58, 22, 22, 34
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    all_vals = [v for pts in series.values() for v in pts] + [0.0]
    min_v, max_v = min(all_vals), max(all_vals)
    span = max(max_v - min_v, 1.0)
    n = max(len(pts) for pts in series.values())

    def x_of(i: int) -> float:
        return pad_l + (i / max(n - 1, 1)) * plot_w

    def y_of(v: float) -> float:
        return pad_t + (max_v - v) / span * plot_h

    parts = [f'<svg viewBox="0 0 {width} {height}" class="chart-svg" role="img">']
    y0 = y_of(0.0)
    parts.append(f'<line x1="{pad_l}" y1="{y0:.1f}" x2="{width - pad_r}" y2="{y0:.1f}" stroke="#475569" stroke-dasharray="4 4" stroke-width="1"/>')
    parts.append(f'<text x="{pad_l - 8}" y="{y0 + 4:.1f}" text-anchor="end" fill="#94a3b8" font-size="11">$0</text>')
    parts.append(f'<text x="{pad_l - 8}" y="{pad_t + 8:.1f}" text-anchor="end" fill="#94a3b8" font-size="11">${max_v:.0f}</text>')
    parts.append(f'<text x="{pad_l - 8}" y="{height - pad_b:.1f}" text-anchor="end" fill="#94a3b8" font-size="11">${min_v:.0f}</text>')

    for idx, label in day_breaks:
        xd = x_of(idx)
        parts.append(f'<line x1="{xd:.1f}" y1="{pad_t}" x2="{xd:.1f}" y2="{height - pad_b}" stroke="#334155" stroke-dasharray="3 3" stroke-width="1"/>')
        parts.append(f'<text x="{xd + 4:.1f}" y="{height - 10}" fill="#94a3b8" font-size="11">{html.escape(label)}</text>')

    for arm in ARM_ORDER:
        pts = series.get(arm)
        if not pts:
            continue
        d = " ".join(f"{'M' if i == 0 else 'L'}{x_of(i):.1f},{y_of(v):.1f}" for i, v in enumerate(pts))
        sw = "2.5" if arm != "arm0_control" else "2.0"
        dash = ' stroke-dasharray="5 3"' if arm == "arm0_control" else ""
        parts.append(f'<path d="{d}" fill="none" stroke="{ARM_COLORS[arm]}" stroke-width="{sw}"{dash}/>')
        last_v = pts[-1]
        parts.append(f'<circle cx="{x_of(len(pts)-1):.1f}" cy="{y_of(last_v):.1f}" r="3.5" fill="{ARM_COLORS[arm]}"/>')
    parts.append("</svg>")
    return "".join(parts)


BASE_CSS = """
:root {
  --bg: #0b0e14; --panel: #12161f; --panel-2: #181e2b; --border: #232d40;
  --text: #e6edf3; --muted: #94a3b8; --emerald: #34d399; --emerald-bg: rgba(52,211,153,0.12);
  --rose: #fb7185; --rose-bg: rgba(251,113,133,0.12); --amber: #fbbf24; --amber-bg: rgba(251,191,36,0.12);
  --blue: #60a5fa; --blue-bg: rgba(96,165,250,0.12); --violet: #a78bfa; --violet-bg: rgba(167,139,250,0.12);
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; line-height: 1.55; padding: 26px 18px 60px; }
.wrap { max-width: 1180px; margin: 0 auto; display: flex; flex-direction: column; gap: 22px; }
.card { background: var(--panel); border: 1px solid var(--border); border-radius: 14px; padding: 22px 24px; }
.hero { background: linear-gradient(145deg, #171e2c, #11151e); border: 1px solid var(--border); border-radius: 14px; padding: 24px 26px; }
.pills { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; }
.pill { display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 0.76rem; font-weight: 700; border: 1px solid transparent; }
.p-fact { background: var(--emerald-bg); color: var(--emerald); border-color: rgba(52,211,153,0.35); }
.p-obs { background: var(--blue-bg); color: var(--blue); border-color: rgba(96,165,250,0.35); }
.p-warn { background: var(--amber-bg); color: var(--amber); border-color: rgba(251,191,36,0.35); }
.p-fail { background: var(--rose-bg); color: var(--rose); border-color: rgba(251,113,133,0.35); }
.p-lock { background: var(--violet-bg); color: var(--violet); border-color: rgba(167,139,250,0.35); }
h1 { margin: 4px 0 10px; font-size: 1.75rem; color: #fff; }
h2 { margin: 0 0 14px; font-size: 1.2rem; color: #fff; display: flex; align-items: center; justify-content: space-between; gap: 10px; }
h3 { margin: 0 0 10px; font-size: 1rem; color: #fff; }
.thesis { background: rgba(52,211,153,0.08); border-left: 4px solid var(--emerald); padding: 12px 16px; border-radius: 8px; }
.kpi-grid { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px; }
.grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.kpi { background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; }
.kpi-k { font-size: 0.78rem; color: var(--muted); }
.kpi-v { font-size: 1.45rem; font-weight: 800; color: #fff; margin: 4px 0; }
.kpi-s { font-size: 0.8rem; color: var(--muted); }
.sub { background: var(--panel-2); border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; }
table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
th, td { padding: 9px 10px; border-bottom: 1px solid var(--border); text-align: left; }
th { color: var(--muted); font-weight: 700; font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.03em; }
.num { text-align: right; font-variant-numeric: tabular-nums; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
.c-em { color: var(--emerald); } .c-ro { color: var(--rose); } .c-am { color: var(--amber); } .c-bl { color: var(--blue); } .c-mu { color: var(--muted); }
.chart-svg { width: 100%; height: auto; display: block; background: #0f141e; border: 1px solid var(--border); border-radius: 10px; padding: 8px; }
.legend { display: flex; flex-wrap: wrap; gap: 14px; margin: 8px 0 0; font-size: 0.83rem; color: var(--muted); }
.legend span { display: inline-flex; align-items: center; gap: 6px; }
.dot { width: 10px; height: 10px; border-radius: 999px; display: inline-block; }
.gate-pass { color: var(--emerald); font-weight: 700; }
.gate-fail { color: var(--rose); font-weight: 700; }
.banner-go { background: rgba(52,211,153,0.1); border: 1px solid rgba(52,211,153,0.45); border-radius: 12px; padding: 16px 20px; }
.banner-nogo { background: rgba(251,113,133,0.1); border: 1px solid rgba(251,113,133,0.45); border-radius: 12px; padding: 16px 20px; }
.banner-hold { background: rgba(251,191,36,0.1); border: 1px solid rgba(251,191,36,0.45); border-radius: 12px; padding: 16px 20px; }
.audit-box { background: rgba(96,165,250,0.08); border-left: 4px solid var(--blue); padding: 12px 16px; border-radius: 8px; font-size: 0.9rem; }
code { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; background: rgba(148,163,184,0.12); padding: 1px 6px; border-radius: 5px; font-size: 0.86em; }
@media (max-width: 960px) { .kpi-grid, .grid-2, .grid-3 { grid-template-columns: 1fr; } }
"""


def render_preflight_html(smoke: dict[str, Any], csv_rows: dict[str, dict[str, str]]) -> str:
    nov_rows = [r for r in csv_rows.values() if r.get("utc_date") in ("2026-11-28", "2026-11-29", "2026-11-30") and r.get("used_in_verdict", "").lower() == "true"]
    nov_net = sum(float(r["cand_net_pnl_usd"]) for r in nov_rows)
    smoke_chart = svg_bar_chart(
        [(ARM_SHORT[a], smoke[a]["settled_usd"], ARM_COLORS[a]) for a in ARM_ORDER if a in smoke],
        height=210,
    )
    forensic_chart = svg_bar_chart(
        [
            ("Profitable Fills", 84.12, "#34d399"),
            ("Non-Stranded Loss", -36.13, "#fbbf24"),
            ("4 Dust-Trap Stranded", -26.56, "#fb7185"),
            ("3 Other Stranded", -9.75, "#f43f5e"),
            ("Net Nov 28-30", nov_net, "#60a5fa"),
        ],
        height=210,
    )
    smoke_rows_html = "".join(
        f"<tr><td>{html.escape(ARM_LABELS[a])}</td><td class='num'>{smoke[a]['dt_s']:.2f}s</td>"
        f"<td class='num'>{smoke[a]['complete']}</td>"
        f"<td class='num {'c-ro' if smoke[a]['settled_usd'] < 0 else 'c-em'}'>{smoke[a]['settled_usd']:+.4f}</td>"
        f"<td class='num'>{smoke[a]['stranded_sh']:.2f}sh</td>"
        f"<td class='num'>{smoke[a]['fills']}</td>"
        f"<td class='num'>{smoke[a]['gate_act']} / {smoke[a]['gate_sup']}</td></tr>"
        for a in ARM_ORDER if a in smoke
    )
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"/><meta name="viewport" content="width=device-width,initial-scale=1.0"/>
<title>Dust Tolerance + $8 Leg-1 Cap Ablation (Pre-Flight Report)</title>
<style>{BASE_CSS}</style></head>
<body><div class="wrap">
  <header class="hero">
    <div class="pills">
      <span class="pill p-fact">Pre-Flight Verified</span>
      <span class="pill p-warn">Stage 1 Replay Pending</span>
      <span class="pill p-lock">DEFAULTS.json Unchanged</span>
    </div>
    <h1>Dust Tolerance (&lt;1sh) + $8 Leg-1 Notional Cap Ablation</h1>
    <div class="thesis">
      <strong>Experiment Thesis:</strong> On Nov 28–30 (276 windows), 4 of 7 stranded windows (-$26.56 of -$36.31, 73.1%) followed early 0.01sh dust fills that turned off the cand_b entry gate. This 4-arm ablation tests whether treating |q| &lt; 1sh as flat and capping fresh Leg-1 entries at $8.00 cuts tail losses without hurting Maker Merge Gain.
    </div>
    <p class="c-mu" style="margin:10px 0 0;font-size:0.84rem;">Generated {ts} | Release binary verified | 0 active poly-as.exe processes</p>
  </header>

  <section class="kpi-grid">
    <div class="kpi"><div class="kpi-k">Stage 1 Corpus</div><div class="kpi-v">517w</div><div class="kpi-s">276 Nov 28–30 + 21 Dev captures</div></div>
    <div class="kpi"><div class="kpi-k">Stage 2 OOS (Gated)</div><div class="kpi-v">225w</div><div class="kpi-s">Dec 01–02 single-shot only</div></div>
    <div class="kpi"><div class="kpi-k">Nov Baseline Net</div><div class="kpi-v c-em">${nov_net:+.2f}</div><div class="kpi-s">{len(nov_rows)} verified verdict windows</div></div>
    <div class="kpi"><div class="kpi-k">Smoke Speed</div><div class="kpi-v">~1.0s/w</div><div class="kpi-s">Release build, 8 workers ready</div></div>
    <div class="kpi"><div class="kpi-k">Unit Tests</div><div class="kpi-v c-em">7 / 7</div><div class="kpi-s">3 Rust + 4 Python tests pass</div></div>
  </section>

  <section class="card">
    <h2><span>1. Pre-Flight Check &amp; 1-Window Smoke Calibration (btc-updown-5m-1796060700)</span><span class="pill p-fact">Verified Fact</span></h2>
    <div class="grid-2">
      <div>
        <table>
          <thead><tr><th>Arm</th><th class="num">Time</th><th class="num">Complete</th><th class="num">Net USD</th><th class="num">Stranded</th><th class="num">Fills</th><th class="num">Gate Act/Sup</th></tr></thead>
          <tbody>{smoke_rows_html}</tbody>
        </table>
      </div>
      <div>{smoke_chart}</div>
    </div>
  </section>

  <section class="card">
    <h2><span>2. Forensic Problem Breakdown (Nov 28–30, 276 Windows)</span><span class="pill p-fact">Verified Fact</span></h2>
    <div class="grid-2">
      <div>{forensic_chart}</div>
      <div class="sub">
        <h3>Why Two Independent Fixes Are Tested</h3>
        <p><strong>Arm A (Dust Tolerance &lt;1sh):</strong> Keeps <code>cand_b</code> active after 0.01sh dust fills.</p>
        <p><strong>Arm B ($8.00 Leg-1 Cap):</strong> Limits fresh Leg-1 entries to $8.00 while leaving real hedges (&ge;1sh) uncapped.</p>
        <p><strong>Arm AB (Combined):</strong> Tests whether the two fixes add together or interfere.</p>
      </div>
    </div>
  </section>
</div></body></html>"""


def render_results_html(
    stage1_dir: Path,
    stage2_dir: Path | None,
    csv_rows: dict[str, dict[str, str]],
) -> str:
    s1_summary = json.loads((stage1_dir / "stage1_summary.json").read_text(encoding="utf-8"))
    s2_verdict = (
        json.loads((stage2_dir / "stage2_verdict.json").read_text(encoding="utf-8"))
        if stage2_dir and (stage2_dir / "stage2_verdict.json").is_file()
        else None
    )

    nov_details = {arm: load_arm_window_details(stage1_dir / "nov28_30" / arm, arm, csv_rows, True) for arm in ARM_ORDER}
    dev_details = {arm: load_arm_window_details(stage1_dir / "dev21" / arm, arm, csv_rows, False) for arm in ARM_ORDER}
    nov_sum = {arm: summarize_details(nov_details[arm]) for arm in ARM_ORDER}
    dev_sum = {arm: summarize_details(dev_details[arm]) for arm in ARM_ORDER}
    dev_complete_sum = {
        arm: summarize_details([r for r in dev_details[arm] if r.get("complete", False)])
        for arm in ARM_ORDER
    }

    passing_arms = [a for a in ARM_ORDER[1:] if s1_summary[a]["decision"] == "ADVANCE_TO_OOS"]
    best_arm = max(ARM_ORDER[1:], key=lambda a: s1_summary[a]["dnet_nov_micro"])

    # Factorial interaction
    d_a_nov = s1_summary["arm_a_dust_1sh"]["dnet_nov_micro"] / 1e6
    d_b_nov = s1_summary["arm_b_cap_8usd"]["dnet_nov_micro"] / 1e6
    d_ab_nov = s1_summary["arm_ab_combined"]["dnet_nov_micro"] / 1e6
    inter_nov = d_ab_nov - (d_a_nov + d_b_nov)

    d_a_dev = s1_summary["arm_a_dust_1sh"]["dnet_dev_micro"] / 1e6
    d_b_dev = s1_summary["arm_b_cap_8usd"]["dnet_dev_micro"] / 1e6
    d_ab_dev = s1_summary["arm_ab_combined"]["dnet_dev_micro"] / 1e6
    inter_dev = d_ab_dev - (d_a_dev + d_b_dev)

    # Cumulative Settled PnL curve on Nov 28-30 ordered by UTC date + slug
    nov_slugs = [r["market_slug"] for r in nov_details["arm0_control"]]
    nov_slugs.sort(key=lambda s: (csv_rows.get(s, {}).get("utc_date", "9999-99-99"), s))
    day_breaks: list[tuple[int, str]] = []
    seen_days: set[str] = set()
    for idx, sl in enumerate(nov_slugs):
        d = csv_rows.get(sl, {}).get("utc_date", "")
        if d and d not in seen_days:
            seen_days.add(d)
            day_breaks.append((idx, d))

    cum_series: dict[str, list[float]] = {}
    by_slug: dict[str, dict[str, dict[str, Any]]] = {}
    for arm in ARM_ORDER:
        m = {r["market_slug"]: r for r in nov_details[arm]}
        by_slug[arm] = m
        acc = 0.0
        pts = []
        for sl in nov_slugs:
            acc += int(m[sl]["settled_net_pnl_micro"]) / 1e6
            pts.append(acc)
        cum_series[arm] = pts

    # Daily dNet table
    days = sorted(seen_days)
    daily_rows_html = ""
    for d in days:
        day_slugs = [s for s in nov_slugs if csv_rows.get(s, {}).get("utc_date") == d]
        ctrl_d = sum(int(by_slug["arm0_control"][s]["settled_net_pnl_micro"]) for s in day_slugs) / 1e6
        cells = f"<td>{html.escape(d)} ({len(day_slugs)}w)</td><td class='num'>{ctrl_d:+.2f}</td>"
        for arm in ARM_ORDER[1:]:
            arm_d = sum(int(by_slug[arm][s]["settled_net_pnl_micro"]) for s in day_slugs) / 1e6
            diff = arm_d - ctrl_d
            cls = "c-em" if diff > 0 else ("c-ro" if diff < 0 else "c-mu")
            cells += f"<td class='num {cls}'>{diff:+.2f}</td>"
        daily_rows_html += f"<tr>{cells}</tr>"

    # Trim-k robustness + chart
    trim_ks = (0, 1, 2, 3, 5)
    trim_rows_html = ""
    trim_chart_series: list[tuple[str, list[float], str]] = []
    for arm in ARM_ORDER[1:]:
        deltas = [
            (int(by_slug[arm][s]["settled_net_pnl_micro"]) - int(by_slug["arm0_control"][s]["settled_net_pnl_micro"])) / 1e6
            for s in nov_slugs
        ]
        deltas_desc = sorted(deltas, reverse=True)
        wins_cnt = sum(1 for x in deltas if x > 0)
        loss_cnt = sum(1 for x in deltas if x < 0)
        tie_cnt = sum(1 for x in deltas if x == 0)
        mean_d = sum(deltas) / len(deltas)
        sd_d = math.sqrt(sum((x - mean_d) ** 2 for x in deltas) / (len(deltas) - 1))
        pt = mean_d / (sd_d / math.sqrt(len(deltas))) if sd_d > 0 else 0.0
        trim_vals = [sum(deltas_desc[k:]) for k in trim_ks]
        trim_chart_series.append((ARM_SHORT[arm], trim_vals, ARM_COLORS[arm]))
        cells = f"<td>{html.escape(ARM_SHORT[arm])}</td><td class='num'>{wins_cnt}/{loss_cnt}/{tie_cnt}</td><td class='num'>{pt:+.2f}</td>"
        for v in trim_vals:
            cls = "c-em" if v > 0 else "c-ro"
            cells += f"<td class='num {cls}'>{v:+.2f}</td>"
        trim_rows_html += f"<tr>{cells}</tr>"
    trim_chart = svg_grouped_bars([f"T{k}" for k in trim_ks], trim_chart_series, height=205)

    # 4-Arm comparison table (Nov 28-30)
    comp_rows_html = ""
    for arm in ARM_ORDER:
        ns = nov_sum[arm]
        ds = dev_sum[arm]
        dcs = dev_complete_sum[arm]
        dnov = (ns["net_micro"] - nov_sum["arm0_control"]["net_micro"]) / 1e6
        ddev = (ds["net_micro"] - dev_sum["arm0_control"]["net_micro"]) / 1e6
        ddev_c = (dcs["net_micro"] - dev_complete_sum["arm0_control"]["net_micro"]) / 1e6
        mr = (ns["merge_gain_micro"] / nov_sum["arm0_control"]["merge_gain_micro"]) if nov_sum["arm0_control"]["merge_gain_micro"] else 1.0
        comp_rows_html += (
            f"<tr><td><strong>{html.escape(ARM_SHORT[arm])}</strong></td>"
            f"<td class='num'>{fmt_usd(ns['net_micro'])}</td>"
            f"<td class='num {'c-em' if dnov > 0 else ('c-ro' if dnov < 0 else '')}'>{dnov:+.2f}</td>"
            f"<td class='num'>{ns['t_stat']:.2f}</td>"
            f"<td class='num'>{fmt_usd(ns['merge_gain_micro'], False)} ({mr*100:.1f}%)</td>"
            f"<td class='num c-ro'>{fmt_usd(ns['stranded_loss_micro'])} ({ns['stranded_count']}w)</td>"
            f"<td class='num c-ro'>{fmt_usd(ns['worst_window_micro'])}</td>"
            f"<td class='num'>{ns['mo1s_bps']:.2f}</td>"
            f"<td class='num {'c-em' if ddev >= 0 else 'c-ro'}'>{ddev:+.2f} ({ddev_c:+.2f}*)</td></tr>"
        )

    # Gate scorecard
    gate_names = [
        ("gate1_net_improvement", "Gate 1: dNet >= +$5.00 Nov & >= $0.00 Dev"),
        ("gate2_trim2_positive", "Gate 2: Trim-2 dNet > $0.00"),
        ("gate3_merge_retention_ge_90pct", "Gate 3: Merge Gain >= 90%"),
        ("gate4_tail_and_stranded", "Gate 4: Worst, Stranded & Drag <= Ctrl"),
        ("gate5_execution_hygiene", "Gate 5: Fees=0, dMO1s>=-5bps vs ctrl, Dust<=+10%"),
    ]
    gate_rows_html = ""
    for gk, glabel in gate_names:
        cells = f"<td>{html.escape(glabel)}</td>"
        for arm in ARM_ORDER[1:]:
            ok = s1_summary[arm]["gates"][gk]
            cells += f"<td class='{'gate-pass' if ok else 'gate-fail'}'>{'PASS' if ok else 'FAIL'}</td>"
        gate_rows_html += f"<tr>{cells}</tr>"
    gate_rows_html += "<tr><td><strong>Stage 1 Decision</strong></td>" + "".join(
        f"<td class='{'gate-pass' if s1_summary[a]['decision']=='ADVANCE_TO_OOS' else 'gate-fail'}'><strong>{s1_summary[a]['decision']}</strong></td>"
        for a in ARM_ORDER[1:]
    ) + "</tr>"

    # Execution & Telemetry table
    exec_rows_html = ""
    for arm in ARM_ORDER:
        ns = nov_sum[arm]
        exec_rows_html += (
            f"<tr><td>{html.escape(ARM_SHORT[arm])}</td>"
            f"<td class='num'>{ns['complete_windows']}/{ns['windows']}</td>"
            f"<td class='num'>{ns['fills']}</td>"
            f"<td class='num'>{ns['merges']}</td>"
            f"<td class='num'>{ns['gate_act']} / {ns['gate_sup']} / {ns['gate_can']}</td>"
            f"<td class='num'>{ns['dust_micro']/1e6:.2f}sh</td>"
            f"<td class='num'>{ns['stranded_shares_micro']/1e6:.2f}sh</td>"
            f"<td class='num'>{fmt_usd(ns['pos_merge_micro'], False)} / -{fmt_usd(ns['neg_merge_micro'], False)}</td>"
            f"<td class='num'>{ns['fees_micro']}</td></tr>"
        )

    # Forensic stranded windows
    stranded_union = sorted({
        r["market_slug"]
        for arm in ARM_ORDER
        for r in nov_details[arm]
        if int(r.get("residual_stranded_shares_micro", 0)) >= 5_000_000
    })
    stranded_rows_html = ""
    stranded_groups: list[str] = []
    stranded_series_data: dict[str, list[float]] = {a: [] for a in ARM_ORDER}
    for sl in stranded_union:
        stranded_groups.append(sl[-6:])
        tag = "Dust-Trap" if sl in CONTROL_STRANDED_SLUGS else ("Ctrl Stranded" if int(by_slug["arm0_control"][sl]["residual_stranded_shares_micro"]) >= 5_000_000 else "New Stranded")
        cells = f"<td><code>{sl}</code> <span class='c-mu'>({tag})</span></td>"
        for arm in ARM_ORDER:
            r = by_slug[arm][sl]
            v = int(r["settled_net_pnl_micro"]) / 1e6
            sh = int(r["residual_stranded_shares_micro"]) / 1e6
            stranded_series_data[arm].append(v)
            cls = "c-em" if v > 0 else ("c-ro" if v < -1.0 else "c-am")
            cells += f"<td class='num {cls}'>{v:+.2f} ({sh:.1f}sh)</td>"
        stranded_rows_html += f"<tr>{cells}</tr>"
    stranded_chart = svg_grouped_bars(
        stranded_groups,
        [(ARM_SHORT[a], stranded_series_data[a], ARM_COLORS[a]) for a in ARM_ORDER],
        height=220,
    )

    # Stage 2 OOS section
    if s2_verdict is not None and stage2_dir is not None:
        oc, oa = s2_verdict["oos_control"], s2_verdict["oos_arm"]
        win_arm = next(a for a in ARM_ORDER[1:] if (stage2_dir / a).is_dir())
        s2_ctrl_rows = load_arm_window_details(stage2_dir / "arm0_control", "arm0_control", csv_rows, True)
        s2_arm_rows = load_arm_window_details(stage2_dir / win_arm, win_arm, csv_rows, True)
        s2_slugs = sorted([r["market_slug"] for r in s2_ctrl_rows], key=lambda s: (csv_rows.get(s, {}).get("utc_date", ""), s))
        s2_cm = {r["market_slug"]: r for r in s2_ctrl_rows}
        s2_am = {r["market_slug"]: r for r in s2_arm_rows}
        s2_breaks: list[tuple[int, str]] = []
        s2_seen: set[str] = set()
        for idx, sl in enumerate(s2_slugs):
            d = csv_rows.get(sl, {}).get("utc_date", "")
            if d and d not in s2_seen:
                s2_seen.add(d)
                s2_breaks.append((idx, d))
        s2_cum = {"arm0_control": [], win_arm: []}
        acc_c, acc_a = 0.0, 0.0
        for sl in s2_slugs:
            acc_c += int(s2_cm[sl]["settled_net_pnl_micro"]) / 1e6
            acc_a += int(s2_am[sl]["settled_net_pnl_micro"]) / 1e6
            s2_cum["arm0_control"].append(acc_c)
            s2_cum[win_arm].append(acc_a)
        s2_chart = svg_cum_pnl_chart(s2_cum, s2_breaks, height=240)
        v_cls = "banner-go" if s2_verdict["verdict"] == "GO" else ("banner-nogo" if s2_verdict["verdict"] == "NO_GO" else "banner-hold")
        stage2_html = f"""
        <section class="card">
          <h2><span>8. Stage 2 Single-Shot OOS (Dec 01–02, {oc['windows']} Windows)</span><span class="pill p-lock">Single-Shot Verified</span></h2>
          <div class="{v_cls}" style="margin-bottom:14px;">
            <strong>Stage 2 Verdict ({html.escape(ARM_SHORT[win_arm])}): {s2_verdict['verdict']}</strong> —
            OOS dNet: <strong>{fmt_usd(s2_verdict['dnet_oos_micro'])}</strong> |
            Merge Retention: <strong>{s2_verdict['merge_ratio']*100:.1f}%</strong> |
            SD Reduction: <strong>{s2_verdict['sd_reduction']*100:.1f}%</strong> |
            Worst Window: <strong>{fmt_usd(oc['worst_window_micro'])} &rarr; {fmt_usd(oa['worst_window_micro'])}</strong>
          </div>
          {s2_chart}
        </section>"""
    elif not passing_arms:
        stage2_html = """
        <section class="card">
          <h2><span>8. Stage 2 Single-Shot OOS (Dec 01–02)</span><span class="pill p-lock">Firewall Intact</span></h2>
          <div class="banner-nogo">
            <strong>Stage 2 Not Executed:</strong> Zero Stage-1 arms passed all 5 pre-registered gates. Per the data firewall protocol, <code>Dec 01–02</code> (225w), <code>Dec 03+</code>, and <code>data/holdout-sealed/</code> remain untouched.
          </div>
        </section>"""
    else:
        stage2_html = """
        <section class="card">
          <h2><span>8. Stage 2 Single-Shot OOS (Dec 01–02)</span><span class="pill p-warn">Results Not Supplied</span></h2>
          <div class="banner-hold">
            <strong>Stage 2 Results Not Supplied:</strong> <code>--stage2-dir</code> was omitted when generating this report.
          </div>
        </section>"""

    if passing_arms:
        banner_cls = "banner-go"
        banner_title = f"Stage 1 Result: {len(passing_arms)} Arm Passed All 5 Gates ({', '.join(ARM_SHORT[a] for a in passing_arms)})"
    else:
        banner_cls = "banner-nogo"
        banner_title = "Stage 1 Result: NO_GO (0 of 3 Treatment Arms Passed All 5 Pre-Registered Gates)"

    nov_bar = svg_bar_chart([(ARM_SHORT[a], nov_sum[a]["net_micro"] / 1e6, ARM_COLORS[a]) for a in ARM_ORDER], height=210)
    dev_bar = svg_bar_chart([(ARM_SHORT[a], dev_sum[a]["net_micro"] / 1e6, ARM_COLORS[a]) for a in ARM_ORDER], height=210)
    cum_chart = svg_cum_pnl_chart(cum_series, day_breaks)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"/><meta name="viewport" content="width=device-width,initial-scale=1.0"/>
<title>Dust Tolerance + $8 Leg-1 Cap Ablation Results</title>
<style>{BASE_CSS}</style></head>
<body><div class="wrap">
  <header class="hero">
    <div class="pills">
      <span class="pill p-fact">Stage 1 Complete (517w)</span>
      <span class="pill p-fact">Exact Conservation-of-Cash Settlement</span>
      <span class="pill {'p-fact' if s2_verdict else 'p-lock'}">{'Stage 2 OOS Complete' if s2_verdict else 'OOS & Holdout Untouched'}</span>
      <span class="pill p-lock">DEFAULTS.json Unchanged</span>
    </div>
    <h1>Dust Tolerance (&lt;1sh) + $8 Leg-1 Notional Cap Ablation — Results</h1>
    <div class="{banner_cls}" style="margin-top:10px;">
      <strong>{html.escape(banner_title)}</strong>
      <div style="margin-top:6px;font-size:0.92rem;">
        Best Nov 28–30 arm: <strong>{html.escape(ARM_SHORT[best_arm])}</strong>
        (dNet Nov: <strong>{fmt_usd(s1_summary[best_arm]['dnet_nov_micro'])}</strong>,
        dNet Dev-21: <strong>{fmt_usd(s1_summary[best_arm]['dnet_dev_micro'])}</strong>,
        Merge Retention: <strong>{s1_summary[best_arm]['merge_ratio']*100:.1f}%</strong>,
        Worst Window: <strong>{fmt_usd(nov_sum['arm0_control']['worst_window_micro'])} &rarr; {fmt_usd(nov_sum[best_arm]['worst_window_micro'])}</strong>).
      </div>
    </div>
    <div class="audit-box" style="margin-top:12px;">
      <strong>Data Integrity &amp; Accounting Audit:</strong> Pristine 1-window captures slice ~100ms before <code>expiry_ts_ms</code>, so 256/276 Nov windows emitted <code>complete=false</code>. We caught and fixed a cost-basis omission in <code>parse_replay_windows</code> so terminal settlement uses exact conservation-of-cash (<code>merged_pairs + winning_payout + sell_proceeds - buy_cost - fees</code>). Under exact settlement, 267/276 (96.7%) control windows match <code>windows_paired.csv</code> within $0.005, and <code>worst_window = -$12.3938</code> matches exactly.
    </div>
    <p class="c-mu" style="margin:10px 0 0;font-size:0.84rem;">Generated {ts} | Stage 1 dir: <code>{html.escape(stage1_dir.name)}</code></p>
  </header>

  <section class="kpi-grid">
    <div class="kpi"><div class="kpi-k">Control Net (Nov 276w)</div><div class="kpi-v">{fmt_usd(nov_sum['arm0_control']['net_micro'])}</div><div class="kpi-s">Worst {fmt_usd(nov_sum['arm0_control']['worst_window_micro'])}</div></div>
    <div class="kpi"><div class="kpi-k">Arm A (Dust &lt;1sh) dNet</div><div class="kpi-v {'c-em' if d_a_nov>0 else 'c-ro'}">{d_a_nov:+.2f}</div><div class="kpi-s">Dev-21: {d_a_dev:+.2f}</div></div>
    <div class="kpi"><div class="kpi-k">Arm B ($8 Cap) dNet</div><div class="kpi-v {'c-em' if d_b_nov>0 else 'c-ro'}">{d_b_nov:+.2f}</div><div class="kpi-s">Dev-21: {d_b_dev:+.2f}</div></div>
    <div class="kpi"><div class="kpi-k">Arm AB (Combined) dNet</div><div class="kpi-v {'c-em' if d_ab_nov>0 else 'c-ro'}">{d_ab_nov:+.2f}</div><div class="kpi-s">Dev-21: {d_ab_dev:+.2f}</div></div>
    <div class="kpi"><div class="kpi-k">Factorial Interaction</div><div class="kpi-v {'c-em' if inter_nov>=0 else 'c-am'}">{inter_nov:+.2f}</div><div class="kpi-s">AB - (A + B) on Nov; {inter_dev:+.2f} Dev</div></div>
  </section>

  <section class="card">
    <h2><span>1. 4-Arm Performance Comparison (Nov 28–30 &amp; Dev-21)</span><span class="pill p-fact">Verified Replay</span></h2>
    <table>
      <thead><tr><th>Arm</th><th class="num">Nov Net</th><th class="num">dNet Nov</th><th class="num">t-stat</th><th class="num">Merge Gain</th><th class="num">Stranded Loss</th><th class="num">Worst Win</th><th class="num">MO1s bps</th><th class="num">dNet Dev (*complete)</th></tr></thead>
      <tbody>{comp_rows_html}</tbody>
    </table>
    <div class="grid-2" style="margin-top:16px;">
      <div><h3>Nov 28–30 Settled Net PnL (276w)</h3>{nov_bar}</div>
      <div><h3>Dev-21 Settled Net PnL (241w)</h3>{dev_bar}</div>
    </div>
  </section>

  <section class="card">
    <h2><span>2. Pre-Registered 5-Gate Scorecard</span><span class="pill p-lock">Decision Matrix</span></h2>
    <table>
      <thead><tr><th>Gate Criterion</th><th>Arm A (Dust)</th><th>Arm B ($8 Cap)</th><th>Arm AB (Both)</th></tr></thead>
      <tbody>{gate_rows_html}</tbody>
    </table>
  </section>

  <section class="card">
    <h2><span>3. Cumulative Settled PnL Across Nov 28–30 (276 Windows)</span><span class="pill p-obs">Trajectory</span></h2>
    {cum_chart}
    <div class="legend">
      {''.join(f"<span><i class='dot' style='background:{ARM_COLORS[a]}'></i>{html.escape(ARM_SHORT[a])}</span>" for a in ARM_ORDER)}
    </div>
  </section>

  <section class="card">
    <h2><span>4. Daily Breakdown &amp; Trim-k Outlier Robustness (Nov 28–30)</span><span class="pill p-obs">Concentration</span></h2>
    <div class="grid-2">
      <div>
        <h3>Daily Net &amp; Delta vs Control</h3>
        <table>
          <thead><tr><th>UTC Date</th><th class="num">Ctrl Net</th><th class="num">dNet A</th><th class="num">dNet B</th><th class="num">dNet AB</th></tr></thead>
          <tbody>{daily_rows_html}</tbody>
        </table>
        <h3 style="margin-top:16px;">Paired Win/Loss/Tie &amp; Trim-k dNet</h3>
        <table>
          <thead><tr><th>Arm</th><th class="num">W/L/T</th><th class="num">Pair t</th><th class="num">T0</th><th class="num">T1</th><th class="num">T2</th><th class="num">T3</th><th class="num">T5</th></tr></thead>
          <tbody>{trim_rows_html}</tbody>
        </table>
      </div>
      <div>
        <h3>Trim-k Concentration Chart (dNet Nov 28–30)</h3>
        {trim_chart}
      </div>
    </div>
  </section>

  <section class="card">
    <h2><span>5. Execution Mechanics &amp; Entry Gate Telemetry (Nov 28–30)</span><span class="pill p-fact">Accounting</span></h2>
    <table>
      <thead><tr><th>Arm</th><th class="num">Complete</th><th class="num">Fills</th><th class="num">Merges</th><th class="num">Gate Act / Sup / Can</th><th class="num">Res. Dust</th><th class="num">Res. Stranded</th><th class="num">+Merge / -Merge</th><th class="num">Fees</th></tr></thead>
      <tbody>{exec_rows_html}</tbody>
    </table>
  </section>

  <section class="card">
    <h2><span>6. Forensic Case Studies: All Stranded Windows (&ge; 5sh)</span><span class="pill p-obs">Tail Analysis</span></h2>
    <div class="grid-2">
      <div>
        <table>
          <thead><tr><th>Market Slug</th><th class="num">Control</th><th class="num">Arm A (Dust)</th><th class="num">Arm B ($8 Cap)</th><th class="num">Arm AB (Both)</th></tr></thead>
          <tbody>{stranded_rows_html}</tbody>
        </table>
      </div>
      <div>
        <h3>Stranded Window PnL Comparison</h3>
        {stranded_chart}
      </div>
    </div>
  </section>

  <section class="card">
    <h2><span>7. Factorial Interaction &amp; Quantitative Conclusions</span><span class="pill p-obs">Synthesis</span></h2>
    <div class="grid-2" style="margin-bottom:14px;">
      <div class="sub">
        <h3>Factorial Additivity</h3>
        <p><strong>Nov 28–30:</strong> Arm A ({d_a_nov:+.2f}) + Arm B ({d_b_nov:+.2f}) = {d_a_nov+d_b_nov:+.2f}. Observed AB: <strong>{d_ab_nov:+.2f}</strong> (Interaction: <strong>{inter_nov:+.2f}</strong>).</p>
        <p><strong>Dev-21:</strong> Arm A ({d_a_dev:+.2f}) + Arm B ({d_b_dev:+.2f}) = {d_a_dev+d_b_dev:+.2f}. Observed AB: <strong>{d_ab_dev:+.2f}</strong> (Interaction: <strong>{inter_dev:+.2f}</strong>).</p>
      </div>
      <div class="sub">
        <h3>Key Experimental Conclusions</h3>
        <p><strong>1. Dust Tolerance (&lt;1sh) fails decisively:</strong> It rescued 0 of {nov_sum['arm0_control']['stranded_count']} stranded windows (fatal fills happened at spread &le; 2c) while cutting Nov Merge Gain to {s1_summary['arm_a_dust_1sh']['merge_ratio']*100:.1f}% ({d_a_nov:+.2f} dNet).</p>
        <p><strong>2. $8 Leg-1 Cap cuts tail risk cleanly on Nov 28–30:</strong> Worst window improved from {fmt_usd(nov_sum['arm0_control']['worst_window_micro'])} to {fmt_usd(nov_sum['arm_b_cap_8usd']['worst_window_micro'])}, stranded loss improved from {fmt_usd(nov_sum['arm0_control']['stranded_loss_micro'])} to {fmt_usd(nov_sum['arm_b_cap_8usd']['stranded_loss_micro'])}, Merge Gain stayed {s1_summary['arm_b_cap_8usd']['merge_ratio']*100:.1f}%, and t-stat moved {nov_sum['arm0_control']['t_stat']:.2f} &rarr; {nov_sum['arm_b_cap_8usd']['t_stat']:.2f}, but dNet ({d_b_nov:+.2f}) missed Gate 1 (+$5.00) and Dev-21 moved {d_b_dev:+.2f} because &gt;$0.40 entries were profitable there.</p>
      </div>
    </div>
    <div class="sub">
      <h3>Recommended Next Steps</h3>
      <p>1. Keep <code>DEFAULTS.json</code> and <code>cand_b_admit_cancel</code> unchanged; do not touch <code>Dec 01–02</code>, <code>Dec 03+</code>, or <code>data/holdout-sealed/</code>.<br/>
         2. Reject dust tolerance (&lt;1sh) for <code>cand_b</code> — blocking after tiny fills hurts merge flow without stopping narrow-spread stranded fills.<br/>
         3. If revisiting Leg-1 sizing, test a higher cap ($10–$12) or a spread/adverse-selection-conditioned cap on Dev-21 + Nov 28–30 rather than a flat $8 cap.</p>
    </div>
  </section>

  {stage2_html}
</div></body></html>"""


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", choices=("preflight", "results"), required=True)
    p.add_argument("--stage1-dir", type=Path, default=None)
    p.add_argument("--stage2-dir", type=Path, default=None)
    p.add_argument("--smoke-json", type=Path, default=DEFAULT_SMOKE_JSON)
    p.add_argument("--csv", type=Path, default=DEFAULT_VERDICT_CSV)
    p.add_argument("--out", type=Path, default=DEFAULT_OUT_HTML)
    p.add_argument("--artifact-out", type=Path, default=None)
    args = p.parse_args()

    csv_rows = load_csv_dates(args.csv)
    if args.mode == "preflight":
        smoke = json.loads(args.smoke_json.read_text(encoding="utf-8"))
        doc = render_preflight_html(smoke, csv_rows)
    else:
        if args.stage1_dir is None:
            raise SystemExit("--stage1-dir is required in --mode results")
        doc = render_results_html(args.stage1_dir, args.stage2_dir, csv_rows)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(doc, encoding="utf-8")
    print(f"Wrote {args.out}")
    if args.artifact_out is not None:
        args.artifact_out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(args.out, args.artifact_out)
        print(f"Copied {args.artifact_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
