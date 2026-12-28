import sqlite3

import pytest

from app.worker import SQLiteJobQueue, run_once


def make_database(path):
    with sqlite3.connect(path) as connection:
        connection.execute(
            """
            CREATE TABLE production_jobs (
                id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            "INSERT INTO production_jobs (id, status, created_at) VALUES ('job-1', 'queued', '2026-01-01')"
        )


def test_claim_is_exclusive_until_lease_expires(tmp_path):
    database = tmp_path / "queue.sqlite3"
    make_database(database)
    first = SQLiteJobQueue(database, lease_seconds=30)
    second = SQLiteJobQueue(database, lease_seconds=30)

    lease = first.claim(owner="worker-a", now=100)
    assert lease is not None
    assert lease.job_id == "job-1"
    assert lease.attempts == 1
    assert second.claim(owner="worker-b", now=101) is None


def test_expired_lease_can_be_reclaimed_by_another_worker(tmp_path):
    database = tmp_path / "queue.sqlite3"
    make_database(database)
    queue = SQLiteJobQueue(database, lease_seconds=30)

    first = queue.claim(owner="worker-a", now=100)
    second = queue.claim(owner="worker-b", now=130)

    assert first is not None and second is not None
    assert second.owner == "worker-b"
    assert second.attempts == 2
    assert not queue.release(first)
    assert queue.release(second)


def test_heartbeat_extends_only_the_current_unexpired_lease(tmp_path):
    database = tmp_path / "queue.sqlite3"
    make_database(database)
    queue = SQLiteJobQueue(database, lease_seconds=30)
    lease = queue.claim(owner="worker-a", now=100)

    extended = queue.heartbeat(lease, now=120)
    assert extended.expires_at == 150
    assert queue.claim(owner="worker-b", now=149) is None
    assert queue.claim(owner="worker-b", now=150) is not None


def test_expired_lease_cannot_be_renewed(tmp_path):
    database = tmp_path / "queue.sqlite3"
    make_database(database)
    queue = SQLiteJobQueue(database, lease_seconds=30)
    lease = queue.claim(owner="worker-a", now=100)

    with pytest.raises(RuntimeError, match="lease expire"):
        queue.heartbeat(lease, now=130)


def test_run_once_releases_lease_even_if_handler_fails(tmp_path):
    database = tmp_path / "queue.sqlite3"
    make_database(database)
    queue = SQLiteJobQueue(database, lease_seconds=30)

    def broken_handler(_lease):
        raise ValueError("stage adapter failed")

    with pytest.raises(ValueError, match="stage adapter failed"):
        run_once(queue, broken_handler, owner="worker-a")

    next_lease = queue.claim(owner="worker-b", now=101)
    assert next_lease is not None
    assert next_lease.job_id == "job-1"


def test_run_once_returns_false_when_queue_is_empty(tmp_path):
    database = tmp_path / "queue.sqlite3"
    make_database(database)
    with sqlite3.connect(database) as connection:
        connection.execute("DELETE FROM production_jobs")
    queue = SQLiteJobQueue(database)

    assert run_once(queue, lambda _lease: None) is False


def test_invalid_lease_duration_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="kam se kam 10"):
        SQLiteJobQueue(tmp_path / "queue.sqlite3", lease_seconds=1)
