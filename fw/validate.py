"""Run allow-listed validation commands against task output."""

from __future__ import annotations

import ast
import re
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


def ast_equivalent(original: str, patched: str) -> tuple[bool, str]:
    """Check that patched is AST-equivalent to original after stripping docstrings
    and type annotations.  Returns (True, "") if equivalent, (False, reason) if not.

    Used for docstrings/type_hints/rename tasks to prove the worker changed nothing
    but documentation or type information.
    """
    try:
        orig_tree = ast.parse(original)
        patch_tree = ast.parse(patched)
    except SyntaxError as e:
        return False, f"syntax error in output: {e}"

    orig_norm = ast.dump(_normalise_ast(orig_tree))
    patch_norm = ast.dump(_normalise_ast(patch_tree))
    if orig_norm == patch_norm:
        return True, ""
    return False, "AST changed — worker modified logic, not just documentation/types"


_TYPING_MODULES = frozenset({"typing", "typing_extensions", "__future__", "collections.abc"})


def _normalise_ast(tree: ast.AST) -> ast.AST:
    """Strip docstrings, annotations, and typing imports so pure-doc/type changes compare equal."""
    import copy
    tree = copy.deepcopy(tree)

    for node in ast.walk(tree):
        # Strip docstrings from modules, classes, and functions.
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if (body
                    and isinstance(body[0], ast.Expr)
                    and isinstance(getattr(body[0], "value", None), ast.Constant)
                    and isinstance(body[0].value.value, str)):
                node.body = body[1:] if len(body) > 1 else [ast.Pass()]
        # Strip return annotations and argument annotations.
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            node.returns = None
            for arg in (
                *node.args.posonlyargs,
                *node.args.args,
                *node.args.kwonlyargs,
                *([node.args.vararg] if node.args.vararg else []),
                *([node.args.kwarg] if node.args.kwarg else []),
            ):
                arg.annotation = None
        # Strip variable annotations (x: int = 1 → x = 1).
        if isinstance(node, ast.AnnAssign):
            node.annotation = ast.Constant(value=None)

    # Strip typing/future imports that workers add alongside type hints.
    # These don't affect logic and should not cause the check to fail.
    if isinstance(tree, ast.Module):
        tree.body = [
            stmt for stmt in tree.body
            if not _is_typing_import(stmt)
        ]

    # Clear line numbers so position differences don't affect the dump.
    for node in ast.walk(tree):
        for attr in ("lineno", "col_offset", "end_lineno", "end_col_offset"):
            if hasattr(node, attr):
                setattr(node, attr, 0)
    return tree


def _is_typing_import(stmt: ast.stmt) -> bool:
    """Return True for `import typing` or `from typing import ...` style statements."""
    if isinstance(stmt, ast.Import):
        return any(alias.name.split(".")[0] in _TYPING_MODULES for alias in stmt.names)
    if isinstance(stmt, ast.ImportFrom):
        return (stmt.module or "").split(".")[0] in _TYPING_MODULES
    return False


def quotes_whitespace_normalised(findings: list[dict[str, Any]], source_text: str) -> tuple[bool, list[str]]:
    """Like quotes_in_source but collapses runs of whitespace before comparing.

    Returns (all_found, list_of_missing_quotes).
    Used at run time to drop hallucinated findings before they reach Claude.
    """
    _ws = re.compile(r"\s+")
    norm_source = _ws.sub(" ", source_text)
    missing = [
        f["quote"]
        for f in findings
        if f.get("quote") and _ws.sub(" ", f["quote"]) not in norm_source
    ]
    return len(missing) == 0, missing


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
