"""The run queue: claiming, the per-key lock, heartbeats and the reaper (T-Q-1..3)."""
import threading

import psycopg

from app.runs import queue


def _project(url: str, slug: str = "p") -> int:
    with psycopg.connect(url, autocommit=True) as con:
        return con.execute("INSERT INTO projects (name, slug) VALUES (%s, %s) RETURNING id", (slug, slug)).fetchone()[0]


def _run(url: str, pid: int, lock: str = "env-1") -> int:
    with psycopg.connect(url, autocommit=True) as con:
        return con.execute("INSERT INTO runs (project_id, kind, lock_key) VALUES (%s, 'ping', %s) RETURNING id",
                           (pid, lock)).fetchone()[0]


def test_claim_returns_oldest_queued_and_marks_it_running(database):
    pid = _project(database)
    first, second = _run(database, pid, "a"), _run(database, pid, "b")
    got = queue.claim("w1")
    assert got["id"] == first and got["state"] == "running" and got["worker"] == "w1"
    assert queue.claim("w2")["id"] == second
    assert queue.claim("w3") is None


def test_two_workers_racing_never_claim_the_same_run(database):
    """T-Q-1: many workers at once, one queued run, exactly one winner."""
    pid = _project(database)
    _run(database, pid)
    wins: list[dict] = []
    barrier = threading.Barrier(8)

    def grab(n: int) -> None:
        barrier.wait()
        if r := queue.claim(f"w{n}"):
            wins.append(r)

    threads = [threading.Thread(target=grab, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(wins) == 1


def test_same_lock_key_waits_until_the_running_one_ends(database):
    """T-Q-2: two runs on one environment never run together; the second starts after the first ends."""
    pid = _project(database)
    a, b = _run(database, pid, "env-1"), _run(database, pid, "env-1")
    other = _run(database, pid, "env-2")
    assert queue.claim("w1")["id"] == a
    assert queue.claim("w2")["id"] == other  # a different environment is not held up
    assert queue.claim("w3") is None          # b waits for a
    queue.finish(a, "done")
    assert queue.claim("w3")["id"] == b


def test_racing_claims_on_one_lock_key_start_only_one(database):
    """Two queued runs on one key, claimed at the same instant: the unique index lets only one run."""
    pid = _project(database)
    _run(database, pid, "env-1")
    _run(database, pid, "env-1")
    wins: list[dict] = []
    barrier = threading.Barrier(6)

    def grab(n: int) -> None:
        barrier.wait()
        if r := queue.claim(f"w{n}"):
            wins.append(r)

    threads = [threading.Thread(target=grab, args=(n,)) for n in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(wins) == 1


def test_reaper_marks_silent_running_runs_as_error(database):
    """T-Q-3: a worker that died leaves its run 'running'; after stale_after_s it becomes 'error'."""
    pid = _project(database)
    dead, alive = _run(database, pid, "a"), _run(database, pid, "b")
    queue.claim("w1")
    queue.claim("w2")
    with psycopg.connect(database, autocommit=True) as con:
        con.execute("UPDATE runs SET heartbeat_at = now() - interval '10 minutes' WHERE id = %s", (dead,))
    assert queue.reap_stale(stale_after_s=120) == [dead]
    with psycopg.connect(database) as con:
        states = dict(con.execute("SELECT id, state FROM runs").fetchall())
        err = con.execute("SELECT error FROM runs WHERE id = %s", (dead,)).fetchone()[0]
    assert states == {dead: "error", alive: "running"}
    assert "heartbeat" in err


def test_finish_only_moves_a_running_run(database):
    pid = _project(database)
    rid = _run(database, pid)
    assert queue.finish(rid, "done") is False  # still queued: nothing to finish
    queue.claim("w1")
    assert queue.finish(rid, "done") is True
    assert queue.finish(rid, "error", "late") is False  # already ended: a stale worker can't overwrite it
