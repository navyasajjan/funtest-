ALTER TABLE credentials DROP COLUMN IF EXISTS before_clicks;
DELETE FROM credentials WHERE password_enc IS NULL;
ALTER TABLE credentials ALTER COLUMN password_enc SET NOT NULL;
