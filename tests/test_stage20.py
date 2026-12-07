"""Stage 20 — Stage 7 bench infrastructure: rename_cross_file, add_option, fix_defect."""

from __future__ import annotations

import json
import py_compile
import re
from pathlib import Path

import pytest

from fw.tasks import build_messages, get_output_kind

BENCH_CASES = Path(__file__).parent.parent / "bench" / "cases"
STAGE7_CASES = [
    "s7_rename_cross_file",
    "s7_add_option",
    "s7_fix_defect",
]

_PLACEHOLDER_RE = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}")


# ---------------------------------------------------------------------------
# _OUTPUT_KIND — custom task types default to "code"
# ---------------------------------------------------------------------------

def test_get_output_kind_add_option_defaults_to_code():
    assert get_output_kind("add_option") == "code"


def test_get_output_kind_fix_defect_defaults_to_code():
    assert get_output_kind("fix_defect") == "code"


# ---------------------------------------------------------------------------
# bench case files exist and are well-formed
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("case_id", STAGE7_CASES)
def test_case_json_exists(case_id):
    p = BENCH_CASES / case_id / "case.json"
    assert p.exists(), f"{case_id}/case.json missing"
    task = json.loads(p.read_text())
    assert "task" in task
    assert "sensitivity" in task


def test_rename_cross_file_has_from_and_to_name():
    task = json.loads((BENCH_CASES / "s7_rename_cross_file" / "case.json").read_text())
    assert task.get("from_name") == "compute_moving_avg"
    assert task.get("to_name") == "compute_rolling_mean"


def test_rename_cross_file_has_instructions_with_test_file():
    task = json.loads((BENCH_CASES / "s7_rename_cross_file" / "case.json").read_text())
    instructions = task.get("instructions", "")
    # Test file should be embedded inline
    assert "test_signal_utils.py" in instructions
    assert "compute_moving_avg" in instructions


def test_rename_cross_file_has_output_placeholder_in_validate():
    task = json.loads((BENCH_CASES / "s7_rename_cross_file" / "case.json").read_text())
    assert any("{output}" in cmd for cmd in task.get("validate", []))


def test_rename_cross_file_input_compiles():
    p = BENCH_CASES / "s7_rename_cross_file" / "signal_utils.py"
    assert p.exists()
    py_compile.compile(str(p), doraise=True)


def test_rename_cross_file_input_contains_old_name():
    source = (BENCH_CASES / "s7_rename_cross_file" / "signal_utils.py").read_text()
    assert "compute_moving_avg" in source


def test_add_option_input_compiles():
    p = BENCH_CASES / "s7_add_option" / "input.py"
    assert p.exists()
    py_compile.compile(str(p), doraise=True)


def test_add_option_input_has_argparse():
    source = (BENCH_CASES / "s7_add_option" / "input.py").read_text()
    assert "argparse" in source


def test_add_option_has_instructions():
    task = json.loads((BENCH_CASES / "s7_add_option" / "case.json").read_text())
    assert "instructions" in task
    assert "--count-only" in task["instructions"]


def test_add_option_has_output_placeholder_in_validate():
    task = json.loads((BENCH_CASES / "s7_add_option" / "case.json").read_text())
    assert any("{output}" in cmd for cmd in task.get("validate", []))


def test_fix_defect_reuses_s3_input():
    task = json.loads((BENCH_CASES / "s7_fix_defect" / "case.json").read_text())
    files = task.get("files", [])
    assert len(files) == 1
    assert "s3_seeded_review" in files[0]


def test_fix_defect_has_instructions_with_line_hint():
    task = json.loads((BENCH_CASES / "s7_fix_defect" / "case.json").read_text())
    assert "instructions" in task
    assert "141" in task["instructions"]


def test_fix_defect_has_output_placeholder_in_validate():
    task = json.loads((BENCH_CASES / "s7_fix_defect" / "case.json").read_text())
    assert any("{output}" in cmd for cmd in task.get("validate", []))


def test_fix_defect_input_contains_seeded_bug():
    task = json.loads((BENCH_CASES / "s7_fix_defect" / "case.json").read_text())
    input_path = Path(__file__).parent.parent / task["files"][0]
    source = input_path.read_text()
    assert "math.sqrt(node.visits)" in source


def test_add_option_task_type_not_in_registered_templates():
    from fw.tasks import _TASK_INSTRUCTIONS
    task = json.loads((BENCH_CASES / "s7_add_option" / "case.json").read_text())
    assert task["task"] not in _TASK_INSTRUCTIONS


def test_fix_defect_task_type_not_in_registered_templates():
    from fw.tasks import _TASK_INSTRUCTIONS
    task = json.loads((BENCH_CASES / "s7_fix_defect" / "case.json").read_text())
    assert task["task"] not in _TASK_INSTRUCTIONS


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


@pytest.mark.parametrize("case_id", STAGE7_CASES)
def test_no_unresolved_placeholders(case_id):
    task, content = _load_task_with_content(case_id)
    msgs = build_messages(task, content)
    user_content = msgs[1]["content"]
    # Only check the instruction portion — file content is raw source, not a template
    instruction_part = user_content.split("\n\n```\n")[0]
    m = _PLACEHOLDER_RE.search(instruction_part)
    assert m is None, f"unresolved placeholder in {case_id} instruction: {m.group()!r}"


# ---------------------------------------------------------------------------
# build_messages — content checks
# ---------------------------------------------------------------------------

def test_rename_cross_file_uses_code_system_prompt():
    task, content = _load_task_with_content("s7_rename_cross_file")
    msgs = build_messages(task, content)
    assert "fenced code block" in msgs[0]["content"]


def test_rename_cross_file_old_name_in_user_content():
    task, content = _load_task_with_content("s7_rename_cross_file")
    msgs = build_messages(task, content)
    assert "compute_moving_avg" in msgs[1]["content"]
    assert "compute_rolling_mean" in msgs[1]["content"]


def test_rename_cross_file_embedded_test_file_in_user_content():
    task, content = _load_task_with_content("s7_rename_cross_file")
    msgs = build_messages(task, content)
    # The embedded test file content must appear in the prompt
    assert "test_signal_utils.py" in msgs[1]["content"]
    assert "pytest.raises" in msgs[1]["content"]


def test_rename_cross_file_signal_utils_content_in_user_content():
    task, content = _load_task_with_content("s7_rename_cross_file")
    msgs = build_messages(task, content)
    assert "compute_std" in msgs[1]["content"]
    assert "find_crossings" in msgs[1]["content"]


def test_add_option_instructions_in_user_content():
    task, content = _load_task_with_content("s7_add_option")
    msgs = build_messages(task, content)
    assert "--count-only" in msgs[1]["content"]


def test_add_option_input_in_user_content():
    task, content = _load_task_with_content("s7_add_option")
    msgs = build_messages(task, content)
    assert "argparse" in msgs[1]["content"]
    assert "errors-only" in msgs[1]["content"]


def test_fix_defect_instructions_in_user_content():
    task, content = _load_task_with_content("s7_fix_defect")
    msgs = build_messages(task, content)
    assert "141" in msgs[1]["content"]


def test_fix_defect_seeded_bug_in_user_content():
    task, content = _load_task_with_content("s7_fix_defect")
    msgs = build_messages(task, content)
    assert "math.sqrt(node.visits)" in msgs[1]["content"]
