"""Stage 23 — task_routes routing policy + per-task×provider reporting."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from fw.config import load_task_routes
from fw.report import TaskProviderStats, load_report
from fw.router import pick_providers


# ---------------------------------------------------------------------------
# load_task_routes
# ---------------------------------------------------------------------------

def test_load_task_routes_returns_dict(tmp_path):
    toml = tmp_path / "providers.toml"
    toml.write_text(
        '[task_routes]\ndocstrings = ["gemini_free", "groq"]\n'
    )
    with patch("fw.config._config_dir", return_value=tmp_path):
        routes = load_task_routes()
    assert routes["docstrings"] == ["gemini_free", "groq"]


def test_load_task_routes_missing_section_returns_empty(tmp_path):
    toml = tmp_path / "providers.toml"
    toml.write_text("[providers.groq]\nenabled = true\n")
    with patch("fw.config._config_dir", return_value=tmp_path):
        routes = load_task_routes()
    assert routes == {}


def test_load_task_routes_missing_file_returns_empty(tmp_path):
    with patch("fw.config._config_dir", return_value=tmp_path):
        routes = load_task_routes()
    assert routes == {}


# ---------------------------------------------------------------------------
# pick_providers — task_routes integration
# ---------------------------------------------------------------------------

def _two_providers():
    return {
        "groq": {
            "enabled": True, "billing": "none",
            "max_privacy": "P2", "kind": "api",
            "rpm": 0, "rpd": 0, "tpm": 0, "tpd": 0,
        },
        "gemini_free": {
            "enabled": True, "billing": "none",
            "max_privacy": "P2", "kind": "api",
            "rpm": 0, "rpd": 0, "tpm": 0, "tpd": 0,
        },
    }


class _UnlimitedTracker:
    def can_proceed(self, name, cfg):
        return True, ""

    def remaining(self, name, cfg):
        return 1, 0  # unlimited: effective=0


def test_pick_providers_uses_task_routes_when_no_prefer():
    task = {"task": "docstrings", "sensitivity": "P2"}
    routes = {"docstrings": ["gemini_free", "groq"]}
    result = pick_providers(task, _two_providers(), _UnlimitedTracker(), task_routes=routes)
    # gemini_free should come first per route
    assert result[0] == "gemini_free"


def test_pick_providers_task_prefer_overrides_routes():
    """task.prefer takes precedence over task_routes."""
    task = {"task": "docstrings", "sensitivity": "P2", "prefer": ["groq"]}
    routes = {"docstrings": ["gemini_free", "groq"]}
    result = pick_providers(task, _two_providers(), _UnlimitedTracker(), task_routes=routes)
    assert result[0] == "groq"


def test_pick_providers_only_overrides_routes():
    """only pin takes precedence over task_routes."""
    task = {"task": "docstrings", "sensitivity": "P2", "only": "groq"}
    routes = {"docstrings": ["gemini_free", "groq"]}
    result = pick_providers(task, _two_providers(), _UnlimitedTracker(), task_routes=routes)
    assert result == ["groq"]


def test_pick_providers_no_routes_falls_back_to_score():
    """When task_routes is None, provider order is score-based (both present)."""
    task = {"task": "docstrings", "sensitivity": "P2"}
    result = pick_providers(task, _two_providers(), _UnlimitedTracker(), task_routes=None)
    assert set(result) == {"groq", "gemini_free"}


def test_pick_providers_route_provider_not_in_candidates_is_skipped():
    """Route lists a provider that is disabled — it must not appear in result."""
    providers = {
        "groq": {
            "enabled": True, "billing": "none",
            "max_privacy": "P2", "kind": "api",
            "rpm": 0, "rpd": 0, "tpm": 0, "tpd": 0,
        },
        "cloudflare": {
            "enabled": False, "billing": "none",
            "max_privacy": "P2", "kind": "api",
        },
    }
    task = {"task": "rename", "sensitivity": "P2"}
    routes = {"rename": ["cloudflare", "groq"]}
    result = pick_providers(task, providers, _UnlimitedTracker(), task_routes=routes)
    assert "cloudflare" not in result
    assert "groq" in result


# ---------------------------------------------------------------------------
# per-task×provider stats in load_report
# ---------------------------------------------------------------------------

def _write_run(runs_dir: Path, run_id: str, provider: str, status: str = "ok",
               applied: bool = False, discarded: bool = False) -> None:
    data = {
        "run_id": run_id,
        "provider": provider,
        "status": status,
        "files": [],
        "patch_path": None,
        "validation_passed": status == "ok",
        "validation_output": "",
        "tokens_in": 10,
        "tokens_out": 5,
        "error": "",
    }
    if applied:
        data["applied_at"] = "2026-12-08T00:00:00+00:00"
    if discarded:
        data["discarded_at"] = "2026-12-08T00:00:00+00:00"
    (runs_dir / f"{run_id}.json").write_text(json.dumps(data))


def test_load_report_by_task_provider_populated(tmp_path):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _write_run(runs_dir, "20261208T000000000_docstrings", "groq", applied=True)
    _write_run(runs_dir, "20261208T000001000_docstrings", "gemini_free", applied=True)
    _write_run(runs_dir, "20261208T000002000_rename", "groq")

    summary = load_report(tmp_path)
    assert summary.by_task_provider

    # run_id[16:].replace("_"," ") → "00 docstrings", "00 rename"
    tps = {(tp.task, tp.provider): tp for tp in summary.by_task_provider}
    dg = tps.get(("00 docstrings", "groq"))
    assert dg is not None
    assert dg.total == 1
    assert dg.ok == 1
    assert dg.applied == 1

    dm = tps.get(("00 docstrings", "gemini_free"))
    assert dm is not None
    assert dm.total == 1

    rg = tps.get(("00 rename", "groq"))
    assert rg is not None
    assert rg.total == 1


def test_load_report_by_task_provider_counts_discards(tmp_path):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _write_run(runs_dir, "20261208T000000000_docstrings", "groq", discarded=True)

    summary = load_report(tmp_path)
    tps = {(tp.task, tp.provider): tp for tp in summary.by_task_provider}
    dg = tps[("00 docstrings", "groq")]
    assert dg.discarded == 1
    assert dg.applied == 0


def test_load_report_by_task_provider_empty_on_no_runs(tmp_path):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    summary = load_report(tmp_path)
    assert summary.by_task_provider == []


def test_taskproviderstats_dataclass_fields():
    tp = TaskProviderStats(task="docstrings", provider="groq", total=3, ok=3, applied=2)
    assert tp.discarded == 0
    assert tp.applied == 2
