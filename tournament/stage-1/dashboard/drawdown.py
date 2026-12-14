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
import hashlib
import json
import os
import re
import statistics as st
from concurrent.futures import ThreadPoolExecutor

BASE = os.path.dirname(os.path.abspath(__file__))
LEDGER_DIR = os.environ.get("STAGE1_LEDGER_DIR") or next(
    (d for d in (os.path.join(BASE, "..", "..", "..", "logs", "sweeps", "stage1"),
                 os.path.join(BASE, "..", "..", "logs", "sweeps", "stage1"),
                 os.path.join(BASE, ".."))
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
        entry = per_config.setdefault(
            config_key(path),
            {"nets": [], "windows": 0, "bankroll": 0.0, "incomplete": False},
        )
        net, bankroll = tail_summary(path)
        if net is None:
            entry["incomplete"] = True
            continue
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
        entry["eq"] = [round(v, 2) for v in cumulative]
        del entry["nets"]
    return per_config


STEM_PREFIX_MAP = {
    "xt": ("Cross Loss", "micro_usd"),
    "ep": ("Entry Prob", "num"),
    "epx": ("Entry Price", "usd"),
    "llt": ("Threshold", "usd"),
    "llw": ("Window Ms", "num"),
    "llc": ("Cooldown Ms", "num"),
    "lld": ("Direction", "str"),
    "hs": ("Hedge Skew", "num"),
    "t1c": ("Tier 1 Cap", "str"),
    "t1t": ("T1 Trigger", "usd"),
    "ed": ("Entry Delay", "sec"),
    "ec": ("Entry Cut", "sec"),
    "bk": ("Bankroll", "bankroll"),
    "kf": ("Kelly c", "num"),
    "ff": ("Fee Floor", "str"),
    "hy": ("Hysteresis", "num"),
    "ts": ("Toxic Spr", "micro_usd"),
    "tu": ("Toxic USD", "micro_usd"),
    "tw": ("Toxic Win", "num"),
    "ac": ("Admit Cxl", "str"),
    "ft": ("Flat Tol", "micro_num"),
    "l1c": ("Leg1 Cap", "micro_usd"),
    "l2e": ("L2 Edge", "micro_usd"),
    "l2m": ("L2 Mode", "str"),
    "l2t": ("L2 Tau", "sec"),
}


def parse_stem(key):
    """Parse replay config filename stem into parameter tokens."""
    tokens = {}
    parts = key.split("_")
    if parts and parts[0].startswith("g"):
        tokens["g"] = parts[0][1:]
    for part in parts[1:]:
        if part.startswith("var-"):
            tokens["var"] = part[4:]
        elif re.fullmatch(r"t\d+", part):
            tokens["t"] = part[1:]
        elif "-" in part:
            prefix, val = part.split("-", 1)
            if prefix in STEM_PREFIX_MAP:
                tokens[prefix] = val
    return tokens


def _norm_num(raw):
    s = str(raw).replace("p", ".").replace("$", "").replace(",", "").strip()
    for suf in ("sh", "ms", "s"):
        if s.endswith(suf):
            s = s[:-len(suf)]
    return float(s)


def _token_matches(kind, stem_val, ledger_val, prefix=None):
    sv = str(stem_val).strip()
    lv = str(ledger_val).strip()
    if sv == "off" or lv == "off":
        # S1-10 ledger formats Cross Loss=0 as "off"; net_usd disambiguates xt-0 vs xt-off.
        if prefix == "xt" and sv == "0" and lv == "off":
            return True
        return sv == lv
    if kind == "str":
        return sv.lower() == lv.lower()
    if kind == "bankroll":
        m = re.match(r"^([a-z]+)\s*\(", lv.lower())
        label = m.group(1) if m else lv.lstrip("$").lower()
        return sv.lower() == label
    try:
        s_num = _norm_num(sv)
        l_num = _norm_num(lv)
        if kind in ("micro_usd", "micro_num"):
            s_num = s_num / 1e6
        return abs(s_num - l_num) < 1e-6
    except ValueError:
        return sv == lv


def stem_matches_cfg(tokens, cfg):
    """Return True iff every token in the replay stem matches cfg['params']."""
    params = cfg.get("params") or {}
    if "g" in tokens and "Gamma" in params:
        if not _token_matches("num", tokens["g"], params["Gamma"]):
            return False
    if "var" in tokens and "Variance" in params:
        if not _token_matches("str", tokens["var"], params["Variance"]):
            return False
    if "t" in tokens and "Min Ticks" in params:
        if not _token_matches("num", tokens["t"], params["Min Ticks"]):
            return False
    for prefix, (pname, kind) in STEM_PREFIX_MAP.items():
        if prefix in tokens and pname in params:
            if not _token_matches(kind, tokens[prefix], params[pname], prefix=prefix):
                return False
    if "bk" in tokens and "Kelly c" in params:
        kelly_c = str(params["Kelly c"]).strip()
        if kelly_c == "off" and "kf" in tokens:
            return False
        if kelly_c != "off" and "kf" not in tokens:
            return False
    return True


def main():
    if not LEDGER_DIR or not os.path.exists(LEDGER):
        raise SystemExit("stage1-directional-ledger.jsonl not found; set STAGE1_LEDGER_DIR")
    with open(LEDGER, "rb") as f:
        ledger_bytes = f.read()
    ledger_sha256 = hashlib.sha256(ledger_bytes).hexdigest()
    records = [json.loads(line) for line in ledger_bytes.decode("utf-8").splitlines() if line.strip()]
    found = {os.path.basename(d): d for d in glob.glob(SWEEP_GLOB) if os.path.isdir(d)}

    with ThreadPoolExecutor(max_workers=16) as pool:
        scanned = dict(zip(found.keys(), pool.map(scan_sweep, found.values())))

    fp_rows = [
        f"{dname}:{ckey}:{entry['windows']}:{entry.get('incomplete', False)}"
        for dname in sorted(scanned)
        for ckey, entry in sorted(scanned[dname].items())
    ]
    replay_fingerprint = hashlib.sha256("\n".join(fp_rows).encode("utf-8")).hexdigest()

    out = {"meta": {"romad_definition": "unit: Net0($)/MaxDD($) | pct: (Net0/B0)/MaxDD% on peak equity",
                    "spec": "romad-short-horizon-performance (short-horizon RoMaD theory note)",
                    "windows_note": "window = 5 minute market; compare only equal window counts",
                    "ledger_sha256": ledger_sha256,
                    "replay_fingerprint": replay_fingerprint,
                    "sweeps": len(records)},
           "sweeps": []}
    matched = missing = ambiguous = incomplete = 0
    for record in records:
        dir_name = os.path.basename(record["sweep_dir"])
        per_config = scanned.get(dir_name)
        if not per_config:
            missing += 1
            out["sweeps"].append({"id": record["sweep_id"], "windows": record["windows"],
                                  "cfgs": [], "error": "sweep dir not found or unreadable"})
            continue
        parsed_keys = {key: parse_stem(key) for key in per_config}

        cfgs = []
        for cfg in record["all_configs"]:
            candidates = [
                entry for key, entry in per_config.items()
                if stem_matches_cfg(parsed_keys[key], cfg)
                and abs(entry["net_usd"] - cfg["net0_usd"]) < 0.02
            ]
            if len(candidates) != 1:
                if len(candidates) > 1:
                    ambiguous += 1
                else:
                    missing += 1
                cfgs.append({"id": cfg["config_id"], "rank": cfg["rank"],
                             "maxdd_usd": None, "maxdd_pct": None,
                             "romad": None, "romad_pct": None,
                             "bankroll": None, "windows": None})
                continue
            entry = candidates[0]
            if entry.get("incomplete") or entry["windows"] != record["windows"]:
                incomplete += 1
                cfgs.append({"id": cfg["config_id"], "rank": cfg["rank"],
                             "maxdd_usd": None, "maxdd_pct": None,
                             "romad": None, "romad_pct": None,
                             "bankroll": None, "windows": entry["windows"],
                             "incomplete": True})
                continue
            matched += 1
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
                "eq": entry.get("eq"),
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
    print(f"sweeps {len(out['sweeps'])} | matched {matched} | unmatched {missing} | ambiguous {ambiguous} | incomplete {incomplete}")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
