"""
Repo integrity: every fw.X module imported by fw/*.py must be tracked by git.

This catches gitignore accidents like the fw/secrets_scan.py incident (2026-12-09),
where `secrets*` in .gitignore silently excluded a source module from the repo.
"""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).parent.parent


def _tracked_files() -> set[str]:
    result = subprocess.run(
        ["git", "ls-files", "fw/"],
        capture_output=True, text=True, cwd=ROOT, check=True,
    )
    return set(result.stdout.splitlines())


def _fw_imports(source_file: Path) -> set[str]:
    """Return the set of fw/* paths imported by source_file."""
    text = source_file.read_text()
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()

    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("fw."):
                    module_path = alias.name.replace(".", "/") + ".py"
                    imports.add(module_path)
        elif isinstance(node, ast.ImportFrom):
            if node.module and node.module.startswith("fw."):
                module_path = node.module.replace(".", "/") + ".py"
                imports.add(module_path)
    return imports


def test_all_fw_imports_are_tracked():
    tracked = _tracked_files()
    missing: list[tuple[str, str]] = []

    for source in sorted(ROOT.glob("fw/*.py")):
        rel = str(source.relative_to(ROOT))
        for imported_path in sorted(_fw_imports(source)):
            if imported_path not in tracked:
                missing.append((rel, imported_path))

    if missing:
        lines = [f"  {src} imports {imp!r} but it is not tracked by git" for src, imp in missing]
        raise AssertionError(
            "Untracked fw/ modules referenced in source:\n" + "\n".join(lines)
        )


def test_env_example_exists_and_has_no_real_keys():
    env_example = ROOT / ".env.example"
    assert env_example.exists(), ".env.example is missing from the repo"
    text = env_example.read_text()
    # Every KEY=<value> line must have an empty value
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            key, _, value = line.partition("=")
            assert value.strip() == "", (
                f".env.example must have empty values; {key!r} has value {value!r}"
            )
