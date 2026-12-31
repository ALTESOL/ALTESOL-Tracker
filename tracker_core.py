"""Local active-window time accounting; free of GUI and Windows dependencies."""
from __future__ import annotations

import math
import sqlite3
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, Tuple

Bucket = Tuple[str, int]


@dataclass(frozen=True)
class Probe:
    vscode: bool
    idle_seconds: float
    available: bool = True


@dataclass(frozen=True)
class Snapshot:
    today: float
    week: float
    month: float
    total: float
    streak: int
    daily: tuple[tuple[str, float], ...]
    hourly: tuple[float, ...]


DEFAULTS = {
    "idle_minutes": "3",
    "weekly_goal": "20",
    "always_on_top": "0",
}


def format_time(seconds: float, precise: bool = False) -> str:
    n = max(0, int(seconds))
    h, rem = divmod(n, 3600)
    m, s = divmod(rem, 60)
    if precise:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{h} ч {m:02d} мин"


def key_at(timestamp: float) -> Bucket:
    dt = datetime.fromtimestamp(timestamp)
    return dt.date().isoformat(), dt.hour


class Store:
    def __init__(self, path: Path | str):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=5000")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS activity(
            day TEXT NOT NULL, hour INTEGER NOT NULL CHECK(hour BETWEEN 0 AND 23),
            seconds REAL NOT NULL CHECK(seconds >= 0),
            PRIMARY KEY(day,hour)
        );
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        """)
        self.db.commit()

    def get(self, key: str) -> str:
        row = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else DEFAULTS.get(key, "")

    def set(self, key: str, value: str) -> None:
        with self.db:
            self.db.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                            (key, str(value)))

    def record(self, buckets: dict[Bucket, float]) -> None:
        if not buckets:
            return
        with self.db:
            self.db.executemany(
                "INSERT INTO activity VALUES(?,?,?) ON CONFLICT(day,hour) "
                "DO UPDATE SET seconds=seconds+excluded.seconds",
                [(day, hour, seconds) for (day, hour), seconds in buckets.items() if seconds > 0],
            )

    def snapshot(self, day: date | None = None, pending: dict[Bucket, float] | None = None) -> Snapshot:
        day = day or date.today()
        today_key = day.isoformat()
        week_start = day - timedelta(days=day.weekday())
        month_start = day.replace(day=1)
        raw = dict(self.db.execute("SELECT day,SUM(seconds) FROM activity GROUP BY day"))
        hourly = [0.0] * 24
        for h, n in self.db.execute("SELECT hour,seconds FROM activity WHERE day=?", (today_key,)):
            hourly[h] = n
        for (d, h), n in (pending or {}).items():
            raw[d] = raw.get(d, 0.0) + n
            if d == today_key:
                hourly[h] += n
        today = raw.get(today_key, 0.0)
        week = sum(v for d, v in raw.items() if week_start.isoformat() <= d <= today_key)
        month = sum(v for d, v in raw.items() if month_start.isoformat() <= d <= today_key)
        recent = tuple(((day - timedelta(days=i)).isoformat(),
                        raw.get((day - timedelta(days=i)).isoformat(), 0.0))
                       for i in reversed(range(7)))
        # A streak day means at least one hour. Today may still be in progress.
        streak = 0
        cursor = day if today >= 3600 else day - timedelta(days=1)
        while raw.get(cursor.isoformat(), 0) >= 3600:
            streak += 1
            cursor -= timedelta(days=1)
        return Snapshot(today, week, month, sum(raw.values()), streak, recent, tuple(hourly))

    def close(self) -> None:
        self.db.close()


class Tracker:
    """Poll every second. Only credit intervals bounded by two active samples."""
    def __init__(self, store: Store, idle_minutes: int = 3):
        self.store = store
        self.idle_minutes = idle_minutes
        self.paused = False
        self.status = "waiting"
        self.last = None
        self.pending: Dict[Bucket, float] = defaultdict(float)
        self.last_flush = time.monotonic()

    def tick(self, probe: Probe, now: float | None = None, mono: float | None = None) -> str:
        now = time.time() if now is None else now
        mono = time.monotonic() if mono is None else mono
        old_status = self.status
        if self.paused:
            self.status = "paused"
        elif not probe.available:
            self.status = "unavailable"
        elif not probe.vscode:
            self.status = "waiting"
        elif probe.idle_seconds >= self.idle_minutes * 60:
            self.status = "idle"
        else:
            self.status = "active"
        eligible = self.status == "active"

        if self.last is not None:
            wall0, mono0, was_active = self.last
            dt = mono - mono0
            elapsed = now - wall0
            # A large scheduler gap, sleep, or wall-clock correction must not be billed.
            if was_active and eligible and 0 < dt <= 3.5 and 0 < elapsed <= 3.5 and abs(elapsed - dt) < 1:
                a, b = key_at(wall0), key_at(now)
                if a == b:
                    self.pending[b] += dt
                else:
                    # Interval is <4s, so at most one minute/hour boundary was crossed.
                    boundary = math.floor(now / 60) * 60
                    ratio = min(1., max(0., (boundary - wall0) / elapsed))
                    self.pending[a] += dt * ratio
                    self.pending[b] += dt * (1 - ratio)
        self.last = now, mono, eligible
        if (mono - self.last_flush >= 5 or old_status != self.status) and self.pending:
            self.flush(mono)
        return self.status

    def flush(self, mono: float | None = None) -> None:
        self.store.record(self.pending)
        self.pending.clear()
        self.last_flush = time.monotonic() if mono is None else mono

    def set_paused(self, paused: bool) -> None:
        self.flush()
        self.paused = paused
        self.last = None
        self.status = "paused" if paused else "waiting"

    def snapshot(self, day: date | None = None) -> Snapshot:
        return self.store.snapshot(day, self.pending)

    def close(self) -> None:
        self.flush()
        self.store.close()
