"""Fixture tests only. This module never invokes app.import_data or migrations.

Database tests require TEST_DATABASE_URL pointing at the disposable ingestion_test DB.
"""

import copy
import json
import os
import unittest
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import UUID

from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import Base
from app.ingestion.contracts import Dataset, PlayerRecord, TeamRecord
from app.ingestion.mlb import (
    MLBClient,
    MLBProvider,
    fielding_splits,
    innings_to_outs,
    reconciliation_scope,
    season_stats,
)
from app.ingestion.reference_service import run_reference_import
from app.ingestion.season_history import import_season
from app.ingestion.service import LOCK_ID, run_import
from app.models import (
    BattingStats,
    PitchingStats,
    Player,
    PlayerIdentity,
    ReferenceRelease,
    Team,
    TeamIdentity,
)
from app.routers.batting_stats import (
    create_batting_stats,
    get_all_batting_stats,
    get_batting_stats_by_player,
    update_batting_stats,
)
from app.routers.fielding_stats import get_fielding_stats_by_player
from app.routers.pitching_stats import create_pitching_stats, get_pitching_stats_by_player
from app.routers.season_history import (
    _batting_season,
    get_batting_history,
    get_hitter_pitches,
    get_offensive_snapshot,
)
from app.routers.teams import get_team_roster
from app.schemas import BattingStatsResponse, FieldingStatsResponse, PitchingStatsResponse
from app.schemas.batting_stats import BattingStatsCreate, BattingStatsUpdate
from app.schemas.pitching_stats import PitchingStatsCreate
from app.schemas.team import RosterPlayerResponse
from app.search.base import MetricTarget, StatFilter
from app.search.postgres import PostgresSearchBackend
from tests.test_reference_stats import archive

FIXTURE = json.loads((Path(__file__).parent / "fixtures/mlb_people.json").read_text())


def dataset(provider="mlb", person=None):
    if person is None:
        person = FIXTURE["people"][0]
    return Dataset(
        provider=provider,
        season=2026,
        teams=[
            TeamRecord(
                external_id="147",
                name="Yankees",
                city="New York",
                abbreviation="NYY",
                league="American",
                division="East",
            ),
            TeamRecord(
                external_id="119",
                name="Dodgers",
                city="Los Angeles",
                abbreviation="LAD",
                league="National",
                division="West",
            ),
        ],
        players=[
            PlayerRecord(
                external_id="592450",
                team_external_id="147",
                first_name="Aaron",
                last_name="Judge",
                position="RF",
                batting=season_stats(person, "hitting", 2026),
                pitching=season_stats(person, "pitching", 2026),
                fielding=fielding_splits(person, 2026),
            )
        ],
        roster_team_ids={"147", "119"},
    )


class FixtureProvider:
    def __init__(self, data):
        self.data, self.name = data, data.provider

    def fetch(self, season):
        return self.data


def advanced_person():
    person = copy.deepcopy(FIXTURE["people"][0])
    hitting = {
        "woba": 0.375,
        "wRaa": 8.3,
        "wRc": 40.2,
        "wRcPlus": 128.7,
        "rar": 21.2,
        "war": 2.5,
        "batting": 9.7,
        "fielding": -2.1,
        "baseRunning": 0,
        "positional": 2.2,
        "wLeague": 0.3,
        "replacement": 10.1,
        "spd": 4.1,
        "ubr": -0.7,
        "wGdp": 0.4,
        "wSb": 0.3,
    }
    pitching = {
        "fip": 2.71,
        "xfip": 3.21,
        "fipMinus": 75.2,
        "ra9War": 4.2,
        "rar": 18.2,
        "war": 1.8,
        "sd": 0,
        "md": 2,
        "pli": 1.2,
        "inli": 1.1,
        "gmli": 1.5,
        "exli": 1.6,
        "eraMinus": 81.3,
    }
    for group, splits in {
        "hitting": [{"stat": {"war": 1}, "team": {"id": 119}}, {"stat": hitting}],
        "pitching": [{"stat": pitching}],
        "fielding": [
            {"stat": {"position": {"abbreviation": "CF"}, "uzr": 0}},
            {"stat": {"position": {"abbreviation": "CF"}, "uzr": -1}, "team": {"id": 119}},
            {"stat": {"position": {"abbreviation": "CF"}, "uzr": 1}, "team": {"id": 147}},
            {"stat": {"position": {"abbreviation": "RF"}, "uzr": "--"}, "team": {"id": 147}},
        ],
    }.items():
        person["stats"].append(
            {
                "type": {"displayName": "sabermetrics"},
                "group": {"displayName": group},
                "splits": [dict(split, season="2026", gameType="R") for split in splits],
            }
        )
    return person


class NormalizationTests(unittest.TestCase):
    def test_sabermetrics_select_scope_separately_from_basic_totals(self):
        person = advanced_person()
        result = dataset(person=person).players[0]
        self.assertEqual((result.batting.home_runs, result.batting.war), (3, 2.5))
        self.assertEqual((result.batting.wrc_plus, result.batting.wrc_plus_unrounded), (129, 128.7))
        self.assertEqual((result.pitching.war, result.pitching.ra9_war), (1.8, 4.2))
        self.assertIsNone(result.pitching.era_plus)
        self.assertEqual([s.uzr for s in result.fielding], [0, -1, 1, None])
        person["stats"] = person["stats"][2:]
        self.assertIsNone(season_stats(person, "hitting", 2026).home_runs)
        self.assertEqual(season_stats(person, "hitting", 2026).war, 2.5)
        person["stats"][0]["splits"][1]["team"] = {"id": 147}
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            season_stats(person, "hitting", 2026)
        person["stats"][-1]["splits"][0]["gameType"] = "P"
        with self.assertRaisesRegex(ValueError, "game type"):
            fielding_splits(person, 2026)

    def test_retries_are_bounded_and_permanent_errors_fail_immediately(self):
        unavailable = HTTPError("https://example.test", 503, "Unavailable", {}, None)
        with (
            patch("app.ingestion.mlb.urlopen", side_effect=unavailable) as request,
            patch("app.ingestion.mlb.time.sleep"),
        ):
            with self.assertRaises(HTTPError):
                MLBClient(interval=0, retries=2).get("teams")
            self.assertEqual(request.call_count, 3)
        denied = HTTPError("https://example.test", 403, "Denied", {}, None)
        with (
            patch("app.ingestion.mlb.urlopen", side_effect=denied) as request,
            patch("app.ingestion.mlb.time.sleep"),
        ):
            with self.assertRaises(HTTPError):
                MLBClient(interval=0).get("teams")
            self.assertEqual(request.call_count, 1)
        delayed = HTTPError("https://example.test", 429, "Slow down", {"Retry-After": "120"}, None)
        with (
            patch("app.ingestion.mlb.urlopen", side_effect=delayed) as request,
            patch("app.ingestion.mlb.time.sleep"),
        ):
            with self.assertRaisesRegex(RuntimeError, "retry delay"):
                MLBClient(interval=0).get("teams")
            self.assertEqual(request.call_count, 1)

    def test_totals_do_not_double_count_splits_and_missing_metrics_are_null(self):
        result = dataset().players[0]
        self.assertEqual(result.batting.home_runs, 3)
        self.assertEqual(result.batting.iso, 0.350)
        self.assertIsNone(result.batting.war)
        self.assertIsNone(result.batting.ops_plus)
        self.assertEqual(result.pitching.innings_pitched, 6.2)
        self.assertEqual(result.pitching.k_per_9, 13.5)
        self.assertIsNone(result.pitching.whip)
        self.assertEqual(innings_to_outs("6.2"), 20)
        with self.assertRaises(ValueError):
            innings_to_outs("6.3")

    def test_ambiguous_and_incomplete_hydration_fail_closed(self):
        person = copy.deepcopy(FIXTURE["people"][0])
        person["stats"][0]["splits"].pop()
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            season_stats(person, "hitting", 2026)
        person.pop("stats")
        with self.assertRaisesRegex(ValueError, "Missing stats"):
            season_stats(person, "hitting", 2026)
        person["stats"] = []
        self.assertIsNone(season_stats(person, "hitting", 2026))

    def test_batching_covers_all_people_and_rejects_partial_response(self):
        client = MLBClient(interval=0)
        calls = []

        def get(path, **params):
            calls.append(params)
            return {"people": [{"id": int(i), "stats": []} for i in params["personIds"].split(",")]}

        client.get = get
        self.assertEqual(len(client.people([str(i) for i in range(101)], 2026)), 101)
        self.assertEqual([len(c["personIds"].split(",")) for c in calls], [50, 50, 1])
        self.assertIn("gameType=R", calls[0]["hydrate"])
        self.assertIn("type=[season,sabermetrics]", calls[0]["hydrate"])
        self.assertIn("group=[hitting,pitching,fielding]", calls[0]["hydrate"])
        self.assertNotIn("type=[stats]", calls[0]["hydrate"])
        client.get = lambda *a, **kw: {"people": []}
        with self.assertRaises(ValueError):
            client.people(["1"], 2026)

    def test_missing_hydration_uses_verified_season_lookup(self):
        client = MLBClient(interval=0)
        for hydration in ({}, {"stats": None}):
            with self.subTest(hydration=hydration):
                with patch.object(
                    client,
                    "get",
                    side_effect=[
                        {"people": [{"id": 675961, **hydration}]},
                        {"stats": []},
                    ],
                ) as get:
                    person = client.people(["675961"], 2026)[0]
                    self.assertIsNone(season_stats(person, "hitting", 2026))
                    self.assertIsNone(season_stats(person, "pitching", 2026))
                    get.assert_called_with(
                        "people/675961/stats",
                        stats="season,sabermetrics",
                        group="hitting,pitching,fielding",
                        season=2026,
                        gameType="R",
                        sportIds=1,
                    )
        blocks = FIXTURE["people"][0]["stats"]
        with patch.object(
            client,
            "get",
            side_effect=[
                {"people": [{"id": 592450}]},
                {"stats": blocks},
            ],
        ):
            person = client.people(["592450"], 2026)[0]
            self.assertEqual(season_stats(person, "hitting", 2026).home_runs, 3)
        for invalid in ({}, {"stats": None}, {"stats": {}}):
            with (
                self.subTest(invalid=invalid),
                patch.object(
                    client,
                    "get",
                    side_effect=[
                        {"people": [{"id": 675961}]},
                        invalid,
                    ],
                ),
            ):
                with self.assertRaisesRegex(ValueError, "Incomplete season stats"):
                    client.people(["675961"], 2026)

    def test_season_scope_is_required_for_returned_blocks(self):
        person = copy.deepcopy(FIXTURE["people"][0])
        person["stats"][0]["type"]["displayName"] = "career"
        with self.assertRaisesRegex(ValueError, "Unexpected statistical scope"):
            season_stats(person, "hitting", 2026)

    def test_coverage_and_duplicates_are_rejected(self):
        raw = dataset().model_dump()
        raw["roster_team_ids"] = {"147"}
        with self.assertRaises(ValueError):
            Dataset(**raw)
        raw = dataset().model_dump()
        raw["players"].append(raw["players"][0])
        with self.assertRaises(ValueError):
            Dataset(**raw)

    def test_full_adapter_uses_roster_assignment_and_requires_thirty_teams(self):
        class Client:
            def get(self, path, **params):
                if path == "teams":
                    return {
                        "teams": [
                            {
                                "id": i,
                                "teamName": f"Club{i}",
                                "locationName": "City",
                                "abbreviation": f"T{i}",
                                "league": {"name": "American League"},
                                "division": {"name": "American League East"},
                            }
                            for i in range(30)
                        ]
                    }
                i = int(path.split("/")[1])
                return {"roster": [{"person": {"id": i + 100}, "position": {"abbreviation": "RF"}}]}

            def people(self, ids, season):
                return [dict(copy.deepcopy(FIXTURE["people"][0]), id=int(i)) for i in ids]

        adapter = MLBProvider(Client())
        result = adapter.fetch(2026)
        self.assertEqual(len(result.teams), 30)
        self.assertEqual(len(result.players), 30)
        self.assertEqual(result.players[0].height_inches, 79)
        adapter.client.get = lambda *a, **kw: {"teams": []}
        with self.assertRaises(ValueError):
            adapter.fetch(2026)

    def test_roster_can_include_injured_players_beyond_forty(self):
        class Client:
            empty = False
            duplicate = False

            def get(self, path, **params):
                if path == "teams":
                    return {
                        "teams": [
                            {
                                "id": i,
                                "teamName": f"Club{i}",
                                "locationName": "City",
                                "abbreviation": f"T{i}",
                                "league": {"name": "American League"},
                                "division": {"name": "American League East"},
                            }
                            for i in range(30)
                        ]
                    }
                team = int(path.split("/")[1])
                if self.empty and team == 0:
                    return {"roster": []}
                entries = [
                    {
                        "person": {"id": team * 100 + i},
                        "position": {"abbreviation": "P"},
                        "status": {"description": "Active" if i < 40 else "Injured 60-Day"},
                    }
                    for i in range(50 if team == 0 else 1)
                ]
                if self.duplicate and team == 0:
                    entries.append(entries[0])
                return {"roster": entries}

            def people(self, ids, season):
                return [dict(copy.deepcopy(FIXTURE["people"][0]), id=int(i)) for i in ids]

        client = Client()
        adapter = MLBProvider(client)
        result = adapter.fetch(2026)
        self.assertEqual(len(result.players), 79)
        self.assertEqual(len([p for p in result.players if p.team_external_id == "0"]), 50)
        client.empty = True
        with self.assertRaisesRegex(ValueError, "Empty MLB roster"):
            adapter.fetch(2026)
        client.empty = False
        client.duplicate = True
        with self.assertRaisesRegex(ValueError, "multiple rosters"):
            adapter.fetch(2026)


class BattingHistoryTests(unittest.TestCase):
    def setUp(self):
        self.line = BattingStats(
            id=UUID(int=1),
            player_id=UUID(int=2),
            season=2026,
            source="mlb",
            games_played=10,
            hits=8,
            at_bats=32,
            walks=4,
        )
        self.snapshot = {
            "mlb_season_team_ids": [147],
            "mlb": {
                "season": {
                    "gamesPlayed": 10,
                    "hits": 8,
                    "atBats": 32,
                    "baseOnBalls": 4,
                    "plateAppearances": 39,
                    "totalBases": 9,
                    "hitByPitch": 2,
                    "intentionalWalks": 0,
                    "sacFlies": 1,
                }
            },
        }
        self.manifest = {"snapshot_date": "2026-12-10"}

    def history(self):
        return _batting_season(self.line, self.snapshot, self.manifest)

    def test_matching_snapshot_preserves_supplemental_counts_and_zeroes(self):
        self.line.mlb_scope = {
            "total": {"games": 10, "opportunities": 39},
            "actuals": {"hits": 8, "baseOnBalls": 4, "totalBases": 9, "hitByPitch": 2},
            "teams": {"147": {}},
        }
        history = self.history()
        self.assertEqual(
            (history.plate_appearances, history.total_bases, history.hit_by_pitch), (39, 9, 2)
        )
        self.assertEqual(history.mlb_season_team_ids, [147])
        self.assertEqual(history.intentional_walks, 0)
        self.assertEqual(history.sacrifice_flies, 1)
        self.assertEqual(str(history.snapshot_date), "2026-12-10")

    def test_refreshed_scope_wins_even_if_base_counts_have_not_changed(self):
        self.line.mlb_scope = {
            "total": {"games": 10, "opportunities": 36},
            "actuals": {"hits": 8, "baseOnBalls": 4, "totalBases": 8, "hitByPitch": 0},
            "teams": {"119": {}},
        }
        history = self.history()
        self.assertEqual(
            (history.plate_appearances, history.total_bases, history.hit_by_pitch), (36, 8, 0)
        )
        self.assertEqual(history.mlb_season_team_ids, [119])
        self.assertIsNone(history.intentional_walks)
        self.assertIsNone(history.sacrifice_flies)
        self.assertIsNone(history.snapshot_date)

    def test_changed_line_without_scope_does_not_use_old_snapshot(self):
        self.line.hits = 9
        history = self.history()
        self.assertEqual(history.hits, 9)
        self.assertEqual(history.mlb_season_team_ids, [])
        self.assertIsNone(history.plate_appearances)
        self.assertIsNone(history.total_bases)
        self.assertIsNone(history.hit_by_pitch)
        self.assertIsNone(history.intentional_walks)
        self.assertIsNone(history.snapshot_date)


@unittest.skipUnless(
    os.environ.get("TEST_DATABASE_URL"), "Requires isolated ingestion_test database"
)
class PersistenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        url = make_url(os.environ["TEST_DATABASE_URL"])
        if (
            url.database != "ingestion_test"
            or url.host not in {"127.0.0.1", "localhost"}
            or url.port != 55439
        ):
            raise RuntimeError(
                "Refusing database tests outside disposable localhost:55439/ingestion_test"
            )
        cls.engine = create_engine(url)

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def setUp(self):
        # ORM schema construction only. Never execute Alembic migrations.
        Base.metadata.drop_all(self.engine)
        Base.metadata.create_all(self.engine)
        self.season_patch = patch.object(settings, "active_season", 2026)
        self.season_patch.start()

    def tearDown(self):
        self.season_patch.stop()

    def run_fixture(self, data=None, apply=True, crosswalk=None):
        return run_import(FixtureProvider(data or dataset()), self.engine, 2026, apply, crosswalk)

    def test_offline_seasons_share_player_identity_and_preserve_snapshots(self):
        self.run_fixture()
        with Session(self.engine) as db:
            player = db.query(Player).one()
            player_id, roster_date = player.id, player.roster_updated_at
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            mlb_file = folder / "league.json"

            def write_league(season, hits, extra=None, team=147):
                line = {
                    "player": {"id": 592450, "firstName": "Aaron", "lastName": "Judge"},
                    "season": str(season),
                    "gameType": "R",
                    "sport": {"id": 1},
                    "team": {"id": team},
                    "position": {"abbreviation": "RF"},
                    "stat": {"hits": hits, "numberOfPitches": 1, **(extra or {})},
                }
                block = {
                    "group": {"displayName": "hitting"},
                    "type": {"displayName": "season"},
                    "totalSplits": 1,
                    "splits": [line],
                }
                mlb_file.write_text(json.dumps({"stats": [block]}))
                return line

            line = write_league(
                2026,
                10,
                {
                    "gamesPlayed": 10,
                    "baseOnBalls": 4,
                    "plateAppearances": 39,
                    "totalBases": 19,
                    "hitByPitch": 2,
                    "intentionalWalks": 0,
                    "sacFlies": 3,
                },
            )
            record = {
                "mlb_id": 592450,
                "mlb_season_team_ids": [147],
                "mlb": {"season": line["stat"]},
                "savant": {"contact": None},
            }
            pitch = {
                "date": "2026-06-10",
                "mlb_game_id": 1,
                "at_bat_number": 3,
                "pitch_number": 1,
                "play_id": "ddc44982-4a61-40c2-a191-0c25bb3dad09",
            }
            manifest = {
                "season": 2026,
                "sport": "MLB",
                "game_type": "R",
                "snapshot_date": "2026-12-10",
                "files": {"hitters.json": "", "pitches.json": ""},
                "counts": {"mlb_hitting_rows": 1},
                "league_totals_checked_against_all_30_teams": {"hits": 10},
            }
            for name, value in [
                ("manifest.json", manifest),
                ("hitters.json", [record]),
                ("pitches.json", [pitch]),
            ]:
                (folder / name).write_text(json.dumps(value))
            options = {"folder": folder, "player_pitches": [("592450", "pitches.json")]}
            import_season(self.engine, 2026, mlb_file, **options, apply=True)
            with Session(self.engine) as db:
                first = get_batting_stats_by_player(player_id, db, season=2026)
                stats_id, imported_at = first.id, first.imported_at
            replay = import_season(self.engine, 2026, mlb_file, **options, apply=True)
            self.assertEqual(replay["players"], {"unchanged": 1})
            for season, hits in [(2027, 3), (2025, 50), (2004, 70)]:
                write_league(season, hits)
                import_season(self.engine, season, mlb_file, apply=True)
            # An updated cumulative total replaces the previous total for the same season.
            write_league(2027, 5)
            import_season(self.engine, 2027, mlb_file, apply=True)
            write_league(2027, 8)
            import_season(self.engine, 2027, mlb_file)
            with self.assertRaisesRegex(ValueError, "season scope"):
                import_season(self.engine, 2025, mlb_file, apply=True)
        with Session(self.engine) as db:
            active = get_batting_stats_by_player(player_id, db)
            self.assertEqual(
                (active.id, active.imported_at, active.hits), (stats_id, imported_at, 10)
            )
            self.assertEqual(active.snapshot_record, record)
            self.assertEqual(db.query(BattingStats).count(), 4)
            self.assertEqual(
                [get_batting_stats_by_player(player_id, db, y).hits for y in (2004, 2025, 2027)],
                [70, 50, 5],
            )
            self.assertEqual(db.query(Player).one().roster_updated_at, roster_date)
            self.assertEqual(
                get_team_roster(active.player.team_id, db)[0].batting_stats.id, stats_id
            )
            self.assertEqual(get_hitter_pitches(player_id, 2026, db), [pitch])
            self.assertEqual(get_hitter_pitches(player_id, 2027, db), [])
            self.assertEqual(get_offensive_snapshot(player_id, 2026, db)["stats"], record)
            older = get_batting_stats_by_player(player_id, db, season=2025)
            older.mlb_scope = {
                "total": {"opportunities": 275},
                "teams": {"147": {}, "136": {}},
                "actuals": {"totalBases": 78, "hitByPitch": 0},
            }
            history = get_batting_history(player_id, db)
            self.assertEqual(
                [(s.season, s.hits) for s in history],
                [(2027, 5), (2026, 10), (2025, 50), (2004, 70)],
            )
            self.assertEqual(str(history[1].snapshot_date), "2026-12-10")
            self.assertEqual(history[1].mlb_season_team_ids, [147])
            self.assertEqual(history[1].intentional_walks, 0)
            self.assertEqual(history[1].sacrifice_flies, 3)
            self.assertCountEqual(history[2].mlb_season_team_ids, [147, 136])
            self.assertEqual(history[2].plate_appearances, 275)
            self.assertEqual(history[2].total_bases, 78)
            self.assertEqual(history[2].hit_by_pitch, 0)
            self.assertIsNone(history[0].snapshot_date)
            self.assertIsNone(history[0].intentional_walks)
            self.assertEqual(get_batting_history(UUID(int=0), db), [])
            with self.assertRaises(HTTPException):
                get_offensive_snapshot(player_id, 2025, db)

        from app.main import app

        client = TestClient(app)
        history_url = f"/batting-stats/player/{player_id}/history"
        snapshot_url = f"/batting-stats/player/{player_id}/snapshot?season=2026"

        def check_refresh(hits, plate_appearances, total_bases, team):
            response = client.get(history_url)
            self.assertEqual(response.status_code, 200)
            refreshed = next(line for line in response.json() if line["season"] == 2026)
            self.assertEqual(refreshed["hits"], hits)
            self.assertEqual(refreshed["plate_appearances"], plate_appearances)
            self.assertEqual(refreshed["total_bases"], total_bases)
            self.assertEqual(refreshed["hit_by_pitch"], 0)
            self.assertEqual(refreshed["mlb_season_team_ids"], [team])
            self.assertIsNone(refreshed["intentional_walks"])
            self.assertIsNone(refreshed["sacrifice_flies"])
            self.assertIsNone(refreshed["snapshot_date"])
            self.assertEqual(client.get(snapshot_url).json()["stats"], record)

        self.run_fixture(self.reference_dataset())
        check_refresh(3, 8, 6, 147)

        with TemporaryDirectory() as directory:
            mlb_file = Path(directory) / "league.json"
            write_league(
                2026,
                12,
                {
                    "gamesPlayed": 12,
                    "baseOnBalls": 4,
                    "plateAppearances": 44,
                    "totalBases": 20,
                    "hitByPitch": 0,
                },
                team=119,
            )
            import_season(self.engine, 2026, mlb_file, apply=True)
        check_refresh(12, 44, 20, 119)

    def test_uuid_relations_idempotency_and_preview(self):
        preview = self.run_fixture(apply=False)
        self.assertFalse(preview.applied)
        self.assertEqual(json.loads(json.dumps(asdict(preview)))["counts"]["teams"]["created"], 2)
        with Session(self.engine) as db:
            self.assertEqual(db.query(Team).count(), 0)
        self.run_fixture()
        with Session(self.engine) as db:
            ids = {
                model: [r.id for r in db.query(model)]
                for model in [
                    Team,
                    Player,
                    BattingStats,
                    PitchingStats,
                    TeamIdentity,
                    PlayerIdentity,
                ]
            }
            all_ids = [i for group in ids.values() for i in group]
            self.assertTrue(all(isinstance(i, UUID) and i.version == 4 for i in all_ids))
            self.assertEqual(len(all_ids), len(set(all_ids)))
            player = db.query(Player).one()
            self.assertIn(player.team_id, ids[Team])
            self.assertEqual(db.query(PlayerIdentity).one().player_id, player.id)
            self.assertEqual(db.query(BattingStats).one().player_id, player.id)
        report = self.run_fixture()
        self.assertEqual(report.counts["players"]["unchanged"], 1)
        with Session(self.engine) as db:
            for model, expected in ids.items():
                self.assertEqual([r.id for r in db.query(model)], expected)

    def test_admin_stat_creation_enforces_the_player_season_key(self):
        self.run_fixture()
        with Session(self.engine) as db:
            player_id = db.query(Player).one().id
            for create, schema in [
                (create_batting_stats, BattingStatsCreate),
                (create_pitching_stats, PitchingStatsCreate),
            ]:
                old = schema(player_id=player_id, season=1999)
                self.assertEqual(create(old, db, None).season, 1999)
                for duplicate in (old, schema(player_id=player_id)):
                    with self.assertRaises(HTTPException) as error:
                        create(duplicate, db, None)
                    self.assertEqual(error.exception.status_code, 400)

    def test_seed_reconciliation_clears_fake_metrics_and_preserves_curated_image(self):
        with Session(self.engine) as db:
            team = Team(
                name="Yankees",
                city="New York",
                abbreviation="NYY",
                league="American",
                division="East",
            )
            db.add(team)
            db.flush()
            player = Player(
                first_name="Aaron",
                last_name="Judge",
                position="RF",
                team_id=team.id,
                photo_url="https://example.org/curated.png",
            )
            db.add(player)
            db.flush()
            stat = BattingStats(player_id=player.id, war=99, ops_plus=100)
            db.add(stat)
            db.flush()
            ids = team.id, player.id, stat.id
            db.commit()
        self.run_fixture()
        with Session(self.engine) as db:
            player = db.query(Player).one()
            self.assertEqual((player.team_id, player.id, player.batting_stats.id), ids)
            self.assertIsNone(player.batting_stats.war)
            self.assertIsNone(player.batting_stats.ops_plus)
            self.assertEqual(player.photo_url, "https://example.org/curated.png")

    def test_transfer_departure_and_season_filtered_routes(self):
        self.run_fixture()
        raw = dataset().model_dump()
        raw["players"][0]["team_external_id"] = "119"
        self.run_fixture(Dataset(**raw))
        with Session(self.engine) as db:
            player = db.query(Player).one()
            self.assertEqual(db.get(Team, player.team_id).abbreviation, "LAD")
            response = RosterPlayerResponse.model_validate(get_team_roster(player.team_id, db)[0])
            self.assertEqual(response.batting_stats.season, 2026)
            self.assertEqual(get_batting_stats_by_player(player.id, db).home_runs, 3)
            self.assertEqual(get_pitching_stats_by_player(player.id, db).innings_pitched, 6.2)
            query = StatFilter("HR", ">", 1, (MetricTarget("batting", "home_runs", "HR"),))
            self.assertEqual(len(PostgresSearchBackend(db).search_stats(query, 10)), 1)
            with patch.object(settings, "active_season", 2027):
                self.assertEqual(get_all_batting_stats(db), [])
                self.assertEqual(PostgresSearchBackend(db).search_stats(query, 10), [])
                self.assertIsNone(get_team_roster(player.team_id, db)[0].batting_stats)
                with self.assertRaises(HTTPException):
                    get_batting_stats_by_player(player.id, db)
        raw["players"] = []
        self.run_fixture(Dataset(**raw))
        with Session(self.engine) as db:
            player = db.query(Player).one()
            self.assertFalse(player.is_current_roster)
            self.assertEqual(get_team_roster(player.team_id, db), [])
            self.assertIsNotNone(player.team_id)

    def test_advanced_snapshots_round_trip_and_replace_missing_fielding_splits(self):
        sample = dataset(person=advanced_person())
        self.run_fixture(sample)
        with Session(self.engine) as db:
            player = db.query(Player).one()
            player_id = player.id
            batting = BattingStatsResponse.model_validate(
                get_batting_stats_by_player(player_id, db)
            )
            pitching = PitchingStatsResponse.model_validate(
                get_pitching_stats_by_player(player_id, db)
            )
            self.assertEqual(
                [
                    batting.woba,
                    batting.wraa,
                    batting.wrc,
                    batting.wrc_plus_unrounded,
                    batting.rar,
                    batting.war,
                    batting.batting_runs,
                    batting.fielding_runs,
                    batting.baserunning_runs,
                    batting.positional_adjustment,
                    batting.league_adjustment,
                    batting.replacement_runs,
                    batting.speed_score,
                    batting.ubr,
                    batting.wgdp,
                    batting.wsb,
                ],
                [
                    0.375,
                    8.3,
                    40.2,
                    128.7,
                    21.2,
                    2.5,
                    9.7,
                    -2.1,
                    0,
                    2.2,
                    0.3,
                    10.1,
                    4.1,
                    -0.7,
                    0.4,
                    0.3,
                ],
            )
            self.assertEqual(
                [
                    pitching.fip,
                    pitching.xfip,
                    pitching.fip_minus,
                    pitching.ra9_war,
                    pitching.rar,
                    pitching.war,
                    pitching.shutdowns,
                    pitching.meltdowns,
                    pitching.pli,
                    pitching.inli,
                    pitching.gmli,
                    pitching.exli,
                    pitching.era_minus,
                ],
                [2.71, 3.21, 75.2, 4.2, 18.2, 1.8, 0, 2, 1.2, 1.1, 1.5, 1.6, 81.3],
            )
            splits = [
                FieldingStatsResponse.model_validate(row)
                for row in get_fielding_stats_by_player(player_id, db)
            ]
            self.assertEqual(len(splits), 4)
            self.assertEqual(
                (splits[0].position, splits[0].team_id, splits[0].uzr), ("CF", None, 0)
            )
            self.assertEqual(
                {s.team_id for s in splits if s.team_id}, {t.id for t in db.query(Team)}
            )
            with patch.object(settings, "active_season", 2027):
                self.assertEqual(get_fielding_stats_by_player(player_id, db), [])
        self.assertEqual(self.run_fixture(sample).counts["fielding"]["unchanged"], 4)
        historical = sample.model_copy(update={"season": 2025})
        run_import(FixtureProvider(historical), self.engine, 2025, True)
        self.run_fixture()
        with Session(self.engine) as db:
            self.assertEqual(get_fielding_stats_by_player(player_id, db), [])
            self.assertEqual(len(get_fielding_stats_by_player(player_id, db, season=2025)), 4)
            self.assertIsNone(get_batting_stats_by_player(player_id, db).wrc_plus_unrounded)

    def test_missing_stats_clear_old_values_and_identity_conflicts_fail(self):
        self.run_fixture()
        raw = dataset().model_dump()
        raw["players"][0]["batting"] = None
        self.run_fixture(Dataset(**raw))
        with Session(self.engine) as db:
            self.assertIsNone(db.query(BattingStats).one().home_runs)
            stat_filter = StatFilter("HR", "<", 1, (MetricTarget("batting", "home_runs", "HR"),))
            self.assertEqual(PostgresSearchBackend(db).search_stats(stat_filter, 10), [])
            db.query(Team).filter_by(abbreviation="NYY").one().mlb_id = 9999
            db.commit()
        with self.assertRaisesRegex(ValueError, "conflicts with provider mapping"):
            self.run_fixture()

    def test_mid_import_failure_rolls_back_all_changes(self):
        self.run_fixture()
        raw = dataset().model_dump()
        raw["teams"][0]["name"] = "Should Roll Back"
        raw["players"][0]["external_id"] = "invalid-mlb-id"
        # A provider identity conflict after team updates must roll back those updates.
        with self.assertRaises(ValueError):
            self.run_fixture(Dataset(**raw))
        with Session(self.engine) as db:
            self.assertEqual(db.query(Team).filter_by(abbreviation="NYY").one().name, "Yankees")
            self.assertEqual(db.query(Player).count(), 1)

    def test_second_provider_crosswalk_preserves_uuids_and_namespaces_ids(self):
        self.run_fixture()
        with Session(self.engine) as db:
            crosswalk = {
                ("other", "teams", row.external_id): row.team_id for row in db.query(TeamIdentity)
            }
            crosswalk.update(
                {
                    ("other", "players", row.external_id): row.player_id
                    for row in db.query(PlayerIdentity)
                }
            )
            player_id = db.query(Player).one().id
        other = dataset("other")
        with self.assertRaises(ValueError):
            self.run_fixture(other)
        self.run_fixture(other, crosswalk=crosswalk)
        with Session(self.engine) as db:
            self.assertEqual(db.query(Player).one().id, player_id)
            self.assertEqual(db.query(PlayerIdentity).count(), 2)
            self.assertEqual(db.query(BattingStats).one().source, "other")

    def reference_dataset(self):
        person = copy.deepcopy(FIXTURE["people"][0])
        for block in person["stats"]:
            hitting = block["group"]["displayName"] == "hitting"
            stat = (
                {
                    "gamesPlayed": 2,
                    "plateAppearances": 8,
                    "hits": 3,
                    "baseOnBalls": 1,
                    "hitByPitch": 0,
                    "totalBases": 6,
                }
                if hitting
                else {"gamesPlayed": 1, "inningsPitched": "2.0", "earnedRuns": 1}
            )
            block["splits"] = [{"team": {"id": 147}, "season": "2026", "stat": stat}]
        person["stats"].extend(
            [
                {
                    "group": {"displayName": "fielding"},
                    "type": {"displayName": "season"},
                    "splits": [
                        {
                            "season": "2026",
                            "stat": {"gamesPlayed": games, "position": {"abbreviation": position}},
                        }
                        for position, games in [("RF", 2), ("C", 1), ("SS", 0)]
                    ],
                },
                {
                    "group": {"displayName": "hitting"},
                    "type": {"displayName": "sabermetrics"},
                    "splits": [{"season": "2026", "stat": {"war": 6.7}}],
                },
            ]
        )
        data = dataset(person=person)
        player = data.players[0].model_copy(
            update={
                "batting_scope": reconciliation_scope(person, "hitting", 2026),
                "pitching_scope": reconciliation_scope(person, "pitching", 2026),
            }
        )
        return data.model_copy(update={"players": [player]})

    def test_reference_release_preview_visibility_replay_and_http_consumers(self):
        data = self.reference_dataset()
        self.run_fixture(data)
        from app.main import app

        client = TestClient(app)
        with TemporaryDirectory() as tmp:
            path = archive(tmp)
            with patch.object(settings, "reference_stats_enabled", False):
                with self.assertRaisesRegex(ValueError, "disabled"):
                    run_reference_import(self.engine, path, 2026, apply=True)
                report = run_reference_import(self.engine, path, 2026)
                self.assertEqual(report["coverage"]["ops_plus"]["counts"]["ready"], 1)
                self.assertEqual(
                    report["coverage"]["ops_plus"]["defined_components"],
                    {
                        "waa": 1,
                        "bwar": 1,
                        "outfield_arm_runs": 1,
                        "catcher_runs": 1,
                        "good_play_runs": 1,
                    },
                )
                with Session(self.engine) as db:
                    self.assertEqual(db.query(ReferenceRelease).count(), 0)
            with patch.object(settings, "reference_stats_enabled", True):
                run_reference_import(self.engine, path, 2026, apply=True)
                self.run_fixture(data)
                run_reference_import(self.engine, path, 2026, apply=True)
                with Session(self.engine) as db:
                    player = db.query(Player).one()
                    player_id, team_id = player.id, player.team_id
                    self.assertEqual(db.query(ReferenceRelease).count(), 1)
                roster = client.get(f"/teams/{team_id}/roster").json()[0]
                history = client.get(f"/batting-stats/player/{player_id}/history").json()
                self.assertEqual(history[0]["bwar"], 2.8)
                self.assertEqual(history[0]["component_stat_source"]["release_date"], "2026-05-02")
                for kind, key, value, alias in [
                    ("batting", "ops_plus", 121, "OPS+"),
                    ("pitching", "era_plus", 130, "ERA+"),
                ]:
                    profile = client.get(f"/{kind}-stats/player/{player_id}").json()
                    source = {
                        "source": "Baseball-Reference",
                        "release_date": "2026-05-02",
                        "method": "published",
                    }
                    expected = (
                        {
                            "waa": 1.3,
                            "bwar": 2.8,
                            "outfield_arm_runs": 0,
                            "catcher_runs": 4,
                            "good_play_runs": -1,
                        }
                        if kind == "batting"
                        else {"waa": -1.3, "bwar": 0.7}
                    )
                    self.assertEqual({k: profile[k] for k in expected}, expected)
                    self.assertEqual(profile["component_stat_source"], source)
                    self.assertNotIn("infield_double_play_runs", profile)
                    self.assertEqual(profile[key], value)
                    self.assertEqual(profile["source"], "mlb")
                    self.assertEqual(profile["adjusted_stat_source"], source)
                    self.assertEqual(roster[f"{kind}_stats"], profile)
                    self.assertEqual(client.get(f"/{kind}-stats/").json(), [profile])
                    matches = client.get("/search", params={"q": f"{alias} >= 120"}).json()[
                        "results"
                    ]
                    self.assertEqual(matches[0]["matched_stats"][0]["value"], value)
                    self.assertEqual(matches[0]["matched_stats"][0]["adjusted_stat_source"], source)
                for alias, values in [
                    ("WAA >= -2", [1.3, -1.3]),
                    ("bWAR >= 0", [2.8, 0.7]),
                    ("rARM = 0", [0]),
                    ("rCATCH = 4", [4]),
                    ("rGFP = -1", [-1]),
                ]:
                    matches = client.get("/search", params={"q": alias}).json()["results"][0][
                        "matched_stats"
                    ]
                    self.assertCountEqual([item["value"] for item in matches], values)
                    self.assertTrue(all(item["adjusted_stat_source"] == source for item in matches))
                war = client.get("/search", params={"q": "WAR = 6.7"}).json()["results"][0][
                    "matched_stats"
                ]
                self.assertEqual(war[0]["key"], "war")
                self.assertIsNone(war[0]["adjusted_stat_source"])
            with patch.object(settings, "reference_stats_enabled", False):
                for kind, keys in [
                    ("batting", BattingStats.component_keys),
                    ("pitching", PitchingStats.component_keys),
                ]:
                    hidden = client.get(f"/{kind}-stats/player/{player_id}").json()
                    self.assertTrue(
                        all(hidden[k] is None for k in (*keys, "component_stat_source"))
                    )
                for query in ["bWAR >= 0", "WAA < 0", "rARM = 0", "rCATCH > 0", "rGFP < 0"]:
                    self.assertEqual(client.get("/search", params={"q": query}).json()["count"], 0)
                profile = client.get(f"/batting-stats/player/{player_id}").json()
                self.assertIsNone(profile["ops_plus"])
                self.assertIsNone(profile["adjusted_stat_source"])
                hidden = client.get(f"/batting-stats/player/{player_id}/history").json()[0]
                for key in (
                    "ops_plus",
                    "bwar",
                    "waa",
                    "adjusted_stat_source",
                    "component_stat_source",
                ):
                    self.assertIsNone(hidden[key])
                self.assertEqual(
                    client.get("/search", params={"q": "OPS+ >= 120"}).json()["count"], 0
                )
                manual = update_batting_stats(
                    UUID(profile["id"]),
                    BattingStatsUpdate(ops_plus=0),
                    self.db_for_manual_update(),
                    None,
                )
                self.assertEqual(manual.ops_plus, 0)
                self.assertIsNone(manual.reference_release_id)
                self.assertIsNotNone(manual.component_release_id)
                self.assertEqual(client.get("/search", params={"q": "OPS+ = 0"}).json()["count"], 1)
            with patch.object(settings, "reference_stats_enabled", True):
                manual = update_batting_stats(
                    UUID(profile["id"]),
                    BattingStatsUpdate(hits=9),
                    self.db_for_manual_update(),
                    None,
                )
                self.assertIsNone(manual.component_release_id)
                self.assertIsNone(manual.bwar)
                self.assertEqual(manual.ops_plus, 0)

    def db_for_manual_update(self):
        db = Session(self.engine)
        self.addCleanup(db.close)
        return db

    def test_reference_atomic_rejection_shared_lock_and_season_rollover(self):
        data = self.reference_dataset()
        self.run_fixture(data)
        with TemporaryDirectory() as tmp, patch.object(settings, "reference_stats_enabled", True):
            path = archive(tmp)
            run_reference_import(self.engine, path, 2026, apply=True)
            with Session(self.engine) as db:
                first = db.query(ReferenceRelease).one().published_at
            # A complete-looking second file for a different player must not advance batting.
            partial = archive(
                tmp, "2026-05-03", pitching=[(2026, 42, "other", "NYY", 1, 1, 6, 150, 1.5)]
            )
            with self.assertRaisesRegex(ValueError, "Incomplete reference release"):
                run_reference_import(self.engine, partial, 2026, apply=True)
            with self.assertRaisesRegex(ValueError, "predates"):
                run_reference_import(self.engine, archive(tmp, "2026-05-01"), 2026, apply=True)
            with self.engine.begin() as conn:
                conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": LOCK_ID})
                with self.assertRaisesRegex(RuntimeError, "already running"):
                    run_reference_import(self.engine, path, 2026, apply=True)
            with Session(self.engine) as db:
                self.assertEqual(db.query(ReferenceRelease).one().published_at, first)
                for model, key, val in [
                    (BattingStats, "ops_plus", 121),
                    (PitchingStats, "era_plus", 130),
                ]:
                    record = db.query(model).one()
                    self.assertEqual(getattr(record, key), val)
                    self.assertEqual(record.reference_release.published_at, first)
                    self.assertEqual(record.component_release.published_at, first)
            next_year = data.model_copy(update={"season": 2027})
            run_import(FixtureProvider(next_year), self.engine, 2027, True)
            with Session(self.engine) as db:
                self.assertIsNone(db.query(BattingStats).filter_by(season=2027).one().ops_plus)
                self.assertIsNone(
                    db.query(PitchingStats).filter_by(season=2027).one().reference_release_id
                )
                for model in (BattingStats, PitchingStats):
                    record = db.query(model).filter_by(season=2027).one()
                    self.assertIsNone(record._bwar)
                    self.assertIsNone(record.component_release_id)

                self.assertEqual(db.query(BattingStats).filter_by(season=2026).one().ops_plus, 121)
                self.assertEqual(db.query(PitchingStats).filter_by(season=2026).one().era_plus, 130)

    def test_lagging_player_retains_own_date_and_identical_archive_rechecks_mlb_inputs(self):
        data = self.reference_dataset()
        hitter = data.players[0]
        peer = hitter.model_copy(
            update={"external_id": "42", "first_name": "Test", "last_name": "Peer"}
        )
        data = data.model_copy(update={"players": [hitter, peer]})
        self.run_fixture(data)

        def rows(day, lag=False):
            # First player is traded. Three total bases added in a later MLB scoring revision
            # must trigger recalculation even when the saved release has the same hash.
            batting = [
                (2026, 592450, "sample", "NYY", 1, 2, 9 if lag else 8, 125, 2, 3),
                (2026, 592450, "sample", "LAD", 2, 0, 0, "", 0, 0),
                (2026, 42, "peer", "NYY", 1, 2, 8, 110, 2, 3),
            ]
            pitching = [
                (2026, i, r, "NYY", 1, 1, 6, 130, 1.3)
                for i, r in [(592450, "sample"), (42, "peer")]
            ]
            return archive(tmp, day, batting, pitching)

        with TemporaryDirectory() as tmp, patch.object(settings, "reference_stats_enabled", True):
            path = rows("2026-05-02")
            run_reference_import(self.engine, path, 2026, apply=True)
            corrected = hitter.batting_scope.model_copy(
                update={"actuals": dict(hitter.batting_scope.actuals, totalBases=9)}
            )
            hitter = hitter.model_copy(update={"batting_scope": corrected})
            self.run_fixture(data.model_copy(update={"players": [hitter, peer]}))
            run_reference_import(self.engine, path, 2026, apply=True)
            next_path = rows("2026-05-03", True)
            report = run_reference_import(self.engine, next_path, 2026, apply=True)
            self.assertEqual(
                report["coverage"]["ops_plus"]["unresolved_ids"], {"scope_mismatch": ["592450"]}
            )
            with Session(self.engine) as db:
                judge = db.query(BattingStats).join(Player).filter(Player.mlb_id == 592450).one()
                other = db.query(BattingStats).join(Player).filter(Player.mlb_id == 42).one()
                self.assertEqual(judge.ops_plus, 400)
                self.assertEqual(judge.reference_method, "combined")
                self.assertEqual(str(judge.reference_release.release_date), "2026-05-02")
                self.assertEqual(str(other.reference_release.release_date), "2026-05-03")
                self.assertEqual(judge.component_release_id, judge.reference_release_id)
                self.assertEqual(other.component_release_id, other.reference_release_id)
            # Identical date with an edited member is a conflicting source release.
            with self.assertRaisesRegex(ValueError, "contents or calculation"):
                run_reference_import(self.engine, rows("2026-05-03"), 2026, apply=True)

    def test_replay_backfills_components_without_republishing_existing_index(self):
        data = self.reference_dataset()
        self.assertEqual(data.players[0].batting_scope.fielding_positions, ["C", "RF"])
        self.run_fixture(data)
        with TemporaryDirectory() as tmp, patch.object(settings, "reference_stats_enabled", True):
            path = archive(tmp)
            run_reference_import(self.engine, path, 2026, apply=True)
            with Session(self.engine) as db:
                row = db.query(BattingStats).one()
                original_release = row.reference_release_id
                row.clear_components()  # Previously published index, before the components migration.
                db.commit()
            later = archive(tmp, "2026-05-03")
            run_reference_import(self.engine, later, 2026, apply=True)
            with Session(self.engine) as db:
                row = db.query(BattingStats).one()
                self.assertEqual(row.reference_release_id, original_release)
                self.assertEqual(str(row.component_release.release_date), "2026-05-03")
                self.assertEqual(row.outfield_arm_runs, 0)
                self.assertEqual(row.war, 6.7)
                self.assertEqual(str(row.bwar), "2.8")
                self.assertEqual(
                    db.query(PitchingStats).one().component_release_id, original_release
                )

    def test_defensive_appearance_without_pa_retains_component_release_until_games_align(self):
        self.run_fixture(self.reference_dataset())
        with TemporaryDirectory() as tmp, patch.object(settings, "reference_stats_enabled", True):
            run_reference_import(self.engine, archive(tmp), 2026, apply=True)
            path = archive(
                tmp, "2026-05-03", batting=[(2026, 592450, "sample", "NYY", 1, 3, 8, 125, 2, 3)]
            )
            report = run_reference_import(self.engine, path, 2026, apply=True)
            self.assertEqual(
                report["coverage"]["ops_plus"]["unresolved_ids"],
                {"component_games_mismatch": ["592450"]},
            )
            with Session(self.engine) as db:
                row = db.query(BattingStats).one()
                self.assertEqual(row.ops_plus, 125)
                self.assertEqual(str(row.adjusted_stat_source["release_date"]), "2026-05-03")
                self.assertEqual(str(row.component_stat_source["release_date"]), "2026-05-02")

    def test_zero_pa_defender_and_zero_earned_run_pitcher_receive_components(self):
        data = self.reference_dataset()
        player = data.players[0]
        batting_scope = player.batting_scope.model_copy(
            update={
                "total": player.batting_scope.total.model_copy(update={"opportunities": 0}),
                "teams": {
                    "147": player.batting_scope.teams["147"].model_copy(update={"opportunities": 0})
                },
                "actuals": dict.fromkeys(player.batting_scope.actuals, 0),
                "fielding_positions": ["C"],
            }
        )
        peer = player.model_copy(
            update={
                "external_id": "42",
                "batting_scope": batting_scope,
                "pitching_scope": player.pitching_scope.model_copy(
                    update={"actuals": {"earnedRuns": 0}}
                ),
            }
        )
        self.run_fixture(data.model_copy(update={"players": [player, peer]}))
        with TemporaryDirectory() as tmp, patch.object(settings, "reference_stats_enabled", True):
            path = archive(
                tmp,
                batting=[
                    (2026, 592450, "sample", "NYY", 1, 2, 8, 120, 2, 3),
                    (2026, 42, "peer", "NYY", 1, 2, 0, "", 0, 0),
                ],
                pitching=[
                    (2026, 592450, "sample", "NYY", 1, 1, 6, 130, 1.3),
                    (2026, 42, "peer", "NYY", 1, 1, 6, "", 1.3),
                ],
            )
            run_reference_import(self.engine, path, 2026, apply=True)
            with Session(self.engine) as db:
                bat = db.query(BattingStats).join(Player).filter(Player.mlb_id == 42).one()
                pitch = db.query(PitchingStats).join(Player).filter(Player.mlb_id == 42).one()
                self.assertIsNone(bat.ops_plus)
                self.assertEqual(bat.catcher_runs, 4)
                self.assertIsNone(bat.outfield_arm_runs)
                self.assertIsNone(pitch.era_plus)
                self.assertEqual(str(pitch.bwar), "0.7")

    def test_lock_and_bad_fetch_leave_dataset_intact(self):
        self.run_fixture()
        with self.engine.connect() as conn:
            conn.execute(text("SELECT pg_advisory_lock(:key)"), {"key": LOCK_ID})
            try:
                with self.assertRaisesRegex(RuntimeError, "already running"):
                    self.run_fixture()
            finally:
                conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": LOCK_ID})
                conn.commit()
        provider = FixtureProvider(dataset())
        provider.fetch = lambda season: (_ for _ in ()).throw(ValueError("Incomplete response"))
        with self.assertRaises(ValueError):
            run_import(provider, self.engine, 2026, True)
        with Session(self.engine) as db:
            self.assertTrue(db.query(Player).one().is_current_roster)


if __name__ == "__main__":
    unittest.main()
