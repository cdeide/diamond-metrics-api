from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.reference_stats import AdjustedStatSource


class PitchingStatsBase(BaseModel):
    xfip: float | None = None
    fip_minus: float | None = None
    ra9_war: float | None = None
    rar: float | None = None
    shutdowns: int | None = None
    meltdowns: int | None = None
    pli: float | None = None
    inli: float | None = None
    gmli: float | None = None
    exli: float | None = None
    era_minus: float | None = None
    games_played: int | None = None
    games_started: int | None = None
    wins: int | None = None
    losses: int | None = None
    saves: int | None = None
    innings_pitched: float | None = None
    hits_allowed: int | None = None
    runs_allowed: int | None = None
    earned_runs: int | None = None
    walks: int | None = None
    strikeouts: int | None = None
    home_runs_allowed: int | None = None
    era: float | None = None
    whip: float | None = None
    era_plus: int | None = None
    fip: float | None = None
    war: float | None = None
    k_per_9: float | None = None
    bb_per_9: float | None = None
    k_bb_ratio: float | None = None
    babip: float | None = None


class PitchingStatsCreate(PitchingStatsBase):
    player_id: UUID
    season: int | None = Field(default=None, ge=1876, le=9999)


class PitchingStatsUpdate(PitchingStatsBase):
    pass


class PitchingStatsResponse(PitchingStatsBase):
    component_stat_source: AdjustedStatSource | None = None
    waa: float | None = None
    bwar: float | None = None
    adjusted_stat_source: AdjustedStatSource | None = None
    id: UUID
    player_id: UUID
    season: int | None = None
    source: str | None = None
    imported_at: datetime | None = None

    class Config:
        from_attributes = True
