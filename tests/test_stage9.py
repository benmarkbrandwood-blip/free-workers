"""
Stage 9 acceptance tests — fw report: run aggregation and outcome tracking.

All tests are unit tests (no external services needed).
Run records are written to a tmp_path state directory.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from fw.report import ProviderStats, ReportSummary, load_report

ROOT = Path(__file__).parent.parent


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_run(runs_dir: Path, run_id: str, **fields) -> None:
    runs_dir.mkdir(parents=True, exist_ok=True)
    defaults = {
        "run_id": run_id,
        "provider": "local_ollama",
        "status": "ok",
        "files": [],
        "patch_path": None,
        "validation_passed": True,
        "validation_output": "",
        "tokens_in": 100,
        "tokens_out": 50,
        "error": "",
    }
    defaults.update(fields)
    (runs_dir / f"{run_id}.json").write_text(json.dumps(defaults))


# ---------------------------------------------------------------------------
# (a) load_report with no data
# ---------------------------------------------------------------------------

def test_report_missing_state_dir(tmp_path):
    summary = load_report(tmp_path / "nonexistent")
    assert summary.total_runs == 0
    assert summary.by_provider == []


def test_report_empty_runs_dir(tmp_path):
    (tmp_path / "runs").mkdir()
    summary = load_report(tmp_path)
    assert summary.total_runs == 0


# ---------------------------------------------------------------------------
# (b) aggregation
# ---------------------------------------------------------------------------

def test_report_counts_total(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261201T000000_a")
    _write_run(runs, "20261201T000001_b")
    _write_run(runs, "20261201T000002_c")
    summary = load_report(tmp_path)
    assert summary.total_runs == 3


def test_report_aggregates_by_provider(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261201T000000_a", provider="local_ollama")
    _write_run(runs, "20261201T000001_b", provider="groq")
    _write_run(runs, "20261201T000002_c", provider="local_ollama")
    summary = load_report(tmp_path)
    assert len(summary.by_provider) == 2
    names = {s.provider for s in summary.by_provider}
    assert names == {"local_ollama", "groq"}
    ollama = next(s for s in summary.by_provider if s.provider == "local_ollama")
    assert ollama.total == 2


def test_report_counts_failed_and_ok(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261201T000000_a", status="ok")
    _write_run(runs, "20261201T000001_b", status="failed")
    _write_run(runs, "20261201T000002_c", status="failed")
    summary = load_report(tmp_path)
    s = summary.by_provider[0]
    assert s.ok == 1
    assert s.failed == 2


# ---------------------------------------------------------------------------
# (c) applied / discarded / pending classification
# ---------------------------------------------------------------------------

def test_report_ok_without_outcome_is_pending(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261201T000000_a", status="ok")
    summary = load_report(tmp_path)
    s = summary.by_provider[0]
    assert s.pending == 1
    assert s.applied == 0
    assert s.discarded == 0


def test_report_applied_at_counts_as_applied(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261201T000000_a", status="ok",
               applied_at="2026-12-01T12:00:00+00:00")
    summary = load_report(tmp_path)
    s = summary.by_provider[0]
    assert s.applied == 1
    assert s.pending == 0


def test_report_discarded_at_counts_as_discarded(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261201T000000_a", status="ok",
               discarded_at="2026-12-01T12:00:00+00:00")
    summary = load_report(tmp_path)
    s = summary.by_provider[0]
    assert s.discarded == 1
    assert s.pending == 0


# ---------------------------------------------------------------------------
# (d) token aggregation
# ---------------------------------------------------------------------------

def test_report_sums_tokens(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261201T000000_a", tokens_in=200, tokens_out=100)
    _write_run(runs, "20261201T000001_b", tokens_in=300, tokens_out=150)
    summary = load_report(tmp_path)
    assert summary.tokens_in_total == 500
    assert summary.tokens_out_total == 250


# ---------------------------------------------------------------------------
# (e) fw report CLI
# ---------------------------------------------------------------------------

def test_fw_report_no_runs_prints_message():
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "report"],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert "No runs" in r.stdout
    assert r.returncode == 0


def test_fw_report_prints_header(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261201T000000_a")
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "report", "--state-dir", str(tmp_path)],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert "PROVIDER" in r.stdout
    assert "TOTAL" in r.stdout
    assert "APPLIED" in r.stdout
    assert r.returncode == 0
