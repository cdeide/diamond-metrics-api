"""Provider identities, current roster membership, and season snapshots.

Legacy stats remain season=NULL: do not relabel sample data as current MLB data.
"""
import uuid
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "d184ab3209ef"
down_revision = "c273cf029b13"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    for table in ("batting_stats", "pitching_stats"):
        duplicates = connection.execute(sa.text(
            f"SELECT player_id FROM {table} GROUP BY player_id HAVING count(*) > 1 LIMIT 10"
        )).scalars().all()
        if duplicates:
            raise RuntimeError(f"Resolve duplicate {table} rows before migrating: {duplicates}")

    for entity in ("team", "player"):
        table_name = f"{entity}_identities"
        op.create_table(
            table_name,
            sa.Column("id", UUID(as_uuid=True), primary_key=True),
            sa.Column("provider", sa.String(), nullable=False),
            sa.Column("external_id", sa.String(), nullable=False),
            sa.Column(f"{entity}_id", UUID(as_uuid=True), sa.ForeignKey(f"{entity}s.id"), nullable=False),
            sa.UniqueConstraint("provider", "external_id"),
            sa.UniqueConstraint("provider", f"{entity}_id"),
        )
        table = sa.table(table_name, sa.column("id", UUID(as_uuid=True)),
                         sa.column("provider"), sa.column("external_id"),
                         sa.column(f"{entity}_id", UUID(as_uuid=True)))
        records = connection.execute(sa.text(f"SELECT id, mlb_id FROM {entity}s WHERE mlb_id IS NOT NULL"))
        rows = [{"id": uuid.uuid4(), "provider": "mlb", "external_id": str(row.mlb_id),
                 f"{entity}_id": row.id} for row in records]
        if rows:
            op.bulk_insert(table, rows)

    op.add_column("players", sa.Column("is_current_roster", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("players", sa.Column("roster_source", sa.String(), nullable=True))
    op.add_column("players", sa.Column("roster_updated_at", sa.DateTime(timezone=True), nullable=True))
    for table in ("batting_stats", "pitching_stats"):
        op.add_column(table, sa.Column("season", sa.Integer(), nullable=True))
        op.add_column(table, sa.Column("source", sa.String(), nullable=True))
        op.add_column(table, sa.Column("imported_at", sa.DateTime(timezone=True), nullable=True))
        op.create_unique_constraint(f"uq_{table}_player_id", table, ["player_id"])


def downgrade():
    for table in ("batting_stats", "pitching_stats"):
        op.drop_constraint(f"uq_{table}_player_id", table, type_="unique")
        for column in ("imported_at", "source", "season"):
            op.drop_column(table, column)
    for column in ("roster_updated_at", "roster_source", "is_current_roster"):
        op.drop_column("players", column)
    op.drop_table("player_identities")
    op.drop_table("team_identities")
