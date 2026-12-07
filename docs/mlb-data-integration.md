# MLB ingestion: operator runbook

## Prepared, not executed

The migration and import CLI are ready for you to run. Implementation verification must
not run Alembic migrations or `python -m app.import_data`, even in preview mode.
Tests invoke the service with synthetic fixtures in disposable PostgreSQL.

## Run in this order

1. Review changes and back up your existing database using your normal backup procedure.
   Preserve the backup outside the application database.
2. Activate the backend virtual environment. Check the database configuration.
   Set `DATA_PROVIDER=mlb` and `ACTIVE_SEASON=2026` in your environment or backend
   `.env`; these are already the defaults. No MLB API key is required.
3. Apply migrations yourself:

   ```powershell
   python -m alembic upgrade head
   ```

   The migration follows `c273cf029b13`. It creates UUID identity tables, backfills
   MLB mappings, adds roster/stat metadata, and enforces one stat row per player
   per kind. Duplicate existing rows stop migration with player UUIDs to investigate;
   no rows are automatically deleted. Legacy stats retain an unknown season and
   are hidden from active-season reads until refreshed.
4. Preview yourself:

   ```powershell
   python -m app.import_data
   ```

   Preview fetches MLB data and exercises persistence, then rolls back. Review
   team/player/stat counts and conflicts. The output shows `applied: false`.
   Apply fetches fresh data, so counts can change between runs.
5. Apply yourself:

   ```powershell
   python -m app.import_data --apply
   ```

6. Restart the backend if configuration changed. Verify all 30 MLB teams, several
   rosters/profiles, batting/pitching totals, search, season labels and unavailable
   metrics displayed as an em dash. Existing local UUID links should still work.

Do not rerun the sample seed script to refresh MLB data: it contains sample statistics
and older identities. Use the import command for subsequent refreshes.

## Behavior and limitations

- Current 40-man membership is combined with regular-season totals for `ACTIVE_SEASON`.
  This is not a historical roster import or a live scoreboard.
  Membership follows MLB's `40Man` endpoint, which can also include players on
  the 60-day injured list. All returned players are retained, so displayed rosters
  can exceed 40; `is_current_roster` means present in this provider response.
- Every database primary key and foreign key is a local UUID. MLB IDs are metadata;
  provider mappings have their own independent UUIDs.
- Missing teams, empty rosters, duplicate memberships, incomplete biography
  batches, and ambiguous traded-player totals fail closed. Retry if a trade changes
  membership mid-fetch. Stats hydration requests `type=[season,sabermetrics]` for
  hitting, pitching, and fielding. If MLB omits hydration, the adapter confirms
  the same scopes through the player's dedicated stats
  endpoint. An explicit empty list means unavailable stats; an absent or malformed
  fallback response still fails the import.
- People requests are batched in groups of 50. Teams/rosters use full-list endpoints;
  there is no unimplemented paginated endpoint. The first live preview should confirm
  MLB's hydration response matches the expected shape.
- Provider-owned names, biographies, team assignments and stats refresh on import.
  Missing stats replace old values with null; actual zero values are retained.
  The batting and pitching endpoints include the available MLB sabermetrics
  alongside standard totals. Each stat type selects its own whole-season split.
  Batting and pitching WAR remain separate. The existing integer `wrc_plus`
  rounds the upstream value; `wrc_plus_unrounded` preserves its precision.
  OPS+, ERA+, WAA, bWAR and the three supplemental defensive run totals come from the optional [Baseball-Reference import](baseball-reference-import.md), disabled by default. MLB season fielding appearances establish which defensive stats apply. Pitching `era_minus` uses the ERA−
  scale. ISO is derived from SLG minus AVG; missing K/9 and BB/9 use outs.
- After upgrading through revision `4b74e5ad91f8`, refresh the snapshot to
  populate the advanced fields. `GET /fielding-stats/player/{player_id}` returns
  active-season UZR splits by position. A team-specific split carries its local
  team UUID. A null team ID identifies a provider row covering all teams at that
  position. A total may coexist with individual stints, so adding every row
  double counts. An empty list means there are no stored splits for the requested
  player and active season. Imports remove superseded splits for refreshed players.
- Departed members retain their UUID and last-known team, with
  `is_current_roster=false`. Roster responses exclude them. Unmapped manual players
  remain untouched. Departed players keep their last snapshot and timestamp.
- Existing image URLs are preserved. New records receive MLB URLs; image fallbacks
  handle unavailable images without blocking imports.
- A PostgreSQL advisory lock spans fetch and apply. Requests have 30-second timeouts,
  250ms minimum spacing and up to three transient-error retries. Long Retry-After
  delays abort for the operator to retry later.
- All writes commit together. Failures roll back and exit nonzero with JSON error
  output. A connection failure during commit can make the outcome uncertain:
  inspect the database and safely rerun the idempotent import.
- On rollover, change `ACTIVE_SEASON`, restart the backend and import. Older
  snapshots immediately disappear from current reads. This release replaces
  snapshots and does not retain history.

## Another provider or a future scheduler

Implement `DataProvider.fetch(season) -> Dataset` and register it in `create_provider`.
Return normalized records, complete roster coverage and whole-season statistics.

Reviewed crosswalk entries are keyed by `(provider, "teams" | "players", external_id)`
with existing local UUID objects as values. Pass them to the service or prepopulate
identity mappings. Never derive local UUIDs from external IDs, match unfamiliar
players by name, or rewrite foreign keys to upstream IDs.

Unmapped records during a provider switch require reviewed crosswalks. This is an
operator integration task, not automatic matching. Existing `mlb_id` fields remain
compatibility metadata. A future scheduler can call `run_import`; this release
has no scheduler or public import endpoint.

## Fixture verification

Use disposable PostgreSQL at localhost port 55439, database `ingestion_test`.
Set both `TEST_DATABASE_URL` and `DATABASE_URL` to that isolated database and
`SECRET_KEY` to a test-only value before running:

```powershell
python -m unittest tests.test_ingestion tests.test_search_parser tests.test_search_postgres tests.test_team_roster -v
```

Ingestion tests create/drop ORM tables only in that specifically guarded database.
They never execute migrations or the CLI. Never point these tests at the application
database. Live ingestion and migration execution are separate owner-run checks.
