from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import get_current_active_user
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
def get_all_pitching_stats(db: Session = Depends(get_db)):
    return db.query(PitchingStats).filter(PitchingStats.season == settings.active_season).all()


@router.get("/player/{player_id}", response_model=PitchingStatsResponse)
def get_pitching_stats_by_player(player_id: UUID, db: Session = Depends(get_db)):
    stats = (
        db.query(PitchingStats)
        .filter(
            PitchingStats.player_id == player_id, PitchingStats.season == settings.active_season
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
    current_user: User = Depends(get_current_active_user),
):
    # Check if stats already exist for this player
    existing = db.query(PitchingStats).filter(PitchingStats.player_id == stats.player_id).first()
    if existing:
        raise HTTPException(status_code=400, detail="Pitching stats already exist for this player")

    db_stats = PitchingStats(**stats.model_dump())
    if db_stats.season is None:
        db_stats.season = settings.active_season
    db.add(db_stats)
    db.commit()
    db.refresh(db_stats)
    return db_stats


@router.put("/{stats_id}", response_model=PitchingStatsResponse)
def update_pitching_stats(
    stats_id: UUID,
    stats: PitchingStatsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    db_stats = db.query(PitchingStats).filter(PitchingStats.id == stats_id).first()
    if not db_stats:
        raise HTTPException(status_code=404, detail="Pitching stats not found")

    for key, value in stats.model_dump(exclude_unset=True).items():
        setattr(db_stats, key, value)

    # Manual edits must not retain an upstream freshness/source claim.
    db_stats.source = None
    db_stats.imported_at = None

    db.commit()
    db.refresh(db_stats)
    return db_stats
