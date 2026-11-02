"""Game snapshots and per-date freshness."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = 'e295bc4310fa'
down_revision = 'd184ab3209ef'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'games',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('mlb_id', sa.Integer(), nullable=False, unique=True),
        sa.Column('home_team_id', UUID(as_uuid=True), sa.ForeignKey('teams.id'), nullable=False),
        sa.Column('away_team_id', UUID(as_uuid=True), sa.ForeignKey('teams.id'), nullable=False),
        sa.Column('season', sa.Integer(), nullable=False),
        sa.Column('game_type', sa.String(), nullable=False),
        sa.Column('game_date', sa.Date(), nullable=False),
        sa.Column('start_time', sa.DateTime(timezone=True), nullable=False),
        sa.Column('start_time_tbd', sa.Boolean(), nullable=False),
        sa.Column('game_number', sa.Integer(), nullable=False),
        sa.Column('doubleheader', sa.String(), nullable=False),
        sa.Column('venue_mlb_id', sa.Integer()),
        sa.Column('venue_name', sa.String()),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('provider_status', sa.String(), nullable=False),
        sa.Column('home_score', sa.Integer()),
        sa.Column('away_score', sa.Integer()),
        sa.Column('inning', sa.Integer()),
        sa.Column('scheduled_innings', sa.Integer(), nullable=False),
        sa.Column('inning_half', sa.String()),
        sa.Column('outs', sa.Integer()),
        sa.Column('first_occupied', sa.Boolean()),
        sa.Column('second_occupied', sa.Boolean()),
        sa.Column('third_occupied', sa.Boolean()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('synced_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('home_team_id <> away_team_id', name='ck_games_distinct_teams'),
        sa.CheckConstraint('home_score >= 0 AND away_score >= 0', name='ck_games_scores'),
        sa.CheckConstraint('outs BETWEEN 0 AND 3', name='ck_games_outs'),
        sa.CheckConstraint('inning >= 1 AND scheduled_innings >= 1 AND game_number >= 1', name='ck_games_counts'),
    )
    for field in ('game_date', 'home_team_id', 'away_team_id'):
        op.create_index(f'ix_games_{field}', 'games', [field])
    op.create_table('game_slate_syncs',
                    sa.Column('game_date', sa.Date(), primary_key=True),
                    sa.Column('synced_at', sa.DateTime(timezone=True), nullable=False))


def downgrade():
    op.drop_table('game_slate_syncs')
    op.drop_table('games')
