"""Print the Stage 3 read sheet from the seven block summaries.

Usage:
    py -3 scripts/stage3-report.py
    py -3 scripts/stage3-report.py --dir logs/sweeps/stage2-gatefix

Prints one row per configuration: Net at 0% and 3%, chronological retention,
max drawdown, drag/tail, neighbours and the verdict. Then it lists the
APPROVED rows per track, in Net order. It names no finalist: PLAN.md section
6.3 also needs the worst single window from the run logs.
"""
import argparse, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
BLOCKS = [
    ("S2-01a-anchor-and-kelly-prob", "mixed"),
    ("S2-01b-kelly-ep07-toxic-plateau", "B"),
    ("S2-02a-kelly-ep07-cap100", "B"),
    ("S2-02b-kelly-scale-grid", "B"),
    ("S2-04a-small-safe-canary", "A"),
    ("S2-04d-leg1-const-notional", "diag"),
    ("S2-05d-maxpair-970k", "reserve"),
]
ROSTER = {
    ("S2-01a-anchor-and-kelly-prob", "#4/4"): "G1",
    ("S2-01b-kelly-ep07-toxic-plateau", "#3/5"): "G1",
    ("S2-02a-kelly-ep07-cap100", "#2/4"): "G1",
    ("S2-02a-kelly-ep07-cap100", "#3/4"): "G1",
    ("S2-02a-kelly-ep07-cap100", "#4/4"): "G1",
    ("S2-01b-kelly-ep07-toxic-plateau", "#2/5"): "G2",
    ("S2-04d-leg1-const-notional", "#4/4"): "G2",
    ("S2-05d-maxpair-970k", "#1/1"): "G2",
    ("S2-02b-kelly-scale-grid", "#1/6"): "G2",
    ("S2-04a-small-safe-canary", "#1/2"): "G2",
}


def money(s):
    m = re.search(r"[-+]?\$[\d,]+\.\d{2}", s or "")
    return float(m.group().replace("$", "").replace(",", "")) if m else None


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse(path):
    """Return (params, board, gates, windows).

    Gate rows parse from both label generations: historical G1-G6 summaries and the
    canonical-ID summaries (MIN_WIN_N, IS_NET_0_USD, OOS_NET_0_USD, CHRON_RET_PCT,
    MAX_DD_PCT, NBR_PCT). The verdict token is kept verbatim either way.
    """
    params, board, gates, header, wins = {}, [], [], [], None
    mode = None
    for ln in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        s = ln.strip()
        m = re.search(r"Captures:\s*\d+\s*\((\d+)w total\)", s)
        if m:
            wins = int(m.group(1))
        if s.startswith("CONFIG PARAMETERS"):
            mode = "p"; continue
        if s.startswith("CONFIG LEADERBOARD"):
            mode = "b"; continue
        if s.startswith("STRATEGY VERIFICATION"):
            mode = "g"; continue
        if mode == "g":
            fs = [x for x in re.split(r"\s{2,}", s) if x]
            if len(fs) < 9:
                # A wide verdict cell can touch its neighbour column; plain tokens still separate the row.
                fs = s.split()
            if len(fs) >= 9 and fs[0].isdigit() and fs[1] in ("0%", "3%"):
                gates.append({"rank": int(fs[0]), "tier": fs[1], "is": money(fs[2]),
                              "oos": money(fs[3]), "ret": fs[4], "dd": fs[5],
                              "dragtail": fs[6], "nbr": fs[7], "verdict": fs[8]})
            continue
        if "|" not in ln:
            continue
        c = cells(ln)
        if len(c) < 3 or set(c[0]) <= set("-+"):
            continue
        if mode == "p" and c[0] == "Rank":
            header = c[2:]; continue
        if mode == "p":
            r = re.search(r"#(\d+)/(\d+)", c[1])
            if r:
                params[r.group(1)] = dict(zip(header, c[2:]))
        elif mode == "b" and len(c) >= 11:
            r = re.search(r"#(\d+)/(\d+)", c[1])
            if r:
                board.append({"id": f"#{r.group(1)}/{r.group(2)}",
                              "net0": money(c[8]), "net3": money(c[10]),
                              "rank": len(board) + 1})
    return params, board, gates, wins


def track(block_class, params):
    if block_class != "mixed":
        return block_class
    return "B" if "(" in params.get("Bankroll", "") else "reserve"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(ROOT / "logs/sweeps/stage-3"))
    a = ap.parse_args()
    base = pathlib.Path(a.dir)
    rows, absent, wrong = [], [], []
    for block, cls in BLOCKS:
        p = base / block / "summary.txt"
        if not p.exists():
            absent.append(block); continue
        params, board, gates, wins = parse(p)
        if wins != 903:
            wrong.append(f"{block} ({wins} windows)")
        for b in board:
            g = next((x for x in gates if x["rank"] == b["rank"] and x["tier"] == "0%"), None)
            pr = params.get(b["id"][1:].split("/")[0], {})
            rows.append({"block": block, "id": b["id"], "track": track(cls, pr),
                         "net0": b["net0"], "net3": b["net3"],
                         "group": ROSTER.get((block, b["id"])), "gate": g})
    if not rows:
        sys.exit(f"no summaries under {base}")
    rows.sort(key=lambda r: (r["net0"] is None, -(r["net0"] or 0)))
    print("| Block | Config | Track | Grp | Net 0% | Net 3% | Chron Ret % | MaxDD | Drag/Tail | Nbr | Verdict |")
    print("| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | :--- | ---: | :--- |")
    for r in rows:
        g = r["gate"] or {}
        short = "-".join(r['block'].split("-")[:2])
        print(f"| {short} | {r['id']} | {r['track']} | {r['group'] or '-'} | "
              f"{r['net0']:.2f} | {r['net3']:.2f} | {g.get('ret','-')} | {g.get('dd','-')} | "
              f"{g.get('dragtail','-')} | {g.get('nbr','-')} | {g.get('verdict','-')} |")
    approved = [r for r in rows if (r["gate"] or {}).get("verdict") == "APPROVED"]
    print(f"\nrows={len(rows)} approved={len(approved)} blocks absent={len(absent)} windows!=903={len(wrong)}")
    for t in ("A", "B"):
        cand = [r for r in approved if r["track"] == t]
        print(f"Track {t} approved candidates: " + (", ".join(
            f"{'-'.join(r['block'].split('-')[:2])} {r['id']} ({r['net0']:+.2f})" for r in cand) or "none"))
    print("Finalist needs the worst-window tail bound from the run logs (PLAN.md 6.3).")
    if absent:
        print("MISSING BLOCK: " + "; ".join(absent))
    if wrong:
        print("WINDOW COUNT NOT 903: " + "; ".join(wrong) + " - voids that block.")


if __name__ == "__main__":
    main()
