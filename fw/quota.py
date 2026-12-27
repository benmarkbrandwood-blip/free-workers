"""
Quota tracking for Free Workers.

Records every request to state/usage.db (SQLite) and enforces
per-day and per-minute limits at a 90% safety margin so we stop
before hitting provider limits rather than waiting for a 429.
"""

from __future__ import annotations

import math
import sqlite3
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from fw.config import PROJECT_ROOT

SAFETY = 0.90  # stop at this fraction of the configured limit


@dataclass
class QuotaStatus:
    provider: str
    used_today: int
    limit_day: int       # 0 = unlimited
    effective_day: int   # floor(limit_day * SAFETY), 0 = unlimited
    used_minute: int
    limit_minute: int    # 0 = unlimited
    effective_minute: int


class QuotaTracker:
    def __init__(self, db_path: Path | None = None) -> None:
        self._db = db_path or (PROJECT_ROOT / "state" / "usage.db")
        self._db.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    # ------------------------------------------------------------------
    # Schema
    # ------------------------------------------------------------------

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS requests (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    provider    TEXT    NOT NULL,
                    ts          REAL    NOT NULL,
                    tokens_in   INTEGER NOT NULL DEFAULT 0,
                    tokens_out  INTEGER NOT NULL DEFAULT 0
                )
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_provider_ts "
                "ON requests(provider, ts)"
            )

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    def record(
        self,
        provider: str,
        tokens_in: int = 0,
        tokens_out: int = 0,
    ) -> None:
        """Record one completed request."""
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO requests (provider, ts, tokens_in, tokens_out) "
                "VALUES (?, ?, ?, ?)",
                (provider, time.time(), tokens_in, tokens_out),
            )

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    @staticmethod
    def _midnight() -> float:
        """Unix timestamp of midnight (local time) at the start of today."""
        today = date.today()
        return datetime(today.year, today.month, today.day).timestamp()

    def used_today(self, provider: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM requests WHERE provider=? AND ts>=?",
                (provider, self._midnight()),
            ).fetchone()
        return row[0] if row else 0

    def used_last_minute(self, provider: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM requests WHERE provider=? AND ts>=?",
                (provider, time.time() - 60),
            ).fetchone()
        return row[0] if row else 0

    # ------------------------------------------------------------------
    # Decisions
    # ------------------------------------------------------------------

    def remaining(self, provider: str, cfg: dict) -> tuple[int, int]:
        """
        Return (remaining, effective_limit) for today's request budget.
        Both are 0 when the provider has no daily limit (unlimited).
        """
        rpd = cfg.get("rpd", 0)
        if not rpd:
            return 0, 0
        effective = math.floor(rpd * SAFETY)
        used = self.used_today(provider)
        return max(0, effective - used), effective

    def can_proceed(self, provider: str, cfg: dict) -> tuple[bool, str]:
        """
        Return (ok, reason). reason is an empty string when ok is True.
        Checks daily limit then per-minute limit, both at SAFETY margin.
        """
        rpd = cfg.get("rpd", 0)
        if rpd:
            effective = math.floor(rpd * SAFETY)
            used = self.used_today(provider)
            if used >= effective:
                return False, (
                    f"{provider}: quota exhausted, skipping "
                    f"({used}/{effective} daily requests used)"
                )

        rpm = cfg.get("rpm", 0)
        if rpm:
            effective_rpm = math.floor(rpm * SAFETY)
            used_min = self.used_last_minute(provider)
            if used_min >= effective_rpm:
                return False, (
                    f"{provider}: rate limit reached, skipping "
                    f"({used_min}/{effective_rpm} requests this minute)"
                )

        return True, ""

    # ------------------------------------------------------------------
    # Status summary
    # ------------------------------------------------------------------

    def status(self, providers: dict) -> list[QuotaStatus]:
        """Return a QuotaStatus for every enabled provider."""
        result = []
        for name, cfg in providers.items():
            if not cfg.get("enabled", False):
                continue
            rpd = cfg.get("rpd", 0)
            rpm = cfg.get("rpm", 0)
            result.append(QuotaStatus(
                provider=name,
                used_today=self.used_today(name),
                limit_day=rpd,
                effective_day=math.floor(rpd * SAFETY) if rpd else 0,
                used_minute=self.used_last_minute(name),
                limit_minute=rpm,
                effective_minute=math.floor(rpm * SAFETY) if rpm else 0,
            ))
        return result
