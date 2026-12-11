"""Check the Stage 3 log tree: pool match, per-capture file counts, empty logs."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
S3 = ROOT / "logs" / "sweeps" / "stage-3"
POOL = ROOT / "tournament" / "stage-3" / "inputs" / "pristine-903w.txt"
ROWS = {"S2-01a": 4, "S2-01b": 5, "S2-02a": 4, "S2-02b": 6,
        "S2-04a": 2, "S2-04d": 4, "S2-05d": 1}

pool = set()
for line in POOL.read_text(encoding="utf-8").splitlines():
    parts = line.split()
    if len(parts) >= 2:
        pool.add(f"{parts[0]}_{parts[1]}")

blocks = sorted(p for p in S3.iterdir() if p.is_dir())
keys = {p.name.split("-")[0] + "-" + p.name.split("-")[1] for p in blocks}
absent = sorted(set(ROWS) - keys)

bad = len(absent)
for name in absent:
    print(f"MISSING block {name}: expected {ROWS[name]} configs")
for block in blocks:
    key = block.name.split("-")[0] + "-" + block.name.split("-")[1]
    rows = ROWS[key]
    caps = sorted(p for p in block.iterdir() if p.is_dir())
    names = {c.name[: -len("_1w")] for c in caps}
    missing = pool - names
    extra = names - pool
    wrong = [c.name for c in caps if sum(1 for f in c.iterdir() if f.suffix == ".jsonl") != rows]
    empty = sum(1 for c in caps for f in c.iterdir() if f.stat().st_size == 0)
    summary = block / "summary.txt"
    head = summary.read_text(encoding="utf-8", errors="replace").splitlines()[:3]
    print(f"{block.name}: caps={len(caps)} pool_missing={len(missing)} extra={len(extra)} "
          f"wrong_count={len(wrong)} empty={empty}")
    print(f"  {head[1] if len(head) > 1 else 'no summary line'}")
    bad += len(missing) + len(extra) + len(wrong) + empty
print("PROBLEMS" if bad else "LAYOUT OK")
sys.exit(1 if bad else 0)
