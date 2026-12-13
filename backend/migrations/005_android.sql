-- Phase 5: an Android app's environment is an uploaded APK (base_url holds app://<package>).
ALTER TABLE environments ADD COLUMN apk_path text;       -- relative to RUNS_DIR
ALTER TABLE environments ADD COLUMN apk_sha256 text;
ALTER TABLE environments ADD COLUMN apk_size bigint;
ALTER TABLE environments ADD COLUMN package text;        -- learned at the first install
