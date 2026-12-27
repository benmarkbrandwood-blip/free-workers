"""Patch storage: create, load, apply, discard. Never edits source files directly."""

from __future__ import annotations

import difflib
from pathlib import Path

from fw.config import PROJECT_ROOT


def _patches_dir(state_dir: Path | None) -> Path:
    base = state_dir if state_dir is not None else PROJECT_ROOT / "state"
    return base / "patches"


def make_patch(
    run_id: str,
    file_path: Path,
    original: str,
    patched: str,
    state_dir: Path | None = None,
) -> Path:
    """
    Store a unified diff plus original and patched content backups.
    Returns the path to the .diff file. Never touches the source file.
    """
    patches_dir = _patches_dir(state_dir)
    patches_dir.mkdir(parents=True, exist_ok=True)

    suffix = file_path.suffix or ""
    name = file_path.name

    diff_lines = list(difflib.unified_diff(
        original.splitlines(keepends=True),
        patched.splitlines(keepends=True),
        fromfile=f"a/{name}",
        tofile=f"b/{name}",
    ))

    patch_path = patches_dir / f"{run_id}.diff"
    patch_path.write_text("".join(diff_lines))
    (patches_dir / f"{run_id}_original{suffix}").write_text(original)
    (patches_dir / f"{run_id}_patched{suffix}").write_text(patched)

    return patch_path


def load_patch(run_id: str, state_dir: Path | None = None) -> str:
    """Return the unified diff text for a run."""
    return (_patches_dir(state_dir) / f"{run_id}.diff").read_text()


def discard_patch(run_id: str, state_dir: Path | None = None) -> None:
    """Delete all patch files for a run."""
    patches_dir = _patches_dir(state_dir)
    if patches_dir.exists():
        for f in patches_dir.glob(f"{run_id}*"):
            f.unlink()


def apply_patch(run_id: str, file_path: Path, state_dir: Path | None = None) -> None:
    """Write the stored patched content to file_path (explicit user action)."""
    suffix = file_path.suffix or ""
    patched_path = _patches_dir(state_dir) / f"{run_id}_patched{suffix}"
    file_path.write_text(patched_path.read_text())
