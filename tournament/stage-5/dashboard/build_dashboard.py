"""Build the Stage 5 dashboard (data.json + stage-5-dashboard.html).

The measured values come from scripts/stage5-report.py. Run that first, or pass
--refresh to run it here:

    py -3 scripts/stage5-report.py --json tournament/stage-5/dashboard/data.json
    py -3 tournament/stage-5/dashboard/build_dashboard.py
    py -3 tournament/stage-5/dashboard/build_dashboard.py --refresh

The page is static. It reads the shared style file and inlines it.
"""
import argparse, datetime, hashlib, html, json, pathlib, re, subprocess, sys

BASE = pathlib.Path(__file__).resolve().parent
ROOT = pathlib.Path(__file__).resolve().parents[3]
CSS = ROOT / "tournament/dashboard.css"
PLAN = ROOT / "tournament/stage-5/PLAN.md"
PRERUN = ROOT / "tournament/stage-5/ledger/pre-run-record.md"
POOL = ROOT / "tournament/stage-3/inputs/pristine-903w.txt"
BIN = ROOT / "target/release/poly-as.exe"
REPORT = ROOT / "scripts/stage5-report.py"
DATA = BASE / "data.json"
TEMPLATE = BASE / "template.html"
OUT = BASE / "stage-5-dashboard.html"

# Plan order, PLAN.md section 3. The report writes the same ids.
ORDER = [f"C{i}" for i in range(1, 10)]
PARENTS = {
    "C1": ("S2-02a #1/4, S2-01a #2/4, S2-01b #1/5", "201.60"),
    "C2": ("S2-02a #2/4", "257.83"),
    "C3": ("S2-02a #3/4, S2-01b #3/5", "220.11"),
    "C4": ("S2-02a #4/4, S2-01b #4/5", "215.23"),
    "C5": ("S2-01b #5/5", "180.13"),
    "C6": ("S2-01a #4/4, S2-02b #5/6", "363.67"),
    "C7": ("S2-02b #3/6", "243.33"),
    "C8": ("S2-02b #4/6", "303.75"),
    "C9": ("S2-02b #6/6", "387.74"),
}
CAP = {c: ("$100" if int(c[1:]) <= 5 else "$300") for c in ORDER}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest().upper() if path.exists() else "missing"


def recorded_bin_sha():
    if not PRERUN.exists():
        return ""
    m = re.search(r"Binary SHA-256:\*\*\s*`?([0-9A-Fa-f]{64})", PRERUN.read_text(encoding="utf-8"))
    return m.group(1).upper() if m else ""


def money(v):
    return "—" if v is None else f"{v:+,.2f}"


def pct(v):
    return "—" if v is None else f"{v:.0f}%"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="run scripts/stage5-report.py first")
    a = ap.parse_args()
    if a.refresh or not DATA.exists():
        DATA.parent.mkdir(parents=True, exist_ok=True)
        fresh = DATA.with_name(".data.tmp.json")
        fresh.unlink(missing_ok=True)
        proc = subprocess.run([sys.executable, str(REPORT), "--json", str(fresh)])
        # Exit 1 means a void window row. Exit 2 means an incomplete read. Both
        # still write JSON, so the page can show PARTIAL. Any other failure, or
        # no payload from this run, stops the build. An old data.json is never
        # accepted after a failed refresh.
        if proc.returncode not in (0, 1, 2) or not fresh.exists():
            fresh.unlink(missing_ok=True)
            sys.exit("stage-5-dashboard: the report failed; the page was not rebuilt")
        fresh.replace(DATA)
    payload = json.loads(DATA.read_text(encoding="utf-8"))
    cells = payload.get("cells", [])
    if not cells:
        sys.exit("stage-5-dashboard: data.json holds no cells")

    by_id = {c.get("id", "C?"): c for c in cells}
    order = [cid for cid in ORDER if cid in by_id]
    complete = (len(by_id) == len(ORDER) and payload.get("integrity_failures", 0) == 0
                and payload.get("complete", False))

    def rank(c):
        n100 = c.get("net100")
        n250 = c.get("net250")
        return (n100 if n100 is not None else -9e9,
                n250 if n250 is not None else -9e9)

    winners = [c for c in by_id.values() if c.get("eligible")]
    winner = max(winners, key=rank) if winners and complete else None
    win_id = winner.get("id") if winner else None

    chips = "".join([
        '<span class="chip">חלונות <b>903</b></span>',
        '<span class="chip">תאריכי UTC <b>11</b></span>',
        '<span class="chip">בלוקים <b>6</b></span>',
        f'<span class="chip {"status-done" if complete else ""}">סטטוס <b>{"READ COMPLETE" if complete else "PARTIAL"}</b></span>',
    ])

    kpis = "".join([
        f'<div class="kpi"><div class="k">הגדרות שנמדדו</div><div class="v">{len(by_id)}</div><div class="s">מתוך <bdi dir="ltr">9</bdi></div></div>',
        f'<div class="kpi"><div class="k">עוברות F0–F6</div><div class="v">{len(winners)}</div><div class="s">מתוך <bdi dir="ltr">{len(by_id)}</bdi></div></div>',
        f'<div class="kpi"><div class="k">מועמדים שהוקפאו</div><div class="v">{"1" if winner else "0"}</div><div class="s">מסלול <bdi dir="ltr">B</bdi></div></div>',
    ])

    if winner:
        banner_class = ""
        banner = (f'<b>FREEZE.</b> מועמד מסלול <bdi dir="ltr">B</bdi> הוא <bdi dir="ltr">{win_id}</bdi>: '
                  f'<bdi dir="ltr">Net 100 = {money(winner["net100"])}</bdi>, '
                  f'שימור <bdi dir="ltr">{pct(winner["ret100"])}</bdi>. שלב 6 נפתח בכפוף לרשומת ההקפאה.')
    else:
        banner_class = "warn"
        banner = ('<b>NO-FREEZE.</b> אף הגדרה אינה עוברת את <bdi dir="ltr">F0–F6</bdi> ב־<bdi dir="ltr">100 ms</bdi>. '
                  'שלב 6 נשאר חסום. התוצאה השלילית נרשמת ואינה מוסתרת.')

    cand_rows = []
    for cid in ORDER:
        if cid not in by_id:
            continue
        bank, c, ep, tox = by_id[cid]["key"]
        parents, s4 = PARENTS[cid]
        cand_rows.append(
            f'<tr><td class="id">{cid}</td><td>{html.escape(str(bank))}</td><td>{c}</td><td>{ep}</td>'
            f'<td>{html.escape(tox)}</td><td>{CAP[cid]}</td><td class="blockname">{parents}</td>'
            f'<td class="num">+${s4}</td></tr>')

    res_rows = []
    for cid in order:
        c = by_id[cid]
        _, kc, ep, tox = c["key"]
        g = c.get("gate100") or {}
        checks = c.get("checks") or {}
        marks = "".join(f'<span class="pill {"pass" if checks.get(k) else "n"}">{k}</span> ' for k in ("F0", "F1", "F2", "F3", "F4", "F5", "F6"))
        verdict = g.get("verdict", "—")
        vpill = f'<span class="pill {"pass" if verdict == "APPROVED" else "fail"}">{verdict}</span>'
        freeze = '<span class="pill pass">FREEZE</span>' if c.get("eligible") and cid == win_id else \
                 ('<span class="pill warn">ELIGIBLE</span>' if c.get("eligible") else "—")
        res_rows.append(
            f'<tr><td class="id">{cid}</td><td>{html.escape(str(c["key"][0]))}</td><td>{kc}</td><td>{ep}</td>'
            f'<td>{html.escape(tox)}</td><td class="num">{money(c.get("net40"))}</td>'
            f'<td class="num">{money(c.get("net100"))}</td><td class="num">{money(c.get("net250"))}</td>'
            f'<td class="num">{pct(c.get("ret100"))}</td><td class="num">{pct(c.get("ret250"))}</td>'
            f'<td class="num">{g.get("dd", "—")}</td><td class="num">{g.get("nbr", "—")}</td>'
            f'<td>{vpill}</td><td class="num">{money(c.get("boot_lo"))}</td>'
            f'<td style="white-space:nowrap">{marks}</td><td>{freeze}</td></tr>')

    bars = []
    for cid in order:
        c = by_id[cid]
        ret = c.get("ret100")
        if ret is None:
            continue
        w = min(150.0, abs(ret)) / 150.0 * 100.0
        cls = " neg" if ret < 0 else ""
        bars.append(f'<div class="bar{cls}"><span class="lbl">{cid}</span>'
                    f'<span class="track"><span class="fill" style="width:{w:.1f}%"></span></span>'
                    f'<span class="num">{ret:.0f}%</span></div>')

    top = max(by_id.values(), key=rank)
    comp = (f'<table><tbody><tr><th>הגדרה</th><td class="id">{top.get("id", "—")}</td></tr>'
            f'<tr><th>Net 100</th><td>{money(top.get("net100"))}</td></tr>'
            f'<tr><th>הסדר (settlement)</th><td>{money(top.get("settlement100"))}</td></tr>'
            f'<tr><th>עמלות</th><td>{money(top.get("fees100"))}</td></tr>'
            f'<tr><th>CI95 תחתון</th><td>{money(top.get("boot_lo"))}</td></tr></tbody></table>')

    record = [
        ("מאגר", f'<code>tournament/stage-3/inputs/pristine-903w.txt</code>, 903 חלונות'),
        ("חתימת המאגר", f'<code>{sha(POOL)[:32]}…</code>'),
        ("חתימת התכנית", f'<code>{sha(PLAN)[:32]}…</code>'),
        ("חתימת הבינארי", f'<code>{(recorded_bin_sha() or sha(BIN))[:32]}…</code>'),
        ("בלוקים", "6 · S5-B1-lat40/100/250 · S5-B2-lat40/100/250"),
        ("כשלי שלמות", str(payload.get("integrity_failures", "—"))),
    ]
    record_rows = "".join(f'<tr><th style="width:180px">{k}</th><td>{v}</td></tr>' for k, v in record)

    page = (TEMPLATE.read_text(encoding="utf-8")
            .replace("__SHARED_CSS__", CSS.read_text(encoding="utf-8"))
            .replace("__CHIPS__", chips)
            .replace("__KPIS__", kpis)
            .replace("__BANNER_CLASS__", banner_class)
            .replace("__BANNER__", banner)
            .replace("__CAND_ROWS__", "\n".join(cand_rows))
            .replace("__RES_ROWS__", "\n".join(res_rows))
            .replace("__FREEZE__", f'<div class="{"freeze" if winner else "nofreeze"}">{banner}</div>')
            .replace("__BARS100__", "".join(bars))
            .replace("__COMP__", comp)
            .replace("__RECORD__", record_rows)
            .replace("__DATA_SOURCE__", "data.json")
            .replace("__BUILT__", datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")))
    OUT.write_text(page, encoding="utf-8")
    print(f"stage-5-dashboard.html bytes {OUT.stat().st_size} cells={len(by_id)} "
          f"eligible={len(winners)} freeze={win_id or 'none'}")


if __name__ == "__main__":
    main()
