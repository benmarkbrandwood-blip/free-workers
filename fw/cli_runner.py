"""Run CLI agents for single-turn prompts."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile

from fw.api_client import ChatResult

log = logging.getLogger("fw.cli_runner")


class CliError(Exception):
    """Raised when a CLI agent exits non-zero or times out."""


def messages_to_prompt(messages: list[dict]) -> str:
    """Flatten chat messages to a single prompt string for CLI agents."""
    parts = []
    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content", "")
        if role == "system":
            parts.append(f"[System]: {content}")
        elif role == "assistant":
            parts.append(f"[Assistant]: {content}")
        else:
            parts.append(content)
    return "\n\n".join(parts)


def resolve_binary(cfg: dict) -> str:
    """binary_path (~ allowed), falling back to PATH if that file is not there."""
    command = cfg.get("command", "")
    path = os.path.expanduser(cfg.get("binary_path", ""))
    if not path:
        return command
    return path if os.path.exists(path) else shutil.which(command) or path


def run_cli(
    messages: list[dict],
    cfg: dict,
    timeout: int = 120,
) -> ChatResult:
    """
    Run one CLI call. Single-attempt — no retry.
    Returns a ChatResult with tokens_in=0, tokens_out=0 (CLIs don't report usage).
    Raises CliError on non-zero exit, timeout, or missing binary.

    Command construction:
      command [subcommand] [-p prompt] [subprocess_flags]   # if prompt_flag set
      command [subcommand] [subprocess_flags] prompt         # if no prompt_flag
    """
    provider_name = cfg.get("name", "cli")
    command = resolve_binary(cfg)
    subcommand: str = cfg.get("subcommand", "")
    prompt_flag: str = cfg.get("prompt_flag", "")
    subprocess_flags: list[str] = cfg.get("subprocess_flags", [])

    prompt = messages_to_prompt(messages)

    parts: list[str] = [command]
    if subcommand:
        parts.append(subcommand)
    if prompt_flag:
        parts += [prompt_flag, prompt]
        parts += subprocess_flags
    else:
        parts += subprocess_flags
        parts.append(prompt)

    log.info("%s: running %s", provider_name, parts[0])

    # Run in a throwaway temp directory so the agent cannot read repo files or .env.
    with tempfile.TemporaryDirectory() as tmpdir:
        try:
            result = subprocess.run(
                parts,
                capture_output=True,
                text=True,
                stdin=subprocess.DEVNULL,
                timeout=timeout,
                cwd=tmpdir,
            )
        except subprocess.TimeoutExpired:
            raise CliError(f"{provider_name}: timed out after {timeout}s")
        except FileNotFoundError:
            raise CliError(f"{provider_name}: command not found: {command!r}")

    if result.returncode != 0:
        snippet = (result.stderr or result.stdout or "").strip()[:200]
        raise CliError(f"{provider_name}: exited {result.returncode}: {snippet}")

    return ChatResult(
        text=result.stdout,
        tokens_in=0,
        tokens_out=0,
        model=cfg.get("model", "unknown"),
        provider=provider_name,
    )
