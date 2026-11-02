"""Latest MLB snapshots; team relationships use local UUIDs."""

import uuid

from sqlalchemy import Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.database import Base


class Game(Base):
    __tablename__ = "games"
    __table_args__ = (
        CheckConstraint("home_team_id <> away_team_id", name="ck_games_distinct_teams"),
        CheckConstraint("home_score >= 0 AND away_score >= 0", name="ck_games_scores"),
        CheckConstraint("outs BETWEEN 0 AND 3", name="ck_games_outs"),
        CheckConstraint(
            "inning >= 1 AND scheduled_innings >= 1 AND game_number >= 1", name="ck_games_counts"
        ),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    mlb_id = Column(Integer, unique=True, nullable=False)
    home_team_id = Column(UUID(as_uuid=True), ForeignKey("teams.id"), nullable=False, index=True)
    away_team_id = Column(UUID(as_uuid=True), ForeignKey("teams.id"), nullable=False, index=True)
    season = Column(Integer, nullable=False)
    game_type = Column(String, nullable=False)
    game_date = Column(Date, nullable=False, index=True)
    start_time = Column(DateTime(timezone=True), nullable=False)
    start_time_tbd = Column(Boolean, nullable=False, default=False)
    game_number = Column(Integer, nullable=False)
    doubleheader = Column(String, nullable=False)
    venue_mlb_id = Column(Integer)
    venue_name = Column(String)
    status = Column(String, nullable=False)
    provider_status = Column(String, nullable=False)
    home_score = Column(Integer)
    away_score = Column(Integer)
    inning = Column(Integer)
    scheduled_innings = Column(Integer, nullable=False, default=9)
    inning_half = Column(String)
    outs = Column(Integer)
    first_occupied = Column(Boolean)
    second_occupied = Column(Boolean)
    third_occupied = Column(Boolean)
    created_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)
    synced_at = Column(DateTime(timezone=True), nullable=False)
    home_team = relationship("Team", foreign_keys=[home_team_id], back_populates="home_games")
    away_team = relationship("Team", foreign_keys=[away_team_id], back_populates="away_games")


class GameSlateSync(Base):
    __tablename__ = "game_slate_syncs"
    game_date = Column(Date, primary_key=True)
    synced_at = Column(DateTime(timezone=True), nullable=False)
