"""Import league-wide regular-season lines independently of current roster membership."""

import hashlib
import json
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.ingestion.mlb import normalize_stats, reconciliation_scope
from app.ingestion.reference import ERA, OPS, read_archive, reconcile
from app.ingestion.reference_service import CALCULATION_VERSION, StagedStats, publish_role
from app.ingestion.service import ensure_identity, import_connection, resolve, update
from app.models import (
    BattingStats,
    HitterPitch,
    PitchingStats,
    Player,
    PlayerIdentity,
    ReferenceRelease,
    SeasonSnapshot,
    Team,
    TeamIdentity,
)


def read_json(path: Path):
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream)


def season_blocks(payload, season):
    blocks = {}
    group = None
    for block in payload["stats"]:
        kind = block["type"]["displayName"]
        if kind not in {"season", "seasonAdvanced", "sabermetrics"}:
            raise ValueError(f"Unexpected MLB stat type: {kind}")
        role = block["group"]["displayName"]
        if role not in {"hitting", "pitching"} or group not in {None, role} or kind in blocks:
            raise ValueError("Supply one league file per role with distinct stat types")
        group = role
        rows = block["splits"]
        if len(rows) != block["totalSplits"]:
            raise ValueError("Incomplete MLB leaderboard; include all pages")
        by_id = {}
        for row in rows:
            key = str(row["player"]["id"])
            if (
                key in by_id
                or int(row["season"]) != season
                or row.get("gameType", "R") != "R"
                or row.get("sport", {}).get("id") != 1
            ):
                raise ValueError(f"Invalid player or season scope: {key}")
            by_id[key] = row
        blocks[kind] = by_id
    if not blocks.get("season"):
        raise ValueError("Missing MLB season totals")
    if any(data.keys() - blocks["season"].keys() for data in blocks.values()):
        raise ValueError("MLB supplemental line without a season total")
    return group, blocks


def snapshot_files(folder, season, player_pitches):
    manifest = read_json(folder / "manifest.json")
    if (manifest["season"], manifest["sport"], manifest["game_type"]) != (season, "MLB", "R"):
        raise ValueError("Snapshot manifest is for a different competition or season")
    date.fromisoformat(manifest["snapshot_date"])
    records = read_json(folder / "hitters.json")
    hitters = {str(r["mlb_id"]): r for r in records}
    if len(hitters) != len(records) or len(records) != manifest["counts"]["mlb_hitting_rows"]:
        raise ValueError("Duplicate or incomplete snapshot hitters")
    files = {"hitters.json"}
    logs = {}
    for player_id, filename in player_pitches:
        if (
            Path(filename).name != filename
            or filename in files
            or player_id in logs
            or player_id not in hitters
        ):
            raise ValueError("Invalid or repeated pitch file or hitter")
        files.add(filename)
        pitches = read_json(folder / filename)
        expected = hitters[player_id]["mlb"]["season"]["numberOfPitches"]
        if len(pitches) != expected or len({UUID(p["play_id"]) for p in pitches}) != expected:
            raise ValueError(f"Incomplete or duplicate pitch log for {player_id}")
        if any(
            date.fromisoformat(p["date"]).year != season
            or any(int(p[k]) < 1 for k in ("mlb_game_id", "at_bat_number", "pitch_number"))
            for p in pitches
        ):
            raise ValueError(f"Invalid season or pitch sequence for {player_id}")
        logs[player_id] = pitches
    if set(manifest["files"]) != files:
        raise ValueError("Supply every pitch file declared in the manifest with its MLB hitter ID")
    for key, total in manifest["league_totals_checked_against_all_30_teams"].items():
        if sum(r["mlb"]["season"][key] for r in records) != total:
            raise ValueError(f"Snapshot league total disagrees for {key}")
    return manifest, hitters, logs


def reference_release(db, archive, season, manifest):
    if not settings.reference_stats_enabled:
        raise ValueError("Publishing Baseball-Reference values requires REFERENCE_STATS_ENABLED")
    day, files = read_archive(archive, season)
    ref = manifest["reference_release"]
    if day.isoformat() != ref["date"] or files[OPS].digest != ref["batting_member_sha256"]:
        raise ValueError("Reference archive differs from the snapshot manifest")
    hashes = (files[OPS].digest, files[ERA].digest)
    latest = (
        db.query(ReferenceRelease)
        .filter_by(season=season)
        .order_by(ReferenceRelease.release_date.desc())
        .first()
    )
    if latest and latest.release_date >= day:
        if (
            latest.release_date,
            latest.batting_sha256,
            latest.pitching_sha256,
            latest.calculation_version,
        ) != (day, *hashes, CALCULATION_VERSION):
            raise ValueError("Conflicting or newer reference release already stored")
        return latest, files[OPS].players
    release = ReferenceRelease(
        season=season,
        release_date=day,
        batting_sha256=hashes[0],
        pitching_sha256=hashes[1],
        calculation_version=CALCULATION_VERSION,
        published_at=datetime.now(timezone.utc),
    )
    db.add(release)
    return release, files[OPS].players


def season_player(db, split, teams):
    person = split["player"]
    key = str(person["id"])
    identity = SimpleNamespace(
        external_id=key, first_name=person["firstName"], last_name=person["lastName"]
    )
    player, created = resolve(db, Player, PlayerIdentity, "player_id", "mlb", identity, {})
    if created:
        team_id = teams.get(str(split["team"]["id"]))
        if team_id is None:
            raise ValueError(
                f"Missing local MLB team mapping for {split['team']['id']}; supply the season's teams file"
            )
        player.first_name, player.last_name = identity.first_name, identity.last_name
        player.team_id = team_id
        player.is_current_roster = False
        player.position = split["position"]["abbreviation"]
    player.mlb_id = int(key)
    db.flush()
    ensure_identity(db, PlayerIdentity, "player_id", player.id, "mlb", key)
    return player


def season_teams(db, team_file):
    teams = {r.external_id: r.team_id for r in db.query(TeamIdentity).filter_by(provider="mlb")}
    if team_file is None:
        return teams
    for raw in read_json(team_file)["teams"]:
        key = str(raw["id"])
        if key in teams:
            continue
        identity = SimpleNamespace(external_id=key, abbreviation=raw["abbreviation"])
        team, created = resolve(db, Team, TeamIdentity, "team_id", "mlb", identity, {})
        if created:
            team.name = raw["teamName"]
            team.city = raw["locationName"]
            team.abbreviation = identity.abbreviation
            team.league = raw["league"]["name"].removesuffix(" League")
            team.division = raw.get("division", {}).get("name", "").split(" ")[-1]
        team.mlb_id = int(key)
        db.flush()
        ensure_identity(db, TeamIdentity, "team_id", team.id, "mlb", key)
        teams[key] = team.id
    return teams


def store_pitches(db, stats_id, pitches):
    existing = {
        r.mlb_play_id: r for r in db.query(HitterPitch).filter_by(batting_stats_id=stats_id)
    }
    for pitch in pitches:
        play_id = UUID(pitch["play_id"])
        row = existing.pop(play_id, None)
        if row is None:
            db.add(HitterPitch(batting_stats_id=stats_id, mlb_play_id=play_id, data=pitch))
        elif row.data != pitch:
            row.data = pitch
    for stale in existing.values():
        db.delete(stale)


def remove_superseded_snapshot_data(db, season, hitters, logs):
    season_rows = select(BattingStats.id).join(Player).where(BattingStats.season == season)
    absent = season_rows.where(Player.mlb_id.not_in([int(key) for key in hitters]))
    db.query(BattingStats).filter(
        BattingStats.id.in_(absent), BattingStats.snapshot_record.is_not(None)
    ).update({BattingStats.snapshot_record: None}, synchronize_session=False)
    absent_logs = season_rows.where(Player.mlb_id.not_in([int(key) for key in logs]))
    db.query(HitterPitch).filter(HitterPitch.batting_stats_id.in_(absent_logs)).delete(
        synchronize_session=False
    )


def player_scope(split, group, season, stints):
    key = str(split["player"]["id"])
    person = stints.get(key)
    if not person and split.get("numTeams", 1) == 1:
        person = {
            "id": int(key),
            "stats": [
                {
                    "type": {"displayName": "season"},
                    "group": {"displayName": group},
                    "splits": [split],
                }
            ],
        }
    if not person:
        return None
    scope = reconciliation_scope(person, group, season)
    count = "plateAppearances" if group == "hitting" else "outs"
    if scope and (
        scope.total.opportunities != split["stat"].get(count)
        or any(split["stat"].get(k) != n for k, n in scope.actuals.items())
    ):
        raise ValueError(f"Stint inputs disagree with the season line for {key}")
    return scope


def player_metrics(key, blocks, record):
    raw = {kind: lines[key]["stat"] for kind, lines in blocks.items() if key in lines}
    if record:
        # The frozen export normalized provider placeholders and zero-denominator rates.
        if any(
            raw["season"].get(k) != record["mlb"]["season"].get(k)
            for k in ("hits", "atBats", "homeRuns", "plateAppearances", "totalBases")
        ):
            raise ValueError(f"Snapshot and MLB season totals disagree for {key}")
        raw = record["mlb"]
    return raw


def publish_batting_index(stats, key, scope, record, reference):
    release, source = reference
    if scope is None or key not in source:
        raise ValueError(f"Missing reference reconciliation inputs for {key}")
    index = reconcile(source[key], scope, stats.season, OPS)
    if record["baseball_reference"] != {"status": index.status, "ops_plus": index.value}:
        raise ValueError(f"Baseball-Reference OPS+ reconciliation failed for {key}")
    signature = hashlib.sha256(
        json.dumps(scope.model_dump(exclude={"fielding_positions"}), sort_keys=True).encode()
    ).hexdigest()
    publish_role(
        StagedStats(
            stats,
            index,
            None,
            "published" if len(source[key]) == 1 else "combined",
            signature,
        ),
        OPS,
        release,
    )


def store_season(db, season, group, blocks, teams, stints, hitters, logs, reference):
    model = BattingStats if group == "hitting" else PitchingStats
    rows = {r.player_id: r for r in db.query(model).filter_by(season=season)}
    counts = Counter()
    now = datetime.now(timezone.utc)
    for key, split in blocks["season"].items():
        player = season_player(db, split, teams)
        stats = rows.get(player.id)
        new = stats is None
        if new:
            stats = model(player_id=player.id, season=season)
            db.add(stats)
        record = hitters.get(key)
        raw = player_metrics(key, blocks, record)
        payload = normalize_stats(raw["season"], group, raw.get("sabermetrics", {}))
        values = payload.model_dump(exclude={"ops_plus", "era_plus"})
        if stats.reference_release_id is None:
            values["ops_plus" if group == "hitting" else "era_plus"] = None
        values["source"] = "mlb"
        if record:
            values["snapshot_record"] = record
        scope = player_scope(split, group, season, stints)
        if scope:
            # Preserve the separately collected positions for the reference defense import.
            if stats.mlb_scope and not scope.fielding_positions:
                scope = scope.model_copy(
                    update={"fielding_positions": stats.mlb_scope.get("fielding_positions", [])}
                )
            values["mlb_scope"] = scope.model_dump()
        elif stats.mlb_scope:
            values["mlb_scope"] = None
        changed = update(stats, values)
        if new or changed:
            stats.imported_at = now
        if reference:
            publish_batting_index(stats, key, scope, record, reference)
        if key in logs:
            db.flush()
            store_pitches(db, stats.id, logs[key])
        counts["created" if new else "updated" if changed else "unchanged"] += 1
    return dict(counts)


def import_season(
    engine,
    season,
    mlb_file,
    *,
    folder=None,
    team_file=None,
    stints_file=None,
    archive=None,
    player_pitches=(),
    apply=False,
):
    if not 1876 <= season <= 9999:
        raise ValueError("Invalid MLB season")
    group, blocks = season_blocks(read_json(mlb_file), season)
    manifest, hitters, logs = (
        snapshot_files(folder, season, player_pitches) if folder else (None, {}, {})
    )
    if manifest is not None and (group != "hitting" or hitters.keys() != blocks["season"].keys()):
        raise ValueError("Snapshot hitter IDs must match the entire MLB hitting leaderboard")
    if archive and not manifest:
        raise ValueError("Supply the snapshot manifest for this reference archive")
    if manifest and any("baseball_reference" in r for r in hitters.values()) and not archive:
        raise ValueError(
            "Supply the reference archive to validate the bundled Baseball-Reference stats"
        )
    if player_pitches and not manifest:
        raise ValueError("Pitch files require a snapshot manifest")
    stints = {str(p["id"]): p for p in read_json(stints_file)["people"]} if stints_file else {}
    with import_connection(engine) as connection, Session(bind=connection) as db:
        if manifest:
            saved = db.query(SeasonSnapshot).filter_by(season=season).one_or_none()
            if saved and saved.manifest["snapshot_date"] > manifest["snapshot_date"]:
                raise ValueError("Newer season snapshot already stored")
            if saved is None:
                db.add(SeasonSnapshot(season=season, manifest=manifest))
            else:
                remove_superseded_snapshot_data(db, season, hitters, logs)
                saved.manifest = manifest
        reference = reference_release(db, archive, season, manifest) if archive else None
        counts = store_season(
            db, season, group, blocks, season_teams(db, team_file), stints, hitters, logs, reference
        )
        db.flush()
        if apply:
            db.commit()
        return {
            "season": season,
            "group": group,
            "applied": apply,
            "players": counts,
            "pitches": sum(len(lines) for lines in logs.values()),
        }
