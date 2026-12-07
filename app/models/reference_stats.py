"""Provenance and visibility of the supplemental player-season statistics."""

import uuid

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    case,
    null,
)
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

    component_release_id = Column(UUID(as_uuid=True), ForeignKey("reference_releases.id"))
    component_method = Column(String)

    @declared_attr
    def component_release(cls):
        return relationship(
            ReferenceRelease, foreign_keys=[cls.component_release_id], lazy="joined"
        )

    @declared_attr
    def reference_release(cls):
        return relationship(
            ReferenceRelease, foreign_keys=[cls.reference_release_id], lazy="joined"
        )

    @property
    def adjusted_stat_source(self):
        return self.source_metadata(self.reference_release, self.reference_method)

    @property
    def component_stat_source(self):
        return self.source_metadata(self.component_release, self.component_method)

    @staticmethod
    def source_metadata(release, method):
        if settings.reference_stats_enabled and release is not None:
            return {
                "source": "Baseball-Reference",
                "release_date": release.release_date,
                "method": method,
            }
        return None

    def clear_components(self):
        for key in self.component_keys:
            setattr(self, "_" + key, None)
        self.component_release = None
        self.component_release_id = None
        self.component_method = None

    def clear_reference(self):
        self.reference_release = None
        self.reference_release_id = None
        self.reference_method = None
        self.reference_input_hash = None


def reference_component(storage):
    """Supplemental values are read-only and require a published release."""

    @hybrid_property
    def value(row):
        if settings.reference_stats_enabled and row.component_release_id is not None:
            return getattr(row, storage)
        return None

    @value.expression
    def value(cls):
        if settings.reference_stats_enabled:
            return case((cls.component_release_id.is_not(None), getattr(cls, storage)))
        return null().cast(getattr(cls, storage).type)

    return value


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
