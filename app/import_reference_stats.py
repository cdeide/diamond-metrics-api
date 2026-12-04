"""Preview a saved daily archive against the local MLB snapshot. No network requests."""

import argparse
import json
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument(
        "--apply", action="store_true", help="Publish an accepted release when the feed is enabled"
    )
    args = parser.parse_args()
    from app.database import engine
    from app.ingestion.reference_service import run_reference_import

    try:
        report = run_reference_import(engine, args.archive, args.season, apply=args.apply)
    except Exception as error:
        print(json.dumps({"applied": False, "error": str(error)}), file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return int(bool(report["blockers"]))


if __name__ == "__main__":
    sys.exit(main())
