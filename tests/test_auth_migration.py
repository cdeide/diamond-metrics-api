"""Run actual Alembic history in a private schema on the disposable test database."""

import os
import unittest
import uuid
from pathlib import Path

from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from alembic import command


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Disposable PostgreSQL not configured")
class AuthMigrationTests(unittest.TestCase):
    def setUp(self):
        url = make_url(os.environ["TEST_DATABASE_URL"])
        if (
            url.host not in {"localhost", "127.0.0.1"}
            or url.port != 55439
            or url.database != "ingestion_test"
        ):
            raise RuntimeError("Refusing non-disposable migration database")
        self.engine = create_engine(url)
        self.connection = self.engine.connect()
        self.schema = "auth_migration_" + uuid.uuid4().hex
        self.connection.execute(text(f'CREATE SCHEMA "{self.schema}"'))
        self.connection.execute(text(f'SET search_path TO "{self.schema}"'))
        self.connection.commit()
        self.config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
        self.config.attributes["connection"] = self.connection

    def tearDown(self):
        self.connection.rollback()
        self.connection.execute(text("SET search_path TO public"))
        self.connection.execute(text(f'DROP SCHEMA "{self.schema}" CASCADE'))
        self.connection.commit()
        self.connection.close()
        self.engine.dispose()

    def test_history_upgrade_preserves_accounts_and_downgrade(self):
        command.upgrade(self.config, "e295bc4310fa")
        user_id = uuid.uuid4()
        self.connection.execute(
            text(
                "INSERT INTO users (id,email,username,hashed_password,is_active) VALUES (:id,'Fan@example.com','Fan','legacy-hash',true)"
            ),
            {"id": user_id},
        )
        self.connection.commit()
        command.upgrade(self.config, "head")
        self.connection.commit()
        row = self.connection.execute(
            text("SELECT id, hashed_password, is_admin, favorite_team_id FROM users")
        ).one()
        self.assertEqual(row.id, user_id)
        self.assertEqual(row.hashed_password, "legacy-hash")
        self.assertFalse(row.is_admin)
        self.assertIsNone(row.favorite_team_id)
        self.assertIn("auth_sessions", inspect(self.connection).get_table_names(schema=self.schema))
        self.assertEqual(
            self.connection.scalar(text("SELECT count(*) FROM user_favorite_players")), 0
        )
        command.downgrade(self.config, "e295bc4310fa")
        self.assertNotIn(
            "user_favorite_players", inspect(self.connection).get_table_names(schema=self.schema)
        )
        self.assertEqual(self.connection.scalar(text("SELECT count(*) FROM users")), 1)

    def test_reference_migration_preserves_legacy_indices_and_withdraws_attributed_values(self):
        command.upgrade(self.config, "4b74e5ad91f8")
        self.connection.execute(
            text(
                "INSERT INTO teams (id,name,city,abbreviation,league,division) VALUES (:id,'T','City','TT','AL','East')"
            ),
            {"id": (team := uuid.uuid4())},
        )
        player = uuid.uuid4()
        self.connection.execute(
            text(
                "INSERT INTO players (id,first_name,last_name,team_id,position) VALUES (:id,'Test','Player',:team,'P')"
            ),
            {"id": player, "team": team},
        )
        self.connection.execute(
            text("INSERT INTO batting_stats (id,player_id,ops_plus) VALUES (:id,:player,111)"),
            {"id": uuid.uuid4(), "player": player},
        )
        command.upgrade(self.config, "96c1f52e61bc")
        row = self.connection.execute(
            text("SELECT ops_plus, reference_release_id FROM batting_stats")
        ).one()
        self.assertEqual(tuple(row), (111, None))
        release = uuid.uuid4()
        self.connection.execute(
            text(
                "INSERT INTO reference_releases (id,season,release_date,batting_sha256,pitching_sha256,published_at,calculation_version) VALUES (:id,2026,'2026-05-02','bat','pitch',now(),1)"
            ),
            {"id": release},
        )
        self.connection.execute(
            text(
                "INSERT INTO pitching_stats (id,player_id,era_plus,reference_release_id) VALUES (:id,:player,121,:release)"
            ),
            {"id": uuid.uuid4(), "player": player, "release": release},
        )
        command.upgrade(self.config, "74ea10cf5082")
        for table, index, value in [
            ("batting_stats", "ops_plus", 111),
            ("pitching_stats", "era_plus", 121),
        ]:
            row = self.connection.execute(
                text(f"SELECT {index}, waa, bwar, component_release_id FROM {table}")
            ).one()
            self.assertEqual(tuple(row), (value, None, None, None))
        self.connection.execute(
            text(
                "UPDATE batting_stats SET war=4.1, bwar=3.7, catcher_runs=0, component_release_id=:id"
            ),
            {"id": release},
        )
        command.downgrade(self.config, "96c1f52e61bc")
        self.assertEqual(self.connection.scalar(text("SELECT war FROM batting_stats")), 4.1)
        self.assertEqual(
            self.connection.scalar(text("SELECT reference_release_id FROM pitching_stats")), release
        )
        command.downgrade(self.config, "4b74e5ad91f8")
        self.assertEqual(self.connection.scalar(text("SELECT ops_plus FROM batting_stats")), 111)
        self.assertIsNone(self.connection.scalar(text("SELECT era_plus FROM pitching_stats")))

    def test_collision_preflight_does_not_merge_or_change_accounts(self):
        command.upgrade(self.config, "e295bc4310fa")
        for username in ("Fan", "fan"):
            self.connection.execute(
                text(
                    "INSERT INTO users (id,email,username,hashed_password,is_active) VALUES (:id,:email,:username,'hash',true)"
                ),
                {"id": uuid.uuid4(), "email": f"{username}@example.com", "username": username},
            )
        self.connection.commit()
        with self.assertRaisesRegex(RuntimeError, "Conflicting user IDs"):
            command.upgrade(self.config, "head")
        self.connection.rollback()
        self.assertEqual(self.connection.scalar(text("SELECT count(*) FROM users")), 2)
        self.assertNotIn(
            "is_admin",
            [
                column["name"]
                for column in inspect(self.connection).get_columns("users", schema=self.schema)
            ],
        )
