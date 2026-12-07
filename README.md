# Diamond Metrics API

The backend for [Diamond Metrics Mobile](https://github.com/cdeide/diamond-metrics-mobile). It imports MLB rosters and season statistics into PostgreSQL and serves them through FastAPI. A separate worker refreshes game snapshots so opening the scoreboard doesn't trigger a new request to MLB.

## From MLB data to a player profile

The [importer](app/ingestion/) matches MLB player IDs to local UUIDs and combines current 40-man rosters with regular-season totals for the configured season. A player keeps the same local identity when their team changes. The API also serves player and team search, account preferences, and favorite-player selections.

Missing statistics stay null. For example, the importer derives isolated power (ISO) from slugging percentage minus batting average when both values are available. The MLB adapter supplies WAR, wRC+ and FIP. OPS+, ERA+, WAA, bWAR and three defensive run components use a separate, disabled feed. See the [MLB ingestion guide](docs/mlb-data-integration.md) and [Baseball-Reference import guide](docs/baseball-reference-import.md) for field coverage.

## Run locally

You'll need Python 3.11 and Docker with Compose. Clone the repo, then create a virtual environment.

```sh
git clone https://github.com/cdeide/diamond-metrics-api.git
cd diamond-metrics-api
```

| Shell | Create | Activate |
| --- | --- | --- |
| macOS / Linux | `python3.11 -m venv venv` | `source venv/bin/activate` |
| Windows Git Bash | `py -3.11 -m venv venv` | `source venv/Scripts/activate` |

Install the dependencies and generate a signing key for your local environment.

```sh
python -m pip install -r requirements-dev.txt
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Create an ignored `.env` file in this directory. Paste the generated value after `SECRET_KEY=`. The database URL below matches Docker Compose and the development migration configuration in `alembic.ini`. The cookie setting is for local HTTP development.

```dotenv
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/diamond_metrics
SECRET_KEY=
DEBUG=True
AUTH_COOKIE_SECURE=false
```

Start PostgreSQL and check readiness. Once it reports `accepting connections`, apply the migrations.

```sh
docker compose up -d db
docker compose exec -T db pg_isready -U postgres -d diamond_metrics
python -m alembic upgrade head
```

### Choose data for your first run

| Goal | Command | What you'll see |
| --- | --- | --- |
| Explore a fresh local database offline | `python -m app.seed` | All 30 teams and a small set of sample players. |
| Explore MLB rosters and season totals | `python -m app.import_data` to preview, then `python -m app.import_data --apply` | Provider-backed data for `ACTIVE_SEASON` (default 2026). Requires internet access. Use the importer for subsequent refreshes. |

For the MLB scoreboard, run `python -m app.sync_games --watch` in a second activated terminal after importing MLB data. It refreshes the current slate. An offseason day can have no scheduled games. See the [scoreboard guide](docs/game-scoreboard.md) for date-specific syncs.

### Open the API

```sh
python -m uvicorn app.main:app --reload
```

Open [the team list](http://127.0.0.1:8000/teams/) after either data setup. Copy a team UUID into `GET /teams/{team_id}/roster` in [Swagger UI](http://127.0.0.1:8000/docs) to explore the imported roster. Team, player, and game reads are public. Changes to shared baseball records require an administrator account.

For Expo Go on a phone, add `--host 0.0.0.0` to the server command and follow the [mobile setup](https://github.com/cdeide/diamond-metrics-mobile#run-locally). To stop the local database, run `docker compose down`.

## Verification and architecture

Run `python scripts/check.py` for Ruff and fixture tests. CI runs `python scripts/check.py --full` against a disposable PostgreSQL database. The [verification guide](.agents/skills/diamond-api-verify/SKILL.md) specifies the isolated database required by the full suite.

- [Architecture and runbooks](docs/README.md)
- [Account sessions, permissions, and onboarding](docs/architecture/users-and-auth.md)
