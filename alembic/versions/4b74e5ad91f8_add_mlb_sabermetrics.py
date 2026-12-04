"""Store MLB season sabermetrics and position-specific fielding splits."""

import sqlalchemy as sa
from alembic import op

revision = "4b74e5ad91f8"
down_revision = "7c924bb1ad20"
branch_labels = None
depends_on = None

BATTING_FLOATS = (
    "wraa",
    "wrc",
    "wrc_plus_unrounded",
    "rar",
    "batting_runs",
    "fielding_runs",
    "baserunning_runs",
    "positional_adjustment",
    "league_adjustment",
    "replacement_runs",
    "speed_score",
    "ubr",
    "wgdp",
    "wsb",
)
PITCHING_FLOATS = (
    "xfip",
    "fip_minus",
    "ra9_war",
    "rar",
    "pli",
    "inli",
    "gmli",
    "exli",
    "era_minus",
)
PITCHING_COUNTS = ("shutdowns", "meltdowns")


def upgrade():
    for name in BATTING_FLOATS:
        op.add_column("batting_stats", sa.Column(name, sa.Float()))
    for name in PITCHING_FLOATS:
        op.add_column("pitching_stats", sa.Column(name, sa.Float()))
    for name in PITCHING_COUNTS:
        op.add_column("pitching_stats", sa.Column(name, sa.Integer()))
    op.create_table(
        "fielding_stats",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("player_id", sa.Uuid(), sa.ForeignKey("players.id"), nullable=False),
        sa.Column("team_id", sa.Uuid(), sa.ForeignKey("teams.id")),
        sa.Column("position", sa.String(), nullable=False),
        sa.Column("uzr", sa.Float()),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "player_id",
            "position",
            "team_id",
            name="uq_fielding_player_position_team",
            postgresql_nulls_not_distinct=True,
        ),
    )


def downgrade():
    op.drop_table("fielding_stats")
    for name in PITCHING_COUNTS + PITCHING_FLOATS:
        op.drop_column("pitching_stats", name)
    for name in BATTING_FLOATS:
        op.drop_column("batting_stats", name)
