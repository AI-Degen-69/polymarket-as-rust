from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tournament" / "stage-6" / "dashboard"))
import build_dashboard


def _write_manifest(data_dir: Path, windows: dict[str, dict]) -> None:
    pristine = data_dir / "pristine"
    pristine.mkdir(parents=True)
    payload = {
        "schema_version": 1,
        "updated_utc": "2026-12-17T20:01:31Z",
        "window_count": len(windows),
        "windows_by_slug": windows,
    }
    (pristine / "manifest.json").write_text(json.dumps(payload), encoding="utf-8")


def test_virgin_inventory_skips_unsealed_holdout_origin(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    _write_manifest(
        data_dir,
        {
            "btc-updown-5m-1": {
                "utc_date": "2026-12-10",
                "filename": "2026-12-10_btc-updown-5m-1_1w.jsonl",
                "source_origin": "stage6",
            },
            "btc-updown-5m-1795678800": {
                "utc_date": "2026-11-26",
                "filename": "2026-11-26_btc-updown-5m-1795678800_1w.jsonl",
                "source_origin": "holdout-unsealed-20261217",
            },
        },
    )
    info = build_dashboard.inspect_virgin_pool(tmp_path / "pool.txt", data_dir, set())
    assert info["poolRows"] == 1
    assert info["poolDates"] == {"2026-12-10": 1}
    assert info["holdoutHits"] == 0

    pool = tmp_path / "pool.txt"
    pool.write_text(
        "2026-12-10 btc-updown-5m-1 stage6\n"
        "2026-11-26 btc-updown-5m-1795678800 holdout-unsealed-20261217\n",
        encoding="utf-8",
    )
    frozen = build_dashboard.inspect_virgin_pool(pool, data_dir, set())
    assert frozen["holdoutHits"] == 1
    assert frozen["virginPoolOk"] is False
