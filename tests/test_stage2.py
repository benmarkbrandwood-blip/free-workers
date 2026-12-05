"""
Stage 2 acceptance tests — API client.

Unit tests run without any external service.
Integration tests (marked 'integration') require Ollama running on localhost.
Run all:          pytest tests/test_stage2.py -v
Run unit only:    pytest tests/test_stage2.py -v -m "not integration"
Run integration:  pytest tests/test_stage2.py -v -m integration
"""

from __future__ import annotations

import time
import pytest

from fw.api_client import (
    ApiClient,
    AuthError,
    ChatResult,
    ConnectionError,
    ModelError,
    ProviderError,
    _expand_url,
)


# ---------------------------------------------------------------------------
# Unit tests — no external calls
# ---------------------------------------------------------------------------

OLLAMA_PROVIDER = {
    "name": "local_ollama",
    "base_url": "http://localhost:11434/v1",
    "model": "llama3.1:8b",
    "api_key_env": "",
}

GROQ_PROVIDER = {
    "name": "groq",
    "base_url": "https://api.groq.com/openai/v1",
    "model": "openai/gpt-oss-120b",
    "api_key_env": "GROQ_API_KEY",
}


def test_expand_url_no_vars():
    assert _expand_url("http://localhost:11434/v1") == "http://localhost:11434/v1"


def test_expand_url_with_env(monkeypatch):
    monkeypatch.setenv("TEST_ACCOUNT", "abc123")
    result = _expand_url("https://api.example.com/${TEST_ACCOUNT}/v1")
    assert result == "https://api.example.com/abc123/v1"


def test_expand_url_missing_var(monkeypatch):
    monkeypatch.delenv("TEST_MISSING", raising=False)
    from fw.api_client import FwError
    with pytest.raises(FwError, match="TEST_MISSING"):
        _expand_url("https://api.example.com/${TEST_MISSING}/v1")


def test_client_no_auth_header_for_local():
    client = ApiClient(OLLAMA_PROVIDER)
    headers = client._headers()
    assert "Authorization" not in headers


def test_client_auth_header_for_keyed_provider(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "sk-test-key")
    client = ApiClient(GROQ_PROVIDER)
    headers = client._headers()
    assert headers["Authorization"] == "Bearer sk-test-key"


def test_openrouter_extra_headers():
    provider = {
        "name": "openrouter_free",
        "base_url": "https://openrouter.ai/api/v1",
        "model": "meta-llama/llama-3.1-8b-instruct:free",
        "api_key_env": "OPENROUTER_API_KEY",
    }
    client = ApiClient(provider)
    headers = client._headers()
    assert "HTTP-Referer" in headers
    assert "X-Title" in headers


def test_connection_error_names_url():
    provider = {**OLLAMA_PROVIDER, "base_url": "http://localhost:19999/v1"}
    client = ApiClient(provider)
    with pytest.raises(ConnectionError) as exc_info:
        client.chat([{"role": "user", "content": "hi"}])
    msg = str(exc_info.value)
    assert "localhost:19999" in msg
    assert "connection refused" in msg.lower()


# ---------------------------------------------------------------------------
# Integration tests — require Ollama on localhost:11434
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_ollama_basic_response():
    """Acceptance test: response contains 'OK', completes under 30 s."""
    client = ApiClient(OLLAMA_PROVIDER)
    t0 = time.monotonic()
    result = client.chat([{"role": "user", "content": "Reply with the single word: OK"}])
    elapsed = time.monotonic() - t0

    assert isinstance(result, ChatResult)
    assert "ok" in result.text.lower(), f"Expected 'OK' in response, got: {result.text!r}"
    assert elapsed < 30, f"Response took {elapsed:.1f}s — expected under 30s"
    assert result.tokens_in > 0
    assert result.tokens_out > 0
    assert result.provider == "local_ollama"


@pytest.mark.integration
def test_ollama_bad_model_names_model():
    """Error for an unknown model must name the model, not raise a raw traceback."""
    provider = {**OLLAMA_PROVIDER, "model": "nonexistent-model-xyz-404"}
    client = ApiClient(provider)
    with pytest.raises((ModelError, ProviderError)) as exc_info:
        client.chat([{"role": "user", "content": "hi"}])
    msg = str(exc_info.value)
    # Either the model name or the word 'model' must appear in the error.
    assert "model" in msg.lower(), f"Error should mention model, got: {msg!r}"


@pytest.mark.integration
def test_ollama_result_shape():
    """ChatResult has the expected fields populated."""
    client = ApiClient(OLLAMA_PROVIDER)
    result = client.chat([{"role": "user", "content": "Say: hello"}], max_tokens=10)
    assert result.text
    assert result.model
    assert result.tokens_in >= 0
    assert result.tokens_out >= 0
