"""Add search indexes

Revision ID: 8c7d4b2a91e3
Revises: 47c3bab8636a
"""

from typing import Sequence, Union

from alembic import op


revision: str = "8c7d4b2a91e3"
down_revision: Union[str, Sequence[str], None] = "47c3bab8636a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TEXT_INDEXES = {
    "ix_teams_search_name_trgm": "teams USING gin (lower(name) gin_trgm_ops)",
    "ix_teams_search_city_trgm": "teams USING gin (lower(city) gin_trgm_ops)",
    "ix_teams_search_abbreviation_trgm": "teams USING gin (lower(abbreviation) gin_trgm_ops)",
    "ix_teams_search_full_name_trgm": "teams USING gin (lower(city || ' ' || name) gin_trgm_ops)",
    "ix_players_search_first_name_trgm": "players USING gin (lower(first_name) gin_trgm_ops)",
    "ix_players_search_last_name_trgm": "players USING gin (lower(last_name) gin_trgm_ops)",
    "ix_players_search_full_name_trgm": "players USING gin (lower(first_name || ' ' || last_name) gin_trgm_ops)",
}

NUMERIC_INDEXES = {
    "ix_batting_stats_search_home_runs": ("batting_stats", "home_runs"),
    "ix_batting_stats_search_batting_average": ("batting_stats", "batting_average"),
    "ix_batting_stats_search_on_base_percentage": ("batting_stats", "on_base_percentage"),
    "ix_batting_stats_search_slugging_percentage": ("batting_stats", "slugging_percentage"),
    "ix_batting_stats_search_ops": ("batting_stats", "ops"),
    "ix_batting_stats_search_ops_plus": ("batting_stats", "ops_plus"),
    "ix_batting_stats_search_wrc_plus": ("batting_stats", "wrc_plus"),
    "ix_batting_stats_search_war": ("batting_stats", "war"),
    "ix_batting_stats_search_rbi": ("batting_stats", "rbi"),
    "ix_batting_stats_search_stolen_bases": ("batting_stats", "stolen_bases"),
    "ix_pitching_stats_search_era": ("pitching_stats", "era"),
    "ix_pitching_stats_search_whip": ("pitching_stats", "whip"),
    "ix_pitching_stats_search_fip": ("pitching_stats", "fip"),
    "ix_pitching_stats_search_era_plus": ("pitching_stats", "era_plus"),
    "ix_pitching_stats_search_war": ("pitching_stats", "war"),
    "ix_pitching_stats_search_k_per_9": ("pitching_stats", "k_per_9"),
    "ix_pitching_stats_search_bb_per_9": ("pitching_stats", "bb_per_9"),
    "ix_pitching_stats_search_k_bb_ratio": ("pitching_stats", "k_bb_ratio"),
    "ix_pitching_stats_search_wins": ("pitching_stats", "wins"),
    "ix_pitching_stats_search_saves": ("pitching_stats", "saves"),
    "ix_pitching_stats_search_strikeouts": ("pitching_stats", "strikeouts"),
}


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    for index_name, definition in TEXT_INDEXES.items():
        op.execute(f"CREATE INDEX {index_name} ON {definition}")
    for index_name, (table_name, column_name) in NUMERIC_INDEXES.items():
        op.create_index(index_name, table_name, [column_name], unique=False)


def downgrade() -> None:
    for index_name, (table_name, _) in reversed(NUMERIC_INDEXES.items()):
        op.drop_index(index_name, table_name=table_name)
    for index_name in reversed(TEXT_INDEXES):
        op.execute(f"DROP INDEX {index_name}")
