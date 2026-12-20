"""Password hashing, OTPs, tokens and device-signature checks."""

import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .config import settings


# ---- passwords (staff) ------------------------------------------------------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_password(password: str, stored: str | None) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    try:
        _, salt_b64, digest_b64 = stored.split("$")
        salt, expected = base64.b64decode(salt_b64), base64.b64decode(digest_b64)
    except ValueError:
        return False
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return hmac.compare_digest(digest, expected)


# ---- one-time passwords -----------------------------------------------------
def new_otp() -> str:
    return f"{secrets.randbelow(10**6):06d}"


def hash_otp(user_id: uuid.UUID, code: str) -> str:
    return hmac.new(settings.otp_secret.encode(), f"{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


# ---- tokens -----------------------------------------------------------------
def make_access_token(
    user_id: uuid.UUID, role: str, device_id: uuid.UUID | None, session_id: uuid.UUID
) -> str:
    payload = {
        "sub": str(user_id),
        "sid": str(session_id),
        "role": role,
        "did": str(device_id) if device_id else None,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=settings.access_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_access_token(token: str) -> dict:
    return jwt.decode(
        token, settings.jwt_secret, algorithms=["HS256"], options={"require": ["sub", "sid", "exp", "role"]}
    )


def new_refresh_token() -> tuple[str, str]:
    """Returns (token to give the client, hash to store)."""
    token = secrets.token_urlsafe(48)
    return token, hash_refresh_token(token)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---- device keys ------------------------------------------------------------
def verify_device_signature(key_alg: str, public_key_b64: str, message: bytes, signature_b64: str) -> bool:
    """ed25519: raw 32-byte public key. p256: DER SubjectPublicKeyInfo, DER ECDSA-SHA256 signature."""
    try:
        public_key = base64.b64decode(public_key_b64, validate=True)
        signature = base64.b64decode(signature_b64, validate=True)
        if key_alg == "ed25519":
            Ed25519PublicKey.from_public_bytes(public_key).verify(signature, message)
            return True
        if key_alg == "p256":
            key = serialization.load_der_public_key(public_key)
            if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(key.curve, ec.SECP256R1):
                return False
            key.verify(signature, message, ec.ECDSA(hashes.SHA256()))
            return True
        return False
    except (InvalidSignature, ValueError, TypeError):
        return False
