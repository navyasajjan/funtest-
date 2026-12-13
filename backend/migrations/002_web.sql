-- Phase 1: apps and their environments, the app model Discover builds, test cases, results and evidence.

CREATE TABLE apps (
    id          bigserial PRIMARY KEY,
    project_id  bigint NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    kind        text NOT NULL CHECK (kind IN ('web', 'android')),
    name        text NOT NULL CHECK (length(trim(name)) > 0),
    description text NOT NULL DEFAULT '',
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (project_id, name)
);

CREATE TABLE environments (
    id            bigserial PRIMARY KEY,
    app_id        bigint NOT NULL REFERENCES apps(id) ON DELETE CASCADE,
    name          text NOT NULL CHECK (length(trim(name)) > 0),
    base_url      text NOT NULL,
    mode          text NOT NULL DEFAULT 'read_only' CHECK (mode IN ('read_only', 'full')),
    approved      boolean NOT NULL DEFAULT false,
    approved_note text,
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (app_id, name)
);

ALTER TABLE runs ADD COLUMN environment_id bigint REFERENCES environments(id) ON DELETE CASCADE;

-- One version per Discover. Screens are grouped by fingerprint (page template), not by URL.
CREATE TABLE app_models (
    id             bigserial PRIMARY KEY,
    app_id         bigint NOT NULL REFERENCES apps(id) ON DELETE CASCADE,
    environment_id bigint NOT NULL REFERENCES environments(id) ON DELETE CASCADE,
    run_id         bigint NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    version        int NOT NULL,
    features       jsonb NOT NULL DEFAULT '[]'::jsonb,
    stats          jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (app_id, version)
);

CREATE TABLE screens (
    id          bigserial PRIMARY KEY,
    model_id    bigint NOT NULL REFERENCES app_models(id) ON DELETE CASCADE,
    fingerprint text NOT NULL,
    url         text NOT NULL,          -- the first sample
    template    text NOT NULL,          -- url with ids replaced, e.g. /products/{n}
    title       text NOT NULL DEFAULT '',
    samples     int NOT NULL DEFAULT 1, -- how many urls of this template were seen
    screenshot  text,
    facts       jsonb NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (model_id, fingerprint)
);

CREATE TABLE elements (
    id        bigserial PRIMARY KEY,
    screen_id bigint NOT NULL REFERENCES screens(id) ON DELETE CASCADE,
    kind      text NOT NULL,            -- link, button, tab, search, form, video
    name      text NOT NULL DEFAULT '',
    locator   jsonb NOT NULL,           -- the ladder: testid, role+name, text, css
    data      jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX elements_screen_idx ON elements (screen_id);

CREATE TABLE test_cases (
    id          bigserial PRIMARY KEY,
    app_id      bigint NOT NULL REFERENCES apps(id) ON DELETE CASCADE,
    key         text NOT NULL,          -- stable across Discovers: history follows it
    title       text NOT NULL,
    kind        text NOT NULL,          -- page, link, tab, button, search …
    template    text NOT NULL,
    steps       jsonb NOT NULL,
    expected    jsonb NOT NULL DEFAULT '{}'::jsonb,
    source      text NOT NULL DEFAULT 'rule' CHECK (source IN ('rule', 'template', 'ai', 'user')),
    status      text NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'active', 'changed', 'obsolete', 'quarantined', 'disabled')),
    priority    int NOT NULL DEFAULT 2, -- 1 high … 3 low
    suites      text[] NOT NULL DEFAULT '{regression}',
    blocked_reason text,                -- set when a safety rule forbids running it (never-click word …)
    first_model int NOT NULL,
    last_model  int NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (app_id, key)
);

CREATE TABLE results (
    id           bigserial PRIMARY KEY,
    run_id       bigint NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    test_case_id bigint NOT NULL REFERENCES test_cases(id) ON DELETE CASCADE,
    status       text NOT NULL CHECK (status IN ('PASS', 'FAIL', 'BLOCKED', 'INCONCLUSIVE')),
    severity     text CHECK (severity IN ('critical', 'major', 'minor')),
    actual       text NOT NULL DEFAULT '',
    reason       text NOT NULL DEFAULT '',
    duration_ms  int NOT NULL DEFAULT 0,
    steps        jsonb NOT NULL DEFAULT '[]'::jsonb,
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (run_id, test_case_id)
);

CREATE TABLE evidence (
    id        bigserial PRIMARY KEY,
    result_id bigint NOT NULL REFERENCES results(id) ON DELETE CASCADE,
    step_n    int,
    type      text NOT NULL CHECK (type IN ('screenshot', 'video', 'trace', 'console', 'network')),
    path      text NOT NULL            -- relative to RUNS_DIR
);
CREATE INDEX evidence_result_idx ON evidence (result_id);
