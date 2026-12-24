"""Read-only BTC 5m coverage check for the SII Polymarket markets snapshot."""

import argparse
import json
from pathlib import Path

import duckdb

CUTOFF = "2026-12-23 00:00:00+00"
PRED = "slug like 'btc-updown-5m-%'"
START = "to_timestamp(cast(regexp_extract(slug, '([0-9]{10})$', 1) as bigint))"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--markets", required=True, type=Path)
    ap.add_argument("--manifest", type=Path)
    args = ap.parse_args()

    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    market = str(args.markets)
    base = f"with t as (select *, {START} as start_ts from read_parquet(?) where {PRED})"

    n, slugs, ids, events, neg, arch, start_min, start_max = con.execute(
        base
        + """
        select count(*), count(distinct slug), count(distinct id), count(distinct event_id),
               count(*) filter (where neg_risk = 1), count(*) filter (where archived = 1),
               min(start_ts), max(start_ts)
        from t
        """,
        [market],
    ).fetchone()
    assert n > 0 and slugs == ids == events == n, "duplicate BTC 5m market rows"
    assert neg == 0 and arch == 0, "unexpected neg_risk or archived rows"

    off_grid = con.execute(
        base
        + "select count(*) from t where cast(epoch(start_ts) as bigint) % 300 != 0",
        [market],
    ).fetchone()[0]
    assert off_grid == 0, "BTC 5m window start not aligned to 5 minutes"

    before, after, last_before = con.execute(
        base
        + f"""
        select count(*) filter (where start_ts + interval 5 minute <= timestamp '{CUTOFF}'),
               count(*) filter (where start_ts >= timestamp '{CUTOFF}'),
               max(start_ts) filter (where start_ts + interval 5 minute <= timestamp '{CUTOFF}')
        from t
        """,
        [market],
    ).fetchone()

    missing = con.execute(
        base
        + """,
        days as (
          select cast(start_ts as date) d, count(*) n from t group by 1
        ),
        cal as (
          select cast(unnest(generate_series(
            date_trunc('day', min(start_ts)),
            date_trunc('day', max(start_ts)),
            interval 1 day)) as date) d
          from t
        )
        select cast(cal.d as varchar), coalesce(days.n, 0)
        from cal left join days on days.d = cal.d
        where coalesce(days.n, 0) != 288
        order by 1
        """,
        [market],
    ).fetchall()

    end_bad = con.execute(
        base + "select count(*) from t where epoch(end_date) - epoch(start_ts) != 300",
        [market],
    ).fetchone()[0]

    print(f"rows={n} start={start_min:%Y-%m-%d %H:%M}Z..{start_max:%Y-%m-%d %H:%M}Z")
    print(f"fully_before_cutoff={before} after_cutoff={after} last_fully_covered_start={last_before:%Y-%m-%d %H:%M}Z")
    print(f"end_date_not_5m_rows={end_bad}")
    print("days_without_288_windows:")
    for d, count in missing:
        print(f"  {d}: {count}")

    if args.manifest:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        pristine = sorted(manifest["windows_by_slug"])
        found = {
            row[0]
            for row in con.execute(
                f"select slug from read_parquet(?) where {PRED} and slug in (select unnest(?))",
                [market, pristine],
            ).fetchall()
        }
        missing_pristine = sorted(set(pristine) - found)
        assert not missing_pristine, f"missing pristine slugs: {missing_pristine}"
        print(f"pristine_slugs_matched={len(found)}/{len(pristine)}")

    print("PASS")


if __name__ == "__main__":
    main()
