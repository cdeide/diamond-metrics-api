import uuid

from sqlalchemy import Boolean, Column, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import UUID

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
