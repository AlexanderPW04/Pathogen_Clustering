"""A per-account counter that ends copied sign-in cookies (design B5)

Revision ID: 0003_session_version
Revises: 0002_input_corrections
Create Date: 2026-12-07 00:00:00

users.session_version is part of the sign-in cookie ("<id>:<session_version>"). Signing out, deactivation,
reactivation and a new password raise it, so every older copy of the cookie is signed out. The column is added
with a server default of 0, so a database that already holds accounts upgrades in place and every existing row
reads 0; no user, study or membership row is touched. A cookie written before this migration has no counter and
is signed out once.

Tested on SQLite only (tests/test_sso.py, tests/test_study_retention.py); PostgreSQL has not been exercised.
"""

from alembic import op
import sqlalchemy as sa


revision = '0003_session_version'
down_revision = '0002_input_corrections'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('session_version', sa.Integer(), server_default='0', nullable=False))


def downgrade():
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('session_version')
