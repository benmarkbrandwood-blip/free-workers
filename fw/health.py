"""
Circuit breaker for API providers.

AuthError / ModelError → ban (config problem, won't self-heal this session).
QuotaError / ConnectionError / ProviderError → cooldown (transient, retry later).

Health state is persisted to state/health.json so bans and cooldowns survive
across CLI invocations and MCP restarts.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable


@dataclass
class _State:
    banned: bool = False
    ban_reason: str = ""
    cooldown_until: float = 0.0  # wall-clock epoch seconds (time.time())


class HealthTracker:
    DEFAULT_COOLDOWN = 60  # seconds
    _PERSIST_FILE = "health.json"

    def __init__(
        self,
        state_dir: Path | None = None,
        _now: "Callable[[], float] | None" = None,
    ) -> None:
        self._states: dict[str, _State] = {}
        self._state_dir = state_dir
        self._now = _now or time.time  # injectable for tests
        if state_dir:
            self._load(state_dir)

    # ------------------------------------------------------------------
    # Mutation
    # ------------------------------------------------------------------

    def mark_banned(self, provider: str, reason: str) -> None:
        s = self._get(provider)
        s.banned = True
        s.ban_reason = reason
        self._save()

    def mark_cooldown(self, provider: str, seconds: int | None = None) -> None:
        s = self._get(provider)
        wait = seconds if seconds is not None else self.DEFAULT_COOLDOWN
        s.cooldown_until = self._now() + wait
        self._save()

    def reset(self, provider: str) -> None:
        self._states.pop(provider, None)
        self._save()

    # ------------------------------------------------------------------
    # Query
    # ------------------------------------------------------------------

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

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _get(self, provider: str) -> _State:
        if provider not in self._states:
            self._states[provider] = _State()
        return self._states[provider]

    def _load(self, state_dir: Path) -> None:
        path = state_dir / self._PERSIST_FILE
        if not path.exists():
            return
        try:
            raw = json.loads(path.read_text())
            for name, entry in raw.items():
                s = _State(
                    banned=entry.get("banned", False),
                    ban_reason=entry.get("ban_reason", ""),
                    cooldown_until=float(entry.get("cooldown_until", 0.0)),
                )
                # Drop expired cooldowns on load — no need to carry stale state.
                if not s.banned and s.cooldown_until < self._now():
                    continue
                self._states[name] = s
        except Exception:
            pass  # corrupt file — start fresh

    def _save(self) -> None:
        if not self._state_dir:
            return
        self._state_dir.mkdir(parents=True, exist_ok=True)
        path = self._state_dir / self._PERSIST_FILE
        data = {name: asdict(s) for name, s in self._states.items()}
        path.write_text(json.dumps(data, indent=2))
