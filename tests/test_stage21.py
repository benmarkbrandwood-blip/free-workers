"""Stage 21 — bench harness improvements: score_quotes and fw bench --stage/--all."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from fw.bench import BenchResult, run_stage, score_quotes


# ---------------------------------------------------------------------------
# score_quotes — unit tests
# ---------------------------------------------------------------------------

SOURCE = "The quick brown fox jumps over the lazy dog. The dog barked loudly."

GT_EXACT = [
    {"type": "fact", "statement": "fox action", "quote": "brown fox jumps"},
    {"type": "fact", "statement": "dog reaction", "quote": "dog barked loudly"},
]


def test_score_quotes_all_verbatim():
    output = [
        {"statement": "fox action", "quote": "brown fox jumps"},
        {"statement": "dog reaction", "quote": "dog barked loudly"},
    ]
    precision, recall = score_quotes(output, SOURCE, GT_EXACT)
    assert precision == 1.0
    assert recall == 1.0


def test_score_quotes_no_verbatim():
    output = [
        {"statement": "made up", "quote": "this text is not in the source at all"},
    ]
    precision, recall = score_quotes(output, SOURCE, GT_EXACT)
    assert precision == 0.0


def test_score_quotes_partial_verbatim():
    output = [
        {"statement": "real", "quote": "brown fox jumps"},
        {"statement": "invented", "quote": "completely fabricated text here"},
    ]
    precision, _ = score_quotes(output, SOURCE, GT_EXACT)
    assert precision == pytest.approx(0.5)


def test_score_quotes_recall_all_found():
    output = [
        {"quote": "brown fox jumps over the lazy dog"},
        {"quote": "The dog barked loudly."},
    ]
    _, recall = score_quotes(output, SOURCE, GT_EXACT)
    assert recall == 1.0


def test_score_quotes_recall_partial():
    output = [
        {"quote": "brown fox jumps"},
        # second GT quote ("dog barked loudly") not covered
    ]
    _, recall = score_quotes(output, SOURCE, GT_EXACT)
    assert recall == pytest.approx(0.5)


def test_score_quotes_empty_output():
    precision, recall = score_quotes([], SOURCE, GT_EXACT)
    assert precision == 1.0  # no false positives from empty output
    assert recall == 0.0


def test_score_quotes_empty_ground_truth():
    output = [{"quote": "brown fox jumps"}]
    precision, recall = score_quotes(output, SOURCE, [])
    assert recall == 1.0  # vacuously true


def test_score_quotes_missing_quote_field():
    output = [{"statement": "no quote field here"}]
    precision, recall = score_quotes(output, SOURCE, GT_EXACT)
    assert precision == 0.0  # item has no valid quote


def test_score_quotes_gt_item_no_quote_counts_as_matched():
    gt_no_quote = [{"type": "fact", "statement": "no quote"}]
    output = [{"statement": "something", "quote": "brown fox"}]
    _, recall = score_quotes(output, SOURCE, gt_no_quote)
    assert recall == 1.0


def test_score_quotes_substring_in_either_direction():
    # GT quote is a strict substring of output quote — should still match
    output = [{"quote": "The quick brown fox jumps over"}]
    gt = [{"quote": "brown fox jumps"}]
    _, recall = score_quotes(output, SOURCE, gt)
    assert recall == 1.0


def test_score_quotes_output_substring_of_gt():
    # Output quote is a strict substring of GT quote — should still match
    output = [{"quote": "fox jumps"}]
    gt = [{"quote": "brown fox jumps over"}]
    _, recall = score_quotes(output, SOURCE, gt)
    assert recall == 1.0


# ---------------------------------------------------------------------------
# run_case — quote scoring integration
# ---------------------------------------------------------------------------

def _make_bench_result(**kwargs) -> BenchResult:
    defaults = dict(
        case_id="s4_extract_facts",
        provider="groq",
        run_id="test001",
        status="ok",
        validation_passed=True,
        tokens_in=100,
        tokens_out=50,
        latency_ms=1000,
        timestamp="2026-12-08T00:00:00+00:00",
        error="",
        precision=None,
        recall=None,
    )
    defaults.update(kwargs)
    return BenchResult(**defaults)


def test_run_case_triggers_quote_scoring(tmp_path):
    """When ground truth has 'quote' fields and output is a list, score_quotes is called."""
    from fw.bench import _cases_dir, _project_root, run_case

    # Mock run_task to return a fake result that has an output_path
    output_json = tmp_path / "output.json"
    output_json.write_text(json.dumps([
        {"type": "fact", "statement": "x", "quote": "brown fox jumps"},
    ]))

    fake_result = type("R", (), {
        "run_id": "test001",
        "status": "ok",
        "validation_passed": True,
        "tokens_in": 10,
        "tokens_out": 5,
        "output_path": str(output_json),
        "error": "",
    })()

    gt = [{"type": "fact", "statement": "x", "quote": "brown fox jumps"}]
    source = "The quick brown fox jumps over the lazy dog."

    with (
        patch("fw.bench.run_task", return_value=fake_result),
        patch("fw.bench.load_providers", return_value={}),
        patch("fw.bench.QuotaTracker"),
        patch("fw.bench._save_result"),
        patch("fw.bench._cases_dir", return_value=tmp_path / "cases"),
        patch("fw.bench._bench_state_dir", return_value=tmp_path / "state"),
        patch("fw.bench._project_root", return_value=tmp_path),
    ):
        # Set up case dir with case.json, ground_truth.json, and input file
        case_dir = tmp_path / "cases" / "s4_extract_facts"
        case_dir.mkdir(parents=True)
        input_file = tmp_path / "bench" / "cases" / "s4_extract_facts" / "input.txt"
        input_file.parent.mkdir(parents=True)
        input_file.write_text(source)
        (case_dir / "case.json").write_text(json.dumps({
            "task": "extract_facts",
            "files": ["bench/cases/s4_extract_facts/input.txt"],
            "sensitivity": "P2",
        }))
        (case_dir / "ground_truth.json").write_text(json.dumps(gt))

        results = run_case("s4_extract_facts", ["groq"])

    assert len(results) == 1
    assert results[0].precision == 1.0
    assert results[0].recall == 1.0


# ---------------------------------------------------------------------------
# run_stage — unit tests
# ---------------------------------------------------------------------------

def _fake_run_case(case_id, provider_names, repeats=1):
    return [_make_bench_result(case_id=case_id, provider=p) for p in provider_names]


def test_run_stage_filters_by_prefix():
    with patch("fw.bench.list_cases", return_value=["s3_foo", "s3_bar", "s4_baz"]):
        with patch("fw.bench.run_case", side_effect=_fake_run_case):
            results = run_stage("s3", ["groq"])
    case_ids = {r.case_id for r in results}
    assert case_ids == {"s3_foo", "s3_bar"}
    assert "s4_baz" not in case_ids


def test_run_stage_empty_prefix_runs_all():
    with patch("fw.bench.list_cases", return_value=["s3_foo", "s4_bar", "s5_baz"]):
        with patch("fw.bench.run_case", side_effect=_fake_run_case):
            results = run_stage("", ["groq"])
    assert len(results) == 3


def test_run_stage_nonexistent_prefix_returns_empty():
    with patch("fw.bench.list_cases", return_value=["s3_foo", "s4_bar"]):
        with patch("fw.bench.run_case", side_effect=_fake_run_case):
            results = run_stage("s9", ["groq"])
    assert results == []


def test_run_stage_multiple_providers():
    with patch("fw.bench.list_cases", return_value=["s3_foo"]):
        with patch("fw.bench.run_case", side_effect=_fake_run_case):
            results = run_stage("s3", ["groq", "gemini_free"])
    assert len(results) == 2
    providers = {r.provider for r in results}
    assert providers == {"groq", "gemini_free"}


def test_run_stage_aggregates_all_results():
    with patch("fw.bench.list_cases", return_value=["s3_foo", "s3_bar"]):
        with patch("fw.bench.run_case", side_effect=_fake_run_case):
            results = run_stage("s3", ["groq"])
    assert len(results) == 2


# ---------------------------------------------------------------------------
# CLI — --stage and --all flags exist
# ---------------------------------------------------------------------------

def test_bench_parser_has_stage_flag():
    import argparse
    import sys
    from fw.cli import main
    # Import the parser directly by parsing known args
    # We test by checking the help string includes --stage
    import subprocess
    r = subprocess.run(
        [sys.executable, "-m", "fw.cli", "bench", "--help"],
        capture_output=True, text=True,
    )
    assert "--stage" in r.stdout
    assert "--all" in r.stdout
