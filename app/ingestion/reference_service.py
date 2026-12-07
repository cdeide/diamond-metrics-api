"""Reconcile a paired, local WAR release against the already committed MLB snapshot."""

import hashlib
import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.config import settings
from app.ingestion.contracts import SeasonScope
from app.ingestion.reference import (
    ERA,
    OPS,
    IndexResult,
    component_totals,
    matching_games,
    read_archive,
    reconcile,
)
from app.ingestion.service import import_connection
from app.models import BattingStats, PitchingStats, Player, PlayerIdentity, ReferenceRelease

CALCULATION_VERSION = 1


@dataclass
class Coverage:
    counts: Counter = field(default_factory=Counter)
    defined_components: Counter = field(default_factory=Counter)
    unresolved_ids: dict[str, list[str]] = field(default_factory=dict)
    blockers: list[str] = field(default_factory=list)

    def unresolved(self, status, mlb_id):
        self.counts[status] += 1
        self.unresolved_ids.setdefault(status, []).append(mlb_id)


@dataclass
class StagedStats:
    row: BattingStats | PitchingStats
    index: IndexResult
    components: dict[str, Decimal | int | None] | None
    method: str
    signature: str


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
            if scope.total.opportunities or stats.component_release_id:
                if scope.total.opportunities:
                    missing += 1
                report.unresolved("missing_reference", mlb_id)
                if stats.reference_release_id or stats.component_release_id:
                    report.blockers.append(f"Previously published player {mlb_id} missing")
            else:
                report.counts["no_reference_or_opportunities"] += 1
            continue
        result = reconcile(rows, scope, season, metric)
        if result.status in {"scope_mismatch", "unknown_team"}:
            report.unresolved(result.status, mlb_id)
            continue
        if result.status == "missing_input":
            report.unresolved(result.status, mlb_id)
        else:
            report.counts[result.status] += 1
            checked_teams.update(k for k, v in scope.teams.items() if v.opportunities)
        components = None
        if metric == OPS and not matching_games(rows, scope, season):
            # A defensive appearance can change wins and runs without a plate appearance.
            report.unresolved("component_games_mismatch", mlb_id)
        else:
            components = component_totals(rows, metric, set(scope.fielding_positions))
            report.defined_components.update(
                key for key, value in components.items() if value is not None
            )
        method = "published" if len(rows) == 1 else "combined"
        # Position eligibility only affects the defensive components. Preserve v1 index signatures.
        index_scope = scope.model_dump(exclude={"fielding_positions"})
        signature = hashlib.sha256(json.dumps(index_scope, sort_keys=True).encode()).hexdigest()
        results.append(StagedStats(stats, result, components, method, signature))
    report.counts["eligible"] = eligible
    report.counts["outside_mlb_snapshot"] = len(source_file.players.keys() - seen)
    if not eligible or expected_teams - checked_teams:
        report.blockers.append("No aligned positive workload for one or more eligible teams")
    # Catch cleanly truncated files even on the first publication. Individual lagging
    # debuts can be retried without falsely advancing their release date.
    if eligible and missing / eligible > 0.05:
        report.blockers.append("More than 5% of eligible MLB players missing from the file")
    return report, results


def same_release_files(previous, release):
    return previous is not None and (
        previous.batting_sha256,
        previous.pitching_sha256,
        previous.calculation_version,
    ) == (release.batting_sha256, release.pitching_sha256, release.calculation_version)


def publish_role(staged, metric, release):
    row = staged.row
    # A v1 archive can be replayed after migration. Evaluate the new metrics even
    # when the previously published index and its reconciliation signature match.
    if staged.index.status != "missing_input":
        if (
            not same_release_files(row.reference_release, release)
            or row.reference_input_hash != staged.signature
        ):
            setattr(row, metric.key, staged.index.value)
            row.reference_release = release
            row.reference_method = staged.method
            row.reference_input_hash = staged.signature
    if staged.components is None:
        return
    if any(v is not None for v in staged.components.values()):
        if same_release_files(row.component_release, release) and all(
            getattr(row, "_" + key) == value for key, value in staged.components.items()
        ):
            return
        for key, value in staged.components.items():
            setattr(row, "_" + key, value)
        row.component_release = release
        row.component_method = staged.method
    elif row.component_release_id:
        row.clear_components()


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
                for staged_stats in rows:
                    publish_role(staged_stats, metric, release)
            db.commit()
    return {
        "season": season,
        "release_date": date.isoformat(),
        "applied": apply,
        "coverage": {
            k: {
                "counts": dict(v.counts),
                "defined_components": dict(v.defined_components),
                "unresolved_ids": v.unresolved_ids,
            }
            for k, v in coverage.items()
        },
        "blockers": blockers,
    }
