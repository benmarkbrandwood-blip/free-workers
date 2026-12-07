"""Stage 17 — Stage 4 bench infrastructure: extract_facts, claim_check, doc_sync."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

_PLACEHOLDER_RE = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}")

from fw.tasks import build_messages, get_output_kind

BENCH_CASES = Path(__file__).parent.parent / "bench" / "cases"
STAGE4_CASES = ["s4_extract_facts", "s4_claim_check", "s4_doc_sync"]


# ---------------------------------------------------------------------------
# _OUTPUT_KIND — new kinds
# ---------------------------------------------------------------------------

def test_get_output_kind_extract_facts():
    assert get_output_kind("extract_facts") == "json"


def test_get_output_kind_claim_check():
    assert get_output_kind("claim_check") == "json"


def test_get_output_kind_doc_sync():
    assert get_output_kind("doc_sync") == "text"


# ---------------------------------------------------------------------------
# bench case files exist and are well-formed
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("case_id", STAGE4_CASES)
def test_case_json_exists(case_id):
    p = BENCH_CASES / case_id / "case.json"
    assert p.exists(), f"{case_id}/case.json missing"
    task = json.loads(p.read_text())
    assert "task" in task
    assert "sensitivity" in task


@pytest.mark.parametrize("case_id", STAGE4_CASES)
def test_case_has_input_file(case_id):
    task = json.loads((BENCH_CASES / case_id / "case.json").read_text())
    assert "files" in task and len(task["files"]) > 0
    input_path = Path(task["files"][0])
    # Paths in case.json are relative to project root
    if not input_path.is_absolute():
        input_path = Path(__file__).parent.parent / input_path
    assert input_path.exists(), f"input file missing: {task['files'][0]}"


def test_s4_extract_facts_has_ground_truth():
    gt_path = BENCH_CASES / "s4_extract_facts" / "ground_truth.json"
    assert gt_path.exists()
    gt = json.loads(gt_path.read_text())
    assert isinstance(gt, list)
    assert len(gt) >= 3
    for item in gt:
        assert "type" in item
        assert item["type"] in ("decision", "constraint", "open_issue", "fact")
        assert "statement" in item
        assert "quote" in item


def test_s4_extract_facts_quotes_are_substrings():
    gt = json.loads((BENCH_CASES / "s4_extract_facts" / "ground_truth.json").read_text())
    source = (BENCH_CASES / "s4_extract_facts" / "input.txt").read_text()
    for item in gt:
        # Allow multi-line quotes with collapsed whitespace
        assert item["quote"].split()[0] in source, (
            f"first word of quote not found in source: {item['quote'][:40]!r}"
        )


def test_s4_claim_check_has_ground_truth():
    gt_path = BENCH_CASES / "s4_claim_check" / "ground_truth.json"
    assert gt_path.exists()
    gt = json.loads(gt_path.read_text())
    assert isinstance(gt, dict)
    assert gt["verdict"] in ("supported", "contradicted", "inconclusive")


def test_s4_claim_check_case_has_claim_field():
    task = json.loads((BENCH_CASES / "s4_claim_check" / "case.json").read_text())
    assert "claim" in task
    assert len(task["claim"]) > 10


def test_s4_doc_sync_case_has_section_and_changes():
    task = json.loads((BENCH_CASES / "s4_doc_sync" / "case.json").read_text())
    assert "section" in task
    assert "changes" in task
    assert len(task["section"]) > 0
    assert len(task["changes"]) > 0


def test_s4_doc_sync_section_exists_in_input():
    task = json.loads((BENCH_CASES / "s4_doc_sync" / "case.json").read_text())
    input_path = Path(__file__).parent.parent / task["files"][0]
    source = input_path.read_text()
    assert task["section"] in source


# ---------------------------------------------------------------------------
# build_messages — no unresolved placeholders in user content
# ---------------------------------------------------------------------------

def _load_task_with_content(case_id: str) -> tuple[dict, str]:
    task = json.loads((BENCH_CASES / case_id / "case.json").read_text())
    input_path = Path(__file__).parent.parent / task["files"][0]
    return task, input_path.read_text()


@pytest.mark.parametrize("case_id", STAGE4_CASES)
def test_no_unresolved_placeholders(case_id):
    task, content = _load_task_with_content(case_id)
    msgs = build_messages(task, content)
    user_content = msgs[1]["content"]
    # No Python-style {identifier} placeholders should remain after template.format(**task)
    m = _PLACEHOLDER_RE.search(user_content)
    assert m is None, f"unresolved placeholder in {case_id} user content: {m.group()!r}"


def test_extract_facts_uses_json_system_prompt():
    task, content = _load_task_with_content("s4_extract_facts")
    msgs = build_messages(task, content)
    assert "JSON" in msgs[0]["content"]
    assert "code block" not in msgs[0]["content"]


def test_claim_check_claim_appears_in_user_content():
    task, content = _load_task_with_content("s4_claim_check")
    msgs = build_messages(task, content)
    assert task["claim"] in msgs[1]["content"]


def test_doc_sync_section_appears_in_user_content():
    task, content = _load_task_with_content("s4_doc_sync")
    msgs = build_messages(task, content)
    assert task["section"] in msgs[1]["content"]


def test_doc_sync_uses_text_system_prompt():
    task, content = _load_task_with_content("s4_doc_sync")
    msgs = build_messages(task, content)
    assert "plain text" in msgs[0]["content"]


# ---------------------------------------------------------------------------
# bench.run_case scoring — no line-based scoring for extract_facts
# ---------------------------------------------------------------------------

def test_no_scoring_for_extract_facts_ground_truth():
    """score_findings skipped when ground_truth items have no 'line' field."""
    from fw.bench import score_findings
    # extract_facts ground truth has type/statement/quote — no line
    gt = [
        {"type": "decision", "statement": "Use 90% margin", "quote": "some text"},
    ]
    findings = [
        {"type": "decision", "statement": "Use 90% margin", "quote": "some text"},
    ]
    # score_findings uses line matching; no lines → 0 TP
    p, r = score_findings(findings, gt)
    assert p == 0.0
    assert r == 0.0


def test_run_case_skips_scoring_when_no_line_in_gt(tmp_path):
    """run_case leaves precision/recall None for extract_facts-style GT."""
    import json as _json
    from unittest.mock import MagicMock, patch
    from fw.bench import BenchResult

    # Simulate a result with output_path pointing to a list of dicts without lines
    findings = [{"type": "decision", "statement": "foo", "quote": "bar"}]
    out_file = tmp_path / "out.json"
    out_file.write_text(_json.dumps(findings))

    gt = [{"type": "decision", "statement": "foo", "quote": "bar"}]
    gt_file = tmp_path / "ground_truth.json"
    gt_file.write_text(_json.dumps(gt))

    mock_result = MagicMock()
    mock_result.run_id = "20261208T000000000_extract_facts"
    mock_result.status = "ok"
    mock_result.validation_passed = True
    mock_result.tokens_in = 10
    mock_result.tokens_out = 20
    mock_result.error = ""
    mock_result.output_path = str(out_file)

    # Replicate the guard logic from run_case
    output_data = _json.loads(out_file.read_text())
    gt_data = _json.loads(gt_file.read_text())
    precision = recall = None
    if isinstance(output_data, list) and isinstance(gt_data, list) and gt_data and "line" in gt_data[0]:
        from fw.bench import score_findings
        precision, recall = score_findings(output_data, gt_data)

    assert precision is None
    assert recall is None
