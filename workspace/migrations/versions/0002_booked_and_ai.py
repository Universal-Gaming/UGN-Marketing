"""posts booked elsewhere, and AI use"""
from alembic import op
import sqlalchemy as sa
import studio.db

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('booked',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column('workspace_id', sa.Integer(), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('source', sa.String(20), nullable=False), sa.Column('remote_id', sa.String(80), nullable=False),
        sa.Column('platform', sa.String(20), nullable=False), sa.Column('at', studio.db.UTC(), nullable=True),
        sa.Column('status', sa.String(20), nullable=False), sa.Column('title', sa.String(200), nullable=False),
        sa.Column('text', sa.Text(), nullable=False), sa.Column('thumb', sa.String(900), nullable=False),
        sa.Column('kind', sa.String(20), nullable=False), sa.Column('url', sa.String(600), nullable=False),
        sa.Column('error', sa.Text(), nullable=False), sa.Column('seen', studio.db.UTC(), nullable=True),
        sa.UniqueConstraint('workspace_id', 'source', 'remote_id', 'platform'))
    op.create_index('ix_booked_workspace_id', 'booked', ['workspace_id'])
    op.create_index('ix_booked_when', 'booked', ['workspace_id', 'at'])
    op.create_table('aiuse',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False), sa.Column('at', studio.db.UTC(), nullable=True),
        sa.Column('user_id', sa.Integer(), nullable=True), sa.Column('workspace_id', sa.Integer(), nullable=True),
        sa.Column('provider', sa.String(20), nullable=False), sa.Column('model', sa.String(80), nullable=False),
        sa.Column('task', sa.String(40), nullable=False), sa.Column('tokens_in', sa.Integer(), nullable=False),
        sa.Column('tokens_out', sa.Integer(), nullable=False), sa.Column('usd', sa.Float(), nullable=False))
    op.create_index('ix_aiuse_at', 'aiuse', ['at'])


def downgrade():
    op.drop_table('aiuse')
    op.drop_table('booked')
