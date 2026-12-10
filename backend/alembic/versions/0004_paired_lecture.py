"""Attach a lecture to a practice; pin its revision on new sessions."""

import sqlalchemy as sa
from alembic import op

revision = '0004_paired_lecture'
down_revision = '0003_progress'


def upgrade():
    op.create_table('practice_lecture',
        sa.Column('practice_id', sa.Integer, sa.ForeignKey('material.id'), primary_key=True),
        sa.Column('lecture_id', sa.Integer, sa.ForeignKey('material.id')))
    op.add_column('classroom_run', sa.Column('lecture_revision_id', sa.Integer))
    op.create_foreign_key('fk_run_lecture_revision', 'classroom_run', 'revision', ['lecture_revision_id'], ['id'])


def downgrade():
    op.drop_constraint('fk_run_lecture_revision', 'classroom_run', type_='foreignkey')
    op.drop_column('classroom_run', 'lecture_revision_id')
    op.drop_table('practice_lecture')
