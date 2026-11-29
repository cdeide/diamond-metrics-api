"""Store favorite players and where each selection originated."""

import sqlalchemy as sa
from alembic import op

revision = "7c924bb1ad20"
down_revision = "f306cd5421ab"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "user_favorite_players",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "player_id",
            sa.Uuid(),
            sa.ForeignKey("players.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "source IN ('team', 'league', 'search')", name="ck_favorite_player_source"
        ),
    )
    op.create_index("ix_user_favorite_players_player_id", "user_favorite_players", ["player_id"])


def downgrade():
    op.drop_table("user_favorite_players")
