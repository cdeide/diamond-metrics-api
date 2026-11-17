# Diamond Metrics API

## Working agreements

- Read the current diff before editing; preserve existing user work. Keep unrelated fixes and dependency upgrades out of the task.
- Formatting comes from `ruff.toml` and `.editorconfig`. Run the formatter; do not invent another style.
- Use descriptive names and small functions with one responsibility. Extract a helper when it names a useful domain step, not merely to reduce line count.
- Keep routes focused on HTTP validation, authorization, and response mapping. Put ingestion and search behavior in their existing packages.
- Keep SQLAlchemy models, Pydantic schemas, and Alembic revisions consistent. Preserve local UUID relationships and explicit package exports.
- Do not change existing API contracts incidentally during refactoring. For intentional contract changes, inspect consumers in the sibling `diamond-metrics-mobile` repository and read its `AGENTS.md` before editing it.

## Domain constraints

- Start with `docs/README.md` for shared architecture and runbooks. Keep durable documentation centralized under API `docs/` and link new documents from that index.
- Read and update `docs/architecture/users-and-auth.md` in the same change when modifying accounts, permissions, sessions, onboarding, or preference contracts, including mobile behavior.

- Missing statistics are `None`, not zero. Baseball innings notation is not decimal arithmetic.
- Imports own their documented transaction and advisory-lock boundaries. Provider IDs map to local UUIDs; never replace local identity with a provider ID.
- The games API serves persisted snapshots. Keep live provider fetching in ingestion workers, with freshness and partial-failure semantics intact.
- Read `docs/mlb-data-integration.md` for roster/stat ingestion and `docs/game-scoreboard.md` for games work.

## Verification

Use Python 3.11 and install `requirements-dev.txt` in the repo virtual environment.
On Windows, invoke `venv/Scripts/python.exe`; elsewhere use the activated environment.

- `python scripts/check.py`: Ruff lint, formatting check, and fixture/unit tests without a database.
- `python scripts/check.py --full`: all tests using the disposable database described in the verification skill.
- `python -m ruff format app tests scripts`: apply formatting.

For persistence, query, schema, or ingestion changes, use the full checks. For documentation-only changes, check links and commands instead of rerunning application tests. Add tests for meaningful changed behavior, not formatting or source layout. Report skipped or unrun checks accurately.

Use `.agents/skills/diamond-api-verify/SKILL.md` when verifying API code changes or refactors. Keep these instructions and the skill updated when commands or architecture change. Do not store machine-specific IPs, credentials, generated output, or session history here.

## Local development startup

Use `.agents/skills/diamond-api-dev/SKILL.md` when asked to start or resume the local development stack. Reuse healthy project services and verify their readiness before reporting success.
