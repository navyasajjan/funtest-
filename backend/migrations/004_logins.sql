-- Phase 3: one login per environment. Password and OTP secret are Fernet-encrypted; OTP codes are never stored.

CREATE TABLE credentials (
    id              bigserial PRIMARY KEY,
    environment_id  bigint NOT NULL UNIQUE REFERENCES environments(id) ON DELETE CASCADE,
    login_url       text NOT NULL,
    username        text NOT NULL,
    password_enc    text NOT NULL,
    otp_method      text NOT NULL DEFAULT 'none' CHECK (otp_method IN ('none', 'manual', 'totp')),
    otp_secret_enc  text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CHECK ((otp_method = 'totp') = (otp_secret_enc IS NOT NULL))
);

ALTER TABLE environments ADD COLUMN session_saved_at timestamptz;
