from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.dependencies import get_current_admin
from app.database import get_db
from app.models.batting_stats import BattingStats
from app.models.pitching_stats import PitchingStats
from app.models.player import Player
from app.models.team import Team
from app.models.user import User
from app.schemas.team import RosterPlayerResponse, TeamCreate, TeamResponse

router = APIRouter(prefix="/teams", tags=["teams"])


@router.get("/", response_model=list[TeamResponse])
def get_teams(db: Session = Depends(get_db)):
    return db.query(Team).all()


@router.get("/{team_id}", response_model=TeamResponse)
def get_team(team_id: UUID, db: Session = Depends(get_db)):
    team = db.query(Team).filter(Team.id == team_id).first()
    if not team:
        raise HTTPException(status_code=404, detail="Team not found")
    return team


@router.post("/", response_model=TeamResponse)
def create_team(
    team: TeamCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    db_team = Team(**team.model_dump())
    db.add(db_team)
    db.commit()
    db.refresh(db_team)
    return db_team


@router.get("/{team_id}/roster", response_model=list[RosterPlayerResponse])
def get_team_roster(team_id: UUID, db: Session = Depends(get_db)):
    if not db.query(Team).filter(Team.id == team_id).first():
        raise HTTPException(status_code=404, detail="Team not found")
    return (
        db.query(Player)
        .options(
            selectinload(
                Player.batting_seasons.and_(BattingStats.season == settings.active_season)
            ),
            selectinload(
                Player.pitching_seasons.and_(PitchingStats.season == settings.active_season)
            ),
        )
        .populate_existing()
        .filter(Player.team_id == team_id, Player.is_current_roster.is_(True))
        .order_by(Player.last_name, Player.first_name, Player.id)
        .all()
    )
