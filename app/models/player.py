import uuid

from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.core.config import settings
from app.database import Base


class Player(Base):
    __tablename__ = "players"

    # ATTRIBUTES
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    first_name = Column(String, nullable=False)
    last_name = Column(String, nullable=False)
    position = Column(String, nullable=False)
    jersey_number = Column(Integer)
    team_id = Column(UUID(as_uuid=True), ForeignKey("teams.id"), nullable=False)
    photo_url = Column(String, nullable=True)
    mlb_id = Column(Integer, nullable=True, unique=True)
    height_inches = Column(Integer, nullable=True)
    weight_lbs = Column(Integer, nullable=True)
    birth_date = Column(Date, nullable=True)
    bats = Column(String(1), nullable=True)
    throws = Column(String(1), nullable=True)
    is_current_roster = Column(Boolean, nullable=False, default=True, server_default="true")
    roster_source = Column(String, nullable=True)
    roster_updated_at = Column(DateTime(timezone=True), nullable=True)

    # RELATIONSHIPS
    team = relationship("Team", back_populates="players")
    batting_seasons = relationship("BattingStats", back_populates="player")

    @property
    def batting_stats(self):
        return next(
            (row for row in self.batting_seasons if row.season == settings.active_season), None
        )

    pitching_seasons = relationship("PitchingStats", back_populates="player")

    @property
    def pitching_stats(self):
        return next(
            (row for row in self.pitching_seasons if row.season == settings.active_season), None
        )
