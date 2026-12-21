"""Build the Stage 7 dashboard (data.json + stage-7-dashboard.html).

Stage 7 is INVALID: Attempt 3 of 46-b was stopped after 425 complete windows
and invalidated by 2 Binance breaker trips (2026-12-21). Readiness gates
S7_EXEC_DRY_RUN, S7_WIRE_LATENCY and S7_RELAYER_SIGNED passed; no live window
entered the pooled confirmation series. This builder never invents run metrics:
unmeasured rows carry null values.

Run:
    py -3 tournament/stage-7/dashboard/build_dashboard.py
"""
from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import sys

BASE = pathlib.Path(__file__).resolve().parent
ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tournament"))
import dashboard_page
import sweep_row

PLAN = ROOT / "tournament/stage-7/PLAN.md"
STAGE6_RECORD = ROOT / "tournament/stage-6/dashboard/record.json"

# Single source for Stage 7 thresholds (PLAN.md owns the rule).
GATES = {
    "blocking": [
        "S7_EXEC_DRY_RUN",
        "S7_WIRE_LATENCY",
        "S7_LIVE_SESSION",
        "S7_POOLED_CONFIRM",
        "S7_RELAYER_SIGNED",
        "S7_FILL_AUDIT",
    ],
    "execSignP50MaxUs": 100,
    "execSignP99MaxUs": 500,
    "wireP95MaxMs": 100,
    "clockOffsetMaxMs": 1000,
    "leadDurationSecs": 345600,
    "leadMinCompleteWindows": 1151,
    "diagDurationSecs": 86400,
    "stage6PrefixWindows": 321,
    "blockBootTargetWindows": 25,
    "blockBootMinBlocks": 12,
    "blockBootDraws": 10000,
    "blockBootSeedBase": 20261129,
    "pooledCiLoMinUsdW": 0.0,
}

ATTEMPT3 = {
    "windows": 425,
    "net0": -11.66,
    "netPerW": -0.0274,
    "maxDdUsd": 68.37,
    "maxDdPct": 6.52,
    "winPct": 44.2,
    "winCount": "61/138",
    "fills": 352,
    "breakers": "2 עצירות breaker (W28, W277)",
}

STAGE6_FALLBACK = {
    "outcome": "GO_BOTH_20MS",
    "poolSha": "5488b1c75b1b94e9c228f2f1a47aad95224f4747e91d16f5629b667a5ffa0f44",
    "net0": 79.36,
    "blockBootPosPct": 92.97,
    "blockCiLo": -0.0768,
    "blockCiHi": 0.5956,
    "windows": 321,
    "fills": 243,
    "winPct": 67.0,
    "maxDd": 2.0,
}

LEAD_PARAMS = {
    "Bankroll": "large",
    "EP": "0.7",
    "c": "0.25",
    "Tox": "$0.02",
    "AdmitCxl": "false",
    "Cap": "$100",
    "QueueDecay": "conservative",
    "Duration": f"{GATES['leadDurationSecs']}s",
    "Lat": "20",
}

RUNS = [
    dict(
        cand="46-b",
        runType="lead",
        runLabel="ליד מגודר",
        role="lead",
        roleHe="ליד",
        block="S7-LEAD",
        params=dict(LEAD_PARAMS),
        note="ניסיון 3 · 425w · Net -$11.66 (-$0.0274/w) · MaxDD $68.37 (6.52%) · Win 44.2% (61/138) · 2 עצירות breaker (W28, W277) · נפסל · לא במאגר (321w שלב 6 בלבד)",
    ),
    dict(
        cand="46-b-toxoff",
        runType="diagnostic",
        runLabel="אבחון",
        role="diagnostic",
        roleHe="אבחון",
        block="S7-DIAG",
        params=dict(LEAD_PARAMS, Tox="off", Duration=f"{GATES['diagDurationSecs']}s"),
        note="אבחוני בלבד: ללא שער רעילות · לא במאגר · לא מקודם",
    ),
    dict(
        cand="46-b-ep08",
        runType="diagnostic",
        runLabel="אבחון",
        role="diagnostic",
        roleHe="אבחון",
        block="S7-DIAG",
        params=dict(LEAD_PARAMS, EP="0.8", Duration=f"{GATES['diagDurationSecs']}s"),
        note="אבחוני בלבד: EP 0.8 · לא במאגר · לא מקודם",
    ),
    dict(
        cand="46-b-optimistic",
        runType="diagnostic",
        runLabel="אבחון",
        role="diagnostic",
        roleHe="אבחון",
        block="S7-DIAG",
        params=dict(LEAD_PARAMS, QueueDecay="optimistic", Duration=f"{GATES['diagDurationSecs']}s"),
        note="אבחוני בלבד: QueueDecay optimistic · לא במאגר · לא מקודם",
    ),
]


def _usd(v: float) -> str:
    return f"{'-$' if v < 0 else '+$'}{abs(v):.2f}"


def load_stage6_anchor() -> dict:
    """Read the frozen Stage 6 46-b 20ms anchor from its committed record."""
    out = dict(STAGE6_FALLBACK)
    try:
        data = json.loads(STAGE6_RECORD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out
    rows = data.get("rows") or []
    row = next((r for r in rows if r.get("cand") == "46-b" and r.get("arm") == "lat20"), None)
    if row:
        gate = row.get("gate") or {}
        out.update(
            net0=row.get("net0", out["net0"]),
            blockBootPosPct=row.get("blockBootPosPct", out["blockBootPosPct"]),
            blockCiLo=row.get("blockCiLo", out["blockCiLo"]),
            blockCiHi=row.get("blockCiHi", out["blockCiHi"]),
            windows=row.get("logN", out["windows"]),
            fills=row.get("fills", out["fills"]),
            winPct=row.get("winPct", out["winPct"]),
            maxDd=gate.get("maxdd", out["maxDd"]),
        )
    meta = data.get("meta") or {}
    out["outcome"] = meta.get("decisionOutcome", out["outcome"])
    out["poolSha"] = (meta.get("record") or {}).get("poolSha", out["poolSha"])
    return out


def build_rows() -> list[dict]:
    rows = []
    for spec in RUNS:
        row = {
            "id": spec["cand"],
            "cand": spec["cand"],
            "sourceId": spec["cand"],
            "block": spec["block"],
            "canonBlock": spec["block"],
            "arm": "lat20",
            "cfgCanon": spec["cand"],
            "parent": None,
            "runType": spec["runType"],
            "runLabel": spec["runLabel"],
            "role": spec["role"],
            "roleHe": spec["roleHe"],
            "params": dict(spec["params"]),
            "measured": False,
            "net0": None,
            "maxdd": None,
            "fills": None,
            "logN": None,
            "blockCiLo": None,
            "blockCiHi": None,
            "blockBootPosPct": None,
            "winPct": None,
            "eq": [],
            "b0": 0,
            "gate": None,
            "gates": None,
            "gateVals": None,
            "note": spec["note"],
        }
        if spec["role"] == "lead":
            row.update(
                measured=True,
                net0=ATTEMPT3["net0"],
                maxdd=ATTEMPT3["maxDdPct"],
                fills=ATTEMPT3["fills"],
                logN=ATTEMPT3["windows"],
                winPct=ATTEMPT3["winPct"],
                gates={
                    "S7_EXEC_DRY_RUN": True,
                    "S7_WIRE_LATENCY": True,
                    "S7_LIVE_SESSION": False,
                    "S7_POOLED_CONFIRM": None,
                    "S7_RELAYER_SIGNED": True,
                    "S7_FILL_AUDIT": None,
                },
                gateVals={
                    "S7_EXEC_DRY_RUN": "67µs",
                    "S7_WIRE_LATENCY": "24h",
                    "S7_LIVE_SESSION": "425w",
                    "S7_POOLED_CONFIRM": None,
                    "S7_RELAYER_SIGNED": "PR #330",
                    "S7_FILL_AUDIT": None,
                },
            )
        rows.append(row)
    return rows


def build_payload() -> dict:
    rows = build_rows()
    anchor = load_stage6_anchor()
    plan_sha = sweep_row.sha256_of(PLAN)
    head = sweep_row.git(ROOT, "rev-parse", "--short", "HEAD")
    last_rust = sweep_row.git(ROOT, "log", "-1", "--format=%h %cI", "--", "crates", "Cargo.toml", "Cargo.lock")
    status = "INVALID"

    checklist = [
        dict(n=1, item="תוכנית שלב 7 נעולה (PLAN.md)", ok=bool(plan_sha),
             detail=str(plan_sha)[:16] if plan_sha else "חסר", src="measured"),
        dict(n=2, item=f"שלב 6 הושלם ({anchor['outcome']} · 46-b ב-20ms)",
             ok=(anchor["outcome"] == "GO_BOTH_20MS" and anchor["windows"] == GATES["stage6PrefixWindows"]),
             detail=f"46-b · 20ms · {anchor['windows']}w · Net {_usd(anchor['net0'])}",
             src="recorded"),
        dict(n=3, item="דוח relayer-implementation.md והטמעת חתימת Deposit Wallet EIP-712 Batch",
             ok=True, detail="מוּזג ב-PR #330", src="measured"),
        dict(n=4, item="בדיקת exec --mode dry-run (יציאה 0 · חתימה P50/P99 · 0 הפרות)",
             ok=True, detail="c7i.large · P50 67us · P99 80.1us · exit 0 · 3 ריצות", src="measured"),
        dict(n=5, item="בדיקת השהיה 24 h (REST/WS p95 · סטיית שעון)",
             ok=True, detail="REST p95 26.9ms · WS p95 81.9ms · offset 0.003ms · בקרה 70.0ms", src="measured"),
        dict(n=6, item="Host ובינארי נעולים (AWS eu-west-1 · Ubuntu 24.04 x86_64 · gp3 >= 800 GiB · chrony < 1ms)",
             ok=None, detail="בינארי x86 נעוץ מחדש (ea3bb4d8 · תיקון rollover) · דיסק 800 GiB טרם חובר", src="measured"),
        dict(n=7, item="ריצת 46-b חיה (345600s · >= 1151 חלונות שלמים · סשן תקין)",
             ok=False, detail="ניסיון 3 נפסל: 425/1152 חלונות · Net -$11.66 · 2 עצירות breaker (W28, W277) · שוק 1¢ עמוק", src="measured"),
        dict(n=8, item="מאגר מאוחד (321w שלב 6 + חי) ושער BLOCK_CI95_LO_USD_W > $0/w",
             ok=None, detail="321w שלב 6 קפואים · 0 חלונות חיים נכנסו (ניסיון 3 נפסל)", src="recorded"),
        dict(n=9, item="דוח fill-ratio-audit.md (fill_ratio חי מול סימולציה · סיווג הדפסות · markouts)",
             ok=None, detail="ממתין למועמד 1¢ נקי", src="plan"),
    ]

    record = {
        "head": head,
        "lastRust": last_rust,
        "planSha": plan_sha,
        "stage6Outcome": anchor["outcome"],
        "stage6PoolSha": anchor["poolSha"],
        "stage6Anchor": (
            f"46-b · 20ms · Net {_usd(anchor['net0'])} · "
            f"BLOCK_BOOT_POS_PCT {anchor['blockBootPosPct']:.2f}% · "
            f"{anchor['windows']}w · MaxDD {anchor['maxDd']:.0f}% · {anchor['outcome']}"
        ),
        "host": "AWS eu-west-1 · Ubuntu 24.04 x86_64 · c7i.large · gp3 >= 800 GiB",
        "clock": "chrony offset < 1ms · בדיקת סטייה < 1000ms",
        "pooledPlan": (
            f"321w (שלב 6) + 0w חיים (ניסיון 3 נפסל · לא במאגר) · K = max(12, round(N/25)) · "
            f"{GATES['blockBootDraws']:,} דגימות · seed {GATES['blockBootSeedBase']} + 1"
        ),
        "attempt": "ניסיון 3 נפסל (2026-12-21) · 425w · Net -$11.66 · 2 עצירות breaker (W28, W277) · 0w נכנסו למאגר",
        "diagnostics": "46-b-toxoff · 46-b-ep08 · 46-b-optimistic · 86400s כל אחת · לא במאגר",
        "reports": "live-paper.md · fill-ratio-audit.md · relayer-implementation.md · checklists/live-readiness.md",
    }

    gate_status = {
        "S7_EXEC_DRY_RUN": True,
        "S7_WIRE_LATENCY": True,
        "S7_LIVE_SESSION": False,
        "S7_POOLED_CONFIRM": None,
        "S7_RELAYER_SIGNED": True,
        "S7_FILL_AUDIT": None,
    }

    meta = {
        "status": status,
        "statusNote": (
            "ניסיון 3 של 46-b הופסק ונפסל (2026-12-21) לאחר 425 חלונות שלמים (Net -$11.66) "
            "ו-2 עצירות breaker ב-Binance (W28, W277) ומעבר השוק ל-1¢ עמוק. "
            "3 שערי מוכנות והנדסה עברו. אפס חלונות חיים נכנסו למאגר; canary-live נשאר נעול."
        ),
        "decisionOutcome": "INVALID",
        "source": "invalidated",
        "windows": None,
        "liveWindows": 0,
        "dates": None,
        "blocks": 0,
        "rows": len(rows),
        "planned": len(rows),
        "scored": 0,
        "anchor": anchor,
        "gates": GATES,
        "gateStatus": gate_status,
        "record": record,
        "binary": {"hash": None, "time": None, "pinnedHash": None},
        "checklist": checklist,
        "poolRows": [
            {"source": "Stage 6 · 46-b · 20ms", "windows": GATES["stage6PrefixWindows"], "status": "קפוא"},
            {"source": "Stage 7 · 46-b · ניסיון 3", "windows": 0, "status": "נפסל · לא במאגר"},
            {"source": "מאגר מאוחד", "windows": None, "status": "ריק מחלונות חיים"},
        ],
        "built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "sha": hashlib.sha256((str(plan_sha) + head + status).encode()).hexdigest()[:12],
    }
    return {"meta": meta, "rows": rows}


def main() -> None:
    payload = build_payload()
    js = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    (BASE / "data.json").write_text(js, encoding="utf-8")

    page = dashboard_page.render_page(BASE, js)
    (BASE / "stage-7-dashboard.html").write_text(page, encoding="utf-8")

    print(
        f"status={payload['meta']['status']} rows={len(payload['rows'])} "
        f"scored=0 gates={len(GATES['blocking'])}"
    )
    print("stage-7-dashboard.html bytes", (BASE / "stage-7-dashboard.html").stat().st_size)


if __name__ == "__main__":
    main()
