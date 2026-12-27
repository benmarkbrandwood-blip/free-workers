"""
fw batch — run a task type against a set of files, one file per worker call.

Usage:
    fw batch docstrings --glob 'fw/*.py'
    fw batch docstrings --glob 'fw/*.py' --changed-since HEAD~1
    fw batch docstrings --glob 'fw/*.py' --dry-run

Writes a manifest to state/batch/<timestamp>_<task>.json with one entry per file.
"""

from __future__ import annotations

import ast
import json
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from fw.config import PROJECT_ROOT

# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------

def collect_files(
    task_type: str,
    glob_pattern: str,
    changed_since: str | None = None,
    base_dir: Path | None = None,
) -> list[Path]:
    """Return list of files matching glob_pattern, filtered for changed_since and task_type skip rules."""
    root = base_dir or Path.cwd()
    candidates = sorted(root.glob(glob_pattern))

    if changed_since:
        changed = _git_changed(changed_since, root)
        candidates = [f for f in candidates if str(f.relative_to(root)) in changed or str(f) in changed]

    # Deterministic pre-filter per task type.
    if task_type == "docstrings":
        candidates = [f for f in candidates if f.suffix == ".py" and not _fully_documented(f)]
    elif task_type == "type_hints":
        candidates = [f for f in candidates if f.suffix == ".py" and not _fully_typed(f)]

    return candidates


def dry_run_report(
    task_type: str,
    files: list[Path],
    providers: dict,
    tracker,
) -> str:
    """Return a human-readable dry-run summary."""
    lines: list[str] = [f"fw batch --dry-run: {task_type}"]
    lines.append(f"  files to process : {len(files)}")

    from fw.quota import QuotaTracker
    for name, cfg in providers.items():
        if not cfg.get("enabled"):
            continue
        ok, reason = tracker.can_proceed(name, cfg)
        remaining, effective = tracker.remaining(name, cfg)
        status = f"{remaining}/{effective} remaining" if effective else "unlimited"
        lines.append(f"  {name:<20} {'ok' if ok else 'skip':>4}  {status}  {'' if ok else reason}")

    lines.append("")
    for f in files[:20]:
        lines.append(f"  {f}")
    if len(files) > 20:
        lines.append(f"  ... and {len(files) - 20} more")
    return "\n".join(lines)


@dataclass
class BatchEntry:
    file: str
    run_id: str | None
    provider: str | None
    status: str          # ok | failed | skipped
    error: str
    patch_path: str | None
    ast_verified: bool | None
    tokens_in: int
    tokens_out: int


def run_batch(
    task_type: str,
    files: list[Path],
    task_base: dict,
    providers: dict,
    tracker,
    state_dir: Path | None = None,
    health=None,
) -> tuple[list[BatchEntry], Path]:
    """Run task_type against each file. Returns (entries, manifest_path)."""
    from fw.runner import run_task

    entries: list[BatchEntry] = []
    for f in files:
        task = dict(task_base)
        task["task"] = task_type
        task["files"] = [str(f)]
        task.pop("only", None)

        try:
            result = run_task(task, providers, tracker, state_dir=state_dir, health=health)
            entries.append(BatchEntry(
                file=str(f),
                run_id=result.run_id,
                provider=result.provider,
                status=result.status,
                error=result.error or "",
                patch_path=result.patch_path,
                ast_verified=result.ast_verified,
                tokens_in=result.tokens_in,
                tokens_out=result.tokens_out,
            ))
        except Exception as exc:
            entries.append(BatchEntry(
                file=str(f),
                run_id=None, provider=None, status="failed",
                error=str(exc), patch_path=None, ast_verified=None,
                tokens_in=0, tokens_out=0,
            ))

    manifest_path = _save_manifest(task_type, entries, state_dir)
    return entries, manifest_path


def print_batch_summary(entries: list[BatchEntry]) -> None:
    ok = [e for e in entries if e.status == "ok"]
    failed = [e for e in entries if e.status != "ok"]
    ast_ok = sum(1 for e in ok if e.ast_verified is True)
    ast_fail = sum(1 for e in ok if e.ast_verified is False)

    print(f"\nbatch: {len(ok)}/{len(entries)} ok", end="")
    if ast_ok or ast_fail:
        print(f"  (AST-verified: {ast_ok}, logic-changed: {ast_fail})", end="")
    print()

    col = "{:<50} {:<12} {:<20} {:<8}"
    print(col.format("FILE", "STATUS", "PROVIDER", "AST"))
    print("-" * 95)
    for e in entries:
        ast_str = {True: "verified", False: "changed!", None: "-"}.get(e.ast_verified, "-")
        fname = Path(e.file).name
        print(col.format(fname[:49], e.status[:11], (e.provider or "")[:19], ast_str))
        if e.error:
            print(f"  error: {e.error[:80]}")

    if failed:
        print(f"\n{len(failed)} file(s) failed — check errors above. Run individually with fw run.")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _git_changed(ref: str, root: Path) -> set[str]:
    """Return set of relative paths changed since ref."""
    try:
        out = subprocess.check_output(
            ["git", "diff", "--name-only", ref, "--"],
            cwd=root, text=True, stderr=subprocess.DEVNULL,
        )
        return set(out.strip().splitlines())
    except subprocess.CalledProcessError:
        return set()


def _fully_documented(path: Path) -> bool:
    """True if every public function/class/method already has a docstring."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return False
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name.startswith("_"):
                continue
            if not ast.get_docstring(node):
                return False
    return True


def _fully_typed(path: Path) -> bool:
    """True if every public function already has type annotations on all args and return."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return False
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("__"):
                continue
            if node.returns is None:
                return False
            if any(a.annotation is None for a in (*node.args.args, *node.args.posonlyargs)):
                return False
    return True


def _save_manifest(task_type: str, entries: list[BatchEntry], state_dir: Path | None) -> Path:
    base = state_dir or PROJECT_ROOT / "state"
    mdir = base / "batch"
    mdir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    path = mdir / f"{ts}_{task_type}.json"
    path.write_text(json.dumps([asdict(e) for e in entries], indent=2))
    return path
