import uuid
from sqlalchemy import Column, Integer, Float, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.database import Base

class BattingStats(Base):
    __tablename__ = "batting_stats"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    player_id = Column(UUID(as_uuid=True), ForeignKey("players.id"), nullable=False)

    # Basic batting statistics
    games_played = Column(Integer, default=0)
    at_bats = Column(Integer, default=0)
    runs = Column(Integer, default=0)
    hits = Column(Integer, default=0)
    doubles = Column(Integer, default=0)
    triples = Column(Integer, default=0)
    home_runs = Column(Integer, default=0)
    rbi = Column(Integer, default=0)
    stolen_bases = Column(Integer, default=0)
    caught_stealing = Column(Integer, default=0)
    walks = Column(Integer, default=0)
    strikeouts = Column(Integer, default=0)

    # Standard rate stats
    batting_average = Column(Float, default=0.0)
    on_base_percentage = Column(Float, default=0.0)
    slugging_percentage = Column(Float, default=0.0)
    ops = Column(Float, default=0.0)  # On-base Plus Slugging

    # Advanced metrics
    ops_plus = Column(Integer, default=100)  # OPS+ (league adjusted, 100 = average)
    wrc_plus = Column(Integer, default=100)  # Weighted Runs Created Plus
    war = Column(Float, default=0.0)  # Wins Above Replacement
    babip = Column(Float, default=0.0)  # Batting Average on Balls In Play
    iso = Column(Float, default=0.0)  # Isolated Power
    woba = Column(Float, default=0.0)  # Weighted On-Base Average

    player = relationship("Player", back_populates="batting_stats")