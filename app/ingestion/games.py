"""Game ingestion is independent of the season roster/stat import."""

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ingestion.mlb import MLBClient
from app.models import Game, GameSlateSync, TeamIdentity

LOCK_ID = 724861040
GAME_TYPES = {"R", "F", "D", "L", "W"}


def slate_today():
    return datetime.now(ZoneInfo("America/New_York")).date()


class GameRecord(BaseModel):
    mlb_id: int = Field(gt=0)
    home_external_id: str
    away_external_id: str
    season: int
    game_type: str
    game_date: date
    start_time: datetime
    start_time_tbd: bool = False
    game_number: int = Field(ge=1)
    doubleheader: str
    venue_mlb_id: int | None = None
    venue_name: str | None = None
    status: str
    provider_status: str
    home_score: int | None = Field(default=None, ge=0)
    away_score: int | None = Field(default=None, ge=0)
    inning: int | None = Field(default=None, ge=1)
    scheduled_innings: int = Field(default=9, ge=1)
    inning_half: str | None = None
    outs: int | None = Field(default=None, ge=0, le=3)
    first_occupied: bool | None = None
    second_occupied: bool | None = None
    third_occupied: bool | None = None

    @model_validator(mode="after")
    def validate_game(self):
        if self.home_external_id == self.away_external_id:
            raise ValueError("Game teams must differ")
        if self.start_time.tzinfo is None:
            raise ValueError("Game start time must include a timezone")
        return self


def normalize_game(raw):
    provider_status = raw["status"]["detailedState"]
    detail = provider_status.lower()
    abstract = raw["status"]["abstractGameState"]
    if "postpon" in detail:
        status = "postponed"
    elif "suspend" in detail:
        status = "suspended"
    elif "delay" in detail:
        status = "delayed"
    elif "cancel" in detail:
        status = "cancelled"
    elif abstract == "Final":
        status = "final"
    elif abstract == "Live":
        status = "live"
    elif abstract == "Preview":
        status = "scheduled"
    else:
        status = "other"
    line = raw.get("linescore") or {}
    live = status == "live"
    half = line.get("inningState") or line.get("inningHalf")
    # Between innings, offense can describe the previous half's runners.
    offense = line.get("offense") if live and half in {"Top", "Bottom"} else None
    data = dict(
        mlb_id=raw["gamePk"],
        season=raw["season"],
        game_type=raw["gameType"],
        game_date=raw["officialDate"],
        start_time=raw["gameDate"],
        start_time_tbd=raw["status"].get("startTimeTBD", False),
        game_number=raw.get("gameNumber", 1),
        doubleheader=raw.get("doubleHeader", "N"),
        venue_mlb_id=raw.get("venue", {}).get("id"),
        venue_name=raw.get("venue", {}).get("name"),
        status=status,
        provider_status=provider_status,
        inning=line.get("currentInning")
        if status in {"live", "final", "delayed", "suspended"}
        else None,
        scheduled_innings=raw.get("scheduledInnings") or line.get("scheduledInnings") or 9,
        inning_half=half if live else None,
        outs=line.get("outs") if live else None,
    )
    for side in ("home", "away"):
        team = raw["teams"][side]
        data[f"{side}_external_id"] = str(team["team"]["id"])
        data[f"{side}_score"] = team.get("score") if status != "scheduled" else None
    for base in ("first", "second", "third"):
        data[f"{base}_occupied"] = (base in offense) if isinstance(offense, dict) else None
    return GameRecord(**data)


def fetch_games(client, game_date):
    payload = client.get("schedule", sportId=1, date=game_date.isoformat(), hydrate="linescore")
    if not isinstance(payload.get("dates"), list) or "totalGames" not in payload:
        raise ValueError("Incomplete MLB schedule response")
    raw_games = []
    for day in payload["dates"]:
        if day.get("date") != game_date.isoformat() or not isinstance(day.get("games"), list):
            raise ValueError("Unexpected MLB schedule date or missing games")
        raw_games.extend(day["games"])
    if len(raw_games) != payload["totalGames"]:
        raise ValueError("Incomplete MLB game slate")
    records = [normalize_game(raw) for raw in raw_games if raw["gameType"] in GAME_TYPES]
    if len({record.mlb_id for record in records}) != len(records):
        raise ValueError("Duplicate MLB game IDs in schedule")
    return records


def apply_games(db, records, game_date, now):
    """Caller owns transaction; validate all mappings before changing snapshots."""
    identities = {
        row.external_id: row.team_id for row in db.query(TeamIdentity).filter_by(provider="mlb")
    }
    missing = {
        external
        for record in records
        for external in (record.home_external_id, record.away_external_id)
        if external not in identities
    }
    if missing:
        raise ValueError(
            f"Missing MLB team identity mappings: {sorted(missing)}; run app.import_data --apply"
        )
    for record in records:
        game = db.query(Game).filter_by(mlb_id=record.mlb_id).one_or_none()
        values = record.model_dump(exclude={"home_external_id", "away_external_id"})
        values.update(
            home_team_id=identities[record.home_external_id],
            away_team_id=identities[record.away_external_id],
        )
        if game is None:
            game = Game(created_at=now)
            db.add(game)
        if any(getattr(game, key) != value for key, value in values.items()):
            game.updated_at = now
        for key, value in values.items():
            setattr(game, key, value)
        game.synced_at = now
    db.flush()
    sync = db.get(GameSlateSync, game_date)
    if sync is None:
        sync = GameSlateSync(game_date=game_date)
        db.add(sync)
    sync.synced_at = now


def sync_games(engine, game_date, client=None):
    with Session(engine) as db, db.begin():
        if not db.execute(
            text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": LOCK_ID}
        ).scalar():
            return {"date": game_date.isoformat(), "skipped": "another sync is running"}
        records = fetch_games(client or MLBClient(), game_date)
        apply_games(db, records, game_date, datetime.now(timezone.utc))
        return {"date": game_date.isoformat(), "games": len(records)}
