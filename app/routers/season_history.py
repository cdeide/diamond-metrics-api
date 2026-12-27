from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import get_db
from app.ingestion.mlb import BATTING, number
from app.models import BattingStats, HitterPitch, SeasonSnapshot
from app.schemas import BattingSeasonResponse, BattingStatsResponse

router = APIRouter(prefix="/batting-stats", tags=["batting stats"])
Season = Annotated[int | None, Query(ge=1876, le=9999)]


def _snapshot_matches_line(line, season, current_counts, team_ids, snapshot_team_ids):
    if not season or line.source != "mlb":
        return False
    # Compare the persisted whole-season counts, not rounded rates or gated stats.
    for field in (
        "games_played",
        "at_bats",
        "runs",
        "hits",
        "doubles",
        "triples",
        "home_runs",
        "rbi",
        "stolen_bases",
        "caught_stealing",
        "walks",
        "strikeouts",
    ):
        if getattr(line, field) != number(season.get(BATTING[field])):
            return False
    if any(
        value is not None and value != number(season.get(key))
        for key, value in current_counts.items()
    ):
        return False
    return not team_ids or set(map(int, team_ids)) == set(map(int, snapshot_team_ids))


def _batting_season(line, snapshot, manifest):
    # Keep publisher gating on the same ORM properties as the single-season read.
    record = snapshot if snapshot and manifest else {}
    season = record.get("mlb", {}).get("season", {})
    scope = line.mlb_scope or {}
    counts = scope.get("actuals", {})
    current_counts = {
        "plateAppearances": scope.get("total", {}).get("opportunities"),
        "totalBases": counts.get("totalBases"),
        "hitByPitch": counts.get("hitByPitch"),
    }
    team_ids = list(scope.get("teams", {}))
    snapshot_team_ids = record.get("mlb_season_team_ids") or []
    # Refreshes can retain the frozen bundle while replacing the cumulative line.
    # Use its extra counts only when the available current totals agree.
    if not _snapshot_matches_line(line, season, current_counts, team_ids, snapshot_team_ids):
        record, season, snapshot_team_ids = {}, {}, []

    def current_count(key):
        value = current_counts[key]
        return value if value is not None else season.get(key)

    return BattingSeasonResponse(
        **BattingStatsResponse.model_validate(line).model_dump(),
        mlb_season_team_ids=team_ids or snapshot_team_ids,
        snapshot_date=manifest.get("snapshot_date") if record else None,
        plate_appearances=current_count("plateAppearances"),
        total_bases=current_count("totalBases"),
        intentional_walks=season.get("intentionalWalks"),
        hit_by_pitch=current_count("hitByPitch"),
        sacrifice_flies=season.get("sacFlies"),
        sacrifice_bunts=season.get("sacBunts"),
        grounded_into_double_play=season.get("groundIntoDoublePlay"),
    )


@router.get("/player/{player_id}/history", response_model=list[BattingSeasonResponse])
def get_batting_history(player_id: UUID, db: Session = Depends(get_db)):
    rows = (
        db.query(BattingStats, BattingStats.snapshot_record, SeasonSnapshot.manifest)
        .outerjoin(SeasonSnapshot, SeasonSnapshot.season == BattingStats.season)
        .filter(BattingStats.player_id == player_id, BattingStats.season.is_not(None))
        .order_by(BattingStats.season.desc())
    )
    return [_batting_season(line, snapshot, manifest) for line, snapshot, manifest in rows]


@router.get("/player/{player_id}/snapshot")
def get_offensive_snapshot(player_id: UUID, season: Season = None, db: Session = Depends(get_db)):
    row = (
        db.query(BattingStats.snapshot_record, SeasonSnapshot.manifest)
        .join(SeasonSnapshot, SeasonSnapshot.season == BattingStats.season)
        .filter(
            BattingStats.player_id == player_id,
            BattingStats.season == (season or settings.active_season),
        )
        .one_or_none()
    )
    if row is None or row.snapshot_record is None:
        raise HTTPException(404, "Offensive snapshot not found for this season")
    record = dict(row.snapshot_record)
    if not settings.reference_stats_enabled:
        record.pop("baseball_reference", None)
    return {
        "player_id": player_id,
        "season": row.manifest["season"],
        "snapshot_date": row.manifest["snapshot_date"],
        "stats": record,
    }


@router.get("/player/{player_id}/pitches")
def get_hitter_pitches(player_id: UUID, season: Season = None, db: Session = Depends(get_db)):
    rows = (
        db.query(HitterPitch.data)
        .join(BattingStats, BattingStats.id == HitterPitch.batting_stats_id)
        .filter(
            BattingStats.player_id == player_id,
            BattingStats.season == (season or settings.active_season),
        )
    )
    return sorted(
        (row.data for row in rows),
        key=lambda p: (p["date"], p["mlb_game_id"], p["at_bat_number"], p["pitch_number"]),
    )
