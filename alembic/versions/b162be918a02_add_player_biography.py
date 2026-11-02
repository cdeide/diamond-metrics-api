"""Add optional player biography fields.

Revision ID: b162be918a02
Revises: 8c7d4b2a91e3
"""
from alembic import op
import sqlalchemy as sa

revision = 'b162be918a02'
down_revision = '8c7d4b2a91e3'
branch_labels = None
depends_on = None


def upgrade():
    for name, column_type in [
        ('photo_url', sa.String()), ('height_inches', sa.Integer()),
        ('weight_lbs', sa.Integer()), ('birth_date', sa.Date()),
        ('bats', sa.String(1)), ('throws', sa.String(1)),
    ]:
        op.add_column('players', sa.Column(name, column_type, nullable=True))


def downgrade():
    for name in ['throws', 'bats', 'birth_date', 'weight_lbs', 'height_inches', 'photo_url']:
        op.drop_column('players', name)
