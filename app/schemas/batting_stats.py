from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class BattingStatsBase(BaseModel):
    games_played: int | None = None
    at_bats: int | None = None
    runs: int | None = None
    hits: int | None = None
    doubles: int | None = None
    triples: int | None = None
    home_runs: int | None = None
    rbi: int | None = None
    stolen_bases: int | None = None
    caught_stealing: int | None = None
    walks: int | None = None
    strikeouts: int | None = None
    batting_average: float | None = None
    on_base_percentage: float | None = None
    slugging_percentage: float | None = None
    ops: float | None = None
    ops_plus: int | None = None
    wrc_plus: int | None = None
    war: float | None = None
    babip: float | None = None
    iso: float | None = None
    woba: float | None = None


class BattingStatsCreate(BattingStatsBase):
    player_id: UUID
    season: int | None = Field(default=None, ge=1876, le=9999)


class BattingStatsUpdate(BattingStatsBase):
    pass


class BattingStatsResponse(BattingStatsBase):
    id: UUID
    player_id: UUID
    season: int | None = None
    source: str | None = None
    imported_at: datetime | None = None

    class Config:
        from_attributes = True
