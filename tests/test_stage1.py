"""Stage 1 acceptance tests — config loads, missing key reported clearly."""

from pathlib import Path
import subprocess
import sys
import os

import pytest

from fw.config import ConfigError, load_providers

FW = [sys.executable, "-m", "fw.cli"]
ROOT = Path(__file__).parent.parent


def test_providers_runs():
    r = subprocess.run(FW + ["providers"], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stderr
    assert "local_ollama" in r.stdout


def test_providers_shows_key_status():
    r = subprocess.run(FW + ["providers"], capture_output=True, text=True, cwd=ROOT)
    assert "YES" in r.stdout or "NO" in r.stdout or "--" in r.stdout


def test_providers_works_outside_project(tmp_path):
    """Config is found next to the package, whatever the current directory."""
    r = subprocess.run(
        FW + ["providers"],
        capture_output=True, text=True,
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
    )
    assert r.returncode == 0, r.stderr
    assert "local_ollama" in r.stdout


def test_missing_config_gives_named_error(tmp_path):
    with pytest.raises(ConfigError, match="providers.toml"):
        load_providers(tmp_path)
