from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from uuid import UUID
from app.database import get_db
from app.models.batting_stats import BattingStats
from app.models.user import User
from app.schemas.batting_stats import BattingStatsCreate, BattingStatsUpdate, BattingStatsResponse
from app.core.dependencies import get_current_active_user
from app.core.config import settings

router = APIRouter(prefix="/batting-stats", tags=["batting stats"])


@router.get("/", response_model=list[BattingStatsResponse])
def get_all_batting_stats(db: Session = Depends(get_db)):
    return db.query(BattingStats).filter(BattingStats.season == settings.active_season).all()


@router.get("/player/{player_id}", response_model=BattingStatsResponse)
def get_batting_stats_by_player(player_id: UUID, db: Session = Depends(get_db)):
    stats = db.query(BattingStats).filter(
        BattingStats.player_id == player_id, BattingStats.season == settings.active_season
    ).first()
    if not stats:
        raise HTTPException(status_code=404, detail="Batting stats not found for this player")
    return stats


@router.post("/", response_model=BattingStatsResponse)
def create_batting_stats(
        stats: BattingStatsCreate,
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_active_user)
):
    # Check if stats already exist for this player
    existing = db.query(BattingStats).filter(BattingStats.player_id == stats.player_id).first()
    if existing:
        raise HTTPException(status_code=400, detail="Batting stats already exist for this player")

    db_stats = BattingStats(**stats.model_dump())
    if db_stats.season is None:
        db_stats.season = settings.active_season
    db.add(db_stats)
    db.commit()
    db.refresh(db_stats)
    return db_stats


@router.put("/{stats_id}", response_model=BattingStatsResponse)
def update_batting_stats(
        stats_id: UUID,
        stats: BattingStatsUpdate,
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_active_user)
):
    db_stats = db.query(BattingStats).filter(BattingStats.id == stats_id).first()
    if not db_stats:
        raise HTTPException(status_code=404, detail="Batting stats not found")

    for key, value in stats.model_dump(exclude_unset=True).items():
        setattr(db_stats, key, value)

    # Manual edits must not retain an upstream freshness/source claim.
    db_stats.source = None
    db_stats.imported_at = None

    db.commit()
    db.refresh(db_stats)
    return db_stats
