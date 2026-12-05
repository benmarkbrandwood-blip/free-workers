"""fw — Free Workers CLI entry point."""

from __future__ import annotations

import argparse
import os
import sys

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


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="fw",
        description="Free Workers — delegate small tasks to free AI providers.",
    )
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    sub.add_parser("providers", help="List configured providers and key status")
    sub.add_parser("status", help="Show quota remaining per provider")

    args = parser.parse_args()

    if args.command == "providers":
        cmd_providers(args)
    elif args.command == "status":
        cmd_status(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
