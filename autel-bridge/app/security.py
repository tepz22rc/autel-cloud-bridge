"""Login, token JWT, API key, dan peran (admin / pilot / viewer)."""
import hashlib
import hmac
import secrets
import time

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import config
import db

ROLES = ("admin", "pilot", "viewer")
ROLE_RANK = {"viewer": 0, "pilot": 1, "admin": 2}
bearer = HTTPBearer(auto_error=False)


def hash_pw(pw: str) -> str:
    salt = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 200_000).hex()
    return f"pbkdf2${salt}${h}"


def check_pw(pw: str, stored: str) -> bool:
    try:
        _, salt, h = stored.split("$")
    except ValueError:
        return False
    test = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 200_000).hex()
    return hmac.compare_digest(test, h)


def make_token(username: str, role: str) -> str:
    now = int(time.time())
    return jwt.encode({"sub": username, "role": role, "iat": now, "exp": now + config.JWT_HOURS * 3600},
                      config.JWT_SECRET, algorithm="HS256")


def new_api_key():
    key = "acc_" + secrets.token_urlsafe(32)
    return key, hashlib.sha256(key.encode()).hexdigest(), key[:10]


class Principal:
    def __init__(self, name, role, kind):
        self.name, self.role, self.kind = name, role, kind  # kind: user | apikey

    def can(self, need):
        return ROLE_RANK.get(self.role, -1) >= ROLE_RANK[need]

    def label(self):
        return f"{self.name}" if self.kind == "user" else f"apikey:{self.name}"


def resolve_token(token: str):
    try:
        data = jwt.decode(token, config.JWT_SECRET, algorithms=["HS256"])
    except Exception:
        return None
    u = db.q("SELECT * FROM users WHERE username=? AND active=1", (data.get("sub"),), one=True)
    return Principal(u["username"], u["role"], "user") if u else None


def resolve_api_key(key: str):
    h = hashlib.sha256(key.encode()).hexdigest()
    k = db.q("SELECT * FROM api_keys WHERE key_hash=? AND active=1", (h,), one=True)
    if not k:
        return None
    db.x("UPDATE api_keys SET last_used=? WHERE id=?", (time.time(), k["id"]))
    return Principal(k["name"], k["role"], "apikey")


def current(request: Request, cred: HTTPAuthorizationCredentials = Depends(bearer)) -> Principal:
    p = None
    key = request.headers.get("x-api-key")
    if key:
        p = resolve_api_key(key)
    elif cred and cred.credentials:
        p = resolve_token(cred.credentials)
    if not p:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Belum login atau token/API key tidak valid",
                            headers={"WWW-Authenticate": "Bearer"})
    return p


def need(role):
    def dep(p: Principal = Depends(current)):
        if not p.can(role):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Butuh peran '{role}'")
        return p
    return dep


def ensure_admin():
    if not db.q("SELECT 1 FROM users LIMIT 1") and config.ADMIN_PASS:
        db.x("INSERT INTO users(username,pw_hash,role,full_name,created) VALUES(?,?,?,?,?)",
             (config.ADMIN_USER, hash_pw(config.ADMIN_PASS), "admin", "Administrator", time.time()))
