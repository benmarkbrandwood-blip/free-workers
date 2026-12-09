"""
Router — picks an ordered list of providers for a task.

Input:  task request dict
Output: list of provider names to try, in preference order

Rules applied in order:
  1. Secret scan on the prompt — refuse immediately if anything matches.
  2. Disabled providers are skipped.
  3. Privacy gate: provider max_privacy must be >= task sensitivity level
     (P0=local only, P1=no-training providers, P2=any public provider).
  4. Providers over quota → skipped.
  5. Order: only > task.prefer > task_routes (config default) > _score_provider.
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
    latency_cache: dict | None = None,
    task_routes: dict | None = None,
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
    if not prefer and task_routes:
        prefer = task_routes.get(task.get("task", ""), [])
    only: str = task.get("only", "")

    candidates: list[str] = []

    for name, cfg in providers.items():
        # Skip disabled.
        if not cfg.get("enabled", False):
            log.debug("%s: skipped (disabled)", name)
            continue

        # Privacy / sensitivity gate.
        # Levels: P0=0 (local/most-private), P1=1 (no-training), P2=2 (public ok).
        # A provider's max_privacy is the LEAST sensitive task it may receive.
        # A task's sensitivity is the MINIMUM privacy tier it requires.
        # Rule: provider is eligible only if provider_level <= task_level
        # (a stricter/more-private provider is always safe for a task).
        # Examples: P0 task → only P0 providers; P1 task → P0 or P1 providers.
        provider_level = _PRIVACY_LEVEL.get(cfg.get("max_privacy", "P0"), 0)
        if provider_level > task_level:
            log.info(
                "%s: skipped (max_privacy=%s, task requires sensitivity=%s)",
                name, cfg.get("max_privacy", "P0"), sensitivity,
            )
            continue

        # Quota gate.
        ok, reason = tracker.can_proceed(name, cfg)
        if not ok:
            log.info(reason)
            continue

        log.info("%s: candidate", name)
        candidates.append(name)

    # ------------------------------------------------------------------
    # 6. Apply "only" pin — if set, return exactly that provider or nothing.
    # ------------------------------------------------------------------
    if only:
        return [only] if only in candidates else []

    # ------------------------------------------------------------------
    # 7. Order: prefer list first, then score descending
    # ------------------------------------------------------------------
    preferred = [n for n in candidates if n in prefer]
    preferred.sort(key=lambda n: prefer.index(n))

    non_preferred = [n for n in candidates if n not in prefer]
    non_preferred.sort(
        key=lambda n: _score_provider(n, providers[n], tracker, latency_cache),
        reverse=True,
    )

    return preferred + non_preferred


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _score_provider(
    name: str,
    cfg: dict,
    tracker: QuotaTracker,
    latency_cache: dict | None,
) -> float:
    """
    Composite score in [0, 1]. Higher = more preferred.

    quota_score  = remaining / effective  (1.0 if unlimited)
    latency_score = max(0, 1 - ms/5000)  for API providers with cache data
                  = 0.5                   otherwise (CLI or unknown latency)
    score = 0.7 * quota_score + 0.3 * latency_score
    """
    remaining, effective = tracker.remaining(name, cfg)
    quota_score = 1.0 if effective == 0 else (remaining / effective)

    if cfg.get("kind") == "cli":
        latency_score = 0.5
    elif latency_cache and name in latency_cache:
        ms = latency_cache[name]
        latency_score = max(0.0, 1.0 - ms / 5000)
    else:
        latency_score = 0.5

    return 0.7 * quota_score + 0.3 * latency_score


def _task_prompt(task: dict) -> str:
    """Flatten task fields that could contain accidentally pasted secrets."""
    parts = [
        task.get("instructions", ""),
        " ".join(task.get("files", [])),
        task.get("notes", ""),
    ]
    return " ".join(p for p in parts if p)
