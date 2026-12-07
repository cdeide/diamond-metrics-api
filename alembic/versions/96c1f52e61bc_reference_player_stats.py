"""Capture MLB reconciliation inputs and track published adjusted player stats."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "96c1f52e61bc"
down_revision = "4b74e5ad91f8"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "reference_releases",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("season", sa.Integer, nullable=False),
        sa.Column("release_date", sa.Date, nullable=False),
        sa.Column("batting_sha256", sa.String(64), nullable=False),
        sa.Column("pitching_sha256", sa.String(64), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("calculation_version", sa.Integer, nullable=False),
        sa.UniqueConstraint("season", "release_date"),
    )
    for table in ("batting_stats", "pitching_stats"):
        op.add_column(table, sa.Column("mlb_scope", postgresql.JSONB()))
        op.add_column(
            table,
            sa.Column(
                "reference_release_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("reference_releases.id"),
            ),
        )
        op.add_column(table, sa.Column("reference_method", sa.String()))
        op.add_column(table, sa.Column("reference_input_hash", sa.String(64)))


def downgrade():
    for table, index in (("batting_stats", "ops_plus"), ("pitching_stats", "era_plus")):
        op.execute(f"UPDATE {table} SET {index} = NULL WHERE reference_release_id IS NOT NULL")
        for name in (
            "reference_input_hash",
            "reference_method",
            "reference_release_id",
            "mlb_scope",
        ):
            op.drop_column(table, name)
    op.drop_table("reference_releases")
