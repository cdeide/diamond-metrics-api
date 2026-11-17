"""Explicit operator commands for account permissions and expired auth data."""

import argparse
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import delete, func, select

from app.database import SessionLocal
from app.models import AuthSession, AuthThrottle, User


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("set-admin", help="Preview or change one existing user's role")
    admin.add_argument("user_id", type=UUID)
    admin.add_argument("--enabled", action=argparse.BooleanOptionalAction, required=True)
    admin.add_argument("--apply", action="store_true")
    cleanup = commands.add_parser(
        "cleanup", help="Preview or remove expired sessions/throttle windows"
    )
    cleanup.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with SessionLocal() as db:
        if args.command == "set-admin":
            user = db.get(User, args.user_id)
            if user is None:
                parser.error("User ID does not exist")
            print(f"User {user.id}: is_admin {user.is_admin} -> {args.enabled}")
            if args.apply:
                user.is_admin = args.enabled
        else:
            now = datetime.now(timezone.utc)
            filters = [
                (AuthSession, AuthSession.expires_at <= now),
                (AuthThrottle, AuthThrottle.window_start < now - timedelta(hours=1)),
            ]
            for model, condition in filters:
                count = db.scalar(select(func.count()).select_from(model).where(condition))
                print(f"{model.__tablename__}: {count} expired rows")
                if args.apply:
                    db.execute(delete(model).where(condition))
        if args.apply:
            db.commit()
            print("Applied")
        else:
            print("Preview only; add --apply to write changes")


if __name__ == "__main__":
    main()
