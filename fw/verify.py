"""Health check: send a minimal prompt to each enabled provider."""

from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from fw.api_client import ApiClient, FwError
from fw.config import PROJECT_ROOT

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
    include_scarce: bool = True,
) -> list[VerifyResult]:
    """
    Send a minimal prompt to each enabled provider.
    API providers call the chat endpoint. CLI providers run a subprocess.
    Disabled providers and those with missing API keys are skipped.
    """
    results: list[VerifyResult] = []

    for name, cfg in providers.items():
        if not cfg.get("enabled", False):
            results.append(VerifyResult(name, "skipped", None, "disabled"))
            continue

        if cfg.get("kind") == "cli":
            results.append(_verify_cli(name, cfg))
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


def save_verify_cache(
    results: list[VerifyResult],
    state_dir: Path | None = None,
) -> Path:
    """Persist ok-provider latencies to state/verify_cache.json."""
    if state_dir is None:
        state_dir = PROJECT_ROOT / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    cache = {
        r.provider: r.latency_ms
        for r in results
        if r.status == "ok" and r.latency_ms is not None
    }
    path = state_dir / "verify_cache.json"
    path.write_text(json.dumps(cache, indent=2))
    return path


def load_verify_cache(state_dir: Path | None = None) -> dict:
    """Load latency cache from state/verify_cache.json. Returns {} if absent."""
    if state_dir is None:
        state_dir = PROJECT_ROOT / "state"
    path = state_dir / "verify_cache.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return {}


def _verify_cli(name: str, cfg: dict) -> VerifyResult:
    """Run a one-shot CLI probe and report ok/failed/skipped."""
    from fw.cli_runner import CliError, resolve_binary, run_cli

    binary_path = resolve_binary(cfg)
    if binary_path and not shutil.which(binary_path):
        return VerifyResult(name, "skipped", None, f"binary not found: {binary_path}")

    key_env = cfg.get("api_key_env", "")
    if key_env and not os.environ.get(key_env):
        return VerifyResult(name, "skipped", None, f"{key_env} not set")

    try:
        t0 = time.monotonic()
        result = run_cli(_VERIFY_MESSAGES, cfg, timeout=30)
        latency_ms = int((time.monotonic() - t0) * 1000)
        return VerifyResult(name, "ok", latency_ms, result.text[:60])
    except CliError as e:
        err_str = str(e)
        if "command not found" in err_str:
            return VerifyResult(name, "skipped", None, f"not in PATH: {cfg.get('command', '')}")
        return VerifyResult(name, "failed", None, err_str[:100])
    except Exception as e:
        return VerifyResult(name, "failed", None, f"unexpected: {str(e)[:80]}")
