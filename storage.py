"""SQLite persistence for guild schedules, settings, and RTX 5070 price history."""

from __future__ import annotations

import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def validate_time_str(value: str) -> str:
    """Validate and normalize HH:MM (24-hour) time string."""
    cleaned = value.strip()
    if not TIME_PATTERN.match(cleaned):
        raise ValueError(
            f"Invalid time '{value}'. Use 24-hour HH:MM format (e.g. 09:00 or 21:30)."
        )
    return cleaned


@dataclass
class GuildConfig:
    guild_id: int
    channel_id: Optional[int]
    time_1: str = "09:00"
    time_2: str = "21:00"
    enabled: bool = True
    alert_price: Optional[int] = None
    alert_role_id: Optional[int] = None
    last_posted_slot_1: Optional[str] = None
    last_posted_slot_2: Optional[str] = None


@dataclass
class PriceRecord:
    store: str
    title: str
    price_inr: int
    url: str
    recorded_at: str


@dataclass
class JobConfig:
    guild_id: int
    channel_id: Optional[int]
    enabled: bool = True
    interval_hours: int = 6
    ping_role_id: Optional[int] = None
    last_checked_at: Optional[str] = None


class Storage:
    """Lightweight SQLite storage suitable for 512 MB RAM containers."""

    def __init__(self, db_path: str | Path = "data/bot.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS guild_configs (
                    guild_id INTEGER PRIMARY KEY,
                    channel_id INTEGER,
                    time_1 TEXT NOT NULL DEFAULT '09:00',
                    time_2 TEXT NOT NULL DEFAULT '21:00',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    alert_price INTEGER,
                    alert_role_id INTEGER,
                    last_posted_slot_1 TEXT,
                    last_posted_slot_2 TEXT
                );

                CREATE TABLE IF NOT EXISTS price_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    store TEXT NOT NULL,
                    title TEXT NOT NULL,
                    price_inr INTEGER NOT NULL,
                    url TEXT NOT NULL,
                    recorded_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_price_history_recorded_at
                    ON price_history (recorded_at DESC);
                CREATE INDEX IF NOT EXISTS idx_price_history_price
                    ON price_history (price_inr ASC);

                CREATE TABLE IF NOT EXISTS job_configs (
                    guild_id INTEGER PRIMARY KEY,
                    channel_id INTEGER,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    interval_hours INTEGER NOT NULL DEFAULT 6,
                    ping_role_id INTEGER,
                    last_checked_at TEXT
                );

                CREATE TABLE IF NOT EXISTS seen_jobs (
                    job_key TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    company TEXT NOT NULL,
                    source TEXT NOT NULL,
                    url TEXT NOT NULL,
                    seen_at TEXT NOT NULL
                );
                """
            )

    def get_guild_config(self, guild_id: int) -> GuildConfig:
        default_t1 = os.getenv("DEFAULT_TIME_1", "09:00")
        default_t2 = os.getenv("DEFAULT_TIME_2", "21:00")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM guild_configs WHERE guild_id = ?", (guild_id,)
            ).fetchone()
            if row is None:
                return GuildConfig(
                    guild_id=guild_id,
                    channel_id=None,
                    time_1=default_t1,
                    time_2=default_t2,
                )
            return GuildConfig(
                guild_id=row["guild_id"],
                channel_id=row["channel_id"],
                time_1=row["time_1"],
                time_2=row["time_2"],
                enabled=bool(row["enabled"]),
                alert_price=row["alert_price"],
                alert_role_id=row["alert_role_id"],
                last_posted_slot_1=row["last_posted_slot_1"],
                last_posted_slot_2=row["last_posted_slot_2"],
            )

    def upsert_guild_config(self, cfg: GuildConfig) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO guild_configs (
                    guild_id, channel_id, time_1, time_2, enabled,
                    alert_price, alert_role_id, last_posted_slot_1, last_posted_slot_2
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET
                    channel_id = excluded.channel_id,
                    time_1 = excluded.time_1,
                    time_2 = excluded.time_2,
                    enabled = excluded.enabled,
                    alert_price = excluded.alert_price,
                    alert_role_id = excluded.alert_role_id,
                    last_posted_slot_1 = excluded.last_posted_slot_1,
                    last_posted_slot_2 = excluded.last_posted_slot_2
                """,
                (
                    cfg.guild_id,
                    cfg.channel_id,
                    cfg.time_1,
                    cfg.time_2,
                    int(cfg.enabled),
                    cfg.alert_price,
                    cfg.alert_role_id,
                    cfg.last_posted_slot_1,
                    cfg.last_posted_slot_2,
                ),
            )

    def list_active_configs(self) -> list[GuildConfig]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM guild_configs WHERE enabled = 1 AND channel_id IS NOT NULL"
            ).fetchall()
            return [
                GuildConfig(
                    guild_id=row["guild_id"],
                    channel_id=row["channel_id"],
                    time_1=row["time_1"],
                    time_2=row["time_2"],
                    enabled=bool(row["enabled"]),
                    alert_price=row["alert_price"],
                    alert_role_id=row["alert_role_id"],
                    last_posted_slot_1=row["last_posted_slot_1"],
                    last_posted_slot_2=row["last_posted_slot_2"],
                )
                for row in rows
            ]

    def mark_slot_posted(self, guild_id: int, slot: int, date_key: str) -> None:
        col = "last_posted_slot_1" if slot == 1 else "last_posted_slot_2"
        with self._connect() as conn:
            conn.execute(
                f"UPDATE guild_configs SET {col} = ? WHERE guild_id = ?",
                (date_key, guild_id),
            )

    def record_prices(self, records: list[tuple[str, str, int, str]]) -> None:
        """Save (store, title, price_inr, url) rows with UTC ISO timestamp."""
        if not records:
            return
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO price_history (store, title, price_inr, url, recorded_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                [(store, title, price, url, now) for store, title, price, url in records],
            )

    def get_lowest_ever(self) -> Optional[PriceRecord]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT store, title, price_inr, url, recorded_at
                FROM price_history
                ORDER BY price_inr ASC, recorded_at DESC
                LIMIT 1
                """
            ).fetchone()
            if row is None:
                return None
            return PriceRecord(
                store=row["store"],
                title=row["title"],
                price_inr=row["price_inr"],
                url=row["url"],
                recorded_at=row["recorded_at"],
            )

    def get_recent_lowest(self, limit: int = 5) -> list[PriceRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT store, title, price_inr, url, recorded_at
                FROM price_history
                ORDER BY recorded_at DESC, price_inr ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [
                PriceRecord(
                    store=row["store"],
                    title=row["title"],
                    price_inr=row["price_inr"],
                    url=row["url"],
                    recorded_at=row["recorded_at"],
                )
                for row in rows
            ]

    def get_job_config(self, guild_id: int) -> JobConfig:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM job_configs WHERE guild_id = ?", (guild_id,)
            ).fetchone()
            if row is None:
                return JobConfig(guild_id=guild_id, channel_id=None)
            return JobConfig(
                guild_id=row["guild_id"],
                channel_id=row["channel_id"],
                enabled=bool(row["enabled"]),
                interval_hours=row["interval_hours"],
                ping_role_id=row["ping_role_id"],
                last_checked_at=row["last_checked_at"],
            )

    def upsert_job_config(self, cfg: JobConfig) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO job_configs (
                    guild_id, channel_id, enabled, interval_hours, ping_role_id, last_checked_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET
                    channel_id = excluded.channel_id,
                    enabled = excluded.enabled,
                    interval_hours = excluded.interval_hours,
                    ping_role_id = excluded.ping_role_id,
                    last_checked_at = excluded.last_checked_at
                """,
                (
                    cfg.guild_id,
                    cfg.channel_id,
                    int(cfg.enabled),
                    cfg.interval_hours,
                    cfg.ping_role_id,
                    cfg.last_checked_at,
                ),
            )

    def list_active_job_configs(self) -> list[JobConfig]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM job_configs WHERE enabled = 1 AND channel_id IS NOT NULL"
            ).fetchall()
            return [
                JobConfig(
                    guild_id=row["guild_id"],
                    channel_id=row["channel_id"],
                    enabled=bool(row["enabled"]),
                    interval_hours=row["interval_hours"],
                    ping_role_id=row["ping_role_id"],
                    last_checked_at=row["last_checked_at"],
                )
                for row in rows
            ]

    def update_job_last_checked(self, guild_id: int, iso_time: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE job_configs SET last_checked_at = ? WHERE guild_id = ?",
                (iso_time, guild_id),
            )

    def filter_unseen_job_keys(self, keys: list[str]) -> set[str]:
        if not keys:
            return set()
        with self._connect() as conn:
            placeholders = ",".join("?" for _ in keys)
            rows = conn.execute(
                f"SELECT job_key FROM seen_jobs WHERE job_key IN ({placeholders})",
                keys,
            ).fetchall()
            seen = {row["job_key"] for row in rows}
            return set(keys) - seen

    def mark_jobs_seen(self, rows: list[tuple[str, str, str, str, str]]) -> None:
        """Save (job_key, title, company, source, url) rows."""
        if not rows:
            return
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT OR IGNORE INTO seen_jobs (job_key, title, company, source, url, seen_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [(k, t, c, s, u, now) for k, t, c, s, u in rows],
            )

    def count_seen_jobs(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM seen_jobs").fetchone()
            return int(row["cnt"]) if row else 0
