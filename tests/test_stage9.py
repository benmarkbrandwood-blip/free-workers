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

def test_fw_report_no_runs_prints_message(tmp_path):
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "report", "--state-dir", str(tmp_path)],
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


# ---------------------------------------------------------------------------
# (f) discard reasons
# ---------------------------------------------------------------------------

def test_report_discard_reason_collected(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261201T000000_add_docstrings", status="ok",
               discarded_at="2026-12-01T12:00:00Z",
               discard_reason="hallucinated import names")
    summary = load_report(tmp_path)
    assert len(summary.discard_reasons) == 1
    d = summary.discard_reasons[0]
    assert d["reason"] == "hallucinated import names"
    assert d["provider"] == "local_ollama"
    assert "add docstrings" in d["task"]


def test_report_discard_without_reason_not_collected(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261201T000000_a", status="ok",
               discarded_at="2026-12-01T12:00:00Z")
    summary = load_report(tmp_path)
    assert summary.discard_reasons == []


def test_report_multiple_reasons_all_collected(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261201T000000_rename_vars", status="ok",
               discarded_at="2026-12-01T12:00:00Z",
               discard_reason="too aggressive")
    _write_run(runs, "20261201T000001_add_types", status="ok",
               discarded_at="2026-12-01T13:00:00Z",
               discard_reason="missed nullable fields")
    _write_run(runs, "20261201T000002_no_reason", status="ok",
               discarded_at="2026-12-01T14:00:00Z")
    summary = load_report(tmp_path)
    assert len(summary.discard_reasons) == 2
    reasons = {d["reason"] for d in summary.discard_reasons}
    assert "too aggressive" in reasons
    assert "missed nullable fields" in reasons


def test_report_cli_shows_discard_reasons(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261201T000000_add_docstrings", status="ok",
               discarded_at="2026-12-01T12:00:00Z",
               discard_reason="wrong param names")
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "report", "--state-dir", str(tmp_path)],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert r.returncode == 0
    assert "Discard reasons" in r.stdout
    assert "wrong param names" in r.stdout


def test_report_cli_no_discard_reasons_section_when_empty(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "20261201T000000_a", status="ok",
               applied_at="2026-12-01T12:00:00Z")
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "report", "--state-dir", str(tmp_path)],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert r.returncode == 0
    assert "Discard reasons" not in r.stdout


def test_fw_discard_reason_cli(tmp_path):
    """fw discard --reason stores the reason in the run JSON."""
    import json as _json
    runs_dir = tmp_path / "state" / "runs"
    runs_dir.mkdir(parents=True)
    patches_dir = tmp_path / "state" / "patches"
    patches_dir.mkdir(parents=True)
    run_id = "20261201T000000_test"
    run_data = {
        "run_id": run_id, "provider": "groq", "status": "ok",
        "files": [], "patch_path": None,
        "validation_passed": True, "validation_output": "",
        "tokens_in": 0, "tokens_out": 0, "error": "",
    }
    (runs_dir / f"{run_id}.json").write_text(_json.dumps(run_data))
    # discard_patch deletes state/patches/<run_id>* — nothing to delete here, that's fine
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "discard", run_id,
         "--reason", "output was garbage",
         "--state-dir", str(tmp_path / "state")],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert r.returncode == 0, r.stderr
    saved = _json.loads((runs_dir / f"{run_id}.json").read_text())
    assert saved.get("discard_reason") == "output was garbage"
    assert "discarded_at" in saved
