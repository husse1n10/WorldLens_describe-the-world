"""Account creation, sign-in sessions, and capture ownership."""

import hashlib
import re
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.exc import IntegrityError

from .models import Account, AccountLogin, CaptureSession, utcnow

USERNAME = re.compile(r"[a-z0-9][a-z0-9_.-]{2,31}")
LOGIN_TOKEN = re.compile(rb"wl_[A-Za-z0-9_-]{43}")
LOGIN_LIFETIME = timedelta(hours=8)


@dataclass(frozen=True)
class Actor:
    user_id: str | None
    role: str = "legacy"
    login_id: str | None = None
    expires_at: datetime | None = None


LEGACY_ACTOR = Actor(None)


def password_hash(password: str, salt: bytes) -> str:
    return hashlib.scrypt(
        password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=256 * 1024**2,
    ).hex()


def new_account(username: str, password: str, role: str) -> Account:
    username = username.strip().lower()
    if not USERNAME.fullmatch(username):
        raise ValueError("Use 3–32 letters, digits, periods, underscores or hyphens for the username.")
    if not 15 <= len(password) <= 128:
        raise ValueError("Use a password with 15–128 characters.")
    salt = secrets.token_bytes(16)
    return Account(
        username=username, role=role, password_salt=salt.hex(), password_hash=password_hash(password, salt),
    )


class AccountAuth:
    def __init__(self, factory):
        self.factory = factory
        self._limit_lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(2)
        self._attempts = {}
        self._window = -1
        self._total = 0

    def _admit(self, client):
        window = int(time.monotonic() // 60)
        with self._limit_lock:
            if window != self._window:
                self._window, self._total = window, 0
                self._attempts.clear()
            attempts = self._attempts.get(client, 0)
            if self._total >= 24 or attempts >= 5 or not self._slots.acquire(blocking=False):
                raise HTTPException(429, "Too many account requests. Try again in a minute.")
            self._attempts[client] = attempts + 1
            self._total += 1

    def register(self, username, password, client):
        if not isinstance(username, str) or not isinstance(password, str):
            raise HTTPException(422, "Enter a username and password.")
        self._admit(client)
        try:
            account = new_account(username, password, "user")
            with self.factory.begin() as db:
                db.add(account)
                return account.username
        except UnicodeEncodeError:
            raise HTTPException(422, "Use valid text for your password.") from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        except IntegrityError:
            raise HTTPException(409, "That username is unavailable. Choose another one.") from None
        finally:
            self._slots.release()

    def login(self, username, password, client):
        if not isinstance(username, str) or not isinstance(password, str) or len(password) > 128:
            raise HTTPException(401, "Invalid username or password.")
        name = username.strip().lower()
        self._admit(client)
        try:
            with self.factory() as db:
                account = db.scalar(select(Account).where(Account.username == name)) if USERNAME.fullmatch(name) else None
            salt = bytes.fromhex(account.password_salt) if account else bytes(16)
            try:
                value = password_hash(password, salt)
            except UnicodeEncodeError:
                raise HTTPException(401, "Invalid username or password.") from None
            if not account or not secrets.compare_digest(value, account.password_hash):
                raise HTTPException(401, "Invalid username or password.")
            token = "wl_" + secrets.token_urlsafe(32)
            expiry = utcnow() + LOGIN_LIFETIME
            with self.factory.begin() as db:
                db.execute(delete(AccountLogin).where(AccountLogin.expires_at <= utcnow()))
                db.add(AccountLogin(
                    id=hashlib.sha256(token.encode("ascii")).hexdigest(),
                    account_id=account.id, expires_at=expiry,
                ))
            return token, account, expiry
        finally:
            self._slots.release()

    def authenticate(self, token):
        if not LOGIN_TOKEN.fullmatch(token):
            return None
        digest = hashlib.sha256(token).hexdigest()
        with self.factory() as db:
            row = db.execute(
                select(AccountLogin, Account).join(Account)
                .where(AccountLogin.id == digest, AccountLogin.expires_at > utcnow())
            ).first()
        if row:
            login, account = row
            return Actor(account.id, account.role, login.id, login.expires_at)
        return None

    def active(self, actor):
        with self.factory() as db:
            login = db.get(AccountLogin, actor.login_id)
            return bool(login and login.expires_at > utcnow())

    def logout(self, actor):
        with self.factory.begin() as db:
            db.execute(delete(AccountLogin).where(AccountLogin.id == actor.login_id))


def session_scope(actor, *, shared=False):
    owned = CaptureSession.owner_id == actor.user_id
    if shared and actor.role == "admin":
        return or_(owned, and_(
            CaptureSession.owner_id.is_not(None),
            CaptureSession.admin_view_allowed.is_(True),
            CaptureSession.consent == "allowed",
        ))
    return owned


def session_access(db, identifier, actor, *, shared=False):
    row = db.scalar(select(CaptureSession).where(
        CaptureSession.id == str(identifier), session_scope(actor, shared=shared),
    ))
    if row is None:
        raise HTTPException(404, "Session not found.")
    return row


def check_session(factory, identifier, actor, *, shared=False):
    with factory() as db:
        session_access(db, identifier, actor, shared=shared)
