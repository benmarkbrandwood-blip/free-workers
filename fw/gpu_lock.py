"""
GPU lock for local_ollama calls.

Prevents free-workers and Librarian from driving the GPU concurrently.
Both projects use ~/.cache/llm-gpu.lock as the shared lock file.

Usage:
    with gpu_lock(timeout=30):
        client.chat(...)
"""

from __future__ import annotations

import contextlib
import os
import time
from pathlib import Path

_LOCK_PATH = Path.home() / ".cache" / "llm-gpu.lock"
_DEFAULT_TIMEOUT = 30  # seconds


class GpuLockTimeout(Exception):
    """Raised when the GPU lock cannot be acquired within the timeout."""


@contextlib.contextmanager
def gpu_lock(path: Path = _LOCK_PATH, timeout: int = _DEFAULT_TIMEOUT):
    """
    Context manager that holds ~/.cache/llm-gpu.lock for the duration of the
    local GPU call. Raises GpuLockTimeout if another process holds the lock
    for longer than `timeout` seconds.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout

    if os.name == "nt":
        _lock_windows(path, deadline)
        try:
            yield
        finally:
            path.unlink(missing_ok=True)
    else:
        _lock_posix(path, deadline)
        try:
            yield
        finally:
            _unlock_posix(path)


# ---------------------------------------------------------------------------
# POSIX (Linux / macOS)
# ---------------------------------------------------------------------------

def _lock_posix(path: Path, deadline: float) -> None:
    import fcntl

    fh = open(path, "w")  # noqa: WPS515 — intentionally not closed until unlock
    _POSIX_FH[path] = fh
    while True:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                fh.close()
                del _POSIX_FH[path]
                raise GpuLockTimeout(
                    f"fw: could not acquire GPU lock at {path} within "
                    f"{int(deadline - time.monotonic() + 30)}s — "
                    f"another process (Librarian?) is using the GPU. "
                    f"Wait for it to finish or increase the timeout."
                )
            time.sleep(0.5)


def _unlock_posix(path: Path) -> None:
    import fcntl

    fh = _POSIX_FH.pop(path, None)
    if fh:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        finally:
            fh.close()


_POSIX_FH: dict[Path, object] = {}  # keeps file handles alive while locked


# ---------------------------------------------------------------------------
# Windows
# ---------------------------------------------------------------------------

def _lock_windows(path: Path, deadline: float) -> None:
    while True:
        try:
            # Exclusive create — fails if another process holds the file.
            fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            return
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise GpuLockTimeout(
                    f"fw: could not acquire GPU lock at {path} — "
                    f"another process is using the GPU."
                )
            time.sleep(0.5)
