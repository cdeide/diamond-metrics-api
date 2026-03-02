import uuid
from sqlalchemy import Column, String, Integer, ForeignKey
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

    # RELATIONSHIPS
    team = relationship("Team", back_populates="players")
    batting_stats = relationship("BattingStats", back_populates="player", uselist=False)
    pitching_stats = relationship("PitchingStats", back_populates="player", uselist=False)