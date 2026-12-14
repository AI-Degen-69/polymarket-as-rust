"""Per-window equity series for the stage dashboards (account value by window).

Reads, per block directory, the tail of every window jsonl: the `window_end`
event (net_pnl_micro, complete) and the `summary` event
(kelly_initial_bankroll_micro, the opening account value of window 1 for
Kelly configs; absent for flat configs, whose opening value is 0).

Window directories sort by the market epoch in their name, so the series is
chronological. A stem with an incomplete or missing window is dropped, so a
chart line never silently bridges a gap. The dashboard builders match stems
to summary rows (stage3-tailcheck.match_row) and verify the series sum
against the row Net before charting it.

Usage:
    py -3 scripts/equity_series.py --dir logs/sweeps/stage-4 --out eq.json
"""
import argparse, importlib.util, json, pathlib, re
from concurrent.futures import ThreadPoolExecutor

TAIL_BYTES = 16384


def _epoch(name):
    m = re.search(r"-(\d{9,})_", name)
    return int(m.group(1)) if m else 0


def _tail_events(path):
    """(net_micro, complete, initial_bankroll_micro) from one window log tail."""
    net = complete = b0 = None
    try:
        with path.open("rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - TAIL_BYTES))
            lines = fh.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return None, None, None
    if size > TAIL_BYTES:
        lines = lines[1:]
    for ln in reversed(lines):
        if net is None and '"window_end"' in ln:
            try:
                ev = json.loads(ln)
            except ValueError:
                continue
            if ev.get("event") == "window_end":
                p = ev.get("payload") or {}
                net, complete = p.get("net_pnl_micro"), p.get("complete") is True
        if b0 is None and '"summary"' in ln:
            try:
                ev = json.loads(ln)
            except ValueError:
                continue
            if ev.get("event") == "summary":
                b0 = (ev.get("payload") or {}).get("kelly_initial_bankroll_micro")
        if net is not None and b0 is not None:
            break
    if net is None:  # tail cut the event off: fall back to a full read
        try:
            for ln in reversed(path.read_text(encoding="utf-8", errors="replace").splitlines()):
                if '"window_end"' in ln:
                    ev = json.loads(ln)
                    if ev.get("event") == "window_end":
                        p = ev.get("payload") or {}
                        net, complete = p.get("net_pnl_micro"), p.get("complete") is True
                        break
        except (OSError, ValueError):
            pass
    return net, complete, b0


def block_series(block_dir):
    """{stem: {"b0": usd|None, "eq": [cumulative net USD after each window]}}."""
    block_dir = pathlib.Path(block_dir)
    if not block_dir.is_dir():
        return {}
    wins = sorted((d for d in block_dir.iterdir() if d.is_dir()),
                  key=lambda d: (_epoch(d.name), d.name))
    jobs = [(f.stem, f) for w in wins for f in sorted(w.glob("*.jsonl"))]
    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(lambda j: _tail_events(j[1]), jobs))
    per = {}
    for (stem, _f), (net, complete, b0) in zip(jobs, results):
        e = per.setdefault(stem, {"b0": None, "nets": [], "bad": False, "n": 0})
        e["n"] += 1
        if net is None or complete is not True:
            e["bad"] = True
            continue
        e["nets"].append(net)
        if e["b0"] is None and b0:
            e["b0"] = b0 / 1e6
    out = {}
    for stem, e in per.items():
        if e["bad"] or len(e["nets"]) != e["n"] or not e["nets"]:
            continue
        cum, run = [], 0
        for n in e["nets"]:
            run += n
            cum.append(round(run / 1e6, 2))
        out[stem] = {"b0": e["b0"], "eq": cum}
    return out


def attach(series, params, net0_by_cid, maxpair="980000"):
    """Map stems to summary cids. Returns {cid: {"b0", "eq"}} for verified rows.

    A series is kept only when its stem matches exactly one parameter row and
    its final cumulative value matches that row's Net at 0% within 2 cents.
    Matching reuses scripts/stage3-tailcheck.py (match_row, KEYMAP).
    """
    root = pathlib.Path(__file__).resolve().parent
    spec = importlib.util.spec_from_file_location("tc", root / "stage3-tailcheck.py")
    tc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tc)
    tc.KEYMAP.setdefault("hs", "Hedge Skew")
    out = {}
    for stem, s in series.items():
        toks = []
        for t in stem.split("_"):
            if "-" in t:
                k, v = t.split("-", 1)
            elif re.fullmatch(r"b\d+", t):
                k, v = "MaxPair", t[1:]
            elif re.fullmatch(r"g\d+(?:p\d+)?", t):  # gamma prefix token, e.g. g0p04
                k, v = "g", t[1:]
            elif re.fullmatch(r"t\d+", t):           # min-ticks token, e.g. t1
                k, v = t, "1"
            else:
                continue
            if k in tc.KEYMAP:
                toks.append((k, tc.norm_token(v)))
        scored = sorted(((tc.match_row(toks, row, maxpair), cid)
                         for cid, row in params.items()), reverse=True)
        if not scored or scored[0][0] == 0:
            continue
        top = [cid for sc, cid in scored if sc == scored[0][0]]
        if len(top) != 1:
            continue
        cid = top[0]
        net = net0_by_cid.get(cid)
        if net is None or abs(s["eq"][-1] - net) > 0.02:
            continue
        out[cid] = s
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, help="run directory holding block subdirs")
    ap.add_argument("--out", required=True, help="output json path")
    a = ap.parse_args()
    base = pathlib.Path(a.dir)
    data = {}
    for block in sorted(d for d in base.iterdir() if d.is_dir()):
        s = block_series(block)
        if s:
            data[block.name] = s
            print(f"{block.name}: {len(s)} series")
    pathlib.Path(a.out).write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print("wrote", a.out)


if __name__ == "__main__":
    main()
