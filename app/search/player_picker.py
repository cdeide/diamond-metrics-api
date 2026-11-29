"""Read onboarding suggestions and name matches from the persisted player directory."""

import unicodedata
from uuid import UUID

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.models import Player, Team
from app.schemas.player import PlayerCard, PlayerRecommendations

# Review each season. Names rank directory entries; all favorites use the local player UUID.
# Future rankings can blend distinct fans, recent growth and search-origin picks.
# Retain curated suggestions for teams with too few fans to rank reliably.
FEATURED_NAMES = (
    "Shohei Ohtani",
    "Aaron Judge",
    "Paul Skenes",
    "Bobby Witt Jr.",
    "Juan Soto",
    "Cal Raleigh",
    "Julio Rodríguez",
    "Mookie Betts",
    "José Ramírez",
    "Tarik Skubal",
    "Bryce Harper",
    "Ronald Acuña Jr.",
    "Elly De La Cruz",
    "Corbin Carroll",
    "Gunnar Henderson",
    "Fernando Tatis Jr.",
    "Jackson Chourio",
    "Vladimir Guerrero Jr.",
    "Kyle Tucker",
    "Yoshinobu Yamamoto",
    "Francisco Lindor",
    "Rafael Devers",
    "Corey Seager",
    "Jarren Duran",
    "Dylan Cease",
    "Jackson Merrill",
    "Oneil Cruz",
    "Mike Trout",
    "James Wood",
    "Byron Buxton",
    "Pete Crow-Armstrong",
    "Brent Rooker",
    "Ezequiel Tovar",
    "Junior Caminero",
    "Dane Myers",
    "Nolan Arenado",
    "Colson Montgomery",
    "Hunter Brown",
    "Logan Webb",
    "Gerrit Cole",
    "Luis Castillo",
)
ACCENTS = "áàâäãåéèêëíìîïóòôöõúùûüñçýÿ"


def fold_name(name: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", name.lower()) if not unicodedata.combining(c)
    )


def directory(db: Session):
    return db.query(
        Player.id,
        (Player.first_name + " " + Player.last_name).label("name"),
        Player.position,
        Team.abbreviation.label("team"),
        Player.photo_url,
    ).join(Team, Player.team_id == Team.id)


def searchable_name():
    return func.translate(
        func.lower(Player.first_name + " " + Player.last_name), ACCENTS, fold_name(ACCENTS)
    )


def cards(query, limit):
    return [PlayerCard(**row._mapping) for row in query.limit(limit)]


def recommendations(db: Session, team_id: UUID | None) -> PlayerRecommendations:
    rank = {fold_name(name): index for index, name in enumerate(FEATURED_NAMES)}
    query = (
        directory(db)
        .filter(Player.is_current_roster.is_(True))
        .order_by(
            case(rank, value=searchable_name(), else_=len(rank)),
            Player.last_name,
            Player.first_name,
            Player.id,
        )
    )
    team = []
    if team_id is not None:
        team = cards(query.filter(Player.team_id == team_id), 3)
        query = query.filter(Player.team_id != team_id)
    return PlayerRecommendations(team=team, league=cards(query, 6))


def search_players(db: Session, name: str):
    term = fold_name(name.strip())
    if not term:
        return []
    field = searchable_name()
    query = (
        directory(db)
        .filter(field.contains(term, autoescape=True))
        .order_by(
            case((field == term, 0), (field.startswith(term, autoescape=True), 1), else_=2),
            Player.last_name,
            Player.first_name,
            Player.id,
        )
    )
    return cards(query, 24)
