"""Provider-neutral boundary. External IDs never serve as database keys."""

from datetime import date
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.batting_stats import BattingStatsBase
from app.schemas.pitching_stats import PitchingStatsBase


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TeamRecord(Record):
    external_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    city: str
    abbreviation: str = Field(min_length=1, max_length=5)
    league: str = Field(min_length=1)
    division: str = Field(min_length=1)
    logo_url: str | None = None


class FieldingSplit(Record):
    position: str = Field(min_length=1)
    team_external_id: str | None = None
    uzr: float | None = None


class PlayingTime(Record):
    games: int = Field(ge=0)
    opportunities: int = Field(ge=0)


class SeasonScope(Record):
    total: PlayingTime
    teams: dict[str, PlayingTime]
    actuals: dict[str, int]
    fielding_positions: list[str] = Field(default_factory=list)


class PlayerRecord(Record):
    batting_scope: SeasonScope | None = None
    pitching_scope: SeasonScope | None = None
    external_id: str = Field(min_length=1)
    team_external_id: str
    first_name: str = Field(min_length=1)
    last_name: str = Field(min_length=1)
    position: str = Field(min_length=1)
    jersey_number: int | None = None
    height_inches: int | None = Field(default=None, gt=0)
    weight_lbs: int | None = Field(default=None, gt=0)
    birth_date: date | None = None
    bats: str | None = Field(default=None, pattern="^[RLS]$")
    throws: str | None = Field(default=None, pattern="^[RLS]$")
    photo_url: str | None = None
    batting: BattingStatsBase | None = None
    pitching: PitchingStatsBase | None = None
    fielding: list[FieldingSplit] = Field(default_factory=list)


class Dataset(Record):
    provider: str = Field(min_length=1)
    season: int = Field(ge=1876, le=9999)
    teams: list[TeamRecord]
    players: list[PlayerRecord]
    roster_team_ids: set[str]

    @model_validator(mode="after")
    def validate_coverage(self):
        team_ids = {t.external_id for t in self.teams}
        if not team_ids or len(team_ids) != len(self.teams):
            raise ValueError("Missing or duplicate teams")
        if len({t.abbreviation for t in self.teams}) != len(self.teams):
            raise ValueError("Duplicate team abbreviations")
        if self.roster_team_ids != team_ids:
            raise ValueError("Incomplete roster coverage")
        if len({p.external_id for p in self.players}) != len(self.players):
            raise ValueError("Duplicate player/ambiguous roster membership")
        if any(p.team_external_id not in team_ids for p in self.players):
            raise ValueError("Unknown player team reference")
        return self


class DataProvider(Protocol):
    name: str

    def fetch(self, season: int) -> Dataset: ...
