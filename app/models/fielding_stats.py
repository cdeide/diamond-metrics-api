import uuid

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID

from app.database import Base


class FieldingStats(Base):
    __tablename__ = "fielding_stats"
    __table_args__ = (
        UniqueConstraint(
            "player_id",
            "season",
            "position",
            "team_id",
            name="uq_fielding_player_season_position_team",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    player_id = Column(UUID(as_uuid=True), ForeignKey("players.id"), nullable=False)
    # MLB supplies teamless totals alongside individual team stints.
    team_id = Column(UUID(as_uuid=True), ForeignKey("teams.id"), nullable=True)
    position = Column(String, nullable=False)
    uzr = Column(Float, nullable=True)
    season = Column(Integer, nullable=False)
    source = Column(String, nullable=False)
    imported_at = Column(DateTime(timezone=True), nullable=False)
