"""Run repo checks; --full requires an explicitly isolated PostgreSQL database."""

import argparse
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="Include isolated database tests")
    args = parser.parse_args()
    environment = os.environ.copy()

    if args.full:
        database = environment.get("DATABASE_URL", "")
        test_database = environment.get("TEST_DATABASE_URL", "")
        target = urlsplit(database)
        if (
            not database
            or database != test_database
            or target.scheme not in {"postgresql", "postgresql+psycopg2"}
            or target.hostname not in {"localhost", "127.0.0.1"}
            or target.port != 55439
            or target.path != "/ingestion_test"
            or target.query
        ):
            parser.error(
                "Full checks require matching explicit URLs for localhost:55439/ingestion_test"
            )
    else:
        environment.pop("TEST_DATABASE_URL", None)
        # Settings must load, but fixture/unit tests do not connect to this address.
        environment["DATABASE_URL"] = (
            "postgresql://postgres:postgres@127.0.0.1:55439/ingestion_test"
        )
    environment.setdefault("SECRET_KEY", "local-checks-only")

    commands = [
        ["-m", "ruff", "check", "app", "tests", "scripts"],
        ["-m", "ruff", "format", "--check", "app", "tests", "scripts"],
    ]
    if args.full:
        commands.append(
            [
                "-c",
                "from app.database import Base, engine; import app.models; Base.metadata.create_all(engine)",
            ]
        )
        commands.append(["-m", "unittest", "discover", "-s", "tests"])
    else:
        commands.append(
            [
                "-m",
                "unittest",
                "tests.test_reference_stats",
                "tests.test_search_parser",
                "tests.test_ingestion",
                "tests.test_games",
                "tests.test_auth",
            ]
        )
    for command in commands:
        result = subprocess.run([sys.executable, *command], cwd=ROOT, env=environment)
        if result.returncode:
            return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
