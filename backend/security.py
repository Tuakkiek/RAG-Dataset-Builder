"""Password and opaque-session helpers. Never include secrets in exceptions."""
import hashlib
import hmac
import re
import secrets
from datetime import timedelta
from threading import BoundedSemaphore, Lock
from time import monotonic

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import insert, select

from . import config
from .database import sessions, users, utc_now

password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1, type=Type.ID)
password_work = BoundedSemaphore(2)


def normalize_username(value):
    normalized = value.strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{4,32}", normalized):
        raise ValueError("MSSV phải gồm 4–32 chữ cái hoặc chữ số.")
    return normalized


def hash_password(password):
    with password_work:
        return password_hasher.hash(password)


def verify_password(password, stored):
    if stored.startswith("scrypt$"):
        try:
            _, salt, expected = stored.split("$", 2)
            with password_work:
                actual = hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()
            return hmac.compare_digest(actual, expected)
        except (ValueError, TypeError):
            return False
    try:
        with password_work:
            return password_hasher.verify(stored, password)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(stored):
    return stored.startswith("scrypt$") or password_hasher.check_needs_rehash(stored)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn, user_id):
    token = secrets.token_urlsafe(32)
    now = utc_now()
    conn.execute(insert(sessions).values(token_hash=token_hash(token), user_id=user_id,
                 created_at=now, expires_at=now + timedelta(hours=config.SESSION_TTL_HOURS)))
    return token


def user_by_session(conn, token):
    if not token or len(token) > 128:
        return None
    return conn.execute(select(users.c.id, users.c.user_name, users.c.role).join(sessions)
        .where(sessions.c.token_hash == token_hash(token), sessions.c.expires_at > utc_now(),
               users.c.is_active.is_(True))).mappings().first()


class AuthLimiter:
    """Bounded, thread-safe single-worker limiter; ignores forwarded headers."""
    def __init__(self):
        self.entries = {}
        self.lock = Lock()

    def clear(self):
        with self.lock:
            self.entries.clear()

    def allow(self, action, ip, username):
        now = monotonic()
        window = config.AUTH_RATE_WINDOW_SECONDS
        with self.lock:
            self.entries = {k:v for k,v in self.entries.items() if now-v[0] < window}
            keys = [(action, ip, username), (action, ip, "*")]
            limits = [config.AUTH_RATE_LIMIT, config.AUTH_RATE_LIMIT * 10]
            if len(self.entries) > 10000:
                return False
            if any(self.entries.get(k, (now,0))[1] >= limit for k,limit in zip(keys, limits)):
                return False
            for key in keys:
                start, count = self.entries.get(key, (now,0))
                self.entries[key] = (start, count+1)
            return True


auth_limiter = AuthLimiter()
