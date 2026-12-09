"""Bench harness — evaluate worker providers against reference cases."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from fw.config import load_providers
from fw.quota import QuotaTracker
from fw.runner import run_task
from fw.tasks import get_output_kind


@dataclass
class BenchResult:
    case_id: str
    provider: str
    run_id: str
    status: str            # ok | failed | refused | no_providers
    validation_passed: bool
    tokens_in: int
    tokens_out: int
    latency_ms: int
    timestamp: str
    error: str
    precision: float | None = None
    recall: float | None = None
    # text/json tasks: state/outputs/<run_id>.{txt,json}
    # code tasks: state/patches/<run_id>_patched<ext>  (no duplicate write)
    output_path: str | None = None


def _project_root() -> Path:
    return Path(__file__).parent.parent


def _cases_dir() -> Path:
    return _project_root() / "bench" / "cases"


def _bench_state_dir() -> Path:
    return _project_root() / "bench" / "state"


def _results_dir() -> Path:
    return _project_root() / "bench" / "results"


def list_cases() -> list[str]:
    d = _cases_dir()
    if not d.exists():
        return []
    return sorted(p.name for p in d.iterdir() if (p / "case.json").exists())


def run_case(
    case_id: str,
    provider_names: list[str],
    repeats: int = 1,
) -> list[BenchResult]:
    """Run case_id against each named provider, repeats times each.

    Bench runs use bench/state/ so they don't appear in fw dashboard/report.
    Quota is counted against the production usage.db — real limits apply.
    Must be run from project root so validate path rewriting works.
    """
    case_path = _cases_dir() / case_id / "case.json"
    task = json.loads(case_path.read_text())

    providers = load_providers()
    tracker = QuotaTracker()
    state_dir = _bench_state_dir()
    results: list[BenchResult] = []

    chunk_lines = task.get("chunk_lines", 0)

    for provider_name in provider_names:
        for _rep in range(max(1, repeats)):
            task_copy = dict(task)
            task_copy["only"] = provider_name

            if chunk_lines > 0:
                merged, tokens_in, tokens_out, latency_ms, status, error, run_id = (
                    _run_chunked_json(task_copy, chunk_lines, providers, tracker, state_dir)
                )
                output_path: str | None = None
                if merged is not None:
                    outputs_dir = state_dir / "outputs"
                    outputs_dir.mkdir(parents=True, exist_ok=True)
                    out = outputs_dir / f"{run_id}_merged.json"
                    out.write_text(json.dumps(merged, indent=2))
                    output_path = str(out)
                validation_passed = status == "ok"
            else:
                t_start = time.monotonic()
                result = run_task(task_copy, providers, tracker, state_dir=state_dir)
                latency_ms = int((time.monotonic() - t_start) * 1000)
                run_id = result.run_id
                status = result.status
                error = result.error
                tokens_in = result.tokens_in
                tokens_out = result.tokens_out
                validation_passed = result.validation_passed

                # For code tasks, patched content is at patches/<run_id>_patched<ext>
                output_path = result.output_path
                output_kind = get_output_kind(task.get("task", "docstrings"))
                if output_kind == "code" and status == "ok" and result.patch_path:
                    files = task.get("files", [])
                    suffix = Path(files[0]).suffix if files else ""
                    patched = state_dir / "patches" / f"{run_id}_patched{suffix}"
                    if patched.exists():
                        output_path = str(patched)

            precision = recall = None
            score_line_tol = task.get("score_line_tol", 10)
            ground_truth_path = _cases_dir() / case_id / "ground_truth.json"
            if ground_truth_path.exists() and output_path:
                try:
                    gt = json.loads(ground_truth_path.read_text())
                    output_data = json.loads(Path(output_path).read_text())
                    if isinstance(output_data, list) and isinstance(gt, list) and gt:
                        if "quote" in gt[0]:
                            source_text = ""
                            files = task.get("files", [])
                            if files:
                                src = _project_root() / files[0]
                                if src.exists():
                                    source_text = src.read_text()
                            if source_text:
                                precision, recall = score_quotes(output_data, source_text, gt)
                        elif "line" in gt[0]:
                            precision, recall = score_findings(output_data, gt, line_tol=score_line_tol)
                except Exception:
                    pass

            br = BenchResult(
                case_id=case_id,
                provider=provider_name,
                run_id=run_id,
                status=status,
                validation_passed=validation_passed,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                latency_ms=latency_ms,
                timestamp=datetime.now(timezone.utc).isoformat(),
                error=error,
                precision=precision,
                recall=recall,
                output_path=output_path,
            )
            results.append(br)
            _save_result(br)

    return results


def _run_chunked_json(
    task: dict,
    chunk_lines: int,
    providers: dict,
    tracker: QuotaTracker,
    state_dir: Path,
) -> tuple[list | None, int, int, int, str, str, str]:
    """Run a JSON task over file content split into chunks of chunk_lines lines.

    Returns (merged_list, tokens_in, tokens_out, latency_ms, status, error, run_id).
    merged_list is None on total failure. Partial results from successful chunks
    are included even if some chunks fail.
    """
    import tempfile

    files = task.get("files", [])
    if not files:
        return None, 0, 0, 0, "failed", "no files for chunked run", ""

    src = _project_root() / files[0]
    if not src.exists():
        return None, 0, 0, 0, "failed", f"file not found: {files[0]}", ""

    lines = src.read_text().splitlines(keepends=True)
    chunks = [
        "".join(lines[i: i + chunk_lines])
        for i in range(0, len(lines), chunk_lines)
    ]

    chunks_dir = state_dir / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)

    merged: list = []
    tokens_in_total = tokens_out_total = latency_total = 0
    overall_status = "ok"
    last_error = ""
    last_run_id = ""

    for chunk_text in chunks:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=src.suffix, delete=False, dir=chunks_dir
        ) as f:
            f.write(chunk_text)
            tmp = Path(f.name)

        chunk_task = dict(task)
        chunk_task["files"] = [str(tmp)]

        t0 = time.monotonic()
        result = run_task(chunk_task, providers, tracker, state_dir=state_dir)
        latency_total += int((time.monotonic() - t0) * 1000)
        tmp.unlink(missing_ok=True)

        last_run_id = result.run_id
        tokens_in_total += result.tokens_in
        tokens_out_total += result.tokens_out

        if result.status == "ok" and result.output_path:
            try:
                chunk_data = json.loads(Path(result.output_path).read_text())
                if isinstance(chunk_data, list):
                    merged.extend(chunk_data)
            except Exception:
                pass
        elif result.status != "ok":
            overall_status = result.status
            last_error = result.error

    return merged, tokens_in_total, tokens_out_total, latency_total, overall_status, last_error, last_run_id


def score_quotes(
    output_data: list[dict],
    source_text: str,
    ground_truth: list[dict],
) -> tuple[float, float]:
    """Return (precision, recall) by checking quote fields against source_text.

    precision = fraction of output items whose quote is a verbatim substring of source_text
    recall    = fraction of ground_truth quotes matched by any output item's quote
                (match: either quote is a substring of the other, handling minor trimming)
    """
    if output_data:
        verbatim = sum(
            1 for item in output_data
            if item.get("quote") and item["quote"] in source_text
        )
        precision = verbatim / len(output_data)
    else:
        precision = 1.0

    if not ground_truth:
        return (precision, 1.0)

    matched = 0
    for gt_item in ground_truth:
        gt_quote = gt_item.get("quote", "").strip()
        if not gt_quote:
            matched += 1
            continue
        for out_item in output_data:
            out_quote = out_item.get("quote", "").strip()
            if out_quote and (gt_quote in out_quote or out_quote in gt_quote):
                matched += 1
                break
    recall = matched / len(ground_truth)
    return (precision, recall)


def score_findings(
    findings: list[dict],
    ground_truth: list[dict],
    line_tol: int = 10,
) -> tuple[float, float]:
    """Return (precision, recall) by matching findings to ground_truth by line ±tol.

    Uses closest-unmatched-within-tol to avoid a single finding claiming the
    wrong GT item when adjacent bugs fall within the tolerance window.
    """
    if not ground_truth:
        return (1.0, 1.0)
    matched_gt: set[int] = set()
    true_positives = 0
    for f in findings:
        f_line = f.get("line")
        if f_line is None:
            continue
        best_i: int | None = None
        best_dist = line_tol + 1
        for i, gt in enumerate(ground_truth):
            if i in matched_gt:
                continue
            gt_line = gt.get("line")
            if gt_line is None:
                continue
            dist = abs(f_line - gt_line)
            if dist <= line_tol and dist < best_dist:
                best_dist = dist
                best_i = i
        if best_i is not None:
            matched_gt.add(best_i)
            true_positives += 1
    precision = true_positives / len(findings) if findings else 1.0
    recall = true_positives / len(ground_truth)
    return (precision, recall)


def run_stage(
    stage_prefix: str,
    provider_names: list[str],
    repeats: int = 1,
) -> list[BenchResult]:
    """Run all cases whose IDs start with stage_prefix against each provider.

    Pass stage_prefix="" to run all available cases.
    Prints progress as each case starts.
    """
    cases = [c for c in list_cases() if c.startswith(stage_prefix)]
    all_results: list[BenchResult] = []
    for case_id in cases:
        print(f"  running {case_id} ...")
        all_results.extend(run_case(case_id, provider_names, repeats=repeats))
    return all_results


def run_smoke(provider_names: list[str], repeats: int = 1) -> list[BenchResult]:
    """Run only cases tagged {"smoke": true} in their case.json.

    These are fast, cheap cases designed for a nightly health check.
    """
    all_results: list[BenchResult] = []
    for case_id in list_cases():
        case_path = _cases_dir() / case_id / "case.json"
        try:
            if json.loads(case_path.read_text()).get("smoke"):
                print(f"  smoke: {case_id} ...")
                all_results.extend(run_case(case_id, provider_names, repeats=repeats))
        except Exception:
            pass
    return all_results


def _save_result(br: BenchResult) -> None:
    rd = _results_dir()
    rd.mkdir(parents=True, exist_ok=True)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    path = rd / f"{today}.jsonl"
    with path.open("a") as f:
        f.write(json.dumps(asdict(br)) + "\n")


def load_results(results_dir: Path | None = None) -> list[BenchResult]:
    rd = results_dir or _results_dir()
    if not rd.exists():
        return []
    rows: list[BenchResult] = []
    for p in sorted(rd.glob("*.jsonl")):
        for line in p.read_text().splitlines():
            line = line.strip()
            if line:
                data = json.loads(line)
                data.setdefault("precision", None)
                data.setdefault("recall", None)
                data.setdefault("output_path", None)
                rows.append(BenchResult(**data))
    return rows


def print_table(results: list[BenchResult], repeats: int = 1) -> None:
    if not results:
        print("No bench results.")
        return

    # When repeats > 1, show aggregated mean/range summary instead of raw rows.
    if repeats > 1:
        from collections import defaultdict
        groups: dict[tuple[str, str], list[BenchResult]] = defaultdict(list)
        for r in results:
            groups[(r.case_id, r.provider)].append(r)
        _print_repeat_summary(groups)
        return

    has_scores = any(r.precision is not None or r.recall is not None for r in results)
    if has_scores:
        col = "{:<20} {:<24} {:<12} {:<6} {:>9} {:>10} {:>10} {:>7} {:>7}"
        print(col.format("CASE", "PROVIDER", "STATUS", "VALID", "TOK_IN", "TOK_OUT", "MS", "PREC", "REC"))
        print("-" * 111)
        for r in results:
            valid = "yes" if r.validation_passed else "no"
            prec = f"{r.precision:.2f}" if r.precision is not None else "-"
            rec = f"{r.recall:.2f}" if r.recall is not None else "-"
            print(col.format(
                r.case_id[:19], r.provider[:23], r.status[:11], valid,
                r.tokens_in, r.tokens_out, r.latency_ms, prec, rec,
            ))
    else:
        col = "{:<20} {:<24} {:<12} {:<6} {:>9} {:>10} {:>10}"
        print(col.format("CASE", "PROVIDER", "STATUS", "VALID", "TOK_IN", "TOK_OUT", "MS"))
        print("-" * 95)
        for r in results:
            valid = "yes" if r.validation_passed else "no"
            print(col.format(
                r.case_id[:19], r.provider[:23], r.status[:11], valid,
                r.tokens_in, r.tokens_out, r.latency_ms,
            ))


def _print_repeat_summary(
    groups: "dict[tuple[str, str], list[BenchResult]]",
) -> None:
    """Print mean ± range for each (case, provider) group."""
    has_scores = any(
        r.precision is not None
        for runs in groups.values()
        for r in runs
    )
    col = "{:<20} {:<24} {:>5} {:>5} {:>14} {:>12}"
    head = ["CASE", "PROVIDER", "OK/N", "PASS", "MS (mean±rng)"]
    if has_scores:
        head += ["PREC/REC (mean)"]
    print(col.format(*head))
    print("-" * (len(col.format(*[""] * len(head))) + 10))

    for (case_id, provider), runs in sorted(groups.items()):
        n = len(runs)
        ok = sum(1 for r in runs if r.status == "ok")
        passed = sum(1 for r in runs if r.validation_passed)
        ms_vals = [r.latency_ms for r in runs]
        ms_mean = int(sum(ms_vals) / n)
        ms_rng = max(ms_vals) - min(ms_vals)
        ms_str = f"{ms_mean}±{ms_rng}"

        if has_scores:
            prec_vals = [r.precision for r in runs if r.precision is not None]
            rec_vals = [r.recall for r in runs if r.recall is not None]
            prec_str = f"{sum(prec_vals)/len(prec_vals):.2f}" if prec_vals else "-"
            rec_str = f"{sum(rec_vals)/len(rec_vals):.2f}" if rec_vals else "-"
            score_str = f"{prec_str}/{rec_str}"
            print(col.format(case_id[:19], provider[:23], f"{ok}/{n}", f"{passed}/{n}", ms_str, score_str))
        else:
            print(col.format(case_id[:19], provider[:23], f"{ok}/{n}", f"{passed}/{n}", ms_str, ""))
