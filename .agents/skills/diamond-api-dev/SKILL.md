---
name: diamond-api-dev
description: Start, resume, and verify the local Diamond Metrics API development stack with PostgreSQL, FastAPI reload, and game sync. Use when preparing backend or full-stack local development, not for deployment or disposable test databases.
---

# Start API development

Read `AGENTS.md`, `docker-compose.yml`, and `docs/game-scoreboard.md` from the repository root. Preserve the current working tree and existing database. Ordinary startup should not require source edits.

## Inspect before starting

- Check Docker readiness, the Compose `db` service, port 8000, and the API health endpoint. Inspect process command lines when needed to identify this repo's API and `app.sync_games --watch` worker. Reuse healthy matching processes; a listening port alone does not identify the service. Do not terminate unrelated listeners.
- Use `venv/Scripts/python.exe` on Windows or the activated repo environment elsewhere. If absent, create a Python 3.11 environment and install `requirements-dev.txt`. Install from pinned requirements when dependencies are missing; do not upgrade packages as part of routine startup.
- Check that `.env` provides `DATABASE_URL` and `SECRET_KEY` without printing their values. For a fresh local setup, use the database defined by Compose, generate a local secret, and keep the file ignored. Never overwrite an existing environment file. Development startup must not inherit a disposable test database URL.
- If Docker is stopped, start Docker Desktop on Windows with a hidden window and poll its readiness with bounded checks. On failure, inspect its error/logs and report the concrete blocker. Do not factory-reset Docker or delete persistent volumes.

## Start missing services

Run commands from the API root. Examples use Windows PowerShell; use the activated Python executable on other platforms.

```powershell
docker compose up -d db
docker compose exec -T db pg_isready -U postgres -d diamond_metrics
.\venv\Scripts\python.exe -m alembic current
.\venv\Scripts\python.exe -m alembic heads
```

Wait for PostgreSQL readiness before migrations or server startup. Verify that the application's database and Alembic's `sqlalchemy.url` identify the intended local development database: `alembic.ini` is separate from application settings. Review pending migrations and apply routine local upgrades with `python -m alembic upgrade head` when needed. Do not reset or downgrade the database to resolve a startup failure.

For each missing process, launch the following in a persistent development session:

```powershell
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
.\venv\Scripts\python.exe -u -m app.sync_games --watch
```

These are two long-running processes, not sequential commands in one blocking terminal. When using Windows `Start-Process`, set `-WorkingDirectory` to the API root, use `-WindowStyle Hidden`, capture each PID, and redirect stdout/stderr to separate files under ignored `venv/dev-logs/`. Keep them running after the task. If an existing API runs on another port, coordinate its actual URL with the mobile configuration instead of launching a duplicate.

If data is missing, inspect counts and provider mappings. The seed script is sample data, not a startup requirement. For a genuinely uninitialized local MLB dataset, follow `docs/mlb-data-integration.md`; preview `python -m app.import_data` before applying it. Do not overwrite populated season data merely to start the server. Game sync may remain degraded when the provider is unavailable; report that separately from API readiness.

## Verify and hand off

- `GET /health` must report `status: ok`; also request `/teams/` or `/players/` to verify database-backed access.
- Inspect the game worker log and `/games` freshness. A successfully refreshed empty slate is valid.
- For a phone client, verify the API using the computer's current active Wi-Fi/Ethernet IPv4 address as well as loopback. Determine it at startup; never hardcode a previous session's address.
- Report the API URL, docs URL, database/data readiness, game-sync status, logs, and how to stop the processes you started. Distinguish successful host checks from an actual phone connection test.

If the user requests the entire mobile stack, continue with the sibling mobile repo's `.agents/skills/diamond-mobile-dev/SKILL.md`, reusing this backend. On requested shutdown, stop only identified project processes; `docker compose stop db` preserves its data. Never use `down -v` for routine shutdown.
