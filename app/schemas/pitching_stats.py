from pydantic import BaseModel
from uuid import UUID

class PitchingStatsBase(BaseModel):
    games_played: int = 0
    games_started: int = 0
    wins: int = 0
    losses: int = 0
    saves: int = 0
    innings_pitched: float = 0.0
    hits_allowed: int = 0
    runs_allowed: int = 0
    earned_runs: int = 0
    walks: int = 0
    strikeouts: int = 0
    home_runs_allowed: int = 0
    era: float = 0.0
    whip: float = 0.0
    era_plus: int = 100
    fip: float = 0.0
    war: float = 0.0
    k_per_9: float = 0.0
    bb_per_9: float = 0.0
    k_bb_ratio: float = 0.0
    babip: float = 0.0

class PitchingStatsCreate(PitchingStatsBase):
    player_id: UUID

class PitchingStatsUpdate(PitchingStatsBase):
    pass

class PitchingStatsResponse(PitchingStatsBase):
    id: UUID
    player_id: UUID

    class Config:
        from_attributes = True