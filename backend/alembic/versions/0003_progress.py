"""Progress, drafts, submissions and scores."""

import sqlalchemy as sa
from alembic import op

revision = '0003_progress'
down_revision = '0002_classroom'


def upgrade():
    op.create_table('progress',
        sa.Column('revision_id', sa.Integer, sa.ForeignKey('revision.id'), primary_key=True),
        sa.Column('student_id', sa.Integer, sa.ForeignKey('student.id'), primary_key=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
        *(sa.Column(field, sa.DateTime(timezone=True)) for field in ('read_at', 'submitted_at', 'graded_at')))
    op.create_table('answer', sa.Column('revision_id', sa.Integer, primary_key=True),
        sa.Column('student_id', sa.Integer, primary_key=True),
        sa.Column('task_id', sa.Integer, sa.ForeignKey('task.id'), primary_key=True),
        sa.Column('value', sa.String, nullable=False), sa.Column('score', sa.Integer), sa.Column('feedback', sa.String),
        sa.ForeignKeyConstraint(['revision_id', 'student_id'], ['progress.revision_id', 'progress.student_id']),
        sa.CheckConstraint('score >= 0'))


def downgrade():
    op.drop_table('answer')
    op.drop_table('progress')
