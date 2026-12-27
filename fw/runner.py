"""
Task orchestration: pick provider → call API → validate → store patch.

Not in the original architecture plan (runner.py was not listed). Added here
to keep orchestration logic out of cli.py and tasks.py. See bring-up findings
in docs/plan-free-workers.md.
"""

from __future__ import annotations

import json
import logging
import re
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from fw.api_client import (
    ApiClient,
    AuthError,
    ConnectionError,
    FwError,
    ModelError,
    ProviderError,
    QuotaError,
)
from fw.config import PROJECT_ROOT
from fw.health import HealthTracker
from fw.patches import make_patch
from fw.quota import QuotaTracker
from fw.router import SecretDetectedError, pick_providers
from fw.secrets_scan import find_secrets
from fw.tasks import _OUTPUT_KIND, build_messages, extract_code, extract_json, get_output_kind
from fw.validate import ast_equivalent, validate_commands

_CONSEC_DOCSTRING_RE = re.compile(r'"""[^"]*"""\s*\n\s*"""', re.DOTALL)
_WS_RE = re.compile(r"\s+")


def _ws_norm(s: str) -> str:
    return _WS_RE.sub(" ", s)

log = logging.getLogger("fw.runner")

_ADVISORY_TASKS = frozenset({"advise", "critique", "devils_advocate"})


def _quality_warnings(task_type: str, patched: str, original: str) -> list[str]:
    """Return list of quality warning strings for a code output."""
    warnings = []
    if patched.strip() == original.strip():
        warnings.append("noop — output identical to input, nothing changed")
    if task_type == "docstrings" and _CONSEC_DOCSTRING_RE.search(patched):
        warnings.append("consecutive docstrings — worker added docstring without removing existing one-liner")
    return warnings


@dataclass
class RunResult:
    run_id: str
    provider: str | None
    status: str           # ok | failed | refused | no_providers
    files: list
    patch_path: str | None
    validation_passed: bool
    validation_output: str
    tokens_in: int
    tokens_out: int
    error: str
    output_path: str | None = None  # for text/json output kinds (summarise, alternatives)
    task_type: str | None = None    # task["task"] stored directly — don't parse from run_id
    finish_reason: str | None = None  # "stop" | "length" (truncated) | None for CLI/failed
    ast_verified: bool | None = None  # True = AST-equiv proven; False = changed logic; None = not checked


def run_task(
    task: dict,
    providers: dict,
    tracker: QuotaTracker,
    state_dir: Path | None = None,
    health: HealthTracker | None = None,
) -> RunResult:
    """
    Orchestrate one task: route → call API → validate → patch.
    Never modifies source files. Returns a RunResult with status ok/failed/refused.
    """
    if state_dir is None:
        state_dir = PROJECT_ROOT / "state"

    _now = datetime.now(timezone.utc)
    run_id = (
        _now.strftime("%Y%m%dT%H%M%S")
        + f"{_now.microsecond // 1000:03d}"
        + "_" + task.get("task", "task")
    )
    files = task.get("files", [])

    # Multi-file tasks are not supported — only files[0] is processed.
    if len(files) > 1:
        raise ValueError(
            f"fw: multi-file tasks are not supported — got {len(files)} files. "
            f"Pass one file per run. First file: {files[0]!r}"
        )

    # For analysis tasks, inject Librarian context into instructions if available
    # and not already set. No-op when the index has no entry for the file.
    _CONTEXT_TASKS = {"review", "extract_facts", "audit_checklist"}
    if task.get("task") in _CONTEXT_TASKS and files and not task.get("instructions"):
        from fw.context import query_context
        ctx = query_context(files[0])
        if ctx:
            task = dict(task)
            task["instructions"] = ctx

    from fw.config import load_task_routes
    from fw.verify import load_verify_cache
    latency_cache = load_verify_cache(state_dir)
    task_routes = load_task_routes()

    try:
        candidates = pick_providers(
            task, providers, tracker,
            latency_cache=latency_cache, task_routes=task_routes,
        )
    except SecretDetectedError as e:
        return _done(RunResult(
            run_id=run_id, provider=None, status="refused",
            files=files, patch_path=None,
            validation_passed=False, validation_output="",
            tokens_in=0, tokens_out=0, error=str(e),
        ), state_dir)

    if not candidates:
        return _done(RunResult(
            run_id=run_id, provider=None, status="no_providers",
            files=files, patch_path=None,
            validation_passed=False, validation_output="",
            tokens_in=0, tokens_out=0, error="no eligible providers",
        ), state_dir)

    file_path: Path | None = Path(files[0]) if files else None
    original_content = file_path.read_text() if file_path and file_path.exists() else ""
    allow_prefixes = _load_allow_prefixes()

    line_count = original_content.count("\n") + 1 if original_content else 0

    if original_content:
        # Scan file contents before sending to any provider.
        # (router.py already scans task fields; file body is the remaining gap.)
        matched = find_secrets(original_content)
        if matched:
            return _done(RunResult(
                run_id=run_id, provider=None, status="refused",
                files=files, patch_path=None,
                validation_passed=False, validation_output="",
                tokens_in=0, tokens_out=0,
                error=f"fw: secret in file contents ({', '.join(matched)}) — task refused",
            ), state_dir)

        if line_count > 1000:
            log.warning(
                "file is %d lines — very large files risk truncation on all providers; "
                "consider chunk_lines or splitting the task",
                line_count,
            )
        elif line_count > 80:
            # Warn only if groq is in the candidate list; gemini/cloudflare handle larger files.
            groq_in_candidates = any(
                p for p in candidates if "groq" in p.lower()
            )
            if groq_in_candidates and task.get("only", "") == "groq":
                log.warning(
                    "file is %d lines — groq truncates at ~80 lines; "
                    "prefer gemini_free or cloudflare for larger files",
                    line_count,
                )

    # Auto-scale max_tokens from file size if not explicitly set.
    # ~10 tokens/line + 20% headroom; floor at 2000, cap at 16000.
    if "max_tokens" not in task and line_count > 0:
        task = {**task, "max_tokens": min(16000, max(2000, int(line_count * 10 * 1.2)))}

    output_kind = get_output_kind(task.get("task", "docstrings"))
    # advice output kind is text — same save/return path, different system prompt
    if output_kind == "advice":
        output_kind = "text"
    last_error = ""

    for provider_name in candidates:
        if health is not None:
            available, reason = health.is_available(provider_name)
            if not available:
                log.debug("skipping %s: %s", provider_name, reason)
                if not last_error:
                    last_error = reason
                continue

        cfg = providers[provider_name]

        if cfg.get("kind") == "cli":
            # CLI path: single attempt, no retry.
            from fw.cli_runner import CliError, run_cli
            messages = build_messages(task, original_content)
            try:
                chat_result = run_cli(messages, cfg)
            except CliError as e:
                last_error = str(e)
                log.warning("%s: %s", provider_name, e)
                continue

            tracker.record(provider_name, chat_result.tokens_in, chat_result.tokens_out)

            if output_kind == "text":
                output_path = _save_text_output(run_id, chat_result.text, state_dir)
                return _done(RunResult(
                    run_id=run_id, provider=provider_name, status="ok",
                    files=files, patch_path=None,
                    validation_passed=True, validation_output="",
                    tokens_in=0, tokens_out=0, error="",
                    output_path=str(output_path),
                ), state_dir)

            if output_kind == "json":
                findings = extract_json(chat_result.text)
                if findings is None:
                    last_error = "no JSON block in response"
                    log.warning("%s: %s", provider_name, last_error)
                    continue
                # Quote verifier (FW-7): drop findings whose quote is not found
                # in the source after whitespace normalisation. Hallucinated quotes
                # would reach Claude and waste review effort.
                if isinstance(findings, list) and original_content:
                    _norm_source = _ws_norm(original_content)
                    before = len(findings)
                    findings = [
                        f for f in findings
                        if not f.get("quote") or _ws_norm(f["quote"]) in _norm_source
                    ]
                    dropped = before - len(findings)
                    if dropped:
                        log.info(
                            "%s: dropped %d finding(s) with unverified quotes",
                            provider_name, dropped,
                        )
                output_path = _save_json_output(run_id, findings, state_dir)
                return _done(RunResult(
                    run_id=run_id, provider=provider_name, status="ok",
                    files=files, patch_path=None,
                    validation_passed=True, validation_output="",
                    tokens_in=chat_result.tokens_in, tokens_out=chat_result.tokens_out,
                    error="",
                    output_path=str(output_path),
                    task_type=task.get("task"),
                ), state_dir)

            patched = extract_code(chat_result.text)
            if patched is None:
                last_error = "no code block in response"
                log.warning("%s: %s", provider_name, last_error)
                continue

            passed, val_out = _validate(task, file_path, patched, allow_prefixes)
            if not passed:
                last_error = val_out.strip()
                log.warning("%s: validation failed", provider_name)
                continue

            for w in _quality_warnings(task.get("task", ""), patched, original_content):
                log.warning("%s: quality: %s", provider_name, w)

            patch_path = None
            if file_path:
                patch_path = make_patch(run_id, file_path, original_content, patched, state_dir)

            return _done(RunResult(
                run_id=run_id, provider=provider_name, status="ok",
                files=files, patch_path=str(patch_path) if patch_path else None,
                validation_passed=True, validation_output=val_out,
                tokens_in=0, tokens_out=0, error="",
            ), state_dir)

        # API path: up to 2 attempts with feedback on failure.
        try:
            client = ApiClient(cfg)
        except FwError as e:  # e.g. account ID not set
            last_error = str(e)
            log.warning("%s: %s", provider_name, e)
            continue
        last_response_text: str | None = None

        for attempt in range(2):
            messages = build_messages(task, original_content)
            if attempt > 0 and last_response_text:
                _fmt = {
                    "json": "a fenced JSON block",
                    "text": "plain text",
                }.get(output_kind, "a fenced code block")
                messages.append({"role": "assistant", "content": last_response_text})
                messages.append({
                    "role": "user",
                    "content": (
                        f"The previous output failed validation: {last_error}\n"
                        f"Please fix it and output only {_fmt}."
                    ),
                })

            current_max_tokens = task.get("max_tokens", 2000)
            # On a truncation retry, double max_tokens up to the 16000 cap.
            if attempt > 0 and last_error.startswith("truncated"):
                current_max_tokens = min(16000, current_max_tokens * 2)
                log.info("%s: retrying with max_tokens=%d after truncation", provider_name, current_max_tokens)

            try:
                if provider_name == "local_ollama":
                    from fw.gpu_lock import GpuLockTimeout, gpu_lock
                    try:
                        with gpu_lock():
                            chat_result = client.chat(messages, max_tokens=current_max_tokens)
                    except GpuLockTimeout as exc:
                        last_error = str(exc)
                        log.warning("%s: %s", provider_name, exc)
                        break
                else:
                    chat_result = client.chat(messages, max_tokens=current_max_tokens)
            except FwError as e:
                last_error = str(e)
                log.warning("%s attempt %d: %s", provider_name, attempt + 1, e)
                if health is not None:
                    if isinstance(e, (AuthError, ModelError)):
                        health.mark_banned(provider_name, str(e))
                    elif isinstance(e, QuotaError) and e.retry_after is not None:
                        health.mark_cooldown(provider_name, seconds=e.retry_after)
                    else:
                        health.mark_cooldown(provider_name)
                break

            tracker.record(provider_name, chat_result.tokens_in, chat_result.tokens_out)
            last_response_text = chat_result.text

            # Truncation detection: if the model ran out of tokens, fail this
            # attempt so the retry loop can double max_tokens (up to 16000 cap).
            if chat_result.finish_reason == "length":
                last_error = f"truncated (finish_reason=length, max_tokens={current_max_tokens})"
                log.warning("%s attempt %d: %s", provider_name, attempt + 1, last_error)
                continue

            if output_kind == "text":
                output_path = _save_text_output(run_id, chat_result.text, state_dir)
                return _done(RunResult(
                    run_id=run_id, provider=provider_name, status="ok",
                    files=files, patch_path=None,
                    validation_passed=True, validation_output="",
                    tokens_in=chat_result.tokens_in, tokens_out=chat_result.tokens_out,
                    error="",
                    output_path=str(output_path),
                ), state_dir)

            if output_kind == "json":
                findings = extract_json(chat_result.text)
                if findings is None:
                    last_error = "no JSON block in response"
                    log.warning("%s attempt %d: %s", provider_name, attempt + 1, last_error)
                    last_response_text = chat_result.text
                    continue
                output_path = _save_json_output(run_id, findings, state_dir)
                return _done(RunResult(
                    run_id=run_id, provider=provider_name, status="ok",
                    files=files, patch_path=None,
                    validation_passed=True, validation_output="",
                    tokens_in=chat_result.tokens_in, tokens_out=chat_result.tokens_out,
                    error="",
                    output_path=str(output_path),
                ), state_dir)

            patched = extract_code(chat_result.text)
            if patched is None:
                last_error = "no code block in response"
                log.warning("%s attempt %d: %s", provider_name, attempt + 1, last_error)
                continue

            # Line-count guard: for tasks that only add/keep lines, reject output
            # that is shorter than 70% of the input — this is silent truncation.
            _ADDITIVE_TASKS = {"docstrings", "type_hints", "rename"}
            if original_content and task.get("task") in _ADDITIVE_TASKS:
                out_lines = patched.count("\n") + 1
                if out_lines < line_count * 0.70:
                    last_error = (
                        f"truncated — output is {out_lines} lines vs {line_count} input lines "
                        f"({int(100 * out_lines / line_count)}% of input)"
                    )
                    log.warning("%s attempt %d: %s", provider_name, attempt + 1, last_error)
                    continue

            passed, val_out = _validate(task, file_path, patched, allow_prefixes)
            if not passed:
                last_error = val_out.strip()
                log.warning("%s attempt %d: validation failed", provider_name, attempt + 1)
                continue

            # AST-equivalence check (FW-7): for additive tasks, verify the worker
            # changed nothing but docs/types. Records the result but only warns —
            # doesn't reject — so a valid rename still gets through.
            ast_ok = True
            if original_content and task.get("task") in {"docstrings", "type_hints"}:
                ast_ok, ast_reason = ast_equivalent(original_content, patched)
                if not ast_ok:
                    log.warning("%s: AST check: %s", provider_name, ast_reason)

            for w in _quality_warnings(task.get("task", ""), patched, original_content):
                log.warning("%s: quality: %s", provider_name, w)

            patch_path = None
            if file_path:
                patch_path = make_patch(
                    run_id, file_path, original_content, patched, state_dir
                )

            return _done(RunResult(
                run_id=run_id, provider=provider_name, status="ok",
                files=files, patch_path=str(patch_path) if patch_path else None,
                validation_passed=True, validation_output=val_out,
                tokens_in=chat_result.tokens_in, tokens_out=chat_result.tokens_out,
                error="",
                finish_reason=chat_result.finish_reason,
                task_type=task.get("task"),
                ast_verified=ast_ok,
            ), state_dir)

    return _done(RunResult(
        run_id=run_id, provider=None, status="failed",
        files=files, patch_path=None,
        validation_passed=False, validation_output="",
        tokens_in=0, tokens_out=0, error=last_error,
    ), state_dir)


def run_council(
    task: dict,
    providers: dict,
    tracker: QuotaTracker,
    state_dir: Path | None = None,
    health: HealthTracker | None = None,
) -> list[RunResult]:
    """Fan out the same task to every eligible provider. Returns one RunResult per provider."""
    if state_dir is None:
        state_dir = PROJECT_ROOT / "state"

    from fw.config import load_task_routes
    from fw.verify import load_verify_cache
    latency_cache = load_verify_cache(state_dir)
    task_routes = load_task_routes()

    try:
        candidates = pick_providers(
            task, providers, tracker,
            latency_cache=latency_cache, task_routes=task_routes,
        )
    except SecretDetectedError as e:
        log.warning("council: secret detected — %s", e)
        return []

    # Exclude scarce providers unless explicitly opted in.
    if not task.get("allow_scarce"):
        scarce = {name for name, cfg in providers.items() if cfg.get("allow_scarce")}
        candidates = [c for c in candidates if c not in scarce]

    results = []
    for provider_name in candidates:
        per_task = {**task, "only": provider_name}
        result = run_task(per_task, providers, tracker, state_dir=state_dir, health=health)
        results.append(result)
        log.info("council: %s → %s", provider_name, result.status)

    return results


def load_run(run_id: str, state_dir: Path | None = None) -> dict:
    if state_dir is None:
        state_dir = PROJECT_ROOT / "state"
    return json.loads((state_dir / "runs" / f"{run_id}.json").read_text())


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _done(result: RunResult, state_dir: Path) -> RunResult:
    runs_dir = state_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    record = asdict(result)
    # Ensure finish_reason is always a plain string (guards against MagicMock in tests).
    if record.get("finish_reason") is not None and not isinstance(record["finish_reason"], str):
        record["finish_reason"] = str(record["finish_reason"])
    # Derive task_type from run_id as a fallback if not set directly.
    task_type = result.task_type or (result.run_id[19:] if len(result.run_id) > 19 else "")
    record["task_type"] = task_type
    # Mark advisory runs but do NOT auto-stamp accepted_at — that inflates acceptance
    # rate metrics. Advisory runs show separately in fw report (FW-5).
    if task_type in _ADVISORY_TASKS:
        record["advisory"] = True
    (runs_dir / f"{result.run_id}.json").write_text(json.dumps(record, indent=2))
    return result


def _save_json_output(run_id: str, data: list | dict, state_dir: Path) -> Path:
    outputs_dir = state_dir / "outputs"
    outputs_dir.mkdir(parents=True, exist_ok=True)
    path = outputs_dir / f"{run_id}.json"
    path.write_text(json.dumps(data, indent=2))
    return path


def _save_text_output(run_id: str, text: str, state_dir: Path) -> Path:
    outputs_dir = state_dir / "outputs"
    outputs_dir.mkdir(parents=True, exist_ok=True)
    path = outputs_dir / f"{run_id}.txt"
    path.write_text(text)
    return path


def _validate(
    task: dict,
    file_path: Path | None,
    patched: str,
    allow_prefixes: list[str],
) -> tuple[bool, str]:
    cmds = task.get("validate", [])
    if not cmds:
        return True, ""

    suffix = file_path.suffix if file_path else ".txt"
    with tempfile.NamedTemporaryFile(suffix=suffix, mode="w", delete=False) as f:
        f.write(patched)
        tmp = Path(f.name)

    try:
        rewritten = []
        for cmd in cmds:
            if "{output}" in cmd:
                rewritten.append(cmd.replace("{output}", str(tmp)))
            elif file_path:
                rewritten.append(_rewrite_cmd(cmd, file_path, tmp))
            else:
                rewritten.append(cmd)
        return validate_commands(rewritten, allow_prefixes)
    finally:
        tmp.unlink(missing_ok=True)


def _rewrite_cmd(cmd: str, original: Path, tmp: Path) -> str:
    """Replace the original file reference in cmd with the temp file path."""
    tmp_str = str(tmp)
    abs_orig = str(original.resolve())

    if abs_orig in cmd:
        return cmd.replace(abs_orig, tmp_str)

    try:
        rel_orig = str(original.resolve().relative_to(Path.cwd().resolve()))
        if rel_orig in cmd:
            return cmd.replace(rel_orig, tmp_str)
    except ValueError:
        pass

    if original.name in cmd:
        return cmd.replace(original.name, tmp_str)

    return cmd


def _load_allow_prefixes() -> list[str]:
    try:
        from fw.config import load_policy
        return load_policy().get("validation", {}).get("allow_prefixes", [])
    except Exception:
        return []
