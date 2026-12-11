import uuid

from sqlalchemy import Column, ForeignKey, Integer, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.database import Base


class SeasonSnapshot(Base):
    __tablename__ = "season_snapshots"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    season = Column(Integer, unique=True, nullable=False)
    manifest = Column(JSONB, nullable=False)


class HitterPitch(Base):
    __tablename__ = "hitter_pitches"
    __table_args__ = (UniqueConstraint("batting_stats_id", "mlb_play_id"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batting_stats_id = Column(UUID(as_uuid=True), ForeignKey("batting_stats.id"), nullable=False)
    mlb_play_id = Column(UUID(as_uuid=True), nullable=False)
    data = Column(JSONB, nullable=False)
