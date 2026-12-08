"""Aggregate run records from state/runs/ into a weekly usage summary."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ProviderStats:
    provider: str
    total: int = 0
    ok: int = 0
    failed: int = 0
    refused: int = 0
    applied: int = 0
    accepted: int = 0
    discarded: int = 0
    pending: int = 0
    tokens_in: int = 0
    tokens_out: int = 0


@dataclass
class TaskTypeStats:
    task: str
    total: int = 0
    ok: int = 0
    failed: int = 0
    applied: int = 0
    accepted: int = 0
    discarded: int = 0
    pending: int = 0

    @property
    def acceptance_rate(self) -> int:
        return int(100 * (self.applied + self.accepted) / self.ok) if self.ok > 0 else 0


@dataclass
class TaskProviderStats:
    task: str
    provider: str
    total: int = 0
    ok: int = 0
    applied: int = 0
    accepted: int = 0
    discarded: int = 0


@dataclass
class ReportSummary:
    total_runs: int
    by_provider: list[ProviderStats]
    tokens_in_total: int
    tokens_out_total: int
    start_date: str | None
    end_date: str | None
    discard_reasons: list[dict] = field(default_factory=list)
    # Each entry: {run_id, provider, task, reason}
    by_task: list[TaskTypeStats] = field(default_factory=list)
    by_task_provider: list[TaskProviderStats] = field(default_factory=list)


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
    task_stats: dict[str, TaskTypeStats] = {}
    task_provider_stats: dict[tuple[str, str], TaskProviderStats] = {}
    tokens_in_total = 0
    tokens_out_total = 0
    discard_reasons: list[dict] = []

    for path in run_files:
        try:
            data = json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            continue

        run_id = data.get("run_id", path.stem)
        provider_key = data.get("provider") or "none"
        task_name = run_id[16:].replace("_", " ") if len(run_id) > 16 else "unknown"

        if provider_key not in stats:
            stats[provider_key] = ProviderStats(provider=provider_key)
        if task_name not in task_stats:
            task_stats[task_name] = TaskTypeStats(task=task_name)
        tp_key = (task_name, provider_key)
        if tp_key not in task_provider_stats:
            task_provider_stats[tp_key] = TaskProviderStats(task=task_name, provider=provider_key)

        s = stats[provider_key]
        t = task_stats[task_name]
        tp = task_provider_stats[tp_key]
        s.total += 1
        t.total += 1
        tp.total += 1

        status = data.get("status", "")
        if status == "ok":
            s.ok += 1
            t.ok += 1
            tp.ok += 1
            if data.get("applied_at"):
                s.applied += 1
                t.applied += 1
                tp.applied += 1
            elif data.get("accepted_at"):
                s.accepted += 1
                t.accepted += 1
                tp.accepted += 1
            elif data.get("discarded_at"):
                s.discarded += 1
                t.discarded += 1
                tp.discarded += 1
                reason = data.get("discard_reason", "")
                if reason:
                    discard_reasons.append({
                        "run_id": run_id,
                        "provider": provider_key,
                        "task": task_name,
                        "reason": reason,
                    })
            else:
                s.pending += 1
                t.pending += 1
        elif status == "failed":
            s.failed += 1
            t.failed += 1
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
        discard_reasons=discard_reasons,
        by_task=sorted(task_stats.values(), key=lambda t: t.total, reverse=True),
        by_task_provider=sorted(
            task_provider_stats.values(),
            key=lambda tp: (tp.task, tp.provider),
        ),
    )


def load_prompts_analysis(state_dir: Path | None = None) -> list[dict]:
    """
    Group discard reasons by task type for prompt improvement.

    Returns a list of dicts sorted by total_discards descending:
      {task, total_discards, reasons: list[str]}
    """
    if state_dir is None:
        state_dir = Path.cwd() / "state"

    runs_dir = state_dir / "runs"
    if not runs_dir.exists():
        return []

    by_task: dict[str, dict] = {}

    for path in sorted(runs_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            continue

        if not data.get("discarded_at"):
            continue

        run_id = data.get("run_id", path.stem)
        task_name = run_id[16:].replace("_", " ") if len(run_id) > 16 else "unknown"

        if task_name not in by_task:
            by_task[task_name] = {"task": task_name, "total_discards": 0, "reasons": []}

        by_task[task_name]["total_discards"] += 1
        reason = data.get("discard_reason", "")
        if reason:
            by_task[task_name]["reasons"].append(reason)

    return sorted(by_task.values(), key=lambda x: x["total_discards"], reverse=True)
