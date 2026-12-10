"""Classroom history, participants and reserved variants."""

import sqlalchemy as sa
from alembic import op

revision = '0002_classroom'
down_revision = '0001_catalog'


def upgrade():
    op.create_table('assignment',
        sa.Column('revision_id', sa.Integer, sa.ForeignKey('revision.id'), primary_key=True),
        sa.Column('student_id', sa.Integer, sa.ForeignKey('student.id'), primary_key=True),
        sa.Column('task_ids', sa.JSON, nullable=False), sa.Column('signature', sa.String, nullable=False),
        sa.UniqueConstraint('revision_id', 'signature'))
    op.create_table('classroom_run', sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('group_id', sa.Integer, sa.ForeignKey('groups.id'), nullable=False),
        sa.Column('material_id', sa.Integer, nullable=False), sa.Column('revision_id', sa.Integer, nullable=False),
        sa.Column('code', sa.String(6), nullable=False), sa.Column('opened_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('closed_at', sa.DateTime(timezone=True)), sa.Column('request_id', sa.Uuid, nullable=False, unique=True),
        sa.Column('start_mode', sa.String, nullable=False), sa.Column('expected_history_version', sa.Integer),
        sa.ForeignKeyConstraint(['revision_id', 'material_id'], ['revision.id', 'revision.material_id']),
        sa.CheckConstraint('expires_at > opened_at'))
    op.create_index('ix_run_pair', 'classroom_run', ['group_id', 'material_id', 'id'])
    op.create_index('ix_run_code', 'classroom_run', ['code', 'expires_at'])
    op.create_table('run_member', sa.Column('run_id', sa.Integer, sa.ForeignKey('classroom_run.id'), primary_key=True),
        sa.Column('student_id', sa.Integer, sa.ForeignKey('student.id'), primary_key=True),
        sa.Column('first_login_at', sa.DateTime(timezone=True)))
    op.create_table('student_session', sa.Column('token_hash', sa.String(64), primary_key=True),
        sa.Column('run_id', sa.Integer, nullable=False), sa.Column('student_id', sa.Integer, nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['run_id', 'student_id'], ['run_member.run_id', 'run_member.student_id']))
    op.create_table('login_bucket', sa.Column('scope', sa.String, primary_key=True),
        sa.Column('key_hash', sa.String(64), primary_key=True),
        sa.Column('window_start', sa.DateTime(timezone=True), primary_key=True),
        sa.Column('count', sa.Integer, nullable=False))
    op.create_index('ix_login_bucket_window_start', 'login_bucket', ['window_start'])


def downgrade():
    for name in ('login_bucket', 'student_session', 'run_member', 'classroom_run', 'assignment'):
        op.drop_table(name)
