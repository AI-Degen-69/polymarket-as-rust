# Build the Stage 2 gate-fix report from summary.txt files.
# New: logs/sweeps/stage2-gatefix/<block>/summary.txt (CHRON_RET_PCT = chronological per-window,
#      Drag/Tail printed as a statistic)
# Old: logs/sweeps/stage2-win-fix/<block>/ and logs/sweeps/stage2-kellyfix/<block>/ (pre-fix gates)
# Both gate-label generations parse: historical G1-G6 and the canonical unit-explicit IDs
# (MIN_WIN_N, IS_NET_0_USD, OOS_NET_0_USD, CHRON_RET_PCT, MAX_DD_PCT, NBR_PCT).
# Usage: python scripts/stage2-gate-report.py
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEW = os.path.join(ROOT, "logs", "sweeps", "stage2-gatefix")
OLD_DIRS = [os.path.join(ROOT, "logs", "sweeps", "stage2-win-fix"),
            os.path.join(ROOT, "logs", "sweeps", "stage2-kellyfix")]

MONEY = re.compile(r"([+-])\$([0-9,]+\.\d{2})")


def money(text):
    m = MONEY.search(text)
    if not m:
        return None
    v = float(m.group(2).replace(",", ""))
    return -v if m.group(1) == "-" else v


def parse_gate_rows(cols, new_style):
    """cols: rank tier IS OOS ret [retR] DD drag[/tail] nbr verdict

    The verdict token is copied verbatim, so historical FAIL(G3) and canonical
    FAIL(CHRON_RET_PCT) / UNDERPOWERED(MIN_WIN_N) all survive unchanged.
    """
    if new_style:
        return {"rank": int(cols[0]), "tier": cols[1], "is": cols[2], "oos": cols[3],
                "ret": cols[4].split("/")[0], "retR": cols[4].split("/")[1],
                "dd": cols[5], "dragtail": cols[6], "nbr": cols[7], "verdict": cols[8]}
    return {"rank": int(cols[0]), "tier": cols[1], "is": cols[2], "oos": cols[3],
            "ret": cols[4], "retR": "n/a", "dd": cols[5], "dragtail": cols[6],
            "nbr": cols[7], "verdict": cols[8]}


def read_block(path):
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        lines = f.read().splitlines()
    perf, gates = [], []
    # Three header generations: "Retain C/R" (before 2026-12-12), "G3 C/R", and "Chron Ret %".
    new_style = any("Retain C/R" in ln or "G3 C/R" in ln or "Chron Ret" in ln for ln in lines)
    mode = None
    for ln in lines:
        if "CONFIG LEADERBOARD - PERFORMANCE METRICS" in ln:
            mode = "perf"
            continue
        if "SURVIVAL GATES" in ln:
            mode = "gate"
            continue
        if mode == "perf":
            if ln.startswith("  -----+"):
                continue
            m = re.match(r"^\s+\S+\s+\|\s+#(\d+)/(\d+)\s+\|", ln)
            if m:
                cols = [c.strip() for c in ln.split("|")]
                perf.append({"label": "#%s/%s" % (m.group(1), m.group(2)),
                             "net0": money(cols[8]), "net3": money(cols[10])})
            elif perf and ln and not ln.startswith("  "):
                mode = None
        elif mode == "gate":
            if "Rank  Tier" in ln and "In Sample" in ln:
                continue
            cols = ln.split()
            if len(cols) == 9 and cols[0].isdigit():
                gates.append(parse_gate_rows(cols, new_style))
    return perf, gates, new_style


def block_map(root):
    out = {}
    if not os.path.isdir(root):
        return out
    for name in sorted(os.listdir(root)):
        p = os.path.join(root, name, "summary.txt")
        if os.path.isfile(p):
            out[name] = p
    return out


def main():
    new_blocks = block_map(NEW)
    old_blocks = {}
    for d in OLD_DIRS:
        old_blocks.update(block_map(d))
    rows = []
    for name in sorted(new_blocks):
        perf, gates, new_style = read_block(new_blocks[name])
        old = {}
        if name in old_blocks:
            _, og, _ = read_block(old_blocks[name])
            for g in og:
                if g["tier"] == "0%":
                    old[g["rank"]] = g
        for i, p in enumerate(perf):
            g0 = next((g for g in gates if g["rank"] == i + 1 and g["tier"] == "0%"), None)
            g3 = next((g for g in gates if g["rank"] == i + 1 and g["tier"] == "3%"), None)
            og = old.get(i + 1, {})
            rows.append({
                "block": name, "config": p["label"], "net0": p["net0"], "net3": p["net3"],
                "retC": g0["ret"] if g0 else "?", "retR": g0["retR"] if g0 else "?",
                "dd": g0["dd"] if g0 else "?", "ddOld": og.get("dd", "n/a"),
                "dragtail": g0["dragtail"] if g0 else "?", "verdict0": g0["verdict"] if g0 else "?",
                "verdict3": g3["verdict"] if g3 else "?",
            })
    hdr = ("| Block | Config | Net @0% | Net @3% | Chron Ret @0% | OOS median @0% | MaxDD new | MaxDD old "
           "| Drag/Tail | First fail @0% | Verdict @0% | Verdict @3% |")
    print(hdr)
    print("| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :--- | :--- |")
    for r in rows:
        first = r["verdict0"][5:-1] if r["verdict0"].startswith("FAIL(") else r["verdict0"]
        print("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["block"].replace("-", " "), r["config"],
            "%.2f" % r["net0"] if r["net0"] is not None else "?",
            "%.2f" % r["net3"] if r["net3"] is not None else "?",
            r["retC"], r["retR"], r["dd"], r["ddOld"], r["dragtail"], first,
            r["verdict0"], r["verdict3"]))
    ap0 = sum(1 for r in rows if r["verdict0"] == "APPROVED")
    ap3 = sum(1 for r in rows if r["verdict3"] == "APPROVED")
    print("\nRows: %d | APPROVED @0%%: %d | APPROVED @3%%: %d" % (len(rows), ap0, ap3))
    fails = {}
    for r in rows:
        v = r["verdict0"]
        k = v[5:-1] if v.startswith("FAIL(") else v
        fails[k] = fails.get(k, 0) + 1
    print("First fail @0%: " + ", ".join("%s %d" % (k, v) for k, v in sorted(fails.items(), key=lambda x: -x[1])))


if __name__ == "__main__":
    main()
