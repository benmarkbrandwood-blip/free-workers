"""
Stage 10 acceptance tests — circuit breaker (HealthTracker integration).

HealthTracker unit tests + runner integration: ban on AuthError/ModelError,
cooldown on QuotaError/ConnectionError/ProviderError, skip unhealthy providers.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from fw.api_client import AuthError, ConnectionError, ModelError, ProviderError, QuotaError
from fw.health import HealthTracker
from fw.quota import QuotaTracker
from fw.runner import run_task

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

VALID_PY = 'def foo(x: int) -> int:\n    """Return x.\"\"\"\n    return x\n'
MOCK_RESPONSE = f"```python\n{VALID_PY}```"

_API_CFG = {
    "kind": "api",
    "enabled": True,
    "max_privacy": "P2",
    "trains_on_data": False,
    "billing": "none",
    "rpd": 1000,
    "rpm": 30,
    "base_url": "https://api.groq.com/openai/v1",
    "model": "llama-3.1-8b-instant",
    "api_key_env": "GROQ_API_KEY",
    "name": "groq",
}

ONE_PROVIDER = {"groq": _API_CFG}

TWO_PROVIDERS = {
    "groq": _API_CFG,
    "openrouter_free": {
        "kind": "api",
        "enabled": True,
        "max_privacy": "P2",
        "trains_on_data": True,
        "billing": "none",
        "rpd": 50,
        "rpm": 20,
        "base_url": "https://openrouter.ai/api/v1",
        "model": "meta-llama/llama-3.1-8b-instruct:free",
        "api_key_env": "OPENROUTER_API_KEY",
        "name": "openrouter_free",
    },
}


def fresh_tracker(tmp_path: Path) -> QuotaTracker:
    return QuotaTracker(tmp_path / "usage.db")


def _mock_chat_result(text: str = MOCK_RESPONSE) -> MagicMock:
    r = MagicMock()
    r.text = text
    r.tokens_in = 100
    r.tokens_out = 50
    r.finish_reason = "stop"
    return r


# ---------------------------------------------------------------------------
# (a) HealthTracker unit tests
# ---------------------------------------------------------------------------

def test_health_unknown_provider_is_available():
    h = HealthTracker()
    ok, reason = h.is_available("some_provider")
    assert ok is True
    assert reason == ""


def test_health_mark_banned():
    h = HealthTracker()
    h.mark_banned("groq", "401 Unauthorized")
    ok, reason = h.is_available("groq")
    assert ok is False
    assert "banned" in reason
    assert "401 Unauthorized" in reason


def test_health_mark_cooldown():
    t = 1000.0
    h = HealthTracker(_now=lambda: t)
    h.mark_cooldown("groq", seconds=60)
    ok, reason = h.is_available("groq")
    assert ok is False
    assert "cooldown" in reason


def test_health_cooldown_expires():
    t = [1000.0]
    h = HealthTracker(_now=lambda: t[0])
    h.mark_cooldown("groq", seconds=60)
    t[0] += 61  # advance past cooldown
    ok, reason = h.is_available("groq")
    assert ok is True
    assert reason == ""


def test_health_reset_clears_ban():
    h = HealthTracker()
    h.mark_banned("groq", "banned!")
    h.reset("groq")
    ok, _ = h.is_available("groq")
    assert ok is True


def test_health_reset_clears_cooldown():
    t = [1000.0]
    h = HealthTracker(_now=lambda: t[0])
    h.mark_cooldown("groq", seconds=3600)
    h.reset("groq")
    ok, _ = h.is_available("groq")
    assert ok is True


def test_health_default_cooldown_duration():
    t = [1000.0]
    h = HealthTracker(_now=lambda: t[0])
    h.mark_cooldown("groq")  # use DEFAULT_COOLDOWN (60s)
    t[0] += 59
    ok, _ = h.is_available("groq")
    assert ok is False
    t[0] += 2  # past expiry
    ok, _ = h.is_available("groq")
    assert ok is True


# ---------------------------------------------------------------------------
# (b) Runner integration: health state updated on API errors
# ---------------------------------------------------------------------------

def test_runner_marks_banned_on_auth_error(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("def foo(): pass\n")
    task = {"task": "docstrings", "files": [str(source)], "sensitivity": "normal"}
    tracker = fresh_tracker(tmp_path)
    health = HealthTracker()

    with patch("fw.api_client.ApiClient.chat", side_effect=AuthError("401")):
        run_task(task, ONE_PROVIDER, tracker, state_dir=tmp_path, health=health)

    ok, reason = health.is_available("groq")
    assert ok is False
    assert "banned" in reason


def test_runner_marks_banned_on_model_error(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("def foo(): pass\n")
    task = {"task": "docstrings", "files": [str(source)], "sensitivity": "normal"}
    tracker = fresh_tracker(tmp_path)
    health = HealthTracker()

    with patch("fw.api_client.ApiClient.chat", side_effect=ModelError("model not found")):
        run_task(task, ONE_PROVIDER, tracker, state_dir=tmp_path, health=health)

    ok, reason = health.is_available("groq")
    assert ok is False
    assert "banned" in reason


def test_runner_marks_cooldown_on_quota_error(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("def foo(): pass\n")
    task = {"task": "docstrings", "files": [str(source)], "sensitivity": "normal"}
    tracker = fresh_tracker(tmp_path)
    health = HealthTracker()

    with patch("fw.api_client.ApiClient.chat", side_effect=QuotaError("429")):
        run_task(task, ONE_PROVIDER, tracker, state_dir=tmp_path, health=health)

    ok, reason = health.is_available("groq")
    assert ok is False
    assert "cooldown" in reason


def test_runner_marks_cooldown_on_connection_error(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("def foo(): pass\n")
    task = {"task": "docstrings", "files": [str(source)], "sensitivity": "normal"}
    tracker = fresh_tracker(tmp_path)
    health = HealthTracker()

    with patch("fw.api_client.ApiClient.chat", side_effect=ConnectionError("timeout")):
        run_task(task, ONE_PROVIDER, tracker, state_dir=tmp_path, health=health)

    ok, reason = health.is_available("groq")
    assert ok is False
    assert "cooldown" in reason


def test_runner_marks_cooldown_on_provider_error(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("def foo(): pass\n")
    task = {"task": "docstrings", "files": [str(source)], "sensitivity": "normal"}
    tracker = fresh_tracker(tmp_path)
    health = HealthTracker()

    with patch("fw.api_client.ApiClient.chat", side_effect=ProviderError("500")):
        run_task(task, ONE_PROVIDER, tracker, state_dir=tmp_path, health=health)

    ok, reason = health.is_available("groq")
    assert ok is False
    assert "cooldown" in reason


# ---------------------------------------------------------------------------
# (c) Runner integration: pre-banned provider is skipped, next one used
# ---------------------------------------------------------------------------

def test_runner_skips_banned_provider_tries_next(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("def foo(): pass\n")
    task = {"task": "docstrings", "files": [str(source)], "sensitivity": "normal"}
    tracker = fresh_tracker(tmp_path)
    health = HealthTracker()
    health.mark_banned("groq", "pre-banned for test")

    with patch("fw.api_client.ApiClient.chat", return_value=_mock_chat_result()):
        result = run_task(task, TWO_PROVIDERS, tracker, state_dir=tmp_path, health=health)

    assert result.status == "ok"
    assert result.provider == "openrouter_free"


def test_runner_all_providers_banned_returns_failed(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("def foo(): pass\n")
    task = {"task": "docstrings", "files": [str(source)], "sensitivity": "normal"}
    tracker = fresh_tracker(tmp_path)
    health = HealthTracker()
    health.mark_banned("groq", "banned")
    health.mark_banned("openrouter_free", "banned")

    result = run_task(task, TWO_PROVIDERS, tracker, state_dir=tmp_path, health=health)

    assert result.status == "failed"


# ---------------------------------------------------------------------------
# (d) health=None is backward compatible
# ---------------------------------------------------------------------------

def test_runner_health_none_still_works(tmp_path):
    source = tmp_path / "target.py"
    source.write_text("def foo(): pass\n")
    task = {"task": "docstrings", "files": [str(source)], "sensitivity": "normal"}
    tracker = fresh_tracker(tmp_path)

    with patch("fw.api_client.ApiClient.chat", return_value=_mock_chat_result()):
        result = run_task(task, ONE_PROVIDER, tracker, state_dir=tmp_path, health=None)

    assert result.status == "ok"
