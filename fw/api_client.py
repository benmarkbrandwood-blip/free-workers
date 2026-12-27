"""OpenAI-compatible HTTP client for API providers."""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass

import httpx


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

class FwError(Exception):
    """Base error for all Free Workers failures."""


class AuthError(FwError):
    """401 or 403 — bad or missing API key."""


class QuotaError(FwError):
    """429 — rate limit hit after all retries exhausted."""
    def __init__(self, message: str, retry_after: int | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after  # seconds from Retry-After header, if present


class ModelError(FwError):
    """Model not found or not available on this provider."""


class ProviderError(FwError):
    """5xx or unexpected response from the provider."""


class ConnectionError(FwError):  # noqa: A001
    """Could not connect to the provider endpoint."""


# ---------------------------------------------------------------------------
# Result
# ---------------------------------------------------------------------------

@dataclass
class ChatResult:
    text: str
    tokens_in: int
    tokens_out: int
    model: str
    provider: str
    finish_reason: str = "stop"  # "stop" | "length" | "content_filter" | unknown


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------

_ENV_VAR_RE = re.compile(r"\$\{([^}]+)\}")


def _expand_url(url: str) -> str:
    """Expand ${ENV_VAR} placeholders in a URL using environment variables."""
    def _sub(m: re.Match) -> str:
        val = os.environ.get(m.group(1), "")
        if not val:
            raise FwError(
                f"fw: environment variable '{m.group(1)}' is not set "
                f"(needed in URL: {url})"
            )
        return val
    return _ENV_VAR_RE.sub(_sub, url)


class ApiClient:
    """
    Sends chat-completion requests to any OpenAI-compatible endpoint.
    Takes a provider config dict (one entry from providers.toml).
    """

    # Statuses that are worth retrying.
    _RETRY_STATUSES = {429, 500, 502, 503, 504}
    _MAX_RETRIES = 3
    _BASE_BACKOFF = 1.0   # seconds

    def __init__(self, provider: dict) -> None:
        self.name: str = provider.get("name", "unknown")
        self.base_url: str = _expand_url(provider["base_url"])
        self.model: str = provider["model"]
        self.timeout: float = float(provider.get("timeout", 60))

        api_key_env = provider.get("api_key_env", "")
        self._api_key: str = os.environ.get(api_key_env, "") if api_key_env else ""

        # Extra headers for providers that need them (e.g. OpenRouter).
        self._extra_headers: dict[str, str] = {}
        if "openrouter.ai" in self.base_url:
            self._extra_headers = {
                "HTTP-Referer": "free-workers/0.1",
                "X-Title": "free-workers",
            }

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json", **self._extra_headers}
        if self._api_key:
            h["Authorization"] = f"Bearer {self._api_key}"
        return h

    def _post(self, payload: dict) -> httpx.Response:
        url = f"{self.base_url.rstrip('/')}/chat/completions"
        with httpx.Client(timeout=self.timeout) as client:
            return client.post(url, json=payload, headers=self._headers())

    def chat(
        self,
        messages: list[dict],
        max_tokens: int = 1000,
        temperature: float = 0.1,
    ) -> ChatResult:
        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }

        last_exc: Exception | None = None
        for attempt in range(self._MAX_RETRIES + 1):
            try:
                resp = self._post(payload)
            except httpx.ConnectError as exc:
                url = f"{self.base_url.rstrip('/')}/chat/completions"
                raise ConnectionError(
                    f"fw: connection refused — could not reach {url}\n"
                    f"Check that the provider is running and the URL is correct."
                ) from exc
            except httpx.TimeoutException as exc:
                raise ProviderError(
                    f"fw: request to {self.base_url} timed out after {self.timeout}s"
                ) from exc

            if resp.status_code in (401, 403):
                raise AuthError(
                    f"fw: authentication failed for provider '{self.name}' "
                    f"(HTTP {resp.status_code}) — check your API key."
                )

            if resp.status_code == 404:
                raise ModelError(
                    f"fw: model '{self.model}' not found on provider '{self.name}' "
                    f"(HTTP 404). Check the model name in providers.toml."
                )

            if resp.status_code in self._RETRY_STATUSES:
                wait = self._retry_wait(resp, attempt)
                if attempt < self._MAX_RETRIES:
                    time.sleep(wait)
                    last_exc = ProviderError(
                        f"fw: provider '{self.name}' returned HTTP {resp.status_code}"
                    )
                    continue
                # Exhausted retries.
                if resp.status_code == 429:
                    retry_after_hdr = resp.headers.get("Retry-After", "")
                    retry_after_int = int(retry_after_hdr) if retry_after_hdr.isdigit() else None
                    raise QuotaError(
                        f"fw: rate limit hit on provider '{self.name}' after "
                        f"{self._MAX_RETRIES} retries. Try again later or switch providers.",
                        retry_after=retry_after_int,
                    )
                raise ProviderError(
                    f"fw: provider '{self.name}' returned HTTP {resp.status_code} "
                    f"after {self._MAX_RETRIES} retries."
                )

            if not resp.is_success:
                # Unexpected non-retryable error — check body for model info.
                body = self._safe_json(resp)
                err_msg = body.get("error", {})
                if isinstance(err_msg, dict):
                    err_msg = err_msg.get("message", "")
                if self.model in str(err_msg):
                    raise ModelError(
                        f"fw: model '{self.model}' error on provider '{self.name}': {err_msg}"
                    )
                raise ProviderError(
                    f"fw: provider '{self.name}' returned HTTP {resp.status_code}: {err_msg or resp.text[:200]}"
                )

            # Success — parse response.
            return self._parse(resp)

        # Should not reach here, but satisfy the type checker.
        raise last_exc or ProviderError(f"fw: unknown error from provider '{self.name}'")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _retry_wait(self, resp: httpx.Response, attempt: int) -> float:
        """Return seconds to wait before the next retry."""
        retry_after = resp.headers.get("Retry-After", "")
        if retry_after.isdigit():
            return min(float(retry_after), 30.0)
        return min(self._BASE_BACKOFF * (2 ** attempt), 30.0)

    def _safe_json(self, resp: httpx.Response) -> dict:
        try:
            body = resp.json()
        except Exception:
            return {}
        # Gemini wraps its error object in a list.
        if isinstance(body, list) and body:
            body = body[0]
        return body if isinstance(body, dict) else {}

    def _parse(self, resp: httpx.Response) -> ChatResult:
        body = self._safe_json(resp)

        try:
            text = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(
                f"fw: unexpected response shape from provider '{self.name}': "
                f"{resp.text[:300]}"
            ) from exc

        if text is None:
            raise ProviderError(
                f"fw: provider '{self.name}' returned null content "
                f"(reasoning-only response?): {resp.text[:300]}"
            )

        usage = body.get("usage", {})
        finish_reason = ""
        try:
            finish_reason = body["choices"][0].get("finish_reason") or "stop"
        except (KeyError, IndexError, TypeError):
            finish_reason = "stop"
        return ChatResult(
            text=text.strip(),
            tokens_in=usage.get("prompt_tokens", 0),
            tokens_out=usage.get("completion_tokens", 0),
            model=body.get("model", self.model),
            provider=self.name,
            finish_reason=finish_reason,
        )
