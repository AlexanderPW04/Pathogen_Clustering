"""Scientific-file corrections, study context, settings history, register mappings

Revision ID: 0002_input_corrections
Revises: 0001_persistent_studies
Create Date: 2026-12-02 07:49:03.030889

Everything added to an existing table is a nullable column, so a database that already holds studies upgrades
without touching its rows: NULL reads as "not specified" / "add" through studies.models.stored().

- input_supersessions: revision-scoped correction decisions for scientific files (studies/inputs.py).
- import_batches.scientific_mode / correction_note: what a batch's scientific files are (add, correct, replace).
- artifacts.units: the records or libraries of a scientific file, with a checksum each.
- analysis_runs.input_manifest / inputs_digest: which inputs a detailed analysis used.
- studies.context / studies.nextstrain, study_changes, source_mappings: declared scientific context, the
  study's Nextstrain connection, the history of those settings, and the register column mapping per source.

Tested on SQLite only (tests/test_study_retention.py); PostgreSQL has not been exercised.
"""

from alembic import op
import sqlalchemy as sa


revision = '0002_input_corrections'
down_revision = '0001_persistent_studies'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('source_mappings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('study_id', sa.Integer(), nullable=False),
    sa.Column('source_namespace', sa.String(length=120), nullable=False),
    sa.Column('mapping', sa.JSON(), nullable=True),
    sa.Column('original_headers', sa.JSON(), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_by_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['study_id'], ['studies.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['updated_by_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('study_id', 'source_namespace', name='uq_source_mapping')
    )
    with op.batch_alter_table('source_mappings', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_source_mappings_study_id'), ['study_id'], unique=False)

    op.create_table('study_changes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('study_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('kind', sa.String(length=40), nullable=False),
    sa.Column('before', sa.JSON(), nullable=True),
    sa.Column('after', sa.JSON(), nullable=True),
    sa.ForeignKeyConstraint(['study_id'], ['studies.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('study_changes', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_study_changes_study_id'), ['study_id'], unique=False)

    op.create_table('input_supersessions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('study_id', sa.Integer(), nullable=False),
    sa.Column('revision_id', sa.Integer(), nullable=False),
    sa.Column('batch_id', sa.Integer(), nullable=False),
    sa.Column('role', sa.String(length=40), nullable=False),
    sa.Column('unit_kind', sa.String(length=30), nullable=False),
    sa.Column('unit_key', sa.String(length=500), nullable=False),
    sa.Column('superseded_artifact_id', sa.Integer(), nullable=False),
    sa.Column('replacement_artifact_id', sa.Integer(), nullable=True),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['batch_id'], ['import_batches.id'], ),
    sa.ForeignKeyConstraint(['replacement_artifact_id'], ['artifacts.id'], ),
    sa.ForeignKeyConstraint(['revision_id'], ['dataset_revisions.id'], ),
    sa.ForeignKeyConstraint(['study_id'], ['studies.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['superseded_artifact_id'], ['artifacts.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('superseded_artifact_id', 'role', 'unit_key', name='uq_input_supersession')
    )
    with op.batch_alter_table('input_supersessions', schema=None) as batch_op:
        batch_op.create_index('ix_input_supersessions_study_role', ['study_id', 'role'], unique=False)

    with op.batch_alter_table('analysis_runs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('input_manifest', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('inputs_digest', sa.String(length=64), nullable=True))

    with op.batch_alter_table('artifacts', schema=None) as batch_op:
        batch_op.add_column(sa.Column('units', sa.JSON(), nullable=True))

    with op.batch_alter_table('import_batches', schema=None) as batch_op:
        batch_op.add_column(sa.Column('scientific_mode', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('correction_note', sa.Text(), nullable=True))

    with op.batch_alter_table('studies', schema=None) as batch_op:
        batch_op.add_column(sa.Column('context', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('nextstrain', sa.JSON(), nullable=True))



def downgrade():
    with op.batch_alter_table('studies', schema=None) as batch_op:
        batch_op.drop_column('nextstrain')
        batch_op.drop_column('context')

    with op.batch_alter_table('import_batches', schema=None) as batch_op:
        batch_op.drop_column('correction_note')
        batch_op.drop_column('scientific_mode')

    with op.batch_alter_table('artifacts', schema=None) as batch_op:
        batch_op.drop_column('units')

    with op.batch_alter_table('analysis_runs', schema=None) as batch_op:
        batch_op.drop_column('inputs_digest')
        batch_op.drop_column('input_manifest')

    with op.batch_alter_table('input_supersessions', schema=None) as batch_op:
        batch_op.drop_index('ix_input_supersessions_study_role')

    op.drop_table('input_supersessions')
    with op.batch_alter_table('study_changes', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_study_changes_study_id'))

    op.drop_table('study_changes')
    with op.batch_alter_table('source_mappings', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_source_mappings_study_id'))

    op.drop_table('source_mappings')
