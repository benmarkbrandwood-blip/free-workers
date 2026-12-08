"""Run allow-listed validation commands against task output."""

from __future__ import annotations

import shlex
import subprocess
from typing import Any


def validate_commands(
    commands: list[str],
    allow_prefixes: list[str],
    cwd: str | None = None,
) -> tuple[bool, str]:
    """Run each command if it matches allow_prefixes.

    Args:
        commands: A list of command strings to be executed.
        allow_prefixes: A list of allowed command prefixes. A command is
            considered allowed if it exactly matches a prefix or starts with
            the prefix followed by a space.
        cwd: Optional working directory to run the commands in. If ``None``,
            the current working directory is used.

    Returns:
        A tuple ``(all_passed, combined_output)`` where ``all_passed`` is ``True``
        if all commands executed successfully (return code 0) and were allowed,
        otherwise ``False``. ``combined_output`` contains the concatenated stdout
        and stderr of the commands that were run up to the point of failure or
        completion.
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


def lines_exist(findings: list[dict[str, Any]], source_text: str) -> tuple[bool, str]:
    """Check all 'line' values in findings fall within the file's line count.

    Args:
        findings: A list of finding dictionaries.
        source_text: The source text of the file being checked.

    Returns:
        A tuple ``(exists, message)`` indicating whether all lines exist.
    """
    line_count = source_text.count("\n") + 1
    bad = [
        f["line"] for f in findings
        if isinstance(f.get("line"), int) and f["line"] > line_count
    ]
    if bad:
        return False, f"line numbers out of range: {bad} (file has {line_count} lines)"
    return True, ""


def quotes_in_source(findings: list[dict[str, Any]], source_text: str) -> tuple[bool, str]:
    """Check all non-empty 'quote' values in findings are substrings of source_text.

    Args:
        findings: A list of finding dictionaries.
        source_text: The source text of the file being checked.

    Returns:
        A tuple ``(found, message)`` indicating whether all quotes were found.
    """
    bad = [
        f["quote"] for f in findings
        if f.get("quote") and f["quote"] not in source_text
    ]
    if bad:
        return False, f"quotes not found in source: {bad[:3]}"
    return True, ""


def _is_allowed(cmd: str, allow_prefixes: list[str]) -> bool:
    """Check whether a command is allowed based on the provided prefixes.

    Args:
        cmd: The command string to check.
        allow_prefixes: A list of allowed command prefixes.

    Returns:
        ``True`` if ``cmd`` exactly matches a prefix or starts with a prefix
        followed by a space; otherwise ``False``.
    """
    return any(
        cmd == prefix or cmd.startswith(prefix + " ")
        for prefix in allow_prefixes
    )
