#!/usr/bin/env python3
"""Audit replay settlement fallback rates and official Polymarket CLOB outcomes."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

HOLDOUT_MARKERS = ("2026-11-26", "holdout")
RESOLUTION_SOURCES = ("explicit", "clob_consensus", "spot_vs_strike", "book_tiebreak")
CLOB_MARKET_URL = "https://clob.polymarket.com/markets/{condition_id}"


@dataclass(frozen=True)
class PoolEntry:
    date: str
    slug: str
    origin: str
    tape_path: Path
    condition_id: str


@dataclass(frozen=True)
class ReplayOutcome:
    market_slug: str
    winning_outcome: str
    resolution_source: str
    residual_q_up_micro: int
    residual_q_dn_micro: int
    settlement_pnl_delta_micro: int
    net_pnl_micro: int
    fills_count: int


@dataclass(frozen=True)
class AuditRecord:
    date: str
    slug: str
    origin: str
    condition_id: str
    sim_winner: str
    resolution_source: str
    official_winner: str | None
    matched: bool | None
    residual_q_up_micro: int
    residual_q_dn_micro: int
    settlement_pnl_delta_micro: int
    flip_pnl_delta_micro: int
    net_pnl_micro: int
    fills_count: int


def _assert_not_holdout(text: str, context: str) -> None:
    lowered = text.lower()
    for marker in HOLDOUT_MARKERS:
        if marker in lowered:
            raise ValueError(f"Holdout marker {marker!r} forbidden in {context}: {text}")


def extract_market_discovered(tape_path: Path) -> tuple[str, str]:
    """Read the first market_discovered event from a pristine tape."""
    with tape_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            if obj.get("event") == "market_discovered":
                payload = obj.get("payload") or {}
                slug = str(payload.get("slug") or "").strip()
                condition_id = str(payload.get("condition_id") or "").strip()
                if not slug or not condition_id:
                    raise ValueError(f"Missing slug or condition_id in {tape_path}")
                return slug, condition_id
    raise ValueError(f"No market_discovered event found in {tape_path}")


def _load_consumed_slugs(consumed_pool_path: Path) -> set[str]:
    if not consumed_pool_path.is_file():
        raise FileNotFoundError(f"Consumed pool list not found: {consumed_pool_path}")
    slugs: set[str] = set()
    for raw_line in consumed_pool_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) >= 2:
            slugs.add(parts[1])
        elif len(parts) == 1 and parts[0].endswith(".jsonl"):
            slugs.add(Path(parts[0]).stem)
    return slugs


def detect_engine_env_overrides(dotenv_path: Path = Path(".env")) -> list[str]:
    """Return sorted ENGINE_* variable names present in os.environ or .env (never reads values)."""
    keys = {k for k in os.environ if k.startswith("ENGINE_")}
    if dotenv_path.is_file():
        for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key = line.split("=", 1)[0].strip()
            if key.startswith("ENGINE_"):
                keys.add(key)
    return sorted(keys)


def load_input_pool(
    input_list_path: Path,
    pristine_dir: Path,
    consumed_pool_path: Path | None = None,
    allow_virgin: bool = False,
) -> tuple[list[PoolEntry], int]:
    """Load and validate an input list against pristine tapes with fail-closed Holdout/virgin checks."""
    if not input_list_path.is_file():
        raise FileNotFoundError(f"Input list not found: {input_list_path}")

    consumed_slugs = (
        _load_consumed_slugs(consumed_pool_path) if consumed_pool_path is not None else None
    )
    entries: list[PoolEntry] = []
    seen_slugs: set[str] = set()
    virgin_count = 0
    lines = input_list_path.read_text(encoding="utf-8").splitlines()
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        _assert_not_holdout(line, str(input_list_path))
        parts = line.split()
        if len(parts) == 1 and parts[0].endswith(".jsonl"):
            candidate = Path(parts[0])
            tape_path = candidate if candidate.is_file() else pristine_dir / candidate
            if not tape_path.is_file():
                raise FileNotFoundError(f"Missing tape file: {tape_path}")
            _assert_not_holdout(tape_path.name, "tape filename")
            _assert_not_holdout(str(tape_path.resolve()), "resolved tape path")
            discovered_slug, condition_id = extract_market_discovered(tape_path)
            date_str = tape_path.name[:10]
            slug = discovered_slug
            origin = "direct"
        elif len(parts) >= 2:
            date_str, slug = parts[0], parts[1]
            origin = parts[2] if len(parts) >= 3 else ""
            tape_path = pristine_dir / f"{date_str}_{slug}_1w.jsonl"
            if not tape_path.is_file():
                raise FileNotFoundError(f"Missing pristine tape: {tape_path}")
            _assert_not_holdout(tape_path.name, "tape filename")
            _assert_not_holdout(str(tape_path.resolve()), "resolved tape path")
            discovered_slug, condition_id = extract_market_discovered(tape_path)
            if discovered_slug != slug:
                raise ValueError(
                    f"Slug mismatch in {tape_path}: expected {slug}, got {discovered_slug}"
                )
        else:
            raise ValueError(f"Unrecognized input list line: {raw_line!r}")

        if slug in seen_slugs:
            raise ValueError(f"Duplicate slug in input pool: {slug}")
        seen_slugs.add(slug)
        if consumed_slugs is not None and slug not in consumed_slugs:
            if not allow_virgin:
                raise ValueError(
                    f"Virgin window {slug} is outside consumed pool {consumed_pool_path}"
                )
            virgin_count += 1
        entries.append(
            PoolEntry(
                date=date_str,
                slug=slug,
                origin=origin,
                tape_path=tape_path,
                condition_id=condition_id,
            )
        )

    if not entries:
        raise ValueError(f"No entries loaded from {input_list_path}")
    return entries, virgin_count


def parse_window_end_jsonl(jsonl_path: Path) -> ReplayOutcome:
    """Extract and validate the complete window_end event from replay JSONL."""
    if not jsonl_path.is_file():
        raise FileNotFoundError(f"Replay JSONL not found: {jsonl_path}")

    found: dict[str, Any] | None = None
    with jsonl_path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            obj = json.loads(line)
            if obj.get("event") == "window_end":
                if found is not None:
                    raise ValueError(f"Multiple window_end events in {jsonl_path}")
                found = obj.get("payload") or {}

    if found is None:
        raise ValueError(f"No window_end event in {jsonl_path}")
    if found.get("complete") is not True:
        raise ValueError(f"Incomplete window_end in {jsonl_path}: complete={found.get('complete')}")

    winning_outcome = found.get("winning_outcome")
    resolution_source = found.get("resolution_source")
    if winning_outcome not in ("Up", "Down"):
        raise ValueError(f"Invalid winning_outcome in {jsonl_path}: {winning_outcome!r}")
    if resolution_source not in RESOLUTION_SOURCES:
        raise ValueError(f"Invalid resolution_source in {jsonl_path}: {resolution_source!r}")

    return ReplayOutcome(
        market_slug=str(found["market_slug"]),
        winning_outcome=str(winning_outcome),
        resolution_source=str(resolution_source),
        residual_q_up_micro=int(found["residual_q_up_micro"]),
        residual_q_dn_micro=int(found["residual_q_dn_micro"]),
        settlement_pnl_delta_micro=int(found["settlement_pnl_delta_micro"]),
        net_pnl_micro=int(found["net_pnl_micro"]),
        fills_count=int(found["fills_count"]),
    )


def _cleanup_replay_artifacts(out_jsonl: Path) -> None:
    stem = out_jsonl.stem
    parent = out_jsonl.parent
    for suffix in (".jsonl", ".manifest.json", ".finalization.json"):
        candidate = parent / f"{stem}{suffix}"
        if candidate.exists():
            candidate.unlink()


def run_single_replay(bin_path: Path, entry: PoolEntry, temp_dir: Path) -> ReplayOutcome:
    """Run poly-as lifecycle replay on one pristine tape and return its window_end summary."""
    temp_dir.mkdir(parents=True, exist_ok=True)
    out_jsonl = temp_dir / f"{entry.tape_path.stem}_{uuid.uuid4().hex[:8]}.jsonl"
    cmd = [
        str(bin_path),
        "lifecycle",
        "--source",
        "replay",
        "--display",
        "raw",
        "--input",
        str(entry.tape_path),
        "--queue-decay",
        "conservative",
        "--jsonl",
        str(out_jsonl),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(
                f"Replay failed for {entry.slug} (rc={proc.returncode}): {proc.stderr[-500:]}"
            )
        outcome = parse_window_end_jsonl(out_jsonl)
        if outcome.market_slug != entry.slug:
            raise ValueError(
                f"Replay slug mismatch for {entry.slug}: got {outcome.market_slug}"
            )
        return outcome
    finally:
        _cleanup_replay_artifacts(out_jsonl)


def parse_clob_market_response(data: dict[str, Any], expected_slug: str) -> str:
    """Validate Polymarket CLOB market JSON and return the official winning outcome."""
    if data.get("closed") is not True:
        raise ValueError(f"Market {expected_slug} is not closed: closed={data.get('closed')!r}")
    market_slug = data.get("market_slug")
    if market_slug != expected_slug:
        raise ValueError(
            f"CLOB market_slug mismatch: expected {expected_slug!r}, got {market_slug!r}"
        )
    tokens = data.get("tokens")
    if not isinstance(tokens, list):
        raise TypeError(f"Missing tokens list for {expected_slug}")
    winners = [tok for tok in tokens if isinstance(tok, dict) and tok.get("winner") is True]
    if len(winners) != 1:
        raise ValueError(
            f"Expected exactly 1 winning token for {expected_slug}, found {len(winners)}"
        )
    outcome = winners[0].get("outcome")
    if outcome not in ("Up", "Down"):
        raise ValueError(f"Unexpected winning outcome for {expected_slug}: {outcome!r}")
    return str(outcome)


def fetch_official_outcome(
    condition_id: str,
    expected_slug: str,
    timeout: float = 20.0,
    max_retries: int = 3,
) -> str:
    """Fetch official Polymarket CLOB market resolution with retries."""
    url = CLOB_MARKET_URL.format(condition_id=urllib.parse.quote(condition_id, safe=""))
    last_err: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "poly-as-audit/1.0", "Accept": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            return parse_clob_market_response(payload, expected_slug)
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code not in (429, 500, 502, 503, 504) or attempt == max_retries:
                raise
        except (urllib.error.URLError, TimeoutError) as exc:
            last_err = exc
            if attempt == max_retries:
                raise
        time.sleep(1.0 * (2**attempt))
    raise RuntimeError(f"Failed fetching {url}: {last_err}")


def compute_flip_pnl_delta_micro(
    sim_winner: str,
    official_winner: str,
    residual_q_up_micro: int,
    residual_q_dn_micro: int,
) -> int:
    """Compute net settlement PnL change (micro-USDC) if sim_winner flips to official_winner."""
    if sim_winner == official_winner:
        return 0
    if sim_winner == "Up" and official_winner == "Down":
        return residual_q_dn_micro - residual_q_up_micro
    if sim_winner == "Down" and official_winner == "Up":
        return residual_q_up_micro - residual_q_dn_micro
    raise ValueError(f"Invalid outcomes: sim={sim_winner!r}, official={official_winner!r}")


def build_summary(
    records: list[AuditRecord],
    input_list_path: Path,
    pristine_dir: Path,
    bin_path: Path | None,
    api_skipped: bool,
    virgin_windows_touched: int = 0,
    engine_env_overrides: list[str] | None = None,
) -> dict[str, Any]:
    """Aggregate per-window audit records into summary statistics."""
    total = len(records)
    dates = sorted({r.date for r in records})
    by_source: dict[str, dict[str, Any]] = {}
    for src in RESOLUTION_SOURCES:
        sub = [r for r in records if r.resolution_source == src]
        cnt = len(sub)
        verified = [r for r in sub if r.matched is not None]
        matches = sum(1 for r in verified if r.matched is True)
        mismatches = [r for r in verified if r.matched is False]
        mismatches_with_residual = [
            r for r in mismatches if r.residual_q_up_micro > 0 or r.residual_q_dn_micro > 0
        ]
        flip_micro = sum(r.flip_pnl_delta_micro for r in mismatches)
        by_source[src] = {
            "count": cnt,
            "pct": round((cnt / total * 100.0) if total else 0.0, 2),
            "api_verified": len(verified),
            "matches": matches,
            "mismatches": len(mismatches),
            "mismatch_rate_pct": round(
                (len(mismatches) / len(verified) * 100.0) if verified else 0.0, 2
            ),
            "mismatches_with_residual": len(mismatches_with_residual),
            "flip_pnl_delta_micro": flip_micro,
            "flip_pnl_delta_usd": round(flip_micro / 1_000_000.0, 4),
        }

    all_mismatches = [asdict(r) for r in records if r.matched is False]
    total_verified = sum(1 for r in records if r.matched is not None)
    total_matches = sum(1 for r in records if r.matched is True)
    total_flip_micro = sum(r.flip_pnl_delta_micro for r in records if r.matched is False)

    return {
        "input_list": str(input_list_path).replace("\\", "/"),
        "pristine_dir": str(pristine_dir).replace("\\", "/"),
        "bin_path": str(bin_path).replace("\\", "/") if bin_path else None,
        "api_skipped": api_skipped,
        "windows_audited": total,
        "virgin_windows_touched": virgin_windows_touched,
        "holdout_windows_touched": 0,
        "engine_env_overrides": list(engine_env_overrides or []),
        "utc_dates_count": len(dates),
        "utc_date_start": dates[0] if dates else None,
        "utc_date_end": dates[-1] if dates else None,
        "api_verified": total_verified,
        "official_matches": total_matches,
        "official_mismatches": len(all_mismatches),
        "total_flip_pnl_delta_micro": total_flip_micro,
        "total_flip_pnl_delta_usd": round(total_flip_micro / 1_000_000.0, 4),
        "by_source": by_source,
        "mismatches": all_mismatches,
    }


def render_markdown_report(summary: dict[str, Any]) -> str:
    """Render the verified Markdown audit report."""
    total = summary["windows_audited"]
    mismatches = summary["mismatches"]
    virgin_touched = summary.get("virgin_windows_touched", 0)
    holdout_touched = summary.get("holdout_windows_touched", 0)
    env_overrides = summary.get("engine_env_overrides") or []
    config_note = (
        "DEFAULTS.json parameters (0 ENGINE_* overrides)"
        if not env_overrides
        else f"ENGINE_* overrides: {', '.join(env_overrides)}"
    )
    lines = [
        f"# Settlement Fallback & Official CLOB Ground-Truth Audit ({total} Consumed Windows)",
        "",
        "## Scope & Governance",
        f"- **Input pool:** `{summary['input_list']}` (`{total}` windows across `{summary['utc_dates_count']}` UTC dates: `{summary['utc_date_start']}`..`{summary['utc_date_end']}`)",
        f"- **Virgin & Holdout isolation:** `{virgin_touched}` virgin Stage 6 windows touched; `{holdout_touched}` sealed Holdout files accessed.",
        f"- **Replay binary & mode:** `{summary['bin_path']}` (`lifecycle --source replay --queue-decay conservative`, {config_note})",
        f"- **Official ground truth:** Polymarket CLOB API (`GET /markets/{{condition_id}}`, `tokens[].winner`, `api_verified={summary['api_verified']}/{total}`)",
        "",
        "## Resolution Source Breakdown",
        "",
        "| `resolution_source` | Windows | Share | CLOB Verified | Matches | Mismatches | Mismatch Rate | Mismatches w/ Residual | Flip PnL Impact (`$`) |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for src in RESOLUTION_SOURCES:
        row = summary["by_source"][src]
        lines.append(
            f"| `{src}` | {row['count']} | {row['pct']:.2f}% | {row['api_verified']} | "
            f"{row['matches']} | {row['mismatches']} | {row['mismatch_rate_pct']:.2f}% | "
            f"{row['mismatches_with_residual']} | `${row['flip_pnl_delta_usd']:+.4f}` |"
        )
    lines.extend(
        [
            "",
            "## Overall Ground-Truth Verdict",
            f"- **Official CLOB matches:** `{summary['official_matches']} / {summary['api_verified']}`",
            f"- **Official CLOB mismatches:** `{summary['official_mismatches']} / {summary['api_verified']}`",
            f"- **Cumulative flip PnL impact (`official - simulated`):** `${summary['total_flip_pnl_delta_usd']:+.4f}` (`{summary['total_flip_pnl_delta_micro']}` micro-USDC)",
            "",
            "## Mismatched Windows",
            "",
        ]
    )
    if not mismatches:
        lines.append(f"Zero mismatches across all `{summary['api_verified']}` verified windows.")
    else:
        lines.extend(
            [
                "| Date | Slug | `resolution_source` | Sim | Official | Residual UP (`sh`) | Residual DN (`sh`) | Sim Settle (`$`) | Flip Delta (`$`) |",
                "| :--- | :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: |",
            ]
        )
        for m in mismatches:
            up_sh = m["residual_q_up_micro"] / 1_000_000.0
            dn_sh = m["residual_q_dn_micro"] / 1_000_000.0
            settle_usd = m["settlement_pnl_delta_micro"] / 1_000_000.0
            flip_usd = m["flip_pnl_delta_micro"] / 1_000_000.0
            lines.append(
                f"| `{m['date']}` | `{m['slug']}` | `{m['resolution_source']}` | `{m['sim_winner']}` | "
                f"`{m['official_winner']}` | {up_sh:.2f} | {dn_sh:.2f} | `${settle_usd:+.4f}` | `${flip_usd:+.4f}` |"
            )
    lines.append("")
    return "\n".join(lines)


def _load_cache(cache_path: Path) -> dict[str, dict[str, str]]:
    if not cache_path.is_file():
        return {}
    return json.loads(cache_path.read_text(encoding="utf-8"))


def _save_cache(cache_path: Path, cache: dict[str, dict[str, str]]) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-list",
        type=Path,
        default=Path("tournament/stage-3/inputs/pristine-903w.txt"),
    )
    parser.add_argument("--pristine-dir", type=Path, default=Path("data/pristine"))
    parser.add_argument("--bin-path", type=Path, default=None)
    parser.add_argument(
        "--cache-json", type=Path, default=Path("temp/i152-clob-resolutions.json")
    )
    parser.add_argument(
        "--report-md",
        type=Path,
        default=Path("docs/experiments/settlement-fallback-audit-903w.md"),
    )
    parser.add_argument(
        "--summary-json", type=Path, default=Path("temp/i152-audit-summary.json")
    )
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--api-workers", type=int, default=8)
    parser.add_argument("--skip-api", action="store_true")
    parser.add_argument(
        "--consumed-pool",
        type=Path,
        default=Path("tournament/stage-3/inputs/pristine-903w.txt"),
    )
    parser.add_argument("--allow-virgin", action="store_true")
    args = parser.parse_args(argv)

    if args.bin_path is None or not args.bin_path.is_file():
        raise FileNotFoundError(f"Replay binary not found: {args.bin_path}")

    entries, virgin_touched = load_input_pool(
        args.input_list,
        args.pristine_dir,
        consumed_pool_path=args.consumed_pool,
        allow_virgin=args.allow_virgin,
    )
    engine_overrides = detect_engine_env_overrides()
    total = len(entries)
    print(f"[audit] Loaded {total} consumed windows from {args.input_list}", flush=True)

    temp_replay_dir = Path("temp/i152-replay-jsonl")
    replays: dict[str, ReplayOutcome] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(run_single_replay, args.bin_path, entry, temp_replay_dir): entry
            for entry in entries
        }
        for done_count, fut in enumerate(concurrent.futures.as_completed(futures), start=1):
            entry = futures[fut]
            replays[entry.slug] = fut.result()
            if done_count % 50 == 0 or done_count == total:
                print(f"[replay] {done_count}/{total} completed", flush=True)

    official: dict[str, str] = {}
    if not args.skip_api:
        cache = _load_cache(args.cache_json)
        missing_entries: list[PoolEntry] = []
        for entry in entries:
            cached = cache.get(entry.condition_id)
            if cached and cached.get("slug") == entry.slug and cached.get("official_winner") in ("Up", "Down"):
                official[entry.slug] = cached["official_winner"]
            else:
                missing_entries.append(entry)

        if missing_entries:
            print(
                f"[clob-api] Fetching {len(missing_entries)} uncached markets ({len(official)} cached)...",
                flush=True,
            )
            try:
                with concurrent.futures.ThreadPoolExecutor(max_workers=args.api_workers) as pool:
                    futures = {
                        pool.submit(fetch_official_outcome, entry.condition_id, entry.slug): entry
                        for entry in missing_entries
                    }
                    for fetched, fut in enumerate(concurrent.futures.as_completed(futures), start=1):
                        entry = futures[fut]
                        winner = fut.result()
                        official[entry.slug] = winner
                        cache[entry.condition_id] = {"slug": entry.slug, "official_winner": winner}
                        if fetched % 50 == 0 or fetched == len(missing_entries):
                            print(f"[clob-api] {fetched}/{len(missing_entries)} fetched", flush=True)
            finally:
                _save_cache(args.cache_json, cache)
        else:
            print(f"[clob-api] All {total} markets loaded from cache {args.cache_json}", flush=True)

    records: list[AuditRecord] = []
    for entry in entries:
        rep = replays[entry.slug]
        off = official.get(entry.slug)
        matched = (rep.winning_outcome == off) if off is not None else None
        flip = (
            compute_flip_pnl_delta_micro(
                rep.winning_outcome,
                off,
                rep.residual_q_up_micro,
                rep.residual_q_dn_micro,
            )
            if off is not None
            else 0
        )
        records.append(
            AuditRecord(
                date=entry.date,
                slug=entry.slug,
                origin=entry.origin,
                condition_id=entry.condition_id,
                sim_winner=rep.winning_outcome,
                resolution_source=rep.resolution_source,
                official_winner=off,
                matched=matched,
                residual_q_up_micro=rep.residual_q_up_micro,
                residual_q_dn_micro=rep.residual_q_dn_micro,
                settlement_pnl_delta_micro=rep.settlement_pnl_delta_micro,
                flip_pnl_delta_micro=flip,
                net_pnl_micro=rep.net_pnl_micro,
                fills_count=rep.fills_count,
            )
        )

    summary = build_summary(
        records,
        args.input_list,
        args.pristine_dir,
        args.bin_path,
        args.skip_api,
        virgin_windows_touched=virgin_touched,
        engine_env_overrides=engine_overrides,
    )
    args.summary_json.parent.mkdir(parents=True, exist_ok=True)
    args.summary_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    args.report_md.parent.mkdir(parents=True, exist_ok=True)
    args.report_md.write_text(render_markdown_report(summary), encoding="utf-8")
    print(f"[audit] Wrote {args.summary_json} and {args.report_md}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
