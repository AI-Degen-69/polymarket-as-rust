#!/usr/bin/env python3
"""Preview every terminal row format that `poly-as lifecycle` can print, using mock data.

Purely visual inspection tool matching `crates/cli/src/{theme.rs,width.rs,lifecycle_report.rs,lifecycle_cmd.rs}`.
Reads no captures, invokes no Rust binary, and writes no files.
"""

from __future__ import annotations

import argparse
import os
import re
import sys

# Width constants from crates/cli/src/width.rs
TERMINAL_WIDTH = 170
PHASE_RULE_WIDTH = 124
EPOCH_RULE_WIDTH = PHASE_RULE_WIDTH
RULE_WIDTH = 82

EVENT_BADGE_WIDTH = 9
PHASE_BADGE_WIDTH = 10
TIER_BADGE_WIDTH = 4
LEG_WIDTH = 21
STATUS_WIDTH = LEG_WIDTH
LATENCY_VALUE_WIDTH = 10
EPOCH_LABEL_WIDTH = 19
KV_LABEL_WIDTH = 26
CONFIG_VALUE_WIDTH = 17
SUMMARY_LABEL_WIDTH = 17
SUMMARY_VALUE_WIDTH = 18

PRICING_BUDGET_US = 25
RISK_BUDGET_US = 10
TOTAL_BUDGET_US = 100

ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")

SECTIONS = (
    "header",
    "config",
    "epoch",
    "phase",
    "tier",
    "suppr",
    "gate",
    "order",
    "exec",
    "breaker",
    "latency",
    "beat",
    "rollover",
    "summary",
    "raw",
)


def strip_ansi(s: str) -> str:
    return ANSI_RE.sub("", s)


def visible_width(s: str) -> int:
    return len(strip_ansi(s))


def pad_visible_left(s: str, width: int) -> str:
    pad = max(0, width - visible_width(s))
    return (" " * pad) + s


def pad_visible_right(s: str, width: int) -> str:
    pad = max(0, width - visible_width(s))
    return s if pad == 0 else s + (" " * pad)


def latency_us_raw(ns: int) -> str:
    whole = ns // 1_000
    frac = ns % 1_000
    if frac == 0:
        return f"{whole}us"
    digits = f"{frac:03d}".rstrip("0")
    return f"{whole}.{digits}us"


class Theme:
    def __init__(self, color: bool, unicode: bool) -> None:
        self.color = color
        self.unicode = unicode

    @classmethod
    def from_choice(cls, choice: str) -> "Theme":
        if choice == "always":
            return cls(True, True)
        if choice == "never":
            return cls(False, False)
        is_tty = sys.stdout.isatty()
        no_color = bool(os.environ.get("NO_COLOR", ""))
        enabled = is_tty and not no_color
        return cls(enabled, enabled)

    def _wrap(self, code: str, text: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if self.color else text

    def muted(self, text: str) -> str:
        return self._wrap("2", text)

    def bold(self, text: str) -> str:
        return self._wrap("1", text)

    def cyan(self, text: str) -> str:
        return self._wrap("36", text)

    def bold_cyan(self, text: str) -> str:
        return self._wrap("1;36", text)

    def green(self, text: str) -> str:
        return self._wrap("32", text)

    def bold_green(self, text: str) -> str:
        return self._wrap("1;32", text)

    def yellow(self, text: str) -> str:
        return self._wrap("33", text)

    def bold_yellow(self, text: str) -> str:
        return self._wrap("1;33", text)

    def red(self, text: str) -> str:
        return self._wrap("31", text)

    def bold_red(self, text: str) -> str:
        return self._wrap("1;31", text)

    def bold_magenta(self, text: str) -> str:
        return self._wrap("1;35", text)

    def gray(self, text: str) -> str:
        return self._wrap("90", text)

    def strikethrough(self, text: str) -> str:
        return self._wrap("2;9", text) if self.color else f"~{text}~"

    def bar(self) -> str:
        return "│" if self.unicode else "|"

    def arrow(self) -> str:
        return "➔" if self.unicode else "->"

    def ellipsis(self) -> str:
        return "…" if self.unicode else "..."

    def dot(self) -> str:
        return "·" if self.unicode else "-"

    def box_drawing(self) -> bool:
        return self.unicode

    def divider(self) -> str:
        ch = "─" if self.unicode else "-"
        return self.muted(ch * RULE_WIDTH)

    def phase_rule(self) -> str:
        ch = "─" if self.unicode else "-"
        return self.muted(ch * PHASE_RULE_WIDTH)

    def terminal_rule(self) -> str:
        ch = "─" if self.unicode else "-"
        return self.muted(ch * TERMINAL_WIDTH)

    def epoch_rule(self) -> str:
        ch = "═" if self.unicode else "="
        return self.muted(ch * EPOCH_RULE_WIDTH)

    def banner(self, title: str, subtitle: str | None = None) -> str:
        title_len = len(title)
        sub_len = (len(subtitle) + 2) if subtitle is not None else 0
        inner_width = max(RULE_WIDTH - 2, title_len + 4, sub_len)
        tl, tr, bl, br, hz, vt = (
            ("╭", "╮", "╰", "╯", "─", "│")
            if self.unicode
            else ("+", "+", "+", "+", "-", "|")
        )
        fill_top = max(0, inner_width - (title_len + 3))
        top = (
            f"{self.cyan(tl + hz)} {self.bold_cyan(title)} "
            f"{self.cyan(hz * fill_top)}{self.cyan(tr)}"
        )
        lines = [top]
        if subtitle is not None:
            pad = max(0, inner_width - (len(subtitle) + 1))
            lines.append(f"{self.cyan(vt)} {self.muted(subtitle)}{' ' * pad}{self.cyan(vt)}")
        lines.append(self.cyan(f"{bl}{hz * inner_width}{br}"))
        return "\n".join(lines)

    def section(self, title: str) -> str:
        lead, ch = ("━━", "━") if self.unicode else ("==", "=")
        fill = max(0, RULE_WIDTH - (len(title) + 4))
        return f"{self.cyan(lead)} {self.bold_cyan(title)} {self.cyan(ch * fill)}"

    def kv(self, label: str, value: str) -> str:
        return f"  {self.muted(f'{label:<22}')} {value}"

    def phase_tag_styled(self, phase: str) -> str:
        tag = {
            "ActiveQuoting": "QUOTE",
            "PreExpiryLockout": "LOCKOUT",
            "MandatoryFlatten": "FLATTEN",
            "TerminalLockout": "TERMINAL",
        }[phase]
        if phase == "ActiveQuoting":
            return self.bold_green(tag)
        if phase == "PreExpiryLockout":
            return self.bold_yellow(tag)
        if phase == "MandatoryFlatten":
            return self._wrap("38;5;208", tag)
        return self.bold_red(tag)

    def phase_badge(self, phase: str) -> str:
        raw, colored = {
            "ActiveQuoting": ("[QUOTE]", self.bold_green("[QUOTE]")),
            "PreExpiryLockout": ("[LOCKOUT]", self.bold_yellow("[LOCKOUT]")),
            "MandatoryFlatten": ("[FLATTEN]", self.bold_red("[FLATTEN]")),
            "TerminalLockout": ("[TERMINAL]", self.bold_magenta("[TERMINAL]")),
        }[phase]
        return colored + (" " * max(0, PHASE_BADGE_WIDTH - len(raw)))

    def tier_badge(self, tier: str) -> str:
        return {
            "T1": self.green("[T1]"),
            "T2": self.yellow("[T2]"),
            "T3": self.bold_yellow("[T3]"),
            "T4": self.bold_red("[T4]"),
        }[tier]

    def badge(self, kind: str) -> str:
        mapping = {
            "Fill": self.bold_green("[FILL]"),
            "Merge": self.bold_cyan("[MERGE]"),
            "Flatten": self.bold_red("[FLATTEN]"),
            "Breaker": self.bold_red("[BREAKER]"),
            "Wait": self.bold_yellow("[WAIT]"),
            "Ready": self.bold_green("[READY]"),
            "Pass": self.bold_green("[PASS]"),
            "Warn": self.bold_yellow("[WARN]"),
            "Fail": self.bold_red("[FAIL]"),
            "Order": self.cyan("[ORDER]"),
            "Pause": self.yellow("[PAUSE]"),
            "Suppr": self.yellow("[SUPPR]"),
            "Resume": self.green("[RESUME]"),
            "Submit": self.green("[SUBMIT]"),
            "Replace": self.cyan("[REPLACE]"),
            "Cancel": self.yellow("[CANCEL]"),
            "Mixed": self.bold_yellow("[MIXED]"),
            "Gate": self.bold_magenta("[GATE]"),
            "Latency": self.bold_yellow("[LATENCY]"),
            "Epoch": self.bold_cyan("[WINDOW]"),
            "Window": self.bold_cyan("[WINDOW]"),
            "Live": self.bold_green("[LIVE]"),
            "Signal": self.bold_yellow("[SIGNAL]"),
            "Tier": self.bold_yellow("[TIER]"),
            "Info": self.cyan("[INFO]"),
            "Heartbeat": self.bold("[BEAT]"),
            "Maker": self.bold_green("[MAKER]"),
            "Taker": self.bold_yellow("[TAKER]"),
        }
        return mapping[kind]

    def fmt_pnl(self, micro: int) -> str:
        sign = "-" if micro < 0 else "+"
        abs_v = abs(micro)
        if abs_v >= 10_000:
            cents = (abs_v + 5_000) // 10_000
            raw = f"{sign}${cents // 100}.{cents % 100:02d}"
        elif abs_v == 0:
            raw = "+$0.00"
        elif abs_v % 100 == 0:
            raw = f"{sign}$0.{abs_v // 100:04d}"
        else:
            raw = f"{sign}$0.{abs_v:06d}"
        if micro > 0:
            return self.green(raw)
        if micro < 0:
            return self.red(raw)
        return self.muted(raw)

    @staticmethod
    def fmt_cents(micro: int | None) -> str:
        if micro is None:
            return "--"
        hundredths = (micro + 50) // 100
        cents = hundredths // 100
        rem = hundredths % 100
        if rem == 0:
            return f"{cents}¢"
        if rem % 10 == 0:
            return f"{cents}.{rem // 10}¢"
        return f"{cents}.{rem:02d}¢"

    def fmt_spot_vs_strike(self, spot: float | None, strike: float | None) -> str:
        if spot is None or strike is None or strike <= 0.0:
            return self.muted("n/a")
        diff = spot - strike
        pct = (diff / strike) * 100.0
        sign = "-" if diff < 0.0 else "+"
        pct_sign = "-" if pct < 0.0 else "+"
        abs_diff = abs(diff)
        abs_pct = abs(pct)
        if abs_diff >= 10.0 or abs(abs_diff - round(abs_diff)) < 0.05:
            raw = f"{sign}${abs_diff:.0f} ({pct_sign}{abs_pct:.2f}%)"
        else:
            raw = f"{sign}${abs_diff:.2f} ({pct_sign}{abs_pct:.2f}%)"
        if diff > 0.0:
            return self.green(raw)
        if diff < 0.0:
            return self.red(raw)
        return self.muted(raw)

    def fmt_latency_us_width(self, ns: int, budget_us: int, width: int) -> str:
        raw = latency_us_raw(ns)
        styled = self.bold_red(raw) if ns > budget_us * 1_000 else self.green(raw)
        pad = " " * max(0, width - len(raw))
        return f"{pad}{styled}"


def group_thousands(raw: str) -> str:
    neg = raw.startswith("-")
    digits = raw[1:] if neg else raw
    out = []
    for idx, ch in enumerate(digits):
        if idx > 0 and (len(digits) - idx) % 3 == 0:
            out.append(",")
        out.append(ch)
    return ("-" if neg else "") + "".join(out)


def fmt_count(n: int) -> str:
    return group_thousands(str(n))


def fmt_usd_grouped(val: float) -> str:
    whole, cents = f"{val:.2f}".split(".")
    return f"{group_thousands(whole)}.{cents}"


def fmt_shares_2dp(raw_micro: int) -> str:
    hundredths = (raw_micro + 5_000) // 10_000
    whole = hundredths // 100
    rem = hundredths % 100
    if rem == 0:
        return str(whole)
    if rem % 10 == 0:
        return f"{whole}.{rem // 10}"
    return f"{whole}.{rem:02d}"


def fmt_shares_3dp(raw_micro: int) -> str:
    whole = raw_micro // 1_000_000
    digits = f"{raw_micro % 1_000_000:06d}"[:3].rstrip("0")
    return str(whole) if not digits else f"{whole}.{digits}"


def fmt_signed_shares_2dp(delta_micro: int) -> str:
    mag = fmt_shares_2dp(abs(delta_micro))
    if mag == "0":
        return mag
    return f"-{mag}" if delta_micro < 0 else f"+{mag}"


def fmt_cents_plain(px_micro: int | None) -> str:
    if px_micro is None:
        return "--"
    return str((px_micro + 5_000) // 10_000)


def truncate_to_width(t: Theme, text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    marker = t.ellipsis()
    keep = max(0, max_chars - len(marker))
    return text[:keep] + marker


def row_prefix(
    t: Theme,
    utc: str,
    tau_secs: int,
    event: str | None,
    mid_kind: tuple[str, str] | None,
    tier: str | None,
) -> str:
    ev_col = (
        " " * EVENT_BADGE_WIDTH
        if event is None
        else pad_visible_right(t.badge(event), EVENT_BADGE_WIDTH)
    )
    if mid_kind is None:
        mid_col = " " * PHASE_BADGE_WIDTH
    elif mid_kind[0] == "phase":
        mid_col = t.phase_badge(mid_kind[1])
    else:
        mid_col = pad_visible_right(t.badge(mid_kind[1]), PHASE_BADGE_WIDTH)
    tier_col = " " * TIER_BADGE_WIDTH if tier is None else t.tier_badge(tier)
    return f"{t.muted(utc)} T-{tau_secs:03d}s {ev_col}{mid_col} {tier_col} "


def status_prefix(t: Theme, utc: str, tau_secs: int, phase: str, badge_kind: str) -> str:
    return row_prefix(t, utc, tau_secs, badge_kind, ("phase", phase), None)


def epoch_label(t: Theme, title: str) -> str:
    raw = f"  {title}"
    padded = raw + (" " * max(0, EPOCH_LABEL_WIDTH - len(raw)))
    return t.bold_cyan(padded)


def format_action_styled(
    t: Theme,
    outcome: str,
    action_kind: str,
    *,
    price: int | None = None,
    size: int | None = None,
    prev_price: int | None = None,
    resting_price: int | None = None,
    include_verb: bool = True,
) -> str:
    leg = t.bold_green("UP") if outcome == "Up" else t.bold_red("DN")
    arrow = t.arrow()
    if action_kind == "Hold":
        if resting_price is not None:
            return f"{leg}: {t.muted(f'Hold @ {Theme.fmt_cents(resting_price)}')}"
        return f"{leg}: {t.muted('Idle')}"
    if action_kind == "SubmitNew":
        body = f"{fmt_shares_3dp(size or 0)} @ {Theme.fmt_cents(price)}"
        if include_verb:
            return f"{leg}: {t.green('Submit')} {body}"
        return f"{leg}: {t.green(body)}"
    if action_kind == "Cancel":
        px = resting_price if resting_price is not None else prev_price
        if px is not None:
            px_str = Theme.fmt_cents(px)
            if include_verb:
                return f"{leg}: {t.yellow(f'Cancel ({px_str})')}"
            return f"{leg}: {t.yellow(px_str)}"
        return f"{leg}: {t.yellow('Cancel')}"
    if action_kind == "CancelAndReplace":
        prefix = f"{t.cyan('Replace')} " if include_verb else ""
        if prev_price is not None:
            return (
                f"{leg}: {prefix}{t.cyan(fmt_shares_3dp(size or 0))} @ "
                f"{t.strikethrough(Theme.fmt_cents(prev_price))} {arrow} {t.cyan(Theme.fmt_cents(price))}"
            )
        return f"{leg}: {prefix}{t.cyan(f'{fmt_shares_3dp(size or 0)} @ {Theme.fmt_cents(price)}')}"
    raise ValueError(action_kind)


def summary_cell(t: Theme, label: str, value: str) -> str:
    return (
        f"{t.muted(f'{label:<{SUMMARY_LABEL_WIDTH}}')} "
        f"{pad_visible_left(value, SUMMARY_VALUE_WIDTH)}"
    )


def summary_row(t: Theme, cells: list[tuple[str, str]]) -> str:
    bar = t.bar()
    body = f" {bar} ".join(summary_cell(t, label, value) for label, value in cells)
    return f"    {body}"


def format_latency_table(t: Theme, rows: list[tuple[str, int, int, int, int, int]]) -> str:
    cols = [18, 8, 8, 8, 8, 9]
    h, v, cross, corners = (
        ("─", "│", "┼", ("┌", "┐", "├", "┤", "└", "┘"))
        if t.box_drawing()
        else ("-", "|", "+", ("+", "+", "+", "+", "+", "+"))
    )
    tl, tr, ml, mr, bl, br = corners

    def border(left: str, mid: str, right: str) -> str:
        parts = ["    ", left]
        for idx, width in enumerate(cols):
            parts.append(h * (width + 2))
            parts.append(right if idx + 1 == len(cols) else mid)
        return "".join(parts)

    def mk_row(cells: list[str]) -> str:
        parts = ["    ", v]
        for idx, (text, width) in enumerate(zip(cells, cols)):
            parts.append(" ")
            parts.append(pad_visible_right(text, width) if idx == 0 else pad_visible_left(text, width))
            parts.append(" ")
            parts.append(v)
        return "".join(parts)

    out = [
        border(tl, cross, tr),
        mk_row([t.muted("Stage"), t.muted("P50"), t.muted("P95"), t.muted("P99"), t.muted("MAX"), t.muted("Target")]),
        border(ml, cross, mr),
    ]
    for name, p50_ns, p95_ns, p99_ns, max_ns, budget in rows:
        p99_us = str(p99_ns // 1_000)
        p99_styled = t.bold_red(p99_us) if p99_ns > budget * 1_000 else t.green(p99_us)
        out.append(
            mk_row(
                [
                    name,
                    str(p50_ns // 1_000),
                    str(p95_ns // 1_000),
                    p99_styled,
                    str(max_ns // 1_000),
                    f"<{budget}",
                ]
            )
        )
    out.append(border(bl, cross, br))
    return "\n".join(out)


def format_section_banner(t: Theme, title: str, subtitle: str | None = None) -> str:
    rule = t.epoch_rule()
    bar = t.bar()
    head = (
        f"  {t.bold_cyan(title)} {bar} {t.muted(subtitle)}"
        if subtitle is not None
        else f"  {t.bold_cyan(title)}"
    )
    return f"{rule}\n{head}\n{rule}"


def format_kv_line(t: Theme, label: str, value: str) -> str:
    return f"  {t.muted(f'{label:<{KV_LABEL_WIDTH}}')} {value}"


def render_header(t: Theme) -> None:
    bar = t.bar()
    dot = t.dot()
    print(t.muted("--- Candidate Run Header Example (explicit --candidate-id) ---"))
    print(format_section_banner(t, "POLY-AS RISK & LIFECYCLE", f"300s Epoch Engine {bar} Offline Replay (JSONL) {bar} stream (events + 5s/1s heartbeat)"))
    print(format_kv_line(t, "Run Mode:", f"{t.bold_magenta('Candidate')}{t.muted(' (explicit --candidate-id)')}"))
    print(format_kv_line(t, "Candidate ID:", t.bold("cand_b_admit_cancel")))
    print(format_kv_line(t, "Baseline Config:", "defaults/env (sha256: 9a4f1c2e7b10)"))
    print(
        format_kv_line(
            t,
            "Candidate Gate:",
            t.bold_magenta(
                f"enabled {dot} spread >= $0.03 {dot} Poly S-B flow > 0 sh over 5s {dot} flat only (UP = DN = 0) {dot} mode admit-cancel"
            ),
        )
    )
    print(format_kv_line(t, "Source:", "Offline Replay (JSONL)"))
    print(format_kv_line(t, "Replay Input:", "logs/captures/mock_preview_capture.jsonl"))
    print(format_kv_line(t, "Display Mode:", "stream (events + 5s/1s heartbeat)"))
    print(format_kv_line(t, "Capital / Sizing:", "V_max $50.00 | Base 20 sh | Wire 40ms | Queue Conservative"))
    print(format_kv_line(t, "Fault Injection:", "None"))
    print(format_kv_line(t, "JSONL Telemetry:", "mock_preview_lifecycle.jsonl"))
    print(format_kv_line(t, "Actor Topology:", "Lock-free ArcSwap (Pricing -> Risk) + Priority Bounded Channels"))
    print(format_kv_line(t, "Core Pinning:", "Pricing OS-Thread, Risk OS-Thread, Execution Tokio Task"))
    print(format_kv_line(t, "High-Res Timer:", "Active (timeBeginPeriod 1ms / QPC)"))
    print()
    print(t.muted("--- Candidate Run Header Example (inferred from gate flags) ---"))
    print(format_kv_line(t, "Run Mode:", f"{t.bold_magenta('Candidate')}{t.yellow(' (inferred from gate flags; no --candidate-id)')}"))
    print(format_kv_line(t, "Candidate ID:", t.muted("not supplied")))
    print(format_kv_line(t, "Baseline Config:", "defaults/env (sha256: 9a4f1c2e7b10)"))
    print(
        format_kv_line(
            t,
            "Candidate Gate:",
            t.bold_magenta(
                f"enabled {dot} spread >= $0.03 {dot} Poly S-B flow > 0 sh over 5s {dot} flat only (UP = DN = 0) {dot} mode admit-cancel"
            ),
        )
    )
    print()
    print(t.muted("--- Baseline Run Header Example ---"))
    print(format_kv_line(t, "Run Mode:", f"{t.bold_green('Baseline')}{t.muted(' (no candidate ID, gate disabled)')}"))
    print(format_kv_line(t, "Candidate ID:", t.muted("not supplied")))
    print(format_kv_line(t, "Baseline Config:", "defaults/env (sha256: 9a4f1c2e7b10)"))
    print(format_kv_line(t, "Candidate Gate:", t.muted("disabled")))


def render_config(t: Theme) -> None:
    print(format_section_banner(t, "ACTIVE CONFIG PARAMETERS", "effective engine tuning and guard thresholds"))
    rows = [
        ("Gamma:", t.bold("0.12"), "Risk aversion strength; scales the variance spread term"),
        ("Variance Mode:", t.cyan("Empirical"), "Remaining-variance estimate into expiry"),
        ("Kappa Mode:", t.cyan("Orderbook"), "How quickly order depth thins away from best price"),
        ("SG Mode:", t.cyan("Causal"), "Smooths tick noise using past prices only (no look-ahead)"),
        ("Include Variance Spread:", t.green("true"), "Adds gamma*V_rem variance term to spread"),
        ("Min Combined Spread:", t.bold("$0.01 (1 tick)"), "Floor on combined quote spread"),
        ("Max Combined Bid:", t.bold("$0.98"), "Cap on UP+DOWN bid sum"),
        ("Cross Tick Loss Cap:", t.bold("$0.08"), "Maximum loss absorbed to close a cross-tick pair"),
        ("Max Entry Prob:", t.bold("80%"), "Blocks fresh entries outside [1-p, p]"),
        ("Max Entry Price:", t.bold("$0.65"), "Blocks fresh entries priced strictly above this"),
        ("Lead/Lag Threshold:", t.bold("0.015"), "Defensive-cancel trigger on lead/lag shift"),
        ("Lead/Lag Window:", t.bold("1000 ms"), "Lookback window for the lead/lag signal"),
        ("Lead/Lag Cooldown:", t.bold("1000 ms"), "Minimum time between defensive cancels"),
        ("Lead/Lag Directional:", t.green("true"), "Cancel only the endangered side"),
        ("Hedge Skew Multiplier:", t.bold("1"), "Reduce-side skew strength: 1=full, 0=passive"),
        ("Cap Tier-1 Reducing:", t.green("true"), "Limit Tier-1 reduce size to |delta q|"),
        ("Tier-1 Hedge Trigger:", t.muted("off"), "Opposing ask unlocking T1/T2 deficit hedge"),
        ("Entry Open Delay:", t.bold("15 s"), "Opening seconds skipping fresh Leg-1 entries"),
        ("Entry Cutoff:", t.bold("120 s"), "Elapsed seconds stopping fresh Leg-1 entries"),
        ("Execution Mode:", t.bold_green("Paper"), "Paper / dry-run / canary-live safety mode"),
        ("Dry Run:", t.green("true"), "Order gates armed; no live dispatch"),
    ]
    for label, val, desc in rows:
        val_cell = pad_visible_right(val, CONFIG_VALUE_WIDTH)
        print(format_kv_line(t, label, f"{val_cell} {t.gray(desc)}"))


def render_epoch(t: Theme) -> None:
    bar = t.bar()
    rule = t.epoch_rule()
    for num, slug, strike, w_start, w_end in (
        (1, "btc-updown-5m-1795856400", "$91,420.50", "09:00:00Z", "09:05:00Z"),
        (2, "btc-updown-5m-1795856700", "pending", "09:05:00Z", "09:10:00Z"),
    ):
        lbl = epoch_label(t, f"EPOCH #{num}")
        print(rule)
        print(
            f"{lbl}{bar} {t.cyan(slug)} {bar} {t.muted('Strike:')} {t.bold(strike)} "
            f"{bar} {t.muted('Window:')} {t.cyan(w_start)} {t.arrow()} {t.cyan(w_end)} (300s)"
        )
        print(rule)


def render_phase(t: Theme) -> None:
    rule = t.phase_rule()
    cases = [
        ("INIT", "ActiveQuoting", 299, "Active quoting window", "quoting active; normal entry"),
        ("QUOTE", "PreExpiryLockout", 60, "Pre-expiry lockout (T-60s); accumulation frozen", "no new entries; reduce risk"),
        ("LOCKOUT", "MandatoryFlatten", 30, "Mandatory flatten (T-30s); unwind excess", "unwind inventory before expiry"),
        ("FLATTEN", "TerminalLockout", 15, "Terminal lockout (T-15s); quoting ceased", "settlement imminent; all quoting ceased"),
    ]
    for frm, to, tau, reason, meaning in cases:
        head = (
            f"  {t.bold('PHASE')} :: {t.muted(frm)} {t.arrow()} "
            f"{t.phase_tag_styled(to)} (T-{tau:03d}s) {t.bar()} "
        )
        budget = max(20, TERMINAL_WIDTH - (visible_width(head) + 3))
        r_txt = truncate_to_width(t, reason, max(12, budget - 20))
        m_txt = truncate_to_width(t, meaning, max(0, budget - visible_width(r_txt)))
        print(rule)
        print(f"{head}{r_txt} — {t.muted(m_txt)}")
        print(rule)


def render_tier(t: Theme) -> None:
    bar = t.bar()
    for utc, tau, phase, tier, util_pct, heavy in (
        ("09:00:16Z", 284, "ActiveQuoting", "T1", 19.6, "none"),
        ("09:01:10Z", 230, "ActiveQuoting", "T2", 42.0, "UP"),
        ("09:02:35Z", 145, "ActiveQuoting", "T3", 71.5, "UP"),
        ("09:04:12Z", 48, "PreExpiryLockout", "T4", 95.0, "DN"),
    ):
        util_cell = pad_visible_right(f"Util {util_pct:.1f}%", LEG_WIDTH)
        print(f"{row_prefix(t, utc, tau, 'Tier', ('phase', phase), tier)}{util_cell} {bar} Heavy: {heavy}")


def render_suppr(t: Theme) -> None:
    bar = t.bar()
    # Non-BothLegsSuppressed
    for utc, tau, phase, detail in (
        ("09:00:01Z", 299, "ActiveQuoting", "Warming up"),
        ("09:00:03Z", 297, "ActiveQuoting", "Empty order book"),
        ("09:00:05Z", 295, "ActiveQuoting", "Crossed order book"),
        ("09:00:08Z", 292, "ActiveQuoting", "Pair margin violation"),
        ("09:00:10Z", 290, "ActiveQuoting", f"Warming up {t.arrow()} Pair margin violation"),
    ):
        print(f"{status_prefix(t, utc, tau, phase, 'Pause')}{t.yellow(detail)}")

    # BothLegsSuppressed per-leg detail variants
    for utc, tau, up_cell, dn_cell in (
        ("09:00:18Z", 282, "UP: 18¢ < 20¢ floor", "DN: 78¢ > 65¢ cap"),
        ("09:00:25Z", 275, "UP: 82¢ > 80¢ ceil", "DN: entry guard"),
        ("09:01:02Z", 238, "UP: 49¢ post-only", "DN: 52¢ cross-tick"),
        ("09:01:15Z", 225, "UP: <1¢ min tick", "DN: post-only"),
    ):
        print(
            f"{status_prefix(t, utc, tau, 'ActiveQuoting', 'Pause')}"
            f"{pad_visible_right(t.yellow(up_cell), LEG_WIDTH)} {bar} {t.yellow(dn_cell)}"
        )

    # Resume variants
    for utc, tau, phase, detail in (
        ("09:00:15Z", 285, "ActiveQuoting", "UP & DN active"),
        ("09:00:30Z", 270, "ActiveQuoting", "UP active (DN suppressed)"),
        ("09:00:45Z", 255, "ActiveQuoting", "DN active (UP suppressed)"),
        ("09:04:01Z", 59, "PreExpiryLockout", "Cancel-all cleared (was Risk suppressed)"),
    ):
        print(f"{status_prefix(t, utc, tau, phase, 'Resume')}{t.gray(detail)}")


def render_gate(t: Theme) -> None:
    bar = t.bar()
    dot = t.dot()
    cases = [
        ("09:00:18Z", 282, "ActiveQuoting", "T1", t.bold_magenta("UP Gate ON -> entry suppr"), "spread $0.03 (>=$0.03)", "+18sh/5s", "admit-cancel"),
        ("09:00:24Z", 276, "ActiveQuoting", "T1", t.bold_yellow("DN Gate ON -> cancel 49¢"), "spread $0.04 (>=$0.03)", "+25sh/5s", "admit-cancel"),
        ("09:00:29Z", 271, "ActiveQuoting", "T1", t.bold_yellow("UP Cancel resting 48¢"), "spread $0.03 (>=$0.03)", "+12.5sh/5s", "admit-cancel"),
        ("09:00:36Z", 264, "ActiveQuoting", "T1", t.green("UP Gate OFF (cleared)"), "spread $0.02 (thr $0.03)", "-6sh/5s", "admit-cancel"),
    ]
    for utc, tau, phase, tier, action, spread_txt, flow_txt, mode in cases:
        spread_cell = pad_visible_right(spread_txt, 25)
        flow_cell = pad_visible_right(f"S-B {flow_txt}", 15)
        print(
            f"{row_prefix(t, utc, tau, 'Gate', ('phase', phase), tier)}"
            f"{pad_visible_right(action, 25)} {bar} {spread_cell} {dot} {flow_cell} {bar} {t.muted(mode)}"
        )


def render_order(t: Theme) -> None:
    bar = t.bar()

    def emit(utc: str, tau: int, mid_kind: tuple[str, str], tier: str, up_leg: str, dn_leg: str, detail: str | None = None, in_flight: bool = False) -> None:
        lw = max(LEG_WIDTH, visible_width(up_leg), visible_width(dn_leg))
        line = (
            f"{row_prefix(t, utc, tau, 'Order', mid_kind, tier)}"
            f"{pad_visible_right(up_leg, lw)} {bar} {pad_visible_right(dn_leg, lw)}"
        )
        notes = []
        if in_flight:
            notes.append(t.bold_yellow("[In-Flight]"))
        if detail:
            reserved = visible_width(line) + 3 + (visible_width(t.bold_yellow("[In-Flight]")) + 3 if in_flight else 0)
            room = max(8, TERMINAL_WIDTH - reserved)
            notes.append(t.gray(truncate_to_width(t, detail, room)))
        if notes:
            line += f" {bar} {f' {bar} '.join(notes)}"
        print(line.rstrip())

    emit(
        "09:00:16Z", 284, ("badge", "Submit"), "T1",
        format_action_styled(t, "Up", "SubmitNew", price=480_000, size=20_000_000, include_verb=False),
        format_action_styled(t, "Down", "SubmitNew", price=490_000, size=20_000_000, include_verb=False),
    )
    emit(
        "09:00:22Z", 278, ("badge", "Replace"), "T1",
        format_action_styled(t, "Up", "CancelAndReplace", price=470_000, size=20_000_000, prev_price=480_000, include_verb=False),
        format_action_styled(t, "Down", "Hold", resting_price=490_000, include_verb=False),
        detail="Price drift (>deadband)",
    )
    emit(
        "09:00:24Z", 276, ("badge", "Cancel"), "T1",
        format_action_styled(t, "Up", "Hold", resting_price=470_000, include_verb=False),
        format_action_styled(t, "Down", "Cancel", resting_price=490_000, include_verb=False),
        detail="Candidate gate cancel",
    )
    emit(
        "09:00:29Z", 271, ("badge", "Replace"), "T2",
        format_action_styled(t, "Up", "Hold", resting_price=470_000, include_verb=False),
        format_action_styled(t, "Down", "CancelAndReplace", price=500_000, size=20_000_000, prev_price=490_000, include_verb=False),
        detail=f"UP Price drift (>deadband) {t.dot()} DN Risk suppressed",
    )
    emit(
        "09:00:35Z", 265, ("badge", "Cancel"), "T1",
        format_action_styled(t, "Up", "Cancel", resting_price=470_000, include_verb=False),
        format_action_styled(t, "Down", "Hold", include_verb=False),
        detail="Risk suppressed",
    )
    emit(
        "09:00:41Z", 259, ("badge", "Cancel"), "T1",
        format_action_styled(t, "Up", "Hold", include_verb=False),
        format_action_styled(t, "Down", "Cancel", resting_price=500_000, include_verb=False),
        detail="Lead/lag defensive cancel",
    )
    emit(
        "09:04:30Z", 30, ("phase", "MandatoryFlatten"), "T3",
        format_action_styled(t, "Up", "Cancel", resting_price=460_000, include_verb=True),
        format_action_styled(t, "Down", "Hold", include_verb=True),
        detail="MandatoryFlatten (tau <= 30s): cancel resting quotes and unwind imbalance",
        in_flight=True,
    )


def render_exec(t: Theme) -> None:
    bar = t.bar()
    # [FILL]
    fills = [
        ("09:00:24Z", 276, "T1", "Maker", 14, "Up", "Buy", 20_000_000, 480_000, 9_600_000, 20_000_000, 0, 0),
        ("09:00:31Z", 269, "T2", "Maker", 15, "Down", "Buy", 20_000_000, 490_000, 9_800_000, 0, 0, 600_000),
        ("09:04:31Z", 29, "T3", "Taker", 18, "Up", "Sell", 10_000_000, 440_000, 4_400_000, 0, 0, 180_000),
    ]
    for utc, tau, tier, liq, sid, out, side, sh, px, not_m, qu, qd, rpnl in fills:
        leg = t.bold_green("UP") if out == "Up" else t.bold_red("DN")
        s_str = t.bold_green("BUY") if side == "Buy" else t.bold_red("SELL")
        notional = f"${fmt_usd_grouped(not_m / 1_000_000.0)}"
        net_delta = qu - qd
        action_cell = f"#{sid} {s_str} {leg} {fmt_shares_3dp(sh)} @ {Theme.fmt_cents(px)}"
        notional_cell = f"{t.muted('Notional:')} {t.bold(notional)}"
        holding_cell = f"{t.muted('Holding:')} {fmt_shares_2dp(qu)}/{fmt_shares_2dp(qd)} (Δ{fmt_signed_shares_2dp(net_delta)})"
        pnl_cell = f"{t.muted('P&L:')} {t.fmt_pnl(rpnl)}"
        print(
            f"{row_prefix(t, utc, tau, 'Fill', ('badge', liq), tier)}"
            f"{pad_visible_right(action_cell, 26)} {bar} {pad_visible_right(notional_cell, 25)} {bar} "
            f"{pad_visible_right(holding_cell, 24)} {bar} {pnl_cell}"
        )

    # [MERGE]
    for utc, tau, phase, tier, pairs, pair_cost, cu, cd, gain, tot_merged in (
        ("09:00:31Z", 269, "ActiveQuoting", "T2", 20_000_000, 970_000, 480_000, 490_000, 600_000, 20_000_000),
        ("09:02:18Z", 162, "ActiveQuoting", "T1", 10_000_000, 1_040_000, 530_000, 510_000, -400_000, 30_000_000),
    ):
        pairs_cell = f"{fmt_shares_2dp(pairs)} Pairs"
        legs_cell = f"{t.bold_green('UP')} @ {Theme.fmt_cents(cu)} + {t.bold_red('DN')} @ {Theme.fmt_cents(cd)}"
        cost_cell = f"{t.muted('Cost:')} {Theme.fmt_cents(pair_cost)}"
        total_cell = f"{t.muted('Total:')} {fmt_shares_2dp(tot_merged)}"
        pnl_cell = f"{t.muted('P&L:')} {t.fmt_pnl(gain)}"
        print(
            f"{row_prefix(t, utc, tau, 'Merge', ('phase', phase), tier)}"
            f"{pad_visible_right(pairs_cell, 26)} {bar} {pad_visible_right(legs_cell, 25)} {bar} "
            f"{pad_visible_right(cost_cell, 11)} {bar} {pad_visible_right(total_cell, 10)} {bar} {pnl_cell}"
        )

    # [FLATTEN]
    for utc, tau, tier, out, side, px, sh, fee_m, reason in (
        ("09:04:31Z", 29, "T3", "Up", "SELL", 440_000, 10_000_000, 21_560, "Mandatory flatten tau <= 30s (SELL excess UP)"),
        ("09:04:33Z", 27, "T3", "Down", "BUY", 550_000, 5_000_000, 13_750, "Mandatory flatten pair-close (BUY deficit DN)"),
    ):
        leg = t.bold_green("UP") if out == "Up" else t.bold_red("DN")
        side_s = t.bold_green(side) if side == "BUY" else t.bold_red(side)
        leg_act = f"{side_s} {leg} {fmt_shares_3dp(sh)} @ {Theme.fmt_cents(px)}"
        fee_cell = f"{t.muted('Fee:')} {t.bold(f'${fee_m / 1_000_000:.2f}')}"
        print(
            f"{row_prefix(t, utc, tau, 'Flatten', None, tier)}"
            f"{pad_visible_right(leg_act, 26)} {bar} {pad_visible_right(fee_cell, 25)} {bar} {t.gray(reason)}"
        )


def render_breaker(t: Theme) -> None:
    bar = t.bar()
    cases = [
        ("09:00:02Z", 298, True, "Armed", "all risk gates healthy"),
        ("09:01:40Z", 200, False, "Poly feed stale", ">3s without a message"),
        ("09:01:45Z", 195, False, "Poly WS down", "disconnected or resyncing"),
        ("09:02:10Z", 170, False, "Binance feed stale", ">2s without a message"),
        ("09:02:15Z", 165, False, "Binance WS down", "disconnected or resyncing"),
        ("09:02:20Z", 160, False, "API error limit", "consecutive API errors exceeded limit"),
        ("09:02:25Z", 155, False, "Tick size freeze", "tick size changed; awaiting pricing sync"),
        ("09:02:30Z", 150, False, "Kill-switch engaged", "supervisor kill-switch tripped"),
        ("09:02:35Z", 145, False, "Clock drift >1s", "host clock offset beyond 1s tolerance"),
    ]
    for utc, tau, armed, state, reason in cases:
        state_styled = t.green(state) if armed else t.bold_red(state)
        print(
            f"{row_prefix(t, utc, tau, 'Breaker', None, None)}"
            f"{pad_visible_right(state_styled, STATUS_WIDTH)} {bar} {t.gray(reason)}"
        )
        if "Clock drift" in state:
            print(
                f"  {t.badge('Warn')} Host clock offset 1420ms exceeds tolerance; "
                "in an elevated shell run `w32tm /resync`"
            )


def render_latency(t: Theme) -> None:
    bar = t.bar()
    cases = [
        ("09:00:10Z", 290, 12_400, 3_200, ""),
        ("09:00:20Z", 280, 14_800, 4_100, t.gray("+4 minor")),
        ("09:00:26Z", 274, 32_500, 4_800, t.bold_yellow("Pricing >25us")),
        (
            "09:00:40Z",
            260,
            78_200,
            28_400,
            f"{t.bold_yellow('Pricing >25us, Risk >10us, Total >100us')}{t.gray(' (+2 minor)')}",
        ),
    ]
    for utc, tau, p_ns, r_ns, note in cases:
        tot_ns = p_ns + r_ns
        p_s = t.fmt_latency_us_width(p_ns, PRICING_BUDGET_US, LATENCY_VALUE_WIDTH)
        r_s = t.fmt_latency_us_width(r_ns, RISK_BUDGET_US, LATENCY_VALUE_WIDTH)
        t_s = t.fmt_latency_us_width(tot_ns, TOTAL_BUDGET_US, LATENCY_VALUE_WIDTH)
        line = f"{row_prefix(t, utc, tau, 'Latency', None, None)}Pricing {p_s} {bar} Risk {r_s} {bar} Total {t_s}"
        if note:
            line += f" {bar} {note}"
        print(line)


def render_beat(t: Theme) -> None:
    bar = t.bar()
    dot = t.dot()
    rows = [
        ("09:00:20Z", 280, "ActiveQuoting", "T1", 91445.0, 91420.5, 480_000, 490_000, 490_000, 500_000, 480_000, 490_000, 0, 0, None, None, 0, "Gate:OFF", "Feed:OK", None),
        ("09:00:35Z", 265, "ActiveQuoting", "T2", 91410.0, 91420.5, 450_000, 480_000, 520_000, 540_000, None, 510_000, 20_000_000, 0, None, None, 200_000, "Gate:ON(U)", "Feed:OK", "Suppr:Gate(U)"),
        ("09:01:20Z", 220, "ActiveQuoting", "T2", 91392.0, 91420.5, 380_000, 400_000, 590_000, 610_000, 380_000, None, 0, 20_000_000, None, 490_000, -350_000, "Gate:--", "Feed:OK", None),
        ("09:04:31Z", 29, "MandatoryFlatten", "T3", None, 91420.5, 440_000, 460_000, 530_000, 550_000, None, None, 10_000_000, 0, 480_000, None, -120_000, "Gate:OFF", "Feed:POLY-STALE", None),
    ]
    for utc, tau, phase, tier, spot, strike, bbu, bau, bbd, bad, ru, rd, qu, qd, au, ad, net_pnl, gate_s, feed_s, suppr_s in rows:
        btc_val = t.fmt_spot_vs_strike(spot, strike)
        btc_cell = f"{t.muted('BTC:')} {btc_val}"
        book_val = f"{fmt_cents_plain(bbu)}/{fmt_cents_plain(bau)}{dot}{fmt_cents_plain(bbd)}/{fmt_cents_plain(bad)}"
        book_cell = f"{t.muted('Book:')} {book_val}"
        if ru is not None and rd is not None:
            q_val = f"{fmt_cents_plain(ru)}/{fmt_cents_plain(rd)}({Theme.fmt_cents(ru + rd)})"
        else:
            q_val = f"{fmt_cents_plain(ru)}/{fmt_cents_plain(rd)}"
        quote_cell = f"{t.muted('Quote:')} {q_val}"
        nd = qu - qd
        holding_cell = f"{t.muted('Holding:')} {fmt_shares_2dp(qu)}/{fmt_shares_2dp(qd)} (Δ{fmt_signed_shares_2dp(nd)})"
        pnl_cell = f"{t.muted('P&L:')} {t.fmt_pnl(net_pnl)}"
        gate_styled = t.bold_magenta(gate_s) if "ON" in gate_s else t.muted(gate_s)
        gate_cell = pad_visible_right(gate_styled, 11)
        feed_styled = t.green(feed_s) if feed_s == "Feed:OK" else t.bold_red(feed_s)
        feed_cell = pad_visible_right(feed_styled, 15)
        status = f"{gate_cell} {feed_cell}" + (f" {t.yellow(suppr_s)}" if suppr_s else "")
        print(
            f"{row_prefix(t, utc, tau, 'Heartbeat', ('phase', phase), tier)}"
            f"{pad_visible_right(btc_cell, 18)} {bar} "
            f"{pad_visible_right(book_cell, 17)} {bar} "
            f"{pad_visible_right(quote_cell, 17)} {bar} "
            f"{pad_visible_right(holding_cell, 20)} {bar} "
            f"{pad_visible_right(pnl_cell, 11)} {bar} "
            f"{status}"
        )


def render_rollover(t: Theme) -> None:
    bar = t.bar()
    rule = t.epoch_rule()
    lbl = epoch_label(t, "EPOCH ROLLOVER")
    for expired, nxt, winner, settle, cum in (
        ("btc-updown-5m-1795856400", "1795856700", "UP", 420_000, 1_020_000),
        ("btc-updown-5m-1795856700", None, "DOWN", -3_850_000, -2_830_000),
    ):
        trans = (
            f"{t.cyan(expired)} {t.arrow()} {t.cyan(nxt)}"
            if nxt is not None
            else f"{t.cyan(expired)} {t.arrow()} {t.muted('awaiting-next')}"
        )
        print(rule)
        print(
            f"{lbl}{bar} {trans} {bar} {t.muted('Winner:')} {t.bold(winner)} "
            f"{bar} {t.muted('Settle:')} {t.fmt_pnl(settle)} {bar} {t.muted('CumPnL:')} {t.fmt_pnl(cum)}"
        )
        print(rule)


def render_summary(t: Theme) -> None:
    print(format_section_banner(t, "LIFECYCLE SUMMARY", "execution, P&L, inventory/risk, candidate gate and latency totals"))
    print(f"\n  {t.bold_cyan('EXECUTION')}")
    print(summary_row(t, [("New orders", fmt_count(54)), ("Replaced", fmt_count(172)), ("Canceled", fmt_count(54))]))
    print(summary_row(t, [("Fills", fmt_count(11)), ("Merges", fmt_count(9)), ("Pairs merged", f"{fmt_shares_2dp(120_000_000)}sh")]))
    print(summary_row(t, [("Fill ratio (F/P)", "18.5% (37/200sh)"), ("Hold leg-ticks", fmt_count(2_265)), ("Requotes last 60s", fmt_count(14))]))
    print(summary_row(t, [("Ticks", fmt_count(8_992)), ("Phase shifts", fmt_count(13)), ("Epochs / Roll", "3 / 2")]))
    print(f"    {t.gray('Hold leg-ticks = per-leg 100ms ticks a resting bid was kept unchanged. Requotes last 60s = cancel/replace count in final 60s.')}")

    # Example assumes buy-side flatten fees only (no sell close PnL), so realized = merge + settlement - fees.
    print(f"\n  {t.bold_cyan('P&L')}")
    print(summary_row(t, [("Merge P&L", t.fmt_pnl(2_400_000)), ("Settlement P&L", t.fmt_pnl(-950_000)), ("Realized P&L", t.fmt_pnl(1_410_000))]))
    print(summary_row(t, [("Unrealized (MTM)", t.fmt_pnl(0)), ("Net P&L (no reb)", t.fmt_pnl(1_410_000)), ("Net + est rebate", t.fmt_pnl(1_430_000))]))
    print(summary_row(t, [("Taker fees", "$0.04"), ("Maker rebate est", "$0.02"), ("Markout 1s", t.green("+$0.0014/sh"))]))
    print(summary_row(t, [("Markout 5s", t.red("-$0.0008/sh"))]))
    print(f"    {t.gray('Realized = merge + settlement + flatten-sell close P&L - taker fees. Merge and settlement P&L exclude fees.')}")
    print(f"    {t.gray('Net (no reb) = realized + unrealized (MTM at book mid). Maker fills pay $0 fee. Taker fees come only from FAK flattens.')}")
    print(f"    {t.gray('Maker rebate est = 3% Tier-1 rebate share x fee rate x maker wV (sh*p*(1-p)). Not booked in realized or net.')}")

    print(f"\n  {t.bold_cyan('INVENTORY & RISK')}")
    print(summary_row(t, [("Inventory UP", "0sh"), ("Inventory DN", "0sh"), ("Net delta", "0sh")]))
    print(summary_row(t, [("Stranded sh", "0sh"), ("Dust sh", "0.5sh"), ("Dust ticks", "3")]))
    print(summary_row(t, [("Flatten attempts", "2"), ("Flattens filled", t.yellow("1")), ("Flatten failures", t.bold_red("1"))]))
    print(summary_row(t, [("Flatten unavail", "0"), ("Breaker ticks", t.bold_red("1")), ("Feed stale", "1")]))
    print(summary_row(t, [("Disconnects", "0"), ("Out-of-order", "0"), ("Windows cmpl/all", "2/3")]))

    print(f"\n  {t.bold_cyan('CANDIDATE GATE (admit-cancel)')}")
    print(summary_row(t, [("Evaluations", fmt_count(1_420)), ("Activations", fmt_count(86)), ("Entry suppr", fmt_count(42))]))
    print(summary_row(t, [("Resting cancels", fmt_count(7))]))

    print(f"\n  {t.bold_cyan('CANDIDATE GATE (disabled example)')}")
    na = t.muted("n/a")
    print(summary_row(t, [("Evaluations", na), ("Activations", na), ("Entry suppr", na)]))
    print(summary_row(t, [("Resting cancels", na)]))

    unit = "µs" if t.box_drawing() else "us"
    print(f"\n\n  {t.bold_cyan('LATENCY')} {t.gray(f'(all values in {unit}; P99 colored vs target)')}")
    print(
        format_latency_table(
            t,
            [
                ("Pricing", 6_200, 14_800, 21_400, 48_900, PRICING_BUDGET_US),
                ("Risk", 1_900, 4_200, 8_100, 19_500, RISK_BUDGET_US),
                ("Total", 8_400, 19_200, 29_900, 62_100, TOTAL_BUDGET_US),
            ],
        )
    )


def render_raw(t: Theme) -> None:
    bar = t.bar()
    dot = "·" if t.box_drawing() else "-"
    h_col0 = f"{'UTC       Tau    Phase      Tier  Util       Holding (UP/DN,Δ)':<66}"
    h_col1 = f"{'UP Action':<26}"
    h_col2 = f"{'DN Action':<26}"
    h_col3 = f"{'Risk Lat':<12}"
    h_col4 = f"{'Total Lat':<13}"
    print(t.terminal_rule())
    print(t.muted(f"{h_col0} {bar} {h_col1} {bar} {h_col2} {bar} {h_col3} {bar} {h_col4} {bar} Note"))
    print(t.terminal_rule())

    # Row 1
    r1_col0 = pad_visible_right(
        f"{t.muted('09:00:16Z')} T-284s {t.phase_badge('ActiveQuoting')} {t.tier_badge('T1')} Util   0.0% "
        f"{t.muted('Holding:')} 0/0 (Δ0)",
        66,
    )
    r1_up = pad_visible_right(format_action_styled(t, "Up", "SubmitNew", price=480_000, size=20_000_000), 26)
    r1_dn = pad_visible_right(format_action_styled(t, "Down", "SubmitNew", price=490_000, size=20_000_000), 26)
    r1_risk = pad_visible_right(f"Risk {t.fmt_latency_us_width(2_400, RISK_BUDGET_US, 6)}", 12)
    r1_total = pad_visible_right(f"Total {t.fmt_latency_us_width(11_200, TOTAL_BUDGET_US, 6)}", 13)
    print(f"{r1_col0} {bar} {r1_up} {bar} {r1_dn} {bar} {r1_risk} {bar} {r1_total}")

    # Row 2
    r2_col0 = pad_visible_right(
        f"{t.muted('09:00:18Z')} T-282s {t.phase_badge('ActiveQuoting')} {t.tier_badge('T1')} Util   0.0% "
        f"{t.muted('Holding:')} 0/0 (Δ0)",
        66,
    )
    r2_up = pad_visible_right(format_action_styled(t, "Up", "Hold"), 26)
    r2_dn = pad_visible_right(format_action_styled(t, "Down", "Hold"), 26)
    r2_risk = pad_visible_right(f"Risk {t.fmt_latency_us_width(1_800, RISK_BUDGET_US, 6)}", 12)
    r2_total = pad_visible_right(f"Total {t.fmt_latency_us_width(9_500, TOTAL_BUDGET_US, 6)}", 13)
    r2_note = t.yellow(f"Suppressing: UP: 18¢ < 20¢ floor {dot} DN: 78¢ > 65¢ cap")
    print(f"{r2_col0} {bar} {r2_up} {bar} {r2_dn} {bar} {r2_risk} {bar} {r2_total} {bar} {r2_note}")

    # Row 3
    r3_col0 = pad_visible_right(
        f"{t.muted('09:04:30Z')} T-030s {t.phase_badge('MandatoryFlatten')} {t.tier_badge('T3')} Util  68.0% "
        f"{t.muted('Holding:')} 10/0 (Δ+10)",
        66,
    )
    r3_up = pad_visible_right(format_action_styled(t, "Up", "Cancel", resting_price=460_000), 26)
    r3_dn = pad_visible_right(format_action_styled(t, "Down", "Hold"), 26)
    r3_risk = pad_visible_right(f"Risk {t.fmt_latency_us_width(3_100, RISK_BUDGET_US, 6)}", 12)
    r3_total = pad_visible_right(f"Total {t.fmt_latency_us_width(14_600, TOTAL_BUDGET_US, 6)}", 13)
    r3_note = f"{t.bold_yellow('[In-Flight]')} {t.gray('MandatoryFlatten (tau <= 30s): cancel resting quotes and unwind imbalance')}"
    print(f"{r3_col0} {bar} {r3_up} {bar} {r3_dn} {bar} {r3_risk} {bar} {r3_total} {bar} {r3_note}")


RENDERERS = {
    "header": ("1. Run Identity & Lifecycle Header (`print_lifecycle_header`)", render_header),
    "config": ("2. Active Config Parameters (`print_engine_config_banner`)", render_config),
    "epoch": ("3. Epoch Banners (`print_epoch_banner`)", render_epoch),
    "phase": ("4. Phase Transitions (`print_phase_transition`)", render_phase),
    "tier": ("5. Risk Tier Transitions (`print_tier_transition`)", render_tier),
    "suppr": ("6. Quote Pause & Resume (`[PAUSE]`, `[RESUME]`)", render_suppr),
    "gate": ("7. Candidate Entry Toxicity Gate (`[GATE]`)", render_gate),
    "order": ("8. Order Actions (`[ORDER]`)", render_order),
    "exec": ("9. Fills, Merges & Flattens (`[FILL]`, `[MERGE]`, `[FLATTEN]`)", render_exec),
    "breaker": ("10. Circuit Breakers (`[BREAKER]`, `[WARN]`)", render_breaker),
    "latency": ("11. Latency Health & Breaches (`[LATENCY]`)", render_latency),
    "beat": ("12. Periodic Heartbeats (`[BEAT]`)", render_beat),
    "rollover": ("13. Epoch Rollover (`EPOCH ROLLOVER`)", render_rollover),
    "summary": ("14. End-of-Run Summary & HDR Table (`print_lifecycle_summary`)", render_summary),
    "raw": ("15. Raw 10 Hz Mode (`--display raw`)", render_raw),
}


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default="auto",
        help="Color/Unicode styling mode (default: auto).",
    )
    parser.add_argument(
        "--section",
        choices=("all", *SECTIONS),
        default="all",
        help="Preview all row types or a single section (default: all).",
    )
    parser.add_argument(
        "--no-section-headers",
        action="store_true",
        help="Omit catalog headings between sections.",
    )
    args = parser.parse_args(argv)

    t = Theme.from_choice(args.color)
    selected = SECTIONS if args.section == "all" else (args.section,)

    if not args.no_section_headers:
        print(t.muted("[MOCK PREVIEW] All values below are synthetic examples mirroring crates/cli/src/lifecycle_report.rs"))
        print()

    for idx, key in enumerate(selected):
        title, fn = RENDERERS[key]
        if not args.no_section_headers:
            if idx > 0:
                print()
            print(t.bold(f"=== {title} ==="))
        fn(t)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
