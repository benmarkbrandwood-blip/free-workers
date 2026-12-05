"""Health check: send a minimal prompt to each enabled API provider."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass

from fw.api_client import ApiClient, FwError

_VERIFY_MESSAGES = [
    {"role": "user", "content": "Reply with the single word OK and nothing else."}
]


@dataclass
class VerifyResult:
    provider: str
    status: str         # "ok" | "failed" | "skipped"
    latency_ms: int | None
    note: str


def verify_providers(
    providers: dict,
    include_scarce: bool = False,
) -> list[VerifyResult]:
    """
    Send a minimal prompt to each enabled API provider.
    CLI providers are skipped unless include_scarce is True.
    Disabled providers and those with missing API keys are skipped.
    """
    results: list[VerifyResult] = []

    for name, cfg in providers.items():
        if not cfg.get("enabled", False):
            results.append(VerifyResult(name, "skipped", None, "disabled"))
            continue

        if cfg.get("kind") == "cli":
            if not include_scarce:
                results.append(VerifyResult(name, "skipped", None, "CLI — use --scarce to include"))
            else:
                results.append(VerifyResult(name, "skipped", None, "CLI verify not yet supported"))
            continue

        key_env = cfg.get("api_key_env", "")
        if key_env and not os.environ.get(key_env):
            results.append(VerifyResult(name, "skipped", None, f"{key_env} not set"))
            continue

        try:
            client = ApiClient(cfg)
            t0 = time.monotonic()
            chat_result = client.chat(_VERIFY_MESSAGES, max_tokens=10, temperature=0.0)
            latency_ms = int((time.monotonic() - t0) * 1000)
            results.append(VerifyResult(name, "ok", latency_ms, chat_result.text[:60]))
        except FwError as e:
            results.append(VerifyResult(name, "failed", None, str(e)[:100]))

    return results
