"""Store Baseball-Reference wins and position-player defensive components."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "74ea10cf5082"
down_revision = "96c1f52e61bc"
branch_labels = None
depends_on = None

TABLES = ("batting_stats", "pitching_stats")
DEFENSE = ("outfield_arm_runs", "catcher_runs", "good_play_runs")


def upgrade():
    for table in TABLES:
        for key in ("waa", "bwar"):
            op.add_column(table, sa.Column(key, sa.Numeric(scale=1)))
        op.add_column(
            table,
            sa.Column(
                "component_release_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("reference_releases.id"),
            ),
        )
        op.add_column(table, sa.Column("component_method", sa.String()))
    for key in DEFENSE:
        op.add_column("batting_stats", sa.Column(key, sa.Integer()))


def downgrade():
    for key in DEFENSE:
        op.drop_column("batting_stats", key)
    for table in TABLES:
        for key in ("waa", "bwar", "component_release_id", "component_method"):
            op.drop_column(table, key)
