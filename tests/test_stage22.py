"""Stage 22 — bench scorer improvements: line_tol=10, closest-match, code output_path."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from fw.bench import BenchResult, load_results, run_case, score_findings


# ---------------------------------------------------------------------------
# score_findings — default line_tol raised to 10
# ---------------------------------------------------------------------------

GT_4_BUGS = [
    {"line": 96, "severity": "error", "message": "bug A", "quote": "code A"},
    {"line": 106, "severity": "error", "message": "bug B", "quote": "code B"},
    {"line": 141, "severity": "error", "message": "bug C", "quote": "code C"},
    {"line": 200, "severity": "error", "message": "bug D", "quote": "code D"},
]


def test_score_findings_default_tol_is_10():
    """Default tolerance is 10; findings within 10 lines match."""
    findings = [
        {"line": 100},  # within 10 of GT 96 (gap=4) and GT 106 (gap=6)
        {"line": 115},  # within 10 of GT 106 (gap=9)
        {"line": 148},  # within 10 of GT 141 (gap=7)
        {"line": 209},  # within 10 of GT 200 (gap=9)
    ]
    precision, recall = score_findings(findings, GT_4_BUGS)
    assert precision == 1.0
    assert recall == 1.0


def test_score_findings_outside_tol_10_does_not_match():
    findings = [{"line": 85}]  # 96-85=11 > 10 — no match
    precision, recall = score_findings(findings, GT_4_BUGS)
    assert recall == 0.0


def test_score_findings_explicit_tol_3_still_works():
    """Callers can still pass a tighter tolerance."""
    findings = [{"line": 97}]  # within 3 of GT 96
    precision, recall = score_findings(findings, GT_4_BUGS, line_tol=3)
    assert recall == pytest.approx(0.25)


def test_score_findings_explicit_tol_3_misses_at_gap_5():
    """With tol=3, finding 5 lines off misses."""
    findings = [{"line": 101}]  # 101-96=5 > 3
    precision, recall = score_findings(findings, GT_4_BUGS, line_tol=3)
    assert recall == 0.0


# ---------------------------------------------------------------------------
# score_findings — closest-match algorithm
# ---------------------------------------------------------------------------

def test_closest_match_prefers_nearer_gt():
    """Finding at 103 is closer to GT 106 (d=3) than GT 96 (d=7) — should claim 106."""
    gt = [{"line": 96}, {"line": 106}]
    findings = [{"line": 103}]
    precision, recall = score_findings(findings, gt)
    # 1 finding, 1 match — recall = 0.5; precision = 1.0
    assert precision == 1.0
    assert recall == pytest.approx(0.5)


def test_closest_match_two_findings_two_adjacent_bugs():
    """Two findings, two adjacent GT bugs — each claims its closest."""
    gt = [{"line": 96}, {"line": 106}]
    findings = [{"line": 97}, {"line": 105}]  # 97→96 (d=1), 105→106 (d=1)
    precision, recall = score_findings(findings, gt)
    assert precision == 1.0
    assert recall == 1.0


def test_closest_match_one_finding_between_two_bugs():
    """Finding at 100 is between GT 96 (d=4) and GT 106 (d=6) — claims GT 96 (closer)."""
    gt = [{"line": 96}, {"line": 106}, {"line": 141}]
    findings = [
        {"line": 100},  # closest to 96 (d=4)
        {"line": 110},  # closest to 106 (d=4) after 96 is claimed
        {"line": 148},  # closest to 141 (d=7)
    ]
    precision, recall = score_findings(findings, gt)
    assert precision == 1.0
    assert recall == 1.0


def test_closest_match_no_double_claim():
    """Two findings that both prefer the same GT item — only one wins."""
    gt = [{"line": 100}]
    findings = [{"line": 101}, {"line": 102}]  # both close to GT 100
    precision, recall = score_findings(findings, gt)
    # Only one TP; second finding is false positive
    assert recall == 1.0
    assert precision == pytest.approx(0.5)


def test_score_findings_empty_findings():
    precision, recall = score_findings([], GT_4_BUGS)
    assert precision == 1.0  # no false positives
    assert recall == 0.0


def test_score_findings_empty_ground_truth():
    findings = [{"line": 100}]
    precision, recall = score_findings(findings, [])
    assert precision == 1.0
    assert recall == 1.0


def test_score_findings_finding_with_no_line_is_false_positive():
    gt = [{"line": 100}]
    findings = [{"message": "no line field"}]  # no line → can't match → false positive
    precision, recall = score_findings(findings, gt)
    assert precision == 0.0  # 1 finding, 0 TPs
    assert recall == 0.0


# ---------------------------------------------------------------------------
# BenchResult — output_path field
# ---------------------------------------------------------------------------

def test_benchresult_has_output_path_field():
    br = BenchResult(
        case_id="s3_seeded_review",
        provider="groq",
        run_id="test001",
        status="ok",
        validation_passed=True,
        tokens_in=100,
        tokens_out=50,
        latency_ms=1000,
        timestamp="2026-12-08T00:00:00+00:00",
        error="",
    )
    assert br.output_path is None


def test_benchresult_output_path_set():
    br = BenchResult(
        case_id="s3_seeded_review",
        provider="groq",
        run_id="test001",
        status="ok",
        validation_passed=True,
        tokens_in=100,
        tokens_out=50,
        latency_ms=1000,
        timestamp="2026-12-08T00:00:00+00:00",
        error="",
        output_path="/bench/state/patches/test001_patched.py",
    )
    assert br.output_path == "/bench/state/patches/test001_patched.py"


def test_load_results_tolerates_missing_output_path(tmp_path):
    """Old JSONL rows without output_path field load without error."""
    jsonl = tmp_path / "2026-12-06.jsonl"
    old_row = {
        "case_id": "s1_docstrings",
        "provider": "groq",
        "run_id": "old001",
        "status": "ok",
        "validation_passed": True,
        "tokens_in": 100,
        "tokens_out": 50,
        "latency_ms": 1000,
        "timestamp": "2026-12-06T00:00:00+00:00",
        "error": "",
        "precision": None,
        "recall": None,
        # output_path intentionally absent
    }
    jsonl.write_text(json.dumps(old_row) + "\n")
    results = load_results(tmp_path)
    assert len(results) == 1
    assert results[0].output_path is None


# ---------------------------------------------------------------------------
# run_case — code output_path persistence
# ---------------------------------------------------------------------------

def _make_fake_result(**kwargs):
    defaults = dict(
        run_id="test001",
        status="ok",
        validation_passed=True,
        tokens_in=10,
        tokens_out=5,
        output_path=None,
        patch_path=None,
        error="",
    )
    defaults.update(kwargs)
    return type("R", (), defaults)()


def test_run_case_code_output_path_set_from_patches(tmp_path):
    """When task is code and patch_path exists, output_path points to patched file."""
    state_dir = tmp_path / "state"
    patches_dir = state_dir / "patches"
    patches_dir.mkdir(parents=True)
    # Simulate make_patch having written the patched file
    patched_file = patches_dir / "test001_patched.py"
    patched_file.write_text("def foo(): pass\n")

    fake_result = _make_fake_result(
        patch_path=str(patches_dir / "test001.diff"),
    )

    with (
        patch("fw.bench.run_task", return_value=fake_result),
        patch("fw.bench.load_providers", return_value={}),
        patch("fw.bench.QuotaTracker"),
        patch("fw.bench._save_result"),
        patch("fw.bench._bench_state_dir", return_value=state_dir),
        patch("fw.bench._project_root", return_value=tmp_path),
        patch("fw.bench._cases_dir", return_value=tmp_path / "cases"),
    ):
        case_dir = tmp_path / "cases" / "s2_rename"
        case_dir.mkdir(parents=True)
        (case_dir / "case.json").write_text(json.dumps({
            "task": "rename",
            "files": ["bench/cases/s2_rename/input.py"],
            "sensitivity": "P2",
        }))
        # No ground_truth.json — no scoring expected

        results = run_case("s2_rename", ["groq"])

    assert len(results) == 1
    assert results[0].output_path == str(patched_file)


def test_run_case_code_output_path_none_when_patch_missing(tmp_path):
    """If patched file doesn't exist (validation failed), output_path is None."""
    state_dir = tmp_path / "state"
    (state_dir / "patches").mkdir(parents=True)

    fake_result = _make_fake_result(status="failed", patch_path=None)

    with (
        patch("fw.bench.run_task", return_value=fake_result),
        patch("fw.bench.load_providers", return_value={}),
        patch("fw.bench.QuotaTracker"),
        patch("fw.bench._save_result"),
        patch("fw.bench._bench_state_dir", return_value=state_dir),
        patch("fw.bench._project_root", return_value=tmp_path),
        patch("fw.bench._cases_dir", return_value=tmp_path / "cases"),
    ):
        case_dir = tmp_path / "cases" / "s2_rename"
        case_dir.mkdir(parents=True)
        (case_dir / "case.json").write_text(json.dumps({
            "task": "rename",
            "files": ["bench/cases/s2_rename/input.py"],
            "sensitivity": "P2",
        }))
        results = run_case("s2_rename", ["groq"])

    assert len(results) == 1
    assert results[0].output_path is None


# ---------------------------------------------------------------------------
# run_case — per-case score_line_tol override
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# run_case — quote-first scoring priority
# ---------------------------------------------------------------------------

def test_run_case_prefers_quote_scorer_when_gt_has_both_line_and_quote(tmp_path):
    """When GT has both 'line' and 'quote' fields, score_quotes is used (not score_findings).

    Seeded review providers report line numbers far off from ground truth but
    with correct verbatim quotes — quote matching gives accurate recall.
    """
    state_dir = tmp_path / "state"
    outputs_dir = state_dir / "outputs"
    outputs_dir.mkdir(parents=True)

    source_text = "while time.time() > deadline:\n    pass\nreturn min(children)\n"
    output_json = outputs_dir / "test001.json"
    # Provider found the bug by correct quote but reported wrong line number (line 55 vs GT 1)
    output_json.write_text(json.dumps([
        {"line": 55, "severity": "error", "quote": "while time.time() > deadline:"},
    ]))
    fake_result = _make_fake_result(output_path=str(output_json))

    gt = [
        {"line": 1, "severity": "error", "quote": "while time.time() > deadline:"},
        {"line": 3, "severity": "error", "quote": "return min(children)"},
    ]

    input_file = tmp_path / "bench" / "cases" / "s3_mixed" / "input.py"
    input_file.parent.mkdir(parents=True)
    input_file.write_text(source_text)

    with (
        patch("fw.bench.run_task", return_value=fake_result),
        patch("fw.bench.load_providers", return_value={}),
        patch("fw.bench.QuotaTracker"),
        patch("fw.bench._save_result"),
        patch("fw.bench._bench_state_dir", return_value=state_dir),
        patch("fw.bench._project_root", return_value=tmp_path),
        patch("fw.bench._cases_dir", return_value=tmp_path / "cases"),
    ):
        case_dir = tmp_path / "cases" / "s3_mixed"
        case_dir.mkdir(parents=True)
        (case_dir / "case.json").write_text(json.dumps({
            "task": "review",
            "files": ["bench/cases/s3_mixed/input.py"],
            "sensitivity": "P2",
        }))
        (case_dir / "ground_truth.json").write_text(json.dumps(gt))

        results = run_case("s3_mixed", ["groq"])

    assert len(results) == 1
    # Quote matched despite wrong line number — score_quotes gives recall=0.5, not 0.0
    assert results[0].precision == pytest.approx(1.0)
    assert results[0].recall == pytest.approx(0.5)


def test_run_case_respects_score_line_tol_from_case_json(tmp_path):
    """When case.json has score_line_tol=5, findings within 5 lines score; beyond do not."""
    state_dir = tmp_path / "state"
    state_dir.mkdir(parents=True)
    outputs_dir = state_dir / "outputs"
    outputs_dir.mkdir()

    output_json = outputs_dir / "test001.json"
    findings = [{"line": 101}]  # 5 lines from GT 96 → matches at tol=5; 11 from GT 106
    output_json.write_text(json.dumps(findings))

    fake_result = _make_fake_result(output_path=str(output_json))

    gt = [{"line": 96, "severity": "error", "message": "A"}]  # no quote — exercises score_findings path

    with (
        patch("fw.bench.run_task", return_value=fake_result),
        patch("fw.bench.load_providers", return_value={}),
        patch("fw.bench.QuotaTracker"),
        patch("fw.bench._save_result"),
        patch("fw.bench._bench_state_dir", return_value=state_dir),
        patch("fw.bench._project_root", return_value=tmp_path),
        patch("fw.bench._cases_dir", return_value=tmp_path / "cases"),
    ):
        case_dir = tmp_path / "cases" / "s3_tight"
        case_dir.mkdir(parents=True)
        (case_dir / "case.json").write_text(json.dumps({
            "task": "review",
            "files": ["bench/cases/s3_tight/input.py"],
            "sensitivity": "P2",
            "score_line_tol": 5,
        }))
        (case_dir / "ground_truth.json").write_text(json.dumps(gt))

        results = run_case("s3_tight", ["groq"])

    assert len(results) == 1
    # Finding at line 101 is exactly 5 from GT 96 (96+5=101 ≤ 5) → matches
    assert results[0].recall == pytest.approx(1.0)
    assert results[0].precision == pytest.approx(1.0)
