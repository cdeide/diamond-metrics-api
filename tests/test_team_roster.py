import unittest
import uuid

from fastapi import HTTPException

from app.core.config import settings
from app.database import SessionLocal
from app.models.batting_stats import BattingStats
from app.models.player import Player
from app.models.team import Team
from app.routers.teams import get_team_roster
from app.schemas.team import RosterPlayerResponse


class TeamRosterTests(unittest.TestCase):
    def setUp(self):
        self.db = SessionLocal()
        self.team = Team(
            name="Roster test",
            city="Test",
            abbreviation=uuid.uuid4().hex[:5],
            league="Test",
            division="Test",
        )
        self.db.add(self.team)
        self.db.flush()

    def tearDown(self):
        self.db.rollback()
        self.db.close()

    def test_empty_and_unknown_team_are_distinct(self):
        self.assertEqual(get_team_roster(self.team.id, self.db), [])
        with self.assertRaises(HTTPException) as error:
            get_team_roster(uuid.uuid4(), self.db)
        self.assertEqual(error.exception.status_code, 404)

    def test_roster_is_scoped_sorted_and_contains_optional_stats(self):
        players = [
            Player(
                first_name="Test",
                last_name=name,
                position="RF",
                jersey_number=0,
                team_id=self.team.id,
            )
            for name in ["Zulu", "Alpha"]
        ]
        self.db.add_all(players)
        self.db.flush()
        self.db.add(
            BattingStats(player_id=players[0].id, season=settings.active_season, home_runs=0)
        )
        self.db.flush()
        result = [
            RosterPlayerResponse.model_validate(p) for p in get_team_roster(self.team.id, self.db)
        ]
        self.assertEqual([p.last_name for p in result], ["Alpha", "Zulu"])
        self.assertTrue(all(p.team_id == self.team.id for p in result))
        self.assertIsNone(result[0].batting_stats)
        self.assertEqual(result[1].batting_stats.home_runs, 0)
        self.assertIsNone(result[1].pitching_stats)
