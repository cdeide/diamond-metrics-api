import uuid

from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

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
    batting_stats = relationship("BattingStats", back_populates="player", uselist=False)
    pitching_stats = relationship("PitchingStats", back_populates="player", uselist=False)
