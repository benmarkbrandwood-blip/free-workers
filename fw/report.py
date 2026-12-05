"""Aggregate run records from state/runs/ into a weekly usage summary."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ProviderStats:
    provider: str
    total: int = 0
    ok: int = 0
    failed: int = 0
    refused: int = 0
    applied: int = 0
    discarded: int = 0
    pending: int = 0
    tokens_in: int = 0
    tokens_out: int = 0


@dataclass
class ReportSummary:
    total_runs: int
    by_provider: list[ProviderStats]
    tokens_in_total: int
    tokens_out_total: int
    start_date: str | None
    end_date: str | None


def load_report(state_dir: Path | None = None) -> ReportSummary:
    """Read all run JSON records and return aggregated statistics."""
    if state_dir is None:
        state_dir = Path.cwd() / "state"

    runs_dir = state_dir / "runs"
    if not runs_dir.exists():
        return ReportSummary(0, [], 0, 0, None, None)

    run_files = sorted(runs_dir.glob("*.json"))
    if not run_files:
        return ReportSummary(0, [], 0, 0, None, None)

    stats: dict[str, ProviderStats] = {}
    tokens_in_total = 0
    tokens_out_total = 0

    for path in run_files:
        try:
            data = json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            continue

        provider_key = data.get("provider") or "none"
        if provider_key not in stats:
            stats[provider_key] = ProviderStats(provider=provider_key)

        s = stats[provider_key]
        s.total += 1

        status = data.get("status", "")
        if status == "ok":
            s.ok += 1
            if data.get("applied_at"):
                s.applied += 1
            elif data.get("discarded_at"):
                s.discarded += 1
            else:
                s.pending += 1
        elif status == "failed":
            s.failed += 1
        else:
            s.refused += 1

        tokens_in = data.get("tokens_in") or 0
        tokens_out = data.get("tokens_out") or 0
        s.tokens_in += tokens_in
        s.tokens_out += tokens_out
        tokens_in_total += tokens_in
        tokens_out_total += tokens_out

    # run_id starts with YYYYMMDDTHHMMSS — first 8 chars are YYYYMMDD
    start_date = run_files[0].stem[:8]
    end_date = run_files[-1].stem[:8]

    return ReportSummary(
        total_runs=sum(s.total for s in stats.values()),
        by_provider=list(stats.values()),
        tokens_in_total=tokens_in_total,
        tokens_out_total=tokens_out_total,
        start_date=start_date,
        end_date=end_date,
    )
