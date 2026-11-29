from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class PlayerBase(BaseModel):
    first_name: str
    last_name: str
    position: str
    jersey_number: int | None = None
    team_id: UUID
    photo_url: str | None = None
    height_inches: int | None = Field(default=None, gt=0)
    weight_lbs: int | None = Field(default=None, gt=0)
    birth_date: date | None = None
    bats: Literal["R", "L", "S"] | None = None
    throws: Literal["R", "L", "S"] | None = None


class PlayerCreate(PlayerBase):
    pass


class PlayerResponse(PlayerBase):
    id: UUID
    mlb_id: int | None = None
    is_current_roster: bool = True

    class Config:
        from_attributes = True


class PlayerCard(BaseModel):
    id: UUID
    name: str
    position: str
    team: str
    photo_url: str | None


class PlayerRecommendations(BaseModel):
    team: list[PlayerCard]
    league: list[PlayerCard]
