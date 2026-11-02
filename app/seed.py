from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.batting_stats import BattingStats
from app.models.pitching_stats import PitchingStats
from app.models.player import Player
from app.models.team import Team


def seed_teams(db: Session):
    """Seed MLB teams"""
    teams_data = [
        # American League East
        {
            "name": "Orioles",
            "city": "Baltimore",
            "abbreviation": "BAL",
            "league": "American",
            "division": "East",
        },
        {
            "name": "Red Sox",
            "city": "Boston",
            "abbreviation": "BOS",
            "league": "American",
            "division": "East",
        },
        {
            "name": "Yankees",
            "city": "New York",
            "abbreviation": "NYY",
            "league": "American",
            "division": "East",
        },
        {
            "name": "Rays",
            "city": "Tampa Bay",
            "abbreviation": "TB",
            "league": "American",
            "division": "East",
        },
        {
            "name": "Blue Jays",
            "city": "Toronto",
            "abbreviation": "TOR",
            "league": "American",
            "division": "East",
        },
        # American League Central
        {
            "name": "White Sox",
            "city": "Chicago",
            "abbreviation": "CWS",
            "league": "American",
            "division": "Central",
        },
        {
            "name": "Guardians",
            "city": "Cleveland",
            "abbreviation": "CLE",
            "league": "American",
            "division": "Central",
        },
        {
            "name": "Tigers",
            "city": "Detroit",
            "abbreviation": "DET",
            "league": "American",
            "division": "Central",
        },
        {
            "name": "Royals",
            "city": "Kansas City",
            "abbreviation": "KC",
            "league": "American",
            "division": "Central",
        },
        {
            "name": "Twins",
            "city": "Minnesota",
            "abbreviation": "MIN",
            "league": "American",
            "division": "Central",
        },
        # American League West
        {
            "name": "Astros",
            "city": "Houston",
            "abbreviation": "HOU",
            "league": "American",
            "division": "West",
        },
        {
            "name": "Angels",
            "city": "Los Angeles",
            "abbreviation": "LAA",
            "league": "American",
            "division": "West",
        },
        {
            "name": "Athletics",
            "city": "Oakland",
            "abbreviation": "OAK",
            "league": "American",
            "division": "West",
        },
        {
            "name": "Mariners",
            "city": "Seattle",
            "abbreviation": "SEA",
            "league": "American",
            "division": "West",
        },
        {
            "name": "Rangers",
            "city": "Texas",
            "abbreviation": "TEX",
            "league": "American",
            "division": "West",
        },
        # National League East
        {
            "name": "Braves",
            "city": "Atlanta",
            "abbreviation": "ATL",
            "league": "National",
            "division": "East",
        },
        {
            "name": "Marlins",
            "city": "Miami",
            "abbreviation": "MIA",
            "league": "National",
            "division": "East",
        },
        {
            "name": "Mets",
            "city": "New York",
            "abbreviation": "NYM",
            "league": "National",
            "division": "East",
        },
        {
            "name": "Phillies",
            "city": "Philadelphia",
            "abbreviation": "PHI",
            "league": "National",
            "division": "East",
        },
        {
            "name": "Nationals",
            "city": "Washington",
            "abbreviation": "WSH",
            "league": "National",
            "division": "East",
        },
        # National League Central
        {
            "name": "Cubs",
            "city": "Chicago",
            "abbreviation": "CHC",
            "league": "National",
            "division": "Central",
        },
        {
            "name": "Reds",
            "city": "Cincinnati",
            "abbreviation": "CIN",
            "league": "National",
            "division": "Central",
        },
        {
            "name": "Brewers",
            "city": "Milwaukee",
            "abbreviation": "MIL",
            "league": "National",
            "division": "Central",
        },
        {
            "name": "Pirates",
            "city": "Pittsburgh",
            "abbreviation": "PIT",
            "league": "National",
            "division": "Central",
        },
        {
            "name": "Cardinals",
            "city": "St. Louis",
            "abbreviation": "STL",
            "league": "National",
            "division": "Central",
        },
        # National League West
        {
            "name": "Diamondbacks",
            "city": "Arizona",
            "abbreviation": "ARI",
            "league": "National",
            "division": "West",
        },
        {
            "name": "Rockies",
            "city": "Colorado",
            "abbreviation": "COL",
            "league": "National",
            "division": "West",
        },
        {
            "name": "Dodgers",
            "city": "Los Angeles",
            "abbreviation": "LAD",
            "league": "National",
            "division": "West",
        },
        {
            "name": "Padres",
            "city": "San Diego",
            "abbreviation": "SD",
            "league": "National",
            "division": "West",
        },
        {
            "name": "Giants",
            "city": "San Francisco",
            "abbreviation": "SF",
            "league": "National",
            "division": "West",
        },
    ]

    for team_data in teams_data:
        existing = db.query(Team).filter(Team.abbreviation == team_data["abbreviation"]).first()
        if not existing:
            team = Team(**team_data)
            db.add(team)

    db.commit()
    print("✅ Teams seeded successfully")


def seed_sample_players(db: Session):
    """Seed a few sample players with stats"""

    # Get a few teams
    yankees = db.query(Team).filter(Team.abbreviation == "NYY").first()
    dodgers = db.query(Team).filter(Team.abbreviation == "LAD").first()
    astros = db.query(Team).filter(Team.abbreviation == "HOU").first()
    mariners = db.query(Team).filter(Team.abbreviation == "SEA").first()

    if not all([yankees, dodgers, astros, mariners]):
        print("❌ Teams not found, skipping player seeding")
        return

    players_data = [
        # Batters
        {
            "player": {
                "first_name": "Aaron",
                "last_name": "Judge",
                "position": "RF",
                "jersey_number": 99,
                "team_id": yankees.id,
            },
            "batting_stats": {
                "games_played": 148,
                "at_bats": 550,
                "runs": 133,
                "hits": 177,
                "doubles": 28,
                "triples": 3,
                "home_runs": 62,
                "rbi": 131,
                "stolen_bases": 16,
                "caught_stealing": 3,
                "walks": 111,
                "strikeouts": 175,
                "batting_average": 0.311,
                "on_base_percentage": 0.425,
                "slugging_percentage": 0.686,
                "ops": 1.111,
                "ops_plus": 211,
                "wrc_plus": 207,
                "war": 11.5,
                "babip": 0.369,
                "iso": 0.375,
                "woba": 0.458,
            },
        },
        {
            "player": {
                "first_name": "Mookie",
                "last_name": "Betts",
                "position": "RF",
                "jersey_number": 50,
                "team_id": dodgers.id,
            },
            "batting_stats": {
                "games_played": 142,
                "at_bats": 520,
                "runs": 117,
                "hits": 162,
                "doubles": 35,
                "triples": 5,
                "home_runs": 35,
                "rbi": 82,
                "stolen_bases": 16,
                "caught_stealing": 4,
                "walks": 82,
                "strikeouts": 106,
                "batting_average": 0.311,
                "on_base_percentage": 0.410,
                "slugging_percentage": 0.579,
                "ops": 0.989,
                "ops_plus": 157,
                "wrc_plus": 152,
                "war": 8.2,
                "babip": 0.329,
                "iso": 0.268,
                "woba": 0.408,
            },
        },
        {
            "player": {
                "first_name": "Julio",
                "last_name": "Rodriguez",
                "position": "CF",
                "jersey_number": 44,
                "team_id": mariners.id,
            },
            "batting_stats": {
                "games_played": 135,
                "at_bats": 511,
                "runs": 84,
                "hits": 147,
                "doubles": 29,
                "triples": 5,
                "home_runs": 28,
                "rbi": 75,
                "stolen_bases": 25,
                "caught_stealing": 7,
                "walks": 46,
                "strikeouts": 154,
                "batting_average": 0.284,
                "on_base_percentage": 0.345,
                "slugging_percentage": 0.509,
                "ops": 0.854,
                "ops_plus": 129,
                "wrc_plus": 127,
                "war": 4.2,
                "babip": 0.348,
                "iso": 0.225,
                "woba": 0.352,
            },
        },
        # Pitchers
        {
            "player": {
                "first_name": "Gerrit",
                "last_name": "Cole",
                "position": "SP",
                "jersey_number": 45,
                "team_id": yankees.id,
            },
            "pitching_stats": {
                "games_played": 33,
                "games_started": 33,
                "wins": 13,
                "losses": 8,
                "saves": 0,
                "innings_pitched": 209.0,
                "hits_allowed": 171,
                "runs_allowed": 74,
                "earned_runs": 68,
                "walks": 44,
                "strikeouts": 257,
                "home_runs_allowed": 23,
                "era": 3.50,
                "whip": 1.02,
                "era_plus": 139,
                "fip": 2.99,
                "war": 5.6,
                "k_per_9": 11.1,
                "bb_per_9": 1.9,
                "k_bb_ratio": 5.84,
                "babip": 0.281,
            },
        },
        {
            "player": {
                "first_name": "Justin",
                "last_name": "Verlander",
                "position": "SP",
                "jersey_number": 35,
                "team_id": astros.id,
            },
            "pitching_stats": {
                "games_played": 28,
                "games_started": 28,
                "wins": 18,
                "losses": 4,
                "saves": 0,
                "innings_pitched": 175.0,
                "hits_allowed": 135,
                "runs_allowed": 49,
                "earned_runs": 46,
                "walks": 29,
                "strikeouts": 185,
                "home_runs_allowed": 14,
                "era": 1.75,
                "whip": 0.83,
                "era_plus": 205,
                "fip": 2.45,
                "war": 6.9,
                "k_per_9": 9.5,
                "bb_per_9": 1.5,
                "k_bb_ratio": 6.38,
                "babip": 0.256,
            },
        },
        {
            "player": {
                "first_name": "Luis",
                "last_name": "Castillo",
                "position": "SP",
                "jersey_number": 21,
                "team_id": mariners.id,
            },
            "pitching_stats": {
                "games_played": 31,
                "games_started": 31,
                "wins": 14,
                "losses": 9,
                "saves": 0,
                "innings_pitched": 195.1,
                "hits_allowed": 164,
                "runs_allowed": 71,
                "earned_runs": 65,
                "walks": 51,
                "strikeouts": 219,
                "home_runs_allowed": 19,
                "era": 2.99,
                "whip": 1.10,
                "era_plus": 135,
                "fip": 3.18,
                "war": 5.1,
                "k_per_9": 10.1,
                "bb_per_9": 2.4,
                "k_bb_ratio": 4.29,
                "babip": 0.288,
            },
        },
    ]

    for data in players_data:
        # Check if player already exists
        existing = (
            db.query(Player)
            .filter(
                Player.first_name == data["player"]["first_name"],
                Player.last_name == data["player"]["last_name"],
            )
            .first()
        )

        if existing:
            continue

        # Create player
        player = Player(**data["player"])
        db.add(player)
        db.flush()  # Get the player ID without committing

        # Add stats
        if "batting_stats" in data:
            batting = BattingStats(player_id=player.id, **data["batting_stats"])
            db.add(batting)

        if "pitching_stats" in data:
            pitching = PitchingStats(player_id=player.id, **data["pitching_stats"])
            db.add(pitching)

    db.commit()
    print("✅ Sample players and stats seeded successfully")


def run_seed():
    """Run all seed functions"""
    db = SessionLocal()
    try:
        print("🌱 Starting database seed...")
        seed_teams(db)
        seed_sample_players(db)
        print("🎉 Database seeding complete!")
    except Exception as e:
        print(f"❌ Error seeding database: {e}")
        db.rollback()
    finally:
        db.close()


if __name__ == "__main__":
    run_seed()
