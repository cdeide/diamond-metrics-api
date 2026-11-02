from datetime import date as Date
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.ingestion.games import slate_today
from app.models import Game, GameSlateSync
from app.schemas.game import GameSlateResponse

router = APIRouter(prefix="/games", tags=["games"])


@router.get("", response_model=GameSlateResponse)
def get_games(date: Date | None = Query(default=None), db: Session = Depends(get_db)):
    game_date = date or slate_today()
    sync = db.get(GameSlateSync, game_date)
    last_synced = sync.synced_at if sync else None
    freshness = (
        "never_synced"
        if not sync
        else (
            "fresh"
            if (datetime.now(timezone.utc) - last_synced).total_seconds() <= 180
            else "stale"
        )
    )
    query = (
        db.query(Game)
        .options(joinedload(Game.home_team), joinedload(Game.away_team))
        .filter(Game.game_date == game_date)
    )
    if sync:
        query = query.filter(Game.synced_at == last_synced)
    games = query.order_by(
        case((Game.status == "live", 0), (Game.status == "scheduled", 1), else_=2),
        Game.start_time,
        Game.mlb_id,
    ).all()
    return {
        "date": game_date,
        "last_synced_at": last_synced,
        "freshness": freshness,
        "games": games,
    }
