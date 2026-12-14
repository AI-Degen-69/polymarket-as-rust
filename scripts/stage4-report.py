"""Print the Stage 4 read sheet from the nine block summaries.

Usage:
    py -3 scripts/stage4-report.py
    py -3 scripts/stage4-report.py --dir logs/sweeps/stage-4 --parent-dir logs/sweeps/stage-3
    py -3 scripts/stage4-report.py --blocks S4-01b-cap100 S4-L01b-lat100

Prints one row per configuration with its arm, its Stage 3 parent, parent-relative
retention, Net, gates and verdict. Then it lists the eligible variants per family
and the flag state of every TAIL-REVIEW parent (PLAN.md sections 6.2 and 6.3).
It names no finalist: the freeze happens before Stage 6.
"""
import argparse, importlib.util, json, math, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
PAIRED = ROOT / "tournament/stage-4/dashboard/paired.json"


def _load(mod_name, file_name):
    spec = importlib.util.spec_from_file_location(mod_name, ROOT / "scripts" / file_name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


s3 = _load("s3report", "stage3-report.py")

# (block directory, track class) in PLAN.md section 5 order.
BLOCKS = [
    ("S4-01a-cap100", "mixed"),
    ("S4-01b-cap100", "B"),
    ("S4-02b-cap100", "B"),
    ("S4-01c-ep08-toxic", "B"),
    ("S4-02b-tox20000", "B"),
    ("S4-L01a-lat100", "mixed"),
    ("S4-L01b-lat100", "B"),
    ("S4-L02a-lat100", "B"),
    ("S4-L02b-lat100", "B"),
]

# Stage 4 block -> (Stage 3 block, arm label).
PARENT_BLOCK = {
    "S4-01a-cap100": ("S2-01a-anchor-and-kelly-prob", "cap $100"),
    "S4-01b-cap100": ("S2-01b-kelly-ep07-toxic-plateau", "cap $100"),
    "S4-02b-cap100": ("S2-02b-kelly-scale-grid", "cap $100"),
    "S4-01c-ep08-toxic": ("S2-01a-anchor-and-kelly-prob", "tox neighbour"),
    "S4-02b-tox20000": ("S2-02b-kelly-scale-grid", "tox neighbour"),
    "S4-L01a-lat100": ("S2-01a-anchor-and-kelly-prob", "lat 100ms"),
    "S4-L01b-lat100": ("S2-01b-kelly-ep07-toxic-plateau", "lat 100ms"),
    "S4-L02a-lat100": ("S2-02a-kelly-ep07-cap100", "lat 100ms"),
    "S4-L02b-lat100": ("S2-02b-kelly-scale-grid", "lat 100ms"),
}

# Rows that do not keep the parent row number. Everything else maps 1:1.
PARENT_ROW = {
    "S4-01c-ep08-toxic": {1: "#4/4", 2: "#4/4", 3: "#4/4"},
    "S4-02b-tox20000": {1: "#3/6", 2: "#4/6", 3: "#5/6", 4: "#6/6"},
}

FLAGGED = (
    [("S2-01a", "#2/4"), ("S2-01a", "#4/4")]
    + [("S2-01b", f"#{i}/5") for i in range(1, 6)]
    + [("S2-02b", f"#{i}/6") for i in range(3, 7)]
)


def short(block):
    return "-".join(block.split("-")[:2])


def parent_of(block, cfg_id):
    """Return (stage-3 short block, row id) for a Stage 4 row."""
    idx = int(cfg_id.split("/")[0].lstrip("#"))
    override = PARENT_ROW.get(block)
    if override:
        return short(PARENT_BLOCK[block][0]), override.get(idx, cfg_id)
    return short(PARENT_BLOCK[block][0]), cfg_id


def parent_nets(parent_dir):
    """Map (short block, row id) -> Net at 0% from the Stage 3 summaries."""
    nets = {}
    for block, _cls in s3.BLOCKS:
        path = pathlib.Path(parent_dir) / block / "summary.txt"
        if not path.exists():
            continue
        _params, board, _gates, _wins = s3.parse(path)
        for b in board:
            nets[(short(block), b["id"])] = b["net0"]
    return nets


def paired_intervals(base):
    """{(block, row): (lo, hi)} from paired.json, or None when it lags the logs."""
    if not PAIRED.exists():
        return None
    stamp = PAIRED.stat().st_mtime
    for block, _cls in BLOCKS:
        p = base / block / "summary.txt"
        if p.exists() and p.stat().st_mtime > stamp + 1:
            return None
    data = json.loads(PAIRED.read_text(encoding="utf-8"))
    return {(b, r): (v["lo"], v["hi"])
            for b, rows in data.items() for r, v in rows.items() if v.get("lo") is not None}


def fmt_ci(ci):
    return f" ({math.floor(ci[0] + 0.5)}…{math.floor(ci[1] + 0.5)})"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(ROOT / "logs/sweeps/stage-4"))
    ap.add_argument("--parent-dir", default=str(ROOT / "logs/sweeps/stage-3"))
    ap.add_argument("--blocks", nargs="*", default=None)
    a = ap.parse_args()

    base = pathlib.Path(a.dir)
    nets = parent_nets(a.parent_dir)
    if not nets:
        print(f"note: no Stage 3 summaries under {a.parent_dir}; retention prints '-'")

    rows, absent = [], []
    intervals = paired_intervals(base)
    # A block that exists on disk counts as run, even when --blocks filters it out.
    present = {b for b, _cls in BLOCKS if (base / b / "summary.txt").exists()}
    all_ran = len(present) == len(BLOCKS)
    for block, cls in BLOCKS:
        if a.blocks and block not in a.blocks:
            continue
        path = base / block / "summary.txt"
        if not path.exists():
            absent.append(block)
            continue
        params, board, gates, _wins = s3.parse(path)
        for b in board:
            g = next((x for x in gates if x["rank"] == b["rank"] and x["tier"] == "0%"), None) or {}
            p_block, p_id = parent_of(block, b["id"])
            p_net = nets.get((p_block, p_id))
            ret = None
            if p_net and p_net > 0 and b["net0"] is not None:
                ret = 100.0 * b["net0"] / p_net
            eligible = (
                g.get("verdict") == "APPROVED"
                and (b["net0"] or 0) > 0
                and ret is not None
                and ret >= 50.0
            )
            rows.append({
                "block": block, "arm": PARENT_BLOCK[block][1], "id": b["id"],
                "track": s3.track(cls, params.get(b["id"][1:].split("/")[0], {})),
                "net0": b["net0"], "net3": b["net3"], "parent": f"{p_block} {p_id}",
                "p_net": p_net, "ret": ret, "gate": g, "eligible": eligible,
            })

    if not rows:
        sys.exit(f"no Stage 4 summaries under {base}")

    print("note: 'Net vs parent %' = Net(variant) / Net(parent) over 903 windows (eligibility condition 3). "
          "The bracket is its paired 95% interval. "
          "'Chron Ret %' = chronological-tail retention per window (CHRON_RET_PCT) / random-split median retention (diagnostic). "
          "The two measures differ.")
    if intervals is None:
        print("note: paired.json is missing or older than the run logs. The 95% interval is omitted. "
              "Rebuild it with scripts/stage4-paired.py --json tournament/stage-4/dashboard/paired.json")
    print("| Block | Arm | Config | Track | Net 0% | Parent | Parent Net | Net vs parent % (95%) | Chron Ret % | MaxDD | Nbr | Verdict | Eligible |")
    print("| :--- | :--- | :--- | :--- | ---: | :--- | ---: | ---: | ---: | ---: | ---: | :--- | :--- |")
    for r in sorted(rows, key=lambda x: (x["block"], int(x["id"].split("/")[0].lstrip("#")))):
        g = r["gate"]
        net = f"{r['net0']:+.2f}" if r["net0"] is not None else "-"
        pnet = f"{r['p_net']:+.2f}" if r["p_net"] is not None else "-"
        ci = (intervals or {}).get((r["block"], r["id"]))
        ret = f"{r['ret']:.0f}%" if r["ret"] is not None else "-"
        if ci:
            ret += fmt_ci(ci)
        print(f"| {r['block']} | {r['arm']} | {r['id']} | {r['track']} | {net} | {r['parent']} | "
              f"{pnet} | {ret} | {g.get('ret', '-')} | {g.get('dd', '-')} | {g.get('nbr', '-')} | "
              f"{g.get('verdict', '-')} | {'yes' if r['eligible'] else 'no'} |")

    eligible = [r for r in rows if r["eligible"]]
    print(f"\nrows={len(rows)} eligible={len(eligible)} blocks_absent={len(absent)}")

    for arm in ("cap $100", "tox neighbour", "lat 100ms"):
        cand = [r for r in eligible if r["arm"] == arm]
        print(f"{arm}: " + (", ".join(f"{r['block']} {r['id']}" for r in cand) or "none"))

    print("\nFlag clearance (PLAN.md 6.3):")
    # PLAN.md 6.3: the flag rules apply once all nine summaries exist. Until then a
    # parent with no eligible variant is PENDING, not held.
    ran = present

    def candidates(pb, pid):
        out = set()
        for b in PARENT_BLOCK:
            if short(PARENT_BLOCK[b][0]) != pb:
                continue
            mapping = PARENT_ROW.get(b)
            if mapping and pid not in mapping.values():
                continue
            out.add(b)
        return out

    for p_block, p_id in FLAGGED:
        cand = [r for r in eligible if r["parent"] == f"{p_block} {p_id}"]
        waiting = sorted(candidates(p_block, p_id) - ran)
        if cand:
            state = "CLEARED"
        elif not all_ran:
            state = "PENDING"
        else:
            state = "HOLDS-FLAG"
        if cand:
            detail = ", ".join(f"{r['block']} {r['id']}" for r in cand)
        elif waiting:
            detail = "waiting: " + ", ".join(waiting)
        elif not all_ran:
            detail = f"no eligible variant, {len(BLOCKS) - len(present)} blocks unrun"
        else:
            detail = "no eligible variant"
        print(f"  {p_block} {p_id}: {state} ({detail})")

    print("\nnote: Eligible reads the numbers only. Condition 4 of PLAN.md section 6.2 (log integrity) "
          "comes from: py -3 scripts/stage3-tailcheck.py --stage 4")

    if absent:
        print("\nMISSING BLOCK: " + "; ".join(absent))
    print(f"blocks present={len(present)} of {len(BLOCKS)}")


if __name__ == "__main__":
    main()
