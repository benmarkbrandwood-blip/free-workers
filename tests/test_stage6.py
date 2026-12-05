"""
Stage 6 acceptance tests — CLI agent routing and invocation.

All tests are unit tests (no actual CLI tools needed).
subprocess.run is mocked to return controlled responses.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from fw.cli_runner import CliError, messages_to_prompt, run_cli
from fw.quota import QuotaTracker
from fw.router import pick_providers
from fw.runner import run_task

ROOT = Path(__file__).parent.parent

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

VALID_PY = 'def foo(x: int) -> int:\n    """Return x.\"\"\"\n    return x\n'

CLI_ONLY = {
    "kiro_cli": {
        "kind": "cli",
        "command": "kiro-cli",
        "binary_path": "/usr/local/bin/kiro-cli",
        "enabled": True,
        "trains_on_data": False,
        "max_privacy": "P2",
        "rpd": 50, "rpm": 0,
        "subprocess_flags": ["chat", "--no-interactive", "--output-format", "plain"],
        "name": "kiro_cli",
        "billing": "none",
    }
}

PROVIDERS_WITH_CLI = {
    "local_ollama": {
        "kind": "api", "enabled": True,
        "max_privacy": "P0", "rpd": 0, "rpm": 0,
        "trains_on_data": False,
        "base_url": "http://localhost:11434/v1",
        "model": "llama3.1:8b",
        "api_key_env": "",
        "name": "local_ollama",
    },
    **CLI_ONLY,
}


def fresh_tracker(tmp_path: Path) -> QuotaTracker:
    return QuotaTracker(tmp_path / "usage.db")


def _mock_process(stdout: str = "", returncode: int = 0) -> MagicMock:
    p = MagicMock()
    p.stdout = stdout
    p.stderr = ""
    p.returncode = returncode
    return p


# ---------------------------------------------------------------------------
# (a) messages_to_prompt
# ---------------------------------------------------------------------------

def test_messages_to_prompt_system_and_user():
    msgs = [
        {"role": "system", "content": "Be a good assistant."},
        {"role": "user", "content": "Do the thing."},
    ]
    prompt = messages_to_prompt(msgs)
    assert "Be a good assistant." in prompt
    assert "Do the thing." in prompt


def test_messages_to_prompt_user_only():
    msgs = [{"role": "user", "content": "Just this."}]
    assert messages_to_prompt(msgs) == "Just this."


# ---------------------------------------------------------------------------
# (b) run_cli — command construction
# ---------------------------------------------------------------------------

def test_run_cli_no_prompt_flag_appends_prompt():
    """Kiro-style: prompt appended at end."""
    cfg = {
        "command": "kiro-cli",
        "subprocess_flags": ["chat", "--no-interactive"],
        "name": "kiro_cli",
        "model": "unknown",
    }
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = _mock_process("```python\npass\n```")
        run_cli([{"role": "user", "content": "hi"}], cfg)
        cmd = mock_run.call_args[0][0]

    assert cmd[0] == "kiro-cli"
    assert cmd[-1] == "hi"
    assert "chat" in cmd
    assert "--no-interactive" in cmd


def test_run_cli_prompt_flag_inserts_before_flags():
    """Copilot-style: command -p PROMPT flags."""
    cfg = {
        "command": "copilot",
        "prompt_flag": "-p",
        "subprocess_flags": ["-s"],
        "name": "copilot_cli",
        "model": "unknown",
    }
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = _mock_process("```python\npass\n```")
        run_cli([{"role": "user", "content": "do it"}], cfg)
        cmd = mock_run.call_args[0][0]

    assert cmd[0] == "copilot"
    assert cmd[1] == "-p"
    assert cmd[2] == "do it"
    assert "-s" in cmd


def test_run_cli_subcommand_before_prompt():
    """Codex-style: command subcommand -p PROMPT."""
    cfg = {
        "command": "codex",
        "subcommand": "exec",
        "prompt_flag": "-p",
        "subprocess_flags": [],
        "name": "codex_cli",
        "model": "unknown",
    }
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = _mock_process("```python\npass\n```")
        run_cli([{"role": "user", "content": "do it"}], cfg)
        cmd = mock_run.call_args[0][0]

    assert cmd == ["codex", "exec", "-p", "do it"]


def test_run_cli_uses_devnull_stdin():
    cfg = {
        "command": "kiro-cli",
        "subprocess_flags": ["chat"],
        "name": "kiro_cli",
        "model": "unknown",
    }
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = _mock_process("done")
        run_cli([{"role": "user", "content": "hi"}], cfg)
        kwargs = mock_run.call_args[1]

    assert kwargs.get("stdin") == subprocess.DEVNULL


def test_run_cli_raises_on_nonzero():
    cfg = {
        "command": "kiro-cli",
        "subprocess_flags": [],
        "name": "kiro_cli",
        "model": "unknown",
    }
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = _mock_process(returncode=1)
        with pytest.raises(CliError):
            run_cli([{"role": "user", "content": "hi"}], cfg)


def test_run_cli_raises_on_timeout():
    cfg = {
        "command": "kiro-cli",
        "subprocess_flags": [],
        "name": "kiro_cli",
        "model": "unknown",
    }
    with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("kiro-cli", 10)):
        with pytest.raises(CliError, match="timed out"):
            run_cli([{"role": "user", "content": "hi"}], cfg, timeout=10)


# ---------------------------------------------------------------------------
# (c) router — CLI inclusion/exclusion
# ---------------------------------------------------------------------------

def test_router_excludes_cli_without_allow_scarce(tmp_path):
    tracker = fresh_tracker(tmp_path)
    task = {"task": "docstrings", "sensitivity": "normal"}
    result = pick_providers(task, PROVIDERS_WITH_CLI, tracker)
    assert "kiro_cli" not in result


def test_router_includes_cli_with_allow_scarce(tmp_path):
    tracker = fresh_tracker(tmp_path)
    task = {"task": "docstrings", "sensitivity": "normal", "allow_scarce": True}
    result = pick_providers(task, PROVIDERS_WITH_CLI, tracker)
    assert "kiro_cli" in result


# ---------------------------------------------------------------------------
# (d) runner — CLI path
# ---------------------------------------------------------------------------

def test_run_task_cli_ok(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("def foo(): pass\n")

    task = {
        "task": "docstrings",
        "files": [str(source)],
        "sensitivity": "normal",
        "allow_scarce": True,
    }
    tracker = fresh_tracker(tmp_path)

    with patch("subprocess.run") as mock_run:
        mock_run.return_value = _mock_process(f"```python\n{VALID_PY}```")
        result = run_task(task, CLI_ONLY, tracker, state_dir=tmp_path)

    assert result.status == "ok"
    assert result.provider == "kiro_cli"


def test_run_task_cli_does_not_modify_original(tmp_path):
    source = tmp_path / "target.py"
    original = "def foo(): pass\n"
    source.write_text(original)

    task = {
        "task": "docstrings",
        "files": [str(source)],
        "sensitivity": "normal",
        "allow_scarce": True,
    }
    tracker = fresh_tracker(tmp_path)

    with patch("subprocess.run") as mock_run:
        mock_run.return_value = _mock_process(f"```python\n{VALID_PY}```")
        run_task(task, CLI_ONLY, tracker, state_dir=tmp_path)

    assert source.read_text() == original


def test_run_task_cli_saves_diff(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("def foo(): pass\n")

    task = {
        "task": "docstrings",
        "files": [str(source)],
        "sensitivity": "normal",
        "allow_scarce": True,
    }
    tracker = fresh_tracker(tmp_path)

    with patch("subprocess.run") as mock_run:
        mock_run.return_value = _mock_process(f"```python\n{VALID_PY}```")
        result = run_task(task, CLI_ONLY, tracker, state_dir=tmp_path)

    assert result.status == "ok"
    assert (tmp_path / "patches" / f"{result.run_id}.diff").exists()


def test_run_task_cli_failed_no_diff(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("def foo(): pass\n")

    task = {
        "task": "docstrings",
        "files": [str(source)],
        "sensitivity": "normal",
        "allow_scarce": True,
    }
    tracker = fresh_tracker(tmp_path)

    with patch("subprocess.run") as mock_run:
        mock_run.return_value = _mock_process(returncode=1)
        result = run_task(task, CLI_ONLY, tracker, state_dir=tmp_path)

    assert result.status == "failed"
    patches_dir = tmp_path / "patches"
    diffs = list(patches_dir.glob(f"{result.run_id}*.diff")) if patches_dir.exists() else []
    assert diffs == []
