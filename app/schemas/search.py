from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class MatchedStat(BaseModel):
    key: str
    label: str
    value: int | float
    operator: str
    threshold: int | float


class SearchResult(BaseModel):
    entity_type: Literal["team", "player"]
    id: UUID
    title: str
    subtitle: str
    team_id: UUID | None = None
    image_url: str | None = None
    matched_stats: list[MatchedStat] = Field(default_factory=list)


class SearchResponse(BaseModel):
    query: str
    mode: Literal["text", "stat_filter"]
    count: int
    results: list[SearchResult]
