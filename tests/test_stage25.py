"""Stage 25 — context injection in run_task for analysis tasks."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from fw.runner import run_task
from fw.quota import QuotaTracker


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_index(tmp_path: Path, rows: list[tuple[str, str]]) -> None:
    db = tmp_path / ".llm_index" / "index.db"
    db.parent.mkdir(parents=True)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE doc_summaries "
            "(path TEXT PRIMARY KEY, content_hash TEXT, doc_type TEXT, "
            "summary TEXT, updated_at TEXT)"
        )
        conn.executemany(
            "INSERT INTO doc_summaries (path, summary) VALUES (?, ?)", rows
        )


def _fake_provider():
    return {
        "groq": {
            "enabled": True, "billing": "none", "kind": "api",
            "max_privacy": "P2", "rpm": 0, "rpd": 0, "tpm": 0, "tpd": 0,
        }
    }


def _run_with_mock_api(task: dict, state_dir: Path, captured: list) -> None:
    """Run run_task, capturing the messages sent to the mock API."""
    mock_response = MagicMock()
    mock_response.tokens_in = 10
    mock_response.tokens_out = 5
    mock_response.text = "[]"

    def fake_chat(messages, **kwargs):
        captured.extend(messages)
        return mock_response

    mock_client = MagicMock()
    mock_client.chat.side_effect = fake_chat

    providers = _fake_provider()
    state_dir.mkdir(parents=True, exist_ok=True)
    tracker = QuotaTracker(db_path=state_dir / "usage.db")

    with (
        patch("fw.runner.pick_providers", return_value=["groq"]),
        patch("fw.runner.ApiClient", return_value=mock_client),
        patch("fw.config.load_task_routes", return_value={}),
        patch("fw.verify.load_verify_cache", return_value={}),
        patch("fw.runner._save_json_output") as mock_save,
        patch("fw.runner._load_allow_prefixes", return_value=[]),
    ):
        mock_save.return_value = state_dir / "out.json"
        run_task(task, providers, tracker, state_dir=state_dir)


# ---------------------------------------------------------------------------
# Context injection — review task
# ---------------------------------------------------------------------------

def test_run_task_injects_librarian_context_for_review(tmp_path):
    """When Librarian has a summary for the input file, it appears in the prompt."""
    input_file = tmp_path / "src" / "mcts.py"
    input_file.parent.mkdir()
    input_file.write_text("def search(): pass\n")

    _make_index(tmp_path, [(str(input_file.resolve()), "MCTS: UCB1 uses log not sqrt.")])

    task = {
        "task": "review",
        "files": [str(input_file)],
        "sensitivity": "P2",
    }

    captured = []
    with patch("fw.context._index_path", return_value=tmp_path / ".llm_index" / "index.db"):
        _run_with_mock_api(task, tmp_path / "state", captured)

    full_prompt = " ".join(m["content"] for m in captured)
    assert "MCTS: UCB1 uses log not sqrt." in full_prompt


def test_run_task_does_not_override_existing_instructions(tmp_path):
    """Explicit instructions in the task are preserved even when Librarian has a summary."""
    input_file = tmp_path / "src" / "algo.py"
    input_file.parent.mkdir()
    input_file.write_text("pass\n")

    _make_index(tmp_path, [(str(input_file.resolve()), "Librarian summary.")])

    task = {
        "task": "review",
        "files": [str(input_file)],
        "sensitivity": "P2",
        "instructions": "Focus on thread safety.",
    }

    captured = []
    with patch("fw.context._index_path", return_value=tmp_path / ".llm_index" / "index.db"):
        _run_with_mock_api(task, tmp_path / "state", captured)

    full_prompt = " ".join(m["content"] for m in captured)
    assert "Focus on thread safety." in full_prompt
    assert "Librarian summary." not in full_prompt


def test_run_task_no_injection_when_context_empty(tmp_path):
    """When Librarian returns no summary, task is sent unchanged."""
    input_file = tmp_path / "src" / "unknown.py"
    input_file.parent.mkdir()
    input_file.write_text("pass\n")
    # No index created → query_context returns ""

    task = {
        "task": "review",
        "files": [str(input_file)],
        "sensitivity": "P2",
    }

    captured = []
    _run_with_mock_api(task, tmp_path / "state", captured)

    full_prompt = " ".join(m["content"] for m in captured)
    # Prompt should not contain any injected context
    assert "Librarian" not in full_prompt


# ---------------------------------------------------------------------------
# Context injection — extract_facts and audit_checklist
# ---------------------------------------------------------------------------

def test_run_task_injects_context_for_extract_facts(tmp_path):
    input_file = tmp_path / "docs" / "spec.md"
    input_file.parent.mkdir()
    input_file.write_text("# Spec\nSome content.\n")

    _make_index(tmp_path, [(str(input_file.resolve()), "Spec covers protocol constraints.")])

    task = {
        "task": "extract_facts",
        "files": [str(input_file)],
        "sensitivity": "P2",
    }

    captured = []
    with patch("fw.context._index_path", return_value=tmp_path / ".llm_index" / "index.db"):
        _run_with_mock_api(task, tmp_path / "state", captured)

    full_prompt = " ".join(m["content"] for m in captured)
    assert "Spec covers protocol constraints." in full_prompt


def test_run_task_injects_context_for_audit_checklist(tmp_path):
    input_file = tmp_path / "data" / "bom.csv"
    input_file.parent.mkdir()
    input_file.write_text("Ref,Value\nR1,10k\n")

    _make_index(tmp_path, [(str(input_file.resolve()), "BOM for rev-C PCB.")])

    task = {
        "task": "audit_checklist",
        "files": [str(input_file)],
        "sensitivity": "P2",
        "checklist": "1. All refs unique.",
    }

    captured = []
    with patch("fw.context._index_path", return_value=tmp_path / ".llm_index" / "index.db"):
        _run_with_mock_api(task, tmp_path / "state", captured)

    full_prompt = " ".join(m["content"] for m in captured)
    assert "BOM for rev-C PCB." in full_prompt


# ---------------------------------------------------------------------------
# Context injection — does NOT apply to code/text tasks
# ---------------------------------------------------------------------------

def test_run_task_no_injection_for_docstrings(tmp_path):
    """docstrings is a code task — context injection is skipped."""
    input_file = tmp_path / "src" / "utils.py"
    input_file.parent.mkdir()
    input_file.write_text("def foo(): pass\n")

    _make_index(tmp_path, [(str(input_file.resolve()), "Should not appear.")])

    task = {
        "task": "docstrings",
        "files": [str(input_file)],
        "sensitivity": "P2",
        "validate": [],
    }

    captured = []
    with patch("fw.context._index_path", return_value=tmp_path / ".llm_index" / "index.db"):
        _run_with_mock_api(task, tmp_path / "state", captured)

    full_prompt = " ".join(m["content"] for m in captured)
    assert "Should not appear." not in full_prompt


def test_run_task_no_injection_when_no_files(tmp_path):
    """Tasks with no files list skip context lookup entirely."""
    _make_index(tmp_path, [("/irrelevant/path.py", "Should not appear.")])

    task = {
        "task": "review",
        "files": [],
        "sensitivity": "P2",
    }

    captured = []
    with patch("fw.context._index_path", return_value=tmp_path / ".llm_index" / "index.db"):
        _run_with_mock_api(task, tmp_path / "state", captured)

    full_prompt = " ".join(m["content"] for m in captured)
    assert "Should not appear." not in full_prompt
