import uuid
from sqlalchemy import Column, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.database import Base

class Team(Base):
    __tablename__ = "teams"

    # ATTRIBUTES
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    name = Column(String, nullable=False)
    city = Column(String, nullable=False)
    abbreviation = Column(String(5), nullable=False, unique=True)
    league = Column(String, nullable=False)
    division = Column(String, nullable=False)

    # RELATIONSHIPS
    players = relationship("Player", back_populates="team")