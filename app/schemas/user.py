from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class UserBase(BaseModel):
    email: EmailStr
    username: str


class FavoritePlayerPick(BaseModel):
    model_config = ConfigDict(extra="forbid")
    player_id: UUID
    source: Literal["team", "league", "search"]


class UserCreate(UserBase):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=30, pattern=r"^[a-zA-Z0-9_.]+$")
    password: str = Field(min_length=15, max_length=128)
    favorite_team_id: UUID | None = None

    favorite_players: list[FavoritePlayerPick] = Field(default_factory=list)

    @field_validator("favorite_players")
    @classmethod
    def unique_picks(cls, picks):
        if len({pick.player_id for pick in picks}) != len(picks):
            raise ValueError("Each favorite player must appear once")
        return picks

    @field_validator("username", "email", mode="before")
    @classmethod
    def normalize_identity(cls, value):
        return value.strip().lower() if isinstance(value, str) else value


class UserResponse(UserBase):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    favorite_player_ids: list[UUID]
    is_active: bool
    favorite_team_id: UUID | None = None


class UserPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    favorite_team_id: UUID | None


class BrowserToken(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    session_expires_at: datetime


class Token(BrowserToken):
    refresh_token: str


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=256)


class TokenData(BaseModel):
    user_id: UUID
    session_id: UUID
