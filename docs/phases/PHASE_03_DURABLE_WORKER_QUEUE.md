# Durable worker queue foundation

## What is implemented

- `app/worker.py` provides a SQLite-backed lease queue for persisted production jobs.
- Claiming uses `BEGIN IMMEDIATE`, so two worker processes cannot claim the same available job at the same time.
- A lease has an owner, expiry, heartbeat timestamp and attempt count.
- Expired leases can be reclaimed after a worker crash.
- Heartbeats extend only the current, unexpired lease owned by that worker.
- Release is owner-scoped, so an old worker cannot delete a lease that has already been transferred.
- `run_once` guarantees lease release even when a handler raises an exception.
- The queue is created in the same SQLite database used by the application.

## Important limitation

This is queue/lease infrastructure, **not yet an active production worker**. The scene-planning, research and NASA asset-discovery functions exist as separate application services, but their stage executor has not yet been connected to this queue. The command `python -m app.worker` initializes the queue and exits with a clear message instead of pretending to process jobs.

No job is marked complete by the queue itself. Rendering, narration audio, asset preparation, scene assembly and QC are still unimplemented. The next increment must connect real stage adapters, persist each stage transition, and safely recover an interrupted running stage before enabling continuous worker mode.

## Tests

`tests/test_worker.py` covers exclusive claims, lease expiry/reclaim, heartbeat ownership, expired heartbeat rejection, release after handler failure, empty queue behavior and lease-duration validation.
