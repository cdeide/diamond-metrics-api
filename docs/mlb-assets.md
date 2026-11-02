# MLB image assets

Apply migrations with `python -m alembic upgrade head`, then run
`python -m app.sync_assets --apply` to populate image URLs for existing teams
and the six verified seed players. Omit `--apply` for a preview. Existing custom
images are preserved. Unknown player names are skipped for manual identity review.

Identities come from https://statsapi.mlb.com/api/v1/teams?sportId=1 and the MLB
people API. Logos use `https://www.mlbstatic.com/team-logos/{mlb_id}.svg`;
headshots use MLB's image CDN at
`https://img.mlbstatic.com/mlb-photos/image/upload/w_640,f_png/v1/people/{mlb_id}/headshot/silo/current`.
The sync checks every image before committing. Assets are referenced remotely,
not bundled; current headshots may show uniforms different from the seeded roster.
MLB and team marks remain the property of their respective owners.
