"""Run once with --date YYYY-MM-DD, or continuously with --watch."""

import argparse
import logging
import time
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.database import engine
from app.ingestion.games import slate_today, sync_games
from app.models import Game

logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat)
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    if args.watch and args.date:
        parser.error("--date and --watch cannot be combined")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    while True:
        try:
            today = args.date or slate_today()
            logger.info("%s", sync_games(engine, today))
            if args.watch:
                yesterday = today - timedelta(days=1)
                with Session(engine) as db:
                    unresolved = (
                        db.query(Game.id)
                        .filter(
                            Game.game_date == yesterday,
                            Game.status.in_(["live", "scheduled", "delayed", "suspended", "other"]),
                        )
                        .first()
                    )
                if unresolved:
                    logger.info("%s", sync_games(engine, yesterday))
        except Exception:
            logger.exception("Game sync failed; retaining last successful snapshot")
            if not args.watch:
                return 1
        if not args.watch:
            return 0
        time.sleep(60)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        pass
