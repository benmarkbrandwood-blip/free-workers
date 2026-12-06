"""
Stage 4 acceptance tests — router and secret scanner.

All tests are unit tests (no external services needed).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from fw.quota import QuotaTracker
from fw.router import SecretDetectedError, pick_providers
from fw.secrets_scan import find_secrets

# ---------------------------------------------------------------------------
# Minimal provider configs for router tests
# ---------------------------------------------------------------------------

LOCAL = {
    "local_ollama": {
        "kind": "api", "enabled": True,
        "max_privacy": "P0", "rpd": 0, "rpm": 0,
        "trains_on_data": False,
    }
}

ALL_PROVIDERS = {
    "local_ollama": {
        "kind": "api", "enabled": True,
        "max_privacy": "P0", "rpd": 0, "rpm": 0,
        "trains_on_data": False,
    },
    "groq": {
        "kind": "api", "enabled": True,
        "max_privacy": "P1", "rpd": 1000, "rpm": 30,
        "trains_on_data": False,
    },
    "openrouter_free": {
        "kind": "api", "enabled": True,
        "max_privacy": "P1", "rpd": 50, "rpm": 20,
        "trains_on_data": "unclear",
    },
    "kiro_cli": {
        "kind": "cli", "enabled": True,
        "max_privacy": "P1", "rpd": 50, "rpm": 0,
        "trains_on_data": True,
    },
    "gemini_free": {
        "kind": "api", "enabled": False,
        "max_privacy": "P2", "rpd": 100, "rpm": 0,
        "trains_on_data": True,
    },
}


def fresh_tracker(tmp_path: Path) -> QuotaTracker:
    return QuotaTracker(tmp_path / "usage.db")


# ---------------------------------------------------------------------------
# (a) Private task routes to local_ollama only
# ---------------------------------------------------------------------------

def test_private_task_routes_local_only(tmp_path):
    tracker = fresh_tracker(tmp_path)
    task = {"sensitivity": "private", "instructions": "summarise this document"}
    result = pick_providers(task, ALL_PROVIDERS, tracker)
    assert result == ["local_ollama"], f"Expected only local_ollama, got {result}"


def test_sensitive_task_routes_local_only(tmp_path):
    tracker = fresh_tracker(tmp_path)
    task = {"sensitivity": "sensitive", "instructions": "help"}
    result = pick_providers(task, ALL_PROVIDERS, tracker)
    assert result == ["local_ollama"]


def test_p0_task_routes_local_only(tmp_path):
    tracker = fresh_tracker(tmp_path)
    result = pick_providers({"sensitivity": "P0"}, ALL_PROVIDERS, tracker)
    assert result == ["local_ollama"]


# ---------------------------------------------------------------------------
# (b) Normal task with unclear-training provider is included
# ---------------------------------------------------------------------------

def test_normal_task_includes_unclear_training_provider(tmp_path, caplog):
    import logging
    tracker = fresh_tracker(tmp_path)
    task = {"sensitivity": "normal", "instructions": "add docstrings"}

    with caplog.at_level(logging.INFO, logger="fw.router"):
        result = pick_providers(task, ALL_PROVIDERS, tracker)

    # openrouter_free has trains_on_data="unclear" — must be in result
    assert "openrouter_free" in result
    # groq (trains_on_data=False) must also be there
    assert "groq" in result
    # CLI providers now included by default
    assert "kiro_cli" in result
    # Disabled providers excluded
    assert "gemini_free" not in result


def test_normal_task_includes_local(tmp_path):
    tracker = fresh_tracker(tmp_path)
    result = pick_providers({"sensitivity": "normal"}, ALL_PROVIDERS, tracker)
    assert "local_ollama" in result


# ---------------------------------------------------------------------------
# (c) Secret in instructions → refused before any network call
# ---------------------------------------------------------------------------

def test_secret_in_instructions_raises(tmp_path):
    tracker = fresh_tracker(tmp_path)
    # 48-char alphanumeric string prefixed with sk- matches generic_prefixed_key
    secret = "sk-" + "A" * 48
    task = {"sensitivity": "normal", "instructions": f"here is my key: {secret}"}
    with pytest.raises(SecretDetectedError) as exc_info:
        pick_providers(task, ALL_PROVIDERS, tracker)
    msg = str(exc_info.value)
    assert "secret pattern detected" in msg
    # Must NOT contain the actual secret value
    assert secret not in msg


def test_secret_in_files_raises(tmp_path):
    tracker = fresh_tracker(tmp_path)
    secret = "sk-" + "B" * 48
    task = {"sensitivity": "normal", "files": [f"/path/to/{secret}.py"]}
    with pytest.raises(SecretDetectedError):
        pick_providers(task, ALL_PROVIDERS, tracker)


def test_clean_task_does_not_raise(tmp_path):
    tracker = fresh_tracker(tmp_path)
    task = {"sensitivity": "normal", "instructions": "add type hints to this function"}
    result = pick_providers(task, ALL_PROVIDERS, tracker)
    assert isinstance(result, list)


# ---------------------------------------------------------------------------
# (d) All providers over quota → routes to local_ollama (unlimited)
# ---------------------------------------------------------------------------

def test_routes_to_local_when_others_exhausted(tmp_path):
    tracker = fresh_tracker(tmp_path)
    # Exhaust groq, openrouter_free, and kiro_cli by recording up to their effective limits.
    groq_effective = 900   # floor(1000 * 0.9)
    for _ in range(groq_effective):
        tracker.record("groq")
    openrouter_effective = 45  # floor(50 * 0.9)
    for _ in range(openrouter_effective):
        tracker.record("openrouter_free")
    kiro_effective = 45  # floor(50 * 0.9)
    for _ in range(kiro_effective):
        tracker.record("kiro_cli")

    task = {"sensitivity": "normal", "instructions": "rename variable x to index"}
    result = pick_providers(task, ALL_PROVIDERS, tracker)
    # Only local_ollama should remain (it has no daily limit).
    assert result == ["local_ollama"], f"Expected only local_ollama, got {result}"


# ---------------------------------------------------------------------------
# prefer list ordering
# ---------------------------------------------------------------------------

def test_prefer_list_moves_provider_first(tmp_path):
    tracker = fresh_tracker(tmp_path)
    task = {
        "sensitivity": "normal",
        "instructions": "summarise",
        "prefer": ["openrouter_free", "groq"],
    }
    result = pick_providers(task, ALL_PROVIDERS, tracker)
    # openrouter_free should come before groq
    assert result.index("openrouter_free") < result.index("groq")


# ---------------------------------------------------------------------------
# Secret scanner unit tests
# ---------------------------------------------------------------------------

def test_find_secrets_clean():
    assert find_secrets("add a docstring to this function") == []


def test_find_secrets_generic_key():
    text = "my key is sk-" + "x" * 48
    matches = find_secrets(text)
    assert "generic_prefixed_key" in matches


def test_find_secrets_aws_key():
    matches = find_secrets("AKIAIOSFODNN7EXAMPLE is an example key")
    assert "aws_access_key_id" in matches


def test_find_secrets_private_key_header():
    matches = find_secrets("-----BEGIN RSA PRIVATE KEY-----")
    assert "private_key_header" in matches


def test_find_secrets_github_token():
    matches = find_secrets("ghp_" + "a" * 36 + " is a classic PAT")
    assert "github_token" in matches


def test_find_secrets_bearer():
    matches = find_secrets("Authorization: bearer " + "a" * 30)
    assert "bearer_token" in matches


def test_find_secrets_returns_name_not_value():
    secret = "sk-" + "Z" * 48
    matches = find_secrets(f"key={secret}")
    # The match list contains rule names, not the secret itself.
    assert secret not in matches
    assert all(isinstance(m, str) and len(m) < 50 for m in matches)
