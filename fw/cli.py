"""fw — Free Workers CLI entry point."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


from fw.config import PROJECT_ROOT, load_env

load_env()

from fw.config import load_providers
from fw.health import HealthTracker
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


_KNOWN_TASK_TYPES = {
    "docstrings", "rename", "summarise", "tests_draft", "alternatives",
    "type_hints", "review", "audit_checklist", "extract_facts", "log_summarise",
    "triage", "web_search", "fix_defect", "claim_check", "doc_sync", "gen_fixture",
    "advise", "critique", "devils_advocate",
}


def _build_task_from_args(args: argparse.Namespace) -> dict:
    first = args.task_args[0]
    rest = args.task_args[1:]
    if first in _KNOWN_TASK_TYPES:
        task: dict = {"task": first, "sensitivity": args.sensitivity}
        if rest:
            task["files"] = rest
        if args.instructions:
            task["instructions"] = args.instructions
        if args.only:
            task["only"] = args.only
        if args.allow_scarce:
            task["allow_scarce"] = True
    else:
        task_path = Path(first)
        if not task_path.exists():
            print(f"fw: task file not found: {task_path}", file=sys.stderr)
            sys.exit(1)
        task = json.loads(task_path.read_text())
    return task


def cmd_run(args: argparse.Namespace) -> None:
    from fw.runner import run_council, run_task

    task = _build_task_from_args(args)
    providers = _load_providers()
    tracker = QuotaTracker()
    state_dir = Path(args.state_dir) if args.state_dir else None
    actual_state_dir = state_dir or PROJECT_ROOT / "state"
    health = HealthTracker(state_dir=actual_state_dir)

    if getattr(args, "ensemble", False) or getattr(args, "council", False):
        results = run_council(task, providers, tracker, state_dir=state_dir, health=health)
        if not results:
            print("fw: council returned no results (no eligible providers)", file=sys.stderr)
            sys.exit(1)
        ok = [r for r in results if r.status == "ok"]
        for r in results:
            if r.status == "ok":
                line = f"ok  run_id={r.run_id}  provider={r.provider}"
                if r.output_path:
                    line += f"\n    output: {r.output_path}"
                print(line)
            else:
                print(f"failed [{r.status}] provider={r.provider}: {r.error}", file=sys.stderr)
        print(f"\ncouncil: {len(ok)}/{len(results)} providers responded")

        if getattr(args, "ensemble", False) and ok:
            from fw.ensemble import ensemble_summary, merge_findings
            merged = merge_findings(ok, min_agreement=getattr(args, "min_agreement", 1))
            provider_names = [r.provider for r in ok if r.provider]
            print()
            print(ensemble_summary(merged, provider_names))
        return

    result = run_task(task, providers, tracker, state_dir=state_dir, health=health)

    if result.status == "ok":
        print(f"ok  run_id={result.run_id}  provider={result.provider}")
        if result.patch_path:
            print(f"    patch: {result.patch_path}")
        if result.output_path:
            print(f"    output: {result.output_path}")
    elif result.status == "refused":
        print(f"refused: {result.error}", file=sys.stderr)
        sys.exit(2)
    else:
        print(f"failed [{result.status}]: {result.error}", file=sys.stderr)
        sys.exit(1)


def cmd_review(args: argparse.Namespace) -> None:
    from fw.patches import load_patch
    from fw.runner import load_run

    state_dir = Path(args.state_dir) if args.state_dir else None
    actual_state_dir = state_dir or PROJECT_ROOT / "state"

    try:
        run = load_run(args.run_id, actual_state_dir)
        if run.get("output_path"):
            output_file = Path(run["output_path"])
            if output_file.exists():
                print(output_file.read_text(), end="")
                return
            print(f"fw: output file not found: {run['output_path']!r}", file=sys.stderr)
            sys.exit(1)
    except FileNotFoundError:
        pass  # no run record — fall through to patch lookup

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

    if run.get("output_path"):
        print(f"fw: run {args.run_id} has text output — read with fw review; nothing to apply")
        sys.exit(0)

    if not run["files"]:
        print(f"fw: run {args.run_id} has no files", file=sys.stderr)
        sys.exit(1)

    file_path = Path(run["files"][0])
    apply_patch(args.run_id, file_path, state_dir)

    runs_dir = (state_dir or PROJECT_ROOT / "state") / "runs"
    run_file = runs_dir / f"{args.run_id}.json"
    if run_file.exists():
        run_data = json.loads(run_file.read_text())
        run_data["applied_at"] = datetime.now(timezone.utc).isoformat()
        run_file.write_text(json.dumps(run_data, indent=2))

    print(f"applied {args.run_id} → {file_path}")


def cmd_verify(args: argparse.Namespace) -> None:
    from fw.verify import save_verify_cache, verify_providers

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

    save_verify_cache(results)

    if any_failed:
        sys.exit(1)


def cmd_discard(args: argparse.Namespace) -> None:
    from fw.patches import discard_patch

    state_dir = Path(args.state_dir) if args.state_dir else None
    discard_patch(args.run_id, state_dir)

    runs_dir = (state_dir or PROJECT_ROOT / "state") / "runs"
    run_file = runs_dir / f"{args.run_id}.json"
    if run_file.exists():
        run_data = json.loads(run_file.read_text())
        run_data["discarded_at"] = datetime.now(timezone.utc).isoformat()
        reason = getattr(args, "reason", "")
        if reason:
            run_data["discard_reason"] = reason
        run_file.write_text(json.dumps(run_data, indent=2))

    print(f"discarded {args.run_id}")


def cmd_accept(args: argparse.Namespace) -> None:
    """Stamp accepted_at on a text/json run record (the acceptance path for non-code outputs)."""
    state_dir = Path(args.state_dir) if args.state_dir else None
    runs_dir = (state_dir or PROJECT_ROOT / "state") / "runs"
    run_file = runs_dir / f"{args.run_id}.json"
    if not run_file.exists():
        print(f"fw: run record not found: {args.run_id}", file=sys.stderr)
        sys.exit(1)
    run_data = json.loads(run_file.read_text())
    if run_data.get("status") != "ok":
        print(f"fw: run {args.run_id} status is {run_data.get('status')!r}; can only accept ok runs", file=sys.stderr)
        sys.exit(1)
    if run_data.get("applied_at") or run_data.get("accepted_at"):
        print(f"fw: run {args.run_id} already resolved", file=sys.stderr)
        sys.exit(1)
    run_data["accepted_at"] = datetime.now(timezone.utc).isoformat()
    run_file.write_text(json.dumps(run_data, indent=2))
    print(f"accepted {args.run_id}")


def cmd_batch(args: argparse.Namespace) -> None:
    from fw.batch import collect_files, dry_run_report, print_batch_summary, run_batch

    task_type = args.task_type
    state_dir = Path(args.state_dir) if args.state_dir else None
    actual_state_dir = state_dir or PROJECT_ROOT / "state"
    providers = _load_providers()
    tracker = QuotaTracker()
    health = HealthTracker(state_dir=actual_state_dir)

    files = collect_files(
        task_type,
        args.glob,
        changed_since=args.changed_since or None,
    )

    if args.dry_run:
        print(dry_run_report(task_type, files, providers, tracker))
        return

    if not files:
        print(f"fw batch: no files to process for {task_type!r} with glob {args.glob!r}")
        return

    print(f"fw batch: {task_type} — {len(files)} file(s) to process")
    task_base: dict = {}
    if args.sensitivity:
        task_base["sensitivity"] = args.sensitivity
    if args.constraints:
        task_base["constraints"] = args.constraints
    if args.conventions:
        task_base["conventions"] = args.conventions

    entries, manifest = run_batch(
        task_type, files, task_base, providers, tracker,
        state_dir=state_dir, health=health,
    )
    print_batch_summary(entries)
    print(f"\nmanifest: {manifest}")


def cmd_bench(args: argparse.Namespace) -> None:
    from fw.bench import list_cases, load_results, print_table, run_case, run_smoke, run_stage

    if args.list:
        cases = list_cases()
        if not cases:
            print("No bench cases found.")
        else:
            for c in cases:
                print(c)
        return

    if args.results:
        print_table(load_results())
        return

    repeats = max(1, getattr(args, "repeats", 1) or 1)

    if getattr(args, "smoke", False):
        if not args.providers:
            print("fw bench: --providers required", file=sys.stderr)
            sys.exit(1)
        provider_names = [p.strip() for p in args.providers.split(",")]
        results = run_smoke(provider_names, repeats=repeats)
        if not results:
            print("fw bench: no smoke cases found (tag cases with \"smoke\": true in case.json)")
        else:
            print_table(results, repeats=repeats)
        return

    running_batch = getattr(args, "all", False) or bool(args.stage)
    if running_batch:
        if not args.providers:
            print("fw bench: --providers required", file=sys.stderr)
            sys.exit(1)
        provider_names = [p.strip() for p in args.providers.split(",")]
        prefix = "" if getattr(args, "all", False) else args.stage
        results = run_stage(prefix, provider_names, repeats=repeats)
        if not results:
            print(f"fw bench: no cases found for prefix {prefix!r}" if prefix else "fw bench: no cases found")
        else:
            print_table(results, repeats=repeats)
        return

    if not args.case_id:
        print("fw bench: specify a case_id, --stage <prefix>, --all, --smoke, --list, or --results", file=sys.stderr)
        sys.exit(1)

    if not args.providers:
        print("fw bench: --providers required (e.g. --providers groq,local_ollama)", file=sys.stderr)
        sys.exit(1)

    provider_names = [p.strip() for p in args.providers.split(",")]
    results = run_case(args.case_id, provider_names, repeats=repeats)
    print_table(results, repeats=repeats)


def cmd_dashboard(args: argparse.Namespace) -> None:
    from fw.dashboard import open_dashboard

    state_dir = Path(args.state_dir) if args.state_dir else None
    out = open_dashboard(state_dir=state_dir, open_browser=not args.no_open)
    print(f"dashboard: {out}")


def cmd_install_desktop(args: argparse.Namespace) -> None:
    from fw.dashboard import install_desktop, install_mcp

    project_dir = Path(args.project_dir) if args.project_dir else None
    dest = Path(args.dest) if args.dest else None
    out = install_desktop(project_dir=project_dir, dest=dest)
    print(f"installed desktop entry: {out}")
    mcp_out = install_mcp(project_dir=project_dir)
    print(f"registered MCP server:   {mcp_out}")
    print("Restart Claude Code to pick up the MCP server in all sessions.")


def cmd_install_mcp(args: argparse.Namespace) -> None:
    from fw.dashboard import install_mcp

    project_dir = Path(args.project_dir) if args.project_dir else None
    out = install_mcp(project_dir=project_dir)
    print(f"registered MCP server: {out}")
    print("Restart Claude Code to pick up the free-workers MCP server in all sessions.")


def _cmd_report_routes(args: argparse.Namespace) -> None:
    from fw.report import load_route_comparison

    state_dir = Path(args.state_dir) if args.state_dir else None
    comparisons = load_route_comparison(state_dir)

    print("Learned Route Comparison")
    print("=" * 70)
    print("(LCB = acceptance lower-confidence-bound, reliable = ≥8 runs)")
    print()

    for cmp in comparisons:
        print(f"  {cmp.task}")
        static_str = " → ".join(cmp.static_order) if cmp.static_order else "(none)"
        learned_str = " → ".join(cmp.learned_order) if cmp.learned_order else "(none)"
        match = " ✓" if cmp.static_order[:len(cmp.learned_order)] == cmp.learned_order else ""
        print(f"    static : {static_str}")
        print(f"    learned: {learned_str}{match}")
        for b in sorted(cmp.buckets, key=lambda x: (x["lcb"] is None, -(x["lcb"] or 0))):
            n_str = str(b["n"]) if b["n"] else "0"
            rate_str = f"{int(b['rate']*100)}%" if b["rate"] is not None else "--"
            lcb_str = f"{int(b['lcb']*100)}%" if b["lcb"] is not None else "--"
            flag = "" if b["reliable"] else "  (need ≥8)"
            print(f"      {b['provider']:<22} n={n_str:<4} rate={rate_str:<6} lcb={lcb_str}{flag}")
        print()


def cmd_prompts(args: argparse.Namespace) -> None:
    from fw.report import load_prompts_analysis

    state_dir = Path(args.state_dir) if args.state_dir else None
    analysis = load_prompts_analysis(state_dir)

    if not analysis:
        print("No discarded runs recorded yet.")
        print("Use  fw discard --reason '...'  or  fw_discard(run_id, discard_reason='...')")
        print("to record why output was rejected — patterns will appear here.")
        return

    has_reasons = any(a["reasons"] for a in analysis)
    if not has_reasons:
        print("Discards recorded but no reasons noted.")
        print("Add reasons with  fw discard --reason '...'  to build up patterns.")
        print()

    print("Prompt Improvement Analysis")
    print("=" * 44)

    for a in analysis:
        note_count = len(a["reasons"])
        header = f"\n{a['task']}  —  {a['total_discards']} discard(s), {note_count} with note(s)"
        print(header)
        if a["reasons"]:
            counts: dict[str, int] = {}
            for r in a["reasons"]:
                counts[r] = counts.get(r, 0) + 1
            for reason, count in sorted(counts.items(), key=lambda x: x[1], reverse=True):
                suffix = f"  ({count}×)" if count > 1 else ""
                print(f"  · {reason}{suffix}")
        else:
            print("  (no reasons recorded for this task type)")


def cmd_report(args: argparse.Namespace) -> None:
    if getattr(args, "routes", False):
        _cmd_report_routes(args)
        return

    from fw.report import load_report

    state_dir = Path(args.state_dir) if args.state_dir else None
    summary = load_report(state_dir)

    if summary.total_runs == 0:
        print("No runs recorded yet.")
        return

    date_range = ""
    if summary.start_date and summary.end_date:
        date_range = f"  ({summary.start_date} – {summary.end_date})"

    col = "{:<24} {:>6} {:>5} {:>7} {:>8} {:>9} {:>10} {:>8} {:>10} {:>11}"
    print(col.format("PROVIDER", "TOTAL", "OK", "FAILED", "APPLIED", "ACCEPTED", "DISCARDED", "PENDING", "TOKENS IN", "TOKENS OUT"))
    print("-" * 110)

    for s in summary.by_provider:
        print(col.format(
            s.provider, s.total, s.ok, s.failed,
            s.applied, s.accepted, s.discarded, s.pending,
            s.tokens_in, s.tokens_out,
        ))

    print()
    ok_total = sum(s.ok for s in summary.by_provider)
    failed_total = sum(s.failed for s in summary.by_provider)
    applied_total = sum(s.applied for s in summary.by_provider)
    accepted_total = sum(s.accepted for s in summary.by_provider)
    discarded_total = sum(s.discarded for s in summary.by_provider)
    print(f"Total {summary.total_runs} runs{date_range} — {ok_total} ok, {failed_total} failed")
    print(f"Tokens delegated: {summary.tokens_in_total:,} in / {summary.tokens_out_total:,} out")
    advisory_total = sum(t.advisory for t in summary.by_task)
    reviewable = ok_total - advisory_total  # advice is never reviewed
    if reviewable > 0:
        kept = applied_total + accepted_total
        rate = int(100 * kept / reviewable)
        print(f"Acceptance rate: {rate}% ({applied_total} applied + {accepted_total} accepted = {kept}/{reviewable} reviewable runs kept, {discarded_total} discarded; {advisory_total} advisory runs excluded)")

    if summary.by_task:
        print()
        col2 = "{:<26} {:>6} {:>5} {:>8} {:>9} {:>10} {:>8} {:>12}"
        print(col2.format("TASK TYPE", "TOTAL", "OK", "APPLIED", "ACCEPTED", "DISCARDED", "PENDING", "ACCEPTANCE"))
        print("-" * 90)
        for t in summary.by_task:
            rate = f"{t.acceptance_rate}%" if t.ok > 0 else "--"
            print(col2.format(t.task[:25], t.total, t.ok, t.applied, t.accepted, t.discarded, t.pending, rate))

    if summary.by_task_provider:
        print()
        col3 = "{:<20} {:<22} {:>6} {:>5} {:>8} {:>9} {:>10}"
        print(col3.format("TASK", "PROVIDER", "TOTAL", "OK", "APPLIED", "ACCEPTED", "DISCARDED"))
        print("-" * 85)
        for tp in summary.by_task_provider:
            print(col3.format(tp.task[:19], tp.provider[:21], tp.total, tp.ok, tp.applied, tp.accepted, tp.discarded))

    if summary.discard_reasons:
        print()
        print(f"Discard reasons ({len(summary.discard_reasons)} of {discarded_total} discards have notes):")
        for d in summary.discard_reasons:
            tag = f"  {d['run_id']}  [{d['provider']}]"
            if d["task"]:
                tag += f"  {d['task']}"
            print(tag)
            print(f"    → {d['reason']}")


def cmd_init(args: argparse.Namespace) -> None:
    from fw.config import PROJECT_ROOT, init_home

    for path in init_home():
        print(f"wrote {path}")
    print(f"Free Workers folder: {PROJECT_ROOT}")


def main() -> None:
    from fw.config import ConfigError

    try:
        _main()
    except ConfigError as e:
        sys.exit(str(e))


def _main() -> None:
    parser = argparse.ArgumentParser(
        prog="fw",
        description="Free Workers — delegate small tasks to free AI providers.",
    )
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    sub.add_parser("init", help="Write editable config and .env to the Free Workers folder")
    sub.add_parser("providers", help="List configured providers and key status")
    sub.add_parser("status", help="Show quota remaining per provider")

    p_run = sub.add_parser(
        "run",
        help="Run a task: JSON file OR shorthand task_type [file...]",
    )
    p_run.add_argument(
        "task_args", nargs="+", metavar="TASK",
        help="JSON file, OR: TASK_TYPE [FILE [FILE...]]",
    )
    p_run.add_argument("--only", default="", help="Pin to this provider (overrides routing)")
    p_run.add_argument("--sensitivity", default="P2", help="Privacy level: P0, P1, or P2 (default P2)")
    p_run.add_argument("--instructions", default="", help="Extra instructions for shorthand tasks")
    p_run.add_argument("--allow-scarce", action="store_true", dest="allow_scarce", help="Include scarce CLI providers")
    p_run.add_argument("--council", action="store_true", help="Fan out to all eligible providers (advisory/council mode)")
    p_run.add_argument("--ensemble", action="store_true", help="Fan out to all providers + merge JSON findings by quote (review/audit tasks)")
    p_run.add_argument("--min-agreement", type=int, default=1, dest="min_agreement", metavar="N", help="With --ensemble: keep findings agreed by at least N providers (default 1)")
    p_run.add_argument("--state-dir", default=None, help="Override state directory")

    p_review = sub.add_parser("review", help="Print the diff for a completed run")
    p_review.add_argument("run_id", help="Run ID (from fw run output)")
    p_review.add_argument("--state-dir", default=None, help="Override state directory")

    p_apply = sub.add_parser("apply", help="Apply a patch to its source file")
    p_apply.add_argument("run_id", help="Run ID to apply")
    p_apply.add_argument("--state-dir", default=None, help="Override state directory")

    p_discard = sub.add_parser("discard", help="Discard a patch and its run record")
    p_discard.add_argument("run_id", help="Run ID to discard")
    p_discard.add_argument("--reason", default="", help="Why the patch was discarded (recorded for fw report)")
    p_discard.add_argument("--state-dir", default=None, help="Override state directory")

    p_accept = sub.add_parser("accept", help="Mark a text/json output as accepted (resolves pending state)")
    p_accept.add_argument("run_id", help="Run ID to accept")
    p_accept.add_argument("--state-dir", default=None, help="Override state directory")

    p_verify = sub.add_parser("verify", help="Send a test prompt to each enabled provider")
    # --scarce removed: CLI providers are now always verified

    p_report = sub.add_parser("report", help="Summarise runs: acceptance rate, tokens saved")
    p_report.add_argument("--state-dir", default=None, help="Override state directory")
    p_report.add_argument("--routes", action="store_true", help="Compare static task routes against learned acceptance stats")

    p_prompts = sub.add_parser("prompts", help="Analyse discard reasons to improve task prompts")
    p_prompts.add_argument("--state-dir", default=None, help="Override state directory")

    p_dashboard = sub.add_parser("dashboard", help="Open HTML dashboard in browser")
    p_dashboard.add_argument("--state-dir", default=None, help="Override state directory")
    p_dashboard.add_argument("--no-open", action="store_true", help="Write HTML but don't open browser")

    p_desktop = sub.add_parser("install-desktop", help="Install .desktop launcher and register MCP server globally")
    p_desktop.add_argument("--project-dir", default=None, help="Project root (default: cwd)")
    p_desktop.add_argument("--dest", default=None, help="Override destination .desktop path")

    p_install_mcp = sub.add_parser(
        "install-mcp",
        help="Register free-workers MCP server in ~/.mcp.json (all Claude Code sessions)",
    )
    p_install_mcp.add_argument("--project-dir", default=None, help="Project root (default: cwd)")

    p_batch = sub.add_parser("batch", help="Run a task type against a set of files")
    p_batch.add_argument("task_type", help="Task type (e.g. docstrings, type_hints, review)")
    p_batch.add_argument("--glob", required=True, metavar="PATTERN", help="Glob pattern for files, e.g. 'fw/*.py'")
    p_batch.add_argument("--changed-since", default="", metavar="REF", help="Only process files changed since git ref (e.g. HEAD~1)")
    p_batch.add_argument("--dry-run", action="store_true", help="List files and quota, don't run")
    p_batch.add_argument("--sensitivity", default="", help="Privacy level: P0, P1, P2 (default: normal)")
    p_batch.add_argument("--constraints", default="", help="Short rules to pass to the worker (e.g. 'do not rename public API')")
    p_batch.add_argument("--conventions", default="", help="Style conventions to pass to the worker (e.g. 'Google-style docstrings')")
    p_batch.add_argument("--state-dir", default=None, help="Override state directory")

    p_bench = sub.add_parser("bench", help="Run a benchmark case against providers")
    p_bench.add_argument("case_id", nargs="?", default="", help="Bench case ID to run")
    p_bench.add_argument("--providers", default="", help="Comma-separated provider names")
    p_bench.add_argument("--stage", default="", metavar="PREFIX", help="Run all cases matching prefix (e.g. s3)")
    p_bench.add_argument("--all", action="store_true", help="Run all available cases")
    p_bench.add_argument("--smoke", action="store_true", help="Run only smoke-tagged cases (nightly health check)")
    p_bench.add_argument("--repeats", type=int, default=1, metavar="N", help="Run each case N times (default 1); report mean and range")
    p_bench.add_argument("--list", action="store_true", help="List available bench cases")
    p_bench.add_argument("--results", action="store_true", help="Show past bench results")

    args = parser.parse_args()

    if args.command == "init":
        cmd_init(args)
    elif args.command == "providers":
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
    elif args.command == "accept":
        cmd_accept(args)
    elif args.command == "verify":
        cmd_verify(args)
    elif args.command == "report":
        cmd_report(args)
    elif args.command == "prompts":
        cmd_prompts(args)
    elif args.command == "dashboard":
        cmd_dashboard(args)
    elif args.command == "install-desktop":
        cmd_install_desktop(args)
    elif args.command == "install-mcp":
        cmd_install_mcp(args)
    elif args.command == "batch":
        cmd_batch(args)
    elif args.command == "bench":
        cmd_bench(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
