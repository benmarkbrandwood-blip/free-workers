"""
Stage 7 acceptance tests — MCP server tools.

Tests that the MCP server registers the five tools and that the tool
functions behave correctly. No external services needed.
"""

from __future__ import annotations

import asyncio
import json
import sys
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from fw.patches import make_patch

ROOT = Path(__file__).parent.parent


# ---------------------------------------------------------------------------
# (a) Tool registration
# ---------------------------------------------------------------------------

def test_mcp_has_seven_tools():
    from fw.mcp_server import mcp
    tools = asyncio.run(mcp.list_tools())
    names = {t.name for t in tools}
    assert names == {"fw_run", "fw_status", "fw_review", "fw_apply", "fw_discard", "fw_accept", "fw_council"}


def test_mcp_server_importable():
    r = subprocess.run(
        [sys.executable, "-c", "import fw.mcp_server"],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert r.returncode == 0, r.stderr


# ---------------------------------------------------------------------------
# (b) fw_review
# ---------------------------------------------------------------------------

def test_fw_review_returns_diff(tmp_path):
    from fw.mcp_server import fw_review
    source = tmp_path / "target.py"
    make_patch("rev001", source, "old\n", "new\n", tmp_path)

    with patch("fw.mcp_server._state_dir", return_value=tmp_path):
        result = fw_review("rev001")

    assert "--- a/target.py" in result
    assert "+++ b/target.py" in result


def test_fw_review_missing_returns_error(tmp_path):
    from fw.mcp_server import fw_review

    with patch("fw.mcp_server._state_dir", return_value=tmp_path):
        result = fw_review("doesnotexist")

    assert "error" in result.lower()


# ---------------------------------------------------------------------------
# (c) fw_discard
# ---------------------------------------------------------------------------

def test_fw_discard_removes_patch(tmp_path):
    from fw.mcp_server import fw_discard
    source = tmp_path / "target.py"
    make_patch("dis001", source, "old\n", "new\n", tmp_path)
    assert (tmp_path / "patches" / "dis001.diff").exists()

    with patch("fw.mcp_server._state_dir", return_value=tmp_path):
        result = fw_discard("dis001")

    assert "discarded" in result
    assert not list((tmp_path / "patches").glob("dis001*"))


def test_fw_discard_stamps_discarded_at(tmp_path):
    from fw.mcp_server import fw_discard
    source = tmp_path / "target.py"
    make_patch("dis002", source, "old\n", "new\n", tmp_path)
    run_dir = tmp_path / "runs"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "dis002.json").write_text(json.dumps({"run_id": "dis002", "status": "ok"}))

    with patch("fw.mcp_server._state_dir", return_value=tmp_path):
        fw_discard("dis002")

    assert (run_dir / "dis002.json").exists()
    data = json.loads((run_dir / "dis002.json").read_text())
    assert "discarded_at" in data


# ---------------------------------------------------------------------------
# (d) fw_status
# ---------------------------------------------------------------------------

def test_fw_status_returns_string():
    from fw.mcp_server import fw_status
    result = fw_status()
    assert isinstance(result, str)
    assert len(result) > 0


def test_fw_status_includes_provider_names():
    from fw.mcp_server import fw_status
    result = fw_status()
    # At least one known provider should appear
    assert any(name in result for name in ("local_ollama", "groq", "No enabled"))


# ---------------------------------------------------------------------------
# (e) fw_apply error paths
# ---------------------------------------------------------------------------

def test_fw_apply_missing_run_returns_error(tmp_path):
    from fw.mcp_server import fw_apply

    with patch("fw.mcp_server._state_dir", return_value=tmp_path):
        result = fw_apply("doesnotexist")

    assert "error" in result.lower()
