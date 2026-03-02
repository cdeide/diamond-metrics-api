import uuid
from sqlalchemy import Column, Integer, Float, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.database import Base

class PitchingStats(Base):
    __tablename__ = "pitching_stats"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    player_id = Column(UUID(as_uuid=True), ForeignKey("players.id"), nullable=False)

    # Basic pitching statistics
    games_played = Column(Integer, default=0)
    games_started = Column(Integer, default=0)
    wins = Column(Integer, default=0)
    losses = Column(Integer, default=0)
    saves = Column(Integer, default=0)
    innings_pitched = Column(Float, default=0.0)
    hits_allowed = Column(Integer, default=0)
    runs_allowed = Column(Integer, default=0)
    earned_runs = Column(Integer, default=0)
    walks = Column(Integer, default=0)
    strikeouts = Column(Integer, default=0)
    home_runs_allowed = Column(Integer, default=0)

    # Standard rate stats
    era = Column(Float, default=0.0)  # Earned Run Average
    whip = Column(Float, default=0.0)  # Walks + Hits per Inning Pitched

    # Advanced metrics
    era_plus = Column(Integer, default=100)  # ERA+ (league adjusted, 100 = average)
    fip = Column(Float, default=0.0)  # Fielding Independent Pitching
    war = Column(Float, default=0.0)  # Wins Above Replacement
    k_per_9 = Column(Float, default=0.0)  # Strikeouts per 9 innings
    bb_per_9 = Column(Float, default=0.0)  # Walks per 9 innings
    k_bb_ratio = Column(Float, default=0.0)  # Strikeout to Walk ratio
    babip = Column(Float, default=0.0)  # Batting Average on Balls In Play

    player = relationship("Player", back_populates="pitching_stats")