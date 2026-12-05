"""fw — Free Workers CLI entry point."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ModuleNotFoundError:
        sys.exit("fw: tomli is not installed. Run: pip install tomli")


def _providers_file() -> Path:
    return Path.cwd() / "config" / "providers.toml"


def _load_providers() -> dict:
    p = _providers_file()
    if not p.exists():
        sys.exit(f"fw: config not found: {p}\nRun from the free-workers project directory.")
    with p.open("rb") as f:
        return tomllib.load(f)


def cmd_providers(args: argparse.Namespace) -> None:
    data = _load_providers()
    providers = data.get("providers", {})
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
    print("fw status: not yet implemented (Stage 3)")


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
