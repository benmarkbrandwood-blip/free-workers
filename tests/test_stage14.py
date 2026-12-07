"""
Stage 14 acceptance tests — evaluation plan pre-flight fixes.

F7: "only" field pins exactly one provider, no fallback.
F4: file contents scanned for secrets before any provider call.
F5: CLI agents run in a throwaway temp directory (not the repo root).
F2: summarise/alternatives produce text output, not a code block.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from fw.api_client import ChatResult
from fw.cli_runner import run_cli
from fw.quota import QuotaTracker
from fw.router import pick_providers
from fw.runner import run_task
from fw.tasks import get_output_kind


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def fresh_tracker(tmp_path: Path) -> QuotaTracker:
    return QuotaTracker(tmp_path / "usage.db")


ALL_PROVIDERS = {
    "local_ollama": {
        "kind": "api", "enabled": True,
        "max_privacy": "P0", "rpd": 0, "rpm": 0,
        "trains_on_data": False,
    },
    "groq": {
        "kind": "api", "enabled": True,
        "max_privacy": "P2", "rpd": 1000, "rpm": 30,
        "trains_on_data": False,
        "base_url": "https://api.groq.com/openai/v1",
        "model": "openai/gpt-oss-120b",
        "api_key_env": "GROQ_API_KEY",
    },
    "cloudflare": {
        "kind": "api", "enabled": True,
        "max_privacy": "P2", "rpd": 0, "rpm": 0,
        "trains_on_data": False,
        "base_url": "https://api.cloudflare.com/v1",
        "model": "llama-3.3-70b",
        "api_key_env": "CLOUDFLARE_API_KEY",
    },
}

API_ONLY = {
    "groq": {
        "kind": "api", "enabled": True,
        "max_privacy": "P2", "rpd": 1000, "rpm": 30,
        "trains_on_data": False,
        "base_url": "https://api.groq.com/openai/v1",
        "model": "openai/gpt-oss-120b",
        "api_key_env": "GROQ_API_KEY",
        "name": "groq",
    },
}

CLI_ONLY = {
    "kiro_cli": {
        "kind": "cli",
        "command": "kiro-cli",
        "binary_path": "/usr/local/bin/kiro-cli",
        "enabled": True,
        "trains_on_data": False,
        "max_privacy": "P2",
        "rpd": 50, "rpm": 0,
        "subprocess_flags": ["chat", "--no-interactive"],
        "name": "kiro_cli",
        "billing": "none",
    }
}


def _mock_process(stdout: str = "", returncode: int = 0) -> MagicMock:
    p = MagicMock()
    p.stdout = stdout
    p.stderr = ""
    p.returncode = returncode
    return p


# ---------------------------------------------------------------------------
# F7: "only" field
# ---------------------------------------------------------------------------

def test_only_pins_to_named_provider(tmp_path):
    tracker = fresh_tracker(tmp_path)
    task = {"sensitivity": "normal", "instructions": "rename", "only": "groq"}
    result = pick_providers(task, ALL_PROVIDERS, tracker)
    assert result == ["groq"]


def test_only_excludes_all_other_providers(tmp_path):
    tracker = fresh_tracker(tmp_path)
    task = {"sensitivity": "normal", "instructions": "rename", "only": "groq"}
    result = pick_providers(task, ALL_PROVIDERS, tracker)
    assert "cloudflare" not in result
    assert "local_ollama" not in result


def test_only_returns_empty_when_provider_over_quota(tmp_path):
    tracker = fresh_tracker(tmp_path)
    for _ in range(900):  # exhaust the 90% effective limit
        tracker.record("groq")
    task = {"sensitivity": "normal", "instructions": "rename", "only": "groq"}
    result = pick_providers(task, ALL_PROVIDERS, tracker)
    assert result == []


def test_only_returns_empty_when_provider_does_not_exist(tmp_path):
    tracker = fresh_tracker(tmp_path)
    task = {"sensitivity": "normal", "only": "nonexistent_provider"}
    result = pick_providers(task, ALL_PROVIDERS, tracker)
    assert result == []


def test_only_returns_empty_when_provider_disabled(tmp_path):
    tracker = fresh_tracker(tmp_path)
    providers = {
        "groq": {**ALL_PROVIDERS["groq"], "enabled": False},
    }
    task = {"sensitivity": "normal", "only": "groq"}
    result = pick_providers(task, providers, tracker)
    assert result == []


def test_only_ignores_prefer_list(tmp_path):
    """When 'only' is set, prefer is irrelevant — only the named provider is returned."""
    tracker = fresh_tracker(tmp_path)
    task = {
        "sensitivity": "normal",
        "prefer": ["cloudflare"],
        "only": "groq",
    }
    result = pick_providers(task, ALL_PROVIDERS, tracker)
    assert result == ["groq"]


# ---------------------------------------------------------------------------
# F4: secret scan on file contents
# ---------------------------------------------------------------------------

def test_run_task_refuses_file_containing_secret(tmp_path):
    secret_file = tmp_path / "config.py"
    secret = "sk-" + "A" * 48
    secret_file.write_text(f"API_KEY = '{secret}'\n")

    task = {"task": "docstrings", "files": [str(secret_file)], "sensitivity": "normal"}
    tracker = fresh_tracker(tmp_path)
    result = run_task(task, API_ONLY, tracker, state_dir=tmp_path)

    assert result.status == "refused"
    assert "file" in result.error.lower()
    # Error message must NOT contain the secret value
    assert secret not in result.error


def test_run_task_allows_clean_file(tmp_path):
    clean_file = tmp_path / "utils.py"
    clean_file.write_text("def add(a, b):\n    return a + b\n")

    task = {"task": "docstrings", "files": [str(clean_file)], "sensitivity": "normal"}
    tracker = fresh_tracker(tmp_path)

    with patch("fw.api_client.ApiClient.chat") as mock_chat:
        mock_chat.return_value = ChatResult(
            text='```python\ndef add(a, b):\n    """Add two numbers."""\n    return a + b\n```',
            tokens_in=10, tokens_out=20, model="test", provider="groq",
        )
        result = run_task(task, API_ONLY, tracker, state_dir=tmp_path)

    assert result.status == "ok"


def test_run_task_secret_in_content_refuses_before_network_call(tmp_path):
    """No API call should be made when the file contains a secret."""
    secret_file = tmp_path / "creds.py"
    secret = "sk-" + "B" * 48
    secret_file.write_text(f"TOKEN = '{secret}'\n")

    task = {"task": "docstrings", "files": [str(secret_file)], "sensitivity": "normal"}
    tracker = fresh_tracker(tmp_path)

    with patch("fw.api_client.ApiClient.chat") as mock_chat:
        result = run_task(task, API_ONLY, tracker, state_dir=tmp_path)

    assert result.status == "refused"
    mock_chat.assert_not_called()


# ---------------------------------------------------------------------------
# F5: CLI cwd isolation
# ---------------------------------------------------------------------------

def test_run_cli_sets_cwd_kwarg():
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

    assert "cwd" in kwargs
    assert kwargs["cwd"] is not None


def test_run_cli_cwd_is_not_repo_root():
    import os
    repo_root = str(Path(__file__).parent.parent.resolve())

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

    cwd = str(kwargs["cwd"])
    assert not cwd.startswith(repo_root), f"cwd {cwd!r} is inside repo root {repo_root!r}"


def test_run_cli_cwd_does_not_break_prompt_construction():
    """Adding cwd must not change the command argument list."""
    cfg = {
        "command": "kiro-cli",
        "subprocess_flags": ["chat", "--no-interactive"],
        "name": "kiro_cli",
        "model": "unknown",
    }
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = _mock_process("```python\npass\n```")
        run_cli([{"role": "user", "content": "do it"}], cfg)
        cmd = mock_run.call_args[0][0]

    assert cmd[0] == "kiro-cli"
    assert cmd[-1] == "do it"


# ---------------------------------------------------------------------------
# F2: output_kind — text templates
# ---------------------------------------------------------------------------

def test_get_output_kind_code_templates():
    assert get_output_kind("docstrings") == "code"
    assert get_output_kind("rename") == "code"
    assert get_output_kind("tests_draft") == "code"


def test_get_output_kind_text_templates():
    assert get_output_kind("summarise") == "text"
    assert get_output_kind("alternatives") == "text"


def test_get_output_kind_unknown_defaults_to_code():
    assert get_output_kind("not_a_known_template") == "code"
    assert get_output_kind("") == "code"


def test_summarise_task_returns_ok_with_output_path(tmp_path):
    task = {
        "task": "summarise",
        "max_words": "50",
        "files": [],
        "sensitivity": "normal",
    }
    tracker = fresh_tracker(tmp_path)

    with patch("fw.api_client.ApiClient.chat") as mock_chat:
        mock_chat.return_value = ChatResult(
            text="A concise summary of the input.",
            tokens_in=10, tokens_out=10,
            model="test", provider="groq",
        )
        result = run_task(task, API_ONLY, tracker, state_dir=tmp_path)

    assert result.status == "ok"
    assert result.output_path is not None
    assert result.patch_path is None


def test_summarise_task_saves_output_file(tmp_path):
    task = {
        "task": "summarise",
        "max_words": "50",
        "files": [],
        "sensitivity": "normal",
    }
    tracker = fresh_tracker(tmp_path)

    with patch("fw.api_client.ApiClient.chat") as mock_chat:
        mock_chat.return_value = ChatResult(
            text="A concise summary.",
            tokens_in=10, tokens_out=10,
            model="test", provider="groq",
        )
        result = run_task(task, API_ONLY, tracker, state_dir=tmp_path)

    output_file = Path(result.output_path)
    assert output_file.exists()
    assert "summary" in output_file.read_text().lower()


def test_alternatives_task_returns_ok_with_output_path(tmp_path):
    task = {
        "task": "alternatives",
        "description": "a function that clamps a value",
        "files": [],
        "sensitivity": "normal",
    }
    tracker = fresh_tracker(tmp_path)

    with patch("fw.api_client.ApiClient.chat") as mock_chat:
        mock_chat.return_value = ChatResult(
            text="1. clip\n2. bound\n3. constrain",
            tokens_in=10, tokens_out=10,
            model="test", provider="groq",
        )
        result = run_task(task, API_ONLY, tracker, state_dir=tmp_path)

    assert result.status == "ok"
    assert result.output_path is not None
    assert result.patch_path is None


def test_code_task_still_returns_patch_path(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("def foo(): pass\n")

    task = {"task": "docstrings", "files": [str(source)], "sensitivity": "normal"}
    tracker = fresh_tracker(tmp_path)

    with patch("fw.api_client.ApiClient.chat") as mock_chat:
        mock_chat.return_value = ChatResult(
            text='```python\ndef foo():\n    """Do nothing."""\n    pass\n```',
            tokens_in=10, tokens_out=20, model="test", provider="groq",
        )
        result = run_task(task, API_ONLY, tracker, state_dir=tmp_path)

    assert result.status == "ok"
    assert result.patch_path is not None
    assert result.output_path is None


def test_cli_summarise_task_saves_text_output(tmp_path):
    task = {
        "task": "summarise",
        "max_words": "50",
        "files": [],
        "sensitivity": "normal",
    }
    tracker = fresh_tracker(tmp_path)

    with patch("subprocess.run") as mock_run:
        mock_run.return_value = _mock_process("A short summary from CLI.")
        result = run_task(task, CLI_ONLY, tracker, state_dir=tmp_path)

    assert result.status == "ok"
    assert result.output_path is not None
    output = Path(result.output_path)
    assert output.exists()
    assert "summary" in output.read_text().lower()
