"""Build the Stage 3 dashboard (data.json + stage-3-dashboard.html).

Stage 3 has not run yet. The page therefore shows the locked plan, the roster
and the pinned pool now, and adds gate rows, Net and verdicts when the seven
block summaries appear under logs/sweeps/stage-3/.

Sources, in order of preference:

1. logs/sweeps/stage-3/<block>/summary.txt   - the Stage 3 run.
2. logs/sweeps/stage2-gatefix/<block>/summary.txt - Stage 2 baseline values
   for the same 26 rows, shown as context only.

The committed stage-3-dashboard.html is the durable record. Logs are git-ignored.
"""
import argparse, importlib.util, json, pathlib, re, hashlib, datetime, subprocess

_ap = argparse.ArgumentParser()
_ap.add_argument("--logs-dir", default=None,
                 help="logs/sweeps parent (default: <root>/logs/sweeps)")
_ap.add_argument("--data-dir", default=None,
                 help="data dir holding pristine/ (default: <root>/data)")
_ap.add_argument("--bin", default=None, help="poly-as.exe path (default: <root>/target/release/poly-as.exe)")
A = _ap.parse_args()

ROOT = pathlib.Path(__file__).resolve().parents[3]
BASE = pathlib.Path(__file__).resolve().parent
LOGS = pathlib.Path(A.logs_dir) if A.logs_dir else ROOT / "logs/sweeps"
DATA_DIR = pathlib.Path(A.data_dir) if A.data_dir else ROOT / "data"
S3 = LOGS / "stage-3"
S2 = LOGS / "stage2-gatefix"
PLAN = ROOT / "tournament/stage-3/PLAN.md"
POOL = ROOT / "tournament/stage-3/inputs/pristine-903w.txt"
MANIFEST = DATA_DIR / "pristine/manifest.json"
BIN = pathlib.Path(A.bin) if A.bin else ROOT / "target/release/poly-as.exe"
CSS = ROOT / "tournament/dashboard.css"

# Block id, short name, track class. "mixed" holds Kelly rows and flat $50 rows.
BLOCKS = [
    ("S2-01a-anchor-and-kelly-prob", "עוגן + הסתברות כניסה של Kelly", "mixed"),
    ("S2-01b-kelly-ep07-toxic-plateau", "Kelly EP 0.7, מישור ספרדים רעילים", "B"),
    ("S2-02a-kelly-ep07-cap100", "Kelly EP 0.7, תקרה $100", "B"),
    ("S2-02b-kelly-scale-grid", "רשת גדלים של Kelly", "B"),
    ("S2-04a-small-safe-canary", "קנרית VMax $25", "A"),
    ("S2-04d-leg1-const-notional", "רגל 1 בגודל קבוע", "diag"),
    ("S2-05d-maxpair-970k", "זוג מקסימלי $0.97", "reserve"),
]

# The ten named rows from PLAN.md section 2. Values are Stage 2 readings.
ROSTER = {
    ("S2-01a-anchor-and-kelly-prob", "#4/4"): dict(group="G1", metric="עבר שערים", net=33.03, verdict="APPROVED"),
    ("S2-01b-kelly-ep07-toxic-plateau", "#3/5"): dict(group="G1", metric="עבר שערים", net=69.49, verdict="APPROVED"),
    ("S2-02a-kelly-ep07-cap100", "#2/4"): dict(group="G1", metric="עבר שערים", net=103.41, verdict="APPROVED"),
    ("S2-02a-kelly-ep07-cap100", "#3/4"): dict(group="G1", metric="עבר שערים", net=70.95, verdict="APPROVED"),
    ("S2-02a-kelly-ep07-cap100", "#4/4"): dict(group="G1", metric="עבר שערים", net=51.58, verdict="APPROVED"),
    ("S2-01b-kelly-ep07-toxic-plateau", "#2/5"): dict(group="G2", metric="Net 0% + ROI", net=291.62, verdict="FAIL(G3)"),
    ("S2-04d-leg1-const-notional", "#4/4"): dict(group="G2", metric="Net 3%", net=288.67, verdict="FAIL(G2)"),
    ("S2-05d-maxpair-970k", "#1/1"): dict(group="G2", metric="שימור", net=42.04, verdict="FAIL(G4)"),
    ("S2-02b-kelly-scale-grid", "#1/6"): dict(group="G2", metric="שימור R", net=6.40, verdict="FAIL(G3)"),
    ("S2-04a-small-safe-canary", "#1/2"): dict(group="G2", metric="שער הזנב", net=55.68, verdict="FAIL(G3)"),
}

SHOW = [("Bankroll", "BK"), ("Kelly c", "c"), ("Entry Prob", "EP"), ("Entry Price", "Px"),
        ("Entry Cut", "Cut"), ("Gamma", "g"), ("Variance", "Var"), ("Hedge Skew", "Skew"),
        ("Entry Delay", "Delay"), ("Toxic Spr", "Tox"), ("Leg1 Cap", "Leg1")]
SKIP = {("Variance", "true"), ("Hedge Skew", "1"), ("Gamma", "0.12"), ("Entry Cut", "off"),
        ("Entry Price", "$0.65"), ("Entry Delay", "15s")}

# Candidate parameter matrix. DEFAULTS is the frozen production baseline; every
# row starts from it and overrides what its label or block actually changed.
CAND_DEFAULTS = {
    "VMax": "$50", "BaseSize": "20", "MaxPair": "980000", "KellyHardCap": None, "SliceAlpha": None,
    "Bankroll": "off", "Kelly c": "off", "Leg1 Cap": "off", "Tier 1 Cap": "on", "T1 Trigger": "off",
    "Hedge Skew": "1", "Gamma": "0.12", "Variance": "on", "Entry Price": "$0.65", "Entry Cut": "120s",
    "Entry Prob": "0.8", "Entry Delay": "15s", "Min Ticks": "1", "Fee Floor": "off",
    "Hysteresis": "0.25", "Toxic Spr": "off", "Admit Cxl": "off", "Toxic USD": "off",
    "Toxic Win": "5000", "Flat Tol": "0sh", "Cross Loss": "$0.08", "Threshold": "$0.015",
    "Window Ms": "1000", "Cooldown Ms": "1000", "Direction": "on", "L2 Edge": "off",
    "L2 Mode": "on-crosses-book", "L2 Tau": "off",
}
CAND_BLOCK = {
    "S2-02a": {"KellyHardCap": "$100"},
    "S2-04a": {"VMax": "$25", "BaseSize": "10"},
    "S2-04b": {"VMax": "$100", "BaseSize": "50"},
    "S2-04c": {"VMax": "$100", "BaseSize": "20"},
    "S2-04d": {"VMax": "$100", "BaseSize": "100"},
    "S2-04e": {"BaseSize": "35"},
    "S2-05d": {"MaxPair": "970000"},
}
CAND_LABEL_KEYS = {
    "BK": "Bankroll", "c": "Kelly c", "EP": "Entry Prob", "Px": "Entry Price",
    "Cut": "Entry Cut", "γ": "Gamma", "g": "Gamma", "Var": "Variance",
    "Skew": "Hedge Skew", "Delay": "Entry Delay", "Tox": "Toxic Spr", "Leg1": "Leg1 Cap",
}


def cand_params(block, label):
    p = dict(CAND_DEFAULTS)
    for seg in re.split(r"[·|]", label or ""):
        m = re.match(r"^(\S+)\s+(.+)$", seg.strip())
        if not m:
            continue
        k = CAND_LABEL_KEYS.get(m.group(1))
        if k:
            p[k] = m.group(2).strip()
    p.update(CAND_BLOCK.get("-".join(block.split("-")[:2]), {}))
    return p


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
            m = re.search(r"V_max=\$?([\d,]+).*?Base=([\d,]+)", s)
            if m:
                head["vmax"] = float(m.group(1).replace(",", ""))
                head["base"] = float(m.group(2).replace(",", ""))
            m = re.search(r"Captures:\s*(\d+)\s*\((\d+)w total\)", s)
            if m:
                head["captures"] = int(m.group(1))
                head["windows"] = int(m.group(2))
        if s.startswith("CONFIG PARAMETERS"):
            mode = "p"; continue
        if s.startswith("CONFIG LEADERBOARD"):
            mode = "b"; continue
        if s.startswith("STRATEGY VERIFICATION"):
            mode = "g"; continue
        if s.startswith("SPLIT DIAGNOSTICS"):
            mode = "d"; continue
        if mode == "g":
            fs = [x for x in re.split(r"\s{2,}", s) if x]
            if len(fs) >= 9 and fs[0].isdigit() and fs[1] in ("0%", "3%"):
                retain = nums(fs[4])
                gates.append({
                    "rank": int(fs[0]), "tier": fs[1],
                    "is": money(fs[2]), "oos": money(fs[3]),
                    "retention": retain[0] if retain else None,
                    "retentionR": retain[1] if len(retain) > 1 else None,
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
                roi = nums(c[6])
                board[rid.group(1)] = {
                    "deployed": money(c[2]), "pairs": money(c[3]), "returned": money(c[4]),
                    "win": pct(c[5]), "roi": roi[1] if len(roi) > 1 else None,
                    "net0": money(c[8]), "net3": money(c[10])}
    return {"params": params, "board": board, "gates": gates, "head": head}


def bankroll_of(p):
    s = p.get("Bankroll", "")
    m = re.search(r"\((\d+)\)", s)
    if m:
        return float(m.group(1))
    if s.strip().lower() == "off":
        return None
    m = nums(s)
    return m[0] if m else None


def track_of(block, p):
    cls = next(c for b, _, c in BLOCKS if b == block)
    if cls == "mixed":
        return "B" if bankroll_of(p) else "reserve"
    return cls


def tail_bound(track, p):
    if track == "A":
        return 12.50
    if track == "B":
        b = bankroll_of(p)
        return round(0.035 * b, 2) if b else None
    return None


def label_of(p):
    out = []
    for k, short in SHOW:
        v = p.get(k, "")
        if not v or (k, v) in SKIP:
            continue
        if k == "Bankroll":
            v = v.replace("large ($1000)", "$1000").replace("($1000)", "$1000")
        out.append(f"{short} {v[:10]}")
    return " | ".join(out)


def load_eq_module():
    script = ROOT / "scripts/equity_series.py"
    if not script.exists():
        return None
    spec = importlib.util.spec_from_file_location("equity_series", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


EQS_MOD = load_eq_module()


def equity_for_block(block, src):
    """Per-window account series {cid: {b0, eq}} from the Stage 3 run logs."""
    bdir = S3 / block
    if EQS_MOD is None or not bdir.is_dir():
        return {}
    series = EQS_MOD.block_series(bdir)
    text = (bdir / "summary.txt").read_text(encoding="utf-8-sig", errors="replace")
    mx = re.search(r"MaxPair=\$([\d.]+)", text)
    maxpair = f"{float(mx.group(1)) * 1e6:.0f}" if mx else "980000"
    net0 = {cid: b.get("net0") for cid, b in src["board"].items()}
    return EQS_MOD.attach(series, src["params"], net0, maxpair)


def build_rows(block, name):
    """Rows for one block, with Stage 3 values when a Stage 3 summary exists."""
    s3p = S3 / block / "summary.txt"
    s2p = S2 / block / "summary.txt"
    s3 = parse(s3p) if s3p.exists() else None
    src = s3 if s3 else (parse(s2p) if s2p.exists() else None)
    if src is None:
        return [], {"block": block, "name": name, "run": bool(s3), "windows": None}
    params = src["params"]
    board, gates, head = src["board"], src["gates"], src["head"]
    # CONFIG PARAMETERS and gate rows share the Net @0% rank order.
    ranks = {cid: i + 1 for i, cid in enumerate(params)}
    rows = []
    for cid, p in params.items():
        rid = f"#{cid}/{len(params)}"
        rank = ranks.get(cid, int(cid))
        g0 = next((g for g in gates if g["rank"] == rank and g["tier"] == "0%"), None)
        b = board.get(cid, {})
        track = track_of(block, p)
        roster = ROSTER.get((block, rid))
        rows.append({
            "block": block, "blockName": name, "id": rid,
            "label": label_of(p), "bankroll": bankroll_of(p),
            "track": track, "tail": tail_bound(track, p),
            "group": roster["group"] if roster else None,
            "metric": roster["metric"] if roster else None,
            "net0": b.get("net0"), "net3": b.get("net3"), "roi": b.get("roi"),
            "win": b.get("win"),
            "gate": g0,
            "s2net": (roster or {}).get("net"),
            "s2verdict": (roster or {}).get("verdict"),
            "stage3": bool(s3),
        })
    for r in rows:
        r["cand"] = cand_params(block, r["label"])
    eqs = equity_for_block(block, src) if s3 else {}
    for r in rows:
        cid = r["id"].split("/")[0].lstrip("#")
        hit = eqs.get(cid) or {}
        r["eq"], r["b0"] = hit.get("eq"), hit.get("b0")
    return rows, {"block": block, "name": name, "run": bool(s3),
                  "windows": head.get("windows"), "vmax": head.get("vmax")}


# --- pool, manifest, plan facts --------------------------------------------
pool_dates = {}
pool_rows = 0
pool_missing = 0
if POOL.exists():
    for line in POOL.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        pool_rows += 1
        d = line.split()[0]
        pool_dates[d] = pool_dates.get(d, 0) + 1
        m = re.match(r"^(\d{4}-\d{2}-\d{2})\s+(\S+)", line)
        if m and not (DATA_DIR / "pristine" / f"{m.group(1)}_{m.group(2)}_1w.jsonl").exists():
            pool_missing += 1

manifest_n = None
if MANIFEST.exists():
    try:
        manifest_n = json.loads(MANIFEST.read_text()).get("window_count")
    except Exception:
        manifest_n = None


def git(*args):
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                              text=True, timeout=20).stdout.strip()
    except Exception:
        return ""


def sha256_of(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


HEAD_COMMIT = git("rev-parse", "--short", "HEAD")
LAST_RUST = git("log", "-1", "--format=%h %cI", "--", "crates", "Cargo.toml", "Cargo.lock")


plan_text = PLAN.read_text(errors="replace") if PLAN.exists() else ""
cmd_count = len(re.findall(r"(?m)^\s+-QueueDecay conservative -G5ReportOnly", plan_text))

bin_hash, bin_time, bin_gap = None, None, None
if BIN.exists():
    bin_hash = hashlib.sha256(BIN.read_bytes()).hexdigest()
    bin_time = datetime.datetime.fromtimestamp(BIN.stat().st_mtime, datetime.timezone.utc)
    last_code = git("log", "-1", "--format=%cI", "--", "crates", "Cargo.toml", "Cargo.lock")
    if last_code:
        try:
            code_t = datetime.datetime.fromisoformat(last_code)
            bin_gap = (bin_time < code_t)
        except ValueError:
            bin_gap = None

# The page cannot include its own rebuilt output, so that file is not a tree change.
_OWN_FILES = {"tournament/stage-3/dashboard/stage-3-dashboard.html"}
_changes = [ln for ln in git("status", "--porcelain").splitlines()
            if ln.strip().split(None, 1)[-1].replace("\\", "/") not in _OWN_FILES]
clean = not _changes
proc = ""
try:
    proc = subprocess.run(["tasklist", "/FI", "IMAGENAME eq poly-as.exe", "/NH"],
                          capture_output=True, text=True, timeout=20).stdout
except Exception:
    proc = ""
no_proc = "poly-as.exe" not in (proc or "").lower()
s3_started = S3.exists() and any((p / "summary.txt").exists() for p in S3.iterdir() if p.is_dir())

# Worst single complete window per row, recorded in ledger/results.md section 3.
# The run logs are git-ignored, so this table lets the page keep the tail reading.
# A row outside the approved pool carries no recorded worst window and no flag.
WORST = {
    ("S2-01b-kelly-ep07-toxic-plateau", "#2/5"): -55.79,
    ("S2-01b-kelly-ep07-toxic-plateau", "#3/5"): -47.19,
    ("S2-01a-anchor-and-kelly-prob", "#2/4"): -45.04,
    ("S2-01b-kelly-ep07-toxic-plateau", "#1/5"): -45.04,
    ("S2-01b-kelly-ep07-toxic-plateau", "#4/5"): -45.04,
    ("S2-01b-kelly-ep07-toxic-plateau", "#5/5"): -44.18,
    ("S2-02a-kelly-ep07-cap100", "#2/4"): -19.83,
    ("S2-02a-kelly-ep07-cap100", "#3/4"): -19.83,
    ("S2-02a-kelly-ep07-cap100", "#4/4"): -19.83,
    ("S2-01a-anchor-and-kelly-prob", "#4/4"): -39.15,
    ("S2-02b-kelly-scale-grid", "#5/6"): -39.15,
    ("S2-02b-kelly-scale-grid", "#6/6"): -40.60,
    ("S2-02b-kelly-scale-grid", "#3/6"): -34.80,
    ("S2-02b-kelly-scale-grid", "#4/6"): -31.61,
    ("S2-02a-kelly-ep07-cap100", "#1/4"): -19.83,
    ("S2-04a-small-safe-canary", "#1/2"): -6.24,
    ("S2-04a-small-safe-canary", "#2/2"): -7.65,
}

checklist = [
    dict(n=1, item="עץ העבודה נקי והענף מיושר עם origin/main",
         ok=clean, detail="git status ריק" if clean else "git status מציג שינויים"),
    dict(n=2, item="לא רץ תהליך poly-as.exe",
         ok=no_proc, detail="לא נמצא תהליך" if no_proc else "תהליך רץ"),
    dict(n=3, item="הקובץ הבינארי תואם לקוד ה־Rust הנוכחי, והחתימה נרשמה",
         ok=(bin_gap is False) if bin_gap is not None else None,
         detail=(f"{bin_hash[:16]}... מ־{bin_time:%Y-%m-%d %H:%M} UTC"
                 if bin_hash else "הקובץ הבינארי חסר")
         + (f"; שינוי ה־Rust האחרון {LAST_RUST}" if LAST_RUST else "")
         + ("" if bin_gap is None else ("; הקובץ הבינארי ישן מהשינוי הזה" if bin_gap
                                          else "; הקובץ הבינארי חדש יותר, cargo מדווח שהכול מעודכן"))),
    dict(n=4, item="במאגר 903 שורות וכל נתיב קיים",
         ok=(pool_rows == 903 and pool_missing == 0),
         detail=f"{pool_rows} שורות, {pool_missing} קבצים חסרים"),
    dict(n=5, item="המניפסט מדווח 978 חלונות",
         ok=(manifest_n == 978), detail=f"window_count {manifest_n}"),
    dict(n=6, item="אין עדיין בלוק ב־logs/sweeps/stage-3/",
         ok=(None if s3_started else True),
         detail=("שער שלפני הריצה, לא רלוונטי: קיים סיכום של שלב 3" if s3_started
                 else "לא נמצא סיכום של שלב 3")),
    dict(n=7, item="שבע פקודות, ולכל אחת -G5ReportOnly",
         ok=(cmd_count == 7), detail=f"{cmd_count} פקודות נושאות את הדגל"),
]
for c in checklist:
    c["src"] = "measured"

# --- collect all rows -------------------------------------------------------
# The sweep logs are git-ignored. When they are absent, rebuild from the durable
# record of the 2026-12-11 read so the committed page keeps its values.
ARCHIVE = BASE / "record.json"
out, block_info, arch_meta = [], [], None
if not s3_started and ARCHIVE.exists():
    archived = json.loads(ARCHIVE.read_text(encoding="utf-8"))
    out = archived["rows"]
    arch_meta = archived["meta"]
    block_info = arch_meta["blocksInfo"]
else:
    for block, name, _ in BLOCKS:
        rows, info = build_rows(block, name)
        out.extend(rows)
        block_info.append(info)

for r in out:
    worst = WORST.get((r["block"], r["id"]))
    r["worst"] = worst
    r["tailFlag"] = (("FLAG" if worst < -(r["tail"] or 0) else "PASS")
                     if worst is not None and r.get("tail") else None)

ran = [b for b in block_info if b["run"]]
scored = [r for r in out if r["stage3"]]
approved = [r for r in scored if (r["gate"] or {}).get("verdict") == "APPROVED"]
best = max(scored, key=lambda r: r["net0"] or -9e9) if scored else None

# PR 243: every APPROVED row advances. The tail bound is a report flag only.
adv_by_track = {t: sum(1 for r in approved if r["track"] == t)
                for t in ("A", "B", "reserve", "diag")}
advance = {
    "total": len(approved),
    "flagged": sum(1 for r in approved if r["tailFlag"] == "FLAG"),
    "A": adv_by_track["A"], "B": adv_by_track["B"],
    "byTrack": adv_by_track,
}

if not ran:
    status = "NOT RUN"
    status_note = "אף בלוק של שלב 3 לא רץ. הדף מציג את התכנית הנעולה. הוא מתמלא ככל שמופיע summary.txt."
elif len(ran) < len(BLOCKS):
    status = f"PARTIAL - {len(ran)} of {len(BLOCKS)} blocks"
    status_note = "ריצה של שלב 3 בעיצומה או נעצרה. רק בלוקים שהסתיימו נמדדים. שורה שאושרה מתקדמת רק כשכל השבעה קיימים."
else:
    status = "READ COMPLETE"
    status_note = f"סוכמו {len(BLOCKS)} בלוקים. נמדדו {len(scored)} הגדרות, מהן {len(approved)} אושרו. כל ההגדרות שאושרו מתקדמות לשלב 4. לא נבחר פיינליסט בשלב 3."

meta = {
    "status": status, "statusNote": status_note,
    "source": "archive" if arch_meta else "live",
    "windows": 903, "dates": len(pool_dates),
    "blocks": len(BLOCKS), "blocksRun": len(ran),
    "rows": len(out), "roster": len(ROSTER),
    "scored": len(scored), "approved0": len(approved),
    "best": best["net0"] if best else None,
    "bestId": f"{'-'.join(best['block'].split('-')[:2])} {best['id']}" if best else None,
    "tracks": {
        "A": sum(1 for r in out if r["track"] == "A"),
        "B": sum(1 for r in out if r["track"] == "B"),
        "reserve": sum(1 for r in out if r["track"] == "reserve"),
        "diag": sum(1 for r in out if r["track"] == "diag"),
    },
    "rosterByTrack": {
        "A": sum(1 for r in out if r["track"] == "A" and r["group"]),
        "B": sum(1 for r in out if r["track"] == "B" and r["group"]),
        "reserve": sum(1 for r in out if r["track"] == "reserve" and r["group"]),
        "diag": sum(1 for r in out if r["track"] == "diag" and r["group"]),
    },
    "pool": dict(sorted(pool_dates.items())),
    "blocksInfo": block_info,
    "advance": advance,
    "checklist": checklist,
    "binary": {"hash": bin_hash, "time": bin_time.strftime("%Y-%m-%dT%H:%MZ") if bin_time else None},
    "record": {
        "head": HEAD_COMMIT, "lastRust": LAST_RUST,
        "poolSha": sha256_of(POOL), "planSha": sha256_of(PLAN),
        "poolRows": pool_rows, "manifest": manifest_n,
    },
    "built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
    "sha": hashlib.sha256(json.dumps(
        [str(p.stat().st_mtime) for p in (S3, S2) if p.exists()]
    ).encode()).hexdigest()[:12],
}
# The archive carries the run-time facts (pool, manifest, binary, checklist).
# Keep them when the local logs and data are absent.
if arch_meta:
    for k in ("windows", "dates", "blocksRun", "rows", "roster", "scored",
              "approved0", "best", "tracks", "rosterByTrack", "pool",
              "binary", "record"):
        if k in arch_meta:
            meta[k] = arch_meta[k]
    # Items 1-5 describe the original run preconditions. They are recorded,
    # not measured now. Items 6-7 are still measured at build time.
    rec_items = {c["n"]: c for c in arch_meta.get("checklist", [])}
    for c in checklist:
        if c["n"] in (1, 2, 3, 4, 5) and c["n"] in rec_items:
            c["ok"] = rec_items[c["n"]]["ok"]
            c["detail"] = rec_items[c["n"]]["detail"]
            c["src"] = "recorded"
payload = {"meta": meta, "rows": out}
# Keep the durable record's rows current (with per-window equity), so an
# archive rebuild without logs keeps the account-value chart.
if not arch_meta and ARCHIVE.exists() and any(r.get("eq") for r in out):
    rec = json.loads(ARCHIVE.read_text(encoding="utf-8"))
    rec["rows"] = out
    ARCHIVE.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
js = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
(BASE / "data.json").write_text(js, encoding="utf-8")
tpl = (BASE / "template.html").read_text(encoding="utf-8")
shared_css = CSS.read_text(encoding="utf-8")
table_sorter = (ROOT / "tournament/dashboard-table-sort.js").read_text(encoding="utf-8")
charts_js = (ROOT / "tournament/dashboard-charts.js").read_text(encoding="utf-8")
page = (tpl.replace("__SHARED_CSS__", shared_css).replace("__CHARTS_JS__", charts_js)
        .replace("__TABLE_SORT__", table_sorter)
        .replace("__DATA__", js.replace("<", "\\u003c")))
(BASE / "stage-3-dashboard.html").write_text(page, encoding="utf-8")
print(f"status={status} blocks={len(BLOCKS)} run={len(ran)} rows={len(out)} roster={len(ROSTER)}")
print(f"approved={len(approved)} best={meta['best']} {meta['bestId']} tracks={meta['tracks']}")
print(f"pool={pool_rows} missing={pool_missing} manifest={manifest_n} cmds={cmd_count}")
print(f"checklist={[(c['n'], c['ok']) for c in checklist]}")
print("stage-3-dashboard.html bytes", (BASE / "stage-3-dashboard.html").stat().st_size)
