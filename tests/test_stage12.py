"""
Stage 12 acceptance tests — smart routing (quota + latency scoring).
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from fw.router import _score_provider, pick_providers
from fw.verify import load_verify_cache, save_verify_cache, VerifyResult


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_tracker(remaining_map: dict | None = None) -> MagicMock:
    """Return a mock QuotaTracker."""
    tracker = MagicMock()

    def _remaining(name, cfg):
        rpd = cfg.get("rpd", 0)
        if not rpd:
            return 0, 0
        rm = (remaining_map or {}).get(name, rpd)
        effective = int(rpd * 0.9)
        return rm, effective

    def _can_proceed(name, cfg):
        rm, eff = _remaining(name, cfg)
        if eff and rm <= 0:
            return False, f"{name}: quota exhausted"
        return True, ""

    tracker.remaining.side_effect = _remaining
    tracker.can_proceed.side_effect = _can_proceed
    return tracker


def _api_cfg(rpd: int = 100) -> dict:
    return {"kind": "api", "enabled": True, "billing": "none",
            "rpd": rpd, "max_privacy": "P2"}


def _cli_cfg() -> dict:
    return {"kind": "cli", "enabled": True, "billing": "none",
            "rpd": 0, "max_privacy": "P2"}


# ---------------------------------------------------------------------------
# (a) _score_provider
# ---------------------------------------------------------------------------

def test_score_unlimited_quota_gives_1():
    tracker = _make_tracker()
    cfg = _api_cfg(rpd=0)
    score = _score_provider("groq", cfg, tracker, None)
    assert 0.7 <= score <= 1.0  # quota_score=1.0, latency_score=0.5 → 0.85


def test_score_full_quota_headroom():
    tracker = _make_tracker({"groq": 90})  # 90 remaining out of 90 effective
    cfg = _api_cfg(rpd=100)
    score = _score_provider("groq", cfg, tracker, None)
    assert abs(score - 0.85) < 0.01  # quota_score=1.0, latency_score=0.5


def test_score_half_quota_headroom():
    tracker = _make_tracker({"groq": 45})  # 45 remaining out of 90 effective
    cfg = _api_cfg(rpd=100)
    score = _score_provider("groq", cfg, tracker, None)
    # quota_score = 45/90 = 0.5; latency_score = 0.5 → 0.7*0.5 + 0.3*0.5 = 0.5
    assert abs(score - 0.5) < 0.01


def test_score_fast_latency_raises_score():
    tracker = _make_tracker()
    cfg = _api_cfg(rpd=0)
    cache = {"fast": 500}  # 500 ms → latency_score = 1 - 500/5000 = 0.9
    score = _score_provider("fast", cfg, tracker, cache)
    # quota_score=1.0, latency_score=0.9 → 0.7*1.0 + 0.3*0.9 = 0.97
    assert abs(score - 0.97) < 0.01


def test_score_slow_latency_lowers_score():
    tracker = _make_tracker()
    cfg = _api_cfg(rpd=0)
    cache = {"slow": 4500}  # 4500 ms → latency_score = 1 - 4500/5000 = 0.1
    score = _score_provider("slow", cfg, tracker, cache)
    # 0.7*1.0 + 0.3*0.1 = 0.73
    assert abs(score - 0.73) < 0.01


def test_score_latency_beyond_5s_clamps_to_zero():
    tracker = _make_tracker()
    cfg = _api_cfg(rpd=0)
    cache = {"turtle": 9999}
    score = _score_provider("turtle", cfg, tracker, cache)
    # latency_score = max(0, 1 - 9999/5000) = 0 → 0.7*1.0 + 0.3*0 = 0.7
    assert abs(score - 0.7) < 0.01


def test_score_cli_provider_always_neutral_latency():
    tracker = _make_tracker()
    cfg = _cli_cfg()
    cache = {"copilot": 200}  # CLI: cache is ignored
    score_with_cache = _score_provider("copilot", cfg, tracker, cache)
    score_no_cache = _score_provider("copilot", cfg, tracker, None)
    # Both should be 0.7*1.0 + 0.3*0.5 = 0.85
    assert abs(score_with_cache - 0.85) < 0.01
    assert abs(score_no_cache - 0.85) < 0.01
    assert score_with_cache == score_no_cache


def test_score_missing_from_cache_gives_neutral():
    tracker = _make_tracker()
    cfg = _api_cfg(rpd=0)
    score = _score_provider("groq", cfg, tracker, {"other": 1000})
    # latency_score = 0.5 (not in cache) → 0.85
    assert abs(score - 0.85) < 0.01


# ---------------------------------------------------------------------------
# (b) pick_providers ordering by score
# ---------------------------------------------------------------------------

def test_pick_orders_faster_provider_first():
    providers = {
        "fast": {**_api_cfg(rpd=0), "max_privacy": "P2"},
        "slow": {**_api_cfg(rpd=0), "max_privacy": "P2"},
    }
    tracker = _make_tracker()
    cache = {"fast": 300, "slow": 4000}
    task = {"task": "docstrings", "sensitivity": "normal"}
    result = pick_providers(task, providers, tracker, latency_cache=cache)
    assert result == ["fast", "slow"]


def test_pick_orders_higher_quota_first():
    providers = {
        "full": {**_api_cfg(rpd=100), "max_privacy": "P2"},
        "low": {**_api_cfg(rpd=100), "max_privacy": "P2"},
    }
    # full: 90 remaining; low: 10 remaining
    tracker = _make_tracker({"full": 90, "low": 10})
    task = {"task": "docstrings", "sensitivity": "normal"}
    result = pick_providers(task, providers, tracker, latency_cache=None)
    assert result == ["full", "low"]


def test_pick_prefer_overrides_score():
    providers = {
        "fast": {**_api_cfg(rpd=0), "max_privacy": "P2"},
        "slow": {**_api_cfg(rpd=0), "max_privacy": "P2"},
    }
    tracker = _make_tracker()
    cache = {"fast": 300, "slow": 4000}
    task = {"task": "docstrings", "sensitivity": "normal", "prefer": ["slow"]}
    result = pick_providers(task, providers, tracker, latency_cache=cache)
    assert result[0] == "slow"
    assert result[1] == "fast"


def test_pick_no_cache_falls_back_gracefully():
    providers = {
        "a": {**_api_cfg(rpd=0), "max_privacy": "P2"},
        "b": {**_api_cfg(rpd=0), "max_privacy": "P2"},
    }
    tracker = _make_tracker()
    task = {"task": "docstrings", "sensitivity": "normal"}
    result = pick_providers(task, providers, tracker, latency_cache=None)
    assert set(result) == {"a", "b"}


# ---------------------------------------------------------------------------
# (c) save_verify_cache / load_verify_cache
# ---------------------------------------------------------------------------

def test_save_creates_json_file(tmp_path):
    results = [
        VerifyResult("groq", "ok", 400, "OK"),
        VerifyResult("cloudflare", "ok", 1200, "OK"),
    ]
    path = save_verify_cache(results, state_dir=tmp_path)
    assert path.exists()
    data = json.loads(path.read_text())
    assert data["groq"] == 400
    assert data["cloudflare"] == 1200


def test_save_excludes_failed_and_skipped(tmp_path):
    results = [
        VerifyResult("ok_one", "ok", 500, "OK"),
        VerifyResult("bad_one", "failed", None, "err"),
        VerifyResult("skip_one", "skipped", None, "disabled"),
    ]
    save_verify_cache(results, state_dir=tmp_path)
    data = json.loads((tmp_path / "verify_cache.json").read_text())
    assert "ok_one" in data
    assert "bad_one" not in data
    assert "skip_one" not in data


def test_save_excludes_ok_with_no_latency(tmp_path):
    results = [VerifyResult("cli_one", "ok", None, "OK")]
    save_verify_cache(results, state_dir=tmp_path)
    data = json.loads((tmp_path / "verify_cache.json").read_text())
    assert "cli_one" not in data


def test_load_returns_empty_if_missing(tmp_path):
    result = load_verify_cache(tmp_path)
    assert result == {}


def test_load_returns_saved_data(tmp_path):
    results = [VerifyResult("groq", "ok", 800, "OK")]
    save_verify_cache(results, state_dir=tmp_path)
    loaded = load_verify_cache(tmp_path)
    assert loaded["groq"] == 800


def test_load_handles_corrupt_file(tmp_path):
    (tmp_path / "verify_cache.json").write_text("not json{{{")
    result = load_verify_cache(tmp_path)
    assert result == {}
