"""Account preferences, normalized identity, and revocable authentication sessions."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "f306cd5421ab"
down_revision = "e295bc4310fa"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    for field in ("email", "username"):
        collisions = (
            connection.execute(
                sa.text(
                    f"SELECT array_agg(id::text) FROM users GROUP BY lower(btrim({field})) HAVING count(*) > 1"
                )
            )
            .scalars()
            .all()
        )
        if collisions:
            raise RuntimeError(
                f"Normalize duplicate user {field} values before retrying migration. Conflicting user IDs: {collisions}"
            )
    op.add_column(
        "users", sa.Column("is_admin", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column("users", sa.Column("favorite_team_id", UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_users_favorite_team",
        "users",
        "teams",
        ["favorite_team_id"],
        ["id"],
        ondelete="SET NULL",
    )
    for field in ("email", "username"):
        op.create_index(
            f"uq_users_{field}_normalized",
            "users",
            [sa.text(f"lower(btrim({field}))")],
            unique=True,
        )
    op.create_table(
        "auth_sessions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("client_type", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_index("ix_auth_sessions_expires_at", "auth_sessions", ["expires_at"])
    op.create_table(
        "auth_refresh_tokens",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column(
            "session_id",
            UUID(as_uuid=True),
            sa.ForeignKey("auth_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_auth_refresh_tokens_session_id", "auth_refresh_tokens", ["session_id"])
    op.create_table(
        "auth_throttles",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
    )
    op.create_index("ix_auth_throttles_window_start", "auth_throttles", ["window_start"])


def downgrade():
    op.drop_table("auth_throttles")
    op.drop_table("auth_refresh_tokens")
    op.drop_table("auth_sessions")
    for field in ("username", "email"):
        op.drop_index(f"uq_users_{field}_normalized", table_name="users")
    op.drop_constraint("fk_users_favorite_team", "users", type_="foreignkey")
    op.drop_column("users", "favorite_team_id")
    op.drop_column("users", "is_admin")
