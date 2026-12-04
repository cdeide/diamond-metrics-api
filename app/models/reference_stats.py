"""Provenance and visibility of the supplemental player-season indices."""

import uuid

from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, String, UniqueConstraint, case
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import declared_attr, relationship

from app.core.config import settings
from app.database import Base


class ReferenceRelease(Base):
    __tablename__ = "reference_releases"
    __table_args__ = (UniqueConstraint("season", "release_date"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    season = Column(Integer, nullable=False)
    release_date = Column(Date, nullable=False)
    batting_sha256 = Column(String(64), nullable=False)
    pitching_sha256 = Column(String(64), nullable=False)
    published_at = Column(DateTime(timezone=True), nullable=False)
    calculation_version = Column(Integer, nullable=False)


class ReferenceStatMixin:
    mlb_scope = Column(JSONB(none_as_null=True))
    reference_release_id = Column(UUID(as_uuid=True), ForeignKey("reference_releases.id"))
    reference_method = Column(String)
    reference_input_hash = Column(String(64))

    @declared_attr
    def reference_release(cls):
        return relationship(ReferenceRelease, lazy="joined")

    @property
    def adjusted_stat_source(self):
        if settings.reference_stats_enabled and self.reference_release is not None:
            return {
                "source": "Baseball-Reference",
                "release_date": self.reference_release.release_date,
                "method": self.reference_method,
            }
        return None

    def clear_reference(self):
        self.reference_release = None
        self.reference_release_id = None
        self.reference_method = None
        self.reference_input_hash = None


def visible_index(storage):
    """Gate publisher values in both ORM responses and SQL search, preserving manual values."""

    @hybrid_property
    def index(row):
        if settings.reference_stats_enabled or row.reference_release_id is None:
            return getattr(row, storage)
        return None

    @index.setter
    def index(row, value):
        setattr(row, storage, value)

    @index.expression
    def index(cls):
        column = getattr(cls, storage)
        if settings.reference_stats_enabled:
            return column
        return case((cls.reference_release_id.is_(None), column))

    return index
