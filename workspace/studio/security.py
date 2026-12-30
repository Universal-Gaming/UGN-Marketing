import base64
import hashlib
import hmac
import os
import secrets
import time

from cryptography.fernet import Fernet, InvalidToken

from . import config


def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(h).decode()


def check_password(pw: str, stored: str) -> bool:
    try:
        _, salt, h = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024)
        return hmac.compare_digest(got, base64.b64decode(h))
    except ValueError:
        return False


DUMMY = hash_password(secrets.token_hex(8))  # so an unknown username takes as long as a wrong password


def token_hash(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def _fernet() -> Fernet:
    p = config.DATA / "secret.key"
    if not p.exists():
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(Fernet.generate_key())
    return Fernet(p.read_bytes().strip())


def encrypt(s: str) -> str:
    return _fernet().encrypt(s.encode()).decode() if s else ""


def decrypt(s: str) -> str:
    if not s:
        return ""
    try:
        return _fernet().decrypt(s.encode()).decode()
    except InvalidToken:
        raise ValueError("The saved credential can't be read. Connect the account again.")


class Limiter:
    """In-memory count of recent failures per key."""

    def __init__(self, limit, seconds):
        self.limit, self.seconds, self.hits = limit, seconds, {}

    def _recent(self, key):
        t = time.monotonic() - self.seconds
        r = [x for x in self.hits.get(key, []) if x > t]
        if r:
            self.hits[key] = r
        else:
            self.hits.pop(key, None)
        return r

    def blocked(self, key):
        return len(self._recent(key)) >= self.limit

    def add(self, key):
        self._recent(key)
        if len(self.hits) > 20000:
            self.hits.clear()
        self.hits.setdefault(key, []).append(time.monotonic())

    def clear(self, key):
        self.hits.pop(key, None)


login_user = Limiter(8, 900)
login_ip = Limiter(40, 900)
