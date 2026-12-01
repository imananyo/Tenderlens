from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core.config import get_settings

ALGO = "HS256"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:72], hashed.encode())
    except ValueError:
        return False


def create_token(user_id: int, kind: str = "access", workspace_id: int | None = None) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    exp = now + (timedelta(minutes=s.access_token_minutes) if kind == "access" else timedelta(days=s.refresh_token_days))
    payload = {"sub": str(user_id), "typ": kind, "iat": int(now.timestamp()), "exp": int(exp.timestamp())}
    if workspace_id:
        payload["ws"] = workspace_id
    return jwt.encode(payload, s.secret_key, algorithm=ALGO)


def decode_token(token: str) -> dict:
    return jwt.decode(token, get_settings().secret_key, algorithms=[ALGO])


def new_api_key() -> tuple[str, str, str]:
    """Returns (full_key, prefix, sha256)."""
    raw = "tl_" + secrets.token_urlsafe(32)
    return raw, raw[:10], hash_api_key(raw)


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()
