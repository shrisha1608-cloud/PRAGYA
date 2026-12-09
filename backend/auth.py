"""
PRAGYA Backend Authentication & Authorization.

Implements:
    * scrypt password hashing (random salt + constant-time verification).
    * Standard HMAC-SHA256 JWTs with exp, iat, jti, sub, role, name.
    * Server-side token revocation on logout.
    * Environment-driven bootstrap accounts (no hardcoded default credentials).
    * FastAPI dependencies for authenticated and admin-only endpoints.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional

from fastapi import Depends, HTTPException, Request, status

from backend.config import (
    AUTH_USERS_FILE,
    JWT_SECRET,
    JWT_TTL_SECONDS,
    REVOKED_TOKENS_FILE,
)

logger = logging.getLogger("pragya.auth")

_USERS_LOCK = threading.RLock()
_REVOKED_TOKENS: Dict[str, float] = {}
_REVOKED_LOADED: bool = False
_REVOKED_LOCK = threading.Lock()

COOKIE_NAME = "pragya_session"


# ============================================================
# PASSWORD HASHING (SCRYPT)
# ============================================================

def hash_password(password: str) -> str:
    """Hash a password with scrypt and a random 16-byte salt."""
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=2**14,
        r=8,
        p=1,
        dklen=32,
    )
    return f"scrypt$16384$8$1${base64.b64encode(salt).decode('ascii')}${base64.b64encode(derived).decode('ascii')}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored scrypt hash."""
    try:
        scheme, n_s, r_s, p_s, salt_b64, hash_b64 = stored_hash.split("$", 5)
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


# ============================================================
# JWT (HS256) SIGNING & VERIFICATION
# ============================================================

def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def create_access_token(
    *,
    email: str,
    role: str,
    name: str,
    ttl_seconds: Optional[int] = None,
    secret: Optional[str] = None,
) -> tuple[str, int]:
    """Create a signed HS256 JWT and return (token, expires_at_unix)."""
    now = int(time.time())
    exp = now + int(ttl_seconds if ttl_seconds is not None else JWT_TTL_SECONDS)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": email,
        "role": role,
        "name": name,
        "iat": now,
        "exp": exp,
        "jti": secrets.token_urlsafe(16),
    }
    signing_key = (secret or JWT_SECRET).encode("utf-8")
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(signing_key, signing_input, hashlib.sha256).digest()
    token = f"{header_b64}.{payload_b64}.{_b64url_encode(signature)}"
    return token, exp


def decode_access_token(token: str, *, secret: Optional[str] = None) -> Dict:
    """Decode and validate an HS256 JWT (signature, expiration, revocation)."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("Malformed token")
        header_b64, payload_b64, sig_b64 = parts
        signing_key = (secret or JWT_SECRET).encode("utf-8")
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(signing_key, signing_input, hashlib.sha256).digest()
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            raise ValueError("Invalid token signature")

        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Invalid token payload")

        exp = int(payload.get("exp", 0))
        if exp <= int(time.time()):
            raise ValueError("Token has expired")

        jti = payload.get("jti")
        if jti and is_token_revoked(jti):
            raise ValueError("Token has been revoked")

        return payload
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Invalid authentication token") from exc


def _ensure_revoked_loaded_locked() -> None:
    global _REVOKED_LOADED
    if _REVOKED_LOADED:
        return
    _REVOKED_LOADED = True
    path = Path(REVOKED_TOKENS_FILE)
    if not path.exists():
        return
    now = time.time()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            for k, v in data.items():
                try:
                    exp_f = float(v)
                    if exp_f > now:
                        _REVOKED_TOKENS[str(k)] = exp_f
                except (TypeError, ValueError):
                    continue
    except (OSError, json.JSONDecodeError):
        return


def _save_revoked_locked() -> None:
    path = Path(REVOKED_TOKENS_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(_REVOKED_TOKENS, handle, indent=2, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def revoke_token(jti: str, exp: int) -> None:
    now = time.time()
    with _REVOKED_LOCK:
        _ensure_revoked_loaded_locked()
        # Prune already-expired JTIs
        expired = [k for k, v in _REVOKED_TOKENS.items() if v <= now]
        for k in expired:
            _REVOKED_TOKENS.pop(k, None)
        _REVOKED_TOKENS[jti] = float(exp)
        try:
            _save_revoked_locked()
        except OSError as exc:
            logger.warning("Failed to persist revoked tokens: %s", exc)


def is_token_revoked(jti: str) -> bool:
    now = time.time()
    with _REVOKED_LOCK:
        _ensure_revoked_loaded_locked()
        exp = _REVOKED_TOKENS.get(jti)
        if exp is None:
            return False
        if exp <= now:
            _REVOKED_TOKENS.pop(jti, None)
            return False
        return True


# ============================================================
# USER STORE (PERSISTED JSON WITH ATOMIC WRITES)
# ============================================================

def _users_file() -> Path:
    return Path(AUTH_USERS_FILE)


def _load_users() -> Dict[str, Dict]:
    path = _users_file()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save_users(users: Dict[str, Dict]) -> None:
    path = _users_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(users, handle, indent=2, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def bootstrap_users_from_env() -> None:
    """
    Optionally seed accounts from environment variables if they do not exist yet.

    Never creates hardcoded default credentials.
    """
    seeds = [
        (
            os.getenv("PRAGYA_BOOTSTRAP_ADMIN_EMAIL", "").strip().lower(),
            os.getenv("PRAGYA_BOOTSTRAP_ADMIN_PASSWORD", ""),
            "admin",
            os.getenv("PRAGYA_BOOTSTRAP_ADMIN_NAME", "PRAGYA Administrator").strip() or "PRAGYA Administrator",
        ),
        (
            os.getenv("PRAGYA_BOOTSTRAP_USER_EMAIL", "").strip().lower(),
            os.getenv("PRAGYA_BOOTSTRAP_USER_PASSWORD", ""),
            "user",
            os.getenv("PRAGYA_BOOTSTRAP_USER_NAME", "Policy Analyst").strip() or "Policy Analyst",
        ),
    ]
    with _USERS_LOCK:
        users = _load_users()
        changed = False
        for email, password, role, name in seeds:
            if not email or not password:
                continue
            if email not in users:
                users[email] = {
                    "email": email,
                    "name": name,
                    "role": role,
                    "password_hash": hash_password(password),
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
                changed = True
                logger.info("Bootstrapped %s account from environment: %s", role, email)
        if changed:
            _save_users(users)


def register_user(email: str, password: str, name: str, role: str = "user") -> Dict:
    """Register a new user in the persistent store."""
    norm_email = email.strip().lower()
    if "@" not in norm_email or len(norm_email) < 5:
        raise ValueError("Please provide a valid email address.")
    if role not in {"user", "admin"}:
        raise ValueError("Invalid role.")

    with _USERS_LOCK:
        users = _load_users()
        if norm_email in users:
            raise FileExistsError("An account with this email already exists.")
        # In production, only PRAGYA_BOOTSTRAP_ADMIN_EMAIL may receive initial admin role.
        # In development/test, the first registered account may be elevated if no admin exists.
        env_mode = os.getenv("PRAGYA_ENV", "development").strip().lower()
        bootstrap_admin = os.getenv("PRAGYA_BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
        has_admin = any(u.get("role") == "admin" for u in users.values())
        if env_mode == "production":
            assigned_role = "admin" if (role == "admin" and bootstrap_admin and norm_email == bootstrap_admin) else "user"
        else:
            assigned_role = role if (role == "user" or not has_admin) else "user"
        user_record = {
            "email": norm_email,
            "name": name.strip() or norm_email.split("@")[0],
            "role": assigned_role,
            "password_hash": hash_password(password),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        users[norm_email] = user_record
        _save_users(users)
        return {"email": user_record["email"], "name": user_record["name"], "role": user_record["role"]}


def authenticate_user(email: str, password: str) -> Optional[Dict]:
    """Authenticate an email + password against the persisted user store."""
    norm_email = (email or "").strip().lower()
    if not norm_email or not password:
        return None
    with _USERS_LOCK:
        users = _load_users()
        record = users.get(norm_email)
        if not record:
            return None
        if not verify_password(password, record.get("password_hash", "")):
            return None
        return {
            "email": record["email"],
            "name": record.get("name", record["email"]),
            "role": record.get("role", "user"),
        }


def get_user_by_email(email: str) -> Optional[Dict]:
    norm_email = (email or "").strip().lower()
    with _USERS_LOCK:
        users = _load_users()
        record = users.get(norm_email)
        if not record:
            return None
        return {
            "email": record["email"],
            "name": record.get("name", record["email"]),
            "role": record.get("role", "user"),
        }


def has_any_users() -> bool:
    with _USERS_LOCK:
        return bool(_load_users())


# ============================================================
# FASTAPI DEPENDENCIES
# ============================================================

def extract_token_from_request(request: Request) -> Optional[str]:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    cookie_token = request.cookies.get(COOKIE_NAME)
    if cookie_token:
        return cookie_token.strip()
    return None


def get_current_user(request: Request) -> Dict:
    token = extract_token_from_request(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(token)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = get_user_by_email(payload.get("sub", ""))
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account no longer exists.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return {**user, "jti": payload.get("jti"), "exp": payload.get("exp")}


def require_admin(user: Dict = Depends(get_current_user)) -> Dict:
    if user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges are required for this action.",
        )
    return user
