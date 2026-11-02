from dataclasses import dataclass
from typing import Protocol

from app.schemas.search import SearchResult


@dataclass(frozen=True)
class MetricTarget:
    model_name: str
    key: str
    label: str


@dataclass(frozen=True)
class StatFilter:
    alias: str
    operator: str
    threshold: int | float
    targets: tuple[MetricTarget, ...]


class SearchBackend(Protocol):
    def search_text(self, query: str, limit: int) -> list[SearchResult]: ...

    def search_stats(self, stat_filter: StatFilter, limit: int) -> list[SearchResult]: ...
