import uuid

from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    email = Column(String, unique=True, nullable=False, index=True)
    username = Column(String, unique=True, nullable=False, index=True)
    hashed_password = Column(String, nullable=False)
    is_active = Column(Boolean, default=True)
    is_admin = Column(Boolean, nullable=False, default=False, server_default="false")
    favorite_team_id = Column(UUID(as_uuid=True), ForeignKey("teams.id", ondelete="SET NULL"))

    __table_args__ = (
        Index("uq_users_email_normalized", func.lower(func.btrim(email)), unique=True),
        Index("uq_users_username_normalized", func.lower(func.btrim(username)), unique=True),
    )

    favorite_players = relationship(
        "UserFavoritePlayer",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="UserFavoritePlayer.player_id",
    )

    @property
    def favorite_player_ids(self):
        return [favorite.player_id for favorite in self.favorite_players]


class UserFavoritePlayer(Base):
    __tablename__ = "user_favorite_players"
    __table_args__ = (
        CheckConstraint("source IN ('team', 'league', 'search')", name="ck_favorite_player_source"),
    )

    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    player_id = Column(
        UUID(as_uuid=True),
        ForeignKey("players.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    source = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
