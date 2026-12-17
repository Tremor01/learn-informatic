"""Keep the best earlier submission; current scores still live in answer."""

import sqlalchemy as sa
from alembic import op

revision = '0006_previous_best'
down_revision = '0005_course_revision'


def upgrade():
    op.add_column('progress', sa.Column('previous_best', sa.Integer))
    op.add_column('progress', sa.Column('pending_scores', sa.JSON))


def downgrade():
    op.drop_column('progress', 'pending_scores')
    op.drop_column('progress', 'previous_best')
