"""Shared config loading for providers.toml and policy.toml."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ModuleNotFoundError:
        sys.exit("fw: tomli is not installed. Run: pip install tomli")


BUNDLED_DIR = Path(__file__).resolve().parent / "defaults"  # present in wheels only


class ConfigError(Exception):
    """Config is missing. Raised, not sys.exit: an MCP tool must be able to reply."""


def _find_project_root(checkout: Path) -> Path:
    """Where config/, state/ and .env live.

    In order: $FW_HOME; the source checkout (editable installs); the current
    directory if it has its own config/; otherwise ~/.free-workers.
    """
    if os.environ.get("FW_HOME"):
        return Path(os.environ["FW_HOME"]).expanduser().resolve()
    for root in (checkout, Path.cwd()):
        if (root / "config" / "providers.toml").exists():
            return root
    return Path.home() / ".free-workers"


PROJECT_ROOT = _find_project_root(Path(__file__).resolve().parent.parent)


def _config_dir() -> Path:
    return PROJECT_ROOT / "config"


def _config_file(name: str, config_dir: Path | None = None) -> Path:
    """An explicit config_dir is used as is; otherwise fall back to the bundled file."""
    if config_dir:
        return config_dir / name
    own = _config_dir() / name
    bundled = BUNDLED_DIR / name
    return own if own.exists() or not bundled.exists() else bundled


def load_env() -> None:
    """Load API keys from .env files without overriding the environment."""
    from dotenv import load_dotenv

    load_dotenv()
    load_dotenv(PROJECT_ROOT / ".env")


def load_providers(config_dir: Path | None = None) -> dict[str, dict]:
    p = _config_file("providers.toml", config_dir)
    if not p.exists():
        raise ConfigError(f"fw: config not found: {p}")
    with p.open("rb") as f:
        providers = tomllib.load(f).get("providers", {})
    if p.parent == BUNDLED_DIR:
        # CLI agents may train on data until the user opts out, so the bundled
        # defaults leave them off. `fw init` writes an editable copy.
        for cfg in providers.values():
            if cfg.get("kind") == "cli":
                cfg["enabled"] = False
    return providers


def get_provider(name: str, config_dir: Path | None = None) -> dict:
    providers = load_providers(config_dir)
    if name not in providers:
        raise KeyError(f"Provider '{name}' not found in providers.toml")
    return providers[name]


def load_task_routes(config_dir: Path | None = None) -> dict[str, list[str]]:
    """Return the [task_routes] table from providers.toml (empty dict if absent)."""
    p = _config_file("providers.toml", config_dir)
    if not p.exists():
        return {}
    with p.open("rb") as f:
        return tomllib.load(f).get("task_routes", {})


def load_policy(config_dir: Path | None = None) -> dict:
    p = _config_file("policy.toml", config_dir)
    if not p.exists():
        raise ConfigError(f"fw: policy config not found: {p}")
    with p.open("rb") as f:
        return tomllib.load(f)


_ENV_TEMPLATE = """# API keys for Free Workers. Use free-tier accounts with no payment method.
GROQ_API_KEY=
GEMINI_API_KEY=
CLOUDFLARE_API_KEY=
CLOUDFLARE_ACCOUNT_ID=
"""


def _disable_cli_agents(toml_text: str) -> str:
    """Turn off every CLI provider, keeping the file's comments and layout."""
    sections = re.split(r"(?m)^(?=\[)", toml_text)
    return "".join(
        re.sub(r"(?m)^(enabled\s*=\s*)true", r"\1false", section)
        if re.search(r'(?m)^kind\s*=\s*"cli"', section) else section
        for section in sections
    )


def init_home(root: Path | None = None) -> list[Path]:
    """Write editable config and a .env template. Never overwrites a file."""
    root = root or PROJECT_ROOT
    (root / "config").mkdir(parents=True, exist_ok=True)
    wanted = {root / ".env": _ENV_TEMPLATE}
    for name in ("providers.toml", "policy.toml"):
        source = BUNDLED_DIR / name
        if source.exists():
            text = source.read_text()
            if name == "providers.toml":
                text = _disable_cli_agents(text)
            wanted[root / "config" / name] = text
    written = []
    for path, text in wanted.items():
        if not path.exists():
            path.write_text(text)
            written.append(path)
    return written
