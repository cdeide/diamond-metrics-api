# Diamond Metrics API

A FastAPI-based REST API for baseball statistics and roster management.

## Tech Stack

- **FastAPI** - Modern Python web framework
- **PostgreSQL** - Database
- **SQLAlchemy** - ORM
- **Alembic** - Database migrations
- **Docker** - PostgreSQL containerization
- **JWT** - Authentication

## Features

- User authentication with JWT tokens
- MLB team and player data
- Advanced batting and pitching statistics (wRC+, OPS+, ERA+, FIP, WAR, etc.)
- Protected routes for data modification
- Automatic API documentation via Swagger/OpenAPI

## Prerequisites

- **Python 3.10+** (3.11+ recommended)
- **Docker Desktop** - For running PostgreSQL
- **Git Bash** - For Windows users

## Setup Instructions (Windows - Git Bash)

### 1. Clone the Repository

```bash
git clone git@github.com:cdeide/diamond-metrics-api.git
cd diamond-metrics-api
```

### 2. Install Python Dependencies

Create and activate virtual environment:
```bash
python -m venv venv
source venv/Scripts/activate
```

Upgrade pip and install packages:
```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Configure Environment Variables

Create a `.env` file in the project root:
```bash
touch .env
```

Add the following to `.env`:

DATABASE_URL=postgresql://postgres:postgres@localhost:5432/diamond_metrics
SECRET_KEY=changethislater
DEBUG=True

### 4. Start PostgreSQL with Docker

Make sure Docker Desktop is running, then:
```bash
docker compose up -d
```

Verify the container is running:
```bash
docker ps
```

### 5. Run Database Migrations

```bash
venv/Scripts/alembic upgrade head
```

### 6. Seed the Database

Populate with all 30 MLB teams and sample players:
```bash
python -m app.seed
```

### 7. Start the Development Server

For local development only:
```bash
uvicorn app.main:app --reload
```

For mobile app development (accessible from phone on same WiFi):
```bash
uvicorn app.main:app --reload --host 0.0.0.0
```

**Note:** When using `--host 0.0.0.0`, you may need to allow port 8000 through Windows Firewall:
```powershell
# Run in PowerShell as Administrator:
netsh advfirewall firewall add rule name="FastAPI Dev Server" dir=in action=allow protocol=TCP localport=8000
```

### 8. Access the API

- **Swagger UI Documentation:** http://localhost:8000/docs
- **Health Check:** http://localhost:8000/health

## API Endpoints

### Authentication
- `POST /auth/register` - Create new user account
- `POST /auth/login` - Login and receive JWT token
- `GET /auth/me` - Get current user info (requires auth)

### Teams
- `GET /teams/` - Get all teams
- `GET /teams/{team_id}` - Get team by ID
- `POST /teams/` - Create team (requires auth)

### Players
- `GET /players/` - Get all players
- `GET /players/{player_id}` - Get player by ID
- `POST /players/` - Create player (requires auth)

### Stats
- `GET /batting-stats/` - Get all batting stats
- `GET /batting-stats/player/{player_id}` - Get batting stats for player
- `POST /batting-stats/` - Create batting stats (requires auth)
- `PUT /batting-stats/{stats_id}` - Update batting stats (requires auth)

- `GET /pitching-stats/` - Get all pitching stats
- `GET /pitching-stats/player/{player_id}` - Get pitching stats for player
- `POST /pitching-stats/` - Create pitching stats (requires auth)
- `PUT /pitching-stats/{stats_id}` - Update pitching stats (requires auth)

## Development Workflow

### Daily Startup

1. Start Docker (if not running):
```bash
   docker compose up -d
```

2. Activate virtual environment:
```bash
   source venv/Scripts/activate
```

3. Start the server:
```bash
   uvicorn app.main:app --reload --host 0.0.0.0
```

### Creating New Database Migrations

After modifying models:
```bash
venv/Scripts/alembic revision --autogenerate -m "description of changes"
venv/Scripts/alembic upgrade head
```

### Stopping Docker

```bash
docker compose down
```

To also remove the database volume (⚠️ deletes all data):
```bash
docker compose down -v
```

## Troubleshooting

**Port 8000 already in use:**
```bash
# Find and kill the process using port 8000
netstat -ano | findstr :8000
taskkill /PID <PID> /F
```

**Database connection errors:**
- Make sure Docker is running: `docker ps`
- Restart the database: `docker compose restart`

**Import errors:**
- Make sure venv is activated: `source venv/Scripts/activate`
- Reinstall dependencies: `pip install -r requirements.txt`

**Alembic command not found:**
- Use: `venv/Scripts/alembic` instead of `alembic`
- Or: `python -m alembic`
## MLB Data and Search

The full MLB ingestion workflow is documented in [MLB data integration](docs/mlb-data-integration.md).
For production provider data, use `python -m app.import_data --apply` after migrations.
The seed command above is for sample data.

- `GET /search?q=...` searches teams, players, and supported statistics.
- `GET /teams/{team_id}/roster` returns the current team roster.
- `GET /games?date=YYYY-MM-DD` returns the persisted game slate.
- Run `python -m app.sync_games --watch` to refresh game snapshots.
- See [game scoreboard](docs/game-scoreboard.md) for sync and full-stack startup details.

Expo Web can use `http://localhost:8081` or `http://127.0.0.1:8081`.
With `DEBUG=True`, HTTP browser origins on loopback or private LAN addresses
are also supported on other ports. Native Expo Go requests do not require CORS.

## Code Style and Checks

Install the development tools with `python -m pip install -r requirements-dev.txt`.
Run these commands from the API repository:

```bash
python -m ruff format app tests
python -m ruff check app tests
python -m ruff format --check app tests
python -m unittest discover -s tests
```

The ingestion entry point in `app/ingestion/service.py` coordinates named steps for
identity reconciliation, teams, players, and roster departures. Each step stays
inside the caller's transaction. Model and schema package exports are explicit.

Persistence tests for ingestion and games require `TEST_DATABASE_URL` pointing to
the disposable PostgreSQL database `localhost:55439/ingestion_test`. They refuse
other targets. See [game scoreboard](docs/game-scoreboard.md) for details.

## Agent workflow

Start with the [documentation index](docs/README.md) for shared API/mobile architecture
and runbooks. [Users and authentication](docs/architecture/users-and-auth.md) covers
account setup, native/browser sessions, permissions, migration, and configuration.
New accounts cannot modify shared baseball data; those routes require an explicitly
promoted administrator. Apply the auth migration before testing signup or sign-in.

Repository conventions live in [AGENTS.md](AGENTS.md). Reusable verification workflows
live in `.agents/skills/`; read the matching `SKILL.md` when working on code changes.

Use `python scripts/check.py` for local fixture checks and `python scripts/check.py --full` for isolated database checks.
The GitHub Actions workflow runs checks on pushes and pull requests. Making that
check required for merging is a separate repository ruleset setting.
