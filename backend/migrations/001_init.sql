-- Projects, runs (which double as the job queue) and run events (the WebSocket feed).

CREATE TABLE projects (
    id          bigserial PRIMARY KEY,
    name        text NOT NULL CHECK (length(trim(name)) > 0),
    slug        text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
    description text NOT NULL DEFAULT '',
    settings    jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE runs (
    id              bigserial PRIMARY KEY,
    project_id      bigint NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    kind            text NOT NULL,
    state           text NOT NULL DEFAULT 'queued'
                    CHECK (state IN ('queued', 'running', 'waiting_otp', 'done', 'aborted', 'error')),
    lock_key        text NOT NULL,             -- one running run per key (later: the environment)
    params          jsonb NOT NULL DEFAULT '{}'::jsonb,
    progress_done   int NOT NULL DEFAULT 0,
    progress_total  int NOT NULL DEFAULT 0,
    abort_requested boolean NOT NULL DEFAULT false,
    error           text,
    worker          text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    claimed_at      timestamptz,
    heartbeat_at    timestamptz,
    ended_at        timestamptz
);
CREATE INDEX runs_project_idx ON runs (project_id, id DESC);
CREATE INDEX runs_queued_idx ON runs (id) WHERE state = 'queued';
-- The lock: a second run with the same key cannot be 'running' (or waiting for an OTP) at the same time.
CREATE UNIQUE INDEX runs_one_active_per_lock ON runs (lock_key) WHERE state IN ('running', 'waiting_otp');

CREATE TABLE run_events (
    id         bigserial PRIMARY KEY,
    run_id     bigint NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    type       text NOT NULL,
    payload    jsonb NOT NULL DEFAULT '{}'::jsonb,
    at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX run_events_run_idx ON run_events (run_id, id);
