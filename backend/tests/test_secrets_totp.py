"""Encryption at rest and TOTP codes (T-AUTH-1)."""
import base64

import pytest
from cryptography.fernet import Fernet

from app.core import secrets
from app.core.config import get_settings
from app.engine.totp import totp, valid_secret

RFC_SECRET = base64.b32encode(b"12345678901234567890").decode()  # RFC 6238 appendix B, SHA-1


@pytest.mark.parametrize("t,code", [(59, "94287082"), (1111111109, "07081804"), (1111111111, "14050471"),
                                    (1234567890, "89005924"), (2000000000, "69279037"), (20000000000, "65353130")])
def test_totp_matches_rfc6238_vectors(t, code):
    assert totp(RFC_SECRET, at=t, digits=8) == code


def test_totp_six_digits_and_secret_check():
    assert totp(RFC_SECRET, at=59) == "287082"
    assert totp(RFC_SECRET.lower(), at=59) == "287082"           # case and spaces don't matter
    assert valid_secret("JBSW Y3DP EHPK 3PXP")
    assert not valid_secret("not base32!") and not valid_secret("AB")


def test_encrypt_roundtrip_and_tamper(monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "secret_key", Fernet.generate_key().decode())
    monkeypatch.setattr(get_settings(), "secrets_dir", tmp_path)
    token = secrets.encrypt("hunter2")
    assert "hunter2" not in token and secrets.decrypt(token) == "hunter2"
    with pytest.raises(secrets.SecretsUnavailable):
        secrets.decrypt(token[:-4] + "AAAA")
    secrets.save_session(7, {"cookies": [{"name": "sid", "value": "abc123"}]})
    raw = (tmp_path / "session-env-7.bin").read_bytes()
    assert b"abc123" not in raw
    assert secrets.load_session(7)["cookies"][0]["value"] == "abc123"
    monkeypatch.setattr(get_settings(), "secret_key", Fernet.generate_key().decode())  # key changed
    assert secrets.load_session(7) is None
    secrets.delete_session(7)
    assert secrets.load_session(7) is None


def test_missing_key_is_a_clear_error(monkeypatch):
    monkeypatch.setattr(get_settings(), "secret_key", "")
    with pytest.raises(secrets.SecretsUnavailable, match="SECRET_KEY"):
        secrets.encrypt("x")
