"""Shared config loading for providers.toml and policy.toml."""

from __future__ import annotations

import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ModuleNotFoundError:
        sys.exit("fw: tomli is not installed. Run: pip install tomli")


def _config_dir() -> Path:
    return Path.cwd() / "config"


def load_providers(config_dir: Path | None = None) -> dict[str, dict]:
    p = (config_dir or _config_dir()) / "providers.toml"
    if not p.exists():
        sys.exit(f"fw: config not found: {p}\nRun from the free-workers project directory.")
    with p.open("rb") as f:
        return tomllib.load(f).get("providers", {})


def get_provider(name: str, config_dir: Path | None = None) -> dict:
    providers = load_providers(config_dir)
    if name not in providers:
        raise KeyError(f"Provider '{name}' not found in providers.toml")
    return providers[name]


def load_task_routes(config_dir: Path | None = None) -> dict[str, list[str]]:
    """Return the [task_routes] table from providers.toml (empty dict if absent)."""
    p = (config_dir or _config_dir()) / "providers.toml"
    if not p.exists():
        return {}
    with p.open("rb") as f:
        return tomllib.load(f).get("task_routes", {})


def load_policy(config_dir: Path | None = None) -> dict:
    p = (config_dir or _config_dir()) / "policy.toml"
    if not p.exists():
        sys.exit(f"fw: policy config not found: {p}\nRun from the free-workers project directory.")
    with p.open("rb") as f:
        return tomllib.load(f)
