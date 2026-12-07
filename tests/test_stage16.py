"""Stage 16 — Stage 3 bench infrastructure: validators, json output, precision/recall."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from fw.validate import lines_exist, quotes_in_source
from fw.tasks import extract_json, build_messages, get_output_kind
from fw.bench import BenchResult, load_results, print_table, score_findings


# ---------------------------------------------------------------------------
# validate.lines_exist
# ---------------------------------------------------------------------------

SOURCE = "line one\nline two\nline three\n"  # 3 lines


def test_lines_exist_all_valid():
    findings = [{"line": 1}, {"line": 3}]
    ok, msg = lines_exist(findings, SOURCE)
    assert ok
    assert msg == ""


def test_lines_exist_out_of_range():
    findings = [{"line": 5}]
    ok, msg = lines_exist(findings, SOURCE)
    assert not ok
    assert "5" in msg
    assert "4 lines" in msg


def test_lines_exist_mixed():
    findings = [{"line": 2}, {"line": 99}]
    ok, msg = lines_exist(findings, SOURCE)
    assert not ok
    assert "99" in msg


def test_lines_exist_non_int_line_ignored():
    findings = [{"line": "bad"}, {"line": None}]
    ok, msg = lines_exist(findings, SOURCE)
    assert ok


def test_lines_exist_empty_findings():
    ok, msg = lines_exist([], SOURCE)
    assert ok


# ---------------------------------------------------------------------------
# validate.quotes_in_source
# ---------------------------------------------------------------------------

def test_quotes_in_source_all_present():
    findings = [{"quote": "line one"}, {"quote": "line three"}]
    ok, msg = quotes_in_source(findings, SOURCE)
    assert ok


def test_quotes_in_source_missing():
    findings = [{"quote": "not in source at all"}]
    ok, msg = quotes_in_source(findings, SOURCE)
    assert not ok
    assert "not in source" in msg


def test_quotes_in_source_empty_quote_ignored():
    findings = [{"quote": ""}, {"quote": None}]
    ok, msg = quotes_in_source(findings, SOURCE)
    assert ok


def test_quotes_in_source_empty_findings():
    ok, msg = quotes_in_source([], SOURCE)
    assert ok


# ---------------------------------------------------------------------------
# tasks.get_output_kind — new kinds
# ---------------------------------------------------------------------------

def test_get_output_kind_review():
    assert get_output_kind("review") == "json"


def test_get_output_kind_triage():
    assert get_output_kind("triage") == "json"


def test_get_output_kind_audit_checklist():
    assert get_output_kind("audit_checklist") == "json"


def test_get_output_kind_type_hints():
    assert get_output_kind("type_hints") == "code"


# ---------------------------------------------------------------------------
# tasks.extract_json
# ---------------------------------------------------------------------------

def test_extract_json_fenced_block():
    text = '```json\n[{"line": 1, "severity": "error"}]\n```'
    result = extract_json(text)
    assert result == [{"line": 1, "severity": "error"}]


def test_extract_json_bare_json():
    text = '[{"line": 2, "severity": "warning"}]'
    result = extract_json(text)
    assert result == [{"line": 2, "severity": "warning"}]


def test_extract_json_empty_array():
    text = "```json\n[]\n```"
    result = extract_json(text)
    assert result == []


def test_extract_json_returns_none_on_garbage():
    result = extract_json("this is not json at all")
    assert result is None


def test_extract_json_object():
    text = '```json\n{"key": "value"}\n```'
    result = extract_json(text)
    assert result == {"key": "value"}


# ---------------------------------------------------------------------------
# tasks.build_messages — json system prompt
# ---------------------------------------------------------------------------

def test_build_messages_review_uses_json_system():
    task = {"task": "review"}
    msgs = build_messages(task, "def foo(): pass\n")
    assert msgs[0]["role"] == "system"
    assert "JSON" in msgs[0]["content"]
    assert "code block" not in msgs[0]["content"]


def test_build_messages_triage_formats_items():
    task = {"task": "triage", "items": "1. some_lint_warning\n2. another_warning"}
    msgs = build_messages(task, "")
    user = msgs[1]["content"]
    assert "some_lint_warning" in user


def test_build_messages_audit_checklist_formats_checklist():
    task = {"task": "audit_checklist", "checklist": "1. Check X\n2. Check Y"}
    msgs = build_messages(task, "some content")
    user = msgs[1]["content"]
    assert "Check X" in user


# ---------------------------------------------------------------------------
# bench.score_findings
# ---------------------------------------------------------------------------

def test_score_findings_perfect():
    findings = [{"line": 10}, {"line": 20}]
    gt = [{"line": 10}, {"line": 20}]
    p, r = score_findings(findings, gt)
    assert p == 1.0
    assert r == 1.0


def test_score_findings_within_tolerance():
    findings = [{"line": 11}]
    gt = [{"line": 10}]
    p, r = score_findings(findings, gt, line_tol=3)
    assert p == 1.0
    assert r == 1.0


def test_score_findings_outside_tolerance():
    findings = [{"line": 15}]
    gt = [{"line": 10}]
    p, r = score_findings(findings, gt, line_tol=3)
    assert p == 0.0
    assert r == 0.0


def test_score_findings_partial_recall():
    findings = [{"line": 10}]
    gt = [{"line": 10}, {"line": 20}]
    p, r = score_findings(findings, gt)
    assert p == 1.0
    assert r == 0.5


def test_score_findings_false_positives_lower_precision():
    findings = [{"line": 10}, {"line": 50}]
    gt = [{"line": 10}]
    p, r = score_findings(findings, gt)
    assert p == 0.5
    assert r == 1.0


def test_score_findings_empty_gt_returns_perfect():
    p, r = score_findings([{"line": 1}], [])
    assert p == 1.0
    assert r == 1.0


def test_score_findings_empty_findings():
    gt = [{"line": 10}]
    p, r = score_findings([], gt)
    assert p == 1.0
    assert r == 0.0


# ---------------------------------------------------------------------------
# bench.BenchResult — precision/recall fields
# ---------------------------------------------------------------------------

def _make_br(**kw) -> BenchResult:
    defaults = dict(
        case_id="s3_seeded_review", provider="groq",
        run_id="20261208T000000000_review",
        status="ok", validation_passed=True,
        tokens_in=100, tokens_out=120, latency_ms=800,
        timestamp="2026-12-08T00:00:00+00:00", error="",
    )
    defaults.update(kw)
    return BenchResult(**defaults)


def test_benchresult_defaults_none():
    br = _make_br()
    assert br.precision is None
    assert br.recall is None


def test_benchresult_stores_scores():
    br = _make_br(precision=0.75, recall=1.0)
    assert br.precision == 0.75
    assert br.recall == 1.0


def test_load_results_backward_compat(tmp_path):
    rd = tmp_path / "results"
    rd.mkdir()
    # Old record without precision/recall fields
    old = {
        "case_id": "s1_docstrings", "provider": "groq",
        "run_id": "20260101T000000_docstrings",
        "status": "ok", "validation_passed": True,
        "tokens_in": 100, "tokens_out": 120,
        "latency_ms": 800, "timestamp": "2026-01-01T00:00:00+00:00", "error": "",
    }
    (rd / "2026-01-01.jsonl").write_text(json.dumps(old) + "\n")
    results = load_results(rd)
    assert len(results) == 1
    assert results[0].precision is None
    assert results[0].recall is None


# ---------------------------------------------------------------------------
# bench.print_table — precision/recall columns
# ---------------------------------------------------------------------------

def test_print_table_shows_prec_rec_when_present(capsys):
    results = [_make_br(precision=0.75, recall=1.0)]
    print_table(results)
    out = capsys.readouterr().out
    assert "PREC" in out
    assert "REC" in out
    assert "0.75" in out
    assert "1.00" in out


def test_print_table_hides_prec_rec_when_all_none(capsys):
    results = [_make_br()]
    print_table(results)
    out = capsys.readouterr().out
    assert "PREC" not in out
    assert "REC" not in out


def test_print_table_dash_for_none_in_mixed(capsys):
    results = [_make_br(precision=0.5, recall=0.5), _make_br()]
    print_table(results)
    out = capsys.readouterr().out
    assert "PREC" in out
    # The row with no scores shows "-"
    lines = [l for l in out.splitlines() if "s3_seeded_review" in l]
    assert any("-" in l for l in lines)


# ---------------------------------------------------------------------------
# runner — run_id includes milliseconds
# ---------------------------------------------------------------------------

def test_run_id_has_milliseconds(tmp_path):
    from fw.runner import run_task
    from fw.quota import QuotaTracker

    source = tmp_path / "target.py"
    source.write_text("def foo(): pass\n")
    task = {"task": "docstrings", "files": [str(source)], "sensitivity": "P2"}
    tracker = QuotaTracker(tmp_path / "usage.db")

    mock_client = MagicMock()
    mock_result = MagicMock()
    mock_result.text = "```python\ndef foo(): pass\n```"
    mock_result.tokens_in = 10
    mock_result.tokens_out = 10
    mock_client.chat.return_value = mock_result

    provider_cfg = {
        "groq": {
            "kind": "api", "enabled": True, "billing": "none",
            "max_privacy": "P2", "rpd": 1000, "rpm": 30,
            "trains_on_data": False, "base_url": "http://x", "model": "m",
            "api_key_env": "", "name": "groq",
        }
    }

    with patch("fw.runner.ApiClient", return_value=mock_client), \
         patch("fw.runner.pick_providers", return_value=["groq"]), \
         patch("fw.verify.load_verify_cache", return_value={}):
        result = run_task(task, provider_cfg, tracker, state_dir=tmp_path)

    # run_id format: YYYYMMDDTHHMMSSmmm_tasktype (18 chars before first underscore)
    prefix = result.run_id.split("_")[0]
    assert len(prefix) == 18, f"expected 18-char timestamp prefix, got {len(prefix)!r}: {prefix!r}"


# ---------------------------------------------------------------------------
# runner — json output saved to .json file
# ---------------------------------------------------------------------------

def test_run_task_json_output_saved(tmp_path):
    from fw.runner import run_task
    from fw.quota import QuotaTracker

    source = tmp_path / "input.py"
    source.write_text("def foo():\n    pass\n")
    task = {"task": "review", "files": [str(source)], "sensitivity": "P2"}
    tracker = QuotaTracker(tmp_path / "usage.db")

    findings = [{"line": 1, "severity": "info", "message": "ok", "quote": "def foo():"}]
    mock_client = MagicMock()
    mock_result = MagicMock()
    mock_result.text = f"```json\n{json.dumps(findings)}\n```"
    mock_result.tokens_in = 10
    mock_result.tokens_out = 20
    mock_client.chat.return_value = mock_result

    provider_cfg = {
        "groq": {
            "kind": "api", "enabled": True, "billing": "none",
            "max_privacy": "P2", "rpd": 1000, "rpm": 30,
            "trains_on_data": False, "base_url": "http://x", "model": "m",
            "api_key_env": "", "name": "groq",
        }
    }

    with patch("fw.runner.ApiClient", return_value=mock_client), \
         patch("fw.runner.pick_providers", return_value=["groq"]), \
         patch("fw.verify.load_verify_cache", return_value={}):
        result = run_task(task, provider_cfg, tracker, state_dir=tmp_path)

    assert result.status == "ok"
    assert result.output_path is not None
    assert result.output_path.endswith(".json")
    saved = json.loads(Path(result.output_path).read_text())
    assert saved == findings


# ---------------------------------------------------------------------------
# bench case files exist and are well-formed
# ---------------------------------------------------------------------------

STAGE3_CASES = ["s3_type_hints", "s3_seeded_review", "s3_config_drift", "s3_error_handling"]
BENCH_CASES = Path(__file__).parent.parent / "bench" / "cases"


@pytest.mark.parametrize("case_id", STAGE3_CASES)
def test_case_json_exists(case_id):
    p = BENCH_CASES / case_id / "case.json"
    assert p.exists(), f"{case_id}/case.json missing"
    task = json.loads(p.read_text())
    assert "task" in task
    assert "sensitivity" in task


def test_s3_type_hints_input_compiles():
    input_path = BENCH_CASES / "s3_type_hints" / "input.py"
    assert input_path.exists()
    import py_compile
    py_compile.compile(str(input_path), doraise=True)


def test_s3_type_hints_input_has_no_annotations():
    source = (BENCH_CASES / "s3_type_hints" / "input.py").read_text()
    # The unannotated functions must not already have return annotations
    assert "-> " not in source


def test_s3_seeded_review_ground_truth_valid():
    gt_path = BENCH_CASES / "s3_seeded_review" / "ground_truth.json"
    assert gt_path.exists()
    gt = json.loads(gt_path.read_text())
    assert isinstance(gt, list)
    assert len(gt) == 4
    for item in gt:
        assert "line" in item
        assert "severity" in item
        assert "quote" in item


def test_s3_seeded_review_bugs_present():
    source = (BENCH_CASES / "s3_seeded_review" / "input.py").read_text()
    assert "while time.time() > deadline:" in source
    assert "return min(root.children" in source
    assert "math.sqrt(node.visits)" in source
    assert "current.visits -= 1" in source


def test_s3_error_handling_ground_truth_valid():
    gt_path = BENCH_CASES / "s3_error_handling" / "ground_truth.json"
    assert gt_path.exists()
    gt = json.loads(gt_path.read_text())
    assert isinstance(gt, list)
    assert len(gt) == 3


def test_s3_config_drift_has_checklist():
    task = json.loads((BENCH_CASES / "s3_config_drift" / "case.json").read_text())
    assert task["task"] == "audit_checklist"
    assert "checklist" in task
    assert len(task["checklist"]) > 0
