"""Manual import entrypoint. Preview rolls back; --apply commits. Run migrations first."""

import argparse
import json
import sys
from dataclasses import asdict
from datetime import datetime, timezone


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Commit the validated import")
    args = parser.parse_args()
    from app.core.config import settings
    from app.database import engine
    from app.ingestion.mlb import create_provider
    from app.ingestion.service import run_import

    try:
        report = run_import(
            create_provider(settings.data_provider),
            engine,
            settings.active_season,
            apply=args.apply,
        )
        print(json.dumps(asdict(report), indent=2))
        return 0
    except Exception as error:
        print(
            json.dumps(
                {
                    "provider": settings.data_provider,
                    "season": settings.active_season,
                    "applied": False,
                    "validation_failures": [str(error)],
                    "completed_at": datetime.now(timezone.utc).isoformat(),
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
