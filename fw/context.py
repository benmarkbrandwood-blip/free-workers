"""Librarian context lookup — query .llm_index/index.db for file summaries.

Fallback chain for query_context(file_path):
  1. Librarian index (.llm_index/index.db) — exact and suffix path match.
  2. Python AST docstring extraction — module + public member docstrings.
     Activated when the file is a .py and the index has no entry.

Usage:
    ctx = query_context("src/mcts.py")
    if ctx:
        task["instructions"] = ctx
"""

from __future__ import annotations

import ast
import sqlite3
from pathlib import Path


def _index_path(project_root: Path | None = None) -> Path:
    import os
    # Explicit root wins: caller-supplied, then env var.
    if project_root:
        return project_root / ".llm_index" / "index.db"
    if os.environ.get("FW_PROJECT_ROOT"):
        return Path(os.environ["FW_PROJECT_ROOT"]) / ".llm_index" / "index.db"
    # Walk up from cwd looking for .llm_index/index.db so fw works from subdirs.
    here = Path.cwd()
    for candidate in [here, *here.parents]:
        db = candidate / ".llm_index" / "index.db"
        if db.exists():
            return db
    # Fall back to cwd — will return "" when it doesn't exist, which is fine.
    return here / ".llm_index" / "index.db"


def query_context(
    file_path: str | Path,
    project_root: Path | None = None,
) -> str:
    """Return context for file_path, or "" if nothing is available.

    Tries in order:
    1. Librarian index (exact absolute path, resolved relative path, suffix match).
    2. Python AST docstring extraction when the file is a .py.
    """
    result = _query_librarian(file_path, project_root)
    if result:
        return result

    target = Path(file_path)
    if target.suffix == ".py":
        src = target if target.is_absolute() else (project_root or Path.cwd()) / target
        return _extract_py_docstrings(src)

    return ""


# ---------------------------------------------------------------------------
# Librarian index lookup
# ---------------------------------------------------------------------------

def _query_librarian(
    file_path: str | Path,
    project_root: Path | None = None,
) -> str:
    db = _index_path(project_root)
    if not db.exists():
        return ""

    root = project_root or Path.cwd()
    target = Path(file_path)
    candidates = [
        str(target.resolve()),
        str((root / target).resolve()),
        str(target),
    ]

    try:
        with sqlite3.connect(db) as conn:
            conn.row_factory = sqlite3.Row
            for candidate in candidates:
                row = conn.execute(
                    "SELECT summary FROM doc_summaries WHERE path = ?",
                    (candidate,),
                ).fetchone()
                if row and row["summary"]:
                    return row["summary"]

            # Suffix fallback: match by the last 2 path components
            tail = "/".join(target.parts[-2:]) if len(target.parts) >= 2 else str(target)
            row = conn.execute(
                "SELECT summary FROM doc_summaries WHERE path LIKE ?",
                (f"%{tail}",),
            ).fetchone()
            if row and row["summary"]:
                return row["summary"]
    except sqlite3.Error:
        return ""

    return ""


# ---------------------------------------------------------------------------
# Python AST docstring extraction
# ---------------------------------------------------------------------------

def _extract_py_docstrings(file_path: Path) -> str:
    """Extract module docstring + public member docstrings from a Python file.

    Returns a compact multi-line summary suitable for injection as instructions.
    Format:
        <module first line>
        <ClassName>: <class docstring first line>
        <ClassName>.<method>(): <method docstring first line>
        <function>(): <function docstring first line>

    Only top-level definitions and their direct children are included.
    Private names (leading underscore) are included — they often carry key
    invariants — but dunder methods are skipped.
    """
    try:
        source = file_path.read_text(encoding="utf-8")
        tree = ast.parse(source)
    except (OSError, SyntaxError):
        return ""

    parts: list[str] = []

    mod_doc = ast.get_docstring(tree)
    if mod_doc:
        parts.append(mod_doc.splitlines()[0].strip())

    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("__"):
                continue
            doc = ast.get_docstring(node)
            if doc:
                parts.append(f"{node.name}(): {doc.splitlines()[0].strip()}")

        elif isinstance(node, ast.ClassDef):
            class_doc = ast.get_docstring(node)
            if class_doc:
                parts.append(f"{node.name}: {class_doc.splitlines()[0].strip()}")
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if child.name.startswith("__"):
                        continue
                    doc = ast.get_docstring(child)
                    if doc:
                        parts.append(
                            f"{node.name}.{child.name}(): {doc.splitlines()[0].strip()}"
                        )

    return "\n".join(parts)
