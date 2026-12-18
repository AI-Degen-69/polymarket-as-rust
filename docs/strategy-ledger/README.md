# Strategy Findings Ledger Index

Entry point for the project findings ledger. Read this file before you write an entry.

**Scope:** Tournament and experiment decisions for `polymarket-as-rust`. This folder holds the decision digest only.

## Reading order

1. Read Current best practice in the track you need.
2. Read a run entry only when you need its evidence.
3. Read the raw artifact when the digest and the artifact disagree. The raw artifact wins.

## Evidence rule

Every number in `ledger.md` links to a pinned artifact in this repository.

* Raw tournament evidence lives under `../../tournament/`.
* Frozen experiment files live under `../experiments/`.
* Dashboards are views. They are not the source of truth on their own.

Stage 6 virgin OOS read closed on 2026-12-18 (`GO_BOTH_20MS`). Its finding is recorded under Latency in `ledger.md`.

## Agent rule

Authors draft entries as `pending` only.

A separate reviewer pass in fresh context reads the evidence first and records the verdict for each entry, with a date and a rationale. The project owner receives the verdict report and may override only by a new correction entry.

Never edit raw artifacts to fit an entry. Correct the digest with a new entry instead.

## Method

The general method lives in the AI Trading Library guide at `../../../Library/02-strategies-and-alphas/strategy-findings-ledger-guide.md` in this workspace layout.

This project ledger is the only ledger for this project. Do not copy it into the Library.
