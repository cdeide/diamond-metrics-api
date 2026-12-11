from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import get_db
from app.models import BattingStats, HitterPitch, SeasonSnapshot

router = APIRouter(prefix="/batting-stats", tags=["batting stats"])
Season = Annotated[int | None, Query(ge=1876, le=9999)]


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
