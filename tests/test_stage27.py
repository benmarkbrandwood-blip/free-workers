"""
Stage 27 acceptance tests — advisory task types and council mode.

Tests advisory task type definitions, auto-accept behaviour, and
the run_council fan-out function. No external services needed.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from fw.tasks import build_messages, get_output_kind


# ---------------------------------------------------------------------------
# (a) Advisory task type definitions
# ---------------------------------------------------------------------------

def test_advisory_task_types_have_advice_output_kind():
    for task_type in ("advise", "critique", "devils_advocate"):
        assert get_output_kind(task_type) == "advice", f"{task_type} should have output_kind 'advice'"


def test_advisory_build_messages_uses_advice_system_prompt():
    for task_type in ("advise", "critique", "devils_advocate"):
        msgs = build_messages({"task": task_type, "instructions": "Should we rewrite in Rust?"}, "")
        system = msgs[0]["content"]
        assert "advisor" in system.lower() or "critic" in system.lower() or "devil" in system.lower() or "adversarial" in system.lower(), (
            f"{task_type}: system prompt should be advisory, got: {system[:80]}"
        )


def test_advisory_build_messages_includes_instructions():
    msgs = build_messages({"task": "advise", "instructions": "Should we use Postgres or SQLite?"}, "")
    user_content = msgs[1]["content"]
    assert "Postgres" in user_content or "SQLite" in user_content


def test_devils_advocate_prompt_says_argue_against():
    msgs = build_messages({"task": "devils_advocate", "instructions": "microservices"}, "")
    user_content = msgs[1]["content"]
    assert "against" in user_content.lower() or "counterargument" in user_content.lower()


# ---------------------------------------------------------------------------
# (b) Auto-accept in _done
# ---------------------------------------------------------------------------

def test_advisory_run_is_marked_advisory_not_auto_accepted(tmp_path):
    # FW-5: advisory runs must NOT auto-stamp accepted_at — that inflates acceptance
    # rate metrics. They are marked advisory=True and tracked separately in fw report.
    from fw.runner import RunResult, _done

    result = RunResult(
        run_id="20231209T143022000_advise",
        provider="groq", status="ok",
        files=[], patch_path=None,
        validation_passed=True, validation_output="",
        tokens_in=10, tokens_out=50, error="",
        output_path=str(tmp_path / "out.txt"),
    )
    _done(result, tmp_path)
    record = json.loads((tmp_path / "runs" / "20231209T143022000_advise.json").read_text())
    assert record.get("advisory") is True
    assert "accepted_at" not in record  # not auto-accepted — tracked separately


def test_non_advisory_run_is_not_auto_accepted(tmp_path):
    from fw.runner import RunResult, _done

    result = RunResult(
        run_id="20231209T143022000_summarise",
        provider="groq", status="ok",
        files=[], patch_path=None,
        validation_passed=True, validation_output="",
        tokens_in=10, tokens_out=50, error="",
        output_path=str(tmp_path / "out.txt"),
    )
    _done(result, tmp_path)
    record = json.loads((tmp_path / "runs" / "20231209T143022000_summarise.json").read_text())
    assert "accepted_at" not in record
    assert not record.get("advisory")


def test_failed_advisory_run_is_not_auto_accepted(tmp_path):
    from fw.runner import RunResult, _done

    result = RunResult(
        run_id="20231209T143022000_critique",
        provider=None, status="failed",
        files=[], patch_path=None,
        validation_passed=False, validation_output="",
        tokens_in=0, tokens_out=0, error="timeout",
    )
    _done(result, tmp_path)
    record = json.loads((tmp_path / "runs" / "20231209T143022000_critique.json").read_text())
    assert "accepted_at" not in record


# ---------------------------------------------------------------------------
# (c) run_council fan-out
# ---------------------------------------------------------------------------

def _make_mock_run_result(run_id: str, provider: str, status: str = "ok") -> MagicMock:
    r = MagicMock()
    r.run_id = run_id
    r.provider = provider
    r.status = status
    r.output_path = None
    r.patch_path = None
    r.error = "" if status == "ok" else "mock error"
    return r


def test_run_council_calls_run_task_for_each_provider(tmp_path):
    from fw.runner import run_council

    task = {"task": "advise", "sensitivity": "P2", "instructions": "Is Python good?"}
    providers = {
        "groq": {"kind": "api", "enabled": True, "max_privacy": "P1", "billing": "none", "scarce": False},
        "gemini_free": {"kind": "api", "enabled": True, "max_privacy": "P2", "billing": "none", "scarce": False},
    }
    mock_tracker = MagicMock()

    call_log = []

    def fake_run_task(t, p, tr, state_dir=None, health=None):
        provider = t.get("only", "unknown")
        call_log.append(provider)
        return _make_mock_run_result(f"ts_{provider}", provider)

    with (
        patch("fw.runner.pick_providers", return_value=["groq", "gemini_free"]),
        patch("fw.runner.run_task", side_effect=fake_run_task),
        patch("fw.verify.load_verify_cache", return_value={}),
        patch("fw.config.load_task_routes", return_value={}),
    ):
        results = run_council(task, providers, mock_tracker, state_dir=tmp_path)

    assert len(results) == 2
    assert set(call_log) == {"groq", "gemini_free"}


def test_run_council_excludes_scarce_providers(tmp_path):
    from fw.runner import run_council

    task = {"task": "advise", "sensitivity": "P2", "instructions": "Is Python good?"}
    providers = {
        "groq": {"kind": "api", "enabled": True, "max_privacy": "P1", "billing": "none", "scarce": False},
        "grok_cli": {"kind": "cli", "enabled": True, "max_privacy": "P2", "billing": "none", "scarce": True},
    }
    mock_tracker = MagicMock()

    call_log = []

    def fake_run_task(t, p, tr, state_dir=None, health=None):
        call_log.append(t.get("only"))
        return _make_mock_run_result(f"ts_{t.get('only')}", t.get("only", ""))

    with (
        patch("fw.runner.pick_providers", return_value=["groq", "grok_cli"]),
        patch("fw.runner.run_task", side_effect=fake_run_task),
        patch("fw.verify.load_verify_cache", return_value={}),
        patch("fw.config.load_task_routes", return_value={}),
    ):
        results = run_council(task, providers, mock_tracker, state_dir=tmp_path)

    assert "grok_cli" not in call_log
    assert len(results) == 1


def test_run_council_empty_when_secret_detected(tmp_path):
    from fw.router import SecretDetectedError
    from fw.runner import run_council

    task = {"task": "advise", "instructions": "my key is AKIA1234"}
    providers = {"groq": {"kind": "api", "enabled": True}}
    mock_tracker = MagicMock()

    with (
        patch("fw.runner.pick_providers", side_effect=SecretDetectedError("secret")),
        patch("fw.verify.load_verify_cache", return_value={}),
        patch("fw.config.load_task_routes", return_value={}),
    ):
        results = run_council(task, providers, mock_tracker, state_dir=tmp_path)

    assert results == []


# ---------------------------------------------------------------------------
# (d) Dashboard advisory tracking
# ---------------------------------------------------------------------------

def test_dashboard_counts_advisory_runs(tmp_path):
    from fw.dashboard import build_dashboard_data

    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    outputs_dir = tmp_path / "outputs"
    outputs_dir.mkdir()

    # Write an advisory run record
    out_file = outputs_dir / "20231209T143022000_advise.txt"
    out_file.write_text("Here is my advice: use Postgres.")

    run_record = {
        "run_id": "20231209T143022000_advise",
        "provider": "groq",
        "status": "ok",
        "tokens_in": 10,
        "tokens_out": 50,
        "advisory": True,
        "accepted_at": "2023-12-09T14:30:22Z",
        "output_path": str(out_file),
    }
    (runs_dir / "20231209T143022000_advise.json").write_text(json.dumps(run_record))

    data = build_dashboard_data(state_dir=tmp_path)
    assert data["advisory_count"] == 1
    assert data["advisory_words"] > 0


def test_dashboard_advisory_words_zero_for_no_advisory(tmp_path):
    from fw.dashboard import build_dashboard_data

    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    run_record = {
        "run_id": "20231209T143022000_summarise",
        "provider": "groq",
        "status": "ok",
        "tokens_in": 10,
        "tokens_out": 20,
    }
    (runs_dir / "20231209T143022000_summarise.json").write_text(json.dumps(run_record))

    data = build_dashboard_data(state_dir=tmp_path)
    assert data["advisory_count"] == 0
    assert data["advisory_words"] == 0
