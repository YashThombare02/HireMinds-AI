"""
Security utility module for HireMinds AI
Provides Argon2 password hashing and PyJWT token generation & verification.
"""
import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Union
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from app.core.config import settings

# Initialize Argon2 Password Hasher
# Uses default RFC 9106 recommended parameters: Argon2id with 64MiB memory, 3 iterations, 4 parallelism
pwd_hasher = PasswordHasher()

TOKEN_ACCESS = "access"
TOKEN_REFRESH = "refresh"
TOKEN_RESET = "password_reset"


def get_password_hash(password: str) -> str:
    """
    Generate an Argon2id secure hash for a plaintext password.
    """
    return pwd_hasher.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verify a plaintext password against an Argon2 hash.
    Returns True if matching, False on mismatch or corrupted hash.
    """
    try:
        return pwd_hasher.verify(hashed_password, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_access_token(
    subject: Union[str, Any],
    role: str,
    user_id: int,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """
    Create a signed JWT access token containing subject (email), user ID, role, and expiration.
    """
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    to_encode: Dict[str, Any] = {
        "sub": str(subject),
        "user_id": user_id,
        "role": role,
        "type": TOKEN_ACCESS,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }

    encoded_jwt = jwt.encode(
        to_encode,
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    return encoded_jwt


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    """
    Decode and validate a JWT access token.
    Returns the payload dictionary if valid, or None if expired/invalid.
    """
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
        )
        # Refresh and reset tokens are signed with the same key; they must never
        # work as access tokens. Tokens issued before "type" existed have none.
        if payload.get("type", TOKEN_ACCESS) != TOKEN_ACCESS:
            return None
        return payload
    except (jwt.PyJWTError, Exception):
        return None


def password_fingerprint(hashed_password: str) -> str:
    """
    Short keyed digest of the stored password hash. Refresh and reset tokens carry
    it, so changing the password invalidates them (and makes a reset token single-use)
    without storing anything server-side.
    """
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"), hashed_password.encode("utf-8"), hashlib.sha256
    ).hexdigest()[:24]


def _typed_token(token_type: str, user, lifetime: timedelta) -> str:
    now = datetime.now(timezone.utc)
    claims: Dict[str, Any] = {
        "sub": str(user.email),
        "user_id": user.id,
        "type": token_type,
        "pwd": password_fingerprint(user.hashed_password),
        "iat": int(now.timestamp()),
        "exp": int((now + lifetime).timestamp()),
    }
    return jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def _decode_typed(token: str, token_type: str) -> Optional[Dict[str, Any]]:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except Exception:  # noqa: BLE001 - any decode problem means "not valid"
        return None
    return payload if payload.get("type") == token_type else None


def create_refresh_token(user) -> str:
    return _typed_token(TOKEN_REFRESH, user, timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS))


def decode_refresh_token(token: str) -> Optional[Dict[str, Any]]:
    return _decode_typed(token, TOKEN_REFRESH)


def create_password_reset_token(user) -> str:
    return _typed_token(TOKEN_RESET, user, timedelta(minutes=settings.PASSWORD_RESET_EXPIRE_MINUTES))


def decode_password_reset_token(token: str) -> Optional[Dict[str, Any]]:
    return _decode_typed(token, TOKEN_RESET)
