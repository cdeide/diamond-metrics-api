"""Game fixtures and opt-in disposable PostgreSQL integration tests."""

import copy
import json
import os
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import Base
from app.ingestion.games import (
    LOCK_ID,
    apply_games,
    fetch_games,
    normalize_game,
    slate_today,
    sync_games,
)
from app.models import Game, GameSlateSync, Team, TeamIdentity
from app.routers.games import get_games
from app.schemas.game import GameSlateResponse

FIXTURE = json.loads((Path(__file__).parent / "fixtures/mlb_games.json").read_text())
DAY = date(2026, 9, 25)


def client_for(*names):
    games = [copy.deepcopy(FIXTURE["states"][name]) for name in names]
    return Mock(
        get=Mock(
            return_value={
                "totalGames": len(games),
                "dates": [{"date": DAY.isoformat(), "games": games}],
            }
        )
    )


class GameNormalizationTests(unittest.TestCase):
    def test_states_and_live_indicators(self):
        for name, raw in FIXTURE["states"].items():
            game = normalize_game(raw)
            self.assertEqual(game.game_date, DAY)
            self.assertIsNotNone(game.start_time.tzinfo)
            if name not in {"live", "break"}:
                self.assertIsNone(game.outs)
                self.assertIsNone(game.first_occupied)
        live = normalize_game(FIXTURE["states"]["live"])
        self.assertEqual(
            (live.first_occupied, live.second_occupied, live.third_occupied), (True, False, True)
        )
        self.assertIsNone(normalize_game(FIXTURE["states"]["break"]).first_occupied)
        self.assertEqual(normalize_game(FIXTURE["states"]["extra"]).inning, 11)
        self.assertEqual(normalize_game(FIXTURE["states"]["doubleheader"]).game_number, 2)
        for state in ["delayed", "postponed", "suspended"]:
            self.assertEqual(normalize_game(FIXTURE["states"][state]).status, state)

    def test_unknown_scores_and_bases_are_not_zero(self):
        raw = copy.deepcopy(FIXTURE["states"]["live"])
        del raw["teams"]["home"]["score"]
        del raw["linescore"]["offense"]
        game = normalize_game(raw)
        self.assertIsNone(game.home_score)
        self.assertIsNone(game.first_occupied)
        scheduled = normalize_game(FIXTURE["states"]["scheduled"])
        self.assertIsNone(scheduled.home_score)

    def test_empty_incomplete_duplicate_and_invalid_payloads(self):
        self.assertEqual(fetch_games(Mock(get=Mock(return_value=FIXTURE["empty"])), DAY), [])
        for payload in [{}, {"totalGames": 1, "dates": []}]:
            with self.assertRaises(ValueError):
                fetch_games(Mock(get=Mock(return_value=payload)), DAY)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            fetch_games(client_for("live", "live"), DAY)
        raw = copy.deepcopy(FIXTURE["states"]["live"])
        raw["linescore"]["outs"] = 4
        with self.assertRaises(ValueError):
            normalize_game(raw)

    def test_eastern_date_midnight_and_dst(self):
        for utc_time, expected in [
            ("2026-10-02T03:59:00+00:00", date(2026, 10, 1)),
            ("2026-10-02T04:00:00+00:00", date(2026, 10, 2)),
            ("2026-01-02T04:30:00+00:00", date(2026, 1, 1)),
        ]:
            moment = datetime.fromisoformat(utc_time)
            with patch("app.ingestion.games.datetime") as clock:
                clock.now.side_effect = lambda tz: moment.astimezone(tz)
                self.assertEqual(slate_today(), expected)


@unittest.skipUnless(os.environ.get("TEST_DATABASE_URL"), "Requires disposable TEST_DATABASE_URL")
class GameDatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        url = make_url(os.environ["TEST_DATABASE_URL"])
        if (
            url.database != "ingestion_test"
            or url.host not in {"localhost", "127.0.0.1"}
            or url.port != 55439
        ):
            raise RuntimeError("Refusing tests outside disposable localhost:55439/ingestion_test")
        cls.engine = create_engine(url)

    def setUp(self):
        # Tests own only this temporary schema, not other disposable database data.
        with self.engine.begin() as conn:
            conn.execute(text("CREATE SCHEMA IF NOT EXISTS scoreboard_test"))
            conn.execute(text("SET search_path TO scoreboard_test"))
            Base.metadata.drop_all(conn)
            Base.metadata.create_all(conn)
        self.connection = self.engine.connect()
        self.connection.execute(text("SET search_path TO scoreboard_test"))
        self.connection.commit()
        self.db = Session(self.connection)
        for external, abbr in [("111", "BOS"), ("112", "CHC")]:
            team = Team(name=abbr, city="Test", abbreviation=abbr, league="Test", division="Test")
            self.db.add(team)
            self.db.flush()
            self.db.add(TeamIdentity(provider="mlb", external_id=external, team_id=team.id))
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.connection.close()

    def apply(self, *names, now=None):
        with self.db.begin():
            apply_games(
                self.db,
                fetch_games(client_for(*names), DAY),
                DAY,
                now or datetime.now(timezone.utc),
            )

    def test_idempotency_transitions_freshness_and_removed_games(self):
        self.apply("live")
        game = self.db.query(Game).one()
        identifier, updated = game.id, game.updated_at
        self.db.commit()
        self.apply("live")
        game = self.db.query(Game).one()
        self.assertEqual((game.id, game.updated_at), (identifier, updated))
        self.db.commit()
        final = copy.deepcopy(FIXTURE["states"]["final"])
        final["gamePk"] = FIXTURE["states"]["live"]["gamePk"]
        with self.db.begin():
            apply_games(self.db, [normalize_game(final)], DAY, datetime.now(timezone.utc))
        self.assertIsNone(self.db.query(Game).one().outs)
        self.assertIsNone(self.db.query(Game).one().first_occupied)
        self.db.commit()
        self.apply()
        slate = get_games(DAY, self.db)
        self.assertEqual(slate["games"], [])
        self.assertEqual(slate["freshness"], "fresh")
        self.assertEqual(self.db.query(Game).count(), 1)
        self.assertEqual(get_games(DAY + timedelta(days=1), self.db)["freshness"], "never_synced")

    def test_order_filter_staleness_and_serialization(self):
        self.apply(
            "final",
            "scheduled",
            "live",
            "doubleheader",
            now=datetime.now(timezone.utc) - timedelta(minutes=5),
        )
        slate = GameSlateResponse.model_validate(get_games(DAY, self.db))
        self.assertEqual([game.status for game in slate.games[:3]], ["live", "scheduled", "final"])
        self.assertEqual(slate.freshness, "stale")
        self.assertEqual(slate.games[0].home_team.abbreviation, "BOS")
        self.assertEqual(len(slate.games), 4)
        self.assertEqual(get_games(DAY + timedelta(days=1), self.db)["games"], [])

    def test_missing_mapping_rolls_back_and_constraints(self):
        self.apply("live")
        previous = self.db.get(GameSlateSync, DAY).synced_at
        self.db.commit()
        record = normalize_game(FIXTURE["states"]["final"])
        record.home_external_id = "999"
        with self.assertRaisesRegex(ValueError, "Missing MLB team"):
            with self.db.begin():
                apply_games(self.db, [record], DAY, datetime.now(timezone.utc))
        self.assertEqual(self.db.get(GameSlateSync, DAY).synced_at, previous)
        self.db.commit()
        for change in [
            {"home_score": -1},
            {"outs": 4},
            {"home_team_id": self.db.query(Game).one().away_team_id},
        ]:
            self.db.rollback()
            with self.assertRaises(IntegrityError):
                with self.db.begin():
                    game = self.db.query(Game).one()
                    for key, value in change.items():
                        setattr(game, key, value)
            self.db.rollback()
        with self.assertRaises(IntegrityError):
            with self.db.begin():
                self.db.query(Game).one().home_team_id = "00000000-0000-0000-0000-000000000001"

    def test_migration_upgrade_downgrade(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "game_migration",
            Path(__file__).parents[1] / "alembic/versions/e295bc4310fa_add_games.py",
        )
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        with self.connection.begin():
            operations = Operations(MigrationContext.configure(self.connection))
            with patch.object(migration, "op", operations):
                migration.downgrade()
                self.assertNotIn(
                    "games", inspect(self.connection).get_table_names(schema="scoreboard_test")
                )
                migration.upgrade()
                self.assertIn(
                    "games", inspect(self.connection).get_table_names(schema="scoreboard_test")
                )

    def test_lock_and_provider_failure_preserve_snapshot(self):
        # sync_games gets a separate connection; set its search path via engine options.
        test_engine = create_engine(
            self.engine.url, connect_args={"options": "-csearch_path=scoreboard_test"}
        )
        self.apply("live")
        before = self.db.get(GameSlateSync, DAY).synced_at
        self.db.commit()
        with self.connection.begin():
            self.connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": LOCK_ID})
            client = client_for("final")
            self.assertIn("skipped", sync_games(test_engine, DAY, client))
            client.get.assert_not_called()
        with self.assertRaises(ValueError):
            sync_games(test_engine, DAY, Mock(get=Mock(side_effect=ValueError("Provider down"))))
        self.assertEqual(self.db.get(GameSlateSync, DAY).synced_at, before)
        test_engine.dispose()


if __name__ == "__main__":
    unittest.main()
