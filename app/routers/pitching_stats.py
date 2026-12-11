from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import get_current_admin
from app.database import get_db
from app.models.pitching_stats import PitchingStats
from app.models.user import User
from app.schemas.pitching_stats import (
    PitchingStatsCreate,
    PitchingStatsResponse,
    PitchingStatsUpdate,
)

router = APIRouter(prefix="/pitching-stats", tags=["pitching stats"])


@router.get("/", response_model=list[PitchingStatsResponse])
def get_all_pitching_stats(
    db: Session = Depends(get_db), season: Annotated[int | None, Query(ge=1876, le=9999)] = None
):
    return (
        db.query(PitchingStats)
        .filter(PitchingStats.season == (season or settings.active_season))
        .all()
    )


@router.get("/player/{player_id}", response_model=PitchingStatsResponse)
def get_pitching_stats_by_player(
    player_id: UUID,
    db: Session = Depends(get_db),
    season: Annotated[int | None, Query(ge=1876, le=9999)] = None,
):
    stats = (
        db.query(PitchingStats)
        .filter(
            PitchingStats.player_id == player_id,
            PitchingStats.season == (season or settings.active_season),
        )
        .first()
    )
    if not stats:
        raise HTTPException(status_code=404, detail="Pitching stats not found for this player")
    return stats


@router.post("/", response_model=PitchingStatsResponse)
def create_pitching_stats(
    stats: PitchingStatsCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    db_stats = PitchingStats(**stats.model_dump())
    db_stats.season = stats.season or settings.active_season
    db.add(db_stats)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if error.orig.diag.constraint_name == "uq_pitching_stats_player_season":
            raise HTTPException(400, "Pitching stats already exist for this player") from error
        raise
    db.refresh(db_stats)
    return db_stats


@router.put("/{stats_id}", response_model=PitchingStatsResponse)
def update_pitching_stats(
    stats_id: UUID,
    stats: PitchingStatsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    db_stats = (
        db.query(PitchingStats)
        .filter(PitchingStats.id == stats_id)
        .with_for_update(of=PitchingStats)
        .first()
    )
    if not db_stats:
        raise HTTPException(status_code=404, detail="Pitching stats not found")

    changes = stats.model_dump(exclude_unset=True)
    changed_inputs = changes.keys() & {
        "games_played",
        "innings_pitched",
        "earned_runs",
    }
    if changed_inputs:
        db_stats.clear_components()
    if "era_plus" in changes:
        db_stats.clear_reference()
    elif db_stats.reference_release_id and changed_inputs:
        db_stats.era_plus = None
        db_stats.clear_reference()
    db_stats.mlb_scope = None
    for key, value in changes.items():
        setattr(db_stats, key, value)

    # Manual edits must not retain an upstream freshness/source claim.
    db_stats.source = None
    db_stats.imported_at = None

    db.commit()
    db.refresh(db_stats)
    return db_stats
