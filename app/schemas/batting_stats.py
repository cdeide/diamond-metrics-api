from pydantic import BaseModel
from uuid import UUID

class BattingStatsBase(BaseModel):
    games_played: int = 0
    at_bats: int = 0
    runs: int = 0
    hits: int = 0
    doubles: int = 0
    triples: int = 0
    home_runs: int = 0
    rbi: int = 0
    stolen_bases: int = 0
    caught_stealing: int = 0
    walks: int = 0
    strikeouts: int = 0
    batting_average: float = 0.0
    on_base_percentage: float = 0.0
    slugging_percentage: float = 0.0
    ops: float = 0.0
    ops_plus: int = 100
    wrc_plus: int = 100
    war: float = 0.0
    babip: float = 0.0
    iso: float = 0.0
    woba: float = 0.0

class BattingStatsCreate(BattingStatsBase):
    player_id: UUID

class BattingStatsUpdate(BattingStatsBase):
    pass

class BattingStatsResponse(BattingStatsBase):
    id: UUID
    player_id: UUID

    class Config:
        from_attributes = True