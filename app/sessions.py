"""One owner per browser profile. Only token digests are persisted."""

import hashlib
import os
import re
import secrets
import shutil
import sqlite3
import time
from contextlib import closing
from contextvars import ContextVar
from pathlib import Path

from app.config import STORAGE_ROOT, JOBS_ROOT

SERVER = os.getenv("NRV_PROFILE") == "server"
ROOT = Path(os.getenv("NRV_SERVER_ROOT", STORAGE_ROOT.parent))
COOKIE = "nrv_server_session"
IDLE = int(os.getenv("NRV_IDLE_SECONDS", "86400"))
LIFETIME = int(os.getenv("NRV_SESSION_SECONDS", "604800"))
RETENTION = int(os.getenv("NRV_RETENTION_SECONDS", "2592000"))
owner = ContextVar("nrv_owner", default=os.getenv("NRV_JOB_OWNER", "") if SERVER else "")


def current():
    key = owner.get()
    if not re.fullmatch("[0-9a-f]{32}", key):
        raise RuntimeError("Missing server owner")
    return key


def private(path):
    if not SERVER:
        return path
    if path == JOBS_ROOT:
        return JOBS_ROOT / current()
    return STORAGE_ROOT / "people" / current() / path.relative_to(STORAGE_ROOT)


def connect():
    db = sqlite3.connect(ROOT / "sessions.sqlite", timeout=5, isolation_level=None)
    db.execute(
        "CREATE TABLE IF NOT EXISTS visitors (digest TEXT PRIMARY KEY, uid TEXT UNIQUE, born REAL, seen REAL)"
    )
    return db


def identify(token, *, create=False, touch=False):
    now = time.time()
    digest = hashlib.sha256(token.encode()).hexdigest()
    with closing(connect()) as db:
        row = db.execute(
            "SELECT uid FROM visitors WHERE digest=? AND seen>? AND born>?",
            (digest, now - IDLE, now - LIFETIME),
        ).fetchone()
        if row:
            if touch:
                db.execute("UPDATE visitors SET seen=max(seen,?) WHERE digest=?", (now, digest))
            return row[0], None
        if not create:
            return None, None
        token = secrets.token_urlsafe(32)
        uid = secrets.token_hex(16)
        db.execute(
            "INSERT INTO visitors VALUES(?,?,?,?)",
            (hashlib.sha256(token.encode()).hexdigest(), uid, now, now),
        )
        return uid, token


def owners():
    with closing(connect()) as db:
        return dict(db.execute("SELECT uid, min(seen + ?, born + ?) FROM visitors", (IDLE, LIFETIME)))


def active(uid):
    now = time.time()
    with closing(connect()) as db:
        return (
            db.execute(
                "SELECT 1 FROM visitors WHERE uid=? AND seen>? AND born>?",
                (uid, now - IDLE, now - LIFETIME),
            ).fetchone()
            is not None
        )


def collect(expirations, busy):
    now = time.time()
    roots = (STORAGE_ROOT / "people", JOBS_ROOT, ROOT / "native")
    for key, expiry in expirations.items():
        if expiry + RETENTION >= now or key in busy or not re.fullmatch("[0-9a-f]{32}", key):
            continue
        for parent in roots:
            path = parent / key
            if path.exists() and path.resolve() == path and path.stat().st_mtime + RETENTION < now:
                shutil.rmtree(path)
        if not any((parent / key).exists() for parent in roots):
            with closing(connect()) as db:
                db.execute("DELETE FROM visitors WHERE uid=?", (key,))
