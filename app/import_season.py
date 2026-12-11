"""Preview or persist one regular-season MLB leaderboard and optional offensive bundle."""

import argparse
import json
from pathlib import Path

from app.database import engine
from app.ingestion.season_history import import_season


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument(
        "--mlb",
        type=Path,
        required=True,
        help="Complete MLB regular-season hitting or pitching leaderboard JSON",
    )
    parser.add_argument(
        "--bundle", type=Path, help="Directory containing manifest.json and hitters.json"
    )
    parser.add_argument(
        "--teams", type=Path, help="MLB season team directory for missing identities"
    )
    parser.add_argument(
        "--stints",
        type=Path,
        help="MLB people response with whole-season and team splits for traded players",
    )
    parser.add_argument("--reference-archive", type=Path)
    parser.add_argument(
        "--pitch-file", action="append", nargs=2, default=[], metavar=("MLB_HITTER_ID", "FILENAME")
    )
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    result = import_season(
        engine,
        args.season,
        args.mlb,
        folder=args.bundle,
        team_file=args.teams,
        stints_file=args.stints,
        archive=args.reference_archive,
        player_pitches=args.pitch_file,
        apply=args.apply,
    )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
