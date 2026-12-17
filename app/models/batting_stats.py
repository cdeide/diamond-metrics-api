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
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import deferred, relationship

from app.database import Base
from app.models.reference_stats import ReferenceStatMixin, reference_component, visible_index


class BattingStats(ReferenceStatMixin, Base):
    __tablename__ = "batting_stats"
    __table_args__ = (
        UniqueConstraint(
            "player_id",
            "season",
            name="uq_batting_stats_player_season",
            postgresql_nulls_not_distinct=True,
        ),
    )
    season = Column(Integer, nullable=True)
    source = Column(String, nullable=True)
    imported_at = Column(DateTime(timezone=True), nullable=True)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    player_id = Column(UUID(as_uuid=True), ForeignKey("players.id"), nullable=False)

    snapshot_record = deferred(Column(JSONB(none_as_null=True)))

    # Basic batting statistics
    games_played = Column(Integer, nullable=True)
    at_bats = Column(Integer, nullable=True)
    runs = Column(Integer, nullable=True)
    hits = Column(Integer, nullable=True)
    doubles = Column(Integer, nullable=True)
    triples = Column(Integer, nullable=True)
    home_runs = Column(Integer, nullable=True)
    rbi = Column(Integer, nullable=True)
    stolen_bases = Column(Integer, nullable=True)
    caught_stealing = Column(Integer, nullable=True)
    walks = Column(Integer, nullable=True)
    strikeouts = Column(Integer, nullable=True)

    # Standard rate stats
    batting_average = Column(Float, nullable=True)
    on_base_percentage = Column(Float, nullable=True)
    slugging_percentage = Column(Float, nullable=True)
    ops = Column(Float, nullable=True)  # On-base Plus Slugging

    component_keys = ("waa", "bwar", "outfield_arm_runs", "catcher_runs", "good_play_runs")
    _waa = Column("waa", Numeric(scale=1))
    waa = reference_component("_waa")
    _bwar = Column("bwar", Numeric(scale=1))
    bwar = reference_component("_bwar")
    _outfield_arm_runs = Column("outfield_arm_runs", Integer)
    outfield_arm_runs = reference_component("_outfield_arm_runs")
    _catcher_runs = Column("catcher_runs", Integer)
    catcher_runs = reference_component("_catcher_runs")
    _good_play_runs = Column("good_play_runs", Integer)
    good_play_runs = reference_component("_good_play_runs")

    # Advanced metrics
    _ops_plus = Column("ops_plus", Integer, nullable=True)
    ops_plus = visible_index("_ops_plus")  # OPS+ (league adjusted, 100 = average)
    wrc_plus = Column(Integer, nullable=True)  # Weighted Runs Created Plus
    war = Column(Float, nullable=True)  # Wins Above Replacement
    babip = Column(Float, nullable=True)  # Batting Average on Balls In Play
    iso = Column(Float, nullable=True)  # Isolated Power
    woba = Column(Float, nullable=True)  # Weighted On-Base Average

    wraa = Column(Float, nullable=True)
    wrc = Column(Float, nullable=True)
    wrc_plus_unrounded = Column(Float, nullable=True)
    rar = Column(Float, nullable=True)
    batting_runs = Column(Float, nullable=True)
    fielding_runs = Column(Float, nullable=True)
    baserunning_runs = Column(Float, nullable=True)
    positional_adjustment = Column(Float, nullable=True)
    league_adjustment = Column(Float, nullable=True)
    replacement_runs = Column(Float, nullable=True)
    speed_score = Column(Float, nullable=True)
    ubr = Column(Float, nullable=True)
    wgdp = Column(Float, nullable=True)
    wsb = Column(Float, nullable=True)

    player = relationship("Player", back_populates="batting_seasons")
