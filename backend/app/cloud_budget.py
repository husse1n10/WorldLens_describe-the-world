"""Local reservations for Azure image submissions, shared by clients of this server."""
from contextlib import closing
from contextvars import ContextVar
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
import asyncio
import math
import sqlite3
import time

# Scope poll accounting to the admitted Read request, including concurrent workers.
read_budget = ContextVar("read_budget", default=None)


def retry_seconds(header):
    try:
        seconds = float(header)
        if not math.isfinite(seconds):
            return 60
    except (ValueError, TypeError):
        try:
            seconds = parsedate_to_datetime(header).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError, AttributeError):
            return 60
    return max(1, math.ceil(seconds))


class Throttled(Exception):
    def __init__(self, response):
        self.delay = retry_seconds(response.headers.get("Retry-After"))
        super().__init__("Azure asked WorldLens to pause.")


class CloudBudget:
    def __init__(self, cfg):
        self.path = cfg.audit_dir / "azure-usage.sqlite3"
        self.limits = {"read": cfg.azure_read_monthly_limit, "vision": cfg.azure_vision_monthly_limit}
        self.user_limit = cfg.azure_user_monthly_limit
        # The server serializes interactive requests. Replay the last successful
        # result briefly so changing the voice cannot change what the sign says.
        self.last = None
        self.expiry = None

    def forget(self, session=None):
        if session is None or (self.last and self.last[0][0] == str(session)):
            self.last = None
            if self.expiry:
                self.expiry.cancel()
                self.expiry = None

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=2)
        try:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS usage (
                    month TEXT, service TEXT, owner TEXT, count INTEGER NOT NULL,
                    PRIMARY KEY(month, service, owner));
                CREATE TABLE IF NOT EXISTS recent (token BLOB PRIMARY KEY, until_s INTEGER);
                CREATE TABLE IF NOT EXISTS cooldown (service TEXT PRIMARY KEY, until_s INTEGER);
            """)
        except Exception:
            db.close()
            raise
        return db

    def reserve(self, service, owner, scope, image):
        now = int(time.time())
        month = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m")
        user = "user/" + (owner or "shared-token")
        token = sha256(f"{service}/{user}/{scope}/".encode() + image).digest()
        try:
            with closing(self._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("DELETE FROM recent WHERE until_s <= ?", (now,))
                if db.execute("SELECT 1 FROM cooldown WHERE service=? AND until_s>?", (service, now)).fetchone():
                    return False
                if db.execute("SELECT 1 FROM recent WHERE token=?", (token,)).fetchone():
                    return False
                counts = dict(db.execute(
                    "SELECT owner,count FROM usage WHERE month=? AND service=? AND owner IN ('all',?)",
                    (month, service, user)))
                if counts.get("all", 0) >= self.limits[service] or counts.get(user, 0) >= self.user_limit:
                    return False
                db.executemany(
                    "INSERT INTO usage VALUES (?,?,?,1) ON CONFLICT(month,service,owner) DO UPDATE SET count=count+1",
                    [(month, service, "all"), (month, service, user)])
                db.execute("INSERT INTO recent VALUES (?,?)", (token, now + 30))
            return True
        except sqlite3.Error:
            # A timeout may still be billed. Never submit without a durable reservation.
            return False

    def pause(self, service, delay):
        with closing(self._connect()) as db, db:
            db.execute("INSERT INTO cooldown VALUES (?,?) ON CONFLICT(service) DO UPDATE SET "
                       "until_s=max(until_s,excluded.until_s)", (service, int(time.time()) + min(delay, 2**31)))

    def count_poll(self):
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        with closing(self._connect()) as db, db:
            db.execute("INSERT INTO usage VALUES (?,'poll','all',1) ON CONFLICT(month,service,owner) "
                       "DO UPDATE SET count=count+1", (month,))

    def summary(self):
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        with closing(self._connect()) as db:
            rows = dict(db.execute("SELECT service,count FROM usage WHERE month=? AND owner='all'", (month,)))
        return {"month": month, "polls": rows.get("poll", 0),
                "resources": {s: {"submissions": rows.get(s, 0), "limit": n} for s, n in self.limits.items()}}

    async def submit(self, service, actor, scope, image, operation, error):
        key = (str(scope), actor.user_id, service, sha256(image).digest())
        if self.last and self.last[0] == key and self.last[1] is not None:
            return self.last[1]
        if not await asyncio.to_thread(self.reserve, service, actor.user_id, scope, image):
            raise error("Cloud allowance, cooldown or repeat protection active.")
        self.forget()
        pending = self.last = (key, None)
        token = read_budget.set(self if service == "read" else None)
        try:
            result = await operation()
            if self.last is pending:
                self.last = (key, result)
                self.expiry = asyncio.get_running_loop().call_later(30, self.forget)
            return result
        except Throttled as exc:
            try:
                await asyncio.to_thread(self.pause, service, exc.delay)
            except sqlite3.Error:
                pass
            raise error("Cloud service is busy.") from exc
        finally:
            read_budget.reset(token)
            if self.last is pending:
                self.forget()
