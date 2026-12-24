from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import get_db
from app.models import BattingStats, HitterPitch, SeasonSnapshot
from app.schemas import BattingSeasonResponse, BattingStatsResponse

router = APIRouter(prefix="/batting-stats", tags=["batting stats"])
Season = Annotated[int | None, Query(ge=1876, le=9999)]


def _batting_season(line, snapshot, manifest):
    # Keep publisher gating on the same ORM properties as the single-season read.
    # A frozen snapshot may contain older or unpublished supplemental values.
    record = snapshot if snapshot and manifest else {}
    season = record.get("mlb", {}).get("season", {})
    scope = line.mlb_scope or {}
    counts = scope.get("actuals", {})
    return BattingSeasonResponse(
        **BattingStatsResponse.model_validate(line).model_dump(),
        mlb_season_team_ids=record.get("mlb_season_team_ids") or list(scope.get("teams", {})),
        snapshot_date=manifest.get("snapshot_date") if record else None,
        plate_appearances=season.get(
            "plateAppearances", scope.get("total", {}).get("opportunities")
        ),
        total_bases=season.get("totalBases", counts.get("totalBases")),
        intentional_walks=season.get("intentionalWalks"),
        hit_by_pitch=season.get("hitByPitch", counts.get("hitByPitch")),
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
