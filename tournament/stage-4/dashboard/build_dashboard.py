"""Build the Stage 4 dashboard (data.json + stage-4-dashboard.html).

Sources, in order of preference:

1. logs/sweeps/stage-4/<block>/summary.txt - the Stage 4 run.
2. logs/sweeps/stage-3/<block>/summary.txt - parent Net for retention.
3. dashboard/record.json - the durable record, used when the logs are absent.

Worst windows are read from the run logs through scripts/stage3-tailcheck.py
(--stage 4). When the logs are absent, the recorded values in record.json are
used. The committed stage-4-dashboard.html is the durable record, because logs
are git-ignored.

The paired interval comes from dashboard/paired.json. The build stops when that
file is older than the run logs, because one rebuild would then print old
intervals next to fresh Net values. Pass --refresh-paired to rebuild it first.

Run:
    py -3 tournament/stage-4/dashboard/build_dashboard.py
    py -3 tournament/stage-4/dashboard/build_dashboard.py --run-dir <dir> --parent-dir <dir>
    py -3 tournament/stage-4/dashboard/build_dashboard.py --refresh-paired ...
"""
import argparse, datetime, hashlib, importlib.util, json, pathlib, re, subprocess, sys

BASE = pathlib.Path(__file__).resolve().parent
ROOT = pathlib.Path(__file__).resolve().parents[3]
CSS = ROOT / "tournament/dashboard.css"
PLAN = ROOT / "tournament/stage-4/PLAN.md"
POOL = ROOT / "tournament/stage-3/inputs/pristine-903w.txt"
MANIFEST = ROOT / "data/pristine/manifest.json"
BIN = ROOT / "target/release/poly-as.exe"
RECORD = BASE / "record.json"
PAIRED = BASE / "paired.json"
POOL_SHA = "8E75D610CC93743DFC2A120A2C9266192CFC0BC2EE60F00AA5C3B0BB13DB0E1F"

# block id, arm, parent block, config count, grid (one dict per config, sweep order)
BLOCKS = [
    ("S4-01a-cap100", "cap", "S2-01a-anchor-and-kelly-prob", 4,
     [dict(Bankroll="off", EP="0.7", Cap="$100"), dict(Bankroll="off", EP="0.8", Cap="$100"),
      dict(Bankroll="large", EP="0.7", Cap="$100"), dict(Bankroll="large", EP="0.8", Cap="$100")]),
    ("S4-01b-cap100", "cap", "S2-01b-kelly-ep07-toxic-plateau", 5,
     [dict(Bankroll="large", EP="0.7", Tox="off", Cap="$100"),
      dict(Bankroll="large", EP="0.7", Tox="$0.02", Cap="$100"),
      dict(Bankroll="large", EP="0.7", Tox="$0.03", Cap="$100"),
      dict(Bankroll="large", EP="0.7", Tox="$0.04", Cap="$100"),
      dict(Bankroll="large", EP="0.7", Tox="$0.05", Cap="$100")]),
    ("S4-02b-cap100", "cap", "S2-02b-kelly-scale-grid", 6,
     [dict(Bankroll="500", c="0.25", Cap="$100"), dict(Bankroll="500", c="0.30", Cap="$100"),
      dict(Bankroll="750", c="0.25", Cap="$100"), dict(Bankroll="750", c="0.30", Cap="$100"),
      dict(Bankroll="1000", c="0.25", Cap="$100"), dict(Bankroll="1000", c="0.30", Cap="$100")]),
    ("S4-01c-ep08-toxic", "tox", "S2-01a-anchor-and-kelly-prob", 3,
     [dict(Bankroll="large", EP="0.8", Tox="off"), dict(Bankroll="large", EP="0.8", Tox="$0.02"),
      dict(Bankroll="large", EP="0.8", Tox="$0.03")]),
    ("S4-02b-tox20000", "tox", "S2-02b-kelly-scale-grid", 4,
     [dict(Bankroll="750", c="0.25", Tox="$0.02"), dict(Bankroll="750", c="0.30", Tox="$0.02"),
      dict(Bankroll="1000", c="0.25", Tox="$0.02"), dict(Bankroll="1000", c="0.30", Tox="$0.02")]),
    ("S4-L01a-lat100", "lat", "S2-01a-anchor-and-kelly-prob", 4,
     [dict(Bankroll="off", EP="0.7", Lat="100"), dict(Bankroll="off", EP="0.8", Lat="100"),
      dict(Bankroll="large", EP="0.7", Lat="100"), dict(Bankroll="large", EP="0.8", Lat="100")]),
    ("S4-L01b-lat100", "lat", "S2-01b-kelly-ep07-toxic-plateau", 5,
     [dict(Bankroll="large", EP="0.7", Tox="off", Lat="100"),
      dict(Bankroll="large", EP="0.7", Tox="$0.02", Lat="100"),
      dict(Bankroll="large", EP="0.7", Tox="$0.03", Lat="100"),
      dict(Bankroll="large", EP="0.7", Tox="$0.04", Lat="100"),
      dict(Bankroll="large", EP="0.7", Tox="$0.05", Lat="100")]),
    ("S4-L02a-lat100", "lat", "S2-02a-kelly-ep07-cap100", 4,
     [dict(Bankroll="large", EP="0.7", Tox="off", Cap="$100", Lat="100"),
      dict(Bankroll="large", EP="0.7", Tox="$0.02", Cap="$100", Lat="100"),
      dict(Bankroll="large", EP="0.7", Tox="$0.03", Cap="$100", Lat="100"),
      dict(Bankroll="large", EP="0.7", Tox="$0.04", Cap="$100", Lat="100")]),
    ("S4-L02b-lat100", "lat", "S2-02b-kelly-scale-grid", 6,
     [dict(Bankroll="500", c="0.25", Lat="100"), dict(Bankroll="500", c="0.30", Lat="100"),
      dict(Bankroll="750", c="0.25", Lat="100"), dict(Bankroll="750", c="0.30", Lat="100"),
      dict(Bankroll="1000", c="0.25", Lat="100"), dict(Bankroll="1000", c="0.30", Lat="100")]),
]

ARM_NAME = {"cap": "תקרת Kelly $100", "tox": "מרווח רעילות שכן", "lat": "ריפרליי 100ms"}

PARENT_ROW = {
    "S4-01c-ep08-toxic": {1: "#4/4", 2: "#4/4", 3: "#4/4"},
    "S4-02b-tox20000": {1: "#3/6", 2: "#4/6", 3: "#5/6", 4: "#6/6"},
}

FLAGGED = ([("S2-01a", "#2/4"), ("S2-01a", "#4/4")]
           + [("S2-01b", f"#{i}/5") for i in range(1, 6)]
           + [("S2-02b", f"#{i}/6") for i in range(3, 7)])


def short(block):
    return "-".join(block.split("-")[:2])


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


def parse(path):
    """Parse one summary.txt into params, board, gates and the block header."""
    params, board, gates, header, head = {}, {}, [], [], {}
    mode = None
    for ln in path.read_text(errors="replace").splitlines():
        s = ln.strip()
        if s.startswith("Captures:") and "V_max=" in s and not head.get("vmax"):
            m = re.search(r"Captures:\s*(\d+)\s*\((\d+)w total\)", s)
            if m:
                head["captures"], head["windows"] = int(m.group(1)), int(m.group(2))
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
                board[rid.group(1)] = {"net0": money(c[8]), "net3": money(c[10])}
    return {"params": params, "board": board, "gates": gates, "head": head}


def board_nets(path):
    """Map full row id ('#2/5') -> Net 0% from one summary."""
    p = parse(path)
    total = len(p["params"]) or len(p["board"])
    return {f"#{cid}/{total}": b["net0"] for cid, b in p["board"].items()}


def live_params(p, head, fallback):
    """Row parameters from the summary itself.

    The static grid is a fallback only: the sweep enumerates configs, but the
    summary lists them in Net order. Reading the row keeps the two aligned.
    """
    out = dict(fallback)
    bank = (p.get("Bankroll") or "").strip()
    m = re.search(r"\$(\d+)", bank)
    if bank.lower().startswith("large"):
        out["Bankroll"] = "large"
    elif m:
        out["Bankroll"] = m.group(1)
    for col, key, numeric in (("Entry Prob", "EP", True), ("Kelly c", "c", True),
                              ("Toxic Spr", "Tox", False)):
        v = (p.get(col) or "").strip()
        if v and (not numeric or re.fullmatch(r"-?\d+(?:\.\d+)?", v)):
            out[key] = v
    if head.get("latency"):
        out["Lat"] = str(head["latency"])
    return out


def git(*args):
    try:
        return subprocess.run(["git", *args], cwd=str(ROOT), capture_output=True,
                              text=True, timeout=20).stdout.strip()
    except Exception:
        return ""


def sha256_of(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def worst_from_logs(run_dir):
    """Worst window and void rows from the run logs, through the tail checker."""
    script = ROOT / "scripts/stage3-tailcheck.py"
    if not script.exists():
        return {}, []
    try:
        out = subprocess.run([sys.executable, str(script), "--stage", "4", "--dir", str(run_dir)],
                             capture_output=True, text=True, timeout=900).stdout
    except Exception:
        return {}, []
    worst, void = {}, []
    for ln in out.splitlines():
        if not ln.startswith("| S4-"):
            continue
        c = cells(ln)
        # Columns: Block | Config | Track | Net | Sum | Diff | Win | Incompl | Worst.
        # An unmatched stem prints "-" for Track and Worst.
        if len(c) < 9:
            continue
        rid = re.match(r"#\d+/\d+", c[1] or "")
        if not rid:
            continue
        key = f"{c[0]} {rid.group(0)}"
        if c[8] not in ("-", ""):
            worst[key] = float(c[8].replace("+", ""))
        if c[2] == "-":
            void.append(key)
    return worst, void


def load_eq_module():
    script = ROOT / "scripts/equity_series.py"
    if not script.exists():
        return None
    spec = importlib.util.spec_from_file_location("equity_series", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def equity_for_block(eqs_mod, run_dir, block, parsed):
    """Per-window account series {cid: {b0, eq}} for one measured block."""
    if eqs_mod is None or not (run_dir / block).is_dir():
        return {}
    series = eqs_mod.block_series(run_dir / block)
    text = (run_dir / block / "summary.txt").read_text(encoding="utf-8-sig", errors="replace")
    mx = re.search(r"MaxPair=\$([\d.]+)", text)
    maxpair = f"{float(mx.group(1)) * 1e6:.0f}" if mx else "980000"
    net0 = {cid: b.get("net0") for cid, b in parsed["board"].items()}
    return eqs_mod.attach(series, parsed["params"], net0, maxpair)


def paired_stale(run_dir, parent_dir):
    """Return (reason, newer log) when paired.json lags the run logs."""
    newest = None
    for block, _arm, pblock, _count, _grid in BLOCKS:
        for p in (run_dir / block / "summary.txt", parent_dir / pblock / "summary.txt"):
            if p.exists() and (newest is None or p.stat().st_mtime > newest[0]):
                newest = (p.stat().st_mtime, p)
    if newest is None:
        return None, None
    if not PAIRED.exists():
        return "missing", newest[1]
    if newest[0] > PAIRED.stat().st_mtime + 1:
        return "old", newest[1]
    return None, None


def stamp(path):
    t = datetime.datetime.fromtimestamp(path.stat().st_mtime, datetime.timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%MZ")


def refresh_paired(run_dir, parent_dir):
    script = ROOT / "scripts/stage4-paired.py"
    print("paired.json is older than the run logs. Rebuilding it from the logs "
          "(one pass over the window logs, a few minutes).")
    proc = subprocess.run([sys.executable, str(script), "--dir", str(run_dir),
                           "--parent-dir", str(parent_dir), "--json", str(PAIRED)])
    if proc.returncode != 0:
        sys.exit("stage-4-dashboard: the paired refresh failed; the page was not rebuilt")
    print(f"paired.json rebuilt at {stamp(PAIRED)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh-paired", action="store_true",
                    help="rebuild paired.json from the logs when it is older")
    ap.add_argument("--run-dir", default=str(ROOT / "logs/sweeps/stage-4"))
    ap.add_argument("--parent-dir", default=str(ROOT / "logs/sweeps/stage-3"))
    ap.add_argument("--bin", default=str(BIN))
    # data/pristine is not in every checkout. Point at the one that holds the pool.
    ap.add_argument("--data-dir", default=str(ROOT / "data"))
    a = ap.parse_args()
    run_dir = pathlib.Path(a.run_dir)
    parent_dir = pathlib.Path(a.parent_dir)
    bin_path = pathlib.Path(a.bin)
    data_dir = pathlib.Path(a.data_dir)

    # The interval must come from the same logs as the Net. A stale file would
    # put an old bracket next to a fresh Net, so stop before any work.
    reason, newer = paired_stale(run_dir, parent_dir)
    if reason:
        if a.refresh_paired:
            refresh_paired(run_dir, parent_dir)
        else:
            head = (f"paired.json is missing: {PAIRED}" if reason == "missing" else
                    f"paired.json is older than the run logs:\n  paired.json: {stamp(PAIRED)}")
            sys.exit(f"{head}\n  newer log:   {stamp(newer)}  {newer}\n"
                     "Run scripts/stage4-paired.py with the same --dir and --parent-dir, "
                     "or pass --refresh-paired to this build. The page was not rebuilt.")

    archive = json.loads(RECORD.read_text(encoding="utf-8")) if RECORD.exists() else None

    # --- pool -------------------------------------------------------------
    pool_dates, pool_rows, pool_missing = {}, 0, 0
    if POOL.exists():
        for line in POOL.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            pool_rows += 1
            d = line.split()[0]
            pool_dates[d] = pool_dates.get(d, 0) + 1
            m = re.match(r"^(\d{4}-\d{2}-\d{2})\s+(\S+)", line)
            if m and not (data_dir / "pristine" / f"{m.group(1)}_{m.group(2)}_1w.jsonl").exists():
                pool_missing += 1

    manifest_path = data_dir / "pristine/manifest.json"
    manifest_n = None
    if manifest_path.exists():
        try:
            manifest_n = json.loads(manifest_path.read_text()).get("window_count")
        except Exception:
            manifest_n = None

    # --- rows -------------------------------------------------------------
    parent_net_cache = {}
    worst_live, void_rows = worst_from_logs(run_dir) if run_dir.exists() else ({}, [])
    rows, block_info = [], []
    eqs_mod = load_eq_module()
    for block, arm, pblock, count, grid in BLOCKS:
        sp = run_dir / block / "summary.txt"
        measured = sp.exists()
        parsed = parse(sp) if measured else None
        if pblock not in parent_net_cache:
            pp = parent_dir / pblock / "summary.txt"
            parent_net_cache[pblock] = board_nets(pp) if pp.exists() else {}
        pnets = parent_net_cache[pblock]
        block_info.append({"block": block, "arm": arm, "parentBlock": pblock,
                           "configs": count, "run": measured,
                           "windows": (parsed or {}).get("head", {}).get("windows"),
                           "latency": (parsed or {}).get("head", {}).get("latency")})
        if not measured:
            for i in range(1, count + 1):
                rows.append({"block": block, "arm": arm, "id": f"#{i}/{count}",
                             "parent": f"{short(pblock)} {PARENT_ROW.get(block, {}).get(i, f'#{i}/{count}')}",
                             "params": grid[i - 1], "measured": False, "net0": None, "net3": None,
                             "parentNet": None, "retention": None, "gate": None,
                             "worst": None, "eligible": False, "eq": None, "b0": None})
            continue
        ranks = {cid: i + 1 for i, cid in enumerate(parsed["params"])}
        eqs = equity_for_block(eqs_mod, run_dir, block, parsed)
        for cid, p in parsed["params"].items():
            rid = f"#{cid}/{count}"
            g0 = next((g for g in parsed["gates"]
                       if g["rank"] == ranks[cid] and g["tier"] == "0%"), None)
            b = parsed["board"].get(cid, {})
            p_id = PARENT_ROW.get(block, {}).get(int(cid), rid)
            p_net = pnets.get(p_id)
            ret = (100.0 * b["net0"] / p_net) if (p_net and p_net > 0 and b.get("net0") is not None) else None
            # The tail checker prints the short block id ("S4-01b"), not the directory name.
            key = f"{short(block)} {rid}"
            worst = worst_live.get(key)
            eligible = (bool(g0) and g0["verdict"] == "APPROVED"
                        and (b.get("net0") or 0) > 0 and ret is not None and ret >= 50.0
                        and key not in void_rows)
            rows.append({"block": block, "arm": arm, "id": rid,
                         "parent": f"{short(pblock)} {p_id}",
                         "params": live_params(p, parsed["head"],
                                              grid[int(cid) - 1] if int(cid) <= len(grid) else {}),
                         "measured": True, "net0": b.get("net0"), "net3": b.get("net3"),
                         "parentNet": p_net, "retention": ret, "gate": g0,
                         "worst": worst, "eligible": eligible,
                         "eq": (eqs.get(cid) or {}).get("eq"),
                         "b0": (eqs.get(cid) or {}).get("b0")})

    # Paired 95% interval for Net vs parent, from scripts/stage4-paired.py.
    # The file is the measured record: one run reads 50,000 window logs.
    paired = json.loads(PAIRED.read_text(encoding="utf-8")) if PAIRED.exists() else {}
    told = 0
    for r in rows:
        p = paired.get(r["block"], {}).get(r["id"])
        r["paired"] = None if not p or p.get("lo") is None else {
            "lo": p["lo"], "hi": p["hi"], "n": p["n"]}
        told += r["paired"] is not None

    # The archive is the fallback only when the logs are absent. A run in
    # progress has real files, so it must never be overwritten by old values.
    no_logs = not run_dir.exists() or not any((run_dir / b[0]).exists() for b in BLOCKS)
    if archive and not any(r["measured"] for r in rows) and no_logs:
        rows = archive["rows"]
        block_info = archive["meta"]["blocksInfo"]

    # A measured row with a positive parent Net must carry its bracket. A cut or
    # filtered paired.json would print a ratio that looks like the record.
    gaps = [f"{r['block']} {r['id']}" for r in rows
            if r.get("measured") and (r.get("parentNet") or 0) > 0 and not r.get("paired")]
    if gaps:
        sys.exit(f"stage-4-dashboard: paired.json has no entry for {len(gaps)} measured "
                 "row(s) with a positive parent Net:\n  " + "\n  ".join(gaps[:12])
                 + ("\n  ..." if len(gaps) > 12 else "")
                 + "\nThe page was not rebuilt. Refresh paired.json with --refresh-paired, "
                   "or run scripts/stage4-paired.py with the same --dir and --parent-dir.")

    measured = [r for r in rows if r["measured"]]
    eligible = [r for r in measured if r["eligible"]]
    ran = [b for b in block_info if b["run"]]

    # Three states. PLAN.md 6.3: the flag rules apply once all nine summaries
    # exist. Until then a parent with no eligible variant is PENDING, not held.
    ran_blocks = {b["block"] for b in block_info if b["run"]}
    all_ran = len(ran_blocks) == len(BLOCKS)

    def candidates(pb, pid):
        out = set()
        for b, _arm, pblock, _count, _grid in BLOCKS:
            if short(pblock) != pb:
                continue
            mapping = PARENT_ROW.get(b)
            if mapping and pid not in mapping.values():
                continue
            out.add(b)
        return out

    cleared, held, pending = [], [], []
    for pb, pid in FLAGGED:
        key = f"{pb} {pid}"
        if any(r["parent"] == key for r in eligible):
            cleared.append(key)
        elif not all_ran or sorted(candidates(pb, pid) - ran_blocks):
            pending.append(key)
        else:
            held.append(key)

    best = max(measured, key=lambda r: r["net0"] or -9e9) if measured else None
    arm_stat = {a: {"measured": sum(1 for r in measured if r["arm"] == a),
                    "eligible": sum(1 for r in eligible if r["arm"] == a)}
                for a in ("cap", "tox", "lat")}

    # --- run record and checklist ----------------------------------------
    bin_hash = bin_time = None
    gap = None
    if bin_path.exists():
        bin_hash = hashlib.sha256(bin_path.read_bytes()).hexdigest()
        bt = datetime.datetime.fromtimestamp(bin_path.stat().st_mtime, datetime.timezone.utc)
        bin_time = bt.strftime("%Y-%m-%dT%H:%MZ")
        code = git("log", "-1", "--format=%cI", "--", "crates", "Cargo.toml", "Cargo.lock")
        if code:
            try:
                gap = bt < datetime.datetime.fromisoformat(code)
            except ValueError:
                gap = None
    last_rust = git("log", "-1", "--format=%h %cI", "--", "crates", "Cargo.toml", "Cargo.lock")
    head = git("rev-parse", "--short", "HEAD")
    plan_sha = sha256_of(PLAN)
    pool_sha = sha256_of(POOL)

    own = {"tournament/stage-4/dashboard/stage-4-dashboard.html",
           "tournament/stage-4/dashboard/data.json",
           "tournament/stage-4/dashboard/record.json",
           "tournament/stage-4/dashboard/paired.json"}
    changes = [ln for ln in git("status", "--porcelain").splitlines()
               if ln.strip().split(None, 1)[-1].replace("\\", "/") not in own]
    clean = not changes
    proc = ""
    try:
        proc = subprocess.run(["tasklist", "/FI", "IMAGENAME eq poly-as.exe", "/NH"],
                              capture_output=True, text=True, timeout=20).stdout
    except Exception:
        proc = ""
    no_proc = "poly-as.exe" not in (proc or "").lower()

    plan_text = PLAN.read_text(errors="replace") if PLAN.exists() else ""
    cmd_count = len(re.findall(r"(?m)^\s+-QueueDecay conservative -G5ReportOnly", plan_text))

    checklist = [
        dict(n=1, item="עץ העבודה נקי", ok=clean,
             detail="git status ריק" if clean else "git status מציג שינויים", src="measured"),
        dict(n=2, item="לא רץ תהליך poly-as.exe", ok=no_proc,
             detail="לא נמצא תהליך" if no_proc else "תהליך רץ", src="measured"),
        dict(n=3, item="הקובץ הבינארי תואם לקוד ה־Rust האחרון",
             ok=(gap is False) if gap is not None else None,
             detail=(f"{bin_hash[:16]}... מ־{bin_time}" if bin_hash else "הקובץ הבינארי חסר")
                    + ("" if gap is None else
                       ("; הקובץ הבינארי ישן מהשינוי" if gap else "; הקובץ הבינארי חדש מהשינוי")),
             src="measured"),
        dict(n=4, item="במאגר 903 שורות, החתימה תואמת וכל נתיב קיים",
             ok=(pool_rows == 903 and pool_missing == 0 and (pool_sha or "").upper() == POOL_SHA),
             detail=f"{pool_rows} שורות, {pool_missing} חסרים, חתימה {str(pool_sha)[:12]}", src="measured"),
        dict(n=5, item="חתימת התכנית נרשמה", ok=bool(plan_sha),
             detail=str(plan_sha)[:16] if plan_sha else "התכנית חסרה", src="measured"),
        dict(n=6, item="תשעת הבלוקים הסתיימו",
             ok=(True if len(ran) == len(BLOCKS) else None),
             detail=f"{len(ran)} מתוך {len(BLOCKS)} בלוקים", src="measured"),
        dict(n=7, item="תשע פקודות, ולכל אחת -G5ReportOnly", ok=(cmd_count == 9),
             detail=f"{cmd_count} פקודות נושאות את הדגל", src="measured"),
    ]

    started = [b for b in BLOCKS if (run_dir / b[0]).exists()]
    if not ran and started:
        status = f"RUNNING - {len(started)} of {len(BLOCKS)} blocks"
        note = ("בלוק אחד או יותר של שלב 4 רץ כעת. הדף מציג את התכנית ואת ההגדרות. "
                "מדידות מופיעות רק אחרי summary.txt של בלוק שלם.")
    elif not ran:
        status, note = "NOT RUN", "אף בלוק של שלב 4 לא רץ. הדף מציג את התכנית הקפואה."
    elif len(ran) < len(BLOCKS):
        status = f"PARTIAL - {len(ran)} of {len(BLOCKS)} blocks"
        note = ("ריצת שלב 4 חלקית. רק בלוקים שהסתיימו נמדדים. "
                f"{len(BLOCKS) - len(ran)} בלוקים ממתינים. הדף מתעדכן עם כל summary.txt חדש.")
    else:
        status, note = "READ COMPLETE", "לכל תשעת הבלוקים יש סיכום. שערים וספי זכאות נקראו."

    meta = {
        "status": status, "statusNote": note,
        "source": "archive" if (archive and not measured and no_logs) else "live",
        "windows": 903, "dates": len(pool_dates),
        "blocks": len(BLOCKS), "blocksRun": len(ran),
        "rows": len(rows), "planned": sum(b["configs"] for b in block_info),
        "scored": len(measured), "eligible": len(eligible),
        "cleared": len(cleared), "held": len(held), "pending": len(pending),
        "best": best["net0"] if best else None,
        "bestId": f"{best['block']} {best['id']}" if best else None,
        "armStat": arm_stat,
        "flagsCleared": cleared, "flagsHeld": held, "flagsPending": pending,
        "pool": dict(sorted(pool_dates.items())),
        "blocksInfo": block_info,
        "checklist": checklist,
        "binary": {"hash": bin_hash, "time": bin_time},
        "record": {"head": head, "lastRust": last_rust, "poolSha": pool_sha,
                   "poolShaPinned": POOL_SHA, "planSha": plan_sha,
                   "poolRows": pool_rows, "manifest": manifest_n,
                   "runDir": str(run_dir), "dataDir": str(data_dir)},
        "built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "sha": hashlib.sha256(json.dumps([str(p.stat().st_mtime) for p in (run_dir, parent_dir)
                                          if p.exists()]).encode()).hexdigest()[:12],
    }
    if archive and not measured and no_logs:
        for k in ("windows", "dates", "blocksRun", "scored", "eligible", "best", "bestId",
                  "cleared", "held", "pending", "armStat", "flagsCleared", "flagsHeld",
                  "flagsPending", "pool", "binary", "record"):
            if k in archive["meta"]:
                meta[k] = archive["meta"][k]
        rec = {c["n"]: c for c in archive["meta"].get("checklist", [])}
        for c in checklist:
            if c["n"] in rec:
                c.update(ok=rec[c["n"]]["ok"], detail=rec[c["n"]]["detail"], src="recorded")

    payload = {"meta": meta, "rows": rows}
    js = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    (BASE / "data.json").write_text(js, encoding="utf-8")
    # Keep the record growing: a smaller read must not replace a larger one.
    prev_measured = sum(1 for r in (archive or {}).get("rows", []) if r.get("measured"))
    if (measured and len(measured) >= prev_measured) or not started:
        (BASE / "record.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
    tpl = (BASE / "template.html").read_text(encoding="utf-8")
    table_sorter = (ROOT / "tournament/dashboard-table-sort.js").read_text(encoding="utf-8")
    charts_js = (ROOT / "tournament/dashboard-charts.js").read_text(encoding="utf-8")
    page = (tpl.replace("__SHARED_CSS__", CSS.read_text(encoding="utf-8"))
               .replace("__CHARTS_JS__", charts_js)
               .replace("__TABLE_SORT__", table_sorter)
               .replace("__DATA__", js.replace("<", "\\u003c")))
    (BASE / "stage-4-dashboard.html").write_text(page, encoding="utf-8")

    print(f"status={status} blocks={len(BLOCKS)} run={len(ran)} rows={len(rows)} measured={len(measured)}")
    print(f"eligible={len(eligible)} cleared={len(cleared)} held={len(held)} "
          f"pending={len(pending)} paired={told} best={meta['best']} {meta['bestId']}")
    print(f"pool={pool_rows} missing={pool_missing} sha={str(pool_sha)[:12]} manifest={manifest_n} cmds={cmd_count}")
    print(f"checklist={[(c['n'], c['ok']) for c in checklist]}")
    print("stage-4-dashboard.html bytes", (BASE / "stage-4-dashboard.html").stat().st_size)


if __name__ == "__main__":
    main()
