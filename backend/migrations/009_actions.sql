-- Every press, type, scroll, back and page open, in discovery and in test runs, written the moment it happens.
CREATE TABLE actions (
    id           bigserial PRIMARY KEY,
    run_id       bigint NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    app_id       bigint NOT NULL REFERENCES apps(id) ON DELETE CASCADE,
    seq          int NOT NULL,                       -- order within the run
    at           timestamptz NOT NULL DEFAULT now(),
    phase        text NOT NULL CHECK (phase IN ('discover', 'test', 'explore', 'replay')),
    connector    text NOT NULL,                      -- playwright | adb
    kind         text NOT NULL,                      -- open | tap | type | key | scroll | back | launch
    case_id      bigint REFERENCES test_cases(id) ON DELETE SET NULL,
    result_id    bigint REFERENCES results(id) ON DELETE CASCADE,
    from_screen  text,                               -- screen fingerprint or page template before
    to_screen    text,                               -- ... and after
    url          text,
    element      jsonb NOT NULL DEFAULT '{}'::jsonb, -- name, role, ids, locator, bounds [x, y, w, h], properties
    level        smallint,
    chosen_by    text NOT NULL DEFAULT 'test' CHECK (chosen_by IN ('test', 'rule', 'ai', 'person', 'replay')),
    reason       text NOT NULL DEFAULT '',           -- why this action
    status       text NOT NULL DEFAULT 'interacted'
                 CHECK (status IN ('interacted', 'navigation_verified', 'functionally_verified', 'failed', 'blocked', 'not_found')),
    before_shot  text,                               -- relative to RUNS_DIR
    after_shot   text,
    verdict      jsonb NOT NULL DEFAULT '{}'::jsonb, -- what changed, errors
    understanding jsonb,                             -- what the AI (or the rules) read on the screen before acting
    duration_ms  int NOT NULL DEFAULT 0,
    UNIQUE (run_id, seq)
);
CREATE INDEX actions_app_idx ON actions (app_id, id);
CREATE INDEX actions_case_idx ON actions (case_id);

ALTER TABLE screens ADD COLUMN understanding jsonb;
ALTER TABLE runs ADD COLUMN paused boolean NOT NULL DEFAULT false;
