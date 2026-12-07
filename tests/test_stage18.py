"""Stage 18 — Stage 5 bench infrastructure: gen_fixture, filter_boilerplate, peak_detector_tests, log_summarise."""

from __future__ import annotations

import json
import py_compile
import re
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from fw.tasks import build_messages, get_output_kind

BENCH_CASES = Path(__file__).parent.parent / "bench" / "cases"
STAGE5_CASES = [
    "s5_gen_fixture",
    "s5_filter_boilerplate",
    "s5_peak_detector_tests",
    "s5_log_summarise",
]

_PLACEHOLDER_RE = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}")


# ---------------------------------------------------------------------------
# _OUTPUT_KIND — new kinds
# ---------------------------------------------------------------------------

def test_get_output_kind_gen_fixture():
    assert get_output_kind("gen_fixture") == "code"


def test_get_output_kind_log_summarise():
    assert get_output_kind("log_summarise") == "json"


# ---------------------------------------------------------------------------
# bench case files exist and are well-formed
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("case_id", STAGE5_CASES)
def test_case_json_exists(case_id):
    p = BENCH_CASES / case_id / "case.json"
    assert p.exists(), f"{case_id}/case.json missing"
    task = json.loads(p.read_text())
    assert "task" in task
    assert "sensitivity" in task


def test_gen_fixture_has_no_files():
    task = json.loads((BENCH_CASES / "s5_gen_fixture" / "case.json").read_text())
    assert task.get("files", []) == []


def test_gen_fixture_has_output_placeholder_in_validate():
    task = json.loads((BENCH_CASES / "s5_gen_fixture" / "case.json").read_text())
    assert any("{output}" in cmd for cmd in task.get("validate", []))


def test_peak_detector_tests_has_output_placeholder_in_validate():
    task = json.loads((BENCH_CASES / "s5_peak_detector_tests" / "case.json").read_text())
    assert any("{output}" in cmd for cmd in task.get("validate", []))


def test_s5_filter_boilerplate_input_compiles():
    input_path = BENCH_CASES / "s5_filter_boilerplate" / "input.py"
    assert input_path.exists()
    py_compile.compile(str(input_path), doraise=True)


def test_s5_filter_boilerplate_input_has_no_docstrings():
    source = (BENCH_CASES / "s5_filter_boilerplate" / "input.py").read_text()
    assert '"""' not in source
    assert "'''" not in source


def test_s5_peak_detector_tests_input_compiles():
    input_path = BENCH_CASES / "s5_peak_detector_tests" / "input.py"
    assert input_path.exists()
    py_compile.compile(str(input_path), doraise=True)


def test_s5_log_summarise_ground_truth_valid():
    gt_path = BENCH_CASES / "s5_log_summarise" / "ground_truth.json"
    assert gt_path.exists()
    gt = json.loads(gt_path.read_text())
    assert isinstance(gt, dict)
    for key in ("pass", "fail", "anomaly", "missing_step"):
        assert key in gt, f"missing key: {key!r}"
        assert isinstance(gt[key], int)


def test_s5_log_summarise_input_has_expected_entries():
    source = (BENCH_CASES / "s5_log_summarise" / "input.txt").read_text()
    gt = json.loads((BENCH_CASES / "s5_log_summarise" / "ground_truth.json").read_text())
    assert source.count("[PASS]") == gt["pass"]
    assert source.count("[FAIL]") == gt["fail"]
    assert source.count("[ANOMALY]") == gt["anomaly"]


# ---------------------------------------------------------------------------
# build_messages — no unresolved placeholders
# ---------------------------------------------------------------------------

def _load_task_with_content(case_id: str) -> tuple[dict, str]:
    task = json.loads((BENCH_CASES / case_id / "case.json").read_text())
    files = task.get("files", [])
    if files:
        input_path = Path(__file__).parent.parent / files[0]
        content = input_path.read_text()
    else:
        content = ""
    return task, content


@pytest.mark.parametrize("case_id", STAGE5_CASES)
def test_no_unresolved_placeholders(case_id):
    task, content = _load_task_with_content(case_id)
    msgs = build_messages(task, content)
    user_content = msgs[1]["content"]
    m = _PLACEHOLDER_RE.search(user_content)
    assert m is None, f"unresolved placeholder in {case_id} user content: {m.group()!r}"


def test_gen_fixture_uses_code_system_prompt():
    task, content = _load_task_with_content("s5_gen_fixture")
    msgs = build_messages(task, content)
    assert "fenced code block" in msgs[0]["content"]


def test_gen_fixture_user_content_mentions_numpy():
    task, content = _load_task_with_content("s5_gen_fixture")
    msgs = build_messages(task, content)
    assert "numpy" in msgs[1]["content"]


def test_gen_fixture_user_content_mentions_heart_rate():
    task, content = _load_task_with_content("s5_gen_fixture")
    msgs = build_messages(task, content)
    assert "heart_rate_bpm" in msgs[1]["content"]


def test_log_summarise_uses_json_system_prompt():
    task, content = _load_task_with_content("s5_log_summarise")
    msgs = build_messages(task, content)
    assert "JSON" in msgs[0]["content"]


def test_log_summarise_input_in_user_content():
    task, content = _load_task_with_content("s5_log_summarise")
    msgs = build_messages(task, content)
    assert "ECG_DEV_001" in msgs[1]["content"]


# ---------------------------------------------------------------------------
# _validate — {output} placeholder substitution
# ---------------------------------------------------------------------------

def test_validate_output_placeholder_substituted(tmp_path):
    """Commands using {output} receive the temp file path, not the literal string."""
    from fw.runner import _validate

    task = {
        "validate": ["python -m py_compile {output}"],
        "sensitivity": "P2",
    }
    patched = "x = 1\n"
    with patch("fw.runner._load_allow_prefixes", return_value=["python -m py_compile"]):
        passed, msg = _validate(task, file_path=None, patched=patched, allow_prefixes=["python -m py_compile"])
    assert passed, f"py_compile should pass for valid Python: {msg}"


def test_validate_output_placeholder_no_file_path(tmp_path):
    """When file_path is None, {output} still resolves to the generated content's tmp path."""
    from fw.runner import _validate

    task = {"validate": ["python -m py_compile {output}"]}
    patched = "def foo(): pass\n"
    passed, msg = _validate(task, file_path=None, patched=patched, allow_prefixes=["python -m py_compile"])
    assert passed, f"expected pass, got: {msg}"


def test_validate_output_placeholder_bad_syntax_fails(tmp_path):
    """py_compile via {output} fails on syntactically invalid code."""
    from fw.runner import _validate

    task = {"validate": ["python -m py_compile {output}"]}
    patched = "def foo(: pass\n"  # syntax error
    passed, msg = _validate(task, file_path=None, patched=patched, allow_prefixes=["python -m py_compile"])
    assert not passed


def test_validate_existing_path_substitution_still_works(tmp_path):
    """Existing cases that use the original file path in validate still work (no regression)."""
    from fw.runner import _validate

    # Simulate a 'docstrings' case where the validate command references the input file
    input_py = tmp_path / "input.py"
    input_py.write_text("def foo(): pass\n")
    task = {"validate": [f"python -m py_compile {input_py}"]}
    patched = "def foo():\n    '''A docstring.'''\n    pass\n"
    passed, msg = _validate(task, file_path=input_py, patched=patched, allow_prefixes=["python -m py_compile"])
    assert passed, f"expected pass: {msg}"


def test_validate_output_takes_priority_over_file_path(tmp_path):
    """{output} substitution wins even when file_path is provided."""
    from fw.runner import _validate

    input_py = tmp_path / "input.py"
    input_py.write_text("def original(): pass\n")
    task = {"validate": ["python -m py_compile {output}"]}
    patched = "def generated(): pass\n"
    passed, msg = _validate(task, file_path=input_py, patched=patched, allow_prefixes=["python -m py_compile"])
    assert passed, f"expected pass: {msg}"
