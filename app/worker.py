"""Durable SQLite lease queue and one-job worker entry point.

The queue only leases persisted production jobs. Stage execution is deliberately
kept behind an adapter boundary until each production engine is implemented.
"""
from __future__ import annotations

import os
import socket
import sqlite3
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class JobLease:
    job_id: str
    owner: str
    expires_at: int
    attempts: int


class SQLiteJobQueue:
    """Atomic SQLite lease queue; safe across multiple worker processes."""

    def __init__(self, database_path: str | Path, lease_seconds: int = 120):
        if lease_seconds < 10:
            raise ValueError("lease_seconds kam se kam 10 hone chahiye.")
        self.database_path = str(database_path)
        self.lease_seconds = lease_seconds
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 30000")
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS worker_leases (
                    job_id TEXT PRIMARY KEY REFERENCES production_jobs(id) ON DELETE CASCADE,
                    owner TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    heartbeat_at INTEGER NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 1
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_worker_leases_expiry ON worker_leases(expires_at)"
            )

    def claim(self, owner: str | None = None, now: int | None = None) -> JobLease | None:
        worker_id = owner or f"{socket.gethostname()}-{uuid.uuid4().hex[:12]}"
        timestamp = int(time.time()) if now is None else int(now)
        expiry = timestamp + self.lease_seconds
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT jobs.id
                FROM production_jobs AS jobs
                LEFT JOIN worker_leases AS leases ON leases.job_id = jobs.id
                WHERE jobs.status IN ('queued', 'running')
                  AND (leases.job_id IS NULL OR leases.expires_at <= ?)
                ORDER BY jobs.created_at, jobs.id
                LIMIT 1
                """,
                (timestamp,),
            ).fetchone()
            if row is None:
                connection.commit()
                return None
            job_id = row["id"]
            connection.execute(
                """
                INSERT INTO worker_leases (job_id, owner, expires_at, heartbeat_at, attempts)
                VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(job_id) DO UPDATE SET
                    owner = excluded.owner,
                    expires_at = excluded.expires_at,
                    heartbeat_at = excluded.heartbeat_at,
                    attempts = worker_leases.attempts + 1
                """,
                (job_id, worker_id, expiry, timestamp),
            )
            connection.commit()
            lease = connection.execute(
                "SELECT attempts FROM worker_leases WHERE job_id = ?", (job_id,)
            ).fetchone()
            return JobLease(job_id, worker_id, expiry, int(lease["attempts"]))
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def heartbeat(self, lease: JobLease, now: int | None = None) -> JobLease:
        timestamp = int(time.time()) if now is None else int(now)
        expiry = timestamp + self.lease_seconds
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE worker_leases
                SET heartbeat_at = ?, expires_at = ?
                WHERE job_id = ? AND owner = ? AND expires_at > ?
                """,
                (timestamp, expiry, lease.job_id, lease.owner, timestamp),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("Worker lease expire ya kisi aur worker ko transfer ho chuki hai.")
            row = connection.execute(
                "SELECT attempts FROM worker_leases WHERE job_id = ?", (lease.job_id,)
            ).fetchone()
        return JobLease(lease.job_id, lease.owner, expiry, int(row["attempts"]))

    def release(self, lease: JobLease) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM worker_leases WHERE job_id = ? AND owner = ?",
                (lease.job_id, lease.owner),
            )
            return cursor.rowcount == 1


def run_once(
    queue: SQLiteJobQueue,
    handler: Callable[[JobLease], None],
    owner: str | None = None,
) -> bool:
    """Run one claimed job; always release only the lease owned by this worker."""
    lease = queue.claim(owner=owner)
    if lease is None:
        return False
    try:
        handler(lease)
    finally:
        queue.release(lease)
    return True


def main() -> int:
    """Fail closed until real stage adapters are registered."""
    from app import main as application

    application.init_db()
    SQLiteJobQueue(application.DB_PATH)
    print(
        "SQLite lease queue initialize ho gayi hai, lekin scene/research/asset "
        "execution adapters abhi connect nahi hain. Jobs ko complete mark nahi kiya gaya."
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
