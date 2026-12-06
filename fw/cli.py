"""fw — Free Workers CLI entry point."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

from fw.config import load_providers
from fw.quota import QuotaTracker


def _load_providers() -> dict:
    return load_providers()


def cmd_providers(args: argparse.Namespace) -> None:
    providers = _load_providers()
    if not providers:
        print("No providers configured.")
        return

    col = "{:<22} {:<5} {:<10} {:<8} {:<12} {}"
    print(col.format("NAME", "KIND", "ENABLED", "KEY SET", "LIMIT/DAY", "STATUS"))
    print("-" * 80)

    for name, cfg in providers.items():
        kind = cfg.get("kind", "?")
        enabled = "yes" if cfg.get("enabled", False) else "no"
        status = cfg.get("status", "?")

        key_env = cfg.get("api_key_env", "")
        if not key_env:
            key_set = "--"
        elif os.environ.get(key_env):
            key_set = "YES"
        else:
            key_set = "NO"

        rpd = cfg.get("rpd", 0)
        limit_str = cfg.get("limit", "")
        if limit_str:
            limit = limit_str
        elif rpd:
            limit = str(rpd)
        else:
            limit = "unlimited" if name == "local_ollama" else "unknown"

        print(col.format(name, kind, enabled, key_set, limit, status))


def cmd_status(args: argparse.Namespace) -> None:
    providers = _load_providers()
    tracker = QuotaTracker()
    statuses = tracker.status(providers)

    if not statuses:
        print("No enabled providers.")
        return

    col = "{:<24} {:<14} {:<14} {:<14} {}"
    print(col.format("PROVIDER", "USED TODAY", "DAILY CAP", "USED/MIN", "MIN CAP"))
    print("-" * 76)

    for s in statuses:
        day_used = str(s.used_today)
        day_cap = str(s.effective_day) if s.limit_day else "unlimited"
        min_used = str(s.used_minute)
        min_cap = str(s.effective_minute) if s.limit_minute else "--"
        print(col.format(s.provider, day_used, day_cap, min_used, min_cap))


def cmd_run(args: argparse.Namespace) -> None:
    from fw.runner import run_task

    task_path = Path(args.task_file)
    if not task_path.exists():
        print(f"fw: task file not found: {task_path}", file=sys.stderr)
        sys.exit(1)

    task = json.loads(task_path.read_text())
    providers = _load_providers()
    tracker = QuotaTracker()
    state_dir = Path(args.state_dir) if args.state_dir else None

    result = run_task(task, providers, tracker, state_dir=state_dir)

    if result.status == "ok":
        print(f"ok  run_id={result.run_id}  provider={result.provider}")
        if result.patch_path:
            print(f"    patch: {result.patch_path}")
    elif result.status == "refused":
        print(f"refused: {result.error}", file=sys.stderr)
        sys.exit(2)
    else:
        print(f"failed [{result.status}]: {result.error}", file=sys.stderr)
        sys.exit(1)


def cmd_review(args: argparse.Namespace) -> None:
    from fw.patches import load_patch

    state_dir = Path(args.state_dir) if args.state_dir else None
    try:
        diff = load_patch(args.run_id, state_dir)
        print(diff, end="")
    except FileNotFoundError:
        print(f"fw: no patch found for run {args.run_id!r}", file=sys.stderr)
        sys.exit(1)


def cmd_apply(args: argparse.Namespace) -> None:
    from fw.patches import apply_patch
    from fw.runner import load_run

    state_dir = Path(args.state_dir) if args.state_dir else None
    try:
        run = load_run(args.run_id, state_dir)
    except FileNotFoundError:
        print(f"fw: run record not found: {args.run_id}", file=sys.stderr)
        sys.exit(1)

    if run["status"] != "ok":
        print(f"fw: run {args.run_id} has status {run['status']!r}, cannot apply", file=sys.stderr)
        sys.exit(1)

    if not run["files"]:
        print(f"fw: run {args.run_id} has no files", file=sys.stderr)
        sys.exit(1)

    file_path = Path(run["files"][0])
    apply_patch(args.run_id, file_path, state_dir)

    runs_dir = (state_dir or Path.cwd() / "state") / "runs"
    run_file = runs_dir / f"{args.run_id}.json"
    if run_file.exists():
        run_data = json.loads(run_file.read_text())
        run_data["applied_at"] = datetime.now(timezone.utc).isoformat()
        run_file.write_text(json.dumps(run_data, indent=2))

    print(f"applied {args.run_id} → {file_path}")


def cmd_verify(args: argparse.Namespace) -> None:
    from fw.verify import verify_providers

    providers = _load_providers()
    results = verify_providers(providers)

    col = "{:<24} {:<10} {:<10} {}"
    print(col.format("PROVIDER", "STATUS", "LATENCY", "NOTE"))
    print("-" * 76)

    any_failed = False
    for r in results:
        latency = f"{r.latency_ms} ms" if r.latency_ms is not None else "--"
        print(col.format(r.provider, r.status, latency, r.note))
        if r.status == "failed":
            any_failed = True

    if any_failed:
        sys.exit(1)


def cmd_discard(args: argparse.Namespace) -> None:
    from fw.patches import discard_patch

    state_dir = Path(args.state_dir) if args.state_dir else None
    discard_patch(args.run_id, state_dir)

    runs_dir = (state_dir or Path.cwd() / "state") / "runs"
    run_file = runs_dir / f"{args.run_id}.json"
    if run_file.exists():
        run_data = json.loads(run_file.read_text())
        run_data["discarded_at"] = datetime.now(timezone.utc).isoformat()
        run_file.write_text(json.dumps(run_data, indent=2))

    print(f"discarded {args.run_id}")


def cmd_dashboard(args: argparse.Namespace) -> None:
    from fw.dashboard import open_dashboard

    state_dir = Path(args.state_dir) if args.state_dir else None
    out = open_dashboard(state_dir=state_dir, open_browser=not args.no_open)
    print(f"dashboard: {out}")


def cmd_install_desktop(args: argparse.Namespace) -> None:
    from fw.dashboard import install_desktop

    project_dir = Path(args.project_dir) if args.project_dir else None
    dest = Path(args.dest) if args.dest else None
    out = install_desktop(project_dir=project_dir, dest=dest)
    print(f"installed: {out}")


def cmd_report(args: argparse.Namespace) -> None:
    from fw.report import load_report

    state_dir = Path(args.state_dir) if args.state_dir else None
    summary = load_report(state_dir)

    if summary.total_runs == 0:
        print("No runs recorded yet.")
        return

    date_range = ""
    if summary.start_date and summary.end_date:
        date_range = f"  ({summary.start_date} – {summary.end_date})"

    col = "{:<24} {:>6} {:>5} {:>7} {:>8} {:>10} {:>8} {:>10} {:>11}"
    print(col.format("PROVIDER", "TOTAL", "OK", "FAILED", "APPLIED", "DISCARDED", "PENDING", "TOKENS IN", "TOKENS OUT"))
    print("-" * 100)

    for s in summary.by_provider:
        print(col.format(
            s.provider, s.total, s.ok, s.failed,
            s.applied, s.discarded, s.pending,
            s.tokens_in, s.tokens_out,
        ))

    print()
    ok_total = sum(s.ok for s in summary.by_provider)
    failed_total = sum(s.failed for s in summary.by_provider)
    applied_total = sum(s.applied for s in summary.by_provider)
    discarded_total = sum(s.discarded for s in summary.by_provider)
    print(f"Total {summary.total_runs} runs{date_range} — {ok_total} ok, {failed_total} failed")
    print(f"Tokens delegated: {summary.tokens_in_total:,} in / {summary.tokens_out_total:,} out")
    if ok_total > 0:
        rate = int(100 * applied_total / ok_total)
        print(f"Acceptance rate: {rate}% ({applied_total}/{ok_total} ok runs applied, {discarded_total} discarded)")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="fw",
        description="Free Workers — delegate small tasks to free AI providers.",
    )
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    sub.add_parser("providers", help="List configured providers and key status")
    sub.add_parser("status", help="Show quota remaining per provider")

    p_run = sub.add_parser("run", help="Run a task from a JSON file")
    p_run.add_argument("task_file", help="Path to task JSON file")
    p_run.add_argument("--state-dir", default=None, help="Override state directory")

    p_review = sub.add_parser("review", help="Print the diff for a completed run")
    p_review.add_argument("run_id", help="Run ID (from fw run output)")
    p_review.add_argument("--state-dir", default=None, help="Override state directory")

    p_apply = sub.add_parser("apply", help="Apply a patch to its source file")
    p_apply.add_argument("run_id", help="Run ID to apply")
    p_apply.add_argument("--state-dir", default=None, help="Override state directory")

    p_discard = sub.add_parser("discard", help="Discard a patch and its run record")
    p_discard.add_argument("run_id", help="Run ID to discard")
    p_discard.add_argument("--state-dir", default=None, help="Override state directory")

    p_verify = sub.add_parser("verify", help="Send a test prompt to each enabled provider")
    # --scarce removed: CLI providers are now always verified

    p_report = sub.add_parser("report", help="Summarise runs: acceptance rate, tokens saved")
    p_report.add_argument("--state-dir", default=None, help="Override state directory")

    p_dashboard = sub.add_parser("dashboard", help="Open HTML dashboard in browser")
    p_dashboard.add_argument("--state-dir", default=None, help="Override state directory")
    p_dashboard.add_argument("--no-open", action="store_true", help="Write HTML but don't open browser")

    p_desktop = sub.add_parser("install-desktop", help="Install .desktop launcher entry")
    p_desktop.add_argument("--project-dir", default=None, help="Project root (default: cwd)")
    p_desktop.add_argument("--dest", default=None, help="Override destination .desktop path")

    args = parser.parse_args()

    if args.command == "providers":
        cmd_providers(args)
    elif args.command == "status":
        cmd_status(args)
    elif args.command == "run":
        cmd_run(args)
    elif args.command == "review":
        cmd_review(args)
    elif args.command == "apply":
        cmd_apply(args)
    elif args.command == "discard":
        cmd_discard(args)
    elif args.command == "verify":
        cmd_verify(args)
    elif args.command == "report":
        cmd_report(args)
    elif args.command == "dashboard":
        cmd_dashboard(args)
    elif args.command == "install-desktop":
        cmd_install_desktop(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
