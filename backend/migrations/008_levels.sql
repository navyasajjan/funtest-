-- Level-based testing: each test case belongs to a level (1 main navigation, 2 menus/settings/categories,
-- 3 content, 4 deep features); each run keeps one record per level it ran, and each result keeps the level it ran at.

ALTER TABLE test_cases ADD COLUMN level smallint NOT NULL DEFAULT 2 CHECK (level BETWEEN 1 AND 4);
-- a first guess for cases written before levels existed; the next Discover sets the real level
UPDATE test_cases SET level = CASE WHEN key LIKE 'nav:%' OR key = 'launch' THEN 1
                                   WHEN kind = 'media' THEN 4
                                   WHEN kind = 'card' THEN 3
                                   ELSE 2 END;

ALTER TABLE results ADD COLUMN level smallint;  -- copied from the case when it ran, so history keeps it

CREATE TABLE run_levels (
    id          bigserial PRIMARY KEY,
    run_id      bigint NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    level       smallint NOT NULL CHECK (level BETWEEN 1 AND 4),
    name        text NOT NULL,
    state       text NOT NULL DEFAULT 'queued' CHECK (state IN ('queued', 'running', 'done', 'aborted', 'error')),
    started_at  timestamptz,
    ended_at    timestamptz,
    stats       jsonb NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (run_id, level)
);
