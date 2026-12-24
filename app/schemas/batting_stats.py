from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.reference_stats import AdjustedStatSource


class BattingStatsBase(BaseModel):
    wraa: float | None = None
    wrc: float | None = None
    wrc_plus_unrounded: float | None = None
    rar: float | None = None
    batting_runs: float | None = None
    fielding_runs: float | None = None
    baserunning_runs: float | None = None
    positional_adjustment: float | None = None
    league_adjustment: float | None = None
    replacement_runs: float | None = None
    speed_score: float | None = None
    ubr: float | None = None
    wgdp: float | None = None
    wsb: float | None = None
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
    component_stat_source: AdjustedStatSource | None = None
    waa: float | None = None
    bwar: float | None = None
    outfield_arm_runs: int | None = None
    catcher_runs: int | None = None
    good_play_runs: int | None = None
    adjusted_stat_source: AdjustedStatSource | None = None
    id: UUID
    player_id: UUID
    season: int | None = None
    source: str | None = None
    imported_at: datetime | None = None

    class Config:
        from_attributes = True


class BattingSeasonResponse(BattingStatsResponse):
    season: int
    mlb_season_team_ids: list[int]
    snapshot_date: date | None
    plate_appearances: int | None
    total_bases: int | None
    intentional_walks: int | None
    hit_by_pitch: int | None
    sacrifice_flies: int | None
    sacrifice_bunts: int | None
    grounded_into_double_play: int | None
