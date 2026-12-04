"""Reconcile a paired, local WAR release against the already committed MLB snapshot."""

import hashlib
import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.config import settings
from app.ingestion.contracts import SeasonScope
from app.ingestion.reference import ERA, OPS, read_archive, reconcile
from app.ingestion.service import import_connection
from app.models import BattingStats, PitchingStats, Player, PlayerIdentity, ReferenceRelease

CALCULATION_VERSION = 1


@dataclass
class Coverage:
    counts: Counter = field(default_factory=Counter)
    unresolved_ids: dict[str, list[str]] = field(default_factory=dict)
    blockers: list[str] = field(default_factory=list)

    def unresolved(self, status, mlb_id):
        self.counts[status] += 1
        self.unresolved_ids.setdefault(status, []).append(mlb_id)


def stage_role(db, model, metric, source_file, season):
    results = []
    report = Coverage()
    query = (
        db.query(model, PlayerIdentity.external_id)
        .join(Player, Player.id == model.player_id)
        .join(PlayerIdentity, PlayerIdentity.player_id == Player.id)
        .filter(
            PlayerIdentity.provider == "mlb",
            Player.is_current_roster.is_(True),
            model.source == "mlb",
            model.season == season,
        )
        .order_by(PlayerIdentity.external_id)
        .with_for_update(of=model)
    )
    eligible = missing = 0
    checked_teams, expected_teams = set(), set()
    seen = set()
    for stats, mlb_id in query:
        seen.add(mlb_id)
        if stats.mlb_scope is None:
            report.unresolved("missing_mlb_scope", mlb_id)
            continue
        scope = SeasonScope.model_validate(stats.mlb_scope)
        rows = source_file.players.get(mlb_id)
        if scope.total.opportunities:
            eligible += 1
            expected_teams.update(k for k, v in scope.teams.items() if v.opportunities)
        if not rows:
            if scope.total.opportunities:
                missing += 1
                report.unresolved("missing_reference", mlb_id)
                if stats.reference_release_id:
                    report.blockers.append(f"Previously published player {mlb_id} missing")
            else:
                report.counts["no_reference_or_opportunities"] += 1
            continue
        result = reconcile(rows, scope, season, metric)
        if result.status not in {"ready", "undefined", "no_opportunities"}:
            report.unresolved(result.status, mlb_id)
            continue
        report.counts[result.status] += 1
        checked_teams.update(k for k, v in scope.teams.items() if v.opportunities)
        method = "published" if len(rows) == 1 else "combined"
        signature = hashlib.sha256(json.dumps(stats.mlb_scope, sort_keys=True).encode()).hexdigest()
        results.append((stats, result.value, method, signature))
    report.counts["eligible"] = eligible
    report.counts["outside_mlb_snapshot"] = len(source_file.players.keys() - seen)
    if not eligible or expected_teams - checked_teams:
        report.blockers.append("No aligned positive workload for one or more eligible teams")
    # Catch cleanly truncated files even on the first publication. Individual lagging
    # debuts can be retried without falsely advancing their release date.
    if eligible and missing / eligible > 0.05:
        report.blockers.append("More than 5% of eligible MLB players missing from the file")
    return report, results


def run_reference_import(engine, archive, season, *, apply=False):
    if apply and not settings.reference_stats_enabled:
        raise ValueError("Reference publication is disabled")
    if season != settings.active_season:
        raise ValueError("Reference import must use the active MLB season")
    date, files = read_archive(archive, season)
    hashes = (files[OPS].digest, files[ERA].digest)
    with import_connection(engine) as connection, Session(bind=connection) as db:
        latest = (
            db.query(ReferenceRelease)
            .filter_by(season=season)
            .order_by(ReferenceRelease.release_date.desc())
            .first()
        )
        if latest and date < latest.release_date:
            raise ValueError("Archive predates the latest published release")
        if latest and latest.release_date == date:
            if (
                hashes != (latest.batting_sha256, latest.pitching_sha256)
                or latest.calculation_version != CALCULATION_VERSION
            ):
                raise ValueError(
                    "Archive contents or calculation version changed for a published date"
                )
            release = latest
        else:
            release = ReferenceRelease(
                season=season,
                release_date=date,
                batting_sha256=hashes[0],
                pitching_sha256=hashes[1],
                calculation_version=CALCULATION_VERSION,
                published_at=datetime.now(timezone.utc),
            )
        coverage, staged = {}, {}
        for metric, model in ((OPS, BattingStats), (ERA, PitchingStats)):
            coverage[metric.key], staged[metric] = stage_role(
                db, model, metric, files[metric], season
            )
        blockers = [
            f"{key}: {reason}" for key, report in coverage.items() for reason in report.blockers
        ]
        if apply:
            if blockers:
                raise ValueError("Incomplete reference release: " + ", ".join(blockers))
            db.add(release)
            for metric, rows in staged.items():
                for stats, value, method, signature in rows:
                    prior = stats.reference_release
                    if (
                        prior
                        and (prior.batting_sha256, prior.pitching_sha256) == hashes
                        and prior.calculation_version == CALCULATION_VERSION
                        and stats.reference_input_hash == signature
                    ):
                        continue
                    setattr(stats, metric.key, value)
                    stats.reference_release = release
                    stats.reference_method = method
                    stats.reference_input_hash = signature
            db.commit()
    return {
        "season": season,
        "release_date": date.isoformat(),
        "applied": apply,
        "coverage": {
            k: {"counts": dict(v.counts), "unresolved_ids": v.unresolved_ids}
            for k, v in coverage.items()
        },
        "blockers": blockers,
    }
