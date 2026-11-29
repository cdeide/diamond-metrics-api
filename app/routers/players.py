from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_admin
from app.database import get_db
from app.models.player import Player
from app.models.user import User
from app.schemas.player import PlayerCard, PlayerCreate, PlayerRecommendations, PlayerResponse
from app.search import player_picker

router = APIRouter(prefix="/players", tags=["players"])


@router.get("/", response_model=list[PlayerResponse])
def get_players(db: Session = Depends(get_db)):
    return db.query(Player).all()


@router.get("/recommendations", response_model=PlayerRecommendations)
def recommendations(team_id: UUID | None = None, db: Session = Depends(get_db)):
    return player_picker.recommendations(db, team_id)


@router.get("/search", response_model=list[PlayerCard])
def search_players(q: str = Query(min_length=1, max_length=120), db: Session = Depends(get_db)):
    return player_picker.search_players(db, q)


@router.get("/{player_id}", response_model=PlayerResponse)
def get_player(player_id: UUID, db: Session = Depends(get_db)):
    player = db.query(Player).filter(Player.id == player_id).first()
    if not player:
        raise HTTPException(status_code=404, detail="Player not found")
    return player


@router.post("/", response_model=PlayerResponse)
def create_player(
    player: PlayerCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    db_player = Player(**player.model_dump())
    db.add(db_player)
    db.commit()
    db.refresh(db_player)
    return db_player
