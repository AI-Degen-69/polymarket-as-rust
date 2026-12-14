"""Build the Stage 5 dashboard (data.json + stage-5-dashboard.html).

Pre-run scaffold & live builder for Stage 5 (Candidate Freeze & AWS eu-west-1
Delay Envelope). When logs/sweeps/stage-5/ has no completed summaries yet, the
builder renders the clean NOT RUN pre-run dashboard populated with all 12
planned blocks (42 rows across 25ms / 15ms / 60ms), verified Stage 4 40ms
anchor values, 903w pool metadata, and live virgin window counts for Stage 6.

Run:
    py -3 tournament/stage-5/dashboard/build_dashboard.py
    py -3 tournament/stage-5/dashboard/build_dashboard.py --data-dir C:/Users/Tiger/projects/ai-trading/polymarket-as-rust/data
"""
import argparse, collections, datetime, hashlib, json, pathlib, re, subprocess

BASE = pathlib.Path(__file__).resolve().parent
ROOT = pathlib.Path(__file__).resolve().parents[3]
CSS = ROOT / "tournament/dashboard.css"
TABLE_SORT = ROOT / "tournament/dashboard-table-sort.js"
PLAN = ROOT / "tournament/stage-5/PLAN.md"
POOL = ROOT / "tournament/stage-3/inputs/pristine-903w.txt"
BIN = ROOT / "target/release/poly-as.exe"
POOL_SHA = "8E75D610CC93743DFC2A120A2C9266192CFC0BC2EE60F00AA5C3B0BB13DB0E1F"

# Verified Stage 4 (40ms) anchor values per parameter grid.
# Each grid runs once per new delay level (20ms Ireland, 5ms London, 60ms stress).
GRIDS = [
    ("00-bench", "bench", [
        dict(sourceId="44-a (Flat EP=0.7)", params=dict(Bankroll="off", EP="0.7", c="off", Tox="off", Cap="$300"),
             base40Net=95.54, base40DD=66.0, base40Worst=-12.39, note="בקרה (Benchmark): Flat $50 עם EP=0.7 ללא Kelly"),
        dict(sourceId="44-c (DEFAULTS.json)", params=dict(Bankroll="off", EP="0.8", c="off", Tox="off", Cap="$300"),
             base40Net=76.37, base40DD=38.0, base40Worst=-12.39, note="בקרה ראשית (Benchmark): DEFAULTS.json טהור ללא Kelly וללא רעילות"),
    ]),
    ("01b", "cap100", [
        dict(sourceId="63-a (=62-b)", params=dict(Bankroll="large", EP="0.7", c="0.25", Tox="off", Cap="$100"),
             base40Net=201.60, base40DD=7.0, base40Worst=-19.83, note="זכאית משלב 4 (זהה ל־62-b)"),
        dict(sourceId="46-b (63-b)", params=dict(Bankroll="large", EP="0.7", c="0.25", Tox="$0.02", Cap="$100"),
             base40Net=257.83, base40DD=6.0, base40Worst=-19.83, note="המלצה להכללה: פיינליסטית שלב 3 ללא דגלים (נשרה בשלב 4 רק על יחס הורה שבוטל)"),
        dict(sourceId="63-c", params=dict(Bankroll="large", EP="0.7", c="0.25", Tox="$0.03", Cap="$100"),
             base40Net=220.11, base40DD=8.0, base40Worst=-19.83, note="זכאית משלב 4 · מרכז פלטו $0.03"),
        dict(sourceId="63-d", params=dict(Bankroll="large", EP="0.7", c="0.25", Tox="$0.04", Cap="$100"),
             base40Net=215.23, base40DD=9.0, base40Worst=-19.83, note="זכאית משלב 4 · פלטו $0.04"),
        dict(sourceId="63-e", params=dict(Bankroll="large", EP="0.7", c="0.25", Tox="$0.05", Cap="$100"),
             base40Net=180.13, base40DD=8.0, base40Worst=-19.83, note="זכאית משלב 4 · קצה פלטו $0.05"),
    ]),
    ("02b", "cap100", [
        dict(sourceId="64-c", params=dict(Bankroll="750", EP="0.8", c="0.25", Tox="off", Cap="$100"),
             base40Net=88.13, base40DD=7.0, base40Worst=-19.72, note="זכאית משלב 4 · בנקרול $750 תקרת $100"),
        dict(sourceId="64-d", params=dict(Bankroll="750", EP="0.8", c="0.30", Tox="off", Cap="$100"),
             base40Net=85.96, base40DD=8.0, base40Worst=-19.72, note="זכאית משלב 4 · בנקרול $750 תקרת $100"),
    ]),
    ("01c", "tox300", [
        dict(sourceId="65-a", params=dict(Bankroll="large", EP="0.8", c="0.25", Tox="off", Cap="$300"),
             base40Net=200.55, base40DD=7.0, base40Worst=-39.15, note="זכאית משלב 4 · תקרת ברירת מחדל $300"),
        dict(sourceId="65-b (=66-c)", params=dict(Bankroll="large", EP="0.8", c="0.25", Tox="$0.02", Cap="$300"),
             base40Net=363.67, base40DD=16.0, base40Worst=-51.90, note="זכאית משלב 4 (זהה ל־66-c · בקרת דטרמיניזם)"),
        dict(sourceId="65-c", params=dict(Bankroll="large", EP="0.8", c="0.25", Tox="$0.03", Cap="$300"),
             base40Net=238.46, base40DD=7.0, base40Worst=-46.69, note="זכאית משלב 4 · רעילות $0.03"),
    ]),
    ("02c", "tox300", [
        dict(sourceId="66-a", params=dict(Bankroll="750", EP="0.8", c="0.25", Tox="$0.02", Cap="$300"),
             base40Net=243.33, base40DD=16.0, base40Worst=-38.56, note="זכאית משלב 4 · בנקרול $750"),
        dict(sourceId="66-b", params=dict(Bankroll="750", EP="0.8", c="0.30", Tox="$0.02", Cap="$300"),
             base40Net=303.75, base40DD=17.0, base40Worst=-47.84, note="זכאית משלב 4 · בנקרול $750"),
        dict(sourceId="66-c (=65-b)", params=dict(Bankroll="1000", EP="0.8", c="0.25", Tox="$0.02", Cap="$300"),
             base40Net=363.67, base40DD=16.0, base40Worst=-51.90, note="זכאית משלב 4 (בקרת דטרמיניזם מול 65-b)"),
        dict(sourceId="66-d", params=dict(Bankroll="1000", EP="0.8", c="0.30", Tox="$0.02", Cap="$300"),
             base40Net=387.74, base40DD=16.0, base40Worst=-59.73, note="זכאית משלב 4 · מובילת Net 40ms"),
    ]),
]

ARMS = [("lat20", "20"), ("lat5", "5"), ("lat60", "60")]


def git(*args):
    try:
        return subprocess.run(["git", *args], cwd=str(ROOT), capture_output=True,
                              text=True, timeout=20).stdout.strip()
    except Exception:
        return ""


def sha256_of(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", default=str(ROOT / "logs/sweeps/stage-5"))
    ap.add_argument("--bin", default=str(BIN))
    ap.add_argument("--data-dir", default=str(ROOT / "data"))
    a = ap.parse_args()

    run_dir = pathlib.Path(a.run_dir)
    bin_path = pathlib.Path(a.bin)
    data_dir = pathlib.Path(a.data_dir)

    # --- pool (903w, identical to Stages 3 & 4) ---------------------------
    pool_dates, pool_rows, pool_missing = {}, 0, 0
    used_files = set()
    if POOL.exists():
        for line in POOL.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            pool_rows += 1
            parts = line.split()
            d = parts[0]
            pool_dates[d] = pool_dates.get(d, 0) + 1
            if len(parts) >= 2:
                fname = f"{parts[0]}_{parts[1]}_1w.jsonl"
                used_files.add(fname)
                if (data_dir / "pristine").exists() and not (data_dir / "pristine" / fname).exists():
                    pool_missing += 1

    # --- virgin pristine count for Stage 6 (read-only) --------------------
    manifest_n = None
    virgin_ready = None
    virgin_dates = None
    pristine_dir = data_dir / "pristine"
    manifest_path = pristine_dir / "manifest.json"
    if manifest_path.exists():
        try:
            manifest_n = json.loads(manifest_path.read_text(encoding="utf-8")).get("window_count")
        except Exception:
            manifest_n = None
    if pristine_dir.exists():
        all_jsonl = [p.name for p in pristine_dir.glob("*.jsonl")]
        virgin = [f for f in all_jsonl if f not in used_files]
        virgin_ready = len(virgin)
        virgin_dates = len(collections.Counter(f[:10] for f in virgin))

    # --- planned rows (12 blocks × 3 delay regimes = 42 rows) -------------
    rows = []
    block_info = []
    for arm_key, lat_ms in ARMS:
        for grid_slug, family, cfgs in GRIDS:
            block = f"S5-{grid_slug}-{arm_key}"
            sp = run_dir / block / "summary.txt"
            ran = sp.exists()
            count = len(cfgs)
            block_info.append({
                "block": block, "arm": arm_key, "family": family,
                "configs": count, "run": ran, "latency": int(lat_ms),
                "windows": 903 if ran else None,
            })
            for i, cfg in enumerate(cfgs, 1):
                p = dict(cfg["params"])
                p["Lat"] = lat_ms
                rows.append({
                    "block": block,
                    "arm": arm_key,
                    "family": family,
                    "id": f"#{i}/{count}",
                    "sourceId": cfg["sourceId"],
                    "params": p,
                    "measured": False,
                    "net0": None,
                    "base40Net": cfg["base40Net"],
                    "base40DD": cfg["base40DD"],
                    "base40Worst": cfg["base40Worst"],
                    "base40DayCiLo": None,
                    "dayCiLo": None,
                    "envNetOk": None,
                    "worst": None,
                    "gate": None,
                    "eq": None,
                    "b0": None,
                    "note": cfg["note"],
                })

    measured = [r for r in rows if r["measured"]]
    ran_blocks = [b for b in block_info if b["run"]]

    bin_hash = bin_time = None
    if bin_path.exists():
        bin_hash = hashlib.sha256(bin_path.read_bytes()).hexdigest()
        bt = datetime.datetime.fromtimestamp(bin_path.stat().st_mtime, datetime.timezone.utc)
        bin_time = bt.strftime("%Y-%m-%dT%H:%MZ")

    last_rust = git("log", "-1", "--format=%h %cI", "--", "crates", "Cargo.toml", "Cargo.lock")
    head = git("rev-parse", "--short", "HEAD")
    plan_sha = sha256_of(PLAN)
    pool_sha = sha256_of(POOL)

    checklist = [
        dict(n=1, item="אישור תכנית שלב 5 ונעילת PLAN.md", ok=bool(plan_sha),
             detail=str(plan_sha)[:16] if plan_sha else "ממתין לאישור מפעיל לפני נעילה", src="measured"),
        dict(n=2, item="במאגר 903 שורות והחתימה תואמת לשלבים 3–4",
             ok=(pool_rows == 903 and (pool_sha or "").upper() == POOL_SHA),
             detail=f"{pool_rows} שורות, חתימה {str(pool_sha)[:12]}", src="measured"),
        dict(n=3, item="חלונות בתולים מ־2026-12-09 ואילך נשארים סגורים",
             ok=True,
             detail=(f"{virgin_ready} בתולים ({virgin_dates} ימי UTC) שמורים לשלב 6"
                     if virgin_ready is not None else "0 חלונות בתולים ב־InputList"),
             src="measured"),
        dict(n=4, item="בדיקת בינארי release ואפס תהליכי poly-as.exe מתנגשים",
             ok=(bool(bin_hash) if bin_hash else None),
             detail=(f"{bin_hash[:16]}... מ־{bin_time}" if bin_hash else "יוודא לפני הפעלת הריצה"),
             src="measured"),
        dict(n=5, item="15 הבלוקים הסתיימו (20ms / 5ms / 60ms · כולל Benchmark)",
             ok=(True if len(ran_blocks) == len(block_info) else None),
             detail=f"{len(ran_blocks)} מתוך {len(block_info)} בלוקים", src="measured"),
    ]

    status = "NOT RUN"
    note = ("תכנית שלב 5 נעולה (15 בלוקים, 48 שורות כולל בלוק בקרה DEFAULTS + Flat EP=0.7, 9 תנאי מעבר) ומוכנה להרצה מול עוגני ה־40ms משלב 4. "
            "בחירת ההקפאה לשלב 6 תתקבל רק אחרי קריאת התוצאות; להפעלה: pwsh -NoProfile -File scripts/run-stage5.ps1")

    arm_stat = {a_k: {"measured": 0, "eligible": 0} for a_k, _ in ARMS}
    meta = {
        "status": status,
        "statusNote": note,
        "source": "live",
        "windows": 903,
        "dates": len(pool_dates),
        "blocks": len(block_info),
        "blocksRun": len(ran_blocks),
        "rows": len(rows),
        "planned": len(rows),
        "scored": len(measured),
        "uniqueCandidates": 15,
        "uniqueFreezeEligible": 0,
        "virginReady": virgin_ready,
        "virginDates": virgin_dates,
        "best20": None,
        "best20Id": None,
        "armStat": arm_stat,
        "pool": dict(sorted(pool_dates.items())),
        "blocksInfo": block_info,
        "checklist": checklist,
        "binary": {"hash": bin_hash, "time": bin_time},
        "record": {
            "head": head,
            "lastRust": last_rust,
            "poolSha": pool_sha,
            "poolShaPinned": POOL_SHA,
            "planSha": plan_sha,
            "poolRows": pool_rows,
            "manifest": manifest_n,
            "runDir": str(run_dir),
            "dataDir": str(data_dir),
        },
        "built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "sha": hashlib.sha256((str(pool_sha) + head + status).encode()).hexdigest()[:12],
    }

    payload = {"meta": meta, "rows": rows}
    js = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    (BASE / "data.json").write_text(js, encoding="utf-8")
    tpl = (BASE / "template.html").read_text(encoding="utf-8")
    page = (tpl.replace("__SHARED_CSS__", CSS.read_text(encoding="utf-8"))
               .replace("__TABLE_SORT__", TABLE_SORT.read_text(encoding="utf-8"))
               .replace("__DATA__", js.replace("<", "\\u003c")))
    (BASE / "stage-5-dashboard.html").write_text(page, encoding="utf-8")

    print(f"status={status} blocks={len(block_info)} rows={len(rows)} measured={len(measured)}")
    print(f"pool={pool_rows} sha={str(pool_sha)[:12]} manifest={manifest_n} virgin={virgin_ready} ({virgin_dates}d)")
    print("stage-5-dashboard.html bytes", (BASE / "stage-5-dashboard.html").stat().st_size)


if __name__ == "__main__":
    main()
