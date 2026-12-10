"""Track imported course releases and balance automatically generated variants."""

import sqlalchemy as sa
from alembic import op

revision = '0005_course_revision'
down_revision = '0004_paired_lecture'


def upgrade():
    op.add_column('material', sa.Column('seed_release', sa.Integer))
    op.add_column('revision', sa.Column('open_task_count', sa.Integer))


def downgrade():
    op.drop_column('revision', 'open_task_count')
    op.drop_column('material', 'seed_release')
