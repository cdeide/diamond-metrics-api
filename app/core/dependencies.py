from datetime import datetime, timezone
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.auth.service import unauthorized
from app.core.config import settings
from app.database import get_db
from app.models.auth import AuthSession
from app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    try:
        claims = jwt.decode(
            token,
            settings.secret_key,
            algorithms=["HS256"],
            options={"require_exp": True, "require_iat": True, "require_sub": True},
        )
        if claims.get("type") != "access":
            raise ValueError("Wrong token type")
        user_id, session_id = UUID(claims["sub"]), UUID(claims["sid"])
    except (JWTError, ValueError, KeyError, TypeError):
        raise unauthorized() from None
    session = db.get(AuthSession, session_id)
    if (
        not session
        or session.user_id != user_id
        or session.revoked_at
        or session.expires_at <= datetime.now(timezone.utc)
    ):
        raise unauthorized()
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized()
    return user


def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    return current_user


def get_current_admin(current_user: User = Depends(get_current_active_user)) -> User:
    if not current_user.is_admin:
        raise HTTPException(403, "Administrator access required")
    return current_user
