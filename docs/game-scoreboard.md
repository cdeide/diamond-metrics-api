# Home game scoreboard

The API serves persisted game snapshots, never a live upstream request. MLB regular-season and postseason schedules use the official MLB date; "today" means America/New_York. Start times are UTC in the API and device-local in the UI. Games refresh every 60 seconds; independent client refreshes can add another minute of latency. Freshness becomes stale after 180 seconds.

## First setup (API repo)

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
docker compose up -d db
.\venv\Scripts\python.exe -m alembic upgrade head
```

Existing teams must have MLB provider identity mappings. If not already imported, run the existing roster/stat importer (this updates season data as well):

```powershell
.\venv\Scripts\python.exe -m app.import_data --apply
.\venv\Scripts\python.exe -m app.sync_games
```

From the mobile repo use `npm run dev:web` or `npm run dev:phone`. Both launch the sync worker and stop it with FastAPI when Expo exits. PostgreSQL stays running. Worker logs are in the mobile repo's `.expo/logs/game-sync-error.log` (Python logging uses stderr), with stdout in `game-sync.log`. Migrations are explicit, not performed by the launcher.

## Standalone sync

```powershell
.\venv\Scripts\python.exe -m app.sync_games --date 2026-10-01
.\venv\Scripts\python.exe -m app.sync_games --watch
```

The worker refreshes today's slate and yesterday's unresolved games. Advisory locking skips overlapping runs. Each date commits atomically; invalid data, missing mappings, or provider outages retain the last successful slate. Removed games stay in history but only snapshots from the latest successful sync are returned for a date. Doubleheaders retain distinct MLB IDs. No player or play-by-play records are imported here.

`GET /games?date=YYYY-MM-DD` returns `date`, `last_synced_at`, `freshness` (`fresh`, `stale`, `never_synced`), and `games`. Each game includes nested home/away teams. An empty successfully synced slate returns an empty games list; an uninitialized slate returns `never_synced`.

## Visual previews and checks

For fixture cards without depending on current live games, set `EXPO_PUBLIC_GAMES_PREVIEW=1` in the mobile repo's ignored `.env.local` and restart Expo. Set it to `0` (or remove it) and restart to return to real data. Alternatively, set `$env:EXPO_PUBLIC_GAMES_PREVIEW='1'` in the mobile terminal before `npm run dev:web` / `npm run dev:phone`. This flag is honored only in development. The mobile API client supplies eight fictional snapshots in the full `/games` response format, with real MLB team metadata and logos, refreshed Eastern dates, and no database writes. Scores and game IDs are fictional. The strip accepts a `previewSlate` prop for isolated loading/state previews. See the mobile README for scenario details.

Run API fixture tests with `.\venv\Scripts\python.exe -m unittest tests.test_games`. Database tests require `TEST_DATABASE_URL` pointing at disposable PostgreSQL `localhost:55439/ingestion_test`; they reject other targets. Run display tests from mobile with `node --experimental-default-type=module --test tests/game-display.test.mjs`.
