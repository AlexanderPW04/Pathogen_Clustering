"""A study's source file (account group D)

Revision ID: 0005_study_sources
Revises: 0004_external_identities
Create Date: 2026-12-17 00:00:00

One new table; no existing table changes:
- study_sources: the address of a file a study reads (its register, or the collaborator's Nextstrain build when an
  owner ticks it), who saved it, and the result of its last check. One row per study and kind; no row means
  nothing is read.

Tested on SQLite only (tests/test_study_sources.py); PostgreSQL has not been exercised.
"""

from alembic import op
import sqlalchemy as sa


revision = '0005_study_sources'
down_revision = '0004_external_identities'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('study_sources',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('study_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('address', sa.String(length=500), nullable=False),
    sa.Column('source_namespace', sa.String(length=120), nullable=True),
    sa.Column('mode', sa.String(length=20), nullable=True),
    sa.Column('files', sa.JSON(), nullable=True),
    sa.Column('label_field', sa.String(length=200), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_by_id', sa.Integer(), nullable=True),
    sa.Column('check_started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_checked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_trigger', sa.String(length=20), nullable=True),
    sa.Column('last_checked_by_id', sa.Integer(), nullable=True),
    sa.Column('last_result', sa.String(length=40), nullable=True),
    sa.Column('last_message', sa.Text(), nullable=True),
    sa.Column('last_changed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_revision', sa.Integer(), nullable=True),
    sa.Column('last_sha256', sa.String(length=64), nullable=True),
    sa.Column('refused_sha256', sa.String(length=64), nullable=True),
    sa.Column('refused_revision', sa.Integer(), nullable=True),
    sa.Column('kept', sa.JSON(), nullable=True),
    sa.CheckConstraint("kind IN ('register', 'nextstrain')", name='ck_study_source_kind'),
    sa.ForeignKeyConstraint(['last_checked_by_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['study_id'], ['studies.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['updated_by_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('study_id', 'kind', name='uq_study_source')
    )
    with op.batch_alter_table('study_sources', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_study_sources_study_id'), ['study_id'], unique=False)


def downgrade():
    with op.batch_alter_table('study_sources', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_study_sources_study_id'))

    op.drop_table('study_sources')
