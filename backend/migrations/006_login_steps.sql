-- Logins that send a code instead of asking a password, and pages where a pop-up or tab hides the form.
ALTER TABLE credentials ALTER COLUMN password_enc DROP NOT NULL;
ALTER TABLE credentials ADD COLUMN before_clicks text[] NOT NULL DEFAULT '{}';
