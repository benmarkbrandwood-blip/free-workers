"""Stage 15 — bench harness tests."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from fw.bench import (
    BenchResult,
    _cases_dir,
    _results_dir,
    list_cases,
    load_results,
    print_table,
    run_case,
)
from fw.runner import RunResult


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_run_result(status="ok", tokens_in=100, tokens_out=120, error="") -> RunResult:
    return RunResult(
        run_id="20260101T000000_docstrings",
        provider="groq",
        status=status,
        files=["bench/cases/s1_docstrings/input.py"],
        patch_path=None,
        validation_passed=(status == "ok"),
        validation_output="",
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        error=error,
    )


def _make_bench_result(**kw) -> BenchResult:
    defaults = dict(
        case_id="s1_docstrings",
        provider="groq",
        run_id="20260101T000000_docstrings",
        status="ok",
        validation_passed=True,
        tokens_in=100,
        tokens_out=120,
        latency_ms=800,
        timestamp="2026-01-01T00:00:00+00:00",
        error="",
    )
    defaults.update(kw)
    return BenchResult(**defaults)


# ---------------------------------------------------------------------------
# list_cases
# ---------------------------------------------------------------------------

def test_list_cases_empty(tmp_path):
    with patch("fw.bench._cases_dir", return_value=tmp_path / "cases"):
        assert list_cases() == []


def test_list_cases_finds_cases(tmp_path):
    cases = tmp_path / "cases"
    for name in ("s1_docstrings", "s2_rename"):
        (cases / name).mkdir(parents=True)
        (cases / name / "case.json").write_text("{}")
    with patch("fw.bench._cases_dir", return_value=cases):
        assert list_cases() == ["s1_docstrings", "s2_rename"]


def test_list_cases_ignores_dirs_without_case_json(tmp_path):
    cases = tmp_path / "cases"
    (cases / "s1_docstrings").mkdir(parents=True)
    (cases / "s1_docstrings" / "case.json").write_text("{}")
    (cases / "empty_dir").mkdir(parents=True)
    with patch("fw.bench._cases_dir", return_value=cases):
        assert list_cases() == ["s1_docstrings"]


# ---------------------------------------------------------------------------
# run_case
# ---------------------------------------------------------------------------

def _stub_case_dir(tmp_path) -> Path:
    case_dir = tmp_path / "cases" / "s1_docstrings"
    case_dir.mkdir(parents=True)
    task = {
        "task": "docstrings",
        "files": ["bench/cases/s1_docstrings/input.py"],
        "sensitivity": "P2",
        "validate": ["python -m py_compile bench/cases/s1_docstrings/input.py"],
    }
    (case_dir / "case.json").write_text(json.dumps(task))
    return tmp_path / "cases"


def test_run_case_ok(tmp_path):
    cases_dir = _stub_case_dir(tmp_path)
    state_dir = tmp_path / "state"
    results_dir = tmp_path / "results"

    mock_result = _make_run_result()

    with (
        patch("fw.bench._cases_dir", return_value=cases_dir),
        patch("fw.bench._bench_state_dir", return_value=state_dir),
        patch("fw.bench._results_dir", return_value=results_dir),
        patch("fw.bench.run_task", return_value=mock_result) as mock_run,
        patch("fw.bench.load_providers", return_value={"groq": {}}),
        patch("fw.bench.QuotaTracker"),
    ):
        results = run_case("s1_docstrings", ["groq"])

    assert len(results) == 1
    r = results[0]
    assert r.case_id == "s1_docstrings"
    assert r.provider == "groq"
    assert r.status == "ok"
    assert r.validation_passed is True
    assert r.tokens_in == 100
    assert r.tokens_out == 120


def test_run_case_pins_only_field(tmp_path):
    cases_dir = _stub_case_dir(tmp_path)
    state_dir = tmp_path / "state"
    results_dir = tmp_path / "results"

    mock_result = _make_run_result()

    with (
        patch("fw.bench._cases_dir", return_value=cases_dir),
        patch("fw.bench._bench_state_dir", return_value=state_dir),
        patch("fw.bench._results_dir", return_value=results_dir),
        patch("fw.bench.run_task", return_value=mock_result) as mock_run,
        patch("fw.bench.load_providers", return_value={"groq": {}}),
        patch("fw.bench.QuotaTracker"),
    ):
        run_case("s1_docstrings", ["groq"])

    called_task = mock_run.call_args[0][0]
    assert called_task["only"] == "groq"


def test_run_case_multiple_providers(tmp_path):
    cases_dir = _stub_case_dir(tmp_path)
    state_dir = tmp_path / "state"
    results_dir = tmp_path / "results"

    mock_result = _make_run_result()

    with (
        patch("fw.bench._cases_dir", return_value=cases_dir),
        patch("fw.bench._bench_state_dir", return_value=state_dir),
        patch("fw.bench._results_dir", return_value=results_dir),
        patch("fw.bench.run_task", return_value=mock_result) as mock_run,
        patch("fw.bench.load_providers", return_value={"groq": {}, "local_ollama": {}}),
        patch("fw.bench.QuotaTracker"),
    ):
        results = run_case("s1_docstrings", ["groq", "local_ollama"])

    assert len(results) == 2
    assert mock_run.call_count == 2
    pinned = [c[0][0]["only"] for c in mock_run.call_args_list]
    assert pinned == ["groq", "local_ollama"]


def test_run_case_no_providers_status(tmp_path):
    cases_dir = _stub_case_dir(tmp_path)
    state_dir = tmp_path / "state"
    results_dir = tmp_path / "results"

    mock_result = _make_run_result(status="no_providers", error="no eligible providers")

    with (
        patch("fw.bench._cases_dir", return_value=cases_dir),
        patch("fw.bench._bench_state_dir", return_value=state_dir),
        patch("fw.bench._results_dir", return_value=results_dir),
        patch("fw.bench.run_task", return_value=mock_result),
        patch("fw.bench.load_providers", return_value={}),
        patch("fw.bench.QuotaTracker"),
    ):
        results = run_case("s1_docstrings", ["disabled_provider"])

    assert results[0].status == "no_providers"
    assert results[0].error == "no eligible providers"


def test_run_case_saves_to_results_jsonl(tmp_path):
    cases_dir = _stub_case_dir(tmp_path)
    state_dir = tmp_path / "state"
    results_dir = tmp_path / "results"

    mock_result = _make_run_result()

    with (
        patch("fw.bench._cases_dir", return_value=cases_dir),
        patch("fw.bench._bench_state_dir", return_value=state_dir),
        patch("fw.bench._results_dir", return_value=results_dir),
        patch("fw.bench.run_task", return_value=mock_result),
        patch("fw.bench.load_providers", return_value={"groq": {}}),
        patch("fw.bench.QuotaTracker"),
    ):
        run_case("s1_docstrings", ["groq"])

    jsonl_files = list(results_dir.glob("*.jsonl"))
    assert len(jsonl_files) == 1
    lines = [l for l in jsonl_files[0].read_text().splitlines() if l.strip()]
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert row["case_id"] == "s1_docstrings"
    assert row["provider"] == "groq"
    assert row["status"] == "ok"


# ---------------------------------------------------------------------------
# load_results
# ---------------------------------------------------------------------------

def test_load_results_empty(tmp_path):
    assert load_results(tmp_path / "nope") == []


def test_load_results_roundtrip(tmp_path):
    rd = tmp_path / "results"
    rd.mkdir()
    br = _make_bench_result()
    p = rd / "2026-01-01.jsonl"
    p.write_text(json.dumps({
        "case_id": br.case_id, "provider": br.provider, "run_id": br.run_id,
        "status": br.status, "validation_passed": br.validation_passed,
        "tokens_in": br.tokens_in, "tokens_out": br.tokens_out,
        "latency_ms": br.latency_ms, "timestamp": br.timestamp, "error": br.error,
    }) + "\n")

    results = load_results(rd)
    assert len(results) == 1
    assert results[0].case_id == "s1_docstrings"
    assert results[0].tokens_out == 120


def test_load_results_multiple_days(tmp_path):
    rd = tmp_path / "results"
    rd.mkdir()
    for day in ("2026-01-01", "2026-01-02"):
        br = _make_bench_result(timestamp=f"{day}T00:00:00+00:00")
        row = json.dumps({
            "case_id": br.case_id, "provider": br.provider, "run_id": br.run_id,
            "status": br.status, "validation_passed": br.validation_passed,
            "tokens_in": br.tokens_in, "tokens_out": br.tokens_out,
            "latency_ms": br.latency_ms, "timestamp": br.timestamp, "error": br.error,
        })
        (rd / f"{day}.jsonl").write_text(row + "\n")

    results = load_results(rd)
    assert len(results) == 2


# ---------------------------------------------------------------------------
# print_table
# ---------------------------------------------------------------------------

def test_print_table_empty(capsys):
    print_table([])
    out = capsys.readouterr().out
    assert "No bench results" in out


def test_print_table_shows_rows(capsys):
    results = [_make_bench_result(), _make_bench_result(provider="local_ollama", status="failed")]
    print_table(results)
    out = capsys.readouterr().out
    assert "groq" in out
    assert "local_ollama" in out
    assert "ok" in out
    assert "failed" in out


# ---------------------------------------------------------------------------
# s1_docstrings case file exists and is valid
# ---------------------------------------------------------------------------

def test_s1_docstrings_case_exists():
    case_path = Path(__file__).parent.parent / "bench" / "cases" / "s1_docstrings" / "case.json"
    assert case_path.exists(), "bench/cases/s1_docstrings/case.json missing"
    task = json.loads(case_path.read_text())
    assert task["task"] == "docstrings"
    assert task["files"]
    assert task["validate"]


def test_s1_docstrings_input_compiles():
    input_path = Path(__file__).parent.parent / "bench" / "cases" / "s1_docstrings" / "input.py"
    assert input_path.exists(), "bench/cases/s1_docstrings/input.py missing"
    import py_compile
    py_compile.compile(str(input_path), doraise=True)


def test_s1_docstrings_input_line_count():
    input_path = Path(__file__).parent.parent / "bench" / "cases" / "s1_docstrings" / "input.py"
    lines = input_path.read_text().count("\n") + 1
    assert lines <= 40, f"input.py is {lines} lines — keep ≤40 so post-docstring output stays under truncation limit"
