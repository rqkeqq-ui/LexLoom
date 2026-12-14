"""Shared wait deadlines for free web endpoints. No text or credentials on disk."""
from __future__ import annotations

from contextlib import closing
from email.utils import parsedate_to_datetime
import math
from pathlib import Path
import random
import sqlite3
import time

from .base import ProviderPaused


class Cooldown:
    def __init__(self, cache: Path, service: str, cancellation, *, clock=time.time,
                 sleep=time.sleep, notify=None):
        cache.mkdir(parents=True, exist_ok=True)
        self.path = cache / 'web-limits.sqlite3'
        self.service = service
        self.clock, self.sleep = clock, sleep
        self.token, self.notify = cancellation, notify
        self.deadline = 0.0
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS limits(service TEXT PRIMARY KEY, until REAL NOT NULL)')

    def remaining(self) -> float:
        with closing(sqlite3.connect(self.path)) as conn:
            row = conn.execute('SELECT until FROM limits WHERE service=?',(self.service,)).fetchone()
        return max(0, (row[0] if row else 0) - self.clock())

    def defer(self, value, attempt: int) -> None:
        now = self.clock()
        try:
            delay = int(value) if str(value).strip().isdigit() else parsedate_to_datetime(str(value)).timestamp()-now
            if not math.isfinite(delay) or delay <= 0:
                raise ValueError()
        except (ValueError,TypeError,OverflowError,OSError):
            delay = min(300, 10 * 2**min(attempt,5)) + random.uniform(0,2)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute('INSERT INTO limits VALUES(?,?) ON CONFLICT(service) DO UPDATE '
                         'SET until=MAX(until,excluded.until)',(self.service,now+delay))

    def wait(self, attempt: int = 0) -> None:
        while True:
            if self.token.cancelled:
                raise ProviderPaused('Остановлено пользователем')
            remaining = self.remaining()
            if remaining <= 0:
                if self.notify and self.deadline:
                    self.notify(0, attempt)
                self.deadline = 0
                return
            self.deadline = self.clock()+remaining
            if self.notify:
                self.notify(self.deadline, attempt)
            while self.clock() < self.deadline:
                if self.token.cancelled:
                    raise ProviderPaused('Остановлено пользователем')
                self.sleep(max(0,min(0.25, self.deadline-self.clock())))
