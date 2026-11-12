"""Transaction locks serialize shared limits without storing raw identifiers."""

import hashlib
import math
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.auth import AuthThrottle


def lock_windows(db: Session, windows: list[tuple[str, str, int, int]]) -> list[AuthThrottle]:
    now = datetime.now(timezone.utc)
    rows = []
    keyed = sorted(
        (hashlib.sha256(f"{kind}:{value}".encode()).hexdigest(), limit, seconds)
        for kind, value, limit, seconds in windows
    )
    for key, limit, seconds in keyed:
        db.execute(
            text("SELECT pg_advisory_xact_lock(:key)"),
            {"key": int.from_bytes(bytes.fromhex(key)[:8], "big", signed=True)},
        )
        row = db.get(AuthThrottle, key)
        if row is None:
            row = AuthThrottle(key=key, window_start=now, attempts=0)
            db.add(row)
        if row.window_start + timedelta(seconds=seconds) <= now:
            row.window_start = now
            row.attempts = 0
        if row.attempts >= limit:
            retry = max(
                1, math.ceil((row.window_start + timedelta(seconds=seconds) - now).total_seconds())
            )
            db.rollback()
            raise HTTPException(
                429,
                "Too many attempts. Please try again later.",
                headers={"Retry-After": str(retry)},
            )
        rows.append(row)
    return rows


def increment_attempts(rows: list[AuthThrottle]):
    """Count work within the caller's transaction, retaining its advisory locks."""
    for row in rows:
        row.attempts += 1


def record_attempts(db: Session, rows: list[AuthThrottle]):
    increment_attempts(rows)
    db.commit()
