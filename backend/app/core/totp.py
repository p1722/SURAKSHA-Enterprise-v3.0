"""RFC 6238 Time-Based One-Time Password (TOTP) helpers for enterprise MFA."""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote


def generate_totp_secret(length_bytes: int = 20) -> str:
    """Generate a random Base32-encoded TOTP secret without padding."""
    raw = secrets.token_bytes(length_bytes)
    return base64.b32encode(raw).decode("ascii").rstrip("=")


def build_otpauth_uri(*, secret: str, email: str, issuer: str = "SURAKSHA-Enterprise") -> str:
    """Construct an otpauth:// URI compatible with Google Authenticator and Authy."""
    label = quote(f"{issuer}:{email}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30"


def compute_totp(secret: str, for_time: int | None = None, step_seconds: int = 30, digits: int = 6) -> str:
    """Compute the 6-digit RFC 6238 TOTP code for the given Unix timestamp."""
    padded = secret.upper() + "=" * ((8 - len(secret) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    counter = int((for_time if for_time is not None else time.time()) // step_seconds)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(code_int % (10**digits)).zfill(digits)


def verify_totp(secret: str, code: str, window: int = 1, step_seconds: int = 30) -> bool:
    """Verify a user-supplied 6-digit TOTP code allowing +/- window steps for clock drift."""
    clean = code.strip().replace(" ", "")
    if not clean.isdigit() or len(clean) != 6:
        return False
    now = int(time.time())
    for offset in range(-window, window + 1):
        candidate = compute_totp(secret, for_time=now + offset * step_seconds, step_seconds=step_seconds)
        if hmac.compare_digest(clean, candidate):
            return True
    return False
