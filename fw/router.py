"""
Router — picks an ordered list of providers for a task.

Input:  task request dict
Output: list of provider names to try, in preference order

Rules applied in order:
  1. Secret scan on the prompt — refuse immediately if anything matches.
  2. Disabled providers are skipped.
  3. CLI providers require allow_scarce: true in the task (scarce quota).
  4. Sensitive tasks (sensitivity != "normal") → local_ollama only.
  5. Providers over quota → skipped.
  6. Apply prefer list from task request.
"""

from __future__ import annotations

import logging
from pathlib import Path

from fw.quota import QuotaTracker
from fw.secrets_scan import find_secrets

log = logging.getLogger("fw.router")

# Map task sensitivity strings to a numeric level (higher = less restrictive).
_SENSITIVITY_LEVEL: dict[str, int] = {
    "normal": 2,
    "P2": 2,
    "P1": 1,
    "private": 0,
    "sensitive": 0,
    "P0": 0,
}

# Map provider max_privacy strings to a numeric level.
_PRIVACY_LEVEL: dict[str, int] = {
    "P0": 0,
    "P1": 1,
    "P2": 2,
}


class SecretDetectedError(Exception):
    """Raised when the secret scanner fires. Contains only rule names, not values."""


def pick_providers(
    task: dict,
    providers: dict,
    tracker: QuotaTracker,
) -> list[str]:
    """
    Return an ordered list of provider names suitable for this task.
    Raises SecretDetectedError if the task prompt contains a secret pattern.
    Returns an empty list if no providers are eligible (caller should do the
    task directly in that case).
    """
    # ------------------------------------------------------------------
    # 1. Secret scan — happens before we touch any provider
    # ------------------------------------------------------------------
    prompt = _task_prompt(task)
    matched = find_secrets(prompt)
    if matched:
        raise SecretDetectedError(
            f"fw: secret pattern detected in task ({', '.join(matched)}) — "
            f"task refused. Remove secrets before delegating."
        )

    # ------------------------------------------------------------------
    # 2–5. Filter providers
    # ------------------------------------------------------------------
    sensitivity = task.get("sensitivity", "normal")
    task_level = _SENSITIVITY_LEVEL.get(sensitivity, 0)  # unknown → strictest
    prefer: list[str] = task.get("prefer", [])

    candidates: list[str] = []

    for name, cfg in providers.items():
        # Skip disabled.
        if not cfg.get("enabled", False):
            log.debug("%s: skipped (disabled)", name)
            continue

        # CLI providers require explicit opt-in (scarce quota).
        if cfg.get("kind") == "cli":
            if not task.get("allow_scarce", False):
                log.info("%s: skipped (CLI — requires allow_scarce: true in task)", name)
                continue

        # Privacy / sensitivity gate.
        if task_level < 2:
            # Strict task: only local (P0) providers allowed.
            if name != "local_ollama":
                log.info("%s: skipped (task sensitivity=%s, local only)", name, sensitivity)
                continue

        # Quota gate.
        ok, reason = tracker.can_proceed(name, cfg)
        if not ok:
            log.info(reason)
            continue

        log.info("%s: candidate", name)
        candidates.append(name)

    # ------------------------------------------------------------------
    # 6. Order: prefer list first, then config order
    # ------------------------------------------------------------------
    config_order = list(providers.keys())

    def _sort_key(name: str) -> tuple[int, int]:
        try:
            return (0, prefer.index(name))
        except ValueError:
            return (1, config_order.index(name) if name in config_order else 999)

    return sorted(candidates, key=_sort_key)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _task_prompt(task: dict) -> str:
    """Flatten task fields that could contain accidentally pasted secrets."""
    parts = [
        task.get("instructions", ""),
        " ".join(task.get("files", [])),
        task.get("notes", ""),
    ]
    return " ".join(p for p in parts if p)
