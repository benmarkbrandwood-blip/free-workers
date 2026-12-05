"""
Stage 5 acceptance tests — tasks, validation, and patches.

All tests are unit tests (no external services needed).
ApiClient.chat() is mocked to return controlled responses.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from fw.api_client import ChatResult
from fw.patches import apply_patch, discard_patch, load_patch, make_patch
from fw.quota import QuotaTracker
from fw.runner import RunResult, run_task
from fw.tasks import build_messages, extract_code
from fw.validate import validate_commands

ROOT = Path(__file__).parent.parent

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

PROVIDERS = {
    "local_ollama": {
        "kind": "api", "enabled": True,
        "max_privacy": "P0", "rpd": 0, "rpm": 0,
        "trains_on_data": False,
        "base_url": "http://localhost:11434/v1",
        "model": "llama3.1:8b",
        "api_key_env": "",
        "name": "local_ollama",
    }
}

VALID_PY = 'def foo(x: int) -> int:\n    """Return x.\"\"\"\n    return x\n'
INVALID_PY = 'def foo(x: int) -> int:\n    """Return x.\"\"\"\n    return x\n('  # syntax error


def fresh_tracker(tmp_path: Path) -> QuotaTracker:
    return QuotaTracker(tmp_path / "usage.db")


def _mock_chat(text: str) -> MagicMock:
    result = ChatResult(
        text=text, tokens_in=10, tokens_out=20,
        model="llama3.1:8b", provider="local_ollama",
    )
    return MagicMock(return_value=result)


# ---------------------------------------------------------------------------
# (a) tasks.py — build_messages and extract_code
# ---------------------------------------------------------------------------

def test_extract_code_from_fenced_block():
    response = "Here is the code:\n```python\ndef foo():\n    pass\n```"
    assert extract_code(response) == "def foo():\n    pass\n"


def test_extract_code_plain_fence():
    response = "```\nx = 1\n```"
    assert extract_code(response) == "x = 1\n"


def test_extract_code_no_block():
    assert extract_code("No code here") is None


def test_build_messages_docstrings():
    task = {"task": "docstrings", "sensitivity": "normal"}
    msgs = build_messages(task, "def foo(): pass")
    assert msgs[0]["role"] == "system"
    assert msgs[1]["role"] == "user"
    assert "docstring" in msgs[1]["content"].lower()
    assert "def foo(): pass" in msgs[1]["content"]


def test_build_messages_includes_file_content():
    task = {"task": "docstrings"}
    msgs = build_messages(task, "my_content")
    assert "my_content" in msgs[1]["content"]


def test_build_messages_empty_file():
    task = {"task": "docstrings"}
    msgs = build_messages(task, "")
    assert len(msgs) == 2


# ---------------------------------------------------------------------------
# (b) patches.py — make, load, discard, apply
# ---------------------------------------------------------------------------

def test_make_patch_creates_diff_file(tmp_path):
    source = tmp_path / "target.py"
    patch_path = make_patch("run001", source, "def foo(): pass\n", VALID_PY, tmp_path)
    assert patch_path.exists()
    assert patch_path.suffix == ".diff"


def test_patch_is_unified_diff(tmp_path):
    source = tmp_path / "target.py"
    make_patch("run002", source, "old\n", "new\n", tmp_path)
    diff = load_patch("run002", tmp_path)
    assert "--- a/target.py" in diff
    assert "+++ b/target.py" in diff
    assert "-old" in diff
    assert "+new" in diff


def test_load_patch_raises_for_missing_run(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_patch("nonexistent", tmp_path)


def test_discard_removes_all_run_files(tmp_path):
    source = tmp_path / "target.py"
    make_patch("run003", source, "old\n", "new\n", tmp_path)
    discard_patch("run003", tmp_path)
    assert not list((tmp_path / "patches").glob("run003*"))


def test_apply_writes_patched_content(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("old\n")
    make_patch("run004", source, "old\n", "new\n", tmp_path)
    apply_patch("run004", source, tmp_path)
    assert source.read_text() == "new\n"


# ---------------------------------------------------------------------------
# (c) validate.py — allow-list enforcement and command execution
# ---------------------------------------------------------------------------

def test_validate_allows_listed_command(tmp_path):
    good = tmp_path / "ok.py"
    good.write_text("x = 1\n")
    passed, _ = validate_commands(
        [f"python -m py_compile {good}"],
        ["python -m py_compile"],
    )
    assert passed


def test_validate_refuses_unlisted_command():
    passed, output = validate_commands(
        ["rm -rf /tmp/test"],
        ["python -m py_compile"],
    )
    assert not passed
    assert "not in allow-list" in output


def test_validate_prefix_must_be_exact():
    # "python -m py_compileX" should NOT match "python -m py_compile"
    passed, output = validate_commands(
        ["python -m py_compileX /tmp/x.py"],
        ["python -m py_compile"],
    )
    assert not passed
    assert "not in allow-list" in output


def test_validate_fails_on_syntax_error(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("def foo(:\n    pass\n")
    passed, output = validate_commands(
        [f"python -m py_compile {bad}"],
        ["python -m py_compile"],
    )
    assert not passed


# ---------------------------------------------------------------------------
# (d) runner.py — run_task orchestration
# ---------------------------------------------------------------------------

def test_run_task_ok(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("def foo(): pass\n")

    task = {
        "task": "docstrings",
        "files": [str(source)],
        "sensitivity": "normal",
        "validate": [f"python -m py_compile {source}"],
    }
    tracker = fresh_tracker(tmp_path)

    with patch("fw.runner.ApiClient") as MockClient:
        MockClient.return_value.chat = _mock_chat(f"```python\n{VALID_PY}```")
        result = run_task(task, PROVIDERS, tracker, state_dir=tmp_path)

    assert result.status == "ok", result.error
    assert result.provider == "local_ollama"
    assert (tmp_path / "patches" / f"{result.run_id}.diff").exists()


def test_run_task_does_not_modify_original(tmp_path):
    source = tmp_path / "target.py"
    original = "def foo(): pass\n"
    source.write_text(original)

    task = {
        "task": "docstrings",
        "files": [str(source)],
        "sensitivity": "normal",
    }
    tracker = fresh_tracker(tmp_path)

    with patch("fw.runner.ApiClient") as MockClient:
        MockClient.return_value.chat = _mock_chat(f"```python\n{VALID_PY}```")
        run_task(task, PROVIDERS, tracker, state_dir=tmp_path)

    assert source.read_text() == original


def test_run_task_validation_failure_returns_failed(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("def foo(): pass\n")

    task = {
        "task": "docstrings",
        "files": [str(source)],
        "sensitivity": "normal",
        "validate": [f"python -m py_compile {source}"],
    }
    tracker = fresh_tracker(tmp_path)

    with patch("fw.runner.ApiClient") as MockClient:
        MockClient.return_value.chat = _mock_chat(f"```python\n{INVALID_PY}```")
        result = run_task(task, PROVIDERS, tracker, state_dir=tmp_path)

    assert result.status == "failed"


def test_run_task_validation_failure_no_diff(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("def foo(): pass\n")

    task = {
        "task": "docstrings",
        "files": [str(source)],
        "sensitivity": "normal",
        "validate": [f"python -m py_compile {source}"],
    }
    tracker = fresh_tracker(tmp_path)

    with patch("fw.runner.ApiClient") as MockClient:
        MockClient.return_value.chat = _mock_chat(f"```python\n{INVALID_PY}```")
        result = run_task(task, PROVIDERS, tracker, state_dir=tmp_path)

    patches_dir = tmp_path / "patches"
    diffs = list(patches_dir.glob(f"{result.run_id}*.diff")) if patches_dir.exists() else []
    assert diffs == [], f"Unexpected diff files: {diffs}"


def test_run_task_original_unchanged_after_failure(tmp_path):
    source = tmp_path / "target.py"
    original = "def foo(): pass\n"
    source.write_text(original)

    task = {
        "task": "docstrings",
        "files": [str(source)],
        "sensitivity": "normal",
        "validate": [f"python -m py_compile {source}"],
    }
    tracker = fresh_tracker(tmp_path)

    with patch("fw.runner.ApiClient") as MockClient:
        MockClient.return_value.chat = _mock_chat(f"```python\n{INVALID_PY}```")
        run_task(task, PROVIDERS, tracker, state_dir=tmp_path)

    assert source.read_text() == original


def test_run_task_secret_in_instructions_refused(tmp_path):
    tracker = fresh_tracker(tmp_path)
    secret = "sk-" + "A" * 48
    task = {
        "task": "docstrings",
        "sensitivity": "normal",
        "instructions": f"here is my key: {secret}",
    }
    result = run_task(task, PROVIDERS, tracker, state_dir=tmp_path)
    assert result.status == "refused"
    assert secret not in result.error


def test_run_task_saves_run_record(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("def foo(): pass\n")

    task = {"task": "docstrings", "files": [str(source)], "sensitivity": "normal"}
    tracker = fresh_tracker(tmp_path)

    with patch("fw.runner.ApiClient") as MockClient:
        MockClient.return_value.chat = _mock_chat(f"```python\n{VALID_PY}```")
        result = run_task(task, PROVIDERS, tracker, state_dir=tmp_path)

    run_file = tmp_path / "runs" / f"{result.run_id}.json"
    assert run_file.exists()


# ---------------------------------------------------------------------------
# (e) fw review CLI
# ---------------------------------------------------------------------------

def test_fw_review_prints_diff(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("old\n")
    make_patch("reviewtest", source, "old\n", "new\n", tmp_path)

    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "review", "reviewtest",
         "--state-dir", str(tmp_path)],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert r.returncode == 0, r.stderr
    assert "--- a/target.py" in r.stdout
    assert "+++ b/target.py" in r.stdout


def test_fw_review_missing_run_exits_nonzero(tmp_path):
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "review", "doesnotexist",
         "--state-dir", str(tmp_path)],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert r.returncode != 0
