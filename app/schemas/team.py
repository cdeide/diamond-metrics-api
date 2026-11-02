from pydantic import BaseModel
from uuid import UUID
from app.schemas.player import PlayerResponse
from app.schemas.batting_stats import BattingStatsResponse
from app.schemas.pitching_stats import PitchingStatsResponse


class RosterPlayerResponse(PlayerResponse):
    batting_stats: BattingStatsResponse | None = None
    pitching_stats: PitchingStatsResponse | None = None

class TeamBase(BaseModel):
    name: str
    city: str
    abbreviation: str
    league: str
    division: str

class TeamCreate(TeamBase):
    pass

class TeamResponse(TeamBase):
    id: UUID
    mlb_id: int | None = None
    logo_url: str | None = None

    class Config:
        from_attributes = True
