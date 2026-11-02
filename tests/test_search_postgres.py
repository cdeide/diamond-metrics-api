import unittest
import uuid

from app.core.config import settings
from app.database import SessionLocal
from app.models.batting_stats import BattingStats
from app.models.pitching_stats import PitchingStats
from app.models.player import Player
from app.models.team import Team
from app.search.postgres import PostgresSearchBackend
from app.search.service import parse_stat_filter


class PostgresSearchTests(unittest.TestCase):
    def setUp(self):
        self.db = SessionLocal()
        suffix = uuid.uuid4().hex[:8]
        self.token = f"Zyxqa{suffix}"
        self.team = Team(
            name=self.token,
            city="Searchville",
            abbreviation=f"Z{suffix[:4]}".upper(),
            league="Test",
            division="Test",
        )
        self.db.add(self.team)
        self.db.flush()

        self.high_player = Player(
            first_name=f"{self.token}son",
            last_name="Slugger",
            position="RF",
            jersey_number=10,
            team_id=self.team.id,
        )
        self.low_player = Player(
            first_name=f"North{self.token}",
            last_name="Pitcher",
            position="SP",
            jersey_number=20,
            team_id=self.team.id,
        )
        self.db.add_all([self.high_player, self.low_player])
        self.db.flush()
        self.db.add_all(
            [
                BattingStats(
                    player_id=self.high_player.id,
                    season=settings.active_season,
                    home_runs=45,
                    war=6.2,
                ),
                BattingStats(
                    player_id=self.low_player.id,
                    season=settings.active_season,
                    home_runs=35,
                    war=1.0,
                ),
                PitchingStats(
                    player_id=self.high_player.id, season=settings.active_season, era=2.5, war=5.5
                ),
                PitchingStats(
                    player_id=self.low_player.id, season=settings.active_season, era=3.5, war=6.0
                ),
            ]
        )
        self.db.flush()
        self.backend = PostgresSearchBackend(self.db)

    def tearDown(self):
        self.db.rollback()
        self.db.close()

    def test_text_results_rank_exact_before_prefix_and_substring(self):
        results = self.backend.search_text(self.token, 20)

        self.assertEqual(
            [result.title for result in results[:3]],
            [
                f"Searchville {self.token}",
                f"{self.token}son Slugger",
                f"North{self.token} Pitcher",
            ],
        )

    def test_stat_results_are_value_ordered_and_limited(self):
        all_results = self.backend.search_stats(parse_stat_filter("HR > 30"), 50)
        limited_results = self.backend.search_stats(parse_stat_filter("HR > 30"), 1)
        values = [result.matched_stats[0].value for result in all_results]

        self.assertIn(self.high_player.id, {result.id for result in all_results})
        self.assertEqual(values, sorted(values, reverse=True))
        self.assertEqual(limited_results, all_results[:1])

    def test_stat_limit_uses_same_tie_breaker_as_full_results(self):
        self.high_player.first_name = "Aaron"
        self.high_player.last_name = "Zulu"
        self.low_player.first_name = "Zulu"
        self.low_player.last_name = "Aaron"
        self.db.query(BattingStats).filter(
            BattingStats.player_id.in_([self.high_player.id, self.low_player.id])
        ).update({BattingStats.home_runs: 9999}, synchronize_session=False)
        self.db.flush()

        stat_filter = parse_stat_filter("HR > 9998")
        all_results = self.backend.search_stats(stat_filter, 50)
        self.assertEqual(
            [result.id for result in all_results], [self.high_player.id, self.low_player.id]
        )
        self.assertEqual(self.backend.search_stats(stat_filter, 1), all_results[:1])

    def test_war_returns_player_once_with_each_matching_stat(self):
        results = self.backend.search_stats(parse_stat_filter("WAR > 5"), 20)
        high_result = next(result for result in results if result.id == self.high_player.id)

        self.assertEqual(
            {match.label for match in high_result.matched_stats},
            {"Batting WAR", "Pitching WAR"},
        )

    def test_like_wildcards_are_treated_as_literal_text(self):
        results = self.backend.search_text("%", 20)

        self.assertEqual(results, [])


if __name__ == "__main__":
    unittest.main()
