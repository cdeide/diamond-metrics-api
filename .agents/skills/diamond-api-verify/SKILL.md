---
name: diamond-api-verify
description: Verify changes and behavior-preserving refactors in Diamond Metrics API, including isolated PostgreSQL persistence checks. Use for API code changes; not for documentation-only edits or deployment.
---

# API verification

Read the repository `AGENTS.md` and current diff. Identify HTTP contract, query, ingestion, and migration changes. Use the repo virtual environment and `requirements-dev.txt`.

1. Run `python scripts/check.py` for lint, formatting, and fixture/unit coverage.
2. For query, persistence, schema, or ingestion changes, run the full suite against a disposable PostgreSQL 15 instance. The runner requires both `DATABASE_URL` and `TEST_DATABASE_URL` to identify the same `localhost` or `127.0.0.1` database named `ingestion_test` on port `55439`. Use a test-only `SECRET_KEY`.
3. A local instance can be created with `docker run -d --name diamond-api-agent-tests -p 127.0.0.1:55439:5432 -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=ingestion_test postgres:15`. Check whether the name/port is already in use first; do not replace an existing container. Wait for `docker exec diamond-api-agent-tests pg_isready -U postgres` to succeed.
4. In the check process, set both URLs to `postgresql://postgres:postgres@127.0.0.1:55439/ingestion_test`, then run `python scripts/check.py --full`. Keep these variables process-scoped; do not rewrite `.env`. The runner creates ORM tables; persistence tests drop/recreate test tables. ORM table creation alone does not validate Alembic history; the auth migration tests cover their migration path separately.
5. If migrations changed, inspect revision ordering and test upgrade behavior separately against an explicitly disposable target. Auth migration tests run real Alembic history in a temporary schema on the guarded test database and supply a connection through `Config.attributes["connection"]`. `alembic.ini` has its own connection URL; do not assume `DATABASE_URL` redirects Alembic.
6. Clean up only containers/volumes created for this run. Report commands, outcomes, skips, and any migration or contract coverage gap.

For refactors, check transaction scope, advisory-lock lifetime, identity mapping, null handling, and public response shapes against the prior implementation. Do not fetch live MLB data to make deterministic fixture tests pass. Do not change tests to conceal a behavior regression.
