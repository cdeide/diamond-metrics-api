# Diamond Metrics documentation

This directory is the canonical reference for architecture and operations across
the API and mobile repositories. Start here when changing a feature or handing
work to another developer or agent. The API's `/docs` and `/openapi.json` describe
HTTP schemas; these documents explain ownership, lifecycle, and operational intent.

## Architecture references

- [Users, authentication, and onboarding](architecture/users-and-auth.md): account
  identity, permissions, native/browser sessions, onboarding, preferences, contracts,
  configuration, migrations, and verification.
- [MLB assets](mlb-assets.md): provider images and asset mapping.

## Operational and feature runbooks

- [MLB data ingestion](mlb-data-integration.md) covers roster refreshes, league-wide backfills, season-specific reads and transaction boundaries.
- [Baseball-Reference player stats](baseball-reference-import.md) covers offline preview, release gates and validation of OPS+, ERA+, WAA, bWAR and defensive runs.
- [Game scoreboard](game-scoreboard.md): persisted games, freshness, sync, and local startup.

## Planning documents

- [Baseball-Reference player statistics](baseball-reference-player-stats-plan.md)
  evaluates additional metrics and defines the OPS+ and ERA+ import and rollout.
- [Advanced player statistics sources](advanced-player-stat-sources.md) compares
  free and paid feeds, verifies sample values, and proposes an ingestion path.
- [MLB integration plan](mlb-data-integration-plan.md): planning context. Consult the
  implemented runbooks and source code for current behavior.

## Adding and maintaining documentation

- Put durable architecture references in `docs/architecture/`; keep operational
  runbooks under `docs/`. Link every new document from this index.
- Clearly distinguish implemented behavior from proposals. Prefer domain names
  over ticket numbers or agent names in filenames.
- Document interfaces, invariants, decisions, failure modes, configuration, and
  verification. Link to implementation and tests rather than copying entire files.
- Update affected documents in the same change as the architecture or contract.
  Cross-repository features have one canonical reference here, with links from mobile.
- Use relative links and portable commands. Do not commit secrets, machine-specific
  addresses, generated logs, screenshots, or conversation/session history.
