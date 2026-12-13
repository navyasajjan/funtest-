DROP INDEX IF EXISTS results_case_idx;
ALTER TABLE test_cases DROP COLUMN IF EXISTS changed_at;
ALTER TABLE app_models DROP COLUMN IF EXISTS diff;
