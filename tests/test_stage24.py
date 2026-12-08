"""Stage 24 — fw/context.py: Librarian index query."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from fw.context import query_context


def _make_index(tmp_path: Path, rows: list[tuple[str, str]]) -> Path:
    db = tmp_path / ".llm_index" / "index.db"
    db.parent.mkdir(parents=True)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE doc_summaries "
            "(path TEXT PRIMARY KEY, content_hash TEXT, doc_type TEXT, "
            "summary TEXT, updated_at TEXT)"
        )
        conn.executemany(
            "INSERT INTO doc_summaries (path, summary) VALUES (?, ?)", rows
        )
    return db


# ---------------------------------------------------------------------------
# Basic lookups
# ---------------------------------------------------------------------------

def test_query_context_exact_match(tmp_path):
    abs_path = str(tmp_path / "docs" / "foo.md")
    _make_index(tmp_path, [(abs_path, "Summary of foo.")])
    result = query_context(abs_path, project_root=tmp_path)
    assert result == "Summary of foo."


def test_query_context_relative_path_resolved(tmp_path):
    abs_path = str((tmp_path / "docs" / "foo.md").resolve())
    _make_index(tmp_path, [(abs_path, "Summary of foo.")])
    # pass a relative path — should resolve to abs_path
    result = query_context("docs/foo.md", project_root=tmp_path)
    assert result == "Summary of foo."


def test_query_context_suffix_fallback(tmp_path):
    stored = "/old/project/root/docs/worker-assessment.md"
    _make_index(tmp_path, [(stored, "Assessment summary.")])
    # match via suffix docs/worker-assessment.md
    result = query_context("docs/worker-assessment.md", project_root=tmp_path)
    assert result == "Assessment summary."


def test_query_context_no_match_returns_empty(tmp_path):
    _make_index(tmp_path, [("/some/other/file.py", "Unrelated.")])
    result = query_context("docs/nonexistent.md", project_root=tmp_path)
    assert result == ""


def test_query_context_index_missing_returns_empty(tmp_path):
    # No .llm_index/index.db created
    result = query_context("docs/foo.md", project_root=tmp_path)
    assert result == ""


def test_query_context_empty_summary_returns_empty(tmp_path):
    abs_path = str(tmp_path / "docs" / "empty.md")
    _make_index(tmp_path, [(abs_path, "")])
    result = query_context(abs_path, project_root=tmp_path)
    assert result == ""


def test_query_context_none_summary_returns_empty(tmp_path):
    db = tmp_path / ".llm_index" / "index.db"
    db.parent.mkdir(parents=True)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE doc_summaries "
            "(path TEXT PRIMARY KEY, content_hash TEXT, doc_type TEXT, "
            "summary TEXT, updated_at TEXT)"
        )
        conn.execute(
            "INSERT INTO doc_summaries (path, summary) VALUES (?, ?)",
            (str(tmp_path / "docs" / "null.md"), None),
        )
    result = query_context(tmp_path / "docs" / "null.md", project_root=tmp_path)
    assert result == ""


# ---------------------------------------------------------------------------
# Robustness
# ---------------------------------------------------------------------------

def test_query_context_corrupt_db_returns_empty(tmp_path):
    db_dir = tmp_path / ".llm_index"
    db_dir.mkdir()
    (db_dir / "index.db").write_bytes(b"not a sqlite database")
    result = query_context("any/file.py", project_root=tmp_path)
    assert result == ""


def test_query_context_path_as_pathlib(tmp_path):
    abs_path = tmp_path / "src" / "module.py"
    _make_index(tmp_path, [(str(abs_path.resolve()), "Module summary.")])
    result = query_context(abs_path, project_root=tmp_path)
    assert result == "Module summary."
