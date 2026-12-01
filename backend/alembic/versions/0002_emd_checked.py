"""tender EMD read from GeM bid documents

Revision ID: 0002_emd_checked
Revises: 0001_initial
Create Date: 2026-12-01 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0002_emd_checked'
down_revision = '0001_initial'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('tenders', sa.Column('emd_checked_at', sa.DateTime(), nullable=True))
    op.create_index('ix_tenders_emd', 'tenders', ['emd'])


def downgrade() -> None:
    op.drop_index('ix_tenders_emd', table_name='tenders')
    op.drop_column('tenders', 'emd_checked_at')
