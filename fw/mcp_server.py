"""MCP server for Free Workers — exposes fw tools to Claude."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

from mcp.server.mcpserver import MCPServer

from fw.health import HealthTracker

mcp = MCPServer(
    "fw",
    description="Free Workers — delegate small tasks to free-tier AI providers",
)

# Shared circuit breaker — persists across fw_run calls within this process.
_health = HealthTracker()


def _state_dir() -> Path:
    return Path.cwd() / "state"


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
    "Return the unified diff for a completed run. "
    "Read this before deciding whether to call fw_apply."
))
def fw_review(run_id: str) -> str:
    """Return the diff for a run."""
    from fw.patches import load_patch

    try:
        return load_patch(run_id, _state_dir())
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


@mcp.tool(description="Discard a patch and stamp discarded_at on the run record.")
def fw_discard(run_id: str) -> str:
    """Discard a patch and stamp discarded_at on the run record."""
    from fw.patches import discard_patch

    discard_patch(run_id, _state_dir())

    run_file = _state_dir() / "runs" / f"{run_id}.json"
    if run_file.exists():
        try:
            run = json.loads(run_file.read_text())
            run["discarded_at"] = datetime.now(timezone.utc).isoformat()
            run_file.write_text(json.dumps(run, indent=2))
        except Exception:
            pass

    return f"discarded {run_id}"


if __name__ == "__main__":
    asyncio.run(mcp.run_stdio_async())
