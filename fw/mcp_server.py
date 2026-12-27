"""MCP server for Free Workers — exposes fw tools to Claude."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path


from fw.config import PROJECT_ROOT, load_env

load_env()

from mcp.server.mcpserver import MCPServer

from fw.health import HealthTracker

mcp = MCPServer(
    "fw",
    description="Free Workers — delegate small tasks to free-tier AI providers",
)

# Shared circuit breaker — persists across fw_run calls within this process.
_health = HealthTracker()


def _state_dir() -> Path:
    return PROJECT_ROOT / "state"


@mcp.tool(description=(
    "Run a task on a free-tier AI provider. "
    "Pass a JSON object string with keys: task, files, sensitivity, validate, "
    "instructions, prefer, allow_scarce, max_tokens. "
    "Returns run_id and status. Always call fw_review before fw_apply."
))
def fw_run(task_json: str) -> str:
    """Run a task request and return the run_id and status."""
    from fw.config import load_providers
    from fw.quota import QuotaTracker
    from fw.runner import run_task

    try:
        task = json.loads(task_json)
    except json.JSONDecodeError as e:
        return f"error: invalid JSON: {e}"

    providers = load_providers()
    tracker = QuotaTracker()

    result = run_task(task, providers, tracker, state_dir=_state_dir(), health=_health)

    if result.status == "ok":
        if result.output_path:
            return (
                f"ok  run_id={result.run_id}  provider={result.provider}\n"
                f"output: {result.output_path}"
            )
        return (
            f"ok  run_id={result.run_id}  provider={result.provider}\n"
            f"patch: {result.patch_path}"
        )
    elif result.status == "refused":
        return f"refused: {result.error}"
    else:
        return f"failed [{result.status}]: {result.error}"


@mcp.tool(description="Show quota usage for all configured providers.")
def fw_status() -> str:
    """Return quota status for all enabled providers."""
    from fw.config import load_providers
    from fw.quota import QuotaTracker

    providers = load_providers()
    tracker = QuotaTracker()
    statuses = tracker.status(providers)

    if not statuses:
        return "No enabled providers."

    col = "{:<24} {:<12} {:<12} {:<10} {}"
    lines = [col.format("PROVIDER", "USED TODAY", "DAILY CAP", "USED/MIN", "MIN CAP")]
    lines.append("-" * 76)
    for s in statuses:
        day_cap = str(s.effective_day) if s.limit_day else "unlimited"
        min_cap = str(s.effective_minute) if s.limit_minute else "--"
        lines.append(col.format(
            s.provider, s.used_today, day_cap, s.used_minute, min_cap
        ))
    return "\n".join(lines)


@mcp.tool(description=(
    "Return the unified diff for a completed run, or the text output for "
    "summarise/alternatives tasks. Read this before deciding whether to call fw_apply."
))
def fw_review(run_id: str) -> str:
    """Return the diff (code tasks) or text output (text tasks) for a run."""
    from fw.patches import load_patch
    from fw.runner import load_run

    state_dir = _state_dir()
    try:
        run = load_run(run_id, state_dir)
        if run.get("output_path"):
            output_file = Path(run["output_path"])
            if output_file.exists():
                return output_file.read_text()
            return f"error: output file not found: {run['output_path']!r}"
    except FileNotFoundError:
        pass  # no run record — fall through to patch lookup

    try:
        return load_patch(run_id, state_dir)
    except FileNotFoundError:
        return f"error: no patch found for run {run_id!r}"


@mcp.tool(description=(
    "Apply a reviewed patch to its source file. "
    "Only call after reading fw_review and deciding the diff is correct."
))
def fw_apply(run_id: str) -> str:
    """Apply a patch to its source file."""
    from fw.patches import apply_patch
    from fw.runner import load_run

    try:
        run = load_run(run_id, _state_dir())
    except FileNotFoundError:
        return f"error: run record not found: {run_id}"

    if run["status"] != "ok":
        return f"error: run {run_id} has status {run['status']!r}, cannot apply"

    if run.get("output_path"):
        return f"run {run_id} has text output — read with fw_review; nothing to apply to a file"

    if not run["files"]:
        return f"error: run {run_id} has no files"

    file_path = Path(run["files"][0])
    apply_patch(run_id, file_path, _state_dir())

    run_file = _state_dir() / "runs" / f"{run_id}.json"
    try:
        run["applied_at"] = datetime.now(timezone.utc).isoformat()
        run_file.write_text(json.dumps(run, indent=2))
    except Exception:
        pass

    return f"applied {run_id} → {file_path}"


@mcp.tool(description=(
    "Discard a patch and stamp discarded_at on the run record. "
    "Pass discard_reason to record why (e.g. 'wrong variable names', "
    "'missed edge case', 'hallucinated imports'). Reasons are surfaced "
    "by fw report to identify patterns worth fixing in prompts or task types."
))
def fw_discard(run_id: str, discard_reason: str = "") -> str:
    """Discard a patch and stamp discarded_at on the run record."""
    from fw.patches import discard_patch

    discard_patch(run_id, _state_dir())

    run_file = _state_dir() / "runs" / f"{run_id}.json"
    if run_file.exists():
        try:
            run = json.loads(run_file.read_text())
            run["discarded_at"] = datetime.now(timezone.utc).isoformat()
            if discard_reason:
                run["discard_reason"] = discard_reason
            run_file.write_text(json.dumps(run, indent=2))
        except Exception:
            pass

    return f"discarded {run_id}"


@mcp.tool(description=(
    "Mark a text or JSON output as accepted. "
    "Call after fw_review when the output is correct — this resolves the pending state "
    "for summarise, web_search, audit_checklist and other non-code task types. "
    "For code patches, use fw_apply instead."
))
def fw_accept(run_id: str) -> str:
    """Stamp accepted_at on a text/json run record."""
    run_file = _state_dir() / "runs" / f"{run_id}.json"
    if not run_file.exists():
        return f"error: run record not found: {run_id}"
    try:
        run = json.loads(run_file.read_text())
    except Exception as e:
        return f"error reading run record: {e}"
    if run.get("status") != "ok":
        return f"error: run {run_id} has status {run.get('status')!r}; can only accept ok runs"
    if run.get("applied_at") or run.get("accepted_at"):
        return f"run {run_id} is already resolved"
    run["accepted_at"] = datetime.now(timezone.utc).isoformat()
    run_file.write_text(json.dumps(run, indent=2))
    return f"accepted {run_id}"


@mcp.tool(description=(
    "Fan out an advisory task (advise / critique / devils_advocate) to all eligible providers "
    "and return every response. Advisory runs are auto-accepted — no fw_accept needed. "
    "Pass a JSON object string with keys: task (required), instructions (required for context), "
    "sensitivity, allow_scarce. "
    "Returns one run_id + response per provider that succeeded."
))
def fw_council(task_json: str) -> str:
    """Run an advisory task across all eligible providers and collect every response."""
    from fw.config import load_providers
    from fw.patches import load_patch
    from fw.quota import QuotaTracker
    from fw.runner import load_run, run_council

    try:
        task = json.loads(task_json)
    except json.JSONDecodeError as e:
        return f"error: invalid JSON: {e}"

    providers = load_providers()
    tracker = QuotaTracker()

    results = run_council(task, providers, tracker, state_dir=_state_dir(), health=_health)

    if not results:
        return "error: no eligible providers available for council"

    lines = []
    for r in results:
        if r.status == "ok":
            lines.append(f"--- {r.provider} (run_id={r.run_id}) ---")
            if r.output_path:
                try:
                    lines.append(Path(r.output_path).read_text().strip())
                except OSError:
                    lines.append(f"[output file missing: {r.output_path}]")
            else:
                lines.append("[no output]")
        else:
            lines.append(f"--- {r.provider} [failed: {r.error}] ---")

    ok_count = sum(1 for r in results if r.status == "ok")
    lines.append(f"\ncouncil: {ok_count}/{len(results)} providers responded")
    return "\n\n".join(lines)


def main() -> None:
    asyncio.run(mcp.run_stdio_async())


if __name__ == "__main__":
    main()
