import re

from app.schemas.search import SearchResponse
from app.search.base import MetricTarget, SearchBackend, StatFilter


def _target(model_name: str, key: str, label: str) -> MetricTarget:
    return MetricTarget(model_name=model_name, key=key, label=label)


METRICS: dict[str, tuple[MetricTarget, ...]] = {
    "HR": (_target("batting", "home_runs", "HR"),),
    "AVG": (_target("batting", "batting_average", "AVG"),),
    "OBP": (_target("batting", "on_base_percentage", "OBP"),),
    "SLG": (_target("batting", "slugging_percentage", "SLG"),),
    "OPS": (_target("batting", "ops", "OPS"),),
    "OPS+": (_target("batting", "ops_plus", "OPS+"),),
    "WRC+": (_target("batting", "wrc_plus", "WRC+"),),
    "WAR": (
        _target("batting", "war", "Batting WAR"),
        _target("pitching", "war", "Pitching WAR"),
    ),
    "WAA": (_target("batting", "waa", "Batting WAA"), _target("pitching", "waa", "Pitching WAA")),
    "BWAR": (
        _target("batting", "bwar", "Batting bWAR"),
        _target("pitching", "bwar", "Pitching bWAR"),
    ),
    "RARM": (_target("batting", "outfield_arm_runs", "Outfield arm runs"),),
    "RCATCH": (_target("batting", "catcher_runs", "Catcher runs"),),
    "RGFP": (_target("batting", "good_play_runs", "Good-play runs"),),
    "RBI": (_target("batting", "rbi", "RBI"),),
    "SB": (_target("batting", "stolen_bases", "SB"),),
    "ERA": (_target("pitching", "era", "ERA"),),
    "WHIP": (_target("pitching", "whip", "WHIP"),),
    "FIP": (_target("pitching", "fip", "FIP"),),
    "ERA+": (_target("pitching", "era_plus", "ERA+"),),
    "K/9": (_target("pitching", "k_per_9", "K/9"),),
    "BB/9": (_target("pitching", "bb_per_9", "BB/9"),),
    "K/BB": (_target("pitching", "k_bb_ratio", "K/BB"),),
    "W": (_target("pitching", "wins", "W"),),
    "SV": (_target("pitching", "saves", "SV"),),
    "SO": (_target("pitching", "strikeouts", "SO"),),
}

FILTER_PATTERN = re.compile(
    r"^\s*([A-Za-z][A-Za-z0-9/+]*?)\s*(>=|<=|=|>|<)\s*"
    r"(-?(?:\d+(?:\.\d*)?|\.\d+))\s*$",
    re.IGNORECASE,
)
FILTER_LIKE_PATTERN = re.compile(r"[<>]=?|=")
EXAMPLES = ["HR > 30", "AVG >= .300", "ERA < 3", "WHIP <= 1.10"]


class SearchValidationError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def detail(self) -> dict:
        return {
            "code": self.code,
            "message": self.message,
            "supported_metrics": list(METRICS),
            "examples": EXAMPLES,
        }


def parse_stat_filter(query: str) -> StatFilter | None:
    match = FILTER_PATTERN.fullmatch(query)
    if not match:
        if FILTER_LIKE_PATTERN.search(query):
            raise SearchValidationError(
                "invalid_stat_filter",
                "Use one stat comparison, for example HR > 30 or ERA <= 3.00.",
            )
        return None

    alias, comparison, raw_threshold = match.groups()
    alias = alias.upper()
    targets = METRICS.get(alias)
    if targets is None:
        raise SearchValidationError(
            "unknown_metric",
            f"{alias} is not a supported search metric.",
        )

    parsed_threshold = float(raw_threshold)
    threshold: int | float = (
        int(parsed_threshold) if parsed_threshold.is_integer() else parsed_threshold
    )
    return StatFilter(alias, comparison, threshold, targets)


class SearchService:
    def __init__(self, backend: SearchBackend):
        self.backend = backend

    def search(self, query: str, limit: int) -> SearchResponse:
        normalized_query = query.strip()
        if len(normalized_query) < 2:
            raise SearchValidationError(
                "query_too_short", "Search queries must contain at least 2 characters."
            )

        stat_filter = parse_stat_filter(normalized_query)
        if stat_filter:
            results = self.backend.search_stats(stat_filter, limit)
            mode = "stat_filter"
        else:
            results = self.backend.search_text(normalized_query, limit)
            mode = "text"

        return SearchResponse(
            query=normalized_query,
            mode=mode,
            count=len(results),
            results=results,
        )
