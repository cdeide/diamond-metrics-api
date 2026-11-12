from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.auth import service
from app.core.config import settings
from app.core.dependencies import get_current_active_user
from app.database import get_db
from app.models.user import User
from app.schemas.user import (
    BrowserToken,
    RefreshRequest,
    Token,
    UserCreate,
    UserPreferences,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])
COOKIE_NAME = "dm_refresh"
COOKIE_PATH = "/auth/browser"


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def browser_guard(request: Request):
    if (
        request.headers.get("origin") not in settings.auth_browser_origins
        or request.headers.get("x-diamond-csrf") != "1"
    ):
        raise HTTPException(403, "Browser origin or CSRF header rejected")


def no_store(response: Response):
    response.headers["Cache-Control"] = "no-store"


def browser_tokens(response: Response, tokens: dict):
    no_store(response)
    response.set_cookie(
        COOKIE_NAME,
        tokens["refresh_token"],
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="lax",
        path=COOKIE_PATH,
        max_age=max(
            0, int((tokens["session_expires_at"] - datetime.now(timezone.utc)).total_seconds())
        ),
    )
    return tokens


@router.post("/register", response_model=UserResponse)
def register(user: UserCreate, request: Request, db: Session = Depends(get_db)):
    return service.register(db, user, client_ip(request))


@router.post("/login", response_model=Token)
def login(
    request: Request,
    response: Response,
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    no_store(response)
    return service.login(db, form.username, form.password, client_ip(request), "native")


@router.post("/refresh", response_model=Token)
def refresh(
    body: RefreshRequest, request: Request, response: Response, db: Session = Depends(get_db)
):
    no_store(response)
    return service.refresh(db, body.refresh_token, "native", client_ip(request))


@router.post("/logout", status_code=204)
def logout(body: RefreshRequest, db: Session = Depends(get_db)):
    service.logout(db, body.refresh_token, "native")


@router.post("/browser/login", response_model=BrowserToken, dependencies=[Depends(browser_guard)])
def browser_login(
    request: Request,
    response: Response,
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    old = request.cookies.get(COOKIE_NAME)
    tokens = service.login(db, form.username, form.password, client_ip(request), "browser")
    if old:
        service.logout(db, old, "browser")
    return browser_tokens(response, tokens)


@router.post("/browser/refresh", response_model=BrowserToken, dependencies=[Depends(browser_guard)])
def browser_refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    return browser_tokens(
        response,
        service.refresh(db, request.cookies.get(COOKIE_NAME, ""), "browser", client_ip(request)),
    )


@router.post("/browser/logout", status_code=204, dependencies=[Depends(browser_guard)])
def browser_logout(request: Request, response: Response, db: Session = Depends(get_db)):
    service.logout(db, request.cookies.get(COOKIE_NAME, ""), "browser")
    response.delete_cookie(
        COOKIE_NAME,
        path=COOKIE_PATH,
        secure=settings.auth_cookie_secure,
        httponly=True,
        samesite="lax",
    )
    no_store(response)


@router.get("/me", response_model=UserResponse)
def me(current_user: User = Depends(get_current_active_user)):
    return current_user


@router.patch("/me/preferences", response_model=UserResponse)
def preferences(
    body: UserPreferences,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    return service.update_preferences(db, current_user, body.favorite_team_id)
