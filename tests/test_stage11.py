"""
Stage 11 acceptance tests — dashboard.

All tests are unit tests (no browser or external services needed).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from fw.dashboard import build_dashboard_data, install_desktop, render_html

ROOT = Path(__file__).parent.parent

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_run(runs_dir: Path, run_id: str, **kwargs) -> None:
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
    defaults.update(kwargs)
    (runs_dir / f"{run_id}.json").write_text(json.dumps(defaults))


# ---------------------------------------------------------------------------
# (a) build_dashboard_data — data aggregation
# ---------------------------------------------------------------------------

def test_build_empty_state(tmp_path):
    data = build_dashboard_data(tmp_path / "state")
    assert data["total_runs"] == 0
    assert data["by_provider"] == []
    assert data["tokens_in_total"] == 0


def test_build_counts_runs(tmp_path):
    runs = tmp_path / "state" / "runs"
    _write_run(runs, "20261206T120000_add_docstrings", provider="groq", tokens_in=200, tokens_out=80)
    _write_run(runs, "20261206T130000_add_type_hints", provider="groq", tokens_in=150, tokens_out=60)
    _write_run(runs, "20261206T140000_rename_var", provider="local_ollama", tokens_in=50, tokens_out=20)
    data = build_dashboard_data(tmp_path / "state")
    assert data["total_runs"] == 3
    providers = {p["provider"]: p for p in data["by_provider"]}
    assert providers["groq"]["total"] == 2
    assert providers["local_ollama"]["total"] == 1


def test_build_tokens_aggregated(tmp_path):
    runs = tmp_path / "state" / "runs"
    _write_run(runs, "20261206T120000_task", provider="groq", tokens_in=200, tokens_out=80)
    _write_run(runs, "20261206T130000_task", provider="groq", tokens_in=100, tokens_out=40)
    data = build_dashboard_data(tmp_path / "state")
    assert data["tokens_in_total"] == 300
    assert data["tokens_out_total"] == 120


def test_build_outcomes_applied(tmp_path):
    runs = tmp_path / "state" / "runs"
    _write_run(runs, "20261206T120000_task", status="ok", applied_at="2026-12-06T12:01:00Z")
    _write_run(runs, "20261206T130000_task2", status="ok", discarded_at="2026-12-06T13:01:00Z")
    _write_run(runs, "20261206T140000_task3", status="failed")
    data = build_dashboard_data(tmp_path / "state")
    assert data["outcomes"]["applied"] == 1
    assert data["outcomes"]["discarded"] == 1
    assert data["outcomes"]["failed"] == 1
    assert data["outcomes"]["pending"] == 0


def test_build_timeline_groups_by_date(tmp_path):
    runs = tmp_path / "state" / "runs"
    _write_run(runs, "20261205T120000_task")
    _write_run(runs, "20261205T130000_task2")
    _write_run(runs, "20261206T120000_task3")
    data = build_dashboard_data(tmp_path / "state")
    dates = {t["date"]: t["count"] for t in data["timeline"]}
    assert dates["2026-12-05"] == 2
    assert dates["2026-12-06"] == 1


def test_build_task_types_extracted(tmp_path):
    runs = tmp_path / "state" / "runs"
    _write_run(runs, "20261206T120000_add_docstrings")
    _write_run(runs, "20261206T130000_add_docstrings")
    _write_run(runs, "20261206T140000_add_type_hints")
    data = build_dashboard_data(tmp_path / "state")
    names = {t["name"]: t["count"] for t in data["task_types"]}
    assert names["add docstrings"] == 2
    assert names["add type hints"] == 1


# ---------------------------------------------------------------------------
# (b) render_html — HTML structure
# ---------------------------------------------------------------------------

def test_render_html_has_canvas_elements(tmp_path):
    data = build_dashboard_data(tmp_path / "state")
    html = render_html(data)
    assert "chartOutcomes" in html
    assert "chartProviders" in html
    assert "chartTokens" in html
    assert "chartTimeline" in html


def test_render_html_has_chartjs_script(tmp_path):
    data = build_dashboard_data(tmp_path / "state")
    html = render_html(data)
    assert "chart.js" in html.lower()


def test_render_html_has_data_json(tmp_path):
    runs = tmp_path / "state" / "runs"
    _write_run(runs, "20261206T120000_task", provider="groq")
    data = build_dashboard_data(tmp_path / "state")
    html = render_html(data)
    assert "groq" in html


def test_render_html_acceptance_zero_runs(tmp_path):
    data = build_dashboard_data(tmp_path / "state")
    html = render_html(data)
    assert "0%" in html


def test_render_html_valid_html_structure(tmp_path):
    data = build_dashboard_data(tmp_path / "state")
    html = render_html(data)
    assert html.startswith("<!DOCTYPE html>")
    assert "</html>" in html


# ---------------------------------------------------------------------------
# (c) install_desktop
# ---------------------------------------------------------------------------

def test_install_desktop_creates_file(tmp_path):
    dest = tmp_path / "free-workers.desktop"
    path = install_desktop(project_dir=tmp_path, dest=dest)
    assert path == dest
    assert dest.exists()


def test_install_desktop_contains_fw_cli(tmp_path):
    dest = tmp_path / "free-workers.desktop"
    install_desktop(project_dir=tmp_path, dest=dest)
    content = dest.read_text()
    assert "fw.cli" in content
    assert "dashboard" in content
    assert str(tmp_path) in content  # Path= entry


def test_install_desktop_valid_format(tmp_path):
    dest = tmp_path / "free-workers.desktop"
    install_desktop(project_dir=tmp_path, dest=dest)
    content = dest.read_text()
    assert "[Desktop Entry]" in content
    assert "Type=Application" in content


# ---------------------------------------------------------------------------
# (d) fw dashboard CLI
# ---------------------------------------------------------------------------

def test_fw_dashboard_no_open_exits_zero():
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "dashboard", "--no-open"],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert r.returncode == 0, r.stderr


def test_fw_dashboard_no_open_prints_path():
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "dashboard", "--no-open"],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert "/tmp/fw_dashboard.html" in r.stdout


def test_fw_dashboard_writes_html_file():
    subprocess.run(
        [sys.executable, "-m", "fw.cli", "dashboard", "--no-open"],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert Path("/tmp/fw_dashboard.html").exists()
