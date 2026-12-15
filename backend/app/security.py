import datetime
import hashlib
import hmac
import os
import random
import time
from typing import Dict, List, Optional

import jwt
from fastapi import Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import get_settings

settings = get_settings()
security_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    rounds = 100000
    key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
    return f"pbkdf2_sha256${rounds}${salt.hex()}${key.hex()}"


def verify_password(password: str, hashed: str) -> bool:
    try:
        parts = hashed.split("$")
        if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
            return False
        rounds = int(parts[1])
        salt = bytes.fromhex(parts[2])
        key = bytes.fromhex(parts[3])
        new_key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
        return hmac.compare_digest(key, new_key)
    except Exception:
        return False


def create_jwt(payload: dict) -> str:
    data = payload.copy()
    now = datetime.datetime.utcnow()
    data["iat"] = now
    data["exp"] = now + datetime.timedelta(hours=settings.JWT_EXPIRE_HOURS)
    return jwt.encode(data, settings.JWT_SECRET_KEY, algorithm="HS256")


def verify_jwt(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=["HS256"])
    except Exception:
        return None


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    token: Optional[str] = Query(None),
) -> dict:
    tok = credentials.credentials if credentials else token
    if not tok:
        raise HTTPException(status_code=401, detail="Missing authorization token")
    payload = verify_jwt(tok)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return payload


def require_role(roles: List[str]):
    def role_checker(current_user: dict = Depends(get_current_user)) -> dict:
        if current_user.get("role") not in roles:
            raise HTTPException(status_code=403, detail="Permission denied")
        return current_user
    return role_checker


class SlidingWindowRateLimiter:
    def __init__(self, limit: int, window_sec: int):
        self.limit = limit
        self.window = window_sec
        self.requests: Dict[str, List[float]] = {}

    def is_allowed(self, ip: str) -> bool:
        now = time.time()
        if random.random() < 0.02:
            for k in list(self.requests.keys()):
                self.requests[k] = [t for t in self.requests[k] if now - t < self.window]
                if not self.requests[k]:
                    del self.requests[k]

        bucket = [t for t in self.requests.get(ip, []) if now - t < self.window]
        if len(bucket) >= self.limit:
            self.requests[ip] = bucket
            return False
        bucket.append(now)
        self.requests[ip] = bucket
        return True
