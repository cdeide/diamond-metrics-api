# MLB ingestion: operator runbook

Use the roster import to refresh current membership and active-season stats.
Use the [historical season import](#loading-a-league-wide-historical-season)
for completed seasons or a saved league-wide snapshot. Automated ingestion
tests use fixtures in disposable PostgreSQL.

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
   MLB mappings and adds roster/stat metadata. Revision `0ba6c2971e35` keys batting
   and pitching totals by player and season, and fielding by player, season,
   position and team. Duplicate existing rows stop the initial migration with player UUIDs to investigate;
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
  player and requested season. Imports remove superseded fielding splits only for
  the player and season being refreshed.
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
- On rollover, change `ACTIVE_SEASON`, restart the backend and import. This sets
  the default year for reads. Older seasons remain accessible by year.

## Reading a season

Pass `?season=2026` to `/batting-stats/`, `/pitching-stats/`, or a player's
batting, pitching or fielding endpoint. For example,
`GET /batting-stats/player/{player_uuid}?season=2025` returns that player's
2025 line. The team roster and search continue to use the active season.

`GET /batting-stats/player/{player_uuid}/history` returns one batting line per
stored regular season, newest first, or an empty list. Coverage can have gaps.
Clients should label aggregates by the seasons available. The response includes
MLB season team IDs when known, available plate and power counts, snapshot dates
and the same gated release metadata as the single-season endpoint. A missing
snapshot leaves the season visible. Counts and team IDs from the current MLB
scope take precedence. If a frozen bundle no longer matches the current line
and available scope, its supplemental counts and history snapshot date are
withheld; the original bundle is still available from the snapshot endpoint.
Unknown counts are null. Team IDs describe the season and do not replace the
player's current team or local identity.

An imported offensive bundle also supplies
`GET /batting-stats/player/{player_uuid}/snapshot?season=2026` for the frozen
MLB, Savant, derived and available Baseball-Reference stats, and
`GET /batting-stats/player/{player_uuid}/pitches?season=2026` for the included
pitch events. The snapshot response includes its source date. A missing bundle
returns 404. A player with no stored pitch log returns an empty list. The
December 2026 bundle includes a pitch log for Aaron Judge only. Supplemental
Baseball-Reference values require `REFERENCE_STATS_ENABLED=true` when serving.

## Loading a league-wide historical season

Use `app.import_season` for league-wide batting and pitching totals, including
players who have since retired or left an MLB roster. Save the complete regular-season
MLB leaderboard for the desired year. Request each group separately with
`stats=season,seasonAdvanced,sabermetrics`, `gameType=R`, `sportIds=1`,
`playerPool=ALL` and a limit covering every split. The importer checks
`totalSplits` and the year of every line. Save the MLB teams response for the
same year when the database lacks team mappings. [Example MLB hitting leaderboard](https://statsapi.mlb.com/api/v1/stats?group=hitting&stats=season,seasonAdvanced,sabermetrics&gameType=R&sportIds=1&playerPool=ALL&season=2025&limit=4000). [Example MLB team directory](https://statsapi.mlb.com/api/v1/teams?sportId=1&season=2025).

```sh
python -m app.import_season --season 2025 --mlb 2025-hitting.json --teams 2025-teams.json
python -m app.import_season --season 2025 --mlb 2025-hitting.json --teams 2025-teams.json --apply
python -m app.import_season --season 2025 --mlb 2025-pitching.json --teams 2025-teams.json --apply
```

Omitting `--apply` previews all writes and rolls back. Each invocation commits one
role and season under the same advisory lock as the roster import. Refreshing
a year replaces its cumulative totals, so replays and in-season refreshes do
not add games twice. Existing players retain their UUID and current membership.
Historical players first seen in a backfill are excluded from current rosters.
Available MLB metrics vary by year. Supply a matching offensive bundle to add
Savant values or pitch events for that year.

For the local 2026 offensive snapshot, set `DATA_DIR` to the directory containing
`2026/` and `2026-inputs/`. The manifest lists the regular-season scope,
source URLs, coverage and validated league totals. The archive must match its
Baseball-Reference release digest. Supply traded-player stints for the OPS+
reconciliation. Run the following with a verified local development database
and the reference feature enabled for the process. Append `--apply` to commit.

```sh
REFERENCE_STATS_ENABLED=true python -m app.import_season --season 2026 \
  --mlb "$DATA_DIR/2026-inputs/diamond-offseason-2026-mlb.json" \
  --stints "$DATA_DIR/2026-inputs/diamond-offseason-2026-stints.json" \
  --reference-archive "$DATA_DIR/2026-inputs/war_archive-2026-11-06.zip" \
  --bundle "$DATA_DIR/2026" --pitch-file 592450 judge-pitches.json
```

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
