"""Librarian context lookup — query .llm_index/index.db for file summaries.

Usage:
    summary = query_context("bench/cases/s3_seeded_review/input.py")
    if summary:
        task["instructions"] = summary

Returns "" when the index is unavailable or the file has no entry.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path


def _index_path(project_root: Path | None = None) -> Path:
    root = project_root or Path.cwd()
    return root / ".llm_index" / "index.db"


def query_context(
    file_path: str | Path,
    project_root: Path | None = None,
) -> str:
    """Return the Librarian summary for file_path, or "" if not indexed.

    Tries three lookups in order:
    1. Exact path match (absolute).
    2. Absolute path formed by joining project_root with file_path.
    3. Suffix match — any indexed path whose suffix equals file_path.
    """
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

            # Suffix fallback: match by the last N path components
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
