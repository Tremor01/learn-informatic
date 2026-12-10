"""Catalogue, groups and teacher authentication."""

import sqlalchemy as sa
from alembic import op

revision = '0001_catalog'
down_revision = None


def upgrade():
    op.create_table('groups', sa.Column('id', sa.Integer, primary_key=True),
                    sa.Column('code', sa.String, nullable=False), sa.Column('code_key', sa.String, nullable=False,
                                                                             unique=True))
    op.create_table('student', sa.Column('id', sa.Integer, primary_key=True),
                    sa.Column('group_id', sa.Integer, sa.ForeignKey('groups.id'), nullable=False),
                    *(sa.Column(field, sa.String, nullable=False)
                      for field in ('first_name', 'last_name', 'first_key', 'last_key')),
                    sa.UniqueConstraint('group_id', 'last_key', 'first_key'))
    op.create_table('teacher_session', sa.Column('token_hash', sa.String(64), primary_key=True),
                    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False))
    op.create_table('material', sa.Column('id', sa.Integer, primary_key=True),
                    sa.Column('kind', sa.String, nullable=False), sa.Column('seed_key', sa.String, unique=True))
    op.create_table('revision', sa.Column('id', sa.Integer, primary_key=True),
                    sa.Column('material_id', sa.Integer, sa.ForeignKey('material.id'), nullable=False),
                    sa.Column('number', sa.Integer, nullable=False), sa.Column('title', sa.String, nullable=False),
                    sa.Column('state', sa.String, nullable=False), sa.Column('lecture_html', sa.String),
                    sa.Column('instructions', sa.String), sa.Column('variant_size', sa.Integer),
                    sa.UniqueConstraint('material_id', 'number'), sa.UniqueConstraint('id', 'material_id'))
    op.create_table('task', sa.Column('id', sa.Integer, primary_key=True),
                    sa.Column('revision_id', sa.Integer, sa.ForeignKey('revision.id'), nullable=False),
                    sa.Column('position', sa.Integer, nullable=False), sa.Column('kind', sa.String, nullable=False),
                    sa.Column('prompt', sa.String, nullable=False), sa.Column('points', sa.Integer, nullable=False),
                    sa.Column('options', sa.JSON), sa.Column('grading_key', sa.JSON, nullable=False),
                    sa.Column('rubric', sa.String), sa.UniqueConstraint('revision_id', 'position'),
                    sa.CheckConstraint('points > 0'))


def downgrade():
    for name in ('task', 'revision', 'material', 'teacher_session', 'student', 'groups'):
        op.drop_table(name)
