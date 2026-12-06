"""
Stage 8 acceptance tests — fw verify health check.

All tests are unit tests (no external services needed).
ApiClient.chat() is mocked to return controlled responses.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from fw.api_client import ChatResult, FwError
from fw.verify import VerifyResult, verify_providers

ROOT = Path(__file__).parent.parent

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

API_PROVIDER = {
    "local_ollama": {
        "kind": "api",
        "enabled": True,
        "base_url": "http://localhost:11434/v1",
        "model": "llama3.1:8b",
        "api_key_env": "",
        "name": "local_ollama",
    }
}

KEYED_PROVIDER = {
    "groq": {
        "kind": "api",
        "enabled": True,
        "base_url": "https://api.groq.com/openai/v1",
        "model": "openai/gpt-oss-120b",
        "api_key_env": "GROQ_API_KEY_TEST_MISSING",
        "name": "groq",
    }
}

CLI_PROVIDER = {
    "kiro_cli": {
        "kind": "cli",
        "enabled": True,
        "command": "kiro-cli",
        "name": "kiro_cli",
    }
}


def _ok_chat() -> MagicMock:
    result = ChatResult(text="OK", tokens_in=5, tokens_out=1,
                        model="llama3.1:8b", provider="local_ollama")
    return MagicMock(return_value=result)


# ---------------------------------------------------------------------------
# (a) verify_providers — basic outcomes
# ---------------------------------------------------------------------------

def test_verify_ok():
    with patch("fw.verify.ApiClient") as MockClient:
        MockClient.return_value.chat = _ok_chat()
        results = verify_providers(API_PROVIDER)
    assert results[0].status == "ok"
    assert results[0].latency_ms is not None
    assert results[0].latency_ms >= 0


def test_verify_records_response_text():
    with patch("fw.verify.ApiClient") as MockClient:
        MockClient.return_value.chat = _ok_chat()
        results = verify_providers(API_PROVIDER)
    assert "OK" in results[0].note


def test_verify_skips_disabled():
    providers = {"local_ollama": {**API_PROVIDER["local_ollama"], "enabled": False}}
    results = verify_providers(providers)
    assert results[0].status == "skipped"
    assert results[0].note == "disabled"


def test_verify_skips_missing_key():
    results = verify_providers(KEYED_PROVIDER)
    assert results[0].status == "skipped"
    assert "GROQ_API_KEY_TEST_MISSING" in results[0].note
    assert "not set" in results[0].note


def test_verify_failed_on_connection_error():
    with patch("fw.verify.ApiClient") as MockClient:
        MockClient.return_value.chat = MagicMock(side_effect=FwError("connection refused"))
        results = verify_providers(API_PROVIDER)
    assert results[0].status == "failed"


def test_verify_failed_includes_error_note():
    with patch("fw.verify.ApiClient") as MockClient:
        MockClient.return_value.chat = MagicMock(side_effect=FwError("auth failed"))
        results = verify_providers(API_PROVIDER)
    assert "auth failed" in results[0].note


# ---------------------------------------------------------------------------
# (b) CLI provider handling
# ---------------------------------------------------------------------------

def test_verify_cli_skips_when_binary_missing():
    """CLI providers with no binary_path and unknown command are skipped."""
    results = verify_providers(CLI_PROVIDER)
    assert results[0].status == "skipped"
    assert results[0].provider == "kiro_cli"


def test_verify_cli_included_without_scarce_flag():
    """CLI providers appear in results without any special flag."""
    providers = {**API_PROVIDER, **CLI_PROVIDER}
    with patch("fw.verify.ApiClient") as MockClient:
        MockClient.return_value.chat = _ok_chat()
        results = verify_providers(providers)
    names = [r.provider for r in results]
    assert "kiro_cli" in names


# ---------------------------------------------------------------------------
# (c) multiple providers
# ---------------------------------------------------------------------------

def test_verify_returns_one_result_per_provider():
    providers = {**API_PROVIDER, **KEYED_PROVIDER, **CLI_PROVIDER}
    with patch("fw.verify.ApiClient") as MockClient:
        MockClient.return_value.chat = _ok_chat()
        results = verify_providers(providers)
    assert len(results) == 3
    names = [r.provider for r in results]
    assert "local_ollama" in names
    assert "groq" in names
    assert "kiro_cli" in names


# ---------------------------------------------------------------------------
# (d) fw verify CLI
# ---------------------------------------------------------------------------

def test_fw_verify_prints_header():
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "verify"],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert "PROVIDER" in r.stdout
    assert "STATUS" in r.stdout
    assert "LATENCY" in r.stdout


def test_fw_verify_all_providers_appear_in_output():
    """fw verify lists every enabled provider — skipped, ok, or failed."""
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "verify"],
        capture_output=True, text=True, cwd=ROOT,
    )
    # Header and at least one known provider must appear
    assert "PROVIDER" in r.stdout
    assert "local_ollama" in r.stdout
