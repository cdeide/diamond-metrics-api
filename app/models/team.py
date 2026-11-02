import uuid

from sqlalchemy import Column, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.database import Base


class Team(Base):
    __tablename__ = "teams"

    # ATTRIBUTES
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    name = Column(String, nullable=False)
    city = Column(String, nullable=False)
    abbreviation = Column(String(5), nullable=False, unique=True)
    league = Column(String, nullable=False)
    division = Column(String, nullable=False)
    mlb_id = Column(Integer, nullable=True, unique=True)
    logo_url = Column(String, nullable=True)

    # RELATIONSHIPS
    players = relationship("Player", back_populates="team")
    home_games = relationship("Game", foreign_keys="Game.home_team_id", back_populates="home_team")
    away_games = relationship("Game", foreign_keys="Game.away_team_id", back_populates="away_team")
