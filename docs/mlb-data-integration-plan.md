# MLB data integration plan

## Scope and execution boundary

Implement MLB StatsAPI ingestion for teams, current 40-man rosters, biographies,
and current-season regular-season batting/pitching totals. Default season: 2026.
The owner runs migrations and the import command, including preview mode.
Implementation verification uses fixtures and a disposable database, never live imports.

## Architecture

The MLB adapter fetches and validates upstream responses, then returns provider-neutral
records. The import service reconciles identities and atomically upserts those records.
Application read paths access only PostgreSQL. A future scheduler can call the same
service; scheduling, games, standings, team totals, and historical browsing are deferred.

Provider configuration defaults to MLB. Future providers implement the same interface
and supply reviewed crosswalks to existing entities; switching preserves local UUIDs.

## Identity and persistence

Every persisted object has a locally generated UUID primary key. All foreign keys use
local UUIDs exclusively. Provider IDs are string metadata in separate identity tables
with their own UUID keys and unique provider/external-ID pairs.

Existing UUIDs survive imports. Migrations backfill MLB mappings from existing metadata;
reviewed seed IDs and team aliases reconcile sample records. Conflicting identities
fail the import. Unfamiliar players are never merged based on their names.

Keep one batting and one pitching snapshot per player, with season, source and freshness
metadata. Missing metrics are null. Reads and stat search use the active season.
Whole-season totals must not double-count team splits. Innings retain baseball outs
semantics. Departed members remain stored with their last-known team. Curated images
are preserved; image failures do not block imports.

## Verification and rollout

Verify fixture normalization, batch coverage, UUID relationships, idempotency, seed
reconciliation, transfers, departures, provider crosswalks, missing values, locking,
rollback, and season filtering in an isolated database created from ORM metadata.
Do not execute migrations or the import entrypoint during implementation.

Follow the [operator runbook](mlb-data-integration.md) to review and back up the database,
apply migrations, preview, apply, and check the app. Migration execution and live
upstream compatibility remain owner-run validation steps.
