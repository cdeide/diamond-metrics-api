"""Atomic persistence of normalized snapshots. All relationships use local UUIDs."""

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ingestion.contracts import Dataset
from app.ingestion.reconciliation import PLAYER_IDS, normalized, seed_candidate
from app.models import (
    BattingStats,
    FieldingStats,
    PitchingStats,
    Player,
    PlayerIdentity,
    Team,
    TeamIdentity,
)
from app.schemas.batting_stats import BattingStatsBase
from app.schemas.pitching_stats import PitchingStatsBase

LOCK_ID = 724861039


@dataclass
class ImportReport:
    provider: str
    season: int
    applied: bool = False
    counts: dict = field(default_factory=dict)
    validation_failures: list[str] = field(default_factory=list)
    completed_at: str | None = None

    def record(self, entity, status):
        self.counts.setdefault(entity, {"created": 0, "updated": 0, "unchanged": 0})[status] += 1


def update(record, values):
    changed = any(getattr(record, key) != value for key, value in values.items())
    for key, value in values.items():
        setattr(record, key, value)
    return changed


def resolve(db, model, mapping, fk, provider, record, crosswalk):
    identity = (
        db.query(mapping).filter_by(provider=provider, external_id=record.external_id).one_or_none()
    )
    explicit_id = crosswalk.get((provider, model.__tablename__, record.external_id))
    if explicit_id is not None and not isinstance(explicit_id, UUID):
        raise ValueError("Crosswalk targets must be local UUID objects")
    if identity:
        if explicit_id is not None and getattr(identity, fk) != explicit_id:
            raise ValueError("Crosswalk conflicts with existing identity")
        candidate = db.get(model, getattr(identity, fk))
        if provider == "mlb" and candidate.mlb_id not in (None, int(record.external_id)):
            raise ValueError("Existing MLB ID conflicts with provider mapping")
        return candidate, False
    candidate = db.get(model, explicit_id) if explicit_id else None
    if explicit_id and candidate is None:
        raise ValueError("Crosswalk refers to an unknown local UUID")
    if candidate is None and provider == "mlb":
        candidate = db.query(model).filter_by(mlb_id=int(record.external_id)).one_or_none()
    if candidate is None:
        candidate = seed_candidate(db, model, provider, record)
    if candidate:
        assigned = (
            db.query(mapping).filter_by(provider=provider, **{fk: candidate.id}).one_or_none()
        )
        if assigned and assigned.external_id != record.external_id:
            raise ValueError("Local record already maps to another external identity")
        if provider == "mlb" and candidate.mlb_id not in (None, int(record.external_id)):
            raise ValueError("Existing MLB ID conflicts with reviewed identity")
    else:
        # Switching providers requires reviewed mappings, not duplicate entities.
        other = db.query(mapping).filter(mapping.provider != provider).first()
        if other:
            raise ValueError("Provider switch requires a reviewed crosswalk for unmapped records")
        candidate = model()
        db.add(candidate)
    return candidate, candidate.id is None


def apply_dataset(db, dataset, report, crosswalk=None):
    """Apply one snapshot within the caller's transaction, without network calls."""
    dataset = Dataset.model_validate(dataset.model_dump())
    crosswalk = crosswalk or {}
    now = datetime.now(timezone.utc)

    _reconcile_seed_players(db, dataset)
    team_ids = _apply_teams(db, dataset, report, crosswalk)
    current_ids = _apply_players(db, dataset, report, crosswalk, team_ids, now)
    _mark_roster_departures(db, dataset, report, current_ids, now)
    db.flush()


def _reconcile_seed_players(db, dataset):
    """Attach reviewed MLB identities before matching the incoming players."""
    if dataset.provider == "mlb":
        reviewed = {normalized(name): external_id for name, external_id in PLAYER_IDS.items()}
        for player in db.query(Player).all():
            external_id = reviewed.get(normalized(f"{player.first_name} {player.last_name}"))
            if external_id:
                if player.mlb_id not in (None, int(external_id)):
                    raise ValueError("Seed player conflicts with reviewed MLB identity")
                ensure_identity(db, PlayerIdentity, "player_id", player.id, "mlb", external_id)


def _apply_teams(db, dataset, report, crosswalk):
    """Persist teams first so player relationships use local IDs."""
    teams = {}
    for data in dataset.teams:
        team, created = resolve(
            db, Team, TeamIdentity, "team_id", dataset.provider, data, crosswalk
        )
        values = data.model_dump(exclude={"external_id", "logo_url"})
        if not team.logo_url:
            values["logo_url"] = data.logo_url
        if dataset.provider == "mlb":
            values["mlb_id"] = int(data.external_id)
        changed = update(team, values)
        db.flush()
        ensure_identity(db, TeamIdentity, "team_id", team.id, dataset.provider, data.external_id)
        teams[data.external_id] = team.id
        report.record("teams", "created" if created else "updated" if changed else "unchanged")

    return teams


def _apply_players(db, dataset, report, crosswalk, teams, now):
    """Persist each player's membership and season statistics."""
    current_ids = set()
    for data in dataset.players:
        player, created = resolve(
            db, Player, PlayerIdentity, "player_id", dataset.provider, data, crosswalk
        )
        values = data.model_dump(
            exclude={
                "external_id",
                "team_external_id",
                "photo_url",
                "batting",
                "pitching",
                "fielding",
                "batting_scope",
                "pitching_scope",
            }
        )
        values.update(
            team_id=teams[data.team_external_id],
            is_current_roster=True,
            roster_source=dataset.provider,
        )
        if not player.photo_url:
            values["photo_url"] = data.photo_url
        if dataset.provider == "mlb":
            values["mlb_id"] = int(data.external_id)
        changed = update(player, values)
        player.roster_updated_at = now
        db.flush()
        ensure_identity(
            db, PlayerIdentity, "player_id", player.id, dataset.provider, data.external_id
        )
        current_ids.add(player.id)
        report.record("players", "created" if created else "updated" if changed else "unchanged")
        for kind, model in [("batting", BattingStats), ("pitching", PitchingStats)]:
            payload = getattr(data, kind)
            stats = (
                db.query(model).filter_by(player_id=player.id, season=dataset.season).one_or_none()
            )
            if stats is None and payload is not None:
                # The original import adopted unseasoned legacy rows on first refresh.
                stats = db.query(model).filter_by(player_id=player.id, season=None).one_or_none()
            if stats is None and payload is None:
                continue
            new_stats = stats is None
            if new_stats:
                stats = model(player_id=player.id)
                db.add(stats)
            schema = BattingStatsBase if kind == "batting" else PitchingStatsBase
            index = "ops_plus" if kind == "batting" else "era_plus"
            values = {key: getattr(payload, key, None) for key in schema.model_fields}
            if stats.component_release_id and (
                stats.season != dataset.season or dataset.provider != "mlb"
            ):
                stats.clear_components()
            if stats.reference_release_id:
                if stats.season == dataset.season and dataset.provider == "mlb":
                    values.pop(index)
                else:
                    stats.clear_reference()
            scope = getattr(data, f"{kind}_scope")
            values.update(
                season=dataset.season,
                source=dataset.provider,
                mlb_scope=scope.model_dump() if scope and dataset.provider == "mlb" else None,
            )
            changed = update(stats, values)
            stats.imported_at = now
            report.record(kind, "created" if new_stats else "updated" if changed else "unchanged")

        _apply_fielding_splits(db, player.id, data.fielding, teams, report, now)

    return current_ids


def _apply_fielding_splits(db, player_id, splits, teams, report, now):
    existing = {
        (row.position, row.team_id): row
        for row in db.query(FieldingStats).filter_by(player_id=player_id, season=report.season)
    }
    seen = set()
    for split in splits:
        team_id = teams[split.team_external_id] if split.team_external_id is not None else None
        key = (split.position, team_id)
        if key in seen:
            raise ValueError(f"Duplicate fielding split for player {player_id} at {split.position}")
        seen.add(key)
        row = existing.pop(key, None)
        created = row is None
        if created:
            row = FieldingStats(player_id=player_id, position=split.position, team_id=team_id)
            db.add(row)
        changed = update(
            row, {"uzr": split.uzr, "season": report.season, "source": report.provider}
        )
        row.imported_at = now
        report.record("fielding", "created" if created else "updated" if changed else "unchanged")
    for stale in existing.values():
        db.delete(stale)


def _mark_roster_departures(db, dataset, report, current_ids, now):
    # Only imported membership is authoritative; keep unrelated/manual rows intact.
    mapped_ids = {
        row.player_id for row in db.query(PlayerIdentity).filter_by(provider=dataset.provider)
    }
    for player in db.query(Player).all():
        if player.id not in mapped_ids and player.roster_source is None:
            continue
        if player.id not in current_ids and player.is_current_roster:
            player.is_current_roster = False
            player.roster_source = dataset.provider
            player.roster_updated_at = now
            report.record("roster_departures", "updated")


def ensure_identity(db, model, fk, local_id, provider, external_id):
    existing = db.query(model).filter_by(provider=provider, external_id=external_id).one_or_none()
    if existing and getattr(existing, fk) != local_id:
        raise ValueError("External identity already belongs to a different local UUID")
    if not existing:
        db.add(model(provider=provider, external_id=external_id, **{fk: local_id}))
        db.flush()


@contextmanager
def import_connection(engine):
    if engine.dialect.name != "postgresql":
        raise ValueError("Imports require PostgreSQL advisory locking")
    with engine.connect() as connection:
        locked = connection.execute(
            text("SELECT pg_try_advisory_lock(:key)"), {"key": LOCK_ID}
        ).scalar()
        connection.commit()
        if not locked:
            raise RuntimeError("Another import is already running")
        try:
            yield connection
        finally:
            connection.rollback()
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": LOCK_ID})
            connection.commit()


def run_import(provider, engine, season, apply=False, crosswalk=None):
    report = ImportReport(provider.name, season)
    with import_connection(engine) as connection:
        dataset = provider.fetch(season)
        if dataset.provider != provider.name or dataset.season != season:
            raise ValueError("Provider returned a different source or season")
        with Session(bind=connection, autoflush=False) as db:
            try:
                apply_dataset(db, dataset, report, crosswalk)
                if apply:
                    db.commit()
                    report.applied = True
                else:
                    db.rollback()
            except Exception:
                db.rollback()
                raise
    report.completed_at = datetime.now(timezone.utc).isoformat()
    return report
