"""Stage 19 — Stage 6 bench infrastructure: erc_triage, bom_review, klipper_audit, rc_filter."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from fw.tasks import build_messages, get_output_kind

BENCH_CASES = Path(__file__).parent.parent / "bench" / "cases"
STAGE6_CASES = [
    "s6_erc_triage",
    "s6_bom_review",
    "s6_klipper_audit",
    "s6_rc_filter",
]

_PLACEHOLDER_RE = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}")


# ---------------------------------------------------------------------------
# _OUTPUT_KIND
# ---------------------------------------------------------------------------

def test_get_output_kind_triage():
    assert get_output_kind("triage") == "json"


def test_get_output_kind_audit_checklist():
    assert get_output_kind("audit_checklist") == "json"


def test_get_output_kind_rc_filter_defaults_to_code():
    # rc_filter is not registered — unknown types default to "code"
    assert get_output_kind("rc_filter") == "code"


# ---------------------------------------------------------------------------
# bench case files exist and are well-formed
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("case_id", STAGE6_CASES)
def test_case_json_exists(case_id):
    p = BENCH_CASES / case_id / "case.json"
    assert p.exists(), f"{case_id}/case.json missing"
    task = json.loads(p.read_text())
    assert "task" in task
    assert "sensitivity" in task


def test_erc_triage_has_no_files():
    task = json.loads((BENCH_CASES / "s6_erc_triage" / "case.json").read_text())
    assert task.get("files", []) == []


def test_erc_triage_has_items_field():
    task = json.loads((BENCH_CASES / "s6_erc_triage" / "case.json").read_text())
    assert "items" in task
    items = task["items"]
    assert isinstance(items, str) and len(items) > 0


def test_erc_triage_ground_truth_valid():
    gt_path = BENCH_CASES / "s6_erc_triage" / "ground_truth.json"
    assert gt_path.exists()
    gt = json.loads(gt_path.read_text())
    assert isinstance(gt, list)
    assert len(gt) == 6
    valid_verdicts = {"real", "false_positive", "unsure"}
    for entry in gt:
        assert "id" in entry
        assert "verdict" in entry
        assert entry["verdict"] in valid_verdicts


def test_erc_triage_ground_truth_ids_sequential():
    gt = json.loads((BENCH_CASES / "s6_erc_triage" / "ground_truth.json").read_text())
    ids = [entry["id"] for entry in gt]
    assert ids == list(range(1, len(ids) + 1))


def test_bom_review_input_csv_exists():
    csv_path = BENCH_CASES / "s6_bom_review" / "input.csv"
    assert csv_path.exists()
    rows = csv_path.read_text().splitlines()
    assert len(rows) >= 3  # header + at least 2 data rows


def test_bom_review_has_checklist_field():
    task = json.loads((BENCH_CASES / "s6_bom_review" / "case.json").read_text())
    assert "checklist" in task
    assert isinstance(task["checklist"], str) and len(task["checklist"]) > 0


def test_klipper_audit_input_cfg_exists():
    cfg_path = BENCH_CASES / "s6_klipper_audit" / "input.cfg"
    assert cfg_path.exists()
    content = cfg_path.read_text()
    assert "[extruder]" in content


def test_klipper_audit_has_checklist_field():
    task = json.loads((BENCH_CASES / "s6_klipper_audit" / "case.json").read_text())
    assert "checklist" in task
    assert isinstance(task["checklist"], str) and len(task["checklist"]) > 0


def test_rc_filter_has_no_files():
    task = json.loads((BENCH_CASES / "s6_rc_filter" / "case.json").read_text())
    assert task.get("files", []) == []


def test_rc_filter_has_instructions_field():
    task = json.loads((BENCH_CASES / "s6_rc_filter" / "case.json").read_text())
    assert "instructions" in task
    assert isinstance(task["instructions"], str) and len(task["instructions"]) > 0


def test_rc_filter_has_output_placeholder_in_validate():
    task = json.loads((BENCH_CASES / "s6_rc_filter" / "case.json").read_text())
    assert any("{output}" in cmd for cmd in task.get("validate", []))


def test_rc_filter_task_type_not_in_registered_templates():
    from fw.tasks import _TASK_INSTRUCTIONS
    task = json.loads((BENCH_CASES / "s6_rc_filter" / "case.json").read_text())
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


@pytest.mark.parametrize("case_id", STAGE6_CASES)
def test_no_unresolved_placeholders(case_id):
    task, content = _load_task_with_content(case_id)
    msgs = build_messages(task, content)
    user_content = msgs[1]["content"]
    m = _PLACEHOLDER_RE.search(user_content)
    assert m is None, f"unresolved placeholder in {case_id} user content: {m.group()!r}"


# ---------------------------------------------------------------------------
# build_messages — custom instructions fallback (the critical Stage 6 test)
# ---------------------------------------------------------------------------

def test_rc_filter_uses_custom_instructions():
    """Unknown task type falls back to task['instructions'] — not a registered template."""
    task, content = _load_task_with_content("s6_rc_filter")
    msgs = build_messages(task, content)
    user_content = msgs[1]["content"]
    # Key phrases from the instructions field must appear verbatim
    assert "E24" in user_content
    assert "f_c = 1000" in user_content


def test_rc_filter_uses_code_system_prompt():
    task, content = _load_task_with_content("s6_rc_filter")
    msgs = build_messages(task, content)
    # output kind "code" → fenced code block system prompt
    assert "fenced code block" in msgs[0]["content"]


def test_erc_triage_uses_json_system_prompt():
    task, content = _load_task_with_content("s6_erc_triage")
    msgs = build_messages(task, content)
    assert "JSON" in msgs[0]["content"]


def test_erc_triage_items_in_user_content():
    task, content = _load_task_with_content("s6_erc_triage")
    msgs = build_messages(task, content)
    assert "GPIO_OUT" in msgs[1]["content"]
    assert "PWR_FLAG" in msgs[1]["content"]


def test_bom_review_checklist_in_user_content():
    task, content = _load_task_with_content("s6_bom_review")
    msgs = build_messages(task, content)
    # checklist items substituted into template
    assert "Value field" in msgs[1]["content"]
    assert "Footprint field" in msgs[1]["content"]


def test_bom_review_csv_content_in_user_content():
    task, content = _load_task_with_content("s6_bom_review")
    msgs = build_messages(task, content)
    # the input.csv content is appended
    assert "LM358" in msgs[1]["content"]


def test_klipper_audit_cfg_content_in_user_content():
    task, content = _load_task_with_content("s6_klipper_audit")
    msgs = build_messages(task, content)
    assert "unknown_key" in msgs[1]["content"]
    assert "[extruder]" in msgs[1]["content"]
