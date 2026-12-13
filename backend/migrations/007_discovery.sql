-- AI discovery: steps learned for getting into an app, the navigation graph, and a feature name per screen.

-- How to get past what stands before an app (pop-ups, language choice, intro pages), per screen fingerprint.
-- action 'tap' presses element_name; 'arrived' marks a screen that is the app itself (nothing to get past).
CREATE TABLE learned_steps (
    id            bigserial PRIMARY KEY,
    app_id        bigint NOT NULL REFERENCES apps(id) ON DELETE CASCADE,
    purpose       text NOT NULL CHECK (purpose IN ('start', 'login')),
    fingerprint   text NOT NULL,
    screen_title  text NOT NULL DEFAULT '',
    action        text NOT NULL CHECK (action IN ('tap', 'arrived')),
    element_name  text NOT NULL DEFAULT '',
    source        text NOT NULL CHECK (source IN ('rule', 'ai', 'person')),
    uses          int NOT NULL DEFAULT 1,
    created_at    timestamptz NOT NULL DEFAULT now(),
    last_used_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (app_id, purpose, fingerprint)
);

-- screen → (element) → screen, per model version
CREATE TABLE transitions (
    id          bigserial PRIMARY KEY,
    model_id    bigint NOT NULL REFERENCES app_models(id) ON DELETE CASCADE,
    from_fp     text NOT NULL,
    element     text NOT NULL,
    to_fp       text NOT NULL,
    UNIQUE (model_id, from_fp, element)
);

ALTER TABLE screens ADD COLUMN feature text NOT NULL DEFAULT 'other';
