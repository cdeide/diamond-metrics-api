from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import get_db
from app.models import FieldingStats
from app.schemas import FieldingStatsResponse

router = APIRouter(prefix="/fielding-stats", tags=["fielding stats"])


@router.get("/player/{player_id}", response_model=list[FieldingStatsResponse])
def get_fielding_stats_by_player(
    player_id: UUID,
    db: Session = Depends(get_db),
    season: Annotated[int | None, Query(ge=1876, le=9999)] = None,
):
    return (
        db.query(FieldingStats)
        .filter_by(player_id=player_id, season=season or settings.active_season)
        .order_by(FieldingStats.position, FieldingStats.team_id.nullsfirst())
        .all()
    )
