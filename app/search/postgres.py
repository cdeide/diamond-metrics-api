import operator
from collections.abc import Callable

from sqlalchemy import case, func, literal, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.batting_stats import BattingStats
from app.models.pitching_stats import PitchingStats
from app.models.player import Player
from app.models.team import Team
from app.schemas.search import MatchedStat, SearchResult
from app.search.base import StatFilter

COMPARISONS: dict[str, Callable] = {
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
    "=": operator.eq,
}
STAT_MODELS = {"batting": BattingStats, "pitching": PitchingStats}


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class PostgresSearchBackend:
    def __init__(self, db: Session):
        self.db = db

    def search_text(self, query: str, limit: int) -> list[SearchResult]:
        term = query.lower()
        escaped_term = _escape_like(term)
        contains = f"%{escaped_term}%"
        prefix = f"{escaped_term}%"

        team_name = func.lower(Team.name)
        team_city = func.lower(Team.city)
        team_abbreviation = func.lower(Team.abbreviation)
        team_full_name = func.lower(Team.city + literal(" ") + Team.name)
        team_fields = [team_name, team_city, team_abbreviation, team_full_name]
        team_rank = case(
            (or_(*(field == term for field in team_fields)), 0),
            (or_(*(field.like(prefix, escape="\\") for field in team_fields)), 1),
            else_=2,
        )
        team_rows = (
            self.db.query(Team, team_rank.label("rank"))
            .filter(or_(*(field.like(contains, escape="\\") for field in team_fields)))
            .order_by(team_rank, team_city, team_name)
            .limit(limit)
            .all()
        )

        player_first_name = func.lower(Player.first_name)
        player_last_name = func.lower(Player.last_name)
        player_full_name = func.lower(Player.first_name + literal(" ") + Player.last_name)
        player_fields = [player_first_name, player_last_name, player_full_name]
        player_rank = case(
            (or_(*(field == term for field in player_fields)), 0),
            (or_(*(field.like(prefix, escape="\\") for field in player_fields)), 1),
            else_=2,
        )
        player_rows = (
            self.db.query(Player, Team, player_rank.label("rank"))
            .join(Team, Player.team_id == Team.id)
            .filter(or_(*(field.like(contains, escape="\\") for field in player_fields)))
            .order_by(player_rank, player_last_name, player_first_name)
            .limit(limit)
            .all()
        )

        ranked_results: list[tuple[int, str, SearchResult]] = []
        for team, rank in team_rows:
            title = f"{team.city} {team.name}"
            ranked_results.append(
                (
                    rank,
                    title.casefold(),
                    SearchResult(
                        entity_type="team",
                        image_url=team.logo_url,
                        id=team.id,
                        title=title,
                        subtitle=f"{team.abbreviation} · {team.league} League · {team.division}",
                    ),
                )
            )

        for player, team, rank in player_rows:
            title = f"{player.first_name} {player.last_name}"
            ranked_results.append(
                (
                    rank,
                    title.casefold(),
                    SearchResult(
                        entity_type="player",
                        image_url=player.photo_url,
                        id=player.id,
                        title=title,
                        subtitle=f"{player.position} · {team.city} {team.name}",
                        team_id=team.id,
                    ),
                )
            )

        ranked_results.sort(key=lambda item: (item[0], item[1]))
        return [result for _, _, result in ranked_results[:limit]]

    def search_stats(self, stat_filter: StatFilter, limit: int) -> list[SearchResult]:
        compare = COMPARISONS[stat_filter.operator]
        players: dict[str, tuple[SearchResult, float]] = {}

        for target in stat_filter.targets:
            model = STAT_MODELS[target.model_name]
            column = getattr(model, target.key)
            ordering = column.asc() if stat_filter.operator in {"<", "<="} else column.desc()
            adjusted = target.key in {"ops_plus", "era_plus"}
            component = target.key in model.component_keys
            reference_stat = adjusted or component
            selection = model if reference_stat else column.label("matched_value")
            rows = (
                self.db.query(Player, Team, selection)
                .join(model, model.player_id == Player.id)
                .join(Team, Player.team_id == Team.id)
                .filter(
                    model.season == settings.active_season, compare(column, stat_filter.threshold)
                )
                .order_by(
                    ordering,
                    func.lower(Player.first_name + literal(" ") + Player.last_name),
                    Player.id,
                )
                .limit(limit)
                .all()
            )

            for player, team, matched_value in rows:
                player_key = str(player.id)
                numeric_value = float(
                    getattr(matched_value, target.key) if reference_stat else matched_value
                )
                display_value: int | float = (
                    int(numeric_value) if numeric_value.is_integer() else numeric_value
                )
                source = None
                if component:
                    source = matched_value.component_stat_source
                elif adjusted:
                    source = matched_value.adjusted_stat_source
                match = MatchedStat(
                    adjusted_stat_source=source,
                    key=target.key,
                    label=target.label,
                    value=display_value,
                    operator=stat_filter.operator,
                    threshold=stat_filter.threshold,
                )
                if player_key in players:
                    players[player_key][0].matched_stats.append(match)
                    continue

                result = SearchResult(
                    entity_type="player",
                    image_url=player.photo_url,
                    id=player.id,
                    title=f"{player.first_name} {player.last_name}",
                    subtitle=f"{player.position} · {team.city} {team.name}",
                    team_id=team.id,
                    matched_stats=[match],
                )
                sort_value = (
                    numeric_value if stat_filter.operator in {"<", "<="} else -numeric_value
                )
                players[player_key] = (result, sort_value)

        ordered = sorted(
            players.values(),
            key=lambda item: (item[1], item[0].title.casefold(), str(item[0].id)),
        )
        return [result for result, _ in ordered[:limit]]


def create_search_backend(name: str, db: Session):
    if name == "postgres":
        return PostgresSearchBackend(db)
    raise RuntimeError(f"Unsupported search backend: {name}")
