"""
Circuit breaker for API providers.

AuthError / ModelError → ban (config problem, won't self-heal this session).
QuotaError / ConnectionError / ProviderError → cooldown (transient, retry later).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable


@dataclass
class _State:
    banned: bool = False
    ban_reason: str = ""
    cooldown_until: float = 0.0  # monotonic deadline


class HealthTracker:
    DEFAULT_COOLDOWN = 60  # seconds

    def __init__(self, _now: Callable[[], float] = time.monotonic) -> None:
        self._states: dict[str, _State] = {}
        self._now = _now

    def _get(self, provider: str) -> _State:
        if provider not in self._states:
            self._states[provider] = _State()
        return self._states[provider]

    def mark_banned(self, provider: str, reason: str) -> None:
        s = self._get(provider)
        s.banned = True
        s.ban_reason = reason

    def mark_cooldown(self, provider: str, seconds: int | None = None) -> None:
        s = self._get(provider)
        wait = seconds if seconds is not None else self.DEFAULT_COOLDOWN
        s.cooldown_until = self._now() + wait

    def is_available(self, provider: str) -> tuple[bool, str]:
        """Return (True, "") if healthy, or (False, reason) if not."""
        if provider not in self._states:
            return True, ""
        s = self._states[provider]
        if s.banned:
            return False, f"banned: {s.ban_reason}"
        remaining = s.cooldown_until - self._now()
        if remaining > 0:
            return False, f"cooldown: {int(remaining) + 1}s remaining"
        return True, ""

    def reset(self, provider: str) -> None:
        self._states.pop(provider, None)
