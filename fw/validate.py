"""Run allow-listed validation commands against task output."""

from __future__ import annotations

import shlex
import subprocess


def validate_commands(
    commands: list[str],
    allow_prefixes: list[str],
    cwd: str | None = None,
) -> tuple[bool, str]:
    """
    Run each command if it matches allow_prefixes.
    Returns (all_passed, combined_output).
    Refuses immediately if any command is not in the allow-list.
    Prefix check runs on the command as given (before any substitution).
    """
    output_parts: list[str] = []

    for cmd in commands:
        if not _is_allowed(cmd, allow_prefixes):
            return False, f"fw: command not in allow-list: {cmd!r}"

        result = subprocess.run(
            shlex.split(cmd),
            capture_output=True,
            text=True,
            cwd=cwd,
        )
        output_parts.append(result.stdout + result.stderr)
        if result.returncode != 0:
            return False, "".join(output_parts)

    return True, "".join(output_parts)


def _is_allowed(cmd: str, allow_prefixes: list[str]) -> bool:
    return any(
        cmd == prefix or cmd.startswith(prefix + " ")
        for prefix in allow_prefixes
    )
