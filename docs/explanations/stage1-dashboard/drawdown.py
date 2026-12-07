"""Extract per-window net PnL from stage1 sweep replays and compute max drawdown and ROMAD.

The ledger carries no drawdown field. The per-window replay jsonl ends with a
`summary` event holding `net_pnl_micro`, so the chronological equity path is
recoverable per config. This script reads only the tail of each jsonl and caches
the result in drawdown.json.

ROMAD = return over max drawdown over the sample period = Net0 / MaxDD($).
Calmar is not computed: it needs a CAGR leg, and these samples span about one day.
"""
import glob
import json
import os
import re
import statistics as st
from concurrent.futures import ThreadPoolExecutor

BASE = os.path.dirname(os.path.abspath(__file__))
LEDGER_DIR = os.environ.get("STAGE1_LEDGER_DIR") or next(
    (d for d in (os.path.join(BASE, ".."),
                 os.path.join(BASE, "..", "..", "..", "logs", "sweeps", "stage1"),
                 os.path.join(BASE, "..", "..", "logs", "sweeps", "stage1"))
     if os.path.exists(os.path.join(d, "stage1-directional-ledger.jsonl"))), "")
LEDGER = os.path.join(LEDGER_DIR, "stage1-directional-ledger.jsonl")
SWEEP_GLOB = os.path.join(LEDGER_DIR, "stage1_S1-*")
OUT = os.path.join(BASE, "drawdown.json")
TAIL_BYTES = 16000


def window_epoch(path):
    """Window directory name carries the market epoch: 2026-12-03_btc-updown-5m-1796268900_1w."""
    match = re.search(r"-(\d{9,})_", os.path.basename(os.path.dirname(path)))
    return int(match.group(1)) if match else 0


def tail_net(path):
    """Return net_pnl_micro from the trailing summary event, or None."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - TAIL_BYTES))
            lines = f.read().splitlines()
        for line in reversed(lines):
            if b'"summary"' not in line:
                continue
            event = json.loads(line)
            if event.get("event") == "summary":
                return event["payload"].get("net_pnl_micro")
    except (OSError, ValueError):
        return None
    return None


def config_key(path):
    return os.path.basename(path)[:-len(".jsonl")]


def max_drawdown(cumulative):
    """Peak-to-trough of a chronological cumulative PnL path that starts at 0."""
    peak = worst = 0.0
    for value in cumulative:
        peak = max(peak, value)
        worst = max(worst, peak - value)
    return worst


def scan_sweep(sweep_dir):
    """Return {config_key: {"net_micro": int, "maxdd_micro": int, "windows": int}}."""
    windows = sorted(glob.glob(os.path.join(sweep_dir, "*", "*.jsonl")), key=window_epoch)
    if windows and window_epoch(windows[0]) == 0:
        raise SystemExit(f"cannot read window epoch from {windows[0]}")
    per_config = {}
    for path in windows:
        net = tail_net(path)
        if net is None:
            continue
        entry = per_config.setdefault(config_key(path), {"nets": [], "windows": 0})
        entry["nets"].append(net)
        entry["windows"] += 1
    for entry in per_config.values():
        cumulative, running = [], 0
        for net in entry["nets"]:
            running += net
            cumulative.append(running / 1e6)
        entry["net_usd"] = running / 1e6
        entry["maxdd_usd"] = max_drawdown(cumulative)
        del entry["nets"]
    return per_config


def main():
    records = [json.loads(line) for line in open(LEDGER, encoding="utf-8") if line.strip()]
    sweep_dirs = {os.path.basename(r["sweep_dir"]): r for r in records}
    found = {os.path.basename(d): d for d in glob.glob(SWEEP_GLOB) if os.path.isdir(d)}

    with ThreadPoolExecutor(max_workers=16) as pool:
        scanned = dict(zip(found.keys(), pool.map(scan_sweep, found.values())))

    out = {"meta": {"romad_definition": "Net0($) / MaxDD($) over the sample, chronological",
                    "windows_note": "window = 5 minute market", "sweeps": len(records)},
           "sweeps": []}
    matched = missing = 0
    for record in records:
        dir_name = os.path.basename(record["sweep_dir"])
        per_config = scanned.get(dir_name)
        if not per_config:
            missing += 1
            out["sweeps"].append({"id": record["sweep_id"], "windows": record["windows"],
                                  "cfgs": [], "error": "sweep dir not found or unreadable"})
            continue
        by_net = {}
        for key, entry in per_config.items():
            by_net.setdefault(round(entry["net_usd"], 2), []).append(entry)

        cfgs = []
        for cfg in record["all_configs"]:
            candidates = by_net.get(round(cfg["net0_usd"], 2), [])
            if not candidates:
                missing += 1
                cfgs.append({"id": cfg["config_id"], "rank": cfg["rank"], "maxdd_usd": None, "romad": None})
                continue
            matched += 1
            entry = candidates[0]
            deployed = cfg.get("deployed_usd") or 0.0
            dd = entry["maxdd_usd"]
            cfgs.append({
                "id": cfg["config_id"],
                "rank": cfg["rank"],
                "maxdd_usd": round(dd, 4),
                "maxdd_pct": round(100.0 * dd / deployed, 2) if deployed else None,
                "romad": round(cfg["net0_usd"] / dd, 2) if dd > 0 else None,
                "windows": entry["windows"],
            })

        romads = [c["romad"] for c in cfgs if c["romad"] is not None]
        base = record.get("baseline_ref") or {}
        base_dd = None
        base_romad = None
        for cfg, joined in zip(record["all_configs"], cfgs):
            if base and abs(cfg["net0_usd"] - base.get("net0_usd", 0)) < 0.005:
                base_dd, base_romad = joined["maxdd_usd"], joined["romad"]
                break
        out["sweeps"].append({
            "id": record["sweep_id"],
            "windows": record["windows"],
            "base_net0": base.get("net0_usd"),
            "base_maxdd": base_dd,
            "base_romad": base_romad,
            "romad_med": round(st.median(romads), 2) if romads else None,
            "cfgs": cfgs,
        })

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    print(f"sweeps {len(out['sweeps'])} | matched {matched} | unmatched {missing}")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
