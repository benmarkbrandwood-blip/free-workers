"""Aggregate run records from state/runs/ into a weekly usage summary."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from fw.config import PROJECT_ROOT

_ADVISORY_TASKS = frozenset({"advise", "critique", "devils_advocate"})


OUTCOMES = ("applied", "discarded", "pending", "advice", "failed", "refused")


def task_of(data: dict, run_id: str) -> str:
    """Task type of a run record (run_id is <timestamp>_<task_type>)."""
    return data.get("task_type") or run_id.partition("_")[2] or "unknown"


def outcome_of(data: dict, run_id: str) -> str:
    """Exactly one of OUTCOMES, so that every breakdown sums to the total."""
    status = data.get("status", "")
    if status == "failed":
        return "failed"
    if status != "ok":
        return "refused"
    if data.get("advisory") or task_of(data, run_id) in _ADVISORY_TASKS:
        return "advice"  # never reviewed, so neither kept nor pending
    if data.get("applied_at") or data.get("accepted_at"):
        return "applied"  # includes accepted text outputs
    return "discarded" if data.get("discarded_at") else "pending"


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
    advisory: int = 0  # advisory runs — tracked separately, excluded from acceptance_rate

    @property
    def acceptance_rate(self) -> int:
        # Advisory runs are excluded — they are not reviewed, so counting them
        # would inflate the rate (FW-5).
        reviewable = self.ok - self.advisory
        resolved = self.applied + self.accepted
        return int(100 * resolved / reviewable) if reviewable > 0 else 0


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
        state_dir = PROJECT_ROOT / "state"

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
        # Prefer the stored task_type field; fall back to parsing the run_id.
        # run_id format: YYYYMMDDTHHMMSSmmm_<task_type> (18 chars before the _).
        # Older test fixtures use YYYYMMDDTHHMMSS_<task_type> (15 chars before the _).
        # Strip the timestamp prefix by splitting on the first _ after a T.
        if data.get("task_type"):
            raw_task = data["task_type"]
        else:
            # Find the _ that separates timestamp from task type.
            underscore = run_id.find("_")
            raw_task = run_id[underscore + 1:] if underscore != -1 else "unknown"
        task_name = raw_task.replace("_", " ")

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

        is_advisory = data.get("advisory", False) or raw_task in _ADVISORY_TASKS

        status = data.get("status", "")
        if status == "ok":
            s.ok += 1
            t.ok += 1
            tp.ok += 1
            if is_advisory:
                # Advisory runs tracked separately; not counted in acceptance_rate.
                t.advisory += 1
            elif data.get("applied_at"):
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


@dataclass
class RouteComparison:
    task: str
    static_order: list[str]        # from config/providers.toml task_routes
    learned_order: list[str]       # ranked by LCB acceptance score
    buckets: list[dict]            # one entry per (task, provider): {provider, n, rate, lcb, reliable}


def load_route_comparison(state_dir: Path | None = None) -> list[RouteComparison]:
    """
    Compare static task routes against learned acceptance stats.

    For each (task, provider) bucket compute lower-confidence-bound:
        lcb = acceptance_rate - 1.65 * stderr
    where acceptance_rate = (applied+accepted) / reviewable.
    Buckets with <8 reviewable runs are flagged unreliable.
    """
    from fw.config import load_task_routes

    summary = load_report(state_dir)
    task_routes = load_task_routes()

    # Index task-provider stats.
    tp_index: dict[tuple[str, str], TaskProviderStats] = {
        (tp.task, tp.provider): tp for tp in summary.by_task_provider
    }

    # Gather all tasks seen in either static routes or run records.
    all_tasks: set[str] = set(task_routes.keys())
    for t, _ in tp_index:
        all_tasks.add(t)

    comparisons: list[RouteComparison] = []
    for task in sorted(all_tasks):
        static_order = list(task_routes.get(task, []))

        # Collect all providers that have data for this task.
        providers_seen: set[str] = set(static_order)
        for t, p in tp_index:
            if t == task:
                providers_seen.add(p)

        buckets: list[dict] = []
        for provider in sorted(providers_seen):
            tp = tp_index.get((task, provider))
            if tp is None:
                buckets.append({"provider": provider, "n": 0, "rate": None, "lcb": None, "reliable": False})
                continue
            reviewable = tp.ok
            resolved = tp.applied + tp.accepted
            n = reviewable
            rate = resolved / n if n > 0 else None
            if rate is not None and n >= 1:
                # Wilson lower bound approximation: p_hat - z * sqrt(p*(1-p)/n)
                stderr = math.sqrt(rate * (1 - rate) / n) if n > 0 else 0.5
                lcb = rate - 1.65 * stderr
            else:
                lcb = None
            buckets.append({
                "provider": provider,
                "n": n,
                "rate": round(rate, 2) if rate is not None else None,
                "lcb": round(lcb, 2) if lcb is not None else None,
                "reliable": n >= 8,
            })

        # Learned order: sort reliable buckets by lcb descending, unreliable last.
        def _sort_key(b: dict) -> tuple:
            if b["lcb"] is not None:
                return (0, -(b["lcb"]))
            return (1, 0)

        learned_order = [b["provider"] for b in sorted(buckets, key=_sort_key)]

        comparisons.append(RouteComparison(
            task=task,
            static_order=static_order,
            learned_order=learned_order,
            buckets=buckets,
        ))

    return comparisons


def load_prompts_analysis(state_dir: Path | None = None) -> list[dict]:
    """
    Group discard reasons by task type for prompt improvement.

    Returns a list of dicts sorted by total_discards descending:
      {task, total_discards, reasons: list[str]}
    """
    if state_dir is None:
        state_dir = PROJECT_ROOT / "state"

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
        if data.get("task_type"):
            raw_task = data["task_type"]
        else:
            underscore = run_id.find("_")
            raw_task = run_id[underscore + 1:] if underscore != -1 else "unknown"
        task_name = raw_task.replace("_", " ")

        if task_name not in by_task:
            by_task[task_name] = {"task": task_name, "total_discards": 0, "reasons": []}

        by_task[task_name]["total_discards"] += 1
        reason = data.get("discard_reason", "")
        if reason:
            by_task[task_name]["reasons"].append(reason)

    return sorted(by_task.values(), key=lambda x: x["total_discards"], reverse=True)
