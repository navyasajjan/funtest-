"""Logins per environment. Decrypted values exist only in memory, inside a run, and are never returned by the API."""
from dataclasses import dataclass
from typing import Any

from psycopg import Connection

from app.core import secrets
from app.logins.schemas import LoginSave


@dataclass(repr=False)  # repr=False: a stray print or traceback never shows the password
class Login:
    login_url: str
    username: str
    password: str | None
    otp_method: str
    otp_secret: str | None
    before_clicks: list[str]


def save(con: Connection, env_id: int, data: LoginSave) -> None:
    secret = data.otp_secret.get_secret_value() if data.otp_secret else None
    password = data.password.get_secret_value() if data.password else None
    # no password given: keep the saved one (or none, for sites that only send a code)
    con.execute("""
        INSERT INTO credentials (environment_id, login_url, username, password_enc, otp_method, otp_secret_enc, before_clicks)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (environment_id) DO UPDATE SET login_url = EXCLUDED.login_url, username = EXCLUDED.username,
            password_enc = COALESCE(EXCLUDED.password_enc, credentials.password_enc), otp_method = EXCLUDED.otp_method,
            otp_secret_enc = EXCLUDED.otp_secret_enc, before_clicks = EXCLUDED.before_clicks, updated_at = now()""",
                (env_id, data.login_url, data.username, secrets.encrypt(password) if password else None, data.otp_method,
                 secrets.encrypt(secret) if secret else None, data.before_clicks))
    # a new login means the old session belongs to someone else: forget it
    con.execute("UPDATE environments SET session_saved_at = NULL WHERE id = %s", (env_id,))
    secrets.delete_session(env_id)


def info(con: Connection, env_id: int) -> dict[str, Any] | None:
    return con.execute("""SELECT c.login_url, c.username, c.otp_method, c.updated_at, e.session_saved_at, c.before_clicks,
                                 c.password_enc IS NOT NULL AS password_set
                          FROM credentials c JOIN environments e ON e.id = c.environment_id WHERE c.environment_id = %s""",
                       (env_id,)).fetchone()


def remove(con: Connection, env_id: int) -> bool:
    gone = con.execute("DELETE FROM credentials WHERE environment_id = %s", (env_id,)).rowcount == 1
    con.execute("UPDATE environments SET session_saved_at = NULL WHERE id = %s", (env_id,))
    secrets.delete_session(env_id)
    return gone


def load(con: Connection, env_id: int) -> Login | None:
    """For the worker only."""
    r = con.execute("SELECT * FROM credentials WHERE environment_id = %s", (env_id,)).fetchone()
    if not r:
        return None
    return Login(r["login_url"], r["username"], secrets.decrypt(r["password_enc"]) if r["password_enc"] else None,
                 r["otp_method"], secrets.decrypt(r["otp_secret_enc"]) if r["otp_secret_enc"] else None, list(r["before_clicks"]))


def session_saved(con: Connection, env_id: int) -> None:
    con.execute("UPDATE environments SET session_saved_at = now() WHERE id = %s", (env_id,))
