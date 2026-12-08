"""Stage 26 — chunk_lines support in run_case / _run_chunked_json."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from fw.bench import run_case, _run_chunked_json, BenchResult
from fw.quota import QuotaTracker


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_case(cases_dir: Path, case_id: str, task: dict, gt: list | None = None) -> None:
    d = cases_dir / case_id
    d.mkdir(parents=True)
    (d / "case.json").write_text(json.dumps(task))
    if gt is not None:
        (d / "ground_truth.json").write_text(json.dumps(gt))


def _chunk_result(text: str = "", run_id_suffix: str = "000") -> MagicMock:
    r = MagicMock()
    r.run_id = f"20261208T000000{run_id_suffix}_extract_facts"
    r.status = "ok"
    r.error = ""
    r.tokens_in = 10
    r.tokens_out = 5
    r.validation_passed = True
    r.patch_path = None
    r.output_path = None  # set per test
    return r


# ---------------------------------------------------------------------------
# _run_chunked_json — unit tests
# ---------------------------------------------------------------------------

def test_run_chunked_json_merges_two_chunks(tmp_path):
    """Results from two chunks are concatenated into one list."""
    input_file = tmp_path / "input.md"
    # 10 lines: chunk_lines=5 → two chunks of 5 lines each
    input_file.write_text("\n".join(f"line {i}" for i in range(10)) + "\n")

    out1 = tmp_path / "out1.json"
    out1.write_text(json.dumps([{"type": "fact", "statement": "A", "quote": "line 0"}]))
    out2 = tmp_path / "out2.json"
    out2.write_text(json.dumps([{"type": "fact", "statement": "B", "quote": "line 5"}]))

    call_count = 0

    def fake_run_task(task, providers, tracker, state_dir):
        nonlocal call_count
        r = _chunk_result(run_id_suffix=f"00{call_count}")
        r.output_path = str(out1) if call_count == 0 else str(out2)
        call_count += 1
        return r

    task = {
        "task": "extract_facts",
        "files": [str(input_file)],
        "sensitivity": "P2",
        "only": "groq",
    }

    with (
        patch("fw.bench.run_task", side_effect=fake_run_task),
        patch("fw.bench._project_root", return_value=tmp_path),
    ):
        merged, tok_in, tok_out, latency, status, error, run_id = _run_chunked_json(
            task, chunk_lines=5,
            providers={}, tracker=QuotaTracker(db_path=tmp_path / "usage.db"),
            state_dir=tmp_path / "state",
        )

    assert call_count == 2
    assert merged == [
        {"type": "fact", "statement": "A", "quote": "line 0"},
        {"type": "fact", "statement": "B", "quote": "line 5"},
    ]
    assert tok_in == 20
    assert tok_out == 10
    assert status == "ok"


def test_run_chunked_json_partial_failure_still_returns_good_chunks(tmp_path):
    """If one chunk fails, results from successful chunks are still returned."""
    input_file = tmp_path / "input.md"
    input_file.write_text("\n".join(f"line {i}" for i in range(10)) + "\n")

    out1 = tmp_path / "out1.json"
    out1.write_text(json.dumps([{"type": "fact", "statement": "A", "quote": "q"}]))

    call_count = 0

    def fake_run_task(task, providers, tracker, state_dir):
        nonlocal call_count
        r = _chunk_result(run_id_suffix=f"00{call_count}")
        if call_count == 0:
            r.output_path = str(out1)
        else:
            r.status = "failed"
            r.error = "no json"
            r.output_path = None
        call_count += 1
        return r

    task = {
        "task": "extract_facts",
        "files": [str(input_file)],
        "sensitivity": "P2",
        "only": "groq",
    }

    with (
        patch("fw.bench.run_task", side_effect=fake_run_task),
        patch("fw.bench._project_root", return_value=tmp_path),
    ):
        merged, _, _, _, status, _, _ = _run_chunked_json(
            task, chunk_lines=5,
            providers={}, tracker=QuotaTracker(db_path=tmp_path / "usage.db"),
            state_dir=tmp_path / "state",
        )

    assert [{"type": "fact", "statement": "A", "quote": "q"}] == merged
    assert status == "failed"


def test_run_chunked_json_missing_file_returns_failure(tmp_path):
    task = {
        "task": "extract_facts",
        "files": ["nonexistent/input.md"],
        "sensitivity": "P2",
    }
    with patch("fw.bench._project_root", return_value=tmp_path):
        merged, _, _, _, status, error, _ = _run_chunked_json(
            task, chunk_lines=50,
            providers={}, tracker=QuotaTracker(db_path=tmp_path / "usage.db"),
            state_dir=tmp_path / "state",
        )
    assert merged is None
    assert status == "failed"
    assert "not found" in error


def test_run_chunked_json_no_files_returns_failure(tmp_path):
    task = {"task": "extract_facts", "files": [], "sensitivity": "P2"}
    with patch("fw.bench._project_root", return_value=tmp_path):
        merged, _, _, _, status, _, _ = _run_chunked_json(
            task, chunk_lines=50,
            providers={}, tracker=QuotaTracker(db_path=tmp_path / "usage.db"),
            state_dir=tmp_path / "state",
        )
    assert merged is None
    assert status == "failed"


# ---------------------------------------------------------------------------
# run_case — chunk_lines integration
# ---------------------------------------------------------------------------

def test_run_case_with_chunk_lines_produces_merged_output(tmp_path):
    """run_case with chunk_lines produces one BenchResult with merged precision/recall."""
    input_file = tmp_path / "bench" / "cases" / "s4_long_facts" / "input.md"
    input_file.parent.mkdir(parents=True)
    # 10 lines; ground truth quote is in line 7 (second chunk with chunk_lines=5)
    input_file.write_text(
        "line 0\nline 1\nline 2\nline 3\nline 4\n"
        "line 5\nspecial quote here\nline 7\nline 8\nline 9\n"
    )

    state_dir = tmp_path / "bench" / "state"
    outputs_dir = state_dir / "outputs"
    outputs_dir.mkdir(parents=True)

    # Chunk 1 output: nothing relevant
    # Chunk 2 output: contains the quote
    call_count = 0

    def fake_run_task(task, providers, tracker, state_dir):
        nonlocal call_count
        r = _chunk_result(run_id_suffix=f"00{call_count}")
        out = outputs_dir / f"chunk{call_count}.json"
        if call_count == 1:
            out.write_text(json.dumps([{"type": "fact", "statement": "X", "quote": "special quote here"}]))
        else:
            out.write_text(json.dumps([]))
        r.output_path = str(out)
        call_count += 1
        return r

    gt = [{"type": "fact", "statement": "X", "quote": "special quote here"}]

    cases_dir = tmp_path / "bench" / "cases"
    _make_case(cases_dir, "s4_long_chunked", {
        "task": "extract_facts",
        "files": ["bench/cases/s4_long_facts/input.md"],
        "sensitivity": "P2",
        "chunk_lines": 5,
    }, gt=gt)

    with (
        patch("fw.bench.run_task", side_effect=fake_run_task),
        patch("fw.bench.load_providers", return_value={}),
        patch("fw.bench.QuotaTracker"),
        patch("fw.bench._save_result"),
        patch("fw.bench._bench_state_dir", return_value=state_dir),
        patch("fw.bench._project_root", return_value=tmp_path),
        patch("fw.bench._cases_dir", return_value=cases_dir),
    ):
        results = run_case("s4_long_chunked", ["groq"])

    assert len(results) == 1
    r = results[0]
    # merged output has the quote; source text has it too → recall = 1.0
    assert r.recall == pytest.approx(1.0)
    assert r.precision == pytest.approx(1.0)
