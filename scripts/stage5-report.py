"""Stage 5 read sheet: freeze decision over the Twin-2 latency replay.

Usage:
    py -3 scripts/stage5-report.py
    py -3 scripts/stage5-report.py --dir logs/sweeps/stage-5
    py -3 scripts/stage5-report.py --json tournament/stage-5/dashboard/data.json

Reads the six block summaries for Net, gates and parameters. Then reads every
window log to check integrity, to sum settlement and fees, and to bootstrap the
100 ms Net. The freeze rule is tournament/stage-5/PLAN.md section 5.
"""
import argparse, importlib.util, json, math, pathlib, random, re, sys
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOL_MICRO = 5000
BOOT_REPS = 10000
BOOT_SEED = 20261212

# Canonical cell ids from PLAN.md section 3, in plan order.
IDS = [
    ("C1", ("large", "0.25", "0.7", "off")),
    ("C2", ("large", "0.25", "0.7", "20000")),
    ("C3", ("large", "0.25", "0.7", "30000")),
    ("C4", ("large", "0.25", "0.7", "40000")),
    ("C5", ("large", "0.25", "0.7", "50000")),
    ("C6", ("1000", "0.25", "0.8", "20000")),
    ("C7", ("750", "0.25", "0.8", "20000")),
    ("C8", ("750", "0.3", "0.8", "20000")),
    ("C9", ("1000", "0.3", "0.8", "20000")),
]

BLOCKS = [
    ("S5-B1-lat40", "B1", 40, 5),
    ("S5-B1-lat100", "B1", 100, 5),
    ("S5-B1-lat250", "B1", 250, 5),
    ("S5-B2-lat40", "B2", 40, 4),
    ("S5-B2-lat100", "B2", 100, 4),
    ("S5-B2-lat250", "B2", 250, 4),
]


def _load(name, file_name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file_name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


s3 = _load("s3report", "stage3-report.py")
tail = _load("s3tail", "stage3-tailcheck.py")


def num(text):
    m = re.search(r"-?\d+(?:\.\d+)?", (text or "").replace(",", ""))
    return float(m.group()) if m else None


def pick(row, prefix):
    for k, v in row.items():
        if k.startswith(prefix):
            return v
    return ""


def norm_bank(text):
    low = (text or "").lower()
    if "off" in low or "flat" in low or not low:
        return "off"
    if "large" in low:
        return "large"
    v = num(text)
    return str(int(v)) if v is not None else low


def norm_tox(text):
    low = (text or "").lower()
    if "off" in low or not low:
        return "off"
    v = num(text)
    if v is None:
        return low
    # Summaries print dollars ($0.02). Log file names print micro units (20000).
    return str(int(round(v))) if v >= 1000 else str(int(round(v * 1e6)))


def config_key(row):
    return (norm_bank(pick(row, "Bankroll")), str(num(pick(row, "Kelly c")) or "off"),
            str(num(pick(row, "Entry Prob"))), norm_tox(pick(row, "Toxic Spr")))


def stem_key(stem):
    toks = {}
    for t in stem.split("_"):
        if "-" in t:
            k, v = t.split("-", 1)
            toks.setdefault(k, v.replace("p", ".") if re.fullmatch(r"\d+p\d+", v) else v)
    if not {"bk", "ep", "ts", "kf"} <= set(toks):
        return None
    return (norm_bank(toks["bk"]), str(num(toks["kf"]) or "off"),
            str(num(toks["ep"])), norm_tox(toks["ts"]))


def cell_id(key):
    return next((cid for cid, want in IDS if want == key), "C?")


def read_windows(block_dir):
    """{stem: {slug: net_micro}} and settlement/fee/n sums per stem."""
    nets, extra = {}, defaultdict(lambda: {"settlement": 0, "fees": 0, "n": 0})
    if not block_dir.exists():
        return nets, extra
    for cap in sorted(p for p in block_dir.iterdir() if p.is_dir()):
        for f in sorted(cap.glob("*.jsonl")):
            per = nets.setdefault(f.stem, {})
            for ev in tail.tail_json(f):
                if ev.get("event") != "window_end":
                    continue
                p = ev.get("payload") or {}
                if p.get("complete") is not True:
                    continue
                slug = p.get("market_slug") or "__row__"
                per[slug] = p.get("net_pnl_micro") or 0
                e = extra[f.stem]
                e["settlement"] += p.get("settlement_pnl_delta_micro") or 0
                e["fees"] += p.get("fees_paid_micro") or 0
                e["n"] += 1
    return nets, extra


def bootstrap_lower(values):
    rng = random.Random(BOOT_SEED)
    n = len(values)
    if n == 0:
        return None
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n
                   for _ in range(BOOT_REPS))
    return means[int(0.025 * BOOT_REPS)]


def pct(text):
    v = num(str(text).replace("%", ""))
    return v


def pnum(v):
    return "-" if v is None else f"{v:+.2f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(ROOT / "logs/sweeps/stage-5"))
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    base = pathlib.Path(a.dir)

    cells, integrity, blocks_seen = {}, [], []
    for block, fam, lat, count in BLOCKS:
        path = base / block / "summary.txt"
        if not path.exists():
            continue
        blocks_seen.append(block)
        params, board, gates, _ = s3.parse(path)
        rank_of = {rid: i + 1 for i, rid in enumerate(params)}
        by_id = {b["id"]: b for b in board}
        stem_by_key = {}
        nets, extra = read_windows(base / block)
        for stem in nets:
            sk = stem_key(stem)
            if sk:
                stem_by_key.setdefault(sk, stem)
        for rid, prow in params.items():
            key = config_key(prow)
            gate = next((x for x in gates if x["rank"] == rank_of[rid] and x["tier"] == "0%"), {})
            b = by_id.get(f"#{rid}/{count}", {})
            stem = stem_by_key.get(key)
            windows = nets.get(stem, {})
            s = sum(windows.values())
            n = len(windows)
            ok = (n == 903 and b.get("net0") is not None
                  and abs(s - round(b["net0"] * 1e6)) <= TOL_MICRO)
            integrity.append({"block": block, "key": key, "id": f"#{rid}/{count}", "n": n,
                              "sum": s / 1e6, "net": b.get("net0"), "ok": ok})
            cells.setdefault((fam, key), {})[lat] = {
                "block": block, "id": f"#{rid}/{count}", "net0": b.get("net0"),
                "gate": gate, "windows": windows,
                "settlement": extra[stem]["settlement"] if stem in extra else None,
                "fees": extra[stem]["fees"] if stem in extra else None}

    if not cells:
        sys.exit(f"no Stage 5 summaries under {base}")

    ok_rows = {(x["block"], x["key"]) for x in integrity if x["ok"]}
    rows = []
    for (fam, key), lat in sorted(cells.items()):
        r40, r100, r250 = lat.get(40), lat.get(100), lat.get(250)
        if not (r40 and r100 and r250):
            continue
        n40, n100, n250 = r40.get("net0"), r100.get("net0"), r250.get("net0")
        ret100 = 100.0 * n100 / n40 if n40 and n40 > 0 and n100 is not None else None
        ret250 = 100.0 * n250 / n40 if n40 and n40 > 0 and n250 is not None else None
        g40, g100 = r40.get("gate") or {}, r100.get("gate") or {}
        checks = dict.fromkeys(("F0", "F1", "F2", "F3", "F4", "F5", "F6"), False)
        boot = bootstrap_lower(list(r100.get("windows", {}).values()))
        boot_lo = None if boot is None else boot / 1e6
        trio = {r40["block"], r100["block"], r250["block"]}
        checks["F0"] = all((b, key) in ok_rows for b in trio)
        checks["F1"] = g40.get("verdict") == "APPROVED" and (n40 or 0) > 0
        checks["F2"] = (n100 or 0) > 0
        checks["F3"] = ret100 is not None and ret100 >= 50.0
        checks["F4"] = boot_lo is not None and boot_lo > 0
        dd = pct(g100.get("dd"))
        checks["F5"] = (100.0 if dd is None else dd) <= 25.0
        checks["F6"] = (pct(g100.get("nbr")) or 0) >= 60.0
        rows.append({"family": fam, "key": key, "net40": n40, "net100": n100, "net250": n250,
                     "ret100": ret100, "ret250": ret250, "gate100": g100, "checks": checks,
                     "boot_lo": boot_lo, "eligible": all(checks.values()),
                     "settlement100": (r100.get("settlement") or 0) / 1e6,
                     "fees100": (r100.get("fees") or 0) / 1e6})

    print("| Cell | Family | Bankroll | c | EP | Tox | Net40 | Net100 | Net250 | Ret100 | Ret250 | DD100 | Nbr100 | Boot lo 100 | F0 | F1 | F2 | F3 | F4 | F5 | F6 | Freeze |")
    print("| :--- | :--- | :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
    for r in sorted(rows, key=lambda x: -(x["net100"] or -9e9)):
        cid = cell_id(r["key"])
        b, c, ep, tox = r["key"]
        g, ch = r["gate100"], r["checks"]
        r100 = "-" if r["ret100"] is None else f"{r['ret100']:.0f}%"
        r250 = "-" if r["ret250"] is None else f"{r['ret250']:.0f}%"
        marks = ["Y" if ch[k] else "N" for k in ("F0", "F1", "F2", "F3", "F4", "F5", "F6")]
        print(f"| {cid} | {r['family']} | {b} | {c} | {ep} | {tox} | {pnum(r['net40'])} | "
              f"{pnum(r['net100'])} | {pnum(r['net250'])} | {r100} | {r250} | "
              f"{g.get('dd', '-')} | {g.get('nbr', '-')} | {pnum(r['boot_lo'])} | "
              + " | ".join(marks) + f" | {'YES' if r['eligible'] else '-'} |")

    bad = [x for x in integrity if not x["ok"]]
    complete = (len(blocks_seen) == len(BLOCKS) and len(cells) == len(IDS)
                and all(len(lat) == 3 for lat in cells.values()))
    print(f"\ncells={len(rows)} windows_checked={len(integrity)} integrity_failures={len(bad)}")
    for b in bad[:20]:
        print(f"VOID: {b['block']} {b['id']} n={b['n']} sum={b['sum']:+.2f} net={b['net']}")
    incomplete = not complete or len(rows) != len(IDS)
    if incomplete:
        print(f"read=INCOMPLETE blocks={len(blocks_seen)}/{len(BLOCKS)} rows={len(rows)}/{len(IDS)}")
        print("freeze: INCOMPLETE (no decision without all six blocks and nine cells)")

    winner = None if incomplete else max((r for r in rows if r["eligible"]),
                                         key=lambda r: (r["net100"] if r["net100"] is not None else -9e9,
                                                        r["net250"] if r["net250"] is not None else -9e9),
                                         default=None)
    if winner:
        b, c, ep, tox = winner["key"]
        print(f"\nfreeze: CANDIDATE {cell_id(winner['key'])} bankroll={b} c={c} EP={ep} toxic={tox} "
              f"net100={winner['net100']:+.2f} ret100={winner['ret100']:.0f}%")
        if winner["net250"] is None or winner["net250"] <= 0 or \
                winner["ret250"] is None or winner["ret250"] < 50.0:
            print("label: LATENCY-250 (250 ms Net <= 0 or retention < 50%)")
        print(f"settlement@100ms={winner['settlement100']:+.2f} fees@100ms={winner['fees100']:+.2f}")
    elif not incomplete:
        print("\nfreeze: NO-FREEZE (no cell passes F0-F6). Stage 6 stays blocked.")
        print("track A: no candidate (recorded before the run).")

    if a.json:
        out = [{"id": cell_id(r["key"]), "family": r["family"], "key": list(r["key"]), "net40": r["net40"],
                "net100": r["net100"], "net250": r["net250"], "ret100": r["ret100"],
                "ret250": r["ret250"], "checks": r["checks"], "eligible": r["eligible"],
                "gate100": r["gate100"], "boot_lo": r["boot_lo"],
                "settlement100": r["settlement100"], "fees100": r["fees100"]} for r in rows]
        p = pathlib.Path(a.json)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"cells": out, "integrity_failures": len(bad),
                                 "complete": not incomplete},
                                ensure_ascii=False, indent=1), encoding="utf-8")
    if bad:
        sys.exit(1)
    if incomplete:
        sys.exit(2)


if __name__ == "__main__":
    main()
