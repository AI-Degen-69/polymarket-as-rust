"""Extract per-window net PnL from stage1 sweep replays and compute max drawdown and ROMAD.

The ledger carries no drawdown field. The per-window replay jsonl ends with a
`summary` event holding `net_pnl_micro`, so the chronological equity path is
recoverable per config. This script reads only the tail of each jsonl and caches
the result in drawdown.json.

ROMAD = return over max drawdown over the sample period. Calmar is not computed:
it needs a CAGR leg, and these samples span about one day.

Two variants, per romad-short-horizon-performance (short-horizon RoMaD theory note):
  unit: Net0($) / MaxDD($)                 flat betting, any config
  pct:  (Net0/B0) / MaxDD%                 bankroll-scaled sizing (Kelly), B0 from the run
MaxDD% is measured against the running peak equity, never against deployed volume.
ROMAD is not time-normalized: compare only configs with the same window count.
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


def tail_summary(path):
    """Return (net_pnl_micro, kelly_initial_bankroll_micro) from the trailing summary event."""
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
                payload = event["payload"]
                return payload.get("net_pnl_micro"), payload.get("kelly_initial_bankroll_micro")
    except (OSError, ValueError):
        return None, None
    return None, None


def config_key(path):
    return os.path.basename(path)[:-len(".jsonl")]


def drawdown_pair(cumulative, bankroll):
    """Return (max_dd_usd, max_dd_pct) for a cumulative PnL path starting at 0.

    The equity peak is the running maximum of the path. The percentage form divides
    by that peak, matching the peak-equity denominator in the RoMaD spec. With a
    starting bankroll the peak is shifted by it, as the spec prepends initial equity.
    """
    peak = worst = worst_pct = 0.0
    for value in cumulative:
        peak = max(peak, value)
        worst = max(worst, peak - value)
        peak_equity = bankroll + peak
        if peak_equity > 0:
            worst_pct = max(worst_pct, (peak - value) / peak_equity)
    return worst, worst_pct


def scan_sweep(sweep_dir):
    """Return {config_key: {"windows": int, "bankroll": float, "net_usd": float, "maxdd_usd": float, "maxdd_pct_peak": float}}."""
    windows = sorted(glob.glob(os.path.join(sweep_dir, "*", "*.jsonl")), key=window_epoch)
    if windows and window_epoch(windows[0]) == 0:
        raise SystemExit(f"cannot read window epoch from {windows[0]}")
    per_config = {}
    for path in windows:
        net, bankroll = tail_summary(path)
        if net is None:
            continue
        entry = per_config.setdefault(config_key(path), {"nets": [], "windows": 0, "bankroll": 0})
        entry["nets"].append(net)
        entry["windows"] += 1
        # Kelly bankroll compounds across windows, so the last summary reports the
        # running bankroll. The percentage variant needs the starting bankroll.
        if bankroll and not entry["bankroll"]:
            entry["bankroll"] = bankroll / 1e6
    for entry in per_config.values():
        cumulative, running = [], 0
        for net in entry["nets"]:
            running += net
            cumulative.append(running / 1e6)
        entry["net_usd"] = running / 1e6
        entry["maxdd_usd"], entry["maxdd_pct_peak"] = drawdown_pair(cumulative, entry["bankroll"])
        del entry["nets"]
    return per_config


def expected_bankroll(cfg):
    raw = (cfg.get("params") or {}).get("Bankroll")
    if not raw or str(raw).lower() == "off":
        return 0.0
    m = re.search(r"\$(\d+(?:\.\d+)?)", str(raw))
    if m:
        return float(m.group(1))
    try:
        return float(raw)
    except (ValueError, TypeError):
        return 0.0


def main():
    if not LEDGER_DIR or not os.path.exists(LEDGER):
        raise SystemExit("stage1-directional-ledger.jsonl not found; set STAGE1_LEDGER_DIR")
    with open(LEDGER, encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]
    found = {os.path.basename(d): d for d in glob.glob(SWEEP_GLOB) if os.path.isdir(d)}

    with ThreadPoolExecutor(max_workers=16) as pool:
        scanned = dict(zip(found.keys(), pool.map(scan_sweep, found.values())))

    out = {"meta": {"romad_definition": "unit: Net0($)/MaxDD($) | pct: (Net0/B0)/MaxDD% on peak equity",
                    "spec": "romad-short-horizon-performance (short-horizon RoMaD theory note)",
                    "windows_note": "window = 5 minute market; compare only equal window counts",
                    "sweeps": len(records)},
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
        by_net_bk = {}
        for key, entry in per_config.items():
            net_key = round(entry["net_usd"], 2)
            bk_key = round(entry.get("bankroll") or 0.0, 2)
            by_net.setdefault(net_key, []).append(entry)
            by_net_bk.setdefault((net_key, bk_key), []).append(entry)

        cfgs = []
        for cfg in record["all_configs"]:
            net_key = round(cfg["net0_usd"], 2)
            exp_bk = round(expected_bankroll(cfg), 2)
            candidates = by_net_bk.get((net_key, exp_bk)) or by_net.get(net_key, [])
            if not candidates:
                missing += 1
                cfgs.append({"id": cfg["config_id"], "rank": cfg["rank"], "maxdd_usd": None, "romad": None})
                continue
            matched += 1
            entry = candidates[0]
            dd = entry["maxdd_usd"]
            bankroll = entry.get("bankroll") or 0.0
            dd_pct = entry.get("maxdd_pct_peak") or 0.0
            cfgs.append({
                "id": cfg["config_id"],
                "rank": cfg["rank"],
                "maxdd_usd": round(dd, 4),
                "maxdd_pct": round(100.0 * dd_pct, 4) if bankroll and dd_pct else None,
                "romad": round(cfg["net0_usd"] / dd, 2) if dd > 0 else None,
                "romad_pct": (round((cfg["net0_usd"] / bankroll) / dd_pct, 2)
                              if bankroll and dd_pct > 0 else None),
                "bankroll": round(bankroll, 2) if bankroll else None,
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
