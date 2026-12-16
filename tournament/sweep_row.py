"""One parser for a sweep row.

summary.txt is the contract between scripts/sweep-params.ps1 and every
tournament dashboard. This module is the only reader. parse_summary returns
the raw sections keyed by config id: params, board, gates, splits, head.
Builders assemble their stage rows from these sections. Split diagnostics
stay separate so each builder merges only what its page shows.
"""
import hashlib
import importlib.util
import pathlib
import re
import subprocess


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def money(s):
    if not s:
        return None
    m = re.search(r"[-+]?\$[\d,]+\.?\d*", str(s).strip())
    return float(m.group().replace("$", "").replace(",", "")) if m else None


def nums(s):
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", s or "")]


def pct(s):
    v = nums(s)
    return v[0] if v else None


def _window_count(s):
    try:
        return int(s)
    except (TypeError, ValueError):
        return None


def parse_summary(path):
    """Parse one summary.txt into params, board, gates, splits and head."""
    params, board, gates, splits, header, head = {}, {}, [], {}, [], {}
    mode = None
    for ln in pathlib.Path(path).read_text(encoding="utf-8-sig", errors="replace").splitlines():
        s = ln.strip()
        if s.startswith("Captures:"):
            m = re.search(r"Captures:\s*(\d+)\s*\((\d+)w total\)", s)
            if m and "captures" not in head:
                head["captures"], head["windows"] = int(m.group(1)), int(m.group(2))
            m = re.search(r"V_max=\$?([\d,]+).*?Base=([\d,]+)", s)
            if m and "vmax" not in head:
                head["vmax"] = float(m.group(1).replace(",", ""))
                head["base"] = float(m.group(2).replace(",", ""))
            m = re.search(r"MaxPair=\$([\d.]+)", s)
            if m and "maxpair" not in head:
                head["maxpair"] = f"{float(m.group(1)) * 1e6:.0f}"
        if s.startswith("Latency"):
            m = re.search(r"Latency\s*:\s*(\d+)\s*ms", s)
            if m:
                head["latency"] = int(m.group(1))
        if s.startswith("CONFIG PARAMETERS"):
            mode = "p"; continue
        if s.startswith("CONFIG LEADERBOARD"):
            mode = "b"; continue
        if s.startswith("STRATEGY VERIFICATION"):
            mode = "g"; continue
        if s.startswith("SPLIT DIAGNOSTICS"):
            mode = "s"; continue
        if mode == "g":
            fs = [x for x in re.split(r"\s{2,}", s) if x]
            if len(fs) >= 9 and fs[0].isdigit() and fs[1] in ("0%", "3%"):
                ret = nums(fs[4])
                gates.append({
                    "rank": int(fs[0]), "tier": fs[1],
                    "is": money(fs[2]), "oos": money(fs[3]),
                    "retention": ret[0] if ret else None,
                    "retentionR": ret[1] if len(ret) > 1 else None,
                    "maxdd": pct(fs[5]), "drag_tail": fs[6],
                    "neighbors": fs[7], "verdict": fs[8]})
            continue
        if mode == "s":
            fs = [x for x in re.split(r"\s{2,}", s) if x]
            if len(fs) >= 8 and fs[0].isdigit() and fs[1] in ("0%", "3%"):
                splits[(int(fs[0]), fs[1])] = {
                    "is_windows": _window_count(fs[2]),
                    "oos_windows": _window_count(fs[3]),
                    "oos_p10": money(fs[4]),
                    "chron_oos": money(fs[5]),
                    "chron_is": money(fs[6])}
            continue
        if "|" not in ln:
            continue
        c = cells(ln)
        if len(c) < 3 or set(c[0]) <= set("-+"):
            continue
        if mode == "p" and c[0] == "Rank":
            header = c[2:]; continue
        if mode == "p":
            rid = re.search(r"#(\d+)/(\d+)", c[1])
            if rid:
                params[rid.group(1)] = dict(zip(header, c[2:]))
        elif mode == "b" and len(c) >= 11:
            rid = re.search(r"#(\d+)/(\d+)", c[1])
            if rid:
                roi = nums(c[6])
                board[rid.group(1)] = {
                    "deployed": money(c[2]), "pairs": money(c[3]), "returned": money(c[4]),
                    "win": pct(c[5]), "roi": roi[1] if len(roi) > 1 else None,
                    "net0": money(c[8]), "net3": money(c[10]),
                    "equity": money(c[11]) if len(c) > 11 else None}
    return {"params": params, "board": board, "gates": gates, "splits": splits, "head": head}


def git(root, *args):
    try:
        return subprocess.run(["git", *args], cwd=str(root), capture_output=True,
                              text=True, timeout=20).stdout.strip()
    except Exception:
        return ""


def sha256_of(path):
    p = pathlib.Path(path)
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None


def load_module(root, name, rel_path):
    """Load a repo script (for example scripts/equity_series.py) by path."""
    p = pathlib.Path(root) / rel_path
    if not p.exists():
        return None
    spec = importlib.util.spec_from_file_location(name, p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
