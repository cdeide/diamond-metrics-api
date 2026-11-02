from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class GameTeamResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    city: str
    abbreviation: str
    logo_url: str | None


class GameResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    mlb_id: int
    game_date: date
    season: int
    game_type: str
    start_time: datetime
    start_time_tbd: bool
    game_number: int
    doubleheader: str
    venue_name: str | None
    status: str
    provider_status: str
    home_team: GameTeamResponse
    away_team: GameTeamResponse
    home_score: int | None
    away_score: int | None
    inning: int | None
    scheduled_innings: int
    inning_half: str | None
    outs: int | None
    first_occupied: bool | None
    second_occupied: bool | None
    third_occupied: bool | None
    synced_at: datetime


class GameSlateResponse(BaseModel):
    date: date
    last_synced_at: datetime | None
    freshness: str
    games: list[GameResponse]
