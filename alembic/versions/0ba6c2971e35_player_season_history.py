"""Retain player seasons and offline offensive snapshots."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0ba6c2971e35"
down_revision = "74ea10cf5082"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("batting_stats", "pitching_stats"):
        op.drop_constraint(f"uq_{table}_player_id", table, type_="unique")
        op.create_unique_constraint(
            f"uq_{table}_player_season",
            table,
            ["player_id", "season"],
            postgresql_nulls_not_distinct=True,
        )
    op.drop_constraint("uq_fielding_player_position_team", "fielding_stats", type_="unique")
    op.create_unique_constraint(
        "uq_fielding_player_season_position_team",
        "fielding_stats",
        ["player_id", "season", "position", "team_id"],
        postgresql_nulls_not_distinct=True,
    )
    op.add_column("batting_stats", sa.Column("snapshot_record", JSONB()))
    op.create_table(
        "season_snapshots",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("season", sa.Integer, nullable=False, unique=True),
        sa.Column("manifest", JSONB(), nullable=False),
    )
    op.create_table(
        "hitter_pitches",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "batting_stats_id",
            UUID(as_uuid=True),
            sa.ForeignKey("batting_stats.id"),
            nullable=False,
        ),
        sa.Column("mlb_play_id", UUID(as_uuid=True), nullable=False),
        sa.Column("data", JSONB(), nullable=False),
        sa.UniqueConstraint("batting_stats_id", "mlb_play_id"),
    )


def downgrade():
    # Reinstating the old keys fails transactionally if more than one season exists.
    for table in ("batting_stats", "pitching_stats"):
        op.create_unique_constraint(f"uq_{table}_player_id", table, ["player_id"])
        op.drop_constraint(f"uq_{table}_player_season", table, type_="unique")
    op.create_unique_constraint(
        "uq_fielding_player_position_team",
        "fielding_stats",
        ["player_id", "position", "team_id"],
        postgresql_nulls_not_distinct=True,
    )
    op.drop_constraint("uq_fielding_player_season_position_team", "fielding_stats", type_="unique")
    op.drop_table("hitter_pitches")
    op.drop_table("season_snapshots")
    op.drop_column("batting_stats", "snapshot_record")
