import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.throttle import increment_attempts, lock_windows, record_attempts
from app.core.config import settings
from app.core.security import create_access_token, get_password_hash, password_hash
from app.models.auth import AuthSession, RefreshToken
from app.models.player import Player
from app.models.team import Team
from app.models.user import User, UserFavoritePlayer
from app.schemas.user import UserCreate

DUMMY_HASH = get_password_hash("dummy verification password, never an account")


def unauthorized():
    return HTTPException(
        401, "Invalid credentials or session", headers={"WWW-Authenticate": "Bearer"}
    )


def validate_team(db: Session, team_id: UUID | None):
    if team_id is not None and db.get(Team, team_id) is None:
        raise HTTPException(422, "Favorite team does not exist")


def register(db: Session, data: UserCreate, ip: str) -> User:
    windows = lock_windows(db, [("register-ip", ip, settings.auth_register_ip_limit, 3600)])
    record_attempts(db, windows)
    validate_team(db, data.favorite_team_id)
    player_ids = {pick.player_id for pick in data.favorite_players}
    if player_ids:
        known_ids = db.scalars(
            select(Player.id)
            .where(Player.id.in_(player_ids))
            .with_for_update(read=True, key_share=True)
        )
        if set(known_ids) != player_ids:
            raise HTTPException(
                422, "A favorite player no longer exists. Review your player picks."
            )
    user = User(
        favorite_players=[
            UserFavoritePlayer(**pick.model_dump()) for pick in data.favorite_players
        ],
        email=str(data.email).lower(),
        username=data.username,
        hashed_password=get_password_hash(data.password),
        favorite_team_id=data.favorite_team_id,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(400, "Email or username already registered") from None
    db.refresh(user)
    return user


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_tokens(db: Session, session: AuthSession) -> dict:
    raw = secrets.token_urlsafe(48)
    db.add(
        RefreshToken(
            token_hash=token_hash(raw), session_id=session.id, created_at=datetime.now(timezone.utc)
        )
    )
    return {
        "access_token": create_access_token({"sub": str(session.user_id), "sid": str(session.id)}),
        "refresh_token": raw,
        "token_type": "bearer",
        "expires_in": settings.auth_access_minutes * 60,
        "session_expires_at": session.expires_at,
    }


def login(db: Session, identifier: str, password: str, ip: str, client_type: str) -> dict:
    identifier = identifier.strip().lower()
    windows = lock_windows(
        db,
        [
            ("login-id", identifier, settings.auth_login_identifier_limit, 900),
            ("login-ip", ip, settings.auth_login_ip_limit, 900),
        ],
    )
    users = db.scalars(
        select(User)
        .where(
            or_(
                func.lower(func.btrim(User.username)) == identifier,
                func.lower(func.btrim(User.email)) == identifier,
            )
        )
        .limit(2)
    ).all()
    user = users[0] if len(users) == 1 else None
    try:
        valid, updated_hash = password_hash.verify_and_update(
            password, user.hashed_password if user else DUMMY_HASH
        )
    except (ValueError, TypeError):
        valid, updated_hash = False, None
    if not user or not valid or not user.is_active:
        record_attempts(db, windows)
        raise unauthorized()
    issuance_windows = lock_windows(
        db, [("login-account", str(user.id), settings.auth_login_account_limit, 3600)]
    )
    increment_attempts(windows + issuance_windows)
    if updated_hash:
        user.hashed_password = updated_hash
    now = datetime.now(timezone.utc)
    session = AuthSession(
        user_id=user.id,
        client_type=client_type,
        created_at=now,
        expires_at=now + timedelta(days=settings.auth_session_days),
    )
    db.add(session)
    db.flush()
    result = issue_tokens(db, session)
    db.commit()
    return result


def locked_refresh_session(db: Session, raw: str, client_type: str):
    session_id = db.scalar(
        select(RefreshToken.session_id).where(RefreshToken.token_hash == token_hash(raw))
    )
    if session_id is None:
        return None, None
    session = db.scalar(select(AuthSession).where(AuthSession.id == session_id).with_for_update())
    if not session or session.client_type != client_type:
        return None, None
    token = db.get(RefreshToken, token_hash(raw), populate_existing=True)
    return session, token


def refresh(db: Session, raw: str, client_type: str, ip: str) -> dict:
    session, token = locked_refresh_session(db, raw, client_type)
    now = datetime.now(timezone.utc)
    if session is None or session.revoked_at or session.expires_at <= now:
        db.rollback()
        raise unauthorized()
    user = db.get(User, session.user_id)
    if token.consumed_at or not user or not user.is_active:
        session.revoked_at = now
        db.commit()
        raise unauthorized()
    windows = lock_windows(
        db,
        [
            ("refresh-account", str(user.id), settings.auth_refresh_account_limit, 3600),
            ("refresh-session", str(session.id), settings.auth_refresh_session_limit, 3600),
            ("refresh-ip", ip, settings.auth_refresh_ip_limit, 3600),
        ],
    )
    increment_attempts(windows)
    token.consumed_at = now
    result = issue_tokens(db, session)
    db.commit()
    return result


def logout(db: Session, raw: str, client_type: str):
    session, _ = locked_refresh_session(db, raw, client_type)
    if session and not session.revoked_at:
        session.revoked_at = datetime.now(timezone.utc)
    db.commit()


def update_preferences(db: Session, user: User, team_id: UUID | None) -> User:
    validate_team(db, team_id)
    user.favorite_team_id = team_id
    db.commit()
    db.refresh(user)
    return user
