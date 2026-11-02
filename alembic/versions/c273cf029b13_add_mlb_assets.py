"""Add MLB identifiers and team logos."""
from alembic import op
import sqlalchemy as sa

revision = 'c273cf029b13'
down_revision = 'b162be918a02'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('teams', sa.Column('mlb_id', sa.Integer(), nullable=True))
    op.add_column('teams', sa.Column('logo_url', sa.String(), nullable=True))
    op.add_column('players', sa.Column('mlb_id', sa.Integer(), nullable=True))
    op.create_unique_constraint('uq_teams_mlb_id', 'teams', ['mlb_id'])
    op.create_unique_constraint('uq_players_mlb_id', 'players', ['mlb_id'])


def downgrade():
    op.drop_constraint('uq_players_mlb_id', 'players', type_='unique')
    op.drop_constraint('uq_teams_mlb_id', 'teams', type_='unique')
    op.drop_column('players', 'mlb_id')
    op.drop_column('teams', 'logo_url')
    op.drop_column('teams', 'mlb_id')
