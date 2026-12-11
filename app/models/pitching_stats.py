import uuid

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.reference_stats import ReferenceStatMixin, reference_component, visible_index


class PitchingStats(ReferenceStatMixin, Base):
    __tablename__ = "pitching_stats"
    __table_args__ = (
        UniqueConstraint(
            "player_id",
            "season",
            name="uq_pitching_stats_player_season",
            postgresql_nulls_not_distinct=True,
        ),
    )
    season = Column(Integer, nullable=True)
    source = Column(String, nullable=True)
    imported_at = Column(DateTime(timezone=True), nullable=True)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    player_id = Column(UUID(as_uuid=True), ForeignKey("players.id"), nullable=False)

    # Basic pitching statistics
    games_played = Column(Integer, nullable=True)
    games_started = Column(Integer, nullable=True)
    wins = Column(Integer, nullable=True)
    losses = Column(Integer, nullable=True)
    saves = Column(Integer, nullable=True)
    innings_pitched = Column(Float, nullable=True)
    hits_allowed = Column(Integer, nullable=True)
    runs_allowed = Column(Integer, nullable=True)
    earned_runs = Column(Integer, nullable=True)
    walks = Column(Integer, nullable=True)
    strikeouts = Column(Integer, nullable=True)
    home_runs_allowed = Column(Integer, nullable=True)

    # Standard rate stats
    era = Column(Float, nullable=True)  # Earned Run Average
    whip = Column(Float, nullable=True)  # Walks + Hits per Inning Pitched

    component_keys = ("waa", "bwar")
    _waa = Column("waa", Numeric(scale=1))
    waa = reference_component("_waa")
    _bwar = Column("bwar", Numeric(scale=1))
    bwar = reference_component("_bwar")

    # Advanced metrics
    _era_plus = Column("era_plus", Integer, nullable=True)
    era_plus = visible_index("_era_plus")  # ERA+ (league adjusted, 100 = average)
    fip = Column(Float, nullable=True)  # Fielding Independent Pitching
    war = Column(Float, nullable=True)  # Wins Above Replacement
    k_per_9 = Column(Float, nullable=True)  # Strikeouts per 9 innings
    bb_per_9 = Column(Float, nullable=True)  # Walks per 9 innings
    k_bb_ratio = Column(Float, nullable=True)  # Strikeout to Walk ratio
    babip = Column(Float, nullable=True)  # Batting Average on Balls In Play

    xfip = Column(Float, nullable=True)
    fip_minus = Column(Float, nullable=True)
    ra9_war = Column(Float, nullable=True)
    rar = Column(Float, nullable=True)
    shutdowns = Column(Integer, nullable=True)
    meltdowns = Column(Integer, nullable=True)
    pli = Column(Float, nullable=True)
    inli = Column(Float, nullable=True)
    gmli = Column(Float, nullable=True)
    exli = Column(Float, nullable=True)
    era_minus = Column(Float, nullable=True)

    player = relationship("Player", back_populates="pitching_seasons")
