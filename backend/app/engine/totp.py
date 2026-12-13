"""Time-based one-time codes (RFC 6238), standard library only: the codes an authenticator app shows."""
import base64
import hashlib
import hmac
import struct
import time


def _key(secret_b32: str) -> bytes:
    s = secret_b32.replace(" ", "").replace("-", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def valid_secret(secret_b32: str) -> bool:
    try:
        return len(_key(secret_b32)) >= 10
    except (ValueError, base64.binascii.Error):
        return False


def totp(secret_b32: str, at: float | None = None, step: int = 30, digits: int = 6, algo: str = "sha1") -> str:
    counter = int((time.time() if at is None else at) // step)
    mac = hmac.new(_key(secret_b32), struct.pack(">Q", counter), getattr(hashlib, algo)).digest()
    off = mac[-1] & 0x0F
    code = (struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF) % 10 ** digits
    return str(code).zfill(digits)
