"""
Stage 3 acceptance tests — quota tracking.

All tests are unit tests (no external services needed).
The QuotaTracker uses a tmp_path DB so each test starts clean.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

from fw.quota import SAFETY, QuotaTracker

ROOT = Path(__file__).parent.parent


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_tracker(tmp_path: Path) -> QuotaTracker:
    return QuotaTracker(tmp_path / "usage.db")


def cfg(rpd: int = 0, rpm: int = 0) -> dict:
    return {"rpd": rpd, "rpm": rpm}


# ---------------------------------------------------------------------------
# record() and used_today()
# ---------------------------------------------------------------------------

def test_record_increments_count(tmp_path):
    t = make_tracker(tmp_path)
    assert t.used_today("groq") == 0
    t.record("groq", tokens_in=100, tokens_out=50)
    t.record("groq", tokens_in=200, tokens_out=80)
    assert t.used_today("groq") == 2


def test_record_isolates_providers(tmp_path):
    t = make_tracker(tmp_path)
    t.record("groq")
    t.record("groq")
    t.record("openrouter_free")
    assert t.used_today("groq") == 2
    assert t.used_today("openrouter_free") == 1


# ---------------------------------------------------------------------------
# remaining()
# ---------------------------------------------------------------------------

def test_remaining_unlimited(tmp_path):
    t = make_tracker(tmp_path)
    # rpd=0 means unlimited
    rem, limit = t.remaining("local_ollama", cfg(rpd=0))
    assert rem == 0 and limit == 0


def test_remaining_decrements(tmp_path):
    # rpd=4 → effective = floor(4 * 0.9) = 3
    t = make_tracker(tmp_path)
    c = cfg(rpd=4)
    _, effective = t.remaining("groq", c)
    assert effective == 3

    t.record("groq")
    rem, _ = t.remaining("groq", c)
    assert rem == 2

    t.record("groq")
    rem, _ = t.remaining("groq", c)
    assert rem == 1

    t.record("groq")
    rem, _ = t.remaining("groq", c)
    assert rem == 0


def test_remaining_never_negative(tmp_path):
    t = make_tracker(tmp_path)
    c = cfg(rpd=4)  # effective = 3
    for _ in range(5):
        t.record("groq")
    rem, _ = t.remaining("groq", c)
    assert rem == 0


# ---------------------------------------------------------------------------
# can_proceed() — daily limit
# ---------------------------------------------------------------------------

def test_can_proceed_allows_up_to_effective_limit(tmp_path):
    # rpd=4 → effective=3: requests 1, 2, 3 are allowed; 4th is blocked
    t = make_tracker(tmp_path)
    c = cfg(rpd=4)

    for i in range(3):
        ok, reason = t.can_proceed("groq", c)
        assert ok, f"Request {i+1} should be allowed; got: {reason}"
        t.record("groq")

    ok, reason = t.can_proceed("groq", c)
    assert not ok
    assert "quota exhausted" in reason
    assert "groq" in reason


def test_can_proceed_no_limit_always_true(tmp_path):
    t = make_tracker(tmp_path)
    for _ in range(20):
        t.record("local_ollama")
    ok, _ = t.can_proceed("local_ollama", cfg(rpd=0, rpm=0))
    assert ok


# ---------------------------------------------------------------------------
# can_proceed() — per-minute limit
# ---------------------------------------------------------------------------

def test_can_proceed_rpm_limit(tmp_path):
    # rpm=4 → effective_rpm = floor(4*0.9) = 3
    t = make_tracker(tmp_path)
    c = cfg(rpd=0, rpm=4)

    for i in range(3):
        ok, reason = t.can_proceed("groq", c)
        assert ok, f"Request {i+1} should be allowed; got: {reason}"
        t.record("groq")

    ok, reason = t.can_proceed("groq", c)
    assert not ok
    assert "rate limit" in reason


# ---------------------------------------------------------------------------
# Reset by deleting the DB
# ---------------------------------------------------------------------------

def test_delete_db_resets_counter(tmp_path):
    db = tmp_path / "usage.db"
    t = make_tracker(tmp_path)
    c = cfg(rpd=4)  # effective=3

    for _ in range(3):
        t.record("groq")

    rem, _ = t.remaining("groq", c)
    assert rem == 0

    # Delete the database file.
    db.unlink()

    # New tracker recreates the DB from scratch.
    t2 = QuotaTracker(db)
    rem, effective = t2.remaining("groq", c)
    assert rem == effective == 3  # full quota again


# ---------------------------------------------------------------------------
# fw status command
# ---------------------------------------------------------------------------

def test_fw_status_runs():
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "status"],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert r.returncode == 0, r.stderr
    assert "local_ollama" in r.stdout


def test_fw_status_shows_enabled_providers():
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "status"],
        capture_output=True, text=True, cwd=ROOT,
    )
    # Enabled providers should appear; disabled ones should not.
    assert "groq" in r.stdout
    assert "gemini_free" not in r.stdout   # enabled=false in providers.toml
