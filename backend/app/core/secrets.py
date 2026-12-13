"""Encryption at rest for logins and saved browser sessions (Fernet: AES + HMAC, tamper-evident).

The key is SECRET_KEY in backend/.env. Without it nothing can be saved or read back, and the error says so.
Sessions (cookies = a logged-in account) live as encrypted files in SECRETS_DIR, one per environment.
"""
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


class SecretsUnavailable(RuntimeError):
    pass


def _fernet() -> Fernet:
    key = get_settings().secret_key
    if not key:
        raise SecretsUnavailable("SECRET_KEY is not set in backend/.env, so logins cannot be saved or used")
    try:
        return Fernet(key.encode())
    except ValueError as e:
        raise SecretsUnavailable("SECRET_KEY in backend/.env is not a valid Fernet key") from e


def encrypt(text: str) -> str:
    return _fernet().encrypt(text.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as e:
        raise SecretsUnavailable("a saved login cannot be read: SECRET_KEY changed, or the data was altered") from e


def _session_file(env_id: int):
    d = get_settings().secrets_dir
    d.mkdir(parents=True, exist_ok=True)
    return d / f"session-env-{int(env_id)}.bin"


def save_session(env_id: int, state: dict[str, Any]) -> None:
    f = _session_file(env_id)
    tmp = f.with_suffix(".tmp")
    tmp.write_bytes(_fernet().encrypt(json.dumps(state).encode()))
    tmp.replace(f)  # atomic: a crash never leaves half a session


def load_session(env_id: int) -> dict[str, Any] | None:
    f = _session_file(env_id)
    if not f.is_file():
        return None
    try:
        return json.loads(_fernet().decrypt(f.read_bytes()))
    except InvalidToken:
        return None  # key changed or file altered: treat as logged out, log in again


def delete_session(env_id: int) -> None:
    _session_file(env_id).unlink(missing_ok=True)
