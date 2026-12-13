-- Phase 2: what changed between Discovers, and when a case's steps last changed (for flaky detection).

ALTER TABLE app_models ADD COLUMN diff jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE test_cases ADD COLUMN changed_at timestamptz NOT NULL DEFAULT now();
CREATE INDEX results_case_idx ON results (test_case_id, id DESC);
