"""
Stage 13 acceptance tests — task type analytics, fw prompts, dashboard by_task.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from fw.report import TaskTypeStats, load_prompts_analysis, load_report
from fw.dashboard import build_dashboard_data

ROOT = Path(__file__).parent.parent


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_run(runs_dir: Path, run_id: str, **fields) -> None:
    runs_dir.mkdir(parents=True, exist_ok=True)
    defaults = {
        "run_id": run_id, "provider": "groq", "status": "ok",
        "files": [], "patch_path": None,
        "validation_passed": True, "validation_output": "",
        "tokens_in": 100, "tokens_out": 50, "error": "",
    }
    defaults.update(fields)
    (runs_dir / f"{run_id}.json").write_text(json.dumps(defaults))


# ---------------------------------------------------------------------------
# (a) TaskTypeStats — per-task aggregation in load_report
# ---------------------------------------------------------------------------

def test_report_by_task_populated(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261206T120000_add_docstrings", status="ok",
               applied_at="2026-12-06T12:01:00Z")
    _write_run(runs, "20261206T130000_add_docstrings", status="ok",
               discarded_at="2026-12-06T13:01:00Z")
    _write_run(runs, "20261206T140000_rename_vars", status="ok",
               applied_at="2026-12-06T14:01:00Z")
    summary = load_report(tmp_path)
    task_map = {t.task: t for t in summary.by_task}
    assert "add docstrings" in task_map
    assert "rename vars" in task_map
    assert task_map["add docstrings"].total == 2
    assert task_map["add docstrings"].applied == 1
    assert task_map["add docstrings"].discarded == 1
    assert task_map["rename vars"].applied == 1


def test_report_task_acceptance_rate(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261206T120000_add_docstrings", status="ok",
               applied_at="2026-12-06T12:01:00Z")
    _write_run(runs, "20261206T130000_add_docstrings", status="ok",
               applied_at="2026-12-06T13:01:00Z")
    _write_run(runs, "20261206T140000_add_docstrings", status="ok",
               discarded_at="2026-12-06T14:01:00Z")
    _write_run(runs, "20261206T150000_add_docstrings", status="ok",
               discarded_at="2026-12-06T15:01:00Z")
    summary = load_report(tmp_path)
    t = next(t for t in summary.by_task if t.task == "add docstrings")
    assert t.ok == 4
    assert t.applied == 2
    assert t.acceptance_rate == 50


def test_report_task_failed_counted(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261206T120000_add_type_hints", status="failed")
    summary = load_report(tmp_path)
    t = next(t for t in summary.by_task if t.task == "add type hints")
    assert t.failed == 1
    assert t.ok == 0


def test_report_by_task_sorted_by_total(tmp_path):
    runs = tmp_path / "runs"
    for i in range(3):
        _write_run(runs, f"2026120{i}T120000_add_docstrings")
    _write_run(runs, "20261206T130000_rename_vars")
    summary = load_report(tmp_path)
    # add_docstrings (3) should come before rename_vars (1)
    assert summary.by_task[0].task == "add docstrings"


def test_report_cli_shows_task_type_table(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261206T120000_add_docstrings", status="ok",
               applied_at="2026-12-06T12:01:00Z")
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "report", "--state-dir", str(tmp_path)],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert r.returncode == 0
    assert "TASK TYPE" in r.stdout
    assert "ACCEPTANCE" in r.stdout
    assert "add docstrings" in r.stdout


# ---------------------------------------------------------------------------
# (b) load_prompts_analysis
# ---------------------------------------------------------------------------

def test_prompts_empty_state_returns_empty(tmp_path):
    result = load_prompts_analysis(tmp_path / "nonexistent")
    assert result == []


def test_prompts_no_discards_returns_empty(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261206T120000_add_docstrings", status="ok",
               applied_at="2026-12-06T12:01:00Z")
    result = load_prompts_analysis(tmp_path)
    assert result == []


def test_prompts_groups_by_task(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261206T120000_add_docstrings", status="ok",
               discarded_at="2026-12-06T12:01:00Z",
               discard_reason="hallucinated imports")
    _write_run(runs, "20261206T130000_add_docstrings", status="ok",
               discarded_at="2026-12-06T13:01:00Z",
               discard_reason="wrong param names")
    _write_run(runs, "20261206T140000_rename_vars", status="ok",
               discarded_at="2026-12-06T14:01:00Z",
               discard_reason="too aggressive")
    result = load_prompts_analysis(tmp_path)
    task_map = {a["task"]: a for a in result}
    assert "add docstrings" in task_map
    assert "rename vars" in task_map
    assert task_map["add docstrings"]["total_discards"] == 2
    assert len(task_map["add docstrings"]["reasons"]) == 2
    assert task_map["rename vars"]["total_discards"] == 1


def test_prompts_sorted_by_most_discards(tmp_path):
    runs = tmp_path / "runs"
    for i in range(3):
        _write_run(runs, f"2026120{i}T120000_rename_vars", status="ok",
                   discarded_at=f"2026-120{i}T12:01:00Z", discard_reason="too broad")
    _write_run(runs, "20261206T130000_add_docstrings", status="ok",
               discarded_at="2026-12-06T13:01:00Z", discard_reason="hallucinated")
    result = load_prompts_analysis(tmp_path)
    assert result[0]["task"] == "rename vars"


def test_prompts_discard_without_reason_still_counted(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261206T120000_add_docstrings", status="ok",
               discarded_at="2026-12-06T12:01:00Z")  # no discard_reason
    result = load_prompts_analysis(tmp_path)
    assert result[0]["total_discards"] == 1
    assert result[0]["reasons"] == []


# ---------------------------------------------------------------------------
# (c) fw prompts CLI
# ---------------------------------------------------------------------------

def test_fw_prompts_no_data(tmp_path):
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "prompts", "--state-dir", str(tmp_path)],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert r.returncode == 0
    assert "No discarded runs" in r.stdout


def test_fw_prompts_shows_analysis(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261206T120000_add_docstrings", status="ok",
               discarded_at="2026-12-06T12:01:00Z",
               discard_reason="hallucinated imports")
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "prompts", "--state-dir", str(tmp_path)],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert r.returncode == 0
    assert "add docstrings" in r.stdout
    assert "hallucinated imports" in r.stdout


def test_fw_prompts_counts_duplicates(tmp_path):
    runs = tmp_path / "runs"
    for i in range(3):
        _write_run(runs, f"2026120{i}T120000_rename_vars", status="ok",
                   discarded_at=f"2026-120{i}T12:01:00Z",
                   discard_reason="too aggressive")
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "prompts", "--state-dir", str(tmp_path)],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert r.returncode == 0
    assert "3×" in r.stdout


# ---------------------------------------------------------------------------
# (d) dashboard by_task
# ---------------------------------------------------------------------------

def test_dashboard_by_task_empty(tmp_path):
    data = build_dashboard_data(tmp_path / "state")
    assert data["by_task"] == []


def test_dashboard_by_task_populated(tmp_path):
    runs = tmp_path / "state" / "runs"
    _write_run(runs, "20261206T120000_add_docstrings", status="ok",
               applied_at="2026-12-06T12:01:00Z")
    _write_run(runs, "20261206T130000_add_docstrings", status="ok",
               discarded_at="2026-12-06T13:01:00Z")
    _write_run(runs, "20261206T140000_rename_vars", status="ok",
               applied_at="2026-12-06T14:01:00Z")
    data = build_dashboard_data(tmp_path / "state")
    task_map = {t["task"]: t for t in data["by_task"]}
    assert "add docstrings" in task_map
    assert task_map["add docstrings"]["applied"] == 1
    assert task_map["add docstrings"]["discarded"] == 1
    assert task_map["rename vars"]["applied"] == 1


def test_dashboard_by_task_in_html(tmp_path):
    from fw.dashboard import render_html
    runs = tmp_path / "state" / "runs"
    _write_run(runs, "20261206T120000_add_docstrings", status="ok",
               applied_at="2026-12-06T12:01:00Z")
    data = build_dashboard_data(tmp_path / "state")
    html = render_html(data)
    assert "chartTaskTypes" in html
    assert "by_task" in html
